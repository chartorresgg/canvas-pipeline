# Anatomía del Data Pipeline

Qué se está construyendo sobre el proyecto actual, con qué vocabulario se
nombra cada parte y qué cambia para los scripts que ya existen.

---

## 1. La respuesta corta

Estás construyendo **las dos cosas**, y no son alternativas: son partes
distintas de un mismo sistema.

El **data warehouse** es el destino — la base donde queda la información.
El **pipeline** es el camino — el proceso que la trae desde Canvas y la deja
ahí. Uno es un lugar, el otro es un movimiento.

> El repositorio ya se llamaba `00_data_pipeline`. El nombre venía
> describiendo una intención antes de que existiera la infraestructura que lo
> justifica. Lo construido ahora es la pieza que faltaba para que el nombre
> sea literal.

---

## 2. El vocabulario, sin humo

**Pipeline** *(tubería)*
El proceso automatizado que mueve datos de un sitio a otro, aplicando pasos en
orden. El pipeline aquí es el script que llama a Canvas, espera el informe, lo
descarga y lo carga. Es un **verbo**: algo que ocurre cada vez que se ejecuta.

**Data warehouse** *(almacén de datos)*
Una base de datos pensada para *consultar y analizar*, no para operar. Canvas
tiene una base operativa: está optimizada para que un estudiante entre a su
curso, no para preguntarle cuántos cursos no tienen docente. El warehouse es
una copia reorganizada para responder justamente ese tipo de pregunta. Es un
**sustantivo**: un lugar que persiste.

**ETL / ELT** *(Extract, Transform, Load — en dos órdenes posibles)*
Las tres operaciones de todo pipeline: extraer, transformar, cargar. Lo que
cambia es el orden. En **ETL** se transforma antes de guardar. En **ELT** se
guarda crudo y se transforma después, dentro de la base, con SQL. Aquí se
eligió ELT (ver sección 5).

**Modelo dimensional** *(tablas de hechos y de dimensiones)*
Una forma de organizar el warehouse. Las **dimensiones** describen cosas: un
curso, un usuario, un período. Los **hechos** registran eventos que conectan
dimensiones: una matrícula conecta un usuario con un curso. De ahí los
prefijos `dim_` y `fact_` en las vistas.

---

## 3. Las cuatro capas

```
┌─ CAPA 1 · EXTRAER ─────────────────────────────────────────┐
│  Traer los datos desde Canvas. Dos vías según el volumen:  │
│  Reports API (ZIP masivo) y REST API (puntual y fresco).   │
│  canvas_warehouse/extract.py                               │
└────────────────────────────────────────────────────────────┘
                    ↓  CSV crudos en disco
┌─ CAPA 2 · CARGAR ──────────────────────────────────────────┐
│  Meter esos CSV en DuckDB SIN tocarlos, en tablas raw_*.   │
│  Todo entra como texto a propósito: un SIS ID 000123       │
│  leído como número se volvería 123 y dejaría de cruzar.    │
│  canvas_warehouse/load.py → data/warehouse/                │
└────────────────────────────────────────────────────────────┘
                    ↓  tablas raw_*
┌─ CAPA 3 · TRANSFORMAR ─────────────────────────────────────┐
│  Las reglas del negocio, en SQL: qué es matrícula vigente, │
│  cómo se deduce pregrado/posgrado, dónde empieza el nombre │
│  real de un curso. Produce dim_, fact_ y rpt_.             │
│  canvas_warehouse/sql/views.sql                            │
└────────────────────────────────────────────────────────────┘
                    ↓  vistas consultables
┌─ CAPA 4 · SERVIR ──────────────────────────────────────────┐
│  Power BI por ODBC · consultas SQL directas · scripts de   │
│  automatización que dejan de preguntarle a Canvas.         │
└────────────────────────────────────────────────────────────┘
```

---

## 4. Cómo se conecta con lo que ya existía

**Se añade una capa, no se reescribe nada.**

| Componente | Estado | Qué pasó con él |
|---|---|---|
| `canvas_toolkit/client.py` | Sin cambios | El warehouse lo *reutiliza* tal cual. Su paginación estricta, el manejo de 429/403 y la contabilidad de cuota son justo lo que un extractor necesita. |
| `canvas_warehouse/` | Nuevo | Paquete propio: cliente de la Reports API, cargador a DuckDB, la capa de vistas (`sql/`) y los comandos (`python -m canvas_warehouse`). Se apoya en el client existente. |
| Los 30 scripts existentes | Sin cambios | Ninguno se tocó. Siguen funcionando igual contra la API. |
| `logging_setup.py` | Corregido | Se destapó un bug latente: los logs salían duplicados por propagación jerárquica. Una línea. |

