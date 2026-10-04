# Modelo de datos del warehouse

Qué tablas y vistas hay en `data/warehouse/canvas.duckdb`, qué representa
cada fila y cómo se relacionan. La definición ejecutable es
[`canvas_warehouse/sql/views.sql`](../../canvas_warehouse/sql/views.sql); si
este documento y el SQL no coinciden, manda el SQL.

El catálogo del Sistema de Evaluación tiene su propio modelo, descrito en
[sistema-evaluacion.md](sistema-evaluacion.md).

---

## Capas

Patrón medallion: cada capa lee solo de la anterior.

```mermaid
flowchart LR
    subgraph bronce["Bronce · raw_* (tablas)"]
        ru[raw_users]
        rc[raw_courses]
        re[raw_enrollments]
        rt[raw_terms]
        ra[raw_accounts]
        rs[raw_sections]
        rad[raw_admins]
    end
    subgraph plata["Plata · dim_* / fact_* (vistas)"]
        du[dim_usuario]
        dl[dim_login]
        dc[dim_curso]
        dp[dim_periodo]
        dcu[dim_cuenta]
        fm[fact_matricula]
    end
    subgraph oro["Oro · rpt_* (vistas)"]
        rm[rpt_matriculas]
        rcr[rpt_cursos_resumen]
        rsd[rpt_cursos_sin_docente]
        rcd[rpt_carga_docente]
    end
    ru --> du
    ru --> dl
    rc --> dc
    rt --> dp
    ra --> dcu
    re --> fm
    du & dc & dp & dcu & fm --> rm
    dc & dp & dcu & fm --> rcr
    rcr --> rsd
    du & dc & dp & fm --> rcd
```

| Capa | Objetos | Qué garantiza |
|---|---|---|
| Bronce | `raw_*` | El CSV de Canvas tal cual, todo `VARCHAR`. Sirve para auditar de dónde salió una cifra |
| Plata | `dim_*`, `fact_*` | Tipos correctos, nombres en español y reglas de negocio aplicadas |
| Oro | `rpt_*` | Tablas anchas listas para consultar o llevar a Power BI, sin joins |

Solo las `raw_*` son tablas; todo lo demás son **vistas**, que se recalculan
al consultarlas. Por eso cambiar una regla es reaplicar `views.sql`, sin
recargar datos.

`raw_sections` y `raw_admins` se cargan pero todavía no alimentan ninguna
vista.

---

## Relaciones

```mermaid
erDiagram
    dim_periodo ||--o{ dim_curso : "periodo_id"
    dim_cuenta  ||--o{ dim_curso : "cuenta_id"
    dim_cuenta  ||--o{ dim_cuenta : "cuenta_padre_id"
    dim_curso   ||--o{ fact_matricula : "curso_id"
    dim_usuario ||--o{ fact_matricula : "usuario_id"
    dim_usuario ||--|{ dim_login : "usuario_id"

    dim_periodo {
        BIGINT periodo_id PK
        VARCHAR periodo_sis_id
        VARCHAR periodo_nombre
        TIMESTAMP fecha_inicio
        TIMESTAMP fecha_fin
        VARCHAR estado
        VARCHAR nivel
    }
    dim_cuenta {
        BIGINT cuenta_id PK
        VARCHAR cuenta_sis_id
        VARCHAR cuenta_nombre
        BIGINT cuenta_padre_id FK
        VARCHAR estado
    }
    dim_curso {
        BIGINT curso_id PK
        VARCHAR curso_sis_id
        VARCHAR codigo_corto
        VARCHAR nombre_completo
        VARCHAR nombre_curso
        BIGINT cuenta_id FK
        BIGINT periodo_id FK
        VARCHAR estado
        TIMESTAMP fecha_inicio
        TIMESTAMP fecha_fin
    }
    dim_usuario {
        BIGINT usuario_id PK
        VARCHAR usuario_sis_id
        VARCHAR login
        VARCHAR nombres
        VARCHAR apellidos
        VARCHAR nombre_completo
        VARCHAR email
        VARCHAR estado
        BIGINT cantidad_logins
    }
    dim_login {
        BIGINT usuario_id FK
        VARCHAR usuario_sis_id
        VARCHAR login
        VARCHAR email
        VARCHAR estado
        BOOLEAN es_pidm
    }
    fact_matricula {
        BIGINT curso_id FK
        BIGINT usuario_id FK
        BIGINT seccion_id
        VARCHAR rol
        VARCHAR estado
        BOOLEAN es_vigente
    }
```

Las claves son los IDs internos de Canvas (`*_id`). Los `*_sis_id` son los
códigos institucionales (el PIDM en usuarios) y se quedan como `VARCHAR`: son
identificadores, y como número perderían los ceros a la izquierda.

