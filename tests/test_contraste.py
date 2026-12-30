"""La tabla de top o bot frente a lo que pasó en la partida."""

import unittest
from typing import Any

from deepprep.contraste import contrastar
from tests.test_lados import JUNGLA_ABAJO, JUNGLA_ARRIBA, JUNGLAS, LINEA_BOT, LINEA_TOP, ruta

NOMBRES = [f"C{i}" for i in range(1, 11)]
DE_ARRIBA = [JUNGLA_ARRIBA, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO]
QUIETO = [JUNGLA_ABAJO] * 6


def tabla(equipo: int = 100) -> dict[str, Any]:
    mios, suyos = (NOMBRES[:5], NOMBRES[5:]) if equipo == 100 else (NOMBRES[5:], NOMBRES[:5])
    celda = {"pct": 60, "tono": "bien"}
    return {
        "poco": False,
        "yo": mios[1],
        "rival": suyos[1],
        "top": {"mios": [mios[0]], "suyos": [suyos[0]]},
        "bot": {"mios": mios[3:], "suyos": suyos[3:]},
        "filas": [
            {"id": id_, "que": id_, "nota": "", "top": celda, "bot": celda}
            for id_ in ("linea", "choque", "inicio_top", "inicio_bot")
        ],
        "ritmo": {"que": "", **celda},
    }


def pasos(c: Any, fila: int) -> list[str]:
    return [c["filas"][fila][lado]["paso"]["txt"] for lado in ("top", "bot")]


class Contraste(unittest.TestCase):
    def test_desde_cada_equipo(self) -> None:
        r = ruta(
            oro=(300, 0, 0, -500, 100),
            pos=[DE_ARRIBA, QUIETO],
            niveles=[[0, 0, 180, 0, 0], [0, 0, 187, 0, 0]],
            kills=[[250, *LINEA_BOT, 8, JUNGLAS | 1 << 8]],
        )
        azul, rojo = contrastar(tabla(), r, 100, NOMBRES), contrastar(tabla(200), r, 200, NOMBRES)
        assert azul and rojo
        self.assertEqual((pasos(azul, 0), pasos(rojo, 0)), (["+300 de oro", "−400 de oro"], ["−300 de oro", "+400 de oro"]))
        self.assertEqual((azul["filas"][1]["que"], pasos(azul, 1)), ("C7 al 3:00: empezó abajo", ["no estaba", "estaba ahí"]))
        self.assertEqual((azul["al_tres"], len(azul["filas"])), ("bot", 2))  # solo la fila de por donde empezó
        self.assertIn("7 s antes", azul["ritmo"])
        self.assertIn("7 s después", rojo["ritmo"])
        self.assertEqual(
            azul["tu"], "Empezaste arriba y al 3:00 estabas abajo. Tu primera kill o asistencia en una línea fue en bot, al 4:10."
        )
        self.assertTrue(rojo["tu"].startswith("Empezaste abajo y al 3:00 seguías ahí."))

    def test_morir_en_una_linea_no_es_un_gank(self) -> None:
        niveles = [[90, 120, 240, 300, 360], [90, 120, 180, 240, 300]]
        c = contrastar(tabla(), ruta(kills=[[170, *LINEA_TOP, 1, JUNGLAS]], niveles=niveles), 100, NOMBRES)
        assert c
        self.assertIn("Sin kills ni asistencias", c["tu"])
        self.assertIn("60 s después", c["ritmo"])  # haber peleado antes no lo calla: la tabla también cuenta esas partidas

    def test_si_alguno_no_llego_a_nivel_4_no_se_dice_quien_antes(self) -> None:
        c = contrastar(tabla(), ruta(niveles=[[90, 120, None, None, None], [90, 120, 180, 240, 300]]), 100, NOMBRES)
        assert c
        self.assertEqual(c["ritmo"], "")

    def test_la_tabla_de_antes_traia_el_choque_y_no_sale(self) -> None:
        c = contrastar(tabla(), ruta(kills=[[440, *LINEA_BOT, 8, JUNGLAS | 1 << 8]]), 100, NOMBRES)
        assert c
        self.assertNotIn("choque", [f["que"] for f in c["filas"]])

    def test_sin_nada_que_comparar(self) -> None:
        pocas = {"poco": True, "partidas": 3, "minimo": 2000}
        self.assertIsNone(contrastar(None, ruta(), 100, NOMBRES))
        self.assertIsNone(contrastar(pocas, ruta(), 100, NOMBRES))
        self.assertIsNone(contrastar(tabla(), None, 100, []))

    def test_si_las_posiciones_no_eran_esas_no_sale(self) -> None:
        otra = [NOMBRES[4], *NOMBRES[1:4], NOMBRES[0], *NOMBRES[5:]]  # top y support, al revés de lo supuesto
        self.assertIsNone(contrastar(tabla(), ruta(), 100, otra))

    def test_si_el_jungla_era_el_que_se_creia_mid_tampoco(self) -> None:
        for i in (1, 6):  # el tuyo y el suyo
            otra = list(NOMBRES)
            otra[i], otra[i + 1] = otra[i + 1], otra[i]
            self.assertIsNone(contrastar(tabla(), ruta(), 100, otra))
        sin_yo = {k: v for k, v in tabla().items() if k != "yo"}  # las tablas de antes no lo traían
        self.assertIsNotNone(contrastar(sin_yo, ruta(), 100, NOMBRES))


if __name__ == "__main__":
    unittest.main()
