# Conversación completa — 18 de agosto de 2026

Transcripción de la sesión en la que se exploró y construyó el warehouse de
Canvas. Se conserva el hilo real de preguntas y respuestas, porque el
razonamiento de *por qué* se decidió cada cosa vale tanto como el resultado.

Documentos hermanos:
- [bitacora-2026-08-18-warehouse.md](bitacora-2026-08-18-warehouse.md) — resumen ejecutivo
- [arquitectura-warehouse-explicada.md](../warehouse/arquitectura-warehouse.md) — los conceptos
- [warehouse.md](../warehouse/guia-operacion.md) — el manual de uso

---

## Parte 1 — La pregunta inicial

**Carlos:**

> Con frecuencia uso la reportería de Canvas LMS para descargar a través de la
> interfaz una serie de reportes con determinados campos. ¿Esta información es
> posible descargarla directamente de la API? Concretamente quisiera empezar a
> descargar informes de las principales tablas: cursos, matriculaciones,
> usuarios, calificaciones, cuentas, períodos, etc.
>
> El objetivo:
> 1. Construir una base de datos para tener mis propias consultas
>    personalizadas, enfocadas a reforzar mi conocimiento en SQL pero
>    especialmente a la generación de informes de manera más eficiente.
> 2. No depender más de la reportería manual que ofrece Canvas LMS.
> 3. Construir un flujo completo de ETL: extraer, transformar y cargar, por
>    ejemplo en Power BI.
> 4. Con base en esos informes, construir otros scripts para automatización.
>
> Canvas también ofrece una base de datos, aunque cuenta con un delay de 36 o
> más horas, además de que no tengo acceso a ella.

### Lo que se verificó antes de responder

En lugar de responder en abstracto, se probó contra la instancia real:

```
GET /api/v1/users/self          → GUZMAN TORRES CARLOS EDUARDO (id 149814)
GET /api/v1/accounts/1/reports  → 200 OK, ~20 informes disponibles
```

Entre esos informes apareció `provisioning_csv`, con estos parámetros:

```
users, accounts, terms, courses, sections, enrollments, groups,
group_categories, group_membership, xlist, user_observers, admins,
created_by_sis, include_deleted, enrollment_filter, enrollment_states
```

### El hallazgo que definió todo

**La reportería manual de la que quieres dejar de depender ES una API.**

El endpoint `accounts/:id/reports` es exactamente lo que la interfaz web
invoca cuando haces clic en *Cuenta > Configuración > Informes*. No había que
reimplementar los informes: había que **automatizar el botón**.

### Las dos vías de extracción

| | Reports API (`provisioning_csv`) | REST paginada |
|---|---|---|
| Volumen | Tablas completas en un ZIP | 1 request por página |
| Coste de cuota | ~7 puntos por informe | Miles de requests |
| Latencia | Minutos (asíncrono) | Inmediato |
| Uso | Carga masiva periódica | Deltas y datos puntuales |

Se usan **las dos**: Reports para el grueso, REST para lo que Reports no cubre
(submissions, calificaciones al día) y para escribir en Canvas.

### Sobre el delay de Canvas Data

El matiz importa: Canvas Data 2 tiene ese retraso de 24-36h **y además no
tienes acceso**. El pipeline por API no hereda ninguno de los dos problemas —
tú decides la frecuencia y ya tienes credenciales.

La contrapartida honesta: Canvas Data trae tablas históricas que la API no
expone bien (page views detallados, histórico de cambios de nota). Para
reportería operativa no hacen falta, pero conviene saber dónde está el límite.

---

## Parte 2 — Las dos decisiones de arquitectura

Se plantearon dos preguntas antes de escribir código.

### Motor de base de datos → **DuckDB local**

| Opción | Veredicto |
|---|---|
| **DuckDB** | Elegida. Un archivo, cero infraestructura, cero costo, SQL analítico moderno (window functions, CTEs, QUALIFY), conecta con Power BI por ODBC. |
| PostgreSQL | Descartada. Setup y posible costo innecesarios para un solo usuario. Migrable después si hace falta acceso concurrente. |
| SQLite | Descartada. Sin funciones analíticas avanzadas — justo lo que se quiere practicar. |

