# Catálogo de Scripts

Referencia de todos los scripts operativos del proyecto, organizados por dominio. Para cada script se indica su propósito, archivo de entrada, salida generada y si ya usa `canvas_toolkit`.

**Leyenda:**
- `canvas_toolkit` — usa la librería central del proyecto
- `legacy` — usa `utils/` o llamadas directas a `requests`; pendiente de migración

---

## 00 — Foros de Ciencias Básicas

### `scripts/00_forums_basicsciences/00_forums.py` `canvas_toolkit`

Audita el estado de los foros de Ciencias Básicas en Canvas: verifica si están publicados, si tienen rúbrica, si tienen imagen institucional, si están fijados, entre otros indicadores.

| | |
|---|---|
| **Entrada** | Sin archivo de entrada — consulta directamente la API |
| **Salida** | Excel en `data/00_forums_basicsciences/` con una fila por foro y columnas booleanas (`published`, `pinned`, `has_rubric`, `has_imagen_institucional`, etc.) |
| **Configurable en el script** | `IMAGE_URL_TO_CHECK` — URL de la imagen institucional a verificar |

---

## 01 — Matriculación Masiva

### `scripts/01_massive_enrollment/00_enrollment.py` `canvas_toolkit`

Matricula o desmatricula usuarios en masa en Canvas a partir de un Excel. Soporta múltiples roles y procesa las filas marcadas como activas.

| | |
|---|---|
| **Entrada** | `scripts/01_massive_enrollment/matriculaciones.xlsx` |
| **Columnas requeridas** | `Matriculación` (activo/inactivo), `role`, `id_user`, `url_course` |
| **Salida** | Excel de reporte en `data/01_massive_enrollment/` con estado de cada operación |

---

### `scripts/01_massive_enrollment/00_docentes/01_enrollment_docentes.py` `canvas_toolkit`

Matricula docentes en sus cursos resolviendo automáticamente los identificadores de negocio: PIDM → Canvas User ID, PERIODO + NRC → Canvas Course ID. Lee un Excel compartido por OneDrive sin modificarlo.

| | |
|---|---|
| **Entrada** | Excel `Matriculación de docentes en Canvas.xlsx` (ruta configurable) |
| **Columnas requeridas** | `PIDM`, `PERIODO`, `PARTE_PERIODO`, `NRC`, `ROL` |
| **Fuente auxiliar** | `terms_power_bi.csv` para mapear período → canvas_term_id |
| **Salida** | Reporte de matriculaciones con estado por docente |
| **Nota** | El Excel de origen nunca se modifica (es compartido y editado manualmente) |

---

## 02 — Creación de Cursos Pregrado Presencial

### `scripts/02_courses_pregradopresencial/00_courses.py` `canvas_toolkit`

Crea cursos masivamente en Canvas y copia el contenido de un curso fuente (Blueprint/Master) hacia cada curso recién creado. Omite los cursos que ya están marcados como creados en el Excel.

| | |
|---|---|
| **Entrada** | `scripts/02_courses_pregradopresencial/GruposPorFranja.xlsx` |
| **Columnas requeridas** | `ID SIS`, `NOMBRE_CURSO`, `CURSO CREADO` |
| **Salida** | Excel + CSV de reporte en `data/02_creación_de_cursos/00_pregrado_presencial/` |
| **Configurable en el script** | ID del curso fuente para la migración de contenido |

> `9 - CreateCourse.py` — versión legacy del mismo proceso, no usar.

---

## 03 — Limpieza de Fechas de Actividades

### `scripts/03_clear_activities_dates/clear_activities_dates.py` `legacy`

Elimina las fechas de disponibilidad, entrega y cierre de assignments y quizzes en los cursos listados en un CSV.

| | |
|---|---|
| **Entrada** | `aulasmaster.csv` (cursos) + `activitiesmaster.csv` (actividades a limpiar) |
| **Salida** | Sin archivo de salida — aplica cambios directamente en Canvas |
| **Estado** | Pendiente de migración a `canvas_toolkit` y corrección de rutas hardcodeadas |

---

## 04 — Actualización de Fechas de Actividades

### `scripts/04_activities_dates/activities_dates.py` `legacy`

Actualiza las fechas de assignments y quizzes a partir de un CSV de actividades con fechas absolutas.

| | |
|---|---|
| **Entrada** | `aulasmaster.csv` (cursos) + `activitiesmaster.csv` con columnas `tipo`, `nombre`, `fecha_inicio`, `fecha_fin` |
| **Separador CSV** | `;` (punto y coma) |
| **Salida** | Sin archivo de salida — aplica cambios directamente en Canvas |
| **Estado** | Rutas hardcodeadas — requiere ajustar antes de usar y migrar a `canvas_toolkit` |

---

## 04 — Carga de Contenido a Cursos (Upload)

### `scripts/04_upload_courses/run_upload.py` → `upload_aulamaster_refactored.py`

