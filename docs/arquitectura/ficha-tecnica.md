# Ficha técnica — Plataforma de datos y automatización sobre Canvas LMS

Documento autocontenido para lectores externos al repositorio: describe la
arquitectura, el stack y la justificación de cada decisión. No requiere leer
el resto de `docs/` para entenderse; las referencias del final amplían cada
punto.

| | |
|---|---|
| Repositorio | `00_data_pipeline` |
| Autor | Carlos Torres |
| Contexto | Politécnico Grancolombiano — administración de Canvas LMS |
| Inicio | Junio de 2025 |
| Última revisión de esta ficha | 3 de octubre de 2026 |
| Estado | En producción la automatización; warehouse operativo en local |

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
4. Primera carga real: 256.552 usuarios, 79.100 matrículas y 1.109 cursos por
   ~7 puntos de cuota de API, con un control de integridad que cuadra exacto.
5. Lo que falta no es arquitectura sino operación: CI/CD, ejecución
   programada, pruebas de calidad de datos y observabilidad.

---

## 2. Arquitectura general

Arquitectura por capas con un núcleo compartido. Las dependencias apuntan
siempre hacia abajo: un script usa la librería; la librería nunca importa un
script.

```
┌──────────────────────────────────────────────────────────┐
│ PRESENTACIÓN    CLI · Excel · .exe (PyInstaller) · Power BI│
├──────────────────────────────────────────────────────────┤
│ APLICACIÓN      27 scripts por dominio de negocio         │
│                 (cursos, usuarios, actividades, notas,    │
│                  warehouse)                               │
├──────────────────────────────────────────────────────────┤
│ DOMINIO         Reglas institucionales                    │
│                 views.sql · terms.py · asignaturas.py     │
├──────────────────────────────────────────────────────────┤
│ INFRAESTRUCTURA canvas_toolkit (librería propia)          │
│                 client · warehouse · io · logging · cache │
├──────────────────────────────────────────────────────────┤
│ DATOS           Canvas REST API · Reports API · DuckDB ·  │
│                 CSV / Excel                               │
└──────────────────────────────────────────────────────────┘
```

Las dos caras tienen riesgos distintos y por eso exigen prácticas distintas:

| Cara | Qué hace | Disciplina | Si falla |
|---|---|---|---|
| Lectura | Extrae, consolida, informa | Ingeniería de datos | Una cifra equivocada |
| Escritura | Crea cursos, matricula, modifica fechas | Ingeniería de software | Daño real en producción |

Todo script que escribe en Canvas tiene `dry-run`, validación previa,
confirmación explícita y reporte de resultado por fila.

---

## 3. El warehouse: flujo de datos

Patrón **Medallion** (bronce → plata → oro) implementado como ELT.

