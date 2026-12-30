"""Instalación y actualizaciones de la app empaquetada (la que se pasa a los amigos).

- Instalar: la primera vez que se abre el .exe desde donde se haya descomprimido, se copia a
  %LOCALAPPDATA%\\Programs\\DeepPrep, deja un acceso directo en el escritorio y arranca desde ahí.
- Actualizar: cada 6 horas mira la última versión publicada en GitHub. Si hay una nueva, la descarga,
  comprueba que la ha firmado el autor (firma.py) y que ha llegado entera (sha256), y la instala cuando no estorba:
  sin partida, sin selección, sin grabación y sin revisión pendiente. Sola espera a que la ventana esté cerrada; con
  «Actualizar ahora», en el aviso de la versión nueva, se instala en el momento. La versión nueva se comprueba entera
  antes de ponerla y, si no llega a arrancar, vuelve la de antes.
  Los datos del usuario están en otra carpeta y no se tocan.
- De Porofesor a Deep Prep: hasta la 1.0.2 la app se llamaba Porofesor. Esas versiones se actualizan desde
  su repositorio de descargas, donde va también la 2.0.0 (zip puente, ver herramientas/publicar.py), y piden
  instalarla en %LOCALAPPDATA%\\Programs\\Porofesor. La 2.0.0 se instala en la carpeta nueva, cambia los
  accesos directos y borra el programa viejo; los datos los muda config.py al abrirse la copia instalada.

Desde el código (la copia de Samuel) no hace nada de esto.
"""

import contextlib
import ctypes
import errno
import hashlib
import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from . import __version__, config, firma, inicio_windows
from .sistema import SIN_VENTANA, crear_acceso_directo, pedir_a_la_copia_en_marcha
from .tipos import EstadoVersion, Json, Resultado

logger = logging.getLogger(__name__)

REPO = "Samuelmartinezduran/deep-prep"
EXE = "DeepPrep.exe"
CARPETA_PROGRAMA = config.PROGRAMA
CARPETA_DESCARGA = config.DATOS / "actualizacion"
ESCRITORIO = Path(
    os.environ.get("DEEPPREP_ESCRITORIO")
    or os.environ.get("POROFESOR_ESCRITORIO")
    or Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop" / "Deep Prep.lnk"
)
# Lo que instalaba Porofesor (hasta la 1.0.2). Va al lado de lo nuevo, así que con las variables de prueba
# (DEEPPREP_PROGRAMA, DEEPPREP_ESCRITORIO) también cae en carpetas de prueba.
EXE_VIEJO = "Porofesor.exe"  # solo viene en el zip puente, para que lo encuentren las 1.0.x; no se instala
CARPETA_PROGRAMA_VIEJA = CARPETA_PROGRAMA.with_name("Porofesor")
ESCRITORIO_VIEJO = ESCRITORIO.with_name("Porofesor.lnk")
CADA = 6 * 3600
# Una actualización pedida por la 1.0.0 o la 1.0.1 no dice si reabrir la app a la vista o escondida. Con el PC
# recién encendido es el arranque con Windows (escondida); si no, lo normal es que la persona acabe de abrirla
# y esté mirando: se reabre a la vista, para que no parezca que se ha cerrado sola.
ARRANQUE_RECIENTE_S = 10 * 60
# Sin ventana propia (panel en el navegador), alguien lo está mirando si lo ha pedido hace menos de esto.
MIRANDO_S = 120
# Lo que se dice cuando «Actualizar ahora» no puede: se puede volver a pulsar o dejar que se instale sola.
OTRA_VEZ = " Vuelve a pulsar al acabar o se instalará sola."
# Se escribe si una versión descargada no se pudo instalar. Sin esto, la que se vuelve a abrir la bajaría y se cerraría
# para instalarla una y otra vez; así, sola no lo reintenta hasta pasado un día (el botón sí).
FALLO = CARPETA_DESCARGA / "fallo.txt"
TRAS_UN_FALLO_S = 24 * 3600
# La lista de los archivos del paquete ({ruta: [tamaño, sha256]}), que escribe herramientas/publicar.py. Va dentro del zip,
# así que la cubre la firma: con ella se sabe si a lo descomprimido o a la copia les falta algo.
MANIFIESTO = "manifiesto.json"
# Lo deja en su carpeta la versión instalada cuando ya ha arrancado, y dice si con la ventana o sin ella (ha_arrancado).
ARRANCADA = "arrancada.txt"
CON_VENTANA, SIN_ELLA = "con ventana", "sin ventana"
# Se le pasa a la recién instalada mientras quien la ha instalado espera a ver si arranca: si no puede, tiene que cerrarse
# con un código de error, sin quedarse a medias ni enseñar nada.
ESTRENO = "--estrenar"
# Pasado esto sigue abierta sin haber cargado: es lenta, no está rota. Se la deja en paz y no se vuelve atrás.
ESPERA_ARRANQUE_S = 10 * 60
MARGEN_DISCO = 50 * 2**20
# Lo que no se arregla reintentando: el disco lleno (39 y 112) y lo que el antivirus da por malo (225 y 226).
ERRORES_FIJOS = (39, 112, 225, 226)
# Notas de la versión que se acaba de descargar: la versión nueva las enseña una vez al abrirse.
NOVEDADES = config.DATOS / "novedades.json"
# Última versión cuyas novedades se han visto. Si no está, quien viene de una versión que no la guardaba.
VISTA = config.DATOS / "version_vista.txt"
DESLIGADO = SIN_VENTANA | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


