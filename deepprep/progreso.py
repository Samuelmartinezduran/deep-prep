"""Tu progreso: lo que se repite en tus partidas, cómo va cambiando y un objetivo cada vez. Sin red ni disco.

Cada partida se compara con tu rival de posición de esa misma partida: mismo nivel, misma duración, misma versión. Algo
«se repite» si la diferencia pasa todas estas pruebas; si no, se dice que no se sostiene:

- hay al menos MINIMO partidas en esa posición (las posiciones nunca se mezclan);
- la media está a más de SEGURO errores típicos de cero (con unas diez medidas, el azar solo daría una falsa cada mucho);
- va en el mismo sentido en tus partidas antiguas y en las recientes, y tanto ganando como perdiendo. Lo segundo aparta lo
  que es consecuencia del resultado y no un hábito: quien pierde muere más, pero eso no dice por qué perdió.
"""

import math
import statistics
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from . import analisis as an
from .revision import VENTANA_OBJETIVO_MS
from .tipos import Json, Jugador, Partida, Revision

MINIMO = 20
SEGURO = 3.0
MIN_GRUPO = 8  # de cada mitad (antiguas y recientes, ganadas y perdidas), para fiarse de su sentido
RECIENTES = 20
MAX_BLOQUES = 8
# Un objetivo está conseguido con SEGUIDAS partidas desde que te lo pusiste y CUMPLIDAS de las últimas SEGUIDAS.
SEGUIDAS, CUMPLIDAS = 10, 7
# Para saber cuántas muertes caerían por azar antes de un objetivo rival: se mira la partida a este tiempo de cada una.
ALREDEDOR_S = 150

Valor = Callable[[Partida, Jugador], float | None]


@dataclass(frozen=True)
class Medida:
    id: str
    nombre: str
    valor: Valor
    decimales: int = 1
    menos: bool = False  # mejor cuanto menos
    unidad: str = ""
    solo_jungla: bool = False
    entera: bool = False  # se cuenta de una en una: su objetivo es un número entero
    puede_faltar: bool = False  # sin el dato es que no pasó en toda la partida: su objetivo no se cumple


def _minutos(m: Partida) -> float:
    return max(1.0, float(m["duracion"]) / 60)


def _ch(campo: str, por: float = 1) -> Valor:
    def valor(m: Partida, j: Jugador) -> float | None:
        x = (j.get("ch") or {}).get(campo)
        return None if x is None else x * por

    return valor


def _primer_dragon(m: Partida, j: Jugador) -> float | None:
    """El minuto que marcaba el reloj: a las 10:30, el 10. Así «10 o menos» vale para todo el minuto 10."""
    s = (j.get("ch") or {}).get("earliestDragonTakedown")
    return s // 60 if s else None


def _participacion(m: Partida, j: Jugador) -> float | None:
    del_equipo = sum(x["k"] for x in m["jug"] if x["equipo"] == j["equipo"])
    return 100 * (j["k"] + j["a"]) / del_equipo if del_equipo else None


# Los centinelas puestos no están: dependen del talismán (con la lente se ponen muchos menos), no de cómo juegas.
MEDIDAS = (
    Medida("control", "Centinelas de control comprados", lambda m, j: j["control"], entera=True),
    Medida("vision", "Visión por minuto", lambda m, j: j["vision"] / _minutos(m), 2),
    Medida("muertes", "Muertes", lambda m, j: j["d"], menos=True, entera=True),
    Medida("kp", "Participación en kills", _participacion, 0, unidad="%"),
    Medida("cs", "CS por minuto", lambda m, j: j["cs"] / _minutos(m)),
    Medida("dano", "Daño a campeones por minuto", lambda m, j: j["dano"] / _minutos(m), 0),
    Medida("cs10", "CS de jungla al 10", _ch("jungleCsBefore10Minutes"), 0, solo_jungla=True, entera=True),
    Medida("cangrejos", "Cangrejos", _ch("scuttleCrabKills"), solo_jungla=True, entera=True),
    Medida("dragon", "Minuto del primer dragón", _primer_dragon, 0, menos=True, solo_jungla=True, entera=True, puede_faltar=True),
)
POR_ID = {x.id: x for x in MEDIDAS}


@dataclass(frozen=True)
class _Juego:
    partida: Partida
    yo: Jugador
    rival: Jugador


def _juegos(partidas: Iterable[Partida], cuentas: Collection[str]) -> dict[str, list[_Juego]]:
    """Tus partidas con rival de posición, por posición y de la más antigua a la más reciente."""
    por_pos: dict[str, list[_Juego]] = {}
    for m in sorted(an.validas(partidas), key=lambda x: x["creacion"]):
        yo = next((j for j in m["jug"] if j["puuid"] in cuentas), None)
        if not yo or not yo["pos"]:
            continue
        rival = next((j for j in m["jug"] if j["pos"] == yo["pos"] and j["equipo"] != yo["equipo"]), None)
        if rival:
            por_pos.setdefault(yo["pos"], []).append(_Juego(m, yo, rival))
    return por_pos


