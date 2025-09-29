import requests
import os
import pandas as pd
from datetime import datetime, timedelta

# ---------------------- CONFIGURACIÓN BASE ----------------------
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = "1"  # Reemplaza por tu ID de cuenta si es diferente
HEADERS = {"Authorization": f"Bearer {Access_Token}"}

log_ampliaciones = []

# ---------------------- FUNCIONES AUXILIARES ----------------------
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

def obtener_curso_por_id(course_id):
    """Obtiene información detallada de un curso específico"""
    url = f"{API_URL}courses/{course_id}"
    response = requests.get(url, headers=HEADERS)
    if response.status_code == 200:
        return response.json()
    return None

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
    """Busca un estudiante en el curso usando su SIS ID"""
    estudiantes = obtener_estudiantes_del_curso(course_id)
    for estudiante in estudiantes:
        if estudiante.get('sis_user_id') == sis_id:
            return estudiante
    return None

def obtener_cursos_estudiante(sis_id):
    """Obtiene todos los cursos en los que está matriculado un estudiante"""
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
    """Obtiene los cursos que están actualmente en curso para un estudiante"""
    cursos = obtener_cursos_estudiante(sis_id)
    cursos_en_curso = []
    fecha_actual = datetime.now()
    
    for curso in cursos:
        # Verificar si el curso tiene fechas definidas
        if curso.get('start_at') and curso.get('end_at'):
            try:
                fecha_inicio = datetime.fromisoformat(curso['start_at'].replace('Z', '+00:00'))
                fecha_fin = datetime.fromisoformat(curso['end_at'].replace('Z', '+00:00'))
                
                # Verificar si el curso está en progreso
                if fecha_inicio <= fecha_actual <= fecha_fin:
                    cursos_en_curso.append(curso)
            except:
                continue
    
    return cursos_en_curso

def obtener_actividad_para_estudiante(course_id, assignment_id, student_id):
    """Obtiene información específica de una actividad para un estudiante"""
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    params = {"include": ["overrides"]}
    
    response = requests.get(url, headers=HEADERS, params=params)
    if response.status_code == 200:
        assignment = response.json()
        
        # Buscar si hay overrides específicos para el estudiante
        for override in assignment.get('overrides', []):
            if 'student_ids' in override and student_id in override['student_ids']:
                return {
                    'name': assignment['name'],
                    'unlock_at': override.get('unlock_at', assignment.get('unlock_at')),
                    'due_at': override.get('due_at', assignment.get('due_at')),
                    'lock_at': override.get('lock_at', assignment.get('lock_at'))
                }
        
        # Si no hay override específico, usar las fechas generales
        return {
            'name': assignment['name'],
            'unlock_at': assignment.get('unlock_at'),
            'due_at': assignment.get('due_at'),
            'lock_at': assignment.get('lock_at')
        }
    
    return None

def convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False):
    """Convierte fecha de formato DD/MM/YYYY a formato ISO 8601"""
    try:
        fecha_dt = datetime.strptime(fecha_str, "%d/%m/%Y")
        if es_fecha_inicio:
            fecha_dt = fecha_dt.replace(hour=0, minute=0, second=0)
        else:
            fecha_dt = fecha_dt.replace(hour=23, minute=55, second=0)
        return fecha_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        print(f"❌ Error: Formato de fecha incorrecto. Use DD/MM/YYYY")
        return None

def formatear_fecha_legible(fecha_iso):
    """Convierte fecha ISO a formato legible"""
    if not fecha_iso:
        return "No definida"
    try:
        fecha_dt = datetime.fromisoformat(fecha_iso.replace('Z', '+00:00'))
        return fecha_dt.strftime("%d/%m/%Y %H:%M")
    except:
        return "Fecha inválida"

