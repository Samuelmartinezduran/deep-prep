"""Pruebas del duelo contra el rival directo: extracción de registros, análisis y base."""

import gzip
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import almacen, base_duelos
from deepprep import analisis as an
from deepprep import duelos as du
from deepprep import recolector as rec
from deepprep.almacen import empaquetar
from deepprep.base_duelos import BaseDuelos
from tests import registro_de

DATOS = Path(__file__).parent / "datos"
DIA = 86400


def cargar(nombre):
    with gzip.open(DATOS / nombre, "rt", encoding="utf-8") as f:
        return json.load(f)


def registro(g, peleas=(), m10=0, oro10=0, dur=28.0, cs10=70, ka10=2, larvas=1, drag1=0, item=(3100, 10.0), muertes=()):
    return {
        "pos": "JUNGLE",
        "a": 131,
        "b": 64,
        "g": int(g),
        "dur": dur,
        "v": "16.20",
        "dif": {"10": [oro10, 0, 0]},
        "cs10": cs10,
        "peleas": [list(p) for p in peleas],
        "muertes": [list(m) for m in muertes],
        "m10": m10,
        "ka10": ka10,
        "item": list(item),
        "runa": [8010, 8300],
        "hab": "QWE>QWE",
        "larvas": larvas,
        "drag1": drag1,
    }


class Extraccion(unittest.TestCase):
    def test_diez_registros_simetricos(self):
        regs = du.extraer(cargar("partida.json.gz"), cargar("linea.json.gz"), legendarios={3100, 6653, 3157, 4645, 3089})
        self.assertEqual(len(regs), 10)
        por = {(r["pos"], r["a"]): r for r in regs}
        for r in regs:
            otro = por[(r["pos"], r["b"])]
            self.assertEqual(r["g"] + otro["g"], 1)
            self.assertEqual(r["dif"]["10"], [-x for x in otro["dif"]["10"]])
            # La misma pelea vista desde los dos lados: uno la gana y el otro la pierde.
            self.assertEqual(len(r["peleas"]), len(otro["peleas"]))
            self.assertEqual(sum(p[3] for p in r["peleas"]) + sum(p[3] for p in otro["peleas"]), len(r["peleas"]))
            self.assertTrue(all(len(p) == 8 for p in r["peleas"]))
        jungla = [r for r in regs if r["pos"] == "JUNGLE"]
        self.assertTrue(all("larvas" in r and "drag1" in r for r in jungla))

    def test_una_compra_deshecha_no_es_el_primer_objeto(self):
        """Riot deja la compra en la línea de tiempo y añade un ITEM_UNDO: lo deshecho en la tienda no cuenta."""
        partida, linea = cargar("partida.json.gz"), cargar("linea.json.gz")
        pid = 1
        for f in linea["info"]["frames"]:  # sin las compras de verdad de ese jugador
            f["events"] = [e for e in f["events"] if not (e["type"] == "ITEM_PURCHASED" and e["participantId"] == pid)]
        frames = linea["info"]["frames"]
        frames[9]["events"] += [
            {"type": "ITEM_PURCHASED", "participantId": pid, "itemId": 3031, "timestamp": 540_000},
            {"type": "ITEM_UNDO", "participantId": pid, "beforeId": 3031, "afterId": 0, "goldGain": 3400, "timestamp": 545_000},
        ]
        frames[12]["events"].append({"type": "ITEM_PURCHASED", "participantId": pid, "itemId": 6672, "timestamp": 720_000})
        frames[20]["events"].append({"type": "ITEM_PURCHASED", "participantId": pid, "itemId": 3031, "timestamp": 1_200_000})
        frames[20]["events"].append(  # deshacer otra compra luego no quita la primera
            {"type": "ITEM_UNDO", "participantId": pid, "beforeId": 3031, "afterId": 0, "goldGain": 3400, "timestamp": 1_201_000}
        )
        suyo = next(p for p in partida["info"]["participants"] if p["participantId"] == pid)
        regs = du.extraer(partida, linea, {3031, 6672})
        self.assertEqual(next(r["item"] for r in regs if r["puuid"] == suyo["puuid"]), [6672, 12.0])

    def test_descarta_partidas_cortas(self):
        partida = cargar("partida.json.gz")
        partida["info"]["gameDuration"] = 600
        self.assertEqual(du.extraer(partida, cargar("linea.json.gz"), set()), [])


