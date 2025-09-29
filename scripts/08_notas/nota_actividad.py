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

# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()
    
    parser = argparse.ArgumentParser(description="Canvas LMS - Generador de Informe de Notas por Estudiante")
    parser.add_argument('--api_url', type=str, default='https://poli.instructure.com/api/v1/', help='URL base de la API de Canvas')
    parser.add_argument('--account_id', type=int, default=1, help='ID de la cuenta Canvas')
    args = parser.parse_args()

    token = get_access_token()
    api = CanvasAPI(args.api_url, token)

    # Configuración inicial de períodos
    periodos_list = obtener_periodos_usuario()
    cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
    
    # Verificar si se cargaron cursos
    total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
    if total_cursos == 0:
        logging.error("❌ No se encontraron cursos en los períodos especificados")
        sys.exit(1)
    
    mostrar_resumen_periodos(cursos_por_periodo)

    while True:
        print("\n🧭 MENÚ PRINCIPAL - INFORME DE NOTAS")
        print("1. 📊 Generar informe completo de notas (todos los períodos)")
        print("2. 📋 Ver resumen de períodos cargados")
        print("3. 🔄 Cambiar/Agregar períodos académicos")
        print("4. 🚪 Salir")
        
        opcion = input("Seleccione una opción (1-4): ").strip()

        if opcion == "1":
            # Generar informe de notas
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados. Primero configure los períodos académicos.")
            else:
                print(f"\n🚀 Generando informe de notas para {total_cursos} cursos...")
                print("⏳ Este proceso puede tomar varios minutos dependiendo de la cantidad de datos...")
                confirmacion = input("¿Desea continuar? (s/N): ").strip().lower()
                
                if confirmacion == 's':
                    try:
                        nombre_archivo = generar_informe_notas_multiperiodo(api, cursos_por_periodo)
                        print(f"\n✅ Informe de notas generado exitosamente: {nombre_archivo}")
                    except Exception as e:
                        logging.error(f"❌ Error al generar el informe: {str(e)}")
                else:
                    print("❌ Operación cancelada")
                    
        elif opcion == "2":
            # Ver resumen de períodos
            if cursos_por_periodo:
                mostrar_resumen_periodos(cursos_por_periodo)
            else:
                print("⚠️ No hay períodos cargados")
                
        elif opcion == "3":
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
                
        elif opcion == "4":
            print("👋 Saliendo de la aplicación...")
            break
            
        else:
            logging.error("❌ Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()