def _errores(media: float, valores: Sequence[float]) -> float:
    """A cuántos errores típicos de cero está la media (si todos los valores son iguales, a muchos o a ninguno)."""
    tipico = statistics.stdev(valores) / len(valores) ** 0.5
    return media / tipico if tipico else (0.0 if not media else SEGURO * (1 if media > 0 else -1))


def sostenido(difs: Sequence[float], ganadas: Sequence[bool]) -> int:
    """1 o -1 si la diferencia se repite (ver el principio del módulo), en el sentido que sea; 0 si no se sostiene."""
    if len(difs) < MINIMO:
        return 0
    media = statistics.fmean(difs)
    if abs(_errores(media, difs)) < SEGURO:
        return 0
    signo = 1 if media > 0 else -1
    mitad = len(difs) // 2
    grupos = (
        difs[:mitad],
        difs[mitad:],
        [d for d, g in zip(difs, ganadas, strict=True) if g],
        [d for d, g in zip(difs, ganadas, strict=True) if not g],
    )
    return signo if all(len(g) >= MIN_GRUPO and statistics.fmean(g) * signo > 0 for g in grupos) else 0


def cambio(difs: Sequence[float]) -> int:
    """1 o -1 si tus RECIENTES últimas partidas son claramente distintas de las de antes; 0 si no."""
    antes, ahora = difs[:-RECIENTES], difs[-RECIENTES:]
    if len(antes) < MINIMO:
        return 0
    salto = statistics.fmean(ahora) - statistics.fmean(antes)
    tipico = float(statistics.variance(ahora) / len(ahora) + statistics.variance(antes) / len(antes)) ** 0.5
    if not salto or (tipico and abs(salto) / tipico < SEGURO):
        return 0
    return 1 if salto > 0 else -1


