"""Lo que pinta cada vista de la interfaz, ya decidido: qué texto sale, con qué tono y en qué orden.

El QML solo coloca. Esto es Python puro, sin Qt, y se prueba con unittest (tests/test_nativa.py). Hasta la 2.0 lo hacía
el panel web en JavaScript; al pasar a Qt se tradujo función a función, con los mismos textos y umbrales.

Los textos con trozos de distinto estilo (una cifra en mono, un nombre en negrita, un % en verde) van como RichText de
Qt, hecho aquí: todo lo que viene de la app pasa por esc(), así que un nombre con «<» no puede meter etiquetas.
"""

import html
import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .. import config
from ..analisis import NOMBRE_POS, con_signo
from ..campeones import claro
from ..constantes import DE_CINCO, FLEXIBLE, MODOS, SOLO_DUO, modo_activo
from ..grabaciones import ANTES_DE_MORIR_S
from . import oro

Json = dict[str, Any]

# Los colores de Tema.qml (los de web/estilo.css), para los trozos de RichText. Una prueba mira que coincidan.
COLOR = {
    "texto": "#f4f5f6",
    "texto2": "#a3aab4",
    "texto3": "#8b929e",
    "acento": "#8b7cf6",
    "aliado": "#4790ec",
    "rival": "#e5534d",
    "bien": "#40cf8f",
    "mal": "#f2706a",
}
TONO = {"bien": "bien", "mal": "mal", "suave": "texto3", "ojo": "texto", "aliado": "aliado", "rival": "rival"}
MONO = "IBM Plex Mono"

ROLES = {"TOP": "top", "JUNGLE": "jungle", "MIDDLE": "middle", "BOTTOM": "bottom", "UTILITY": "utility"}
ROL_TXT = {"TOP": "Top", "JUNGLE": "Jungla", "MIDDLE": "Mid", "BOTTOM": "ADC", "UTILITY": "Support"}
OPCIONES_ROL = [{"id": r, "txt": t} for r, t in ROL_TXT.items()]
# Lo que abarca cada modo en Ajustes, cuando el nombre no lo dice todo.
NOTA_MODO = {
    "normales": "Reclutamiento, a ciegas, partida rápida y Swiftplay.",
    "aram": "También ARAM: Caos y el Clash de ARAM. Lo básico: rango y maestría.",
    "arena": "Lo básico: rango y maestría.",
    "otros": "URF, Uno para todos, contra la IA, personalizadas… Lo básico.",
}
TITULOS = {
    "partida": "Partida",
    "campeones": "Campeones",
    "revisiones": "Revisiones",
    "grabaciones": "Grabaciones",
    "ajustes": "Ajustes",
}
NIVEL_TXT = {
    "iron": "Hierro",
    "bronze": "Bronce",
    "silver": "Plata",
    "gold": "Oro",
    "platinum": "Platino",
    "emerald": "Esmeralda",
    "diamond": "Diamante",
    "master": "Maestro",
    "grandmaster": "Gran Maestro",
    "challenger": "Aspirante",
}
SIN_DIVISION = ("master", "grandmaster", "challenger")
DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic")
HORA_CORTE = 6  # una sesión de madrugada cuenta para el día anterior: «hoy» empieza a las 6:00


# --- trozos de RichText -----------------------------------------------------------------------------------
def esc(s: object) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _color(tono: str) -> str:
    return f"color:{COLOR[TONO[tono]]};" if tono in TONO else ""


def num(txt: object, tono: str = "") -> str:
    """Una cifra: en mono y, si toca, con el color de su tono."""
    return f"<span style=\"font-family:'{MONO}';{_color(tono)}\">{esc(txt)}</span>"


def b(txt: object, tono: str = "") -> str:
    """En negrita y en el color del texto principal."""
    return f'<span style="font-weight:700;{_color(tono) or "color:" + COLOR["texto"] + ";"}">{esc(txt)}</span>'


def con_tono(txt: object, tono: str) -> str:
    return f'<span style="{_color(tono)}">{esc(txt)}</span>' if tono in TONO else esc(txt)


# --- cifras y textos ----------------------------------------------------------------------------------------
def pct(v: float, n: float) -> int:
    """Porcentaje redondeado con el .5 hacia arriba (como Math.round, no como round de Python)."""
    return math.floor(100 * v / n + 0.5) if n else 0


def clase_wr(v: float, n: float) -> str:
    """Verde o rojo solo con muestra suficiente; el color describe al jugador, no a ti."""
    if n < 5:
        return ""
    p = pct(v, n)
    return "bien" if p >= 58 else "mal" if p <= 42 else ""


def miles(n: float) -> str:
    return f"{math.floor(n / 1000 + 0.5)}k" if n >= 1000 else str(n)


def separar_miles(n: int) -> str:
    """12345 -> '12 345', con un espacio que no se parte."""
    return f"{n:,}".replace(",", "\u202f")


