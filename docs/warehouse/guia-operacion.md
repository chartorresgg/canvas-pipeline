# Guía de operación del warehouse

Cómo ejecutar el pipeline, dónde quedan los datos y cómo consultarlos.

| Para… | Lee |
|---|---|
| Entender qué es y por qué está diseñado así | [arquitectura-warehouse.md](arquitectura-warehouse.md) |
| Saber qué tablas y vistas hay y cómo se relacionan | [modelo-de-datos.md](modelo-de-datos.md) |
| Ver en un diagrama por dónde pasa el dato y en qué orden | [flujo-de-datos.md](flujo-de-datos.md) |
| El catálogo del Sistema de Evaluación | [sistema-evaluacion.md](sistema-evaluacion.md) |

---

## Requisitos

Ninguno aparte del entorno del proyecto ([getting-started.md](../getting-started.md)).
DuckDB **no es un servidor** como MySQL o PostgreSQL: es una base embebida. El
motor es la librería `duckdb` que ya instala `requirements.txt`, y la base
completa es un solo archivo. No hay servicio que arrancar, ni usuarios, ni
puerto.

---

## Comandos

Todos se ejecutan desde la raíz del repositorio:

```bash
python -m canvas_warehouse --help                  # lista de subcomandos
python -m canvas_warehouse provisioning --help     # opciones de cada uno
```

| Subcomando | Qué hace | Habla con Canvas |
|---|---|---|
| `provisioning` | Descarga usuarios, cursos, matrículas, períodos, secciones, cuentas y administradores; los carga y aplica las vistas | Sí |
| `sistema-evaluacion` | Carga el catálogo del Sistema de Evaluación desde `data/00_sistema_evaluacion/` y valida su integridad | No |
| `diccionario-cd2` | Genera el Excel del diccionario de Canvas Data 2 | No |

### `provisioning`

```bash
# Un período
python -m canvas_warehouse provisioning --term 1328

# Toda la cuenta (sin --term)
python -m canvas_warehouse provisioning

# Recargar desde la descarga más reciente, sin llamar a Canvas
python -m canvas_warehouse provisioning --solo-cargar

# Recargar descargas concretas (varios períodos a la vez)
python -m canvas_warehouse provisioning --solo-cargar --carpeta term_1328_20260818_095235
```

`--solo-cargar` es el modo para iterar sobre `views.sql`: recarga en segundos y
sin gastar cuota. Sin `--carpeta` toma la descarga más reciente según la fecha
que lleva su nombre.

**La carga es todo o nada.** Antes de abrir la base se comprueba que estén
todas las tablas que las vistas necesitan; si falta una, no se carga nada. Y
la carga entera (tablas y vistas) corre en una transacción: si algo falla a
mitad, se revierte y la base queda como estaba.

**Varios períodos juntos.** Canvas entrega usuarios, períodos, cuentas y
administradores completos en cada descarga, aunque se pida un período. Al
cargar varias descargas, esas tablas se toman de la más reciente y solo se
suman cursos, secciones y matrículas; así nadie aparece repetido.

**Costo:** unos 7 puntos de cuota por informe. **Tiempo:** Canvas genera el
informe de forma asíncrona; el período 1328 tardó unos 18 minutos. El
`--timeout` por defecto es de 30 minutos.

### El filtro de roles

Por defecto se piden `TeacherEnrollment,StudentEnrollment,TaEnrollment`. Sin
ese filtro Canvas puede devolver **solo matrículas de estudiantes**, y entonces
todos los cursos parecerían no tener docente. Se comprobó en la primera
corrida del período 2026-2: 79.100 matrículas, todas `student`.

---

## Dónde quedan los datos

```
data/warehouse/
├── raw/<term>_<fecha>/     CSV tal como los entrega Canvas, una carpeta por descarga
└── canvas.duckdb           La base: tablas raw_* y vistas dim_*, fact_*, rpt_*
```

Toda la carpeta está en `.gitignore`: contiene nombres, correos y documentos de
toda la institución y **no debe salir del equipo**.

---

## Cómo ver la base

