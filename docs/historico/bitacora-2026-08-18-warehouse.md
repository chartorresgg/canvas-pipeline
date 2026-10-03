# Bitácora — 18 de agosto de 2026

Sesión de exploración y construcción del warehouse de Canvas.
Registro de qué se preguntó, qué se verificó, qué se decidió y qué quedó
pendiente.

---

## El punto de partida

La pregunta original: *¿se puede descargar por API la misma información que
hoy se baja a mano desde la reportería de Canvas?* Con cuatro objetivos
declarados:

1. Base de datos propia para consultas personalizadas y práctica de SQL.
2. Dejar de depender de la reportería manual de Canvas.
3. Construir un flujo ETL completo, con Power BI como destino.
4. Apoyar la construcción de nuevos scripts de automatización.

Restricción conocida: Canvas Data (la base que ofrece Instructure) tiene un
retraso de 36+ horas y, además, no hay acceso a ella.

---

## El hallazgo que definió la arquitectura

La reportería manual **ya es una API**. El endpoint `accounts/:id/reports` es
exactamente lo que la interfaz web invoca cuando se hace clic en
*Cuenta > Configuración > Informes*.

Se verificó en vivo contra la instancia: el token tiene permisos de admin y
devuelve ~20 informes disponibles, entre ellos `provisioning_csv`, que entrega
en un solo ZIP las tablas users, accounts, terms, courses, sections,
enrollments, admins, groups y xlist.

Conclusión: no había que reimplementar los informes. Había que **automatizar
el botón**.

### Las dos vías de extracción

| | Reports API (`provisioning_csv`) | REST paginada |
|---|---|---|
| Volumen | Tablas completas en un ZIP | 1 request por página |
| Coste de cuota | ~7 puntos por informe | Miles de requests |
| Latencia | Minutos (asíncrono) | Inmediato |
| Uso | Carga masiva periódica | Deltas y datos puntuales |

El pipeline usa **las dos**: Reports para el grueso, REST para lo que Reports
no cubre (submissions, calificaciones al día) y para escribir en Canvas.

---

## Decisiones tomadas

**Motor: DuckDB local.** Un archivo en `data/warehouse/canvas.duckdb`, sin
servidor ni costo. Se descartó PostgreSQL (setup innecesario para un solo
usuario) y SQLite (sin SQL analítico moderno, que es justo lo que se quiere
practicar). Migrable a Postgres más adelante si hiciera falta acceso
concurrente.

**ELT, no ETL.** Los CSV entran crudos a tablas `raw_*` y las reglas de
negocio viven en `views.sql`. Razones:

- Corregir un criterio es reescribir SQL y reaplicar en segundos, sin volver a
  descargar de Canvas.
- El dato crudo queda siempre disponible para auditar de dónde salió una cifra.
- Se escribe SQL de verdad (joins, agregaciones, ventanas) en vez de encadenar
  operaciones de pandas — que era el objetivo #1.

**Todo entra como VARCHAR.** Los IDs de Canvas y los SIS ID son
identificadores, no cantidades. Si DuckDB infiriera tipos, un SIS ID `000123`
se cargaría como `123` y dejaría de casar con el mismo código en otra tabla.
El tipado se aplica en las vistas, donde ya se sabe qué significa cada columna.

---

## Lo que se construyó

```
canvas_toolkit/warehouse/
  reports.py     Cliente de la Reports API: lanzar → esperar → descargar
  loader.py      Carga de CSV a DuckDB, con detección de tablas partidas
scripts/07_warehouse/
  00_extraer_provisioning.py   Script CLI del pipeline
  views.sql                    Capa de transformación (dim_/fact_/rpt_)
tests/test_warehouse.py        10 pruebas del módulo nuevo
docs/warehouse.md              Documentación operativa
docs/arquitectura-warehouse-explicada.md   Explicación conceptual
```

El `canvas_toolkit/client.py` existente se reutiliza sin cambios: su
paginación estricta, el manejo de 429/403 y la contabilidad de cuota ya eran
lo que un extractor necesita.

### Modelo de datos

- **Dimensiones**: `dim_periodo`, `dim_curso`, `dim_usuario`, `dim_cuenta`
- **Hechos**: `fact_matricula`
- **Informes**: `rpt_matriculas`, `rpt_cursos_resumen`,
  `rpt_cursos_sin_docente`, `rpt_carga_docente`

Reglas institucionales codificadas en `views.sql`:

- El nivel PREGRADO/POSGRADO no es un campo de Canvas: se deduce del nombre
  del período.
- El nombre real del curso es lo que sigue al último `/` del `long_name`.
- Una matrícula cuenta como vigente si su estado es `active` o `concluded`.

---

## Resultado verificado

Ejecución real contra el período 1328 (segundo semestre 2026, pregrado):

| Tabla | Filas |
|---|---|
| `raw_users` | 256.552 |
| `raw_enrollments` | 79.100 |
| `raw_courses` | 1.109 |
| `raw_sections` | 1.109 |
| `raw_terms` | 1.085 |
| `raw_admins` | 68 |
| `raw_accounts` | 45 |

- Tiempo: ~18 min de generación asíncrona en Canvas + 8 s de carga local.
- Coste: ~7 puntos de cuota.
- Control de integridad: la suma de matrículas de las vistas coincide
  exactamente con el crudo vigente (79.100 = 79.100).
