import requests
import os
import sys
import pandas as pd
import json
import pickle
import time
from datetime import datetime, timedelta
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment
from functools import wraps
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import logging
from logging.handlers import RotatingFileHandler

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = "1"
HEADERS = {
    "Authorization": f"Bearer {Access_Token}",
    "User-Agent": "CursosInduccion/1.0.0"
}

# Obtener el directorio donde está el script
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ==================== SISTEMA DE LOGGING ====================
def configurar_logging():
    """Configura sistema de logs profesional con rotación"""
    logger = logging.getLogger('supletorios')
    logger.setLevel(logging.INFO)
    
    # Handler para archivo con rotación (max 5MB, 3 backups)
    log_file = os.path.join(SCRIPT_DIR, 'supletorios.log')
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5*1024*1024,
        backupCount=3,
        encoding='utf-8'
    )
    
    # Formato detallado
    formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    return logger

logger = configurar_logging()

# ==================== SESSION GLOBAL CON POOL ====================
SESSION = requests.Session()
SESSION.headers.update({
    **HEADERS,
    'Accept-Encoding': 'gzip, deflate'  # Comprimir respuestas
})

# Configurar pool de conexiones
adapter = requests.adapters.HTTPAdapter(
    pool_connections=10,
    pool_maxsize=20,
    max_retries=3
)
SESSION.mount('https://', adapter)

# ==================== SISTEMA DE CACHÉ ====================
_cache_estudiantes = {}
_cache_cursos = {}
_cache_actividades = {}
_cache_submissions = {}
_cache_lock = threading.Lock()  # Thread-safe cache

def limpiar_cache():
    """Limpia el caché entre ejecuciones"""
    global _cache_estudiantes, _cache_cursos, _cache_actividades, _cache_submissions
    with _cache_lock:
        _cache_estudiantes = {}
        _cache_cursos = {}
        _cache_actividades = {}
        _cache_submissions = {}
    logger.info("Caché limpiado")

# ==================== DECORADOR DE REINTENTOS ====================
def retry_con_backoff(max_intentos=3, backoff_base=2):
    """Decorator para reintentar funciones con exponential backoff"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for intento in range(max_intentos):
                try:
                    return func(*args, **kwargs)
                except requests.exceptions.RequestException as e:
                    if intento == max_intentos - 1:
                        logger.error(f"{func.__name__} falló después de {max_intentos} intentos: {e}")
                        raise
                    
                    espera = backoff_base ** intento
                    logger.warning(f"{func.__name__} error, reintentando en {espera}s (intento {intento + 1}/{max_intentos})")
                    time.sleep(espera)
            
        return wrapper
    return decorator

# ==================== VALIDACIÓN DE TOKEN ====================
def validar_token_canvas():
    """Valida que el token sea válido y tenga permisos"""
    print("\n┌─ Validando Token de Canvas")
    logger.info("Validando token de Canvas")
    
    try:
        response = SESSION.get(
            f"{API_URL}users/self",
            timeout=5
        )
        
        if response.status_code == 200:
            user_data = response.json()
            print(f"│  ✅ Token válido")
            print(f"│  👤 Usuario: {user_data.get('name')}")
            print("└─────────────────────────────────────────────────────────")
            logger.info(f"Token válido - Usuario: {user_data.get('name')} (ID: {user_data.get('id')})")
            return True
        elif response.status_code == 401:
            print("│  ❌ Token inválido o expirado")
            print("└─────────────────────────────────────────────────────────\n")
            logger.error("Token inválido o expirado")
            return False
        else:
            print(f"│  ⚠️  Respuesta inesperada: {response.status_code}")
            print("└─────────────────────────────────────────────────────────\n")
            logger.warning(f"Validación de token respuesta inesperada: {response.status_code}")
            return False
            
    except requests.exceptions.RequestException as e:
        print(f"│  ❌ Error de conexión: {e}")
        print("└─────────────────────────────────────────────────────────\n")
        logger.error(f"Error de conexión al validar token: {e}")
        return False

# ==================== FUNCIONES DE API CON OPTIMIZACIONES ====================

@retry_con_backoff(max_intentos=3)
def obtener_estudiante_matriculado_en_curso(sis_user_id, course_id):
    """
    Busca un estudiante por su SIS_ID verificando que esté matriculado en el curso específico
    Retorna: (usuario_info, enrollment_info) o (None, None) si no está matriculado
    """
    cache_key = f"{sis_user_id}_{course_id}"
    
    with _cache_lock:
        if cache_key in _cache_estudiantes:
            return _cache_estudiantes[cache_key]
    
    url = f"{API_URL}courses/{course_id}/enrollments"
    params = {
        "type[]": "StudentEnrollment",
        "state[]": ["active", "invited", "completed"],
        "per_page": 100
    }
    
    # Buscar en todas las páginas de matriculados
    while url:
        response = SESSION.get(url, params=params, timeout=10)
        if response.status_code == 200:
            enrollments = response.json()
            
            # Buscar el estudiante por sis_user_id
            for enrollment in enrollments:
                user = enrollment.get('user', {})
                if user.get('sis_user_id') == str(sis_user_id):
                    # Encontrado - guardar en caché
                    resultado = (user, enrollment)
                    with _cache_lock:
                        _cache_estudiantes[cache_key] = resultado
                    return resultado
            
            # Paginación
            if 'next' in response.links:
                url = response.links['next']['url']
                params = {}
            else:
                url = None
        else:
            logger.warning(f"Error al obtener enrollments curso {course_id}: {response.status_code}")
            break
    
    # No encontrado
    with _cache_lock:
        _cache_estudiantes[cache_key] = (None, None)
    return None, None


@retry_con_backoff(max_intentos=3)
def obtener_curso_info(course_id):
    """
    Obtiene información básica de un curso (con caché thread-safe)
    """
    with _cache_lock:
        if course_id in _cache_cursos:
            return _cache_cursos[course_id]
    
    url = f"{API_URL}courses/{course_id}"
    
    response = SESSION.get(url, timeout=10)
    if response.status_code == 200:
        curso = response.json()
        with _cache_lock:
            _cache_cursos[course_id] = curso
        return curso
    
    return None


@retry_con_backoff(max_intentos=3)
def obtener_actividad_info(course_id, assignment_id):
    """
    Obtiene información de una actividad (con caché thread-safe)
    Si falla con assignment_id, intenta buscar por quiz_id
    """
    cache_key = f"{course_id}_{assignment_id}"
    
    with _cache_lock:
        if cache_key in _cache_actividades:
            return _cache_actividades[cache_key]
    
    # Primero intentar como assignment_id
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    
    try:
        response = SESSION.get(url, timeout=10)
        if response.status_code == 200:
            actividad = response.json()
            with _cache_lock:
                _cache_actividades[cache_key] = actividad
            return actividad
    except requests.exceptions.RequestException:
        pass
    
    # Si falla, buscar por quiz_id
    try:
        url_quiz = f"{API_URL}courses/{course_id}/quizzes/{assignment_id}"
        response = SESSION.get(url_quiz, timeout=10)
        if response.status_code == 200:
            quiz_data = response.json()
            assignment_id_real = quiz_data.get('assignment_id')
            if assignment_id_real:
                url_assignment = f"{API_URL}courses/{course_id}/assignments/{assignment_id_real}"
                response_assignment = SESSION.get(url_assignment, timeout=10)
                if response_assignment.status_code == 200:
                    actividad = response_assignment.json()
                    with _cache_lock:
                        _cache_actividades[cache_key] = actividad
                    return actividad
    except requests.exceptions.RequestException:
        pass
    
    return None


@retry_con_backoff(max_intentos=3)
def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    Obtiene la información de submission de un estudiante (con caché thread-safe)
    """
    cache_key = f"{course_id}_{assignment_id}_{student_id}"
    
    with _cache_lock:
        if cache_key in _cache_submissions:
            return _cache_submissions[cache_key]
    
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
    
    response = SESSION.get(url, timeout=10)
    if response.status_code == 200:
        submission = response.json()
        with _cache_lock:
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
        with _cache_lock:
            _cache_submissions[cache_key] = submission
        return submission
    
    return None