def coma(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def numero(s: object) -> float:
    """Cifra ya formateada por la app -> número, para dibujar barras: '−150' -> -150, '6,8' -> 6.8, '64%' -> 64."""
    limpio = re.sub(r"[^\d,.\-−+]", "", str(s)).replace("−", "-").replace(",", ".")
    try:
        return float(limpio)
    except ValueError:
        return math.nan


def lp(cambio: int | None) -> Json:
    """+21 → {'txt': '+21 LP', 'tono': 'bien'}. Con el menos tipográfico."""
    if cambio is None:
        return {"txt": "", "tono": "suave"}
    signo, tono = ("+", "bien") if cambio > 0 else ("−", "mal") if cambio < 0 else ("±", "suave")
    return {"txt": f"{signo}{abs(cambio)} LP", "tono": tono}


def diferencia(a: float, b_: float, sufijo: str = "") -> Json:
    d = a - b_
    signo = "+" if d > 0 else "−" if d < 0 else ""
    return {"txt": f"{signo}{abs(d)}{sufijo}", "tono": "bien" if d > 0 else "mal" if d < 0 else "suave"}


def teclas(atajo: str | None) -> list[str]:
    """'ctrl+tab' -> ['CTRL', 'TAB']."""
    return [k.strip().upper() for k in atajo.split("+")] if atajo else []


def fecha(ms: float) -> str:
    """Como la escribe Windows en español: 'sáb, 7 nov, 23:10'."""
    d = datetime.fromtimestamp(ms / 1000)
    return f"{DIAS[d.weekday()]}, {d.day} {MESES[d.month - 1]}, {d:%H:%M}"


def tamano(n: float) -> str:
    """Bytes como los dice Windows, con coma: '2,7 GB', '640 MB'."""
    if n >= 1024**3:
        return f"{coma(n / 1024**3)} GB"
    return f"{max(0, math.floor(n / 1024**2 + 0.5))} MB"


def duracion(s: float) -> str:
    """Segundos como un reloj: 2233 -> '37:13'; con horas, '1:02:05'."""
    s = max(0, int(s))
    h, m, seg = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{seg:02d}" if h else f"{m}:{seg:02d}"


def liga(l: Mapping[str, Any]) -> str:
    nivel = NIVEL_TXT.get(l.get("nivel", ""), l.get("nivel", ""))
    division = "" if l.get("nivel") in SIN_DIVISION else f" {l.get('rank', '')}"
    return f"{nivel}{division} · {l.get('lp', 0)} LP"


def imagen(url: str | None) -> str:
    """Las imágenes para Qt: las de Data Dragon por image://ddragon (ddragon.imagen, con su caché en disco) y las propias
    (/img/rango/...) de deepprep/recursos. Vacío si no hay."""
    if not url:
        return ""
    if url.startswith("/ddragon/"):
        return "image://ddragon/" + url.removeprefix("/ddragon/").rsplit(".", 1)[0]
    if url.startswith("/img/"):
        return (config.RUTA_RECURSOS / url.removeprefix("/")).as_uri()
    return ""


def arte(icono: str | None) -> str:
    """El arte grande del campeón de ese retrato, para el fondo de una cabecera."""
    return imagen(icono).replace("/campeon/", "/splash/")


def icono_rango(nivel: str) -> str:
    return imagen(f"/img/rango/{nivel}.svg") if re.fullmatch(r"[a-z]+", nivel or "") else ""


def etapa(modo: str | None, p: Mapping[str, Any]) -> str:
    if p.get("terminada"):
        return "Partida terminada"
    return "En partida" if modo == "juego" else "Pantalla de carga" if modo == "carga" else "En vivo"


def racha(lista: Sequence[bool] | None, neutro: bool = False) -> Json | None:
    """La más reciente a la derecha, como se lee una racha (la app las da de la más reciente a la más vieja).
    neutro: ya jugando, sin verde ni rojo (se lee por si sube o baja)."""
    if not lista:
        return None
    v = sum(1 for g in lista if g)
    return {
        "items": [bool(g) for g in reversed(lista)],
        "neutro": neutro,
        "titulo": f"Últimas {len(lista)}: {v}V {len(lista) - v}D, la más reciente a la derecha",
    }


def barra_wr(v: float, n: float) -> Json:
    """Barra de % de victorias (BarraWr.qml: lo que se aparta del 50 %). El color lo lleva la cifra, no la barra."""
    return {"ancho": pct(v, n) / 100, "titulo": f"{v} de {n}"}


def rol(r: str | None) -> Json:
    return {"icono": ROLES.get(r or "", ""), "txt": ROL_TXT.get(r or "", r or "")}


def elegir_rol(r: Mapping[str, Any] | None) -> Json | None:
    """El selector de tu posición en esta partida y por qué es esa; None si no se puede cambiar (la partida de otro o
    fuera de la Grieta)."""
    if not r or not r.get("elegible"):
        return None
    return {"opciones": OPCIONES_ROL, "actual": r.get("actual", ""), "motivo": r.get("motivo", "")}


def rango(f: Mapping[str, Any], compacto: bool = False, neutro: bool = False) -> Json:
    """El rango de solo/dúo de una fila: oculto, cargando, sin rango o con rango (y el de flex o 5v5 si cabe)."""
    if f.get("oculto"):
        return {"estado": "oculto", "linea2": "Perfil oculto"}
    l = f.get("liga")
    if not l:
        return {"estado": "cargando"}
    s = l.get("solo")
    extra = (
        f" · Flex {l['flex']['txt']}"
        if l.get("flex") and not compacto
        else f" · 5v5 {l['cinco']['txt']}"
        if l.get("cinco") and not compacto
        else ""
    )
    if not s:
        return {"estado": "sin", "icono": icono_rango("unranked"), "txt": "Sin rango", "linea2": esc("en solo/dúo" + extra)}
    total = s["v"] + s["d"]
    detalle = esc(f"{s['lp']} LP")
    if not compacto and total:
        detalle += " · " + con_tono(f"{pct(s['v'], total)}%", "" if neutro else clase_wr(s["v"], total))
    return {
        "estado": "ok",
        "icono": icono_rango(s["nivel"]),
        "txt": s["txt"],
        "linea2": f"<span style=\"font-family:'{MONO}'\">{detalle}</span>{esc(extra)}",
        "titulo": f"{s['v']}V {s['d']}D en solo/dúo" if total else "",
    }


def etiquetas(lista: Sequence[Mapping[str, Any]], maximo: int = 0) -> list[Json]:
    l = list(lista)[:maximo] if maximo else list(lista)
    return [{"t": e.get("t", ""), "tono": e.get("tono", ""), "d": e.get("d", "")} for e in l]


def grafico_gank(valor: object) -> Json | None:
    """'min 4:33 · top 4 · mid 1 · bot 2' -> una barra por línea; si el texto no tiene ese formato, nada."""
    lineas = [(m.group(1), int(m.group(2))) for m in re.finditer(r"\b(top|mid|bot)\s+(\d+)", str(valor))]
    if len(lineas) < 2:
        return None
    maximo = max(n for _, n in lineas) or 1
    total = sum(n for _, n in lineas)
    return {
        "filas": [{"l": l, "n": n, "ancho": n / maximo, "tip": f"{l} · {n} de {total}"} for l, n in lineas],
        "aria": "Primer gank por línea: " + ", ".join(f"{l} {n}" for l, n in lineas),
    }


def valor_gank(valor: str) -> str:
    """'min 4:33 · top 4 · mid 1 · bot 2' -> 'Mediana 4:33 · top 4 de 7'. El minuto va delante porque es el de todos sus
    primeros ganks, no el de esa línea. Con empate o si no tiene ese formato, como estaba."""
    veces = [(int(n), l) for l, n in re.findall(r"\b(top|mid|bot)\s+(\d+)", valor)]
    minuto = re.search(r"min (\d+:\d+)", valor)
    maximo = max(veces, default=(0, ""))
    if not minuto or not maximo[0] or [n for n, _ in veces].count(maximo[0]) > 1:
        return valor
    return f"Mediana {minuto[1]} · {maximo[1]} {maximo[0]} de {sum(n for n, _ in veces)}"


def tarjetas(j: Mapping[str, Any], compacto: bool = False) -> list[Json]:
    """Las tarjetas del jungla rival; la del primer gank, con su gráfico (salvo en el overlay)."""

    def gank(t: Mapping[str, Any]) -> Json | None:
        return None if compacto or not re.search("gank", t.get("titulo", ""), re.I) else grafico_gank(t.get("valor", ""))

    return [
        {
            "titulo": t.get("titulo", ""),
            "valor": valor_gank(t["valor"]) if re.search("gank", t.get("titulo", ""), re.I) else t.get("valor", ""),
            "tono": t.get("tono", ""),
            "detalle": "" if compacto else t.get("detalle", ""),
            "gank": gank(t),
        }
        for t in j.get("tarjetas") or []
    ]


def filas_vs(vs: Sequence[Mapping[str, Any]], mi_campeon: str, neutro: bool = False) -> Json:
    """Tu historial contra los campeones de la partida (panel y selección de campeón)."""
    filas = []
    for f in vs:
        if not f.get("n"):
            continue
        mio = f"con {esc(mi_campeon)} " + b(f"{f['v_mio']}V {f['n_mio'] - f['v_mio']}D") if f.get("n_mio") else ""
        tono = "" if neutro else clase_wr(f["v"], f["n"])
        total = con_tono("total", "suave") + " " + num(f"{f['v']}V {f['n'] - f['v']}D", tono)
        filas.append({"retrato": imagen(f.get("icono")), "nombre": f.get("nombre", ""), "mio": mio, "total": total})
    sin = [f.get("nombre", "") for f in vs if not f.get("n")]
    return {"filas": filas, "sin": f"Sin cruces con {', '.join(sin)}." if sin else ""}


def notas(lista: Sequence[Mapping[str, Any]] | None) -> list[Json]:
    """Tus notas por campeón (las escribes en Ajustes)."""
    return [
        {
            "retrato": imagen(n.get("icono")),
            "campeon": n.get("campeon", ""),
            "rival": bool(n.get("rival")),
            "texto": n.get("texto", ""),
        }
        for n in lista or []
    ]


# --- duelo -------------------------------------------------------------------------------------------------
def tabla_comparacion(c: Mapping[str, Any] | None, pie: str) -> Json | None:
    """Tú (violeta) contra tu referencia (gris): barras emparejadas, cada fila con su escala. Si hay negativos, desde
    el centro. pie: texto ya escapado."""
    if not c or not c.get("filas"):
        return None
    filas = []
    for f in c["filas"]:
        a, r = numero(f.get("tu")), numero(f.get("ref"))
        barras = None
        if math.isfinite(a) and math.isfinite(r) and (a or r):
            maximo = max(abs(a), abs(r))
            centro = a < 0 or r < 0

            def barra(v: float, centro: bool = centro, maximo: float = maximo) -> Json:
                w = 0.5 * abs(v) / maximo
                if centro:
                    return {"x": 0.5 - w if v < 0 else 0.5, "ancho": w}
                return {"x": 0.0, "ancho": 2 * w}

            barras = {"centro": centro, "tu": barra(a), "ref": barra(r)}
        mejor = f.get("mejor")
        filas.append(
            {
                "que": f.get("que", ""),
                "tu": f.get("tu", ""),
                "tu_tono": "bien" if mejor is True else "mal" if mejor is False else "",
                "ref": f.get("ref", ""),
                "barras": barras,
            }
        )
    return {
        "ref": "Quienes ganan este duelo" if c.get("ref") == "Ganan este duelo" else c.get("ref", ""),
        "filas": filas,
        "pie": f"{pie} {esc(c.get('ref', ''))}: media de {c.get('n_ref', 0)} partidas. Se cambia en Ajustes.",
    }


def duelo(d: Mapping[str, Any] | None, compacto: bool = False) -> Json | None:
    """Tu duelo contra el rival directo (Master+). Solo antes de empezar; compacto: el del overlay (dos datos, sin
    tablas ni build)."""
    if not d:
        return None
    a, pos = esc(d.get("a", "")), esc(d.get("pos", ""))
    n_tu = (d.get("tu") or {}).get("n", 0)
    out: Json = {
        "titulo": f"Tu duelo · {d.get('pos', '')}",
        "sub": f"{d.get('n', 0)} partidas de Master+",
        "a": d.get("a", ""),
        "b": d.get("b", ""),
        "icono_a": imagen(d.get("icono_a")),
        "icono_b": imagen(d.get("icono_b")),
        "poco": bool(d.get("poco")),
        "wr": None if d.get("poco") else {"txt": f"{d.get('wr', 0)}%", "linea2": f"gana {d.get('a', '')}"},
        "motivo": "",
        "datos": [],
        "tu": None,
        "build": "",
    }
    if d.get("poco"):
        out["motivo"] = (
            "Aún hay pocas partidas de este duelo; el recolector sigue buscando."
            if d.get("en_pool")
            else f"{d.get('a', '')} en {d.get('pos', '')} no está entre tus campeones más jugados, "
            "así que no se recogen sus partidas."
        )
        if not compacto:
            out["tu"] = tabla_comparacion(d.get("tu"), f"Tú: tus {n_tu} partidas con {a} de {pos}.")
        return out
    datos = list(d.get("datos") or [])
    out["datos"] = [
        {"texto": x.get("texto", ""), "detalle": "" if compacto else x.get("detalle", "")}
        for x in (datos[:2] if compacto else datos)
    ]
    if not compacto:
        out["tu"] = tabla_comparacion(d.get("tu"), f"Tú: tus {n_tu} partidas con {a} de {pos}, contra cualquiera.")
        bu = d.get("build")
        if bu:
            maximiza = f" · {esc(bu['maximiza'])}" if bu.get("maximiza") else ""
            out["build"] = (
                f"{esc(bu.get('runa', ''))} + {esc(bu.get('secundaria', ''))} · {esc(bu.get('objeto', ''))} "
                + con_tono(f"(min {bu.get('minuto', '')}, gana {bu.get('wr_objeto', 0)}% de {bu.get('n_objeto', 0)})", "suave")
                + maximiza
            )
    return out


# --- pestaña Partida: el panel ----------------------------------------------------------------------------
def lados(l: Mapping[str, Any] | None, retratos: Mapping[str, str] | None = None) -> Json | None:
    """Ir a top o a bot, en cifras: siempre los dos lados, y en gris lo que no llega a ser una diferencia clara.
    retratos: la imagen de cada campeón de la partida, por nombre."""
    if not l:
        return None
    if l["poco"]:
        cuantas = f"{separar_miles(l['partidas'])} de {separar_miles(l['minimo'])}"
        falta = f"Aún faltan partidas de Master+ para compararlos: van {cuantas}. Se reúnen solas con la app abierta."
        return {"sub": "", "falta": falta, "cabeceras": [], "filas": [], "contra": "", "comunes": []}

    def celda(c: Mapping[str, Any]) -> Json:
        return {"txt": f"{c['pct']}%", "tono": c["tono"], "ancho": c["pct"] / 100}

    def caras(nombres: Sequence[str]) -> list[Json]:
        return [{"nombre": n, "retrato": (retratos or {}).get(n, "")} for n in nombres]

    comunes = [{"que": l["ritmo"]["que"], "celdas": [celda(l["ritmo"])]}]
    if peleas := l.get("peleas"):
        for cual, cuando in (("antes", "antes de tu 6"), ("despues", "desde tu 6")):
            v, n = peleas[f"{cual}_v"], peleas[f"{cual}_n"]
            c = {"txt": f"{peleas[cual]}% de {separar_miles(n)}", "tono": "" if claro(n, v) else "suave"}
            comunes.append({"que": f"{peleas['que']} {cuando}", "celdas": [c]})
    # Las de tu región son las menos: su cuota la comparte el panel. Si no llegan a la mitad, se dice.
    tuyas, total = l.get("de_tu_region"), l["partidas"]
    region = f" ({round(100 * tuyas / total)}% de tu región)" if tuyas is not None and 2 * tuyas < total else ""
    return {
        "sub": f"{separar_miles(total)} partidas de Master+{region} · en gris, sin diferencia clara",
        "falta": "",
        "cabeceras": [
            {
                "lado": lado.capitalize(),
                "quienes": f"{' + '.join(l[lado]['mios'])} vs {' + '.join(l[lado]['suyos'])}",
                "mios": caras(l[lado]["mios"]),
                "suyos": caras(l[lado]["suyos"]),
            }
            for lado in ("top", "bot")
        ],
        "filas": [{"que": f["que"], "nota": f["nota"], "celdas": [celda(f["top"]), celda(f["bot"])]} for f in l["filas"]],
        "contra": f"Tú contra {l['rival']}",
        "comunes": comunes,
    }


def fila(f: Mapping[str, Any], basico: bool = False, neutro: bool = False) -> Json:
    """Un jugador de la tabla de equipos. basico: fuera de la Grieta, sin sus últimas partidas (no se piden).
    neutro: ya jugando, las mismas cifras sin verde ni rojo."""
    muestra = f.get("muestra") or {}
    forma: Json | None = None
    con_campeon: Json | None = None
    if muestra.get("n") and not basico:
        n, v = muestra["n"], muestra["v"]
        forma = {
            "txt": num(f"{v}V", "" if neutro else clase_wr(v, n)) + " " + num(f"{n - v}D", "suave"),
            "racha": racha(f.get("racha"), neutro),
        }
        c = f.get("camp") or {}
        if c.get("n"):
            con_campeon = {
                "txt": num(f"{pct(c['v'], c['n'])}%", "" if neutro else clase_wr(c["v"], c["n"]))
                + " "
                + num(f"{c['v']}V {c['n'] - c['v']}D", "suave"),
                "barra": barra_wr(c["v"], c["n"]),
                "kda": " / ".join(coma(x) for x in c["kda"]) if c.get("kda") else "",
            }
        else:
            con_campeon = {"ninguna": True}
    maestria = "" if f.get("maestria") is None else f" · {miles(f['maestria'])}"
    mains = f.get("mains") or []
    nombre, tag = f.get("nombre") or "", f.get("tag") or ""
    return {
        "soy_yo": bool(f.get("soy_yo")),
        # Al pulsar el nombre se copia, para buscarlo luego en op.gg o donde sea. Un perfil oculto no tiene.
        "riot_id": f"{nombre}#{tag}" if nombre and tag and not f.get("oculto") else "",
        "rol": rol(f.get("rol")),
        "retrato": imagen(f.get("icono")),
        "nombre": f.get("nombre", ""),
        "tag": f.get("tag") or "",
        "campeon": f"{f.get('campeon', '')}{maestria}",
        "mains": "Más jugados: " + ", ".join(f"{m['nombre']} {miles(m['puntos'])}" for m in mains) if mains else "",
        "etiquetas": etiquetas(f.get("etiquetas") or []),
        "rango": rango(f, neutro=neutro),
        "forma": forma,
        "cargando": "" if f.get("oculto") or basico else "cargando…",
        "con_campeon": con_campeon,
    }


def en_mapa(x: float, y: float) -> list[float]:
    """Del mapa del juego a la imagen del minimapa de Data Dragon (de 0 a 1): cubre de (-120, -120) a (14870, 14980) y
    el eje y de la imagen va hacia abajo."""
    return [round((x + 120) / 14990, 4), round(1 - (y + 120) / 15100, 4)]


def mapa_jungla(j: Mapping[str, Any]) -> Json | None:
    """Dónde estaba el jungla rival en sus partidas a cada minuto, ya girado al lado del mapa que le toca hoy."""
    mapa = j.get("mapa") or {}
    if not mapa:
        return None
    minutos = sorted(mapa, key=lambda m: int(m))
    return {
        "minutos": minutos,
        "inicial": "3" if "3" in minutos else minutos[0],
        "puntos": {m: [en_mapa(x, y) for x, y in mapa[m]] for m in minutos},
        "campeon": j.get("campeon", ""),
    }


def jungla(j: Mapping[str, Any] | None) -> Json:
    if not j:
        return {"vacio": "No identifico al jungla rival."}
    campeon = esc(j.get("campeon", ""))
    if j.get("n"):
        nota = f"{j['n']} partidas de jungla · {j.get('n_campeon', 0)} con {campeon} · {j.get('n_lineas', 0)} líneas de tiempo"
        nota += " · cargando más" if j.get("cargando") else ""
    else:
        nota = "cargando sus partidas…" if j.get("cargando") else "sin partidas de jungla recientes"
    return {
        "campeon": j.get("campeon", ""),
        "nombre": j.get("nombre", ""),
        "retrato": imagen(j.get("icono")),
        "nota": f"{esc(j.get('nombre', ''))} · {nota}",
        "mapa": mapa_jungla(j),
        "tarjetas": tarjetas(j),
    }


def rival_linea(r: Mapping[str, Any] | None) -> Json | None:
    """Tu rival de línea cuando no juegas jungla: como la caja del jungla rival, sin su mapa. None si juegas jungla."""
    if not r:
        return None
    campeon = esc(r.get("campeon", ""))
    pos = NOMBRE_POS.get(r.get("rol", ""), "")  # en minúscula: va en mitad de la frase
    if r.get("n"):
        nota = f"{r['n']} partidas de {pos} · {r.get('n_campeon', 0)} con {campeon} · {r.get('n_lineas', 0)} líneas de tiempo"
        nota += " · cargando más" if r.get("cargando") else ""
    else:
        nota = "cargando sus partidas…" if r.get("cargando") else f"sin partidas de {pos} recientes"
    return {
        "titulo": "Tu rival de línea",
        "sub": f"de sus partidas recientes de {pos}",
        "campeon": r.get("campeon", ""),
        "nombre": r.get("nombre", ""),
        "retrato": imagen(r.get("icono")),
        "nota": f"{esc(r.get('nombre', ''))} · {nota}",
        "mapa": None,
        "tarjetas": tarjetas(r),
    }


def lineas(ls: Sequence[Mapping[str, Any]], gank: Mapping[str, Any] | None, modo: str | None) -> Json:
    return {
        "titulo": "Líneas" if modo == "juego" else "Dónde va a haber errores",
        "lineas": [
            {
                "linea": l.get("linea", ""),
                "veredicto": l.get("veredicto") or "",
                "tono": l.get("tono", ""),
                "motivos": [{"t": m, "aliado": False} for m in l.get("rival") or []]
                + [{"t": m, "aliado": True} for m in l.get("aliado") or []],
            }
            for l in ls
        ],
        "pie": f"Su primer gank fue a {b(gank['linea'])} en {gank['veces']} de {gank['n']} partidas." if gank else "",
    }


def historial(h: Mapping[str, Any] | None, neutro: bool = False) -> Json | None:
    if not h:
        return None
    alcance = (
        f"tus {h.get('n', 0)} clasificatorias{h.get('cola_txt', '')} de la temporada"
        if h.get("alcance") == "temporada"
        else f"muestra de {h.get('n', 0)} partidas"
    )
    if not h.get("n"):
        return {"sub": alcance, "vacio": "Aún no hay partidas tuyas guardadas; se están descargando."}
    c = h.get("campeon") or {}
    mi = h.get("mi_campeon", "")
    conocidos = []
    for k in h.get("conocidos") or []:
        # dias cuenta periodos de 24 h (analisis._conocidos): 0 es «en las últimas 24 h», no «hoy» (una partida de
        # anoche, vista por la tarde, también es 0; «hoy» empieza a las 6:00, como en vistas.hoy).
        cuando = f"hace {k['dias']} d" if k.get("dias") else "en las últimas 24 h"
        veces = f", {k['veces']} veces" if k.get("veces", 0) > 1 else ""
        conocidos.append(
            f"Ya jugaste {'con' if k.get('contigo') else 'contra'} {b(k.get('nombre', ''))} {cuando} "
            f"({'ganaste' if k.get('ganaste') else 'perdiste'}){veces}."
        )
    return {
        "sub": alcance,
        "vacio": "",
        "cifra": (
            {
                "txt": f"{pct(c['v'], c['n'])}%",
                "tono": "" if neutro else clase_wr(c["v"], c["n"]),
                "linea2": f"con {esc(mi)} · " + num(f"{c['v']}V {c['n'] - c['v']}D"),
            }
            if c.get("n")
            else None
        ),
        "sin": "" if c.get("n") else f"Sin partidas con {mi}.",
        "racha": racha(c.get("racha"), neutro) if c.get("n") else None,
        "vs": filas_vs(h.get("vs") or [], mi, neutro),
        "conocidos": conocidos,
    }


def estado_carga(p: Mapping[str, Any], cuota: Mapping[str, Any]) -> Json:
    prog = p.get("progreso") or {"hechas": 0, "total": 0}
    cargando = prog["hechas"] < prog["total"]
    txt = f"Cargando {prog['hechas']} de {prog['total']} consultas" if cargando else "Datos completos"
    if cargando and (cuota.get("espera") or 0) > 1:
        txt += f" · Riot deja seguir en {math.ceil(cuota['espera'])} s"
    return {"cargando": cargando, "txt": txt, "ancho": pct(prog["hechas"], prog["total"]) if prog["total"] else 0}


def caras_de(p: Mapping[str, Any]) -> dict[str, str]:
    """El retrato de cada campeón de la partida, por su nombre."""
    return {f["campeon"]: imagen(f.get("icono")) for eq in p["equipos"].values() for f in eq if f.get("campeon")}


def panel(e: Mapping[str, Any]) -> Json:
    """La pestaña Partida con una partida (pantalla de carga, en juego o ya terminada)."""
    p = e["panel"]
    modo = e.get("modo")
    c = estado_carga(p, e.get("cuota") or {})
    yo = p.get("yo") or {}
    mi_fila = next((f for f in p["equipos"]["aliado"] if f.get("soy_yo")), None)
    # Fuera de la Grieta (ARAM, Arena...), lo básico de cada jugador: ni jungla, ni líneas, ni duelo, ni plan.
    basico = not p.get("completo", True)
    # Tu rival directo: el de tu línea o, solo si juegas jungla, su jungla. Con el perfil oculto no hay, y no se pone otro.
    de_jungla = bool(mi_fila and mi_fila.get("rol") == "JUNGLE")
    rival = {} if basico else p.get("rival_linea") or (p.get("jungla") if de_jungla else None) or {}
    neutro = modo == "juego"  # los colores también son una lectura (app.para_el_modo): jugando, solo cifras
    sub = f"En {p.get('cola', '')} no hay posiciones: de cada jugador, su rango y su maestría con el campeón. " if basico else ""
    return {
        "basico": basico,
        "hero": {
            "retrato": imagen(mi_fila.get("icono")) if mi_fila else "",
            "arte": arte((mi_fila or {}).get("icono")),
            # Tu rival directo, al otro lado del corte.
            "rival": rival.get("campeon", ""),
            "arte_rival": arte(rival.get("icono")),
            "cabecera": f"{p.get('cola', '')} · {etapa(modo, p)}",
            "titulo": yo.get("campeon") or "Partida en vivo",
            "rol": ROL_TXT.get(mi_fila.get("rol", ""), "") if mi_fila else "",
            "sub": esc(sub) + (c["txt"] if c["cargando"] else ""),
            "bans": [{"retrato": imagen(x.get("icono")), "nombre": x.get("nombre", "")} for x in p.get("bans") or []],
            "carga": c,
        },
        # Ya acabada no hay nada que cambiar.
        "elegir_rol": None if p.get("terminada") else elegir_rol(p.get("rol")),
        "aliado": [fila(f, basico, neutro) for f in p["equipos"]["aliado"]],
        "rival": [fila(f, basico, neutro) for f in p["equipos"]["rival"]],
        "rival_linea": rival_linea(p.get("rival_linea")),
        "jungla": jungla(p.get("jungla")),
        "lineas": lineas(p.get("lineas") or [], p.get("gank"), modo),
        "historial": historial(p.get("historial"), neutro),
        "lados": lados(p.get("lados"), caras_de(p)),
        "duelo": duelo(p.get("duelo")),
        # El plan es interpretación: solo antes de empezar a jugar (la app ya lo vacía en juego).
        "plan": list(p.get("plan") or []) if modo != "juego" else [],
        "avisos": [{"texto": a.get("texto", ""), "tono": a.get("tono", "")} for a in p.get("avisos") or []],
        "sin_avisos": "Esperando datos…" if c["cargando"] else "Nada que destacar.",
        "notas": notas(p.get("notas")),
        "reglas": list(p.get("recordatorios") or []),
        # Sin reglas (las de la partida propia), es la de otro jugador buscada a mano.
        "ajena": not p.get("recordatorios"),
    }


# --- pestaña Partida: selección de campeón y espera ------------------------------------------------------
def pool(pl: Mapping[str, Any] | None, pos: str | None) -> Json | None:
    """Tus opciones contra el campeón rival de tu posición. Son datos para elegir tú: no se marca ninguno."""
    if not pl:
        return {"vacio": f"Cuando el rival elija a alguien de {pos} verás aquí tus campeones contra él."} if pos else None
    filas = []
    for f in pl.get("filas") or []:
        if f.get("wr") is None:
            master: Json = {"linea2": f"{f['n']} partidas, pocas" if f.get("n") else "sin partidas"}
        else:
            master = {
                "wr": num(f"{f['wr']}%", {1: "bien", -1: "mal"}.get(claro(f["n"], f["v"]), "")),
                "barra": barra_wr(f["v"], f["n"]),
                "n": f["n"],
            }
        filas.append(
            {
                "retrato": imagen(f.get("icono")),
                "nombre": f.get("nombre", ""),
                "master": master,
                "yo": num(f"{f['yo_v']}V {f['yo_n'] - f['yo_v']}D") if f.get("yo_n") else con_tono("—", "suave"),
                "vs": num(f"{f['vs_v']}V {f['vs_n'] - f['vs_v']}D") if f.get("vs_n") else con_tono("—", "suave"),
            }
        )
    rival = pl.get("rival", "")
    return {
        "titulo": f"Tu pool contra {rival}",
        "sub": f"{pl.get('pos', '')} · partidas de Master+ y las tuyas de la temporada",
        "cabeza": ["Campeón", f"Master+ contra {rival}", "Tú con él", f"Tú contra {rival}"],
        "filas": filas,
        "vacio": "" if filas else f"No tienes campeones de {pl.get('pos', '')} con 5 partidas o más esta temporada.",
        "pie": "Ordenado por el % de Master+ (con 8 partidas o más). Son datos para decidir tú.",
    }


# --- pestaña Campeones ---------------------------------------------------------------------------------------
def campeones(d: Mapping[str, Any]) -> Json:
    return {
        "pool": [
            {
                "id": f"{c['campeon']}:{c['pos']}",
                "campeon": c["campeon"],
                "pos": c["pos"],
                "nombre": c["nombre"],
                "retrato": imagen(c["icono"]),
                "sub": f"{ROL_TXT.get(c['pos'], c['pos'])} · {c['v']}V {c['n'] - c['v']}D",
                "wr": {"txt": f"{pct(c['v'], c['n'])}%", "tono": clase_wr(c["v"], c["n"]), "barra": barra_wr(c["v"], c["n"])},
            }
            for c in d["pool"]
        ],
        "vacio": "" if d["pool"] else "Aquí salen los campeones con 5 clasificatorias o más esta temporada en la misma posición.",
    }


def campeon(f: Mapping[str, Any]) -> Json:
    """Un campeón de tu pool: sus rivales, con Master+ y contigo. El orden lo elige quien mira."""
    pos = NOMBRE_POS.get(f["pos"], f["pos"])

    def fila(r: Mapping[str, Any]) -> Json:
        return {
            "campeon": r["campeon"],
            "nombre": r["nombre"],
            "retrato": imagen(r["icono"]),
            "wr": "" if r["wr"] is None else f"{r['wr']}%",
            "tono": {1: "bien", -1: "mal"}.get(r["claro"], ""),
            "barra": None if r["wr"] is None else barra_wr(r["v"], r["n"]),
            "n": separar_miles(r["n"]) if r["n"] else "",
            "oro": "" if r["oro10"] is None else con_signo(r["oro10"]),
            "yo": f"{r['yo_v']}V {r['yo_n'] - r['yo_v']}D" if r["yo_n"] else "",
            "tocan": r["tocan"],
            "orden": r["orden"],
        }

    yo = f"{pct(f['v'], f['n'])}% en tus {f['n']} de la temporada" if f["n"] else "Sin partidas tuyas esta temporada"
    master = f" · {pct(f['master_v'], f['master_n'])}% en {separar_miles(f['master_n'])} de Master+" if f["master_n"] else ""
    return {
        "id": f"{f['campeon']}:{f['pos']}",
        "nombre": f["nombre"],
        "retrato": imagen(f["icono"]),
        "arte": arte(f["icono"]),
        "cabecera": f"Campeones · {pos}",
        "sub": yo + master,
        "aviso": ""
        if f["contado"]
        else "Aún no se han contado sus partidas de Master+. Se hace solo en unos minutos, mientras no estés en partida.",
        "filas": [fila(r) for r in f["rivales"]],
        "pie": "En color, los duelos en los que la diferencia es clara para las partidas que hay; en gris puede ser casualidad. "
        "El oro es de media sobre el rival al 10.",
    }


def duelo_de(d: Mapping[str, Any] | None) -> Json:
    if not d:
        return {"duelo": None, "aviso": "Durante la partida no se enseña el duelo. Vuelve al acabar."}
    return {"duelo": duelo(d), "aviso": ""}


def seleccion(s: Mapping[str, Any]) -> Json:
    mio = s.get("mio")
    if s.get("basico"):
        return seleccion_basica(s)
    h = s.get("historial") or {}
    c = h.get("campeon") or {}
    if not mio:
        sub = "Cuando elijas campeón verás aquí tu historial con él."
    elif c.get("n"):
        sub = (
            num(f"{c['v']}V {c['n'] - c['v']}D")
            + f" con {esc(mio['nombre'])} esta temporada{esc(h.get('cola_txt', ''))} · "
            + num(f"{pct(c['v'], c['n'])}%", clase_wr(c["v"], c["n"]))
        )
    else:
        sub = f"Sin partidas con {esc(mio['nombre'])} esta temporada"
    pos = s.get("pos")
    que_se_ve = (
        "Solo campeones y tu historial contra ellos. "
        "En clasificatoria los nombres de tus aliados están ocultos y la app no intenta averiguarlos."
    )
    if pos and not s.get("duelo"):
        que_se_ve += f" Tu duelo de {pos} sale cuando el rival elija a alguien de esa posición."
    vs = h.get("vs") or []
    return {
        "hero": {
            "retrato": imagen(mio.get("icono")) if mio else "",
            "arte": arte(mio.get("icono")) if mio else "",
            "titulo": mio["nombre"] if mio else "Aún no has elegido",
            "sub": sub,
            "racha": racha(c.get("racha")),
        },
        "pool": pool(s.get("pool"), pos),
        "vs": {
            "sub": f"tus {h.get('n', 0)} clasificatorias{h.get('cola_txt', '')} de la temporada",
            "filas": filas_vs(vs, mio["nombre"] if mio else "") if vs else None,
            "vacio": "" if vs else "El rival aún no ha elegido.",
        },
        "duelo": duelo(s.get("duelo")),
        "notas": notas(s.get("notas")),
        "que_se_ve": que_se_ve,
        "elegir_rol": elegir_rol(s.get("rol")),
    }


def seleccion_basica(s: Mapping[str, Any]) -> Json:
    """La selección fuera de la Grieta (ARAM, Arena...): sin posiciones ni duelos; los rivales, en la pantalla de carga."""
    mio = s.get("mio")
    modo = s.get("modo", "")
    return {
        "hero": {
            "retrato": imagen(mio.get("icono")) if mio else "",
            "arte": arte(mio.get("icono")) if mio else "",
            "titulo": mio["nombre"] if mio else "Aún no has elegido",
            "sub": esc(f"{modo}: el panel con los diez sale en la pantalla de carga."),
            "racha": None,
        },
        "pool": None,
        "vs": {"sub": "", "filas": None, "vacio": f"En {modo} los rivales no se ven hasta la pantalla de carga."},
        "duelo": None,
        "notas": notas(s.get("notas")),
        "que_se_ve": f"En {modo} no hay posiciones: en la pantalla de carga verás el rango de cada jugador y su maestría "
        "con el campeón que lleva.",
        "elegir_rol": None,
    }


def espera(e: Mapping[str, Any]) -> Json:
    """Sin partida ni selección: lo siguiente que hay que hacer, una sola cosa (poner la clave, revisar la conexión,
    corregir la cuenta, abrir el cliente), y cómo sale el overlay; o que el modo de esta partida está apagado."""
    sync = e.get("sync") or {}
    ov = e.get("overlay") or {}
    clave = e.get("clave") or {}
    if clave.get("sin_conexion"):
        titulo = "Sin conexión con Riot"
        texto = "Revisa tu conexión a internet. La app lo vuelve a intentar sola."
    elif clave.get("pendiente"):
        titulo = "Comprobando tu clave"
        texto = "No tienes que hacer nada: en cuanto valga, este aviso se va solo."
    elif clave.get("error"):
        titulo = "Pon tu clave de Riot"
        texto = "Pégala arriba. Con ella, la app pide a Riot los datos de tus partidas."
    elif e.get("apagada"):
        titulo = f"{e['apagada']}: sin panel"
        texto = (
            "Este modo está apagado en Ajustes, en Modos de juego: no salen el panel ni el overlay, y no se graba. "
            "El buscador de arriba sigue funcionando."
        )
    elif e.get("fase"):
        titulo = e.get("fase_txt", "")
        if e.get("modo", "previa") == "previa":
            texto = "En cuanto entres en partida, el panel se rellena solo."
        else:
            texto = "El panel se rellena en cuanto Riot dé los datos de la partida."
    elif clave.get("no_existen"):
        titulo = f"No encuentro {clave['no_existen'][0]}"
        texto = "Corrige el nombre en Ajustes, en Tus cuentas. Va como Nombre#TAG, igual que en el cliente del LoL."
    else:
        titulo = e.get("fase_txt", "")
        texto = "Abre el cliente del LoL: la app reconoce tu cuenta sola."
    return {
        "titulo": titulo,
        "texto": texto,
        "sync": (
            {
                "txt": "Descargando tu historial de la temporada · ",
                "num": f"{sync['hechas']} de {sync['total']}",
                "ancho": pct(sync["hechas"], sync["total"]) / 100,
            }
            if sync.get("total") and sync.get("hechas", 0) < sync["total"]
            else None
        ),
        "pasos": bool(ov.get("activo")) and not e.get("apagada"),
        "teclas": teclas(ov.get("atajo")),
        "aviso": ov.get("aviso") or "",
        "apagada": bool(e.get("apagada")),
    }


def inicio(revs: Mapping[str, Any], pl: Mapping[str, Any], ahora: datetime | None = None) -> Json | None:
    """La app abierta sin partida: lo tuyo de un vistazo. None si aún no hay ninguna partida (sale vistas.espera)."""
    lista = revs.get("lista") or []
    mios = campeones(pl)["pool"][:5]
    if not lista and not mios:
        return None
    p = revs.get("progreso")
    return {
        "ultima": {**item_lista(lista[0]), "arte": arte(lista[0].get("icono"))} if lista else None,
        "recientes": [item_lista(x) for x in lista[1:6]],
        "hoy": hoy(lista, ahora),
        "objetivo": _objetivo(p["objetivo"]) if p else None,
        "pool": mios,
    }


# --- overlay -------------------------------------------------------------------------------------------------
def fila_overlay(f: Mapping[str, Any], basico: bool = False, neutro: bool = False) -> Json:
    """Un jugador en el overlay. basico: fuera de la Grieta, su maestría con el campeón en vez de sus partidas.
    neutro: ya jugando, sin verde ni rojo."""
    muestra = f.get("muestra") or {}
    wr: Json = {"cargando": True}
    if basico:
        if f.get("maestria") is not None:
            wr = {"txt": miles(f["maestria"]), "tono": "", "linea2": "maestría"}
        elif f.get("oculto"):
            wr = {"txt": "—", "tono": "suave", "linea2": ""}
    elif muestra.get("n"):
        c = f.get("camp") or {}
        if c.get("n"):
            wr = {"txt": f"{c['v']}V {c['n'] - c['v']}D", "tono": "" if neutro else clase_wr(c["v"], c["n"]), "linea2": "con él"}
        else:
            wr = {
                "txt": f"{muestra['v']}V {muestra['n'] - muestra['v']}D",
                "tono": "" if neutro else clase_wr(muestra["v"], muestra["n"]),
                "linea2": "últimas",
            }
    return {
        "soy_yo": bool(f.get("soy_yo")),
        "rol": rol(f.get("rol")),
        "retrato": imagen(f.get("icono")),
        "nombre": f.get("nombre", ""),
        "etiquetas": etiquetas(f.get("etiquetas") or [], 2),
        "campeon": f.get("campeon", ""),
        "rango": rango(f, compacto=True),
        "wr": wr,
    }


def overlay(e: Mapping[str, Any]) -> Json:
    """La ventana encima del juego: lo justo para leerlo en dos segundos. En partida, la app ya ha quitado lo que Riot
    no deja enseñar (plan, veredictos, duelo, mapa del jungla): aquí además no se piden."""
    p = e.get("panel")
    if not p or p.get("terminada"):  # en la carga de la siguiente, hasta que Riot la da, el panel aún es el de la anterior
        return {"esperando": True}
    modo = e.get("modo")
    basico = not p.get("completo", True)
    # Si no juegas jungla, tu rival de línea ocupa el sitio del jungla rival (por dónde empieza el jungla va en el plan).
    rl = p.get("rival_linea")
    j = p.get("jungla")
    ns = notas(p.get("notas"))
    avisos = p.get("avisos") or []
    if modo == "juego":
        destacado = {
            "titulo": "Datos destacados",
            "plan": [],
            "avisos": [{"texto": a.get("texto", ""), "tono": ""} for a in avisos[: max(1, 3 - len(ns))]],
        }
    else:
        destacado = {
            "titulo": "Antes de empezar",
            "plan": list(p.get("plan") or []),
            "avisos": [{"texto": a.get("texto", ""), "tono": a.get("tono", "")} for a in avisos[: 1 if len(ns) > 1 else 2]],
        }
    destacado["notas"] = ns
    tabla = lados(p.get("lados"), caras_de(p))
    if tabla and tabla["falta"]:
        tabla = None
    con_duelo = bool(modo != "juego" and p.get("duelo") and not tabla)
    return {
        "esperando": False,
        "titulo": etapa(modo, p),
        "cola": p.get("cola", ""),
        "atajo": "Suelta" if modo == "juego" else "En partida, mantén",
        "teclas": teclas((e.get("overlay") or {}).get("atajo")),
        "basico": basico,
        "aliado": [fila_overlay(f, basico, modo == "juego") for f in p["equipos"]["aliado"]],
        "rival": [fila_overlay(f, basico, modo == "juego") for f in p["equipos"]["rival"]],
        "jungla": (
            {
                "titulo": f"Tu rival de línea · {rl.get('campeon', '')}",
                "sub": f"{rl.get('n', 0)} partidas de {NOMBRE_POS.get(rl.get('rol', ''), '')}"
                f" · {rl.get('n_lineas', 0)} líneas de tiempo",
                "tarjetas": tarjetas(rl, compacto=True),
            }
            if rl
            else {
                "titulo": f"Jungla rival · {j.get('campeon', '')}",
                "sub": f"{j.get('n', 0)} partidas · {j.get('n_lineas', 0)} líneas de tiempo",
                "tarjetas": tarjetas(j, compacto=True),
            }
            if j
            else None
        ),
        # Ocupa el sitio del duelo, y es la misma antes de empezar y jugando. Sin partidas bastantes no quita sitio.
        "lados": None if con_duelo else tabla,
        "duelo": duelo(p.get("duelo"), compacto=True) if con_duelo else None,
        "destacado": destacado,
    }


# --- revisiones ----------------------------------------------------------------------------------------------
def hoy(lista: Sequence[Mapping[str, Any]], ahora: datetime | None = None) -> Json | None:
    """Lo de hoy: victorias, derrotas, LP y la racha (de la más antigua a la última). None si hoy no hay nada."""
    ahora = ahora or datetime.now()
    corte = ahora.replace(hour=HORA_CORTE, minute=0, second=0, microsecond=0)
    if ahora.hour < HORA_CORTE:
        corte -= timedelta(days=1)
    de_hoy = [x for x in lista if x["fecha"] >= corte.timestamp() * 1000]
    if not de_hoy:
        return None
    v = sum(1 for x in de_hoy if x["gana"])
    con_lp = [x["lp"] for x in de_hoy if x.get("lp") is not None]
    return {
        "v": v,
        "d": len(de_hoy) - v,
        "lp": lp(sum(con_lp)) if con_lp else None,
        "racha": [bool(x["gana"]) for x in reversed(de_hoy)],
    }


def item_lista(x: Mapping[str, Any]) -> Json:
    return {
        "id": x["id"],
        "gana": bool(x["gana"]),
        "campeon": x["campeon"],
        "kda": "/".join(str(n) for n in x["kda"]),
        "linea2": f"{fecha(x['fecha'])} · {x['duracion']}",
        "retrato": imagen(x.get("icono")),
        "lp": lp(x.get("lp")),
        "pos": x.get("pos", ""),
        "cola": str(x.get("cola", "")),
    }


def filtros(lista: Sequence[Mapping[str, Any]]) -> Json:
    """Por qué se pueden filtrar las partidas revisadas: solo lo que hay en ellas, de más a menos veces. Con una sola
    opción no hay nada que elegir y no sale."""

    def opciones(clave: str, nombres: Mapping[str, str], todas: str) -> list[Json]:
        hay = {str(x.get(clave, "")) for x in lista}
        ops = [{"id": k, "txt": t} for k, t in nombres.items() if k in hay]
        return [{"id": "", "txt": todas}, *ops] if len(ops) > 1 else []

    veces = Counter(x["campeon"] for x in lista)
    iconos = {x["campeon"]: imagen(x.get("icono")) for x in lista}
    campeones = [
        {"nombre": c, "retrato": iconos[c], "tip": f"{n} {'partida' if n == 1 else 'partidas'}"} for c, n in veces.most_common()
    ]
    return {
        "resultado": [{"id": "", "txt": "Todas"}, {"id": "v", "txt": "Ganadas"}, {"id": "d", "txt": "Perdidas"}],
        "pos": opciones("pos", ROL_TXT, "Todas"),
        "cola": opciones("cola", {str(SOLO_DUO): "Solo/dúo", str(FLEXIBLE): "Flexible", str(DE_CINCO): "De 5"}, "Todas"),
        "campeones": campeones if len(campeones) > 1 else [],
    }


def tendencia(nombre: str, filas: Sequence[Mapping[str, Any]] | None) -> Json | None:
    if not filas:
        return None
    return {
        "nombre": nombre,
        "filas": [
            {
                "nombre": f["nombre"],
                "barra": barra_wr(f["v"], f["n"]),
                "pct": f"{pct(f['v'], f['n'])}%",
                "tono": clase_wr(f["v"], f["n"]),
                "n": f["n"],
                "tip": f"{f['v']}V {f['n'] - f['v']}D",
            }
            for f in filas
        ],
    }


FILTROS_MUERTES = {"todas": "Todas", "antes": "<15 min", "despues": "15+ min", "derrotas": "Derrotas"}


def mapa_muertes(lista: Sequence[Mapping[str, Any]]) -> Json | None:
    """Tus muertes de las partidas revisadas, todas vistas desde la base azul, con los filtros ya hechos."""
    if not lista:
        return None

    def punto(m: Mapping[str, Any]) -> Json:
        return {
            "xy": en_mapa(m["x"], m["y"]),
            "id": m["id"],
            "tip": f"{m['campeon']} · {m['t']}",
            "tip2": f"ante {m['asesino']} · {'victoria' if m['gana'] else 'derrota'}",
        }

    filtros = {
        "todas": list(lista),
        "antes": [m for m in lista if m["ms"] < 15 * 60000],
        "despues": [m for m in lista if m["ms"] >= 15 * 60000],
        "derrotas": [m for m in lista if not m["gana"]],
    }
    return {
        "n": len(lista),
        "botones": [{"id": k, "txt": v} for k, v in FILTROS_MUERTES.items()],
        "puntos": {k: [punto(m) for m in v] for k, v in filtros.items()},
    }


def _cifra(x: float, f: Mapping[str, Any]) -> str:
    return f"{x:.{f['decimales']}f}".replace(".", ",")


def _fila_progreso(f: Mapping[str, Any]) -> Json:
    tope = max((abs(x) for x in f["bloques"]), default=0) or 1
    return {
        "id": f["id"],
        "nombre": f["nombre"],
        "tu": _cifra(f["tu"], f) + f["unidad"],
        "rival": _cifra(f["rival"], f) + f["unidad"],
        "tono": {"favor": "bien", "contra": "mal"}.get(f["estado"], ""),
        "bloques": [round(x / tope, 3) for x in f["bloques"]],
        "tip": f"{f['n']} partidas, de las más antiguas a las últimas",
        "cambio": {"mejor": "Mejorando", "peor": "Empeorando"}.get(f["cambio"], ""),
        "tono_cambio": {"mejor": "bien", "peor": "mal"}.get(f["cambio"], ""),
    }


def _objetivo(o: Mapping[str, Any] | None) -> Json | None:
    if not o:
        return None
    meta = _cifra(o["meta"], o) + o["unidad"]
    antes = ""
    if o["antes_n"]:
        antes = f"Antes de ponértelo, {o['antes_v']} de {separar_miles(o['antes_n'])} ({pct(o['antes_v'], o['antes_n'])}%)."
    ahora = f"Lo cumples en {o['v']} de {o['n']} ({pct(o['v'], o['n'])}%). " if o["n"] else ""
    return {
        "id": o["id"],
        "de": o["pos"],
        "titulo": f"{o['nombre']}: {meta} o {'menos' if o['menos'] else 'más'}",
        "pos": ROL_TXT.get(o["pos"], ""),
        "partidas": list(o["partidas"]),
        "conseguido": bool(o["conseguido"]),
        "texto": (ahora or "Empieza a contar en tu próxima partida. ") + antes,
    }


def progreso(p: Mapping[str, Any] | None) -> Json | None:
    """Tu progreso por posición: lo que se repite en contra y a favor, lo que no se sostiene y tu objetivo."""
    if not p:
        return None
    posiciones = []
    for x in p["posiciones"]:
        grupos = {e: [_fila_progreso(f) for f in x["filas"] if f["estado"] == e] for e in ("contra", "favor")}
        nada = [f["nombre"].lower() for f in x["filas"] if not f["estado"]]
        o = x["objetivos"]
        posiciones.append(
            {
                "id": x["pos"],
                "txt": ROL_TXT.get(x["pos"], x["pos"]),
                "sub": f"{separar_miles(x['n'])} clasificatorias de la temporada, cada una frente a tu rival de posición",
                "grupos": [
                    {"titulo": t, "id": e, "filas": grupos[e]}
                    for e, t in (("contra", "Se repite en tu contra"), ("favor", "Se repite a tu favor"))
                    if grupos[e]
                ],
                "nada": f"Sin diferencia que se sostenga: {', '.join(nada)}." if nada else "",
                "objetivos": (
                    f"{o['vistas']} de tus {o['n']} muertes revisadas fueron justo antes de un objetivo rival. "
                    + (
                        f"Son más de las que tocarían por azar (unas {round(o['azar'])}): se repite."
                        if o["sostiene"]
                        else f"Por azar tocarían unas {round(o['azar'])}, así que no es un patrón."
                    )
                    if o
                    else ""
                ),
            }
        )
    return {
        "posiciones": posiciones,
        "falta": "" if posiciones else f"Sale con {p['minimo']} clasificatorias en la misma posición. Llevas {p['mas']}.",
        "objetivo": _objetivo(p["objetivo"]),
    }


def revisiones(datos: Mapping[str, Any], ahora: datetime | None = None) -> Json:
    lista = datos.get("lista") or []
    v = sum(1 for x in lista if x["gana"])
    t = datos.get("tendencias")
    return {
        "lista": [item_lista(x) for x in lista],
        "filtros": filtros(lista),
        "resumen": f"{v}V {len(lista) - v}D" if lista else "",
        "hoy": hoy(lista, ahora),
        "tendencias": (
            {
                "sub": f"{t['n']} clasificatorias de la temporada · la barra es lo que se aparta del 50%",
                "tablas": [
                    x
                    for x in (
                        tendencia("Sesión", t.get("sesion")),
                        tendencia("Hora", t.get("franjas")),
                        tendencia("Duración", t.get("duracion")),
                        tendencia("Contra tu rival de posición", t.get("rivales")),
                    )
                    if x
                ],
            }
            if t
            else None
        ),
        "muertes": mapa_muertes(datos.get("muertes") or []),
        "progreso": progreso(datos.get("progreso")),
    }


def quien(o: Mapping[str, Any]) -> str:
    return ("tu equipo, contigo" if o.get("participaste") else "tu equipo, sin ti") if o.get("tuyo") else "rival"


def separar(puntos: Sequence[Sequence[float]], minimo: float = 0.056) -> list[list[float]]:
    """Los mismos puntos del mapa (de 0 a 1), apartando lo justo los que se pisan. minimo: lo que mide un punto dibujado."""
    salida = [list(p) for p in puntos]
    for _ in range(30):
        quietos = True
        for i, a in enumerate(salida):
            for c in salida[i + 1 :]:
                dx, dy = c[0] - a[0], c[1] - a[1]
                d = math.hypot(dx, dy)
                if d >= minimo - 1e-6:
                    continue
                quietos = False
                ux, uy = (dx / d, dy / d) if d else (1.0, 0.0)
                mitad = (minimo - d) / 2
                a[0], a[1] = a[0] - ux * mitad, a[1] - uy * mitad
                c[0], c[1] = c[0] + ux * mitad, c[1] + uy * mitad
        if quietos:
            break
    return [[min(1.0, max(0.0, x)), min(1.0, max(0.0, y))] for x, y in salida]


def recorrido(r: Mapping[str, Any] | None) -> Json | None:
    """Los primeros minutos en el mapa: tú y el jungla rival, con dónde estaba cada uno. None si la revisión no lo tiene."""
    if not r:
        return None

    def punto(p: Sequence[Any]) -> Json:
        return {"xy": en_mapa(p[0], p[1]), "donde": p[2]}

    minutos: list[Json] = [{"min": str(m["min"]), "yo": punto(m["yo"]), "rival": punto(m["rival"])} for m in r["minutos"]]
    puntos: list[Json] = [m[de] for m in minutos for de in ("yo", "rival")]
    for p, xy in zip(puntos, separar([p["xy"] for p in puntos]), strict=True):
        p["xy"] = xy
    return {
        "rival": r["rival"],
        "minutos": minutos,
    }


def contraste(c: Mapping[str, Any] | None) -> Json | None:
    """La tabla de top o bot de esa partida con lo que pasó debajo de cada cifra. None si la revisión no la tiene.
    La fila del choque de junglas, que se quitó, puede seguir en revisiones guardadas: no se enseña."""
    if not c:
        return None

    def celda(x: Mapping[str, Any]) -> Json:
        return {"txt": f"{x['pct']}%", "paso": x["paso"]["txt"], "tono": x["paso"]["tono"]}

    return {
        "tu": " ".join(t for t in (c["tu"], c["ritmo"]) if t),
        "cabeceras": [
            {
                "lado": lado.capitalize(),
                "quienes": f"{' + '.join(c[lado]['mios'])} vs {' + '.join(c[lado]['suyos'])}",
                "aqui": c["al_tres"] == lado,
            }
            for lado in ("top", "bot")
        ],
        "filas": [
            {"que": f["que"], "celdas": [celda(f["top"]), celda(f["bot"])]}
            for f in c["filas"]
            if not f["que"].startswith("Si chocáis")
        ],
    }


def detalle(r: Mapping[str, Any], dif_oro: Sequence[int] | None) -> Json:
    """La revisión de una partida, con el gráfico de oro si se sabe la diferencia minuto a minuto."""
    liga_txt = liga(r["lp"]) if r.get("lp") else ""
    comp = r.get("comparacion")
    ref = r.get("referencia")
    return {
        "id": r["id"],
        "gana": bool(r["gana"]),
        "resultado": "Victoria" if r["gana"] else "Derrota",
        "campeon": r["campeon"],
        "duracion": r["duracion"],
        "retrato": imagen(r.get("icono")),
        "arte": arte(r.get("icono")),
        "cabecera": " · ".join(t for t in (fecha(r["fecha"]), liga_txt) if t),
        "lp": lp((r.get("lp") or {}).get("cambio")),
        # La partida entera en el reproductor de la app, si aún tiene el vídeo; si no, la carpeta (los clips).
        "video": str(r.get("video") or ""),
        "antes": ANTES_DE_MORIR_S,
        "grabacion": bool(r.get("carpeta")),
        "metricas": [
            {"que": "KDA", "kda": [str(n) for n in r["kda"]]},
            {"que": "CS/min", "v": coma(r["cs_min"])},
            {"que": "Part. en kills", "v": f"{r['kp']}%"},
            {"que": "Daño del equipo", "v": f"{r['dano_pct']}%"},
            {"que": "Visión", "v": str(r["vision"]), "sub": f"{r['wards']} wards · {r['control']} de control"},
        ],
        "resumen": oro.resumen(dif_oro, r["duracion"]) if dif_oro else "",
        "costaron": oro.antes_de_objetivo(r["muertes"], r["objetivos"]) if dif_oro else "",
        "corte": oro.desde(dif_oro, r["duracion"]) if dif_oro else 0,
        "grafico": oro.grafico(dif_oro, r["duracion"], r["objetivos"], r["muertes"]) if dif_oro else None,
        "muertes": [
            {
                "t": m["t"],
                "asesino": m["asesino"],
                "ayudas": ", ".join(m.get("ayudas") or []),
                "linea2": f"{m['donde']} · {m['rivales']} rival{'' if m['rivales'] == 1 else 'es'}",
                "perdido": m.get("perdido") or "",
                "clip": bool(m.get("clip")),
                # La imagen del clip y, si no lo hay (o ya no está), el trozo de mapa donde moriste.
                "foto": f"image://clip/{r['id']}/{i}" if m.get("clip") else "",
                "xy": en_mapa(m["x"], m["y"]) if "x" in m else None,
                "s": m["ms"] / 1000,  # dónde cae en el reloj de la partida, para verla en el reproductor
                "video": f"{m['video']['archivo']} · {m['video']['en']}" if not m.get("clip") and m.get("video") else "",
            }
            for i, m in enumerate(r["muertes"])
        ],
        "recorrido": recorrido(r.get("recorrido")),
        "lados": contraste(r.get("lados")),
        "comparacion": (
            {
                "rival": comp.get("rival", ""),
                "filas": [
                    {
                        "min": m,
                        "oro": diferencia(d["oro"][0], d["oro"][1]),
                        "cs": diferencia(d["cs"][0], d["cs"][1]),
                        "xp": diferencia(d["xp"][0], d["xp"][1]),
                        "nivel": diferencia(d["nivel"][0], d["nivel"][1]),
                    }
                    for m, d in (comp.get("minutos") or {}).items()
                ],
            }
            if comp
            else None
        ),
        "prevision": [
            {"tema": f["tema"], "dijo": f["dijo"], "paso": f["paso"], "acierto": bool(f["acierto"])}
            for f in r.get("prevision") or []
            if f["tema"] != "Primer gank del jungla rival"  # quitada en la 3.0: puede seguir en revisiones guardadas
        ],
        "referencia": tabla_comparacion(ref, "Tú: esta partida.") if ref else None,
        "ref_titulo": f"Comparado con {ref['ref']}" if ref else "",
        "objetivos": [
            {"t": o["t"], "nombre": o["nombre"], "tuyo": bool(o["tuyo"]), "quien": quien(o)} for o in r.get("objetivos") or []
        ],
    }


# --- grabaciones y reproductor ------------------------------------------------------------------------------
def titulo_partida(rev: Mapping[str, Any] | None) -> Json:
    """'Victoria · Graves' en su tono, o 'Sin revisión' (una partida que Riot no publicó, o sin cuenta tuya)."""
    if not rev:
        return {"txt": "Sin revisión", "tono": "suave", "campeon": "", "resultado": ""}
    resultado = "Victoria" if rev.get("gana") else "Derrota"
    return {
        "txt": f"{resultado} · {rev.get('campeon', '')}",
        "tono": "bien" if rev.get("gana") else "mal",
        "campeon": str(rev.get("campeon", "")),
        "resultado": resultado,
    }


def grabaciones(d: Mapping[str, Any]) -> Json:
    """La pestaña Grabaciones: lo que ocupan frente al tope y las partidas con el vídeo entero, la más nueva arriba."""
    uso = d.get("uso") or {}
    max_gb = float(d.get("max_gb") or 0)
    total = float(uso.get("total") or 0)
    tope = max_gb * 1024**3
    solo_clips = int(uso.get("partidas") or 0) - int(uso.get("con_video") or 0)
    lista = []
    for x in d.get("lista") or []:
        rev = x.get("revision")
        t = titulo_partida(rev)
        partes = [fecha(x["empieza"] * 1000)]
        if x.get("grabando"):
            partes.append("grabando ahora")
        else:
            partes.append(f"{duracion(x.get('video_s') or 0)} de vídeo")
        lista.append(
            {
                "nombre": x["nombre"],
                "titulo": t["txt"],
                "tono": t["tono"],
                "kda": "/".join(str(n) for n in rev["kda"]) if rev and rev.get("kda") else "",
                "retrato": imagen(rev.get("icono")) if rev else "",
                "linea2": " · ".join(partes),
                "tamano": tamano(x.get("bytes") or 0),
                "grabando": bool(x.get("grabando")),
                "revision": str(rev.get("id") or "") if rev else "",
            }
        )
    return {
        "lista": lista,
        "uso": {
            "txt": f"{tamano(total)} de {max_gb:g} GB" if max_gb else tamano(total),
            "frac": min(1.0, total / tope) if tope else 0.0,
            "lleno": bool(tope) and total >= tope * 0.9,
        },
        "nota": (
            "Al pasar del tope, las partidas más viejas pierden el vídeo entero; su revisión y los clips de tus muertes "
            "se quedan. El tope se cambia en Ajustes."
        ),
        "solo_clips": (
            f"Y {solo_clips} partida{'' if solo_clips == 1 else 's'} más solo con los clips de tus muertes, en Revisiones."
            if solo_clips > 0
            else ""
        ),
        "vacio": (
            "En la demo no hay grabaciones."
            if d.get("demo")
            else "Aún no hay ninguna partida grabada. Se graban solas las partidas en la Grieta."
            if d.get("grabar")
            else "La grabación está apagada: se enciende en Ajustes > Grabación."
        ),
    }


def reproductor(v: Mapping[str, Any]) -> Json:
    """Lo que necesita el reproductor de la app: los trozos del vídeo (como url), las marcas y la cabecera."""
    if not v.get("ok"):
        return {"ok": False, "error": str(v.get("error") or "No se puede ver esa partida.")}
    rev = v.get("revision")
    t = titulo_partida(rev)
    reloj = bool(v.get("reloj"))
    piezas = [{"url": Path(p["ruta"]).as_uri(), "desde": p["desde"], "dur": p["dur"]} for p in v.get("piezas") or []]
    sub = [fecha((v.get("empieza") or 0) * 1000)]
    if rev and rev.get("kda"):
        sub.append("/".join(str(n) for n in rev["kda"]))
    if not reloj:
        sub.append("sin el reloj de la partida: los tiempos son del vídeo")
    return {
        "ok": True,
        "nombre": v["nombre"],
        "titulo": t["txt"],
        "tono": t["tono"],
        "retrato": imagen(rev.get("icono")) if rev else "",
        "sub": " · ".join(sub),
        "reloj": reloj,
        "piezas": piezas,
        "inicio": min((p["desde"] for p in piezas), default=0.0),
        "fin": max((p["desde"] + p["dur"] for p in piezas), default=0.0),
        "muertes": [
            {
                "s": m["s"],
                "t": m["t"],
                "tip": f"Mueres · {m['t']}",
                "tip2": " · ".join(x for x in (f"ante {m['asesino']}" if m.get("asesino") else "", m.get("donde", "")) if x),
            }
            for m in v.get("muertes") or []
        ],
        "objetivos": [
            {"s": o["s"], "tuyo": o["tuyo"], "tip": f"{o['nombre']} · {o['t']}", "tip2": "tu equipo" if o["tuyo"] else "rival"}
            for o in v.get("objetivos") or []
        ],
        "antes": ANTES_DE_MORIR_S,
    }


# --- ajustes, novedades y demo ----------------------------------------------------------------------------
def ajustes(a: Mapping[str, Any]) -> Json:
    """El formulario de Ajustes con lo guardado."""
    campeones = list(a.get("campeones") or [])
    nombre_de = {str(c["id"]): c["nombre"] for c in campeones}
    partidas = a.get("referencias_partidas") or {}

    def estado_ref(cid: str) -> str:
        n = partidas.get(cid)
        if n is None:
            return ""
        return f"{n} partidas suyas con ese campeón" if n else "buscando sus partidas…"

    perfil = a.get("perfil_partidas")
    version = a.get("version") or {}
    modos = a.get("modos") or {}
    return {
        "rol": a.get("rol") or "JUNGLE",
        "roles": OPCIONES_ROL,
        "modos": [
            {"k": k, "v": nombre, "activo": modo_activo(modos, k), "nota": NOTA_MODO.get(k, "")} for k, nombre in MODOS.items()
        ],
        "overlay": bool(a.get("overlay")),
        "atajo": a.get("atajo_overlay", ""),
        "opacidad": math.floor((a.get("overlay_opacidad") or 0.94) * 100 + 0.5),
        "siempre": bool(a.get("siempre_en_marcha")),
        "grabar": bool(a.get("grabar")),
        "codificador": "cpu" if a.get("grabacion_codificador") == "cpu" else "auto",
        "max_gb": str(a.get("grabacion_max_gb") or ""),
        "uso_grabaciones": uso_grabaciones(a.get("uso_grabaciones")),
        "cuentas": "\n".join(a.get("cuentas") or []),
        "reglas": "\n".join(a.get("recordatorios") or []),
        "comparar": [{"k": k, "v": v} for k, v in (a.get("opciones_comparar") or {}).items()],
        "comparar_con": a.get("comparar_con", ""),
        "perfil": a.get("perfil_base") or "",
        "perfil_estado": "" if perfil is None else f"{perfil} partidas suyas guardadas" if perfil else "buscando sus partidas…",
        "referencias": [
            {"campeon": nombre_de.get(str(cid), str(cid)), "texto": rid, "estado": estado_ref(str(cid))}
            for cid, rid in (a.get("referencias") or {}).items()
        ],
        "notas": [
            {"campeon": nombre_de.get(str(cid), str(cid)), "texto": txt, "estado": ""}
            for cid, txt in (a.get("notas") or {}).items()
        ],
        "campeones": sorted(c["nombre"] for c in campeones),
        "version": f"Deep Prep {version.get('version', '')}"
        + (
            f" · la {version.get('nueva', '')} se instala sola cuando cierres esta ventana, fuera de partida"
            if version.get("lista")
            else ""
        ),
    }


def cuentas_mal(rids: Sequence[str]) -> str:
    """El aviso de Ajustes con tus cuentas que Riot no conoce ('' si no hay ninguna)."""
    return f"No encuentro {' ni '.join(rids)}. Escríbela igual que en el cliente del LoL, con su #TAG." if rids else ""


def uso_grabaciones(u: Mapping[str, Any] | None) -> str:
    """'Ahora ocupan 11,2 GB: 5 partidas con el vídeo entero y 77 solo con los clips.' ('' sin datos)."""
    if not u or not u.get("partidas"):
        return "Aún no hay partidas grabadas." if u else ""
    con, solo_clips = u["con_video"], u["partidas"] - u["con_video"]
    partes = [f"{con} partida{'' if con == 1 else 's'} con el vídeo entero"] if con else []
    if solo_clips:
        partes.append(f"{solo_clips} solo con los clips" if con else f"{solo_clips} partidas solo con los clips")
    return f"Ahora ocupan {tamano(u['total'])}: {' y '.join(partes)}."


def leer_filas(filas: Sequence[Sequence[str]], campeones: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Notas y referencias por campeón de las filas del formulario: {id del campeón: texto}. Las filas sin campeón
    conocido o sin texto no cuentan."""
    out: dict[str, str] = {}
    por_nombre = {str(c["nombre"]).lower(): c["id"] for c in campeones}
    for nombre, texto in filas:
        cid = por_nombre.get(str(nombre).strip().lower())
        if cid is not None and str(texto).strip():
            out[str(cid)] = str(texto).strip()
    return out


def novedades(n: Mapping[str, Any] | None) -> Json | None:
    """Notas de la versión: las líneas que empiezan por '-', '*' o '•' son puntos; el resto, párrafos."""
    if not n:
        return None
    lineas = [l.strip() for l in str(n.get("notas") or "").split("\n") if l.strip()]
    return {
        "version": n.get("version", ""),
        "parrafos": [re.sub(r"^#+\s*", "", l) for l in lineas if not re.match(r"^[-*•]", l)],
        "puntos": [re.sub(r"^[-*•]\s*", "", l) for l in lineas if re.match(r"^[-*•]", l)],
    }


# En el orden de una partida. Las cuatro primeras son de la partida de ejemplo (las cambia la app, y con ellas el
# overlay); Revisiones y Ajustes son pestañas. overlay: la escena también sale encima del juego.
ESCENAS: list[Json] = [
    {
        "id": "inicio",
        "nombre": "Inicio",
        "vista": "partida",
        "overlay": False,
        "txt": "La app abierta sin partida: tu última, tu objetivo, las recientes y tus campeones.",
    },
    {
        "id": "seleccion",
        "nombre": "Selección de campeón",
        "vista": "partida",
        "overlay": False,
        "txt": "Antes de elegir: tu duelo en partidas de Master+, tu pool contra el rival "
        "y tu historial contra lo que van eligiendo.",
    },
    {
        "id": "carga",
        "nombre": "Pantalla de carga",
        "vista": "partida",
        "overlay": True,
        "txt": "Mientras carga: los diez jugadores, el jungla rival y su mapa, y dónde va a haber errores. "
        "También sale encima del juego.",
    },
    {
        "id": "juego",
        "nombre": "En partida",
        "vista": "partida",
        "overlay": True,
        "txt": "Ya jugando, solo datos de antes de empezar: sin plan, sin veredictos ni mapa del jungla, "
        "como piden las normas de Riot.",
    },
    {
        "id": "revisiones",
        "nombre": "Revisiones",
        "vista": "revisiones",
        "overlay": False,
        "txt": "Al acabar: la partida minuto a minuto, dónde mueres y qué acertó o falló el panel.",
    },
    {
        "id": "ajustes",
        "nombre": "Ajustes",
        "vista": "ajustes",
        "overlay": False,
        "txt": "Se pueden cambiar y guardar: en la demo van a una carpeta temporal que se borra al cerrar.",
    },
]


# --- lo común a todas las pestañas --------------------------------------------------------------------------
def comun(e: Mapping[str, Any]) -> Json:
    """Barra lateral (estado, cuenta, consultas a Riot, grabación), aviso de la clave y de la versión nueva."""
    fase = e.get("fase")
    g = e.get("grabacion")
    cuota = e.get("cuota") or {}
    usadas = pct(cuota.get("usadas", 0), cuota.get("tope", 0))
    v = e.get("version") or {}
    clave = e.get("clave") or {"ok": True}
    return {
        "fase": {
            "txt": "Pantalla de carga" if e.get("modo") == "carga" else e.get("fase_txt", ""),
            "tono": "vivo" if fase == "InProgress" else "activo" if fase else "",
        },
        "grabacion": (
            {
                "txt": "Grabación parada" if g.get("parada") else "Grabando" if g.get("carpeta") else "Grabación lista",
                "tono": "parada" if g.get("parada") else "rec" if g.get("carpeta") else "",
                "tip": "El vídeo ha dejado de crecer"
                if g.get("parada")
                else g.get("carpeta") or "Esperando a que arranque el juego",
            }
            if g
            else None
        ),
        "cuenta": e.get("cuenta") or "",
        "cuota": {
            "txt": f"{cuota.get('usadas', 0)}/{cuota.get('tope', 0)}",
            "ancho": usadas / 100,
            "lleno": usadas >= 90,
            "ver": usadas >= 50,
        },
        "clave": None if clave.get("ok") else clave.get("error") or "",
        "clave_pendiente": bool(clave.get("pendiente")),
        "cuentas_mal": cuentas_mal(clave.get("no_existen") or []),
        "ultima_revision": e.get("ultima_revision"),
        "version": v.get("nueva") if v.get("lista") else None,
        "novedades": novedades(e.get("novedades")),
        "demo": e.get("demo"),
    }


def partida(e: Mapping[str, Any]) -> Json:
    """Qué enseña la pestaña Partida con este estado: el panel, la selección de campeón o la espera."""
    p = e.get("panel")
    s = e.get("seleccion")
    if p and (not s or not p.get("terminada")):
        return {"vista": "panel", "datos": panel(e)}
    if s:
        return {"vista": "seleccion", "datos": seleccion(s)}
    return {"vista": "espera", "datos": espera(e)}
