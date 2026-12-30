"""Rehace las imágenes de docs/img con la interfaz de ahora: las capturas del README, demo.gif y social-preview.png.

Sale todo del modo demo (jugadores inventados), sin enseñar ninguna ventana ni tocar tus datos. Hace falta ffmpeg y red la
primera vez (los retratos son de Data Dragon). Tarda un minuto. social-preview.png hay que subirla a mano en GitHub
(Settings > General > Social preview): no hay API para eso.
Uso, con el python del entorno de desarrollo: python -X utf8 herramientas/presentacion.py [carpeta de salida]
"""

import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
SALIDA = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else RAIZ / "docs" / "img"
if "--demo" not in sys.argv:  # antes de que config elija la carpeta de los datos
    sys.argv.append("--demo")

from PySide6.QtCore import QEasingCurve, QEventLoop, QObject, QRectF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

from deepprep import config  # noqa: E402
from deepprep.demo import AppDemo, borrar_carpeta  # noqa: E402
from deepprep.grabacion import buscar_ffmpeg  # noqa: E402
from deepprep.nativa.ventanas import ALTO_OVERLAY, ANCHO_OVERLAY, VentanasQt  # noqa: E402

VENTANA = (1500, 950)
GIF = (1200, 760)
PASO = 0.08  # segundos por fotograma al desplazar y al fundir
FONDO, TEXTO, SUAVE, TENUE, ACENTO = "#13121c", "#f4f5f6", "#a3aab4", "#8b929e", "#8b7cf6"


def esperar(ms):
    bucle = QEventLoop()
    QTimer.singleShot(ms, bucle.quit)
    bucle.exec()


def buscar(item, pieza):
    """La primera pieza de QML visible de ese tipo (Revisiones, Recorrido...) dentro de item."""
    if item.metaObject().className().startswith(pieza + "_QMLTYPE") and item.isVisible():
        return item
    return next((r for h in item.childItems() if (r := buscar(h, pieza))), None)


