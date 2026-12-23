# Ficha técnica — Plataforma de datos y automatización sobre Canvas LMS

Documento autocontenido para lectores externos al repositorio: describe la
arquitectura, el stack y la justificación de cada decisión. No requiere leer
el resto de `docs/` para entenderse; las referencias del final amplían cada
punto.

| | |
|---|---|
| Repositorio | `canvas-pipeline` en GitHub (carpeta local `00_data_pipeline`) |
| Autor | Carlos Eduardo Guzmán Torres |
| Contexto | Politécnico Grancolombiano — administración de Canvas LMS |
| Inicio | Junio de 2025 |
| Última revisión de esta ficha | 3 de octubre de 2026 |
| Estado | Automatización en producción; warehouse operativo en local |

---

## 1. Resumen en cinco líneas

1. Canvas LMS sirve para *operar* la docencia, no para *analizarla* ni para
   *automatizarla a escala*. Cada pregunta institucional exigía descargar y
   cruzar informes a mano.
2. El proyecto resuelve eso con dos caras sobre una librería común:
   **automatización** (scripts que escriben en Canvas) y **datos** (un
   warehouse que consolida Canvas para consultarlo con SQL).
3. El warehouse es un pipeline **ELT** sobre **DuckDB**: extrae con la Reports
   API de Canvas, carga en crudo y transforma con SQL en un modelo dimensional.
4. Dos cargas reales verificadas (agosto y octubre de 2026), con un control de
   integridad que cuadra exacto entre el dato crudo y los informes. Ese control
   es el que destapó un error de modelo, corregido con su prueba.
5. Lo que falta no es arquitectura sino operación: CI/CD, ejecución
   programada, más pruebas de calidad de datos y observabilidad.

---

## 2. Arquitectura general

Arquitectura por capas con un núcleo compartido. Las dependencias apuntan
siempre hacia abajo: un script o el warehouse usan la librería; la librería
nunca importa a ninguno de los dos.

```
┌───────────────────────────────────────────────────────────┐
│ PRESENTACIÓN    CLI · Excel · .exe (PyInstaller) · Power BI │
├───────────────────────────────────────────────────────────┤
│ APLICACIÓN      24 scripts por dominio de negocio          │
│                 (cursos, usuarios, actividades, notas)     │
│                 canvas_warehouse: pipeline de datos        │
├───────────────────────────────────────────────────────────┤
│ DOMINIO         Reglas institucionales                     │
│                 views.sql · terms.py · asignaturas.py      │
├───────────────────────────────────────────────────────────┤
│ INFRAESTRUCTURA canvas_toolkit (librería propia)           │
│                 client · config · io · logging · cache     │
├───────────────────────────────────────────────────────────┤
│ DATOS           Canvas REST API · Reports API · DuckDB ·   │
│                 CSV / Excel                                │
└───────────────────────────────────────────────────────────┘
```

| Paquete | Qué es | Depende de |
|---|---|---|
| `canvas_toolkit/` | Librería: cliente HTTP de Canvas, configuración, logging, E/S | — |
| `scripts/` | Automatización operativa, una carpeta por dominio | `canvas_toolkit` |
| `canvas_warehouse/` | Pipeline de datos: extracción, carga, SQL y comandos (`python -m canvas_warehouse`) | `canvas_toolkit` |

Las dos caras tienen riesgos distintos y por eso exigen prácticas distintas:

| Cara | Qué hace | Disciplina | Si falla |
|---|---|---|---|
| Lectura | Extrae, consolida, informa | Ingeniería de datos | Una cifra equivocada |
| Escritura | Crea cursos, matricula, modifica fechas | Ingeniería de software | Daño real en producción |

Todo script que escribe en Canvas tiene `dry-run`, validación previa,
confirmación explícita y reporte de resultado por fila.

---

## 3. El warehouse

Patrón **Medallion** (bronce → plata → oro) implementado como ELT.

```mermaid
graph LR
    R[Canvas Reports API<br/>provisioning_csv] -->|ZIP de CSV| CSV[(CSV crudos<br/>data/warehouse/raw/)]
    CSV -->|load.py<br/>todo VARCHAR| RAW[(DuckDB<br/>raw_* · bronce)]
    RAW -->|views.sql| DF[dim_* / fact_*<br/>plata]
    DF --> RPT[rpt_*<br/>oro]
    RPT --> PBI[Power BI]
    RPT --> SQL[Consultas SQL]
    RPT --> SCR[Scripts de automatización]
```

