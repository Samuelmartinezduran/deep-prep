"""Después de tu partida: su revisión (cuando Riot la publica), los LP ganados o perdidos y los clips de tus muertes."""

import datetime
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import analisis as an
from . import clips, rutas
from . import duelos as du
from . import progreso as pr
from . import revision as rv
from .base_duelos import BaseDuelos
from .cache import Cache
from .comparador import Comparador
from .constantes import DE_CINCO, FLEXIBLE, LIGA_COLA, SOLO_DUO
from .contraste import contrastar
from .ddragon import Datos
from .grabacion import buscar_ffmpeg, inicio_de_series
from .partidas import Partidas
from .riot import ClaveInvalida, Cliente, ErrorRiot
from .tipos import Json, Linea, Panel, Resultado, Revision

logger = logging.getLogger(__name__)

# Revisiones que se guardan en el índice (las más recientes).
MAX_REVISIONES = 100
CLAVE_OBJETIVO = "objetivo"  # en la caché: el que te has puesto (progreso.nuevo_objetivo)
# En la caché: las partidas acabadas que aún no se han revisado, {id: con qué revisarlas}. Así una revisión no se pierde si
# la app se cierra (o se actualiza) antes de que Riot publique la partida.
CLAVE_PENDIENTES = "revisiones_pendientes"
CADUCA_PENDIENTE_S = 7 * 86400
# Riot suele tardar unos minutos: recién acabada, se pide cada PAUSA_S hasta INTENTOS veces. Si no, una vez cada tanto.
INTENTOS, PAUSA_S = 20, 60.0
RECIEN_ACABADA_S = INTENTOS * PAUSA_S
CADA_REINTENTO_S = 1800
ConQue = tuple[str, Panel | None, Path | None]  # con qué se revisa una partida: tu PUUID, el panel y la grabación
CLAVES_INDICE = ("id", "fecha", "cola", "duracion", "gana", "campeon", "campeon_id", "kda", "icono")


def desfase(carpeta: Path | None, inicio_ms: int | None) -> dict[int, float] | None:
    """Por cada serie de la grabación, segundos grabados antes del 0:00 de la partida: {serie: s}, o None.

    La grabación empieza en la pantalla de carga; si ffmpeg se relanza a media partida (p. ej. al cambiar la
    resolución), esa serie empieza ya jugando y su desfase es negativo.
    """
    if not carpeta or not inicio_ms:
        return None
    series = inicio_de_series(carpeta)
    if not series:
        return None
    return {n: round(inicio_ms / 1000 - t) for n, t in series.items()}


