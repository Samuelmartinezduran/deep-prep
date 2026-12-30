"""Lo que la interfaz nativa lee de la app y lo que le pide.

- El estado: se pregunta a la app cada segundo (app.estado), en otro hilo para no frenar la
  ventana. Solo si ha cambiado se rehacen las vistas (vistas.py), y a la interfaz se le avisa solo de las que son
  distintas: cada aviso rehace todas sus piezas, también las de las ventanas escondidas. El reloj de la partida avanza
  solo (Reloj.qml): se le dice cuándo empezó, y otra vez si se desvía (una pausa).
- Lo que se pide: puente.llamar("buscar", [riot_id], r => ...). Va a un hilo aparte (buscar a un jugador o guardar
  los ajustes pueden tardar: hablan con Riot) y la respuesta vuelve al hilo de la interfaz, a esa función. Solo se
  puede pedir lo que hay en acciones().
- Las imágenes de Data Dragon: image://ddragon/<tipo>/<clave>, de su caché en disco (ddragon.imagen).
"""

import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Property, QObject, QRunnable, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QJSEngine, QJSValue
from PySide6.QtQuick import QQuickAsyncImageProvider, QQuickImageResponse, QQuickTextureFactory

from .. import ddragon
from ..tipos import AppDelPanel, Json, Revision
from . import vistas

logger = logging.getLogger(__name__)

# Cada cuánto se pregunta el estado a la app.
CADA_S = 1.0
# Lo que se puede desviar el reloj de la partida sin ponerlo en hora (cada lectura tarda un poco distinto).
DESVIO_RELOJ_MS = 500
# Del estado, lo que cambia solo y no es de ninguna vista: el reloj va aparte y el recuento del recolector no se enseña.
APARTE = ("reloj", "recolector")
# Al cerrar, lo que se espera a que acabe lo que se estuviera haciendo (guardar unos ajustes, por ejemplo).
ESPERA_AL_CERRAR_S = 3.0
EN_PARTIDA_NO = "Durante la partida no se enseñan los duelos de tus campeones. Vuelve al acabar."
# Quien llama a la función de QML con su respuesta es el propio motor, al llegarle la señal. Con QJSValue.call desde
# Python, el hilo de la interfaz se queda el GIL mientras el QML crea sus imágenes, el hilo que las pide
# (ImagenesDdragon, ImagenesClip) lo espera, y la ventana se cuelga para siempre. Emitir una señal sí suelta el GIL.
ENTREGAR = """(function (puente, funciones, respuestas) {
    puente.respuestaLista.connect(turno => {
        const f = funciones[turno], r = respuestas[turno];
        delete funciones[turno];
        delete respuestas[turno];
        if (f)
            f(r);
    });
})"""


class Trabajo:
    """Hasta `hilos` peticiones de la interfaz a la vez, en hilos que no impiden cerrar la app.

    Con ThreadPoolExecutor, Python espera al salir a que acaben las que están en marcha: sin red o sin cuota de Riot son
    minutos con la app cerrada a la vista pero viva, y no se podía volver a abrir ni actualizar. Una escritura a medias en
    la base no se nota: SQLite la guarda entera o la deshace.
    """

    def __init__(self, hilos: int) -> None:
        self._maximo = hilos
        self._cola: queue.SimpleQueue[tuple[Callable[..., None], tuple[Any, ...]] | None] = queue.SimpleQueue()
        self._hilos: list[threading.Thread] = []
        self._parado = threading.Event()

    def poner(self, fn: Callable[..., None], *args: Any) -> None:
        """Siempre desde el hilo de la interfaz."""
        if self._parado.is_set():
            return
        self._cola.put((fn, args))
        if len(self._hilos) < self._maximo:
            hilo = threading.Thread(target=self._bucle, name=f"puente-{len(self._hilos)}", daemon=True)
            self._hilos.append(hilo)
            hilo.start()

    def _bucle(self) -> None:
        while (tarea := self._cola.get()) is not None:
            if not self._parado.is_set():
                fn, args = tarea
                fn(*args)

    def parar(self, espera: float) -> None:
        """Lo que está en la cola no se hace, y a lo que está en marcha se le espera, como mucho, `espera` segundos."""
        self._parado.set()
        for _ in self._hilos:
            self._cola.put(None)
        fin = time.monotonic() + espera
        for hilo in self._hilos:
            hilo.join(max(0.0, fin - time.monotonic()))


