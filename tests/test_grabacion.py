"""Pruebas del grabador integrado (lo que no necesita juego ni pantalla)."""

import gc
import json
import msvcrt
import os
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest import mock

from deepprep import grabacion as g
from deepprep import recolector as rec
from deepprep import revisiones
from deepprep.base_duelos import BaseDuelos
from tests import registro_de


class ProcesoDeGrabacion(unittest.TestCase):
    """El proceso que graba (deepprep --grabar), con ffmpeg de mentira: cuándo relanza ffmpeg y cuándo lo deja."""

    def grabar(self, duraciones):
        series: list[int] = []

        def serie(orden, carpeta, arranque, log, seguir):
            series.append(arranque)
            return duraciones[len(series) - 1] if len(series) <= len(duraciones) else 1.0

        with tempfile.TemporaryDirectory() as d:
            for parche in (
                mock.patch.object(g, "RUTA_LOG", Path(d) / "grabacion.log"),
                mock.patch.object(g, "carpeta_base", return_value=Path(d) / "LoL-coach"),
                mock.patch.object(g, "buscar_ffmpeg", return_value="ffmpeg.exe"),
                mock.patch.object(g, "elegir_codificador", return_value=("procesador", g.CPU)),
                mock.patch.object(g, "salida_del_juego", return_value=0),
                mock.patch.object(g, "_grabar_serie", side_effect=serie),
            ):
                self.enterContext(parche)
            g._grabar({}, espera_min=5, max_min=100, prueba_seg=3600)
            return series, (Path(d) / "grabacion.log").read_text(encoding="utf-8")

    def test_si_ffmpeg_se_corta_nada_mas_arrancar_lo_deja(self):
        series, log = self.grabar([1.0] * 10)
        self.assertEqual(series, [1, 2, 3, 4, 5])
        self.assertIn("5 veces seguidas; esta partida no se graba", log)
        self.assertIn("TERMINADO", log)

    def test_un_corte_a_media_partida_no_cuenta(self):
        # Una serie larga (p. ej. hasta que cambió la resolución) vuelve a contar desde cero.
        series, log = self.grabar([1.0, 1.0, 1.0, 1.0, 600.0, 1.0, 1.0, 1.0, 1.0, 1.0])
        self.assertEqual(len(series), 10)
        self.assertIn("GRABANDO en", log)


class Limpieza(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)

    def partida(self, nombre, video=1024, clips=0):
        """Una partida grabada: su vídeo (un trozo de video bytes), su revisión y, si clips, un clip de ese tamaño."""
        c = self.base / nombre
        c.mkdir()
        if video:
            (c / "r01_seg_000.mkv").write_bytes(b"x" * video)
        (c / "revision.json").write_text('{"id": "EUW1_1"}', encoding="utf-8")
        if clips:
            (c / "muertes").mkdir()
            (c / "muertes" / "01_3-16.mp4").write_bytes(b"x" * clips)
        return c

    def test_primero_el_video_de_las_mas_viejas_y_se_quedan_la_revision_y_los_clips(self):
        viejas = [self.partida(f"2026-10-0{i}_partida1", clips=10) for i in (1, 2, 3)]
        anterior, actual = self.partida("2026-10-04_partida1"), self.partida("2026-10-04_partida2")
        otra = self.base / "mis cosas"
        otra.mkdir()  # lo que no es una partida grabada no se toca
        # 5 partidas de 1 KB (más la revisión y los clips): con 3,2 KB de tope, fuera el vídeo de las dos más viejas.
        hecho = g.limpiar(self.base, 3.2 * 1024 / 1024**3, actual=actual)
        self.assertEqual(hecho, ["2026-10-01_partida1 (el vídeo)", "2026-10-02_partida1 (el vídeo)"])
        for c in viejas[:2]:
            self.assertEqual(g.trozos(c), [])
            self.assertTrue((c / "revision.json").is_file() and (c / "muertes" / "01_3-16.mp4").is_file())
        self.assertEqual(len(g.trozos(viejas[2])), 1)
        self.assertTrue(otra.is_dir() and g.trozos(anterior) and g.trozos(actual))

    def test_si_no_basta_carpetas_enteras_pero_nunca_la_actual_ni_la_anterior(self):
        vieja = self.partida("2026-10-01_partida1", video=0, clips=4096)  # ya sin vídeo, con muchos clips
        anterior, actual = self.partida("2026-10-01_partida2"), self.partida("2026-10-01_partida3")
        self.assertEqual(g.limpiar(self.base, 1 / 1024**3, actual=actual), ["2026-10-01_partida1 (entera)"])
        self.assertFalse(vieja.exists())
        self.assertTrue(g.trozos(anterior) and g.trozos(actual))  # aunque siga sin caber
        self.assertEqual(g.limpiar(self.base, 0), [])  # sin tope (configuraciones de antes de la 2.2), nada

    def test_con_un_tope_que_no_es_un_numero_no_borra_nada(self):
        """Con NaN (un config.json escrito a mano), «ocupa menos que el tope» no se cumplía nunca: se borraba el vídeo de
        todas las partidas viejas."""
        viejas = [self.partida(f"2026-10-01_partida{i}") for i in range(1, 5)]
        for tope in (float("nan"), float("inf")):
            self.assertEqual(g.limpiar(self.base, tope, actual=viejas[-1]), [], tope)
        self.assertTrue(all(g.trozos(c) for c in viejas))

    def test_por_el_nombre_y_no_por_la_fecha_de_la_carpeta(self):
        # El 30/11 se borraron vídeos a mano y todas las carpetas quedaron con la misma fecha: manda el nombre.
        nueva = self.partida("2026-11-30_partida10")
        vieja = self.partida("2026-11-30_partida9")
        self.partida("2026-12-01_partida1")
        os.utime(nueva, (time.time() - 10_000, time.time() - 10_000))
        self.assertEqual([c.name for c in g.partidas_grabadas(self.base)][:2], [vieja.name, nueva.name])
        self.assertEqual(g.limpiar(self.base, 2.5 * 1024 / 1024**3), ["2026-11-30_partida9 (el vídeo)"])

    def test_trozos_en_orden_de_serie_y_trozo(self):
        c = self.partida("2026-10-01_partida1", video=0)
        for n in ("r02_seg_000.mkv", "r01_seg_010.mkv", "r01_seg_002.mkv", "notas.mkv", "r01_seg_001.mp4"):
            (c / n).write_bytes(b"x")
        self.assertEqual([f.name for f in g.trozos(c)], ["r01_seg_002.mkv", "r01_seg_010.mkv", "r02_seg_000.mkv"])
        self.assertEqual(g.trozos(self.base / "no-existe"), [])

    def test_cpu_sin_probar_la_grafica(self):
        self.assertEqual(g.elegir_codificador("ffmpeg-que-no-existe", "cpu"), ("procesador", g.CPU))
        self.assertEqual(g.elegir_codificador("ffmpeg-que-no-existe", "auto"), ("procesador", g.CPU))