def extender_actividad_estudiante(course_id, assignment_id, user_id, fecha_inicio_iso, fecha_fin_iso, actividad_nombre, estudiante_info):
    """Extiende una actividad para un estudiante específico"""
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
    payload = {
        "assignment_override[student_ids][]": user_id,
        "assignment_override[unlock_at]": fecha_inicio_iso,
        "assignment_override[due_at]": fecha_fin_iso,
        "assignment_override[lock_at]": fecha_fin_iso
    }
    
    response = requests.post(url, headers=HEADERS, data=payload)
    if response.status_code in [200, 201]:
        print(f"✅ Estudiante {estudiante_info['name']} ({estudiante_info['sis_user_id']}) - Actividad '{actividad_nombre}' extendida hasta {fecha_fin_iso}")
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
            "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        return True
    else:
        print(f"❌ Error al extender actividad {assignment_id} para estudiante {estudiante_info['name']}: {response.status_code}")
        print(f"   ▶️ Detalles: {response.text}")
        return False

def parsear_linea_actividad(linea):
    """Parsea una línea con formato: Tipo|Nombre|FechaInicio|FechaFin"""
    partes = linea.split('|')
    if len(partes) != 4:
        return None
    
    return {
        'tipo': partes[0].strip(),
        'nombre': partes[1].strip(),
        'fecha_inicio': partes[2].strip(),
        'fecha_fin': partes[3].strip()
    }

# ---------------------- ENTRADAS ----------------------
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
    """Solicita una fecha en formato DD/MM/YYYY"""
    while True:
        fecha_str = input(f"📅 Ingrese la fecha {tipo_fecha} (formato DD/MM/YYYY, ej: 11/09/2025): ").strip()
        if convertir_fecha_dd_mm_yyyy_a_iso(fecha_str):
            return fecha_str
        print("❌ Por favor ingrese la fecha en el formato correcto DD/MM/YYYY")

# ---------------------- NUEVA FUNCIONALIDAD 1: AMPLIACIÓN CON FORMATO ESPECÍFICO ----------------------
def flujo_ampliacion_formato_especifico():
    """Nueva funcionalidad para ampliar actividades con formato específico de manera GENERAL"""
    print("\n🎯 AMPLIACIÓN GENERAL DE ACTIVIDADES CON FORMATO ESPECÍFICO")
    print("=" * 60)
    print("ℹ️  Esta opción modifica las fechas de las actividades para TODOS los estudiantes matriculados")
    
    # Solicitar cursos
    curso_ids = entrada_lista_vertical("📘 Ingrese IDs de cursos (uno por línea, ENTER para terminar):")
    if not curso_ids:
        print("⚠️ No se ingresaron cursos.")
        return
    
    # Solicitar actividades con formato específico
    print("\n✏️ Ingrese las actividades con el formato:")
    print("Tipo|Nombre de la actividad|Fecha inicio ISO|Fecha fin ISO")
    print("Ejemplo: Quiz|Unidad 1 - Evaluacion diagnostica|2025-08-30T05:00:00Z|2025-09-17T04:55:59Z")
    print("Presione ENTER en línea vacía para terminar:")
    
    actividades_formato = []
    while True:
        linea = input()
        if linea.strip() == "":
            break
        actividad_parseada = parsear_linea_actividad(linea.strip())
        if actividad_parseada:
            actividades_formato.append(actividad_parseada)
        else:
            print("❌ Formato incorrecto. Use: Tipo|Nombre|FechaInicio|FechaFin")
    
    if not actividades_formato:
        print("⚠️ No se ingresaron actividades válidas.")
        return
    
    print(f"\n🔄 Procesando {len(actividades_formato)} actividades en {len(curso_ids)} cursos...")
    print("⚠️  IMPORTANTE: Las fechas se aplicarán de manera GENERAL a todos los estudiantes")
    
    # Confirmar antes de proceder
    confirmacion = input("\n❓ ¿Confirma que desea proceder con la ampliación general? (s/n): ").strip().lower()
    if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
        print("❌ Ampliación cancelada.")
        return
    
    extensiones_exitosas = 0
    extensiones_fallidas = 0
    
    for curso_id in curso_ids:
        print(f"\n📘 Procesando curso {curso_id}...")
        
        # Obtener todas las actividades del curso
        todas_actividades = obtener_actividades_canvas(curso_id)
        
        for actividad_formato in actividades_formato:
            # Buscar la actividad por nombre
            actividad_encontrada = None
            for actividad in todas_actividades:
                if actividad_formato['nombre'].lower() in actividad['name'].lower():
                    actividad_encontrada = actividad
                    break
            
            if not actividad_encontrada:
                print(f"⚠️ Actividad '{actividad_formato['nombre']}' no encontrada en curso {curso_id}")
                extensiones_fallidas += 1
                continue
            
            print(f"📋 Extendiendo actividad de manera GENERAL: {actividad_encontrada['name']}")
            print(f"   🕒 Desde: {actividad_formato['fecha_inicio']}")
            print(f"   🕒 Hasta: {actividad_formato['fecha_fin']}")
            
            # Aplicar extensión general a la actividad
            if extender_actividad_general(
                curso_id, 
                actividad_encontrada['id'], 
                actividad_formato['fecha_inicio'], 
                actividad_formato['fecha_fin'], 
                actividad_encontrada['name']
            ):
                extensiones_exitosas += 1
            else:
                extensiones_fallidas += 1
    
    print(f"\n📊 RESUMEN DEL PROCESO:")
    print(f"   ✅ Extensiones exitosas: {extensiones_exitosas}")
    print(f"   ❌ Extensiones fallidas: {extensiones_fallidas}")
    print(f"   ℹ️  Las fechas se aplicaron de manera GENERAL a todos los estudiantes")

