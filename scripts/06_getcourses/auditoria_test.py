import os
import sys
import argparse
import pandas as pd
import requests
from datetime import datetime
import logging
from collections import defaultdict

# ---------------------- CONFIGURACIÓN Y LOGGING ----------------------
def get_access_token():
    token = os.getenv('Access_Token')
    if not token:
        logging.error("❌ Access_Token environment variable not set.")
        sys.exit(1)
    return token

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler()]
    )

# ---------------------- CARGA DE ARCHIVO CSV ----------------------
def cargar_archivo_csv(ruta):
    """
    Carga del archivo .CSV y validación de las columnas requeridas
    """
    logging.info(f"📂 Cargando archivo CSV desde: {ruta}")
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"❌ La ruta especificada no existe: {ruta}")
    df = pd.read_csv(ruta, sep=';', encoding='latin1')
    columnas_requeridas = {'tipo', 'nombre', 'fecha_inicio', 'fecha_fin'}
    if not columnas_requeridas.issubset(df.columns):
        raise Exception(f"❌ El archivo no contiene las columnas requeridas: {columnas_requeridas}")
    logging.info("✅ Archivo cargado correctamente.")
    return df

# ---------------------- GESTIÓN DE MÚLTIPLES PERÍODOS ----------------------
def obtener_periodos_usuario():
    """
    Permite al usuario ingresar uno o múltiples períodos académicos
    """
    print("\n🧾 CONFIGURACIÓN DE PERÍODOS ACADÉMICOS")
    print("Puede ingresar uno o varios períodos separados por comas")
    print("Ejemplo: 1163 o 1163,1164,1165")
    
    while True:
        periodos_input = input("\nIngrese el/los ID(s) de período(s): ").strip()
        
        if not periodos_input:
            print("❌ Debe ingresar al menos un período")
            continue
        
        try:
            # Procesar los períodos separados por comas
            periodos_list = [p.strip() for p in periodos_input.split(',') if p.strip()]
            
            # Validar que todos sean números
            periodos_validados = []
            for periodo in periodos_list:
                if periodo.isdigit():
                    periodos_validados.append(periodo)
                else:
                    print(f"❌ '{periodo}' no es un ID válido")
                    break
            else:
                # Si llegamos aquí, todos los períodos son válidos
                if periodos_validados:
                    print(f"✅ Períodos seleccionados: {', '.join(periodos_validados)}")
                    return periodos_validados
        
        except Exception as e:
            print(f"❌ Error procesando los períodos: {str(e)}")
        
        print("⚠️ Intente nuevamente")

def cargar_cursos_multiples_periodos(api, account_id, periodos_list):
    """
    Carga cursos de múltiples períodos y mantiene un registro organizado
    """
    logging.info(f"🔄 Cargando cursos de {len(periodos_list)} período(s)...")
    
    cursos_por_periodo = {}
    total_cursos = 0
    
    for periodo in periodos_list:
        logging.info(f"📘 Obteniendo cursos del período {periodo}...")
        try:
            cursos = api.obtener_cursos_por_periodo(account_id, periodo)
            cursos_por_periodo[periodo] = cursos
            total_cursos += len(cursos)
            logging.info(f"✅ Período {periodo}: {len(cursos)} cursos encontrados")
        except Exception as e:
            logging.error(f"❌ Error obteniendo cursos del período {periodo}: {str(e)}")
            cursos_por_periodo[periodo] = []
    
    logging.info(f"🎯 RESUMEN DE CARGA:")
    logging.info(f"   • Períodos procesados: {len(periodos_list)}")
    logging.info(f"   • Total cursos encontrados: {total_cursos}")
    
    return cursos_por_periodo

def obtener_todos_los_cursos(cursos_por_periodo):
    """
    Combina todos los cursos de todos los períodos en una lista única
    """
    todos_los_cursos = []
    for periodo, cursos in cursos_por_periodo.items():
        # Agregar información del período a cada curso
        for curso in cursos:
            curso_con_periodo = curso.copy()
            curso_con_periodo['periodo_id'] = periodo
            todos_los_cursos.append(curso_con_periodo)
    
    return todos_los_cursos