class Registro(unittest.TestCase):
    def test_carpeta_del_registro(self):
        with tempfile.TemporaryDirectory() as d:
            original = g.RUTA_LOG
            g.RUTA_LOG = Path(d) / "grabacion.log"
            try:
                g.RUTA_LOG.write_text("GRABANDO en C:\\Videos\\LoL-coach\\2026-10-14_partida2\nPantalla 0\n", encoding="utf-8")
                en_curso = g._carpeta_del_registro(solo_en_curso=True)
                assert en_curso is not None
                self.assertEqual(en_curso.name, "2026-10-14_partida2")
                g.RUTA_LOG.write_text(g.RUTA_LOG.read_text(encoding="utf-8") + "TERMINADO: 30 min\n", encoding="utf-8")
                self.assertIsNone(g._carpeta_del_registro(solo_en_curso=True))
                ultima = g._carpeta_del_registro()
                assert ultima is not None
                self.assertEqual(ultima.name, "2026-10-14_partida2")
            finally:
                g.RUTA_LOG = original


class Cerrojo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.ruta = Path(d.name) / "grabacion.lock"
        self.enterContext(mock.patch.object(g, "RUTA_CERROJO", self.ruta))
        self.grabar = self.enterContext(mock.patch.object(g, "_grabar"))

    def test_si_ya_hay_otro_grabando_no_deja_el_cerrojo_abierto(self):
        with open(self.ruta, "a") as otro:  # el otro proceso de grabación
            msvcrt.locking(otro.fileno(), msvcrt.LK_NBLCK, 1)
            gc.collect()  # lo que hayan dejado otras pruebas no cuenta
            with warnings.catch_warnings(record=True) as avisos:
                warnings.simplefilter("always", ResourceWarning)
                g.grabar({})
                gc.collect()
            msvcrt.locking(otro.fileno(), msvcrt.LK_UNLCK, 1)
        self.grabar.assert_not_called()
        # Sin cerrarlo, Python lo cierra al soltarlo y avisa: «unclosed file <... name='...grabacion.lock'>».
        self.assertEqual([str(a.message) for a in avisos if "grabacion.lock" in str(a.message)], [])
        self.ruta.unlink()  # en Windows no se podría con el archivo aún abierto

    def test_mientras_graba_lo_tiene_cogido_y_al_acabar_lo_suelta(self):
        ocupado = []
        self.grabar.side_effect = lambda *a: ocupado.append(g._cerrojo_ocupado())
        g.grabar({}, prueba_seg=10)
        self.grabar.assert_called_once_with({}, 5, 100, 10)
        self.assertEqual(ocupado, [True])
        self.assertFalse(g._cerrojo_ocupado())
        self.ruta.unlink()

    def test_el_recolector_tampoco_lo_deja_abierto(self):
        ruta = self.ruta.with_name("recolector.lock")
        with mock.patch.object(rec, "RUTA_CERROJO", ruta), mock.patch.object(rec.config, "cargar", dict):
            r = rec.Recolector(BaseDuelos(":memory:"), str, set(), list, regiones=())
            with open(ruta, "a") as otro, registro_de("deepprep.recolector") as registro:
                msvcrt.locking(otro.fileno(), msvcrt.LK_NBLCK, 1)
                self.assertFalse(r.arrancar())
                self.assertIn("Ya hay otro recolector en marcha", registro.getvalue())
                msvcrt.locking(otro.fileno(), msvcrt.LK_UNLCK, 1)
        self.assertIsNone(r._cerrojo)
        ruta.unlink()  # sin un archivo abierto por medio


