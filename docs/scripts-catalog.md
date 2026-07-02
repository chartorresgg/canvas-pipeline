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

### `scripts/02_courses/02_configuraciones/configuraciones_curso.py` `canvas_toolkit`

Publica un curso y lo mueve a la sub-cuenta y período académico correspondiente según el tipo de curso (pre/posgrado). Se ejecuta después del proceso de carga de contenido.

| | |
|---|---|
| **Entrada** | `course_id`, `term_id`, `account_id` como parámetros de función |
| **Salida** | Curso publicado y reasignado en Canvas |
| **Estado** | Pendiente de migración a canvas_toolkit |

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

### `scripts/02_courses/00_auditoria/06_auditoría_cursos.py` `canvas_toolkit`

Genera un reporte de auditoría de cursos: configuración, visibilidad, funcionalidades habilitadas.

| | |
|---|---|
| **Entrada** | CSV con IDs de cursos a auditar |
| **Salida** | Reporte por consola / CSV |

---

### `scripts/02_courses/05_content_links/contenido_pages.py` `canvas_toolkit`

Audita el contenido HTML de las páginas de los cursos usando BeautifulSoup: detecta imágenes rotas, enlaces externos y problemas de estructura de plantilla.

| | |
|---|---|
| **Entrada** | Lista de cursos (configurable en el script) |
| **Salida** | Reporte de estado de páginas por curso |
| **Dependencia adicional** | `beautifulsoup4` |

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
| **Salida** | Excel de reporte en `data/03_users/01_enrollments/` con estado de cada operación |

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

### `scripts/03_users/00_history_user/00_historial_usuario.py` `canvas_toolkit`

Busca un estudiante por SIS_ID o PIDM y genera un reporte Excel completo de su historial en Canvas para los cursos activos de su período.

| | |
|---|---|
| **Entrada** | SIS_ID o PIDM del estudiante (ingresado interactivamente por consola) |
| **Salida** | Excel con 3 pestañas en `data/03_users/`: |
| | — **Resumen**: una fila por curso con última conexión, actividades y calificación |
| | — **Historial_Acceso**: páginas visitadas (últimos 30/60 días) con fecha, hora e IP |
| | — **Actividades_Calificaciones**: puntaje obtenido vs máximo por actividad ponderada |

---

### `scripts/03_users/00_history_user/00_diagnostico_page_views.py` `canvas_toolkit`

Diagnóstico complementario de page views de un usuario: analiza patrones de acceso sin cruzar con datos de calificaciones.

| | |
|---|---|
| **Entrada** | SIS_ID o PIDM del estudiante |
| **Salida** | Reporte de diagnóstico de accesos |

---

## 04 — Actividades

### `scripts/04_activities/assignments/ampliacion_actividades.py` `canvas_toolkit`

Amplía las fechas de entrega de actividades y gestiona intentos por estudiante (overrides). Soporta modo individual interactivo y modo lote desde CSV. Sistema de caché, presets de fecha y reporte de operaciones.

| | |
|---|---|
| **Entrada (opción 5 — lote)** | `scripts/04_activities/assignments/estudiantes_tardios.csv` con columnas `PIDM` y `curso_id` |
| **Entrada (opciones 1–4)** | Interactiva: IDs de curso/período o SIS_ID del estudiante |
| **Salida** | Overrides aplicados en Canvas; Excel de informe de sesión |

---

### `scripts/04_activities/assignments/fechas_actividades_periodos.py` `canvas_toolkit`

Aplica fechas a las actividades de todos los cursos de un período usando **offsets relativos** (semana y día desde el inicio de clases) en lugar de fechas absolutas. Detecta automáticamente qué cursos son nuevos en el período con una sola llamada paginada.

| | |
|---|---|
| **Entrada 1** | `Calendario de actividades - Oferta Académica.xlsx` (hojas "Pregrado" y "Posgrado") |
| **Entrada 2** | `terms_power_bi.csv` con columna `ID TERM CANVAS` |
| **Salida** | Fechas aplicadas en Canvas; registro local de cursos procesados por término |
| **Ventaja** | Un solo Excel de referencia sirve para cualquier período futuro |

---

### `scripts/04_activities/assignments/01_informe_actividades.py` `canvas_toolkit`

Auditoría de actividades de Canvas LMS para uno o varios períodos. Consolida la reportería de los scripts legacy `actividades_fechasv3.py` y `fechas_v4.py`.

| | |
|---|---|
| **Entrada** | Uno o más `canvas_term_id` (ingresados interactivamente) |
| **Informe 1 — Ponderaciones** | Total actividades y `points_possible` por curso; Top-10; cursos sin actividades |
| **Informe 2 — Fechas** | `unlock_at / due_at / lock_at` por actividad; hoja "Próximas 30 días"; hoja "Sin fechas" |
| **Informe 3 — Multi-período** | Comparativa consolidada entre todos los períodos cargados |
| **Salida** | Excel en `data/04_activities/informes/` |

---

## 02c — Aulas Máster (Carga de Contenido)

### `scripts/02_courses/03_aulas_master/run_upload.py` → `upload_aulamaster_refactored.py` `legacy`

Sube contenido estructurado (plantillas HTML, materiales de trabajo, páginas) a cursos de Canvas. Arquitectura modular interna con managers separados por responsabilidad.

