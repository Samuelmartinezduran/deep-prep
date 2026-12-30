"""Tu progreso: qué se repite en tus partidas, qué no, y el objetivo."""

import unittest
from typing import Any

from deepprep import progreso as pr
from deepprep.nativa import vistas

YO = {"mi-puuid"}


def partida(i: int, gana: bool, pos: str = "JUNGLE", mio: dict[str, Any] | None = None, **campos: Any) -> dict[str, Any]:
    base = {"k": 5, "a": 5, "d": 5, "control": 1, "cs": 200, "vision": 25, "dano": 20000, "pos": pos, "campeon": 131, "ch": {}}
    yo = {**base, "puuid": "mi-puuid", "equipo": 100, "gana": gana, **(mio or {})}
    otro = {**base, "puuid": "otro", "equipo": 200, "gana": not gana}
    return {"id": f"P{i}", "creacion": i, "duracion": 1800, "cola": 420, "remake": False, "jug": [yo, otro], **campos}


def calcular(partidas: list[dict[str, Any]], **k: Any) -> Any:
    return pr.calcular(partidas, YO, k.pop("revisiones", []), k.pop("objetivo", None))


def fila(p: Any, id_: str, pos: int = 0) -> Any:
    return next(f for f in p["posiciones"][pos]["filas"] if f["id"] == id_)


class Sostenido(unittest.TestCase):
    ALTERNAS = [i % 2 == 0 for i in range(40)]

    def test_lo_que_pasa_siempre_se_sostiene(self) -> None:
        self.assertEqual(pr.sostenido([-1.0, -2.0] * 20, [i % 4 < 2 for i in range(40)]), -1)
        self.assertEqual(pr.sostenido([1.0] * 40, self.ALTERNAS), 1)

    def test_con_pocas_partidas_no(self) -> None:
        self.assertEqual(pr.sostenido([-1.0, -2.0] * 9, self.ALTERNAS[:18]), 0)

    def test_lo_que_va_y_viene_no(self) -> None:
        self.assertEqual(pr.sostenido([3.0, -3.0, 2.0, -2.2] * 10, self.ALTERNAS), 0)
        self.assertEqual(pr.sostenido([0.0] * 40, self.ALTERNAS), 0)

    def test_lo_que_solo_pasa_perdiendo_no(self) -> None:
        """La media sale clara, pero es consecuencia de perder: ganando va al revés."""
        self.assertEqual(pr.sostenido([1.0 if g else -9.0 for g in self.ALTERNAS], self.ALTERNAS), 0)

    def test_lo_que_solo_pasaba_antes_no(self) -> None:
        self.assertEqual(pr.sostenido([-9.0] * 20 + [1.0] * 20, self.ALTERNAS), 0)

    def test_sin_bastantes_derrotas_no_se_sabe(self) -> None:
        self.assertEqual(pr.sostenido([-1.0, -2.0] * 20, [True] * 38 + [False] * 2), 0)

    def test_cambio_de_las_ultimas(self) -> None:
        self.assertEqual(pr.cambio([-2.0, -1.0] * 15 + [1.0, 2.0] * 10), 1)
        self.assertEqual(pr.cambio([2.0, 1.0] * 15 + [-1.0, -2.0] * 10), -1)
        self.assertEqual(pr.cambio([2.0, 1.0] * 25), 0)
        self.assertEqual(pr.cambio([-2.0] * 15 + [2.0] * 20), 0)  # pocas de antes con las que comparar


