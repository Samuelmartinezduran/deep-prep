"""Rutas del proyecto y configuración editable (config.json).

Los datos de cada usuario (clave, configuración, cachés, registros) van en DATOS: en la app empaquetada,
%LOCALAPPDATA%\\DeepPrep, para que una actualización del programa no los toque; desde el código, la
carpeta del proyecto. DEEPPREP_DATOS los manda a otra carpeta (para probar sin tocar los de verdad);
POROFESOR_DATOS, el nombre de antes, también vale. El modo demo (--demo) usa siempre una carpeta temporal
nueva, que se borra al salir: nunca la de tus datos ni la del proyecto.

Hasta la 1.0.2 la app se llamaba Porofesor y guardaba los datos en %LOCALAPPDATA%\\Porofesor: la copia
instalada los muda a la carpeta nueva al arrancar, antes de que nada abra las bases de datos o el registro.
"""

import copy
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Self

from .constantes import MODOS_POR_DEFECTO
from .tipos import Cfg

logger = logging.getLogger(__name__)

CONGELADA = getattr(sys, "frozen", False)  # app empaquetada (PyInstaller)
RAIZ = Path(sys.executable).parent if CONGELADA else Path(__file__).resolve().parent.parent
# Dónde se instala la app empaquetada (lo usa actualizador.py). DEEPPREP_PROGRAMA la manda a otra carpeta.
PROGRAMA = Path(
    os.environ.get("DEEPPREP_PROGRAMA")
    or os.environ.get("POROFESOR_PROGRAMA")
    or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "DeepPrep"
)
# Lo que pasa al mudar los datos de Porofesor. Aún no hay registro abierto: __main__ lo apunta al abrirlo.
AVISOS: list[str] = []
# Las carpetas de datos del modo demo (en la carpeta temporal del sistema) empiezan así.
PREFIJO_DEMO = "deepprep-demo-"


def falta_mudar(viejos: Path, nuevos: Path) -> bool:
    """¿Hay datos de Porofesor que aún no se han pasado a la carpeta de Deep Prep?"""
    return viejos.is_dir() and not (nuevos / "config.json").exists()


def mudar_datos(viejos: Path, nuevos: Path, intentos: int = 30, pausa: float = 0.5) -> Path:
    """Pasa los datos de Porofesor (viejos) a la carpeta de Deep Prep (nuevos). Devuelve la carpeta que hay que usar.

    En la misma unidad basta con cambiarle el nombre a la carpeta. Si Windows no deja (algo tiene un archivo abierto:
    la versión que acaba de instalar esta aún cerrándose, el antivirus...), se reintenta un rato y luego se copia,
    dejando la vieja como estaba. config.json se copia el último: hasta que está, la mudanza no cuenta como hecha y
    se repite en el siguiente arranque. Si tampoco se puede copiar, esta vez se sigue con la carpeta vieja.
    """
    if not falta_mudar(viejos, nuevos):
        return nuevos
    # La descarga con la que se instaló esta versión: ya no sirve y no hace falta mudarla.
    shutil.rmtree(viejos / "actualizacion", ignore_errors=True)
    try:
        nuevos.rmdir()  # si existe sin config.json y vacía, fuera, para poder cambiarle el nombre a la vieja
    except OSError:
        pass
    error: OSError | None = None
    for _ in range(intentos):
        try:
            os.rename(viejos, nuevos)
            AVISOS.append(f"Datos de Porofesor movidos de {viejos} a {nuevos}")
            return nuevos
        except OSError as e:
            error = e
            if nuevos.exists() or not viejos.is_dir():  # ya hay algo en la nueva, u otra copia acaba de mudarlos
                break
            time.sleep(pausa)
    if not falta_mudar(viejos, nuevos):
        return nuevos

    def sobrante(carpeta: str, nombres: list[str]) -> set[str]:
        # Los cerrojos se rehacen solos; config.json va aparte, al final.
        fuera = {n for n in nombres if n.lower().endswith(".lock")}
        if Path(carpeta) == viejos:
            fuera |= {n for n in nombres if n.lower() in ("actualizacion", "config.json")}
        return fuera

    try:
        shutil.copytree(viejos, nuevos, ignore=sobrante, dirs_exist_ok=True)
        if (viejos / "config.json").is_file():
            shutil.copy2(viejos / "config.json", nuevos / "config.json")
    except OSError as e:
        AVISOS.append(f"No se pudieron pasar los datos de {viejos} a {nuevos} ({e!r}); sigo con los de {viejos}")
        return viejos
    AVISOS.append(
        f"Datos de Porofesor copiados de {viejos} a {nuevos} (no se pudieron mover: {error!r}); la carpeta vieja se queda"
    )
    return nuevos


