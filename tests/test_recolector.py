"""El recolector de duelos de Master+ con una API de Riot de mentira: a quién mira, qué guarda y qué marca como visto.

La partida es la real anonimizada de tests/datos: Diana (131) de jungla contra Maestro Yi (11), puuid-demo-07 y -02.
"""

import copy
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import recolector as rec
from deepprep.base_duelos import BaseDuelos
from deepprep.riot import ClaveInvalida, ErrorRiot
from tests import registro_de

DATOS = Path(__file__).parent / "datos"


def cargar(nombre: str) -> Any:
    with gzip.open(DATOS / nombre, "rt", encoding="utf-8") as f:
        return json.load(f)


PARTIDA, LINEA = cargar("partida.json.gz"), cargar("linea.json.gz")
ID = PARTIDA["metadata"]["matchId"]
DIANA, YI = "puuid-demo-07", "puuid-demo-02"


class Riot:
    """La API de Riot de una región: unas ligas de Master+, el historial de cada jugador y sus partidas."""

    def __init__(self, region: str = "europe", plataforma: str = "euw1") -> None:
        self.region = f"{region}.api.riotgames.com"
        self.plataforma = f"{plataforma}.api.riotgames.com"
        self.ligas = {"challengerleagues": [YI], "grandmasterleagues": [], "masterleagues": ["puuid-master"]}
        self.historial: dict[str, list[str]] = {YI: [ID], DIANA: [ID], "puuid-master": ["OTRA"]}
        self.partidas = {ID: copy.deepcopy(PARTIDA), "OTRA": self.otra()}
        self.lineas = {ID: LINEA}
        self.pedidas: list[str] = []

    @staticmethod
    def otra() -> Any:
        """Una partida sin nadie de tu pool (todos con otros campeones)."""
        p = copy.deepcopy(PARTIDA)
        p["metadata"]["matchId"] = "OTRA"
        for x in p["info"]["participants"]:
            x["championId"] = 1
        return p

    def liga_de_elite(self, liga, fondo=False, cancelada=None):
        return {"entries": [{"puuid": p} for p in self.ligas[liga]]}

    def ids_partidas(self, puuid, cola=None, n=20, desde=None, fondo=False, **kw):
        return self.historial.get(puuid, [])

    def partida(self, id_, fondo=False, cancelada=None):
        self.pedidas.append(id_)
        return copy.deepcopy(self.partidas.get(id_))

    def linea(self, id_, fondo=False, cancelada=None):
        self.pedidas.append(f"{id_}/linea")
        return self.lineas.get(id_)


