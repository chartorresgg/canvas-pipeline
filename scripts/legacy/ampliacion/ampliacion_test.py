import requests
import os
import pandas as pd
from datetime import datetime, timedelta
from collections import defaultdict

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.test.instructure.com/api/v1/'
ACCOUNT_ID = "1"

HEADERS = {
    "Authorization": f"Bearer {Access_Token}",
    "User-Agent": "Ampliacion de Actividades/1.0.0"
}

log_ampliaciones = []

# ==================== NUEVAS FUNCIONALIDADES ====================

def extraer_nombre_curso(nombre_completo):
    """
    Extrae el nombre del curso después del último '/'
    Ejemplo: "SEGUNDO BLOQUE-TEORICO - VIRTUAL/PUBLICIDAD 1-[GRUPO B01]"
    Retorna: "PUBLICIDAD 1-[GRUPO B01]"
    """
    if '/' in nombre_completo:
        # Buscar el último '/' y extraer todo lo que está después
        nombre_limpio = nombre_completo.rsplit('/', 1)[-1].strip()
        return nombre_limpio
    else:
        # Si no hay '/', retornar el nombre completo
        return nombre_completo

def obtener_fechas_curso(course_id):
    """
    Obtiene las fechas de inicio y fin del curso/término
    
    Args:
        course_id: ID del curso
        
    Returns:
        dict: Información de fechas del curso incluyendo:
            - start_at: Fecha de inicio del curso
            - end_at: Fecha de fin del curso
            - term: Información del término (periodo académico)
    """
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
            
            return {
                'course_start_at': course_data.get('start_at'),
                'course_end_at': course_data.get('end_at'),
                'term_start_at': term_start,
                'term_end_at': term_end,
                'term_name': course_data.get('term', {}).get('name', 'N/A'),
                'term': course_data.get('term', {}),  # Agregar el término completo
                'restrict_enrollments_to_course_dates': course_data.get('restrict_enrollments_to_course_dates', False)
            }
        else:
            print(f"❌ Error al obtener fechas del curso: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return None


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
    
    Args:
        course_id: ID del curso
        nueva_fecha_inicio: Nueva fecha de inicio (datetime o ISO string)
        nueva_fecha_fin: Nueva fecha de fin (datetime o ISO string)
        
    Returns:
        bool: True si fue exitoso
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
    
    Returns:
        dict: {
            'valido': bool,
            'mensaje': str,
            'fecha_curso_fin': datetime
        }
    """
    # Usar la fecha de fin del curso o del término (la que esté disponible)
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
    
    # Convertir fecha de fin de actividad a datetime si es string
    if isinstance(fecha_fin_actividad, str):
        fecha_fin_actividad = datetime.fromisoformat(fecha_fin_actividad.replace('Z', '+00:00'))

    # Asegurarse de que ambas fechas sean offset-naive para comparación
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


# ==================== NUEVA FUNCIONALIDAD: GESTIÓN DE INTENTOS ====================

def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    Obtiene la información de submission de un estudiante para una actividad específica
    INCLUYE INFORMACIÓN DE CALIFICACIÓN
    
    Returns:
        dict: Información del submission incluyendo score y grade
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            return response.json()
        elif response.status_code == 404:
            # El estudiante no ha iniciado la actividad
            return {
                'attempt': 0,
                'extra_attempts': 0,
                'workflow_state': 'unsubmitted',
                'score': None,
                'grade': None
            }
        else:
            print(f"⚠️  Advertencia al obtener submission: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al obtener submission: {str(e)}")
        return None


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
    
    # Estados de workflow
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
    allowed_attempts = actividad.get('allowed_attempts') or 0
    intentos_realizados = (submission.get('attempt') or 0) if submission else 0
    intentos_extras = (submission.get('extra_attempts') or 0) if submission else 0
    
    if allowed_attempts == -1:
        allowed_attempts = 1
    elif allowed_attempts < 0:
        allowed_attempts = 0
    
    intentos_totales = allowed_attempts + intentos_extras
    intentos_disponibles = max(0, intentos_totales - intentos_realizados)

    # Manejar intentos ilimitados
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


def obtener_quiz_settings(course_id, quiz_id):
    """
    Obtiene la configuración específica de un quiz para verificar allowed_attempts
    Esta función complementa la verificación cuando allowed_attempts parece incorrecto
    
    Returns:
        dict: Configuración del quiz o None si hay error
    """
    url = f"{API_URL}courses/{course_id}/quizzes/{quiz_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            return None
    except requests.exceptions.RequestException:
        return None


def agregar_intento_extra(course_id, assignment_id, student_id, intentos_a_agregar=1):
    """
    Agrega intentos extras a un estudiante para una actividad específica.

    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        student_id: ID del estudiante
        intentos_a_agregar: Número de intentos a agregar (default: 1)

    Returns:
        bool: True si fue exitoso, False en caso contrario
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"

    # Primero obtener los intentos extras actuales
    submission_actual = obtener_submission_estudiante(course_id, assignment_id, student_id)
    if not submission_actual:
        print("❌ No se pudo obtener información del submission actual")
        return False

    intentos_extras_actuales = submission_actual.get('extra_attempts') or 0
    nuevos_intentos_extras = intentos_extras_actuales + intentos_a_agregar

    # Obtener información de la actividad para verificar si es quiz
    assignment_url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    try:
        response_assignment = requests.get(assignment_url, headers=HEADERS, timeout=10)
        if response_assignment.status_code != 200:
            print("❌ No se pudo obtener información de la actividad")
            return False

        assignment_data = response_assignment.json()
        quiz_id = assignment_data.get('quiz_id')

        # Si es un quiz, usar el endpoint de quizzes
        if quiz_id:
            url = f"{API_URL}courses/{course_id}/quizzes/{quiz_id}/extensions"
            payload = {
                "quiz_extensions": [{
                    "user_id": student_id,
                    "extra_attempts": intentos_a_agregar  # Incremento, no valor absoluto
                }]
            }
            response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
        else:
            # Para otros tipos de actividades (no quiz)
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

        # Registrar en el log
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


# ==================== NUEVAS FUNCIONES PARA GESTIONAR OVERRIDES ====================

def obtener_overrides_actividad(course_id, assignment_id):
    """
    Obtiene todos los overrides (ampliaciones) de una actividad
    
    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        
    Returns:
        list: Lista de overrides existentes
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            print(f"⚠️  Advertencia al obtener overrides: {response.status_code}")
            return []
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al obtener overrides: {str(e)}")
        return []


def buscar_override_estudiante(course_id, assignment_id, student_id):
    """
    Busca si existe un override para un estudiante específico en una actividad
    
    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        student_id: ID del estudiante
        
    Returns:
        dict: Override encontrado o None si no existe
    """
    overrides = obtener_overrides_actividad(course_id, assignment_id)
    
    for override in overrides:
        # Los overrides pueden tener 'student_ids' (lista) o ser para grupos/secciones
        student_ids = override.get('student_ids', [])
        if student_id in student_ids:
            return override
    
    return None


def eliminar_override(course_id, assignment_id, override_id):
    """
    Elimina un override específico
    
    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        override_id: ID del override a eliminar
        
    Returns:
        bool: True si fue exitoso
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}"
    
    try:
        response = requests.delete(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            print("   🗑️  Override anterior eliminado exitosamente")
            return True
        else:
            print(f"   ⚠️  Error al eliminar override: {response.status_code}")
            print(f"   Respuesta: {response.text}")
            return False
    except requests.exceptions.RequestException as e:
        print(f"   ❌ Error de conexión al eliminar override: {str(e)}")
        return False


def actualizar_override(course_id, assignment_id, override_id, fecha_inicio, fecha_fin, student_name):
    """
    Actualiza un override existente con nuevas fechas
    
    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        override_id: ID del override a actualizar
        fecha_inicio: Nueva fecha de inicio
        fecha_fin: Nueva fecha de fin
        student_name: Nombre del estudiante (para el título)
        
    Returns:
        bool: True si fue exitoso
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}"
    
    payload = {
        "assignment_override": {
            "title": f"Extension para {student_name}",
            "due_at": fecha_fin,
            "unlock_at": fecha_inicio,
            "lock_at": fecha_fin
        }
    }
    
    try:
        response = requests.put(url, headers=HEADERS, json=payload, timeout=10)
        if response.status_code == 200:
            print("   🔄 Override actualizado exitosamente")
            return True
        else:
            print(f"   ❌ Error al actualizar override: {response.status_code}")
            print(f"   Respuesta: {response.text}")
            return False
    except requests.exceptions.RequestException as e:
        print(f"   ❌ Error de conexión al actualizar override: {str(e)}")
        return False


def obtener_actividad_detallada_con_intentos(course_id, assignment_id, student_id):
    """
    Obtiene información completa de una actividad incluyendo intentos del estudiante
    Y CALIFICACIÓN
    
    Returns:
        dict: Información completa de la actividad con intentos y calificación
    """
    # Obtener información de la actividad
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    params = {"include": ["overrides"]}
    
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code != 200:
            return None
        
        assignment = response.json()
        
        # Obtener información del submission (incluye calificación)
        submission = obtener_submission_estudiante(course_id, assignment_id, student_id)
        
        # NUEVA LÓGICA: Verificar si es un quiz y obtener sus settings directamente
        quiz_id = assignment.get('quiz_id')
        if quiz_id:
            quiz_settings = obtener_quiz_settings(course_id, quiz_id)
            if quiz_settings:
                # Usar allowed_attempts del quiz directamente
                assignment['allowed_attempts'] = quiz_settings.get('allowed_attempts', -1)
        
        # Calcular información de intentos
        info_intentos = calcular_intentos_disponibles(assignment, submission)
        
        # Combinar toda la información
        actividad_completa = {
            'id': assignment.get('id'),
            'name': assignment.get('name'),
            'due_at': assignment.get('due_at'),
            'unlock_at': assignment.get('unlock_at'),
            'lock_at': assignment.get('lock_at'),
            'points_possible': assignment.get('points_possible'),
            'submission_types': assignment.get('submission_types', []),
            'has_overrides': bool(assignment.get('overrides')),
            'quiz_id': quiz_id,
            'allowed_attempts': assignment.get('allowed_attempts', -1),
            # Información de intentos
            'intentos_disponibles': info_intentos['intentos_disponibles'],
            'intentos_realizados': info_intentos['intentos_realizados'],
            'intentos_permitidos': info_intentos['intentos_permitidos'],
            'intentos_extras': info_intentos['intentos_extras'],
            # Información de calificación
            'score': submission.get('score') if submission else None,
            'grade': submission.get('grade') if submission else None,
            'workflow_state': submission.get('workflow_state') if submission else 'unsubmitted'
        }
        
        return actividad_completa
        
    except requests.exceptions.RequestException as e:
        print(f"❌ Error al obtener actividad: {str(e)}")
        return None


def gestionar_intentos_actividad(course_id, actividad_info, student_id, student_name):
    """
    Gestiona los intentos de una actividad para un estudiante.
    Verifica si tiene intentos disponibles y ofrece agregar intentos extras si es necesario.
    
    Returns:
        bool: True si puede continuar con la ampliación, False si se debe saltar
    """
    # Verificar si es una actividad tipo quiz
    if not actividad_info.get('quiz_id'):
        print("   ℹ️  Esta actividad no es un quiz, no requiere gestión de intentos")
        return True
    
    # Mostrar calificación actual
    submission = obtener_submission_estudiante(course_id, actividad_info['id'], student_id)
    mostrar_calificacion_actividad(actividad_info, submission)
    
    intentos_disp = actividad_info.get('intentos_disponibles', 0)
    
    # Si tiene intentos ilimitados, no hay problema
    if intentos_disp == 'Ilimitado':
        print("   ♾️  El estudiante tiene intentos ilimitados")
        return True
    
    # Si tiene intentos disponibles, no hay problema
    if intentos_disp > 0:
        print(f"   ✅ El estudiante tiene {intentos_disp} intento(s) disponible(s)")
        return True
    
    # Si no tiene intentos disponibles
    print(f"   🔴 ALERTA: El estudiante NO tiene intentos disponibles")
    print(f"   📊 Intentos realizados: {actividad_info.get('intentos_realizados', 0)}")
    print(f"   📊 Intentos permitidos: {actividad_info.get('intentos_permitidos', 0)}")
    print(f"   📊 Intentos extras actuales: {actividad_info.get('intentos_extras', 0)}")
    
    # Preguntar si desea agregar intentos
    print(f"\n   ❓ ¿Desea agregar intentos extras para esta actividad?")
    print(f"   1. Sí, agregar intentos extras")
    print(f"   2. No, saltar esta actividad")
    print(f"   3. Cancelar todo el proceso")
    
    opcion = input("   Seleccione una opción (1/2/3): ").strip()
    
    if opcion == '1':
        # Pedir cantidad de intentos a agregar
        while True:
            try:
                cantidad = input("   ¿Cuántos intentos extras desea agregar? (1-10): ").strip()
                cantidad = int(cantidad)
                if 1 <= cantidad <= 10:
                    break
                print("   ⚠️  Por favor ingrese un número entre 1 y 10")
            except ValueError:
                print("   ⚠️  Por favor ingrese un número válido")
        
        # Agregar intentos extras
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


def obtener_estudiante_por_sis_id(sis_user_id):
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
    url = f"{API_URL}users/{student_id}/courses"
    params = {
        "enrollment_state": "active",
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
    Extiende o actualiza las fechas de una actividad para un estudiante.
    VERSIÓN MEJORADA: Maneja overrides existentes automáticamente.
    
    Args:
        course_id: ID del curso
        assignment_id: ID de la actividad
        student_id: ID del estudiante
        fecha_inicio: Fecha de inicio de la extensión
        fecha_fin: Fecha de fin de la extensión
        assignment_name: Nombre de la actividad
        estudiante_info: Información del estudiante
        
    Returns:
        bool: True si fue exitoso, False en caso contrario
    """
    
    # 🔍 PASO 1: Verificar si ya existe un override para este estudiante
    print(f"   🔍 Verificando si existe ampliación previa...")
    override_existente = buscar_override_estudiante(course_id, assignment_id, student_id)
    
    if override_existente:
        override_id = override_existente['id']
        print(f"   ⚠️  Ya existe una ampliación para este estudiante")
        
        # Mostrar fechas anteriores
        if override_existente.get('due_at'):
            fecha_anterior = datetime.fromisoformat(override_existente['due_at'].replace('Z', '+00:00'))
            print(f"   📅 Fecha anterior: {fecha_anterior.strftime('%d/%m/%Y %H:%M')}")
        
        # Preguntar qué hacer
        print(f"\n   ❓ ¿Qué desea hacer?")
        print(f"   1. Actualizar las fechas del override existente")
        print(f"   2. Eliminar y crear uno nuevo")
        print(f"   3. Saltar esta actividad")
        
        opcion = input("   Seleccione una opción (1/2/3): ").strip()
        
        if opcion == '1':
            # Actualizar el override existente
            if actualizar_override(course_id, assignment_id, override_id, fecha_inicio, fecha_fin, estudiante_info['name']):
                print(f"✅ Actividad '{assignment_name}' actualizada correctamente")
                
                # Registrar en el log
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
                    "accion": "actualizacion_override"
                })
                
                return True
            else:
                return False
        
        elif opcion == '2':
            # Eliminar y crear nuevo
            print(f"   🔄 Eliminando override existente...")
            if eliminar_override(course_id, assignment_id, override_id):
                # Continuar con la creación normal
                print(f"   ✨ Creando nuevo override...")
            else:
                print(f"   ❌ No se pudo eliminar el override existente")
                return False
        
        elif opcion == '3':
            print(f"   ⏭️  Saltando esta actividad...")
            return False
        
        else:
            print(f"   ⚠️  Opción no válida, saltando actividad...")
            return False
    
    # 📝 PASO 2: Crear nuevo override (si no existía o si se eliminó el anterior)
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    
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
        response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
        if response.status_code == 201:
            print(f"✅ Actividad '{assignment_name}' extendida correctamente")
            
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
                "accion": "creacion_override"
            })
            
            return True
        else:
            print(f"❌ Error al extender actividad '{assignment_name}': {response.status_code}")
            print(f"   Respuesta: {response.text}")
            return False
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {str(e)}")
        return False