### Punto de partida → **Prueba de concepto end-to-end**

Validar la cadena completa (disparar → esperar → descargar → cargar →
consultar) antes de invertir en el diseño completo.

---

## Parte 3 — La construcción

### Lo que se escribió

```
canvas_toolkit/warehouse/
  reports.py     Cliente de la Reports API: lanzar → esperar → descargar
  loader.py      Carga de CSV a DuckDB, reúne tablas partidas en varios CSV
scripts/07_warehouse/
  00_extraer_provisioning.py   Script CLI del pipeline
  views.sql                    Capa de transformación (dim_/fact_/rpt_)
tests/test_warehouse.py        10 pruebas del módulo
```

El `canvas_toolkit/client.py` existente se reutiliza **sin cambios**: su
paginación estricta, el manejo de 429/403 y la contabilidad de cuota ya eran
exactamente lo que un extractor necesita. Esa era la capa difícil y ya estaba
escrita.

### Por qué ELT y no ETL

Decisión tomada por el objetivo #1 (reforzar SQL).

Si se transformara en pandas antes de guardar (ETL), la lógica de negocio
viviría en Python: repartida en funciones, difícil de auditar, y cada
corrección obligaría a **volver a descargar todo de Canvas**.

Al guardar crudo y transformar dentro de la base (ELT):

- Corregir un criterio es reescribir una vista y reaplicarla en segundos.
- El dato crudo queda disponible para auditar de dónde salió una cifra.
- Se escribe SQL de verdad, no cadenas de operaciones de pandas.

### Por qué todo entra como VARCHAR

Los IDs de Canvas y los SIS ID son **identificadores, no cantidades**. Si
DuckDB infiriera tipos, un SIS ID `000123` se cargaría como `123` y dejaría de
casar con el mismo código en otra tabla. El tipado se aplica en las vistas,
donde ya se sabe qué significa cada columna.

### El modelo de datos

- **Dimensiones** (describen cosas): `dim_periodo`, `dim_curso`,
  `dim_usuario`, `dim_cuenta`
- **Hechos** (registran eventos): `fact_matricula`
- **Informes** (listos para Power BI): `rpt_matriculas`, `rpt_cursos_resumen`,
  `rpt_cursos_sin_docente`, `rpt_carga_docente`

Reglas institucionales codificadas en `views.sql`:

- El nivel PREGRADO/POSGRADO no es un campo de Canvas: se deduce del nombre
  del período.
- El nombre real del curso es lo que sigue al último `/` del `long_name`.
- Una matrícula cuenta como vigente si su estado es `active` o `concluded`.

---

## Parte 4 — Resultado verificado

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

- **Tiempo:** ~18 min de generación asíncrona en Canvas + 8 s de carga local.
- **Coste:** ~7 puntos de cuota.
- **Integridad:** la suma de matrículas de las vistas coincide exactamente con
  el crudo vigente (79.100 = 79.100).
- **Tests:** 109 en verde.

Hallazgo operativo inmediato: **36 cursos activos sin un solo estudiante**.

---

## Parte 5 — Los cuatro problemas encontrados

Ninguno se descubrió leyendo documentación; todos salieron al ejecutar.

### 1. Logs duplicados (bug preexistente del toolkit)

`get_logger("canvas_toolkit.warehouse")` es hijo jerárquico de
`get_logger("canvas_toolkit")`. Sin cortar la propagación, cada mensaje se
emitía por los handlers del hijo **y** por los del padre.

Afectaba a cualquier script que usara dos loggers con nombres jerárquicos, no
solo al warehouse. Corregido con `logger.propagate = False`.

### 2. Falso positivo masivo en "cursos sin docente"

El provisioning devolvió 79.100 matrículas, **todas de estudiantes**: sin el
parámetro `enrollment_filter`, Canvas omite los docentes.

Un informe de "cursos sin docente" sobre esos datos habría marcado los 1.109
cursos de la institución como problema — un hallazgo que parece grave y es
falso.

Doble corrección:
- El script pide por defecto `TeacherEnrollment,StudentEnrollment,TaEnrollment`.
- La vista lleva `EXISTS (SELECT 1 FROM fact_matricula WHERE rol='teacher')`:
  si en la carga no hay ni un docente, devuelve 0 filas en vez de señalar a
  toda la institución.

