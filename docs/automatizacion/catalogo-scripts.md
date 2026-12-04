# Catálogo de Scripts

Referencia de todos los scripts operativos del proyecto, organizados por dominio. Para cada script se indica su propósito, archivo de entrada, salida generada y si ya usa `canvas_toolkit`.

**Leyenda:**
- `canvas_toolkit` — usa la librería central del proyecto
- `legacy` — usa `utils/` o llamadas directas a `requests`; pendiente de migración

---

## 02 — Gestión de Cursos

### `scripts/02_courses/duplicacion/duplicate_courses.py`

Duplica múltiples cursos en Canvas de forma concurrente (hasta 10 simultáneos) usando migraciones de contenido.

| | |
|---|---|
| **Entrada** | Excel con IDs de cursos a duplicar (`cursos.xlsx` en la misma carpeta) |
| **Salida** | Cursos duplicados en la cuenta destino; log de estado por migración |
| **Variables de entorno** | `ACCESS_TOKEN`, `TARGET_ACCOUNT_ID` (default: `311`) |
| **Configurable en el script** | `MAX_CONCURRENT_COURSES` (default: 10), `MAX_MIGRATION_TIME` (default: 600s) |

---

### `scripts/02_courses/01_pregrado_presencial/00_courses.py` `canvas_toolkit`

Crea cursos masivamente en Canvas y copia el contenido de un curso fuente (Blueprint/Master) hacia cada curso recién creado. Omite los cursos que ya están marcados como creados en el Excel.

| | |
|---|---|
| **Entrada** | `scripts/02_courses/01_pregrado_presencial/GruposPorFranja.xlsx` |
| **Columnas requeridas** | `ID SIS`, `NOMBRE_CURSO`, `CURSO CREADO` |
| **Salida** | Excel + CSV de reporte en `data/02_creación_de_cursos/00_pregrado_presencial/` |
| **Configurable en el script** | ID del curso fuente para la migración de contenido |

---

### `scripts/02_courses/00_auditoria/06_auditoria_cursos.py` `canvas_toolkit`

Auditoría de cursos por período, **solo lectura**, con dos niveles de informe: nivel CURSO (actividades, ponderación, profesores, estudiantes matriculados, verificación de SUBGRUPOS) y nivel ACTIVIDAD (fechas unlock/due/lock, ponderación y publicación por actividad).

| | |
|---|---|
| **Entrada** | Uno o más `canvas_term_id` (interactivo); opción de filtrar por IDs de curso |
| **Salida** | Excel multi-hoja en `data/02_courses/00_auditoria/` (con timestamp) |
| **Nota v3** | La aplicación masiva de fechas que tenía este script se retiró; esa función vive en `fechas_actividades_periodos.py` |

---

### `scripts/02_courses/05_content_links/contenido_pages.py` `canvas_toolkit`

Audita el contenido HTML de las páginas de los cursos usando BeautifulSoup y valida sus enlaces: detecta enlaces e imágenes rotos, páginas sin contenido y recursos servidos por HTTP inseguro. Solo lectura.

| | |
|---|---|
| **Entrada** | Períodos académicos, pedidos por consola. `--timeout` fija la espera por enlace |
| **Salida** | `data/02_courses/content_links/informe_paginas_enlaces_<periodos>_<fecha>.xlsx` |
| **Dependencia adicional** | `beautifulsoup4` |
| **Cuidado** | Puede tardar mucho: cada enlace externo es una petición |

---

## 02c — Creación de Cursos desde Plantilla

### `scripts/02_courses/04_plantilla/00_crear_desde_plantilla.py` `canvas_toolkit`

Crea cursos en Canvas copiando el contenido de un curso plantilla/blueprint. Consolida y reemplaza `13 - CrearSemilleros.py`, `9_CreateCourse.py` y `11 - CrearMódulosInducción.py`.

| | |
|---|---|
| **Entrada** | `scripts/02_courses/04_plantilla/cursos_plantilla.xlsx` |
| **Columna requerida** | `NOMBRE_CURSO` |
| **Columnas opcionales** | `ID_SIS`, `ACCOUNT_ID`, `TERM_ID`, `SOURCE_COURSE_ID` |
| **Valores por defecto** | Se ingresan interactivamente al iniciar (account_id, source_course_id, term_id) |
| **Salida** | Cursos creados en Canvas + Excel de resultados en `data/02_courses/plantilla/` |
| **Nota** | La migración de contenido se inicia pero no se monitorea (async) |

