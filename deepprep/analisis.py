"""Cálculos sobre partidas y líneas de tiempo. Funciones puras: no tocan red ni disco."""

import itertools
import statistics
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from .constantes import COLAS_GRIETA, DIA_MS, MIN
from .tipos import Etiqueta, Json, Jugador, Linea, Partida, Registro, Tarjeta

Juego = tuple[Partida, Jugador]  # una partida y el jugador que interesa en ella
ConLinea = tuple[Partida, Jugador, Linea]  # lo mismo, con la línea de tiempo de esa partida
RolesCampeon = Mapping[int, Mapping[str, float]]  # campeón -> {posición: frecuencia}

POSICIONES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
NOMBRE_POS = {"TOP": "top", "JUNGLE": "jungla", "MIDDLE": "mid", "BOTTOM": "ADC", "UTILITY": "support"}
NOMBRE_LINEA = {"top": "top", "mid": "mid", "bot": "bot"}
LINEA_DE = {"TOP": "top", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "bot"}  # la línea en la que se juega cada posición
SMITE = 11
CAMPO_LINEA = "laningPhaseGoldExpAdvantage"
# Kills en solitario por partida a partir de las cuales un jugador destaca en su rol
# (medido en Diamante-Master: la mediana es 2 en top y mid, 1 en jungla, 0 en bot).
UMBRAL_SOLO = {"TOP": 3.5, "MIDDLE": 3.5, "JUNGLE": 2.5, "BOTTOM": 2.5, "UTILITY": 1.5}
# Suma de maestría de todos los campeones por debajo de la cual la cuenta se considera recién hecha.
MAESTRIA_CUENTA_NUEVA = 200000
# Muertes antes del 15 de un jugador normal en esas partidas.
MUERTES15_NORMAL = 3.0

# Campos de "challenges" que se conservan de cada jugador al guardar una partida.
CH_CAMPOS = (
    "laningPhaseGoldExpAdvantage",
    "earlyLaningPhaseGoldExpAdvantage",
    "maxCsAdvantageOnLaneOpponent",
    "soloKills",
    "killParticipation",
    "teamDamagePercentage",
    "takedownsFirstXMinutes",
    "killsOnLanersEarlyJungleAsJungler",
    "junglerKillsEarlyJungle",
    "enemyJungleMonsterKills",
    "jungleCsBefore10Minutes",
    "initialBuffCount",
    "initialCrabCount",
    "scuttleCrabKills",
    "earliestDragonTakedown",
    "dragonTakedowns",
    "voidMonsterKill",
    "riftHeraldTakedowns",
    "baronTakedowns",
    "epicMonsterSteals",
    "buffsStolen",
)


# --- reducción de las respuestas de Riot ---------------------------------------------
def reducir_partida(m: Json) -> Partida:
    """Se queda con lo que usa el panel (una partida completa pesa ~80 KB)."""
    info = m["info"]
    duracion = info.get("gameDuration", 0)
    jug: list[Jugador] = []
    for p in info["participants"]:
        ch = p.get("challenges") or {}
        jug.append(
            {
                "puuid": p.get("puuid", ""),
                "nombre": p.get("riotIdGameName") or p.get("summonerName", ""),
                "tag": p.get("riotIdTagline", ""),
                "pid": p["participantId"],
                "equipo": p["teamId"],
                "campeon": p["championId"],
                "pos": p.get("teamPosition") or "",
                "gana": bool(p.get("win")),
                "k": p.get("kills", 0),
                "d": p.get("deaths", 0),
                "a": p.get("assists", 0),
                "cs": p.get("totalMinionsKilled", 0) + p.get("neutralMinionsKilled", 0),
                "oro": p.get("goldEarned", 0),
                "dano": p.get("totalDamageDealtToChampions", 0),
                "vision": p.get("visionScore", 0),
                "wards": p.get("wardsPlaced", 0),
                "control": p.get("visionWardsBoughtInGame", 0),
                "s1": p.get("summoner1Id", 0),
                "s2": p.get("summoner2Id", 0),
                "ch": {k: round(ch[k], 3) for k in CH_CAMPOS if isinstance(ch.get(k), (int, float))},
            }
        )
    equipos: dict[str, Json] = {}
    for t in info.get("teams", []):
        obj = t.get("objectives", {})
        equipos[str(t["teamId"])] = {
            "gana": bool(t.get("win")),
            "obj": {k: [bool(v.get("first")), v.get("kills", 0)] for k, v in obj.items()},
        }
    remake = duracion < 300 or any(p.get("gameEndedInEarlySurrender") for p in info["participants"])
    return {
        "id": m["metadata"]["matchId"],
        "creacion": info.get("gameCreation", 0),
        "duracion": duracion,
        "cola": info.get("queueId", 0),
        "mapa": info.get("mapId", 0),
        "remake": bool(remake),
        "equipos": equipos,
        "jug": jug,
    }


def reducir_linea(t: Json) -> Linea:
    """De la línea de tiempo (~850 KB) guarda posiciones y oro por minuto hasta el 15, kills y monstruos."""
    info = t["info"]
    pos, est = estado_por_minuto(info["frames"][:16])
    kills: list[list[Any]] = []
    monstruos: list[list[Any]] = []
    for f in info["frames"]:
        for e in f.get("events", []):
            if e["type"] == "CHAMPION_KILL" and e["timestamp"] < 20 * MIN:
                kills.append(kill_reducida(e))
            elif e["type"] == "ELITE_MONSTER_KILL":
                monstruos.append(monstruo_reducido(e))
    return {
        "id": t["metadata"]["matchId"],
        "pids": {p["puuid"]: p["participantId"] for p in info.get("participants", [])},
        "pos": pos,
        "est": est,
        "kills": kills,
        "monstruos": monstruos,
    }


def estado_por_minuto(frames: list[Json]) -> tuple[dict[str, list[list[int]]], dict[str, list[list[int]]]]:
    """({pid: [[x, y], ...]}, {pid: [[oro, experiencia, CS, nivel], ...]}): un elemento por minuto de los frames dados."""
    pos: dict[str, list[list[int]]] = {}
    est: dict[str, list[list[int]]] = {}
    for f in frames:
        for pid, pf in f.get("participantFrames", {}).items():
            p = pf.get("position") or {}
            pos.setdefault(pid, []).append([p.get("x", 0), p.get("y", 0)])
            est.setdefault(pid, []).append(
                [
                    pf.get("totalGold", 0),
                    pf.get("xp", 0),
                    pf.get("minionsKilled", 0) + pf.get("jungleMinionsKilled", 0),
                    pf.get("level", 1),
                ]
            )
    return pos, est


def diferencia_oro(est: Mapping[str, Sequence[Sequence[int]]], equipo_de: Mapping[int, int], mi_equipo: int) -> list[int]:
    """Oro de tu equipo menos el del rival en cada fotograma de la línea de tiempo (uno al empezar cada minuto y el
    último al acabar). est: el de estado_por_minuto; equipo_de: {pid: 100 o 200}."""
    n = max((len(filas) for filas in est.values()), default=0)
    dif = [0] * n
    for pid, filas in est.items():
        signo = 1 if equipo_de.get(int(pid)) == mi_equipo else -1
        for i, fila in enumerate(filas):
            dif[i] += signo * int(fila[0])
    return dif


