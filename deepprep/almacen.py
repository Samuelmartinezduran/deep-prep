"""Lo común de las bases SQLite de la app (cache.db y duelos.db).

Una conexión que comparten los hilos (con su cerrojo), una tabla kv de valores JSON con la hora a la que se
guardaron (para la caducidad) y los datos grandes guardados como JSON comprimido.
"""

import json
import sqlite3
import threading
import time
import zlib
from pathlib import Path
from typing import Any

ESQUEMA_KV = "CREATE TABLE IF NOT EXISTS kv (clave TEXT PRIMARY KEY, valor TEXT NOT NULL, ts REAL NOT NULL);"
# Lo que se deja el archivo -wal después de cada checkpoint. Sin tope, se queda del tamaño de la escritura más grande
# que haya habido (un VACUUM, una poda grande): había duelos.db-wal de 90 MB.
TOPE_WAL = 32 * 2**20
# Bytes libres en una base a partir de los que vale la pena un VACUUM (SQLite no devuelve a Windows lo que se borra).
COMPACTAR_DESDE = 64 * 2**20


def empaquetar(obj: Any) -> bytes:
    return zlib.compress(json.dumps(obj, separators=(",", ":")).encode("utf-8"))


def desempaquetar(blob: bytes) -> Any:
    return json.loads(zlib.decompress(blob).decode("utf-8"))


class BaseSQLite:
    """Base SQLite con su tabla kv. ESQUEMA: las tablas propias de cada base, que se crean al abrirla.

    espera: segundos que espera SQLite si otro proceso tiene la base bloqueada.
    """

    ESQUEMA = ""

    def __init__(self, ruta: str | Path, espera: float = 5.0) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(ruta), check_same_thread=False, timeout=espera)
        with self._lock:
            self._db.executescript(
                f"PRAGMA journal_mode=WAL;\nPRAGMA journal_size_limit={TOPE_WAL};\n{ESQUEMA_KV}\n{self.ESQUEMA}"
            )
            self._db.commit()

    def compactar_si_sobra(self) -> bool:
        """VACUUM si más de una cuarta parte de la base (y más de COMPACTAR_DESDE) está libre. Devuelve si lo ha hecho.

        SQLite no devuelve a Windows el espacio de lo que se borra: lo reutiliza. Tras una poda normal no hace falta,
        porque lo libre se vuelve a llenar; sí tras la primera, que quita de golpe lo de meses.
        """
        with self._lock:
            libres = self._db.execute("PRAGMA freelist_count").fetchone()[0]
            total = self._db.execute("PRAGMA page_count").fetchone()[0]
            pagina = self._db.execute("PRAGMA page_size").fetchone()[0]
            if libres * 4 < total or libres * pagina < COMPACTAR_DESDE:
                return False
            self._db.execute("VACUUM")
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return True

    # --- clave/valor con caducidad -------------------------------------------------
    def kv_get(self, clave: str, max_edad: float | None = None) -> Any:
        with self._lock:
            fila = self._db.execute("SELECT valor, ts FROM kv WHERE clave=?", (clave,)).fetchone()
        if not fila or (max_edad is not None and time.time() - fila[1] > max_edad):
            return None
        return json.loads(fila[0])

    def kv_set(self, clave: str, valor: Any) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO kv (clave, valor, ts) VALUES (?,?,?)",
                (clave, json.dumps(valor), time.time()),
            )
            self._db.commit()

    def cerrar(self) -> None:
        with self._lock:
            self._db.close()
