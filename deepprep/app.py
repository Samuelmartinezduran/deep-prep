"""Núcleo: junta las piezas de la app y da el estado al panel, al overlay y a las ventanas.

Cada pieza hace una cosa y App las conecta:
- cuentas.Cuentas: la clave de la API y tus cuentas.
- partidas.Partidas: partidas y líneas de tiempo (sin pedir dos veces la misma) y tu historial de la temporada.
- comparador.Comparador: tus duelos medidos en partidas de Master+ y con quién te comparas.
- vigia.Vigia y vigia.Sesiones: el cliente del LoL y qué partida enseña el panel.
- seleccion.Seleccion: lo que se enseña en la selección de campeón.
- revisiones.Revisor: la revisión de tu partida al acabar, los LP y los clips.
- ajustes.Ajustes: lo que se cambia desde el panel.
- grabaciones.Grabaciones: tus partidas grabadas, para verlas en la app y borrar su vídeo.
"""

import logging
import threading
import time
from collections.abc import Callable, Collection, Iterable
from pathlib import Path
from typing import Any

from . import actualizador, calculadora, config, inicio_windows, lcu
from . import analisis as an
from . import recolector as rec
from .ajustes import Ajustes
from .base_duelos import BaseDuelos
from .cache import Cache
from .campeones import Campeones
from .comparador import Comparador
from .cuentas import Cuentas
from .ddragon import Datos
from .grabacion import Grabador, carpeta_base, carpeta_en_curso, ventana_juego
from .grabaciones import Grabaciones
from .overlay import MODO_SIN_BORDES, modo_ventana
from .partidas import Partidas
from .revisiones import Revisor
from .riot import ClaveInvalida, Cliente, ErrorRiot
from .seleccion import Seleccion
from .sesion import Sesion
from .tipos import Cancelada, Json, Linea, Panel, Partida, Resultado, Revision, Sync
from .trabajo import Cola
from .vigia import EN_JUEGO, FASES, PARTIDA_CERCA, Sesiones, Vigia

logger = logging.getLogger(__name__)

# cache.db: cada cuánto se quita lo que ya no sirve (Cache.podar), y qué es «ya no sirve».
CADA_PODA_S = 24 * 3600
REINTENTO_PODA_S = 3600  # sin saber aún cuáles son todas tus cuentas
DIAS_PARTIDAS_AJENAS = 90  # las partidas de otros jugadores, de su historial en partidas tuyas ya pasadas
DIAS_KV = 2  # lo que caduca en horas (ligas, maestrías, listas de partidas)
# Cada cuánto se mira si hay datos nuevos de Data Dragon (si no han caducado, no se pide nada: ddragon.Datos.refrescar).
CADA_DATOS_S = 3600
# Contar las partidas de duelos.db es leer entera la tabla de las ya miradas (unos 170 MB), y solo sale en /api/estado.
CADA_RESUMEN_S = 3600
# Lo que el recolector deja de pedir a Riot cada vez que el vigía ve que se está jugando (mira cada 2,5 s).
FRENO_RECOLECTOR_S = 10.0


def sin_ventana_del_juego() -> bool:
    """Para las pruebas y la demo: no miran si en este PC se está jugando de verdad."""
    return False


def sin_arranque_windows(encendido: bool) -> str:
    """Para las pruebas, las herramientas y la demo: el arranque con Windows no se toca."""
    return ""