def _bloques(valores: Sequence[float]) -> list[float]:
    """La media de cada tramo de partidas seguidas: hasta MAX_BLOQUES, de MIN_GRUPO partidas o más."""
    n = max(1, min(MAX_BLOQUES, len(valores) // MIN_GRUPO))
    cortes = [round(i * len(valores) / n) for i in range(n + 1)]
    return [statistics.fmean(valores[a:b]) for a, b in pairwise(cortes)]


def _fila(medida: Medida, juegos: Sequence[_Juego]) -> Json | None:
    """Tú frente a tu rival en una medida. En difs y bloques, positivo es siempre a tu favor."""
    tuyos: list[float] = []
    suyos: list[float] = []
    ganadas: list[bool] = []
    for x in juegos:
        a, b = medida.valor(x.partida, x.yo), medida.valor(x.partida, x.rival)
        if a is not None and b is not None:
            tuyos.append(a)
            suyos.append(b)
            ganadas.append(x.yo["gana"])
    if len(tuyos) < MINIMO:
        return None
    signo = -1 if medida.menos else 1
    difs = [signo * (a - b) for a, b in zip(tuyos, suyos, strict=True)]
    return {
        "id": medida.id,
        "nombre": medida.nombre,
        "unidad": medida.unidad,
        "decimales": medida.decimales,
        "n": len(difs),
        "tu": statistics.fmean(tuyos),
        "rival": statistics.fmean(suyos),
        "estado": {1: "favor", -1: "contra", 0: ""}[sostenido(difs, ganadas)],
        "fuerza": abs(_errores(statistics.fmean(difs), difs)),
        "bloques": _bloques(difs),
        "cambio": {1: "mejor", -1: "peor", 0: ""}[cambio(difs)],
    }


# --- las muertes de antes de un objetivo ---------------------------------------------------------------------
def _segundos(mmss: str) -> int:
    m, s = mmss.split(":")
    return int(m) * 60 + int(s)


def _cubierto(desde: float, hasta: float, objetivos: Iterable[int]) -> float:
    """Qué parte de [desde, hasta] está a menos de la ventana de un objetivo rival que viene después."""
    ventana = VENTANA_OBJETIVO_MS / 1000
    total, fin = 0.0, desde
    for o in sorted(objetivos):
        a, b = max(fin, o - ventana), min(hasta, o)
        if b > a:
            total += b - a
            fin = b
    return total / (hasta - desde) if hasta > desde else 0.0


def antes_de_objetivo(revisiones: Iterable[Revision]) -> Json | None:
    """Tus muertes con un objetivo rival justo después, frente a las que caerían ahí por azar.

    Lo esperado sale de la misma partida: qué parte de los minutos de alrededor de cada muerte quedaba justo antes de un
    objetivo rival. Hace falta porque, al final de una partida, casi cualquier momento lo está.
    """
    n = vistas = 0
    esperadas = varianza = 0.0
    for r in revisiones:
        fin = _segundos(r["duracion"])
        rivales = [_segundos(o["t"]) for o in r["objetivos"] if not o["tuyo"]]
        for m in r["muertes"]:
            t = m["ms"] / 1000
            p = _cubierto(max(0.0, t - ALREDEDOR_S), min(float(fin), t + ALREDEDOR_S), rivales)
            n += 1
            vistas += bool(m["perdido"])
            esperadas += p
            varianza += p * (1 - p)
    if n < MINIMO or not varianza:
        return None
    return {"n": n, "vistas": vistas, "azar": esperadas, "sostiene": (vistas - esperadas) / varianza**0.5 >= SEGURO}


# --- el objetivo ---------------------------------------------------------------------------------------------
def _meta(medida: Medida, tu: float, rival: float) -> float:
    """Lo que hacen tus rivales, redondeado a lo que se puede contar. Si al redondear tu media ya llega, un paso más."""
    por: float = 10 ** (0 if medida.entera else medida.decimales)  # no se compran 1,4 centinelas
    meta = round(rival * por)
    if medida.menos and tu * por <= meta:
        meta = math.ceil(tu * por) - 1
    elif not medida.menos and tu * por >= meta:
        meta = math.floor(tu * por) + 1
    return max(meta, 1) / por


def nuevo_objetivo(progreso: Json, pos: str, id_: str, ahora_ms: int) -> Json | None:
    """El objetivo de esa medida: llegar a lo que hacen tus rivales. None si no es algo que tengas en contra."""
    datos = next((p for p in progreso["posiciones"] if p["pos"] == pos), None)
    fila = next((f for f in (datos or {}).get("filas", []) if f["id"] == id_ and f["estado"] == "contra"), None)
    if not fila:
        return None
    return {"pos": pos, "id": id_, "meta": _meta(POR_ID[id_], fila["tu"], fila["rival"]), "desde": ahora_ms}


def _objetivo(guardado: Mapping[str, Any] | None, por_pos: Mapping[str, Sequence[_Juego]]) -> Json | None:
    """Cómo va el objetivo: las partidas en esa posición desde que te lo pusiste, y cuántas lo cumplían antes."""
    medida = POR_ID.get((guardado or {}).get("id", ""))
    if not guardado or not medida:
        return None
    meta = guardado["meta"]
    antes: list[bool] = []
    desde: list[bool] = []
    for x in por_pos.get(guardado["pos"], []):
        v = medida.valor(x.partida, x.yo)
        if v is None and not (medida.puede_faltar and x.yo.get("ch")):
            continue  # Riot no lo dio
        cumple = v is not None and (v <= meta if medida.menos else v >= meta)
        (desde if x.partida["creacion"] >= guardado["desde"] else antes).append(cumple)
    return {
        "pos": guardado["pos"],
        "id": medida.id,
        "nombre": medida.nombre,
        "unidad": medida.unidad,
        "decimales": 0 if medida.entera else medida.decimales,
        "menos": medida.menos,
        "meta": meta,
        "partidas": desde[-RECIENTES:],
        "n": len(desde),
        "v": sum(desde),
        "antes_n": len(antes),
        "antes_v": sum(antes),
        "conseguido": len(desde) >= SEGUIDAS and sum(desde[-SEGUIDAS:]) >= CUMPLIDAS,
    }


def calcular(
    partidas: Iterable[Partida],
    cuentas: Collection[str],
    revisiones: Iterable[Revision | None],
    objetivo: Mapping[str, Any] | None = None,
) -> Json:
    """Tu progreso en cada posición con partidas de sobra (la que más juegas, primero) y cómo va tu objetivo."""
    por_pos = _juegos(partidas, cuentas)
    de_pos: dict[str, list[Revision]] = {}
    ids = {x.partida["id"] for juegos in por_pos.values() for x in juegos}
    for r in revisiones:
        if r and r["id"] in ids:
            de_pos.setdefault(r["pos"], []).append(r)
    posiciones: list[Json] = []
    for pos, juegos in sorted(por_pos.items(), key=lambda x: -len(x[1])):
        if len(juegos) < MINIMO:
            continue
        filas = [f for x in MEDIDAS if pos == "JUNGLE" or not x.solo_jungla if (f := _fila(x, juegos))]
        filas.sort(key=lambda f: -f["fuerza"])
        posiciones.append({"pos": pos, "n": len(juegos), "filas": filas, "objetivos": antes_de_objetivo(de_pos.get(pos, []))})
    return {
        "posiciones": posiciones,
        "minimo": MINIMO,
        "mas": max((len(x) for x in por_pos.values()), default=0),
        "objetivo": _objetivo(objetivo, por_pos),
    }
