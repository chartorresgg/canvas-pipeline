import os
import sys
import argparse
import pandas as pd
import requests
from datetime import datetime
import logging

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
        Obtiene todas las actividades de un curso específico
        """
        url = f"{self.api_url}courses/{course_id}/assignments"
        actividades = []
        while url:
            response = requests.get(url, headers=self.headers)
            if response.status_code != 200:
                logging.error(f"❌ Error al obtener actividades del curso {course_id}")
                return []
            actividades.extend(response.json())
            url = response.links['next']['url'] if 'next' in response.links else None
        return actividades

    def obtener_estudiantes_curso(self, course_id):
        """
        Obtiene todos los estudiantes matriculados en un curso
        """
        url = f"{self.api_url}courses/{course_id}/users"
        params = {"enrollment_type": "student", "per_page": 100}
        estudiantes = []
        
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=10)
                if response.status_code == 200:
                    estudiantes.extend(response.json())
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None  # Solo usar params en la primera solicitud
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para obtener estudiantes del curso {course_id}")
                    break
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado")
                    break
                else:
                    logging.warning(f"⚠️ Código de respuesta {response.status_code} para estudiantes del curso {course_id}")
                    break
            except requests.exceptions.Timeout:
                logging.error(f"❌ Timeout al obtener estudiantes del curso {course_id}")
                break
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error de conexión al obtener estudiantes del curso {course_id}: {str(e)}")
                break
        
        return estudiantes

    def obtener_calificaciones_actividad(self, course_id, assignment_id):
        """
        Obtiene todas las calificaciones de una actividad específica
        """
        url = f"{self.api_url}courses/{course_id}/assignments/{assignment_id}/submissions"
        params = {"include[]": ["user"], "per_page": 100}
        calificaciones = []
        
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)
                if response.status_code == 200:
                    calificaciones.extend(response.json())
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para obtener calificaciones de actividad {assignment_id}")
                    break
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Actividad {assignment_id} no encontrada")
                    break
                else:
                    logging.warning(f"⚠️ Código de respuesta {response.status_code} para actividad {assignment_id}")
                    break
            except requests.exceptions.Timeout:
                logging.error(f"❌ Timeout al obtener calificaciones de actividad {assignment_id}")
                break
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error de conexión al obtener calificaciones de actividad {assignment_id}: {str(e)}")
                break
        
        return calificaciones

    def obtener_notas_curso(self, course_id):
        """
        Obtiene la nota final de cada estudiante en el curso mediante el endpoint
        de enrollments. Devuelve current_score (solo entregados) y final_score
        (todos los trabajos, cero para los no entregados).
        """
        url = f"{self.api_url}courses/{course_id}/enrollments"
        params = {"type[]": "StudentEnrollment", "include[]": "grades", "per_page": 100}
        enrollments = []
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)
                if response.status_code == 200:
                    enrollments.extend(response.json())
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para obtener notas del curso {course_id}")
                    break
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado")
                    break
                else:
                    logging.warning(f"⚠️ Código {response.status_code} para notas del curso {course_id}")
                    break
            except requests.exceptions.Timeout:
                logging.error(f"❌ Timeout al obtener notas del curso {course_id}")
                break
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error de conexión al obtener notas del curso {course_id}: {str(e)}")
                break
        return enrollments

    def obtener_submissions_curso(self, course_id):
        """
        Obtiene todas las entregas de todos los estudiantes del curso en una
        sola llamada paginada (student_ids[]=all). Incluye datos del assignment
        para poder sumar points_possible por estudiante.
        """
        url = f"{self.api_url}courses/{course_id}/students/submissions"
        params = {"student_ids[]": "all", "include[]": "assignment", "per_page": 100}
        submissions = []
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=30)
                if response.status_code == 200:
                    submissions.extend(response.json())
                    url = response.links.get('next', {}).get('url')
                    params = None
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para submissions del curso {course_id}")
                    break
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado")
                    break
                else:
                    logging.warning(f"⚠️ Código {response.status_code} para submissions del curso {course_id}")
                    break
            except requests.exceptions.Timeout:
                logging.error(f"❌ Timeout al obtener submissions del curso {course_id}")
                break
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error de conexión al obtener submissions del curso {course_id}: {str(e)}")
                break
        return submissions

# ---------------------- NUEVAS FUNCIONES PARA CURSOS ESPECÍFICOS ----------------------

def obtener_cursos_especificos_por_ids():
    """
    Permite al usuario ingresar IDs de cursos específicos
    """
    print("\n📚 SELECCIÓN DE CURSOS ESPECÍFICOS POR ID")
    print("Ingrese los IDs de cursos separados por comas")
    print("Ejemplo: 12345,67890,11223")
    
    while True:
        cursos_input = input("\nIngrese el/los ID(s) de curso(s): ").strip()
        
        if not cursos_input:
            print("❌ Debe ingresar al menos un ID de curso")
            continue
        
        try:
            # Procesar los IDs separados por comas
            cursos_ids = [c.strip() for c in cursos_input.split(',') if c.strip()]
            
            # Validar que todos sean números
            cursos_validados = []
            for curso_id in cursos_ids:
                if curso_id.isdigit():
                    cursos_validados.append(int(curso_id))
                else:
                    print(f"❌ '{curso_id}' no es un ID válido")
                    break
            else:
                if cursos_validados:
                    print(f"✅ Cursos seleccionados: {len(cursos_validados)} curso(s)")
                    return cursos_validados
        
        except Exception as e:
            print(f"❌ Error procesando los IDs: {str(e)}")
        
        print("⚠️ Intente nuevamente")


def buscar_cursos_por_criterio(api, account_id, periodos_list):
    """
    Busca cursos por nombre o código dentro de los períodos especificados
    """
    print("\n🔍 BÚSQUEDA DE CURSOS")
    print("Ingrese término de búsqueda (nombre o código de curso):")
    termino_busqueda = input("Búsqueda: ").strip().lower()
    
    if not termino_busqueda:
        print("❌ Debe ingresar un término de búsqueda")
        return []
    
    print(f"\n🔄 Buscando '{termino_busqueda}' en {len(periodos_list)} período(s)...")
    
    cursos_encontrados = []
    
    for periodo in periodos_list:
        try:
            cursos_periodo = api.obtener_cursos_por_periodo(account_id, periodo)
            
            for curso in cursos_periodo:
                nombre = curso.get('name', '').lower()
                codigo = curso.get('course_code', '').lower()
                sis_id = curso.get('sis_course_id', '').lower()
                
                if (termino_busqueda in nombre or 
                    termino_busqueda in codigo or 
                    termino_busqueda in sis_id):
                    
                    curso['periodo_id'] = periodo  # Agregar info del período
                    cursos_encontrados.append(curso)
        
        except Exception as e:
            logging.error(f"❌ Error buscando en período {periodo}: {str(e)}")
    
    return cursos_encontrados


def mostrar_y_seleccionar_cursos(cursos_encontrados):
    """
    Muestra cursos encontrados y permite seleccionar cuáles procesar
    """
    if not cursos_encontrados:
        print("❌ No se encontraron cursos con ese criterio")
        return []
    
    print(f"\n📋 CURSOS ENCONTRADOS ({len(cursos_encontrados)}):")
    print("-" * 100)
    
    for i, curso in enumerate(cursos_encontrados, 1):
        nombre = curso.get('name', 'Sin nombre')
        codigo = curso.get('course_code', 'Sin código')
        curso_id = curso.get('id')
        periodo = curso.get('periodo_id', 'N/A')
        
        print(f"{i:3d}. [ID: {curso_id:6d}] [Período: {periodo}] {codigo} - {nombre[:60]}")
    
    print("-" * 100)
    print("\nOpciones de selección:")
    print("  • Números separados por comas (ej: 1,3,5,7)")
    print("  • Rangos (ej: 1-10)")
    print("  • Combinación (ej: 1,3,5-10,15)")
    print("  • 'todos' para seleccionar todos")
    print("  • 'cancelar' para volver")
    
    seleccion = input("\nSeleccione cursos: ").strip().lower()
    
    if seleccion == 'cancelar':
        return []
    
    if seleccion == 'todos':
        print(f"✅ Seleccionados todos los {len(cursos_encontrados)} cursos")
        return cursos_encontrados
    
    # Procesar selección
    try:
        indices_seleccionados = set()
        
        for parte in seleccion.split(','):
            parte = parte.strip()
            
            if '-' in parte:
                # Rango
                inicio, fin = parte.split('-')
                inicio = int(inicio.strip())
                fin = int(fin.strip())
                indices_seleccionados.update(range(inicio, fin + 1))
            else:
                # Número individual
                indices_seleccionados.add(int(parte))
        
        # Validar índices
        cursos_seleccionados = []
        for idx in sorted(indices_seleccionados):
            if 1 <= idx <= len(cursos_encontrados):
                cursos_seleccionados.append(cursos_encontrados[idx - 1])
            else:
                print(f"⚠️ Índice {idx} fuera de rango, ignorado")
        
        print(f"✅ Seleccionados {len(cursos_seleccionados)} curso(s)")
        return cursos_seleccionados
    
    except Exception as e:
        print(f"❌ Error procesando selección: {str(e)}")
        return []


def cargar_cursos_desde_archivo(api):
    """
    Carga IDs de cursos desde un archivo de texto o CSV
    """
    print("\n📂 CARGAR CURSOS DESDE ARCHIVO")
    print("Formatos aceptados:")
    print("  • TXT: Un ID por línea")
    print("  • CSV: Columna 'course_id' o primera columna")
    
    archivo = input("Ruta del archivo: ").strip()
    
    if not os.path.exists(archivo):
        print(f"❌ Archivo no encontrado: {archivo}")
        return []
    
    try:
        cursos_ids = []
        
        if archivo.endswith('.csv'):
            df = pd.read_csv(archivo)
            if 'course_id' in df.columns:
                cursos_ids = df['course_id'].astype(int).tolist()
            else:
                cursos_ids = df.iloc[:, 0].astype(int).tolist()
        else:
            # Archivo de texto
            with open(archivo, 'r') as f:
                for linea in f:
                    linea = linea.strip()
                    if linea and linea.isdigit():
                        cursos_ids.append(int(linea))
        
        print(f"✅ Cargados {len(cursos_ids)} IDs de cursos desde {archivo}")
        
        # Obtener información detallada de cada curso
        return obtener_info_cursos_por_ids(api, cursos_ids)
    
    except Exception as e:
        print(f"❌ Error cargando archivo: {str(e)}")
        return []


def obtener_info_cursos_por_ids(api, cursos_ids):
    """
    Obtiene información completa de cursos dado una lista de IDs
    """
    cursos_info = []
    
    print(f"🔄 Obteniendo información de {len(cursos_ids)} cursos...")
    
    for curso_id in cursos_ids:
        try:
            url = f"{api.api_url}courses/{curso_id}"
            response = requests.get(url, headers=api.headers, timeout=10)
            
            if response.status_code == 200:
                curso = response.json()
                cursos_info.append(curso)
            else:
                logging.warning(f"⚠️ No se pudo obtener info del curso {curso_id}: {response.status_code}")
        
        except Exception as e:
            logging.error(f"❌ Error obteniendo curso {curso_id}: {str(e)}")
    
    print(f"✅ Información obtenida de {len(cursos_info)} curso(s)")
    return cursos_info


def generar_informe_cursos_especificos(api, cursos_seleccionados):
    """
    Genera informe de notas solo para cursos específicos
    Versión adaptada de generar_informe_notas_multiperiodo
    """
    logging.info(f"📊 Generando informe de notas para {len(cursos_seleccionados)} curso(s) específico(s)...")
    
    registro_notas = []
    total_estudiantes = 0
    total_actividades = 0
    total_calificaciones = 0
    
    for i, curso in enumerate(cursos_seleccionados, 1):
        try:
            curso_nombre = curso.get('name', 'Sin nombre')
            curso_codigo = curso.get('course_code', 'Sin código')
            sis_course_id = curso.get('sis_course_id', 'Sin SIS ID')
            periodo_id = curso.get('enrollment_term_id', 'N/A')
            course_url = f"https://poli.instructure.com/courses/{curso['id']}"
            
            logging.info(f"📘 Procesando curso {i}/{len(cursos_seleccionados)}: {curso_nombre} (ID: {curso['id']})")
            
            # Obtener estudiantes del curso
            estudiantes = api.obtener_estudiantes_curso(curso['id'])
            estudiantes_curso = len(estudiantes)
            total_estudiantes += estudiantes_curso
            
            # Obtener actividades del curso
            actividades = api.obtener_actividades_canvas(curso['id'])
            actividades_curso = len(actividades)
            total_actividades += actividades_curso
            
            logging.info(f"  👥 Estudiantes: {estudiantes_curso} | 📝 Actividades: {actividades_curso}")
            
            if estudiantes_curso == 0 or actividades_curso == 0:
                logging.warning(f"  ⚠️ Curso {curso['id']} sin estudiantes o actividades, saltando...")
                continue
            
            # Procesar cada actividad
            for j, actividad in enumerate(actividades, 1):
                actividad_id = actividad.get('id')
                actividad_nombre = actividad.get('name', 'Sin nombre')
                ponderacion_maxima = actividad.get('points_possible', 0)
                if ponderacion_maxima is None:
                    ponderacion_maxima = 0
                
                logging.info(f"    📝 Procesando actividad {j}/{actividades_curso}: {actividad_nombre}")
                
                # Obtener calificaciones de la actividad
                calificaciones = api.obtener_calificaciones_actividad(curso['id'], actividad_id)
                
                # Procesar cada calificación
                for calificacion in calificaciones:
                    try:
                        user_data = calificacion.get('user', {})
                        if not user_data:
                            continue
                        
                        estudiante_nombre = user_data.get('name', 'Sin nombre')
                        estudiante_sis_id = user_data.get('sis_user_id', 'Sin SIS ID')
                        
                        nota_obtenida = calificacion.get('score')
                        if nota_obtenida is None:
                            nota_obtenida = 'Sin calificar'
                        
                        registro_notas.append({
                            'Nombre_Estudiante': estudiante_nombre,
                            'ID_SIS_Estudiante': estudiante_sis_id,
                            'Nombre_Curso': curso_nombre,
                            'ID_Curso': curso['id'],
                            'ID_SIS_Curso': sis_course_id,
                            'URL_Curso': course_url,
                            'ID_Actividad': actividad_id,
                            'Nombre_Actividad': actividad_nombre,
                            'Nota_Obtenida': nota_obtenida,
                            'Ponderacion_Maxima': ponderacion_maxima,
                            'Periodo_ID': periodo_id,
                            'Codigo_Curso': curso_codigo,
                            'Estado_Submision': calificacion.get('workflow_state', 'unknown'),
                            'Fecha_Submision': calificacion.get('submitted_at', 'No enviado'),
                            'Intentos': calificacion.get('attempt', 0),
                            'Tarde': 'Sí' if calificacion.get('late', False) else 'No'
                        })
                        
                        total_calificaciones += 1
                    
                    except Exception as e:
                        logging.error(f"      ❌ Error procesando calificación: {str(e)}")
                        continue
        
        except Exception as e:
            logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
            continue
    
    # Crear DataFrame
    df_notas = pd.DataFrame(registro_notas)
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_notas_cursos_especificos_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal
        df_notas.to_excel(writer, sheet_name='Notas_Detalladas', index=False)
        
        # Estadísticas
        estadisticas_data = {
            'Métrica': [
                'Cursos Procesados',
                'Total Estudiantes',
                'Total Actividades',
                'Total Calificaciones',
                'Promedio Estudiantes por Curso',
                'Promedio Actividades por Curso',
                'Fecha del Informe'
            ],
            'Valor': [
                len(cursos_seleccionados),
                total_estudiantes,
                total_actividades,
                total_calificaciones,
                round(total_estudiantes / len(cursos_seleccionados), 2) if cursos_seleccionados else 0,
                round(total_actividades / len(cursos_seleccionados), 2) if cursos_seleccionados else 0,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas = pd.DataFrame(estadisticas_data)
        df_estadisticas.to_excel(writer, sheet_name='Estadisticas', index=False)
        
        # Lista de cursos procesados
        cursos_procesados = [{
            'ID_Curso': c.get('id'),
            'Nombre': c.get('name'),
            'Codigo': c.get('course_code'),
            'ID_SIS': c.get('sis_course_id'),
            'Periodo': c.get('enrollment_term_id', 'N/A')
        } for c in cursos_seleccionados]
        
        df_cursos = pd.DataFrame(cursos_procesados)
        df_cursos.to_excel(writer, sheet_name='Cursos_Procesados', index=False)
        
        # Sin calificar
        sin_calificar = df_notas[df_notas['Nota_Obtenida'] == 'Sin calificar']
        if not sin_calificar.empty:
            sin_calificar_filtrado = sin_calificar[['Nombre_Estudiante', 'ID_SIS_Estudiante',
                                                   'Nombre_Curso', 'Codigo_Curso', 'Nombre_Actividad',
                                                   'Ponderacion_Maxima', 'Estado_Submision']]
            sin_calificar_filtrado.to_excel(writer, sheet_name='Sin_Calificar', index=False)
        
        # Entregas tardías
        entregas_tardias = df_notas[df_notas['Tarde'] == 'Sí']
        if not entregas_tardias.empty:
            tardias_filtrado = entregas_tardias[['Nombre_Estudiante', 'ID_SIS_Estudiante',
                                                'Nombre_Curso', 'Codigo_Curso', 'Nombre_Actividad',
                                                'Nota_Obtenida', 'Ponderacion_Maxima', 'Fecha_Submision']]
            tardias_filtrado.to_excel(writer, sheet_name='Entregas_Tardias', index=False)
    
    logging.info(f"📤 Informe de notas generado exitosamente: {nombre_archivo}")
    logging.info(f"📊 ESTADÍSTICAS:")
    logging.info(f"   • Cursos procesados: {len(cursos_seleccionados)}")
    logging.info(f"   • Estudiantes: {total_estudiantes}")
    logging.info(f"   • Actividades: {total_actividades}")
    logging.info(f"   • Calificaciones procesadas: {total_calificaciones}")

    return nombre_archivo


def generar_informe_notas_por_curso_especificos(api, cursos_seleccionados):
    """
    Genera informe de nota final por estudiante por curso para cursos específicos.
    Puntos_Obtenidos: suma de scores entregados (escala real del curso, ej. 0-500).
    Puntos_Posibles:  suma de points_possible de todas las actividades.
    """
    logging.info(f"📊 Generando informe de notas por curso para {len(cursos_seleccionados)} curso(s)...")

    registro = []

    for i, curso in enumerate(cursos_seleccionados, 1):
        course_id = curso['id']
        curso_nombre = curso.get('name', 'Sin nombre')
        logging.info(f"  📘 Curso {i}/{len(cursos_seleccionados)}: {curso_nombre} (ID: {course_id})")

        # Obtener lista de estudiantes matriculados (con user info)
        enrollments = api.obtener_notas_curso(course_id)

        # Obtener todas las submissions del curso y acumular puntos por user_id
        submissions = api.obtener_submissions_curso(course_id)
        puntos_por_estudiante = {}
        for sub in submissions:
            uid = sub.get('user_id')
            if uid not in puntos_por_estudiante:
                puntos_por_estudiante[uid] = {'obtenidos': 0.0, 'posibles': 0.0, 'calificadas': 0}
            score = sub.get('score')
            posibles = (sub.get('assignment') or {}).get('points_possible')
            if score is not None:
                try:
                    puntos_por_estudiante[uid]['obtenidos'] += float(score)
                    puntos_por_estudiante[uid]['calificadas'] += 1
                except (ValueError, TypeError):
                    pass
            if posibles is not None:
                try:
                    puntos_por_estudiante[uid]['posibles'] += float(posibles)
                except (ValueError, TypeError):
                    pass

        for enrollment in enrollments:
            user = enrollment.get('user', {})
            uid = enrollment.get('user_id')
            pts = puntos_por_estudiante.get(uid, {'obtenidos': 0.0, 'posibles': 0.0, 'calificadas': 0})
            registro.append({
                'Nombre_Estudiante':      user.get('name', 'Sin nombre'),
                'ID_SIS_Estudiante':      user.get('sis_user_id', 'Sin SIS ID'),
                'Nombre_Curso':           curso_nombre,
                'ID_Curso':               course_id,
                'ID_SIS_Curso':           curso.get('sis_course_id', 'Sin SIS ID'),
                'Codigo_Curso':           curso.get('course_code', 'Sin código'),
                'Periodo_ID':             curso.get('enrollment_term_id', 'N/A'),
                'URL_Curso':              f"https://poli.instructure.com/courses/{course_id}",
                'Puntos_Obtenidos':       round(pts['obtenidos'], 2),
                'Puntos_Posibles':        round(pts['posibles'], 2),
                'Actividades_Calificadas': pts['calificadas'],
                'Estado_Matricula':       enrollment.get('enrollment_state', 'unknown'),
            })

    df = pd.DataFrame(registro)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_notas_por_curso_especificos_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Notas_Por_Curso', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo} ({len(df)} registros)")
    return nombre_archivo


# ---------------------- GENERADOR DE INFORME DE NOTAS ----------------------
def generar_informe_notas_multiperiodo(api, cursos_por_periodo):
    """
    Genera un informe completo de notas por estudiante, curso y actividad
    para múltiples períodos académicos
    """
    logging.info("📊 Generando informe de notas para múltiples períodos...")
    
    registro_notas = []
    resumen_por_periodo = []
    total_cursos_global = 0
    total_estudiantes_global = 0
    total_actividades_global = 0
    total_calificaciones_global = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PROCESANDO NOTAS DEL PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        estudiantes_periodo = 0
        actividades_periodo = 0
        calificaciones_periodo = 0
        cursos_procesados_periodo = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            try:
                curso_nombre = curso.get('name', 'Sin nombre')
                curso_codigo = curso.get('course_code', 'Sin código')
                sis_course_id = curso.get('sis_course_id', 'Sin SIS ID')
                course_url = f"https://poli.instructure.com/courses/{curso['id']}"  # Ajustar según tu dominio
                
                logging.info(f"📘 Procesando curso {i}/{len(cursos_periodo)}: {curso_nombre} (ID: {curso['id']})")
                
                # Obtener estudiantes del curso
                estudiantes = api.obtener_estudiantes_curso(curso['id'])
                estudiantes_curso = len(estudiantes)
                estudiantes_periodo += estudiantes_curso
                
                # Obtener actividades del curso
                actividades = api.obtener_actividades_canvas(curso['id'])
                actividades_curso = len(actividades)
                actividades_periodo += actividades_curso
                
                logging.info(f"  👥 Estudiantes: {estudiantes_curso} | 📝 Actividades: {actividades_curso}")
                
                if estudiantes_curso == 0 or actividades_curso == 0:
                    logging.warning(f"  ⚠️ Curso {curso['id']} sin estudiantes o actividades, saltando...")
                    continue
                
                # Procesar cada actividad
                for j, actividad in enumerate(actividades, 1):
                    actividad_id = actividad.get('id')
                    actividad_nombre = actividad.get('name', 'Sin nombre')
                    ponderacion_maxima = actividad.get('points_possible', 0)
                    if ponderacion_maxima is None:
                        ponderacion_maxima = 0
                    
                    logging.info(f"    📝 Procesando actividad {j}/{actividades_curso}: {actividad_nombre} ({ponderacion_maxima} pts)")
                    
                    # Obtener calificaciones de la actividad
                    calificaciones = api.obtener_calificaciones_actividad(curso['id'], actividad_id)
                    
                    # Procesar cada calificación
                    for calificacion in calificaciones:
                        try:
                            # Información del estudiante
                            user_data = calificacion.get('user', {})
                            if not user_data:
                                continue
                                
                            estudiante_nombre = user_data.get('name', 'Sin nombre')
                            estudiante_sis_id = user_data.get('sis_user_id', 'Sin SIS ID')
                            
                            # Información de la calificación
                            nota_obtenida = calificacion.get('score')
                            if nota_obtenida is None:
                                nota_obtenida = 'Sin calificar'
                            
                            # Crear registro de nota
                            registro_notas.append({
                                'Nombre_Estudiante': estudiante_nombre,
                                'ID_SIS_Estudiante': estudiante_sis_id,
                                'Nombre_Curso': curso_nombre,
                                'ID_Curso': curso['id'],
                                'ID_SIS_Curso': sis_course_id,
                                'URL_Curso': course_url,
                                'ID_Actividad': actividad_id,
                                'Nombre_Actividad': actividad_nombre,
                                'Nota_Obtenida': nota_obtenida,
                                'Ponderacion_Maxima': ponderacion_maxima,
                                'Periodo_ID': periodo_id,
                                'Codigo_Curso': curso_codigo,
                                'Estado_Submision': calificacion.get('workflow_state', 'unknown'),
                                'Fecha_Submision': calificacion.get('submitted_at', 'No enviado'),
                                'Intentos': calificacion.get('attempt', 0),
                                'Tarde': 'Sí' if calificacion.get('late', False) else 'No'
                            })
                            
                            calificaciones_periodo += 1
                            
                        except Exception as e:
                            logging.error(f"      ❌ Error procesando calificación: {str(e)}")
                            continue
                
                cursos_procesados_periodo += 1
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                continue
        
        # Resumen del período
        resumen_por_periodo.append({
            'Periodo_ID': periodo_id,
            'Cursos_Procesados': cursos_procesados_periodo,
            'Total_Estudiantes': estudiantes_periodo,
            'Total_Actividades': actividades_periodo,
            'Total_Calificaciones': calificaciones_periodo,
            'Promedio_Estudiantes_Por_Curso': round(estudiantes_periodo / cursos_procesados_periodo, 2) if cursos_procesados_periodo > 0 else 0,
            'Promedio_Actividades_Por_Curso': round(actividades_periodo / cursos_procesados_periodo, 2) if cursos_procesados_periodo > 0 else 0
        })
        
        total_cursos_global += cursos_procesados_periodo
        total_estudiantes_global += estudiantes_periodo
        total_actividades_global += actividades_periodo
        total_calificaciones_global += calificaciones_periodo
        
        logging.info(f"📊 RESUMEN PERÍODO {periodo_id}:")
        logging.info(f"   • Cursos procesados: {cursos_procesados_periodo}")
        logging.info(f"   • Total estudiantes: {estudiantes_periodo}")
        logging.info(f"   • Total actividades: {actividades_periodo}")
        logging.info(f"   • Total calificaciones: {calificaciones_periodo}")
    
    # Crear DataFrames
    df_notas = pd.DataFrame(registro_notas)
    df_resumen_periodos = pd.DataFrame(resumen_por_periodo)
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = f"informe_notas_estudiantes_{periodos_str}_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todas las notas
        df_notas.to_excel(writer, sheet_name='Notas_Detalladas', index=False)
        
        # Hoja con resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja con estadísticas globales
        estadisticas_data = {
            'Métrica': [
                'Períodos Analizados',
                'Total Cursos Procesados',
                'Total Estudiantes',
                'Total Actividades',
                'Total Calificaciones Procesadas',
                'Promedio Estudiantes por Curso',
                'Promedio Actividades por Curso',
                'Promedio Calificaciones por Estudiante',
                'Fecha del Informe'
            ],
            'Valor': [
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_global,
                total_estudiantes_global,
                total_actividades_global,
                total_calificaciones_global,
                round(total_estudiantes_global / total_cursos_global, 2) if total_cursos_global > 0 else 0,
                round(total_actividades_global / total_cursos_global, 2) if total_cursos_global > 0 else 0,
                round(total_calificaciones_global / total_estudiantes_global, 2) if total_estudiantes_global > 0 else 0,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas = pd.DataFrame(estadisticas_data)
        df_estadisticas.to_excel(writer, sheet_name='Estadisticas_Globales', index=False)
        
        # Análisis por período individual
        for periodo_id in cursos_por_periodo.keys():
            df_periodo = df_notas[df_notas['Periodo_ID'] == periodo_id]
            if not df_periodo.empty:
                # Notas por curso del período
                df_periodo_filtrado = df_periodo[['Nombre_Estudiante', 'ID_SIS_Estudiante', 
                                                'Nombre_Curso', 'Codigo_Curso', 'ID_SIS_Curso',
                                                'Nombre_Actividad', 'Nota_Obtenida', 'Ponderacion_Maxima',
                                                'Estado_Submision', 'Tarde']]
                df_periodo_filtrado.to_excel(writer, sheet_name=f'Notas_P{periodo_id}', index=False)
        
        # Análisis de estudiantes sin calificar
        sin_calificar = df_notas[df_notas['Nota_Obtenida'] == 'Sin calificar']
        if not sin_calificar.empty:
            sin_calificar_filtrado = sin_calificar[['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante',
                                                  'Nombre_Curso', 'Codigo_Curso', 'Nombre_Actividad',
                                                  'Ponderacion_Maxima', 'Estado_Submision']]
            sin_calificar_filtrado.to_excel(writer, sheet_name='Sin_Calificar', index=False)
        
        # Análisis de entregas tardías
        entregas_tardias = df_notas[df_notas['Tarde'] == 'Sí']
        if not entregas_tardias.empty:
            tardias_filtrado = entregas_tardias[['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante',
                                               'Nombre_Curso', 'Codigo_Curso', 'Nombre_Actividad',
                                               'Nota_Obtenida', 'Ponderacion_Maxima', 'Fecha_Submision']]
            tardias_filtrado.to_excel(writer, sheet_name='Entregas_Tardias', index=False)
        
        # Resumen de notas por estudiante
        if not df_notas.empty:
            # Agrupar por estudiante para obtener estadísticas
            estudiantes_stats = df_notas.groupby(['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante']).agg({
                'Nota_Obtenida': ['count'],
                'Ponderacion_Maxima': ['sum'],
                'Nombre_Curso': lambda x: len(x.unique())  # Cantidad de cursos
            }).round(2)
            
            estudiantes_stats.columns = ['Total_Actividades', 'Ponderacion_Total', 'Cursos_Matriculado']
            estudiantes_stats = estudiantes_stats.reset_index()
            estudiantes_stats.to_excel(writer, sheet_name='Resumen_Estudiantes', index=False)
    
    logging.info(f"📤 Informe de notas generado exitosamente: {nombre_archivo}")
    logging.info(f"📊 ESTADÍSTICAS FINALES:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Cursos procesados: {total_cursos_global}")
    logging.info(f"   • Estudiantes: {total_estudiantes_global}")
    logging.info(f"   • Actividades: {total_actividades_global}")
    logging.info(f"   • Calificaciones procesadas: {total_calificaciones_global}")

    return nombre_archivo


def generar_informe_notas_por_curso_multiperiodo(api, cursos_por_periodo):
    """
    Genera informe de nota final por estudiante por curso para múltiples períodos.
    Puntos_Obtenidos: suma de scores entregados (escala real del curso, ej. 0-500).
    Puntos_Posibles:  suma de points_possible de todas las actividades.
    """
    logging.info("📊 Generando informe de notas por curso para múltiples períodos...")

    registro = []

    for periodo_id, cursos in cursos_por_periodo.items():
        logging.info(f"🎓 Período {periodo_id}: {len(cursos)} cursos")
        for i, curso in enumerate(cursos, 1):
            course_id = curso['id']
            curso_nombre = curso.get('name', 'Sin nombre')
            logging.info(f"  📘 Curso {i}/{len(cursos)}: {curso_nombre} (ID: {course_id})")

            # Obtener lista de estudiantes matriculados (con user info)
            enrollments = api.obtener_notas_curso(course_id)

            # Obtener todas las submissions del curso y acumular puntos por user_id
            submissions = api.obtener_submissions_curso(course_id)
            puntos_por_estudiante = {}
            for sub in submissions:
                uid = sub.get('user_id')
                if uid not in puntos_por_estudiante:
                    puntos_por_estudiante[uid] = {'obtenidos': 0.0, 'posibles': 0.0, 'calificadas': 0}
                score = sub.get('score')
                posibles = (sub.get('assignment') or {}).get('points_possible')
                if score is not None:
                    try:
                        puntos_por_estudiante[uid]['obtenidos'] += float(score)
                        puntos_por_estudiante[uid]['calificadas'] += 1
                    except (ValueError, TypeError):
                        pass
                if posibles is not None:
                    try:
                        puntos_por_estudiante[uid]['posibles'] += float(posibles)
                    except (ValueError, TypeError):
                        pass

            for enrollment in enrollments:
                user = enrollment.get('user', {})
                uid = enrollment.get('user_id')
                pts = puntos_por_estudiante.get(uid, {'obtenidos': 0.0, 'posibles': 0.0, 'calificadas': 0})
                registro.append({
                    'Nombre_Estudiante':      user.get('name', 'Sin nombre'),
                    'ID_SIS_Estudiante':      user.get('sis_user_id', 'Sin SIS ID'),
                    'Nombre_Curso':           curso_nombre,
                    'ID_Curso':               course_id,
                    'ID_SIS_Curso':           curso.get('sis_course_id', 'Sin SIS ID'),
                    'Codigo_Curso':           curso.get('course_code', 'Sin código'),
                    'Periodo_ID':             periodo_id,
                    'URL_Curso':              f"https://poli.instructure.com/courses/{course_id}",
                    'Puntos_Obtenidos':       round(pts['obtenidos'], 2),
                    'Puntos_Posibles':        round(pts['posibles'], 2),
                    'Actividades_Calificadas': pts['calificadas'],
                    'Estado_Matricula':       enrollment.get('enrollment_state', 'unknown'),
                })

    df = pd.DataFrame(registro)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = f"informe_notas_por_curso_{periodos_str}_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Notas_Por_Curso', index=False)

        for periodo_id in cursos_por_periodo.keys():
            df_p = df[df['Periodo_ID'] == periodo_id]
            if not df_p.empty:
                df_p.to_excel(writer, sheet_name=f'Notas_P{periodo_id}', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo} ({len(df)} registros)")
    return nombre_archivo


def mostrar_resumen_periodos(cursos_por_periodo):
    """
    Muestra un resumen de los períodos cargados
    """
    print("\n📊 PERÍODOS CARGADOS:")
    total_cursos = 0
    for periodo_id, cursos in cursos_por_periodo.items():
        print(f"  🎓 Período {periodo_id}: {len(cursos)} cursos")
        total_cursos += len(cursos)
    print(f"  🎯 TOTAL: {total_cursos} cursos en {len(cursos_por_periodo)} período(s)")

# ---------------------- SELECCIÓN DE TIPO DE INFORME ----------------------
def seleccionar_tipo_informe():
    print("\n📋 TIPO DE INFORME A GENERAR")
    print("  a) Nota por ACTIVIDAD  — detalle de cada actividad por estudiante")
    print("  b) Nota por CURSO      — nota final del curso por estudiante")
    print("  c) AMBOS               — genera los dos informes")
    while True:
        tipo = input("Seleccione tipo (a/b/c): ").strip().lower()
        if tipo in ('a', 'b', 'c'):
            return tipo
        print("❌ Opción inválida. Ingrese a, b o c.")


# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()
    
    parser = argparse.ArgumentParser(description="Canvas LMS - Generador de Informe de Notas")
    parser.add_argument('--api_url', type=str, default='https://poli.instructure.com/api/v1/', 
                       help='URL base de la API de Canvas')
    parser.add_argument('--account_id', type=int, default=1, help='ID de la cuenta Canvas')
    args = parser.parse_args()

    token = get_access_token()
    api = CanvasAPI(args.api_url, token)

    # Variables globales de estado
    cursos_por_periodo = {}
    periodos_list = []
    cursos_especificos = []
    modo_seleccion = None  # 'periodos' o 'especificos'

    while True:
        print("\n" + "="*80)
        print("🎓 CANVAS LMS - GENERADOR DE INFORMES DE NOTAS")
        print("="*80)
        
        # Mostrar estado actual
        if modo_seleccion == 'periodos' and cursos_por_periodo:
            total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
            print(f"📊 Modo actual: PERÍODOS COMPLETOS ({len(cursos_por_periodo)} período(s), {total_cursos} cursos)")
        elif modo_seleccion == 'especificos' and cursos_especificos:
            print(f"📊 Modo actual: CURSOS ESPECÍFICOS ({len(cursos_especificos)} curso(s) seleccionados)")
        else:
            print(f"📊 Modo actual: NO CONFIGURADO")
        
        print("\n🧭 MENÚ PRINCIPAL")
        print("-" * 80)
        print("CONFIGURACIÓN:")
        print("  1. 📅 Configurar por PERÍODOS ACADÉMICOS (todos los cursos de uno o más períodos)")
        print("  2. 🎯 Seleccionar CURSOS ESPECÍFICOS")
        print("     ├─ a) Por IDs de curso")
        print("     ├─ b) Búsqueda por nombre/código")
        print("     ├─ c) Desde archivo (CSV/TXT)")
        print()
        print("REPORTES:")
        print("  3. 📊 Generar informe de notas (configuración actual)")
        print("  4. 📋 Ver resumen de configuración actual")
        print()
        print("OPCIONES:")
        print("  5. 🔄 Cambiar modo de selección")
        print("  6. 🚪 Salir")
        print("-" * 80)
        
        opcion = input("Seleccione una opción: ").strip()

        # ============ OPCIÓN 1: PERÍODOS ACADÉMICOS ============
        if opcion == "1":
            print("\n📅 CONFIGURACIÓN POR PERÍODOS ACADÉMICOS")
            print("Esta opción procesará TODOS los cursos de los períodos seleccionados")
            
            periodos_list = obtener_periodos_usuario()
            cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
            
            total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
            if total_cursos > 0:
                modo_seleccion = 'periodos'
                cursos_especificos = []  # Limpiar selección específica
                mostrar_resumen_periodos(cursos_por_periodo)
            else:
                logging.error("❌ No se encontraron cursos en los períodos especificados")

        # ============ OPCIÓN 2: CURSOS ESPECÍFICOS ============
        elif opcion == "2":
            print("\n🎯 SELECCIÓN DE CURSOS ESPECÍFICOS")
            print("Elija el método de selección:")
            print("  a) Ingresar IDs de curso manualmente")
            print("  b) Buscar por nombre o código de curso")
            print("  c) Cargar desde archivo CSV/TXT")
            print("  d) Volver al menú principal")
            
            sub_opcion = input("Seleccione método (a/b/c/d): ").strip().lower()
            
            if sub_opcion == 'a':
                # Selección por IDs
                cursos_ids = obtener_cursos_especificos_por_ids()
                if cursos_ids:
                    cursos_especificos = obtener_info_cursos_por_ids(api, cursos_ids)
                    if cursos_especificos:
                        modo_seleccion = 'especificos'
                        cursos_por_periodo = {}  # Limpiar selección por períodos
            
            elif sub_opcion == 'b':
                # Búsqueda por nombre/código
                if not periodos_list:
                    print("\n⚠️ Primero debe especificar períodos académicos para buscar")
                    periodos_list = obtener_periodos_usuario()
                
                if periodos_list:
                    cursos_encontrados = buscar_cursos_por_criterio(api, args.account_id, periodos_list)
                    if cursos_encontrados:
                        cursos_especificos = mostrar_y_seleccionar_cursos(cursos_encontrados)
                        if cursos_especificos:
                            modo_seleccion = 'especificos'
                            cursos_por_periodo = {}
            
            elif sub_opcion == 'c':
                # Cargar desde archivo
                cursos_especificos = cargar_cursos_desde_archivo(api)
                if cursos_especificos:
                    modo_seleccion = 'especificos'
                    cursos_por_periodo = {}

        # ============ OPCIÓN 3: GENERAR INFORME ============
        elif opcion == "3":
            if modo_seleccion == 'periodos' and cursos_por_periodo:
                total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
                print(f"\n🚀 Configuración: {total_cursos} cursos de {len(cursos_por_periodo)} período(s)")
                print("⏳ Este proceso puede tomar varios minutos...")

                tipo_informe = seleccionar_tipo_informe()
                confirmacion = input("¿Desea continuar? (s/N): ").strip().lower()
                if confirmacion == 's':
                    try:
                        if tipo_informe in ('a', 'c'):
                            archivo = generar_informe_notas_multiperiodo(api, cursos_por_periodo)
                            print(f"\n✅ Informe por actividad: {archivo}")
                        if tipo_informe in ('b', 'c'):
                            archivo = generar_informe_notas_por_curso_multiperiodo(api, cursos_por_periodo)
                            print(f"\n✅ Informe por curso: {archivo}")
                    except Exception as e:
                        logging.error(f"❌ Error generando informe: {str(e)}")

            elif modo_seleccion == 'especificos' and cursos_especificos:
                print(f"\n🚀 Configuración: {len(cursos_especificos)} curso(s) específico(s)")

                tipo_informe = seleccionar_tipo_informe()
                confirmacion = input("¿Desea continuar? (s/N): ").strip().lower()
                if confirmacion == 's':
                    try:
                        if tipo_informe in ('a', 'c'):
                            archivo = generar_informe_cursos_especificos(api, cursos_especificos)
                            print(f"\n✅ Informe por actividad: {archivo}")
                        if tipo_informe in ('b', 'c'):
                            archivo = generar_informe_notas_por_curso_especificos(api, cursos_especificos)
                            print(f"\n✅ Informe por curso: {archivo}")
                    except Exception as e:
                        logging.error(f"❌ Error generando informe: {str(e)}")

            else:
                print("⚠️ Primero debe configurar cursos (opción 1 o 2)")

        # ============ OPCIÓN 4: VER RESUMEN ============
        elif opcion == "4":
            print("\n📋 RESUMEN DE CONFIGURACIÓN ACTUAL")
            print("=" * 80)
            
            if modo_seleccion == 'periodos' and cursos_por_periodo:
                mostrar_resumen_periodos(cursos_por_periodo)
            
            elif modo_seleccion == 'especificos' and cursos_especificos:
                print(f"Modo: CURSOS ESPECÍFICOS")
                print(f"Total de cursos seleccionados: {len(cursos_especificos)}\n")
                
                for i, curso in enumerate(cursos_especificos, 1):
                    print(f"{i:3d}. [ID: {curso.get('id'):6d}] "
                          f"{curso.get('course_code', 'N/A'):15s} - "
                          f"{curso.get('name', 'Sin nombre')[:50]}")
            
            else:
                print("⚠️ No hay configuración activa")

        # ============ OPCIÓN 5: CAMBIAR MODO ============
        elif opcion == "5":
            print("\n🔄 ¿Desea limpiar la configuración actual?")
            confirmacion = input("Esto eliminará la selección actual (s/N): ").strip().lower()
            if confirmacion == 's':
                cursos_por_periodo = {}
                cursos_especificos = []
                periodos_list = []
                modo_seleccion = None
                print("✅ Configuración limpiada")

        # ============ OPCIÓN 6: SALIR ============
        elif opcion == "6":
            print("👋 Saliendo de la aplicación...")
            break
        
        else:
            print("❌ Opción inválida. Intente de nuevo.")


if __name__ == "__main__":
    main()