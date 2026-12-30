# Arquitectura de Deep Prep

Documento técnico de la versión 2.3.0, con el repaso de diciembre de 2026 (lo que cambió, en [REPASO-2026-12.md](REPASO-2026-12.md)). Explica cómo está hecha la app y por qué. Las cifras de la sección 5 están medidas el 5 de diciembre de 2026.

Deep Prep es una app de escritorio para Windows que acompaña al jugador de League of Legends antes, durante y después de cada partida. Es un paquete de Python 3.14 (`deepprep`, 41 módulos, unas 11 800 líneas) con la interfaz en Qt Quick (`deepprep/nativa`, 59 archivos de QML con unas 8 000 líneas). La interfaz es su única dependencia de ejecución: PySide6 6.12, los módulos esenciales y, de los complementos, solo Qt Multimedia. Lo demás es biblioteca estándar (`urllib`, `sqlite3`, `http.server`, `ctypes`) y un `ffmpeg` que va dentro del paquete para grabar. El panel web de la 2.0 (HTML, CSS y 19 módulos de JavaScript en WebView2, con `pywebview`) se quitó en la 2.1. El código y los textos están en español.

## 1. Qué hace

- Lee la API local del cliente del LoL para saber qué cuenta está abierta y en qué fase está (cola, selección, partida).
- En la pantalla de carga monta un panel de los diez jugadores: rango, maestría, forma reciente, grupos premade, perfil del jungla rival, perfil de tu rival de línea si no juegas jungla y tu duelo medido en partidas de Master o más.
- Tu posición es la que elijas a mano para esa partida, la que te toque en la selección o tu rol principal. Fuera de la Grieta (ARAM, Arena...) el panel enseña lo básico: rango y maestría con el campeón. En los modos apagados en Ajustes no sale nada.
- Ya jugando, enseña ese panel en una ventana encima del juego, recortado a lo que permiten las normas de Riot.
- Graba la pantalla de cada partida en la Grieta del Invocador.
- Al acabar, revisa tu partida: muertes y lo que costó cada una, objetivos, comparación con tu rival y con una referencia, LP ganados o perdidos y un clip de cada muerte.

| Momento | Fuente de datos | Qué se enseña |
|---|---|---|
| Selección de campeón | API local del cliente (LCU) y bases locales | Tu duelo contra el rival probable, tu pool contra su campeón, tu historial y tus notas |
| Pantalla de carga y partida | API de Riot: spectator-v5, league-v4, champion-mastery-v4, match-v5 (fuera de la Grieta, solo las dos del medio) | En la carga, el panel completo; ya jugando, solo datos y solo mientras se mantiene el atajo |
| Después de la partida | match-v5, cuando Riot publica la partida, y la grabación | La revisión, con conclusiones, LP y clips |

## 2. Componentes

```mermaid
flowchart LR
  subgraph PC["PC del jugador"]
    subgraph PRINCIPAL["Proceso principal: py -m deepprep"]
      VIG["Vigía<br/>vigia.py, cada 2,5 s"]
      SES["Sesión de partida y cola de 6 hilos<br/>sesion.py, trabajo.py"]
      RIOTC["Clientes de Riot con limitador<br/>riot.py"]
      REC["Recolector de Master+<br/>recolector.py, un hilo por región"]
      REV["Revisor y clips<br/>revisiones.py, revision.py, clips.py"]
      PUE["Puente con la interfaz<br/>nativa/puente.py, cada 1 s"]
      SRV["Canal de control en 127.0.0.1:5151<br/>servidor.py"]
      ACT["Actualizador<br/>actualizador.py"]
      subgraph VENTANAS["Ventanas de Qt Quick, en el mismo proceso"]
        PRI["Ventana principal"]
        OVL["Overlay encima del juego"]
      end
    end
    GRAB["Proceso de grabación<br/>deepprep --grabar y ffmpeg"]
    CACHE[("cache.db")]
    DUELOS[("duelos.db")]
    VIDEOS[("Vídeos/LoL-coach<br/>trozos MKV y clips")]
    LCU["Cliente del LoL: LCU<br/>lockfile y HTTPS local"]
    JUEGO["Juego: Live Client Data<br/>puerto 2999"]
  end
  subgraph INTERNET["Internet"]
    RIOT["API de Riot"]
    DDR["Data Dragon y Meraki"]
    GH["GitHub Releases"]
  end
  VIG -->|"fase, cuenta y selección"| LCU
  VIG -->|"reloj de la partida"| JUEGO
  VIG -->|"abre"| SES
  VIG -->|"lanza al empezar"| GRAB
  SES --> RIOTC
  REC --> RIOTC
  REV --> RIOTC
  RIOTC --> RIOT
  SES --> CACHE
  REV --> CACHE
  REC --> DUELOS
  REV --> DUELOS
  GRAB --> VIDEOS
  REV -->|"recorta"| VIDEOS
  PUE -->|"vistas, si el estado cambia"| PRI
  PUE --> OVL
  PUE -->|"imágenes, una vez"| DDR
  ACT -->|"cada 6 h"| GH
```

Lo que corre en cada momento:

| Proceso o hilo | Qué hace | Módulo |
|---|---|---|
| Hilo principal | Bucle de Qt y las dos ventanas de QML (tienen que ir en el hilo principal) | `nativa/ventanas.py` |
| `puente` (1 s) | Lee el estado de la app y, si ha cambiado, prepara las vistas | `nativa/puente.py`, `nativa/vistas.py` |
| `servidor` | Canal de control: otra copia, el instalador y el estado para diagnosticar | `servidor.py` |
| `vigia` (2,5 s) | Fase del cliente, cuenta, región, inicio y fin de partida: solo lee lo del PC, y no espera a Riot | `vigia.py` |
| `riot` (2,5 s) | Lo que hay que preguntar a Riot: prueba la clave, resuelve tus cuentas y busca tu partida | `vigia.py`, `cuentas.py` |
| `fondo` (20 s) | Baja tus clasificatorias de la temporada; cada hora mira si hay datos nuevos de Data Dragon y una vez al día poda `cache.db` | `partidas.py`, `ddragon.py`, `cache.py` |
| `trabajo-0` a `trabajo-5` | Peticiones de la partida en vivo, por prioridad | `trabajo.py`, `sesion.py` |
| `recolector-<región>` | Duelos de Master+ | `recolector.py` |
| `recolector-limpieza` (6 h) | Quita de `duelos.db` los duelos de hace más de 45 días | `recolector.py`, `base_duelos.py` |
| `overlay` (30 ms; 250 ms sin partida) | Enseña o esconde la ventana encima del juego | `overlay.py` |
| `revision`, `clips` | Revisión al acabar y recortes de las muertes | `revisiones.py` |
| `actualizador` (6 h) | Busca, baja e instala versiones nuevas | `actualizador.py` |
| Proceso `--grabar` | Espera la ventana del juego, graba con ffmpeg y para al acabar | `grabacion.py` |

El código va por capas, de más estable a más pegado a Windows:

- **Composición.** `app.py`: `App` recibe sus piezas ya hechas (configuración, caché, datos de campeones, cliente de Riot, cliente del LoL, base de duelos, grabador) y las conecta. `crear_app()` crea las de verdad y las pruebas pasan falsos. Hasta el commit `ed193af` `App` tenía unas 1 000 líneas; ahora delega en `Cuentas`, `Partidas`, `Comparador`, `Ajustes`, `Revisor`, `Sesiones`, `Vigia` y `Seleccion`.
- **Lógica pura**, sin red ni disco: `analisis.py`, `duelos.py`, `revision.py`, `lados.py`, `progreso.py`. Es donde está el valor del producto y donde más se prueba.
- **Datos:** `riot.py`, `lcu.py`, `ddragon.py`, `almacen.py`, `cache.py`, `base_duelos.py`, `config.py`.
- **Windows:** `overlay.py`, `grabacion.py`, `grabaciones.py`, `clips.py`, `sistema.py`, `inicio_windows.py`, `actualizador.py`.
- **Interfaz:** `deepprep/nativa/`: `vistas.py` (lo que se escribe en pantalla, Python puro), `oro.py` (el gráfico de oro), `puente.py`, `ventanas.py`, `marco.py` (la barra de la ventana) y `qml/`; sus imágenes, en `deepprep/recursos/`. Y `servidor.py`, el canal de control.

