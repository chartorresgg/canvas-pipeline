# Canvas LMS Automation — Politécnico Grancolombiano

Pipeline de automatización en Python para gestionar Canvas LMS mediante su API REST. Elimina tareas manuales repetitivas (creación de cursos, matriculación masiva, actualización de fechas, generación de reportes) y establece una base modular y reutilizable para el equipo.

---

## Estructura del proyecto

```
00_data_pipeline/
├── canvas_toolkit/          # Librería central compartida por todos los scripts
│   ├── client.py            # Cliente HTTP: reintentos, backoff, paginación estricta, CanvasAPIError
│   ├── warehouse/           # Reports API (extracción masiva) + carga a DuckDB
│   ├── config.py            # Configuración centralizada (.env)
│   ├── cache.py             # Caché en memoria thread-safe
│   ├── logging_setup.py     # Logger con rotación de archivos (escribe en logs/)
│   ├── io_utils.py          # Lectura/escritura Excel/CSV, directorios de salida
│   └── cli.py               # Utilidades de consola compartidas (dry-run, períodos, fechas)
├── scripts/                 # Scripts operativos organizados por dominio Canvas
│   ├── 02_courses/                # Gestión de cursos
│   │   ├── 00_auditoria/          # Auditoría de configuración de cursos (solo lectura)
│   │   ├── 01_pregrado_presencial/ # Creación masiva de cursos pregrado
│   │   ├── 02_configuraciones/    # Publicación y asignación de sub-cuentas
│   │   ├── 03_aulas_master/       # Carga de contenido a cursos (aulas máster)
│   │   ├── 04_plantilla/          # Creación de cursos desde plantilla
│   │   ├── 05_content_links/      # Auditoría de enlaces y páginas HTML
│   │   └── duplicacion/           # Duplicación masiva de cursos
│   ├── 03_users/                  # Gestión de usuarios
│   │   ├── 00_history_user/       # Historial de accesos y diagnóstico por usuario
│   │   ├── 01_enrollments/        # Matriculación masiva de estudiantes y docentes
│   │   ├── 02_profile/            # Perfil de usuario
│   │   └── 03_course_users/       # Exportación de usuarios por curso
│   ├── 04_activities/             # Contenidos y actividades del curso
│   │   ├── assignments/           # Fechas, ampliaciones e informes de actividades
│   │   ├── discussions/           # Auditoría y gestión de foros
│   │   └── quizzes_question_banks/ # Bancos de preguntas y cuestionarios
│   ├── 06_notas/                  # Notas y calificaciones
│   ├── 07_warehouse/              # Pipeline ELT: Canvas -> DuckDB (views.sql)
│   └── local/                     # Utilidades locales (sin API Canvas)
│       └── planes_de_estudio/     # Gestión de planes de estudio
├── data/                    # Salida de reportes (gitignored)
├── docs/                    # Documentación técnica
├── logs/                    # Logs de ejecución (gitignored)
├── tests/                   # Pruebas unitarias (unittest + mocks)
├── pyproject.toml           # Empaquetado de canvas_toolkit (pip install -e .)
├── .env                     # Variables de entorno (no subir al repo)
└── requirements.txt
```

---

## Inicio rápido

Ver [docs/getting-started.md](docs/getting-started.md) para la guía completa de configuración del entorno local.

```bash
# 1. Clonar y crear entorno virtual
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

# 2. Instalar dependencias y el paquete en modo editable
pip install -r requirements.txt
pip install -e .                # habilita "from canvas_toolkit import ..." desde cualquier ruta

# 3. Configurar credenciales
cp .env.example .env            # editar con tu token de Canvas

# 4. Verificar conexión
python -c "from canvas_toolkit import CanvasClient; CanvasClient().validate_token()"
```

---

## Uso del canvas_toolkit

