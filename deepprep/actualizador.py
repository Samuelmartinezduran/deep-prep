"""Instalación y actualizaciones de la app empaquetada (la que se pasa a los amigos).

- Instalar: la primera vez que se abre el .exe desde donde se haya descomprimido, se copia a
  %LOCALAPPDATA%\\Programs\\DeepPrep, deja un acceso directo en el escritorio y arranca desde ahí.
- Actualizar: cada 6 horas mira la última versión publicada en GitHub. Si hay una nueva, la descarga,
  comprueba que la ha firmado el autor (firma.py) y que ha llegado entera (sha256), y la instala cuando no estorba:
  sin partida, sin selección, sin grabación y sin revisión pendiente. Sola espera a que la ventana esté cerrada; con
  «Actualizar ahora», en el aviso de la versión nueva, se instala en el momento.
  Los datos del usuario están en otra carpeta y no se tocan.
- De Porofesor a Deep Prep: hasta la 1.0.2 la app se llamaba Porofesor. Esas versiones se actualizan desde
  su repositorio de descargas, donde va también la 2.0.0 (zip puente, ver herramientas/publicar.py), y piden
  instalarla en %LOCALAPPDATA%\\Programs\\Porofesor. La 2.0.0 se instala en la carpeta nueva, cambia los
  accesos directos y borra el programa viejo; los datos los muda config.py al abrirse la copia instalada.

Desde el código (la copia de Samuel) no hace nada de esto.
"""

import ctypes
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
from collections.abc import Callable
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
# Notas de la versión que se acaba de descargar: la versión nueva las enseña una vez al abrirse.
NOVEDADES = config.DATOS / "novedades.json"
# Última versión cuyas novedades se han visto. Si no está, quien viene de una versión que no la guardaba.
VISTA = config.DATOS / "version_vista.txt"
DESLIGADO = SIN_VENTANA | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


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
    if exe.is_file():
        subprocess.Popen([str(exe)], cwd=str(CARPETA_PROGRAMA), creationflags=DESLIGADO)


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
    """Lo intenta durante medio minuto: el antivirus o Windows pueden tener algo abierto. Devuelve el último error."""
    error: OSError | None = None
    for _intento in range(20):
        try:
            hacer()
            return None
        except OSError as e:
            error = e
            time.sleep(1.5)
    return error


def _copiar_al_disco(origen: str, destino: str) -> str:
    """copy2, y hasta que no está escrito en el disco no vuelve: si se va la luz, no queda un archivo lleno de ceros."""
    shutil.copy2(origen, destino)
    os.chmod(destino, stat.S_IWRITE)  # uno de solo lectura no se podría abrir aquí ni borrar la próxima vez
    with open(destino, "r+b") as f:
        os.fsync(f.fileno())
    return destino


def _tamanos(carpeta: Path) -> dict[Path, int]:
    return {f.relative_to(carpeta): f.stat().st_size for f in carpeta.rglob("*") if f.is_file()}


def _preparar(origen: Path, instalada: Path, nueva: Path) -> None:
    """La versión nueva entera en su carpeta aparte, con lo que hubiera en la instalada que no es del programa."""
    if nueva.exists():
        shutil.rmtree(nueva)
    shutil.copytree(origen, nueva, ignore=shutil.ignore_patterns(EXE_VIEJO), copy_function=_copiar_al_disco)
    if _tamanos(nueva) != {f: t for f, t in _tamanos(origen).items() if f.name != EXE_VIEJO}:
        raise OSError(f"La copia en {nueva} no ha quedado igual")
    _marcar_version(nueva)
    # _internal es del empaquetado: lo que la nueva ya no trae sobra. Fuera de ahí puede haber algo de la persona.
    for archivo in _tamanos(instalada) if instalada.exists() else ():
        if archivo.parts[0] != "_internal" and archivo.name != EXE_VIEJO and not (nueva / archivo).exists():
            (nueva / archivo).parent.mkdir(parents=True, exist_ok=True)
            _copiar_al_disco(str(instalada / archivo), str(nueva / archivo))


def _cambiar(origen: Path, destino: Path, nueva: Path, anterior: Path) -> None:
    """Aparta la instalada y pone la nueva en su sitio. Si lo segundo falla, la instalada vuelve."""
    if destino.exists():
        if anterior == origen:  # han abierto a mano la apartada: no puede borrarse a sí misma
            raise OSError(f"Ya hay una instalada en {destino}")
        if _en_uso(destino):  # Windows sí deja renombrar la carpeta de un programa abierto, y se quedaría sin sus archivos
            raise PermissionError(f"Aún corre algo desde {destino}")
        if anterior.exists():
            shutil.rmtree(anterior)
        os.rename(destino, anterior)
    try:
        os.rename(nueva, destino)
    except OSError:
        if anterior.exists() and anterior != origen:
            os.rename(anterior, destino)
        raise


