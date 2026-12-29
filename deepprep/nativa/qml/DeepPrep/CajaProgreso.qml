pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Tu progreso en una posición: el objetivo que te has puesto y lo que se repite frente a tu rival (vistas.progreso).
Caja {
    id: caja

    property var datos
    property string pos: ""
    readonly property var actual: {
        const ps = datos ? datos.posiciones : [];
        return ps.find(p => p.id === pos) || ps[0] || null;
    }
    readonly property var meta: datos ? datos.objetivo : null
    readonly property int anchoCifra: 84
    readonly property int anchoBarras: 128
    readonly property bool hayCambio: !!actual && actual.grupos.some(g => g.filas.some(f => f.cambio !== ""))
    readonly property int anchoCambio: hayCambio ? 148 : 0
    readonly property int anchoBoton: 176

    signal objetivo(string pos, string id)

    titulo: "Tu progreso"
    sub: actual ? actual.sub : ""

    Text {
        visible: text !== ""
        width: caja.anchoDentro
        text: caja.datos ? caja.datos.falta : ""
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Rectangle {
        // El objetivo: uno solo, con las partidas que llevas desde que te lo pusiste.
        visible: !!caja.meta
        width: caja.anchoDentro
        height: visible ? cuerpoMeta.height + 32 : 0
        color: Tema.fondo
        border.color: Tema.linea2
        radius: Tema.radio

        Column {
            id: cuerpoMeta

            x: 16
            y: 16
            width: parent.width - 32 - dejar.width - 16
            spacing: 8

            Etiqueta {
                text: caja.meta ? `${caja.meta.conseguido ? "Objetivo conseguido" : "Tu objetivo"} · ${caja.meta.pos}` : ""
                color: caja.meta && caja.meta.conseguido ? Tema.bien : Tema.acento
            }
            Text {
                width: parent.width
                text: caja.meta ? caja.meta.titulo : ""
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 18
                font.weight: Font.Bold
                wrapMode: Text.Wrap
            }
            Row {
                visible: !!caja.meta && caja.meta.partidas.length > 0
                spacing: 4

                Repeater {
                    model: caja.meta ? caja.meta.partidas : []

                    Rectangle {
                        required property bool modelData

                        width: 14
                        height: 14
                        radius: 2
                        color: modelData ? Tema.bien : "transparent"
                        border.color: modelData ? Tema.bien : Tema.linea3
                    }
                }
            }
            Text {
                width: parent.width
                text: caja.meta ? caja.meta.texto : ""
                color: Tema.texto2
                font.family: Tema.sans
                font.pixelSize: 13
                wrapMode: Text.Wrap
            }
        }
        Boton {
            id: dejar

            anchors.right: parent.right
            anchors.rightMargin: 16
            y: 16
            pequeno: true
            texto: "Dejarlo"
            onPulsar: caja.objetivo("", "")
        }
    }
    Item {
        visible: !!caja.meta
        width: 1
        height: 20
    }
    Selector {
        visible: !!caja.datos && caja.datos.posiciones.length > 1
        opciones: caja.datos ? caja.datos.posiciones.map(p => ({
                    id: p.id,
                    txt: p.txt
                })) : []
        actual: caja.actual ? caja.actual.id : ""
        onElegir: id => caja.pos = id
    }
    Repeater {
        model: caja.actual ? caja.actual.grupos : []

        Column {
            id: grupo

            required property var modelData
            required property int index
            readonly property real anchoNombre: width - 2 * caja.anchoCifra - caja.anchoBarras - caja.anchoCambio - caja.anchoBoton - 32

            width: caja.anchoDentro
            topPadding: 20

            Row {
                height: 26

                Text {
                    width: grupo.anchoNombre
                    text: grupo.modelData.titulo
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 14
                    font.weight: Font.Bold
                }
                Repeater {
                    // Las cabeceras, solo en el primer grupo: las columnas son las mismas en los dos.
                    model: grupo.index === 0 ? ["Tú", "Tu rival"] : []

                    Etiqueta {
                        required property string modelData

                        width: caja.anchoCifra
                        horizontalAlignment: Text.AlignRight
                        text: modelData
                    }
                }
                Item {
                    visible: grupo.index === 0
                    width: 32
                    height: 1
                }
                Etiqueta {
                    visible: grupo.index === 0
                    width: caja.anchoBarras
                    text: "Evolución"
                }
                Etiqueta {
                    visible: grupo.index === 0 && caja.hayCambio
                    width: caja.anchoCambio
                    text: "Últimas 20"
                }
            }
            Repeater {
                model: grupo.modelData.filas

                Rectangle {
                    id: fila

                    required property var modelData
                    readonly property bool esObjetivo: !!caja.meta && !!caja.actual && caja.meta.id === modelData.id && caja.meta.de === caja.actual.id

                    width: grupo.width
                    height: 41
                    color: zona.hovered ? Tema.hover : "transparent"

                    HoverHandler {
                        id: zona
                    }
                    Rectangle {
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                    Row {
                        height: fila.height

                        Text {
                            width: grupo.anchoNombre
                            height: fila.height
                            verticalAlignment: Text.AlignVCenter
                            text: fila.modelData.nombre
                            color: Tema.texto2
                            font.family: Tema.sans
                            font.pixelSize: 14
                            elide: Text.ElideRight
                        }
                        Text {
                            width: caja.anchoCifra
                            height: fila.height
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: Text.AlignRight
                            text: fila.modelData.tu
                            color: Tema.tono(fila.modelData.tono)
                            font.family: Tema.mono
                            font.pixelSize: 14
                        }
                        Text {
                            width: caja.anchoCifra
                            height: fila.height
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: Text.AlignRight
                            text: fila.modelData.rival
                            color: Tema.texto2
                            font.family: Tema.mono
                            font.pixelSize: 14
                        }
                        Item {
                            width: 32
                            height: 1
                        }
                        Item {
                            // Cada barra, un tramo de partidas: hacia arriba, mejor que tu rival; hacia abajo, peor.
                            width: caja.anchoBarras
                            height: fila.height

                            Rectangle {
                                y: 20
                                width: 100
                                height: 1
                                color: Tema.linea3
                            }
                            Repeater {
                                model: fila.modelData.bloques

                                Rectangle {
                                    required property real modelData
                                    required property int index

                                    x: index * 13
                                    y: modelData > 0 ? 20 - height : 21
                                    width: 9
                                    height: Math.max(1, Math.abs(modelData) * 14)
                                    color: Tema.texto3
                                }
                            }
                            Tip {
                                texto: fila.modelData.tip
                                texto2: "Hacia arriba, mejor que tu rival; hacia abajo, peor"
                            }
                        }
                        Text {
                            width: caja.anchoCambio
                            height: fila.height
                            verticalAlignment: Text.AlignVCenter
                            text: fila.modelData.cambio
                            color: Tema.tono(fila.modelData.tono_cambio)
                            font.family: Tema.sans
                            font.pixelSize: 13
                        }
                    }
                    Text {
                        visible: fila.esObjetivo
                        anchors.right: parent.right
                        height: fila.height
                        verticalAlignment: Text.AlignVCenter
                        text: "Es tu objetivo"
                        color: Tema.acento
                        font.family: Tema.sans
                        font.pixelSize: 13
                    }
                    Boton {
                        visible: grupo.modelData.id === "contra" && !fila.esObjetivo
                        anchors.right: parent.right
                        y: 7
                        pequeno: true
                        texto: "Usar como objetivo"
                        onPulsar: caja.objetivo(caja.actual.id, fila.modelData.id)
                    }
                }
            }
        }
    }
    Text {
        width: caja.anchoDentro
        visible: !!caja.actual
        topPadding: 20
        text: caja.actual ? [caja.actual.nada, caja.actual.objetivos, "Algo se repite si pasa en tus partidas antiguas y en las recientes, ganando y perdiendo. Dice qué haces distinto, no que pierdas por eso."].filter(t => t !== "").join(" ") : ""
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 12
        lineHeight: 1.4
        wrapMode: Text.Wrap
    }
}
