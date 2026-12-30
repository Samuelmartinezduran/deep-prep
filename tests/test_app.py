"""Pruebas del núcleo con un cliente del LoL y una API de Riot de mentira."""

import importlib.util
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import config, partidas, servidor
from deepprep import recolector as rec
from deepprep.app import FRENO_RECOLECTOR_S, App
from deepprep.base_duelos import BaseDuelos
from deepprep.cache import Cache
from deepprep.riot import ClaveInvalida, ErrorRiot, Limitador
from deepprep.sesion import REINTENTOS_S
from deepprep.vigia import FALLOS_CERRADO, RELOJ_JUGANDO_S, SIN_CONFIRMAR_S, SIN_CUENTA_S, SONDEO_CONFIRMAR_S
from tests import registro_de

DATOS = Path(__file__).parent / "datos"


class DatosFalsos:
    version = "0"
    roles: dict[int, dict[str, float]] = {}
    campeones = {131: {"nombre": "Diana", "clave": "Diana"}, 11: {"nombre": "Maestro Yi", "clave": "MasterYi"}}

    def nombre(self, id_):
        return f"Campeón {id_}"

    def icono(self, id_):
        return ""

    def splash(self, id_):
        return ""

    legendarios: set[int] = set()

    def objeto(self, id_):
        return f"Objeto {id_}"

    def runa(self, id_):
        return f"Runa {id_}"

    refrescados = 0

    def refrescar(self, cache):
        self.refrescados += 1


class RiotFalso:
    region = "europe.api.riotgames.com"
    plataforma = "euw1.api.riotgames.com"  # como el cliente de verdad

    def __init__(self, juego):
        self.juego = juego
        self.limitador = Limitador()
        self.clave_mala = False

    def comprobar(self):
        if self.clave_mala:
            raise ClaveInvalida("caducada")
        return {"id": "EUW1"}

    def cuenta_por_riot_id(self, nombre, tag):
        if self.clave_mala:
            raise ClaveInvalida("caducada")
        return {"puuid": f"puuid-{nombre.lower()}", "gameName": nombre, "tagLine": tag}

    def partida_activa(self, puuid):
        if self.juego and any(p["puuid"] == puuid for p in self.juego["participants"]):
            return self.juego
        return None

    def ligas(self, puuid, cancelada=None):
        return [
            {"queueType": "RANKED_SOLO_5x5", "tier": "DIAMOND", "rank": "IV", "leaguePoints": 18, "wins": 72, "losses": 65},
            {"queueType": "RANKED_FLEX_SR", "tier": "PLATINUM", "rank": "II", "leaguePoints": 50, "wins": 10, "losses": 8},
            {"queueType": "RANKED_PREMADE_5x5", "tier": "EMERALD", "rank": "III", "leaguePoints": 20, "wins": 9, "losses": 7},
        ]

    def maestrias(self, puuid, cancelada=None):
        return [{"championId": 1, "championPoints": 900000, "lastPlayTime": 0}]

    def ids_partidas(self, puuid, **kw):
        return []

    crudo = None  # partida y línea de tiempo que Riot "publica" al acabar (para la revisión)
    crudo_linea = None

    def partida(self, id_, **kw):
        self.pedida = id_
        return self.crudo

    def linea(self, id_, **kw):
        return self.crudo_linea


class GrabadorFalso:
    armados = 0

    def carpeta_reciente(self):
        return None

    def armar(self):
        self.armados += 1

    def estado(self):
        return {"carpeta": "", "parada": False} if self.armados else None


class LolFalso:
    ruta = Path("C:/no-existe")
    region: str | None = None  # plataforma que dice el cliente (None = no responde)
    fase: str | None = None

    def plataforma(self):
        return self.region

    eleccion: dict[str, Any] | None = None
    cola_id, mapa_id = 420, 11  # la cola y el mapa de la sala (0 = no se sabe)
    segundos: float | None = None  # reloj del juego: None en la pantalla de carga

    def reloj(self):
        return self.segundos

    def cola_y_mapa(self):
        return self.cola_id, self.mapa_id

    nombre = "Yo"

    def estado(self):
        return None if self.fase is None else {"fase": self.fase, "nombre": self.nombre, "tag": "EUW"}

    def seleccion(self):
        return self.eleccion


def crear(cfg, cliente, cliente_lol, **piezas):
    """La app con piezas de mentira: configuración en memoria (no escribe config.json) y bases en memoria."""
    piezas = {
        "cache": Cache(":memory:"),
        "datos": DatosFalsos(),
        "duelos": BaseDuelos(":memory:"),
        "videos": Path("C:/no-existe/LoL-coach"),  # tus grabaciones de verdad, ni mirarlas
        **piezas,
    }
    return App(config.Configuracion.en_memoria(cfg), cliente=cliente, cliente_lol=cliente_lol, **piezas)


def montar(**piezas):
    juego = json.loads((DATOS / "activa.json").read_text(encoding="utf-8"))
    juego["participants"][0]["puuid"] = "puuid-yo"
    juego["participants"][5]["puuid"] = "puuid-otro"
    cfg = dict(config.POR_DEFECTO, cuentas=["Yo#EUW"], revisar=False)
    riot, lol = RiotFalso(juego), LolFalso()
    app = crear(cfg, riot, lol, **{"grabador": GrabadorFalso(), **piezas})
    app.comprobar_clave()
    return app, riot, lol


def esperar(sesion):
    limite = time.time() + 5
    while sesion.hechas < sesion.total and time.time() < limite:
        time.sleep(0.02)
    return sesion.hechas == sesion.total


class Deteccion(unittest.TestCase):
    def test_partida_propia_de_principio_a_fin(self):
        app, _, lol = montar()
        lol.fase = "Lobby"
        app.vigia.paso()
        self.assertIsNone(app.sesion)
        self.assertEqual(app.estado()["cuenta"], "Yo#EUW")

        lol.fase = "InProgress"
        app.vigia.paso()
        s = app.sesion
        self.assertEqual((s.origen, s.yo, s.mi_equipo), ("propia", "puuid-yo", 100))
        self.assertTrue(esperar(s))

        estado = app.estado()
        json.dumps(estado)  # el panel entero tiene que poder viajar como JSON
        p = estado["panel"]
        self.assertEqual((len(p["equipos"]["aliado"]), len(p["equipos"]["rival"])), (5, 5))
        self.assertEqual(sum(f["soy_yo"] for f in p["equipos"]["aliado"]), 1)
        self.assertEqual([f["rol"] for f in p["equipos"]["rival"]].count("JUNGLE"), 1)
        liga = p["equipos"]["aliado"][0]["liga"]
        self.assertEqual((liga["solo"]["txt"], liga["solo"]["lp"], liga["flex"]), ("Diamante IV", 18, None))
        self.assertEqual(p["recordatorios"], config.POR_DEFECTO["recordatorios"])
        self.assertFalse(p["terminada"])

        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertTrue(app.sesion.terminada)
        self.assertIs(app.sesion, s)  # el panel se queda a la vista hasta la siguiente partida

    def test_misma_partida_no_se_reabre(self):
        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        s = app.sesion
        app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertIs(app.sesion, s)

    def test_sin_cliente_pregunta_a_riot(self):
        app, _, _ = montar()
        app.vigia.paso()
        self.assertEqual(app.sesion.origen, "propia")

    def test_el_historial_se_pausa_con_la_partida_cerca(self):
        app, riot, lol = montar()
        lol.fase = "ChampSelect"
        app.vigia.paso()
        self.assertEqual(riot.limitador.tope_fondo, 0)
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertEqual(riot.limitador.tope_fondo, 85)