class Series(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.carpeta = Path(d.name)

    def trozos(self, *nombres):
        for nombre in nombres:
            (self.carpeta / nombre).write_bytes(b"x")

    def test_el_grabador_apunta_cuando_empieza_cada_serie(self):
        self.trozos("r01_seg_000.mkv", "r01_seg_001.mkv", "r02_seg_000.mkv")
        g.apuntar_serie(self.carpeta, 1, 1000.0)
        g.apuntar_serie(self.carpeta, 2, 1612.25)
        self.assertEqual(g.inicio_de_series(self.carpeta), {1: 1000.0, 2: 1612.25})
        self.assertEqual(json.loads((self.carpeta / g.SERIES).read_text(encoding="utf-8")), {"1": 1000.0, "2": 1612.25})

    def test_grabacion_de_antes_sin_series_json(self):
        # Sin series.json vale la fecha de creación del primer trozo de cada serie (lo que se usaba con la serie 1).
        self.trozos("r01_seg_000.mkv", "r01_seg_001.mkv", "r02_seg_000.mkv", "r02_seg_001.mkv", "notas.txt")
        creado = {n: (self.carpeta / f"r0{n}_seg_000.mkv").stat().st_birthtime for n in (1, 2)}
        self.assertEqual(g.inicio_de_series(self.carpeta), creado)

    def test_series_json_roto_o_a_medias(self):
        self.trozos("r01_seg_000.mkv", "r02_seg_000.mkv")
        creado = {n: (self.carpeta / f"r0{n}_seg_000.mkv").stat().st_birthtime for n in (1, 2)}
        series_json = self.carpeta / g.SERIES
        for roto in ('{"1": 1000.0, "2": ', "[]", '{"uno": "ayer"}'):
            series_json.write_text(roto, encoding="utf-8")
            self.assertEqual(g.inicio_de_series(self.carpeta), creado)  # con las fechas de los archivos
        series_json.write_text('{"1": 1000.0}', encoding="utf-8")  # la serie 2 sin apuntar
        self.assertEqual(g.inicio_de_series(self.carpeta), {1: 1000.0, 2: creado[2]})
        series_json.write_text("[]", encoding="utf-8")
        g.apuntar_serie(self.carpeta, 2, 1500.0)  # sobre uno roto se empieza de cero sin fallar
        self.assertEqual(g.inicio_de_series(self.carpeta), {1: creado[1], 2: 1500.0})

    def test_serie_sin_trozos_no_cuenta(self):
        self.trozos("r01_seg_000.mkv")
        g.apuntar_serie(self.carpeta, 1, 1000.0)
        g.apuntar_serie(self.carpeta, 2, 1300.0)  # ffmpeg no llegó a escribir nada
        self.assertEqual(g.inicio_de_series(self.carpeta), {1: 1000.0})
        self.assertEqual(g.inicio_de_series(self.carpeta / "no-existe"), {})

    def test_desfase_de_cada_serie_respecto_a_la_partida(self):
        self.trozos("r01_seg_000.mkv", "r02_seg_000.mkv")
        g.apuntar_serie(self.carpeta, 1, 1000.0)
        g.apuntar_serie(self.carpeta, 2, 1630.0)
        # La partida empezó (0:00) a los 30 s de grabar; la serie 2, a los 10:00 de partida.
        self.assertEqual(revisiones.desfase(self.carpeta, 1_030_000), {1: 30, 2: -600})
        self.assertIsNone(revisiones.desfase(self.carpeta / "no-existe", 1_030_000))
        self.assertIsNone(revisiones.desfase(None, 1_030_000))


if __name__ == "__main__":
    unittest.main()
