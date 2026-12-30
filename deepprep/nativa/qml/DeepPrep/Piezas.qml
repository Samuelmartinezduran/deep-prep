import QtQuick
import QtQuick.Shapes
import DeepPrep

// Tu objetivo, partida a partida: una pieza inclinada por cada una, encendida si lo cumpliste.
Shape {
    id: piezas

    property var partidas: [] // de la más antigua a la última
    property real maximo: 84 // lo que mide una pieza, si hay sitio
    property real hueco: 6
    readonly property real sesgo: height * Tema.sesgo
    readonly property real cada: partidas.length ? Math.min(maximo + hueco, (width - sesgo + hueco) / partidas.length) : 0

    function trozos(cumplidas) {
        const r = [];
        partidas.forEach((si, i) => {
            if (si !== cumplidas)
                return;
            const x = i * cada;
            const y = x + cada - hueco;
            r.push([Qt.point(x, height), Qt.point(x + sesgo, 0), Qt.point(y + sesgo, 0), Qt.point(y, height), Qt.point(x, height)]);
        });
        return r;
    }

    preferredRendererType: Shape.CurveRenderer

    ShapePath {
        strokeColor: "transparent"
        fillColor: Tema.apagado

        PathMultiline {
            paths: piezas.trozos(false)
        }
    }
    ShapePath {
        strokeColor: "transparent"
        fillColor: Tema.acento2

        PathMultiline {
            paths: piezas.trozos(true)
        }
    }
}