class SinRespuestaDelCliente(unittest.TestCase):
    """El cliente del LoL se cierra a media partida o tarda en contestar: se sigue jugando, y lo que Riot no deja enseñar
    durante la partida (y lo que no puede pasar, como instalar una actualización) no depende de que conteste."""

    def jugando(self, **piezas):
        app, riot, lol = montar(**piezas)
        lol.fase, lol.segundos = "InProgress", 600.0
        app.vigia.paso()
        s = app.sesion
        assert s is not None
        self.assertTrue(esperar(s))
        s.panel()
        s._sucio = False
        s._panel["plan"] = ["algo interpretativo"]
        self.assertEqual((app.modo, app.estado()["panel"]["plan"]), ("juego", []))
        return app, riot, lol

    def test_cerrado_a_media_partida_se_sigue_en_partida(self):
        abierta = [True]
        for reloj, ventana in ((600.0, False), (None, True)):  # basta con una de las dos señales
            with self.subTest(reloj=reloj, ventana=ventana):
                abierta[0] = ventana
                app, _, lol = self.jugando(ventana_juego=lambda: abierta[0])
                s, armados = app.sesion, app.grabador.armados
                lol.fase, lol.segundos = None, reloj
                for _ in range(10):
                    app.vigia.paso()
                    self.assertEqual((app.fase, app.modo, app.estado()["panel"]["plan"]), ("InProgress", "juego", []))
                    self.assertFalse(app._cuota_libre())
                    self.assertIn("estás en partida", app.actualizador.que_estorba())
                lol.fase = "None"  # el cliente, recién reabierto: aún no sabe que hay partida
                app.vigia.paso()
                self.assertEqual((app.fase, app.modo), ("InProgress", "juego"))
                lol.fase = "Reconnect"
                app.vigia.paso()
                lol.fase = "InProgress"
                app.vigia.paso()
                self.assertIs(app.sesion, s)
                self.assertFalse(s.terminada)
                self.assertEqual(app.grabador.armados, armados)

    def test_si_el_juego_tambien_se_cierra_la_partida_ha_acabado(self):
        fin = []
        app, _, lol = self.jugando()
        app.sesiones._al_terminar = lambda s: fin.append(s.id)
        lol.fase = lol.segundos = None
        for _ in range(FALLOS_CERRADO - 1):
            app.vigia.paso()
            self.assertEqual((app.fase, app.modo), ("InProgress", "juego"))
        app.vigia.paso()
        self.assertEqual((app.fase, app.modo, app.sesion.terminada), (None, "previa", True))
        self.assertEqual(fin, [app.sesion.id])

    def test_con_el_cliente_contestando_manda_su_fase(self):
        app, _, lol = self.jugando(ventana_juego=lambda: True)  # la ventana tarda en cerrarse
        for fase in ("WaitingForStats", "None", "Lobby"):
            lol.fase = fase
            app.vigia.paso()
            self.assertEqual((app.fase, app.modo), (fase, "previa"))

    def test_si_empieza_mientras_el_cliente_no_contesta(self):
        abierta = [False]
        app, _, lol = montar(ventana_juego=lambda: abierta[0])
        lol.fase = "ChampSelect"
        app.vigia.paso()
        lol.fase, lol.segundos, abierta[0] = None, 30.0, True
        for _ in range(FALLOS_CERRADO):
            app.vigia.paso()
        self.assertEqual((app.fase, app.modo, app.grabador.armados), ("InProgress", "juego", 1))
        self.assertEqual(app.sesion.origen, "propia")

    def test_un_fallo_suelto_no_olvida_el_rol_elegido(self):
        app, _, lol = montar()
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [], "cola": 420, "mapa": 11, "pos": "JUNGLE"}
        app.vigia.paso()
        app.elegir_rol("TOP")
        lol.fase = None
        app.vigia.paso()
        self.assertEqual(app.estado()["seleccion"]["rol"]["actual"], "TOP")
        lol.fase = "ChampSelect"
        app.vigia.paso()
        self.assertEqual(app.estado()["seleccion"]["rol"]["actual"], "TOP")
        lol.fase = None  # cerrado de verdad
        for _ in range(FALLOS_CERRADO):
            app.vigia.paso()
        self.assertEqual((app.fase, app.estado()["seleccion"]), (None, None))

    def test_la_region_se_pregunta_hasta_que_contesta(self):
        app, riot, lol = montar()
        riot.poner_plataforma = lambda p, r: None
        visto = mock.Mock()
        app.vigia._al_ver_cliente = visto
        lol.fase = "Lobby"
        app.vigia.paso()
        visto.assert_not_called()  # el recolector no puede arrancar con una región que no es
        lol.region = "na1"
        app.vigia.paso()
        app.vigia.paso()
        self.assertEqual(app.cfg["plataforma"], "na1")
        visto.assert_called_once_with()

    def test_en_vivo_segun_riot_sin_ver_el_cliente(self):
        """Juegas en otro PC, o con el LoL donde no se encuentra: tampoco entonces se enseñan conclusiones."""
        app, riot, _ = montar()
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        app.sesion.panel()
        app.sesion._sucio = False
        app.sesion._panel["plan"] = ["algo interpretativo"]
        self.assertEqual((app.fase, app.modo, app.estado()["panel"]["plan"]), (None, "juego", []))
        self.assertIn("estás en partida", app.actualizador.que_estorba())
        riot.juego, app.vigia.ultimo_sondeo = None, 0
        app.vigia.paso()
        self.assertEqual((app.modo, app.estado()["panel"]["plan"]), ("previa", ["algo interpretativo"]))

    def test_si_riot_deja_de_contestar_no_es_para_siempre(self):
        for fallo, mala in ((ErrorRiot("Sin conexión"), False), (ClaveInvalida("caducada"), True)):
            with self.subTest(str(fallo)):
                app, riot, _ = montar()
                fin: list[int] = []
                app.sesiones._al_terminar = lambda s, fin=fin: fin.append(s.id)
                app.vigia.paso()
                self.assertTrue(esperar(app.sesion))
                if mala:
                    app.mis_cuentas.error_clave, app.mis_cuentas.ultima_prueba = "caducada", time.time()

                def sondeo(app=app):
                    app.vigia.ultimo_sondeo = 0
                    try:
                        app.vigia.preguntar_a_riot()
                    except ErrorRiot:
                        pass

                with mock.patch.object(riot, "partida_activa", side_effect=fallo):
                    app.sesiones.confirmada = time.time() - SIN_CONFIRMAR_S + 60
                    sondeo()
                    self.assertEqual((app.modo, fin), ("juego", []))
                    app.sesiones.confirmada = time.time() - SIN_CONFIRMAR_S
                    sondeo()
                self.assertEqual((app.modo, fin), ("previa", [app.sesion.id]))

    def test_al_volver_de_suspender_primero_se_pregunta(self):
        app, _, _ = montar()
        fin = []
        app.sesiones._al_terminar = lambda s: fin.append(s.id)
        app.vigia.paso()
        app.sesiones.confirmada = app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertEqual((app.modo, fin), ("juego", []))

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "sin PySide6")
    def test_los_duelos_de_tus_campeones_no_salen_en_partida(self):
        from deepprep.nativa import puente

        app, _, lol = montar()
        pedir = puente.Puente(app, lambda r: None).acciones()["campeon"]
        with mock.patch.object(app.pool, "ficha", wraps=app.pool.ficha) as ficha:
            for fase, oculto in (("Lobby", False), ("GameStart", True), ("InProgress", True), ("EndOfGame", False)):
                lol.fase = fase
                app.vigia.paso()
                ficha.reset_mock()
                v = pedir(131, "JUNGLE")
                self.assertEqual((v["oculto"], ficha.called), (oculto, not oculto), fase)
                self.assertEqual((v["id"], v["nombre"]), ("131:JUNGLE", "Campeón 131"))
                if oculto:
                    self.assertEqual((v["filas"], v["sub"], v["aviso"]), ([], "", puente.EN_PARTIDA_NO))


class OtraPartida(unittest.TestCase):
    def test_en_la_carga_ya_no_esta_el_panel_de_la_anterior(self):
        app, riot, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertTrue(app.estado()["panel"]["terminada"])
        riot.juego, lol.fase, app.vigia.ultimo_sondeo = None, "InProgress", 0
        app.vigia.paso()  # Riot aún no da la nueva
        self.assertEqual((app.modo, app.estado()["panel"]), ("carga", None))

    def test_sin_haber_visto_acabar_la_anterior(self):
        """El PC se suspende a media partida y se despierta en la siguiente: es otra, y la de antes se revisa."""
        app, riot, lol = montar()
        fin = []
        app.sesiones._al_terminar = lambda s: fin.append(s.id)
        lol.fase = "InProgress"
        app.vigia.paso()
        primera = app.sesion.id
        riot.juego = dict(riot.juego, gameId=999)
        app.vigia.paso()
        self.assertEqual(app.sesion.id, primera)  # solo se confirma de vez en cuando
        app.vigia.ultimo_sondeo -= SONDEO_CONFIRMAR_S
        app.vigia.paso()
        self.assertEqual((app.sesion.id, fin, app.grabador.armados), (999, [primera], 2))

    def test_los_lp_con_la_siguiente_antes_de_media_hora(self):
        app, riot, lol = montar()
        ganadas = [73]

        def ligas(puuid, cancelada=None):
            lp = 18 + 20 * (ganadas[0] - 72)
            liga = {"queueType": "RANKED_SOLO_5x5", "tier": "DIAMOND", "rank": "IV", "leaguePoints": lp, "losses": 65}
            return [dict(liga, wins=ganadas[0])]

        riot.ligas = ligas
        for i in range(2):
            riot.juego = dict(riot.juego, gameId=100 + i)
            lol.fase, app.vigia.ultimo_sondeo = "InProgress", 0
            app.vigia.paso()
            self.assertTrue(esperar(app.sesion))
            panel = app.sesion.panel()
            ganadas[0] += 1
            self.assertEqual(app.revisor.cambio_lp("puuid-yo", panel, 420)["cambio"], 20)
            lol.fase = "EndOfGame"
            app.vigia.paso()


class FallosEnLaCarga(unittest.TestCase):
    """Un fallo de red mientras se carga el panel: se vuelve a pedir dentro de un rato, unas cuantas veces."""

    def abrir(self, fallos, codigo=503):
        """Abre la partida con la liga de los demás fallando esas veces. Devuelve (la sesión, las esperas)."""
        app, riot, lol = montar()
        riot.juego["participants"] = riot.juego["participants"][:1]
        original, esperas, quedan = riot.ligas, [], [fallos]

        def ligas(puuid, cancelada=None):
            if quedan[0]:
                quedan[0] -= 1
                causa = urllib.error.HTTPError("", codigo, "", Message(), None)
                causa.close()
                raise ErrorRiot(f"{codigo} en /lol/league") from causa
            return original(puuid)

        def ya(espera, fn, args):
            esperas.append(espera)
            return mock.Mock(start=lambda: fn(*args))

        riot.ligas = ligas
        lol.fase = "InProgress"
        with mock.patch("deepprep.sesion.threading.Timer", side_effect=ya), registro_de("deepprep"):
            app.vigia.paso()
            self.assertTrue(esperar(app.sesion))
        return app.sesion, esperas

    def test_se_vuelve_a_pedir(self):
        s, esperas = self.abrir(2)
        self.assertEqual(esperas, list(REINTENTOS_S[:2]))
        self.assertIsNotNone(s.jugadores[0]["liga"])
        self.assertEqual(s.hechas, s.total)

    def test_con_un_tope(self):
        s, esperas = self.abrir(99)
        self.assertEqual(esperas, list(REINTENTOS_S))
        self.assertIsNone(s.jugadores[0]["liga"])
        self.assertEqual(s.hechas, s.total)  # la app no se queda cargando para siempre

    def test_lo_que_riot_rechaza_no_se_repite(self):
        for codigo, espera in ((400, []), (415, []), (429, [REINTENTOS_S[0]])):
            with self.subTest(codigo):
                s, esperas = self.abrir(1, codigo)
                self.assertEqual(esperas, espera)
                self.assertEqual(s.hechas, s.total)


