"""Caché local en SQLite. Las partidas no cambian nunca: las tuyas se guardan para siempre y las de los demás, unos meses
(Cache.podar, que también quita lo que caduca en horas).

En memoria solo se quedan las últimas que se han usado: la app está siempre en marcha y, si no, crecería sin
parar (cada partida que miras trae las de diez jugadores). Las demás se vuelven a leer de la base al pedirlas.
"""

from collections import OrderedDict
from collections.abc import Collection
from pathlib import Path
from typing import Any

from .almacen import BaseSQLite, desempaquetar, empaquetar
from .tipos import Linea, Partida

# Unos 18 KB por partida y 65 KB por línea de tiempo en memoria: caben de sobra tus partidas de la temporada y
# las de varias partidas seguidas sin pasar de unos 55 MB.
MAX_PARTIDAS = 2000
MAX_LINEAS = 300
# Lo del clave/valor que caduca en horas (la liga, las maestrías y la lista de partidas de cada jugador de cada partida, y
# cuándo se bajó tu historial): unas 30 entradas por partida que nadie vuelve a leer pasadas esas horas.
CADUCAN = ("liga:", "maestrias:", "ids:", "sync:")
# Del clave/valor, lo único que se queda si cambia la clave de aplicación (vaciar): tus revisiones (Riot no guarda para
# siempre las partidas de las que salen), las que faltan por hacer y tu objetivo.
SE_QUEDAN = ("revision:%", "revisiones", "revisiones_pendientes", "objetivo")
# Partidas que se quitan de una vez al podar (y parámetros de una consulta, muy por debajo del tope de SQLite).
POR_TANDA = 500


class _Recientes:
    """Diccionario que se queda con los `maximo` últimos usados. No es seguro entre hilos: lo protege el de Cache."""

    def __init__(self, maximo: int) -> None:
        self.maximo = maximo
        self._datos: OrderedDict[str, Any] = OrderedDict()

    def __len__(self) -> int:
        return len(self._datos)

    def get(self, clave: str) -> Any:
        valor = self._datos.get(clave)
        if valor is not None:
            self._datos.move_to_end(clave)
        return valor

    def poner(self, clave: str, valor: Any) -> None:
        self._datos[clave] = valor
        self._datos.move_to_end(clave)
        while len(self._datos) > self.maximo:
            self._datos.popitem(last=False)

    def quitar(self, clave: str) -> None:
        self._datos.pop(clave, None)

    def clear(self) -> None:
        self._datos.clear()


