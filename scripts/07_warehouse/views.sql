-- Capa de transformación del warehouse de Canvas.
--
-- Las tablas raw_* son los CSV del provisioning tal cual los entrega Canvas
-- (todo VARCHAR, sin limpiar). Aquí se aplican los criterios de negocio y el
-- tipado, en vistas: cambiar una regla es reescribir este archivo y volver a
-- ejecutarlo, sin descargar nada de Canvas otra vez.
--
-- Convención: dim_* descriptivas, fact_* hechos, rpt_* informes listos para
-- Power BI.

-- ---------------------------------------------------------------------------
-- DIMENSIONES
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW dim_periodo AS
SELECT
    CAST(canvas_term_id AS BIGINT)      AS periodo_id,
    term_id                             AS periodo_sis_id,
    name                                AS periodo_nombre,
    TRY_CAST(start_date AS TIMESTAMP)   AS fecha_inicio,
    TRY_CAST(end_date   AS TIMESTAMP)   AS fecha_fin,
    status                              AS estado,
    -- El nivel no viene como campo: se deduce del nombre, que en la
    -- institución sigue el patrón "... PREGRADO ..." / "... POSGRADO ...".
    CASE
        WHEN upper(name) LIKE '%POSGRADO%' THEN 'POSGRADO'
        WHEN upper(name) LIKE '%PREGRADO%' THEN 'PREGRADO'
        ELSE 'OTRO'
    END                                 AS nivel
FROM raw_terms;

CREATE OR REPLACE VIEW dim_curso AS
SELECT
    CAST(canvas_course_id AS BIGINT)        AS curso_id,
    course_id                               AS curso_sis_id,
    short_name                              AS codigo_corto,
    long_name                               AS nombre_completo,
    -- Regla institucional: el nombre real del curso es lo que sigue al
    -- último '/' del nombre largo.
    trim(regexp_extract(long_name, '([^/]*)$', 1)) AS nombre_curso,
    CAST(canvas_account_id AS BIGINT)       AS cuenta_id,
    CAST(canvas_term_id AS BIGINT)          AS periodo_id,
    status                                  AS estado,
    TRY_CAST(start_date AS TIMESTAMP)       AS fecha_inicio,
    TRY_CAST(end_date   AS TIMESTAMP)       AS fecha_fin
FROM raw_courses;

CREATE OR REPLACE VIEW dim_usuario AS
SELECT
    CAST(canvas_user_id AS BIGINT)          AS usuario_id,
    user_id                                 AS usuario_sis_id,   -- PIDM
    login_id                                AS login,
    first_name                              AS nombres,
    last_name                               AS apellidos,
    trim(coalesce(first_name, '') || ' ' || coalesce(last_name, '')) AS nombre_completo,
    lower(email)                            AS email,
    status                                  AS estado
FROM raw_users;

CREATE OR REPLACE VIEW dim_cuenta AS
SELECT
    CAST(canvas_account_id AS BIGINT)        AS cuenta_id,
    account_id                               AS cuenta_sis_id,
    name                                     AS cuenta_nombre,
    CAST(canvas_parent_id AS BIGINT)         AS cuenta_padre_id,
    status                                   AS estado
FROM raw_accounts;

-- ---------------------------------------------------------------------------
-- HECHOS
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW fact_matricula AS
SELECT
    CAST(canvas_course_id AS BIGINT)  AS curso_id,
    CAST(canvas_user_id   AS BIGINT)  AS usuario_id,
    CAST(canvas_section_id AS BIGINT) AS seccion_id,
    role                              AS rol,
    status                            AS estado,
    -- 'active' y 'concluded' cuentan como matrícula vigente para efectos de
    -- carga académica; 'deleted' e 'inactive' no.
    (status IN ('active', 'concluded')) AS es_vigente
FROM raw_enrollments;

-- ---------------------------------------------------------------------------
-- INFORMES (listos para Power BI)
-- ---------------------------------------------------------------------------