class LaMismaPartidaDosVeces(unittest.TestCase):
    def pedir(self, primero, cancelar=False):
        """Dos hilos piden la misma partida; al primero le pasa eso. Devuelve lo que recibe el segundo."""
        app, riot, _ = montar()
        dentro, seguir, esperando = threading.Event(), threading.Event(), threading.Event()
        llamadas, recibido = [], []

        def partida(id_, fondo=False, cancelada=None):
            llamadas.append(id_)
            if len(llamadas) == 1:
                dentro.set()
                seguir.wait(5)
                return primero()
            return {"id": id_}

        class Peticion(partidas._Peticion):
            def __init__(self):
                super().__init__()
                esperar = self.fin.wait

                def avisar_y_esperar(s):
                    esperando.set()
                    return esperar(s)

                self.fin = mock.Mock(set=self.fin.set, wait=avisar_y_esperar)

        def el_primero():
            try:
                app.traer_partida("p1", lambda: cancelar and seguir.is_set())
            except ErrorRiot:
                pass

        riot.partida = partida
        reducida = {"id": "p1", "creacion": 1, "cola": 420, "jug": []}
        with (
            mock.patch("deepprep.partidas.an.reducir_partida", return_value=reducida),
            mock.patch.object(partidas, "_Peticion", Peticion),
        ):
            uno = threading.Thread(target=el_primero)
            uno.start()
            self.assertTrue(dentro.wait(5))
            dos = threading.Thread(target=lambda: recibido.append(app.traer_partida("p1", lambda: False)))
            dos.start()
            self.assertTrue(esperando.wait(5))
            seguir.set()
            uno.join(5)
            dos.join(5)
        return recibido, len(llamadas)

    def test_si_el_primero_se_cancela_o_falla_la_pide_el_segundo(self):
        def falla():
            raise ErrorRiot("503")

        self.assertEqual(self.pedir(lambda: None, cancelar=True)[0][0]["id"], "p1")
        self.assertEqual(self.pedir(falla)[0][0]["id"], "p1")

    def test_si_no_existe_no_se_pide_otra_vez(self):
        self.assertEqual(self.pedir(lambda: None), ([None], 1))


class Modo(unittest.TestCase):
    def test_previa_carga_y_juego(self):
        app, _, lol = montar()
        lol.fase = "ChampSelect"
        app.vigia.paso()
        self.assertEqual(app.estado()["modo"], "previa")
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertEqual((app.modo, app.reloj), ("carga", None))
        lol.segundos = 42.5
        app.actualizar_modo()
        self.assertEqual((app.estado()["modo"], app.estado()["reloj"]), ("juego", 42.5))
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertEqual(app.modo, "previa")

    def test_en_la_pantalla_de_carga_el_reloj_contesta_parado(self):
        # Lo que hace el juego de verdad (pruebas de la 2.0.0): la API del reloj ya contesta en la pantalla de carga,
        # parada; en una carga de más de 3 minutos no se movió ni medio segundo.
        app, _, lol = montar()
        lol.fase, lol.segundos = "InProgress", None
        app.vigia.paso()
        for segundos in (0.02, 0.02, 0.1):
            lol.segundos = segundos
            app.actualizar_modo()
            self.assertEqual((app.modo, app.reloj), ("carga", None), segundos)
        lol.segundos = 0.25  # empieza la partida: en cuanto el reloj se mueve, fuera la vista de carga
        app.actualizar_modo()
        self.assertEqual((app.modo, app.reloj), ("juego", 0.25))

    def test_ya_jugando_el_reloj_se_lee_de_vez_en_cuando(self):
        """Lo lee el propio juego, que atiende cada conexión: en la carga hace falta a menudo; jugando, no."""
        app, _, lol = montar()
        lol.fase, lol.segundos = "InProgress", 30.0
        with mock.patch("deepprep.vigia.time.time") as hora, mock.patch.object(lol, "reloj", side_effect=lol.reloj) as leer:
            hora.return_value = 1000.0
            app.vigia.mirar_cliente()
            self.assertEqual((app.modo, app.reloj, app.reloj_leido), ("juego", 30.0, 1000.0))
            leidas, lol.segundos = leer.call_count, 39.0
            hora.return_value += RELOJ_JUGANDO_S - 1
            app.vigia.mirar_cliente()
            app.actualizar_modo()
            self.assertEqual((leer.call_count, app.reloj), (leidas, 30.0))
            hora.return_value += 1
            app.actualizar_modo()
            self.assertEqual((leer.call_count, app.reloj), (leidas + 1, 39.0))

    def test_si_el_reloj_se_pone_a_cero_tambien_ha_empezado(self):
        app, _, lol = montar()
        lol.fase, lol.segundos = "InProgress", 0.9
        app.vigia.paso()
        self.assertEqual(app.modo, "carga")
        lol.segundos = 0.4
        app.actualizar_modo()
        self.assertEqual((app.modo, app.reloj), ("juego", 0.4))

    def test_el_vigia_y_el_overlay_no_lo_cambian_a_la_vez(self):
        """El vigía y el overlay lo ponen al día desde dos hilos. Si uno está leyendo el reloj, el otro no espera ni lo
        lee otra vez: así ninguno puede escribir lo que decidió con un modo de antes."""
        app, _, lol = montar()
        lol.fase, lol.segundos = "InProgress", 0.0
        app.vigia.paso()
        dentro, seguir = threading.Event(), threading.Event()
        lecturas = []

        def reloj_lento():
            lecturas.append(threading.current_thread().name)
            dentro.set()
            seguir.wait(5)
            return 0.05

        with mock.patch.object(lol, "reloj", reloj_lento):
            vigia = threading.Thread(target=app.actualizar_modo, name="vigia")
            vigia.start()
            self.assertTrue(dentro.wait(5))
            inicio = time.monotonic()
            app.actualizar_modo()  # el overlay, mientras el vigía espera al juego
            self.assertLess(time.monotonic() - inicio, 1)
            seguir.set()
            vigia.join(5)
        self.assertEqual(lecturas, ["vigia"])
        self.assertEqual(app.modo, "carga")

    def test_empezada_no_vuelve_a_la_carga(self):
        app, _, lol = montar()
        lol.fase, lol.segundos = "InProgress", 0.0
        app.vigia.paso()
        lol.segundos = 95.0
        app.actualizar_modo()
        self.assertEqual(app.modo, "juego")
        lol.segundos = None  # la API del juego no contesta a tiempo
        app.actualizar_modo()
        self.assertEqual((app.modo, app.reloj), ("juego", 95.0))
        lol.segundos = 95.0  # pausa: el reloj no avanza
        app.actualizar_modo()
        self.assertEqual(app.modo, "juego")
        lol.fase = "EndOfGame"
        app.vigia.paso()
        lol.fase, lol.segundos = "InProgress", 0.02  # la siguiente partida vuelve a empezar en la carga
        app.vigia.paso()
        self.assertEqual(app.modo, "carga")

    def test_reconectar_es_estar_jugando(self):
        """Tras reiniciar el PC a media partida: el reloj no contesta hasta que se vuelve a entrar."""
        app, _, lol = montar()
        lol.fase = "Reconnect"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        app.sesion.panel()
        app.sesion._sucio = False
        app.sesion._panel["plan"] = ["algo interpretativo"]
        for fase, reloj in (("Reconnect", None), ("InProgress", None), ("InProgress", 0.0), ("InProgress", 900.0)):
            lol.fase, lol.segundos = fase, reloj
            app.vigia.paso()
            self.assertEqual((app.modo, app.estado()["panel"]["plan"]), ("juego", []), (fase, reloj))

    def test_al_ver_reconnect_no_se_espera_al_reloj(self):
        app, _, lol = montar()
        vistos = []
        lol.fase = "Reconnect"
        with mock.patch.object(lol, "reloj", side_effect=lambda: vistos.append(app.modo)):
            app.vigia.mirar_cliente()
        self.assertEqual(set(vistos), {"juego"})

    def test_el_overlay_no_cuenta_como_mirar_el_panel(self):
        app, _, _ = montar()
        app.ultima_consulta = 0
        app.estado(contar=False)
        self.assertEqual(app.ultima_consulta, 0)
        app.estado()
        self.assertGreater(app.ultima_consulta, 0)


