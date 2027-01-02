# Manual de los Mecánicos (cómo va la fábrica y cómo se arregla)

La fábrica hace vídeos sola en GitHub: cada hora una ronda (`fabrica.py`) con varios turnos (`turno.py`): guion → Jurado
popular → voz → dibujos o clips → montaje → Juzgado (90 o más) → Coliseo → YouTube o «Para subir».

## Quién piensa
- Guiones e ideas: Claude de pago, con un tope al día repartido por horas; si no puede, la IA gratis.
- La IA gratis es una cadena que salta sola de un eslabón al siguiente (`bots/comun/gemini.py` y `bots/comun/cadena.py`):
  Gemini de primera → su segunda fila con la misma llave (el pequeño de la familia nueva y los modelos Gemma, con mucho
  más cupo al día) → los servicios de reserva que tengan llave puesta (Groq y Cloudflare) → al final, los que van SIN
  llave (OVH AI Endpoints y el texto de AI Horde). Lo que cada servicio dice que ya no le queda hoy se apunta en
  `estado/cadena.json` y no se le vuelve a llamar hasta que le toca.
- Jueces: Gemini de primera; si no le queda cupo, un juez SUPLENTE (la segunda fila o la cadena) y, si tampoco, Claude.
  Un suplente puede suspender y mandar arreglar, pero su aprobado no publica nada: lo confirma un juez de primera
  (Gemini de primera o Claude) en el momento o, si no hay ninguno, el vídeo espera en la Sala de espera
  (`bots/juzgado/espera.py`, estantería «espera», `estado/espera/`) y se confirma en el siguiente turno de la cuenta.
- «SinIA» = nadie contesta (ni la cadena). Es pasajero: Gemini se renueva a las 08:00 UTC y Claude a las 00:00 UTC, y
  cada hora tiene su parte. Salida: esperar. Nunca es un fallo del código.

## La cadena de IA gratis
- Dentro solo están los servicios que dejan usarlo así (automático y para publicar) con UNA cuenta gratis y sin
  tarjeta. Fuera (mirado el 25-nov-2026): Mistral y Together (ya no hay API gratis), Cerebras (pide tarjeta), Hugging
  Face (quitó el cupo gratis), GitHub Models (cerrado), Cohere y NVIDIA (su cuenta gratis prohíbe usarlo «en
  producción»), SambaNova (20 preguntas al día y solo «para probar») y OpenRouter (ya es de pago: apagado en
  `config/fabrica.json` → `cadena.apagados`). Nunca se multiplican cuentas para tener más cupo. (La misma lista está en
  `bots/mecanicos/explorador.py` → `DESCARTADOS`: si cambia aquí, cambiarla allí.)
- Sin llave (desde el 27-nov-2026), siempre detrás de los de llave:
  · OVH AI Endpoints (`oai.endpoints.kepler.ai.cloud.ovh.net/v1`, formato OpenAI): su documentación deja usarlo sin
    cuenta con 2 peticiones por minuto por dirección y por modelo; la cadena cuenta 2 por minuto para todo el servicio y
    por máquina (`cadena.MINUTO`). Su 429 es del minuto: vuelve a los 2 minutos, no mañana.
  · AI Horde, texto (`oai.aihorde.net/v1`, en pruebas): voluntarios, anónimo con la llave de pega «0000000000» y la
    prioridad más baja; espera a que conteste un voluntario. Solo preguntas pequeñas (6.000 caracteres), respuestas
    cortas (400) y 170 s como mucho. Sus modelos cambian cada día: se usan los 2 primeros de su lista de hoy.
  · Un 401/403 de un sin llave no es «llave mala» (no hay llave que cambiar): se le aparta 6 horas.
  · Apagarlos todos: `config/fabrica.json` → `"cadena": {"sin_llave": false}`; en las pruebas sin red,
    `CADENA_SIN_LLAVE=0` (lo pone `simulacro.yml`).
- Una llave nueva: el dueño la crea y la guarda como secreto de GitHub (`GROQ_API_KEY`,
  `CLOUDFLARE_AI_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`). Ese eslabón se enciende solo. Para comprobarlo: escribir
  `peticiones/cadena.json` (turno «Probar la cadena»), que dice qué modelos del catálogo existen y contestan.
- Los modelos gratis cambian a menudo. Los pone al día solo el Explorador de IA gratis (abajo). Si «Probar la cadena»
  dice que falta alguno del catálogo, se puede cambiar también en `cadena.SERVICIOS` (la prueba enseña la lista que
  ofrece hoy cada servicio y prueba también los sin llave). Los de Google, con `peticiones/gemini.json`.

## El Explorador de IA gratis (`explorador.yml`, los lunes a las 5:41 UTC, o con `peticiones/explorador.json`)
`bots/mecanicos/explorador.py`, sin Claude y sin gastar nada:
- Pide a cada servicio de la cadena su lista oficial de modelos (Gemini, Groq, Cloudflare y, si la dan, OVH y AI Horde).
  El del catálogo que ya no sale y, al preguntarle, dice «no existe» se apaga; el que vuelve a salir, vuelve. Los nuevos
  que sirven para lo mismo (texto o ver imágenes, de 20B o más si lo dice el nombre; nada de voz, dibujos ni adultos) se
  prueban con una pregunta cortita: el que contesta bien entra detrás de los del catálogo (2 por clase y servicio). Lo
  deja en `estado/explorador/modelos.json`, que `cadena.py` aplica al leer (y `gemini.py`, solo los quitados). Los nuevos
  de Google solo los propone (`propuestos`): un juez de primera lo eligen Claude o el dueño. Nunca cambia de servicio
  ni mete uno nuevo. (Un 400/404 en plena ronda lo sigue apartando la cadena 3 horas, como siempre.)
