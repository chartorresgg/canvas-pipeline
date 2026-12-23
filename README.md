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
| **Scripts**    | 16, más uno que modifica archivos de OneDrive                    | 8 de consulta                                          |
| **Exige**      | Rigor de ingeniería de software: `dry-run`, pruebas, idempotencia | Rigor de ingeniería de datos: una sola definición por métrica |

**La regla, escrita:** para leer, el warehouse es la fuente por defecto. La API
es la fuente cuando se escribe, cuando se verifica lo escrito, o cuando la
respuesta tiene que reflejar el estado de este minuto.

Todo script que modifica producción tiene simulación (dry-run), y es innegociable.

---

## Inicio rápido

**Si solo vas a usar los programas, no instales nada de esto:** 11 de ellos se
abren con doble clic. Sigue la [guía de usuario](docs/guia-usuario.md).

Para trabajar en el código, guía completa en [docs/getting-started.md](docs/getting-started.md).

```bash
# 1. Entorno virtual (con Python 3.15 la instalación falla)
py -3.13 -m venv .venv          # en macOS/Linux: python3.13 -m venv .venv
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
│   ├── 04_activities/       # Actividades y foros
│   ├── 06_notas/            # Notas y calificaciones
│   └── local/               # Utilidades sin API (planes de estudio)
├── ejecutables/             # construir.py: crea los .exe de 11 scripts
├── plantillas/              # Excel de entrada vacíos, con instrucciones
├── tests/                   # 26 módulos de pruebas (unittest + mocks), también de la documentación
├── docs/                    # Documentación técnica y de decisiones
├── data/                    # Salida de reportes (gitignored)
└── logs/                    # Logs de ejecución (gitignored)
```

Catálogo detallado —entrada, salida y estado de cada script— en
[docs/automatizacion/catalogo-scripts.md](docs/automatizacion/catalogo-scripts.md).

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

Python 3.10–3.14 · Canvas REST API + Reports API · DuckDB · pandas · Power BI

| Capa              | Herramienta                                | Estado     |
| ----------------- | ------------------------------------------ | ---------- |
| Extracción        | Reports API + REST (`canvas_toolkit`)      | Hecho      |
| Almacenamiento    | DuckDB (→ Postgres cuando haya disparador) | Hecho      |
| Transformación    | `views.sql` (→ dbt cuando crezca)          | Hecho      |
| Consumo           | Power BI · SQL · scripts                   | Parcial    |
| Documentación     | Markdown + Mermaid + ADRs                  | Parcial    |
| Orquestación      | Tarea Programada → Dagster si escala       | **Falta**  |
| Calidad de datos  | SQL asserts → dbt tests                    | Iniciado   |
| CI/CD             | GitHub Actions                             | **Falta**  |
| Observabilidad    | Alertas + `meta_ejecuciones`               | **Falta**  |

---

## Hoja de ruta

Ordenada por retorno sobre esfuerzo. Detalle y justificación en
[docs/arquitectura/vision-y-arquitectura-objetivo.md](docs/arquitectura/vision-y-arquitectura-objetivo.md).

**Fase 1 — Cimentar** *(en curso)*

- [ ] CI en GitHub Actions — la brecha de mayor retorno
- [ ] Diagramas C4 en Mermaid (los del warehouse ya están: flujo de datos, secuencia y entidad-relación)
- [ ] ADRs retroactivos de las cuatro decisiones ya tomadas
- [ ] Medir el ahorro actual: qué scripts se usan y cuánto tiempo ahorran
- [x] Resolver el test de subgrupos que falla por el CSV excluido

**Fase 2 — Completar el warehouse**

- [ ] Calificaciones (REST o `ilumno_grade_export_csv`)
- [ ] Pruebas de calidad de datos como SQL asserts *(iniciado: cada carga rechaza claves repetidas)*
- [ ] Carga incremental con versionado por fecha de corte
- [ ] Power BI conectado a las vistas `rpt_*`
- [ ] Política de retención para las descargas de `data/warehouse/raw/`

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

Toda la documentación vive en [`docs/`](docs/README.md), versionada con el
código. El [índice](docs/README.md) indica qué leer según lo que necesites.

| Si necesitas… | Lee |
|---|---|
| Usar los scripts sin ser programador | [docs/guia-usuario.md](docs/guia-usuario.md) |
| Recibir o mantener el proyecto | [docs/entrega.md](docs/entrega.md) |
| Crear o repartir los `.exe` | [docs/automatizacion/ejecutables.md](docs/automatizacion/ejecutables.md) |
| Preparar el entorno | [docs/getting-started.md](docs/getting-started.md) |
| Saber qué hace cada script | [docs/automatizacion/catalogo-scripts.md](docs/automatizacion/catalogo-scripts.md) |
| Preparar el Excel que pide un script | [plantillas/README.md](plantillas/README.md) |
| Trabajar en el código con ayuda de IA | [CLAUDE.md](CLAUDE.md) |
| Operar el warehouse | [docs/warehouse/guia-operacion.md](docs/warehouse/guia-operacion.md) |
| Entender la arquitectura completa | [docs/arquitectura/ficha-tecnica.md](docs/arquitectura/ficha-tecnica.md) |

---

## Pruebas

```bash
python -m unittest discover -s tests      # sin dependencias extra
python -m pytest -q                       # si tienes pytest instalado
```

Además del código, las pruebas validan la documentación: que ningún enlace
entre documentos esté roto y que cada script tenga su ficha en el catálogo.

---

## Autor

**Carlos Eduardo Guzmán Torres** — Ingeniero de Sistemas y Analista de Datos
Politécnico Grancolombiano — solicitudesambientes@poligran.edu.co

---

*Uso interno. Distribución externa requiere autorización.*