## 3. Una partida de principio a fin

```mermaid
sequenceDiagram
  autonumber
  participant LOL as Cliente del LoL
  participant VIG as Vigía
  participant SES as Sesión y cola
  participant API as API de Riot
  participant DB as cache.db
  participant UI as Panel y overlay
  participant GRB as Proceso de grabación
  participant REV as Revisor

  loop cada 2,5 s
    VIG->>LOL: GET /lol-gameflow/v1/gameflow-phase
  end
  Note over LOL,VIG: Fase ChampSelect
  VIG->>LOL: GET /lol-champ-select/v1/session
  VIG->>VIG: duelo, pool e historial con las bases locales, sin pedir nada a Riot
  Note over VIG: tope de fondo a 0, la cuota queda para la partida
  Note over LOL,VIG: Fase GameStart
  VIG->>GRB: lanza deepprep --grabar
  GRB->>GRB: espera la ventana del juego y graba en trozos de 5 min
  loop cada 5 s, hasta que Riot da la partida
    VIG->>API: spectator-v5, partida en vivo
  end
  VIG->>SES: abre la sesión con los diez jugadores
  loop cada tarea, por prioridad
    SES->>DB: ¿está guardado y sin caducar?
    SES->>API: si no, lo pide tras Limitador.adquirir
    API-->>SES: JSON y X-App-Rate-Limit-Count
  end
  loop cada 1 s
    UI->>SES: el puente lee el estado; el panel pasa por _para_el_modo
  end
  Note over UI: en la carga se ve solo y ya jugando solo con el atajo pulsado
  Note over LOL,VIG: Fase EndOfGame
  VIG->>REV: partida terminada, con el panel y la carpeta de la grabación
  GRB->>GRB: se cierra la ventana del juego, cierra ffmpeg y borra lo más viejo
  loop hasta 20 intentos, uno por minuto
    REV->>API: match-v5, partida y línea de tiempo
  end
  REV->>API: league-v4, tu liga después de la partida
  REV->>DB: guarda la revisión
  REV->>REV: un clip por muerte con ffmpeg, a prioridad mínima
  REV-->>UI: revisión lista
```

Detalles que no caben en el diagrama:

- **Modo.** Al cambiar de fase, el vigía lee la cola y el mapa de la sala (`lcu.cola_y_mapa`) y los traduce a un modo (`constantes.modo_de`). Si está apagado en Ajustes no se lee la selección, no se abre sesión, el overlay no sale (`Controlador.puede`) y no se graba; si el cliente no lo dice, lo dice la partida en vivo de Riot.
- **Selección.** No se pide nada a Riot. `lcu.seleccion()` solo lee ids de campeón, la cola y la posición que te ha tocado; el duelo y tu pool salen de `duelos.db` y de tus partidas guardadas. Tu posición la decide `analisis.rol_de_hoy`: la que elijas a mano, si no la que te ha tocado y, si la cola no la da, tu rol principal. Los hechizos aún pueden cambiar, así que en la selección no cuentan.
- **Carga.** Con la caché vacía, una partida cuesta unas 270 peticiones (por jugador: lista de partidas, liga, maestría y 20 partidas; además, hasta 4 líneas de tiempo por jugador, 8 del jungla rival y 6 de tu rival de línea, solo de esas posiciones). La clave personal da 100 cada 2 minutos, así que `Sesion` pone prioridades: lista, liga y maestría (10 a 12), las 5 primeras partidas del jungla rival y de tu rival de línea (14 en adelante) antes que las del resto (20 en adelante), sus líneas de tiempo (30 y 32 en adelante) y las dos primeras de cada jugador (35 en adelante). Lo más útil llega en la primera ventana de cuota. Las posiciones se reparten con tu posición fija (`asignar_roles` con `fijos`); ya en partida, Aplastar corrige la tuya. Fuera de la Grieta no se pide el historial de nadie: liga y maestría, unas 20 peticiones. El panel se vuelve a montar como mucho una vez por segundo, y al instante si cambias tu posición.
- **Carga o juego.** El vigía y el overlay preguntan al juego (`/liveclientdata/gamestats`, puerto 2999) solo por `gameTime`. En la pantalla de carga esa API ya contesta, con el reloj parado, así que no basta con que conteste: la partida empieza en cuanto el reloj se mueve 0,2 s, o si al mirar ya pasa de 3 s (la app se abre o se reconecta a media partida). Durante la carga el overlay mira el reloj cinco veces por segundo, para que la vista de carga se quite en cuanto se puede jugar. Una vez empezada no se vuelve a la carga aunque el reloj falle un momento o se pare en una pausa, porque la vista de carga lleva el plan y el duelo. El vigía y el overlay lo ponen al día cada uno desde su hilo, con un cerrojo (`Vigia._cerrojo_modo`): si uno ya está leyendo el reloj, el otro no espera ni lo vuelve a leer. Aparte del reloj de la partida, de esa API no se enseña nada.
- **Después.** Riot tarda unos minutos en publicar la partida; el revisor la pide con `fondo=True` y, mientras espera, el actualizador no instala. Los clips esperan si empieza otra partida.

## 4. Decisiones de diseño

### 4.1 Las normas de Riot son una restricción dura

La app no toca el proceso del juego: no lee su memoria, no inyecta nada, no instala ganchos de teclado y no automatiza el cliente (`lcu.py` solo hace GET). Vanguard, el antitrampas de Riot, funciona en modo núcleo, y cualquiera de esas técnicas pone en riesgo la cuenta. El atajo del overlay se consulta con `GetAsyncKeyState` cada 30 ms y la grabación captura la pantalla con `ddagrab` (DXGI Desktop Duplication), como un programa de streaming.

Lo que se enseña durante la partida se recorta en un solo sitio, `App._para_el_modo` (`app.py`), antes de serializar el estado: en modo `juego` se quitan el plan, los veredictos de línea, el duelo y el mapa de dónde suele estar el jungla rival en sus primeros minutos, y todos los colores de alerta pasan a neutro: los de las tarjetas de tus rivales y las etiquetas de los diez ahí mismo, y los de las victorias y las rachas en `vistas.py` (`neutro`). Ni la ventana principal ni el overlay reciben esos datos. La tabla de top o bot (`calculadora.py`) sí se queda, porque son cifras de antes de la partida y da siempre los dos lados: `Sesion._lados` guarda la última de la carga y no la vuelve a calcular jugando, y `calculadora.sin_colores` le quita el verde y el rojo. Antes de empezar se enseña todo; después, la revisión sí saca conclusiones. Los avisos son hechos con números, nunca órdenes; `test_ningun_texto_da_ordenes` comprueba que no vuelvan a `sesion.py` frases como «evita».

**Alternativa:** que cada vista del panel escondiera lo suyo. Se descartó porque es fácil olvidar una y el dato llegaría igual a la ventana. Un solo filtro en el backend se audita y se prueba mejor (`tests/datos/esperado/para_el_modo.json`). Esta es la lectura del autor de las normas para apps de terceros; Riot no ha certificado la app, y por eso el LEEME dice «diseñada para cumplir» y no promete que no haya sanciones.

### 4.2 Una ventana aparte encima del juego, no un overlay dentro del juego

