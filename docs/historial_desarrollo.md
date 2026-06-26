# Historial de desarrollo

Registro cronológico de las decisiones técnicas, lo que se construyó y por qué. Complementa el `git log` con el contexto que no cabe en un mensaje de commit.

---

## Fase 0 — Inicio del proyecto

**Estado:** Scripts sueltos, sin arquitectura compartida.

El proyecto comenzó como una colección de scripts Python independientes para automatizar tareas puntuales en Canvas LMS del Politécnico Grancolombiano. Cada script tenía su propia implementación de autenticación, logging y manejo de errores, lo que generaba duplicación masiva y dificultaba el mantenimiento.

**Decisiones iniciales:**
- Python como lenguaje principal (familiaridad del equipo, ecosistema de data con pandas).
- `requests` para las llamadas HTTP a la API de Canvas.
- Organización en carpetas por dominio de negocio (`scripts/XX_nombre/`).

---

## Fase 1 — Estructura base MVC

**Commits:** `ecc8cff` → `987df8c`

Se definió una arquitectura MVC con carpetas `models/`, `controllers/`, `utils/`. El objetivo era separar la lógica de negocio de la capa de datos y el acceso a la API.

**Módulos creados:**
- `utils/config.py` — configuración centralizada con variables de entorno.
- `utils/api_client.py` — cliente HTTP con manejo básico de errores.
- `utils/helpers.py` — utilidades de archivos y datos.
- `models/` — dataclasses para Course, User, Assignment, Discussion, Enrollment.
- `controllers/` — CourseController, EnrollmentController, DiscussionController.

**Problema identificado a posteriori:** los scripts operativos seguían sin usar estos módulos porque la arquitectura era demasiado abstracta para tareas concretas. El cliente legacy (`utils/api_client.py`) y el nuevo (`canvas_toolkit`) coexistieron un tiempo.

---

## Fase 2 — Scripts operativos principales

**Commits:** `270d62e` → `65fda13`

Se desarrollaron los scripts principales que cubren los casos de uso del día a día:

- **Matriculación masiva** (`01_massive_enrollment/`) — enrollar y des-enrollar usuarios en lote desde Excel.
- **Creación de cursos** (`02_courses_pregradopresencial/`) — crear cursos de pregrado presencial con configuración predefinida.
- **Fechas de actividades** (`04_activities_dates/`) — actualizar fechas de entrega y disponibilidad en lote.
- **Consulta de cursos** (`06_getcourses/`) — extraer listados de cursos por período y cuenta.
- **Foros de Ciencias Básicas** (`00_forums_basicsciences/`) — crear y configurar foros específicos.

Durante esta fase se detectaron problemas de throttling (la API de Canvas rechazaba requests por exceso de velocidad) que se manejaban de forma inconsistente en cada script.

---

## Fase 3 — Creación de `canvas_toolkit`

**Commits:** `3a85a43` (feat: Crear canvas_toolkit y consolidar scripts de foros)

**Problema que resolvía:** cada script reimplementaba autenticación, logging, reintentos y paginación. Un bug en el manejo de errores había que corregirlo en 10 lugares distintos.

**Decisión:** crear `canvas_toolkit/` como librería interna compartida, consolidando todo lo que antes estaba disperso.

**Componentes creados:**

- `client.py` (`CanvasClient`) — cliente HTTP con sesión reutilizable, reintentos con backoff exponencial, paginación automática via headers `Link`.
- `config.py` (`Config`) — lectura de `.env`, soporte de tres nombres históricos del token para compatibilidad.
- `logging_setup.py` (`get_logger`) — logger con rotación de archivos, salida simultánea a consola y archivo.
- `cache.py` (`ThreadSafeCache`) — caché en memoria thread-safe para evitar llamadas duplicadas a la API.
- `io_utils.py` — utilidades de I/O: `load_excel`, `save_excel`, `get_output_dir`, `backup_file`, `generate_timestamp`.

**Por qué `canvas_toolkit` y no `utils/`:** el módulo `utils/` ya tenía código legacy y no convenía mezclarlo. Un nombre explícito como `canvas_toolkit` comunica claramente que es la librería central del proyecto.

