"""Pruebas del control de cuota, con un reloj falso que avanza al 'dormir', y de los reintentos ante fallos de red."""

import email.message
import gzip
import http.client
import io
import json
import unittest
import urllib.error
from unittest import mock

from deepprep.riot import ClaveInvalida, Cliente, ErrorRiot, Limitador, _segundos_de_espera


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def ahora(self):
        return self.t

    def dormir(self, s):
        self.t += s


def limitador():
    reloj = Reloj()
    return Limitador(reloj=reloj.ahora, dormir=reloj.dormir), reloj


class Cuota(unittest.TestCase):
    def test_rafaga_por_segundo(self):
        lim, reloj = limitador()
        for _ in range(18):
            lim.adquirir("h")
        self.assertEqual(reloj.t, 1000.0)
        lim.adquirir("h")
        self.assertGreaterEqual(reloj.t, 1001.0)

    def test_ventana_de_dos_minutos(self):
        lim, reloj = limitador()
        for _ in range(96):
            lim.adquirir("h")
        antes = reloj.t
        self.assertLess(antes - 1000.0, 10)  # las 96 primeras salen en pocos segundos
        lim.adquirir("h")
        self.assertGreaterEqual(reloj.t, 1120.0)  # la 97 espera a que caduque la primera
        self.assertEqual(lim.estado("h")["tope"], 96)

    def test_hosts_independientes(self):
        lim, reloj = limitador()
        for _ in range(18):
            lim.adquirir("euw1")
        lim.adquirir("europe")
        self.assertEqual(reloj.t, 1000.0)

    def test_el_fondo_deja_hueco_y_se_puede_pausar(self):
        lim, reloj = limitador()
        for _ in range(40):
            lim.adquirir("h", fondo=True)
        self.assertLess(reloj.t - 1000.0, 5)
        lim.adquirir("h")  # una tarea normal sigue pasando al momento
        self.assertLess(reloj.t - 1000.0, 5)
        lim.adquirir("h", fondo=True)
        self.assertGreaterEqual(reloj.t, 1120.0)

        lim, reloj = limitador()
        lim.tope_fondo = 0
        vueltas = []

        def cancelada():
            vueltas.append(1)
            return len(vueltas) > 3

        self.assertFalse(lim.adquirir("h", fondo=True, cancelada=cancelada))
        self.assertEqual(lim.estado("h")["usadas"], 0)

    def test_cancelar_mientras_espera(self):
        lim, _ = limitador()
        for _ in range(96):
            lim.adquirir("h")
        self.assertFalse(lim.adquirir("h", cancelada=lambda: True))

    def test_sincroniza_con_la_cuenta_de_riot(self):
        lim, _reloj = limitador()
        lim.adquirir("h")
        lim.sincronizar("h", "90:120,3:1")  # Riot ha visto 90: la app se reinició y perdió la cuenta
        self.assertEqual(lim.estado("h")["usadas"], 90)
        lim.sincronizar("h", "5:120,1:1")  # nunca baja la cuenta local
        self.assertEqual(lim.estado("h")["usadas"], 90)
        lim.sincronizar("h", None)
        lim.sincronizar("h", "basura")
        self.assertEqual(lim.estado("h")["usadas"], 90)

    def test_penalizacion_por_429(self):
        lim, reloj = limitador()
        lim.penalizar("h", 30)
        lim.adquirir("h")
        self.assertGreaterEqual(reloj.t, 1030.0)


