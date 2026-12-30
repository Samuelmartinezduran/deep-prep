"""Modo demo: la app con una partida de ejemplo, sin el LoL, sin clave de Riot y sin tocar tus datos.

py -m deepprep --demo (o DeepPrep.exe --demo) abre la ventana de siempre con AppDemo en vez de la app de verdad.
La barra de arriba del panel (web/js/demo.js) cambia de escena: selección de campeón, pantalla de carga, en partida,
revisiones y ajustes. No hay vigía del cliente del LoL, grabación, recolector, actualizaciones, accesos directos ni
arranque con Windows, y ninguna llamada a la API de Riot; solo las imágenes de los campeones salen de Data Dragon
(sin red, el panel funciona igual, sin ellas). Lo que se guarda va a una carpeta temporal nueva (config.carpeta_demo)
que se borra al salir.

Los datos de ejemplo van en esta carpeta, en JSON, y no son de nadie: todos los jugadores son Nombre#DEMO.
- panel.json (pantalla de carga y en partida) y seleccion.json: salen de herramientas/maquetas/partida.json, con los
  rangos, las maestrías y las rachas cambiados; el mapa del jungla rival, el duelo y la tabla de top o bot están inventados.
- partida.json y linea.json: la partida de tests/datos, ya reducida. Las revisiones salen de ahí con el mismo código
  que las de verdad (revision.revisar); revisiones.json dice cuáles hay, sus LP, lo que preveía el panel y la
  comparación con tu referencia, y trae los primeros minutos de esa partida (rutas.extraer) y tus tendencias de la
  temporada (inventadas).
- Tu progreso sale de partidas inventadas (partidas_de_ejemplo) con el mismo cálculo que el de verdad.
- Los duelos de la pestaña Campeones están inventados (_ficha_de_ejemplo); el pool es el de seleccion.json.
- ajustes.json: la configuración con la que empieza (cuentas, reglas, notas y referencias) y las partidas guardadas
  de cada jugador de referencia.
- campeones.json: nombre y clave de cada campeón en Data Dragon, para no pedirlos a la red.
- rival_linea.json: lo que enseña el panel de tu rival de línea si eliges otra posición que la de jungla, y los datos
  destacados de esa partida sin tu duelo de jungla (inventado).
"""

import copy
import json
import logging
import random
import shutil
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .. import analisis as an
from .. import campeones as cp
from .. import config
from .. import progreso as pr
from .. import revision as rv
from ..actualizador import Actualizador
from ..ajustes import Ajustes
from ..app import para_el_modo, sin_arranque_windows
from ..constantes import SOLO_DUO
from ..contraste import contrastar
from ..ddragon import Datos
from ..revisiones import CLAVES_INDICE
from ..riot import Limitador
from ..sesion import ORDEN_POS, plan_de_linea
from ..tipos import Cfg, EstadoVersion, Json, Jugador, Panel, Partida, Resultado, Revision
from ..vigia import FASES

logger = logging.getLogger(__name__)

DATOS_DEMO = Path(__file__).resolve().parent
# Escenas de la partida de ejemplo. Revisiones y Ajustes son pestañas del panel: las abre la barra, sin pasar por aquí.
ESCENAS = ("inicio", "seleccion", "carga", "juego")
ESCENA_INICIAL = "carga"
FASE = {"inicio": "Lobby", "seleccion": "ChampSelect", "carga": "InProgress", "juego": "InProgress"}
MODO = {"inicio": "previa", "seleccion": "previa", "carga": "carga", "juego": "juego"}
# Reloj del juego en la escena «En partida» (segundos); a partir de ahí lo hace avanzar el panel.
RELOJ = 14 * 60 + 5.0
CUENTA = "Driftmark#DEMO"
SIN_GRABACIONES = "Sin grabaciones en la demo"


def leer(nombre: str) -> Any:
    """Uno de los JSON de la demo (de esta carpeta)."""
    return json.loads((DATOS_DEMO / nombre).read_text(encoding="utf-8"))


def borrar_carpeta(carpeta: Path, intentos: int = 10) -> bool:
    """Borra la carpeta de datos de la demo al salir. Solo una de config.carpeta_demo(): nunca otra.

    Devuelve si ya no está. Windows puede tener algo abierto un momento (el antivirus): se reintenta un poco.
    """
    if not config.es_carpeta_demo(carpeta):
        logger.warning("No borro %s: no es una carpeta de la demo", carpeta)
        return False
    for _ in range(intentos):
        shutil.rmtree(carpeta, ignore_errors=True)
        if not carpeta.exists():
            return True
        time.sleep(0.2)
    return False