# ---------------------- NUEVA FUNCIONALIDAD 2: AMPLIACIÓN PARA UN SOLO ESTUDIANTE ----------------------
def flujo_ampliacion_estudiante_individual():
    """Nueva funcionalidad para ampliar actividades a un estudiante específico"""
    print("\n👤 AMPLIACIÓN PARA UN ESTUDIANTE ESPECÍFICO")
    print("=" * 60)
    
    # Solicitar SIS ID del estudiante
    sis_id = input("🆔 Ingrese la identificación SIS del estudiante: ").strip()
    if not sis_id:
        print("❌ Debe ingresar un SIS ID válido.")
        return
    
    # Obtener cursos en curso del estudiante
    print(f"🔍 Buscando cursos en curso para el estudiante {sis_id}...")
    cursos_en_curso = obtener_cursos_en_curso(sis_id)
    
    if not cursos_en_curso:
        print(f"⚠️ El estudiante {sis_id} no tiene cursos activos actualmente.")
        return
    
    # Mostrar cursos disponibles
    print(f"\n📚 CURSOS ACTIVOS ({len(cursos_en_curso)}):")
    for i, curso in enumerate(cursos_en_curso, 1):
        fecha_inicio = formatear_fecha_legible(curso.get('start_at'))
        fecha_fin = formatear_fecha_legible(curso.get('end_at'))
        print(f"{i}. {curso['name']} (ID: {curso['id']})")
        print(f"   📅 Período: {fecha_inicio} - {fecha_fin}")
    
    # Seleccionar curso
    while True:
        try:
            seleccion = int(input(f"\n🎯 Seleccione un curso (1-{len(cursos_en_curso)}): "))
            if 1 <= seleccion <= len(cursos_en_curso):
                curso_seleccionado = cursos_en_curso[seleccion - 1]
                break
            else:
                print(f"❌ Seleccione un número entre 1 y {len(cursos_en_curso)}")
        except ValueError:
            print("❌ Ingrese un número válido")
    
    print(f"\n📘 Curso seleccionado: {curso_seleccionado['name']}")
    
    # Obtener actividades del curso
    actividades = obtener_actividades_canvas(curso_seleccionado['id'])
    if not actividades:
        print("⚠️ No se encontraron actividades en este curso.")
        return
    
    # Obtener información del estudiante en el curso
    estudiante_info = buscar_estudiante_por_sis_id(curso_seleccionado['id'], sis_id)
    if not estudiante_info:
        print(f"❌ Error: El estudiante no se encuentra en el curso seleccionado.")
        return
    
    # Mostrar actividades disponibles
    print(f"\n📋 ACTIVIDADES DISPONIBLES ({len(actividades)}):")
    for i, actividad in enumerate(actividades, 1):
        # Obtener fechas específicas para el estudiante
        info_actividad = obtener_actividad_para_estudiante(
            curso_seleccionado['id'], 
            actividad['id'], 
            estudiante_info['id']
        )
        
        unlock_at = formatear_fecha_legible(info_actividad.get('unlock_at')) if info_actividad else "No definida"
        due_at = formatear_fecha_legible(info_actividad.get('due_at')) if info_actividad else "No definida"
        
        print(f"{i}. {actividad['name']}")
        print(f"   🟢 Disponible desde: {unlock_at}")
        print(f"   🔴 Fecha límite: {due_at}")
    
    # Seleccionar actividades a ampliar
    print(f"\n🎯 Seleccione las actividades a ampliar (separadas por comas, ej: 1,3,5):")
    print("   O escriba 'todas' para seleccionar todas las actividades")
    
    seleccion_input = input("Actividades: ").strip()
    
    if seleccion_input.lower() == 'todas':
        actividades_seleccionadas = actividades
    else:
        try:
            indices = [int(x.strip()) for x in seleccion_input.split(',')]
            actividades_seleccionadas = []
            for indice in indices:
                if 1 <= indice <= len(actividades):
                    actividades_seleccionadas.append(actividades[indice - 1])
                else:
                    print(f"⚠️ Índice {indice} fuera de rango, ignorado.")
        except ValueError:
            print("❌ Formato incorrecto. Use números separados por comas.")
            return
    
    if not actividades_seleccionadas:
        print("❌ No se seleccionaron actividades válidas.")
        return
    
    # Solicitar fechas de ampliación
    print(f"\n📅 FECHAS DE AMPLIACIÓN")
    fecha_inicio_str = solicitar_fecha_dd_mm_yyyy("de inicio")
    fecha_fin_str = solicitar_fecha_dd_mm_yyyy("de fin")
    
    fecha_inicio_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_inicio_str, True)
    fecha_fin_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_fin_str, False)
    
    # Confirmar antes de proceder
    print(f"\n📋 RESUMEN DE LA AMPLIACIÓN:")
    print(f"👤 Estudiante: {estudiante_info['name']} ({sis_id})")
    print(f"📘 Curso: {curso_seleccionado['name']}")
    print(f"📅 Período de ampliación: {fecha_inicio_str} - {fecha_fin_str}")
    print(f"📊 Actividades a ampliar: {len(actividades_seleccionadas)}")
    for act in actividades_seleccionadas:
        print(f"   • {act['name']}")
    
    confirmacion = input("\n❓ ¿Confirma la ampliación? (s/n): ").strip().lower()
    if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
        print("❌ Ampliación cancelada.")
        return
    
    # Procesar ampliaciones
    print(f"\n🔄 Procesando ampliaciones...")
    extensiones_exitosas = 0
    extensiones_fallidas = 0
    
    for actividad in actividades_seleccionadas:
        if extender_actividad_estudiante(
            curso_seleccionado['id'],
            actividad['id'],
            estudiante_info['id'],
            fecha_inicio_iso,
            fecha_fin_iso,
            actividad['name'],
            estudiante_info
        ):
            extensiones_exitosas += 1
        else:
            extensiones_fallidas += 1
    
    print(f"\n✅ AMPLIACIÓN COMPLETADA:")
    print(f"   ✅ Extensiones exitosas: {extensiones_exitosas}")
    print(f"   ❌ Extensiones fallidas: {extensiones_fallidas}")

