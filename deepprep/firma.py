"""La firma de las actualizaciones: comprueba que una versión la ha publicado el autor y no solo que llega entera.

Es Ed25519 (RFC 8032), escrita aquí porque la biblioteca estándar no la trae y la app no depende de nada más que Qt.
Solo comprueba: la clave privada está fuera del repositorio y la usa herramientas/firmar.py al publicar. Como aquí no
hay ningún secreto, da igual que las cuentas no tarden siempre lo mismo; no hay que usar esto para otra cosa.
"""

import base64
import binascii
import hashlib

# Las claves públicas que se aceptan. Son varias para poder cambiar de clave: se publica una versión firmada con la de
# siempre que traiga las dos y, cuando todos la tengan, se firma con la nueva.
CLAVES: tuple[str, ...] = ("421eae0ce3a179e1488a73332e9ee4873a04d561cabfd14994e95000277a491f",)

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493  # orden del grupo
D = -121665 * pow(121666, -1, P) % P
RAIZ_DE_MENOS_1 = pow(2, (P - 1) // 4, P)

Punto = tuple[int, int, int, int]  # (X, Y, Z, T): x = X/Z, y = Y/Z, xy = T/Z


def _x_de(y: int, signo: int) -> int | None:
    """La x del punto de la curva con esa y; None si no hay ninguno."""
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    if x2 == 0:
        return None if signo else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P:
        x = x * RAIZ_DE_MENOS_1 % P
    if (x * x - x2) % P:
        return None
    return P - x if x & 1 != signo else x


def _punto(x: int, y: int) -> Punto:
    return x, y, 1, x * y % P


_Y_BASE = 4 * pow(5, -1, P) % P
_X_BASE = _x_de(_Y_BASE, 0)
assert _X_BASE is not None
BASE = _punto(_X_BASE, _Y_BASE)


def sumar(a: Punto, b: Punto) -> Punto:
    e, f = (a[1] - a[0]) * (b[1] - b[0]) % P, (a[1] + a[0]) * (b[1] + b[0]) % P
    g, h = 2 * a[3] * b[3] * D % P, 2 * a[2] * b[2] % P
    i, j, k, l = f - e, h - g, h + g, f + e
    return i * j % P, k * l % P, j * k % P, i * l % P


def multiplicar(n: int, a: Punto) -> Punto:
    r: Punto = (0, 1, 1, 0)
    while n:
        if n & 1:
            r = sumar(r, a)
        a = sumar(a, a)
        n >>= 1
    return r


def comprimir(a: Punto) -> bytes:
    """El punto en 32 bytes: la y, y en el último bit si la x es impar."""
    z = pow(a[2], -1, P)
    x, y = a[0] * z % P, a[1] * z % P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def _descomprimir(datos: bytes) -> Punto | None:
    n = int.from_bytes(datos, "little")
    y = n & ((1 << 255) - 1)
    x = _x_de(y, n >> 255)
    return None if x is None else _punto(x, y)


def reto(r: bytes, publica: bytes, mensaje: bytes) -> int:
    return int.from_bytes(hashlib.sha512(r + publica + mensaje).digest(), "little") % L


def comprobar(publica: bytes, mensaje: bytes, firma: bytes) -> bool:
    """¿Es una firma Ed25519 de ese mensaje hecha con la clave privada de esa pública?"""
    if len(publica) != 32 or len(firma) != 64:
        return False
    a, r, s = _descomprimir(publica), _descomprimir(firma[:32]), int.from_bytes(firma[32:], "little")
    if a is None or r is None or s >= L:
        return False
    izquierda, derecha = multiplicar(s, BASE), sumar(r, multiplicar(reto(firma[:32], publica, mensaje), a))
    return comprimir(izquierda) == comprimir(derecha)


def mensaje_de(version: str, huella: str) -> bytes:
    """Lo que se firma: el número de versión y la huella del zip. Con el número dentro, un zip viejo bien firmado no se
    puede volver a publicar como si fuera una versión más nueva."""
    return f"Deep Prep\n{version.lstrip('vV')}\n{huella.lower()}\n".encode()


def firma_valida(version: str, huella: str, texto: str) -> bool:
    """¿Está bien firmada esa versión? texto: lo que hay en el archivo .firma (la firma en base64)."""
    try:
        firma = base64.b64decode(texto.strip(), validate=True)
    except (binascii.Error, ValueError):
        return False
    mensaje = mensaje_de(version, huella)
    return any(comprobar(bytes.fromhex(clave), mensaje, firma) for clave in CLAVES)
