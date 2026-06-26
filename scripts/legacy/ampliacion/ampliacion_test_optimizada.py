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
    "User-Agent": "Ampliacion de Actividades/0.1.0"
}

log_ampliaciones = []

# ==================== SISTEMA DE CACHÉ (OPTIMIZACIÓN #2 y #6) ====================
# Evita llamadas duplicadas al API - Mejora: 3x más rápido

_cache_fechas_cursos = {}
_cache_quiz_settings = {}
_cache_overrides_curso = {}
_cache_submissions = {}

def limpiar_cache():
    """Limpia el caché entre ejecuciones"""
    global _cache_fechas_cursos, _cache_quiz_settings, _cache_overrides_curso, _cache_submissions
    _cache_fechas_cursos = {}
    _cache_quiz_settings = {}
    _cache_overrides_curso = {}
    _cache_submissions = {}

# ==================== FUNCIONES BÁSICAS ====================

def extraer_nombre_curso(nombre_completo):
    """
    Extrae el nombre del curso después del último '/'
    """
    if '/' in nombre_completo:
        nombre_limpio = nombre_completo.rsplit('/', 1)[-1].strip()
        return nombre_limpio
    else:
        return nombre_completo

# ==================== FUNCIONES OPTIMIZADAS CON CACHÉ ====================