def kill_reducida(e: Json) -> list[Any]:
    """[ms, x, y, asesino, víctima, asistentes] de un evento CHAMPION_KILL."""
    p = e.get("position") or {}
    return [
        e["timestamp"],
        p.get("x", 0),
        p.get("y", 0),
        e.get("killerId", 0),
        e.get("victimId", 0),
        e.get("assistingParticipantIds") or [],
    ]


def monstruo_reducido(e: Json) -> list[Any]:
    """[ms, tipo, subtipo, quién lo mata, su equipo] de un evento ELITE_MONSTER_KILL."""
    return [
        e["timestamp"],
        e.get("monsterType", ""),
        e.get("monsterSubType") or "",
        e.get("killerId", 0),
        e.get("killerTeamId", 0),
    ]


# --- utilidades ------------------------------------------------------------------------
def num(x: float, decimales: int = 1) -> str:
    return f"{x:.{decimales}f}".replace(".", ",")


def mmss(ms: float) -> str:
    s = int(ms // 1000)
    return f"{s // 60}:{s % 60:02d}"


def media(valores: Iterable[float]) -> float:
    valores = list(valores)
    return sum(valores) / len(valores) if valores else 0.0


def jugador_en(partida: Partida, puuid: str | None) -> Jugador | None:
    jugadores: list[Jugador] = partida["jug"]
    for j in jugadores:
        if j["puuid"] == puuid:
            return j
    return None


def validas(partidas: Iterable[Partida]) -> list[Partida]:
    """Partidas de la Grieta que no son remake."""
    return [m for m in partidas if not m["remake"] and m["cola"] in COLAS_GRIETA]


def equipo_de_pid(pid: int | str) -> int:
    return 100 if int(pid) <= 5 else 200


# La Grieta es simétrica respecto al centro: lo que pasa en un lado se lleva al otro con esto.
SUMA_X, SUMA_Y = 14740, 14820
# Minutos del mapa de posiciones del jungla rival (primer clear y primeros movimientos).
MAPA_MINUTOS = (2, 3, 4, 5, 6)


def espejo(x: int, y: int) -> tuple[int, int]:
    return SUMA_X - x, SUMA_Y - y


def mapa_posiciones(con_linea: Iterable[tuple[object, Jugador, Linea]], equipo_ahora: int) -> dict[str, list[list[int]]]:
    """{minuto: [[x, y], ...]} de un jugador en sus partidas, todas llevadas al lado del mapa que le toca hoy."""
    mapa: dict[str, list[list[int]]] = {}
    for _, j, l in con_linea:
        pos = l["pos"].get(str(j["pid"])) or []
        girar = equipo_de_pid(j["pid"]) != equipo_ahora
        for m in MAPA_MINUTOS:
            if len(pos) > m and any(pos[m]):
                x, y = espejo(*pos[m]) if girar else pos[m]
                mapa.setdefault(str(m), []).append([x, y])
    return mapa


# --- geografía del mapa ------------------------------------------------------------------
# Coordenadas de 0 a ~15000; base azul abajo a la izquierda, base roja arriba a la derecha.
_R2 = 2**0.5


def _diagonales(x: float, y: float) -> tuple[float, float]:
    """Distancia con signo a la línea de mid (positivo = lado superior) y al río (positivo = mitad roja)."""
    return (y - x) / _R2, (x + y - 14900) / _R2


def _en_base(x: float, y: float) -> bool:
    return (x < 3800 and y < 3800) or (x > 11000 and y > 11000)


def zona(x: float, y: float) -> tuple[str, str, int]:
    """Devuelve (tipo, lado, mitad): tipo base/top/mid/bot/rio/jungla, lado 'sup'/'inf', mitad 100/200."""
    d_mid, d_rio = _diagonales(x, y)
    lado = "sup" if d_mid > 0 else "inf"
    mitad = 100 if d_rio < 0 else 200
    if _en_base(x, y):
        tipo = "base"
    elif (x < 2300 and y > 3800) or (y > 12500 and x < 11000):
        tipo = "top"
    elif (y < 2300 and x > 3800) or (x > 12500 and y < 11000):
        tipo = "bot"
    elif abs(d_mid) < 1000:
        tipo = "mid"
    elif abs(d_rio) < 900:
        tipo = "rio"
    else:
        tipo = "jungla"
    return tipo, lado, mitad


def linea_de_kill(x: float, y: float) -> str:
    """Línea a la que pertenece una kill, con bandas más anchas que zona() porque los ganks acaban fuera de la calle."""
    d_mid, _ = _diagonales(x, y)
    if _en_base(x, y):
        return "base"
    if (x < 3300 and y > 5000) or (y > 11500 and x < 9800):
        return "top"
    if (y < 3300 and x > 5000) or (x > 11500 and y < 9800):
        return "bot"
    if abs(d_mid) < 1600:
        return "mid"
    return "jungla"


def lado_del_buff(buff: str, equipo: int) -> str:
    """En qué lado del mapa cae cada buff según el equipo: el azul del equipo azul está arriba, el del rojo abajo."""
    arriba = (buff == "azul") == (equipo == 100)
    return "sup" if arriba else "inf"


def inicio_jungla(linea: Linea, pid: int) -> str | None:
    """Buff por el que empieza el jungla ('rojo', 'azul'), 'invade' o None si no se puede saber.

    Al 1:00 el jungla está parado en su primer campo; al 2:00 ya va por el tercero y
    cruzando mid, así que ese minuto solo sirve de respaldo.
    """
    equipo = equipo_de_pid(pid)
    pos = linea["pos"].get(str(pid)) or []
    for minuto in (1, 2):
        if len(pos) <= minuto:
            continue
        tipo, lado, mitad = zona(*pos[minuto])
        if tipo != "jungla":
            continue
        if mitad != equipo:
            return "invade"
        return "azul" if lado == lado_del_buff("azul", equipo) else "rojo"
    return None


def lado_al(linea: Linea, pid: int, minuto: int) -> str | None:
    """Lado del mapa ('sup'/'inf') en el que está el jugador en ese minuto, o None si está en base."""
    pos = linea["pos"].get(str(pid)) or []
    if len(pos) <= minuto:
        return None
    tipo, lado, _ = zona(*pos[minuto])
    return None if tipo == "base" else lado


def primer_gank(linea: Linea, pid: int | str) -> tuple[int, str] | None:
    """(ms, línea) de la primera kill o asistencia del jugador en una línea antes del minuto 10."""
    pid = int(pid)
    for t, x, y, asesino, _victima, asistentes in linea["kills"]:
        if t >= 10 * MIN:
            break
        if pid != asesino and pid not in asistentes:
            continue
        donde = linea_de_kill(x, y)
        if donde in NOMBRE_LINEA:
            return t, donde
    return None


def muertes_antes(linea: Linea, pid: int | str, minuto: int) -> int:
    pid = int(pid)
    return sum(1 for k in linea["kills"] if k[4] == pid and k[0] < minuto * MIN)


def oro_al(linea: Linea, pid: int, minuto: int) -> int | None:
    est = linea["est"].get(str(pid)) or []
    oro: int | None = est[minuto][0] if len(est) > minuto else None
    return oro


# --- roles en la partida en vivo ----------------------------------------------------------
def asignar_roles(
    equipo: list[Json],
    roles_campeon: RolesCampeon,
    historiales: dict[str, Counter[str]] | None = None,
    fijos: Mapping[int, str] | None = None,
) -> list[str]:
    """Reparte las cinco posiciones entre los cinco jugadores de un equipo.

    equipo: lista de dicts con 'campeon', 's1', 's2' y 'puuid'.
    roles_campeon: {campeon: {posición: frecuencia}}.
    historiales: {puuid: Counter de posiciones recientes} (opcional, afina el reparto).
    fijos: {índice en 'equipo': posición} que se respetan (la tuya, cuando se sabe).
    Devuelve una lista de posiciones en el mismo orden que 'equipo'.
    """
    if len(equipo) != 5:
        return [""] * len(equipo)
    historiales = historiales or {}
    fijos = fijos or {}

    def puntos(j: Json, pos: str) -> float:
        tasas = roles_campeon.get(j["campeon"]) or {}
        total = sum(tasas.values())
        s: float = tasas.get(pos, 0) / total if total else 0.2
        if pos == "JUNGLE":
            s += 2.0 if SMITE in (j.get("s1"), j.get("s2")) else -2.0
        hist = historiales.get(j.get("puuid") or "")
        if hist:
            jugadas = sum(hist.values())
            if jugadas:
                s += 0.6 * hist.get(pos, 0) / jugadas
        return s

    tabla = [[puntos(j, pos) + (100.0 if fijos.get(i) == pos else 0.0) for pos in POSICIONES] for i, j in enumerate(equipo)]
    mejor = max(itertools.permutations(range(5)), key=lambda perm: sum(tabla[i][perm[i]] for i in range(5)))
    return [POSICIONES[mejor[i]] for i in range(5)]


def rival_probable(rivales: list[int], pos: str, roles_campeon: RolesCampeon) -> int | None:
    """En la selección no se ven las posiciones rivales: el que más se juega en esa posición.

    Con los cinco elegidos se reparten las posiciones entre todos; con menos, gana el más típico de la
    posición si al menos un 30% de sus partidas son ahí.
    """
    if not rivales or not pos:
        return None
    if len(rivales) == 5:
        reparto = asignar_roles([{"campeon": c} for c in rivales], roles_campeon)
        return next((c for c, p in zip(rivales, reparto, strict=True) if p == pos), None)

    def cuota(c: int) -> float:
        tasas = roles_campeon.get(c) or {}
        total = sum(tasas.values())
        return tasas.get(pos, 0) / total if total else 0

    mejor = max(rivales, key=cuota)
    return mejor if cuota(mejor) >= 0.3 else None


# --- resumen de un jugador ------------------------------------------------------------------
def resumen_jugador(puuid: str, partidas: list[Partida], campeon: int, lineas: dict[str, Linea] | None = None) -> Json:
    """Estadísticas de un jugador sobre su muestra de partidas recientes (la más reciente primero)."""
    lineas = lineas or {}
    juegos: list[Juego] = [(m, j) for m in validas(partidas) if (j := jugador_en(m, puuid))]
    n = len(juegos)
    res: Json = {"n": n, "v": sum(1 for _, j in juegos if j["gana"]), "racha": [j["gana"] for _, j in juegos[:10]]}
    racha = 0
    for _, j in juegos:
        if j["gana"] != juegos[0][1]["gana"]:
            break
        racha += 1 if j["gana"] else -1
    res["racha_actual"] = racha

    con = [j for _, j in juegos if j["campeon"] == campeon]
    res["camp"] = {
        "n": len(con),
        "v": sum(1 for j in con if j["gana"]),
        "kda": [media(j[c] for j in con) for c in ("k", "d", "a")] if con else None,
    }
    res["roles"] = dict(Counter(j["pos"] for _, j in juegos if j["pos"]))
    res["kda"] = [media(j[c] for _, j in juegos) for c in ("k", "d", "a")] if n else None

    def ch(campo: str, lista: list[Juego] | None = None) -> list[float]:
        return [j["ch"][campo] for _, j in (lista or juegos) if campo in j["ch"]]

    res["linea"] = _ventaja_de_linea(juegos)
    res["solo"] = media(ch("soloKills"))
    res["kp"] = media(ch("killParticipation"))
    res["dano_pct"] = media(ch("teamDamagePercentage"))
    res["ultima"] = juegos[0][0]["creacion"] if juegos else 0

    tempranas = []
    for m, j in juegos:
        tl = lineas.get(m["id"])
        if tl:
            tempranas.append(muertes_antes(tl, j["pid"], 15))
    res["muertes15"] = {"n": len(tempranas), "media": media(tempranas)}
    return res


def _ventaja_de_linea(juegos: Iterable[Juego]) -> dict[str, int]:
    """En cuántas partidas sacó ventaja clara en la fase de líneas (v) y en cuántas se la sacaron (d), de n.

    Riot solo la marca cuando es clara (~15% de las partidas), así que «perder línea» se lee en la marca del rival
    directo.
    """
    linea = {"n": 0, "v": 0, "d": 0}
    for m, j in juegos:
        rival = _rival_directo(m, j)
        if not j["pos"] or not rival or CAMPO_LINEA not in j["ch"]:
            continue
        linea["n"] += 1
        linea["v"] += int(j["ch"][CAMPO_LINEA] >= 1)
        linea["d"] += int(rival["ch"].get(CAMPO_LINEA, 0) >= 1)
    return linea


def _rival_directo(m: Partida, j: Jugador) -> Jugador | None:
    """El de la misma posición en el otro equipo."""
    return next((r for r in m["jug"] if r["pos"] == j["pos"] and r["equipo"] != j["equipo"]), None)


def rol_principal(res: Json) -> str:
    roles: dict[str, int] = res.get("roles") or {}
    return max(roles, key=lambda r: roles[r]) if roles else ""


def fuera_de_rol(res: Json, rol: str) -> bool:
    """Con muestra suficiente, el rol de hoy aparece en menos del 15% de sus partidas."""
    roles = res.get("roles") or {}
    total = sum(roles.values())
    return bool(rol) and total >= 8 and roles.get(rol, 0) / total < 0.15


def etiquetas(res: Json, rol: str, maestria: Json | None, ahora_ms: int) -> list[Etiqueta]:
    """Etiquetas cortas del jugador. tono: 'fuerte', 'flojo' o 'neutro' (sobre el jugador, no sobre ti)."""
    out: list[Etiqueta] = []
    n = res["n"]
    camp = res["camp"]
    puntos = (maestria or {}).get("championPoints")
    ultimo_uso = (maestria or {}).get("lastPlayTime")
    total = (maestria or {}).get("total")

    if n >= 8 and camp["n"] / n >= 0.6:
        out.append({"t": "OTP", "tono": "fuerte", "d": f"{camp['n']} de sus últimas {n} con este campeón"})
    elif puntos is not None and puntos >= 300000:
        out.append({"t": "Main", "tono": "fuerte", "d": f"{puntos // 1000}k de maestría"})
    # Con poca maestría en toda la cuenta, que tenga poca en este campeón no dice nada.
    if total is not None and total < MAESTRIA_CUENTA_NUEVA:
        out.append(
            {
                "t": "Cuenta nueva",
                "tono": "neutro",
                "d": f"{total // 1000}k de maestría entre todos sus campeones: posible cuenta secundaria",
            }
        )
    elif puntos is not None and puntos < 5000 and camp["n"] <= 1:
        out.append({"t": "Primera vez", "tono": "flojo", "d": f"{puntos} puntos de maestría"})
    elif puntos is not None and puntos < 25000 and camp["n"] <= 2:
        out.append({"t": "Poco rodado", "tono": "flojo", "d": f"{puntos // 1000}k de maestría"})
    if ultimo_uso and puntos and puntos >= 25000:
        dias = (ahora_ms - ultimo_uso) / DIA_MS
        if dias >= 30:
            out.append({"t": "Oxidado", "tono": "flojo", "d": f"{int(dias)} días sin jugarlo"})
    if fuera_de_rol(res, rol):
        principal = NOMBRE_POS.get(rol_principal(res), "?")
        out.append({"t": "Fuera de rol", "tono": "flojo", "d": f"suele jugar {principal}"})
    if res["racha_actual"] >= 3:
        out.append({"t": f"Racha +{res['racha_actual']}", "tono": "fuerte", "d": "victorias seguidas"})
    elif res["racha_actual"] <= -3:
        out.append({"t": f"Racha {res['racha_actual']}", "tono": "flojo", "d": "derrotas seguidas"})
    linea = res["linea"]
    if rol != "JUNGLE" and linea["n"] >= 5:
        if linea["v"] / linea["n"] >= 0.4 and linea["v"] > linea["d"]:
            out.append({"t": "Gana línea", "tono": "fuerte", "d": f"saca ventaja clara en {linea['v']} de {linea['n']}"})
        elif linea["d"] / linea["n"] >= 0.4 and linea["d"] > linea["v"]:
            out.append({"t": "Pierde línea", "tono": "flojo", "d": f"le sacan ventaja clara en {linea['d']} de {linea['n']}"})
    m15 = res["muertes15"]
    if m15["n"] >= 3 and m15["media"] >= MUERTES15_NORMAL + 1.5:
        out.append({"t": "Muere pronto", "tono": "flojo", "d": f"{num(m15['media'])} muertes antes del 15"})
    return out


def premades(equipo: list[str], muestras: dict[str, list[Partida]]) -> dict[str, int]:
    """Parejas o grupos que vienen juntos: comparten equipo en 2 o más partidas recientes.

    equipo: lista de puuids del mismo equipo. muestras: {puuid: [partidas]}.
    Devuelve {puuid: número de grupo}.
    """
    juntos: Counter[tuple[str, str]] = Counter()
    vistas: set[str] = set()
    for puuid in equipo:
        for m in muestras.get(puuid, []):
            if m["id"] in vistas:
                continue
            vistas.add(m["id"])
            por_equipo: dict[int, list[str]] = {}
            for j in m["jug"]:
                if j["puuid"] in equipo:
                    por_equipo.setdefault(j["equipo"], []).append(j["puuid"])
            for grupo in por_equipo.values():
                for a, b in itertools.combinations(sorted(grupo), 2):
                    juntos[(a, b)] += 1
    padre = {p: p for p in equipo}

    def raiz(p: str) -> str:
        while padre[p] != p:
            p = padre[p]
        return p

    for (a, b), veces in juntos.items():
        if veces >= 2:
            padre[raiz(a)] = raiz(b)
    grupos: dict[str, list[str]] = {}
    for p in equipo:
        grupos.setdefault(raiz(p), []).append(p)
    out: dict[str, int] = {}
    for i, miembros in enumerate(g for g in grupos.values() if len(g) > 1):
        for p in miembros:
            out[p] = i + 1
    return out


def _juegos_en(
    puuid: str, partidas: list[Partida], lineas: dict[str, Linea], campeon: int, pos: str
) -> tuple[list[Juego], list[Juego], list[ConLinea]]:
    """Sus partidas en esa posición: (todas, con ese campeón, las que tienen la línea de tiempo bajada)."""
    juegos: list[Juego] = [(m, j) for m in validas(partidas) if (j := jugador_en(m, puuid)) and j["pos"] == pos]
    con_campeon = [(m, j) for m, j in juegos if j["campeon"] == campeon]
    con_linea = [(m, j, lineas[m["id"]]) for m, j in juegos if m["id"] in lineas]
    return juegos, con_campeon, con_linea


# --- perfil del jungla rival ---------------------------------------------------------------
def perfil_jungla(puuid: str, partidas: list[Partida], lineas: dict[str, Linea], campeon: int, equipo_ahora: int) -> Json:
    """Tendencias de un jungla a partir de sus partidas de jungla y de sus líneas de tiempo.

    Devuelve datos crudos y 'tarjetas' ya redactadas para el panel.
    'tono' va desde tu punto de vista: 'ojo' es algo de lo que cuidarte, 'bien' algo que te favorece.
    """
    juegos, con_campeon, con_linea = _juegos_en(puuid, partidas, lineas, campeon, "JUNGLE")
    perfil: Json = {
        "n": len(juegos),
        "n_campeon": len(con_campeon),
        "n_lineas": len(con_linea),
        "tarjetas": [],
        "ganks": {},
        "snowball": None,
    }
    tarjetas = perfil["tarjetas"]
    if not juegos:
        return perfil
    perfil["mapa"] = mapa_posiciones(con_linea, equipo_ahora)

    tarjeta, inicio = _inicio_del_clear(con_linea, equipo_ahora)
    if tarjeta:
        tarjetas.append(tarjeta)
        perfil["inicio"] = inicio
    if con_linea:
        tarjeta, perfil["ganks"] = _primer_gank_con_premio(con_linea)
        tarjetas.append(tarjeta)
    lados, pisa = _early(con_linea)
    tarjeta = _lado_del_early(lados)
    if tarjeta:
        tarjetas.append(tarjeta)
    if con_linea:
        tarjeta, perfil["invade"] = _invades(juegos, con_linea, pisa)
        tarjetas.append(tarjeta)
    tarjetas.append(_objetivos(juegos))
    tarjeta, perfil["snowball"] = _si_se_adelanta(juegos, con_campeon, con_linea)
    tarjetas.append(tarjeta)
    tarjeta = _muertes_tempranas(con_linea)
    if tarjeta:
        tarjetas.append(tarjeta)
    return perfil


def _inicio_del_clear(con_linea: list[ConLinea], equipo_ahora: int) -> tuple[Tarjeta | None, Json | None]:
    """Por qué buff empieza y si al 3:00 ya ha cruzado de lado: (tarjeta, resumen), o (None, None) sin datos."""
    inicios: Counter[str] = Counter()
    cruza: list[bool] = []  # ¿al 3:00 está en el lado contrario al de su primer buff?
    for _, j, l in con_linea:
        buff = inicio_jungla(l, j["pid"])
        if not buff:
            continue
        inicios[buff] += 1
        al_tres = lado_al(l, j["pid"], 3)
        if buff != "invade" and al_tres:
            cruza.append(al_tres != lado_del_buff(buff, equipo_de_pid(j["pid"])))
    total_inicios = sum(inicios.values())
    buff, veces = max(((b, inicios[b]) for b in ("rojo", "azul")), key=lambda x: x[1])
    if total_inicios < 2 or not veces:
        return None, None
    lado = lado_del_buff(buff, equipo_ahora)
    nombre = {"sup": "superior", "inf": "inferior"}
    marcado = veces / total_inicios >= 0.7
    detalle = f"Hoy su {buff} cae en el lado {nombre[lado]}."
    if len(cruza) >= 2:
        if sum(cruza) / len(cruza) >= 0.6:
            otro = "inf" if lado == "sup" else "sup"
            detalle += f" Al 3:00 ya ha cruzado al lado {nombre[otro]} en {sum(cruza)} de {len(cruza)}."
        else:
            detalle += f" Al 3:00 sigue en el lado de su primer buff en {len(cruza) - sum(cruza)} de {len(cruza)}."
    if inicios["invade"]:
        detalle += f" Empezó en jungla rival en {inicios['invade']}."
    tarjeta: Tarjeta = {
        "titulo": "Inicio",
        "valor": f"{buff.capitalize()} en {veces} de {total_inicios}",
        "detalle": detalle if marcado else "Sin patrón claro. " + detalle,
        "tono": "neutro",
    }
    return tarjeta, {"buff": buff, "veces": veces, "n": total_inicios, "lado": lado, "marcado": marcado}


def _primer_gank_con_premio(con_linea: list[ConLinea]) -> tuple[Tarjeta, dict[str, int]]:
    """(tarjeta, {línea: veces}) de la primera kill o asistencia en una línea antes del 10, en cada partida."""
    ganks = [g for g in (primer_gank(l, j["pid"]) for _, j, l in con_linea) if g]
    por_linea = Counter(g[1] for g in ganks)
    if not ganks:
        tarjeta: Tarjeta = {
            "titulo": "Primer gank",
            "valor": "Ninguno antes del 10",
            "detalle": f"En {len(con_linea)} partidas no sacó kill ni asistencia en línea antes del 10.",
            "tono": "bien",
        }
        return tarjeta, dict(por_linea)
    mediana = statistics.median(g[0] for g in ganks)
    reparto = " · ".join(f"{l} {por_linea[l]}" for l in ("top", "mid", "bot") if por_linea[l])
    tarjeta = {
        "titulo": "Primer gank",
        "valor": f"min {mmss(mediana)} · {reparto}",
        "detalle": f"Primera kill o asistencia en una línea antes del 10, en {len(ganks)} de {len(con_linea)} partidas.",
        "tono": "ojo" if mediana < 4.5 * MIN else "neutro",
    }
    return tarjeta, dict(por_linea)


def _early(con_linea: list[ConLinea]) -> tuple[Counter[str], int]:
    """Dónde pasa el early: (Counter de los minutos 3 a 8 por lado del mapa, en cuántas partidas pisa la jungla
    contraria entre el 2 y el 7)."""
    lados: Counter[str] = Counter()
    pisa = 0
    for _, j, l in con_linea:
        equipo = equipo_de_pid(j["pid"])
        pos = l["pos"].get(str(j["pid"])) or []
        dentro = False
        for minuto, (x, y) in enumerate(pos):
            tipo, lado, mitad = zona(x, y)
            if 3 <= minuto <= 8 and tipo != "base":
                lados[lado] += 1
            if 2 <= minuto <= 7 and tipo == "jungla" and mitad != equipo:
                dentro = True
        pisa += dentro
    return lados, pisa


def _lado_del_early(lados: Counter[str]) -> Tarjeta | None:
    if sum(lados.values()) < 10:
        return None
    lado, veces = lados.most_common(1)[0]
    pct = round(100 * veces / sum(lados.values()))
    if pct < 58:
        return None
    nombre = "superior (top y larvas)" if lado == "sup" else "inferior (bot y dragón)"
    return {
        "titulo": "Lado del early",
        "valor": f"{pct}% en el lado {nombre.split(' ')[0]}",
        "detalle": f"Del minuto 3 al 8 suele estar en el lado {nombre}.",
        "tono": "neutro",
    }


def _invades(juegos: list[Juego], con_linea: list[ConLinea], pisa: int) -> tuple[Tarjeta, Json]:
    """(tarjeta, resumen) de cuánto pisa y roba de la jungla contraria."""
    # En Diamante-Master la mediana es de 10 monstruos rivales por partida y el cuartil alto, 18.
    robados = media(j["ch"].get("enemyJungleMonsterKills", 0) for _, j in juegos)
    pronto = pisa / len(con_linea)
    tarjeta: Tarjeta = {
        "titulo": "Invades",
        "valor": f"Roba {num(robados)} monstruos por partida",
        "detalle": (
            f"Pisa la jungla rival antes del 8 en {pisa} de {len(con_linea)}. Referencia en Diamante-Master: 10 por partida."
        ),
        "tono": "ojo" if robados >= 18 or pronto >= 0.5 else ("bien" if robados <= 5 and pisa == 0 else "neutro"),
    }
    return tarjeta, {"veces": pisa, "n": len(con_linea), "robados": robados}


def _objetivos(juegos: list[Juego]) -> Tarjeta:
    primer_dragon = [j["ch"]["earliestDragonTakedown"] for _, j in juegos if j["ch"].get("earliestDragonTakedown")]
    primero = sum(1 for m, j in juegos if (m["equipos"].get(str(j["equipo"]), {}).get("obj", {}).get("dragon") or [0])[0])
    larvas = media(j["ch"].get("voidMonsterKill", 0) for _, j in juegos)
    valor = f"Primer dragón en {primero} de {len(juegos)}"
    if primer_dragon:
        valor += f" (min {mmss(statistics.median(primer_dragon) * 1000)})"
    return {
        "titulo": "Objetivos",
        "valor": valor,
        "detalle": f"Larvas: {num(larvas)} por partida.",
        "tono": "ojo" if primero / len(juegos) >= 0.65 else "neutro",
    }


def _si_se_adelanta(juegos: list[Juego], con_campeon: list[Juego], con_linea: list[ConLinea]) -> tuple[Tarjeta, Json]:
    """(tarjeta, snowball): qué pasa cuando va por delante o por detrás al 10, y cómo rinde."""
    delante: list[bool] = []
    detras: list[bool] = []
    for m, j, l in con_linea:
        rival = _rival_directo(m, j)
        if not rival:
            continue
        mio, suyo = oro_al(l, j["pid"], 10), oro_al(l, rival["pid"], 10)
        if mio is None or suyo is None:
            continue
        if mio - suyo >= 300:
            delante.append(j["gana"])
        elif suyo - mio >= 300:
            detras.append(j["gana"])
    base = con_campeon if len(con_campeon) >= 3 else juegos
    k, d, a = (media(j[c] for _, j in base) for c in ("k", "d", "a"))
    pos = base[0][1]["pos"] if base else ""
    con_que = (
        "con este campeón" if base is con_campeon else ("de jungla" if pos == "JUNGLE" else f"en {NOMBRE_POS.get(pos, pos)}")
    )
    dano = media(j["ch"].get("teamDamagePercentage", 0) for _, j in base)
    snowball = {
        "delante": [sum(delante), len(delante)],
        "detras": [sum(detras), len(detras)],
        "kda": [k, d, a],
        "dano_pct": dano,
        "solo": media(j["ch"].get("soloKills", 0) for _, j in base),
    }
    if not (delante or detras):
        tarjeta: Tarjeta = {
            "titulo": "Rendimiento",
            "valor": f"{num(k)}/{num(d)}/{num(a)} de media {con_que}",
            "detalle": f"{round(dano * 100)}% del daño de su equipo.",
            "tono": "neutro",
        }
        return tarjeta, snowball
    partes: list[str] = []
    if delante:
        partes.append(f"por delante al 10 gana {sum(delante)} de {len(delante)}")
    if detras:
        partes.append(f"por detrás {sum(detras)} de {len(detras)}")
    peligro = len(delante) >= 3 and sum(delante) / len(delante) >= 0.75
    tarjeta = {
        "titulo": "Si se adelanta",
        "valor": "; ".join(partes).capitalize(),
        "detalle": f"{num(k)}/{num(d)}/{num(a)} de media {con_que}, {round(dano * 100)}% del daño de su equipo.",
        "tono": "ojo" if peligro else "neutro",
    }
    return tarjeta, snowball


def _muertes_tempranas(con_linea: list[ConLinea], muchas: float = 2.0) -> Tarjeta | None:
    """Muertes antes del 10 de media; desde 'muchas' es algo que te favorece (en jungla, 2; en una línea, 1,5)."""
    tempranas = [muertes_antes(l, j["pid"], 10) for _, j, l in con_linea]
    if not tempranas:
        return None
    m10 = media(tempranas)
    return {
        "titulo": "Muertes tempranas",
        "valor": f"{num(m10)} antes del 10",
        "detalle": f"Media de {len(tempranas)} partidas con línea de tiempo.",
        "tono": "bien" if m10 >= muchas else "neutro",
    }


# --- tu rival de línea (cuando no juegas jungla) ------------------------------------------------------------
def perfil_linea(puuid: str, partidas: list[Partida], lineas: dict[str, Linea], campeon: int, rol: str) -> Json:
    """Cómo juega su línea tu rival directo, de sus partidas recientes en esa posición y de sus líneas de tiempo.

    Como perfil_jungla: datos crudos ('al10', 'snowball') y 'tarjetas' ya redactadas para el panel, con el 'tono' desde
    tu punto de vista ('ojo' es algo de lo que cuidarte, 'bien' algo que te favorece).
    """
    juegos, con_campeon, con_linea = _juegos_en(puuid, partidas, lineas, campeon, rol)
    perfil: Json = {
        "n": len(juegos),
        "n_campeon": len(con_campeon),
        "n_lineas": len(con_linea),
        "tarjetas": [],
        "al10": None,
        "snowball": None,
    }
    if not juegos:
        return perfil
    tarjetas: list[Tarjeta] = perfil["tarjetas"]
    tarjetas.append(_con_su_campeon(juegos, con_campeon))
    fase = _fase_de_lineas(juegos)
    if fase:
        tarjetas.append(fase)
    al10, perfil["al10"] = _al_minuto_10(con_linea, rol)
    if al10:
        tarjetas.append(al10)
    tarjeta, perfil["snowball"] = _si_se_adelanta(juegos, con_campeon, con_linea)
    tarjetas.append(tarjeta)
    tarjetas.extend(t for t in (_muertes_tempranas(con_linea, muchas=1.5), _fuera_de_su_linea(con_linea, rol)) if t)
    return perfil


def _con_su_campeon(juegos: list[Juego], con_campeon: list[Juego]) -> Tarjeta:
    n = len(con_campeon)
    if not n:
        return {
            "titulo": "Con su campeón",
            "valor": "Ninguna reciente",
            "detalle": f"De sus últimas {len(juegos)} partidas en esta posición.",
            "tono": "neutro",
        }
    v = sum(1 for _, j in con_campeon if j["gana"])
    tono = "ojo" if n >= 5 and v / n >= 0.65 else ("bien" if n >= 5 and v / n <= 0.35 else "neutro")
    return {
        "titulo": "Con su campeón",
        "valor": f"{v}V {n - v}D",
        "detalle": f"{n} de sus últimas {len(juegos)} partidas en esta posición.",
        "tono": tono,
    }


def _fase_de_lineas(juegos: list[Juego]) -> Tarjeta | None:
    linea = _ventaja_de_linea(juegos)
    n, v, d = linea["n"], linea["v"], linea["d"]
    if n < 4:
        return None
    tono = "ojo" if v / n >= 0.4 and v > d else ("bien" if d / n >= 0.4 and d > v else "neutro")
    return {
        "titulo": "Fase de líneas",
        "valor": f"Saca ventaja clara en {v} de {n}",
        "detalle": f"Se la sacan a él en {d} de {n}. Riot solo la marca cuando es clara.",
        "tono": tono,
    }


def con_signo(x: float) -> str:
    """+350 o −120 (con el signo menos de verdad, como el resto de la interfaz)."""
    n = round(x)
    return f"+{n}" if n > 0 else f"−{-n}" if n < 0 else "0"


def _al_minuto_10(con_linea: list[ConLinea], rol: str) -> tuple[Tarjeta | None, Json | None]:
    """Su oro al 10 frente al de su rival de línea, y su CS, de media: (tarjeta, {'oro', 'cs', 'n'}) o (None, None)."""
    difs: list[int] = []
    cs: list[int] = []
    for m, j, l in con_linea:
        rival = _rival_directo(m, j)
        suyo = l["est"].get(str(j["pid"])) or []
        otro = (l["est"].get(str(rival["pid"])) or []) if rival else []
        if len(suyo) <= 10 or len(otro) <= 10:
            continue
        difs.append(suyo[10][0] - otro[10][0])
        cs.append(suyo[10][2])
    if not difs:
        return None, None
    al10: Json = {"oro": round(media(difs)), "cs": round(media(cs)), "n": len(difs)}
    oro = f"{con_signo(al10['oro'])} de oro"
    tarjeta: Tarjeta = {
        "titulo": "Al minuto 10",
        # Un support no farmea: su CS no dice nada.
        "valor": oro if rol == "UTILITY" else f"{al10['cs']} CS · {oro}",
        "detalle": f"Frente a su rival de línea, media de {al10['n']} partidas.",
        "tono": "ojo" if al10["oro"] >= 300 else ("bien" if al10["oro"] <= -300 else "neutro"),
    }
    return tarjeta, al10


def _fuera_de_su_linea(con_linea: list[ConLinea], rol: str) -> Tarjeta | None:
    """Kills y asistencias antes del 14:00 en otras líneas, de media: cuánto se mueve de la suya."""
    suya = LINEA_DE.get(rol, "")
    if not suya or not con_linea:
        return None
    veces: list[int] = []
    for _, j, l in con_linea:
        fuera = 0
        for t, x, y, asesino, _victima, asistentes in l["kills"]:
            if t >= 14 * MIN:
                break
            if j["pid"] != asesino and j["pid"] not in asistentes:
                continue
            donde = linea_de_kill(x, y)
            fuera += int(donde in NOMBRE_LINEA and donde != suya)
        veces.append(fuera)
    m = media(veces)
    return {
        "titulo": "Se mueve",
        "valor": f"{num(m)} kills o asistencias en otras líneas",
        "detalle": f"Antes del 14:00, media de {len(veces)} partidas.",
        "tono": "ojo" if m >= 1.5 else "neutro",
    }


# --- tu rol en la partida ---------------------------------------------------------------------------------
MOTIVOS_ROL = {
    "elegido": "elegido por ti",
    "asignado": "el que te ha tocado",
    "principal": "tu rol principal",
    "hechizos": "por tus hechizos",
}


def rol_de_hoy(elegido: str, asignado: str, principal: str, con_smite: bool | None, inferido: str) -> tuple[str, str]:
    """Tu posición en esta partida y por qué: (posición, clave de MOTIVOS_ROL).

    Manda la que elijas a mano; si no, la que te toque en la selección y, si la cola no la da, tu rol principal. Ya en
    partida, los hechizos corrigen esas dos (con_smite; None en la selección, donde aún pueden cambiar): con Aplastar
    vas de jungla y sin él no, por un cambio de posiciones en la selección o una normal a ciegas. Sin Aplastar, la
    posición es la que se deduce de tu campeón (inferido).
    """
    if elegido:
        return elegido, "elegido"
    base, motivo = (asignado, "asignado") if asignado else (principal, "principal")
    if con_smite is not None and con_smite != (base == "JUNGLE"):
        if con_smite:
            return "JUNGLE", "hechizos"
        if inferido and inferido != "JUNGLE":
            return inferido, "hechizos"
    return base, motivo


# --- dónde va a haber errores -----------------------------------------------------------------
def fuerza(res: Json, rol: str, primera_vez: bool | None = False) -> tuple[float, list[str]]:
    """Puntuación de lo sólido que es un jugador en su línea; 0 es normal, positivo es fuerte.

    Devuelve (puntuación, motivos) con frases cortas que explican la nota.
    """
    s = 0.0
    motivos: list[str] = []
    linea = res["linea"]
    if linea["n"] >= 4:
        s += (linea["v"] - linea["d"]) / linea["n"] * 1.5
        if linea["d"] / linea["n"] >= 0.4 and linea["d"] > linea["v"]:
            motivos.append(f"le sacan ventaja clara de línea en {linea['d']} de {linea['n']}")
        elif linea["v"] / linea["n"] >= 0.4 and linea["v"] > linea["d"]:
            motivos.append(f"saca ventaja clara de línea en {linea['v']} de {linea['n']}")
    m15 = res["muertes15"]
    if m15["n"] >= 2:
        s += (MUERTES15_NORMAL - m15["media"]) * 0.3
        if m15["media"] >= MUERTES15_NORMAL + 1:
            motivos.append(f"muere {num(m15['media'])} veces antes del 15")
        elif m15["media"] <= MUERTES15_NORMAL - 1.5:
            motivos.append(f"apenas muere antes del 15 ({num(m15['media'])})")
    if res["n"] >= 6:
        s += res["v"] / res["n"] - 0.5
    if res["racha_actual"] <= -3:
        s -= 0.2
        motivos.append(f"lleva {-res['racha_actual']} derrotas seguidas")
    if fuera_de_rol(res, rol):
        s -= 0.4
        motivos.append("va fuera de rol")
    if primera_vez:
        s -= 0.4
        motivos.append("casi no ha jugado este campeón")
    return s, motivos


def lineas_de_juego(aliados: dict[str, Json], rivales: dict[str, Json]) -> list[Json]:
    """Ordena top, mid y bot por lo que promete el rival de esa línea a fallar.

    aliados/rivales: {posición: {"nombre", "campeon", "res", "primera_vez"}}.
    """
    grupos = {"top": ("TOP",), "mid": ("MIDDLE",), "bot": ("BOTTOM", "UTILITY")}
    out: list[Json] = []
    for linea, posiciones in grupos.items():
        lado: dict[str, Json] = {}
        for clave, equipo in (("aliado", aliados), ("rival", rivales)):
            notas: list[float] = []
            motivos: list[str] = []
            hay_datos = False
            for pos in posiciones:
                j = equipo.get(pos)
                if not j or not j.get("res") or not j["res"]["n"]:
                    continue
                hay_datos = True
                s, m = fuerza(j["res"], pos, j.get("primera_vez"))
                notas.append(s)
                motivos += [f"{j['campeon']} {x}" for x in m]
            lado[clave] = {"nota": media(notas), "motivos": motivos, "datos": hay_datos}
        if not lado["rival"]["datos"]:
            continue
        diferencia = lado["aliado"]["nota"] - lado["rival"]["nota"]
        if lado["rival"]["nota"] <= -0.45:
            veredicto, tono = "Aquí se equivocan", "bien"
        elif diferencia <= -0.6:
            veredicto, tono = "Aquí sufre tu equipo", "ojo"
        elif diferencia >= 0.6:
            veredicto, tono = "Tu línea es mejor", "bien"
        else:
            veredicto, tono = "Igualada", "neutro"
        out.append(
            {
                "linea": linea,
                "veredicto": veredicto,
                "tono": tono,
                "debilidad": -lado["rival"]["nota"],
                "diferencia": diferencia,
                "rival": lado["rival"]["motivos"],
                "aliado": lado["aliado"]["motivos"],
            }
        )
    out.sort(key=lambda x: x["debilidad"], reverse=True)
    return out


# --- historial propio ----------------------------------------------------------------------
def mi_historial(
    mis_puuids: Collection[str],
    mis_partidas: list[Partida],
    mi_campeon: int,
    rivales: list[Json],
    presentes: dict[str, str],
    ahora_ms: int,
    mi_pos: str = "",
) -> Json:
    """Qué dice tu propio historial de esta partida.

    mi_pos: tu posición; el rival de esa posición es tu duelo directo (vs_directo).

    mis_partidas: partidas clasificatorias propias de la temporada (más reciente primero).
    rivales: lista de {"campeon", "pos", "nombre_campeon"}.
    presentes: {puuid: nombre visible} de los otros nueve jugadores de la partida.
    """
    juegos: list[Juego] = []
    for m in validas(mis_partidas):
        yo = next((j for j in m["jug"] if j["puuid"] in mis_puuids), None)
        if yo:
            juegos.append((m, yo))
    out: Json = {"n": len(juegos), "campeon": None, "vs": [], "vs_directo": None, "conocidos": []}
    if not juegos:
        return out

    con = [(m, yo) for m, yo in juegos if yo["campeon"] == mi_campeon]
    out["campeon"] = {"n": len(con), "v": _victorias(con), "racha": [yo["gana"] for _, yo in con[:10]]}
    for r in rivales:
        contra = [
            (m, yo) for m, yo in juegos if any(j["campeon"] == r["campeon"] and j["equipo"] != yo["equipo"] for j in m["jug"])
        ]
        out["vs"].append(_contra(r, contra, mi_campeon))
        if mi_pos and r["pos"] == mi_pos:
            out["vs_directo"] = _duelo_directo(r, contra, mi_campeon, mi_pos)
    out["vs"].sort(key=lambda f: (f["n"] == 0, (f["v"] / f["n"]) if f["n"] else 0))
    out["conocidos"] = _conocidos(juegos, presentes, ahora_ms)
    return out


def _victorias(juegos: list[Juego]) -> int:
    return sum(1 for _, yo in juegos if yo["gana"])


def _contra(r: Json, contra: list[Juego], mi_campeon: int) -> Json:
    """Tus partidas contra ese campeón rival (en cualquier posición) y, de ellas, las de tu campeón de hoy."""
    mio = [(m, yo) for m, yo in contra if yo["campeon"] == mi_campeon]
    return {
        "campeon": r["campeon"],
        "nombre": r["nombre_campeon"],
        "pos": r["pos"],
        "n": len(contra),
        "v": _victorias(contra),
        "n_mio": len(mio),
        "v_mio": _victorias(mio),
    }


def _duelo_directo(r: Json, contra: list[Juego], mi_campeon: int, mi_pos: str) -> Json:
    """Tu duelo directo: solo cuentan las partidas en las que los dos ibais en esa posición."""
    duelo = [
        (m, yo)
        for m, yo in contra
        if yo["pos"] == mi_pos
        and any(j["campeon"] == r["campeon"] and j["pos"] == mi_pos and j["equipo"] != yo["equipo"] for j in m["jug"])
    ]
    duelo_mio = [(m, yo) for m, yo in duelo if yo["campeon"] == mi_campeon]
    return {
        "nombre": r["nombre_campeon"],
        "pos": NOMBRE_POS.get(mi_pos, ""),
        "n": len(duelo),
        "v": _victorias(duelo),
        "n_mio": len(duelo_mio),
        "v_mio": _victorias(duelo_mio),
    }


def _conocidos(juegos: list[Juego], presentes: dict[str, str], ahora_ms: int) -> list[Json]:
    """Los de hoy con los que ya has jugado: la última vez (contigo o contra ti, y si ganaste) y cuántas veces."""
    conocidos: list[Json] = []
    for puuid, nombre in presentes.items():
        for m, yo in juegos:
            otro = jugador_en(m, puuid)
            if otro:
                conocidos.append(
                    {
                        "nombre": nombre,
                        "contigo": otro["equipo"] == yo["equipo"],
                        "ganaste": yo["gana"],
                        "dias": int((ahora_ms - m["creacion"]) / DIA_MS),
                        "veces": sum(1 for m2, _ in juegos if jugador_en(m2, puuid)),
                    }
                )
                break
    return conocidos


# Campeones como mucho en tu pool (los más jugados).
MAX_POOL = 8


def pool_de(partidas: Iterable[Partida], puuids: Collection[str], minimo: int = 5) -> list[tuple[int, str]]:
    """Tus campeones por posición con al menos 'minimo' partidas: [(campeón, posición)], de más a menos jugado."""
    c: Counter[tuple[int, str]] = Counter()
    for m in partidas:
        yo = next((j for j in m["jug"] if j["puuid"] in puuids), None)
        if yo and yo["pos"] and not m.get("remake"):
            c[(yo["campeon"], yo["pos"])] += 1
    return [k for k, n in c.most_common(MAX_POOL) if n >= minimo]


def pool_contra(
    pool: list[tuple[int, str]],
    pos: str,
    rival: int,
    registros: dict[int, list[Registro]],
    partidas: list[Partida],
    mias: Collection[str],
    minimo: int,
) -> list[Json]:
    """Tus campeones de esa posición contra el campeón rival: opciones con datos, no una elección.

    pool: [(campeón, posición)] de más a menos jugado. registros: {campeón: [registros de Master+ de ese duelo]}.
    partidas: tus partidas de la temporada. Solo se da el % de Master+ con 'minimo' partidas o más.
    """
    filas: list[Json] = []
    for a, p in pool:
        if p != pos:
            continue
        regs = registros.get(a) or []
        fila: Json = {"campeon": a, "n": len(regs), "v": sum(r["g"] for r in regs), "yo_n": 0, "yo_v": 0, "vs_n": 0, "vs_v": 0}
        for m in validas(partidas):
            j = next((x for x in m["jug"] if x["puuid"] in mias), None)
            if not j or j["campeon"] != a or j["pos"] != pos:
                continue
            fila["yo_n"] += 1
            fila["yo_v"] += int(j["gana"])
            r = next((x for x in m["jug"] if x["pos"] == pos and x["equipo"] != j["equipo"]), None)
            if r and r["campeon"] == rival:
                fila["vs_n"] += 1
                fila["vs_v"] += int(j["gana"])
        fila["wr"] = round(100 * fila["v"] / fila["n"]) if fila["n"] >= minimo else None
        filas.append(fila)
    # Primero los que tienen datos de Master+ (de más a menos %), luego el resto por tus partidas.
    filas.sort(key=lambda f: (f["wr"] is not None, f["wr"] or 0, f["yo_n"]), reverse=True)
    return filas


NIVELES_ORDEN = ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND")
DIVISIONES = {"IV": 0, "III": 1, "II": 2, "I": 3}


def valor_liga(nivel: str, division: str, lp: int) -> int | None:
    """Puntos totales en la escalera (Hierro IV 0 LP = 0), para restar LP aunque se cambie de división.
    No es un MMR: solo cuenta lo que se ve en la clasificación oficial."""
    nivel = nivel.upper()
    if nivel in ("MASTER", "GRANDMASTER", "CHALLENGER"):
        return len(NIVELES_ORDEN) * 400 + lp
    if nivel not in NIVELES_ORDEN:
        return None
    return NIVELES_ORDEN.index(nivel) * 400 + DIVISIONES.get(division, 0) * 100 + lp
