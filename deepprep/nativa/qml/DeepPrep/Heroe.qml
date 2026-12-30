import QtQuick
import QtQuick.Shapes
import DeepPrep

// La cabecera de la pestaña Partida: la cola y la etapa, tu campeón contra el suyo, y a la derecha los dos, cortados en
// diagonal. El arte se queda con el sitio que deja el texto. Los datos (el tiempo, la carga) van en una muesca de abajo.
Item {
    id: heroe

    property string retrato: "" // solo sin arte
    property string arte: ""
    property string arteRival: ""
    property string cabecera: ""
    property string titulo: ""
    property string rival: "" // tu rival directo: «Diana contra Talon»
    property bool suelto: false // con algo encima, en vez de pegada a la barra de arriba
    property bool entra: false
    property string rol: ""
    property string sub: "" // RichText
    default property alias derecha: datos.data
    readonly property int letra: width < 900 ? 34 : 46

    implicitHeight: suelto ? 176 : 148

    ArteCampeon {
        id: fondo

        y: heroe.suelto ? 0 : -32
        width: parent.width
        height: parent.height - y
        fuente: heroe.arte
        rival: heroe.arteRival
        entra: heroe.entra
        ancho: Math.min(heroe.arteRival !== "" ? 860 : 700, heroe.width - nombres.width - 32 - 2 * sesgo)
    }
    Shape {
        // La muesca de los datos, con la misma inclinación.
        visible: fondo.visible && datos.width > 0
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: datos.width + 40
        height: 72
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: "transparent"
            fillColor: Tema.fondo
            startX: 0
            startY: 72

            PathLine {
                x: 72 * Tema.sesgo
                y: 0
            }
            PathLine {
                x: datos.width + 40
                y: 0
            }
            PathLine {
                x: datos.width + 40
                y: 72
            }
        }
    }
    Rectangle {
        visible: !heroe.suelto
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Tema.linea2
    }
    Retrato {
        id: foto

        visible: heroe.arte === "" && heroe.retrato !== ""
        y: (parent.height - height) / 2
        tam: 64
        anillo: true
        fuente: heroe.retrato
    }
    Column {
        id: textos

        x: foto.visible ? 84 : 0
        y: (parent.height - height) / 2 - (heroe.suelto ? 0 : 8)
        width: fondo.visible ? heroe.width - fondo.total - 2 * fondo.sesgo - x : heroe.width - datos.width - 24 - x
        spacing: 6

        Text {
            width: parent.width
            text: heroe.cabecera
            color: Tema.texto2
            font.family: Tema.sans
            font.pixelSize: 13
            font.weight: Font.Medium
            elide: Text.ElideRight
        }
        Row {
            id: nombres

            spacing: 14

            Text {
                id: nombre

                text: heroe.titulo
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: heroe.letra
                font.weight: Font.Bold
                font.letterSpacing: -0.03 * heroe.letra
            }
            Text {
                visible: heroe.rival !== ""
                anchors.baseline: nombre.baseline
                text: "contra"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: heroe.letra / 2
            }
            Text {
                visible: heroe.rival !== ""
                text: heroe.rival
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: heroe.letra
                font.weight: Font.Bold
                font.letterSpacing: -0.03 * heroe.letra
            }
        }
        Text {
            visible: heroe.rol !== ""
            text: heroe.rol
            color: Tema.texto2
            font.family: Tema.sans
            font.pixelSize: 14
        }
        Rico {
            visible: heroe.sub !== ""
            width: parent.width
            text: heroe.sub.replace(/(\d)\u202f(?=\d)/g, "$1\u00a0") // por el espacio fino, Qt parte la cifra en dos líneas
            color: Tema.texto2
        }
    }
    Row {
        id: datos

        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 10
        height: 48
    }
}
