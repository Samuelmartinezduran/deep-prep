# Plan de la 3.0

Hoy Deep Prep prepara y revisa cada partida por separado. La 3.0 responde a la pregunta que se hace un jungla en la pantalla de carga, **¿hacia qué lado voy?**, y después enseña si estás mejorando.

## La tabla de los dos lados

En la pantalla de carga y en el overlay, con las dos opciones siempre a la vista:

| Fila | De dónde sale |
|---|---|
| Tu línea va por delante al 10 | Los campeones de cada línea |
| Quién llega antes | El ritmo de limpieza de los dos campeones y por qué lado empieza el jungla rival |
| Si chocáis, quién gana la pelea | Los campeones de la línea y los dos junglas: 2 contra 2 arriba, 3 contra 3 abajo |
| Tú contra su jungla | Las peleas de Master+ entre los dos, antes y después de tu 6. Son de 2 a 4 jugadores, no solo 1 contra 1 |

Las [normas de Riot](https://developer.riotgames.com/docs/lol) dejan enseñar en un overlay datos estáticos de antes de la partida y destacar decisiones con varias opciones, pero no dictarlas. Por eso la tabla:

- se calcula antes de empezar y no cambia durante la partida;
- da cifras, no órdenes, y siempre las de los dos lados;
- dice «sin diferencia clara» cuando no la hay, y cuántas partidas hay detrás.

## Lo que se ha comprobado antes de empezar

Con unas 3 600 clasificatorias, prediciendo siempre partidas que el cálculo no había visto (29/12/2026):

| Pregunta | Resultado |
|---|---|
| ¿Los campeones dicen qué línea va por delante al 10? | Aciertan el 60 % (±2) |
| ¿Dicen quién gana el choque de junglas en una línea? | El 59 % (±4) |
| ¿El campeón dice qué jungla limpia más rápido? | El 60 % (±3) sin contar empates; el 74 % (±7) si la diferencia prevista es grande |
| ¿Ir al lado del mejor matchup gana más partidas? | **No se ve**: 49,6 % frente a 50,3 % (±2) |
| ¿Limpiar más rápido gana más partidas? | **No se ve**: 51 % (±2,4) |

De ahí sale una regla: la tabla dice qué línea o qué pelea es más probable que ganes, **nunca «por este lado ganas más partidas»**.

### Cómo ha quedado

El bloque 3 la enseña en la pantalla de carga y en el overlay (`deepprep/calculadora.py`, `CajaLados.qml`), solo si juegas jungla. «Quién llega antes» son dos cosas distintas y van separadas: quién llega antes a nivel 4, que no depende del lado, y dónde estará el rival al 3:00, con una fila si empieza arriba y otra si empieza abajo.

En la revisión (bloque 4, `deepprep/contraste.py`) cada cifra lleva debajo lo que pasó. No dice si la tabla acertó: un 55 % que no sale es lo normal en una partida suelta. Si en la carga se supusieron mal las posiciones, no sale, porque hablaba de otros emparejamientos.

### Lo que acierta el cálculo

El bloque 2 ya está escrito (`deepprep/lados.py`) y se mide con `herramientas/validar_lados.py`. Con 3 580 clasificatorias del panel, prediciendo partidas no vistas (29/12/2026):

| Fila | Acierta | Cuando dice que hay diferencia (5 puntos o más) |
|---|---|---|
| La línea de top va por delante al 10 | 58,3 % (±1,7) | 61,6 % (±2,1) |
| La línea de bot va por delante al 10 | 58,2 % (±1,7) | 61,6 % (±2,2) |
| Quién llega antes a nivel 4 | 59,9 % (±2,7) | 65,3 % (±3,4) |
| Quién gana el choque de junglas en una línea | 56,3 % (±3,7) | 60,4 % (±4,9) |
| En qué lado está su jungla al 3:00, **sabiendo por dónde empezó** | 92,1 % (±1,2) | — |

Las de línea y la del choque son algo más bajas que las del estudio de arriba, que dejaba fuera las partidas igualadas; aquí cuentan todas las que dan un favorito. Todas pasan el corte.

La última es la que más dice, pero depende de acertar por dónde empieza el rival. Eso sale de su perfil y se sabe antes de la partida solo como costumbre: el bloque 3 tiene que enseñarlo como «si empieza por…» y no como un hecho.

Queda por medir con partidas de Master+: estas son del nivel del panel, y el segundo en que se llega a nivel 4 está estimado con la experiencia de cada minuto.

Límites de los datos: Riot da la posición una vez por minuto, y de una pelea solo se sabe quién mata, asiste o muere. Un gank que solo quita un flash no se ve.

## Qué se sostiene en el progreso

El bloque 5 (`deepprep/progreso.py`) se midió antes de escribirlo, con unas 650 clasificatorias reales y las 117 que tenían revisión (29/12/2026). Lo que cambió el diseño:

- **Morir justo antes de un objetivo rival parecía el error más claro y no lo era.** Pasaba en 120 de 447 muertes, pero con las mismas partidas tocarían 117 por azar. Por eso se compara siempre con lo esperado.
- **Mezclar posiciones inventa empeoramientos.** Las muertes antes del 10 subían de 1,1 a 1,9 al juntarlas todas; en jungla sola no había cambio claro. Era jugar más de ADC.
- **Muchas medidas son consecuencia de perder.** Por eso un patrón tiene que salir también en las victorias.
- **Los centinelas puestos se quitaron**: dependen del talismán. Con la lente se ponen un tercio y la puntuación de visión sale igual.

## Para después

- **¿El cambio de dragón sale a cuenta?** En jungla, el primer dragón propio puede llegar tarde porque a cambio se gana una torre o un dive arriba. Falta medir qué se lleva tu equipo mientras el rival hace el dragón y si esas partidas se ganan más. Con eso, el progreso podría decir si es un cambio o un regalo.

## Bloques

Una rama y un pull request por bloque; se unen a `main` con merge commit. Nada se publica hasta que la 3.0 esté entera y probada en partidas de verdad.

| | Bloque | Rama | Hecho cuando |
|---|---|---|---|
| 1 | **Datos.** El recolector guarda los primeros minutos de cada partida de Master+: las cinco líneas, los niveles de los junglas y las kills | `feat/datos-de-ruta` | Se guardan, caducan y no estorban a los duelos |
| 2 | **Cálculo.** Líneas, ritmo de limpieza y choques, a partir de los campeones | `feat/calculo-de-ruta` | Cada fila acierta más que una moneda en partidas no vistas. La que no, se queda fuera |
| 3 | **Tabla.** Arriba en la pantalla de carga y en el overlay | `feat/tabla-de-lados` | Se lee en 10 segundos y no cambia durante la partida |
| 4 | **Plan contra realidad** en la revisión: qué decía la tabla, adónde fuiste y qué pasó | `feat/plan-en-la-revision` | Sale en las revisiones nuevas |
| 5 | **Progreso.** Tu evolución, los errores que se repiten y un objetivo cada vez | `feat/progreso` | Un patrón solo sale si se sostiene con tus partidas |
| 6 | **Campeones** y filtros en las revisiones | `feat/campeones` | Tu pool se estudia sin estar en la selección |
| 7 | **Actualizaciones firmadas** con clave propia, e instalación que no se queda a medias | `feat/actualizaciones-firmadas` | Un zip sin firma buena no se instala |
| 8 | **Salida.** Pantalla de inicio, presentación, documentación y publicación | `chore/version-3.0` | Jugada, no solo probada con la demo |

Cada bloque lleva sus pruebas, su línea en el [CHANGELOG](../CHANGELOG.md) y, si cambia una decisión de diseño, su párrafo en [ARQUITECTURA](ARQUITECTURA.md).
