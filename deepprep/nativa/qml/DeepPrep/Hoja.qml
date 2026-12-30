import QtQuick
import DeepPrep

// Una pestaña con desplazamiento: la rueda baja unos 100 px por muesca (como el navegador), con una barra fina que se
// puede arrastrar. El contenido va centrado, a lo sumo 1680 px de ancho, con el margen del panel.
Item {
    id: hoja

    property real desp: 0
    readonly property real maxDesp: Math.max(0, cuerpo.height + 32 + 48 - height)
    readonly property real anchoContenido: cuerpo.width
    default property alias contenido: cuerpo.data

    function desplazar(nuevo) {
        animacion.stop();
        desp = Math.max(0, Math.min(maxDesp, nuevo));
    }
    function arriba() {
        desplazar(0);
    }

    // Con el tabulador, lo que coge el foco se tiene que ver. Al volver a la ventana lo coge otra vez lo mismo: ahí no se mueve.
    readonly property Item conFoco: Window.activeFocusItem
    property Item ultimoFoco: null

    onConFocoChanged: {
        if (!conFoco || conFoco === ultimoFoco)
            return;
        ultimoFoco = conFoco;
        let p = conFoco;
        while (p && p !== cuerpo)
            p = p.parent;
        if (!p || !visible)
            return;
        const y = conFoco.mapToItem(hoja, 0, 0).y;
        if (y < 16)
            desplazar(desp + y - 16);
        else if (y + conFoco.height > height - 16)
            desplazar(desp + Math.min(y - 16, y + conFoco.height - height + 16));
    }

    clip: true
    onMaxDespChanged: if (desp > maxDesp)
        desp = maxDesp

    Column {
        id: cuerpo

        x: Math.max(32, (hoja.width - 1680) / 2)
        y: 32 - hoja.desp
        width: Math.min(hoja.width - 64, 1680)
        spacing: 24
    }
    WheelHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: evento => {
            const d = evento.pixelDelta.y !== 0 ? -evento.pixelDelta.y : -evento.angleDelta.y / 120 * 100;
            animacion.to = Math.max(0, Math.min(hoja.maxDesp, (animacion.running ? animacion.to : hoja.desp) + d));
            animacion.restart();
        }
    }
    NumberAnimation {
        id: animacion

        target: hoja
        property: "desp"
        duration: 160
        easing.type: Easing.OutCubic
    }
    Pista {
        anchors.right: parent.right
        height: parent.height
        desp: hoja.desp
        maxDesp: hoja.maxDesp
        onMover: nuevo => hoja.desplazar(nuevo)
    }
}
