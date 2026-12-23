"""Amplía fechas de entrega y concede intentos extra a estudiantes en Canvas.

Escribe en Canvas: crea, modifica y elimina overrides de actividades por
estudiante. Al arrancar pregunta el modo: simulación (dry-run, no cambia nada
y muestra qué haría) o ejecución real, con confirmación.

Opciones del menú:
    1. Ampliación por IDs de cursos.
    2. Ampliación por IDs de períodos (todos sus cursos).
    3. Ampliación con formato específico.
    4. Un estudiante individual, por PIDM, cédula o ID Banner.
    5. Estudiantes tardíos, desde la base Excel institucional o un CSV corto.
    6. Lote desde la base de solicitudes en Excel.
    7. Ver el estado de las actividades (vencida, próxima, activa).
    8. Revertir o eliminar una extensión.
    9. Informe de las operaciones de la sesión.

Archivos de entrada (opciones 4 a 6):
    - Cédula o ID Banner → PIDM: Matriculados_con_Materias.xlsx en OneDrive, o la ruta de
      la variable MATRICULADOS_FILE.
    - Base de solicitudes: "Ampliación de Fechas.xlsx" en OneDrive, o la ruta
      de AMPLIACIONES_FILE.
    - Tardíos: estudiantes_tardíos.xlsx, con columnas de ID SIS del curso,
      PIDM y período. Guarda un checkpoint para retomar una corrida larga.

Salida:
    Excel en data/04_activities/assignments/: el informe de la sesión
    (informe_ampliaciones_<fecha>.xlsx) y el resultado de cada lote; los
    archivos de una simulación llevan el sufijo _simulado.

Uso:
    python scripts/04_activities/assignments/02_ampliacion_actividades.py
"""
import csv
import difflib
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
import pandas as pd
from pathlib import Path
from datetime import date, datetime, timedelta
from collections import defaultdict

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit.io_utils import carpeta_script, find_project_root
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.io_utils import candidatas_onedrive

client     = CanvasClient()
ACCOUNT_ID = config.CANVAS_ACCOUNT_ID

log_ampliaciones = []

# ==================== MODO SIMULACIÓN (dry-run) ====================
# Se activa al arrancar (ver preguntar_modo). En simulación, el cliente global
# se envuelve para que ninguna operación toque Canvas: las lecturas pasan tal
# cual, pero POST/PUT/DELETE solo se registran en consola.

MODO_SIMULACION = False


class _RespuestaSimulada:
    """Imita lo mínimo de un requests.Response que usan los flujos (un 2xx y un
    cuerpo vacío) para que la lógica posterior siga el camino de éxito."""
    status_code = 200
    text = "[simulado] sin llamada real a Canvas"
    ok = True

    def json(self):
        return {}


class _ClienteSimulado:
    """Envuelve el CanvasClient real. Delegas las lecturas (get, paginate, ...)
    al cliente real; las operaciones que MUTAN Canvas (POST/PUT/DELETE) no se
    ejecutan: se registran y devuelven una respuesta de éxito simulada, con la
    misma forma que espera cada sitio (JSON no nulo para put/delete, objeto
    tipo Response para request)."""

    _MUTANTES = {"POST", "PUT", "DELETE", "PATCH"}

    def __init__(self, real):
        self._real = real

    def __getattr__(self, nombre):
        # Todo lo no redefinido aquí (get, paginate, get_by_sis_user_id,
        # session, ...) se delega al cliente real sin cambios.
        return getattr(self._real, nombre)

    @staticmethod
    def _registrar(metodo, endpoint, datos):
        detalle = f"  datos={datos}" if datos else ""
        print(f"   🧪 [SIMULADO] {metodo} {endpoint}{detalle}")

    def put(self, endpoint, data=None, operation="", **kwargs):
        self._registrar("PUT", endpoint, data)
        return {"success": True, "simulado": True}

    def post(self, endpoint, data=None, operation="", **kwargs):
        self._registrar("POST", endpoint, data)
        return {"success": True, "simulado": True}

    def delete(self, endpoint, params=None, operation="", **kwargs):
        self._registrar("DELETE", endpoint, params)
        return {"success": True, "simulado": True}

    def request(self, method, endpoint, **kwargs):
        if method.upper() in self._MUTANTES:
            self._registrar(method.upper(), endpoint, kwargs.get("json") or kwargs.get("data"))
            return _RespuestaSimulada()
        return self._real.request(method, endpoint, **kwargs)


def preguntar_modo():
    """Selector dry-run / ejecución real al arrancar. En simulación envuelve el
    cliente global para que ninguna operación toque Canvas."""
    global client, MODO_SIMULACION
    print("\n¿Cómo deseas ejecutar el sistema?")
    print("  1) 🧪 Simulación (dry-run) — muestra qué se haría, sin cambiar nada en Canvas")
    print("  2) 🚀 Ejecución real — aplica los cambios en Canvas")
    while True:
        opcion = input("\nElige una opción [1/2]: ").strip()
        if opcion == "1":
            MODO_SIMULACION = True
            client = _ClienteSimulado(client)
            print("🧪 MODO SIMULACIÓN activado: no se hará ningún cambio real en Canvas.")
            return
        if opcion == "2":
            confirm = input("⚠️  Esto hará cambios REALES en Canvas. ¿Confirmas? (s/n): ").strip().lower()
            if confirm in ("s", "si", "sí", "y", "yes"):
                print("🚀 MODO EJECUCIÓN REAL.")
                return
            print("Cancelado, vuelve a elegir.")
        else:
            print("❌ Opción inválida, ingresa 1 o 2.")

# Días hacia adelante que se consideran "próximas a vencer".
# Con UMBRAL=1: un lunes amplía lo que vence el martes o antes.
UMBRAL_DIAS_PROXIMAS = 1

# ==================== SISTEMA DE CACHÉ ====================

_cache_fechas_cursos   = {}
_cache_quiz_settings   = {}
_cache_overrides_curso = {}
_cache_submissions     = {}
# La lista de assignments de un curso es la misma para todos sus estudiantes,
# pero se pedia una vez por par (estudiante, curso). En un lote con 7
# estudiantes por curso de media, 6 de cada 7 llamadas eran identicas.
_cache_assignments     = {}

def limpiar_cache():
    global _cache_fechas_cursos, _cache_quiz_settings, _cache_overrides_curso, _cache_submissions
    global _cache_assignments
    _cache_fechas_cursos   = {}
    _cache_quiz_settings   = {}
    _cache_overrides_curso = {}
    _cache_submissions     = {}
    _cache_assignments     = {}


# ==================== FUNCIONES BÁSICAS ====================

def extraer_nombre_curso(nombre_completo):
    if '/' in nombre_completo:
        return nombre_completo.rsplit('/', 1)[-1].strip()
    return nombre_completo


# ==================== CACHÉ: FECHAS, QUIZ SETTINGS, OVERRIDES ====================

def obtener_fechas_curso(course_id):
    if course_id in _cache_fechas_cursos:
        return _cache_fechas_cursos[course_id]
    course_data = client.get(f"courses/{course_id}", params={"include[]": "term"})
    if course_data is None:
        print(f"❌ Error al obtener fechas del curso {course_id}")
        return None
    term = course_data.get('term') or {}
    fechas = {
        'course_name':   extraer_nombre_curso(course_data.get('name', f'Curso {course_id}')),
        'course_start_at': course_data.get('start_at'),
        'course_end_at':   course_data.get('end_at'),
        'term_start_at':   term.get('start_at'),
        'term_end_at':     term.get('end_at'),
        'term_name':       term.get('name', 'N/A'),
        'term':            term,
        'restrict_enrollments_to_course_dates': course_data.get(
            'restrict_enrollments_to_course_dates', False)
    }
    _cache_fechas_cursos[course_id] = fechas
    return fechas

def obtener_quiz_settings(course_id, quiz_id):
    cache_key = f"{course_id}_{quiz_id}"
    if cache_key in _cache_quiz_settings:
        return _cache_quiz_settings[cache_key]
    settings = client.get(f"courses/{course_id}/quizzes/{quiz_id}")
    if settings is not None:
        _cache_quiz_settings[cache_key] = settings
    return settings

def obtener_overrides_curso(course_id):
    if course_id in _cache_overrides_curso:
        return _cache_overrides_curso[course_id]
    params = {"include[]": ["overrides", "all_dates"], "per_page": 100}
    overrides_dict = {}
    for assignment in client.paginate(f"courses/{course_id}/assignments", params=params):
        if 'overrides' in assignment:
            overrides_dict[assignment['id']] = assignment['overrides']
    _cache_overrides_curso[course_id] = overrides_dict
    return overrides_dict


# ==================== OVERRIDE DIRECTO (FUENTE CANÓNICA) ====================

def obtener_override_del_estudiante(course_id, assignment_id, student_id):
    """Busca el override del estudiante paginando el endpoint canónico.
    (client.get solo traía la primera página: con >10 overrides en la
    actividad podía no ver el del estudiante y crear uno duplicado.)
    Lanza CanvasAPIError si la consulta falla: nunca hay que confundir
    'no se pudo consultar' con 'no tiene override'."""
    overrides = client.paginate(
        f"courses/{course_id}/assignments/{assignment_id}/overrides",
        params={"per_page": 100},
        operation=f"Overrides actividad {assignment_id} (curso {course_id})",
    )
    for override in overrides:
        if student_id in override.get('student_ids', []):
            return override
    return None


# ==================== SUBMISSIONS DEL ESTUDIANTE ====================

def obtener_submissions_estudiante_bulk(course_id, student_id):
    cache_key = f"bulk_{course_id}_{student_id}"
    if cache_key in _cache_submissions:
        return _cache_submissions[cache_key]
    params = {"student_ids[]": student_id, "include[]": "submission_comments", "per_page": 100}
    submissions_map = {}
    for sub in client.paginate(f"courses/{course_id}/students/submissions", params=params):
        submissions_map[sub['assignment_id']] = sub
    _cache_submissions[cache_key] = submissions_map
    return submissions_map

def obtener_submission_individual(course_id, assignment_id, student_id):
    cache_key = f"{course_id}_{assignment_id}_{student_id}"
    if cache_key in _cache_submissions:
        return _cache_submissions[cache_key]
    result = client.get(f"courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}")
    if result is not None:
        _cache_submissions[cache_key] = result
        return result
    # Treat missing/error as unsubmitted (most common case: 404 for new student)
    sub = {'attempt': 0, 'extra_attempts': 0,
           'workflow_state': 'unsubmitted', 'score': None, 'grade': None}
    _cache_submissions[cache_key] = sub
    return sub


# ==================== HELPERS DE CALIFICACIÓN ====================

def _formatear_estado_entrega(workflow_state):
    estados = {
        'unsubmitted':    '⬜ No entregada',
        'submitted':      '📨 Entregada (pendiente)',
        'graded':         '✅ Calificada',
        'pending_review': '⏳ Pendiente de revisión',
        'excused':        '🔵 Eximida',
        'deleted':        '🗑️  Eliminada',
    }
    return estados.get(workflow_state, f'❓ {workflow_state}')

def _formatear_calificacion_display(submission, points_possible):
    if not submission:
        return "   📊 Calificación: No disponible"
    estado = _formatear_estado_entrega(submission.get('workflow_state', 'unsubmitted'))
    score  = submission.get('score')
    grade  = submission.get('grade')
    lineas = [f"   📊 Estado:   {estado}"]
    if score is not None:
        pts = points_possible or 0
        if pts > 0:
            pct = (score / pts) * 100
            lineas.append(f"   📊 Puntaje:  {score} / {pts}  ({pct:.1f}%)")
            barra = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
            lineas.append(f"   📊 Progreso: [{barra}]")
        else:
            lineas.append(f"   📊 Puntaje:  {score} pts")
        if grade and str(grade) != str(score):
            lineas.append(f"   📊 Nota:     {grade}")
    else:
        if submission.get('workflow_state') == 'graded':
            lineas.append("   📊 Sin puntaje numérico")
            if grade:
                lineas.append(f"   📊 Nota:     {grade}")
        else:
            lineas.append("   📊 Sin calificar aún")
    return "\n".join(lineas)

def mostrar_fechas_curso(fechas_curso):
    print("\n📅 FECHAS DEL CURSO/TÉRMINO:")
    print("=" * 62)
    if fechas_curso['term_name'] != 'N/A':
        print(f"📚 Término: {fechas_curso['term_name']}")
    def fmt(iso):
        if iso:
            return datetime.fromisoformat(iso.replace('Z', '+00:00')).strftime('%d/%m/%Y %H:%M')
        return "No definido"
    print(f"🟢 Inicio término: {fmt(fechas_curso['term_start_at'])}")
    print(f"🔴 Fin término:    {fmt(fechas_curso['term_end_at'])}")
    print(f"🟢 Inicio curso:   {fmt(fechas_curso['course_start_at'])}")
    print(f"🔴 Fin curso:      {fmt(fechas_curso['course_end_at'])}")
    if fechas_curso['restrict_enrollments_to_course_dates']:
        print("⚠️  Inscripciones restringidas a fechas del curso")
    print("=" * 62)


# ==================== ESTADO DE FECHAS ====================

def _calcular_estado_fecha(due_at_local, tiene_override_personal=False):
    """
    Evalúa el estado temporal de una actividad respecto al momento actual.

    Estados: VENCIDA | PROXIMA | ACTIVA | SIN_FECHA
    'urgente' = True cuando el estado es VENCIDA o PROXIMA.
    El campo 'tiene_override' indica si el estudiante ya tiene una extensión personal.
    """
    if due_at_local is None:
        return {'estado': 'SIN_FECHA', 'emoji': '⚫',
                'label': 'Sin fecha', 'urgente': False,
                'tiene_override': tiene_override_personal}

    ahora = datetime.now()
    due   = (due_at_local.replace(tzinfo=None)
             if hasattr(due_at_local, 'tzinfo') and due_at_local.tzinfo
             else due_at_local)

    limite_proximas = (ahora + timedelta(days=UMBRAL_DIAS_PROXIMAS)).replace(
        hour=23, minute=59, second=59)

    if due < ahora:
        dias = (ahora - due).days
        return {'estado': 'VENCIDA', 'emoji': '🔴',
                'label': f'Venció hace {dias}d' if dias > 0 else 'Venció hoy',
                'urgente': True, 'tiene_override': tiene_override_personal}
    elif due <= limite_proximas:
        horas = int((due - ahora).total_seconds() / 3600)
        return {'estado': 'PROXIMA', 'emoji': '🟡',
                'label': f'Vence en {horas}h' if horas > 0 else 'Vence muy pronto',
                'urgente': True, 'tiene_override': tiene_override_personal}
    else:
        dias = (due - ahora).days
        return {'estado': 'ACTIVA', 'emoji': '🟢',
                'label': f'Vence en {dias}d',
                'urgente': False, 'tiene_override': tiene_override_personal}


def mostrar_actividades_por_estado(actividades, student_name, course_name):
    grupos = {'VENCIDA': [], 'PROXIMA': [], 'ACTIVA': [], 'SIN_FECHA': []}
    for act in actividades:
        estado = _calcular_estado_fecha(
            act.get('due_at_local'), act.get('tiene_override_personal', False))
        act = dict(act)
        act['_estado'] = estado
        grupos[estado['estado']].append(act)

    print(f"\n{'═'*62}")
    print(f"  📊 ESTADO DE ACTIVIDADES — {course_name[:35]}")
    print(f"{'═'*62}")
    print(f"  👤 {student_name}   |   🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}")

    CONFIG = [
        ('VENCIDA',   '🔴 VENCIDAS',              f'(requieren extensión)'),
        ('PROXIMA',   '🟡 PRÓXIMAS A VENCER',      f'(≤{UMBRAL_DIAS_PROXIMAS} día(s))'),
        ('ACTIVA',    '🟢 ACTIVAS',                ''),
        ('SIN_FECHA', '⚫ SIN FECHA',              ''),
    ]
    contador = 1
    idx_map  = {}
    for estado_key, titulo, subtitulo in CONFIG:
        grupo = grupos[estado_key]
        print(f"\n  {'─'*58}")
        print(f"  {titulo} ({len(grupo)})  {subtitulo}")
        print(f"  {'─'*58}")
        if not grupo:
            print("    (ninguna)")
            continue
        for act in grupo:
            estado         = act['_estado']
            override_badge = '🔵 Con override' if estado['tiene_override'] else '              '
            nombre_fmt     = (act['name'][:37] + '…') if len(act['name']) > 39 else act['name']
            print(f"  {contador:3}. {nombre_fmt:<40} {estado['label']:<18} {override_badge}")
            idx_map[contador] = act
            contador += 1

    print(f"\n{'═'*62}")
    return grupos, idx_map


