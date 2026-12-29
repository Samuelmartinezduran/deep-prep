pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Ir a top o a bot, en cifras (vistas.lados): siempre los dos lados, sin decir cuál. Se calcula antes de empezar y en
// partida es la misma, sin colores. Compacta, en el overlay.
Caja {
    id: lados

    property var datos
    property bool compacto: false
    readonly property real anchoCelda: anchoDentro * (compacto ? 0.22 : 0.28)
    readonly property int letra: compacto ? 13 : 14

    function color(tono) {
        return tono === "bien" ? Tema.bien : tono === "mal" ? Tema.mal : tono === "suave" ? Tema.texto3 : Tema.texto;
    }

    relleno: compacto ? 12 : 20
    titulo: "¿Top o bot?"
    sub: datos ? (compacto ? datos.sub.replace(/^.* de Master/, "Master") : datos.sub) : "" // compacta, sin cuántas: no cabe

    Text {
        visible: !!lados.datos && lados.datos.falta !== ""
        width: lados.anchoDentro
        text: lados.datos ? lados.datos.falta : ""
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Item {
        // Con sitio: top a la izquierda y bot a la derecha, como en el mapa, y la pregunta en medio.
        visible: !lados.compacto && !!lados.datos && lados.datos.cabeceras.length > 0
        width: lados.anchoDentro
        height: 72

        Repeater {
            model: lados.datos ? lados.datos.cabeceras : []

            Column {
                id: lado

                required property var modelData
                required property int index

                anchors.left: index === 0 ? parent.left : undefined
                anchors.right: index === 1 ? parent.right : undefined
                spacing: 8

                Text {
                    anchors.right: lado.index === 1 ? parent.right : undefined
                    text: lado.modelData.lado
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 22
                    font.weight: Font.Bold
                    font.letterSpacing: -0.4
                }
                Row {
                    spacing: 6

                    Repeater {
                        model: lado.modelData.mios

                        Retrato {
                            id: mio

                            required property var modelData

                            tam: 28
                            fuente: modelData.retrato

                            Tip {
                                texto: mio.modelData.nombre
                            }
                        }
                    }
                    Text {
                        height: 28
                        leftPadding: 2
                        rightPadding: 2
                        verticalAlignment: Text.AlignVCenter
                        text: "vs"
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 12
                    }
                    Repeater {
                        model: lado.modelData.suyos

                        Retrato {
                            id: suyo

                            required property var modelData

                            tam: 28
                            fuente: modelData.retrato

                            Tip {
                                texto: suyo.modelData.nombre
                            }
                        }
                    }
                }
            }
        }
    }
    Repeater {
        model: !lados.compacto && lados.datos ? lados.datos.filas : []

        Item {
            id: cruce

            required property var modelData
            readonly property real medio: Math.max(236, width * 0.32)
            readonly property real lateral: (width - medio) / 2

            width: lados.anchoDentro
            height: 56

            Rectangle {
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Column {
                anchors.centerIn: parent
                width: cruce.medio - 24
                spacing: 1

                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: cruce.modelData.que
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Text {
                    visible: text !== ""
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: cruce.modelData.nota
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 12
                }
            }
            Repeater {
                model: cruce.modelData.celdas

                Item {
                    id: celda

                    required property var modelData
                    required property int index
                    readonly property bool izquierda: index === 0
                    readonly property color tinte: lados.color(modelData.tono)

                    x: izquierda ? 0 : cruce.width - width
                    width: cruce.lateral
                    height: cruce.height

                    Text {
                        id: cifra

                        x: celda.izquierda ? 0 : parent.width - width
                        anchors.verticalCenter: parent.verticalCenter
                        width: 72
                        horizontalAlignment: celda.izquierda ? Text.AlignLeft : Text.AlignRight
                        text: celda.modelData.txt
                        color: celda.tinte
                        font.family: Tema.mono
                        font.pixelSize: 24
                    }
                    Rectangle {
                        // De 0 a 100, creciendo desde el centro; la marca es el 50 %.
                        id: pista

                        x: celda.izquierda ? cifra.width : 0
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - cifra.width
                        height: 6
                        color: Tema.linea

                        Rectangle {
                            x: celda.izquierda ? parent.width - width : 0
                            width: parent.width * celda.modelData.ancho
                            height: parent.height
                            color: celda.modelData.tono === "" ? Tema.texto2 : celda.tinte
                        }
                        Rectangle {
                            x: Math.round(parent.width / 2)
                            y: -4
                            width: 1
                            height: 14
                            color: Tema.linea3
                        }
                    }
                }
            }
        }
    }
    Row {
        visible: lados.compacto && !!lados.datos && lados.datos.cabeceras.length > 0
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
                    font.pixelSize: lados.compacto ? 14 : 16
                    font.weight: Font.Bold
                }
                Row {
                    // Quién juega en ese lado: los tuyos y, tras el hueco, los suyos.
                    anchors.right: parent.right
                    spacing: 2

                    Repeater {
                        model: cabecera.modelData.mios.concat([null], cabecera.modelData.suyos)

                        Item {
                            id: cara

                            required property var modelData

                            width: modelData ? 18 : 4
                            height: 18

                            Retrato {
                                visible: !!cara.modelData
                                tam: 18
                                fuente: cara.modelData ? cara.modelData.retrato : ""
                            }
                        }
                    }
                }
            }
        }
    }
    Repeater {
        model: lados.compacto && lados.datos ? lados.datos.filas : []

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

                height: lados.compacto ? 23 : 40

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
                        visible: !lados.compacto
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
                        font.pixelSize: lados.compacto ? 15 : 18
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
            topPadding: lados.compacto ? 8 : 20
            bottomPadding: lados.compacto ? 3 : 8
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
                height: lados.compacto ? 23 : 40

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
                            font.family: Tema.sans // frases con su cifra
                            font.pixelSize: lados.compacto ? 13 : 14
                        }
                    }
                }
            }
        }
    }
}