---

## 03 — Usuarios

### `scripts/03_users/03_course_users/00_export_course_users.py` `canvas_toolkit`

Exporta el listado de usuarios matriculados en un curso de Canvas a un archivo Excel.

| | |
|---|---|
| **Entrada** | Canvas Course ID (ingresado interactivamente) |
| **Salida** | Excel con todos los campos de usuario en `data/03_users/course_users/` |

---

### `scripts/03_users/01_enrollments/00_enrollment.py` `canvas_toolkit`

Matricula o desmatricula usuarios en masa en Canvas a partir de un Excel. Soporta múltiples roles y procesa las filas marcadas como activas.

| | |
|---|---|
| **Entrada** | `scripts/03_users/01_enrollments/matriculaciones.xlsx` |
| **Columnas requeridas** | `Matriculación` (activo/inactivo), `role`, `id_user`, `url_course` |
| **Salida** | Excel de reporte en `data/01_enrollments/` con estado de cada operación |

---

### `scripts/03_users/01_enrollments/03_matricula_por_nrc.py` `canvas_toolkit`

Matricula usuarios en cursos identificados por su **NRC** (el último tramo del ID SIS: `ART-41318-202660-B1-`**`10190`**), sin tener que traducir a mano PIDM y NRC a ids de Canvas. El usuario se identifica por PIDM o por correo institucional, con los lookups exactos de Canvas. Como el NRC se reutiliza cada periodo, la búsqueda devuelve varios cursos; el script lista solo los de periodos del último año —vigentes primero— para que el operador confirme cuál es, y deja los anteriores en una opción del mismo menú. Resuelve y muestra el plan completo antes de tocar Canvas, y omite a quien ya esté matriculado con ese mismo rol.

| | |
|---|---|
| **Modo individual** | Interactivo: PIDM o correo + uno o varios NRC separados por coma |
| **Entrada (modo masivo)** | `scripts/03_users/01_enrollments/matriculas_nrc.xlsx` (o la ruta que se indique) |
| **Columnas** | `PIDM` o `CORREO` (basta una) · `NRC` (uno o varios separados por coma) · `ROL` (opcional) |
| **Roles** | Menú con el catálogo de la cuenta si la API lo permite; hoy responde 403, así que se usa el catálogo local (Estudiante 3, Docente 4, Observador 7, Operador 35) con salida para escribir un `role_id` |
| **Salida** | Excel de reporte en `data/01_enrollments/` con una fila por matrícula intentada |
| **Nota** | Tiene modo simulación (dry-run) y matricula en estado `active` sin enviar el correo de notificación |

---

### `scripts/03_users/01_enrollments/00_docentes/01_enrollment_docentes.py` `canvas_toolkit`

Matricula docentes en sus cursos resolviendo automáticamente los identificadores de negocio: PIDM → Canvas User ID, PERIODO + NRC → Canvas Course ID. Lee un Excel compartido por OneDrive sin modificarlo.

| | |
|---|---|
| **Entrada** | Excel `Matriculación de docentes en Canvas.xlsx` (ruta configurable) |
| **Columnas requeridas** | `PIDM`, `PERIODO`, `PARTE_PERIODO`, `NRC`, `ROL` |
| **Fuente auxiliar** | `terms_power_bi.csv` para mapear período → canvas_term_id |
| **Salida** | Reporte de matriculaciones con estado por docente |
| **Nota** | El Excel de origen nunca se modifica (es compartido y editado manualmente) |

---

### `scripts/03_users/04_subgrupos/00_subgrupos.py` `canvas_toolkit`

Crea la pestaña SUBGRUPOS de un curso y reparte a los estudiantes en subgrupos de trabajo (máx. 5, mín. 3), o distribuye a los que se matricularon después sin mover a nadie. También renombra al estándar una pestaña que ya exista conservando su distribución, elimina pestañas de grupos (irreversible, con respaldo previo) e informa de la distribución actual de todas las pestañas. Incluye el informe de pendientes por asignar y el cuerpo del correo para los coordinadores de facultad.