def carpeta_demo() -> Path:
    """Una carpeta temporal nueva para los datos del modo demo (la borra demo.borrar_carpeta al salir)."""
    return Path(tempfile.mkdtemp(prefix=PREFIJO_DEMO))


def es_carpeta_demo(carpeta: Path) -> bool:
    """¿Es una carpeta de carpeta_demo()? Lo único que la demo se permite borrar."""
    return carpeta.name.startswith(PREFIJO_DEMO) and carpeta.resolve().parent == Path(tempfile.gettempdir()).resolve()


def elegir_datos(entorno: Mapping[str, str] | None = None, argv: Sequence[str] | None = None) -> Path:
    """La carpeta de datos de este proceso; si toca, antes muda ahí los de Porofesor."""
    entorno = os.environ if entorno is None else entorno
    argv = sys.argv if argv is None else argv
    # La demo manda sobre todo lo demás, también sobre DEEPPREP_DATOS: no lee ni escribe datos de nadie.
    if "--demo" in argv:
        return carpeta_demo()
    propia = entorno.get("DEEPPREP_DATOS") or entorno.get("POROFESOR_DATOS")
    if propia:
        return Path(propia)
    if not CONGELADA:
        return RAIZ
    local = Path(entorno.get("LOCALAPPDATA", Path.home()))
    viejos, nuevos = local / "Porofesor", local / "DeepPrep"
    if not falta_mudar(viejos, nuevos):
        return nuevos
    # Solo muda los datos la copia instalada al arrancar. La que instala una actualización pedida por una 1.0.x
    # corre desde dentro de la carpeta vieja (la descarga va ahí) y la recién descomprimida puede tener aún abierta
    # la versión vieja: las dos siguen con la carpeta vieja (y su config.json, sin crear uno vacío en la nueva).
    # El proceso que graba tampoco: lo lanza la app ya en marcha, que tiene abiertos los datos.
    if RAIZ.resolve() != PROGRAMA.resolve() or "--actualizar" in argv or "--grabar" in argv:
        return viejos
    return mudar_datos(viejos, nuevos)


DATOS = elegir_datos()
DATOS.mkdir(parents=True, exist_ok=True)
RUTA_CLAVE = DATOS / "clave.txt"
RUTA_CONFIG = DATOS / "config.json"
RUTA_CACHE = DATOS / "cache.db"
RUTA_RECURSOS = Path(__file__).resolve().parent / "recursos"  # el icono y las imágenes que van con la app
RUTA_REGISTRO = DATOS / "deepprep.log"

POR_DEFECTO: Cfg = {
    # Cuentas propias. La que esté abierta en el cliente del LoL se añade sola.
    "cuentas": [],
    "plataforma": "euw1",
    "region": "europe",
    "puerto": 5151,
    # Partidas recientes que se miran de cada jugador (las 5 primeras llegan en segundos).
    "partidas_por_jugador": 20,
    # Líneas de tiempo: son las consultas caras, por eso van contadas.
    "lineas_jungla_rival": 8,
    "lineas_rival_linea": 6,  # las de tu rival de línea, cuando no juegas jungla
    "lineas_por_jugador": 4,
    "inicio_temporada": "2026-01-01",
    # Dónde está instalado el LoL. Si ahí no está, se busca solo (ajustes de Riot y discos habituales).
    "ruta_lol": "C:/Riot Games/League of Legends",
    "abrir_ventana": True,
    # Graba la pantalla de cada partida en la Grieta (queda en Vídeos/LoL-coach) para revisarla después.
    "grabar": True,
    # "auto": con la gráfica si se puede (NVIDIA, AMD o Intel); "cpu": siempre con el procesador.
    "grabacion_codificador": "auto",
    # Al pasar de estos GB, las partidas grabadas más viejas pierden el vídeo entero (se quedan su revisión y los clips
    # de tus muertes). De 5 en adelante: hasta la 2.1, 0 era «sin límite» y llenaba el disco (ver normalizar).
    "grabacion_max_gb": 50,
    # Panel encima del juego: sale solo en la pantalla de carga y, ya jugando, mientras se mantiene el atajo.
    # Solo funciona con el juego en ventana sin bordes.
    "overlay": True,
    "atajo_overlay": "ctrl+tab",
    "overlay_opacidad": 0.94,
    # Tus notas por campeón (id -> texto): salen cuando ese campeón está en tu partida.
    "notas": {},
    # Siempre en marcha: arranca con Windows (con la ventana escondida) y no se cierra al cerrar el LoL,
    # para que el recolector de duelos siga llenando la base.
    "siempre_en_marcha": True,
    # Con quién se comparan tus números en el duelo y en la revisión: "perfil" (el jugador de perfil_base),
    # "ganan" (los Master+ que ganan ese duelo), "challenger", "gm" (Gran Maestro o más) o "mis_victorias".
    # Las referencias por campeón (id -> Nombre#TAG) mandan sobre esto cuando juegas ese campeón.
    "comparar_con": "ganan",
    "perfil_base": "",
    "referencias": {},
    # Revisión automática al acabar cada partida propia en la Grieta.
    "revisar": True,
    # Tu rol principal (TOP, JUNGLE, MIDDLE, BOTTOM o UTILITY); vacío, el que más juegas. En cada partida manda la
    # posición que te toque en la selección y, desde la pestaña Partida, se cambia para esa partida.
    "rol": "",
    # En qué modos sale el panel ({modo: sí o no}, ver constantes.MODOS); los que falten, como vienen de fábrica.
    "modos": dict(MODOS_POR_DEFECTO),
    "recordatorios": [],
}


