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
    logging.info(f"📂 Cargando archivo CSV desde: {ruta}")
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"❌ La ruta especificada no existe: {ruta}")
    df = pd.read_csv(ruta, sep=';', encoding='latin1')
    columnas_requeridas = {'tipo', 'nombre', 'fecha_inicio', 'fecha_fin'}
    if not columnas_requeridas.issubset(df.columns):
        raise Exception(f"❌ El archivo no contiene las columnas requeridas: {columnas_requeridas}")
    logging.info("✅ Archivo cargado correctamente.")
    return df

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

# ---------------------- GESTIÓN DE MÚLTIPLES PERÍODOS ----------------------
def cargar_multiples_periodos(api, account_id):
    """
    Permite cargar uno o más períodos académicos y devuelve un diccionario con todos los cursos
    """
    periodos_data = {}
    
    while True:
        print("\n📚 GESTIÓN DE PERÍODOS ACADÉMICOS")
        if periodos_data:
            print("📋 Períodos cargados actualmente:")
            for periodo_id, info in periodos_data.items():
                print(f"   • Período {periodo_id}: {len(info['cursos'])} cursos")
        
        print("\nOpciones:")
        print("1. Agregar nuevo período")
        print("2. Remover período existente")
        print("3. Ver detalles de períodos cargados")
        print("4. Continuar con períodos actuales")
        
        opcion = input("Seleccione una opción (1-4): ").strip()
        
        if opcion == "1":
            while True:
                term_ids_input = input("🧾 Ingrese ID(s) de período(s) separados por coma (ej: 1163,1164,1165): ").strip()
                if not term_ids_input:
                    print("❌ Debe ingresar al menos un ID de período.")
                    continue
                
                term_ids = [tid.strip() for tid in term_ids_input.split(",") if tid.strip()]
                if not term_ids:
                    print("❌ IDs de período inválidos.")
                    continue
                    
                # Cargar cursos para cada período
                nuevos_periodos = {}
                for term_id in term_ids:
                    if term_id in periodos_data:
                        print(f"⚠️ El período {term_id} ya está cargado. Omitiendo...")
                        continue
                    
                    try:
                        logging.info(f"📥 Cargando cursos del período {term_id}...")
                        cursos = api.obtener_cursos_por_periodo(account_id, term_id)
                        if cursos:
                            nuevos_periodos[term_id] = {
                                'cursos': cursos,
                                'fecha_carga': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                            }
                            logging.info(f"✅ Período {term_id}: {len(cursos)} cursos cargados")
                        else:
                            logging.warning(f"⚠️ No se encontraron cursos en el período {term_id}")
                    except Exception as e:
                        logging.error(f"❌ Error al cargar período {term_id}: {str(e)}")
                
                # Actualizar períodos_data
                periodos_data.update(nuevos_periodos)
                
                if nuevos_periodos:
                    print(f"\n✅ Se agregaron {len(nuevos_periodos)} período(s) exitosamente.")
                break
                
        elif opcion == "2":
            if not periodos_data:
                print("❌ No hay períodos cargados para remover.")
                continue
                
            print("📋 Períodos disponibles para remover:")
            for periodo_id in periodos_data.keys():
                print(f"   • {periodo_id}")
            
            periodo_remover = input("🗑️ Ingrese ID del período a remover: ").strip()
            if periodo_remover in periodos_data:
                del periodos_data[periodo_remover]
                print(f"✅ Período {periodo_remover} removido exitosamente.")
            else:
                print("❌ ID de período no encontrado.")
                
        elif opcion == "3":
            if not periodos_data:
                print("❌ No hay períodos cargados.")
                continue
                
            print("\n📊 DETALLES DE PERÍODOS CARGADOS:")
            for periodo_id, info in periodos_data.items():
                print(f"\n📘 Período: {periodo_id}")
                print(f"   • Cursos: {len(info['cursos'])}")
                print(f"   • Cargado: {info['fecha_carga']}")
                print("   • Primeros 5 cursos:")
                for i, curso in enumerate(info['cursos'][:5]):
                    print(f"     {i+1}. {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
                if len(info['cursos']) > 5:
                    print(f"     ... y {len(info['cursos']) - 5} cursos más")
                    
        elif opcion == "4":
            if not periodos_data:
                print("❌ Debe cargar al menos un período para continuar.")
                continue
            break
        else:
            print("❌ Opción inválida. Intente de nuevo.")
    
    return periodos_data

def seleccionar_periodo_activo(periodos_data):
    """
    Permite seleccionar cuál período será el activo para las operaciones
    """
    if len(periodos_data) == 1:
        return list(periodos_data.keys())[0]
    
    print("\n🎯 SELECCIONAR PERÍODO ACTIVO")
    print("Períodos disponibles:")
    periodos_lista = list(periodos_data.keys())
    for i, periodo_id in enumerate(periodos_lista, 1):
        cursos_count = len(periodos_data[periodo_id]['cursos'])
        print(f"{i}. Período {periodo_id} ({cursos_count} cursos)")
    
    while True:
        try:
            seleccion = int(input(f"Seleccione período (1-{len(periodos_lista)}): ").strip())
            if 1 <= seleccion <= len(periodos_lista):
                periodo_seleccionado = periodos_lista[seleccion - 1]
                logging.info(f"📌 Período activo: {periodo_seleccionado}")
                return periodo_seleccionado
            else:
                print("❌ Número fuera de rango.")
        except ValueError:
            print("❌ Ingrese un número válido.")

def obtener_todos_los_cursos(periodos_data):
    """
    Combina todos los cursos de todos los períodos cargados
    """
    todos_cursos = []
    for periodo_id, info in periodos_data.items():
        for curso in info['cursos']:
            curso_con_periodo = curso.copy()
            curso_con_periodo['periodo_origen'] = periodo_id
            todos_cursos.append(curso_con_periodo)
    return todos_cursos

# ---------------------- INFORMES MEJORADOS PARA MÚLTIPLES PERÍODOS ----------------------
def generar_informe_actividades_multiperiodo(api, periodos_data):
    """
    Genera un informe Excel con actividades de todos los períodos cargados
    """
    logging.info("📊 Generando informe consolidado de múltiples períodos...")
    
    informe_data = []
    resumen_por_periodo = []
    
    for periodo_id, info in periodos_data.items():
        cursos_periodo = info['cursos']
        logging.info(f"📘 Procesando período {periodo_id} con {len(cursos_periodo)} cursos...")
        
        actividades_periodo = 0
        ponderacion_periodo = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            logging.info(f"  📖 Curso {i}/{len(cursos_periodo)}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
            
            try:
                actividades = api.obtener_actividades_canvas(curso['id'])
                cantidad_actividades = len(actividades)
                ponderacion_maxima = sum(a.get('points_possible', 0) or 0 for a in actividades)
                
                actividades_periodo += cantidad_actividades
                ponderacion_periodo += ponderacion_maxima
                
                tipos_actividad = {}
                for actividad in actividades:
                    submission_types = actividad.get('submission_types', ['unknown'])
                    for tipo in submission_types:
                        tipos_actividad[tipo] = tipos_actividad.get(tipo, 0) + 1
                
                informe_data.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': cantidad_actividades,
                    'Ponderacion_Maxima': ponderacion_maxima,
                    'Estado_Curso': curso.get('workflow_state', 'unknown'),
                    'Fecha_Inicio': curso.get('start_at', 'No definida'),
                    'Fecha_Fin': curso.get('end_at', 'No definida'),
                    'Tipos_Actividades': str(tipos_actividad) if tipos_actividad else 'Sin actividades'
                })
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
                informe_data.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso['id'],
                    'Curso_Nombre': curso.get('name', 'Sin nombre'),
                    'Curso_Codigo': curso.get('course_code', 'Sin código'),
                    'Total_Actividades': 0,
                    'Ponderacion_Maxima': 0,
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio': 'Error',
                    'Fecha_Fin': 'Error',
                    'Tipos_Actividades': f'Error: {str(e)}'
                })
        
        # Resumen del período
        resumen_por_periodo.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': len(cursos_periodo),
            'Total_Actividades': actividades_periodo,
            'Total_Ponderacion': ponderacion_periodo,
            'Promedio_Actividades_Curso': round(actividades_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0,
            'Promedio_Ponderacion_Curso': round(ponderacion_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0,
            'Fecha_Procesamiento': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        })
    
    # Crear DataFrames
    df_informe = pd.DataFrame(informe_data)
    df_resumen_periodos = pd.DataFrame(resumen_por_periodo)
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = "_".join(periodos_data.keys())
    nombre_archivo = f"informe_multiperiodo_{periodos_str}_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con datos detallados
        df_informe.to_excel(writer, sheet_name='Detalle_Todos_Cursos', index=False)
        
        # Hoja con resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja con comparativa entre períodos
        comparativa_data = []
        for periodo_id, info in periodos_data.items():
            periodo_info = next(p for p in resumen_por_periodo if p['Periodo_ID'] == periodo_id)
            comparativa_data.append({
                'Periodo': periodo_id,
                'Cursos': periodo_info['Total_Cursos'],
                'Actividades': periodo_info['Total_Actividades'],
                'Ponderación_Total': periodo_info['Total_Ponderacion'],
                'Act_x_Curso': periodo_info['Promedio_Actividades_Curso'],
                'Pond_x_Curso': periodo_info['Promedio_Ponderacion_Curso']
            })
        
        df_comparativa = pd.DataFrame(comparativa_data)
        df_comparativa.to_excel(writer, sheet_name='Comparativa_Periodos', index=False)
        
        # Hojas separadas por cada período
        for periodo_id in periodos_data.keys():
            df_periodo = df_informe[df_informe['Periodo_ID'] == periodo_id]
            if not df_periodo.empty:
                sheet_name = f'Periodo_{periodo_id}'[:31]  # Excel limita nombres a 31 chars
                df_periodo.to_excel(writer, sheet_name=sheet_name, index=False)
        
        # Top cursos consolidado (todos los períodos)
        top_actividades = df_informe.nlargest(20, 'Total_Actividades')[
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        top_actividades.to_excel(writer, sheet_name='Top_20_Actividades', index=False)
        
        top_ponderacion = df_informe.nlargest(20, 'Ponderacion_Maxima')[
            ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        top_ponderacion.to_excel(writer, sheet_name='Top_20_Ponderacion', index=False)
    
    # Estadísticas consolidadas
    total_cursos_todos = len(df_informe)
    total_actividades_todos = df_informe['Total_Actividades'].sum()
    total_ponderacion_todos = df_informe['Ponderacion_Maxima'].sum()
    
    logging.info(f"📤 Informe consolidado generado: {nombre_archivo}")
    logging.info(f"📊 RESUMEN CONSOLIDADO:")
    logging.info(f"   • Períodos procesados: {len(periodos_data)}")
    logging.info(f"   • Total cursos: {total_cursos_todos}")
    logging.info(f"   • Total actividades: {total_actividades_todos}")
    logging.info(f"   • Total ponderación: {total_ponderacion_todos} puntos")
    
    return nombre_archivo

# ---------------------- NUEVA FUNCIONALIDAD: INFORME DE ACTIVIDADES ----------------------
def generar_informe_actividades(api, cursos_periodo, term_id):
    """
    Genera un informe Excel con la sumatoria de actividades y ponderaciones por curso
    """
    logging.info("📊 Generando informe de actividades y ponderaciones por curso...")
    
    informe_data = []
    total_cursos = len(cursos_periodo)
    
    for i, curso in enumerate(cursos_periodo, 1):
        logging.info(f"📘 Procesando curso {i}/{total_cursos}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
        
        try:
            actividades = api.obtener_actividades_canvas(curso['id'])
            cantidad_actividades = len(actividades)
            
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
            
            # Log detallado para el curso actual
            if cantidad_actividades > 0:
                logging.info(f"  📊 DESGLOSE DE PONDERACIONES:")
                for act_detalle in detalle_actividades:
                    logging.info(f"    • {act_detalle['nombre']}: {act_detalle['puntos']} puntos")
                logging.info(f"  🎯 PONDERACIÓN MÁXIMA TOTAL: {ponderacion_maxima} puntos")
            
            informe_data.append({
                'Periodo_ID': term_id,
                'Curso_ID': curso['id'],
                'Curso_Nombre': curso.get('name', 'Sin nombre'),
                'Curso_Codigo': curso.get('course_code', 'Sin código'),
                'Total_Actividades': cantidad_actividades,
                'Ponderacion_Maxima': ponderacion_maxima,
                'Estado_Curso': curso.get('workflow_state', 'unknown'),
                'Fecha_Inicio': curso.get('start_at', 'No definida'),
                'Fecha_Fin': curso.get('end_at', 'No definida'),
                'Tipos_Actividades': str(tipos_actividad) if tipos_actividad else 'Sin actividades',
                'Detalle_Actividades': str(detalle_actividades) if detalle_actividades else 'Sin actividades'
            })
            
        except Exception as e:
            logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")
            informe_data.append({
                'Periodo_ID': term_id,
                'Curso_ID': curso['id'],
                'Curso_Nombre': curso.get('name', 'Sin nombre'),
                'Curso_Codigo': curso.get('course_code', 'Sin código'),
                'Total_Actividades': 0,
                'Ponderacion_Maxima': 0,
                'Estado_Curso': 'Error',
                'Fecha_Inicio': 'Error',
                'Fecha_Fin': 'Error',
                'Tipos_Actividades': f'Error: {str(e)}',
                'Detalle_Actividades': f'Error: {str(e)}'
            })
    
    # Crear DataFrame y generar archivo Excel
    df_informe = pd.DataFrame(informe_data)
    
    # Agregar estadísticas resumen
    total_actividades = df_informe['Total_Actividades'].sum()
    total_ponderacion = df_informe['Ponderacion_Maxima'].sum()
    promedio_actividades = df_informe['Total_Actividades'].mean()
    promedio_ponderacion = df_informe['Ponderacion_Maxima'].mean()
    cursos_sin_actividades = len(df_informe[df_informe['Total_Actividades'] == 0])
    cursos_sin_ponderacion = len(df_informe[df_informe['Ponderacion_Maxima'] == 0])
    
    # Crear archivo Excel con múltiples hojas
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_actividades_ponderaciones_periodo_{term_id}_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con datos detallados
        df_informe.to_excel(writer, sheet_name='Detalle_Cursos', index=False)
        
        # Hoja con resumen estadístico
        resumen_data = {
            'Métrica': [
                'Período ID',
                'Total Cursos Analizados',
                'Total Actividades',
                'Total Ponderación Máxima',
                'Promedio Actividades por Curso',
                'Promedio Ponderación por Curso',
                'Cursos sin Actividades',
                'Cursos sin Ponderación',
                'Fecha del Informe'
            ],
            'Valor': [
                term_id,
                len(cursos_periodo),
                total_actividades,
                total_ponderacion,
                round(promedio_actividades, 2),
                round(promedio_ponderacion, 2),
                cursos_sin_actividades,
                cursos_sin_ponderacion,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_resumen = pd.DataFrame(resumen_data)
        df_resumen.to_excel(writer, sheet_name='Resumen_Estadistico', index=False)
        
        # Hoja con top 10 cursos con más actividades
        top_cursos_actividades = df_informe.nlargest(10, 'Total_Actividades')[
            ['Curso_Nombre', 'Curso_Codigo', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        top_cursos_actividades.to_excel(writer, sheet_name='Top_10_Actividades', index=False)
        
        # Hoja con top 10 cursos con mayor ponderación
        top_cursos_ponderacion = df_informe.nlargest(10, 'Ponderacion_Maxima')[
            ['Curso_Nombre', 'Curso_Codigo', 'Total_Actividades', 'Ponderacion_Maxima']
        ]
        top_cursos_ponderacion.to_excel(writer, sheet_name='Top_10_Ponderacion', index=False)
        
        # Hoja con cursos sin actividades
        cursos_vacios = df_informe[df_informe['Total_Actividades'] == 0][
            ['Curso_Nombre', 'Curso_Codigo', 'Estado_Curso', 'Ponderacion_Maxima']
        ]
        cursos_vacios.to_excel(writer, sheet_name='Cursos_Sin_Actividades', index=False)
    
    logging.info(f"📤 Informe generado exitosamente: {nombre_archivo}")
    logging.info(f"📊 RESUMEN DEL INFORME:")
    logging.info(f"   • Total cursos analizados: {len(cursos_periodo)}")
    logging.info(f"   • Total actividades encontradas: {total_actividades}")
    logging.info(f"   • Total ponderación máxima: {total_ponderacion} puntos")
    logging.info(f"   • Promedio actividades por curso: {round(promedio_actividades, 2)}")
    logging.info(f"   • Promedio ponderación por curso: {round(promedio_ponderacion, 2)} puntos")
    logging.info(f"   • Cursos sin actividades: {cursos_sin_actividades}")
    
    return nombre_archivo

# ---------------------- NUEVA FUNCIONALIDAD: FECHAS Y PONDERACIONES DETALLADAS ----------------------
def generar_informe_fechas_actividades(api, cursos_periodo, term_id):
    """
    Genera un informe Excel con fechas de inicio, vencimiento, bloqueo y ponderaciones de todas las actividades
    """
    logging.info("📅 Generando informe detallado de fechas y ponderaciones de actividades...")
    
    actividades_detalladas = []
    resumen_cursos = []
    total_cursos = len(cursos_periodo)
    
    for i, curso in enumerate(cursos_periodo, 1):
        logging.info(f"📘 Procesando curso {i}/{total_cursos}: {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")
        
        try:
            actividades = api.obtener_actividades_canvas(curso['id'])
            total_actividades_curso = len(actividades)
            ponderacion_total_curso = 0
            
            for actividad in actividades:
                # Extraer fechas
                fecha_inicio = actividad.get('unlock_at', 'No definida')
                fecha_vencimiento = actividad.get('due_at', 'No definida')
                fecha_bloqueo = actividad.get('lock_at', 'No definida')
                
                # Formatear fechas para mejor legibilidad
                if fecha_inicio and fecha_inicio != 'No definida':
                    try:
                        fecha_inicio_formateada = datetime.fromisoformat(fecha_inicio.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                    except:
                        fecha_inicio_formateada = fecha_inicio
                else:
                    fecha_inicio_formateada = 'No definida'
                
                if fecha_vencimiento and fecha_vencimiento != 'No definida':
                    try:
                        fecha_vencimiento_formateada = datetime.fromisoformat(fecha_vencimiento.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                    except:
                        fecha_vencimiento_formateada = fecha_vencimiento
                else:
                    fecha_vencimiento_formateada = 'No definida'
                
                if fecha_bloqueo and fecha_bloqueo != 'No definida':
                    try:
                        fecha_bloqueo_formateada = datetime.fromisoformat(fecha_bloqueo.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                    except:
                        fecha_bloqueo_formateada = fecha_bloqueo
                else:
                    fecha_bloqueo_formateada = 'No definida'
                
                # Ponderación de la actividad
                ponderacion = actividad.get('points_possible', 0)
                if ponderacion is None:
                    ponderacion = 0
                
                ponderacion_total_curso += ponderacion
                
                # Información adicional de la actividad
                tipo_submission = ', '.join(actividad.get('submission_types', ['No definido']))
                estado_publicacion = actividad.get('published', False)
                
                actividades_detalladas.append({
                    'Periodo_ID': term_id,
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
            
            # Resumen del curso
            resumen_cursos.append({
                'Periodo_ID': term_id,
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
                'Periodo_ID': term_id,
                'Curso_ID': curso['id'],
                'Curso_Nombre': curso.get('name', 'Sin nombre'),
                'Curso_Codigo': curso.get('course_code', 'Sin código'),
                'Total_Actividades': 0,
                'Ponderacion_Total': 0,
                'Estado_Curso': 'Error',
                'Fecha_Inicio_Curso': f'Error: {str(e)}',
                'Fecha_Fin_Curso': f'Error: {str(e)}'
            })
    
    # Crear DataFrames
    df_actividades = pd.DataFrame(actividades_detalladas)
    df_resumen = pd.DataFrame(resumen_cursos)
    
    # Estadísticas generales
    total_actividades_periodo = len(actividades_detalladas)
    total_ponderacion_periodo = df_resumen['Ponderacion_Total'].sum()
    actividades_con_fecha_vencimiento = len([a for a in actividades_detalladas if a['Fecha_Vencimiento'] != 'No definida'])
    actividades_sin_ponderacion = len([a for a in actividades_detalladas if a['Ponderacion'] == 0])
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_fechas_ponderaciones_periodo_{term_id}_{timestamp}.xlsx"
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja principal con todas las actividades detalladas
        df_actividades.to_excel(writer, sheet_name='Actividades_Detalladas', index=False)
        
        # Hoja con resumen por cursos
        df_resumen.to_excel(writer, sheet_name='Resumen_Por_Cursos', index=False)
        
        # Hoja con estadísticas del período
        estadisticas_data = {
            'Métrica': [
                'Período ID',
                'Total Cursos Analizados',
                'Total Actividades en el Período',
                'Total Ponderación del Período',
                'Actividades con Fecha de Vencimiento',
                'Actividades sin Ponderación',
                'Promedio Actividades por Curso',
                'Promedio Ponderación por Curso',
                'Fecha del Informe'
            ],
            'Valor': [
                term_id,
                len(cursos_periodo),
                total_actividades_periodo,
                total_ponderacion_periodo,
                actividades_con_fecha_vencimiento,
                actividades_sin_ponderacion,
                round(total_actividades_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0,
                round(total_ponderacion_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas = pd.DataFrame(estadisticas_data)
        df_estadisticas.to_excel(writer, sheet_name='Estadisticas_Generales', index=False)
        
        # Hoja con actividades próximas a vencer (próximos 30 días)
        try:
            fecha_limite = datetime.now() + pd.Timedelta(days=30)
            actividades_proximas = []
            
            for actividad in actividades_detalladas:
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
                df_proximas.to_excel(writer, sheet_name='Actividades_Proximas', index=False)
        except Exception as e:
            logging.warning(f"⚠️ No se pudo generar la hoja de actividades próximas: {str(e)}")
        
        # Hoja con actividades sin fechas definidas
        actividades_sin_fechas = [a for a in actividades_detalladas if 
                                a['Fecha_Vencimiento'] == 'No definida' and 
                                a['Fecha_Inicio'] == 'No definida' and 
                                a['Fecha_Bloqueo'] == 'No definida']
        
        if actividades_sin_fechas:
            df_sin_fechas = pd.DataFrame(actividades_sin_fechas)
            df_sin_fechas.to_excel(writer, sheet_name='Actividades_Sin_Fechas', index=False)
        
        # Hoja con desglose detallado de actividades (opcional, solo primeros 100 cursos para evitar archivos muy grandes)
        detalle_simple = []
        for index, row in df_actividades.head(1000).iterrows():  # Aumentamos a 1000 actividades
            detalle_simple.append({
                'Curso_ID': row['Curso_ID'],
                'Curso_Nombre': row['Curso_Nombre'],
                'Actividad_Nombre': row['Actividad_Nombre'],
                'Puntos_Posibles': row['Ponderacion'],
                'Fecha_Vencimiento': row['Fecha_Vencimiento']
            })
        
        if detalle_simple:
            df_detalle = pd.DataFrame(detalle_simple)
            df_detalle.to_excel(writer, sheet_name='Desglose_Actividades', index=False)
    
    logging.info(f"📤 Informe de fechas y ponderaciones generado: {nombre_archivo}")
    logging.info(f"📊 RESUMEN DEL INFORME DETALLADO:")
    logging.info(f"   • Total cursos analizados: {len(cursos_periodo)}")
    logging.info(f"   • Total actividades procesadas: {total_actividades_periodo}")
    logging.info(f"   • Total ponderación del período: {total_ponderacion_periodo} puntos")
    logging.info(f"   • Actividades con fecha de vencimiento: {actividades_con_fecha_vencimiento}")
    logging.info(f"   • Actividades sin ponderación: {actividades_sin_ponderacion}")
    
    return nombre_archivo

# ---------------------- LÓGICA DE APLICACIÓN ----------------------
def aplicar_fechas_a_curso(api, course_id, actividades_df, nombre_curso=None, filtro=None):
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
                    "curso_id": course_id,
                    "curso_nombre": nombre_curso,
                    "actividad": actividad_canvas['name'],
                    "fecha_inicio": act['fecha_inicio'],
                    "fecha_fin": act['fecha_fin']
                })

    if actividades_aplicadas > 0:
        logging.info(f"\n📘 Curso: {course_id}" + (f" | {nombre_curso}" if nombre_curso else ""))
        for linea in log_curso:
            logging.info(f"  ✅ {linea['actividad']} => {linea['fecha_inicio']} - {linea['fecha_fin']}")
        logging.info(f"🔢 Total actividades ajustadas en curso {course_id}: {actividades_aplicadas}")

    return log_curso

# ---------------------- FILTRO Y MENÚ ----------------------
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

# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_csv_path = os.path.join(script_dir, 'activitiesmaster.csv')

    parser = argparse.ArgumentParser(description="Canvas LMS - Actualización masiva de fechas de actividades")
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

    # Variables para gestión de múltiples períodos
    periodos_data = {}
    periodo_activo = None
    log_total = []

    while True:
        print("\n🧭 MENÚ PRINCIPAL - GESTIÓN CANVAS LMS")
        
        # Mostrar estado actual
        if periodos_data:
            print(f"📊 Estado actual: {len(periodos_data)} período(s) cargado(s)")
            if periodo_activo:
                cursos_activos = len(periodos_data[periodo_activo]['cursos'])
                print(f"📌 Período activo: {periodo_activo} ({cursos_activos} cursos)")
        else:
            print("📊 Estado: Ningún período cargado")
        
        print("\n🔧 OPCIONES PRINCIPALES:")
        print("1. 📚 Gestionar períodos académicos (cargar múltiples)")
        print("2. 🎯 Seleccionar período activo")
        print("3. Aplicar fechas a TODOS los cursos del período activo")
        print("4. Aplicar fechas a cursos específicos del período activo")
        print("5. 📊 Generar informe de actividades (período activo)")
        print("6. 📅 Generar informe detallado de fechas y ponderaciones (período activo)")
        print("7. 🌍 Generar informe consolidado (todos los períodos)")
        print("8. 📤 Exportar log de cambios a Excel")
        print("9. 📋 Ver resumen de períodos cargados")
        print("10. Salir")
        
        opcion = input("Seleccione una opción (1-10): ").strip()

        if opcion == "1":
            # Cargar múltiples períodos
            periodos_data = cargar_multiples_periodos(api, args.account_id)
            if periodos_data and not periodo_activo:
                periodo_activo = seleccionar_periodo_activo(periodos_data)
                
        elif opcion == "2":
            # Seleccionar período activo
            if not periodos_data:
                print("❌ Primero debe cargar períodos académicos (opción 1).")
                continue
            periodo_activo = seleccionar_periodo_activo(periodos_data)
            
        elif opcion == "3":
            # Aplicar fechas a todos los cursos del período activo
            if not periodo_activo or periodo_activo not in periodos_data:
                print("❌ Primero debe cargar y seleccionar un período activo.")
                continue
                
            cursos_periodo = periodos_data[periodo_activo]['cursos']
            filtro = definir_filtro()
            
            print(f"\n🚀 Aplicando fechas a TODOS los cursos del período {periodo_activo}...")
            for curso in cursos_periodo:
                log = aplicar_fechas_a_curso(api, curso['id'], actividades_df, curso['name'], filtro)
                log_total.extend(log)
                
        elif opcion == "4":
            # Aplicar fechas a cursos específicos
            if not periodo_activo or periodo_activo not in periodos_data:
                print("❌ Primero debe cargar y seleccionar un período activo.")
                continue
                
            cursos_periodo = periodos_data[periodo_activo]['cursos']
            print(f"\n📋 Cursos disponibles en período {periodo_activo}:")
            for i, curso in enumerate(cursos_periodo[:10]):  # Mostrar solo primeros 10
                print(f"   {curso['id']}: {curso.get('name', 'Sin nombre')}")
            if len(cursos_periodo) > 10:
                print(f"   ... y {len(cursos_periodo) - 10} cursos más")
            
            ids_input = input("\n🔎 IDs de cursos separados por coma: ").strip()
            ids = [i.strip() for i in ids_input.split(",") if i.strip().isdigit()]
            filtro = definir_filtro()
            
            for cid in ids:
                curso = next((c for c in cursos_periodo if str(c['id']) == cid), None)
                if curso:
                    log = aplicar_fechas_a_curso(api, cid, actividades_df, curso['name'], filtro)
                    log_total.extend(log)
                else:
                    logging.warning(f"⚠️ El curso {cid} no pertenece al período activo.")
                    
        elif opcion == "5":
            # Informe de actividades del período activo
            if not periodo_activo or periodo_activo not in periodos_data:
                print("❌ Primero debe cargar y seleccionar un período activo.")
                continue
                
            cursos_periodo = periodos_data[periodo_activo]['cursos']
            try:
                nombre_archivo = generar_informe_actividades(api, cursos_periodo, periodo_activo)
                print(f"\n✅ Informe generado exitosamente: {nombre_archivo}")
            except Exception as e:
                logging.error(f"❌ Error al generar el informe: {str(e)}")
                
        elif opcion == "6":
            # Informe detallado de fechas del período activo
            if not periodo_activo or periodo_activo not in periodos_data:
                print("❌ Primero debe cargar y seleccionar un período activo.")
                continue
                
            cursos_periodo = periodos_data[periodo_activo]['cursos']
            try:
                nombre_archivo = generar_informe_fechas_actividades(api, cursos_periodo, periodo_activo)
                print(f"\n✅ Informe detallado generado exitosamente: {nombre_archivo}")
            except Exception as e:
                logging.error(f"❌ Error al generar el informe detallado: {str(e)}")
                
        elif opcion == "7":
            # Informe consolidado de todos los períodos
            if not periodos_data:
                print("❌ No hay períodos cargados para generar informe consolidado.")
                continue
                
            try:
                nombre_archivo = generar_informe_actividades_multiperiodo(api, periodos_data)
                print(f"\n✅ Informe consolidado generado exitosamente: {nombre_archivo}")
            except Exception as e:
                logging.error(f"❌ Error al generar el informe consolidado: {str(e)}")
                
        elif opcion == "8":
            # Exportar log de cambios
            if not log_total:
                logging.warning("⚠️ No hay datos para exportar aún.")
            else:
                df_log = pd.DataFrame(log_total)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                nombre_archivo = f"log_actualizacion_multiperiodo_{timestamp}.xlsx"
                df_log.to_excel(nombre_archivo, index=False)
                logging.info(f"📤 Log exportado a {nombre_archivo}")
                
        elif opcion == "9":
            # Ver resumen de períodos cargados
            if not periodos_data:
                print("❌ No hay períodos cargados.")
                continue
                
            print("\n📊 RESUMEN DE PERÍODOS CARGADOS:")
            total_cursos_todos = 0
            for periodo_id, info in periodos_data.items():
                cursos_count = len(info['cursos'])
                total_cursos_todos += cursos_count
                status = "🔴 ACTIVO" if periodo_id == periodo_activo else "⚪"
                print(f"   {status} Período {periodo_id}:")
                print(f"     • Cursos: {cursos_count}")
                print(f"     • Cargado: {info['fecha_carga']}")
                
            print(f"\n📈 TOTALES CONSOLIDADOS:")
            print(f"   • Total períodos: {len(periodos_data)}")
            print(f"   • Total cursos: {total_cursos_todos}")
            
        elif opcion == "10":
            print("👋 Saliendo de la aplicación...")
            break
        else:
            logging.error("❌ Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()