| | |
|---|---|
| **Entrada** | `data/00_asignaturas/asignaturas_subgrupos.xlsx` (hoja `asignaturas_subgrupos`, con la columna `FACULTAD`) + periodos de `data/00_terms/`. Para encargos sueltos, los cursos también se pueden dar por ID de la URL (pegados con coma) o desde un `.xlsx`/`.csv` con la columna de ID SIS, sin pasar por el catálogo |
| **Salida** | `data/03_users/subgrupos/`: distribución aplicada, informe de estado, pendientes por facultad y `<informe>_correo.html` |
| **Matrícula temporal** | Sí — se matricula como Operador solo durante las escrituras de cada curso, con diario en `matriculas_pendientes.json` |
| **Cuidado** | La opción de eliminar pestañas borra grupos y membresías sin vuelta atrás: escribe un respaldo Excel de la distribución y exige teclear `BORRAR` |
| **Nota** | El reparto es aleatorio pero reproducible: la semilla sale del `course_id` |

---

### `scripts/03_users/01_enrollments/01_paresmen/02_enrollment_paresmen.py` `canvas_toolkit`

Reasigna los cursos de un par evaluador (PARESMEN): le retira **todas** sus matrículas actuales y le matricula los cursos de la solicitud como Observer. Las dos fases son una sola unidad — si la limpieza falla, no se matricula nada.

| | |
|---|---|
| **Entrada** | `paresmen.xlsx` junto al script, con las hojas `users` y `courses` |
| **Salida** | Reporte Excel de la reasignación, en la carpeta del script |
| **Cuidado** | El retiro usa `task=delete`: borra la matrícula y no es reversible. Exige confirmación |

---

### `scripts/03_users/02_profile/00_user_profile.py` `canvas_toolkit`

Consulta el perfil de un usuario por su ID de Canvas (nombre, correo, login, zona horaria). Es la única consulta de perfil del repositorio: el historial de usuario identifica al estudiante, pero no muestra sus datos de cuenta.

| | |
|---|---|
| **Entrada** | ID de Canvas del usuario, por consola |
| **Salida** | Perfil en pantalla; opcionalmente `data/03_users/profile/profile_<id>.xlsx` |

---

### `scripts/03_users/00_history_user/00_historial_usuario.py` `canvas_toolkit`

Busca un estudiante por SIS_ID o PIDM y genera un reporte Excel de su historial en Canvas. Hace dos preguntas independientes: **qué matrículas** incluir (solo activas / el historial / el panorama completo con las inactivas y eliminadas) y, cuando hay más de un periodo, **cuáles periodos** interesan.

Con la matrícula eliminada Canvas deja de exponer las entregas del estudiante (403/404 en los endpoints de submissions). En esos cursos el informe trae el curso, el estado y la fecha de la matrícula, las actividades y el historial de acceso, pero la calificación sale como `Sin datos` — que no es lo mismo que "no entregó", y por eso tampoco entra en los acumulados del comparativo.

| | |
|---|---|
| **Entrada** | SIS_ID o PIDM del estudiante (ingresado interactivamente por consola) |
| **Salida** | Excel en `data/03_users/`: |
| | — **Resumen**: una fila por curso con periodo, estado de la matrícula, última conexión, actividades y calificación |
| | — **Comparativo_Periodos**: acumulado por periodo (cursos, actividades, % logrado, cursos sin calificación accesible). Solo con más de un periodo |
| | — **Historial_Acceso**: páginas visitadas en el rango elegido, con fecha, hora e IP |
| | — **Actividades_Calificaciones**: puntaje obtenido vs máximo por actividad ponderada |
| | — **Act_&lt;periodo&gt;**: el mismo detalle separado por periodo. Solo con más de un periodo |
| **Ojo** | Canvas purga los page views pasado ~1 año: en periodos antiguos `Historial_Acceso` puede salir vacío aunque el estudiante sí haya entrado. Las calificaciones no tienen esa limitación |

---

## 04 — Actividades

### `scripts/04_activities/assignments/02_ampliacion_actividades.py` `canvas_toolkit`

Amplía las fechas de entrega de actividades y gestiona intentos por estudiante (overrides). Menú de 9 opciones: por cursos, por períodos, un estudiante, estudiantes tardíos, lote desde la base de solicitudes, estado de actividades, reversión e informe. Arranca preguntando simulación (dry-run) o ejecución real.

