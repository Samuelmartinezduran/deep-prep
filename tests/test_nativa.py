"""La interfaz nativa (deepprep/nativa): lo que pinta cada vista (vistas.py), el gráfico de oro (oro.py), la barra de la
ventana (marco.py) y el puente con la app (puente.py). Son las mismas pruebas que las del panel web (tests/js), en
Python, más las de lo nuevo.

Lo de Qt (marco, puente) solo se prueba si PySide6 está instalado; vistas.py y oro.py no dependen de Qt.
"""

import copy
import importlib.util
import itertools
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import analisis, config, grabacion
from deepprep.demo import AppDemo, leer
from deepprep.nativa import oro, vistas
from tests import registro_de

HAY_QT = importlib.util.find_spec("PySide6") is not None
QML = Path(vistas.__file__).resolve().parent / "qml" / "DeepPrep"


def demo(caso: unittest.TestCase, **opciones) -> AppDemo:
    """La app de la demo con su carpeta temporal, que se borra al acabar la prueba."""
    carpeta = tempfile.TemporaryDirectory(prefix="deepprep-prueba-")
    caso.addCleanup(carpeta.cleanup)
    return AppDemo(Path(carpeta.name), **opciones)


def panel_aram() -> dict:
    """El panel de ejemplo como el de una ARAM: sin posiciones ni nada de la Grieta (como lo monta la sesión)."""
    p = copy.deepcopy(leer("panel.json"))
    p.update(cola="ARAM", modo="aram", completo=False, jungla=None, rival_linea=None, lineas=[], gank=None, historial=None)
    p.update(plan=[], duelo=None, avisos=[{"tono": "ojo", "texto": "Rivales con mucha maestría en su campeón: Leona."}])
    for f in p["equipos"]["aliado"] + p["equipos"]["rival"]:
        f.update(rol="", rol_txt="", muestra={"n": 0, "v": 0}, camp={"n": 0, "v": 0, "kda": None}, racha=[])
    return p


class OroDeLaPartida(unittest.TestCase):
    def test_diferencia_desde_tu_equipo(self):
        est = {"1": [[500, 0, 0, 1], [1500, 0, 0, 2]], "6": [[500, 0, 0, 1], [1000, 0, 0, 2]]}
        equipo_de = {1: 100, 6: 200}
        self.assertEqual(analisis.diferencia_oro(est, equipo_de, 100), [0, 500])
        self.assertEqual(analisis.diferencia_oro(est, equipo_de, 200), [0, -500])

    def test_cada_revision_la_guarda(self):
        app = demo(self)
        lista = app.revisiones()["lista"]
        r = app.revision(lista[0]["id"])
        assert r is not None
        linea = leer("linea.json")
        self.assertEqual(len(r["dif_oro"]), max(len(v) for v in linea["est"].values()))
        self.assertEqual(r["dif_oro"][0], 0)  # al empezar, todos con el mismo oro
        otra = app.revision(lista[1]["id"])  # la misma partida vista desde el otro equipo
        assert otra is not None
        self.assertEqual(otra["dif_oro"], [-x for x in r["dif_oro"]])

    def test_el_ultimo_punto_va_al_final_de_la_partida(self):
        self.assertEqual(oro.puntos([0, 100, 300], 1.5), [(0.0, 0.0), (1.0, 100.0), (1.5, 300.0)])

    def test_los_tramos_se_cortan_en_el_cero(self):
        arriba, abajo = oro.tramos([(0.0, 0.0), (1.0, 150.0), (2.0, -200.0), (3.0, -100.0)])
        self.assertEqual((len(arriba), len(abajo)), (1, 1))
        self.assertAlmostEqual(arriba[0][-1][0], 1 + 150 / 350)
        self.assertEqual(arriba[0][-1][1], 0.0)
        self.assertEqual(abajo[0][0], arriba[0][-1])  # el tramo de abajo empieza donde acaba el de arriba
        self.assertEqual(abajo[0][-1], (3.0, -100.0))

    def test_las_areas_se_cierran_contra_el_cero(self):
        self.assertEqual(
            oro.areas([[(1.0, 0.0), (2.0, 300.0), (3.0, 100.0)]]),
            [[(1.0, 0.0), (1.0, 0.0), (2.0, 300.0), (3.0, 100.0), (3.0, 0.0)]],
        )

    def test_la_escala_se_ajusta_a_la_partida(self):
        self.assertEqual(oro.escala(-11400, 1500), (-15000, 5000, 5000))  # la partida de la demo
        self.assertEqual(oro.escala(0, 2300), (-1000, 3000, 1000))
        self.assertEqual(oro.escala(0, 0), (-500, 500, 500))  # siempre algo a cada lado del 0
        abajo, arriba, paso = oro.escala(-3000, 45_000)
        self.assertLessEqual((arriba - abajo) / paso, oro.TRAMOS)
        self.assertGreaterEqual(arriba, 45_000)
        abajo, arriba, paso = oro.escala(-90_000, 90_000)  # más de lo que cabe: con el paso más grande
        self.assertEqual(paso, oro.PASOS[-1])
        self.assertLessEqual(abajo, -90_000)

    def test_miles_con_coma_y_signo(self):
        self.assertEqual(oro.k(12_400), "+12,4k")
        self.assertEqual(oro.k(-800), "−0,8k")
        self.assertEqual(oro.k(5000), "+5k")
        self.assertEqual(oro.k(10_000), "+10k")
        self.assertEqual(oro.k(0), "0")
        for poco in (20, -30, 49, -49.9):  # lo que redondeado a miles es 0,0: ni «+0k» ni «−0k»
            self.assertEqual(oro.k(poco), "0", poco)
        self.assertEqual((oro.k(50), oro.k(-499)), ("+0,1k", "−0,5k"))
        self.assertEqual(oro.k(-2500, signo=False), "2,5k")

    def test_grafico_de_una_partida(self):
        g = oro.grafico(
            [0, 400, -900, -2100],
            "2:30",
            [{"t": "1:10", "nombre": "Dragón", "tuyo": True, "participaste": False}],
            [{"t": "2:05", "asesino": "Talon", "perdido": "Heraldo rival 0:40 después"}],
        )
        self.assertEqual(g["fin"], 2.5)
        self.assertEqual((g["abajo"], g["arriba"]), (-3000, 1000))
        self.assertEqual([m["txt"] for m in g["marcas_y"]], ["+1k", "0", "−1k", "−2k", "−3k"])
        self.assertEqual(g["puntos"][-1], [2.5, -2100.0, "−2,1k"])
        self.assertEqual(g["final"], {"v": -2100.0, "txt": "−2,1k"})
        self.assertEqual((len(g["tramos_arriba"]), len(g["tramos_abajo"])), (1, 1))
        self.assertAlmostEqual(g["objetivos"][0]["t"], 1 + 10 / 60)
        self.assertTrue(g["muertes"][0]["cara"])


class ResumenDeLaPartida(unittest.TestCase):
    def test_desde_cuando_mando_un_equipo(self):
        dif = [0, 100, 200, 300, 400, -500, -1500, -4000]
        self.assertEqual(oro.resumen(dif, "7:00"), "Desde el minuto 5, tu equipo fue siempre por detrás en oro y acabó a −4k.")
        self.assertEqual(oro.desde(dif, "7:00"), 5)  # el mismo minuto que se marca en el gráfico

    def test_si_cambia_en_el_ultimo_minuto_no_dice_que_ya_mandaba(self):
        # El último valor es del 32:48, no del minuto 33; y en el 32 aún mandaba el otro.
        for dif, lado, final in (([0, *[-500] * 32, 1500], "delante", "+1,5k"), ([0, *[1500] * 32, -2200], "detrás", "−2,2k")):
            for dur in ("32:48", "33:00"):
                self.assertEqual(
                    oro.resumen(dif, dur), f"En el último minuto, tu equipo se puso por {lado} en oro y acabó a {final}."
                )
                self.assertEqual(oro.desde(dif, dur), 32)  # la marca, donde empieza ese último tramo
        # Desde el 32 en punto sí que mandaba.
        dif = [0, *[-500] * 31, 1200, 1500]
        self.assertTrue(oro.resumen(dif, "32:48").startswith("Desde el minuto 32, tu equipo fue siempre por delante"))
        self.assertEqual(oro.desde(dif, "32:48"), 32)

    def test_de_principio_a_fin_igualada_y_sin_datos(self):
        self.assertIn("Desde el principio, tu equipo fue siempre por delante", oro.resumen([0, 200, 900, 3000], "2:30"))
        self.assertIn("casi igualada", oro.resumen([0, 2000, -400], "2:00"))
        self.assertEqual(oro.resumen([0], "0:30"), "")
        for sin_corte in ([0, 200, 900, 3000], [0, 2000, -400], [0], []):
            self.assertEqual(oro.desde(sin_corte, "3:00"), 0, sin_corte)

    def test_desde_el_principio_solo_si_nunca_mando_el_otro(self):
        hasta_el_final = oro.resumen([0, 100, -500, -4000], "3:00")
        self.assertTrue(hasta_el_final.startswith("Desde el minuto 2, tu equipo fue siempre por detrás"))
        self.assertTrue(oro.resumen([0, -100, -500, -4000], "3:00").startswith("Desde el principio, tu equipo"))

    def test_las_muertes_de_antes_de_un_objetivo(self):
        def muerte(t, perdido="Dragón"):
            return {"t": t, "perdido": perdido}

        objetivos = [
            {"t": t, "nombre": n, "tuyo": tuyo}
            for t, n, tuyo in (("8:00", "Larvas", False), ("8:04", "Larvas", False), ("9:50", "Dragón", True))
        ]
        objetivos += [{"t": t, "nombre": "Dragón", "tuyo": False} for t in ("10:00", "20:00")]
        normal = muerte("15:00", "")

        def frase(*muertes):
            return oro.antes_de_objetivo(muertes, objetivos)

        self.assertEqual(frase(muerte("9:40"), normal), "1 de tus 2 muertes fue justo antes de un objetivo rival.")
        dos = "2 de tus 3 muertes fueron justo antes de un objetivo rival"
        self.assertEqual(frase(muerte("9:40"), normal, muerte("19:00")), f"{dos}.")
        self.assertEqual(frase(muerte("9:10"), muerte("9:40"), normal), f"{dos}, el mismo.")
        self.assertEqual(frase(muerte("7:10"), muerte("8:02"), normal), f"{dos}, el mismo.")  # las larvas son uno
        tres = frase(muerte("9:10"), muerte("9:40"), muerte("19:00"))
        self.assertEqual(tres, "3 de tus 3 muertes fueron justo antes de un objetivo rival (2 objetivos en total).")
        self.assertEqual(frase(muerte("9:40")), "Tu única muerte fue justo antes de un objetivo rival.")  # y no «1 de tus 1»
        self.assertEqual((frase(normal), frase()), ("", ""))


