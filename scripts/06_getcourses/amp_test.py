import requests
import os
import pandas as pd
from datetime import datetime, timedelta
from collections import defaultdict

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = "1"
HEADERS = {
    "Authorization": f"Bearer {Access_Token}",
    "User-Agent": "Ampliacion de Actividades/0.2.1"
}

log_ampliaciones = []

# ==================== SISTEMA DE CACHÉ ====================

_cache_fechas_cursos = {}
_cache_quiz_settings = {}
_cache_overrides_curso = {}
_cache_submissions = {}

def limpiar_cache():
    global _cache_fechas_cursos, _cache_quiz_settings, _cache_overrides_curso, _cache_submissions
    _cache_fechas_cursos = {}
    _cache_quiz_settings = {}
    _cache_overrides_curso = {}
    _cache_submissions = {}

# ==================== FUNCIONES BÁSICAS ====================

def extraer_nombre_curso(nombre_completo):
    """Extrae el nombre del curso después del último '/'"""
    if '/' in nombre_completo:
        return nombre_completo.rsplit('/', 1)[-1].strip()
    return nombre_completo

# ==================== CACHÉ: FECHAS, QUIZ SETTINGS, OVERRIDES ====================

def obtener_fechas_curso(course_id):
    if course_id in _cache_fechas_cursos:
        return _cache_fechas_cursos[course_id]

    url = f"{API_URL}courses/{course_id}"
    params = {"include": ["term"]}
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code == 200:
            course_data = response.json()
            term = course_data.get('term') or {}
            fechas = {
                'course_start_at': course_data.get('start_at'),
                'course_end_at': course_data.get('end_at'),
                'term_start_at': term.get('start_at'),
                'term_end_at': term.get('end_at'),
                'term_name': term.get('name', 'N/A'),
                'term': term,
                'restrict_enrollments_to_course_dates': course_data.get('restrict_enrollments_to_course_dates', False)
            }
            _cache_fechas_cursos[course_id] = fechas
            return fechas
        print(f"❌ Error al obtener fechas del curso: {response.status_code}")
        return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return None

def obtener_quiz_settings(course_id, quiz_id):
    cache_key = f"{course_id}_{quiz_id}"
    if cache_key in _cache_quiz_settings:
        return _cache_quiz_settings[cache_key]
    try:
        response = requests.get(f"{API_URL}courses/{course_id}/quizzes/{quiz_id}", headers=HEADERS, timeout=10)
        if response.status_code == 200:
            settings = response.json()
            _cache_quiz_settings[cache_key] = settings
            return settings
    except requests.exceptions.RequestException:
        pass
    return None

def obtener_overrides_curso(course_id):
    if course_id in _cache_overrides_curso:
        return _cache_overrides_curso[course_id]

    url = f"{API_URL}courses/{course_id}/assignments"
    params = {"include": ["overrides", "all_dates"], "per_page": 100}
    overrides_dict = {}
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                for assignment in response.json():
                    if 'overrides' in assignment:
                        overrides_dict[assignment['id']] = assignment['overrides']
                url = response.links['next']['url'] if 'next' in response.links else None
                params = {}
            else:
                break
        _cache_overrides_curso[course_id] = overrides_dict
        return overrides_dict
    except requests.exceptions.RequestException as e:
        print(f"❌ Error al obtener overrides: {e}")
        return {}


# ==================== FIX CHANGE 1: LOOKUP DIRECTO DE OVERRIDE ====================

