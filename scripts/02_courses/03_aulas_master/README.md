# Aulas Máster

`inventario_aulas_master.py` dice **cuáles son** las aulas. Los otros dos las
**construyen** y las **reparten**.

## `inventario_aulas_master.py` — saber qué hay

Solo lectura. Recorre los periodos de Canvas donde viven las aulas máster
(términos `105` y `106`, no subcuentas) y clasifica cada curso por su ID SIS.
Un aula máster **activa** es la que cumple la codificación `<CÓDIGO>-000000`
(`TIC-52650-000000`); lo demás que viva en esos periodos —cursos con NRC,
cursos sin ID SIS, códigos con dedazo— se reporta aparte en vez de omitirse.

Genera dos Excel en `data/03_aulas_master/`: el inventario completo del
periodo y el de solo las aulas activas, que es el universo de trabajo de
cualquier revisión de calidad.

Además comprueba las dos reglas duras del catálogo:

- **Un código, una sola aula.** Dos aulas activas con el mismo código dejan a
  quien copia contenido eligiendo entre dos semillas igual de válidas.
- **Cada nivel en su periodo.** El dígito que sigue al guion dice el nivel
  (`CSC-42239` → 4 → Pregrado; `TIC-52650` → 5 → Posgrado) y cada nivel tiene
  su periodo (105 y 106). Un aula de posgrado alojada en el periodo de
  pregrado queda fuera del alcance de todo proceso que recorra su periodo.

Los incumplimientos salen en la consola al terminar, no solo enterrados en
una hoja del Excel.

### El menú

Las funciones se agrupan por lo que contestan, no por el orden en que se
escribieron. El árbol está declarado **entero**, con las ramas que todavía no
tienen nada colgando:

| Rama | Contesta | Opciones |
|---|---|---|
| 📚 Catálogo de aulas | ¿qué aulas hay y cuáles cumplen? | ✔ Inventario completo · ✔ Solo las activas · Nombres del aula · **✔ Duplicar Aulas Máster con un código nuevo** |
| ⚙️ Configuración del aula | ¿cómo está montada? | ✔ Configuraciones del curso (informe pendiente · **✔ publicar / despublicar** · SpeedGrader · anuncios) · ✔ Navegación · ✔ Herramientas del profesor · **✔ Gestión de LTI** · ✔ Movimiento de aulas · Permisos |
| 📦 Contenidos | ¿qué recursos tiene cada aula? | ✔ Simuladores: dónde aparece PLEXIN (censo completo) · ✔ E-Books · **✔ Actividades: grupos de la página de Tareas** · Importación de contenidos |
| 👥 Usuarios | ¿quién está dentro del aula? | Usuarios matriculados |
| 📣 Comunicación | anuncios y foros | Anuncios · Foros |

Declararlo entero es lo que fija **dónde** entra cada función que venga, para
que la próxima no invente una rama ni acabe colgada de la primera que le
quedaba a mano.

**Lo que falta se muestra**, marcado como `· (pendiente)` y con la cuenta en
la rama (`(2 de 3)`); elegirlo avisa y devuelve al menú. El menú es también
el mapa de lo previsto, y un mapa que solo se puede leer abriendo el código
no le sirve a quien usa el script. Construir una función pendiente es
cambiar `Opcion("📝 Actividades")` por `Opcion("📝 Actividades", lambda: ...)`.

Los menús son datos —listas de `Opcion` y `Grupo`—, así que agregar una
función es una línea más en la rama que le toca, no otro `elif`. Los cursos
se descargan una sola vez por corrida y los comparten todas las opciones.

### Duplicar Aulas Máster con un código nuevo

`Catálogo de aulas → Duplicar Aulas Máster` lee `duplicar_master.xlsx`
(junto al script) con tres columnas: `ID Máster origen`, `ID Máster nuevo` y
`Nombre nuevo`. Por cada fila crea un curso con el ID SIS nuevo y le copia
**todo** el contenido del origen (`course_copy_importer`).

- El origen se busca por **código de materia** entre las activas, así que
  `TIC-49048-00000` (cinco ceros) encuentra `TIC-49048-000000`.
- El aula nueva nace en la **subcuenta del origen** y en el **periodo del
  nivel de su código nuevo** (105/106), sin publicar.
