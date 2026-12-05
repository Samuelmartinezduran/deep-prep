"""Pruebas de las partidas grabadas: la lista, lo que ocupan, el reloj de la partida en el vídeo y borrar su vídeo."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deepprep import config
from deepprep import grabacion as g
from deepprep import grabaciones as gs
from deepprep.ajustes import _max_gb, _Rechazo

TROZO = 1000  # bytes de un trozo entero de mentira (5 minutos)


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.en_curso: Path | None = None
        self.g = gs.Grabaciones(self.base, en_curso=lambda: self.en_curso, ffmpeg=lambda: None)

    def partida(self, nombre, series=None, rev=None):
        """Una partida grabada. series: {serie: (cuándo empezó, nº de trozos, bytes del último)}."""
        c = self.base / nombre
        c.mkdir()
        for n, (empieza, cuantos, ultimo) in (series or {1: (1000.0, 2, TROZO // 2)}).items():
            for k in range(cuantos):
                (c / f"r{n:02d}_seg_{k:03d}.mkv").write_bytes(b"x" * (ultimo if k == cuantos - 1 else TROZO))
            g.apuntar_serie(c, n, empieza)
        if rev:
            (c / gs.REVISION).write_text(json.dumps(rev), encoding="utf-8")
        return c


REV = {
    "id": "EUW1_1",
    "campeon": "Diana",
    "gana": True,
    "kda": [7, 2, 9],
    "duracion": "31:20",
    "icono": "/ddragon/img/champion/Diana.png",
    "fecha": 1_700_000_000_000,
    # Muere a los 3:16: en el vídeo, en el primer trozo a los 3:28 (la grabación empezó 12 s antes del 0:00).
    "muertes": [
        {"t": "3:16", "ms": 196_264, "asesino": "Zed", "donde": "en mid", "video": {"archivo": "r01_seg_000.mkv", "en": "3:28"}}
    ],
    "objetivos": [{"t": "6:05", "nombre": "Dragón infernal", "tuyo": False}],
}


class ElRelojDeLaPartida(unittest.TestCase):
    def test_guardado_en_la_revision(self):
        self.assertEqual(gs.desfase_de({"desfase": {"1": 12, "2": -600}}, {}), {1: 12.0, 2: -600.0})

    def test_de_antes_sale_de_tus_muertes(self):
        # 3:16 de partida = 3:28 del trozo 0: 12 s de grabación antes del 0:00.
        self.assertEqual(gs.desfase_de(REV, {1: 1000.0}), {1: 12})
        # Si murió en la serie 2 (trozo 1, 0:20 dentro: 320 s de esa serie a los 13:00 de partida)...
        rev = {"muertes": [{"ms": 780_000, "video": {"archivo": "r02_seg_001.mkv", "en": "0:20"}}]}
        # ...la serie 2 empezó a los 7:40 de partida, y la 1, que empezó 470 s antes, 10 s antes del 0:00.
        self.assertEqual(gs.desfase_de(rev, {1: 1000.0, 2: 1470.0}), {1: 10, 2: -460})

    def test_sin_muertes_ni_desfase_no_se_sabe(self):
        self.assertIsNone(gs.desfase_de({"muertes": []}, {1: 1000.0}))
        self.assertIsNone(gs.desfase_de({"muertes": [{"ms": 1000, "video": None}]}, {1: 1000.0}))

    def test_las_revisiones_nuevas_lo_guardan(self):
        from deepprep import revisiones

        with mock.patch.object(revisiones, "inicio_de_series", return_value={1: 1000.0, 2: 1630.0}):
            self.assertEqual(revisiones.desfase(Path("x"), 1_030_000), {1: 30, 2: -600})


class Trozos(ConCarpeta):
    def test_en_el_reloj_de_la_partida_con_el_hueco_entre_series(self):
        # Serie 1: dos trozos (5 min y la mitad del último); serie 2, a los 10:00 de partida, un trozo entero.
        c = self.partida("2026-12-04_partida4", {1: (1000.0, 2, TROZO // 2), 2: (1630.0, 1, TROZO)})
        piezas, reloj = gs.piezas(c, {1: 30, 2: -600}, None)
        self.assertTrue(reloj)
        # Sin ffmpeg, lo que dura el último trozo de cada serie sale de lo que ocupa (la mitad: 150 s).
        self.assertEqual(
            [(Path(p["ruta"]).name, p["desde"], p["dur"]) for p in piezas],
            [("r01_seg_000.mkv", -30, 300), ("r01_seg_001.mkv", 270, 150), ("r02_seg_000.mkv", 600, 300)],
        )

    def test_sin_reloj_en_segundos_desde_que_empezo_a_grabar(self):
        c = self.partida("2026-12-04_partida4", {1: (1000.0, 1, TROZO), 2: (1630.0, 1, TROZO)})
        piezas, reloj = gs.piezas(c, None, None)
        self.assertFalse(reloj)
        self.assertEqual([p["desde"] for p in piezas], [0, 630])
        # Un desfase sin una de las series tampoco vale: todo en tiempo del vídeo.
        self.assertFalse(gs.piezas(c, {1: 30}, None)[1])

    def test_lo_que_dura_el_ultimo_trozo_lo_dice_ffmpeg_una_vez(self):
        c = self.partida("2026-12-04_partida1", {1: (1000.0, 2, 10)})
        respuesta = mock.Mock(stderr=b"  Duration: 00:02:26.43, start: 0.000000, bitrate: 8642 kb/s")
        with mock.patch("subprocess.run", return_value=respuesta) as run:
            self.assertEqual(gs.piezas(c, None, "ffmpeg")[0][-1]["dur"], 146.43)
            self.assertEqual(gs.piezas(c, None, "ffmpeg")[0][-1]["dur"], 146.43)
        self.assertEqual(run.call_count, 1)


class LaLista(ConCarpeta):
    def test_lo_que_ocupan_y_cuales_tienen_video(self):
        self.partida("2026-12-03_partida1", rev=REV)
        sin_video = self.base / "2026-12-02_partida1"
        (sin_video / "muertes").mkdir(parents=True)
        (sin_video / "muertes" / "01_3-16.mp4").write_bytes(b"x" * 300)
        uso = self.g.uso()
        self.assertEqual((uso["partidas"], uso["con_video"], uso["video"]), (2, 1, TROZO + TROZO // 2))
        self.assertGreater(uso["total"], uso["video"] + 300)  # más la revisión y series.json

    def test_la_mas_nueva_arriba_con_su_revision_y_la_que_se_graba_sin_ver(self):
        self.partida("2026-12-03_partida1", rev=REV)
        self.en_curso = self.partida("2026-12-04_partida1")
        lista = self.g.lista()["lista"]
        self.assertEqual([x["nombre"] for x in lista], ["2026-12-04_partida1", "2026-12-03_partida1"])
        self.assertTrue(lista[0]["grabando"])
        self.assertEqual(lista[1]["revision"]["campeon"], "Diana")
        self.assertEqual((lista[1]["video_s"], lista[1]["empieza"]), (450, 1000.0))
        self.assertEqual(self.g.reproduccion("2026-12-04_partida1")["ok"], False)  # se está grabando
        self.assertEqual(self.g.borrar_video("2026-12-04_partida1")["ok"], False)


class VerYBorrar(ConCarpeta):
    def test_la_partida_entera_con_tus_muertes_y_los_objetivos(self):
        self.partida("2026-12-03_partida1", rev=REV)
        v = self.g.reproduccion("2026-12-03_partida1")
        self.assertTrue(v["ok"] and v["reloj"])
        self.assertEqual([p["desde"] for p in v["piezas"]], [-12, 288])
        self.assertEqual(v["muertes"], [{"s": 196.264, "t": "3:16", "asesino": "Zed", "donde": "en mid"}])
        self.assertEqual(v["objetivos"], [{"s": 365, "t": "6:05", "nombre": "Dragón infernal", "tuyo": False}])

    def test_sin_revision_en_tiempo_del_video_y_sin_marcas(self):
        self.partida("2026-12-04_partida1")
        v = self.g.reproduccion("2026-12-04_partida1")
        self.assertEqual((v["reloj"], v["muertes"], v["revision"]), (False, [], None))

    def test_solo_carpetas_de_partidas_de_esta_base(self):
        for nombre in ("..", "../2026-12-04_partida1", "C:/Windows", "2026-12-04_prueba", "no-existe", "2026-12-05_partida1"):
            self.assertIsNone(self.g.carpeta(nombre), nombre)
            self.assertFalse(self.g.borrar_video(nombre)["ok"])
            self.assertFalse(self.g.reproduccion(nombre)["ok"])

    def test_borrar_el_video_deja_la_revision_y_los_clips(self):
        c = self.partida("2026-12-03_partida1", rev=REV)
        (c / "muertes").mkdir()
        (c / "muertes" / "01_3-16.mp4").write_bytes(b"x")
        self.assertEqual(self.g.borrar_video(c.name), {"ok": True})
        self.assertEqual(g.trozos(c), [])
        self.assertTrue((c / gs.REVISION).is_file() and (c / "muertes" / "01_3-16.mp4").is_file())
        self.assertEqual(self.g.lista()["lista"], [])
        self.assertFalse(self.g.reproduccion(c.name)["ok"])

    def test_la_revision_dice_si_su_grabacion_tiene_video(self):
        c = self.partida("2026-12-03_partida1", rev=REV)
        self.assertEqual(self.g.de_revision({"carpeta": str(c)}), c.name)
        self.assertEqual(self.g.de_revision({"carpeta": ""}), "")
        self.assertEqual(self.g.de_revision({"carpeta": str(self.base / "otra" / c.name)}), "")  # de otra carpeta
        self.en_curso = c
        self.assertEqual(self.g.de_revision({"carpeta": str(c)}), "")


class ElTope(unittest.TestCase):
    def test_de_5_gb_en_adelante(self):
        self.assertEqual(_max_gb("30"), 30)
        self.assertEqual(_max_gb("7,5"), 7)
        for malo in ("0", "", "4", "inf", "-inf", "nan", "1e400"):
            with self.assertRaises(_Rechazo):
                _max_gb(malo)

    def test_las_configuraciones_sin_tope_pasan_al_de_fabrica(self):
        defecto = config.POR_DEFECTO["grabacion_max_gb"]
        casos: list[tuple[object, object]] = [(0, defecto), (None, defecto), ("x", defecto), (2, defecto), (30, 30)]
        casos += [(float("nan"), defecto), ("NaN", defecto), (float("inf"), defecto), ("Infinity", defecto)]
        for valor, queda in casos:
            self.assertEqual(config.normalizar({"grabacion_max_gb": valor})["grabacion_max_gb"], queda, valor)


if __name__ == "__main__":
    unittest.main()
