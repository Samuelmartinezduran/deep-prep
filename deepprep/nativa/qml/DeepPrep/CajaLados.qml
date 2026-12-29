pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Ir a top o a bot, en cifras (vistas.lados): siempre los dos lados, sin decir cuál. Se calcula antes de empezar y en
// partida es la misma, sin colores. Compacta, en el overlay.
Caja {
    id: lados

    property var datos
    property bool compacto: false
    readonly property real anchoCelda: anchoDentro * (compacto ? 0.17 : 0.28)
    readonly property int letra: compacto ? 12 : 14

    function color(tono) {
        return tono === "bien" ? Tema.bien : tono === "mal" ? Tema.mal : tono === "suave" ? Tema.texto3 : Tema.texto;
    }

    relleno: compacto ? 12 : 20
    titulo: "¿Top o bot?"
    sub: datos ? datos.sub : ""

    Text {
        visible: !!lados.datos && lados.datos.falta !== ""
        width: lados.anchoDentro
        text: lados.datos ? lados.datos.falta : ""
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Row {
        visible: !!lados.datos && lados.datos.cabeceras.length > 0
        width: lados.anchoDentro
        bottomPadding: lados.compacto ? 2 : 8

        Item {
            width: lados.anchoDentro - 2 * lados.anchoCelda
            height: 1
        }
        Repeater {
            model: lados.datos ? lados.datos.cabeceras : []

            Column {
                id: cabecera

                required property var modelData

                width: lados.anchoCelda
                spacing: 2

                Text {
                    anchors.right: parent.right
                    text: cabecera.modelData.lado
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: lados.compacto ? 12 : 16
                    font.weight: Font.Bold
                }
                Text {
                    visible: !lados.compacto
                    width: parent.width - 12
                    x: 12
                    horizontalAlignment: Text.AlignRight
                    text: cabecera.modelData.quienes
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                }
            }
        }
    }
    Repeater {
        model: lados.datos ? lados.datos.filas : []

        Column {
            id: fila

            required property var modelData

            width: lados.anchoDentro

            Rectangle {
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Row {
                id: celdas

                height: lados.compacto ? 20 : 40

                Row {
                    width: lados.anchoDentro - 2 * lados.anchoCelda
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8

                    Text {
                        id: que

                        text: fila.modelData.que
                        color: Tema.texto2
                        font.family: Tema.sans
                        font.pixelSize: lados.letra
                    }
                    Text {
                        anchors.baseline: que.baseline
                        text: fila.modelData.nota
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: lados.compacto ? 11 : 12
                    }
                }
                Repeater {
                    model: fila.modelData.celdas

                    Text {
                        required property var modelData

                        width: lados.anchoCelda
                        height: celdas.height
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: Text.AlignRight
                        text: modelData.txt
                        color: lados.color(modelData.tono)
                        font.family: Tema.mono
                        font.pixelSize: lados.compacto ? 13 : 18
                    }
                }
            }
        }
    }
    Column {
        // Lo que no depende del lado va aparte, con su rótulo: si no, parecería de la columna de bot.
        visible: !!lados.datos && lados.datos.contra !== ""
        width: lados.anchoDentro

        Rectangle {
            width: parent.width
            height: 1
            color: Tema.linea
        }
        Etiqueta {
            topPadding: lados.compacto ? 10 : 20
            bottomPadding: lados.compacto ? 4 : 8
            text: lados.datos ? lados.datos.contra : ""
            color: Tema.texto2
        }
    }
    Repeater {
        model: lados.datos ? lados.datos.comunes : []

        Column {
            id: comun

            required property var modelData

            width: lados.anchoDentro

            Rectangle {
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Item {
                width: parent.width
                height: lados.compacto ? 20 : 40

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: comun.modelData.que
                    color: Tema.texto2
                    font.family: Tema.sans
                    font.pixelSize: lados.letra
                }
                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 16

                    Repeater {
                        model: comun.modelData.celdas

                        Text {
                            required property var modelData

                            text: modelData.txt
                            color: lados.color(modelData.tono)
                            font.family: Tema.mono
                            font.pixelSize: lados.compacto ? 12 : 14
                        }
                    }
                }
            }
        }
    }
}