El overlay es una ventana de Qt sin marco con `Tool`, `WindowStaysOnTopHint`, `WindowDoesNotAcceptFocus` y `WindowTransparentForInput` (`Overlay.qml`): siempre encima, sin coger el foco y dejando pasar los clics; la transparencia la pone Qt (`QWindow.setOpacity`). En la 2.0, con pywebview, esos estilos los añadía desde fuera una clase `VentanaWin32` de `overlay.py` (`WS_EX_LAYERED`, `WS_EX_TRANSPARENT`...); a una ventana de Qt eso la deja invisible, así que ahora se piden a Qt y esa clase ya no está. Sale sola en la pantalla de carga y, ya jugando, solo mientras se mantiene el atajo (`overlay.debe_verse`). En los dos casos, solo con el juego delante (`GetForegroundWindow`): con Alt+Tab a otra ventana se esconde, y Ctrl+Tab en el navegador con el juego detrás no lo saca.

**Alternativa:** dibujar dentro del juego enganchándose a DirectX, como hacen algunas plataformas de overlays. Exige inyectarse en el proceso, que es justo lo que no se puede hacer. **Coste:** solo funciona con el juego en ventana sin bordes (`WindowMode=2` en `game.cfg`); en pantalla completa exclusiva el juego se minimizaría. La app lee `game.cfg` y avisa en el panel.

### 4.3 De una página web en WebView2 a Qt Quick

Hasta la 2.0 la interfaz era una página que servía `servidor.py` y que se veía en dos ventanas de pywebview con el WebView2 de Windows. Era rápida de hacer y de diseñar (HTML y CSS, capturas con Chrome sin ventana), pero tenía tres costes: un navegador entero para un panel (unos 283 MB de memoria entre Python y seis procesos de Edge), una barra de ventana que no era la de la app y una interfaz que se notaba que era una web. En la 2.1 pasó a Qt Quick.

- **Las vistas, en Python.** `nativa/vistas.py` convierte el estado de la app en lo que sale en pantalla: textos, cifras con su tono, filas y tarjetas, con el texto con formato (RichText) ya escapado con `html.escape`. Es Python puro, se prueba sin Qt y es la traducción de lo que hacía `web/js`. Los 61 archivos de QML solo colocan; ninguno calcula nada.
- **Un puente en vez de HTTP.** `nativa/puente.py` lee `app.estado()` cada segundo en un hilo, compara el JSON con el anterior y manda a la interfaz, por una señal, solo las vistas que han cambiado. Lo que la interfaz pide (`puente.llamar`) pasa por una lista cerrada de acciones y se hace en otros 4 hilos; la respuesta vuelve al hilo de la interfaz. Las imágenes de Data Dragon se cargan de 6 en 6 (`QQuickAsyncImageProvider`), porque Qt, por defecto, las pide de una en una; las miniaturas de los clips, de 2 en 2, porque cada una lanza ffmpeg. Lo que contesta otro hilo llega al QML por una señal: llamar a la función de JavaScript desde Python retiene el GIL mientras el hilo de las imágenes lo espera, y la interfaz se colgaba.
- **La barra de la ventana.** La ventana no tiene marco de Qt, pero `nativa/marco.py` le devuelve a Windows sus estilos y contesta a `WM_NCCALCSIZE` (toda la ventana es área de cliente) y `WM_NCHITTEST` (qué es barra, qué es borde y qué es el botón de maximizar). Así Windows sigue encajando la ventana al arrastrarla a un borde, con Win+flechas, con sombra, esquinas redondeadas y el menú de distribuciones de Windows 11 sobre maximizar.
- **Lo que costó.** La descarga crece de 54 a 72 MB, después de quitar al empaquetar lo que la interfaz no usa de Qt (`publicar.recortar_qt`, 79 MB menos). Qt no lee WOFF2, así que las fuentes van en TTF (solo el alfabeto latino), un archivo por peso: con una variable, Windows registra la familia con el nombre de su peso por defecto («Space Grotesk Light») y Qt no la encuentra. Y cada vista se ha reescrito: `tests/test_nativa.py` tiene las mismas comprobaciones que tenían las pruebas del panel web y carga toda la interfaz sin pantalla, fallando si Qt da un solo aviso.

