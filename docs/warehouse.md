# Warehouse de Canvas — pipeline ELT

Extrae las tablas maestras de Canvas, las carga en DuckDB y expone una capa de
vistas SQL para consultas propias, Power BI y automatizaciones.

Sustituye la descarga manual de informes desde *Cuenta > Configuración >
Informes*: es el mismo mecanismo, llamado por API.

---

## Por qué Reports API y no solo REST

| | Reports API (`provisioning_csv`) | REST paginada |
|---|---|---|
| Volumen | Tablas completas en un ZIP | 1 request por página |
| Costo de cuota | ~7 puntos por informe | Miles de requests |
| Latencia | Minutos (asíncrono) | Inmediato |
| Uso | Carga masiva periódica | Deltas y datos puntuales |

El pipeline usa **las dos**: Reports para el grueso (usuarios, cursos,
matrículas), REST para lo que Reports no cubre (submissions, calificaciones al
día) y para escribir en Canvas.

Medición real (período 2026-2, cuenta completa de usuarios): ZIP de ~20 MB,
256.551 usuarios, **7,2 puntos de cuota**. Reconstruir eso paginando habría
costado decenas de miles de requests.

---

## Arquitectura

```
Canvas Reports API ──┐
                     ├─► CSV crudos (data/07_warehouse/<term>_<ts>/)
Canvas REST API ─────┘                │
                                      ▼
                        DuckDB  data/warehouse/canvas.duckdb
                                      │
                     raw_*  (crudo, todo VARCHAR, sin transformar)
                                      │  views.sql
                     dim_* / fact_* / rpt_*  (tipado + reglas de negocio)
                                      │
                     Power BI · consultas SQL · scripts de automatización
```

**Es ELT, no ETL**: el dato entra crudo y se transforma *dentro* de la base con
SQL. Cambiar una regla de negocio es reescribir `views.sql` y volver a
ejecutarlo — sin descargar nada de Canvas otra vez. Además el crudo queda
siempre disponible para auditar de dónde salió una cifra.

### Por qué todo entra como VARCHAR

Los IDs de Canvas y los SIS ID son **identificadores, no cantidades**. Si
DuckDB infiriera tipos, un SIS ID `000123` se cargaría como `123` y dejaría de
casar con el mismo código en otra tabla. El tipado se aplica en las vistas,
donde ya se sabe qué significa cada columna.

---

## Uso

```bash
# Un período
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328

# Varios períodos de una vez
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328 --term 1325

# Recargar la base desde los CSV ya descargados (no llama a Canvas)
python scripts/07_warehouse/00_extraer_provisioning.py --solo-cargar
```

`--solo-cargar` es el modo de trabajo mientras se itera sobre `views.sql`:
recarga en segundos y sin consumir cuota.

### El filtro de roles importa

Por defecto el script pide `TeacherEnrollment,StudentEnrollment,TaEnrollment`.
Sin ese filtro, Canvas puede devolver **solo matrículas de estudiantes** — y
entonces todos los cursos parecerían no tener docente asignado. Se comprobó en
la primera corrida del período 2026-2: 79.100 matrículas, todas `student`.

`rpt_cursos_sin_docente` está blindada contra ese falso positivo: si en la
carga no hay ni un docente, devuelve 0 filas en vez de señalar toda la
institución.

---

## Resultado verificado (período 1328, 18-ago-2026)

| Tabla | Filas |
|---|---|
| `raw_users` | 256.552 |
| `raw_enrollments` | 79.100 |
| `raw_courses` | 1.109 |
| `raw_sections` | 1.109 |
| `raw_terms` | 1.085 |
| `raw_admins` | 68 |
| `raw_accounts` | 45 |

Tiempo: ~18 min de generación en Canvas + 8 s de carga. Coste: ~7 puntos de
cuota. Control de integridad: la suma de matrículas de las vistas coincide
exactamente con el crudo vigente (79.100 = 79.100).

Hallazgo operativo inmediato: **36 cursos activos sin un solo estudiante**.

---

## Modelo de datos

**Dimensiones** — `dim_periodo`, `dim_curso`, `dim_usuario`, `dim_cuenta`
**Hechos** — `fact_matricula`
**Informes** — `rpt_matriculas`, `rpt_cursos_resumen`, `rpt_cursos_sin_docente`,
`rpt_carga_docente`

Reglas institucionales codificadas en `views.sql`:

- El **nivel** (PREGRADO/POSGRADO) no es un campo de Canvas: se deduce del
  nombre del período.
- El **nombre del curso** es lo que sigue al último `/` del `long_name`.
- Una matrícula cuenta como vigente si su estado es `active` o `concluded`
  (`deleted` e `inactive` no).

Si alguna regla no coincide con el criterio del área, se corrige en `views.sql`
y se vuelve a aplicar; no hay que tocar Python.

---

## Consultas de ejemplo

```sql
-- Cursos publicados sin docente asignado
SELECT * FROM rpt_cursos_sin_docente;

-- Estudiantes por facultad
SELECT facultad, sum(estudiantes) AS total
FROM rpt_cursos_resumen
GROUP BY 1 ORDER BY 2 DESC;

-- Docentes con más de 5 cursos
SELECT docente, cursos_asignados
FROM rpt_carga_docente
WHERE cursos_asignados > 5;
```

---

## Conexión con Power BI

DuckDB expone un driver ODBC. Una vez instalado, en Power BI:
*Obtener datos > ODBC > DSN de DuckDB*, apuntando a
`data/warehouse/canvas.duckdb`, e importar las vistas `rpt_*`.

Alternativa sin ODBC: exportar las vistas a Parquet
(`COPY rpt_matriculas TO 'x.parquet'`) y leerlas desde Power BI, que soporta
Parquet nativamente.

---

## Notas operativas

- **Períodos vacíos**: un período futuro puede devolver `courses.csv` y
  `enrollments.csv` con 0 filas. El script lo marca como `<- vacía` en el
  resumen; no es un error.
- **Tablas partidas**: cuando una tabla es muy grande, Canvas la entrega como
  `enrollments_1.csv`, `_2.csv`… El cargador las une en una sola tabla.
- **Informes ya programados**: la instancia tiene un `provisioning_csv`
  automático diario (~01:00). Conviene revisarlo antes de programar cargas
  adicionales, para no duplicar trabajo.

---

## Pendiente

- Calificaciones: `provisioning_csv` no las trae. Vía REST
  (`courses/:id/students/submissions`) o el informe `ilumno_grade_export_csv`,
  ya disponible en la cuenta.
- Carga incremental: hoy cada corrida reemplaza las tablas `raw_*`. Para
  histórico entre períodos hace falta versionar por fecha de corte.
- Automatización del refresco (tarea programada de Windows o similar).