# ---------------------- API CANVAS ----------------------
class CanvasAPI:
    def __init__(self, api_url, token):
        self.api_url = api_url
        self.headers = {"Authorization": f"Bearer {token}"}

    def obtener_cursos_por_periodo(self, account_id, term_id):
        url = f"{self.api_url}accounts/{account_id}/courses"
        params = {"enrollment_term_id": term_id, "per_page": 100}
        cursos = []
        while url:
            response = requests.get(url, headers=self.headers, params=params)
            response.raise_for_status()
            cursos.extend(response.json())
            url = response.links['next']['url'] if 'next' in response.links else None
            params = None
        return cursos

    def obtener_actividades_canvas(self, course_id):
        """
        Obtiene actividades sin los overrides (más rápido)
        """
        url = f"{self.api_url}courses/{course_id}/assignments"
        params = {"per_page": 100}
        actividades = []
        while url:
            response = requests.get(url, headers=self.headers, params=params)
            if response.status_code != 200:
                logging.error(f"❌ Error al obtener actividades del curso {course_id}")
                return []
            actividades.extend(response.json())
            url = response.links['next']['url'] if 'next' in response.links else None
            params = None
        return actividades

    def obtener_actividades_con_overrides(self, course_id):
        """
        OPTIMIZADO: Obtiene actividades CON los overrides en una sola llamada
        Esto reduce drásticamente el número de llamadas a la API
        """
        url = f"{self.api_url}courses/{course_id}/assignments"
        params = {
            "include[]": "overrides",
            "per_page": 100
        }
        actividades = []
        while url:
            response = requests.get(url, headers=self.headers, params=params)
            if response.status_code != 200:
                logging.error(f"❌ Error al obtener actividades del curso {course_id}")
                return []
            actividades.extend(response.json())
            url = response.links['next']['url'] if 'next' in response.links else None
            params = None
        return actividades

    def obtener_estudiantes_curso_cache(self, course_id):
        """
        OPTIMIZADO: Obtiene TODOS los estudiantes del curso de una vez
        y devuelve un diccionario {student_id: student_name} para acceso rápido
        """
        url = f"{self.api_url}courses/{course_id}/enrollments"
        params = {
            "type[]": "StudentEnrollment",
            "per_page": 100,
            "state[]": ["active", "invited", "inactive"]
        }
        
        estudiantes_dict = {}
        
        try:
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)
                if response.status_code == 200:
                    enrollments = response.json()
                    for enrollment in enrollments:
                        user = enrollment.get('user', {})
                        student_id = user.get('id')
                        student_name = user.get('name', f'ID: {student_id}')
                        if student_id:
                            estudiantes_dict[student_id] = student_name
                    
                    url = response.links.get('next', {}).get('url')
                    params = None
                else:
                    logging.warning(f"⚠️ Error {response.status_code} al obtener estudiantes del curso {course_id}")
                    break
            
            logging.info(f"  📋 Cache de estudiantes creado: {len(estudiantes_dict)} estudiantes")
            return estudiantes_dict
            
        except Exception as e:
            logging.error(f"❌ Error obteniendo estudiantes del curso {course_id}: {str(e)}")
            return {}

    def obtener_seccion_info(self, course_id, section_id):
        """
        Obtiene información de una sección específica
        """
        url = f"{self.api_url}courses/{course_id}/sections/{section_id}"
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                return None
        except Exception as e:
            logging.warning(f"⚠️ Error obteniendo info de la sección {section_id}: {str(e)}")
            return None

    def obtener_grupo_info(self, group_id):
        """
        Obtiene información de un grupo específico
        """
        url = f"{self.api_url}groups/{group_id}"
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                return None
        except Exception as e:
            logging.warning(f"⚠️ Error obteniendo info del grupo {group_id}: {str(e)}")
            return None

    def actualizar_fecha(self, course_id, actividad_canvas, fecha_inicio, fecha_fin):
        url_update = f"{self.api_url}courses/{course_id}/assignments/{actividad_canvas['id']}"
        payload = {
            "assignment[unlock_at]": fecha_inicio,
            "assignment[due_at]": fecha_fin,
            "assignment[lock_at]": fecha_fin
        }
        response = requests.put(url_update, headers=self.headers, data=payload)
        if response.status_code != 200:
            return False, f"Error {response.status_code}: {response.text}"
        return True, "Modificada"

    def obtener_conjuntos_grupos(self, course_id):
        """
        Obtiene todos los conjuntos de grupos de un curso
        """
        url = f"{self.api_url}courses/{course_id}/group_categories"
        
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 401:
                logging.warning(f"⚠️ Sin autorización para obtener grupos del curso {course_id}")
            elif response.status_code == 404:
                logging.warning(f"⚠️ Curso {course_id} no encontrado")
            else:
                logging.warning(f"⚠️ Error {response.status_code} al obtener grupos del curso {course_id}")
            return []
        except Exception as e:
            logging.error(f"❌ Excepción al obtener grupos del curso {course_id}: {str(e)}")
            return []
    
    def verificar_subgrupos(self, course_id):
        """
        Determina si un curso tiene conjuntos de subgrupos configurados
        """
        conjuntos = self.obtener_conjuntos_grupos(course_id)
        if conjuntos and len(conjuntos) > 0:
            return "Sí tiene SUBGRUPOS"
        else:
            return "NO tiene SUBGRUPOS"
    
    def obtener_estudiantes_curso(self, course_id):
        """
        Obtiene la lista de estudiantes matriculados en un curso (solo cuenta)
        """
        url = f"{self.api_url}courses/{course_id}/enrollments"
        params = {"type[]": "StudentEnrollment", "per_page": 100}
        estudiantes = []
        
        try:
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=10)
                if response.status_code == 200:
                    estudiantes.extend(response.json())
                    url = response.links.get('next', {}).get('url')
                    params = None
                else:
                    logging.warning(f"⚠️ Error {response.status_code} al obtener estudiantes del curso {course_id}")
                    break
            return len(estudiantes)
        except Exception as e:
            logging.error(f"❌ Error obteniendo estudiantes del curso {course_id}: {str(e)}")
            return 0

# ---------------------- FILTROS ----------------------
def definir_filtro():
    print("\n🔎 ¿Desea aplicar un filtro?")
    print("1. No aplicar filtro (todas las actividades)")
    print("2. Filtrar por nombre de actividad")
    print("3. Filtrar por tipo de actividad")
    opcion_filtro = input("Seleccione una opción (1-3): ").strip()

    if opcion_filtro == "2":
        nombre_filtro = input("Ingrese parte del nombre de la actividad: ").strip()
        return {"tipo": "nombre", "valor": nombre_filtro}
    elif opcion_filtro == "3":
        tipo_filtro = input("Ingrese el tipo de actividad: ").strip()
        return {"tipo": "tipo", "valor": tipo_filtro}
    else:
        return None

