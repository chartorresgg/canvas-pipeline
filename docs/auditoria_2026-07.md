# Auditoría técnica del pipeline Canvas — Julio 2026

Alcance: `canvas_toolkit/` (5 módulos) + 26 scripts operativos en `scripts/`.
Método: lectura completa del código, verificación de imports contra el estado real del repo y del venv.

Severidades: 🔴 **Crítico** (rompe ejecución o puede dañar datos en Canvas) · 🟠 **Alto** (falla silenciosa o resultado incorrecto) · 🟡 **Medio** (deuda que frena mantenimiento) · ⚪ **Bajo**.

---

## 1. Bugs que rompen ejecución hoy (🔴)

### 1.1 `contenido_pages.py` — crash garantizado al generar el informe
`generar_informe_paginas_multiperiodo()` (línea 457) usa `api.api_url`, pero `CanvasAPI.__init__` nunca define ese atributo (solo `base_domain`). La opción 1 del menú (la única funcionalidad real del script) muere con `AttributeError` antes de analizar la primera página.

### 1.2 Imports rotos por profundidad de carpeta (5 scripts)
Estos scripts insertan `parents[2]` en `sys.path`, que para su profundidad apunta a `scripts/` y no a la raíz del proyecto, por lo que `from canvas_toolkit import …` falla con `ModuleNotFoundError` al ejecutarlos con `python ruta/al/script.py` (no hay `canvas_toolkit` instalado en el venv ni `.pth`):

| Script | Línea |
|---|---|
| `scripts/03_users/01_enrollments/00_enrollment.py` | 18 |
| `scripts/03_users/00_history_user/00_historial_usuario.py` | 31 |
| `scripts/03_users/00_history_user/00_diagnostico_page_views.py` | 15 |
| `scripts/02_courses/01_pregrado_presencial/00_courses.py` | 20 |
| `scripts/04_activities/quizzes_&_question_banks/01_questions.py` | 18 |

(`scripts/06_notas/nota_actividad.py` usa `parents[2]` y sí es correcto porque está un nivel más arriba — evidencia de que el hack manual por profundidad es inmanejable.)

### 1.3 `03_aulas_master` — pipeline modular muerto tras eliminar `legacy/`
`managers/course_upload_manager.py`, `page_updater.py` y `template_manager.py` importan `utils.api_client` / `utils.config`, que vivían en `scripts/legacy/utils/` y fueron eliminados en el commit `8c2b528`. `run_upload.py` no puede arrancar. Solo sobrevive el monolito `script_cargue_contenidos.py`, que:
- usa `requests` crudo sin reintentos ni manejo de 429,
- tiene `base_path = r'C:\Users\ceguzman\Documents'` (usuario que ya no existe en esta máquina),
- lee `ACCESS_TOKEN` a nivel de módulo sin `load_dotenv` (solo funciona si la variable está en el entorno del sistema).

### 1.4 `nota_actividad.py` — crash en búsqueda de cursos
`buscar_cursos_por_criterio()` (línea 125): `curso.get('sis_course_id', '').lower()`. Canvas devuelve `sis_course_id: null` para cursos sin SIS ID; `.get` retorna `None` (el default solo aplica si la clave no existe) y `None.lower()` lanza `AttributeError`. Basta un curso sin SIS en el período para tumbar la búsqueda.

---

## 2. Fallas silenciosas y resultados incorrectos (🟠)

### 2.1 `CanvasClient.paginate()` trunca datos en silencio
Si una página intermedia falla (timeout agotado, 5xx, 403 real), `_handle_response` devuelve `None` y `paginate` hace `return`: el consumidor recibe una lista **parcial sin ninguna señal de error**. Todos los informes (auditorías, notas, historial) pueden reportar totales incompletos como si fueran completos. Es el defecto más peligroso del toolkit porque corrompe reportería institucional sin dejar rastro.

### 2.2 `CanvasClient._handle_response` solo acepta HTTP 200
Un `201 Created` legítimo se registra como error y devuelve `None`. Consecuencias:
- Los scripts que crean recursos tuvieron que saltarse la capa pública y llamar al método privado `client._send()` (`duplicate_courses.py`, `00_crear_desde_plantilla.py`, `ampliacion_actividades.py` ×4) — el "workaround" institucionalizó el bypass del cliente.
- Riesgo latente: si Canvas responde 201 en `POST enrollments` o `POST courses`, `00_enrollment.py` y `00_courses.py` reportarían "fallo" habiendo creado el recurso — y el reintento crearía **duplicados**.

### 2.3 Búsqueda de estudiantes por `search_term` sin paginar
`ampliacion_actividades.obtener_estudiante_por_sis_id()` y `00_historial_usuario.buscar_estudiante_por_sis_id()` usan `client.get("accounts/1/users", params={"search_term": X})`: solo llega la **primera página (10 resultados por defecto)**. Si el término coincide con >10 usuarios, el estudiante puede no aparecer → "no encontrado" falso → en el flujo de tardíos, el estudiante se queda sin ampliación. Canvas ofrece el lookup exacto `users/sis_user_id:{id}` (ya usado correctamente en `01_enrollment_docentes.py`).