- Lee el catálogo y la revisión de condiciones de FreeLLMAPI y la lista awesome-freellm-apis (raw.githubusercontent.com)
  y apunta en `estado/explorador/novedades.json` → `candidatos` los servicios que podrían cumplir las normas, con lo que
  haría falta (una cuenta y su llave, o nada si va sin llave). Lo que pide tarjeta o pago, solo deja probar o sus
  condiciones lo prohíben va a `descartados` con su porqué, igual que los del MANUAL. Cada novedad, una sola vez; lo
  descartado no se vuelve a proponer. Para descartar un candidato, pasarlo a `descartados` con su motivo.
- «fuente …: no contesta» o «… no deja ver su lista»: no es avería; lo apunta y sigue. Lo de la otra semana se queda.
- Un candidato NO entra solo en la cadena: hay que leer sus condiciones, que el dueño cree UNA cuenta si hace falta y
  añadirlo a `cadena.SERVICIOS` con su secreto.
- Reordenar o apagar un servicio sin tocar código: `config/fabrica.json` → `"cadena": {"orden_texto", "orden_vision",
  "apagados"}`. Vídeos por cuenta en la Sala de espera: `juzgado.espera_por_cuenta` (2).

## Fallos conocidos y su arreglo
- «faltan N dibujos de M»: el servicio gratis de dibujos (AI Horde) está caído o lento. Esperar 3 horas.
- «SinIA…»: sin cupo. Esperar a la siguiente ronda.
- «cadena: <servicio>: HTTP 401/403»: la llave de ese servicio de reserva no vale. La cadena sigue con los demás; el
  dueño tiene que poner una llave nueva: avisar_dueno. «HTTP 429»: sin cupo; se apunta sola hasta que le toca.
- Un vídeo «esperando» con «espera en la Sala de espera a que lo confirme un juez de primera»: no es un atasco. Sale
  solo cuando vuelve un juez de primera (a las 36 horas se quita).
- La ronda no arranca (GitHub se retrasa o se salta el horario): arrancarla a mano. Desde el 3 dic GitHub solo lanza
  ~16-40 turnos programados al día en todo el repositorio; por eso el Reloj (`reloj.yml`, `herramientas/reloj.py`) lanza
  a mano cada turno a su hora y se relanza solo cada ~5 h 40 min. Si los turnos vuelven a fallar, mirar primero que el
  Reloj está corriendo en Actions (si no, lanzarlo a mano). Un turno nuevo con horario necesita `workflow_dispatch` y,
  si lleva `if: github.actor != 'github-actions[bot]'`, también `|| github.event_name == 'workflow_dispatch'`.
- Un turno falla en «Herramientas» o al sacar el repositorio: fallo de GitHub; repetirlo una vez.
  (Si es «packages.microsoft.com … 403 Forbidden» al hacer apt-get update: es un almacén ajeno de la máquina de
  GitHub; desde el 27 nov los turnos siguen sin él, `apt-get update || true`.)
- «permiso», «invalid_grant», «unauthorized» en la subida a YouTube: el permiso del canal ha caducado. Solo lo arregla
  el dueño (pulsar «Permitir»): avisar_dueno.
- «quotaExceeded», «uploadLimitExceeded»: tope de YouTube por hoy. Esperar.
- «ElevenLabs dice 401» o «403»: la llave de ElevenLabs de GitHub no vale (mal copiada o con permisos
  restringidos). Los vídeos salen con la voz gratis. Solo lo arregla el dueño: llave nueva sin restricciones. avisar_dueno.
- «credit», «billing», «saldo»: la cuenta de Claude sin saldo. avisar_dueno.
- «KeyError», «TypeError», «ValueError», «AttributeError», «IndexError», «JSONDecodeError» repetidos en un canal: fallo
  de código o de formato. descansar_canal y para_claude.
- Un vídeo colgado más de 3 horas en «Ahora en la fábrica»: la ronda se cortó. Limpiarlo.
- Notas bajas (menos de 90): no es una avería; el Juzgado manda. Los formatos que no pasan de 80 descansan solos.
- Comisario automático (`app.yml`, cada 15 min; `bots/app/comisario.py`): «comisario: <colección>: fallo X; se queda lo de
  antes» = un fichero de estado roto (la app enseña la foto anterior de esa colección; arreglar el fichero o el código:
  para_claude). Una entrada «pendiente» de `propios`/`clips` es que su rama `juicio/`/`buzon/` aún no ha llegado (a la
  hora se rechaza sola: «súbelo otra vez»). «rechazada» = el portero dejó pasar algo fuera de la lista cerrada (mirar
  `entrada/hechas/` y panel/). Si la app no se actualiza: mirar que `app.yml` corre y que `git_guardar` no falla.