class Analisis(unittest.TestCase):
    def test_pocos_datos(self):
        r = du.analizar([registro(True)] * 5, [], "Diana", "Nidalee", "JUNGLE")
        self.assertTrue(r["poco"])
        self.assertEqual(r["datos"], [])

    def test_peleas_por_nivel_y_lo_que_hacen_los_que_ganan(self):
        # Antes del 6 pierde casi todas las peleas, después las gana; las que ganan mueren menos antes del 10.
        antes = [(4.0, 4, 4, 0, 2, "jungla", "sup", True)] * 3 + [(4.5, 5, 4, 1, 2, "rio", "sup", True)]
        despues = [(9.0, 7, 6, 1, 2, "rio", "inf", False)] * 3
        regs = [registro(True, antes[:1] + despues, m10=0, oro10=600) for _ in range(12)]
        regs += [registro(False, antes, m10=3, oro10=-600, muertes=[(4.0, 1, "jungla", "sup", True)] * 2) for _ in range(12)]
        r = du.analizar(
            regs,
            [registro(False, antes, m10=2)] * 4,
            "Diana",
            "Nidalee",
            "JUNGLE",
            nombre_objeto=lambda i: f"O{i}",
            nombre_runa=lambda i: f"R{i}",
        )
        textos = " | ".join(d["texto"] for d in r["datos"])
        self.assertIn("Diana gana el 20% de las peleas con Nidalee antes de tener el 6; desde el 6, el 100%.", textos)
        p = r["peleas"]  # con cuántas hay detrás
        for cual, pct in (("antes", 20), ("despues", 100)):
            self.assertGreaterEqual(p[f"{cual}_n"], du.MIN_PELEAS)
            self.assertEqual((p[cual], round(100 * p[f"{cual}_v"] / p[f"{cual}_n"])), (pct, pct))
        self.assertIn("Peleas con Nidalee antes del 6: 1,0 en las que gana Diana, 4,0 en las que pierde.", textos)
        self.assertIn("tu jungla de arriba", textos)
        self.assertLessEqual(len(r["datos"]), 4)
        self.assertEqual((r["build"]["runa"], r["build"]["objeto"], r["build"]["maximiza"]), ("R8010", "O3100", "Q > W > E"))
        c = du.comparar([registro(False, antes, m10=2)] * 4, [x for x in regs if x["g"]], "JUNGLE", "Ganan este duelo")
        assert c is not None
        tu = {f["que"]: f for f in c["filas"]}
        self.assertEqual((c["ref"], c["n"], c["n_ref"]), ("Ganan este duelo", 4, 12))
        self.assertEqual(
            (tu["Muertes antes del 10"]["tu"], tu["Muertes antes del 10"]["ref"], tu["Muertes antes del 10"]["mejor"]),
            ("2,0", "0,0", False),
        )
        self.assertIsNone(tu["Peleas con tu rival antes del 6"]["mejor"])
        self.assertIsNone(du.comparar([registro(True)], [registro(True)] * 2, "JUNGLE", "X"))  # referencia con muy pocas partidas

    def test_habitos_segun_la_posicion(self):
        def reg(g, cs):
            return dict(registro(g), pos="MIDDLE", dif={"10": [0, 0, cs]})

        regs = [reg(True, 15) for _ in range(12)] + [reg(False, -15) for _ in range(12)]
        r = du.analizar(regs, [reg(False, -5)] * 4, "Katarina", "Ahri", "MIDDLE")
        self.assertIn(
            "Diferencia de CS con Ahri al 10: 15,0 en las que gana Katarina, -15,0 en las que pierde.",
            [d["texto"] for d in r["datos"]],
        )
        c = du.comparar([reg(False, -5)] * 4, regs[:12], "MIDDLE", "Faker")
        assert c is not None
        self.assertIn({"que": "CS sobre tu rival al 10", "tu": "−5", "ref": "+15", "mejor": False}, c["filas"])
        apoyo = du.comparar(regs, regs, "UTILITY", "X")
        assert apoyo is not None
        self.assertNotIn("CS al 10", [f["que"] for f in apoyo["filas"]])
        self.assertFalse(any("Larvas" in d["texto"] or "dragón" in d["texto"] for d in r["datos"]))
        en_mid = [dict(x, muertes=[[5.0, 1, "mid", "sup", True]] * 2) for x in regs]
        self.assertFalse(
            any("muertes de Katarina" in d["texto"] for d in du.analizar(en_mid, [], "Katarina", "Ahri", "MIDDLE")["datos"])
        )
        sup = du.analizar([dict(x, pos="UTILITY") for x in regs], [], "Thresh", "Nautilus", "UTILITY")
        self.assertFalse(any("CS" in d["texto"] for d in sup["datos"]))

    def test_ningun_texto_da_ordenes(self):
        codigo = Path(du.__file__).read_text(encoding="utf-8").lower()
        for orden in ("evita", "no pelees", "debes", "tienes que", "juega "):
            self.assertNotIn(orden, codigo)


