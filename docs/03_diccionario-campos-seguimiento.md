# Diccionario de campos — versión de seguimiento

Recorte operativo de [`02_diccionario-datos-canvas-data.md`](02_diccionario-datos-canvas-data.md).
Aquel documento describe **todo** lo que Canvas Data 2 ofrece; este define
**qué pedir realmente** para el seguimiento, y por qué se descarta el resto.

Escrito el 4 de septiembre de 2026.

> **Criterio de corte.** Un campo se conserva solo si cumple una de estas tres
> condiciones: alimenta una métrica de seguimiento, se necesita para unir
> tablas, o es un filtro sin el cual la cifra sale mal. Todo lo demás se
> descarta, y se dice explícitamente por qué.

**Perfil de este recorte:**

| Parámetro | Valor | Consecuencia |
|---|---|---|
| Propósito | Riesgo · rendimiento · higiene de aulas | Se conservan fechas, estados y tamaños; se descarta configuración |
| Grano | Estudiante × actividad | Se conserva `submissions` completa; `scores` queda como apoyo |
| Consumo | SQL / Excel, uso propio | **Se conservan los IDs crudos** y no se traduce todo a etiquetas |

---

## Índice

1. [Resultado del recorte](#1-resultado-del-recorte)
2. [Informe 1 · Notas](#2-informe-1--notas)
3. [Informe 2 · Fechas de actividades](#3-informe-2--fechas-de-actividades)
4. [Informe 3 · Almacenamiento de cursos](#4-informe-3--almacenamiento-de-cursos)
5. [Dimensiones mínimas](#5-dimensiones-mínimas)
6. [Los seis campos que no se pueden omitir](#6-los-seis-campos-que-no-se-pueden-omitir)
7. [Petición final a Instructure](#7-petición-final-a-instructure)

---

## 1. Resultado del recorte

| Tabla | Campos disponibles | **Se piden** | Descartados |
|---|:--:|:--:|:--:|
| `submissions` | ~30 | **19** | 11 |
| `scores` | 17 | **8** | 9 |
| `assignments` | ~55 | **13** | ~42 |
| `assignment_overrides` | 19 | **11** | 8 |
| `assignment_override_students` | 7 | **4** | 3 |
| `attachments` | ~28 | **14** | ~14 |
| `folders` | 17 | **4** | 13 |
| `courses` | ~45 | **9** | ~36 |
| `users` | ~20 | **4** | ~16 |
| `pseudonyms` | ~15 | **4** | ~11 |
| `enrollments` | 21 | **10** | 11 |
| `enrollment_terms` | ~10 | **5** | ~5 |
| `course_sections` | ~12 | **4** | ~8 |
| **Total** | **~296** | **109** | **~187** |

Se descarta cerca del **63 % de los campos**. Las tablas `accounts`,
`assignment_groups`, `grading_periods` y `quizzes` se mantienen como
opcionales al final del documento.

> **Por qué importa recortar.** No es por ahorrar espacio — CD2 entrega la
> tabla completa de todos modos. Es porque una vista con 55 columnas no se
> usa: nadie sabe cuál mirar. El recorte es la decisión de qué es señal.

---

## 2. Informe 1 · Notas

### 2.1 `submissions` — 19 campos

La tabla central. Al grano estudiante × actividad, es la única que responde
"¿qué actividad concreta falló?".

| Campo | Tipo | Para qué sirve en el seguimiento |
|---|---|---|
| `id` | int64 | PK |
| `assignment_id` | FK | Une con la actividad |
| `user_id` | FK | Une con el estudiante |
| `course_id` | FK | Une con el curso |
| `score` | float64 | **La nota.** Base de todo el rendimiento |
| `submitted_at` | datetime | Entregó / no entregó, y cuándo |
| `graded_at` | datetime | Mide demora de calificación del docente |
| `posted_at` | datetime | ⚠️ Nota visible al estudiante. Filtro obligatorio |
| `workflow_state` | enum | `unsubmitted` = no entregó → señal de riesgo |
| `excused` | bool | ⚠️ Eximido: **excluir del promedio** o el dato sale sesgado |
| `late` | bool | Patrón de entregas tardías |
| `missing` | bool | **Señal de riesgo más directa** |
| `late_policy_status` | enum | Distingue el retraso real del marcado a mano |
| `seconds_late` | int64 | Magnitud del retraso; cruza con ampliación de tardíos |
| `points_deducted` | float64 | Explica por qué la nota bajó |
| `attempt` | int32 | Reintentos: señal de dificultad |
| `submission_type` | enum | Separa quiz / foro / archivo |
| `grade_matches_current_submission` | bool | Detecta reenvíos pendientes de recalificar |
| `updated_at` | datetime | Corte incremental |

**Descartados (11)** y por qué:

| Campo | Motivo |
|---|---|
| `grade` | Texto formateado (`"B+"`, `"complete"`). `score` ya da el número |
| `grader_id` | Interesa *cuándo* se calificó, no quién. Añadir si se audita al docente |
| `body`, `url`, `preview_url`, `html_url` | Contenido de la entrega, no métrica |
| `anonymous_id` | Solo aplica a calificación anónima |
| `extra_attempts`, `redo_request` | Casos marginales |
| `submission_comments` | Texto libre, no agregable |
| `created_at` | `updated_at` basta para incrementales |

### 2.2 `scores` — 8 campos

Se conserva pese al grano fino: recalcular la nota del curso desde
`submissions` obliga a replicar las ponderaciones de Canvas, y el resultado no
cuadraría con lo que ve el docente.

| Campo | Tipo | Para qué |
|---|---|---|
| `enrollment_id` | FK | ⚠️ Une por **matrícula**, no por usuario |
| `course_score` | bool | ⚠️ `WHERE course_score = true`, o se mezclan totales con parciales |
| `current_score` | float64 | **Rendimiento actual** (sobre lo calificado) |
| `final_score` | float64 | **Riesgo** (lo no entregado cuenta como cero) |
| `override_score` | float64 | Nota manual del docente: manda sobre las anteriores |
| `current_points` | float64 | Puntos absolutos, para verificar contra `submissions` |
| `workflow_state` | enum | Filtrar `active` |
| `updated_at` | datetime | Corte incremental |

**Descartados (9):** las cuatro variantes `unposted_*` (solo sirven si se
audita al docente, y para eso ya está `posted_at`), `final_points`,
`assignment_group_id` y `grading_period_id` (parciales que no se usan si se
filtra `course_score = true`), `id`, `created_at`.

> **Los dos son necesarios, no redundantes.** `current_score` responde "¿cómo
> va?"; `final_score`, "¿va a perder?". Traer ambos y decidir en la vista es
> más barato que pedir el dato otra vez.

---

## 3. Informe 2 · Fechas de actividades

### 3.1 `assignments` — 13 campos

De ~55 columnas, la mayoría son configuración (Turnitin, revisión por pares,
calificación anónima, LTI) que no dice nada sobre el avance del estudiante.

| Campo | Tipo | Para qué |
|---|---|---|
| `id` | int64 | PK |
| `title` | str | Nombre legible de la actividad |
| `context_id` | FK → curso | ⚠️ Es el `course_id`, con otro nombre |
| `context_type` | enum | Filtrar `'Course'` |
| `due_at` | datetime | **Fecha base de vencimiento** |
| `unlock_at` | datetime | Apertura |
| `lock_at` | datetime | Cierre |
| `points_possible` | float64 | Denominador de toda nota |
| `grading_type` | enum | Interpretar `score` correctamente |
| `submission_types` | list | Distinguir quiz / foro / archivo |
| `workflow_state` | enum | ⚠️ Filtrar `published`: lo no publicado no existe para el estudiante |
| `only_visible_to_overrides` | bool | ⚠️ `true` = la fecha base no aplica a nadie |
| `updated_at` | datetime | Corte incremental |

**Descartados (~42):** `description` (HTML largo), todo el bloque Turnitin /
VeriCite, todo el bloque de revisión por pares, todo el de calificación
moderada y anónima (~12 campos), `position`, `migration_id`, `lti_context_id`,
`integration_id`, `freeze_on_copy`, `could_be_locked`, `allowed_extensions`,
`annotatable_attachment_id`, `duplicate_of_id`, `parent_assignment_id`.

> `allowed_attempts` y `omit_from_final_grade` quedan fuera por defecto, pero
> son los primeros candidatos a volver si aparecen discrepancias entre la nota
> calculada y la de Canvas.

### 3.2 `assignment_overrides` — 11 campos

Aquí no sobra casi nada: la tabla existe justamente para el caso que interesa.

| Campo | Tipo | Para qué |
|---|---|---|
| `id` | int64 | PK |
| `assignment_id` | FK | Actividad afectada |
| `set_type` | enum | `ADHOC` / `CourseSection` / `Group` → define precedencia |
| `set_id` | int64 | Sección o grupo destino |
| `due_at` | datetime | Vencimiento que reemplaza |
| `unlock_at` | datetime | Apertura que reemplaza |
| `lock_at` | datetime | Cierre que reemplaza |
| `due_at_overridden` | bool | ⚠️ Si es `false`, **la fecha se hereda** |
| `unlock_at_overridden` | bool | Ídem apertura |
| `lock_at_overridden` | bool | Ídem cierre |
| `workflow_state` | enum | Filtrar `active` |

**Descartados (8):** `quiz_id` (salvo que entren quizzes clásicos), `title`,
`all_day`, `all_day_date`, `assignment_version`, `quiz_version`, `created_at`,
`updated_at`.

> **Los tres flags `*_overridden` no son opcionales.** Un override puede
> traer `due_at` con valor y `due_at_overridden = false`: en ese caso Canvas
> ignora la fecha. Leerla sin mirar el flag reporta vencimientos que no
> existen.

### 3.3 `assignment_override_students` — 4 campos

| Campo | Tipo | Para qué |
|---|---|---|
| `assignment_override_id` | FK | Une con el override |
| `user_id` | FK | Estudiante con fecha propia |
| `assignment_id` | FK | Atajo, evita un salto de join |
| `workflow_state` | enum | Filtrar activos |

**Descartados:** `id`, `quiz_id`, timestamps.

> Sin esta tabla, los overrides `ADHOC` —las ampliaciones individuales, el
> caso que más se consulta— quedan sin resolver.

---

## 4. Informe 3 · Almacenamiento de cursos

### 4.1 `attachments` — 14 campos

| Campo | Tipo | Para qué |
|---|---|---|
| `id` | int64 | PK |
| `display_name` | str | Nombre legible: qué archivo es |
| `filename` | str | Nombre físico, para diagnóstico |
| `content_type` | str | **Agrupa por tipo**: normalmente el video es el 80 % |
| `size` | int64 | **Bytes.** La métrica del informe |
| `context_id` | int64 | Curso contenedor |
| `context_type` | enum | ⚠️ Filtrar `'Course'` o se suman archivos personales |
| `file_state` | enum | ⚠️ Solo `available` ocupa cuota |
| `root_attachment_id` | FK | ⚠️ **No nulo = copia.** Excluir o se cuenta doble |
| `folder_id` | FK | Ubicación dentro del curso |
| `user_id` | FK | Quién lo subió |
| `viewed_at` | datetime | **Material que nadie abre** — el mejor candidato a borrar |
| `md5` | str | Detecta el mismo archivo repetido entre cursos |
| `updated_at` | datetime | Corte incremental |

**Descartados (~14):** `uuid`, `namespace`, `migration_id`, `workflow_state`
(basta `file_state`), `locked`, `lock_at`, `unlock_at`, `usage_rights_id`,
`replacement_attachment_id`, `media_entry_id`, `could_be_locked`,
`modified_at`, `created_at`, `deleted_at`.

### 4.2 `folders` — 4 campos

| Campo | Tipo | Para qué |
|---|---|---|
| `id` | int64 | PK, une con `attachments.folder_id` |
| `full_name` | str | Ruta completa: agrupa por sección del curso |
| `context_id` | int64 | Curso |
| `workflow_state` | enum | Filtrar activas |

**Descartados (13):** `name` (redundante con `full_name`), `parent_folder_id`
(la jerarquía ya está en la ruta), `position`, `locked`, `lock_at`,
`unlock_at`, `cloned_item_id`, `unique_type`, `submission_context_code`,
`context_type`, timestamps.

> **El denominador está en `courses.storage_quota`**, no aquí. Sin él hay
> bytes pero no porcentaje, y sin porcentaje no se puede priorizar qué curso
> atender.

---

## 5. Dimensiones mínimas

Como el consumo es SQL/Excel propio, se conservan los IDs crudos: hacen los
joins directos y permiten volver a Canvas por URL.

### `courses` — 9 campos
`id`, `name`, `course_code`, `sis_source_id`, `account_id`,
`enrollment_term_id`, `workflow_state` (⚠️ filtrar `available`),
`storage_quota` (§4.2), `updated_at`.

*Descartados:* `syllabus_body`, `settings`, `tab_configuration`, y todo el
bloque de auto-matrícula, plantillas y homeroom (~36 campos).

### `users` — 4 campos
`id`, `name`, `sortable_name`, `workflow_state`.

### `pseudonyms` — 4 campos
`user_id`, `sis_user_id` (**el PIDM**), `unique_id`, `workflow_state`.

> Sin `pseudonyms` no hay forma de cruzar con Banner: el PIDM no está en
> `users`. Es la tabla que más fácil se olvida y la que más caro cuesta
> olvidar.

### `enrollments` — 10 campos
`id` (⚠️ lo pide `scores.enrollment_id`), `user_id`, `course_id`,
`course_section_id`, `type` (⚠️ excluir `StudentViewEnrollment`),
`workflow_state`, `last_activity_at` (**inactividad = riesgo**),
`total_activity_time`, `sis_pseudonym_id`, `updated_at`.

*Descartados:* `role_id`, `associated_user_id`, `grade_publishing_status`,
`self_enrolled`, `limit_privileges_to_course_section`, `last_attended_at`,
`sis_batch_id`, `start_at`, `end_at`, `completed_at`, `created_at`.

### `enrollment_terms` — 5 campos
`id`, `name`, `sis_source_id`, `start_at`, `end_at`.

### `course_sections` — 4 campos
`id`, `name`, `course_id`, `workflow_state`.

---

## 6. Los seis campos que no se pueden omitir

Si algo de esta lista se cae en la negociación con Instructure, el informe
correspondiente queda mal —y, peor, **parecerá correcto**:

| # | Campo | Si falta… |
|---|---|---|
| 1 | `submissions.posted_at` | Se reportan notas que el estudiante aún no puede ver |
| 2 | `submissions.excused` | Los eximidos entran al promedio como ceros |
| 3 | `scores.override_score` | Se ignora la nota manual del docente: falla justo en los casos revisados a mano |
| 4 | `assignment_overrides.due_at_overridden` | Se reportan vencimientos que Canvas no aplica |
| 5 | `attachments.root_attachment_id` | El almacenamiento se cuenta doble en cursos duplicados |
| 6 | `attachments.file_state` | Se suman archivos borrados que ya no ocupan cuota |

Los seis comparten un rasgo: **su ausencia no produce un error, produce una
cifra equivocada verosímil.** Es el riesgo descrito en la
[justificación del proyecto](00_vision-y-arquitectura-objetivo.md#34-el-riesgo-de-no-hacerlo-bien).

---

## 7. Petición final a Instructure

**13 tablas, 109 campos.** Todas del *namespace* `canvas`:

```
submissions, scores, assignments, assignment_overrides,
assignment_override_students, attachments, folders, courses, users,
pseudonyms, enrollments, enrollment_terms, course_sections
```

**Opcionales, si el alcance crece:**

| Tabla | Añadir cuando… |
|---|---|
| `assignment_groups` | El informe deba explicar cómo se pondera la nota |
| `accounts` | Haya cursos con `storage_quota` nulo (heredan la de la cuenta) |
| `quizzes` | El informe de fechas cubra quizzes clásicos ([pregunta 8.3](02_diccionario-datos-canvas-data.md#83-el-informe-de-fechas-incluye-quizzes-clásicos-y-foros-calificados)) |
| `grading_periods` | La institución califique por cortes parciales |

> **Nota sobre el trámite.** CD2 se habilita por *namespace* completo, no por
> tabla: pedir 13 o 17 no cambia el tiempo de aprobación. Este recorte no
> reduce lo que Instructure entrega — define **qué se replica al warehouse y
> qué llega a las vistas**, que es donde el exceso de columnas sí estorba.

### Vistas que salen de aquí

```sql
-- rpt_entregas          submissions ⋈ assignments ⋈ users ⋈ courses
--                       Grano: estudiante × actividad. Riesgo + rendimiento.
-- rpt_riesgo_estudiante  + enrollments.last_activity_at ⋈ scores.final_score
--                       Grano: estudiante × curso. Alerta temprana.
-- rpt_fechas_efectivas   assignments ⋈ overrides ⋈ override_students
--                       Grano: estudiante × actividad. Regla de precedencia.
-- rpt_almacenamiento     attachments ⋈ folders ⋈ courses
--                       Grano: archivo. Higiene de aulas.
```

Las cuatro siguen la convención de
[`views.sql`](../canvas_warehouse/sql/views.sql): vistas anchas y planas,
una definición por métrica.
