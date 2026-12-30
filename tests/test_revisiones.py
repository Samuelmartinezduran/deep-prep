"""El revisor de la partida al acabar (revisiones.Revisor): lo que guarda, junto a la grabación y en la caché, los LP, los
clips de tus muertes y los rellenos de las revisiones de antes. Con una partida real anonimizada y Riot de mentira."""

import copy
import gzip
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from deepprep import revisiones
from deepprep.riot import ClaveInvalida, ErrorRiot
from tests import registro_de
from tests.test_app import DATOS, RiotFalso, montar


def cargar(nombre: str) -> Any:
    with gzip.open(DATOS / nombre, "rt", encoding="utf-8") as f:
        return json.load(f)


PARTIDA, LINEA = cargar("partida.json.gz"), cargar("linea.json.gz")
DIANA = next(p for p in PARTIDA["info"]["participants"] if p["championId"] == 131)
ID = PARTIDA["metadata"]["matchId"]


class Revisor(unittest.TestCase):
    def setUp(self):
        self.app, self.riot, _ = montar()
        self.riot.crudo, self.riot.crudo_linea = copy.deepcopy(PARTIDA), copy.deepcopy(LINEA)
        self.revisor = self.app.revisor
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.carpeta = Path(d.name) / "2026-11-30_partida1"
        self.carpeta.mkdir()

    def revisar(self, carpeta=None, panel=None, intentos=1):
        return self.revisor.revisar(123, DIANA["puuid"], panel or {"gank": None, "lineas": []}, carpeta, intentos, pausa=0)

    def test_con_grabacion_guarda_junto_al_video_y_hace_los_clips(self):
        inicio = PARTIDA["info"]["gameStartTimestamp"] / 1000
        (self.carpeta / "r01_seg_000.mkv").write_bytes(b"")
        (self.carpeta / "series.json").write_text(json.dumps({"1": inicio - 30}), encoding="utf-8")
        hechos = threading.Event()
        with mock.patch.object(revisiones.Revisor, "hacer_clips", side_effect=lambda *a: hechos.set()) as clips:
            rev = self.revisar(self.carpeta, panel={"gank": None, "lineas": [], "equipos": {}})
            self.assertTrue(hechos.wait(5))
        self.assertEqual(clips.call_args.args, (ID, {1: 30}))  # 30 s de pantalla de carga grabados
        self.assertEqual((rev["desfase"], rev["carpeta"]), ({"1": 30}, str(self.carpeta)))
        guardada = json.loads((self.carpeta / "revision.json").read_text(encoding="utf-8"))
        self.assertEqual((guardada["id"], guardada["desfase"]), (ID, {"1": 30}))
        self.assertEqual(json.loads((self.carpeta / "panel.json").read_text(encoding="utf-8"))["equipos"], {})

    def test_si_no_se_puede_escribir_junto_al_video_la_revision_sigue(self):
        with registro_de("deepprep.revisiones") as log:
            rev = self.revisar(self.carpeta / "ya-no-existe")
        self.assertEqual(self.revisor.una(ID)["id"], rev["id"])
        self.assertIn("No se pudo guardar la revisión junto a la grabación", log.getvalue())
        self.assertIn("No se pudo guardar el panel junto a la grabación", log.getvalue())

    def test_si_riot_falla_se_reintenta(self):
        llamadas = []
        original = RiotFalso.partida

        def partida(riot, id_, **kw):
            llamadas.append(id_)
            if len(llamadas) == 1:
                raise ErrorRiot("503 en /lol/match/v5")
            return original(riot, id_, **kw)

        with mock.patch.object(RiotFalso, "partida", partida), registro_de("deepprep.revisiones") as log:
            rev = self.revisar(intentos=2)
        self.assertEqual((rev["id"], len(llamadas)), (ID, 2))
        self.assertIn("503", log.getvalue())
        self.assertEqual(self.revisor.revisando, 0)

    def pendiente(self, game_id=123):
        """Acaba una partida, pero su hilo no llega a correr (la app se cierra justo entonces)."""
        with mock.patch.object(revisiones.threading, "Thread"):
            self.revisor.en_segundo_plano(game_id, DIANA["puuid"], {"gank": None, "lineas": []}, None)

    def otra_copia(self):
        """La app que se abre después, con la misma cache.db."""
        app, riot, _ = montar(cache=self.app.cache)
        riot.crudo, riot.crudo_linea = copy.deepcopy(PARTIDA), copy.deepcopy(LINEA)
        riot.crudo["metadata"]["matchId"] = "EUW1_123"
        return app.revisor, riot

    def reanudar(self, revisor):
        """reanudar() con sus hilos hechos aquí mismo. Devuelve las esperas entre intentos."""

        def hilo(target, args, **kw):
            return mock.Mock(start=lambda: target(*args))

        with (
            mock.patch.object(revisiones.threading, "Thread", side_effect=hilo),
            mock.patch.object(revisiones.time, "sleep") as dormir,
        ):
            revisor.reanudar()
        return dormir.call_count

    def test_la_revision_que_falta_sigue_al_volver_a_abrir_la_app(self):
        self.pendiente()
        revisor, _ = self.otra_copia()
        self.reanudar(revisor)
        self.assertEqual(revisor.una("EUW1_123")["campeon"], "Campeón 131")
        self.assertEqual((revisor._pendientes(), revisor.revisando), ({}, 0))

    def test_la_pendiente_se_reintenta_de_tanto_en_tanto_y_caduca(self):
        self.pendiente()
        revisor, riot = self.otra_copia()
        riot.crudo = None  # Riot no la publica
        self.assertEqual(self.reanudar(revisor), revisiones.INTENTOS - 1)
        self.assertIn("EUW1_123", revisor._pendientes())
        self.assertEqual(self.reanudar(revisor), 0)
        with mock.patch.object(revisor, "_lanzar") as lanzar:
            revisor.reanudar()
            lanzar.assert_not_called()  # acaba de intentarse
            ahora = revisiones.time.time()
            with mock.patch.object(revisiones.time, "time", return_value=ahora + revisiones.CADA_REINTENTO_S + 5):
                revisor.reanudar()
            lanzar.assert_called_once_with("EUW1_123", 1)
            with mock.patch.object(revisiones.time, "time", return_value=ahora + revisiones.CADUCA_PENDIENTE_S + 5):
                revisor.reanudar()
        self.assertEqual(revisor._pendientes(), {})

    def test_con_la_clave_caducada_se_reintenta(self):
        original, fallos = RiotFalso.partida, [ClaveInvalida("403"), None]

        def partida(riot, id_, **kw):
            fallo = fallos.pop(0)
            if fallo:
                raise fallo
            return original(riot, id_, **kw)

        with mock.patch.object(RiotFalso, "partida", partida), registro_de("deepprep.revisiones"):
            self.assertEqual(self.revisar(intentos=2)["id"], ID)

    def test_con_una_clave_de_otra_aplicacion_vale_tu_puuid_de_ahora(self):
        self.app.cuentas.clear()
        self.app.cuentas["puuid-viejo"] = "Diana#EUW"
        with mock.patch.object(revisiones.threading, "Thread"):
            self.revisor.en_segundo_plano(123, "puuid-viejo", {"gank": None, "lineas": []}, None)
        revisor, _ = self.otra_copia()
        revisor.cuentas.clear()
        revisor.cuentas[DIANA["puuid"]] = "Diana#EUW"
        self.reanudar(revisor)
        self.assertIsNotNone(revisor.una("EUW1_123"))

    def test_la_clave_cambia_mientras_se_espera_a_riot(self):
        """Tu PUUID se busca con la partida ya publicada. Si aún no se sabe el nuevo, la revisión no se pierde."""
        revisor, riot = self.otra_copia()
        cuentas = revisor.cuentas
        original = riot.partida

        for apuntada in ("Diana#EUW", ""):  # sin nombre: acabó justo mientras se comprobaba la clave nueva
            with self.subTest(apuntada):
                revisor.cache.vaciar()
                revisor.cache.kv_set("revisiones", [])
                cuentas.clear()
                cuentas["puuid-viejo"] = apuntada
                with mock.patch.object(revisiones.threading, "Thread"):
                    revisor.en_segundo_plano(123, "puuid-viejo", {"gank": None, "lineas": []}, None)
                revisor._en_marcha.clear()
                cuentas.clear()
                with registro_de("deepprep.revisiones"):
                    self.reanudar(revisor)
                self.assertIn("EUW1_123", revisor._pendientes())
                self.assertFalse(revisor._hecha("EUW1_123"))

                cuentas["puuid-viejo"] = apuntada

                def partida(id_, **kw):
                    cuentas.clear()
                    cuentas.update({"puuid-dos": "Dos#EUW", DIANA["puuid"]: "Diana#EUW"})
                    return original(id_, **kw)

                revisor.reintentar_ya()
                with mock.patch.object(riot, "partida", partida):
                    self.reanudar(revisor)
                self.assertTrue(revisor._hecha("EUW1_123"))
                self.assertEqual(revisor._pendientes(), {})

    def test_un_remake_deja_de_estar_pendiente(self):
        self.pendiente()
        revisor, riot = self.otra_copia()
        for p in riot.crudo["info"]["participants"]:
            p["gameEndedInEarlySurrender"] = True
        self.reanudar(revisor)
        self.assertEqual((revisor._pendientes(), revisor._hecha("EUW1_123")), ({}, False))

    def test_si_la_partida_seguia_vale_lo_del_final_de_verdad(self):
        """Se dio por acabada antes de tiempo: se revisa con el panel y la grabación del último final."""
        self.pendiente()
        revisor, riot = self.otra_copia()
        original = riot.partida
        segunda: dict[str, Any] = {"gank": None, "lineas": [], "equipos": {"aliado": []}}

        def partida(id_, **kw):
            revisor.en_segundo_plano(123, DIANA["puuid"], segunda, self.carpeta)
            return original(id_, **kw)

        with (
            mock.patch.object(riot, "partida", partida),
            mock.patch.object(revisor, "_revisar_partida", wraps=revisor._revisar_partida) as hecha,
        ):
            self.reanudar(revisor)
        self.assertEqual(hecha.call_args.args[3:], (segunda, self.carpeta))

    def test_si_acaba_de_verdad_al_agotarse_los_intentos_no_espera_media_hora(self):
        self.pendiente()
        revisor, riot = self.otra_copia()

        def partida(id_, **kw):
            with mock.patch.object(revisiones.time, "time", return_value=time.time() + 5):
                revisor.en_segundo_plano(123, DIANA["puuid"], {}, None)

        with mock.patch.object(riot, "partida", partida):
            self.reanudar(revisor)
        with mock.patch.object(revisor, "_lanzar") as lanzar:
            revisor.reanudar()
        lanzar.assert_called_once_with("EUW1_123", revisiones.INTENTOS)

    def test_dos_revisiones_a_la_vez_no_se_pisan_en_el_indice(self):
        rev = self.revisar()
        self.app.cache.kv_set("revisiones", [])
        leer, los_dos = self.app.cache.kv_get, threading.Barrier(2)

        def a_la_vez(clave, *a, **kw):
            valor = leer(clave, *a, **kw)
            if clave == "revisiones":
                try:  # ninguna sigue hasta que la otra también lo ha leído (con cerrojo, eso no pasa)
                    los_dos.wait(0.2)
                except threading.BrokenBarrierError:
                    pass
            return valor

        with mock.patch.object(self.app.cache, "kv_get", a_la_vez):
            hilos = [threading.Thread(target=self.revisor.guardar, args=(dict(rev, id=x),)) for x in ("A", "B")]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join(5)
        self.assertEqual({f["id"] for f in leer("revisiones")}, {"A", "B"})

    def test_el_mismo_fin_visto_dos_veces_no_la_revisa_dos_veces(self):
        with mock.patch.object(revisiones.threading, "Thread") as hilo:
            for _ in range(2):
                self.revisor.en_segundo_plano(123, DIANA["puuid"], {}, None)
        hilo.assert_called_once()
        self.assertEqual(len(self.revisor._pendientes()), 1)

    def test_un_remake_no_se_revisa(self):
        for p in self.riot.crudo["info"]["participants"]:
            p["gameEndedInEarlySurrender"] = True
        self.assertIsNone(self.revisar())
        self.assertIsNone(self.revisor.una(ID))

    def test_lp_ganados_o_perdidos(self):
        antes = {"nivel": "diamond", "rank": "IV", "lp": 0, "v": 72, "d": 64}  # una partida antes que la de Riot
        panel = {"equipos": {"aliado": [{"soy_yo": False}, {"soy_yo": True, "liga": {"solo": antes}}]}}
        self.assertEqual(self.revisor.cambio_lp("yo", panel, 420), {"lp": 18, "nivel": "diamond", "rank": "IV", "cambio": 18})
        # Sin la de antes, o si no es de justo una partida atrás, la de ahora no es la de esta partida.
        self.assertIsNone(self.revisor.cambio_lp("yo", None, 420))
        for d in (60, 65):  # ya has jugado más, o Riot aún no la ha contado
            otra = {"equipos": {"aliado": [{"soy_yo": True, "liga": {"solo": dict(antes, d=d)}}]}}
            self.assertIsNone(self.revisor.cambio_lp("yo", otra, 420), d)
        self.assertIsNone(self.revisor.cambio_lp("yo", panel, 400))  # una normal no tiene LP
        with mock.patch.object(RiotFalso, "ligas", return_value=[]):
            self.assertIsNone(self.revisor.cambio_lp("yo", panel, 420))  # sin clasificar en esa cola
        with mock.patch.object(RiotFalso, "ligas", side_effect=ErrorRiot("caído")), registro_de("deepprep.revisiones"):
            self.assertIsNone(self.revisor.cambio_lp("yo", panel, 420))

    def test_los_clips_esperan_a_que_acabe_otra_partida(self):
        rev = self.revisar()
        rev["carpeta"] = str(self.carpeta)
        self.revisor.guardar(rev)
        jugando = iter([True, True, False])
        self.revisor._en_partida = lambda: next(jugando, False)
        clip = self.carpeta / "muertes" / "01.mp4"
        hechos: list[int] = []

        def recortar(ffmpeg, carpeta, i, muerte, desfase):
            hechos.append(i)
            return clip if i == 0 else None

        with (
            mock.patch.object(revisiones, "buscar_ffmpeg", return_value="ffmpeg.exe"),
            mock.patch.object(revisiones.clips, "recortar", side_effect=recortar),
            mock.patch.object(revisiones.time, "sleep") as dormir,
        ):
            self.revisor.hacer_clips(ID, {1: 30})
        self.assertEqual(dormir.call_count, 2)  # dos veces esperó a que acabara la otra partida
        self.assertEqual(hechos, list(range(len(rev["muertes"]))))
        guardada = self.revisor.una(ID)
        self.assertEqual(guardada["muertes"][0]["clip"], str(clip))
        self.assertNotIn("clip", guardada["muertes"][1])

    def test_sin_ffmpeg_o_sin_revision_no_hay_clips(self):
        with (
            mock.patch.object(revisiones, "buscar_ffmpeg", return_value=None),
            mock.patch.object(revisiones.clips, "recortar") as r,
        ):
            self.revisor.hacer_clips(ID, {1: 0})
        with (
            mock.patch.object(revisiones, "buscar_ffmpeg", return_value="ffmpeg.exe"),
            mock.patch.object(revisiones.clips, "recortar") as r,
        ):
            self.revisor.hacer_clips("NO_EXISTE", {1: 0})
        r.assert_not_called()

    def test_abrir_un_clip_o_la_carpeta(self):
        rev = self.revisar()
        clip = self.carpeta / "01.mp4"
        clip.write_bytes(b"mp4")
        rev["muertes"][0]["clip"] = str(clip)
        rev["carpeta"] = str(self.carpeta)
        self.revisor.guardar(rev)
        with mock.patch.object(revisiones.os, "startfile", create=True) as abrir:
            self.assertEqual(self.revisor.abrir_clip(ID, 0), {"ok": True})
            self.assertEqual(self.revisor.abrir_carpeta(ID), {"ok": True})
            for malo in (1, -1, 99, "0", None):  # sin clip, fuera de la lista o que no es un número
                self.assertFalse(self.revisor.abrir_clip(ID, malo)["ok"], malo)
            self.assertFalse(self.revisor.abrir_clip("NO_EXISTE", 0)["ok"])
            self.assertFalse(self.revisor.abrir_carpeta("NO_EXISTE")["ok"])
        self.assertEqual([c.args[0] for c in abrir.call_args_list], [clip, self.carpeta])

    def test_la_miniatura_de_un_clip(self):
        rev = self.revisar()
        clip = self.carpeta / "01_9-45.mp4"
        rev["muertes"][0]["clip"] = str(clip)
        self.revisor.guardar(rev)
        self.assertIsNone(self.revisor.miniatura(ID, 0))  # el clip ya no está
        clip.write_bytes(b"mp4")
        with mock.patch.object(revisiones, "buscar_ffmpeg", return_value=None):
            self.assertIsNone(self.revisor.miniatura(ID, 0))

        def ffmpeg(orden, **kw):
            Path(orden[-1]).write_bytes(b"jpg")

        with (
            mock.patch.object(revisiones, "buscar_ffmpeg", return_value="ffmpeg.exe"),
            mock.patch.object(revisiones.clips.subprocess, "run", side_effect=ffmpeg) as run,
        ):
            self.assertEqual(self.revisor.miniatura(ID, 0), b"jpg")
            self.assertEqual(self.revisor.miniatura(ID, 0), b"jpg")  # la segunda, de disco
            self.assertIsNone(self.revisor.miniatura(ID, 1))  # esa muerte no tiene clip
        self.assertEqual(run.call_count, 1)
        self.assertEqual(sorted(p.name for p in self.carpeta.glob("01_*")), ["01_9-45.jpg", "01_9-45.mp4"])

    def test_si_ffmpeg_no_puede_no_queda_una_miniatura_a_medias(self):
        clip = self.carpeta / "01.mp4"
        clip.write_bytes(b"roto")

        def ffmpeg(orden, **kw):
            Path(orden[-1]).write_bytes(b"medio")
            raise revisiones.clips.subprocess.CalledProcessError(1, "ffmpeg")

        with mock.patch.object(revisiones.clips.subprocess, "run", side_effect=ffmpeg), registro_de("deepprep.clips"):
            self.assertIsNone(revisiones.clips.miniatura("ffmpeg.exe", clip))
        self.assertEqual(list(self.carpeta.glob("*.jpg")), [])

    def test_rellenar_las_revisiones_de_antes(self):
        """Las de antes del mapa de muertes no guardaban dónde moriste, y las de antes de la 2.1 la diferencia de oro."""
        self.app.cuentas[DIANA["puuid"]] = "Diana#DEMO"  # tu cuenta: la que jugó la partida
        rev = self.revisar()
        completa = copy.deepcopy(rev)
        del rev["equipo"], rev["dif_oro"], rev["recorrido"]
        for m in rev["muertes"]:
            m.pop("x", None)
            m.pop("y", None)
        self.app.cache.kv_set(f"revision:{ID}", rev)
        for marca in ("relleno_muertes_v1", "relleno_oro_v1", "relleno_recorrido_v1"):
            self.app.cache.kv_set(marca, False)
        with mock.patch.object(RiotFalso, "linea", side_effect=ErrorRiot("sin cuota")), registro_de("deepprep.revisiones"):
            self.revisor.rellenar()
        self.assertFalse(self.app.cache.kv_get("relleno_muertes_v1"))  # sin red no cuenta como hecho
        self.revisor.rellenar()
        self.revisor.rellenar_oro()
        with mock.patch.object(RiotFalso, "linea", side_effect=ErrorRiot("sin cuota")), registro_de("deepprep.revisiones"):
            self.revisor.rellenar_recorrido()
        self.assertFalse(self.app.cache.kv_get("relleno_recorrido_v1"))
        self.revisor.rellenar_recorrido()
        rellena = self.revisor.una(ID)
        self.assertEqual(rellena["equipo"], completa["equipo"])
        self.assertEqual([(m["x"], m["y"]) for m in rellena["muertes"]], [(m["x"], m["y"]) for m in completa["muertes"]])
        self.assertEqual(rellena["dif_oro"], completa["dif_oro"])
        self.assertEqual(rellena["recorrido"], completa["recorrido"])
        self.assertTrue(self.app.cache.kv_get("relleno_muertes_v1") and self.app.cache.kv_get("relleno_oro_v1"))
        with mock.patch.object(RiotFalso, "linea") as linea:  # hecho una vez, no se vuelve a pedir nada
            self.revisor.rellenar()
            self.revisor.rellenar_oro()
            self.revisor.rellenar_recorrido()
        linea.assert_not_called()

    def test_la_referencia_de_una_partida_rara_no_rompe_la_revision(self):
        self.assertIsNone(self.revisor._referencia({"info": {}}, LINEA, DIANA["puuid"]))
        self.assertIsNone(self.revisor._referencia(PARTIDA, LINEA, "puuid-de-nadie"))

    def test_desfase(self):
        self.assertIsNone(revisiones.desfase(None, 1))
        self.assertIsNone(revisiones.desfase(self.carpeta, None))
        self.assertIsNone(revisiones.desfase(self.carpeta, 1_000_000))  # sin trozos
        (self.carpeta / "r01_seg_000.mkv").write_bytes(b"")
        (self.carpeta / "r02_seg_000.mkv").write_bytes(b"")
        (self.carpeta / "series.json").write_text(json.dumps({"1": 940, "2": 1300}), encoding="utf-8")
        # La segunda serie empezó ya jugando (ffmpeg se relanzó): su desfase es negativo.
        self.assertEqual(revisiones.desfase(self.carpeta, 1_000_000), {1: 60, 2: -300})


if __name__ == "__main__":
    unittest.main()