class Respuesta:
    """Lo que devuelve urlopen: el cuerpo (o la excepción que lanza al leerlo) y sus cabeceras."""

    def __init__(self, cuerpo, gzip_=False):
        self.cuerpo = cuerpo
        self.headers = {"Content-Encoding": "gzip"} if gzip_ else {}

    def read(self):
        if isinstance(self.cuerpo, Exception):
            raise self.cuerpo
        return self.cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Reintentos(unittest.TestCase):
    """Riot a veces corta la respuesta a medias (pasó en una partida de prueba): se reintenta como un fallo de red."""

    def setUp(self):
        cfg = {"plataforma": "euw1", "region": "europe"}
        self.cliente = Cliente(cfg, lambda: "RGAPI-prueba", Limitador(reloj=lambda: 0.0, dormir=lambda s: None))
        parche = mock.patch("deepprep.riot.time.sleep")
        parche.start()
        self.addCleanup(parche.stop)

    def pedir(self, respuestas):
        with mock.patch("deepprep.riot.urllib.request.urlopen", side_effect=respuestas) as urlopen:
            try:
                return self.cliente._get(self.cliente.region, "/lol/match/v5/matches/EUW1_1"), urlopen.call_count
            except ErrorRiot as e:
                return e, urlopen.call_count

    def test_respuesta_cortada_se_reintenta(self):
        datos = {"metadata": {"matchId": "EUW1_1"}}
        cortada = Respuesta(http.client.IncompleteRead(b'{"meta', 100))
        resultado, llamadas = self.pedir([cortada, Respuesta(json.dumps(datos).encode())])
        self.assertEqual(resultado, datos)
        self.assertEqual(llamadas, 2)

    def test_gzip_sin_acabar_se_reintenta(self):
        entero = gzip.compress(b'{"ok": 1}')
        resultado, llamadas = self.pedir([Respuesta(entero[:-6], gzip_=True), Respuesta(entero, gzip_=True)])
        self.assertEqual(resultado, {"ok": 1})
        self.assertEqual(llamadas, 2)

    def test_si_siempre_se_corta_es_un_error_de_riot(self):
        cortadas = [Respuesta(http.client.IncompleteRead(b"", 10)) for _ in range(4)]
        resultado, llamadas = self.pedir(cortadas)
        self.assertIsInstance(resultado, ErrorRiot)
        self.assertIn("Sin conexión", str(resultado))
        self.assertEqual(llamadas, 4)


def error_http(codigo, cabeceras=None):
    """Lo que lanza urlopen con una respuesta de error de Riot."""
    hdrs = email.message.Message()
    for nombre, valor in (cabeceras or {}).items():
        hdrs[nombre] = valor
    return urllib.error.HTTPError("https://riot", codigo, "error", hdrs, io.BytesIO(b""))