### 3. Dos trampas de SQL en las vistas

- `count(*)` en un `LEFT JOIN` devuelve 1 para un curso sin matrículas (cuenta
  la fila del curso). Cambiado a `count(m.curso_id)`.
- `GROUP BY ALL` incluye en el agrupamiento cualquier columna que se añada
  después al SELECT, rompiendo la agregación en silencio. Reemplazado por
  listas explícitas.

### 4. Tabla faltante en la primera corrida

`views.sql` requería `raw_accounts` pero el script no la pedía. Además de
añadirla, `aplicar_vistas()` ahora valida las tablas requeridas *antes* de
ejecutar el SQL, para fallar con un mensaje útil en vez de un
`CatalogException` a media capa.

---

## Parte 6 — "¿Esto redimensiona el proyecto?"

**Carlos:**

> Espera, antes de continuar quiero tener claridad de lo que estamos haciendo.
> ¿Estamos haciendo un pipeline? ¿Un data warehouse? ¿Qué es eso? Quiero tener
> claridad de la infraestructura o arquitectura. ¿Esto redimensiona el
> proyecto actual?

### Pipeline y warehouse: las dos cosas

No son alternativas.

- El **data warehouse** es el destino — la base donde queda la información.
  Un **sustantivo**: un lugar que persiste.
- El **pipeline** es el camino — el proceso que la trae desde Canvas.
  Un **verbo**: algo que ocurre cada vez que se ejecuta.

Detalle notable: el repositorio ya se llamaba `00_data_pipeline`. El nombre
venía describiendo una intención antes de que existiera la infraestructura que
lo justifica.

### Por qué un warehouse y no consultar Canvas directamente

Canvas tiene una base **operativa**: optimizada para que un estudiante entre a
su curso rápido. No para preguntarle cuántos cursos no tienen docente.

Un warehouse es esa misma información **reorganizada para analizar**.

### Las cuatro capas

```
CAPA 1 · EXTRAER      Traer datos de Canvas (Reports API + REST)
                      canvas_toolkit/warehouse/reports.py
        ↓  CSV crudos en disco
CAPA 2 · CARGAR       Meterlos en DuckDB SIN tocarlos (tablas raw_*)
                      canvas_toolkit/warehouse/loader.py
        ↓  tablas raw_*
CAPA 3 · TRANSFORMAR  Las reglas del negocio, en SQL
                      scripts/07_warehouse/views.sql
        ↓  vistas consultables
CAPA 4 · SERVIR       Power BI · consultas SQL · scripts de automatización
```

### La respuesta: sí, por ampliación, no por reescritura

| Componente | Estado |
|---|---|
| `canvas_toolkit/client.py` | Sin cambios — se reutiliza tal cual |
| `canvas_toolkit/warehouse/` | Nuevo |
| `scripts/07_warehouse/` | Nuevo |
| Los ~30 scripts existentes | Sin cambios — ninguno se tocó |
| `logging_setup.py` | Corregido (bug preexistente, una línea) |

El proyecto pasa de ser una *colección de automatizaciones* a una *plataforma
de datos* con dos caras: una que lee y consolida, otra que escribe y
automatiza.

### El cambio conceptual pendiente de aprovechar

Hoy los scripts le preguntan a Canvas **para decidir**: buscar el curso,
verificar que existe, resolver un SIS ID. Se contaron **11 scripts** que
listan cursos por período antes de hacer su trabajo real.

```
HOY — ampliar fechas de un período     CON WAREHOUSE — el mismo trabajo
1. Listar cursos por API,              1. Un SELECT devuelve los cursos
   página por página                      que aplican
2. Por cada curso, pedir actividades    2. La API se usa solo para escribir
3. Filtrar en memoria
4. Escribir los cambios                → Milisegundos en decidir.
                                          La cuota se gasta solo donde
→ Miles de requests. Minutos.             hay que modificar algo.
  Cuota gastada en solo mirar.
```

### El costo honesto

- **Un archivo SQL vivo.** `views.sql` es ahora donde se discuten los
  criterios institucionales. Ventaja (están en un sitio legible), pero hay que
  mantenerlo.