# config.json y clave.txt se leen y se escriben desde varios hilos (servidor del panel, vigía del cliente...).
_lock = threading.Lock()
# Si config.json no se pudo leer ni apartar al cargarlo, no se escribe encima en todo el arranque: ahí siguen tus
# datos y lo que hay en memoria son los valores por defecto (o la copia). Dice por qué.
_no_pisar = ""


def _con_reintentos[T](fn: Callable[[], T]) -> T:
    """fn(), reintentándolo un momento si Windows dice que el archivo está ocupado (PermissionError).

    Pasa si otro lo tiene abierto justo entonces (el antivirus, el proceso que graba leyendo la configuración...).
    A la quinta, si sigue ocupado, el error sale.
    """
    for _intento in range(4):
        try:
            return fn()
        except PermissionError:
            time.sleep(0.1)
    return fn()


def escribir_atomico(ruta: str | Path, texto: str) -> None:
    """Escribe un archivo de texto entero o nada.

    Va primero a un temporal en la misma carpeta y luego se cambia por el de verdad (os.replace): si algo falla a
    medias, o se va la luz, queda el archivo de antes entero, nunca uno a medio escribir.
    """
    ruta = Path(ruta)
    fd, temporal = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.", suffix=".tmp")
    try:
        with open(fd, "w", encoding="utf-8") as f:
            f.write(texto)
            f.flush()
            os.fsync(f.fileno())
        _con_reintentos(lambda: os.replace(temporal, ruta))
    finally:
        try:
            os.unlink(temporal)  # si se cambió ya no está; si no, fuera el temporal a medias
        except OSError:
            pass


def _ruta_copia() -> Path:
    return RUTA_CONFIG.with_name(RUTA_CONFIG.name + ".copia")


def _ruta_rota() -> Path:
    return RUTA_CONFIG.with_name(RUTA_CONFIG.name + ".roto")


def _texto(cfg: Cfg) -> str:
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def _objeto(texto: str) -> Cfg:
    datos = json.loads(texto)
    if not isinstance(datos, dict):
        raise ValueError(f"no es un objeto JSON sino {type(datos).__name__}")
    return datos


def _copiar(texto: str) -> None:
    """Deja en config.json.copia el último config.json bueno: de ahí se tira si un día aparece roto."""
    copia = _ruta_copia()
    try:
        if not copia.is_file() or copia.read_text(encoding="utf-8") != texto:
            escribir_atomico(copia, texto)
    except OSError as e:
        logger.warning("No se pudo guardar la copia de config.json: %r", e)


def _recuperar(error: Exception) -> Cfg:
    """config.json está roto o no se puede leer: lo aparta (config.json.roto) y tira de la copia, si la hay.

    Devuelve lo que se salva de la configuración ({} si nada). Nunca escribe encima del archivo roto: si no se
    puede apartar, no se guarda nada en config.json hasta el siguiente arranque.
    """
    global _no_pisar
    logger.warning("AVISO: config.json no se pudo leer (%r)", error)
    try:
        os.replace(RUTA_CONFIG, _ruta_rota())
        logger.warning("AVISO: el config.json que no se podía leer queda en %s", _ruta_rota())
    except OSError as e:
        _no_pisar = f"al arrancar no se pudo leer ni apartar ({e!r}); se deja como está"
        logger.error("AVISO: config.json tampoco se pudo apartar (%r); no se escribirá encima hasta reiniciar la app", e)
    try:
        texto = _ruta_copia().read_text(encoding="utf-8")
        recuperado = _objeto(texto)
    except (OSError, ValueError) as e:
        logger.warning("AVISO: no hay copia buena de config.json (%r); sigo con los valores por defecto", e)
        texto, recuperado = _texto(POR_DEFECTO), {}
    else:
        logger.info("Configuración recuperada de la copia (%s)", _ruta_copia())
    if not _no_pisar:
        try:
            escribir_atomico(RUTA_CONFIG, texto)
        except OSError as e:
            logger.error("No se pudo rehacer config.json: %r", e)
    return recuperado