# ---------------------- FUNCIONES ORIGINALES (MANTENIDAS) ----------------------
def cambiar_periodo():
    term_id = input("\n🧾 Ingrese el ID del periodo (ej: 1163): ").strip()
    cursos = obtener_cursos_por_periodo(ACCOUNT_ID, term_id)
    print(f"📘 Cursos en el periodo {term_id}: {len(cursos)}")
    return [str(c['id']) for c in cursos]

def solicitar_fecha_inicio():
    """Solicita la fecha de inicio en formato DD/MM/YYYY"""
    while True:
        fecha_str = input("📅 Ingrese la fecha de INICIO (formato DD/MM/YYYY, ej: 04/09/2025): ").strip()
        fecha_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=True)
        if fecha_iso:
            return fecha_iso, fecha_str
        print("❌ Por favor ingrese la fecha en el formato correcto DD/MM/YYYY")

def solicitar_fecha_fin():
    """Solicita la fecha de fin en formato DD/MM/YYYY"""
    while True:
        fecha_str = input("📅 Ingrese la fecha de FIN (formato DD/MM/YYYY, ej: 09/09/2025): ").strip()
        fecha_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False)
        if fecha_iso:
            return fecha_iso, fecha_str
        print("❌ Por favor ingrese la fecha en el formato correcto DD/MM/YYYY")

