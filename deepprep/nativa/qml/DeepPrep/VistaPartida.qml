import QtQuick
import DeepPrep

// La pestaña Partida: el panel, la selección de campeón o, sin ninguna de las dos, el inicio o la explicación, según el estado (vistas.partida).
Hoja {
    id: vista

    readonly property var p: puente.partida
    property var inicio: null // tus partidas, tu objetivo y tus campeones; null si aún no hay nada tuyo (o el modo está apagado)
    readonly property bool enMarcha: puente.modo !== "previa" // cargando o jugando, aún sin panel: nada de resultados
    readonly property bool conInicio: que === "espera" && !enMarcha && !!inicio && !!p && !!p.datos && !p.datos.apagada
    readonly property string que: p && p.vista ? p.vista : "espera"

    signal verRevision(string id)
    signal verProgreso
    signal verCampeon(string id)

    function cargarInicio() {
        puente.llamar("inicio", [], d => vista.inicio = d && d.ok !== false ? d : null);
    }

    onVisibleChanged: if (visible && que === "espera")
        cargarInicio()
    onQueChanged: if (visible && que === "espera")
        cargarInicio()
    Component.onCompleted: if (visible && que === "espera")
        cargarInicio()

    Connections {
        // Con una revisión nueva, la última partida es otra.
        property string ultima: ""

        target: puente
        function onEstadoCambiado() {
            const u = puente.comun.ultima_revision || "";
            if (u !== ultima) {
                ultima = u;
                if (vista.visible && vista.que === "espera")
                    vista.cargarInicio();
            }
        }
    }
    Inicio {
        visible: vista.conInicio
        width: vista.anchoContenido
        datos: vista.inicio
        estado: vista.que === "espera" && vista.p ? vista.p.datos : null
        onRevision: id => vista.verRevision(id)
        onProgreso: vista.verProgreso()
        onCampeon: id => vista.verCampeon(id)
    }
    Panel {
        visible: vista.que === "panel"
        width: vista.anchoContenido
        datos: vista.que === "panel" ? vista.p.datos : null
    }
    Seleccion {
        visible: vista.que === "seleccion"
        width: vista.anchoContenido
        datos: vista.que === "seleccion" ? vista.p.datos : null
    }
    Espera {
        visible: vista.que === "espera" && !vista.conInicio
        width: vista.anchoContenido
        datos: vista.que === "espera" && vista.p ? vista.p.datos : null
    }
}
