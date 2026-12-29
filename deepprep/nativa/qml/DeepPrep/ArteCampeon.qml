import QtQuick
import DeepPrep

// El arte de un campeón detrás de una cabecera, pegado a la derecha y fundido con el fondo por la izquierda y por abajo.
Item {
    id: capa

    property string fuente
    property color fondo: Tema.panel
    property real fuerza: 0.5
    property real ancho: 640
    property bool suelto: false // sin nada pegado encima: se funde también por arriba
    property real subir: 0.16 // qué parte del arte se queda fuera por arriba: la cara suele ir en el primer tercio

    visible: fuente !== ""
    clip: true

    Image {
        id: arte

        anchors.right: parent.right
        y: -height * capa.subir
        width: Math.min(capa.ancho, capa.width)
        height: width * 9 / 16
        source: capa.fuente
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
        mipmap: true
        opacity: capa.fuerza
    }
    Rectangle {
        anchors.right: parent.right
        width: arte.width + 1
        height: parent.height
        gradient: Gradient {
            orientation: Gradient.Horizontal

            GradientStop {
                position: 0
                color: capa.fondo
            }
            GradientStop {
                position: 0.75
                color: Tema.alfa(capa.fondo, 0)
            }
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop {
                position: 0
                color: Tema.alfa(capa.fondo, capa.suelto ? 1 : 0)
            }
            GradientStop {
                position: 0.45
                color: Tema.alfa(capa.fondo, 0)
            }
            GradientStop {
                position: 1
                color: capa.fondo
            }
        }
    }
}
