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

# ---------------------- NUEVA FUNCIÓN: SELECCIÓN DE CURSOS PARA INFORMES ----------------------
def seleccionar_cursos_para_informe(cursos_por_periodo):
    """
    Pregunta al usuario si desea generar el informe para todos los cursos o IDs específicos
    Retorna una tupla (tipo_seleccion, ids_cursos, cursos_filtrados)
    - tipo_seleccion: 'todos' o 'especificos'
    - ids_cursos: lista de IDs si es específico, None si es todos
    - cursos_filtrados: diccionario con cursos filtrados por período
    """
    print("\n🎯 SELECCIÓN DE CURSOS PARA EL INFORME")
    print("1. Generar informe para TODOS los cursos de todos los períodos")
    print("2. Generar informe para cursos ESPECÍFICOS (IDs separados por coma)")
    
    while True:
        opcion = input("Seleccione una opción (1-2): ").strip()
        
        if opcion == "1":
            # Retornar todos los cursos
            total = sum(len(cursos) for cursos in cursos_por_periodo.values())
            print(f"✅ Se procesarán TODOS los cursos ({total} cursos en total)")
            return 'todos', None, cursos_por_periodo
            
        elif opcion == "2":
            # Solicitar IDs específicos
            ids_input = input("\n🔎 Ingrese los IDs de cursos separados por coma: ").strip()
            
            if not ids_input:
                print("❌ Debe ingresar al menos un ID")
                continue
            
            # Procesar IDs
            ids_solicitados = [i.strip() for i in ids_input.split(",") if i.strip().isdigit()]
            
            if not ids_solicitados:
                print("❌ No se ingresaron IDs válidos")
                continue
            
            # Buscar los cursos en todos los períodos
            cursos_filtrados = {}
            cursos_encontrados = []
            cursos_no_encontrados = []
            
            for curso_id in ids_solicitados:
                encontrado = False
                for periodo_id, cursos_periodo in cursos_por_periodo.items():
                    curso = next((c for c in cursos_periodo if str(c['id']) == curso_id), None)
                    if curso:
                        if periodo_id not in cursos_filtrados:
                            cursos_filtrados[periodo_id] = []
                        cursos_filtrados[periodo_id].append(curso)
                        cursos_encontrados.append(curso_id)
                        encontrado = True
                        break
                
                if not encontrado:
                    cursos_no_encontrados.append(curso_id)
            
            # Mostrar resultado de la búsqueda
            if cursos_encontrados:
                print(f"\n✅ Cursos encontrados: {len(cursos_encontrados)}")
                for periodo_id, cursos in cursos_filtrados.items():
                    print(f"   📘 Período {periodo_id}: {len(cursos)} curso(s)")
                    for curso in cursos:
                        print(f"      • ID {curso['id']}: {curso.get('name', 'Sin nombre')}")
            
            if cursos_no_encontrados:
                print(f"\n⚠️ Cursos NO encontrados: {', '.join(cursos_no_encontrados)}")
            
            if not cursos_encontrados:
                print("\n❌ No se encontró ningún curso válido. Intente nuevamente.")
                continue
            
            confirmacion = input("\n¿Desea continuar con estos cursos? (s/N): ").strip().lower()
            if confirmacion == 's':
                return 'especificos', ids_solicitados, cursos_filtrados
            else:
                print("❌ Operación cancelada")
                continue
        else:
            print("❌ Opción inválida. Intente nuevamente.")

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
                logging.warning(f"⚠️ Código de respuesta {response.status_code} para curso {course_id}")
        except requests.exceptions.Timeout:
            logging.error(f"❌ Timeout al obtener grupos del curso {course_id}")
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al obtener grupos del curso {course_id}: {str(e)}")
        
        return []

    def verificar_tiene_subgrupos(self, course_id):
        """
        Verifica si un curso tiene un conjunto de grupos llamado 'SUBGRUPOS'
        Retorna 'SÍ', 'NO' o 'ERROR'
        """
        try:
            conjuntos = self.obtener_conjuntos_grupos(course_id)
            
            for conjunto in conjuntos:
                nombre_conjunto = conjunto.get('name', '').upper().strip()
                if nombre_conjunto == 'SUBGRUPOS':
                    return 'SÍ'
            
            return 'NO'
        except Exception as e:
            logging.error(f"❌ Error verificando subgrupos en curso {course_id}: {str(e)}")
            return 'ERROR'
    
    def obtener_profesores_curso(self, course_id):
        """
        Obtiene la información de los profesores de un curso específico
        Retorna una lista con la información de los profesores
        """
        url = f"{self.api_url}courses/{course_id}/users"
        params = {"enrollment_type": "teacher", "per_page": 100}
        
        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=10)
            if response.status_code == 200:
                profesores = response.json()
                return profesores
            elif response.status_code == 401:
                logging.warning(f"⚠️ Sin autorización para obtener profesores del curso {course_id}")
            elif response.status_code == 404:
                logging.warning(f"⚠️ Curso {course_id} no encontrado")
            else:
                logging.warning(f"⚠️ Código de respuesta {response.status_code} para profesores del curso {course_id}")
        except requests.exceptions.Timeout:
            logging.error(f"❌ Timeout al obtener profesores del curso {course_id}")
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al obtener profesores del curso {course_id}: {str(e)}")
        
        return []

    def obtener_estudiantes_matriculados(self, course_id):
        """
        Obtiene la cantidad de estudiantes matriculados en un curso
        Retorna el número de estudiantes o 0 si hay error
        """
        url = f"{self.api_url}courses/{course_id}/users"
        params = {"enrollment_type": "student", "per_page": 100}
        
        try:
            estudiantes_total = 0
            
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=10)
                if response.status_code == 200:
                    estudiantes = response.json()
                    estudiantes_total += len(estudiantes)
                    # Verificar si hay más páginas
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None  # Solo usar params en la primera solicitud
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para obtener estudiantes del curso {course_id}")
                    return 0
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado")
                    return 0
                else:
                    logging.warning(f"⚠️ Código de respuesta {response.status_code} para estudiantes del curso {course_id}")
                    return 0
            
            return estudiantes_total
            
        except requests.exceptions.Timeout:
            logging.error(f"❌ Timeout al obtener estudiantes del curso {course_id}")
            return 0
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al obtener estudiantes del curso {course_id}: {str(e)}")
            return 0

    def procesar_informacion_profesor(self, profesores):
        """
        Procesa la lista de profesores y retorna nombres y emails formateados
        """
        if not profesores:
            return "Sin profesor asignado", "Sin email"
        
        nombres_profesores = []
        emails_profesores = []
        
        for profesor in profesores:
            nombre = profesor.get('name', 'Sin nombre')
            email = profesor.get('email', profesor.get('login_id', 'Sin email'))
            
            nombres_profesores.append(nombre)
            emails_profesores.append(email)
        
        # Si hay múltiples profesores, separarlos con " | "
        nombres_str = " | ".join(nombres_profesores)
        emails_str = " | ".join(emails_profesores)
        
        return nombres_str, emails_str
    

