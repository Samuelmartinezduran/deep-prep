"""Pruebas de los datos de Data Dragon y Meraki y de la caché de imágenes, sin red (respuestas de mentira)."""

import io
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import ddragon
from deepprep.cache import Cache
from tests import registro_de

VERSIONES = ["16.23.1", "16.22.1"]
CAMPEONES = {
    "data": {
        "Diana": {"key": "131", "id": "Diana", "name": "Diana"},
        "MasterYi": {"key": "11", "id": "MasterYi", "name": "Maestro Yi"},
    }
}
OBJETOS = {
    "data": {
        "3100": {"name": "Lich Bane", "gold": {"total": 2900}, "maps": {"11": True}, "tags": []},
        "1001": {"name": "Botas", "gold": {"total": 300}, "maps": {"11": True}, "tags": ["Boots"], "into": ["3006"]},
        "3006": {"name": "Grebas", "gold": {"total": 1100}, "maps": {"11": True}, "tags": ["Boots"]},
        "3020": {"name": "Zapatos caros", "gold": {"total": 2300}, "maps": {"11": True}, "tags": ["Boots"]},
        "3363": {"name": "Solo de ARAM", "gold": {"total": 2500}, "maps": {"12": True}, "tags": []},
    }
}
RUNAS = [{"id": 8100, "name": "Dominación", "slots": [{"runes": [{"id": 8112, "name": "Electrocutar"}]}]}]
ROLES = {"data": {"131": {"JUNGLE": {"playRate": 80.5}, "MIDDLE": {"playRate": 19.5}}}}


def descargar(url: str) -> Any:
    if url == ddragon.URL_VERSIONES:
        return VERSIONES
    if url == ddragon.URL_ROLES:
        return ROLES
    return {"champion.json": CAMPEONES, "item.json": OBJETOS, "runesReforged.json": RUNAS}[url.rsplit("/", 1)[1]]


def sin_red(url: str) -> Any:
    raise OSError("sin red")


class Datos(unittest.TestCase):
    def setUp(self):
        self.cache = Cache(":memory:")
        self.addCleanup(self.cache.cerrar)

    def test_carga_y_guarda_lo_de_data_dragon_y_meraki(self):
        with mock.patch.object(ddragon, "_descargar", side_effect=descargar) as pedir:
            d = ddragon.Datos(self.cache)
        self.assertEqual(d.version, "16.23.1")
        self.assertEqual((d.nombre(131), d.nombre(11), d.nombre(999)), ("Diana", "Maestro Yi", "Campeón 999"))
        self.assertEqual(d.legendarios, {3100})  # ni botas, ni de otro mapa, ni a medio hacer
        self.assertEqual((d.objeto(3100), d.objeto(1)), ("Lich Bane", "Objeto 1"))
        self.assertEqual((d.runa(8112), d.runa(8100), d.runa(1)), ("Electrocutar", "Dominación", "Runa 1"))
        self.assertEqual(d.roles, {131: {"JUNGLE": 80.5, "MIDDLE": 19.5}})
        self.assertEqual((d.icono(131), d.splash(131)), ("/ddragon/campeon/Diana.png", "/ddragon/splash/Diana.jpg"))
        self.assertEqual((d.icono(999), d.splash(999)), ("", ""))
        # La segunda vez sale de la caché: ni una petición más.
        hechas = pedir.call_count
        with mock.patch.object(ddragon, "_descargar", side_effect=descargar) as otra:
            self.assertEqual(ddragon.Datos(self.cache).nombre(131), "Diana")
        self.assertEqual((hechas, otra.call_count), (5, 0))

    def test_refrescar_trae_el_parche_nuevo_cuando_caduca(self):
        with mock.patch.object(ddragon, "_descargar", side_effect=descargar):
            d = ddragon.Datos(self.cache)
        nuevo = {**CAMPEONES["data"], "Nuevo": {"key": "950", "id": "Nuevo", "name": "Nuevo"}}

        def parche_nuevo(url: str) -> Any:
            if url == ddragon.URL_VERSIONES:
                return ["16.24.1", *VERSIONES]
            if url.endswith("champion.json"):
                return {"data": nuevo}
            return descargar(url)

        with mock.patch.object(ddragon, "_descargar", side_effect=parche_nuevo) as pedir:
            d.refrescar(self.cache)  # aún no ha caducado: nada
            pedir.assert_not_called()
            self.cache._db.execute("UPDATE kv SET ts = 0 WHERE clave = 'ddragon'")
            d.refrescar(self.cache)
        self.assertEqual((d.version, d.nombre(950)), ("16.24.1", "Nuevo"))
        self.assertEqual(d.icono(950), "/ddragon/campeon/Nuevo.png")

    def test_sin_red_sigue_con_lo_ultimo_guardado(self):
        with mock.patch.object(ddragon, "_descargar", side_effect=descargar):
            ddragon.Datos(self.cache)
        # Todo caducado: hay que volver a pedirlo, pero no hay red.
        self.cache._db.execute("UPDATE kv SET ts = 0")
        with mock.patch.object(ddragon, "_descargar", side_effect=sin_red), registro_de("deepprep.ddragon") as log:
            d = ddragon.Datos(self.cache)
        self.assertEqual((d.version, d.nombre(131), d.roles[131]["JUNGLE"]), ("16.23.1", "Diana", 80.5))
        self.assertIn("Data Dragon no responde", log.getvalue())

    def test_sin_red_ni_nada_guardado_empieza_vacio(self):
        with mock.patch.object(ddragon, "_descargar", side_effect=sin_red), registro_de("deepprep.ddragon"):
            d = ddragon.Datos(self.cache)
        self.assertEqual((d.version, d.campeones, d.roles), ("", {}, {}))
        self.assertEqual(d.icono(131), "")

    def test_fijos_sin_cache_ni_red(self):
        with mock.patch.object(ddragon, "_descargar", side_effect=AssertionError("nada de red")):
            d = ddragon.Datos.fijos("1.0", {131: {"nombre": "Diana", "clave": "Diana"}})
        self.assertEqual((d.version, d.nombre(131), d.icono(131)), ("1.0", "Diana", "/ddragon/campeon/Diana.png"))


