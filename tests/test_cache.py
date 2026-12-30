"""Caché: en memoria solo se quedan las últimas partidas y líneas usadas; las demás siguen en la base."""

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from deepprep import almacen
from deepprep import cache as cache_mod
from deepprep.cache import Cache


def partida(i):
    return {"id": f"EUW1_{i}", "creacion": 1_000 + i, "cola": 420, "jug": [{"puuid": "yo"}, {"puuid": f"otro{i}"}]}


class EnMemoria(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(cache_mod, "MAX_PARTIDAS", 3), mock.patch.object(cache_mod, "MAX_LINEAS", 2)):
            self.enterContext(p)
        self.cache = Cache(":memory:")
        self.addCleanup(self.cache.cerrar)

    def test_se_queda_con_las_ultimas_y_las_demas_siguen_en_la_base(self):
        for i in range(10):
            self.cache.guardar_partida(partida(i))
        self.assertEqual(len(self.cache._partidas), 3)
        self.assertEqual(self.cache.partida("EUW1_0"), partida(0))  # fuera de la memoria, pero en la base
        self.assertEqual(len(self.cache._partidas), 3)
        self.assertEqual([p["id"] for p in self.cache.partidas_de("yo")], [f"EUW1_{i}" for i in range(9, -1, -1)])
        self.assertEqual(len(self.cache._partidas), 3)

    def test_la_que_se_usa_no_se_va(self):
        for i in range(3):
            self.cache.guardar_partida(partida(i))
        self.cache.partida("EUW1_0")  # la más vieja pasa a ser la más reciente
        self.cache.guardar_partida(partida(3))
        self.assertEqual(list(self.cache._partidas._datos), ["EUW1_2", "EUW1_0", "EUW1_3"])

    def test_lineas_de_tiempo(self):
        for i in range(5):
            self.cache.guardar_linea({"id": f"EUW1_{i}", "pos": {}})
        self.assertEqual(len(self.cache._lineas), 2)
        self.assertEqual(self.cache.linea("EUW1_0"), {"id": "EUW1_0", "pos": {}})
        self.assertIsNone(self.cache.linea("no-existe"))
        self.assertEqual(len(self.cache._lineas), 2)

    def test_vaciar(self):
        self.cache.guardar_partida(partida(1))
        self.cache.guardar_linea({"id": "EUW1_1"})
        self.cache.vaciar()
        self.assertEqual((len(self.cache._partidas), len(self.cache._lineas)), (0, 0))
        self.assertIsNone(self.cache.partida("EUW1_1"))

    def test_vaciar_no_se_lleva_tus_revisiones(self):
        """La clave de otra aplicación cambia los PUUID, pero las revisiones no se pueden volver a hacer."""
        se_quedan = {"revision:EUW1_1", "revisiones", "revisiones_pendientes", "objetivo"}
        for clave in (*se_quedan, "cuenta:yo#euw", "liga:yo", "sync:yo", "ids:yo:420:20", "maestrias:yo"):
            self.cache.kv_set(clave, {"x": 1})
        self.cache.vaciar()
        self.assertEqual({c for (c,) in self.cache._db.execute("SELECT clave FROM kv")}, se_quedan)

    def test_desde_varios_hilos(self):
        errores = []

        def usar(n):
            try:
                for i in range(200):
                    self.cache.guardar_partida(partida(n * 1000 + i))
                    self.cache.partida(f"EUW1_{n * 1000 + i // 2}")
            except Exception as e:  # noqa: BLE001  cualquier fallo de un hilo tiene que llegar a la prueba
                errores.append(e)

        hilos = [threading.Thread(target=usar, args=(n,)) for n in range(4)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(errores, [])
        self.assertEqual(len(self.cache._partidas), 3)
        self.assertEqual(len(self.cache.partidas_de("yo")), 800)


class Disco(unittest.TestCase):
    def test_solo_lo_que_riot_no_puede_volver_a_dar_espera_al_disco(self):
        with tempfile.TemporaryDirectory() as carpeta:
            cache = Cache(Path(carpeta) / "cache.db")
            self.addCleanup(cache.cerrar)
            vistas: list[str] = []
            cache._db.set_trace_callback(vistas.append)

            def espera(guardar):
                vistas.clear()
                guardar()
                self.assertEqual(cache._db.execute("PRAGMA synchronous").fetchone()[0], 1)  # y se queda en NORMAL
                return any("FULL" in v for v in vistas)

            self.assertFalse(espera(lambda: cache.guardar_partida(partida(1))))
            self.assertFalse(espera(lambda: cache.kv_set("liga:otro", [])))
            for clave in ("revision:EUW1_1", "revisiones", "revisiones_pendientes", "objetivo"):
                self.assertTrue(espera(lambda c=clave: cache.kv_set(c, {})), clave)
                self.assertEqual(cache.kv_get(clave), {})
            cache.cerrar()


class Poda(unittest.TestCase):
    """Lo que ocupa cache.db: las partidas de otros de hace meses y lo que caduca en horas se quitan; lo tuyo, nunca."""

    def setUp(self):
        self.cache = Cache(":memory:")
        self.addCleanup(self.cache.cerrar)

    def guardar(self, id_, creacion, puuids):
        self.cache.guardar_partida({"id": id_, "creacion": creacion, "cola": 420, "jug": [{"puuid": p} for p in puuids]})
        self.cache.guardar_linea({"id": id_, "pos": {}})

    def test_las_de_otros_de_hace_meses_y_lo_que_caduca(self):
        self.guardar("VIEJA_MIA", 1_000, ["yo", "otro"])
        self.guardar("VIEJA_DE_OTROS", 1_000, ["otro", "otro2"])
        self.guardar("NUEVA_DE_OTROS", 9_000, ["otro"])
        self.cache.kv_set("liga:otro", [])
        self.cache.kv_set("ids:otro:420:20", ["X"])
        self.cache.kv_set("revision:VIEJA_MIA", {"id": "VIEJA_MIA"})
        self.cache.kv_set("cuenta:yo#euw", {"puuid": "yo"})
        self.cache._db.execute("UPDATE kv SET ts = 0")
        self.cache.kv_set("maestrias:otro2", {})  # de ahora: aún vale
        self.assertEqual(self.cache.podar({"yo"}, antes_de_ms=5_000, kv_antes_de=100), (1, 2))
        self.assertIsNone(self.cache.partida("VIEJA_DE_OTROS"))  # tampoco se queda en memoria
        self.assertIsNone(self.cache.linea("VIEJA_DE_OTROS"))
        self.assertEqual([p["id"] for p in self.cache.partidas_de("otro")], ["NUEVA_DE_OTROS", "VIEJA_MIA"])
        self.assertIsNotNone(self.cache.linea("VIEJA_MIA"))
        claves = {c for (c,) in self.cache._db.execute("SELECT clave FROM kv")}
        self.assertEqual(claves, {"revision:VIEJA_MIA", "cuenta:yo#euw", "maestrias:otro2"})

    def test_en_tandas(self):
        for i in range(7):
            self.guardar(f"EUW1_{i}", 1_000, ["otro"])
        with mock.patch.object(cache_mod, "POR_TANDA", 3):
            self.assertEqual(self.cache.podar({"yo"}, antes_de_ms=5_000, kv_antes_de=100), (7, 0))
        self.assertEqual(self.cache._db.execute("SELECT COUNT(*) FROM partida_jugador").fetchone()[0], 0)

    def test_el_wal_no_se_queda_enorme_y_se_compacta_si_sobra(self):
        with tempfile.TemporaryDirectory() as d:
            c = Cache(Path(d) / "cache.db")
            try:
                self.assertEqual(c._db.execute("PRAGMA journal_size_limit").fetchone()[0], almacen.TOPE_WAL)
                for i in range(300):
                    c.guardar_partida({"id": f"EUW1_{i}", "creacion": 1, "cola": 420, "jug": [], "x": os.urandom(3000).hex()})
                self.assertFalse(c.compactar_si_sobra())  # nada libre
                c.podar({"yo"}, antes_de_ms=5, kv_antes_de=0)
                with mock.patch.object(almacen, "COMPACTAR_DESDE", 0):
                    self.assertTrue(c.compactar_si_sobra())
                self.assertEqual(c._db.execute("PRAGMA freelist_count").fetchone()[0], 0)
            finally:
                c.cerrar()

    def test_sin_tus_cuentas_no_se_quita_ninguna_partida(self):
        self.guardar("VIEJA", 1_000, ["otro"])
        self.assertEqual(self.cache.podar(set(), antes_de_ms=5_000, kv_antes_de=100), (0, 0))
        self.assertIsNotNone(self.cache.partida("VIEJA"))


if __name__ == "__main__":
    unittest.main()