- Un canal «solo Claude» sin vídeos repite cada media hora «SinIA: esta cuenta solo escribe con Claude…» y no sale de
  ahí (10 dic, el canal de GTA): (1) la versión corregida de un vídeo de la Videoteca pedía al Escritor con la hucha de los
  guiones nuevos y no con la del arreglo (`videoteca.guionizar` usa `papel="arreglo"` cuando arregla); (2) cada turno
  cortado contaba como «turno» y el hambre (`fabrica.con_hambre`) nunca llegaba a las 4 h: ahora los turnos que acaban
  en `fabrica.ESPERA_CLAUDE` no cuentan y, pasadas 4 h sin turno de verdad, escribe la IA gratis (`--gratis`).
- «No hay juez ahora» casi toda la tarde y tres canales sin ningún vídeo por delante (22-23 dic): la mayoría de los
  juicios se iban en canales que ya tenían 20 días programados (al bajar de 21 volvían a intentarlo en cada ronda, en su
  propia línea) y se comían los jueces de primera y la parte de Claude de todos. Arreglo: `fabrica.planear`, si hay algún
  canal con menos de un día (`canales_vacios`), deja a los que tienen más de `colchon_comodo_dias` (10) en un turno cada
  `horas_si_va_sobrado` (12) horas; confirmar su Sala de espera no se frena.
- Un canal «solo Claude» con pocos días de vídeos y sin ningún turno desde hace semanas (23 dic, el de mapas): va detrás
  de los vacíos, que se gastan la parte de Claude, y el hambre solo saltaba con menos de 1 día. Arreglo: `hambre_dias` es
  ahora 5, para que empiece a llenar antes de quedarse a cero.
- Los vídeos de la Videoteca (gta, curios, versus) suspenden por «el primer corte llega a los 7-10 s» aunque el
  Montador cambia de plano a los 1,6 s y cada 2 s (11 dic): los planos de una misma toma (bajo el agua, de noche, el mar)
  se parecen tanto que el medidor de cortes (`herramientas/fotogramas.py`, `scene>0.25`) no los ve, y el público
  tampoco. Arreglo: `videoteca._plano_uno` alterna el encuadre (`ENCUADRES`, siempre centrado) y cada plano menos el
  primero empieza con un destello que se apaga en 0,3 s (`_destello`: un solo corte, no dos). Se prueba en
  `simulacro_videoteca.py` («el Juzgado ve el primer corte antes del segundo 2»). No se toca el medidor.
- Los versus enseñan barcos, aviones o buzos cuando la voz habla de coches, y los de gta/curios abren con un plano que
  no tiene que ver con el título (12 dic: «mostrar una avioneta al hablar de coches», «un buzo cuando hablas de un
  móvil»). Causa: el catálogo que ve el Escritor eran las 30 tomas MENOS usadas, sin mirar el tema ni el juego; en el
  versus salían 29 de GTA 5 y 1 sola de GTA 6 (una lancha), y las de coches de GTA 6 ya estaban usadas. Arreglo:
  `videoteca.catalogo(lista, maximo, tema)` pone primero las tomas que pegan con el tema (palabras recortadas a 5 letras,
  sin «gta», «cinco», «seis»…) y, con dos juegos, la mitad de cada uno (40 en el versus). `guionizar` le pasa el tema
  de la idea o del vídeo que se arregla, y `_parecida` cuenta igual «coche» y «coches».
- Los jueces siguen viendo el logo «VP» del autor, el minimapa y subtítulos en inglés en las tomas de GTA 6 (13 dic: en
  1 de cada 3 juicios de gta, curios y versus), aunque el índice las da por limpias (`marcas: "fijo"`). Causa:
  `almacen.guardar(estanteria, limpio, nombre)` con otro nombre buscaba el archivo al lado del limpio y, si ya había
  uno con ese nombre (el original recién bajado por `repasar_marcas`), subía ESE: la toma nunca se guardó recortada
  (seguía a 1920x1080). Arreglo: `almacen.guardar` sube desde una carpeta propia; la franja de Video Pump
  (`LOGOS_FIJOS`) quita también el minimapa y los subtítulos de abajo; las tomas en «fijo» se repasan otra vez
  (`FIJO_HECHO = "fijo2"`, solo se recortan si siguen en 16:9 entero). Se prueba en `simulacro_videoteca.py`, que ya
  usa el Almacén de verdad con un `gh` de mentira. Para comprobarlo: baja una toma A-0xx y mira que no mide 1080 de alto.
- La voz habla de una cosa y la toma enseña otra («habla de un atraco y se ve un coche paseando», 13 dic). Arreglo:
  `videoteca._sin_imagen` marca las escenas cuya toma no comparte ninguna palabra con lo que dice la voz o el rótulo
  (la pregunta final no cuenta); si es la primera o más de un tercio, `_fallos` hace que el Escritor lo repita con los
  números de escena. El último intento vale igual (mejor un vídeo que ninguno).
- El versus suspende con «minimapa, tiempos de carrera, textos de misión, contador de FPS o la cámara del creador en
  los clips de GTA 5» como fallo grave (14 dic: 1 de cada 2 versus; el canal llevaba desde el 8 dic sin vídeo). Causa:
  las tomas de GTA 5 son partidas grabadas con la interfaz del juego, que se mueve, y el detector de logos solo quita lo
  quieto; además el versus enseñaba la toma entera (16:9). Arreglo: `videoteca.SIN_HUD["gta5"]` enseña solo el centro
  (72 %, un poco hacia arriba) de cada toma de GTA 5, en el versus y en los planos de gta y curios (`_plano_uno` con
  `juego`). Las de GTA 6 de Video Pump ya van recortadas al guardarlas.