class NormasDeRiot(unittest.TestCase):
    def test_en_flex_manda_el_rango_de_solo_duo(self):
        app, riot, lol = montar()
        riot.juego["gameQueueConfigId"] = 440
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        liga = app.estado()["panel"]["equipos"]["aliado"][0]["liga"]
        self.assertEqual((liga["solo"]["txt"], liga["flex"]["txt"]), ("Diamante IV", "Platino II"))

    def test_con_el_juego_empezado_solo_datos(self):
        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        app.sesion.panel()
        app.sesion._sucio = False
        app.sesion._panel["plan"] = ["algo interpretativo"]
        app.sesion._panel["lineas"] = [
            {"linea": "top", "veredicto": "Aquí se equivocan", "tono": "bien", "rival": [], "aliado": []}
        ]
        self.assertTrue(app.estado()["panel"]["plan"])
        lol.segundos = 90.0
        app.actualizar_modo()
        p = app.estado()["panel"]
        self.assertEqual(p["plan"], [])
        self.assertEqual([(l["veredicto"], l["tono"]) for l in p["lineas"]], [("", "neutro")])
        self.assertTrue(all(a["tono"] == "neutro" for a in p["avisos"]))
        if p["jungla"]:
            self.assertTrue(all(t["tono"] == "neutro" for t in p["jungla"]["tarjetas"]))
        self.assertEqual(app.sesion._panel["plan"], ["algo interpretativo"])  # el original no se toca

    def test_premades_de_ambos_equipos_en_el_panel(self):
        from unittest import mock

        app, _, lol = montar()
        lol.fase = "InProgress"

        # Dos jugadores de cada equipo vienen juntos (los dos primeros de cada lista, sin contarme a mí).
        def con_grupo(equipo, muestras):
            return dict.fromkeys([x for x in equipo if x != "puuid-yo"][:2], 1)

        with mock.patch("deepprep.analisis.premades", side_effect=con_grupo):
            app.vigia.paso()
            self.assertTrue(esperar(app.sesion))
            p = app.estado()["panel"]
        for lado in ("aliado", "rival"):
            con = [f for f in p["equipos"][lado] if f["grupo"]]
            self.assertEqual(len(con), 2, lado)
            self.assertTrue(all(f["etiquetas"][0]["t"] == "Premade A" for f in con))
        self.assertFalse(next(f for f in p["equipos"]["aliado"] if f["soy_yo"])["grupo"])
        self.assertEqual(sum(a["texto"].startswith("Premade rival:") for a in p["avisos"]), 1)

    def test_duelo_contra_el_rival_directo_solo_antes_de_jugar(self):
        from tests.test_duelos import registro

        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        yo = next(f for f in app.sesion.jugadores if f["puuid"] == "puuid-yo")
        rival = next(f for f in app.sesion.jugadores if f["equipo"] != yo["equipo"] and f["rol"] == yo["rol"])
        for i in range(12):
            app.duelos.guardar(
                f"KR_{i}", [dict(registro(i % 2), pos=yo["rol"], a=yo["campeon"], b=rival["campeon"], puuid=f"p{i}")]
            )
        app.sesion.invalidar_panel()
        d = app.estado()["panel"]["duelo"]
        self.assertEqual((d["n"], d["wr"], d["poco"]), (12, 50, False))
        lol.segundos = 90.0
        app.actualizar_modo()
        self.assertIsNone(app.estado()["panel"]["duelo"])

    def test_duelo_en_la_seleccion(self):
        from tests.test_duelos import registro

        app, _, lol = montar()
        app.datos.roles = {64: {"JUNGLE": 1.0}, 103: {"MIDDLE": 1.0}}
        for i in range(12):
            app.duelos.guardar(f"KR_{i}", [dict(registro(i % 3 == 0), puuid=f"p{i}")])
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [103, 64], "cola": 420, "pos": "JUNGLE"}
        app.vigia.paso()
        s = app.estado()["seleccion"]
        self.assertEqual((s["pos"], s["duelo"]["n"], s["duelo"]["wr"]), ("jungla", 12, 33))
        lol.eleccion = dict(lol.eleccion, rivales=[103])  # aún no ha elegido nadie de jungla
        app.vigia.paso()
        self.assertIsNone(app.estado()["seleccion"]["duelo"])

    def test_siempre_en_marcha_toca_el_arranque_con_windows(self):
        llamadas, error = [], [""]

        def arranque_windows(encendido):
            llamadas.append(encendido)
            return error[0]

        app, _, _ = montar(arranque_windows=arranque_windows)
        app.cfg["siempre_en_marcha"] = True
        self.assertTrue(app.guardar_ajustes({"siempre_en_marcha": True})["ok"])
        self.assertEqual(llamadas, [])  # sin cambio, no se toca
        self.assertTrue(app.guardar_ajustes({"siempre_en_marcha": False})["ok"])
        self.assertEqual((llamadas, app.cfg["siempre_en_marcha"]), ([False], False))
        error[0] = "falló"
        self.assertEqual(app.guardar_ajustes({"siempre_en_marcha": True}), {"ok": False, "error": "falló"})
        self.assertFalse(app.cfg["siempre_en_marcha"])

    def test_con_quien_compararte(self):
        from tests.test_duelos import registro

        app, _, _ = montar()
        guardar = lambda id_, puuid, g, m10: app.duelos.guardar(id_, [dict(registro(g, m10=m10), puuid=puuid)])  # noqa: E731
        for i in range(6):
            guardar(f"MIA_{i}", "puuid-yo", i % 2, 2)  # tus partidas: 2 muertes antes del 10 (3 victorias)
            guardar(f"CH_{i}", "chall", True, 0)
            guardar(f"OTP_{i}", "otp", True, 1)
        app.duelos.kv_set("ligas:kr", {"chall": "CHALLENGER", "otp": "MASTER"})
        app.duelos.kv_set("ref:otp#kr1", {"puuid": "otp", "plataforma": "kr", "rid": "Otp#KR1"})

        def muertes():
            d = app.duelo(131, "JUNGLE", 64)
            return d["tu"]["ref"], {f["que"]: f["ref"] for f in d["tu"]["filas"]}["Muertes antes del 10"]

        for modo, esperado in (("challenger", ("Challenger", "0,0")), ("mis_victorias", ("Tus victorias", "2,0"))):
            self.assertTrue(app.guardar_ajustes({"comparar_con": modo})["ok"])
            self.assertEqual(muertes(), esperado)
        self.assertTrue(app.guardar_ajustes({"referencias": {"131": "Otp#KR1"}})["ok"])
        self.assertEqual(
            muertes(), ("Otp contra Campeón 64", "1,0")
        )  # la referencia del campeón manda (y hay 5+ contra ese rival)
        self.assertEqual(app.comparador.para_el_recolector(), [{"puuid": "otp", "region": "asia", "campeon": 131}])
        self.assertFalse(app.guardar_ajustes({"comparar_con": "nadie"})["ok"])

    def test_perfil_de_base(self):
        from tests.test_duelos import registro

        app, _, _ = montar()
        self.assertFalse(app.guardar_ajustes({"comparar_con": "perfil", "perfil_base": ""})["ok"])  # sin jugador no vale
        app.duelos.kv_set("ref:pro#euw", {"puuid": "pro", "plataforma": "euw1", "rid": "Pro#EUW"})
        for i in range(3):
            app.duelos.guardar(f"PRO_{i}", [dict(registro(True, m10=1), puuid="pro")])  # Diana (131) en jungla
            app.duelos.guardar(
                f"MIA_{i}", [dict(registro(False, m10=2), puuid="puuid-yo"), dict(registro(False, m10=2), a=11, puuid="puuid-yo")]
            )
        self.assertTrue(app.guardar_ajustes({"comparar_con": "perfil", "perfil_base": "Pro#EUW"})["ok"])
        self.assertEqual(app.duelo(131, "JUNGLE", 64)["tu"]["ref"], "Pro con Campeón 131")
        # Con un campeón que él no juega: sus partidas en tu posición.
        self.assertEqual(app.duelo(11, "JUNGLE", 64)["tu"]["ref"], "Pro de jungla")
        self.assertIn({"puuid": "pro", "region": "europe", "campeon": None}, app.comparador.para_el_recolector())
        self.assertEqual(app.ajustes()["perfil_partidas"], 3)

    def test_region_del_cliente_y_primera_vez_sin_cuentas(self):
        app, riot, lol = montar()
        riot.poner_plataforma = lambda p, r: setattr(riot, "puesta", (p, r))
        lol.fase, lol.region = "Lobby", "na1"
        app.vigia.paso()
        self.assertEqual((app.cfg["plataforma"], app.cfg["region"], riot.puesta), ("na1", "americas", ("na1", "americas")))
        # Sin cuentas apuntadas (app recién instalada) basta con que la clave valga.
        riot.comprobar = lambda: {"id": "EUW1"}
        app.cfg["cuentas"] = []
        app.comprobar_clave()

    def test_ningun_texto_da_ordenes(self):
        from deepprep import sesion

        codigo = Path(sesion.__file__).read_text(encoding="utf-8").lower()
        for orden in ("evita", "no cuentes", "a explotar", "solo con compañeros"):
            self.assertNotIn(orden, codigo)


class Grabacion(unittest.TestCase):
    def test_una_vez_por_partida_y_solo_en_la_grieta(self):
        app, _, lol = montar()
        self.assertIsNone(app.estado()["grabacion"])
        for fase in ("ChampSelect", "GameStart", "InProgress", "InProgress"):
            lol.fase = fase
            app.vigia.paso()
        self.assertEqual(app.grabador.armados, 1)
        self.assertEqual(app.estado()["grabacion"], {"carpeta": "", "parada": False})

        lol.fase = "EndOfGame"
        app.vigia.paso()
        lol.fase, lol.cola_id, lol.mapa_id = "InProgress", 450, 12  # ARAM: no se revisa, así que no se graba
        app.vigia.paso()
        self.assertEqual(app.grabador.armados, 1)

        lol.fase = "Lobby"
        app.vigia.paso()
        lol.fase, lol.cola_id, lol.mapa_id = "InProgress", 0, 0  # modo desconocido: se graba por si acaso
        app.vigia.paso()
        self.assertEqual(app.grabador.armados, 2)

    def test_apagada_en_la_configuracion(self):
        cfg = dict(config.POR_DEFECTO, cuentas=["Yo#EUW"], grabar=False)
        app = crear(cfg, RiotFalso(None), LolFalso())
        self.assertIsNone(app.grabador)
        self.assertIsNone(app.estado()["grabacion"])