| | |
|---|---|
| **Entrada (opción 5 — lote)** | `scripts/04_activities/assignments/estudiantes_tardios.csv` con columnas `PIDM` y `curso_id` |
| **Entrada (opciones 1–4)** | Interactiva: IDs de curso/período o, en la opción 4, PIDM o cédula del estudiante |
| **Entrada (opción 6 — base de solicitudes)** | `Ampliación de Fechas.xlsx` en OneDrive (`AMPLIACIONES_FILE` para otra ruta) |
| **Entrada (opción 4 — cédula)** | `Ambientes de Aprendizaje BI/Banner Data/Matriculados_con_Materias.xlsx` en OneDrive (`MATRICULADOS_FILE` para otra ruta): traduce `NUMERO_DOCUMENTO` → `PIDM` filtrando por `AÑO` (actual y anterior) |
| **Salida** | Overrides aplicados en Canvas; Excel de informe de sesión |

---

### `scripts/04_activities/assignments/01_fechas_actividades.py` `canvas_toolkit`

Aplica fechas a las actividades de todos los cursos de un período usando **offsets relativos** (semana y día desde el inicio de clases) en lugar de fechas absolutas. Detecta automáticamente qué cursos son nuevos en el período con una sola llamada paginada.

| | |
|---|---|
| **Entrada 1** | `Calendario de actividades - Oferta Académica Virtual.xlsx` (hojas "Pregrado" y "Posgrado"). El primer bloque (semanas 1–8) sirve para los periodos de primer y de segundo bloque, y el transversal para los de 16 semanas |
| **Entrada 2** | `terms_power_bi.csv` con columna `ID TERM CANVAS` |
| **Entrada 3** | `recesos_academicos.csv` junto a la plantilla: vacaciones por nivel (`NIVEL DE ESTUDIO`, `INICIO`, `FIN`, `DESCRIPCION`, días incluidos). Durante un receso el calendario se detiene: las fechas desde el inicio del receso se corren sus semanas completas y ninguna actividad abre ni cierra dentro de él |
| **Excluidas** | Las herramientas del profesor (`Validación de módulo`, `Creación de preguntas`): son LTI en la página de Tareas que siempre van sin fecha y sin calificación. Se reconocen por la URL de la LTI —no por el nombre, que varía entre aulas— y no se emparejan ni aparecen en la cobertura ni en los reportes |
| **Salida** | Fechas aplicadas en Canvas; registro local de cursos procesados por término |
| **Ventaja** | Un solo Excel de referencia sirve para cualquier período futuro |

---

### `scripts/04_activities/ampliacion_tardios/00_ampliacion_por_sis.py` `canvas_toolkit`

Amplía las actividades vencidas de estudiantes concretos, a partir de un Excel de pares (estudiante, curso) identificados por sus códigos SIS. La ampliación se aplica como un override personal: afecta solo a ese estudiante y no toca las fechas que ven sus compañeros.

| | |
|---|---|
| **Entrada** | `data.xlsx` junto al script, con las columnas `ID_SIS` y `PIDM` |
| **Salida** | `data/04_activities/ampliacion_tardios/`: resultado por fila y descartes con su motivo |
| **Nota** | El periodo viaja dentro del propio `ID_SIS`; un curso que viva en otro término se descarta antes de tocar nada |

---

### `scripts/04_activities/ampliacion_tardios/01_ampliacion_por_pidm.py` `canvas_toolkit`

Amplía los quizzes vencidos de una lista de estudiantes que NO trae el curso (p. ej. un extracto de Banner por región). Descubre en Canvas los cursos activos de cada estudiante, se queda con los de los términos de su `PERIODO BANNER` elegidos por el operador (por defecto, los vigentes) y aplica el mismo flujo de `00_ampliacion_por_sis.py`.

| | |
|---|---|
| **Entrada** | Excel con `PIDM` y `PERIODO BANNER` (ruta por argumento, o `data_pidm.xlsx` junto al script) |
| **Salida** | `data/04_activities/ampliacion_tardios/ampliacion_<archivo>_*.xlsx`: resultado por actividad y descartes |
| **Nota** | Filtro opcional "vencidas desde DD/MM/YYYY" para acotar a la fecha de la novedad; volver a correrlo no reamplía lo ya ampliado |