class Rodaje:
    def __init__(self, app, ventanas):
        self.app = app
        self.principal = ventanas.preparar()
        self.flotante = ventanas.flotante
        self.principal.resize(*VENTANA)
        self.flotante.resize(ANCHO_OVERLAY, ALTO_OVERLAY)
        # Fuera de la pantalla, transparente y sin coger el foco. No vale dejarla oculta: al capturar varias veces una
        # ventana que nunca se ha enseñado, Qt pierde los trazos (iconos, el gráfico de oro).
        for v in (self.principal, self.flotante):
            v.setFlags(v.flags() | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
            v.setOpacity(0)
            v.setPosition(-9000, -9000)
            v.setVisible(True)
        self.tomas = []  # [(imagen, segundos)]

    def ir(self, vista, escena=None):
        if escena:
            self.app.elegir_escena(escena)
        self.principal.setProperty("vista", vista)
        esperar(2500)  # el estado se lee cada segundo, y las imágenes llegan después

    def pieza(self, nombre) -> QObject:
        p = buscar(self.principal.contentItem(), nombre)
        if p is None:
            raise SystemExit(f"No encuentro {nombre} en la ventana")
        return p

    def foto(self, ventana=None):
        esperar(60)
        return (ventana or self.principal).grabWindow()

    def plano(self, img, segundos, fundido=True):
        """Añade una imagen al GIF; si viene de otra escena, con un fundido corto."""
        img = img.scaled(*GIF, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        img = img.convertToFormat(QImage.Format.Format_RGB32)  # todas igual: si cambia a medias, ffmpeg empieza de nuevo
        if fundido and self.tomas:
            antes = self.tomas[-1][0]
            for k in (1, 2, 3):
                mezcla = QImage(antes)
                p = QPainter(mezcla)
                p.setOpacity(k / 4)
                p.drawImage(0, 0, img)
                p.end()
                self.tomas.append((mezcla, PASO))
        self.tomas.append((img, segundos))

    def bajar_a(self, hoja, y, segundos):
        """Desplaza la hoja hasta y con suavidad y se queda ahí."""
        desde, curva = hoja.property("desp"), QEasingCurve(QEasingCurve.Type.InOutCubic)
        for k in range(1, 11):
            hoja.setProperty("desp", desde + (y - desde) * curva.valueForProgress(k / 10))
            self.plano(self.foto(), segundos if k == 10 else PASO, fundido=False)


def altura(hoja, pieza, margen=56):
    """El desplazamiento de la hoja (Hoja.desp) que deja esa pieza arriba, con margen para su título."""
    y = pieza.mapToItem(hoja, 0, 0).y() + hoja.property("desp") - margen
    return max(0, min(y, hoja.property("maxDesp")))


def rodar(r):
    """La demo entera, escena a escena. Deja las capturas sueltas en SALIDA y el GIF en r.tomas."""
    r.ir("partida", "inicio")
    r.foto().save(str(SALIDA / "inicio.png"))
    r.plano(r.foto(), 1.6)
    r.ir("partida", "seleccion")
    r.plano(r.foto(), 1.8)

    r.ir("partida", "carga")
    carga = r.foto()
    carga.save(str(SALIDA / "carga.png"))
    r.plano(r.foto(), 2.6)
    hoja, jungla = r.pieza("VistaPartida"), r.pieza("CajaJungla")
    jungla.setProperty("minuto", "2")
    r.bajar_a(hoja, altura(hoja, jungla, 24), 0.6)
    for minuto in "3456":
        jungla.setProperty("minuto", minuto)
        r.plano(r.foto(), 0.6, fundido=False)

    r.ir("partida", "juego")
    overlay = r.foto(r.flotante)
    overlay.save(str(SALIDA / "overlay.png"))
    lienzo = QImage(*VENTANA, QImage.Format.Format_RGB32)
    lienzo.fill(QColor(FONDO))
    p = QPainter(lienzo)
    p.drawImage((VENTANA[0] - overlay.width()) // 2, (VENTANA[1] - overlay.height()) // 2, overlay)
    p.end()
    r.plano(lienzo, 2.2)

    r.ir("campeones", "inicio")
    r.foto().save(str(SALIDA / "campeones.png"))
    r.plano(r.foto(), 1.8)

    r.ir("revisiones", "inicio")
    r.foto().save(str(SALIDA / "progreso.png"))
    r.plano(r.foto(), 2.0)
    hoja, detalle, recorrido = r.pieza("Revisiones"), r.pieza("DetalleRevision"), r.pieza("Recorrido")
    r.bajar_a(hoja, altura(hoja, detalle, 24), 1.8)
    r.bajar_a(hoja, altura(hoja, recorrido), 0.5)
    for i in range(8):
        recorrido.setProperty("marcado", i)
        r.plano(r.foto(), 0.4, fundido=False)
    recorrido.setProperty("marcado", -1)
    r.plano(r.foto(), 2.2, fundido=False)

    # La captura del README: la revisión desde su cabecera hasta lo que decía la tabla de los dos lados.
    r.principal.resize(VENTANA[0], 1480)
    esperar(300)
    hoja.setProperty("desp", altura(hoja, detalle, 24))
    r.foto().save(str(SALIDA / "revision.png"))
    return carga


def montar_gif(tomas, destino):
    ffmpeg = buscar_ffmpeg()
    if not ffmpeg:
        raise SystemExit("No encuentro ffmpeg: hace falta para el GIF")
    with tempfile.TemporaryDirectory(prefix="deepprep-gif-") as d:
        lista = ["ffconcat version 1.0"]
        for i, (img, segundos) in enumerate(tomas):
            img.save(f"{d}/{i:03d}.png")
            lista += [f"file {i:03d}.png", f"duration {segundos}"]
        lista.append(f"file {len(tomas) - 1:03d}.png")  # la última cuenta su duración solo si se repite
        Path(d, "lista.txt").write_text("\n".join(lista), encoding="utf-8")
        filtro = "split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
        orden = [ffmpeg, "-v", "error", "-y", "-f", "concat", "-i", f"{d}/lista.txt", "-vf", filtro, "-fps_mode", "vfr"]
        subprocess.run([*orden, "-loop", "0", str(destino)], check=True)


def letra(familia, px, peso=QFont.Weight.Normal):
    f = QFont(familia)
    f.setPixelSize(px)
    f.setWeight(peso)
    return f


def social(carga, destino):
    """1280 x 640, lo que enseñan las redes al compartir el repositorio."""
    img = QImage(1280, 640, QImage.Format.Format_RGB32)
    img.fill(QColor("#08090a"))  # el de la app: las piezas van sin caja
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    # Los dos campeones, cortados en diagonal contra el borde de arriba, y debajo la tabla de los dos lados.
    p.drawImage(QRectF(570, 0, 710, 162), carga.copy(681, 56, 787, 180))
    p.drawImage(QRectF(570, 204, 852 * 0.76, 470 * 0.76), carga.copy(256, 354, 852, 470))
    QSvgRenderer(str(RAIZ / "docs" / "img" / "logo.svg")).render(p, QRectF(66, 74, 56, 56))
    p.setPen(QColor(TEXTO))
    p.setFont(letra("Space Grotesk", 56, QFont.Weight.Bold))
    p.drawText(132, 121, "Deep Prep")
    p.setPen(QColor(SUAVE))
    p.setFont(letra("Space Grotesk", 24))
    texto = "Prepara cada partida de League of Legends con datos de Master+ y la revisa sola al acabar."
    p.drawText(QRectF(72, 164, 440, 110), Qt.TextFlag.TextWordWrap, texto)
    for i, (que, detalle) in enumerate(
        (
            ("En la carga:", "¿top o bot?, los dos lados en cifras"),
            ("Al acabar:", "lo previsto y lo que pasó"),
            ("Con el tiempo:", "qué se repite en tus partidas"),
        )
    ):
        y = 296 + i * 42
        p.setPen(QColor(255, 255, 255, 36))
        p.drawLine(72, y, 510, y)
        p.setPen(QColor(ACENTO))
        p.setFont(letra("IBM Plex Mono", 14))
        p.drawText(72, y + 27, f"0{i + 1}")
        p.setPen(QColor(TEXTO))
        p.setFont(letra("Space Grotesk", 16, QFont.Weight.Bold))
        p.drawText(102, y + 27, que)
        ancho = p.fontMetrics().horizontalAdvance(que + " ")
        p.setPen(QColor(SUAVE))
        p.setFont(letra("Space Grotesk", 16))
        p.drawText(102 + ancho, y + 27, detalle)
    p.setPen(QColor(TENUE))
    p.setFont(letra("IBM Plex Mono", 13))
    p.drawText(72, 576, "PYTHON 3.14 · QT QUICK · SQLITE · FFMPEG · WINDOWS")
    p.end()
    img.save(str(destino))


def main():
    QGuiApplication(sys.argv)
    SALIDA.mkdir(parents=True, exist_ok=True)
    app = AppDemo(config.DATOS, escena="seleccion", barra=False)
    ventanas = VentanasQt(app, titulo="Deep Prep · demo", demo=True)
    try:
        r = Rodaje(app, ventanas)
        carga = rodar(r)
        social(carga, SALIDA / "social-preview.png")
        montar_gif(r.tomas, SALIDA / "demo.gif")
        print(f"{len(r.tomas)} fotogramas, {sum(s for _, s in r.tomas):.1f} s; imágenes en {SALIDA}")
    finally:
        ventanas.desmontar()
        borrar_carpeta(config.DATOS)


if __name__ == "__main__":
    main()