class PuntosDelRecorrido(unittest.TestCase):
    def test_los_que_se_pisan_se_apartan_y_el_resto_no_se_mueve(self):
        lejos = [0.9, 0.1]
        a, c, otro = vistas.separar([[0.5, 0.5], [0.5, 0.5], lejos])
        self.assertGreaterEqual(((a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2) ** 0.5, 0.055)
        self.assertEqual(otro, lejos)
        self.assertTrue(all(0 <= v <= 1 for p in vistas.separar([[1, 1], [1, 1], [1, 1]]) for v in p))


class Piezas(unittest.TestCase):
    def test_el_primer_gank_en_una_frase(self):
        self.assertEqual(vistas.valor_gank("min 4:33 · top 4 · mid 1 · bot 2"), "Mediana 4:33 · top 4 de 7")
        for igual in ("min 4:33 · top 2 · mid 1 · bot 2", "Sin ganks", ""):
            self.assertEqual(vistas.valor_gank(igual), igual)

    def test_el_mismo_color_para_el_mismo_duelo_en_las_dos_tablas(self):
        # 47 % en 214 partidas no es una diferencia clara: ni en Campeones ni en la selección va en rojo.
        app = demo(self)
        app.elegir_escena("seleccion")
        s = vistas.partida(app.estado())["datos"]["pool"]["filas"]
        self.assertNotIn("color", next(f for f in s if f["nombre"] == "Diana")["master"]["wr"].split("47")[0])

    def test_cifras(self):
        self.assertEqual(vistas.pct(1, 3), 33)
        self.assertEqual(vistas.pct(1, 2), 50)
        self.assertEqual(vistas.pct(5, 8), 63)  # 62,5: el .5 hacia arriba, como Math.round
        self.assertEqual(vistas.pct(3, 0), 0)
        self.assertEqual(
            (vistas.clase_wr(4, 4), vistas.clase_wr(7, 10), vistas.clase_wr(3, 10), vistas.clase_wr(5, 10)),
            ("", "bien", "mal", ""),
        )
        self.assertEqual((vistas.miles(999), vistas.miles(1500), vistas.miles(486915)), ("999", "2k", "487k"))
        self.assertEqual(vistas.coma(7.8), "7,8")
        self.assertEqual(
            (vistas.numero("−150"), vistas.numero("6,8"), vistas.numero("64%"), vistas.numero("+240")), (-150, 6.8, 64, 240)
        )
        self.assertTrue(vistas.numero("—") != vistas.numero("—"))  # nan

    def test_lp_y_diferencia_con_signo(self):
        self.assertEqual(vistas.lp(-19), {"txt": "−19 LP", "tono": "mal"})
        self.assertEqual(vistas.lp(21), {"txt": "+21 LP", "tono": "bien"})
        self.assertEqual(vistas.lp(0), {"txt": "±0 LP", "tono": "suave"})
        self.assertEqual(vistas.lp(None)["txt"], "")
        self.assertEqual(vistas.diferencia(58, 64), {"txt": "−6", "tono": "mal"})
        self.assertEqual(vistas.diferencia(3, 3), {"txt": "0", "tono": "suave"})

    def test_teclas_etapa_y_fecha(self):
        self.assertEqual(vistas.teclas("ctrl + tab"), ["CTRL", "TAB"])
        self.assertEqual(vistas.teclas(""), [])
        self.assertEqual(vistas.etapa("juego", {}), "En partida")
        self.assertEqual(vistas.etapa("carga", {}), "Pantalla de carga")
        self.assertEqual(vistas.etapa("previa", {}), "En vivo")
        self.assertEqual(vistas.etapa("juego", {"terminada": True}), "Partida terminada")
        self.assertEqual(vistas.fecha(datetime(2026, 11, 7, 23, 10).timestamp() * 1000), "sáb, 7 nov, 23:10")
        self.assertEqual(vistas.liga({"nivel": "diamond", "rank": "II", "lp": 22}), "Diamante II · 22 LP")
        self.assertEqual(vistas.liga({"nivel": "master", "rank": "I", "lp": 87}), "Maestro · 87 LP")

    def test_imagenes(self):
        self.assertEqual(vistas.imagen("/ddragon/campeon/MasterYi.png"), "image://ddragon/campeon/MasterYi")
        self.assertTrue(vistas.imagen("/img/rango/gold.svg").startswith("file:///"))
        self.assertTrue(vistas.imagen("/img/rango/gold.svg").endswith("/recursos/img/rango/gold.svg"))
        self.assertEqual((vistas.imagen(None), vistas.imagen("https://otra.cosa/x.png")), ("", ""))
        self.assertEqual(vistas.icono_rango("../../x"), "")  # solo el nombre de un nivel

    def test_racha_la_mas_reciente_a_la_derecha(self):
        r = vistas.racha([True, False, False])  # la app la da de la más reciente a la más vieja
        assert r is not None
        self.assertEqual(r["items"], [False, False, True])
        self.assertEqual(r["titulo"], "Últimas 3: 1V 2D, la más reciente a la derecha")
        self.assertIsNone(vistas.racha([]))

    def test_rango_oculto_cargando_sin_rango_y_con_rango(self):
        self.assertEqual(vistas.rango({"oculto": True})["estado"], "oculto")
        self.assertEqual(vistas.rango({"liga": None})["estado"], "cargando")
        sin = vistas.rango({"liga": {"solo": None, "flex": {"txt": "Oro II"}}})
        self.assertEqual(sin["estado"], "sin")
        self.assertIn("Flex Oro II", sin["linea2"])
        con = vistas.rango(
            {"liga": {"solo": {"nivel": "diamond", "txt": "Diamante II", "lp": 22, "v": 141, "d": 127}, "flex": None}}
        )
        self.assertEqual((con["estado"], con["txt"]), ("ok", "Diamante II"))
        self.assertIn("22 LP", con["linea2"])
        self.assertIn("53%", con["linea2"])
        self.assertEqual(con["titulo"], "141V 127D en solo/dúo")
        compacto = vistas.rango(
            {"liga": {"solo": {"nivel": "gold", "txt": "Oro I", "lp": 5, "v": 9, "d": 1}, "flex": {"txt": "x"}}}, True
        )
        self.assertNotIn("%", compacto["linea2"])
        self.assertNotIn("Flex", compacto["linea2"])
        de5 = vistas.rango(
            {
                "liga": {
                    "solo": {"nivel": "diamond", "txt": "Diamante IV", "lp": 18, "v": 72, "d": 65},
                    "flex": None,
                    "cinco": {"txt": "Esmeralda III"},
                }
            }
        )
        self.assertIn("5v5 Esmeralda III", de5["linea2"])
        self.assertNotIn("5v5", vistas.rango({"liga": {"solo": None, "cinco": {"txt": "Esmeralda III"}}}, True)["linea2"])

    def test_lo_de_la_app_se_escapa_en_el_richtext(self):
        f = vistas.filas_vs([{"n": 3, "v": 1, "n_mio": 1, "v_mio": 0, "nombre": "<b>x</b>", "icono": None}], "Diana<script>")
        self.assertIn("Diana&lt;script&gt;", f["filas"][0]["mio"])
        self.assertNotIn("<script>", f["filas"][0]["mio"])
        self.assertEqual(vistas.b("<i>"), '<span style="font-weight:700;color:#f4f5f6;">&lt;i&gt;</span>')

    def test_filas_vs_con_cruces_y_sin_ellos(self):
        vs = [
            {"n": 7, "v": 1, "n_mio": 1, "v_mio": 0, "nombre": "Talon", "icono": "/ddragon/campeon/Talon.png"},
            {"n": 0, "v": 0, "nombre": "Leona"},
        ]
        f = vistas.filas_vs(vs, "Diana")
        self.assertEqual(len(f["filas"]), 1)
        self.assertIn("1V 6D", f["filas"][0]["total"])
        self.assertIn(vistas.COLOR["mal"], f["filas"][0]["total"])  # 14 %, con 7 partidas
        self.assertEqual(f["sin"], "Sin cruces con Leona.")

    def test_el_nombre_se_copia_con_su_tag_salvo_en_los_perfiles_ocultos(self):
        p = leer("panel.json")
        filas = [vistas.fila(f) for f in p["equipos"]["aliado"]]
        self.assertEqual(filas[1]["riot_id"], "Driftmark#DEMO")
        oculto = vistas.fila({"nombre": "Perfil oculto", "tag": "", "oculto": True, "muestra": {}})
        self.assertEqual(oculto["riot_id"], "")
        sin_tag = vistas.fila({"nombre": "Alguien", "tag": "", "muestra": {}})
        self.assertEqual(sin_tag["riot_id"], "")

    def test_grafico_del_gank_una_barra_por_linea_o_nada(self):
        g = vistas.grafico_gank("min 4:33 · top 4 · mid 1 · bot 2")
        assert g is not None
        self.assertEqual([(x["l"], x["n"], x["ancho"]) for x in g["filas"]], [("top", 4, 1.0), ("mid", 1, 0.25), ("bot", 2, 0.5)])
        self.assertEqual(g["filas"][0]["tip"], "top · 4 de 7")
        self.assertIsNone(vistas.grafico_gank("sin datos"))

    def test_tarjetas_el_grafico_solo_en_la_del_gank_y_sin_compacto(self):
        j = {
            "tarjetas": [
                {"titulo": "Primer gank", "valor": "top 4 · mid 1", "detalle": "d", "tono": ""},
                {"titulo": "Inicio", "valor": "Rojo", "detalle": "x", "tono": "ojo"},
            ]
        }
        t = vistas.tarjetas(j)
        self.assertIsNotNone(t[0]["gank"])
        self.assertIsNone(t[1]["gank"])
        c = vistas.tarjetas(j, compacto=True)
        self.assertIsNone(c[0]["gank"])
        self.assertEqual(c[1]["detalle"], "")


class Historial(unittest.TestCase):
    def test_con_quien_ya_has_jugado(self):
        """dias cuenta periodos de 24 h: una partida de anoche vista por la tarde es 0, y no es de «hoy» (que empieza
        a las 6:00, como en vistas.hoy)."""
        h = vistas.historial(
            {
                "n": 40,
                "alcance": "temporada",
                "cola_txt": " de solo/dúo",
                "campeon": {"n": 0},
                "mi_campeon": "Diana",
                "conocidos": [
                    {"nombre": "<b>Raro</b>", "contigo": False, "ganaste": True, "dias": 0, "veces": 1},
                    {"nombre": "Otro", "contigo": True, "ganaste": False, "dias": 3, "veces": 2},
                ],
            }
        )
        assert h is not None
        uno, otro = h["conocidos"]
        self.assertIn("en las últimas 24 h (ganaste).", uno)
        self.assertNotIn("hoy", uno)
        self.assertIn("&lt;b&gt;Raro&lt;/b&gt;", uno)  # el nombre, escapado: va en RichText
        self.assertIn("con", otro)
        self.assertTrue(otro.endswith("hace 3 d (perdiste), 2 veces."))
        self.assertEqual(h["sub"], "tus 40 clasificatorias de solo/dúo de la temporada")
        self.assertEqual(h["sin"], "Sin partidas con Diana.")
        self.assertIn("se están descargando", vistas.historial({"n": 0})["vacio"])  # type: ignore[index]
        self.assertIsNone(vistas.historial(None))


class Duelo(unittest.TestCase):
    def test_tabla_comparacion_desde_el_centro_si_hay_negativos(self):
        t = vistas.tabla_comparacion(
            {
                "ref": "Ganan este duelo",
                "n_ref": 87,
                "filas": [
                    {"que": "Oro al 10", "tu": "−180", "ref": "+240", "mejor": False},
                    {"que": "CS", "tu": "58", "ref": "64", "mejor": None},
                ],
            },
            "Tú: esta partida.",
        )
        assert t is not None
        oro_, cs = t["filas"]
        self.assertTrue(oro_["barras"]["centro"])
        self.assertAlmostEqual(oro_["barras"]["tu"]["x"] + oro_["barras"]["tu"]["ancho"], 0.5)  # la tuya, hacia la izquierda
        self.assertEqual(oro_["barras"]["ref"]["x"], 0.5)
        self.assertEqual(oro_["tu_tono"], "mal")
        self.assertFalse(cs["barras"]["centro"])
        self.assertEqual(cs["barras"]["ref"]["ancho"], 1.0)
        self.assertEqual(cs["tu_tono"], "")
        self.assertEqual(t["pie"], "Tú: esta partida. Ganan este duelo: media de 87 partidas. Se cambia en Ajustes.")
        self.assertIsNone(vistas.tabla_comparacion({"filas": []}, "x"))

    def test_duelo_con_pocas_partidas(self):
        d = vistas.duelo({"a": "Diana", "b": "Talon", "pos": "jungla", "n": 3, "poco": True, "en_pool": False, "tu": None})
        assert d is not None
        self.assertTrue(d["poco"])
        self.assertIsNone(d["wr"])
        self.assertIn("no está entre tus campeones más jugados", d["motivo"])

    def test_duelo_compacto_dos_datos_sin_tablas_ni_build(self):
        p = leer("panel.json")
        d = vistas.duelo(p["duelo"], compacto=True)
        completo = vistas.duelo(p["duelo"])
        assert d is not None and completo is not None
        self.assertEqual(len(d["datos"]), 2)
        self.assertEqual(d["datos"][0]["detalle"], "")
        self.assertIsNone(d["tu"])
        self.assertEqual(d["build"], "")
        self.assertEqual(len(completo["datos"]), len(p["duelo"]["datos"]))
        self.assertIsNotNone(completo["tu"])
        self.assertIn("Electrocutar", completo["build"])


class VistasDeLaDemo(unittest.TestCase):
    def estado(self, escena: str) -> dict:
        app = demo(self)
        app.elegir_escena(escena)
        return app.estado()

    def test_pantalla_de_carga_los_diez_el_duelo_el_mapa_del_jungla_y_el_plan(self):
        e = self.estado("carga")
        p = vistas.partida(e)
        self.assertEqual(p["vista"], "panel")
        d = p["datos"]
        self.assertEqual((len(d["aliado"]), len(d["rival"])), (5, 5))
        self.assertEqual(sum(1 for f in d["aliado"] if f["soy_yo"]), 1)
        self.assertIsNotNone(d["duelo"])
        self.assertEqual([c["lado"] for c in d["lados"]["cabeceras"]], ["Top", "Bot"])
        self.assertTrue(all(len(f["celdas"]) == 2 for f in d["lados"]["filas"]))  # nunca un lado solo
        self.assertEqual([len(c["mios"]) + len(c["suyos"]) for c in d["lados"]["cabeceras"]], [2, 4])
        self.assertTrue(all(x["retrato"] for c in d["lados"]["cabeceras"] for x in c["mios"] + c["suyos"]))
        self.assertEqual((d["hero"]["titulo"], d["hero"]["rival"]), ("Diana", "Talon"))
        self.assertTrue(d["hero"]["arte"].endswith("/splash/Diana"))  # los dos, uno a cada lado del corte
        self.assertTrue(d["hero"]["arte_rival"].endswith("/splash/Talon"))
        self.assertEqual(d["hero"]["sub"], "")  # con los datos completos no hay nada que avisar
        self.assertIsNotNone(d["jungla"]["mapa"])
        self.assertEqual(d["jungla"]["mapa"]["inicial"], "3")
        self.assertTrue(d["plan"])
        self.assertEqual(d["hero"]["cabecera"], "Clasificatoria solo/dúo · Pantalla de carga")
        self.assertEqual(d["lineas"]["titulo"], "Dónde va a haber errores")

    def test_en_partida_nada_de_lo_que_riot_no_deja(self):
        e = self.estado("juego")
        d = vistas.partida(e)["datos"]
        self.assertEqual(d["plan"], [])
        self.assertIsNone(d["duelo"])
        self.assertIsNone(d["jungla"]["mapa"])
        self.assertEqual(d["lineas"]["titulo"], "Líneas")
        self.assertTrue(all(not l["veredicto"] for l in d["lineas"]["lineas"]))
        ov = vistas.overlay(e)
        self.assertIsNone(ov["duelo"])
        self.assertEqual(ov["destacado"]["plan"], [])
        # Top o bot sí: las mismas cifras de antes de empezar, sin colores.
        antes = vistas.overlay(self.estado("carga"))["lados"]
        cifras = [[[c["txt"] for c in f["celdas"]] for f in t["filas"]] for t in (antes, ov["lados"], d["lados"])]
        self.assertEqual(cifras, [cifras[0]] * 3)
        self.assertLessEqual(
            {c["tono"] for f in ov["lados"]["filas"] + ov["lados"]["comunes"] for c in f["celdas"]}, {"", "suave"}
        )
        self.assertEqual(ov["atajo"], "Suelta")

    def test_el_primer_gank_no_se_pronostica_ni_se_juzga(self):
        """No se repite más que por azar (PLAN-3.0): ni en el plan de ninguna posición ni en revisiones guardadas antes."""
        app = demo(self)
        for rol in ("JUNGLE", "TOP", "MIDDLE", "BOTTOM", "UTILITY"):
            app.elegir_rol(rol)
            e = app.estado()
            self.assertNotIn("gank", " ".join(vistas.partida(e)["datos"]["plan"] + vistas.overlay(e)["destacado"]["plan"]))
        rev = copy.deepcopy(app.revision(app.revisiones()["lista"][0]["id"]))
        assert rev is not None
        antes = vistas.detalle(rev, None)["prevision"]
        gank = {"tema": "Primer gank del jungla rival", "dijo": "top (4 de 7)", "paso": "bot al 3:10", "acierto": False}
        rev["prevision"].append(gank)
        self.assertEqual(vistas.detalle(rev, None)["prevision"], antes)

    def test_top_o_bot_dice_cuantas_partidas_son_de_tu_region_si_son_las_menos(self):
        t = dict(self.estado("carga")["panel"]["lados"], partidas=14395)

        def sub(**region):
            v = vistas.lados(dict(t, **region))
            assert v is not None
            return v["sub"].split(" · ")[0]

        self.assertEqual(sub(de_tu_region=1453), "14\u202f395 partidas de Master+ (10% de tu región)")
        for region in ({}, {"de_tu_region": None}, {"de_tu_region": 9000}):  # sin saberlo, o si son las más, nada
            self.assertEqual(sub(**region), "14\u202f395 partidas de Master+")

    def test_las_peleas_dicen_cuantas_son_y_las_dudosas_van_en_gris(self):
        t = self.estado("carga")["panel"]["lados"]

        def peleas(tabla):
            v = vistas.lados(tabla)
            assert v is not None
            return [(f["que"], f["celdas"][0]["txt"], f["celdas"][0]["tono"]) for f in v["comunes"][1:]]

        dudosas = peleas(t)
        self.assertEqual(
            dudosas,
            [("Ganas las peleas antes de tu 6", "38% de 96", "suave"), ("Ganas las peleas desde tu 6", "57% de 141", "suave")],
        )
        muchas = dict(t["peleas"], antes_v=400, antes_n=1050)
        self.assertEqual(peleas(dict(t, peleas=muchas))[0][2], "")

    def test_de_mid_tu_rival_de_linea_y_tu_rol(self):
        app = demo(self)
        self.assertEqual(app.elegir_rol("MIDDLE"), {"ok": True})
        e = app.estado()
        d = vistas.partida(e)["datos"]
        mia = next(f for f in d["aliado"] if f["soy_yo"])
        self.assertEqual((mia["rol"]["txt"], d["hero"]["rol"]), ("Mid", "Mid"))
        self.assertEqual(d["elegir_rol"]["actual"], "MIDDLE")
        self.assertEqual(d["elegir_rol"]["motivo"], "elegido por ti")
        self.assertEqual([o["txt"] for o in d["elegir_rol"]["opciones"]], ["Top", "Jungla", "Mid", "ADC", "Support"])
        rl = d["rival_linea"]
        self.assertEqual((rl["titulo"], rl["campeon"], rl["mapa"]), ("Tu rival de línea", "Qiyana", None))
        self.assertIn("14 partidas de mid", rl["nota"])
        self.assertEqual(len(rl["tarjetas"]), 6)
        self.assertIsNone(d["duelo"])  # el duelo de ejemplo es el de jungla
        self.assertIsNone(d["lados"])  # y elegir lado, cosa del jungla
        self.assertTrue(d["plan"][0].startswith("Qiyana suele llegar al 10 con +410 de oro"))
        ov = vistas.overlay(e)
        self.assertEqual(ov["jungla"]["titulo"], "Tu rival de línea · Qiyana")
        self.assertEqual(ov["jungla"]["sub"], "14 partidas de mid · 6 líneas de tiempo")
        # Ya jugando, sus tarjetas van en neutro, como las del jungla (normas de Riot).
        app.elegir_escena("juego")
        d = vistas.partida(app.estado())["datos"]
        self.assertEqual({t["tono"] for t in d["rival_linea"]["tarjetas"]}, {"neutro"})
        self.assertEqual(d["plan"], [])
        self.assertEqual(app.elegir_rol("SUPPORT"), {"ok": False, "error": "Ese rol no existe."})

    def test_con_el_rival_de_linea_oculto_la_cabecera_no_pone_a_su_jungla(self):
        e = self.estado("carga")
        self.assertEqual(vistas.panel(e)["hero"]["rival"], "Talon")  # de jungla, su jungla
        for f in e["panel"]["equipos"]["aliado"]:
            f["soy_yo"] = f["rol"] == "MIDDLE"
        e["panel"]["rival_linea"] = None
        mia = next(f for f in e["panel"]["equipos"]["aliado"] if f["soy_yo"])
        hero = vistas.panel(e)["hero"]
        self.assertEqual((hero["rival"], hero["arte_rival"]), ("", ""))
        self.assertEqual(hero["arte"], vistas.arte(mia["icono"]))

    def test_jugando_los_diez_van_sin_verde_ni_rojo(self):
        def colores(e):
            d, ov = vistas.panel(e), vistas.overlay(e)
            # El plan, el duelo, los avisos y las cajas de jungla y líneas los mira la prueba de lo que Riot no deja.
            txt = json.dumps([d["aliado"], d["rival"], d["historial"], ov["aliado"], ov["rival"]], ensure_ascii=False)
            marcas = ('"fuerte"', '"flojo"', '"bien"', '"mal"', vistas.COLOR["bien"], vistas.COLOR["mal"], '"neutro": false')
            return {m for m in marcas if m in txt}

        self.assertGreaterEqual(colores(self.estado("carga")), {'"fuerte"', '"bien"', vistas.COLOR["bien"], '"neutro": false'})
        self.assertEqual(colores(self.estado("juego")), set())

    def test_fuera_de_la_grieta_lo_basico(self):
        app = demo(self, panel=panel_aram())
        e = app.estado()
        d = vistas.partida(e)["datos"]
        self.assertTrue(d["basico"])
        self.assertIsNone(d["elegir_rol"])  # en ARAM no hay posiciones que elegir
        self.assertTrue(d["hero"]["sub"].startswith("En ARAM no hay posiciones"))
        self.assertEqual({(f["forma"], f["con_campeon"], f["cargando"]) for f in d["aliado"] + d["rival"]}, {(None, None, "")})
        ov = vistas.overlay(e)
        self.assertTrue(ov["basico"])
        self.assertIsNone(ov["jungla"])
        mia = next(f for f in ov["aliado"] if f["soy_yo"])
        self.assertEqual(mia["wr"], {"txt": "487k", "tono": "", "linea2": "maestría"})  # como en la tabla

    def test_en_un_modo_apagado_lo_dice(self):
        e = dict(self.estado("carga"), panel=None, apagada="ARAM")
        p = vistas.partida(e)
        self.assertEqual((p["vista"], p["datos"]["titulo"], p["datos"]["pasos"]), ("espera", "ARAM: sin panel", False))
        self.assertIn("Modos de juego", p["datos"]["texto"])

    def test_seleccion_fuera_de_la_grieta(self):
        s = vistas.seleccion({"basico": True, "modo": "ARAM", "mio": {"nombre": "Diana", "icono": ""}, "notas": []})
        self.assertEqual((s["pool"], s["duelo"], s["elegir_rol"]), (None, None, None))
        self.assertEqual(s["vs"]["vacio"], "En ARAM los rivales no se ven hasta la pantalla de carga.")

    def test_seleccion_de_campeon_tu_pool_contra_talon_y_lo_que_van_eligiendo(self):
        e = self.estado("seleccion")
        p = vistas.partida(e)
        self.assertEqual(p["vista"], "seleccion")
        s = p["datos"]
        self.assertEqual(s["pool"]["titulo"], "Tu pool contra Talon")
        self.assertEqual([f["nombre"] for f in s["pool"]["filas"]][:2], ["Viego", "Maestro Yi"])
        self.assertTrue(s["vs"]["filas"]["filas"])
        self.assertIn("36V 23D", s["hero"]["sub"])

    def test_overlay_antes_de_empezar(self):
        ov = vistas.overlay(self.estado("carga"))
        self.assertFalse(ov["esperando"])
        self.assertEqual(ov["titulo"], "Pantalla de carga")
        self.assertTrue(all(len(f["etiquetas"]) <= 2 for f in ov["aliado"] + ov["rival"]))
        self.assertIsNotNone(ov["lados"])
        self.assertIsNone(ov["duelo"])  # la tabla ocupa su sitio
        e = self.estado("carga")
        e["panel"]["lados"] = {"poco": True, "partidas": 1234, "minimo": 2000}
        ov = vistas.overlay(e)
        self.assertIsNone(ov["lados"])
        self.assertEqual(len(ov["duelo"]["datos"]), 2)
        self.assertIn(
            f"{vistas.separar_miles(1234)} de {vistas.separar_miles(2000)}", vistas.partida(e)["datos"]["lados"]["falta"]
        )
        self.assertTrue(ov["destacado"]["plan"])
        self.assertEqual(vistas.overlay({"panel": None}), {"esperando": True})

    def test_overlay_en_la_carga_no_ensena_la_partida_anterior(self):
        e = demo(self, escena="carga").estado()
        self.assertFalse(vistas.overlay(e)["esperando"])
        self.assertEqual(vistas.overlay(dict(e, panel=dict(e["panel"], terminada=True))), {"esperando": True})

    def test_espera_y_lo_comun(self):
        e = self.estado("carga")
        c = vistas.comun(e)
        self.assertEqual(c["fase"], {"txt": "Pantalla de carga", "tono": "vivo"})  # lo mismo que la cabecera
        self.assertEqual(vistas.comun(self.estado("juego"))["fase"]["txt"], "En partida")
        self.assertEqual(c["cuota"]["txt"], "0/96")
        self.assertIsNone(c["clave"])
        self.assertEqual(c["demo"], {"escena": "carga"})
        espera = vistas.partida(
            {
                "panel": None,
                "seleccion": None,
                "fase": None,
                "fase_txt": "Cliente del LoL cerrado",
                "overlay": {"activo": True, "atajo": "ctrl+tab"},
            }
        )
        self.assertEqual(espera["vista"], "espera")
        self.assertEqual(espera["datos"]["teclas"], ["CTRL", "TAB"])
        self.assertIn("Abre el cliente del LoL", espera["datos"]["texto"])

    def test_la_primera_vez_dice_solo_lo_siguiente_que_hay_que_hacer(self):
        def titulo(fase=None, **clave):
            e = {"fase": fase, "fase_txt": "Cliente", "clave": {"ok": not clave.get("error"), **clave}}
            return vistas.espera(e)["titulo"]

        mal = {"no_existen": ["Invocadr#EUW"]}
        self.assertEqual(titulo(error="Falta tu clave", **mal), "Pon tu clave de Riot")
        self.assertEqual(titulo("InProgress", error="Falta tu clave"), "Pon tu clave de Riot")
        self.assertEqual(titulo(error="Guardada", pendiente=True), "Comprobando tu clave")
        self.assertEqual(titulo(error="Guardada", pendiente=True, sin_conexion=True), "Sin conexión con Riot")
        self.assertEqual(titulo(**mal), "No encuentro Invocadr#EUW")
        self.assertEqual(titulo("Lobby", **mal), "Cliente")  # con el cliente abierto, la cuenta la dice él
        self.assertEqual(titulo(), "Cliente")
        c = vistas.comun({"clave": {"ok": True, "error": "", **mal}})
        self.assertIn("Invocadr#EUW", c["cuentas_mal"])
        self.assertIsNone(c["clave"])
        self.assertEqual(vistas.comun({})["cuentas_mal"], "")

    def test_top_o_bot_mientras_reune_partidas(self):
        v = vistas.lados({"poco": True, "partidas": 1234, "minimo": 2000})
        assert v is not None
        self.assertIn(f"{vistas.separar_miles(1234)} de {vistas.separar_miles(2000)}", v["falta"])
        self.assertNotIn("recolector", v["falta"])

    def test_ningun_jugador_de_la_demo_es_de_verdad(self):
        p = leer("panel.json")
        for f in p["equipos"]["aliado"] + p["equipos"]["rival"]:
            self.assertEqual(f["tag"], "DEMO")


class Revisiones(unittest.TestCase):
    def test_lo_de_hoy_empieza_a_las_seis(self):
        ahora = datetime(2026, 11, 8, 2, 0)  # de madrugada: cuenta lo de ayer desde las 6:00
        lista = [
            {"fecha": datetime(2026, 11, 8, 1, 0).timestamp() * 1000, "gana": True, "lp": 20},
            {"fecha": datetime(2026, 11, 7, 22, 0).timestamp() * 1000, "gana": False, "lp": -18},
            {"fecha": datetime(2026, 11, 7, 5, 0).timestamp() * 1000, "gana": True, "lp": 21},
        ]
        hoy = vistas.hoy(lista, ahora)
        assert hoy is not None
        self.assertEqual((hoy["v"], hoy["d"]), (1, 1))
        self.assertEqual(hoy["lp"], {"txt": "+2 LP", "tono": "bien"})
        self.assertEqual(hoy["racha"], [False, True])  # de la más antigua a la última
        self.assertIsNone(vistas.hoy(lista[2:], ahora))
        sin_lp = vistas.hoy([{"fecha": ahora.timestamp() * 1000, "gana": True, "lp": None}], ahora)
        assert sin_lp is not None
        self.assertIsNone(sin_lp["lp"])

    def test_lista_tendencias_y_mapa_de_muertes(self):
        app = demo(self)
        r = vistas.revisiones(app.revisiones())
        self.assertEqual(r["resumen"], "1V 1D")
        self.assertEqual(r["lista"][0]["kda"], "4/8/6")
        self.assertEqual(
            [t["nombre"] for t in r["tendencias"]["tablas"]], ["Sesión", "Hora", "Duración", "Contra tu rival de posición"]
        )
        m = r["muertes"]
        self.assertEqual([b["id"] for b in m["botones"]], ["todas", "antes", "despues", "derrotas"])
        self.assertEqual(len(m["puntos"]["todas"]), m["n"])
        self.assertEqual(len(m["puntos"]["antes"]) + len(m["puntos"]["despues"]), m["n"])
        for p in m["puntos"]["todas"]:
            self.assertTrue(0 <= p["xy"][0] <= 1 and 0 <= p["xy"][1] <= 1)
            self.assertTrue(p["id"])

    def test_detalle_de_una_revision(self):
        app = demo(self)
        rid = app.revisiones()["lista"][0]["id"]
        r = app.revision(rid)
        assert r is not None
        d = vistas.detalle(r, r["dif_oro"])
        self.assertEqual((d["resultado"], d["campeon"], d["duracion"]), ("Derrota", "Diana", "29:53"))
        self.assertEqual(d["metricas"][0]["kda"], ["4", "8", "6"])
        self.assertEqual(d["grafico"]["final"]["txt"], "−11,4k")
        self.assertEqual(len(d["muertes"]), 8)
        self.assertTrue(d["muertes"][0]["clip"])
        self.assertEqual(d["muertes"][1]["foto"], f"image://clip/{rid}/1")
        self.assertEqual(d["muertes"][0]["xy"], vistas.en_mapa(r["muertes"][0]["x"], r["muertes"][0]["y"]))
        self.assertEqual(d["arte"], "image://ddragon/splash/Diana")
        self.assertEqual((d["recorrido"]["rival"], len(d["recorrido"]["minutos"])), ("Maestro Yi", 8))
        self.assertEqual(d["comparacion"]["rival"], "Maestro Yi")
        self.assertEqual(d["comparacion"]["filas"][0]["oro"]["tono"], "mal")
        self.assertTrue(d["prevision"])
        self.assertTrue(d["ref_titulo"].startswith("Comparado con"))
        self.assertTrue(all(o["quien"] in ("tu equipo, contigo", "tu equipo, sin ti", "rival") for o in d["objetivos"]))
        self.assertIsNone(vistas.detalle(r, None)["grafico"])  # una revisión sin el oro: sin gráfico
        # Una de antes: sin recorrido, sin clip y sin saber dónde fue la muerte.
        vieja = dict(r, muertes=[{k: v for k, v in r["muertes"][0].items() if k not in ("x", "y", "clip")}])
        del vieja["recorrido"]
        d = vistas.detalle(vieja, None)
        self.assertEqual((d["recorrido"], d["muertes"][0]["foto"], d["muertes"][0]["xy"]), (None, "", None))


class TopOBotEnLaRevision(unittest.TestCase):
    def test_lo_que_decia_la_tabla_y_lo_que_paso(self):
        app = demo(self)
        rev = app.revision(app.revisiones()["lista"][0]["id"])
        assert rev is not None
        d = vistas.detalle(rev, None)["lados"]
        self.assertEqual([c["aqui"] for c in d["cabeceras"]], [False, True])
        self.assertEqual([c["paso"] for c in d["filas"][0]["celdas"]], ["−337 de oro", "+530 de oro"])
        self.assertIn("A nivel 4 llegaste 3 s después", d["tu"])

    def test_en_las_guardadas_con_el_choque_no_sale_esa_fila(self):
        app = demo(self)
        rev = app.revision(app.revisiones()["lista"][0]["id"])
        assert rev is not None
        filas = rev["lados"]["filas"]
        guardada = dict(rev["lados"], filas=[filas[0], dict(filas[0], que="Si chocáis los dos junglas, ganáis"), *filas[1:]])
        d = vistas.detalle(dict(rev, lados=guardada), None)["lados"]
        self.assertEqual([f["que"] for f in d["filas"]], [f["que"] for f in filas])

    def test_las_revisiones_de_antes_no_la_tienen(self):
        app = demo(self)
        rev = app.revision(app.revisiones()["lista"][0]["id"])
        assert rev is not None
        del rev["lados"]
        self.assertIsNone(vistas.detalle(rev, None)["lados"])


class GrabacionesYReproductor(unittest.TestCase):
    def test_cifras(self):
        self.assertEqual(
            (vistas.tamano(2.7 * 1024**3), vistas.tamano(640 * 1024**2), vistas.tamano(0)), ("2,7 GB", "640 MB", "0 MB")
        )
        self.assertEqual((vistas.duracion(2233), vistas.duracion(3725), vistas.duracion(-3)), ("37:13", "1:02:05", "0:00"))

    def test_la_pestana_lo_que_ocupan_y_cada_partida(self):
        rev = {"id": "EUW1_1", "campeon": "Diana", "gana": False, "kda": [4, 8, 6], "icono": "/ddragon/img/champion/Diana.png"}
        d = vistas.grabaciones(
            {
                "lista": [
                    {"nombre": "2026-12-04_partida2", "empieza": 1_796_405_053, "bytes": 0, "video_s": 0, "grabando": True},
                    {
                        "nombre": "2026-12-04_partida1",
                        "empieza": 1_796_400_000,
                        "bytes": 2.7 * 1024**3,
                        "video_s": 2233,
                        "grabando": False,
                        "revision": rev,
                    },
                ],
                "uso": {"total": 27 * 1024**3, "video": 26 * 1024**3, "partidas": 12, "con_video": 2},
                "max_gb": 30,
                "grabar": True,
            }
        )
        self.assertEqual(d["uso"], {"txt": "27,0 GB de 30 GB", "frac": 0.9, "lleno": True})
        sin, con = d["lista"]
        self.assertEqual((sin["titulo"], sin["tono"], sin["grabando"]), ("Sin revisión", "suave", True))
        self.assertTrue(sin["linea2"].endswith("grabando ahora"))
        self.assertEqual((con["titulo"], con["tono"], con["kda"], con["tamano"]), ("Derrota · Diana", "mal", "4/8/6", "2,7 GB"))
        self.assertTrue(con["linea2"].endswith("37:13 de vídeo"))
        self.assertEqual((con["revision"], con["retrato"]), ("EUW1_1", "image://ddragon/img/champion/Diana"))
        self.assertEqual(d["solo_clips"], "Y 10 partidas más solo con los clips de tus muertes, en Revisiones.")
        vacia = vistas.grabaciones({"lista": [], "uso": {}, "max_gb": 50, "grabar": False})
        self.assertIn("apagada", vacia["vacio"])
        self.assertEqual(vacia["solo_clips"], "")

    def test_lo_que_ocupan_en_ajustes(self):
        uso = {"total": 11.2 * 1024**3, "video": 10 * 1024**3, "partidas": 82, "con_video": 5}
        self.assertEqual(
            vistas.uso_grabaciones(uso), "Ahora ocupan 11,2 GB: 5 partidas con el vídeo entero y 77 solo con los clips."
        )
        self.assertEqual(vistas.uso_grabaciones({"total": 0, "partidas": 0}), "Aún no hay partidas grabadas.")
        self.assertEqual(vistas.uso_grabaciones(None), "")
        self.assertEqual(vistas.ajustes({"grabacion_max_gb": 30})["max_gb"], "30")

    def test_el_reproductor(self):
        ruta = Path("C:/Users/Alguien/Videos/LoL-coach/2026-12-04_partida1/r01_seg_000.mkv")
        v = vistas.reproductor(
            {
                "ok": True,
                "nombre": "2026-12-04_partida1",
                "empieza": 1_796_400_000,
                "piezas": [{"ruta": str(ruta), "desde": -12, "dur": 300}, {"ruta": str(ruta), "desde": 288, "dur": 146.4}],
                "reloj": True,
                "muertes": [{"s": 196.264, "t": "3:16", "asesino": "Zed", "donde": "en mid"}],
                "objetivos": [{"s": 365, "t": "6:05", "nombre": "Dragón infernal", "tuyo": False}],
                "revision": {"campeon": "Diana", "gana": True, "kda": [7, 2, 9]},
            }
        )
        self.assertEqual((v["inicio"], v["fin"], v["antes"]), (-12, 434.4, 15))
        self.assertEqual(v["piezas"][0]["url"], ruta.as_uri())
        self.assertEqual((v["titulo"], v["tono"]), ("Victoria · Diana", "bien"))
        self.assertEqual(v["muertes"][0]["tip2"], "ante Zed · en mid")
        self.assertEqual(v["objetivos"][0]["tip2"], "rival")
        self.assertTrue(v["sub"].endswith("7/2/9"))
        sin_reloj = vistas.reproductor(dict(v, ok=True, reloj=False, piezas=[], muertes=[], objetivos=[], revision=None))
        self.assertIn("los tiempos son del vídeo", sin_reloj["sub"])
        self.assertEqual(vistas.reproductor({"ok": False, "error": "No está."}), {"ok": False, "error": "No está."})

    def test_la_revision_con_su_video(self):
        app = demo(self)
        r = app.revision(app.revisiones()["lista"][0]["id"])
        assert r is not None
        self.assertEqual(vistas.detalle(r, None)["video"], "")  # en la demo no hay vídeos
        d = vistas.detalle(dict(r, video="2026-12-04_partida1"), None)
        self.assertEqual(d["video"], "2026-12-04_partida1")
        self.assertEqual(d["muertes"][0]["s"], r["muertes"][0]["ms"] / 1000)
        self.assertEqual(vistas.grabaciones(app.lista_grabaciones())["vacio"], "En la demo no hay grabaciones.")


class AjustesYDemo(unittest.TestCase):
    def test_formulario_con_lo_guardado(self):
        app = demo(self)
        a = vistas.ajustes(app.ajustes())
        self.assertTrue(a["overlay"])
        self.assertEqual(a["atajo"], "ctrl+tab")
        self.assertEqual(a["opacidad"], 94)
        self.assertIn("Driftmark#DEMO", a["cuentas"])
        self.assertEqual(a["referencias"][0]["campeon"], "Diana")
        self.assertIn("partidas suyas con ese campeón", a["referencias"][0]["estado"])
        self.assertIn("Diana", a["campeones"])
        self.assertTrue(a["version"].startswith("Deep Prep "))

    def test_tu_rol_y_los_modos_de_juego(self):
        a = vistas.ajustes(dict(leer("ajustes.json")["config"], rol="MIDDLE", modos={"aram": False}))
        self.assertEqual(a["rol"], "MIDDLE")
        self.assertEqual([r["id"] for r in a["roles"]], ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"])
        modos = {m["k"]: m["activo"] for m in a["modos"]}
        self.assertEqual(
            modos,
            {
                "clasificatoria": True,
                "flexible": True,
                "de_cinco": True,
                "normales": True,
                "clash": True,
                "aram": False,
                "arena": False,
                "otros": False,
            },
        )
        self.assertEqual(vistas.ajustes({})["rol"], "JUNGLE")

    def test_leer_filas_por_id_del_campeon_sin_filas_incompletas(self):
        campeones = [{"id": 131, "nombre": "Diana"}, {"id": 91, "nombre": "Talon"}]
        filas = [("diana ", " nota "), ("Talon", ""), ("Nadie", "x"), ("TALON", "otra")]
        self.assertEqual(vistas.leer_filas(filas, campeones), {"131": "nota", "91": "otra"})

    def test_novedades_parrafos_y_puntos(self):
        n = vistas.novedades(
            {"version": "2.1.0", "notas": "# Interfaz nueva\nSin navegador.\n- Barra integrada\n* Gráfico de oro\n• Más rápida"}
        )
        assert n is not None
        self.assertEqual(n["parrafos"], ["Interfaz nueva", "Sin navegador."])
        self.assertEqual(n["puntos"], ["Barra integrada", "Gráfico de oro", "Más rápida"])
        self.assertIsNone(vistas.novedades(None))

    def test_inicio(self):
        app = demo(self)
        d = vistas.inicio(app.revisiones(), app.campeones())
        assert d is not None
        ids = [x["id"] for x in vistas.revisiones(app.revisiones())["lista"]]
        self.assertEqual([d["ultima"]["id"], *(x["id"] for x in d["recientes"])], ids[:6])
        self.assertEqual(d["objetivo"], vistas.revisiones(app.revisiones())["progreso"]["objetivo"])
        self.assertLessEqual(len(d["pool"]), 5)
        solo_pool = vistas.inicio({"lista": []}, app.campeones())  # temporada con partidas, ninguna revisada
        assert solo_pool is not None
        self.assertIsNone(solo_pool["ultima"])
        self.assertIsNone(vistas.inicio({"lista": [], "progreso": None}, {"pool": []}))  # recién instalada

    def test_escenas_de_la_demo(self):
        self.assertEqual([e["id"] for e in vistas.ESCENAS], ["inicio", "seleccion", "carga", "juego", "revisiones", "ajustes"])
        self.assertEqual([e["id"] for e in vistas.ESCENAS if e["overlay"]], ["carga", "juego"])


class Interfaz(unittest.TestCase):
    # Textos que vienen de fuera (Riot, lo que escribes, un error): un Text de QML sin textFormat es AutoText y, si el
    # texto parece HTML, lo pinta como tal (y hasta pide las imágenes de un <img>). Estos van siempre como texto plano;
    # los que llevan formato pasan por vistas.esc() y van en Rico (RichText).
    DE_FUERA = (
        ("FilaJugador.qml", "fila.datos.nombre"),
        ("FilaJugador.qml", "fila.datos.tag"),
        ("Overlay.qml", "fila.datos.nombre"),
        ("BarraLateral.qml", "lateral.comun.cuenta"),
        ("DetalleRevision.qml", "titulo.cuenta"),
        ("Notas.qml", "nota.modelData.texto"),
        ("Lista.qml", "elemento.texto"),
        ("Principal.qml", "bocadillo.texto"),
        ("Principal.qml", "bocadillo.texto2"),
        ("Espera.qml", "espera.datos.texto"),
        ("Espera.qml", "espera.datos.aviso"),
        ("ElegirRol.qml", "rolHoy.error"),
        ("Ajustes.qml", "ajustes.error"),
        ("BandaClave.qml", "banda.error"),
        ("BarraSuperior.qml", "barra.error"),
        ("BarraDemo.qml", "barra.error"),
        ("Grabaciones.qml", "vista.error"),
        ("Revisiones.qml", "vista.error"),
        ("Reproductor.qml", "rep.error"),
    )

    def test_lo_que_viene_de_fuera_va_como_texto_plano(self):
        for archivo, expresion in self.DE_FUERA:
            lineas = (QML / archivo).read_text(encoding="utf-8").splitlines()
            i = next(n for n, l in enumerate(lineas) if l.strip().startswith("text:") and expresion in l)
            sangria = len(lineas[i]) - len(lineas[i].lstrip())
            # Las propiedades de ese mismo elemento: las líneas seguidas con la misma sangría, arriba y abajo.
            inicio, fin = i, i
            while inicio > 0 and len(lineas[inicio - 1]) - len(lineas[inicio - 1].lstrip()) >= sangria:
                inicio -= 1
            while fin + 1 < len(lineas) and len(lineas[fin + 1]) - len(lineas[fin + 1].lstrip()) >= sangria:
                fin += 1
            propias = [l.strip() for l in lineas[inicio : fin + 1] if len(l) - len(l.lstrip()) == sangria]
            self.assertIn("textFormat: Text.PlainText", propias, f"{archivo}: {expresion}")

    def test_los_colores_de_tema_qml_son_los_de_vistas(self):
        tema = (QML / "Tema.qml").read_text(encoding="utf-8")
        for nombre, color in vistas.COLOR.items():
            self.assertIn(f'readonly property color {nombre}: "{color}"', tema, nombre)

    def test_cada_pieza_de_qml_esta_en_el_qmldir(self):
        qmldir = (QML / "qmldir").read_text(encoding="utf-8")
        for f in QML.glob("*.qml"):
            self.assertRegex(qmldir, rf"(?m)^(singleton )?{f.stem} 1\.0 {f.name}$")

    def test_ninguna_pieza_usa_lo_del_panel_web(self):
        for f in QML.glob("*.qml"):
            self.assertIsNone(re.search(r"https?://127\.0\.0\.1|/api/", f.read_text(encoding="utf-8")), f.name)


@unittest.skipUnless(HAY_QT, "sin PySide6")
class Barra(unittest.TestCase):
    def setUp(self):
        from deepprep.nativa import marco

        self.m = marco

    def zona(self, x, y, maximizada=False, sobre_max=False, sobre_app=False):
        return self.m.zona(x, y, 1500, 950, 56, maximizada, sobre_max, sobre_app)

    def test_bordes_y_esquinas_cambian_el_tamano(self):
        m = self.m
        self.assertEqual(self.zona(2, 400), m.HTLEFT)
        self.assertEqual(self.zona(1498, 400), m.HTRIGHT)
        self.assertEqual(self.zona(700, 2), m.HTTOP)
        self.assertEqual(self.zona(700, 948), m.HTBOTTOM)
        self.assertEqual(self.zona(1, 1), m.HTTOPLEFT)
        self.assertEqual(self.zona(1499, 1), m.HTTOPRIGHT)
        self.assertEqual(self.zona(1, 949), m.HTBOTTOMLEFT)
        self.assertEqual(self.zona(1499, 949), m.HTBOTTOMRIGHT)

    def test_la_barra_arrastra_salvo_lo_interactivo(self):
        m = self.m
        self.assertEqual(self.zona(700, 28), m.HTCAPTION)
        self.assertEqual(self.zona(700, 28, sobre_app=True), m.HTCLIENT)
        self.assertEqual(self.zona(1431, 28, sobre_max=True), m.HTMAXBUTTON)
        self.assertEqual(self.zona(700, 300), m.HTCLIENT)  # debajo de la barra, todo es de la app

    def test_maximizada_no_hay_bordes(self):
        m = self.m
        self.assertEqual(self.zona(700, 1, maximizada=True), m.HTCAPTION)
        self.assertEqual(self.zona(1, 400, maximizada=True), m.HTCLIENT)


@unittest.skipUnless(HAY_QT, "sin PySide6")
class PuenteConLaApp(unittest.TestCase):
    def setUp(self):
        from deepprep.nativa import puente

        self.app = demo(self)
        self.p = puente.Puente(self.app, lambda r: r.get("dif_oro"))

    def test_solo_se_puede_pedir_lo_de_la_lista(self):
        self.assertEqual(
            sorted(self.p.acciones()),
            [
                "abrirGrabacion",
                "actualizar",
                "ajustes",
                "borrarVideo",
                "buscar",
                "campeon",
                "campeones",
                "carpeta",
                "clave",
                "clip",
                "duelo",
                "escena",
                "grabaciones",
                "guardarAjustes",
                "guardarInterruptor",
                "inicio",
                "novedadesVistas",
                "objetivo",
                "revision",
                "revisiones",
                "rol",
                "salir",
                "video",
                "volver",
            ],
        )

    def test_en_la_demo_no_se_actualiza(self):
        self.assertEqual(self.p.acciones()["actualizar"](), {"ok": False, "error": "En la demo no se instala nada."})

    def test_las_vistas_del_estado(self):
        v = self.p.vistas_de(self.app.estado())
        self.assertEqual(v["modo"], "carga")
        self.assertEqual(v["partida"]["vista"], "panel")
        self.assertEqual(self.p.inicio_de(self.app.estado()), 0.0)  # en la carga no hay reloj
        self.app.elegir_escena("juego")
        self.assertGreater(self.p.inicio_de(self.app.estado()), 0)

    def cambios(self, estado) -> list[str]:
        """Lo que se manda a la interfaz al leer ese estado."""
        mandado: list[dict[str, Any]] = []
        self.p._nuevoEstado.disconnect()
        self.p._nuevoEstado.connect(mandado.append)
        with mock.patch.object(self.app, "estado", lambda: estado):
            self.p.refrescar()
        self.assertLessEqual(len(mandado), 1)
        return sorted(mandado[0]) if mandado else []

    def test_solo_se_avisa_de_lo_que_ha_cambiado(self):
        """Cada aviso rehace las piezas de las dos ventanas aunque estén escondidas: en partida, uno por segundo."""
        self.app.elegir_escena("juego")
        e = {**self.app.estado(), "reloj": 600.0}
        self.app.reloj_leido = 10_000.0  # type: ignore[attr-defined]  # la app de verdad lo tiene
        self.assertEqual(self.cambios(e), ["comun", "inicio", "modo", "overlay", "partida"])
        self.assertEqual(self.cambios(e), [])
        self.app.reloj_leido = 10_010.0  # type: ignore[attr-defined]
        e = {**e, "reloj": 610.1, "recolector": {"partidas": 3}}  # el reloj avanza
        self.assertEqual(self.cambios(e), [])
        self.app.reloj_leido = 10_020.0  # type: ignore[attr-defined]
        e = {**e, "reloj": 612.0}  # ha habido una pausa: se pone en hora
        self.assertEqual(self.cambios(e), ["inicio"])
        e = {**e, "cuota": {"usadas": 90, "tope": 96, "espera": 0.0}}
        self.assertEqual(self.cambios(e), ["comun"])
        e = {**e, "modo": "previa", "reloj": None}
        self.assertIn("modo", self.cambios(e))

    def test_el_reloj_de_la_demo_anda(self):
        """Su lectura es siempre la misma: con ella no se vuelve a poner en hora."""
        self.app.elegir_escena("juego")
        e = self.app.estado()
        with mock.patch("deepprep.nativa.puente.time.time", side_effect=itertools.count(1000.0, 5.0).__next__):
            self.assertIn("inicio", self.cambios(e))
            self.assertEqual(self.cambios(e), [])

    def test_una_revision_con_su_grafico(self):
        rid = self.app.revisiones()["lista"][0]["id"]
        r = self.p.acciones()["revision"](rid)
        self.assertEqual(r["grafico"]["final"]["txt"], "−11,4k")
        self.assertIsNone(self.p.acciones()["revision"]("no-existe"))

    def test_guardar_ajustes_del_formulario(self):
        a = self.p.acciones()["ajustes"]()
        form = {
            "overlay": False,
            "atajo": "alt+x",
            "opacidad": 80,
            "siempre": True,
            "grabar": False,
            "codificador": "cpu",
            "max_gb": "10",
            "cuentas": "Driftmark#DEMO\n\n Halcyon#DEMO ",
            "reglas": "Una regla",
            "comparar_con": a["comparar_con"],
            "perfil": "",
            "referencias": [{"campeon": "diana", "texto": "Larkspur#DEMO"}],
            "notas": [{"campeon": "Talon", "texto": "Cuidado al 6"}, {"campeon": "Nadie", "texto": "x"}],
        }
        r = self.p.acciones()["guardarAjustes"](form)
        self.assertTrue(r["ok"], r)
        cfg = self.app.cfg
        self.assertEqual((cfg["overlay"], cfg["atajo_overlay"], cfg["overlay_opacidad"]), (False, "alt+x", 0.8))
        self.assertEqual(cfg["cuentas"], ["Driftmark#DEMO", "Halcyon#DEMO"])
        self.assertEqual(cfg["recordatorios"], ["Una regla"])
        self.assertEqual(list(cfg["notas"].values()), ["Cuidado al 6"])
        self.assertEqual(r["ajustes"]["atajo"], "alt+x")  # vuelve con los ajustes ya guardados

    def test_recien_instalada_sin_cuenta_se_puede_guardar(self):
        """La cuenta la pone el cliente al abrirlo: hasta entonces, elegir tu rol no puede fallar por no tenerla."""
        a = self.p.acciones()["ajustes"]()
        form = {**a, "rol": "TOP", "cuentas": ""}
        self.assertIn("al menos una", self.p.acciones()["guardarAjustes"](form)["error"])  # quitarlas todas, no
        self.app.cfg["cuentas"] = []
        r = self.p.acciones()["guardarAjustes"](form)
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.app.cfg["rol"], self.app.cfg["cuentas"]), ("TOP", []))

    def test_un_interruptor_se_guarda_solo(self):
        guardar = self.p.acciones()["guardarInterruptor"]
        self.app.cfg["grabar"] = True
        antes = dict(self.app.cfg)
        self.assertTrue(guardar("grabar", False)["ok"])
        self.assertEqual(self.app.cfg, {**antes, "grabar": False})  # lo demás, como estaba
        self.app.cfg["modos"] = {"aram": True, "arena": False}
        self.assertTrue(guardar("modo:aram", False)["ok"])
        self.assertEqual(self.app.cfg["modos"], {"aram": False, "arena": False})
        self.assertFalse(guardar("cuentas", True)["ok"])  # solo los interruptores