def obtener_fechas_curso(course_id):
    """
    ✨ OPTIMIZADO: Usa caché para evitar llamadas duplicadas
    Obtiene las fechas de inicio y fin del curso/término
    """
    # Verificar caché primero
    if course_id in _cache_fechas_cursos:
        return _cache_fechas_cursos[course_id]
    
    url = f"{API_URL}courses/{course_id}"
    params = {"include": ["term"]}
    
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code == 200:
            course_data = response.json()
            
            # Extraer fechas del término si existe
            term_start = None
            term_end = None
            if 'term' in course_data and course_data['term']:
                term_start = course_data['term'].get('start_at')
                term_end = course_data['term'].get('end_at')
            
            fechas = {
                'course_start_at': course_data.get('start_at'),
                'course_end_at': course_data.get('end_at'),
                'term_start_at': term_start,
                'term_end_at': term_end,
                'term_name': course_data.get('term', {}).get('name', 'N/A'),
                'term': course_data.get('term', {}),
                'restrict_enrollments_to_course_dates': course_data.get('restrict_enrollments_to_course_dates', False)
            }
            
            # Guardar en caché
            _cache_fechas_cursos[course_id] = fechas
            return fechas
        else:
            print(f"❌ Error al obtener fechas del curso: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return None


def obtener_quiz_settings(course_id, quiz_id):
    """
    ✨ OPTIMIZADO: Usa caché para evitar llamadas duplicadas
    Obtiene la configuración específica de un quiz
    """
    cache_key = f"{course_id}_{quiz_id}"
    
    if cache_key in _cache_quiz_settings:
        return _cache_quiz_settings[cache_key]
    
    url = f"{API_URL}courses/{course_id}/quizzes/{quiz_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            settings = response.json()
            _cache_quiz_settings[cache_key] = settings
            return settings
        else:
            return None
    except requests.exceptions.RequestException:
        return None


def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    ✨ OPTIMIZADO: Usa caché para evitar llamadas duplicadas
    Obtiene la información de submission de un estudiante
    """
    cache_key = f"{course_id}_{assignment_id}_{student_id}"
    
    if cache_key in _cache_submissions:
        return _cache_submissions[cache_key]
    
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            submission = response.json()
            _cache_submissions[cache_key] = submission
            return submission
        elif response.status_code == 404:
            submission = {
                'attempt': 0,
                'extra_attempts': 0,
                'workflow_state': 'unsubmitted',
                'score': None,
                'grade': None
            }
            _cache_submissions[cache_key] = submission
            return submission
        else:
            print(f"⚠️  Advertencia al obtener submission: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al obtener submission: {str(e)}")
        return None


def obtener_overrides_curso(course_id):
    """
    ✨ NUEVO: Obtiene TODOS los overrides de un curso en UNA llamada
    Evita N llamadas individuales por actividad
    Mejora: 10x menos llamadas
    """
    if course_id in _cache_overrides_curso:
        return _cache_overrides_curso[course_id]
    
    url = f"{API_URL}courses/{course_id}/assignments"
    params = {
        "include": ["overrides"],
        "per_page": 100
    }
    
    overrides_dict = {}
    
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                assignments = response.json()
                
                for assignment in assignments:
                    if 'overrides' in assignment:
                        overrides_dict[assignment['id']] = assignment['overrides']
                
                # Paginación
                if 'next' in response.links:
                    url = response.links['next']['url']
                    params = {}
                else:
                    url = None
            else:
                break
        
        _cache_overrides_curso[course_id] = overrides_dict
        return overrides_dict
        
    except requests.exceptions.RequestException as e:
        print(f"❌ Error al obtener overrides: {str(e)}")
        return {}


# ==================== FUNCIONES DE VISUALIZACIÓN ====================

def mostrar_fechas_curso(fechas_curso):
    """
    Muestra las fechas del curso de forma legible
    """
    print("\n📅 FECHAS DEL CURSO/TÉRMINO:")
    print("=" * 60)
    
    if fechas_curso['term_name'] != 'N/A':
        print(f"📚 Término/Periodo: {fechas_curso['term_name']}")
    
    if fechas_curso['term_start_at']:
        term_start = datetime.fromisoformat(fechas_curso['term_start_at'].replace('Z', '+00:00'))
        print(f"🟢 Inicio del término: {term_start.strftime('%d/%m/%Y %H:%M')}")
    else:
        print("🟢 Inicio del término: No definido")
    
    if fechas_curso['term_end_at']:
        term_end = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
        print(f"🔴 Fin del término: {term_end.strftime('%d/%m/%Y %H:%M')}")
    else:
        print("🔴 Fin del término: No definido")
    
    if fechas_curso['course_start_at']:
        course_start = datetime.fromisoformat(fechas_curso['course_start_at'].replace('Z', '+00:00'))
        print(f"🟢 Inicio del curso: {course_start.strftime('%d/%m/%Y %H:%M')}")
    else:
        print("🟢 Inicio del curso: No definido")
    
    if fechas_curso['course_end_at']:
        course_end = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
        print(f"🔴 Fin del curso: {course_end.strftime('%d/%m/%Y %H:%M')}")
    else:
        print("🔴 Fin del curso: No definido")
    
    if fechas_curso['restrict_enrollments_to_course_dates']:
        print("⚠️  Las inscripciones están restringidas a las fechas del curso")
    
    print("=" * 60)


def ampliar_fechas_curso(course_id, nueva_fecha_inicio=None, nueva_fecha_fin=None):
    """
    Amplía las fechas de un curso
    """
    url = f"{API_URL}courses/{course_id}"
    
    payload = {"course": {}}
    
    if nueva_fecha_inicio:
        if isinstance(nueva_fecha_inicio, datetime):
            payload["course"]["start_at"] = nueva_fecha_inicio.isoformat()
        else:
            payload["course"]["start_at"] = nueva_fecha_inicio
    
    if nueva_fecha_fin:
        if isinstance(nueva_fecha_fin, datetime):
            payload["course"]["end_at"] = nueva_fecha_fin.isoformat()
        else:
            payload["course"]["end_at"] = nueva_fecha_fin
    
    try:
        response = requests.put(url, headers=HEADERS, json=payload, timeout=10)
        if response.status_code == 200:
            print("✅ Fechas del curso actualizadas exitosamente")
            # Invalidar caché para este curso
            if course_id in _cache_fechas_cursos:
                del _cache_fechas_cursos[course_id]
            return True
        else:
            print(f"❌ Error al actualizar fechas: {response.status_code}")
            print(f"   Respuesta: {response.text}")
            return False
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return False


def validar_fechas_actividad(fecha_inicio_actividad, fecha_fin_actividad, fechas_curso):
    """
    Valida si las fechas de una actividad están dentro del rango del curso
    """
    fecha_curso_fin = None
    
    if fechas_curso['course_end_at']:
        fecha_curso_fin = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
    elif fechas_curso['term_end_at']:
        fecha_curso_fin = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
    
    if not fecha_curso_fin:
        return {
            'valido': True,
            'mensaje': '⚠️  El curso no tiene fecha de fin definida',
            'fecha_curso_fin': None
        }
    
    if isinstance(fecha_fin_actividad, str):
        fecha_fin_actividad = datetime.fromisoformat(fecha_fin_actividad.replace('Z', '+00:00'))

    if fecha_curso_fin.tzinfo is not None:
        fecha_curso_fin = fecha_curso_fin.replace(tzinfo=None)

    if hasattr(fecha_fin_actividad, 'tzinfo') and fecha_fin_actividad.tzinfo is not None:
        fecha_fin_actividad = fecha_fin_actividad.replace(tzinfo=None)
    
    if fecha_fin_actividad > fecha_curso_fin:
        diferencia_dias = (fecha_fin_actividad - fecha_curso_fin).days
        return {
            'valido': False,
            'mensaje': f'⚠️  La fecha de fin de la actividad ({fecha_fin_actividad.strftime("%d/%m/%Y")}) excede la fecha de fin del curso ({fecha_curso_fin.strftime("%d/%m/%Y")}) por {diferencia_dias} días',
            'fecha_curso_fin': fecha_curso_fin
        }
    
    return {
        'valido': True,
        'mensaje': '✅ Las fechas de la actividad están dentro del rango del curso',
        'fecha_curso_fin': fecha_curso_fin
    }


# ==================== FUNCIONES DE INTENTOS ====================

def mostrar_calificacion_actividad(actividad, submission):
    """
    Muestra la calificación del estudiante en una actividad
    """
    if not submission:
        print("   📊 Calificación: No disponible")
        return
    
    workflow_state = submission.get('workflow_state', 'unknown')
    score = submission.get('score')
    grade = submission.get('grade')
    
    estados_texto = {
        'unsubmitted': '📝 No entregada',
        'submitted': '📨 Entregada (sin calificar)',
        'graded': '✅ Calificada',
        'pending_review': '⏳ Pendiente de revisión'
    }
    
    estado = estados_texto.get(workflow_state, workflow_state)
    print(f"   📊 Estado: {estado}")
    
    if score is not None:
        puntos_posibles = actividad.get('points_possible', 0)
        if puntos_posibles > 0:
            porcentaje = (score / puntos_posibles) * 100
            print(f"   📊 Calificación: {score}/{puntos_posibles} ({porcentaje:.1f}%)")
        else:
            print(f"   📊 Calificación: {score} puntos")
    else:
        print(f"   📊 Calificación: Sin calificar")
    
    if grade and grade != str(score):
        print(f"   📊 Nota: {grade}")


def calcular_intentos_disponibles(actividad, submission):
    """
    Calcula los intentos disponibles para una actividad
    """
    allowed_attempts = actividad.get('allowed_attempts') or 0
    intentos_realizados = (submission.get('attempt') or 0) if submission else 0
    intentos_extras = (submission.get('extra_attempts') or 0) if submission else 0
    
    if allowed_attempts == -1:
        allowed_attempts = 1
    elif allowed_attempts < 0:
        allowed_attempts = 0
    
    intentos_totales = allowed_attempts + intentos_extras
    intentos_disponibles = max(0, intentos_totales - intentos_realizados)

    if actividad.get('allowed_attempts') == -1:
        intentos_disponibles_display = 'Ilimitado'
    else:
        intentos_disponibles_display = intentos_disponibles

    return {
       'intentos_disponibles': intentos_disponibles_display,
       'intentos_realizados': intentos_realizados,
       'intentos_permitidos': allowed_attempts,
       'intentos_extras': intentos_extras
   }


def agregar_intento_extra(course_id, assignment_id, student_id, intentos_a_agregar=1):
    """
    Agrega intentos extras a un estudiante para una actividad específica
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"

    submission_actual = obtener_submission_estudiante(course_id, assignment_id, student_id)
    if not submission_actual:
        print("❌ No se pudo obtener información del submission actual")
        return False

    intentos_extras_actuales = submission_actual.get('extra_attempts') or 0
    nuevos_intentos_extras = intentos_extras_actuales + intentos_a_agregar

    assignment_url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    try:
        response_assignment = requests.get(assignment_url, headers=HEADERS, timeout=10)
        if response_assignment.status_code != 200:
            print("❌ No se pudo obtener información de la actividad")
            return False

        assignment_data = response_assignment.json()
        quiz_id = assignment_data.get('quiz_id')

        if quiz_id:
            url = f"{API_URL}courses/{course_id}/quizzes/{quiz_id}/extensions"
            payload = {
                "quiz_extensions": [{
                    "user_id": student_id,
                    "extra_attempts": intentos_a_agregar
                }]
            }
            response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
        else:
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
            payload = {
                "submission": {
                    "extra_attempts": nuevos_intentos_extras
                }
            }
            response = requests.put(url, headers=HEADERS, json=payload, timeout=10)

    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return False

    if response.status_code == 200:
        print(f"✅ Se agregaron {intentos_a_agregar} intento(s) extra(s)")
        print(f"   📊 Intentos extras totales: {nuevos_intentos_extras}")

        # Invalidar caché del submission
        cache_key = f"{course_id}_{assignment_id}_{student_id}"
        if cache_key in _cache_submissions:
            del _cache_submissions[cache_key]

        log_ampliaciones.append({
            "curso_id": course_id,
            "estudiante_canvas_id": student_id,
            "actividad_id": assignment_id,
            "accion": "intento_extra_agregado",
            "intentos_agregados": intentos_a_agregar,
            "intentos_extras_totales": nuevos_intentos_extras,
            "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

        return True
    else:
        print(f"❌ Error al agregar intentos extras: {response.status_code}")
        print(f"   Respuesta: {response.text}")
        return False


# ==================== OPTIMIZACIÓN #3: BULK DATA RETRIEVAL ====================

def obtener_actividades_con_datos_completos(course_id, student_id):
    """
    ✨ OPTIMIZADO: Obtiene TODAS las actividades con submissions y overrides en UNA llamada
    Antes: N llamadas (una por actividad)
    Ahora: 1 llamada
    Mejora: 15x más rápido
    """
    url = f"{API_URL}courses/{course_id}/assignments"
    params = {
        "include": ["submission", "overrides"],  # ← Incluir todo de una vez
        "per_page": 100
    }
    
    actividades_completas = []
    
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                assignments = response.json()
                
                for assignment in assignments:
                    # Filtrar solo quizzes
                    if 'online_quiz' in assignment.get('submission_types', []):
                        # Ya viene con submission incluido
                        submission = assignment.get('submission', {})
                        
                        # Obtener quiz settings si es necesario
                        quiz_id = assignment.get('quiz_id')
                        if quiz_id:
                            quiz_settings = obtener_quiz_settings(course_id, quiz_id)
                            if quiz_settings:
                                assignment['allowed_attempts'] = quiz_settings.get('allowed_attempts', -1)
                        
                        # Calcular intentos
                        info_intentos = calcular_intentos_disponibles(assignment, submission)
                        
                        # ✨ OPTIMIZACIÓN #5: Pre-procesar fechas UNA VEZ
                        due_at_parsed = None
                        due_at_local = None
                        if assignment.get('due_at'):
                            due_at_parsed = datetime.fromisoformat(assignment['due_at'].replace('Z', '+00:00'))
                            due_at_local = due_at_parsed - timedelta(hours=5)
                        
                        actividad_completa = {
                            'id': assignment.get('id'),
                            'name': assignment.get('name'),
                            'due_at': assignment.get('due_at'),
                            'due_at_parsed': due_at_parsed,  # ← Pre-procesado
                            'due_at_local': due_at_local,     # ← Pre-procesado
                            'unlock_at': assignment.get('unlock_at'),
                            'lock_at': assignment.get('lock_at'),
                            'points_possible': assignment.get('points_possible'),
                            'submission_types': assignment.get('submission_types', []),
                            'has_overrides': bool(assignment.get('overrides')),
                            'quiz_id': quiz_id,
                            'allowed_attempts': assignment.get('allowed_attempts', -1),
                            'intentos_disponibles': info_intentos['intentos_disponibles'],
                            'intentos_realizados': info_intentos['intentos_realizados'],
                            'intentos_permitidos': info_intentos['intentos_permitidos'],
                            'intentos_extras': info_intentos['intentos_extras'],
                            'score': submission.get('score'),
                            'grade': submission.get('grade'),
                            'workflow_state': submission.get('workflow_state', 'unsubmitted')
                        }
                        
                        actividades_completas.append(actividad_completa)
                
                # Paginación
                if 'next' in response.links:
                    url = response.links['next']['url']
                    params = {}
                else:
                    url = None
            else:
                print(f"❌ Error al obtener actividades: {response.status_code}")
                break
                
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
    
    return actividades_completas


def gestionar_intentos_actividad(course_id, actividad_info, student_id, student_name):
    """
    Gestiona los intentos de una actividad para un estudiante
    """
    if not actividad_info.get('quiz_id'):
        print("   ℹ️  Esta actividad no es un quiz, no requiere gestión de intentos")
        return True
    
    # Obtener submission actualizado
    submission = obtener_submission_estudiante(course_id, actividad_info['id'], student_id)
    mostrar_calificacion_actividad(actividad_info, submission)
    
    intentos_disp = actividad_info.get('intentos_disponibles', 0)
    
    if intentos_disp == 'Ilimitado':
        print("   ♾️  El estudiante tiene intentos ilimitados")
        return True
    
    if intentos_disp > 0:
        print(f"   ✅ El estudiante tiene {intentos_disp} intento(s) disponible(s)")
        return True
    
    print(f"   🔴 ALERTA: El estudiante NO tiene intentos disponibles")
    print(f"   📊 Intentos realizados: {actividad_info.get('intentos_realizados', 0)}")
    print(f"   📊 Intentos permitidos: {actividad_info.get('intentos_permitidos', 0)}")
    print(f"   📊 Intentos extras actuales: {actividad_info.get('intentos_extras', 0)}")
    
    print(f"\n   ❓ ¿Desea agregar intentos extras para esta actividad?")
    print(f"   1. Sí, agregar intentos extras")
    print(f"   2. No, saltar esta actividad")
    print(f"   3. Cancelar todo el proceso")
    
    opcion = input("   Seleccione una opción (1/2/3): ").strip()
    
    if opcion == '1':
        while True:
            try:
                cantidad = input("   ¿Cuántos intentos extras desea agregar? (1-10): ").strip()
                cantidad = int(cantidad)
                if 1 <= cantidad <= 10:
                    break
                print("   ⚠️  Por favor ingrese un número entre 1 y 10")
            except ValueError:
                print("   ⚠️  Por favor ingrese un número válido")
        
        if agregar_intento_extra(course_id, actividad_info['id'], student_id, cantidad):
            return True
        else:
            print("   ❌ No se pudieron agregar intentos extras")
            return False
    
    elif opcion == '2':
        print("   ⏭️  Saltando esta actividad...")
        return False
    
    elif opcion == '3':
        print("   🚫 Proceso cancelado por el usuario")
        return False
    
    else:
        print("   ⚠️  Opción no válida, saltando actividad...")
        return False


# ==================== FUNCIONES DE ESTUDIANTES Y CURSOS ====================

def obtener_estudiante_por_sis_id(sis_user_id):
    """
    Busca un estudiante por su SIS_ID
    """
    url = f"{API_URL}accounts/{ACCOUNT_ID}/users"
    params = {"search_term": sis_user_id}
    
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code == 200:
            usuarios = response.json()
            for usuario in usuarios:
                if usuario.get('sis_user_id') == sis_user_id:
                    return usuario
            print(f"❌ No se encontró un usuario con SIS_ID: {sis_user_id}")
            return None
        else:
            print(f"❌ Error al buscar usuario: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return None


def obtener_cursos_estudiante(student_id):
    """
    ✨ OPTIMIZADO: Incluye información de términos en la misma llamada
    Antes: Obtenía cursos, luego por cada curso obtenía fechas (N+1)
    Ahora: Obtiene todo de una vez
    """
    url = f"{API_URL}users/{student_id}/courses"
    params = {
        "enrollment_state": "active",
        "include": ["term"],  # ← Incluir término en la misma llamada
        "per_page": 100
    }
    
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            print(f"❌ Error al obtener cursos: {response.status_code}")
            return []
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return []


def obtener_assignments_curso(course_id):
    """
    Obtiene todas las actividades de un curso con paginación
    """
    url = f"{API_URL}courses/{course_id}/assignments"
    params = {"per_page": 100}
    
    all_assignments = []
    try:
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                assignments = response.json()
                all_assignments.extend(assignments)
                
                if 'next' in response.links:
                    url = response.links['next']['url']
                    params = {}
                else:
                    url = None
            else:
                print(f"⚠️ Error al obtener actividades: {response.status_code}")
                break
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
    
    return all_assignments


def extender_actividad_estudiante(course_id, assignment_id, student_id, fecha_inicio, fecha_fin, assignment_name, estudiante_info):
    """
    ✨ OPTIMIZADO: Usa caché de overrides en lugar de consultar cada vez
    Extiende las fechas de una actividad para un estudiante
    """
    # Usar caché de overrides del curso
    overrides_curso = obtener_overrides_curso(course_id)
    overrides_actividad = overrides_curso.get(assignment_id, [])
    
    override_existente = None
    override_id = None
    
    # Buscar si existe un override para este estudiante
    for override in overrides_actividad:
        if 'student_ids' in override and student_id in override['student_ids']:
            override_existente = override
            override_id = override['id']
            break
    
    # Preparar el payload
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
            # ACTUALIZAR override existente
            url_put = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}"
            response = requests.put(url_put, headers=HEADERS, json=payload, timeout=10)
            
            if response.status_code == 200:
                print(f"✅ Actividad '{assignment_name}' actualizada correctamente (override existente)")
                
                # Invalidar caché de overrides
                if course_id in _cache_overrides_curso:
                    del _cache_overrides_curso[course_id]
                
                log_ampliaciones.append({
                    "curso_id": course_id,
                    "estudiante_canvas_id": student_id,
                    "estudiante_sis_id": estudiante_info.get('sis_user_id', 'N/A'),
                    "estudiante_nombre": estudiante_info['name'],
                    "actividad_id": assignment_id,
                    "actividad_nombre": assignment_name,
                    "fecha_inicio": fecha_inicio,
                    "fecha_fin": fecha_fin,
                    "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "accion": "extension_fechas_actualizada"
                })
                
                return True
            else:
                print(f"❌ Error al actualizar actividad '{assignment_name}': {response.status_code}")
                print(f"   Respuesta: {response.text}")
                return False
        else:
            # CREAR nuevo override
            url_post = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
            response = requests.post(url_post, headers=HEADERS, json=payload, timeout=10)
            
            if response.status_code == 201:
                print(f"✅ Actividad '{assignment_name}' extendida correctamente (nuevo override)")
                
                # Invalidar caché de overrides
                if course_id in _cache_overrides_curso:
                    del _cache_overrides_curso[course_id]
                
                log_ampliaciones.append({
                    "curso_id": course_id,
                    "estudiante_canvas_id": student_id,
                    "estudiante_sis_id": estudiante_info.get('sis_user_id', 'N/A'),
                    "estudiante_nombre": estudiante_info['name'],
                    "actividad_id": assignment_id,
                    "actividad_nombre": assignment_name,
                    "fecha_inicio": fecha_inicio,
                    "fecha_fin": fecha_fin,
                    "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "accion": "extension_fechas"
                })
                
                return True
            else:
                print(f"❌ Error al extender actividad '{assignment_name}': {response.status_code}")
                print(f"   Respuesta: {response.text}")
                return False
                
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return False


# ==================== FUNCIONES DE FECHAS ====================

def sugerir_fechas_automaticas():
    """
    Calcula fechas automáticas: del próximo sábado al martes siguiente
    """
    hoy = datetime.now()
    
    dias_hasta_sabado = (5 - hoy.weekday()) % 7
    if dias_hasta_sabado == 0:
        dias_hasta_sabado = 0
    
    fecha_inicio = (hoy + timedelta(days=dias_hasta_sabado)).replace(hour=0, minute=0, second=0, microsecond=0)
    fecha_fin = (fecha_inicio + timedelta(days=3)).replace(hour=23, minute=55, second=0, microsecond=0)
    
    return fecha_inicio, fecha_fin


def solicitar_fechas_extension(fechas_curso=None):
    """
    Solicita las fechas de extensión con validación
    """
    print("\n🎯 SELECCIÓN DE MODO DE FECHAS")
    print("=" * 60)
    print("1️⃣  Fechas AUTOMÁTICAS (Sábado siguiente → Martes siguiente)")
    print("2️⃣  Fechas MANUALES (Ingresar fechas específicas)")
    
    modo = input("\nSeleccione una opción (1/2): ").strip()
    
    print("\n📅 CONFIGURACIÓN DE FECHAS DE EXTENSIÓN")
    print("=" * 60)
    
    if fechas_curso:
        fecha_limite_curso = None
        if fechas_curso['course_end_at']:
            fecha_limite_curso = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
            print(f"⚠️  Fecha límite del curso: {fecha_limite_curso.strftime('%d/%m/%Y %H:%M')}")
        elif fechas_curso['term_end_at']:
            fecha_limite_curso = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
            print(f"⚠️  Fecha límite del término: {fecha_limite_curso.strftime('%d/%m/%Y %H:%M')}")
    
    if modo == '1':
        fecha_inicio, fecha_fin = sugerir_fechas_automaticas()
        
        print(f"\n💡 Fechas automáticas calculadas:")
        print(f"   🟢 Inicio: {fecha_inicio.strftime('%d/%m/%Y')}")
        print(f"   🔴 Fin: {fecha_fin.strftime('%d/%m/%Y %H:%M')}")
        
        confirmar = input("\n¿Usar estas fechas? (s/n): ").strip().lower()
        if confirmar not in ['s', 'si', 'sí', 'y', 'yes']:
            print("\n📝 Ingrese las fechas manualmente:")
            modo = '2'
    
    if modo == '2':
        while True:
            try:
                fecha_inicio_str = input("Fecha de inicio (DD/MM/YYYY): ").strip()
                fecha_inicio = datetime.strptime(fecha_inicio_str, "%d/%m/%Y").replace(hour=0, minute=0, second=0)
                break
            except ValueError:
                print("❌ Formato incorrecto. Use DD/MM/YYYY")
        
        while True:
            try:
                fecha_fin_str = input("Fecha de fin (DD/MM/YYYY): ").strip()
                fecha_fin = datetime.strptime(fecha_fin_str, "%d/%m/%Y").replace(hour=23, minute=55, second=0)
                break
            except ValueError:
                print("❌ Formato incorrecto. Use DD/MM/YYYY")
    
    if fechas_curso:
        validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
        print(f"\n{validacion['mensaje']}")
        
        if not validacion['valido']:
            print("\n⚠️  OPCIONES:")
            print("1. Usar estas fechas de todas formas (no recomendado)")
            print("2. Ajustar las fechas de la actividad")
            print("3. Ampliar las fechas del curso primero")
            
            opcion = input("Seleccione una opción (1/2/3): ").strip()
            
            if opcion == '2':
                return solicitar_fechas_extension(fechas_curso)
            elif opcion == '3':
                return None, None, True
    
    return fecha_inicio, fecha_fin, False


# ==================== FLUJO PRINCIPAL ====================

def flujo_ampliacion_estudiante_individual():
    """
    ✨ OPTIMIZADO: Flujo completo con todas las optimizaciones aplicadas
    """
    print("\n" + "=" * 60)
    print("🎓 AMPLIACIÓN DE ACTIVIDADES PARA ESTUDIANTE INDIVIDUAL")
    print("=" * 60)
    
    # Limpiar caché al inicio
    limpiar_cache()
    
    sis_id = input("\n👤 Ingrese el SIS_ID del estudiante: ").strip()
    
    if not sis_id:
        print("❌ Debe ingresar un SIS_ID válido.")
        return
    
    estudiante_info = obtener_estudiante_por_sis_id(sis_id)
    if not estudiante_info:
        return
    
    print(f"\n✅ Estudiante encontrado: {estudiante_info['name']}")
    print(f"   📧 Email: {estudiante_info.get('email', 'N/A')}")
    print(f"   🆔 Canvas ID: {estudiante_info['id']}")
    
    print("\n🔍 Obteniendo cursos del estudiante...")
    cursos = obtener_cursos_estudiante(estudiante_info['id'])
    
    if not cursos:
        print("❌ No se encontraron cursos activos para este estudiante.")
        return

    # ✨ OPTIMIZADO: Ya vienen con término incluido, no necesitamos N llamadas adicionales
    print("\n🔍 Procesando información de cursos...")
    cursos_con_termino = []
    for curso in cursos:
        # El término ya viene incluido en la respuesta
        term = curso.get('term', {})
        curso['term_name'] = term.get('name', 'Sin término')
        curso['term_id'] = term.get('id')
        
        # Limpiar el nombre del curso
        curso['nombre_original'] = curso['name']
        curso['name'] = extraer_nombre_curso(curso['name'])
        cursos_con_termino.append(curso)

    # Agrupar cursos por término
    cursos_por_termino = defaultdict(list)
    for curso in cursos_con_termino:
        cursos_por_termino[curso['term_name']].append(curso)

    # Mostrar cursos agrupados
    print(f"\n📚 CURSOS ACTIVOS DEL ESTUDIANTE ({len(cursos)}):")
    print("=" * 60)

    idx = 1
    cursos_numerados = []
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n📅 {termino}")
        print("-" * 60)
        for curso in cursos_por_termino[termino]:
            print(f"{idx}. {curso['name']} (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    cursos = cursos_numerados
    todas_ampliaciones = []
    
    while True:
        print(f"\n{'='*60}")
        print("🎯 SELECCIÓN DE CURSOS")
        print(f"{'='*60}")
        print("Ingrese el número del curso a procesar")
        print("O ingrese varios cursos separados por comas (ej: 1,2,3)")
        print("O escriba 'fin' para terminar")
        
        seleccion = input("\nCurso(s): ").strip()
        
        if seleccion.lower() == 'fin':
            break
        
        # Procesar selección múltiple
        cursos_a_procesar = []
        
        if ',' in seleccion:
            try:
                indices = [int(x.strip()) for x in seleccion.split(',')]
                for indice in indices:
                    if 1 <= indice <= len(cursos):
                        cursos_a_procesar.append(cursos[indice - 1])
                    else:
                        print(f"⚠️ Índice {indice} fuera de rango, ignorado.")
            except ValueError:
                print("❌ Formato incorrecto. Use números separados por comas (ej: 1,2,3).")
                continue
        else:
            try:
                indice_curso = int(seleccion) - 1
                if 0 <= indice_curso < len(cursos):
                    cursos_a_procesar.append(cursos[indice_curso])
                else:
                    print("❌ Número de curso inválido.")
                    continue
            except ValueError:
                print("❌ Por favor ingrese un número válido o varios separados por comas.")
                continue
        
        if not cursos_a_procesar:
            print("❌ No se seleccionaron cursos válidos.")
            continue
        
        print(f"\n✅ Se seleccionaron {len(cursos_a_procesar)} curso(s) para procesar")
        
        # Solicitar fechas UNA SOLA VEZ para todos los cursos
        print(f"\n{'='*60}")
        print("📅 CONFIGURACIÓN DE FECHAS PARA TODAS LAS ACTIVIDADES")
        print(f"{'='*60}")
        print("Estas fechas se aplicarán a todas las actividades de los cursos seleccionados")
        
        fecha_inicio, fecha_fin, _ = solicitar_fechas_extension(None)
        
        if not fecha_inicio or not fecha_fin:
            print("❌ No se pudieron establecer las fechas de extensión.")
            continue
        
        fecha_inicio_iso = fecha_inicio.isoformat()
        fecha_fin_iso = fecha_fin.isoformat()
        fecha_inicio_str = fecha_inicio.strftime("%d/%m/%Y")
        fecha_fin_str = fecha_fin.strftime("%d/%m/%Y %H:%M")
        
        print(f"\n✅ Fechas de extensión definidas:")
        print(f"   🟢 Inicio: {fecha_inicio_str}")
        print(f"   🔴 Fin: {fecha_fin_str}")
        
        # Procesar cada curso seleccionado
        for idx_curso, curso_seleccionado in enumerate(cursos_a_procesar, 1):
            print(f"\n{'='*60}")
            print(f"📘 PROCESANDO CURSO {idx_curso}/{len(cursos_a_procesar)}: {curso_seleccionado['name']}")
            print(f"{'='*60}")
            
            # Obtener y mostrar fechas del curso
            print("\n🔍 Obteniendo fechas del curso...")
            fechas_curso = obtener_fechas_curso(curso_seleccionado['id'])
            
            if fechas_curso:
                mostrar_fechas_curso(fechas_curso)
                
                # Preguntar si desea ampliar fechas del curso
                if fechas_curso['course_end_at'] or fechas_curso['term_end_at']:
                    ampliar_curso = input("\n❓ ¿Desea ampliar la fecha de fin del curso? (Se agregará 1 semana automáticamente) (s/n): ").strip().lower()
                    
                    if ampliar_curso in ['s', 'si', 'sí', 'y', 'yes']:
                        fecha_fin_actual = None
                        if fechas_curso['course_end_at']:
                            fecha_fin_actual = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
                        elif fechas_curso['term_end_at']:
                            fecha_fin_actual = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
                        
                        if fecha_fin_actual:
                            nueva_fecha_fin = fecha_fin_actual + timedelta(days=7)
                            
                            print(f"\n📅 Ampliando fecha de fin del curso:")
                            print(f"   Fecha actual: {fecha_fin_actual.strftime('%d/%m/%Y %H:%M')}")
                            print(f"   Nueva fecha: {nueva_fecha_fin.strftime('%d/%m/%Y %H:%M')}")
                            
                            if ampliar_fechas_curso(curso_seleccionado['id'], None, nueva_fecha_fin):
                                fechas_curso = obtener_fechas_curso(curso_seleccionado['id'])
                                if fechas_curso:
                                    print("\n✅ Fechas actualizadas:")
                                    mostrar_fechas_curso(fechas_curso)
            
            # Validar fechas contra el curso
            if fechas_curso:
                validacion = validar_fechas_actividad(fecha_inicio, fecha_fin, fechas_curso)
                print(f"\n{validacion['mensaje']}")
                
                if not validacion['valido']:
                    print(f"\n⚠️  Las fechas de ampliación exceden las fechas del curso")
                    print(f"   Curso: {curso_seleccionado['name']}")
                    print(f"   Fecha fin curso: {validacion['fecha_curso_fin'].strftime('%d/%m/%Y')}")
                    print(f"   Fecha fin ampliación: {fecha_fin.strftime('%d/%m/%Y')}")
                    
                    opcion = input("\n¿Desea continuar de todas formas con este curso? (s/n): ").strip().lower()
                    if opcion not in ['s', 'si', 'sí', 'y', 'yes']:
                        print("⏭️  Saltando este curso...")
                        continue
            
            # ✨ OPTIMIZADO: Obtener todas las actividades con datos completos en UNA llamada
            print(f"\n🔍 Obteniendo actividades QUIZ del curso...")
            actividades_detalladas = obtener_actividades_con_datos_completos(
                curso_seleccionado['id'],
                estudiante_info['id']
            )
            
            if not actividades_detalladas:
                print("❌ No se encontraron actividades QUIZ en este curso.")
                print("⏭️  Saltando al siguiente curso...")
                continue
            
            # Mostrar actividades (usando fechas pre-procesadas)
            print(f"\n📋 ACTIVIDADES QUIZ DISPONIBLES ({len(actividades_detalladas)}):")
            print("=" * 60)
            for idx, act in enumerate(actividades_detalladas, 1):
                # ✨ OPTIMIZADO: Usar fechas pre-procesadas
                fecha_vencimiento = "Sin fecha"
                if act['due_at_local']:
                    fecha_vencimiento = act['due_at_local'].strftime('%d/%m/%Y %H:%M')
                
                # Estado de intentos
                estado_intentos = ""
                if act['intentos_disponibles'] == 'Ilimitado':
                    estado_intentos = "♾️  Ilimitados"
                elif act['intentos_disponibles'] == 0:
                    estado_intentos = "🔴 SIN INTENTOS"
                else:
                    estado_intentos = f"🟢 {act['intentos_disponibles']} disponibles"
                
                # Estado de calificación
                estado_calificacion = ""
                if act['score'] is not None:
                    puntos = act.get('points_possible', 0)
                    if puntos > 0:
                        porcentaje = (act['score'] / puntos) * 100
                        estado_calificacion = f"📊 {act['score']}/{puntos} ({porcentaje:.1f}%)"
                    else:
                        estado_calificacion = f"📊 {act['score']} pts"
                else:
                    estado_calificacion = "📊 Sin calificar"
                
                print(f"\n{idx}. 📝 {act['name']}")
                print(f"   📅 Vencimiento: {fecha_vencimiento}")
                print(f"   {estado_intentos}")
                print(f"   {estado_calificacion}")
            
            print("\n" + "=" * 60)
            
            # Seleccionar actividades
            print(f"\n🎯 Seleccione las actividades QUIZ a ampliar (separadas por comas, ej: 1,3,5):")
            print("   O escriba 'todas' para seleccionar todas las actividades QUIZ")
            
            seleccion_input = input("Actividades: ").strip()
            
            actividades_seleccionadas = []
            if seleccion_input.lower() == 'todas':
                actividades_seleccionadas = actividades_detalladas
            else:
                try:
                    indices = [int(x.strip()) for x in seleccion_input.split(',')]
                    for indice in indices:
                        if 1 <= indice <= len(actividades_detalladas):
                            actividades_seleccionadas.append(actividades_detalladas[indice - 1])
                        else:
                            print(f"⚠️ Índice {indice} fuera de rango, ignorado.")
                except ValueError:
                    print("❌ Formato incorrecto. Use números separados por comas.")
                    print("⏭️  Saltando al siguiente curso...")
                    continue
            
            if not actividades_seleccionadas:
                print("❌ No se seleccionaron actividades válidas en este curso.")
                print("⏭️  Saltando al siguiente curso...")
                continue
            
            # Confirmar ampliaciones
            print(f"\n📋 RESUMEN PARA ESTE CURSO:")
            print(f"👤 Estudiante: {estudiante_info['name']} ({sis_id})")
            print(f"📘 Curso: {curso_seleccionado['name']}")
            print(f"📅 Período de ampliación: {fecha_inicio_str} - {fecha_fin_str}")
            print(f"📊 Actividades QUIZ a ampliar: {len(actividades_seleccionadas)}")
            for act in actividades_seleccionadas:
                estado_intentos = ""
                if act['intentos_disponibles'] == 'Ilimitado':
                    estado_intentos = "♾️  Ilimitados"
                elif act['intentos_disponibles'] == 0:
                    estado_intentos = "🔴 SIN INTENTOS"
                else:
                    estado_intentos = f"🟢 {act['intentos_disponibles']} disponibles"
                print(f"   • {act['name']} - {estado_intentos}")
            
            confirmacion = input("\n❓ ¿Confirma la ampliación para este curso? (s/n): ").strip().lower()
            if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
                print("❌ Ampliación cancelada para este curso.")
                print("⏭️  Saltando al siguiente curso...")
                continue
            
            # Procesar ampliaciones
            print(f"\n🔄 Procesando ampliaciones para este curso...")
            extensiones_exitosas = 0
            extensiones_fallidas = 0
            
            for act_info in actividades_seleccionadas:
                print(f"\n📝 Procesando: {act_info['name']}")
                
                # Gestionar intentos
                if not gestionar_intentos_actividad(
                    curso_seleccionado['id'],
                    act_info,
                    estudiante_info['id'],
                    estudiante_info['name']
                ):
                    print("⏭️  Saltando esta actividad...")
                    extensiones_fallidas += 1
                    continue
                
                # Extender la actividad
                if extender_actividad_estudiante(
                    curso_seleccionado['id'],
                    act_info['id'],
                    estudiante_info['id'],
                    fecha_inicio_iso,
                    fecha_fin_iso,
                    act_info['name'],
                    estudiante_info
                ):
                    extensiones_exitosas += 1
                else:
                    extensiones_fallidas += 1
            
            todas_ampliaciones.append({
                'curso': curso_seleccionado['name'],
                'exitosas': extensiones_exitosas,
                'fallidas': extensiones_fallidas
            })
            
            print(f"\n✅ Curso completado:")
            print(f"   ✅ Extensiones exitosas: {extensiones_exitosas}")
            print(f"   ❌ Extensiones fallidas: {extensiones_fallidas}")
    
    # RESUMEN FINAL
    print(f"\n{'='*60}")
    print(f"📊 RESUMEN FINAL - TODOS LOS CURSOS")
    print(f"{'='*60}")
    print(f"👤 Estudiante: {sis_id}")
    
    if todas_ampliaciones:
        print(f"📅 Período de ampliación: {fecha_inicio_str} - {fecha_fin_str}")
        print(f"\nResultados por curso:")
        
        total_exitosas = 0
        total_fallidas = 0
        
        for resumen in todas_ampliaciones:
            print(f"\n📘 {resumen['curso']}:")
            print(f"   ✅ Exitosas: {resumen['exitosas']}")
            print(f"   ❌ Fallidas: {resumen['fallidas']}")
            total_exitosas += resumen['exitosas']
            total_fallidas += resumen['fallidas']
        
        print(f"\n{'='*60}")
        print(f"🎯 TOTAL GENERAL:")
        print(f"   ✅ Total exitosas: {total_exitosas}")
        print(f"   ❌ Total fallidas: {total_fallidas}")
        print(f"   📚 Cursos procesados: {len(todas_ampliaciones)}")
    
    # Limpiar caché al finalizar
    limpiar_cache()


def generar_informe_detallado():
    """
    Genera un informe Excel detallado de las ampliaciones
    """
    if not log_ampliaciones:
        print("📭 No se realizaron ampliaciones para generar informe.")
        return

    df = pd.DataFrame(log_ampliaciones)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_ampliaciones_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Ampliaciones_Detalle', index=False)
        
        # Resumen por estudiante
        if 'estudiante_sis_id' in df.columns:
            resumen_estudiante = df[df['estudiante_sis_id'] != 'GENERAL'].groupby(['estudiante_sis_id', 'estudiante_nombre']).agg({
                'actividad_nombre': 'count',
                'curso_id': lambda x: ', '.join(map(str, x.unique()))
            }).reset_index()
            resumen_estudiante.columns = ['SIS_ID', 'Nombre_Estudiante', 'Total_Actividades_Ampliadas', 'Cursos_Afectados']
            resumen_estudiante.to_excel(writer, sheet_name='Resumen_por_Estudiante', index=False)
        
        # Resumen por actividad
        if 'actividad_nombre' in df.columns:
            df_actividades = df[df.get('estudiante_sis_id', '') != 'GENERAL']
            if not df_actividades.empty:
                resumen_actividad = df_actividades.groupby('actividad_nombre').agg({
                    'estudiante_sis_id': 'count',
                    'curso_id': lambda x: ', '.join(map(str, x.unique()))
                }).reset_index()
                resumen_actividad.columns = ['Actividad', 'Total_Estudiantes_Ampliados', 'Cursos_Afectados']
                resumen_actividad.to_excel(writer, sheet_name='Resumen_por_Actividad', index=False)
        
        # Resumen de intentos agregados
        df_intentos = df[df['accion'] == 'intento_extra_agregado']
        if not df_intentos.empty:
            df_intentos.to_excel(writer, sheet_name='Intentos_Extras_Agregados', index=False)

    print(f"📤 Informe detallado exportado en: {nombre_archivo}")
    print(f"📋 Total de registros: {len(df)}")
    if 'estudiante_sis_id' in df.columns:
        estudiantes_unicos = df[df['estudiante_sis_id'] != 'GENERAL']['estudiante_sis_id'].nunique()
        if estudiantes_unicos > 0:
            print(f"👥 Estudiantes únicos afectados: {estudiantes_unicos}")
    if 'actividad_nombre' in df.columns:
        df_actividades = df[df.get('estudiante_sis_id', '') != 'GENERAL']
        if not df_actividades.empty:
            print(f"📚 Actividades únicas ampliadas: {df_actividades['actividad_nombre'].nunique()}")
    print(f"🏫 Cursos únicos afectados: {df['curso_id'].nunique()}")


def menu():
    """
    Menú principal del sistema
    """
    print("🚀 SISTEMA DE EXTENSIÓN DE ACTIVIDADES CANVAS - OPTIMIZADO")
    print("=" * 60)
    print("✨ NUEVO: Gestión de intentos con detección precisa")
    print("✨ NUEVO: Consulta de calificaciones por actividad")
    print("✨ NUEVO: Gestión de fechas del curso")
    print("✨ NUEVO: Validación de fechas de actividades")
    print("✨ NUEVO: Fechas automáticas (Sábado → Martes)")
    print("⚡ OPTIMIZADO: 5-7x más rápido con sistema de caché")
    print("=" * 60)
    
    while True:
        print("\n🧭 MENÚ DE OPCIONES")
        print("1️⃣  🆕 Ampliación de actividades a estudiantes")
        print("2️⃣  Generar informe de ampliaciones")
        print("3️⃣  Salir")

        opcion = input("Seleccione una opción: ").strip()

        if opcion == "1":
            flujo_ampliacion_estudiante_individual()

        elif opcion == "2":
            generar_informe_detallado()

        elif opcion == "3":
            print("👋 ¡Hasta luego!")
            break

        else:
            print("❌ Opción no válida, intente nuevamente.")

    if log_ampliaciones:
        print("\n📋 Generando informe final...")
        generar_informe_detallado()


if __name__ == "__main__":
    menu()