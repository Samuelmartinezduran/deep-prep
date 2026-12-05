pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Pestaña Grabaciones: cuánto ocupan frente al tope y las partidas con el vídeo entero (vistas.grabaciones), para verlas
// en el reproductor, abrir su carpeta o borrar su vídeo. Se lee de la app al abrir la pestaña, al empezar o acabar una
// grabación y al borrar.
Hoja {
    id: vista

    property var datos: null
    property string error: ""
    property string confirmar: "" // la grabación que espera el segundo clic para borrar su vídeo
    property string tonoGrabacion: ""

    function cargar() {
        puente.llamar("grabaciones", [], d => {
            if (!d || d.ok === false) {
                vista.error = d && d.error ? d.error : "No se han podido leer las grabaciones.";
                return;
            }
            vista.error = "";
            vista.datos = d;
        });
    }
    function borrar(nombre, pieza) {
        confirmar = "";
        puente.llamar("borrarVideo", [nombre], r => {
            if (r.ok)
                vista.cargar();
            else
                pieza.Window.window.avisar(r.error, "", pieza);
        });
    }

    Component.onCompleted: if (visible)
        cargar()
    onVisibleChanged: if (visible)
        cargar()

    Connections {
        // Empieza o acaba una grabación: la lista cambia.
        target: puente
        function onEstadoCambiado() {
            const g = puente.comun.grabacion;
            const tono = g ? g.tono : "";
            if (tono !== vista.tonoGrabacion) {
                vista.tonoGrabacion = tono;
                if (vista.visible)
                    vista.cargar();
            }
        }
    }
    Timer {
        // El segundo clic para borrar, solo durante un rato.
        running: vista.confirmar !== ""
        interval: 5000
        onTriggered: vista.confirmar = ""
    }

    Text {
        visible: vista.error !== ""
        text: vista.error
        textFormat: Text.PlainText
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
    }
    Caja {
        id: espacio

        readonly property var uso: vista.datos ? vista.datos.uso : null

        visible: !!uso
        width: Math.min(vista.anchoContenido, 1040)
        titulo: "Espacio"

        Text {
            text: espacio.uso ? espacio.uso.txt : ""
            color: Tema.texto
            font.family: Tema.mono
            font.pixelSize: 22
            font.letterSpacing: -0.44
        }
        Item {
            width: 1
            height: 10
        }
        Rectangle {
            width: espacio.anchoDentro
            height: 6
            radius: 3
            color: Tema.linea

            Rectangle {
                width: espacio.uso ? parent.width * espacio.uso.frac : 0
                height: parent.height
                radius: 3
                color: espacio.uso && espacio.uso.lleno ? Tema.mal : Tema.acento
            }
        }
        Item {
            width: 1
            height: 12
        }
        Text {
            width: espacio.anchoDentro
            text: vista.datos ? vista.datos.nota : ""
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
    }
    Caja {
        id: partidas

        visible: !!vista.datos
        width: Math.min(vista.anchoContenido, 1040)
        titulo: "Partidas grabadas"
        sub: vista.datos && vista.datos.lista.length ? String(vista.datos.lista.length) : ""

        Text {
            visible: !!vista.datos && vista.datos.lista.length === 0
            width: partidas.anchoDentro
            text: vista.datos ? vista.datos.vacio : ""
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 14
            wrapMode: Text.Wrap
        }
        Repeater {
            model: vista.datos ? vista.datos.lista : []

            Item {
                id: fila

                required property var modelData
                required property int index
                readonly property bool confirmando: vista.confirmar === modelData.nombre

                width: partidas.anchoDentro
                height: 64

                Rectangle {
                    visible: fila.index > 0
                    width: parent.width
                    height: 1
                    color: Tema.linea
                }
                Rectangle {
                    // Sin revisión no hay retrato: el icono de las grabaciones en su sitio.
                    id: hueco

                    anchors.verticalCenter: parent.verticalCenter
                    width: 40
                    height: 40
                    radius: 20
                    color: Tema.panel2
                    border.color: Tema.linea2
                    visible: fila.modelData.retrato === ""

                    Icono {
                        anchors.centerIn: parent
                        nombre: "grabaciones"
                        color: Tema.texto3
                    }
                }
                Retrato {
                    visible: fila.modelData.retrato !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    tam: 40
                    fuente: fila.modelData.retrato
                }
                Column {
                    x: 56
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 56 - acciones.width - 24
                    spacing: 3

                    Row {
                        spacing: 8

                        Text {
                            text: fila.modelData.titulo
                            color: fila.modelData.tono === "suave" ? Tema.texto2 : Tema.tono(fila.modelData.tono)
                            font.family: Tema.sans
                            font.pixelSize: 15
                            font.weight: Font.DemiBold

                            MouseArea {
                                // Con revisión, el nombre lleva a ella.
                                anchors.fill: parent
                                enabled: fila.modelData.revision !== ""
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: fila.Window.window.verRevision(fila.modelData.revision)
                            }
                        }
                        Text {
                            anchors.baseline: parent.children[0].baseline
                            visible: fila.modelData.kda !== ""
                            text: fila.modelData.kda
                            color: Tema.texto3
                            font.family: Tema.mono
                            font.pixelSize: 13
                        }
                    }
                    Text {
                        width: parent.width
                        text: fila.modelData.linea2
                        color: fila.modelData.grabando ? Tema.mal : Tema.texto3
                        elide: Text.ElideRight
                        font.family: Tema.sans
                        font.pixelSize: 12
                    }
                }
                Row {
                    id: acciones

                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        rightPadding: 8
                        text: fila.modelData.tamano
                        color: Tema.texto3
                        font.family: Tema.mono
                        font.pixelSize: 13
                    }
                    Boton {
                        visible: !fila.modelData.grabando
                        primario: true
                        pequeno: true
                        icono: "play"
                        texto: "Ver"
                        onPulsar: fila.Window.window.verVideo(fila.modelData.nombre, -1)
                    }
                    Boton {
                        id: botonCarpeta

                        pequeno: true
                        icono: "carpeta"
                        texto: "Carpeta"
                        onPulsar: puente.llamar("abrirGrabacion", [fila.modelData.nombre], r => {
                            if (!r.ok)
                                fila.Window.window.avisar(r.error, "", botonCarpeta);
                        })
                    }
                    Boton {
                        id: botonBorrar

                        visible: !fila.modelData.grabando
                        pequeno: true
                        peligro: fila.confirmando
                        icono: "borrar"
                        texto: fila.confirmando ? `Sí, borrar ${fila.modelData.tamano}` : "Borrar el vídeo"
                        onPulsar: {
                            if (fila.confirmando)
                                vista.borrar(fila.modelData.nombre, botonBorrar);
                            else
                                vista.confirmar = fila.modelData.nombre;
                        }
                    }
                }
            }
        }
        Text {
            visible: !!vista.datos && vista.datos.solo_clips !== ""
            width: partidas.anchoDentro
            topPadding: 12
            text: vista.datos ? vista.datos.solo_clips : ""
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
    }
}