class Respuesta(io.BytesIO):
    """Lo que devuelve urlopen, como gestor de contexto."""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Imagenes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.carpeta = Path(tmp.name)
        parche = mock.patch.object(ddragon, "RUTA_IMAGENES", self.carpeta)
        parche.start()
        self.addCleanup(parche.stop)

    def test_se_baja_una_vez_y_luego_sale_del_disco(self):
        with mock.patch.object(ddragon.urllib.request, "urlopen", return_value=Respuesta(b"png")) as pedir:
            self.assertEqual(ddragon.imagen("campeon", "Diana", "16.23.1"), b"png")
            self.assertEqual(ddragon.imagen("campeon", "Diana", "16.23.1"), b"png")
        pedir.assert_called_once()
        self.assertEqual(
            pedir.call_args.args[0].full_url, "https://ddragon.leagueoflegends.com/cdn/16.23.1/img/champion/Diana.png"
        )
        self.assertEqual((self.carpeta / "campeon" / "16.23.1" / "Diana.png").read_bytes(), b"png")
        self.assertEqual([p.name for p in (self.carpeta / "campeon" / "16.23.1").iterdir()], ["Diana.png"])  # sin temporales

    def test_una_imagen_a_medio_guardar_no_se_queda_rota(self):
        """Si se corta al guardarla (disco lleno, la app se cierra), en la caché no queda una imagen a medias: lo que
        está en disco ya no se vuelve a bajar."""
        escribir = Path.write_bytes

        def cortada(ruta: Path, datos: bytes) -> int:
            escribir(ruta, datos[:2])
            raise OSError("disco lleno")

        with (
            mock.patch.object(ddragon.urllib.request, "urlopen", return_value=Respuesta(b"imagen entera")),
            mock.patch.object(Path, "write_bytes", cortada),
            registro_de("deepprep.ddragon") as log,
        ):
            self.assertEqual(ddragon.imagen("splash", "Diana", "16.23.1"), b"imagen entera")
        self.assertEqual(list((self.carpeta / "splash").iterdir()), [])
        self.assertIn("No se pudo guardar", log.getvalue())

    def test_sin_red_o_sin_nada_no_se_guarda(self):
        with mock.patch.object(ddragon.urllib.request, "urlopen", side_effect=OSError("sin red")):
            self.assertIsNone(ddragon.imagen("mapa", "map11", "16.23.1"))
        with mock.patch.object(ddragon.urllib.request, "urlopen", return_value=Respuesta(b"")):
            self.assertIsNone(ddragon.imagen("mapa", "map11", "16.23.1"))
        self.assertEqual(list(self.carpeta.iterdir()), [])

    def test_solo_lo_que_se_espera(self):
        with mock.patch.object(ddragon.urllib.request, "urlopen", side_effect=AssertionError("nada de red")):
            self.assertIsNone(ddragon.imagen("otro", "Diana", "1"))
            self.assertIsNone(ddragon.imagen("campeon", "../config", "1"))
            self.assertIsNone(ddragon.imagen("campeon", "", "1"))


if __name__ == "__main__":
    unittest.main()
