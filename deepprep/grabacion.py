"""Graba la pantalla de cada partida en la Grieta (ffmpeg, trozos de 5 minutos) en Vídeos\\LoL-coach.

La grabación va en un proceso aparte ("deepprep --grabar"): espera a que se abra el juego, graba la
pantalla donde está y para sola al acabar la partida, aunque la app se reinicie o se cierre por medio.
La app solo lo lanza, mira el registro para saber en qué carpeta graba y avisa si el vídeo deja de crecer.

Codificador: "auto" usa el de la gráfica si hay (NVIDIA, AMD o Intel) y si no el procesador; "cpu"
fuerza el procesador. Al pasar de grabacion_max_gb, las partidas más viejas pierden el vídeo entero (limpiar).
"""

import ctypes
import ctypes.wintypes as wt
import datetime
import json
import logging
import math
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, Any

from . import config
from .sistema import SIN_VENTANA
from .tipos import Cfg

logger = logging.getLogger(__name__)

RUTA_LOG = config.DATOS / "grabacion.log"
RUTA_CERROJO = config.DATOS / "grabacion.lock"
# En la carpeta de cada grabación: cuándo empezó cada serie de trozos (rNN_seg_*.mkv), en hora del reloj.
SERIES = "series.json"
# Las partidas grabadas van en Vídeos\LoL-coach, cada una en su carpeta: AAAA-MM-DD_partidaN.
CARPETA_BASE = "LoL-coach"
PARTIDA = re.compile(r"(\d{4}-\d{2}-\d{2})_partida(\d+)")
TROZO = re.compile(r"r(\d+)_seg_(\d+)\.mkv")
# Si el vídeo lleva este tiempo sin crecer, algo va mal y el panel lo avisa.
SEGUNDOS_SIN_CRECER = 20
CLASE_JUEGO = "RiotWindowClass"
# ffmpeg graba por debajo de la prioridad normal: el juego va primero.
PRIORIDAD_BAJA = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
# Si ffmpeg se corta nada más arrancar estas veces seguidas (una serie de menos de SERIE_CORTA_S), no va a grabar esta
# partida: se deja, en vez de relanzarlo cada pocos segundos durante toda la partida.
FALLOS_SEGUIDOS = 5
SERIE_CORTA_S = 15

# Ajustes de cada codificador, de mejor a peor opción. El de procesador es el del script de coaching.
CODIFICADORES = {
    "h264_nvenc": ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "vbr", "-cq", "26", "-b:v", "0", "-pix_fmt", "yuv420p"],
    "h264_amf": ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp", "-qp_i", "24", "-qp_p", "26", "-pix_fmt", "yuv420p"],
    "h264_qsv": ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "26", "-pix_fmt", "nv12"],
}
CPU = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p"]


# --- lo que usa la app ------------------------------------------------------------------------------
class Grabador:
    def __init__(self, cfg: Cfg) -> None:
        self.cfg = cfg
        self._proceso: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._medida = (0.0, -1)  # (cuándo, bytes) de la última vez que se midió el vídeo
        self._crecio = 0.0

    def activa(self) -> bool:
        return (self._proceso is not None and self._proceso.poll() is None) or _cerrojo_ocupado()

    def armar(self, extra: Sequence[str] = ()) -> None:
        """Deja un grabador esperando a la partida. No bloquea."""
        threading.Thread(target=self._armar, name="grabador", daemon=True).start()

    def _armar(self) -> None:
        with self._lock:
            if self.activa():
                logger.info("No lanzo otro grabador: ya hay uno en marcha")
                return
            if not buscar_ffmpeg():
                logger.warning("No se graba: no encuentro ffmpeg")
                return
            if getattr(sys, "frozen", False):
                orden = [sys.executable, "--grabar"]
            else:
                orden = [sys.executable, "-X", "utf8", "-m", "deepprep", "--grabar"]
            try:
                self._proceso = subprocess.Popen(
                    orden,
                    cwd=str(config.RAIZ),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=SIN_VENTANA | subprocess.CREATE_NEW_PROCESS_GROUP,
                )
            except OSError as e:
                logger.error("No se pudo lanzar el grabador: %s", e)
                return
            self._medida = (0.0, -1)
            self._crecio = time.time()
            logger.info("Grabador lanzado")

    def carpeta_reciente(self, horas: float = 3) -> Path | None:
        """Carpeta de la última grabación según el registro, si es de las últimas horas."""
        carpeta = _carpeta_del_registro()
        if not carpeta or not carpeta.is_dir() or time.time() - carpeta.stat().st_mtime > horas * 3600:
            return None
        return carpeta

    def estado(self) -> dict[str, Any] | None:
        """None si no hay grabación; si la hay, la carpeta (vacía mientras espera al juego) y si se ha parado."""
        if not self.activa():
            return None
        carpeta = _carpeta_del_registro(solo_en_curso=True)
        if not carpeta:
            return {"carpeta": "", "parada": False}
        ahora = time.time()
        if ahora - self._medida[0] >= 5:
            total = _bytes_de(carpeta)
            if total > self._medida[1]:
                self._crecio = ahora
            self._medida = (ahora, total)
        return {"carpeta": str(carpeta), "parada": ahora - self._crecio > SEGUNDOS_SIN_CRECER}


