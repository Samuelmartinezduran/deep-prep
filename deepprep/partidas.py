"""Las partidas y líneas de tiempo que usa la app (de la caché o de Riot) y tus clasificatorias de la temporada."""

import datetime
import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

from . import analisis as an
from .cache import Cache
from .constantes import LIGA_COLA
from .riot import Cliente
from .tipos import Cancelada, Linea, Partida, Sync

logger = logging.getLogger(__name__)

# Tus campeones por posición (el pool) se recalculan como mucho cada tanto.
CADA_POOL_S = 600
# Lo que se espera a que otro hilo acabe de traer la misma partida.
ESPERA_AJENA_S = 60


class _Peticion:
    """Algo que se está pidiendo. completa: acabó de pedirse (aunque no exista); si no, falló o se canceló."""

    def __init__(self) -> None:
        self.fin = threading.Event()
        self.completa = False


class Partidas:
    """Trae partidas y líneas de tiempo sin pedir dos veces la misma a la vez, y lleva tu historial de la temporada.

    cuentas: tus cuentas (puuid -> 'Nombre#TAG'), el mismo diccionario que va llenando Cuentas.
    """

    def __init__(self, cache: Cache, cliente: Cliente, cuentas: dict[str, str], inicio_temporada: str) -> None:
        self.cache = cache
        self.cliente = cliente
        self.cuentas = cuentas
        self.inicio_temporada_ms = int(datetime.datetime.fromisoformat(inicio_temporada).timestamp() * 1000)
        self.sync: Sync = {"hechas": 0, "total": 0}  # partidas propias que faltan por bajar
        self._lock = threading.RLock()
        self._en_curso: dict[str, _Peticion] = {}
        self._mias: tuple[Any, list[Partida]] = (None, [])  # (marca, partidas) de la última vez
        self._pool: tuple[float, list[tuple[int, str]]] = (0.0, [])
        self._habitual: tuple[float, str] = (0.0, "")

    # --- datos compartidos ------------------------------------------------------------------
    def _una_vez(self, clave: str, fn: Callable[[], None], cancelada: Cancelada | None = None) -> None:
        """Evita pedir lo mismo dos veces a la vez (dos jugadores que comparten partida).

        Quien espera se queda sin nada si el otro se cancela (es de una partida que ya no se mira) o falla: entonces la
        pide él. También si el otro tarda más de ESPERA_AJENA_S (una petición de fondo sin cuota)."""
        mia = _Peticion()
        while True:
            with self._lock:
                ajena = self._en_curso.setdefault(clave, mia)
            if ajena is mia:
                break
            a_tiempo = ajena.fin.wait(ESPERA_AJENA_S)
            if ajena.completa or (cancelada and cancelada()):
                return
            if not a_tiempo:
                fn()
                return
        try:
            fn()
            mia.completa = not (cancelada and cancelada())
        finally:
            with self._lock:
                self._en_curso.pop(clave, None)
            mia.fin.set()

    def traer_partida(self, id_: str, cancelada: Cancelada | None = None, fondo: bool = False) -> Partida | None:
        def pedir() -> None:
            if self.cache.partida(id_):
                return
            m = self.cliente.partida(id_, fondo=fondo, cancelada=cancelada)
            if m:
                try:
                    self.cache.guardar_partida(an.reducir_partida(m))
                except (KeyError, TypeError) as e:
                    logger.warning("Partida %s con formato inesperado: %r", id_, e)

        if not self.cache.partida(id_):
            self._una_vez(f"p:{id_}", pedir, cancelada)
        return self.cache.partida(id_)

    def traer_linea(self, id_: str, cancelada: Cancelada | None = None) -> Linea | None:
        def pedir() -> None:
            if self.cache.linea(id_):
                return
            t = self.cliente.linea(id_, cancelada=cancelada)
            if t:
                try:
                    self.cache.guardar_linea(an.reducir_linea(t))
                except (KeyError, TypeError) as e:
                    logger.warning("Línea de tiempo %s con formato inesperado: %r", id_, e)

        if not self.cache.linea(id_):
            self._una_vez(f"l:{id_}", pedir, cancelada)
        return self.cache.linea(id_)

    # --- tus partidas -------------------------------------------------------------------------
    def mis_partidas(self, cola: int | None = None) -> list[Partida]:
        """Clasificatorias propias de la temporada, de la más reciente a la más antigua.

        Con cola 420, 440 o 710 devuelve solo las de esa cola.
        """
        mias = self.todas_mis_partidas()
        return [m for m in mias if m["cola"] == cola] if cola in LIGA_COLA else mias

    def todas_mis_partidas(self) -> list[Partida]:
        with self._lock:
            marca = (tuple(sorted(self.cuentas)), self.sync["hechas"], int(time.time() // 30))
            if self._mias[0] == marca:
                return self._mias[1]
            vistas: set[str] = set()
            mias: list[Partida] = []
            for puuid in list(self.cuentas):  # otro hilo puede apuntar o quitar una mientras tanto
                for m in self.cache.partidas_de(puuid, desde=self.inicio_temporada_ms):
                    if m["id"] not in vistas and m["cola"] in LIGA_COLA:
                        vistas.add(m["id"])
                        mias.append(m)
            mias.sort(key=lambda m: m["creacion"], reverse=True)
            self._mias = (marca, mias)
            return mias

    def pool(self) -> list[tuple[int, str]]:
        """Tus campeones por posición (de tus clasificatorias de la temporada); se recalcula cada 10 min."""
        if time.time() - self._pool[0] > CADA_POOL_S:
            self._pool = (time.time(), an.pool_de(self.mis_partidas(), set(self.cuentas)))
        return self._pool[1]

    def posicion_habitual(self) -> str:
        """La posición que más juegas (en tus clasificatorias de la temporada), o '' sin partidas; cada 10 min."""
        if time.time() - self._habitual[0] > CADA_POOL_S:
            cuenta = Counter(j["pos"] for m in self.mis_partidas() for j in m["jug"] if j["puuid"] in self.cuentas and j["pos"])
            self._habitual = (time.time(), cuenta.most_common(1)[0][0] if cuenta else "")
        return self._habitual[1]

    def sincronizar(self, puuid: str, ocupada: Callable[[], bool] = lambda: False) -> None:
        """Baja las clasificatorias de la temporada de una cuenta propia, sin estorbar a una partida en curso.

        ocupada: si hay una partida cargándose; mientras tanto se espera.
        """
        if self.cache.kv_get(f"sync:{puuid}", max_edad=1800) is not None:
            return
        ids: list[str] = []
        inicio = 0
        while True:
            pagina = self.cliente.ids_partidas(
                puuid, tipo="ranked", inicio=inicio, n=100, desde=self.inicio_temporada_ms // 1000, fondo=True
            )
            ids += pagina
            if len(pagina) < 100 or inicio >= 900:
                break
            inicio += 100
        faltan = [i for i in ids if not self.cache.partida(i)]
        self.sync = {"hechas": 0, "total": len(faltan)}
        for id_ in faltan:
            while ocupada():
                time.sleep(2)
            self.traer_partida(id_, fondo=True)
            self.sync["hechas"] += 1
        self.cache.kv_set(f"sync:{puuid}", len(ids))