def flujo_extensiones(curso_ids):
    actividades_nombre = entrada_lista_vertical("✏️ Ingrese nombres o fragmentos de las actividades (uno por línea, ENTER para terminar):")
    estudiantes_sis_ids = entrada_lista_vertical("👤 Ingrese SIS IDs de estudiantes (uno por línea, ENTER para terminar):")

    fecha_inicio_iso, fecha_inicio_legible = solicitar_fecha_inicio()
    fecha_fin_iso, fecha_fin_legible = solicitar_fecha_fin()

    print(f"\n🔄 Procesando extensiones desde {fecha_inicio_legible} 00:00 hasta {fecha_fin_legible} 23:55...")
    
    extensiones_exitosas = 0
    extensiones_fallidas = 0

    for curso_id in curso_ids:
        print(f"\n📘 Procesando curso {curso_id}...")
        
        actividades = obtener_actividades_canvas(curso_id)
        actividades_seleccionadas = [
            a for a in actividades if any(nombre.lower() in a['name'].lower() for nombre in actividades_nombre)
        ]

        if not actividades_seleccionadas:
            print(f"⚠️ No se encontraron actividades coincidentes en el curso {curso_id}.")
            continue

        print(f"📋 Actividades encontradas: {len(actividades_seleccionadas)}")
        for act in actividades_seleccionadas:
            print(f"   • {act['name']}")

        for sis_id in estudiantes_sis_ids:
            estudiante = buscar_estudiante_por_sis_id(curso_id, sis_id)
            if not estudiante:
                print(f"🚫 Estudiante con SIS ID '{sis_id}' no está inscrito en el curso {curso_id}.")
                continue

            print(f"\n👤 Procesando estudiante: {estudiante['name']} (SIS ID: {sis_id})")
            
            for act in actividades_seleccionadas:
                if extender_actividad_estudiante(
                    curso_id, act['id'], estudiante['id'], fecha_inicio_iso, fecha_fin_iso, act['name'], estudiante
                ):
                    extensiones_exitosas += 1
                else:
                    extensiones_fallidas += 1

    print(f"\n📊 RESUMEN DEL PROCESO:")
    print(f"   ✅ Extensiones exitosas: {extensiones_exitosas}")
    print(f"   ❌ Extensiones fallidas: {extensiones_fallidas}")