class Puente(QObject):
    """La app, para la interfaz. oro_de(revisión) da la diferencia de oro de esa partida (None si no se sabe)."""

    estadoCambiado = Signal()  # algo ha cambiado en la app, salga o no en una vista (después de los de cada una)
    comunCambiado = Signal()
    partidaCambiada = Signal()
    overlayCambiado = Signal()
    modoCambiado = Signal()
    inicioCambiado = Signal()
    respuestaLista = Signal(int)
    _nuevoEstado = Signal(object)
    _hecho = Signal(int, object)

    def __init__(
        self, app: AppDelPanel, oro_de: Callable[[Revision], Sequence[int] | None], parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._oro_de = oro_de
        self._motor: QJSEngine | None = None
        self._comun: Json = {}
        self._partida: Json = {}
        self._overlay: Json = {"esperando": True}
        self._modo = "previa"
        self._inicio = 0.0
        # Lo último que se ha mandado a la interfaz: el estado, cada vista y cuándo empezó la partida.
        self._ultimo = ""
        self._mandado: dict[str, str] = {}
        self._inicio_mandado = 0.0
        self._lectura: tuple[Any, Any] = (None, None)  # el último reloj visto y cuándo lo leyó la app
        self._leyendo = threading.Lock()  # si se lee desde dos hilos, que no llegue antes lo más nuevo
        self._campeones: list[Json] = []
        self._turno = 0
        self._funciones = QJSValue()  # {turno: la función de QML que espera} y {turno: su respuesta}, en el motor
        self._respuestas = QJSValue()
        self._trabajo = Trabajo(4)
        self._despertar = threading.Event()
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self._nuevoEstado.connect(self._poner_estado, Qt.ConnectionType.QueuedConnection)
        self._hecho.connect(self._entregar, Qt.ConnectionType.QueuedConnection)

    # --- el estado -------------------------------------------------------------------------------------------
    def arrancar(self, motor: QJSEngine) -> None:
        """Con el motor de QML (para devolverle las respuestas) empieza a mirar el estado."""
        self._motor = motor
        self._funciones, self._respuestas = motor.newObject(), motor.newObject()
        entregar: QJSValue = motor.evaluate(ENTREGAR)  # type: ignore[assignment]  # los tipos de PySide dicen object
        entregar.call([motor.newQObject(self), self._funciones, self._respuestas])
        self.refrescar()
        self._hilo = threading.Thread(target=self._mirar, name="puente-estado", daemon=True)
        self._hilo.start()

    def parar(self) -> None:
        """Deja de mirar el estado y espera a que el hilo acabe: después nadie avisa a la interfaz (que se destruye)."""
        self._parar.set()
        self._motor = None  # lo que aún llegue no se entrega: el motor se destruye
        self._despertar.set()
        self._trabajo.parar(ESPERA_AL_CERRAR_S)
        if self._hilo and self._hilo is not threading.current_thread():
            self._hilo.join(timeout=3)

    def refrescar(self) -> None:
        """Lee el estado ya (en el hilo en el que se llame) y manda a la interfaz las vistas que hayan cambiado."""
        with self._leyendo:
            try:
                e = self._app.estado()
            except Exception:  # un fallo de la app no puede tumbar la interfaz: se vuelve a intentar al poco
                logger.exception("No se pudo leer el estado de la app")
                return
            cambios: Json = {}
            lectura = (e.get("reloj"), getattr(self._app, "reloj_leido", None))  # en la demo no se lee ningún reloj
            # Con la misma lectura no hay nada que poner en hora (la de la demo es fija: su reloj no andaría).
            inicio = self._inicio_mandado if lectura[0] and lectura == self._lectura else self.inicio_de(e, lectura[1])
            self._lectura = lectura
            if bool(inicio) != bool(self._inicio_mandado) or abs(inicio - self._inicio_mandado) > DESVIO_RELOJ_MS:
                cambios["inicio"] = self._inicio_mandado = inicio
            texto = _texto({k: v for k, v in e.items() if k not in APARTE})
            distinto = texto != self._ultimo
            if distinto:
                nuevas = self.vistas_de(e)
                self._ultimo = texto
                for nombre, vista in nuevas.items():
                    t = _texto(vista)
                    if t != self._mandado.get(nombre):
                        self._mandado[nombre] = t
                        cambios[nombre] = vista
            if distinto or cambios:
                self._nuevoEstado.emit(cambios)

    @staticmethod
    def vistas_de(e: Json) -> Json:
        return {
            "comun": vistas.comun(e),
            "partida": vistas.partida(e),
            "overlay": vistas.overlay(e),
            "modo": e.get("modo") or "previa",
        }

    @staticmethod
    def inicio_de(e: Json, leido: float | None = None) -> float:
        """Cuándo empezó la partida, en ms desde 1970 (0, sin reloj): según el del juego, contando desde que se leyó (leido)."""
        reloj = e.get("reloj")
        if reloj:
            return ((leido or time.time()) - float(reloj)) * 1000
        p = e.get("panel")
        return float(p["inicio"]) if p and not p.get("terminada") and e.get("modo") == "juego" and p.get("inicio") else 0.0

    def _mirar(self) -> None:
        while not self._parar.is_set():
            self._despertar.wait(CADA_S)
            self._despertar.clear()
            if not self._parar.is_set():
                self.refrescar()

    @Slot(object)
    def _poner_estado(self, v: Json) -> None:
        # Primero, todo en su sitio; luego, los avisos: quien atiende uno puede leer lo demás.
        self._comun = v.get("comun", self._comun)
        self._partida = v.get("partida", self._partida)
        self._overlay = v.get("overlay", self._overlay)
        self._modo = v.get("modo", self._modo)
        self._inicio = v.get("inicio", self._inicio)
        for nombre, aviso in (
            ("modo", self.modoCambiado),
            ("comun", self.comunCambiado),
            ("partida", self.partidaCambiada),
            ("overlay", self.overlayCambiado),
            ("inicio", self.inicioCambiado),
        ):
            if nombre in v:
                aviso.emit()
        self.estadoCambiado.emit()

    def _get_comun(self) -> Json:
        return self._comun

    def _get_partida(self) -> Json:
        return self._partida

    def _get_overlay(self) -> Json:
        return self._overlay

    def _get_modo(self) -> str:
        return self._modo

    def _get_inicio(self) -> float:
        return self._inicio

    comun = Property(dict, _get_comun, notify=comunCambiado)
    partida = Property(dict, _get_partida, notify=partidaCambiada)
    overlay = Property(dict, _get_overlay, notify=overlayCambiado)
    modo = Property(str, _get_modo, notify=modoCambiado)
    inicioPartida = Property(float, _get_inicio, notify=inicioCambiado)  # ms desde 1970; 0 = sin reloj

    # --- lo que se pide -------------------------------------------------------------------------------------
    def acciones(self) -> dict[str, Callable[..., Any]]:
        """Lo único que la interfaz puede pedir. Las que cambian el estado lo vuelven a leer en seguida."""
        a = self._app
        escena = getattr(a, "elegir_escena", None)
        return {
            "revisiones": lambda: vistas.revisiones(a.revisiones()),
            "revision": self._revision,
            "inicio": lambda: vistas.inicio(a.revisiones(), a.campeones()),
            "campeones": lambda: vistas.campeones(a.campeones()),
            "campeon": self._campeon,
            "duelo": lambda c, pos, rival: vistas.duelo_de(a.duelo_de(int(c), str(pos), int(rival))),
            "objetivo": lambda pos, id_: a.poner_objetivo(str(pos), str(id_)),
            "ajustes": self._ajustes,
            "guardarAjustes": self._guardar_ajustes,
            "guardarInterruptor": self._guardar_interruptor,
            "buscar": lambda rid: self._y_refrescar(a.buscar(str(rid))),
            "rol": lambda rol: self._y_refrescar(a.elegir_rol(str(rol))),
            "volver": lambda: self._y_refrescar(a.volver()),
            "clave": lambda clave: self._y_refrescar(a.poner_clave(str(clave))),
            "carpeta": lambda id_: a.abrir_carpeta(str(id_)),
            "clip": lambda id_, i: a.abrir_clip(str(id_), int(i)),
            "grabaciones": lambda: vistas.grabaciones(a.lista_grabaciones()),
            "video": lambda nombre: vistas.reproductor(a.video(str(nombre))),
            "borrarVideo": lambda nombre: a.borrar_video(str(nombre)),
            "abrirGrabacion": lambda nombre: a.abrir_grabacion(str(nombre)),
            "novedadesVistas": lambda: self._y_refrescar(a.actualizador.novedades_vistas()),
            "actualizar": lambda: a.actualizador.actualizar_ahora(),
            "salir": a.salir,
            "escena": (lambda id_: self._y_refrescar(escena(str(id_))))
            if escena
            else (lambda id_: {"ok": False, "error": "Solo en la demo."}),
        }

    @Slot(str)
    def copiar(self, texto: str) -> None:
        """Al portapapeles (el nombre de un jugador, para buscarlo luego en op.gg o donde sea)."""
        QGuiApplication.clipboard().setText(texto)

    @Slot(str, "QVariantList", QJSValue)
    def llamar(self, nombre: str, args: list[Any], respuesta: QJSValue) -> None:
        accion = self.acciones().get(nombre)
        if accion is None:
            logger.warning("La interfaz ha pedido algo que no existe: %r", nombre)
            return
        self._turno += 1
        turno = self._turno
        if respuesta.isCallable():
            self._funciones.setProperty(str(turno), respuesta)
        self._trabajo.poner(self._hacer, turno, nombre, accion, list(args or []))

    def _hacer(self, turno: int, nombre: str, accion: Callable[..., Any], args: list[Any]) -> None:
        try:
            r = accion(*args)
        except Exception as e:
            logger.exception("Falló %s", nombre)
            r = {"ok": False, "error": f"No se ha podido: {e}"}
        if not self._parar.is_set():  # cerrando, puede que el puente ya no exista
            self._hecho.emit(turno, r)

    @Slot(int, object)
    def _entregar(self, turno: int, r: Any) -> None:
        if self._motor is not None:
            self._respuestas.setProperty(str(turno), self._motor.toScriptValue(r))
            self.respuestaLista.emit(turno)

    def _y_refrescar(self, r: Any) -> Any:
        self._despertar.set()
        return dict(r) if isinstance(r, dict) else r

    def _revision(self, id_: str) -> Json | None:
        r = self._app.revision(str(id_))
        return vistas.detalle(r, self._oro_de(r)) if r else None

    def _campeon(self, c: Any, pos: Any) -> Json:
        """La ficha de un campeón. oculto: en partida la app no da sus duelos, y sale el aviso en su lugar."""
        ficha = self._app.campeon(int(c), str(pos))
        v = vistas.campeon(ficha)
        if ficha.get("oculto"):
            return {**v, "sub": "", "pie": "", "filas": [], "aviso": EN_PARTIDA_NO, "oculto": True}
        return {**v, "oculto": False}

    def _ajustes(self) -> Json:
        a = self._app.ajustes()
        self._campeones = list(a.get("campeones") or [])
        return vistas.ajustes(a)

    def _guardar_ajustes(self, f: dict[str, Any]) -> Json:
        """Del formulario de la interfaz a lo que guarda la app (ajustes.Ajustes comprueba cada valor)."""
        if not self._campeones:
            self._campeones = list(self._app.ajustes().get("campeones") or [])

        def lineas(txt: Any) -> list[str]:
            return [x.strip() for x in str(txt or "").split("\n") if x.strip()]

        def filas(lista: Any) -> list[tuple[str, str]]:
            return [(str(x.get("campeon", "")), str(x.get("texto", ""))) for x in lista or []]

        cambios = {
            "overlay": bool(f.get("overlay")),
            "atajo_overlay": str(f.get("atajo", "")),
            "overlay_opacidad": int(f.get("opacidad", 94)) / 100,
            "grabar": bool(f.get("grabar")),
            "grabacion_codificador": str(f.get("codificador", "auto")),
            "grabacion_max_gb": str(f.get("max_gb", "0")),
            "siempre_en_marcha": bool(f.get("siempre")),
            "comparar_con": str(f.get("comparar_con", "")),
            "perfil_base": str(f.get("perfil", "")),
            "referencias": vistas.leer_filas(filas(f.get("referencias")), self._campeones),
            "cuentas": lineas(f.get("cuentas")),
            "recordatorios": lineas(f.get("reglas")),
            "notas": vistas.leer_filas(filas(f.get("notas")), self._campeones),
        }
        # Recién instalada, sin ninguna cuenta todavía (la pone sola al abrir el cliente): lo demás se guarda igual.
        if not cambios["cuentas"] and not self._app.ajustes().get("cuentas"):
            del cambios["cuentas"]
        # Tu rol y los modos, si vienen en el formulario.
        if f.get("rol"):
            cambios["rol"] = str(f["rol"])
        if f.get("modos"):
            cambios["modos"] = {str(m.get("k", "")): bool(m.get("activo")) for m in f["modos"]}
        r = dict(self._app.guardar_ajustes(cambios))
        if r.get("ok"):
            r["ajustes"] = self._ajustes()  # así se ve el estado de las referencias nuevas
        self._despertar.set()
        return r

    def _guardar_interruptor(self, clave: str, valor: Any) -> Json:
        """Un interruptor de Ajustes, guardado al momento y solo él: lo demás del formulario puede estar a medias.

        clave: overlay, siempre, grabar o modo:<modo>.
        """
        clave = str(clave)
        activo = bool(valor)
        ajuste = {"overlay": "overlay", "siempre": "siempre_en_marcha", "grabar": "grabar"}.get(clave)
        if clave.startswith("modo:"):
            modos = dict(self._app.ajustes().get("modos") or {})
            cambios: Json = {"modos": {**modos, clave.removeprefix("modo:"): activo}}
        elif ajuste:
            cambios = {ajuste: activo}
        else:
            return {"ok": False, "error": "Ese ajuste no existe."}
        r = dict(self._app.guardar_ajustes(cambios))
        self._despertar.set()
        return r


def _texto(x: Any) -> str:
    """Para saber si algo ha cambiado. Una copia no valdría: el panel se modifica en el sitio."""
    return json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)