def para_el_modo(panel: Panel, modo: str) -> Panel:
    """Con el juego ya empezado (modo 'juego'), solo datos: fuera el plan y los veredictos de línea.

    Riot no permite que una app saque conclusiones por el jugador durante la partida; antes de empezar
    (selección y pantalla de carga) sí se pueden enseñar. Lo usan la app y la demo. El panel no se toca: sale otro.
    """
    if modo != "juego":
        return panel
    # Los colores de alerta también son una lectura: en juego todo va en neutro.
    jungla = panel.get("jungla")
    if jungla:
        # El mapa de dónde suele estar en los primeros minutos se queda fuera: ya jugando, se parecería a seguirle.
        jungla = dict(jungla, tarjetas=[dict(t, tono="neutro") for t in jungla["tarjetas"]], mapa={})
    extra: Panel = {}
    # Las etiquetas de los diez, igual: la palabra se queda, el verde y el rojo no. (El de sus % lo quita vistas.py.)
    if equipos := panel.get("equipos"):
        extra["equipos"] = {
            lado: [dict(f, etiquetas=[dict(t, tono="neutro") for t in f.get("etiquetas") or []]) for f in filas]
            for lado, filas in equipos.items()
        }
    rival_linea = panel.get("rival_linea")
    if rival_linea:
        extra["rival_linea"] = dict(rival_linea, tarjetas=[dict(t, tono="neutro") for t in rival_linea["tarjetas"]])
    return dict(
        panel,
        plan=[],
        lineas=[dict(l, veredicto="", tono="neutro") for l in panel["lineas"]],
        avisos=[dict(a, tono="neutro") for a in panel["avisos"]],
        jungla=jungla,
        # Ir a top o a bot: cifras de antes de empezar, de los dos lados y ya sin colores. Riot deja enseñarlas.
        lados=calculadora.sin_colores(lados) if (lados := panel.get("lados")) else None,
        duelo=None,  # lo que hacen los que ganan el duelo es una lectura: solo antes de empezar
        **extra,
    )


