pragma ComponentBehavior: Bound
import QtQuick
import DeepPrep

// Pestaña Campeones: tu pool y, del que elijas, cada rival de su posición y el duelo entero (vistas.campeones, campeon y
// duelo_de). Son datos para estudiar antes de jugar: el orden lo pones tú y no se recomienda ninguno.
Hoja {
    id: vista

    property var pool: null
    property var ficha: null
    property string elegido: ""
    property int rival: -1
    property var duelo: null // {duelo, aviso}
    property bool cargandoDuelo: false
    property int turno: 0 // sube al cambiar de campeón o de momento: las respuestas de antes ya no valen
    property string error: ""
    property bool oculto: false // la app ha dicho que ahora no
    // Desde la pantalla de carga no se enseña nada de esto, diga lo que diga la app: son porcentajes con su color y mejores
    // y peores.
    readonly property string modo: puente.modo
    readonly property bool cerrada: modo !== "previa" || oculto
    property string orden: "tocan"
    property string busca: ""
    property bool todos: false
    readonly property int tope: 20
    readonly property bool estrecha: anchoContenido < 1100
    readonly property var filas: {
        const b = busca.trim().toLowerCase();
        let fs = (ficha ? ficha.filas : []).filter(f => !b || f.nombre.toLowerCase().includes(b));
        if (orden !== "tocan")
            fs = fs.filter(f => f.orden !== null).sort((x, y) => orden === "peores" ? x.orden - y.orden : y.orden - x.orden);
        return fs;
    }

    function cargar() {
        if (puente.modo !== "previa")
            return;
        puente.llamar("campeones", [], d => {
            if (puente.modo !== "previa")
                return;
            if (!d || d.ok === false) {
                vista.error = d && d.error ? d.error : "No se han podido cargar tus campeones.";
                return;
            }
            vista.error = "";
            vista.pool = d;
            const sigue = d.pool.find(c => c.id === vista.elegido) || d.pool[0];
            if (sigue)
                vista.elegir(sigue);
        });
    }
    // Fuera todo lo leído: al volver a pedirlo se elige lo mismo. Lo que aún estuviera en camino llega tarde (turno).
    function olvidar() {
        turno++;
        ficha = null;
        rival = -1;
        duelo = null;
        cargandoDuelo = false;
        oculto = false;
    }
    function elegir(c) {
        if (puente.modo !== "previa")
            return;
        if (elegido !== c.id || !ficha || ficha.id !== c.id) {
            olvidar();
            busca = "";
            todos = false;
        }
        elegido = c.id;
        const este = turno;
        puente.llamar("campeon", [c.campeon, c.pos], f => {
            if (vista.turno !== este)
                return;
            if (!f || f.ok === false || f.oculto) {
                vista.olvidar();
                vista.oculto = !f || !!f.oculto; // la app no da los duelos en partida, ni en la pantalla de carga
                vista.error = vista.oculto ? "" : f.error || "No se ha podido leer este campeón.";
                return;
            }
            vista.error = "";
            vista.ficha = f;
            if (vista.rival < 0 && f.filas.length)
                vista.verDuelo(f.filas[0].campeon);
        });
    }
    function verDuelo(b) {
        const c = pool ? pool.pool.find(x => x.id === elegido) : null;
        if (puente.modo !== "previa" || !c)
            return;
        const este = turno;
        rival = b;
        cargandoDuelo = true;
        puente.llamar("duelo", [c.campeon, c.pos, b], d => {
            if (vista.turno !== este || vista.rival !== b)
                return;
            vista.cargandoDuelo = false;
            vista.duelo = d && d.ok !== false ? d : {
                duelo: null,
                aviso: "No se ha podido leer este duelo."
            };
        });
    }

    Component.onCompleted: if (visible)
        cargar()
    onVisibleChanged: if (visible)
        cargar()

    onModoChanged: {
        // Al empezar y al acabar la partida, lo que había deja de valer.
        olvidar();
        if (visible)
            cargar();
    }

    Connections {
        target: puente
        function onEstadoCambiado() {
            if (vista.visible && vista.oculto)
                vista.cargar();
        }
    }

    Text {
        visible: vista.cerrada
        width: vista.anchoContenido
        text: "Durante la partida no se enseñan los duelos ni los porcentajes de tus campeones. Vuelve al acabar."
        color: Tema.texto2
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Text {
        visible: !vista.cerrada && text !== ""
        width: vista.anchoContenido
        text: vista.error || (vista.pool ? vista.pool.vacio : "")
        textFormat: Text.PlainText
        color: Tema.texto3
        font.family: Tema.sans
        font.pixelSize: 14
        wrapMode: Text.Wrap
    }
    Flow {
        // Tu pool, de más a menos jugado.
        visible: !vista.cerrada && !!vista.pool && vista.pool.pool.length > 0
        width: vista.anchoContenido
        spacing: 8

        Repeater {
            model: vista.pool ? vista.pool.pool : []

            Rectangle {
                id: ficha

                required property var modelData
                readonly property bool activa: vista.elegido === modelData.id

                width: 188
                height: 52
                radius: Tema.radio
                color: activa ? Tema.panel2 : zonaFicha.containsMouse ? Tema.hover : Tema.panel
                border.color: activa ? Tema.acento : Tema.linea

                Retrato {
                    x: 10
                    y: 10
                    tam: 32
                    fuente: ficha.modelData.retrato
                }
                Column {
                    x: 52
                    y: 8
                    width: parent.width - 62
                    spacing: 1

                    Text {
                        width: parent.width
                        text: ficha.modelData.nombre
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 14
                        font.weight: Font.Bold
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: ficha.modelData.sub
                        color: Tema.texto3
                        font.family: Tema.sans
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }
                Pulsable {
                    id: zonaFicha

                    onPulsar: vista.elegir(ficha.modelData)
                }
            }
        }
    }
    Heroe {
        visible: !vista.cerrada && !!vista.ficha
        width: vista.anchoContenido
        retrato: vista.ficha ? vista.ficha.retrato : ""
        suelto: true
        arte: vista.ficha ? vista.ficha.arte : ""
        cabecera: vista.ficha ? vista.ficha.cabecera : ""
        titulo: vista.ficha ? vista.ficha.nombre : ""
        sub: vista.ficha ? vista.ficha.sub : ""
    }
    Grid {
        visible: !vista.cerrada && !!vista.ficha
        columns: vista.estrecha ? 1 : 2
        columnSpacing: 40
        rowSpacing: 24
        width: vista.anchoContenido

        Caja {
            id: rivales

            readonly property var columnas: [0, 0.3, 0.56, 0.72, 0.88]

            width: vista.estrecha ? vista.anchoContenido : vista.anchoContenido - 400 - 40
            titulo: "Contra quién"
            sub: "pulsa un rival para ver el duelo entero"

            Text {
                visible: !!vista.ficha && vista.ficha.aviso !== ""
                width: parent.width
                bottomPadding: 16
                text: vista.ficha ? vista.ficha.aviso : ""
                color: Tema.texto2
                font.family: Tema.sans
                font.pixelSize: 14
                wrapMode: Text.Wrap
            }
            Row {
                spacing: 12
                bottomPadding: 16

                Selector {
                    opciones: [
                        {
                            id: "tocan",
                            txt: "Los que más te tocan"
                        },
                        {
                            id: "peores",
                            txt: "Peores"
                        },
                        {
                            id: "mejores",
                            txt: "Mejores"
                        }
                    ]
                    actual: vista.orden
                    onElegir: id => vista.orden = id
                }
                Campo {
                    width: 180
                    height: 30
                    pista: "Buscar rival"
                    texto: vista.busca
                    onEditado: t => vista.busca = t
                }
            }
            Item {
                width: parent.width
                height: 28

                Repeater {
                    model: ["Rival", "Master+", "Oro al 10", "Tú contra él", "Te ha tocado"]

                    Etiqueta {
                        required property string modelData
                        required property int index

                        x: rivales.columnas[index] * parent.width
                        text: modelData
                    }
                }
            }
            Repeater {
                model: vista.todos ? vista.filas : vista.filas.slice(0, vista.tope)

                Rectangle {
                    id: fila

                    required property var modelData
                    readonly property bool activa: vista.rival === modelData.campeon

                    width: rivales.anchoDentro
                    height: 41
                    color: activa ? Tema.panel2 : zonaFila.containsMouse ? Tema.hover : "transparent"

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: Tema.linea
                    }
                    Rectangle {
                        visible: fila.activa
                        width: 2
                        height: parent.height
                        color: Tema.acento
                    }
                    Retrato {
                        x: 10
                        y: 9
                        tam: 24
                        fuente: fila.modelData.retrato
                    }
                    Text {
                        x: 44
                        width: rivales.columnas[1] * parent.width - 52
                        height: parent.height
                        verticalAlignment: Text.AlignVCenter
                        text: fila.modelData.nombre
                        color: Tema.texto
                        font.family: Tema.sans
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    Text {
                        x: rivales.columnas[1] * parent.width
                        width: 40
                        height: parent.height
                        verticalAlignment: Text.AlignVCenter
                        text: fila.modelData.wr || "—"
                        color: fila.modelData.tono ? Tema.tono(fila.modelData.tono) : fila.modelData.wr ? Tema.texto2 : Tema.texto3
                        font.family: Tema.mono
                        font.pixelSize: 14
                    }
                    BarraWr {
                        margen: 0.1
                        visible: !!fila.modelData.barra
                        x: rivales.columnas[1] * parent.width + 48
                        y: 17
                        datos: fila.modelData.barra
                    }
                    Text {
                        x: rivales.columnas[1] * parent.width + 116
                        height: parent.height
                        verticalAlignment: Text.AlignVCenter
                        text: fila.modelData.n
                        color: Tema.texto3
                        font.family: Tema.mono
                        font.pixelSize: 13
                    }
                    Repeater {
                        model: [fila.modelData.oro, fila.modelData.yo, fila.modelData.tocan ? `${fila.modelData.tocan}` : ""]

                        Text {
                            required property string modelData
                            required property int index

                            x: rivales.columnas[index + 2] * fila.width
                            height: fila.height
                            verticalAlignment: Text.AlignVCenter
                            text: modelData || "—"
                            color: modelData ? Tema.texto2 : Tema.texto3
                            font.family: Tema.mono
                            font.pixelSize: 14
                        }
                    }
                    Pulsable {
                        id: zonaFila

                        holgura: 0
                        onPulsar: vista.verDuelo(fila.modelData.campeon)
                    }
                }
            }
            Text {
                visible: vista.filas.length === 0
                text: vista.busca ? "Ningún rival con ese nombre." : "Aún no hay datos."
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 14
            }
            Item {
                visible: vista.filas.length > vista.tope
                width: 1
                height: 44

                Boton {
                    y: 16
                    pequeno: true
                    texto: vista.todos ? "Ver menos" : `Ver los ${vista.filas.length}`
                    onPulsar: vista.todos = !vista.todos
                }
            }
            Text {
                width: parent.width
                topPadding: 16
                text: vista.ficha ? vista.ficha.pie : ""
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 12
                wrapMode: Text.Wrap
            }
        }
        Column {
            width: vista.estrecha ? vista.anchoContenido : 400
            spacing: 12
            opacity: vista.cargandoDuelo ? 0.5 : 1

            Text {
                visible: text !== ""
                width: parent.width
                text: vista.duelo ? vista.duelo.aviso : vista.cargandoDuelo ? "Leyendo el duelo…" : ""
                color: Tema.texto3
                font.family: Tema.sans
                font.pixelSize: 14
                wrapMode: Text.Wrap
            }
            CajaDuelo {
                width: parent.width
                datos: vista.duelo ? vista.duelo.duelo : null
            }
        }
    }
}