def _poner(origen: Path, destino: Path) -> OSError | None:
    """Instala en destino la versión que hay en origen, o la deja como estaba y devuelve por qué.

    Primero se copia entera al lado y luego se cambian los nombres de las dos carpetas, que es un momento: en destino
    nunca hay mezcla de versiones. La de antes se queda en «.anterior» hasta que la nueva arranca (_quitar_apartadas).
    """
    nueva, anterior = _al_lado(destino)
    instalada = destino if destino.exists() else anterior  # se quedó apartada si se fue la luz entre los dos cambios
    error = _reintentar(lambda: _preparar(origen, instalada, nueva)) or _reintentar(
        lambda: _cambiar(origen, destino, nueva, anterior)
    )
    if error:
        shutil.rmtree(nueva, ignore_errors=True)
        if not destino.exists() and anterior.exists() and anterior != origen:  # tampoco se pudo volver atrás
            _reintentar(lambda: os.rename(anterior, destino))
    return error


def _apuntar_fallo(error: OSError) -> None:
    try:
        FALLO.parent.mkdir(parents=True, exist_ok=True)
        FALLO.write_text(f"{__version__}: {error!r}", encoding="utf-8")
    except OSError:
        pass


def _fallo_hace_poco() -> bool:
    try:
        return time.time() - FALLO.stat().st_mtime < TRAS_UN_FALLO_S
    except OSError:
        return False


def _quitar_apartadas() -> None:
    """Lo que deja _poner al lado, cuando ya ha arrancado la versión instalada."""
    for carpeta in _al_lado(CARPETA_PROGRAMA):
        shutil.rmtree(carpeta, ignore_errors=True)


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
    subprocess.Popen([str(exe)], cwd=str(CARPETA_PROGRAMA), creationflags=DESLIGADO)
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
    se pone en su sitio (_poner) y se abre. Sin modo (lo piden la 1.0.0 y la 1.0.1), se decide por el arranque del PC.

    Si la pide una Porofesor (1.0.x), DESTINO es su carpeta (...\\Programs\\Porofesor): la versión nueva se instala
    en la de Deep Prep, sin Porofesor.exe, pone los accesos directos nuevos y quita los viejos y el programa viejo."""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if h:
        k32.WaitForSingleObject(h, 120_000)
        k32.CloseHandle(h)
    origen = Path(sys.executable).parent
    destino = Path(destino)
    vieja: Path | None = None
    if destino.name.lower() == "porofesor" and destino.resolve() != CARPETA_PROGRAMA.resolve():
        vieja, destino = destino, CARPETA_PROGRAMA
    error = _poner(origen, destino)
    if not error:
        if vieja:
            _pasar_de_porofesor(destino / EXE, vieja)
    else:
        logger.error("No se pudo instalar la %s en %s: %r. Se abre la que había.", __version__, destino, error)
        _apuntar_fallo(error)
        if vieja:  # la Porofesor de antes sigue entera: se abre esa, que ya lo volverá a intentar
            destino = vieja
    if modo not in ("--oculta", "--mostrar"):
        modo = "--oculta" if _segundos_encendido() < ARRANQUE_RECIENTE_S else "--mostrar"
    exe = destino / (EXE_VIEJO if destino == vieja else EXE)
    if not exe.is_file():
        logger.error("No está %s: hay que volver a descargar la app", exe)
        return False
    subprocess.Popen([str(exe)] + (["--oculta"] if modo == "--oculta" else []), cwd=str(destino), creationflags=DESLIGADO)
    if not error:
        logger.info("Versión %s instalada; se abre %s", __version__, "escondida" if modo == "--oculta" else "a la vista")
    return not error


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

    def arrancar(self) -> None:
        if config.CONGELADA:
            # Restos de una actualización ya instalada.
            if not Path(sys.executable).resolve().is_relative_to(CARPETA_DESCARGA.resolve()):
                shutil.rmtree(CARPETA_DESCARGA / "nueva", ignore_errors=True)
            if Path(sys.executable).parent.resolve() == CARPETA_PROGRAMA.resolve():
                threading.Thread(target=_quitar_apartadas, name="apartadas", daemon=True).start()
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
