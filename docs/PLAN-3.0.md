# Plan de la 3.0

Hoy Deep Prep prepara y revisa cada partida por separado. La 3.0 responde a la pregunta que se hace un jungla en la pantalla de carga, **¿hacia qué lado voy?**, y después enseña si estás mejorando.

## La tabla de los dos lados

En la pantalla de carga y en el overlay, con las dos opciones siempre a la vista:

| Fila | De dónde sale |
|---|---|
| Tu línea va por delante al 10 | Los campeones de cada línea |
| Quién llega antes | El ritmo de limpieza de los dos campeones y por qué lado empieza el jungla rival |
| ~~Si chocáis, quién gana la pelea~~ | Los campeones de la línea y los dos junglas. **Quitada el 30/12/2026**: con Master+ no acierta más que una moneda ([abajo](#con-partidas-de-master)) |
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

### Lo que acierta el cálculo, a nivel del panel

El bloque 2 (`deepprep/lados.py`) se mide con `herramientas/validar_lados.py`. Esta fue la primera medida, con 3 580 clasificatorias del panel, prediciendo partidas no vistas (29/12/2026):

| Fila | Acierta | Cuando dice que hay diferencia (5 puntos o más) |
|---|---|---|
| La línea de top va por delante al 10 | 58,3 % (±1,7) | 61,6 % (±2,1) |
| La línea de bot va por delante al 10 | 58,2 % (±1,7) | 61,6 % (±2,2) |
| Quién llega antes a nivel 4 | 59,9 % (±2,7) | 65,3 % (±3,4) |
| Quién gana el choque de junglas en una línea | 56,3 % (±3,7) | 60,4 % (±4,9) |
| En qué lado está su jungla al 3:00, **sabiendo por dónde empezó** | 92,1 % (±1,2) | — |

Las de línea y la del choque son algo más bajas que las del estudio de arriba, que dejaba fuera las partidas igualadas; aquí cuentan todas las que dan un favorito. Todas pasaban el corte.

La última es la que más dice, pero depende de acertar por dónde empieza el rival. Eso sale de su perfil y se sabe antes de la partida solo como costumbre: el bloque 3 tiene que enseñarlo como «si empieza por…» y no como un hecho.

Son partidas del nivel del panel, y el segundo en que se llega a nivel 4 está estimado con la experiencia de cada minuto. Lo que manda es lo siguiente.

### Con partidas de Master+

Las del recolector, que son de las que sale la tabla. 11 571 partidas, en cinco grupos y prediciendo siempre las no vistas (30/12/2026):

| Fila | Acierta | Cuando dice que hay diferencia |
|---|---|---|
| La línea de top va por delante al 10 | 58,5 % (±0,9) | 60,4 % (±1,2) |
| La línea de bot va por delante al 10 | 57,3 % (±0,9) | 61,2 % (±1,3) |
| Quién llega antes a nivel 4 | 61,3 % (±0,9) | 64,1 % (±1,1) |
| En qué lado está su jungla al 3:00, sabiendo por dónde empezó | 86,0 % (±0,7) | — |
| Quién gana el choque de junglas en una línea | **50,6 % (de 48,6 a 52,5)** | — |

- **El choque sale de la tabla.** De 2 503 choques, el favorito ganó 1 266: lo mismo que una moneda. Las primeras medidas (59 % y 56 %) eran de menos partidas y de otro nivel. También se quita de la revisión, incluidas las guardadas; allí, además, «no chocasteis» no siempre era verdad, porque solo miraba el primer choque entre el 2:30 y el 7:00. Las kills se siguen guardando y `validar_lados.py` lo sigue midiendo: si con más partidas acierta más que una moneda contando el margen, vuelve.
- **El nivel 4 era tímido.** El ritmo se ajustaba solo con las partidas sin peleas de los junglas antes del 3:30 (3 240 de 11 571), pero la tabla habla de todas. Ahora se ajusta con todas en las que los dos llegan a nivel 4, y la dispersión sale de la mediana (÷ 0,6745), para que las muertes tempranas no la inflen. Ajustando con el 60 % más antiguo y prediciendo el resto, la pendiente pasa de 1,44 (±0,17) a 1,11 (±0,12); 1 es que los porcentajes dicen justo lo que pasa. La revisión enseña también quién llegó antes en las partidas con pelea, porque ya es lo que predice la cifra.
- **Sin color con menos de 30 partidas** del campeón menos visto (`MIN_CLARO`): esa cifra no salía de él, sino de los demás de su línea.

### Qué es una partida de Master+

Una clasificatoria solo/dúo de los últimos 45 días en la que jugó alguien que estaba en las listas de Maestro, Gran Maestro o Challenger de su plataforma cuando la app la recogió o la comprobó. Riot no dice el rango de los otros nueve, y en esas partidas puede haber gente de Diamante.

Hasta el 30/12/2026 no era así. El recolector empezaba por las listas, pero seguía a quien jugara un campeón de tu pool, y a quien saliera en sus partidas, sin volver a mirar si estaba en ellas:

| Minutos desde que arranca el recolector (últimos 7 días) | EUW | NA | Corea | Vietnam |
|---|---|---|---|---|
| De 2 a 5 | 40 % | 52 % | 56 % | 71 % |
| De 30 a 60 | 21 % | 34 % | 25 % | 40 % |
| Más de 180 | 11 % | 2 % | 3 % | 3 % |

Son los registros cuyo jugador está en las listas de hoy. Se quedan cortos, porque las listas cambian (de las de mediados de octubre queda la mitad) y porque las cuatro tienen justo 10 000 Maestros: el código no pone ese tope, así que parece de Riot, y puede haber Maestros fuera. Pero la caída es del recorrido: con las listas de esa mañana, en NA pasó del 86 % en el primer minuto al 1 % entre el 10 y el 20. De qué rango eran las demás no se puede saber.

- **Ahora solo se miran los historiales de quien está en las listas**, que se vuelven a pedir cada día. Lo útil por partida mirada es parecido al principio y al final del recorrido, así que casi no cuesta cuota.
- **Lo guardado no se borra, pero no cuenta hasta que se comprueba**: porque su jugador está en las listas o porque la partida sale en el historial de alguien de ellas, sin pedir nada más. Al estrenarlo cuentan 2 550 de las 14 966 partidas de la tabla y 150 000 de los 1 292 000 registros de duelos.
- **Las cifras aguantan.** En las 2 418 partidas seguras de la primera medida, con un modelo ajustado con las demás y prediciendo siempre las no vistas:

| Fila | Publicado, con todas | Solo las seguras |
|---|---|---|
| La línea de top al 10 | 58,5 % (±0,9) | 57,4 % (de 55,3 a 59,4) |
| La línea de bot al 10 | 57,3 % (±0,9) | 55,9 % (de 53,9 a 58,0) |
| Antes a nivel 4 | 61,3 % (±0,9) | 61,3 % (de 59,3 a 63,3) |
| Su jungla al 3:00 | 86,0 % (±0,7) | 85,4 % (de 84,4 a 86,4) |

Ajustando solo con esas 2 418, la de top baja al 55,5 % (de 53,4 a 57,5) y las otras no cambian: los primeros días la tabla será algo menos fina. La costumbre de cada región también se sostiene (la pérdida baja 0,0037, de 0,0017 a 0,0058; en EUW 0,0027, de 0,0000 a 0,0056).

### Cada región, a su manera

Medido con todas las partidas guardadas, antes de separar las seguras.


De 14 395 partidas (30/12/2026), solo el 10 % son de EUW. Al 3:00 el jungla ha cambiado de lado más veces allí y en Norteamérica que en Corea y Vietnam:

| Empieza | EUW | NA | Corea | Vietnam | Todas |
|---|---|---|---|---|---|
| Arriba | 91,2 % | 91,4 % | 83,9 % | 84,8 % | 88 % |
| Abajo | 88,2 % | 87,3 % | 78,8 % | 82,5 % | 83 % |

- **La fila del 3:00 usa la costumbre de tu región**, como si llevara además 300 veces con la media de todas (`ENCOGER_REGION`): con pocas partidas manda la media, con miles la región. Ajustando con el 60 % más antiguo y prediciendo el resto, la pérdida logarítmica baja 0,0047 (de 0,0029 a 0,0066) entre todas y 0,0063 (de 0,0003 a 0,0120) en EUW. Con cinco grupos al azar, 0,0052 y 0,0069. En Vietnam casi no cambia. Entre 100 y 500 da casi lo mismo.
- **El oro al 10 y el nivel 4 siguen saliendo de todas las regiones.** Con las partidas de cada región solas aciertan peor (en EUW, la pérdida sube 0,008 (±0,006) en top y 0,008 (±0,005) en bot); contar las suyas el triple no cambia nada, y darle a cada una su dispersión tampoco.
- **La tabla dice qué parte es de tu región** mientras no llegue a la mitad. En el overlay no cabe.
- **Por qué hay tan pocas de la tuya.** No son las ligas (las cuatro regiones tienen la lista igual de larga) ni tu pool (en EUW sirve el 46 % de lo que se mira, más que fuera): es la cuota. Con el cliente cerrado, tu región gasta como mucho 40 peticiones cada 2 minutos y las demás, 96. Son unas 750 partidas miradas por hora frente a casi 2 000. Mientras no haya 20 000 de tu región (`RUTAS_PROPIAS`), de ella se guardan los primeros minutos de todas las que se miran, salga o no tu pool: una petición más por partida, en vez de las tres y pico que cuesta encontrar otra que sirva. Deberían entrar en torno a un 60 % más con la misma cuota, a cambio de una cuarta parte menos de duelos de tu región hasta entonces.

Límites de los datos: Riot da la posición una vez por minuto, y de una pelea solo se sabe quién mata, asiste o muere. Un gank que solo quita un flash no se ve.

## El primer gank no se pronostica

«Su primer gank va a top en 4 de 7» salía en el plan de la pantalla de carga, y la revisión decía si se había cumplido. Tomando la línea de costumbre del jungla (la mitad o más de sus últimas 8, con 4 o más) y mirando su partida siguiente, no acierta más que el azar (30/12/2026):

| Medida | Acierta | Por azar | Diciendo siempre bot |
|---|---|---|---|
| Primera: 318 casos, 111 junglas | 30,2 % (de 25,0 a 35,6) | 30,8 % | 41,2 % |
| Repetida aparte, solo si hubo gank: 291 casos, 108 junglas | 34,0 % (de 28,6 a 40,1) | 35,8 % | 45,4 % |

Se quita del plan y de la revisión, también de las guardadas. Lo que hizo en sus partidas sigue en su tarjeta, que no promete nada de la de hoy.

## Qué se sostiene en el progreso

El bloque 5 (`deepprep/progreso.py`) se midió antes de escribirlo, con unas 650 clasificatorias reales y las 117 que tenían revisión (29/12/2026). Lo que cambió el diseño:

- **Morir justo antes de un objetivo rival parecía el error más claro y no lo era.** Pasaba en 120 de 447 muertes, pero con las mismas partidas tocarían 117 por azar. Por eso se compara siempre con lo esperado.
- **Mezclar posiciones inventa empeoramientos.** Las muertes antes del 10 subían de 1,1 a 1,9 al juntarlas todas; en jungla sola no había cambio claro. Era jugar más de ADC.
- **Muchas medidas son consecuencia de perder.** Por eso un patrón tiene que salir también en las victorias.
- **Los centinelas puestos se quitaron**: dependen del talismán. Con la lente se ponen un tercio y la puntuación de visión sale igual.

## Para después

- **El lado azul.** Llega antes a nivel 4 en el 52,9 % de las partidas de Master+; la tabla no lo tiene en cuenta.
- **El oro y el nivel 4 de cada región.** Hoy no compensa separarlos; con muchas más partidas de la tuya, habría que volver a medirlo.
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
