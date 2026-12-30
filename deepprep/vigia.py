"""Vigila el cliente del LoL y decide qué partida enseña el panel: una sesión por partida."""

import logging
import threading
import time
from collections.abc import Callable

from .config import Configuracion
from .constantes import MODOS, MODOS_GRIETA, modo_activo, modo_de
from .cuentas import Cuentas
from .grabacion import Grabador
from .lcu import Cliente as ClienteLoL
from .riot import REGION_DE, ClaveInvalida, Cliente, ErrorRiot
from .seleccion import Seleccion
from .sesion import Sesion
from .tipos import Json, Resultado

logger = logging.getLogger(__name__)

FASES = {
    "None": "Cliente abierto",
    "Lobby": "En sala",
    "Matchmaking": "En cola",
    "ReadyCheck": "Partida encontrada",
    "ChampSelect": "Selección de campeón",
    "GameStart": "Empezando partida",
    "InProgress": "En partida",
    "Reconnect": "Reconectando",
    "WaitingForStats": "Fin de partida",
    "PreEndOfGame": "Fin de partida",
    "EndOfGame": "Fin de partida",
}
EN_JUEGO = ("GameStart", "InProgress", "Reconnect")
# Fases con una cola elegida: la sala, la cola, la selección y la partida (luego, el fin de partida ya no cuenta).
CON_COLA = ("Lobby", "Matchmaking", "ReadyCheck", "ChampSelect", *EN_JUEGO)
# Fases en las que la partida está al caer: el historial propio deja de descargarse.
PARTIDA_CERCA = ("Matchmaking", "ReadyCheck", "ChampSelect", "GameStart")
# Cada cuánto se pregunta a Riot por tu partida en vivo: sin cliente a la vista, ya en partida y, con ella abierta, por si
# es otra (el PC ha estado suspendido, por ejemplo, y no se vio acabar la anterior).
SONDEO_SIN_CLIENTE_S = 45
SONDEO_EN_PARTIDA_S = 5
SONDEO_CONFIRMAR_S = 60
# Una partida que solo se sabe por Riot se da por acabada si en todo este rato no la ha vuelto a confirmar (sin red o con
# la clave caducada no se sabría nunca). Más largo que casi cualquier partida: antes de eso, lo prudente es que siga.
SIN_CONFIRMAR_S = 90 * 60
# Una cuenta del cliente que Riot no conoce no se vuelve a preguntar hasta pasado este rato.
SIN_CUENTA_S = 300
# Lecturas seguidas sin respuesta del cliente para darlo por cerrado: una suelta falla porque tarda o se está reiniciando.
FALLOS_CERRADO = 3
# En la pantalla de carga la API del juego ya contesta, con el reloj parado. La partida ha empezado cuando el reloj
# se mueve (CAMBIO_S desde la primera lectura, hacia delante o hacia atrás si se pone a cero) o si ya va por
# EMPEZADA_S (la app se abre a media partida). Cuanto menos cambio haga falta, antes se quita la vista de carga.
RELOJ_CAMBIO_S = 0.2
RELOJ_EMPEZADA_S = 3.0
# Ya jugando, el reloj solo sirve para el del panel, que avanza solo: basta con ponerlo en hora de vez en cuando (por si
# hay una pausa). Cada lectura es una conexión cifrada nueva, y es el propio juego quien tiene que atenderla.
RELOJ_JUGANDO_S = 10.0
# Cuánto de la ventana de 2 minutos de cuota pueden gastar las tareas de fondo según cómo esté el cliente.
FONDO_SIN_CLIENTE, FONDO_PARTIDA_CERCA, FONDO_NORMAL = 40, 0, 85


