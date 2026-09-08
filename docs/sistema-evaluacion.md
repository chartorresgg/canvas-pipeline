# Catálogo del Sistema de Evaluación

Base de datos de referencia con la distribución de actividades evaluativas
definida por los tres modelos instruccionales vigentes. Es el **"debe ser"**
contra el que más adelante se validarán los cursos reales de Canvas.

Construido el 7 de septiembre de 2026 a partir de los tres PDF oficiales.

---

## Qué contiene

| | |
|---|---|
| Modelos instruccionales | 3 (los tres vigentes simultáneamente) |
| Planes de evaluación | 22 |
| Actividades | 128 |
| Puntaje por plan | 500, en los 22 sin excepción |

## Fuentes

Los tres documentos oficiales, en
`OneDrive/.../0 - Sistemas de Evaluación/`:

| Modelo | Documento |
|---|---|
| `ESCENARIOS_2022` | Sistema de Evaluacion - Modelo por Escenarios - Versión original.pdf |
| `UNIDADES_2023` | Sistema de Evaluacion - Modelo por Unidades - Versión original.pdf |
| `SECUENCIA_2026` | Sistema de evaluación - Modelo por Nueva Secuencia - (2026 Hilary).pdf |

Los demás archivos de esa carpeta (`Excepciones al sistema de evaluación.xlsx`,
`Discriminado de actividades…xlsx`, `Sistema de evaluacion 2025 2.pdf`) quedaron
**fuera de alcance por decisión explícita**. El PDF de 2025-2 no es un cuarto
modelo: los oficiales son los tres de arriba.

---

## El concepto de "plan"

Un **plan** es una tabla de las que aparecen en los PDF: una receta completa e
independiente que dice qué actividades van, en qué semana y con cuántos puntos.
Responde a la pregunta *"¿cuál de todas las tablas del lineamiento me aplica?"*.

El PDF de Nueva Secuencia, por ejemplo, no contiene un sistema de evaluación
sino ocho: uno para pregrado teórico de 8 semanas, otro para el mismo pero
transversal de 16, otro para posgrado de fundamentación, etc. Cada uno es un
plan.

---

## Modelo de datos

```
dim_modelo_evaluacion  (3)         dim_tipo_actividad  (9)
        │                                   │
        │ modelo_id                         │ tipo_id
        ▼                                   │
dim_plan_evaluacion  (22) ──────────────────┤
        │  plan_id                          │
        ├──────────────────┐                │
        ▼                  ▼                ▼
dim_plan_aplicabilidad   fact_actividad_plan  (128)
        (26)
```

### `dim_modelo_evaluacion`
El modelo instruccional y su vigencia. **Los tres conviven hoy en Canvas**: un
curso de 2023 se rige por Unidades aunque exista Secuencia 2026. La validación
tendrá que elegir el modelo por el período del curso, no aplicar el más
reciente a todo.

### `dim_tipo_actividad`
Nueve tipos: cuestionario, entrega, foro, autoevaluación, coevaluación,
heteroevaluación, sustentación, trabajo colaborativo y autogestión. Es la
dimensión que después permitirá emparejar cada actividad con su equivalente en
Canvas (assignment / quiz / discussion_topic).

### `dim_plan_evaluacion`
Los 22 planes, con duración en semanas, si es transversal y el puntaje total.

### `dim_plan_aplicabilidad`
Relación muchos-a-muchos entre plan y (nivel, tipología). **Existe por una
razón concreta:** dos tablas de los PDF sirven a más de una combinación.

- El plan práctico de Unidades 2023 aplica a pregrado **y** posgrado.
- El plan de pregrado de Secuencia 2026 aplica a teórico **y** teórico-práctico.

Las dos alternativas eran peores. Duplicar el plan obligaría a cambiar un
puntaje en dos sitios y confiar en que nadie lo olvide. Marcar `nivel='AMBOS'`
haría que un `WHERE nivel='PREGRADO'` perdiera esos planes **en silencio**, sin
error y sin aviso.

### `fact_actividad_plan`
El detalle: una fila por actividad de cada plan.

Tres columnas de posición conviven porque **cada modelo ordena el curso por un
eje distinto**: Escenarios 2022 por escenario, Unidades 2023 por unidad,
Secuencia 2026 por semana. No es redundancia; es lo que permite comparar un
curso contra cualquiera de los tres.

---

## Decisiones de modelado

**`puntaje = NULL` significa N.A.** Por decisión del área, una actividad de 0
puntos se registra como N.A. Consecuencia: no se distingue "existe en Canvas y
vale cero" (el *Foro general* de Escenarios 2022) de "no tiene nota asignable"
(las actividades formativas). Si el validador llega a necesitar esa diferencia,
se añade una columna; no es irreversible. Hoy `SUM()` ignora los NULL y el
total de 500 cuadra sin excluir nada a mano.

