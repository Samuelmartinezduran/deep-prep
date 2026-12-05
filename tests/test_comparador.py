"""Con quién se comparan tus números (comparador.Comparador): tus referencias, tu perfil, Challenger, los que ganan..."""

import time
import unittest
from typing import Any
from unittest import mock

from deepprep.base_duelos import BaseDuelos
from deepprep.comparador import Comparador
from deepprep.riot import ErrorRiot
from tests.test_app import DatosFalsos
from tests.test_duelos import registro

DIANA, YI, LEE = 131, 11, 64


class Riot:
    def __init__(self) -> None:
        self.cuentas = {("Otp", "KR1"): {"puuid": "p-otp", "gameName": "Otp", "tagLine": "KR1"}}
        self.regiones = {"p-otp": "KR"}
        self.fallo: Exception | None = None

    def cuenta_por_riot_id(self, nombre, tag):
        if self.fallo:
            raise self.fallo
        return self.cuentas.get((nombre, tag))

    def region_de_juego(self, puuid):
        r = self.regiones.get(puuid)
        return {"puuid": puuid, "region": r} if r else None


class Partidas:
    def __init__(self) -> None:
        self.mi_pool = [(DIANA, "JUNGLE"), (YI, "JUNGLE"), (LEE, "TOP")]

    def pool(self):
        return self.mi_pool

    def mis_partidas(self, cola=None):
        return []