def imagen_ddragon(id_: str, version: str) -> QImage:
    """La imagen de image://ddragon/<id_> (de la caché en disco o recién bajada). Sin red, una transparente de 1 px:
    queda el hueco del retrato."""
    tipo, _, clave = id_.partition("/")
    return _a_imagen(ddragon.imagen(tipo, clave, version))


def _a_imagen(datos: bytes | None) -> QImage:
    img = QImage.fromData(datos) if datos else QImage()
    if img.isNull():
        img = QImage(1, 1, QImage.Format.Format_ARGB32)
        img.fill(0)
    return img


class _Respuesta(QQuickImageResponse):
    def __init__(self) -> None:
        super().__init__()
        self._img = QImage()

    def terminar(self, img: QImage) -> None:
        self._img = img
        self.finished.emit()  # Qt deja emitirla desde cualquier hilo

    def textureFactory(self) -> QQuickTextureFactory:
        return QQuickTextureFactory.textureFactoryForImage(self._img)


class _Carga(QRunnable):
    def __init__(self, respuesta: _Respuesta, cargar: Callable[[], QImage]) -> None:
        super().__init__()
        self._respuesta, self._cargar = respuesta, cargar

    def run(self) -> None:
        self._respuesta.terminar(self._cargar())


class _Imagenes(QQuickAsyncImageProvider):
    """Imágenes que se cargan en sus propios hilos (hasta tantos a la vez)."""

    def __init__(self, hilos: int) -> None:
        super().__init__()
        self._hilos = QThreadPool()
        self._hilos.setMaxThreadCount(hilos)
        self._cerrado = False

    def _pedir(self, cargar: Callable[[], QImage]) -> QQuickImageResponse:
        r = _Respuesta()
        self._hilos.start(_Carga(r, lambda: _a_imagen(None) if self._cerrado else cargar()))
        return r

    def parar(self, espera_ms: int = 5000) -> None:
        """Al cerrar: lo que aún no ha empezado responde vacío y se espera a lo que se está bajando. Si no, una imagen
        podría guardarse en la carpeta de datos después de borrarla (la de la demo, al salir). Las de la cola no se
        descartan sin más: Qt se quedaría esperando su respuesta y la app no terminaría de cerrarse."""
        self._cerrado = True
        self._hilos.waitForDone(espera_ms)


