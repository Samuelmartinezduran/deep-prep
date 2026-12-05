"""Las partidas grabadas: cuánto ocupan, cuáles tienen el vídeo entero, cómo se ven en la app y cómo se borran.

Cada partida va en su carpeta de Vídeos\\LoL-coach (AAAA-MM-DD_partidaN) con el vídeo en trozos de 5 minutos
(rNN_seg_KKK.mkv, ver grabacion.py) y, si hubo revisión, revision.json, panel.json y los clips de tus muertes
(muertes/*.mp4). Lo que pesa es el vídeo entero, 2-3 GB por partida; la revisión y los clips, unos megas.

El reproductor de la app enseña la partida entera como un solo vídeo: reproduccion() le da los trozos en orden, dónde
empieza cada uno en el reloj de la partida y las marcas de tus muertes y de los objetivos. Si ffmpeg se relanzó a media
partida, entre una serie de trozos y la siguiente falta un rato: el reproductor salta ese hueco.
"""

import json
import logging
import os
import re
import subprocess
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import config
from .grabacion import PARTIDA, TROZO, borrar_trozos, buscar_ffmpeg, inicio_de_series, partidas_grabadas, tamano, trozos
from .revision import TROZO_S
from .sistema import SIN_VENTANA
from .tipos import Json, Resultado, Revision

logger = logging.getLogger(__name__)

# El tope de espacio más pequeño que se deja poner: menos no da ni para la partida que se graba y la anterior.
MIN_GB = config.MIN_GB_GRABACIONES
REVISION = "revision.json"
# Al ver una muerte, se empieza este rato antes: lo que llevó a ella (como en sus clips).
ANTES_DE_MORIR_S = 15
# La duración de cada trozo cerrado ya no cambia: se mira una vez por archivo (ruta, tamaño y fecha).
_duraciones: dict[tuple[str, int, float], float] = {}
_lock = threading.Lock()