class Seleccion(unittest.TestCase):
    ROLES = {
        64: {"JUNGLE": 0.9, "TOP": 0.1},
        103: {"MIDDLE": 1.0},
        222: {"BOTTOM": 1.0},
        412: {"UTILITY": 1.0},
        266: {"TOP": 1.0},
    }

    def test_rival_probable(self):
        self.assertEqual(an.rival_probable([103, 64], "JUNGLE", self.ROLES), 64)
        self.assertIsNone(an.rival_probable([103, 222], "JUNGLE", self.ROLES))
        self.assertEqual(an.rival_probable([266, 64, 103, 222, 412], "TOP", self.ROLES), 266)


class Base(unittest.TestCase):
    def test_guardar_y_leer(self):
        b = BaseDuelos(":memory:")
        b.guardar("EUW1_1", [dict(registro(True), puuid="yo")])
        b.guardar("EUW1_2", [dict(registro(False), puuid="otro")])
        self.assertTrue(b.vista("EUW1_1"))
        self.assertEqual(len(b.duelo(131, "JUNGLE", 64)), 2)
        self.assertEqual(len(b.duelo(131, "JUNGLE", 64, excluir={"yo"})), 1)
        self.assertEqual(len(b.de({"yo"}, 131, "JUNGLE")), 1)
        self.assertEqual(b.resumen(), {"partidas": 2, "miradas": 2})

    def test_los_de_un_campeon_de_unos_jugadores(self):
        """Por el índice de jugador y en tandas: con la lista de Challenger de cuatro regiones son miles."""
        b = BaseDuelos(":memory:")
        for i in range(1200):
            b.guardar(f"EUW1_{i}", [dict(registro(i % 2), puuid=f"p{i}")])
        b.guardar("EUW1_otro", [dict(registro(True), a=11, puuid="p1")])  # otro campeón del mismo jugador
        self.assertEqual([r["_p"] for r in b.campeon(131, "JUNGLE", {"p1", None, "nadie"})], ["p1"])
        muchos = {f"p{i}" for i in range(0, 1200, 2)} | {f"q{i}" for i in range(800)}
        self.assertEqual({r["_p"] for r in b.campeon(131, "JUNGLE", muchos)}, {f"p{i}" for i in range(0, 1200, 2)})
        self.assertEqual(b.campeon(131, "TOP", muchos), [])
        self.assertEqual(b.campeon(131, "JUNGLE", set()), [])

    def test_podar_lo_viejo_menos_lo_tuyo(self):
        b = BaseDuelos(":memory:")
        ahora = time.time()
        viejo, limite = ahora - 50 * DIA, ahora - 45 * DIA
        b.guardar("VIEJA", [dict(registro(True), puuid="otro")], cuando=viejo)
        b.guardar("MIA", [dict(registro(True), puuid="yo")], cuando=viejo)
        b.guardar("NUEVA", [dict(registro(False), puuid="otro")], cuando=ahora - DIA)
        b.marcar("INUTIL", False)
        b.marcar("INUTIL_RECIENTE", False)
        # Las partidas se miran después de jugarse: estas tres se miraron hace 50 días.
        b._db.execute("UPDATE vista SET ts=? WHERE id IN ('VIEJA', 'MIA', 'INUTIL')", (viejo,))
        self.assertEqual(b.podar(limite, {"yo"}), (1, 2))
        self.assertEqual(len(b.duelo(131, "JUNGLE", 64)), 2)
        self.assertEqual(len(b.de({"yo"}, 131, "JUNGLE")), 1)  # lo tuyo no caduca
        self.assertFalse(b.vista("VIEJA") or b.vista("INUTIL"))  # el recolector ya no las pide: no hace falta recordarlas
        self.assertTrue(b.vista("MIA") and b.vista("NUEVA") and b.vista("INUTIL_RECIENTE"))
        self.assertEqual(b.podar(limite, {"yo"}), (0, 0))
        b.cerrar()

    def test_los_primeros_minutos_caducan_antes(self):
        b = BaseDuelos(":memory:")
        self.addCleanup(b.cerrar)
        ahora = time.time()
        for id_, dias in (("A", 30), ("B", 5)):
            b.guardar(id_, [dict(registro(True), puuid="otro")], cuando=ahora - dias * DIA, ruta={"v": id_})
        b.guardar("SIN", [dict(registro(True), puuid="otro")])
        self.assertEqual(b.podar(ahora - 45 * DIA, {"yo"}, ahora - 20 * DIA), (0, 0))
        self.assertEqual(list(b.rutas()), [{"v": "B", "plataforma": "B"}])
        self.assertEqual(len(b.duelo(131, "JUNGLE", 64)), 3)  # los duelos siguen

    def test_reducir_una_base_de_antes_de_la_fecha(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "duelos.db"
            vieja = sqlite3.connect(ruta)  # el esquema hasta la 2.1.1: los diez registros, sin fecha
            vieja.executescript(
                """CREATE TABLE reg (id TEXT, pos TEXT, a INTEGER, b INTEGER, puuid TEXT, datos BLOB NOT NULL,
                       PRIMARY KEY (id, pos, a));
                   CREATE INDEX ix_duelo ON reg (a, pos, b);
                   CREATE INDEX ix_puuid ON reg (puuid, a, pos);
                   CREATE TABLE vista (id TEXT PRIMARY KEY, util INTEGER, ts REAL);"""
            )

            def fila(id_, puuid, a=131, b=64, pos="JUNGLE"):
                vieja.execute("INSERT INTO reg VALUES (?,?,?,?,?,?)", (id_, pos, a, b, puuid, empaquetar(registro(True))))
                vieja.execute("INSERT OR REPLACE INTO vista VALUES (?,1,?)", (id_, 1000.0))

            fila("M1", "master")  # Diana de jungla: en tu pool
            fila("M1", "rival", a=64, b=131)  # la otra cara del duelo: no la lee nada
            fila("M2", "master", a=11)  # Master Yi: fuera de tu pool
            fila("TUYA", "yo", a=11)  # tuyo, aunque no sea de tu pool
            fila("TUYA", "de-tu-elo")  # Diana en tu partida: no es de Master+
            fila("REF", "ref", a=11)  # de tu referencia
            vieja.execute("INSERT INTO vista VALUES ('NADA', 0, 2000.0)")
            vieja.commit()
            vieja.close()

            b = BaseDuelos(ruta)
            b.guardar("NUEVA", [dict(registro(True), puuid="otro", a=11)], cuando=3000.0)  # ya guardada con fecha
            self.assertFalse(b.reducir(set(), {"yo"}, set()))  # sin pool no se sabe qué se lee
            self.assertTrue(b.reducir({(131, "JUNGLE")}, {"yo"}, {"ref"}))
            quedan = b._db.execute("SELECT id, puuid, t FROM reg ORDER BY id").fetchall()
            self.assertEqual(
                quedan, [("M1", "master", 1000.0), ("NUEVA", "otro", 3000.0), ("REF", "ref", 1000.0), ("TUYA", "yo", 1000.0)]
            )
            self.assertEqual(b.duelo(131, "JUNGLE", 64), [])  # no se sabe el rango: no cuenta hasta comprobarlo
            self.assertEqual(b.confirmar_de({"master", "nadie"}), 1)
            self.assertEqual(len(b.duelo(131, "JUNGLE", 64)), 1)
            self.assertTrue(b.vista("NADA"))  # lo ya mirado se sigue recordando
            self.assertFalse(b.reducir({(131, "JUNGLE")}, {"yo"}, {"ref"}))  # solo una vez
            self.assertEqual(b._db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            b.cerrar()

    def test_reducir_devuelve_el_espacio_aunque_se_cortara_antes(self):
        with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(almacen, "COMPACTAR_DESDE", 0):
            ruta = Path(carpeta) / "duelos.db"
            b = BaseDuelos(ruta)
            for i in range(300):  # duelos de Master Yi, fuera de tu pool
                b.guardar(f"M{i}", [dict(registro(True), a=11, puuid=f"p{i}")])
            b._db.execute("UPDATE reg SET t = NULL")  # como si fueran de antes de la 2.1.1
            b._db.commit()
            b._reconstruir({(131, "JUNGLE")}, ["yo"], [])  # y la app se hubiera cerrado justo después
            libres = b._db.execute("PRAGMA freelist_count").fetchone()[0]
            self.assertGreater(libres, 0)
            self.assertFalse(b.reducir({(131, "JUNGLE")}, {"yo"}, set()))  # ya no queda nada viejo...
            self.assertEqual(b._db.execute("PRAGMA freelist_count").fetchone()[0], 0)  # ...pero sí se compacta
            self.assertTrue(b.kv_get(base_duelos.MARCA_REDUCIDA))
            b.cerrar()

    def test_una_base_nueva_no_tiene_nada_que_reducir(self):
        b = BaseDuelos(":memory:")
        b.guardar("EUW1_1", [dict(registro(True), puuid="otro")])
        self.assertFalse(b.reducir({(131, "JUNGLE")}, {"yo"}, set()))
        self.assertEqual(len(b.duelo(131, "JUNGLE", 64)), 1)
        b.cerrar()

    def test_fecha_de_la_partida(self):
        self.assertEqual(du.fecha({"info": {"gameStartTimestamp": 1_700_000_000_500, "gameCreation": 1}}), 1_700_000_000.5)
        self.assertEqual(du.fecha({"info": {"gameCreation": 1_700_000_000_000}}), 1_700_000_000)
        self.assertIsNone(du.fecha({"info": {}}))

    def test_pool(self):
        def m(i, campeon, pos):
            return {"id": str(i), "remake": False, "jug": [{"puuid": "yo", "campeon": campeon, "pos": pos}]}

        partidas = [m(i, 131, "JUNGLE") for i in range(6)] + [m(10 + i, 11, "JUNGLE") for i in range(2)]
        self.assertEqual(an.pool_de(partidas, {"yo"}), [(131, "JUNGLE")])


class Recogida(unittest.TestCase):
    """Lo que el recolector guarda y cuándo limpia la base."""

    def recolector(self, pool=((131, "JUNGLE"),), libre=True):
        base = BaseDuelos(":memory:")
        self.addCleanup(base.cerrar)
        return rec.Recolector(
            base,
            str,
            set(),
            pool=lambda: list(pool),
            mis_puuids=lambda: {"yo"},
            cuota_libre=lambda: libre,
            referencias=lambda: [{"puuid": "ref", "region": "europe", "campeon": None}],
        )

    def test_solo_guarda_lo_que_se_lee(self):
        r = self.recolector()
        registros = [
            dict(registro(True), puuid="master"),  # Diana de jungla: tu pool
            dict(registro(False), a=64, b=131, puuid="rival"),  # la otra cara del duelo
            dict(registro(True), a=11, puuid="ref"),  # tu referencia, con lo que juegue
            dict(registro(True), a=11, puuid="yo"),
        ]
        self.assertEqual([x["puuid"] for x in r._lo_que_se_lee(registros, mia=False)], ["master", "ref"])
        self.assertEqual([x["puuid"] for x in r._lo_que_se_lee(registros, mia=True)], ["yo"])

    def test_limpia_solo_cuando_sabe_que_se_lee_y_con_la_cuota_libre(self):
        self.assertFalse(self.recolector(pool=()).limpiar())
        self.assertFalse(self.recolector(libre=False).limpiar())
        r = self.recolector()
        r.base.guardar("VIEJA", [dict(registro(True), puuid="otro")], cuando=time.time() - (rec.DIAS + 1) * DIA)
        r.base.guardar("NUEVA", [dict(registro(True), puuid="otro")])
        with registro_de("deepprep.recolector") as log:
            self.assertTrue(r.limpiar())
        self.assertEqual(len(r.base.duelo(131, "JUNGLE", 64)), 1)
        self.assertIn("fuera 1 registros", log.getvalue())

    def test_lo_cortado_por_la_cuota_no_cuenta_como_visto(self):
        """En tu región, una partida que se deja a medias porque el panel pide la cuota se vuelve a pedir después;
        una que no existe (404, el cliente devuelve None sin cortar) no."""
        libre = [True]
        base = BaseDuelos(":memory:")
        self.addCleanup(base.cerrar)
        r = rec.Recolector(base, str, set(), pool=lambda: [(131, "JUNGLE")], cuota_libre=lambda: libre[0])

        class Cliente:
            region = "europe.api.riotgames.com"
            plataforma = "euw1.api.riotgames.com"

            def partida(self, id_, fondo=False, cancelada=None):
                libre[0] = False  # empieza la selección mientras espera cuota
                return None if cancelada is not None and cancelada() else {"info": {}}

            def linea(self, id_, fondo=False, cancelada=None):
                return None

            def liga_de_elite(self, liga, fondo=False, cancelada=None):
                return self.partida(liga, fondo, cancelada)

        cliente: Any = Cliente()
        r._bajar(cliente, "EUW1_1", mia=True, propia=True)
        self.assertFalse(base.vista("EUW1_1"))
        self.assertEqual(r._semillas(cliente, propia=True), [])
        self.assertIsNone(base.kv_get("ligas:euw1.api.riotgames.com"), "unas ligas a medias no se guardan 24 h")
        # Fuera de tu región no se corta nada: lo que no está, no está.
        r._bajar(cliente, "KR_2", mia=False, propia=False)
        self.assertTrue(base.vista("KR_2"))


if __name__ == "__main__":
    unittest.main()