def carpeta_en_curso() -> Path | None:
    """La carpeta de la grabación que está en marcha ahora (aunque la haya lanzado otra copia de la app), o None."""
    return _carpeta_del_registro(solo_en_curso=True) if _cerrojo_ocupado() else None


def _carpeta_del_registro(solo_en_curso: bool = False) -> Path | None:
    try:
        texto = RUTA_LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"GRABANDO en (.+)", texto)
    if not m or (solo_en_curso and "TERMINADO" in texto):
        return None
    return Path(m.group(1).strip())


def inicio_de_series(carpeta: str | Path) -> dict[int, float]:
    """{serie: cuándo empezó (segundos del reloj)} de cada serie de trozos que hay en una grabación.

    ffmpeg se relanza a media partida si se corta (p. ej. al cambiar la resolución) y cada arranque es otra
    serie: r01_seg_*.mkv, r02_seg_*.mkv... El grabador apunta cuándo empieza cada una en series.json; en las
    grabaciones de antes no está y vale la fecha de creación del primer trozo de la serie, que es casi lo mismo.
    """
    carpeta = Path(carpeta)
    try:
        apuntadas = {int(n): float(t) for n, t in json.loads((carpeta / SERIES).read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        apuntadas = {}
    series: dict[int, float] = {}
    for primero in carpeta.glob("r*_seg_000.mkv"):
        m = re.fullmatch(r"r(\d+)_seg_000\.mkv", primero.name)
        if not m:
            continue
        n = int(m.group(1))
        try:
            series[n] = apuntadas[n] if n in apuntadas else primero.stat().st_birthtime
        except OSError:
            pass
    return series


def _cerrojo_ocupado() -> bool:
    """El proceso de grabación tiene cogido el cerrojo mientras vive."""
    try:
        with open(RUTA_CERROJO, "a") as f:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            return False
    except OSError:
        return False


def _bytes_de(carpeta: str | Path) -> int:
    # El tamaño que da el listado de la carpeta va atrasado en el trozo que se está escribiendo;
    # hay que abrir cada archivo para saber cuánto ocupa de verdad.
    total = 0
    for f in Path(carpeta).glob("*.mkv"):
        try:
            with open(f, "rb") as a:
                total += a.seek(0, 2)
        except OSError:
            pass
    return total


# --- piezas del proceso de grabación -------------------------------------------------------------------
def buscar_ffmpeg() -> str | None:
    """El ffmpeg que va con la app empaquetada; si no, el instalado con winget o el del PATH."""
    candidatos = [config.RAIZ / "ffmpeg" / "ffmpeg.exe"]
    if getattr(sys, "frozen", False):
        candidatos.insert(0, Path(sys.executable).parent / "ffmpeg" / "ffmpeg.exe")
    paquetes = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    candidatos += sorted(paquetes.glob("Gyan.FFmpeg_*/*/bin/ffmpeg.exe"))
    for c in candidatos:
        if c.is_file():
            return str(c)
    return shutil.which("ffmpeg")


class _GUID(ctypes.Structure):
    """El GUID de Windows (carpetas conocidas, interfaces COM)."""

    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]


def carpeta_videos() -> Path:
    """Vídeos del usuario (aunque esté movida a OneDrive u otro disco)."""
    videos = _GUID(0x18989B1D, 0x99B5, 0x455B, (ctypes.c_ubyte * 8)(0x84, 0x1C, 0xAB, 0x7C, 0x74, 0xE4, 0xDD, 0xFC))
    ruta = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(videos), 0, None, ctypes.byref(ruta)) == 0:
            try:
                if ruta.value:
                    return Path(ruta.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(ruta)
    except (OSError, AttributeError):
        pass
    return Path.home() / "Videos"


def ventana_juego() -> int:
    ventana: int = ctypes.windll.user32.FindWindowW(CLASE_JUEGO, None)
    return ventana


class _DescSalida(ctypes.Structure):
    """DXGI_OUTPUT_DESC: el nombre, el rectángulo y el monitor de una salida de la gráfica."""

    _fields_ = [
        ("nombre", ctypes.c_wchar * 32),
        ("rect", wt.RECT),
        ("unida", wt.BOOL),
        ("giro", ctypes.c_int),
        ("monitor", wt.HMONITOR),
    ]


def _metodo(obj: Any, indice: int, *tipos: Any) -> Any:
    """El método número indice de la tabla de un objeto COM (DXGI no tiene otra forma de llamarse desde ctypes)."""
    tabla = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(tabla[indice])


def _soltar(obj: Any) -> None:
    if obj:
        _metodo(obj, 2)(obj)  # Release


def salida_del_juego() -> int:
    """Número de pantalla (salida DXGI de la gráfica principal) en la que está el juego; 0 si no se sabe.

    ffmpeg (ddagrab) numera las pantallas así, que no siempre coincide con el orden de Windows.
    """
    hwnd = ventana_juego()
    if not hwnd:
        return 0
    monitor = ctypes.windll.user32.MonitorFromWindow(hwnd, 2)
    iid = _GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))  # IDXGIFactory1
    fabrica, adaptador = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(fabrica)) != 0:
            return 0
        if (
            _metodo(fabrica, 12, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(fabrica, 0, ctypes.byref(adaptador)) != 0
        ):  # EnumAdapters1
            return 0
        for i in range(8):
            salida = ctypes.c_void_p()
            if (
                _metodo(adaptador, 7, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(adaptador, i, ctypes.byref(salida)) != 0
            ):  # EnumOutputs
                break
            desc = _DescSalida()
            _metodo(salida, 7, ctypes.POINTER(_DescSalida))(salida, ctypes.byref(desc))  # GetDesc
            _soltar(salida)
            if desc.monitor == monitor:
                return i
    except OSError:
        return 0
    finally:
        _soltar(adaptador)
        _soltar(fabrica)
    return 0


def elegir_codificador(ffmpeg: str, modo: str) -> tuple[str, list[str]]:
    """(nombre, argumentos) del codificador: el de la gráfica que funcione o, si no, el procesador."""
    if modo == "cpu":
        return "procesador", CPU
    for nombre, args in CODIFICADORES.items():
        prueba = [
            ffmpeg,
            "-hide_banner",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=1280x720:r=30",
            "-frames:v",
            "5",
            *args,
            "-f",
            "null",
            "-",
        ]
        try:
            if subprocess.run(prueba, capture_output=True, timeout=20, creationflags=SIN_VENTANA).returncode == 0:
                return nombre, args
        except (OSError, subprocess.SubprocessError):
            pass
    return "procesador", CPU


def carpeta_base() -> Path:
    """Vídeos\\LoL-coach: donde van las partidas grabadas."""
    return carpeta_videos() / CARPETA_BASE


def trozos(carpeta: str | Path) -> list[Path]:
    """Los trozos del vídeo de una partida (rNN_seg_KKK.mkv), en orden: por serie y, dentro, por trozo."""
    encontrados: list[tuple[int, int, Path]] = []
    try:
        for f in Path(carpeta).iterdir():
            m = TROZO.fullmatch(f.name)
            if m and f.is_file():
                encontrados.append((int(m.group(1)), int(m.group(2)), f))
    except OSError:
        return []
    return [f for _, _, f in sorted(encontrados)]


def partidas_grabadas(base: Path) -> list[Path]:
    """Las carpetas de partidas grabadas (AAAA-MM-DD_partidaN), de la más vieja a la más nueva.

    Por el nombre, no por la fecha de la carpeta: esa cambia cada vez que se borra o se añade algo dentro.
    """
    carpetas: list[tuple[str, int, Path]] = []
    try:
        for c in base.iterdir():
            m = PARTIDA.fullmatch(c.name)
            if m and c.is_dir():
                carpetas.append((m.group(1), int(m.group(2)), c))
    except OSError:
        return []
    return [c for _, _, c in sorted(carpetas)]


def tamano(ruta: Path | None) -> int:
    """Lo que ocupa una carpeta con todo lo de dentro, en bytes (0 si no existe)."""
    if not ruta:
        return 0
    total = 0
    try:
        for f in ruta.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                pass
    except OSError:
        pass
    return total


def borrar_trozos(carpeta: Path) -> int:
    """Borra el vídeo entero de una partida (sus trozos). Se quedan la revisión y los clips de tus muertes.

    Devuelve los bytes que se han liberado: un trozo abierto en otro programa no se puede borrar y se queda.
    """
    libre = 0
    for f in trozos(carpeta):
        try:
            tam = f.stat().st_size
            f.unlink()
        except OSError as e:
            logger.warning("No se pudo borrar %s: %s", f, e)
            continue
        libre += tam
    return libre


def limpiar(base: Path, max_gb: float, actual: Path | None = None) -> list[str]:
    """Hace sitio hasta que todas las partidas grabadas juntas ocupen menos de max_gb. Devuelve lo que ha borrado.

    Primero, el vídeo entero de las partidas más viejas (2-3 GB cada una): se quedan su revisión y los clips de tus
    muertes, que ocupan unos megas. Solo si con eso no basta se borran carpetas enteras, también de las más viejas.
    Nunca la que se está grabando (actual) ni la anterior, que puede estar aún esperando a sus clips.
    """
    if not max_gb or not math.isfinite(max_gb) or max_gb <= 0:
        return []  # sin un tope que valga no se borra nada (con NaN, «total <= tope» nunca se cumplía)
    tope = max_gb * 1024**3
    carpetas = [c for c in partidas_grabadas(base) if c != actual][:-1]
    total = sum(tamano(c) for c in partidas_grabadas(base))
    hecho: list[str] = []
    for c in carpetas:
        if total <= tope:
            return hecho
        libre = borrar_trozos(c)
        if libre:
            total -= libre
            hecho.append(f"{c.name} (el vídeo)")
    for c in carpetas:
        if total <= tope:
            break
        tam = tamano(c)
        shutil.rmtree(c, ignore_errors=True)
        total -= tam - tamano(c)  # lo que no se haya podido borrar sigue ocupando
        hecho.append(f"{c.name} (entera)")
    return hecho


def apuntar_serie(carpeta: str | Path, serie: int, cuando: float) -> None:
    """Apunta en series.json de la grabación cuándo empezó una serie (segundos del reloj)."""
    ruta = Path(carpeta) / SERIES
    try:
        series = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        series = {}
    if not isinstance(series, dict):
        series = {}
    series[str(serie)] = round(cuando, 3)
    config.escribir_atomico(ruta, json.dumps(series))


# --- el proceso de grabación ("deepprep --grabar") -------------------------------------------------------
def grabar(cfg: Cfg, espera_min: float = 5, max_min: float = 100, prueba_seg: float = 0) -> None:
    """Espera a la partida, la graba y para al acabar. Escribe lo que hace en grabacion.log.

    prueba_seg: graba ese rato sin esperar al juego (para comprobar que funciona).
    """
    # El cerrojo se queda cogido mientras dura la grabación: así la app sabe que hay una en marcha.
    with open(RUTA_CERROJO, "a") as cerrojo:
        try:
            msvcrt.locking(cerrojo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return  # ya hay otro grabando
        _grabar(cfg, espera_min, max_min, prueba_seg)


def _grabar(cfg: Cfg, espera_min: float, max_min: float, prueba_seg: float) -> None:
    with open(RUTA_LOG, "w", encoding="utf-8", buffering=1) as log:
        ffmpeg = buscar_ffmpeg()
        if not ffmpeg:
            log.write("No encuentro ffmpeg; no se graba.\n")
            return
        if not prueba_seg and not _esperar_al_juego(espera_min):
            log.write(f"No ha empezado ninguna partida en {espera_min} min; no se ha grabado nada.\n")
            return
        base, carpeta = _carpeta_nueva(prueba_seg)
        stop = base / "STOP"
        stop.unlink(missing_ok=True)
        nombre, args = elegir_codificador(ffmpeg, cfg.get("grabacion_codificador", "auto"))
        salida = salida_del_juego()
        log.write(f"GRABANDO en {carpeta}\n")
        log.write(f"Pantalla {salida}, codificador: {nombre}\n")

        empezo = time.time()

        def seguir() -> bool:
            if prueba_seg:
                return time.time() - empezo < prueba_seg
            return bool(ventana_juego()) and not stop.exists() and time.time() - empezo < max_min * 60

        # ffmpeg se corta si cambia la resolución: se relanza mientras dure la partida (cada arranque, otra serie). Pero si
        # se corta nada más arrancar una y otra vez (la captura de pantalla no va en este PC, el codificador falla...),
        # no va a grabar: hasta ahora se relanzaba hasta 199 veces, cada pocos segundos, mientras durara la partida.
        seguidos = 0
        for arranque in range(1, 200):
            if not seguir():
                break
            dura = _grabar_serie(_orden_grabacion(ffmpeg, salida, args, carpeta, arranque), carpeta, arranque, log, seguir)
            seguidos = seguidos + 1 if dura < SERIE_CORTA_S and seguir() else 0
            if seguidos >= FALLOS_SEGUIDOS:
                log.write(f"ffmpeg se ha cortado nada más arrancar {seguidos} veces seguidas; esta partida no se graba.\n")
                break
        borradas = [] if prueba_seg else limpiar(base, cfg.get("grabacion_max_gb", 0), actual=carpeta)
        if borradas:
            log.write(f"Borrado por espacio: {', '.join(borradas)}\n")
        log.write(f"TERMINADO: {round((time.time() - empezo) / 60, 1)} min\n")


def _esperar_al_juego(espera_min: float) -> bool:
    """Espera a que se abra la ventana del juego. False si en espera_min minutos no ha empezado ninguna partida."""
    inicio = time.time()
    while not ventana_juego():
        if time.time() - inicio > espera_min * 60:
            return False
        time.sleep(2)
    return True


def _carpeta_nueva(prueba_seg: float) -> tuple[Path, Path]:
    """(Vídeos\\LoL-coach, la carpeta de esta grabación): AAAA-MM-DD_partidaN, o AAAA-MM-DD_prueba en una prueba."""
    base = carpeta_base()
    base.mkdir(parents=True, exist_ok=True)
    hoy = datetime.date.today().isoformat()
    n = 1
    while (base / f"{hoy}_partida{n}").exists():
        n += 1
    carpeta = base / (f"{hoy}_prueba" if prueba_seg else f"{hoy}_partida{n}")
    carpeta.mkdir(exist_ok=True)
    (carpeta / SERIES).unlink(missing_ok=True)  # la de prueba se reutiliza: fuera las series de la vez anterior
    return base, carpeta


def _orden_grabacion(ffmpeg: str, salida: int, args: list[str], carpeta: Path, arranque: int) -> list[str]:
    """ffmpeg grabando la pantalla salida en trozos de 5 minutos: rNN_seg_000.mkv, rNN_seg_001.mkv..."""
    return [
        ffmpeg,
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"ddagrab=output_idx={salida}:framerate=30,hwdownload,format=bgra",
        "-t",
        "6000",
        *args,
        "-g",
        "60",
        "-f",
        "segment",
        "-segment_time",
        "300",
        "-reset_timestamps",
        "1",
        str(carpeta / f"r{arranque:02d}_seg_%03d.mkv"),
    ]


def _grabar_serie(orden: list[str], carpeta: Path, arranque: int, log: IO[str], seguir: Callable[[], bool]) -> float:
    """Graba una serie de trozos hasta que ffmpeg se corte o ya no haya que seguir (y entonces lo cierra bien).

    Devuelve cuántos segundos ha durado la serie."""
    cuando = time.time()
    p = subprocess.Popen(
        orden, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, creationflags=SIN_VENTANA | PRIORIDAD_BAJA
    )
    # Con esto la revisión sabe en qué serie y en qué trozo cae cada momento de la partida.
    try:
        apuntar_serie(carpeta, arranque, cuando)
    except OSError as e:
        log.write(f"No se pudo apuntar cuándo empieza la serie {arranque}: {e}\n")
    while p.poll() is None:
        if not seguir():
            try:
                p.communicate(b"q", timeout=10)  # cierre limpio del vídeo
            except (subprocess.TimeoutExpired, OSError, ValueError):
                p.kill()
            break
        time.sleep(2)
    dura = time.time() - cuando
    time.sleep(3)
    return dura