@unittest.skipUnless(HAY_QT, "sin PySide6")
class CerrarConAlgoAMedias(unittest.TestCase):
    def test_lo_que_se_esta_pidiendo_no_deja_la_app_viva(self):
        """Buscar a un jugador sin red tarda más de un minuto: al cerrar la app, el proceso se tiene que ir."""
        programa = (
            "import threading\n"
            "from deepprep.nativa.puente import Trabajo\n"
            "dentro, nunca = threading.Event(), threading.Event()\n"
            "t = Trabajo(4)\n"
            "t.poner(lambda: (dentro.set(), nunca.wait()))\n"
            "dentro.wait()\n"
            "t.parar(0.05)\n"
            "print('cerrada')\n"
        )
        r = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", programa],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "cerrada"), r.stderr)

    def test_lo_que_esta_en_marcha_acaba_y_lo_de_la_cola_no_empieza(self):
        from deepprep.nativa.puente import Trabajo

        dentro, seguir, hechas = threading.Event(), threading.Event(), []

        def guardar():
            dentro.set()
            seguir.wait(5)
            hechas.append("guardada")

        t = Trabajo(1)
        t.poner(guardar)
        t.poner(hechas.append, "de la cola")
        self.assertTrue(dentro.wait(5))
        cierre = threading.Thread(target=t.parar, args=(5,))
        cierre.start()
        self.assertTrue(t._parado.wait(5))
        seguir.set()
        cierre.join(5)
        self.assertEqual(hechas, ["guardada"])