def validar_puede_ampliar(submission, actividad):
    """
    Determina si un estudiante puede recibir ampliación para SUPLETORIO
    """
    allowed_attempts = actividad.get('allowed_attempts', -1)
    
    if allowed_attempts == 0:
        return False, "La actividad no permite intentos (allowed_attempts = 0)", 0
    
    if not submission:
        if allowed_attempts == -1:
            return True, "Sin intentos previos - Intentos ilimitados", "Ilimitado"
        else:
            return True, f"Sin intentos previos - {allowed_attempts} intento(s) disponible(s)", allowed_attempts
    
    attempt = submission.get('attempt') or 0
    extra_attempts = submission.get('extra_attempts', 0)
    
    if attempt > 0:
        return False, f"Ya tiene {attempt} intento(s) realizado(s)", 0
    
    if allowed_attempts == -1:
        return True, "Sin intentos previos - Intentos ilimitados", "Ilimitado"
    else:
        intentos_totales = allowed_attempts + extra_attempts
        intentos_disponibles = intentos_totales - attempt
        
        if intentos_disponibles > 0:
            return True, f"Sin intentos previos - {intentos_disponibles} intento(s) disponible(s)", intentos_disponibles
        else:
            return False, "No tiene intentos disponibles en la actividad", 0


@retry_con_backoff(max_intentos=3)
def crear_override_actividad(course_id, assignment_id, student_id, fecha_inicio, fecha_fin, student_name):
    """
    Crea o actualiza un override para extender las fechas de una actividad a un estudiante
    SOLO extiende fechas, NO agrega intentos extra
    """
    # Primero buscar si existe un override para este estudiante
    url_get = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    
    override_existente_id = None
    try:
        response = SESSION.get(url_get, timeout=10)
        if response.status_code == 200:
            overrides = response.json()
            for override in overrides:
                if 'student_ids' in override and student_id in override['student_ids']:
                    override_existente_id = override['id']
                    break
    except requests.exceptions.RequestException:
        pass
    
    payload = {
        "assignment_override": {
            "student_ids": [student_id],
            "title": f"Supletorio - {student_name}",
            "due_at": fecha_fin,
            "unlock_at": fecha_inicio,
            "lock_at": fecha_fin
        }
    }
    
    if override_existente_id:
        url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_existente_id}"
        response = SESSION.put(url, json=payload, timeout=10)
        
        if response.status_code == 200:
            override_data = response.json()
            logger.info(f"Override actualizado: {override_existente_id} - Estudiante {student_id}")
            return True, override_data.get('id'), None
        else:
            error_msg = f"Error API {response.status_code}: {response.text}"
            logger.error(f"Error al actualizar override: {error_msg}")
            return False, None, error_msg
    else:
        url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
        response = SESSION.post(url, json=payload, timeout=10)
        
        if response.status_code == 201:
            override_data = response.json()
            logger.info(f"Override creado: {override_data.get('id')} - Estudiante {student_id}")
            return True, override_data.get('id'), None
        else:
            error_msg = f"Error API {response.status_code}: {response.text}"
            logger.error(f"Error al crear override: {error_msg}")
            return False, None, error_msg

# ==================== PRECARGA DE DATOS ====================