Mientras un cliente tenga la base abierta, ciérralo antes de ejecutar el
pipeline: DuckDB admite un solo proceso escritor a la vez.

**Interfaz web de DuckDB.** Un editor SQL en el navegador, sin instalar nada:

```bash
python -c "import duckdb; c = duckdb.connect('data/warehouse/canvas.duckdb', read_only=True); c.sql('CALL start_ui()'); input('Enter para cerrar')"
```

La primera vez descarga la extensión `ui`, así que necesita internet. Se abre
en solo lectura para que una consulta no pueda modificar la base.

**DBeaver o DataGrip.** Nueva conexión de tipo DuckDB, apuntando al archivo
`data/warehouse/canvas.duckdb`. Es lo más parecido a abrir MySQL Workbench.

**Desde Python:**

```python
import duckdb
con = duckdb.connect("data/warehouse/canvas.duckdb", read_only=True)
con.sql("SELECT * FROM rpt_cursos_resumen LIMIT 10").show()
```

Consultas de ejemplo en [modelo-de-datos.md](modelo-de-datos.md#consultas-de-ejemplo).

---

## Estado actual y problemas conocidos

Última carga: período 1330, 3 de octubre de 2026, con estudiantes, docentes y
monitores. No hay problemas abiertos.

**Control de claves en cada carga.** Después de aplicar las vistas se
comprueba que ninguna dimensión repita su clave (`usuario_id`, `curso_id`…).
Si alguna la repite, la carga se revierte: una clave repetida hace que los
informes cuenten filas de más. Así se descubrió que `users.csv` trae una fila
por login y no por persona.

Corregidos el 3 de octubre de 2026, con pruebas en
`tests/test_warehouse_provisioning.py`: `--solo-cargar` elegía la carpeta por
nombre y no por fecha; cargar varios períodos duplicaba usuarios y
matrículas; una descarga incompleta reemplazaba tablas antes de fallar; y
quien tenía dos logins aparecía dos veces en `dim_usuario`, con sus
matrículas contadas doble.

---

## Por qué Reports API y no solo REST

| | Reports API (`provisioning_csv`) | REST paginada |
|---|---|---|
| Volumen | Tablas completas en un ZIP | Una petición por página |
| Costo de cuota | ~7 puntos por informe | Miles de peticiones |
| Latencia | Minutos (asíncrono) | Inmediata |
| Uso | Carga masiva periódica | Datos puntuales y escritura |

El pipeline usa Reports para el grueso. REST queda para lo que Reports no trae
(calificaciones al día) y para escribir en Canvas.

---

## Conexión con Power BI

Todavía no hay ningún tablero conectado. Dos caminos:

- **ODBC:** instalar el driver ODBC de DuckDB y en Power BI elegir
  *Obtener datos > ODBC*, apuntando a `data/warehouse/canvas.duckdb`. Importar
  las vistas `rpt_*`.
- **Parquet:** exportar las vistas (`COPY rpt_matriculas TO 'x.parquet'`) y
  leerlas desde Power BI, que soporta Parquet sin drivers.

---

## Notas operativas

- **Períodos vacíos:** un período futuro puede traer `courses.csv` y
  `enrollments.csv` con 0 filas. El resumen lo marca como `<- vacía`; no es un
  error.
- **Tablas partidas:** cuando una tabla es muy grande, Canvas la entrega como
  `enrollments_1.csv`, `_2.csv`… El cargador las une en una sola tabla.
- **Informes ya programados:** la instancia tiene un `provisioning_csv`
  automático diario (~01:00). Conviene revisarlo antes de programar cargas
  propias, para no duplicar trabajo.

---

## Pendiente

- **Calificaciones:** `provisioning_csv` no las trae. Vía REST
  (`courses/:id/students/submissions`) o con el informe
  `ilumno_grade_export_csv`, ya disponible en la cuenta.
- **Carga incremental:** cada corrida reemplaza las tablas `raw_*`. Para
  conservar histórico hay que versionar por fecha de corte.
- **Refresco automático:** tarea programada de Windows o similar.
- **Pruebas de calidad de datos** sobre las vistas.
