pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// La revisión de una partida: cabecera, cifras, el gráfico de la partida y tus muertes.
Rectangle {
    id: detalle

    property var r
    property string error: "" // no se ha podido abrir

    component Titulo: Row {
        id: titulo

        property alias texto: rotulo.text
        property string cuenta: ""

        topPadding: 36
        bottomPadding: 14
        spacing: 8

        Text {
            id: rotulo

            anchors.verticalCenter: parent.verticalCenter
            color: Tema.texto
            font.family: Tema.sans
            font.pixelSize: 20
            font.letterSpacing: -0.3
            font.weight: Font.Bold
        }
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            visible: parent.cuenta !== ""
            width: cuentaTxt.width + 12
            height: cuentaTxt.height + 2
            radius: 2
            color: "transparent"
            border.color: Tema.linea2

            Etiqueta {
                id: cuentaTxt

                anchors.centerIn: parent
                text: titulo.cuenta
                textFormat: Text.PlainText
                color: Tema.texto
            }
        }
    }

    implicitHeight: r ? col.height : vacio.height
    color: "transparent"

    Text {
        id: vacio

        visible: !detalle.r
        width: detalle.width
        text: detalle.error || "Elige una partida de la lista."
        wrapMode: Text.Wrap
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
    }
    Column {
        id: col

        width: detalle.width
        visible: !!detalle.r

        Item {
            // Cabecera: el campeón, el resultado, cuándo y en qué liga, con su arte cortado en diagonal.
            width: parent.width
            height: 176

            ArteCampeon {
                anchors.fill: parent
                fuente: detalle.r ? detalle.r.arte : ""
                ancho: Math.min(620, parent.width - Math.max(cabecera.implicitWidth, 300) - 32 - 2 * sesgo)
            }
            Column {
                id: cabecera

                anchors.verticalCenter: parent.verticalCenter
                spacing: 8

                Row {
                    spacing: 16

                    Text {
                        id: campeon

                        text: detalle.r ? detalle.r.campeon : ""
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 44
                        font.weight: Font.Bold
                        font.letterSpacing: -1.4
                    }
                    Text {
                        anchors.baseline: campeon.baseline
                        text: detalle.r ? detalle.r.resultado : ""
                        color: detalle.r && detalle.r.gana ? Tema.favor : Tema.contra
                        font.family: Tema.sans
                        font.pixelSize: 24
                        font.weight: Font.Bold
                        font.letterSpacing: -0.48
                    }
                    Text {
                        anchors.baseline: campeon.baseline
                        text: detalle.r ? detalle.r.duracion : ""
                        color: Tema.texto2
                        font.family: Tema.mono
                        font.pixelSize: 24
                        font.letterSpacing: -0.48
                    }
                }
                Row {
                    Etiqueta {
                        text: detalle.r ? detalle.r.cabecera + (detalle.r.lp.txt ? " · " : "") : ""
                        font.pixelSize: 13
                    }
                    Etiqueta {
                        text: detalle.r ? detalle.r.lp.txt : ""
                        color: detalle.r ? Tema.tono(detalle.r.lp.tono) : Tema.texto3
                        font.pixelSize: 13
                    }
                }
                Row {
                    spacing: 8
                    topPadding: 4

                    Boton {
                        // La partida entera, en el reproductor de la app.
                        visible: detalle.r ? detalle.r.video !== "" : false
                        primario: true
                        texto: "Ver la partida"
                        icono: "play"
                        onPulsar: detalle.Window.window.verVideo(detalle.r.video, -1)
                    }
                    Boton {
                        id: grabacion

                        visible: detalle.r ? detalle.r.grabacion : false
                        texto: "Abrir la carpeta"
                        icono: "carpeta"
                        onPulsar: puente.llamar("carpeta", [detalle.r.id], r => {
                            if (!r.ok)
                                grabacion.texto = r.error;
                        })
                    }
                }
            }
        }
        Item {
            // Las cifras de la partida.
            width: parent.width
            height: 104

            Rectangle {
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Rectangle {
                y: parent.height - 1
                width: parent.width
                height: 1
                color: Tema.linea
            }
            Row {
                anchors.fill: parent

                Repeater {
                    model: detalle.r ? detalle.r.metricas : []

                    Item {
                        id: metrica

                        required property var modelData
                        required property int index

                        width: col.width / 5
                        height: 104

                        Rectangle {
                            visible: metrica.index > 0
                            width: 1
                            height: parent.height
                            color: Tema.linea
                        }
                        Column {
                            x: metrica.index > 0 ? 20 : 0
                            y: 16
                            spacing: 6

                            Etiqueta {
                                text: metrica.modelData.que
                            }
                            Row {
                                Repeater {
                                    // KDA con las barras más suaves; el resto, una cifra.
                                    model: metrica.modelData.kda ? metrica.modelData.kda : [metrica.modelData.v]

                                    Row {
                                        id: cifra

                                        required property string modelData
                                        required property int index

                                        Text {
                                            visible: cifra.index > 0
                                            text: " / "
                                            color: Tema.texto3
                                            font.family: Tema.mono
                                            font.pixelSize: 24
                                            font.letterSpacing: -0.48
                                        }
                                        Text {
                                            text: cifra.modelData
                                            color: Tema.texto
                                            font.family: Tema.mono
                                            font.pixelSize: 24
                                            font.letterSpacing: -0.48
                                        }
                                    }
                                }
                            }
                            Text {
                                visible: !!metrica.modelData.sub
                                text: metrica.modelData.sub || ""
                                color: Tema.texto3
                                font.family: Tema.sans
                                font.pixelSize: 12
                            }
                        }
                    }
                }
            }
        }
        Item {
            width: 1
            height: 32
        }
        Text {
            // La frase, en grande: el minuto va en violeta y es la raya del gráfico.
            visible: !!detalle.r && detalle.r.resumen !== ""
            width: parent.width
            bottomPadding: 6
            text: detalle.r ? detalle.r.resumen.replace(`minuto ${detalle.r.corte},`, `minuto <font color="${Tema.acento2}">${detalle.r.corte}</font>,`) : ""
            textFormat: Text.StyledText
            color: Tema.texto
            font.family: Tema.sans
            font.pixelSize: 24
            font.weight: Font.Bold
            font.letterSpacing: -0.5
            wrapMode: Text.Wrap
        }
        Text {
            visible: !!detalle.r && detalle.r.costaron !== ""
            width: parent.width
            text: detalle.r ? detalle.r.costaron : ""
            textFormat: Text.PlainText
            color: Tema.texto2
            font.family: Tema.sans
            font.pixelSize: 15
            wrapMode: Text.Wrap
        }
        Item {
            width: 1
            height: 20
        }
        GraficoOro {
            visible: !!(detalle.r && detalle.r.grafico)
            width: parent.width
            datos: detalle.r ? detalle.r.grafico : null
            corte: detalle.r ? detalle.r.corte : 0
        }
        Titulo {
            visible: !!detalle.r && !!detalle.r.recorrido
            texto: "Los primeros minutos"
        }
        Recorrido {
            visible: !!detalle.r && !!detalle.r.recorrido
            width: parent.width
            datos: detalle.r ? detalle.r.recorrido : null
        }
        Titulo {
            visible: !!detalle.r && !!detalle.r.lados
            texto: "¿Top o bot?"
        }
        Contraste {
            visible: !!detalle.r && !!detalle.r.lados
            width: parent.width
            datos: detalle.r ? detalle.r.lados : null
        }
        Titulo {
            texto: "Tus muertes"
            cuenta: detalle.r ? String(detalle.r.muertes.length) : ""
        }
        Repeater {
            model: detalle.r ? detalle.r.muertes : []

            Item {
                id: muerte

                required property var modelData
                required property int index
                readonly property real textos: 72 + 104 + 20
                readonly property real libre: width - textos - 112 - 2 * 16
                readonly property bool enVideo: !!detalle.r && detalle.r.video !== ""

                function abrir() {
                    if (enVideo)
                        detalle.Window.window.verVideo(detalle.r.video, modelData.s - detalle.r.antes);
                    else
                        puente.llamar("clip", [detalle.r.id, index], r => {
                            if (!r.ok)
                                botonClip.texto = r.error;
                        });
                }

                width: col.width
                height: 78

                Rectangle {
                    width: parent.width
                    height: 1
                    color: Tema.linea
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: muerte.modelData.t
                    color: Tema.texto
                    font.family: Tema.mono
                    font.pixelSize: 14
                }
                MiniaturaMuerte {
                    x: 72
                    anchors.verticalCenter: parent.verticalCenter
                    muerte: muerte.modelData
                    abrible: muerte.enVideo || muerte.modelData.clip
                    onPulsar: muerte.abrir()
                }
                Column {
                    x: muerte.textos
                    anchors.verticalCenter: parent.verticalCenter
                    width: muerte.libre * 1.4 / 2.4

                    Row {
                        spacing: 6

                        Text {
                            text: muerte.modelData.asesino
                            color: Tema.texto
                            font.family: Tema.sans
                            font.pixelSize: 14
                            font.weight: Font.Bold
                        }
                        Text {
                            visible: muerte.modelData.ayudas !== ""
                            text: "+ " + muerte.modelData.ayudas
                            color: Tema.texto3
                            font.family: Tema.sans
                            font.pixelSize: 14
                        }
                    }
                    Text {
                        width: parent.width
                        text: muerte.modelData.linea2
                        color: Tema.texto3
                        elide: Text.ElideRight
                        font.family: Tema.sans
                        font.pixelSize: 12
                    }
                }
                Row {
                    x: muerte.textos + muerte.libre * 1.4 / 2.4 + 16
                    anchors.verticalCenter: parent.verticalCenter
                    width: muerte.libre / 2.4
                    spacing: 8

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: muerte.modelData.perdido !== ""
                        width: 6
                        height: 6
                        radius: 3
                        color: Tema.contra
                    }
                    Text {
                        text: muerte.modelData.perdido || "sin objetivo rival justo después"
                        color: muerte.modelData.perdido ? Tema.texto : Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 14
                    }
                }
                Boton {
                    // Con el vídeo entero, en el reproductor: un rato antes de morir, para ver lo que llevó a ello.
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: muerte.enVideo
                    pequeno: true
                    icono: "play"
                    texto: "Ver"
                    onPulsar: muerte.abrir()
                }
                Boton {
                    id: botonClip

                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: muerte.modelData.clip && !muerte.enVideo
                    pequeno: true
                    icono: "play"
                    texto: "Ver clip"
                    onPulsar: muerte.abrir()
                }
                Text {
                    // Sin clip ni reproductor, en qué vídeo y en qué minuto está.
                    visible: !muerte.modelData.clip && muerte.modelData.video !== "" && detalle.r.video === ""
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: muerte.modelData.video
                    color: Tema.texto3
                    font.family: Tema.mono
                    font.pixelSize: 12
                }
            }
        }
        Text {
            visible: !!detalle.r && detalle.r.muertes.length === 0
            text: "No moriste ni una vez."
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 14
        }
        Grid {
            // Contra el jungla rival, minuto a minuto, y lo que preveía el panel.
            columns: col.width > 700 ? 2 : 1
            columnSpacing: 40
            width: col.width

            Column {
                width: col.width > 700 ? (col.width - 40) / 2 : col.width

                Titulo {
                    texto: detalle.r && detalle.r.comparacion ? "Contra " + detalle.r.comparacion.rival : "Contra el jungla rival"
                }
                Text {
                    visible: !!detalle.r && !detalle.r.comparacion
                    text: "Sin jungla rival con el que comparar."
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 14
                }
                Grid {
                    id: comparada

                    readonly property real anchoCelda: (width - 64) / 4

                    visible: !!detalle.r && !!detalle.r.comparacion
                    columns: 5
                    width: parent.width
                    rowSpacing: 0

                    Repeater {
                        model: ["", "Oro", "CS", "Exp.", "Nivel"]

                        Etiqueta {
                            required property string modelData
                            required property int index

                            width: index === 0 ? 64 : comparada.anchoCelda
                            bottomPadding: 8
                            text: modelData
                        }
                    }
                    Repeater {
                        model: detalle.r && detalle.r.comparacion ? detalle.r.comparacion.filas : []

                        Repeater {
                            id: filaComp

                            required property var modelData

                            model: [
                                {
                                    txt: "Min " + filaComp.modelData.min,
                                    tono: "",
                                    rotulo: true
                                },
                                filaComp.modelData.oro, filaComp.modelData.cs, filaComp.modelData.xp, filaComp.modelData.nivel]

                            Item {
                                id: celda

                                required property var modelData
                                required property int index

                                width: index === 0 ? 64 : comparada.anchoCelda
                                height: 37

                                Rectangle {
                                    width: parent.width
                                    height: 1
                                    color: Tema.linea
                                }
                                Etiqueta {
                                    visible: !!celda.modelData.rotulo
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: celda.modelData.txt
                                }
                                Text {
                                    visible: !celda.modelData.rotulo
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: celda.modelData.txt
                                    color: Tema.tono(celda.modelData.tono)
                                    font.family: Tema.mono
                                    font.pixelSize: 15
                                }
                            }
                        }
                    }
                }
            }
            Column {
                width: col.width > 700 ? (col.width - 40) / 2 : col.width

                Titulo {
                    texto: "Lo que preveía el panel"
                }
                Text {
                    visible: !!detalle.r && detalle.r.prevision.length === 0
                    text: "El panel no destacó nada que se pueda comprobar."
                    color: Tema.texto3
                    font.family: Tema.sans
                    font.pixelSize: 14
                }
                Repeater {
                    model: detalle.r ? detalle.r.prevision : []

                    Column {
                        id: prev

                        required property var modelData
                        required property int index

                        width: parent.width
                        topPadding: prev.index > 0 ? 10 : 0
                        bottomPadding: 10
                        spacing: 2

                        Rectangle {
                            visible: prev.index > 0
                            width: parent.width
                            height: 1
                            color: Tema.linea
                        }
                        Item {
                            width: parent.width
                            height: 20

                            Text {
                                text: prev.modelData.tema
                                color: Tema.texto
                                font.family: Tema.sans
                                font.pixelSize: 13
                                font.weight: Font.Bold
                            }
                            Row {
                                anchors.right: parent.right
                                spacing: 6

                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 6
                                    height: 6
                                    radius: 3
                                    color: prev.modelData.acierto ? Tema.favor : Tema.contra
                                }
                                Text {
                                    text: prev.modelData.acierto ? "Acertó" : "Falló"
                                    color: Tema.texto
                                    font.family: Tema.sans
                                    font.pixelSize: 13
                                }
                            }
                        }
                        Text {
                            width: parent.width
                            text: "Decía: " + prev.modelData.dijo
                            color: Tema.texto3
                            font.family: Tema.sans
                            font.pixelSize: 13
                            wrapMode: Text.Wrap
                        }
                        Text {
                            width: parent.width
                            text: "Pasó: " + prev.modelData.paso
                            color: Tema.texto2
                            font.family: Tema.sans
                            font.pixelSize: 13
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }
        Column {
            visible: !!detalle.r && !!detalle.r.referencia
            width: col.width

            Titulo {
                texto: detalle.r ? detalle.r.ref_titulo : ""
            }
            TablaComparacion {
                width: parent.width
                datos: detalle.r ? detalle.r.referencia : null
            }
        }
        Titulo {
            texto: "Objetivos"
        }
        Text {
            visible: !!detalle.r && detalle.r.objetivos.length === 0
            text: "Nadie hizo objetivos épicos."
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 14
        }
        Grid {
            columns: 2
            columnSpacing: 40
            width: col.width

            Repeater {
                model: detalle.r ? detalle.r.objetivos : []

                Item {
                    id: objetivo

                    required property var modelData

                    width: (col.width - 40) / 2
                    height: 33

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: objetivo.modelData.t
                        color: Tema.texto3
                        font.family: Tema.mono
                        font.pixelSize: 13
                    }
                    Text {
                        x: 52
                        anchors.verticalCenter: parent.verticalCenter
                        text: objetivo.modelData.nombre
                        color: objetivo.modelData.tuyo ? Tema.aliado : Tema.rival
                        font.family: Tema.sans
                        font.pixelSize: 13
                    }
                    Text {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        text: objetivo.modelData.quien
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 13
                    }
                }
            }
        }
    }
}
