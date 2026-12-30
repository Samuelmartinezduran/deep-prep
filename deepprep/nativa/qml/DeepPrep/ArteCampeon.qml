pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import DeepPrep

// «El corte»: el arte de un campeón a la derecha de una cabecera, cortado en diagonal. Con rival, los dos, uno a cada lado
// del corte. No se funde con nada: el borde limpio es lo que lo separa del texto, así que quien lo usa le deja su sitio.
Item {
    id: capa

    property string fuente
    property string rival: ""
    property color fondo: Tema.fondo
    property real fuerza: 0.85
    property real ancho: 640 // por arriba; por abajo sobresale un poco más hacia la izquierda
    property real subir: 0.1 // qué parte del arte se queda fuera por arriba: la cara suele ir en el primer tercio
    property bool entra: false // al llegar la imagen, entra 12 px de lado, una vez
    readonly property real sesgo: height * Tema.sesgo
    readonly property real total: Math.min(ancho, width - sesgo)
    readonly property var cortes: rival === "" ? [fuente] : [fuente, rival]
    readonly property real trozo: total / cortes.length

    visible: fuente !== "" && total > 120
    clip: true

    Repeater {
        model: capa.cortes

        Item {
            // Un paralelogramo: la caja se inclina, recorta, y la imagen de dentro se endereza.
            id: corte

            required property string modelData
            required property int index
            readonly property bool ultimo: index === capa.cortes.length - 1

            x: capa.width - capa.total - capa.sesgo + index * capa.trozo
            width: capa.trozo + (ultimo ? capa.sesgo : 0) // el último llega recto hasta el borde
            height: capa.height
            clip: true
            transform: Matrix4x4 {
                matrix: Qt.matrix4x4(1, -Tema.sesgo, 0, capa.sesgo, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
            }

            Rectangle {
                anchors.fill: parent
                color: Tema.panel2 // el hueco, mientras llega la imagen o sin red
            }
            Item {
                anchors.fill: parent
                transform: Matrix4x4 {
                    matrix: Qt.matrix4x4(1, Tema.sesgo, 0, -capa.sesgo, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
                }

                Image {
                    id: imagen

                    property real entrada: 0

                    // Centrada en lo que se ve del trozo y algo ampliada: muchos artes llevan los bordes oscuros.
                    x: (capa.trozo + capa.sesgo - width) / 2 + entrada
                    y: -height * capa.subir
                    width: Math.max((capa.trozo + capa.sesgo) * 1.16, capa.height / (1 - capa.subir) * 16 / 9)
                    height: width * 9 / 16
                    source: corte.modelData
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    smooth: true
                    mipmap: true
                    opacity: capa.fuerza
                    onStatusChanged: if (status === Image.Ready && capa.entra)
                        entrar.restart()

                    NumberAnimation {
                        id: entrar

                        target: imagen
                        property: "entrada"
                        from: corte.index === 0 ? -12 : 12
                        to: 0
                        duration: 180
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }
    }
    Shape {
        // Las diagonales, del color del fondo: separan los dos campeones y dejan el borde liso.
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: capa.fondo
            strokeWidth: capa.rival === "" ? 2 : 5
            fillColor: "transparent"

            PathMultiline {
                paths: capa.cortes.map((c, i) => {
                    const x = capa.width - capa.total - capa.sesgo + i * capa.trozo;
                    return [Qt.point(x - 2 * Tema.sesgo, capa.height + 2), Qt.point(x + capa.sesgo + 2 * Tema.sesgo, -2)];
                })
            }
        }
    }
}