class RevisionYAjustes(unittest.TestCase):
    def test_revision_al_acabar(self):
        import gzip

        app, riot, _ = montar()
        with gzip.open(DATOS / "partida.json.gz", "rt", encoding="utf-8") as f:
            riot.crudo = json.load(f)
        with gzip.open(DATOS / "linea.json.gz", "rt", encoding="utf-8") as f:
            riot.crudo_linea = json.load(f)
        diana = next(p for p in riot.crudo["info"]["participants"] if p["championId"] == 131)
        rev = app.revisor.revisar(123, diana["puuid"], {"gank": None, "lineas": []}, None, intentos=1, pausa=0)
        self.assertEqual(riot.pedida, "EUW1_123")
        self.assertTrue(app.duelos.vista(riot.crudo["metadata"]["matchId"]))  # la partida también entra en tus duelos
        # pero solo tu registro, con la fecha de la partida: los otros nueve no son de Master+
        filas = app.duelos._db.execute("SELECT puuid, t FROM reg").fetchall()
        self.assertEqual(filas, [(diana["puuid"], riot.crudo["info"]["gameStartTimestamp"] / 1000)])
        self.assertEqual(len(rev["muertes"]), diana["deaths"])
        id_ = riot.crudo["metadata"]["matchId"]
        self.assertEqual(app.ultima_revision, id_)
        lista = app.revisiones()["lista"]
        self.assertEqual((lista[0]["id"], lista[0]["campeon"]), (id_, "Campeón 131"))
        self.assertEqual(app.revision(id_)["kda"], rev["kda"])
        json.dumps(app.revisiones())

    def test_ponerse_un_objetivo_y_dejarlo(self):
        from tests.test_progreso import partida

        app, _, _ = montar()
        yo = next(iter(app.cuentas))
        for i in range(40):
            app.cache.guardar_partida(partida(1_800_000_000_000 + i, i % 2 == 0, mio={"control": 0, "puuid": yo}))
        self.assertEqual(app.revisiones()["progreso"]["posiciones"][0]["n"], 40)
        self.assertFalse(app.poner_objetivo("JUNGLE", "vision")["ok"])  # en eso no hay diferencia
        self.assertIsNone(app.revisiones()["progreso"]["objetivo"])
        self.assertTrue(app.poner_objetivo("JUNGLE", "control")["ok"])
        self.assertEqual(app.revisiones()["progreso"]["objetivo"]["meta"], 1)
        self.assertTrue(app.poner_objetivo("", "")["ok"])
        self.assertIsNone(app.revisiones()["progreso"]["objetivo"])

    def test_la_revision_compara_la_tabla_de_top_o_bot(self):
        import gzip

        from deepprep import calculadora, lados, rutas

        app, riot, _ = montar()
        with gzip.open(DATOS / "partida.json.gz", "rt", encoding="utf-8") as f:
            riot.crudo = json.load(f)
        with gzip.open(DATOS / "linea.json.gz", "rt", encoding="utf-8") as f:
            riot.crudo_linea = json.load(f)
        ruta = rutas.extraer(riot.crudo, riot.crudo_linea)
        assert ruta
        app.calculadora.modelo = lados.ajustar([ruta] * calculadora.MINIMO)
        c = ruta["c"]
        tabla = app.calculadora.tabla(c[5:], c[:5], {x: app.datos.nombre(x) for x in c})
        diana = next(p for p in riot.crudo["info"]["participants"] if p["championId"] == 131)

        def revisar(tabla):
            panel = {"gank": None, "lineas": [], "lados": tabla}
            return app.revisor.revisar(123, diana["puuid"], panel, None, intentos=1, pausa=0)

        self.assertEqual(revisar(tabla)["lados"]["al_tres"], "bot")
        with self.assertLogs("deepprep.revisiones", "WARNING"):
            rev = revisar({"poco": False})  # una tabla rota no deja sin revisión
        self.assertIsNone(rev["lados"])
        self.assertEqual(rev["campeon"], "Campeón 131")

    def test_revision_sin_publicar(self):
        app, _, _ = montar()
        self.assertIsNone(app.revisor.revisar(1, "puuid-yo", None, None, intentos=2, pausa=0))

    def test_ajustes(self):
        app, _, _ = montar()
        self.assertFalse(app.guardar_ajustes({"atajo_overlay": "ctrl+nada"})["ok"])
        self.assertFalse(app.guardar_ajustes({"cuentas": ["sin-tag"]})["ok"])
        for raro in ("inf", "1e400", "nan"):  # OverflowError con int(): salía como excepción, no como «no vale»
            self.assertFalse(app.guardar_ajustes({"grabacion_max_gb": raro})["ok"], raro)
        self.assertTrue(
            app.guardar_ajustes(
                {"atajo_overlay": "Alt+X", "overlay_opacidad": 3, "notas": {"11": " no pelear solo ", "64": "  "}}
            )["ok"]
        )
        self.assertEqual(
            (app.cfg["atajo_overlay"], app.cfg["overlay_opacidad"], app.cfg["notas"]), ("alt+x", 1.0, {"11": "no pelear solo"})
        )
        self.assertEqual(
            app.notas_de([11, 64, 11], rivales={11}),
            [{"campeon": "Campeón 11", "icono": "", "texto": "no pelear solo", "rival": True}],
        )
        self.assertIn("campeones", app.ajustes())

    def test_la_cache_se_poda_una_vez_al_dia_y_con_el_cliente_quieto(self):
        app, _, lol = montar()
        viejo = int((time.time() - 200 * 86400) * 1000)
        for id_, puuids in (("EUW1_MIA", ["puuid-yo", "otro"]), ("EUW1_AJENA", ["otro"])):
            app.cache.guardar_partida(
                {"id": id_, "creacion": viejo, "cola": 420, "jug": [{"puuid": p, "pos": ""} for p in puuids]}
            )
        lol.fase = "ChampSelect"
        app.vigia.paso()
        app._fondo()
        self.assertIsNotNone(app.cache.partida("EUW1_AJENA"))  # con la partida cerca, nada
        lol.fase = "Lobby"
        app.vigia.paso()
        with registro_de("deepprep.app") as log:
            app._fondo()
        self.assertIsNone(app.cache.partida("EUW1_AJENA"))
        self.assertIsNotNone(app.cache.partida("EUW1_MIA"))
        self.assertIn("fuera 1 partidas de otros jugadores", log.getvalue())
        with mock.patch.object(app.cache, "podar") as podar:
            app._fondo()
        podar.assert_not_called()  # hasta mañana

    def test_los_datos_de_data_dragon_se_miran_cada_hora(self):
        """La app está días abierta: un parche con un campeón nuevo tiene que llegar sin cerrarla."""
        app, _, lol = montar()
        datos = app.datos
        assert isinstance(datos, DatosFalsos)
        app._fondo()
        self.assertEqual(datos.refrescados, 0)
        app._datos_mirados -= 3601
        lol.fase = "InProgress"
        app.vigia.paso()
        app._fondo()
        self.assertEqual(datos.refrescados, 0)  # en partida, no
        lol.fase = "EndOfGame"
        app.vigia.paso()
        app._fondo()
        app._fondo()
        self.assertEqual(datos.refrescados, 1)

    def test_recuerda_la_cuenta_secundaria(self):
        app, _, lol = montar()
        lol.fase = "Lobby"
        lol.nombre = "Otro"
        app.vigia.paso()
        self.assertEqual(app.cfg["cuentas"], ["Yo#EUW", "Otro#EUW"])
        app.vigia.paso()
        self.assertEqual(len(app.cfg["cuentas"]), 2)


class SeleccionDeCampeon(unittest.TestCase):
    def test_elegir_rol_mientras_el_vigia_lee_la_seleccion(self):
        app, _, lol = montar()
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [], "cola": 420, "mapa": 11, "pos": "JUNGLE"}
        app.vigia.paso()
        dentro, seguir, releida = threading.Event(), threading.Event(), threading.Event()
        original, seleccion = app.comparador.pool_contra, app._seleccion

        def lento(pos, *a):
            if pos == "JUNGLE":
                dentro.set()
                seguir.wait(5)
            return original(pos, *a)

        def releer():
            releida.set()
            type(seleccion).releer(seleccion)

        lol.eleccion = dict(lol.eleccion, rivales=[11])
        with mock.patch.object(app.comparador, "pool_contra", lento), mock.patch.object(seleccion, "releer", releer):
            vigia = threading.Thread(target=app.vigia.paso)
            vigia.start()
            self.assertTrue(dentro.wait(5))
            elige = threading.Thread(target=app.elegir_rol, args=("TOP",))
            elige.start()
            self.assertTrue(releida.wait(5))
            elige.join(0.2)  # sin el cerrojo acababa ya aquí, y el vigía la pisaba después
            seguir.set()
            vigia.join(5)
            elige.join(5)
        self.assertEqual(app.estado()["seleccion"]["rol"]["actual"], "TOP")

    def test_historial_contra_lo_que_eligen(self):
        app, _, lol = montar()

        def jug(puuid, equipo, campeon, gana):
            return {
                "puuid": puuid,
                "equipo": equipo,
                "campeon": campeon,
                "pos": "JUNGLE",
                "gana": gana,
                "pid": 1,
                "nombre": puuid,
                "tag": "",
                "k": 0,
                "d": 0,
                "a": 0,
                "ch": {},
            }

        ahora = int(time.time() * 1000)
        for i, (cola, gana) in enumerate([(420, True), (420, False), (440, True)]):
            app.cache.guardar_partida(
                {
                    "id": f"m{i}",
                    "creacion": ahora - i,
                    "duracion": 1800,
                    "cola": cola,
                    "mapa": 11,
                    "remake": False,
                    "equipos": {},
                    "jug": [jug("puuid-yo", 100, 131, gana), jug("r", 200, 11, not gana)],
                }
            )
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [11], "cola": 420}
        app.vigia.paso()
        sel = app.estado()["seleccion"]
        json.dumps(sel)
        self.assertEqual(sel["mio"]["nombre"], "Campeón 131")
        h = sel["historial"]
        # La flexible no cuenta en una selección de solo/dúo.
        self.assertEqual((h["n"], h["campeon"]["v"], h["cola_txt"]), (2, 1, " de solo/dúo"))
        self.assertEqual((h["vs"][0]["n"], h["vs"][0]["v"]), (2, 1))
        lol.fase = "Lobby"
        app.vigia.paso()
        self.assertIsNone(app.estado()["seleccion"])


