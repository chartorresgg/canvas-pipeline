import requests
import os
import sys
import pandas as pd
from datetime import datetime, timedelta
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = "1"
HEADERS = {"Authorization": f"Bearer {Access_Token}"}

# Obtener el directorio donde está el script
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ==================== SISTEMA DE CACHÉ ====================
_cache_estudiantes = {}
_cache_cursos = {}
_cache_actividades = {}
_cache_submissions = {}

def limpiar_cache():
    """Limpia el caché entre ejecuciones"""
    global _cache_estudiantes, _cache_cursos, _cache_actividades, _cache_submissions
    _cache_estudiantes = {}
    _cache_cursos = {}
    _cache_actividades = {}
    _cache_submissions = {}

# ==================== FUNCIONES DE API ====================

def obtener_estudiante_matriculado_en_curso(sis_user_id, course_id):
    """
    Busca un estudiante por su SIS_ID verificando que esté matriculado en el curso específico
    Retorna: (usuario_info, enrollment_info) o (None, None) si no está matriculado
    """
    cache_key = f"{sis_user_id}_{course_id}"
    
    if cache_key in _cache_estudiantes:
        return _cache_estudiantes[cache_key]
    
    url = f"{API_URL}courses/{course_id}/enrollments"
    params = {
        "type[]": "StudentEnrollment",
        "state[]": ["active", "invited", "completed"],
        "per_page": 100
    }
    
    try:
        # Buscar en todas las páginas de matriculados
        while url:
            response = requests.get(url, headers=HEADERS, params=params, timeout=10)
            if response.status_code == 200:
                enrollments = response.json()
                
                # Buscar el estudiante por sis_user_id
                for enrollment in enrollments:
                    user = enrollment.get('user', {})
                    if user.get('sis_user_id') == str(sis_user_id):
                        # Encontrado - guardar en caché
                        resultado = (user, enrollment)
                        _cache_estudiantes[cache_key] = resultado
                        return resultado
                
                # Paginación
                if 'next' in response.links:
                    url = response.links['next']['url']
                    params = {}
                else:
                    url = None
            else:
                print(f"   ⚠️  Error al obtener enrollments: {response.status_code}")
                break
        
        # No encontrado
        _cache_estudiantes[cache_key] = (None, None)
        return None, None
        
    except requests.exceptions.RequestException as e:
        print(f"   ⚠️  Error de conexión: {str(e)}")
        return None, None


def obtener_curso_info(course_id):
    """
    Obtiene información básica de un curso (con caché)
    """
    if course_id in _cache_cursos:
        return _cache_cursos[course_id]
    
    url = f"{API_URL}courses/{course_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            curso = response.json()
            _cache_cursos[course_id] = curso
            return curso
        else:
            return None
    except requests.exceptions.RequestException:
        return None