- Casi todos los juicios de gta, curios y versus piden «el primer corte antes del segundo 0,8-1» por la fuga del segundo
  2. Arreglo (14 dic): `PRIMER_CORTE` pasa de 1,6 a 0,9 s.
- El versus sigue suspendiendo con «el primer corte es demasiado tardío (2,2 s)» aunque `PRIMER_CORTE` sea 0,9 (15 dic,
  hasta con 88 y 2 de 3 votos). Causa: en la pantalla partida solo cambian las dos mitades (el fondo, los rótulos y los
  subtítulos se quedan quietos) y el medidor (`fotogramas.py`, `scene > 0.25`) daba 0,19-0,22: no veía NINGÚN corte, ni
  al cambiar de pareja. Arreglo: `_plano_versus` lleva también `_destello(k)` (como `_plano_uno`): los cortes dan 0,6-0,75.
  Para comprobarlo: monta 3 planos con `_plano_versus`, júntalos y pasa `select='gt(scene,0.25)',showinfo`.
- El Recolector se queda sin vídeos nuevos (15 dic: 95 vistos, 0 pendientes; GTA 6 con 51 tomas y vídeos que repiten
  la misma toma). Arreglo: segunda vuelta (`recolector.segunda_vuelta`): sin vídeos nuevos, los de 10 min o más que ya
  dieron tomas se miran por otros 4 trozos (`TROZOS[2]`, que no pisan los primeros), una sola vez cada uno
  (`vistos[id].vuelta2`). `recolector.json → segunda_vuelta` dice cuántos quedan. Si llega a 0 y siguen faltando tomas,
  toca buscar otra fuente libre (siempre CC BY o CC0).
- gta, curios y versus suspenden una y otra vez con la MISMA pega de la toma (16 dic: 1 de cada 4 suspensos del 13 al 16;
  versus con 90 y curios con 85 tirados por «botón X», «iconos laterales de la plataforma», flechas, webcam del
  creador, marcas de agua o pantalla negra). Causa: el arreglo cambiaba la toma, pero el siguiente vídeo la volvía a
  coger. Arreglo: el Montador deja junto al vídeo qué toma se ve en cada segundo (`<video>.linea.json`) y, tras el
  juicio, `videoteca.apuntar_pegas` le pone 1 punto a la toma del fotograma que nombra el juez (1/3 a cada toma si no
  dice cuál; 1 a la que se ve durante una pantalla negra de 0,8 s o más) en `estado/clips/vetadas.json`. Con 2 puntos
  `disponibles` la aparta (solo si quedan tomas bastantes para el canal) y el catálogo pone detrás las que tienen
  alguno; cada vídeo aprobado en que sale le quita 1. No se borra nada: para devolver una toma, baja sus `puntos`.
- gta y curios sin vídeo desde el 13 dic (notas 58-84 con mínimo 85): 1 de cada 5 juicios de gta, curios y versus
  (14-17 dic) decía «bulo», «GTA 6 no ha salido» o «un juego que no existe». Causa: la IA de los jurados, del Cine y de
  los jueces tiene información de antes de noviembre de 2026 y no sabe que GTA 6 ya salió, así que las noticias reales
  del Reportero (récords, baneos, fallos, ventas) le parecían inventadas. Arreglo: `ia.preguntar` añade al final de
  cada pregunta la fecha de hoy y los hechos de `ia.ACTUALIDAD` que vienen al caso (solo si la pregunta nombra sus
  palabras). Para otro hecho que la IA no sepa, sin tocar código: `config/fabrica.json → actualidad`
  (`[{"si": ["palabra"], "hecho": "..."}]`, en el privado). Para comprobarlo: buscar «no ha salido|bulo» en
  `estado/juzgado/juicios/` de los días siguientes.
- gta, curios y versus con «pantalla negra» de 1-2 s en mitad del vídeo (7 suspensos del 15 al 17 dic, alguno con 88 y
  91 de dos jueces). Causa: el plano cogía al azar el trozo de la toma que está a oscuras (fundido, pantalla de carga,
  túnel) y la pega solo apartaba la toma DESPUÉS del suspenso. Arreglo: `videoteca.tramos_oscuros` mide con blackdetect
  dónde está oscura cada toma antes de montar y `elegir_inicio` elige para cada plano un trozo sin oscuridad.
- La voz leía notas del guion («toma uno», «en esta toma», «tres: aquí se ve») y repetía frases (17 dic). Causa: el
  Locutor leía `narracion` tal cual la escribía la IA, que no siempre era la suma de los textos de las escenas (y
  entonces cada plano salía con la frase de otro). Arreglo: `videoteca._arreglar` limpia cada escena con
  `limpiar_voz` y la narración es justo la suma de las escenas.
- En versus la voz seguía «leyendo acotaciones» (19 dic, nota 42): describía la toma («se ve la ciudad de GTA 5»,
  «conducción rápida en este coche»). Causa: la plantilla del Escritor pedía que la primera escena de cada ronda «dice
  qué se ve». Arreglo: la plantilla pide hablarle al espectador, `limpiar_voz` quita «se ve / aquí vemos…» al empezar una
  frase y `_fallos` hace repetir el guion si queda «en este coche», «en esta imagen», «arriba se ve»…