def obtener_override_del_estudiante(course_id, assignment_id, student_id):
    """
    Consulta directamente el endpoint canónico de overrides de una actividad
    y retorna el override que corresponde al estudiante, o None si no existe.

    POR QUÉ ESTE ENFOQUE:
    ─────────────────────────────────────────────────────────────────────────────
    El método anterior buscaba overrides en el caché de /assignments?include[]=overrides.
    Ese caché puede estar desactualizado (creado en sesiones anteriores) o incompleto
    porque el endpoint de assignments no garantiza devolver todos los overrides de
    estudiante en todos los casos.

    El endpoint /assignments/{id}/overrides es la fuente canónica: siempre refleja
    el estado real en Canvas y devuelve la lista completa de overrides activos,
    incluyendo los de estudiantes individuales con su campo student_ids poblado.

    Con esto se resuelve el problema de "ya existe una ampliación pero el sistema
    no la detecta y falla al intentar crear un duplicado (POST en vez de PUT)".
    ─────────────────────────────────────────────────────────────────────────────

    Retorna: dict con los datos del override si existe, None en caso contrario.
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            for override in response.json():
                if student_id in override.get('student_ids', []):
                    return override
        elif response.status_code == 401:
            print("❌ Sin autorización para consultar overrides de la actividad.")
        elif response.status_code == 404:
            pass  # La actividad no tiene overrides: normal, retorna None
        else:
            print(f"⚠️  Error inesperado al consultar overrides ({response.status_code})")
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al consultar override: {e}")
    return None


# ==================== SUBMISSIONS DEL ESTUDIANTE ====================

def obtener_submissions_estudiante_bulk(course_id, student_id):
    """
    Obtiene todas las submissions de UN estudiante específico en UN curso.

    ⚠️  BUG CORREGIDO (v2.0): El endpoint /assignments?include[]=submission devuelve
    la submission del usuario AUTENTICADO (el admin), no la del estudiante.
    Este endpoint correcto usa /students/submissions?student_ids[]=<id>
    que sí filtra por el estudiante objetivo.

    Retorna: dict { assignment_id (int) -> submission_data (dict) }
    """
    cache_key = f"bulk_{course_id}_{student_id}"
    if cache_key in _cache_submissions:
        return _cache_submissions[cache_key]

    url = f"{API_URL}courses/{course_id}/students/submissions"
    params = {
        "student_ids[]": student_id,
        "include[]": ["submission_comments"],
        "per_page": 100
    }

    submissions_map = {}
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=15)
            if response.status_code == 200:
                for sub in response.json():
                    submissions_map[sub['assignment_id']] = sub
                url = response.links['next']['url'] if 'next' in response.links else None
                params = {}
            elif response.status_code == 401:
                print("❌ Sin autorización para obtener submissions. Verifica el token.")
                break
            else:
                print(f"⚠️  Error obteniendo submissions del estudiante: {response.status_code}")
                break
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al obtener submissions: {e}")

    _cache_submissions[cache_key] = submissions_map
    return submissions_map


def obtener_submission_individual(course_id, assignment_id, student_id):
    """
    Fallback: obtiene la submission de UN estudiante para UNA actividad específica.
    Se usa cuando el bulk no trae datos de esa actividad.
    """
    cache_key = f"{course_id}_{assignment_id}_{student_id}"
    if cache_key in _cache_submissions:
        return _cache_submissions[cache_key]

    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            sub = response.json()
            _cache_submissions[cache_key] = sub
            return sub
        elif response.status_code == 404:
            sub = {
                'attempt': 0, 'extra_attempts': 0,
                'workflow_state': 'unsubmitted',
                'score': None, 'grade': None
            }
            _cache_submissions[cache_key] = sub
            return sub
    except requests.exceptions.RequestException:
        pass
    return None


# ==================== HELPERS DE VISUALIZACIÓN DE CALIFICACIÓN ====================

def _formatear_estado_entrega(workflow_state):
    """Convierte el workflow_state en texto amigable con indicador visual."""
    estados = {
        'unsubmitted':    '⬜ No entregada',
        'submitted':      '📨 Entregada (pendiente de calificar)',
        'graded':         '✅ Calificada',
        'pending_review': '⏳ Pendiente de revisión',
        'excused':        '🔵 Eximida',
        'deleted':        '🗑️  Eliminada',
    }
    return estados.get(workflow_state, f'❓ {workflow_state}')


def _formatear_calificacion_display(submission, points_possible):
    """
    Construye una línea de calificación completa para mostrar en consola.
    Incluye: estado, puntaje, porcentaje, nota literal e intentos.
    """
    if not submission:
        return "   📊 Calificación: No disponible (sin submission)"

    estado = _formatear_estado_entrega(submission.get('workflow_state', 'unsubmitted'))
    score  = submission.get('score')
    grade  = submission.get('grade')
    lineas = [f"   📊 Estado:       {estado}"]

    if score is not None:
        pts = points_possible or 0
        if pts > 0:
            pct = (score / pts) * 100
            lineas.append(f"   📊 Puntaje:      {score} / {pts}  ({pct:.1f}%)")
            bloques = int(pct / 10)
            barra = "█" * bloques + "░" * (10 - bloques)
            lineas.append(f"   📊 Progreso:     [{barra}]")
        else:
            lineas.append(f"   📊 Puntaje:      {score} pts  (actividad sin puntos definidos)")
        if grade and str(grade) != str(score):
            lineas.append(f"   📊 Nota:         {grade}")
    else:
        if submission.get('workflow_state') == 'graded':
            lineas.append("   📊 Puntaje:      Calificada sin puntaje numérico")
            if grade:
                lineas.append(f"   📊 Nota:         {grade}")
        else:
            lineas.append("   📊 Puntaje:      Sin calificar aún")

    return "\n".join(lineas)


def mostrar_fechas_curso(fechas_curso):
    print("\n📅 FECHAS DEL CURSO/TÉRMINO:")
    print("=" * 60)
    if fechas_curso['term_name'] != 'N/A':
        print(f"📚 Término/Periodo: {fechas_curso['term_name']}")

    def fmt(iso):
        if iso:
            return datetime.fromisoformat(iso.replace('Z', '+00:00')).strftime('%d/%m/%Y %H:%M')
        return "No definido"

    print(f"🟢 Inicio del término: {fmt(fechas_curso['term_start_at'])}")
    print(f"🔴 Fin del término:    {fmt(fechas_curso['term_end_at'])}")
    print(f"🟢 Inicio del curso:   {fmt(fechas_curso['course_start_at'])}")
    print(f"🔴 Fin del curso:      {fmt(fechas_curso['course_end_at'])}")
    if fechas_curso['restrict_enrollments_to_course_dates']:
        print("⚠️  Las inscripciones están restringidas a las fechas del curso")
    print("=" * 60)


# ==================== INTENTOS ====================

def calcular_intentos_disponibles(actividad, submission):
    allowed = actividad.get('allowed_attempts') or 0
    realizados = (submission.get('attempt') or 0) if submission else 0
    extras = (submission.get('extra_attempts') or 0) if submission else 0

    if allowed < 0:
        return {'intentos_disponibles': 'Ilimitado', 'intentos_realizados': realizados,
                'intentos_permitidos': '∞', 'intentos_extras': extras}

    totales = allowed + extras
    disponibles = max(0, totales - realizados)
    return {'intentos_disponibles': disponibles, 'intentos_realizados': realizados,
            'intentos_permitidos': allowed, 'intentos_extras': extras}


def agregar_intento_extra(course_id, assignment_id, student_id, intentos_a_agregar=1):
    """Agrega intentos extras vía quiz extensions (quizzes) o submission (assignments)."""
    submission_actual = obtener_submission_individual(course_id, assignment_id, student_id)
    if not submission_actual:
        print("❌ No se pudo obtener información del submission actual")
        return False

    extras_actuales = submission_actual.get('extra_attempts') or 0
    nuevos_extras = extras_actuales + intentos_a_agregar

    try:
        resp_a = requests.get(f"{API_URL}courses/{course_id}/assignments/{assignment_id}",
                              headers=HEADERS, timeout=10)
        if resp_a.status_code != 200:
            print("❌ No se pudo obtener información de la actividad")
            return False

        quiz_id = resp_a.json().get('quiz_id')

        if quiz_id:
            url = f"{API_URL}courses/{course_id}/quizzes/{quiz_id}/extensions"
            payload = {"quiz_extensions": [{"user_id": student_id, "extra_attempts": intentos_a_agregar}]}
            response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
        else:
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
            payload = {"submission": {"extra_attempts": nuevos_extras}}
            response = requests.put(url, headers=HEADERS, json=payload, timeout=10)

    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return False

    if response.status_code == 200:
        print(f"✅ Se agregaron {intentos_a_agregar} intento(s) extra(s) → total extras: {nuevos_extras}")
        for key in list(_cache_submissions.keys()):
            if str(student_id) in key and str(assignment_id) in key:
                del _cache_submissions[key]
        bulk_key = f"bulk_{course_id}_{student_id}"
        if bulk_key in _cache_submissions:
            del _cache_submissions[bulk_key]

        log_ampliaciones.append({
            "curso_id": course_id,
            "estudiante_canvas_id": student_id,
            "actividad_id": assignment_id,
            "accion": "intento_extra_agregado",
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
        print("   ♾️  El estudiante tiene intentos ilimitados")
        return True
    if intentos_disp > 0:
        print(f"   ✅ El estudiante tiene {intentos_disp} intento(s) disponible(s)")
        return True

    print(f"   🔴 ALERTA: El estudiante NO tiene intentos disponibles")
    print(f"   📊 Realizados: {actividad_info.get('intentos_realizados', 0)}  |  "
          f"Permitidos: {actividad_info.get('intentos_permitidos', 0)}  |  "
          f"Extras actuales: {actividad_info.get('intentos_extras', 0)}")
    print("   ❓ ¿Desea agregar intentos extras?")
    print("   1. Sí, agregar intentos extras")
    print("   2. No, saltar esta actividad")
    print("   3. Cancelar todo el proceso")

    opcion = input("   Seleccione una opción (1/2/3): ").strip()

    if opcion == '1':
        while True:
            try:
                cantidad = int(input("   ¿Cuántos intentos extras? (1-10): ").strip())
                if 1 <= cantidad <= 10:
                    break
                print("   ⚠️  Ingrese un número entre 1 y 10")
            except ValueError:
                print("   ⚠️  Ingrese un número válido")
        return agregar_intento_extra(course_id, actividad_info['id'], student_id, cantidad)
    elif opcion == '2':
        print("   ⏭️  Saltando esta actividad...")
        return False
    else:
        print("   🚫 Proceso cancelado por el usuario")
        return False


# ==================== BULK RETRIEVAL DE ACTIVIDADES CON CALIFICACIONES ====================

def obtener_actividades_con_datos_completos(course_id, student_id):
    """
    Obtiene todas las actividades QUIZ del curso con:
      - Submission REAL del estudiante (no del admin)
      - Overrides (fechas personalizadas)
      - Quiz settings (intentos permitidos)
      - Calificación formateada lista para mostrar
    """
    url = f"{API_URL}courses/{course_id}/assignments"
    params = {"include": ["overrides"], "per_page": 100}
    raw_assignments = []

    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                raw_assignments.extend(response.json())
                url = response.links['next']['url'] if 'next' in response.links else None
                params = {}
            else:
                print(f"❌ Error al obtener actividades: {response.status_code}")
                break
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return []

    raw_quizzes = [a for a in raw_assignments if 'online_quiz' in a.get('submission_types', [])]

    if not raw_quizzes:
        return []

    print(f"   🔍 Obteniendo calificaciones del estudiante ({len(raw_quizzes)} quizzes)...")
    submissions_map = obtener_submissions_estudiante_bulk(course_id, student_id)

    actividades_completas = []

    for assignment in raw_quizzes:
        a_id = assignment['id']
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
        student_found = False

        for override in assignment.get('overrides', []):
            if student_id in override.get('student_ids', []):
                target_due_at    = override.get('due_at')
                target_unlock_at = override.get('unlock_at')
                target_lock_at   = override.get('lock_at')
                student_found    = True
                break

        if not student_found:
            for date_obj in assignment.get('all_dates', []):
                if date_obj.get('base'):
                    target_due_at    = date_obj.get('due_at')
                    target_unlock_at = date_obj.get('unlock_at')
                    target_lock_at   = date_obj.get('lock_at')
                    break

        if target_due_at is None:
            target_due_at    = assignment.get('due_at')
            target_unlock_at = assignment.get('unlock_at')
            target_lock_at   = assignment.get('lock_at')

        due_at_parsed = due_at_local = None
        if target_due_at:
            due_at_parsed = datetime.fromisoformat(target_due_at.replace('Z', '+00:00'))
            due_at_local  = due_at_parsed - timedelta(hours=5)

        calificacion_display = _formatear_calificacion_display(
            submission, assignment.get('points_possible', 0)
        )

        actividades_completas.append({
            'id':                   a_id,
            'name':                 assignment.get('name'),
            'due_at':               target_due_at,
            'due_at_parsed':        due_at_parsed,
            'due_at_local':         due_at_local,
            'unlock_at':            target_unlock_at,
            'lock_at':              target_lock_at,
            'points_possible':      assignment.get('points_possible', 0),
            'submission_types':     assignment.get('submission_types', []),
            'has_overrides':        bool(assignment.get('overrides')),
            'quiz_id':              quiz_id,
            'allowed_attempts':     allowed_attempts,
            'intentos_disponibles': info_intentos['intentos_disponibles'],
            'intentos_realizados':  info_intentos['intentos_realizados'],
            'intentos_permitidos':  info_intentos['intentos_permitidos'],
            'intentos_extras':      info_intentos['intentos_extras'],
            'score':                submission.get('score'),
            'grade':                submission.get('grade'),
            'workflow_state':       submission.get('workflow_state', 'unsubmitted'),
            'calificacion_display': calificacion_display,
        })

    return actividades_completas


# ==================== EXTENSIÓN DE ACTIVIDADES ====================

def extender_actividad_estudiante(course_id, assignment_id, student_id, fecha_inicio,
                                   fecha_fin, assignment_name, estudiante_info):
    """
    Crea o actualiza un override de fechas para el estudiante en una actividad.

    CAMBIO v2.1:
    ─────────────────────────────────────────────────────────────────────────────
    En lugar de buscar el override en el caché de /assignments?include[]=overrides
    (que puede estar desactualizado o incompleto entre sesiones), se consulta
    directamente el endpoint /assignments/{id}/overrides, que es la fuente
    canónica y siempre refleja el estado real en Canvas.

    Flujo:
      • Override encontrado → PUT (actualización in-place, sin borrarlo)
      • Override no encontrado → POST (creación nueva)

    No es necesario borrar y recrear: el PUT actualiza los campos enviados
    y es la operación recomendada por la API de Canvas para este caso.
    ─────────────────────────────────────────────────────────────────────────────
    """
    override_existente = obtener_override_del_estudiante(course_id, assignment_id, student_id)

    payload = {
        "assignment_override": {
            "student_ids": [student_id],
            "title": f"Extension para {estudiante_info['name']}",
            "due_at": fecha_fin,
            "unlock_at": fecha_inicio,
            "lock_at": fecha_fin
        }
    }

    try:
        if override_existente:
            oid = override_existente['id']
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{oid}"
            print(f"   🔄 Override existente detectado (ID: {oid}). Reprogramando...")
            response = requests.put(url, headers=HEADERS, json=payload, timeout=10)
            accion = "actualizada"
        else:
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
            print(f"   ✨ Sin override previo. Creando extensión nueva...")
            response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
            accion = "creada"
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return False

    if response.status_code in [200, 201]:
        print(f"✅ Extensión {accion}: '{assignment_name}'")
        if course_id in _cache_overrides_curso:
            del _cache_overrides_curso[course_id]

        log_ampliaciones.append({
            "curso_id":              course_id,
            "estudiante_canvas_id":  student_id,
            "estudiante_sis_id":     estudiante_info.get('sis_user_id', 'N/A'),
            "estudiante_nombre":     estudiante_info['name'],
            "actividad_id":          assignment_id,
            "actividad_nombre":      assignment_name,
            "fecha_inicio":          fecha_inicio,
            "fecha_fin":             fecha_fin,
            "fecha_procesado":       datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "accion":                f"extension_fechas_{accion}"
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
    try:
        response = requests.put(f"{API_URL}courses/{course_id}", headers=HEADERS,
                                json=payload, timeout=10)
        if response.status_code == 200:
            print("✅ Fechas del curso actualizadas exitosamente")
            _cache_fechas_cursos.pop(course_id, None)
            return True
        print(f"❌ Error al actualizar fechas: {response.status_code} — {response.text}")
        return False
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return False


def validar_fechas_actividad(fecha_inicio_actividad, fecha_fin_actividad, fechas_curso):
    fecha_curso_fin = None
    for campo in ('course_end_at', 'term_end_at'):
        if fechas_curso.get(campo):
            fecha_curso_fin = datetime.fromisoformat(
                fechas_curso[campo].replace('Z', '+00:00')
            ).replace(tzinfo=None)
            break

    if not fecha_curso_fin:
        return {'valido': True, 'mensaje': '⚠️  El curso no tiene fecha de fin definida',
                'fecha_curso_fin': None}

    ffa = (fecha_fin_actividad.replace(tzinfo=None)
           if hasattr(fecha_fin_actividad, 'tzinfo') and fecha_fin_actividad.tzinfo
           else fecha_fin_actividad)
    if isinstance(ffa, str):
        ffa = datetime.fromisoformat(ffa.replace('Z', '+00:00')).replace(tzinfo=None)

    if ffa > fecha_curso_fin:
        dias = (ffa - fecha_curso_fin).days
        return {
            'valido': False,
            'mensaje': (f"⚠️  La fecha de fin ({ffa.strftime('%d/%m/%Y')}) excede "
                        f"la fecha del curso ({fecha_curso_fin.strftime('%d/%m/%Y')}) "
                        f"por {dias} día(s)"),
            'fecha_curso_fin': fecha_curso_fin
        }
    return {'valido': True,
            'mensaje': '✅ Las fechas están dentro del rango del curso',
            'fecha_curso_fin': fecha_curso_fin}


# ==================== CHANGE 2: PRESETS DE FECHAS ====================

# Días de semana: 0=Lunes, 1=Martes, 2=Miércoles, 3=Jueves,
#                 4=Viernes, 5=Sábado, 6=Domingo

PRESETS_FECHAS = {
    '1': {
        'label':        'Sáb → Mar  (inmediato)',
        'descripcion':  'Sábado inmediato → Martes siguiente a las 23:55',
        'inicio_dia':   5,   # Sábado
        'semanas':      0,
        'dias_duracion': 3,
    },
    '2': {
        'label':        'Mié → Sáb  (inmediato)',
        'descripcion':  'Miércoles inmediato → Sábado siguiente a las 23:55',
        'inicio_dia':   2,   # Miércoles
        'semanas':      0,
        'dias_duracion': 3,
    },
    '3': {
        'label':        'Sáb → Mar  (siguiente semana)',
        'descripcion':  'Sábado de la semana entrante → Martes a las 23:55',
        'inicio_dia':   5,   # Sábado
        'semanas':      1,   # +7 días sobre el sábado inmediato
        'dias_duracion': 3,
    },
}


def _proximo_dia_semana(dia_objetivo, semanas_adicionales=0):
    """
    Calcula la fecha del próximo día de semana indicado.

    Args:
        dia_objetivo (int): 0=Lunes … 5=Sábado … 6=Domingo
        semanas_adicionales (int):
            0 → próximo (incluye hoy si hoy coincide con el día objetivo)
            1 → el de la semana siguiente (siempre al menos 7 días desde hoy)

    Retorna: datetime a las 00:00:00

    Ejemplos (hoy = miércoles):
        _proximo_dia_semana(5, 0) → sábado de esta semana    (3 días)
        _proximo_dia_semana(5, 1) → sábado de la próxima sem (10 días)
        _proximo_dia_semana(2, 0) → hoy mismo (es miércoles) ( 0 días)
        _proximo_dia_semana(2, 1) → miércoles próx. semana   ( 7 días)
    """
    hoy = datetime.now()
    dias_hasta = (dia_objetivo - hoy.weekday()) % 7
    offset_total = dias_hasta + (semanas_adicionales * 7)
    return (hoy + timedelta(days=offset_total)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def calcular_fechas_preset(preset_key):
    """
    Retorna (fecha_inicio, fecha_fin) para el preset indicado.
    La fecha_fin siempre cae a las 23:55 del día correspondiente.
    """
    preset = PRESETS_FECHAS.get(preset_key)
    if not preset:
        return None, None
    fecha_inicio = _proximo_dia_semana(preset['inicio_dia'], preset['semanas'])
    fecha_fin = (fecha_inicio + timedelta(days=preset['dias_duracion'])).replace(
        hour=23, minute=55, second=0
    )
    return fecha_inicio, fecha_fin


def solicitar_fechas_extension(fechas_curso=None):
    """
    Presenta al usuario cuatro opciones de fechas:
      1. Sáb → Mar inmediato
      2. Mié → Sáb inmediato
      3. Sáb → Mar siguiente semana
      4. Fechas manuales

    Muestra las fechas calculadas junto a cada opción para que el usuario
    pueda elegir con toda la información sin tener que confirmar primero.
    El menú itera hasta recibir una selección válida y confirmada.

    Retorna: (fecha_inicio, fecha_fin, ampliar_curso)
      - ampliar_curso=True indica que el usuario quiere ampliar el curso antes de continuar.
    """
    print("\n🎯 SELECCIÓN DE FECHAS DE EXTENSIÓN")
    print("=" * 60)

    # Mostrar advertencia de fecha límite del curso/término
    if fechas_curso:
        for campo, label in (('course_end_at', 'curso'), ('term_end_at', 'término')):
            if fechas_curso.get(campo):
                fl = datetime.fromisoformat(fechas_curso[campo].replace('Z', '+00:00'))
                print(f"⚠️  Fecha límite del {label}: {fl.strftime('%d/%m/%Y %H:%M')}")
                break
        print()

    # Pre-calcular las tres opciones automáticas para mostrarlas en el menú
    previews = {key: calcular_fechas_preset(key) for key in PRESETS_FECHAS}

    fecha_inicio = fecha_fin = None

    while fecha_inicio is None:
        print("  Opción  │ Rango                        │ Fechas calculadas")
        print("  ────────┼──────────────────────────────┼─────────────────────────────")
        for key, (fi, ff) in previews.items():
            label = PRESETS_FECHAS[key]['label']
            rango = f"{fi.strftime('%d/%m/%Y')} → {ff.strftime('%d/%m/%Y')}"
            print(f"  {key}️⃣      │ {label:<28} │ {rango}")
        print(f"  4️⃣      │ {'Fechas manuales':<28} │ (ingresar manualmente)")
        print("  ────────┴──────────────────────────────┴─────────────────────────────")

        modo = input("\nSeleccione una opción (1/2/3/4): ").strip()

        if modo in ('1', '2', '3'):
            fi_preview, ff_preview = previews[modo]
            preset = PRESETS_FECHAS[modo]
            print(f"\n💡 {preset['descripcion']}")
            print(f"   🟢 Inicio: {fi_preview.strftime('%d/%m/%Y')} 00:00")
            print(f"   🔴 Fin:    {ff_preview.strftime('%d/%m/%Y')} 23:55")
            confirmacion = input("\n¿Confirmar estas fechas? (s/n): ").strip().lower()
            if confirmacion in ('s', 'si', 'sí', 'y', 'yes'):
                fecha_inicio, fecha_fin = fi_preview, ff_preview
            else:
                print("↩️  Volviendo al menú de fechas...\n")

        elif modo == '4':
            while True:
                try:
                    fecha_inicio = datetime.strptime(
                        input("Fecha de inicio (DD/MM/YYYY): ").strip(), "%d/%m/%Y"
                    ).replace(hour=0, minute=0, second=0)
                    break
                except ValueError:
                    print("❌ Use el formato DD/MM/YYYY")
            while True:
                try:
                    fecha_fin = datetime.strptime(
                        input("Fecha de fin (DD/MM/YYYY): ").strip(), "%d/%m/%Y"
                    ).replace(hour=23, minute=55, second=0)
                    break
                except ValueError:
                    print("❌ Use el formato DD/MM/YYYY")

        else:
            print("❌ Opción no válida. Elija 1, 2, 3 o 4.\n")

    # Validar contra fechas del curso si se proporcionaron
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


# ==================== ESTUDIANTE / CURSOS ====================

def obtener_estudiante_por_sis_id(sis_user_id):
    url = f"{API_URL}accounts/{ACCOUNT_ID}/users"
    params = {"search_term": sis_user_id}
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code == 200:
            for usuario in response.json():
                if usuario.get('sis_user_id') == sis_user_id:
                    return usuario
            print(f"❌ No se encontró un usuario con SIS_ID: {sis_user_id}")
        else:
            print(f"❌ Error al buscar usuario: {response.status_code}")
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
    return None


def obtener_cursos_estudiante(student_id):
    url = f"{API_URL}users/{student_id}/courses"
    params = {"enrollment_state": "active", "include": ["term"], "per_page": 100}
    cursos = []
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                cursos.extend(response.json())
                url = response.links['next']['url'] if 'next' in response.links else None
                params = {}
            else:
                print(f"❌ Error al obtener cursos: {response.status_code}")
                break
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
    return cursos


# ==================== FLUJO PRINCIPAL ====================

def flujo_ampliacion_estudiante_individual():
    print("\n" + "=" * 60)
    print("🎓 AMPLIACIÓN DE ACTIVIDADES PARA ESTUDIANTE INDIVIDUAL")
    print("=" * 60)

    limpiar_cache()

    sis_id = input("\n👤 Ingrese el SIS_ID del estudiante: ").strip()
    if not sis_id:
        print("❌ Debe ingresar un SIS_ID válido.")
        return

    estudiante_info = obtener_estudiante_por_sis_id(sis_id)
    if not estudiante_info:
        return

    print(f"\n✅ Estudiante encontrado: {estudiante_info['name']}")
    print(f"   📧 Email:     {estudiante_info.get('email', 'N/A')}")
    print(f"   🆔 Canvas ID: {estudiante_info['id']}")

    print("\n🔍 Obteniendo cursos del estudiante...")
    cursos_raw = obtener_cursos_estudiante(estudiante_info['id'])
    if not cursos_raw:
        print("❌ No se encontraron cursos activos para este estudiante.")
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
    print("=" * 60)
    idx = 1
    cursos_numerados = []
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n📅 {termino}")
        print("-" * 60)
        for curso in cursos_por_termino[termino]:
            print(f"{idx}. {curso['name']}  (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    cursos = cursos_numerados
    todas_ampliaciones = []
    fecha_inicio_str = fecha_fin_str = ""

    while True:
        print(f"\n{'='*60}")
        print("🎯 SELECCIÓN DE CURSOS")
        print(f"{'='*60}")
        print("Ingrese el número del curso, varios separados por comas, o 'fin' para terminar:")

        seleccion = input("Curso(s): ").strip()
        if seleccion.lower() == 'fin':
            break

        cursos_a_procesar = []
        try:
            indices = [int(x.strip()) for x in seleccion.split(',')]
            for i in indices:
                if 1 <= i <= len(cursos):
                    cursos_a_procesar.append(cursos[i - 1])
                else:
                    print(f"⚠️ Índice {i} fuera de rango, ignorado.")
        except ValueError:
            print("❌ Use números separados por comas.")
            continue

        if not cursos_a_procesar:
            print("❌ No se seleccionaron cursos válidos.")
            continue

        print(f"\n✅ {len(cursos_a_procesar)} curso(s) seleccionados")

        print(f"\n{'='*60}")
        print("📅 FECHAS DE EXTENSIÓN (aplican a todos los cursos seleccionados)")
        print(f"{'='*60}")
        fecha_inicio, fecha_fin, _ = solicitar_fechas_extension(None)
        if not fecha_inicio or not fecha_fin:
            print("❌ No se pudieron establecer las fechas.")
            continue

        fecha_inicio_iso = fecha_inicio.isoformat()
        fecha_fin_iso    = fecha_fin.isoformat()
        fecha_inicio_str = fecha_inicio.strftime("%d/%m/%Y")
        fecha_fin_str    = fecha_fin.strftime("%d/%m/%Y %H:%M")
        print(f"\n✅ 🟢 Inicio: {fecha_inicio_str}  |  🔴 Fin: {fecha_fin_str}")

        for idx_c, curso in enumerate(cursos_a_procesar, 1):
            print(f"\n{'='*60}")
            print(f"📘 CURSO {idx_c}/{len(cursos_a_procesar)}: {curso['name']}")
            print(f"{'='*60}")

            fechas_curso = obtener_fechas_curso(curso['id'])
            if fechas_curso:
                mostrar_fechas_curso(fechas_curso)

                validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
                print(f"\n{validacion['mensaje']}")

                if not validacion['valido']:
                    ampliar = input("\n❓ ¿Ampliar la fecha fin del curso +1 semana antes de continuar? (s/n): ").strip().lower()
                    if ampliar in ('s', 'si', 'sí', 'y', 'yes'):
                        fc_fin = validacion['fecha_curso_fin']
                        if fc_fin:
                            if ampliar_fechas_curso(curso['id'], None, fc_fin + timedelta(days=7)):
                                fechas_curso = obtener_fechas_curso(curso['id'])
                                if fechas_curso:
                                    mostrar_fechas_curso(fechas_curso)
                    else:
                        continuar = input("¿Continuar de todas formas? (s/n): ").strip().lower()
                        if continuar not in ('s', 'si', 'sí', 'y', 'yes'):
                            print("⏭️  Saltando este curso...")
                            continue

            print(f"\n🔍 Obteniendo actividades QUIZ y calificaciones del estudiante...")
            actividades = obtener_actividades_con_datos_completos(curso['id'], estudiante_info['id'])

            if not actividades:
                print("❌ No se encontraron actividades QUIZ en este curso. Saltando...")
                continue

            print(f"\n{'='*60}")
            print(f"📋 ACTIVIDADES QUIZ ELEGIBLES ({len(actividades)})")
            print(f"{'='*60}")

            for i, act in enumerate(actividades, 1):
                fv = (act['due_at_local'].strftime('%d/%m/%Y %H:%M')
                      if act['due_at_local'] else "Sin fecha")

                disp = act['intentos_disponibles']
                if disp == 'Ilimitado':
                    label_intentos = "♾️  Intentos: ilimitados"
                elif disp == 0:
                    label_intentos = "🔴 Intentos: AGOTADOS"
                else:
                    label_intentos = f"🟢 Intentos disponibles: {disp}"

                print(f"\n{'─'*56}")
                print(f"  {i}. 📝 {act['name']}")
                print(f"     📅 Vencimiento: {fv}")
                print(f"     {label_intentos}  "
                      f"(realizados: {act['intentos_realizados']}  |  "
                      f"extras: {act['intentos_extras']})")
                print(act['calificacion_display'])

            print(f"\n{'='*60}")

            print("🎯 Seleccione actividades a ampliar (ej: 1,3) o 'todas':")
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
                            print(f"⚠️ Índice {i} fuera de rango, ignorado.")
                except ValueError:
                    print("❌ Formato incorrecto.")
                    continue

            if not actividades_sel:
                print("❌ Sin actividades seleccionadas. Saltando...")
                continue

            print(f"\n📋 RESUMEN:")
            print(f"   👤 Estudiante: {estudiante_info['name']} ({sis_id})")
            print(f"   📘 Curso:      {curso['name']}")
            print(f"   📅 Período:    {fecha_inicio_str} → {fecha_fin_str}")
            print(f"   📊 Actividades seleccionadas: {len(actividades_sel)}")
            for act in actividades_sel:
                disp = act['intentos_disponibles']
                badge = ("♾️" if disp == 'Ilimitado'
                         else "🔴 SIN INTENTOS" if disp == 0
                         else f"🟢 {disp} disp.")
                print(f"      • {act['name']}  [{badge}]")

            if input("\n❓ ¿Confirma la ampliación? (s/n): ").strip().lower() not in (
                    's', 'si', 'sí', 'y', 'yes'):
                print("❌ Ampliación cancelada para este curso.")
                continue

            print(f"\n🔄 Procesando ampliaciones...")
            ok = fail = 0
            for act in actividades_sel:
                print(f"\n📝 {act['name']}")
                if not gestionar_intentos_actividad(
                        curso['id'], act, estudiante_info['id'], estudiante_info['name']):
                    print("⏭️  Saltando...")
                    fail += 1
                    continue
                if extender_actividad_estudiante(
                        curso['id'], act['id'], estudiante_info['id'],
                        fecha_inicio_iso, fecha_fin_iso,
                        act['name'], estudiante_info):
                    ok += 1
                else:
                    fail += 1

            todas_ampliaciones.append({'curso': curso['name'], 'exitosas': ok, 'fallidas': fail})
            print(f"\n✅ Curso completado — exitosas: {ok}  |  fallidas: {fail}")

    if todas_ampliaciones:
        print(f"\n{'='*60}")
        print("📊 RESUMEN FINAL")
        print(f"{'='*60}")
        print(f"👤 Estudiante: {sis_id}")
        print(f"📅 Período:    {fecha_inicio_str} → {fecha_fin_str}")
        total_ok = total_fail = 0
        for r in todas_ampliaciones:
            print(f"\n📘 {r['curso']}")
            print(f"   ✅ Exitosas: {r['exitosas']}  |  ❌ Fallidas: {r['fallidas']}")
            total_ok   += r['exitosas']
            total_fail += r['fallidas']
        print(f"\n🎯 TOTAL — Exitosas: {total_ok}  |  Fallidas: {total_fail}  "
              f"|  Cursos: {len(todas_ampliaciones)}")

    limpiar_cache()


# ==================== FUNCIONES LEGACY (MANTENIDAS) ====================

def obtener_cursos_por_periodo(account_id, term_id):
    cursos = []
    url = f"{API_URL}accounts/{account_id}/courses?enrollment_term_id={term_id}&per_page=100"
    while url:
        response = requests.get(url, headers=HEADERS)
        if response.status_code != 200:
            print(f"❌ Error al obtener cursos del periodo {term_id}")
            return []
        cursos.extend(response.json())
        url = response.links['next']['url'] if 'next' in response.links else None
    return cursos


def obtener_actividades_canvas(course_id):
    url = f"{API_URL}courses/{course_id}/assignments"
    actividades = []
    while url:
        response = requests.get(url, headers=HEADERS)
        if response.status_code != 200:
            return []
        actividades.extend(response.json())
        url = response.links['next']['url'] if 'next' in response.links else None
    return actividades


def obtener_estudiantes_del_curso(course_id):
    url = f"{API_URL}courses/{course_id}/users"
    params = {"enrollment_type": "student", "per_page": 100}
    estudiantes = []
    while url:
        response = requests.get(url, headers=HEADERS, params=params)
        if response.status_code != 200:
            return []
        estudiantes.extend(response.json())
        url = response.links['next']['url'] if 'next' in response.links else None
        params = None
    return estudiantes


def buscar_estudiante_por_sis_id(course_id, sis_id):
    for e in obtener_estudiantes_del_curso(course_id):
        if e.get('sis_user_id') == sis_id:
            return e
    return None


def convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False):
    try:
        fecha_dt = datetime.strptime(fecha_str, "%d/%m/%Y")
        hora = 0 if es_fecha_inicio else 23
        minuto = 0 if es_fecha_inicio else 55
        fecha_dt = fecha_dt.replace(hour=hora, minute=minuto, second=0)
        fecha_dt += timedelta(hours=5)   # Colombia → UTC
        return fecha_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        print("❌ Formato de fecha incorrecto. Use DD/MM/YYYY")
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
    actividades_nombre = entrada_lista_vertical(
        "✏️ Ingrese nombres/fragmentos de actividades (ENTER en vacío para terminar):")
    estudiantes_sis_ids = entrada_lista_vertical(
        "👤 Ingrese SIS IDs de estudiantes (ENTER en vacío para terminar):")

    while True:
        fs = input("📅 Fecha INICIO (DD/MM/YYYY): ").strip()
        fi = convertir_fecha_dd_mm_yyyy_a_iso(fs, True)
        if fi:
            break
    while True:
        fs2 = input("📅 Fecha FIN (DD/MM/YYYY): ").strip()
        ff = convertir_fecha_dd_mm_yyyy_a_iso(fs2, False)
        if ff:
            break

    ok = fail = 0
    for curso_id in curso_ids:
        print(f"\n📘 Procesando curso {curso_id}...")
        actividades = obtener_actividades_canvas(curso_id)
        seleccionadas = [a for a in actividades
                         if any(n.lower() in a['name'].lower() for n in actividades_nombre)]
        if not seleccionadas:
            print(f"⚠️ Sin actividades coincidentes en {curso_id}.")
            continue
        for sis in estudiantes_sis_ids:
            estudiante = buscar_estudiante_por_sis_id(curso_id, sis)
            if not estudiante:
                print(f"🚫 Estudiante '{sis}' no inscrito en {curso_id}.")
                continue
            for act in seleccionadas:
                if extender_actividad_estudiante(
                        curso_id, act['id'], estudiante['id'], fi, ff, act['name'], estudiante):
                    ok += 1
                else:
                    fail += 1

    print(f"\n📊 Exitosas: {ok}  |  Fallidas: {fail}")


def flujo_ampliacion_formato_especifico():
    print("\n🎯 AMPLIACIÓN GENERAL CON FORMATO ESPECÍFICO")
    curso_ids = entrada_lista_vertical("📘 IDs de cursos (ENTER en vacío para terminar):")
    if not curso_ids:
        return

    print("\nFormato: Tipo|Nombre|FechaInicioISO|FechaFinISO")
    print("Ejemplo: Quiz|Unidad 1 - Evaluacion|2025-08-30T05:00:00Z|2025-09-17T04:55:59Z")
    print("ENTER vacío para terminar:")

    actividades_fmt = []
    while True:
        linea = input().strip()
        if not linea:
            break
        partes = linea.split('|')
        if len(partes) == 4:
            actividades_fmt.append({
                'tipo': partes[0].strip(), 'nombre': partes[1].strip(),
                'fecha_inicio': partes[2].strip(), 'fecha_fin': partes[3].strip()
            })
        else:
            print("❌ Use: Tipo|Nombre|FechaInicio|FechaFin")

    if not actividades_fmt:
        return

    if input(f"\n¿Confirma ampliación general en {len(curso_ids)} cursos? (s/n): ").lower() not in (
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
            url = f"{API_URL}courses/{cid}/assignments/{encontrada['id']}"
            payload = {"assignment[unlock_at]": fmt['fecha_inicio'],
                       "assignment[due_at]": fmt['fecha_fin'],
                       "assignment[lock_at]": fmt['fecha_fin']}
            r = requests.put(url, headers=HEADERS, data=payload)
            if r.status_code in (200, 201):
                print(f"✅ '{encontrada['name']}' actualizada en {cid}")
                ok += 1
            else:
                print(f"❌ Error {r.status_code}")
                fail += 1

    print(f"\n📊 Exitosas: {ok}  |  Fallidas: {fail}")


def generar_informe_detallado():
    if not log_ampliaciones:
        print("📭 No se realizaron ampliaciones para generar informe.")
        return

    df = pd.DataFrame(log_ampliaciones)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre = f"informe_ampliaciones_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Ampliaciones_Detalle', index=False)

        if 'estudiante_sis_id' in df.columns:
            df_est = df[df['estudiante_sis_id'].notna() & (df['estudiante_sis_id'] != 'GENERAL')]
            if not df_est.empty:
                resumen = df_est.groupby(['estudiante_sis_id', 'estudiante_nombre']).agg(
                    Total_Actividades=('actividad_nombre', 'count'),
                    Cursos_Afectados=('curso_id', lambda x: ', '.join(map(str, x.unique())))
                ).reset_index()
                resumen.to_excel(writer, sheet_name='Resumen_por_Estudiante', index=False)

        if 'actividad_nombre' in df.columns:
            df_act = df[df.get('accion', '') != 'intento_extra_agregado']
            if not df_act.empty:
                resumen_act = df_act.groupby('actividad_nombre').agg(
                    Total_Estudiantes=('estudiante_canvas_id', 'count'),
                    Cursos_Afectados=('curso_id', lambda x: ', '.join(map(str, x.unique())))
                ).reset_index()
                resumen_act.to_excel(writer, sheet_name='Resumen_por_Actividad', index=False)

        df_int = df[df.get('accion', pd.Series(dtype=str)) == 'intento_extra_agregado'] \
            if 'accion' in df.columns else pd.DataFrame()
        if not df_int.empty:
            df_int.to_excel(writer, sheet_name='Intentos_Extras', index=False)

    print(f"📤 Informe exportado: {nombre}")
    print(f"📋 Total registros:   {len(df)}")
    if 'curso_id' in df.columns:
        print(f"🏫 Cursos únicos:     {df['curso_id'].nunique()}")


# ==================== MENÚ ====================

def menu():
    print("🚀 SISTEMA DE EXTENSIÓN DE ACTIVIDADES CANVAS v2.1")
    print("=" * 60)
    print("✅ FIX: Overrides existentes detectados vía endpoint directo")
    print("✅ FIX: Calificaciones del ESTUDIANTE (no del admin)")
    print("✅ NUEVO: 3 presets de fecha automáticos (Sáb→Mar, Mié→Sáb, Sáb→Mar+1sem)")
    print("✅ Barra de progreso visual por actividad")
    print("=" * 60)

    while True:
        print("\n🧭 MENÚ DE OPCIONES")
        print("1️⃣  Ingresar IDs de cursos manualmente")
        print("2️⃣  Ingresar IDs de periodos")
        print("3️⃣  Ampliación con formato específico (general)")
        print("4️⃣  Ampliación para un estudiante individual")
        print("5️⃣  Generar informe de ampliaciones")
        print("6️⃣  Salir")

        opcion = input("Seleccione una opción: ").strip()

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
            generar_informe_detallado()
        elif opcion == "6":
            print("👋 ¡Hasta luego!")
            break
        else:
            print("❌ Opción no válida.")

    if log_ampliaciones:
        print("\n📋 Generando informe final...")
        generar_informe_detallado()


if __name__ == "__main__":
    menu()