| Capa | Qué hace | Implementación |
|---|---|---|
| 1. Extraer | Dispara el informe en Canvas, espera a que se genere y descarga el ZIP | `canvas_warehouse/extract.py` |
| 2. Cargar | Copia cada CSV a una tabla `raw_*` sin transformar | `canvas_warehouse/load.py` |
| 3. Transformar | Tipado y reglas de negocio como vistas SQL | `canvas_warehouse/sql/views.sql` |
| 4. Servir | Consumo por SQL, Power BI y scripts | Vistas `rpt_*` |

Punto de entrada: `python -m canvas_warehouse provisioning` (`--term <id>`
para un período, sin `--term` para toda la cuenta, `--solo-cargar` para
recargar desde disco sin llamar a Canvas).

Solo las `raw_*` guardan datos. Las demás capas son **vistas**: consultas
guardadas que se recalculan al leerlas, así que corregir una regla de negocio
no exige recargar nada.

### Garantías de la carga

| Garantía | Cómo | Qué evita |
|---|---|---|
| Todo o nada | Validación de tablas antes de abrir la base, y la carga entera en una transacción | Una base a medias, con tablas nuevas y viejas mezcladas |
| Claves únicas | Tras aplicar las vistas se comprueba que ninguna dimensión repita su clave; si alguna la repite, se revierte | Informes que cuentan filas de más |
| Sin duplicar tablas globales | Usuarios, períodos y cuentas llegan completos en cada descarga; al combinar varias se toman de una sola | Personas y matrículas repetidas |
| Identificadores intactos | Todo entra como texto; el tipado se aplica en las vistas | Que un SIS ID `000123` se vuelva `123` y deje de cruzar |

### Modelo de datos

| Tipo | Objetos | Una fila es… |
|---|---|---|
| Bronce | `raw_users`, `raw_courses`, `raw_enrollments`, `raw_sections`, `raw_terms`, `raw_accounts`, `raw_admins` | Lo que trae el CSV de Canvas |
| Dimensiones | `dim_periodo`, `dim_curso`, `dim_usuario`, `dim_login`, `dim_cuenta` | Un período, un curso, una persona, un login, una subcuenta |
| Hechos | `fact_matricula` | Una matrícula: usuario × curso × sección × rol |
| Informes | `rpt_matriculas`, `rpt_cursos_resumen`, `rpt_cursos_sin_docente`, `rpt_carga_docente` | Tablas anchas listas para consumo |

Un segundo dominio, el **catálogo del Sistema de Evaluación** (14 vistas en
`canvas_warehouse/sql/sistema_evaluacion.sql`), modela los lineamientos
oficiales de evaluación transcritos de PDF a CSV versionados. Está diseñado y
probado, pero aún no se carga en la base principal.

### Reglas de negocio codificadas en SQL

- El **nivel** (pregrado/posgrado) no existe como campo en Canvas: se deduce
  del nombre del período.
- El **nombre real del curso** es lo que sigue al último `/` del nombre largo.
- **Matrícula vigente** = estado `active` o `concluded`.
- **Una fila por persona:** Canvas entrega una fila por login. Si alguien
  tiene varios, `dim_usuario` elige el de PIDM numérico (el identificador de
  Banner), después el activo; la vista `dim_login` los conserva todos.
- `rpt_cursos_sin_docente` devuelve 0 filas si la carga no trae ningún
  docente, en vez de marcar toda la institución como falso positivo.

---

## 4. Stack y justificación

Cada herramienta se eligió frente a alternativas concretas. La columna
"Alternativa descartada" es tan importante como la elegida.

