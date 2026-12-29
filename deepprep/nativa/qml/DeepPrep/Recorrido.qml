pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import DeepPrep

// Los primeros minutos en el mapa (vistas.recorrido): tú y el jungla rival, un punto al empezar cada minuto, y al lado
// dónde estaba cada uno. Con el ratón en un minuto, aquí o en el mapa, se quedan solo sus dos puntos.
Item {
    id: recorrido

    property var datos
    property int marcado: -1
    readonly property var minutos: datos ? datos.minutos : []
    readonly property bool ancho: width > 620
    readonly property real tabla: ancho ? width - mapa.width - 32 : width

    onDatosChanged: marcado = -1
    implicitHeight: ancho ? Math.max(mapa.height, lista.height) : mapa.height + 24 + lista.height

    component Camino: Shape {
        id: camino

        property string de
        property color tinta

        anchors.fill: parent
        opacity: recorrido.marcado < 0 ? 0.7 : 0.2
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: camino.tinta
            strokeWidth: 1.5
            fillColor: "transparent"
            joinStyle: ShapePath.RoundJoin

            PathPolyline {
                path: recorrido.minutos.map(m => Qt.point(m[camino.de].xy[0] * mapa.width, m[camino.de].xy[1] * mapa.height))
            }
        }
    }
    component Puntos: Repeater {
        id: puntos

        property string de
        property color tinta

        model: recorrido.minutos

        Rectangle {
            id: punto

            required property var modelData
            required property int index
            readonly property bool elegido: recorrido.marcado === index

            x: modelData[puntos.de].xy[0] * mapa.width - width / 2
            y: modelData[puntos.de].xy[1] * mapa.height - height / 2
            z: elegido ? 2 : 1
            width: elegido ? 24 : 18
            height: width
            radius: width / 2
            color: puntos.tinta
            opacity: recorrido.marcado < 0 || elegido ? 1 : 0.2
            border.width: 1.5
            border.color: Tema.alfa(Tema.fondo, 0.85)

            Text {
                anchors.centerIn: parent
                text: punto.modelData.min
                color: Tema.fondo
                font.family: Tema.mono
                font.pixelSize: punto.elegido ? 13 : 11
                font.weight: Font.Bold
            }
            HoverHandler {
                onHoveredChanged: recorrido.marcar(punto.index, hovered)
            }
        }
    }

    function marcar(i, encima) {
        if (encima)
            marcado = i;
        else if (marcado === i)
            marcado = -1;
    }

    Mapa {
        id: mapa

        width: Math.min(320, recorrido.width)

        Camino {
            de: "rival"
            tinta: Tema.rival
        }
        Camino {
            de: "yo"
            tinta: Tema.acento
        }
        Puntos {
            de: "rival"
            tinta: Tema.rival
        }
        Puntos {
            de: "yo"
            tinta: Tema.acento
        }
    }
    Column {
        id: lista

        x: recorrido.ancho ? mapa.width + 32 : 0
        y: recorrido.ancho ? 0 : mapa.height + 24
        width: recorrido.tabla

        Item {
            width: parent.width
            height: 24

            Etiqueta {
                text: "Min"
            }
            Etiqueta {
                x: 48
                text: "Tú"
                color: Tema.acento2
            }
            Etiqueta {
                x: 48 + (parent.width - 48) / 2
                text: recorrido.datos ? recorrido.datos.rival : ""
                textFormat: Text.PlainText
                color: Tema.rival
            }
        }
        Repeater {
            model: recorrido.minutos

            Rectangle {
                id: fila

                required property var modelData
                required property int index

                width: lista.width
                height: 33
                color: recorrido.marcado === index ? Tema.hover : "transparent"

                Rectangle {
                    width: parent.width
                    height: 1
                    color: Tema.linea
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: fila.modelData.min
                    color: Tema.texto3
                    font.family: Tema.mono
                    font.pixelSize: 13
                }
                Text {
                    x: 48
                    width: (parent.width - 48) / 2 - 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: fila.modelData.yo.donde
                    color: Tema.texto
                    elide: Text.ElideRight
                    font.family: Tema.sans
                    font.pixelSize: 13
                }
                Text {
                    x: 48 + (parent.width - 48) / 2
                    width: (parent.width - 48) / 2
                    anchors.verticalCenter: parent.verticalCenter
                    text: fila.modelData.rival.donde
                    color: Tema.texto2
                    elide: Text.ElideRight
                    font.family: Tema.sans
                    font.pixelSize: 13
                }
                HoverHandler {
                    onHoveredChanged: recorrido.marcar(fila.index, hovered)
                }
            }
        }
        Text {
            width: parent.width
            topPadding: 12
            text: "Riot da una posición por minuto: las líneas unen los puntos, no son el camino exacto."
            color: Tema.texto3
            wrapMode: Text.Wrap
            font.family: Tema.sans
            font.pixelSize: 12
        }
    }
}
