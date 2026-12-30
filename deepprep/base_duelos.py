"""La base de duelos (duelos.db): los registros de los duelos de Master+ (y los tuyos) y las partidas ya miradas.

La llena el recolector (y la revisión, con tus partidas) y la leen el comparador y los ajustes. El análisis de un
duelo, con funciones puras, está en duelos.py. De cada partida de Master+ se guardan además sus primeros minutos
(tabla rutas; ver rutas.py).

Cada registro lleva la fecha de su partida (t, en segundos) y el recolector quita los de hace más de unos días
(podar). Hasta la 2.1.1 se guardaban los diez duelos de cada partida y para siempre: unos 95 MB al día, y casi
nueve de cada diez registros no los leía nada. Esos registros viejos no tienen fecha; reducir() los deja, una vez,
en lo que se lee.

Una partida es de Master+ si jugó alguien que estaba en las listas de Maestro, Gran Maestro o Challenger al recogerla
(o al comprobarla después): columna lista = 1. Las de antes de mirarlo la tienen vacía: no se borran, pero ni los
duelos ni la tabla de los dos lados las cuentan hasta que se comprueban (confirmar).
"""

import json
import sqlite3
import time
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path

from . import config
from .almacen import BaseSQLite, desempaquetar, empaquetar
from .tipos import Json, Registro

RUTA_DB = config.DATOS / "duelos.db"
MARCA_REDUCIDA = "reducida_v1"  # en kv: los registros sin fecha ya se han reducido (o no había)
# Jugadores por consulta con «puuid IN (...)»: muy por debajo del tope de variables de SQLite.
POR_CONSULTA = 500
RUTAS_POR_LECTURA = 2000

TABLA_REG = """
    CREATE TABLE IF NOT EXISTS {} (id TEXT, pos TEXT, a INTEGER, b INTEGER, puuid TEXT, datos BLOB NOT NULL, t REAL,
        lista INTEGER, PRIMARY KEY (id, pos, a));
"""
INDICES_REG = """
    CREATE INDEX IF NOT EXISTS ix_duelo ON reg (a, pos, b);
    CREATE INDEX IF NOT EXISTS ix_puuid ON reg (puuid, a, pos);
"""


