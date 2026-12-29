"""En la revisión, la tabla de top o bot frente a lo que pasó: adónde fuiste, quién acabó por delante en cada línea, si
chocasteis los junglas y dónde estaba el rival. Funciones puras.

No dice si la tabla «acertó»: un 55 % que no sale es lo normal en una partida suelta. Eso solo se ve con muchas
(herramientas/validar_lados.py).
"""

from collections.abc import Sequence
from typing import Any

from . import analisis as an
from . import lados
from .calculadora import ARRIBA_ABAJO
from .rutas import ESCALA
from .tipos import Json


def contrastar(tabla: Json | None, ruta: Json | None, equipo: int, nombres: Sequence[str]) -> Json | None:
    """Lo que enseña la revisión, o None si no hay tabla, la partida no vale o la tabla era de otras líneas.

    tabla: la que salió en el panel (calculadora). ruta: los primeros minutos (rutas.extraer). equipo: el tuyo.
    nombres: los de los diez campeones, en el orden de rutas.PUESTOS.
    """
    if not tabla or tabla["poco"] or not ruta:
        return None
    yo = 0 if equipo == 100 else 1
    mios, suyos = _de(nombres, yo), _de(nombres, 1 - yo)
    if any(
        tabla[lado] != {"mios": [mios[i] for i in pos], "suyos": [suyos[i] for i in pos]} for lado, pos in lados.LADOS.items()
    ):
        return None  # las posiciones que se supusieron en la carga no eran esas: hablaba de otros emparejamientos
    signo = 1 if yo == 0 else -1
    mia, suya = (lados.inicio_y_cruce(ruta["pos"][i]) for i in (yo, 1 - yo))
    previstas = {f["id"]: f for f in tabla["filas"]}
    filas = [_con(previstas["linea"], _lineas(ruta, signo)), _con(previstas["choque"], _choque(ruta, yo))]
    if suya and (prevista := previstas.get(f"inicio_{suya[0]}")):
        # Solo la fila de por donde empezó de verdad.
        paso = {lado: {"txt": "estaba ahí" if lado == suya[1] else "no estaba", "tono": ""} for lado in lados.LADOS}
        fila = _con(prevista, paso)
        filas.append(dict(fila, que=f"{tabla['rival']} al 3:00: empezó {ARRIBA_ABAJO[suya[0]]}"))
    return {
        "rival": tabla["rival"],
        "top": tabla["top"],
        "bot": tabla["bot"],
        "al_tres": mia[1] if mia else "",
        "tu": _tu_camino(ruta, yo, mia),
        "filas": filas,
        "ritmo": _ritmo(ruta, signo, tabla),
    }


def _de(nombres: Sequence[str], equipo: int) -> Sequence[str]:
    return nombres[equipo * lados.N : (equipo + 1) * lados.N]


def _con(prevista: Json, paso: Json) -> Json:
    return {"que": prevista["que"], **{lado: dict(prevista[lado], paso=paso[lado]) for lado in lados.LADOS}}


def _tono(x: float) -> str:
    return "bien" if x > 0 else "mal" if x < 0 else ""


def _lineas(ruta: Json, signo: int) -> Json:
    oro = {lado: signo * sum(ruta["oro"][i][lados.ORO_10] for i in pos) for lado, pos in lados.LADOS.items()}
    return {lado: {"txt": f"{an.con_signo(x)} de oro", "tono": _tono(x)} for lado, x in oro.items()}


def _choque(ruta: Json, yo: int) -> Json:
    paso: dict[str, Any] = {lado: {"txt": "no chocasteis", "tono": "suave"} for lado in lados.LADOS}
    if choque := lados.primer_choque(ruta):
        lado, gana_azul = choque
        ganas = bool(gana_azul) == (yo == 0)
        paso[lado] = {"txt": "matasteis primero" if ganas else "mataron primero", "tono": "bien" if ganas else "mal"}
    return paso


def _ritmo(ruta: Json, signo: int, tabla: Json) -> str:
    """'' si un jungla peleó antes de llegar a nivel 4: ya no dice nada de quién limpia más rápido."""
    segundos = lados.ventaja_de_ritmo(ruta)
    if segundos is None:
        return ""
    s = signo * segundos
    cuando = "a la vez" if not s else f"{abs(s)} s {'antes' if s > 0 else 'después'}"
    return f"A nivel 4 llegaste {cuando} (la tabla: antes que {tabla['rival']}, el {tabla['ritmo']['pct']}% de las veces)."


def _tu_camino(ruta: Json, yo: int, mia: tuple[str, str] | None) -> str:
    frases = []
    if mia:
        sigue = "seguías ahí" if mia[0] == mia[1] else f"estabas {ARRIBA_ABAJO[mia[1]]}"
        frases.append(f"Empezaste {ARRIBA_ABAJO[mia[0]]} y al 3:00 {sigue}.")
    gank = _primer_gank(ruta, lados.JUNGLA + yo * lados.N)
    frases.append(
        f"Tu primera kill o asistencia en una línea fue en {gank[1]}, al {an.mmss(gank[0] * 1000)}."
        if gank
        else "Sin kills ni asistencias en una línea antes del 8."
    )
    return " ".join(frases)


def _primer_gank(ruta: Json, puesto: int) -> tuple[int, str] | None:
    for segundo, x, y, victima, implicados in ruta["kills"]:
        donde = an.linea_de_kill(x * ESCALA, y * ESCALA)
        if implicados & 1 << puesto and victima != puesto and donde in an.NOMBRE_LINEA:
            return segundo, donde
    return None