class Calculo(unittest.TestCase):
    def test_tu_frente_a_tu_rival(self) -> None:
        p = calcular([partida(i, i % 2 == 0, mio={"control": 0, "cs": 260, "d": 3}) for i in range(40)])
        control, cs, muertes = fila(p, "control"), fila(p, "cs"), fila(p, "muertes")
        self.assertEqual((control["estado"], control["tu"], control["rival"]), ("contra", 0, 1))
        self.assertEqual(cs["estado"], "favor")
        self.assertEqual(muertes["estado"], "favor")  # morir menos es a tu favor
        self.assertTrue(all(b > 0 for b in muertes["bloques"]))
        self.assertEqual(fila(p, "vision")["estado"], "")
        self.assertNotIn("cs10", [f["id"] for f in p["posiciones"][0]["filas"]])  # Riot no lo dio

    def test_las_posiciones_no_se_mezclan(self) -> None:
        """Cambiar de posición no es empeorar: cada una va por su cuenta, y la de pocas partidas no sale."""
        jungla = [partida(i, i % 2 == 0, mio={"d": 3}) for i in range(30)]
        adc = [partida(100 + i, i % 2 == 0, "BOTTOM", {"d": 9}) for i in range(24)]
        p = calcular([*adc, *jungla, *[partida(200 + i, True, "TOP") for i in range(5)]])
        self.assertEqual([(x["pos"], x["n"]) for x in p["posiciones"]], [("JUNGLE", 30), ("BOTTOM", 24)])
        self.assertEqual((fila(p, "muertes")["estado"], fila(p, "muertes", 1)["estado"]), ("favor", "contra"))
        self.assertEqual(fila(p, "muertes")["cambio"], "")

    def test_lo_que_no_cuenta(self) -> None:
        sin_rival = partida(1, True)
        sin_rival["jug"][1]["pos"] = ""
        fuera = [partida(0, True, remake=True), partida(2, True, cola=450), sin_rival]
        self.assertEqual(calcular(fuera), {"posiciones": [], "minimo": pr.MINIMO, "mas": 0, "objetivo": None})

    def test_los_bloques_cubren_todas(self) -> None:
        self.assertEqual(len(pr._bloques([1.0] * 200)), pr.MAX_BLOQUES)
        self.assertEqual(pr._bloques([1.0] * 10 + [3.0] * 10), [1.0, 3.0])


class AntesDeUnObjetivo(unittest.TestCase):
    @staticmethod
    def revision(muertes: list[int], i: int = 0, objetivo: str = "20:00") -> dict[str, Any]:
        objetivos = [{"t": objetivo, "tuyo": False}, {"t": "10:00", "tuyo": True}]
        m = [{"ms": s * 1000, "perdido": "Dragón" if 0 < 1200 - s <= 90 else ""} for s in muertes]
        return {"id": f"P{i}", "pos": "JUNGLE", "duracion": "30:00", "objetivos": objetivos, "muertes": m}

    def test_repartidas_es_lo_que_toca_por_azar(self) -> None:
        r = pr.antes_de_objetivo([self.revision(list(range(1050, 1350, 10)))])
        self.assertEqual((r or {})["vistas"], 9)
        self.assertFalse((r or {})["sostiene"])

    def test_siempre_justo_antes_si_es_un_patron(self) -> None:
        r = pr.antes_de_objetivo([self.revision([1140, 1170]) for _ in range(12)])
        self.assertEqual(((r or {})["n"], (r or {})["vistas"]), (24, 24))
        self.assertLess((r or {})["azar"], 10)
        self.assertTrue((r or {})["sostiene"])

    def test_pocas_muertes_o_sin_objetivos(self) -> None:
        self.assertIsNone(pr.antes_de_objetivo([self.revision([1140])]))
        self.assertIsNone(pr.antes_de_objetivo([dict(self.revision([1140] * 30), objetivos=[])]))

    def test_dos_objetivos_seguidos_no_cuentan_doble(self) -> None:
        self.assertAlmostEqual(pr._cubierto(0, 300, [100, 130]), 120 / 300)

    def test_va_con_su_posicion(self) -> None:
        p = calcular([partida(i, i % 2 == 0) for i in range(30)], revisiones=[self.revision([1140, 1170] * 10), None])
        self.assertEqual(p["posiciones"][0]["objetivos"]["n"], 20)


