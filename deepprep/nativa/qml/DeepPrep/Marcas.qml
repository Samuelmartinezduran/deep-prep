import QtQuick
import QtQuick.Shapes
import DeepPrep

// Una barra hecha de marcas inclinadas, de 0 a 1: encendidas de `desde` a `valor`, apagadas las demás. La última se corta
// en su sitio exacto. Con mitad, la marca del 50 %, que siempre cae entre dos. Del revés, crece desde la derecha y se inclina
// hacia el otro lado.
Shape {
    id: barra

    property real desde: 0
    property real valor: 0
    property bool delReves: false
    property bool mitad: false
    property real paso: 9
    property real hueco: 3
    property color color: Tema.texto2
    property color apagado: Tema.apagado
    readonly property real sesgo: height * Tema.sesgo
    readonly property real util: Math.max(1, width - sesgo) // la base, sin lo que se va de lado
    readonly property int cuantas: 2 * Math.max(1, Math.round((util + hueco) / paso / 2)) // pares: el 50 % cae en un hueco
    readonly property real cada: (util + hueco) / cuantas

    function trozos(encendidos) {
        const a = Math.min(desde, valor) * util;
        const b = Math.max(desde, valor) * util;
        const r = [];
        const pon = (x, y) => {
            if (y - x > 1.2) // una esquirla de menos parece un fallo
                r.push([punto(x, height), punto(x + sesgo, 0), punto(y + sesgo, 0), punto(y, height), punto(x, height)]);
        };
        for (let i = 0; i < cuantas; i++) {
            const x = i * cada;
            const y = x + cada - hueco;
            if (encendidos) {
                pon(Math.max(x, a), Math.min(y, b));
            } else {
                pon(x, Math.min(y, a));
                pon(Math.max(x, b), y);
            }
        }
        return r;
    }
    function punto(x, y) {
        return Qt.point(delReves ? width - x : x, y);
    }

    implicitHeight: 20
    preferredRendererType: Shape.CurveRenderer

    ShapePath {
        strokeColor: "transparent"
        fillColor: barra.apagado

        PathMultiline {
            paths: barra.trozos(false)
        }
    }
    ShapePath {
        strokeColor: "transparent"
        fillColor: barra.color

        PathMultiline {
            paths: barra.trozos(true)
        }
    }
    ShapePath {
        strokeColor: barra.mitad ? Tema.texto3 : "transparent"
        strokeWidth: 1
        fillColor: "transparent"

        PathMultiline {
            readonly property real fuera: barra.height > 12 ? 5 : 2
            paths: [[barra.punto(barra.util / 2 - fuera * Tema.sesgo, barra.height + fuera), barra.punto(barra.util / 2 + barra.sesgo + fuera * Tema.sesgo, -fuera)]]
        }
    }
}
