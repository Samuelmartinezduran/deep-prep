"""La pestaña Campeones: tu pool, sus rivales y cuándo se cuentan sus duelos."""

import time
import unittest
from typing import Any
from unittest import mock

from deepprep import campeones as cp
from deepprep.nativa import vistas
from tests.test_app import montar
from tests.test_progreso import partida


def registro(gana: bool, oro: int | None = 100) -> dict[str, Any]:
    return {"g": int(gana), "dif": {} if oro is None else {"10": [oro, 0, 0]}}


class Cuentas(unittest.TestCase):
    def test_contar(self) -> None:
        self.assertEqual(cp.contar([registro(True, 300), registro(False, -100), registro(True, None)]), [3, 2, 200, 2])
        self.assertEqual(cp.contar([]), [0, 0, 0, 0])

    def test_solo_es_claro_con_partidas_de_sobra(self) -> None:
        self.assertEqual([cp.claro(7, 7), cp.claro(100, 60), cp.claro(100, 65), cp.claro(100, 35)], [0, 0, 1, -1])
        self.assertEqual((cp.claro(200, 106), cp.claro(20000, 10600)), (0, 1))  # el mismo 53 %

    def test_los_que_mas_te_tocan_primero(self) -> None:
        f = cp.filas({1: [900, 500, 9000, 900], 2: [5, 5, 0, 5], 3: [50, 20, 0, 0], 4: [6, 1, 0, 6]}, {4: [2, 1]}, {3: 7, 4: 2})
        self.assertEqual([x["campeon"] for x in f], [3, 4, 1])  # el 2, con 5 partidas y sin cruzarte con él, no sale
        self.assertEqual((f[1]["wr"], f[1]["orden"], f[1]["yo_v"], f[1]["yo_n"]), (None, None, 1, 2))
        self.assertEqual((f[2]["wr"], f[2]["oro10"], f[0]["oro10"]), (56, 10, None))

    def test_ordenar_no_premia_las_muestras_pequenas(self) -> None:
        pocas, muchas = cp.filas({1: [8, 6, 0, 8], 2: [1000, 550, 0, 1000]}, {}, {2: 1, 1: 0})[::-1]
        self.assertGreater(pocas["wr"], muchas["wr"])
        self.assertLess(pocas["orden"], muchas["orden"])


class EnLaApp(unittest.TestCase):
    def setUp(self) -> None:
        self.app, _, _ = montar()
        self.yo = next(iter(self.app.cuentas))
        for i in range(12):
            m = partida(1_800_000_000_000 + i, i % 3 == 0, mio={"puuid": self.yo})
            m["jug"][1]["campeon"] = 11 if i < 8 else 64
            self.app.cache.guardar_partida(m)
        for i in range(20):
            self.app.duelos.guardar(f"M{i}", [dict(registro(i < 15), pos="JUNGLE", a=131, b=11, puuid=f"p{i}")])
        self.app.duelos.guardar("MIO", [dict(registro(False), pos="JUNGLE", a=131, b=11, puuid=self.yo)])
        pool = mock.patch.object(self.app.partidas, "pool", return_value=[(131, "JUNGLE")])
        pool.start()
        self.addCleanup(pool.stop)

    def test_la_lista_y_la_ficha(self) -> None:
        self.assertEqual(
            [(c["campeon"], c["pos"], c["n"], c["v"]) for c in self.app.campeones()["pool"]], [(131, "JUNGLE", 12, 4)]
        )
        sin_contar = self.app.campeon(131, "JUNGLE")
        self.assertFalse(sin_contar["contado"])
        self.assertEqual([(r["campeon"], r["yo_n"], r["wr"]) for r in sin_contar["rivales"]], [(11, 8, None), (64, 4, None)])
        self.assertTrue(self.app.pool.poner_al_dia())
        f = self.app.campeon(131, "JUNGLE")
        self.assertEqual((f["contado"], f["master_n"], f["master_v"]), (True, 20, 15))  # tu registro no es de Master+
        self.assertEqual((f["rivales"][0]["wr"], f["rivales"][0]["tocan"]), (75, 8))
        self.assertIn("Aún no", vistas.campeon(sin_contar)["aviso"])
        v = vistas.campeon(f)
        self.assertEqual((v["aviso"], v["filas"][0]["wr"], v["filas"][0]["oro"]), ("", "75%", "+100"))
        self.assertEqual(v["filas"][1]["wr"], "")

    def test_se_cuenta_una_vez_al_dia(self) -> None:
        self.assertTrue(self.app.pool.poner_al_dia())
        self.assertFalse(self.app.pool.poner_al_dia())
        with mock.patch.object(cp.time, "time", return_value=time.time() + cp.CADA_S + 1):
            self.assertTrue(self.app.pool.poner_al_dia())

    def test_si_empieza_una_partida_lo_deja(self) -> None:
        self.assertFalse(self.app.pool.poner_al_dia(ocupada=lambda: True))
        self.assertFalse(self.app.campeon(131, "JUNGLE")["contado"])

    def test_en_partida_no_se_ensena_el_duelo(self) -> None:
        ejemplo = mock.patch.object(self.app.comparador, "duelo", return_value={"a": "Diana", "b": "Yi", "n": 1, "poco": True})
        ejemplo.start()
        self.addCleanup(ejemplo.stop)
        self.assertIsNotNone(vistas.duelo_de(self.app.duelo_de(131, "JUNGLE", 11))["duelo"])
        for fase in ("InProgress", "Reconnect"):
            with mock.patch.object(type(self.app), "fase", new_callable=mock.PropertyMock, return_value=fase):
                d = vistas.duelo_de(self.app.duelo_de(131, "JUNGLE", 11))
            self.assertIsNone(d["duelo"])
            self.assertIn("Durante la partida", d["aviso"])

    def test_sin_pool(self) -> None:
        with mock.patch.object(self.app.partidas, "pool", return_value=[]):
            self.assertFalse(self.app.pool.poner_al_dia())
            self.assertTrue(vistas.campeones(self.app.campeones())["vacio"])


class Filtros(unittest.TestCase):
    def test_solo_lo_que_hay_que_elegir(self) -> None:
        def x(campeon: str, pos: str, cola: int = 420) -> dict[str, Any]:
            return {"campeon": campeon, "pos": pos, "cola": cola, "icono": ""}

        f = vistas.filtros([x("Diana", "JUNGLE"), x("Ahri", "MIDDLE"), x("Diana", "JUNGLE")])
        self.assertEqual([o["id"] for o in f["pos"]], ["", "JUNGLE", "MIDDLE"])
        self.assertEqual(f["cola"], [])  # todas de la misma cola
        self.assertEqual([(c["nombre"], c["tip"]) for c in f["campeones"]], [("Diana", "2 partidas"), ("Ahri", "1 partida")])
        self.assertEqual(vistas.filtros([])["campeones"], [])


if __name__ == "__main__":
    unittest.main()