# ---------------------- INFORMES Y RESÚMENES ----------------------
def mostrar_resumen_periodos(cursos_por_periodo):
    """
    Muestra un resumen de los períodos cargados
    """
    print("\n" + "="*80)
    print("📊 RESUMEN DE PERÍODOS CARGADOS")
    print("="*80)
    
    for periodo_id, cursos in cursos_por_periodo.items():
        print(f"\n🎓 Período {periodo_id}:")
        print(f"   • Total cursos: {len(cursos)}")
        if len(cursos) > 0:
            print(f"   • Ejemplo de cursos:")
            for i, curso in enumerate(cursos[:3], 1):
                print(f"     {i}. {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            if len(cursos) > 3:
                print(f"     ... y {len(cursos) - 3} cursos más")
    
    print("="*80 + "\n")

def generar_informe_actividades_multiperiodo(api, cursos_por_periodo):
    """
    Genera un informe Excel con resumen de actividades de múltiples períodos
    """
    logging.info("📊 Generando informe de actividades multi-período...")
    
    todos_los_cursos = []
    total_cursos_global = 0
    total_estudiantes_global = 0
    total_actividades_global = 0
    total_ponderacion_global = 0
    cursos_con_subgrupos_global = 0
    cursos_sin_subgrupos_global = 0
    cursos_error_subgrupos = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PROCESANDO PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        for i, curso in enumerate(cursos_periodo, 1):
            logging.info(f"📘 Procesando curso {i}/{len(cursos_periodo)}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            
            try:
                # Obtener estudiantes
                num_estudiantes = api.obtener_estudiantes_curso(curso['id'])
                total_estudiantes_global += num_estudiantes
                
                # Obtener actividades (sin overrides para ser más rápido)
                actividades = api.obtener_actividades_canvas(curso['id'])
                num_actividades = len(actividades)
                total_actividades_global += num_actividades
                
                # Calcular ponderación máxima del curso
                ponderacion_maxima = sum(act.get('points_possible', 0) or 0 for act in actividades)
                total_ponderacion_global += ponderacion_maxima
                
                # Verificar existencia de SUBGRUPOS
                resultado_subgrupos = api.verificar_subgrupos(curso['id'])
                
                if "Sí tiene SUBGRUPOS" in resultado_subgrupos:
                    cursos_con_subgrupos_global += 1
                elif "NO tiene SUBGRUPOS" in resultado_subgrupos:
                    cursos_sin_subgrupos_global += 1
                else:
                    cursos_error_subgrupos += 1
                
                todos_los_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'SIS_Course_ID': curso.get('sis_course_id', 'Sin SIS ID'),
                    'Estudiantes_Matriculados': num_estudiantes,
                    'Total_Actividades': num_actividades,
                    'Ponderacion_Maxima': ponderacion_maxima,
                    'Tiene_SUBGRUPOS': resultado_subgrupos,
                    'Estado_Curso': curso.get('workflow_state', 'unknown'),
                    'Fecha_Inicio': curso.get('start_at', 'No definida'),
                    'Fecha_Fin': curso.get('end_at', 'No definida')
                })
                
                total_cursos_global += 1
                
                logging.info(f"  ✅ Estudiantes: {num_estudiantes} | Actividades: {num_actividades} | Ponderación: {ponderacion_maxima} | SUBGRUPOS: {resultado_subgrupos}")
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                todos_los_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'SIS_Course_ID': curso.get('sis_course_id', 'Sin SIS ID'),
                    'Estudiantes_Matriculados': 0,
                    'Total_Actividades': 0,
                    'Ponderacion_Maxima': 0,
                    'Tiene_SUBGRUPOS': f'Error: {str(e)}',
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio': 'Error',
                    'Fecha_Fin': 'Error'
                })
                cursos_error_subgrupos += 1
    
    # Crear DataFrame y calcular estadísticas
    df_cursos = pd.DataFrame(todos_los_cursos)
    
    # Calcular promedios globales
    promedio_estudiantes_global = total_estudiantes_global / total_cursos_global if total_cursos_global > 0 else 0
    porcentaje_subgrupos_global = (cursos_con_subgrupos_global / total_cursos_global * 100) if total_cursos_global > 0 else 0
    
    # Generar nombre de archivo con todos los períodos
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = f"informe_actividades_multiperiodo_{periodos_str}_{timestamp}.xlsx"
    
    # Crear archivo Excel con múltiples hojas
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todos los cursos
        df_cursos.to_excel(writer, sheet_name='Resumen_General', index=False)
        
        # Hoja con estadísticas generales
        estadisticas_data = {
            'Métrica': [
                'Períodos Analizados',
                'Total Cursos',
                'Total Estudiantes',
                'Promedio Estudiantes/Curso',
                'Cursos con SUBGRUPOS',
                'Cursos sin SUBGRUPOS',
                'Errores verificando SUBGRUPOS',
                'Total Actividades',
                'Total Ponderación',
                'Fecha del Informe'
            ],
            'Valor': [
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_global,
                total_estudiantes_global,
                f'{promedio_estudiantes_global:.1f}',
                f'{cursos_con_subgrupos_global} ({porcentaje_subgrupos_global:.1f}%)',
                cursos_sin_subgrupos_global,
                cursos_error_subgrupos,
                total_actividades_global,
                total_ponderacion_global,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas = pd.DataFrame(estadisticas_data)
        df_estadisticas.to_excel(writer, sheet_name='Estadisticas_Generales', index=False)
        
        # Crear una hoja por cada período con su detalle
        for periodo_id in cursos_por_periodo.keys():
            df_periodo = df_cursos[df_cursos['Periodo_ID'] == periodo_id].copy()
            
            # Calcular estadísticas del período
            stats_periodo = {
                'Métrica': [
                    'Total Cursos',
                    'Total Estudiantes',
                    'Promedio Estudiantes/Curso',
                    'Cursos con SUBGRUPOS',
                    'Cursos sin SUBGRUPOS',
                    'Total Actividades',
                    'Promedio Actividades/Curso',
                    'Total Ponderación',
                    'Promedio Ponderación/Curso'
                ],
                'Valor': [
                    len(df_periodo),
                    df_periodo['Estudiantes_Matriculados'].sum(),
                    f"{df_periodo['Estudiantes_Matriculados'].mean():.1f}",
                    len(df_periodo[df_periodo['Tiene_SUBGRUPOS'] == 'Sí tiene SUBGRUPOS']),
                    len(df_periodo[df_periodo['Tiene_SUBGRUPOS'] == 'NO tiene SUBGRUPOS']),
                    df_periodo['Total_Actividades'].sum(),
                    f"{df_periodo['Total_Actividades'].mean():.1f}",
                    df_periodo['Ponderacion_Maxima'].sum(),
                    f"{df_periodo['Ponderacion_Maxima'].mean():.1f}"
                ]
            }
            
            df_stats_periodo = pd.DataFrame(stats_periodo)
            
            # Guardar en hoja separada (nombre de hoja limitado a 31 caracteres)
            sheet_name_stats = f'Stats_P{periodo_id}'[:31]
            sheet_name_detail = f'Detail_P{periodo_id}'[:31]
            
            df_stats_periodo.to_excel(writer, sheet_name=sheet_name_stats, index=False)
            df_periodo.to_excel(writer, sheet_name=sheet_name_detail, index=False)
        
        # Hoja con resumen de profesores (si existe sis_course_id)
        profesores_resumen = []
        for _, row in df_cursos.iterrows():
            sis_id = row['SIS_Course_ID']
            if sis_id and sis_id != 'Sin SIS ID':
                # Extraer el email del profesor del SIS_Course_ID
                # Formato típico: 123456_profesor@ejemplo.com_78901
                partes = str(sis_id).split('_')
                if len(partes) >= 2:
                    email = partes[1] if '@' in partes[1] else 'No disponible'
                    profesores_resumen.append({
                        'Email_Profesor': email,
                        'Periodo_ID': row['Periodo_ID'],
                        'Curso_Nombre': row['Curso_Nombre'],
                        'Curso_Codigo': row['Curso_Codigo'],
                        'SIS_Course_ID': row['SIS_Course_ID'],
                        'Estudiantes_Matriculados': row['Estudiantes_Matriculados'],
                        'Total_Actividades': row['Total_Actividades'],
                        'Ponderacion_Maxima': row['Ponderacion_Maxima']
                    })
        
        if profesores_resumen:
            df_profesores = pd.DataFrame(profesores_resumen)
            df_profesores.to_excel(writer, sheet_name='Resumen_Profesores', index=False)
    
    logging.info(f"📤 Informe multi-período generado exitosamente: {nombre_archivo}")
    logging.info(f"📊 ESTADÍSTICAS GLOBALES:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Total cursos: {total_cursos_global}")
    logging.info(f"   • Total estudiantes: {total_estudiantes_global}")
    logging.info(f"   • Promedio estudiantes/curso: {promedio_estudiantes_global:.1f}")
    logging.info(f"   • Cursos con SUBGRUPOS: {cursos_con_subgrupos_global} ({porcentaje_subgrupos_global:.1f}%)")
    logging.info(f"   • Cursos sin SUBGRUPOS: {cursos_sin_subgrupos_global}")
    logging.info(f"   • Errores verificando SUBGRUPOS: {cursos_error_subgrupos}")
    logging.info(f"   • Total actividades: {total_actividades_global}")
    logging.info(f"   • Total ponderación: {total_ponderacion_global} puntos")
    
    return nombre_archivo

# ---------------------- NUEVA FUNCIONALIDAD OPTIMIZADA: FECHAS Y PONDERACIONES DETALLADAS MULTI-PERÍODO ----------------------
def generar_informe_fechas_actividades_multiperiodo(api, cursos_por_periodo):
    """
    VERSIÓN OPTIMIZADA: Genera un informe Excel con fechas de inicio, vencimiento, bloqueo y ponderaciones 
    de todas las actividades de múltiples períodos, incluyendo fechas generales Y fechas específicas
    
    OPTIMIZACIONES:
    1. Obtiene actividades CON overrides en una sola llamada (include[]=overrides)
    2. Crea un cache de estudiantes por curso al inicio (una sola llamada por curso)
    3. Reutiliza el cache para todos los overrides del curso
    4. Procesa overrides de estudiantes, secciones y grupos correctamente
    """
    logging.info("📅 Generando informe OPTIMIZADO de fechas y ponderaciones...")
    logging.info("🔍 Incluyendo fechas generales y específicas por estudiante...")
    logging.info("⚡ Usando técnicas de optimización para reducir llamadas a la API...")
    
    actividades_detalladas = []
    resumen_cursos = []
    resumen_periodos = []
    
    # Estadísticas de optimización
    total_llamadas_api_ahorradas = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PROCESANDO PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        total_actividades_periodo = 0
        total_ponderacion_periodo = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            logging.info(f"📘 Procesando curso {i}/{len(cursos_periodo)}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            
            try:
                # OPTIMIZACIÓN 1: Obtener actividades CON overrides en UNA sola llamada
                logging.info(f"  🔄 Obteniendo actividades con overrides...")
                actividades = api.obtener_actividades_con_overrides(curso['id'])
                total_actividades_curso = len(actividades)
                ponderacion_total_curso = 0
                
                total_actividades_periodo += total_actividades_curso
                
                # OPTIMIZACIÓN 2: Crear cache de estudiantes DEL CURSO (una sola vez)
                logging.info(f"  🔄 Creando cache de estudiantes...")
                estudiantes_cache = api.obtener_estudiantes_curso_cache(curso['id'])
                
                overrides_count = 0
                
                for actividad in actividades:
                    # Extraer fechas GENERALES (para todos los estudiantes)
                    fecha_inicio_general = actividad.get('unlock_at', 'No definida')
                    fecha_vencimiento_general = actividad.get('due_at', 'No definida')
                    fecha_bloqueo_general = actividad.get('lock_at', 'No definida')
                    
                    # Formatear fechas generales
                    fecha_inicio_formateada = formatear_fecha(fecha_inicio_general)
                    fecha_vencimiento_formateada = formatear_fecha(fecha_vencimiento_general)
                    fecha_bloqueo_formateada = formatear_fecha(fecha_bloqueo_general)
                    
                    # Ponderación de la actividad
                    ponderacion = actividad.get('points_possible', 0)
                    if ponderacion is None:
                        ponderacion = 0
                    
                    ponderacion_total_curso += ponderacion
                    
                    # Información adicional de la actividad
                    tipo_submission = ', '.join(actividad.get('submission_types', ['No definido']))
                    estado_publicacion = actividad.get('published', False)
                    descripcion = actividad.get('description', 'Sin descripción')
                    if descripcion and len(descripcion) > 100:
                        descripcion = descripcion[:100] + '...'
                    
                    # AGREGAR REGISTRO DE FECHA GENERAL (para todos los estudiantes)
                    actividades_detalladas.append({
                        'Periodo_ID': periodo_id,
                        'Curso_ID': curso['id'],
                        'Curso_Nombre': curso.get('name', 'Sin nombre'),
                        'Curso_Codigo': curso.get('course_code', 'Sin código'),
                        'Actividad_ID': actividad.get('id', 'Sin ID'),
                        'Actividad_Nombre': actividad.get('name', 'Sin nombre'),
                        'Tipo_Fecha': 'General (todos los estudiantes)',
                        'Tipo_Override': 'N/A',
                        'Estudiantes_Afectados': 'Todos',
                        'Num_Estudiantes': len(estudiantes_cache) if estudiantes_cache else 0,
                        'IDs_Estudiantes': '',
                        'Ponderacion': ponderacion,
                        'Fecha_Inicio': fecha_inicio_formateada,
                        'Fecha_Vencimiento': fecha_vencimiento_formateada,
                        'Fecha_Bloqueo': fecha_bloqueo_formateada,
                        'Tipo_Submission': tipo_submission,
                        'Estado_Publicacion': 'Publicada' if estado_publicacion else 'No publicada',
                        'Descripcion': descripcion
                    })
                    
                    # PROCESAR OVERRIDES (ya vienen incluidos en la actividad)
                    overrides = actividad.get('overrides', [])
                    
                    if overrides and len(overrides) > 0:
                        overrides_count += len(overrides)
                        
                        for override in overrides:
                            # Extraer información del override
                            fecha_inicio_override = override.get('unlock_at', 'No definida')
                            fecha_vencimiento_override = override.get('due_at', 'No definida')
                            fecha_bloqueo_override = override.get('lock_at', 'No definida')
                            
                            # Formatear fechas del override
                            fecha_inicio_override_formateada = formatear_fecha(fecha_inicio_override)
                            fecha_vencimiento_override_formateada = formatear_fecha(fecha_vencimiento_override)
                            fecha_bloqueo_override_formateada = formatear_fecha(fecha_bloqueo_override)
                            
                            # Determinar el TIPO de override y quién está afectado
                            student_ids = override.get('student_ids', [])
                            course_section_id = override.get('course_section_id')
                            group_id = override.get('group_id')
                            
                            tipo_override = ''
                            estudiantes_texto = ''
                            ids_texto = ''
                            num_estudiantes = 0
                            
                            if student_ids:
                                # Override para ESTUDIANTES ESPECÍFICOS
                                tipo_override = 'Estudiantes individuales'
                                num_estudiantes = len(student_ids)
                                
                                # OPTIMIZACIÓN 3: Usar el cache en lugar de llamar a la API
                                estudiantes_nombres = []
                                for student_id in student_ids[:5]:  # Mostrar hasta 5 nombres
                                    nombre = estudiantes_cache.get(student_id, f'ID: {student_id}')
                                    estudiantes_nombres.append(nombre)
                                    total_llamadas_api_ahorradas += 1  # Cada lookup en cache ahorra una llamada
                                
                                if len(student_ids) > 5:
                                    estudiantes_nombres.append(f'... y {len(student_ids) - 5} más')
                                
                                estudiantes_texto = ', '.join(estudiantes_nombres)
                                ids_texto = ', '.join(map(str, student_ids))
                                
                            elif course_section_id:
                                # Override para UNA SECCIÓN completa
                                tipo_override = 'Sección del curso'
                                estudiantes_texto = f'Sección ID: {course_section_id}'
                                ids_texto = str(course_section_id)
                                # Nota: No podemos saber cuántos estudiantes sin una llamada adicional
                                num_estudiantes = 0
                                
                            elif group_id:
                                # Override para UN GRUPO
                                tipo_override = 'Grupo'
                                estudiantes_texto = f'Grupo ID: {group_id}'
                                ids_texto = str(group_id)
                                num_estudiantes = 0
                            
                            else:
                                # Override sin identificación clara (raro pero posible)
                                tipo_override = 'No especificado'
                                estudiantes_texto = 'Desconocido'
                                ids_texto = ''
                                num_estudiantes = 0
                            
                            # AGREGAR REGISTRO DE FECHA ESPECÍFICA
                            actividades_detalladas.append({
                                'Periodo_ID': periodo_id,
                                'Curso_ID': curso['id'],
                                'Curso_Nombre': curso.get('name', 'Sin nombre'),
                                'Curso_Codigo': curso.get('course_code', 'Sin código'),
                                'Actividad_ID': actividad.get('id', 'Sin ID'),
                                'Actividad_Nombre': actividad.get('name', 'Sin nombre'),
                                'Tipo_Fecha': 'Específica (override)',
                                'Tipo_Override': tipo_override,
                                'Estudiantes_Afectados': estudiantes_texto,
                                'Num_Estudiantes': num_estudiantes,
                                'IDs_Estudiantes': ids_texto,
                                'Ponderacion': ponderacion,
                                'Fecha_Inicio': fecha_inicio_override_formateada,
                                'Fecha_Vencimiento': fecha_vencimiento_override_formateada,
                                'Fecha_Bloqueo': fecha_bloqueo_override_formateada,
                                'Tipo_Submission': tipo_submission,
                                'Estado_Publicacion': 'Publicada' if estado_publicacion else 'No publicada',
                                'Descripcion': descripcion
                            })
                
                if overrides_count > 0:
                    logging.info(f"  🔍 Encontrados {overrides_count} overrides en este curso")
                
                total_ponderacion_periodo += ponderacion_total_curso
                
                # Resumen del curso
                resumen_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': total_actividades_curso,
                    'Total_Overrides': overrides_count,
                    'Ponderacion_Total': ponderacion_total_curso,
                    'Estado_Curso': curso.get('workflow_state', 'unknown'),
                    'Fecha_Inicio_Curso': curso.get('start_at', 'No definida'),
                    'Fecha_Fin_Curso': curso.get('end_at', 'No definida')
                })
                
                logging.info(f"  🎯 Total curso: {total_actividades_curso} actividades, {overrides_count} overrides, {ponderacion_total_curso} puntos")
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                import traceback
                logging.error(traceback.format_exc())
                resumen_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': 0,
                    'Total_Overrides': 0,
                    'Ponderacion_Total': 0,
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio_Curso': f'Error: {str(e)}',
                    'Fecha_Fin_Curso': f'Error: {str(e)}'
                })
        
        # Resumen del período
        resumen_periodos.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': len(cursos_periodo),
            'Total_Actividades': total_actividades_periodo,
            'Total_Ponderacion': total_ponderacion_periodo,
            'Promedio_Actividades_Por_Curso': round(total_actividades_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0,
            'Promedio_Ponderacion_Por_Curso': round(total_ponderacion_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0
        })
        
        logging.info(f"🏁 PERÍODO {periodo_id} COMPLETADO:")
        logging.info(f"   • Total actividades: {total_actividades_periodo}")
        logging.info(f"   • Total ponderación: {total_ponderacion_periodo}")
    
    # Mostrar estadísticas de optimización
    logging.info(f"⚡ OPTIMIZACIÓN: Se ahorraron aproximadamente {total_llamadas_api_ahorradas} llamadas a la API usando cache")
    
    # Crear DataFrames
    df_actividades = pd.DataFrame(actividades_detalladas)
    df_resumen_cursos = pd.DataFrame(resumen_cursos)
    df_resumen_periodos = pd.DataFrame(resumen_periodos)
    
    # Estadísticas generales multi-período
    total_cursos_global = len(df_resumen_cursos)
    total_registros = len(actividades_detalladas)
    total_ponderacion_global = df_resumen_cursos['Ponderacion_Total'].sum()
    total_overrides_global = df_resumen_cursos['Total_Overrides'].sum()
    actividades_con_fecha_vencimiento = len([a for a in actividades_detalladas if a['Fecha_Vencimiento'] != 'No definida'])
    actividades_sin_ponderacion = len([a for a in actividades_detalladas if a['Ponderacion'] == 0])
    registros_generales = len([a for a in actividades_detalladas if a['Tipo_Fecha'].startswith('General')])
    registros_especificos = len([a for a in actividades_detalladas if a['Tipo_Fecha'].startswith('Específica')])
    
    # Análisis por tipo de override
    overrides_por_tipo = defaultdict(int)
    for a in actividades_detalladas:
        if a['Tipo_Fecha'].startswith('Específica'):
            tipo = a.get('Tipo_Override', 'No especificado')
            overrides_por_tipo[tipo] += 1
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = f"informe_fechas_OPTIMIZADO_multiperiodo_{periodos_str}_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todas las actividades detalladas (incluyendo fechas generales y específicas)
        df_actividades.to_excel(writer, sheet_name='Actividades_Detalladas', index=False)
        
        # Hoja con resumen por cursos
        df_resumen_cursos.to_excel(writer, sheet_name='Resumen_Por_Cursos', index=False)
        
        # Hoja con resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja con estadísticas globales
        estadisticas_data = {
            'Métrica': [
                'Períodos Analizados',
                'Total Cursos Analizados',
                'Total Registros en el Informe',
                'Registros con Fechas Generales',
                'Registros con Fechas Específicas (Overrides)',
                'Total Overrides Encontrados',
                'Overrides - Estudiantes Individuales',
                'Overrides - Secciones',
                'Overrides - Grupos',
                'Total Ponderación Global',
                'Registros con Fecha de Vencimiento',
                'Registros sin Ponderación',
                'Promedio Registros por Curso',
                'Promedio Ponderación por Curso',
                'Llamadas API Ahorradas (Optimización)',
                'Fecha del Informe'
            ],
            'Valor': [
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_global,
                total_registros,
                registros_generales,
                registros_especificos,
                total_overrides_global,
                overrides_por_tipo.get('Estudiantes individuales', 0),
                overrides_por_tipo.get('Sección del curso', 0),
                overrides_por_tipo.get('Grupo', 0),
                total_ponderacion_global,
                actividades_con_fecha_vencimiento,
                actividades_sin_ponderacion,
                round(total_registros / total_cursos_global, 2) if total_cursos_global > 0 else 0,
                round(total_ponderacion_global / total_cursos_global, 2) if total_cursos_global > 0 else 0,
                total_llamadas_api_ahorradas,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas_globales = pd.DataFrame(estadisticas_data)
        df_estadisticas_globales.to_excel(writer, sheet_name='Estadisticas_Globales', index=False)
        
        # Análisis de actividades por período
        for periodo_id in cursos_por_periodo.keys():
            actividades_periodo = [a for a in actividades_detalladas if a['Periodo_ID'] == periodo_id]
            if actividades_periodo:
                df_actividades_periodo = pd.DataFrame(actividades_periodo)
                
                # Actividades próximas a vencer en este período (próximos 30 días)
                try:
                    fecha_limite = datetime.now() + pd.Timedelta(days=30)
                    actividades_proximas = []
                    
                    for actividad in actividades_periodo:
                        if actividad['Fecha_Vencimiento'] != 'No definida':
                            try:
                                fecha_venc = datetime.strptime(actividad['Fecha_Vencimiento'], '%Y-%m-%d %H:%M:%S')
                                if fecha_venc <= fecha_limite:
                                    dias_restantes = (fecha_venc - datetime.now()).days
                                    actividad_copia = actividad.copy()
                                    actividad_copia['Dias_Restantes'] = dias_restantes
                                    actividades_proximas.append(actividad_copia)
                            except:
                                continue
                    
                    if actividades_proximas:
                        df_proximas = pd.DataFrame(actividades_proximas)
                        df_proximas = df_proximas.sort_values('Dias_Restantes')
                        df_proximas.to_excel(writer, sheet_name=f'Proximas_P{periodo_id}'[:31], index=False)
                except Exception as e:
                    logging.warning(f"⚠️ No se pudo generar actividades próximas para período {periodo_id}: {str(e)}")
        
        # Hoja con actividades sin fechas definidas (todos los períodos)
        actividades_sin_fechas = [a for a in actividades_detalladas if 
                                a['Fecha_Vencimiento'] == 'No definida' and 
                                a['Fecha_Inicio'] == 'No definida' and 
                                a['Fecha_Bloqueo'] == 'No definida']
        
        if actividades_sin_fechas:
            df_sin_fechas = pd.DataFrame(actividades_sin_fechas)
            df_sin_fechas.to_excel(writer, sheet_name='Actividades_Sin_Fechas', index=False)
        
        # Hoja con solo fechas específicas (overrides) - por tipo
        actividades_especificas = [a for a in actividades_detalladas if a['Tipo_Fecha'].startswith('Específica')]
        if actividades_especificas:
            df_especificas = pd.DataFrame(actividades_especificas)
            df_especificas.to_excel(writer, sheet_name='Solo_Fechas_Especificas', index=False)
            
            # Sub-hojas por tipo de override
            overrides_estudiantes = [a for a in actividades_especificas if a['Tipo_Override'] == 'Estudiantes individuales']
            if overrides_estudiantes:
                df_est = pd.DataFrame(overrides_estudiantes)
                df_est.to_excel(writer, sheet_name='Override_Estudiantes', index=False)
            
            overrides_secciones = [a for a in actividades_especificas if a['Tipo_Override'] == 'Sección del curso']
            if overrides_secciones:
                df_sec = pd.DataFrame(overrides_secciones)
                df_sec.to_excel(writer, sheet_name='Override_Secciones', index=False)
            
            overrides_grupos = [a for a in actividades_especificas if a['Tipo_Override'] == 'Grupo']
            if overrides_grupos:
                df_grp = pd.DataFrame(overrides_grupos)
                df_grp.to_excel(writer, sheet_name='Override_Grupos', index=False)
    
    logging.info(f"📤 Informe OPTIMIZADO generado: {nombre_archivo}")
    logging.info(f"📊 RESUMEN DEL INFORME GLOBAL:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Total cursos procesados: {total_cursos_global}")
    logging.info(f"   • Total registros en el informe: {total_registros}")
    logging.info(f"   • Registros con fechas generales: {registros_generales}")
    logging.info(f"   • Registros con fechas específicas: {registros_especificos}")
    logging.info(f"   • Total overrides: {total_overrides_global}")
    logging.info(f"   • Overrides por tipo:")
    for tipo, count in overrides_por_tipo.items():
        logging.info(f"     - {tipo}: {count}")
    logging.info(f"   • Total ponderación global: {total_ponderacion_global} puntos")
    logging.info(f"   • Llamadas API ahorradas: {total_llamadas_api_ahorradas}")
    
    return nombre_archivo

def formatear_fecha(fecha_str):
    """
    Formatea una fecha ISO a un formato más legible
    """
    if fecha_str and fecha_str != 'No definida':
        try:
            fecha_formateada = datetime.fromisoformat(fecha_str.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
            return fecha_formateada
        except:
            return fecha_str
    else:
        return 'No definida'

# ---------------------- LÓGICA DE APLICACIÓN MULTI-PERÍODO ----------------------
def aplicar_fechas_multiperiodo(api, cursos_por_periodo, actividades_df, filtro=None):
    """
    Aplica fechas a actividades en múltiples períodos
    """
    logging.info(f"🔄 Aplicando fechas a actividades en {len(cursos_por_periodo)} período(s)...")
    
    log_total = []
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 APLICANDO FECHAS EN PERÍODO {periodo_id}")
        
        for curso in cursos_periodo:
            log_curso = aplicar_fechas_a_curso(api, curso['id'], actividades_df, curso['name'], filtro, periodo_id)
            log_total.extend(log_curso)
    
    return log_total

def aplicar_fechas_a_curso(api, course_id, actividades_df, nombre_curso=None, filtro=None, periodo_id=None):
    actividades_canvas = api.obtener_actividades_canvas(course_id)
    actividades_aplicadas = 0
    log_curso = []

    for _, act in actividades_df.iterrows():
        if filtro:
            if filtro['tipo'] == 'nombre' and filtro['valor'].lower() not in act['nombre'].lower():
                continue
            if filtro['tipo'] == 'tipo' and filtro['valor'].lower() != str(act.get('tipo', '')).lower():
                continue

        nombre = act['nombre'].strip().lower()
        actividad_canvas = next(
            (a for a in actividades_canvas if a.get('name') and a['name'].strip().lower() == nombre),
            None
        )

        if actividad_canvas:
            ok, mensaje = api.actualizar_fecha(
                course_id,
                actividad_canvas,
                act['fecha_inicio'],
                act['fecha_fin']
            )
            if ok:
                actividades_aplicadas += 1
                log_curso.append({
                    "periodo_id": periodo_id,
                    "curso_id": course_id,
                    "curso_nombre": nombre_curso,
                    "actividad": actividad_canvas['name'],
                    "fecha_inicio": act['fecha_inicio'],
                    "fecha_fin": act['fecha_fin']
                })

    if actividades_aplicadas > 0:
        periodo_info = f" | Período: {periodo_id}" if periodo_id else ""
        logging.info(f"\n📘 Curso: {course_id}" + (f" | {nombre_curso}" if nombre_curso else "") + periodo_info)
        for linea in log_curso:
            logging.info(f"  ✅ {linea['actividad']} => {linea['fecha_inicio']} - {linea['fecha_fin']}")
        logging.info(f"🔢 Total actividades ajustadas en curso {course_id}: {actividades_aplicadas}")

    return log_curso

def aplicar_fechas_cursos_especificos_multiperiodo(api, cursos_por_periodo, ids_cursos, actividades_df, filtro=None):
    """
    Aplica fechas a cursos específicos que pueden estar en diferentes períodos
    """
    logging.info(f"🎯 Aplicando fechas a cursos específicos: {', '.join(ids_cursos)}")
    
    log_total = []
    cursos_encontrados = []
    cursos_no_encontrados = []
    
    # Buscar los cursos en todos los períodos
    for curso_id in ids_cursos:
        curso_encontrado = None
        periodo_encontrado = None
        
        for periodo_id, cursos_periodo in cursos_por_periodo.items():
            curso = next((c for c in cursos_periodo if str(c['id']) == curso_id), None)
            if curso:
                curso_encontrado = curso
                periodo_encontrado = periodo_id
                break
        
        if curso_encontrado:
            cursos_encontrados.append({
                'curso': curso_encontrado,
                'periodo': periodo_encontrado,
                'id': curso_id
            })
        else:
            cursos_no_encontrados.append(curso_id)
    
    # Reportar cursos no encontrados
    if cursos_no_encontrados:
        logging.warning(f"⚠️ Cursos no encontrados en los períodos cargados: {', '.join(cursos_no_encontrados)}")
    
    # Aplicar fechas a los cursos encontrados
    for item in cursos_encontrados:
        curso = item['curso']
        periodo_id = item['periodo']
        logging.info(f"📘 Procesando curso {curso['id']} del período {periodo_id}")
        
        log_curso = aplicar_fechas_a_curso(
            api, 
            curso['id'], 
            actividades_df, 
            curso['name'], 
            filtro, 
            periodo_id
        )
        log_total.extend(log_curso)
    
    return log_total

# ---------------------- MAIN ----------------------
def main():
    setup_logging()
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_csv_path = os.path.join(script_dir, 'activitiesmaster.csv')

    parser = argparse.ArgumentParser(description="Canvas LMS - Actualización masiva de fechas de actividades (Multi-Período) - VERSIÓN OPTIMIZADA")
    parser.add_argument('--csv', type=str, required=False, default=default_csv_path, help='Ruta al archivo CSV de actividades')
    parser.add_argument('--api_url', type=str, default='https://poli.instructure.com/api/v1/', help='URL base de la API de Canvas')
    parser.add_argument('--account_id', type=int, default=1, help='ID de la cuenta Canvas')
    args = parser.parse_args()

    token = get_access_token()
    api = CanvasAPI(args.api_url, token)

    try:
        actividades_df = cargar_archivo_csv(args.csv)
    except Exception as e:
        logging.error(e)
        sys.exit(1)

    # Configuración inicial de períodos
    periodos_list = obtener_periodos_usuario()
    cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
    
    # Verificar si se cargaron cursos
    total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
    if total_cursos == 0:
        logging.error("❌ No se encontraron cursos en los períodos especificados")
        sys.exit(1)
    
    mostrar_resumen_periodos(cursos_por_periodo)
    log_total = []

    while True:
        print("\n🧭 MENÚ PRINCIPAL - GESTIÓN MULTI-PERÍODO (VERSIÓN OPTIMIZADA)")
        print("1. Aplicar fechas a TODOS los cursos de TODOS los períodos")
        print("2. Aplicar fechas a uno o más cursos específicos (IDs separados por coma)")
        print("3. Aplicar fechas a TODOS los cursos de UN período específico")
        print("4. Cambiar/Agregar períodos académicos")
        print("5. Exportar log de cambios a Excel")
        print("6. 📊 Generar informe de actividades (todos los períodos)")
        print("7. 📅 Generar informe OPTIMIZADO de fechas y ponderaciones (todos los períodos)")
        print("8. 📋 Ver resumen de períodos cargados")
        print("9. Salir")
        
        opcion = input("Seleccione una opción (1-9): ").strip()

        if opcion == "1":
            # Aplicar a todos los cursos de todos los períodos
            print(f"\n🚀 Aplicando fechas a TODOS los cursos de TODOS los períodos ({total_cursos} cursos)")
            confirmacion = input("¿Está seguro? (s/N): ").strip().lower()
            if confirmacion == 's':
                filtro = definir_filtro()
                log_cambios = aplicar_fechas_multiperiodo(api, cursos_por_periodo, actividades_df, filtro)
                log_total.extend(log_cambios)
                print(f"✅ Proceso completado. Se realizaron {len(log_cambios)} cambios.")
            else:
                print("❌ Operación cancelada")
                
        elif opcion == "2":
            # Aplicar a cursos específicos
            ids_input = input("🔎 IDs de cursos separados por coma: ").strip()
            ids = [i.strip() for i in ids_input.split(",") if i.strip().isdigit()]
            if ids:
                filtro = definir_filtro()
                log_cambios = aplicar_fechas_cursos_especificos_multiperiodo(
                    api, cursos_por_periodo, ids, actividades_df, filtro
                )
                log_total.extend(log_cambios)
                print(f"✅ Proceso completado. Se realizaron {len(log_cambios)} cambios.")
            else:
                print("❌ No se ingresaron IDs válidos")
                
        elif opcion == "3":
            # Aplicar a todos los cursos de un período específico
            mostrar_resumen_periodos(cursos_por_periodo)
            periodo_objetivo = input("\n🎓 Ingrese el ID del período objetivo: ").strip()
            
            if periodo_objetivo in cursos_por_periodo:
                cursos_periodo = cursos_por_periodo[periodo_objetivo]
                print(f"🚀 Aplicando fechas a todos los cursos del período {periodo_objetivo} ({len(cursos_periodo)} cursos)")
                confirmacion = input("¿Está seguro? (s/N): ").strip().lower()
                
                if confirmacion == 's':
                    filtro = definir_filtro()
                    log_cambios = []
                    for curso in cursos_periodo:
                        log_curso = aplicar_fechas_a_curso(
                            api, curso['id'], actividades_df, curso['name'], filtro, periodo_objetivo
                        )
                        log_cambios.extend(log_curso)
                    log_total.extend(log_cambios)
                    print(f"✅ Proceso completado. Se realizaron {len(log_cambios)} cambios.")
                else:
                    print("❌ Operación cancelada")
            else:
                print(f"❌ El período {periodo_objetivo} no está entre los períodos cargados")
                
        elif opcion == "4":
            # Cambiar/Agregar períodos
            print("\n🔄 GESTIÓN DE PERÍODOS")
            print("1. Reemplazar períodos actuales")
            print("2. Agregar períodos adicionales")
            sub_opcion = input("Seleccione una opción (1-2): ").strip()
            
            if sub_opcion == "1":
                periodos_list = obtener_periodos_usuario()
                cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
                total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
                mostrar_resumen_periodos(cursos_por_periodo)
            elif sub_opcion == "2":
                nuevos_periodos = obtener_periodos_usuario()
                nuevos_cursos = cargar_cursos_multiples_periodos(api, args.account_id, nuevos_periodos)
                
                # Combinar con los períodos existentes
                for periodo_id, cursos in nuevos_cursos.items():
                    if periodo_id not in cursos_por_periodo:
                        cursos_por_periodo[periodo_id] = cursos
                        logging.info(f"➕ Período {periodo_id} agregado")
                    else:
                        logging.warning(f"⚠️ El período {periodo_id} ya estaba cargado, se mantiene el anterior")
                
                total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
                mostrar_resumen_periodos(cursos_por_periodo)
                
        elif opcion == "5":
            # Exportar log
            if not log_total:
                logging.warning("⚠️ No hay datos para exportar aún.")
            else:
                df_log = pd.DataFrame(log_total)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                periodos_str = '_'.join(list(cursos_por_periodo.keys()))
                nombre_archivo = f"log_actualizacion_multiperiodo_{periodos_str}_{timestamp}.xlsx"
                df_log.to_excel(nombre_archivo, index=False)
                logging.info(f"📤 Log exportado a {nombre_archivo}")
                print(f"✅ Log de cambios exportado: {nombre_archivo}")
                
        elif opcion == "6":
            # Generar informe de actividades
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados. Primero configure los períodos académicos.")
            else:
                try:
                    nombre_archivo = generar_informe_actividades_multiperiodo(api, cursos_por_periodo)
                    print(f"\n✅ Informe de actividades generado exitosamente: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe: {str(e)}")
                    import traceback
                    logging.error(traceback.format_exc())
                    
        elif opcion == "7":
            # Generar informe OPTIMIZADO de fechas y ponderaciones
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados. Primero configure los períodos académicos.")
            else:
                try:
                    print("\n⚡ Iniciando generación de informe OPTIMIZADO...")
                    print("⏱️ Esto puede tomar unos minutos dependiendo del número de cursos...")
                    nombre_archivo = generar_informe_fechas_actividades_multiperiodo(api, cursos_por_periodo)
                    print(f"\n✅ Informe OPTIMIZADO generado exitosamente: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe detallado: {str(e)}")
                    import traceback
                    logging.error(traceback.format_exc())
                    
        elif opcion == "8":
            # Ver resumen de períodos
            if cursos_por_periodo:
                mostrar_resumen_periodos(cursos_por_periodo)
            else:
                print("⚠️ No hay períodos cargados")
                
        elif opcion == "9":
            print("👋 Saliendo de la aplicación...")
            break
            
        else:
            logging.error("❌ Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()