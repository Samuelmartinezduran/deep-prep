import QtQuick
import DeepPrep

// Un apartado, con su título (rótulo + subtítulo) si lo tiene. En la ventana va abierto: una línea arriba y nada más.
// En el overlay, encima del juego, va en su caja (fondo, línea fina y esquinas de 4 px) para que se lea.
Rectangle {
    id: caja

    property string titulo: ""
    property string sub: ""
    property bool cerrada: false
    property int relleno: cerrada ? 12 : 0
    readonly property int arriba: cerrada ? 12 : 20
    default property alias contenido: cuerpo.data
    readonly property real anchoDentro: width - 2 * relleno
    readonly property real altoDentro: height - arriba - cuerpo.y - relleno // con alto fijo: lo que cabe

    implicitHeight: columna.implicitHeight + arriba + (cerrada ? 12 : 8)
    color: cerrada ? Tema.panel : "transparent"
    border.color: Tema.linea
    border.width: cerrada ? 1 : 0
    radius: cerrada ? Tema.radio : 0

    Rectangle {
        visible: !caja.cerrada
        width: parent.width
        height: 1
        color: Tema.linea2
    }
    Column {
        id: columna

        x: caja.relleno
        y: caja.arriba
        width: caja.anchoDentro
        spacing: caja.cerrada ? 12 : 16

        Flow {
            visible: caja.titulo !== ""
            width: parent.width
            spacing: caja.cerrada ? 8 : 12

            Text {
                id: titulo

                text: caja.titulo
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: caja.cerrada ? 13 : 20
                font.letterSpacing: caja.cerrada ? 0 : -0.3
                font.weight: Font.Bold
            }
            Text {
                visible: caja.sub !== ""
                width: Math.min(implicitWidth, caja.anchoDentro)
                topPadding: titulo.baselineOffset - 12 // a la misma línea que el título
                wrapMode: Text.Wrap
                text: caja.sub
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
                textFormat: Text.RichText
            }
        }
        Column {
            id: cuerpo

            width: parent.width
        }
    }
}
