pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// En la revisión, lo que decía la tabla de top o bot y, debajo de cada cifra, lo que pasó (vistas.contraste).
Column {
    id: contraste

    property var datos
    readonly property real anchoCelda: Math.min(240, width * 0.28)

    Text {
        width: parent.width
        text: contraste.datos ? contraste.datos.tu : ""
        color: Tema.texto
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Text {
        width: parent.width
        topPadding: 4
        bottomPadding: 16
        text: "Arriba, en gris, lo que decía la tabla; debajo, lo que pasó. Una partida suelta no dice si acierta."
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 12
        wrapMode: Text.Wrap
    }
    Row {
        bottomPadding: 8

        Item {
            width: contraste.width - 2 * contraste.anchoCelda
            height: 1
        }
        Repeater {
            model: contraste.datos ? contraste.datos.cabeceras : []

            Column {
                id: cabecera

                required property var modelData

                width: contraste.anchoCelda
                spacing: 2

                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignRight
                    text: cabecera.modelData.lado
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 16
                    font.weight: Font.Bold
                }
                Text {
                    x: 12
                    width: parent.width - 12
                    horizontalAlignment: Text.AlignRight
                    text: cabecera.modelData.quienes
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                }
                Text {
                    visible: cabecera.modelData.aqui
                    width: parent.width
                    horizontalAlignment: Text.AlignRight
                    text: "tú, al 3:00"
                    color: Tema.acento
                    font.family: Tema.sans
                    font.pixelSize: 12
                }
            }
        }
    }
    Repeater {
        model: contraste.datos ? contraste.datos.filas : []

        Column {
            id: fila

            required property var modelData

            width: contraste.width

            Rectangle {
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Row {
                id: celdas

                height: 54

                Text {
                    width: contraste.width - fila.modelData.celdas.length * contraste.anchoCelda
                    height: celdas.height
                    verticalAlignment: Text.AlignVCenter
                    text: fila.modelData.que
                    color: Tema.texto2
                    font.family: Tema.sans
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Repeater {
                    model: fila.modelData.celdas

                    Column {
                        id: celda

                        required property var modelData

                        width: contraste.anchoCelda
                        topPadding: 8
                        spacing: 1

                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignRight
                            text: celda.modelData.txt
                            color: Tema.texto3
                            font.family: Tema.mono
                            font.pixelSize: 13
                        }
                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignRight
                            text: celda.modelData.paso
                            color: celda.modelData.tono === "" ? Tema.texto : Tema.tono(celda.modelData.tono)
                            font.family: Tema.sans
                            font.pixelSize: 14
                        }
                    }
                }
            }
        }
    }
}
