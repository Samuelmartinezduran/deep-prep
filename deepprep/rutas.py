"""Los primeros minutos de una partida de Master+, para saber qué lado del mapa conviene: lo que pasó en las cinco
posiciones, no solo en el duelo de tu campeón (eso es duelos.py).

Función pura: de la partida y la línea de tiempo de Riot a un registro pequeño por partida. Va casi en crudo, sin
porcentajes ni zonas, para poder cambiar los cálculos sin volver a pedir las partidas.

Los jugadores van siempre en el mismo orden (PUESTOS): los cinco del equipo azul por posición y los cinco del rojo.
"""

from typing import Any

from .analisis import POSICIONES
from .constantes import DURACION_MINIMA_S, MIN
from .tipos import Json

PUESTOS = [(equipo, pos) for equipo in (100, 200) for pos in POSICIONES]
MINUTOS_ORO = (3, 5, 10)  # 3: antes del primer gank; 10: cómo acaba la línea
MINUTOS_POSICION = range(1, 7)  # por dónde va cada jungla en su primera vuelta
FIN_KILLS = 8 * MIN
NIVELES = range(2, 7)
ESCALA = 100  # las posiciones, en centenas: de sobra para saber la zona y ocupan menos


def extraer(partida: Json, linea: Json) -> Json | None:
    """El registro de una partida de la Grieta, o None si no sirve (corta, rendida pronto o con posiciones sin aclarar).

    c: los diez campeones, en el orden de PUESTOS. g: 1 si gana el azul. v: parche.
    niveles: por jungla (azul, rojo), el segundo en que llega a cada nivel de NIVELES (None si no llega).
    pos: por jungla, [x, y] en centenas en cada minuto de MINUTOS_POSICION.
    oro: por posición, el oro del azul menos el del rojo en cada minuto de MINUTOS_ORO.
    kills: [segundo, x, y, víctima, implicados] hasta FIN_KILLS. La víctima es su puesto (0-9) e implicados, un bit por
    puesto: quien mata, quien asiste y la víctima. Riot no dice quién más estaba cerca.
    """
    info, frames = partida["info"], linea["info"]["frames"]
    jug = info["participants"]
    if info.get("gameDuration", 0) < DURACION_MINIMA_S or any(p.get("gameEndedInEarlySurrender") for p in jug):
        return None
    por_puesto = {(p["teamId"], p.get("teamPosition") or ""): p for p in jug}
    if len(jug) != len(PUESTOS) or any(x not in por_puesto for x in PUESTOS) or len(frames) <= max(MINUTOS_ORO):
        return None
    diez = [por_puesto[x] for x in PUESTOS]
    puesto = {p["participantId"]: i for i, p in enumerate(diez)}
    pids = [p["participantId"] for p in diez]
    junglas = [pids[PUESTOS.index((equipo, "JUNGLE"))] for equipo in (100, 200)]
    niveles, kills = _eventos(frames, puesto)
    n = len(POSICIONES)
    return {
        "c": [p["championId"] for p in diez],
        "g": int(bool(diez[0].get("win"))),
        "v": ".".join(info.get("gameVersion", "").split(".")[:2]),
        "niveles": [[niveles.get((pid, nivel)) for nivel in NIVELES] for pid in junglas],
        "pos": [[_posicion(frames[m], pid) for m in MINUTOS_POSICION] for pid in junglas],
        "oro": [[_oro(frames[m], pids[i]) - _oro(frames[m], pids[i + n]) for m in MINUTOS_ORO] for i in range(n)],
        "kills": kills,
    }


def _eventos(frames: list[Json], puesto: dict[int, int]) -> tuple[dict[tuple[int, int], int], list[list[int]]]:
    """({(pid, nivel): segundo en que llega}, las kills hasta FIN_KILLS)."""
    niveles: dict[tuple[int, int], int] = {}
    kills: list[list[int]] = []
    for f in frames:
        for e in f.get("events", []):
            if e["type"] == "LEVEL_UP":
                niveles.setdefault((e["participantId"], e["level"]), e["timestamp"] // 1000)
            elif e["type"] == "CHAMPION_KILL" and e["timestamp"] < FIN_KILLS:
                victima = puesto[e["victimId"]]
                # Sin asesino (0) si lo remata una torre o un campamento.
                implicados = {puesto[p] for p in (e.get("killerId", 0), *(e.get("assistingParticipantIds") or [])) if p in puesto}
                kills.append(
                    [e["timestamp"] // 1000, *_centenas(e.get("position")), victima, sum(1 << i for i in implicados | {victima})]
                )
    return niveles, kills


def _centenas(posicion: Json | None) -> list[int]:
    p: dict[str, Any] = posicion or {}
    return [p.get("x", 0) // ESCALA, p.get("y", 0) // ESCALA]


def _posicion(frame: Json, pid: int) -> list[int]:
    return _centenas(frame["participantFrames"][str(pid)].get("position"))


def _oro(frame: Json, pid: int) -> int:
    oro: int = frame["participantFrames"][str(pid)].get("totalGold", 0)
    return oro