class Recogida(unittest.TestCase):
    def setUp(self):
        self.base = BaseDuelos(":memory:")
        self.addCleanup(self.base.cerrar)
        self.pool = [(131, "JUNGLE")]
        self.mias: list[Any] = []
        self.refs: list[Any] = []
        self.r = rec.Recolector(
            self.base,
            str,
            set(),
            pool=lambda: self.pool,
            mis_partidas=lambda: self.mias,
            mis_puuids=lambda: {"puuid-yo"},
            cuota_libre=lambda: True,
            referencias=lambda: self.refs,
        )
        self.riot = Riot()
        self.cliente: Any = self.riot

    def test_una_vuelta_por_master(self):
        """De cada jugador de Master+ mira sus partidas recientes. Si sale alguien con un campeón de tu pool, guarda su
        duelo y, si está en las listas, sigue a ese jugador; lo que no sirve queda como visto, para no pedirlo otra vez."""
        self.r._vuelta(self.cliente, propia=False)
        self.assertEqual({r["_p"] for r in self.base.duelo(131, "JUNGLE", 11)}, {DIANA})  # solo lo de tu pool
        self.assertEqual(self.base.duelo(11, "JUNGLE", 131), [])
        self.assertEqual(self.r.estado["nuevas"], 1)
        self.assertTrue(self.base.vista(ID) and self.base.vista("OTRA"))
        self.assertEqual(self.riot.pedidas.count(ID), 1)  # la de Master+ de Yi: a Diana, fuera de las listas, no se la sigue
        self.assertEqual(self.base.niveles(), {YI: "CHALLENGER", "puuid-master": "MASTER"})
        self.assertEqual(self.base.resumen(), {"partidas": 1, "miradas": 2})

    def test_guarda_los_primeros_minutos_de_las_de_master(self):
        self.r._vuelta(self.cliente, propia=False)
        self.assertEqual([r["c"][6] for r in self.base.rutas()], [131])  # una fila por partida; Diana, jungla del rojo

    def test_de_tu_region_los_primeros_minutos_de_todas_hasta_tener_de_sobra(self):
        """Sale una partida sin nadie de tu pool: en tu región se guarda (sin duelos) hasta RUTAS_PROPIAS; fuera, nunca."""
        self.riot.lineas["OTRA"] = LINEA
        for propia, tope, guardadas in ((False, 10, 0), (True, 0, 0), (True, 10, 1)):
            with self.subTest(propia=propia, tope=tope), mock.patch.object(rec, "RUTAS_PROPIAS", tope):
                self.base._db.executescript("DELETE FROM vista; DELETE FROM rutas; DELETE FROM reg;")
                self.riot.pedidas.clear()
                self.r.estado["nuevas"] = 0
                self.riot.ligas = {"challengerleagues": [], "grandmasterleagues": [], "masterleagues": ["puuid-master"]}
                self.base._db.execute("DELETE FROM kv")
                self.r._vuelta(self.cliente, propia=propia)
                self.assertEqual((len(list(self.base.rutas())), self.riot.pedidas.count("OTRA/linea")), (guardadas,) * 2)
                self.assertTrue(self.base.vista("OTRA"))
                self.assertEqual((self.r.estado["nuevas"], self.base.resumen()["partidas"]), (0, 0))

    def test_una_a_medias_por_la_cuota_no_cuenta_como_vista(self):
        """También la de tu región que solo se baja por sus primeros minutos: si el panel necesita la cuota, se deja."""
        libre = [True]
        self.r.cuota_libre = lambda: libre[0]
        self.riot.ligas = {"challengerleagues": [], "grandmasterleagues": [], "masterleagues": ["puuid-master"]}

        def linea(id_, fondo=False, cancelada=None):
            libre[0] = False
            self.assertTrue(fondo and cancelada())

        with mock.patch.object(self.riot, "linea", side_effect=linea) as pedida:
            self.r._vuelta(self.cliente, propia=True)
        pedida.assert_called_once()
        self.assertFalse(self.base.vista("OTRA"))

    def test_sin_los_primeros_minutos_el_duelo_se_guarda_igual(self):
        with (
            mock.patch.object(rec.rutas, "extraer", side_effect=KeyError("position")),
            registro_de("deepprep.recolector") as log,
        ):
            self.r._vuelta(self.cliente, propia=False)
        self.assertEqual((len(self.base.duelo(131, "JUNGLE", 11)), list(self.base.rutas())), (1, []))
        self.assertIn("formato inesperado", log.getvalue())

    def test_las_ligas_de_master_valen_un_dia(self):
        self.assertEqual(sorted(self.r._semillas(self.cliente, propia=False)), sorted([YI, "puuid-master"]))
        self.riot.ligas["masterleagues"] = ["otro"]
        self.assertNotIn("otro", self.r._semillas(self.cliente, propia=False))

    def test_con_las_ligas_vacias_espera(self):
        """Al empezar la temporada no hay nadie en Master+: sin pausa, se volvían a pedir sin parar."""
        self.riot.ligas = {liga: [] for liga in self.riot.ligas}
        with mock.patch.object(self.r.parar, "wait") as esperar:
            self.r._vuelta(self.cliente, propia=False)
        esperar.assert_called_once_with(rec.SIN_LIGAS_S)
        self.riot.ligas["masterleagues"] = ["puuid-master"]  # no se han guardado vacías para todo el día
        self.assertEqual(self.r._semillas(self.cliente, propia=False), ["puuid-master"])

    def test_sin_todas_tus_cuentas_no_se_limpia(self):
        """Los duelos de la cuenta que falta parecerían de otro y se borrarían."""
        self.r.cuentas_completas = lambda: False
        with mock.patch.object(self.base, "podar", return_value=(0, 0)) as podar:
            self.assertFalse(self.r.limpiar())
            podar.assert_not_called()
            self.r.cuentas_completas = lambda: True
            self.assertTrue(self.r.limpiar())

    def test_sin_pool_espera(self):
        self.pool = []
        with mock.patch.object(self.r.parar, "wait", side_effect=lambda s: self.r.parar.set()):
            self.r._vuelta(self.cliente, propia=False)
        self.assertEqual(self.riot.pedidas, [])

    def test_una_partida_corta_no_sirve(self):
        self.riot.partidas[ID]["info"]["gameDuration"] = 14 * 60
        self.r._vuelta(self.cliente, propia=False)
        self.assertTrue(self.base.vista(ID))
        self.assertEqual(self.base.duelo(131, "JUNGLE", 11), [])
        self.assertNotIn(f"{ID}/linea", self.riot.pedidas)  # ni se pide la línea de tiempo, que es lo caro

    def test_tus_partidas_primero_y_solo_tu_duelo(self):
        self.mias = [
            {"id": ID, "remake": False, "jug": [{"puuid": "puuid-yo", "campeon": 131, "pos": "JUNGLE"}]},
            {"id": "REMAKE", "remake": True, "jug": [{"puuid": "puuid-yo", "campeon": 131, "pos": "JUNGLE"}]},
            {"id": "OTRO_CAMPEON", "remake": False, "jug": [{"puuid": "puuid-yo", "campeon": 11, "pos": "JUNGLE"}]},
        ]
        self.riot.partidas[ID]["info"]["participants"][6]["puuid"] = "puuid-yo"  # Diana eres tú
        self.r._mias(self.cliente)
        self.assertEqual(len(self.base.de({"puuid-yo"}, 131, "JUNGLE")), 1)
        self.assertEqual(self.base.duelo(131, "JUNGLE", 11), [])  # es de tu nivel: no cuenta entre las de Master+
        self.assertEqual(self.riot.pedidas, [ID, f"{ID}/linea"])

    def test_tus_referencias_cada_seis_horas(self):
        self.refs = [{"puuid": YI, "region": "europe", "campeon": 11}, {"puuid": "de-corea", "region": "asia", "campeon": None}]
        self.pool = []  # lo de las referencias se guarda aunque no sea de tu pool
        self.r._referencias(self.cliente, propia=False)
        self.assertEqual([r["_p"] for r in self.base.campeon(11, "JUNGLE", {YI})], [YI])
        self.assertEqual(self.base.kv_get(f"ref_al_dia:{YI}"), 1)
        self.assertIsNone(self.base.kv_get("ref_al_dia:de-corea"))  # de otra región: la mira su recolector
        self.riot.pedidas.clear()
        self.r._referencias(self.cliente, propia=False)
        self.assertEqual(self.riot.pedidas, [])  # al día

    def test_las_de_tu_referencia_solo_son_de_master_si_hay_alguien_de_las_listas(self):
        """Tu referencia puede ser de cualquier rango: sus números se guardan, pero ni los duelos ni los primeros minutos
        de su partida cuentan como de Master+ si en ella no hay nadie de las listas."""
        self.refs = [{"puuid": YI, "region": "europe", "campeon": 11}]
        for liga, cuentan in (["puuid-master"], 0), ([DIANA], 1):
            with self.subTest(liga=liga):
                self.base._db.executescript("DELETE FROM vista; DELETE FROM rutas; DELETE FROM reg; DELETE FROM kv;")
                self.riot.ligas = {"challengerleagues": [], "grandmasterleagues": [], "masterleagues": liga}
                self.r._semillas(self.cliente, propia=False)
                self.r._referencias(self.cliente, propia=False)
                self.assertEqual(len(self.base.campeon(11, "JUNGLE", {YI})), 1)
                self.assertEqual((len(self.base.duelo(131, "JUNGLE", 11)), len(list(self.base.rutas()))), (cuentan, cuentan))

    def test_solo_se_sigue_a_quien_esta_en_las_listas(self):
        """Siguiendo a cualquiera que saliera en una partida, y a quien saliera en las suyas, se acababa lejos de Master+."""
        self.riot.partidas["LEJOS"] = copy.deepcopy(PARTIDA)
        self.riot.lineas["LEJOS"] = LINEA
        self.riot.historial[DIANA] = [ID, "LEJOS"]  # Diana no está en ninguna lista
        self.r._vuelta(self.cliente, propia=False)
        self.assertNotIn("LEJOS", self.riot.pedidas)
        self.riot.ligas["masterleagues"].append(DIANA)
        self.base._db.execute("DELETE FROM kv")
        self.r._vuelta(self.cliente, propia=False)
        self.assertIn("LEJOS", self.riot.pedidas)

    def test_sin_partidas_nuevas_espera(self):
        with mock.patch.object(self.r.parar, "wait") as esperar:
            self.r._vuelta(self.cliente, propia=False)
            esperar.assert_not_called()
            self.r._vuelta(self.cliente, propia=False)
        esperar.assert_called_once_with(rec.SIN_LIGAS_S)

    def test_la_vuelta_acaba_cuando_caducan_las_listas(self):
        self.r._semillas(self.cliente, propia=False)  # ya guardadas: la vuelta solo mira la hora para lo suyo
        horas = iter([rec.time.time()] * 4)
        tarde = rec.time.time() + rec.CADA_LIGAS_S + 1
        with mock.patch.object(rec, "time", mock.Mock(time=lambda: next(horas, tarde))):
            self.r._vuelta(self.cliente, propia=False)
        self.assertLess(len(self.riot.pedidas), 3)
        self.assertFalse(self.base.vista(ID) and self.base.vista("OTRA"))

    def test_lo_guardado_sin_saber_el_rango_se_comprueba_sin_pedirlo(self):
        """Una partida guardada antes de mirar las listas no cuenta hasta que sale en el historial de alguien de ellas."""
        for id_, quien in (("LISTA_1", YI), ("HISTORIAL_1", "x"), ("NADIE_1", "y")):
            registro = {"pos": "JUNGLE", "a": 131, "b": 11, "puuid": quien}
            self.base.guardar(id_, [registro], ruta={"n": 1}, lista=False)
        self.assertEqual((self.base.duelo(131, "JUNGLE", 11), list(self.base.rutas())), ([], []))
        self.riot.historial = {"puuid-master": ["v1", "v2", "v3", "v4", "HISTORIAL_1"]}  # pasadas las PARTIDAS_SEMILLA
        with registro_de("deepprep.recolector"):
            self.r._vuelta(self.cliente, propia=False)
        self.assertEqual({r["_p"] for r in self.base.duelo(131, "JUNGLE", 11)}, {YI, "x"})
        self.assertEqual(sorted(r["plataforma"] for r in self.base.rutas()), ["HISTORIAL", "LISTA"])
        self.assertNotIn("HISTORIAL_1", self.riot.pedidas)

    def test_de_tu_referencia_solo_con_su_campeon(self):
        self.refs = [{"puuid": YI, "region": "europe", "campeon": 64}]
        self.r._referencias(self.cliente, propia=False)
        self.assertTrue(self.base.vista(ID))
        self.assertEqual(self.base.duelo(11, "JUNGLE", 131), [])

    def test_los_fallos_no_paran_la_recogida(self):
        """Clave rechazada, Riot caído o un fallo raro: se apunta, se espera y se sigue (aquí, se para al esperar)."""
        errores = []
        for error, espera in ((ClaveInvalida("caducada"), 300), (ErrorRiot("503"), 30), (KeyError("info"), 60)):
            r = rec.Recolector(self.base, str, set(), pool=lambda: self.pool)
            with (
                mock.patch.object(r, "_vuelta", side_effect=error),
                mock.patch.object(r.parar, "wait", side_effect=lambda s, r=r: r.parar.set()) as esperar,
                registro_de("deepprep.recolector"),
            ):
                r._bucle(self.cliente, propia=False)
            esperar.assert_called_once_with(espera)
            errores.append(r.estado["error"])
        self.assertEqual(errores, ["caducada", "", ""])  # la clave rechazada se enseña en Ajustes

    def test_tu_region_espera_a_que_el_panel_no_necesite_la_cuota(self):
        libre = iter([False])
        r = rec.Recolector(self.base, str, set(), pool=lambda: self.pool, cuota_libre=lambda: next(libre, True))
        with (
            mock.patch.object(r, "_vuelta", side_effect=lambda *a: r.parar.set()) as vuelta,
            mock.patch.object(r.parar, "wait") as esperar,
        ):
            r._bucle(self.cliente, propia=True)
        esperar.assert_called_once_with(30)
        vuelta.assert_called_once()

    def test_solo_un_recolector_a_la_vez(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rec, "RUTA_CERROJO", Path(d) / "recolector.lock"):
            uno = rec.Recolector(self.base, str, set(), pool=list)
            otro = rec.Recolector(self.base, str, set(), pool=list)
            try:
                self.assertTrue(uno.arrancar())
                with registro_de("deepprep.recolector") as log:
                    self.assertFalse(otro.arrancar())
                self.assertIn("Ya hay otro recolector", log.getvalue())
            finally:
                uno.parar.set()
                if uno._cerrojo:
                    uno._cerrojo.close()

    def test_la_limpieza_se_reintenta_si_falla(self):
        r = rec.Recolector(self.base, str, set(), pool=lambda: self.pool)
        esperas: list[float] = []

        def esperar(s):
            esperas.append(s)
            if len(esperas) == 2:
                r.parar.set()

        with (
            mock.patch.object(r, "limpiar", side_effect=[OSError("disco lleno"), False]),
            mock.patch.object(r.parar, "wait", side_effect=esperar),
            registro_de("deepprep.recolector"),
        ):
            r._limpieza()
        self.assertEqual(esperas, [rec.CADA_LIMPIEZA_S, rec.REINTENTO_LIMPIEZA_S])

    def test_de_fuera(self):
        self.assertEqual([p for p, _ in rec.de_fuera("europe")], ["kr", "na1", "vn2"])
        self.assertEqual(len(rec.de_fuera("ninguna")), 4)


if __name__ == "__main__":
    unittest.main()
