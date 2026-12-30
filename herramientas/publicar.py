"""Empaqueta la app y publica una versión nueva en GitHub (los amigos la reciben sola).

Uso: py herramientas/publicar.py 2.0.1 "Qué cambia" [--puente]   (sin versión: solo empaqueta, para probar)
     py herramientas/publicar.py [2.0.1] [--puente] --solo-construir CARPETA

1. Antes de nada comprueba que se puede publicar (comprobar_que_se_puede): la versión es X.Y.Z y mayor que la última
   publicada, está puesta en deepprep/__init__.py, no hay cambios sin guardar, el commit está en GitHub y la clave de firma
   de este PC (ver firmar.py) la acepta también la última versión publicada, que es la que tienen instalada los amigos.
   Si la versión no está puesta, la pone y se para, para que se suba con su commit.
2. Pasa lo mismo que la CI: ruff format --check, ruff check, mypy y las pruebas con cobertura (y su mínimo). Si
   algo falla, no publica. ruff, mypy y coverage salen del entorno de desarrollo si lo hay
   (.venv en el proyecto o ~/.venvs/deep-prep); si no, de este mismo python.
3. Empaqueta con PyInstaller + ffmpeg, sin lo que no se usa de Qt, y con la lista de sus archivos (manifiesto.json).
4. Comprime en empaquetado/DeepPrep-X.Y.Z.zip con su huella (.sha256), abre la app de ese zip escondida y en carpetas aparte
   para ver que arranca, y lo firma (.firma).
5. Crea la versión en borrador en el repositorio público de Deep Prep (código y descargas), con la etiqueta en el commit
   que se ha construido, sube los tres archivos y la publica al final: nadie la ve a medio subir.
6. Con --puente, publica también la misma versión en el repositorio de descargas de Porofesor, del que se
   actualizan las 1.0.x, con el zip puente (empaquetado/puente/, ver comprimir): así les llega sola.
La clave de GitHub sale del administrador de credenciales de git; no se guarda en ningún sitio.

Con --solo-construir CARPETA hace los pasos 2 a 4, pero todo dentro de CARPETA (lo de PyInstaller, el zip
con su huella y, con --puente, el zip puente en CARPETA/puente), sin firmar y sin subir nada. Tampoco cambia la versión: si se
le da una, tiene que ser la de deepprep/__init__.py.
"""

import ast
import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from deepprep import actualizador, sistema  # noqa: E402  hace falta la ruta de arriba
from herramientas import firmar  # noqa: E402

EMP = RAIZ / "empaquetado"
DIST = EMP / "dist" / "DeepPrep"
FFMPEG_ZIP = EMP / "descargas" / "ffmpeg-essentials.zip"
REPO = "Samuelmartinezduran/deep-prep"
# Donde miran si hay versión nueva Porofesor 1.0.0, 1.0.1 y 1.0.2 (lo llevan escrito y no se puede cambiar).
REPO_PUENTE = "Samuelmartinezduran/porofesor-descargas"
# Donde suele estar el entorno de desarrollo (py -m pip install -e ".[dev]"), con ruff, mypy y coverage.
ENTORNOS_DEV = (RAIZ / ".venv", Path.home() / ".venvs" / "deep-prep")


def paso(texto):
    print(f"\n== {texto}", flush=True)


def leer_argumentos(argv):
    """(versión, notas, puente, carpeta de --solo-construir o None) de los argumentos (sin el nombre del programa)."""
    args = list(argv)
    solo = None
    if "--solo-construir" in args:
        i = args.index("--solo-construir")
        if i + 1 >= len(args) or args[i + 1].startswith("--"):
            sys.exit("--solo-construir necesita la carpeta donde dejarlo todo")
        solo = Path(args[i + 1]).resolve()
        del args[i : i + 2]
    puente = "--puente" in args
    args = [a for a in args if a != "--puente"]
    return (args[0] if args else None), (args[1] if len(args) > 1 else None), puente, solo


def carpetas(solo=None):
    """(salida de PyInstaller, carpeta del zip, carpeta del zip puente). Con --solo-construir, todo dentro de solo."""
    base = solo or EMP
    return base, base, base / "puente"


def python_de_herramientas(entornos=ENTORNOS_DEV):
    """El python con ruff, mypy y coverage: el del primer entorno de desarrollo que exista; si no, este mismo."""
    for entorno in entornos:
        exe = Path(entorno) / "Scripts" / "python.exe"
        if exe.is_file():
            return str(exe)
    return sys.executable