class SinActualizaciones(Actualizador):
    """La demo no busca versiones nuevas ni apunta qué novedades has visto."""

    def __init__(self) -> None:
        super().__init__(None)

    def arrancar(self) -> None:
        pass

    def novedades(self) -> Json | None:
        return None

    def novedades_vistas(self) -> Resultado:
        return {"ok": True}

    def actualizar_ahora(self) -> Resultado:
        return {"ok": False, "error": "En la demo no se instala nada."}


class ReferenciasDemo:
    """Tus jugadores de referencia sin preguntar a Riot: vale cualquier Nombre#TAG.

    partidas: partidas guardadas de cada jugador ('nombre#tag' en minúsculas); los que no están, sin dato.
    """

    def __init__(self, cfg: Cfg, partidas: Mapping[str, int]) -> None:
        self.cfg = cfg
        self.partidas = partidas

    def resolver_referencia(self, rid: str) -> str:
        nombre, _, tag = rid.partition("#")
        return "" if nombre.strip() and tag.strip() else f"{rid}: las referencias van como Nombre#TAG."

    def partidas_de_referencias(self) -> tuple[dict[str, int | None], int | None]:
        referencias: dict[str, str] = self.cfg.get("referencias") or {}
        perfil: str = self.cfg.get("perfil_base") or ""
        por_campeon = {campeon: self.partidas.get(rid.lower()) for campeon, rid in referencias.items()}
        return por_campeon, self.partidas.get(perfil.lower()) if perfil else None


def partidas_de_ejemplo(ahora: float, n: int) -> list[Partida]:
    """Las clasificatorias inventadas de las que sale tu progreso, de la última a la primera: tú y tu rival de jungla (y en
    una de cada cinco, de mid). Siempre las mismas: el azar va con semilla."""
    azar = random.Random(3)

    def cuenta(media: float) -> int:
        return max(0, round(azar.gauss(media, media**0.5)))

    def jugador(puuid: str, equipo: int, pos: str, gana: bool, medias: Json, minutos: int) -> Jugador:
        ch = {
            "jungleCsBefore10Minutes": max(20, azar.gauss(medias["cs10"], 9)),
            "scuttleCrabKills": cuenta(medias["cangrejos"]),
            "earliestDragonTakedown": max(320, azar.gauss(medias["dragon"], 150)),
        }
        return {
            "puuid": puuid,
            "equipo": equipo,
            "pos": pos,
            "campeon": 131,
            "gana": gana,
            "k": cuenta(8 if gana else 5),
            "a": cuenta(8 if gana else 6),
            "d": cuenta(4.5 if gana else 7),
            "control": cuenta(medias["control"]),
            "cs": round(minutos * azar.gauss(medias["cs"], 0.9)),
            "vision": cuenta(minutos * 0.9),
            "dano": round(minutos * azar.gauss(780, 190)),
            "ch": ch if pos == "JUNGLE" else {},
        }

    partidas: list[Partida] = []
    for i in range(n):
        gana, minutos = azar.random() < 0.52, azar.randint(22, 38)
        pos = "MIDDLE" if i % 5 == 4 else "JUNGLE"
        # Lo que se repite en el ejemplo: menos centinelas de control y el dragón más tarde, pero mejor limpieza.
        mias = {"control": 1.6 if i < 10 else 0.4, "cs": 7.4, "cs10": 71, "cangrejos": 3.4, "dragon": 760}
        suyas = {"control": 1.4, "cs": 6.6, "cs10": 64, "cangrejos": 3.1, "dragon": 640}
        jugadores = [jugador(YO_DEMO, 100, pos, gana, mias, minutos), jugador("rival", 200, pos, not gana, suyas, minutos)]
        jugadores += [dict(j, puuid="", pos="TOP", k=cuenta(9), a=0) for j in jugadores]
        partidas.append(
            {
                "id": f"DEMO_{i}",
                "creacion": int((ahora - (i + 1) * 9 * 3600) * 1000),
                "duracion": minutos * 60,
                "cola": SOLO_DUO,
                "remake": False,
                "jug": jugadores,
            }
        )
    return partidas