def sugerir_fechas_automaticas():
    """
    Calcula fechas automáticas: del próximo sábado al martes siguiente
    Ejemplo: Si hoy es 23 de octubre (miércoles), retorna:
    - Inicio: 25 de octubre (sábado)
    - Fin: 28 de octubre (martes)
    """
    hoy = datetime.now()
    
    # Calcular días hasta el próximo sábado (weekday 5)
    dias_hasta_sabado = (5 - hoy.weekday()) % 7
    if dias_hasta_sabado == 0:  # Si hoy es sábado
        dias_hasta_sabado = 0
    
    # Fecha de inicio: próximo sábado (o hoy si es sábado)
    fecha_inicio = (hoy + timedelta(days=dias_hasta_sabado)).replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Fecha de fin: martes siguiente al sábado (3 días después del sábado)
    fecha_fin = (fecha_inicio + timedelta(days=3)).replace(hour=23, minute=59, second=59, microsecond=0)
    
    return fecha_inicio, fecha_fin

def solicitar_fechas_extension(fechas_curso=None):
    """
    Solicita las fechas de extensión con validación contra fechas del curso
    """
    print("\n🎯 SELECCIÓN DE MODO DE FECHAS")
    print("=" * 60)
    print("1️⃣  Fechas AUTOMÁTICAS (Sábado siguiente → Martes siguiente)")
    print("2️⃣  Fechas MANUALES (Ingresar fechas específicas)")
    
    modo = input("\nSeleccione una opción (1/2): ").strip()
    
    print("\n📅 CONFIGURACIÓN DE FECHAS DE EXTENSIÓN")
    print("=" * 60)
    
    # Mostrar fechas del curso si están disponibles
    if fechas_curso:
        fecha_limite_curso = None
        if fechas_curso['course_end_at']:
            fecha_limite_curso = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
            print(f"⚠️  Fecha límite del curso: {fecha_limite_curso.strftime('%d/%m/%Y %H:%M')}")
        elif fechas_curso['term_end_at']:
            fecha_limite_curso = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
            print(f"⚠️  Fecha límite del término: {fecha_limite_curso.strftime('%d/%m/%Y %H:%M')}")
    
    # Procesar según el modo seleccionado
    if modo == '1':
        # Modo automático
        fecha_inicio, fecha_fin = sugerir_fechas_automaticas()
        
        print(f"\n💡 Fechas automáticas calculadas:")
        print(f"   🟢 Inicio: {fecha_inicio.strftime('%d/%m/%Y')}")
        print(f"   🔴 Fin: {fecha_fin.strftime('%d/%m/%Y %H:%M')}")
        
        confirmar = input("\n¿Usar estas fechas? (s/n): ").strip().lower()
        if confirmar not in ['s', 'si', 'sí', 'y', 'yes']:
            print("\n📝 Ingrese las fechas manualmente:")
            modo = '2'  # Cambiar a modo manual
    
    if modo == '2':
        # Modo manual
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
                # Automáticamente establecer hora de fin a 23:55
                fecha_fin = datetime.strptime(fecha_fin_str, "%d/%m/%Y").replace(hour=23, minute=55, second=0)
                break
            except ValueError:
                print("❌ Formato incorrecto. Use DD/MM/YYYY")
    
    # Validar contra fechas del curso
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
                # Volver a solicitar fechas
                return solicitar_fechas_extension(fechas_curso)
            elif opcion == '3':
                # Ofrecer ampliar fechas del curso
                return None, None, True  # Señal para ampliar curso
    
    return fecha_inicio, fecha_fin, False


