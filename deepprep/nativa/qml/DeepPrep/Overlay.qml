pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import DeepPrep

// La ventana encima del juego (vistas.overlay): lo justo para leerlo en dos segundos. Cuándo sale lo decide
// overlay.Controlador (las normas de Riot); ventanas.py la enseña y la esconde. En partida, la app ya ha quitado lo
// que Riot no deja enseñar.
// Sin foco, transparente al ratón y siempre encima: el juego sigue recibiendo todo. En la demo (previa), una ventana
// normal para verla sin juego.
Window {
    id: ov

    readonly property var d: puente.overlay
    readonly property bool conLados: !basico && !!d && !!d.lados // ir a top o a bot: ocupa el sitio del duelo
    readonly property bool conDuelo: !basico && !!d && !!d.duelo
    readonly property bool tres: conLados || conDuelo // tres cajas abajo en vez de dos
    readonly property bool basico: !!d && !!d.basico // fuera de la Grieta: ni jungla ni rival de línea

    // En una pantalla pequeña (o con mucha escala de Windows) la ventana es menor: se encoge todo, sin cortar nada.
    readonly property real escala: Math.min(1, width / 1180, height / 640)
    // Fuera de la Grieta puede haber más de cinco por lado (Arena): las filas se estrechan y lo de abajo cede sitio.
    readonly property int jugadores: Math.max(5, d && d.aliado ? d.aliado.length : 0, d && d.rival ? d.rival.length : 0)
    readonly property real altoFila: jugadores === 5 ? 54 : Math.min(54, Math.floor(436 / jugadores))
    readonly property real altoEquipo: 30 + jugadores * altoFila

    width: 1180
    height: 640
    visible: false
    title: "Deep Prep · overlay"
    color: Tema.fondo
    flags: overlayPrevia ? Qt.Window : Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    component FilaOv: Item {
        id: fila

        property var datos
        readonly property bool baja: height < 40 // una sola línea

        height: ov.altoFila

        Rectangle {
            anchors.fill: parent
            visible: !!fila.datos && fila.datos.soy_yo
            color: Tema.yo

            Rectangle {
                width: 2
                height: parent.height
                color: Tema.acento
            }
        }
        Rol {
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            tam: 14
            nombre: fila.datos ? fila.datos.rol.icono : ""
        }
        Retrato {
            x: 40
            anchors.verticalCenter: parent.verticalCenter
            tam: Math.min(36, fila.height - 6)
            fuente: fila.datos ? fila.datos.retrato : ""
        }
        Column {
            x: 88
            anchors.verticalCenter: parent.verticalCenter
            width: (fila.width - 88 - 64 - 24) * 0.55

            Row {
                // El campeón manda: es a quien ves en el juego y de quien hablan las cajas de abajo.
                width: parent.width
                spacing: 8

                Text {
                    id: campeonOv

                    text: fila.datos ? fila.datos.campeon : ""
                    color: fila.datos && fila.datos.soy_yo ? Tema.acento : Tema.texto
                    font.family: Tema.sans
                    font.pixelSize: 15
                    font.weight: Font.Bold
                }
                Text {
                    anchors.baseline: campeonOv.baseline
                    width: parent.width - campeonOv.width - 8
                    text: fila.datos ? fila.datos.nombre : ""
                    textFormat: Text.PlainText
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }
            Etiquetas {
                visible: !fila.baja && !!fila.datos && fila.datos.etiquetas.length > 0
                width: parent.width
                spacing: 12
                tamLetra: 12
                lista: fila.datos ? fila.datos.etiquetas : []
            }
        }
        Rango {
            x: 88 + (fila.width - 88 - 64 - 24) * 0.55 + 12
            anchors.verticalCenter: parent.verticalCenter
            width: (fila.width - 88 - 64 - 24) * 0.45
            tamIcono: 22
            unaLinea: fila.baja
            datos: fila.datos ? fila.datos.rango : null
        }
        Column {
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter

            Text {
                anchors.right: parent.right
                text: !fila.datos ? "" : fila.datos.wr.cargando ? "…" : fila.datos.wr.txt
                color: fila.datos && !fila.datos.wr.cargando ? (fila.datos.wr.tono === "bien" ? Tema.favor : fila.datos.wr.tono === "mal" ? Tema.contra : Tema.texto) : Tema.texto3
                font.family: Tema.mono
                font.pixelSize: 14
            }
            Text {
                visible: !fila.baja && !!fila.datos && !fila.datos.wr.cargando
                anchors.right: parent.right
                text: fila.datos && !fila.datos.wr.cargando ? fila.datos.wr.linea2 : ""
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
    }
    component EquipoOv: Rectangle {
        id: equipo

        property string nombre
        property color marca
        property var filas: []

        height: ov.altoEquipo
        color: Tema.panel
        border.color: Tema.linea
        radius: Tema.radio
        clip: true

        Row {
            x: 12
            y: 9
            spacing: 8

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 8
                height: 8
                radius: 1
                color: equipo.marca
            }
            Etiqueta {
                text: equipo.nombre
                color: Tema.texto2
            }
        }
        Column {
            y: 30
            width: parent.width

            Repeater {
                model: equipo.filas

                Item {
                    id: f

                    required property var modelData
                    required property int index

                    width: equipo.width
                    height: ov.altoFila

                    FilaOv {
                        width: parent.width
                        datos: f.modelData
                    }
                    Rectangle {
                        visible: f.index > 0
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                }
            }
        }
    }

    Rectangle {
        // Al tamaño de la ventana (no de su contentItem, que escondida mide 0). Opaca: la opacidad de Qt la funde con
        // el juego entera.
        width: ov.width / ov.escala
        height: ov.height / ov.escala
        scale: ov.escala
        transformOrigin: Item.TopLeft
        color: Tema.fondo
        border.color: Tema.linea2

        Row {
            // Esperando la partida.
            visible: !ov.d || ov.d.esperando
            x: 16
            y: 14
            spacing: 12

            Logo {
                anchors.verticalCenter: parent.verticalCenter
                tam: 18
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "Deep Prep"
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 14
                font.weight: Font.Bold
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "Esperando la partida…"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
        Column {
            visible: !!ov.d && !ov.d.esperando
            x: 16
            y: 12
            width: parent.width - 32
            height: parent.height - 24
            spacing: 12

            Item {
                width: parent.width
                height: 24

                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 12

                    Logo {
                        anchors.verticalCenter: parent.verticalCenter
                        tam: 18
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: ov.d ? ov.d.titulo || "" : ""
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 14
                        font.weight: Font.Bold
                    }
                    Etiqueta {
                        anchors.verticalCenter: parent.verticalCenter
                        text: ov.d ? ov.d.cola || "" : ""
                    }
                }
                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 12

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: ov.d ? ov.d.atajo || "" : ""
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 12
                    }
                    Teclas {
                        anchors.verticalCenter: parent.verticalCenter
                        lista: ov.d && ov.d.teclas ? ov.d.teclas : []
                    }
                    Reloj {
                        anchors.verticalCenter: parent.verticalCenter
                        raya: false
                        font.pixelSize: 16
                    }
                }
            }
            Row {
                width: parent.width
                spacing: 12

                EquipoOv {
                    width: (parent.width - 12) / 2
                    nombre: "Tu equipo"
                    marca: Tema.aliado
                    filas: ov.d && ov.d.aliado ? ov.d.aliado : []
                }
                EquipoOv {
                    width: (parent.width - 12) / 2
                    nombre: "Rival"
                    marca: Tema.rival
                    filas: ov.d && ov.d.rival ? ov.d.rival : []
                }
            }
            Row {
                id: pie

                readonly property real alto: parent.height - 24 - 12 - ov.altoEquipo - 12

                width: parent.width
                height: alto
                spacing: 12

                Caja {
                    id: destacado

                    readonly property var dd: ov.d ? ov.d.destacado : null
                    // Antes de empezar hay más que decir (el plan): más pequeña, para que quepa.
                    readonly property int letra: dd && dd.notas.length + dd.plan.length + dd.avisos.length > 3 ? 13 : 15

                    width: ov.basico ? pie.width : (pie.width - (ov.tres ? 24 : 12)) * (ov.conLados ? 0.84 / 3 : ov.conDuelo ? 1 / 3 : 1 / 2.35)
                    height: pie.alto
                    cerrada: true
                    clip: true
                    titulo: dd ? dd.titulo : ""

                    Repeater {
                        model: destacado.dd ? destacado.dd.notas : []

                        Text {
                            required property var modelData

                            // Lo que no cabe entero no sale; una nota larguísima, hasta donde llegue.
                            opacity: y + height - bottomPadding <= destacado.altoDentro ? 1 : 0
                            maximumLineCount: Math.max(1, Math.floor(destacado.altoDentro / (font.pixelSize * 1.35)))
                            elide: Text.ElideRight
                            width: destacado.anchoDentro
                            bottomPadding: 6
                            textFormat: Text.StyledText
                            text: `<b><font color="${modelData.rival ? Tema.rival : Tema.aliado}">${modelData.campeon.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</font></b> ` + modelData.texto.replace(/&/g, "&amp;").replace(/</g, "&lt;")
                            color: Tema.texto
                            font.family: Tema.sans
                            font.pixelSize: destacado.letra
                            wrapMode: Text.Wrap
                        }
                    }
                    Lista {
                        tope: destacado.altoDentro - y
                        visible: !!destacado.dd && destacado.dd.plan.length > 0
                        width: destacado.anchoDentro
                        marca: "numero"
                        tamLetra: destacado.letra
                        elementos: destacado.dd ? destacado.dd.plan : []
                    }
                    Lista {
                        tope: destacado.altoDentro - y
                        width: destacado.anchoDentro
                        tamLetra: destacado.letra
                        elementos: destacado.dd ? destacado.dd.avisos : []
                    }
                    Text {
                        visible: !!destacado.dd && destacado.dd.notas.length + destacado.dd.plan.length + destacado.dd.avisos.length === 0
                        text: "Nada que destacar."
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: destacado.letra
                    }
                }
                Caja {
                    visible: !ov.basico
                    width: (pie.width - (ov.tres ? 24 : 12)) * (ov.conLados ? 1.02 / 3 : ov.conDuelo ? 1.1 / 3 : 1.35 / 2.35)
                    height: pie.alto
                    cerrada: true
                    clip: true
                    titulo: ov.d && ov.d.jungla ? ov.d.jungla.titulo : "Jungla rival"
                    sub: ov.d && ov.d.jungla ? ov.d.jungla.sub : ""

                    Text {
                        visible: !ov.d || !ov.d.jungla
                        text: "Sin datos."
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 13
                    }
                    Tarjetas {
                        visible: !!ov.d && !!ov.d.jungla
                        width: parent.width
                        compacto: true
                        columns: ov.tres ? 2 : 3
                        lista: ov.d && ov.d.jungla ? ov.d.jungla.tarjetas : []
                    }
                }
                CajaLados {
                    visible: ov.conLados
                    width: (pie.width - 24) * 1.14 / 3
                    height: pie.alto
                    clip: true
                    compacto: true
                    datos: ov.d ? ov.d.lados : null
                }
                CajaDuelo {
                    visible: ov.conDuelo
                    width: (pie.width - 24) * 0.9 / 3
                    height: pie.alto
                    clip: true
                    compacto: true
                    datos: ov.d ? ov.d.duelo : null
                }
            }
        }
    }
}
