pragma ComponentBehavior: Bound
import QtQuick
import QtMultimedia
import DeepPrep

// El reproductor de las partidas grabadas: la partida entera como un solo vídeo, aunque vaya en trozos de 5 minutos (y
// en varias series si ffmpeg se relanzó a media partida: el hueco entre una y otra se salta). Los datos, de
// vistas.reproductor. Los tiempos van en el reloj de la partida, el mismo de tus muertes en la revisión (la pantalla de
// carga, en negativo), y en la barra de tiempo están tus muertes (arriba) y los objetivos (abajo).
// Teclas: espacio, pausa; ← →, 5 s (con Mayús, 30 s); Esc, volver.
Rectangle {
    id: rep

    property var datos: null
    property string error: ""
    property int pieza: -1 // el trozo cargado en el reproductor
    property real t: 0 // dónde va, en segundos de la línea de tiempo
    property real pendiente: -1 // ms del trozo a los que ir en cuanto cargue
    property bool seguir: false // reproducir en cuanto cargue el trozo
    property real unFotograma: -1 // ms: un trozo recién cargado en pausa se reproduce hasta ahí y se para (si no, negro)
    property real velocidad: 1
    property bool arrastrando: false
    property var enPartida: undefined // si la fase del cliente es «en partida»; sin saberlo aún, undefined
    property real tArrastre: 0
    readonly property bool abierto: datos !== null || error !== ""
    readonly property bool enMarcha: (mp.playbackState === MediaPlayer.PlayingState && unFotograma < 0) || (seguir && pendiente >= 0)
    readonly property real inicio: datos ? datos.inicio : 0
    readonly property real fin: datos ? datos.fin : 0
    readonly property real largo: Math.max(1, fin - inicio)
    readonly property real ahora: arrastrando ? tArrastre : t

    // Abre una partida (vistas.reproductor) desde ese momento (s; menos que el principio, desde el principio).
    function abrir(d, desde) {
        soltar();
        if (!d || !d.ok) {
            error = d && d.error ? d.error : "No se puede ver esa partida.";
            forceActiveFocus();
            return;
        }
        error = "";
        datos = d;
        ir(desde > d.inicio ? desde : d.inicio, true);
        forceActiveFocus();
    }
    // Para y suelta el vídeo: así ningún archivo queda abierto (y se puede borrar o limpiar).
    function soltar() {
        seguir = false;
        pendiente = -1;
        unFotograma = -1;
        mp.stop();
        mp.source = "";
        pieza = -1;
        datos = null;
        error = "";
        t = 0;
    }
    function pausar() {
        seguir = false;
        unFotograma = -1;
        if (mp.playbackState === MediaPlayer.PlayingState)
            mp.pause();
    }
    function alternar() {
        if (!datos)
            return;
        if (enMarcha) {
            pausar();
        } else {
            if (t >= fin - 0.2)
                ir(inicio, true);
            else if (pendiente >= 0)
                seguir = true;
            else
                mp.play();
        }
    }
    // El trozo que tiene ese momento; en un hueco entre series, el siguiente.
    function indice(s) {
        const p = datos.piezas;
        for (let i = 0; i < p.length; i++)
            if (s < p[i].desde + p[i].dur)
                return i;
        return p.length - 1;
    }
    function ir(s, reproducir) {
        if (!datos || !datos.piezas.length)
            return;
        s = Math.max(inicio, Math.min(fin - 0.05, s));
        const i = indice(s);
        const p = datos.piezas[i];
        const dentro = Math.max(0, s - p.desde);
        t = p.desde + dentro;
        const seguirAhora = reproducir === undefined ? enMarcha : reproducir;
        // Otro trozo, o el mismo ya acabado (parado, Windows no salta dentro de él): se carga.
        if (i !== pieza || mp.playbackState === MediaPlayer.StoppedState) {
            cargar(i, dentro * 1000, seguirAhora);
        } else {
            mp.position = dentro * 1000;
            if (seguirAhora && mp.playbackState !== MediaPlayer.PlayingState) {
                unFotograma = -1;
                mp.play();
            }
        }
    }
    function cargar(i, ms, reproducir) {
        pieza = i;
        pendiente = ms;
        seguir = reproducir;
        if (mp.source.toString() === datos.piezas[i].url)
            mp.source = ""; // el mismo archivo: si no se suelta antes, no se vuelve a cargar
        mp.source = datos.piezas[i].url;
    }
    function saltar(ds) {
        ir(t + ds);
    }
    // La muerte siguiente o la anterior (un rato antes de morir, como en la revisión).
    function muerte(sentido) {
        if (!datos)
            return;
        const marcas = datos.muertes.map(m => m.s - datos.antes);
        const destino = sentido > 0 ? marcas.find(s => s > t + 1) : marcas.slice().reverse().find(s => s < t - 2);
        if (destino !== undefined)
            ir(destino, true);
    }
    function reloj(s) {
        const negativo = s < 0;
        s = Math.floor(Math.abs(s));
        const h = Math.floor(s / 3600);
        const m = Math.floor(s % 3600 / 60);
        const seg = String(s % 60).padStart(2, "0");
        return (negativo ? "−" : "") + (h ? `${h}:${String(m).padStart(2, "0")}:${seg}` : `${m}:${seg}`);
    }
    function xDe(s) {
        return (s - inicio) / largo * barra.width;
    }

    visible: abierto
    color: Tema.fondo
    focus: abierto
    Keys.onPressed: e => {
        if (e.key === Qt.Key_Space) {
            alternar();
        } else if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) {
            saltar((e.key === Qt.Key_Left ? -1 : 1) * (e.modifiers & Qt.ShiftModifier ? 30 : 5));
        } else if (e.key === Qt.Key_Escape) {
            soltar();
        } else {
            return;
        }
        e.accepted = true;
    }

    MediaPlayer {
        id: mp

        videoOutput: salida
        playbackRate: rep.velocidad
        onMediaStatusChanged: {
            if ((mediaStatus === MediaPlayer.LoadedMedia || mediaStatus === MediaPlayer.BufferedMedia) && rep.pendiente >= 0) {
                const ms = rep.pendiente;
                rep.pendiente = -1;
                // En pausa también se reproduce un instante: un trozo recién cargado y en pausa se queda en negro.
                rep.unFotograma = rep.seguir ? -1 : ms;
                rep.seguir = false;
                position = ms;
                play();
            } else if (mediaStatus === MediaPlayer.EndOfMedia && rep.datos) {
                // Fin del trozo: el siguiente (saltando el hueco si es de otra serie) o el final de la partida.
                if (rep.pieza < rep.datos.piezas.length - 1) {
                    const sig = rep.datos.piezas[rep.pieza + 1];
                    rep.t = sig.desde;
                    rep.cargar(rep.pieza + 1, 0, true);
                } else {
                    rep.t = rep.fin;
                }
            } else if (mediaStatus === MediaPlayer.InvalidMedia) {
                rep.error = "No se puede leer este trozo del vídeo: " + errorString;
            }
        }
        onPositionChanged: ms => {
            // Ya ha pintado algo de ese momento (al cargar avisa de la posición antes de arrancar: ahí aún no).
            if (rep.unFotograma >= 0 && playbackState === MediaPlayer.PlayingState && ms > rep.unFotograma) {
                rep.unFotograma = -1;
                pause();
            }
            if (rep.pendiente < 0 && rep.datos && rep.pieza >= 0)
                rep.t = rep.datos.piezas[rep.pieza].desde + ms / 1000;
        }
    }
    Connections {
        // Al empezar una partida, el vídeo se para (no gasta gráfica detrás del juego). Solo al empezar: después se
        // puede volver a darle.
        target: puente
        function onEstadoCambiado() {
            const vivo = !!puente.comun.fase && puente.comun.fase.tono === "vivo";
            if (vivo && rep.enPartida === false)
                rep.pausar();
            rep.enPartida = vivo;
        }
    }
    Connections {
        // Si la ventana se esconde, el vídeo se para (no sigue gastando sin que nadie lo vea).
        target: rep.Window.window
        function onVisibleChanged() {
            if (!rep.Window.window.visible)
                rep.pausar();
        }
    }
    Item {
        // Cabecera: volver, la partida y su carpeta.
        id: cabecera

        x: 32
        width: parent.width - 64
        height: 72

        Boton {
            id: volver

            anchors.verticalCenter: parent.verticalCenter
            texto: "Volver"
            icono: "volver"
            onPulsar: rep.soltar()
        }
        Retrato {
            id: retrato

            visible: !!rep.datos && rep.datos.retrato !== ""
            anchors.left: volver.right
            anchors.leftMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            tam: 36
            fuente: rep.datos ? rep.datos.retrato : ""
        }
        Column {
            anchors.left: retrato.visible ? retrato.right : volver.right
            anchors.leftMargin: retrato.visible ? 12 : 20
            anchors.right: carpeta.left
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            Text {
                text: rep.datos ? rep.datos.titulo : "No se puede ver esa partida"
                color: rep.datos ? Tema.tono(rep.datos.tono) === Tema.texto3 ? Tema.texto : Tema.tono(rep.datos.tono) : Tema.texto
                font.family: Tema.sans
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }
            Text {
                width: parent.width
                text: rep.datos ? rep.datos.sub : ""
                color: Tema.texto3
                elide: Text.ElideRight
                font.family: Tema.sans
                font.pixelSize: 12
            }
        }
        Boton {
            id: carpeta

            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: !!rep.datos
            pequeno: true
            icono: "carpeta"
            texto: "Abrir la carpeta"
            onPulsar: puente.llamar("abrirGrabacion", [rep.datos.nombre], r => {
                if (!r.ok)
                    carpeta.texto = r.error;
            })
        }
    }
    Rectangle {
        // El vídeo. Un clic, pausa o sigue.
        id: pantalla

        x: 32
        y: cabecera.height
        width: parent.width - 64
        height: parent.height - cabecera.height - controles.height
        color: "#000000"
        border.color: Tema.linea
        radius: Tema.radio
        clip: true

        VideoOutput {
            id: salida

            anchors.fill: parent
            anchors.margins: 1
            fillMode: VideoOutput.PreserveAspectFit
        }
        MouseArea {
            anchors.fill: parent
            enabled: !!rep.datos
            onClicked: {
                rep.alternar();
                rep.forceActiveFocus();
            }
        }
        Text {
            visible: rep.error !== ""
            anchors.centerIn: parent
            width: Math.min(560, parent.width - 48)
            horizontalAlignment: Text.AlignHCenter
            text: rep.error
            textFormat: Text.PlainText
            color: Tema.texto2
            font.family: Tema.sans
            font.pixelSize: 14
            wrapMode: Text.Wrap
        }
    }
    Column {
        id: controles

        x: 32
        y: parent.height - height
        width: parent.width - 64
        topPadding: 14
        bottomPadding: 20
        spacing: 10

        Item {
            // La barra de tiempo: tus muertes encima, los objetivos debajo; las series del vídeo, en gris.
            id: barra

            width: parent.width
            height: 46

            Repeater {
                model: rep.datos ? rep.datos.muertes : []

                Item {
                    id: marcaMuerte

                    required property var modelData

                    x: rep.xDe(modelData.s) - 7
                    y: 0
                    width: 14
                    height: 14

                    Icono {
                        anchors.centerIn: parent
                        nombre: "muerte"
                        tam: 10
                        grosor: 2
                        color: Tema.mal
                    }
                    MouseArea {
                        anchors.fill: parent
                        anchors.margins: -3
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            rep.ir(marcaMuerte.modelData.s - rep.datos.antes, true);
                            rep.forceActiveFocus();
                        }
                    }
                    Tip {
                        texto: marcaMuerte.modelData.tip
                        texto2: marcaMuerte.modelData.tip2
                    }
                }
            }
            Repeater {
                model: rep.datos ? rep.datos.piezas : []

                Rectangle {
                    required property var modelData

                    x: rep.xDe(modelData.desde)
                    y: 20
                    width: Math.max(1, modelData.dur / rep.largo * barra.width)
                    height: 4
                    color: Tema.linea2
                }
            }
            Rectangle {
                // Lo visto.
                x: 0
                y: 20
                width: Math.max(0, Math.min(barra.width, rep.xDe(rep.ahora)))
                height: 4
                color: Tema.acento
                radius: 2
            }
            Rectangle {
                x: rep.xDe(rep.ahora) - 6
                y: 16
                width: 12
                height: 12
                radius: 6
                color: Tema.texto
                visible: !!rep.datos
            }
            Repeater {
                model: rep.datos ? rep.datos.objetivos : []

                Rectangle {
                    id: marcaObjetivo

                    required property var modelData

                    x: rep.xDe(modelData.s) - 3
                    y: 34
                    width: 6
                    height: 6
                    radius: 3
                    color: modelData.tuyo ? Tema.aliado : Tema.rival

                    Tip {
                        texto: marcaObjetivo.modelData.tip
                        texto2: marcaObjetivo.modelData.tip2
                    }
                }
            }
            MouseArea {
                // Clic o arrastrar para ir a otro momento (al soltar, para no cargar un trozo tras otro).
                id: zonaBarra

                y: 12
                width: parent.width
                height: 20
                enabled: !!rep.datos
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor

                function tiempo(x) {
                    return rep.inicio + Math.max(0, Math.min(1, x / width)) * rep.largo;
                }

                onPressed: e => {
                    rep.arrastrando = true;
                    rep.tArrastre = tiempo(e.x);
                }
                onPositionChanged: e => {
                    if (rep.arrastrando)
                        rep.tArrastre = tiempo(e.x);
                }
                onReleased: e => {
                    rep.arrastrando = false;
                    rep.ir(tiempo(e.x));
                    rep.forceActiveFocus();
                }
                onCanceled: rep.arrastrando = false
            }
            Rectangle {
                // El momento bajo el ratón.
                visible: zonaBarra.containsMouse || rep.arrastrando
                x: Math.max(0, Math.min(barra.width - width, (rep.arrastrando ? rep.xDe(rep.tArrastre) : zonaBarra.mouseX) - width / 2))
                y: -26
                width: bajoRaton.implicitWidth + 12
                height: 22
                radius: Tema.radio
                color: Tema.panel2
                border.color: Tema.linea2

                Text {
                    id: bajoRaton

                    anchors.centerIn: parent
                    text: rep.reloj(rep.arrastrando ? rep.tArrastre : zonaBarra.tiempo(zonaBarra.mouseX))
                    color: Tema.texto
                    font.family: Tema.mono
                    font.pixelSize: 12
                }
            }
        }
        Item {
            width: parent.width
            height: 32

            Row {
                spacing: 8

                Boton {
                    width: 40
                    icono: rep.enMarcha ? "pausa" : "play"
                    texto: ""
                    onPulsar: {
                        rep.alternar();
                        rep.forceActiveFocus();
                    }
                }
                Boton {
                    texto: "−10 s"
                    onPulsar: {
                        rep.saltar(-10);
                        rep.forceActiveFocus();
                    }
                }
                Boton {
                    texto: "+10 s"
                    onPulsar: {
                        rep.saltar(10);
                        rep.forceActiveFocus();
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    leftPadding: 8
                    text: rep.datos ? `${rep.reloj(rep.ahora)} / ${rep.reloj(rep.fin)}` : ""
                    color: Tema.texto
                    font.family: Tema.mono
                    font.pixelSize: 14
                }
            }
            Row {
                anchors.right: parent.right
                spacing: 8

                Boton {
                    visible: !!rep.datos && rep.datos.muertes.length > 0
                    texto: "Muerte anterior"
                    onPulsar: {
                        rep.muerte(-1);
                        rep.forceActiveFocus();
                    }
                }
                Boton {
                    visible: !!rep.datos && rep.datos.muertes.length > 0
                    texto: "Muerte siguiente"
                    onPulsar: {
                        rep.muerte(1);
                        rep.forceActiveFocus();
                    }
                }
                Selector {
                    anchors.verticalCenter: parent.verticalCenter
                    opciones: [
                        {
                            id: "0.5",
                            txt: "0,5×"
                        },
                        {
                            id: "1",
                            txt: "1×"
                        },
                        {
                            id: "2",
                            txt: "2×"
                        }
                    ]
                    actual: String(rep.velocidad)
                    onElegir: id => {
                        rep.velocidad = Number(id);
                        rep.forceActiveFocus();
                    }
                }
            }
        }
        Text {
            text: "Espacio: pausa · ← →: 5 s · Mayús + ← →: 30 s · Esc: volver" + (rep.datos && rep.datos.muertes.length ? ` · Cada muerte empieza ${rep.datos.antes} s antes` : "")
            color: Tema.texto3
            font.family: Tema.sans
            font.pixelSize: 12
        }
    }
}
