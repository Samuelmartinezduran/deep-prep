# Registro de cambios

Los cambios importantes de cada versión. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones, [versionado semántico](https://semver.org/lang/es/). Hasta la 1.0.2 la app se llamaba Porofesor.

## [Sin publicar]

## [3.0.0] - 2026-12-30

El plan de esta versión está en [docs/PLAN-3.0.md](docs/PLAN-3.0.md).

### Añadido

- Al abrirla por primera vez, la app dice solo lo siguiente que hay que hacer: poner la clave, revisar la conexión, corregir la cuenta o abrir el cliente. La clave se puede cambiar en Ajustes sin esperar a que caduque.
- Guía de instalación para jugadores en el README y, en LEEME, qué hacer si algo no va.
- El recolector guarda los primeros minutos de cada partida de Master+: el oro de las cinco líneas, cuándo sube de nivel cada jungla, por dónde va y las kills. Son la base para saber qué lado del mapa conviene. Se quedan 20 días, unos 240 MB.
- El cálculo de los dos lados del mapa (`deepprep/lados.py`): con los diez campeones, qué línea irá por delante, qué jungla llega antes a nivel 4 y dónde estará su jungla al 3:00. `herramientas/validar_lados.py` mide cuánto acierta con partidas que no ha visto. Quién gana si chocan los dos junglas se calcula y se mide, pero no sale: acierta lo mismo que una moneda (1 266 de 2 503).
- «¿Top o bot?», la tabla de los dos lados, si juegas jungla: arriba en la pantalla de carga y en el overlay, donde ocupa el sitio del duelo (que sigue en el panel). Da cifras de los dos lados, nunca cuál elegir, y en gris las que no son una diferencia clara. Se calcula antes de empezar y no cambia durante la partida. Hasta tener 2 000 partidas de Master+ dice cuántas lleva, y nada va en color si de algún campeón hay menos de 30. Dónde estará su jungla al 3:00 sale de cómo se juega en tu región, y la tabla dice qué parte de las partidas es de ella cuando son menos de la mitad.
- En la revisión, esa tabla frente a lo que pasó: por dónde empezaste y dónde estabas al 3:00, qué línea acabó por delante, quién llegó antes a nivel 4 y dónde estaba el rival. Solo en las partidas que se jugaron con la tabla.
- «Tu progreso», en Revisiones: por posición, qué se repite en tus clasificatorias frente a tu rival de cada partida (centinelas de control, CS, muertes, primer dragón…), cómo ha ido cambiando y si las 20 últimas son distintas de verdad. Algo solo sale si pasa en las partidas antiguas y en las recientes, ganando y perdiendo; lo demás se dice que no se sostiene. También dice si mueres antes de los objetivos rivales más de lo que tocaría por azar.
- Un objetivo cada vez: eliges uno de los que tienes en contra y la app cuenta en cuántas partidas lo cumples desde entonces, y en cuántas antes. No sale ninguno que ya cumplas de media.
- La pestaña Campeones: tu pool con todos los rivales de cada campeón, sin esperar a la selección. De cada rival, cuánto se le gana en Master+, el oro de más al 10, cómo te va a ti y cuántas veces te ha tocado; al pulsarlo sale el duelo entero. Los duelos se cuentan solos una vez al día, cuando no estás en partida.
- Pantalla de inicio: sin partida, la app abre con tu última partida, tu objetivo, las recientes y tus campeones, y cada cosa lleva a su pestaña. Recién instalada, sin partidas tuyas todavía, sigue saliendo la explicación.
- El aviso de Riot Games (la app no es suya ni la respalda), siempre a la vista en Ajustes, con su texto oficial.
- Filtros en Revisiones por resultado, posición, cola y campeón. Valen para la lista y para el mapa de muertes.

### Seguridad

- Las actualizaciones van firmadas. La app solo instala una versión si la ha firmado el autor con una clave que no está en GitHub, y la firma incluye el número de versión, así que tampoco vale un zip viejo publicado como nuevo. Hasta ahora solo comprobaba que la descarga llegara entera. El aviso de Windows la primera vez que se abre sigue saliendo: eso lo quita una firma de pago.

### Cambiado

- Instalar una versión ya no copia los archivos encima de la anterior: se prepara entera en una carpeta aparte y se cambia una por otra. Antes del cambio se comprueba archivo a archivo, por si el antivirus se ha llevado alguno, y si la nueva no llega a arrancar vuelve sola la que había, sin reintentarlo hasta el día siguiente.
- Aspecto nuevo, «El corte». La cabecera de la partida es tu campeón contra tu rival directo, uno a cada lado de una diagonal, y esa misma inclinación la llevan las barras de «¿Top o bot?» (hechas de marcas, con el 50 % señalado), las de victorias y tu objetivo, con una pieza por partida. La última partida, la pestaña Campeones y las revisiones llevan el arte del campeón cortado igual. Los apartados ya no van en cajas: una línea y un título más grande. Tus notas van lo primero y la letra de máquina queda para las cifras. El overlay sigue sobrio, en sus cajas, para que se lea encima del juego.
- El overlay nombra primero al campeón y luego al jugador, y lo destacado va delante y con la letra más grande.
- El mismo color significa lo mismo en todas partes: en un duelo de Master+, verde o rojo solo si la diferencia es clara para esas partidas. Las barras de victorias enseñan lo que se apartan del 50%, y las partidas se cuentan siempre como «9V 6D».
- La revisión empieza con una frase: desde cuándo mandó un equipo en oro y cuántas de tus muertes fueron justo antes de un objetivo rival, y el gráfico marca ese minuto con una línea violeta. El mapa de los primeros minutos ya no une los puntos con líneas, que cruzaban muros, y separa los que coinciden.
- Ya jugando, tampoco llevan verde ni rojo las etiquetas, las victorias y las rachas de los diez jugadores, ni en el panel ni en el overlay. Antes de empezar y al acabar, sí.
- Las consultas a Riot solo salen en la barra lateral cuando se acercan al tope.
- Las partidas de Master+ lo son de verdad: en todas jugó alguien de las listas de Maestro, Gran Maestro o Challenger. Antes el recolector acababa siguiendo a jugadores de fuera de ellas. Lo ya guardado no se borra, pero no cuenta hasta que se comprueba, así que al principio algunos duelos tendrán menos partidas.
- El plan ya no dice adónde irá el primer gank del jungla rival, ni la revisión si se cumplió: medido, no acierta más que el azar. Lo que hizo en sus partidas sigue en su tarjeta.
- En partida, la app gasta unas cuatro veces menos procesador y ya no lee la base de duelos, que antes contaba entera cada 30 segundos. El recolector de otras regiones espera mientras juegas, y las ventanas solo se rehacen cuando cambia algo que enseñan.
- Durante la partida, la pestaña Campeones se cierra y vuelve al acabar, y en Revisiones no hay nada en verde ni en rojo.
- El minuto del primer gank del jungla rival dice que es la mediana de todos, y las peleas de tu duelo, cuántas son.
- Todo lo que se pulsa se alcanza con el tabulador.
- El overlay es 60 píxeles más alto, para que quepan las seis tarjetas del jungla rival junto a la tabla.

### Corregido

- Si el cliente del LoL se cerraba o tardaba en contestar a media partida, o al reconectarte, la app creía que no estabas jugando y volvía a enseñar el plan y los duelos. Ahora sigue en modo partida hasta que acaba, y tampoco se actualiza mientras tanto.
- La revisión de una partida se perdía al cerrar la app nada más acabar, al buscar a otro jugador mientras jugabas o si caducaba la clave. Ahora queda pendiente y se termina después.
- Al abrir la app sin red no reconocía tus cuentas, y la limpieza podía borrar partidas antiguas de la que no estuviera abierta en el cliente.
- Una clave de Riot de otra aplicación borraba todas las revisiones y el objetivo.
- Los LP no salían en la revisión si la partida siguiente empezaba enseguida.
- Una clave recién pegada se daba por caducada a los 20 segundos, aunque Riot tarda un par de minutos en activarla.
- Sin conexión, la app no decía nada o enseñaba un error técnico, y una cuenta mal escrita se guardaba sin avisar de que no existe.
- Recién instalada, Ajustes no dejaba guardar nada hasta tener una cuenta. Y con el aviso de la clave a la vista, la ventana cortaba por abajo el aviso de Riot Games.
- Un corte de red en la pantalla de carga dejaba jugadores sin datos toda la partida. Ahora se vuelven a pedir.
- El overlay enseñaba la partida anterior mientras cargaba la nueva, no se podía encender si la app había arrancado con él apagado y no se enteraba de un cambio del modo de ventana.
- El overlay y la ventana no cabían en pantallas pequeñas o con mucha escala, se cortaba la última línea de las notas y, en modos con más de cinco por equipo, faltaban jugadores.
- Los nombres largos pisaban el porcentaje del duelo.
- Quitar una cuenta en Ajustes no valía hasta reiniciar, y la app podía tardar en cerrarse si tenía algo pedido a Riot.

## [2.3.0] - 2026-12-29

### Añadido

- Los primeros minutos en cada revisión: dónde estabais tú y el jungla rival del minuto 1 al 8, en el mapa y en una lista; al pasar el ratón por un minuto se ve solo ese. Riot da una posición por minuto, así que las líneas unen puntos, no son el camino exacto. Las revisiones que ya tenías se completan solas, en segundo plano.
- Cada muerte lleva una miniatura: el momento de la muerte, sacado de su clip, o el trozo de mapa donde fue si no hay clip.
- El arte de tu campeón en la cabecera de la revisión.
- `herramientas/presentacion.py` rehace el GIF, las capturas del README y la imagen social desde la demo.

### Corregido

- La letra de la app no era la suya: Windows registraba Space Grotesk con otro nombre y desde la 2.1.0 se veía Tahoma en su lugar.
- La interfaz se podía quedar colgada si una imagen terminaba de cargar justo cuando otra se entregaba.
- Al actualizar, los archivos de `_internal` que la versión nueva ya no usa se quedaban en la carpeta de instalación. Ahora se borran.
- `python -m unittest`, sin más, usaba las carpetas de verdad en vez de las temporales, y una prueba de la demo fallaba.

## [2.2.1] - 2026-12-24

Un repaso a fondo del código: fallos de lógica y de hilos, seguridad, rendimiento de las bases de datos y pruebas. Lo que se arregló, con sus commits, lo que queda y lo que había que decidir está en [docs/REPASO-2026-12.md](docs/REPASO-2026-12.md).

### Corregido

- Los interruptores de Ajustes (grabar, overlay, arrancar con Windows y los modos) no se guardaban hasta pulsar «Guardar cambios», y al volver a la pestaña se veían como los habías dejado aunque el ajuste siguiera igual: apagabas la grabación y seguía grabando. Ahora se guardan al momento y enseñan siempre el valor de verdad.
- El recolector marcaba como «vista y sin interés» una partida que solo había dejado a medias porque el panel necesitaba la cuota: no se volvía a pedir nunca. Con tus partidas, esa línea de tiempo dejaba de contar para siempre en tus números del duelo.
- El modo de la partida (carga o juego) lo ponían al día el vigía y el overlay desde dos hilos sin cerrojo: la vista de carga, con el plan y el duelo, podía volver un instante con la partida empezada.
- Con la versión nueva descargada y la ventana a la vista días seguidos, cada 6 horas se volvía a bajar entera (unos 70 MB) y se descomprimía encima, a la vez que «Actualizar ahora» podía estar abriéndola. Y si Windows no dejaba abrirla (el antivirus), el aviso se quedaba en «Instalando» y no se volvía a intentar.
- Sin ventanas (`--sin-ventana`, o si Qt no arranca), la app no se cerraba cuando se lo pedía el instalador.
- Un campeón que sale con un parche nuevo era «Campeón N», sin retrato, hasta cerrar y abrir la app: los datos de Data Dragon solo se cargaban al arrancar, y la app está días abierta. Ahora se miran cada hora.
- Una imagen de Data Dragon cortada a medias al guardarla se quedaba rota en la caché para siempre.
- Una respuesta de Riot que no es JSON (a medias, o la página de error de Cloudflare) o un `Retry-After` con fecha rompían la revisión de la partida en vez de reintentarse.
- Si ffmpeg se cortaba nada más arrancar (la captura de pantalla no va en ese PC), se relanzaba hasta 199 veces, cada pocos segundos, durante toda la partida. Ahora, tras 5 cortes seguidos, esa partida no se graba y se dice en el registro.
- Con un tope de grabaciones `NaN` en `config.json` (escrito a mano) se borraba el vídeo de todas las partidas viejas; con `Infinity`, ninguno. En Ajustes, «inf» o «1e400» salían como un fallo en vez de «no vale».
- Duelos: una compra deshecha en la tienda contaba como el primer objeto completo, y la tabla «Tú y tu referencia» escribía «-0» y «+0» con el guion en vez del signo menos.
- El gráfico de oro decía «+0k» o «−0k» con diferencias de menos de 50 de oro, y «Ya jugaste con X hoy» salía también con partidas de anoche (ahora, «en las últimas 24 h»).
- Una clave de Riot pegada con un espacio o un salto de línea en medio se guardaba y luego fallaba como si no hubiera conexión.

### Cambiado

- `cache.db` deja de crecer sin tope: una vez al día, con el cliente quieto, se quitan las partidas de otros jugadores de hace más de 90 días y lo que caduca en horas (ligas, maestrías). Las tuyas se quedan siempre. La primera vez devuelve el espacio a Windows.
- El archivo `-wal` de las dos bases se queda en 32 MB como mucho después de cada checkpoint (había uno de 90 MB).
- Compararte con una referencia, con tu perfil o con Challenger/Gran Maestro va por el índice de jugador: de 0,7 s a nada con una base de duelos de 600 MB.
- El canal de control rechaza un POST de más de 16 KB, o con un tamaño negativo, sin leerlo.
- Los nombres de los jugadores, tu cuenta, tus notas y los errores se enseñan como texto plano: un texto con etiquetas HTML ya no se pinta como HTML.
- Las pruebas ya no escriben `config.json` en la carpeta del proyecto. Pasan de 323 a 412, la cobertura del 78,1 % al 86,5 % y el mínimo de la CI, del 70 % al 80 %.

### Quitado

- Código que nada usaba: `overlay.VentanaWin32` (los estilos del overlay de la 2.0), `BaseDuelos.cuantos`, `puente.precargar` y `vistas.escena_actual`.

## [2.2.0] - 2026-12-05

Tus partidas grabadas se ven dentro de la app, enteras y en el reloj de la partida, y las grabaciones tienen tope de verdad.

### Añadido

- Pestaña **Grabaciones**: las partidas con el vídeo entero, la más nueva arriba, con el resultado, el campeón, el KDA, cuándo se jugó, cuánto dura el vídeo y cuánto ocupa. Arriba, lo que ocupan todas frente al tope. En cada una: verla, abrir su carpeta o borrar su vídeo (con un segundo clic para confirmar; la revisión y los clips se quedan). El nombre lleva a su revisión.
- **Reproductor** dentro de la app (Qt Multimedia, con Media Foundation de Windows). Enseña la partida entera como un solo vídeo, aunque se grabe en trozos de 5 minutos y en varias series si ffmpeg se relanzó a media partida (el hueco entre series se salta). Los tiempos van en el reloj de la partida, el mismo de la revisión, con la pantalla de carga en negativo. En la barra de tiempo están tus muertes (arriba) y los objetivos (abajo), y se salta de una muerte a otra. Pausa, ±10 s, 0,5×, 1× y 2×, y teclado: espacio, ← → (5 s; con Mayús, 30 s) y Esc. Si la ventana se esconde, el vídeo se para.
- En la revisión, «Ver la partida» y, en cada muerte, «Ver»: el reproductor empieza 15 s antes de morir. Sin el vídeo entero queda el clip, como antes.
- Ajustes > Grabación dice cuánto ocupan ahora las grabaciones y cuántas tienen el vídeo entero.
- Cada revisión guarda dónde cae el 0:00 de la partida en cada serie del vídeo (`desfase`). En las de antes se saca, exacto, de dónde cae una de tus muertes en el vídeo.

### Cambiado

- El tope de espacio de las grabaciones ya no se puede quitar: va de 5 GB en adelante (de fábrica, 50). Hasta ahora 0 era «sin límite», y con 2-3 GB por partida las grabaciones llenaban el disco; quien lo tenga en 0 pasa a 50.
- Al pasar del tope, las partidas más viejas pierden primero el vídeo entero: su revisión y los clips de tus muertes, unos megas, se quedan. Solo si con eso no basta se borran carpetas enteras. Nunca la que se está grabando ni la anterior, que puede estar esperando a sus clips.
- «Las más viejas» se ordenan por el nombre de la carpeta (`AAAA-MM-DD_partidaN`) y no por su fecha, que cambia al borrar algo dentro.
- La descarga crece 1 MB (73 MB) y la instalación, 5 MB. De los complementos de Qt (PySide6-Addons) solo va Qt Multimedia con su plugin de Windows; el resto, y el FFmpeg de Qt (unos 20 MB), se quita al empaquetar (`publicar.py`, `quitar_complementos`).

## [2.1.2] - 2026-11-28

### Añadido

- **Clasificatorias de 5** (cola 710, `RANKED_PREMADE_5x5`): reconocida como modo completo de la Grieta (encendido de fábrica en *Ajustes > Modos de juego*), con selección, panel completo, overlay, grabación, revisión, LP ganados/perdidos y rango de 5v5 al lado del de solo/dúo.

### Arreglado

- La base de duelos (`duelos.db`) ya no crece sin parar. Guardaba los diez duelos de cada partida de Master+, y para siempre: unos 95 MB al día, y nueve de cada diez registros no los leía nada. Ahora guarda los de tu pool, los tuyos y los de tus referencias, y cada 6 horas quita los de partidas de hace más de 45 días (los tuyos se quedan). La primera vez reduce lo que ya había y devuelve el espacio a Windows: una base de 3,2 GB se queda en 478 MB en unos 20 s, con la app quieta (fuera de cola, selección y partida).
- Los duelos de Master+ son de verdad de los últimos 45 días: hasta ahora ese límite solo se miraba al recogerlos, y los de parches viejos seguían contando.
- De tus partidas solo se guarda tu duelo. Los de los otros nueve jugadores, que no son de Master+, se mezclaban con los de Master+.

## [2.1.1] - 2026-11-18

### Añadido

- «Actualizar ahora» en el aviso de versión nueva: la instala en el momento y la app se vuelve a abrir a la vista en unos segundos. Si estás en cola, en la selección, en partida o con la grabación o la revisión a medias, dice por qué no puede y la deja para después. Sin pulsarlo, todo sigue como antes: se instala sola cuando cierras la ventana, fuera de partida. Con la ventana estrecha, el aviso entero hace de botón. Llega a partir de esta versión: las que ya tienes instaladas se actualizan solas como siempre.

## [2.1.0] - 2026-11-15

La interfaz deja de ser una página web dentro de Edge (WebView2): ahora es nativa, con Qt Quick, y la dibuja la gráfica. Y deja de ser solo para junglas: tu rol se elige (y se cambia en cada partida), si no juegas jungla el panel enseña a tu rival de línea, y en Ajustes se elige en qué modos de juego sale.

### Cambiado

- Interfaz nativa con Qt Quick (PySide6) en `deepprep/nativa`. Se ve igual que el panel web (mismos colores, letras y medidas) y dice lo mismo: las vistas pasan de `web/js` a `nativa/vistas.py`, en Python y con pruebas, y el QML solo coloca.
- Gasta menos de la mitad de memoria. Medida en la demo: unos 125 MB, frente a 283 MB del panel web, que eran Python más seis procesos de Edge.
- La descarga crece 18 MB (de 54 a 72), porque Qt va dentro del paquete. Lo que la interfaz no usa de Qt se quita al empaquetar (`publicar.py`, `recortar_qt`).
- La barra de arriba de la ventana es la de la app: se arrastra desde ella, con doble clic se maximiza y la ✕ se pone roja como en Windows. Windows sigue haciendo lo suyo: encajarla arrastrándola a un borde, Win+flechas, la sombra, las esquinas redondeadas y, en Windows 11, el menú de distribuciones al dejar el ratón sobre maximizar.
- El overlay es una ventana de Qt: sin foco, transparente al ratón y siempre encima, con la opacidad de Qt. Cuándo sale lo sigue decidiendo `overlay.Controlador`, con las mismas normas de Riot.
- Las imágenes de Data Dragon se bajan en paralelo: con la caché vacía, la ventana se rellena antes.
- La revisión y la grabación son solo para los modos de la Grieta con posiciones (clasificatorias, normales y Clash): una partida de URF o personalizada en la Grieta ya no se graba.
- El servidor local queda como canal de control: `/api/mostrar` (otra copia pide que se enseñe la ventana), `/api/salir` (el instalador) y `/api/estado`, solo para leer. Lo demás de su API era del panel web.
- Las imágenes de Data Dragon las baja y las guarda `ddragon.imagen`, y el icono y los emblemas de rango pasan a `deepprep/recursos`.
- Las cachés de Qt (el QML compilado y lo preparado para la gráfica) van en la carpeta de datos, en `qt\`, y no en una carpeta aparte de Qt.

### Añadido

- Tu rol. En Ajustes eliges tu rol principal (sin elegir, el que más juegas en tus clasificatorias). En cada partida manda la posición que te toque en la selección y, si la cola no la da (a ciegas, Swiftplay), tu rol principal; ya en partida, los hechizos lo corrigen (con Aplastar, jungla). En la selección y en el panel, «Tu rol» la cambia para esa partida, y la app reparte otra vez las posiciones.
- Tu rival de línea, cuando no juegas jungla: de sus partidas recientes en esa posición, con su campeón, la fase de líneas, su oro y su CS al minuto 10 frente a su rival, qué pasa si se adelanta, sus muertes antes del 10 y cuánto se mueve a otras líneas antes del 14:00. Sale en el panel y, en la pantalla de carga, en el overlay; ya jugando, en neutro, como el perfil del jungla. Se piden hasta 6 líneas de tiempo suyas (`lineas_rival_linea`).
- De línea, el plan cuenta cómo llega tu rival al 10, si el primer gank del jungla rival suele ir a tu línea y por dónde empieza. Si el plan lo dijo (300 de oro o más, por delante o por detrás), la revisión comprueba cómo llegó contra ti.
- En Revisiones, las muertes de la partida que estás viendo salen en violeta en el mapa «Dónde mueres», más grandes y por encima; las demás se atenúan.
- Modos de juego en Ajustes: clasificatoria solo/dúo, flexible, normales (con partida rápida y Swiftplay), Clash, ARAM (con ARAM: Caos y el Clash de ARAM), Arena y otros modos. En los apagados no salen el panel ni el overlay y no se graba; buscar a mano la partida de alguien funciona igual. De fábrica, todos menos Arena y otros modos.
- Fuera de la Grieta (ARAM, Arena y el resto) el panel enseña lo básico de cada jugador: su rango y su maestría con el campeón, con sus etiquetas (Main, Primera vez, Poco rodado...). No se pide el historial de nadie: unas 20 consultas a Riot en vez de unas 270.
- Al pulsar el nombre de un jugador en la tabla de equipos se copia su Riot ID (`Nombre#TAG`), para buscarlo en op.gg o donde sea.
- Los avisos de Qt (un error en una pieza de la interfaz, un archivo que falta) van a `deepprep.log`.

- Gráfico de la partida en cada revisión: la diferencia de oro entre los equipos minuto a minuto (azul si va por delante tu equipo, rojo si el rival), con los objetivos encima y tus muertes debajo. Al pasar el ratón sale el detalle de ese minuto. Sustituye a la línea de tiempo de puntos.
- Cada revisión guarda esa diferencia (`dif_oro`). Las de antes la completan una vez en segundo plano con su línea de tiempo, como ya se hizo con el mapa de muertes.
- `py -m deepprep.nativa` abre la interfaz con la demo, para diseñar: capturas sin enseñar la ventana, la memoria que gasta, el detalle de un minuto del gráfico y la partida en otra posición (`--rol MIDDLE`). En la demo, «Tu rol» también funciona: cambia tu posición en la tabla y saca un rival de línea de ejemplo.

### Quitado

- El panel web: HTML, CSS y 19 módulos de JavaScript, la ventana de WebView2 con `pywebview` y sus 95 pruebas con `node --test` (y el trabajo de Node de la CI). También `--web`, la demo en el navegador (`--demo --sin-ventana`), `herramientas/maqueta.py` y `herramientas/captura.py`: para diseñar está `py -m deepprep.nativa`. Si Qt no arranca, la app ya no abre el panel en el navegador: lo apunta en el registro y sigue sin ventanas, grabando y recogiendo duelos.

### Corregido

- En ARAM el panel enseñaba cosas de la Grieta: el jungla rival, «Dónde va a haber errores», tu duelo y un plan, con posiciones repartidas a los diez jugadores. Además, la forma de cada jugador salía de sus partidas de la Grieta.
- Si no jugabas jungla, el plan de la pantalla de carga era el del jungla (dónde gankear). Ahora es el de tu línea.

## [2.0.0] - 2026-11-06

Porofesor pasa a llamarse Deep Prep y se rehace por dentro para publicar el código. Lo que ve el jugador no cambia, salvo los arreglos de abajo.

### Cambiado

- El proyecto se llama Deep Prep: paquete `deepprep` (`py -m deepprep`), `DeepPrep.exe`, programa en `%LOCALAPPDATA%\Programs\DeepPrep`, datos en `%LOCALAPPDATA%\DeepPrep` y acceso directo **Deep Prep**. Las actualizaciones llegan de `Samuelmartinezduran/deep-prep`.
- Las copias de Porofesor 1.0.x pasan solas: una versión puente, publicada donde ellas buscan actualizaciones, lleva un `Porofesor.exe` que es una copia de `DeepPrep.exe`. La 2.0.0 se instala en la carpeta nueva, cambia los accesos directos, borra el programa viejo si no corre nada desde él y, antes de abrir bases o registros, muda los datos (clave, ajustes, notas y revisiones).
- El panel web pasa de un `app.js` de 960 líneas a módulos ES en `deepprep/web/js`, sin paso de compilación ni dependencias de npm.
- La clase `App` (unas 1 000 líneas) se parte en piezas que recibe ya hechas: `cuentas`, `partidas`, `comparador`, `ajustes`, `revisiones`, `seleccion` y `vigia`. Ninguna función pasa de 50 líneas, el código repetido va a `almacen.py`, `sistema.py` y `constantes.py`, y ningún módulo toca lo privado de otro. Lo que sale no cambia: lo fijan las pruebas de caracterización.
- El registro usa `logging`: un logger por módulo y la fecha, la hora, el nivel y el módulo en cada línea de `deepprep.log`.
- Todo el código de la app lleva tipos y mypy lo revisa en modo estricto. `tipos.py` nombra los datos que van de un módulo a otro: alias con nombre para el JSON de Riot y `TypedDict` para lo pequeño y fijo.

### Añadido

- Modo demo: `py -m deepprep --demo` (o `DeepPrep.exe --demo`) abre la app con una partida de ejemplo y una barra para cambiar de escena, sin el LoL ni clave de Riot. Lo que se guarda va a una carpeta temporal que se borra al salir. Admite `--sin-ventana`, `--puerto` y `--escena`. `herramientas/maqueta.py` pasa a ser la demo con opciones para diseñar.
- Licencia MIT (`LICENSE`, y `LICENSE.txt` en el zip). La de las fuentes del panel, la SIL Open Font License, va en `deepprep/web/fuentes/OFL.txt`.
- `pyproject.toml` con las herramientas de desarrollo: ruff, mypy, coverage con un mínimo del 70 %, `.editorconfig` y `.gitattributes`.
- CI en GitHub Actions: formato, lint, tipos y pruebas con cobertura en Windows con Python 3.14, y las pruebas del panel con Node 24.
- Pruebas de caracterización (12) antes de reordenar el código, y pruebas del panel con `node --test`.
- `herramientas/publicar.py` pasa lo mismo que la CI antes de publicar: formato, lint, tipos, pruebas con cobertura y `node --test`.
- Datos de las pruebas, las maquetas y la demo anonimizados con `herramientas/anonimizar.py`: los Riot ID, los PUUID y los id de invocador, de cuenta y de partida son inventados.
- README, este registro y `docs/ARQUITECTURA.md`.

### Corregido

- `config.json` y `clave.txt` se escriben de golpe (temporal, `fsync` y `os.replace`). Antes, una escritura a medias se leía como «sin configuración» y el siguiente guardado pisaba tus cuentas. Ahora uno roto se aparta y se recupera de la última copia buena, y uno que Windows tiene ocupado un momento (el antivirus) ya no cuenta como roto.
- Los clips y el «dónde en el vídeo» de las muertes valen para todas las series de la grabación: si ffmpeg se relanzaba a media partida, las muertes de después se quedaban sin clip o apuntaban a otro trozo. El recorte de dos trozos ya no falla con un apóstrofo en la ruta (`C:\Users\O'Neill`).
- La caché en memoria crecía sin parar con la app siempre en marcha. Ahora guarda las últimas 2 000 partidas y 300 líneas de tiempo, unos 55 MB como mucho.
- Los cerrojos de la grabación y del recolector se cierran siempre, también cuando ya había otro proceso con el cerrojo.
- Los errores de red y HTTP se ven en el panel. Antes el botón se quedaba igual sin conexión y un 4xx o 5xx se leía como una respuesta buena.
- Sin red, los retratos de campeón que no llegan dejan su hueco en lugar del icono de imagen rota.
- La vista de la pantalla de carga se quitaba a los pocos segundos, con la carga aún en pantalla, y Ctrl+Tab ya enseñaba la de partida con el reloj en 0:00. La API del juego contesta en la carga con el reloj parado, y bastaba con que contestara para dar la partida por empezada. Ahora tiene que moverse el reloj, y en la carga se mira cinco veces por segundo, así que la vista de carga se va en cuanto se puede jugar (antes tardaba hasta 1,25 s). Además, una vez empezada, la partida ya no vuelve a la vista de carga si el reloj no contesta un momento: antes, ese fallo podía sacar en partida el plan y el duelo. Pasaba desde la 1.0.0.
- El overlay se quedaba encima de todo con Alt+Tab: la vista de carga tapaba la ventana a la que cambiabas, y Ctrl+Tab en el navegador lo sacaba con el juego detrás. Ahora solo se ve con el juego delante.
- Una respuesta de Riot cortada a medias (`IncompleteRead`, o un gzip sin acabar) se reintenta como cualquier fallo de red. Antes no se reintentaba: el recolector paraba un minuto y, si pasaba al bajar la partida recién acabada, esa revisión se perdía. Salió en la partida de prueba de la 2.0.0.

### Seguridad

- El tooltip volvía a meter como HTML un texto ya escapado, así que un nombre con `<img onerror=...>` se ejecutaba al pasar el ratón. Ahora el contenido va como JSON y se pinta con `textContent`; las pruebas del panel comprueban que no se vuelva a usar `innerHTML`.

## [1.0.2] - 2026-10-29

### Corregido

- Las actualizaciones ya no cierran la app delante de ti: solo se instalan con la ventana escondida y fuera de partida.
- Tras instalarse, la versión nueva se abre a la vista si alguien acababa de abrir la vieja; con el PC recién encendido, escondida.
- Abrir el `.exe` de un zip viejo ya no instala encima una versión anterior: abre la que ya está instalada.
- La instalación copia encima en lugar de borrar antes y, si falla, lo apunta en el registro y vuelve a abrir la versión que había.

## [1.0.1] - 2026-10-29

### Añadido

- Selección de campeón: tu pool contra el rival de tu posición, con el porcentaje de victorias en Master+ y tus partidas.
- Mapa de dónde suele estar el jungla rival entre el 2:00 y el 6:00, girado al lado del mapa que le toca. Solo antes de jugar: en partida se quita.
- Revisión: línea de tiempo de objetivos y muertes, un clip de cada muerte sacado de la grabación y los LP ganados o perdidos. En Revisiones, un mapa de dónde mueres y el resumen del día.
- Aviso de versión nueva y, al abrirla, sus novedades hasta pulsar «Entendido».

### Cambiado

- Interfaz rehecha: barra lateral con navegación, estado y cuota de Riot; tablas de equipos con columnas rotuladas, y ajustes por grupos. Superficies planas, un solo acento (violeta, `#8b7cf6`) y el color siempre con una cifra o una palabra al lado. Logo nuevo.

### Corregido

- Guardar los ajustes fallaba si había jugadores de referencia por campeón.
- Los nombres que se escriben de derecha a izquierda ya no desordenan las líneas.

## [1.0.0] - 2026-10-14

Primera versión, como Porofesor.

### Añadido

- Panel de la partida en vivo: los diez jugadores en la pantalla de carga y, ya jugando, encima del juego mientras se mantiene un atajo.
- Duelos de línea medidos en partidas de Master o más.
- Revisión de tu partida al acabar.
- Grabación integrada de cada partida.
- Actualizaciones automáticas desde GitHub Releases: la versión nueva espera a que se cierre la vieja y se instala ella.

[Sin publicar]: https://github.com/Samuelmartinezduran/deep-prep/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v3.0.0
[2.3.0]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.3.0
[2.2.1]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.2.1
[2.2.0]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.2.0
[2.1.2]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.1.2
[2.1.1]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.1.1
[2.1.0]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.1.0
[2.0.0]: https://github.com/Samuelmartinezduran/deep-prep/releases/tag/v2.0.0