# ---------------------- INFORME DE ACTIVIDADES MULTI-PERÍODO (MODIFICADO) ----------------------
def generar_informe_actividades_multiperiodo(api, cursos_por_periodo, ids_cursos_filtrar=None):
    """
    Genera un informe Excel con la sumatoria de actividades y ponderaciones por curso
    para múltiples períodos académicos (INCLUYE VERIFICACIÓN DE SUBGRUPOS Y NUEVA INFO)
    
    Parámetros:
    - api: Instancia de CanvasAPI
    - cursos_por_periodo: Diccionario con cursos organizados por período
    - ids_cursos_filtrar: Lista de IDs de cursos a procesar (None = todos)
    """
    if ids_cursos_filtrar:
        logging.info(f"📊 Generando informe de actividades para {len(ids_cursos_filtrar)} curso(s) específico(s)...")
    else:
        logging.info("📊 Generando informe de actividades y ponderaciones para múltiples períodos...")
    
    informe_data = []
    resumen_por_periodo = []
    total_cursos_global = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PROCESANDO PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        total_actividades_periodo = 0
        total_ponderacion_periodo = 0
        total_cursos = len(cursos_periodo)
        total_cursos_global += total_cursos
        cursos_con_subgrupos = 0
        total_estudiantes_periodo = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            # Filtrar por IDs si se especificaron
            if ids_cursos_filtrar and str(curso['id']) not in ids_cursos_filtrar:
                continue
                
            logging.info(f"📘 Procesando curso {i}/{total_cursos}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            
            try:
                # Verificar si tiene SUBGRUPOS
                logging.info(f"🔍 Verificando conjuntos de grupos para curso {curso['id']}...")
                tiene_subgrupos = api.verificar_tiene_subgrupos(curso['id'])
                
                if tiene_subgrupos == 'SÍ':
                    cursos_con_subgrupos += 1
                    logging.info(f"  ✅ Curso {curso['id']} tiene conjunto SUBGRUPOS")
                elif tiene_subgrupos == 'NO':
                    logging.info(f"  ❌ Curso {curso['id']} NO tiene conjunto SUBGRUPOS")
                else:
                    logging.warning(f"  ⚠️ Error verificando SUBGRUPOS en curso {curso['id']}")
                
                # Obtener información de profesores
                logging.info(f"👨‍🏫 Obteniendo profesores del curso {curso['id']}...")
                profesores = api.obtener_profesores_curso(curso['id'])
                nombres_profesores, emails_profesores = api.procesar_informacion_profesor(profesores)
                logging.info(f"  🎓 Profesores: {nombres_profesores}")
                
                # Obtener cantidad de estudiantes matriculados
                logging.info(f"👥 Contando estudiantes matriculados en curso {curso['id']}...")
                cantidad_estudiantes = api.obtener_estudiantes_matriculados(curso['id'])
                total_estudiantes_periodo += cantidad_estudiantes
                logging.info(f"  📊 Estudiantes matriculados: {cantidad_estudiantes}")
                
                # Obtener actividades
                actividades = api.obtener_actividades_canvas(curso['id'])
                cantidad_actividades = len(actividades)
                total_actividades_periodo += cantidad_actividades
                
                # Calcular ponderación máxima (suma de points_possible)
                ponderacion_maxima = 0
                detalle_actividades = []
                tipos_actividad = {}
                
                for actividad in actividades:
                    # Obtener puntos posibles de la actividad
                    puntos = actividad.get('points_possible', 0)
                    if puntos is None:
                        puntos = 0
                    
                    ponderacion_maxima += puntos
                    
                    # Guardar detalle de la actividad para logging
                    detalle_actividades.append({
                        'nombre': actividad.get('name', 'Sin nombre'),
                        'puntos': puntos
                    })
                    
                    # Clasificar actividades por tipo si es posible
                    submission_types = actividad.get('submission_types', ['unknown'])
                    for tipo in submission_types:
                        tipos_actividad[tipo] = tipos_actividad.get(tipo, 0) + 1
                
                total_ponderacion_periodo += ponderacion_maxima
                
                # Log detallado para el curso actual
                if cantidad_actividades > 0:
                    logging.info(f"  📊 DESGLOSE DE PONDERACIONES:")
                    for act_detalle in detalle_actividades:
                        logging.info(f"    • {act_detalle['nombre']}: {act_detalle['puntos']} puntos")
                    logging.info(f"  🎯 PONDERACIÓN MÁXIMA TOTAL: {ponderacion_maxima} puntos")
                
                # Datos del curso (incluyendo nuevas columnas)
                informe_data.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'SIS_Course_ID': curso.get('sis_course_id', 'Sin SIS ID'),
                    'Nombre_Profesor': nombres_profesores,
                    'Email_Profesor': emails_profesores,
                    'Estudiantes_Matriculados': cantidad_estudiantes,
                    'Total_Actividades': cantidad_actividades,
                    'Ponderacion_Maxima': ponderacion_maxima,
                    'Tiene_Subgrupos': tiene_subgrupos,
                    'Estado_Curso': curso.get('workflow_state', 'unknown'),
                    'Fecha_Inicio': curso.get('start_at', 'No definida'),
                    'Fecha_Fin': curso.get('end_at', 'No definida'),
                    'Tipos_Actividades': str(tipos_actividad) if tipos_actividad else 'Sin actividades',
                    'Detalle_Actividades': str(detalle_actividades) if detalle_actividades else 'Sin actividades'
                })
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                informe_data.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'SIS_Course_ID': curso.get('sis_course_id', 'Sin SIS ID'),
                    'Nombre_Profesor': 'Error',
                    'Email_Profesor': 'Error',
                    'Estudiantes_Matriculados': 0,
                    'Total_Actividades': 0,
                    'Ponderacion_Maxima': 0,
                    'Tiene_Subgrupos': 'ERROR',
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio': 'Error',
                    'Fecha_Fin': 'Error',
                    'Tipos_Actividades': f'Error: {str(e)}',
                    'Detalle_Actividades': f'Error: {str(e)}'
                })
        
        # Resumen del período actual (incluyendo info de subgrupos y estudiantes)
        promedio_actividades_periodo = total_actividades_periodo / total_cursos if total_cursos > 0 else 0
        promedio_ponderacion_periodo = total_ponderacion_periodo / total_cursos if total_cursos > 0 else 0
        promedio_estudiantes_periodo = total_estudiantes_periodo / total_cursos if total_cursos > 0 else 0
        porcentaje_subgrupos = (cursos_con_subgrupos / total_cursos * 100) if total_cursos > 0 else 0
        
        resumen_por_periodo.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': total_cursos,
            'Cursos_Con_Subgrupos': cursos_con_subgrupos,
            'Porcentaje_Con_Subgrupos': round(porcentaje_subgrupos, 2),
            'Total_Estudiantes': total_estudiantes_periodo,
            'Promedio_Estudiantes': round(promedio_estudiantes_periodo, 2),
            'Total_Actividades': total_actividades_periodo,
            'Total_Ponderacion': total_ponderacion_periodo,
            'Promedio_Actividades': round(promedio_actividades_periodo, 2),
            'Promedio_Ponderacion': round(promedio_ponderacion_periodo, 2)
        })
        
        logging.info(f"📊 RESUMEN PERÍODO {periodo_id}:")
        logging.info(f"   • Cursos: {total_cursos}")
        logging.info(f"   • Cursos con SUBGRUPOS: {cursos_con_subgrupos} ({porcentaje_subgrupos:.1f}%)")
        logging.info(f"   • Total estudiantes: {total_estudiantes_periodo}")
        logging.info(f"   • Promedio estudiantes/curso: {promedio_estudiantes_periodo:.1f}")
        logging.info(f"   • Actividades: {total_actividades_periodo}")
        logging.info(f"   • Ponderación total: {total_ponderacion_periodo}")
    
    # Crear DataFrame y generar archivo Excel
    df_informe = pd.DataFrame(informe_data)
    df_resumen_periodos = pd.DataFrame(resumen_por_periodo)
    
    # Estadísticas globales (incluyendo subgrupos y estudiantes)
    total_cursos_procesados = len(df_informe)
    total_actividades_global = df_informe['Total_Actividades'].sum()
    total_ponderacion_global = df_informe['Ponderacion_Maxima'].sum()
    total_estudiantes_global = df_informe['Estudiantes_Matriculados'].sum()
    promedio_actividades_global = df_informe['Total_Actividades'].mean()
    promedio_ponderacion_global = df_informe['Ponderacion_Maxima'].mean()
    promedio_estudiantes_global = df_informe['Estudiantes_Matriculados'].mean()
    cursos_sin_actividades = len(df_informe[df_informe['Total_Actividades'] == 0])
    cursos_sin_ponderacion = len(df_informe[df_informe['Ponderacion_Maxima'] == 0])
    cursos_sin_estudiantes = len(df_informe[df_informe['Estudiantes_Matriculados'] == 0])
    cursos_con_subgrupos_global = len(df_informe[df_informe['Tiene_Subgrupos'] == 'SÍ'])
    cursos_sin_subgrupos_global = len(df_informe[df_informe['Tiene_Subgrupos'] == 'NO'])
    cursos_error_subgrupos = len(df_informe[df_informe['Tiene_Subgrupos'] == 'ERROR'])
    porcentaje_subgrupos_global = (cursos_con_subgrupos_global / total_cursos_procesados * 100) if total_cursos_procesados > 0 else 0
    
    # Crear archivo Excel con múltiples hojas
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    
    # Agregar indicador si es filtrado
    filtro_str = f"_filtrado_{len(informe_data)}_cursos" if ids_cursos_filtrar else ""
    nombre_archivo = os.path.join(OUTPUT_DIR, f"informe_actividades_multiperiodo_{periodos_str}.xlsx")
    
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con datos detallados
        df_informe.to_excel(writer, sheet_name='Detalle_Cursos', index=False)
        
        # Hoja con resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja con resumen estadístico global (actualizada con subgrupos y estudiantes)
        tipo_informe = f"Filtrado ({len(informe_data)} cursos)" if ids_cursos_filtrar else f"Todos ({total_cursos_procesados} cursos)"
        
        resumen_global_data = {
            'Métrica': [
                'Tipo de Informe',
                'Períodos Analizados',
                'Total Cursos Analizados',
                'Cursos con SUBGRUPOS',
                'Cursos sin SUBGRUPOS',
                'Cursos con ERROR en SUBGRUPOS',
                'Porcentaje con SUBGRUPOS',
                'Total Estudiantes Matriculados',
                'Promedio Estudiantes por Curso',
                'Cursos sin Estudiantes',
                'Total Actividades',
                'Total Ponderación Máxima',
                'Promedio Actividades por Curso',
                'Promedio Ponderación por Curso',
                'Cursos sin Actividades',
                'Cursos sin Ponderación',
                'Fecha del Informe'
            ],
            'Valor': [
                tipo_informe,
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_procesados,
                cursos_con_subgrupos_global,
                cursos_sin_subgrupos_global,
                cursos_error_subgrupos,
                f"{porcentaje_subgrupos_global:.2f}%",
                total_estudiantes_global,
                round(promedio_estudiantes_global, 2),
                cursos_sin_estudiantes,
                total_actividades_global,
                total_ponderacion_global,
                round(promedio_actividades_global, 2),
                round(promedio_ponderacion_global, 2),
                cursos_sin_actividades,
                cursos_sin_ponderacion,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_resumen_global = pd.DataFrame(resumen_global_data)
        df_resumen_global.to_excel(writer, sheet_name='Resumen_Global', index=False)
        
        # Análisis por período individual (incluyendo subgrupos y nueva info en TOP 10)
        for periodo_id in cursos_por_periodo.keys():
            df_periodo = df_informe[df_informe['Periodo_ID'] == periodo_id]
            if not df_periodo.empty:
                # Top 10 cursos con más actividades del período
                top_actividades = df_periodo.nlargest(10, 'Total_Actividades')[
                    ['Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
                     'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima', 'Tiene_Subgrupos']
                ]
                top_actividades.to_excel(writer, sheet_name=f'Top10_Act_P{periodo_id}', index=False)
                
                # Top 10 cursos con mayor ponderación del período
                top_ponderacion = df_periodo.nlargest(10, 'Ponderacion_Maxima')[
                    ['Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
                     'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima', 'Tiene_Subgrupos']
                ]
                top_ponderacion.to_excel(writer, sheet_name=f'Top10_Pond_P{periodo_id}', index=False)
                
                # Top 10 cursos con más estudiantes del período
                top_estudiantes = df_periodo.nlargest(10, 'Estudiantes_Matriculados')[
                    ['Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
                     'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima', 'Tiene_Subgrupos']
                ]
                top_estudiantes.to_excel(writer, sheet_name=f'Top10_Est_P{periodo_id}', index=False)
        
        # Hoja con cursos sin actividades (todos los períodos) - incluyendo nueva info
        cursos_vacios = df_informe[df_informe['Total_Actividades'] == 0][
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
             'Email_Profesor', 'Estudiantes_Matriculados', 'Estado_Curso', 'Ponderacion_Maxima', 'Tiene_Subgrupos']
        ]
        if not cursos_vacios.empty:
            cursos_vacios.to_excel(writer, sheet_name='Cursos_Sin_Actividades', index=False)
        
        # Cursos sin estudiantes matriculados
        cursos_sin_estudiantes_df = df_informe[df_informe['Estudiantes_Matriculados'] == 0][
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
             'Email_Profesor', 'Total_Actividades', 'Ponderacion_Maxima', 'Tiene_Subgrupos']
        ]
        if not cursos_sin_estudiantes_df.empty:
            cursos_sin_estudiantes_df.to_excel(writer, sheet_name='Cursos_Sin_Estudiantes', index=False)
        
        # Análisis específico de SUBGRUPOS por todos los períodos (incluyendo nueva info)
        analisis_subgrupos = df_informe[['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
                                        'Nombre_Profesor', 'Estudiantes_Matriculados',
                                        'Total_Actividades', 'Ponderacion_Maxima', 'Tiene_Subgrupos']]
        analisis_subgrupos.to_excel(writer, sheet_name='Analisis_Subgrupos', index=False)
        
        # Solo cursos CON subgrupos (todos los períodos) - incluyendo nueva info
        cursos_con_subgrupos_df = df_informe[df_informe['Tiene_Subgrupos'] == 'SÍ'][
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
             'Email_Profesor', 'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        if not cursos_con_subgrupos_df.empty:
            cursos_con_subgrupos_df.to_excel(writer, sheet_name='Cursos_Con_Subgrupos', index=False)
        
        # Solo cursos SIN subgrupos (todos los períodos) - incluyendo nueva info
        cursos_sin_subgrupos_df = df_informe[df_informe['Tiene_Subgrupos'] == 'NO'][
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
             'Email_Profesor', 'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        if not cursos_sin_subgrupos_df.empty:
            cursos_sin_subgrupos_df.to_excel(writer, sheet_name='Cursos_Sin_Subgrupos', index=False)
        
        # Cursos con errores en verificación de subgrupos - incluyendo nueva info
        cursos_error_subgrupos_df = df_informe[df_informe['Tiene_Subgrupos'] == 'ERROR'][
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor', 
             'Email_Profesor', 'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        if not cursos_error_subgrupos_df.empty:
            cursos_error_subgrupos_df.to_excel(writer, sheet_name='Cursos_Error_Subgrupos', index=False)
        
        # Resumen de profesores (profesores únicos y sus cursos)
        profesores_resumen = []
        for _, row in df_informe.iterrows():
            if row['Nombre_Profesor'] and row['Nombre_Profesor'] not in ['Sin profesor asignado', 'Error']:
                profesores = row['Nombre_Profesor'].split(' | ')
                emails = row['Email_Profesor'].split(' | ')
                
                for profesor, email in zip(profesores, emails):
                    profesores_resumen.append({
                        'Nombre_Profesor': profesor,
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
    logging.info(f"   • Total cursos procesados: {total_cursos_procesados}")
    logging.info(f"   • Total estudiantes: {total_estudiantes_global}")
    logging.info(f"   • Promedio estudiantes/curso: {promedio_estudiantes_global:.1f}")
    logging.info(f"   • Cursos con SUBGRUPOS: {cursos_con_subgrupos_global} ({porcentaje_subgrupos_global:.1f}%)")
    logging.info(f"   • Cursos sin SUBGRUPOS: {cursos_sin_subgrupos_global}")
    logging.info(f"   • Errores verificando SUBGRUPOS: {cursos_error_subgrupos}")
    logging.info(f"   • Total actividades: {total_actividades_global}")
    logging.info(f"   • Total ponderación: {total_ponderacion_global} puntos")
    
    return nombre_archivo

# ---------------------- INFORME DE FECHAS Y PONDERACIONES DETALLADAS MULTI-PERÍODO (MODIFICADO) ----------------------
def generar_informe_fechas_actividades_multiperiodo(api, cursos_por_periodo, ids_cursos_filtrar=None):
    """
    Genera un informe Excel con fechas de inicio, vencimiento, bloqueo y ponderaciones 
    de todas las actividades de múltiples períodos
    
    Parámetros:
    - api: Instancia de CanvasAPI
    - cursos_por_periodo: Diccionario con cursos organizados por período
    - ids_cursos_filtrar: Lista de IDs de cursos a procesar (None = todos)
    """
    if ids_cursos_filtrar:
        logging.info(f"📅 Generando informe detallado para {len(ids_cursos_filtrar)} curso(s) específico(s)...")
    else:
        logging.info("📅 Generando informe detallado de fechas y ponderaciones para múltiples períodos...")
    
    actividades_detalladas = []
    resumen_cursos = []
    resumen_periodos = []
    total_cursos_procesados = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PROCESANDO PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        total_actividades_periodo = 0
        total_ponderacion_periodo = 0
        cursos_procesados_periodo = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            # Filtrar por IDs si se especificaron
            if ids_cursos_filtrar and str(curso['id']) not in ids_cursos_filtrar:
                continue
            
            cursos_procesados_periodo += 1
            logging.info(f"📘 Procesando curso {i}/{len(cursos_periodo)}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            
            try:
                actividades = api.obtener_actividades_canvas(curso['id'])
                total_actividades_curso = len(actividades)
                ponderacion_total_curso = 0
                
                total_actividades_periodo += total_actividades_curso
                
                for actividad in actividades:
                    # Extraer fechas
                    fecha_inicio = actividad.get('unlock_at', 'No definida')
                    fecha_vencimiento = actividad.get('due_at', 'No definida')
                    fecha_bloqueo = actividad.get('lock_at', 'No definida')
                    
                    # Formatear fechas para mejor legibilidad
                    fecha_inicio_formateada = formatear_fecha(fecha_inicio)
                    fecha_vencimiento_formateada = formatear_fecha(fecha_vencimiento)
                    fecha_bloqueo_formateada = formatear_fecha(fecha_bloqueo)
                    
                    # Ponderación de la actividad
                    ponderacion = actividad.get('points_possible', 0)
                    if ponderacion is None:
                        ponderacion = 0
                    
                    ponderacion_total_curso += ponderacion
                    
                    # Información adicional de la actividad
                    tipo_submission = ', '.join(actividad.get('submission_types', ['No definido']))
                    estado_publicacion = actividad.get('published', False)
                    
                    actividades_detalladas.append({
                        'Periodo_ID': periodo_id,
                        'Curso_ID': curso['id'],
                        'Curso_Nombre': curso.get('name', 'Sin nombre'),
                        'Curso_Codigo': curso.get('course_code', 'Sin código'),
                        'Actividad_ID': actividad.get('id', 'Sin ID'),
                        'Actividad_Nombre': actividad.get('name', 'Sin nombre'),
                        'Ponderacion': ponderacion,
                        'Fecha_Inicio': fecha_inicio_formateada,
                        'Fecha_Vencimiento': fecha_vencimiento_formateada,
                        'Fecha_Bloqueo': fecha_bloqueo_formateada,
                        'Tipo_Submission': tipo_submission,
                        'Estado_Publicacion': 'Publicada' if estado_publicacion else 'No publicada',
                        'Descripcion': actividad.get('description', 'Sin descripción')[:100] + '...' if actividad.get('description') else 'Sin descripción'
                    })
                    
                    # Log de cada actividad procesada
                    logging.info(f"  ✅ {actividad.get('name', 'Sin nombre')} | {ponderacion} pts | Vence: {fecha_vencimiento_formateada}")
                
                total_ponderacion_periodo += ponderacion_total_curso
                
                # Resumen del curso
                resumen_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': total_actividades_curso,
                    'Ponderacion_Total': ponderacion_total_curso,
                    'Estado_Curso': curso.get('workflow_state', 'unknown'),
                    'Fecha_Inicio_Curso': curso.get('start_at', 'No definida'),
                    'Fecha_Fin_Curso': curso.get('end_at', 'No definida')
                })
                
                logging.info(f"  🎯 Total curso: {total_actividades_curso} actividades, {ponderacion_total_curso} puntos")
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                resumen_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': 0,
                    'Ponderacion_Total': 0,
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio_Curso': f'Error: {str(e)}',
                    'Fecha_Fin_Curso': f'Error: {str(e)}'
                })
        
        # Resumen del período
        total_cursos_procesados += cursos_procesados_periodo
        resumen_periodos.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': cursos_procesados_periodo,
            'Total_Actividades': total_actividades_periodo,
            'Total_Ponderacion': total_ponderacion_periodo,
            'Promedio_Actividades_Por_Curso': round(total_actividades_periodo / cursos_procesados_periodo, 2) if cursos_procesados_periodo > 0 else 0,
            'Promedio_Ponderacion_Por_Curso': round(total_ponderacion_periodo / cursos_procesados_periodo, 2) if cursos_procesados_periodo > 0 else 0
        })
        
        logging.info(f"🏁 PERÍODO {periodo_id} COMPLETADO:")
        logging.info(f"   • Total actividades: {total_actividades_periodo}")
        logging.info(f"   • Total ponderación: {total_ponderacion_periodo}")
    
    # Crear DataFrames
    df_actividades = pd.DataFrame(actividades_detalladas)
    df_resumen_cursos = pd.DataFrame(resumen_cursos)
    df_resumen_periodos = pd.DataFrame(resumen_periodos)
    
    # Estadísticas generales multi-período
    total_actividades_global = len(actividades_detalladas)
    total_ponderacion_global = df_resumen_cursos['Ponderacion_Total'].sum()
    actividades_con_fecha_vencimiento = len([a for a in actividades_detalladas if a['Fecha_Vencimiento'] != 'No definida'])
    actividades_sin_ponderacion = len([a for a in actividades_detalladas if a['Ponderacion'] == 0])
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    
    # Agregar indicador si es filtrado
    filtro_str = f"_filtrado_{total_cursos_procesados}_cursos" if ids_cursos_filtrar else ""
    nombre_archivo = os.path.join(OUTPUT_DIR, f"informe_actividades.xlsx")
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todas las actividades detalladas
        df_actividades.to_excel(writer, sheet_name='Actividades_Detalladas', index=False)
        
        # Hoja con resumen por cursos
        df_resumen_cursos.to_excel(writer, sheet_name='Resumen_Por_Cursos', index=False)
        
        # Hoja con resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja con estadísticas globales
        tipo_informe = f"Filtrado ({total_cursos_procesados} cursos)" if ids_cursos_filtrar else f"Todos ({total_cursos_procesados} cursos)"
        
        estadisticas_data = {
            'Métrica': [
                'Tipo de Informe',
                'Períodos Analizados',
                'Total Cursos Analizados',
                'Total Actividades Globales',
                'Total Ponderación Global',
                'Actividades con Fecha de Vencimiento',
                'Actividades sin Ponderación',
                'Promedio Actividades por Curso (Global)',
                'Promedio Ponderación por Curso (Global)',
                'Fecha del Informe'
            ],
            'Valor': [
                tipo_informe,
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_procesados,
                total_actividades_global,
                total_ponderacion_global,
                actividades_con_fecha_vencimiento,
                actividades_sin_ponderacion,
                round(total_actividades_global / total_cursos_procesados, 2) if total_cursos_procesados > 0 else 0,
                round(total_ponderacion_global / total_cursos_procesados, 2) if total_cursos_procesados > 0 else 0,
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
                        df_proximas.to_excel(writer, sheet_name=f'Proximas_P{periodo_id}', index=False)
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
    
    logging.info(f"📤 Informe detallado multi-período generado: {nombre_archivo}")
    logging.info(f"📊 RESUMEN DEL INFORME GLOBAL:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Total cursos procesados: {total_cursos_procesados}")
    logging.info(f"   • Total actividades procesadas: {total_actividades_global}")
    logging.info(f"   • Total ponderación global: {total_ponderacion_global} puntos")
    logging.info(f"   • Actividades con fecha de vencimiento: {actividades_con_fecha_vencimiento}")
    logging.info(f"   • Actividades sin ponderación: {actividades_sin_ponderacion}")
    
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

# ---------------------- FILTRO Y MENÚ MEJORADO ----------------------
def definir_filtro():
    print("\n🎯 ¿Desea aplicar un filtro a las actividades?")
    print("1. Aplicar todas")
    print("2. Filtrar por nombre (palabra clave)")
    print("3. Filtrar por tipo")
    opcion = input("Seleccione una opción (1-3): ").strip()
    if opcion == "2":
        palabra = input("🔍 Ingrese palabra clave (ej: Unidad 1): ").strip()
        return {"tipo": "nombre", "valor": palabra}
    elif opcion == "3":
        tipo = input("🔍 Ingrese tipo de actividad (ej: foro, quiz, taller): ").strip()
        return {"tipo": "tipo", "valor": tipo}
    else:
        return None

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

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data')

# ---------------------- FUNCIÓN PRINCIPAL MEJORADA ----------------------
def main():
    setup_logging()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_csv_path = os.path.join(script_dir, 'activitiesmaster.csv')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    parser = argparse.ArgumentParser(description="Canvas LMS - Actualización masiva de fechas de actividades (Multi-Período)")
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
        print("\n🧭 MENÚ PRINCIPAL - GESTIÓN MULTI-PERÍODO")
        print("1. Aplicar fechas a TODOS los cursos de TODOS los períodos")
        print("2. Aplicar fechas a uno o más cursos específicos (IDs separados por coma)")
        print("3. Aplicar fechas a TODOS los cursos de UN período específico")
        print("4. Cambiar/Agregar períodos académicos")
        print("5. Exportar log de cambios a Excel")
        print("6. 📊 Generar informe de actividades (con opción de filtrar por IDs)")
        print("7. 📅 Generar informe detallado de fechas y ponderaciones (con opción de filtrar por IDs)")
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
                nombre_archivo = os.path.join(OUTPUT_DIR, f"log_actualizacion_multiperiodo_{periodos_str}_{timestamp}.xlsx")
                df_log.to_excel(nombre_archivo, index=False)
                logging.info(f"📤 Log exportado a {nombre_archivo}")
                print(f"✅ Log de cambios exportado: {nombre_archivo}")
                
        elif opcion == "6":
            # Generar informe de actividades CON OPCIÓN DE FILTRAR
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados. Primero configure los períodos académicos.")
            else:
                try:
                    # Solicitar selección de cursos
                    tipo_seleccion, ids_filtrar, cursos_filtrados = seleccionar_cursos_para_informe(cursos_por_periodo)
                    
                    if tipo_seleccion:
                        nombre_archivo = generar_informe_actividades_multiperiodo(
                            api, 
                            cursos_filtrados, 
                            ids_filtrar
                        )
                        print(f"\n✅ Informe de actividades generado exitosamente: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe: {str(e)}")
                    
        elif opcion == "7":
            # Generar informe detallado de fechas y ponderaciones CON OPCIÓN DE FILTRAR
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados. Primero configure los períodos académicos.")
            else:
                try:
                    # Solicitar selección de cursos
                    tipo_seleccion, ids_filtrar, cursos_filtrados = seleccionar_cursos_para_informe(cursos_por_periodo)
                    
                    if tipo_seleccion:
                        nombre_archivo = generar_informe_fechas_actividades_multiperiodo(
                            api, 
                            cursos_filtrados, 
                            ids_filtrar
                        )
                        print(f"\n✅ Informe detallado generado exitosamente: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe detallado: {str(e)}")
                    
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