def flujo_ver_estado_actividades():
    """[Opción 6] Vista de solo lectura: estado temporal de actividades por estudiante."""
    print("\n" + "=" * 62)
    print("  📊 VER ESTADO DE ACTIVIDADES — MODO CONSULTA")
    print("=" * 62)

    sis_id = input("\n👤 Ingrese el SIS_ID del estudiante: ").strip()
    if not sis_id:
        print("❌ SIS_ID requerido.")
        return

    estudiante_info = obtener_estudiante_por_sis_id(sis_id)
    if not estudiante_info:
        return

    print(f"\n✅ Estudiante: {estudiante_info['name']}  (Canvas ID: {estudiante_info['id']})")

    cursos_raw = obtener_cursos_estudiante(estudiante_info['id'])
    if not cursos_raw:
        print("❌ No se encontraron cursos activos.")
        return

    cursos_numerados  = []
    cursos_por_termino = defaultdict(list)
    for curso in cursos_raw:
        term = curso.get('term') or {}
        curso['term_name'] = term.get('name', 'Sin término')
        curso['name']      = extraer_nombre_curso(curso['name'])
        cursos_por_termino[curso['term_name']].append(curso)

    print(f"\n📚 CURSOS ACTIVOS ({len(cursos_raw)}):")
    idx = 1
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n  📅 {termino}")
        for curso in cursos_por_termino[termino]:
            print(f"    {idx}. {curso['name']}  (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    sel = input("\nNúmero(s) de curso(s) separados por coma, o 'todos': ").strip()
    if sel.lower() in ('todos', 'all'):
        cursos_a_consultar = cursos_numerados
    else:
        try:
            cursos_a_consultar = [cursos_numerados[int(x.strip()) - 1]
                                  for x in sel.split(',')]
        except (ValueError, IndexError):
            print("❌ Selección inválida.")
            return

    resumen_global = {'VENCIDA': 0, 'PROXIMA': 0, 'ACTIVA': 0, 'SIN_FECHA': 0}
    for curso in cursos_a_consultar:
        print(f"\n🔍 Consultando: {curso['name']}...")
        actividades = obtener_actividades_con_datos_completos(curso['id'], estudiante_info['id'])
        if not actividades:
            print("   ⚠️  Sin actividades quiz.")
            continue
        grupos, _ = mostrar_actividades_por_estado(
            actividades, estudiante_info['name'], curso['name'])
        for k in resumen_global:
            resumen_global[k] += len(grupos.get(k, []))

    if len(cursos_a_consultar) > 1:
        print(f"\n{'═'*62}")
        print("  📋 RESUMEN GLOBAL")
        total_urgentes = resumen_global['VENCIDA'] + resumen_global['PROXIMA']
        print(f"  🔴 Vencidas:          {resumen_global['VENCIDA']}")
        print(f"  🟡 Próximas a vencer: {resumen_global['PROXIMA']}")
        print(f"  🟢 Activas:           {resumen_global['ACTIVA']}")
        print(f"  ⚫ Sin fecha:         {resumen_global['SIN_FECHA']}")
        print(f"  ⚡ Total urgentes:    {total_urgentes}")
        print(f"{'═'*62}")

    urgentes = resumen_global['VENCIDA'] + resumen_global['PROXIMA']
    if urgentes:
        print(f"\n💡 {urgentes} actividad(es) urgente(s). Use la Opción 4 o 5 para ampliar.")


# ==================== REVERTIR / ELIMINAR EXTENSIÓN ====================

def obtener_overrides_activos_estudiante(course_id, student_id):
    params = {"include[]": "overrides", "per_page": 100}
    resultado = []
    for assignment in client.paginate(f"courses/{course_id}/assignments", params=params):
        for override in assignment.get('overrides', []):
            if student_id in override.get('student_ids', []):
                resultado.append({
                    'assignment_id':      assignment['id'],
                    'assignment_name':    assignment['name'],
                    'override_id':        override['id'],
                    'override_due_at':    override.get('due_at'),
                    'override_unlock_at': override.get('unlock_at'),
                    'override_lock_at':   override.get('lock_at'),
                    'points_possible':    assignment.get('points_possible', 0),
                    'submission_types':   assignment.get('submission_types', []),
                })
    return resultado

def eliminar_override(course_id, assignment_id, override_id, assignment_name, estudiante_info):
    result = client.delete(
        f"courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}")
    if result is not None:
        print(f"✅ Override eliminado: '{assignment_name}'")
        _cache_overrides_curso.pop(course_id, None)
        # El override cambio: la lista cacheada de assignments quedo vieja.
        _cache_assignments.pop(course_id, None)
        log_ampliaciones.append({
            "curso_id":             course_id,
            "estudiante_canvas_id": estudiante_info['id'],
            "estudiante_sis_id":    estudiante_info.get('sis_user_id', 'N/A'),
            "estudiante_nombre":    estudiante_info['name'],
            "actividad_id":         assignment_id,
            "actividad_nombre":     assignment_name,
            "fecha_inicio":         "N/A (eliminado)",
            "fecha_fin":            "N/A (eliminado)",
            "fecha_procesado":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "accion":               "override_eliminado",
        })
        return True
    print(f"❌ Error al eliminar override de '{assignment_name}'")
    return False

def flujo_revertir_extension_estudiante():
    """[Opción 7] Elimina overrides activos de un estudiante en uno o más cursos."""
    print("\n" + "=" * 62)
    print("  🔙 REVERSIÓN DE EXTENSIONES — ESTUDIANTE INDIVIDUAL")
    print("=" * 62)

    sis_id = input("\n👤 Ingrese el SIS_ID del estudiante: ").strip()
    if not sis_id:
        print("❌ SIS_ID requerido.")
        return

    estudiante_info = obtener_estudiante_por_sis_id(sis_id)
    if not estudiante_info:
        return

    print(f"\n✅ Estudiante: {estudiante_info['name']}")
    cursos_raw = obtener_cursos_estudiante(estudiante_info['id'])
    if not cursos_raw:
        print("❌ No se encontraron cursos activos.")
        return

    cursos_numerados  = []
    cursos_por_termino = defaultdict(list)
    for curso in cursos_raw:
        term = curso.get('term') or {}
        curso['term_name'] = term.get('name', 'Sin término')
        curso['name']      = extraer_nombre_curso(curso['name'])
        cursos_por_termino[curso['term_name']].append(curso)

    print(f"\n📚 CURSOS ACTIVOS ({len(cursos_raw)}):")
    idx = 1
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n  📅 {termino}")
        for curso in cursos_por_termino[termino]:
            print(f"    {idx}. {curso['name']}  (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    try:
        sel       = input("\nNúmero(s) de curso(s) separados por coma: ").strip()
        cursos_sel = [cursos_numerados[int(x.strip()) - 1] for x in sel.split(',')]
    except (ValueError, IndexError):
        print("❌ Selección inválida.")
        return

    overrides_por_curso = {}
    for curso in cursos_sel:
        print(f"\n🔍 Buscando extensiones en: {curso['name']}...")
        ovs = obtener_overrides_activos_estudiante(curso['id'], estudiante_info['id'])
        if ovs:
            overrides_por_curso[curso['id']] = {'curso': curso, 'overrides': ovs}
        else:
            print("   📭 Sin extensiones activas.")

    if not overrides_por_curso:
        print("\n📭 No se encontraron extensiones activas.")
        return

    def fmt_ov(iso):
        if iso:
            return (datetime.fromisoformat(iso.replace('Z', '+00:00'))
                    - timedelta(hours=5)).strftime('%d/%m/%Y %H:%M')
        return '—'

    print(f"\n{'═'*62}")
    print("  📋 EXTENSIONES ACTIVAS")
    print(f"{'═'*62}")

    contador = 1
    idx_map  = {}
    for cid, datos in overrides_por_curso.items():
        print(f"\n  📘 {datos['curso']['name']}")
        print(f"  {'─'*58}")
        for ov in datos['overrides']:
            nombre_fmt = (ov['assignment_name'][:44] + '…') if len(ov['assignment_name']) > 46 else ov['assignment_name']
            print(f"  {contador:3}. 📝 {nombre_fmt}")
            print(f"       🟢 Inicio:      {fmt_ov(ov['override_unlock_at'])}")
            print(f"       🔴 Vencimiento: {fmt_ov(ov['override_due_at'])}")
            print(f"       🔒 Cierre:      {fmt_ov(ov['override_lock_at'])}")
            idx_map[contador] = (cid, datos['curso'], ov)
            contador += 1

    print(f"\n{'═'*62}")
    sel2 = input("Seleccione extensiones a ELIMINAR (ej: 1,3) o 'todas': ").strip()
    seleccionadas = []
    if sel2.lower() in ('todas', 'all'):
        seleccionadas = list(idx_map.values())
    else:
        try:
            for n in [int(x.strip()) for x in sel2.split(',')]:
                if n in idx_map:
                    seleccionadas.append(idx_map[n])
                else:
                    print(f"  ⚠️  Índice {n} fuera de rango.")
        except ValueError:
            print("❌ Formato incorrecto.")
            return

    if not seleccionadas:
        print("❌ Sin extensiones seleccionadas.")
        return

    print(f"\n  ⚠️  CONFIRMACIÓN — Esta acción es IRREVERSIBLE")
    print(f"  👤 {estudiante_info['name']}  |  {len(seleccionadas)} extensión(es) a eliminar")
    for _, curso, ov in seleccionadas:
        print(f"     • [{curso['name'][:25]}] {ov['assignment_name'][:35]}")

    if input("\n❓ ¿Confirma la eliminación? (s/n): ").strip().lower() not in (
            's', 'si', 'sí', 'y', 'yes'):
        print("❌ Operación cancelada.")
        return

    ok = fail = 0
    for cid, curso, ov in seleccionadas:
        print(f"\n  🗑️  {ov['assignment_name']}")
        if eliminar_override(cid, ov['assignment_id'], ov['override_id'],
                             ov['assignment_name'], estudiante_info):
            ok += 1
        else:
            fail += 1

    print(f"\n{'═'*62}")
    print(f"  ✅ Eliminadas: {ok}  |  ❌ Fallidas: {fail}")
    print(f"{'═'*62}")


# ==================== INTENTOS ====================

def calcular_intentos_disponibles(actividad, submission):
    allowed     = actividad.get('allowed_attempts') or 0
    realizados  = (submission.get('attempt') or 0) if submission else 0
    extras      = (submission.get('extra_attempts') or 0) if submission else 0
    if allowed < 0:
        return {'intentos_disponibles': 'Ilimitado', 'intentos_realizados': realizados,
                'intentos_permitidos': '∞', 'intentos_extras': extras}
    disponibles = max(0, allowed + extras - realizados)
    return {'intentos_disponibles': disponibles, 'intentos_realizados': realizados,
            'intentos_permitidos': allowed, 'intentos_extras': extras}

def agregar_intento_extra(course_id, assignment_id, student_id, intentos_a_agregar=1):
    submission_actual = obtener_submission_individual(course_id, assignment_id, student_id)
    if not submission_actual:
        print("❌ No se pudo obtener la submission actual")
        return False
    extras_actuales = submission_actual.get('extra_attempts') or 0
    nuevos_extras   = extras_actuales + intentos_a_agregar
    asignacion = client.get(f"courses/{course_id}/assignments/{assignment_id}")
    if asignacion is None:
        print("❌ No se pudo obtener info de la actividad")
        return False
    quiz_id = asignacion.get('quiz_id')
    if quiz_id:
        payload  = {"quiz_extensions": [{"user_id": student_id, "extra_attempts": intentos_a_agregar}]}
        response = client.request("POST", f"courses/{course_id}/quizzes/{quiz_id}/extensions", json=payload)
    else:
        payload  = {"submission": {"extra_attempts": nuevos_extras}}
        response = client.request("PUT", f"courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}", json=payload)
    if 200 <= response.status_code < 300:
        print(f"✅ {intentos_a_agregar} intento(s) extra(s) agregado(s) → total: {nuevos_extras}")
        for key in list(_cache_submissions.keys()):
            if str(student_id) in key and str(assignment_id) in key:
                del _cache_submissions[key]
        _cache_submissions.pop(f"bulk_{course_id}_{student_id}", None)
        log_ampliaciones.append({
            "curso_id": course_id, "estudiante_canvas_id": student_id,
            "actividad_id": assignment_id, "accion": "intento_extra_agregado",
            "intentos_agregados": intentos_a_agregar,
            "intentos_extras_totales": nuevos_extras,
            "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        return True
    print(f"❌ Error al agregar intentos: {response.status_code} — {response.text}")
    return False

def gestionar_intentos_actividad(course_id, actividad_info, student_id, student_name):
    if not actividad_info.get('quiz_id'):
        return True
    intentos_disp = actividad_info.get('intentos_disponibles', 0)
    if intentos_disp == 'Ilimitado':
        print("   ♾️  Intentos ilimitados")
        return True
    if intentos_disp > 0:
        print(f"   ✅ {intentos_disp} intento(s) disponible(s)")
        return True
    print(f"   🔴 Sin intentos disponibles  "
          f"(realizados: {actividad_info.get('intentos_realizados',0)} | "
          f"permitidos: {actividad_info.get('intentos_permitidos',0)} | "
          f"extras: {actividad_info.get('intentos_extras',0)})")
    print("   1. Agregar intentos extras")
    print("   2. Saltar esta actividad")
    print("   3. Cancelar")
    opcion = input("   Seleccione (1/2/3): ").strip()
    if opcion == '1':
        while True:
            try:
                cantidad = int(input("   ¿Cuántos intentos extras? (1-10): ").strip())
                if 1 <= cantidad <= 10:
                    break
                print("   ⚠️  Entre 1 y 10")
            except ValueError:
                print("   ⚠️  Número válido requerido")
        return agregar_intento_extra(course_id, actividad_info['id'], student_id, cantidad)
    elif opcion == '2':
        print("   ⏭️  Saltando...")
        return False
    else:
        print("   🚫 Cancelado")
        return False


# ==================== BULK RETRIEVAL DE ACTIVIDADES ====================

def obtener_actividades_con_datos_completos(course_id, student_id):
    # La respuesta NO depende del estudiante: include[]=overrides trae todos
    # los overrides de cada actividad, y mas abajo se busca en esa lista el del
    # student_id. Por eso se puede cachear por curso; lo que sigue siendo por
    # estudiante (submissions, override propio) se calcula despues.
    if course_id in _cache_assignments:
        raw_assignments = _cache_assignments[course_id]
    else:
        raw_assignments = list(client.paginate(
            f"courses/{course_id}/assignments",
            params={"include[]": "overrides", "per_page": 100}
        ))
        _cache_assignments[course_id] = raw_assignments

    raw_quizzes = [a for a in raw_assignments if 'online_quiz' in a.get('submission_types', [])]
    if not raw_quizzes:
        return []

    print(f"   🔍 Obteniendo calificaciones ({len(raw_quizzes)} quizzes)...")
    submissions_map = obtener_submissions_estudiante_bulk(course_id, student_id)

    actividades_completas = []
    for assignment in raw_quizzes:
        a_id    = assignment['id']
        quiz_id = assignment.get('quiz_id')

        allowed_attempts = assignment.get('allowed_attempts', -1)
        if quiz_id:
            quiz_settings = obtener_quiz_settings(course_id, quiz_id)
            if quiz_settings:
                allowed_attempts = quiz_settings.get('allowed_attempts', allowed_attempts)

        submission = submissions_map.get(a_id)
        if submission is None:
            submission = obtener_submission_individual(course_id, a_id, student_id) or {}

        assignment_tmp = dict(assignment)
        assignment_tmp['allowed_attempts'] = allowed_attempts
        info_intentos = calcular_intentos_disponibles(assignment_tmp, submission)

        target_due_at = target_unlock_at = target_lock_at = None
        tiene_override_personal = False

        for override in assignment.get('overrides', []):
            if student_id in override.get('student_ids', []):
                target_due_at    = override.get('due_at')
                target_unlock_at = override.get('unlock_at')
                target_lock_at   = override.get('lock_at')
                tiene_override_personal = True
                break

        # Sin override propio manda la fecha BASE de la actividad, leida de
        # assignment y NO de all_dates. all_dates crece con una entrada por
        # cada override que exista en el curso, asi que su contenido depende
        # de a quien se le amplio antes; como la lista de assignments se
        # cachea por curso, leer de ahi le mostraba a los demas estudiantes
        # el calendario de un companero ya ampliado y los dejaba en
        # 'sin_vencidas'. assignment['due_at'] es la fecha base y no se
        # mueve cuando se crea el override de otro.
        if not tiene_override_personal:
            target_due_at    = assignment.get('due_at')
            target_unlock_at = assignment.get('unlock_at')
            target_lock_at   = assignment.get('lock_at')

        due_at_parsed = due_at_local = None
        if target_due_at:
            due_at_parsed = datetime.fromisoformat(target_due_at.replace('Z', '+00:00'))
            due_at_local  = due_at_parsed - timedelta(hours=5)

        actividades_completas.append({
            'id':                    a_id,
            'name':                  assignment.get('name'),
            'due_at':                target_due_at,
            'due_at_parsed':         due_at_parsed,
            'due_at_local':          due_at_local,
            'unlock_at':             target_unlock_at,
            # La efectiva (de arriba) es la del override si lo tiene; la base
            # es la de la actividad. Se separan porque el override que se crea
            # hereda la BASE, no la efectiva: un override viejo sin apertura
            # tiene la efectiva en None y heredar de ahí no arreglaría nada.
            'unlock_at_base':        assignment.get('unlock_at'),
            'lock_at':               target_lock_at,
            'points_possible':       assignment.get('points_possible', 0),
            'submission_types':      assignment.get('submission_types', []),
            'has_overrides':         bool(assignment.get('overrides')),
            'tiene_override_personal': tiene_override_personal,
            'quiz_id':               quiz_id,
            'allowed_attempts':      allowed_attempts,
            'intentos_disponibles':  info_intentos['intentos_disponibles'],
            'intentos_realizados':   info_intentos['intentos_realizados'],
            'intentos_permitidos':   info_intentos['intentos_permitidos'],
            'intentos_extras':       info_intentos['intentos_extras'],
            'score':                 submission.get('score'),
            'grade':                 submission.get('grade'),
            'workflow_state':        submission.get('workflow_state', 'unsubmitted'),
            'calificacion_display':  _formatear_calificacion_display(
                submission, assignment.get('points_possible', 0)),
        })

    return actividades_completas


# ==================== EXTENSIÓN DE ACTIVIDADES ====================

def unlock_base_actividad(course_id, assignment_id):
    """La unlock_at DE LA ACTIVIDAD, no la efectiva del estudiante.

    Hay que distinguirlas: `obtener_actividades_con_datos_completos` devuelve
    en 'unlock_at' la fecha que le aplica al estudiante —la de su override si
    lo tiene—, y justo los estudiantes con un override sin apertura tienen ahí
    None. Heredar de eso no arreglaría nada; la fecha que se quiere copiar es
    la base, la que ven los compañeros.

    Se lee de la caché de actividades del curso, que ya está llena en el flujo
    normal; solo pide la actividad cuando no está. Devuelve None si no se
    puede saber, y entonces el override se crea sin apertura igual que antes:
    fallar la ampliación entera por no poder leer una fecha sería peor.
    """
    for actividad in _cache_assignments.get(course_id) or []:
        if actividad.get('id') == assignment_id:
            return actividad.get('unlock_at')
    try:
        datos = client.get(f"courses/{course_id}/assignments/{assignment_id}",
                           operation=f"Actividad {assignment_id} (curso {course_id})")
    except CanvasAPIError as e:
        print(f"   ⚠️  No se pudo leer la apertura de la actividad {assignment_id}: {e}")
        return None
    return (datos or {}).get('unlock_at')


def _abre_despues_del_cierre(unlock_iso, fecha_fin_iso):
    """¿La apertura queda DESPUÉS del cierre nuevo?

    Canvas rechaza un override así ("Lock date cannot be before unlock date"),
    y pasaría al ampliar una actividad que todavía no ha abierto con un cierre
    anterior a su apertura. Antes no ocurría porque el campo no se mandaba; al
    mandarlo hay que cubrirlo, o una ampliación que funcionaba pasaría a dar
    400. En ese caso se omite la apertura y la ampliación sigue adelante.

    La comparación se hace sin zona horaria a propósito: la apertura viene de
    Canvas en UTC y el cierre se teclea en hora local, así que hay hasta 5
    horas de desfase. Da igual — esto no afina minutos, detecta una inversión
    de días.
    """
    try:
        apertura = datetime.fromisoformat(str(unlock_iso).replace('Z', '+00:00'))
        cierre = datetime.fromisoformat(str(fecha_fin_iso).replace('Z', '+00:00'))
    except (ValueError, TypeError):
        return False
    return apertura.replace(tzinfo=None) > cierre.replace(tzinfo=None)


def extender_actividad_estudiante(course_id, assignment_id, student_id, fecha_inicio,
                                   fecha_fin, assignment_name, estudiante_info):
    """Amplía una actividad para UN estudiante, con un override personal.

    `fecha_inicio=None` significa CONSERVAR el inicio: el estudiante debe
    seguir viendo la actividad desde el mismo día que sus compañeros. Es lo
    que necesita la opción 5, donde el que llegó tarde necesita más plazo para
    entregar, no que la actividad se le vuelva a esconder hasta la fecha de la
    corrida.

    CONSERVAR EL INICIO ES MANDARLO, NO OMITIRLO. Antes el campo se dejaba
    fuera del alta, suponiendo que un override solo pisa las fechas que trae y
    que el estudiante heredaría el unlock_at de la actividad. No es así: el
    override se queda SIN fecha de apertura y esa es la que vale para él. Por
    eso ahora, cuando no se pasa una fecha, se resuelve la que corresponde y
    se manda explícita:

        1. la del override que ya tuviera (no se le pisa una decisión previa),
        2. si no, la unlock_at BASE de la actividad — la misma que ven los
           demás, que es lo que "conservar el inicio" siempre quiso decir.

    Solo se omite cuando no hay ninguna de las dos, o cuando la apertura cae
    después del cierre nuevo (ver `_abre_despues_del_cierre`)."""
    try:
        override_existente = obtener_override_del_estudiante(course_id, assignment_id, student_id)
    except CanvasAPIError as e:
        # Sin certeza sobre el override existente NO se crea uno nuevo
        # (riesgo de duplicado); la actividad se reporta como fallida.
        print(f"❌ No se pudo consultar overrides de '{assignment_name}': {e}")
        return False

    override = {
        "student_ids": [student_id],
        "title":       f"Extension para {estudiante_info['name']}",
        "due_at":      fecha_fin,
        "lock_at":     fecha_fin,
    }
    if fecha_inicio is not None:
        override["unlock_at"] = fecha_inicio
    else:
        apertura = ((override_existente or {}).get("unlock_at")
                    or unlock_base_actividad(course_id, assignment_id))
        if apertura and not _abre_despues_del_cierre(apertura, fecha_fin):
            override["unlock_at"] = apertura

    payload = {"assignment_override": override}
    if override_existente:
        oid      = override_existente['id']
        print(f"   🔄 Override existente (ID: {oid}). Reprogramando...")
        response = client.request("PUT", f"courses/{course_id}/assignments/{assignment_id}/overrides/{oid}", json=payload)
        accion   = "actualizada"
    else:
        print(f"   ✨ Creando override nuevo...")
        response = client.request("POST", f"courses/{course_id}/assignments/{assignment_id}/overrides", json=payload)
        accion   = "creada"

    if response.status_code in (200, 201):
        print(f"✅ Extensión {accion}: '{assignment_name}'")
        _cache_overrides_curso.pop(course_id, None)
        # El override cambio: la lista cacheada de assignments quedo vieja.
        _cache_assignments.pop(course_id, None)
        log_ampliaciones.append({
            "curso_id":             course_id,
            "estudiante_canvas_id": student_id,
            "estudiante_sis_id":    estudiante_info.get('sis_user_id', 'N/A'),
            "estudiante_nombre":    estudiante_info['name'],
            "actividad_id":         assignment_id,
            "actividad_nombre":     assignment_name,
            # Lo que quedó de verdad en el override, no lo que se pidió.
            # "(sin apertura)" solo sale cuando no había ninguna que heredar o
            # cuando abría después del cierre nuevo.
            "fecha_inicio":         override.get("unlock_at", "(sin apertura)"),
            "fecha_fin":            fecha_fin,
            "fecha_procesado":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "accion":               f"extension_fechas_{accion}",
        })
        return True
    print(f"❌ Error ({response.status_code}): {response.text}")
    return False


# ==================== FECHAS DEL CURSO ====================

def ampliar_fechas_curso(course_id, nueva_fecha_inicio=None, nueva_fecha_fin=None):
    payload = {"course": {}}
    if nueva_fecha_inicio:
        payload["course"]["start_at"] = (nueva_fecha_inicio.isoformat()
                                         if isinstance(nueva_fecha_inicio, datetime)
                                         else nueva_fecha_inicio)
    if nueva_fecha_fin:
        payload["course"]["end_at"] = (nueva_fecha_fin.isoformat()
                                       if isinstance(nueva_fecha_fin, datetime)
                                       else nueva_fecha_fin)
    response = client.request("PUT", f"courses/{course_id}", json=payload)
    if 200 <= response.status_code < 300:
        print("✅ Fechas del curso actualizadas")
        _cache_fechas_cursos.pop(course_id, None)
        return True
    print(f"❌ Error ({response.status_code}): {response.text}")
    return False

def validar_fechas_actividad(fecha_inicio_actividad, fecha_fin_actividad, fechas_curso):
    fecha_curso_fin = None
    for campo in ('course_end_at', 'term_end_at'):
        if fechas_curso.get(campo):
            fecha_curso_fin = datetime.fromisoformat(
                fechas_curso[campo].replace('Z', '+00:00')).replace(tzinfo=None)
            break
    if not fecha_curso_fin:
        return {'valido': True, 'mensaje': '⚠️  Curso sin fecha de fin definida',
                'fecha_curso_fin': None}
    ffa = (fecha_fin_actividad.replace(tzinfo=None)
           if hasattr(fecha_fin_actividad, 'tzinfo') and fecha_fin_actividad.tzinfo
           else fecha_fin_actividad)
    if isinstance(ffa, str):
        ffa = datetime.fromisoformat(ffa.replace('Z', '+00:00')).replace(tzinfo=None)
    if ffa > fecha_curso_fin:
        dias = (ffa - fecha_curso_fin).days
        return {'valido': False,
                'mensaje': (f"⚠️  La fecha fin ({ffa.strftime('%d/%m/%Y')}) excede "
                            f"la del curso ({fecha_curso_fin.strftime('%d/%m/%Y')}) "
                            f"por {dias} día(s)"),
                'fecha_curso_fin': fecha_curso_fin}
    return {'valido': True, 'mensaje': '✅ Fechas dentro del rango del curso',
            'fecha_curso_fin': fecha_curso_fin}


# ==================== PRESETS DE FECHAS ====================

PRESETS_FECHAS = {
    '1': {'label': 'Sáb → Mar  (inmediato)',        'inicio_dia': 5, 'semanas': 0, 'dias_duracion': 3},
    '2': {'label': 'Mié → Sáb  (inmediato)',        'inicio_dia': 2, 'semanas': 0, 'dias_duracion': 3},
    '3': {'label': 'Sáb → Mar  (siguiente semana)', 'inicio_dia': 5, 'semanas': 1, 'dias_duracion': 3},
}

def _proximo_dia_semana(dia_objetivo, semanas_adicionales=0):
    hoy = datetime.now()
    dias_hasta = (dia_objetivo - hoy.weekday()) % 7
    return (hoy + timedelta(days=dias_hasta + semanas_adicionales * 7)).replace(
        hour=0, minute=0, second=0, microsecond=0)

def calcular_fechas_preset(preset_key):
    preset = PRESETS_FECHAS.get(preset_key)
    if not preset:
        return None, None
    fecha_inicio = _proximo_dia_semana(preset['inicio_dia'], preset['semanas'])
    fecha_fin    = (fecha_inicio + timedelta(days=preset['dias_duracion'])).replace(
        hour=23, minute=55, second=0)
    return fecha_inicio, fecha_fin

def solicitar_fechas_extension(fechas_curso=None):
    print("\n🎯 SELECCIÓN DE FECHAS DE EXTENSIÓN")
    print("=" * 62)
    if fechas_curso:
        for campo, label in (('course_end_at', 'curso'), ('term_end_at', 'término')):
            if fechas_curso.get(campo):
                fl = datetime.fromisoformat(fechas_curso[campo].replace('Z', '+00:00'))
                print(f"⚠️  Fecha límite del {label}: {fl.strftime('%d/%m/%Y %H:%M')}")
                break
        print()
    previews     = {key: calcular_fechas_preset(key) for key in PRESETS_FECHAS}
    fecha_inicio = fecha_fin = None
    while fecha_inicio is None:
        print("  Op  │ Rango                          │ Fechas calculadas")
        print("  ────┼────────────────────────────────┼─────────────────────────────")
        for key, (fi, ff) in previews.items():
            label = PRESETS_FECHAS[key]['label']
            rango = f"{fi.strftime('%d/%m/%Y')} → {ff.strftime('%d/%m/%Y')}"
            print(f"  {key}️⃣   │ {label:<30} │ {rango}")
        print(f"  4️⃣   │ {'Fechas manuales':<30} │ (ingresar manualmente)")
        print("  ────┴────────────────────────────────┴─────────────────────────────")
        modo = input("\nSeleccione (1/2/3/4): ").strip()
        if modo in ('1', '2', '3'):
            fi_p, ff_p = previews[modo]
            print(f"\n💡 {PRESETS_FECHAS[modo]['label']}")
            print(f"   🟢 {fi_p.strftime('%d/%m/%Y')} 00:00  →  🔴 {ff_p.strftime('%d/%m/%Y')} 23:55")
            if input("¿Confirmar? (s/n): ").strip().lower() in ('s', 'si', 'sí', 'y', 'yes'):
                fecha_inicio, fecha_fin = fi_p, ff_p
            else:
                print("↩️  Volviendo...\n")
        elif modo == '4':
            while True:
                try:
                    fecha_inicio = datetime.strptime(
                        input("Fecha inicio (DD/MM/YYYY): ").strip(), "%d/%m/%Y"
                    ).replace(hour=0, minute=0, second=0)
                    break
                except ValueError:
                    print("❌ Use DD/MM/YYYY")
            while True:
                try:
                    fecha_fin = datetime.strptime(
                        input("Fecha fin (DD/MM/YYYY): ").strip(), "%d/%m/%Y"
                    ).replace(hour=23, minute=55, second=0)
                    break
                except ValueError:
                    print("❌ Use DD/MM/YYYY")
        else:
            print("❌ Opción no válida.\n")
    if fechas_curso:
        validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
        print(f"\n{validacion['mensaje']}")
        if not validacion['valido']:
            print("\n⚠️  OPCIONES:")
            print("1. Usar estas fechas de todas formas")
            print("2. Ajustar las fechas")
            print("3. Ampliar las fechas del curso primero")
            if input("Seleccione (1/2/3): ").strip() == '3':
                return None, None, True
    return fecha_inicio, fecha_fin, False


def solicitar_cierre_y_apertura(etiqueta_alcance):
    """Fechas de la opción 5: el cierre siempre, la apertura solo si se pide.

    Devuelve (fecha_inicio | None, fecha_fin | None). `fecha_inicio=None` NO
    significa "sin apertura": significa que cada estudiante conserva la de su
    actividad, que es lo que hace `extender_actividad_estudiante` — le copia
    al override el unlock_at que la actividad ya tiene.

    Que la apertura sea opcional y que por defecto no se toque es lo que pide
    el caso: al estudiante de matrícula tardía hay que darle más plazo para
    entregar, no volver a esconderle una actividad que ya veía. Fijar una
    fecha aquí la mueve PARA TODOS los de la corrida, así que se pregunta
    aparte y con la consecuencia escrita delante.
    """
    print("\n" + "═" * 62)
    print("  📅 FECHA DE CIERRE")
    print(f"     {etiqueta_alcance}")
    print("═" * 62)
    fecha_inicio_preset, fecha_fin, _ = solicitar_fechas_extension(None)
    if not fecha_fin:
        return None, None

    print("\n" + "═" * 62)
    print("  🟢 FECHA DE INICIO (apertura)")
    print("═" * 62)
    print("  1. Conservar la de cada actividad  (recomendado)")
    print("       Cada estudiante sigue viendo la actividad desde el mismo")
    print("       día que sus compañeros. Es lo que necesita una ampliación.")
    print("  2. Fijar una fecha de inicio para todos")
    print("       ⚠️  Mueve la apertura: una fecha futura le ESCONDE la")
    print("       actividad a quien ya la tenía visible.")

    if (input("\nSeleccione (1/2) [1]: ").strip() or "1") != "2":
        print("\n  🟢 Inicio: el de cada actividad (sin cambios)")
        return None, fecha_fin

    # El inicio del preset sirve de sugerencia: es el que el operador acaba de
    # ver en la tabla de arriba, así que ENTER lo acepta sin volver a teclearlo.
    sugerencia = fecha_inicio_preset.strftime("%d/%m/%Y") if fecha_inicio_preset else ""
    etiqueta = f" [{sugerencia}]" if sugerencia else ""
    while True:
        texto = input(f"\n  Fecha de inicio (DD/MM/YYYY){etiqueta}: ").strip()
        if not texto and fecha_inicio_preset:
            fecha_inicio = fecha_inicio_preset
        else:
            try:
                fecha_inicio = datetime.strptime(texto, "%d/%m/%Y").replace(
                    hour=0, minute=0, second=0)
            except ValueError:
                print("  ❌ Use DD/MM/YYYY")
                continue
        # Canvas rechaza el override entero si la apertura cae tras el cierre.
        if fecha_inicio > fecha_fin:
            print(f"  ❌ La apertura ({fecha_inicio.strftime('%d/%m/%Y')}) es posterior "
                  f"al cierre ({fecha_fin.strftime('%d/%m/%Y %H:%M')}). "
                  "Canvas rechazaría la ampliación.")
            continue
        print(f"\n  🟢 Inicio: {fecha_inicio.strftime('%d/%m/%Y %H:%M')}  "
              "(se aplica a TODOS los de la corrida)")
        return fecha_inicio, fecha_fin


# ==================== ESTUDIANTE / CURSOS ====================

def obtener_estudiante_por_sis_id(sis_user_id):
    """Lookup exacto users/sis_user_id:{id}. (search_term solo devolvía la
    primera página de coincidencias: con >10 resultados el estudiante podía
    no aparecer y reportarse como 'no encontrado' falso.)"""
    usuario = client.get_by_sis_user_id(sis_user_id)
    if usuario is None:
        print(f"❌ No se encontró usuario con SIS_ID/PIDM: {sis_user_id}")
    return usuario

def obtener_cursos_estudiante(student_id):
    params = {"enrollment_state": "active", "include[]": "term", "per_page": 100}
    return list(client.paginate(f"users/{student_id}/courses", params=params))


# ==================== FEATURE: AMPLIACIÓN DE ESTUDIANTES TARDÍOS ====================

def leer_csv_estudiantes_tardios(ruta_csv):
    """
    Lee el CSV de estudiantes tardíos y retorna (registros, errores).

    Columnas esperadas (case-insensitive, cualquier orden):
      PIDM      → identificador del estudiante (= sis_user_id en Canvas)
      curso_id  → ID numérico del curso en Canvas (el que aparece en la URL)

    Ejemplo de archivo válido:
      PIDM,curso_id
      12345678,1234
      87654321,5678

    Retorna:
      registros  → list[dict]  con claves 'pidm' y 'curso_id'
      errores    → list[str]   con advertencias de filas ignoradas
      Si el archivo no existe o es ilegible: (None, [str])
    """
    try:
        with open(ruta_csv, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)

            if not reader.fieldnames:
                return None, ["❌ El CSV está vacío o no tiene encabezados."]

            # Mapeo flexible de nombres de columna (strip + lowercase)
            cols_norm = {k.lower().strip(): k for k in reader.fieldnames}

            pidm_col = next(
                (cols_norm[c] for c in ('pidm', 'sis_user_id', 'sis_id') if c in cols_norm),
                None)
            curso_col = next(
                (cols_norm[c] for c in
                 ('curso_id', 'id_curso', 'course_id', 'id url del curso', 'id_url_curso')
                 if c in cols_norm),
                None)

            if not pidm_col:
                return None, [
                    f"❌ Columna PIDM no encontrada. "
                    f"Columnas disponibles: {list(reader.fieldnames)}\n"
                    f"   Nombres aceptados: PIDM, sis_user_id, sis_id"]
            if not curso_col:
                return None, [
                    f"❌ Columna curso_id no encontrada. "
                    f"Columnas disponibles: {list(reader.fieldnames)}\n"
                    f"   Nombres aceptados: curso_id, id_curso, course_id, "
                    f"'ID URL del curso'"]

            registros = []
            errores   = []
            vistos    = set()   # deduplicar (PIDM, curso_id)

            for num_fila, row in enumerate(reader, start=2):
                pidm     = str(row.get(pidm_col, '')  or '').strip()
                curso_id = str(row.get(curso_col, '') or '').strip()

                if not pidm or not curso_id:
                    errores.append(f"Fila {num_fila}: valores vacíos — ignorada")
                    continue
                if not curso_id.isdigit():
                    errores.append(
                        f"Fila {num_fila}: curso_id '{curso_id}' no es numérico — ignorada")
                    continue

                clave = (pidm, curso_id)
                if clave in vistos:
                    errores.append(f"Fila {num_fila}: duplicado ({pidm}, {curso_id}) — ignorado")
                    continue
                vistos.add(clave)

                registros.append({'pidm': pidm, 'curso_id': curso_id})

        return registros, errores

    except FileNotFoundError:
        return None, [f"❌ Archivo no encontrado: {ruta_csv}"]
    except Exception as e:
        return None, [f"❌ Error al leer el CSV: {e}"]


def flujo_ampliacion_estudiantes_tardios():
    """
    [Opción 5] Ampliación de estudiantes tardíos.

    ES EL PROCESO MASIVO. Para una ampliación PUNTUAL —una lista corta por ID
    SIS, con vista previa e informe por actividad— está
    04_activities/ampliacion_tardios/00_ampliacion_por_sis.py, que importa
    este mismo motor. Son casos distintos: el masivo necesita reanudarse tras
    un corte, el puntual necesita que alguien vea qué va a pasar antes de que
    pase.

    Acepta dos fuentes, ambas en la carpeta del script:

      • Excel (.xlsx) — la base institucional de matrículas tardías, con
        columnas ID SIS, PIDM y PERIODO. Son miles de filas, así que tiene su
        propio recorrido con filtro por período y checkpoint reanudable
        (flujo_tardios_desde_excel).

      • CSV (.csv) — una lista corta armada a mano, con PIDM y el id numérico
        del curso en Canvas. Es el flujo que sigue esta función.

    Con el CSV, por cada registro:
      1. Busca el estudiante en Canvas por PIDM (= sis_user_id)
      2. Obtiene todas las actividades quiz del curso para ese estudiante
      3. Filtra las que están vencidas O próximas a vencer (umbral configurable)
         • La fecha efectiva considera el override personal si ya existe
         • Si el override ya tiene fecha futura → la actividad queda ACTIVA
           y se excluye automáticamente (ya está cubierta)
      4. Muestra una vista previa completa antes de aplicar nada
      5. Aplica extensiones con el preset de fechas elegido al inicio
    """
    print("\n" + "═" * 62)
    print("  📥  AMPLIACIÓN DE ESTUDIANTES TARDÍOS")
    print("═" * 62)
    print("\n  Detecta las actividades quiz vencidas de cada estudiante y")
    print("  aplica extensiones de fechas en lote, desde la base Excel de")
    print("  matrículas tardías o desde un CSV armado a mano.")

    # ── Ubicar el directorio del script ───────────────────────────────────
    try:
        script_dir = str(carpeta_script(__file__))
    except NameError:
        script_dir = os.getcwd()

    print(f"\n📁 Directorio: {script_dir}")

    # ── Fuentes aceptadas ──────────────────────────────────────────────────
    print("\n" + "─" * 62)
    print("  Fuentes aceptadas (el archivo va en la carpeta del script):")
    print()
    print("  • Excel (.xlsx) — base institucional de matrículas tardías")
    print("      columnas: ID SIS (sis_course_id), PIDM y PERIODO")
    print("      amplía las actividades quiz YA VENCIDAS")
    print()
    print("  • CSV (.csv) — lista corta armada a mano")
    print("      PIDM,curso_id")
    print("      12345678,1234")
    print("      amplía vencidas + próximas a vencer (umbral configurable)")
    print("─" * 62)

    nombre = input(f"\nNombre del archivo [{NOMBRE_BASE_TARDIOS}]: ").strip()
    if not nombre:
        nombre = NOMBRE_BASE_TARDIOS

    ruta = Path(script_dir) / nombre

    # La base de tardíos es Excel y la lista manual es CSV: son dos recorridos
    # distintos (uno con checkpoint, el otro con vista previa completa), así que
    # la extensión decide cuál se ejecuta en vez de forzar uno solo.
    if ruta.suffix.lower() in ('.xlsx', '.xlsm', '.xls'):
        flujo_tardios_desde_excel(ruta)
        return
    if not ruta.suffix:
        ruta = ruta.with_suffix('.csv')

    ruta_csv = str(ruta)
    print(f"\n🔍 Leyendo: {ruta_csv}")

    # ── Leer y validar CSV ─────────────────────────────────────────────────
    registros, errores_csv = leer_csv_estudiantes_tardios(ruta_csv)

    if errores_csv:
        print(f"\n⚠️  Advertencias del CSV ({len(errores_csv)}):")
        for e in errores_csv[:10]:
            print(f"   {e}")
        if len(errores_csv) > 10:
            print(f"   … y {len(errores_csv) - 10} más")

    if registros is None:
        return
    if not registros:
        print("❌ El CSV no contiene registros válidos.")
        return

    pidms_unicos  = len(set(r['pidm']     for r in registros))
    cursos_unicos = len(set(r['curso_id'] for r in registros))
    print(f"\n✅ {len(registros)} registro(s)  |  "
          f"{pidms_unicos} estudiante(s)  |  {cursos_unicos} curso(s)")

    # ── Umbral configurable por ejecución ──────────────────────────────────
    print(f"\n⚙️  Umbral actual: vencidas + próximas (≤{UMBRAL_DIAS_PROXIMAS} día(s))")
    print(f"   Con umbral=1: un lunes amplía lo que vence el martes o antes.")
    cambiar_umbral = input("¿Cambiar el umbral para esta ejecución? (s/n): ").strip().lower()
    if cambiar_umbral in ('s', 'si', 'sí', 'y', 'yes'):
        while True:
            try:
                umbral_local = int(input("Nuevo umbral en días (1-7): ").strip())
                if 1 <= umbral_local <= 7:
                    break
                print("⚠️  Ingrese un valor entre 1 y 7")
            except ValueError:
                print("⚠️  Número válido requerido")
    else:
        umbral_local = UMBRAL_DIAS_PROXIMAS

    # ── Fechas de extensión — se piden una sola vez ────────────────────────
    fecha_inicio, fecha_fin = solicitar_cierre_y_apertura(
        "Aplica a todos los estudiantes del CSV.")
    if not fecha_fin:
        print("❌ No se pudieron establecer las fechas.")
        return

    # fecha_inicio es None salvo que se haya pedido mover la apertura. Con
    # None, `extender_actividad_estudiante` le copia a cada override el
    # unlock_at de su propia actividad.
    fecha_inicio_iso = fecha_inicio.isoformat() if fecha_inicio else None
    apertura_str = (fecha_inicio.strftime("%d/%m/%Y %H:%M") if fecha_inicio
                    else "el de cada actividad")
    fecha_fin_iso = fecha_fin.isoformat()
    fecha_fin_str = fecha_fin.strftime("%d/%m/%Y %H:%M")
    print(f"\n✅ 🔴 Nuevo cierre: {fecha_fin_str}   |   🟢 Inicio: {apertura_str}")

    # Límite de elegibilidad: fin del día N días hacia adelante
    ahora  = datetime.now()
    limite = (ahora + timedelta(days=umbral_local)).replace(hour=23, minute=59, second=59)

    # ── Fase de análisis: construir plan de ampliaciones ───────────────────
    print(f"\n{'═'*62}")
    print(f"  🔍 ANÁLISIS DE ACTIVIDADES ELEGIBLES")
    print(f"     Criterio: vencidas + próximas a vencer (≤{umbral_local} día(s))")
    print(f"{'═'*62}")

    # Cache de búsquedas de estudiante para no repetir llamadas al API
    cache_estudiantes = {}   # pidm → info_dict | None

    # Plan final: { pidm → { estudiante, cursos: { curso_id → { nombre, actividades[] } } } }
    plan          = {}
    no_procesados = []   # filas con error para mostrar al final

    for registro in registros:
        pidm     = registro['pidm']
        curso_id = registro['curso_id']

        # ── Buscar estudiante (con caché por PIDM) ─────────────────────────
        if pidm not in cache_estudiantes:
            print(f"\n  👤 PIDM {pidm}…")
            est = obtener_estudiante_por_sis_id(pidm)
            cache_estudiantes[pidm] = est
            if est:
                print(f"     ✅ {est['name']}")
            else:
                no_procesados.append(
                    f"PIDM {pidm}: no encontrado en Canvas")

        est = cache_estudiantes[pidm]
        if not est:
            continue

        # ── Obtener actividades del curso para este estudiante ─────────────
        print(f"     📘 Curso {curso_id}…", end=' ', flush=True)

        # Obtener nombre del curso (usa caché interno de obtener_fechas_curso)
        fechas_c    = obtener_fechas_curso(curso_id)
        nombre_curso = (fechas_c.get('course_name', f'Curso {curso_id}')
                        if fechas_c else f'Curso {curso_id}')

        try:
            actividades = obtener_actividades_con_datos_completos(curso_id, est['id'])
        except CanvasAPIError as e:
            print(f"error de API: {e}")
            no_procesados.append(
                f"PIDM {pidm} / Curso {curso_id} ({nombre_curso}): error de API — {e}")
            continue

        if not actividades:
            print("sin actividades quiz")
            no_procesados.append(
                f"PIDM {pidm} / Curso {curso_id} ({nombre_curso}): sin actividades quiz")
            continue

        # ── Filtrar elegibles ──────────────────────────────────────────────
        # Una actividad es elegible si su fecha efectiva (override personal si existe,
        # o base del curso) cae dentro del límite de elegibilidad.
        # Las que tienen override con fecha FUTURA aparecerán como ACTIVAS y
        # quedan excluidas automáticamente (due_at_local > limite).
        elegibles = []
        for act in actividades:
            due = act.get('due_at_local')
            if due is None:
                continue   # Sin fecha → siempre disponible, no necesita extensión

            due_n = (due.replace(tzinfo=None)
                     if hasattr(due, 'tzinfo') and due.tzinfo else due)

            if due_n <= limite:
                elegibles.append(act)

        total_str = f"{len(elegibles)} elegible(s) de {len(actividades)}"
        print(f"{'⚡ ' + total_str if elegibles else '⚪ ninguna elegible de ' + str(len(actividades))}")

        if not elegibles:
            continue

        # ── Agregar al plan ────────────────────────────────────────────────
        if pidm not in plan:
            plan[pidm] = {'estudiante': est, 'cursos': {}}
        plan[pidm]['cursos'][curso_id] = {
            'nombre':      nombre_curso,
            'actividades': elegibles,
        }

    # ── Si no hay nada que ampliar, salir ─────────────────────────────────
    if not plan:
        print(f"\n{'═'*62}")
        print("  ⚪ No se encontraron actividades elegibles para ampliar.")
        if no_procesados:
            print(f"\n  ⚠️  Registros no procesados ({len(no_procesados)}):")
            for np in no_procesados:
                print(f"     • {np}")
        print(f"{'═'*62}")
        return

    # ── Vista previa completa ──────────────────────────────────────────────
    total_estudiantes = len(plan)
    total_cursos      = sum(len(p['cursos']) for p in plan.values())
    total_actividades = sum(
        len(c['actividades'])
        for p in plan.values()
        for c in p['cursos'].values()
    )

    print(f"\n{'═'*62}")
    print("  📋 VISTA PREVIA DE AMPLIACIONES")
    print(f"  📅 Nuevo cierre: {fecha_fin_str}   |   🟢 Inicio: {apertura_str}")
    print(f"  ⚙️  Umbral aplicado: ≤{umbral_local} día(s)")
    print(f"{'═'*62}")

    for pidm, datos in plan.items():
        est = datos['estudiante']
        print(f"\n  👤 {est['name']}  (PIDM: {pidm})")
        print(f"  {'─'*58}")
        for curso_id, info_curso in datos['cursos'].items():
            print(f"\n    📘 {info_curso['nombre']}  (ID: {curso_id})")
            for act in info_curso['actividades']:
                estado = _calcular_estado_fecha(
                    act.get('due_at_local'), act.get('tiene_override_personal', False))
                override_tag = '  🔵' if act.get('tiene_override_personal') else ''
                nombre_fmt   = (act['name'][:45] + '…') if len(act['name']) > 47 else act['name']
                print(f"       {estado['emoji']}  {nombre_fmt:<48} {estado['label']}{override_tag}")

    print(f"\n{'═'*62}")
    print(f"  📊 RESUMEN:  {total_estudiantes} estudiante(s)  |  "
          f"{total_cursos} curso(s)  |  {total_actividades} actividad(es)")
    print(f"{'═'*62}")

    if no_procesados:
        print(f"\n  ⚠️  Registros NO procesados ({len(no_procesados)}):")
        for np in no_procesados:
            print(f"     • {np}")

    # ── Confirmación ───────────────────────────────────────────────────────
    print()
    confirmacion = input(
        "❓ ¿Confirma la ampliación para todos los estudiantes de la vista previa? (s/n): "
    ).strip().lower()
    if confirmacion not in ('s', 'si', 'sí', 'y', 'yes'):
        print("❌ Operación cancelada.")
        return

    # ── Ejecución ──────────────────────────────────────────────────────────
    print(f"\n{'═'*62}")
    print("  🔄 APLICANDO EXTENSIONES…")
    print(f"{'═'*62}")

    resumen_final = []   # [ {nombre_est, pidm, cursos_ok, cursos_fail, act_ok, act_fail} ]
    total_ok = total_fail = 0

    for pidm, datos in plan.items():
        est    = datos['estudiante']
        act_ok = act_fail = 0

        print(f"\n  👤 {est['name']}  (PIDM: {pidm})")

        for curso_id, info_curso in datos['cursos'].items():
            print(f"\n    📘 {info_curso['nombre']}")

            for act in info_curso['actividades']:
                print(f"\n    📝 {act['name']}")

                # Gestión de intentos (solo quizzes sin intentos disponibles)
                if not gestionar_intentos_actividad(
                        curso_id, act, est['id'], est['name']):
                    print("    ⏭️  Saltando...")
                    act_fail += 1
                    continue

                # fecha_inicio_iso va en None salvo que se pidiera mover la
                # apertura: el estudiante llegó tarde al aula, lo normal es que
                # no haya que reabrirle nada.
                if extender_actividad_estudiante(
                        curso_id, act['id'], est['id'],
                        fecha_inicio_iso, fecha_fin_iso,
                        act['name'], est):
                    act_ok += 1
                else:
                    act_fail += 1

        resumen_final.append({
            'nombre_est': est['name'],
            'pidm':       pidm,
            'act_ok':     act_ok,
            'act_fail':   act_fail,
        })
        total_ok   += act_ok
        total_fail += act_fail
        print(f"\n    ✅ {act_ok} exitosas  |  ❌ {act_fail} fallidas")

    # ── Resumen final ──────────────────────────────────────────────────────
    print(f"\n{'═'*62}")
    print("  📊 RESULTADO FINAL — AMPLIACIÓN DE ESTUDIANTES TARDÍOS")
    print(f"{'═'*62}")
    print(f"  📅 Nuevo cierre: {fecha_fin_str}   |   🟢 Inicio: {apertura_str}")
    print(f"  ⚙️  Umbral: ≤{umbral_local} día(s)\n")
    for r in resumen_final:
        estado_icon = "✅" if r['act_fail'] == 0 else ("⚠️ " if r['act_ok'] > 0 else "❌")
        print(f"  {estado_icon} {r['nombre_est']} (PIDM: {r['pidm']})")
        print(f"     Exitosas: {r['act_ok']}  |  Fallidas: {r['act_fail']}")
    print(f"\n{'─'*62}")
    print(f"  🎯 TOTAL — Exitosas: {total_ok}  |  Fallidas: {total_fail}  "
          f"|  Estudiantes: {total_estudiantes}")
    print(f"{'═'*62}")

    limpiar_cache()


# ==================== FEATURE: AMPLIACIÓN DESDE LA BASE DE EXCEL (OPCIÓN 6) ====================
#
# Varias personas del área diligencian una base compartida con las solicitudes
# de ampliación. Una fila nueva trae a quién, en qué curso y qué actividad;
# las columnas unlock_at/lock_at NO son la entrada sino el RESULTADO: quedan
# vacías hasta que alguien atiende la solicitud y anota las fechas que aplicó.
#
# De ahí sale el criterio de "pendiente": fila del día cuyas dos columnas de
# fecha están vacías. Una fila con fechas ya se atendió, y una con texto en
# unlock_at es un rechazo del analista ("revisar nombre de la actividad", "no
# se encuentra estudiante en el curso"); ninguna de las dos se vuelve a tocar.
#
# Las fechas a aplicar salen de los mismos presets de la opción 4, elegidos una
# vez por corrida.

HOJA_AMPLIACIONES = "Ampliaciones"

# La base vive en OneDrive y no se puede mover. El default se arma desde
# Path.home() y no con una ruta de usuario escrita a mano, para que funcione
# en la máquina de quien opere. Se puede apuntar a otra copia con la variable
# de entorno AMPLIACIONES_FILE (mismo patrón que FECHAS_SOURCE_DIR en
# 01_fechas_actividades.py).
#
# Un mismo usuario puede tener la carpeta con distinto nombre en cada equipo:
# cuando OneDrive vuelve a sincronizar la cuenta sobre un perfil que ya tenía
# la carpeta, crea "OneDrive - Politécnico Grancolombiano (1)" y deja la
# original vacía. Por eso no se fija una sola ruta: se buscan todas las
# carpetas del tenant y gana la primera donde el archivo exista de verdad.
RUTA_RELATIVA_BASE = (
    Path("Repositorio") / "Ambientes de Aprendizaje" / "2 - Procesos del área"
    / "17 - Asignación de Casos" / "Ampliación de Fechas.xlsx"
)


def _candidatas_base_ampliaciones():
    """Rutas donde puede estar la base, en orden de preferencia.

    La resolución vive en canvas_toolkit.io_utils porque el mismo problema de
    la carpeta duplicada afecta a otros procesos que leen de OneDrive."""
    return candidatas_onedrive(RUTA_RELATIVA_BASE)


BASE_AMPLIACIONES_DEFAULT = _candidatas_base_ampliaciones()[0]

COLUMNAS_BASE = ("username", "sis_course_id", "nombre_examen",
                 "unlock_at", "lock_at", "Fecha de solicitud")


def ruta_base_ampliaciones():
    """Ruta de la base a usar.

    AMPLIACIONES_FILE manda si está definida (aunque no exista: así el aviso
    de "no se encontró" señala la ruta que el operador pidió y no otra). Sin
    ella se devuelve la primera candidata que exista; si ninguna existe, la
    preferida, para que el mensaje de error muestre la ruta esperada."""
    override = os.getenv("AMPLIACIONES_FILE")
    if override:
        return Path(override)
    candidatas = _candidatas_base_ampliaciones()
    for ruta in candidatas:
        if ruta.is_file():
            return ruta
    return candidatas[0]


def _celda_vacia(valor):
    """True si la celda no trae nada utilizable.

    No basta con pd.isna: Excel deja cadenas de espacios que a la vista están
    vacías pero cuentan como valor, y una de esas haría que una solicitud
    pendiente pareciera ya atendida."""
    if valor is None:
        return True
    try:
        if pd.isna(valor):
            return True
    except (TypeError, ValueError):
        pass
    return str(valor).strip() == ""


def _texto(valor):
    """Celda a texto limpio, con la vacía como cadena vacía.

    No se puede usar `str(valor or "")`: una celda vacía de Excel llega como
    NaN, que es un float TRUTHY, así que ese atajo la convierte en el texto
    "nan" — un nombre de actividad que no existe y una fila que se cuela como
    válida hasta fallar contra Canvas."""
    return "" if _celda_vacia(valor) else str(valor).strip()


def _a_fecha(valor):
    """Convierte una celda a date, o None si no se puede.

    dayfirst=True no es un detalle: la columna trae las fechas como texto
    DD/MM/YYYY y sin esto '06/07/2026' se leería como 7 de junio en vez del 6
    de julio. En este archivo hay 139 fechas donde ambos números son <= 12, o
    sea 139 formas de equivocarse de mes en silencio."""
    if _celda_vacia(valor):
        return None
    fecha = pd.to_datetime(valor, errors="coerce", dayfirst=True)
    return None if pd.isna(fecha) else fecha.date()


def _clave_actividad(nombre):
    """Clave para emparejar el nombre del examen con el de Canvas.

    Ignora mayúsculas, espacios de más y TILDES. Lo último importa: en la base
    se escribe 'Evaluacion final' y en Canvas puede estar 'Evaluación final'.
    'revisar nombre de la actividad, debe coincidir' es el rechazo más repetido
    del archivo, y una parte es solo eso."""
    texto = unicodedata.normalize("NFKD", str(nombre or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.lower().split())


def _copiar_base(ruta, prefijo="base_ampliaciones"):
    """Copia la base a un temporal y devuelve la ruta de la copia.

    La base la tienen abierta en Excel varias personas a la vez, y abrirla en
    directo falla con PermissionError. Se trabaja siempre sobre una copia: el
    archivo original no se toca, no se mueve y no se bloquea.

    El prefijo distingue las copias de las distintas bases que lee el script:
    con un nombre único, dos flujos de la misma sesión se pisarían el temporal."""
    destino = Path(tempfile.gettempdir()) / f"{prefijo}_{os.getpid()}{Path(ruta).suffix}"
    shutil.copy2(ruta, destino)
    return destino


def leer_base_ampliaciones(ruta, fechas_objetivo):
    """Lee la base y separa las solicitudes pendientes de las fechas indicadas.

    `fechas_objetivo` es un conjunto de dates: la opción procesa por defecto
    hoy y ayer, porque una solicitud que entra al final del día se registra
    con la fecha de ayer y con un solo día se quedaba sin atender.

    Devuelve (pendientes, descartadas, error). Solo se reportan como
    descartadas las filas de ESAS fechas que no se pueden procesar: las de
    otros días no son un problema, son simplemente otro día, y listarlas
    ahogaría el informe con cientos de líneas.
    """
    # Se acepta tambien una sola date: la firma cambio a un conjunto cuando la
    # opcion paso a cubrir varios dias, y quien llame con una fecha suelta
    # (los tests, o un flujo futuro) no tiene por que envolverla.
    if isinstance(fechas_objetivo, date):
        fechas_objetivo = {fechas_objetivo}
    else:
        fechas_objetivo = set(fechas_objetivo)

    copia = None
    try:
        copia = _copiar_base(ruta)
        df = pd.read_excel(copia, sheet_name=HOJA_AMPLIACIONES)
    except FileNotFoundError:
        return [], [], f"No se encontró la base en {ruta}"
    except ValueError as e:
        return [], [], f"La base no tiene una hoja '{HOJA_AMPLIACIONES}': {e}"
    except Exception as e:
        return [], [], f"No se pudo leer la base: {e}"
    finally:
        if copia is not None:
            try:
                copia.unlink()
            except OSError:
                pass

    faltantes = [c for c in COLUMNAS_BASE if c not in df.columns]
    if faltantes:
        return [], [], (f"A la hoja '{HOJA_AMPLIACIONES}' le faltan columnas: "
                        f"{', '.join(faltantes)}")

    pendientes, descartadas, vistos = [], [], set()

    for posicion, fila in df.iterrows():
        # +2: la fila 1 del Excel son los encabezados y iterrows arranca en 0.
        num_fila = posicion + 2

        fecha_fila = _a_fecha(fila.get("Fecha de solicitud"))
        if fecha_fila not in fechas_objetivo:
            continue

        correo = _texto(fila.get("username"))
        sis    = _texto(fila.get("sis_course_id"))
        examen = _texto(fila.get("nombre_examen"))

        if not _celda_vacia(fila.get("unlock_at")) or not _celda_vacia(fila.get("lock_at")):
            descartadas.append({
                "fila": num_fila, "username": correo, "sis_course_id": sis,
                "nombre_examen": examen, "fecha_solicitud": fecha_fila,
                "motivo": "ya tiene fechas registradas (atendida o rechazada)"})
            continue

        vacios = [c for c, v in (("username", correo), ("sis_course_id", sis),
                                 ("nombre_examen", examen)) if not v]
        if vacios:
            descartadas.append({
                "fila": num_fila, "username": correo, "sis_course_id": sis,
                "nombre_examen": examen, "fecha_solicitud": fecha_fila,
                "motivo": f"faltan datos: {', '.join(vacios)}"})
            continue

        clave = (correo.lower(), sis.lower(), _clave_actividad(examen))
        if clave in vistos:
            descartadas.append({
                "fila": num_fila, "username": correo, "sis_course_id": sis,
                "nombre_examen": examen, "fecha_solicitud": fecha_fila,
                "motivo": "duplicada en la misma corrida"})
            continue
        vistos.add(clave)

        pendientes.append({"fila": num_fila, "username": correo,
                           "sis_course_id": sis, "nombre_examen": examen,
                           "fecha_solicitud": fecha_fila})

    return pendientes, descartadas, None


DIAS_VENTANA_DEFECTO = 2


def _etiqueta_fechas(fechas):
    """Texto corto para un conjunto de fechas, en orden cronológico."""
    return ", ".join(f.strftime("%d/%m/%Y") for f in sorted(fechas))


def _pedir_fechas_objetivo():
    """Fechas de solicitud a procesar. None si se cancela.

    Devuelve un conjunto de dates. Por defecto hoy y ayer: una solicitud que
    entra al cierre del día queda registrada con la fecha anterior, y con un
    solo día se quedaba sin atender hasta que alguien la notara a mano.

    Se acepta también un día suelto (DD/MM/YYYY) o un rango explícito
    (DD/MM/YYYY-DD/MM/YYYY) para reprocesar días viejos."""
    hoy = datetime.now().date()
    defecto = {hoy - timedelta(days=d) for d in range(DIAS_VENTANA_DEFECTO)}

    entrada = input(
        f"\n📅 Fecha(s) de solicitud a procesar"
        f"\n   [ENTER = ultimos {DIAS_VENTANA_DEFECTO} días ({_etiqueta_fechas(defecto)}),"
        f" o DD/MM/YYYY, o DD/MM/YYYY-DD/MM/YYYY]: "
    ).strip()

    if not entrada:
        return defecto

    partes = [p.strip() for p in entrada.split("-") if p.strip()]
    try:
        fechas = [datetime.strptime(p, "%d/%m/%Y").date() for p in partes]
    except ValueError:
        print("❌ Formato inválido. Use DD/MM/YYYY o DD/MM/YYYY-DD/MM/YYYY.")
        return None

    if len(fechas) == 1:
        return {fechas[0]}
    if len(fechas) != 2:
        print("❌ Un rango son dos fechas: DD/MM/YYYY-DD/MM/YYYY.")
        return None

    inicio, fin = min(fechas), max(fechas)
    dias = (fin - inicio).days + 1
    # Un rango largo se paga en llamadas a Canvas por cada fila, así que se
    # rechaza antes de arrancar en vez de descubrirlo a mitad de corrida.
    if dias > 31:
        print(f"❌ El rango cubre {dias} días; máximo 31 por corrida.")
        return None
    return {inicio + timedelta(days=d) for d in range(dias)}

def _resolver_fila(registro, cache_actividades):
    """Resuelve estudiante, curso y actividad de una fila.

    Devuelve (datos, motivo_de_descarte). Cada corte tiene su motivo explícito
    porque es lo que el analista termina escribiendo en la base cuando la
    solicitud no se puede atender."""
    correo = registro["username"]
    sis    = registro["sis_course_id"]

    estudiante = client.get_by_sis_login_id(correo)
    if not estudiante:
        return None, f"estudiante no encontrado en Canvas ({correo})"

    curso = client.get_by_sis_course_id(sis)
    if not curso:
        return None, f"curso no encontrado en Canvas ({sis})"

    course_id = curso["id"]

    matriculas = client.get(
        f"courses/{course_id}/enrollments",
        params={"user_id": estudiante["id"], "state[]": "active", "per_page": 10},
        operation=f"Verificar matrícula en el curso {course_id}",
    ) or []
    if not matriculas:
        return None, "el estudiante no está matriculado en el curso"

    llave = (course_id, estudiante["id"])
    if llave not in cache_actividades:
        cache_actividades[llave] = obtener_actividades_con_datos_completos(
            course_id, estudiante["id"])
    actividades = cache_actividades[llave]

    if not actividades:
        return None, "el curso no tiene actividades tipo quiz"

    buscada = _clave_actividad(registro["nombre_examen"])
    coincidencias = [a for a in actividades if _clave_actividad(a["name"]) == buscada]
    if not coincidencias:
        # La sugerencia es la mitad del trabajo de corregir la base: sin ella
        # el analista solo sabe que "no coincide", no contra qué.
        parecidos = difflib.get_close_matches(
            buscada, [_clave_actividad(a["name"]) for a in actividades], n=1, cutoff=0.6)
        pista = ""
        if parecidos:
            real = next(a["name"] for a in actividades
                        if _clave_actividad(a["name"]) == parecidos[0])
            pista = f" — ¿querías '{real}'?"
        return None, f"la actividad no existe en el curso{pista}"

    return {"estudiante": estudiante, "curso": curso,
            "actividad": coincidencias[0]}, None


def flujo_ampliacion_desde_base():
    """[Opción 6] Ampliación por lote desde la base de Excel compartida."""
    print("\n" + "=" * 62)
    print("  📊 AMPLIACIÓN DESDE LA BASE DE SOLICITUDES")
    print("=" * 62)

    limpiar_cache()

    ruta = ruta_base_ampliaciones()
    print(f"\n📄 Base: {ruta}")
    if not ruta.is_file():
        print("❌ No se encontró el archivo.")
        if not os.getenv("AMPLIACIONES_FILE"):
            otras = [c for c in _candidatas_base_ampliaciones() if c != ruta]
            for otra in otras:
                print(f"   Tampoco en: {otra}")
        print("   Defina AMPLIACIONES_FILE si la base está en otra ruta.")
        return

    fechas_objetivo = _pedir_fechas_objetivo()
    if fechas_objetivo is None:
        return

    pendientes, descartadas, error = leer_base_ampliaciones(ruta, fechas_objetivo)
    if error:
        print(f"❌ {error}")
        return

    print(f"\n🔎 Solicitudes del {_etiqueta_fechas(fechas_objetivo)}: "
          f"{len(pendientes)} pendiente(s), {len(descartadas)} descartada(s)")

    if descartadas:
        print(f"\n  ⚠️  Filas descartadas:")
        for d in descartadas[:15]:
            print(f"     • Fila {d['fila']}: {d['motivo']}")
        if len(descartadas) > 15:
            print(f"     … y {len(descartadas) - 15} más")

    if not pendientes:
        print("\n📭 No hay solicitudes pendientes para esa fecha.")
        print("   Una solicitud está pendiente si sus columnas unlock_at y "
              "lock_at están vacías.")
        return

    print(f"\n{'═'*62}")
    print(f"  📋 SOLICITUDES A RESOLVER ({len(pendientes)})")
    print(f"{'═'*62}")
    for p in pendientes:
        dia = p["fecha_solicitud"].strftime("%d/%m") if p.get("fecha_solicitud") else "  -  "
        print(f"  Fila {p['fila']:>4}  [{dia}]  {p['username']:<34} {p['sis_course_id']}")
        print(f"                     {p['nombre_examen']}")

    # ── Fechas: los mismos presets de la opción 4 ──────────────────────────
    fecha_inicio, fecha_fin, _ = solicitar_fechas_extension(None)
    if not fecha_inicio or not fecha_fin:
        print("❌ Sin fechas: operación cancelada.")
        return

    fecha_inicio_iso = fecha_inicio.isoformat()
    fecha_fin_iso    = fecha_fin.isoformat()
    fecha_inicio_str = fecha_inicio.strftime("%d/%m/%Y %H:%M")
    fecha_fin_str    = fecha_fin.strftime("%d/%m/%Y %H:%M")

    print(f"\n  🟢 {fecha_inicio_str}   →   🔴 {fecha_fin_str}")
    print(f"  Se aplicarán a {len(pendientes)} solicitud(es).")

    if input("\n❓ ¿Confirma la ampliación? (s/n): ").strip().lower() not in (
            's', 'si', 'sí', 'y', 'yes'):
        print("❌ Operación cancelada.")
        return

    # ── Ejecución ──────────────────────────────────────────────────────────
    print(f"\n{'═'*62}")
    print("  🔄 APLICANDO…")
    print(f"{'═'*62}")

    resultados, cache_actividades = [], {}
    ok = fallidas = omitidas = 0

    for indice, registro in enumerate(pendientes, 1):
        print(f"\n  [{indice}/{len(pendientes)}] Fila {registro['fila']} · "
              f"{registro['username']}")
        print(f"      {registro['sis_course_id']} · {registro['nombre_examen']}")

        fila_reporte = {
            "fila_excel":     registro["fila"],
            "username":       registro["username"],
            "sis_course_id":  registro["sis_course_id"],
            "nombre_examen":  registro["nombre_examen"],
            "estudiante":     "",
            "course_id":      "",
            "actividad_canvas": "",
            "unlock_at_aplicado": "",
            "lock_at_aplicado":   "",
            "resultado":      "",
            "detalle":        "",
        }

        try:
            datos, motivo = _resolver_fila(registro, cache_actividades)
        except CanvasAPIError as e:
            datos, motivo = None, f"error de la API: {e}"

        if motivo:
            print(f"      ⏭️  {motivo}")
            fila_reporte.update(resultado="omitida", detalle=motivo)
            resultados.append(fila_reporte)
            omitidas += 1
            continue

        estudiante, curso, actividad = datos["estudiante"], datos["curso"], datos["actividad"]
        fila_reporte.update(estudiante=estudiante["name"], course_id=curso["id"],
                            actividad_canvas=actividad["name"])
        print(f"      👤 {estudiante['name']}  ·  📘 curso {curso['id']}")

        # El aviso de fechas fuera del rango del curso NO detiene el lote: la
        # solicitud es explícita y el override se crea igual. Pero queda en el
        # reporte, porque un curso ya cerrado explica que el estudiante siga
        # sin poder entrar aunque la ampliación figure como exitosa.
        fechas_curso = obtener_fechas_curso(curso["id"])
        aviso = ""
        if fechas_curso:
            validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
            if not validacion["valido"]:
                aviso = validacion["mensaje"].strip()
                print(f"      ⚠️  {aviso}")

        if extender_actividad_estudiante(
                curso["id"], actividad["id"], estudiante["id"],
                fecha_inicio_iso, fecha_fin_iso, actividad["name"], estudiante):
            fila_reporte.update(resultado="aplicada", detalle=aviso,
                                unlock_at_aplicado=fecha_inicio_str,
                                lock_at_aplicado=fecha_fin_str)
            ok += 1
        else:
            fila_reporte.update(resultado="fallida",
                                detalle=(aviso + " | " if aviso else "") + "no se pudo crear el override")
            fallidas += 1

        resultados.append(fila_reporte)

    # ── Resumen ────────────────────────────────────────────────────────────
    print(f"\n{'═'*62}")
    print("  📊 RESULTADO — AMPLIACIÓN DESDE LA BASE")
    print(f"{'═'*62}")
    print(f"  📅 Solicitudes del {_etiqueta_fechas(fechas_objetivo)}")
    print(f"  🟢 {fecha_inicio_str}  →  🔴 {fecha_fin_str}\n")
    print(f"  ✅ Aplicadas: {ok}   ⏭️  Omitidas: {omitidas}   ❌ Fallidas: {fallidas}")

    reporte = _guardar_reporte_base(resultados, descartadas, fechas_objetivo)
    if reporte:
        print(f"\n  📤 Reporte: {reporte}")
        print("     La hoja 'Solicitudes' trae las columnas unlock_at_aplicado y")
        print("     lock_at_aplicado listas para pegar en la base.")

    limpiar_cache()


def _guardar_reporte_base(resultados, descartadas, fechas_objetivo):
    """Excel con el resultado de cada solicitud.

    El script no escribe en la base compartida a propósito: la tienen abierta
    varias personas y una escritura concurrente es la forma más rápida de
    corromperla. En su lugar, el reporte trae las fechas aplicadas en dos
    columnas para copiarlas a mano."""
    if not resultados and not descartadas:
        return None

    salida = find_project_root(__file__) / "data" / "04_activities" / "assignments"
    salida.mkdir(parents=True, exist_ok=True)
    # Con varias fechas el nombre lleva el rango cubierto, no un solo dia,
    # para que dos corridas del mismo dia no parezcan el mismo reporte.
    fechas_orden = sorted(fechas_objetivo)
    marca = fechas_orden[0].strftime('%Y%m%d')
    if len(fechas_orden) > 1:
        marca += f"-{fechas_orden[-1].strftime('%Y%m%d')}"
    ruta = salida / (f"ampliaciones_base_{marca}"
                     f"_{datetime.now().strftime('%H%M%S')}"
                     f"{'_simulado' if MODO_SIMULACION else ''}.xlsx")

    with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
        if resultados:
            pd.DataFrame(resultados).to_excel(writer, sheet_name="Solicitudes", index=False)
        if descartadas:
            pd.DataFrame(descartadas).to_excel(writer, sheet_name="Descartadas", index=False)
    return ruta


# ==================== FEATURE: BASE EXCEL DE ESTUDIANTES TARDÍOS (OPCIÓN 5) ====================
#
# Registro entrega periódicamente una base con las matrículas tardías: una fila
# por (estudiante, curso). A diferencia de la base de solicitudes de la opción
# 6, aquí nadie pide una actividad puntual — el estudiante llegó tarde al aula,
# así que se le amplían TODAS las actividades tipo quiz que ya estén vencidas
# para él en ese curso.
#
# La base identifica el curso por su ID SIS (SHS-42282-202660-B1-14671) y no
# por el id numérico de Canvas, así que cada curso se resuelve con
# courses/sis_course_id:{...}. El PIDM es el sis_user_id, igual que en el CSV.
#
# El tamaño manda el diseño: la entrega de agosto trae 4.320 matrículas de
# 1.958 estudiantes en 621 cursos, y analizar un par cuesta entre 4 y 10
# llamadas a Canvas. Una corrida completa no cabe en una sesión, de ahí el
# filtro por PERIODO y el checkpoint que permite retomar donde quedó.

NOMBRE_BASE_TARDIOS = "estudiantes_tardíos.xlsx"

# Nombres aceptados por columna, comparados en minúscula y sin espacios extra.
# Quien exporta la base cambia el encabezado más seguido de lo que uno quisiera.
COLUMNAS_TARDIOS = {
    "sis_course_id": ("id sis", "id_sis", "idsis", "sis_course_id"),
    "pidm":          ("pidm", "sis_user_id", "sis_id"),
    "periodo":       ("periodo", "período", "period"),
}

# Estados que cuentan como "esta fila ya está atendida" al reanudar. Un error
# de API NO está en la lista a propósito: fue una caída puntual y no un
# veredicto sobre la fila, así que la siguiente corrida la reintenta.
ESTADOS_RESUELTOS = {
    "ampliado", "sin_vencidas", "sin_quizzes",
    "no_matriculado", "estudiante_no_encontrado", "curso_no_encontrado",
}

# Etiquetas de la política de intentos, para el resumen previo a confirmar.
ETIQUETA_INTENTOS = {
    "extra":   "agregar 1 intento extra",
    "ignorar": "ampliar solo la fecha",
    "omitir":  "omitir la actividad",
}


def _mapear_columnas_tardios(encabezados):
    """Encabezados reales → nombre canónico, o None si falta alguno.

    Devolver None (y no lanzar) es lo que permite recorrer las hojas del libro
    y quedarse con la primera que sirva: la base viene con nombres de hoja
    autogenerados como 'datos(Tardios 25 de ago Pregrad'."""
    normalizados = {" ".join(str(h).lower().split()): h for h in encabezados}
    mapa = {}
    for canonico, alias in COLUMNAS_TARDIOS.items():
        real = next((normalizados[a] for a in alias if a in normalizados), None)
        if real is None:
            return None
        mapa[canonico] = real
    return mapa


def _pidm_texto(valor):
    """El PIDM como texto, sin el '.0' que deja pandas.

    Si la columna trae una sola celda vacía, pandas convierte toda la columna a
    float y el PIDM 312461 llega como '312461.0': buscado así en Canvas da
    'usuario no encontrado' y nadie entiende por qué."""
    texto = _texto(valor)
    if texto.endswith(".0") and texto[:-2].isdigit():
        return texto[:-2]
    return texto


def leer_base_tardios(ruta):
    """Lee la base de tardíos y devuelve (registros, errores).

    Cada registro trae 'fila', 'pidm', 'sis_course_id' y 'periodo'. Se devuelve
    (None, [motivo]) cuando el archivo no se puede leer o ninguna hoja tiene
    las columnas clave: sin eso no hay nada que procesar.

    No se valida el formato del ID SIS contra un patrón. Un curso con un ID
    raro pero existente se ampliaría igual, y descartarlo aquí lo dejaría fuera
    sin que nadie lo note; si de verdad no existe, Canvas lo dice y la fila
    queda como 'curso_no_encontrado' en el reporte.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        return None, [f"❌ Archivo no encontrado: {ruta}"]

    try:
        copia = _copiar_base(ruta, "base_tardios")
    except OSError as e:
        return None, [f"❌ No se pudo copiar la base para leerla: {e}"]

    try:
        with pd.ExcelFile(copia) as libro:
            hoja = columnas = None
            for nombre in libro.sheet_names:
                mapa = _mapear_columnas_tardios(libro.parse(nombre, nrows=0).columns)
                if mapa:
                    hoja, columnas = nombre, mapa
                    break
            if hoja is None:
                esperadas = " · ".join(
                    f"{c} ({'/'.join(a)})" for c, a in COLUMNAS_TARDIOS.items())
                return None, [
                    f"❌ Ninguna hoja de {ruta.name} tiene las tres columnas clave.\n"
                    f"   Hojas revisadas: {', '.join(libro.sheet_names)}\n"
                    f"   Se esperaba: {esperadas}"]
            df = libro.parse(hoja)
    except Exception as e:
        return None, [f"❌ Error al leer {ruta.name}: {e}"]
    finally:
        try:
            copia.unlink()
        except OSError:
            pass

    registros, errores, vistos = [], [], set()

    for posicion, fila in enumerate(df.to_dict("records"), start=2):
        pidm    = _pidm_texto(fila.get(columnas["pidm"]))
        sis     = _texto(fila.get(columnas["sis_course_id"])).upper()
        periodo = _texto(fila.get(columnas["periodo"])) or "(sin periodo)"

        if not pidm or not sis:
            errores.append(f"Fila {posicion}: PIDM o ID SIS vacío — ignorada")
            continue
        if not pidm.isdigit():
            errores.append(f"Fila {posicion}: PIDM '{pidm}' no es numérico — ignorada")
            continue

        # La base trae una fila por matrícula, y el mismo par se repite cuando
        # se acumulan entregas. Reampliar no rompe nada (el override se
        # reprograma), pero sí duplica el costo en llamadas a Canvas.
        clave = (pidm, sis)
        if clave in vistos:
            errores.append(f"Fila {posicion}: duplicado ({pidm}, {sis}) — ignorado")
            continue
        vistos.add(clave)

        registros.append({"fila": posicion, "pidm": pidm,
                          "sis_course_id": sis, "periodo": periodo})

    return registros, errores


def _pedir_periodos(registros):
    """Períodos a procesar, o None si la selección es inválida.

    Se pregunta siempre, incluso con un solo período disponible: con miles de
    matrículas en la base, procesarlas todas es una decisión explícita y no un
    default que se dispara con un ENTER distraído."""
    conteo  = defaultdict(int)
    por_est = defaultdict(set)
    for r in registros:
        conteo[r["periodo"]] += 1
        por_est[r["periodo"]].add(r["pidm"])

    periodos = sorted(conteo, key=lambda p: (-conteo[p], p))

    print(f"\n📅 PERÍODOS EN LA BASE ({len(registros)} matrícula(s)):")
    for indice, periodo in enumerate(periodos, 1):
        print(f"   {indice}. {periodo:<14} {conteo[periodo]:>5} matrícula(s)"
              f"  ·  {len(por_est[periodo]):>4} estudiante(s)")

    entrada = input("\n   Períodos a procesar — números separados por coma "
                    "[ENTER = todos]: ").strip()
    if not entrada:
        return set(periodos)

    seleccion = set()
    for parte in (p.strip() for p in entrada.split(",")):
        if not parte:
            continue
        if not parte.isdigit() or not (1 <= int(parte) <= len(periodos)):
            print(f"❌ Selección inválida: '{parte}' (use 1-{len(periodos)})")
            return None
        seleccion.add(periodos[int(parte) - 1])
    if not seleccion:
        print("❌ No se seleccionó ningún período.")
        return None
    return seleccion


def _pedir_politica_intentos():
    """Qué hacer con un quiz vencido al que ya no le quedan intentos.

    En la opción 4 esto se pregunta actividad por actividad, pero un lote de
    miles de filas no puede quedarse esperando un ENTER a mitad de camino: la
    decisión se toma una vez y se aplica a toda la corrida."""
    print("\n🎯 QUIZZES SIN INTENTOS DISPONIBLES")
    print("   El estudiante ya gastó todos sus intentos: ampliarle la fecha")
    print("   sola no le sirve de nada.")
    print("   1. Agregar 1 intento extra y ampliar  (recomendado)")
    print("   2. Ampliar solo la fecha, sin tocar intentos")
    print("   3. Omitir esas actividades")
    opcion = input("   Seleccione (1/2/3) [1]: ").strip() or "1"
    return {"1": "extra", "2": "ignorar", "3": "omitir"}.get(opcion)


# ==================== CHECKPOINT ====================
#
# El checkpoint es lo que hace interrumpible una corrida de horas: guarda el
# veredicto de cada par (estudiante, curso) y la corrida siguiente arranca
# donde quedó la anterior. Vive junto a los reportes y no junto a la base,
# porque la base es un archivo que Registro reemplaza en cada entrega.

def _ruta_checkpoint(ruta_base):
    salida = find_project_root(__file__) / "data" / "04_activities" / "assignments"
    salida.mkdir(parents=True, exist_ok=True)
    return salida / f"checkpoint_tardios_{Path(ruta_base).stem}.json"


def _cargar_checkpoint(ruta):
    """Lo ya procesado en corridas anteriores: { 'pidm|sis': {...} }.

    Un checkpoint corrupto no detiene nada: se avisa y se empieza de cero, que
    solo cuesta tiempo y nunca corrección — reampliar reprograma el mismo
    override en vez de crear uno nuevo."""
    if not Path(ruta).is_file():
        return {}
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        procesados = datos.get("procesados") if isinstance(datos, dict) else None
        return procesados if isinstance(procesados, dict) else {}
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        print(f"⚠️  Checkpoint ilegible ({e}); se empieza de cero.")
        return {}


def _guardar_checkpoint(ruta, procesados):
    """Persiste el avance de forma atómica (temporal + replace).

    En simulación no se escribe NADA: un ensayo que marcara las filas como
    atendidas dejaría a la corrida real sin trabajo que hacer, y el operador
    creería que ya se amplió lo que nunca se tocó."""
    if MODO_SIMULACION:
        return
    try:
        temporal = Path(ruta).with_suffix(".json.tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump({"actualizado": datetime.now().isoformat(timespec="seconds"),
                       "procesados": procesados},
                      f, ensure_ascii=False, indent=1)
        temporal.replace(ruta)
    except OSError as e:
        print(f"⚠️  No se pudo guardar el checkpoint: {e}")


# ==================== PROCESAMIENTO DE UN PAR (ESTUDIANTE, CURSO) ====================

def _resolver_curso_por_sis(sis_course_id, cache_cursos):
    """El curso de Canvas para un ID SIS, o None si no existe.

    Con caché porque la base repite el mismo curso decenas de veces: 621
    cursos distintos para 4.320 matrículas."""
    if sis_course_id not in cache_cursos:
        cache_cursos[sis_course_id] = client.get_by_sis_course_id(sis_course_id)
    return cache_cursos[sis_course_id]


def _esta_matriculado(course_id, student_id):
    """True si el estudiante tiene matrícula activa en el curso.

    Se verifica antes de tocar nada: Canvas acepta crear un override para un
    usuario que no está en el aula, y el resultado es un override huérfano que
    no le sirve a nadie y ensucia la actividad."""
    matriculas = client.get(
        f"courses/{course_id}/enrollments",
        params={"user_id": student_id, "state[]": "active", "per_page": 10},
        operation=f"Verificar matrícula en el curso {course_id}",
    ) or []
    return bool(matriculas)


def _procesar_par_tardio(registro, estudiante, curso, fecha_fin_iso,
                         limite, politica_intentos, fecha_inicio_iso=None):
    """Amplía las actividades quiz vencidas de un par (estudiante, curso).

    Devuelve el dict que va al reporte. No propaga errores de Canvas: una
    corrida de miles de filas no puede caerse porque un curso esté archivado o
    porque una petición devuelva 500 — el problema queda como estado de esa
    fila y la corrida sigue.
    """
    reporte = {
        "fila_excel":    registro["fila"],
        "pidm":          registro["pidm"],
        "sis_course_id": registro["sis_course_id"],
        "periodo":       registro["periodo"],
        "estudiante":    estudiante["name"],
        "curso_id":      curso["id"],
        "curso":         curso.get("name", ""),
        "quizzes":       0,
        "vencidas":      0,
        "ampliadas":     0,
        "fallidas":      0,
        "omitidas":      0,
        "estado":        "",
        "detalle":       "",
    }

    try:
        if not _esta_matriculado(curso["id"], estudiante["id"]):
            reporte["estado"] = "no_matriculado"
            return reporte
        actividades = obtener_actividades_con_datos_completos(curso["id"], estudiante["id"])
    except CanvasAPIError as e:
        reporte["estado"]  = "error_api"
        reporte["detalle"] = str(e)
        return reporte

    reporte["quizzes"] = len(actividades)
    if not actividades:
        reporte["estado"] = "sin_quizzes"
        return reporte

    # Solo VENCIDAS: la fecha efectiva ya pasó. Esa fecha viene del override
    # personal cuando existe, así que un quiz ya ampliado con fecha futura
    # queda fuera por la sola comparación — no hay que excluirlo aparte.
    vencidas = []
    for actividad in actividades:
        due = actividad.get("due_at_local")
        if due is None:
            continue   # Sin fecha de cierre nunca se vence: nada que ampliar
        due_naive = due.replace(tzinfo=None) if getattr(due, "tzinfo", None) else due
        if due_naive <= limite:
            vencidas.append(actividad)

    reporte["vencidas"] = len(vencidas)
    if not vencidas:
        reporte["estado"] = "sin_vencidas"
        return reporte

    ampliadas = []
    for actividad in vencidas:
        # 'Ilimitado' es un texto, no un número: se descarta antes de evaluar
        # el 0, porque en un contexto booleano una cadena no vacía es True y
        # el quiz ilimitado nunca entraría por aquí de todas formas.
        disponibles  = actividad.get("intentos_disponibles")
        sin_intentos = (actividad.get("quiz_id")
                        and disponibles != "Ilimitado"
                        and not disponibles)

        if sin_intentos:
            if politica_intentos == "omitir":
                print(f"       ⏭️  {actividad['name']} — sin intentos disponibles")
                reporte["omitidas"] += 1
                continue
            if politica_intentos == "extra":
                if not agregar_intento_extra(
                        curso["id"], actividad["id"], estudiante["id"], 1):
                    reporte["fallidas"] += 1
                    continue

        try:
            # fecha_inicio_iso va en None salvo que se pidiera mover la
            # apertura; con None cada override conserva la de su actividad.
            exito = extender_actividad_estudiante(
                curso["id"], actividad["id"], estudiante["id"],
                fecha_inicio_iso, fecha_fin_iso, actividad["name"], estudiante)
        except CanvasAPIError as e:
            print(f"       ❌ {actividad['name']}: {e}")
            exito = False

        if exito:
            reporte["ampliadas"] += 1
            ampliadas.append(actividad["name"])
        else:
            reporte["fallidas"] += 1

    reporte["detalle"] = " | ".join(ampliadas)
    if reporte["fallidas"]:
        reporte["estado"] = "parcial" if reporte["ampliadas"] else "fallido"
    elif reporte["ampliadas"]:
        reporte["estado"] = "ampliado"
    else:
        # Todo lo vencido se saltó por la política de intentos. No es
        # "ampliado" ni queda como resuelto: si mañana se corre con la política
        # de agregar intentos, estas filas tienen que volver a entrar.
        reporte["estado"] = "omitido_sin_intentos"
    return reporte


def _guardar_reporte_tardios(resultados, periodos):
    """Excel con el veredicto de cada matrícula de la corrida."""
    if not resultados:
        return None

    salida = find_project_root(__file__) / "data" / "04_activities" / "assignments"
    salida.mkdir(parents=True, exist_ok=True)
    ruta = salida / (f"tardios_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                     f"{'_simulado' if MODO_SIMULACION else ''}.xlsx")

    conteo = defaultdict(int)
    for r in resultados:
        conteo[r["estado"]] += 1

    with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
        pd.DataFrame(resultados).to_excel(writer, sheet_name="Matriculas", index=False)
        pd.DataFrame(sorted(conteo.items(), key=lambda x: -x[1]),
                     columns=["estado", "matriculas"]).to_excel(
            writer, sheet_name="Resumen", index=False)
        pd.DataFrame({"periodo": sorted(periodos)}).to_excel(
            writer, sheet_name="Periodos", index=False)
    return ruta


def flujo_tardios_desde_excel(ruta):
    """[Opción 5 · Excel] Ampliación masiva desde la base de matrículas tardías.

    Por cada fila (PIDM + ID SIS) de los períodos elegidos:
      1. Resuelve el estudiante por PIDM y el curso por su ID SIS
      2. Verifica que el estudiante esté matriculado en ese curso
      3. Amplía TODAS las actividades quiz cuya fecha efectiva ya venció
      4. Anota el veredicto en el checkpoint, fila por fila

    No hay vista previa completa antes de aplicar, a diferencia del flujo con
    CSV: analizar miles de filas para mostrarlas cuesta lo mismo que
    ejecutarlas y deja al operador esperando horas frente a una lista que no
    cabe en pantalla. El ensayo se hace con el modo simulación del arranque,
    que recorre exactamente el mismo camino sin escribir en Canvas.
    """
    print("\n" + "═" * 62)
    print("  📥  ESTUDIANTES TARDÍOS — BASE EXCEL")
    print("═" * 62)
    print(f"\n📄 Base: {ruta}")

    limpiar_cache()

    registros, errores = leer_base_tardios(ruta)
    if errores:
        print(f"\n⚠️  Advertencias de lectura ({len(errores)}):")
        for e in errores[:10]:
            print(f"   {e}")
        if len(errores) > 10:
            print(f"   … y {len(errores) - 10} más")
    if registros is None:
        return
    if not registros:
        print("❌ La base no contiene filas válidas.")
        return

    print(f"\n✅ {len(registros)} matrícula(s)  |  "
          f"{len({r['pidm'] for r in registros})} estudiante(s)  |  "
          f"{len({r['sis_course_id'] for r in registros})} curso(s)")

    # ── Período(s) a procesar ──────────────────────────────────────────────
    periodos = _pedir_periodos(registros)
    if periodos is None:
        return
    seleccionados = [r for r in registros if r["periodo"] in periodos]
    if not seleccionados:
        print("❌ Ningún registro en los períodos seleccionados.")
        return

    # ── Checkpoint: qué se atendió en corridas anteriores ──────────────────
    ruta_checkpoint = _ruta_checkpoint(ruta)
    procesados      = _cargar_checkpoint(ruta_checkpoint)

    hechos = [r for r in seleccionados
              if procesados.get(f"{r['pidm']}|{r['sis_course_id']}", {}).get("estado")
              in ESTADOS_RESUELTOS]
    if hechos:
        print(f"\n💾 Checkpoint: {ruta_checkpoint.name}")
        print(f"   {len(hechos)} de {len(seleccionados)} matrícula(s) ya se "
              f"atendieron en corridas anteriores.")
        print("   1. Continuar donde quedó — omitirlas  (recomendado)")
        print("   2. Reprocesar todo desde el principio")
        if (input("   Seleccione (1/2) [1]: ").strip() or "1") == "1":
            resueltos     = {f"{r['pidm']}|{r['sis_course_id']}" for r in hechos}
            seleccionados = [r for r in seleccionados
                             if f"{r['pidm']}|{r['sis_course_id']}" not in resueltos]

    if not seleccionados:
        print("\n📭 No queda nada pendiente en los períodos seleccionados.")
        return

    # ── Tope de filas por corrida ──────────────────────────────────────────
    print(f"\n🔢 Pendientes: {len(seleccionados)} matrícula(s).")
    tope = input("   Máximo a procesar en esta corrida [ENTER = todas]: ").strip()
    if tope:
        if not tope.isdigit() or int(tope) < 1:
            print("❌ El tope debe ser un número mayor que cero.")
            return
        seleccionados = seleccionados[:int(tope)]

    # ── Fechas de la ampliación ────────────────────────────────────────────
    fecha_inicio, fecha_fin = solicitar_cierre_y_apertura(
        f"Se aplica a las {len(seleccionados)} matrícula(s) de la corrida.")
    if not fecha_fin:
        print("❌ Sin fechas: operación cancelada.")
        return

    # fecha_inicio es None salvo que se haya pedido mover la apertura; con
    # None cada override conserva la de su propia actividad.
    fecha_inicio_iso = fecha_inicio.isoformat() if fecha_inicio else None
    apertura_str = (fecha_inicio.strftime("%d/%m/%Y %H:%M") if fecha_inicio
                    else "el de cada actividad")
    fecha_fin_iso = fecha_fin.isoformat()

    politica_intentos = _pedir_politica_intentos()
    if politica_intentos is None:
        print("❌ Opción de intentos inválida: operación cancelada.")
        return

    # Solo vencidas: el corte es AHORA. El flujo con CSV usa además un umbral
    # de días hacia adelante; aquí no, porque la base de tardíos es un rezago
    # ya ocurrido y ampliar lo que aún no vence adelantaría trabajo sobre miles
    # de estudiantes que no lo pidieron.
    limite = datetime.now()

    print(f"\n{'═'*62}")
    print(f"  🔴 Nuevo cierre: {fecha_fin.strftime('%d/%m/%Y %H:%M')}"
          f"   |   🟢 Inicio: {apertura_str}")
    print(f"  📚 Períodos: {', '.join(sorted(periodos))}")
    print(f"  🔴 Criterio: quizzes vencidos al {limite.strftime('%d/%m/%Y %H:%M')}")
    print(f"  🎯 Sin intentos: {ETIQUETA_INTENTOS[politica_intentos]}")
    print(f"  📊 Matrículas: {len(seleccionados)}")
    print(f"{'═'*62}")

    if input("\n❓ ¿Confirma la ampliación? (s/n): ").strip().lower() not in (
            's', 'si', 'sí', 'y', 'yes'):
        print("❌ Operación cancelada.")
        return

    # ── Ejecución ──────────────────────────────────────────────────────────
    print(f"\n{'═'*62}")
    print("  🔄 PROCESANDO…")
    print(f"{'═'*62}")

    cache_estudiantes = {}   # pidm → usuario | None
    cache_cursos      = {}   # sis_course_id → curso | None
    resultados        = []
    inicio_corrida    = datetime.now()
    total             = len(seleccionados)

    for indice, registro in enumerate(seleccionados, 1):
        clave = f"{registro['pidm']}|{registro['sis_course_id']}"
        print(f"\n  [{indice}/{total}] PIDM {registro['pidm']} · "
              f"{registro['sis_course_id']}")

        base_reporte = {
            "fila_excel":    registro["fila"],
            "pidm":          registro["pidm"],
            "sis_course_id": registro["sis_course_id"],
            "periodo":       registro["periodo"],
            "estudiante":    "", "curso_id": "", "curso": "",
            "quizzes": 0, "vencidas": 0, "ampliadas": 0,
            "fallidas": 0, "omitidas": 0, "detalle": "",
        }

        # Caché por PIDM: cada estudiante aparece en 2,2 cursos en promedio.
        if registro["pidm"] not in cache_estudiantes:
            cache_estudiantes[registro["pidm"]] = client.get_by_sis_user_id(registro["pidm"])
        estudiante = cache_estudiantes[registro["pidm"]]

        if not estudiante:
            print("      ❌ Estudiante no encontrado en Canvas")
            resultado = {**base_reporte, "estado": "estudiante_no_encontrado"}
        else:
            curso = _resolver_curso_por_sis(registro["sis_course_id"], cache_cursos)
            if not curso:
                print(f"      ❌ Curso no encontrado ({registro['sis_course_id']})")
                resultado = {**base_reporte, "estudiante": estudiante["name"],
                             "estado": "curso_no_encontrado"}
            else:
                print(f"      👤 {estudiante['name']}")
                print(f"      📘 {curso.get('name', curso['id'])}")
                resultado = _procesar_par_tardio(
                    registro, estudiante, curso, fecha_fin_iso, limite,
                    politica_intentos, fecha_inicio_iso)
                print(f"      → {resultado['estado']}: {resultado['ampliadas']} "
                      f"ampliada(s) de {resultado['vencidas']} vencida(s)")

        resultados.append(resultado)
        procesados[clave] = {"estado":    resultado["estado"],
                             "ampliadas": resultado["ampliadas"],
                             "fallidas":  resultado["fallidas"],
                             "ts":        datetime.now().isoformat(timespec="seconds")}

        # El checkpoint se escribe cada 10 filas y no en cada una: con miles de
        # filas, reescribir el JSON completo fila por fila cuesta más I/O que
        # todo lo demás junto. Perder 9 filas en un corte solo significa
        # reampliarlas en la siguiente corrida.
        if indice % 10 == 0 or indice == total:
            _guardar_checkpoint(ruta_checkpoint, procesados)

        # El caché de submissions guarda una entrada por par y no se reutiliza
        # entre pares: sin purgarlo, una corrida larga lo acumula todo en RAM.
        # El de cursos y quiz settings sí se reutiliza y se conserva.
        if indice % 200 == 0:
            _cache_submissions.clear()
            transcurrido = (datetime.now() - inicio_corrida).total_seconds()
            restante     = transcurrido / indice * (total - indice)
            print(f"\n  ⏱️  {indice}/{total} · transcurrido {transcurrido/60:.0f} min "
                  f"· restante ≈ {restante/60:.0f} min")

    # ── Resumen final ──────────────────────────────────────────────────────
    conteo_estados = defaultdict(int)
    for r in resultados:
        conteo_estados[r["estado"]] += 1

    print(f"\n{'═'*62}")
    print("  📊 RESULTADO — ESTUDIANTES TARDÍOS (BASE EXCEL)")
    print(f"{'═'*62}")
    print(f"  📚 Períodos: {', '.join(sorted(periodos))}")
    print(f"  ⏱️  Duración: "
          f"{(datetime.now() - inicio_corrida).total_seconds()/60:.1f} min\n")
    for estado, cantidad in sorted(conteo_estados.items(), key=lambda x: -x[1]):
        print(f"     {estado:<26} {cantidad:>5}")
    print(f"\n  {'─'*58}")
    print(f"  🎯 Actividades ampliadas: {sum(r['ampliadas'] for r in resultados)}"
          f"  |  fallidas: {sum(r['fallidas'] for r in resultados)}"
          f"  |  omitidas: {sum(r['omitidas'] for r in resultados)}")

    reporte = _guardar_reporte_tardios(resultados, periodos)
    if reporte:
        print(f"  📄 Reporte: {reporte}")
    if MODO_SIMULACION:
        print("  🧪 Simulación: no se escribió el checkpoint ni se tocó Canvas.")
    else:
        print(f"  💾 Checkpoint: {ruta_checkpoint}")
    print(f"{'═'*62}")

    limpiar_cache()


# ==================== BASE BANNER: PIDM A PARTIR DE LA CÉDULA ====================
# La opción 4 identifica al estudiante por su PIDM, que es el sis_user_id en
# Canvas. Pero quien atiende el caso casi siempre tiene a la mano la cédula, no
# el PIDM, y la cédula no existe en Canvas: la traducción sale del extracto de
# Banner que el área deja en OneDrive (una fila por estudiante y materia).
#
# Igual que con la base de solicitudes, la carpeta del tenant puede llamarse
# "OneDrive - Politécnico Grancolombiano (1)" en algunos equipos, así que no se
# fija una sola ruta: gana la primera donde el archivo exista de verdad.
RUTA_RELATIVA_MATRICULADOS = (
    Path("Ambientes de Aprendizaje BI") / "Banner Data"
    / "Matriculados_con_Materias.xlsx"
)

# Vigencias hacia atrás que se consideran al traducir la cédula. Con 1 se busca
# en el año actual y en el anterior: un mismo documento aparece en varias
# vigencias y el PIDM de una matrícula vieja apunta a cursos que ya no son el
# caso que se está atendiendo.
ANIOS_MATRICULADOS_ATRAS = 1

# Nombres aceptados por columna, comparados sin tildes, en minúscula y con los
# espacios vueltos guion bajo ('AÑO' → 'ano', 'Número Documento' →
# 'numero_documento').
COLUMNAS_MATRICULADOS = {
    "pidm":      ("pidm", "sis_user_id", "sis_id"),
    "documento": ("numero_documento", "documento", "cedula", "identificacion"),
    "anio":      ("ano", "anio", "year"),
}

# Solo dan contexto al mostrar las coincidencias; si el extracto cambia y
# desaparecen, la traducción cédula → PIDM sigue funcionando.
COLUMNAS_MATRICULADOS_EXTRA = {
    "codigo":   ("codigo", "codigo_estudiante"),
    "periodo":  ("periodo",),
    "nombre":   ("nombre", "nombres"),
    "apellido": ("apellido", "apellidos"),
    "programa": ("programa",),
    "nivel":    ("nivel",),
    "sede":     ("sede",),
}

_cache_matriculados = {}   # ruta → (clave_archivo, DataFrame)


def ruta_matriculados():
    """Ruta del extracto de matriculados a usar.

    MATRICULADOS_FILE manda si está definida (aunque no exista: así el aviso de
    'no se encontró' señala la ruta que el operador pidió y no otra)."""
    override = os.getenv("MATRICULADOS_FILE")
    if override:
        return Path(override)
    candidatas = candidatas_onedrive(RUTA_RELATIVA_MATRICULADOS)
    for ruta in candidatas:
        if ruta.is_file():
            return ruta
    return candidatas[0]


def _clave_columna(nombre):
    """Encabezado a forma comparable: sin tildes, en minúscula y con los
    espacios como guion bajo. 'AÑO' llega como 'AÑO' o como 'ANO' según cómo se
    exporte el archivo, y ambos deben mapear a lo mismo."""
    texto = unicodedata.normalize("NFKD", str(nombre or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return "_".join(texto.lower().replace("_", " ").split())


def _solo_digitos(valor):
    """Los dígitos de un documento. La misma cédula se escribe '1.030.681.578'
    o '1030681578 ', y si la columna trae una celda vacía pandas convierte toda
    la columna a float y llega como '1030681578.0'."""
    return "".join(c for c in _texto(valor) if c.isdigit())


def _mapear_columnas_matriculados(encabezados):
    """Encabezados reales → nombre canónico, o None si falta alguno de los
    obligatorios. Devolver None (y no lanzar) permite recorrer las hojas del
    libro y quedarse con la primera que sirva."""
    normalizados = {_clave_columna(h): h for h in encabezados}
    mapa = {}
    for canonico, alias in COLUMNAS_MATRICULADOS.items():
        real = next((normalizados[a] for a in alias if a in normalizados), None)
        if real is None:
            return None
        mapa[canonico] = real
    for canonico, alias in COLUMNAS_MATRICULADOS_EXTRA.items():
        real = next((normalizados[a] for a in alias if a in normalizados), None)
        if real is not None:
            mapa[canonico] = real
    return mapa


def _leer_matriculados(ruta):
    """Lee el extracto y devuelve (DataFrame, None) o (None, error).

    Del archivo solo se conservan las columnas del mapeo: son 46 columnas y
    ~119.000 filas, y cargarlas enteras para traducir una cédula no tiene
    sentido. Además se deduplica por (documento, PIDM, año): el extracto trae
    una fila por materia matriculada, así que un estudiante con seis materias
    aparecería seis veces dentro de la misma vigencia."""
    try:
        copia = _copiar_base(ruta, "matriculados")
    except OSError as e:
        return None, f"❌ No se pudo copiar la base de matriculados para leerla: {e}"

    try:
        with pd.ExcelFile(copia) as libro:
            hoja = columnas = None
            for nombre in libro.sheet_names:
                mapa = _mapear_columnas_matriculados(libro.parse(nombre, nrows=0).columns)
                if mapa:
                    hoja, columnas = nombre, mapa
                    break
            if hoja is None:
                esperadas = " · ".join(
                    f"{c} ({'/'.join(a)})" for c, a in COLUMNAS_MATRICULADOS.items())
                return None, (
                    f"❌ Ninguna hoja de {ruta.name} tiene las columnas clave.\n"
                    f"   Hojas revisadas: {', '.join(libro.sheet_names)}\n"
                    f"   Se esperaba: {esperadas}")
            # El código estudiantil también va como texto: si la columna trae
            # una celda vacía pandas la vuelve float y '100474836' saldría
            # como '100474836.0'.
            como_texto = {columnas[c]: str for c in ("pidm", "documento", "codigo")
                          if c in columnas}
            df = libro.parse(hoja, usecols=list(columnas.values()), dtype=como_texto)
    except Exception as e:
        return None, f"❌ Error al leer {ruta.name}: {e}"
    finally:
        try:
            copia.unlink()
        except OSError:
            pass

    df = df.rename(columns={real: canonico for canonico, real in columnas.items()})
    df["pidm"]      = df["pidm"].map(_pidm_texto)
    df["documento"] = df["documento"].map(_solo_digitos)
    df["anio"]      = pd.to_numeric(df["anio"], errors="coerce")
    if "codigo" in df.columns:
        # Solo dígitos, como la cédula, para buscar por ID Banner.
        df["codigo"] = df["codigo"].map(_solo_digitos)
    df = df[(df["documento"] != "") & (df["pidm"] != "")]

    orden = ["anio"] + (["periodo"] if "periodo" in df.columns else [])
    df = (df.sort_values(orden, ascending=False)
            .drop_duplicates(subset=["documento", "pidm", "anio"]))
    return df.reset_index(drop=True), None


def cargar_matriculados(ruta):
    """El extracto listo para consultar, con caché en dos niveles.

    Leer el .xlsx cuesta cerca de un minuto, así que el resultado se guarda en
    memoria mientras dure la sesión y en un temporal del sistema entre
    corridas. El nombre del temporal lleva tamaño y fecha del original: un
    extracto nuevo genera otro archivo y el viejo se borra solo, sin que nadie
    tenga que acordarse de invalidar nada."""
    ruta = Path(ruta)
    if not ruta.is_file():
        return None, (f"❌ No se encontró la base de matriculados:\n   {ruta}\n"
                      f"   Define MATRICULADOS_FILE si está en otra ruta.")
    try:
        estado = ruta.stat()
    except OSError as e:
        return None, f"❌ No se pudo leer {ruta.name}: {e}"

    clave = f"{estado.st_size}_{int(estado.st_mtime)}"
    en_memoria = _cache_matriculados.get(str(ruta))
    if en_memoria and en_memoria[0] == clave:
        return en_memoria[1], None

    temporales  = Path(tempfile.gettempdir())
    # La versión en el nombre invalida los temporales de corridas anteriores
    # cuando cambian las columnas que se conservan o cómo se limpian (v2:
    # CODIGO; v3: NIVEL y SEDE; v4: CODIGO solo con dígitos).
    cache_disco = temporales / f"matriculados_pidm_v4_{clave}.pkl"
    if cache_disco.is_file():
        try:
            df = pd.read_pickle(cache_disco)
            _cache_matriculados[str(ruta)] = (clave, df)
            return df, None
        except Exception:
            pass   # Caché ilegible o de otra versión de pandas: se relee el original.

    print(f"   📗 Leyendo {ruta.name} — tarda cerca de un minuto la primera vez…")
    df, error = _leer_matriculados(ruta)
    if error:
        return None, error

    _cache_matriculados[str(ruta)] = (clave, df)
    try:
        for viejo in temporales.glob("matriculados_pidm_*.pkl"):
            if viejo != cache_disco:
                viejo.unlink()
        df.to_pickle(cache_disco)
    except OSError:
        pass   # Sin caché en disco solo se relee la próxima vez; no rompe el flujo.
    return df, None


def _anios_vigentes():
    """Los años que cuentan al traducir una cédula: el actual y el anterior."""
    actual = date.today().year
    return {actual - atras for atras in range(ANIOS_MATRICULADOS_ATRAS + 1)}


def buscar_matriculas(columna, valor):
    """Coincidencias del dato en el extracto: (vigentes, otras, error).

    'columna' es 'documento' (cédula) o 'codigo' (ID Banner); ambas se
    comparan solo por sus dígitos. 'otras' son las de años fuera del filtro.
    No sirven para resolver el PIDM, pero permiten explicar un 'no
    encontrado' — el estudiante está en el archivo, con una matrícula vieja —
    en vez de dejarlo mudo."""
    df, error = cargar_matriculados(ruta_matriculados())
    if error:
        return None, None, error
    if columna not in df.columns:
        return None, None, ("❌ La base de matriculados no trae la columna "
                            "CODIGO: no se puede buscar por ID Banner.")

    coincidencias = df[df[columna] == _solo_digitos(valor)]
    if coincidencias.empty:
        return [], [], None

    orden = ["anio"] + (["periodo"] if "periodo" in coincidencias.columns else [])
    filas = coincidencias.sort_values(orden, ascending=False).to_dict("records")

    vigentes = _anios_vigentes()
    dentro = [f for f in filas if f.get("anio") in vigentes]
    fuera  = [f for f in filas if f.get("anio") not in vigentes]
    return dentro, fuera, None


def _descripcion_matricula(fila):
    """Una línea con lo que identifica la matrícula, para reconocerla a ojo."""
    nombre = " ".join(parte for parte in (_texto(fila.get("nombre")),
                                          _texto(fila.get("apellido"))) if parte)
    anio = fila.get("anio")
    anio = "" if anio is None or pd.isna(anio) else str(int(anio))
    periodo  = _texto(fila.get("periodo"))
    vigencia = f"{anio}-{periodo}" if anio and periodo else anio

    partes = [f"PIDM {fila['pidm']}"]
    codigo = _texto(fila.get("codigo"))
    if codigo:
        partes.append(f"Código {codigo}")
    for dato in (nombre, vigencia, _texto(fila.get("programa"))):
        if dato:
            partes.append(dato)
    return "  |  ".join(partes)


def resolver_matricula(columna, valor, etiqueta):
    """La matrícula (fila del extracto) elegida para la cédula o el ID Banner,
    o None si no se resuelve. De ella salen el PIDM y los datos que se
    muestran del estudiante. 'etiqueta' nombra el dato en los mensajes.

    Cuando el dato trae más de un PIDM en las vigencias buscadas (un cambio
    de programa que abrió otro registro en Banner) se listan y elige el
    operador: adivinar aquí le ampliaría las actividades al estudiante
    equivocado."""
    valor = _solo_digitos(valor)
    if not valor:
        print(f"❌ {etiqueta} debe traer al menos un dígito.")
        return None

    dentro, fuera, error = buscar_matriculas(columna, valor)
    if error:
        print(f"\n{error}")
        return None

    anios = ", ".join(str(a) for a in sorted(_anios_vigentes(), reverse=True))
    if not dentro:
        print(f"\n❌ {etiqueta} {valor}: sin matrículas en {anios}.")
        if fuera:
            print("   Sí aparece en el archivo, pero en vigencias fuera del filtro:")
            for fila in fuera[:5]:
                print(f"     • {_descripcion_matricula(fila)}")
            print("   Si ese es el caso que buscas, ingresa el PIDM directamente.")
        return None

    primeras = {}
    for fila in dentro:
        primeras.setdefault(fila["pidm"], fila)
    pidms = list(primeras)

    if len(pidms) == 1:
        return primeras[pidms[0]]

    print(f"\n⚠️  {etiqueta} {valor} tiene {len(pidms)} PIDM en {anios}:")
    for indice, pidm in enumerate(pidms, start=1):
        print(f"   {indice}. {_descripcion_matricula(primeras[pidm])}")
    seleccion = input(f"\n   ¿Cuál usar? (1-{len(pidms)}) [1]: ").strip() or "1"
    if not seleccion.isdigit() or not 1 <= int(seleccion) <= len(pidms):
        print("❌ Selección no válida.")
        return None
    return primeras[pidms[int(seleccion) - 1]]


def pedir_identificador_estudiante():
    """Pregunta con qué dato buscar al estudiante y devuelve (PIDM, matrícula).

    La matrícula (fila del extracto de Banner) solo se conoce al buscar por
    cédula o ID Banner; por PIDM llega None para no cargar el extracto, que
    tarda cerca de un minuto, solo para mostrar sus datos.

    Se pregunta el tipo en vez de adivinarlo por el número: en el extracto hay
    valores que existen a la vez como PIDM y como cédula de otra persona, y
    resolver por parecido terminaría ampliándole las fechas a quien no era."""
    print("\n👤 Indique el dato del estudiante:")
    print("   1. 🆔 PIDM")
    print("   2. 🪪  Cédula")
    print("   3. 🎫 ID Banner")
    opcion = input("   ➜ ").strip() or "1"

    if opcion == "1":
        pidm = input("\n👤 Ingrese el PIDM del estudiante: ").strip()
        if not pidm:
            print("❌ PIDM requerido.")
            return None, None
        return pidm, None

    busquedas = {
        "2": ("documento", "Cédula",    "🪪  Ingrese la cédula del estudiante: "),
        "3": ("codigo",    "ID Banner", "🎫 Ingrese el ID Banner del estudiante: "),
    }
    if opcion not in busquedas:
        print("❌ Opción no válida.")
        return None, None

    columna, etiqueta, pregunta = busquedas[opcion]
    valor = input(f"\n{pregunta}").strip()
    if not valor:
        print(f"❌ {etiqueta} requerido.")
        return None, None
    fila = resolver_matricula(columna, valor, etiqueta)
    if fila is None:
        return None, None
    return fila["pidm"], fila


def _title_case(texto):
    """'VIR MAE EN DERECHO PROCESAL' → 'Vir Mae En Derecho Procesal'. Se
    capitaliza palabra por palabra (y no con str.title, que pone mayúscula
    tras cualquier signo: '2-SB' → '2-Sb'); split() además colapsa los
    espacios dobles que trae el extracto."""
    return " ".join(p.capitalize() for p in _texto(texto).split())


def _nombre_curso_en_linea(nombre):
    """El nombre del curso en una sola línea. Algunos cursos traen en Canvas
    un salto de línea pegado al nombre ('CALIDAD DEL AIRE\\n-[GRUPO B01]'),
    que partía el listado en dos renglones. Se colapsan los espacios y se
    quita el que queda antes del sufijo del grupo."""
    return re.sub(r"\s+(?=-\[)", "", " ".join(_texto(nombre).split()))


def mostrar_datos_estudiante(pidm, estudiante_info, matricula):
    """Ficha vertical del estudiante. Nombre completo, programa, nivel, sede
    e ID Banner salen de la matrícula de Banner (solo al buscar por cédula);
    por PIDM se usa el nombre de Canvas y esos campos se omiten."""
    matricula = matricula or {}
    nombre = " ".join(_texto(matricula.get(c)) for c in ("nombre", "apellido"))
    nombre = _title_case(nombre) or _title_case(estudiante_info.get("name"))

    campos = [
        ("✅", "Estudiante", nombre),
        ("🆔", "PIDM",       _texto(pidm)),
        ("🎫", "ID Banner",  _texto(matricula.get("codigo"))),
        ("📊", "Nivel",      _title_case(matricula.get("nivel"))),
        ("🎓", "Programa",   _title_case(matricula.get("programa"))),
        ("🏫", "Sede",       _title_case(matricula.get("sede"))),
        ("📧", "Email",      _texto(estudiante_info.get("email")) or "N/A"),
    ]
    print()
    for icono, etiqueta, valor in campos:
        if valor:
            print(f"{icono} {etiqueta + ':':<12}{valor}")


# ==================== FLUJO PRINCIPAL (OPCIÓN 4) ====================

def flujo_ampliacion_estudiante_individual():
    print("\n" + "=" * 62)
    print("  🎓 AMPLIACIÓN DE ACTIVIDADES — ESTUDIANTE INDIVIDUAL")
    print("=" * 62)

    limpiar_cache()

    sis_id, matricula = pedir_identificador_estudiante()
    if not sis_id:
        return

    estudiante_info = obtener_estudiante_por_sis_id(sis_id)
    if not estudiante_info:
        return

    mostrar_datos_estudiante(sis_id, estudiante_info, matricula)

    cursos_raw = obtener_cursos_estudiante(estudiante_info['id'])
    if not cursos_raw:
        print("❌ No se encontraron cursos activos.")
        return

    cursos = []
    cursos_por_termino = defaultdict(list)
    for curso in cursos_raw:
        term = curso.get('term') or {}
        curso['term_name'] = term.get('name', 'Sin término')
        curso['nombre_original'] = curso['name']
        curso['name'] = extraer_nombre_curso(curso['name'])
        cursos.append(curso)
        cursos_por_termino[curso['term_name']].append(curso)

    print(f"\n📚 CURSOS ACTIVOS ({len(cursos)}):")
    print("=" * 62)
    idx = 1
    cursos_numerados = []
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n📅 {termino}")
        print("-" * 62)
        for curso in cursos_por_termino[termino]:
            print(f"{idx}. {_nombre_curso_en_linea(curso['name'])}  (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    cursos = cursos_numerados
    todas_ampliaciones = []
    fecha_inicio_str = fecha_fin_str = ""

    while True:
        print(f"\n{'='*62}")
        print("🎯 SELECCIÓN DE CURSOS (números separados por comas, o 'fin'):")
        seleccion = input("Curso(s): ").strip()
        if seleccion.lower() == 'fin':
            break

        cursos_a_procesar = []
        try:
            for i in [int(x.strip()) for x in seleccion.split(',')]:
                if 1 <= i <= len(cursos):
                    cursos_a_procesar.append(cursos[i - 1])
                else:
                    print(f"⚠️ Índice {i} fuera de rango.")
        except ValueError:
            print("❌ Use números separados por comas.")
            continue

        if not cursos_a_procesar:
            continue

        fecha_inicio, fecha_fin, _ = solicitar_fechas_extension(None)
        if not fecha_inicio or not fecha_fin:
            continue

        fecha_inicio_iso = fecha_inicio.isoformat()
        fecha_fin_iso    = fecha_fin.isoformat()
        fecha_inicio_str = fecha_inicio.strftime("%d/%m/%Y")
        fecha_fin_str    = fecha_fin.strftime("%d/%m/%Y %H:%M")
        print(f"\n✅ 🟢 {fecha_inicio_str}  →  🔴 {fecha_fin_str}")

        for idx_c, curso in enumerate(cursos_a_procesar, 1):
            print(f"\n{'='*62}")
            print(f"📘 CURSO {idx_c}/{len(cursos_a_procesar)}: {curso['name']}")
            print(f"{'='*62}")

            fechas_curso = obtener_fechas_curso(curso['id'])
            if fechas_curso:
                mostrar_fechas_curso(fechas_curso)
                validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
                print(f"\n{validacion['mensaje']}")
                if not validacion['valido']:
                    amp = input("\n❓ ¿Ampliar fecha fin del curso +1 semana? (s/n): ").strip().lower()
                    if amp in ('s', 'si', 'sí', 'y', 'yes'):
                        fc_fin = validacion['fecha_curso_fin']
                        if fc_fin and ampliar_fechas_curso(curso['id'], None, fc_fin + timedelta(days=7)):
                            fechas_curso = obtener_fechas_curso(curso['id'])
                            if fechas_curso:
                                mostrar_fechas_curso(fechas_curso)
                    else:
                        if input("¿Continuar de todas formas? (s/n): ").strip().lower() not in (
                                's', 'si', 'sí', 'y', 'yes'):
                            print("⏭️  Saltando curso...")
                            continue

            print(f"\n🔍 Obteniendo actividades quiz...")
            actividades = obtener_actividades_con_datos_completos(curso['id'], estudiante_info['id'])
            if not actividades:
                print("❌ Sin actividades quiz. Saltando...")
                continue

            print(f"\n{'='*62}")
            print(f"📋 ACTIVIDADES QUIZ ({len(actividades)})")
            print(f"{'='*62}")

            for i, act in enumerate(actividades, 1):
                estado = _calcular_estado_fecha(
                    act['due_at_local'], act.get('tiene_override_personal', False))
                override_badge = '  🔵 Con override' if act.get('tiene_override_personal') else ''
                fv = (act['due_at_local'].strftime('%d/%m/%Y %H:%M')
                      if act['due_at_local'] else "Sin fecha")
                disp = act['intentos_disponibles']
                label_int = ("♾️  ilimitados" if disp == 'Ilimitado'
                             else "🔴 AGOTADOS" if disp == 0 else f"🟢 {disp} disp.")
                print(f"\n{'─'*58}")
                print(f"  {i}. {estado['emoji']} {act['name']}")
                print(f"     📅 {fv}   {estado['label']}{override_badge}")
                print(f"     🎯 Intentos: {label_int}  "
                      f"(realizados: {act['intentos_realizados']} | "
                      f"extras: {act['intentos_extras']})")
                print(act['calificacion_display'])

            print(f"\n{'='*62}")
            print("🎯 Actividades a ampliar (ej: 1,3) o 'todas':")
            sel = input("Actividades: ").strip()

            actividades_sel = []
            if sel.lower() in ('todas', 'all'):
                actividades_sel = actividades
            elif sel.lower() == 'fin':
                break
            else:
                try:
                    for i in [int(x.strip()) for x in sel.split(',')]:
                        if 1 <= i <= len(actividades):
                            actividades_sel.append(actividades[i - 1])
                        else:
                            print(f"⚠️ Índice {i} fuera de rango.")
                except ValueError:
                    print("❌ Formato incorrecto.")
                    continue

            if not actividades_sel:
                continue

            print(f"\n📋 RESUMEN: {estudiante_info['name']} ({sis_id}) | {curso['name']}")
            print(f"   📅 {fecha_inicio_str} → {fecha_fin_str}")
            for act in actividades_sel:
                disp  = act['intentos_disponibles']
                badge = ("♾️" if disp == 'Ilimitado' else "🔴" if disp == 0 else f"🟢 {disp}")
                est   = _calcular_estado_fecha(act['due_at_local'], act.get('tiene_override_personal'))
                print(f"   {est['emoji']} {act['name']}  [{badge}]")

            if input("\n❓ ¿Confirma la ampliación? (s/n): ").strip().lower() not in (
                    's', 'si', 'sí', 'y', 'yes'):
                print("❌ Cancelada.")
                continue

            ok = fail = 0
            for act in actividades_sel:
                print(f"\n📝 {act['name']}")
                if not gestionar_intentos_actividad(
                        curso['id'], act, estudiante_info['id'], estudiante_info['name']):
                    fail += 1
                    continue
                if extender_actividad_estudiante(
                        curso['id'], act['id'], estudiante_info['id'],
                        fecha_inicio_iso, fecha_fin_iso, act['name'], estudiante_info):
                    ok += 1
                else:
                    fail += 1

            todas_ampliaciones.append({'curso': curso['name'], 'exitosas': ok, 'fallidas': fail})
            print(f"\n✅ Completado — exitosas: {ok}  |  fallidas: {fail}")

    if todas_ampliaciones:
        print(f"\n{'='*62}")
        print("📊 RESUMEN FINAL")
        total_ok = total_fail = 0
        for r in todas_ampliaciones:
            print(f"\n📘 {r['curso']}")
            print(f"   ✅ {r['exitosas']}  ❌ {r['fallidas']}")
            total_ok   += r['exitosas']
            total_fail += r['fallidas']
        print(f"\n🎯 TOTAL — Exitosas: {total_ok}  |  Fallidas: {total_fail}")

    limpiar_cache()


# ==================== FUNCIONES LEGACY ====================

def obtener_cursos_por_periodo(account_id, term_id):
    params = {"enrollment_term_id": term_id, "per_page": 100}
    return list(client.paginate(f"accounts/{account_id}/courses", params=params))

def obtener_actividades_canvas(course_id):
    return list(client.paginate(f"courses/{course_id}/assignments"))

def obtener_estudiantes_del_curso(course_id):
    params = {"enrollment_type[]": "student", "per_page": 100}
    return list(client.paginate(f"courses/{course_id}/users", params=params))

def buscar_estudiante_por_sis_id(course_id, sis_id):
    for e in obtener_estudiantes_del_curso(course_id):
        if e.get('sis_user_id') == sis_id:
            return e
    return None

def convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False):
    try:
        fecha_dt = datetime.strptime(fecha_str, "%d/%m/%Y")
        hora     = 0 if es_fecha_inicio else 23
        minuto   = 0 if es_fecha_inicio else 55
        fecha_dt = fecha_dt.replace(hour=hora, minute=minuto, second=0)
        fecha_dt += timedelta(hours=5)
        return fecha_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        print("❌ Use DD/MM/YYYY")
        return None

def entrada_lista_vertical(mensaje):
    print(mensaje)
    valores = []
    while True:
        linea = input()
        if not linea.strip():
            break
        valores.append(linea.strip())
    return valores

def flujo_extensiones(curso_ids):
    actividades_nombre  = entrada_lista_vertical(
        "✏️ Nombres/fragmentos de actividades (ENTER vacío para terminar):")
    estudiantes_sis_ids = entrada_lista_vertical(
        "👤 SIS IDs de estudiantes (ENTER vacío para terminar):")
    while True:
        fi = convertir_fecha_dd_mm_yyyy_a_iso(input("📅 Fecha INICIO (DD/MM/YYYY): ").strip(), True)
        if fi:
            break
    while True:
        ff = convertir_fecha_dd_mm_yyyy_a_iso(input("📅 Fecha FIN (DD/MM/YYYY): ").strip(), False)
        if ff:
            break
    ok = fail = 0
    for curso_id in curso_ids:
        print(f"\n📘 Procesando curso {curso_id}...")
        actividades   = obtener_actividades_canvas(curso_id)
        seleccionadas = [a for a in actividades
                         if any(n.lower() in a['name'].lower() for n in actividades_nombre)]
        if not seleccionadas:
            print(f"⚠️ Sin coincidencias en {curso_id}.")
            continue
        for sis in estudiantes_sis_ids:
            estudiante = buscar_estudiante_por_sis_id(curso_id, sis)
            if not estudiante:
                print(f"🚫 '{sis}' no inscrito en {curso_id}.")
                continue
            for act in seleccionadas:
                if extender_actividad_estudiante(curso_id, act['id'], estudiante['id'],
                                                 fi, ff, act['name'], estudiante):
                    ok += 1
                else:
                    fail += 1
    print(f"\n📊 Exitosas: {ok}  |  Fallidas: {fail}")

def flujo_ampliacion_formato_especifico():
    print("\n🎯 AMPLIACIÓN GENERAL CON FORMATO ESPECÍFICO")
    curso_ids = entrada_lista_vertical("📘 IDs de cursos (ENTER vacío para terminar):")
    if not curso_ids:
        return
    print("\nFormato: Tipo|Nombre|FechaInicioISO|FechaFinISO")
    print("Ejemplo: Quiz|Unidad 1|2025-08-30T05:00:00Z|2025-09-17T04:55:59Z")
    actividades_fmt = []
    while True:
        linea = input().strip()
        if not linea:
            break
        partes = linea.split('|')
        if len(partes) == 4:
            actividades_fmt.append({
                'tipo': partes[0].strip(), 'nombre': partes[1].strip(),
                'fecha_inicio': partes[2].strip(), 'fecha_fin': partes[3].strip()})
        else:
            print("❌ Use: Tipo|Nombre|FechaInicio|FechaFin")
    if not actividades_fmt:
        return
    if input(f"\n¿Confirma en {len(curso_ids)} cursos? (s/n): ").lower() not in (
            's', 'si', 'sí', 'y', 'yes'):
        return
    ok = fail = 0
    for cid in curso_ids:
        todas = obtener_actividades_canvas(cid)
        for fmt in actividades_fmt:
            encontrada = next((a for a in todas if fmt['nombre'].lower() in a['name'].lower()), None)
            if not encontrada:
                print(f"⚠️ '{fmt['nombre']}' no encontrada en {cid}")
                fail += 1
                continue
            payload = {"assignment[unlock_at]": fmt['fecha_inicio'],
                       "assignment[due_at]": fmt['fecha_fin'],
                       "assignment[lock_at]": fmt['fecha_fin']}
            result = client.put(f"courses/{cid}/assignments/{encontrada['id']}", data=payload)
            if result is not None:
                print(f"✅ '{encontrada['name']}' actualizada en {cid}")
                ok += 1
            else:
                print(f"❌ Error actualizando '{encontrada['name']}' en {cid}")
                fail += 1
    print(f"\n📊 Exitosas: {ok}  |  Fallidas: {fail}")

def generar_informe_detallado():
    if not log_ampliaciones:
        print("📭 No se realizaron operaciones para generar informe.")
        return
    df        = pd.DataFrame(log_ampliaciones)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    _output_dir = find_project_root(__file__) / "data" / "04_activities" / "assignments"
    _output_dir.mkdir(parents=True, exist_ok=True)
    nombre    = str(_output_dir / f"informe_ampliaciones_{timestamp}.xlsx")
    with pd.ExcelWriter(nombre, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Detalle', index=False)
        if 'estudiante_sis_id' in df.columns:
            df_est = df[df['estudiante_sis_id'].notna() & (df['estudiante_sis_id'] != 'GENERAL')]
            if not df_est.empty:
                resumen = df_est.groupby(['estudiante_sis_id', 'estudiante_nombre']).agg(
                    Total_Actividades=('actividad_nombre', 'count'),
                    Cursos=('curso_id', lambda x: ', '.join(map(str, x.unique())))
                ).reset_index()
                resumen.to_excel(writer, sheet_name='Por_Estudiante', index=False)
        if 'actividad_nombre' in df.columns:
            mask_ext  = df.get('accion', pd.Series(dtype=str)).str.startswith('extension', na=False)
            df_ext    = df[mask_ext]
            if not df_ext.empty:
                resumen_act = df_ext.groupby('actividad_nombre').agg(
                    Total_Estudiantes=('estudiante_canvas_id', 'count'),
                    Cursos=('curso_id', lambda x: ', '.join(map(str, x.unique())))
                ).reset_index()
                resumen_act.to_excel(writer, sheet_name='Por_Actividad', index=False)
        if 'accion' in df.columns:
            df_int = df[df['accion'] == 'intento_extra_agregado']
            if not df_int.empty:
                df_int.to_excel(writer, sheet_name='Intentos_Extras', index=False)
            df_elim = df[df['accion'] == 'override_eliminado']
            if not df_elim.empty:
                df_elim.to_excel(writer, sheet_name='Reversiones', index=False)
            df_tard = df[df['accion'].str.startswith('extension', na=False) &
                         df.get('fuente', pd.Series(dtype=str)).eq('tardios')]
            # nota: la columna 'fuente' solo existirá si se agregó manualmente; se omite si no.
    print(f"📤 Informe exportado: {nombre}  ({len(df)} registros)")
    if 'curso_id' in df.columns:
        print(f"🏫 Cursos únicos: {df['curso_id'].nunique()}")


# ==================== MENÚ PRINCIPAL ====================

def menu():
    print("\n🚀 SISTEMA DE EXTENSIÓN DE ACTIVIDADES CANVAS v2.3")
    print("═" * 62)
    print("  ✅ Fix overrides detectados vía endpoint directo")
    print("  ✅ Fix calificaciones del ESTUDIANTE (no del admin)")
    print("  ✅ 3 presets de fecha automáticos")
    print("  ✅ Estado de fechas: 🔴 Vencida / 🟡 Próxima / 🟢 Activa")
    print("  ✅ Reversión de extensiones")
    print("  🆕 Ampliación por lote desde la base de solicitudes (Excel)")
    print("  🆕 Estudiantes tardíos desde la base Excel (ID SIS + PIDM)")
    print("═" * 62)

    preguntar_modo()

    while True:
        modo = "🧪 SIMULACIÓN — sin cambios reales" if MODO_SIMULACION else "🚀 EJECUCIÓN REAL"
        print(f"\n  🧭 MENÚ   [{modo}]")
        print("  1️⃣   Ampliación por IDs de cursos (masiva)")
        print("  2️⃣   Ampliación por IDs de periodos (masiva)")
        print("  3️⃣   Ampliación con formato específico (general)")
        print("  4️⃣   Ampliaciones individuales")
        print("  5️⃣   Ampliación de estudiantes tardíos (Programación Académica)")
        print("  6️⃣   Ampliación de solicitudes de la Gerencia de Operaciones")
        print("  7️⃣   Ver estado de actividades")
        print("  8️⃣   Revertir / eliminar extensión")
        print("  9️⃣   Generar informe de operaciones")
        print("  0️⃣   Salir")

        opcion = input("\n  Seleccione una opción: ").strip()

        try:
            _despachar_opcion(opcion)
        except CanvasAPIError as e:
            print(f"\n❌ Error de la API de Canvas — la operación se detuvo sin completarse: {e}")
        if opcion == "0":
            break

    if log_ampliaciones:
        print("\n📋 Generando informe final de la sesión...")
        generar_informe_detallado()


def _despachar_opcion(opcion):
        if opcion == "1":
            ids = entrada_lista_vertical("📘 IDs de cursos (ENTER vacío para terminar):")
            if ids:
                flujo_extensiones(ids)
        elif opcion == "2":
            term_ids = entrada_lista_vertical("📅 IDs de periodos (ENTER vacío para terminar):")
            todos = []
            for tid in term_ids:
                cursos = obtener_cursos_por_periodo(ACCOUNT_ID, tid)
                todos.extend(str(c['id']) for c in cursos)
                print(f"   📚 Periodo {tid}: {len(cursos)} cursos")
            if todos:
                flujo_extensiones(todos)
        elif opcion == "3":
            flujo_ampliacion_formato_especifico()
        elif opcion == "4":
            flujo_ampliacion_estudiante_individual()
        elif opcion == "5":
            flujo_ampliacion_estudiantes_tardios()
        elif opcion == "6":
            flujo_ampliacion_desde_base()
        elif opcion == "7":
            flujo_ver_estado_actividades()
        elif opcion == "8":
            flujo_revertir_extension_estudiante()
        elif opcion == "9":
            generar_informe_detallado()
        elif opcion == "0":
            print("👋 ¡Hasta luego!")
        else:
            print("  ❌ Opción no válida.")


if __name__ == "__main__":
    menu()
