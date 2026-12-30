# <img src="docs/img/logo.svg" width="36" height="36" alt=""> Deep Prep

App de escritorio para Windows que prepara cada partida de League of Legends con datos de partidas de Master+ y la revisa sola al acabar.

[![CI](https://github.com/Samuelmartinezduran/deep-prep/actions/workflows/ci.yml/badge.svg)](https://github.com/Samuelmartinezduran/deep-prep/actions/workflows/ci.yml)
[![Python 3.14](https://img.shields.io/badge/python-3.14-3776ab)](https://www.python.org/downloads/)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-informational)](LICENSE)

**662 pruebas de Python · 89,6 % de cobertura · mypy estricto · ruff sin avisos · CI en Windows**

> **In English.** Deep Prep is a Windows desktop companion for League of Legends, built for high-elo players in any role, with extra depth for junglers. Before the game it shows matchup data measured on Master+ games, a table comparing both sides of the map for junglers (figures only, never a recommendation) and a panel of all ten players, including your lane opponent's habits and where the enemy jungler usually is at minutes 2–6; in game, a separate always-on-top window shows only pre-game data, as Riot's third-party policy requires; after the game it reviews each death and what it cost, cuts a clip of each one from the recording, and tracks which habits hold up across your season.
> Python 3.14 with a native Qt Quick interface (PySide6), SQLite and FFmpeg; code and UI are in Spanish, MIT licensed. Try it without the game or a Riot key: `py -m deepprep --demo`.

![Modo demo: inicio, selección de campeón, pantalla de carga con la tabla de los dos lados y el mapa del jungla rival, overlay en partida, tus campeones, tu progreso y la revisión](docs/img/demo.gif)

<sub>El modo demo en 26 segundos: el inicio, la selección de campeón, la pantalla de carga (los dos lados del mapa y dónde suele estar el jungla rival, minuto a minuto), la ventana de encima del juego, tus campeones, tu progreso y la revisión.</sub>

## Instalarla para jugar

Hace falta Windows y una clave de Riot, que es gratis y personal.

1. Descarga `DeepPrep-x.y.z.zip` de [Releases](https://github.com/Samuelmartinezduran/deep-prep/releases/latest), descomprímelo y abre `DeepPrep.exe`.
2. Windows dirá que protegió tu PC, porque la app no lleva una firma de pago. Pulsa **Más información** y luego **Ejecutar de todas formas**.
3. La app te pide la clave: pulsa el enlace, entra con tu cuenta del LoL, copia la clave y pégala.
4. Abre el cliente del LoL. La app reconoce tu cuenta sola y el panel sale en tu siguiente partida.

La guía paso a paso, con qué hacer si algo falla, está en [empaquetado/LEEME.md](empaquetado/LEEME.md). Para verla antes sin clave ni LoL, está el [modo demo](#pruébalo-en-un-minuto).

## Qué hace

Acompaña cada partida en tres momentos. Lee el cliente del LoL para saber en qué fase estás y pide los datos a la API de Riot con tu propia clave. Vale para cualquier rol: tu posición es la que te toca en la selección o, si la cola no la da, tu rol principal, y se cambia con un clic para esa partida.

### 1. Antes de la partida

- **Inicio.** Sin partida, la app abre con lo tuyo: tu última partida, tu objetivo, las recientes y tus campeones. Cada cosa lleva a su pestaña.
- **Campeones.** Tu pool con todos los rivales de cada campeón, para estudiar sin esperar a la selección: cuánto se le gana en Master+, el oro de más al 10, cómo te va a ti y cuántas veces te ha tocado. Al pulsar un rival sale el duelo entero. En color, solo las diferencias claras para las partidas que hay.
- **Selección de campeón.** Tu duelo contra el rival de tu posición, medido en partidas de Master+ (con alguien de las listas de Maestro, Gran Maestro o Challenger) de los últimos 45 días: peleas por nivel, cuánto se gana con ventaja de oro al minuto 10, si escala y la build más jugada. Al lado, tu pool contra su campeón y tu historial contra lo que van eligiendo. En esta fase no se pide nada a Riot: todo sale de bases locales.
- **«¿Top o bot?», si juegas jungla.** Los dos lados del mapa, uno junto al otro, a partir de los diez campeones: qué línea suele ir por delante al 10, dónde suele estar el rival al 3:00 según por dónde empiece y quién llega antes a nivel 4. Da las cifras de los dos lados y nunca dice cuál elegir; en gris, las que no son una diferencia clara. Se calcula antes de empezar y no cambia durante la partida. Cuánto acierta cada fila, y lo que no se ha podido demostrar, está en [docs/PLAN-3.0.md](docs/PLAN-3.0.md).
- **Pantalla de carga.** Los diez jugadores con rango, maestría, forma reciente, grupos premade y quién va fuera de rol; al pulsar un nombre se copia su Riot ID, para buscarlo en op.gg. Si juegas en una línea, tu rival de línea tiene su perfil: cómo llega al minuto 10, si gana cuando se adelanta, cuánto muere pronto y cuánto se mueve a otras líneas. El jungla rival tiene el suyo (por dónde empieza, dónde da el primer gank, cuánto invade) y un mapa de dónde estaba en sus partidas a cada minuto del 2:00 al 6:00, girado al lado del mapa que le toca hoy.
- **ARAM, Arena y el resto.** Sin posiciones no hay perfiles de línea ni de jungla: de cada jugador salen su rango y su maestría con el campeón que lleva. En Ajustes se elige en qué modos sale el panel; de fábrica, en todos menos Arena y los modos temporales.

![Pantalla de carga: la tabla de los dos lados del mapa, el duelo de jungla y los diez jugadores](docs/img/carga.png)

![Campeones: tu pool, todos los rivales del campeón elegido y el duelo entero](docs/img/campeones.png)

### 2. En partida

Una ventana aparte, encima del juego, que deja pasar los clics y no coge el foco. Sale mientras mantienes **Ctrl+Tab** (se cambia en Ajustes) y solo enseña datos de antes de empezar: ni plan, ni veredictos, ni el mapa del jungla.

![Overlay en partida: los diez jugadores y el perfil del jungla rival, sin conclusiones](docs/img/overlay.png)

### 3. Después de la partida

Graba cada partida en la Grieta y, cuando Riot la publica, la revisa: la diferencia de oro entre los equipos minuto a minuto, con los objetivos y tus muertes encima; dónde estabais tú y el jungla rival en cada uno de los 8 primeros minutos; cada muerte con su miniatura, quién la causó, dónde y si costó un objetivo; oro, CS y experiencia contra tu rival al 10 y al 15; qué acertó y qué falló el panel; los LP ganados o perdidos, y un clip de cada muerte (20 s antes y 4 s después) recortado de la grabación. La partida entera se ve en el reproductor de la app, en el reloj de la partida, con tus muertes y los objetivos marcados en la barra de tiempo; desde la revisión, cada muerte se abre 15 s antes. La pestaña Grabaciones dice cuánto ocupan frente al tope, y al pasarlo las más viejas pierden el vídeo entero pero conservan su revisión y sus clips. Con las revisiones salen tus tendencias de la temporada (por hora, por duración y después de ganar o de perder) y un mapa de dónde mueres, con las muertes de la partida que estás viendo en violeta.

Si jugaste jungla con la tabla «¿Top o bot?», la revisión pone lo que decía frente a lo que pasó, sin decir si acertó: una partida suelta no lo demuestra. Las revisiones se filtran por resultado, posición, cola y campeón.

Tu progreso compara cada clasificatoria con tu rival de posición y enseña solo lo que se sostiene: lo que pasa en las partidas antiguas y en las recientes, ganando y perdiendo. De lo que tengas en contra eliges un objetivo, uno cada vez, y la app cuenta en cuántas partidas lo cumples.

![Tu progreso: el objetivo activo y lo que se repite a favor y en contra frente al rival de posición](docs/img/progreso.png)

![La revisión de una derrota: la diferencia de oro minuto a minuto, el mapa de los primeros minutos frente al jungla rival y lo que decía la tabla de los dos lados frente a lo que pasó](docs/img/revision.png)

## Pruébalo en un minuto

El modo demo abre la app con una partida de ejemplo. No necesita el LoL ni una clave de Riot.

**Desde una versión publicada.** Descarga `DeepPrep-x.y.z.zip` de [Releases](https://github.com/Samuelmartinezduran/deep-prep/releases), descomprímelo y, en esa carpeta:

```powershell
.\DeepPrep.exe --demo
```

**Desde el código** (Windows y Python 3.14):

```powershell
git clone https://github.com/Samuelmartinezduran/deep-prep.git
cd deep-prep
py -3.14 -m venv .venv
.venv\Scripts\activate
py -m pip install -e .
py -m deepprep --demo
```

Una barra en la parte de arriba del panel cambia de escena: inicio, selección de campeón, pantalla de carga, en partida, revisiones y ajustes. En la carga y en partida hay un enlace al overlay, y con «Tu rol» se ve el panel de un mid, un ADC o un support. Las revisiones salen de una partida real anonimizada con el mismo código que las de verdad, y en partida el panel pasa por el mismo filtro de las normas de Riot que la app.

La demo no arranca el vigía del cliente, la grabación, el recolector ni el actualizador, no llama a la API de Riot y no se instala ni toca accesos directos o el arranque con Windows. Lo que se guarda en Ajustes va a una carpeta temporal nueva que se borra al cerrar; `tests/test_demo.py` lanza la demo en otro proceso y comprueba que no escribe fuera de ella. Solo los retratos de los campeones vienen de Data Dragon: sin red, la demo funciona igual, con los huecos grises.

## Normas de Riot

Las normas de Riot para apps de terceros dejan preparar la partida y revisarla, pero ya jugando una app no puede sacar conclusiones por ti ni decirte qué hacer. Por eso:

| Momento | Qué se enseña |
|---|---|
| Selección y pantalla de carga | Todo: datos, avisos, los perfiles de tu rival de línea y del jungla rival, el mapa del jungla, tu duelo |
| En partida | Solo datos de antes de empezar y solo mientras mantienes el atajo. Sin plan, sin veredictos de línea, sin duelo, sin el mapa del jungla y sin colores de alerta |
| Después de la partida | La revisión, con conclusiones |

El recorte se hace en un solo sitio del backend (`app.para_el_modo`), antes de enviar el estado a las ventanas: ni el panel ni el overlay reciben lo que no se puede enseñar, y una prueba de caracterización fija lo que sale. La app tampoco toca el juego: no lee su memoria, no inyecta nada, no instala ganchos de teclado (el atajo se consulta con `GetAsyncKeyState`) y al cliente solo le hace peticiones GET. Es la lectura que hace el autor de las normas; Riot no ha revisado la app.

## Cómo está hecha

- **Una sola dependencia de ejecución:** PySide6-Essentials 6.12 (Qt Quick). Lo demás es biblioteca estándar (`http.server`, `sqlite3`, `urllib`, `ctypes`): 48 archivos de Python con unas 15 000 líneas y 70 de QML con unas 10 700.
- **Interfaz nativa, sin navegador.** Dos ventanas de QML, la principal y el overlay, que dibuja la gráfica: unos 125 MB de memoria frente a los 283 del panel web en WebView2 (Python y seis procesos de Edge). Lo que se escribe en pantalla se prepara en Python (`nativa/vistas.py`, probado sin Qt) y el QML solo lo coloca; el estado llega por un puente (`nativa/puente.py`) que lo lee cada segundo y solo avisa a la vista que ha cambiado. La barra de arriba es la de la app, pero Windows sigue haciendo lo suyo (encajarla arrastrando, Win+flechas, el menú de distribuciones de Windows 11) porque `nativa/marco.py` le contesta `WM_NCHITTEST`.
- **Un canal de control local.** Un `ThreadingHTTPServer` en `127.0.0.1` con tres rutas: una segunda copia pide a la primera que enseñe su ventana, el instalador le pide que se cierre y el estado se puede leer para diagnosticar. Cada petición comprueba `Host` (contra el DNS rebinding) y, si trae `Origin`, que sea el de la propia app (contra el CSRF); un POST de más de 16 KB se rechaza sin leerlo.
- **Overlay sin tocar el juego.** Una ventana de Qt sin foco, transparente al ratón y siempre encima, y el atajo leído cada 30 ms en partida, sin ganchos de teclado.
- **Cuota de Riot repartida por prioridad.** Una partida con la caché vacía cuesta unas 270 peticiones y la clave personal da 100 cada 2 minutos. Un limitador de ventana deslizante por host, que se sincroniza con la cuenta que devuelve Riot (`X-App-Rate-Limit-Count`), y una cola de 6 hilos con prioridades hacen que lo más útil llegue en la primera ventana de cuota.
- **SQLite con JSON comprimido.** Una partida terminada no cambia: se guarda reducida a lo que se usa (de los ~850 KB de una línea de tiempo quedan posiciones y oro por minuto hasta el 15, kills y objetivos) y comprimida con zlib; las tuyas, para siempre, y las de los demás jugadores, 90 días. Solo van en columnas los campos por los que se busca.
- **Base de duelos propia.** Un recolector recorre las ligas Challenger, Gran Maestro y Master de cuatro regiones con tu clave y guarda los duelos de tu pool de los últimos 45 días; lo más viejo se borra solo. Solo mira partidas de quien está en esas listas; Riot no dice el rango de los demás. No hay servidor del autor por medio.
- **Grabación en un proceso aparte.** ffmpeg captura la pantalla con DXGI (`ddagrab`), con NVENC, AMF, QSV o `libx264`, en trozos MKV de 5 minutos que se pueden leer aunque se corte la grabación. Los clips se recortan después, a prioridad mínima.
- **Reproductor sin juntar archivos.** Qt Multimedia, con Media Foundation de Windows, encadena los trozos como un solo vídeo y salta los huecos entre series; nada se copia ni se recodifica.
- **Actualizador propio.** PyInstaller y GitHub Releases. Cada versión va firmada (Ed25519) con una clave que no está en GitHub y la app no instala nada sin esa firma; se instala cambiando una carpeta por otra, y si falla vuelve la que había. Las copias de Porofesor 1.0.x se pasan solas a Deep Prep con una versión puente que muda datos, carpeta y accesos directos.

Las decisiones, con la alternativa que se descartó y lo que cuesta cada una, están en [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md).

## Calidad

Medido el 30 de diciembre de 2026, con el código de la 3.0.0 (el repaso a fondo de diciembre está en [docs/REPASO-2026-12.md](docs/REPASO-2026-12.md)):

| Qué | Cifra | Cómo se mide |
|---|---|---|
| Pruebas de Python | 662 en 29 archivos | `py -X utf8 -m unittest discover -s tests -t .` |
| De ellas, de caracterización | 12, contra 12 JSON esperados | `tests/test_caracterizacion.py` |
| De ellas, de la interfaz | 118; las de Qt, sin pantalla | `tests/test_nativa.py` |
| Cobertura de Python | 89,6 % de líneas y ramas; mínimo exigido, 80 % | `coverage run -m unittest discover -s tests -t .` y `coverage report` |
| Tipos | mypy estricto en todo `deepprep`, 0 errores en 78 archivos | `mypy` |
| Lint y formato | ruff, 0 avisos | `ruff check .` y `ruff format --check .` |
| CI | GitHub Actions: Windows con Python 3.14 (formato, lint, tipos, pruebas y cobertura) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

Las pruebas usan falsos de la API de Riot, del cliente del LoL y del grabador, y bases SQLite en memoria; `test_partida_propia_de_principio_a_fin` recorre el vigía desde la sala hasta el final de la partida. `tests/test_nativa.py` carga la interfaz entera sin pantalla (Qt en «offscreen»), con todas las escenas de la demo, jugando de mid y en ARAM y con el reproductor encadenando dos vídeos de verdad, y falla si Qt da un solo aviso. Antes de reordenar el código se fijó con pruebas de caracterización lo que salía de las funciones grandes, y con esa red se partió la clase `App` (unas 1 000 líneas) en piezas y ninguna función pasa de 50 líneas. La lógica pura pasa del 93 % de cobertura (`analisis` 93,4 %, `duelos` 94,4 %, `lados` 99,5 %, `progreso` 98,0 %, `revision` 97,4 %, `nativa/vistas` 95,8 %); lo que habla con Riot y con el cliente del LoL se prueba con respuestas de mentira (`riot` 96,7 %, `lcu` 97,8 %, `comparador` 100 %, `revisiones` 92,1 %, `recolector` 82,2 %). Lo que habla con Windows se queda por debajo (`grabacion` 58,1 %, `nativa/marco` 50,2 %, `inicio_windows` 33,3 %) y se prueba a mano con el cliente real.

## Estructura del repositorio

```text
deep-prep/
├── deepprep/              paquete de la app (py -m deepprep)
│   ├── app.py             composición: crea las piezas y las conecta
│   ├── analisis.py        perfiles del jungla rival y de tu rival de línea, posiciones e historial (lógica pura)
│   ├── duelos.py          duelos de Master+ (lógica pura)
│   ├── revision.py        revisión de la partida (lógica pura)
│   ├── lados.py, calculadora.py, contraste.py   la tabla de los dos lados: el cálculo, la partida de hoy y la revisión
│   ├── campeones.py       tu pool contra cada rival, contado en segundo plano
│   ├── progreso.py        qué se repite en tus partidas y tu objetivo (lógica pura)
│   ├── riot.py, lcu.py    API de Riot con su limitador y cliente del LoL
│   ├── cache.py, ...      SQLite, configuración, Data Dragon
│   ├── overlay.py, grabacion.py, clips.py   Windows: overlay, grabación y recortes
│   ├── grabaciones.py     tus partidas grabadas: lista, tope de espacio y lo que necesita el reproductor
│   ├── actualizador.py, firma.py   instalarse, actualizarse y comprobar la firma
│   ├── servidor.py        canal de control en 127.0.0.1 (otra copia, el instalador)
│   ├── demo/              modo demo: AppDemo y la partida de ejemplo en JSON
│   ├── nativa/            interfaz con Qt Quick: vistas.py (lo que se escribe), puente.py, ventanas.py, marco.py y qml/
│   └── recursos/          el icono y los emblemas de rango
├── tests/                 unittest, con datos anonimizados en tests/datos
├── herramientas/          publicar, firmar, anonimizar, medir cuánto acierta la tabla, simular una partida, las imágenes del README, el logo...
├── empaquetado/           entrada de PyInstaller y LEEME.md, la guía de instalación para jugadores
├── docs/                  ARQUITECTURA.md, PLAN-3.0.md, REPASO-2026-12.md e imágenes
└── pyproject.toml         paquete, ruff, mypy y coverage
```

## Desarrollo

```powershell
py -3.14 -m venv .venv
.venv\Scripts\activate
py -m pip install -e ".[dev]"

py -m deepprep                                    # la app de verdad: necesita el cliente del LoL y una clave de Riot
py -m deepprep.nativa                             # la interfaz con la demo, para diseñar (--vista, --escena, --rol MIDDLE)
py -m deepprep.nativa --captura panel.png         # foto de la ventana sin enseñarla (con --overlay, la del overlay)

ruff check .
ruff format --check .
mypy
py -X utf8 -m unittest discover -s tests -t .
coverage run -m unittest discover -s tests -t .
coverage report

py herramientas/publicar.py 3.0.1 "Qué cambia"    # pasa lo mismo que la CI, empaqueta, firma y publica en GitHub Releases
```

La clave de Riot se pega en el panel la primera vez (se pide gratis en [developer.riotgames.com](https://developer.riotgames.com/)) y se guarda en `clave.txt`, en la carpeta de datos, fuera del repositorio. Para instalar la app como jugador, sin el código, está [empaquetado/LEEME.md](empaquetado/LEEME.md).

## Privacidad

- **Datos de prueba anonimizados.** Las pruebas, las maquetas y la demo salen de partidas reales. Antes de entrar en el repositorio, [`herramientas/anonimizar.py`](herramientas/anonimizar.py) cambia Riot ID, PUUID e id de invocador, de cuenta y de partida por valores inventados (`Driftmark#DEMO`, `puuid-demo-01`...), siempre los mismos para el mismo jugador, para que la partida, su línea de tiempo, el panel y la revisión sigan cuadrando.
- **Todo se queda en tu PC.** Configuración, clave, bases de datos y registros van en `%LOCALAPPDATA%\DeepPrep`, y las grabaciones en `Vídeos\LoL-coach`. No hay telemetría. Las únicas conexiones de salida son la API de Riot, Data Dragon, Meraki (roles por campeón) y GitHub (actualizaciones).
- **Cada usuario usa su propia clave de Riot.** No es un producto comercial ni hay un servidor del autor: cada uno recoge sus datos con su clave personal, que no se comparte.

## Historia

Empezó como **Porofesor**, una app que el autor hizo para uso propio y de unos amigos. La 1.0.0 (14 de octubre de 2026) traía el panel de partida, los duelos de Master+, las revisiones, la grabación y el actualizador; la 1.0.1 (29 de octubre) rehízo la interfaz y añadió tu pool en la selección de campeón, el mapa del jungla rival y los clips de cada muerte, y la 1.0.2 (el mismo día) arregló el actualizador. Para publicar el código pasó a llamarse **Deep Prep** (2.0.0, 6 de noviembre de 2026) y se rehízo por dentro sin cambiar lo que ve el jugador: de 99 pruebas a 208, tipos, registro con `logging`, el panel en módulos, CI y el modo demo. Las copias de Porofesor se actualizan solas a Deep Prep y se llevan sus datos. La 2.1.0 cambia el panel web por una interfaz nativa con Qt Quick, con menos de la mitad de memoria, y deja de ser solo para junglas: tu rol, tu rival de línea y en qué modos de juego sale el panel. La 2.2.0 trae el reproductor de las partidas grabadas y un tope de espacio que ya no se puede quitar. La 3.0.0 pasa de mirar cada partida por separado a comparar los dos lados del mapa antes de empezar y a enseñar qué se repite en tus partidas. El detalle, en el [CHANGELOG](CHANGELOG.md).

Hecho por Samuel Martínez Durán ([Samuelmartinezduran](https://github.com/Samuelmartinezduran) en GitHub).

## Licencia

El código es [MIT](LICENSE). Las fuentes de la interfaz (Space Grotesk e IBM Plex Mono) van con su licencia, la [SIL Open Font License](deepprep/nativa/fuentes/OFL.txt).

---

Deep Prep isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

Las versiones publicadas incluyen [FFmpeg](https://ffmpeg.org/) (licencia GPL v3; build «essentials» de [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)) para grabar la pantalla. Su licencia va en `ffmpeg/LICENSE` dentro del zip y su código fuente está en [ffmpeg.org](https://ffmpeg.org/download.html#get-sources). Este repositorio no lo incluye: `herramientas/publicar.py` lo añade al empaquetar.