- Antes de crear nada se validan todas las filas. Se rechaza una fila si el
  origen no existe o su código está repetido, si el ID nuevo no es
  `<CÓDIGO>-000000`, si se repite en el archivo, si su código ya es de un
  aula activa o si el ID ya existe en Canvas, y también si le falta el
  nombre. Las rechazadas salen en el informe con su motivo.
- Simula por defecto. Si el curso se crea pero la copia falla, el informe
  lo marca con el ID del curso nuevo: una segunda corrida lo rechazaría por
  ya existir.

### Lo que escribe en Canvas

Todo vive en `Configuración del aula → Configuraciones del curso`, va
etiquetado como acción en el menú —quien entra a esa rama buscando un
inventario no debe encontrarse un cambio masivo disfrazado de informe— y
comparte las mismas salvaguardas:

| Acción | Endpoint | Campos |
|---|---|---|
| Publicar / despublicar | `PUT courses/:id` | `course[event]` = `offer` / `claim` |
| SpeedGrader filtrado por grupo | `PUT courses/:id/settings` | `filter_speed_grader_by_student_group` |
| Anuncios recientes en la portada | `PUT courses/:id/settings` | `show_announcements_on_home_page` + `home_page_announcement_limit` |

El campo del SpeedGrader es **el mismo que usa `01_forums.py`**, para que los
dos scripts no discrepen sobre qué significa "SpeedGrader activado".

Al **desactivar** los anuncios no se toca el número configurado: Canvas lo
conserva, y pisarlo borraría el valor que el aula ya tenía para cuando se
vuelva a activar. Al activarlos, cambiar solo el número (de 3 a 8, con la
opción ya activa) **sí cuenta como cambio** — el ajuste está "como se quiere"
únicamente cuando coinciden *todos* sus campos.

Una diferencia de coste entre las dos familias: el estado de publicación
viene gratis en el listado de cursos, así que se filtra **antes** de tocar
nada. Los ajustes de `settings` hay que preguntárselos a Canvas curso por
curso (1 GET por aula), y el "ya estaba así" se decide dentro. Por eso la
simulación es especialmente útil ahí: hace los GET y dice cuántas cambiarían,
sin escribir ni una.

Cuatro salvaguardas:

1. **Se elige el alcance** —todas, o solo un periodo— y cada opción dice
   cuántas aulas son antes de elegirla.
2. **Solo se tocan las que hace falta.** De las 1231 aulas reales, 1226 ya
   están publicadas: «publicar todas» son **5 escrituras, no 1231**. Las que
   ya están como se quieren se reportan como `Ya estaba así` sin gastar una
   llamada.
3. **Simula por defecto** (`preguntar_modo`), y en ejecución real pide
   confirmación con el número de aulas delante.
4. **Un fallo no detiene el lote.** Canvas **rechaza despublicar un curso que
   ya tenga entregas** de estudiantes; el script avisa antes de empezar
   cuántas de las elegidas tienen estudiantes, deja que Canvas responda, y
   anota su negativa por aula en la hoja `Fallidas` — esas aulas quedan como
   estaban. Y si no se pudo *leer* la configuración de un aula, eso tampoco
   se lee como «ya estaba así»: sale como error y no se escribe.

El informe (`publicacion_<verbo>_<ts>.xlsx` o `ajuste_<slug>_<ts>.xlsx`, con
sufijo `_simulado` en las simulaciones) trae el valor antes y después de cada
aula.

Agregar un ajuste nuevo de esta familia es declarar un `Ajuste` —su nombre y
el diccionario de campos que hay que dejar puestos— y colgarlo del menú. El
motor (leer, comparar, escribir solo si difiere, reportar) ya está.

### Herramientas del profesor: la LTI de la página de Tareas

`Validación de módulo` **no es una herramienta suelta**: es una actividad con
`submission_types=["external_tool"]`, 0 puntos, apuntando a
`academico.poligran.edu.co/encuesta/lticanvas`. Lo que en la interfaz se ve
como "el bloque donde está" es su **grupo de tareas**.

**Se identifica por la URL, nunca por el nombre.** El nombre es justamente lo
que puede estar mal: en la instancia real hay aulas que la llaman `Validación
del módulo`. Buscarla por nombre dejaría fuera exactamente las que hay que
arreglar.