# El tope de espacio de las grabaciones más pequeño que vale (grabaciones.MIN_GB; aquí para no importar de allí).
MIN_GB_GRABACIONES = 5


def normalizar(cfg: Cfg) -> Cfg:
    """Arregla en cfg los valores de antes que ya no valen. Devuelve cfg.

    - grabacion_max_gb: hasta la 2.1 se podía poner 0 («sin límite») y las grabaciones llenaban el disco, unos 2-3 GB
      por partida. Ahora hay tope siempre: el de fábrica si no hay uno que valga. Tampoco valen NaN ni Infinity (el
      JSON de Python los admite si alguien los escribe a mano): con NaN, grabacion.limpiar no veía nunca el tope
      cumplido y borraba el vídeo de todas las partidas viejas; con Infinity no borraba nada.
    """
    try:
        gb = float(cfg.get("grabacion_max_gb") or 0)
    except (TypeError, ValueError):
        gb = 0
    if not math.isfinite(gb) or gb < MIN_GB_GRABACIONES:
        cfg["grabacion_max_gb"] = POR_DEFECTO["grabacion_max_gb"]
    return cfg


def cargar() -> Cfg:
    # Copia entera: con dict() las listas y diccionarios de dentro (cuentas, notas, modos...) serían los de POR_DEFECTO.
    cfg = copy.deepcopy(POR_DEFECTO)
    with _lock:
        if not RUTA_CONFIG.exists():
            escribir_atomico(RUTA_CONFIG, _texto(POR_DEFECTO))
            return cfg
        try:
            # Un momento ocupado no es estar roto: antes de apartarlo se reintenta.
            texto = _con_reintentos(lambda: RUTA_CONFIG.read_text(encoding="utf-8"))
            cfg.update(_objeto(texto))
        except (OSError, ValueError) as e:
            cfg.update(_recuperar(e))
        else:
            _copiar(texto)
    return normalizar(cfg)


def guardar(cfg: Cfg) -> None:
    texto = _texto(cfg)
    with _lock:
        if _no_pisar:
            logger.warning("No guardo config.json: %s", _no_pisar)
            return
        escribir_atomico(RUTA_CONFIG, texto)
        _copiar(texto)


# El registro (logging): cada módulo apunta en su logger y esto dice adónde va y con qué forma.
FORMATO_REGISTRO = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configurar_registro() -> None:
    """Configura el registro de la app una vez, al arrancar: fecha y hora, nivel, módulo y mensaje.

    Lanzada con pyw no hay consola: todo va a deepprep.log, también lo que no pasa por logging (los errores de un
    hilo que muere, los de Qt...). Desde una consola sale por ella.
    """
    if sys.stderr is None:
        registro = open(RUTA_REGISTRO, "a", encoding="utf-8", buffering=1)  # noqa: SIM115  el registro dura lo que la app
        sys.stdout = sys.stderr = registro
    logging.basicConfig(level=logging.INFO, format=FORMATO_REGISTRO, datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stderr)


def cerrar_registro() -> None:
    """Cierra deepprep.log si el registro va ahí (sin consola), para poder borrar su carpeta: la demo, al salir."""
    logging.shutdown()
    registro = sys.stderr
    if registro is not None and getattr(registro, "name", None) == str(RUTA_REGISTRO):
        sys.stdout = sys.stderr = None
        registro.close()


class Configuracion:
    """La configuración en uso (valores) y dónde se guarda cuando cambia.

    La de la app sale de config.json y se guarda ahí (de_archivo). La de las pruebas y las herramientas solo vive en
    memoria (en_memoria): la app la usa igual, pero no escribe nada.
    """

    def __init__(self, valores: Cfg, guardar: Callable[[Cfg], None] | None = None) -> None:
        self.valores = valores
        self._guardar = guardar

    @classmethod
    def de_archivo(cls) -> Self:
        return cls(cargar(), guardar)

    @classmethod
    def en_memoria(cls, valores: Cfg) -> Self:
        return cls(valores)

    def guardar(self) -> None:
        if self._guardar is not None:
            self._guardar(self.valores)


def leer_clave() -> str:
    try:
        with _lock:  # que no esté abierta justo cuando guardar_clave la cambia (Windows no lo dejaría)
            return RUTA_CLAVE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def guardar_clave(clave: str) -> None:
    with _lock:
        escribir_atomico(RUTA_CLAVE, clave.strip())