class ImagenesDdragon(_Imagenes):
    """image://ddragon/<tipo>/<clave>. Cada imagen en su hilo (hasta 6 a la vez): con la caché vacía, las que hay que
    bajar no frenan al resto de imágenes de la interfaz, que Qt carga en una sola cola.

    version() da el parche de Data Dragon de ahora: la app está días abierta y cambia al salir uno nuevo (con la de
    cuando se abrió la ventana, el retrato de un campeón nuevo no está y se queda en blanco)."""

    def __init__(self, version: Callable[[], str]) -> None:
        super().__init__(6)
        self._version = version

    def requestImageResponse(self, id_: str, pedido: QSize) -> QQuickImageResponse:
        version = self._version()
        return self._pedir(lambda: imagen_ddragon(id_, version))


class ImagenesClip(_Imagenes):
    """image://clip/<id de la partida>/<nº de muerte>: la miniatura de su clip. De dos en dos, que las nuevas las saca
    ffmpeg."""

    def __init__(self, miniatura: Callable[[str, int], bytes | None]) -> None:
        super().__init__(2)
        self._miniatura = miniatura

    def _cargar(self, id_: str) -> QImage:
        partida, _, i = id_.rpartition("/")
        try:
            return _a_imagen(self._miniatura(partida, int(i)))
        except Exception:  # sin esto la respuesta no llegaría nunca y Qt seguiría esperándola
            logger.exception("No se pudo cargar la miniatura %s", id_)
            return _a_imagen(None)

    def requestImageResponse(self, id_: str, pedido: QSize) -> QQuickImageResponse:
        return self._pedir(lambda: self._cargar(id_))
