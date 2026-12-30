"""La tabla de los dos lados tal y como llega al panel, y que ya jugando no cambie."""

import time
import unittest
from typing import Any
from unittest import mock

from deepprep import calculadora, lados
from deepprep.base_duelos import BaseDuelos
from deepprep.calculadora import Calculadora
from tests.test_app import esperar, montar
from tests.test_lados import AZUL, JUNGLA_ABAJO, JUNGLA_ARRIBA, ROJO, ruta

NOMBRES = {i: f"C{i}" for i in range(1, 11)}
CRUZA_DE_ARRIBA = [JUNGLA_ARRIBA, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO, JUNGLA_ABAJO]
CRUZA_DE_ABAJO = [JUNGLA_ABAJO, JUNGLA_ARRIBA, JUNGLA_ARRIBA, JUNGLA_ARRIBA, JUNGLA_ARRIBA, JUNGLA_ARRIBA]


def con_partidas(caso: unittest.TestCase, n: int = 60) -> Calculadora:
    """Una calculadora con n partidas en las que el azul gana la línea de top, y el mínimo bajado a 50."""
    parche = mock.patch.object(calculadora, "MINIMO", 50)
    parche.start()
    caso.addCleanup(parche.stop)
    base = BaseDuelos(":memory:")
    caso.addCleanup(base.cerrar)
    for i in range(n):
        base.guardar(f"KR_{i}", [], ruta=ruta(oro=(500, 0, 0, 0, 0), pos=[CRUZA_DE_ARRIBA, CRUZA_DE_ABAJO]))
    c = Calculadora(base)
    c.poner_al_dia()
    return c


class Tabla(unittest.TestCase):
    def test_con_pocas_partidas_no_da_cifras(self) -> None:
        with mock.patch.object(calculadora, "MINIMO", 50):
            c = con_partidas(self, 10)
            self.assertEqual(c.tabla(AZUL, ROJO, NOMBRES), {"poco": True, "partidas": 10, "minimo": 50})

    def test_siempre_los_dos_lados(self) -> None:
        t = con_partidas(self).tabla(AZUL, ROJO, NOMBRES)
        self.assertEqual((t["rival"], t["partidas"], t["peleas"]), ("C7", 60, None))
        self.assertEqual((t["top"], t["bot"]["suyos"]), ({"mios": ["C1"], "suyos": ["C6"]}, ["C9", "C10"]))
        self.assertEqual((t["yo"], [f["id"] for f in t["filas"]]), ("C2", ["linea", "inicio_top", "inicio_bot"]))
        linea = t["filas"][0]
        self.assertEqual((linea["top"]["tono"], linea["bot"]), ("bien", {"pct": 50, "tono": "suave"}))

    def test_su_inicio_habitual_va_primero_y_con_sus_partidas(self) -> None:
        inicio = {"lado": "inf", "veces": 6, "n": 8}
        abajo, arriba = con_partidas(self).tabla(AZUL, ROJO, NOMBRES, inicio)["filas"][1:]
        self.assertEqual((abajo["que"], abajo["nota"]), ("C7 ahí al 3:00 si empieza abajo", "lo hizo en 6 de 8"))
        self.assertEqual((abajo["top"], abajo["bot"]), ({"pct": 100, "tono": ""}, {"pct": 0, "tono": ""}))
        self.assertEqual((arriba["que"], arriba["nota"]), ("C7 ahí al 3:00 si empieza arriba", ""))

    def test_sin_colores_quedan_las_mismas_cifras(self) -> None:
        t = con_partidas(self).tabla(AZUL, ROJO, NOMBRES, peleas={"antes": 40, "despues": 60})
        s = calculadora.sin_colores(t)
        self.assertEqual([f["top"]["pct"] for f in s["filas"]], [f["top"]["pct"] for f in t["filas"]])
        self.assertLessEqual({f[lado]["tono"] for f in s["filas"] for lado in ("top", "bot")}, {"", "suave"})
        self.assertEqual(t["filas"][0]["top"]["tono"], "bien")  # la de antes no se toca
        pocas = {"poco": True, "partidas": 1, "minimo": 50}
        self.assertEqual(calculadora.sin_colores(pocas), pocas)

    def test_dice_cuantas_son_de_tu_region(self) -> None:
        c = con_partidas(self)
        self.assertIsNone(c.tabla(AZUL, ROJO, NOMBRES)["de_tu_region"])  # sin saber dónde juegas
        c.duelos.guardar("EUW1_1", [], ruta=ruta(pos=[CRUZA_DE_ARRIBA, CRUZA_DE_ABAJO]))
        c.hecho = 0.0
        c.poner_al_dia()
        donde = "euw1"
        c.plataforma = lambda: donde
        self.assertEqual(c.tabla(AZUL, ROJO, NOMBRES)["de_tu_region"], 1)
        donde = "na1"
        self.assertEqual(c.tabla(AZUL, ROJO, NOMBRES)["de_tu_region"], 0)


