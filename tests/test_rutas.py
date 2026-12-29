"""Los primeros minutos de una partida: qué se guarda para saber hacia qué lado conviene ir.

La partida es la real anonimizada de tests/datos: Maestro Yi (11) de jungla en el azul contra Diana (131).
"""

import copy
import gzip
import json
import unittest
from pathlib import Path
from typing import Any

from deepprep import rutas

DATOS = Path(__file__).parent / "datos"


def cargar(nombre: str) -> Any:
    with gzip.open(DATOS / nombre, "rt", encoding="utf-8") as f:
        return json.load(f)


PARTIDA, LINEA = cargar("partida.json.gz"), cargar("linea.json.gz")
YI, DIANA = 1, 6  # sus puestos


class Extraccion(unittest.TestCase):
    def setUp(self) -> None:
        r = rutas.extraer(PARTIDA, LINEA)
        assert r is not None
        self.r = r

    def test_campeones_en_su_puesto(self):
        self.assertEqual((self.r["c"][YI], self.r["c"][DIANA], self.r["g"]), (11, 131, 1))
        self.assertEqual(len(self.r["c"]), 10)

    def test_el_orden_no_depende_del_de_riot(self):
        """Riot no promete que los participantes vengan por posición."""
        otra = copy.deepcopy(PARTIDA)
        otra["info"]["participants"].reverse()
        self.assertEqual(rutas.extraer(otra, LINEA), self.r)

    def test_cuando_llega_cada_jungla_a_nivel_4(self):
        """El ritmo de limpieza, en segundos: nivel 4 es el primer clear completo."""
        i = list(rutas.NIVELES).index(4)
        self.assertEqual([n[i] for n in self.r["niveles"]], [174, 177])
        for n in self.r["niveles"]:
            self.assertEqual(n, sorted(n))

    def test_un_nivel_al_que_no_llega(self):
        linea = copy.deepcopy(LINEA)
        for f in linea["info"]["frames"]:
            f["events"] = [e for e in f["events"] if not (e["type"] == "LEVEL_UP" and e["level"] >= 6)]
        r = rutas.extraer(PARTIDA, linea)
        assert r is not None
        self.assertEqual([n[-1] for n in r["niveles"]], [None, None])

    def test_oro_del_azul_menos_el_del_rojo(self):
        """Contra la línea de tiempo, sin pasar por el código que se prueba."""
        pid = {(p["teamId"], p["teamPosition"]): str(p["participantId"]) for p in PARTIDA["info"]["participants"]}
        al_10 = LINEA["info"]["frames"][10]["participantFrames"]
        for i, pos in enumerate(("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")):
            esperado = al_10[pid[100, pos]]["totalGold"] - al_10[pid[200, pos]]["totalGold"]
            self.assertEqual(self.r["oro"][i][-1], esperado, pos)

    def test_kills_de_los_primeros_minutos(self):
        esperadas = [
            e
            for f in LINEA["info"]["frames"]
            for e in f["events"]
            if e["type"] == "CHAMPION_KILL" and e["timestamp"] < rutas.FIN_KILLS
        ]
        self.assertEqual(len(self.r["kills"]), len(esperadas))
        for (seg, _x, _y, victima, implicados), e in zip(self.r["kills"], esperadas, strict=True):
            self.assertEqual(seg, e["timestamp"] // 1000)
            self.assertTrue(implicados >> victima & 1)
            self.assertEqual(implicados.bit_count(), len({e["killerId"], e["victimId"], *e.get("assistingParticipantIds", [])}))

    def test_una_ejecucion_solo_implica_a_la_victima(self):
        linea = copy.deepcopy(LINEA)
        linea["info"]["frames"][1]["events"] = [{"type": "CHAMPION_KILL", "timestamp": 65_000, "killerId": 0, "victimId": 1}]
        r = rutas.extraer(PARTIDA, linea)
        assert r is not None
        _seg, x, y, victima, implicados = r["kills"][0]
        self.assertEqual((x, y, implicados), (0, 0, 1 << victima))

    def test_lo_que_no_sirve(self):
        corta, rendida, sin_pos = (copy.deepcopy(PARTIDA) for _ in range(3))
        corta["info"]["gameDuration"] = 14 * 60
        rendida["info"]["participants"][0]["gameEndedInEarlySurrender"] = True
        sin_pos["info"]["participants"][0]["teamPosition"] = ""
        for mala in (corta, rendida, sin_pos):
            self.assertIsNone(rutas.extraer(mala, LINEA))


if __name__ == "__main__":
    unittest.main()
