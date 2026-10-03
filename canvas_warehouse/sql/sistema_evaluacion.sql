-- Capa de transformación del catálogo del Sistema de Evaluación.
--
-- Las tablas raw_se_* son los CSV de data/00_sistema_evaluacion tal cual, en
-- VARCHAR, igual que el resto del warehouse (ver loader.py: el tipado se
-- aplica aquí, donde se sabe qué significa cada columna).
--
-- A diferencia de raw_courses/raw_users, estos CSV no salen de Canvas: son la
-- transcripción de los tres PDF oficiales de lineamiento, mantenida a mano y
-- versionada en git. Son el "debe ser" contra el que después se compararán
-- los cursos reales.
--
-- Convención: dim_* descriptivas, fact_* hechos, rpt_* informes listos para
-- consumir. Los planes separados por nivel y por modelo son VISTAS sobre la
-- misma tabla, nunca copias: un puntaje vive en un solo sitio.

-- ---------------------------------------------------------------------------
-- DIMENSIONES
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW dim_modelo_evaluacion AS
SELECT
    modelo_id,
    nombre                          AS modelo_nombre,
    CAST(anio AS INTEGER)           AS anio,
    CAST(vigencia_desde AS INTEGER) AS vigencia_desde,
    -- NULL = sigue vigente. Los tres modelos conviven hoy en Canvas: un curso
    -- de 2023 se rige por Unidades aunque exista Secuencia 2026, así que la
    -- validación tendrá que elegir el modelo por el período del curso y no
    -- aplicar el más reciente a todo.
    CAST(vigencia_hasta AS INTEGER) AS vigencia_hasta,
    documento_fuente,
    convencion_nombre
FROM raw_se_modelo_evaluacion;

CREATE OR REPLACE VIEW dim_tipo_actividad AS
SELECT
    tipo_id,
    nombre      AS tipo_nombre,
    descripcion AS tipo_descripcion
FROM raw_se_tipo_actividad;

CREATE OR REPLACE VIEW dim_plan_evaluacion AS
SELECT
    plan_id,
    modelo_id,
    nombre_plan,
    CAST(duracion_semanas AS INTEGER) AS duracion_semanas,
    CAST(es_transversal AS BOOLEAN)   AS es_transversal,
    CAST(puntaje_total AS INTEGER)    AS puntaje_total,
    nota
FROM raw_se_plan_evaluacion;

-- Relación muchos-a-muchos entre plan y (nivel, tipología).
--
-- Existe porque dos tablas de los PDF sirven a más de una combinación: el plan
-- práctico de Unidades 2023 aplica a pregrado Y posgrado, y el plan de
-- pregrado de Secuencia 2026 aplica a teórico Y teórico-práctico. Declararlo
-- aquí evita las dos malas salidas: duplicar el plan (y tener que acordarse de
-- cambiar un puntaje en dos sitios) o marcar nivel='AMBOS' (que haría que un
-- WHERE nivel='PREGRADO' perdiera esos planes en silencio).
CREATE OR REPLACE VIEW dim_plan_aplicabilidad AS
SELECT
    plan_id,
    nivel,
    tipologia
FROM raw_se_plan_aplicabilidad;

-- ---------------------------------------------------------------------------
-- HECHOS
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW fact_actividad_plan AS
SELECT
    actividad_id,
    plan_id,
    CAST(orden AS INTEGER)            AS orden,
    nombre_actividad,
    CAST(unidad AS INTEGER)           AS unidad,
    -- Escenarios 2022 ordena el curso por escenario; Secuencia 2026 por
    -- semana; Unidades 2023 solo por unidad. Las tres columnas conviven y
    -- cada modelo llena las suyas: no es redundancia, es que el eje de
    -- organización cambió entre modelos y hay que poder comparar contra
    -- cualquiera de ellos.
    CAST(escenario_inicio AS INTEGER) AS escenario_inicio,
    CAST(escenario_fin AS INTEGER)    AS escenario_fin,
    CAST(semana_inicio AS INTEGER)    AS semana_inicio,
    CAST(semana_fin AS INTEGER)       AS semana_fin,
    tipo_id,
    -- NULL = N.A. Por decisión del área, una actividad de 0 puntos se registra
    -- como N.A.: no se distingue "existe en Canvas y vale cero" de "no tiene
    -- nota asignable". Si algún día el validador necesita esa diferencia,
    -- habrá que añadir una columna; hoy SUM() ignora los NULL y el total de
    -- 500 cuadra sin excluir nada a mano.
    CAST(puntaje AS INTEGER)          AS puntaje,
    CAST(preguntas_min AS INTEGER)    AS preguntas_min,
    CAST(preguntas_max AS INTEGER)    AS preguntas_max,
    modalidad,
    -- Dos actividades con el mismo alternativa_grupo son excluyentes: el
    -- módulo plantea una U otra, nunca las dos, y ambas valen lo mismo. Hoy
    -- solo lo usa posgrado teórico de Unidades 2023 (entrega S7 o examen S8).
    alternativa_grupo,
    descripcion
FROM raw_se_actividad_plan;