-- Matrículas con todo el contexto resuelto: la tabla ancha que reemplaza el
-- cruce manual de varios CSV descargados por separado.
CREATE OR REPLACE VIEW rpt_matriculas AS
SELECT
    p.periodo_nombre,
    p.nivel,
    c.curso_sis_id,
    c.nombre_curso,
    c.estado          AS estado_curso,
    a.cuenta_nombre   AS facultad,
    u.usuario_sis_id,
    u.nombre_completo AS estudiante,
    u.email,
    m.rol,
    m.estado          AS estado_matricula
FROM fact_matricula m
JOIN dim_curso   c ON c.curso_id   = m.curso_id
JOIN dim_usuario u ON u.usuario_id = m.usuario_id
LEFT JOIN dim_periodo p ON p.periodo_id = c.periodo_id
LEFT JOIN dim_cuenta  a ON a.cuenta_id  = c.cuenta_id
WHERE m.es_vigente;

-- Tamaño de cada curso por rol: detecta cursos sin docente o sin estudiantes.
--
-- Dos trampas de SQL que esta vista evita a propósito:
--   1. Se agrupa por la lista explícita de columnas, no con GROUP BY ALL: con
--      ALL, DuckDB incluiría en el agrupamiento cualquier columna añadida
--      después al SELECT y el conteo dejaría de ser "por curso" en silencio.
--   2. El total usa count(m.curso_id), no count(*): en un LEFT JOIN sin
--      coincidencias sigue existiendo una fila (la del curso), así que
--      count(*) devolvería 1 para un curso con cero matrículas.
CREATE OR REPLACE VIEW rpt_cursos_resumen AS
SELECT
    p.periodo_nombre,
    p.nivel,
    c.curso_id,
    c.curso_sis_id,
    c.nombre_curso,
    c.estado AS estado_curso,
    a.cuenta_nombre AS facultad,
    count(*) FILTER (WHERE m.rol = 'student') AS estudiantes,
    count(*) FILTER (WHERE m.rol = 'teacher') AS docentes,
    count(*) FILTER (WHERE m.rol = 'ta')      AS monitores,
    count(m.curso_id)                         AS matriculas_totales
FROM dim_curso c
LEFT JOIN fact_matricula m ON m.curso_id = c.curso_id AND m.es_vigente
LEFT JOIN dim_periodo p ON p.periodo_id = c.periodo_id
LEFT JOIN dim_cuenta  a ON a.cuenta_id  = c.cuenta_id
GROUP BY
    p.periodo_nombre, p.nivel, c.curso_id, c.curso_sis_id,
    c.nombre_curso, c.estado, a.cuenta_nombre;

-- Control de calidad: cursos activos con estudiantes pero sin docente.
--
-- La condición "hay al menos un docente en toda la carga" no es decorativa:
-- el provisioning admite filtrar por rol, y si se descargó solo con
-- matrículas de estudiantes, TODOS los cursos aparecerían aquí como si no
-- tuvieran docente. En ese caso la vista devuelve 0 filas — que es lo
-- honesto: no hay datos para afirmarlo — en vez de un falso positivo masivo.
CREATE OR REPLACE VIEW rpt_cursos_sin_docente AS
SELECT periodo_nombre, nivel, curso_sis_id, nombre_curso, facultad, estudiantes
FROM rpt_cursos_resumen
WHERE docentes = 0
  AND estudiantes > 0
  AND estado_curso = 'active'
  AND EXISTS (SELECT 1 FROM fact_matricula WHERE rol = 'teacher')
ORDER BY estudiantes DESC;

-- Carga académica por docente.
CREATE OR REPLACE VIEW rpt_carga_docente AS
SELECT
    p.periodo_nombre,
    u.usuario_sis_id,
    u.nombre_completo AS docente,
    u.email,
    count(DISTINCT c.curso_id) AS cursos_asignados,
    count(*) FILTER (WHERE m.rol = 'teacher') AS asignaciones
FROM fact_matricula m
JOIN dim_usuario u ON u.usuario_id = m.usuario_id
JOIN dim_curso   c ON c.curso_id   = m.curso_id
LEFT JOIN dim_periodo p ON p.periodo_id = c.periodo_id
WHERE m.rol = 'teacher' AND m.es_vigente
GROUP BY p.periodo_nombre, u.usuario_sis_id, u.nombre_completo, u.email
ORDER BY cursos_asignados DESC;