YO_DEMO = "yo"
RIVALES_DEMO = (
    *("Talon", "Viego", "Lee Sin", "Graves", "Kha'Zix", "Hecarim", "Nocturne", "Jarvan IV", "Vi", "Zac", "Sejuani", "Ekko"),
    *("Elise", "Nidalee", "Kindred", "Lillia", "Maestro Yi", "Warwick", "Amumu", "Shaco", "Rengar", "Udyr", "Diana", "Gwen"),
)


class AppDemo:
    """Lo mismo que app.App para el servidor y las ventanas (tipos.AppDelPanel), con la partida de ejemplo.

    carpeta: donde va lo que se guarda desde Ajustes (la temporal de la demo). Las herramientas pueden cambiar el panel
    de ejemplo por otro (panel), enseñar unas novedades o una versión nueva lista (novedades, version) y fijar la hora
    de las revisiones (ahora, en segundos) y quitar la barra de escenas (barra).
    """

    def __init__(
        self,
        carpeta: Path,
        *,
        escena: str = ESCENA_INICIAL,
        panel: Panel | None = None,
        novedades: Json | None = None,
        version: EstadoVersion | None = None,
        ahora: float | None = None,
        barra: bool = True,
    ) -> None:
        self.carpeta = carpeta
        campeones = leer("campeones.json")
        self.datos = Datos.fijos(
            campeones["version"], {int(k): {"nombre": n, "clave": c} for k, (n, c) in campeones["campeones"].items()}
        )
        self._por_nombre = {c["nombre"]: i for i, c in self.datos.campeones.items()}
        ajustes = leer("ajustes.json")
        self.cfg: Cfg = copy.deepcopy(config.POR_DEFECTO) | ajustes["config"]
        self.configuracion = config.Configuracion(self.cfg, self._guardar)
        self.actualizador = SinActualizaciones()
        if version:
            self.actualizador.estado = version
        self._ajustes = Ajustes(
            self.configuracion,
            self.datos,
            ReferenciasDemo(self.cfg, ajustes["partidas_de"]),
            self.actualizador,
            sin_arranque_windows,
            lambda nuevo: None,  # el panel lee las notas y las reglas de la configuración cada vez
        )
        self.escena = escena if escena in ESCENAS else ESCENA_INICIAL
        self._panel: Panel = panel or leer("panel.json")
        self._seleccion: Json = leer("seleccion.json")
        self._rival_linea: dict[str, Json] = leer("rival_linea.json")
        # Tu posición en la partida de ejemplo: jungla (Diana) hasta que elijas otra en la pestaña Partida.
        self.rol, self._rol_elegido = "JUNGLE", False
        self._novedades = novedades
        revisiones = leer("revisiones.json")
        self._tendencias: Json = revisiones["tendencias"]
        ahora = time.time() if ahora is None else ahora
        self._revisiones = self._preparar_revisiones(revisiones, ahora)
        self._partidas = partidas_de_ejemplo(ahora, self._tendencias["n"])
        # Un objetivo ya empezado, para que se vea cómo cuenta: puesto hace diez partidas.
        self._objetivo: Json | None = {"pos": "JUNGLE", "id": "control", "meta": 1, "desde": self._partidas[9]["creacion"]}
        self.ultima_consulta = time.time()  # última vez que el panel pidió el estado
        self.barra = barra  # la barra de escenas de la demo (sin ella, para las capturas del README)
        self.al_mostrar: Callable[[], None] | None = None
        self.al_salir: Callable[[], None] | None = None
        self.ventana_visible: Callable[[], bool] | None = None

    def _guardar(self, valores: Cfg) -> None:
        config.escribir_atomico(self.carpeta / "config.json", json.dumps(valores, ensure_ascii=False, indent=2))

    def _preparar_revisiones(self, ejemplo: Json, ahora: float) -> dict[str, Revision]:
        """Las revisiones de ejemplo, de la partida de partida.json vista por cada jugador y fechadas hace un rato."""
        partida, linea = leer("partida.json"), leer("linea.json")
        revisiones: dict[str, Revision] = {}
        for ej in ejemplo["revisiones"]:
            empieza = int((ahora - ej["hace_min"] * 60) * 1000)
            rev = rv.revisar(
                dict(partida, id=ej["id"], creacion=empieza), linea, ej["puuid"], self.datos.nombre, ej["panel"], ej["desfase"]
            )
            if not rev:
                continue
            for i, m in enumerate(rev["muertes"]):
                m["clip"] = f"clip_{i + 1:02d}.mp4"
            ruta = ejemplo["ruta"]
            nombres = [self.datos.nombre(c) for c in ruta["c"]]
            rev["lados"] = contrastar(ej["panel"].get("lados"), ruta, rev["equipo"], nombres)
            rev.update(referencia=ej["referencia"], lp=ej["lp"], carpeta="demo", icono=self.datos.icono(rev["campeon_id"]))
            revisiones[rev["id"]] = rev
        return revisiones

    # --- lo que lee el servidor -------------------------------------------------------------------
    @property
    def fase(self) -> str | None:
        return FASE[self.escena]

    @property
    def modo(self) -> str:
        return MODO[self.escena]

    def elegir_escena(self, escena: str) -> Resultado:
        if escena not in ESCENAS:
            return {"ok": False, "error": "Esa escena no existe."}
        self.escena = escena
        return {"ok": True}

    def panel(self) -> Panel:
        """El panel de la partida de ejemplo con tus notas y tus reglas de ahora (las de Ajustes) y tu posición."""
        equipos = self._panel["equipos"]
        rivales = [self._por_nombre.get(f["campeon"], 0) for f in equipos["rival"]]
        todos = [self._por_nombre.get(f["campeon"], 0) for f in equipos["aliado"]] + rivales
        panel: Panel = {
            "modo": "clasificatoria",  # salvo que el panel de ejemplo diga otra cosa
            "completo": True,
            "rival_linea": None,
            **self._panel,
            "notas": self._ajustes.notas_de(todos, set(rivales)),
            "recordatorios": list(self.cfg.get("recordatorios") or []),
        }
        if not panel["completo"]:  # fuera de la Grieta no hay posiciones que elegir
            return dict(panel, rol={"actual": "", "motivo": "", "elegible": False})
        panel["rol"] = self._rol_ui()
        return panel if self.rol == "JUNGLE" else self._de_linea(panel)

    def _rol_ui(self) -> Json:
        return {"actual": self.rol, "motivo": an.MOTIVOS_ROL["elegido" if self._rol_elegido else "asignado"], "elegible": True}

    def _de_linea(self, panel: Panel) -> Panel:
        """La partida de ejemplo jugando en otra línea: pasas a esa posición (el aliado que la tenía, a la tuya) y el panel
        enseña a tu rival de línea en vez de tu duelo de jungla, que no vale para otra posición."""
        aliados = [dict(f) for f in panel["equipos"]["aliado"]]
        yo = next(f for f in aliados if f.get("soy_yo"))
        otro = next((f for f in aliados if f["rol"] == self.rol), None)
        if otro:
            otro["rol"], otro["rol_txt"] = yo["rol"], yo.get("rol_txt", "")
        yo["rol"], yo["rol_txt"] = self.rol, an.NOMBRE_POS[self.rol]
        aliados.sort(key=lambda f: ORDEN_POS.get(f["rol"], 9))
        rival = next(f for f in panel["equipos"]["rival"] if f["rol"] == self.rol)
        datos = self._rival_linea[self.rol]
        caja = {k: v for k, v in datos.items() if k != "avisos"}
        caja.update(nombre=rival["nombre"], campeon=rival["campeon"], icono=rival["icono"], rol=self.rol, cargando=False)
        return dict(
            panel,
            equipos=dict(panel["equipos"], aliado=aliados),
            rival_linea=caja,
            avisos=datos["avisos"],
            plan=plan_de_linea(self.rol, rival["campeon"], datos["al10"], panel.get("gank"), None),
            duelo=None,
            lados=None,
        )

    def elegir_rol(self, rol: str) -> Resultado:
        if rol not in an.POSICIONES:
            return {"ok": False, "error": "Ese rol no existe."}
        self.rol, self._rol_elegido = rol, True
        return {"ok": True}

    def seleccion(self) -> Json:
        """La selección de campeón de ejemplo (el rival aún no lo ha elegido todo) con tus notas de ahora. El duelo y tu
        pool de ejemplo son de jungla: en otra posición no salen."""
        rivales = [f["campeon"] for f in self._seleccion["historial"]["vs"]]
        mio = self._por_nombre.get(self._seleccion["mio"]["nombre"], 0)
        s = dict(self._seleccion, notas=self._ajustes.notas_de([mio, *rivales], set(rivales)), rol=self._rol_ui(), basico=False)
        if self.rol != "JUNGLE":
            s.update(duelo=None, pool=None, pos=an.NOMBRE_POS[self.rol])
        return s

    def estado(self, contar: bool = True) -> Json:
        if contar:  # el overlay no cuenta como mirar el panel
            self.ultima_consulta = time.time()
        fase = FASE[self.escena]
        en_seleccion = self.escena == "seleccion"
        return {
            "fase": fase,
            "fase_txt": FASES.get(fase, fase),
            "modo": self.modo,
            "reloj": RELOJ if self.escena == "juego" else None,
            "overlay": {"activo": bool(self.cfg.get("overlay", True)), "atajo": self.cfg.get("atajo_overlay", ""), "aviso": ""},
            "cuenta": CUENTA,
            "clave": {"ok": True, "error": ""},  # sin clave de Riot, y sin el aviso de pegarla
            "cuota": {"usadas": 0, "tope": Limitador.LIMITES[1][1], "espera": 0.0},
            "sync": {"hechas": 0, "total": 0},
            "grabacion": None,
            "ultima_revision": None,
            "seleccion": self.seleccion() if en_seleccion else None,
            "apagada": None,
            "recolector": None,
            "version": self.actualizador.estado,
            "novedades": self._novedades,
            # Ya jugando, lo mismo que quita la app de verdad (normas de Riot).
            "panel": None if self.escena in ("inicio", "seleccion") else para_el_modo(self.panel(), self.modo),
            "demo": {"escena": self.escena} if self.barra else None,
        }

    def revisiones(self) -> Json:
        revisiones = sorted(self._revisiones.values(), key=lambda r: r["fecha"], reverse=True)
        lista = [dict({k: r[k] for k in CLAVES_INDICE}, lp=(r.get("lp") or {}).get("cambio"), pos=r["pos"]) for r in revisiones]
        return {
            "lista": lista,
            "tendencias": self._tendencias,
            "muertes": rv.mapa_muertes(revisiones),
            "progreso": self._progreso(),
        }

    def _progreso(self) -> Json:
        return pr.calcular(self._partidas, {YO_DEMO}, [], self._objetivo)

    def campeones(self) -> Json:
        return {
            "pool": [
                {"campeon": f["campeon"], "pos": "JUNGLE", "n": f["yo_n"], "v": f["yo_v"], **self._campeon(f["campeon"])}
                for f in sorted(self._seleccion["pool"]["filas"], key=lambda f: -f["yo_n"])
            ]
        }

    def _campeon(self, c: int) -> Json:
        return {"nombre": self.datos.nombre(c), "icono": self.datos.icono(c)}

    def campeon(self, a: int, pos: str) -> Json:
        """Los rivales de ese campeón, inventados: siempre los mismos, porque el azar va con semilla. En partida no
        salen, como en la app."""
        if self.modo != "previa":
            nada = {"n": 0, "v": 0, "contado": True, "master_n": 0, "master_v": 0, "rivales": []}
            return {"campeon": a, "pos": pos, **self._campeon(a), **nada, "oculto": True}
        mio = next((f for f in self.campeones()["pool"] if f["campeon"] == a), {"n": 0, "v": 0})
        azar = random.Random(a)
        contados: dict[int, list[int]] = {}
        contra: dict[int, list[int]] = {}
        tocan: dict[int, int] = {}
        quedan, ganadas = mio["n"], mio["v"]
        for i, nombre in enumerate(RIVALES_DEMO):
            b = self._por_nombre[nombre]
            if b == a:
                continue
            n = azar.randint(300, 4000)
            contados[b] = [n, round(n * azar.gauss(0.5, 0.025)), round(n * azar.gauss(0, 220)), n]
            tocan[b] = max(1, 3 - i // 4)
            yo_n = min(quedan, azar.randint(0, tocan[b]))
            if yo_n:
                yo_v = max(0, min(ganadas, yo_n, azar.randint(0, yo_n)))
                contra[b] = [yo_n, yo_v]
                quedan, ganadas = quedan - yo_n, ganadas - yo_v
        talon = self._seleccion["duelo"]
        if a == self._por_nombre[talon["a"]]:  # el duelo de ejemplo tiene que decir lo mismo aquí
            b = self._por_nombre[talon["b"]]
            contados[b] = [talon["n"], 101, -40 * talon["n"], talon["n"]]
            suyo = self._seleccion["historial"]["vs_directo"]
            contra[b], tocan[b] = [suyo["n_mio"], suyo["v_mio"]], suyo["n"]
        rivales = [dict(f, **self._campeon(f["campeon"])) for f in cp.filas(contados, contra, tocan)]
        return {
            "campeon": a,
            "pos": pos,
            **self._campeon(a),
            "n": mio["n"],
            "v": mio["v"],
            "contado": True,
            "master_n": sum(x[0] for x in contados.values()),
            "master_v": sum(x[1] for x in contados.values()),
            "rivales": rivales,
            "oculto": False,
        }

    def duelo_de(self, a: int, pos: str, b: int) -> Json | None:
        """El duelo de ejemplo con los nombres de los que elijas: enseña cómo se ve, no cómo es ese duelo. En partida, no."""
        if self.modo != "previa":
            return None
        ejemplo = self._seleccion["duelo"]
        fila = next((f for f in self.campeon(a, pos)["rivales"] if f["campeon"] == b), None)
        if not fila:
            return None
        yo, rival = self._campeon(a), self._campeon(b)
        datos = [
            {k: v.replace(ejemplo["a"], yo["nombre"]).replace(ejemplo["b"], rival["nombre"]) for k, v in x.items()}
            for x in ejemplo["datos"]
        ]
        nombres = {"a": yo["nombre"], "b": rival["nombre"], "icono_a": yo["icono"], "icono_b": rival["icono"]}
        return dict(ejemplo, n=fila["n"], wr=fila["wr"], datos=datos, **nombres)

    def poner_objetivo(self, pos: str, id_: str) -> Resultado:
        self._objetivo = pr.nuevo_objetivo(self._progreso(), pos, id_, int(time.time() * 1000)) if id_ else None
        return {"ok": True}

    def revision(self, id_: str) -> Revision | None:
        rev = self._revisiones.get(id_)
        return dict(rev, video="") if rev else None  # en la demo no hay vídeos que ver

    def ajustes(self) -> Json:
        return self._ajustes.leer()

    def guardar_ajustes(self, cambios: Any) -> Resultado:
        return self._ajustes.guardar(cambios)

    # --- lo que en la demo no se hace -----------------------------------------------------------
    def buscar(self, rid: str) -> Resultado:
        return {"ok": False, "error": "La demo no busca jugadores: eso necesita la API de Riot."}

    def volver(self) -> Resultado:
        return {"ok": True}

    def poner_clave(self, clave: str) -> Resultado:
        return {"ok": False, "error": "La demo no usa clave de Riot."}

    def abrir_carpeta(self, id_: str) -> Resultado:
        return {"ok": False, "error": SIN_GRABACIONES}

    def abrir_clip(self, id_: str, i: Any) -> Resultado:
        return {"ok": False, "error": SIN_GRABACIONES}

    def miniatura(self, id_: str, i: int) -> bytes | None:
        return None  # sin clips: cada muerte enseña su trozo de mapa

    def lista_grabaciones(self) -> Json:
        uso = {"total": 0, "video": 0, "partidas": 0, "con_video": 0}
        return {"lista": [], "uso": uso, "max_gb": self.cfg.get("grabacion_max_gb"), "grabar": False, "demo": True}

    def video(self, nombre: str) -> Json:
        return {"ok": False, "error": SIN_GRABACIONES}

    def borrar_video(self, nombre: str) -> Resultado:
        return {"ok": False, "error": SIN_GRABACIONES}

    def abrir_grabacion(self, nombre: str) -> Resultado:
        return {"ok": False, "error": SIN_GRABACIONES}

    def salir(self) -> Resultado:
        """Cierra la demo (lo pide el botón de Ajustes); al salir se borra su carpeta."""
        if not self.al_salir:
            return {"ok": False, "error": "Sin ventanas no puedo cerrarme desde aquí."}
        threading.Timer(0.5, self.al_salir).start()
        return {"ok": True}
