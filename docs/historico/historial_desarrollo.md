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

## Fase 7 — Auditoría técnica y arquitectura v3 (julio 2026)

**Commits:** `cba8ff7` → `51e77fc`

**Detonante:** una auditoría completa del código (`docs/auditoria_2026-07.md`) encontró bugs críticos (imports rotos por el hack de `sys.path`, crashes garantizados, informes truncados en silencio por `paginate`, rechazo de respuestas 201 que institucionalizó el bypass del cliente con `_send`) y duplicación masiva (~2 500 líneas dobles entre las dos auditorías). La respuesta fue la arquitectura v3 (`docs/arquitectura_v3.md`), cuyo principio es: la v2 ya tiene la forma correcta; la v3 endurece el toolkit y elimina las fallas silenciosas, sin frameworks ni dependencias nuevas.

**Lo que se hizo:**

- **Paquete instalable** (`cba8ff7`): `pyproject.toml` + `pip install -e .` — mata el hack de `sys.path.insert(parents[N])` que ya había roto 5 scripts.
- **Toolkit v3** (`7e59291`): excepción `CanvasAPIError` (endpoint, status, cuerpo); `_handle_response` acepta 200–299 (un 201 ya no es "error"); `paginate()` estricto que lanza en vez de truncar en silencio; método público `request()` (reemplaza `_send`); `get_by_sis_user_id()` (lookup exacto en vez de `search_term` paginado); `get_logger` escribe en `logs/` (no en el cwd); nuevo módulo `cli.py` con las utilidades de consola copiadas ≥3 veces entre scripts.
- **Suite de pruebas inicial** (`13f4a31`): 34 pruebas (unittest + mocks) para cliente, cli, io_utils y aulas_master — `tests/` deja de estar vacío.
- **Fixes críticos en scripts** (`10e1a00`): crash de `contenido_pages`, imports rotos, `None.lower()` en `nota_actividad`, informes con timestamp (ya no se sobrescriben), overrides paginados, `forums`/`questions` migrados del `session` crudo al cliente con reintentos.
- **aulas_master** (`5750162`): se retiró el pipeline modular muerto (dependía de `utils/` eliminado) y el monolito `script_cargue_contenidos.py` se migró a `canvas_toolkit` con ruta de ZIP configurable.
- **Consolidación de auditorías** (`7ccd355`): `06_auditoría_cursos.py` pasó a solo lectura (la aplicación de fechas vive en `fechas_actividades_periodos.py`) y `01_informe_actividades.py` absorbió las métricas de bancos de `auditoria_bancos.py` (Informe 4).

**Decisión de fondo:** el patrón de los scripts "segunda generación" (dry-run, validación previa, confirmación, reporte Excel por fila, salida con timestamp) se volvió el **estándar obligatorio** para todo script que mute Canvas.

---

## Estado actual (julio 2026)

| Área | Estado |
|---|---|
| `canvas_toolkit` | v3.0.0 — empaquetado, instalable, con errores explícitos y paginación estricta |
| Migración a `canvas_toolkit` | **Completa** — `legacy/` y `utils/` eliminados |
| Tests unitarios | 34 pruebas, todas pasan (`python -m unittest discover -s tests`) |
| Consolidación de auditorías | Hecha en código; falta validar el Informe 4 de bancos y retirar `auditoria_bancos.py` |
| Documentación técnica | Este documento + `arquitectura.md` + `auditoria_2026-07.md` + `arquitectura_v3.md` + `estado_proyecto_2026-07-07.md` |

---

## Próximos pasos

Ver el detalle en `docs/estado_proyecto_2026-07-07.md` (§6). En resumen:

1. **Validar el Informe 4 de bancos** contra un período real y **retirar `auditoria_bancos.py`** (~85 % duplicado de la auditoría de cursos).
2. **Decisiones de arquitectura abiertas** (requieren al dueño):
   - `task=delete` en desmatriculación (borrado irreversible de matrícula + calificaciones): ¿cambiar a `conclude` o documentar como intencional?
   - Mover la plantilla de `fechas_actividades_periodos.py` fuera de `Downloads/` a una ruta configurable por variable de entorno.
   - Refactor de `ampliacion_actividades.py` (1 727 líneas), el mayor monolito restante.
3. **Deuda menor**: dry-run retroactivo en scripts viejos que mutan, unificar los tres esquemas de logging, `UnicodeEncodeError` de emojis en consola cp1252, invocar `validate_token()` al arrancar los scripts.