@unittest.skipUnless(HAY_QT, "PySide6 no está instalado")
class VentanasConQt(unittest.TestCase):
    """La interfaz de verdad, sin pantalla (Qt en «offscreen»): que todo el QML cargue y funcione sin un solo aviso, y
    lo que hacen las ventanas al cerrar, enseñar y salir."""

    qapp: object = None

    @staticmethod
    def parar(v) -> None:
        v.desmontar()  # la ventana y su QML, fuera ya (si no, avisarían en mitad de otra prueba al recoger la basura)

    @classmethod
    def setUpClass(cls):
        import os

        from PySide6.QtGui import QGuiApplication

        if QGuiApplication.instance() is None:
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            cls.qapp = QGuiApplication([])
        # Las cachés de Qt, fuera de la carpeta de datos (desde el código, la del proyecto).
        cache = tempfile.TemporaryDirectory(prefix="deepprep-qt-", ignore_cleanup_errors=True)
        cls.addClassCleanup(cache.cleanup)
        os.environ["QML_DISK_CACHE_PATH"] = str(Path(cache.name) / "qmlcache")
        parche = mock.patch("deepprep.nativa.ventanas.CACHE_QT", Path(cache.name))
        parche.start()
        cls.addClassCleanup(parche.stop)

    def setUp(self):
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        from deepprep.nativa.ventanas import VentanasQt

        self.avisos: list[str] = []

        def recoger(tipo, contexto, texto):
            # Sin pantalla, Qt no encuentra fuentes del sistema y lo dice una vez (la app usa las de Windows).
            if tipo != QtMsgType.QtDebugMsg and not texto.startswith("QFontDatabase: Cannot find font directory"):
                self.avisos.append(texto)

        qInstallMessageHandler(recoger)
        self.addCleanup(qInstallMessageHandler, None)
        # Sin red: las imágenes de Data Dragon no llegan (ni se guardan en la carpeta de datos de las pruebas).
        sin_red = mock.patch("deepprep.ddragon.imagen", return_value=None)
        sin_red.start()
        self.addCleanup(sin_red.stop)
        self.app = demo(self)
        self.v = VentanasQt(self.app, titulo="Deep Prep · prueba")
        self.addCleanup(self.parar, self.v)

    def esperar(self, ms: int = 600):
        from PySide6.QtTest import QTest

        QTest.qWait(ms)

    def esperar_a(self, condicion, max_ms: int = 10_000):
        """Hasta que se cumpla (los ajustes se cargan en otro hilo, y en la CI tardan más que en un PC)."""
        fin = time.monotonic() + max_ms / 1000
        while not condicion():
            self.assertLess(time.monotonic(), fin, "no se ha cumplido a tiempo")
            self.esperar(50)

    def test_las_imagenes_con_el_parche_de_ahora(self):
        """La app está días abierta: si sale un parche, los retratos se piden con el nuevo (un campeón nuevo no está en
        el de cuando se abrió la ventana)."""
        from PySide6.QtCore import QSize

        from deepprep.nativa.puente import ImagenesDdragon

        version = ["16.23.1"]
        imagenes = ImagenesDdragon(lambda: version[0])
        with mock.patch("deepprep.ddragon.imagen", return_value=None) as imagen:
            respuestas = [imagenes.requestImageResponse("campeon/Diana", QSize())]
            version[0] = "16.24.1"
            respuestas.append(imagenes.requestImageResponse("campeon/Nuevo", QSize()))
            self.esperar_a(lambda: imagen.call_count == 2)
            imagenes.parar()
        self.assertEqual(
            sorted(c.args for c in imagen.call_args_list), [("campeon", "Diana", "16.23.1"), ("campeon", "Nuevo", "16.24.1")]
        )
        self.assertEqual(len(respuestas), 2)

    def test_las_letras_son_las_de_la_marca(self):
        """Con el nombre mal puesto en el archivo, Qt no la encuentra y pone otra (Tahoma) sin avisar."""
        from PySide6.QtGui import QFont, QFontInfo

        self.v.preparar()
        for familia in ("Space Grotesk", "IBM Plex Mono"):
            self.assertEqual(QFontInfo(QFont(familia)).family(), familia)

    def test_la_miniatura_de_cada_muerte(self):
        from PySide6.QtCore import QSize

        from deepprep.nativa.puente import ImagenesClip

        pedidas = []

        def miniatura(id_, i):
            pedidas.append((id_, i))
            if i:
                raise OSError("disco")

        imagenes = ImagenesClip(miniatura)
        with registro_de("deepprep.nativa.puente"):
            respuestas: list[Any] = [imagenes.requestImageResponse(id_, QSize()) for id_ in ("EUW1_1/0", "EUW1_1/2", "EUW1_1/x")]
            self.esperar_a(lambda: all(r._img.width() for r in respuestas))
        self.assertEqual(sorted(pedidas), [("EUW1_1", 0), ("EUW1_1", 2)])
        self.assertEqual([r._img.width() for r in respuestas], [1, 1, 1])  # transparente: se ve el trozo de mapa
        # Al cerrar con imágenes en cola, todas responden: si no, Qt se queda esperándolas.
        lentas = ImagenesClip(lambda id_, i: time.sleep(0.05))
        respuestas = [lentas.requestImageResponse(f"EUW1_1/{i}", QSize()) for i in range(12)]
        lentas.parar()
        self.assertEqual([r._img.width() for r in respuestas], [1] * 12)

    def test_de_mid_y_en_aram_sin_avisos(self):
        from deepprep.nativa.ventanas import VentanasQt

        principal = self.v.preparar()
        assert self.v.puente is not None
        # Como lo pide el selector de la interfaz: por el puente, que vuelve a leer el estado en seguida.
        self.assertEqual(self.v.puente.acciones()["rol"]("MIDDLE"), {"ok": True})
        self.esperar()
        partida = self.v.puente.property("partida")  # lo mismo que lee el QML
        self.assertEqual(partida["datos"]["rival_linea"]["campeon"], "Qiyana")
        aram = VentanasQt(demo(self, panel=panel_aram()), titulo="Deep Prep · ARAM")
        self.addCleanup(self.parar, aram)
        aram.preparar().setProperty("vista", "partida")
        self.esperar(1300)
        principal.setProperty("vista", "ajustes")
        self.esperar()
        self.assertEqual(self.avisos, [])

    def test_con_el_aviso_de_la_clave_la_pestana_no_se_sale_por_abajo(self):
        """Con el aviso en dos líneas, se cortaba la barra de Ajustes, donde va el texto obligatorio de Riot."""
        clave = {"ok": False, "error": "Falta tu clave de Riot. Es gratis: entra en su web, copia la clave y pégala aquí. " * 2}
        estado = self.app.estado
        with mock.patch.object(self.app, "estado", lambda *a, **k: {**estado(*a, **k), "clave": clave}):
            principal = self.v.preparar()
            principal.show()
            principal.resize(1100, 700)
            principal.setProperty("vista", "ajustes")
            self.esperar(1300)
            banda, hoja = self.pieza(principal, "BandaClave"), self.pieza(principal, "Ajustes")
            self.assertGreater(banda.height(), 56)
            abajo = hoja.mapToItem(principal.contentItem(), 0, hoja.height()).y()
            self.assertAlmostEqual(abajo, principal.height(), delta=1)
        self.assertEqual(self.avisos, [])

    def test_todo_el_qml_carga_sin_avisos(self):
        principal = self.v.preparar()
        self.assertEqual(principal.title(), "Deep Prep · prueba")
        self.assertIsNotNone(self.v.flotante)  # el overlay, con la configuración de la demo
        for vista in ("partida", "campeones", "revisiones", "grabaciones", "ajustes"):  # cada pestaña pide sus datos al abrirse
            principal.setProperty("vista", vista)
            self.esperar()
        for escena in ("inicio", "seleccion", "juego", "carga"):
            self.app.elegir_escena(escena)
            principal.setProperty("vista", "partida")
            self.esperar(1300)
        self.assertEqual(self.avisos, [])

    def pieza(self, principal, nombre: str):
        """La pestaña con ese nombre de QML (la que se ve)."""

        def buscar(item):
            if item.metaObject().className().startswith(nombre + "_QMLTYPE"):
                return item
            return next((x for x in map(buscar, item.childItems()) if x is not None), None)

        return buscar(principal.contentItem())

    @staticmethod
    def valor(pieza, propiedad: str):
        """Una propiedad «var» de QML: según de dónde salga, Qt la da ya en Python o envuelta."""
        v = pieza.property(propiedad)
        return v.toVariant() if hasattr(v, "toVariant") else v

    def test_el_inicio_lleva_a_cada_sitio(self):
        principal = self.v.preparar()
        self.app.elegir_escena("inicio")
        principal.setProperty("vista", "partida")
        vista = self.pieza(principal, "VistaPartida")
        for _ in range(30):  # el estado se lee cada segundo, y luego se piden los datos
            self.esperar(200)
            if vista.property("conInicio"):
                break
        self.assertTrue(vista.property("conInicio"))
        pool = self.valor(vista, "inicio")["pool"]
        vista.verCampeon.emit(pool[-1]["id"])
        self.esperar(500)
        self.assertEqual(principal.property("vista"), "campeones")
        self.assertEqual(self.pieza(principal, "Campeones").property("elegido"), pool[-1]["id"])
        rid = self.app.revisiones()["lista"][-1]["id"]
        vista.verRevision.emit(rid)
        self.esperar(500)
        self.assertEqual(principal.property("vista"), "revisiones")
        self.assertEqual(self.pieza(principal, "Revisiones").property("elegida"), rid)
        self.assertEqual(self.avisos, [])

    def test_los_campeones_se_ordenan_y_se_buscan(self):
        self.app.elegir_escena("inicio")
        principal = self.v.preparar()
        principal.setProperty("vista", "campeones")
        hoja = self.pieza(principal, "Campeones")

        def filas():
            return self.valor(hoja, "filas")

        def duelo():
            return (self.valor(hoja, "duelo") or {}).get("duelo")

        self.esperar_a(lambda: len(filas()) > 5 and duelo())
        self.assertEqual((filas()[0]["nombre"], duelo()["b"]), ("Talon", "Talon"))  # el que más te toca, ya abierto
        hoja.setProperty("orden", "peores")
        ordenes = [f["orden"] for f in filas()]
        self.assertEqual(ordenes, sorted(ordenes))
        hoja.setProperty("orden", "mejores")
        self.assertEqual([f["orden"] for f in filas()], ordenes[::-1])
        hoja.setProperty("busca", "vie")
        self.assertEqual([f["nombre"] for f in filas()], ["Viego"])
        self.esperar()
        self.assertEqual(self.avisos, [])

    @staticmethod
    def a_la_vista(raiz) -> list:
        """Todas las piezas que se ven dentro de esa."""
        if not raiz.isVisible() or raiz.opacity() == 0:
            return []
        return [raiz, *(p for hija in raiz.childItems() for p in VentanasConQt.a_la_vista(hija))]

    def textos(self, raiz) -> list[str]:
        return [p.property("text") for p in self.a_la_vista(raiz) if isinstance(p.property("text"), str) and p.property("text")]

    def ir_a(self, escena: str) -> None:
        self.app.elegir_escena(escena)
        assert self.v.puente is not None
        self.v.puente.refrescar()
        self.esperar_a(lambda: self.v.puente.property("modo") == self.app.modo)

    def abrir_campeones(self):
        """La pestaña Campeones con su ficha y el primer duelo ya leídos."""
        self.app.elegir_escena("inicio")
        principal = self.v.preparar()
        principal.setProperty("vista", "campeones")
        hoja = self.pieza(principal, "Campeones")
        self.esperar_a(lambda: (self.valor(hoja, "duelo") or {}).get("duelo"))
        return hoja

    def test_al_empezar_la_partida_se_van_los_duelos_y_al_acabar_vuelven(self):
        hoja = self.abrir_campeones()
        self.assertIn("Contra quién", self.textos(hoja))
        # Aunque la app los siguiera dando.
        fuera = type(self.app)
        with mock.patch.object(fuera, "modo", "previa"):
            ficha, duelo = self.app.campeon(131, "JUNGLE"), self.app.duelo_de(131, "JUNGLE", 91)
        with (
            mock.patch.object(self.app, "campeon", lambda a, pos: ficha),
            mock.patch.object(self.app, "duelo_de", lambda *a: duelo),
        ):
            for escena in ("carga", "juego"):
                self.ir_a(escena)
                self.esperar(300)
                [aviso] = self.textos(hoja)
                self.assertTrue(aviso.startswith("Durante la partida no se enseñan"), aviso)
                self.assertIsNone(self.valor(hoja, "duelo"))
        self.ir_a("inicio")
        self.esperar_a(lambda: (self.valor(hoja, "duelo") or {}).get("duelo"))
        self.assertIn("Contra quién", self.textos(hoja))
        self.assertEqual(self.avisos, [])

    def test_si_la_app_no_da_los_duelos_sale_el_aviso(self):
        """La fase del cliente cambia antes que el modo: la app ya dice que no (oculto) y la interfaz aún cree que sí."""
        real = self.app.campeon
        with mock.patch.object(self.app, "campeon", lambda a, pos: dict(real(a, pos), rivales=[], oculto=True)):
            self.app.elegir_escena("inicio")
            principal = self.v.preparar()
            principal.setProperty("vista", "campeones")
            hoja = self.pieza(principal, "Campeones")
            self.esperar_a(lambda: hoja.property("oculto"))
            self.assertEqual(len(self.textos(hoja)), 1)
        self.app.cfg["atajo_overlay"] = "Ctrl+F9"  # cualquier cambio del estado: se vuelve a pedir
        self.esperar_a(lambda: (self.valor(hoja, "duelo") or {}).get("duelo"))
        self.assertEqual(self.avisos, [])

    def test_cambiar_de_campeon_con_un_duelo_a_medias(self):
        from PySide6.QtCore import Q_ARG, QMetaObject

        hoja = self.abrir_campeones()
        soltar, campeon, duelo_de = threading.Event(), self.app.campeon, self.app.duelo_de
        self.addCleanup(soltar.set)

        def lento(a, pos, b):
            soltar.wait(5)
            return duelo_de(a, pos, b)

        with (
            mock.patch.object(self.app, "duelo_de", lento),
            mock.patch.object(self.app, "campeon", lambda a, pos: dict(campeon(a, pos), rivales=[])),
        ):
            QMetaObject.invokeMethod(hoja, "verDuelo", Q_ARG("QVariant", self.valor(hoja, "filas")[2]["campeon"]))
            self.assertTrue(hoja.property("cargandoDuelo"))
            otro = self.valor(hoja, "pool")["pool"][1]
            QMetaObject.invokeMethod(hoja, "elegir", Q_ARG("QVariant", otro))
            self.esperar_a(lambda: (self.valor(hoja, "ficha") or {}).get("id") == otro["id"])
            soltar.set()
            self.esperar(300)
        self.assertFalse(hoja.property("cargandoDuelo"))
        self.assertIsNone(self.valor(hoja, "duelo"))
        self.assertEqual(self.avisos, [])

    def test_la_demo_tampoco_da_los_duelos_en_partida(self):
        for escena, da in (("inicio", True), ("carga", False), ("juego", False)):
            self.app.elegir_escena(escena)
            self.assertEqual(self.app.duelo_de(131, "JUNGLE", 91) is not None, da, escena)
            ficha = self.app.campeon(131, "JUNGLE")
            self.assertEqual((ficha["oculto"], bool(ficha["rivales"])), (not da, da), escena)

    def test_en_partida_sin_panel_no_salen_tus_resultados(self):
        estado = self.app.estado
        self.app.elegir_escena("inicio")
        principal = self.v.preparar()
        puente, vista = self.v.puente, self.pieza(principal, "VistaPartida")
        assert puente is not None
        self.esperar_a(lambda: vista.property("conInicio"))
        for modo in ("carga", "juego"):
            # Aún no hay sesión: Riot no ha dado la partida.
            cambio = {"modo": modo, "fase": "InProgress", "fase_txt": "En partida", "panel": None}
            with mock.patch.object(self.app, "estado", lambda contar=True, c=cambio: {**estado(contar), **c}):
                self.esperar_a(lambda m=modo: puente.property("modo") == m)
                self.assertFalse(vista.property("conInicio"))
                self.assertNotIn("Tu última partida", self.textos(vista))
        self.assertEqual(self.avisos, [])

    def test_ya_jugando_nada_en_verde_ni_en_rojo(self):
        """Ni en las revisiones, que son partidas ya acabadas: el resultado se lee, pero sin color."""
        from PySide6.QtGui import QColor

        juicio = {QColor(vistas.COLOR[c]).rgb() for c in ("bien", "mal")}

        def pintadas(raiz):
            return [p for p in self.a_la_vista(raiz) if isinstance(c := p.property("color"), QColor) and c.rgb() in juicio]

        self.app.elegir_escena("inicio")
        principal = self.v.preparar()
        principal.setProperty("vista", "revisiones")
        hoja = self.pieza(principal, "Revisiones")
        self.esperar_a(lambda: self.valor(hoja, "revision"))
        self.assertGreater(len(pintadas(hoja)), 10)
        self.ir_a("juego")
        self.assertEqual([p.property("text") for p in pintadas(hoja)], [])
        self.assertIn("Derrota", self.textos(hoja))
        principal.setProperty("vista", "partida")
        self.esperar()
        self.assertEqual([p.property("text") for p in pintadas(self.pieza(principal, "VistaPartida"))], [])
        self.ir_a("inicio")
        principal.setProperty("vista", "revisiones")
        self.assertGreater(len(pintadas(hoja)), 10)
        self.assertEqual(self.avisos, [])

    def test_los_nombres_largos_del_duelo_no_pisan_la_cifra(self):
        from PySide6.QtCore import QPointF

        e = self.app.estado()
        duelo = {**e["panel"]["duelo"], "a": "Aurelion Sol", "b": "Renata Glasc"}
        e = {**e, "panel": {**e["panel"], "duelo": duelo, "lados": None}}  # sin lados, el overlay enseña el duelo
        with mock.patch.object(self.app, "estado", lambda contar=True: e):
            principal = self.v.preparar()
            assert self.v.flotante is not None
            for raiz in (principal, self.v.flotante):
                self.esperar_a(lambda r=raiz: self.valor(self.pieza(r, "CajaDuelo"), "datos"))
                caja = self.pieza(raiz, "CajaDuelo")
                caja.setParentItem(raiz.contentItem())
                raiz.show()  # escondida, las filas no se colocan
                for ancho in (260, 320, 368, 900):
                    caja.setWidth(ancho)
                    self.esperar(30)
                    piezas = [p for p in self.a_la_vista(caja) if isinstance(p.property("text"), str)]
                    rival = next(p for p in piezas if p.property("text") == "Renata Glasc")
                    cifra = next(p for p in piezas if p.property("text").endswith("%"))
                    r, c = (p.mapRectToItem(caja, p.boundingRect()) for p in (rival, cifra))
                    self.assertFalse(r.intersects(c), ancho)
                    self.assertLessEqual(rival.mapToItem(caja, QPointF(rival.width(), 0)).x(), ancho)

    def test_el_overlay_no_corta_nada(self):
        """Lo de «Antes de empezar» que no cabe entero no sale, y fuera de la Grieta caben más de cinco por lado."""
        import types

        estado = self.app.estado
        largo = "Una nota de las largas, con varias frases seguidas. " * 4
        nota = {"campeon": "Jayce", "rival": False, "texto": largo}

        def con(notas=None, por_lado=5):
            e = estado()
            p = e["panel"]
            equipos = {lado: (filas * 4)[:por_lado] for lado, filas in p["equipos"].items()}
            basico = {"completo": False, "lados": None, "duelo": None} if por_lado > 5 else {}
            return {**e, "panel": {**p, **basico, "equipos": equipos, "notas": notas if notas is not None else p["notas"]}}

        self.v.preparar()
        ov, puente = self.v.flotante, self.v.puente
        assert ov is not None and puente is not None
        poner = types.SimpleNamespace(estado=lambda contar=True: con())
        with mock.patch.object(self.app, "estado", lambda contar=True: poner.estado()):
            for notas in ([], [nota], [nota, nota], [dict(nota, texto=largo * 5)]):
                poner.estado = lambda n=notas: con(n)
                puente.refrescar()
                self.esperar(200)
                caja = next(p for p in self.a_la_vista(ov.contentItem()) if p.property("titulo") == "Antes de empezar")
                dentro = [p for p in self.a_la_vista(caja) if isinstance(p.property("text"), str) and p.property("text")]
                self.assertGreater(len(dentro), 1, notas)
                for p in dentro:
                    fin = p.mapRectToItem(caja, p.boundingRect()).bottom() - (p.property("bottomPadding") or 0)
                    self.assertLessEqual(fin, caja.height() - 12, p.property("text"))
            for n in (5, 8, 9, 16):
                poner.estado = lambda k=n: con(por_lado=k)
                puente.refrescar()
                self.esperar(200)
                piezas = self.a_la_vista(ov.contentItem())
                filas = [p for p in piezas if p.metaObject().className().startswith("FilaOv")]
                self.assertEqual(len(filas), 2 * n)
                equipo = next(p for p in piezas if p.metaObject().className().startswith("EquipoOv"))
                self.assertLessEqual(max(p.mapToItem(equipo, 0, 0).y() + p.height() for p in filas[:n]), equipo.height())
        self.assertEqual(self.avisos, [])

    def test_en_una_pantalla_pequena_el_overlay_se_encoge(self):
        self.v.preparar()
        ov = self.v.flotante
        assert ov is not None
        ov.resize(944, 512)
        self.esperar(50)
        self.assertAlmostEqual(ov.property("escala"), 0.8)
        fondo = ov.contentItem().childItems()[0]
        self.assertEqual((fondo.width() * fondo.scale(), fondo.height() * fondo.scale()), (944, 512))

    def test_una_revision_que_falla_no_se_guarda_como_revision(self):
        from PySide6.QtCore import Q_ARG, QMetaObject

        self.app.elegir_escena("inicio")
        principal = self.v.preparar()
        principal.setProperty("vista", "revisiones")
        hoja = self.pieza(principal, "Revisiones")
        self.esperar_a(lambda: self.valor(hoja, "revision"))
        rid = self.app.revisiones()["lista"][1]["id"]
        for falla in (mock.Mock(side_effect=OSError("disco")), mock.Mock(return_value=None)):
            with registro_de("deepprep.nativa.puente"), mock.patch.object(self.app, "revision", falla):
                QMetaObject.invokeMethod(hoja, "elegir", Q_ARG("QVariant", rid))
                self.esperar_a(lambda: hoja.property("errorRevision"))
            self.assertIsNone(self.valor(hoja, "revision"))
            self.assertIn(hoja.property("errorRevision"), self.textos(hoja))
            QMetaObject.invokeMethod(hoja, "elegir", Q_ARG("QVariant", rid))
            self.esperar_a(lambda: self.valor(hoja, "revision"))
            self.assertEqual(hoja.property("errorRevision"), "")
        self.assertEqual(self.avisos, [])

    def test_los_relojes_solo_andan_si_se_ven(self):
        from PySide6.QtCore import QObject

        def andando(ventana):
            return [t for t in ventana.findChildren(QObject) if t.property("interval") == 1000 and t.property("running")]

        self.app.elegir_escena("juego")
        principal, ov, puente = self.v.preparar(), self.v.flotante, self.v.puente
        assert puente is not None
        self.esperar_a(lambda: puente.property("inicioPartida") > 0)
        self.assertEqual((andando(principal), andando(ov)), ([], []))  # las dos ventanas, escondidas
        principal.show()
        self.esperar_a(lambda: len(andando(principal)) == 1)
        principal.setProperty("vista", "ajustes")
        self.esperar(100)
        self.assertEqual((andando(principal), andando(ov)), ([], []))

    def test_con_el_teclado_se_llega_a_los_campeones_y_a_sus_rivales(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        hoja = self.abrir_campeones()
        ventana = self.v.principal
        assert ventana is not None
        ventana.resize(1500, 950)
        ventana.show()
        ventana.requestActivate()
        self.esperar_a(ventana.isActive)
        nombres = [f["nombre"] for f in self.valor(hoja, "filas")]
        propios = {c["nombre"] for c in self.valor(hoja, "pool")["pool"]}
        elegido = next(n for n in nombres[2:] if n not in propios)
        vistos: list[str] = []
        while "Ver los 23" not in vistos:
            self.assertLess(len(vistos), 60)
            QTest.keyClick(ventana, Qt.Key.Key_Tab)
            self.esperar(10)
            foco = ventana.activeFocusItem()
            vistos.append((self.textos(foco.parentItem()) or [""])[0])
            if vistos[-1] in nombres:  # y se ve: la hoja baja sola
                y = foco.mapToItem(hoja, 0, 0).y()
                self.assertTrue(0 <= y <= hoja.height() - foco.height(), vistos[-1])
                if vistos[-1] == elegido:
                    QTest.keyClick(ventana, Qt.Key.Key_Return)
                    self.esperar_a(lambda: ((self.valor(hoja, "duelo") or {}).get("duelo") or {}).get("b") == elegido)
        for esperado in ("Diana", "Peores", nombres[0], nombres[19]):
            self.assertIn(esperado, vistos)
        self.assertEqual(self.avisos, [])

    def test_los_filtros_de_las_revisiones(self):
        principal = self.v.preparar()
        principal.setProperty("vista", "revisiones")
        hoja = self.pieza(principal, "Revisiones")

        def ver(propiedad: str):
            return [x["id"] for x in self.valor(hoja, propiedad)]

        self.esperar_a(lambda: hoja.property("elegida"))
        diana, yi = (x["id"] for x in self.app.revisiones()["lista"])
        self.assertEqual((ver("filtradas"), set(ver("puntosMuertes"))), ([diana, yi], {diana, yi}))
        hoja.setProperty("deResultado", "v")
        self.assertEqual((ver("filtradas"), set(ver("puntosMuertes"))), ([yi], {yi}))
        self.assertEqual(hoja.property("elegida"), yi)  # la que estaba abierta ya no pasa el filtro
        hoja.setProperty("deCampeon", "Diana")
        self.assertEqual(ver("filtradas"), [])
        self.esperar()
        self.assertEqual(self.avisos, [])

    def test_el_objetivo_se_pone_y_se_deja_desde_revisiones(self):
        from PySide6.QtCore import QMetaObject
        from PySide6.QtQuick import QQuickItem

        def botones(item: QQuickItem, texto: str) -> list[QQuickItem]:
            suyo = [item] if item.property("texto") == texto and item.isVisible() else []
            return suyo + [b for x in item.childItems() for b in botones(x, texto)]

        def pulsar(texto: str) -> None:
            QMetaObject.invokeMethod(botones(principal.contentItem(), texto)[0], "pulsar")

        principal = self.v.preparar()
        principal.setProperty("vista", "revisiones")
        # Con los centinelas ya de objetivo, solo queda el botón del dragón.
        self.esperar_a(lambda: len(botones(principal.contentItem(), "Usar como objetivo")) == 1)
        pulsar("Dejarlo")
        self.esperar_a(lambda: len(botones(principal.contentItem(), "Usar como objetivo")) == 2)
        self.assertEqual(botones(principal.contentItem(), "Dejarlo"), [])
        pulsar("Usar como objetivo")
        self.esperar_a(lambda: len(botones(principal.contentItem(), "Dejarlo")) == 1)
        self.assertIsNotNone(self.app.revisiones()["progreso"]["objetivo"])
        self.assertEqual(self.avisos, [])

    def test_el_interruptor_de_grabar_se_guarda_y_ensena_lo_guardado(self):
        """Apagarlo se guarda sin «Guardar cambios», y al volver a la pestaña se ve el valor de verdad."""
        from PySide6.QtCore import QCoreApplication, QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtQuick import QQuickItem

        def buscar(item):
            if item.property("texto") == "Grabar cada partida en la Grieta":
                return item
            return next((x for x in map(buscar, item.childItems()) if x is not None), None)

        self.app.cfg["grabar"] = True
        principal = self.v.preparar()
        principal.setProperty("vista", "ajustes")
        self.esperar_a(lambda: buscar(principal.contentItem()) is not None)
        interruptor = buscar(principal.contentItem())
        assert isinstance(interruptor, QQuickItem)
        self.esperar_a(lambda: interruptor.property("activo"))
        # Pulsándolo, no emitiendo cambiado: el fallo estaba en lo que hacía el interruptor con la pulsación.
        espacio = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
        QCoreApplication.sendEvent(interruptor, espacio)
        self.esperar_a(lambda: not self.app.cfg["grabar"])
        self.assertFalse(interruptor.property("activo"))
        self.esperar()  # que llegue la respuesta de guardar antes de cambiar el valor por fuera
        self.app.cfg["grabar"] = True
        principal.setProperty("vista", "partida")
        self.esperar(100)
        principal.setProperty("vista", "ajustes")
        self.esperar_a(lambda: interruptor.property("activo"))
        self.assertEqual(self.avisos, [])

    def test_el_aviso_de_riot_siempre_a_la_vista_en_ajustes(self):
        """El texto obligatorio, palabra por palabra, y entero dentro de la ventana más pequeña sin desplazarse."""
        from PySide6.QtCore import QPointF

        oficial = (
            "Deep Prep isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone "
            "officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties "
            "are trademarks or registered trademarks of Riot Games, Inc."
        )

        def buscar(item):
            if item.property("text") == oficial and item.isVisible():
                return item
            return next((x for x in map(buscar, item.childItems()) if x is not None), None)

        principal = self.v.preparar()
        principal.resize(principal.minimumWidth(), principal.minimumHeight())
        principal.setProperty("vista", "ajustes")
        raiz = principal.contentItem()
        self.esperar_a(lambda: buscar(raiz) is not None)
        self.esperar(100)
        aviso = buscar(raiz)
        assert aviso is not None
        self.assertFalse(aviso.property("truncated"))
        self.assertLessEqual(aviso.property("contentWidth"), aviso.width())
        fin = aviso.mapToItem(raiz, QPointF(aviso.width(), aviso.height()))
        self.assertLessEqual(fin.x(), principal.width())
        self.assertLessEqual(fin.y(), principal.height())
        self.assertEqual(self.avisos, [])

    def test_cerrar_solo_esconde_y_el_acceso_directo_la_vuelve_a_ensenar(self):
        self.v.preparar()
        self.assertFalse(self.v.cerrar())
        self.assertIsNotNone(self.v.oculta_desde)
        self.v.mostrar_principal()
        self.assertIsNone(self.v.oculta_desde)
        self.v.saliendo = True
        self.assertTrue(self.v.cerrar())

    def test_en_la_demo_cerrar_es_salir(self):
        from deepprep.nativa.ventanas import VentanasQt

        v = VentanasQt(self.app, demo=True)
        self.addCleanup(self.parar, v)
        v.preparar()
        self.assertTrue(v.cerrar())
        self.assertTrue(v.saliendo)

    def test_el_overlay_se_puede_encender_despues(self):
        self.app.cfg["overlay"] = False
        self.v.preparar()
        self.assertIsNotNone(self.v.flotante)  # escondida: la enseña overlay.Controlador si se enciende en Ajustes

    def test_la_ventana_del_overlay(self):
        from deepprep.nativa.ventanas import ALTO_OVERLAY, ANCHO_OVERLAY, VentanaQt

        self.v.preparar()
        flotante = self.v.flotante
        assert flotante is not None
        w = VentanaQt(flotante, ANCHO_OVERLAY, ALTO_OVERLAY, 0.5)
        with mock.patch("deepprep.overlay.rect_del_juego", return_value=(0, 0, 1920, 1080)):
            w.mostrar()
            self.esperar(100)
        self.assertTrue(flotante.isVisible())
        self.assertAlmostEqual(flotante.opacity(), 0.5, places=2)
        self.assertEqual((flotante.width(), flotante.height()), (ANCHO_OVERLAY, ALTO_OVERLAY))
        w.opacidad(0.0)  # nunca del todo invisible: como mínimo, 60/255 (la de la ventana de Win32 de la 2.0)
        w.ocultar()
        self.esperar(100)
        self.assertFalse(flotante.isVisible())
        self.assertAlmostEqual(flotante.opacity(), 60 / 255, places=2)

    def test_el_overlay_y_la_ventana_caben_en_la_pantalla(self):
        from deepprep.nativa.ventanas import ALTO_OVERLAY, ANCHO_OVERLAY, ajustar_a_la_pantalla, sitio_del_overlay

        def sitio(x: float, y: float, w: float, h: float):
            return sitio_del_overlay(x, y, w, h, ANCHO_OVERLAY, ALTO_OVERLAY)

        self.assertEqual(sitio(0, 0, 1920, 1080), (370, 75, 1180, 640))  # como siempre
        # 1366x768 al 125 %, 1080p al 175 % y una ventana de 1024x768 en otra parte.
        for x, y, w, h in ((0, 0, 1092.8, 614.4), (0, 0, 1097.1, 617.1), (300, 200, 1024, 768)):
            ox, oy, ancho, alto = sitio(x, y, w, h)
            self.assertTrue(x <= ox and y <= oy and ox + ancho <= x + w and oy + alto <= y + h, (w, h))
            self.assertAlmostEqual(ancho / alto, ANCHO_OVERLAY / ALTO_OVERLAY, delta=0.01)
        principal = self.v.preparar()
        for hay, minimo, queda in (
            ((1920, 1032), (1100, 700), (1500, 950)),
            ((1366, 728), (1100, 700), (1366, 728)),
            ((1093, 566), (1093, 566), (1093, 566)),
        ):
            principal.resize(1500, 950)
            ajustar_a_la_pantalla(principal, *hay)
            self.assertEqual((principal.minimumWidth(), principal.minimumHeight()), minimo)
            self.assertEqual((principal.width(), principal.height()), queda)

    def test_copiar_el_nombre_al_portapapeles(self):
        from PySide6.QtGui import QGuiApplication

        self.v.preparar()
        assert self.v.puente is not None
        self.v.puente.copiar("Driftmark#DEMO")
        self.assertEqual(QGuiApplication.clipboard().text(), "Driftmark#DEMO")

    def test_los_avisos_de_qt_van_al_registro(self):
        from PySide6.QtCore import QMessageLogContext, QtMsgType

        from deepprep.nativa.ventanas import al_registro

        with self.assertLogs("deepprep.nativa.ventanas", "WARNING") as registro:
            al_registro(QtMsgType.QtWarningMsg, QMessageLogContext(), "Falta algo")
            al_registro(QtMsgType.QtCriticalMsg, QMessageLogContext(), "Se rompió algo")
            al_registro(QtMsgType.QtDebugMsg, QMessageLogContext(), "nada")
        self.assertEqual(
            registro.output,
            ["WARNING:deepprep.nativa.ventanas:Qt: Falta algo", "ERROR:deepprep.nativa.ventanas:Qt: Se rompió algo"],
        )

    @unittest.skipUnless(grabacion.buscar_ffmpeg(), "sin ffmpeg para hacer los vídeos de prueba")
    def test_el_reproductor_salta_el_hueco_entre_series_y_para_al_final(self):
        import subprocess

        from PySide6.QtCore import Q_ARG, QMetaObject, QObject

        ffmpeg = grabacion.buscar_ffmpeg()
        assert ffmpeg is not None
        carpeta = tempfile.TemporaryDirectory(prefix="deepprep-video-", ignore_cleanup_errors=True)
        self.addCleanup(carpeta.cleanup)
        piezas = []
        for n, desde in ((1, -1.0), (2, 4.0)):  # dos series de 3 s; entre una y otra, un hueco de 2 s
            ruta = Path(carpeta.name) / f"r{n:02d}_seg_000.mkv"
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=size=320x180:rate=30",
                    "-t",
                    "3",
                    "-c:v",
                    "libx264",
                    "-g",
                    "30",
                    "-pix_fmt",
                    "yuv420p",
                    str(ruta),
                ],
                check=True,
            )
            piezas.append({"ruta": str(ruta), "desde": desde, "dur": 3.0})
        d = vistas.reproductor(
            {
                "ok": True,
                "nombre": "2026-12-04_partida1",
                "empieza": 0,
                "piezas": piezas,
                "reloj": True,
                "muertes": [{"s": 0.5, "t": "0:00", "asesino": "Zed", "donde": "en mid"}],
                "objetivos": [],
                "revision": None,
            }
        )
        principal = self.v.preparar()
        rep = principal.findChild(QObject, "reproductor")
        assert rep is not None

        def llamar(funcion, *args):
            QMetaObject.invokeMethod(rep, funcion, *[Q_ARG("QVariant", a) for a in args])

        def hasta(condicion, ms=8000):
            """Espera a que se cumpla (con cobertura o en un PC cargado, el vídeo tarda más en arrancar)."""
            from PySide6.QtTest import QTest

            for _ in range(ms // 50):
                if condicion():
                    return True
                QTest.qWait(50)
            return condicion()

        self.addCleanup(llamar, "soltar")  # el vídeo, suelto antes de borrar su carpeta
        llamar("abrir", d, 0.0)
        self.assertTrue(rep.property("abierto") and rep.property("enMarcha"))
        self.assertTrue(hasta(lambda: rep.property("t") > 0.2))
        # Se acaba la serie 1 (a los 2 s): sigue en la 2, sin el hueco.
        self.assertTrue(hasta(lambda: rep.property("pieza") == 1 and rep.property("t") >= 4.0))
        llamar("ir", 3.0, True)  # en el hueco: al principio de la serie 2
        self.assertGreaterEqual(rep.property("t"), 4.0)
        # Y al final de la partida, parado.
        self.assertTrue(hasta(lambda: not rep.property("enMarcha")))
        self.assertAlmostEqual(rep.property("t"), 7.0, delta=0.2)
        llamar("ir", 4.2, True)  # ya acabado, otra vez en el mismo trozo: se vuelve a cargar y sigue
        self.assertTrue(hasta(lambda: rep.property("enMarcha") and rep.property("t") > 4.3))
        # Empieza una partida (de la selección a la pantalla de carga): el vídeo se para.
        assert self.v.puente is not None
        for escena in ("seleccion", "carga"):
            self.app.elegir_escena(escena)
            self.v.puente.refrescar()
            self.esperar(100)
        self.assertTrue(hasta(lambda: not rep.property("enMarcha")))
        self.assertLess(rep.property("t"), 6.5)
        llamar("soltar")
        self.assertFalse(rep.property("abierto"))
        self.assertEqual(self.avisos, [])

    def test_la_respuesta_llega_a_la_funcion_de_qml(self):
        from PySide6.QtQml import QJSValue

        self.v.preparar()
        motor = self.v.motor
        assert motor is not None and self.v.puente is not None
        motor.globalObject().setProperty("recibido", QJSValue(""))
        cb: QJSValue = motor.evaluate("(function (r) { recibido = r.resumen; })")  # type: ignore[assignment]
        self.v.puente.llamar("revisiones", [], cb)
        self.esperar(800)
        self.assertEqual(motor.globalObject().property("recibido").toString(), "1V 1D")
        self.v.puente.llamar("noExiste", [], cb)  # lo que no está en la lista no se hace (y no rompe nada)


class DemoSinTusDatos(unittest.TestCase):
    def test_la_demo_no_es_tu_carpeta(self):
        # Las pruebas de la interfaz usan AppDemo con carpetas temporales, nunca la de tus datos.
        self.assertNotEqual(demo(self).carpeta, config.DATOS)
        self.assertEqual(copy.deepcopy(leer("panel.json"))["cola"], "Clasificatoria solo/dúo")


if __name__ == "__main__":
    unittest.main()