---

### `scripts/04_activities/assignments/03_informe_actividades.py` `canvas_toolkit`

Auditoría de actividades de Canvas LMS para uno o varios períodos. Consolida la reportería de los scripts legacy `actividades_fechasv3.py` y `fechas_v4.py`.

| | |
|---|---|
| **Entrada** | Uno o más `canvas_term_id` (ingresados interactivamente) |
| **Informe 1 — Ponderaciones** | Total actividades y `points_possible` por curso; Top-10; cursos sin actividades |
| **Informe 2 — Fechas** | `unlock_at / due_at / lock_at` por actividad; hoja "Próximas 30 días"; hoja "Sin fechas" |
| **Informe 3 — Multi-período** | Comparativa consolidada entre todos los períodos cargados |
| **Informe 4 — Bancos** | Bancos de preguntas por curso: cantidad, preguntas totales, promedio por banco, Top-20, cursos sin bancos (absorbe las métricas de `auditoria_bancos.py`) |
| **Salida** | Excel en `data/04_activities/informes/` |

---

## 02c — Aulas Máster (Carga de Contenido)

### `scripts/02_courses/03_aulas_master/script_cargue_contenidos.py` `canvas_toolkit`

Único punto de entrada del módulo. Pipeline completo de carga de contenido desde ZIP: extracción → normalización de carpetas → subida de archivos → detección de contenido interactivo → actualización de páginas (presentación, cierre, complementarios, material de trabajo, front-del-curso, material fundamental) → vinculación de PDFs a actividades.

| | |
|---|---|
| **Entrada** | Nombre del ZIP en la carpeta `AULAS_MASTER_ZIP_DIR` (variable de entorno; default: `~/Documents` del usuario actual) + selección interactiva de plantilla |
| **Recursos** | `templates_aulasmaster.xlsx`, `GM_ESC562.xlsx`, `course_front.html` (versionados en la misma carpeta) |
| **Salida** | Contenido cargado y páginas actualizadas en Canvas |
| **Nota** | El pipeline modular anterior (`run_upload.py`, `upload_aulamaster_refactored.py`, `managers/`, `models/`, `config/`, `local_utils/`) se eliminó en la v3: dependía de `utils.api_client` (borrado con `legacy/`) y duplicaba este script |

---

### `scripts/02_courses/03_aulas_master/contents_migration.py` `canvas_toolkit`

Migra los contenidos de un Aula Máster ya montada en Canvas a sus NRC hijos. **No confundir con `script_cargue_contenidos.py`**, que construye el aula desde el ZIP del proveedor: este parte de un aula que ya existe y la reparte. Ver el `README.md` de la carpeta.

| | |
|---|---|
| **Entrada** | ID de Canvas del aula máster + los periodos a procesar |
| **Salida** | `data/02_courses/03_aulas_master/`: diagnóstico y resultado por NRC |
| **Matrícula temporal** | Sí — como Operador, con diario en `matriculas_pendientes.json` |
| **Salvaguardas** | Modo diagnóstico de solo lectura; un NRC cuyas tareas ya tienen entregas se descarta entero |

---

### `scripts/02_courses/03_aulas_master/inventario_aulas_master.py` `canvas_toolkit`

Censo, control de calidad y administracion de las Aulas Máster (cursos semilla / BluePrint) alojadas en los periodos de Canvas 105 y 106. Menú jerárquico declarado entero —`Catálogo de aulas`, `Configuración del aula`, `Contenidos`, `Usuarios`, `Comunicación`— con las funciones aún no construidas visibles y marcadas `(pendiente)`, para que el propio menú sirva de mapa de lo previsto. Todo sale de una sola descarga de cursos por corrida.

**El mismo kit aplica a los cursos de cualquier periodo académico.** Ninguna de las acciones pregunta si el curso es un aula máster: lo único atado a las semillas era de dónde salía la lista. Con «Cambiar el origen» se pasa de los periodos 105/106 a los periodos que se elijan por nivel e INGRESO — reutilizando `canvas_toolkit.cli.seleccionar_periodos`, el mismo selector de `01_fechas_actividades.py` — y allí se actúa sobre todos los cursos del término. La única excepción es el movimiento de aulas, que se rechaza fuera de las semillas porque sus destinos se deducen del código SIS y del diseño instruccional.