class Modelo(unittest.TestCase):
    def test_uno_de_antes_de_contar_las_regiones_se_lee(self) -> None:
        c = con_partidas(self)
        antes = c.tabla(AZUL, ROJO, NOMBRES)
        guardado = c.duelos.kv_get(calculadora.CLAVE)
        guardado["version"] = 2
        del guardado["modelo"]["cruce_de"], guardado["modelo"]["partidas_de"]
        c.duelos.kv_set(calculadora.CLAVE, guardado)
        vieja = Calculadora(c.duelos, plataforma=lambda: "kr")
        self.assertEqual(vieja.tabla(AZUL, ROJO, NOMBRES), antes)
        self.assertTrue(vieja.poner_al_dia())
        self.assertEqual(vieja.tabla(AZUL, ROJO, NOMBRES)["de_tu_region"], 60)

    def test_se_guarda_y_al_arrancar_es_el_mismo(self) -> None:
        c = con_partidas(self)
        otra = Calculadora(c.duelos)
        self.assertEqual((otra.modelo, otra.hecho), (c.modelo, c.hecho))
        self.assertIsInstance(otra.modelo, lados.Modelo)

    def test_tras_semanas_sin_abrir_no_se_pierde_el_que_habia(self) -> None:
        c = con_partidas(self)
        bueno, c.hecho = c.modelo, 0.0
        c.duelos.podar(0, ["x"], time.time() + 60)  # todas las rutas han caducado
        self.assertEqual(sum(1 for _ in c.duelos.rutas()), 0)
        self.assertFalse(c.poner_al_dia())
        self.assertIs(c.modelo, bueno)
        self.assertFalse(c.tabla(AZUL, ROJO, NOMBRES)["poco"])
        self.assertGreater(c.hecho, 0)  # no lo intenta sin parar
        self.assertEqual(Calculadora(c.duelos).modelo, bueno)

    def test_el_de_otra_version_vale_pero_se_rehace_ya(self) -> None:
        c = con_partidas(self)
        guardado = c.duelos.kv_get(calculadora.CLAVE)
        del guardado["version"]  # como los guardaba la versión de prueba
        c.duelos.kv_set(calculadora.CLAVE, guardado)
        vieja = Calculadora(c.duelos)
        self.assertEqual(vieja.modelo, c.modelo)
        self.assertTrue(vieja.poner_al_dia())
        self.assertFalse(Calculadora(c.duelos).poner_al_dia())

    def test_uno_guardado_que_no_se_entiende_no_impide_arrancar(self) -> None:
        c = con_partidas(self)
        for roto in ({"t": time.time(), "modelo": {"oro": []}}, {"modelo": None}, ["raro"]):
            c.duelos.kv_set(calculadora.CLAVE, roto)
            with self.assertLogs("deepprep.calculadora", "WARNING"):
                nueva = Calculadora(c.duelos)
            self.assertIsNone(nueva.modelo)
            self.assertTrue(nueva.poner_al_dia())

    def test_se_rehace_cada_hora_con_pocas_partidas_y_si_no_cada_doce(self) -> None:
        c = con_partidas(self)
        self.assertFalse(c.poner_al_dia())
        c.hecho -= calculadora.CADA_POCAS_S + 1
        with mock.patch.object(calculadora, "DE_SOBRA", 10):
            self.assertFalse(c.poner_al_dia())
        self.assertTrue(c.poner_al_dia())


class EnLaPartida(unittest.TestCase):
    """La partida de test_app, con la calculadora de mentira: devuelve una tabla distinta cada vez que se le pide."""

    def montar(self) -> tuple[Any, Any]:
        app, _, lol = montar()
        lol.fase = "InProgress"
        self.veces = 0

        def tabla(*args: Any) -> dict[str, Any]:
            self.veces += 1
            return {"poco": True, "partidas": self.veces, "minimo": 0}

        app.calculadora.tabla = tabla
        return app, lol

    def lados(self, app: Any) -> Any:
        app.sesion._panel = None  # como si hubiera llegado algo nuevo
        return app.estado()["panel"]["lados"]

    def test_ya_jugando_no_cambia(self) -> None:
        app, lol = self.montar()
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        app.elegir_rol("JUNGLE")
        self.lados(app)
        ultima = self.lados(app)["partidas"]
        lol.segundos = 90.0
        app.actualizar_modo()
        self.assertEqual({self.lados(app)["partidas"] for _ in range(3)}, {ultima})
        # Salvo que digas que tu posición era otra: ya no es la misma tabla.
        app.elegir_rol("TOP")
        self.assertIsNone(self.lados(app))
        app.elegir_rol("JUNGLE")
        self.assertGreater(self.lados(app)["partidas"], ultima)

    def test_abierta_a_media_partida_se_queda_la_primera_completa(self) -> None:
        app, lol = self.montar()
        lol.segundos = 300.0
        app.vigia.paso()
        self.assertTrue(esperar(app.sesion))
        app.elegir_rol("JUNGLE")
        app.sesion.total += 1  # aún falta una consulta
        self.assertNotEqual(self.lados(app), self.lados(app))
        app.sesion.hechas += 1
        self.assertEqual(self.lados(app), self.lados(app))

    def test_el_modelo_solo_se_rehace_con_el_cliente_quieto(self) -> None:
        app, _ = self.montar()
        app.recolector = mock.Mock()
        app.calculadora.poner_al_dia = mock.Mock()
        for fase, veces in (("ChampSelect", 0), ("InProgress", 0), ("Lobby", 1)):
            app.vigia.fase = fase
            app._fondo()
            self.assertEqual(app.calculadora.poner_al_dia.call_count, veces, fase)


if __name__ == "__main__":
    unittest.main()
