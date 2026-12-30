"""Cuánto acierta cada fila de la tabla de los dos lados (deepprep/lados.py) con partidas que el modelo no ha visto.

    python herramientas/validar_lados.py            con las partidas de Master+ del recolector (duelos.db)
    python herramientas/validar_lados.py --cache    con las clasificatorias del panel (cache.db)

Parte las partidas en cinco grupos y predice cada uno con los otros cuatro. Una fila entra en la tabla solo si
acierta más que una moneda contando el margen: el choque de junglas se quedó fuera, pero se sigue midiendo por si vuelve.
Solo lee las bases, las de la carpeta de datos (desde el código, la del proyecto; para las de la app instalada,
DEEPPREP_DATOS=%LOCALAPPDATA%\\DeepPrep).

En cache.db no está el segundo en que se sube de nivel, así que se estima con la experiencia de cada minuto.
"""

import argparse
import math
import sqlite3
import sys
import time
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deepprep import config, lados
from deepprep.almacen import desempaquetar
from deepprep.constantes import DURACION_MINIMA_S, FLEXIBLE, SOLO_DUO
from deepprep.rutas import ESCALA, FIN_KILLS, MINUTOS_ORO, MINUTOS_POSICION, NIVELES, PUESTOS
from deepprep.tipos import Json

GRUPOS = 5
EXPERIENCIA = {2: 280, 3: 660, 4: 1140, 5: 1720, 6: 2400}  # la que pide cada nivel