| Capa | Herramienta | Por qué esta | Alternativa descartada y motivo |
|---|---|---|---|
| Lenguaje | **Python 3.10+** (desarrollo en 3.13; con 3.15 no instala) | Ecosistema de datos (pandas, DuckDB) y de automatización en un solo lenguaje | — |
| Cliente HTTP | **`requests`** + cliente propio (`canvas_toolkit/client.py`) | El cliente propio resuelve lo que Canvas exige: paginación estricta, reintentos con backoff, manejo diferenciado de 429/403 y contabilidad de cuota | — |
| Extracción masiva | **Canvas Reports API** (`provisioning_csv`) | Tablas completas en un ZIP por pocos puntos de cuota | REST paginada: decenas de miles de peticiones para el mismo volumen |
| Extracción puntual | **Canvas REST API** | Dato inmediato y única vía para **escribir** | Reports: tarda minutos y no escribe |
| Histórico y eventos | **Canvas Data 2** (planificado) | Única fuente de histórico de cambios y eventos | En trámite de acceso institucional; no es necesario para el volumen, que ya cubre Reports |
| Motor analítico | **DuckDB** | Motor OLAP columnar embebido: un archivo, sin servidor, costo cero, consultas analíticas más rápidas que un OLTP a este tamaño, y transacciones que revierten también el DDL | PostgreSQL: OLTP, requiere administrar un servicio. BigQuery/Snowflake: costo y cuentas para un volumen que cabe en RAM |
| Patrón de pipeline | **ELT** | La lógica vive en SQL legible y auditable; corregir una regla es reaplicar una vista en segundos sin volver a descargar de Canvas; el crudo siempre queda para auditar | ETL en pandas: lógica dispersa en Python y cada corrección obliga a re-extraer |
| Tipado en bronce | **Todo VARCHAR** | Los IDs son identificadores, no cantidades: un SIS ID `000123` leído como número se vuelve `123` y deja de cruzar | Inferencia automática de tipos de DuckDB |
| Transformación | **SQL plano** (`views.sql`) | 10 modelos caben en un archivo que se lee de arriba abajo | dbt: compatible con DuckDB, pero añade ceremonia antes de que exista el dolor. Se adoptará al pasar de ~15 modelos o al necesitar cargas incrementales |
| Modelado | **Dimensional** (`dim_`/`fact_`/`rpt_`) | Estándar de warehouse; separa entidades de eventos y facilita Power BI | Tablas planas por informe: duplican lógica |
| Consumo BI | **Power BI** (planificado) | Consumo por usuarios no técnicos sobre las vistas `rpt_*` | — |
| Pruebas | **`unittest`**, ejecutable también con pytest | 900 pruebas automatizadas: código, warehouse de punta a punta sobre una base temporal y documentación (enlaces y catálogo) | — |
| Empaquetado | **`pyproject.toml`** + **PyInstaller** | Librería instalable y `.exe` para usuarios que no programan | — |
| Versionado | **Git + GitHub** | Ramas por cambio, integradas por pull request con la CLI `gh` | Commits directos a `main`: sin revisión ni historia del porqué |
| Documentación | **Markdown + Mermaid**, *docs-as-code* | Diagramas como texto, versionados con el código y validados por pruebas | Herramientas de diagramas binarias: no se versionan |

### Cuándo dejar DuckDB

La decisión tiene disparadores de salida explícitos. Se migra (a PostgreSQL
gestionado o Fabric) solo cuando aparezca uno:

1. Varias personas necesitan escribir a la vez (DuckDB es de un solo escritor).
2. Power BI Service debe refrescar desde la nube.
3. Se exige auditoría de accesos por usuario sobre los datos personales.
4. Los datos superan la RAM con holgura (lejano: la tabla mayor tiene ~260 mil filas).

La migración es barata por diseño: las `raw_*` se recargan desde los CSV y
`views.sql` es SQL casi estándar.

---

## 5. Evidencia verificada

Dos ejecuciones reales:

| Métrica | Período 1328 · 18-ago-2026 | Período 1330 · 3-oct-2026 |
|---|---|---|
| Usuarios (toda la cuenta) | 256.552 | 259.515 logins = 259.510 personas |
| Cursos del período | 1.109 | 81 |
| Matrículas del período | 79.100 (solo estudiantes¹) | 3.179 (estudiantes, docentes y monitores) |
| Generación en Canvas | ~18 min | ~12 min |
| Costo en cuota de API | ~7 puntos | 1,9 puntos |
| Integridad: vigentes en crudo = filas en informes | 79.100 = 79.100 | 3.177 = 3.177² |
| Hallazgos | 36 cursos activos sin estudiantes | 6 cursos activos con estudiantes y sin docente; 22 sin estudiantes |

¹ La primera carga se pidió sin filtro de roles y Canvas devolvió solo
estudiantes. El filtro quedó como valor por defecto.

² En la primera verificación del 1330 el control dio 3.177 frente a 3.178.
La causa: Canvas entrega una fila por login, y un docente con dos logins se
contaba dos veces. Se corrigió en el modelo y la carga ahora rechaza
cualquier dimensión con claves repetidas.

