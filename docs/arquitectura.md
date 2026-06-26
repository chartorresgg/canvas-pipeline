# Arquitectura técnica — Canvas LMS Automation

## Visión general

El proyecto sigue una arquitectura en capas: una librería central (`canvas_toolkit`) que abstrae la comunicación con la API, modelos de datos, controladores de negocio, y scripts operativos por dominio. El objetivo es que cada script nuevo consuma `canvas_toolkit` en lugar de reimplementar autenticación, reintentos o logging.

```
┌─────────────────────────────────────────┐
│             Scripts operativos          │  scripts/XX_dominio/
├─────────────────────────────────────────┤
│            Controladores                │  controllers/
├─────────────────────────────────────────┤
│             Modelos de datos            │  models/
├─────────────────────────────────────────┤
│           canvas_toolkit                │  canvas_toolkit/
│  client · config · cache · logging · io │
└─────────────────────────────────────────┘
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
- **Paginación automática** — `client.paginate(endpoint)` itera sobre todas las páginas siguiendo los headers `Link` de Canvas.

```python
from canvas_toolkit import CanvasClient

client = CanvasClient()
client.validate_token()                        # verifica credenciales
curso  = client.get("courses/12345")           # GET → dict o None
result = client.post("courses", data={...})    # POST
result = client.put("courses/12345", data={})  # PUT

for item in client.paginate("courses/12345/enrollments"):
    ...  # itera automáticamente todas las páginas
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

Crea un logger con salida simultánea a consola y a archivo rotativo (`<name>.log`). Si el logger ya existe (misma sesión), lo reutiliza sin duplicar handlers.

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
| `generate_timestamp()` | `"20260626_143000"` |
| `get_output_dir(script_file)` | `data/<carpeta_script>/` desde la raíz del proyecto |
| `backup_file(path)` | Copia con timestamp antes de sobreescribir |

`get_output_dir(__file__)` resuelve la ruta correctamente sin importar desde dónde se ejecute el script.

---

## Modelos (`models/`)

Representaciones de entidades Canvas como dataclasses con type hints. No hacen llamadas a la API directamente; reciben los datos ya parseados.

| Módulo | Entidad |
|---|---|
| `models/assignment.py` | Tareas y entregas |
| `models/discussion.py` | Foros y discusiones |
| `models/enrollment.py` | Matriculaciones |
| `models/user.py` | Usuarios |

---

## Controladores (`controllers/`)

Orquestan operaciones usando los modelos y `canvas_toolkit`. Contienen la lógica de negocio: validaciones, operaciones en lote, manejo de errores de nivel de proceso.

| Módulo | Responsabilidad |
|---|---|
| `controllers/enrollment_controller.py` | Matriculación/desmatriculación masiva |
| `controllers/discussion_controller.py` | Gestión de foros |

---

## Scripts operativos (`scripts/`)

Cada subcarpeta es un dominio de negocio independiente. Los scripts leen un archivo de entrada (Excel/CSV), llaman a la API de Canvas via `canvas_toolkit`, y generan un reporte en `data/<carpeta>/`.

| Carpeta | Dominio |
|---|---|
| `00_forums_basicsciences/` | Foros de Ciencias Básicas |
| `01_massive_enrollment/` | Matriculación masiva de estudiantes y docentes |
| `02_courses_pregradopresencial/` | Creación de cursos pregrado presencial |
| `03_clear_activities_dates/` | Limpieza de fechas de actividades |
| `04_activities_dates/` | Actualización de fechas (incluyendo ampliaciones individuales) |
| `04_upload_courses/` | Carga masiva de cursos desde Excel |
| `06_getcourses/` | Consultas de cursos y fechas por período |
| `07_planes_de_estudio/` | Gestión de planes de estudio |
| `08_notas/` | Gestión de notas y calificaciones |
| `09_question_banks/` | Bancos de preguntas |
| `10_duplicar_cursos/` | Duplicación de cursos |
| `11_supletorios/` | Configuración de supletorios |
| `12_historial_usuario/` | Historial de acciones y diagnóstico de usuarios |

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

## Estado de migración

Los scripts en `scripts/` están en proceso de migración a `canvas_toolkit`. Los scripts que aún están en `utils/` (legacy) siguen funcionando pero serán migrados gradualmente.

- `canvas_toolkit` — arquitectura actual, todos los scripts nuevos deben usarla.
- `utils/` — legacy, no agregar código nuevo aquí.

---

## Seguridad

- Las credenciales (token de Canvas) se leen exclusivamente desde variables de entorno o `.env`.
- El `.env` está en `.gitignore` y nunca debe subirse al repositorio.
- El `User-Agent` identifica el cliente: `PoligranCanvasToolkit/1.0`.