- En versus la voz y el marcador decían ganadores distintos (19-20 dic, 3 de cada 10 versus suspendidos: «la narración
  dice que gana GTA 6 y el marcador da 2-1 a GTA 5», «empate y 2-1 a la vez»). Causa: el marcador y el veredicto escrito
  salen de «gana» y la voz la escribe la IA, sin comprobar que casan. Arreglo: `videoteca.cuadrar_veredicto` (en
  `_arreglar`) pone «gana» igual que dice la voz de cada ronda y rehace la frase del veredicto final con el marcador
  («GTA seis gana dos a uno.», deja la pregunta); `_fallos` hace repetir el guion si acaba en empate (final «plano»).
- Subtítulos «fragmentados» (20 dic: «FACTURANDO UNO EN», «ESTADOS UNIDOS EL»): se cortaban cada 3 palabras aunque la
  última fuese «en», «el», «de»… Arreglo: `subtitulos.frases` pasa esas palabras de enlace (`ENLACES`) al subtítulo
  siguiente. Vale para todos los canales.
- En versus la voz decía «dos a cero» y el marcador ponía 1-2 (20 dic, después del arreglo anterior). Causa: el
  resultado lo decía la voz a mitad de vídeo, en una escena que no es la final, y eso no se comprobaba. Arreglo:
  `cuadrar_veredicto` cambia cualquier resultado que diga la voz («dos a cero», «2-0», nunca «de una a tres») por el del
  marcador en esa escena (`_cuadrar_cifras`).
- Texto en pantalla cortado (20-21 dic: «NO CONVENCIONALES JUNTO», «texto incompleto»). Causa: el gancho de los vídeos
  con tomas solo pintaba 2 líneas, `texto_pantalla` se cortaba a 4-5 palabras y los rótulos a 28 letras, a lo bruto.
  Arreglo: `montador._gancho(..., lineas_max=2)` quita palabras enteras hasta que cabe, `montador.recortar` corta los
  rótulos por palabras y `montador.sin_colgar` no deja al final «de», «el», «junto»…
- En versus la voz daba la victoria al juego que no era (21-22 dic, con los arreglos de antes ya puestos: «la narración
  dice que gana GTA 5, pero el marcador da GTA 6»). Causa: el veredicto iba en la penúltima escena (la última era solo
  la pregunta) y ahí solo se miraban las cifras, no quién gana; y a veces el ganador de la ronda lo decía una escena
  suelta sin «gana». Arreglo: `cuadrar_veredicto` cuadra todas las escenas que van tras la última ronda y tiene en
  cuenta al ganador dicho en una escena suelta de la ronda (`_ronda`).
- Un versus con 89 suspendido por «marca de agua de otro creador (Weazel)» (22 dic). Weazel es la tele inventada del
  propio GTA. Arreglo: el hecho está en `ia.ACTUALIDAD` (lo leen los jueces) y `pegas_de_toma` no le pone puntos a la
  toma (`_DEL_JUEGO`). Si pasa con otra marca del juego, comprobar la toma y añadirla en los dos sitios.

## El Investigador de webs (`capturas.yml`, 7:21 y 19:21 UTC)
Saca los datos públicos de una web sin API con reverse-api-engineer y un modelo GRATIS de OpenCode, dentro de una caja
desechable (`herramientas/caja_capturas/`: `turno.py` en la máquina de GitHub, `caja.py` dentro del contenedor). Sin
llaves, navegador nuevo sin sesiones, red solo por el filtro (squid) y 2 capturas al día y 5 a la semana. En el registro
público solo salen «cap-N» y cifras; el detalle de un fallo del programa va a `estado/capturas/fallo_turno.json` (privado).
Lo que no es avería (sale en verde y no se toca):
- «sin_modelo_gratis»: hoy OpenCode no tiene ningún modelo con coste 0 (o «no serving provider»). Esperar: el pedido se
  repite otro día. Si dura más de 3 días, mirarlo con la prueba (`peticiones/capturas.json` con `{"probar": true}`).
  NUNCA poner una llave de OpenCode ni de nadie para arreglarlo.
- «vetada · captcha / cloudflare / datadome / perimeterx / bloqueo_401 / bloqueo_403 / bloqueo_429»: la web no quiere
  robots. No se insiste: el dominio queda fuera 30 días (a la segunda, para siempre).
- «vetada · web_prohibida»: el navegador intentó ir a una red o a una página de entrar; el filtro lo cortó y la captura
  se tira. Si se repite con la misma web, dejarla.
- «fallida · pide_sesion, clave_dentro, disfraz, otro_dominio, import_prohibido, llamada_prohibida, programa_roto,
  cliente_grande, cliente_enlace»: el programa que escribió la IA no pasa la revisión y no se ejecuta. Normal con un
  modelo gratis; el pedido no se repite solo.
- «fallida · sin_datos» (el programa no sacó nada), «sin_har» (no quedó grabación), «sin_cliente» (rae no lo escribió):
  la web no se dejó o el modelo no supo. «colgada»: rae pasó de 20 min y se cortó.
- «fallida · sin_coste» (rae no dijo cuánto costó) y «de_pago» (costó más de 0 $): se tira todo; con «de_pago» el modelo
  queda vetado para siempre en la cola. Avisar a Claude (para_claude) una vez.
Lo que sí es avería (el turno sale en ROJO): para_claude siempre, sin repetir a ciegas.
- «filtro_roto»: la caja podía salir por donde no debía (sin el filtro, DNS de fuera o el filtro dejó pasar una prueba
  prohibida). No se ha capturado nada. Mirar `turno.py` (cortafuegos, redes) y `filtro.conf`.
