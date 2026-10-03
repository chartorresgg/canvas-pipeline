# Diccionario de datos — tres informes vía Canvas Data 2

Especificación de las tablas y campos de Canvas Data 2 (CD2) necesarios para
que Instructure entregue tres informes: **notas**, **fechas de actividades** y
**almacenamiento de cursos**.

Escrito el 4 de septiembre de 2026.

> **Fuente.** Todos los campos de este documento se verificaron contra el
> esquema oficial del *namespace* `canvas` en el
> [portal de documentación de Instructure](https://developerdocs.instructure.com/services/dap/dataset/dataset-namespaces/dataset-canvas).
> Los campos marcados con ⚠️ tienen una advertencia en su sección: significan
> algo distinto de lo que su nombre sugiere.

---

## Índice

1. [Qué se pidió y qué se está entregando](#1-qué-se-pidió-y-qué-se-está-entregando)
2. [Convenciones](#2-convenciones)
3. [Informe 1 · Notas](#3-informe-1--notas)
4. [Informe 2 · Fechas de actividades](#4-informe-2--fechas-de-actividades)
5. [Informe 3 · Almacenamiento de cursos](#5-informe-3--almacenamiento-de-cursos)
6. [Tablas comunes a los tres informes](#6-tablas-comunes-a-los-tres-informes)
7. [Resumen: tablas a solicitar](#7-resumen-tablas-a-solicitar)
8. [Preguntas abiertas](#8-preguntas-abiertas)

---

## 1. Qué se pidió y qué se está entregando

El requerimiento parte de una premisa que conviene precisar antes de seguir,
porque cambia el alcance de dos de los tres informes.

### 1.1 La premisa a ajustar

> "Esos informes, el 1 y 3 no los genera la UI de Canvas."

**El informe 3 sí lo genera Canvas hoy.** Existe un informe de administrador
llamado *Course Storage* (`course_storage_csv`), disponible en
`Administrador → Configuración → Informes`, que entrega el almacenamiento
consumido por curso. Se descarga con la Reports API — el mismo mecanismo que
este repositorio ya usa en `canvas_warehouse/provisioning.py`,
con el token que ya se tiene.

Eso no invalida pedirlo por Canvas Data; sí cambia la urgencia:

| Informe | ¿UI / Reports API hoy? | ¿Necesita CD2? |
|---|---|---|
| 1 · Notas | Parcial — hay export de gradebook por curso | **Sí**, para histórico y para todos los cursos a la vez |
| 2 · Fechas de actividades | No — no hay informe nativo | **Sí** (o REST, como se hace hoy) |
| 3 · Almacenamiento | **Sí** — `course_storage_csv` | Opcional — CD2 añade el detalle por archivo |

**Recomendación:** solicitar los tres a CD2 de todas formas (el trámite de
acceso es el mismo y ya está en la [hoja de ruta, fase 4](../../arquitectura/vision-y-arquitectura-objetivo.md#fase-4--ampliar-continuo)),
pero resolver el 3 con `course_storage_csv` desde ya, porque no hay que
esperar a nadie.

### 1.2 Qué es lo que realmente se entrega a Instructure

Un matiz sobre el mecanismo, para evitar una expectativa equivocada:

> **Canvas Data 2 no entrega informes. Entrega tablas.**

No se le encarga a Instructure "el informe de notas" para que ellos lo
construyan. CD2 replica tablas crudas del modelo de datos de Canvas mediante la
Data Access Platform (DAP), y el informe se arma del lado nuestro con SQL —
exactamente como ya se hace en `canvas_warehouse/sql/views.sql`.

Por eso este documento se organiza como **diccionario de datos**: define qué
tablas y campos hay que replicar, y qué vista `rpt_*` se construye con ellos.

---

## 2. Convenciones

- **Tipos:** los del esquema DAP (`int64`, `float64`, `datetime`, `bool`,
  `enum`, `json`).
- **`| None`** significa que el campo admite nulos.
- **PK / FK:** clave primaria / foránea, con la tabla referenciada.
- **Capa:** en qué capa del *medallion* aterriza — `raw_*` (bronce),
  `dim_*`/`fact_*` (plata), `rpt_*` (oro).

Todas las tablas pertenecen al *namespace* `canvas` de CD2.

---

## 3. Informe 1 · Notas

### 3.1 La decisión de fondo: `submissions` o `scores`

Canvas guarda las calificaciones en dos tablas distintas que responden
preguntas distintas. Elegir mal es el error más común al construir este
informe.

| | `submissions` | `scores` |
|---|---|---|
| Grano | Una fila por **estudiante × actividad** | Una fila por **matrícula × ámbito de nota** |
| Responde | ¿Qué sacó Ana en el Quiz 3? | ¿Qué nota lleva Ana en el curso? |
| Equivale a | Una celda del libro de calificaciones | La columna *Total* del libro |

**Recomendación: solicitar ambas.** `submissions` es el detalle y es la que
permite reconstruir cualquier agregado; `scores` es el total ya calculado por
Canvas, con las ponderaciones de grupos de actividades aplicadas. Recalcular
`scores` a mano desde `submissions` es posible pero implica replicar las reglas
de ponderación de Canvas — trabajo innecesario y una fuente de discrepancias
frente a lo que ve el docente.

### 3.2 Tabla `submissions` — detalle por actividad

Grano: una fila por estudiante y actividad. Es la tabla central del informe.

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `assignment_id` | FK → `assignments` | Actividad calificada |
| `user_id` | FK → `users` | Estudiante |
| `course_id` | FK → `courses` | Curso |
| `grader_id` | FK → `users` \| None | Quién calificó. Nulo si la calificó el sistema |
| `score` | float64 \| None | **Puntaje numérico.** El campo a usar para cualquier cálculo |
| `grade` | str \| None | ⚠️ Nota *formateada* según `grading_type`: puede ser `"85"`, `"B+"` o `"complete"`. Es texto, no sirve para promediar |
| `submitted_at` | datetime \| None | Cuándo entregó el estudiante. Nulo si nunca entregó |
| `graded_at` | datetime \| None | Cuándo se calificó |
| `posted_at` | datetime \| None | ⚠️ **Cuándo la nota se hizo visible al estudiante.** Nulo = calificada pero oculta. Crítico: sin filtrar por este campo el informe muestra notas que el estudiante todavía no puede ver |
| `workflow_state` | enum | `submitted`, `graded`, `pending_review`, `unsubmitted`, `deleted` |
| `submission_type` | enum \| None | `online_upload`, `online_quiz`, `discussion_topic`, `online_text_entry`, … |
| `attempt` | int32 \| None | Número de intento |
| `excused` | bool \| None | Estudiante eximido: no cuenta para el total |
| `late` | bool \| None | Entregada después de `due_at` |
| `missing` | bool \| None | No entregada y ya venció |
| `late_policy_status` | enum \| None | Estado fijado *manualmente* por el docente: `late`, `missing`, `extended`, `none` |
| `seconds_late` | int64 \| None | Segundos de retraso. Cruza con los scripts de ampliación de tardíos |
| `points_deducted` | float64 \| None | Puntos descontados por la política de entrega tardía |
| `grade_matches_current_submission` | bool \| None | `false` = el estudiante reenvió después de calificado |
| `extra_attempts` | int32 \| None | Intentos adicionales concedidos |
| `redo_request` | bool \| None | El docente pidió rehacer |
| `anonymous_id` | str \| None | Identificador para calificación anónima |
| `created_at` / `updated_at` | datetime | Auditoría |

> **Nota sobre `score` vs. `grade`:** para el `rpt_notas` usar siempre `score`.
> `grade` solo sirve para mostrar la etiqueta tal como la ve el docente.

> **Nota sobre entregas ausentes:** `submissions` contiene filas con
> `workflow_state = 'unsubmitted'` para estudiantes que nunca entregaron. No
> filtrarlas: son precisamente las que alimentan la alerta de deserción
> descrita en el [nivel 3 de valor](../../arquitectura/vision-y-arquitectura-objetivo.md#32-el-valor-en-tres-niveles).

### 3.3 Tabla `scores` — totales por matrícula

Grano: una fila por matrícula y ámbito (curso completo, grupo de actividades o
período de calificación).

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `enrollment_id` | FK → `enrollments` | ⚠️ Se une por **matrícula**, no por usuario. Un estudiante con dos matrículas tiene dos filas |
| `course_score` | bool | ⚠️ **El filtro decisivo.** `true` = nota total del curso; `false` = nota parcial de un grupo o período |
| `assignment_group_id` | FK → `assignment_groups` \| None | Grupo al que corresponde la nota parcial |
| `grading_period_id` | FK → `grading_periods` \| None | Período de calificación |
| `current_score` | float64 \| None | Nota **sobre lo calificado hasta ahora** (ignora lo no calificado) |
| `final_score` | float64 \| None | Nota **contando lo no entregado como cero** |
| `unposted_current_score` | float64 \| None | `current_score` incluyendo notas aún ocultas |
| `unposted_final_score` | float64 \| None | `final_score` incluyendo notas aún ocultas |
| `current_points` | float64 \| None | Puntos acumulados (no porcentaje) |
| `final_points` | float64 \| None | Puntos finales |
| `unposted_current_points` | float64 \| None | Variante sin publicar |
| `unposted_final_points` | float64 \| None | Variante sin publicar |
| `override_score` | float64 \| None | Nota fijada manualmente por el docente, que reemplaza a la calculada |
| `workflow_state` | enum | `active` o `deleted` |
| `created_at` / `updated_at` | datetime | Auditoría |

> **`current_score` vs. `final_score` — la distinción que más equivocaciones
> produce.** A mitad de semestre, un estudiante que va perfecto en lo entregado
> tiene `current_score = 100` y `final_score = 40`. Ninguna está mal: responden
> preguntas distintas. Para *rendimiento actual* va `current_score`; para
> *proyección de riesgo* va `final_score`. **La regla institucional debe
> escribirse antes de construir la vista**, o dos informes darán cifras
> distintas — el escenario de inconsistencia advertido en la
> [justificación](../../arquitectura/vision-y-arquitectura-objetivo.md#31-el-problema-enunciado-con-precisión).

> **`override_score` no es opcional.** Si el docente fijó una nota manual, esa
> es la nota real del estudiante. Una vista que ignore este campo reporta mal
> justo los casos revisados a mano:
> `COALESCE(override_score, current_score)`.

### 3.4 Tablas de apoyo del informe de notas

| Tabla | Para qué |
|---|---|
| `assignments` | Nombre de la actividad y `points_possible` (ver [§4.1](#41-tabla-assignments--definición-de-la-actividad)) |
| `assignment_groups` | Nombre y peso del grupo — necesario para explicar cómo se compone la nota |
| `enrollments` | Une `scores` con `users` y `courses`; filtra por `type` y `workflow_state` |
| `users` / `courses` / `enrollment_terms` | Dimensiones descriptivas ([§6](#6-tablas-comunes-a-los-tres-informes)) |

Campos de `assignment_groups` relevantes: `id`, `name`, `context_id` (→ curso),
`group_weight` (float64, peso porcentual), `position`, `rules` (json, reglas
tipo *descartar la nota más baja*), `workflow_state`.

### 3.5 Vista objetivo

```sql
-- rpt_notas_actividad  ← submissions ⋈ assignments ⋈ users ⋈ courses
--   Grano: estudiante × actividad. Detalle del libro de calificaciones.
--   Filtrar posted_at IS NOT NULL para reflejar lo que el estudiante ve.

-- rpt_notas_curso      ← scores ⋈ enrollments ⋈ users ⋈ courses
--   Grano: estudiante × curso. WHERE course_score = true
--   Nota final = COALESCE(override_score, current_score)
```

---

## 4. Informe 2 · Fechas de actividades

Este informe tiene una complicación que no es evidente y que ya está resuelta
en el repositorio: **una actividad no tiene una sola fecha de vencimiento.**

`scripts/04_activities/assignments/01_fechas_actividades.py` y
`00_historial_usuario.py` ya manejan la lógica de *overrides*; la misma regla
debe replicarse aquí.

### 4.1 Tabla `assignments` — definición de la actividad

Campos relevantes para fechas (la tabla tiene ~55 columnas; se listan las que
el informe necesita):

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `title` | str \| None | Nombre de la actividad |
| `context_id` | FK → `courses` | Curso. ⚠️ Se llama `context_id`, no `course_id` |
| `context_type` | enum | Siempre `'Course'` en la práctica. Filtrar por él |
| `due_at` | datetime \| None | **Fecha de vencimiento base.** Nulo = sin fecha |
| `unlock_at` | datetime \| None | Apertura: antes de esta fecha no es visible |
| `lock_at` | datetime \| None | Cierre: después ya no se puede entregar |
| `all_day` | bool | La fecha no tiene hora específica |
| `points_possible` | float64 \| None | Puntaje máximo |
| `grading_type` | enum \| None | `points`, `percent`, `letter_grade`, `gpa_scale`, `pass_fail`, `not_graded` |
| `submission_types` | list[enum] \| None | Formatos de entrega admitidos |
| `workflow_state` | enum | `published`, `unpublished`, `deleted`. ⚠️ Filtrar: las no publicadas no le existen al estudiante |
| `only_visible_to_overrides` | bool | ⚠️ `true` = la fecha base **no aplica a nadie**; solo valen los overrides |
| `assignment_group_id` | FK → `assignment_groups` \| None | Grupo de actividades |
| `allowed_attempts` | int32 \| None | Límite de intentos (`-1` = sin límite) |
| `important_dates` | bool | Marcada como fecha importante |
| `position` | int32 \| None | Orden dentro del grupo |
| `peer_reviews_due_at` | datetime \| None | Vencimiento de las revisiones entre pares |
| `created_at` / `updated_at` | datetime | Auditoría |

### 4.2 Tabla `assignment_overrides` — fechas diferenciadas

Aquí está la razón por la que este informe no es un simple `SELECT due_at`.

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `assignment_id` | FK → `assignments` \| None | Actividad afectada |
| `quiz_id` | FK → `quizzes` \| None | Quiz afectado (si el override es de quiz clásico) |
| `set_type` | enum \| None | A quién aplica: `CourseSection`, `Group`, `ADHOC` (lista de estudiantes), `Course` |
| `set_id` | int64 \| None | Id de la sección o grupo. ⚠️ Nulo cuando `set_type = 'ADHOC'` |
| `title` | str | Etiqueta del override |
| `due_at` | datetime \| None | Vencimiento que reemplaza al de la actividad |
| `unlock_at` | datetime \| None | Apertura que reemplaza |
| `lock_at` | datetime \| None | Cierre que reemplaza |
| `due_at_overridden` | bool | ⚠️ **Si es `false`, `due_at` se hereda de la actividad**, no se sobrescribe |
| `unlock_at_overridden` | bool | Ídem para apertura |
| `lock_at_overridden` | bool | Ídem para cierre |
| `all_day` | bool \| None | La fecha no tiene hora específica |
| `workflow_state` | enum | `active` o `deleted`. Filtrar `active` |
| `created_at` / `updated_at` | datetime | Auditoría |

### 4.3 Tabla `assignment_override_students` — overrides individuales

Necesaria únicamente cuando `set_type = 'ADHOC'`, donde el override aplica a
estudiantes nombrados uno a uno. Sin esta tabla, esos casos quedan sin resolver.

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `assignment_override_id` | FK → `assignment_overrides` | Override al que pertenece |
| `user_id` | FK → `users` | Estudiante afectado |
| `assignment_id` | FK → `assignments` \| None | Actividad |
| `quiz_id` | FK → `quizzes` \| None | Quiz |
| `workflow_state` | enum | Estado |
| `created_at` / `updated_at` | datetime | Auditoría |

### 4.4 La regla de resolución de fecha

El orden de precedencia, que debe quedar escrito en la vista:

```
Fecha efectiva para un estudiante:
  1. Override ADHOC que lo nombre                    (el más específico)
  2. Override de su grupo
  3. Override de su sección
  4. due_at de la actividad                          (el general)
     — salvo que only_visible_to_overrides = true,
       en cuyo caso la actividad no le aplica.

En cada nivel: usar el valor solo si el flag *_overridden correspondiente
es true; si no, seguir bajando.
```

> **Advertencia.** Un informe de fechas construido sin overrides parecerá
> correcto —devuelve una fila por actividad, con fechas plausibles— y estará
> mal justamente para los estudiantes con ampliación, que son los que
> interesan. Es el tipo de error silencioso que el documento de visión señala
> como [más peligroso que no tener el dato](../../arquitectura/vision-y-arquitectura-objetivo.md#34-el-riesgo-de-no-hacerlo-bien).

### 4.5 Quizzes clásicos

Los *quizzes* clásicos que no son actividades calificadas no aparecen en
`assignments`. Si el informe debe cubrirlos, hay que añadir `quizzes`
(campos análogos: `id`, `title`, `context_id`, `due_at`, `unlock_at`,
`lock_at`, `workflow_state`, `quiz_type`, `points_possible`).
Ver [pregunta abierta 8.3](#83-el-informe-de-fechas-incluye-quizzes-clásicos-y-foros-calificados).

### 4.6 Vista objetivo

```sql
-- rpt_fechas_actividades ← assignments ⋈ courses ⋈ enrollment_terms
--   Grano: actividad. Fechas base + conteo de overrides.

-- rpt_fechas_efectivas   ← + assignment_overrides ⋈ assignment_override_students
--   Grano: estudiante × actividad. Aplica la regla de precedencia de §4.4.
```

---

## 5. Informe 3 · Almacenamiento de cursos

Recordatorio de [§1.1](#11-la-premisa-a-ajustar): esto se puede resolver hoy con
`course_storage_csv`. Lo que CD2 añade es el **detalle por archivo** — qué
archivo concreto ocupa el espacio, quién lo subió y cuándo — que el informe
nativo no da.

### 5.1 Tabla `attachments` — los archivos

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `filename` | str \| None | Nombre físico del archivo |
| `display_name` | str \| None | Nombre visible en Canvas |
| `content_type` | str \| None | Tipo MIME. Permite agrupar por video / PDF / imagen |
| `size` | int64 \| None | **Tamaño en bytes.** El campo central del informe |
| `context_id` | int64 \| None | Contenedor del archivo |
| `context_type` | enum \| None | ⚠️ **Filtro imprescindible:** `Course`, `User`, `Group`, `Account`, `Submission`, `ContentExport`. Sin filtrar por `'Course'` se suman archivos personales y entregas |
| `folder_id` | FK → `folders` \| None | Carpeta contenedora |
| `user_id` | FK → `users` \| None | Quién lo subió |
| `file_state` | enum \| None | ⚠️ Estado del archivo: `available`, `deleted`, `hidden`, `broken`. **Solo `available` ocupa cuota** |
| `workflow_state` | enum \| None | Estado de procesamiento |
| `root_attachment_id` | FK → `attachments` \| None | ⚠️ **Clave para no inflar el total.** Si no es nulo, el archivo es una copia que comparte almacenamiento con el original: su `size` **no** debe sumarse |
| `replacement_attachment_id` | FK → `attachments` \| None | Archivo que lo reemplazó |
| `locked` | bool \| None | Bloqueado para estudiantes |
| `lock_at` / `unlock_at` | datetime \| None | Ventana de disponibilidad |
| `md5` | str \| None | Hash. Permite detectar duplicados reales entre cursos |
| `namespace` | str \| None | Espacio de almacenamiento físico |
| `created_at` / `updated_at` | datetime \| None | Auditoría |
| `modified_at` | datetime \| None | Última modificación del archivo |
| `viewed_at` | datetime \| None | Último acceso. **Identifica material que nadie consulta** |
| `deleted_at` | datetime \| None | Fecha de borrado |

> **Las dos trampas del cálculo.** Sumar `size` sin filtrar
> `root_attachment_id IS NULL` cuenta dos veces los archivos copiados entre
> cursos —frecuente al duplicar cursos, que es justo lo que hace
> `scripts/02_courses/duplicacion/`—. Y sumar sin filtrar
> `file_state = 'available'` incluye archivos borrados que ya no ocupan cuota.
> Con ambos errores el informe puede exagerar el consumo varias veces.

### 5.2 Tabla `folders` — estructura de carpetas

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `name` | str \| None | Nombre de la carpeta |
| `full_name` | str \| None | Ruta completa. Útil para agrupar por sección del curso |
| `parent_folder_id` | FK → `folders` \| None | Carpeta padre (jerarquía) |
| `context_id` | int64 | Curso o usuario contenedor |
| `context_type` | enum | Tipo de contenedor |
| `workflow_state` | enum | Estado |
| `locked` | bool \| None | Carpeta bloqueada |
| `lock_at` / `unlock_at` | datetime \| None | Ventana de disponibilidad |
| `position` | int32 \| None | Orden |
| `unique_type` | str \| None | Carpetas especiales del sistema |
| `submission_context_code` | str \| None | Carpeta de entregas |
| `cloned_item_id` | int64 \| None | Origen si es copia |
| `created_at` / `updated_at` | datetime | Auditoría |
| `deleted_at` | datetime \| None | Fecha de borrado |

### 5.3 Cuota: el denominador

El límite contra el que se compara **no está en `attachments`**, sino en
`courses.storage_quota` (int64, bytes). Un informe de almacenamiento sin
porcentaje de ocupación no permite priorizar, así que este campo es parte del
requerimiento.

> Si `courses.storage_quota` viene nulo, el curso usa la cuota por defecto de
> la cuenta (`accounts.default_storage_quota`). Conviene solicitar también
> `accounts` para resolver ese caso.

### 5.4 Vista objetivo

```sql
-- rpt_almacenamiento_curso ← attachments ⋈ courses ⋈ enrollment_terms
--   WHERE context_type = 'Course'
--     AND file_state = 'available'
--     AND root_attachment_id IS NULL
--   Métricas: bytes_usados, archivos, % sobre storage_quota,
--             bytes_no_vistos (viewed_at IS NULL)

-- rpt_almacenamiento_archivo ← + folders
--   Grano: archivo. Para saber qué borrar en un curso al límite.
```

---

## 6. Tablas comunes a los tres informes

Los tres informes necesitan las mismas dimensiones descriptivas. Ya existen
como `dim_*` en el warehouse, alimentadas desde el *provisioning*
([`views.sql`](../../../canvas_warehouse/sql/views.sql)) — ver
[pregunta abierta 8.1](#81-cd2-reemplaza-o-convive-con-el-provisioning).

### 6.1 `courses`

Campos relevantes: `id`, `name`, `course_code`, `sis_source_id`, `account_id`
(FK), `enrollment_term_id` (FK), `workflow_state` (⚠️ filtrar `available` para
cursos activos), `start_at`, `conclude_at`, `storage_quota` (§5.3),
`is_public`, `template`, `time_zone`, `created_at`, `updated_at`.

### 6.2 `users`

Campos relevantes: `id`, `name`, `sortable_name`, `short_name`, `workflow_state`,
`created_at`, `updated_at`.

> ⚠️ El documento de identidad institucional (PIDM) **no está en `users`**:
> vive en `pseudonyms.sis_user_id`. Si los informes deben cruzarse con Banner
> —y por lo que hace `dim_usuario` hoy, sí—, hay que solicitar también
> `pseudonyms` (`id`, `user_id`, `account_id`, `sis_user_id`, `unique_id`,
> `workflow_state`).

### 6.3 `enrollments`

Ya verificada contra el esquema oficial:

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | int64 | PK |
| `user_id` | FK → `users` | Estudiante o docente |
| `course_id` | FK → `courses` | Curso |
| `course_section_id` | FK → `course_sections` | Sección |
| `role_id` | FK → `roles` | Rol |
| `type` | enum | ⚠️ `StudentEnrollment`, `TeacherEnrollment`, `TaEnrollment`, `DesignerEnrollment`, `ObserverEnrollment`, `StudentViewEnrollment`. **Excluir siempre `StudentViewEnrollment`**: es el usuario de prueba del docente, no una persona |
| `workflow_state` | enum | `active`, `invited`, `completed`, `inactive`, `rejected`, `deleted`, `creation_pending` |
| `last_activity_at` | datetime \| None | Último acceso. Insumo directo de la alerta de deserción |
| `total_activity_time` | int32 \| None | Tiempo acumulado, en segundos |
| `start_at` / `end_at` | datetime \| None | Vigencia |
| `completed_at` | datetime \| None | Finalización |
| `associated_user_id` | FK → `users` \| None | Solo para observadores (acudientes) |
| `sis_pseudonym_id` | FK → `pseudonyms` \| None | Enlace al SIS |
| `grade_publishing_status` | str \| None | Estado de publicación de notas al SIS |
| `limit_privileges_to_course_section` | bool | Restricción de alcance |
| `self_enrolled` | bool \| None | Auto-matriculado |
| `last_attended_at` | datetime \| None | Última asistencia |
| `sis_batch_id` | int64 \| None | Lote de importación SIS |
| `created_at` / `updated_at` | datetime | Auditoría |

> El filtro por `type` es la misma lección ya aprendida con el *provisioning*:
> sin filtro explícito de roles los informes de docentes salen falseados.

### 6.4 `enrollment_terms` y `course_sections`

- **`enrollment_terms`**: `id`, `name`, `sis_source_id`, `start_at`, `end_at`,
  `workflow_state`. Es el eje temporal de los tres informes.
- **`course_sections`**: `id`, `name`, `course_id`, `sis_source_id`,
  `workflow_state`, `start_at`, `end_at`. Necesaria para resolver overrides
  por sección ([§4.4](#44-la-regla-de-resolución-de-fecha)).

---

## 7. Resumen: tablas a solicitar

Lista consolidada para el trámite con Instructure. Todas del *namespace*
`canvas`.

| # | Tabla | Informe 1 · Notas | Informe 2 · Fechas | Informe 3 · Almac. | Prioridad |
|---|---|:--:|:--:|:--:|---|
| 1 | `submissions` | ● | | | Alta |
| 2 | `scores` | ● | | | Alta |
| 3 | `assignments` | ○ | ● | | Alta |
| 4 | `assignment_groups` | ● | | | Media |
| 5 | `assignment_overrides` | | ● | | Alta |
| 6 | `assignment_override_students` | | ● | | Alta |
| 7 | `quizzes` | ○ | ○ | | Media |
| 8 | `attachments` | | | ● | Alta |
| 9 | `folders` | | | ● | Media |
| 10 | `courses` | ● | ● | ● | Alta |
| 11 | `users` | ● | ○ | ● | Alta |
| 12 | `pseudonyms` | ● | | | Alta |
| 13 | `enrollments` | ● | ○ | | Alta |
| 14 | `enrollment_terms` | ● | ● | ● | Alta |
| 15 | `course_sections` | ○ | ● | | Media |
| 16 | `accounts` | ○ | ○ | ● | Media |
| 17 | `grading_periods` | ○ | | | Baja |

● necesaria · ○ recomendable

**17 tablas**, de las cuales 11 son de prioridad alta. No es una petición
grande: CD2 se solicita por *namespace* completo y luego se replican las
tablas que se elijan, así que el trámite no crece por pedir más tablas.

---

## 8. Preguntas abiertas

Cinco decisiones que hacen falta antes de construir las vistas. Las tres
primeras cambian el resultado del informe; las dos últimas, el alcance del
trabajo.

### 8.1 ¿CD2 reemplaza o convive con el *provisioning*?

Ocho de las 17 tablas (`courses`, `users`, `enrollments`, `enrollment_terms`,
`accounts`, `course_sections`, `pseudonyms`, y en parte `assignments`) ya se
extraen hoy vía Reports API y alimentan `dim_curso`, `dim_usuario` y
`fact_matricula`.

Tener las mismas dimensiones desde dos fuentes con frescuras distintas
—Reports es de hoy, CD2 llega con 24-36 h de rezago— es una receta para que
dos informes den cifras distintas.

**Recomendación:** que CD2 sea la fuente **solo** de lo que hoy no se tiene
(`submissions`, `scores`, `attachments`, overrides), y que las dimensiones
sigan viniendo del *provisioning*. Es la opción que menos cambia lo que ya
funciona. Pero es una decisión que conviene tomar explícitamente y registrar
como ADR.

### 8.2 ¿`current_score` o `final_score` es "la nota"?

Ver [§3.3](#33-tabla-scores--totales-por-matrícula). Sin una definición
institucional escrita, dos informes darán números distintos y ambos parecerán
correctos. **Es la pregunta que más urge responder**, y no es técnica: es de
negocio.

### 8.3 ¿El informe de fechas incluye quizzes clásicos y foros calificados?

Si la respuesta es sí, se añade `quizzes` y hay que considerar
`discussion_topics`. Si el interés son solo las actividades del libro de
calificaciones, `assignments` basta.

### 8.4 ¿Notas ocultas dentro o fuera?

`posted_at IS NULL` marca notas calificadas pero no publicadas. Un informe de
gestión académica podría querer verlas (para saber qué falta publicar); uno
que replique lo que ve el estudiante, no. Puede resolverse con dos vistas.

### 8.5 ¿Qué profundidad histórica se necesita?

CD2 entrega una réplica del estado actual más incrementales desde que se
activa. **No entrega retroactivamente el histórico anterior a la activación.**
Si se necesita la evolución de notas del semestre pasado, no llegará por aquí
— razón adicional para iniciar el trámite cuanto antes, ya que el histórico
solo empieza a acumularse desde la activación.

---

## Apéndice · Sobre el mecanismo de entrega

Para completar el requerimiento, conviene saber qué se recibe:

- **Acceso:** se solicita a Instructure; habilita la Data Access Platform (DAP)
  con un `client_id` y `client_secret` propios, distintos del token de la API
  REST que se usa hoy.
- **Herramienta:** el cliente oficial `instructure-dap-client` (`pip install`),
  que ya se instaló en este entorno para verificar el esquema. Descarga
  *snapshots* completos e incrementales, y puede replicar directamente a
  PostgreSQL o MySQL.
- **Encaje con lo existente:** `dap snapshot --table submissions --format csv`
  entrega CSV que la capa bronce del warehouse puede ingerir tal cual, sin
  tocar `views.sql` ni las capas superiores.
- **Frecuencia:** los incrementales se publican varias veces al día; la
  latencia típica es de horas, no minutos. No sirve para verificar en tiempo
  real algo que se acaba de escribir en Canvas — ese sigue siendo trabajo de
  la API REST.

---

## Fuentes

- [Namespace `canvas` — esquema de tablas (Instructure Developer Docs)](https://developerdocs.instructure.com/services/dap/dataset/dataset-namespaces/dataset-canvas)
- [Data Access Platform — conceptos clave](https://developerdocs.instructure.com/services/dap/key-concepts)
- [Datasets DAP](https://developerdocs.instructure.com/services/dap/dataset)
- [Submissions — API REST de Canvas](https://developerdocs.instructure.com/services/canvas/resources/submissions)
- [Enrollments — API REST de Canvas](https://developerdocs.instructure.com/services/canvas/resources/enrollments)
- [Course Storage Report and Quotas — Instructure Community](https://community.canvaslms.com/t5/Canvas-LMS-Blog/Course-Storage-Report-and-Quotas/bc-p/271996)
- [Files API — cuotas de almacenamiento](https://canvas.instructure.com/doc/api/files.html)
