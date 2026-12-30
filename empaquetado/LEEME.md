# Deep Prep

Panel para el League of Legends pensado para jugadores de rango alto, en cualquier rol: antes de cada partida te enseña cómo va cada jugador, cómo juega tu rival de línea, cómo juega el jungla rival (y dónde suele estar en sus primeros minutos) y cómo suele ir tu duelo contra tu rival directo, con datos de partidas de Master o más. En la selección de campeón compara tus campeones contra el rival de tu posición. En partida puedes volver a verlo con **Ctrl+Tab**. Al acabar, graba la partida y te hace una revisión: dónde moriste, por qué, qué se perdió por esa muerte, un clip de cada muerte y los LP que ganaste o perdiste.

## Instalarla

1. Descarga `DeepPrep-x.y.z.zip` de la [última versión](https://github.com/Samuelmartinezduran/deep-prep/releases/latest), descomprímelo entero (clic derecho → **Extraer todo**) y abre `DeepPrep.exe`.
2. Sale una ventana azul: «Windows protegió su PC». Es porque la app no lleva una firma de pago, no porque haya encontrado nada malo. Pulsa **Más información** y luego **Ejecutar de todas formas**.
3. Se instala sola, deja un acceso directo en el escritorio y arranca con Windows en segundo plano. Las actualizaciones también llegan solas: la app avisa cuando hay una versión nueva. Pulsa **Actualizar ahora** en ese aviso para instalarla al momento, o déjalo y se instala sola cuando cierres la ventana, fuera de partida. Al abrirse, te enseña qué ha cambiado. La app solo instala versiones firmadas por su autor.
4. A partir de ahí ábrela siempre con el acceso directo **Deep Prep** del escritorio. La carpeta que descomprimiste ya no hace falta: puedes borrarla.

## ¿Tenías Porofesor?

Es la misma app: hasta la versión 1.0.2 se llamaba Porofesor. No tienes que hacer nada: se actualiza sola a Deep Prep, se lleva tus datos (clave, ajustes, notas y revisiones) a la carpeta nueva y cambia el acceso directo **Porofesor** del escritorio por uno de **Deep Prep**.

## Tu clave de Riot (obligatoria)

La app pide los datos a Riot con **tu propia clave**. Es gratis:

1. Entra en [developer.riotgames.com](https://developer.riotgames.com/) con tu cuenta del LoL. La web está en inglés.
2. Busca **Development API Key**. Si pone que ha caducado (*expired*), renuévala ahí mismo.
3. Copia la clave entera (empieza por `RGAPI-`), pégala arriba en la app y pulsa **Guardar**. Si es nueva, puede tardar un par de minutos en valer.
4. Esa clave caduca cada 24 horas: la app te avisa y pegas otra. Para no renovarla cada día, en la misma web pulsa **Register Product → Personal API Key** y rellénalo; si te piden una descripción, vale esta:

   > Third-party desktop app (Deep Prep, made by Samuel Martínez) that I run only for myself on my own PC. It shows pre-game information about the players in my live game (ranks and champion stats from match history), a post-game review of my own matches, and stats from high-elo matches. The data is only shown to me. APIs: Account-V1, Spectator-V5, League-V4, Match-V5, Champion-Mastery-V4.

   Cuando te la aprueben, pégala en **Ajustes → Tu clave de Riot** y ya no caduca.

**No compartas tu clave con nadie** (ni la pegues en Discord): es personal y Riot la puede anular.

## Tu rol y los modos de juego

En **Ajustes** elige tu rol principal. En cada partida la app usa la posición que te toque en la selección y, si la cola no la da (a ciegas, Swiftplay), tu rol principal. Si juegas otra, cámbiala en la pestaña **Partida** con **Tu rol**.

En **Ajustes → Modos de juego** eliges en qué modos sale el panel. En ARAM, Arena y el resto solo enseña lo básico de cada jugador: su rango y su maestría con el campeón.

## ¿Top o bot?

Si juegas jungla, en la pantalla de carga sale una tabla con los dos lados del mapa: qué línea suele ir por delante y dónde suele estar el rival al 3:00. Son estadísticas de Master+ calculadas antes de empezar: da las cifras de los dos lados y decides tú. En gris, las que no son una diferencia clara. La app necesita reunir antes 2 000 partidas, así que al principio te dirá cuántas lleva; las recoge sola mientras está abierta.

## Tus campeones y tu progreso

En **Campeones** tienes tus campeones contra todos sus rivales, para estudiar cuando quieras. En **Revisiones**, «Tu progreso» compara tus clasificatorias con las de tu rival de posición y enseña solo lo que se repite de verdad. Puedes elegir un objetivo y la app cuenta en cuántas partidas lo cumples.

## Para que salga encima del juego

Pon el LoL en **ventana sin bordes**. En pantalla completa no puede salir. Se cambia dentro de una partida (vale la herramienta de práctica): pulsa Esc y ve a Vídeo → Modo de ventana → Sin bordes. El panel sale solo en la pantalla de carga y, ya jugando, mientras mantienes **Ctrl+Tab** (se cambia en Ajustes). Si cambias a otra ventana con Alt+Tab, se esconde.

## Si algo no va

| Qué pasa | Qué hacer |
|---|---|
| Windows no deja abrirla y no sale **Ejecutar de todas formas** | Es el Control inteligente de aplicaciones de Windows 11, que bloquea apps sin firma y no admite excepciones. En ese PC no se puede usar; no desactives esa protección solo por esto. |
| «Riot no acepta tu clave» | Ha caducado o falta un trozo. Copia una nueva y pégala arriba. |
| «Sin conexión con Riot» | Revisa tu internet. La app lo vuelve a intentar sola. |
| «No encuentro» tu cuenta | En **Ajustes → Tus cuentas**, escríbela como `Nombre#TAG`, igual que en el cliente. |
| Dice «Cliente del LoL cerrado» y lo tienes abierto | Espera un minuto. Si sigue igual, cierra y abre el cliente. |
| Campeones y Revisiones están vacías | Es normal al principio. Campeones necesita 5 clasificatorias con el mismo campeón y posición; las revisiones salen al acabar cada partida en la Grieta. |
| El panel no sale encima del juego | Pon el LoL en ventana sin bordes (arriba tienes cómo). |

## Grabaciones

Cada partida en la Grieta se graba en **Vídeos\LoL-coach** (unos 2-3 GB por partida). Se ven enteras en la pestaña **Grabaciones**, y desde la revisión se abre cada muerte un poco antes de que pase. Al pasar de 50 GB, las partidas más viejas pierden el vídeo entero, pero su revisión y los clips de tus muertes se quedan. En Ajustes puedes cambiar el límite (de 5 GB en adelante), grabar con la gráfica o el procesador, o apagar la grabación.

## ¿Cumple las normas de Riot?

Está diseñada para cumplir las normas de Riot para apps de terceros. La app es una ventana aparte: no toca el juego, no lee su memoria y no intercepta el teclado. Durante la partida solo enseña datos de antes de empezar, como exige Riot a las apps de terceros (las mismas normas que Porofessor, Blitz o Mobalytics).

## Quitarla

En Ajustes desmarca **Siempre en marcha** y pulsa **Cerrar Deep Prep del todo**. Luego borra las carpetas `%LOCALAPPDATA%\Programs\DeepPrep` (el programa) y `%LOCALAPPDATA%\DeepPrep` (tus datos) y el acceso directo del escritorio.

---

Deep Prep isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

Deep Prep es software libre con licencia MIT (`LICENSE.txt`, junto a `DeepPrep.exe`).

Incluye [FFmpeg](https://ffmpeg.org/) (licencia GPL v3; build «essentials» de [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)) para grabar la pantalla. Su licencia va en `ffmpeg/LICENSE` dentro del zip y su código fuente está en [ffmpeg.org](https://ffmpeg.org/download.html#get-sources) y en [github.com/FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg).
