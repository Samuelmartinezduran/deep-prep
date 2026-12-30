pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Etiquetas de jugador: una palabra (verde si es un punto fuerte, rojo si flojo), con su explicación al pasar.
Flow {
    id: etiquetas

    property var lista: []
    property int tamLetra: 12

    spacing: 14

    Repeater {
        model: etiquetas.lista

        Item {
            id: etq

            required property var modelData

            implicitWidth: filaEtq.implicitWidth
            implicitHeight: filaEtq.implicitHeight

            Text {
                id: filaEtq

                text: etq.modelData.t
                color: etq.modelData.tono === "fuerte" ? Tema.favor : etq.modelData.tono === "flojo" ? Tema.contra : Tema.texto2
                font.family: Tema.sans
                font.pixelSize: etiquetas.tamLetra
                font.weight: Font.Medium
            }
            Tip {
                texto: etq.modelData.d || ""
            }
        }
    }
}
