# Arquitectura técnica — Canvas LMS Automation

## Visión general

El proyecto sigue una arquitectura de dos capas: una librería central (`canvas_toolkit`, instalable con `pip install -e .`) que abstrae la comunicación con la API, y scripts operativos delgados organizados por dominio. Cada script consume `canvas_toolkit` en lugar de reimplementar autenticación, reintentos, paginación o logging.

> Las capas `models/` y `controllers/` de la arquitectura MVC original se retiraron junto con el código legacy: resultaron demasiado abstractas para tareas operativas concretas (ver `historial_desarrollo.md`, Fase 1).

```
┌─────────────────────────────────────────────────┐
│              Scripts operativos                 │  scripts/<dominio>/
│  dry-run · validación previa · reporte Excel    │
├─────────────────────────────────────────────────┤
│               canvas_toolkit                    │  canvas_toolkit/
│  client · config · cache · logging · io · cli   │
└─────────────────────────────────────────────────┘
              │
              ▼
        Canvas LMS API REST
        poli.instructure.com/api/v1/
```

---

## canvas_toolkit

El corazón del proyecto. Todos los scripts nuevos deben importar desde aquí.

### `CanvasClient` (`client.py`)

Cliente HTTP sobre `requests.Session` con:

- **Pool de conexiones** — reutiliza la sesión TCP entre requests.
- **Reintentos con backoff exponencial** — hasta 5 intentos ante errores de red.
- **Detección de throttling** — Canvas señaliza rate-limiting con `429` o con `403` + header `X-Rate-Limit-Remaining`. El cliente distingue un 403 de permisos (sin header) de un 403 de cuota (con header) y reintenta correctamente.
- **Advertencia de cuota baja** — cuando `X-Rate-Limit-Remaining` cae bajo 200 puntos, emite un warning en el log antes de que Canvas empiece a rechazar requests.
- **Resumen de consumo** — al terminar la ejecución, loguea el total de `X-Request-Cost` acumulado.
- **Aceptación de 2xx** (v3) — cualquier respuesta 200–299 es éxito; un `201 Created` ya no se registra como error (antes obligaba a los scripts a saltarse la capa pública).
- **Paginación estricta** (v3) — `client.paginate(endpoint)` itera todas las páginas siguiendo los headers `Link` de Canvas y **lanza `CanvasAPIError` si una página intermedia falla**: nunca devuelve resultados parciales en silencio (con `strict=False` se recupera el comportamiento tolerante).
- **Errores explícitos** (v3) — `CanvasAPIError` transporta endpoint, status HTTP y cuerpo de la respuesta.
- **`request(method, endpoint, **kwargs)`** (v3) — método público que devuelve el `Response` crudo, para los casos que necesitan el status o los headers (reemplaza los usos del método privado `_send`).
- **`get_by_sis_user_id(sis_id)`** (v3) — lookup exacto vía `users/sis_user_id:{id}`, en lugar del `search_term` paginado que solo traía la primera página.

```python
from canvas_toolkit import CanvasClient, CanvasAPIError

client = CanvasClient()
client.validate_token()                        # verifica credenciales
curso  = client.get("courses/12345")           # GET → dict o None
result = client.post("courses", data={...})    # POST (acepta 200–299)
result = client.put("courses/12345", data={})  # PUT
user   = client.get_by_sis_user_id("100012345")

try:
    for item in client.paginate("courses/12345/enrollments"):
        ...  # itera automáticamente todas las páginas
except CanvasAPIError as e:
    ...  # una página falló: el resultado parcial NO se entrega como completo
```

### `Config` (`config.py`)

Lee variables de entorno desde `.env` (raíz del proyecto) o del entorno del sistema. Soporta tres nombres históricos del token (`ACCESS_TOKEN`, `Access_Token`, `CANVAS_ACCESS_TOKEN`) para compatibilidad con scripts legacy.

```python
from canvas_toolkit import config

config.CANVAS_API_URL      # "https://poli.instructure.com/api/v1/"
config.CANVAS_ACCOUNT_ID   # "1"
config.get_access_token()  # token desde .env o variable de entorno
config.validate()          # True/False — imprime error si falta el token
```

### `get_logger` (`logging_setup.py`)

Crea un logger con salida simultánea a consola y a archivo rotativo (`logs/<name>.log` en la raíz del proyecto — antes escribía en el cwd, lo que regaba archivos `.log` por el repo). Si el logger ya existe (misma sesión), lo reutiliza sin duplicar handlers.

```python
from canvas_toolkit import get_logger

logger = get_logger("mi_script")
logger.info("Iniciando proceso...")
logger.warning("Cuota baja")
logger.error("Falló la operación")
```

Formato del log: `2026-06-26 14:30:00 | INFO     | Iniciando proceso...`

Rotación: 5 MB por archivo, 3 archivos de respaldo.

### `ThreadSafeCache` (`cache.py`)

Caché clave-valor en memoria con lock para uso desde múltiples hilos. Útil para evitar llamadas redundantes a la API dentro de una misma ejecución.

```python
from canvas_toolkit import ThreadSafeCache

cache = ThreadSafeCache()
if "courses" not in cache:
    cache.set("courses", client.get("courses"))
cursos = cache.get("courses")
```

### `io_utils` (`io_utils.py`)

Utilidades de I/O para scripts que leen Excel/CSV como entrada y generan reportes de salida.