- **Una decisión de frescura.** El warehouse es una foto del momento de la
  carga. Hay que decidir cada cuánto se refresca y qué consultas exigen ir a
  la API en vivo.
- **Datos personales en local.** Nombres, correos y documentos de 256 mil
  personas. Ya excluidos de git; si algún día se mueve a la nube, es una
  decisión institucional, no técnica.

---

## Parte 7 — Seguridad de datos

La base contiene datos personales de 256 mil personas. Se añadió al
`.gitignore` y se verificó con `git check-ignore`:

```
*.duckdb
*.duckdb.wal
data/warehouse/
data/07_warehouse/
```

---

## Cómo se usa

```bash
# Un período
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328

# Varios períodos
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328 --term 1325

# Recargar desde CSV ya descargados (no llama a Canvas, no gasta cuota)
python scripts/07_warehouse/00_extraer_provisioning.py --solo-cargar
```

`--solo-cargar` es el modo de trabajo mientras se itera sobre `views.sql`:
recarga en segundos y sin consumir cuota.

Consultas de ejemplo:

```sql
-- Estudiantes por facultad
SELECT facultad, sum(estudiantes) AS total
FROM rpt_cursos_resumen
GROUP BY 1 ORDER BY 2 DESC;

-- Cursos publicados sin docente asignado
SELECT * FROM rpt_cursos_sin_docente;

-- Docentes con más de 5 cursos
SELECT docente, cursos_asignados
FROM rpt_carga_docente
WHERE cursos_asignados > 5;
```

---

## Estado del repositorio al cerrar la sesión

**Commit `a614449`** — `feat(warehouse): pipeline ELT de Canvas a DuckDB`
(13 archivos, 1.503 líneas), subido a `origin/main`.

Tres notas de la sincronización:

1. **No se incluyeron los cambios de `00_historial_usuario.py`.** Estaban
   modificados antes de la sesión (268 líneas: historial por períodos,
   comparativo, aviso de purga de page views). Trabajo propio y ajeno al
   warehouse; sigue en el working tree, pendiente de su propio commit.

2. **Había tres commits en el remoto** hechos desde el otro PC (script de
   subgrupos, ~2.361 líneas). El push inicial fue rechazado; se integró con
   rebase para mantener el historial lineal. Sin conflictos: tocan archivos
   distintos.

3. **Un test falla, y es preexistente.**
   `test_subgrupos.py::test_el_archivo_del_repo_es_valido` busca
   `data/00_asignaturas/asignaturas_subgrupos.csv`, que el `.gitignore`
   excluye con la regla `*.csv`. El archivo existe en el otro PC pero nunca
   llegó al repo, así que el test pasa allá y falla acá.

   Decisión pendiente: o versionar ese CSV con una excepción
   (`!data/00_asignaturas/*.csv`), o hacer que el test se salte cuando el
   archivo no está.

---

## Para retomar mañana

- [ ] **Calificaciones.** No vienen en `provisioning_csv`. Dos vías: REST
      (`courses/:id/students/submissions`) o el informe
      `ilumno_grade_export_csv`, ya disponible en la cuenta.
- [ ] **Conexión con Power BI.** Vía ODBC de DuckDB, o exportando las vistas
      `rpt_*` a Parquet (que Power BI lee nativamente).
- [ ] **Carga incremental.** Hoy cada corrida reemplaza las tablas `raw_*`.
      Para conservar histórico entre períodos hay que versionar por fecha de
      corte.
- [ ] **Automatización del refresco.** Tarea programada de Windows o similar.
      Nota: la instancia ya ejecuta un `provisioning_csv` automático diario
      (~01:00); conviene revisarlo antes de programar cargas adicionales.
- [ ] **Migrar scripts a consultar el warehouse**, empezando por los 11 que
      listan cursos por período.
- [ ] **Decidir sobre el CSV de asignaturas** (ver nota 3 arriba).

### Primer paso sugerido

Antes de escribir código nuevo, correr el pipeline para ver el estado actual:

```bash
python scripts/07_warehouse/00_extraer_provisioning.py --term 1328
```

Y explorar las vistas con SQL. Familiarizarse con el modelo hace que las
decisiones sobre calificaciones e incrementales se tomen solas.
