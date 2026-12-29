pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// La app abierta sin partida ni selección, cuando ya hay partidas tuyas: la última, tu objetivo, lo de hoy, las recientes
// y tus campeones (vistas.inicio). Todo lleva a su pestaña. Sin partidas todavía, sale la explicación (Espera.qml).
Column {
    id: inicio

    property var datos
    property var estado // lo mismo que recibe Espera: título, texto, teclas...
    readonly property bool estrecha: width < 1000
    readonly property real mitad: estrecha ? width : (width - 24) / 2
    readonly property var ultima: datos ? datos.ultima : null
    readonly property var meta: datos ? datos.objetivo : null
    readonly property var hoy: datos ? datos.hoy : null

    signal revision(string id)
    signal progreso
    signal campeon(string id)

    spacing: 24

    Item {
        // En qué está el cliente y, a la derecha, cómo sale el panel encima del juego.
        width: inicio.width
        height: cabecera.implicitHeight

        Column {
            id: cabecera

            width: parent.width - (ayuda.visible ? ayuda.width + 32 : 0)
            spacing: 4

            Text {
                width: parent.width
                text: inicio.estado ? inicio.estado.titulo : ""
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 28
                font.weight: Font.Bold
                font.letterSpacing: -0.56
                wrapMode: Text.Wrap
            }
            Text {
                width: parent.width
                text: inicio.estado ? inicio.estado.aviso || inicio.estado.texto : ""
                textFormat: Text.PlainText
                color: inicio.estado && inicio.estado.aviso ? Tema.texto : Tema.texto2
                font.family: Tema.sans
                font.pixelSize: 14
                wrapMode: Text.Wrap
            }
        }
        Row {
            id: ayuda

            visible: !!inicio.estado && inicio.estado.pasos && !inicio.estrecha
            anchors.right: parent.right
            y: 8
            spacing: 6

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "En partida, mantén"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
            Teclas {
                anchors.verticalCenter: parent.verticalCenter
                lista: inicio.estado ? inicio.estado.teclas : []
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "para ver el panel"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
    }
    Column {
        visible: !!inicio.estado && !!inicio.estado.sync
        width: inicio.width
        spacing: 8

        Text {
            text: inicio.estado && inicio.estado.sync ? inicio.estado.sync.txt + inicio.estado.sync.num : ""
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 12
        }
        Progreso {
            width: parent.width
            valor: inicio.estado && inicio.estado.sync ? inicio.estado.sync.ancho : 0
        }
    }
    Grid {
        width: inicio.width
        columns: inicio.estrecha ? 1 : 2
        columnSpacing: 24
        rowSpacing: 24

        Rectangle {
            // La última partida, con el arte de su campeón a todo el ancho.
            id: cajaUltima

            visible: !!inicio.ultima
            width: inicio.mitad
            height: Math.max(184, inicio.estrecha ? 0 : cajaMeta.implicitHeight)
            color: Tema.panel
            border.color: zonaUltima.containsMouse ? Tema.linea3 : Tema.linea
            radius: Tema.radio

            ArteCampeon {
                x: 1
                y: 1
                width: parent.width - 2
                height: parent.height - 2
                fuente: inicio.ultima ? inicio.ultima.arte : ""
                fuerza: 0.8
                subir: 0.08
                ancho: 560
            }
            Text {
                x: 20
                y: 18
                text: "Tu última partida"
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 16
                font.weight: Font.Bold
            }
            Column {
                x: 20
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 18
                width: parent.width - 40
                spacing: 4

                Text {
                    width: parent.width - 150
                    text: inicio.ultima ? inicio.ultima.campeon : ""
                    color: Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 32
                    font.weight: Font.Bold
                    font.letterSpacing: -0.8
                    elide: Text.ElideRight
                }
                Row {
                    spacing: 12

                    Text {
                        text: inicio.ultima ? inicio.ultima.gana ? "Victoria" : "Derrota" : ""
                        color: inicio.ultima && inicio.ultima.gana ? Tema.bien : Tema.mal
                        font.family: Tema.sans
                        font.pixelSize: 16
                        font.weight: Font.Bold
                    }
                    Text {
                        text: inicio.ultima ? inicio.ultima.kda : ""
                        color: Tema.texto
                        font.family: Tema.mono
                        font.pixelSize: 16
                    }
                    Text {
                        visible: !!inicio.ultima && !!inicio.ultima.lp
                        text: visible ? inicio.ultima.lp.txt : ""
                        color: visible ? Tema.tono(inicio.ultima.lp.tono) : Tema.texto
                        font.family: Tema.mono
                        font.pixelSize: 16
                    }
                }
                Text {
                    text: inicio.ultima ? inicio.ultima.linea2 : ""
                    color: Tema.texto2
                    font.family: Tema.sans
                    font.pixelSize: 13
                }
            }
            MouseArea {
                id: zonaUltima

                anchors.fill: parent
                hoverEnabled: true
                onClicked: inicio.revision(inicio.ultima.id)
            }
            Boton {
                id: ver

                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 20
                texto: "Ver la revisión"
                onPulsar: inicio.revision(inicio.ultima.id)
            }
        }
        Caja {
            id: cajaMeta

            width: inicio.ultima ? inicio.mitad : inicio.width
            height: Math.max(implicitHeight, inicio.ultima && !inicio.estrecha ? cajaUltima.height : 0)
            titulo: inicio.meta && inicio.meta.conseguido ? "Objetivo conseguido" : "Tu objetivo"
            sub: inicio.meta ? inicio.meta.pos : ""

            Item {
                width: cajaMeta.anchoDentro
                height: Math.max(textoMeta.implicitHeight, cajaMeta.height - 80)

                Column {
                    id: textoMeta

                    width: parent.width
                    spacing: 12

                    Text {
                        width: parent.width
                        text: inicio.meta ? inicio.meta.titulo : "Aún no tienes ninguno"
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 22
                        font.letterSpacing: -0.4
                        font.weight: Font.Bold
                        wrapMode: Text.Wrap
                    }
                    Row {
                        visible: !!inicio.meta && inicio.meta.partidas.length > 0
                        spacing: 4

                        Repeater {
                            model: inicio.meta ? inicio.meta.partidas : []

                            Rectangle {
                                required property bool modelData

                                width: 22
                                height: 22
                                radius: 2
                                color: modelData ? Tema.bien : "transparent"
                                border.color: modelData ? Tema.bien : Tema.linea3
                            }
                        }
                    }
                    Text {
                        width: parent.width - irProgreso.width - 16
                        text: inicio.meta ? inicio.meta.texto : "Elige algo de lo que se repite en tu contra y la app cuenta en cuántas partidas lo cumples."
                        color: Tema.texto2
                        font.family: Tema.sans
                        font.pixelSize: 13
                        wrapMode: Text.Wrap
                    }
                }
                Boton {
                    id: irProgreso

                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    texto: "Tu progreso"
                    onPulsar: inicio.progreso()
                }
            }
        }
        Caja {
            id: cajaRecientes

            visible: !!inicio.datos && inicio.datos.recientes.length > 0
            width: inicio.mitad
            titulo: "Últimas partidas"
            sub: inicio.hoy ? `hoy, ${inicio.hoy.v}V ${inicio.hoy.d}D` + (inicio.hoy.lp ? ` · ${inicio.hoy.lp.txt}` : "") : ""

            Repeater {
                model: inicio.datos ? inicio.datos.recientes : []

                Rectangle {
                    id: partida

                    required property var modelData

                    width: cajaRecientes.anchoDentro
                    height: 44
                    color: zonaPartida.containsMouse ? Tema.hover : "transparent"

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                    Retrato {
                        anchors.verticalCenter: parent.verticalCenter
                        tam: 28
                        fuente: partida.modelData.retrato
                    }
                    Text {
                        x: 40
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        text: partida.modelData.gana ? "V" : "D"
                        color: partida.modelData.gana ? Tema.bien : Tema.mal
                        font.family: Tema.mono
                        font.pixelSize: 13
                        font.weight: Font.Bold
                    }
                    Text {
                        x: 64
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 64 - 70 - 60 - 150
                        text: partida.modelData.campeon
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    Text {
                        x: parent.width - 70 - 60 - 150
                        anchors.verticalCenter: parent.verticalCenter
                        width: 70
                        horizontalAlignment: Text.AlignRight
                        text: partida.modelData.kda
                        color: Tema.texto2
                        font.family: Tema.mono
                        font.pixelSize: 13
                    }
                    Text {
                        x: parent.width - 60 - 150
                        anchors.verticalCenter: parent.verticalCenter
                        width: 60
                        horizontalAlignment: Text.AlignRight
                        text: partida.modelData.lp ? partida.modelData.lp.txt : ""
                        color: partida.modelData.lp ? Tema.tono(partida.modelData.lp.tono) : Tema.texto3
                        font.family: Tema.mono
                        font.pixelSize: 13
                    }
                    Text {
                        x: parent.width - 142
                        anchors.verticalCenter: parent.verticalCenter
                        width: 134
                        horizontalAlignment: Text.AlignRight
                        text: partida.modelData.linea2.split(" · ")[0] // sin la duración, que no cabe
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                    MouseArea {
                        id: zonaPartida

                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: inicio.revision(partida.modelData.id)
                    }
                }
            }
        }
        Caja {
            id: cajaPool

            visible: !!inicio.datos && inicio.datos.pool.length > 0
            width: inicio.mitad
            titulo: "Tus campeones"
            sub: "esta temporada · al pulsar, sus rivales"

            Repeater {
                model: inicio.datos ? inicio.datos.pool : []

                Rectangle {
                    id: mio

                    required property var modelData

                    width: cajaPool.anchoDentro
                    height: 44
                    color: zonaMio.containsMouse ? Tema.hover : "transparent"

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                    Retrato {
                        anchors.verticalCenter: parent.verticalCenter
                        tam: 28
                        fuente: mio.modelData.retrato
                    }
                    Text {
                        x: 40
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 40 - 300
                        text: mio.modelData.nombre
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    Text {
                        x: parent.width - 300
                        anchors.verticalCenter: parent.verticalCenter
                        width: 150
                        horizontalAlignment: Text.AlignRight
                        text: mio.modelData.sub
                        color: Tema.texto2
                        font.family: Tema.sans
                        font.pixelSize: 13
                    }
                    BarraWr {
                        x: parent.width - 126
                        anchors.verticalCenter: parent.verticalCenter
                        width: 64
                        datos: mio.modelData.wr.barra
                    }
                    Text {
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: mio.modelData.wr.txt
                        color: mio.modelData.wr.tono === "" ? Tema.texto : Tema.tono(mio.modelData.wr.tono)
                        font.family: Tema.mono
                        font.pixelSize: 14
                    }
                    MouseArea {
                        id: zonaMio

                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: inicio.campeon(mio.modelData.id)
                    }
                }
            }
        }
    }
}