class Cache(BaseSQLite):
    """Partidas y líneas de tiempo reducidas (para siempre) y el clave/valor con caducidad de la app."""

    ESQUEMA = """
        CREATE TABLE IF NOT EXISTS partidas (id TEXT PRIMARY KEY, creacion INTEGER, cola INTEGER, datos BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS partida_jugador (puuid TEXT, id TEXT, creacion INTEGER, cola INTEGER,
            PRIMARY KEY (puuid, id));
        CREATE INDEX IF NOT EXISTS ix_pj ON partida_jugador (puuid, creacion DESC);
        CREATE TABLE IF NOT EXISTS lineas (id TEXT PRIMARY KEY, datos BLOB NOT NULL);
    """

    def __init__(self, ruta: str | Path) -> None:
        super().__init__(ruta)
        # Sin esperar al disco en cada partida que se guarda: la carga de una trae unas 250 seguidas, ya con el juego abierto.
        # Si se va la luz se pueden perder las últimas, nunca romperse la base, y Riot las vuelve a dar (kv_set, aparte).
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._partidas = _Recientes(MAX_PARTIDAS)
        self._lineas = _Recientes(MAX_LINEAS)

    # --- partidas ------------------------------------------------------------------
    def partida(self, id_: str) -> Partida | None:
        with self._lock:
            red: Partida | None = self._partidas.get(id_)
            if red is not None:
                return red
            fila = self._db.execute("SELECT datos FROM partidas WHERE id=?", (id_,)).fetchone()
            if not fila:
                return None
            red = desempaquetar(fila[0])
            self._partidas.poner(id_, red)
            return red

    def guardar_partida(self, red: Partida) -> None:
        with self._lock:
            self._partidas.poner(red["id"], red)
            self._db.execute(
                "INSERT OR REPLACE INTO partidas (id, creacion, cola, datos) VALUES (?,?,?,?)",
                (red["id"], red["creacion"], red["cola"], empaquetar(red)),
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO partida_jugador (puuid, id, creacion, cola) VALUES (?,?,?,?)",
                [(j["puuid"], red["id"], red["creacion"], red["cola"]) for j in red["jug"] if j.get("puuid")],
            )
            self._db.commit()

    def partidas_de(self, puuid: str, desde: int = 0, limite: int = 1000) -> list[Partida]:
        """Partidas guardadas de un jugador, de la más reciente a la más antigua."""
        with self._lock:
            ids = [
                f[0]
                for f in self._db.execute(
                    "SELECT id FROM partida_jugador WHERE puuid=? AND creacion>=? ORDER BY creacion DESC LIMIT ?",
                    (puuid, desde, limite),
                )
            ]
        return [p for p in (self.partida(i) for i in ids) if p]

    # --- líneas de tiempo ----------------------------------------------------------
    def linea(self, id_: str) -> Linea | None:
        with self._lock:
            red: Linea | None = self._lineas.get(id_)
            if red is not None:
                return red
            fila = self._db.execute("SELECT datos FROM lineas WHERE id=?", (id_,)).fetchone()
            if not fila:
                return None
            red = desempaquetar(fila[0])
            self._lineas.poner(id_, red)
            return red

    def guardar_linea(self, red: Linea) -> None:
        with self._lock:
            self._lineas.poner(red["id"], red)
            self._db.execute("INSERT OR REPLACE INTO lineas (id, datos) VALUES (?,?)", (red["id"], empaquetar(red)))
            self._db.commit()

    def kv_set(self, clave: str, valor: Any) -> None:
        """Lo que Riot no puede volver a dar (tus revisiones, las que faltan, tu objetivo) sí espera a estar en el disco."""
        if clave.startswith(CADUCAN):
            super().kv_set(clave, valor)
            return
        with self._lock:
            self._db.commit()  # con algo a medias (una escritura que falló) no se puede cambiar
            self._db.execute("PRAGMA synchronous=FULL")
            try:
                super().kv_set(clave, valor)
            finally:
                self._db.execute("PRAGMA synchronous=NORMAL")

    # --- lo que ocupa -------------------------------------------------------------------
    def podar(self, mias: Collection[str], antes_de_ms: int, kv_antes_de: float) -> tuple[int, int]:
        """Quita lo que ya no sirve y devuelve cuántas (partidas, entradas del clave/valor) ha quitado.

        - Las partidas de otros de antes de antes_de_ms, con sus líneas de tiempo. Son de los historiales de los diez de
          partidas ya pasadas (unas 200 por partida, con unas 50 líneas de tiempo): sin esto, cache.db no paraba de
          crecer. Si alguna vuelve a hacer falta (entre las últimas 20 de alguien), se pide otra vez.
        - Las tuyas (en las que sale alguna cuenta de mias) se quedan siempre: son tu temporada y tus revisiones. Sin
          tus cuentas no se sabe cuáles son, así que no se quita ninguna partida.
        - Del clave/valor, lo que caduca en horas (CADUCAN) y se guardó antes de kv_antes_de: si no, se quedaba ahí.
        """
        mias = list(mias)
        fuera: list[str] = []
        if mias:
            marcas = ",".join("?" * len(mias))
            with self._lock:
                fuera = [
                    i
                    for (i,) in self._db.execute(
                        f"""SELECT id FROM partidas WHERE creacion < ?
                            AND id NOT IN (SELECT id FROM partida_jugador WHERE puuid IN ({marcas}))""",
                        (antes_de_ms, *mias),
                    )
                ]
            # En tandas, soltando la base entre una y otra: la primera vez son meses de partidas (unos 5 s de golpe con
            # 150 MB), y mientras tanto el panel también la usa.
            for i in range(0, len(fuera), POR_TANDA):
                trozo = fuera[i : i + POR_TANDA]
                en = ",".join("?" * len(trozo))
                with self._lock:
                    for tabla in ("lineas", "partida_jugador", "partidas"):
                        self._db.execute(f"DELETE FROM {tabla} WHERE id IN ({en})", trozo)
                    self._db.commit()
                    for id_ in trozo:
                        self._partidas.quitar(id_)
                        self._lineas.quitar(id_)
        caducan = " OR ".join("clave LIKE ?" for _ in CADUCAN)
        with self._lock:
            kv = self._db.execute(
                f"DELETE FROM kv WHERE ts < ? AND ({caducan})", (kv_antes_de, *(f"{c}%" for c in CADUCAN))
            ).rowcount
            self._db.commit()
        return len(fuera), kv

    def vaciar(self) -> None:
        """Borra todo menos tus revisiones (SE_QUEDAN). Hace falta si cambia la clave de aplicación, porque los PUUID
        dependen de ella."""
        with self._lock:
            self._partidas.clear()
            self._lineas.clear()
            for tabla in ("partidas", "partida_jugador", "lineas"):
                self._db.execute(f"DELETE FROM {tabla}")
            fuera = " AND ".join("clave NOT LIKE ?" for _ in SE_QUEDAN)
            self._db.execute(f"DELETE FROM kv WHERE {fuera}", SE_QUEDAN)
            self._db.commit()
