import requests
import os
import pandas as pd
from datetime import datetime, timedelta

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = "1"
HEADERS = {
    "Authorization": f"Bearer {Access_Token}"
}

log_ampliaciones = []

# ==================== NUEVA FUNCIONALIDAD: GESTIÓN DE INTENTOS ====================

def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    Obtiene la información de submission de un estudiante para una actividad específica
    
    Returns:
        dict: Información del submission o None si hay error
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
                'workflow_state': 'unsubmitted'
            }
        else:
            print(f"⚠️  Advertencia al obtener submission: {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al obtener submission: {str(e)}")
        return None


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



def obtener_actividad_detallada_con_intentos(course_id, assignment_id, student_id):
    """
    Obtiene información completa de una actividad incluyendo intentos del estudiante
    
    Returns:
        dict: Información completa de la actividad con intentos
    """
    # Obtener información de la actividad
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    params = {"include": ["overrides"]}
    
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=10)
        if response.status_code != 200:
            return None
        
        assignment = response.json()
        
        # Obtener información del submission
        submission = obtener_submission_estudiante(course_id, assignment_id, student_id)
        
        # NUEVA LÓGICA: Verificar si es un quiz y obtener sus settings directamente
        quiz_id = assignment.get('quiz_id')
        if quiz_id:
            quiz_settings = obtener_quiz_settings(course_id, quiz_id)
            if quiz_settings:
                # Usar allowed_attempts del quiz directamente (más confiable)
                quiz_allowed_attempts = quiz_settings.get('allowed_attempts')
                
                # Solo sobreescribir si el valor del quiz es diferente y más confiable
                if quiz_allowed_attempts is not None and quiz_allowed_attempts != assignment.get('allowed_attempts'):
                    print(f"   ℹ️  Usando allowed_attempts del quiz: {quiz_allowed_attempts}")
                    assignment['allowed_attempts'] = quiz_allowed_attempts
        
        # Calcular información de intentos
        info_intentos = calcular_intentos_disponibles(assignment, submission)
        
        # Buscar si hay overrides específicos para el estudiante
        fechas_override = None
        for override in assignment.get('overrides', []):
            if 'student_ids' in override and student_id in override['student_ids']:
                fechas_override = {
                    'unlock_at': override.get('unlock_at'),
                    'due_at': override.get('due_at'),
                    'lock_at': override.get('lock_at')
                }
                break
        
        # Si no hay override específico, usar las fechas generales
        if not fechas_override:
            fechas_override = {
                'unlock_at': assignment.get('unlock_at'),
                'due_at': assignment.get('due_at'),
                'lock_at': assignment.get('lock_at')
            }
        
        return {
            'id': assignment['id'],
            'name': assignment['name'],
            'unlock_at': fechas_override['unlock_at'],
            'due_at': fechas_override['due_at'],
            'lock_at': fechas_override['lock_at'],
            'submission_types': assignment.get('submission_types', []),
            'workflow_state': submission.get('workflow_state', 'unsubmitted') if submission else 'unsubmitted',
            'quiz_id': quiz_id,  # Agregar quiz_id para referencia
            **info_intentos  # Incluir toda la información de intentos
        }
        
    except requests.exceptions.RequestException as e:
        print(f"❌ Error al obtener actividad detallada: {str(e)}")
        return None