def generar_informe_detallado():
    """Genera un informe detallado de las ampliaciones realizadas"""
    if not log_ampliaciones:
        print("📭 No se realizaron ampliaciones para generar informe.")
        return

    # Crear DataFrame
    df = pd.DataFrame(log_ampliaciones)
    
    # Generar nombre del archivo con timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_ampliaciones_{timestamp}.xlsx"
    
    # Crear el archivo Excel con formato mejorado
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todos los datos
        df.to_excel(writer, sheet_name='Ampliaciones_Detalle', index=False)
        
        # Hoja resumen por estudiante
        resumen_estudiante = df.groupby(['estudiante_sis_id', 'estudiante_nombre']).agg({
            'actividad_nombre': 'count',
            'curso_id': lambda x: ', '.join(map(str, x.unique()))
        }).reset_index()
        resumen_estudiante.columns = ['SIS_ID', 'Nombre_Estudiante', 'Total_Actividades_Ampliadas', 'Cursos_Afectados']
        resumen_estudiante.to_excel(writer, sheet_name='Resumen_por_Estudiante', index=False)
        
        # Hoja resumen por actividad
        resumen_actividad = df.groupby('actividad_nombre').agg({
            'estudiante_sis_id': 'count',
            'curso_id': lambda x: ', '.join(map(str, x.unique()))
        }).reset_index()
        resumen_actividad.columns = ['Actividad', 'Total_Estudiantes_Ampliados', 'Cursos_Afectados']
        resumen_actividad.to_excel(writer, sheet_name='Resumen_por_Actividad', index=False)

    print(f"📤 Informe detallado exportado en: {nombre_archivo}")
    print(f"📋 Total de registros: {len(df)}")
    print(f"👥 Estudiantes únicos afectados: {df['estudiante_sis_id'].nunique()}")
    print(f"📚 Actividades únicas ampliadas: {df['actividad_nombre'].nunique()}")
    print(f"🏫 Cursos únicos afectados: {df['curso_id'].nunique()}")

# ---------------------- MENÚ INTERACTIVO ACTUALIZADO ----------------------
def menu():
    print("🚀 SISTEMA DE EXTENSIÓN DE ACTIVIDADES CANVAS")
    print("=" * 50)
    
    while True:
        print("\n🧭 MENÚ DE OPCIONES")
        print("1️⃣  Ingresar ID's de cursos manualmente (Método original)")
        print("2️⃣  Ingresar IDs de periodos (Método original)")
        print("3️⃣  🆕 Ampliación con formato específico")
        print("4️⃣  🆕 Ampliación para un estudiante específico")
        print("5️⃣  Generar informe de ampliaciones")
        print("6️⃣  Salir")

        opcion = input("Seleccione una opción: ").strip()

        if opcion == "1":
            curso_ids = entrada_lista_vertical("📘 Ingrese IDs de cursos (uno por línea, ENTER para terminar):")
            if curso_ids:
                flujo_extensiones(curso_ids)
            else:
                print("⚠️ No se ingresaron cursos.")

        elif opcion == "2":
            term_ids = entrada_lista_vertical("📅 Ingrese IDs de periodos (uno por línea, ENTER para terminar):")
            cursos_totales = []
            for term_id in term_ids:
                print(f"🔍 Obteniendo cursos del periodo {term_id}...")
                cursos_en_periodo = obtener_cursos_por_periodo(ACCOUNT_ID, term_id)
                ids = [str(c['id']) for c in cursos_en_periodo]
                cursos_totales.extend(ids)
                print(f"   📚 {len(ids)} cursos encontrados")
                
            if cursos_totales:
                print(f"🔄 Se obtuvieron {len(cursos_totales)} cursos en total.")
                flujo_extensiones(cursos_totales)
            else:
                print("⚠️ No se encontraron cursos en los periodos indicados.")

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
            print("❌ Opción no válida, intente nuevamente.")

    # Generar informe final automáticamente si hubo ampliaciones
    if log_ampliaciones:
        print("\n📋 Generando informe final...")
        generar_informe_detallado()

# ---------------------- EJECUCIÓN ----------------------
if __name__ == "__main__":
    menu()