"""El cálculo de la tabla de los dos lados. Las partidas son inventadas: lo que acierta con las de verdad lo mide
herramientas/validar_lados.py."""

import itertools
import random
import unittest
from typing import Any
from unittest import mock

from deepprep import base_duelos, lados

# Campeones 1-10: el campeón vale por su puesto (TOP 1, JUNGLE 2... en el azul; 6-10 en el rojo).
AZUL, ROJO = [1, 2, 3, 4, 5], [6, 7, 8, 9, 10]
# En centenas, como las guarda rutas.extraer.
JUNGLA_ARRIBA, JUNGLA_ABAJO, BASE = [35, 80], [75, 40], [5, 5]
LINEA_TOP, LINEA_BOT, RIO_MID = [15, 110], [130, 20], [74, 74]
JUNGLAS = 1 << 1 | 1 << 6


def ruta(c: list[int] | None = None, oro: tuple[int, ...] = (0, 0, 0, 0, 0), **otros: Any) -> dict[str, Any]:
    quieto = [JUNGLA_ARRIBA] * 6
    r = {
        "c": c or AZUL + ROJO,
        "oro": [[0, 0, x] for x in oro],
        "niveles": [[90, 120, 180, 240, 300]] * 2,
        "pos": [quieto, quieto],
        "kills": [],
    }
    return r | otros


class LoQuePaso(unittest.TestCase):
    def test_el_ritmo_son_los_segundos_que_llega_antes_el_azul(self) -> None:
        niveles = [[90, 120, 180, 240, 300], [90, 120, 195, 240, 300]]
        self.assertEqual(lados.ventaja_de_ritmo(ruta(niveles=niveles)), 15)

    def test_el_ritmo_cuenta_aunque_un_jungla_pelee_pronto_pero_no_si_no_llega(self) -> None:
        niveles = [[90, 120, 180, 240, 300], [90, 120, 240, 300, 360]]
        self.assertEqual(lados.ventaja_de_ritmo(ruta(niveles=niveles, kills=[[200, *LINEA_TOP, 6, 1 << 0 | 1 << 6]])), 60)
        self.assertIsNone(lados.ventaja_de_ritmo(ruta(niveles=[[90, 120, None, None, None], [90, 120, 180, 240, 300]])))

    def test_sin_pelear(self) -> None:
        self.assertFalse(lados.sin_pelear(ruta(kills=[[200, *LINEA_TOP, 0, 1 << 0 | 1 << 6]])))
        # Una kill sin junglas, o ya con la vuelta hecha, no la estropea.
        self.assertTrue(lados.sin_pelear(ruta(kills=[[100, *LINEA_TOP, 0, 1 << 0 | 1 << 5]])))
        self.assertTrue(lados.sin_pelear(ruta(kills=[[210, *LINEA_TOP, 0, 1 << 0 | 1 << 6]])))

    def test_el_choque_es_la_primera_kill_con_los_dos_junglas(self) -> None:
        solo_uno = [170, *LINEA_BOT, 9, 1 << 1 | 1 << 9]
        muere_rojo, muere_azul = [200, *LINEA_TOP, 5, JUNGLAS | 1 << 5], [260, *LINEA_BOT, 3, JUNGLAS | 1 << 3]
        self.assertEqual(lados.primer_choque(ruta(kills=[solo_uno, muere_rojo, muere_azul])), ("top", 1))
        self.assertEqual(lados.primer_choque(ruta(kills=[muere_azul])), ("bot", 0))

    def test_no_hay_choque_fuera_de_las_lineas_laterales_ni_de_hora(self) -> None:
        self.assertIsNone(lados.primer_choque(ruta(kills=[[200, *RIO_MID, 6, JUNGLAS]])))
        self.assertIsNone(lados.primer_choque(ruta(kills=[[149, *LINEA_TOP, 6, JUNGLAS]])))
        self.assertIsNone(lados.primer_choque(ruta(kills=[[421, *LINEA_TOP, 6, JUNGLAS]])))

    def test_por_donde_empieza_y_donde_acaba_la_primera_vuelta(self) -> None:
        resto = [BASE] * 3
        self.assertEqual(lados.inicio_y_cruce([JUNGLA_ARRIBA, JUNGLA_ABAJO, JUNGLA_ABAJO, *resto]), ("top", "bot"))
        # Si al 1:00 no está en la jungla, vale el 2:00.
        self.assertEqual(lados.inicio_y_cruce([LINEA_TOP, JUNGLA_ABAJO, JUNGLA_ABAJO, *resto]), ("bot", "bot"))
        self.assertIsNone(lados.inicio_y_cruce([BASE, BASE, JUNGLA_ABAJO, *resto]))
        self.assertIsNone(lados.inicio_y_cruce([JUNGLA_ARRIBA, JUNGLA_ABAJO, BASE, *resto]))