**Del proyecto en conjunto** (diciembre de 2026): 25 scripts operativos más el
pipeline del warehouse, 900 pruebas automatizadas, más de 180 commits en 18
meses, un ejecutable (`MatriculacionDocentes.exe`) en uso por personal que no
programa y otros 11 construidos para la entrega del proyecto.

---

## 6. Prácticas de ingeniería

- **Cada error corregido llega con su prueba**, y se comprueba que la prueba
  falla al reintroducir el error (prueba de mutación): una prueba que nunca
  se ha visto fallar no demuestra nada. Así se cerraron cuatro errores del
  pipeline en octubre de 2026.
- **La documentación se prueba como el código:** una prueba falla si un
  enlace entre documentos está roto, y otra si un script no tiene ficha en el
  catálogo o una ficha apunta a un script que ya no existe.
- **Las decisiones quedan escritas con su porqué,** en los mensajes de commit
  y junto al SQL que las implementa.
- **Cambios por rama y pull request,** con un commit por unidad de trabajo y
  los movimientos de archivos separados de los cambios de lógica.

---

## 7. Estado: hecho y pendiente

| Capa | Herramienta | Estado |
|---|---|---|
| Extracción | Reports API + REST | Hecho |
| Almacenamiento | DuckDB | Hecho |
| Transformación | `views.sql` | Hecho |
| Pruebas de código y documentación | `unittest` / pytest | Hecho |
| Diagramas | Mermaid | Hecho: flujo de datos, secuencia de la extracción y entidad-relación. Falta: modelo C4 |
| Calidad de datos | Asserts SQL → dbt tests | **Iniciado**: cada carga verifica que las dimensiones no repitan su clave; faltan integridad referencial y rangos |
| Consumo | Power BI | **Falta** conectar |
| CI/CD | GitHub Actions | **Falta** |
| Orquestación | Tarea programada → Dagster si escala | **Falta** |
| Observabilidad | Alertas + tabla `meta_ejecuciones` | **Falta** (solo logs locales) |
| Retención | Política para las descargas de `raw/` | **Falta**: se acumulan sin límite |
| Decisiones | ADR | **Falta** (las decisiones están documentadas en prosa) |

---

## 8. Restricciones

- **Datos personales.** La base y las descargas en CSV contienen nombres,
  correos y documentos de unas 260 mil personas. Viven solo en local y están
  excluidas de git. Moverlas a la nube es una decisión institucional, no
  técnica.
- **Frescura.** El warehouse es una foto del momento de la carga, y cada carga
  reemplaza a la anterior: no hay histórico. Lo que exige el dato de este
  instante se consulta en vivo por API.
- **Alcance de los datos.** El informe usado describe la *estructura* (quién
  está en qué curso). No trae calificaciones, entregas, actividad ni accesos.
- **Credenciales.** El token de Canvas se lee de `.env` y nunca se versiona.

---

## 9. Puntos de extensión

La arquitectura deja preparados estos crecimientos sin rediseño:

- **Nuevas fuentes** (Canvas Data 2, calificaciones): entran como nuevas
  tablas `raw_*` sin tocar las capas superiores.
- **Migración de motor**: ver sección 4.
- **Capa de consulta en lenguaje natural**: las vistas `rpt_*` y `dim_*`
  tienen nombres en español, columnas tipadas, granularidad documentada y
  reglas de negocio ya resueltas. Son una capa semántica sobre la que un
  asistente de IA puede generar SQL, en vez de razonar sobre las tablas
  crudas de Canvas.

---

## 10. Referencias en el repositorio

| Documento | Para qué |
|---|---|
| `docs/warehouse/arquitectura-warehouse.md` | Explicación narrativa del warehouse |
| `docs/warehouse/flujo-de-datos.md` | Diagramas: dónde vive el dato y secuencia de la extracción |
| `docs/warehouse/modelo-de-datos.md` | Diagrama entidad-relación, granularidad y reglas de negocio |
| `docs/warehouse/guia-operacion.md` | Guía de operación |
| `docs/arquitectura/vision-y-arquitectura-objetivo.md` | Visión, justificación y hoja de ruta |
| `docs/arquitectura/preguntas-y-decisiones.md` | Decisiones abiertas |
| `docs/automatizacion/catalogo-scripts.md` | Qué hace cada script |
| `docs/contribuir.md` | Convenciones de trabajo y procedimiento para reorganizar el repo |
| `canvas_warehouse/sql/views.sql` | Modelo de datos y reglas de negocio, ejecutable |