- «filtro_caido»: el filtro no contestaba a la caja. Repetir una vez; si sigue, para_claude.
- «llave_en_la_caja»: alguien ha metido una variable con llave (…_KEY, …_TOKEN, …_SECRET, OPENCODE_…) donde no debe.
  Quitarla de `capturas.yml`/`Dockerfile`: la caja no lleva ninguna. «proveedor_extra»: OpenCode ve conectado otro
  proveedor además del gratis (eso solo pasa con una llave): lo mismo, buscarla y quitarla.
- «error_caja» o «caja_sin_resultado»: el programa de la caja se rompió o el contenedor murió (memoria, tiempo).
- «opencode_no_arranca» / «opencode_no_para»: OpenCode no arranca sin npm (la caché de npx de la imagen) o no se apagó.
  Repetir una vez; si sigue, revisar en el `Dockerfile` las versiones fijas (opencode-ai@1.18.31,
  rae-playwright-mcp@0.0.9) y el calentado de npx.
- «no he podido preparar la imagen…»: falló `docker build` (red de GitHub, o Google cambió su Chrome). Repetir una vez.
  Las demás versiones están fijadas con su huella (`rae.lock`, `cliente.lock`, Node): no se cambian sin probar.
- «capturas.py elegir/guardar ha fallado»: fallo de `bots/cerebro/capturas.py`; el detalle, en `fallo_turno.json`.
- Ya arreglados en las primeras pruebas de verdad (27 nov), por si vuelven tras un cambio de squid o de Playwright:
  · «no he podido preparar el filtro» con squid funcionando: squid con ssl-bump escribe «Accepting SSL bumped HTTP
    Socket connections», no «Accepting HTTP Socket connections» (`turno.FILTRO_LISTO` acepta las dos).
  · «filtro_roto» con el filtro bien: con ssl-bump squid contesta «200» también a lo que corta y enseña su 403 dentro
    del túnel; `caja._connect` mira dentro, solo si contesta el propio filtro (su certificado «caja»).
  · Chrome no arranca en la caja: Playwright MCP solo lee `PLAYWRIGHT_MCP_SANDBOX=false` (no `…_NO_SANDBOX`).
  · Clientes buenos tirados por «llamada_prohibida» o «clave_dentro»: un HTMLParser propio (`__init__` vale) y las
    rutas largas de la web (la «/» no cuenta como parte de una llave).
  Así quedó bien la primera captura (web de práctica: 20 filas, 0 $, minuto y medio).
Nunca: quitar el filtro o el cortafuegos, dar llaves o secretos a la caja, guardar el HAR, las cookies o los registros de
rae, subir artefactos, imprimir la web en el registro ni subir los topes sin que lo pida el dueño.

## La llave de Claude deja de valer (Taller, 24 dic)
Señal: `estado/claude.json` → `aviso` «la llave de Claude no vale…» y turnos con «esta cuenta solo escribe con Claude y
ahora no tiene presupuesto» aunque el gasto de hoy sea 0. Cada ronda volvía a creer que había Claude (el fallo solo se
recordaba dentro del programa), así que los canales «solo Claude» fallaban y cortaban la línea.
Arreglado: `llave_mala` queda apuntada en `estado/claude.json`; durante 3 h nadie lo intenta, después se prueba una vez y,
si vale, se borra sola. Mientras, esos canales los escribe la IA gratis (cada 2 h como mucho si van cortos de vídeos,
`horas_hambre_sin_llave`), con la misma nota mínima. Cambiar la llave solo puede hacerlo el dueño: los pasos le salen en
la app («Claude no puede escribir»).

## Un turno pasa una hora en «Herramientas» (Taller, 24 dic)
Señal: el paso «Herramientas» de la Fábrica tarda 20-90 minutos en vez de 1-2 y la línea entera espera detrás. Es el
almacén de programas de Ubuntu que usa GitHub, que a ratos va a gotas (sin dar error). Arreglado: lo hace
`herramientas/preparar_maquina.sh`, que descarga con reloj (2 min) y, si no llega, sigue con el almacén oficial. Si vuelve
a pasar en otro turno, cambiar allí sus líneas `apt-get` por este programa.

## Un canal repite el mismo tema y siempre suspende (Taller, 25 dic)
Señal: en los turnos del canal salen títulos casi iguales uno tras otro (curios hizo nueve seguidos del «perfil
criminal», entre 53 y 83 puntos; gta, tres de «512 jugadores»). Causa: al Escritor solo se le enseñaban los títulos
publicados, y la Sala de Ideas premiaba el tema porque un vídeo antiguo fue bien. Arreglado en los canales de la
Videoteca: `turno._ideas_nuevas` quita las ideas con un tema que ya salió en dos vídeos de los últimos 3 días
(`privado.temas_repetidos`) y pide otras una vez; si no hay más, valen las que haya. Si una palabra normal hace que se
descarten ideas buenas, añadirla a `privado._VACIAS`.

## Un vídeo con clips de la Sala de espera se tira por 3 puntos (Taller, 25 dic)
Señal: turno con `confirmacion`, suspendido a 5 puntos o menos de la nota y sin `arreglo_pendiente` (24 dic, un versus
con 87). Causa: al confirmar, solo los animados pasaban a arreglarse. Arreglado: los de la Videoteca también, con el
mismo margen y el mismo tope de versiones.