Seis operaciones: informe · renombrar la LTI · renombrar su grupo ·
publicar · despublicar · crearla donde falte · crearla en cursos por ID
(cualquier curso, no solo aulas máster, y con la URL que se indique).

Lo que se ve hoy en la instancia:

| | Periodo 105 | Periodo 106 |
|---|---|---|
| Nombre de la LTI | 57/60 correcto, 3 `Validación del módulo` | 40/40 correcto |
| Nombre del grupo | 59/60 `Herramientas profesor` | 38/40 `Herramientas Profesor` |
| Publicada | 0/60 | 1/40 |

Dos variantes distintas del grupo, ninguna igual a `Herramientas del
profesor`, así que renombrarlo toca prácticamente todo el corpus.

**Renombrar el grupo lo arrastra entero**: se lleva a todas las actividades
que vivan dentro. Se comprobó antes de construirlo — en la muestra la LTI
está sola o acompañada solo de `Creación de preguntas` (otra LTI docente),
con **cero actividades con nota** en ese grupo. Aun así, el informe trae la
columna `otras_en_el_grupo` y la acción declara en su detalle a quién
arrastra, para que la comprobación se pueda repetir antes de cada corrida.

`Creación de preguntas` (`.../pregunta/lticanvas`) tiene exactamente la misma
forma: darle el mismo tratamiento es declarar otra `HerramientaLTI` y
colgarla del menú.

### Gestión de LTI: las que viven dentro de un módulo

`LTI_Asistencia_Encuentros` —la de `https://ltiasesorias.poligran.edu.co`— está
montada de **otra forma** que la de arriba: no es una actividad sino un **ítem
de módulo** (`ExternalTool`), y su "bloque" es un **módulo** de Canvas.

Eso son dos objetos distintos, cada uno con su propio publicado/despublicado,
y de ahí que sean cuatro interruptores y no dos:

| Acción | Endpoint | Campos |
|---|---|---|
| Publicar / despublicar la LTI | `PUT courses/:id/modules/:mid/items/:iid` | `module_item[published]` |
| Publicar / despublicar el bloque | `PUT courses/:id/modules/:mid` | `module[published]` + `module[skip_content_tags]` |
| Renombrar la LTI | `PUT courses/:id/modules/:mid/items/:iid` | `module_item[title]` |
| Renombrar el bloque | `PUT courses/:id/modules/:mid` | `module[name]` |
| Crear la LTI | `POST courses/:id/modules/:mid/items` | `type=ExternalTool` + `content_id` + `external_url` |
| Eliminar la LTI | `DELETE courses/:id/modules/:mid/items/:iid` | — |
| Eliminar el bloque | `DELETE courses/:id/modules/:mid` | — |
| Eliminar duplicados | los dos DELETE anteriores, sobre las copias que sobran | — |