class App:
    """La app: sus piezas y lo que piden el servidor del panel, las ventanas, el overlay y el actualizador.

    Las piezas de fuera (configuración, caché, datos de campeones, API de Riot, cliente del LoL, base de duelos,
    grabador) llegan hechas: las de verdad salen de crear_app(); las pruebas pasan las suyas. videos: la carpeta de las
    partidas grabadas (si no, Vídeos\\LoL-coach).
    arranque_windows(encendido) pone o quita el arranque con Windows (devuelve un texto de error o ''). ventana_juego():
    si la ventana del juego está abierta en este PC.
    """

    def __init__(
        self,
        configuracion: config.Configuracion,
        *,
        cache: Cache,
        datos: Datos,
        cliente: Cliente,
        cliente_lol: lcu.Cliente,
        duelos: BaseDuelos,
        grabador: Grabador | None = None,
        videos: Path | None = None,
        arranque_windows: Callable[[bool], str] = sin_arranque_windows,
        ventana_juego: Callable[[], bool] = sin_ventana_del_juego,
    ) -> None:
        self.configuracion = configuracion
        self.cfg = configuracion.valores
        self.grabador = grabador
        self.cache = cache
        self.datos = datos
        self.cliente = cliente
        self.lcu = cliente_lol
        self.duelos = duelos  # duelos de Master+ (lo llena el recolector)
        self.cola = Cola(al_fallar=self._fallo_tarea)
        self.recolector: rec.Recolector | None = None
        self.actualizador = actualizador.Actualizador(self)
        # Tu posición en esta partida si la eliges a mano en la pestaña Partida; '' hasta entonces (se olvida al
        # empezar la siguiente selección).
        self.rol_elegido = ""
        self.grabaciones = Grabaciones(videos or carpeta_base(), en_curso=carpeta_en_curso)
        self._crear_piezas(arranque_windows, ventana_juego)
        self.ultima_consulta = time.time()  # última vez que el panel pidió el estado
        self.al_mostrar: Callable[[], None] | None = None  # lo pone la ventana principal: otra copia arrancada pide enseñarla
        self.al_salir: Callable[[], None] | None = None  # lo ponen las ventanas: cierra la app del todo
        self.ventana_visible: Callable[[], bool] | None = None  # lo ponen las ventanas: ¿está la principal a la vista?
        self._resumen_duelos: tuple[float, Json] = (0.0, {})  # (cuándo se contó, cuántas partidas tiene duelos.db)
        self._ventana_juego: tuple[float, str | None] = (0.0, None)  # (cuándo se leyó, WindowMode del juego)
        self._arranco = False  # arrancar() ya se llamó (las pruebas usan la app sin arrancarla)
        self._podada = 0.0  # última vez que se podó cache.db
        self._datos_mirados = time.time()  # última vez que se miró si había datos nuevos de Data Dragon

    def _crear_piezas(self, arranque_windows: Callable[[bool], str], ventana_juego: Callable[[], bool]) -> None:
        """Las piezas de la app, cada una con lo que necesita de las demás."""
        configuracion, cache, datos, cliente, duelos = self.configuracion, self.cache, self.datos, self.cliente, self.duelos
        self.mis_cuentas = Cuentas(configuracion, cache, cliente, al_recuperar_clave=self._clave_recuperada)
        self.partidas = Partidas(cache, cliente, self.cuentas, self.cfg["inicio_temporada"])
        self.comparador = Comparador(self.cfg, duelos, cliente, datos, self.cuentas, self.partidas)
        self.calculadora = calculadora.Calculadora(duelos, plataforma=lambda: self.cfg["plataforma"])
        self.pool = Campeones(duelos, datos, self.cuentas, self.partidas)
        self._ajustes = Ajustes(
            configuracion, datos, self.comparador, self.actualizador, arranque_windows, self._ajustes_guardados
        )
        self.revisor = Revisor(
            cache, cliente, datos, duelos, self.comparador, self.cuentas, self.partidas, en_partida=lambda: self.fase in EN_JUEGO
        )
        self.sesiones = Sesiones(
            lambda juego, yo, origen: Sesion(self, juego, yo, origen), cliente, self.mis_cuentas, self._partida_terminada
        )
        self._seleccion = Seleccion(
            self.lcu,
            datos,
            self.cuentas,
            self.partidas,
            self.comparador,
            self.notas_de,
            rol_de_hoy=self.rol_de_hoy,
            al_empezar=self._nueva_seleccion,
        )
        self.vigia = Vigia(
            self.lcu,
            cliente,
            configuracion,
            self.mis_cuentas,
            self.sesiones,
            self._seleccion,
            grabador=lambda: self.grabador,
            al_ver_cliente=self._al_ver_cliente,
            ventana_juego=ventana_juego,
        )

    # --- lo que llevan las piezas ---------------------------------------------------------------
    @property
    def cuentas(self) -> dict[str, str]:
        """Tus cuentas: puuid -> 'Nombre#TAG'."""
        return self.mis_cuentas.propias

    @property
    def error_clave(self) -> str:
        return self.mis_cuentas.error_clave

    @property
    def fase(self) -> str | None:
        return self.vigia.fase

    @property
    def modo(self) -> str:
        return self.vigia.modo

    @property
    def jugando(self) -> bool:
        """Desde que empieza la carga hasta que acaba la partida, se vea o no el cliente."""
        return self.fase in EN_JUEGO or self.modo != "previa"

    @property
    def reloj(self) -> float | None:
        return self.vigia.reloj

    @property
    def reloj_leido(self) -> float:
        """Cuándo se leyó el reloj (time.time()): desde entonces ha seguido andando."""
        return self.vigia.reloj_leido

    @property
    def cuenta_activa(self) -> str | None:
        return self.vigia.cuenta_activa

    @property
    def sesion(self) -> Sesion | None:
        return self.sesiones.actual

    @property
    def seleccion(self) -> Json | None:
        return self._seleccion.actual

    @property
    def sync(self) -> Sync:
        return self.partidas.sync

    @property
    def revisando(self) -> int:
        return self.revisor.revisando

    @property
    def ultima_revision(self) -> str | None:
        return self.revisor.ultima

    # --- arranque ---------------------------------------------------------------------
    def arrancar(self) -> None:
        self._arranco = True
        # Sin esperar a Riot, que sin red tarda (y la ventana con él): la clave la prueba el hilo «riot» (Cuentas.poner_al_dia).
        self.mis_cuentas.cargar_conocidas()
        threading.Thread(target=self._bucle, args=(self._vigilar, 2.5), name="vigia", daemon=True).start()
        threading.Thread(target=self._bucle, args=(self.vigia.preguntar_a_riot, 2.5), name="riot", daemon=True).start()
        threading.Thread(target=self._bucle, args=(self._fondo, 20), name="fondo", daemon=True).start()
        # Con cuentas ya conocidas la región también lo es; si no (app recién instalada), el recolector
        # espera a que se abra el cliente y diga de qué región es.
        if self.cfg["cuentas"]:
            self._arrancar_recolector()
        self.actualizador.arrancar()
        if config.CONGELADA and self.cfg.get("siempre_en_marcha") and not inicio_windows.activo():
            inicio_windows.poner(True)

    def _vigilar(self) -> None:
        try:
            self.vigia.mirar_cliente()
        finally:
            self._frenar_recolector()

    def _frenar_recolector(self) -> None:
        """Mientras juegas, el recolector espera, también en las regiones de cuota propia: leer cada partida (1 MB de JSON) y
        guardarla es procesador y disco. Lo que estuviera pidiendo se queda a la espera, no se pierde."""
        if self.recolector and self.jugando:
            for c in self.recolector.clientes:
                for host in (c.region, c.plataforma):
                    c.limitador.penalizar(host, FRENO_RECOLECTOR_S)

    def _al_ver_cliente(self) -> None:
        if self.recolector is None and self._arranco:
            self._arrancar_recolector()

    def _arrancar_recolector(self) -> None:
        if self.recolector or not self.cfg.get("recolectar", True):
            return
        # Tu región va con el cliente del panel (y su cuota); las demás, cada una con la suya.
        self.recolector = rec.Recolector(
            self.duelos,
            config.leer_clave,
            self.datos.legendarios,
            pool=self.partidas.pool,
            mis_partidas=self.mis_partidas,
            mis_puuids=lambda: set(self.cuentas),
            cuentas_completas=self.mis_cuentas.completas,
            cliente_propio=self.cliente,
            cuota_libre=self._cuota_libre,
            referencias=self.comparador.para_el_recolector,
            regiones=rec.de_fuera(self.cfg["region"]),
        )
        if not self.recolector.arrancar():
            self.recolector = None

    def _cuota_libre(self) -> bool:
        """Tu región comparte cuota con el panel: el recolector solo la usa con el cliente quieto."""
        return (
            not self.error_clave
            and self.fase not in PARTIDA_CERCA + EN_JUEGO
            and not self.sesiones.cargando()
            and self.sync["hechas"] >= self.sync["total"]
        )

    def _bucle(self, paso: Callable[[], None], pausa: float) -> None:
        while True:
            try:
                paso()
            except ClaveInvalida as e:
                self.mis_cuentas.error_clave = str(e)
            except ErrorRiot as e:
                logger.warning("%s", e)
            except Exception:  # el vigía y el bucle de fondo no pueden morir por un fallo suelto
                logger.exception("Fallo suelto en el hilo %s", threading.current_thread().name)
            time.sleep(pausa)

    def _fallo_tarea(self, e: Exception) -> None:
        if isinstance(e, ClaveInvalida):
            self.mis_cuentas.error_clave = str(e)
        elif isinstance(e, ErrorRiot):
            logger.warning("%s", e)
        else:
            logger.error("Tarea rota", exc_info=e)

    def _fondo(self) -> None:
        """El historial propio en segundo plano (sin estorbar a una partida que se está cargando)."""
        if self.error_clave or self.sesiones.cargando():
            return
        self.revisor.reanudar()
        for puuid in list(self.cuentas):
            self.partidas.sincronizar(puuid, ocupada=self.sesiones.cargando)
        if self.cuentas and self.fase not in EN_JUEGO:
            self.revisor.rellenar()
            self.revisor.rellenar_oro()
            self.revisor.rellenar_recorrido()
        if self.fase not in PARTIDA_CERCA + EN_JUEGO and time.time() - self._datos_mirados > CADA_DATOS_S:
            self._datos_mirados = time.time()
            self.datos.refrescar(self.cache)
        if self.cuentas and self.fase not in PARTIDA_CERCA + EN_JUEGO and time.time() - self._podada > CADA_PODA_S:
            completas = self.mis_cuentas.completas()
            self._podada = time.time() - (0 if completas else CADA_PODA_S - REINTENTO_PODA_S)
            self.podar_cache()
        if self.recolector and self.fase not in PARTIDA_CERCA + EN_JUEGO:
            if time.time() - self._resumen_duelos[0] > CADA_RESUMEN_S:
                self._resumen_duelos = (time.time(), self.duelos.resumen())
            self.calculadora.poner_al_dia()
        if self.cuentas and self.fase not in PARTIDA_CERCA + EN_JUEGO:
            self.pool.poner_al_dia(ocupada=lambda: self.fase in PARTIDA_CERCA + EN_JUEGO)

    def podar_cache(self) -> None:
        """Quita de cache.db las partidas de otros de hace meses y lo que ya caducó (Cache.podar); la primera vez, que
        quita lo de meses de golpe, devuelve el espacio a Windows. Si aún no se sabe cuál es alguna de tus cuentas, las
        partidas ni se tocan: las suyas parecerían de otro."""
        ahora = time.time()
        mias = set(self.cuentas) if self.mis_cuentas.completas() else set()
        partidas, kv = self.cache.podar(mias, int((ahora - DIAS_PARTIDAS_AJENAS * 86400) * 1000), ahora - DIAS_KV * 86400)
        if partidas or kv:
            logger.info("cache.db: fuera %d partidas de otros jugadores y %d datos caducados", partidas, kv)
        if self.cache.compactar_si_sobra():
            logger.info("cache.db compactada en %.0f s", time.time() - ahora)

    def _partida_terminada(self, s: Sesion) -> None:
        """Tu partida ha acabado: si era en la Grieta, se prepara su revisión (con la grabación, si la hay)."""
        if not s.completo or not self.cfg.get("revisar", True):
            return
        panel = s.panel()
        carpeta = self.grabador.carpeta_reciente() if self.grabador else None
        self.revisor.en_segundo_plano(s.id, s.yo, panel, carpeta)

    def _clave_recuperada(self) -> None:
        self.sesiones.reabrir()
        self.vigia.ultimo_sondeo = 0.0  # con otros PUUID, tu partida se abre cuando Riot la vuelva a dar: que sea ya
        self.revisor.reintentar_ya()

    def _ajustes_guardados(self, nuevo: Json) -> None:
        self.comparador.olvidar()
        if "grabar" in nuevo:
            self.grabador = (self.grabador or Grabador(self.cfg)) if nuevo["grabar"] else None
        if "cuentas" in nuevo:
            self.mis_cuentas.quitar_las_demas()
            self.mis_cuentas.comprobada = False  # si alguna no se encuentra ahora (sin red), se vuelve a mirar
        for rid in nuevo.get("cuentas", []):
            threading.Thread(target=self.mis_cuentas.apuntar, args=(rid,), daemon=True).start()
        for s in filter(None, (self.sesiones.manual, self.sesiones.propia)):
            s.invalidar_panel()  # las notas y las reglas nuevas salen ya en el panel

    # --- lo que piden el panel y las sesiones -------------------------------------------------------
    def comprobar_clave(self) -> None:
        self.mis_cuentas.comprobar_clave()

    def poner_clave(self, clave: str) -> Resultado:
        return self.mis_cuentas.poner_clave(clave)

    def buscar(self, rid: str) -> Resultado:
        return self.sesiones.buscar(rid)

    def volver(self) -> Resultado:
        return self.sesiones.volver()

    def actualizar_modo(self) -> None:
        self.vigia.actualizar_modo()

    # --- tu rol en la partida ------------------------------------------------------------------------
    def rol_principal(self) -> str:
        """Tu rol principal: el de Ajustes o, si no lo has elegido, el que más juegas."""
        return str(self.cfg.get("rol") or self.partidas.posicion_habitual() or "JUNGLE")

    def rol_de_hoy(self, con_smite: bool | None, inferido: str) -> tuple[str, str]:
        """Tu posición en esta partida y por qué (ver analisis.rol_de_hoy)."""
        return an.rol_de_hoy(self.rol_elegido, self._seleccion.pos_asignada, self.rol_principal(), con_smite, inferido)

    def elegir_rol(self, rol: str) -> Resultado:
        """Tu posición en esta partida, elegida a mano en la pestaña Partida (en la selección o ya en la carga)."""
        if rol not in an.POSICIONES:
            return {"ok": False, "error": "Ese rol no existe."}
        self.rol_elegido = rol
        if self.fase == "ChampSelect":
            self._seleccion.releer()
        s = self.sesion
        if s and s.origen == "propia" and not s.terminada:
            s.cambiar_rol()
        return {"ok": True}

    def _nueva_seleccion(self) -> None:
        """Empieza otra selección: lo que eligieras a mano para la partida anterior ya no vale."""
        self.rol_elegido = ""

    @property
    def partida_apagada(self) -> str | None:
        """El modo de la partida de ahora si está apagado en Ajustes (sin panel, overlay ni grabación), o None."""
        return self.vigia.apagada

    def duelo(self, a: int, pos: str, b: int | None) -> Json | None:
        return self.comparador.duelo(a, pos, b)

    def pool_contra(self, pos: str, rival: int | None, cola: int | None = None) -> Json | None:
        return self.comparador.pool_contra(pos, rival, cola)

    def mis_partidas(self, cola: int | None = None) -> list[Partida]:
        return self.partidas.mis_partidas(cola)

    def traer_partida(self, id_: str, cancelada: Cancelada | None = None, fondo: bool = False) -> Partida | None:
        return self.partidas.traer_partida(id_, cancelada, fondo)

    def traer_linea(self, id_: str, cancelada: Cancelada | None = None) -> Linea | None:
        return self.partidas.traer_linea(id_, cancelada)

    def notas_de(self, campeones: Iterable[int], rivales: Collection[int] = ()) -> list[Json]:
        return self._ajustes.notas_de(campeones, rivales)

    def ajustes(self) -> Json:
        return {**self._ajustes.leer(), "rol": self.rol_principal(), "uso_grabaciones": self.grabaciones.uso()}

    def guardar_ajustes(self, cambios: Any) -> Resultado:
        return self._ajustes.guardar(cambios)

    def revisiones(self) -> Json:
        return self.revisor.lista()

    def campeones(self) -> Json:
        return self.pool.lista()

    def campeon(self, a: int, pos: str) -> Json:
        """Sus duelos, para estudiarlos. En partida no, por lo mismo que duelo_de: la misma ficha, vacía y con oculto."""
        if not self.jugando:
            return {**self.pool.ficha(a, pos), "oculto": False}
        nada = {"n": 0, "v": 0, "contado": True, "master_n": 0, "master_v": 0, "rivales": []}
        return {"campeon": a, "pos": pos, "nombre": self.datos.nombre(a), "icono": self.datos.icono(a), **nada, "oculto": True}

    def duelo_de(self, a: int, pos: str, b: int) -> Json | None:
        """El duelo entero, para estudiarlo. En partida no: lo que hacen los que ganan es una lectura (para_el_modo)."""
        return None if self.jugando else self.comparador.duelo(a, pos, b)

    def poner_objetivo(self, pos: str, id_: str) -> Resultado:
        return self.revisor.poner_objetivo(pos, id_)

    def revision(self, id_: str) -> Revision | None:
        """La revisión de una partida y, en video, el nombre de su grabación si aún tiene el vídeo entero."""
        rev = self.revisor.una(id_)
        return dict(rev, video=self.grabaciones.de_revision(rev)) if rev else None

    def abrir_carpeta(self, id_: str) -> Resultado:
        return self.revisor.abrir_carpeta(id_)

    # --- tus partidas grabadas -------------------------------------------------------------------------
    def lista_grabaciones(self) -> Json:
        """Las partidas con el vídeo entero, lo que ocupan y el tope de espacio (pestaña Grabaciones)."""
        return {
            **self.grabaciones.lista(),
            "max_gb": self.cfg.get("grabacion_max_gb"),
            "grabar": bool(self.cfg.get("grabar")),
        }

    def video(self, nombre: str) -> Json:
        return self.grabaciones.reproduccion(nombre)

    def borrar_video(self, nombre: str) -> Resultado:
        return self.grabaciones.borrar_video(nombre)

    def abrir_grabacion(self, nombre: str) -> Resultado:
        return self.grabaciones.abrir(nombre)

    def abrir_clip(self, id_: str, i: Any) -> Resultado:
        return self.revisor.abrir_clip(id_, i)

    def miniatura(self, id_: str, i: int) -> bytes | None:
        return self.revisor.miniatura(id_, i)

    def salir(self) -> Resultado:
        """Cierra la app del todo (con 'siempre en marcha' no se cierra sola)."""
        if not self.al_salir:
            return {"ok": False, "error": "Sin ventanas no puedo cerrarme desde aquí."}
        threading.Timer(0.5, self.al_salir).start()
        return {"ok": True}

    # --- estado para el panel ------------------------------------------------------------------------
    def _para_el_modo(self, panel: Panel) -> Panel:
        return para_el_modo(panel, self.modo)

    def _estado_overlay(self) -> Json:
        if not self.cfg.get("overlay", True):
            return {"activo": False, "atajo": "", "aviso": ""}
        leido, modo = self._ventana_juego
        if time.time() - leido > 30:
            modo = modo_ventana(self.lcu.ruta)
            self._ventana_juego = (time.time(), modo)
        aviso = ""
        if modo is not None and modo != MODO_SIN_BORDES:
            aviso = (
                "El panel no puede salir encima del juego. En una partida (vale la herramienta de práctica) pulsa Esc y, "
                "en Vídeo > Modo de ventana, elige Sin bordes."
            )
        return {"activo": True, "atajo": self.cfg.get("atajo_overlay", ""), "aviso": aviso}

    def _estado_recolector(self) -> Json:
        """Solo para mirarlo (/api/estado). Las partidas las cuenta el hilo de fondo: aquí la ventana esperaría."""
        return {
            **self._resumen_duelos[1],
            "activo": bool(self.recolector),
            "pool": [{"campeon": self.datos.nombre(c), "pos": an.NOMBRE_POS.get(p, p)} for c, p in self.partidas.pool()],
        }

    def estado(self, contar: bool = True) -> Json:
        # El overlay también pide el estado, pero estar escondido encima del juego no es "mirar el panel".
        if contar:
            self.ultima_consulta = time.time()
        s = self.sesion
        limitador = self.cliente.limitador
        return {
            "fase": self.fase,
            "fase_txt": FASES.get(self.fase, self.fase) if self.fase else "Cliente del LoL cerrado",
            "modo": self.modo,
            "reloj": self.reloj,
            "overlay": self._estado_overlay(),
            "cuenta": self.cuentas.get(self.cuenta_activa or "", ""),
            "clave": self.mis_cuentas.estado(),
            "cuota": limitador.estado(self.cliente.region),
            "sync": self.sync,
            "grabacion": self.grabador.estado() if self.grabador else None,
            "ultima_revision": self.ultima_revision,
            "seleccion": self.seleccion,
            "apagada": self.partida_apagada,
            "recolector": self._estado_recolector(),
            "version": self.actualizador.estado,
            "novedades": self.actualizador.novedades(),
            "panel": self._para_el_modo(s.panel()) if s else None,
        }