```mermaid
graph LR
    R[Canvas Reports API<br/>provisioning_csv] -->|ZIP de CSV| CSV[CSV crudos<br/>data/warehouse/raw/]
    API[Canvas REST API] -->|datos puntuales| CSV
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
| 2. Cargar | Mete cada CSV en una tabla `raw_*` sin transformar | `canvas_warehouse/load.py` |
| 3. Transformar | Tipado y reglas de negocio como vistas SQL | `canvas_warehouse/sql/views.sql` |
| 4. Servir | Consumo por SQL, Power BI y scripts | Vistas `rpt_*` |

Punto de entrada: `python -m canvas_warehouse provisioning`
(`--term <id>` para extraer, `--solo-cargar` para recargar sin llamar a Canvas).
El warehouse es un paquete propio, `canvas_warehouse/`, separado de la librería
`canvas_toolkit/` de la que depende.

### Modelo de datos

| Tipo | Objetos | Contenido |
|---|---|---|
| Bronce | `raw_users`, `raw_courses`, `raw_enrollments`, `raw_sections`, `raw_terms`, `raw_accounts`, `raw_admins` | CSV de Canvas tal cual |
| Dimensiones | `dim_periodo`, `dim_curso`, `dim_usuario`, `dim_login`, `dim_cuenta` | Entidades descriptivas, tipadas |
| Hechos | `fact_matricula` | Usuario × curso × rol, con bandera de vigencia |
| Informes | `rpt_matriculas`, `rpt_cursos_resumen`, `rpt_cursos_sin_docente`, `rpt_carga_docente` | Tablas anchas listas para consumo |

Un segundo dominio, el **catálogo del Sistema de Evaluación** (14 vistas en
`canvas_warehouse/sql/sistema_evaluacion.sql`), modela los lineamientos oficiales de evaluación
transcritos de PDF a CSV versionados. Está diseñado y probado, pero aún no se
carga en la base principal.

### Reglas de negocio codificadas en SQL

- El **nivel** (pregrado/posgrado) no existe como campo en Canvas: se deduce
  del nombre del período.
- El **nombre real del curso** es lo que sigue al último `/` del nombre largo.
- **Matrícula vigente** = estado `active` o `concluded`.
- **Una fila por persona:** Canvas entrega una fila por login. Si alguien
  tiene varios, `dim_usuario` elige el de PIDM numérico, después el activo; la
  vista `dim_login` los conserva todos.
- `rpt_cursos_sin_docente` devuelve 0 filas si la carga no trae ningún
  docente, en vez de marcar toda la institución como falso positivo.

---

## 4. Stack y justificación

Cada herramienta se eligió frente a alternativas concretas. La columna
"Alternativa descartada" es tan importante como la elegida.

| Capa | Herramienta | Por qué esta | Alternativa descartada y motivo |
|---|---|---|---|
| Lenguaje | **Python 3.11** | Ecosistema de datos (pandas, DuckDB) y de automatización en un solo lenguaje | — |
| Cliente HTTP | **`requests`** + cliente propio (`canvas_toolkit/client.py`) | El cliente propio resuelve lo que Canvas exige: paginación estricta, reintentos con backoff, manejo diferenciado de 429/403 y contabilidad de cuota | — |
| Extracción masiva | **Canvas Reports API** (`provisioning_csv`) | Tablas completas en un ZIP por ~7 puntos de cuota | REST paginada: decenas de miles de peticiones para el mismo volumen |
| Extracción puntual | **Canvas REST API** | Dato inmediato y única vía para **escribir** | Reports: tarda minutos y no escribe |
| Histórico y eventos | **Canvas Data 2** (planificado) | Única fuente de histórico de cambios y eventos | En trámite de acceso institucional; no es necesario para el volumen, que ya cubre Reports |
| Motor analítico | **DuckDB** | Motor OLAP columnar embebido: un archivo, sin servidor, costo cero, consultas analíticas más rápidas que un OLTP a este tamaño | PostgreSQL: OLTP, requiere administrar un servicio. BigQuery/Snowflake: costo y cuentas para un volumen que cabe en RAM |
| Patrón de pipeline | **ELT** | La lógica vive en SQL legible y auditable; corregir una regla es reaplicar una vista en segundos sin volver a descargar de Canvas; el crudo siempre queda para auditar | ETL en pandas: lógica dispersa en Python y cada corrección obliga a re-extraer |
| Tipado en bronce | **Todo VARCHAR** | Los IDs son identificadores, no cantidades: un SIS ID `000123` leído como número se vuelve `123` y deja de cruzar | Inferencia automática de tipos de DuckDB |
| Transformación | **SQL plano** (`views.sql`) | 9 modelos caben en un archivo que se lee de arriba abajo | dbt: compatible con DuckDB, pero añade ceremonia antes de que exista el dolor. Se adoptará al pasar de ~15 modelos o al necesitar cargas incrementales |
| Modelado | **Dimensional** (`dim_`/`fact_`/`rpt_`) | Estándar de warehouse; separa entidades de eventos y facilita Power BI | Tablas planas por informe: duplican lógica |
| Consumo BI | **Power BI** (por ODBC, planificado) | Consumo por usuarios no técnicos sobre las vistas `rpt_*` | — |
| Pruebas | **pytest** + `unittest` | 852 pruebas en verde; incluyen el warehouse | — |
| Empaquetado | **`pyproject.toml`** + **PyInstaller** | Librería instalable y `.exe` para usuarios que no programan | — |
| Versionado | **Git + GitHub** | Flujo por ramas y PR; 142 commits | — |
| Documentación | **Markdown + Mermaid** | Diagramas como texto, versionados con el código | Herramientas de diagramas binarias: no se versionan |

### Cuándo dejar DuckDB

La decisión tiene disparadores de salida explícitos. Se migra (a PostgreSQL
gestionado o Fabric) solo cuando aparezca uno:

1. Varias personas necesitan escribir a la vez (DuckDB es de un solo escritor).
2. Power BI Service debe refrescar desde la nube.
3. Se exige auditoría de accesos por usuario sobre los datos personales.
4. Los datos superan la RAM con holgura (lejano: la tabla mayor tiene ~256k filas).

La migración es barata por diseño: las `raw_*` se recargan desde los CSV y
`views.sql` es SQL casi estándar.

---

## 5. Evidencia verificada

Ejecución real contra el período 1328 (2026-2, pregrado), 18 de agosto de 2026:

| Métrica | Valor |
|---|---|
| Usuarios | 256.552 |
| Matrículas | 79.100 |
| Cursos | 1.109 |
| Costo en cuota de API | ~7 puntos |
| Generación en Canvas | ~18 min (asíncrono) |
| Carga en DuckDB | 8 s |
| Integridad | Matrículas en vistas = matrículas vigentes en crudo (79.100 = 79.100) |
| Hallazgo | 36 cursos activos sin un solo estudiante |

Del proyecto en conjunto (octubre de 2026): 27 scripts, 852 pruebas
automatizadas en verde, 142 commits en 16 meses, y un ejecutable
(`MatriculacionDocentes.exe`) en uso por personal que no programa.

---

## 6. Estado: hecho y pendiente

| Capa | Herramienta | Estado |
|---|---|---|
| Extracción | Reports API + REST | Hecho |
| Almacenamiento | DuckDB | Hecho |
| Transformación | `views.sql` | Hecho |
| Pruebas de código | pytest | Hecho |
| Consumo | Power BI | Pendiente de conectar |
| CI/CD | GitHub Actions | **Falta** |
| Orquestación | Tarea programada → Dagster si escala | **Falta** |
| Calidad de datos | Asserts SQL → dbt tests | **Iniciado**: cada carga verifica que las dimensiones no repitan su clave; faltan integridad referencial y rangos |
| Observabilidad | Alertas + tabla `meta_ejecuciones` | **Falta** (solo logs locales) |
| Decisiones | ADR | **Falta** (las decisiones están documentadas en prosa) |

---

## 7. Restricciones

- **Datos personales.** La base contiene nombres, correos y documentos de más
  de 256 mil personas. Vive solo en local y está excluida de git. Moverla a la
  nube es una decisión institucional, no técnica.
- **Frescura.** El warehouse es una foto del momento de la carga. Lo que exige
  el dato de este instante se consulta en vivo por API.
- **Credenciales.** El token de Canvas se lee de `.env` y nunca se versiona.

---

## 8. Puntos de extensión

La arquitectura deja preparados estos crecimientos sin rediseño:

- **Nuevas fuentes** (Canvas Data 2, calificaciones): entran como nuevas
  tablas `raw_*` sin tocar las capas superiores.
- **Migración de motor**: ver sección 4.
- **Capa de consulta en lenguaje natural**: las vistas `rpt_*` y `dim_*`
  tienen nombres en español, columnas tipadas y reglas de negocio ya
  resueltas. Son una capa semántica sobre la que un asistente de IA puede
  generar SQL, en vez de razonar sobre las tablas crudas de Canvas.

---

## 9. Referencias en el repositorio

| Documento | Para qué |
|---|---|
| `docs/warehouse/arquitectura-warehouse.md` | Explicación narrativa del warehouse |
| `docs/warehouse/guia-operacion.md` | Guía de operación |
| `docs/arquitectura/vision-y-arquitectura-objetivo.md` | Visión, justificación y hoja de ruta |
| `docs/arquitectura/preguntas-y-decisiones.md` | Decisiones abiertas |
| `docs/warehouse/sistema-evaluacion.md` | Catálogo del Sistema de Evaluación |
| `canvas_warehouse/sql/views.sql` | Modelo de datos y reglas de negocio |