### El único cambio conceptual

Hoy los scripts le preguntan a Canvas *para decidir*: buscar el curso,
verificar que existe, resolver un SIS ID. **Once de ellos** listan cursos por
período antes de hacer su trabajo real.

Con el warehouse, esas preguntas se le hacen a la base local, y la API queda
para lo que solo ella puede hacer: **escribir**.

```
HOY — ampliar fechas de un período        CON WAREHOUSE — el mismo trabajo
1. Listar cursos del período por API      1. Un SELECT devuelve los cursos
   página por página                         que aplican
2. Por cada curso, pedir actividades      2. La API se usa solo para escribir
3. Filtrar en memoria
4. Escribir los cambios                   → Milisegundos en decidir. La cuota
                                            se gasta solo donde hay que
→ Miles de requests. Minutos de espera.     modificar algo.
  Cuota consumida en solo mirar.
```

---

## 5. Por qué ELT y no ETL

Fue una decisión deliberada, tomada por el objetivo de reforzar SQL.

Si se transformara en pandas antes de guardar (ETL), la lógica de negocio
viviría en Python: repartida en funciones, difícil de auditar, y cada
corrección obligaría a **volver a descargar todo de Canvas**.

Al guardar crudo y transformar dentro de la base (ELT), esa lógica vive en un
archivo SQL que se lee de arriba abajo. Corregir un criterio es reescribir una
vista y reaplicarla en segundos, sin tocar Canvas. Y el dato crudo queda
siempre disponible para auditar de dónde salió una cifra.

**El beneficio secundario es el que más importa aquí:** se escribe SQL de
verdad — joins, agregaciones, funciones de ventana — en lugar de encadenar
operaciones de pandas. La práctica ocurre sola, como parte del trabajo.

---

## 6. Lo que ya está verificado

No es un diseño en papel. Cifras de una ejecución real contra el período 1328
(segundo semestre 2026, pregrado), el 18 de agosto de 2026:

| Métrica | Valor |
|---|---|
| Usuarios | 256.552 |
| Matrículas | 79.100 |
| Cursos | 1.109 |
| Coste en cuota | ~7 puntos |
| Tests en verde | 109 |

El control de integridad cuadra exacto: la suma de matrículas de las vistas
coincide con el crudo vigente, 79.100 contra 79.100.

Ese coste de **7 puntos de cuota** es el argumento central a favor de la
Reports API. Reconstruir las mismas tablas paginando por REST habría costado
decenas de miles de peticiones. La contrapartida honesta: Canvas tardó unos 18
minutos en generar el informe, porque es asíncrono. De ahí la división de
trabajo — Reports para el grueso, REST para lo puntual y lo fresco.

---

## 7. ¿Redimensiona el proyecto?

**Sí, pero por ampliación, no por reescritura.** La distinción importa.

El proyecto pasa de ser una *colección de automatizaciones* — treinta scripts
que hacen tareas contra la API — a ser una *plataforma de datos* con dos
caras: una que lee y consolida, otra que escribe y automatiza. Los scripts
existentes no cambian; ganan una fuente de consulta que antes no tenían.

El costo real de mantenimiento que añade es concreto y acotado:

- **Un archivo SQL vivo.** `views.sql` es ahora donde se discuten los
  criterios institucionales. Es una ventaja — están en un solo sitio legible —
  pero hay que mantenerlo.
- **Una decisión de frescura.** El warehouse es una foto del momento en que se
  cargó. Hay que decidir cada cuánto se refresca y qué consultas exigen ir a
  la API en vivo.
- **Datos personales en local.** La base contiene nombres, correos y
  documentos de 256 mil personas. Ya está excluida de git; si algún día se
  mueve a la nube, esa es una decisión institucional, no técnica.

A cambio, los cuatro objetivos planteados quedan cubiertos por una sola pieza
de infraestructura en lugar de cuatro esfuerzos separados.

---

Cómo se ejecuta y se consulta: [guia-operacion.md](guia-operacion.md). Qué
tablas y vistas hay y qué reglas institucionales aplican:
[modelo-de-datos.md](modelo-de-datos.md), cuya definición ejecutable es
[`canvas_warehouse/sql/views.sql`](../../canvas_warehouse/sql/views.sql).