class ModosDeJuego(unittest.TestCase):
    def aram(self, **cfg):
        """La partida de las pruebas, en ARAM (cola 450 en el Abismo)."""
        app, riot, lol = montar()
        app.cfg.update(cfg)
        riot.juego.update(gameQueueConfigId=450, mapId=12)
        lol.cola_id, lol.mapa_id = 450, 12
        return app, riot, lol

    def test_en_aram_solo_lo_basico(self):
        app, riot, lol = self.aram()
        historiales: list[str] = []

        def ids_partidas(puuid, **kw):
            historiales.append(puuid)
            return []

        riot.ids_partidas = ids_partidas
        lol.fase = "InProgress"
        app.vigia.paso()
        s = app.sesion
        self.assertEqual((s.modo, s.completo), ("aram", False))
        self.assertTrue(esperar(s))
        self.assertEqual(historiales, [])  # de nadie se pide el historial: solo su rango y su maestría
        p = app.estado()["panel"]
        json.dumps(p)
        self.assertEqual((p["cola"], p["modo"], p["completo"], p["rol"]["elegible"]), ("ARAM", "aram", False, False))
        vacio = (p["jungla"], p["rival_linea"], p["duelo"], p["historial"], p["gank"], p["lineas"], p["plan"])
        self.assertEqual(vacio, (None, None, None, None, None, [], []))
        filas = p["equipos"]["aliado"] + p["equipos"]["rival"]
        self.assertEqual({f["rol"] for f in filas}, {""})  # en ARAM no hay posiciones
        self.assertFalse(any(f["cargando"] for f in filas))
        self.assertEqual(filas[0]["liga"]["solo"]["txt"], "Diamante IV")
        # Nadie juega su campeón con maestría (la de mentira es de otro campeón): primera vez, sin esperar historial.
        self.assertTrue(all(any(e["t"] == "Primera vez" for e in f["etiquetas"]) for f in filas))
        self.assertEqual(
            [a["texto"].split(":")[0] for a in p["avisos"]],
            ["Rivales que casi no han jugado su campeón", "Aliados que casi no han jugado su campeón"],
        )

    def test_modo_apagado_sin_panel_ni_overlay_ni_grabacion(self):
        app, riot, lol = self.aram(modos={"aram": False})
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [], "cola": 450, "mapa": 12, "pos": ""}
        app.vigia.paso()
        self.assertEqual((app.estado()["apagada"], app.estado()["seleccion"]), ("ARAM", None))
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertEqual((app.partida_apagada, app.sesion, app.grabador.armados), ("ARAM", None, 0))
        self.assertIsNone(app.estado()["panel"])
        # Buscar a mano una partida funciona en cualquier modo.
        self.assertTrue(app.buscar("Otro#EUW")["ok"])
        self.assertEqual(app.sesion.origen, "manual")
        # La siguiente, una clasificatoria: todo vuelve.
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertIsNone(app.partida_apagada)
        riot.juego.update(gameQueueConfigId=420, mapId=11)
        lol.cola_id, lol.mapa_id, lol.fase = 420, 11, "InProgress"
        app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertEqual((app.sesion.origen, app.sesion.completo, app.grabador.armados), ("propia", True, 1))

    def test_el_panel_de_la_anterior_no_se_queda_en_un_modo_apagado(self):
        app, riot, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertEqual(app.sesion.origen, "propia")
        lol.fase = "EndOfGame"
        app.vigia.paso()
        app.cfg["modos"] = {"aram": False}
        riot.juego.update(gameQueueConfigId=450, mapId=12)
        lol.cola_id, lol.mapa_id, lol.fase = 450, 12, "InProgress"
        app.vigia.paso()
        self.assertIsNone(app.sesion)

    def test_seleccion_fuera_de_la_grieta(self):
        app, _, lol = self.aram()
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [], "cola": 450, "mapa": 12, "pos": ""}
        app.vigia.paso()
        sel = app.estado()["seleccion"]
        self.assertEqual((sel["basico"], sel["modo"], sel["duelo"], sel["pool"], sel["pos"]), (True, "ARAM", None, None, ""))
        self.assertEqual(sel["mio"]["nombre"], "Campeón 131")

    def test_ajustes_de_modos_y_rol(self):
        app, _, _ = montar()
        self.assertEqual(app.ajustes()["rol"], "JUNGLE")  # sin elegir ni partidas tuyas, jungla
        self.assertEqual(app.guardar_ajustes({"rol": "SUPPORT"}), {"ok": False, "error": "Ese rol no existe."})
        self.assertTrue(app.guardar_ajustes({"rol": "MIDDLE", "modos": {"aram": False, "inventado": True}})["ok"])
        self.assertEqual((app.cfg["rol"], app.cfg["modos"]), ("MIDDLE", {"aram": False}))
        self.assertEqual(app.ajustes()["rol"], "MIDDLE")

    def test_clasificatorias_de_5(self):
        app, riot, lol = montar()
        riot.juego.update(gameQueueConfigId=710, mapId=11)
        lol.cola_id, lol.mapa_id = 710, 11
        pedidos: list[tuple[int | None, str | None]] = []

        def ids_partidas(puuid, cola=None, tipo=None, **kw):
            pedidos.append((cola, tipo))
            return []

        riot.ids_partidas = ids_partidas
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [11], "cola": 710, "mapa": 11, "pos": "JUNGLE"}
        app.vigia.paso()
        est = app.estado()
        self.assertIsNone(est["apagada"])
        self.assertFalse(est["seleccion"]["basico"])
        self.assertEqual(est["seleccion"]["historial"]["cola_txt"], " de 5")
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        self.assertEqual((app.sesion.modo, app.sesion.completo, app.grabador.armados), ("de_cinco", True, 1))
        self.assertTrue(pedidos and all(p == (None, "ranked") for p in pedidos))
        panel = app.estado()["panel"]
        self.assertEqual((panel["cola"], panel["modo"], panel["completo"]), ("Clasificatorias de 5", "de_cinco", True))
        yo = next(f for f in panel["equipos"]["aliado"] if f["soy_yo"])
        self.assertEqual((yo["liga"]["solo"]["txt"], yo["liga"]["cinco"]["txt"]), ("Diamante IV", "Esmeralda III"))
        # Cambio de LP tras la partida con la liga de RANKED_PREMADE_5x5.
        riot.ligas = lambda puuid, cancelada=None: [
            {"queueType": "RANKED_PREMADE_5x5", "tier": "EMERALD", "rank": "III", "leaguePoints": 42, "wins": 10, "losses": 7}
        ]
        lp = app.revisor.cambio_lp("puuid-yo", panel, 710)
        self.assertEqual(lp["cambio"], 22)


class TuRol(unittest.TestCase):
    def test_principal_elegido_y_otra_seleccion(self):
        app, _, lol = montar()
        app.cfg["rol"] = "MIDDLE"
        lol.fase = "InProgress"
        app.vigia.paso()
        s = app.sesion
        self.assertTrue(esperar(s))
        p = app.estado()["panel"]
        mia = next(f for f in p["equipos"]["aliado"] if f["soy_yo"])
        # Sin Aplastar, el principal vale tal cual.
        self.assertEqual(
            (s.mi_rol, mia["rol"], p["rol"]),
            ("MIDDLE", "MIDDLE", {"actual": "MIDDLE", "motivo": "tu rol principal", "elegible": True}),
        )
        self.assertEqual(
            sorted(f["rol"] for f in p["equipos"]["aliado"]), sorted(["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"])
        )
        # Lo cambias en el panel: se reparten otra vez y tu rival de línea es el de tu nueva posición.
        self.assertEqual(app.elegir_rol("SUPPORT"), {"ok": False, "error": "Ese rol no existe."})
        self.assertEqual(app.elegir_rol("TOP"), {"ok": True})
        self.assertTrue(esperar(s))
        p = app.estado()["panel"]
        self.assertEqual((s.mi_rol, p["rol"]["actual"], p["rol"]["motivo"]), ("TOP", "TOP", "elegido por ti"))
        rival_top = next(f for f in p["equipos"]["rival"] if f["rol"] == "TOP")
        self.assertEqual(p["rival_linea"]["nombre"], rival_top["nombre"])
        # En la selección siguiente se olvida: manda la posición que te toque.
        lol.fase = "ChampSelect"
        lol.eleccion = {"mio": 131, "aliados": [], "rivales": [], "cola": 420, "pos": "BOTTOM"}
        app.vigia.paso()
        self.assertEqual(
            app.estado()["seleccion"]["rol"], {"actual": "BOTTOM", "motivo": "el que te ha tocado", "elegible": True}
        )
        self.assertEqual(app.elegir_rol("UTILITY"), {"ok": True})
        self.assertEqual(app.estado()["seleccion"]["rol"]["actual"], "UTILITY")
        self.assertEqual(app.estado()["seleccion"]["pos"], "support")

    def test_de_jungla_no_hay_rival_de_linea(self):
        app, _, lol = montar()
        app.cfg["rol"] = "JUNGLE"
        app.rol_elegido = "JUNGLE"
        lol.fase = "InProgress"
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        p = app.estado()["panel"]
        self.assertEqual((p["rol"]["actual"], p["rival_linea"]), ("JUNGLE", None))


class RecolectorPorRegion(unittest.TestCase):
    def test_tu_region_va_con_el_cliente_del_panel_y_las_demas_aparte(self):
        for region in ("europe", "asia"):
            with self.subTest(region=region):
                cfg = dict(config.POR_DEFECTO, cuentas=["Yo#EUW"], region=region, revisar=False, grabar=False)
                riot = RiotFalso(None)
                app = crear(cfg, riot, LolFalso())
                with (
                    mock.patch.object(rec.config, "cargar", dict),
                    mock.patch.object(rec.Recolector, "arrancar", return_value=True),
                ):
                    app._arrancar_recolector()
                r = app.recolector
                assert r is not None
                self.assertIs(r.cliente_propio, riot)  # comparte cuota con el panel: solo con el cliente quieto
                self.assertEqual(r.cuota_libre, app._cuota_libre)
                fuera = sorted(c.region for c in r.clientes)
                self.assertEqual(len(fuera), len(rec.TODAS) - 1)
                self.assertNotIn(f"{region}.api.riotgames.com", fuera)  # la tuya no va dos veces
                self.assertEqual(rec.de_fuera(region), [(p, x) for p, x in rec.TODAS if x != region])


