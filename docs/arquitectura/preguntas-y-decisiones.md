# Preguntas abiertas y decisiones pendientes

Segunda ronda de preguntas sobre el proyecto, posteriores a
[`vision-y-arquitectura-objetivo.md`](vision-y-arquitectura-objetivo.md).
Ocho preguntas planteadas, más un bloque de preguntas que todavía no se han
hecho y que conviene hacerse pronto.

Escrito el 2 de septiembre de 2026.

> **Nota de vigencia.** Las cifras (número de scripts, de pruebas) son las de
> su fecha; el estado actual está en la [ficha técnica](ficha-tecnica.md).
> Del catálogo de diagramas (§5) ya existen el W1 (flujo de datos), el W3
> (entidad-relación) y el S5 (secuencia de la extracción), en
> `docs/warehouse/`.

> **Cómo leer esto.** Donde hay una recomendación, está marcada como tal y va
> acompañada del criterio que la sostiene. Donde falta información para
> decidir, se dice explícitamente en vez de rellenar con supuestos.

---

## Índice

1. [Distribución: quién puede usar los scripts, y la app web de Aulas Máster](#1-distribución-quién-puede-usar-los-scripts-y-la-app-web-de-aulas-máster)
2. [Dependencia de Canvas: ¿qué pasa si cambia el LMS?](#2-dependencia-de-canvas-qué-pasa-si-cambia-el-lms)
3. [API, REST paginada y Reports: no son lo mismo, pero tampoco son tres cosas](#3-api-rest-paginada-y-reports-no-son-lo-mismo-pero-tampoco-son-tres-cosas)
4. [Con el warehouse, ¿de dónde leen los scripts?](#4-con-el-warehouse-de-dónde-leen-los-scripts)
5. [Catálogo de diagramas a construir](#5-catálogo-de-diagramas-a-construir)
6. [Qué es un dry-run](#6-qué-es-un-dry-run)
7. [¿Hace falta una plantilla de ADR?](#7-hace-falta-una-plantilla-de-adr)
8. [Preguntas que aún no has hecho](#8-preguntas-que-aún-no-has-hecho)

---

## 1. Distribución: quién puede usar los scripts, y la app web de Aulas Máster

> **Nota de alcance.** No conozco la aplicación web de Aulas Máster: ni su
> stack, ni quién la mantiene, ni cómo autentica. Lo que sigue vale para
> cualquier aplicación web; las partes que dependen de su tecnología están
> marcadas. Ver la [pregunta 8.7](#87-sobre-la-app-web-de-aulas-máster).

### 1.1 Cómo se usan hoy, y por qué eso no escala

Hoy hay exactamente dos formas de usar la suite:

| Forma | Requisitos | Alcance real |
|---|---|---|
| Clonar el repo y ejecutar | Python 3.13, `.venv`, `pip install -e .`, `.env` con token | Tú |
| `MatriculacionDocentes.exe` | Windows, doble clic, el `LEEME.txt` | 1 script, algunos usuarios |

El `.exe` demuestra que hay demanda: alguien que no programa depende de esto.
Pero también expone el problema. Un ejecutable de PyInstaller lleva dentro (o
pide) un **token de Canvas**, y un token de Canvas no es una contraseña de
consulta: es una identidad con permisos de escritura. Quien tenga ese token
puede matricular, desmatricular, modificar fechas y borrar cursos, desde
cualquier máquina, sin pasar por ningún control. Y en los registros de auditoría
de Canvas todas esas acciones aparecerán a nombre del dueño del token, no de
quien realmente las hizo.

A eso se suman tres problemas de operación menores pero acumulativos:

- **Versiones desincronizadas.** Cada usuario tiene el `.exe` que le pasaron.
  Nadie sabe cuál. Si se corrige un error, no hay forma de saber quién sigue
  ejecutando la versión defectuosa.
- **Sin trazabilidad central.** Los logs quedan en la máquina de quien ejecuta.
  Si algo sale mal, la evidencia está donde no la puedes ver.
- **Entrega artesanal.** Compilar, comprimir, enviar por correo, explicar.

Ninguno de esos problemas se arregla haciendo más `.exe`. Se arreglan cambiando
*dónde se ejecuta el código*.

### 1.2 Las cinco opciones de distribución

Ordenadas por costo, de menor a mayor. No son excluyentes: una plataforma madura
usa varias a la vez.

| # | Modelo | Qué necesita el usuario | Coste de construir | Cuándo tiene sentido |
|---|---|---|---|---|
| 0 | **Solo tú ejecutas** | Pedirte el favor | 0 | Scripts nuevos, exploratorios, de una sola vez |
| 1 | **Repo + guía** | Saber Python | 0 (ya está) | Otro perfil técnico del equipo |
| 2 | **Ejecutable** | Doble clic | Bajo por script | Tarea puntual, usuario de confianza, sin alternativa |
| 3 | **Ejecución centralizada por solicitud** | Dejar un Excel en una carpeta / abrir un ticket | Medio | Tareas periódicas con entrada estructurada |
| 4 | **Interfaz web sobre los mismos módulos** | Un navegador y su usuario institucional | Alto | Tareas frecuentes, delegables y estables |

La opción 3 es la más subestimada. No requiere interfaz: una carpeta vigilada
(o un formulario que deja una fila en un Excel) más una tarea programada que
corre el pipeline y devuelve el reporte por correo cubre buena parte de los
casos, sin construir una sola pantalla. Es el escalón natural desde donde estás,
y encaja con la Fase 3 de la hoja de ruta.

### 1.3 ¿Reemplazar los scripts por la app web? No — y la pregunta está mal planteada

La pregunta asume que "scripts" y "aplicación web" son dos herramientas que
compiten por el mismo trabajo. No lo son, y verlo así lleva al peor resultado
posible: **reimplementar la lógica de matriculación dentro de la app web**. Ese
día tendrías dos verdades sobre cómo se matricula a un docente, divergirían en
seis meses, y ningún reporte volvería a cuadrar.

El diagrama de capas del documento anterior ya contiene la respuesta correcta:

```
┌─────────────────────────────────────────────────────┐
│  PRESENTACIÓN    CLI · Excel · Power BI · .exe      │  ← aquí entra la web
├─────────────────────────────────────────────────────┤
│  APLICACIÓN      23 scripts por dominio             │  ← aquí vive la lógica
├─────────────────────────────────────────────────────┤
│  DOMINIO         terms.py · asignaturas.py · views  │
├─────────────────────────────────────────────────────┤
│  INFRAESTRUCTURA canvas_toolkit                     │
└─────────────────────────────────────────────────────┘
```

La aplicación web **no es una herramienta alternativa: es una capa de
presentación más**. Igual que el `.exe`, igual que la consola. Todas invocan la
misma lógica, que sigue viviendo en un solo sitio.

> **Regla:** la lógica se escribe una vez, en `canvas_toolkit` y en los módulos
> de script. Toda interfaz —consola, `.exe`, web, tarea programada— la *llama*.
> Ninguna la reimplementa.

### 1.4 Lo que hay que cambiar en el código para que eso sea posible

Hoy los scripts no son invocables desde una web, y la razón es concreta: mezclan
la lógica con la interacción por consola. `canvas_toolkit/cli.py:75`
(`preguntar_modo`) hace `input()` en medio del flujo. Un servidor web no tiene
teclado.

El refactor necesario es pequeño y de todos modos mejora las pruebas:

```python
# Núcleo: función pura, parámetros explícitos, sin input() ni print()
def matricular_docentes(entradas: list[Docente], *, dry_run: bool) -> Resultado:
    ...

# Envoltorio de consola: pregunta, arma los parámetros, llama al núcleo
if __name__ == "__main__":
    dry_run = cli.preguntar_modo()
    resultado = matricular_docentes(cli.leer_excel(...), dry_run=dry_run)
    cli.mostrar(resultado)
```

Con esa forma, la web (o una tarea programada, o una prueba) llama a
`matricular_docentes(...)` directamente. Sin ese refactor, cualquier integración
web termina copiando la lógica — que es exactamente lo que hay que evitar.

**Recomendación:** aplicar este patrón a los scripts a medida que se toquen, no
como una migración de golpe. Empezar por los candidatos a la web (§1.6).

### 1.5 Cómo integrarse con la app web existente

Depende de en qué esté construida:

- **Si la app web es Python** (Django, Flask, FastAPI): la integración es
  directa. `pip install` del `canvas_toolkit` y llamar a las funciones núcleo
  desde una tarea en segundo plano. Es el caso barato.
- **Si la app web no es Python** (PHP, Node, .NET): **no reescribas la lógica**.
  Expón un servicio HTTP pequeño en Python (FastAPI, ~200 líneas) que envuelva
  las funciones núcleo, y que la app web lo consuma. Ese servicio es la única
  pieza nueva; la lógica sigue siendo la misma.

En ambos casos hay tres requisitos que la web añade y la consola no tenía, y
conviene presupuestarlos:

1. **Ejecución asíncrona.** Una migración de contenidos tarda minutos. Una
   petición HTTP no puede quedarse esperando: hace falta una cola de trabajos y
   una pantalla de estado.
2. **Autorización.** Quién puede pedir qué. Hoy eso lo resuelve el hecho de que
   solo tú tienes el token; en la web hay que decidirlo explícitamente.
3. **El dry-run como paso obligatorio de la interfaz.** El usuario sube el
   Excel, ve el resultado de la simulación fila por fila, y solo entonces
   aparece el botón de ejecutar. Esto es una *ventaja* de la web sobre la
   consola, no una carga: convierte una salvaguarda que hoy depende de la
   disciplina del operador en algo que la interfaz impone.

### 1.6 Qué scripts merecen estar en la web, y cuáles no

No todos. Cada script expuesto en la web cuesta entre cinco y diez veces lo que
costó el script. El criterio:

| Va a la web si… | Se queda en consola si… |
|---|---|
| Se ejecuta muchas veces al periodo | Se ejecuta una vez al año |
| La entrada es un Excel con formato fijo | La entrada cambia cada vez |
| No requiere decisiones a mitad de camino | El operador decide mientras corre |
| Quien lo necesita **no** es quien lo opera hoy | Tú eres el único destinatario |
| La lógica está estable y probada | Se escribió el mes pasado |

Aplicado a lo que existe: los candidatos claros son la **matriculación de
docentes** (ya hay un `.exe`, o sea que ya hay demanda comprobada), la
**migración de contenidos a NRC** (`contents_migration.py`: cada periodo,
decenas de destinos por corrida, y ya tiene modo diagnóstico incorporado) y la
**exportación de usuarios por curso**. Los scripts de auditoría y de exploración
se quedan en consola: su salida natural es un Excel y su usuario natural eres tú.

### 1.7 Por qué deben existir las dos, en una frase

Porque cumplen funciones distintas en el ciclo de vida de una automatización:
**la consola es donde nace y madura un script; la web es donde se publica el que
ya maduró.** Eliminar la consola te deja sin taller. Eliminar la web te deja sin
forma de delegar. Y la relación entre ambas es de tubería, no de competencia: un
script empieza siendo opción 0 (solo tú), pasa a opción 1 o 2 cuando alguien más
lo necesita, y llega a la web cuando su uso lo justifica.

---

## 2. Dependencia de Canvas: ¿qué pasa si cambia el LMS?

### 2.1 Primero, calibrar el riesgo

Cambiar de LMS no es un evento súbito. Es una decisión institucional que se toma
con dos o tres años de anticipación, involucra migración de contenidos,
recapacitación de cientos de docentes y suele costar cifras de siete dígitos. Si
ocurre, **te vas a enterar con mucho tiempo**, y tu pipeline será una de las
últimas preocupaciones en la lista.

Eso cambia la naturaleza de la respuesta: no necesitas un plan de contingencia
para un evento sorpresivo. Necesitas que, cuando llegue el aviso, la migración
sea un trabajo acotado y no una reescritura desde cero.

### 2.2 Qué muere y qué sobrevive

Este es el ejercicio útil. Si mañana el LMS fuera Moodle o Blackboard:

| Se pierde | Sobrevive |
|---|---|
| `client.py` — URLs, autenticación, formato de respuesta | La arquitectura por capas completa |
| La Reports API y `canvas_warehouse/extract.py` | El modelo dimensional (`dim_*`, `fact_*`, `rpt_*`) |
| Los payloads de los 9 scripts de escritura | Las reglas de negocio: `terms.py`, `asignaturas.py`, el patrón de `sis_course_id`, la deducción de nivel |
| El manejo de cuota y throttling específico de Canvas | `io_utils`, `logging_setup`, `config`, `cache` |
| Los IDs internos de Canvas en el warehouse | Las pruebas de calidad de datos, la orquestación, el CI |
| | Los informes de Power BI (si apuntan a las vistas `rpt_*`) |
| | **Todo el conocimiento del dominio** |

En proporción: se reescribe la capa de infraestructura y los adaptadores de
escritura —del orden del 30–40 % del código— y se conserva prácticamente todo lo
que costó *entender*, que es la parte cara. Meses de trabajo, no años, y en
paralelo a una migración institucional que de todos modos durará un año.

### 2.3 La decisión clave que ya está bien tomada

Mirando `canvas_warehouse/sql/views.sql`, las dimensiones conservan **las dos
claves**: la de Canvas y la del sistema origen.

```sql
CAST(canvas_course_id AS BIGINT) AS curso_id,      -- clave de Canvas
course_id                        AS curso_sis_id,  -- clave de Banner
...
user_id                          AS usuario_sis_id -- PIDM
```

Eso importa más de lo que parece. `curso_sis_id`, `usuario_sis_id` (el PIDM) y
`periodo_sis_id` **no los produce Canvas: los produce Banner**. Canvas solo los
transporta. Si un día el LMS cambia, esas claves siguen siendo válidas y el
histórico acumulado en el warehouse sigue siendo cruzable con lo nuevo. Si el
modelo estuviera anclado únicamente a `canvas_course_id`, el día del cambio el
histórico se convertiría en un archivo ilegible.

**Recomendación:** volverlo explícito y protegerlo. Que la regla escrita sea
*"toda tabla del warehouse conserva la clave del sistema origen (SIS), no solo
la del LMS"*, y que sea una de las pruebas de calidad de datos:
`usuario_sis_id` no nulo, único, con el formato esperado.

### 2.4 Lo que **no** hay que hacer: construir un adaptador genérico ahora

La reacción instintiva ante "¿y si cambiamos de LMS?" es diseñar una capa de
abstracción con una interfaz `LMSClient` de la que Canvas sería una
implementación. **No lo hagas.**

Una abstracción diseñada contra un solo caso conocido casi siempre resulta ser
la forma de Canvas con otro nombre. Cuando llegara el segundo LMS habría que
rehacerla igual — pero ahora con el coste añadido de desmontar la primera. El
criterio de ingeniería aquí es la regla de tres: se abstrae cuando hay tres
casos reales, o al menos dos.

Lo que sí vale la pena, y es barato, es **contener el acoplamiento** para que el
día que haya que reescribir se sepa exactamente qué archivos tocar:

1. **Ningún script arma una URL de Canvas a mano.** Todo pasa por
   `CanvasClient`. Hoy se cumple; conviene volverlo regla verificable.
2. **Ningún script interpreta el formato de un ID.** Si hay que descomponer un
   `sis_course_id` (`MYE-42734-202680-K1-10639`), eso vive en la capa de
   dominio, no repartido en cada script.
3. **Las vistas de plata y oro no exponen conceptos de Canvas** salvo donde sea
   imprescindible. `dim_curso.estado` es mejor que `dim_curso.canvas_status`.
4. **Un ADR que registre el supuesto.** *"Asumimos Canvas como LMS. El punto de
   acoplamiento son `canvas_toolkit/client.py`, `canvas_warehouse/extract.py` y los 9
   scripts de escritura. Coste estimado de migración: N semanas."* Escrito hoy,
   ese párrafo ahorra una semana de arqueología el día que haga falta.

### 2.5 El riesgo que sí deberías estar mirando

Un cambio de LMS es improbable y lento. Estas tres cosas son **probables y
rápidas**, y hoy no hay defensa contra ninguna:

| Riesgo | Probabilidad | Impacto | Defensa |
|---|---|---|---|
| Instructure deprecia o cambia un endpoint | Alta (ocurre cada año) | Un script deja de funcionar sin aviso | CI con pruebas de contrato contra el entorno *test* de Canvas |
| El token se revoca o pierde permisos | Media | Todo se detiene | Cuenta de servicio institucional, no personal (§8.1) |
| Cambia el formato de un informe de provisioning | Media | El warehouse carga datos corruptos en silencio | Pruebas de calidad de datos sobre las tablas `raw_*` |

**Conclusión de la sección:** el plan de respaldo frente a un cambio de LMS ya
existe y se llama arquitectura por capas. Invertir más ahí tiene rendimiento
decreciente. La atención está mejor puesta en los tres riesgos de la tabla
anterior, que son los que pueden romper el pipeline este trimestre.

---

## 3. API, REST paginada y Reports: no son lo mismo, pero tampoco son tres cosas

La confusión es razonable, porque el documento anterior comprime demasiado. Aquí
va despacio.

### 3.1 "API" no es un mecanismo, es una categoría

**API** (interfaz de programación de aplicaciones) es cualquier puerta por la que
un programa habla con otro programa, en lugar de que una persona hable con una
pantalla. Decir "usamos la API de Canvas" es como decir "llegué en vehículo": es
verdad, y no dice cómo.

Comparar "API vs REST paginada" es entonces comparar una categoría con uno de
sus miembros — como comparar "vehículo" con "bicicleta". La comparación correcta
es **REST paginada vs Reports API**, y ambas son *formas de usar la misma API de
Canvas*.

### 3.2 Qué significa "REST paginada"

**REST** es un estilo de diseño de API: cada cosa del sistema tiene una dirección
(`/courses/123`, `/users/456/enrollments`) y se opera con los verbos de HTTP
(`GET` para leer, `POST` para crear, `PUT` para modificar, `DELETE` para borrar).

**Paginada** es la consecuencia práctica: ningún servidor sensato devuelve
256.552 usuarios en una sola respuesta. Los entrega en páginas de ~100 y añade
una cabecera `Link` con la dirección de la siguiente. El cliente pide, procesa,
sigue el enlace y repite hasta que ya no hay siguiente. Eso es exactamente lo que
hace `CanvasClient.paginate` (`canvas_toolkit/client.py:286`), y por eso mira
`response.links["next"]`.

El coste de esto: **256.552 usuarios en páginas de 100 son ~2.566 peticiones
HTTP**. Con cuota, reintentos y latencia de red, horas.

### 3.3 Qué es la Reports API

Sigue siendo REST. Sigue siendo la misma API, el mismo token, la misma URL base.
Lo que cambia es **qué le pides**:

- Con REST paginada pides **objetos**: "dame los usuarios, de a cien".
- Con la Reports API pides un **trabajo por lotes**: "genera el informe
  `provisioning_csv` completo". Canvas responde "recibido, trabajo 987". Vuelves
  a preguntar cada tanto si ya terminó, y cuando termina te da una URL desde
  donde se descarga un ZIP con los CSV completos.

Son tres peticiones en vez de 2.566. Por eso los **256.552 usuarios, 79.100
matrículas y 1.109 cursos costaron ~7 puntos de cuota y ~18 minutos**. Eso *es*
extracción de alto volumen, y no requiere Canvas Data.

La contrapartida: la Reports API **solo lee**. No existe un informe que matricule
a nadie.

### 3.4 Qué es Canvas Data 2

Aquí sí hay un cambio de naturaleza. Canvas Data 2 no es la API de Canvas: es un
**servicio distinto**, con credenciales propias, que entrega volcados de la base
de datos analítica de Instructure — incluyendo tablas de eventos e histórico que
la API de Canvas no expone por ningún camino. Se actualiza con 24–36 h de
retraso.

### 3.5 Los tres, uno al lado del otro

| | REST paginada | Reports API | Canvas Data 2 |
|---|---|---|---|
| ¿Es la API de Canvas? | Sí | **Sí, la misma** | No, servicio aparte |
| Qué pides | Un objeto o una lista | Un informe completo | Un volcado de tablas |
| Unidad de respuesta | JSON, página a página | CSV completo | Archivos por tabla |
| Peticiones para 256k usuarios | ~2.566 | 3 | 1 descarga |
| Latencia | Inmediata | Minutos | 24–36 h |
| ¿Escribe? | **Sí** | No | No |
| ¿Histórico? | No | No | **Sí** |
| ¿Acceso hoy? | Sí | Sí | **No** |

Una forma de recordarlo:

> Pedir libros por la ventanilla, de a cien (**REST paginada**). Pedirle al
> bibliotecario el inventario completo y volver en veinte minutos por el archivo
> (**Reports API**). Recibir cada noche una copia del catálogo con todo el
> histórico de préstamos (**Canvas Data 2**).

Las dos primeras son la misma biblioteca y el mismo carné. La tercera es un
convenio aparte.

---

## 4. Con el warehouse, ¿de dónde leen los scripts?

**Respuesta corta: depende del script, y el criterio no es la preferencia sino la
frescura del dato.** Los tres casos:

### 4.1 Los 9 scripts que escriben → API, siempre

No hay alternativa: el warehouse es un archivo DuckDB local. No matricula a
nadie. Toda escritura va contra Canvas por REST.

Pero hay un matiz que cambia mucho las cosas: **un script de escritura hace dos
trabajos, y solo uno de ellos tiene que ir a la API.**

```
1. Averiguar sobre qué actuar   →  ¿qué NRC hijos tiene esta máster?
                                   ¿existe este PIDM? ¿ya está matriculado?
                                   ← esto puede salir del warehouse

2. Actuar                       →  POST /courses/{id}/enrollments
                                   ← esto solo puede ir a la API
```

Hoy la fase 1 se hace paginando la API, y suele ser la parte lenta. Resolverla
contra el warehouse hace el **dry-run casi instantáneo** y reduce el consumo de
cuota drásticamente — pero con una condición: la validación final, la que decide
si se escribe o no, tiene que confirmarse contra la API, porque el warehouse
puede tener horas de antigüedad y en ese lapso alguien pudo matricular a mano.

> **Y la verificación posterior a escribir va siempre a la API.** Comprobar
> contra el warehouse que una matrícula recién creada existe es comprobarla
> contra datos anteriores a la escritura: siempre daría el estado previo.

### 4.2 Los scripts de lectura e informes → warehouse

Aquí está el cambio de mayor impacto sobre lo existente, y es el que menciona la
Fase 3 de la hoja de ruta (11 candidatos). Un informe que hoy pagina 1.109 cursos
y cruza tres listas en pandas se convierte en:

```sql
SELECT * FROM rpt_cursos_sin_docente WHERE periodo_nombre = '2026-80';
```

Segundos en vez de minutos, cero consumo de cuota, y —lo más importante— **una
sola definición de "curso sin docente"**, la de `views.sql`, en vez de una por
script.

### 4.3 Los scripts que necesitan el dato de este instante → API

Diagnóstico de un usuario concreto, verificación de una acción recién hecha,
comprobación de un permiso. El warehouse tiene la frescura de su última carga;
para estos casos eso no sirve.

### 4.4 La regla, escrita

> **Para leer, el warehouse es la fuente por defecto. La API es la fuente cuando
> se escribe, cuando se verifica lo escrito, o cuando la respuesta tiene que
> reflejar el estado de este minuto.**

| Tipo de uso | Fuente | Nº aprox. de scripts |
|---|---|---|
| Escritura: el acto de escribir | API REST | 9 |
| Escritura: preparar y validar la corrida | Warehouse + confirmación por API | 9 |
| Informes y auditorías | Warehouse | ~11 |
| Diagnóstico puntual / tiempo real | API REST | ~3 |

### 4.5 El riesgo que introduce este cambio, y cómo cerrarlo

Migrar los informes al warehouse crea una dependencia nueva: **si la carga falló
o no se ejecutó, los informes siguen respondiendo — con datos viejos, y sin
avisar.** Un informe que se equivoca a gritos es un problema; uno que se equivoca
en silencio es peor.

Tres medidas, todas baratas, que conviene implementar *antes* de migrar el primer
script:

1. **Sello de tiempo en la carga.** Que cada tabla `raw_*` lleve la fecha y hora
   del corte. Es una columna.
2. **Que todo informe declare su frescura.** Que cualquier salida lleve impreso
   `Datos al 2026-09-02 06:15`. Si aparece en el Excel, quien lo lee lo ve.
3. **Que el script se niegue si los datos están rancios.** Umbral configurable:
   pasadas N horas, advertir; pasadas M, no ejecutar sin confirmación explícita.

Esto conecta directamente con la tabla `meta_ejecuciones` de la Fase 3: es la
misma información, y conviene diseñarla una sola vez.

---

## 5. Catálogo de diagramas a construir

El documento anterior propone cinco. Aquí está el catálogo completo separado por
dominio, con lo que responde cada uno y su prioridad. **No hay que hacerlos
todos**; la lista sirve para elegir con criterio y para saber qué falta.

Convención sugerida: un archivo por diagrama en `docs/diagramas/`, en **Mermaid**
(texto plano, versionable, GitHub lo renderiza solo), embebido desde el documento
que lo necesite.

### 5.1 Diagramas de arquitectura de software

| # | Diagrama | Responde | Notación | Prioridad |
|---|---|---|---|---|
| S1 | **Contexto (C4-1)** | ¿Quién usa el sistema y con qué se conecta? (Canvas, Banner, Power BI, app de Aulas Máster, usuarios) | Mermaid `graph` | **Alta** |
| S2 | **Contenedores (C4-2)** | ¿De qué piezas ejecutables consta? (CLI, `.exe`, pipeline ELT, DuckDB, Power BI, app web) | Mermaid `graph` | **Alta** |
| S3 | **Componentes de `canvas_toolkit` (C4-3)** | ¿Qué hay dentro de la librería y cómo se relacionan `client`, `warehouse`, `cli`, `operador`, `terms`, `io_utils`, `config`? | Mermaid `graph` | **Alta** |
| S4 | **Secuencia — escritura con dry-run** | ¿Qué pasa exactamente al matricular? ¿Dónde intervienen el `OperadorTemporal` y el diario? | Mermaid `sequenceDiagram` | **Alta** |
| S5 | **Secuencia — extracción por Reports API** | Solicitar informe → sondear estado → descargar → cargar a bronce | Mermaid `sequenceDiagram` | **Alta** |
| S6 | **Dependencias entre paquetes** | ¿Se cumple la regla de que las dependencias apuntan hacia abajo? | Mermaid `graph` | Media |
| S7 | **Despliegue** | ¿Dónde corre cada cosa? (portátil del analista, servidor, GitHub Actions, dónde vive el `.duckdb`) | Mermaid `graph` | Media (**Alta** al automatizar) |
| S8 | **Ciclo de vida de un aula máster** | ZIP del proveedor → aula máster → NRC hijos → publicado. Estados y transiciones | Mermaid `stateDiagram` | Media |
| S9 | **Flujo de trabajo de cambios** | Issue → rama → PR → CI → merge → despliegue | Mermaid `graph` | Baja |
| S10 | **Superficie de escritura / riesgo** | ¿Qué scripts pueden causar daño irreversible y qué salvaguarda tiene cada uno? | Tabla + diagrama | Media |

### 5.2 Diagramas de arquitectura del warehouse

| # | Diagrama | Responde | Notación | Prioridad |
|---|---|---|---|---|
| W1 | **Flujo de datos por capas (linaje)** | ¿Cómo viaja un dato de Canvas al informe? Con nombres reales: `provisioning_csv` → `raw_*` → `dim_*`/`fact_*` → `rpt_*` → Power BI | Mermaid `graph LR` | **Alta** |
| W2 | **Esquema en estrella de `fact_matricula`** | ¿Cuál es el grano del hecho y qué dimensiones lo describen? | Mermaid `erDiagram` | **Alta** |
| W3 | **Modelo entidad-relación completo** | ¿Cómo se relacionan todas las tablas, con claves y cardinalidades? | Mermaid `erDiagram` | **Alta** |
| W4 | **Mapa fuente → bronce** | ¿Qué informe de Canvas alimenta cada tabla `raw_*` y qué columnas se usan? | Tabla + Mermaid | Media |
| W5 | **Matriz de bus** (procesos de negocio × dimensiones) | ¿Qué procesos están modelados y cuáles faltan? ¿Qué dimensiones son compartidas? | Tabla | **Alta** |
| W6 | **Orquestación y dependencias de refresco** | ¿Qué corre, en qué orden, y qué depende de qué? | Mermaid `graph` | Media (**Alta** al automatizar) |
| W7 | **Linaje a nivel de columna** | ¿De qué campo crudo sale cada campo de un informe? | Generado | Baja (gratis si un día se adopta dbt) |
| W8 | **Ciclo de vida y retención del dato** | ¿Qué se guarda, cuánto tiempo, con qué cortes históricos? | Mermaid `graph` | Media |
| W9 | **Diccionario de datos** (no es diagrama, pero pertenece aquí) | ¿Qué significa cada campo y quién es su dueño? | Tabla | **Alta** |

### 5.3 Si solo se van a hacer seis

**S1, S2, W1, W3, S4, S5.** Con esos seis, alguien nuevo entiende qué es el
sistema, de qué piezas consta, cómo fluye el dato, cómo están modeladas las
tablas y cómo funcionan los dos flujos críticos (escribir y extraer). Todo lo
demás es refinamiento.

### 5.4 Dos notas de método

- **W5 (matriz de bus) es la pieza más subestimada de la lista.** No es un
  dibujo: es una tabla de procesos de negocio (matrícula, calificación,
  actividad, acceso) contra dimensiones (periodo, curso, usuario, cuenta), con
  una marca donde el proceso ya está modelado. En cinco minutos muestra qué
  tiene el warehouse y, sobre todo, **qué le falta y en qué orden construirlo**.
  Es una herramienta de planeación, no de documentación.
- **Un diagrama que no se actualiza miente**, y es peor que no tenerlo porque se
  le cree. Por eso Mermaid en el repo y no una herramienta de dibujo: si el
  diagrama vive junto al código, se revisa en el mismo PR que lo invalida.

---

## 6. Qué es un dry-run

### 6.1 La definición

**Dry-run** —"corrida en seco", "simulación", "ensayo"— es ejecutar un proceso
**completo excepto la parte que causa efectos**. El programa lee la entrada, la
valida, resuelve identificadores, decide qué haría con cada fila y lo reporta;
pero en el momento de escribir, no escribe.

El término viene de los simulacros: el cuerpo de bomberos que ensaya el
procedimiento entero sin abrir el agua. Todo el ejercicio ocurre; solo el efecto
se suprime.

### 6.2 Cómo está implementado aquí

No es teoría en este proyecto: ya funciona. En `canvas_toolkit/cli.py:75`:

```
¿Cómo deseas ejecutar el proceso?
  1) 🧪 Simulación (dry-run) — valida todo, sin hacer cambios en Canvas
  2) 🚀 Ejecución real — aplica los cambios en Canvas
```

Y la opción 2 exige además una confirmación escrita. En
`canvas_toolkit/operador.py:215`, el punto exacto donde se corta:

```python
if self.dry_run:
    return None, "simulación: no se matricula"

entrada = self.diario.anotar(course_id, sis)
respuesta = self.client.post(f"courses/{course_id}/enrollments", ...)
```

Nótese *dónde* está el corte: **después** de haber resuelto el curso, después de
haber comprobado si el usuario ya tenía matrícula previa, e inmediatamente antes
del `POST`. Eso es lo que hace que la simulación valga algo.

### 6.3 Por qué es innegociable en este proyecto

Porque 9 de los 23 scripts escriben en Canvas, sobre decenas o cientos de filas
por corrida, y **Canvas no tiene "deshacer"**. Los errores de este tipo no
producen una cifra equivocada en un informe: producen estudiantes matriculados en
cursos que no les corresponden, o fechas de entrega movidas en un curso en marcha.

El caso de `contents_migration.py` es el más elocuente: Canvas *agrega* contenido
en vez de reemplazarlo, así que migrar sobre un NRC con entregas ya hechas
destruiría trabajo de estudiantes sin forma de recuperarlo. Por eso ese script
tiene, además del dry-run, un bloqueo por entregas.

Un dry-run cuesta una corrida extra. El error que evita puede costar un semestre.

### 6.4 Qué hace que un dry-run sirva de verdad

Cuatro propiedades. Un dry-run que no las cumple da una falsa sensación de
seguridad, que es peor que no tenerlo:

1. **El mismo camino de código.** La simulación debe recorrer exactamente la
   misma lógica que la ejecución real y detenerse solo en el borde (el `POST`,
   `PUT` o `DELETE`). Si el modo simulación toma una rama distinta, no está
   probando lo que va a ocurrir.
2. **Validación real, no imaginada.** Las *lecturas* sí se hacen: resolver el
   curso, comprobar que el PIDM existe, detectar la matrícula previa. Un dry-run
   que no consulta Canvas solo comprueba que el Excel se puede leer.
3. **Un artefacto revisable.** La salida debe ser una lista fila por fila: qué se
   haría, sobre qué objeto y por qué. Eso es lo que permite que alguien la
   apruebe antes de ejecutar — y es exactamente lo que la interfaz web debería
   mostrar (§1.5).
4. **Simulación por defecto.** La ejecución real debe requerir un acto
   deliberado. Ya se cumple: hay que elegir la opción 2 y confirmar.

### 6.5 Lo que un dry-run **no** garantiza

Conviene tenerlo claro para no confiarse:

- Que la escritura no vaya a fallar. Puede haber límites de cuota, permisos que
  Canvas solo evalúa al escribir, o timeouts.
- Que el estado no cambie entre la simulación y la ejecución. Si alguien
  matricula a mano en ese intervalo, la simulación queda obsoleta.
- Que la decisión sea correcta. El dry-run confirma que el programa hará lo que
  el programa cree que debe hacer. Si el Excel de entrada está mal, la simulación
  reportará fielmente el error que se va a cometer.

Por eso el dry-run no es la única defensa. Su complemento es el **diario**
(`DiarioMatriculas`): el registro de lo que sí se hizo, que es lo que permite
deshacer cuando algo salió mal de todos modos. Simulación antes, bitácora
después.

---

## 7. ¿Hace falta una plantilla de ADR?

*(Respuesta a la pregunta; no se ha creado nada.)*

**Sí, pero mínima — y el riesgo real es el contrario al que parece.**

El valor de los ADR no está en el formato: está en el hábito de escribirlos. Una
plantilla con doce secciones garantiza que el tercer ADR nunca se escriba. Una de
cinco campos, que se llena en quince minutos, es la que sobrevive.

### Las dos plantillas estándar

- **Nygard** (la original, 2011): Título · Estado · Contexto · Decisión ·
  Consecuencias. Cuatro campos. Imbatible en simplicidad.
- **MADR** (*Markdown Any Decision Records*): añade explícitamente **Opciones
  consideradas** y los criterios de comparación.

**Recomendación: MADR recortado.** La razón es específica de tu caso: las cuatro
decisiones que tienes pendientes de documentar —DuckDB frente a Postgres, ELT
frente a ETL, Reports API frente a REST paginada, todo como VARCHAR en bronce—
son todas decisiones donde *hubo alternativas reales y la elección no es obvia*.
Un ADR de esos que no registre las opciones descartadas pierde justamente lo que
lo haría útil dentro de dos años. Cinco campos bastan:

> **Contexto y problema** · **Opciones consideradas** · **Decisión** ·
> **Consecuencias** (buenas y malas) · **Estado y fecha**

### Las tres convenciones que importan más que la plantilla

1. **Numeración correlativa e inmutable.**
   `docs/adr/0001-motor-del-warehouse.md`.
2. **Un ADR no se edita: se reemplaza.** Cuando una decisión cambia se escribe un
   ADR nuevo con estado *Aceptado* que enlaza al anterior, y el anterior pasa a
   *Sustituido por ADR-00N*. Editar el viejo borra la historia, que es lo único
   que un ADR aporta. Esta es la convención que casi todo el mundo se salta y la
   que da todo el valor.
3. **Un criterio explícito de cuándo escribir uno.** Si no, o se escriben para
   todo o para nada. Uno razonable: se escribe un ADR cuando la decisión es
   **costosa de revertir**, **afecta a más de un componente**, o **alguien
   preguntará "¿por qué así?" dentro de un año**. Elegir pandas para leer un
   Excel no es un ADR. Elegir el motor del warehouse sí.

No hace falta herramienta (`adr-tools` existe; es innecesario). Un archivo
`docs/adr/0000-plantilla.md` que se copia y se rellena es suficiente.

**Coste total de adoptarlo:** una plantilla de veinte líneas y una hora para
escribir los cuatro ADR retroactivos.

---

## 8. Preguntas que aún no has hecho

Las cinco marcadas con **⚠️** son las que responderías primero si hubiera que
elegir.

### 8.1 ⚠️ Sobre el token: ¿de quién es, y qué pasa si se filtra?

El `.env.example` pide un `ACCESS_TOKEN`. Casi con seguridad es un token personal
tuyo con permisos de administrador. Tres consecuencias que conviene mirar de
frente:

- **Alcance del daño si se filtra.** Ese token puede borrar cursos y
  desmatricular estudiantes de toda la institución. Si viaja dentro de un `.exe`
  distribuido, ya salió de tu control.
- **Continuidad.** Si tu cuenta se desactiva —cambio de rol, vacaciones,
  salida—, todo el pipeline se detiene el mismo día.
- **Auditoría.** Toda acción hecha por cualquiera con ese token queda registrada
  a tu nombre en Canvas.

Preguntas concretas: ¿existe una **cuenta de servicio** institucional para esto?
¿Con qué permisos mínimos? ¿Cuál es el procedimiento de rotación y quién lo
ejecuta? ¿Cuánto tardarías en detectar un uso indebido?

### 8.2 ⚠️ Sobre datos personales: ¿quién responde por el warehouse?

El warehouse contiene nombres, correos, identificadores institucionales y
trayectoria académica de **256.552 personas**, en un archivo DuckDB. Vale la pena
consultar formalmente con la instancia jurídica o de seguridad de la información
de la institución cómo aplica a este caso el régimen colombiano de protección de
datos personales (Ley 1581 de 2012 y su decreto reglamentario), y en particular:

- ¿Quién es el responsable del tratamiento de esos datos: tú, tu área o la
  institución?
- ¿Dónde debe residir el archivo `.duckdb`? Si hoy está en una carpeta
  sincronizada con la nube o en un portátil sin cifrado, esa es una respuesta que
  conviene tener antes de que la pregunte alguien más.
- ¿Qué campos **no** deberían estar en el warehouse? El correo personal y el
  documento de identidad rara vez son necesarios para responder preguntas
  analíticas, y su ausencia reduce el riesgo a coste cero.
- ¿Hay política de retención? ¿Cuánto tiempo se conserva un corte?

Esta pregunta no es burocrática: es la que puede detener el proyecto de golpe si
llega desde fuera antes de que tengas respuesta.

### 8.3 ⚠️ Sobre continuidad: ¿qué pasa si mañana no estás?

El documento anterior mide commits, líneas y pruebas, pero no mide esto, que es
el mayor riesgo del proyecto: **hoy no hay nadie más que pueda operarlo.** No es
un problema de documentación —la hay, y buena—, es que nadie ha ejecutado el
pipeline de principio a fin salvo tú.

Prueba concreta y barata: pídele a alguien del equipo que, siguiendo solo
`docs/getting-started.md`, monte el entorno y ejecute una extracción completa. Lo
que se atasque es la brecha real. Es media jornada y dice más que cualquier
auditoría.

Relacionado: ¿el repositorio está en una cuenta de GitHub personal o
institucional? ¿Quién es su dueño formal?

### 8.4 ⚠️ Sobre el histórico: lo que no captures hoy se pierde para siempre

El warehouse actual es una **fotografía**: se recarga y la anterior desaparece.
Eso significa que hoy no puedes responder "¿cuántos cursos sin docente había hace
tres meses?", y no podrás responderlo dentro de tres meses sobre hoy.

Es la única brecha de la lista con **fecha de caducidad**: cada semana que pasa
sin guardar cortes es una semana de historia que no se recupera. Y la solución
mínima es casi gratis: conservar los ZIP de provisioning con la fecha en el
nombre. Un archivo por corte, unos pocos cientos de megabytes al año. Aunque las
tablas históricas se construyan dentro de seis meses, los datos estarán ahí para
reconstruirlas.

Pregunta abierta de diseño: ¿el warehouse debe volverse historizado (guardar la
evolución de cada registro) o basta con acumular cortes semanales? Lo segundo es
mucho más barato y suele bastar.

### 8.5 ⚠️ Sobre la verdad: cuando Power BI y el sistema oficial no coincidan, ¿cuál manda?

Esta es la pregunta que hunde proyectos de datos, y llega siempre. Alguien de una
decanatura verá "1.240 matriculados" en tu tablero y "1.187" en el reporte
oficial, y la conversación siguiente decidirá si tu plataforma se convierte en
fuente de referencia o en "ese tablero que no cuadra".

Dos cosas que conviene dejar establecidas **antes** de que ocurra:

- **Canvas no es la fuente de verdad de la matrícula. Banner lo es.** Canvas es
  un reflejo de Banner, con retraso y con reglas de sincronización propias. Toda
  cifra de matrícula que salga del warehouse debería declararlo explícitamente:
  *"matrícula según Canvas al 2026-09-02"*, no *"matrícula"*.
- **Las definiciones deben tener dueño.** `views.sql` decide hoy que `'active'` y
  `'concluded'` cuentan como matrícula vigente. Es una decisión de negocio
  escrita en SQL. ¿Quién la aprobó? ¿Coincide con la definición oficial de la
  institución? Si no coincide, mejor descubrirlo ahora.

### 8.6 Sobre pruebas: ¿existe un Canvas de pruebas?

Instructure provee a cada institución entornos **test** y **beta**
(`<institución>.test.instructure.com`, `.beta.instructure.com`), copias de
producción que se refrescan periódicamente, sin coste adicional. Si nadie los
está usando, ahí hay un lugar donde ejecutar los 9 scripts de escritura de
verdad —no en dry-run— sin riesgo alguno. Sería, además, lo que permitiría que
el CI corriera pruebas contra la API real y detectara un cambio de endpoint antes
que un usuario (§2.5).

### 8.7 Sobre la app web de Aulas Máster

Para poder responder bien la pregunta 1 hace falta saber: ¿en qué tecnología está
construida? ¿Quién la mantiene, tú u otro equipo? ¿Cómo autentica a los usuarios
y dónde se despliega? ¿Guarda su propio token de Canvas o usa el del usuario?
¿Reimplementa alguna lógica que también esté en los scripts —por ejemplo, la
migración de contenidos?

Esa última es la más importante: si ya hay lógica duplicada entre la app y los
scripts, unificarla es más urgente que cualquier cosa en la hoja de ruta.

### 8.8 Sobre robustez: ¿qué pasa si una corrida falla a la mitad?

Un script que matricula 300 docentes y muere en el 150 deja el sistema en un
estado intermedio. Las preguntas: ¿se puede volver a ejecutar sin duplicar —es
decir, es idempotente—? ¿Se sabe en qué fila se quedó? ¿El diario permite
reanudar, o solo deshacer? Lo mismo aplica al pipeline del warehouse: si la
descarga del provisioning falla a mitad, ¿la carga a bronce se aborta entera o
deja tablas a medias?

### 8.9 Sobre la entrada: los Excel son el eslabón frágil

Varios scripts dependen de un Excel con columnas de nombre exacto (`PIDM`,
`PERIODO`, `NRC`, `ROL`). Ese archivo lo edita gente a mano. El día que alguien
renombre una columna o deje una fila en blanco, ¿qué pasa: falla con un mensaje
claro, o hace algo raro? ¿Hay validación de esquema de entrada antes de procesar
la primera fila? Es una de las causas más comunes de incidentes en este tipo de
herramientas, y de las más baratas de blindar.

### 8.10 Sobre adopción: ¿quién es el dueño de negocio de esto?

Un proyecto de datos sin un directivo que lo *pida* muere en cuanto su autor se
ocupa de otra cosa. ¿Existe alguien —una decanatura, una vicerrectoría, la
dirección de tecnología— que considere esta plataforma parte de su operación y la
defienda cuando haya que priorizar? Si la respuesta es no, conseguirlo tiene más
impacto sobre el futuro del proyecto que cualquier mejora técnica de la hoja de
ruta.

Relacionado: ¿cómo llegan hoy las solicitudes de cambio, y qué pasa cuando dos
personas piden cosas incompatibles?

### 8.11 Sobre medición: ¿cómo se sabe si esto está funcionando?

La hoja de ruta ya pide medir el ahorro actual, y es lo correcto. Vale la pena
añadir un par de indicadores de operación: cuántas corridas se ejecutan al mes y
cuántas fallan, cuántas personas distintas usan la plataforma, cuánto tarda el
refresco completo, y —el más revelador— cuántas solicitudes manuales siguen
llegándote que *deberían* estar automatizadas.

### 8.12 Sobre propiedad intelectual

Si en algún momento se considera abrir `canvas_toolkit` como proyecto
independiente (Fase 4), hay una pregunta previa: ¿este código se escribió como
parte de tus funciones? En ese caso la titularidad probablemente sea
institucional y publicarlo requiere autorización. Conviene aclararlo antes de
invertir esfuerzo en la idea, no después.

---

## Resumen: qué decidir, y en qué orden

| # | Decisión pendiente | Quién decide | Urgencia |
|---|---|---|---|
| 1 | Cuenta de servicio institucional para el token | Tecnología / tú | **Alta** |
| 2 | Guardar cortes históricos del provisioning | Tú (hoy, sin permiso de nadie) | **Alta** — se pierde con el tiempo |
| 3 | Consultar el régimen de datos personales aplicable | Jurídica / seguridad | **Alta** |
| 4 | Probar que otra persona puede operar el pipeline | Tú + un colega | **Alta** |
| 5 | Regla escrita "warehouse para leer, API para escribir" | Tú | Media |
| 6 | Refactor núcleo/envoltorio en los scripts candidatos a la web | Tú | Media |
| 7 | Plantilla de ADR + los cuatro ADR retroactivos | Tú | Media |
| 8 | Qué scripts se exponen en la app de Aulas Máster | Tú + dueño de la app | Media |
| 9 | Los seis diagramas del conjunto mínimo | Tú | Media |
| 10 | Uso del entorno *test* de Canvas para el CI | Tú | Baja |

**Y las tres respuestas cortas, para tenerlas a mano:**

- **Scripts y app web:** las dos, porque la web es una capa de presentación más,
  no una herramienta rival. La lógica vive en un solo sitio y todas las
  interfaces la llaman.
- **Cambio de LMS:** el plan de respaldo ya existe y se llama arquitectura por
  capas. No construyas una abstracción genérica para un segundo LMS que no
  existe; conserva las claves SIS y escribe el ADR.
- **Warehouse y API:** el warehouse es la fuente por defecto para leer; la API es
  la fuente para escribir, para verificar lo escrito, y cuando la respuesta tiene
  que ser de este minuto.
