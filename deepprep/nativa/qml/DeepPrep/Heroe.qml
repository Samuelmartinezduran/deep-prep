import QtQuick
import DeepPrep

// La cabecera de la pestaña Partida: tu retrato, la cola y la etapa, tu campeón y, a la derecha, sus datos.
Item {
    id: heroe

    property string retrato: ""
    property string arte: "" // con él, el fondo es el campeón: sobra repetirlo en el retrato
    property string cabecera: ""
    property string titulo: ""
    property string rival: "" // tu rival directo: «Diana contra Talon», con el arte de Talon
    property string retratoRival: ""
    property bool suelto: false // con algo encima, en vez de pegada a la barra de arriba
    property string rol: ""
    property string sub: "" // RichText
    default property alias derecha: datos.data

    implicitHeight: Math.max(64, textos.implicitHeight)

    ArteCampeon {
        // Sangra hasta la barra de arriba y el borde de la hoja, por detrás de los datos.
        x: 0
        y: heroe.suelto ? -20 : -32
        width: parent.width + 32
        height: parent.height + (heroe.suelto ? 44 : 72)
        suelto: heroe.suelto
        fuente: heroe.arte
        fondo: Tema.fondo
        fuerza: 0.42
        ancho: 820
        subir: 0.12
    }
    Retrato {
        id: foto

        visible: heroe.retrato !== ""
        anchors.verticalCenter: parent.verticalCenter
        tam: 64
        anillo: true
        fuente: heroe.retrato
    }
    Column {
        id: textos

        anchors.left: foto.visible ? foto.right : parent.left
        anchors.leftMargin: foto.visible ? 20 : 0
        anchors.right: datos.left
        anchors.rightMargin: 24
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2

        Etiqueta {
            text: heroe.cabecera
        }
        Row {
            spacing: 12
            topPadding: 2

            Text {
                text: heroe.titulo
                color: Tema.texto
                font.family: Tema.sans
                font.pixelSize: 32
                font.weight: Font.Bold
                font.letterSpacing: -0.8
            }
            Text {
                visible: heroe.rival !== ""
                anchors.baseline: parent.children[0].baseline
                text: "contra"
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 18
            }
            Retrato {
                visible: heroe.rival !== ""
                anchors.verticalCenter: parent.children[0].verticalCenter
                tam: 32
                fuente: heroe.retratoRival
            }
            Text {
                visible: heroe.rival !== ""
                text: heroe.rival
                color: Tema.rival
                font.family: Tema.sans
                font.pixelSize: 32
                font.weight: Font.Bold
                font.letterSpacing: -0.8
            }
            Text {
                visible: heroe.rol !== ""
                anchors.baseline: parent.children[0].baseline
                text: heroe.rol
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 13
                font.weight: Font.Medium
            }
        }
        Rico {
            visible: heroe.sub !== ""
            width: parent.width
            text: heroe.sub
            color: Tema.texto2
        }
    }
    Row {
        id: datos

        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        height: 48
    }
}