def mostrar_info_actividad_con_intentos(i, actividad_info):
    """
    Muestra información formateada de una actividad incluyendo intentos
    
    Args:
        i: Número de índice de la actividad
        actividad_info: Diccionario con información de la actividad
    """
    print(f"\n{i}. {actividad_info['name']}")
    print(f"   🟢 Disponible desde: {formatear_fecha_legible(actividad_info.get('unlock_at'))}")
    print(f"   🔴 Fecha límite: {formatear_fecha_legible(actividad_info.get('due_at'))}")
    
    # Información de intentos con colores y emojis
    if actividad_info['intentos_disponibles'] == 'Ilimitado':
        print(f"   🔄 Intentos: ♾️  Ilimitados")
    else:
        # Determinar color según intentos disponibles
        if actividad_info['intentos_disponibles'] == 0:
            emoji_intentos = "🔴"
            estado = "SIN INTENTOS"
        elif actividad_info['intentos_disponibles'] <= 1:
            emoji_intentos = "🟡"
            estado = f"{actividad_info['intentos_disponibles']} disponible"
        else:
            emoji_intentos = "🟢"
            estado = f"{actividad_info['intentos_disponibles']} disponibles"
        
        print(f"   {emoji_intentos} Intentos: {estado}")
        print(f"      └─ Realizados: {actividad_info['intentos_realizados']}/{actividad_info['intentos_permitidos']}", end="")
        
        if actividad_info['intentos_extras'] > 0:
            print(f" (+{actividad_info['intentos_extras']} extras)")
        else:
            print()


def gestionar_intentos_actividad(course_id, actividad_info, student_id, estudiante_nombre):
    """
    Gestiona los intentos de una actividad, preguntando si se deben agregar intentos extras
    
    Args:
        course_id: ID del curso
        actividad_info: Información de la actividad
        student_id: ID del estudiante
        estudiante_nombre: Nombre del estudiante
    
    Returns:
        bool: True si se agregaron intentos o no era necesario, False si el usuario canceló
    """
    # Si tiene intentos ilimitados o disponibles, no hacer nada
    if actividad_info['intentos_disponibles'] == 'Ilimitado':
        return True
    
    if actividad_info['intentos_disponibles'] > 0:
        return True
    
    # El estudiante NO tiene intentos disponibles
    print(f"\n⚠️  ATENCIÓN: El estudiante NO tiene intentos disponibles")
    print(f"   📋 Actividad: {actividad_info['name']}")
    print(f"   👤 Estudiante: {estudiante_nombre}")
    print(f"   📊 Intentos realizados: {actividad_info['intentos_realizados']}/{actividad_info['intentos_permitidos']}")
    
    print(f"\n❓ ¿Desea agregar intentos extras para esta actividad?")
    print("   1. Sí, agregar 1 intento extra")
    print("   2. Sí, agregar múltiples intentos extras")
    print("   3. No, continuar sin agregar intentos")
    print("   4. Cancelar ampliación de esta actividad")
    
    while True:
        opcion = input("\nSeleccione una opción (1-4): ").strip()
        
        if opcion == "1":
            # Agregar 1 intento
            if agregar_intento_extra(course_id, actividad_info['id'], student_id, 1):
                print("✅ Intento extra agregado correctamente")
                return True
            else:
                print("❌ No se pudo agregar el intento extra")
                return False
                
        elif opcion == "2":
            # Agregar múltiples intentos
            try:
                cantidad = int(input("   ¿Cuántos intentos desea agregar? (1-10): ").strip())
                if 1 <= cantidad <= 10:
                    if agregar_intento_extra(course_id, actividad_info['id'], student_id, cantidad):
                        print(f"✅ {cantidad} intento(s) extra(s) agregado(s) correctamente")
                        return True
                    else:
                        print("❌ No se pudieron agregar los intentos extras")
                        return False
                else:
                    print("❌ Cantidad inválida. Debe ser entre 1 y 10.")
            except ValueError:
                print("❌ Por favor ingrese un número válido")
                
        elif opcion == "3":
            # Continuar sin agregar
            print("⚠️  Continuando sin agregar intentos. El estudiante NO podrá realizar la actividad.")
            return True
            
        elif opcion == "4":
            # Cancelar esta actividad
            print("🚫 Ampliación cancelada para esta actividad")
            return False
            
        else:
            print("❌ Opción inválida. Por favor seleccione 1, 2, 3 o 4.")


# ==================== FIN NUEVA FUNCIONALIDAD ====================