-- ---------------------------------------------------------------------------
-- APOYO
-- ---------------------------------------------------------------------------

-- Puntaje que cuenta de verdad para el total del plan.
--
-- Las actividades excluyentes comparten puntaje: sumarlas las dos daría 750 en
-- un plan de 500. Aquí cada grupo de alternativas aporta una sola vez.
CREATE OR REPLACE VIEW v_puntaje_efectivo AS
SELECT
    plan_id,
    COALESCE(alternativa_grupo, actividad_id) AS grupo_puntaje,
    max(puntaje)                              AS puntaje
FROM fact_actividad_plan
GROUP BY 1, 2;

-- ---------------------------------------------------------------------------
-- INFORMES
-- ---------------------------------------------------------------------------

-- La tabla completa: una fila por actividad con todo su contexto resuelto.
-- Es la vista sobre la que se apoyan todas las demás.
CREATE OR REPLACE VIEW rpt_plan_completo AS
SELECT
    m.modelo_id,
    m.modelo_nombre,
    m.anio                AS modelo_anio,
    a2.nivel,
    a2.tipologia,
    p.plan_id,
    p.nombre_plan,
    p.duracion_semanas,
    p.es_transversal,
    p.puntaje_total       AS plan_puntaje_total,
    f.orden,
    f.actividad_id,
    f.nombre_actividad,
    f.unidad,
    f.escenario_inicio,
    f.escenario_fin,
    f.semana_inicio,
    f.semana_fin,
    t.tipo_id,
    t.tipo_nombre,
    f.puntaje,
    f.puntaje IS NULL     AS es_na,
    f.preguntas_min,
    f.preguntas_max,
    f.modalidad,
    f.alternativa_grupo,
    f.descripcion,
    m.documento_fuente,
    m.convencion_nombre
FROM fact_actividad_plan f
JOIN dim_plan_evaluacion    p  ON p.plan_id  = f.plan_id
JOIN dim_modelo_evaluacion  m  ON m.modelo_id = p.modelo_id
JOIN dim_tipo_actividad     t  ON t.tipo_id  = f.tipo_id
JOIN dim_plan_aplicabilidad a2 ON a2.plan_id = p.plan_id;

-- Cortes por nivel. Un plan que aplica a los dos niveles aparece en ambas
-- vistas, que es justo lo que se espera de él.
CREATE OR REPLACE VIEW rpt_plan_pregrado AS
SELECT * FROM rpt_plan_completo WHERE nivel = 'PREGRADO';

CREATE OR REPLACE VIEW rpt_plan_posgrado AS
SELECT * FROM rpt_plan_completo WHERE nivel = 'POSGRADO';

-- Cortes por modelo instruccional.
CREATE OR REPLACE VIEW rpt_plan_escenarios_2022 AS
SELECT * FROM rpt_plan_completo WHERE modelo_id = 'ESCENARIOS_2022';

CREATE OR REPLACE VIEW rpt_plan_unidades_2023 AS
SELECT * FROM rpt_plan_completo WHERE modelo_id = 'UNIDADES_2023';

CREATE OR REPLACE VIEW rpt_plan_secuencia_2026 AS
SELECT * FROM rpt_plan_completo WHERE modelo_id = 'SECUENCIA_2026';

-- Resumen por plan: una fila por plan con sus totales.
CREATE OR REPLACE VIEW rpt_plan_resumen AS
SELECT
    p.plan_id,
    m.modelo_id,
    m.modelo_nombre,
    p.nombre_plan,
    p.duracion_semanas,
    p.es_transversal,
    string_agg(DISTINCT a2.nivel,     ', ') AS niveles,
    string_agg(DISTINCT a2.tipologia, ', ') AS tipologias,
    (SELECT count(*) FROM fact_actividad_plan f
      WHERE f.plan_id = p.plan_id)          AS total_actividades,
    (SELECT count(*) FROM fact_actividad_plan f
      WHERE f.plan_id = p.plan_id AND f.puntaje IS NULL)
                                            AS actividades_na,
    p.puntaje_total                         AS puntaje_declarado,
    (SELECT COALESCE(sum(e.puntaje), 0) FROM v_puntaje_efectivo e
      WHERE e.plan_id = p.plan_id)          AS puntaje_calculado,
    p.nota
FROM dim_plan_evaluacion p
JOIN dim_modelo_evaluacion  m  ON m.modelo_id = p.modelo_id
JOIN dim_plan_aplicabilidad a2 ON a2.plan_id  = p.plan_id
GROUP BY p.plan_id, m.modelo_id, m.modelo_nombre, p.nombre_plan,
         p.duracion_semanas, p.es_transversal, p.puntaje_total, p.nota;

-- ---------------------------------------------------------------------------
-- INTEGRIDAD
-- ---------------------------------------------------------------------------