def crear_app(
    configuracion: config.Configuracion | None = None,
    *,
    cliente: Cliente | None = None,
    cliente_lol: lcu.Cliente | None = None,
    duelos: BaseDuelos | None = None,
    grabar: bool = True,
) -> App:
    """La app de verdad: config.json, cache.db y duelos.db de la carpeta de datos, la API de Riot y el cliente del LoL.

    Las herramientas pueden cambiar alguna pieza. Con una configuración propia (p. ej. Configuracion.en_memoria) no se
    escribe config.json ni se toca el arranque con Windows. grabar=False: sin grabación aunque la configuración la pida.
    """
    arranque_windows = inicio_windows.poner if configuracion is None else sin_arranque_windows
    configuracion = configuracion or config.Configuracion.de_archivo()
    cfg = configuracion.valores
    cache = Cache(config.RUTA_CACHE)
    return App(
        configuracion,
        cache=cache,
        datos=Datos(cache),
        cliente=cliente or Cliente(cfg, config.leer_clave),
        cliente_lol=cliente_lol or lcu.Cliente(cfg["ruta_lol"]),
        duelos=duelos or BaseDuelos(),
        grabador=Grabador(cfg) if grabar and cfg.get("grabar") else None,
        arranque_windows=arranque_windows,
        ventana_juego=lambda: bool(ventana_juego()),
    )