class Referencias(unittest.TestCase):
    def setUp(self):
        self.base = BaseDuelos(":memory:")
        self.addCleanup(self.base.cerrar)
        self.cfg: dict[str, Any] = {"comparar_con": "ganan", "referencias": {}, "perfil_base": ""}
        self.riot = Riot()
        self.cuentas = {"yo": "Yo#EUW"}
        datos: Any = DatosFalsos()
        cliente: Any = self.riot
        partidas: Any = Partidas()
        self.c = Comparador(self.cfg, self.base, cliente, datos, self.cuentas, partidas)

    def guardar(self, puuid, n, b=64, a=DIANA, pos="JUNGLE", gana=True, desde=0):
        for i in range(n):
            self.base.guardar(f"{puuid}_{a}_{b}_{desde + i}", [dict(registro(gana), a=a, b=b, pos=pos, puuid=puuid)])

    def test_buscar_una_referencia(self):
        self.assertEqual(self.c.resolver_referencia("Otp#KR1"), "")
        self.assertEqual(self.base.kv_get("ref:otp#kr1"), {"puuid": "p-otp", "plataforma": "kr", "rid": "Otp#KR1"})
        self.riot.fallo = AssertionError("ya está guardada: no se vuelve a preguntar")
        self.assertEqual(self.c.resolver_referencia("OTP#kr1"), "")
        self.riot.fallo = None
        self.assertIn("Nombre#TAG", self.c.resolver_referencia("SinTag"))
        self.assertIn("No encuentro", self.c.resolver_referencia("Nadie#EUW"))
        self.riot.cuentas[("Raro", "PBE")] = {"puuid": "p-raro"}
        self.assertIn("No sé en qué servidor", self.c.resolver_referencia("Raro#PBE"))
        self.riot.fallo = ErrorRiot("503")
        self.assertIn("No pude buscar Otro#EUW: 503", self.c.resolver_referencia("Otro#EUW"))

    def test_lo_que_mira_el_recolector_y_lo_que_ven_los_ajustes(self):
        self.c.resolver_referencia("Otp#KR1")
        self.cfg.update(
            referencias={str(DIANA): "Otp#KR1", str(YI): "SinBuscar#EUW"}, comparar_con="perfil", perfil_base="Otp#KR1"
        )
        self.assertEqual(
            self.c.para_el_recolector(),
            [{"puuid": "p-otp", "region": "asia", "campeon": DIANA}, {"puuid": "p-otp", "region": "asia", "campeon": None}],
        )
        self.guardar("p-otp", 2)
        self.guardar("p-otp", 1, a=YI, desde=10)
        self.assertEqual(self.c.partidas_de_referencias(), ({str(DIANA): 2, str(YI): None}, 3))

    def test_tu_referencia_de_ese_campeon(self):
        """Con 5 o más contra ese rival, contra ese rival; si no, todas las suyas con ese campeón."""
        self.c.resolver_referencia("Otp#KR1")
        self.cfg["referencias"] = {str(DIANA): "Otp#KR1"}
        self.guardar("p-otp", 3, b=YI)
        self.guardar("p-otp", 2, b=LEE, desde=10)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (5, "Otp"))
        self.guardar("p-otp", 3, b=LEE, desde=20)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (5, "Otp contra Campeón 64"))

    def test_tu_perfil_con_tu_campeon_en_tu_posicion_o_los_que_ganan(self):
        self.c.resolver_referencia("Otp#KR1")
        self.cfg.update(comparar_con="perfil", perfil_base="Otp#KR1")
        self.guardar("master", 4, gana=True)
        self.guardar("master2", 4, gana=False, desde=10)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (4, "Ganan este duelo"))  # aún sin partidas suyas
        self.guardar("p-otp", 3, a=YI, desde=20)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (3, "Otp de jungla"))  # en tu posición, con lo que juegue
        self.guardar("p-otp", 3, b=YI, desde=30)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (3, "Otp con Campeón 131"))
        self.guardar("p-otp", 5, desde=40)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (5, "Otp contra Campeón 64"))

    def test_challenger_gran_maestro_y_tus_victorias(self):
        self.base.kv_set("ligas:euw1", {"chall": "CHALLENGER", "gm": "GRANDMASTER", "master": "MASTER", "yo": "CHALLENGER"})
        for p in ("chall", "gm", "master", "yo"):
            self.guardar(p, 1, desde=hash(p) % 1000)
        self.cfg["comparar_con"] = "challenger"
        self.assertEqual({r["_p"] for r in self.c.referencia(DIANA, "JUNGLE", LEE)[0]}, {"chall"})  # tú no cuentas
        self.cfg["comparar_con"] = "gm"
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual(({r["_p"] for r in regs}, nombre), ({"chall", "gm"}, "Gran Maestro o más"))
        self.cfg["comparar_con"] = "mis_victorias"
        self.guardar("yo", 2, gana=False, desde=500)
        regs, nombre = self.c.referencia(DIANA, "JUNGLE", LEE)
        self.assertEqual((len(regs), nombre), (1, "Tus victorias"))

    def test_el_duelo_vale_un_rato(self):
        self.assertIsNone(self.c.duelo(DIANA, "JUNGLE", None))
        self.assertIsNone(self.c.duelo(DIANA, "", LEE))
        self.guardar("master", 12)
        d = self.c.duelo(DIANA, "JUNGLE", LEE)
        assert d is not None
        self.assertEqual((d["a"], d["b"], d["pos"], d["en_pool"]), ("Campeón 131", "Campeón 64", "jungla", True))
        self.guardar("master", 12, desde=100)
        self.assertIs(self.c.duelo(DIANA, "JUNGLE", LEE), d)  # el mismo, sin volver a calcularlo
        with mock.patch("deepprep.comparador.time.time", return_value=time.time() + 121):
            self.assertIsNot(self.c.duelo(DIANA, "JUNGLE", LEE), d)
        self.c.olvidar()
        self.assertIsNot(self.c.duelo(DIANA, "JUNGLE", LEE), d)

    def test_tu_pool_contra_su_campeon(self):
        self.assertIsNone(self.c.pool_contra("JUNGLE", None))
        self.assertIsNone(self.c.pool_contra("MIDDLE", LEE))  # sin campeones tuyos de mid
        self.guardar("master", 3, a=YI)
        p = self.c.pool_contra("JUNGLE", LEE)
        assert p is not None
        self.assertEqual(
            [(f["campeon"], f["n"], f["nombre"]) for f in p["filas"]], [(DIANA, 0, "Campeón 131"), (YI, 3, "Campeón 11")]
        )
        self.assertEqual((p["rival"], p["pos"]), ("Campeón 64", "jungla"))


if __name__ == "__main__":
    unittest.main()