| | |
|---|---|
| **Punto de entrada** | `run_upload.py` |
| **Entrada de datos** | Configuración en `config/templates_config.py` |
| **Salida** | Contenido cargado directamente en Canvas; log de progreso en consola |
| **Estado** | Pendiente de migración a canvas_toolkit (managers usan `requests` directamente) |

---

### `scripts/02_courses/03_aulas_master/script_cargue_contenidos.py` `legacy`

Monolito completo para carga de contenido desde ZIP. Implementa el pipeline de 9 pasos: extracción → normalización de carpetas → subida de archivos → detección de contenido interactivo → actualización de páginas (presentación, cierre, complementarios, material de trabajo, front-del-curso, material fundamental) → vinculación de PDFs a actividades.

| | |
|---|---|
| **Entrada** | Nombre del ZIP en `C:\Users\ceguzman\Documents\` + selección interactiva de plantilla |
| **Recursos** | `templates_aulasmaster.xlsx`, `GM_ESC562.xlsx`, `course_front.html` (en la misma carpeta) |
| **Salida** | Contenido cargado y páginas actualizadas en Canvas |
| **Estado** | Referencia funcional más completa; pendiente de migración a canvas_toolkit |

**Arquitectura interna:**

```
02_courses/03_aulas_master/
├── run_upload.py                     # Punto de entrada (arquitectura modular)
├── upload_aulamaster_refactored.py   # Orquestador principal
├── script_cargue_contenidos.py       # Monolito v7 (pipeline completo)
├── managers/
│   ├── template_manager.py
│   ├── course_upload_manager.py
│   ├── file_structure_manager.py
│   ├── content_migration_manager.py
│   └── page_updater.py
├── models/
│   ├── course_template.py
│   ├── file_structure.py
│   └── upload_config.py
├── config/
│   └── templates_config.py
├── local_utils/
│   ├── file_utils.py
│   ├── html_generator.py
│   └── progress_tracker.py
└── [recursos: templates_aulasmaster.xlsx, GM_ESC562.xlsx, course_front.html]
```

---

### `scripts/04_activities/discussions/00_forums.py` `canvas_toolkit`

Audita y gestiona foros de Ciencias Básicas en Canvas: verifica publicación, rúbrica, imagen institucional, grupos SUBGRUPOS y SpeedGrader. Permite corregir la configuración desde el menú.

| | |
|---|---|
| **Entrada** | `scripts/04_activities/discussions/Ciencias_Basicas.xlsx` (hoja `Foros`, columna `canvas_course_id`) |
| **Salida** | Excel en `data/04_activities/discussions/` con una fila por foro y columnas booleanas |
| **Configurable en el script** | `IMAGE_URL_TO_CHECK` — URL de la imagen institucional a verificar |

---

## 06 — Bancos de Preguntas

### `scripts/04_activities/quizzes_&_question_banks/01_questions.py` `canvas_toolkit`

Procesa archivos Word (`.docx`) con preguntas estructuradas y las sube automáticamente a Canvas como bancos de preguntas.

| | |
|---|---|
| **Entrada** | Archivo `.docx` con preguntas en formato estructurado |
| **Salida** | Banco de preguntas creado directamente en Canvas |
| **Configurable en el script** | ID del curso destino, ruta del archivo Word |

---

### `scripts/04_activities/quizzes_&_question_banks/auditoria_bancos.py` `canvas_toolkit`

Script combinado: aplica fechas absolutas a actividades desde CSV y genera informes multi-período con métricas de bancos de preguntas (cantidad de bancos, preguntas, promedios por curso).

| | |
|---|---|
| **Entrada** | `scripts/04_activities/quizzes_&_question_banks/activitiesmaster.csv` con columnas `tipo;nombre;fecha_inicio;fecha_fin` (separador `;`) |
| **Salida** | Fechas aplicadas en Canvas + Excel de informe en `data/` |
| **Parámetro** | `--csv <ruta>` para usar un CSV diferente al por defecto |

---

## local/ — Utilidades Locales (sin API Canvas)

### `scripts/local/planes_de_estudio/01_planes_estudio.py`

Copia la hoja "Estructura" de un Excel plantilla a múltiples archivos de planes de estudio. Opera sobre archivos locales — no consume la API de Canvas.

| | |
|---|---|
| **Entrada** | `Template.xlsx` (hoja `Estructura`) + carpeta con archivos `.xlsx` destino |
| **Salida** | Archivos Excel actualizados en la carpeta destino |
| **Nota** | Requiere ajustar las rutas hardcodeadas antes de ejecutar |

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
| `04_activities/quizzes_&_question_banks` (01_questions.py) | ✅ Migrado |
| `02_courses/00_auditoria` | ✅ Migrado |
| `02_courses/02_configuraciones` | ✅ Migrado |
| `02_courses/05_content_links` | ✅ Migrado |
| `04_activities/00_ampliación` | ✅ Migrado |
| `02_courses/03_aulas_master` | Pendiente de migración a canvas_toolkit |
| `04_activities/quizzes_&_question_banks` (auditoria_bancos.py) | ✅ Migrado |
| `local/planes_de_estudio` | Sin API (local) |
| `02_courses/04_plantilla` | ✅ Migrado |
| `03_users/03_course_users` | ✅ Migrado |
| `02_courses/duplicacion` | ✅ Migrado |
| `03_users/02_profile` | ✅ Migrado |
| `04_activities/assignments` (01_informe_actividades.py) | ✅ Migrado |
| `legacy/activities_dates/` | ✅ Migrado / Eliminado |
| `legacy/` | Pendiente de migración o eliminación |