class Errores(unittest.TestCase):
    """Cómo acaba cada respuesta de error de Riot: lo que quien pide espera es None, ClaveInvalida o ErrorRiot."""

    def setUp(self):
        self.reloj = Reloj()
        self.limitador = Limitador(reloj=self.reloj.ahora, dormir=self.reloj.dormir)
        self.clave = "RGAPI-prueba"
        self.cliente = Cliente({"plataforma": "euw1", "region": "europe"}, lambda: self.clave, self.limitador)
        parche = mock.patch("deepprep.riot.time.sleep")
        parche.start()
        self.addCleanup(parche.stop)

    def pedir(self, *respuestas):
        with mock.patch("deepprep.riot.urllib.request.urlopen", side_effect=list(respuestas)) as urlopen:
            try:
                return self.cliente._get(self.cliente.plataforma, "/ruta"), urlopen.call_count
            except (ErrorRiot, ClaveInvalida) as e:
                return e, urlopen.call_count

    def test_404_es_que_no_existe(self):
        self.assertEqual(self.pedir(error_http(404)), (None, 1))

    def test_401_y_403_son_la_clave(self):
        for codigo in (401, 403):
            resultado, _ = self.pedir(error_http(codigo))
            self.assertIsInstance(resultado, ClaveInvalida, codigo)
        self.clave = ""
        resultado, llamadas = self.pedir()
        self.assertIsInstance(resultado, ClaveInvalida)
        self.assertEqual(llamadas, 0)  # sin clave no se pregunta

    def test_429_espera_lo_que_dice_riot(self):
        resultado, llamadas = self.pedir(error_http(429, {"Retry-After": "7"}), Respuesta(b'{"ok": 1}'))
        self.assertEqual((resultado, llamadas), ({"ok": 1}, 2))
        self.assertGreaterEqual(self.reloj.t, 1008.0)

    def test_429_con_un_retry_after_raro_no_rompe(self):
        """Retry-After también puede ser una fecha HTTP: float() lanzaba ValueError, que nadie espera."""
        raro = error_http(429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
        resultado, llamadas = self.pedir(raro, Respuesta(b'{"ok": 1}'))
        self.assertEqual((resultado, llamadas), ({"ok": 1}, 2))
        self.assertGreaterEqual(self.reloj.t, 1006.0)  # el de siempre: 5 s y uno de margen

    def test_segundos_de_espera(self):
        casos = {None: 5.0, "": 5.0, "3": 3.0, "2.5": 2.5, "-4": 0.0, "nan": 5.0, "inf": 600.0, "1e9": 600.0, "mañana": 5.0}
        for cabecera, esperado in casos.items():
            self.assertEqual(_segundos_de_espera(cabecera), esperado, cabecera)

    def test_5xx_se_reintenta_y_luego_es_un_error(self):
        self.assertEqual(self.pedir(error_http(503), Respuesta(b"[1]")), ([1], 2))
        resultado, llamadas = self.pedir(*[error_http(500) for _ in range(4)])
        self.assertIsInstance(resultado, ErrorRiot)
        self.assertEqual(llamadas, 4)

    def test_otro_error_es_un_error_de_riot(self):
        resultado, llamadas = self.pedir(error_http(400))
        self.assertIsInstance(resultado, ErrorRiot)
        self.assertIn("400 en /ruta", str(resultado))
        self.assertEqual(llamadas, 1)

    def test_un_json_roto_se_reintenta_y_luego_es_un_error_de_riot(self):
        """Antes salía como un ValueError suelto: la revisión y el recolector solo esperan ErrorRiot."""
        self.assertEqual(self.pedir(Respuesta(b'{"a": '), Respuesta(b'{"a": 1}')), ({"a": 1}, 2))
        resultado, llamadas = self.pedir(*[Respuesta(b"<html>Cloudflare</html>") for _ in range(4)])
        self.assertIsInstance(resultado, ErrorRiot)
        self.assertEqual(llamadas, 4)

    def test_cancelada_esperando_cuota(self):
        self.limitador.penalizar(self.cliente.plataforma, 60)
        with mock.patch("deepprep.riot.urllib.request.urlopen") as urlopen:
            self.assertIsNone(self.cliente._get(self.cliente.plataforma, "/ruta", cancelada=lambda: True))
        urlopen.assert_not_called()


class Rutas(unittest.TestCase):
    """A qué host y ruta va cada consulta (plataforma o región) y con qué parámetros."""

    def setUp(self):
        self.cliente = Cliente({"plataforma": "euw1", "region": "europe"}, lambda: "RGAPI-prueba")
        self.pedidas: list[tuple[str, str, bool]] = []

        def get(host, ruta, fondo=False, cancelada=None):
            self.pedidas.append((host, ruta, fondo))
            return None

        parche = mock.patch.object(self.cliente, "_get", side_effect=get)
        parche.start()
        self.addCleanup(parche.stop)

    def test_cada_consulta_a_su_sitio(self):
        c = self.cliente
        c.comprobar()
        c.cuenta_por_riot_id("Nombre con espacio", "EUW/1")
        c.region_de_juego("p1")
        c.partida_activa("p1")
        c.ligas("p1")
        c.maestrias("p1")
        c.liga_de_elite("masterleagues", fondo=True)
        self.assertEqual(c.ids_partidas("p1", cola=420, tipo="ranked", inicio=20, n=100, desde=1700000000.9), [])
        c.partida("EUW1_1")
        c.linea("EUW1_1", fondo=True)
        p, r = "euw1.api.riotgames.com", "europe.api.riotgames.com"
        self.assertEqual(
            self.pedidas,
            [
                (p, "/lol/status/v4/platform-data", False),
                (r, "/riot/account/v1/accounts/by-riot-id/Nombre%20con%20espacio/EUW%2F1", False),
                (r, "/riot/account/v1/region/by-game/lol/by-puuid/p1", False),
                (p, "/lol/spectator/v5/active-games/by-summoner/p1", False),
                (p, "/lol/league/v4/entries/by-puuid/p1", False),
                (p, "/lol/champion-mastery/v4/champion-masteries/by-puuid/p1", False),
                (p, "/lol/league/v4/masterleagues/by-queue/RANKED_SOLO_5x5", True),
                (r, "/lol/match/v5/matches/by-puuid/p1/ids?start=20&count=100&queue=420&type=ranked&startTime=1700000000", False),
                (r, "/lol/match/v5/matches/EUW1_1", False),
                (r, "/lol/match/v5/matches/EUW1_1/timeline", True),
            ],
        )

    def test_cambiar_de_region(self):
        self.cliente.poner_plataforma("kr", "asia")
        self.cliente.partida("KR_1")
        self.cliente.ligas("p1")
        self.assertEqual([h for h, _, _ in self.pedidas], ["asia.api.riotgames.com", "kr.api.riotgames.com"])


if __name__ == "__main__":
    unittest.main()
