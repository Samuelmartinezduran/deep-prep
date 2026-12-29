"""La pestaña Campeones: tu pool y cada duelo de cada campeón, sin esperar a la selección.

Contar los duelos de un campeón es leer cientos de miles de partidas de Master+ (hasta 15 s con el disco frío), así que se
hace con el cliente quieto, de campeón en campeón, y se queda en duelos.db. La pestaña solo lee lo ya contado.
"""

import logging
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any

from . import analisis as an
from .base_duelos import BaseDuelos
from .ddragon import Datos
from .duelos import MIN_GRUPO
from .partidas import Partidas
from .tipos import Json, Partida, Registro

logger = logging.getLogger(__name__)

CADA_S = 24 * 3600  # los porcentajes de miles de partidas casi no se mueven de un día a otro
SEGURO = 3.0  # errores típicos para decir que un duelo se gana o se pierde: hay unos cien, y a dos ya saldrían varios falsos
PRUDENCIA = 100  # partidas al 50 % que se suman al ordenar: 6 de 8 no va por delante de 550 de 1.000


def _clave(a: int, pos: str) -> str:
    return f"rivales:{a}:{pos}"


def contar(registros: Iterable[Registro]) -> list[int]:
    """[partidas, ganadas, suma del oro sobre el rival al 10, partidas con ese dato]."""
    n = v = oro = con_oro = 0
    for r in registros:
        n += 1
        v += r["g"]
        al10 = r["dif"].get("10")
        if al10:
            oro += al10[0]
            con_oro += 1
    return [n, v, oro, con_oro]


def claro(n: int, v: int) -> int:
    """1 si se gana más de la mitad con seguridad, -1 si menos y 0 si no se puede decir."""
    if n < MIN_GRUPO:
        return 0
    desvio = (v - n / 2) / (n**0.5 / 2)
    return 1 if desvio >= SEGURO else -1 if desvio <= -SEGURO else 0


def tuyos(
    partidas: Iterable[Partida], mias: Collection[str]
) -> tuple[dict[tuple[int, str], list[Any]], dict[str, dict[int, int]]]:
    """De tus partidas: {(campeón, posición): [n, v, {rival: [n, v]}]} y {posición: {rival: veces que te ha tocado}}."""
    con: dict[tuple[int, str], list[Any]] = {}
    tocan: dict[str, dict[int, int]] = {}
    for m in an.validas(partidas):
        yo = next((j for j in m["jug"] if j["puuid"] in mias), None)
        if not yo or not yo["pos"]:
            continue
        c = con.setdefault((yo["campeon"], yo["pos"]), [0, 0, {}])
        c[0] += 1
        c[1] += yo["gana"]
        rival = next((j["campeon"] for j in m["jug"] if j["pos"] == yo["pos"] and j["equipo"] != yo["equipo"]), None)
        if rival is not None:
            contra = c[2].setdefault(rival, [0, 0])
            contra[0] += 1
            contra[1] += yo["gana"]
            veces = tocan.setdefault(yo["pos"], {})
            veces[rival] = veces.get(rival, 0) + 1
    return con, tocan


def filas(contados: Mapping[int, list[int]], contra: Mapping[int, list[int]], tocan: Mapping[int, int]) -> list[Json]:
    """Un rival por fila, de los que más te tocan a los que menos. Sin partidas de sobra ni tuyas, el rival no sale."""
    lista: list[Json] = []
    for b in {*contados, *contra}:
        n, v, oro, con_oro = contados.get(b) or [0, 0, 0, 0]
        yo_n, yo_v = contra.get(b) or [0, 0]
        if n < MIN_GRUPO and not yo_n:
            continue
        hay = n >= MIN_GRUPO
        lista.append(
            {
                "campeon": b,
                "n": n,
                "v": v,
                "wr": round(100 * v / n) if hay else None,
                "claro": claro(n, v),
                "orden": (v + PRUDENCIA / 2) / (n + PRUDENCIA) if hay else None,
                "oro10": round(oro / con_oro) if hay and con_oro >= MIN_GRUPO else None,
                "yo_n": yo_n,
                "yo_v": yo_v,
                "tocan": tocan.get(b, 0),
            }
        )
    lista.sort(key=lambda f: (-f["tocan"], -f["n"], f["campeon"]))
    return lista


class Campeones:
    def __init__(self, duelos: BaseDuelos, datos: Datos, cuentas: Mapping[str, str], partidas: Partidas) -> None:
        self.duelos = duelos
        self.datos = datos
        self.cuentas = cuentas
        self.partidas = partidas

    def poner_al_dia(self, ocupada: Callable[[], bool] = lambda: False) -> bool:
        """Cuenta los duelos del campeón de tu pool que más tiempo lleve sin contarse, si ya toca. Devuelve si lo ha hecho.
        ocupada(): se deja a medias si empieza una partida (se vuelve a empezar luego)."""
        pendientes = [((self.duelos.kv_get(_clave(a, pos)) or {}).get("t", 0.0), a, pos) for a, pos in self.partidas.pool()]
        if not pendientes:
            return False
        hecho, a, pos = min(pendientes, key=lambda x: x[0])
        inicio = time.time()
        if inicio - hecho < CADA_S:
            return False
        rivales: dict[str, list[int]] = {}
        mias = set(self.cuentas)
        # De rival en rival, soltando la base entre uno y otro: el recolector y el panel también la usan.
        for b in self.duelos.rivales(a, pos):
            if ocupada():
                return False
            rivales[str(b)] = contar(self.duelos.duelo(a, pos, b, excluir=mias))
        self.duelos.kv_set(_clave(a, pos), {"t": inicio, "rivales": rivales})
        logger.info("Duelos de %s de %s contados en %.0f s", self.datos.nombre(a), an.NOMBRE_POS.get(pos), time.time() - inicio)
        return True

    def lista(self) -> Json:
        """Tu pool, de más a menos jugado, con lo que llevas esta temporada."""
        con, _ = tuyos(self.partidas.todas_mis_partidas(), set(self.cuentas))
        return {
            "pool": [
                {"campeon": a, "pos": pos, "n": n, "v": v, **self._nombre(a)}
                for a, pos in self.partidas.pool()
                for n, v in [con.get((a, pos), [0, 0])[:2]]
            ]
        }

    def ficha(self, a: int, pos: str) -> Json:
        """Todos los rivales de ese campeón en esa posición. contado: False mientras no se hayan leído sus duelos."""
        con, tocan = tuyos(self.partidas.todas_mis_partidas(), set(self.cuentas))
        guardado = self.duelos.kv_get(_clave(a, pos))
        contados = {int(b): x for b, x in (guardado or {}).get("rivales", {}).items()}
        n, v, contra = con.get((a, pos)) or [0, 0, {}]
        rivales = filas(contados, contra, tocan.get(pos, {}))
        for f in rivales:
            f.update(self._nombre(f["campeon"]))
        return {
            "campeon": a,
            "pos": pos,
            **self._nombre(a),
            "n": n,
            "v": v,
            "contado": bool(guardado),
            "master_n": sum(x[0] for x in contados.values()),
            "master_v": sum(x[1] for x in contados.values()),
            "rivales": rivales,
        }

    def _nombre(self, c: int) -> Json:
        return {"nombre": self.datos.nombre(c), "icono": self.datos.icono(c)}
