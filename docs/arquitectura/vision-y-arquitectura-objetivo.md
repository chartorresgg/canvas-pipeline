# Visión, justificación y arquitectura objetivo

Respuesta extendida a siete preguntas de fondo sobre qué es este proyecto, a
qué debería aspirar y bajo qué marco de trabajo construirlo.

Escrito el 1 de septiembre de 2026.

> **Nota de vigencia.** Las cifras y las columnas de "estado" de este
> documento son las de su fecha. El estado actual del proyecto está en la
> [ficha técnica](ficha-tecnica.md); lo que sigue vigente aquí es el
> razonamiento: la justificación, los criterios para elegir herramientas y la
> hoja de ruta.

> **Advertencia de lectura.** Este documento contradice algunas de las
> premisas de las preguntas que lo originaron. Eso es deliberado: una
> respuesta que solo confirma lo que ya se pensaba no ayuda a decidir.

---

## Índice

1. [Qué tipo de proyecto es hoy](#1-qué-tipo-de-proyecto-es-hoy)
2. [¿Datos o software?](#2-datos-o-software)
3. [Cómo se justifica el proyecto](#3-cómo-se-justifica-el-proyecto)
4. [Arquitectura y marco de trabajo](#4-arquitectura-y-marco-de-trabajo)
5. [Canvas Data: calibrando la perspectiva](#5-canvas-data-calibrando-la-perspectiva)
6. [Por qué DuckDB (y cuándo dejar de usarlo)](#6-por-qué-duckdb-y-cuándo-dejar-de-usarlo)
7. [Stack tecnológico](#7-stack-tecnológico)
8. [Hoja de ruta](#8-hoja-de-ruta)

---

## 1. Qué tipo de proyecto es hoy

### El diagnóstico, con números

| Métrica | Valor |
|---|---|
| Scripts operativos | 23 |
| Líneas de código (scripts + toolkit) | 20.440 |
| Líneas de pruebas | 5.001 |
| Commits | 112, en 15 meses |
| Scripts que **escriben** en Canvas | 9 de 23 |
| Ejecutables distribuidos a terceros | 1 (`MatriculacionDocentes.exe`) |

**Tu autodiagnóstico — "una colección de scripts" — se queda corto.**

Una colección de scripts no tiene una librería central con cliente HTTP
propio, reintentos con backoff, manejo diferenciado de throttling y
contabilidad de cuota. No tiene 5.001 líneas de pruebas. No tiene un catálogo
documentado de 52 entradas. Y sobre todo: no tiene un `.exe` con un `LEEME.txt`
entregado a alguien que no programa.

Lo que tienes es una **plataforma interna de automatización operativa** en
estado maduro-temprano. Concretamente:

- Una **capa de infraestructura** (`canvas_toolkit`) con las preocupaciones
  transversales resueltas de verdad.
- Una **capa de aplicaciones** (23 scripts) organizada por dominio de negocio.
- Una **capa de datos** naciente (el warehouse, añadido esta semana).
- **Distribución** a usuarios no técnicos, aunque artesanal.

Lo que le falta para ser una plataforma madura no es arquitectura — es
**operación**: no hay CI/CD, no hay ejecución programada, no hay observabilidad
más allá de archivos de log locales, y no hay forma de que alguien use esto sin
tu computador.

### El proyecto ideal al que apuntar

Aquí es donde debo contradecirte.

Preguntaste si deberías apuntar a "un data warehouse, una nube, una
aplicación", y dijiste que quieres algo "de mucho valor y que se use a nivel
top global".

**Esos son dos objetivos distintos, y probablemente incompatibles.**

Un producto de uso global — un SaaS que otras instituciones compren — es un
negocio, no un proyecto técnico. Requiere ventas, soporte, cumplimiento
normativo por país, multi-tenancy, y competir con Instructure en su propio
terreno. Es un camino legítimo, pero es *fundar una empresa*, no *terminar
este repositorio*.

Hay una alternativa que rinde más, y no es un premio de consolación:

> **Ser la plataforma de datos y automatización del Politécnico
> Grancolombiano, construida con estándares que resistirían el escrutinio de
> cualquier equipo de ingeniería de datos del mundo.**

La diferencia entre "software institucional" y "software de clase mundial" no
está en cuánta gente lo usa. Está en **cómo está construido**: si tiene
pruebas, si el despliegue es reproducible, si los fallos se detectan antes que
los usuarios, si un ingeniero nuevo puede entenderlo en un día.

Ese estándar sí es alcanzable aquí, y es el que abre puertas — en tu carrera,
en una publicación, o en una eventual versión abierta del `canvas_toolkit` que
sirva a las 6.000+ instituciones que usan Canvas.

**Recomendación concreta:** construye para tu institución con estándares
globales. Si el resultado merece salir, saldrá solo — y el candidato natural
a proyecto abierto no es el warehouse (demasiado específico de tu
institución), sino `canvas_toolkit`.

---

## 2. ¿Datos o software?

**Es ingeniería de software aplicada a un problema de datos. Las dos, y el
orden importa.**

Tu intuición ("creo que es algo de datos") describe bien hacia dónde va, pero
subestima lo que ya construiste. Los números lo muestran: **9 de 23 scripts
escriben en Canvas**. Crean cursos, matriculan personas, modifican fechas de
entrega, borran inscripciones.

Eso no es ingeniería de datos. Es **software de operaciones**, y con riesgo
real: un error en un script de matriculación no produce un informe equivocado,
produce estudiantes en cursos que no les corresponden.

### La división real

| Cara | Qué hace | Disciplina | Riesgo si falla |
|---|---|---|---|
| **Lectura** | Extrae, consolida, informa | Ingeniería de datos | Una cifra equivocada en un informe |
| **Escritura** | Crea cursos, matricula, modifica | Ingeniería de software | Daño real en producción |

El warehouse que construimos pertenece a la primera cara. Los 9 scripts que
escriben pertenecen a la segunda, y son los que exigen el rigor más alto:
`dry-run`, validación previa, confirmación explícita, reporte de resultados
por fila. Tu `docs/arquitectura_v3.md` ya lo establece como estándar, lo cual
indica que esto ya lo tenías claro.

### Por qué importa la etiqueta

Porque determina qué prácticas adoptar. Si te dijeras "esto es solo datos",
adoptarías el instrumental de datos (dbt, orquestadores, tests de calidad de
datos) y descuidarías lo que protege la cara de escritura: pruebas de
regresión, versionado, revisión de cambios, capacidad de revertir.

Necesitas ambos conjuntos de prácticas, aplicados a la cara correspondiente.

---

## 3. Cómo se justifica el proyecto

Pediste justificación *antes* de implementar. Es la pregunta correcta y suele
saltarse. Aquí hay tres marcos: el problema, el valor y la evidencia.

### 3.1 El problema, enunciado con precisión

> La operación académica del Politécnico depende de información que vive en
> Canvas, pero Canvas está diseñado para *operar* la docencia, no para
> *analizarla* ni para *automatizarla a escala*. Cada pregunta institucional
> —¿qué cursos no tienen docente? ¿qué estudiantes no han entrado en tres
> semanas?— exige hoy trabajo manual repetitivo, y cada respuesta caduca en
> cuanto se produce.

Tres consecuencias medibles:

1. **Costo de oportunidad.** Horas de personal calificado invertidas en
   descargar y cruzar informes a mano.
2. **Latencia de decisión.** Cuando el informe está listo, la ventana de
   intervención puede haberse cerrado. Un estudiante en riesgo detectado en la
   semana 12 ya es una deserción.
3. **Inconsistencia.** Dos personas que responden la misma pregunta con
   criterios distintos producen cifras distintas, y ninguna es auditable.

### 3.2 El valor, en tres niveles

**Nivel 1 — Eficiencia (ya demostrado).**
Los 23 scripts existentes sustituyen trabajo manual. Es el valor más fácil de
medir y el menos interesante estratégicamente.

**Nivel 2 — Capacidad analítica (lo que abre el warehouse).**
Preguntas que hoy son impracticables se vuelven una consulta SQL. Ejemplo real
de esta semana: *36 cursos activos sin un solo estudiante* — un hallazgo que
nadie estaba buscando, que apareció solo, y que representa recursos asignados
a cursos vacíos.

**Nivel 3 — Intervención temprana (el valor real).**
Aquí está la justificación que sostendría una inversión institucional. Con
datos consolidados y frescos, se puede pasar de *informar* a *actuar*:
detectar señales de deserción mientras aún se puede intervenir, identificar
cursos sin docente antes de que empiecen las clases, alertar sobre actividades
sin fecha antes de que confundan a los estudiantes.

La deserción estudiantil tiene un costo directo y cuantificable para cualquier
institución. Un sistema que la reduzca aunque sea marginalmente se paga solo.

### 3.3 La evidencia que ya tienes

Esto es lo más importante de esta sección: **no necesitas argumentar en
hipotético.**

| Evidencia | Qué demuestra |
|---|---|
| `MatriculacionDocentes.exe` distribuido con su `LEEME.txt` | Alguien que no programa ya depende de esto. Hay demanda real. |
| 112 commits en 15 meses | Sostenibilidad: no es un experimento abandonado. |
| 5.001 líneas de pruebas | Madurez de ingeniería, no un prototipo. |
| ~7 puntos de cuota por 256.552 usuarios extraídos | La aproximación técnica es eficiente y escalable. |
| 36 cursos activos sin estudiantes | Capacidad de hallazgo que hoy nadie tiene. |

**Recomendación:** antes de construir más, documenta *cuánto tiempo ahorra hoy*
cada script y *quién lo usa*. Ese dato convierte un proyecto personal en un
caso de negocio.

### 3.4 El riesgo de no hacerlo bien

La contracara honesta: un sistema de datos mal gobernado es *peor* que no
tenerlo. Si alguien toma una decisión académica con una cifra equivocada
producida por tu pipeline, el daño supera al beneficio de la eficiencia.

De ahí que las pruebas de calidad de datos (sección 7) no sean opcionales.

---

## 4. Arquitectura y marco de trabajo

Pediste trabajar esto "dentro de un marco de trabajo como se hace en
software". Aquí está.

### 4.1 Estilo arquitectónico

**Arquitectura por capas con núcleo compartido** — que ya es lo que tienes,
sin haberlo nombrado:

```
┌─────────────────────────────────────────────────────┐
│  PRESENTACIÓN    CLI · Excel · Power BI · .exe      │
├─────────────────────────────────────────────────────┤
│  APLICACIÓN      23 scripts por dominio             │
│                  (courses, users, activities…)      │
├─────────────────────────────────────────────────────┤
│  DOMINIO         Reglas institucionales             │
│                  views.sql · terms.py · cli.py      │
├─────────────────────────────────────────────────────┤
│  INFRAESTRUCTURA canvas_toolkit                     │
│                  client · warehouse · io · logging  │
├─────────────────────────────────────────────────────┤
│  DATOS           Canvas API · DuckDB · CSV/Excel    │
└─────────────────────────────────────────────────────┘
```

La regla que lo sostiene: **las dependencias apuntan hacia abajo**. Un script
puede usar el toolkit; el toolkit nunca importa un script. Ya lo cumples.

Para la cara de datos, el patrón dentro de la capa de datos es
**Medallion** (bronce/plata/oro), que encaja con lo ya construido:

| Capa | Contenido | Estado |
|---|---|---|
| **Bronce** | `raw_*` — CSV crudos, sin transformar | Hecho |
| **Plata** | `dim_*`, `fact_*` — tipado y reglas de negocio | Hecho |
| **Oro** | `rpt_*` — agregados listos para consumo | Hecho |

### 4.2 Ciclo de vida

Para un equipo de una persona, Scrum es sobrepeso. Lo apropiado es un flujo
ligero basado en cambios:

```
Necesidad → Issue → Rama → Desarrollo con pruebas → PR → CI → Merge → Despliegue
```

Con tres reglas que hacen la diferencia:

1. **Toda unidad de trabajo empieza como issue.** Aunque lo escribas para ti.
   Es la memoria del proyecto.
2. **Nada llega a `main` sin CI en verde.** Hoy no tienes CI — es la brecha
   más grande.
3. **Los cambios que escriben en Canvas exigen `dry-run` verificado antes de
   ejecución real.** Ya está en tu estándar v3; conviene volverlo obligatorio
   por revisión.

### 4.3 Los diagramas a construir

No hagas los 14 diagramas de UML. Estos cinco cubren el 95% del valor:

| # | Diagrama | Responde | Prioridad |
|---|---|---|---|
| 1 | **Contexto (C4 nivel 1)** | ¿Quién usa el sistema y con qué se conecta? | Alta |
| 2 | **Contenedores (C4 nivel 2)** | ¿De qué piezas desplegables consta? | Alta |
| 3 | **Flujo de datos** | ¿Cómo viaja un dato de Canvas al informe? | Alta |
| 4 | **Modelo entidad-relación** | ¿Cómo se relacionan las tablas del warehouse? | Media |
| 5 | **Secuencia (extracción)** | ¿Cómo interactúan las piezas al extraer? | Media |

**C4** es el modelo recomendado: cuatro niveles de zoom (contexto,
contenedores, componentes, código), pensado justamente para documentar
sistemas sin ahogarse en notación.

Herramienta sugerida: **Mermaid**, porque los diagramas viven como texto en el
repo, se versionan con git y GitHub los renderiza solo.

Ejemplo del diagrama 1, listo para pegar:

```mermaid
graph TB
    subgraph Institución
        Analista[Analista de datos]
        Coord[Coordinación académica]
        Docente[Docentes]
    end
    subgraph Plataforma
        Pipeline[Pipeline ELT]
        WH[(Warehouse)]
        Scripts[Scripts de automatización]
    end
    Canvas[Canvas LMS]
    PBI[Power BI]

    Canvas -->|Reports + REST| Pipeline
    Pipeline --> WH
    WH --> PBI
    WH --> Scripts
    Scripts -->|escritura| Canvas
    Analista --> PBI
    Coord --> PBI
    Docente -.->|usa lo automatizado| Canvas
```

### 4.4 Documentación de decisiones: ADR

Adopta **Architecture Decision Records**: un archivo corto por decisión, con
contexto, opciones evaluadas, decisión y consecuencias.

Las decisiones de esta semana ya son ADRs esperando ser escritos:

- ADR-001: Usar Reports API para extracción masiva
- ADR-002: DuckDB como motor del warehouse
- ADR-003: ELT en lugar de ETL
- ADR-004: Cargar todo como VARCHAR en la capa bronce

Un ADR se escribe en 15 minutos y responde, dos años después, "¿por qué
hicimos esto así?".

---

## 5. Canvas Data: calibrando la perspectiva

Tu planteamiento fue:

> Canvas Data es necesario porque su enfoque está en extraer altos volúmenes;
> la API sería para scripts en tiempo real y para extraer cierta información,
> no enormes volúmenes.

**La intuición general es correcta, pero la premisa técnica no.** Vale la pena
corregirla porque cambia la decisión.

### Lo que se verificó esta semana

`provisioning_csv` extrajo **256.552 usuarios, 79.100 matrículas y 1.109
cursos** en un solo archivo, por **~7 puntos de cuota** y ~18 minutos.

Eso *es* extracción de alto volumen. No es la API REST paginada: es un
mecanismo de exportación masiva que Canvas expone bajo el mismo token. Tu
premisa asume que "API = REST paginada", y esa es la parte a ajustar — hay
tres mecanismos, no dos.

### Los tres mecanismos, comparados

| | REST paginada | **Reports API** | Canvas Data 2 |
|---|---|---|---|
| Volumen | Bajo | **Alto** | Muy alto |
| Latencia | Inmediata | Minutos | 24-36 h |
| Histórico | No | No | **Sí** |
| Granularidad | Objeto | Tabla completa | **Evento** |
| Acceso hoy | Sí | **Sí** | **No** |
| Escritura | **Sí** | No | No |

### El verdadero argumento a favor de Canvas Data

No es el volumen — ese ya está cubierto. Es **lo que la API no expone**:

- **Histórico de cambios.** La API dice cuál es la nota *hoy*; Canvas Data dice
  cómo evolucionó. Para analítica de aprendizaje, la trayectoria es el dato.
- **Page views a escala.** La API los expone por usuario y Canvas los purga
  pasado ~1 año (lo documentaste en `00_historial_usuario.py`). Canvas Data
  los entrega masivamente.
- **Tablas de eventos** que no tienen endpoint REST equivalente.

### Recomendación

**Sí, adóptalo — pero no ahora, y por la razón correcta.**

La razón correcta es *histórico y eventos*, no volumen. Y hay dos obstáculos
prácticos: no tienes acceso (gestionarlo es un trámite institucional, no
técnico), y Canvas Data 2 requiere infraestructura adicional.

Orden sugerido:

1. **Ahora:** consolidar sobre Reports + REST. Cubre el 80% de las preguntas
   operativas.
2. **En paralelo:** iniciar la gestión de acceso a Canvas Data 2. Es lento;
   conviene empezarlo ya.
3. **Cuando llegue el acceso:** incorporarlo como cuarta fuente, para
   histórico y analítica de aprendizaje.

La arquitectura ya está preparada: la capa bronce acepta una fuente nueva sin
tocar las de arriba.

---

## 6. Por qué DuckDB (y cuándo dejar de usarlo)

Preguntaste si no deberías usar algo "más robusto o popular". Tres respuestas.

### 6.1 "Robusto" no significa lo que parece

DuckDB no es una base de juguete. Es un motor **OLAP columnar vectorizado**,
desarrollado en el CWI de Ámsterdam — el mismo instituto donde nació MonetDB y
donde se hizo parte del trabajo fundacional de Python. En consultas analíticas
sobre datos de este tamaño, es más rápido que PostgreSQL, porque PostgreSQL
está optimizado para otra cosa.

La comparación correcta no es "DuckDB vs. Postgres" sino **"OLAP vs. OLTP"**:

| | OLTP (Postgres, MySQL) | OLAP (DuckDB, BigQuery) |
|---|---|---|
| Optimizado para | Muchas transacciones pequeñas | Pocas consultas que barren todo |
| Almacenamiento | Por filas | **Por columnas** |
| Caso típico | La app de Canvas | **Tu warehouse** |

Un warehouse es, por definición, una carga OLAP. Elegir Postgres sería usar la
herramienta de la columna equivocada.

### 6.2 "Popular" es un criterio válido — pero DuckDB lo cumple

Si "popular" significa comunidad, documentación y empleabilidad: DuckDB pasó
de nicho a estándar de facto para analítica local en unos tres años. Está
integrado en el ecosistema moderno de datos, y saberlo es hoy una línea válida
en un currículum de ingeniería de datos.

### 6.3 El argumento decisivo: el costo de estar equivocado

Esta es la razón real por la que fue la elección correcta *para empezar*.

| | DuckDB | PostgreSQL | Nube (BigQuery/Snowflake) |
|---|---|---|---|
| Tiempo hasta la primera consulta | **Minutos** | Horas | Días |
| Costo mensual | **0** | 0–20 USD | 20–500 USD |
| Administración | **Ninguna** | Backups, usuarios | Cuentas, permisos, costos |
| Si el proyecto no prospera | Borras un archivo | Desmontas un servicio | Cancelas contratos |

Con DuckDB, equivocarse cuesta un archivo borrado. Esa asimetría es lo que
justifica empezar por ahí.

### 6.4 Cuándo migrar — los disparadores concretos

DuckDB deja de ser adecuado cuando ocurre alguno de estos:

1. **Varias personas necesitan escribir a la vez.** DuckDB es de un solo
   escritor. → PostgreSQL.
2. **Power BI Service debe refrescar en la nube.** Necesita una fuente
   accesible por red. → PostgreSQL gestionado o Fabric.
3. **Los datos superan la RAM disponible con holgura.** Lejísimos: tus tablas
   más grandes son ~250k filas, cuando DuckDB maneja cientos de millones.
4. **Se requiere auditoría de accesos por usuario.** Requisito de gobierno de
   datos personales. → Base con roles.

Los disparadores 1 y 2 son los realistas a mediano plazo. **Cuando lleguen, la
migración es barata precisamente por el diseño ELT**: las tablas `raw_*` se
recargan desde los CSV y `views.sql` es SQL casi estándar. Es un día de
trabajo, no un rediseño.

> **Regla:** no migres por prestigio. Migra cuando un disparador concreto
> aparezca.

---

## 7. Stack tecnológico

Organizado por capa, distinguiendo lo que ya tienes de lo que falta.

### 7.1 Estado actual

| Capa | Herramienta | Estado |
|---|---|---|
| Lenguaje | Python 3.13 | En uso |
| Cliente HTTP | `requests` + toolkit propio | En uso |
| Extracción masiva | Canvas Reports API | En uso |
| Almacenamiento | DuckDB | En uso |
| Transformación | SQL en `views.sql` | En uso |
| Pruebas | `unittest` + `pytest` | 5.001 líneas |
| Empaquetado | `pyproject.toml`, PyInstaller | En uso |
| Control de versiones | Git + GitHub | 112 commits |
| **CI/CD** | — | **Ausente** |
| **Orquestación** | — | **Ausente** |
| **Calidad de datos** | — | **Ausente** |
| **Observabilidad** | Logs locales | **Insuficiente** |

### 7.2 Las cuatro brechas, en orden de retorno

#### Brecha 1 — CI/CD · **la más urgente**

Tienes 5.001 líneas de pruebas que solo se ejecutan si te acuerdas. Un
workflow de GitHub Actions que corra `pytest` en cada push cierra la brecha en
una tarde.

```yaml
# .github/workflows/tests.yml
name: tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.13'}
      - run: pip install -r requirements.txt && pip install -e .
      - run: pytest -q
```

Añade después `ruff` (linter) y `mypy` (tipos) como pasos separados.

**Retorno:** altísimo. Coste: una tarde.

#### Brecha 2 — Calidad de datos

Un pipeline sin validaciones puede cargar datos corruptos en silencio y nadie
se entera hasta que un informe miente. Ya tienes un control (la suma de
matrículas cuadra con el crudo), pero es manual.

Dos caminos:

- **Ligero:** un `tests/data_quality.sql` con asserts como consultas que deben
  devolver cero filas. Sin dependencias nuevas.
- **Completo:** adoptar **dbt** (ver más abajo), que trae las pruebas
  integradas.

Reglas mínimas a verificar: unicidad de claves, integridad referencial
(matrículas cuyo curso no existe), no-nulidad en campos críticos, y rangos
razonables (un período que empieza después de terminar).

#### Brecha 3 — Orquestación

Hoy el pipeline corre cuando lo ejecutas a mano. Progresión sensata:

| Etapa | Herramienta | Cuándo |
|---|---|---|
| 1 | Tarea Programada de Windows | Ahora — resuelve el 90% |
| 2 | GitHub Actions con `schedule` | Si el equipo tiene runner |
| 3 | **Dagster** o Airflow | Cuando haya >10 pipelines con dependencias |

**No adoptes Airflow ahora.** Es infraestructura pesada para un pipeline. Si
más adelante hace falta un orquestador real, Dagster encaja mejor con
proyectos centrados en activos de datos.

#### Brecha 4 — Observabilidad

Cuando el pipeline corra solo, necesitas enterarte de los fallos sin revisar
logs. Mínimo viable: que un fallo envíe correo o mensaje. Siguiente nivel:
registrar cada corrida en una tabla del propio warehouse (`meta_ejecuciones`)
con timestamp, filas cargadas y resultado — y hacer un tablero sobre ella.

### 7.3 ¿dbt? — sí, pero no todavía

**dbt** (data build tool) es el estándar de la industria para la capa de
transformación. Aporta: linaje automático entre modelos, pruebas declarativas,
documentación navegable, materializaciones incrementales.

Tiene adaptador oficial para DuckDB, así que es compatible con lo que tienes.

**Cuándo migrar `views.sql` a dbt:** cuando el archivo pase de ~15 modelos, o
cuando necesites cargas incrementales. Hoy tienes 9 vistas en un archivo
legible — dbt añadiría ceremonia sin resolver un dolor que aún no existe.

Anótalo como decisión futura, no como pendiente.

### 7.4 Stack objetivo — resumen

| Capa | Herramienta | Estado |
|---|---|---|
| Extracción | Reports API + REST (`canvas_toolkit`) | Hecho |
| Almacenamiento | DuckDB → Postgres cuando haya disparador | Hecho |
| Transformación | `views.sql` → dbt cuando crezca | Hecho |
| Orquestación | Tarea Programada → Dagster si escala | **Falta** |
| Calidad de datos | SQL asserts → dbt tests | **Falta** |
| CI/CD | GitHub Actions | **Falta** |
| Observabilidad | Alertas + `meta_ejecuciones` | **Falta** |
| Consumo | Power BI · SQL · scripts | Parcial |
| Documentación | Markdown + Mermaid + ADRs | Parcial |

---

## 8. Hoja de ruta

Ordenada por retorno sobre esfuerzo, no por dificultad.

### Fase 1 — Cimentar (2–3 semanas)

- [ ] **CI en GitHub Actions.** La brecha de mayor retorno.
- [ ] **Cinco diagramas** en Mermaid dentro del repo.
- [ ] **ADRs retroactivos** de las cuatro decisiones ya tomadas.
- [ ] **Medir el ahorro actual**: qué scripts se usan, cuánto tiempo ahorran,
      quién los usa. Esto es el caso de negocio.
- [ ] **Resolver el test de subgrupos** que falla por el CSV excluido.

### Fase 2 — Completar el warehouse (3–4 semanas)

- [ ] **Calificaciones** (REST o `ilumno_grade_export_csv`).
- [ ] **Pruebas de calidad de datos** como SQL asserts.
- [ ] **Carga incremental** con versionado por fecha de corte.
- [ ] **Power BI conectado** a las vistas `rpt_*`.

### Fase 3 — Automatizar (2–3 semanas)

- [ ] **Refresco programado** (Tarea Programada de Windows).
- [ ] **Alertas de fallo.**
- [ ] **Tabla `meta_ejecuciones`** y tablero de salud del pipeline.
- [ ] **Migrar 2–3 scripts** a consultar el warehouse en vez de la API — el
      cambio de mayor impacto sobre lo existente (11 candidatos).

### Fase 4 — Ampliar (continuo)

- [ ] **Gestionar acceso a Canvas Data 2** (empezar ya: es lento).
- [ ] **Casos de intervención temprana** — donde está el valor real.
- [ ] **Evaluar dbt** si `views.sql` supera ~15 modelos.
- [ ] **Considerar abrir `canvas_toolkit`** como proyecto independiente.

---

## Resumen ejecutivo

1. **Qué tienes:** no una colección de scripts, sino una plataforma interna de
   automatización en estado maduro-temprano. Le falta operación (CI, ejecución
   programada, observabilidad), no arquitectura.

2. **Datos o software:** ambos. Ingeniería de datos en la cara de lectura,
   ingeniería de software en la de escritura — donde 9 scripts modifican
   producción y el rigor debe ser mayor.

3. **Justificación:** el valor real no es la eficiencia, es la **intervención
   temprana**. Y ya tienes evidencia dura, incluido un `.exe` del que alguien
   depende.

4. **Marco de trabajo:** arquitectura por capas (ya la tienes) + Medallion en
   datos (ya la tienes) + C4 con Mermaid + ADRs + flujo basado en PRs con CI.

5. **Canvas Data:** adóptalo, pero por **histórico y eventos**, no por
   volumen — ese ya lo resuelve la Reports API. Empieza ya el trámite de
   acceso.

6. **DuckDB:** es la herramienta correcta para una carga OLAP, y su ventaja
   decisiva es que equivocarse cuesta un archivo borrado. Migra solo cuando
   aparezca un disparador concreto.

7. **Stack:** las cuatro brechas son CI/CD, calidad de datos, orquestación y
   observabilidad. **Empieza por CI** — máximo retorno, una tarde de trabajo.

### Sobre la aspiración global

Un producto de uso mundial es fundar una empresa, no terminar este repo. Pero
**construir para tu institución con estándares que resistirían cualquier
escrutinio** sí está a tu alcance — y es lo que abre puertas. Si algo de aquí
merece salir al mundo, el candidato es `canvas_toolkit`, no el warehouse.