---

## Fase 4 — Detección de throttling y monitoreo de cuota

**Commits:** `c269baf` (feat: Detectar throttling via 403+header y trackear consumo de cuota)

**Problema:** Canvas tiene dos formas de señalizar rate-limiting:
- `429 Too Many Requests` — el estándar HTTP.
- `403 Forbidden` + header `X-Rate-Limit-Remaining` — documentado en la API oficial de Canvas como el comportamiento real en algunos despliegues.

Los scripts anteriores sólo manejaban `429`, dejando pasar los `403` de throttling como errores de permisos (sin reintentar).

**Solución implementada en `CanvasClient._es_rate_limit()`:**
```python
if response.status_code == 429:
    return True
return response.status_code == 403 and "X-Rate-Limit-Remaining" in response.headers
```

La presencia del header `X-Rate-Limit-Remaining` distingue un 403 de throttling de un 403 de permisos legítimo.

**Monitoreo de cuota añadido:**
- `_registrar_consumo()` — acumula el costo de cada request via `X-Request-Cost`.
- Advierte en el log cuando `X-Rate-Limit-Remaining` cae bajo 200 puntos (umbral configurable).
- Al finalizar la ejecución, imprime el consumo total acumulado.

---

## Fase 5 — Script de Historial de Usuario

**Commits:** `3c7335c` (feat: Ajustes del Script de Historial de usuario)

Script `12_historial_usuario/00_historial_usuario.py` para auditar la actividad de usuarios en Canvas: qué páginas visitaron, qué actividades realizaron, cuándo estuvieron conectados.

**Mejoras incorporadas:**
- Columna de comentarios de actividad para contextualizar las acciones en el reporte.
- Integración con el monitoreo de cuota de `CanvasClient` para scripts de alto volumen (el historial puede generar muchas requests al paginar).
- Diagnóstico adicional (`00_diagnostico_page_views.py`) para analizar page views sin datos de actividad.

---

## Fase 6 — Separación de fechas de ampliación

**Commits:** `beb78ce` (fix: Separar fechas de ampliación (override) de las fechas generales del curso)

**Problema:** en Canvas, las "ampliaciones" (extensiones de fecha para usuarios específicos) se gestionan como *overrides* de la actividad, distintos de las fechas generales del curso. Los scripts anteriores mezclaban ambas en la misma lógica, lo que causaba que las ampliaciones individuales sobrescribieran las fechas generales o viceversa.

**Solución:** separar en el flujo del script las llamadas a:
- `PUT /assignments/:id` — para fechas generales del curso.
- `POST /assignments/:id/overrides` — para fechas de ampliación por usuario o sección.

---

## Estado actual (junio 2026)

| Área | Estado |
|---|---|
| `canvas_toolkit` | Estable, en uso activo |
| Scripts de matriculación | Migrados a `canvas_toolkit` |
| Scripts de historial | Migrados a `canvas_toolkit` |
| Scripts de cursos | Migración en progreso |
| Scripts de fechas | Migración en progreso |
| Scripts restantes | Legacy, aún en `utils/` |
| Tests unitarios | Pendiente |
| Documentación técnica | Este documento + `arquitectura.md` |

---

## Próximos pasos

1. **Migrar los scripts restantes a `canvas_toolkit`** — especialmente `04_activities_dates/` y `02_courses_pregradopresencial/`.
2. **Eliminar `utils/` legacy** una vez completada la migración.
3. **Agregar pruebas unitarias** para `canvas_toolkit` (al menos para el manejo de throttling y la paginación).
4. **Script de supletorios** (`11_supletorios/`) — ampliar funcionalidad.
5. **Nuevos scripts detectados en staging:**
   - `scripts/01_massive_enrollment/00_docentes/` — matriculación de docentes.
   - `scripts/02_courses_pregradopresencial/00_courses.py` — creación de cursos refactorizada.
   - `scripts/06_getcourses/07_fechas_por_periodo.py` — consulta de fechas por período.