class Sesiones:
    """La sesión que enseña el panel (actual): la de alguien buscado a mano o, si no, la de tu partida.

    Una búsqueda a mano queda fijada: no se pisa con la tuya hasta que empiece tu siguiente partida. La tuya sigue ahí
    detrás: se carga, se vuelve a ella y al acabar se revisa igual.
    crear(juego, yo, origen) hace la sesión; al_terminar(sesion) se llama cuando tu partida acaba.
    """

    def __init__(
        self, crear: Callable[[Json, str, str], Sesion], cliente: Cliente, cuentas: Cuentas, al_terminar: Callable[[Sesion], None]
    ) -> None:
        self._crear = crear
        self.cliente = cliente
        self.cuentas = cuentas
        self._al_terminar = al_terminar
        self.propia: Sesion | None = None
        self.manual: Sesion | None = None
        self.fijada = False  # el usuario ha buscado otra partida a mano y no hay que pisársela
        self._juegos: dict[str, tuple[Json, str]] = {}  # origen -> (juego, yo) de la última que se abrió
        self._claves: dict[str, int] = {}  # origen -> cuentas.claves al abrirla: con otras, sus PUUID ya no valen
        self.confirmada = 0.0  # última vez que Riot dio tu partida por viva
        self._lock = threading.RLock()

    @property
    def actual(self) -> Sesion | None:
        return self.manual or self.propia

    def abrir(self, juego: Json, yo: str, origen: str, forzar: bool = False) -> bool:
        """Abre la sesión de esa partida (si ya está abierta, se queda como está). Devuelve si es otra partida."""
        propia = origen == "propia"
        with self._lock:
            s = self.propia if propia else self.manual
            misma = bool(s and s.id == juego.get("gameId"))
            if propia:
                self.confirmada = time.time()
            if s and misma and s.yo == yo and not forzar:
                s.terminada = False
            else:
                if s and propia and not misma:
                    self.terminar()  # no se la vio acabar, pero su revisión no se pierde
                if s:
                    s.cancelar()
                self._juegos[origen], self._claves[origen] = (juego, yo), self.cuentas.claves
                # Se lanza antes de publicarla: así nadie pide su panel mientras se tiene este cerrojo.
                nueva = self._crear(juego, yo, origen)
                nueva.lanzar()
                if propia:
                    self.propia = nueva
                else:
                    self.manual = nueva
            if propia and not self.fijada:
                self._soltar_manual()
            return not misma

    def reabrir(self) -> None:
        """La clave vuelve a valer: las partidas que se estaban viendo se piden otra vez enteras.

        Si es de otra aplicación, Riot rechaza los PUUID de antes: la buscada a mano se deja, y la tuya no pide nada más
        pero sigue en vivo hasta que Riot la dé con los nuevos (abrir la cambia sin darla por acabada)."""
        with self._lock:
            for s in (self.manual, self.propia):
                if not s or s.terminada:
                    continue
                if self._claves[s.origen] == self.cuentas.claves:
                    self.abrir(*self._juegos[s.origen], s.origen, forzar=True)
                elif s is self.manual:
                    self.volver()
                else:
                    s.cancelar()

    def terminar(self) -> None:
        """La partida propia ha acabado: el panel se queda a la vista y se prepara la revisión."""
        with self._lock:
            s = self.propia
            if not s or s.terminada:
                return
            s.terminada = True
        self._al_terminar(s)

    def empezar(self) -> None:
        """Empieza una partida tuya: manda sobre la búsqueda a mano, y el panel de la anterior deja de estar a la vista."""
        with self._lock:
            self.fijada = False
            if self.propia and self.propia.terminada:
                self.soltar_propia()

    def soltar_propia(self) -> None:
        with self._lock:
            if self.propia:
                self.propia.cancelar()
                self.propia = None

    def _soltar_manual(self) -> None:
        if self.manual:
            self.manual.cancelar()
            self.manual = None

    def cargando(self) -> bool:
        return any(s and not s.terminada and s.hechas < s.total for s in (self.manual, self.propia))

    def buscar(self, rid: str) -> Resultado:
        """Abre a mano la partida en vivo de cualquier jugador."""
        try:
            r = self.cuentas.resolver(rid.strip())
            if not r:
                return {"ok": False, "error": "No encuentro esa cuenta. Formato: Nombre#TAG"}
            juego = self.cliente.partida_activa(r[0])
        except ClaveInvalida as e:
            self.cuentas.error_clave = str(e)
            return {"ok": False, "error": str(e)}
        except ErrorRiot as e:
            return {"ok": False, "error": str(e)}
        if not juego:
            return {"ok": False, "error": f"{r[1]} no está en partida ahora mismo."}
        with self._lock:
            # Si eres tú, no hay nada que fijar: es tu partida.
            self.fijada = r[0] not in self.cuentas.propias
            self.abrir(juego, r[0], "manual" if self.fijada else "propia")
        return {"ok": True}

    def volver(self) -> Resultado:
        """Deja de mostrar la partida buscada a mano; si estás en la tuya, vuelve a ella."""
        with self._lock:
            self.fijada = False
            self._soltar_manual()
        return {"ok": True}


