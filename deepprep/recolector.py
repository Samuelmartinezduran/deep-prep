"""Recolector de duelos: partidas de Master+ con línea de tiempo en las que sale tu campeón en tu rol.

De Master+ quiere decir que jugó alguien que está en las listas de Maestro, Gran Maestro o Challenger de su plataforma:
solo se miran los historiales de esos jugadores. Riot no dice el rango de los otros nueve.

Va por Europa, Corea, Norteamérica y Asia-Pacífico. Las regiones que no son la tuya tienen cuota propia (Riot
cuenta cada host aparte), así que no le quitan nada al panel de tu partida. La tuya comparte cuota con el panel:
solo se usa con el cliente quieto y empieza por tus propias partidas (para comparar tus números con los de Master+).

Uso suelto (sin la app): py -m deepprep.recolector [--minutos 60] [--sin-propia]
(--sin-propia: sin tu región, solo las de fuera; --sin-europa, el nombre de antes, también vale)
"""

import logging
import msvcrt
import random
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Collection, Iterable
from typing import IO

from . import analisis as an
from . import config, rutas
from . import duelos as du
from .base_duelos import BaseDuelos
from .constantes import DURACION_MINIMA_S, SOLO_DUO
from .riot import ClaveInvalida, Cliente, ErrorRiot
from .tipos import Cancelada, Json, Partida, Registro

logger = logging.getLogger(__name__)

RUTA_CERROJO = config.DATOS / "recolector.lock"
NIVEL_LIGA = {"challengerleagues": "CHALLENGER", "grandmasterleagues": "GRANDMASTER", "masterleagues": "MASTER"}
# (plataforma, región) de las que se recoge. La tuya va con el cliente del panel (comparte su cuota); las demás,
# cada una con su cliente y su cuota (de_fuera).
TODAS = [("euw1", "europe"), ("kr", "asia"), ("na1", "americas"), ("vn2", "sea")]
LIGAS = ("challengerleagues", "grandmasterleagues", "masterleagues")
DIAS = 45  # solo partidas recientes: el juego cambia con los parches
DIAS_RUTAS = 20  # los primeros minutos se guardan de todas las partidas: con 20 días hay de sobra (unos 240 MB)
# De tu región, que comparte cuota con el panel y da menos, los primeros minutos de cualquier partida de Master+, salga o
# no tu pool, hasta tener estas: con ellas ya se sabe de sobra cómo se juega en ella, y la cuota vuelve a los duelos.
RUTAS_PROPIAS = 20_000
PARTIDAS_SEMILLA = 4  # de cada jugador cualquiera se miran pocas; de uno que juega tu campeón, todas
CADA_LIGAS_S = 24 * 3600  # lo que valen las listas de Master+: la mitad de los nombres cambia en un par de meses
CADA_LIMPIEZA_S = 6 * 3600  # se quitan los duelos de más de DIAS días
SIN_LIGAS_S = 300  # Riot da las tres ligas vacías (pasa al empezar la temporada): lo que se espera para volver a pedirlas
REINTENTO_LIMPIEZA_S = 300  # sin tu pool todavía, o con la partida cerca


def de_fuera(region: str) -> list[tuple[str, str]]:
    """Las (plataforma, región) de TODAS que no son la tuya (region: 'europe', 'asia'...): las de cuota propia."""
    return [(p, r) for p, r in TODAS if r != region]


class _Corte:
    """La función 'cancelada' que se pasa a las peticiones de tu región: corta en cuanto el panel necesita la cuota y
    apunta si llegó a cortar. El cliente de Riot devuelve None tanto si no existe (404) como si se canceló esperando
    cuota: con esto se distinguen, y lo cortado no se apunta como visto (se volverá a pedir con la cuota libre)."""

    def __init__(self, cuota_libre: Callable[[], bool]) -> None:
        self._cuota_libre = cuota_libre
        self.cortada = False

    def __call__(self) -> bool:
        if not self.cortada and not self._cuota_libre():
            self.cortada = True
        return self.cortada


