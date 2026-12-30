import QtQuick
import DeepPrep

// La zona de lo que se pulsa: con el ratón o, llegando con el tabulador, con Espacio o Intro. El foco del teclado es la
// misma línea violeta del interruptor; con el ratón no se queda puesta.
MouseArea {
    id: zona

    property int holgura: 3 // lo que se separa la línea de la pieza; en una fila de lado a lado, 0
    property int curva: Tema.radio + holgura

    signal pulsar

    anchors.fill: parent
    hoverEnabled: true
    activeFocusOnTab: true
    onClicked: zona.pulsar()
    Keys.onPressed: e => {
        if (e.key !== Qt.Key_Space && e.key !== Qt.Key_Return && e.key !== Qt.Key_Enter)
            return;
        e.accepted = true;
        if (!e.isAutoRepeat)
            zona.pulsar();
    }

    Rectangle {
        visible: zona.activeFocus
        anchors.fill: parent
        anchors.margins: -zona.holgura
        radius: zona.curva
        color: "transparent"
        border.color: Tema.acento
    }
}