| | |
|---|---|
| **Entrada** | Ninguna para las Aulas Máster: los periodos son constantes del script (`105`, `106`), configurables con `AULAS_MASTER_TERM_IDS`. Para los cursos de periodo, el INGRESO o el ID de término, vía `data/00_terms/terms_power_bi.csv` |
| **Origen de los cursos** | `Aulas Máster` (105/106, se actúa sobre las activas) o `Periodos académicos` (se actúa sobre todos los cursos del término, con filtro opcional por clasificación). El movimiento de aulas solo existe en el primero |
| **Salvaguardas fuera de las semillas** | El aviso de estudiantes matriculados sale en los dos sentidos (publicar destapa el curso; despublicar lo rechaza Canvas si hay entregas) y la ejecución real sobre cursos con estudiantes pide una segunda confirmación |
| **Salida** | `data/03_aulas_master/`: `inventario_aulas_master_<ts>.xlsx`, `aulas_master_activas_<ts>.xlsx` y `simuladores_plexin_<ts>.xlsx` |
| **Clasificación** | Aula máster activa (ID SIS `<CÓDIGO>-000000`, p. ej. `TIC-52650-000000`) · Termina en -000000 con código irregular · Curso con NRC · Sin ID SIS · ID SIS con otro formato |
| **Reglas que verifica** | Un código, una sola aula (hoja `Codigos_Duplicados`) · el nivel del código concuerda con su periodo — 4=Pregrado→105, 5=Posgrado→106 (hoja `Periodo_Equivocado`) |
| **E-Books** | Cuenta los enlaces a `ebooks.poligran.edu.co` incrustados en el HTML de las paginas `Inicio` y `Material de trabajo`, que es donde va el boton. Solo baja el cuerpo de esas dos (~3 llamadas por aula). Tres alcances: solo esas dos; esas dos y un barrido completo de las aulas donde no exista ninguna (recomendado); o todas las paginas de todas las aulas. El alcance de cada aula queda en su columna |
| **Herramientas del profesor** | `Validacion de modulo` es una ACTIVIDAD con `submission_types=[external_tool]` que apunta a `academico.poligran.edu.co/encuesta/lticanvas`; su "bloque" es el grupo de tareas. Se identifica por la URL y NO por el nombre, que es lo que puede estar mal. Informe + renombrar la LTI, renombrar su grupo, publicar/despublicar, crearla donde falte y crearla en cursos por ID (cualquier curso, con la URL que se indique) |
| **Escribe en Canvas** | Solo en `Configuracion del aula > Configuraciones del curso`: publicar/despublicar (`course[event]=offer`/`claim`), SpeedGrader filtrado por grupo (`filter_speed_grader_by_student_group`, el mismo campo que `01_forums.py`) y anuncios recientes en la portada (`show_announcements_on_home_page` + `home_page_announcement_limit`). Todas simulan por defecto, piden confirmacion con el numero de aulas delante, solo escriben donde el valor difiere, y anotan por aula el rechazo de Canvas. Todo lo demas es solo lectura |
| **Simuladores** | Busca la LTI **PLEXIN** (`apiplexin.poligran.edu.co`) en la herramienta instalada, los ítems de módulo, las actividades con entrega por LTI y la navegación del curso. El barrido del HTML de las páginas es **opcional** y se pregunta: cuesta una llamada por página |
| **Paralelismo** | `CANVAS_HILOS` (por defecto 6), compartida con `03_informe_actividades.py` |
| **Nota** | «Activa» lo define el ID SIS, no el `workflow_state`; y «tener el simulador» no es «que el estudiante lo vea» (ítem despublicado, pestaña oculta). Cada cosa va en su columna, y lo que no se pudo revisar sale en `revision_incompleta` para que un «No» por permisos no se lea como ausencia |

---

### `scripts/04_activities/discussions/01_forums.py` `canvas_toolkit`

Audita y configura los foros de los cursos de las asignaturas del catálogo: verifica publicación, rúbrica, imagen institucional, grupos SUBGRUPOS y SpeedGrader. **Escribe en Canvas** desde el menú (asociar a SUBGRUPOS, fijar, publicar, rúbrica, SpeedGrader), con simulación (dry-run) o ejecución real al arrancar.