# ---------------------- FUNCIONES AUXILIARES (MANTENIDAS) ----------------------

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
            print(f"❌ Error al obtener actividades del curso {course_id}")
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
            print(f"❌ Error al obtener estudiantes del curso {course_id}")
            return []
        estudiantes.extend(response.json())
        url = response.links['next']['url'] if 'next' in response.links else None
        params = None
    return estudiantes

def buscar_estudiante_por_sis_id(course_id, sis_id):
    estudiantes = obtener_estudiantes_del_curso(course_id)
    for estudiante in estudiantes:
        if estudiante.get('sis_user_id') == sis_id:
            return estudiante
    return None

def obtener_cursos_estudiante(sis_id):
    url = f"{API_URL}users/sis_user_id:{sis_id}/courses"
    params = {"include": ["term"], "per_page": 100}
    cursos = []
    
    while url:
        response = requests.get(url, headers=HEADERS, params=params)
        if response.status_code != 200:
            print(f"❌ Error al obtener cursos del estudiante {sis_id}")
            return []
        cursos.extend(response.json())
        url = response.links['next']['url'] if 'next' in response.links else None
        params = None
    return cursos

def obtener_cursos_en_curso(sis_id):
    cursos = obtener_cursos_estudiante(sis_id)
    cursos_en_curso = []
    fecha_actual = datetime.now()
    año_actual = fecha_actual.year
    
    for curso in cursos:
        if curso.get('start_at') and curso.get('end_at'):
            try:
                fecha_inicio = datetime.fromisoformat(curso['start_at'].replace('Z', '+00:00'))
                fecha_fin = datetime.fromisoformat(curso['end_at'].replace('Z', '+00:00'))
                
                if fecha_inicio <= fecha_actual <= fecha_fin:
                    cursos_en_curso.append(curso)
                    continue
            except:
                pass
        
        if curso.get('enrollment_term_id'):
            term_info = curso.get('term')
            if term_info:
                term_name = term_info.get('name', '')
                if str(año_actual) in term_name:
                    cursos_en_curso.append(curso)
                    continue
        
        workflow_state = curso.get('workflow_state', '')
        if workflow_state in ['available', 'unpublished']:
            created_at = curso.get('created_at', '')
            if created_at and str(año_actual) in created_at:
                cursos_en_curso.append(curso)
    
    return cursos_en_curso

def convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False):
    try:
        fecha_dt = datetime.strptime(fecha_str, "%d/%m/%Y")
        if es_fecha_inicio:
            fecha_dt = fecha_dt.replace(hour=0, minute=0, second=0)
        else:
            fecha_dt = fecha_dt.replace(hour=23, minute=55, second=0)
        
        fecha_dt = fecha_dt + timedelta(hours=5)
        return fecha_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        print(f"❌ Error: Formato de fecha incorrecto. Use DD/MM/YYYY")
        return None

def formatear_fecha_legible(fecha_iso):
    if not fecha_iso:
        return "No definida"
    try:
        fecha_dt = datetime.fromisoformat(fecha_iso.replace('Z', '+00:00'))
        return fecha_dt.strftime("%d/%m/%Y %H:%M")
    except:
        return "Fecha inválida"