class Vigia:
    """Mira el cliente del LoL (cada 2,5 s): fase, cuenta abierta, región y si empieza o acaba tu partida.

    Va en dos mitades, cada una en su hilo: mirar_cliente solo lee lo del PC y preguntar_a_riot, lo de Riot. Sin red o con
    la clave rechazada (una petición puede tardar más de un minuto), la fase se sigue leyendo.

    grabador() da el grabador de ahora (None sin grabación). al_ver_cliente() se llama la primera vez que se ve el
    cliente abierto (ya se sabe su región). ventana_juego(): si la ventana del juego está abierta.
    """

    def __init__(
        self,
        lcu: ClienteLoL,
        cliente: Cliente,
        configuracion: Configuracion,
        cuentas: Cuentas,
        sesiones: Sesiones,
        seleccion: Seleccion,
        grabador: Callable[[], Grabador | None],
        al_ver_cliente: Callable[[], None],
        ventana_juego: Callable[[], bool] = lambda: False,
    ) -> None:
        self.lcu = lcu
        self.cliente = cliente
        self.configuracion = configuracion
        self.cfg = configuracion.valores
        self.cuentas = cuentas
        self.sesiones = sesiones
        self.seleccion = seleccion
        self._grabador = grabador
        self._al_ver_cliente = al_ver_cliente
        self._ventana_juego = ventana_juego
        self.fase: str | None = None  # None = cliente cerrado
        # Lo que dicen el cliente y el reloj del juego (ver modo).
        self._modo = "previa"
        self.reloj: float | None = None  # segundos de partida según el propio juego (None hasta que empieza)
        self.reloj_leido = 0.0  # cuándo se leyó (time.time())
        self._reloj_en_carga: float | None = None  # la primera lectura del reloj en la pantalla de carga
        # actualizar_modo lo llaman el vigía y el overlay, cada uno desde su hilo: uno solo a la vez.
        self._cerrojo_modo = threading.Lock()
        self.cuenta_activa: str | None = None  # puuid de la cuenta abierta en el cliente
        self.modo_partida: str | None = None  # el modo de la cola en la que estás (constantes.MODOS), si se sabe
        self.ultimo_sondeo = 0.0  # última vez que se preguntó a Riot por la partida en vivo
        self._plataforma_vista = False  # región del cliente ya mirada en esta sesión del cliente
        self._fallos = 0  # lecturas seguidas del cliente sin respuesta
        self._por_resolver = ""  # la cuenta abierta en el cliente, si aún no se sabe su PUUID
        self._no_existe = ("", 0.0)  # la última que Riot no conocía, y cuándo lo dijo

    def paso(self) -> None:
        """Las dos mitades seguidas, para las pruebas (la app lanza cada una en su hilo)."""
        self.mirar_cliente()
        self.preguntar_a_riot()

    # --- lo del PC --------------------------------------------------------------------------------------
    def mirar_cliente(self) -> None:
        est = self.lcu.estado()
        anterior = self.fase
        if est:
            self._fallos = 0
            self._mirar_region()
            # Un cliente recién reabierto a media partida dice «None» hasta que se entera de que la hay.
            reabierto = est["fase"] == "None" and anterior in EN_JUEGO and self._juego_vivo()
            fase = anterior if reabierto else est["fase"]
        else:
            self._fallos += 1
            fase = self._fase_sin_respuesta()
            if fase is None:
                self._sin_cliente()
                return
            if fase not in EN_JUEGO:  # un fallo suelto: todo se queda como estaba
                return
        self.fase = fase
        if est and fase != anterior:
            self.modo_partida = self._modo_de_la_cola()
        self.cliente.limitador.tope_fondo = FONDO_PARTIDA_CERCA if fase in PARTIDA_CERCA else FONDO_NORMAL
        if self.fase == "ChampSelect" and not self.apagada:
            self.seleccion.leer()
        else:
            self.seleccion.cerrar()
        self.actualizar_modo()
        if fase in EN_JUEGO:
            if anterior not in EN_JUEGO:
                self._empieza_partida()
        else:
            self.sesiones.terminar()
        if est and est["nombre"] and est["tag"]:
            rid = f"{est['nombre']}#{est['tag']}"
            conocida = self.cuentas.apuntar(rid, recordar=True, preguntar=False)
            self.cuenta_activa = conocida or self.cuenta_activa
            self._por_resolver = "" if conocida else rid

    def _juego_vivo(self) -> bool:
        """Si el juego sigue abierto, se vea o no el cliente: su ventana o, si no, su API local."""
        return self._ventana_juego() or (self.fase in EN_JUEGO and self.lcu.reloj() is not None)

    def _fase_sin_respuesta(self) -> str | None:
        """La fase cuando el cliente no contesta: que esté cerrado (se puede cerrar a media partida) o tarde no quiere
        decir que no se esté jugando, y en partida el panel no puede enseñar conclusiones (normas de Riot)."""
        if self.fase and self.fase not in EN_JUEGO and self._fallos < FALLOS_CERRADO:
            return self.fase
        if self._juego_vivo():
            return self.fase if self.fase in EN_JUEGO else "InProgress"
        return self.fase if self._fallos < FALLOS_CERRADO else None

    def _mirar_region(self) -> None:
        """La región del cliente, hasta que la diga: recién abierto aún no contesta a eso."""
        if self._plataforma_vista:
            return
        plataforma = self.lcu.plataforma()
        if not plataforma:
            return
        self._plataforma_vista = True
        self.ajustar_plataforma(plataforma)
        self._al_ver_cliente()

    @property
    def modo(self) -> str:
        """'previa' (fuera de partida o en selección), 'carga' (pantalla de carga) o 'juego' (ya se juega).

        En 'juego' el panel solo enseña datos: Riot no permite sacar conclusiones durante la partida. Con una partida tuya
        en vivo nunca es 'previa': si no se ve el cliente (se juega en otro PC, por ejemplo) y Riot dice que estás en
        partida, no se sabe si ya ha empezado, y vale lo más prudente. Y quien se reconecta ya estaba jugando."""
        if self.fase == "Reconnect":
            return "juego"
        s = self.sesiones.propia
        return "juego" if self._modo == "previa" and s and not s.terminada else self._modo

    @property
    def apagada(self) -> str | None:
        """El nombre del modo de la partida de ahora si está apagado en Ajustes (sin panel, overlay ni grabación)."""
        modo = self.modo_partida
        return MODOS[modo] if modo and not modo_activo(self.cfg.get("modos"), modo) else None

    def _modo_de_la_cola(self) -> str | None:
        if self.fase not in CON_COLA:
            return None
        cola, mapa = self.lcu.cola_y_mapa()
        return modo_de(cola, mapa) if cola or mapa else None

    def _activa(self, juego: Json) -> bool:
        """Si el panel sale en el modo de esta partida en vivo (de Riot: vale también si el cliente no lo dijo)."""
        modo = modo_de(juego.get("gameQueueConfigId", 0), juego.get("mapId", 0))
        if self.fase in EN_JUEGO and self.modo_partida is None:
            self.modo_partida = modo
        return modo_activo(self.cfg.get("modos"), modo)

    def _sin_cliente(self) -> None:
        """Cliente cerrado y sin partida: todo a cero."""
        jugaba = self.fase in EN_JUEGO
        self._plataforma_vista = False
        self.fase = self.modo_partida = None
        self._por_resolver = ""
        self.seleccion.cerrar()
        self.actualizar_modo()
        self.cliente.limitador.tope_fondo = FONDO_SIN_CLIENTE
        if jugaba:
            self.ultimo_sondeo = time.time()  # Riot aún puede darla por viva un momento
            self.sesiones.terminar()

    def _empieza_partida(self) -> None:
        self.sesiones.empezar()
        if self.apagada:
            self.sesiones.soltar_propia()
        self._armar_grabador()

    def _armar_grabador(self) -> None:
        # Solo en la Grieta (es lo que se revisa). Si no se sabe el modo se graba igual: mejor una grabación de más
        # que una de menos.
        grabador = self._grabador()
        if grabador and not self.apagada and self.modo_partida in (None, *MODOS_GRIETA):
            grabador.armar()

    # --- lo de Riot -------------------------------------------------------------------------------------
    def preguntar_a_riot(self) -> None:
        """La clave y tus cuentas, si hay algo que comprobar, y tu partida en vivo."""
        ahora = time.time()
        try:
            if not self.cuentas.poner_al_dia(ahora):
                return
            self._resolver_la_del_cliente(ahora)
            if self.fase is None:
                self._sondear_sin_cliente(ahora)
            elif self.fase in EN_JUEGO and not self.apagada:
                self._buscar_mi_partida(ahora)
        finally:  # también si Riot no contesta o rechaza la clave
            if self.fase is None and time.time() - self.sesiones.confirmada >= SIN_CONFIRMAR_S:
                self.sesiones.terminar()

    def _resolver_la_del_cliente(self, ahora: float) -> None:
        rid = self._por_resolver
        if not rid or (rid == self._no_existe[0] and ahora - self._no_existe[1] < SIN_CUENTA_S):
            return
        puuid = self.cuentas.apuntar(rid, recordar=True)
        if puuid:
            self.cuenta_activa = puuid
        else:
            self._no_existe = (rid, ahora)

    def _sondear_sin_cliente(self, ahora: float) -> None:
        """De vez en cuando se pregunta a Riot si alguna cuenta tuya está en partida (p. ej. con el LoL instalado en otra
        ruta)."""
        if ahora - self.ultimo_sondeo < SONDEO_SIN_CLIENTE_S:
            return
        self.ultimo_sondeo = ahora
        for puuid in list(self.cuentas.propias):
            juego = self.cliente.partida_activa(puuid)
            if self.fase is not None:  # se ha abierto mientras tanto: manda lo que diga el cliente
                return
            if juego and self._activa(juego):
                self.sesiones.abrir(juego, puuid, "propia")
                return
        self.sesiones.terminar()

    def _buscar_mi_partida(self, ahora: float) -> None:
        """Ya en partida: tu sesión se abre en cuanto Riot da la partida en vivo."""
        s = self.sesiones.propia
        viva = bool(s and not s.terminada)
        if ahora - self.ultimo_sondeo < (SONDEO_CONFIRMAR_S if viva else SONDEO_EN_PARTIDA_S):
            return
        self.ultimo_sondeo = ahora
        # Sin el cliente no se sabe con qué cuenta juegas: se miran todas. Y con una clave de otra aplicación, el PUUID de la
        # abierta ya no vale hasta que se vuelve a leer.
        sabida = self.cuenta_activa in self.cuentas.propias and not self._fallos
        cuentas = [self.cuenta_activa] if self.cuenta_activa and sabida else list(self.cuentas.propias)
        for puuid in cuentas:
            juego = self.cliente.partida_activa(puuid)
            if self.fase not in EN_JUEGO:  # ha acabado mientras se preguntaba
                return
            if juego and self._activa(juego):
                if self.sesiones.abrir(juego, puuid, "propia") and viva:
                    self._armar_grabador()  # otra partida, sin haber visto acabar la anterior
                return

    def ajustar_plataforma(self, plataforma: str | None) -> None:
        """La región de la API sale del cliente del LoL (para quien no juega en EUW)."""
        if not plataforma or plataforma == self.cfg.get("plataforma"):
            return
        region = REGION_DE.get(plataforma)
        if not region:
            return
        logger.info("El cliente es de %s: uso esa región", plataforma)
        self.cfg.update(plataforma=plataforma, region=region)
        self.configuracion.guardar()
        self.cliente.poner_plataforma(plataforma, region)

    def actualizar_modo(self) -> None:
        """Pantalla de carga o juego empezado, según el reloj del propio juego (el overlay lo llama más a menudo).

        Que el reloj conteste no basta: en la pantalla de carga ya contesta, parado (RELOJ_CAMBIO_S). Una vez
        empezada, la partida no vuelve a 'carga' aunque el reloj falle un momento o se pare en una pausa: la vista
        de carga lleva conclusiones (plan, duelo) que Riot no deja enseñar durante la partida. Reconectarse es volver a una
        partida empezada: «juego» aunque el reloj aún no conteste.

        Lo llaman el vigía y el overlay, cada uno en su hilo. Sin cerrojo, uno podía decidir 'carga' con lo que había
        antes y escribirlo justo después de que el otro pusiera 'juego'. Si el otro ya está leyendo el reloj (hasta 1 s
        si el juego no contesta), este no espera: ya lo pone al día el otro.
        """
        if self.fase not in EN_JUEGO:
            with self._cerrojo_modo:
                self._modo, self.reloj, self._reloj_en_carga = "previa", None, None
            return
        if self._modo == "juego" and self.reloj is not None and 0 <= time.time() - self.reloj_leido < RELOJ_JUGANDO_S:
            return
        if not self._cerrojo_modo.acquire(blocking=False):
            return
        try:
            if self.fase in EN_JUEGO:  # puede haber acabado mientras se esperaba el cerrojo
                self._modo_con_el_reloj(self.lcu.reloj())
        finally:
            self._cerrojo_modo.release()

    def _modo_con_el_reloj(self, lectura: float | None) -> None:
        if self.fase == "Reconnect":
            self._modo = "juego"
        if self._modo != "juego" and lectura is not None:
            if self._reloj_en_carga is None:
                self._reloj_en_carga = lectura
            if lectura >= RELOJ_EMPEZADA_S or abs(lectura - self._reloj_en_carga) >= RELOJ_CAMBIO_S:
                logger.info("Empieza la partida: reloj en %.2f s (en la carga, %.2f s)", lectura, self._reloj_en_carga)
                self._modo = "juego"
        if self._modo != "juego":
            self._modo, self.reloj = "carga", None
        elif lectura is not None:
            self.reloj_leido = time.time()
            self.reloj = lectura