class Calculo(unittest.TestCase):
    def test_sin_partidas_todo_queda_al_cincuenta(self) -> None:
        t = lados.ajustar([]).tabla(AZUL, ROJO, "top")
        self.assertEqual(t.ritmo, lados.Dato(50, 0))
        for lado in (t.top, t.bot):
            self.assertEqual((lado.linea, lado.choque, lado.rival_alli), (lados.Dato(50, 0), lados.Dato(50, 0), None))
            self.assertFalse(lado.linea.claro)

    def test_la_linea_que_suele_ir_por_delante(self) -> None:
        azar = random.Random(1)
        # Arriba gana casi siempre el azul; abajo, el ADC pierde lo que gana el support.
        partidas = [ruta(oro=(300 + azar.randint(-400, 400), 0, 0, 300, -300)) for _ in range(200)]
        t = lados.ajustar(partidas).tabla(AZUL, ROJO)
        self.assertGreater(t.top.linea.pct, 70)
        self.assertEqual((t.bot.linea.pct, t.bot.linea.claro, t.top.linea.partidas), (50, False, 200))

    def test_vista_desde_el_otro_equipo_suma_cien(self) -> None:
        azar = random.Random(2)
        partidas = [ruta(oro=tuple(azar.randint(-300, 500) for _ in range(5))) for _ in range(100)]
        modelo = lados.ajustar(partidas)
        ida, vuelta = modelo.tabla(AZUL, ROJO), modelo.tabla(ROJO, AZUL)
        for a, b in ((ida.top, vuelta.top), (ida.bot, vuelta.bot)):
            self.assertAlmostEqual(a.linea.pct + b.linea.pct, 100, delta=1)

    def test_pocas_partidas_no_dan_diferencia_clara(self) -> None:
        self.assertFalse(lados.ajustar([ruta(oro=(500, 0, 0, 0, 0))]).tabla(AZUL, ROJO).top.linea.claro)

    def test_descuenta_lo_buenos_que_son_los_rivales(self) -> None:
        # El 1 le saca 400 al 6 y el 6 le saca 400 al 11: el 1 contra el 11, que no se han visto, tiene que salir alto.
        a, b = ruta(oro=(400, 0, 0, 0, 0)), ruta(c=[6, *AZUL[1:], 11, *ROJO[1:]], oro=(400, 0, 0, 0, 0))
        modelo = lados.ajustar([a, b] * 200)
        self.assertGreater(modelo.oro[0][1], modelo.oro[0][6])
        self.assertGreater(modelo.oro[0][6], modelo.oro[0][11])

    def test_el_mismo_campeon_en_los_dos_lados_no_cuenta(self) -> None:
        modelo = lados.ajustar([ruta(c=[1, 2, 3, 4, 5, 1, 7, 8, 9, 10], oro=(900, 0, 0, 0, 0))] * 50)
        self.assertNotIn(1, modelo.oro[0])

    def test_quien_limpia_mas_rapido(self) -> None:
        azar = random.Random(3)
        partidas = [ruta(niveles=[[0, 0, 180, 0, 0], [0, 0, 190 + azar.randint(-15, 15), 0, 0]]) for _ in range(200)]
        t = lados.ajustar(partidas).tabla(AZUL, ROJO)
        self.assertGreater(t.ritmo.pct, 65)
        self.assertTrue(t.ritmo.claro)

    def test_unas_pocas_muertes_tempranas_no_hacen_timido_el_ritmo(self) -> None:
        def dispersion(tarde: int) -> float:
            # 16 s de diferencia, a un lado y a otro; en una de cada cinco, uno muere y llega tarde.
            difs = [16, -16] * 40 + [tarde, -tarde] * 10
            return lados.ajustar(ruta(niveles=[[0, 0, 200, 0, 0], [0, 0, 200 + d, 0, 0]]) for d in difs).dispersion["ritmo"]

        self.assertAlmostEqual(dispersion(20), 16 / 0.6745)
        self.assertEqual(dispersion(90), dispersion(20))

    def test_un_campeon_casi_sin_ver_no_da_diferencia_clara(self) -> None:
        # El 1 le gana siempre al 6; el 11 solo ha salido en 29 partidas y no ha hecho nada.
        def tabla(n: int) -> lados.Tabla:
            partidas = [ruta(oro=(600, 0, 0, 0, 0))] * 300 + [ruta(c=[6, *AZUL[1:], 11, *ROJO[1:]])] * n
            return lados.ajustar(partidas).tabla(AZUL, [11, *ROJO[1:]])

        pocas, bastantes = tabla(lados.MIN_CLARO - 1).top.linea, tabla(lados.MIN_CLARO).top.linea
        self.assertGreater(pocas.pct, 50 + lados.CLARO)
        self.assertEqual((pocas.partidas, pocas.claro, bastantes.claro), (29, False, True))

    def test_el_choque_sigue_al_oro_solo_si_los_datos_lo_dicen(self) -> None:
        def partidas(gana_el_fuerte: bool) -> list[dict[str, Any]]:
            fuerte = [200, *LINEA_TOP, 5 if gana_el_fuerte else 0, JUNGLAS | 1 << 5 | 1]
            return [ruta(oro=(300, 0, 0, 0, 0), kills=[fuerte]) for _ in range(200)]

        self.assertGreater(lados.ajustar(partidas(True)).tabla(AZUL, ROJO).top.choque.pct, 80)
        self.assertEqual(lados.ajustar(partidas(False)).tabla(AZUL, ROJO).top.choque.pct, 50)

    def test_donde_estara_su_jungla(self) -> None:
        cruza = [JUNGLA_ARRIBA, JUNGLA_ABAJO, JUNGLA_ABAJO, BASE, BASE, BASE]
        se_queda = [JUNGLA_ARRIBA] * 6
        modelo = lados.ajustar([ruta(pos=[cruza, cruza])] * 4 + [ruta(pos=[cruza, se_queda])] * 2)
        t = modelo.tabla(AZUL, ROJO, "top")
        self.assertEqual((t.bot.rival_alli, t.top.rival_alli), (lados.Dato(83, 12), lados.Dato(17, 12)))
        # Sin saber por dónde empieza, o sin haber visto a nadie empezar ahí, no se dice nada.
        self.assertIsNone(modelo.tabla(AZUL, ROJO).top.rival_alli)
        self.assertIsNone(modelo.tabla(AZUL, ROJO, "bot").top.rival_alli)

    def test_al_tres_manda_la_costumbre_de_tu_region(self) -> None:
        cruza, se_queda = [JUNGLA_ARRIBA, *[JUNGLA_ABAJO] * 5], [JUNGLA_ARRIBA] * 6
        europa = [ruta(pos=[cruza, cruza], plataforma="EUW1")] * 600
        corea = [ruta(pos=[cruza, se_queda], plataforma="KR")] * 600
        pocas = [ruta(pos=[se_queda, se_queda], plataforma="TR1")] * 3
        modelo = lados.ajustar(europa + corea + pocas)

        def abajo(plataforma: str) -> int:
            dato = modelo.tabla(AZUL, ROJO, "top", plataforma).bot.rival_alli
            assert dato
            return dato.pct

        # Entre todas, el 75 %. Con 1200 junglas suyos manda la región; con seis, ninguna o sin saberla, casi la de todas.
        self.assertEqual([abajo(p) for p in ("", "EUW1", "KR", "TR1", "NA1")], [75, 95, 55, 73, 75])
        self.assertEqual(modelo.partidas_de, {"EUW1": 600, "KR": 600, "TR1": 3})
        # El oro y el nivel 4 no cambian con la región: con los suyos solos aciertan menos (PLAN-3.0).
        en_corea, en_europa = modelo.tabla(AZUL, ROJO, None, "KR"), modelo.tabla(AZUL, ROJO, None, "EUW1")
        self.assertEqual(en_corea, en_europa)