Sube contenido estructurado (plantillas HTML, materiales de trabajo, páginas) a cursos de Canvas. Arquitectura modular interna con managers separados por responsabilidad.

| | |
|---|---|
| **Punto de entrada** | `run_upload.py` (wrapper que configura el path y llama a `upload_aulamaster_refactored.py`) |
| **Entrada de datos** | Configuración en `config/templates_config.py` |
| **Salida** | Contenido cargado directamente en Canvas; log de progreso en consola |

**Arquitectura interna de esta carpeta:**

```
04_upload_courses/
├── run_upload.py                     # Punto de entrada
├── upload_aulamaster_refactored.py   # Orquestador principal
├── managers/
│   ├── template_manager.py           # Gestión de plantillas HTML
│   ├── course_upload_manager.py      # Subida de contenido a cursos
│   ├── file_structure_manager.py     # Estructura de archivos
│   ├── content_migration_manager.py  # Migración de contenido
│   └── page_updater.py               # Actualización de páginas
├── models/
│   ├── course_template.py            # Modelo de plantilla de curso
│   ├── file_structure.py             # Modelo de estructura de archivos
│   └── upload_config.py              # Configuración de carga
├── config/
│   └── templates_config.py           # Definición de plantillas
└── local_utils/
    ├── file_utils.py                 # Utilidades de archivos
    ├── html_generator.py             # Generación de HTML
    └── progress_tracker.py           # Seguimiento de progreso
```

> Los scripts `upload_*.py` sueltos (upload_courses.py, upload_aulamaster.py, etc.) son versiones anteriores — usar `run_upload.py` como punto de entrada.

---

## 06 — Consulta de Cursos y Gestión de Fechas

### `scripts/06_getcourses/07_fechas_por_periodo.py` `canvas_toolkit`

Aplica fechas a las actividades de todos los cursos de un período usando **offsets relativos** (semana y día desde el inicio de clases) en lugar de fechas absolutas. Detecta automáticamente qué cursos son nuevos en el período con una sola llamada paginada.

| | |
|---|---|
| **Entrada 1** | `Calendario de actividades - Oferta Académica.xlsx` (hojas "Pregrado" y "Posgrado") con actividades de referencia fechadas desde `2026-05-05` |
| **Entrada 2** | `terms_power_bi.csv` con columna `ID TERM CANVAS` para mapear período → nivel de estudio |
| **Salida** | Fechas aplicadas en Canvas; registro local de cursos procesados por término |
| **Ventaja** | Un solo Excel de referencia sirve para cualquier período futuro |

---

### `scripts/06_getcourses/06_ampliación_actividades.py` `legacy`

Amplía las fechas de entrega de actividades para usuarios específicos (overrides) y gestiona el número de intentos permitidos por estudiante.

| | |
|---|---|
| **Entrada** | CSV con `course_id`, `assignment_id`, `student_id`, `nueva_fecha` |
| **Salida** | Sin archivo de salida — aplica overrides directamente en Canvas |

---

### `scripts/06_getcourses/06_auditoría_cursos.py` `legacy`

Genera un reporte de auditoría de cursos: configuración, visibilidad, funcionalidades habilitadas.

| | |
|---|---|
| **Entrada** | CSV con IDs de cursos a auditar |
| **Salida** | Reporte por consola / CSV |

---

### `scripts/06_getcourses/06_supletorios.py` `legacy`

Configura y gestiona cursos de supletorios en Canvas.

| | |
|---|---|
| **Entrada** | Configuración directa en el script (IDs de cursos) |
| **Salida** | Cambios aplicados directamente en Canvas |

---

## 07 — Planes de Estudio

### `scripts/07_planes_de_estudio/01_planes_estudio.py`

Copia la hoja "Estructura" de un archivo Excel plantilla a múltiples archivos de planes de estudio. Opera sobre archivos locales — no consume la API de Canvas.

| | |
|---|---|
| **Entrada** | `Template.xlsx` (hoja `Estructura`) + carpeta con archivos `.xlsx` destino |
| **Salida** | Archivos Excel actualizados en la carpeta destino |
| **Configurable en el script** | `ruta_template`, `ruta_destino`, `nombre_hoja_template` |
| **Nota** | Requiere ajustar las rutas hardcodeadas antes de ejecutar |

---

## 08 — Notas y Calificaciones

### `scripts/08_notas/nota_actividad.py` `legacy`

Consulta las notas de actividades de estudiantes en cursos de uno o varios períodos académicos.

| | |
|---|---|
| **Entrada** | Períodos académicos ingresados interactivamente por consola |
| **Salida** | Reporte por consola |

---

### `scripts/08_notas/estudiante.py` `legacy`

Consulta el historial académico de un estudiante específico.

| | |
|---|---|
| **Entrada** | ID de estudiante ingresado interactivamente |
| **Salida** | Reporte por consola |

---

## 09 — Bancos de Preguntas

### `scripts/09_question_banks/01_questions.py` `canvas_toolkit`

