# Plan de la 3.0

Hoy Deep Prep prepara y revisa cada partida por separado. La 3.0 responde a la pregunta que se hace un jungla en la pantalla de carga, **¿hacia qué lado voy?**, y después enseña si estás mejorando.

## La tabla de los dos lados

En la pantalla de carga y en el overlay, con las dos opciones siempre a la vista:

| Fila | De dónde sale |
|---|---|
| Tu línea va por delante al 10 | Los campeones de cada línea |
| Quién llega antes | El ritmo de limpieza de los dos campeones y por qué lado empieza el jungla rival |
| Si chocáis, quién gana la pelea | Los campeones de la línea y los dos junglas: 2 contra 2 arriba, 3 contra 3 abajo |
| Tú contra su jungla, 1 contra 1 | Los duelos de Master+ por nivel, que la app ya tiene |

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

Límites de los datos: Riot da la posición una vez por minuto, y de una pelea solo se sabe quién mata, asiste o muere. Un gank que solo quita un flash no se ve.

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