- **Las cachés de Qt.** El QML compilado (`QML_DISK_CACHE_PATH`) y lo que prepara para la gráfica (`setPipelineCacheSaveFile` en cada ventana) van en la carpeta de datos, en `qt\`. Si no, Qt los guardaría en `%LOCALAPPDATA%\Deep Prep`, una carpeta aparte, y la demo escribiría fuera de la suya.
- **Al cerrar, en orden** (`VentanasQt.desmontar`): primero se espera a las imágenes que se están bajando, luego se quitan las ventanas y el motor de QML, y al final se para el puente. Al revés, el QML que aún vive avisa de que no encuentra el puente, y una imagen podría guardarse después de borrar la carpeta de la demo.

El servidor local se queda como canal de control: el puerto ocupado detecta otra copia en marcha (se le pide que enseñe su ventana, `/api/mostrar`), el instalador pide con `/api/salir` que se cierre la copia instalada antes de copiar encima, y `/api/estado` deja leer el estado. El panel web, `pywebview` y sus 95 pruebas de JavaScript se quitaron en cuanto la interfaz de Qt funcionó en una partida real. Si Qt no arranca, la app ya no abre el panel en el navegador: lo apunta en el registro y sigue sin ventanas, grabando y recogiendo duelos.

**Alternativas:** rehacer la app en Rust. Con Tauri la interfaz seguiría siendo WebView2, que era lo que se quería quitar; con una biblioteca nativa de Rust (egui, Slint) habría que reescribir también el motor, que es la parte probada. Seguir con la web y solo cambiar la barra no quitaba el navegador. **Coste:** 18 MB más de descarga y una tecnología más que mantener (QML).

### 4.4 Módulos ES sin paso de compilación (hasta la 2.0)

El panel web se quitó en la 2.1 (4.3); esto queda como historia. El panel eran 960 líneas en un `app.js`; desde `d6f6d67` fueron módulos en `deepprep/web/js/` (19 con el de la barra del modo demo). `index.html` carga `/js/main.js` con `type="module"` y los archivos se sirven tal cual. `estado.js` es el único estado mutable compartido. No hay dependencias de npm: `node --test` importa los mismos módulos que usa el navegador, porque ninguno toca la página al cargarse salvo `main.js`.

**Alternativa:** un bundler con un framework. Para unas 1 300 líneas añadiría `node_modules`, una cadena de compilación y un paso más al empaquetar. **Coste:** sin tipos en JavaScript y con plantillas de texto, el escapado es manual (`esc()` en `util.js`). Hubo un fallo así: el tooltip volvía a meter como HTML un texto ya escapado, y un nombre con `<img onerror=...>` se ejecutaba. `13ff2e0` lo arregló pasando el contenido como JSON y pintándolo con `textContent`, con pruebas que lo cubren.

### 4.5 SQLite y JSON comprimido

Hay dos bases: `cache.db` (partidas, líneas de tiempo y un clave/valor con caducidad) y `duelos.db` (registros de duelos). Van separadas porque el recolector suelto escribe en `duelos.db` desde otro proceso; por eso esa base espera hasta 30 s si está bloqueada. Las dos usan WAL y la clase común `almacen.BaseSQLite`: una conexión compartida por los hilos con un cerrojo.

Una partida terminada no cambia nunca, así que se guarda reducida a lo que se usa (`analisis.reducir_partida`; de la línea de tiempo, de unos 850 KB, quedan posiciones y oro por minuto hasta el 15, kills hasta el 20 y objetivos) y como JSON comprimido con zlib en un BLOB. Solo van en columnas, con sus índices, los campos por los que se busca: id, jugador, fecha y cola en la caché; campeón, posición y rival (`a`, `pos`, `b`) en los duelos. Lo que caduca va al clave/valor con su vida: lista de partidas 5 min, ligas 30 min, maestrías 6 h, Data Dragon 12 h, ligas de élite 24 h, roles por campeón 7 días. En memoria se quedan las últimas 2 000 partidas y 300 líneas (LRU, unos 55 MB como mucho).

Tus partidas se guardan para siempre: son tu temporada y tus revisiones. Las de los demás (las de los historiales de los diez de cada partida, unas 200 con unas 50 líneas de tiempo) y lo que caduca en horas del clave/valor se quitan una vez al día, con el cliente quieto (`Cache.podar`, desde `App._fondo`): las partidas de otros de hace más de 90 días y lo caducado de hace más de 2. Hasta diciembre de 2026 no se quitaba nada y `cache.db` crecía unos 50 MB al mes. Se borra en tandas de 500 partidas soltando la base entre una y otra (con 150 MB, la primera poda tarda unos 6 s, pero el panel no espera más de 0,3 s), y si queda más de una cuarta parte libre un VACUUM lo devuelve a Windows (`BaseSQLite.compactar_si_sobra`, la misma de `duelos.db`). Las dos bases dejan el `-wal` en 32 MB como mucho tras cada checkpoint (`PRAGMA journal_size_limit`). **Coste:** si una partida quitada vuelve a hacer falta (entre las 20 últimas de alguien con poca actividad), se pide otra vez a Riot.

**Alternativa:** un esquema normalizado (participantes, eventos...). El análisis lee partidas enteras, el formato de Riot cambia con los parches y una app de escritorio no necesita consultas ad hoc. **Coste:** no se puede preguntar a SQL por lo que hay dentro del JSON; todo se agrega en Python, y cuando cambia el formato reducido hay que rellenar lo viejo (`Revisor.rellenar`). Un detalle: el PUUID depende de la clave de la API, así que si cambia el de tu cuenta principal la caché se vacía (`Cuentas.comprobar_clave`).

### 4.6 Un limitador que se sincroniza con Riot

La clave personal permite 20 peticiones por segundo y 100 cada 2 minutos por host (`euw1` y `europe` cuentan aparte). `riot.Limitador` lleva una ventana deslizante por host con margen (18 y 96) y espera antes de pasarse, en vez de dejar que Riot devuelva 429. Con cada respuesta se ajusta a la cuenta de Riot (`X-App-Rate-Limit-Count`), lo que cubre reinicios de la app y otros procesos con la misma clave, como el recolector suelto. Un 429 pausa el host lo que diga `Retry-After` más 1 s (si no es un número, 5 s; como mucho, 10 minutos); un 5xx, un fallo de red o una respuesta cortada a medias (también un JSON que no se puede leer) se reintenta hasta 3 veces con espera creciente; un 401 o 403 se convierte en `ClaveInvalida`, que el panel enseña y el vigía vuelve a probar cada 20 s.

Las tareas de fondo (`fondo=True`) tienen un tope dentro de la ventana de 2 minutos que pone el vigía: 85 con el cliente abierto, 40 cerrado y 0 con la partida cerca (cola, selección, inicio). Cada petición lleva además una función `cancelada`: si la sesión ya no hace falta, deja de esperar cuota. El reloj y la espera se inyectan, así que el limitador se prueba sin dormir (`tests/test_riot.py`).

**Alternativa:** reaccionar solo a los 429. Es más simple, pero Riot advierte de que puede bloquear las claves que se pasan una y otra vez, y el panel tiene que llegar a tiempo para la pantalla de carga. **Coste:** los límites por método (`X-Method-Rate-Limit`) no se modelan; solo se respetan cuando llega un 429.

### 4.7 El recolector de Master+ y el reparto de cuota

El duelo de tu campeón contra el rival de tu posición se mide en partidas de Master+ de los últimos 45 días: aquellas en las que jugó alguien de las listas de Maestro, Gran Maestro o Challenger (Riot no dice el rango de los otros nueve). De cada partida con su línea de tiempo salen diez registros, uno por jugador contra su rival de posición (`duelos.extraer`), y `duelos.analizar` calcula peleas por nivel, ventaja al minuto 10, si escala, qué hacen distinto los que ganan, dónde se muere y la build. Por debajo de unos mínimos (12 partidas, 10 peleas, 8 por grupo) un dato no se enseña.

De esos diez se guardan solo los que se leen (`Recolector._lo_que_se_lee`): los duelos de tu pool, los de tus referencias y, de tus partidas, solo el tuyo, porque los otros nueve jugadores no son de Master+. Cada registro lleva la fecha de su partida y cada 6 horas se quitan los de hace más de 45 días, salvo los tuyos (`BaseDuelos.podar`), junto con las partidas ya miradas de antes de esa fecha, que el recolector no vuelve a pedir. Hasta la 2.1.1 se guardaban los diez y para siempre: unos 95 MB al día, y nueve de cada diez registros no los leía nada. Una base de entonces se reduce una vez a lo que se lee (`BaseDuelos.reducir`, copiando lo que se queda a una tabla nueva, que es mucho más rápido que borrar casi todo) y un VACUUM devuelve el espacio a Windows: con 3,2 GB de un mes, quedan 478 MB en unos 20 s. **Coste:** si entra un campeón nuevo en tu pool, sus duelos empiezan de cero en vez de estar ya guardados.

El recolector (`recolector.py`) parte de las ligas Challenger, Gran Maestro y Master de cada plataforma (guardadas 24 h), mira 4 partidas recientes de jugadores al azar y, cuando sale alguien de las listas con un campeón de tu pool en su posición, mira sus 20 últimas partidas. A quien no está en ellas no lo sigue: hasta la 3.0 sí, y a las pocas horas casi nadie era ya de Master+ ([PLAN-3.0](PLAN-3.0.md#qué-es-una-partida-de-master)). Cada partida guardada lleva si se ha comprobado (`lista`); las de antes, y las de tu referencia sin nadie de las listas, se quedan pero no cuentan en los duelos ni en la tabla hasta que `BaseDuelos.confirmar` lo sabe. La tabla `vista` evita mirar dos veces la misma partida. Va un hilo por región (Europa, Corea, Norteamérica y Asia-Pacífico). Las que no son la tuya tienen cuota propia y van a toda velocidad sin quitarle nada al panel. La tuya comparte cuota con el panel: solo se usa con el cliente quieto (`App._cuota_libre`: clave válida, sin partida cerca ni en curso, sin sesión cargando y con tu historial ya bajado), con `fondo=True` y cancelándose en cuanto el panel necesita la cuota. Lo que se deja a medias así no cuenta como visto (`recolector._Corte`): el cliente de Riot devuelve `None` igual si se cancela que si no existe, y hasta diciembre de 2026 esas partidas quedaban marcadas como «sin interés» para siempre. Un cerrojo (`recolector.lock`) impide dos recolectores a la vez, el de la app y el suelto (`py -m deepprep.recolector`).

De cada partida de Master+ se guarda además una fila en `rutas` (`rutas.extraer`), con lo que pasó en las cinco posiciones: oro a los 3, 5 y 10 minutos, segundo en que cada jungla llega a cada nivel, dónde está en cada uno de sus primeros minutos y las kills hasta el 8. Va casi en crudo (274 bytes), sin porcentajes ni zonas, porque el cálculo de la 3.0 ([PLAN-3.0](PLAN-3.0.md)) aún puede cambiar y las partidas ya miradas no se vuelven a pedir. No cuesta más peticiones, porque la línea de tiempo ya se bajaba para el duelo; solo en tu región, que con su cuota compartida da muchas menos, se baja también la de las partidas sin nadie de tu pool, hasta tener 20 000 (`RUTAS_PROPIAS`). Se quitan a los 20 días y no a los 45: entran unas 35 000 partidas al día y con 700 000 sobra. Si el formato de Riot cambia y esto falla, el duelo se guarda igual.

De esas filas sale el modelo de `lados.py` (`lados.ajustar`): por posición, cuánto oro saca de más cada campeón al 10, y por jungla, cuántos segundos gana hasta el nivel 4. El ritmo se ajusta con todas las partidas, también las de quien muere pronto, y su dispersión sale de la mediana, para que esas no la inflen. Cada fuerza se corrige por la de los rivales que ha tenido y se acerca a cero con pocas partidas (`ENCOGER`), así que un campeón poco visto da «sin diferencia clara». Dónde está el jungla al 3:00 depende además de la región en la que juegas, encogida hacia la media de todas (`ENCOGER_REGION`). El choque de junglas usa el oro esperado de la línea más el del jungla, con una pendiente ajustada en cada mitad de las partidas con las fuerzas de la otra; con las suyas saldría demasiado alta. Se calcula, pero no se enseña: con Master+ no acierta más que una moneda ([PLAN-3.0](PLAN-3.0.md)). Se suma por parejas de campeones mientras se lee, y la base se lee por trozos: ni las 700 000 filas pasan enteras a memoria ni el recolector se queda esperando. Lo lleva `Calculadora`: lo rehace con el cliente quieto (cada 12 horas, o cada hora hasta las 50 000 partidas) y lo guarda en el clave/valor de `duelos.db`, así que al arrancar está listo. **Alternativa:** contar solo las partidas de ese emparejamiento exacto, que es más directo pero casi nunca junta bastantes. **Coste:** no ve que un campeón sea especialmente bueno contra otro en concreto; eso, en tu posición, lo dice el duelo.

**Alternativa:** un servidor propio que recogiera para todos los usuarios. Necesitaría una clave de producción de Riot e infraestructura; así, cada usuario recoge solo lo de su pool con su clave. **Coste:** la base crece despacio y depende de que la app esté abierta; por eso «siempre en marcha» viene activado y la app arranca con Windows con la ventana escondida.

### 4.8 Grabación en un proceso aparte, en trozos MKV

Al empezar una partida en la Grieta (o en un mapa que no se sabe), el vigía lanza `deepprep --grabar`. Ese proceso espera la ventana del juego (`RiotWindowClass`), elige codificador (NVENC, AMF o QSV, probados con 5 fotogramas; si no, `libx264`), busca en qué salida DXGI está el juego y graba a 30 fps en trozos de 5 minutos, con prioridad por debajo de la normal. Si ffmpeg se corta a media partida (al cambiar la resolución) se relanza, pero si se corta nada más arrancar 5 veces seguidas (la captura no va en ese PC), esa partida no se graba (`grabacion.FALLOS_SEGUIDOS`). Para cuando se cierra la ventana del juego (o a los 100 minutos) y, si las grabaciones pasan del tope (`grabacion_max_gb`, 50 GB de fábrica), borra el vídeo entero de las más viejas (ver 4.14).

Va aparte para que la grabación siga aunque la app se reinicie o se cierre a media partida, y para que un fallo de ffmpeg o de `ctypes` no tumbe el panel. Se comunica por archivos: un cerrojo (`grabacion.lock`), un registro (`grabacion.log`, con la carpeta en curso) y `series.json`. La app mide cada 5 s cuánto ocupa el vídeo y avisa si lleva 20 s sin crecer. Los trozos son MKV porque un MKV cortado de golpe se sigue pudiendo leer, y un MP4 sin su índice final no; además, un clip solo necesita abrir uno o dos trozos. Si ffmpeg se corta (por ejemplo, al cambiar la resolución), se relanza como otra serie (`r02_seg_*.mkv`) y `series.json` apunta cuándo empezó cada una. `clips.tramo` sitúa cada muerte en su serie y su trozo y la recorta: 20 s antes y 4 s después, a 720p, con 2 hilos y prioridad mínima.

**Alternativa:** pedir al usuario que grabe con OBS (otra instalación y configuración en cada PC) o grabar desde un hilo de la app (comparte la suerte del panel). **Coste:** la comunicación por archivos es sencilla pero frágil; la carpeta en curso se saca del texto del registro.

### 4.9 Actualizador propio y paso de Porofesor a Deep Prep

`herramientas/publicar.py` pasa lo mismo que la CI (formato, lint, tipos y pruebas con cobertura), empaqueta con PyInstaller (carpeta, no un solo .exe) junto con ffmpeg, abre la app empaquetada en carpetas aparte para ver que arranca y publica en GitHub Releases un zip, su `.sha256` y su `.firma` (en borrador hasta que están los tres). Antes de empezar exige una versión X.Y.Z mayor que la publicada, un commit limpio y subido (ahí va la etiqueta) y una clave de firma que acepte también la última versión publicada. La primera vez que se abre, la app se copia a `%LOCALAPPDATA%\Programs\DeepPrep`; los datos van en `%LOCALAPPDATA%\DeepPrep`, aparte, para que una actualización no los toque. Cada 6 horas la app mira `releases/latest`, comprueba la firma de la huella, baja el zip, comprueba que coincide y espera a poder instalar sin estorbar (`Actualizador.puede_instalar`: sin partida ni selección, sin grabación, sin revisión pendiente y sin nadie mirando la ventana). Entonces lanza la versión nueva con `--actualizar PID DESTINO`; esta espera a que la vieja se cierre, se pone en su sitio y se vuelve a abrir. El botón «Actualizar ahora» del aviso (`Actualizador.actualizar_ahora`) hace lo mismo sin esperar a que se cierre la ventana: solo mira `que_estorba` (cola, selección, partida, grabación o revisión), y la nueva se abre a la vista (`--mostrar`). Un cerrojo evita que el botón y el bucle la lancen dos veces, y que se descomprima otra versión mientras se abre la descargada; la que ya está bajada no se vuelve a bajar cada 6 horas. Si Windows no deja abrirla (el antivirus), la app sigue y la descarga se repite en la siguiente comprobación.

**La firma.** La huella sola viene del mismo sitio que el zip: detecta una descarga cortada, no una versión maliciosa. Por eso lo que decide es una firma Ed25519 de la huella y del número de versión (`deepprep/firma.py`, con los vectores del RFC 8032 en `tests/test_firma.py`). La clave pública va dentro de la app; la privada está en el PC del autor, cifrada con DPAPI y fuera del repositorio, y solo la usa `herramientas/firmar.py` al publicar. Quien entre en la cuenta de GitHub puede subir un zip, pero ninguna app lo instala. Con el número de versión dentro, tampoco puede volver a publicar un zip viejo y bien firmado como si fuera nuevo. **Alternativas:** Authenticode, que además quitaría el aviso de Windows, pero es de pago; o depender de `cryptography`, varios MB para comprobar una firma cada 6 horas. **Coste:** unas 130 líneas de curva elíptica en Python, que solo comprueban y no manejan secretos, y una clave que no se puede perder: sin ella ni su copia, las apps instaladas no aceptan ninguna versión más. `firma.CLAVES` es una lista para poder cambiar de clave con una versión que traiga las dos.

**La instalación.** `_poner` mira que haya sitio, copia la versión nueva en `DeepPrep.nueva`, al lado de la instalada, la escribe en el disco (`fsync`) y la compara archivo a archivo con `manifiesto.json`, la lista de tamaños y huellas que `publicar.py` mete en el zip y que, por tanto, va firmada: si el antivirus o la propia app se han llevado algo de la descarga, no se instala. Un paquete sin manifiesto tampoco (para probar uno, `publicar.py --solo-construir`). Luego renombra la instalada a `DeepPrep.anterior` y la nueva a `DeepPrep`; si falla lo segundo, la de antes vuelve. Windows no deja renombrar una carpeta que sea la carpeta actual de otro programa (uno abierto desde la app la hereda): entonces `_mover` pasa lo de dentro uno a uno, y lo devuelve si algo falla. Sí deja renombrar la de un programa abierto, así que antes se mira que no corra nada desde ella. Un cerrojo con nombre (`_turno`) evita dos instaladores a la vez. El disco lleno o un paquete incompleto no se reintentan. Lo que la persona tenga en la carpeta, fuera de `_internal`, pasa a la nueva; si se va la luz mientras se mueve uno a uno, la siguiente instalación lo recoge de las dos carpetas. Si otro programa tiene uno de esos archivos abierto en exclusiva, no se puede copiar y no se actualiza: es preferible a perderlo.

**Si la nueva no arranca.** Quien instala abre la versión nueva con `--estrenar` y espera (`_estrenar`). Con la ventana cargada, también si empieza escondida, la nueva deja `arrancada.txt` en su carpeta, y solo entonces se borran la apartada y la descarga (`Actualizador.ha_arrancado`). Si se cierra antes con un código de error, o Windows no deja abrirla, vuelve la de antes. Si la ventana no carga, solo vuelve la de antes si a ella sí le cargaba (lo dice su `arrancada.txt`; la 2.3.0 no lo apuntaba y se supone que sí): si no, no se actualizaría nunca. Una lenta no se toca: pasados 10 minutos se deja de esperar, sin volver atrás. Si algo falla se abre la de antes y no lo reintenta sola en 24 horas (`FALLO`, que se borra cuando esa versión arranca), para no estar cerrándose y abriéndose. La 2.3.0 y las anteriores no miran `FALLO`. Tras el primer fallo se abren a la vista, porque así no instalan nada solas; tras el segundo seguido de la misma versión se deja en la descarga una carpeta llamada como su zip (`_apuntar_fallo`), que no pueden pisar: ya no se cierran para instalarla, aunque la siguen bajando al abrirse y cada 6 horas. La versión siguiente se llama de otra forma y pasa, y al arrancar borra esa carpeta. **Lo que no cubre:** volver desde una Porofesor (1.0.x), porque la nueva ya se ha llevado sus datos; deshacer cambios en los datos; y un fallo antes de que empiece Python, que enseña un aviso de Windows y no vuelve atrás hasta que alguien lo cierra (por eso `publicar.py` prueba el paquete).

**Lo que no protege:** quien tenga la 2.3.0 o una anterior solo comprueba la huella, así que el paso a la 3.0 todavía va sin firma. La primera descarga a mano tampoco la comprueba nadie, y el .exe no lleva Authenticode: Windows avisa al abrirlo la primera vez (el LEEME explica cómo seguir). Quien controle GitHub puede no ofrecer versiones nuevas, aunque no colar una suya. Y si se va la luz justo entre los dos cambios de nombre, el acceso directo no lleva a nada: se arregla abriendo `DeepPrep.exe` en `DeepPrep.anterior` o en un zip recién bajado; los datos están en otra carpeta.

Hasta la 1.0.2 la app se llamaba Porofesor. Esas copias buscan actualizaciones en otro repositorio (`porofesor-descargas`) y esperan un `Porofesor.exe` dentro del zip, y eso no se puede cambiar en lo ya instalado. La solución (`9471a9a`) es una versión puente publicada allí con una copia byte a byte de `DeepPrep.exe` llamada `Porofesor.exe`; funciona porque el empaquetado en carpeta busca `_internal` junto al .exe, no por su nombre. La 2.0.0 ve que se instala encima de Porofesor, se pone en la carpeta nueva, cambia los accesos directos y borra el programa viejo si no corre nada desde él. Los datos los muda `config.elegir_datos` al arrancar, antes de abrir bases o registros: un `os.rename` y, si Windows no lo deja, una copia con `config.json` al final, como marca de que la mudanza ha terminado. `tests/test_mudanza.py` tiene 26 pruebas; las del zip puente lo abren con una copia literal de la lógica del actualizador de la 1.0.2.

**Alternativa:** pedir a los usuarios que desinstalen y vuelvan a instalar. Los usuarios son amigos del autor que reciben las versiones solas, y los que no lo hicieran se quedarían para siempre en la 1.0.x. **Coste:** hay que mantener el puente mientras quede alguna 1.0.x.

### 4.10 Escrituras atómicas de la configuración

`config.json` y `clave.txt` se escriben desde varios hilos (servidor, vigía). Antes de `2b0939c` se escribían directamente: un archivo a medias se leía como «sin configuración» y el siguiente guardado pisaba tus cuentas. Ahora `config.escribir_atomico` escribe en un temporal de la misma carpeta, hace `fsync` y lo cambia con `os.replace`, reintentándolo si Windows dice que el archivo está ocupado (el antivirus, el proceso de grabación leyéndolo). Un cerrojo del módulo ordena lecturas y escrituras, `config.json.copia` guarda el último bueno y uno ilegible se aparta como `config.json.roto` y se recupera de la copia; si ni siquiera se puede apartar, no se escribe encima en todo el arranque.

**Alternativa:** guardar la configuración en SQLite. Se prefirió un JSON que el usuario puede leer y que el proceso de grabación lee sin abrir la base. **Coste:** algo más de 100 líneas en `config.py`, cubiertas por 11 pruebas.

### 4.11 Seguridad del servidor local

La amenaza es una web abierta en el navegador del usuario que intente hablar con `127.0.0.1:5151`, ya sea mandando peticiones (CSRF) o leyendo respuestas con DNS rebinding. Desde la 2.1 el canal solo enseña la ventana, cierra la app y deja leer el estado (que incluye tu cuenta y la partida en curso); hasta la 2.0 también cambiaba la clave y los ajustes y servía el panel.

- Solo escucha en `127.0.0.1`.
- Cada petición comprueba que `Host` sea `127.0.0.1:<puerto>` o `localhost:<puerto>` (con DNS rebinding llega el dominio del atacante) y que `Origin`, si viene, sea el mismo (`_Respuestas._ajena`); si no, 403.
- `allow_reuse_address = False`: una segunda copia no puede escuchar en el mismo puerto.
- El cuerpo de un POST, 16 KB como mucho: uno más grande, o con un tamaño negativo, se contesta sin leerlo (si no, el hilo se quedaba esperando datos que no llegan).

En la interfaz, lo que viene de fuera (nombres de jugadores, tu cuenta, tus notas, mensajes de error) va en `Text` de QML como texto plano (`Text.PlainText`): sin decirlo, Qt pinta como HTML un texto que lo parezca, y con un `<img>` hasta pide la imagen. Lo que lleva formato lo arma `vistas.py`, con `html.escape`, y va en `Rico` (RichText). `test_lo_que_viene_de_fuera_va_como_texto_plano` lo comprueba.

Lo cubren `test_otra_web_no_puede_tocar_la_app` y `test_estado_y_nada_del_panel_web` (lo que servía el panel da 404). **Alternativa:** un token aleatorio por sesión. Protegería también frente a otros procesos locales, pero complica la comunicación entre copias y las herramientas; hoy no está (sección 7).

### 4.12 Un modo demo que no toca nada

`py -m deepprep --demo` (o `DeepPrep.exe --demo`) enseña la app en un minuto a quien no tiene el LoL abierto ni una clave de Riot. Se aísla en tres sitios:

- **Datos.** `config.elegir_datos` mira `--demo` antes que nada, también antes que `DEEPPREP_DATOS` y que la mudanza de Porofesor, y devuelve una carpeta temporal nueva (`config.carpeta_demo`). Ahí van el registro y lo que se guarde en Ajustes. Al cerrar la ventana, desde Ajustes o, sin ventanas, a los 5 minutos sin que nadie mire el panel, `demo.borrar_carpeta` la borra, y solo si cumple `config.es_carpeta_demo` (su prefijo y dentro de la carpeta temporal del sistema).
- **Arranque.** `__main__.main` sale hacia `_demo()` antes de instalar la app, tocar accesos directos o el arranque con Windows y antes de crear `App`. En su lugar crea `demo.AppDemo`, que cumple lo que el servidor y las ventanas usan de la app (`tipos.AppDelPanel`, comprobado por mypy). No hay vigía del cliente del LoL (LCU), cliente de la API de Riot, grabación, recolector ni actualizador (`SinActualizaciones`). Solo los retratos de los campeones salen de Data Dragon; sin red, el panel funciona igual.
- **Lo que sí es de verdad.** Las ventanas y la interfaz; `revision.revisar`, que saca las revisiones de ejemplo de la partida anonimizada de `tests/datos`; `ajustes.Ajustes`, con las mismas comprobaciones al guardar, y `app.para_el_modo`, así que en partida se quita lo mismo que en la app. La partida de ejemplo va en JSON dentro del paquete (`deepprep/demo/*.json`, todos los jugadores `Nombre#DEMO`) y la barra de la demo cambia de escena por el puente (la acción `escena`, que solo responde en la demo).

`test_no_escribe_fuera_de_su_carpeta_y_la_borra_al_salir` lanza la demo en otro proceso, con Qt sin pantalla y un `DEEPPREP_DATOS` centinela, la cierra con `/api/salir` y comprueba que no cambian ni esa carpeta, ni la del proyecto, ni la de las cachés de Qt, y que la temporal desaparece al salir.

**Alternativa:** un vídeo o capturas, que no dejan tocar nada, o una maqueta aparte, que montaba su propia app, pedía la clave de Riot y repetía datos. Para diseñar está la demo con opciones (`py -m deepprep.nativa`: escena, pestaña, posición, capturas sin enseñar la ventana). El GIF, las capturas del README y la imagen social también salen de ella, con `herramientas/presentacion.py`. **Coste:** los JSON de ejemplo se mantienen a mano cuando cambia la forma del panel; `test_cada_escena_da_un_estado_como_el_de_la_app` compara sus claves con las del estado de la app para que no se separen.

### 4.13 Tu posición y los modos de juego

Hasta la 2.0 la app daba por hecho que jugabas jungla: el plan decía dónde gankear y el único perfil era el del jungla rival. Tu posición sí se deducía (por campeón, hechizos e historial, `asignar_roles`), pero fallaba justo en los casos que importan: una normal a ciegas, un cambio de posiciones en la selección o un campeón que se juega en varias líneas. Ahora la decide `analisis.rol_de_hoy`, en este orden: la que elijas a mano para esa partida (se olvida al empezar la siguiente selección), la que te toque en la selección (`assignedPosition`) y tu rol principal de Ajustes (sin elegir, el que más juegas, `Partidas.posicion_habitual`). Ya en partida, los hechizos corrigen las dos últimas: con Aplastar vas de jungla y sin él no. En la selección no, porque los hechizos aún pueden cambiar. Con tu posición fija, las demás se reparten alrededor.

Si no juegas jungla, el perfil que importa es el de tu rival de línea (`analisis.perfil_linea`), hecho con las mismas piezas que el del jungla: sus partidas en esa posición, la marca de ventaja de línea de Riot, su oro y su CS al 10 frente a su rival, si gana cuando se adelanta, sus muertes antes del 10 y sus kills y asistencias en otras líneas antes del 14:00. El jungla rival sigue a la vista, con lo que hizo en sus partidas.

Fuera de la Grieta (ARAM, Arena y el resto) no hay posiciones, así que no se reparten, no se piden historiales y el panel es lo básico: liga y maestría con su campeón, con las etiquetas de la maestría. En Ajustes, cada modo se enciende o se apaga (`config.modos`); apagado, no salen ni el panel ni el overlay y no se graba. La revisión y la grabación son solo para los modos de la Grieta con posiciones.

**Alternativas:** deducirlo todo sin preguntar (falla en los casos de arriba) o preguntarlo en cada partida (molesta cuando la cola ya lo sabe). Para ARAM, la forma de cada jugador en sus últimas ARAM: costaría tantas consultas como una partida de la Grieta para un dato que en un modo aleatorio dice poco. **Coste:** en Arena el panel no sabe de parejas (separa por `teamId`) y no se ha probado en una partida de verdad; por eso viene apagado.

### 4.14 El reproductor y el tope de las grabaciones

Hasta la 2.1 la grabación solo se veía desde fuera: «Abrir la grabación» abría la carpeta en el Explorador, con el vídeo en trozos de 5 minutos, y había que adivinar en qué trozo caía cada momento. Y el tope de espacio se podía quitar (0, «sin límite»): con 2-3 GB por partida, las grabaciones llenaban el disco.

Ahora la pestaña Grabaciones y la revisión abren un reproductor de la app (`Reproductor.qml`, con Qt Multimedia). `grabaciones.Grabaciones.reproduccion` le da los trozos en orden con dónde empieza cada uno, y el QML los encadena: al acabar uno carga el siguiente, y un salto a otro momento carga el trozo que lo tiene. Cada trozo empieza en el reloj de la partida, con `desfase` (segundos grabados antes del 0:00, por serie), así que los tiempos del reproductor son los de la revisión y las marcas de tus muertes caen donde mueres. Las revisiones de antes no guardaban el desfase: sale de dónde cae una de tus muertes en el vídeo (`revision.en_video`, trozo y segundo), y el de las demás series, de cuándo empezó cada una (`series.json`).

El tope va de 5 GB en adelante (`config.normalizar` pasa el 0 de antes al de fábrica). Al pasarlo, `grabacion.limpiar` borra primero el vídeo entero de las más viejas y deja su revisión y sus clips, que ocupan unos megas y siguen sirviendo en Revisiones; carpetas enteras solo si no basta. El orden sale del nombre de la carpeta, porque su fecha cambia al borrar algo dentro.

**Alternativas:** juntar los trozos en un solo archivo al acabar la partida (con ffmpeg, sin recodificar) y abrirlo con el reproductor de Windows: el doble de disco mientras se copia, y desde fuera no se puede saltar a una muerte. O el reproductor de Qt con su FFmpeg: unos 20 MB más en el paquete, cuando Media Foundation ya lee los MKV en H.264 que graba la app. **Coste:** un trozo recién cargado y en pausa se queda en negro con Media Foundation, así que el reproductor lo reproduce un instante y lo para (`unFotograma`); y el paquete lleva PySide6-Addons solo por Qt Multimedia (`publicar.quitar_complementos` quita el resto).

### 4.15 Un patrón solo sale si se sostiene

Con cien partidas y diez medidas siempre hay alguna que parece un error que se repite. `progreso.py` compara cada partida con tu rival de posición de esa misma partida (mismo nivel, duración y versión) y solo da algo por repetido si la media está a más de 3 errores típicos de cero y va en el mismo sentido en las partidas antiguas, en las recientes, en las ganadas y en las perdidas. Esto último aparta lo que es consecuencia del resultado: quien pierde muere más. Las posiciones no se mezclan nunca. Lo que no pasa se dice, en vez de callarlo.

Se calcula al abrir la pestaña con las partidas que ya están en `cache.db`, sin pedir nada a Riot (unos 20 ms con 650). El objetivo que eliges se guarda en el clave/valor de esa misma base. Todo esto se ve solo en Revisiones, nunca en el overlay ni en el panel de la partida.

### 4.16 Los duelos de tu pool se cuentan aparte

La pestaña Campeones enseña unos cien rivales por campeón. Sacarlo al abrirla sería leer entre 17 000 y 230 000 registros comprimidos, hasta 15 s con el disco frío. `campeones.py` lo hace en segundo plano, un campeón por vuelta y una vez al día, y guarda solo las cuentas en el clave/valor de `duelos.db`. Lee de rival en rival, soltando la base entre uno y otro, y lo deja si empieza una partida. Con unos cien rivales, a 2 errores típicos ya saldrían varios duelos «buenos» o «malos» por azar; por eso el color pide 3. Al ordenar se suman 100 partidas al 50 %, para que 6 de 8 no quede por delante de 550 de 1 000. El duelo entero no se enseña durante una partida, como en el resto de la app.

## 5. Calidad

| Qué | Cifra | Cómo se mide |
|---|---|---|
| Pruebas de Python | 662 en 29 archivos | `py -X utf8 -m unittest discover -s tests -t .` |
| De ellas, de caracterización | 12, contra 12 JSON en `tests/datos/esperado/` | `tests/test_caracterizacion.py` |
| De ellas, de la interfaz | 118; las de Qt, sin pantalla | `tests/test_nativa.py` |
| Cobertura de Python | 89,6 % de líneas y ramas; mínimo exigido, 80 % | `coverage run -m unittest discover -s tests -t .` y `coverage report` |
| Tipos | mypy estricto, 0 errores en 78 archivos | `mypy` |
| Lint y formato | ruff sin avisos; 95 archivos formateados | `ruff check .`, `ruff format --check .` |

**Unitarias con falsos.** `tests/test_app.py` define `RiotFalso`, `LolFalso`, `DatosFalsos` y `GrabadorFalso`; las bases van en `:memory:` y `Configuracion.en_memoria` no escribe `config.json`. Así, `test_partida_propia_de_principio_a_fin` recorre el vigía desde la sala hasta el final de la partida. Lo que depende de Windows o del tiempo se inyecta: `overlay.Controlador` recibe la tecla pulsada, si el juego está abierto y el reloj; `Limitador`, el reloj y la espera. `tests/__init__.py` manda la carpeta de datos, la del programa y los accesos directos a una carpeta temporal antes de importar la app, para que ninguna prueba toque los de verdad (hasta diciembre de 2026 las pruebas dejaban un `config.json` en la carpeta del proyecto). Lo que habla con Riot y con el cliente del LoL (`test_riot`, `test_lcu`, `test_recolector`, `test_revisiones`, `test_comparador`, `test_ddragon`) se prueba con respuestas de mentira, también las de error.

**Caracterización.** Antes de reordenar el código (`32d5b85`) se fijó lo que salía de las funciones grandes con datos reales anonimizados: `perfil_jungla`, `mi_historial`, `duelos.extraer` y `analizar`, `revision.revisar`, `tendencias`, `_para_el_modo` y la app entera (panel en la carga y en juego, selección, revisión con LP, ajustes). Se compara el JSON completo, también el orden de las claves; la hora va fija donde cuenta y lo que depende del PC queda fuera. Con esa red se partió `App`, se dividieron las funciones de más de 50 líneas y se juntó el código repetido sin cambiar los archivos esperados. Si un cambio de salida es a propósito, se regenera con `DEEPPREP_REGENERAR=1` y se revisa el diff.

**Interfaz.** `tests/test_nativa.py` prueba sin Qt lo que pinta cada vista (`vistas.py`) y el gráfico de oro, y con Qt sin pantalla (`QT_QPA_PLATFORM=offscreen`) carga la interfaz entera con la demo: todas las pestañas y escenas, jugando de mid y en ARAM. Un `qInstallMessageHandler` recoge lo que dice Qt y la prueba falla con un solo aviso; así salieron un `parent` nulo al cambiar de escena y los avisos del QML que quedaba vivo al cerrar sin desmontar la interfaz (`VentanasQt.desmontar`).

**Dónde falta cobertura.** La lógica pura está alta: `analisis` 93,4 %, `duelos` 94,4 %, `lados` 99,5 %, `progreso` 98,0 %, `revision` 97,4 %, `nativa/vistas` 95,8 %, `grabaciones` 90,1 %, `cache` 100 %. Desde el repaso de diciembre también lo que habla con la red: `riot` 96,7 %, `lcu` 97,8 %, `ddragon` 96,2 %, `revisiones` 92,1 %, `recolector` 82,2 %. Lo que habla con Windows sigue bajo: `grabacion` 58,1 %, `nativa/marco` 50,2 %, `actualizador` 76,3 %, `inicio_windows` 33,3 %. Esas partes se prueban a mano, con el cliente real y con `herramientas/simular_propia.py`; es el hueco principal.

**CI** (`.github/workflows/ci.yml`). Un trabajo en `windows-latest` con Python 3.14, porque el código importa `msvcrt` y usa `ctypes.windll`: formato, lint, mypy, pruebas con cobertura y el mínimo de `pyproject.toml`; cada paso se ejecuta aunque falle otro.

**Tipos y registro.** mypy exige tipos en todas las funciones de `deepprep`, sin excepciones (`disallow_untyped_defs`, `warn_return_any`...). Los datos grandes de Riot son alias con nombre de `dict[str, Any]` (`Partida`, `Linea`, `Registro`, `Panel` en `tipos.py`) y lo pequeño y fijo va como `TypedDict` (`Resultado`, `Tarjeta`, `Aviso`). El registro usa un `logger` por módulo, con niveles, y va a `deepprep.log`.

## 6. Privacidad

- **Datos de prueba anonimizados.** Las pruebas y las maquetas salen de partidas reales (una partida con su línea de tiempo, una partida en vivo y el estado de las maquetas). Antes de entrar en el repositorio, `herramientas/anonimizar.py` cambia Riot ID, PUUID, id de invocador y de cuenta e id de partida por valores inventados (`Kestrel#DEMO`, `puuid-demo-01`...), siempre los mismos para el mismo jugador, para que partida, línea de tiempo, panel y revisión sigan cuadrando. Campeones, objetos, oro y posiciones no identifican a nadie y se quedan.
- **Cada usuario usa su propia clave de Riot.** Va en `clave.txt` de su carpeta de datos, fuera del repositorio (`.gitignore`). No hay ningún servidor del autor por medio; el LEEME explica cómo pedir la clave personal y pide no compartirla.
- **Todo se queda en el PC.** Configuración, clave, `cache.db`, `duelos.db` y registros están en `%LOCALAPPDATA%\DeepPrep`, y las grabaciones en `Vídeos\LoL-coach`. No hay telemetría. Las únicas conexiones de salida son la API de Riot, Data Dragon, Meraki (frecuencia de roles por campeón) y GitHub (actualizaciones); las fuentes y los iconos van dentro del paquete.

## 7. Límites conocidos y siguientes pasos

1. **El .exe no lleva Authenticode.** Las actualizaciones van firmadas con clave propia (4.9), pero Windows avisa al abrir la app la primera vez y la primera descarga no la comprueba nadie. Haría falta un certificado de pago.
2. **Un instante sin programa.** Windows no cambia dos carpetas de una vez: entre los dos cambios de nombre de la instalación hay un momento sin ninguna en su sitio (4.9).
3. **APIs locales sin contrato.** El LCU, su `lockfile`, `game.cfg` y la clase de ventana del juego no son APIs documentadas; un cambio de Riot rompe la detección sin que lo vea ninguna prueba.
4. **Cobertura baja en la capa de Windows** (grabación, marco de la ventana, instalación), y sin una prueba de extremo a extremo con el cliente real.
5. **Límites por método** de la API de Riot: solo se respetan al recibir un 429.
6. **Tus partidas, para siempre:** `cache.db` ya quita las de los demás a los 90 días (4.5), pero las tuyas se quedan, unos pocos MB por temporada.
7. **Servidor local sin token:** cualquier proceso del mismo usuario puede usar la API y se aceptan peticiones sin `Origin`. Un proceso del mismo usuario ya puede cerrar la app o leer sus archivos, así que un token añadiría poco (ver REPASO-2026-12.md).
8. **Overlay solo en ventana sin bordes,** y la interfaz lee el estado cada segundo en vez de recibir cambios.
9. **Arena sin probar.** El panel separa los equipos por `teamId` y no sabe de parejas; viene apagado en Ajustes.