`skip_content_tags` es lo que hace que el bloque se toque **solo a él**: sin
ese campo Canvas arrastra a su contenido (el "Publicar módulo y todos los
elementos" de la interfaz), y entonces publicar el bloque publicaría además
la LTI, dejando sin sentido la opción de publicarla aparte. Ojo con la
consecuencia práctica, que el menú avisa: **un módulo despublicado esconde su
contenido aunque el ítem de dentro siga publicado**.

**El módulo se encuentra siguiendo al ítem, nunca por su nombre.** Lo que se
vio al muestrear 40 de las 1233 aulas:

| | Observado |
|---|---|
| Título del ítem | `LTI_Asistencia_Encuentros` en 40/40 |
| Nombre del módulo | `Asistencia` en 26, `Asistencia de encuentros sincrónicos` en 13 |
| Ítems dentro del módulo | 1 (solo la LTI) en todas |
| Casos borde | un aula **sin** la LTI; un aula con la LTI **dos veces**, en dos módulos |

Buscar el módulo por nombre dejaría fuera a un tercio de las aulas. Cuando la
LTI está **repetida** se actúa sobre **todas** sus ubicaciones y la fila lo
dice en el detalle: dejar una a medias es peor que las dos iguales, y decidir
cuál es "la buena" no le toca a este script.

#### Los nombres estándar

| | Acordado | Lo que hay hoy (150 aulas) |
|---|---|---|
| La LTI | `LTI: Asistencia de encuentros sincrónicos` | `LTI_Asistencia_Encuentros` en 146, otra variante en 1 |
| El bloque | `Registro de asistencia` | `Asistencia` en 105, `Asistencia de encuentros sincrónicos` en 42 |

**No los lleva ni una sola aula**, que es justo lo que viene a corregir
`Renombrar`. Y es también la razón de identificar por URL: por nombre no se
encontraría ninguna.

Renombrar no genera conflicto con la LTI, por dos cosas comprobadas:

1. **El título del ítem es independiente del nombre de la herramienta.** La
   LTI de asistencia está instalada en la **cuenta** —`external_tools` solo la
   devuelve con `include_parents`— y el ítem la apunta por `content_id`. La
   prueba está en el propio corpus: `ECA-51263-000000` tiene hoy el ítem
   titulado `Asistencia de encuentros sincrónicos` apuntando a la misma
   herramienta `2525`, que se sigue llamando `LTI_Asistencia_Encuentros`.
2. **Nada se busca por nombre**, así que después de renombrar el informe y los
   interruptores la siguen encontrando.

A diferencia del grupo de tareas de `Validación de módulo`, renombrar el
bloque **no arrastra a nadie**: los 147 medidos contienen solo la LTI.

#### Crear

Reutiliza el bloque de asistencia que ya exista (se llame como se llame, se
compara normalizado) y solo crea `Registro de asistencia` cuando no hay
ninguno — las 4 aulas sin la LTI que se midieron no tienen **ningún** módulo.
El bloque nuevo va **de primero** (146 de 147 lo están) y queda como las
demás: **bloque publicado, LTI despublicada**.

Dos rarezas de Canvas que el código sortea, ninguna documentada: el endpoint
de creación de módulos **no acepta `published`** (nacen despublicados, así que
el estado se pone después con un PUT y `skip_content_tags` para no arrastrar
al ítem), y el de creación de ítems tampoco, así que el estado del ítem se
fuerza explícitamente en vez de confiar en el que herede del bloque. El
`content_id` se resuelve buscando la herramienta por dominio; si no hay
ninguna instalada para esa URL el ítem se crea igual y el informe lo avisa —
sin herramienta detrás, no lanza.

#### Eliminar — lo único que no se deshace

Todo lo demás de este script se corrige volviendo a lanzar la acción
contraria. Un borrado, no. Por eso lleva tres cosas que las otras acciones no
tienen:

1. **Segunda confirmación** antes de escribir (`confirmacion_extra`).
2. **El informe deja los ids** del ítem y del módulo borrados, para poder
   reconstruirlo con `Crear`.
3. **Se niega a borrar un bloque que contenga algo más que la LTI.** Hoy no
   pasa en ninguna de las 147 medidas, pero el día que pase el script no debe
   ser quien lo descubra borrándolo.

Y el orden importa: borrar el bloque **se lleva la LTI dentro**; al revés es
imposible, porque al bloque se llega siguiendo al ítem — si la LTI ya no está,
no hay rastro que seguir.

#### Eliminar duplicados

Cada aula debe tener **una sola** LTI de asistencia. En el censo completo de
las 1227 aulas máster activas:

| | |
|---|---|
| Con una sola | 1217 |
| **Con dos** | **10** (8 en el periodo 105, 2 en el 106) |
| Sin la LTI | 0 |

Las 10 tienen la misma forma: dos bloques distintos, los dos llamados
`Registro de asistencia`, cada uno con un solo ítem, uno en la posición 1 y
otro en la 2.

Cuál se queda lo decide una **regla fija**, para que la misma aula se resuelva
igual se corra cuando se corra:

1. La que esté en un bloque con el **nombre estándar**, si solo una lo está —
   si alguien ya arregló una de las dos, esa es la buena.
2. Si no, la que esté **más arriba** en el curso (menor posición del módulo), y
   a igual posición **la más antigua** (menor id).

La publicación **no** entra en el criterio: las dos copias suelen estar igual,
y elegir por ahí haría que la misma aula se resolviera distinto según cuándo
se corra.

De cada copia que sobra se borra el ítem **y su bloque si queda vacío** — el
caso normal. Un bloque con más contenido se conserva: lo que sobra es la LTI
repetida, no lo que la acompañe. Un aula con una sola copia, o sin la LTI, se
reporta `Ya estaba así` y no como error: pasarla sobre las 1227 no debe
producir mil errores para decir que casi todas están bien.

#### El informe

El informe (`lti_asistencia_encuentros_<ts>.xlsx`) trae una fila **por
ubicación**, no por aula, con el módulo donde vive, los dos nombres, los dos
estados de publicación y qué más hay en el bloque; y hojas aparte para
`Sin_La_LTI`, `LTI_Despublicada`, `Modulo_Despublicado`, `Nombre_Distinto`,
`Bloque_Distinto` y `Duplicadas`.

Las diez acciones comparten el tronco de las otras LTI —alcance (incluido
**un solo curso pegando su URL**, que es como se prueba antes de soltar el
lote), simulación por defecto, confirmación con el número delante e informe
con el antes y el después—. Añadir la siguiente LTI de esta forma es declarar
otra `LtiDeModulo` y colgarla del menú, que es exactamente lo que se hizo con
el simulador.

#### Simuladores (PLEXIN): misma forma, otra manera de nacer

`PLEXIN` —la de `apiplexin.poligran.edu.co`— es un ítem de módulo dentro de un
bloque, igual que la de asistencia, así que hereda las **once** operaciones
sin duplicar una línea de motor. Lo que cambia es **cómo nace**, y son campos
de la declaración (`SIMULADOR_PLEXIN`) y no constantes del módulo justamente
para que añadir la segunda LTI no cambiara el comportamiento de la primera:

| | Asistencia | Simulador |
|---|---|---|
| Título del ítem | `LTI: Asistencia de encuentros sincrónicos` | `PLEXIN` |
| Nombre del bloque | `Registro de asistencia` | `Simuladores` |
| La LTI nace | despublicada | **publicada** |
| El bloque nace | publicado | publicado |
| Abre | empotrada en la página | **en pestaña nueva** (`new_tab`) |
| Posición del bloque | 1 | **2**, detrás de asistencia |
| Reutiliza un bloque que diga | `asistencia` | `simulador` |

Los tres cambios tienen su por qué:

- **nace publicada** porque el simulador no se prepara para abrirlo después,
  se entrega funcionando;
- **abre en pestaña nueva** porque PLEXIN autentica contra su propio dominio
  y dentro del iframe de Canvas eso choca con las cookies de terceros;
- **el bloque va en la posición 2** porque los dos se crean arriba, y sin
  esto se pelearían por el primer puesto según el orden en que se corran las
  dos opciones del menú.

La `pista_bloque` (`simulador` / `asistencia`) se usa **solo al crear**, para
reutilizar un bloque que ya sirva en vez de dejar dos en la misma aula. Nunca
para encontrar la LTI: a eso se llega siempre por la URL. Y está separada por
LTI a propósito: es lo que impide que el simulador acabe dentro del bloque de
asistencia o al revés.

> ⚠️ El `dominio` con el que se compara es **solo el host**, sin la ruta. La
> URL del simulador trae `/ApiPlexin/Auth/AuthorizationCanvas` y esa ruta
> cambia entre instalaciones: compararla entera daría «no lo tiene» en aulas
> que sí lo tienen.

#### Cuidado: hay DOS informes que dicen «Simuladores»

Responden preguntas distintas, así que **dan números distintos a propósito**:

| | 📦 Contenidos › censo completo | 🧰 Gestión de LTI › Simuladores (PLEXIN) |
|---|---|---|
| Pregunta | ¿dónde está? | ¿cómo está montado el bloque? |
| Mira | los 5 sitios (herramienta instalada, ítem de módulo, actividad, navegación, HTML) | **solo** ítems de módulo |
| Identifica por | dominio **o** nombre | solo por URL |
| Escribe en Canvas | no, solo lee | sí |

Consecuencia práctica: **«Crear LTI de Simulador donde falte» no ve** el
simulador puesto como actividad ni como pestaña de navegación, así que en un
aula que lo tenga por esa vía creará además el ítem de módulo. Antes de
soltar el lote conviene pasar el censo de 📦 Contenidos.

### Simuladores: dónde aparece PLEXIN (censo completo)

> Este es el **censo**, y solo lee. Para **administrar** la LTI del módulo
> —publicarla, renombrarla, crearla, borrarla— está ⚙️ Configuración del aula
> › 🧰 Gestión de LTI › 🎮 Simuladores (PLEXIN). Los dos informes dan números
> distintos a propósito: ver la tabla comparativa en esa sección.

El simulador es una LTI llamada PLEXIN que apunta a
`apiplexin.poligran.edu.co`. Canvas deja huella de ella en sitios distintos y
ninguno es *el* sitio, así que se miran todos y el informe dice en cuál
apareció —de eso depende qué hay que arreglar:

| Dónde | Qué significa el «publicado» |
|---|---|
| Herramienta instalada en el curso | no aplica: se instala, no se publica |
| Ítem de módulo | el botón publicar/despublicar de la interfaz |
| Actividad con entrega por LTI | idem, sobre la actividad |
| Navegación del curso | la pestaña oculta existe pero el estudiante no la ve |
| HTML de una página | **opcional**, se pregunta antes (ver abajo) |

Se compara por **dominio**, no por la URL completa: la ruta cambia entre
instalaciones y atarse a ella daría «no lo tiene» en aulas que sí lo tienen.
Las URLs encontradas se reportan tal cual, para poder confirmar cuál se usa.

**El barrido del HTML de las páginas es opcional** porque Canvas no devuelve
el cuerpo de la página en el listado: hay que pedir cada página por separado,
una llamada por página. Sobre ~1200 aulas eso son decenas de miles de
llamadas y el barrido pasa de minutos a horas. El script lo pregunta antes de
empezar.

Dos columnas que no hay que confundir: `tiene_simulador` y
`visible_estudiantes`. Un ítem despublicado es un aula que **sí** lo tiene y
que **no** lo muestra, y son dos arreglos distintos. Y lo que no se pudo
mirar (un 403 de permisos) queda en `revision_incompleta`, para que ese «No»
nunca se lea como ausencia.

### Actividades: los grupos de la página de Tareas

`/courses/:id/assignments` muestra las actividades agrupadas en **assignment
groups**. El acuerdo es que haya dos, en este orden:

| Posición | Grupo | Qué lleva |
|---|---|---|
| 1 | `Tareas` | las actividades calificables |
| 2 | `Herramientas del profesor` | las LTI de 0 puntos |

El segundo ya lo normaliza la rama de [Herramientas del
profesor](#herramientas-del-profesor-la-lti-de-la-página-de-tareas), que llega
a él **siguiendo a la LTI**. Esta rama normaliza el **primero**, y hace falta
otro camino porque ahí no hay ninguna LTI que seguir.

#### «Con ponderación» no sirve para encontrarlo

Medido sobre 100 cursos de los dos universos:

| | Resultado |
|---|---|
| `group_weight` | **0.0 en todos los grupos** |
| `apply_assignment_group_weights` | **False en todos los cursos** |

La ponderación por grupos está desactivada en la instancia, así que buscar «el
grupo con ponderación» no devolvería ninguno. Lo que sí distingue al grupo es
su **contenido**: lleva actividades con `points_possible > 0`. Las LTI del
profesor están a 0 puntos en las 66 medidas, sin una excepción.

Y el criterio es fiable: **99 de 100 cursos tienen exactamente un grupo con
actividades calificables**.

#### Cómo se elige el grupo cuando hay más de uno

El centésimo es el que manda en el diseño. El curso 100770 tenía `Tareas` con 2
calificables e `Imported Assignments` con 3. La regla:

1. entre los grupos con calificables, el que **ya se llama `Tareas`** (se
   compara normalizado);
2. si ninguno lo lleva, el de **más arriba**.

Lo que **no** se usa es «el que más calificables tenga»: en ese curso habría
elegido `Imported Assignments` (3 > 2), justo el equivocado.

#### Consolidar: mover primero, borrar después

`DELETE assignment_groups/:id` acepta `move_assignments_to`, que mueve y borra
de una vez. **No se usa**, y el motivo es el modo de fallo: si ese parámetro va
vacío o con un id equivocado, **Canvas borra las actividades del grupo**. Es la
única llamada de todo el script capaz de destruir el trabajo de un aula entera.

En su lugar:

1. se mueve cada actividad con `PUT assignments/:id`, y el PUT lleva **solo**
   `assignment[assignment_group_id]` — ni fechas, ni puntos, ni publicación;
2. se **relee** el grupo para comprobar que quedó vacío;
3. solo entonces se borra, y el `DELETE` lleva además `move_assignments_to`
   apuntando al destino, por si algo se colara entre el paso 2 y el 3.

Cuesta N+1 llamadas en vez de 1, sobre ~2% de los cursos. A cambio, un corte a
mitad deja actividades movidas y el grupo en pie —un estado que se arregla
volviendo a lanzar la acción— y el `DELETE` nunca llega a un grupo con algo
dentro.

#### Lo que no se toca nunca

- **Las actividades**, salvo el grupo al que pertenecen.
- **`Herramientas del profesor`**: está protegido. No se borra ni se usa como
  origen, porque el acuerdo es que siga existiendo en la posición 2. Se
  reconoce por la **URL** de sus LTI (`encuesta/lticanvas` y
  `pregunta/lticanvas`), nunca por su nombre: hay grupos llamados
  `Validación de módulo` porque tomaron el de su LTI.
- **Un curso con la ponderación por grupos activada**: ahí mover una actividad
  de grupo sí cambia la nota, así que consolidar se **niega** y lo reporta. Si
  la ponderación no se pudo leer se supone **encendida**, que es lo contrario
  de suponer que da igual.

Dos matices del protegido que el código distingue y conviene conocer:

- un grupo es el protegido si lleva LTI del profesor **y ninguna calificable**.
  En el aula 19742 `Tareas` lleva una LTI además de sus seis calificables: ese
  es el **destino**, no el protegido;
- `Laboratorio` (`laboratorios.poligran.edu.co`) es una LTI que vive en un
  grupo y **no** es una herramienta del profesor, así que no protege nada.

#### El orden

Se compara la posición **relativa**, no el número: un curso con los dos grupos
en las posiciones 2 y 3 se ve correcto en la interfaz y no se toca. Un grupo
solo, sin vecino, ya está de primero aunque su número sea otro. Y las aulas con
grupos de sobra se reportan sin tocar: hay que consolidarlas antes, porque con
un tercer grupo en medio el orden no se puede dejar bien.

#### El informe

`grupos_de_tareas_<ts>.xlsx`, con una fila por aula y hojas para cada cosa que
hay que arreglar: `Nombre_Distinto`, `Hay_Que_Consolidar`, `Orden_Distinto`,
`Sin_Grupo_Calificable`, `Sin_Grupo_Protegido` y `Ponderacion_Activa`.

### E-Books

No son una LTI: son un **botón de HTML** pegado dentro del cuerpo de una
página, con un enlace a `ebooks.poligran.edu.co`. Canvas no indexa eso, así
que hay que leer el HTML — lo mismo que en los simuladores sale carísimo.

Aquí sale barato porque solo viven en **dos páginas**: `Inicio` y `Material
de trabajo`. Se pide el listado de páginas (una llamada, y ahí vienen los
títulos) y solo se descarga el cuerpo de esas dos. El menú ofrece tres
alcances:

| Modo | Coste | Sobre ~1200 aulas |
|---|---|---|
| 1. Solo esas dos páginas | ~3 llamadas/aula | minutos |
| 2. Esas dos + barrido completo de las que queden ciegas **(recomendado)** | ~3, más ~26 sobre las pocas ciegas | minutos |
| 3. Todas las páginas de todas las aulas | ~26 llamadas/aula | horas |

El **modo 2** es el que cierra el único agujero real del inventario sin pagar
el precio del 3: un aula sin ninguna de las dos páginas sale de la primera
pasada con un "No tiene E-Book" que no significa nada, así que se repasa
entera solo a esas. En la instancia real son 135 de 1231 — ~3.500 llamadas en
vez de las ~32.000 del modo 3.

Como el alcance puede variar entre aulas dentro de una misma corrida, cada
fila lleva el suyo en la columna `alcance` y el resumen cuenta por aula: un
"modo global" mentiría.

Los títulos se comparan **normalizados** —sin tildes, sin mayúsculas y sin la
numeración de delante— porque el mismo nombre aparece escrito de varias
formas (`3. Material de trabajo`, `Material de Trabajo`, `material de
trabajo`); el slug de la URL sirve de respaldo cuando el título no coincide.

El conteo va por **URL distinta**: el botón trae la misma dirección en el
`href` y en el `data-api-endpoint` que Canvas añade solo, y contar las dos
duplicaría todos los E-Books del informe. Un mismo E-Book enlazado desde las
dos páginas también cuenta una vez — como recurso del aula es uno.

Un aula donde **no exista ninguna** de las dos páginas sale marcada: ahí no
se miró nada y el «No tiene E-Book» no significa nada. Que falte solo una de
las dos se anota en `paginas_esperadas_ausentes` pero no dispara el aviso —
en la instancia real casi ninguna aula tiene las dos (718 solo `Inicio`, 365
solo `Material de trabajo`), así que avisar de todas ahogaría el caso que sí
importa.

Cuidado con dos "activo" distintos: la **clasificación** la da el ID SIS, y el
**estado** (publicado / sin publicar) es el `workflow_state` de Canvas. Van en
columnas separadas para que un aula bien codificada pero despublicada no
desaparezca del informe.

## Los otros dos: construir y repartir

Suenan parecido y no lo son. Ambos terminan llamando al mismo
endpoint de Canvas (`content_migrations` con `course_copy_importer`), pero
resuelven momentos distintos del ciclo de vida de un aula.

| | `script_cargue_contenidos.py` | `contents_migration.py` |
|---|---|---|
| **Qué hace** | Monta un aula nueva desde cero | Propaga un aula ya montada |
| **De dónde saca el contenido** | Un archivo ZIP del proveedor | Un aula máster que ya vive en Canvas |
| **A dónde va** | Un curso nuevo (o uno existente vacío) | Los NRC hijos de esa máster |
| **Cuándo se usa** | Al recibir el material de un aula | Cada periodo, al abrir los NRC |
| **Destinos por corrida** | Uno | Decenas |

### `script_cargue_contenidos.py` — construir el aula

El insumo es un **ZIP** que llega del proveedor de contenidos. El script lo
extrae, normaliza la estructura de carpetas, sube los archivos, detecta el
contenido interactivo, actualiza las páginas y vincula los PDF a sus
actividades. Al terminar hay un aula máster lista.

Se ejecuta **una vez por aula**, cuando el contenido es nuevo. El ZIP se busca
en `AULAS_MASTER_ZIP_DIR`.

### `contents_migration.py` — repartir el aula

El insumo es el **ID de Canvas de un aula máster** que ya existe. Del
`sis_course_id` (`MYE-42734-000000`) extrae el código de materia y encuentra
sus NRC hijos en los periodos que se elijan.

Se ejecuta **cada periodo**, y toca decenas de cursos por corrida. Por eso
tiene dos salvaguardas que el otro no necesita:

- **Modo diagnóstico** (solo lectura), que compara cada NRC con su máster y
  dice cuánto ha divergido antes de tocar nada.
- **Bloqueo por entregas**: un NRC cuyas tareas ya tienen entregas de
  estudiantes se descarta entero. Canvas *agrega* en vez de reemplazar, así
  que migrar sobre un curso en marcha destruiría trabajo sin deshacer.

## En qué orden se usan

```
inventario_aulas_master.py        (¿qué aulas hay y cuáles están bien?)

ZIP del proveedor
      │
      ▼  script_cargue_contenidos.py   (una vez, al recibir el material)
 Aula máster  MYE-42734-000000
      │
      ▼  contents_migration.py         (cada periodo)
 NRC hijos    MYE-42734-202680-K1-10639
              MYE-42734-202680-K1-10640
              ...
```

## Archivos de apoyo

`templates_aulasmaster.xlsx`, `GM_ESC562.xlsx` y `course_front.html` son
recursos de `script_cargue_contenidos.py` y se versionan junto a él.

## Nota histórica

`contents_migration.py` se llamó `01_migrar_a_nrcs.py`. Su suite es
`tests/test_migrar_nrcs.py`, que conserva el nombre anterior.
