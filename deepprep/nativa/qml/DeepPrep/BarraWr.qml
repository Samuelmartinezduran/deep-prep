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
    implicitHeight: 10

    Rectangle {
        y: 3
        width: parent.width
        height: 4
        color: Tema.linea
    }
    Rectangle {
        y: 3
        x: parent.width / 2 + Math.min(0, largo)
        readonly property real largo: barra.desvio * barra.width / 2
        width: Math.abs(largo)
        height: 4
        color: Tema.texto2
    }
    Rectangle {
        x: Math.round(parent.width / 2)
        width: 1
        height: 10
        color: Tema.linea3
    }
    Tip {
        texto: barra.datos ? barra.datos.titulo : ""
    }
}