class Recolector:
    """Un hilo por región. 'pool' y 'cuota_libre' son funciones: se consultan en cada vuelta.

    cliente_propio: el cliente del panel, el de tu región (comparte su cuota): solo se usa mientras cuota_libre()
    diga que el panel no la necesita. regiones: las demás, cada una con su cliente (de_fuera(tu región)).
    """

    def __init__(
        self,
        base: BaseDuelos,
        leer_clave: Callable[[], str],
        legendarios: Collection[int],
        pool: Callable[[], list[tuple[int, str]]],
        mis_partidas: Callable[[], list[Partida]] = list,
        mis_puuids: Callable[[], set[str]] = lambda: set(),
        cliente_propio: Cliente | None = None,
        cuota_libre: Callable[[], bool] = lambda: False,
        regiones: Iterable[tuple[str, str]] = (),
        referencias: Callable[[], list[Json]] = list,
        cuentas_completas: Callable[[], bool] = lambda: True,
    ) -> None:
        self.base = base
        self.legendarios = legendarios
        self.pool = pool
        self.mis_partidas = mis_partidas
        self.mis_puuids = mis_puuids
        self.cuentas_completas = cuentas_completas  # si mis_puuids() ya son todos: si faltan, no se borra nada
        self.cuota_libre = cuota_libre
        self.referencias = referencias  # [{'puuid', 'region', 'campeon'}]: jugadores con los que te comparas
        cfg = config.cargar()
        self.clientes = [Cliente(dict(cfg, plataforma=p, region=r), leer_clave) for p, r in regiones]
        self.cliente_propio = cliente_propio
        self.parar = threading.Event()
        self._en_lista: dict[str, set[str]] = {}  # por plataforma, los jugadores de sus listas de Master+
        self.estado: Json = {"nuevas": 0, "error": ""}
        self._cerrojo: IO[str] | None = None

    # --- arranque: solo un recolector a la vez (la app o el suelto) --------------------------------
    def arrancar(self) -> bool:
        cerrojo: IO[str] | None = None
        try:
            cerrojo = open(RUTA_CERROJO, "w")  # noqa: SIM115  se queda abierto y cogido mientras viva el recolector
            msvcrt.locking(cerrojo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            if cerrojo:
                cerrojo.close()
            logger.info("Ya hay otro recolector en marcha; este no arranca")
            return False
        self._cerrojo = cerrojo
        for c in self.clientes:
            threading.Thread(target=self._bucle, args=(c, False), name=f"recolector-{c.region}", daemon=True).start()
        if self.cliente_propio:
            propio = self.cliente_propio
            threading.Thread(target=self._bucle, args=(propio, True), name=f"recolector-{propio.region}", daemon=True).start()
        threading.Thread(target=self._limpieza, name="recolector-limpieza", daemon=True).start()
        return True

    # --- lo que ocupa la base -------------------------------------------------------------------
    def _limpieza(self) -> None:
        while not self.parar.is_set():
            try:
                pausa = CADA_LIMPIEZA_S if self.limpiar() else REINTENTO_LIMPIEZA_S
            except Exception as e:  # sin limpieza la base crece, pero la recogida sigue
                # Sin prisa: si falla (p. ej. con el disco lleno), reintentarlo cada 5 min sería peor.
                logger.exception("Limpieza de la base de duelos: %r", e)
                pausa = CADA_LIMPIEZA_S
            self.parar.wait(pausa)

    def limpiar(self) -> bool:
        """Quita los duelos de más de DIAS días (menos los tuyos) y, la primera vez, lo que ya no se lee de los que
        se guardaron antes de la 2.1.1. False si aún no se puede: sin tu pool ni tus cuentas no se sabe qué se
        lee, y con la partida cerca no se ocupa la base, que la necesita el panel."""
        pool, mias = set(self.pool()), self.mis_puuids()
        if not pool or not mias or not self.cuentas_completas() or not self.cuota_libre():
            return False
        inicio = time.time()
        if self.base.reducir(pool, mias, self._puuids_referencias()):
            logger.info("Base de duelos reducida a lo que se lee en %.0f s", time.time() - inicio)
        registros, partidas = self.base.podar(time.time() - DIAS * 86400, mias, time.time() - DIAS_RUTAS * 86400)
        if registros or partidas:
            logger.info("Base de duelos: fuera %d registros y %d partidas de hace más de %d días", registros, partidas, DIAS)
        return True

    def _puuids_referencias(self) -> set[str]:
        return {r["puuid"] for r in self.referencias()}

    def _lo_que_se_lee(self, registros: list[Registro], mia: bool) -> list[Registro]:
        """De tus partidas, solo tu registro: los otros nueve jugadores no son de Master+. De las de Master+, los
        duelos de tu pool y los de tus referencias; los demás no los lee nada."""
        if mia:
            mias = self.mis_puuids()
            return [r for r in registros if r.get("puuid") in mias]
        pool, otros = set(self.pool()), self._puuids_referencias()
        return [r for r in registros if (r["a"], r["pos"]) in pool or r.get("puuid") in otros]

    def _bucle(self, cliente: Cliente, propia: bool) -> None:
        """propia: es el cliente de tu región (el del panel): espera a que la cuota esté libre y mira antes lo tuyo."""
        while not self.parar.is_set():
            try:
                if propia:
                    if not self.cuota_libre():
                        self.parar.wait(30)
                        continue
                    self._mias(cliente)
                self._vuelta(cliente, propia)
            except ClaveInvalida as e:
                self.estado["error"] = str(e)
                self.parar.wait(300)
            except ErrorRiot as e:
                logger.warning("Recolector %s: %s", cliente.region, e)
                self.parar.wait(30)
            except Exception as e:  # un fallo raro no debe parar la recogida para siempre
                logger.exception("Recolector %s: %r", cliente.region, e)
                self.parar.wait(60)

    def _corte(self, propia: bool) -> _Corte | None:
        """En tu región, lo que pide el recolector se deja a medias en cuanto el panel necesita la cuota."""
        return _Corte(self.cuota_libre) if propia else None

    @staticmethod
    def _cortada(corte: Cancelada | None) -> bool:
        """Si una petición se dejó a medias por la cuota (y no es que no exista lo que se pedía)."""
        return isinstance(corte, _Corte) and corte.cortada

    # --- tus partidas (tu región) -----------------------------------------------------------------------
    def _mias(self, cliente: Cliente) -> None:
        """Línea de tiempo de tus clasificatorias con los campeones de tu pool, para tus números."""
        pool = set(self.pool())
        puuids = self.mis_puuids()
        for m in self.mis_partidas():
            if self.parar.is_set() or not self.cuota_libre():
                return
            if m.get("remake") or self.base.vista(m["id"]):
                continue
            yo = next((j for j in m["jug"] if j["puuid"] in puuids), None)
            if not yo or (yo["campeon"], yo["pos"]) not in pool:
                continue
            self._bajar(cliente, m["id"], True, propia=True)

    # --- partidas de Master+ ---------------------------------------------------------------------------
    def _semillas(self, cliente: Cliente, propia: bool) -> list[str]:
        """Jugadores de Master+ de la plataforma; de paso se apunta el nivel de cada uno (para compararte con Challenger)."""
        clave = f"ligas:{cliente.plataforma}"
        ligas: dict[str, str] | None = self.base.kv_get(clave, max_edad=CADA_LIGAS_S)
        if not ligas:
            ligas = {}
            corte = self._corte(propia)
            for liga in LIGAS:
                datos = cliente.liga_de_elite(liga, fondo=propia, cancelada=corte) or {}
                ligas.update({e["puuid"]: NIVEL_LIGA[liga] for e in datos.get("entries", []) if e.get("puuid")})
            if ligas and not self._cortada(corte):  # a medias no se guarda: valdría 24 h con ligas de menos
                self.base.kv_set(clave, ligas)
        self._en_lista[cliente.plataforma] = set(ligas)
        return list(ligas)

    def _referencias(self, cliente: Cliente, propia: bool) -> None:
        """Partidas recientes de tus jugadores de referencia que juegan en esta región (cada 6 horas)."""
        region = cliente.region.split(".")[0]
        desde = int(time.time()) - DIAS * 86400
        for ref in self.referencias():
            if ref["region"] != region or self.base.kv_get(f"ref_al_dia:{ref['puuid']}", max_edad=6 * 3600):
                continue
            ids = cliente.ids_partidas(ref["puuid"], cola=SOLO_DUO, n=100, desde=desde, fondo=propia) or []
            for id_ in ids:
                if self.parar.is_set() or (propia and not self.cuota_libre()):
                    return
                if self.base.vista(id_):
                    continue
                corte = self._corte(propia)
                m = cliente.partida(id_, fondo=propia, cancelada=corte)
                if m is None and self._cortada(corte):
                    return
                suyo = next((p for p in (m or {}).get("info", {}).get("participants", []) if p["puuid"] == ref["puuid"]), None)
                # campeon None: perfil de base, valen todas sus partidas.
                otro = ref["campeon"] is not None and suyo and suyo["championId"] != ref["campeon"]
                if m is None or not suyo or otro or m["info"].get("gameDuration", 0) < DURACION_MINIMA_S:
                    self.base.marcar(id_, False)
                    continue
                # Puede ser de cualquier rango: solo cuenta como de Master+ si jugó alguien de las listas.
                en_lista = self._en_lista.get(cliente.plataforma, set())
                lista = any(p["puuid"] in en_lista for p in m["info"]["participants"])
                self._bajar(cliente, id_, False, propia, partida=m, lista=lista)
            self.base.kv_set(f"ref_al_dia:{ref['puuid']}", len(ids))

    def _vuelta(self, cliente: Cliente, propia: bool) -> None:
        """Recorre las listas de Master+; cuando sale alguien de ellas con un campeón de tu pool, mira su historial entero.

        Solo alguien de ellas: siguiendo a cualquiera, y a quien saliera en sus partidas, y así sin volver a las listas, a
        las pocas horas casi nadie era ya de Master+. Se deja a las CADA_LIGAS_S, para volver a pedirlas."""
        inicio = time.time()
        semillas = self._semillas(cliente, propia)
        if not semillas:
            if not (propia and not self.cuota_libre()):  # si es por la cuota, ya espera _bucle
                self.parar.wait(SIN_LIGAS_S)  # sin pausa, se pedirían otra vez al momento, sin parar
            return
        en_lista = set(semillas)
        if n := self.base.confirmar_de(en_lista):
            logger.info("Recolector %s: %d partidas guardadas son de Master+", cliente.region, n)
        random.shuffle(semillas)
        seguir: deque[str] = deque()  # los de las listas que juegan un campeón de tu pool en su posición
        seguidos: set[str] = set()
        pedidas = 0
        desde = int(time.time()) - DIAS * 86400
        while (seguir or semillas) and not self.parar.is_set() and time.time() - inicio < CADA_LIGAS_S:
            if propia and not self.cuota_libre():
                return
            self._referencias(cliente, propia)
            pool = set(self.pool())
            if not pool:
                self.parar.wait(60)
                continue
            puuid, todas = (seguir.popleft(), True) if seguir else (semillas.pop(), False)
            ids = cliente.ids_partidas(puuid, cola=SOLO_DUO, n=20, desde=desde, fondo=propia) or []
            for i, id_ in enumerate(ids):
                if self.parar.is_set():
                    return
                if self.base.vista(id_):
                    self.base.confirmar(id_)  # si se guardó sin saberlo, ya se sabe, y sin pedir nada
                    continue
                if not todas and i >= PARTIDAS_SEMILLA:
                    continue
                corte = self._corte(propia)
                m = cliente.partida(id_, fondo=propia, cancelada=corte)
                pedidas += 1
                if not m:
                    if self._cortada(corte):
                        return
                    self.base.marcar(id_, False)
                    continue
                aciertos = [p for p in m["info"]["participants"] if (p["championId"], p.get("teamPosition")) in pool]
                sirve = aciertos or (propia and self._faltan_rutas(cliente))
                if not sirve or m["info"].get("gameDuration", 0) < DURACION_MINIMA_S:
                    self.base.marcar(id_, False)
                    continue
                self._bajar(cliente, id_, False, propia, partida=m)
                for p in aciertos:
                    if p["puuid"] in en_lista and p["puuid"] not in seguidos:
                        seguidos.add(p["puuid"])
                        seguir.append(p["puuid"])
        if not pedidas:  # ya se ha visto todo lo suyo: sin pausa, se pedirían los mismos historiales sin parar
            self.parar.wait(SIN_LIGAS_S)

    def _faltan_rutas(self, cliente: Cliente) -> bool:
        """Si de esa plataforma aún hay menos de RUTAS_PROPIAS partidas con sus primeros minutos."""
        return self.base.cuantas_rutas(cliente.plataforma.split(".")[0].upper()) < RUTAS_PROPIAS

    def _bajar(
        self, cliente: Cliente, id_: str, mia: bool, propia: bool, partida: Json | None = None, lista: bool = True
    ) -> None:
        """lista: si jugó alguien de las listas de Master+. Sin él, los primeros minutos no se guardan."""
        corte = self._corte(propia)
        partida = partida or cliente.partida(id_, fondo=propia, cancelada=corte)
        linea = cliente.linea(id_, fondo=propia, cancelada=corte) if partida else None
        if not (partida and linea):
            if not self._cortada(corte):  # cortada por la cuota no es que no exista: se vuelve a pedir otra vez
                self.base.marcar(id_, False)
            return
        try:
            registros = self._lo_que_se_lee(du.extraer(partida, linea, self.legendarios), mia)
        except (KeyError, TypeError, IndexError) as e:
            logger.warning("Partida %s con formato inesperado: %r", id_, e)
            registros = []
        # De las tuyas no: no son de Master+, y sus líneas de tiempo ya están en cache.db.
        ruta = None if mia or not lista else self._ruta(id_, partida, linea)
        if registros or ruta:  # sin registros: una de tu región sin nadie de tu pool (_faltan_rutas)
            self.base.guardar(id_, registros, du.fecha(partida), ruta, lista=lista and not mia)
            self.estado["nuevas"] += bool(registros)
        else:
            self.base.marcar(id_, False)

    @staticmethod
    def _ruta(id_: str, partida: Json, linea: Json) -> Json | None:
        """Los primeros minutos de la partida. Si no se pueden sacar, el duelo se guarda igual."""
        try:
            return rutas.extraer(partida, linea)
        except (KeyError, TypeError, IndexError) as e:
            logger.warning("Primeros minutos de %s con formato inesperado: %r", id_, e)
            return None


def main() -> None:
    """Recolector suelto, sin la app (p. ej. para llenar la base de noche)."""
    from .app import crear_app

    config.configurar_registro()
    minutos = float(sys.argv[sys.argv.index("--minutos") + 1]) if "--minutos" in sys.argv else None
    app = crear_app(grabar=False)
    try:
        app.comprobar_clave()
    except (ClaveInvalida, ErrorRiot) as e:
        logger.error("No puedo usar la clave: %s", e)
        return
    base = BaseDuelos()
    mias = app.mis_partidas
    rec = Recolector(
        base,
        config.leer_clave,
        app.datos.legendarios,
        pool=lambda: an.pool_de(mias(), set(app.cuentas)),
        mis_partidas=mias,
        mis_puuids=lambda: set(app.cuentas),
        cuentas_completas=app.mis_cuentas.completas,
        cliente_propio=None if {"--sin-propia", "--sin-europa"} & set(sys.argv) else app.cliente,
        cuota_libre=lambda: True,
        regiones=de_fuera(app.cfg["region"]),
    )
    logger.info("Pool: %s", [(app.datos.nombre(c), p) for c, p in rec.pool()])
    if not rec.arrancar():
        return
    inicio = time.time()
    try:
        while minutos is None or time.time() - inicio < minutos * 60:
            time.sleep(60)
            logger.info("%s nuevas: %s", base.resumen(), rec.estado["nuevas"])
    except KeyboardInterrupt:
        pass
    rec.parar.set()


if __name__ == "__main__":
    main()