class BaseDuelos(BaseSQLite):
    """Los registros de duelos de Master+ (y los tuyos), qué partidas ya se han mirado y el clave/valor."""

    ESQUEMA = f"""
        {TABLA_REG.format("reg")}
        {INDICES_REG}
        CREATE TABLE IF NOT EXISTS vista (id TEXT PRIMARY KEY, util INTEGER, ts REAL);
        CREATE TABLE IF NOT EXISTS rutas (id TEXT PRIMARY KEY, datos BLOB NOT NULL, t REAL NOT NULL, lista INTEGER);
        CREATE INDEX IF NOT EXISTS ix_rutas_t ON rutas (t);
    """

    def __init__(self, ruta: str | Path = RUTA_DB) -> None:
        # El recolector y la app la usan a la vez desde dos procesos (con el recolector suelto): se espera más.
        super().__init__(ruta, espera=30)
        self._db.execute("PRAGMA synchronous=NORMAL")  # como la caché: sin esperar al disco en cada partida
        with self._lock:
            # Una base de antes de la 2.1.2 (t) o de la 3.0 (lista). Añadir una columna no reescribe la tabla: es instantáneo.
            for tabla, columna in (("reg", "t REAL"), ("reg", "lista INTEGER"), ("rutas", "lista INTEGER")):
                if columna.split()[0] not in {fila[1] for fila in self._db.execute(f"PRAGMA table_info({tabla})")}:
                    try:
                        self._db.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna}")
                        self._db.commit()
                    except sqlite3.OperationalError:  # el recolector suelto la ha añadido a la vez
                        pass

    def vista(self, id_: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM vista WHERE id=?", (id_,)).fetchone() is not None

    def marcar(self, id_: str, util: bool) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO vista VALUES (?,?,?)", (id_, int(util), time.time()))
            self._db.commit()

    def guardar(
        self,
        id_: str,
        registros: list[Registro],
        cuando: float | None = None,
        ruta: Json | None = None,
        lista: bool = True,
    ) -> None:
        """Los registros de una partida. cuando: su fecha, en segundos (sin ella, ahora). ruta: sus primeros minutos.
        lista: si jugó alguien de las listas de Master+. Sin registros (solo la ruta) no cuenta como partida con duelos
        (resumen)."""
        t = time.time() if cuando is None else cuando
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO reg (id, pos, a, b, puuid, datos, t, lista) VALUES (?,?,?,?,?,?,?,?)",
                [(id_, r["pos"], r["a"], r["b"], r.pop("puuid", ""), empaquetar(r), t, lista or None) for r in registros],
            )
            if ruta:
                self._db.execute(
                    "INSERT OR REPLACE INTO rutas (id, datos, t, lista) VALUES (?,?,?,?)",
                    (id_, empaquetar(ruta), t, lista or None),
                )
            self._db.execute("INSERT OR REPLACE INTO vista VALUES (?,?,?)", (id_, int(bool(registros)), time.time()))
            self._db.commit()

    # --- cuáles son de Master+ ------------------------------------------------------------------
    def confirmar(self, id_: str) -> None:
        """Una partida ya guardada en la que jugó alguien de las listas: desde ahora cuenta."""
        with self._lock:
            for tabla in ("reg", "rutas"):
                self._db.execute(f"UPDATE {tabla} SET lista = 1 WHERE id = ? AND lista IS NULL", (id_,))
            self._db.commit()

    def confirmar_de(self, puuids: Collection[str]) -> int:
        """Lo mismo con todas las que ya tienen un registro de esos jugadores. De POR_CONSULTA en POR_CONSULTA, soltando la
        base entre una y otra. Devuelve cuántas partidas."""
        lista, n = sorted(puuids), 0
        for i in range(0, len(lista), POR_CONSULTA):
            trozo = lista[i : i + POR_CONSULTA]
            marcas = ",".join("?" * len(trozo))
            with self._lock:
                ids = self._db.execute(
                    f"SELECT DISTINCT id FROM reg WHERE puuid IN ({marcas}) AND lista IS NULL", trozo
                ).fetchall()
                for tabla in ("reg", "rutas"):
                    self._db.executemany(f"UPDATE {tabla} SET lista = 1 WHERE id = ? AND lista IS NULL", ids)
                self._db.commit()
            n += len(ids)
        return n

    # --- lo que ocupa ---------------------------------------------------------------------------
    def podar(self, limite: float, conservar: Collection[str], limite_rutas: float | None = None) -> tuple[int, int]:
        """Quita los registros de partidas de antes de 'limite' (en segundos), salvo los de 'conservar' (tus
        cuentas); las rutas de antes de 'limite_rutas' (sin él, del mismo límite), y las partidas miradas antes de
        'limite' que ya no tienen registros. El recolector no vuelve a pedirlas, porque solo pide partidas de después
        del límite. Devuelve (registros, partidas) quitados.

        Los registros sin fecha (de antes de la 2.1.1) no se tocan: son cosa de reducir().
        """
        marcas = ",".join("?" * len(conservar))
        with self._lock:
            registros = self._db.execute(
                f"DELETE FROM reg WHERE t < ? AND puuid NOT IN ({marcas})", (limite, *conservar)
            ).rowcount
            self._db.execute("DELETE FROM rutas WHERE t < ?", (limite if limite_rutas is None else limite_rutas,))
            vistas = self._db.execute(
                "DELETE FROM vista WHERE ts < ? AND NOT EXISTS (SELECT 1 FROM reg WHERE reg.id = vista.id)", (limite,)
            ).rowcount
            self._db.commit()
        return registros, vistas

    def reducir(self, pool: Collection[tuple[int, str]], mias: Collection[str], otros: Collection[str]) -> bool:
        """Una sola vez: deja en lo que se lee los registros guardados antes de la 2.1.1 (los que no tienen fecha) y
        devuelve a Windows el espacio que queda libre. Devuelve True si había algo que reducir.

        Se quedan los tuyos (mias), los de tus referencias (otros) y, de las partidas de Master+, los duelos de tu
        pool [(campeón, posición)]. De tus partidas, solo los tuyos: los otros nueve jugadores no son de Master+.
        Como fecha se les pone la de cuando se miró la partida, que nunca es anterior a la de la partida.
        Sin pool no se sabe qué se lee, así que no se hace nada.
        """
        if not pool or self.kv_get(MARCA_REDUCIDA):
            return False
        with self._lock:
            viejos = self._db.execute("SELECT 1 FROM reg WHERE t IS NULL LIMIT 1").fetchone() is not None
            if viejos:
                self._reconstruir(pool, list(mias), list(otros))
            self._db.executescript("CREATE INDEX IF NOT EXISTS ix_t ON reg (t);")
            # La marca, al final: si la app se cierra antes de compactar, la próxima vez se compacta.
            self.compactar_si_sobra()
            self.kv_set(MARCA_REDUCIDA, True)
        return viejos

    def _reconstruir(self, pool: Collection[tuple[int, str]], mias: list[str], otros: list[str]) -> None:
        """Copia a una tabla nueva lo que se queda y cambia una por otra. Es mucho más rápido que borrar casi
        toda la tabla, que reescribiría cada página de la base en el WAL."""
        en_pool = " OR ".join("(r.a = ? AND r.pos = ?)" for _ in pool)
        m, o = ",".join("?" * len(mias)), ",".join("?" * len(otros))
        try:
            self._db.execute("DROP TABLE IF EXISTS reg_nueva")
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute(TABLA_REG.format("reg_nueva"))
            self._db.execute(
                f"""INSERT INTO reg_nueva (id, pos, a, b, puuid, datos, t, lista)
                    SELECT r.id, r.pos, r.a, r.b, r.puuid, r.datos, COALESCE(r.t, v.ts, ?), r.lista
                    FROM reg r LEFT JOIN vista v ON v.id = r.id
                    WHERE r.t IS NOT NULL OR r.puuid IN ({m}) OR r.puuid IN ({o})
                       OR (({en_pool}) AND r.id NOT IN (SELECT id FROM reg WHERE puuid IN ({m})))""",
                (time.time(), *mias, *otros, *(x for par in pool for x in par), *mias),
            )
            self._db.execute("DROP TABLE reg")
            self._db.execute("ALTER TABLE reg_nueva RENAME TO reg")
            for indice in INDICES_REG.split(";"):
                if indice.strip():
                    self._db.execute(indice)
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def duelo(self, a: int, pos: str, b: int, excluir: Collection[str] = ()) -> list[Registro]:
        """Registros de a contra b en pos en partidas de Master+ (de cualquiera menos de las cuentas en excluir); '_p' es el
        jugador."""
        with self._lock:
            filas = self._db.execute(
                "SELECT puuid, datos FROM reg WHERE a=? AND pos=? AND b=? AND lista=1", (a, pos, b)
            ).fetchall()
        return [dict(desempaquetar(d), _p=p) for p, d in filas if p not in excluir]

    def rivales(self, a: int, pos: str) -> list[int]:
        """Los campeones contra los que hay algún registro de a en pos (sale del índice, sin leer los datos)."""
        with self._lock:
            return [b for (b,) in self._db.execute("SELECT DISTINCT b FROM reg WHERE a=? AND pos=?", (a, pos)).fetchall()]

    def campeon(self, a: int, pos: str, puuids: Collection[str | None]) -> list[Registro]:
        """Registros de ese campeón en esa posición (contra cualquiera) de los jugadores en puuids.

        Por el índice de jugador (ix_puuid), de POR_CONSULTA en POR_CONSULTA. Antes se leían todos los registros de ese
        campeón y posición y se filtraba aquí: como la base solo guarda tu pool, eran casi todos (unos 0,7 s con una
        base de 600 MB, con la base cogida) para quedarse con los de tu referencia.
        """
        lista = sorted({p for p in puuids if p})
        filas: list[tuple[str, bytes]] = []
        with self._lock:
            for i in range(0, len(lista), POR_CONSULTA):
                trozo = lista[i : i + POR_CONSULTA]
                marcas = ",".join("?" * len(trozo))
                filas += self._db.execute(
                    f"SELECT puuid, datos FROM reg WHERE puuid IN ({marcas}) AND a=? AND pos=?", (*trozo, a, pos)
                ).fetchall()
        return [dict(desempaquetar(d), _p=p) for p, d in filas]

    def posicion(self, pos: str, puuids: Collection[str | None]) -> list[Registro]:
        """Registros en esa posición (con cualquier campeón) de los jugadores en puuids."""
        marcas = ",".join("?" * len(puuids))
        with self._lock:
            filas = self._db.execute(
                f"SELECT puuid, datos FROM reg WHERE pos=? AND puuid IN ({marcas})", (pos, *puuids)
            ).fetchall()
        return [dict(desempaquetar(d), _p=p) for p, d in filas]

    def vistas_de(self, puuid: str) -> list[str]:
        """Partidas guardadas de un jugador (cualquier campeón y posición)."""
        with self._lock:
            return [i for (i,) in self._db.execute("SELECT DISTINCT id FROM reg WHERE puuid=?", (puuid,)).fetchall()]

    def niveles(self) -> dict[str, str]:
        """{puuid: 'CHALLENGER' | 'GRANDMASTER' | 'MASTER'} de las ligas que ha mirado el recolector."""
        with self._lock:
            filas = self._db.execute("SELECT valor FROM kv WHERE clave LIKE 'ligas:%'").fetchall()
        out: dict[str, str] = {}
        for (valor,) in filas:
            out.update(json.loads(valor))
        return out

    def de(self, puuids: Iterable[str | None], a: int, pos: str | None) -> list[Registro]:
        """Tus registros con ese campeón en esa posición (o en cualquiera, sin pos), contra cualquiera."""
        puuids = list(puuids)
        if not puuids:
            return []
        marcas = ",".join("?" * len(puuids))
        filtro, args = ("AND pos=?", (pos,)) if pos else ("", ())
        with self._lock:
            filas = self._db.execute(
                f"SELECT datos FROM reg WHERE puuid IN ({marcas}) AND a=? {filtro}", (*puuids, a, *args)
            ).fetchall()
        return [desempaquetar(d) for (d,) in filas]

    def rutas(self) -> Iterator[Json]:
        """Los primeros minutos de todas las partidas de Master+ guardadas (rutas.extraer), de RUTAS_POR_LECTURA en
        RUTAS_POR_LECTURA: son cientos de miles, y ni caben sueltas en memoria ni se puede tener la base cogida.
        A cada una se le añade su plataforma ('EUW1', 'KR'...), que es como empieza el id de la partida."""
        ultima = 0
        while True:
            with self._lock:
                filas = self._db.execute(
                    "SELECT rowid, id, datos FROM rutas WHERE rowid > ? AND lista = 1 ORDER BY rowid LIMIT ?",
                    (ultima, RUTAS_POR_LECTURA),
                ).fetchall()
            if not filas:
                return
            ultima = filas[-1][0]
            for _, id_, datos in filas:
                yield dict(desempaquetar(datos), plataforma=id_.split("_")[0])

    def cuantas_rutas(self, plataforma: str) -> int:
        """Las partidas de esa plataforma ('EUW1') de Master+ con sus primeros minutos guardados."""
        with self._lock:
            n: int = self._db.execute(
                "SELECT COUNT(*) FROM rutas WHERE id >= ? AND id < ? AND lista = 1", (f"{plataforma}_", f"{plataforma}`")
            ).fetchone()[0]  # el ` es el carácter que va detrás del _
        return n

    def resumen(self) -> dict[str, int]:
        with self._lock:
            partidas = self._db.execute("SELECT COUNT(*) FROM vista WHERE util=1").fetchone()[0]
            miradas = self._db.execute("SELECT COUNT(*) FROM vista").fetchone()[0]
        return {"partidas": partidas, "miradas": miradas}