-- DuckDB no aplica claves foráneas sobre vistas, así que las reglas del modelo
-- se comprueban aquí. Una fila por regla; `estado` en 'FALLA' significa que el
-- catálogo quedó inconsistente y no debe usarse para validar nada todavía.
CREATE OR REPLACE VIEW rpt_se_integridad AS
WITH chequeos AS (
    SELECT 'Cada plan suma su puntaje declarado' AS regla,
           count(*) AS incidencias,
           COALESCE(string_agg(plan_id, ', '), '') AS detalle
    FROM rpt_plan_resumen
    WHERE puntaje_calculado <> puntaje_declarado

    UNION ALL
    SELECT 'Toda actividad apunta a un plan existente',
           count(*), COALESCE(string_agg(f.actividad_id, ', '), '')
    FROM fact_actividad_plan f
    LEFT JOIN dim_plan_evaluacion p ON p.plan_id = f.plan_id
    WHERE p.plan_id IS NULL

    UNION ALL
    SELECT 'Toda actividad apunta a un tipo existente',
           count(*), COALESCE(string_agg(f.actividad_id, ', '), '')
    FROM fact_actividad_plan f
    LEFT JOIN dim_tipo_actividad t ON t.tipo_id = f.tipo_id
    WHERE t.tipo_id IS NULL

    UNION ALL
    SELECT 'Todo plan apunta a un modelo existente',
           count(*), COALESCE(string_agg(p.plan_id, ', '), '')
    FROM dim_plan_evaluacion p
    LEFT JOIN dim_modelo_evaluacion m ON m.modelo_id = p.modelo_id
    WHERE m.modelo_id IS NULL

    UNION ALL
    SELECT 'Todo plan declara al menos un nivel y tipología',
           count(*), COALESCE(string_agg(p.plan_id, ', '), '')
    FROM dim_plan_evaluacion p
    LEFT JOIN dim_plan_aplicabilidad a2 ON a2.plan_id = p.plan_id
    WHERE a2.plan_id IS NULL

    UNION ALL
    SELECT 'Todo plan tiene al menos una actividad',
           count(*), COALESCE(string_agg(p.plan_id, ', '), '')
    FROM dim_plan_evaluacion p
    WHERE NOT EXISTS (SELECT 1 FROM fact_actividad_plan f
                       WHERE f.plan_id = p.plan_id)

    UNION ALL
    SELECT 'Los identificadores de actividad son únicos',
           count(*), COALESCE(string_agg(actividad_id, ', '), '')
    FROM (SELECT actividad_id FROM fact_actividad_plan
           GROUP BY actividad_id HAVING count(*) > 1)

    UNION ALL
    SELECT 'Los identificadores de plan son únicos',
           count(*), COALESCE(string_agg(plan_id, ', '), '')
    FROM (SELECT plan_id FROM raw_se_plan_evaluacion
           GROUP BY plan_id HAVING count(*) > 1)

    UNION ALL
    SELECT 'La semana cae dentro de la duración del plan',
           count(*), COALESCE(string_agg(f.actividad_id, ', '), '')
    FROM fact_actividad_plan f
    JOIN dim_plan_evaluacion p ON p.plan_id = f.plan_id
    WHERE f.semana_fin IS NOT NULL AND f.semana_fin > p.duracion_semanas

    UNION ALL
    SELECT 'El rango de semanas no está invertido',
           count(*), COALESCE(string_agg(actividad_id, ', '), '')
    FROM fact_actividad_plan
    WHERE semana_inicio IS NOT NULL AND semana_fin IS NOT NULL
      AND semana_inicio > semana_fin

    UNION ALL
    SELECT 'El rango de escenarios no está invertido',
           count(*), COALESCE(string_agg(actividad_id, ', '), '')
    FROM fact_actividad_plan
    WHERE escenario_inicio IS NOT NULL AND escenario_fin IS NOT NULL
      AND escenario_inicio > escenario_fin

    UNION ALL
    SELECT 'La modalidad está en el dominio permitido',
           count(*), COALESCE(string_agg(actividad_id, ', '), '')
    FROM fact_actividad_plan
    WHERE modalidad IS NOT NULL
      AND modalidad NOT IN ('INDIVIDUAL', 'GRUPAL', 'AMBAS')

    UNION ALL
    SELECT 'El nivel está en el dominio permitido',
           count(*), COALESCE(string_agg(plan_id, ', '), '')
    FROM dim_plan_aplicabilidad
    WHERE nivel NOT IN ('PREGRADO', 'POSGRADO')

    UNION ALL
    -- Un grupo de alternativas con puntajes distintos significaría que elegir
    -- una u otra cambia la nota máxima del módulo. El lineamiento no lo
    -- permite: las dos opciones valen lo mismo.
    SELECT 'Las alternativas de un mismo grupo valen lo mismo',
           count(*), COALESCE(string_agg(alternativa_grupo, ', '), '')
    FROM (SELECT alternativa_grupo FROM fact_actividad_plan
           WHERE alternativa_grupo IS NOT NULL
           GROUP BY alternativa_grupo
          HAVING count(DISTINCT puntaje) > 1)
)
SELECT
    regla,
    CASE WHEN incidencias = 0 THEN 'OK' ELSE 'FALLA' END AS estado,
    incidencias,
    detalle
FROM chequeos;