class Arranque(unittest.TestCase):
    """Lo que hace la app al arrancar y sus hilos de fondo, sin lanzarlos de verdad."""

    def test_arrancar(self):
        app, riot, _ = montar()
        hilos: list[str] = []
        with (
            mock.patch(
                "deepprep.app.threading.Thread", side_effect=lambda **kw: mock.Mock(start=lambda: hilos.append(kw["name"]))
            ),
            mock.patch.object(rec.config, "cargar", dict),
            mock.patch.object(rec.Recolector, "arrancar", return_value=True),
        ):
            app.arrancar()
        self.assertEqual(hilos, ["vigia", "riot", "fondo"])
        self.assertIsNotNone(app.recolector)  # con cuentas ya se sabe la región
        # Con la clave rechazada al arrancar, se dice en el panel y la app sigue.
        app, riot, _ = montar()
        riot.clave_mala = True
        with mock.patch("deepprep.app.threading.Thread"), mock.patch.object(rec.Recolector, "arrancar", return_value=False):
            app.arrancar()
        app.mis_cuentas.comprobada, app.mis_cuentas.ultima_prueba = False, 0.0
        with mock.patch("deepprep.app.time.sleep", side_effect=SystemExit), self.assertRaises(SystemExit):
            app._bucle(app.vigia.preguntar_a_riot, 1)
        clave = app.estado()["clave"]
        self.assertEqual((clave["ok"], clave["error"]), (False, "caducada"))
        self.assertIsNone(app.recolector)  # otro recolector en marcha (el suelto): este no

    def test_el_recolector_espera_al_cliente_si_no_hay_cuentas(self):
        cfg = dict(config.POR_DEFECTO, revisar=False, grabar=False)
        app = crear(cfg, RiotFalso(None), LolFalso())
        with (
            mock.patch("deepprep.app.threading.Thread"),
            mock.patch.object(rec.Recolector, "arrancar", return_value=True) as arrancar,
        ):
            app._al_ver_cliente()  # antes de arrancar la app, nada
            app.arrancar()
            arrancar.assert_not_called()
            with mock.patch.object(rec.config, "cargar", dict):
                app._al_ver_cliente()
        arrancar.assert_called_once()
        app.cfg["recolectar"] = False
        app.recolector = None
        app._arrancar_recolector()
        self.assertIsNone(app.recolector)

    def test_los_hilos_de_fondo_no_mueren_por_un_fallo(self):
        class Fin(BaseException):
            pass

        app, _, _ = montar()
        for error in (ClaveInvalida("caducada"), ErrorRiot("503"), KeyError("raro")):
            with (
                mock.patch("deepprep.app.time.sleep", side_effect=Fin),
                registro_de("deepprep.app") as log,
                self.assertRaises(Fin),
            ):
                app._bucle(mock.Mock(side_effect=error), 1)
            if isinstance(error, ClaveInvalida):
                self.assertEqual(app.error_clave, "caducada")
            else:
                self.assertIn("503" if isinstance(error, ErrorRiot) else "Fallo suelto", log.getvalue())

    def test_una_tarea_rota(self):
        app, _, _ = montar()
        with registro_de("deepprep.app") as log:
            app._fallo_tarea(ErrorRiot("429 en /x"))
            app._fallo_tarea(KeyError("info"))
            app._fallo_tarea(ClaveInvalida("caducada"))
        self.assertIn("429 en /x", log.getvalue())
        self.assertIn("Tarea rota", log.getvalue())
        self.assertEqual(app.error_clave, "caducada")

    def test_la_cuota_libre_para_el_recolector(self):
        app, _, lol = montar()
        self.assertTrue(app._cuota_libre())
        lol.fase = "ChampSelect"
        app.vigia.paso()
        self.assertFalse(app._cuota_libre())
        lol.fase = "Lobby"
        app.vigia.paso()
        app.partidas.sync = {"hechas": 1, "total": 5}  # aún bajando tu historial
        self.assertFalse(app._cuota_libre())

    def test_mientras_juegas_el_recolector_espera(self):
        app, _, lol = montar()
        fuera = mock.Mock(region="asia.api.riotgames.com", plataforma="kr.api.riotgames.com", limitador=Limitador())
        app.recolector = mock.Mock(clientes=[fuera])
        lol.fase = "Lobby"
        app._vigilar()
        self.assertEqual(fuera.limitador._espera(fuera.region, False), 0)
        lol.fase = "InProgress"
        app._vigilar()
        for host in (fuera.region, fuera.plataforma):
            self.assertGreater(fuera.limitador._espera(host, False), 5)
        lol.fase = "EndOfGame"
        app._vigilar()
        self.assertLessEqual(fuera.limitador._espera(fuera.region, False), FRENO_RECOLECTOR_S)  # no se alarga más

    def test_las_partidas_de_duelos_se_cuentan_de_fondo_y_sin_jugar(self):
        """Contarlas es leer la tabla entera (170 MB con la base de verdad): ni al leer el estado ni en partida."""
        app, _, lol = montar()
        app.recolector = mock.Mock(clientes=[])
        with mock.patch.object(app.duelos, "resumen", return_value={"partidas": 2, "miradas": 5}) as contar:
            self.assertEqual(app.estado()["recolector"], {"activo": True, "pool": []})
            lol.fase = "InProgress"
            app.vigia.mirar_cliente()
            app._fondo()
            contar.assert_not_called()
            lol.fase = "Lobby"
            app.vigia.mirar_cliente()
            app._fondo()
            app._fondo()
            contar.assert_called_once_with()
            self.assertEqual(app.estado()["recolector"]["miradas"], 5)

    def test_lo_que_cambia_al_guardar_los_ajustes(self):
        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        s = app.sesion
        assert s is not None
        s._sucio = False
        with mock.patch("deepprep.app.threading.Thread") as hilo:
            app._ajustes_guardados({"grabar": False, "cuentas": ["Otra#EUW"]})
        self.assertIsNone(app.grabador)
        self.assertEqual(hilo.call_args.kwargs["args"], ("Otra#EUW",))
        self.assertTrue(s._sucio)  # las notas y las reglas nuevas salen ya en el panel
        app._ajustes_guardados({"grabar": True})
        self.assertIsNotNone(app.grabador)

    def test_salir(self):
        app, _, _ = montar()
        self.assertFalse(app.salir()["ok"])  # sin ventanas ni nadie que la cierre
        cerrar = threading.Event()
        app.al_salir = cerrar.set
        self.assertEqual(app.salir(), {"ok": True})
        self.assertTrue(cerrar.wait(5))


class BusquedaManual(unittest.TestCase):
    def test_buscar_y_volver(self):
        app, _, lol = montar()
        lol.fase = "Lobby"
        self.assertFalse(app.buscar("Nadie#EUW")["ok"])
        self.assertFalse(app.buscar("sin-almohadilla")["ok"])
        self.assertTrue(app.buscar("Otro#EUW")["ok"])
        self.assertEqual((app.sesion.origen, app.sesion.yo, app.sesion.mi_equipo), ("manual", "puuid-otro", 200))
        self.assertEqual(app.estado()["panel"]["recordatorios"], [])
        app.volver()
        self.assertIsNone(app.sesion)

    def test_la_busqueda_no_se_pisa_hasta_la_siguiente_partida(self):
        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        app.buscar("Otro#EUW")
        manual = app.sesion
        app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertIs(app.sesion, manual)
        lol.fase = "Lobby"
        app.vigia.paso()
        lol.fase = "InProgress"
        app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertEqual(app.sesion.origen, "propia")

    def test_buscar_a_otro_no_pierde_tu_partida(self):
        app, _, lol = montar()
        fin = []
        app.sesiones._al_terminar = lambda s: fin.append(s.origen)
        lol.fase = "InProgress"
        app.vigia.paso()
        mia = app.sesion
        self.assertTrue(app.buscar("Otro#EUW")["ok"])
        self.assertEqual((app.sesion.origen, mia.cancelada), ("manual", False))
        app.volver()
        self.assertIs(app.sesion, mia)  # al momento, sin volver a cargarla
        app.buscar("Otro#EUW")
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertEqual((fin, app.sesion.origen), (["propia"], "manual"))

    def test_buscar_antes_de_que_riot_de_la_tuya(self):
        app, riot, lol = montar()
        juego, riot.juego = riot.juego, None
        lol.fase = "InProgress"
        app.vigia.paso()
        riot.juego = juego
        app.buscar("Otro#EUW")
        app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertEqual((app.sesion.origen, app.sesiones.propia.yo), ("manual", "puuid-yo"))

    def test_buscarte_a_ti_ensena_tu_partida(self):
        app, _, lol = montar()
        lol.fase = "InProgress"
        app.vigia.paso()
        mia = app.sesion
        app.buscar("Otro#EUW")
        self.assertTrue(app.buscar("Yo#EUW")["ok"])
        self.assertIs(app.sesion, mia)


class TusCuentas(unittest.TestCase):
    def con_dos(self):
        app, riot, lol = montar()
        app.cfg["cuentas"] = ["Yo#EUW", "Dos#EUW"]
        app.comprobar_clave()
        return app, riot, lol

    def test_arrancar_sin_red(self):
        """Valen las cuentas que ya se conocían, sin esperar a Riot; las demás se buscan en cuanto hay red. Hasta entonces
        no se borra ninguna partida: las de la cuenta que falta parecerían de otro."""
        antes, _, _ = self.con_dos()
        vieja = {"id": "EUW1_1", "creacion": 1, "cola": 420, "jug": [{"puuid": "puuid-tres"}]}
        antes.cache.guardar_partida(vieja)
        riot = RiotFalso(None)
        cfg = dict(antes.cfg, cuentas=["Yo#EUW", "Dos#EUW", "Tres#EUW"])
        app = crear(cfg, riot, LolFalso(), cache=antes.cache)
        with (
            mock.patch.object(riot, "cuenta_por_riot_id", side_effect=ErrorRiot("Sin conexión")) as pedir,
            mock.patch("deepprep.app.threading.Thread"),
            mock.patch.object(rec.Recolector, "arrancar", return_value=False),
            mock.patch.object(rec.config, "cargar", dict),
            mock.patch.object(app.actualizador, "arrancar"),
        ):
            app.arrancar()
            pedir.assert_not_called()  # el hilo de la ventana no espera a la red
            self.assertEqual(set(app.cuentas), {"puuid-yo", "puuid-dos"})
            with self.assertRaises(ErrorRiot):
                app.vigia.preguntar_a_riot()
            app.podar_cache()
        self.assertIsNotNone(app.cache.partida("EUW1_1"))
        app.mis_cuentas.ultima_prueba = 0  # pasa el rato, con red
        app.vigia.preguntar_a_riot()
        self.assertEqual(set(app.cuentas), {"puuid-yo", "puuid-dos", "puuid-tres"})
        app.podar_cache()
        self.assertIsNotNone(app.cache.partida("EUW1_1"))

    def test_quitar_una_cuenta_vale_al_momento(self):
        app, _, _ = self.con_dos()
        with mock.patch("deepprep.app.threading.Thread"):
            self.assertTrue(app.guardar_ajustes({"cuentas": ["yo#euw"]})["ok"])
        self.assertEqual(set(app.cuentas), {"puuid-yo"})

    def test_la_clave_de_otra_aplicacion_no_borra_las_revisiones(self):
        app, riot, _ = montar()
        app.cache.kv_set("revision:X", {"id": "X"})
        riot.cuenta_por_riot_id = lambda n, t: {"puuid": "OTRO", "gameName": n, "tagLine": t}
        with registro_de("deepprep.cuentas"):
            app.comprobar_clave()
        self.assertEqual((set(app.cuentas), app.revision("X")["id"]), ({"OTRO"}, "X"))

    def test_una_cuenta_que_riot_no_conoce_no_se_pregunta_sin_parar(self):
        app, riot, lol = montar()
        lol.fase, lol.nombre = "Lobby", "Nueva"
        with mock.patch.object(riot, "cuenta_por_riot_id", return_value=None) as pedir:
            for _ in range(5):
                app.vigia.paso()
            pedir.assert_called_once()
            ahora = time.time()
            with mock.patch("deepprep.vigia.time.time", return_value=ahora + SIN_CUENTA_S + 1):
                app.vigia.paso()
            self.assertEqual(pedir.call_count, 2)
            lol.nombre = "Tercera"  # otra cuenta sí se pregunta
            app.vigia.paso()
            self.assertEqual(pedir.call_count, 3)


