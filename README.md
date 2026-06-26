# Canvas LMS Automation — Politécnico Grancolombiano

Pipeline de automatización en Python para gestionar Canvas LMS mediante su API REST. Elimina tareas manuales repetitivas (creación de cursos, matriculación masiva, actualización de fechas, generación de reportes) y establece una base modular y reutilizable para el equipo.

---

## Estructura del proyecto

```
00_data_pipeline/
├── canvas_toolkit/          # Librería central compartida por todos los scripts
│   ├── client.py            # Cliente HTTP con reintentos, backoff y paginación
│   ├── config.py            # Configuración centralizada (.env)
│   ├── cache.py             # Caché en memoria thread-safe
│   ├── logging_setup.py     # Logger con rotación de archivos
│   └── io_utils.py          # Lectura/escritura Excel/CSV, directorios de salida
├── scripts/                 # Scripts operativos organizados por dominio
│   ├── 00_forums_basicsciences/   # Auditoría de foros de Ciencias Básicas
│   ├── 02_courses/                # Gestión de cursos
│   │   ├── 00_auditoria/          # Auditoría de configuración de cursos
│   │   ├── 01_pregrado_presencial/ # Creación masiva de cursos pregrado
│   │   ├── 02_configuraciones/    # Publicación y asignación de sub-cuentas
│   │   ├── 03_aulas_master/       # Carga de contenido a cursos (aulas máster)
│   │   └── 05_content_links/      # Auditoría de enlaces y páginas HTML
│   ├── 03_users/                  # Gestión de usuarios
│   │   ├── 00_history_user/       # Historial de accesos y diagnóstico por usuario
│   │   └── 01_enrollments/        # Matriculación masiva de estudiantes y docentes
│   ├── 04_activities/             # Fechas y ampliaciones de actividades
│   │   ├── 00_ampliación/         # Ampliación de plazos por estudiante
│   │   └── 01_periodos/           # Fechas masivas por período académico
│   ├── 05_upload_courses/         # Carga de contenido a cursos
│   ├── 06_question_banks/         # Auditoría y creación de bancos de preguntas
│   ├── 07_planes_de_estudio/      # Gestión de planes de estudio
│   ├── 10_duplicar_cursos/        # Duplicación masiva de cursos
│   └── legacy/                    # Scripts anteriores (pendientes de migración)
├── data/                    # Salida de reportes (gitignored)
├── docs/                    # Documentación técnica
├── tests/                   # Pruebas unitarias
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

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Configurar credenciales
cp .env.example .env            # editar con tu token de Canvas

# 4. Verificar conexión
python -c "from canvas_toolkit import CanvasClient; CanvasClient().validate_token()"
```

---

## Uso del canvas_toolkit

```python
from canvas_toolkit import CanvasClient, get_logger, config
from canvas_toolkit.io_utils import load_excel, save_excel, get_output_dir

logger = get_logger("mi_script")
client = CanvasClient()

# GET simple
curso = client.get("courses/12345")

# Paginación automática
for alumno in client.paginate("courses/12345/enrollments"):
    print(alumno["user"]["name"])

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


---

## Autor

**Carlos Eduardo Guzmán Torres** — Ingeniero de Sistemas y Analista de Datos  
Politécnico Grancolombiano — solicitudesambientes@poligran.edu.co

---

*Uso interno. Distribución externa requiere autorización.*