class PaqueteIncompleto(OSError):
    """A la versión nueva le falta algo, o no es lo que se publicó: volver a copiarla no lo arregla."""


def version(texto: object) -> tuple[int, ...]:
    """'v1.2.10' -> (1, 2, 10) para comparar versiones."""
    try:
        return tuple(int(x) for x in str(texto).lstrip("vV").split("."))
    except ValueError:
        return (0,)


def _get(url: str, binario: bool = False) -> Any:
    pet = urllib.request.Request(url, headers={"User-Agent": "deep-prep", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(pet, timeout=60) as r:
        datos = r.read()
    return datos if binario else json.loads(datos)


def _url_de_la_instalada(puerto: int | None = None) -> str:
    """El panel de la copia instalada (si está en marcha): la del puerto de config.json."""
    return f"http://127.0.0.1:{puerto or config.cargar().get('puerto', 5151)}/"


def _segundos_encendido() -> float:
    try:
        k32 = ctypes.windll.kernel32
        k32.GetTickCount64.restype = ctypes.c_ulonglong
        segundos: float = k32.GetTickCount64() / 1000
        return segundos
    except (AttributeError, OSError):
        return 0


def _marcar_version(carpeta: str | Path) -> None:
    try:
        (Path(carpeta) / "version.txt").write_text(__version__, encoding="utf-8")
    except OSError:
        pass


def _version_instalada() -> str:
    """La versión instalada: la de la copia en marcha si la hay; si no, la que dejó apuntada al instalarse.

    A la copia en marcha se le pregunta por /api/estado (desde la 2.1 el canal de control no tiene /api/ajustes, que
    contestaba 404 y dejaba siempre la de version.txt), como el overlay: leerlo no cuenta como mirar el panel.
    """
    try:
        with urllib.request.urlopen(_url_de_la_instalada() + "api/estado?vista=overlay", timeout=5) as r:
            instalada: str = json.loads(r.read())["version"]["version"]
            return instalada
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        return (CARPETA_PROGRAMA / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _abrir_la_instalada() -> None:
    """Enseña la ventana de la copia instalada (o la arranca si no está en marcha)."""
    try:
        if json.loads(pedir_a_la_copia_en_marcha(_url_de_la_instalada(), "api/mostrar")).get("ok"):
            return
    except (OSError, ValueError):
        pass
    exe = CARPETA_PROGRAMA / EXE
    try:
        _abrir(exe)
    except OSError as e:
        logger.error("No se pudo abrir %s: %r", exe, e)


# --- de Porofesor a Deep Prep -------------------------------------------------------------------------------
def _en_uso(carpeta: str | Path) -> bool:
    """¿Corre algún programa de esa carpeta? Windows no deja abrir para escribir un .exe que está en marcha."""
    for exe in Path(carpeta).rglob("*.exe"):
        try:
            with open(exe, "r+b"):
                pass
        except PermissionError:
            return True
        except OSError:
            pass
    return False


def _apunta_a(acceso: Path, carpeta: str | Path) -> bool:
    """¿El acceso directo (.lnk) lleva a algo de esa carpeta? La ruta va escrita dentro, en ANSI y en UTF-16."""
    try:
        datos = acceso.read_bytes().lower()
    except OSError:
        return False
    ruta = str(carpeta)
    return any(ruta.encode(codigo, "ignore").lower() in datos for codigo in ("mbcs", "utf-16-le"))


def quitar_restos_de_porofesor(carpeta: str | Path | None = None) -> None:
    """Quita lo que dejó instalado Porofesor (1.0.x): sus accesos directos y la carpeta del programa.

    Solo los accesos directos que llevan a esa carpeta (los de quien la usa desde el código apuntan a otro sitio)
    y solo la carpeta si es una instalación y no corre nada desde ella. Lo que no se pueda quitar se apunta en el
    registro y se queda: nunca estropea la actualización. Se reintenta en cada arranque mientras quede algo.
    """
    carpeta = Path(carpeta or CARPETA_PROGRAMA_VIEJA)
    error: OSError | None = None
    try:
        if carpeta.resolve() == CARPETA_PROGRAMA.resolve():
            return
        instalada = ((carpeta / EXE_VIEJO).is_file() or (carpeta / "_internal").is_dir()) and not (carpeta / ".git").exists()
        if carpeta.exists() and not instalada:
            return  # no es una Porofesor instalada (p. ej. su código): ni la carpeta ni lo que lleva a ella
        for acceso in (ESCRITORIO_VIEJO, inicio_windows.ACCESO_VIEJO):
            if acceso.is_file() and _apunta_a(acceso, carpeta):
                acceso.unlink()
                logger.info("Quitado el acceso directo de Porofesor %s", acceso)
        if not instalada:
            return
        if _en_uso(carpeta):
            logger.warning("No borro %s: aún corre algo desde ahí; se intenta en el próximo arranque", carpeta)
            return
        for _intento in range(5):  # el antivirus puede tener algo abierto un momento
            try:
                shutil.rmtree(carpeta)
                logger.info("Borrado el programa de Porofesor (%s)", carpeta)
                return
            except OSError as e:
                error = e
                time.sleep(1)
        logger.warning("No se pudo borrar %s: %r; se queda ahí", carpeta, error)
    except Exception as e:  # la limpieza nunca puede tumbar la actualización
        logger.exception("No se pudo quitar lo que dejó Porofesor (%s): %r", carpeta, e)


def _al_lado(destino: Path) -> tuple[Path, Path]:
    """(donde se prepara la versión nueva, donde se aparta la de antes): al lado, que en otro disco no se renombra."""
    return destino.with_name(destino.name + ".nueva"), destino.with_name(destino.name + ".anterior")


def _reintentar(hacer: Callable[[], None]) -> OSError | None:
    """Lo intenta durante medio minuto: el antivirus o Windows pueden tener algo abierto. Devuelve el último error.
    Si es de los que no se pasan esperando, no insiste."""
    error: OSError | None = None
    for _intento in range(20):
        try:
            hacer()
            return None
        except OSError as e:
            error = e
            if isinstance(e, PaqueteIncompleto) or e.errno == errno.ENOSPC or getattr(e, "winerror", None) in ERRORES_FIJOS:
                break
            time.sleep(1.5)
    return error


@contextlib.contextmanager
def _turno(espera_s: float = 1) -> Iterator[bool]:
    """Un solo proceso instalando (o limpiando) a la vez en CARPETA_PROGRAMA. Da False si lo tiene otro. Se espera poco: el
    que llega segundo no tiene que instalar otra vez lo que acaba de poner el primero."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    k32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    k32.ReleaseMutex.argtypes = k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    carpeta = hashlib.sha256(os.path.normcase(CARPETA_PROGRAMA.absolute()).encode()).hexdigest()[:16]
    h = k32.CreateMutexW(None, False, f"Local\\DeepPrep-instalar-{carpeta}")
    # 0: es suyo; 0x80: también, el que lo tenía se cerró sin soltarlo. Sin cerrojo (h nulo), como si estuviera libre.
    mio = not h or k32.WaitForSingleObject(h, int(espera_s * 1000)) in (0, 0x80)
    try:
        yield mio
    finally:
        if h:
            if mio:
                k32.ReleaseMutex(h)
            k32.CloseHandle(h)


def _copiar_al_disco(origen: str, destino: str) -> str:
    """copy2, y hasta que no está escrito en el disco no vuelve: si se va la luz, no queda un archivo lleno de ceros."""
    shutil.copy2(origen, destino)
    os.chmod(destino, stat.S_IWRITE)  # uno de solo lectura no se podría abrir aquí ni borrar la próxima vez
    with open(destino, "r+b") as f:
        os.fsync(f.fileno())
    return destino


def _tamanos(carpeta: Path) -> dict[Path, int]:
    return {f.relative_to(carpeta): f.stat().st_size for f in carpeta.rglob("*") if f.is_file()}


def leer_manifiesto(carpeta: Path) -> dict[str, tuple[int, str]]:
    """{ruta: (tamaño, sha256)} de los archivos del paquete. Todos lo llevan: sin él no se sabe si está entero, y no se
    instala (tampoco uno hecho a mano con PyInstaller: para probar, herramientas/publicar.py --solo-construir)."""
    try:
        datos = json.loads((carpeta / MANIFIESTO).read_text(encoding="utf-8"))
        return {str(ruta): (int(tamano), str(huella)) for ruta, (tamano, huella) in datos.items()}
    except (FileNotFoundError, ValueError, TypeError, AttributeError) as e:
        raise PaqueteIncompleto(f"{carpeta} no trae la lista de sus archivos: {e!r}") from e


def comprobar_archivos(carpeta: Path, manifiesto: dict[str, tuple[int, str]]) -> None:
    """Lanza PaqueteIncompleto si a carpeta le falta algo del manifiesto o no es lo que se publicó."""
    for ruta, (_tamano, huella) in manifiesto.items():
        try:
            with open(carpeta / ruta, "rb") as f:
                igual = hashlib.file_digest(f, "sha256").hexdigest() == huella
        except FileNotFoundError as e:
            raise PaqueteIncompleto(f"Falta {carpeta / ruta}") from e
        if not igual:
            raise PaqueteIncompleto(f"{carpeta / ruta} no es el que se publicó")


def _comprobar_espacio(carpeta: Path, necesita: int) -> None:
    libre = shutil.disk_usage(carpeta).free
    if libre < necesita + MARGEN_DISCO:
        raise OSError(errno.ENOSPC, f"Hacen falta {(necesita + MARGEN_DISCO) >> 20} MB libres y hay {libre >> 20}")


def _preparar(origen: Path, instaladas: Iterable[Path], nueva: Path) -> None:
    """La versión nueva entera en su carpeta aparte, con lo que hubiera en las instaladas que no es del programa. Son la
    instalada y la apartada: si se fue la luz mientras se movían las cosas una a una, lo de la persona está repartido."""
    if nueva.exists():
        shutil.rmtree(nueva)
    manifiesto = leer_manifiesto(origen)
    # _internal es del empaquetado: lo que la nueva ya no trae sobra. Fuera de ahí puede haber algo de la persona.
    del_programa = {Path(ruta) for ruta in (*manifiesto, MANIFIESTO, ARRANCADA, "version.txt", EXE_VIEJO)}
    suyos: dict[Path, tuple[Path, int]] = {}  # {archivo: (en qué carpeta está, tamaño)}; si está en las dos, la primera
    for carpeta in instaladas:
        for archivo, tamano in _tamanos(carpeta).items() if carpeta.exists() else ():
            if archivo.parts[0] != "_internal" and archivo not in del_programa:
                suyos.setdefault(archivo, (carpeta, tamano))
    nueva.mkdir(parents=True)
    _comprobar_espacio(nueva, sum(t for t, _ in manifiesto.values()) + sum(t for _, t in suyos.values()))
    # Del paquete, solo lo del manifiesto: ni Porofesor.exe ni lo que hubiera en la carpeta donde se descomprimió.
    copiar = [(origen, Path(ruta)) for ruta in (*manifiesto, MANIFIESTO)] + [(de, archivo) for archivo, (de, _) in suyos.items()]
    for de, archivo in copiar:
        (nueva / archivo).parent.mkdir(parents=True, exist_ok=True)
        try:
            _copiar_al_disco(str(de / archivo), str(nueva / archivo))
        except FileNotFoundError as e:
            raise PaqueteIncompleto(f"Falta {de / archivo}") from e
    comprobar_archivos(nueva, manifiesto)
    _marcar_version(nueva)


def _mover(origen: Path, destino: Path) -> None:
    """Cambia el nombre de una carpeta. Si Windows no deja (basta con que un programa la tenga como carpeta actual), pasa
    lo que hay dentro uno a uno; si algo no se puede mover, devuelve lo ya movido.

    _internal va lo primero y el .exe, lo último: si se va la luz a medias, lo que queda no arranca, y así no da por buena
    esa carpeta ni borra la otra, donde puede haber algo de la persona (lo recoge _preparar en la siguiente instalación).
    """
    try:
        os.rename(origen, destino)
        return
    except OSError:
        if not origen.is_dir():
            raise
    destino.mkdir(exist_ok=True)
    movidas: list[Path] = []
    try:
        for cosa in sorted(origen.iterdir(), key=lambda c: (c.name != "_internal", c.name == EXE)):
            os.rename(cosa, destino / cosa.name)
            movidas.append(cosa)
    except OSError:
        for cosa in reversed(movidas):
            _reintentar(lambda cosa=cosa: os.rename(destino / cosa.name, cosa))  # type: ignore[misc]
        with contextlib.suppress(OSError):
            destino.rmdir()
        raise
    with contextlib.suppress(OSError):  # la que no se podía renombrar se queda, vacía
        origen.rmdir()


def _cambiar(origen: Path, destino: Path, nueva: Path, anterior: Path) -> None:
    """Aparta la instalada y pone la nueva en su sitio. Si lo segundo falla, la instalada vuelve."""
    if destino.exists() and any(destino.iterdir()):
        entera = (destino / EXE).is_file()
        if anterior == origen and entera:  # han abierto a mano la apartada: no puede borrarse a sí misma
            raise OSError(f"Ya hay una instalada en {destino}")
        if _en_uso(destino):  # Windows sí deja renombrar la carpeta de un programa abierto, y se quedaría sin sus archivos
            raise PermissionError(f"Aún corre algo desde {destino}")
        if entera or not (anterior / EXE).is_file():
            if anterior.exists():
                shutil.rmtree(anterior)
            _mover(destino, anterior)
        else:  # un cambio que se quedó a medias: la buena es la apartada
            shutil.rmtree(destino)
    try:
        _mover(nueva, destino)
    except OSError:
        if anterior.exists() and anterior != origen:
            _mover(anterior, destino)
        raise


def _poner(origen: Path, destino: Path) -> OSError | None:
    """Instala en destino la versión que hay en origen, o la deja como estaba y devuelve por qué.

    Primero se copia entera al lado y luego se cambian los nombres de las dos carpetas, que es un momento: en destino
    nunca hay mezcla de versiones. La de antes se queda en «.anterior» hasta que la nueva arranca (_limpiar).
    """
    nueva, anterior = _al_lado(destino)
    error = _reintentar(lambda: _preparar(origen, (destino, anterior), nueva)) or _reintentar(
        lambda: _cambiar(origen, destino, nueva, anterior)
    )
    if error:
        shutil.rmtree(nueva, ignore_errors=True)
        # Tampoco se pudo volver atrás.
        if not (destino / EXE).is_file() and (anterior / EXE).is_file() and anterior != origen:
            _reintentar(lambda: _mover(anterior, destino))
    return error


def _estrenar(origen: Path, destino: Path, *opciones: str) -> OSError | None:
    """Abre la versión recién puesta en destino y, si hay una de antes, espera a que arranque: si se cierra con un error, la
    de antes vuelve a su sitio. Devuelve por qué no ha arrancado (None: ha arrancado, o es lenta y sigue en ello)."""
    nueva, anterior = _al_lado(destino)
    hay_otra = anterior != origen and (anterior / EXE).is_file()
    try:
        p = _abrir(destino / EXE, *opciones, *([ESTRENO] if hay_otra else []))
        if hay_otra:
            _esperar_arranque(p, destino / ARRANCADA)
        return None
    except OSError as e:
        if hay_otra:
            otro = _reintentar(lambda: _cambiar(destino, destino, anterior, nueva))  # lo mismo, al revés
            if otro:
                logger.error("No se pudo volver a la versión de antes, que sigue en %s: %r", anterior, otro)
            shutil.rmtree(nueva, ignore_errors=True)
        return e


def _abrir(exe: Path, *opciones: str) -> "subprocess.Popen[bytes]":
    return subprocess.Popen([str(exe), *opciones], cwd=str(exe.parent), creationflags=DESLIGADO)


def _esperar_arranque(p: "subprocess.Popen[bytes]", marca: Path) -> None:
    """Hasta que la versión nueva dice que ha cargado. Lanza OSError si se cierra antes con un error.

    Con código 0 se ha cerrado porque ha querido (alguien la ha cerrado, o ya había otra abierta): no está rota.
    """
    fin = time.monotonic() + ESPERA_ARRANQUE_S
    while time.monotonic() < fin:
        codigo = p.poll()  # antes de mirar la marca: puede dejarla y cerrarse entre una cosa y la otra
        if marca.exists() or codigo == 0:
            return
        if codigo is not None:
            raise OSError(f"La versión nueva se ha cerrado al arrancar (código {codigo})")
        time.sleep(0.5)
    logger.warning("La versión nueva sigue abierta pero no ha acabado de cargar; no se toca")


def _apuntar_fallo(error: OSError, carpeta: Path | None = None) -> bool:
    """Apunta que esta versión no se ha podido instalar. Devuelve si la que se va a abrir (la de carpeta; si no se dice, la
    instalada) se estará quieta aunque nadie la mire, o la volvería a instalar enseguida.

    Las que traen manifiesto miran FALLO y esperan un día. Hasta la 2.3.0 no lo miran: bajarían los 70 MB y se cerrarían
    para instalarla una y otra vez. Tienen una segunda oportunidad, por si era algo pasajero; al segundo fallo seguido de la
    misma versión se les pone una carpeta con el nombre de su zip, y no pueden guardarlo. La siguiente se llama de otra forma.
    """
    repetido = False
    try:
        FALLO.parent.mkdir(parents=True, exist_ok=True)
        repetido = FALLO.is_file() and FALLO.read_text(encoding="utf-8").partition(":")[0] == __version__
        FALLO.write_text(f"{__version__}: {error!r}", encoding="utf-8")
    except (OSError, ValueError):
        pass
    if ((carpeta or CARPETA_PROGRAMA) / MANIFIESTO).is_file():
        return True
    if not repetido:
        return False
    tapon = CARPETA_DESCARGA / f"DeepPrep-{__version__}.zip"
    try:
        if tapon.is_file():
            tapon.unlink()
        tapon.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning("No se pudo evitar que se vuelva a bajar la %s: %r", __version__, e)
        return False
    logger.info("La %s ya ha fallado dos veces: la de antes no volverá a instalarla sola", __version__)
    return True


def _fallo_hace_poco() -> bool:
    try:
        return time.time() - FALLO.stat().st_mtime < TRAS_UN_FALLO_S
    except OSError:
        return False


def _olvidar_fallo() -> None:
    """Fuera el fallo apuntado si es de esta versión o de una anterior. El de una más nueva se queda: esta es la de antes,
    que ha vuelto, y sin él la instalaría otra vez."""
    try:
        if version(FALLO.read_text(encoding="utf-8").partition(":")[0]) <= version(__version__):
            FALLO.unlink()
    except OSError:
        pass


def _es_la_instalada() -> bool:
    return bool(config.CONGELADA) and Path(sys.executable).parent.resolve() == CARPETA_PROGRAMA.resolve()


def _la_de_antes_tenia_ventana() -> bool:
    """¿Hay una versión apartada a la que se le cargaba la ventana? Las que no lo apuntaban (hasta la 2.3.0) cuentan como que
    sí: es lo normal, y quedarse sin ventana al actualizar es peor que seguir en una versión vieja."""
    anterior = _al_lado(CARPETA_PROGRAMA)[1]
    if not (anterior / EXE).is_file():
        return False
    try:
        return not (anterior / ARRANCADA).read_text(encoding="utf-8").endswith(SIN_ELLA)
    except (OSError, ValueError):
        return True


def _borrar(carpetas: Iterable[Path]) -> None:
    for carpeta in carpetas:
        for _intento in range(5):  # el que ha instalado esta puede estar aún cerrándose
            shutil.rmtree(carpeta, ignore_errors=True)
            if not carpeta.exists():
                break
            time.sleep(1)


def _limpiar() -> None:
    """Lo que deja una actualización, cuando ya ha arrancado la versión instalada: la descarga, la apartada y lo preparado.
    Espera a que acabe quien la ha instalado, que corre desde la descarga."""
    with _turno(60) as mio:
        if mio:
            if not Path(sys.executable).resolve().is_relative_to(CARPETA_DESCARGA.resolve()):
                tapones = [t for t in CARPETA_DESCARGA.glob("*.zip") if t.is_dir()]  # ver _apuntar_fallo
                _borrar([CARPETA_DESCARGA / "nueva", *tapones])
            if _es_la_instalada():
                _borrar(_al_lado(CARPETA_PROGRAMA))


def _pasar_de_porofesor(exe: Path, vieja: Path) -> None:
    """Deep Prep recién instalada encima de una Porofesor (1.0.x): accesos directos nuevos y fuera los viejos."""
    quitar_restos_de_porofesor(vieja)
    try:
        crear_acceso_directo(ESCRITORIO, exe)
        # El arranque con Windows sigue como lo tenía: lo decide "siempre en marcha" de su configuración (la de
        # Porofesor, que es la que ve este proceso; los datos se mudan al abrirse la copia instalada).
        if config.cargar().get("siempre_en_marcha"):
            crear_acceso_directo(inicio_windows.ACCESO, exe, "--oculta", "Deep Prep (en segundo plano)")
    except Exception as e:  # los accesos directos tampoco pueden tumbarla
        logger.exception("No se pudieron crear los accesos directos de Deep Prep: %r", e)


# --- instalación ------------------------------------------------------------------------------------------
def instalar_si_hace_falta() -> bool:
    """En la app empaquetada abierta desde fuera de su carpeta: se instala y arranca la copia instalada.

    Devuelve True si esta copia tiene que cerrarse (ya arrancó la instalada).
    """
    if not config.CONGELADA:
        return False
    aqui = Path(sys.executable).parent.resolve()
    if aqui == CARPETA_PROGRAMA.resolve():
        return False
    with _turno() as mio:
        if not mio:
            logger.info("Ya se está instalando una versión; no hago nada")
            return True
        return _instalar(aqui)


def _instalar(aqui: Path) -> bool:
    # Abrir el .exe de un zip viejo no puede pisar una versión más nueva ya instalada (se actualizó sola).
    instalada = _version_instalada()
    if version(instalada) > version(__version__):
        logger.info("Ya está instalada la %s, más nueva que esta %s: abro esa", instalada, __version__)
        _abrir_la_instalada()
        return True
    _cerrar_la_instalada()
    error = _poner(aqui, CARPETA_PROGRAMA)
    if error:
        logger.error("No se pudo instalar la %s en %s: %r", __version__, CARPETA_PROGRAMA, error)
        if not (CARPETA_PROGRAMA / EXE).is_file():
            return False  # sin instalar también funciona: sigue desde donde se ha abierto
        _abrir_la_instalada()
        return True
    try:
        VISTA.parent.mkdir(parents=True, exist_ok=True)
        VISTA.write_text(__version__, encoding="utf-8")  # instalación nueva: no hay novedades que contar
    except OSError:
        pass
    exe = CARPETA_PROGRAMA / EXE
    crear_acceso_directo(ESCRITORIO, exe)
    # Descargada a mano encima de una Porofesor (ya cerrada arriba): fuera sus accesos directos y su programa.
    quitar_restos_de_porofesor()
    error = _estrenar(aqui, CARPETA_PROGRAMA)
    if error:
        logger.error("La versión %s no arranca: %r. Se abre la que hay.", __version__, error)
        _apuntar_fallo(error)
        _abrir_la_instalada()
    return True


def _cerrar_la_instalada(puerto: int | None = None) -> None:
    """Si ya hay una Deep Prep (o una Porofesor) en marcha, se le pide que se cierre antes de reinstalar."""
    url = _url_de_la_instalada(puerto)
    try:
        pedir_a_la_copia_en_marcha(url, "api/salir")
    except OSError:
        return
    for _ in range(30):  # hasta que suelte el puerto
        time.sleep(0.5)
        try:
            urllib.request.urlopen(url + "api/estado", timeout=1).read()
        except OSError:
            return


def terminar_actualizacion(pid: str | int, destino: str | Path, modo: str | None = None) -> bool:
    """Lo hace la versión nueva ("--actualizar PID DESTINO [--oculta|--mostrar]"): espera a que la vieja se cierre,
    se pone en su sitio (_poner), se abre y, si no arranca, deja otra vez la de antes (_estrenar). Sin modo (lo piden la
    1.0.0 y la 1.0.1), se decide por el arranque del PC.

    Si la pide una Porofesor (1.0.x), DESTINO es su carpeta (...\\Programs\\Porofesor): la versión nueva se instala
    en la de Deep Prep, sin Porofesor.exe, pone los accesos directos nuevos y quita los viejos y el programa viejo."""
    with _turno() as mio:
        if not mio:
            logger.warning("Ya se está instalando otra versión; la %s no se instala", __version__)
            return False
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if h:
            k32.WaitForSingleObject(h, 120_000)
            k32.CloseHandle(h)
        if modo not in ("--oculta", "--mostrar"):
            modo = "--oculta" if _segundos_encendido() < ARRANQUE_RECIENTE_S else "--mostrar"
        return _actualizar(Path(sys.executable).parent, Path(destino), modo == "--oculta")


def _actualizar(origen: Path, destino: Path, oculta: bool) -> bool:
    vieja: Path | None = None
    if destino.name.lower() == "porofesor" and destino.resolve() != CARPETA_PROGRAMA.resolve():
        vieja, destino = destino, CARPETA_PROGRAMA
    opciones = ["--oculta"] if oculta else []
    error = _poner(origen, destino)
    if not error:
        if vieja:
            _pasar_de_porofesor(destino / EXE, vieja)
        error = _estrenar(origen, destino, *opciones)
    if not error:
        logger.info("Versión %s instalada; se abre %s", __version__, "escondida" if oculta else "a la vista")
        return True
    logger.error("No se pudo instalar la %s en %s: %r. Se abre la que había.", __version__, destino, error)
    exe = destino / EXE
    if vieja and (vieja / EXE_VIEJO).is_file():  # la Porofesor de antes sigue entera: ya lo volverá a intentar
        exe = vieja / EXE_VIEJO
    if not _apuntar_fallo(error, exe.parent):
        opciones = []  # con la ventana a la vista no se instala nada solo
    try:
        _abrir(exe, *opciones)
    except OSError as e:
        logger.error("No se pudo abrir %s: %r. Hay que volver a descargar la app", exe, e)
    return False


# --- actualizaciones ----------------------------------------------------------------------------------------
class Actualizador:
    def __init__(self, app: Any, repo: str = REPO) -> None:
        """app: la app (de ella mira fase, modo, grabador, revisando, al_salir, ventana_visible y ultima_consulta);
        en las pruebas, una de mentira o None."""
        self.app = app
        self.repo = repo
        self.estado: EstadoVersion = {"version": __version__, "nueva": None, "lista": False, "error": ""}
        self._carpeta_nueva: Path | None = None
        self._cerrojo = threading.Lock()
        self._aplicada = False
        self.cargada = threading.Event()  # la app ya ha acabado de arrancar, bien o mal (ha_arrancado)
        self._cargada_bien = False

    def ha_arrancado(self, ventana: bool = True, bien: bool = True) -> None:
        """Lo llama __main__ cuando la ventana ya ha cargado (sin ella, arranca_sin_ventana). Deja la marca que espera quien
        ha instalado esta versión y, desde ese momento, sobra la de antes (bien=False: no sobra)."""
        if _es_la_instalada():
            try:
                config.escribir_atomico(CARPETA_PROGRAMA / ARRANCADA, f"{__version__} {CON_VENTANA if ventana else SIN_ELLA}")
            except OSError as e:
                logger.warning("No se pudo apuntar que la app ha arrancado: %r", e)
            _olvidar_fallo()
        self._cargada_bien = bien
        self.cargada.set()

    def arranca_sin_ventana(self, ha_fallado: bool) -> bool:
        """La app va a seguir sin ventana, porque así se le ha pedido o porque no ha cargado (ha_fallado). Devuelve False si
        tiene que cerrarse con error, para que vuelva la de antes: recién instalada y con una de antes que sí la cargaba.

        Si la de antes tampoco la cargaba, volver a ella no arregla nada y la dejaría sin actualizarse nunca.
        """
        peor = ha_fallado and _la_de_antes_tenia_ventana()
        if peor and ESTRENO in sys.argv:
            return False
        self.ha_arrancado(ventana=False, bien=not peor)
        return True

    def arrancar(self) -> None:
        if config.CONGELADA:
            # Lo de Porofesor que no se pudo quitar al pasar a Deep Prep (p. ej. aún corría algo desde ahí).
            if CARPETA_PROGRAMA_VIEJA.exists() or ESCRITORIO_VIEJO.exists() or inicio_windows.ACCESO_VIEJO.exists():
                threading.Thread(target=quitar_restos_de_porofesor, name="restos", daemon=True).start()
            threading.Thread(target=self._bucle, name="actualizador", daemon=True).start()
            if self._faltan_novedades():
                threading.Thread(target=self._bajar_novedades, name="novedades", daemon=True).start()

    def _faltan_novedades(self) -> bool:
        try:
            vista = VISTA.read_text(encoding="utf-8").strip()
        except OSError:
            vista = ""
        return vista != __version__ and not self.novedades()

    def _bajar_novedades(self) -> None:
        """Recién actualizada desde una versión que no bajó las notas (la 1.0.0): se piden a GitHub."""
        try:
            rel = _get(f"https://api.github.com/repos/{self.repo}/releases/tags/v{__version__}")
            NOVEDADES.write_text(
                json.dumps({"version": __version__, "notas": rel.get("body") or ""}, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as e:  # noqa: BLE001  sin red: se quedan sin novedades esta vez
            logger.warning("No se pudieron leer las novedades de %s: %s", __version__, e)

    def _bucle(self) -> None:
        # Hasta que la app no carga no se borra lo de antes ni se busca otra versión (se descomprime donde limpia _limpiar).
        if self.cargada.wait(ESPERA_ARRANQUE_S) and self._cargada_bien:
            _limpiar()
        ultima = 0.0
        while True:
            try:
                if time.time() - ultima > CADA:
                    ultima = time.time()
                    self.comprobar()
                if self.estado["lista"] and self.puede_instalar() and self.aplicar():
                    return
            except Exception as e:  # noqa: BLE001  sin red o GitHub caído: se reintenta más tarde
                self.estado["error"] = str(e)[:200]
                logger.warning("No se pudo actualizar: %s", e)
            time.sleep(60)

    def comprobar(self) -> bool:
        """Mira la última versión publicada; si es más nueva, la descarga y la deja lista."""
        rel = _get(f"https://api.github.com/repos/{self.repo}/releases/latest")
        nueva = rel.get("tag_name", "")
        if version(nueva) <= version(__version__):
            return False
        if self.estado["lista"] and version(nueva) <= version(self.estado["nueva"]):
            return False  # ya está bajada, esperando a poder instalarse: no se vuelven a bajar 70 MB cada 6 horas
        activos = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        zip_nombre = next((n for n in activos if n.endswith(".zip")), None)
        if not zip_nombre or f"{zip_nombre}.sha256" not in activos:
            raise RuntimeError(f"La versión {nueva} no trae el zip con su huella")
        if f"{zip_nombre}.firma" not in activos:
            raise RuntimeError(f"La versión {nueva} no está firmada; no se instala")
        huella = _get(activos[f"{zip_nombre}.sha256"], binario=True).decode().split()[0].lower()
        # La firma es de la huella y del número de versión: se mira antes de bajar el zip, que son 70 MB.
        if not firma.firma_valida(nueva, huella, _get(activos[f"{zip_nombre}.firma"], binario=True).decode("ascii", "replace")):
            raise RuntimeError(f"La firma de la versión {nueva} no es del autor; no se instala")
        CARPETA_DESCARGA.mkdir(parents=True, exist_ok=True)
        zip_ruta = CARPETA_DESCARGA / zip_nombre
        datos = _get(activos[zip_nombre], binario=True)
        if hashlib.sha256(datos).hexdigest() != huella:
            raise RuntimeError(f"La descarga de {nueva} no coincide con su huella; no se instala")
        zip_ruta.write_bytes(datos)
        destino = CARPETA_DESCARGA / "nueva"
        # Con el cerrojo de aplicar: «Actualizar ahora» no puede lanzar el .exe de una carpeta a medio descomprimir.
        with self._cerrojo:
            if self._aplicada:
                return False
            self._carpeta_nueva = None
            self.estado["lista"] = False  # hasta que esté entera la nueva
            shutil.rmtree(destino, ignore_errors=True)
            with zipfile.ZipFile(zip_ruta) as z:
                z.extractall(destino)
            zip_ruta.unlink(missing_ok=True)
            exe = next(destino.rglob(EXE), None)
            if not exe:
                raise RuntimeError(f"La versión {nueva} no trae {EXE}")
            self._carpeta_nueva = exe.parent
        try:
            NOVEDADES.write_text(
                json.dumps({"version": nueva.lstrip("vV"), "notas": rel.get("body") or ""}, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass
        self.estado.update({"nueva": nueva.lstrip("vV"), "lista": True, "error": ""})
        logger.info("Versión %s descargada; se instala en cuanto no estorbe", nueva)
        return True

    def novedades(self) -> Json | None:
        """Lo nuevo de esta versión si se acaba de instalar y aún no se ha visto; si no, None."""
        try:
            n = json.loads(NOVEDADES.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return n if n.get("version") == __version__ else None

    def novedades_vistas(self) -> Resultado:
        NOVEDADES.unlink(missing_ok=True)
        try:
            VISTA.write_text(__version__, encoding="utf-8")
        except OSError:
            pass
        return {"ok": True}

    def que_estorba(self) -> str:
        """Por qué no se puede instalar ahora (vacío si nada lo impide): cola, selección, partida, grabación o revisión.
        Instalar cierra la app un momento, y eso no puede pasar en medio de una partida ni perder su revisión."""
        app = self.app
        if app.fase in ("Matchmaking", "ReadyCheck"):
            return "Ahora no: estás en cola." + OTRA_VEZ
        if app.fase == "ChampSelect":
            return "Ahora no: estás en la selección de campeones." + OTRA_VEZ
        if app.fase not in (None, "None", "Lobby", "EndOfGame") or app.modo != "previa":
            return "Ahora no: estás en partida." + OTRA_VEZ
        if app.grabador and app.grabador.activa():
            return "Ahora no: hay una grabación en marcha." + OTRA_VEZ
        if app.revisando:
            return "Ahora no: se está haciendo la revisión de la partida, que tarda un par de minutos." + OTRA_VEZ
        return ""

    def puede_instalar(self) -> bool:
        """Sola: cuando nada estorba (que_estorba) y nadie mira la ventana, porque instalar cierra la app y cerrarla
        delante de alguien parece que se ha roto."""
        app = self.app
        visible = getattr(app, "ventana_visible", None)
        mirando = visible() if visible else time.time() - getattr(app, "ultima_consulta", 0) < MIRANDO_S
        return not self.que_estorba() and not mirando and not _fallo_hace_poco()

    def actualizar_ahora(self) -> Resultado:
        """El botón «Actualizar ahora»: con la versión nueva ya descargada y sin nada que estorbe, se instala ya, con la
        ventana a la vista (lo ha pedido quien la mira) y se vuelve a abrir a la vista."""
        if not self.estado["lista"]:
            return {"ok": False, "error": "No hay ninguna versión nueva descargada."}
        motivo = self.que_estorba()
        if motivo:
            return {"ok": False, "error": motivo}
        # Un momento antes de cerrar, para que la ventana diga «Instalando» (como App.salir).
        threading.Timer(0.5, self.aplicar, kwargs={"mostrar": True}).start()
        return {"ok": True}

    def aplicar(self, mostrar: bool = False) -> bool:
        """Arranca la versión nueva (desde la descarga) para que espere a que esta se cierre y se instale ella.
        mostrar: la nueva se abre a la vista; si no, escondida (la instalación sola, con la ventana cerrada).

        Devuelve True si la ha lanzado. Si Windows no deja abrirla (el antivirus se la ha llevado, por ejemplo), la app
        sigue como estaba y la descarga se repite en la siguiente comprobación."""
        with self._cerrojo:  # el botón y el bucle podrían llegar a la vez: solo se lanza una
            carpeta = self._carpeta_nueva
            if carpeta is None or self._aplicada:  # sin versión descargada no se llega aquí
                return False
            self._aplicada = True
        nueva = carpeta / EXE
        try:
            subprocess.Popen(
                [str(nueva), "--actualizar", str(os.getpid()), str(CARPETA_PROGRAMA), "--mostrar" if mostrar else "--oculta"],
                cwd=str(carpeta),
                creationflags=DESLIGADO,
            )
        except OSError as e:
            logger.error("No se pudo abrir la versión %s descargada (%s): %r", self.estado["nueva"], nueva, e)
            with self._cerrojo:
                self._aplicada, self._carpeta_nueva = False, None
            self.estado.update({"lista": False, "error": f"No se pudo abrir la versión nueva: {e}"[:200]})
            return False
        logger.info(
            "Instalando la versión %s%s; la app se reabre sola", self.estado["nueva"], " (pedida a mano)" if mostrar else ""
        )
        if self.app.al_salir:
            self.app.al_salir()
        else:
            os._exit(0)
        return True