class Lectura(unittest.TestCase):
    def test_cada_partida_dice_su_plataforma_y_se_cuentan_por_ella(self) -> None:
        base = base_duelos.BaseDuelos(":memory:")
        self.addCleanup(base.cerrar)
        for id_ in ("EUW1_1", "EUW1_2", "EUN1_1", "EUW10_1", "KR_1"):
            base.guardar(id_, [], ruta={"n": 1})
        self.assertEqual([r["plataforma"] for r in base.rutas()], ["EUW1", "EUW1", "EUN1", "EUW10", "KR"])
        self.assertEqual([base.cuantas_rutas(p) for p in ("EUW1", "KR", "NA1")], [2, 1, 0])
        self.assertEqual(base.resumen(), {"partidas": 0, "miradas": 5})  # sin registros no son partidas con duelos

    def test_la_base_las_da_todas_aunque_se_lean_por_trozos(self) -> None:
        base = base_duelos.BaseDuelos(":memory:")
        self.addCleanup(base.cerrar)
        for i in range(5):
            base.guardar(f"EUW1_{i}", [], cuando=1.0, ruta={"n": i})
        with mock.patch.object(base_duelos, "RUTAS_POR_LECTURA", 2):
            leidas = base.rutas()
            primera = next(leidas)
            base.guardar("EUW1_9", [], cuando=1.0, ruta={"n": 9})  # el recolector escribe mientras se lee
            self.assertEqual([r["n"] for r in itertools.chain([primera], leidas)], [0, 1, 2, 3, 4, 9])


if __name__ == "__main__":
    unittest.main()
