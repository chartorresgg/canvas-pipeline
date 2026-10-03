# Canvas LMS Automation — Politécnico Grancolombiano

Plataforma interna de automatización para Canvas LMS. Sustituye tareas manuales
repetitivas —crear cursos, matricular en masa, ampliar fechas, generar
informes— y consolida los datos de la operación en un warehouse local para
analizarlos.

No es una colección de scripts sueltos: es una librería central (`canvas_toolkit`)
con scripts operativos encima y un pipeline ELT que alimenta a Power BI.

> **Estado:** maduro-temprano y en uso real. La arquitectura está resuelta; lo
> que falta es *operación* — CI, ejecución programada y observabilidad.
> Ver [la hoja de ruta](#hoja-de-ruta).

---

## Las dos caras del proyecto

Entender esta división explica casi todas las decisiones del repo:

|                | Escritura                                                        | Lectura                                                |
| -------------- | ---------------------------------------------------------------- | ------------------------------------------------------ |
| **Qué hace**   | Modifica Canvas en producción                                    | Extrae, consolida e informa                            |
| **Fuente**     | API REST, siempre                                                | Warehouse DuckDB                                       |
| **Scripts**    | 9                                                                | ~11 informes + ~3 diagnósticos                         |
| **Exige**      | Rigor de ingeniería de software: `dry-run`, pruebas, idempotencia | Rigor de ingeniería de datos: una sola definición por métrica |

**La regla, escrita:** para leer, el warehouse es la fuente por defecto. La API
es la fuente cuando se escribe, cuando se verifica lo escrito, o cuando la
respuesta tiene que reflejar el estado de este minuto.

Todo script que modifica producción tiene `--dry-run`, y es innegociable.

---

## Inicio rápido

Guía completa en [docs/getting-started.md](docs/getting-started.md).

```bash
# 1. Entorno virtual
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

# 2. Dependencias y paquete en modo editable
pip install -r requirements.txt
pip install -e .                # habilita "from canvas_toolkit import ..." desde cualquier ruta

# 3. Credenciales
cp .env.example .env            # editar con tu token de Canvas

# 4. Verificar conexión
python -c "from canvas_toolkit import CanvasClient; CanvasClient().validate_token()"
```

### Variables de entorno

| Variable            | Descripción                  | Requerida                                            |
| ------------------- | ---------------------------- | ---------------------------------------------------- |
| `ACCESS_TOKEN`      | Token de acceso a Canvas API | Sí                                                   |
| `CANVAS_API_URL`    | URL base de la API           | No (default: `https://poli.instructure.com/api/v1/`) |
| `CANVAS_ACCOUNT_ID` | ID de cuenta Canvas          | No (default: `1`)                                    |

---

## Estructura

```
canvas-pipeline/
├── canvas_toolkit/          # Librería central compartida por todos los scripts
│   ├── client.py            # Cliente HTTP: reintentos, backoff, paginación estricta
│   ├── config.py            # Configuración centralizada (.env)
│   ├── cli.py               # Consola compartida: dry-run, períodos, fechas
│   ├── io_utils.py          # Excel/CSV, directorios de salida
│   ├── terms.py             # Períodos académicos
│   ├── asignaturas.py       # Catálogo de asignaturas
│   ├── operador.py          # Matrícula temporal del usuario Operador
│   ├── cache.py             # Caché en memoria thread-safe
│   └── logging_setup.py     # Logger con rotación (escribe en logs/)
├── canvas_warehouse/        # Warehouse: Canvas → DuckDB (python -m canvas_warehouse)
│   ├── extract.py           # Reports API: lanzar, esperar y descargar informes
│   ├── load.py              # Carga cruda de CSV a tablas raw_*
│   ├── provisioning.py      # Pipeline del provisioning (subcomando)
│   └── sql/                 # Capa de vistas: dim_*, fact_*, rpt_*
├── scripts/                 # Scripts operativos, por dominio Canvas
│   ├── 02_courses/          # Auditoría, creación, configuración, aulas máster, enlaces
│   ├── 03_users/            # Historial, matriculación, perfiles, subgrupos
│   ├── 04_activities/       # Actividades, foros, bancos de preguntas
│   ├── 06_notas/            # Notas y calificaciones
│   └── local/               # Utilidades sin API (planes de estudio)
├── tests/                   # 20 módulos de pruebas (unittest + mocks)
├── docs/                    # Documentación técnica y de decisiones
├── data/                    # Salida de reportes (gitignored)
└── logs/                    # Logs de ejecución (gitignored)
```

Catálogo detallado —entrada, salida y estado de cada script— en
[docs/scripts-catalog.md](docs/scripts-catalog.md).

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
save_excel(resultados, get_output_dir(__file__) / "reporte.xlsx")
```

---

## Stack

Python 3.9+ · Canvas REST API + Reports API · DuckDB · pandas · Power BI

| Capa              | Herramienta                                | Estado     |
| ----------------- | ------------------------------------------ | ---------- |
| Extracción        | Reports API + REST (`canvas_toolkit`)      | Hecho      |
| Almacenamiento    | DuckDB (→ Postgres cuando haya disparador) | Hecho      |
| Transformación    | `views.sql` (→ dbt cuando crezca)          | Hecho      |
| Consumo           | Power BI · SQL · scripts                   | Parcial    |
| Documentación     | Markdown + Mermaid + ADRs                  | Parcial    |
| Orquestación      | Tarea Programada → Dagster si escala       | **Falta**  |
| Calidad de datos  | SQL asserts → dbt tests                    | **Falta**  |
| CI/CD             | GitHub Actions                             | **Falta**  |
| Observabilidad    | Alertas + `meta_ejecuciones`               | **Falta**  |

---

## Hoja de ruta

Ordenada por retorno sobre esfuerzo. Detalle y justificación en
[docs/00_vision-y-arquitectura-objetivo.md](docs/00_vision-y-arquitectura-objetivo.md).

**Fase 1 — Cimentar** *(en curso)*

- [ ] CI en GitHub Actions — la brecha de mayor retorno
- [ ] Cinco diagramas C4 en Mermaid dentro del repo
- [ ] ADRs retroactivos de las cuatro decisiones ya tomadas
- [ ] Medir el ahorro actual: qué scripts se usan y cuánto tiempo ahorran
- [ ] Resolver el test de subgrupos que falla por el CSV excluido

**Fase 2 — Completar el warehouse**

- [ ] Calificaciones (REST o `ilumno_grade_export_csv`)
- [ ] Pruebas de calidad de datos como SQL asserts
- [ ] Carga incremental con versionado por fecha de corte
- [ ] Power BI conectado a las vistas `rpt_*`

**Fase 3 — Automatizar**

- [ ] Refresco programado y alertas de fallo
- [ ] Tabla `meta_ejecuciones` y tablero de salud del pipeline
- [ ] Migrar 2–3 scripts de informes a leer del warehouse (11 candidatos)

**Fase 4 — Ampliar**

- [ ] Gestionar acceso a Canvas Data 2 (empezar ya: el trámite es lento)
- [ ] Casos de intervención temprana — donde está el valor real
- [ ] Evaluar dbt si `views.sql` supera ~15 modelos

---

## Documentación

**Empezar por aquí**

| Documento                                                                       | Descripción                                                                       |
| ------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| [00_vision-y-arquitectura-objetivo.md](docs/00_vision-y-arquitectura-objetivo.md) | Qué tipo de proyecto es, cómo se justifica, arquitectura objetivo, stack y hoja de ruta |
| [01_preguntas-y-decisiones.md](docs/01_preguntas-y-decisiones.md)               | Preguntas abiertas y decisiones pendientes: distribución, dependencia de Canvas, riesgos |
| [getting-started.md](docs/getting-started.md)                                   | Configuración del entorno local                                                   |
| [scripts-catalog.md](docs/scripts-catalog.md)                                   | Catálogo de scripts: entrada, salida y estado                                     |

**Arquitectura**

| Documento                                                       | Descripción                                                       |
| --------------------------------------------------------------- | ------------------------------------------------------------------ |
| [arquitectura.md](docs/arquitectura.md)                         | Arquitectura técnica del proyecto                                 |
| [arquitectura_software.md](docs/arquitectura_software.md)       | Estándar de scripts y estructura por capas                        |
| [warehouse.md](docs/warehouse.md)                               | Pipeline ELT Canvas → DuckDB: modelo de datos y uso               |
| [arquitectura-warehouse.md](docs/arquitectura-warehouse.md)     | Qué es un pipeline y un warehouse, y cómo encaja con los scripts   |

**Proceso e historia**

| Documento                                                                       | Descripción                                                  |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------- |
| [github_conventions.md](docs/github_conventions.md)                             | Convenciones de commits, nombrado y ramas                    |
| [historial_desarrollo.md](docs/historico/historial_desarrollo.md)                         | Historial de decisiones y evolución                          |
| [auditoria_2026-07.md](docs/historico/auditoria_2026-07.md)                               | Auditoría técnica de julio 2026                              |
| [estado_proyecto_2026-07-07.md](docs/historico/estado_proyecto_2026-07-07.md)             | Revisión de estado: avance, pendientes y decisiones abiertas  |
| [bitacora-2026-08-18-warehouse.md](docs/historico/bitacora-2026-08-18-warehouse.md)       | Bitácora de la sesión del warehouse                          |
| [conversacion-2026-08-18-warehouse.md](docs/historico/conversacion-2026-08-18-warehouse.md) | Transcripción completa de esa sesión                         |

---

## Pruebas

```bash
python -m unittest discover -s tests -v
```

---

## Autor

**Carlos Eduardo Guzmán Torres** — Ingeniero de Sistemas y Analista de Datos
Politécnico Grancolombiano — solicitudesambientes@poligran.edu.co

---

*Uso interno. Distribución externa requiere autorización.*