## El canal de mapas se atasca en un país o repite una parte (Taller, 26 dic)
Señal: muchos turnos seguidos suspendidos con «(Parte 2)» del mismo país, o vídeos subidos sin «(Parte N)» en el título.
Eran dos cosas: el Coliseo quitaba «(Parte N)» al cambiar el título, y el Archivero sigue las series por ese número (la
misma parte podía tocar para siempre); y una parte que no salía se intentaba sin fin (8 turnos con Reino Unido).
Arreglado: `coliseo._limpia` conserva la parte y, con `ATASCO` (4) turnos suspendidos entre los últimos 20, esa parte
descansa y va otro país (`archivero_mapas.atascadas`). Vuelve sola cuando esos turnos quedan atrás.

## Vídeos ya montados que se tiran por falta de juez (Taller, 26 dic)
Señal: turnos con «SinIA: no hay juez ahora» después de grabar y montar (14 de 28 el 25 dic), sobre todo de madrugada.
Arreglado: el vídeo se guarda en la Sala de espera con `sin_juzgar` (2 por cuenta como mucho y nunca en el último sitio)
y lo juzga un juez de primera al empezar el siguiente turno en que lo haya. Nada sale sin su aprobado. La ronda sigue
contando ese turno como «sin IA»: con dos seguidos, para hasta la siguiente.

## «Parte 2» en el título de los vídeos de mapas (Taller, 27 dic)
Señal: los jueces y el público dicen que «Parte 1/2» en el título frena a la gente (10 de los últimos 16 juicios), y el
plan del Cerebro pedía quitarla mientras el estudio la volvía a poner. Arreglado: la parte ya no sale en el título; se
lleva por dentro (`g["parte"]`, `pais`/`parte` en cada turno y `hechas` en `estado/mapas/series.json`, que se apunta al
subir). Los títulos viejos con «(Parte N)» siguen valiendo; uno sin número cuenta como la parte siguiente de su país. Una
parte que ya espera juez en la Sala de espera no se hace otra vez.

## La primera imagen no tiene que ver con el título (Taller, 27 dic)
Señal: consejos como «cambia el primer fotograma» en gta y curios («PERFIL CRIMINAL» sobre el suelo de un dormitorio). El
Escritor tiene tres intentos para casar voz y toma, y el tercero valía aunque la primera no pegara. Arreglado:
`videoteca._primera_toma` la cambia por la que mejor pega con el título o, si no hay, por una con movimiento.

## Los canales de clips repiten siempre las mismas tomas de GTA 6 (Taller, 28 dic)
Señal: `estado/clips/recolector.json` con `pendientes: 0` y `segunda_vuelta: 0` durante semanas, sin tomas nuevas de
`gta6` en `videoteca.json` (52 desde noviembre, casi todas de agua y barcos, usadas de 5 a 10 veces) y consejos de los
jueces como «la imagen no pega con lo que dice la voz». Eran tres cosas: el Recolector solo miraba lo más descargado (lo
recién subido no salía) y solo títulos con «GTA»; los vídeos de menos de 10 minutos nunca tenían segunda vuelta; y de
cada vídeo se quedaba con 5 tomas. Arreglado: busca también lo último subido y por los autores que ya dieron buenas tomas
de GTA 6 (si el título no dice el juego, la IA tiene que ver GTA 6), los cortos se miran por los huecos que quedaron sin
ver y de cada vídeo de GTA 6 salen hasta 10. Si vuelve a pararse, es que no hay más vídeos libres en el archivo.

## El Juzgado suspende vídeos buenos por cosas que no son verdad (Taller, 29 dic)
Señal: vídeos con 90 o más «suspendidos» por «pantalla negra en el fotograma 8» (solo hay 7), o un fiscal que pide «el 95
que exige hoy el dueño» cuando la escalera dice 90. Eran dos cosas: a los jueces suplentes que admiten una sola imagen les
llegan los 7 fotogramas en una hoja de 8 casillas y la que sobraba iba en negro; y los abogados solo leían una lección de
noviembre con la escalera antigua (95 el 23 dic). Arreglado: la casilla vacía va en gris, tachada y explicada
(`cadena._mosaicos`), y a los abogados se les dice la nota mínima de hoy (`tribunal.nota_hoy`). La nota mínima no se ha
tocado. Si el dueño cambia la escalera, poner al día también esa lección en los cuadernos.

## «IndexError» del Escritor en el versus (Taller, 29 dic)
Señal: turno de versus con «list index out of range» en `cuadrar_veredicto`. Causa: el guion traía «gana» en dos escenas de
la misma ronda, el marcador sumaba más de 3 puntos y no había palabra para decirlo. Arreglado: cada ronda da un solo punto.

## El Juzgado cree que se va el 100 % del público (Taller, 30 dic)
Señal: jueces suplentes (sobre todo groq) que suspenden diciendo «el 100 % detiene el vídeo en el primer segundo, no
engancha», o consejos como «evita que el 100 % pare el dedo». El Cine decía «paran el dedo el 100 %», que es lo mejor que
puede pasar, y lo entendían al revés (en unos 16 de los 118 juicios de groq desde el 24 dic). Arreglado: `publico.en_palabras` dice «se
quedan a mirar» y que 100 % es perfecto. La nota mínima no se ha tocado.