def precargar_datos_unicos(df):
    """Precarga todos los cursos y actividades únicas para optimizar caché"""
    print("\n┌─ Precargando datos...")
    logger.info("Iniciando precarga de datos")
    
    # Obtener IDs únicos
    cursos_unicos = df['canvas_course_id'].unique()
    actividades_unicas = df.groupby(['canvas_course_id', 'assignment_id']).first().index
    
    # Precargar cursos
    print(f"│  📚 Cargando {len(cursos_unicos)} curso(s) único(s)...")
    logger.info(f"Precargando {len(cursos_unicos)} cursos")
    for course_id in cursos_unicos:
        try:
            obtener_curso_info(course_id)
        except:
            pass
    
    # Precargar actividades
    print(f"│  📝 Cargando {len(actividades_unicas)} actividad(es) única(s)...")
    logger.info(f"Precargando {len(actividades_unicas)} actividades")
    for course_id, assignment_id in actividades_unicas:
        try:
            obtener_actividad_info(course_id, assignment_id)
        except:
            pass
    
    print("│  ✅ Precarga completada")
    print("└─────────────────────────────────────────────────────────")
    logger.info("Precarga de datos completada")

# ==================== PROCESAMIENTO DE EXCEL ====================

def validar_excel(archivo_path):
    """Valida que el archivo Excel tenga las columnas requeridas"""
    try:
        df = pd.read_excel(archivo_path)
        
        columnas_requeridas = ['sis_user_id', 'canvas_course_id', 'assignment_id', 'periodo_nombre']
        columnas_faltantes = [col for col in columnas_requeridas if col not in df.columns]
        
        if columnas_faltantes:
            print("\n┌─ Error de Validación")
            print("│")
            print("│  Columnas faltantes en el Excel:")
            for col in columnas_faltantes:
                print(f"│  • {col}")
            print("│")
            print("└─────────────────────────────────────────────────────────\n")
            logger.error(f"Columnas faltantes en Excel: {columnas_faltantes}")
            return False, None
        
        # Validar que no haya filas vacías en columnas críticas
        filas_invalidas = df[df[columnas_requeridas].isnull().any(axis=1)]
        if not filas_invalidas.empty:
            print(f"\n⚠️  {len(filas_invalidas)} fila(s) con datos incompletos (serán ignoradas)\n")
            logger.warning(f"{len(filas_invalidas)} filas con datos incompletos")
        
        logger.info(f"Excel validado: {len(df)} registros totales")
        return True, df
        
    except FileNotFoundError:
        print(f"\n❌ Archivo no encontrado: '{archivo_path}'\n")
        logger.error(f"Archivo no encontrado: {archivo_path}")
        return False, None
    except Exception as e:
        print(f"\n❌ Error al leer archivo: {str(e)}\n")
        logger.error(f"Error al leer Excel: {e}")
        return False, None


def validar_duplicados_excel(df):
    """Detecta y elimina registros duplicados en el Excel"""
    columnas_clave = ['sis_user_id', 'canvas_course_id', 'assignment_id']
    
    duplicados = df[df.duplicated(subset=columnas_clave, keep=False)]
    
    if not duplicados.empty:
        print("\n⚠️  Registros Duplicados Detectados")
        print(f"   Total: {len(duplicados)} filas duplicadas")
        logger.warning(f"Duplicados detectados: {len(duplicados)} filas")
        
        # Agrupar y mostrar
        grupos = duplicados.groupby(columnas_clave).size()
        for keys, count in list(grupos.items())[:5]:  # Mostrar primeros 5
            print(f"   • Estudiante {keys[0]} - Curso {keys[1]} - Actividad {keys[2]}: {count}x")
        
        if len(grupos) > 5:
            print(f"   ... y {len(grupos) - 5} más")
        
        # Eliminar automáticamente
        df_limpio = df.drop_duplicates(subset=columnas_clave, keep='first')
        eliminados = len(df) - len(df_limpio)
        print(f"\n✅ {eliminados} duplicado(s) eliminado(s) automáticamente\n")
        logger.info(f"{eliminados} duplicados eliminados")
        return df_limpio
    
    return df


def solicitar_fecha_supletorio():
    """Solicita UNA ÚNICA fecha para el supletorio"""
    print("\n┌─ Configuración de Fecha")
    print("│")
    print("│  ⚠️  El supletorio se realiza en UN SOLO DÍA")
    print("│")
    print("│  🟢 Apertura:  00:00 hrs")
    print("│  🔴 Cierre:    23:55 hrs")
    print("│")
    print("└─────────────────────────────────────────────────────────")
    
    while True:
        try:
            print()
            fecha_str = input("📅 Ingrese la fecha (DD/MM/YYYY): ").strip()
            fecha = datetime.strptime(fecha_str, "%d/%m/%Y")
            
            fecha_inicio = fecha.replace(hour=0, minute=0, second=0)
            fecha_fin = fecha.replace(hour=23, minute=55, second=0)
            
            break
        except ValueError:
            print("   ❌ Formato incorrecto. Ejemplo: 25/01/2025")
    
    print("\n" + "─" * 60)
    print(f"  📅 {fecha.strftime('%d de %B de %Y')}")
    print(f"  🟢 {fecha_inicio.strftime('%H:%M')} → 🔴 {fecha_fin.strftime('%H:%M')}")
    print("─" * 60)
    
    logger.info(f"Fecha configurada: {fecha.strftime('%d/%m/%Y')}")
    
    return fecha_inicio.isoformat(), fecha_fin.isoformat()


# ==================== CHECKPOINT Y RECUPERACIÓN ====================

def guardar_checkpoint(resultados, indice_actual, archivo_excel, fecha_inicio, fecha_fin):
    """Guarda punto de control para recuperación"""
    checkpoint_file = os.path.join(SCRIPT_DIR, '.checkpoint_supletorios.pkl')
    checkpoint = {
        'archivo': archivo_excel,
        'indice': indice_actual,
        'resultados': resultados,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'timestamp': datetime.now().isoformat()
    }
    
    try:
        with open(checkpoint_file, 'wb') as f:
            pickle.dump(checkpoint, f)
        logger.info(f"Checkpoint guardado en índice {indice_actual}")
    except Exception as e:
        logger.error(f"Error al guardar checkpoint: {e}")