### 2.4 Overrides consultados sin paginación
`ampliacion_actividades.obtener_override_del_estudiante()` usa `client.get(...overrides)` sin `per_page`: si una actividad acumula >10 overrides, el del estudiante puede no verse → el script hace `POST` de un override nuevo en vez de `PUT` al existente → error 400 de Canvas o overrides duplicados.

### 2.5 Informes que se sobrescriben o chocan con Excel abierto
- `auditoria_bancos.py:545` y `06_auditoría_cursos.py:474`: `informe_actividades_multiperiodo_{periodos}.xlsx` **sin timestamp** (la variable `timestamp` se calcula y no se usa) → cada corrida pisa la anterior; si el archivo está abierto en Excel, `PermissionError` al final de un proceso de ~1 hora y se pierde todo.
- `auditoria_bancos.py:897` y `06_auditoría_cursos.py:787`: `informe_actividades.xlsx` fijo, mismo problema.
- `00_courses.py` reescribe el Excel de entrada (`GruposPorFranja.xlsx`) al final: si está abierto, los cursos ya se crearon en Canvas pero no quedan marcados como "Creado" → la próxima corrida los **duplica** (mitigado parcialmente por el CSV de reporte).

### 2.6 Scripts que se saltan el CanvasClient
`00_forums.py` (todo el script) y `01_questions.py` usan `client.session.get/put/post` directo: sin reintentos, sin backoff 429, sin registro de consumo de cuota, y sin paginación real (`per_page=100` sin seguir `Link: next`). En cursos con >100 discussion topics o archivos, el análisis queda incompleto en silencio.

### 2.7 Error ≠ vacío
Patrón repetido: `return result if result is not None else []` (`obtener_paginas_curso`, `obtener_conjuntos_grupos`, `obtener_profesores_curso`…). Un error de API queda indistinguible de "el curso no tiene X"; el informe registra "0 páginas / sin profesor" como dato válido.

---

## 3. Riesgos operativos en producción (🟠)

1. **Mutaciones masivas sin dry-run**: `auditoria_bancos.py` / `06_auditoría_cursos.py` (opción 1: fechas a TODOS los cursos de TODOS los períodos con confirmación `s/N`) y `ampliacion_actividades.py` no tienen modo simulación. Los scripts nuevos (`00_enrollment`, `00_courses`, `fechas_actividades_periodos`) sí lo tienen — el estándar existe pero no se aplicó hacia atrás.
2. **Desmatriculación destructiva**: `unenroll_user` usa `task=delete`, que borra la matrícula y sus calificaciones de forma irreversible (`task=conclude`/`deactivate` son recuperables). Está en `00_enrollment.py` y `01_enrollment_docentes.py`. Puede ser intencional, pero no está documentado ni advertido al operador.
3. **Concurrencia agresiva**: `duplicate_courses.py` lanza 10 hilos, cada uno con su propio `CanvasClient` y polling cada 15 s — presión considerable sobre la cuota; el aviso de cuota baja del toolkit se emite por instancia, así que 10 clientes = 10 contadores independientes que no ven el consumo agregado.
4. **`validate_token()` existe pero ningún script lo llama**: el primer síntoma de un token vencido es un error críptico a mitad del proceso.
5. **Timezone a mano**: `- timedelta(hours=5)` y `+ timedelta(hours=5)` repartidos en ≥4 scripts. Colombia no tiene DST, así que funciona, pero cada nueva copia es una oportunidad de invertir el signo (el formato `...T04:55:59Z` de `fechas_actividades_periodos` ya asume esa convención implícita).

---

## 4. Deuda técnica estructural (🟡)

### 4.1 Duplicación masiva
- `06_auditoría_cursos.py` (1 233 líneas) y `auditoria_bancos.py` (1 277) son **~85 % el mismo archivo**: misma clase `CanvasAPI`, mismo menú de 9 opciones, mismas funciones de carga de períodos, aplicación de fechas e informes. Uno fue clonado del otro para añadir métricas de bancos. Cada fix hay que hacerlo dos veces (los diffs pendientes de hoy son la prueba: el mismo cambio de `OUTPUT_DIR` en ambos).
- Ambos además **mezclan dos responsabilidades** sin relación: aplicar fechas masivas desde CSV **y** generar informes de auditoría. `01_informe_actividades.py` ya reimplementó los informes en versión limpia, y `fechas_actividades_periodos.py` reimplementó la aplicación de fechas — es decir, existen **cuatro** copias de `aplicar_fechas_a_curso` y **tres** de los informes.
- Funciones copiadas ≥3 veces entre scripts: `obtener_periodos_usuario`, `cargar_cursos_multiples_periodos`, `mostrar_resumen_periodos`, `formatear_fecha`, `extraer_nombre_curso`, `preguntar_modo` (dry-run), `titulo`, `get_access_token`, `setup_logging`, `EnrollmentManager` (entera, en 2 scripts).
- `ampliacion_actividades.py` (1 700 líneas): monolito con 9 flujos de menú, cuatro cachés globales a mano (ignorando `ThreadSafeCache` del toolkit) y una sección "FUNCIONES LEGACY" duplicada dentro del propio archivo.