def obtener_actividad_info(course_id, assignment_id):
    """
    Obtiene información de una actividad (con caché)
    Si falla con assignment_id, intenta buscar por quiz_id
    """
    cache_key = f"{course_id}_{assignment_id}"
    
    if cache_key in _cache_actividades:
        return _cache_actividades[cache_key]
    
    # Primero intentar como assignment_id
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            actividad = response.json()
            _cache_actividades[cache_key] = actividad
            print(f"   ✓ Actividad encontrada como assignment_id: {assignment_id}")
            return actividad
        else:
            print(f"   ⚠ No encontrada como assignment_id (status: {response.status_code})")
    except requests.exceptions.RequestException as e:
        print(f"   ⚠ Error buscando como assignment: {e}")
    
    # Si falla, buscar por quiz_id
    try:
        url_quiz = f"{API_URL}courses/{course_id}/quizzes/{assignment_id}"
        print(f"   → Buscando como quiz_id: {assignment_id}")
        response = requests.get(url_quiz, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            quiz_data = response.json()
            # Obtener el assignment_id del quiz
            assignment_id_real = quiz_data.get('assignment_id')
            print(f"   ✓ Quiz encontrado. Assignment_id real: {assignment_id_real}")
            if assignment_id_real:
                url_assignment = f"{API_URL}courses/{course_id}/assignments/{assignment_id_real}"
                response_assignment = requests.get(url_assignment, headers=HEADERS, timeout=10)
                if response_assignment.status_code == 200:
                    actividad = response_assignment.json()
                    _cache_actividades[cache_key] = actividad
                    print(f"   ✓ Actividad del quiz obtenida exitosamente")
                    return actividad
        else:
            print(f"   ⚠ No encontrada como quiz_id (status: {response.status_code})")
    except requests.exceptions.RequestException as e:
        print(f"   ⚠ Error buscando como quiz: {e}")
    
    print(f"   ✗ Actividad no encontrada por ningún método")
    return None


def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    Obtiene la información de submission de un estudiante (con caché)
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
            return None
    except requests.exceptions.RequestException:
        return None


def validar_puede_ampliar(submission):
    """
    Determina si un estudiante puede recibir ampliación
    Regla: NO ampliar si tiene al menos un intento realizado
    La calificación NO importa, solo los intentos
    """
    # Si no existe submission, puede ampliar
    if not submission:
        return True, "Sin intentos previos"
    
    attempt = submission.get('attempt') or 0  # Si es None, usar 0
    
    # ÚNICA VALIDACIÓN: Si tiene intentos realizados
    if attempt > 0:
        return False, f"Ya tiene {attempt} intento(s) realizado(s)"
    
    # Si tiene 0 intentos, puede ampliar (aunque tenga calificación)
    return True, "Sin intentos previos (0 intentos)"


def crear_override_actividad(course_id, assignment_id, student_id, fecha_inicio, fecha_fin, student_name):
    """
    Crea o actualiza un override para extender las fechas de una actividad a un estudiante
    """
    # Primero buscar si existe un override para este estudiante
    url_get = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    
    override_existente_id = None
    try:
        response = requests.get(url_get, headers=HEADERS, timeout=10)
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
            "title": f"Ampliación - {student_name}",
            "due_at": fecha_fin,
            "unlock_at": fecha_inicio,
            "lock_at": fecha_fin
        }
    }
    
    try:
        if override_existente_id:
            # Actualizar override existente
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_existente_id}"
            response = requests.put(url, headers=HEADERS, json=payload, timeout=10)
            
            if response.status_code == 200:
                override_data = response.json()
                return True, override_data.get('id'), None
            else:
                error_msg = f"Error API {response.status_code}: {response.text}"
                return False, None, error_msg
        else:
            # Crear nuevo override
            url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
            response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
            
            if response.status_code == 201:
                override_data = response.json()
                return True, override_data.get('id'), None
            else:
                error_msg = f"Error API {response.status_code}: {response.text}"
                return False, None, error_msg
            
    except requests.exceptions.RequestException as e:
        return False, None, f"Error de conexión: {str(e)}"


# ==================== PROCESAMIENTO DE EXCEL ====================

def validar_excel(archivo_path):
    """
    Valida que el archivo Excel tenga las columnas requeridas
    """
    try:
        df = pd.read_excel(archivo_path)
        
        columnas_requeridas = ['sis_user_id', 'canvas_course_id', 'assignment_id', 'periodo_nombre']
        columnas_faltantes = [col for col in columnas_requeridas if col not in df.columns]
        
        if columnas_faltantes:
            print(f"❌ Error: Faltan las siguientes columnas en el Excel:")
            for col in columnas_faltantes:
                print(f"   - {col}")
            return False, None
        
        # Validar que no haya filas vacías en columnas críticas
        filas_invalidas = df[df[columnas_requeridas].isnull().any(axis=1)]
        if not filas_invalidas.empty:
            print(f"⚠️  Advertencia: Se encontraron {len(filas_invalidas)} fila(s) con datos faltantes")
            print("   Estas filas serán ignoradas durante el procesamiento")
        
        return True, df
        
    except FileNotFoundError:
        print(f"❌ Error: No se encontró el archivo '{archivo_path}'")
        return False, None
    except Exception as e:
        print(f"❌ Error al leer el archivo: {str(e)}")
        return False, None