def cargar_checkpoint():
    """Carga punto de control si existe"""
    checkpoint_file = os.path.join(SCRIPT_DIR, '.checkpoint_supletorios.pkl')
    try:
        with open(checkpoint_file, 'rb') as f:
            checkpoint = pickle.load(f)
        logger.info(f"Checkpoint cargado: {checkpoint['indice']} registros procesados")
        return checkpoint
    except FileNotFoundError:
        return None
    except Exception as e:
        logger.error(f"Error al cargar checkpoint: {e}")
        return None


def eliminar_checkpoint():
    """Elimina el archivo de checkpoint"""
    checkpoint_file = os.path.join(SCRIPT_DIR, '.checkpoint_supletorios.pkl')
    try:
        if os.path.exists(checkpoint_file):
            os.remove(checkpoint_file)
            logger.info("Checkpoint eliminado")
    except Exception as e:
        logger.error(f"Error al eliminar checkpoint: {e}")


# ==================== PROCESAMIENTO CON THREADING ====================

print_lock = threading.Lock()

def procesar_registro_thread_safe(registro, fecha_inicio, fecha_fin, modo_simulacion, indice, total):
    """Versión thread-safe de procesar_registro"""
    resultado = procesar_registro(registro, fecha_inicio, fecha_fin, modo_simulacion)
    
    # Print thread-safe con barra de progreso
    with print_lock:
        porcentaje = ((indice + 1) / total) * 100
        barra_length = 20
        barra_llena = int(porcentaje / 5)
        barra = "█" * barra_llena + "░" * (barra_length - barra_llena)
        
        print(f"│  [{barra}] {porcentaje:5.1f}% - Estudiante: {registro['sis_user_id']}")
        
        if resultado['Estado'] == 'EXITOSO':
            print(f"│     └─ ✅ Exitoso")
        elif resultado['Estado'] == 'SIMULADO - OK':
            print(f"│     └─ 🔍 Simulado OK")
        elif resultado['Estado'] == 'RECHAZADO':
            print(f"│     └─ ⚠️  Rechazado")
        else:
            print(f"│     └─ ❌ Error")
    
    return resultado