| | |
|---|---|
| **Entrada** | Período y asignaturas elegidos por consola, sobre el catálogo `data/00_asignaturas/asignaturas_subgrupos.xlsx` (o `asignaturas_foros.csv`) |
| **Operador** | Las ediciones de rúbrica usan una matrícula temporal con el rol Operador; la opción 9 limpia las pendientes |
| **Salida** | Excel en `data/04_activities/discussions/` con una fila por foro y columnas booleanas |
| **Configurable en el script** | `IMAGE_URL_TO_CHECK` — URL de la imagen institucional a verificar |

---

## 06 — Bancos de Preguntas

### `scripts/04_activities/quizzes_question_banks/01_questions.py` `canvas_toolkit`

Procesa archivos Word (`.docx`) con preguntas estructuradas y las sube automáticamente a Canvas como bancos de preguntas.

| | |
|---|---|
| **Entrada** | Archivo `.docx` con preguntas en formato estructurado |
| **Salida** | Banco de preguntas creado directamente en Canvas |
| **Configurable en el script** | ID del curso destino, ruta del archivo Word |

---

## 06 — Notas

### `scripts/06_notas/nota_actividad.py` `canvas_toolkit`

Informes de calificaciones de los cursos que se elijan, en tres tipos: nota por actividad, nota por curso o ambos. Incluye estadísticas, entregas sin calificar y entregas tardías.

| | |
|---|---|
| **Entrada** | Por consola: períodos completos, o cursos específicos por ID, por búsqueda de nombre o código, o desde un archivo CSV/TXT |
| **Salida** | Excel en `data/06_notas/` (`informe_notas_…_<fecha>.xlsx`); en modo períodos, una hoja por período |
| **Nota** | Solo lectura: no modifica ninguna calificación |

---


## 07 — Warehouse (ELT sobre DuckDB)

El warehouse no es un script del catálogo sino un paquete propio,
`canvas_warehouse/`, que depende de `canvas_toolkit`. Sus tres comandos se
ejecutan desde la raíz con `python -m canvas_warehouse <subcomando>`; el SQL de
las vistas vive en `canvas_warehouse/sql/`. Se listan aquí para que el
catálogo siga respondiendo "qué se puede ejecutar".

### `python -m canvas_warehouse provisioning` (`canvas_warehouse/provisioning.py`)

Descarga el informe `provisioning_csv` de Canvas (users, courses, enrollments, terms, sections, admins) para uno o varios periodos, lo carga crudo en DuckDB y aplica la capa de vistas. Es la alternativa automatizada a bajar esos informes a mano desde Cuenta > Configuración > Informes.

| | |
|---|---|
| **Entrada** | `--term <id>` (repetible; sin él, toda la cuenta). Con `--solo-cargar` recarga la descarga más reciente sin volver a pedirla, o las que se indiquen con `--carpeta` |
| **Salida** | CSV crudos en `data/warehouse/raw/<term>_<fecha>/` y la base `data/warehouse/canvas.duckdb` |
| **Cuota** | Cada informe cuesta unos 7 puntos de cuota de la API |
| **Cuidado** | La base contiene datos personales de toda la institución; está en `.gitignore` y no debe salir del equipo |

### `python -m canvas_warehouse sistema-evaluacion` (`canvas_warehouse/sistema_evaluacion.py`)

Carga el catálogo del Sistema de Evaluación (3 modelos, 22 planes, 128 actividades) desde CSV versionados y aplica su capa de vistas. No consume la API de Canvas: los CSV son la transcripción de los tres PDF oficiales de lineamiento y constituyen el "debe ser" contra el que se validarán los cursos. Ver [`sistema-evaluacion.md`](../warehouse/sistema-evaluacion.md).

| | |
|---|---|
| **Entrada** | Los cinco CSV de `data/00_sistema_evaluacion/` (versionados en git) |
| **Salida** | Tablas `raw_se_*` y vistas `dim_*`/`fact_*`/`rpt_*` en `data/warehouse/canvas.duckdb` |
| **Cuota** | Ninguna: no habla con Canvas |
| **Nota** | Idempotente. Imprime el cuadro de integridad y devuelve código 1 si alguna de las 14 reglas falla |

