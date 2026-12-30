"""Qué lado del mapa conviene, antes de empezar: el cálculo de la tabla de la 3.0 (docs/PLAN-3.0.md).

De los primeros minutos de las partidas de Master+ (rutas.py) sale un Modelo, y del modelo y los diez campeones de una
partida, las cifras de cada lado. Funciones puras: ni red, ni base de datos, ni interfaz.

Cada campeón tiene una fuerza por posición (el oro que saca de más al 10) y un ritmo (los segundos de más o de menos
que tarda en llegar a nivel 4, con sus peleas y todo). Las dos salen de comparar a cada campeón con los rivales que ha
tenido, y se acercan a cero cuando hay pocas partidas: de un campeón que casi no se ha visto se dice «sin diferencia
clara», no un disparate.

Las cifras hablan de la línea, de la pelea y de quién llega antes. Nunca de ganar la partida: se comprobó y no se ve.
herramientas/validar_lados.py mide cuánto acierta cada una con partidas que el modelo no ha visto.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import NamedTuple

from . import analisis as an
from .rutas import ESCALA, MINUTOS_ORO, MINUTOS_POSICION, NIVELES
from .tipos import Json

N = len(an.POSICIONES)
JUNGLA = an.POSICIONES.index("JUNGLE")
JUNGLAS = 1 << JUNGLA | 1 << (JUNGLA + N)
# Por lado del mapa, las posiciones de su línea lateral.
LADOS = {"top": (an.POSICIONES.index("TOP"),), "bot": (an.POSICIONES.index("BOTTOM"), an.POSICIONES.index("UTILITY"))}
LADO_DE_ZONA = {"sup": "top", "inf": "bot"}

ORO_10 = MINUTOS_ORO.index(10)
NIVEL_4 = NIVELES.index(4)
MINUTO_CRUCE = 3  # con la primera vuelta acabándose, el jungla está en el lado contrario al que empezó
LIMPIA_HASTA = 210  # una kill de un jungla antes de este segundo: a nivel 4 no se llega solo limpiando
CHOQUE = (150, 420)  # segundos entre los que se busca la primera pelea con los dos junglas
ENCOGER = 30  # como si cada campeón llevara además 30 partidas en las que no destaca
ENCOGER_REGION = 300  # lo mismo para el 3:00 de cada región: como si llevara 300 veces más con la media de todas
VUELTAS = 25
CLARO = 5  # puntos por encima o por debajo del 50 % para decir que hay diferencia...
MIN_CLARO = 30  # ...y partidas del campeón menos visto: con menos, la cifra sale de los demás


class Dato(NamedTuple):
    """pct: la probabilidad a tu favor. partidas: las del campeón menos visto de los que cuentan."""

    pct: int
    partidas: int

    @property
    def claro(self) -> bool:
        return self.partidas >= MIN_CLARO and abs(self.pct - 50) >= CLARO


class Lado(NamedTuple):
    linea: Dato  # tu línea va por delante en oro al 10
    choque: Dato  # si os peleáis ahí con los dos junglas, mata primero tu equipo. No se enseña: no acierta (PLAN-3.0)
    rival_alli: Dato | None  # su jungla está en ese lado al 3:00. None si no se sabe por dónde empieza


class Tabla(NamedTuple):
    ritmo: Dato  # tu campeón llega a nivel 4 antes que el suyo. Es la misma en los dos lados
    top: Lado
    bot: Lado


class _Pares:
    """Diferencias entre campeones, sumadas por pareja: con cientos de miles de partidas no cabe guardarlas sueltas."""

    def __init__(self) -> None:
        self.suma: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0, 0.0])

    def anotar(self, a: int, b: int, dif: float) -> None:
        if a == b:
            return  # el mismo campeón en los dos lados no dice nada de él
        par = self.suma[(a, b) if a < b else (b, a)]
        par[0] += 1
        par[1] += dif if a < b else -dif

    def fuerzas(self) -> tuple[dict[int, float], dict[int, int]]:
        """({campeón: fuerza}, {campeón: partidas}). Cada fuerza es la media de sus diferencias corregida por la de sus
        rivales, así que se repasan todas VUELTAS veces, hasta que dejan de moverse."""
        rivales: dict[int, list[tuple[int, float, float]]] = defaultdict(list)
        for (a, b), (n, dif) in self.suma.items():
            rivales[a].append((b, n, dif))
            rivales[b].append((a, n, -dif))
        veces = {c: int(sum(n for _, n, _ in filas)) for c, filas in rivales.items()}
        f = dict.fromkeys(rivales, 0.0)
        for _ in range(VUELTAS):
            for c, filas in rivales.items():
                f[c] = sum(dif + n * f[b] for b, n, dif in filas) / (veces[c] + ENCOGER)
        return f, veces


class _Dispersion:
    """Cuánto varía una diferencia de una partida a otra: convierte la que se espera en una probabilidad.

    Sale de la media de los valores absolutos, no de los cuadrados: unas pocas partidas disparatadas la inflarían y
    todas las cifras se quedarían cortas."""

    def __init__(self) -> None:
        self.n = 0
        self.absolutos = 0.0

    def anotar(self, dif: float) -> None:
        self.n += 1
        self.absolutos += abs(dif)

    def valor(self) -> float:
        return self.absolutos / self.n * math.sqrt(math.pi / 2) if self.absolutos else 1.0


class _DispersionDeRitmo:
    """La del ritmo sale de la mediana de los valores absolutos: quien muere pronto llega un minuto tarde a nivel 4, y son
    tantas partidas que también inflarían la media. Son segundos enteros: basta con contar cuántas veces sale cada uno."""

    def __init__(self) -> None:
        self.veces: Counter[int] = Counter()

    def anotar(self, dif: int) -> None:
        self.veces[abs(dif)] += 1

    def valor(self) -> float:
        faltan = self.veces.total() / 2
        for segundos in sorted(self.veces):
            faltan -= self.veces[segundos]
            if faltan <= 0:
                return max(segundos, 1) / 0.6745  # en una normal, la mediana queda a 0,6745 desviaciones típicas
        return 1.0


@dataclass
class Modelo:
    oro: list[dict[int, float]]  # por posición, la fuerza de cada campeón
    ritmo: dict[int, float]  # segundos que le saca al campeón medio (más es más rápido)
    partidas_oro: list[dict[int, int]]
    partidas_ritmo: dict[int, int]
    dispersion: dict[str, float]  # de cada línea lateral ('top', 'bot') y del 'ritmo'
    pendiente: float  # del oro que se espera a ganar el choque
    cruce: dict[str, tuple[int, int]]  # por lado en que empieza: (veces en el contrario al 3:00, partidas)
    partidas: int
    # Lo mismo que cruce, por plataforma ('EUW1', 'KR'...), y las partidas de cada una. Un modelo de antes no los tiene.
    cruce_de: dict[str, dict[str, tuple[int, int]]] = field(default_factory=dict)
    partidas_de: dict[str, int] = field(default_factory=dict)

    def tabla(self, mios: Sequence[int], suyos: Sequence[int], inicio_rival: str | None = None, plataforma: str = "") -> Tabla:
        """Las cifras de una partida. mios y suyos: los cinco campeones de cada equipo, en el orden de POSICIONES.
        inicio_rival: el lado ('top' o 'bot') por el que suele empezar su jungla. plataforma: dónde se juega ('EUW1');
        solo cambia dónde está al 3:00 (sin ella, la media de todas)."""
        yo, el = mios[JUNGLA], suyos[JUNGLA]
        ventaja = self.ritmo.get(yo, 0.0) - self.ritmo.get(el, 0.0)
        ritmo = _dato(_normal(ventaja / self.dispersion["ritmo"]), (self.partidas_ritmo.get(c, 0) for c in (yo, el)))
        top, bot = (self._lado(lado, mios, suyos, inicio_rival, plataforma) for lado in LADOS)
        return Tabla(ritmo, top, bot)

    def _lado(self, lado: str, mios: Sequence[int], suyos: Sequence[int], inicio_rival: str | None, plataforma: str) -> Lado:
        linea = LADOS[lado]
        pelea = (*linea, JUNGLA)
        return Lado(
            _dato(_normal(self._oro(linea, mios, suyos) / self.dispersion[lado]), self._vistos(linea, mios, suyos)),
            _dato(_logistica(self.pendiente * self._oro(pelea, mios, suyos)), self._vistos(pelea, mios, suyos)),
            self._rival_alli(lado, inicio_rival, plataforma),
        )

    def _oro(self, posiciones: Iterable[int], mios: Sequence[int], suyos: Sequence[int]) -> float:
        return _oro_esperado(self.oro, posiciones, mios, suyos)

    def _vistos(self, posiciones: Iterable[int], mios: Sequence[int], suyos: Sequence[int]) -> list[int]:
        return [self.partidas_oro[i].get(equipo[i], 0) for i in posiciones for equipo in (mios, suyos)]

    def _rival_alli(self, lado: str, inicio: str | None, plataforma: str) -> Dato | None:
        cruza, n = self.cruce.get(inicio or "", (0, 0))
        if not n:
            return None
        # La costumbre de la región, tirando a la de todas mientras tenga pocas partidas.
        suyas, de_ella = self.cruce_de.get(plataforma, {}).get(inicio or "", (0, 0))
        p = (suyas + ENCOGER_REGION * cruza / n) / (de_ella + ENCOGER_REGION)
        return Dato(round(100 * (p if inicio != lado else 1 - p)), n)


def ajustar(registros: Iterable[Json]) -> Modelo:
    """El modelo que sale de los registros de rutas.extraer, con su plataforma si se sabe (BaseDuelos.rutas). Los lee una
    vez y de uno en uno: pueden ser un generador."""
    # En dos mitades: la pendiente del choque se ajusta en cada una con las fuerzas de la otra. Con las suyas saldría
    # demasiado alta, porque la pelea ya cuenta en el oro de esa misma partida.
    mitades = [[_Pares() for _ in range(N)] for _ in range(2)]
    ritmo = _Pares()
    dispersion = {lado: _Dispersion() for lado in LADOS}
    dispersion_ritmo = _DispersionDeRitmo()
    choques: list[list[tuple[str, list[int], int]]] = [[], []]
    cruce = {lado: [0, 0] for lado in LADOS}
    cruce_de: dict[str, dict[str, list[int]]] = defaultdict(lambda: {lado: [0, 0] for lado in LADOS})
    partidas_de: Counter[str] = Counter()
    total = 0
    for total, r in enumerate(registros, 1):
        mitad = total % 2
        plataforma = r.get("plataforma", "")
        partidas_de[plataforma] += 1
        campeones, oro = r["c"], [linea[ORO_10] for linea in r["oro"]]
        for i, dif in enumerate(oro):
            mitades[mitad][i].anotar(campeones[i], campeones[i + N], dif)
        for lado, posiciones in LADOS.items():
            dispersion[lado].anotar(sum(oro[i] for i in posiciones))
        if (segundos := ventaja_de_ritmo(r)) is not None:
            ritmo.anotar(campeones[JUNGLA], campeones[JUNGLA + N], segundos)
            dispersion_ritmo.anotar(segundos)
        if pelea := primer_choque(r):
            choques[mitad].append((pelea[0], campeones, pelea[1]))
        for posiciones_jungla in r["pos"]:
            if ruta := inicio_y_cruce(posiciones_jungla):
                for cuenta in (cruce, cruce_de[plataforma]):
                    cuenta[ruta[0]][0] += ruta[0] != ruta[1]
                    cuenta[ruta[0]][1] += 1
    puntos: list[tuple[float, int]] = []
    for mitad in (0, 1):
        fuerzas = [p.fuerzas()[0] for p in mitades[1 - mitad]]
        for lado, c, gana_azul in choques[mitad]:
            puntos.append((_oro_esperado(fuerzas, (*LADOS[lado], JUNGLA), c[:N], c[N:]), gana_azul))
    de_oro = [_juntar(mitades[0][i], mitades[1][i]).fuerzas() for i in range(N)]
    de_ritmo = ritmo.fuerzas()
    return Modelo(
        oro=[f for f, _ in de_oro],
        ritmo=de_ritmo[0],
        partidas_oro=[n for _, n in de_oro],
        partidas_ritmo=de_ritmo[1],
        dispersion={**{lado: d.valor() for lado, d in dispersion.items()}, "ritmo": dispersion_ritmo.valor()},
        pendiente=_pendiente(puntos),
        cruce=_parejas(cruce),
        partidas=total,
        cruce_de={plataforma: _parejas(suyo) for plataforma, suyo in cruce_de.items()},
        partidas_de=dict(partidas_de),
    )


def a_json(modelo: Modelo) -> Json:
    """Para guardarlo. En JSON las claves son texto: los campeones vuelven a ser números en de_json."""
    return asdict(modelo)


def de_json(j: Json) -> Modelo:
    def por_campeon(d: Json) -> Json:
        return {int(c): v for c, v in d.items()}  # type: ignore[misc]

    return Modelo(
        **dict(
            j,
            oro=[por_campeon(d) for d in j["oro"]],
            partidas_oro=[por_campeon(d) for d in j["partidas_oro"]],
            ritmo=por_campeon(j["ritmo"]),
            partidas_ritmo=por_campeon(j["partidas_ritmo"]),
            cruce=_parejas(j["cruce"]),
            cruce_de={plataforma: _parejas(suyo) for plataforma, suyo in j.get("cruce_de", {}).items()},
        )
    )


# --- lo que pasó en una partida ------------------------------------------------------------
def ventaja_de_ritmo(r: Json) -> int | None:
    """Los segundos que el jungla azul llega antes a nivel 4 (negativo si llega después). None si alguno no llega.

    Cuentan también las partidas con una pelea temprana: la tabla dice quién llega antes, no quién llegaría sin pelear."""
    azul, rojo = (niveles[NIVEL_4] for niveles in r["niveles"])
    return None if azul is None or rojo is None else rojo - azul


def sin_pelear(r: Json) -> bool:
    """Si ningún jungla estuvo en una kill antes de LIMPIA_HASTA: su nivel 4 mide solo lo rápido que limpia."""
    return not any(k[0] < LIMPIA_HASTA and k[4] & JUNGLAS for k in r["kills"])


def primer_choque(r: Json) -> tuple[str, int] | None:
    """(lado, 1 si mata el azul) de la primera kill con los dos junglas implicados. None si no la hay o no es en una
    línea lateral."""
    for segundo, x, y, victima, implicados in r["kills"]:
        if CHOQUE[0] <= segundo <= CHOQUE[1] and implicados & JUNGLAS == JUNGLAS:
            donde = an.linea_de_kill(x * ESCALA, y * ESCALA)
            return (donde, int(victima >= N)) if donde in LADOS else None
    return None


def inicio_y_cruce(posiciones: Sequence[Sequence[int]]) -> tuple[str, str] | None:
    """(lado por el que empieza un jungla, lado en el que está al 3:00), o None si no se sabe alguno."""
    for minuto in (1, 2):
        tipo, lado, _ = _zona(posiciones, minuto)
        if tipo == "jungla":
            break
    else:
        return None
    tipo, despues, _ = _zona(posiciones, MINUTO_CRUCE)
    return None if tipo == "base" else (LADO_DE_ZONA[lado], LADO_DE_ZONA[despues])


def _zona(posiciones: Sequence[Sequence[int]], minuto: int) -> tuple[str, str, int]:
    x, y = posiciones[MINUTOS_POSICION.index(minuto)]
    return an.zona(x * ESCALA, y * ESCALA)


# --- cuentas -------------------------------------------------------------------------------
def _parejas(cruce: Mapping[str, Sequence[int]]) -> dict[str, tuple[int, int]]:
    return {lado: (veces, n) for lado, (veces, n) in cruce.items()}


def _juntar(a: _Pares, b: _Pares) -> _Pares:
    junto = _Pares()
    for pares in (a, b):
        for clave, (n, dif) in pares.suma.items():
            junto.suma[clave][0] += n
            junto.suma[clave][1] += dif
    return junto


def _oro_esperado(
    fuerzas: Sequence[Mapping[int, float]], posiciones: Iterable[int], mios: Sequence[int], suyos: Sequence[int]
) -> float:
    return sum(fuerzas[i].get(mios[i], 0.0) - fuerzas[i].get(suyos[i], 0.0) for i in posiciones)


def _pendiente(puntos: Sequence[tuple[float, int]]) -> float:
    """La de una logística sin término fijo (con las mismas fuerzas, 50 %), por Newton. Nunca negativa: sin datos que
    digan lo contrario, el choque queda en el 50 %."""
    escala = math.sqrt(sum(x * x for x, _ in puntos) / len(puntos)) if puntos else 0.0
    if not escala:
        return 0.0
    b = 0.0
    for _ in range(20):
        pendiente, curva = -b, 1.0  # el 1 frena el ajuste cuando hay pocos choques
        for x, gana in puntos:
            z = x / escala
            p = _logistica(b * z)
            pendiente += (gana - p) * z
            curva += p * (1 - p) * z * z
        b += pendiente / curva
    return max(b, 0.0) / escala


def _logistica(x: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _normal(x: float) -> float:
    return (1 + math.erf(x / math.sqrt(2))) / 2


def _dato(p: float, partidas: Iterable[int]) -> Dato:
    return Dato(round(100 * p), min(partidas))