def flujo_ampliacion_estudiante_individual():
    print("\n" + "=" * 60)
    print("🎓 AMPLIACIÓN DE ACTIVIDADES PARA ESTUDIANTE INDIVIDUAL")
    print("=" * 60)
    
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
    
    cursos = obtener_cursos_estudiante(estudiante_info['id'])
    if not cursos:
        print("❌ No se encontraron cursos activos para este estudiante.")
        return

    # Obtener información de términos para cada curso y agrupar
    print("\n🔍 Obteniendo información de términos de los cursos...")
    cursos_con_termino = []
    for curso in cursos:
        fechas = obtener_fechas_curso(curso['id'])
        curso['term_name'] = fechas['term_name'] if fechas else 'Sin término'
        curso['term_id'] = fechas.get('term', {}).get('id') if fechas and 'term' in fechas else None
        # Limpiar el nombre del curso
        curso['nombre_original'] = curso['name']  # Guardar el original por si acaso
        curso['name'] = extraer_nombre_curso(curso['name'])  # Aplicar nombre limpio
        cursos_con_termino.append(curso)

    # Agrupar cursos por término
    from collections import defaultdict
    cursos_por_termino = defaultdict(list)
    for curso in cursos_con_termino:
        cursos_por_termino[curso['term_name']].append(curso)

    # Mostrar cursos agrupados por término
    print(f"\n📚 CURSOS ACTIVOS DEL ESTUDIANTE ({len(cursos)}):")
    print("=" * 60)

    idx = 1
    cursos_numerados = []  # Para mantener el índice global
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n📅 {termino}")
        print("-" * 60)
        for curso in cursos_por_termino[termino]:
            print(f"{idx}. {curso['name']} (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    # Actualizar la lista de cursos para usar la numeración correcta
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
            # Múltiples cursos seleccionados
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
            # Un solo curso seleccionado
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
        
        print(f"\n✅ Se seleccionaron {len(cursos_a_procesar)} curso(s) para procesar")

        # ✨ SOLICITAR FECHAS DE EXTENSIÓN UNA SOLA VEZ PARA TODOS LOS CURSOS
        print(f"\n{'='*60}")
        print("📅 CONFIGURACIÓN DE FECHAS PARA TODAS LAS ACTIVIDADES")
        print(f"{'='*60}")
        print("Estas fechas se aplicarán a todas las actividades de los cursos seleccionados")

        # Solicitar fechas sin pasar fechas_curso (se validará individualmente después)
        fecha_inicio, fecha_fin, _ = solicitar_fechas_extension(None)

        if not fecha_inicio or not fecha_fin:
            print("❌ No se pudieron establecer las fechas de extensión.")
            continue

        # Preparar las fechas en formato ISO y string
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
            
            # ✨ NUEVA FUNCIONALIDAD: Obtener y mostrar fechas del curso
            print("\n🔍 Obteniendo fechas del curso...")
            fechas_curso = obtener_fechas_curso(curso_seleccionado['id'])
            
            if fechas_curso:
                mostrar_fechas_curso(fechas_curso)
                
                # Preguntar si desea ampliar las fechas del curso
                if fechas_curso['course_end_at'] or fechas_curso['term_end_at']:
                    ampliar_curso = input("\n❓ ¿Desea ampliar la fecha de fin del curso? (Se agregará 1 semana automáticamente) (s/n): ").strip().lower()
                    
                    if ampliar_curso in ['s', 'si', 'sí', 'y', 'yes']:
                        # Obtener fecha actual de fin del curso
                        fecha_fin_actual = None
                        if fechas_curso['course_end_at']:
                            fecha_fin_actual = datetime.fromisoformat(fechas_curso['course_end_at'].replace('Z', '+00:00'))
                        elif fechas_curso['term_end_at']:
                            fecha_fin_actual = datetime.fromisoformat(fechas_curso['term_end_at'].replace('Z', '+00:00'))
                        
                        if fecha_fin_actual:
                            # Agregar 1 semana (7 días)
                            nueva_fecha_fin = fecha_fin_actual + timedelta(days=7)
                            
                            print(f"\n📅 Ampliando fecha de fin del curso:")
                            print(f"   Fecha actual: {fecha_fin_actual.strftime('%d/%m/%Y %H:%M')}")
                            print(f"   Nueva fecha: {nueva_fecha_fin.strftime('%d/%m/%Y %H:%M')}")
                            
                            if ampliar_fechas_curso(curso_seleccionado['id'], None, nueva_fecha_fin):
                                # Actualizar las fechas en memoria
                                fechas_curso = obtener_fechas_curso(curso_seleccionado['id'])
                                if fechas_curso:
                                    print("\n✅ Fechas actualizadas:")
                                    mostrar_fechas_curso(fechas_curso)
            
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
            
            print(f"\n🔍 Obteniendo actividades QUIZ del curso...")
            assignments = obtener_assignments_curso(curso_seleccionado['id'])
            
            # Filtrar solo quizzes y obtener información detallada
            actividades_detalladas = []
            for assignment in assignments:
                if 'online_quiz' in assignment.get('submission_types', []):
                    # Obtener información detallada incluyendo intentos y calificación
                    actividad_detallada = obtener_actividad_detallada_con_intentos(
                        curso_seleccionado['id'],
                        assignment['id'],
                        estudiante_info['id']
                    )
                    if actividad_detallada:
                        actividades_detalladas.append(actividad_detallada)
            
            if not actividades_detalladas:
                print("❌ No se encontraron actividades QUIZ en este curso.")
                print("⏭️  Saltando al siguiente curso...")
                continue
            
            # ✨ MOSTRAR ACTIVIDADES CON CALIFICACIONES
            print(f"\n📋 ACTIVIDADES QUIZ DISPONIBLES ({len(actividades_detalladas)}):")
            print("=" * 60)
            for idx, act in enumerate(actividades_detalladas, 1):
                fecha_vencimiento = "Sin fecha"
                if act.get('due_at'):
                    # Convertir de UTC a hora local de Colombia (UTC-5)
                    due_date = datetime.fromisoformat(act['due_at'].replace('Z', '+00:00'))
                    due_date_local = due_date - timedelta(hours=5)  # Ajustar a zona horaria Colombia
                    fecha_vencimiento = due_date_local.strftime('%d/%m/%Y %H:%M')
                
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
                
                # ✨ NUEVA FUNCIONALIDAD: Gestionar intentos antes de ampliar
                if not gestionar_intentos_actividad(
                    curso_seleccionado['id'],
                    act_info,
                    estudiante_info['id'],
                    estudiante_info['name']
                ):
                    print("⏭️  Saltando esta actividad...")
                    extensiones_fallidas += 1
                    continue
                
                # Extender la actividad (AHORA CON GESTIÓN DE OVERRIDES)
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
        fecha_inicio_str = fecha_inicio.strftime("%d/%m/%Y") if 'fecha_inicio' in locals() else "N/A"
        fecha_fin_str = fecha_fin.strftime("%d/%m/%Y %H:%M") if 'fecha_fin' in locals() else "N/A"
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

def generar_informe_detallado():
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
    print("🚀 Script: Ampliación de actividades a estudiantes")
    print(" Desarrollado por: Ambientes de Aprendizaje")
    print(" El Script se encarga de ampliar las actividades de los estudiantes en los cursos de Canvas")
    print(" Funcionalidades desarrolladas:")
    print("=" * 60)
    print("1. Gestión de intentos con detección precisa")
    print("2. Consulta de calificaciones por actividad")
    print("3. Gestión de fechas del curso")
    print("4. Validación de fechas de actividades")
    print("5. Fechas automáticas (Sábado → Martes)")
    print("6. ✨ NUEVO: Gestión automática de overrides existentes")
    print("=" * 60)
    
    while True:
        print("\n🧭 Seleccione una opción:")
        print("1️⃣  Ampliación de actividades a estudiantes")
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
