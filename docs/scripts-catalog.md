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

## 02 — Gestión de Cursos

### `scripts/02_courses/02_configuraciones/configuraciones_curso.py` `legacy`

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

### `scripts/02_courses/00_auditoria/06_auditoría_cursos.py` `legacy`

Genera un reporte de auditoría de cursos: configuración, visibilidad, funcionalidades habilitadas.

| | |
|---|---|
| **Entrada** | CSV con IDs de cursos a auditar |
| **Salida** | Reporte por consola / CSV |

---

### `scripts/02_courses/05_content_links/contenido_pages.py` `legacy`

Audita el contenido HTML de las páginas de los cursos usando BeautifulSoup: detecta imágenes rotas, enlaces externos y problemas de estructura de plantilla.

| | |
|---|---|
| **Entrada** | Lista de cursos (configurable en el script) |
| **Salida** | Reporte de estado de páginas por curso |
| **Dependencia adicional** | `beautifulsoup4` |

---

## 03 — Usuarios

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

### `scripts/04_activities/00_ampliación/ampliacion_actividades.py` `legacy`

Amplía las fechas de entrega de actividades para usuarios específicos (overrides) y gestiona el número de intentos permitidos por estudiante. Versión más completa con sistema de caché, reintentos y reporte de resultados.

| | |
|---|---|
| **Entrada** | `activitiesmaster.csv` con `course_id`, `assignment_id`, `student_id`, `nueva_fecha` |
| **Salida** | Overrides aplicados directamente en Canvas |
| **Estado** | Pendiente de migración a canvas_toolkit |

---

### `scripts/04_activities/01_periodos/fechas_actividades_periodos.py` `canvas_toolkit`

Aplica fechas a las actividades de todos los cursos de un período usando **offsets relativos** (semana y día desde el inicio de clases) en lugar de fechas absolutas. Detecta automáticamente qué cursos son nuevos en el período con una sola llamada paginada.

| | |
|---|---|
| **Entrada 1** | `Calendario de actividades - Oferta Académica.xlsx` (hojas "Pregrado" y "Posgrado") |
| **Entrada 2** | `terms_power_bi.csv` con columna `ID TERM CANVAS` |
| **Salida** | Fechas aplicadas en Canvas; registro local de cursos procesados por término |
| **Ventaja** | Un solo Excel de referencia sirve para cualquier período futuro |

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

## 06 — Bancos de Preguntas

### `scripts/06_question_banks/01_questions.py` `canvas_toolkit`

Procesa archivos Word (`.docx`) con preguntas estructuradas y las sube automáticamente a Canvas como bancos de preguntas.

| | |
|---|---|
| **Entrada** | Archivo `.docx` con preguntas en formato estructurado |
| **Salida** | Banco de preguntas creado directamente en Canvas |
| **Configurable en el script** | ID del curso destino, ruta del archivo Word |

---

### `scripts/06_question_banks/auditoria_bancos.py` `legacy`

Audita los bancos de preguntas de los cursos: verifica estructura, número de preguntas y consistencia.

| | |
|---|---|
| **Entrada** | Lista de cursos (configurable en el script) |
| **Salida** | Reporte de auditoría de bancos de preguntas |
| **Estado** | Pendiente de migración a canvas_toolkit |

---

## 07 — Planes de Estudio

### `scripts/07_planes_de_estudio/01_planes_estudio.py`

Copia la hoja "Estructura" de un Excel plantilla a múltiples archivos de planes de estudio. Opera sobre archivos locales — no consume la API de Canvas.

| | |
|---|---|
| **Entrada** | `Template.xlsx` (hoja `Estructura`) + carpeta con archivos `.xlsx` destino |
| **Salida** | Archivos Excel actualizados en la carpeta destino |
| **Nota** | Requiere ajustar las rutas hardcodeadas antes de ejecutar |

---

## 10 — Duplicación Masiva de Cursos

### `scripts/10_duplicar_cursos/duplicate_courses.py`

Duplica múltiples cursos en Canvas de forma concurrente (hasta 10 simultáneos) usando migraciones de contenido.

| | |
|---|---|
| **Entrada** | Excel con IDs de cursos a duplicar (configurable en el script) |
| **Salida** | Cursos duplicados en la cuenta destino; log de estado por migración |
| **Variables de entorno** | `ACCESS_TOKEN`, `TARGET_ACCOUNT_ID` (default: `311`) |
| **Configurable en el script** | `MAX_CONCURRENT_COURSES` (default: 10), `MAX_MIGRATION_TIME` (default: 600s) |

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
| `00_forums_basicsciences` | ✅ Migrado |
| `02_courses/01_pregrado_presencial` | ✅ Migrado |
| `03_users/00_history_user` | ✅ Migrado |
| `03_users/01_enrollments` | ✅ Migrado |
| `04_activities/01_periodos` | ✅ Migrado |
| `06_question_banks` (01_questions.py) | ✅ Migrado |
| `02_courses/00_auditoria` | Pendiente de migración |
| `02_courses/02_configuraciones` | Pendiente de migración |
| `02_courses/05_content_links` | Pendiente de migración |
| `04_activities/00_ampliación` | Pendiente de migración |
| `02_courses/03_aulas_master` | Pendiente de migración a canvas_toolkit |
| `06_question_banks` (auditoria_bancos.py) | Pendiente de migración |
| `07_planes_de_estudio` | Sin API (local) |
| `10_duplicar_cursos` | Parcial (usa `dotenv` directo) |
| `legacy/` | Pendiente de migración o eliminación |