class ClaveDeOtraAplicacion(unittest.TestCase):
    """A media partida se pone una clave de otra aplicación: Riot da otros PUUID y rechaza los de antes."""

    def montar(self):
        app, riot, lol = montar()
        fin = []
        app.sesiones._al_terminar = lambda s: fin.append((s.id, s.yo))
        lol.fase, lol.segundos = "InProgress", 600.0
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        return app, riot, lol, fin

    def cambiar_clave(self, app, riot):
        juego = json.loads(json.dumps(riot.juego))
        for p in juego["participants"]:
            p["puuid"] = f"{p['puuid']}-B"
        riot.juego = juego
        riot.cuenta_por_riot_id = lambda n, t: {"puuid": f"puuid-{n.lower()}-B", "gameName": n, "tagLine": t}
        app.mis_cuentas.error_clave, app.mis_cuentas.ultima_prueba = "caducada", 0

    def test_tu_partida_sigue_y_se_abre_con_los_puuid_nuevos(self):
        app, riot, lol, fin = self.montar()
        vieja = app.sesion
        self.cambiar_clave(app, riot)
        with registro_de("deepprep.cuentas"), mock.patch.object(riot, "ligas", wraps=riot.ligas) as ligas:
            app.vigia.paso()
            self.assertTrue(esperar(app.sesion))
        self.assertEqual((app.sesion.id, app.sesion.yo, vieja.cancelada), (vieja.id, "puuid-yo-B", True))
        self.assertTrue(all(c.args[0].endswith("-B") for c in ligas.call_args_list))
        self.assertEqual((fin, app.modo, app.grabador.armados), ([], "juego", 1))  # ni acaba ni se graba otra vez
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertEqual(fin, [(vieja.id, "puuid-yo-B")])

    def test_si_acaba_antes_de_que_riot_la_de_se_revisa_igual(self):
        app, riot, lol, fin = self.montar()
        self.cambiar_clave(app, riot)
        riot.juego = None
        with registro_de("deepprep.cuentas"):
            app.vigia.paso()
        self.assertEqual((fin, app.modo), ([], "juego"))
        lol.fase = "EndOfGame"
        app.vigia.paso()
        self.assertEqual(len(fin), 1)

    def test_la_buscada_a_mano_se_deja(self):
        app, riot, _, _ = self.montar()
        self.assertTrue(app.buscar("Otro#EUW")["ok"])
        self.cambiar_clave(app, riot)
        with registro_de("deepprep.cuentas"):
            app.vigia.paso()
        self.assertEqual((app.sesion.origen, app.sesion.yo, app.sesiones.manual), ("propia", "puuid-yo-B", None))


class Clave(unittest.TestCase):
    def test_con_la_clave_rechazada_se_sigue_mirando_el_cliente(self):
        app, riot, lol = montar()
        fin = []
        app.sesiones._al_terminar = lambda s: fin.append(s.id)
        lol.fase = "InProgress"
        app.vigia.paso()
        primera = app.sesion.id
        riot.clave_mala = True
        app.mis_cuentas.error_clave, app.mis_cuentas.ultima_prueba = "caducada", time.time()
        with mock.patch.object(riot, "partida_activa") as pedir:
            for fase in ("EndOfGame", "Lobby", "ChampSelect", "InProgress"):
                lol.fase = fase
                app.vigia.paso()
                self.assertEqual(app.fase, fase)
            pedir.assert_not_called()
        self.assertEqual((fin, app.grabador.armados, app.modo), ([primera], 2, "carga"))
        riot.clave_mala, riot.juego = False, dict(riot.juego, gameId=999)
        app.mis_cuentas.ultima_prueba = app.vigia.ultimo_sondeo = 0
        app.vigia.paso()
        self.assertEqual((app.sesion.id, app.error_clave), (999, ""))

    def test_formato_y_reintento(self):
        app, riot, _ = montar()
        self.assertFalse(app.poner_clave("hola")["ok"])
        for mal_pegada in ("RGAPI-1234 5678", "RGAPI-1234\r\nX-Otra: 1", "RGAPI-", "RGAPI-ñ"):
            self.assertFalse(app.poner_clave(mal_pegada)["ok"], mal_pegada)
        riot.clave_mala = True
        guardar, config.guardar_clave = config.guardar_clave, lambda clave: None
        try:
            self.assertEqual(app.poner_clave(" RGAPI-0a1b2c3d-nueva\n"), {"ok": True, "pendiente": True})
            self.assertFalse(app.estado()["clave"]["ok"])
            riot.clave_mala = False
            app.mis_cuentas.ultima_prueba = 0
            app.vigia.paso()
            self.assertTrue(app.estado()["clave"]["ok"])
        finally:
            config.guardar_clave = guardar


class PrimeraVez(unittest.TestCase):
    """Lo que la app dice de la clave y de las cuentas a quien acaba de instalarla."""

    def setUp(self):
        guardar = mock.patch.object(config, "guardar_clave")
        guardar.start()
        self.addCleanup(guardar.stop)
        self.app, self.riot, _ = montar()

    def probar(self, ahora):
        self.app.mis_cuentas.ultima_prueba = 0
        return self.app.mis_cuentas.poner_al_dia(ahora)

    def test_una_clave_recien_pegada_no_se_da_por_mala_en_seguida(self):
        self.riot.clave_mala = True
        self.app.poner_clave("RGAPI-nueva")
        with self.assertRaisesRegex(ClaveInvalida, "Clave guardada"):
            self.probar(time.time())
        with self.assertRaisesRegex(ClaveInvalida, "caducada"):
            self.probar(time.time() + 600)

    def test_sin_red_lo_dice_y_se_arregla_solo(self):
        with (
            registro_de("deepprep.cuentas"),
            mock.patch.object(self.riot, "cuenta_por_riot_id", side_effect=ErrorRiot("Sin conexión")),
        ):
            self.assertEqual(self.app.poner_clave("RGAPI-nueva"), {"ok": True, "pendiente": True})
            with self.assertRaises(ErrorRiot):
                self.probar(time.time())
            clave = self.app.estado()["clave"]
            self.assertTrue(clave["sin_conexion"] and clave["pendiente"])
            self.assertIn("no hay conexión", clave["error"])
        self.assertTrue(self.probar(time.time()))
        clave = self.app.estado()["clave"]
        self.assertEqual((clave["ok"], clave["sin_conexion"], clave["pendiente"]), (True, False, False))

    def test_una_cuenta_mal_escrita_se_dice_y_otra_que_ya_se_conocia_no(self):
        with mock.patch.object(self.riot, "cuenta_por_riot_id", return_value=None):
            self.app.comprobar_clave()
            self.assertEqual(self.app.estado()["clave"]["no_existen"], [])  # le ha cambiado el nombre: ya se conocía
            self.app.cfg["cuentas"] = ["Invocadr#EUW", "Otr#EUW", "Yo#EUW"]
            self.app.comprobar_clave()
            self.assertEqual(self.app.estado()["clave"]["no_existen"], ["Invocadr#EUW", "Otr#EUW"])
        self.app.comprobar_clave()
        self.assertEqual(self.app.estado()["clave"]["no_existen"], [])


class CanalDeControl(unittest.TestCase):
    """El servidor local: solo el estado (para leerlo), enseñar la ventana y cerrar; el panel web ya no está."""

    PUERTO = 0  # el que dé Windows: uno fijo puede estar ocupado
    app: App
    srv: servidor.Servidor

    @classmethod
    def setUpClass(cls):
        cls.app, _, _ = montar()
        cls.srv = servidor.crear(cls.app, 0)
        cls.PUERTO = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def pedir(self, ruta, cuerpo=None, cabeceras=None):
        datos = None if cuerpo is None else json.dumps(cuerpo).encode()
        pet = urllib.request.Request(f"http://127.0.0.1:{self.PUERTO}{ruta}", data=datos, headers=cabeceras or {})
        try:
            with urllib.request.urlopen(pet, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_estado_y_nada_del_panel_web(self):
        codigo, cuerpo = self.pedir("/api/estado")
        self.assertEqual(codigo, 200)
        self.assertIn("fase_txt", json.loads(cuerpo))
        for ruta in ("/", "/js/main.js", "/estilo.css", "/api/revisiones", "/ddragon/campeon/Diana.png", "/no-existe"):
            self.assertEqual(self.pedir(ruta)[0], 404, ruta)
        propio = {"Origin": f"http://127.0.0.1:{self.PUERTO}"}
        for ruta in ("/api/clave", "/api/ajustes", "/api/buscar"):
            self.assertEqual(self.pedir(ruta, {}, propio)[0], 404, ruta)

    def test_otra_web_no_puede_tocar_la_app(self):
        ajena = {"Origin": "https://ejemplo.com"}
        self.assertEqual(self.pedir("/api/salir", {}, ajena)[0], 403)
        self.assertEqual(self.pedir("/api/estado", None, {"Host": "ejemplo.com"})[0], 403)
        propio = {"Origin": f"http://127.0.0.1:{self.PUERTO}"}
        # Sin ventanas no hay nada que enseñar.
        self.assertEqual(self.pedir("/api/mostrar", {}, propio), (200, b'{"ok": false}'))

    def test_sin_ventanas_tambien_se_cierra_desde_el_canal(self):
        """El instalador pide con /api/salir que se cierre la copia en marcha antes de copiar encima: sin ventanas
        (--sin-ventana, o si Qt no arranca) también tiene que cerrarse."""
        from deepprep import __main__ as arranque

        app, _, _ = montar()
        app.cfg["siempre_en_marcha"] = True
        hilo = threading.Thread(target=arranque._seguir_mientras_haga_falta, args=(app,), daemon=True)
        with registro_de("deepprep"):
            hilo.start()
            limite = time.time() + 5
            while app.al_salir is None and time.time() < limite:
                time.sleep(0.01)
            self.assertEqual(app.salir(), {"ok": True})
            hilo.join(5)
        self.assertFalse(hilo.is_alive())

    def crudo(self, largo, cuerpo=b""):
        """Un POST a mano, con el Content-Length que se quiera (urllib pone el de verdad)."""
        import http.client

        con = http.client.HTTPConnection("127.0.0.1", self.PUERTO, timeout=5)
        try:
            con.putrequest("POST", "/api/mostrar", skip_host=True)
            con.putheader("Host", f"127.0.0.1:{self.PUERTO}")
            con.putheader("Content-Length", largo)
            con.endheaders(cuerpo)
            return con.getresponse().status
        finally:
            con.close()

    def test_un_cuerpo_que_no_vale_no_deja_el_hilo_esperando(self):
        """Un Content-Length enorme o negativo se contesta sin leer: si no, el hilo esperaría datos que no llegan."""
        self.assertEqual(self.crudo(str(50 * 1024 * 1024)), 413)
        self.assertEqual(self.crudo("-1"), 400)
        self.assertEqual(self.crudo("muchos"), 400)
        self.assertEqual(self.crudo("3", b"{no"), 400)
        self.assertEqual(self.crudo("2", b"{}"), 200)


if __name__ == "__main__":
    unittest.main()