class Objetivo(unittest.TestCase):
    def setUp(self) -> None:
        self.antes = [partida(i, i % 2 == 0, mio={"control": 1 if i % 10 == 0 else 0}) for i in range(40)]

    def test_llegar_a_lo_de_tus_rivales(self) -> None:
        o = pr.nuevo_objetivo(calcular(self.antes), "JUNGLE", "control", 1000)
        self.assertEqual(o, {"pos": "JUNGLE", "id": "control", "meta": 1, "desde": 1000})
        for pos, id_ in (("JUNGLE", "vision"), ("TOP", "control"), ("JUNGLE", "no-existe")):
            self.assertIsNone(pr.nuevo_objetivo(calcular(self.antes), pos, id_, 1000))

    def test_cuenta_desde_que_te_lo_pones(self) -> None:
        o = {"pos": "JUNGLE", "id": "control", "meta": 1, "desde": 1000}
        r = calcular(self.antes, objetivo=o)["objetivo"]
        self.assertEqual((r["antes_v"], r["antes_n"], r["n"], r["conseguido"]), (4, 40, 0, False))
        nuevas = [partida(1000 + i, False, mio={"control": 2 if i != 3 else 0}) for i in range(10)]
        r = calcular(self.antes + nuevas[:9], objetivo=o)["objetivo"]
        self.assertEqual((r["v"], r["n"], r["conseguido"]), (8, 9, False))
        self.assertTrue(calcular(self.antes + nuevas, objetivo=o)["objetivo"]["conseguido"])

    def test_en_las_muertes_cumplir_es_quedarse_por_debajo(self) -> None:
        o = {"pos": "JUNGLE", "id": "muertes", "meta": 5, "desde": 0}
        r = calcular([partida(1, True), partida(2, True, mio={"d": 6})], objetivo=o)["objetivo"]
        self.assertEqual(r["partidas"], [True, False])

    def test_al_redondear_nunca_sale_uno_que_ya_cumples_de_media(self) -> None:
        for id_, tu, rival, meta in (
            ("control", 1.2, 1.45, 2),  # y no 1
            ("control", 0.6, 1.4, 1),
            ("muertes", 5.9, 5.55, 5),  # y no 6
            ("muertes", 7.2, 5.4, 5),
            ("dragon", 8.1, 7.6, 8),
            ("cs", 6.52, 6.54, 6.6),
            ("cs", 5.9, 6.54, 6.5),
        ):
            fila_ = {"id": id_, "estado": "contra", "tu": tu, "rival": rival, "decimales": 1}
            o = pr.nuevo_objetivo({"posiciones": [{"pos": "JUNGLE", "filas": [fila_]}]}, "JUNGLE", id_, 0)
            self.assertEqual((o or {})["meta"], meta, (id_, tu, rival))

    def test_el_primer_dragon(self) -> None:
        def con(i: int, ch: dict[str, float]) -> dict[str, Any]:
            return partida(i, True, mio={"ch": ch})

        o = {"pos": "JUNGLE", "id": "dragon", "meta": 10, "desde": 0}
        ps = [con(1, {"earliestDragonTakedown": 630.5}), con(2, {"earliestDragonTakedown": 660.0})]
        ps += [con(3, {"scuttleCrabKills": 2}), con(4, {})]
        r = calcular(ps, objetivo=o)["objetivo"]
        # El 10:30 es el minuto 10; el 11:00 ya no; sin ningún dragón no se cumple; si Riot no dio los datos, no cuenta.
        self.assertEqual(r["partidas"], [True, False, False])

    def test_una_medida_que_ya_no_existe(self) -> None:
        self.assertIsNone(calcular(self.antes, objetivo={"pos": "JUNGLE", "id": "vieja", "meta": 1, "desde": 0})["objetivo"])


class Vista(unittest.TestCase):
    def test_con_datos(self) -> None:
        ps = [partida(i, i % 2 == 0, mio={"control": 0, "cs": 260}) for i in range(40)]
        muertes = [AntesDeUnObjetivo.revision(list(range(1050, 1350, 10)))]
        o = {"pos": "JUNGLE", "id": "control", "meta": 1, "desde": 38}
        v = vistas.progreso(calcular(ps, revisiones=muertes, objetivo=o))
        assert v is not None
        x = v["posiciones"][0]
        self.assertEqual([g["id"] for g in x["grupos"]], ["contra", "favor"])
        f = x["grupos"][0]["filas"][0]
        self.assertEqual((f["nombre"], f["tu"], f["rival"], f["tono"]), ("Centinelas de control comprados", "0,0", "1,0", "mal"))
        self.assertTrue(all(-1 <= b <= 1 for b in f["bloques"]))
        self.assertIn("visión por minuto", x["nada"])
        self.assertIn("no es un patrón", x["objetivos"])
        self.assertEqual(v["objetivo"]["titulo"], "Centinelas de control comprados: 1 o más")
        self.assertEqual(v["objetivo"]["texto"], "Lo cumples en 0 de 2 (0%). Antes de ponértelo, 0 de 38 (0%).")

    def test_sin_partidas_dice_cuantas_faltan(self) -> None:
        v = vistas.progreso(calcular([partida(i, True) for i in range(3)]))
        assert v is not None
        self.assertEqual((v["posiciones"], v["objetivo"]), ([], None))
        self.assertIn("Llevas 3", v["falta"])
        self.assertIsNone(vistas.progreso(None))


if __name__ == "__main__":
    unittest.main()
