"""Tu clave de la API de Riot y tus cuentas: cuáles son, su PUUID y si la clave vale."""

import logging
import re
import time
from collections.abc import Callable

from . import config
from .cache import Cache
from .riot import ClaveInvalida, Cliente, ErrorRiot
from .tipos import Json, Resultado

logger = logging.getLogger(__name__)

# Con la clave rechazada, cada cuánto se vuelve a probar (Riot tarda un par de minutos en activar una nueva).
REINTENTO_CLAVE_S = 20
# Una clave recién pegada que Riot aún no acepta: durante este rato se dice que hay que esperar, no que está mal.
ESPERA_CLAVE_S = 180
CLAVE_NUEVA = "Clave guardada. Si es nueva, Riot tarda un par de minutos en activarla. Se prueba sola."
CLAVE_SIN_RED = "Clave guardada, pero ahora no hay conexión con Riot. Se prueba sola cuando vuelva."


class Cuentas:
    """Tus cuentas (puuid -> 'Nombre#TAG' en propias) y si la clave vale (error_clave vacío).

    El PUUID depende de la clave de aplicación: si al probar la clave cambia el de tu cuenta principal, la caché ya
    no vale y se vacía. al_recuperar_clave se llama cuando una clave rechazada vuelve a valer.

    Al arrancar valen las que ya se conocen de otras veces (cargar_conocidas, sin red); poner_al_dia prueba la clave y
    resuelve las demás, y lo repite hasta que sale bien.
    """

    def __init__(
        self,
        configuracion: config.Configuracion,
        cache: Cache,
        cliente: Cliente,
        al_recuperar_clave: Callable[[], None] = lambda: None,
    ) -> None:
        self.configuracion = configuracion
        self.cfg = configuracion.valores
        self.cache = cache
        self.cliente = cliente
        self.propias: dict[str, str] = {}  # puuid -> "Nombre#TAG" de las cuentas propias
        self.claves = 0  # sube con cada clave de otra aplicación: los PUUID de antes ya no valen
        self.error_clave = ""
        self.ultima_prueba = 0.0  # última vez que se probó la clave
        self.comprobada = False  # comprobar_clave ha llegado al final: la clave vale y se han buscado todas las cuentas
        self.sin_conexion = False  # la última prueba de la clave no llegó a Riot
        self._guardada = 0.0  # cuándo se pegó la última clave
        self._no_existen: set[str] = set()  # los Riot ID, en minúsculas, que Riot ha dicho que no existen
        self._al_recuperar = al_recuperar_clave

    def cargar_conocidas(self) -> None:
        """Las cuentas de config.json que ya se resolvieron otra vez, de la caché: sin red también se sabe quién eres."""
        for rid in self.cfg["cuentas"]:
            self.apuntar(rid, preguntar=False)

    def estado(self) -> Json:
        """Lo que la interfaz tiene que decir de la clave y de tus cuentas."""
        return {
            "ok": not self.error_clave,
            "error": self.error_clave,
            "pendiente": self.error_clave in (CLAVE_NUEVA, CLAVE_SIN_RED),
            "sin_conexion": self.sin_conexion,
            "no_existen": [rid for rid in self.cfg["cuentas"] if rid.lower() in self._no_existen],
        }

    def completas(self) -> bool:
        """Si se sabe el PUUID de todas tus cuentas. Si no, no se borra nada «de otros»: podría ser tuyo."""
        guardadas = [self.cache.kv_get(f"cuenta:{rid.lower()}") for rid in self.cfg["cuentas"]]
        return bool(guardadas) and all(g and g["puuid"] in self.propias for g in guardadas)

    def quitar_las_demas(self) -> None:
        """Deja de contar como tuyas las cuentas que ya no están en config.json (las has quitado en Ajustes)."""
        rids = {rid.lower() for rid in self.cfg["cuentas"]}
        siguen = {g["puuid"] for g in (self.cache.kv_get(f"cuenta:{rid}") for rid in rids) if g}
        for puuid, visible in list(self.propias.items()):
            if puuid not in siguen and visible.lower() not in rids:
                self.propias.pop(puuid, None)

    def comprobar_clave(self) -> None:
        """Prueba la clave con la cuenta principal. Si el PUUID ha cambiado, la caché ya no vale."""
        self.ultima_prueba = time.time()
        if not self.cfg["cuentas"]:
            # Primera vez: las cuentas salen del cliente al abrirlo. De momento basta con saber que la clave vale.
            self.cliente.comprobar()
            self.comprobada = True
            return
        principal = self.cfg["cuentas"][0]
        nombre, _, tag = principal.partition("#")
        cuenta = self.cliente.cuenta_por_riot_id(nombre, tag)
        guardada = self.cache.kv_get(f"cuenta:{principal.lower()}")
        if not cuenta and not guardada:  # si ya se conocía, es que le has cambiado el nombre: sus datos siguen valiendo
            self._no_existen.add(principal.lower())
        if cuenta:
            if guardada and guardada["puuid"] != cuenta["puuid"]:
                logger.warning("La clave pertenece a otra aplicación: los PUUID han cambiado y se vacía la caché")
                self.cache.vaciar()
                self.propias.clear()
                self.claves += 1
            puuid, visible = self._registrar(principal, cuenta)
            self.propias[puuid] = visible
        for rid in self.cfg["cuentas"][1:]:
            self.apuntar(rid)
        self.quitar_las_demas()  # si se ha quitado alguna en Ajustes mientras se buscaban
        self.comprobada = True

    def poner_al_dia(self, ahora: float) -> bool:
        """Prueba la clave si está rechazada o si aún no se ha podido probar (sin red), cada REINTENTO_CLAVE_S. Devuelve
        si se puede preguntar a Riot; si al probarla falla, lanza."""
        if (self.error_clave or not self.comprobada) and ahora - self.ultima_prueba >= REINTENTO_CLAVE_S:
            try:
                self.comprobar_clave()
            except ClaveInvalida as e:
                self.sin_conexion = False
                if ahora - self._guardada < ESPERA_CLAVE_S:
                    raise ClaveInvalida(CLAVE_NUEVA) from e
                raise
            except ErrorRiot:
                self.sin_conexion = True
                raise
            self.sin_conexion = False
            if self.error_clave:
                self.clave_recuperada()
        return not self.error_clave

    def clave_recuperada(self) -> None:
        self.error_clave = ""
        self._al_recuperar()

    def poner_clave(self, clave: str) -> Resultado:
        clave = clave.strip()
        # Solo letras, números y guiones: con un espacio o un salto de línea dentro (al pegarla mal), la clave no vale y
        # además no se puede poner en la cabecera de las peticiones (salía como un error de conexión).
        if not re.fullmatch(r"RGAPI-[A-Za-z0-9-]+", clave):
            return {"ok": False, "error": "Eso no parece una clave de Riot (empiezan por RGAPI-). Cópiala entera."}
        config.guardar_clave(clave)
        self._guardada = time.time()
        try:
            self.comprobar_clave()
        except ClaveInvalida:
            self.sin_conexion, self.error_clave = False, CLAVE_NUEVA
            return {"ok": True, "pendiente": True}
        except ErrorRiot as e:
            logger.warning("%s", e)
            self.sin_conexion, self.error_clave = True, CLAVE_SIN_RED
            return {"ok": True, "pendiente": True}
        self.sin_conexion = False
        self.clave_recuperada()
        return {"ok": True}

    def _registrar(self, rid: str, cuenta: Json) -> tuple[str, str]:
        visible = f"{cuenta.get('gameName', rid.partition('#')[0])}#{cuenta.get('tagLine', rid.partition('#')[2])}"
        self.cache.kv_set(f"cuenta:{rid.lower()}", {"puuid": cuenta["puuid"], "rid": visible})
        self._no_existen.discard(rid.lower())
        return cuenta["puuid"], visible

    def resolver(self, rid: str, preguntar: bool = True) -> tuple[str, str] | None:
        """Riot ID -> (puuid, 'Nombre#TAG') o None si no existe. Sin preguntar a Riot, solo las que ya se conocen."""
        guardada = self.cache.kv_get(f"cuenta:{rid.lower()}")
        if guardada:
            return guardada["puuid"], guardada["rid"]
        nombre, _, tag = rid.partition("#")
        if not nombre or not tag or not preguntar:
            return None
        cuenta = self.cliente.cuenta_por_riot_id(nombre.strip(), tag.strip())
        if not cuenta:
            self._no_existen.add(rid.lower())
            return None
        return self._registrar(rid, cuenta)

    def apuntar(self, rid: str, recordar: bool = False, preguntar: bool = True) -> str | None:
        """Resuelve una cuenta propia y la apunta como tal; con recordar, también en config.json. Devuelve su PUUID."""
        r = self.resolver(rid, preguntar)
        if not r:
            return None
        self.propias[r[0]] = r[1]
        if recordar and r[1].lower() not in {c.lower() for c in self.cfg["cuentas"]}:
            self.cfg["cuentas"] = [*self.cfg["cuentas"], r[1]]
            self.configuracion.guardar()
        return r[0]