def solicitar_fechas_ampliacion():
    """
    Solicita las fechas de inicio y fin de la ampliación
    """
    print("\n📅 CONFIGURACIÓN DE FECHAS DE AMPLIACIÓN")
    print("=" * 60)
    
    while True:
        try:
            fecha_inicio_str = input("Fecha de inicio (DD/MM/YYYY): ").strip()
            fecha_inicio = datetime.strptime(fecha_inicio_str, "%d/%m/%Y").replace(hour=0, minute=0, second=0)
            break
        except ValueError:
            print("❌ Formato incorrecto. Use DD/MM/YYYY (ejemplo: 25/01/2025)")
    
    while True:
        try:
            fecha_fin_str = input("Fecha de vencimiento (DD/MM/YYYY): ").strip()
            fecha_fin = datetime.strptime(fecha_fin_str, "%d/%m/%Y").replace(hour=23, minute=55, second=0)
            break
        except ValueError:
            print("❌ Formato incorrecto. Use DD/MM/YYYY (ejemplo: 28/01/2025)")
    
    # Validar que fecha_fin sea posterior a fecha_inicio
    if fecha_fin <= fecha_inicio:
        print("⚠️  Advertencia: La fecha de fin debe ser posterior a la fecha de inicio")
        print("   Ajustando fecha de fin automáticamente...")
        fecha_fin = fecha_inicio + timedelta(days=3)
        fecha_fin = fecha_fin.replace(hour=23, minute=55, second=0)
    
    print(f"\n✅ Fechas configuradas:")
    print(f"   🟢 Inicio: {fecha_inicio.strftime('%d/%m/%Y %H:%M')}")
    print(f"   🔴 Vencimiento: {fecha_fin.strftime('%d/%m/%Y %H:%M')}")
    print(f"   🔴 Bloqueo: {fecha_fin.strftime('%d/%m/%Y %H:%M')}")
    
    return fecha_inicio.isoformat(), fecha_fin.isoformat()


