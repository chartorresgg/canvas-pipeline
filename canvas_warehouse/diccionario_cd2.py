"""Genera el Excel del diccionario de datos de Canvas Data 2.

Entregable para tramitar el acceso a CD2 ante Instructure: la matriz de tablas
y campos a habilitar, con una hoja por informe.

La fuente de verdad son los dos documentos de `docs/`:
    - 02_diccionario-datos-canvas-data.md   (catálogo completo)
    - 03_diccionario-campos-seguimiento.md  (recorte de seguimiento)

Este script NO los reemplaza: produce la vista tabular de lo mismo, para quien
necesita marcar ítems en una hoja. Las advertencias van en la columna
`Advertencia` y en la hoja `Críticos`, porque son la parte que no puede
perderse al pasar de prosa a celdas.

Uso:
    python -m canvas_warehouse diccionario-cd2 [-o RUTA]
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Optional, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from canvas_toolkit.io_utils import find_project_root

# ---------------------------------------------------------------------------
# Paleta y estilos
# ---------------------------------------------------------------------------

AZUL = "1F3864"        # encabezados
AZUL_CLARO = "D9E2F3"  # subtítulos y totales
AMBAR = "FFF2CC"       # filas con advertencia
ROJO = "C00000"        # campos críticos
GRIS = "F2F2F2"        # bandas alternas

FUENTE_TITULO = Font(name="Calibri", size=14, bold=True, color=AZUL)
FUENTE_CABECERA = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
FUENTE_NORMAL = Font(name="Calibri", size=10)
FUENTE_MONO = Font(name="Consolas", size=10)
FUENTE_MONO_NEG = Font(name="Consolas", size=10, bold=True)

BORDE = Border(*[Side(style="thin", color="BFBFBF")] * 4)
AJUSTE = Alignment(wrap_text=True, vertical="top")
CENTRO = Alignment(horizontal="center", vertical="center")


# ---------------------------------------------------------------------------
# Datos: el recorte de seguimiento (109 campos, 13 tablas)
#
# Cada fila: (tabla, campo, tipo, para_qué, advertencia)
# La advertencia no vacía marca la fila en ámbar; los seis campos de CRITICOS
# se marcan además en rojo.
# ---------------------------------------------------------------------------

CRITICOS = {
    ("submissions", "posted_at"): "Se reportan notas que el estudiante aún no puede ver.",
    ("submissions", "excused"): "Los estudiantes eximidos entran al promedio como ceros.",
    ("scores", "override_score"): "Se ignora la nota manual del docente: falla justo en los casos revisados a mano.",
    ("assignment_overrides", "due_at_overridden"): "Se reportan vencimientos que Canvas no aplica.",
    ("attachments", "root_attachment_id"): "El almacenamiento se cuenta doble en cursos duplicados.",
    ("attachments", "file_state"): "Se suman archivos borrados que ya no ocupan cuota.",
}

NOTAS: list[tuple[str, str, str, str, str]] = [
    ("submissions", "id", "int64", "Clave primaria", ""),
    ("submissions", "assignment_id", "FK → assignments", "Une con la actividad", ""),
    ("submissions", "user_id", "FK → users", "Une con el estudiante", ""),
    ("submissions", "course_id", "FK → courses", "Une con el curso", ""),
    ("submissions", "score", "float64", "La nota numérica. Base de todo el rendimiento", ""),
    ("submissions", "submitted_at", "datetime", "Entregó / no entregó, y cuándo", "Nulo si nunca entregó."),
    ("submissions", "graded_at", "datetime", "Mide la demora de calificación del docente", ""),
    ("submissions", "posted_at", "datetime", "Nota visible al estudiante", "Nulo = calificada pero oculta. Filtrar por este campo."),
    ("submissions", "workflow_state", "enum", "'unsubmitted' = no entregó → señal de riesgo", ""),
    ("submissions", "excused", "bool", "Estudiante eximido de la actividad", "Excluir del promedio o el dato sale sesgado."),
    ("submissions", "late", "bool", "Patrón de entregas tardías", ""),
    ("submissions", "missing", "bool", "Señal de riesgo más directa", ""),
    ("submissions", "late_policy_status", "enum", "Distingue el retraso real del marcado a mano", "late / missing / extended / none."),
    ("submissions", "seconds_late", "int64", "Magnitud del retraso; cruza con ampliación de tardíos", ""),
    ("submissions", "points_deducted", "float64", "Explica por qué bajó la nota", ""),
    ("submissions", "attempt", "int32", "Reintentos: señal de dificultad", ""),
    ("submissions", "submission_type", "enum", "Separa quiz / foro / archivo", ""),
    ("submissions", "grade_matches_current_submission", "bool", "Detecta reenvíos pendientes de recalificar", ""),
    ("submissions", "updated_at", "datetime", "Corte incremental", ""),
    ("scores", "enrollment_id", "FK → enrollments", "Une con la matrícula", "Se une por MATRÍCULA, no por usuario."),
    ("scores", "course_score", "bool", "Distingue el total del curso de las notas parciales", "WHERE course_score = true, o se mezclan totales con parciales."),
    ("scores", "current_score", "float64", "Rendimiento actual (sobre lo ya calificado)", ""),
    ("scores", "final_score", "float64", "Riesgo (lo no entregado cuenta como cero)", ""),
    ("scores", "override_score", "float64", "Nota manual del docente: manda sobre las demás", "COALESCE(override_score, current_score)."),
    ("scores", "current_points", "float64", "Puntos absolutos, para verificar contra submissions", ""),
    ("scores", "workflow_state", "enum", "Filtrar 'active'", ""),
    ("scores", "updated_at", "datetime", "Corte incremental", ""),
]

FECHAS: list[tuple[str, str, str, str, str]] = [
    ("assignments", "id", "int64", "Clave primaria", ""),
    ("assignments", "title", "str", "Nombre legible de la actividad", ""),
    ("assignments", "context_id", "FK → courses", "Curso al que pertenece", "Se llama context_id, NO course_id."),
    ("assignments", "context_type", "enum", "Filtrar 'Course'", ""),
    ("assignments", "due_at", "datetime", "Fecha base de vencimiento", "Nulo = actividad sin fecha."),
    ("assignments", "unlock_at", "datetime", "Fecha de apertura", ""),
    ("assignments", "lock_at", "datetime", "Fecha de cierre", ""),
    ("assignments", "points_possible", "float64", "Denominador de toda nota", ""),
    ("assignments", "grading_type", "enum", "Interpretar 'score' correctamente", ""),
    ("assignments", "submission_types", "list[enum]", "Distinguir quiz / foro / archivo", ""),
    ("assignments", "workflow_state", "enum", "Estado de publicación", "Filtrar 'published': lo no publicado no existe para el estudiante."),
    ("assignments", "only_visible_to_overrides", "bool", "La actividad solo aplica a quien tenga override", "true = la fecha base NO aplica a nadie."),
    ("assignments", "updated_at", "datetime", "Corte incremental", ""),
    ("assignment_overrides", "id", "int64", "Clave primaria", ""),
    ("assignment_overrides", "assignment_id", "FK → assignments", "Actividad afectada", ""),
    ("assignment_overrides", "set_type", "enum", "A quién aplica: ADHOC / CourseSection / Group", "Define el orden de precedencia."),
    ("assignment_overrides", "set_id", "int64", "Sección o grupo destino", "Nulo cuando set_type = 'ADHOC'."),
    ("assignment_overrides", "due_at", "datetime", "Vencimiento que reemplaza al de la actividad", ""),
    ("assignment_overrides", "unlock_at", "datetime", "Apertura que reemplaza", ""),
    ("assignment_overrides", "lock_at", "datetime", "Cierre que reemplaza", ""),
    ("assignment_overrides", "due_at_overridden", "bool", "Indica si due_at realmente sobrescribe", "Si es false, la fecha SE HEREDA de la actividad."),
    ("assignment_overrides", "unlock_at_overridden", "bool", "Ídem para la apertura", ""),
    ("assignment_overrides", "lock_at_overridden", "bool", "Ídem para el cierre", ""),
    ("assignment_overrides", "workflow_state", "enum", "Filtrar 'active'", ""),
    ("assignment_override_students", "assignment_override_id", "FK", "Une con el override", ""),
    ("assignment_override_students", "user_id", "FK → users", "Estudiante con fecha propia", ""),
    ("assignment_override_students", "assignment_id", "FK → assignments", "Atajo: evita un salto de join", ""),
    ("assignment_override_students", "workflow_state", "enum", "Filtrar activos", ""),
]

ALMACENAMIENTO: list[tuple[str, str, str, str, str]] = [
    ("attachments", "id", "int64", "Clave primaria", ""),
    ("attachments", "display_name", "str", "Nombre legible: qué archivo es", ""),
    ("attachments", "filename", "str", "Nombre físico, para diagnóstico", ""),
    ("attachments", "content_type", "str", "Agrupa por tipo; normalmente el video es el 80 %", ""),
    ("attachments", "size", "int64", "Tamaño en bytes. La métrica del informe", ""),
    ("attachments", "context_id", "int64", "Curso contenedor", ""),
    ("attachments", "context_type", "enum", "Tipo de contenedor", "Filtrar 'Course' o se suman archivos personales y entregas."),
    ("attachments", "file_state", "enum", "Estado real del archivo", "Solo 'available' ocupa cuota."),
    ("attachments", "root_attachment_id", "FK → attachments", "Marca las copias que comparten almacenamiento", "No nulo = copia. Excluir del SUM o se cuenta doble."),
    ("attachments", "folder_id", "FK → folders", "Ubicación dentro del curso", ""),
    ("attachments", "user_id", "FK → users", "Quién subió el archivo", ""),
    ("attachments", "viewed_at", "datetime", "Material que nadie abre: mejor candidato a borrar", ""),
    ("attachments", "md5", "str", "Detecta el mismo archivo repetido entre cursos", ""),
    ("attachments", "updated_at", "datetime", "Corte incremental", ""),
    ("folders", "id", "int64", "Clave primaria; une con attachments.folder_id", ""),
    ("folders", "full_name", "str", "Ruta completa: agrupa por sección del curso", ""),
    ("folders", "context_id", "int64", "Curso contenedor", ""),
    ("folders", "workflow_state", "enum", "Filtrar activas", ""),
]

DIMENSIONES: list[tuple[str, str, str, str, str]] = [
    ("courses", "id", "int64", "Clave primaria", ""),
    ("courses", "name", "str", "Nombre del curso", ""),
    ("courses", "course_code", "str", "Código corto", ""),
    ("courses", "sis_source_id", "str", "Identificador en Banner", ""),
    ("courses", "account_id", "FK → accounts", "Facultad / dependencia", ""),
    ("courses", "enrollment_term_id", "FK → enrollment_terms", "Periodo académico", ""),
    ("courses", "workflow_state", "enum", "Estado del curso", "Filtrar 'available' para cursos activos."),
    ("courses", "storage_quota", "int64", "Límite de almacenamiento en bytes", "Es el DENOMINADOR del informe 3. Si es nulo, hereda el de la cuenta."),
    ("courses", "updated_at", "datetime", "Corte incremental", ""),
    ("users", "id", "int64", "Clave primaria", ""),
    ("users", "name", "str", "Nombre completo", ""),
    ("users", "sortable_name", "str", "Apellidos, Nombres", ""),
    ("users", "workflow_state", "enum", "Estado del usuario", ""),
    ("pseudonyms", "user_id", "FK → users", "Une con el usuario", ""),
    ("pseudonyms", "sis_user_id", "str", "El PIDM: cruce con Banner", "El PIDM NO está en users. Sin esta tabla no hay cruce con Banner."),
    ("pseudonyms", "unique_id", "str", "Login institucional", ""),
    ("pseudonyms", "workflow_state", "enum", "Estado", ""),
    ("enrollments", "id", "int64", "Clave primaria", "Lo requiere scores.enrollment_id."),
    ("enrollments", "user_id", "FK → users", "Persona matriculada", ""),
    ("enrollments", "course_id", "FK → courses", "Curso", ""),
    ("enrollments", "course_section_id", "FK → course_sections", "Sección: resuelve overrides por sección", ""),
    ("enrollments", "type", "enum", "Rol en el curso", "Excluir SIEMPRE 'StudentViewEnrollment': es el usuario de prueba del docente."),
    ("enrollments", "workflow_state", "enum", "Estado de la matrícula", ""),
    ("enrollments", "last_activity_at", "datetime", "Último acceso: inactividad = riesgo", ""),
    ("enrollments", "total_activity_time", "int32", "Tiempo acumulado, en segundos", ""),
    ("enrollments", "sis_pseudonym_id", "FK → pseudonyms", "Enlace al SIS", ""),
    ("enrollments", "updated_at", "datetime", "Corte incremental", ""),
    ("enrollment_terms", "id", "int64", "Clave primaria", ""),
    ("enrollment_terms", "name", "str", "Nombre del periodo", ""),
    ("enrollment_terms", "sis_source_id", "str", "Identificador en Banner", ""),
    ("enrollment_terms", "start_at", "datetime", "Inicio del periodo", ""),
    ("enrollment_terms", "end_at", "datetime", "Fin del periodo", ""),
    ("course_sections", "id", "int64", "Clave primaria", ""),
    ("course_sections", "name", "str", "Nombre de la sección", ""),
    ("course_sections", "course_id", "FK → courses", "Curso al que pertenece", ""),
    ("course_sections", "workflow_state", "enum", "Filtrar activas", ""),
]

HOJAS = [
    ("1. Notas", NOTAS, "Informe 1 · Notas",
     "Grano: estudiante × actividad. 'submissions' da el detalle; 'scores' da el total "
     "ya ponderado por Canvas."),
    ("2. Fechas actividades", FECHAS, "Informe 2 · Fechas de actividades",
     "Una actividad NO tiene una sola fecha: los overrides la cambian por sección, "
     "grupo o estudiante. Ver la hoja 'Regla de fechas'."),
    ("3. Almacenamiento", ALMACENAMIENTO, "Informe 3 · Almacenamiento de cursos",
     "El denominador (storage_quota) está en 'courses', en la hoja de Dimensiones."),
    ("4. Dimensiones", DIMENSIONES, "Dimensiones comunes a los tres informes",
     "Tablas descriptivas que los tres informes comparten."),
]

OPCIONALES = [
    ("assignment_groups", "El informe deba explicar cómo se pondera la nota"),
    ("accounts", "Haya cursos con storage_quota nulo (heredan la cuota de la cuenta)"),
    ("quizzes", "El informe de fechas deba cubrir quizzes clásicos"),
    ("grading_periods", "La institución califique por cortes parciales"),
]

REGLA_FECHAS = [
    ("1", "Override ADHOC que nombre al estudiante", "assignment_override_students", "El más específico: gana sobre todo lo demás"),
    ("2", "Override del grupo del estudiante", "assignment_overrides (set_type='Group')", "Aplica si no hay ADHOC"),
    ("3", "Override de la sección del estudiante", "assignment_overrides (set_type='CourseSection')", "Aplica si no hay grupo"),
    ("4", "Fecha base de la actividad", "assignments.due_at", "Solo si only_visible_to_overrides = false"),
]


# ---------------------------------------------------------------------------
# Construcción del libro
# ---------------------------------------------------------------------------

def _titulo(ws: Worksheet, fila: int, texto: str, subtitulo: str = "", ancho: int = 5) -> int:
    """Escribe el bloque de título y devuelve la fila siguiente libre."""
    ws.cell(fila, 1, texto).font = FUENTE_TITULO
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=ancho)
    fila += 1
    if subtitulo:
        c = ws.cell(fila, 1, subtitulo)
        c.font = Font(name="Calibri", size=10, italic=True, color="595959")
        c.alignment = AJUSTE
        ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=ancho)
        ws.row_dimensions[fila].height = 28
        fila += 1
    return fila + 1


def _cabecera(ws: Worksheet, fila: int, columnas: list[str]) -> int:
    for i, nombre in enumerate(columnas, start=1):
        c = ws.cell(fila, i, nombre)
        c.font = FUENTE_CABECERA
        c.fill = PatternFill("solid", fgColor=AZUL)
        c.alignment = CENTRO
        c.border = BORDE
    ws.row_dimensions[fila].height = 22
    return fila + 1


def _hoja_campos(wb: Workbook, nombre: str, filas: list, titulo: str, subtitulo: str) -> None:
    ws = wb.create_sheet(nombre)
    fila = _titulo(ws, 1, titulo, subtitulo)
    fila = _cabecera(ws, fila, ["Tabla", "Campo", "Tipo", "Para qué sirve", "Advertencia"])
    inicio = fila

    tabla_previa = None
    for tabla, campo, tipo, para_que, advertencia in filas:
        critico = (tabla, campo) in CRITICOS
        # Banda de separación al cambiar de tabla: hace legible el bloque.
        nueva_tabla = tabla != tabla_previa
        for col, valor in enumerate([tabla, campo, tipo, para_que, advertencia], start=1):
            c = ws.cell(fila, col, valor)
            c.border = BORDE
            c.alignment = AJUSTE
            c.font = FUENTE_MONO if col in (1, 2, 3) else FUENTE_NORMAL
            if col == 2 and critico:
                c.font = FUENTE_MONO_NEG
                c.font = Font(name="Consolas", size=10, bold=True, color=ROJO)
            if advertencia:
                c.fill = PatternFill("solid", fgColor=AMBAR)
            elif nueva_tabla:
                c.fill = PatternFill("solid", fgColor=GRIS)
        fila += 1
        tabla_previa = tabla

    ws.auto_filter.ref = f"A{inicio - 1}:E{fila - 1}"
    ws.freeze_panes = ws.cell(inicio, 1)
    for col, ancho in zip("ABCDE", (30, 34, 20, 52, 60)):
        ws.column_dimensions[col].width = ancho


def _hoja_resumen(wb: Workbook, total_campos: int) -> None:
    ws = wb.create_sheet("Resumen", 0)
    fila = _titulo(
        ws, 1,
        "Canvas Data 2 · Campos solicitados",
        "Politécnico Grancolombiano · Diccionario de datos para tres informes: "
        "notas, fechas de actividades y almacenamiento de cursos. "
        f"Generado el {date.today().strftime('%d/%m/%Y')}.",
        ancho=4,
    )

    ws.cell(fila, 1, "Qué se solicita").font = Font(name="Calibri", size=11, bold=True, color=AZUL)
    fila += 1
    for linea in (
        "Acceso a Canvas Data 2 (Data Access Platform) para el namespace 'canvas'.",
        "13 tablas, 109 campos. El detalle por informe está en las hojas siguientes.",
        "CD2 se habilita por namespace completo: el número de tablas no altera el trámite.",
    ):
        c = ws.cell(fila, 1, "•  " + linea)
        c.font = FUENTE_NORMAL
        ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=4)
        fila += 1
    fila += 1

    fila = _cabecera(ws, fila, ["Informe", "Tablas", "Campos", "Qué responde"])
    resumen = [
        ("1 · Notas", "submissions, scores", 27,
         "Qué nota sacó cada estudiante en cada actividad, y su total en el curso"),
        ("2 · Fechas de actividades", "assignments, assignment_overrides, assignment_override_students", 28,
         "Cuándo vence cada actividad, incluidas las ampliaciones individuales"),
        ("3 · Almacenamiento", "attachments, folders", 18,
         "Cuánto ocupa cada curso, con qué archivos y cuáles nadie abre"),
        ("Dimensiones comunes", "courses, users, pseudonyms, enrollments, enrollment_terms, course_sections", 36,
         "Contexto: curso, persona, periodo, matrícula"),
    ]
    for informe, tablas, n, responde in resumen:
        for col, valor in enumerate([informe, tablas, n, responde], start=1):
            c = ws.cell(fila, col, valor)
            c.border = BORDE
            c.alignment = CENTRO if col == 3 else AJUSTE
            c.font = FUENTE_NORMAL
        fila += 1

    for col, valor in enumerate(["TOTAL", "13 tablas", total_campos, ""], start=1):
        c = ws.cell(fila, col, valor)
        c.border = BORDE
        c.font = Font(name="Calibri", size=10, bold=True)
        c.fill = PatternFill("solid", fgColor=AZUL_CLARO)
        c.alignment = CENTRO if col == 3 else AJUSTE
    fila += 2

    ws.cell(fila, 1, "Tablas opcionales").font = Font(name="Calibri", size=11, bold=True, color=AZUL)
    fila += 1
    fila = _cabecera(ws, fila, ["Tabla", "Añadir cuando…", "", ""])
    for tabla, cuando in OPCIONALES:
        ws.cell(fila, 1, tabla).font = FUENTE_MONO
        ws.cell(fila, 1).border = BORDE
        c = ws.cell(fila, 2, cuando)
        c.font = FUENTE_NORMAL
        c.alignment = AJUSTE
        c.border = BORDE
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=4)
        fila += 1

    for col, ancho in zip("ABCD", (30, 46, 12, 62)):
        ws.column_dimensions[col].width = ancho


def _hoja_criticos(wb: Workbook) -> None:
    """Los seis campos cuya ausencia produce una cifra equivocada verosímil."""
    ws = wb.create_sheet("Críticos", 1)
    fila = _titulo(
        ws, 1,
        "Los seis campos que no se pueden omitir",
        "Si alguno de estos falta, el informe no falla: devuelve una cifra equivocada "
        "que parece correcta. Es el peor de los casos, porque nadie lo detecta.",
        ancho=3,
    )
    fila = _cabecera(ws, fila, ["Campo", "Si falta…", "Informe"])
    informes = {
        "submissions": "1 · Notas",
        "scores": "1 · Notas",
        "assignment_overrides": "2 · Fechas",
        "attachments": "3 · Almacenamiento",
    }
    for (tabla, campo), consecuencia in CRITICOS.items():
        c = ws.cell(fila, 1, f"{tabla}.{campo}")
        c.font = Font(name="Consolas", size=10, bold=True, color=ROJO)
        c.border = BORDE
        c.alignment = AJUSTE
        for col, valor in ((2, consecuencia), (3, informes[tabla])):
            c = ws.cell(fila, col, valor)
            c.font = FUENTE_NORMAL
            c.border = BORDE
            c.alignment = AJUSTE
        ws.row_dimensions[fila].height = 30
        fila += 1

    for col, ancho in zip("ABC", (42, 74, 22)):
        ws.column_dimensions[col].width = ancho


def _hoja_regla_fechas(wb: Workbook) -> None:
    ws = wb.create_sheet("Regla de fechas")
    fila = _titulo(
        ws, 1,
        "Regla de precedencia de fechas",
        "Una actividad no tiene una sola fecha de vencimiento. Para cada estudiante se "
        "evalúa en este orden y gana la primera que aplique. En los niveles 1 a 3, el "
        "valor solo cuenta si su flag *_overridden es true; si no, se sigue bajando.",
        ancho=4,
    )
    fila = _cabecera(ws, fila, ["Orden", "Qué se evalúa", "Tabla / campo", "Nota"])
    for orden, que, donde, nota in REGLA_FECHAS:
        for col, valor in enumerate([orden, que, donde, nota], start=1):
            c = ws.cell(fila, col, valor)
            c.border = BORDE
            c.alignment = CENTRO if col == 1 else AJUSTE
            c.font = FUENTE_MONO if col == 3 else FUENTE_NORMAL
        fila += 1
    fila += 1

    aviso = (
        "Un informe de fechas construido sin overrides parecerá correcto —devuelve una "
        "fila por actividad, con fechas plausibles— y estará mal justamente para los "
        "estudiantes con ampliación, que son los que interesan."
    )
    c = ws.cell(fila, 1, aviso)
    c.font = Font(name="Calibri", size=10, italic=True, color=ROJO)
    c.alignment = AJUSTE
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila + 1, end_column=4)

    for col, ancho in zip("ABCD", (10, 44, 46, 40)):
        ws.column_dimensions[col].width = ancho


def construir(destino: Path) -> tuple[Path, int]:
    wb = Workbook()
    wb.remove(wb.active)  # quita la hoja vacía por defecto

    total = 0
    for nombre, filas, titulo, subtitulo in HOJAS:
        _hoja_campos(wb, nombre, filas, titulo, subtitulo)
        total += len(filas)

    _hoja_resumen(wb, total)
    _hoja_criticos(wb)
    _hoja_regla_fechas(wb)

    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
    wb.active = 0

    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino, total


def main(argv: Optional[Sequence[str]] = None) -> int:
    raiz = find_project_root()
    por_defecto = raiz / "data" / "Diccionario_CanvasData2.xlsx"

    ap = argparse.ArgumentParser(
        prog="python -m canvas_warehouse diccionario-cd2",
        description="Genera el Excel del diccionario de Canvas Data 2.",
    )
    ap.add_argument("-o", "--output", type=Path, default=por_defecto, help="Ruta del archivo a generar.")
    args = ap.parse_args(argv)

    ruta, total = construir(args.output)
    print(f"Excel generado: {ruta}")
    print(f"{total} campos en 4 hojas de detalle, más Resumen, Críticos y Regla de fechas.")
    return 0
