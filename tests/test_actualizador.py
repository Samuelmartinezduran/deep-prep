"""Pruebas del actualizador (sin red: GitHub de mentira)."""

import base64
import hashlib
import io
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import actualizador as act
from deepprep import firma
from herramientas import firmar
from tests import registro_de

SEMILLA = bytes(range(32))  # clave de mentira: la de verdad no está en el repositorio


def zip_con_exe():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("DeepPrep/DeepPrep.exe", b"exe")
        z.writestr("DeepPrep/_internal/algo.dll", b"dll")
    return b.getvalue()


class AppFalsa:
    fase: str | None = None
    modo = "previa"
    grabador: Any = None
    revisando = 0
    al_salir: Any = None
    # Solo si la prueba los pone (el actualizador los mira con getattr).
    ventana_visible: Callable[[], bool]
    ultima_consulta: float


class Actualizador(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.parche = mock.patch.object(act, "CARPETA_DESCARGA", Path(self.tmp.name))
        self.parche.start()
        # Las notas de la versión descargada tampoco van a la carpeta de datos de verdad.
        self.parche_notas = mock.patch.object(act, "NOVEDADES", Path(self.tmp.name) / "novedades.json")
        self.parche_notas.start()
        self.parche_vista = mock.patch.object(act, "VISTA", Path(self.tmp.name) / "version_vista.txt")
        self.parche_vista.start()
        for nombre, valor in (
            (act, {"FALLO": Path(self.tmp.name) / "fallo.txt"}),
            (firma, {"CLAVES": (firmar.publica(SEMILLA).hex(),)}),
        ):
            parche = mock.patch.multiple(nombre, **valor)
            parche.start()
            self.addCleanup(parche.stop)

    def tearDown(self):
        self.parche_vista.stop()
        self.parche_notas.stop()
        self.parche.stop()
        self.tmp.cleanup()

    def github(self, tag, datos, huella=None, semilla=SEMILLA, firmada=None):
        """firmada: la versión que dice la firma, si no es la publicada. semilla None: sin archivo de firma."""
        huella = huella or hashlib.sha256(datos).hexdigest()
        rel = {
            "tag_name": tag,
            "assets": [
                {"name": "DeepPrep-9.9.9.zip", "browser_download_url": "zip"},
                {"name": "DeepPrep-9.9.9.zip.sha256", "browser_download_url": "sha"},
            ],
        }
        respuestas = {"zip": datos, "sha": f"{huella}  DeepPrep-9.9.9.zip\n".encode()}
        if semilla:
            rel["assets"].append({"name": "DeepPrep-9.9.9.zip.firma", "browser_download_url": "firma"})
            respuestas["firma"] = base64.b64encode(firmar.firmar(semilla, firma.mensaje_de(firmada or tag, huella)))
        return lambda url, binario=False: respuestas[url] if binario else rel

    def test_versiones(self):
        self.assertGreater(act.version("v1.0.10"), act.version("1.0.9"))
        self.assertEqual(act.version("raro"), (0,))

    def test_descarga_y_deja_lista_la_nueva(self):
        a = act.Actualizador(AppFalsa())
        with mock.patch.object(act, "_get", self.github("v9.9.9", zip_con_exe())):
            self.assertTrue(a.comprobar())
        self.assertEqual((a.estado["nueva"], a.estado["lista"]), ("9.9.9", True))
        assert a._carpeta_nueva is not None
        self.assertTrue((a._carpeta_nueva / "DeepPrep.exe").is_file())

    def test_no_instala_si_la_huella_no_cuadra(self):
        a = act.Actualizador(AppFalsa())
        with (
            mock.patch.object(act, "_get", self.github("v9.9.9", zip_con_exe(), huella="0" * 64)),
            self.assertRaises(RuntimeError),
        ):
            a.comprobar()
        self.assertFalse(a.estado["lista"])

    def test_sin_firma_buena_no_se_instala(self):
        casos: dict[str, tuple[dict[str, Any], str]] = {
            "sin firma": ({"semilla": None}, "no está firmada"),
            "con otra clave": ({"semilla": b"x" * 32}, "no es del autor"),
            "un zip viejo como si fuera nuevo": ({"firmada": "2.0.0"}, "no es del autor"),
        }
        for caso, (cambio, motivo) in casos.items():
            a = act.Actualizador(AppFalsa())
            get = mock.Mock(side_effect=self.github("v9.9.9", zip_con_exe(), **cambio))
            with self.subTest(caso), mock.patch.object(act, "_get", get):
                with self.assertRaisesRegex(RuntimeError, motivo):
                    a.comprobar()
                self.assertNotIn("zip", [c.args[0] for c in get.call_args_list])  # ni se baja
                self.assertFalse(a.estado["lista"])
                self.assertFalse(a.aplicar())

    def test_un_zip_cambiado_no_se_instala(self):
        """La firma y la huella son las buenas, pero el zip es otro."""
        bueno = self.github("v9.9.9", zip_con_exe())
        a = act.Actualizador(AppFalsa())
        with (
            mock.patch.object(act, "_get", lambda url, binario=False: b"otro zip" if url == "zip" else bueno(url, binario)),
            self.assertRaisesRegex(RuntimeError, "no coincide"),
        ):
            a.comprobar()
        self.assertFalse(a.estado["lista"])

    def test_tras_un_fallo_espera_un_dia_salvo_con_el_boton(self):
        a = self.lista(AppFalsa())
        act._apuntar_fallo(OSError("en uso"))
        self.assertFalse(a.puede_instalar())
        with mock.patch.object(act.threading, "Timer"):
            self.assertTrue(a.actualizar_ahora()["ok"])
        hace_dos_dias = time.time() - 2 * 86400
        os.utime(act.FALLO, (hace_dos_dias, hace_dos_dias))
        self.assertTrue(a.puede_instalar())

    def test_misma_version_no_hace_nada(self):
        a = act.Actualizador(AppFalsa())
        with mock.patch.object(act, "_get", self.github(f"v{act.__version__}", b"")):
            self.assertFalse(a.comprobar())

    def test_solo_se_instala_cuando_no_estorba(self):
        app = AppFalsa()
        a = act.Actualizador(app)
        self.assertTrue(a.puede_instalar())
        for cambio in ({"fase": "ChampSelect"}, {"fase": "InProgress", "modo": "juego"}, {"revisando": 1}):
            otra = AppFalsa()
            otra.__dict__.update(cambio)
            self.assertFalse(act.Actualizador(otra).puede_instalar(), cambio)

    def test_no_se_instala_con_la_ventana_a_la_vista(self):
        app = AppFalsa()
        app.ventana_visible = lambda: True
        self.assertFalse(act.Actualizador(app).puede_instalar())
        app.ventana_visible = lambda: False
        self.assertTrue(act.Actualizador(app).puede_instalar())
        # Sin ventana propia (panel en el navegador) cuenta si se ha mirado hace poco.
        sin_ventana = AppFalsa()
        sin_ventana.ultima_consulta = time.time()
        self.assertFalse(act.Actualizador(sin_ventana).puede_instalar())

    def lista(self, app):
        """Un actualizador con la versión 9.9.9 ya descargada."""
        a = act.Actualizador(app)
        with mock.patch.object(act, "_get", self.github("v9.9.9", zip_con_exe())):
            a.comprobar()
        return a

    def test_por_que_no_se_puede_ahora(self):
        casos = {
            "Matchmaking": "en cola",
            "ReadyCheck": "en cola",
            "ChampSelect": "selección",
            "InProgress": "en partida",
            "WaitingForStats": "en partida",
        }
        for fase, texto in casos.items():
            app = AppFalsa()
            app.fase = fase
            self.assertIn(texto, act.Actualizador(app).que_estorba(), fase)
        app = AppFalsa()
        app.revisando = 1
        self.assertIn("revisión", act.Actualizador(app).que_estorba())
        app = AppFalsa()
        app.grabador = mock.Mock(activa=lambda: True)
        self.assertIn("grabación", act.Actualizador(app).que_estorba())
        for libre in (None, "Lobby", "EndOfGame"):
            app = AppFalsa()
            app.fase = libre
            self.assertEqual(act.Actualizador(app).que_estorba(), "", libre)

    def test_actualizar_ahora_sin_version_nueva(self):
        r = act.Actualizador(AppFalsa()).actualizar_ahora()
        self.assertFalse(r["ok"])
        self.assertIn("No hay", r["error"])

    def test_actualizar_ahora_en_partida_no_instala(self):
        app = AppFalsa()
        app.fase, app.modo = "InProgress", "juego"
        a = self.lista(app)
        with mock.patch.object(act.subprocess, "Popen") as popen:
            r = a.actualizar_ahora()
        self.assertEqual(r, {"ok": False, "error": "Ahora no: estás en partida." + act.OTRA_VEZ})
        popen.assert_not_called()

    def test_actualizar_ahora_con_la_ventana_a_la_vista(self):
        # Sola no se instala con la ventana a la vista; con el botón sí, y la nueva se abre a la vista.
        app = AppFalsa()
        app.ventana_visible = lambda: True
        app.al_salir = mock.Mock()
        a = self.lista(app)
        self.assertFalse(a.puede_instalar())
        with mock.patch.object(act.subprocess, "Popen") as popen, mock.patch.object(act.threading, "Timer") as timer:
            self.assertEqual(a.actualizar_ahora(), {"ok": True})
            # El cierre va con un poco de retraso (que la ventana diga «Instalando»): aquí se lanza a mano.
            (espera, funcion), extra = timer.call_args
            self.assertEqual(espera, 0.5)
            funcion(**extra["kwargs"])
        orden = popen.call_args.args[0]
        self.assertEqual(orden[1:3], ["--actualizar", str(act.os.getpid())])
        self.assertEqual(orden[-1], "--mostrar")
        app.al_salir.assert_called_once()

    def test_la_sola_se_abre_escondida(self):
        app = AppFalsa()
        app.al_salir = mock.Mock()
        a = self.lista(app)
        with mock.patch.object(act.subprocess, "Popen") as popen:
            a.aplicar()
        self.assertEqual(popen.call_args.args[0][-1], "--oculta")

    def test_el_boton_y_el_bucle_a_la_vez_instalan_una_vez(self):
        app = AppFalsa()
        app.al_salir = mock.Mock()
        a = self.lista(app)
        with mock.patch.object(act.subprocess, "Popen") as popen:
            a.aplicar(mostrar=True)
            a.aplicar()
        popen.assert_called_once()
        app.al_salir.assert_called_once()

    def test_sabe_cuanto_lleva_encendido_el_pc(self):
        self.assertGreater(act._segundos_encendido(), 0)

    def test_desde_el_codigo_no_se_instala(self):
        self.assertFalse(act.instalar_si_hace_falta())

    def test_no_vuelve_a_bajar_la_que_ya_tiene(self):
        """Con la nueva ya bajada y esperando a poder instalarse, la comprobación de cada 6 horas no la vuelve a bajar
        (ni a descomprimir encima de la que puede estar abriendo «Actualizar ahora»)."""
        a = self.lista(AppFalsa())
        pedidos = []
        github = self.github("v9.9.9", zip_con_exe())

        def contar(url, binario=False):
            pedidos.append(url)
            return github(url, binario)

        with mock.patch.object(act, "_get", contar):
            self.assertFalse(a.comprobar())
        self.assertEqual(len(pedidos), 1)  # solo la lista de versiones
        self.assertTrue(a.estado["lista"])

    def test_si_no_se_puede_abrir_la_nueva_la_app_sigue(self):
        app = AppFalsa()
        app.al_salir = mock.Mock()
        a = self.lista(app)
        with (
            mock.patch.object(act.subprocess, "Popen", side_effect=PermissionError("el antivirus")) as popen,
            registro_de("deepprep.actualizador") as log,
        ):
            self.assertFalse(a.aplicar())
            self.assertFalse(a.aplicar())
        popen.assert_called_once()
        self.assertIn("No se pudo abrir la versión 9.9.9", log.getvalue())
        app.al_salir.assert_not_called()
        self.assertFalse(a.estado["lista"])  # se vuelve a bajar en la siguiente comprobación
        self.assertIn("antivirus", a.estado["error"])
        with mock.patch.object(act, "_get", self.github("v9.9.9", zip_con_exe())):
            self.assertTrue(a.comprobar())
        with mock.patch.object(act.subprocess, "Popen") as popen:
            self.assertTrue(a.aplicar())
        app.al_salir.assert_called_once()

    def test_la_version_de_la_copia_en_marcha(self):
        """Al abrir un zip viejo con una copia en marcha se le pregunta su versión por el canal de control."""
        from deepprep import servidor

        en_marcha = mock.Mock()
        en_marcha.estado.return_value = {"version": {"version": "7.7.7"}}
        srv = servidor.crear(en_marcha, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_address[1]}/"
        with mock.patch.object(act, "_url_de_la_instalada", return_value=url):
            self.assertEqual(act._version_instalada(), "7.7.7")
        en_marcha.estado.assert_called_once_with(contar=False)  # preguntar no cuenta como mirar el panel


class HaArrancado(unittest.TestCase):
    """Lo que hace la versión instalada cuando su ventana ya ha cargado."""

    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.programa, self.descarga, self.fallo = tmp / "DeepPrep", tmp / "actualizacion", tmp / "fallo.txt"
        self.anterior = tmp / "DeepPrep.anterior"
        for carpeta in (self.programa, self.anterior, self.descarga / "nueva"):
            carpeta.mkdir(parents=True)
        self.enterContext(
            mock.patch.multiple(act, CARPETA_PROGRAMA=self.programa, CARPETA_DESCARGA=self.descarga, FALLO=self.fallo)
        )
        self.enterContext(mock.patch.object(act.config, "CONGELADA", True))
        self.argv: list[str] = []
        self.enterContext(
            mock.patch.object(act, "sys", mock.Mock(executable=str(self.programa / "DeepPrep.exe"), argv=self.argv))
        )
        self.a = act.Actualizador(AppFalsa())

    def bucle(self):
        """El hilo del actualizador hasta que va a buscar versiones: lo que limpia antes."""
        with mock.patch.object(self.a, "comprobar", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.a._bucle()

    def test_hasta_que_carga_no_se_borra_la_de_antes(self):
        with mock.patch.object(act, "ESPERA_ARRANQUE_S", 0):
            self.bucle()
        self.assertTrue(self.anterior.exists())
        self.assertFalse((self.programa / act.ARRANCADA).exists())
        self.a.ha_arrancado()
        self.assertTrue((self.programa / act.ARRANCADA).is_file())
        (self.descarga / "DeepPrep-3.0.0.zip").mkdir()  # el tapón que se le puso a la 2.3.0
        self.bucle()
        self.assertFalse(self.anterior.exists())
        self.assertEqual(list(self.descarga.iterdir()), [])

    def test_si_la_ventana_no_carga_se_conserva(self):
        self.con_una_de_antes(act.CON_VENTANA)
        self.assertTrue(self.a.arranca_sin_ventana(ha_fallado=True))
        self.bucle()
        self.assertTrue(self.anterior.exists())

    def con_una_de_antes(self, ventana=None):
        (self.anterior / "DeepPrep.exe").write_bytes(b"MZ")
        if ventana:
            (self.anterior / act.ARRANCADA).write_text(f"3.0.0 {ventana}", encoding="utf-8")

    def test_recien_instalada_sin_ventana(self):
        """Solo se vuelve atrás si se pierde la ventana: si la de antes tampoco la cargaba, no se actualizaría nunca."""
        for antes, ha_fallado, sigue in (
            (act.CON_VENTANA, True, False),
            (act.SIN_ELLA, True, True),
            (None, True, False),  # la 2.3.0 no lo apuntaba: se supone que la cargaba
            (act.CON_VENTANA, False, True),  # sin ventana porque así se ha pedido
            (None, False, True),
        ):
            with self.subTest(antes=antes, ha_fallado=ha_fallado):
                self.con_una_de_antes(antes)
                marca = self.programa / act.ARRANCADA
                self.argv.append(act.ESTRENO)
                a = act.Actualizador(AppFalsa())
                self.assertEqual(a.arranca_sin_ventana(ha_fallado), sigue)
                self.assertEqual(marca.exists(), sigue)
                if sigue:
                    self.assertTrue(marca.read_text(encoding="utf-8").endswith(act.SIN_ELLA))
                    self.assertTrue(a._cargada_bien)
                    marca.unlink()
                (self.anterior / act.ARRANCADA).unlink(missing_ok=True)

    def test_la_marca_dice_si_ha_cargado_la_ventana(self):
        self.a.ha_arrancado()
        self.assertTrue((self.programa / act.ARRANCADA).read_text(encoding="utf-8").endswith(act.CON_VENTANA))
        self.a.arranca_sin_ventana(ha_fallado=True)  # otro día ya no carga: la marca de antes no vale
        self.assertTrue((self.programa / act.ARRANCADA).read_text(encoding="utf-8").endswith(act.SIN_ELLA))

    def test_el_fallo_se_olvida_si_era_de_esta_o_de_una_anterior(self):
        for de, queda in ((act.__version__, False), ("0.0.1", False), ("99.0.0", True)):
            self.fallo.write_text(f"{de}: OSError('en uso')", encoding="utf-8")
            self.a.ha_arrancado()
            self.assertEqual(self.fallo.exists(), queda, de)


class Novedades(unittest.TestCase):
    def test_solo_las_de_esta_version_y_una_vez(self):
        import tempfile

        from deepprep import __version__
        from deepprep import actualizador as act

        with tempfile.TemporaryDirectory() as d:
            original, vista = act.NOVEDADES, act.VISTA
            act.NOVEDADES, act.VISTA = Path(d) / "novedades.json", Path(d) / "version_vista.txt"
            try:
                a = act.Actualizador(app=None)
                self.assertIsNone(a.novedades())
                act.NOVEDADES.write_text(json.dumps({"version": "0.0.1", "notas": "vieja"}), encoding="utf-8")
                self.assertIsNone(a.novedades())  # de otra versión: no se enseña
                act.NOVEDADES.write_text(json.dumps({"version": __version__, "notas": "- algo"}), encoding="utf-8")
                novedades = a.novedades()
                assert novedades is not None
                self.assertEqual(novedades["notas"], "- algo")
                self.assertFalse(a._faltan_novedades())  # ya están: no se vuelven a pedir
                a.novedades_vistas()
                self.assertIsNone(a.novedades())
                self.assertFalse(a._faltan_novedades())
                act.VISTA.write_text("1.0.0", encoding="utf-8")
                self.assertEqual(a._faltan_novedades(), __version__ != "1.0.0")
            finally:
                act.NOVEDADES, act.VISTA = original, vista


if __name__ == "__main__":
    unittest.main()
