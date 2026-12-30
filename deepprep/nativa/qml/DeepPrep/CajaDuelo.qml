pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Tu duelo contra el rival directo, en partidas de Master+, y tú contra tu referencia. Solo antes de empezar.
// compacto: el del overlay (dos datos, sin tablas ni build).
Caja {
    id: duelo

    property var datos
    property bool compacto: false

    visible: !!datos
    titulo: datos ? datos.titulo : ""
    sub: datos ? datos.sub : ""
    cerrada: compacto

    Item {
        id: cabecera

        // Lo que queda para los dos nombres. Si no caben junto a la cifra, la cifra baja a su línea; y si ni así (o en el
        // overlay, que no tiene alto), cede el más largo: cada uno tiene al menos la mitad.
        readonly property bool conCifra: !!duelo.datos && !!duelo.datos.wr
        readonly property real entera: width - 2 * (duelo.compacto ? 24 : 32) - 2 * 8 - 2 * 10 - contra.width
        readonly property bool dosLineas: conCifra && !duelo.compacto && nombreA.implicitWidth + nombreB.implicitWidth > entera - cifra.width - 16
        readonly property real libre: conCifra && !dosLineas ? entera - cifra.width - 16 : entera
        readonly property real anchoA: Math.min(nombreA.implicitWidth, Math.max(libre / 2, libre - nombreB.implicitWidth))
        readonly property real anchoB: Math.min(nombreB.implicitWidth, libre - anchoA)

        width: duelo.anchoDentro
        height: (duelo.compacto ? 32 : dosLineas ? 80 : 48) + 1

        Row {
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: cabecera.dosLineas ? -24 : -8
            spacing: 10

            Row {
                spacing: 8

                Retrato {
                    anchors.verticalCenter: parent.verticalCenter
                    tam: duelo.compacto ? 24 : 32
                    fuente: duelo.datos ? duelo.datos.icono_a : ""
                }
                Text {
                    id: nombreA

                    anchors.verticalCenter: parent.verticalCenter
                    width: cabecera.anchoA
                    elide: Text.ElideRight
                    text: duelo.datos ? duelo.datos.a : ""
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: duelo.compacto ? 13 : 14
                    font.weight: Font.Bold
                }
            }
            Text {
                id: contra

                anchors.verticalCenter: parent.verticalCenter
                text: "vs"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
            Row {
                spacing: 8

                Retrato {
                    anchors.verticalCenter: parent.verticalCenter
                    tam: duelo.compacto ? 24 : 32
                    fuente: duelo.datos ? duelo.datos.icono_b : ""
                }
                Text {
                    id: nombreB

                    anchors.verticalCenter: parent.verticalCenter
                    width: cabecera.anchoB
                    elide: Text.ElideRight
                    text: duelo.datos ? duelo.datos.b : ""
                    color: Tema.rival
                    font.family: Tema.sans
                    font.pixelSize: duelo.compacto ? 13 : 14
                    font.weight: Font.Bold
                }
            }
        }
        Column {
            id: cifra

            visible: cabecera.conCifra && !cabecera.dosLineas
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -8

            Text {
                anchors.right: parent.right
                text: duelo.datos && duelo.datos.wr ? duelo.datos.wr.txt : ""
                color: Tema.texto
                font.family: Tema.mono
                font.pixelSize: duelo.compacto ? 16 : 22
            }
            Text {
                visible: !duelo.compacto
                anchors.right: parent.right
                text: duelo.datos && duelo.datos.wr ? duelo.datos.wr.linea2 : ""
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
        Row {
            visible: cabecera.dosLineas
            y: 36
            spacing: 8

            Text {
                id: cifraSola

                text: cabecera.dosLineas ? duelo.datos.wr.txt : ""
                color: Tema.texto
                font.family: Tema.mono
                font.pixelSize: 22
            }
            Text {
                anchors.baseline: cifraSola.baseline
                text: cabecera.dosLineas ? duelo.datos.wr.linea2 : ""
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Tema.linea
        }
    }
    Item {
        width: 1
        height: duelo.compacto ? 8 : 16
    }
    Text {
        visible: !!duelo.datos && duelo.datos.poco
        width: duelo.anchoDentro
        text: duelo.datos ? duelo.datos.motivo : ""
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Repeater {
        model: duelo.datos ? duelo.datos.datos : []

        Column {
            id: dato

            required property var modelData
            required property int index

            width: duelo.anchoDentro
            topPadding: dato.index > 0 ? (duelo.compacto ? 5 : 10) : 0
            bottomPadding: duelo.compacto ? 5 : 10
            spacing: 2

            Rectangle {
                visible: dato.index > 0
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Text {
                width: parent.width
                text: dato.modelData.texto
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: duelo.compacto ? 13 : 14
                wrapMode: Text.Wrap
            }
            Text {
                visible: dato.modelData.detalle !== ""
                width: parent.width
                text: dato.modelData.detalle
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
                wrapMode: Text.Wrap
            }
        }
    }
    Item {
        visible: !!duelo.datos && !!duelo.datos.tu
        width: duelo.anchoDentro
        height: comparativa.height + 17

        Rectangle {
            width: parent.width
            height: 1
            color: Tema.linea
        }
        TablaComparacion {
            id: comparativa

            y: 16
            width: parent.width
            datos: duelo.datos ? duelo.datos.tu : null
        }
    }
    Column {
        visible: !!duelo.datos && duelo.datos.build !== ""
        width: duelo.anchoDentro
        topPadding: 16
        spacing: 4

        Rectangle {
            width: parent.width
            height: 1
            color: Tema.linea
        }
        Item {
            width: 1
            height: 8
        }
        Etiqueta {
            text: "Lo más jugado"
        }
        Rico {
            width: parent.width
            text: duelo.datos ? duelo.datos.build : ""
            font.pixelSize: 13
        }
    }
}