## El versus no cuenta bien el duelo (Taller, 30 dic)
Señal: jueces que dicen que el marcador y la voz se contradicen (25 de los 104 versus desde el 22 dic), finales sin decir
quién gana, «GANCHO» o «VEREDICTO» escritos en pantalla o títulos «GTA 5 vs GTA 6 🚗💨» a secas (0 aprobados de 36 desde el 10 dic).
Arreglado en `videoteca.py`: el gancho no puntúa y se quitan esos rótulos (`completar_versus`), la voz anuncia cada punto y
el resultado (`anunciar_puntos`) y el título dice qué se compara. Además, en gta, curios y versus, si ninguno de los 3
intentos del Escritor sale perfecto se usa el que menos fallos tiene (antes, el último), y si la IA se calla a medias
vale el guion que ya había.

## Mapas repite el título de un vídeo ya publicado (Taller, 31 dic)
Señal: turnos de mapas con 90 o más y «título repetido», o la misma parte de un país una y otra vez (Alemania: cuatro
turnos con el título de su primera parte; uno sacó un 90 y no se pudo subir). Causa: desde que la parte no sale en el
título, el guionista escribía el mismo para la segunda. Arreglado: `bolas.guionizar` le pide otro título, objeto y final si
ya está usado o espera en la Sala (`archivero_mapas.titulo_usado`) y, a la tercera, pone uno libre.

## El versus se ve pobre: la misma toma en varias rondas y franjas lisas (Taller, 31 dic)
Señal: jueces que dicen «soso», «espacio gris vacío», «imagen rota» o «textos superpuestos e ilegibles» en el versus. Eran
tres cosas de `videoteca.py`: la misma toma salía en varias rondas (la misma camioneta por el mismo puente casi todo el
vídeo), el fondo era un color liso que con el destello de cada corte se veía gris, y un gancho de menos de 1,5 s se quedaba
encima del marcador. Arreglado: el Escritor tiene que cambiar las tomas repetidas (`_repetidas`, `_variar_rondas`), el fondo
son los dos juegos difuminados y el gancho nunca pisa la escena siguiente (`_aire_gancho`).

## Sale la cara, el nombre o un dibujo de otro creador en los vídeos de clips (Taller, 1 ene)
Señal: fallos graves por marca de agua, webcam o interfaz en gta, curios y versus. Mirando las 268 tomas de la estantería,
1 de cada 4 de GTA 5 no valía: webcam, marca de agua, un dibujo enorme encima, fotos fijas o ni siquiera era GTA. Y las
pegas de los jueces no servían: un vídeo que solo esperaba juez en la Sala se las perdonaba a sus tomas. Arreglado: solo
perdona un vídeo aprobado de verdad (`apuntar_usos`), y las malas están en `config/tomas_apartadas.json` (privado; `tomas`
sueltas y `fuentes` enteras, con su motivo). No se borra nada: quitar una de la lista la devuelve. El Recolector no vuelve
a esas fuentes. Para repasar las nuevas: bajar la estantería «videoteca», sacar 2 fotos de cada una con el recorte de
`SIN_HUD` y mirarlas juntas en hojas.

## «El Reportero no ha encontrado ninguna fuente hoy»
Google Noticias a ratos contesta con error a todo (27 y 31 dic) y se perdía el turno. Desde el 1 ene el Reportero insiste
(5 y 20 s) y, si no contesta, usa los últimos titulares que llegaron y el canal no ha usado (3 días como mucho, en
`estado/reportero/reserva/`). Si vuelve a salir, es que Google lleva días sin contestar: mirar si ha cambiado la dirección.

## Los arreglos de gta, curios y versus salían peor que el vídeo (Taller, 2 ene)
Señal: un vídeo de clips que se queda en 85-89 pasa a «versión 2» y saca 70-77 (del 20 dic al 2 ene, casi todos bajaban; la
media, unos 10 puntos). Causa: el Escritor lo escribía entero otra vez y perdía lo que gustaba. Además, si se hundía por debajo
del margen se tiraba también el bueno. Arreglado: `videoteca.retocar` deja el guion igual y solo cambia las escenas que señalan
los jueces (un tercio como mucho), y `turno._arreglo_tomas` vuelve al bueno si el arreglo se hunde. En el turno sale
`retoque` con cuántos cambios hizo. Para saber si funciona: comparar la nota de la versión 2 con la de la 1 en
`estado/juzgado/juicios/`. Parte de la bajada es azar de los jueces: no esperar que siempre suba.

## «Pantalla gris» o «la cara de una persona real» en un vídeo de clips (Taller, 2 ene)
Eran tres cosas: algunas tomas empiezan con un fundido desde gris o un destello blanco (el Montador solo evitaba lo negro;
ahora también lo liso, `videoteca.tramos_lisos`); los jueces tomaban a los personajes de GTA 6 por gente de verdad (se les
explica en `ia.ACTUALIDAD`, y una cara sin webcam ya no ensucia una toma de GTA 6); y las pegas que veía el juez de primera al
confirmar un vídeo de la Sala de espera no se apuntaban a su toma (ahora la ficha guarda `linea`).

## Lo que un mecánico NO hace
No toca el código, no borra vídeos ni cuentas, no sube nada sin juicio, no cambia llaves ni permisos y no se salta
bloqueos de ninguna plataforma. Si duda, deja el parte para Claude.