**`alternativa_grupo` para actividades excluyentes.** Dos actividades con el
mismo valor son alternativas: el módulo plantea una **o** la otra, nunca las
dos, y ambas valen lo mismo. Hoy solo lo usa posgrado teórico de Unidades 2023
(entrega de la semana 7 *o* examen final de la semana 8, 250 puntos). Sin este
mecanismo, sumar las dos daría 750 en un plan de 500, y un validador ingenuo
marcaría como incumplido **todo** curso que siga ese plan.

**Convención de nombres en Secuencia 2026.** Toda actividad termina con la
semana entre paréntesis: `Unidad 3 - Actividad de entrega 1 (S12)`. El PDF solo
lo aplica a las tablas transversales; por decisión del área se extiende también
a los módulos de 8 semanas, con su propia numeración (`(S4)`, `(S6)`…). Los
otros dos modelos no tienen convención definida, así que el emparejamiento con
Canvas será más difícil para ellos.

---

## Cómo se carga

```bash
python scripts/07_warehouse/01_cargar_sistema_evaluacion.py
```

Es idempotente: reemplaza las tablas `raw_se_*` y vuelve a crear las vistas.
Al terminar imprime el cuadro de integridad y **devuelve código 1 si alguna
regla falla**, porque un catálogo inconsistente cargado en silencio arrastraría
el error hasta la primera validación contra Canvas.

Los CSV se versionan en git (excepción explícita en `.gitignore` a la regla
global de `*.csv`). Son lineamiento institucional, no llevan datos personales,
y en CSV un cambio de puntaje de 150 a 160 queda en el historial línea a línea
— dentro del `.duckdb`, que es binario e ignorado, sería invisible.

## Vistas disponibles

| Vista | Qué devuelve |
|---|---|
| `rpt_plan_completo` | La tabla completa: actividad con todo su contexto resuelto |
| `rpt_plan_pregrado` / `rpt_plan_posgrado` | Cortes por nivel |
| `rpt_plan_escenarios_2022` / `_unidades_2023` / `_secuencia_2026` | Cortes por modelo |
| `rpt_plan_resumen` | Una fila por plan con sus totales |
| `rpt_se_integridad` | Las 14 reglas de consistencia, una fila cada una |

> **Sobre el conteo de filas.** `rpt_plan_completo` devuelve **156** filas, no
> 128. La diferencia es correcta: un plan que aplica a dos combinaciones aparece
> una vez por cada una, porque esa es la pregunta que responde la vista
> ("¿qué le toca a un módulo teórico de pregrado?"). El número de actividades
> distintas sigue siendo 128 y se obtiene de `fact_actividad_plan`.

Los cortes por nivel y por modelo son **vistas, no tablas**. Un puntaje vive en
un solo sitio; separarlos físicamente duplicaría el esquema y obligaría a tocar
seis tablas para añadir una columna.

---

## Lo que falta

1. **El mapeo curso → plan.** El catálogo dice cómo *debe ser* un módulo teórico
   de pregrado 2026, pero nada dice **qué cursos de Canvas son** módulos
   teóricos de pregrado. Sin una tabla que resuelva eso (por asignatura o por
   curso, y por período), el catálogo no puede validar nada. Es el siguiente
   paso y el más importante.
2. **Las excepciones.** Hay cursos autorizados a desviarse del lineamiento
   (`Excepciones al sistema de evaluación.xlsx`). Sin registrarlas, el informe
   se llenará de falsos positivos y dejará de leerse.
3. **El script validador**, que compara Canvas contra este catálogo.
4. **Alias de nombres** para Escenarios 2022 y Unidades 2023, que no tienen
   convención y donde el nombre en Canvas puede no coincidir con el lineamiento.

## Verificaciones pendientes contra los PDF

Dos puntos que se reconstruyeron por inferencia y conviene confirmar a ojo:

- **Semanas de Secuencia 2026, plan de 8 semanas.** La columna quedó
  desalineada al extraer el texto del PDF. Se reconstruyó como 1, 2, 4, 4, 6,
  7, 8, 8 cruzándola con la tabla transversal, donde cada semana es exactamente
  el doble. El cruce es consistente y fue confirmado, pero como la semana ahora
  forma parte del *nombre* de la actividad, un error ahí rompería el
  emparejamiento en todos los módulos de 8 semanas.
- **Unidad y escenario de los planes por proyectos** (`ESC22-PRE-PROY`,
  `ESC22-POS-PROY`). El PDF entrelaza las columnas de forma que la asignación
  no es recuperable del texto. Esas ocho filas tienen `unidad`,
  `escenario_inicio` y `escenario_fin` en NULL, deliberadamente: es preferible
  un vacío honesto a un dato inventado. El puntaje y el nombre sí son exactos.