def extender_actividad_estudiante(course_id, assignment_id, user_id, fecha_inicio_iso, fecha_fin_iso, actividad_nombre, estudiante_info):
    url_get = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    params = {"include": ["overrides"]}
    
    response_get = requests.get(url_get, headers=HEADERS, params=params)
    if response_get.status_code != 200:
        print(f"❌ Error al obtener información de la actividad {assignment_id}")
        return False
    
    assignment_data = response_get.json()
    override_existente = None
    
    for override in assignment_data.get('overrides', []):
        if 'student_ids' in override and user_id in override['student_ids']:
            override_existente = override
            break
    
    if override_existente:
        override_id = override_existente['id']
        url_update = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}"
        payload = {
            "assignment_override[unlock_at]": fecha_inicio_iso,
            "assignment_override[due_at]": fecha_fin_iso,
            "assignment_override[lock_at]": fecha_fin_iso
        }
        
        response = requests.put(url_update, headers=HEADERS, data=payload)
        accion = "actualizado"
    else:
        url_create = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
        payload = {
            "assignment_override[student_ids][]": user_id,
            "assignment_override[unlock_at]": fecha_inicio_iso,
            "assignment_override[due_at]": fecha_fin_iso,
            "assignment_override[lock_at]": fecha_fin_iso
        }
        
        response = requests.post(url_create, headers=HEADERS, data=payload)
        accion = "creado"
    
    if response.status_code in [200, 201]:
        print(f"✅ Estudiante {estudiante_info['name']} ({estudiante_info['sis_user_id']}) - Override {accion}")
        print(f"   📋 Actividad: '{actividad_nombre}'")
        print(f"   📅 Extendida hasta: {fecha_fin_iso}")
        
        log_ampliaciones.append({
            "curso_id": course_id,
            "estudiante_canvas_id": user_id,
            "estudiante_sis_id": estudiante_info['sis_user_id'],
            "estudiante_nombre": estudiante_info['name'],
            "estudiante_email": estudiante_info.get('email', 'N/A'),
            "actividad_id": assignment_id,
            "actividad_nombre": actividad_nombre,
            "fecha_inicio": fecha_inicio_iso,
            "fecha_fin": fecha_fin_iso,
            "accion": accion,
            "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        return True
    else:
        print(f"❌ Error al {accion.replace('do', 'r')} override para estudiante {estudiante_info['name']}: {response.status_code}")
        print(f"   ▶️ Detalles: {response.text}")
        return False

def calcular_fechas_automaticas():
    """Calcula automáticamente las fechas de ampliación según la lógica de fin de semana"""
    fecha_solicitud = datetime.now()
    dia_semana = fecha_solicitud.weekday()
    
    print(f"\n📅 Fecha de solicitud: {fecha_solicitud.strftime('%A %d/%m/%Y')}")
    print(f"🕐 Hora de solicitud: {fecha_solicitud.strftime('%H:%M:%S')}")
    
    if dia_semana >= 5:
        print("⚠️  ADVERTENCIA: La solicitud se está haciendo en fin de semana")
        print("📌 Las fechas automáticas solo aplican para solicitudes de lunes a viernes")
        return None, None, None, None
    
    dias_hasta_sabado = 5 - dia_semana
    fecha_inicio = fecha_solicitud + timedelta(days=dias_hasta_sabado)
    fecha_inicio = fecha_inicio.replace(hour=0, minute=0, second=0, microsecond=0)
    fecha_fin = fecha_inicio + timedelta(days=3)
    fecha_fin = fecha_fin.replace(hour=23, minute=55, second=0, microsecond=0)
    
    fecha_inicio_legible = fecha_inicio.strftime("%d/%m/%Y")
    fecha_fin_legible = fecha_fin.strftime("%d/%m/%Y")
    
    fecha_inicio_utc = fecha_inicio + timedelta(hours=5)
    fecha_fin_utc = fecha_fin + timedelta(hours=5)
    
    fecha_inicio_iso = fecha_inicio_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    fecha_fin_iso = fecha_fin_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    
    print("\n" + "="*60)
    print("✅ FECHAS AUTOMÁTICAS CALCULADAS:")
    print("="*60)
    print(f"📅 Fecha de inicio: {fecha_inicio.strftime('%A %d/%m/%Y')} a las 00:00")
    print(f"📅 Fecha de fin:    {fecha_fin.strftime('%A %d/%m/%Y')} a las 23:55")
    print(f"⏱️  Duración:        {(fecha_fin - fecha_inicio).days + 1} días (Sábado a Martes)")
    print("="*60)
    
    return fecha_inicio_iso, fecha_fin_iso, fecha_inicio_legible, fecha_fin_legible

def solicitar_modo_fechas():
    print("\n🎯 SELECCIÓN DE MODO DE FECHAS")
    print("="*60)
    print("1️⃣  Fechas AUTOMÁTICAS (Sábado siguiente → Martes siguiente)")
    print("2️⃣  Fechas MANUALES (Ingresar fechas específicas)")
    print("="*60)
    
    while True:
        opcion = input("Seleccione el modo de fechas (1 o 2): ").strip()
        if opcion == "1":
            return "automatico"
        elif opcion == "2":
            return "manual"
        else:
            print("❌ Opción inválida. Por favor ingrese 1 o 2.")

def obtener_fechas_ampliacion():
    modo = solicitar_modo_fechas()
    
    if modo == "automatico":
        print("\n🤖 Modo AUTOMÁTICO seleccionado")
        fechas = calcular_fechas_automaticas()
        
        if fechas[0] is None:
            print("\n⚠️  No se pueden usar fechas automáticas en fin de semana.")
            print("📝 Cambiando a modo MANUAL...")
            return obtener_fechas_manuales()
        
        print(f"\n❓ ¿Confirma estas fechas automáticas?")
        confirmacion = input("   Responder (s/n): ").strip().lower()
        
        if confirmacion in ['s', 'si', 'sí', 'y', 'yes']:
            return fechas
        else:
            print("\n📝 Cambiando a modo MANUAL...")
            return obtener_fechas_manuales()
    else:
        print("\n✏️  Modo MANUAL seleccionado")
        return obtener_fechas_manuales()

def obtener_fechas_manuales():
    print("\n📝 Ingreso manual de fechas:")
    fecha_inicio_str = solicitar_fecha_dd_mm_yyyy("de inicio")
    fecha_fin_str = solicitar_fecha_dd_mm_yyyy("de fin")
    
    fecha_inicio_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_inicio_str, True)
    fecha_fin_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_fin_str, False)
    
    print("\n" + "="*60)
    print("✅ FECHAS MANUALES CONFIRMADAS:")
    print("="*60)
    print(f"📅 Fecha de inicio: {fecha_inicio_str} a las 00:00")
    print(f"📅 Fecha de fin:    {fecha_fin_str} a las 23:55")
    print("="*60)
    
    return fecha_inicio_iso, fecha_fin_iso, fecha_inicio_str, fecha_fin_str

