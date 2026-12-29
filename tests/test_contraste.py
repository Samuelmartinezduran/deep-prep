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
        self.assertEqual(pasos(azul, 1), ["no chocasteis", "matasteis primero"])
        self.assertEqual(pasos(rojo, 1), ["no chocasteis", "mataron primero"])
        self.assertEqual((azul["filas"][2]["que"], pasos(azul, 2)), ("C7 al 3:00: empezó abajo", ["no estaba", "estaba ahí"]))
        self.assertEqual((azul["al_tres"], len(azul["filas"])), ("bot", 3))  # solo la fila de por donde empezó
        self.assertIn("7 s antes", azul["ritmo"])
        self.assertIn("7 s después", rojo["ritmo"])
        self.assertEqual(
            azul["tu"], "Empezaste arriba y al 3:00 estabas abajo. Tu primera kill o asistencia en una línea fue en bot, al 4:10."
        )
        self.assertTrue(rojo["tu"].startswith("Empezaste abajo y al 3:00 seguías ahí."))

    def test_morir_en_una_linea_no_es_un_gank(self) -> None:
        c = contrastar(tabla(), ruta(kills=[[200, *LINEA_TOP, 1, JUNGLAS]]), 100, NOMBRES)
        assert c
        self.assertIn("Sin kills ni asistencias", c["tu"])
        self.assertEqual(c["ritmo"], "")  # pelearon antes de llegar a nivel 4

    def test_sin_nada_que_comparar(self) -> None:
        pocas = {"poco": True, "partidas": 3, "minimo": 2000}
        self.assertIsNone(contrastar(None, ruta(), 100, NOMBRES))
        self.assertIsNone(contrastar(pocas, ruta(), 100, NOMBRES))
        self.assertIsNone(contrastar(tabla(), None, 100, []))

    def test_si_las_posiciones_no_eran_esas_no_sale(self) -> None:
        otra = [NOMBRES[4], *NOMBRES[1:4], NOMBRES[0], *NOMBRES[5:]]  # top y support, al revés de lo supuesto
        self.assertIsNone(contrastar(tabla(), ruta(), 100, otra))


if __name__ == "__main__":
    unittest.main()
