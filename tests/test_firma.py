"""La firma de las versiones: vectores del RFC 8032 y la clave guardada, siempre con claves de mentira."""

import base64
import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deepprep import firma
from herramientas import firmar

# RFC 8032, 7.1: (privada, pública, mensaje, firma).
VECTORES = [
    (
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
        "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
]
SEMILLA = bytes(range(32))


class Ed25519(unittest.TestCase):
    def test_vectores_del_rfc(self):
        for vector in VECTORES:
            privada, publica, mensaje, buena = (bytes.fromhex(x) for x in vector)
            with self.subTest(vector[2]):
                self.assertEqual(firmar.publica(privada), publica)
                self.assertEqual(firmar.firmar(privada, mensaje), buena)
                self.assertTrue(firma.comprobar(publica, mensaje, buena))

    def test_cualquier_cambio_la_estropea(self):
        _, publica, mensaje, buena = (bytes.fromhex(x) for x in VECTORES[2])
        self.assertFalse(firma.comprobar(publica, mensaje + b"x", buena))
        for i in range(0, 64, 7):
            otra = bytearray(buena)
            otra[i] ^= 1
            self.assertFalse(firma.comprobar(publica, mensaje, bytes(otra)), i)

    def test_lo_que_no_es_una_firma(self):
        _, publica, mensaje, buena = (bytes.fromhex(x) for x in VECTORES[2])
        s = int.from_bytes(buena[32:], "little")
        malas = {
            "vacía": b"",
            "corta": buena[:-1],
            "s sin reducir (RFC 8032, 5.1.7)": buena[:32] + (s + firma.L).to_bytes(32, "little"),
            "punto fuera del campo": b"\xff" * 32 + buena[32:],
        }
        for caso, mala in malas.items():
            with self.subTest(caso):
                self.assertFalse(firma.comprobar(publica, mensaje, mala))
        self.assertFalse(firma.comprobar(b"", mensaje, buena))


class Versiones(unittest.TestCase):
    def test_la_firma_es_de_una_version_y_de_un_zip(self):
        huella = "ab" * 32
        texto = base64.b64encode(firmar.firmar(SEMILLA, firma.mensaje_de("3.0.0", huella))).decode()
        with mock.patch.object(firma, "CLAVES", ("00" * 32, firmar.publica(SEMILLA).hex())):  # vale cualquiera de ellas
            self.assertTrue(firma.firma_valida("v3.0.0", huella.upper(), texto + "\n"))
            self.assertFalse(firma.firma_valida("3.0.1", huella, texto))
            self.assertFalse(firma.firma_valida("3.0.0", "cd" * 32, texto))
            for raro in ("", "no es base64", "ñ", "AAAA"):
                self.assertFalse(firma.firma_valida("3.0.0", huella, raro), raro)
        self.assertFalse(firma.firma_valida("3.0.0", huella, texto))  # con las claves de verdad, no

    def test_las_claves_de_la_app_son_puntos_de_la_curva(self):
        self.assertTrue(firma.CLAVES)
        for clave in firma.CLAVES:
            self.assertIsNotNone(firma._descomprimir(bytes.fromhex(clave)))


class ClaveGuardada(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.tmp = Path(carpeta.name)
        for objeto, nombre, valor in (
            (firmar, "CLAVE", self.tmp / "firma" / "clave.dpapi"),
            (firma, "CLAVES", (firmar.publica(SEMILLA).hex(),)),
        ):
            parche = mock.patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)

    def orden(self, *args):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            firmar.main(list(args))
        return salida.getvalue()

    def test_se_guarda_cifrada_y_no_se_pisa(self):
        firmar.guardar(SEMILLA)
        self.assertNotIn(SEMILLA, firmar.CLAVE.read_bytes())
        self.assertEqual(firmar.leer(), SEMILLA)
        with self.assertRaises(FileExistsError):
            firmar.guardar(b"x" * 32)
        self.assertEqual(firmar.leer(), SEMILLA)

    def test_firma_un_zip(self):
        firmar.guardar(SEMILLA)
        zip_ruta = self.tmp / "DeepPrep-3.0.0.zip"
        zip_ruta.write_bytes(b"zip")
        texto = firmar.firmar_zip("3.0.0", zip_ruta).read_text(encoding="utf-8")
        self.assertTrue(firma.firma_valida("3.0.0", hashlib.sha256(b"zip").hexdigest(), texto))

    def test_sin_clave_o_con_otra_no_se_firma(self):
        with self.assertRaisesRegex(SystemExit, "No está la clave"):
            firmar.comprobar_clave()
        firmar.guardar(b"x" * 32)
        with self.assertRaisesRegex(SystemExit, "nadie aceptaría"):
            firmar.comprobar_clave()

    def test_copia_y_recuperar_sin_ensenarla(self):
        dicho = self.orden("crear")
        semilla = firmar.leer()
        copia = self.tmp / "copia.txt"
        dicho += self.orden("copia", str(copia))
        firmar.CLAVE.unlink()
        dicho += self.orden("recuperar", str(copia))
        self.assertEqual(firmar.leer(), semilla)
        self.assertNotIn(semilla.hex(), dicho)
        with self.assertRaisesRegex(SystemExit, "repositorio"):
            self.orden("copia", str(firmar.RAIZ / "clave.txt"))


if __name__ == "__main__":
    unittest.main()