def comprobaciones(python):
    """Lo que pasa la CI (.github/workflows/ci.yml), en su orden: [(nombre, orden)]."""
    pruebas = ["-m", "coverage", "run", "-m", "unittest", "discover", "-s", "tests", "-t", "."]
    return [
        ("Formato (ruff format)", [python, "-m", "ruff", "format", "--check", "--diff", "."]),
        ("Lint (ruff check)", [python, "-m", "ruff", "check", "."]),
        ("Tipos (mypy)", [python, "-m", "mypy"]),
        ("Pruebas con cobertura", [python, "-X", "utf8", *pruebas]),
        ("Cobertura mínima (fail_under de pyproject.toml)", [python, "-m", "coverage", "report"]),
    ]


def pasar_comprobaciones(lista, ejecutar=subprocess.run):
    """Las pasa todas aunque falle alguna (como la CI, para ver todos los problemas de una vez). Devuelve las que fallan."""
    fallan = []
    for nombre, orden in lista:
        paso(nombre)
        try:
            bien = ejecutar(orden, cwd=RAIZ).returncode == 0
        except OSError as e:  # no está la herramienta
            print(f"No se puede ejecutar {orden[0]}: {e}")
            bien = False
        if not bien:
            fallan.append(nombre)
    return fallan


def poner_version(v):
    p = RAIZ / "deepprep" / "__init__.py"
    t = p.read_text(encoding="utf-8")
    # Con LF, como el resto del código: con el CRLF que pone Windows, ruff format --check fallaría la próxima vez.
    p.write_text(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{v}"', t), encoding="utf-8", newline="\n")


def git(*args):
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


def si_esta(url, tok):
    """Lo que hay en esa dirección de GitHub, o None si no existe (422: un commit que no está)."""
    try:
        return github("GET", url, tok=tok)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in (404, 422):
            return None
        raise


def claves_de(tag, tok, repo=REPO):
    """Las claves de firma que acepta esa versión publicada, o None si es anterior a las firmas (no las mira)."""
    archivo = si_esta(f"https://api.github.com/repos/{repo}/contents/deepprep/firma.py?ref={tag}", tok)
    if archivo is None:
        return None
    for nodo in ast.parse(base64.b64decode(archivo["content"])).body:
        destinos = nodo.targets if isinstance(nodo, ast.Assign) else [getattr(nodo, "target", None)]
        if any(isinstance(d, ast.Name) and d.id == "CLAVES" for d in destinos):
            return ast.literal_eval(nodo.value)
    sys.exit(f"No encuentro CLAVES en el firma.py de la {tag}: no se sabe si aceptaría esta versión")


def sin_cambios():
    """El commit en el que está el código, si no hay nada sin guardar; si lo hay, se para: no se sabría qué se publica."""
    if git("status", "--porcelain"):
        sys.exit("Hay cambios sin guardar en git: lo que se publica tiene que ser justo lo que está en un commit")
    return git("rev-parse", "HEAD")


def comprobar_que_se_puede(v, tok, repo=REPO):
    """Todo lo que tiene que cumplirse para publicar la v, antes de tardar en construirla. Devuelve su commit."""
    if not re.fullmatch(r"(0|[1-9]\d*)(\.(0|[1-9]\d*)){2}", v):
        sys.exit(f"La versión tiene que ser X.Y.Z, no {v!r}")
    api = f"https://api.github.com/repos/{repo}"
    ultima = si_esta(f"{api}/releases/latest", tok)
    if ultima and actualizador.version(v) <= actualizador.version(ultima["tag_name"]):
        sys.exit(f"La última publicada es la {ultima['tag_name']}: nadie se actualizaría a la {v}")
    firmar.comprobar_clave(instaladas=claves_de(ultima["tag_name"], tok, repo) if ultima else None)
    commit = sin_cambios()
    if leer_version() != v:
        poner_version(v)
        sys.exit(f"He puesto la {v} en deepprep/__init__.py. Haz commit y push, y vuelve a lanzarlo")
    if not si_esta(f"{api}/commits/{commit}", tok):
        sys.exit(f"El commit {commit[:7]} no está en GitHub: haz push antes")
    etiqueta = si_esta(f"{api}/commits/v{v}", tok)  # si ya existe, GitHub no la mueve al commit que se le diga
    if etiqueta and etiqueta["sha"] != commit:
        sys.exit(f"Ya hay una etiqueta v{v} en otro commit ({etiqueta['sha'][:7]})")
    return commit


def leer_version():
    return re.search(r'__version__ = "([^"]+)"', (RAIZ / "deepprep" / "__init__.py").read_text(encoding="utf-8")).group(1)


# Lo que la interfaz nativa (Qt Quick) no usa de PySide6: fuera del paquete, para que la descarga no crezca de más.
# Se queda lo que carga al arrancar (Qt6Core, Gui, Qml, Quick, Shapes, Network, OpenGL, Svg) y, de los complementos,
# la plataforma de Windows y los formatos ico, jpeg y svg (los emblemas de rango).
QT_FUERA = [
    "opengl32sw.dll",  # OpenGL por software: Qt Quick dibuja con Direct3D 11
    "Qt6Labs*.dll",
    "Qt6QuickControls2*.dll",  # la interfaz está hecha con QML a mano, sin Qt Quick Controls
    "Qt6QuickDialogs2*.dll",
    "Qt6QuickTemplates2.dll",
    "Qt6QuickNativeStyle.dll",
    "Qt6QuickParticles.dll",
    "Qt6QuickTest.dll",
    "Qt6Test.dll",
    "Qt6QuickTimeline*.dll",
    "Qt6QuickVectorImage*.dll",
    "Qt6QuickEffects.dll",
    "Qt6QuickLayouts.dll",
    "Qt6QuickShapesDesignHelpers.dll",
    "Qt6QmlDesignSupport.dll",
    "Qt6QmlLocalStorage.dll",
    "Qt6QmlXmlListModel.dll",
    "Qt6Sql.dll",
    "Qt6Widgets.dll",
    "translations",
    "qml/QtQuick/Controls",
    "qml/QtQuick/VirtualKeyboard",
    "qml/QtQuick/Dialogs",
    "qml/QtQuick/Templates",
    "qml/QtQuick/NativeStyle",
    "qml/QtQuick/Particles",
    "qml/QtQuick/tooling",
    "qml/QtQuick/Timeline",
    "qml/QtQuick/VectorImage",
    "qml/QtQuick/Layouts",
    "qml/QtQuick/Effects",
    "qml/QtQuick/LocalStorage",
    "qml/QtTest",
    "qml/Qt/labs",
    "plugins/qmltooling",
    "plugins/tls",  # las imágenes y la API de Riot van por Python, con su OpenSSL
    "plugins/networkinformation",
    "plugins/generic",
    "plugins/iconengines",
    "plugins/platforms/qdirect2d.dll",
    "plugins/platforms/qoffscreen.dll",
    "plugins/platforms/qminimal.dll",
    "plugins/imageformats/qtiff.dll",
    "plugins/imageformats/qwebp.dll",
    "plugins/imageformats/qicns.dll",
    "plugins/imageformats/qgif.dll",
    "plugins/imageformats/qtga.dll",
    "plugins/imageformats/qwbmp.dll",
    "plugins/imageformats/qpdf.dll",
]
# El OpenSSL de PySide (para el TLS de Qt, que no se usa): Python trae el suyo.
QT_FUERA_RAIZ = ["libcrypto-3-x64.dll", "libssl-3-x64.dll"]
# De los complementos de Qt (PySide6-Addons) solo se usa Qt Multimedia, para el reproductor de las partidas grabadas, y
# con el plugin de Windows (Media Foundation). Lo demás (Qt Quick 3D, gráficas, mapas, web..., y el FFmpeg de Qt, unos
# 20 MB) lo arrastra PyInstaller con la carpeta qml y no se usa. Rutas dentro de PySide6; las que acaban en / son carpetas.
COMPLEMENTOS_DENTRO = (
    "Qt6Multimedia.dll",
    "Qt6MultimediaQuick.dll",
    "QtMultimedia.pyd",
    "qml/QtMultimedia/",
    "plugins/multimedia/windowsmediaplugin.dll",
)


def recortar_qt(dist):
    """Quita de dist lo de QT_FUERA y QT_FUERA_RAIZ. Devuelve cuántos MB ha quitado."""
    interno = dist / "_internal"
    pyside = interno / "PySide6"
    quitado = 0
    for patron in QT_FUERA:
        for ruta in pyside.glob(patron):
            if ruta.is_dir():
                quitado += sum(f.stat().st_size for f in ruta.rglob("*") if f.is_file())
                shutil.rmtree(ruta)
            elif ruta.is_file():
                quitado += ruta.stat().st_size
                ruta.unlink()
    for nombre in QT_FUERA_RAIZ:
        ruta = interno / nombre
        if ruta.is_file():
            quitado += ruta.stat().st_size
            ruta.unlink()
    return quitado / 2**20


def archivos_complementos(python):
    """Lo que instala PySide6-Addons en el entorno de ese python: rutas dentro de PySide6, con /."""
    leer = "import importlib.metadata as m\nfor f in m.files('PySide6-Addons') or []: print(f.as_posix())"
    r = subprocess.run([python, "-c", leer], capture_output=True, text=True, check=True)
    return {l.removeprefix("PySide6/") for l in r.stdout.splitlines() if l.startswith("PySide6/")}


def quitar_complementos(dist, complementos):
    """Quita de dist lo de los complementos de Qt que no está en COMPLEMENTOS_DENTRO. Devuelve cuántos MB ha quitado."""
    pyside = dist / "_internal" / "PySide6"
    quitado = 0
    for rel in complementos:
        if any(rel == d or (d.endswith("/") and rel.startswith(d)) for d in COMPLEMENTOS_DENTRO):
            continue
        ruta = pyside / rel
        if ruta.is_file():
            quitado += ruta.stat().st_size
            ruta.unlink()
    for carpeta in sorted((c for c in pyside.rglob("*") if c.is_dir()), key=lambda c: len(c.parts), reverse=True):
        if not any(carpeta.iterdir()):
            carpeta.rmdir()  # las que se han quedado vacías (qml/QtQuick3D...)
    return quitado / 2**20


def empaquetar(salida=EMP):
    """PyInstaller + ffmpeg en salida/dist/DeepPrep (lo de PyInstaller, en salida). Devuelve esa carpeta.

    Con el python del entorno de desarrollo (tiene PySide6 y PyInstaller): el del PC no necesita nada instalado.
    """
    dist = salida / "dist" / "DeepPrep"
    paso("PyInstaller")
    subprocess.run(
        [
            python_de_herramientas(),
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--name",
            "DeepPrep",
            "--icon",
            str(RAIZ / "deepprep" / "recursos" / "icono.ico"),
            # El icono y las imágenes propias (emblemas de rango), junto a deepprep/recursos como en el código.
            "--add-data",
            f"{RAIZ / 'deepprep' / 'recursos'};deepprep/recursos",
            # La interfaz nativa: su QML y sus fuentes, junto a deepprep/nativa como en el código.
            "--add-data",
            f"{RAIZ / 'deepprep' / 'nativa' / 'qml'};deepprep/nativa/qml",
            "--add-data",
            f"{RAIZ / 'deepprep' / 'nativa' / 'fuentes'};deepprep/nativa/fuentes",
            # Los datos de ejemplo de la demo (DeepPrep.exe --demo), junto a deepprep/demo como en el código.
            "--add-data",
            f"{RAIZ / 'deepprep' / 'demo' / '*.json'};deepprep/demo",
            # El reproductor de las partidas grabadas solo se usa desde QML (import QtMultimedia): sin esto, PyInstaller
            # no se lleva el plugin de Windows que lee los vídeos (plugins/multimedia).
            "--hidden-import",
            "PySide6.QtMultimedia",
            "--exclude-module",
            "PySide6.QtMultimediaWidgets",
            "--exclude-module",
            "tkinter",
            "--distpath",
            str(salida / "dist"),
            "--workpath",
            str(salida / "build"),
            "--specpath",
            str(salida),
            str(EMP / "entrada.py"),
        ],
        check=True,
        cwd=RAIZ,
    )
    paso("Qt: fuera lo que no se usa")
    print(f"{recortar_qt(dist):.0f} MB menos")
    print(f"{quitar_complementos(dist, archivos_complementos(python_de_herramientas())):.0f} MB menos de los complementos")
    paso("ffmpeg")
    destino = dist / "ffmpeg"
    destino.mkdir(exist_ok=True)
    with zipfile.ZipFile(FFMPEG_ZIP) as z:
        for nombre in z.namelist():
            if nombre.endswith(("bin/ffmpeg.exe", "/LICENSE")):
                (destino / Path(nombre).name).write_bytes(z.read(nombre))
    shutil.copy(EMP / "LEEME.md", dist / "LEEME.txt")
    shutil.copy(RAIZ / "LICENSE", dist / "LICENSE.txt")
    escribir_manifiesto(dist)
    return dist


def escribir_manifiesto(dist):
    """La lista de los archivos del paquete, con su tamaño y su huella: con ella el actualizador sabe si está entero."""
    ruta = dist / actualizador.MANIFIESTO
    ruta.unlink(missing_ok=True)
    lista = {
        f.relative_to(dist).as_posix(): [f.stat().st_size, hashlib.sha256(f.read_bytes()).hexdigest()]
        for f in sorted(dist.rglob("*"))
        if f.is_file()
    }
    ruta.write_text(json.dumps(lista, ensure_ascii=False, indent=0), encoding="utf-8")


def probar_arranque(zip_ruta, espera=180):
    """Abre la app de ese zip, escondida y con todo en carpetas y puerto aparte, y se para si no llega a cargar: lo que
    falte en el paquete no lo ven las pruebas, que corren desde el código."""
    paso("Arranque de la app empaquetada")
    with tempfile.TemporaryDirectory(prefix="deepprep-arranque-", ignore_cleanup_errors=True) as d:
        base = Path(d).resolve()
        with zipfile.ZipFile(zip_ruta) as z:
            z.extractall(base)
        programa, datos = base / "DeepPrep", base / "datos"
        actualizador.comprobar_archivos(programa, actualizador.leer_manifiesto(programa))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            puerto = s.getsockname()[1]
        # Que no grabe, ni recoja partidas, ni salga encima del juego si justo hay una partida en marcha.
        apagado = dict.fromkeys(("grabar", "overlay", "recolectar", "revisar", "siempre_en_marcha"), False)
        datos.mkdir()
        (datos / "config.json").write_text(json.dumps({"puerto": puerto, **apagado}), encoding="utf-8")
        aparte = {
            "DEEPPREP_PROGRAMA": programa,
            "DEEPPREP_DATOS": datos,
            "DEEPPREP_ESCRITORIO": base / "escritorio" / "Deep Prep.lnk",
            "DEEPPREP_INICIO": base / "inicio" / "Deep Prep.lnk",
        }
        p = subprocess.Popen(
            [str(programa / actualizador.EXE), "--oculta", actualizador.ESTRENO],
            cwd=base,
            env={**os.environ, **{k: str(r) for k, r in aparte.items()}},
        )
        marca, fin = programa / actualizador.ARRANCADA, time.monotonic() + espera
        try:
            while not marca.exists() and p.poll() is None and time.monotonic() < fin:
                time.sleep(0.5)
            # Sin una versión de antes que tuviera ventana, la app sigue aunque no se la cargue: aquí no vale.
            if not (marca.exists() and marca.read_text(encoding="utf-8").endswith(actualizador.CON_VENTANA)):
                registro = datos / "deepprep.log"
                if registro.is_file():
                    print(registro.read_text(encoding="utf-8", errors="replace")[-4000:])
                sys.exit(f"La app empaquetada no arranca (código {p.poll()}); no se firma ni se publica")
            with contextlib.suppress(OSError):
                sistema.pedir_a_la_copia_en_marcha(f"http://127.0.0.1:{puerto}/", "api/salir")
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(30)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    print("Arranca")


def comprimir(v, puente=False, dist=DIST, carpeta=None):
    """El zip de la versión y su huella. Con puente=True, el de porofesor-descargas (en empaquetado/puente/).

    El zip puente lleva además una copia byte a byte de DeepPrep.exe llamada Porofesor.exe. El actualizador de
    las 1.0.x busca en el zip un archivo que se llame exactamente así y lo lanza con --actualizar; sin él, la
    descarga falla («no trae Porofesor.exe») y se quedan para siempre en la 1.0.x. La copia arranca igual que el
    original porque el empaquetado es de una carpeta (onedir): el .exe busca _internal al lado de donde está, no
    por su nombre. La 2.0.0 no instala esa copia (actualizador.EXE_VIEJO).
    """
    paso("zip puente" if puente else "zip")
    carpeta = carpeta or (EMP / "puente" if puente else EMP)
    carpeta.mkdir(parents=True, exist_ok=True)
    zip_ruta = carpeta / f"DeepPrep-{v}.zip"
    with zipfile.ZipFile(zip_ruta, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in dist.rglob("*"):
            if f.is_file():
                z.write(f, Path("DeepPrep") / f.relative_to(dist))
        if puente:
            z.write(dist / "DeepPrep.exe", Path("DeepPrep") / "Porofesor.exe")
    huella = hashlib.sha256(zip_ruta.read_bytes()).hexdigest()
    (carpeta / f"{zip_ruta.name}.sha256").write_text(f"{huella}  {zip_ruta.name}\n", encoding="utf-8")
    print(f"{zip_ruta.name}: {zip_ruta.stat().st_size / 1e6:.0f} MB, sha256 {huella}")
    return zip_ruta


def token():
    r = subprocess.run(
        ["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n", capture_output=True, text=True, check=True
    )
    return next(l.split("=", 1)[1] for l in r.stdout.splitlines() if l.startswith("password="))


def github(metodo, url, datos=None, tipo="application/json", tok=None):
    cuerpo = datos if isinstance(datos, bytes) else (json.dumps(datos).encode() if datos is not None else None)
    pet = urllib.request.Request(
        url,
        data=cuerpo,
        method=metodo,
        headers={
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
            "Content-Type": tipo,
            "User-Agent": "deep-prep",
        },
    )
    with urllib.request.urlopen(pet, timeout=600) as r:
        return json.loads(r.read() or b"null")


def publicar(v, notas, zip_ruta, repo=REPO, commit=None):
    """commit: dónde poner la etiqueta. Sin él (el repositorio puente no tiene el código), donde diga GitHub."""
    paso(f"GitHub ({repo})")
    tok = token()
    rel = github(
        "POST",
        f"https://api.github.com/repos/{repo}/releases",
        {"tag_name": f"v{v}", "name": f"Deep Prep {v}", "body": notas, "draft": True}
        | ({"target_commitish": commit} if commit else {}),
        tok=tok,
    )
    subida = rel["upload_url"].split("{")[0]
    for f, tipo in (
        (zip_ruta, "application/zip"),
        (Path(f"{zip_ruta}.sha256"), "text/plain"),
        (Path(f"{zip_ruta}.firma"), "text/plain"),
    ):
        github("POST", f"{subida}?name={f.name}", f.read_bytes(), tipo, tok=tok)
        print("subido", f.name)
    rel = github("PATCH", rel["url"], {"draft": False, "make_latest": "true"}, tok=tok)
    print(rel["html_url"])


def main(argv=None):
    v, notas, puente, solo = leer_argumentos(sys.argv[1:] if argv is None else argv)
    if solo and v and v != leer_version():
        sys.exit(f"Con --solo-construir no se cambia la versión: deepprep/__init__.py tiene la {leer_version()}, no la {v}")
    commit = comprobar_que_se_puede(v, token()) if v and not solo else None
    fallan = pasar_comprobaciones(comprobaciones(python_de_herramientas()))
    if fallan:
        sys.exit(f"Falla: {', '.join(fallan)}. No se {'construye' if solo else 'publica'}")
    salida, carpeta_zip, carpeta_puente = carpetas(solo)
    dist = empaquetar(salida)
    zip_ruta = comprimir(v or leer_version(), dist=dist, carpeta=carpeta_zip)
    zip_puente = comprimir(v or leer_version(), puente=True, dist=dist, carpeta=carpeta_puente) if puente else None
    probar_arranque(zip_ruta)
    if solo:
        paso(f"Construido en {solo}; no se ha subido nada")
        return
    if v:
        if sin_cambios() != commit:
            sys.exit("El código ha cambiado mientras se construía; vuelve a lanzarlo")
        notas = f"Deep Prep {v}" if notas is None else notas
        for z in (zip_ruta, zip_puente):
            if z:
                firmar.firmar_zip(v, z)
        publicar(v, notas, zip_ruta, commit=commit)
        if zip_puente:
            # Las 1.0.x leen releases/latest de su repositorio: esta tiene que quedar como la última de ahí.
            publicar(v, notas, zip_puente, REPO_PUENTE)


if __name__ == "__main__":
    main()
