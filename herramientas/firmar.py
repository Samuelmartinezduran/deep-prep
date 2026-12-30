"""La clave con la que se firman las versiones de Deep Prep. La usa herramientas/publicar.py.

Uso: py herramientas/firmar.py crear             crea la clave (si no la hay) y dice la pública, que va en deepprep/firma.py
     py herramientas/firmar.py copia ARCHIVO     guarda la clave en ARCHIVO sin cifrar, para llevarla a un sitio seguro
     py herramientas/firmar.py recuperar ARCHIVO vuelve a poner la clave desde esa copia (PC nuevo, Windows reinstalado)

La clave privada está en ~/.deep-prep-firma/clave.dpapi, fuera del repositorio y cifrada por Windows (DPAPI): solo la
abre este usuario en este PC. Por eso hace falta la copia: si se pierde, las apps instaladas no aceptarían ninguna
versión más y habría que pedir a todos que la descargaran a mano. Ninguna orden enseña la clave en pantalla.
"""

import base64
import ctypes
import hashlib
import os
import re
import secrets
import sys
from ctypes import wintypes
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from deepprep import firma  # noqa: E402  hace falta la ruta de arriba

CLAVE = Path.home() / ".deep-prep-firma" / "clave.dpapi"


# --- Ed25519: la parte que firma (RFC 8032, 5.1.5 y 5.1.6) ---------------------------------------------------
def _secreto(semilla):
    h = hashlib.sha512(semilla).digest()
    a = int.from_bytes(h[:32], "little") & ((1 << 254) - 8) | (1 << 254)
    return a, h[32:]


def publica(semilla):
    return firma.comprimir(firma.multiplicar(_secreto(semilla)[0], firma.BASE))


def firmar(semilla, mensaje):
    a, prefijo = _secreto(semilla)
    pub = publica(semilla)
    n = int.from_bytes(hashlib.sha512(prefijo + mensaje).digest(), "little") % firma.L
    r = firma.comprimir(firma.multiplicar(n, firma.BASE))
    s = (n + firma.reto(r, pub, mensaje) * a) % firma.L
    return r + s.to_bytes(32, "little")


# --- la clave, cifrada por Windows ----------------------------------------------------------------------------
class _Datos(ctypes.Structure):
    _fields_ = (("tam", wintypes.DWORD), ("datos", ctypes.c_void_p))


def _dpapi(funcion, datos):
    memoria = ctypes.create_string_buffer(datos, len(datos))
    entra, sale = _Datos(len(datos), ctypes.addressof(memoria)), _Datos()
    # 1: CRYPTPROTECT_UI_FORBIDDEN, que nunca saque una ventana.
    if not getattr(ctypes.windll.crypt32, funcion)(ctypes.byref(entra), None, None, None, None, 1, ctypes.byref(sale)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(sale.datos, sale.tam)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(sale.datos))


def guardar(semilla, ruta=None):
    """Nunca pisa una clave que ya esté: perderla deja a todos sin actualizaciones."""
    ruta = ruta or CLAVE
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "xb") as f:
        f.write(_dpapi("CryptProtectData", semilla))
        f.flush()
        os.fsync(f.fileno())


def leer(ruta=None):
    ruta = ruta or CLAVE
    try:
        return _dpapi("CryptUnprotectData", ruta.read_bytes())
    except FileNotFoundError:
        sys.exit(f"No está la clave de firma ({ruta}). Si hay copia: py herramientas/firmar.py recuperar ARCHIVO")
    except OSError as e:
        sys.exit(f"Windows no deja abrir la clave de firma ({ruta}): {e}. Recupérala de la copia")


def comprobar_clave(ruta=None, instaladas=None):
    """La clave de este PC, si es de las que acepta la app; si no, se para aquí, antes de construir nada.
    instaladas: las claves que acepta la última versión publicada, que es quien va a comprobar la firma (None: ninguna)."""
    semilla = leer(ruta)
    if publica(semilla).hex() not in firma.CLAVES:
        sys.exit("La clave de firma de este PC no es ninguna de las de deepprep/firma.py: nadie aceptaría la versión")
    if instaladas is not None and publica(semilla).hex() not in instaladas:
        sys.exit(
            "La última versión publicada no acepta la clave de firma de este PC: quien la tenga no podría actualizarse. "
            "Publica antes una versión firmada con la clave de siempre que traiga las dos"
        )
    return semilla


def firmar_zip(version, zip_ruta, ruta=None):
    """Deja {zip}.firma al lado y la comprueba igual que lo hará la app. Devuelve su ruta."""
    semilla = comprobar_clave(ruta)
    huella = hashlib.sha256(zip_ruta.read_bytes()).hexdigest()
    texto = base64.b64encode(firmar(semilla, firma.mensaje_de(version, huella))).decode()
    if not firma.firma_valida(version, huella, texto):
        sys.exit("La firma recién hecha no pasa la comprobación de la app; no se publica")
    salida = Path(f"{zip_ruta}.firma")
    salida.write_text(texto + "\n", encoding="utf-8")
    return salida


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args == ["crear"]:
        if not CLAVE.exists():
            guardar(secrets.token_bytes(32))
            print(f"Clave creada en {CLAVE}")
        print(f"Clave pública, para CLAVES en deepprep/firma.py: {publica(leer()).hex()}")
    elif len(args) == 2 and args[0] == "copia":
        destino = Path(args[1]).resolve()
        if destino.is_relative_to(RAIZ):
            sys.exit("Dentro del repositorio no: es público")
        with open(destino, "x", encoding="utf-8") as f:
            f.write(f"Clave privada de firma de Deep Prep (no compartir):\n{leer().hex()}\n")
        print(f"Copia en {destino}. No va cifrada: guárdala en tu gestor de contraseñas y borra el archivo")
    elif len(args) == 2 and args[0] == "recuperar":
        encontrada = re.search(r"\b[0-9a-f]{64}\b", Path(args[1]).read_text(encoding="utf-8"))
        if not encontrada:
            sys.exit("Ese archivo no tiene ninguna clave")
        guardar(bytes.fromhex(encontrada[0]))
        print(f"Clave recuperada en {CLAVE}. Pública: {publica(leer()).hex()}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