| Función | Uso |
|---|---|
| `load_excel(path, sheet_name?)` | Lee un Excel como DataFrame |
| `load_csv(path, encoding?)` | Lee un CSV como DataFrame |
| `save_excel(data, path, sheet?)` | Guarda DataFrame o lista de dicts a Excel |
| `save_csv(data, path, encoding?)` | Guarda a CSV |
| `clean_dataframe(df)` | Elimina filas/columnas vacías, limpia espacios |
| `validate_columns(df, required)` | Retorna columnas faltantes |
| `generate_timestamp()` | `"20260707_143000"` |
| `find_project_root(start?)` | Raíz del proyecto (donde vive `.env`/`pyproject.toml`) |
| `get_output_dir(script_file)` | `data/<carpeta_script>/` desde la raíz del proyecto |
| `backup_file(path)` | Copia con timestamp antes de sobreescribir |

`get_output_dir(__file__)` resuelve la ruta correctamente sin importar desde dónde se ejecute el script.

### `cli` (`cli.py`) — utilidades de consola compartidas (v3)

Consolida lo que antes estaba copiado ≥3 veces entre scripts. Nada más entra aquí sin cumplir esa regla.

| Función | Uso |
|---|---|
| `titulo(texto)` | Banner de sección en consola |
| `preguntar_modo()` | Selector dry-run / ejecución real con confirmación |
| `pedir_periodos()` | Captura y validación de IDs de término |
| `listar_cursos_por_termino(client, term_id, account_id?)` | Cursos de un término, paginados |
| `a_fecha_local(iso)` / `formatear_fecha(iso)` | Conversión ISO-UTC → hora Colombia en un solo lugar |
| `extraer_nombre_curso(nombre)` | Regla institucional: lo que sigue al último `/` |

---

## Scripts operativos (`scripts/`)

Cada subcarpeta es un dominio de negocio independiente. Los scripts leen un archivo de entrada (Excel/CSV) o piden parámetros por consola, llaman a la API de Canvas vía `canvas_toolkit`, y generan un reporte Excel con timestamp bajo `data/`.

| Carpeta | Dominio |
|---|---|
| `02_courses/00_auditoria/` | Auditoría de configuración de cursos (solo lectura) |
| `02_courses/01_pregrado_presencial/` | Creación masiva de cursos pregrado |
| `02_courses/02_configuraciones/` | Publicación y asignación de sub-cuentas |
| `02_courses/03_aulas_master/` | Carga de contenido a cursos (aulas máster) |
| `02_courses/04_plantilla/` | Creación de cursos desde plantilla |
| `02_courses/05_content_links/` | Auditoría de enlaces y páginas HTML |
| `02_courses/duplicacion/` | Duplicación masiva de cursos |
| `03_users/00_history_user/` | Historial de accesos y diagnóstico por usuario |
| `03_users/01_enrollments/` | Matriculación masiva de estudiantes y docentes |
| `03_users/02_profile/` | Perfil de usuario |
| `03_users/03_course_users/` | Exportación de usuarios por curso |
| `04_activities/assignments/` | Fechas, ampliaciones e informes de actividades |
| `04_activities/discussions/` | Auditoría y gestión de foros |
| `04_activities/quizzes_&_question_banks/` | Bancos de preguntas y cuestionarios |
| `06_notas/` | Notas y calificaciones |
| `local/planes_de_estudio/` | Planes de estudio (sin API Canvas) |

### Estándar de script v3

Todo script que **muta** Canvas debe tener: (1) modo dry-run, (2) validación previa de existencia, (3) confirmación explícita, (4) reporte Excel con resultado por fila, (5) salida con timestamp bajo `data/` vía `get_output_dir`. Los de solo lectura: (4) y (5). Los scripts de "segunda generación" (`00_enrollment`, `01_enrollment_docentes`, `00_courses`, `fechas_actividades_periodos`, `00_historial_usuario`, `01_informe_actividades`) son la referencia del patrón.

---

## Flujo de datos típico

```
Archivo Excel/CSV (entrada)
        │
        ▼
   io_utils.load_excel()
        │
        ▼
   Validación de columnas
        │
        ▼
   CanvasClient.get/post/put/paginate()
        │
   ┌────┴────┐
  API OK   Error → logger.error() + registro en reporte
   │
   ▼
   Lista de resultados
        │
        ▼
   io_utils.save_excel()  →  data/<carpeta>/<nombre>_<timestamp>.xlsx
```

---

## Manejo de throttling

Canvas impone límites de tasa de API. El `CanvasClient` los gestiona automáticamente:

1. Detecta `429` o `403 + X-Rate-Limit-Remaining`.
2. Lee `Retry-After` si está presente; si no, aplica backoff exponencial (2s, 4s, 8s…).
3. Reintenta hasta 5 veces antes de registrar el error y continuar.
4. Advierte en el log cuando la cuota cae bajo 200 puntos (`QUOTA_WARNING_THRESHOLD`).
5. Al terminar la ejecución, imprime el costo total acumulado (`X-Request-Cost`).

---

## Empaquetado y pruebas

- `canvas_toolkit` está empaquetado (`pyproject.toml`, v3.0.0) y se instala en modo editable: `pip install -e .`. Esto eliminó el hack histórico de `sys.path.insert(parents[N])` en los scripts.
- La migración a `canvas_toolkit` está **completa**: la carpeta `legacy/` y el módulo `utils/` fueron eliminados; todos los scripts operativos consumen el toolkit.
- `tests/` contiene la suite unitaria (unittest + mocks, sin dependencias nuevas): cliente HTTP (2xx, throttling, paginación estricta), `cli`, `io_utils` y aulas_master. Ejecutar con `python -m unittest discover -s tests`.

---

## Seguridad

- Las credenciales (token de Canvas) se leen exclusivamente desde variables de entorno o `.env`.
- El `.env` está en `.gitignore` y nunca debe subirse al repositorio.
- El `User-Agent` identifica el cliente: `PoligranCanvasToolkit/1.0`.
