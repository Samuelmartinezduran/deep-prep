"""La tabla de los dos lados del mapa: guarda el modelo (lados.py), lo pone al día y lo pasa a lo que enseña el panel.

El modelo sale de cientos de miles de partidas y tarda unos segundos en ajustarse, así que se hace con el cliente quieto
y se queda en duelos.db: al arrancar se lee el último. Durante una partida no cambia nunca.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence

from . import analisis as an
from . import lados
from .base_duelos import BaseDuelos
from .tipos import Json

logger = logging.getLogger(__name__)

CLAVE = "modelo_lados"  # en el clave/valor de duelos.db
VERSION = 3  # la del ajuste (lados.ajustar): si el guardado es de otra, se rehace en cuanto se pueda
MINIMO = 2000  # partidas de Master+; con menos no se enseña ninguna cifra
DE_SOBRA = 50_000  # hasta aquí cada partida nueva se nota: se rehace más a menudo
CADA_S, CADA_POCAS_S = 12 * 3600, 3600
ARRIBA_ABAJO = {"top": "arriba", "bot": "abajo"}


class Calculadora:
    def __init__(self, duelos: BaseDuelos, plataforma: Callable[[], str] = lambda: "") -> None:
        """plataforma: dónde juegas ('euw1'). Se consulta en cada tabla: puede cambiar al abrir el cliente."""
        self.duelos = duelos
        self.plataforma = plataforma
        self.hecho = 0.0  # cuándo se ajustó
        self.modelo: lados.Modelo | None = None
        guardado = duelos.kv_get(CLAVE)
        if not guardado:
            return
        try:
            self.modelo = lados.de_json(guardado["modelo"])
            # El de otra versión vale mientras no haya uno nuevo, pero no espera su turno.
            self.hecho = guardado["t"] if guardado.get("version") == VERSION else 0.0
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            logger.warning("El modelo guardado no se entiende, se rehace: %r", e)

    def poner_al_dia(self) -> bool:
        """Rehace el modelo si ya toca. Devuelve si lo ha rehecho.

        Tras semanas sin abrir la app casi todas las partidas han caducado: un modelo que ya daba cifras no se cambia por
        uno que no llega al mínimo."""
        pocas = self.modelo is None or self.modelo.partidas < DE_SOBRA
        if time.time() - self.hecho < (CADA_POCAS_S if pocas else CADA_S):
            return False
        inicio = time.time()
        nuevo = lados.ajustar(self.duelos.rutas())
        self.hecho = inicio
        if self.modelo and nuevo.partidas < MINIMO <= self.modelo.partidas:
            logger.info("Los dos lados del mapa: solo %d partidas, sigue el modelo que había", nuevo.partidas)
            return False
        self.modelo = nuevo
        self.duelos.kv_set(CLAVE, {"t": inicio, "version": VERSION, "modelo": lados.a_json(nuevo)})
        logger.info("Los dos lados del mapa: %d partidas en %.0f s", self.modelo.partidas, time.time() - inicio)
        return True

    def tabla(
        self,
        mios: Sequence[int],
        suyos: Sequence[int],
        nombres: Mapping[int, str],
        inicio: Json | None = None,
        peleas: Json | None = None,
    ) -> Json:
        """Lo que enseña el panel. mios y suyos: los cinco campeones de cada equipo, en el orden de POSICIONES.
        inicio: por dónde suele empezar su jungla (perfil_jungla). peleas: las de tu duelo, antes y después del 6."""
        partidas = self.modelo.partidas if self.modelo else 0
        if not self.modelo or partidas < MINIMO:
            return {"poco": True, "partidas": partidas, "minimo": MINIMO}
        rival = nombres[suyos[lados.JUNGLA]]
        plataforma = self.plataforma().upper()
        habitual = lados.LADO_DE_ZONA[inicio["lado"]] if inicio else "top"
        por_inicio = {
            lado: self.modelo.tabla(mios, suyos, lado, plataforma)
            for lado in (habitual, *(x for x in ARRIBA_ABAJO if x != habitual))
        }
        t = por_inicio[habitual]
        # El choque de junglas (Lado.choque) se calcula, pero no sale: con Master+ no acierta más que una moneda (PLAN-3.0).
        filas = [_fila("linea", "Tu línea, por delante al 10", t.top.linea, t.bot.linea)]
        for lado, si in por_inicio.items():
            if si.top.rival_alli and si.bot.rival_alli:
                fila = _fila(
                    f"inicio_{lado}",
                    f"{rival} ahí al 3:00 si empieza {ARRIBA_ABAJO[lado]}",
                    si.top.rival_alli,
                    si.bot.rival_alli,
                    suyo=True,
                )
                if inicio and lado == habitual:
                    fila["nota"] = f"lo hizo en {inicio['veces']} de {inicio['n']}"
                filas.append(fila)
        return {
            "poco": False,
            "partidas": partidas,
            # Las de tu región. None si no se sabe: un modelo de antes de contarlas, o sin saber dónde juegas.
            "de_tu_region": self.modelo.partidas_de.get(plataforma, 0) if plataforma and self.modelo.partidas_de else None,
            "yo": nombres[mios[lados.JUNGLA]],
            "rival": rival,
            **{lado: _emparejamiento(posiciones, mios, suyos, nombres) for lado, posiciones in lados.LADOS.items()},
            "filas": filas,
            "ritmo": {"que": "Llegas antes a nivel 4", **_celda(t.ritmo)},
            "peleas": {"que": "Ganas las peleas", **peleas} if peleas else None,
        }


def _emparejamiento(posiciones: Sequence[int], mios: Sequence[int], suyos: Sequence[int], nombres: Mapping[int, str]) -> Json:
    return {"mios": [nombres[mios[i]] for i in posiciones], "suyos": [nombres[suyos[i]] for i in posiciones]}


def _fila(id_: str, que: str, top: lados.Dato, bot: lados.Dato, suyo: bool = False) -> Json:
    return {"id": id_, "que": que, "nota": "", "top": _celda(top, suyo), "bot": _celda(bot, suyo)}


def _celda(d: lados.Dato, suyo: bool = False) -> Json:
    """suyo: dónde está el rival no es bueno ni malo, así que va sin color."""
    tono = "suave" if not d.claro else "" if suyo else "bien" if d.pct > 50 else "mal"
    return {"pct": d.pct, "tono": tono}


def sin_colores(t: Json) -> Json:
    """La misma tabla sin verde ni rojo: ya jugando, solo cifras. Las que no dicen nada siguen apagadas."""
    if t["poco"]:
        return t

    def neutra(c: Json) -> Json:
        return dict(c, tono="suave" if c["tono"] == "suave" else "")

    return dict(t, filas=[dict(f, top=neutra(f["top"]), bot=neutra(f["bot"])) for f in t["filas"]], ritmo=neutra(t["ritmo"]))


def campeones(por_pos: Mapping[str, Json]) -> list[int] | None:
    """Los cinco campeones de un equipo en el orden de POSICIONES, o None si falta alguna posición por repartir."""
    if any(pos not in por_pos for pos in an.POSICIONES):
        return None
    return [por_pos[pos]["j"]["campeon"] for pos in an.POSICIONES]