- Suite completa: 109 tests en verde.

Hallazgo operativo inmediato: **36 cursos activos sin un solo estudiante**.

---

## Problemas encontrados y corregidos

**1. Logs duplicados (bug preexistente del toolkit).**
`get_logger("canvas_toolkit.warehouse")` es hijo jerárquico de
`get_logger("canvas_toolkit")`: sin cortar la propagación, cada mensaje se
emitía por los handlers del hijo *y* por los del padre. Corregido con
`logger.propagate = False` en `logging_setup.py`. Afectaba a cualquier script
que usara dos loggers con nombres jerárquicos, no solo al warehouse.

**2. Falso positivo masivo en "cursos sin docente".**
El provisioning devolvió 79.100 matrículas, **todas de estudiantes**: sin el
parámetro `enrollment_filter`, Canvas omite los docentes. Un informe de
"cursos sin docente" sobre esos datos habría marcado los 1.109 cursos de la
institución como problema.

Doble corrección: el script pide por defecto
`TeacherEnrollment,StudentEnrollment,TaEnrollment` (flag `--roles`), y la
vista `rpt_cursos_sin_docente` lleva un
`EXISTS (SELECT 1 FROM fact_matricula WHERE rol='teacher')` — si en la carga
no hay ni un docente, devuelve 0 filas en vez de señalar toda la institución.

**3. Dos trampas de SQL en las vistas.**
- `count(*)` en un `LEFT JOIN` devuelve 1 para un curso sin matrículas (cuenta
  la fila del curso). Cambiado a `count(m.curso_id)`.
- `GROUP BY ALL` incluye en el agrupamiento cualquier columna que se añada
  después al SELECT, rompiendo la agregación en silencio. Reemplazado por
  listas explícitas.

**4. Tabla faltante en la primera corrida.**
`views.sql` requería `raw_accounts` pero el script no la pedía. Además de
añadirla, `aplicar_vistas()` ahora valida las tablas requeridas *antes* de
ejecutar el SQL, para fallar con un mensaje útil en vez de un
`CatalogException` a media capa.

---

## Seguridad de datos

La base contiene nombres, correos y documentos de identidad de 256 mil
personas. Se añadieron al `.gitignore` y se verificó con `git check-ignore`:

```
*.duckdb
*.duckdb.wal
data/warehouse/
data/07_warehouse/
```

Si en algún momento la base se moviera a un servicio en la nube, eso deja de
ser una decisión técnica y pasa a ser una decisión institucional sobre
tratamiento de datos personales.

---

## Cómo se usa

```bash
# Un período
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328

# Varios períodos
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328 --term 1325

# Recargar desde los CSV ya descargados (no llama a Canvas, no gasta cuota)
python scripts/07_warehouse/00_extraer_provisioning.py --solo-cargar
```

`--solo-cargar` es el modo de trabajo mientras se itera sobre `views.sql`.

Consulta de ejemplo:

```sql
SELECT facultad, sum(estudiantes) AS total
FROM rpt_cursos_resumen
GROUP BY 1
ORDER BY 2 DESC;
```

---

## Impacto sobre el proyecto

El proyecto pasa de ser una *colección de automatizaciones* a una *plataforma
de datos* con dos caras: una que lee y consolida, otra que escribe y
automatiza. **Por ampliación, no por reescritura**: ninguno de los ~30 scripts
existentes se modificó.

El cambio conceptual pendiente de aprovechar: **11 scripts** listan hoy cursos
por período contra la API solo *para decidir* qué hacer. Con el warehouse esa
consulta sale de SQL en milisegundos y la API queda para lo único que solo
ella puede hacer: escribir.

Costo de mantenimiento que añade:

- Un archivo SQL vivo (`views.sql`) donde se discuten los criterios
  institucionales.
- Una decisión de frescura: cada cuánto se refresca y qué consultas exigen ir
  a la API en vivo.
- Datos personales en local, ya excluidos de git.

---

## Pendientes

- [ ] **Calificaciones.** No vienen en `provisioning_csv`. Dos vías: REST
      (`courses/:id/students/submissions`) o el informe
      `ilumno_grade_export_csv`, que ya está disponible en la cuenta.
- [ ] **Conexión con Power BI.** Vía ODBC de DuckDB, o exportando las vistas
      `rpt_*` a Parquet (que Power BI lee nativamente).
- [ ] **Carga incremental.** Hoy cada corrida reemplaza las tablas `raw_*`.
      Para conservar histórico entre períodos hay que versionar por fecha de
      corte.
- [ ] **Automatización del refresco.** Tarea programada de Windows o similar.
      Nota: la instancia ya ejecuta un `provisioning_csv` automático diario
      (~01:00); conviene revisarlo antes de programar cargas adicionales.
- [ ] **Migrar scripts a consultar el warehouse.** Empezando por los 11 que
      listan cursos por período.

---

## Referencias

- [warehouse.md](../warehouse/guia-operacion.md) — documentación operativa
- [arquitectura-warehouse-explicada.md](../warehouse/arquitectura-warehouse.md) —
  explicación conceptual: qué es un pipeline, qué es un warehouse, las cuatro
  capas
- `scripts/07_warehouse/views.sql` — modelo de datos y reglas institucionales