def procesar_registro(registro, fecha_inicio, fecha_fin, modo_simulacion=False):
    """
    Procesa un registro individual del Excel
    Retorna un diccionario con el resultado
    """
    resultado = {
        'Periodo': registro.get('periodo_nombre', 'N/A'),
        'Curso_ID': registro['canvas_course_id'],
        'Curso_Nombre': None,
        'Actividad_ID': registro['assignment_id'],
        'Actividad_Nombre': None,
        'SIS_User_ID': registro['sis_user_id'],
        'Canvas_User_ID': None,
        'Estado_Matricula': None,
        'Estado': None,
        'Motivo_Rechazo': None,
        'Intentos_Realizados_Antes': None,
        'Intentos_Disponibles_Antes': None,
        'Intentos_Disponibles_Despues': None,
        'Fecha_Inicio_Ampliacion': fecha_inicio,
        'Fecha_Vencimiento': fecha_fin,
        'Fecha_Bloqueo': fecha_fin,
        'Override_ID': None,
        'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    # 1. Verificar curso primero (más eficiente)
    curso = obtener_curso_info(registro['canvas_course_id'])
    if not curso:
        resultado['Estado'] = 'ERROR'
        resultado['Motivo_Rechazo'] = 'Curso no encontrado o inaccesible'
        return resultado
    
    resultado['Curso_Nombre'] = curso.get('name', 'N/A')
    
    # Verificar estado del curso
    workflow_state = curso.get('workflow_state', 'available')
    if workflow_state not in ['available', 'unpublished']:
        resultado['Estado'] = 'ERROR'
        resultado['Motivo_Rechazo'] = f'Curso en estado: {workflow_state}'
        return resultado
    
    # 2. Buscar estudiante MATRICULADO en el curso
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
    
    # Validar estado de matrícula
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
    
    # Usar el assignment_id REAL de la actividad (importante para quizzes)
    assignment_id_real = actividad.get('id')
    
    # 4. Obtener submission y validar
    submission = obtener_submission_estudiante(
        registro['canvas_course_id'],
        assignment_id_real,  # Usar el ID real
        estudiante['id']
    )
    
    if not submission:
        resultado['Estado'] = 'ERROR'
        resultado['Motivo_Rechazo'] = 'No se pudo obtener información de submission'
        return resultado
    
    # Registrar intentos
    resultado['Intentos_Realizados_Antes'] = submission.get('attempt', 0)
    
    # Calcular intentos disponibles
    allowed_attempts = actividad.get('allowed_attempts', -1)
    intentos_extras = submission.get('extra_attempts', 0)
    intentos_realizados = submission.get('attempt', 0)
    
    if allowed_attempts == -1:
        resultado['Intentos_Disponibles_Antes'] = 'Ilimitado'
    else:
        intentos_totales = allowed_attempts + intentos_extras
        intentos_disponibles = max(0, intentos_totales - intentos_realizados)
        resultado['Intentos_Disponibles_Antes'] = intentos_disponibles
    
    # 5. Validar si puede ampliar
    puede_ampliar, motivo = validar_puede_ampliar(submission)
    
    if not puede_ampliar:
        resultado['Estado'] = 'RECHAZADO'
        resultado['Motivo_Rechazo'] = motivo
        resultado['Intentos_Disponibles_Despues'] = resultado['Intentos_Disponibles_Antes']
        return resultado
    
    # 6. Crear override (si no es simulación)
    if modo_simulacion:
        resultado['Estado'] = 'SIMULADO - OK'
        resultado['Motivo_Rechazo'] = None
        resultado['Intentos_Disponibles_Despues'] = resultado['Intentos_Disponibles_Antes']
        return resultado
    
    exito, override_id, error_msg = crear_override_actividad(
        registro['canvas_course_id'],
        assignment_id_real,  # Usar el ID real, no el del Excel
        estudiante['id'],
        fecha_inicio,
        fecha_fin,
        estudiante['name']
    )
    
    if exito:
        resultado['Estado'] = 'EXITOSO'
        resultado['Override_ID'] = override_id
        resultado['Intentos_Disponibles_Despues'] = resultado['Intentos_Disponibles_Antes']
    else:
        resultado['Estado'] = 'ERROR'
        resultado['Motivo_Rechazo'] = error_msg
        resultado['Intentos_Disponibles_Despues'] = resultado['Intentos_Disponibles_Antes']
    
    return resultado


def procesar_excel_completo(archivo_path, fecha_inicio, fecha_fin, modo_simulacion=False):
    """
    Procesa todo el archivo Excel y genera reporte
    """
    print(f"\n{'='*60}")
    if modo_simulacion:
        print("🔍 MODO SIMULACIÓN - No se realizarán cambios en Canvas")
    else:
        print("⚡ MODO EJECUCIÓN - Se aplicarán las ampliaciones")
    print(f"{'='*60}")
    
    # Validar y leer Excel
    valido, df = validar_excel(archivo_path)
    if not valido:
        return None
    
    # Limpiar filas con datos faltantes
    columnas_requeridas = ['sis_user_id', 'canvas_course_id', 'assignment_id', 'periodo_nombre']
    df_limpio = df.dropna(subset=columnas_requeridas)
    
    total_registros = len(df_limpio)
    registros_descartados = len(df) - total_registros
    
    print(f"\n📊 RESUMEN DEL ARCHIVO:")
    print(f"   Total de registros: {len(df)}")
    print(f"   Registros válidos: {total_registros}")
    if registros_descartados > 0:
        print(f"   Registros descartados: {registros_descartados}")
    
    if total_registros == 0:
        print("\n❌ No hay registros válidos para procesar")
        return None
    
    confirmacion = input(f"\n¿Desea continuar? (s/n): ").strip().lower()
    if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
        print("❌ Proceso cancelado por el usuario")
        return None
    
    # Limpiar caché
    limpiar_cache()
    
    # Procesar cada registro
    resultados = []
    print(f"\n📋 Procesando {total_registros} registro(s)...")
    print("=" * 60)
    
    for idx, row in df_limpio.iterrows():
        print(f"\n[{idx + 1}/{total_registros}] Procesando: {row['sis_user_id']} - Curso {row['canvas_course_id']} - Actividad {row['assignment_id']}")
        
        resultado = procesar_registro(row.to_dict(), fecha_inicio, fecha_fin, modo_simulacion)
        resultados.append(resultado)
        
        # Mostrar resultado inmediato
        if resultado['Estado'] == 'EXITOSO':
            print(f"   ✅ {resultado['Estado']}")
        elif resultado['Estado'] == 'SIMULADO - OK':
            print(f"   🔍 {resultado['Estado']}")
        elif resultado['Estado'] == 'RECHAZADO':
            print(f"   ⚠️  {resultado['Estado']}: {resultado['Motivo_Rechazo']}")
        else:
            print(f"   ❌ {resultado['Estado']}: {resultado['Motivo_Rechazo']}")
    
    return resultados


def generar_informe_excel(resultados, archivo_salida=None):
    """
    Genera un informe Excel con los resultados del procesamiento
    """
    if not resultados:
        print("❌ No hay resultados para generar informe")
        return
    
    # Crear DataFrame con resultados
    df_resultados = pd.DataFrame(resultados)
    
    # Generar nombre de archivo si no se proporciona
    if not archivo_salida:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        archivo_salida = f"informe_ampliacion_masiva_{timestamp}.xlsx"
    
    # Guardar en el mismo directorio del script
    if not os.path.isabs(archivo_salida):
        archivo_salida = os.path.join(SCRIPT_DIR, archivo_salida)
    
    # Crear archivo Excel con formato
    with pd.ExcelWriter(archivo_salida, engine='openpyxl') as writer:
        # Hoja principal: Detalle completo
        df_resultados.to_excel(writer, sheet_name='Detalle_Ampliaciones', index=False)
        
        # Hoja resumen por estado
        resumen_estado = df_resultados['Estado'].value_counts().reset_index()
        resumen_estado.columns = ['Estado', 'Cantidad']
        resumen_estado.to_excel(writer, sheet_name='Resumen_Estados', index=False)
        
        # Hoja resumen por periodo
        if 'Periodo' in df_resultados.columns:
            resumen_periodo = df_resultados.groupby(['Periodo', 'Estado']).size().reset_index(name='Cantidad')
            resumen_periodo.to_excel(writer, sheet_name='Resumen_Periodos', index=False)
        
        # Hoja de rechazados
        df_rechazados = df_resultados[df_resultados['Estado'].isin(['RECHAZADO', 'ERROR'])]
        if not df_rechazados.empty:
            df_rechazados.to_excel(writer, sheet_name='Rechazados_y_Errores', index=False)
    
    # Aplicar formato con openpyxl
    wb = load_workbook(archivo_salida)
    ws = wb['Detalle_Ampliaciones']
    
    # Colores según estado
    colores = {
        'EXITOSO': 'C6EFCE',      # Verde claro
        'RECHAZADO': 'FFEB9C',    # Amarillo claro
        'ERROR': 'FFC7CE',        # Rojo claro
        'SIMULADO - OK': 'B4C7E7' # Azul claro
    }
    
    # Aplicar formato a las celdas
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        estado = row[7].value  # Columna 'Estado'
        if estado in colores:
            fill = PatternFill(start_color=colores[estado], end_color=colores[estado], fill_type='solid')
            for cell in row:
                cell.fill = fill
    
    # Ajustar ancho de columnas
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
    print(f"\n{'='*60}")
    print("📊 ESTADÍSTICAS DEL PROCESAMIENTO")
    print(f"{'='*60}")
    
    total = len(resultados)
    exitosos = len(df_resultados[df_resultados['Estado'] == 'EXITOSO'])
    simulados = len(df_resultados[df_resultados['Estado'] == 'SIMULADO - OK'])
    rechazados = len(df_resultados[df_resultados['Estado'] == 'RECHAZADO'])
    errores = len(df_resultados[df_resultados['Estado'] == 'ERROR'])
    
    print(f"Total de registros procesados: {total}")
    if simulados > 0:
        print(f"✅ Simulados correctamente: {simulados}")
    if exitosos > 0:
        print(f"✅ Ampliaciones exitosas: {exitosos}")
    if rechazados > 0:
        print(f"⚠️  Rechazados (ya presentaron): {rechazados}")
    if errores > 0:
        print(f"❌ Errores: {errores}")
    
    if exitosos > 0:
        porcentaje_exito = (exitosos / total) * 100
        print(f"\n🎯 Tasa de éxito: {porcentaje_exito:.1f}%")
    
    print(f"\n📄 Informe generado exitosamente:")
    print(f"   {archivo_salida}")
    
    # Mostrar detalle de errores si existen
    if errores > 0:
        print(f"\n⚠️  DETALLE DE ERRORES:")
        df_errores = df_resultados[df_resultados['Estado'] == 'ERROR']
        motivos_error = df_errores['Motivo_Rechazo'].value_counts()
        for motivo, cantidad in motivos_error.items():
            print(f"   • {motivo}: {cantidad}")


# ==================== MENÚ PRINCIPAL ====================

def menu_principal():
    """
    Menú principal del sistema de ampliación masiva
    """
    print("\n" + "=" * 60)
    print("🚀 SISTEMA DE AMPLIACIÓN MASIVA DESDE EXCEL")
    print("=" * 60)
    print("📋 Funcionalidades:")
    print("   ✓ Ampliación individual por registro (1 estudiante = 1 override)")
    print("   ✓ Validación automática de intentos")
    print("   ✓ No amplía si el estudiante ya presentó")
    print("   ✓ Modo simulación para pruebas")
    print("   ✓ Informe detallado con colores")
    print("=" * 60)
    
    # Mostrar directorio de trabajo
    print(f"\n📁 Directorio de trabajo: {SCRIPT_DIR}")
    
    # Mostrar archivos Excel disponibles
    archivos_xlsx = [f for f in os.listdir(SCRIPT_DIR) if f.endswith('.xlsx')]
    if archivos_xlsx:
        print(f"\n📊 Archivos Excel disponibles:")
        for archivo in archivos_xlsx:
            ruta_completa = os.path.join(SCRIPT_DIR, archivo)
            tamaño = os.path.getsize(ruta_completa) / 1024  # KB
            print(f"   • {archivo} ({tamaño:.1f} KB)")
    else:
        print(f"\n⚠️  No se encontraron archivos .xlsx en el directorio")
        print(f"   Coloque su archivo Excel en: {SCRIPT_DIR}")
    
    while True:
        print("\n🎯 MENÚ DE OPCIONES")
        print("1️⃣  Procesar Excel en MODO SIMULACIÓN (sin cambios)")
        print("2️⃣  Procesar Excel en MODO EJECUCIÓN (aplicar cambios)")
        print("3️⃣  Salir")
        
        opcion = input("\nSeleccione una opción: ").strip()
        
        if opcion == '1':
            procesar_flujo(modo_simulacion=True)
        
        elif opcion == '2':
            procesar_flujo(modo_simulacion=False)
        
        elif opcion == '3':
            print("\n👋 ¡Hasta luego!")
            break
        
        else:
            print("❌ Opción no válida")


def procesar_flujo(modo_simulacion=True):
    """
    Flujo completo de procesamiento
    """
    # Solicitar archivo Excel
    print(f"\n{'='*60}")
    print("📁 SELECCIÓN DE ARCHIVO")
    print(f"{'='*60}")
    print("Ingrese el nombre del archivo Excel")
    print(f"(El archivo debe estar en: {SCRIPT_DIR})")
    print("Ejemplo: ampliaciones.xlsx")
    
    archivo_excel = input("\nArchivo: ").strip()
    
    if not archivo_excel:
        print("❌ Debe ingresar un nombre de archivo")
        return
    
    # Construir ruta completa usando el directorio del script
    if not os.path.isabs(archivo_excel):
        archivo_excel = os.path.join(SCRIPT_DIR, archivo_excel)
    
    # Validar que existe
    if not os.path.exists(archivo_excel):
        print(f"❌ El archivo no existe en: {archivo_excel}")
        print(f"\n💡 Sugerencia: Coloque el archivo en el mismo directorio del script:")
        print(f"   {SCRIPT_DIR}")
        
        # Mostrar archivos .xlsx disponibles en el directorio
        archivos_xlsx = [f for f in os.listdir(SCRIPT_DIR) if f.endswith('.xlsx')]
        if archivos_xlsx:
            print(f"\n📋 Archivos Excel disponibles en el directorio:")
            for archivo in archivos_xlsx:
                print(f"   • {archivo}")
        return
    
    # Solicitar fechas
    fecha_inicio, fecha_fin = solicitar_fechas_ampliacion()
    
    # Confirmar antes de procesar
    if not modo_simulacion:
        print(f"\n{'='*60}")
        print("⚠️  ADVERTENCIA: MODO EJECUCIÓN")
        print(f"{'='*60}")
        print("Se aplicarán cambios REALES en Canvas")
        print("Los overrides se crearán en las actividades")
        
        confirmacion = input("\n¿Está seguro de continuar? (escriba 'CONFIRMAR'): ").strip()
        if confirmacion != 'CONFIRMAR':
            print("❌ Proceso cancelado")
            return
    
    # Procesar Excel
    resultados = procesar_excel_completo(archivo_excel, fecha_inicio, fecha_fin, modo_simulacion)
    
    if resultados:
        # Generar informe
        generar_informe_excel(resultados)
        
        print(f"\n{'='*60}")
        print("✅ PROCESO COMPLETADO")
        print(f"{'='*60}")


if __name__ == "__main__":
    menu_principal()