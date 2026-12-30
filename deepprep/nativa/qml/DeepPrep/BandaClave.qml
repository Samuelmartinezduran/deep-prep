import QtQuick
import DeepPrep

// La clave de Riot ha caducado o no vale: el aviso, dónde pegar la nueva y dónde sacarla.
Rectangle {
    id: banda

    property string error: ""
    property string fallo: ""
    property bool pendiente: false // guardada y aún sin probar: no hay nada que hacer, no va en rojo
    property bool probando: false

    function guardar() {
        if (probando)
            return;
        probando = true;
        fallo = "";
        puente.llamar("clave", [clave.texto], r => {
            banda.probando = false;
            banda.fallo = r.ok ? "" : r.error;
            if (r.ok)
                clave.texto = "";
        });
    }

    height: Math.max(56, fila.implicitHeight + 24)
    color: Tema.panel2

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Tema.linea2
    }
    Flow {
        id: fila

        x: 32
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - 64
        spacing: 12

        Row {
            height: 32
            spacing: 10

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 6
                height: 6
                radius: 3
                color: banda.pendiente ? Tema.acento : Tema.mal
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: banda.error
                textFormat: Text.PlainText
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 14
            }
        }
        Text {
            height: 32
            verticalAlignment: Text.AlignVCenter
            text: "Abrir developer.riotgames.com"
            color: Tema.acento
            font.family: Tema.sans
            font.pixelSize: 14
            font.underline: zona.containsMouse

            MouseArea {
                id: zona

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: Qt.openUrlExternally("https://developer.riotgames.com/")
            }
        }
        Row {
            spacing: 12

            Campo {
                id: clave

                width: 380
                pista: "Pega aquí la clave (empieza por RGAPI-)"
                onAceptado: banda.guardar()
            }
            Boton {
                primario: true
                texto: banda.probando ? "Probando…" : "Guardar"
                onPulsar: banda.guardar()
            }
        }
        Text {
            visible: banda.fallo !== ""
            height: 32
            verticalAlignment: Text.AlignVCenter
            text: banda.fallo
            color: Tema.mal
            font.family: Tema.sans
            font.pixelSize: 13
        }
    }
}