Procesa archivos Word (`.docx`) con preguntas estructuradas y las sube automáticamente a Canvas como bancos de preguntas (Quiz Question Groups).

| | |
|---|---|
| **Entrada** | Archivo `.docx` con preguntas en formato estructurado |
| **Salida** | Banco de preguntas creado directamente en Canvas |
| **Configurable en el script** | ID del curso destino, ruta del archivo Word |

---

## 10 — Duplicación Masiva de Cursos

### `scripts/10_duplicar_cursos/duplicate_courses.py`

Duplica múltiples cursos en Canvas de forma concurrente (hasta 10 simultáneos) usando migraciones de contenido. Optimizado para velocidad con `ThreadPoolExecutor`.

| | |
|---|---|
| **Entrada** | Excel con IDs de cursos a duplicar (configurable en el script) |
| **Salida** | Cursos duplicados en la cuenta destino; log de estado por migración |
| **Variables de entorno requeridas** | `ACCESS_TOKEN`, `TARGET_ACCOUNT_ID` (default: `311`) |
| **Configurable en el script** | `MAX_CONCURRENT_COURSES` (default: 10), `MAX_MIGRATION_TIME` (default: 600s) |

---

## 11 — Supletorios

### `scripts/11_supletorios/supletorios.py` `legacy`

Configura los cursos de supletorios (exámenes de recuperación): visibilidad, fechas, acceso de estudiantes. Procesamiento concurrente con log propio rotativo.

| | |
|---|---|
| **Entrada** | Configuración directa en el script (IDs de cursos, fechas) |
| **Salida** | Cambios aplicados en Canvas; `supletorios.log` con detalle de ejecución |
| **Estado** | Pendiente de migración a `canvas_toolkit` |

---

## 12 — Historial de Usuario

### `scripts/12_historial_usuario/00_historial_usuario.py` `canvas_toolkit`

Busca un estudiante por SIS_ID o PIDM y genera un reporte Excel completo de su historial en Canvas para los cursos activos de su período.

| | |
|---|---|
| **Entrada** | SIS_ID o PIDM del estudiante (ingresado interactivamente por consola) |
| **Salida** | Excel con 3 pestañas en `data/12_historial_usuario/`: |
| | — **Resumen**: una fila por curso con última conexión, actividades y calificación |
| | — **Historial_Acceso**: páginas visitadas (últimos 30/60 días) con fecha, hora e IP |
| | — **Actividades_Calificaciones**: puntaje obtenido vs máximo por actividad ponderada |

---

### `scripts/12_historial_usuario/00_diagnostico_page_views.py` `canvas_toolkit`

Diagnóstico complementario de page views de un usuario: analiza patrones de acceso sin cruzar con datos de calificaciones.

| | |
|---|---|
| **Entrada** | SIS_ID o PIDM del estudiante |
| **Salida** | Reporte de diagnóstico de accesos |

---

## 99 — Otros (Legacy / Experimental)

`scripts/99_others/` contiene scripts de talleres, pruebas de concepto y versiones anteriores de funcionalidades que ya fueron migradas. **No usar en producción.**

| Script | Descripción original |
|---|---|
| `1 - UserProfile.py` | Consulta de perfil de usuario |
| `2 - HistoryUser.py` | Historial de usuario (versión anterior a `12_historial_usuario/`) |
| `3 - CourseUsers.py` | Lista de usuarios de un curso |
| `4 - ExportCourseUsers.py` | Exportar usuarios de cursos |
| `5 - ContentMigrations.py` | Migraciones de contenido |
| `6 - AssignmentsCourse.py` | Actividades de un curso |
| `7 - ObtenerConfigCurso.py` | Obtener configuración de curso |
| `8 - ActualizarConfigCurso.py` | Actualizar configuración de curso |
| `11 - CrearMódulosInducción.py` | Crear módulos de inducción |
| `12 - AmpliarQuizzes.py` | Ampliar quizzes |
| `13 - CrearSemilleros.py` | Crear semilleros |
| `14 - Questions.py` | Manejo de preguntas |
| `16 - RenombrarActividades.py` | Renombrar actividades |
| `Taller - *.py` | Scripts de talleres de formación |

---

## Estado de migración a canvas_toolkit

| Carpeta | Estado |
|---|---|
| `00_forums_basicsciences` | ✅ Migrado |
| `01_massive_enrollment` | ✅ Migrado |
| `02_courses_pregradopresencial` | ✅ Migrado |
| `06_getcourses/07_fechas_por_periodo.py` | ✅ Migrado |
| `09_question_banks` | ✅ Migrado |
| `12_historial_usuario` | ✅ Migrado |
| `03_clear_activities_dates` | Pendiente |
| `04_activities_dates` | Pendiente |
| `06_getcourses` (scripts restantes) | Pendiente |
| `08_notas` | Pendiente |
| `10_duplicar_cursos` | Parcial (usa `dotenv` directo) |
| `11_supletorios` | Pendiente |