### `python -m canvas_warehouse diccionario-cd2` (`canvas_warehouse/diccionario_cd2.py`)

Genera el Excel del diccionario de datos de Canvas Data 2: la matriz de tablas y campos a habilitar, con una hoja por informe (notas, fechas de actividades, almacenamiento). Es el entregable para tramitar el acceso ante Instructure. No consume la API de Canvas ni toca DuckDB: la fuente de verdad son los dos documentos de `docs/`, y este comando produce la vista tabular de lo mismo para quien necesita marcar items en una hoja.

| | |
|---|---|
| **Entrada** | Ninguna. El contenido vive en el propio módulo, transcrito de [`diccionario-datos.md`](../warehouse/canvas-data-2/diccionario-datos.md) y [`campos-seguimiento.md`](../warehouse/canvas-data-2/campos-seguimiento.md) |
| **Salida** | `-o RUTA` (por defecto un `.xlsx` en `data/`), con una hoja por informe mas la hoja `Criticos` |
| **Cuota** | Ninguna: no habla con Canvas |
| **Nota** | Las advertencias van en columna propia y en la hoja `Criticos`: son la parte que se pierde al pasar de prosa a celdas |

---


## local/ — Utilidades Locales (sin API Canvas)

### `scripts/local/planes_de_estudio/01_planes_estudio.py`

Copia la hoja "Estructura" de un Excel plantilla a múltiples archivos de planes de estudio. Opera sobre archivos locales — no consume la API de Canvas.

| | |
|---|---|
| **Entrada** | `Template.xlsx` (hoja `Estructura`) + carpeta `Planeación de Aulas Master` |
| **Salida** | Archivos Excel actualizados, con respaldo `<nombre>_backup_<fecha>.xlsx` de cada uno |
| **Variables de entorno** | `PLANES_ESTUDIO_DIR` (opcional; por defecto se resuelve en OneDrive, probando la carpeta con y sin sufijo `(1)`) |
| **Nota** | Pide confirmación antes de sobrescribir y respalda cada archivo |

---


## legacy/ — Scripts anteriores

`scripts/legacy/` contiene todos los scripts de la arquitectura anterior, pendientes de migración o conservados como referencia.

| Subcarpeta | Contenido |
|---|---|
| `clear_activities_dates/` | Limpieza de fechas de actividades (era `03_`) |
| `activities_dates/` | Actualización de fechas absolutas (era `04_`) |
| `notas/` | Consulta de notas y calificaciones (era `08_`) |
| `supletorios/` | Gestión de cursos supletorios (era `11_`) |
| `courses/` | Versión anterior de creación de cursos |
| `controllers/` | Capa de negocio de la arquitectura MVC original |
| `models/` | Modelos de datos de la arquitectura MVC original |
| `utils/` | Cliente API y helpers de la arquitectura MVC original |
| `examples/` | Ejemplo de uso de la arquitectura MVC (obsoleto) |
| `others/` | Scripts experimentales y de talleres |

---

## Estado de migración a canvas_toolkit

| Carpeta | Estado |
|---|---|
| `04_activities/discussions` | ✅ Migrado |
| `02_courses/01_pregrado_presencial` | ✅ Migrado |
| `03_users/00_history_user` | ✅ Migrado |
| `03_users/01_enrollments` | ✅ Migrado |
| `04_activities/01_periodos` | ✅ Migrado |
| `04_activities/quizzes_question_banks` (01_questions.py) | ✅ Migrado |
| `02_courses/00_auditoria` | ✅ Migrado |
| `02_courses/02_configuraciones` | ✅ Migrado |
| `02_courses/05_content_links` | ✅ Migrado |
| `04_activities/00_ampliación` | ✅ Migrado |
| `02_courses/03_aulas_master` | ✅ Migrado (v3; pipeline modular eliminado) |
| `local/planes_de_estudio` | Sin API (local) |
| `02_courses/04_plantilla` | ✅ Migrado |
| `03_users/03_course_users` | ✅ Migrado |
| `02_courses/duplicacion` | ✅ Migrado |
| `03_users/02_profile` | ✅ Migrado |
| `04_activities/assignments` (01_informe_actividades.py) | ✅ Migrado |
| `legacy/activities_dates/` | ✅ Migrado / Eliminado |
| `legacy/` | Pendiente de migración o eliminación |