### 4.2 El hack de `sys.path` (23 archivos)
Cada script calcula la raíz contando carpetas (`parents[2]` / `parents[3]`). Mover un script un nivel = import roto (ya pasó, ver §1.2). El paquete nunca se instaló en el venv (`pip install -e .` no existe: no hay `pyproject.toml`).

### 4.3 Configuración dispersa y rutas de máquina
- Rutas absolutas de usuario embebidas: `C:\Users\Charlie\Downloads\Calendario...xlsx` (`fechas_actividades_periodos.py:65` — ¡Downloads como fuente de producción!), OneDrive en `enrollment_docentes` (con override por env, bien) y `TERMS_POWER_BI_FILE`, `C:\Users\ceguzman\Documents` (aulas_master), rutas de `planes_de_estudio`.
- IDs institucionales regados: `TEACHER_ROLE_ID=4`, `ACCOUNT_ID=1` (hardcoded aparte de config), términos `105/106`, cuentas `10/15/208/311`, curso fuente `65022`, dominio `poli.instructure.com` literal en ≥5 scripts (para construir URLs de reporte).

### 4.4 Logging inconsistente
Tres esquemas conviven: `print` plano, `logging.basicConfig` por script y `canvas_toolkit.get_logger`. `get_logger` escribe por defecto en el **cwd** — por eso hay `canvas_automation.log`, `canvas_toolkit.log`, `canvas_upload.log` sueltos en la raíz del repo. Ningún log operativo queda en una ruta predecible.

### 4.5 `tests/` está vacío
Cero pruebas en todo el proyecto. Cada refactor (incluida la migración a canvas_toolkit ya hecha) se ha verificado solo ejecutando contra producción.

### 4.6 Menores (⚪)
- `Config` es una clase de solo atributos de clase instanciada como singleton; `validate()` imprime en vez de loggear.
- `io_utils.clean_dataframe` convierte `NaN` a la cadena `"nan"` (`astype(str)`), origen del patrón `val.lower() != "nan"` en `00_crear_desde_plantilla.py`.
- `01_questions.py`: la lógica de partición `questions[:5]` / `questions[5:6]` asume un formato de Word rígido y descarta silenciosamente preguntas extra; respuestas correctas dependen de resaltado amarillo sin validación de que exista exactamente una.
- `contenido_pages.LinkValidator` marca como "externa" cualquier URL que falle por red y valida `verify=True` sin manejar certificados institucionales.
- Nombre de archivo con carácter problemático: `06_auditoría_cursos.py` (tilde) y carpeta `quizzes_&_question_banks` (`&`) complican tooling en shell.

---

## 5. Lo que está bien (para conservar en v3)

- `CanvasClient`: sesión con pool, backoff exponencial, detección correcta de throttling 403+`X-Rate-Limit-Remaining`, `Retry-After`, monitoreo de costo de cuota. Base sólida.
- Los scripts "segunda generación" (`00_enrollment`, `01_enrollment_docentes`, `00_courses`, `fechas_actividades_periodos`, `00_historial_usuario`, `01_informe_actividades`) ya siguen un patrón consistente: dry-run, validación previa, reporte Excel de resultados, resumen con tasa de éxito. Ese patrón es el estándar de facto de la v3.
- `00_historial_usuario.py` es el mejor ejemplo: caché compartida, paralelismo moderado (3 workers), deduplicación de page views, exclusión de "Act as User", endpoint canónico de overrides.
- Registro local de cursos procesados por término (`fechas_actividades_periodos`) — idempotencia barata y efectiva.

---

## 6. Resumen priorizado

| # | Hallazgo | Sev. | Esfuerzo |
|---|---|---|---|
| 1 | `paginate()` trunca en silencio → informes incompletos sin aviso | 🔴 | Bajo (toolkit) |
| 2 | `_handle_response` rechaza 201 → bypass con `_send` y riesgo de duplicados | 🔴 | Bajo (toolkit) |
| 3 | `contenido_pages.py` crash `api.api_url` | 🔴 | Trivial |
| 4 | Imports rotos `parents[2]` en 5 scripts / hack sys.path en 23 | 🔴 | Bajo (pyproject + install -e) |
| 5 | `aulas_master` modular roto (`utils.api_client` eliminado) | 🔴 | Decisión: migrar o retirar |
| 6 | Búsqueda de estudiante sin paginar (`search_term`) | 🟠 | Bajo |
| 7 | Informes sobrescritos / sin timestamp / PermissionError | 🟠 | Trivial |
| 8 | `nota_actividad` crash `None.lower()` | 🟠 | Trivial |
| 9 | `forums`/`questions` bypass del cliente (sin retry/paginación) | 🟠 | Medio |
| 10 | Duplicación 06_auditoría ≈ auditoria_bancos (2 500 líneas dobles) | 🟡 | Medio (consolidar) |
| 11 | Sin dry-run en scripts que mutan masivamente | 🟡 | Medio |
| 12 | `tests/` vacío | 🟡 | Se ataca con la v3 |