def abrir(nombre: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{(config.DATOS / nombre).as_uri()}?mode=ro", uri=True)


def de_master() -> Iterator[Json]:
    base = abrir("duelos.db")
    if base.execute("SELECT 1 FROM sqlite_master WHERE name = 'rutas'").fetchone():  # no está antes de la 3.0
        for id_, datos in base.execute("SELECT id, datos FROM rutas"):
            yield dict(desempaquetar(datos), plataforma=id_.split("_")[0])


def de_cache() -> Iterator[Json]:
    consulta = "SELECT p.id, p.datos, l.datos FROM lineas l JOIN partidas p ON p.id = l.id WHERE p.cola IN (?,?)"
    for id_, p, l in abrir("cache.db").execute(consulta, (SOLO_DUO, FLEXIBLE)):
        if r := convertir(desempaquetar(p), desempaquetar(l)):
            yield dict(r, plataforma=id_.split("_")[0])


def convertir(p: Json, l: Json) -> Json | None:
    """Lo mismo que rutas.extraer, desde las partidas reducidas que guarda el panel."""
    por_puesto = {(j["equipo"], j["pos"]): j for j in p["jug"]}
    if p["remake"] or p["duracion"] < DURACION_MINIMA_S or any(x not in por_puesto for x in PUESTOS):
        return None
    diez = [por_puesto[x] for x in PUESTOS]
    pids = [j["pid"] for j in diez]
    est = [l["est"].get(str(pid)) or [] for pid in pids]
    if any(len(e) <= max(MINUTOS_ORO) for e in est):
        return None
    puesto = {pid: i for i, pid in enumerate(pids)}
    junglas = (lados.JUNGLA, lados.JUNGLA + lados.N)
    kills = []
    for t, x, y, asesino, victima, asistentes in l["kills"]:
        if t < FIN_KILLS:
            implicados = {puesto[q] for q in (asesino, victima, *asistentes) if q in puesto}
            kills.append([t // 1000, x // ESCALA, y // ESCALA, puesto[victima], sum(1 << i for i in implicados)])
    return {
        "c": [j["campeon"] for j in diez],
        "niveles": [[_segundo(est[i], EXPERIENCIA[n]) for n in NIVELES] for i in junglas],
        "pos": [[[v // ESCALA for v in l["pos"][str(pids[i])][m]] for m in MINUTOS_POSICION] for i in junglas],
        "oro": [[est[i][m][0] - est[i + lados.N][m][0] for m in MINUTOS_ORO] for i in range(lados.N)],
        "kills": kills,
    }


def _segundo(est: list[list[int]], experiencia: int) -> int | None:
    for m in range(1, len(est)):
        antes, ahora = est[m - 1][1], est[m][1]
        if ahora >= experiencia:
            return round(60 * (m - 1 + (experiencia - antes) / (ahora - antes)))
    return None


def comprobar(r: Json, modelo: lados.Modelo) -> Iterator[tuple[str, lados.Dato, bool]]:
    """(fila, lo que dice la tabla para el azul, si pasó) de cada cosa que se puede comprobar en una partida."""
    c, n = r["c"], lados.N
    t = modelo.tabla(c[:n], c[n:])
    for nombre, lado in (("top", t.top), ("bot", t.bot)):
        if oro := sum(r["oro"][i][lados.ORO_10] for i in lados.LADOS[nombre]):
            yield f"Línea de {nombre} por delante al 10", lado.linea, oro > 0
    if segundos := lados.ventaja_de_ritmo(r):
        yield "Llega antes a nivel 4", t.ritmo, segundos > 0
        if lados.sin_pelear(r):
            yield "Nivel 4, sin peleas de junglas antes", t.ritmo, segundos > 0
    if pelea := lados.primer_choque(r):
        yield "Gana el choque de junglas (no sale)", (t.top if pelea[0] == "top" else t.bot).choque, bool(pelea[1])
    for i, posiciones in enumerate(r["pos"]):
        if ruta := lados.inicio_y_cruce(posiciones):
            # La tabla, vista por el equipo contrario al de este jungla.
            suyos, mios = (c[:n], c[n:]) if i == 0 else (c[n:], c[:n])
            alli = modelo.tabla(mios, suyos, ruta[0], r["plataforma"]).top.rival_alli
            if alli:
                yield "Su jungla está arriba al 3:00", alli, ruta[1] == "top"
                yield f"Su jungla está arriba al 3:00, en {r['plataforma']}", alli, ruta[1] == "top"


def informe(titulo: str, casos: list[tuple[lados.Dato, bool]]) -> str:
    """Acierto (a quién da favorito) y lo que la tabla decía que iba a acertar: si se parecen, los % son de fiar."""
    con_favorito = [(dato.pct, paso) for dato, paso in casos if dato.pct != 50]
    if not con_favorito:
        return f"{titulo:<38} sin datos"
    n = len(con_favorito)
    acierto = 100 * sum((pct > 50) == paso for pct, paso in con_favorito) / n
    dicho = sum(max(pct, 100 - pct) for pct, _ in con_favorito) / n
    margen = 98 / math.sqrt(n)
    return f"{titulo:<38} acierta {acierto:5.1f} % ±{margen:.1f}   decía {dicho:5.1f} %   {n:>7} casos"


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--cache", action="store_true", help="las clasificatorias del panel, en vez de las de Master+")
    registros = list(de_cache() if p.parse_args().cache else de_master())
    if len(registros) < GRUPOS * 20:
        sys.exit(f"Solo hay {len(registros)} partidas: no llega para comprobar nada.")
    filas: dict[str, list[tuple[lados.Dato, bool]]] = {}
    inicio = time.perf_counter()
    for grupo in range(GRUPOS):
        modelo = lados.ajustar(r for i, r in enumerate(registros) if i % GRUPOS != grupo)
        for r in registros[grupo::GRUPOS]:
            for nombre, dato, paso in comprobar(r, modelo):
                filas.setdefault(nombre, []).append((dato, paso))
    print(f"{len(registros)} partidas, {time.perf_counter() - inicio:.0f} s\n")
    for nombre, casos in sorted(filas.items()):
        print(informe(nombre, casos))
        print(informe("   si dice que hay diferencia", [x for x in casos if x[0].claro]))


if __name__ == "__main__":
    main()