---

## Vistas

La **granularidad** es qué representa una fila. Es lo primero que hay que
saber antes de sumar o contar: contar filas de `fact_matricula` no es contar
personas.

### Dimensiones

| Vista | Una fila es… | Origen | Notas |
|---|---|---|---|
| `dim_periodo` | Un período académico | `raw_terms` | `nivel` se deduce del nombre (ver reglas) |
| `dim_curso` | Un curso | `raw_courses` | `nombre_curso` se extrae de `nombre_completo` (ver reglas) |
| `dim_usuario` | Una persona (un usuario de Canvas) | `raw_users` | Si la persona tiene varios logins, se elige uno (ver reglas). `cantidad_logins` dice cuántos tiene |
| `dim_login` | Un login (cuenta de acceso) | `raw_users` | Todos los logins, tal como los trae Canvas. `es_pidm` marca los SIS ID numéricos |
| `dim_cuenta` | Una cuenta o subcuenta (facultad) | `raw_accounts` | `cuenta_padre_id` forma el árbol de subcuentas |

### Hechos

| Vista | Una fila es… | Notas |
|---|---|---|
| `fact_matricula` | Una matrícula: usuario × curso × sección × rol | Una persona con dos roles en un curso tiene dos filas. `es_vigente` marca las que cuentan |

### Informes

| Vista | Una fila es… | Para qué |
|---|---|---|
| `rpt_matriculas` | Una matrícula vigente, con todo el contexto | Reemplaza el cruce manual de varios CSV |
| `rpt_cursos_resumen` | Un curso, con conteos por rol | Detectar cursos sin docente o sin estudiantes |
| `rpt_cursos_sin_docente` | Un curso activo con estudiantes y sin docente | Control de calidad antes del inicio de clases |
| `rpt_carga_docente` | Un docente en un período | Carga académica: cursos asignados por docente |

---

## Reglas de negocio

Son criterios institucionales, no datos de Canvas. Si alguno no coincide con
el del área, se corrige en `views.sql` y se reaplica; Python no se toca.

| Regla | Dónde | Criterio |
|---|---|---|
| Nivel del período | `dim_periodo.nivel` | `POSGRADO` si el nombre contiene "POSGRADO", `PREGRADO` si contiene "PREGRADO", si no `OTRO` |
| Nombre real del curso | `dim_curso.nombre_curso` | Lo que sigue al último `/` del nombre largo |
| Matrícula vigente | `fact_matricula.es_vigente` | Estado `active` o `concluded`; `deleted` e `inactive` no cuentan |
| Login que representa a la persona | `dim_usuario` | `users.csv` trae una fila por login. Se elige el de SIS ID numérico (PIDM); si no decide, el activo; si tampoco, el primero en orden alfabético. Decidido el 3-oct-2026 a falta de un lineamiento institucional: hay personas con cuentas de estudiante y docente, o de administrativo y docente |
| Sin falso positivo | `rpt_cursos_sin_docente` | Si la carga no trae ningún docente, devuelve 0 filas en vez de marcar toda la institución |

### Dos trampas de SQL que las vistas evitan

`rpt_cursos_resumen` lo explica en su comentario; se repiten aquí porque son
errores comunes:

1. **`count(*)` con `LEFT JOIN`.** Un curso sin matrículas sigue produciendo
   una fila (la del curso), así que `count(*)` devolvería 1. Se cuenta una
   columna de la tabla unida: `count(m.curso_id)`.
2. **`GROUP BY ALL`.** Agrupa por todas las columnas no agregadas del
   `SELECT`; si después alguien añade una columna, el conteo deja de ser "por
   curso" sin que nada avise. Se agrupa por la lista explícita.

---

## Consultas de ejemplo

```sql
-- Cursos activos sin docente asignado
SELECT * FROM rpt_cursos_sin_docente;

-- Estudiantes por facultad
SELECT facultad, sum(estudiantes) AS total
FROM rpt_cursos_resumen
GROUP BY facultad
ORDER BY total DESC;

-- Docentes con más de 5 cursos
SELECT docente, cursos_asignados
FROM rpt_carga_docente
WHERE cursos_asignados > 5;

-- Personas distintas matriculadas por nivel (no matrículas: personas)
SELECT p.nivel, count(DISTINCT m.usuario_id) AS personas
FROM fact_matricula m
JOIN dim_curso   c ON c.curso_id   = m.curso_id
JOIN dim_periodo p ON p.periodo_id = c.periodo_id
WHERE m.es_vigente
GROUP BY p.nivel;
```
