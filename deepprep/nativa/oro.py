"""El gráfico de la partida: la diferencia de oro entre los dos equipos, minuto a minuto.

La diferencia la guarda cada revisión (revision.revisar, «dif_oro»: un valor por fotograma de la línea de tiempo, al
empezar cada minuto y al acabar). Aquí se prepara para pintarla: tramos, áreas, escala y textos, todo en unidades de
la partida (minutos y oro); la interfaz solo lo escala a píxeles.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

Punto = tuple[float, float]  # (minuto, oro de tu equipo menos el del rival)

# Pasos posibles de la escala del oro: el menor con el que la escala entera cabe en TRAMOS tramos o menos.
PASOS = (500, 1000, 2000, 2500, 5000, 10_000, 20_000)
TRAMOS = 4
IGUALADO = 1000  # menos diferencia que esta al acabar es una partida igualada


def minutos(t: str) -> float:
    """'14:53' -> 14.88."""
    m, _, s = str(t or "0:0").partition(":")
    try:
        return int(m or 0) + int(s or 0) / 60
    except ValueError:
        return 0.0


def puntos(dif: Sequence[int], duracion_min: float) -> list[Punto]:
    """Un punto por fotograma: uno al empezar cada minuto y el último al acabar la partida."""
    pts: list[Punto] = [(float(i), float(v)) for i, v in enumerate(dif)]
    if len(pts) > 1 and 0 < duracion_min < pts[-1][0]:
        pts[-1] = (duracion_min, pts[-1][1])
    return pts


def tramos(pts: Sequence[Punto]) -> tuple[list[list[Punto]], list[list[Punto]]]:
    """La curva partida en tramos por encima y por debajo de 0, que se cortan justo en el 0 (interpolado).

    Así cada tramo se pinta de un color sin que el de un equipo invada el lado del otro.
    """
    arriba: list[list[Punto]] = []
    abajo: list[list[Punto]] = []
    actual: list[Punto] = []
    signo = 0
    for t, v in pts:
        s = (v > 0) - (v < 0)
        if actual and s and signo and s != signo:
            t0, v0 = actual[-1]
            corte = (t0 + (t - t0) * v0 / (v0 - v), 0.0)
            actual.append(corte)
            (arriba if signo > 0 else abajo).append(actual)
            actual = [corte]
        if s:
            signo = s
        actual.append((t, v))
    if actual:
        (arriba if signo >= 0 else abajo).append(actual)
    return arriba, abajo


def areas(tramos_: Iterable[Sequence[Punto]]) -> list[list[Punto]]:
    """Cada tramo cerrado contra el 0: el polígono que se rellena."""
    return [[(tr[0][0], 0.0), *tr, (tr[-1][0], 0.0)] for tr in tramos_ if len(tr) > 1]


def escala(minimo: float, maximo: float) -> tuple[int, int, int]:
    """(abajo, arriba, paso) del eje del oro. No es simétrica: se ajusta a la partida (una partida que se fue a −11k
    no deja medio gráfico vacío por arriba), pero el 0 siempre queda dentro, con al menos un paso a cada lado."""

    def con(paso: int) -> tuple[int, int, int]:
        return min(-paso, math.floor(min(minimo, 0) / paso) * paso), max(paso, math.ceil(max(maximo, 0) / paso) * paso), paso

    for paso in PASOS:
        abajo, arriba, _ = con(paso)
        if (arriba - abajo) / paso <= TRAMOS:
            return abajo, arriba, paso
    return con(PASOS[-1])  # una partida de más de 80k de diferencia: con más tramos


def k(v: float, signo: bool = True) -> str:
    """12400 -> '+12,4k'; -800 -> '−0,8k'; 0 -> '0'. Con el menos tipográfico, como el resto del panel.

    Lo que se queda en «0,0k» al redondear (menos de 50 de oro) es '0', y no «+0k» o «−0k»."""
    if abs(v) < 50:
        return "0"
    miles = abs(v) / 1000
    txt = f"{miles:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "k"
    if not signo:
        return txt
    return ("+" if v > 0 else "−") + txt


def _cambio(dif: Sequence[int], duracion: str) -> tuple[int, bool]:
    """(el minuto que se marca, si el cambio fue ya en el último). El último valor es del final de la partida y no de un
    minuto entero: si solo él es del que acabó por delante, el cambio fue entre el minuto anterior y el final."""
    if len(dif) < 2 or abs(dif[-1]) < IGUALADO:
        return 0, False
    signo = 1 if dif[-1] > 0 else -1
    minuto = next((i + 1 for i in range(len(dif) - 1, -1, -1) if dif[i] * signo <= 0), 0)
    # Al empezar van a 0: «desde el principio» solo si ya en el minuto 1 mandaba el mismo que al final.
    if minuto <= 1:
        return 0, False
    ultimo = min(len(dif) - 2, int(minutos(duracion)) or minuto)  # el último minuto entero antes del final
    return (ultimo, True) if minuto > ultimo else (minuto, False)


def desde(dif: Sequence[int], duracion: str) -> int:
    """El minuto desde el que mandó en oro, sin que el otro volviera, el equipo que acabó por delante. 0 si fue desde el
    principio o si la partida acabó casi igualada. Es el que se marca en el gráfico: nunca pasa del último minuto jugado
    (duracion, 'm:ss'), y si el cambio fue después de él, es ese, el último antes del cambio."""
    return _cambio(dif, duracion)[0]


def resumen(dif: Sequence[int], duracion: str) -> str:
    """La partida en una frase: desde cuándo mandó un equipo en oro. Solo lo que dicen las cifras, no por qué."""
    if len(dif) < 2:
        return ""
    final = dif[-1]
    if abs(final) < IGUALADO:
        return f"La partida acabó casi igualada en oro ({k(final)})."
    minuto, al_final = _cambio(dif, duracion)
    lado = "por delante" if final > 0 else "por detrás"
    if al_final:
        return f"En el último minuto, tu equipo se puso {lado} en oro y acabó a {k(final)}."
    cuando = f"Desde el minuto {minuto}" if minuto else "Desde el principio"
    return f"{cuando}, tu equipo fue siempre {lado} en oro y acabó a {k(final)}."


def antes_de_objetivo(muertes: Sequence[Mapping[str, Any]], objetivos: Sequence[Mapping[str, Any]]) -> str:
    """Cuántas de tus muertes fueron justo antes de un objetivo rival (no que lo costaran: eso no se sabe); nada si no fue
    ninguna. Si varias fueron antes del mismo, lo dice: dos muertes no son dos objetivos."""
    caras = [m for m in muertes if m.get("perdido")]
    if not caras:
        return ""
    if len(muertes) == 1:
        return "Tu única muerte fue justo antes de un objetivo rival."
    rivales = sorted((minutos(o["t"]), o["nombre"]) for o in objetivos if not o["tuyo"])
    # Las larvas van de una en una, pero son un solo objetivo.
    cuales = {
        nombre if nombre == "Larvas" else t
        for m in caras
        for t, nombre in [next((o for o in rivales if o[0] >= minutos(m["t"])), (0.0, ""))]
    }
    mismo = "" if len(cuales) == len(caras) else ", el mismo" if len(cuales) == 1 else f" ({len(cuales)} objetivos en total)"
    fueron = "fue" if len(caras) == 1 else "fueron"
    return f"{len(caras)} de tus {len(muertes)} muertes {fueron} justo antes de un objetivo rival{mismo}."


def grafico(
    dif: Sequence[int], duracion: str, objetivos: Sequence[Mapping[str, Any]], muertes: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Todo lo que pinta el gráfico de la partida, en unidades de la partida.

    objetivos y muertes: los de la revisión (con su minuto como 'm:ss'), para las marcas y el detalle al pasar el ratón.
    """
    fin = max(minutos(duracion), 1.0)
    pts = puntos(dif, fin)
    if pts:
        fin = max(fin, pts[-1][0])
    valores = [v for _, v in pts] or [0.0]
    abajo, arriba, paso = escala(min(valores), max(valores))
    por_delante, por_detras = tramos(pts)
    ultimo = pts[-1][1] if pts else 0.0
    return {
        "fin": fin,
        "abajo": abajo,
        "arriba": arriba,
        "marcas_y": [{"v": v, "txt": k(v)} for v in range(arriba, abajo - 1, -paso)],
        "marcas_x": list(range(0, int(fin) + 1, 5)),
        "puntos": [[t, v, k(v)] for t, v in pts],  # con su texto, para el detalle al pasar el ratón
        "tramos_arriba": [[[t, v] for t, v in tr] for tr in por_delante],
        "tramos_abajo": [[[t, v] for t, v in tr] for tr in por_detras],
        "areas_arriba": [[[t, v] for t, v in a] for a in areas(por_delante)],
        "areas_abajo": [[[t, v] for t, v in a] for a in areas(por_detras)],
        "final": {"v": ultimo, "txt": k(ultimo)},
        "objetivos": [
            {
                "t": minutos(o["t"]),
                "txt": o["t"],
                "nombre": o["nombre"],
                "tuyo": bool(o["tuyo"]),
                "participaste": bool(o.get("participaste")),
            }
            for o in objetivos
        ],
        "muertes": [
            {
                "t": minutos(m["t"]),
                "txt": m["t"],
                "asesino": m["asesino"],
                "cara": bool(m.get("perdido")),
                "perdido": m.get("perdido") or "",
            }
            for m in muertes
        ],
    }