def entrada_lista_vertical(mensaje):
    print(mensaje)
    valores = []
    while True:
        linea = input()
        if linea.strip() == "":
            break
        valores.append(linea.strip())
    return valores

def solicitar_fecha_dd_mm_yyyy(tipo_fecha=""):
    while True:
        fecha_str = input(f"📅 Ingrese la fecha {tipo_fecha} (formato DD/MM/YYYY, ej: 11/09/2025): ").strip()
        if convertir_fecha_dd_mm_yyyy_a_iso(fecha_str):
            return fecha_str
        print("❌ Por favor ingrese la fecha en el formato correcto DD/MM/YYYY")

# ==================== FLUJO MEJORADO CON GESTIÓN DE INTENTOS ====================

def flujo_ampliacion_estudiante_individual():
    """Flujo de ampliación individual CON GESTIÓN DE INTENTOS"""
    print("\n👤 AMPLIACIÓN PARA UN ESTUDIANTE ESPECÍFICO")
    print("=" * 60)
    
    sis_id = input("🆔 Ingrese la identificación SIS del estudiante: ").strip()
    if not sis_id:
        print("❌ Debe ingresar un SIS ID válido.")
        return
    
    print(f"🔍 Buscando cursos en curso para el estudiante {sis_id}...")
    cursos_en_curso = obtener_cursos_en_curso(sis_id)
    
    if not cursos_en_curso:
        print(f"⚠️ El estudiante {sis_id} no tiene cursos activos actualmente.")
        return
    
    print(f"\n📚 CURSOS ACTIVOS ({len(cursos_en_curso)}):")
    for i, curso in enumerate(cursos_en_curso, 1):
        term_name = curso.get('term', {}).get('name', 'Sin período') if curso.get('term') else 'Sin período'
        print(f"{i}. {curso['name']} (ID: {curso['id']})")
        print(f"   📋 Período: {term_name}")
    
    print(f"\n🎯 Seleccione los cursos a procesar (separados por comas, ej: 1,3,5):")
    print("   O escriba 'todos' para seleccionar todos los cursos")
    
    seleccion_input = input("Cursos: ").strip()
    
    cursos_seleccionados = []
    if seleccion_input.lower() == 'todos':
        cursos_seleccionados = cursos_en_curso
    else:
        try:
            indices = [int(x.strip()) for x in seleccion_input.split(',')]
            for indice in indices:
                if 1 <= indice <= len(cursos_en_curso):
                    cursos_seleccionados.append(cursos_en_curso[indice - 1])
                else:
                    print(f"⚠️ Índice {indice} fuera de rango, ignorado.")
        except ValueError:
            print("❌ Formato incorrecto. Use números separados por comas.")
            return
    
    if not cursos_seleccionados:
        print("❌ No se seleccionaron cursos válidos.")
        return
    
    print(f"\n✅ Se seleccionaron {len(cursos_seleccionados)} curso(s)")
    
    # Obtener fechas (automáticas o manuales)
    fecha_inicio_iso, fecha_fin_iso, fecha_inicio_str, fecha_fin_str = obtener_fechas_ampliacion()
    
    if not fecha_inicio_iso or not fecha_fin_iso:
        print("❌ Error al obtener fechas. Proceso cancelado.")
        return
    
    # Procesar cada curso seleccionado
    todas_ampliaciones = []
    
    for curso_seleccionado in cursos_seleccionados:
        print(f"\n{'='*60}")
        print(f"📘 Procesando curso: {curso_seleccionado['name']}")
        print(f"{'='*60}")
        
        todas_actividades = obtener_actividades_canvas(curso_seleccionado['id'])
        actividades_quiz = [a for a in todas_actividades if a.get('submission_types') and 'online_quiz' in a.get('submission_types', [])]
        
        if not actividades_quiz:
            print("⚠️ No se encontraron actividades tipo QUIZ en este curso.")
            continue
        
        estudiante_info = buscar_estudiante_por_sis_id(curso_seleccionado['id'], sis_id)
        if not estudiante_info:
            print(f"❌ Error: El estudiante no se encuentra en el curso seleccionado.")
            continue
        
        # ✨ NUEVA FUNCIONALIDAD: Mostrar actividades con información de intentos
        print(f"\n📋 Cuestionarios disponibles con información de intentos:")
        print("=" * 60)
        
        actividades_detalladas = []
        for actividad in actividades_quiz:
            info_detallada = obtener_actividad_detallada_con_intentos(
                curso_seleccionado['id'],
                actividad['id'],
                estudiante_info['id']
            )
            if info_detallada:
                actividades_detalladas.append(info_detallada)
        
        # Mostrar todas las actividades con su información
        for i, act_info in enumerate(actividades_detalladas, 1):
            mostrar_info_actividad_con_intentos(i, act_info)
        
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
                continue
        
        if not actividades_seleccionadas:
            print("❌ No se seleccionaron actividades válidas en este curso.")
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
    print("🚀 SISTEMA DE EXTENSIÓN DE ACTIVIDADES CANVAS")
    print("=" * 50)
    print("✨ NUEVO: Gestión de intentos con detección precisa")
    print("✨ NUEVO: Fechas automáticas (Sábado → Martes)")
    print("=" * 50)
    
    while True:
        print("\n🧭 MENÚ DE OPCIONES")
        print("1️⃣  🆕 Ampliación de actividades a estudiantes (CON INTENTOS)")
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