def leer_revision(carpeta: Path) -> Revision | None:
    """La revisión que se guardó junto a la grabación (revisiones.Revisor.guardar), o None si no hay."""
    try:
        rev = json.loads((carpeta / REVISION).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rev if isinstance(rev, dict) and rev.get("id") else None


def _segundos(mmss: str) -> float | None:
    """'13:07' -> 787.0; None si no es un tiempo."""
    m = re.fullmatch(r"(\d+):(\d{2})", str(mmss or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def desfase_de(rev: Mapping[str, Any], series: Mapping[int, float]) -> dict[int, float] | None:
    """Por serie de la grabación, los segundos grabados antes del 0:00 de la partida (ver revision.en_grabacion).

    Desde la 2.2 la revisión lo guarda (desfase). En las de antes sale exacto de dónde cae una de tus muertes en el
    vídeo (revision.en_video: trozo y m:ss dentro de él); el de las series sin muertes, de cuándo empezó cada una.
    None si no se puede saber: entonces el reproductor va con el tiempo del vídeo, sin el reloj de la partida.
    """
    guardado = rev.get("desfase")
    if isinstance(guardado, Mapping) and guardado:
        try:
            return {int(n): float(d) for n, d in guardado.items()}
        except (TypeError, ValueError):
            pass
    por_serie: dict[int, float] = {}
    for m in rev.get("muertes") or []:
        video, ms = m.get("video") or {}, m.get("ms")
        trozo = TROZO.fullmatch(str(video.get("archivo", "")))
        dentro = _segundos(video.get("en", ""))
        if trozo and dentro is not None and isinstance(ms, (int, float)):
            n, k = int(trozo.group(1)), int(trozo.group(2))
            por_serie.setdefault(n, k * TROZO_S + dentro - int(ms // 1000))
    if not por_serie:
        return None
    n, d = next(iter(por_serie.items()))
    if n not in series:
        return por_serie
    cero = series[n] + d  # cuándo fue el 0:00 de la partida, en hora del reloj
    return {s: por_serie.get(s, round(cero - t)) for s, t in series.items()}


def _probar_duracion(ffmpeg: str, ruta: Path) -> float | None:
    """Lo que dura un trozo, según ffmpeg ('Duration: 00:02:26.43'). None si no lo dice (un trozo a medio cerrar)."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(ruta)], capture_output=True, timeout=20, creationflags=SIN_VENTANA)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(rb"Duration: (\d+):(\d{2}):(\d{2}(?:\.\d+)?)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def duracion_trozo(ruta: Path, ffmpeg: str | None, por_byte: float | None = None) -> float:
    """Lo que dura el último trozo de una serie (los demás duran TROZO_S justos).

    Lo dice ffmpeg; si no puede, se calcula por lo que ocupa (por_byte: segundos por byte de los trozos enteros).
    """
    try:
        st = ruta.stat()
    except OSError:
        return 0.0
    clave = (str(ruta), st.st_size, st.st_mtime)
    with _lock:
        if clave in _duraciones:
            return _duraciones[clave]
    dur = _probar_duracion(ffmpeg, ruta) if ffmpeg else None
    if dur is None:
        dur = min(float(TROZO_S), st.st_size * por_byte) if por_byte else float(TROZO_S)
    else:
        with _lock:
            _duraciones[clave] = dur
    return dur


def piezas(carpeta: Path, desfase: Mapping[int, float] | None, ffmpeg: str | None) -> tuple[list[Json], bool]:
    """Los trozos del vídeo de una partida en orden, con dónde empieza cada uno y lo que dura: ([pieza], reloj).

    Con desfase (reloj=True), cada trozo va en el reloj de la partida: el 0:00 es el empiece de la partida y la pantalla
    de carga queda en negativo. Sin él, en segundos desde que empezó a grabar. Cada pieza: ruta, desde y dur (s).
    """
    por_serie: dict[int, list[Path]] = {}
    for f in trozos(carpeta):
        m = TROZO.fullmatch(f.name)
        if m:
            por_serie.setdefault(int(m.group(1)), []).append(f)
    if not por_serie:
        return [], False
    series = inicio_de_series(carpeta)
    reloj = desfase is not None and all(n in desfase for n in por_serie)
    primera = min(series.values()) if series else 0.0
    # Segundos por byte de los trozos enteros, por si de alguno no se sabe lo que dura.
    enteros = [f for fs in por_serie.values() for f in fs[:-1]]
    bytes_enteros = sum(f.stat().st_size for f in enteros if f.exists())
    por_byte = len(enteros) * TROZO_S / bytes_enteros if bytes_enteros else None
    out: list[Json] = []
    for n in sorted(por_serie):
        empieza = -desfase[n] if reloj and desfase is not None else series.get(n, primera) - primera
        for f in por_serie[n]:
            k = int(TROZO.fullmatch(f.name).group(2))  # type: ignore[union-attr]  # ya filtrado arriba
            dur = float(TROZO_S) if f is not por_serie[n][-1] else duracion_trozo(f, ffmpeg, por_byte)
            out.append({"ruta": str(f), "desde": round(empieza + k * TROZO_S, 3), "dur": round(dur, 3)})
    out.sort(key=lambda p: p["desde"])
    return out, reloj


class Grabaciones:
    """Las partidas grabadas de una carpeta (Vídeos\\LoL-coach): la lista, lo que ocupan, verlas y borrar su vídeo.

    en_curso(): la carpeta que se está grabando ahora, o None (esa ni se ve ni se borra hasta que acabe).
    ffmpeg(): dónde está ffmpeg, para saber lo que dura el último trozo de cada serie.
    """

    def __init__(
        self,
        base: Path,
        en_curso: Callable[[], Path | None] = lambda: None,
        ffmpeg: Callable[[], str | None] = buscar_ffmpeg,
    ) -> None:
        self.base = base
        self._en_curso = en_curso
        self._ffmpeg = ffmpeg

    def carpeta(self, nombre: str) -> Path | None:
        """La carpeta de una partida grabada por su nombre (AAAA-MM-DD_partidaN), solo de esta base; si no, None."""
        if not PARTIDA.fullmatch(str(nombre)):
            return None
        c = self.base / str(nombre)
        return c if c.is_dir() else None

    def en_curso(self) -> Path | None:
        try:
            c = self._en_curso()
        except Exception:  # sin saberlo, mejor no tocar nada de lo que se pueda estar grabando
            logger.exception("No se pudo saber qué se está grabando")
            return None
        return Path(c) if c else None

    def uso(self) -> Json:
        """Lo que ocupan las partidas grabadas: total y del vídeo entero (bytes), cuántas hay y cuántas con vídeo."""
        total = video = con_video = 0
        carpetas = partidas_grabadas(self.base)
        for c in carpetas:
            total += tamano(c)
            ts = trozos(c)
            if ts:
                con_video += 1
                video += sum(f.stat().st_size for f in ts if f.exists())
        return {"total": total, "video": video, "partidas": len(carpetas), "con_video": con_video}

    def lista(self) -> Json:
        """Las partidas con el vídeo entero, de la más nueva a la más vieja, con su revisión si la hay, y lo que ocupan."""
        ahora = self.en_curso()
        ffmpeg = self._ffmpeg()
        lista: list[Json] = []
        for c in reversed(partidas_grabadas(self.base)):
            ts = trozos(c)
            if not ts:
                continue
            grabando = ahora is not None and c.resolve() == ahora.resolve()
            series = inicio_de_series(c)
            rev = leer_revision(c)
            dur = 0.0
            if not grabando:
                ps, _ = piezas(c, None, ffmpeg)
                dur = max((p["desde"] + p["dur"] for p in ps), default=0.0) - min((p["desde"] for p in ps), default=0.0)
            lista.append(
                {
                    "nombre": c.name,
                    "empieza": min(series.values()) if series else ts[0].stat().st_mtime,
                    "bytes": tamano(c),
                    "video_s": round(dur),
                    "grabando": grabando,
                    "revision": {k: rev.get(k) for k in ("id", "campeon", "gana", "kda", "duracion", "icono", "cola")}
                    if rev
                    else None,
                }
            )
        return {"lista": lista, "uso": self.uso()}

    def de_revision(self, rev: Mapping[str, Any]) -> str:
        """El nombre de la grabación de una revisión si aún tiene el vídeo entero; si no, ''."""
        guardada = Path(str(rev.get("carpeta") or ""))
        c = self.carpeta(guardada.name) if rev.get("carpeta") else None
        if not c or c.resolve() != guardada.resolve() or not trozos(c):
            return ""
        ahora = self.en_curso()
        return "" if ahora is not None and c.resolve() == ahora.resolve() else c.name

    def reproduccion(self, nombre: str) -> Json:
        """Lo que necesita el reproductor para ver una partida entera: sus trozos y las marcas, o {'ok': False, ...}."""
        c = self.carpeta(nombre)
        if not c or not trozos(c):
            return {"ok": False, "error": "Esa partida ya no tiene el vídeo entero."}
        ahora = self.en_curso()
        if ahora is not None and c.resolve() == ahora.resolve():
            return {"ok": False, "error": "Esa partida se está grabando: podrás verla al acabar."}
        rev = leer_revision(c) or {}
        series = inicio_de_series(c)
        desfase = desfase_de(rev, series) if rev else None
        ps, reloj = piezas(c, desfase, self._ffmpeg())
        out: Json = {
            "ok": True,
            "nombre": c.name,
            "empieza": min(series.values()) if series else 0.0,
            "piezas": ps,
            "reloj": reloj,
            "muertes": [],
            "objetivos": [],
            "revision": {k: rev.get(k) for k in ("id", "campeon", "gana", "kda", "duracion", "icono", "fecha")} if rev else None,
        }
        if reloj:  # las marcas van en el reloj de la partida: sin él no se sabe dónde caen
            out["muertes"] = [
                {"s": m["ms"] / 1000, "t": m.get("t", ""), "asesino": m.get("asesino", ""), "donde": m.get("donde", "")}
                for m in rev.get("muertes") or []
                if isinstance(m.get("ms"), (int, float))
            ]
            out["objetivos"] = [
                {"s": s, "t": o.get("t", ""), "nombre": o.get("nombre", ""), "tuyo": bool(o.get("tuyo"))}
                for o in rev.get("objetivos") or []
                if (s := _segundos(o.get("t", ""))) is not None
            ]
        return out

    def borrar_video(self, nombre: str) -> Resultado:
        """Borra el vídeo entero de una partida; se quedan su revisión y los clips de tus muertes."""
        c = self.carpeta(nombre)
        if not c:
            return {"ok": False, "error": "Esa grabación no está."}
        ahora = self.en_curso()
        if ahora is not None and c.resolve() == ahora.resolve():
            return {"ok": False, "error": "Esa partida se está grabando."}
        libre = borrar_trozos(c)
        if trozos(c):
            return {"ok": False, "error": "Parte del vídeo está abierto en otro programa: ciérralo y vuelve a probar."}
        logger.info("Vídeo de %s borrado a mano (%.1f GB)", c.name, libre / 1024**3)
        return {"ok": True}

    def abrir(self, nombre: str) -> Resultado:
        """Abre la carpeta de una partida grabada en el Explorador."""
        c = self.carpeta(nombre)
        if not c:
            return {"ok": False, "error": "Esa grabación no está."}
        os.startfile(c)
        return {"ok": True}
