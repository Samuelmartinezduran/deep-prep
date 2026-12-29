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
    readonly property real mitad: estrecha ? width : (width - 48) / 2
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
    Rectangle {
        // La última partida, con el arte de su campeón cortado en diagonal. Toda ella lleva a la revisión.
        id: cajaUltima

        visible: !!inicio.ultima
        width: inicio.width
        height: 240
        color: zonaUltima.containsMouse ? Tema.panel : "transparent"

        ArteCampeon {
            anchors.fill: parent
            anchors.topMargin: 1
            fuente: inicio.ultima ? inicio.ultima.arte : ""
            ancho: Math.min(760, inicio.width * (inicio.estrecha ? 0.5 : 0.56))
        }
        Rectangle {
            width: parent.width
            height: 1
            color: Tema.linea2
        }
        MouseArea {
            id: zonaUltima

            anchors.fill: parent
            hoverEnabled: true
            onClicked: inicio.revision(inicio.ultima.id)
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width * 0.42
            spacing: 6

            Text {
                text: "Tu última partida"
                color: Tema.texto2
                font.family: Tema.sans
                font.pixelSize: 14
                font.weight: Font.Medium
            }
            Text {
                width: parent.width
                text: inicio.ultima ? inicio.ultima.campeon : ""
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: inicio.estrecha ? 40 : 60
                font.weight: Font.Bold
                font.letterSpacing: inicio.estrecha ? -1.4 : -2.1
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 26
            }
            Row {
                spacing: 14

                Text {
                    text: inicio.ultima ? inicio.ultima.gana ? "Victoria" : "Derrota" : ""
                    color: inicio.ultima && inicio.ultima.gana ? Tema.bien : Tema.mal
                    font.family: Tema.sans
                    font.pixelSize: 17
                    font.weight: Font.Bold
                }
                Text {
                    text: inicio.ultima ? inicio.ultima.kda : ""
                    color: Tema.texto
                    font.family: Tema.mono
                    font.pixelSize: 17
                }
                Text {
                    visible: !!inicio.ultima && !!inicio.ultima.lp
                    text: visible ? inicio.ultima.lp.txt : ""
                    color: visible ? Tema.tono(inicio.ultima.lp.tono) : Tema.texto
                    font.family: Tema.mono
                    font.pixelSize: 17
                }
            }
            Text {
                text: inicio.ultima ? inicio.ultima.linea2 : ""
                color: Tema.texto2
                font.family: Tema.sans
                font.pixelSize: 13
            }
            Item {
                width: 1
                height: 4
            }
            Boton {
                texto: "Ver la revisión"
                onPulsar: inicio.revision(inicio.ultima.id)
            }
        }
    }
    Grid {
        width: inicio.width
        columns: inicio.estrecha ? 1 : 2
        columnSpacing: 48
        rowSpacing: 24

        Column {
            width: inicio.mitad
            spacing: 24

            Caja {
                id: cajaMeta

                width: parent.width
                titulo: inicio.meta && inicio.meta.conseguido ? "Objetivo conseguido" : "Tu objetivo"
                sub: inicio.meta ? inicio.meta.pos : ""

                Column {
                    width: cajaMeta.anchoDentro
                    spacing: 16

                    Text {
                        width: parent.width
                        text: inicio.meta ? inicio.meta.titulo : "Aún no tienes ninguno"
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 24
                        font.letterSpacing: -0.5
                        font.weight: Font.Bold
                        wrapMode: Text.Wrap
                    }
                    Piezas {
                        visible: !!inicio.meta && inicio.meta.partidas.length > 0
                        width: parent.width
                        height: 56
                        partidas: inicio.meta ? inicio.meta.partidas : []
                    }
                    Item {
                        width: parent.width
                        height: Math.max(textoMeta.implicitHeight, irProgreso.height)

                        Text {
                            id: textoMeta

                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - irProgreso.width - 24
                            text: inicio.meta ? inicio.meta.texto : "Elige algo de lo que se repite en tu contra y la app cuenta en cuántas partidas lo cumples."
                            color: Tema.texto2
                            font.family: Tema.sans
                            font.pixelSize: 13
                            wrapMode: Text.Wrap
                        }
                        Boton {
                            id: irProgreso

                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            texto: "Tu progreso"
                            onPulsar: inicio.progreso()
                        }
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
