"""El cliente del LoL (LCU) y el reloj del juego, con respuestas de mentira: qué se lee y qué se hace si no contesta."""

import base64
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import lcu


class Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def error_http(codigo):
    return urllib.error.HTTPError("https://127.0.0.1", codigo, "error", email.message.Message(), io.BytesIO(b""))


class Cliente(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.carpeta = Path(d.name) / "League of Legends"
        self.carpeta.mkdir()
        (self.carpeta / "lockfile").write_text("LeagueClient:1234:54321:secreta:https", encoding="utf-8")
        self.cliente = lcu.Cliente(self.carpeta)
        self.respuestas: dict[str, object] = {}
        self.pedidas: list[Any] = []

        def urlopen(pet, timeout=None, context=None):
            self.pedidas.append(pet)
            url = pet if isinstance(pet, str) else pet.full_url
            ruta = url.split(":", 2)[2].split("/", 1)[1]
            r = self.respuestas.get("/" + ruta)
            if isinstance(r, BaseException):
                raise r
            if r is None:
                raise error_http(404)
            return Respuesta(r if isinstance(r, bytes) else json.dumps(r).encode())

        parche = mock.patch.object(lcu.urllib.request, "urlopen", side_effect=urlopen)
        parche.start()
        self.addCleanup(parche.stop)

    def test_lee_el_lockfile_y_se_identifica(self):
        self.respuestas["/lol-gameflow/v1/gameflow-phase"] = "ChampSelect"
        self.respuestas["/lol-summoner/v1/current-summoner"] = {"gameName": "Driftmark", "tagLine": "DEMO"}
        self.assertEqual(self.cliente.estado(), {"fase": "ChampSelect", "nombre": "Driftmark", "tag": "DEMO"})
        pet = self.pedidas[0]
        assert isinstance(pet, lcu.urllib.request.Request)
        self.assertEqual(pet.full_url, "https://127.0.0.1:54321/lol-gameflow/v1/gameflow-phase")
        self.assertEqual(pet.get_header("Authorization"), "Basic " + base64.b64encode(b"riot:secreta").decode())
        self.assertEqual(pet.get_method(), "GET")  # al cliente, solo se le pregunta

    def test_sin_cliente_o_sin_contestar_es_none(self):
        self.assertIsNone(self.cliente.estado())  # 404
        self.respuestas["/lol-gameflow/v1/gameflow-phase"] = urllib.error.URLError("rechazada")
        self.assertIsNone(self.cliente.estado())
        self.respuestas["/lol-gameflow/v1/gameflow-phase"] = b"{roto"
        self.assertIsNone(self.cliente.estado())
        (self.carpeta / "lockfile").write_text("a:b", encoding="utf-8")  # un lockfile a medio escribir
        self.assertIsNone(self.cliente.get("/x"))

    def test_plataforma_por_la_region_del_cliente(self):
        self.respuestas["/riotclient/region-locale"] = {"region": "eune", "locale": "es_ES"}
        self.assertEqual(self.cliente.plataforma(), "eun1")
        self.respuestas["/riotclient/region-locale"] = {"region": "PBE"}
        self.assertIsNone(self.cliente.plataforma())
        self.respuestas["/riotclient/region-locale"] = ["raro"]
        self.assertIsNone(self.cliente.plataforma())

    def test_cola_y_mapa(self):
        self.assertEqual(self.cliente.cola_y_mapa(), (0, 0))
        self.respuestas["/lol-gameflow/v1/session"] = {"gameData": {"queue": {"id": 420, "mapId": 11}}, "map": {"id": 11}}
        self.assertEqual(self.cliente.cola_y_mapa(), (420, 11))
        self.respuestas["/lol-gameflow/v1/session"] = {"gameData": {"queue": {"id": 2400, "mapId": 12}}, "map": None}
        self.assertEqual(self.cliente.cola_y_mapa(), (2400, 12))

    def test_seleccion(self):
        self.respuestas["/lol-gameflow/v1/session"] = {"gameData": {"queue": {"id": 420}}, "map": {"id": 11}}
        self.respuestas["/lol-champ-select/v1/session"] = {
            "localPlayerCellId": 2,
            "myTeam": [
                {"cellId": 1, "championId": 64},
                {"cellId": 2, "championId": 0, "championPickIntent": 131, "assignedPosition": "jungle"},
                {"cellId": 3, "championId": 0},  # aún sin elegir
            ],
            "theirTeam": [{"championId": 11}, {"championId": 0}],
        }
        self.assertEqual(
            self.cliente.seleccion(),
            {"mio": 131, "aliados": [64], "rivales": [11], "cola": 420, "mapa": 11, "pos": "JUNGLE"},
        )
        self.respuestas["/lol-champ-select/v1/session"] = {"errorCode": "RPC_ERROR"}
        self.assertIsNone(self.cliente.seleccion())

    def test_el_reloj_del_juego(self):
        url = "/liveclientdata/gamestats"
        self.assertIsNone(self.cliente.reloj())  # aún no contesta
        self.respuestas[url] = {"gameTime": 0.04, "gameMode": "CLASSIC"}
        self.assertEqual(self.cliente.reloj(), 0.04)
        self.respuestas[url] = {"gameTime": "raro"}
        self.assertIsNone(self.cliente.reloj())
        self.respuestas[url] = TimeoutError()
        self.assertIsNone(self.cliente.reloj())
        self.assertTrue(all("2999" in (p if isinstance(p, str) else p.full_url) for p in self.pedidas))

    def test_si_el_lol_esta_en_otra_carpeta_lo_encuentra(self):
        otra = self.carpeta.parent / "Otra"
        (otra / "Config").mkdir(parents=True)
        cliente = lcu.Cliente(self.carpeta.parent / "no-existe")
        with mock.patch.object(lcu, "rutas_posibles", return_value=iter([cliente.ruta, otra, self.carpeta])):
            self.assertEqual(cliente._conexion(), ("54321", "secreta"))
        self.assertEqual(cliente.ruta, self.carpeta)
        # Sin cliente abierto en ningún sitio, se queda con la carpeta que tiene la configuración (para leer game.cfg).
        (self.carpeta / "lockfile").unlink()
        cliente = lcu.Cliente(self.carpeta.parent / "no-existe")
        with mock.patch.object(lcu, "rutas_posibles", return_value=iter([cliente.ruta, otra])):
            self.assertIsNone(cliente._conexion())
            self.assertEqual(cliente.ruta, otra)
            self.assertIsNone(cliente._conexion())  # y no vuelve a buscar en cada pregunta (cada 30 s)

    def test_rutas_posibles(self):
        with tempfile.TemporaryDirectory() as d:
            ajustes = Path(d) / "ajustes.yaml"
            ajustes.write_text('product_install_full_path: "D:/Juegos/League of Legends"\n', encoding="utf-8")
            with mock.patch.object(lcu, "AJUSTES_RIOT", ajustes):
                rutas = list(lcu.rutas_posibles("E:/LoL"))
        self.assertEqual(rutas[:2], [Path("E:/LoL"), Path("D:/Juegos/League of Legends")])
        self.assertIn(Path("C:/Riot Games/League of Legends"), rutas)
        with mock.patch.object(lcu, "AJUSTES_RIOT", Path(d) / "no-existe.yaml"):
            self.assertEqual(next(iter(lcu.rutas_posibles("E:/LoL"))), Path("E:/LoL"))


if __name__ == "__main__":
    unittest.main()