```python
from canvas_toolkit import CanvasClient, CanvasAPIError, get_logger, config
from canvas_toolkit.io_utils import load_excel, save_excel, get_output_dir

logger = get_logger("mi_script")
client = CanvasClient()

# GET simple
curso = client.get("courses/12345")

# Paginación estricta: lanza CanvasAPIError si una página intermedia falla
# (nunca devuelve resultados parciales en silencio)
for alumno in client.paginate("courses/12345/enrollments"):
    print(alumno["user"]["name"])

# Creación de recursos (acepta cualquier 2xx, p. ej. 201 Created)
nuevo = client.post("accounts/1/courses", data={"course[name]": "Mi curso"})

# Lookup exacto por SIS ID (sin search_term paginado)
usuario = client.get_by_sis_user_id("100012345")

# Guardar reporte
output_dir = get_output_dir(__file__)
save_excel(resultados, output_dir / "reporte.xlsx")
```

---

## Variables de entorno requeridas


| Variable            | Descripción                  | Requerida                                            |
| ------------------- | ---------------------------- | ---------------------------------------------------- |
| `ACCESS_TOKEN`      | Token de acceso a Canvas API | Sí                                                   |
| `CANVAS_API_URL`    | URL base de la API           | No (default: `https://poli.instructure.com/api/v1/`) |
| `CANVAS_ACCOUNT_ID` | ID de cuenta Canvas          | No (default: `1`)                                    |


---

## Tecnologías

- Python 3.9+
- Canvas LMS REST API
- pandas, requests, openpyxl, python-dotenv, tqdm

---

## Documentación


| Documento                                                    | Descripción                                             |
| ------------------------------------------------------------ | ------------------------------------------------------- |
| [docs/arquitectura.md](docs/arquitectura.md)                 | Arquitectura técnica del proyecto                       |
| [docs/getting-started.md](docs/getting-started.md)           | Guía de configuración del entorno local                 |
| [docs/conventions.md](docs/conventions.md)                   | Convenciones de commits y nombrado                      |
| [docs/historial_desarrollo.md](docs/historial_desarrollo.md) | Historial de decisiones y evolución                     |
| [docs/scripts-catalog.md](docs/scripts-catalog.md)           | Catálogo de todos los scripts: entrada, salida y estado |
| [docs/auditoria_2026-07.md](docs/auditoria_2026-07.md)       | Auditoría técnica de julio 2026 (hallazgos y severidades) |
| [docs/arquitectura_v3.md](docs/arquitectura_v3.md)           | Propuesta de arquitectura v3 y estándar de scripts      |
| [docs/estado_proyecto_2026-07-07.md](docs/estado_proyecto_2026-07-07.md) | Revisión de estado: avance v3, pendientes y decisiones abiertas |
| [docs/refactor-ampliacion.md](docs/refactor-ampliacion.md)   | Propuesta para fraccionar el monolito `ampliacion_actividades.py` |
| [docs/warehouse.md](docs/warehouse.md)                       | Pipeline ELT Canvas → DuckDB: arquitectura, modelo de datos y uso |
| [docs/arquitectura-warehouse-explicada.md](docs/arquitectura-warehouse-explicada.md) | Qué es un pipeline y un warehouse, las cuatro capas y cómo encaja con los scripts existentes |
| [docs/bitacora-2026-08-18-warehouse.md](docs/bitacora-2026-08-18-warehouse.md) | Bitácora de la sesión: decisiones, hallazgos, problemas corregidos y pendientes |
| [docs/conversacion-2026-08-18-warehouse.md](docs/conversacion-2026-08-18-warehouse.md) | Transcripción completa de la sesión: el hilo de preguntas, decisiones y su porqué |
| [docs/vision-y-arquitectura-objetivo.md](docs/vision-y-arquitectura-objetivo.md) | Visión: qué tipo de proyecto es, cómo se justifica, arquitectura objetivo y stack |


---

## Autor

**Carlos Eduardo Guzmán Torres** — Ingeniero de Sistemas y Analista de Datos  
Politécnico Grancolombiano — solicitudesambientes@poligran.edu.co

---

*Uso interno. Distribución externa requiere autorización.*