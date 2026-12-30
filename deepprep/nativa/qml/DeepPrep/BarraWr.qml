import QtQuick
import DeepPrep

// % de victorias: lo que se aparta del 50 %, hacia la derecha si es más y hacia la izquierda si es menos. De 0 a 100,
// un 46 y un 54 parecen iguales; aquí llega al borde a los puntos de margen. El color lo lleva la cifra de al lado, no la barra.
Item {
    id: barra

    property var datos // {ancho: 0..1, titulo}
    property real margen: 0.25 // con miles de partidas nadie pasa de 10 puntos: ahí, 0.1
    readonly property real desvio: datos ? Math.max(-1, Math.min(1, (datos.ancho - 0.5) / margen)) : 0

    implicitWidth: 56
    implicitHeight: 8

    Marcas {
        // Tan corta, sin partir en marcas: dos mitades, y el hueco de en medio es el 50 %.
        anchors.fill: parent
        paso: width / 2
        hueco: 1 // un 51 también se tiene que ver
        mitad: true
        desde: 0.5
        valor: 0.5 + barra.desvio / 2
    }
    Tip {
        texto: barra.datos ? barra.datos.titulo : ""
    }
}