def procesar_registro(registro, fecha_inicio, fecha_fin, modo_simulacion=False):
    """Procesa un registro individual del Excel para SUPLETORIO"""
    resultado = {
        'Periodo': registro.get('periodo_nombre', 'N/A'),
        'Curso_ID': registro['canvas_course_id'],
        'Curso_Nombre': None,
        'Actividad_ID': registro['assignment_id'],
        'Actividad_Nombre': None,
        'Tipo_Actividad': None,
        'SIS_User_ID': registro['sis_user_id'],
        'Canvas_User_ID': None,
        'Estado_Matricula': None,
        'Estado': None,
        'Motivo_Rechazo': None,
        'Intentos_Realizados': None,
        'Intentos_Disponibles': None,
        'Fecha_Apertura': fecha_inicio,
        'Fecha_Cierre': fecha_fin,
        'Override_ID': None,
        'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    try:
        # 1. Verificar curso
        curso = obtener_curso_info(registro['canvas_course_id'])
        if not curso:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = 'Curso no encontrado o inaccesible'
            return resultado
        
        resultado['Curso_Nombre'] = curso.get('name', 'N/A')
        
        workflow_state = curso.get('workflow_state', 'available')
        if workflow_state not in ['available', 'unpublished']:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = f'Curso en estado: {workflow_state}'
            return resultado
        
        # 2. Buscar estudiante MATRICULADO
        estudiante, enrollment = obtener_estudiante_matriculado_en_curso(
            registro['sis_user_id'], 
            registro['canvas_course_id']
        )
        
        if not estudiante:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = f'Estudiante {registro["sis_user_id"]} NO está matriculado en el curso'
            return resultado
        
        resultado['Canvas_User_ID'] = estudiante['id']
        resultado['Estado_Matricula'] = enrollment.get('enrollment_state', 'N/A')
        
        enrollment_state = enrollment.get('enrollment_state', 'active')
        if enrollment_state not in ['active', 'invited', 'completed']:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = f'Matrícula en estado: {enrollment_state}'
            return resultado
        
        # 3. Verificar actividad
        actividad = obtener_actividad_info(registro['canvas_course_id'], registro['assignment_id'])
        if not actividad:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = 'Actividad no encontrada'
            return resultado
        
        resultado['Actividad_Nombre'] = actividad.get('name', 'N/A')
        resultado['Tipo_Actividad'] = actividad.get('submission_types', ['N/A'])[0] if actividad.get('submission_types') else 'N/A'
        
        assignment_id_real = actividad.get('id')
        
        # 4. Obtener submission y validar
        submission = obtener_submission_estudiante(
            registro['canvas_course_id'],
            assignment_id_real,
            estudiante['id']
        )
        
        if not submission:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = 'No se pudo obtener información de submission'
            return resultado
        
        resultado['Intentos_Realizados'] = submission.get('attempt', 0)
        
        # 5. Validar si puede ampliar
        puede_ampliar, motivo, intentos_disponibles = validar_puede_ampliar(submission, actividad)
        
        resultado['Intentos_Disponibles'] = intentos_disponibles
        
        if not puede_ampliar:
            resultado['Estado'] = 'RECHAZADO'
            resultado['Motivo_Rechazo'] = motivo
            return resultado
        
        # 6. Crear override (si no es simulación)
        if modo_simulacion:
            resultado['Estado'] = 'SIMULADO - OK'
            resultado['Motivo_Rechazo'] = None
            return resultado
        
        exito, override_id, error_msg = crear_override_actividad(
            registro['canvas_course_id'],
            assignment_id_real,
            estudiante['id'],
            fecha_inicio,
            fecha_fin,
            estudiante['name']
        )
        
        if exito:
            resultado['Estado'] = 'EXITOSO'
            resultado['Override_ID'] = override_id
        else:
            resultado['Estado'] = 'ERROR'
            resultado['Motivo_Rechazo'] = error_msg
        
        return resultado
    
    except Exception as e:
        logger.error(f"Error procesando registro {registro.get('sis_user_id')}: {e}")
        resultado['Estado'] = 'ERROR'
        resultado['Motivo_Rechazo'] = f'Error inesperado: {str(e)}'
        return resultado


def procesar_excel_completo(archivo_path, fecha_inicio, fecha_fin, modo_simulacion=False, num_workers=5):
    """Procesa todo el archivo Excel con threading"""
    # Header
    print("\n╔" + "═" * 58 + "╗")
    if modo_simulacion:
        print("║  🔍 MODO SIMULACIÓN".ljust(60) + "║")
    else:
        print("║  ⚡ MODO EJECUCIÓN".ljust(60) + "║")
    print("╚" + "═" * 58 + "╝")
    
    logger.info(f"{'='*60}")
    logger.info(f"Iniciando procesamiento - Modo: {'SIMULACIÓN' if modo_simulacion else 'EJECUCIÓN'}")
    
    # Validar Excel
    valido, df = validar_excel(archivo_path)
    if not valido:
        return None
    
    # Limpiar filas con datos faltantes
    columnas_requeridas = ['sis_user_id', 'canvas_course_id', 'assignment_id', 'periodo_nombre']
    df_limpio = df.dropna(subset=columnas_requeridas)
    
    # Validar y eliminar duplicados
    df_limpio = validar_duplicados_excel(df_limpio)
    
    total_registros = len(df_limpio)
    registros_descartados = len(df) - total_registros
    
    # Resumen
    print("\n┌─ Resumen del Archivo")
    print(f"│  Total de registros:  {len(df)}")
    print(f"│  Registros válidos:   {total_registros}")
    if registros_descartados > 0:
        print(f"│  Descartados:         {registros_descartados}")
    print("└─────────────────────────────────────────────────────────")
    
    if total_registros == 0:
        print("\n❌ No hay registros para procesar\n")
        logger.warning("No hay registros válidos para procesar")
        return None
    
    # Precargar datos
    precargar_datos_unicos(df_limpio)
    
    confirmacion = input(f"\n¿Continuar con el procesamiento? (s/n): ").strip().lower()
    if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
        print("\n⚠️  Proceso cancelado\n")
        logger.info("Proceso cancelado por el usuario")
        return None
    
    # Limpiar caché antes de empezar
    limpiar_cache()
    
    # Procesar registros con threading
    resultados = []
    print(f"\n┌─ Procesando {total_registros} registro(s) con {num_workers} worker(s)")
    print("│")
    
    logger.info(f"Procesando {total_registros} registros con {num_workers} workers")
    
    if num_workers > 1:
        # Procesamiento paralelo
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = {}
            for idx, row in df_limpio.iterrows():
                future = executor.submit(
                    procesar_registro_thread_safe,
                    row.to_dict(),
                    fecha_inicio,
                    fecha_fin,
                    modo_simulacion,
                    len(futures),
                    total_registros
                )
                futures[future] = len(futures)
            
            # Recolectar resultados conforme completan
            for future in as_completed(futures):
                try:
                    resultado = future.result()
                    resultados.append(resultado)
                    
                    # Guardar checkpoint cada 10 registros
                    if len(resultados) % 10 == 0 and not modo_simulacion:
                        guardar_checkpoint(resultados, len(resultados), archivo_path, fecha_inicio, fecha_fin)
                
                except Exception as e:
                    logger.error(f"Error en thread: {e}")
    else:
        # Procesamiento secuencial (para comparación)
        for idx, row in df_limpio.iterrows():
            resultado = procesar_registro_thread_safe(
                row.to_dict(),
                fecha_inicio,
                fecha_fin,
                modo_simulacion,
                idx,
                total_registros
            )
            resultados.append(resultado)
            
            if (idx + 1) % 10 == 0 and not modo_simulacion:
                guardar_checkpoint(resultados, idx + 1, archivo_path, fecha_inicio, fecha_fin)
    
    print("│")
    print("└─────────────────────────────────────────────────────────")
    
    # Eliminar checkpoint al finalizar exitosamente
    if not modo_simulacion:
        eliminar_checkpoint()
    
    logger.info(f"Procesamiento completado: {len(resultados)} registros procesados")
    
    return resultados


# ==================== GENERACIÓN DE INFORMES ====================

def generar_informe_excel(resultados, archivo_salida=None):
    """Genera un informe Excel con los resultados del procesamiento"""
    if not resultados:
        print("❌ No hay resultados para generar informe")
        logger.warning("No hay resultados para generar informe")
        return
    
    df_resultados = pd.DataFrame(resultados)
    
    if not archivo_salida:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        archivo_salida = f"informe_supletorios_{timestamp}.xlsx"
    
    if not os.path.isabs(archivo_salida):
        archivo_salida = os.path.join(SCRIPT_DIR, archivo_salida)
    
    # Crear archivo Excel con formato
    with pd.ExcelWriter(archivo_salida, engine='openpyxl') as writer:
        df_resultados.to_excel(writer, sheet_name='Detalle_Supletorios', index=False)
        
        resumen_estado = df_resultados['Estado'].value_counts().reset_index()
        resumen_estado.columns = ['Estado', 'Cantidad']
        resumen_estado.to_excel(writer, sheet_name='Resumen_Estados', index=False)
        
        if 'Periodo' in df_resultados.columns:
            resumen_periodo = df_resultados.groupby(['Periodo', 'Estado']).size().reset_index(name='Cantidad')
            resumen_periodo.to_excel(writer, sheet_name='Resumen_Periodos', index=False)
        
        df_rechazados = df_resultados[df_resultados['Estado'].isin(['RECHAZADO', 'ERROR'])]
        if not df_rechazados.empty:
            df_rechazados.to_excel(writer, sheet_name='Rechazados_y_Errores', index=False)
        
        df_intentos = df_resultados[['SIS_User_ID', 'Curso_Nombre', 'Actividad_Nombre', 
                                     'Intentos_Realizados', 'Intentos_Disponibles', 'Estado']]
        df_intentos.to_excel(writer, sheet_name='Analisis_Intentos', index=False)
    
    # Aplicar formato con openpyxl
    wb = load_workbook(archivo_salida)
    ws = wb['Detalle_Supletorios']
    
    colores = {
        'EXITOSO': 'C6EFCE',
        'RECHAZADO': 'FFEB9C',
        'ERROR': 'FFC7CE',
        'SIMULADO - OK': 'B4C7E7'
    }
    
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        estado = row[9].value
        if estado in colores:
            fill = PatternFill(start_color=colores[estado], end_color=colores[estado], fill_type='solid')
            for cell in row:
                cell.fill = fill
    
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width
    
    wb.save(archivo_salida)
    
    # Mostrar estadísticas
    print("\n╔" + "═" * 58 + "╗")
    print("║" + "  📊 ESTADÍSTICAS DEL PROCESAMIENTO".ljust(60) + "║")
    print("╚" + "═" * 58 + "╝")
    
    total = len(resultados)
    exitosos = len(df_resultados[df_resultados['Estado'] == 'EXITOSO'])
    simulados = len(df_resultados[df_resultados['Estado'] == 'SIMULADO - OK'])
    rechazados = len(df_resultados[df_resultados['Estado'] == 'RECHAZADO'])
    errores = len(df_resultados[df_resultados['Estado'] == 'ERROR'])
    
    print(f"\n  Total procesados:  {total}")
    print()
    
    if simulados > 0:
        barra_simulados = "█" * min(40, int((simulados / total) * 40))
        print(f"  🔍 Simulados:  {simulados:3d}  [{barra_simulados}]")
    
    if exitosos > 0:
        barra_exitosos = "█" * min(40, int((exitosos / total) * 40))
        print(f"  ✅ Exitosos:   {exitosos:3d}  [{barra_exitosos}]")
    
    if rechazados > 0:
        barra_rechazados = "█" * min(40, int((rechazados / total) * 40))
        print(f"  ⚠️  Rechazados: {rechazados:3d}  [{barra_rechazados}]")
    
    if errores > 0:
        barra_errores = "█" * min(40, int((errores / total) * 40))
        print(f"  ❌ Errores:    {errores:3d}  [{barra_errores}]")
    
    if exitosos > 0:
        porcentaje_exito = (exitosos / total) * 100
        print(f"\n  🎯 Tasa de éxito: {porcentaje_exito:.1f}%")
    
    print(f"\n  📄 Informe generado:")
    print(f"     {os.path.basename(archivo_salida)}")
    print()
    
    logger.info(f"Informe generado: {archivo_salida}")
    logger.info(f"Estadísticas - Total: {total}, Exitosos: {exitosos}, Rechazados: {rechazados}, Errores: {errores}")
    
    # Detalle de motivos
    if rechazados > 0:
        print("  ┌─ Motivos de Rechazo")
        df_rechazados_detalle = df_resultados[df_resultados['Estado'] == 'RECHAZADO']
        motivos_rechazo = df_rechazados_detalle['Motivo_Rechazo'].value_counts()
        for motivo, cantidad in motivos_rechazo.items():
            print(f"  │  • {motivo}: {cantidad}")
        print("  └─────────────────────────────────────────────────────")
        print()
    
    if errores > 0:
        print("  ┌─ Detalle de Errores")
        df_errores = df_resultados[df_resultados['Estado'] == 'ERROR']
        motivos_error = df_errores['Motivo_Rechazo'].value_counts()
        for motivo, cantidad in motivos_error.items():
            print(f"  │  • {motivo}: {cantidad}")
        print("  └─────────────────────────────────────────────────────")
        print()


def generar_csv(resultados, archivo_base):
    """Genera archivos CSV adicionales"""
    df_resultados = pd.DataFrame(resultados)
    
    csv_principal = archivo_base.replace('.xlsx', '_detalle.csv')
    df_resultados.to_csv(csv_principal, index=False, encoding='utf-8-sig')
    
    df_rechazados = df_resultados[df_resultados['Estado'].isin(['RECHAZADO', 'ERROR'])]
    if not df_rechazados.empty:
        csv_rechazados = archivo_base.replace('.xlsx', '_rechazados.csv')
        df_rechazados.to_csv(csv_rechazados, index=False, encoding='utf-8-sig')
    
    print(f"  📄 CSV generado: {os.path.basename(csv_principal)}")
    logger.info(f"CSV generado: {csv_principal}")


# ==================== FILTROS Y SELECCIÓN ====================

def seleccionar_periodos(df):
    """Permite seleccionar qué periodos procesar"""
    periodos = df['periodo_nombre'].unique()
    
    if len(periodos) == 1:
        # Solo hay un periodo, no preguntar
        return df
    
    print("\n┌─ Periodos Disponibles")
    print("│")
    for i, periodo in enumerate(periodos, 1):
        count = len(df[df['periodo_nombre'] == periodo])
        print(f"│  [{i}] {periodo} ({count} registros)")
    print("│")
    print("│  [0] Procesar todos")
    print("└─────────────────────────────────────────────────────────")
    
    seleccion = input("\n→ Seleccione periodo(s) (separados por coma) o 0 para todos: ").strip()
    
    if seleccion == '0' or not seleccion:
        logger.info("Procesando todos los periodos")
        return df
    
    try:
        indices = [int(x.strip()) - 1 for x in seleccion.split(',')]
        periodos_seleccionados = [periodos[i] for i in indices if 0 <= i < len(periodos)]
        df_filtrado = df[df['periodo_nombre'].isin(periodos_seleccionados)]
        
        print(f"\n✅ {len(df_filtrado)} registros seleccionados de {len(periodos_seleccionados)} periodo(s)")
        logger.info(f"Periodos seleccionados: {periodos_seleccionados}")
        return df_filtrado
    except:
        print("\n❌ Selección inválida, procesando todos")
        logger.warning("Selección de periodo inválida, procesando todos")
        return df


# ==================== MENÚ PRINCIPAL ====================

def menu_principal():
    """Menú principal del sistema de SUPLETORIOS"""
    # Banner principal
    print("\n")
    print("╔" + "═" * 58 + "╗")
    print("║" + " " * 58 + "║")
    print("║" + "  🚀 SISTEMA DE SUPLETORIOS - PREGRADO VIRTUAL  ".center(58) + "║")
    print("║" + "  [VERSIÓN OPTIMIZADA]".center(58) + "║")
    print("║" + " " * 58 + "║")
    print("╚" + "═" * 58 + "╝")
    
    logger.info("="*60)
    logger.info("Sistema iniciado")
    
    # Validar token primero
    if not validar_token_canvas():
        print("\n⚠️  Configure su Access_Token y vuelva a intentar")
        print("   export Access_Token='su_token_aqui'\n")
        logger.error("Token no válido - Finalizando")
        sys.exit(1)
    
    # Características
    print("\n┌─ Características")
    print("│")
    print("│  ✓  Ampliación por un único día")
    print("│  ✓  Valida estudiantes matriculados")
    print("│  ✓  Rechaza si ya presentó")
    print("│  ✓  Verifica intentos disponibles")
    print("│  ✓  Sistema de logs y recuperación")
    print("│  ✓  Procesamiento paralelo optimizado")
    print("│")
    print("└─────────────────────────────────────────────────────────")
    
    print(f"\n📂 Directorio: {SCRIPT_DIR}")
    print(f"📝 Log: supletorios.log")
    
    # Archivos disponibles
    archivos_xlsx = [f for f in os.listdir(SCRIPT_DIR) if f.endswith('.xlsx') and not f.startswith('~')]
    if archivos_xlsx:
        print(f"\n📊 Archivos Excel encontrados: {len(archivos_xlsx)}")
        for i, archivo in enumerate(archivos_xlsx[:5], 1):
            ruta_completa = os.path.join(SCRIPT_DIR, archivo)
            tamaño = os.path.getsize(ruta_completa) / 1024
            print(f"   {i}. {archivo} ({tamaño:.1f} KB)")
        if len(archivos_xlsx) > 5:
            print(f"   ... y {len(archivos_xlsx) - 5} más")
    else:
        print("\n⚠️  No hay archivos Excel en el directorio")
    
    # Verificar si hay checkpoint
    checkpoint = cargar_checkpoint()
    if checkpoint:
        print(f"\n💾 Checkpoint encontrado:")
        print(f"   Archivo: {os.path.basename(checkpoint['archivo'])}")
        print(f"   Progreso: {checkpoint['indice']} registros procesados")
        print(f"   Fecha: {checkpoint['timestamp']}")
        
        recuperar = input("\n¿Desea recuperar el procesamiento? (s/n): ").strip().lower()
        if recuperar in ['s', 'si', 'sí', 'y', 'yes']:
            # Implementar recuperación aquí si se necesita
            print("   (Función de recuperación en desarrollo)")
            eliminar_checkpoint()
    
    while True:
        # Menú de opciones
        print("\n" + "─" * 60)
        print("\n  [1] 🔍 Modo Simulación (prueba sin cambios)")
        print("  [2] ⚡ Modo Ejecución (aplicar supletorios)")
        print("  [3] 📊 Ver estadísticas del log")
        print("  [4] 🚪 Salir")
        print("\n" + "─" * 60)
        
        opcion = input("\n→ Seleccione una opción: ").strip()
        
        if opcion == '1':
            print("\n" + "═" * 60)
            print("  MODO SIMULACIÓN ACTIVADO".center(60))
            print("═" * 60)
            logger.info("Modo simulación seleccionado")
            procesar_flujo(modo_simulacion=True)
        
        elif opcion == '2':
            print("\n" + "═" * 60)
            print("  MODO EJECUCIÓN ACTIVADO".center(60))
            print("═" * 60)
            logger.info("Modo ejecución seleccionado")
            procesar_flujo(modo_simulacion=False)
        
        elif opcion == '3':
            mostrar_estadisticas_log()
        
        elif opcion == '4':
            print("\n┌─────────────────────────────────────────────────────────┐")
            print("│                 👋 ¡Hasta luego!                        │")
            print("└─────────────────────────────────────────────────────────┘\n")
            logger.info("Sistema finalizado")
            logger.info("="*60)
            break
        
        else:
            print("\n❌ Opción no válida. Intente de nuevo.")


def mostrar_estadisticas_log():
    """Muestra estadísticas del archivo de log"""
    log_file = os.path.join(SCRIPT_DIR, 'supletorios.log')
    
    if not os.path.exists(log_file):
        print("\n⚠️  No existe archivo de log\n")
        return
    
    try:
        with open(log_file, 'r', encoding='utf-8') as f:
            lineas = f.readlines()
        
        total_lineas = len(lineas)
        errores = sum(1 for l in lineas if '| ERROR' in l)
        warnings = sum(1 for l in lineas if '| WARNING' in l)
        info = sum(1 for l in lineas if '| INFO' in l)
        
        print("\n┌─ Estadísticas del Log")
        print(f"│  Total de líneas:  {total_lineas}")
        print(f"│  INFO:             {info}")
        print(f"│  WARNINGS:         {warnings}")
        print(f"│  ERRORES:          {errores}")
        print("└─────────────────────────────────────────────────────────")
        
        if errores > 0:
            print("\n  Últimos 5 errores:")
            errores_recientes = [l for l in lineas if '| ERROR' in l][-5:]
            for error in errores_recientes:
                print(f"  • {error.strip()}")
        
        print()
    
    except Exception as e:
        print(f"\n❌ Error al leer log: {e}\n")


def procesar_flujo(modo_simulacion=True):
    """Flujo completo de procesamiento de SUPLETORIOS"""
    # Solicitar archivo Excel
    print("\n┌─ Selección de Archivo")
    print("│")
    print(f"│  📂 {SCRIPT_DIR}")
    print("│")
    
    archivo_excel = input("│  Nombre del archivo Excel: ").strip()
    
    if not archivo_excel:
        print("│")
        print("└─ ❌ Debe ingresar un nombre\n")
        return
    
    if not os.path.isabs(archivo_excel):
        archivo_excel = os.path.join(SCRIPT_DIR, archivo_excel)
    
    if not os.path.exists(archivo_excel):
        print("│")
        print(f"└─ ❌ Archivo no encontrado")
        
        archivos_xlsx = [f for f in os.listdir(SCRIPT_DIR) if f.endswith('.xlsx') and not f.startswith('~')]
        if archivos_xlsx:
            print("\n   Archivos disponibles:")
            for archivo in archivos_xlsx[:10]:
                print(f"   • {archivo}")
        print()
        return
    
    print("│")
    print(f"└─ ✅ Archivo encontrado: {os.path.basename(archivo_excel)}")
    
    # Solicitar fecha
    fecha_inicio, fecha_fin = solicitar_fecha_supletorio()
    
    # Leer Excel para filtros
    try:
        df_temp = pd.read_excel(archivo_excel)
        df_temp = df_temp.dropna(subset=['sis_user_id', 'canvas_course_id', 'assignment_id', 'periodo_nombre'])
        
        # Filtrar por periodo si hay múltiples
        if 'periodo_nombre' in df_temp.columns:
            df_temp = seleccionar_periodos(df_temp)
            # Guardar temporal filtrado
            temp_file = archivo_excel.replace('.xlsx', '_filtrado_temp.xlsx')
            df_temp.to_excel(temp_file, index=False)
            archivo_excel = temp_file
    except Exception as e:
        logger.error(f"Error al filtrar periodos: {e}")
    
    # Configurar workers
    print("\n┌─ Configuración de Procesamiento")
    print("│")
    print("│  Workers disponibles:")
    print("│  [1] 1 worker  (secuencial)")
    print("│  [2] 3 workers (moderado)")
    print("│  [3] 5 workers (recomendado)")
    print("│  [4] 10 workers (rápido)")
    print("│")
    print("└─────────────────────────────────────────────────────────")
    
    worker_opcion = input("\n→ Seleccione opción (Enter = 5 workers): ").strip()
    
    workers_map = {'1': 1, '2': 3, '3': 5, '4': 10}
    num_workers = workers_map.get(worker_opcion, 5)
    
    print(f"\n✅ Configurado con {num_workers} worker(s)")
    logger.info(f"Configuración: {num_workers} workers")
    
    # Confirmar antes de procesar en modo ejecución
    if not modo_simulacion:
        print("\n╔" + "═" * 58 + "╗")
        print("║" + "  ⚠️  ADVERTENCIA: MODO EJECUCIÓN".ljust(60) + "║")
        print("╠" + "═" * 58 + "╣")
        print("║  Se aplicarán cambios REALES en Canvas:".ljust(60) + "║")
        print("║".ljust(60) + "║")
        print("║  • Crear overrides con fechas de supletorio".ljust(60) + "║")
        print("║  • Los estudiantes podrán presentar".ljust(60) + "║")
        print("║  • Solo si tienen intentos disponibles".ljust(60) + "║")
        print("╚" + "═" * 58 + "╝")
        
        confirmacion = input("\n→ Escriba 'CONFIRMAR' para continuar: ").strip()
        if confirmacion != 'CONFIRMAR':
            print("\n⚠️  Proceso cancelado\n")
            logger.info("Proceso cancelado por el usuario")
            return
    
    # Procesar Excel
    inicio_tiempo = time.time()
    resultados = procesar_excel_completo(archivo_excel, fecha_inicio, fecha_fin, modo_simulacion, num_workers)
    tiempo_total = time.time() - inicio_tiempo
    
    if resultados:
        # Generar informes
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        archivo_salida = os.path.join(SCRIPT_DIR, f"informe_supletorios_{timestamp}.xlsx")
        
        generar_informe_excel(resultados, archivo_salida)
        
        # Preguntar si quiere CSV
        csv_opcion = input("\n¿Generar también archivos CSV? (s/n): ").strip().lower()
        if csv_opcion in ['s', 'si', 'sí', 'y', 'yes']:
            generar_csv(resultados, archivo_salida)
        
        print(f"\n  ⏱️  Tiempo total: {tiempo_total:.1f} segundos")
        logger.info(f"Tiempo de procesamiento: {tiempo_total:.1f} segundos")
        
        print("\n╔" + "═" * 58 + "╗")
        print("║" + "  ✅ PROCESO COMPLETADO".ljust(60) + "║")
        print("╚" + "═" * 58 + "╝\n")
    
    # Limpiar archivo temporal si existe
    temp_file = archivo_excel.replace('.xlsx', '_filtrado_temp.xlsx')
    if os.path.exists(temp_file) and '_filtrado_temp' in temp_file:
        try:
            os.remove(temp_file)
        except:
            pass


# ==================== EJECUCIÓN PRINCIPAL ====================

if __name__ == "__main__":
    try:
        menu_principal()
    except KeyboardInterrupt:
        print("\n\n⚠️  Proceso interrumpido por el usuario")
        logger.warning("Proceso interrumpido por Ctrl+C")
        print("💾 El progreso se guardó en checkpoint\n")
    except Exception as e:
        print(f"\n❌ Error crítico: {e}")
        logger.critical(f"Error crítico: {e}")
        print("📝 Revise el archivo supletorios.log para más detalles\n")
        sys.exit(1)