class Revisor:
    """Revisa tus partidas al acabar y guarda las revisiones en la caché (y junto a la grabación, si la hay).

    cuentas: tus cuentas (puuid -> 'Nombre#TAG'). en_partida: si se está jugando otra (los clips esperan a que acabe).
    """

    def __init__(
        self,
        cache: Cache,
        cliente: Cliente,
        datos: Datos,
        duelos: BaseDuelos,
        comparador: Comparador,
        cuentas: dict[str, str],
        partidas: Partidas,
        en_partida: Callable[[], bool],
    ) -> None:
        self.cache = cache
        self.cliente = cliente
        self.datos = datos
        self.duelos = duelos
        self.comparador = comparador
        self.cuentas = cuentas
        self.partidas = partidas
        self._en_partida = en_partida
        self.revisando = 0  # revisiones esperando a que Riot publique la partida (no actualizar mientras)
        self.ultima: str | None = None  # id de la última revisión post-partida terminada
        self._cerrojo = threading.Lock()  # el de las pendientes y las dos de abajo
        self._cerrojo_indice = threading.Lock()  # dos revisiones a la vez: ninguna pisa la fila de la otra
        self._en_marcha: set[str] = set()  # las pendientes que ya tienen su hilo
        self._probadas: dict[str, float] = {}  # cuándo se dejó de intentar cada una

    # --- las pendientes ---------------------------------------------------------------------------------
    def en_segundo_plano(self, game_id: int, puuid: str, panel: Panel, carpeta: Path | None) -> None:
        id_ = self._id(game_id)
        if self._hecha(id_):  # el fin de la misma partida, visto dos veces
            return
        with self._cerrojo:
            self._guardar_pendiente(
                id_,
                {
                    "puuid": puuid,
                    "cuenta": self.cuentas.get(puuid, ""),
                    "panel": panel,
                    "carpeta": str(carpeta) if carpeta else "",
                    "ts": time.time(),
                },
            )
            self._probadas.pop(id_, None)
        self._lanzar(id_, INTENTOS)

    def reanudar(self) -> None:
        """Las que se quedaron a medias (se cerró la app, no había red o la clave no valía), otra vez en marcha."""
        ahora = time.time()
        for id_, p in self._pendientes().items():
            edad = ahora - p["ts"]
            if edad > CADUCA_PENDIENTE_S or self._hecha(id_):
                self._quitar_pendiente(id_)
            elif ahora - self._probadas.get(id_, 0.0) >= CADA_REINTENTO_S:
                self._lanzar(id_, INTENTOS if edad < RECIEN_ACABADA_S else 1)

    def reintentar_ya(self) -> None:
        """La clave vuelve a valer: las pendientes no esperan a que les toque."""
        with self._cerrojo:
            self._probadas.clear()

    def _hecha(self, id_: str) -> bool:
        return any(fila["id"] == id_ for fila in self.cache.kv_get("revisiones") or [])

    def _pendientes(self) -> dict[str, Json]:
        pendientes: dict[str, Json] = self.cache.kv_get(CLAVE_PENDIENTES) or {}
        return pendientes

    def _guardar_pendiente(self, id_: str, p: Json) -> None:
        self.cache.kv_set(CLAVE_PENDIENTES, {**self._pendientes(), id_: p})

    def _quitar_pendiente(self, id_: str) -> None:
        with self._cerrojo:
            pendientes = self._pendientes()
            if pendientes.pop(id_, None):
                self.cache.kv_set(CLAVE_PENDIENTES, pendientes)

    def _lanzar(self, id_: str, intentos: int) -> None:
        with self._cerrojo:
            if id_ in self._en_marcha:
                return
            self._en_marcha.add(id_)
        threading.Thread(target=self._revisar_pendiente, args=(id_, intentos), name="revision", daemon=True).start()

    def _revisar_pendiente(self, id_: str, intentos: int) -> None:
        def guardada() -> float:
            return float((self._pendientes().get(id_) or {}).get("ts", 0.0))

        ts = guardada()
        try:
            self._revisar(id_, lambda crudo: self._con_que(id_, crudo), intentos, PAUSA_S)
        except Exception:  # sigue pendiente: se vuelve a intentar hasta que caduque
            logger.exception("No se pudo revisar %s", id_)
        finally:
            with self._cerrojo:
                self._en_marcha.discard(id_)
                if guardada() == ts:  # si no, la partida seguía y ha acabado mientras tanto: que no espere
                    self._probadas[id_] = time.time()

    def _con_que(self, id_: str, crudo: Json) -> ConQue | None:
        """Con qué se revisa una pendiente, leído cuando ya se tiene la partida: mientras se esperaba, puede haber acabado
        otra vez (con otro panel y otra grabación) o haber cambiado la clave, y con una de otra aplicación tu PUUID es
        otro. Vale el que tenga ahora esa cuenta y, si no se sabe cuál era, la tuya que jugó la partida."""
        p = self._pendientes().get(id_)
        if not p:
            return None
        jugaron = {x.get("puuid") for x in crudo["info"]["participants"]}
        cuentas = list(self.cuentas.items())
        candidatos = [*(x for x, nombre in cuentas if nombre == p["cuenta"]), p["puuid"], *(x for x, _ in cuentas)]
        puuid = next((x for x in candidatos if x in jugaron), p["puuid"])
        return puuid, p["panel"], Path(p["carpeta"]) if p["carpeta"] else None

    # --- la revisión ------------------------------------------------------------------------------------
    def _id(self, game_id: int) -> str:
        # El host es "euw1.api.riotgames.com"; el id de la partida empieza por "EUW1_".
        return f"{self.cliente.plataforma.split('.')[0].upper()}_{game_id}"

    def revisar(
        self,
        game_id: int,
        puuid: str,
        panel: Panel | None,
        carpeta: Path | None,
        intentos: int = INTENTOS,
        pausa: float = PAUSA_S,
    ) -> Revision | None:
        """Espera a que Riot publique la partida (tarda unos minutos), la revisa y la guarda."""
        return self._revisar(self._id(game_id), lambda crudo: (puuid, panel, carpeta), intentos, pausa)

    def _revisar(self, id_: str, con_que: Callable[[Json], ConQue | None], intentos: int, pausa: float) -> Revision | None:
        self.revisando += 1
        try:
            publicada = self._esperar_partida(id_, intentos, pausa)
            if not publicada:
                return None  # sigue pendiente
            crudo, linea = publicada
            con = con_que(crudo)
            if not con:
                return None
            puuid, panel, carpeta = con
            rev = self._revisar_partida(crudo, linea, puuid, panel, carpeta)
            if rev or an.reducir_partida(crudo)["remake"]:
                self._quitar_pendiente(id_)
            else:  # aún no se sabe quién eres en ella (la clave es de otra aplicación): sigue pendiente
                logger.warning("Revisión de %s: ninguna de tus cuentas está en la partida", id_)
            return rev
        finally:
            self.revisando -= 1

    def _esperar_partida(self, id_: str, intentos: int, pausa: float) -> tuple[Json, Json] | None:
        """(la partida, su línea de tiempo) en cuanto Riot las da, o None si se acaban los intentos."""
        crudo: Json | None = None
        linea: Json | None = None
        for intento in range(intentos):
            try:
                crudo = self.cliente.partida(id_, fondo=True)
                linea = self.cliente.linea(id_, fondo=True) if crudo else None
            except (ClaveInvalida, ErrorRiot) as e:  # la clave caducada se puede cambiar mientras tanto
                logger.warning("Revisión de %s: %s", id_, e)
            if crudo and linea:
                break
            if intento < intentos - 1:
                time.sleep(pausa)
        return (crudo, linea) if crudo and linea else None

    def _revisar_partida(
        self, crudo: Json, linea: Json, puuid: str, panel: Panel | None, carpeta: Path | None
    ) -> Revision | None:
        red = an.reducir_partida(crudo)
        if red["remake"]:
            return None
        id_ = red["id"]
        self.cache.guardar_partida(red)
        inicio = crudo["info"].get("gameStartTimestamp")
        desfase_s = desfase(carpeta, inicio)
        rev = rv.revisar(red, rv.reducir_linea_completa(linea), puuid, self.datos.nombre, panel, desfase_s)
        if not rev:
            return None
        rev["referencia"] = self._referencia(crudo, linea, puuid)
        rev["lados"] = self._lados(crudo, linea, panel, rev["equipo"])
        rev["lp"] = self.cambio_lp(puuid, panel, red["cola"])
        rev["carpeta"] = str(carpeta) if carpeta else ""
        # Con esto el reproductor pone el vídeo en el reloj de la partida (grabaciones.desfase_de).
        rev["desfase"] = {str(n): d for n, d in desfase_s.items()} if desfase_s else None
        rev["icono"] = self.datos.icono(rev["campeon_id"])
        self.guardar(rev)
        if carpeta:
            try:
                (carpeta / "panel.json").write_text(json.dumps(panel, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError as e:
                logger.warning("No se pudo guardar el panel junto a la grabación: %s", e)
        self.ultima = id_
        logger.info("Revisión lista: %s", id_)
        if carpeta and desfase_s is not None and rev["muertes"]:
            threading.Thread(target=self.hacer_clips, args=(rev["id"], desfase_s), name="clips", daemon=True).start()
        return rev

    def guardar(self, rev: Revision) -> None:
        self.cache.kv_set(f"revision:{rev['id']}", rev)
        fila = {k: rev[k] for k in CLAVES_INDICE}
        fila["lp"] = (rev.get("lp") or {}).get("cambio")
        with self._cerrojo_indice:
            indice = [fila, *(r for r in (self.cache.kv_get("revisiones") or []) if r["id"] != rev["id"])]
            indice.sort(key=lambda r: r["fecha"], reverse=True)
            self.cache.kv_set("revisiones", indice[:MAX_REVISIONES])
        if rev.get("carpeta"):
            try:
                (Path(rev["carpeta"]) / "revision.json").write_text(
                    json.dumps(rev, ensure_ascii=False, indent=1), encoding="utf-8"
                )
            except OSError as e:
                logger.warning("No se pudo guardar la revisión junto a la grabación: %s", e)

    def cambio_lp(self, puuid: str, panel: Panel | None, cola: int) -> Json | None:
        """Tu liga después de la partida y los LP ganados o perdidos. Riot solo da la de ahora: si no se sabe la de antes o
        no es de justo una partida atrás (se revisa tarde y ya has jugado más), no es la de esta partida y no se dice."""
        tipo = LIGA_COLA.get(cola)
        if not tipo:
            return None
        try:
            entradas = self.cliente.ligas(puuid) or []
        except (ClaveInvalida, ErrorRiot) as e:  # sin los LP, pero la revisión sale
            logger.warning("No se pudo leer la liga tras la partida: %s", e)
            return None
        liga = next((x for x in entradas if x.get("queueType") == tipo), None)
        if not liga:
            return None
        despues = {
            "nivel": liga.get("tier", ""),
            "rank": liga.get("rank", ""),
            "lp": liga.get("leaguePoints", 0),
            "v": liga.get("wins", 0),
            "d": liga.get("losses", 0),
        }
        yo = next((f for f in ((panel or {}).get("equipos") or {}).get("aliado", []) if f.get("soy_yo")), None)
        clave = {SOLO_DUO: "solo", FLEXIBLE: "flex", DE_CINCO: "cinco"}.get(cola, "")
        antes = ((yo or {}).get("liga") or {}).get(clave)
        if not antes or "rank" not in antes or despues["v"] + despues["d"] - antes["v"] - antes["d"] != 1:
            return None
        out: Json = {"lp": despues["lp"], "nivel": despues["nivel"].lower(), "rank": despues["rank"]}
        a = an.valor_liga(antes["nivel"], antes["rank"], antes["lp"])
        b = an.valor_liga(despues["nivel"], despues["rank"], despues["lp"])
        if a is not None and b is not None:
            out["cambio"] = b - a
        return out

    def hacer_clips(self, id_: str, desfase_s: Mapping[int, float]) -> None:
        """Recorta cada muerte de la grabación. Si empieza otra partida, espera a que acabe para no quitarle rendimiento."""
        ffmpeg = buscar_ffmpeg()
        if not ffmpeg:
            return
        rev = self.una(id_)
        if not rev:
            return
        for i, m in enumerate(rev["muertes"]):
            while self._en_partida():
                time.sleep(30)
            ruta = clips.recortar(ffmpeg, rev["carpeta"], i, m, desfase_s)
            if ruta:
                m["clip"] = str(ruta)
        if any(m.get("clip") for m in rev["muertes"]):
            self.guardar(rev)
            logger.info("Clips de las muertes de %s listos", id_)

    def _clip(self, id_: str, i: Any) -> Path | None:
        """El archivo del clip de esa muerte, o None si no lo hay o ya no está."""
        muertes = (self.una(id_) or {}).get("muertes") or []
        ruta = Path(muertes[i].get("clip") or "") if isinstance(i, int) and 0 <= i < len(muertes) else None
        return ruta if ruta and ruta.is_file() else None

    def miniatura(self, id_: str, i: int) -> bytes | None:
        """La imagen (JPEG) del clip de una muerte. Se hace la primera vez que se ve: así también la tienen los de antes."""
        clip = self._clip(id_, i)
        ffmpeg = buscar_ffmpeg() if clip else None
        ruta = clips.miniatura(ffmpeg, clip) if clip and ffmpeg else None
        try:
            return ruta.read_bytes() if ruta else None
        except OSError:
            return None

    def abrir_clip(self, id_: str, i: Any) -> Resultado:
        ruta = self._clip(id_, i)
        if not ruta:
            return {"ok": False, "error": "Ese clip no está (¿se borró la grabación?)."}
        os.startfile(ruta)
        return {"ok": True}

    def abrir_carpeta(self, id_: str) -> Resultado:
        rev = self.una(id_) or {}
        carpeta = Path(rev.get("carpeta") or "")
        if not rev.get("carpeta") or not carpeta.is_dir():
            return {"ok": False, "error": "Esa partida no tiene grabación."}
        os.startfile(carpeta)
        return {"ok": True}

    def rellenar(self) -> None:
        """Las revisiones de antes del mapa de muertes no guardaban dónde moriste: se completa una vez."""
        if self.cache.kv_get("relleno_muertes_v1"):
            return
        for fila in self.cache.kv_get("revisiones") or []:
            rev = self.una(fila["id"])
            if not rev or "equipo" in rev:
                continue
            partida = self.cache.partida(rev["id"])
            yo = next((j for j in (partida or {}).get("jug", []) if j["puuid"] in self.cuentas), None)
            if not yo:
                continue
            try:
                linea = self.cliente.linea(rev["id"], fondo=True)
            except ErrorRiot as e:
                logger.warning("Relleno de %s: %s", rev["id"], e)
                return
            if not linea:
                continue
            kills = {k[0]: k for k in rv.reducir_linea_completa(linea)["kills"] if k[4] == yo["pid"]}
            for m in rev["muertes"]:
                k = kills.get(m.get("ms"))
                if k:
                    m["x"], m["y"] = k[1], k[2]
            rev["equipo"] = yo["equipo"]
            self.cache.kv_set(f"revision:{rev['id']}", rev)
        self.cache.kv_set("relleno_muertes_v1", True)

    def rellenar_oro(self) -> None:
        """Las revisiones de antes de la 2.1 no guardaban la diferencia de oro minuto a minuto (el gráfico de la
        partida): se completa una vez, con la línea de tiempo de cada una (en segundo plano: no frena el panel)."""
        if self.cache.kv_get("relleno_oro_v1"):
            return
        for fila in self.cache.kv_get("revisiones") or []:
            rev = self.una(fila["id"])
            if not rev or rev.get("dif_oro") or "equipo" not in rev:
                continue
            partida = self.cache.partida(rev["id"])
            if not partida:
                continue
            try:
                linea = self.cliente.linea(rev["id"], fondo=True)
            except ErrorRiot as e:
                logger.warning("Relleno del oro de %s: %s", rev["id"], e)
                return  # sin red o sin cuota: otra vez será (no se marca como hecho)
            if not linea:
                continue
            est = rv.reducir_linea_completa(linea)["est"]
            rev["dif_oro"] = an.diferencia_oro(est, {j["pid"]: j["equipo"] for j in partida["jug"]}, rev["equipo"])
            self.cache.kv_set(f"revision:{rev['id']}", rev)
        self.cache.kv_set("relleno_oro_v1", True)

    def rellenar_recorrido(self) -> None:
        """Las revisiones de la 2.2.1 y anteriores no guardaban dónde estabais al empezar: se completa una vez, como el oro."""
        if self.cache.kv_get("relleno_recorrido_v1"):
            return
        for fila in self.cache.kv_get("revisiones") or []:
            rev = self.una(fila["id"])
            if not rev or "recorrido" in rev or "equipo" not in rev:
                continue
            jugadores = (self.cache.partida(rev["id"]) or {}).get("jug", [])
            yo = next((j for j in jugadores if j["equipo"] == rev["equipo"] and j["campeon"] == rev["campeon_id"]), None)
            jr = next((j for j in jugadores if j["equipo"] != rev["equipo"] and j["pos"] == "JUNGLE"), None)
            if not yo or not jr:
                continue
            try:
                linea = self.cliente.linea(rev["id"], fondo=True)
            except ErrorRiot as e:
                logger.warning("Relleno del recorrido de %s: %s", rev["id"], e)
                return  # sin red o sin cuota: otra vez será (no se marca como hecho)
            if not linea:
                continue
            rev["recorrido"] = rv.recorrido(rv.reducir_linea_completa(linea), yo, jr, self.datos.nombre)
            self.cache.kv_set(f"revision:{rev['id']}", rev)
        self.cache.kv_set("relleno_recorrido_v1", True)

    def _referencia(self, crudo: Json, linea: Linea | Json, puuid: str) -> Json | None:
        try:
            registros = du.extraer(crudo, linea, self.datos.legendarios)
        except (KeyError, TypeError, IndexError):
            return None
        mio = next((r for r in registros if r.get("puuid") == puuid), None)
        if not mio:
            return None
        # Solo el tuyo: los otros nueve jugadores no son de Master+ y se mezclarían con los que sí lo son.
        self.duelos.guardar(crudo["metadata"]["matchId"], [dict(mio)], du.fecha(crudo), lista=False)
        ref, nombre = self.comparador.referencia(mio["a"], mio["pos"], mio["b"])
        return du.comparar([mio], ref, mio["pos"], nombre, minimo=3)

    def _lados(self, crudo: Json, linea: Json, panel: Panel | None, equipo: int) -> Json | None:
        """La tabla de top o bot del panel frente a lo que pasó. Si falla, la revisión sale igual, sin ella."""
        tabla = (panel or {}).get("lados")
        if not tabla:
            return None
        try:
            ruta = rutas.extraer(crudo, linea)
            return contrastar(tabla, ruta, equipo, [self.datos.nombre(c) for c in ruta["c"]] if ruta else [])
        except (KeyError, TypeError, IndexError, ValueError) as e:
            logger.warning("Top o bot en la revisión: %r", e)
            return None

    def lista(self) -> Json:
        """Tus revisiones guardadas, las tendencias de la temporada, el mapa de tus muertes y tu progreso."""

        def hora(ms: int) -> int:
            return datetime.datetime.fromtimestamp(ms / 1000).hour

        lista = self.cache.kv_get("revisiones") or []
        revisiones = [self.una(f["id"]) for f in lista]
        return {
            # El índice no guarda la posición: se saca de cada revisión, para poder filtrar.
            "lista": [dict(f, pos=(r or {}).get("pos", "")) for f, r in zip(lista, revisiones, strict=True)],
            "tendencias": rv.tendencias(self.partidas.todas_mis_partidas(), set(self.cuentas), self.datos.nombre, hora),
            "muertes": rv.mapa_muertes(revisiones),
            "progreso": self._progreso(revisiones),
        }

    def _progreso(self, revisiones: list[Revision | None]) -> Json:
        objetivo = self.cache.kv_get(CLAVE_OBJETIVO)
        return pr.calcular(self.partidas.todas_mis_partidas(), set(self.cuentas), revisiones, objetivo)

    def poner_objetivo(self, pos: str, id_: str) -> Resultado:
        """Tu objetivo pasa a ser esa medida en esa posición (solo hay uno: sustituye al que hubiera). Sin id_, se quita."""
        nuevo = pr.nuevo_objetivo(self._progreso([]), pos, id_, int(time.time() * 1000)) if id_ else None
        if id_ and not nuevo:
            return {"ok": False, "error": "Eso ya no sale en contra en tus partidas."}
        self.cache.kv_set(CLAVE_OBJETIVO, nuevo)
        return {"ok": True}

    def una(self, id_: str) -> Revision | None:
        rev: Revision | None = self.cache.kv_get(f"revision:{id_}")
        return rev
