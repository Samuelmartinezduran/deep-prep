import QtQuick
import DeepPrep

// La imagen de una muerte: un fotograma de su clip o, si no lo hay, el trozo del mapa donde fue, con un punto.
Rectangle {
    id: mini

    property var muerte
    property bool abrible: false
    readonly property var xy: muerte && muerte.xy ? muerte.xy : null
    readonly property real mapa: 250 // lo que mediría el mapa entero

    signal pulsar

    function desde(centro, hueco) {
        return Math.min(0, Math.max(hueco - mapa, hueco / 2 - centro * mapa));
    }

    implicitWidth: 104
    implicitHeight: 58
    color: Tema.panel2
    clip: true

    Item {
        id: plano

        visible: mini.xy !== null && foto.implicitWidth <= 1
        x: mini.xy ? mini.desde(mini.xy[0], mini.width) : 0
        y: mini.xy ? mini.desde(mini.xy[1], mini.height) : 0
        width: mini.mapa
        height: mini.mapa

        Image {
            anchors.fill: parent
            source: "image://ddragon/mapa/map11"
            asynchronous: true
            mipmap: true
            opacity: 0.45
        }
        Rectangle {
            x: mini.xy ? mini.xy[0] * mini.mapa - width / 2 : 0
            y: mini.xy ? mini.xy[1] * mini.mapa - height / 2 : 0
            width: 12
            height: 12
            radius: 6
            color: Tema.acento
            border.width: 1.5
            border.color: Tema.alfa(Tema.fondo, 0.85)
        }
    }
    Image {
        id: foto

        anchors.fill: parent
        source: mini.muerte ? mini.muerte.foto : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        mipmap: true
    }
    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.color: zona.containsMouse && mini.abrible ? Tema.linea3 : Tema.linea2
    }
    MouseArea {
        id: zona

        anchors.fill: parent
        enabled: mini.abrible
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: mini.pulsar()
    }
}
