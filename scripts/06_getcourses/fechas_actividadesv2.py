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
        
        # Hoja con desglose detallado de actividades (opcional, solo primeros 100 cursos para evitar archivos muy grandes)
        detalle_simple = []
        for index, row in df_informe.head(100).iterrows():
            try:
                detalle_actividades = eval(row['Detalle_Actividades']) if row['Detalle_Actividades'] != 'Sin actividades' else []
                for actividad in detalle_actividades:
                    detalle_simple.append({
                        'Curso_ID': row['Curso_ID'],
                        'Curso_Nombre': row['Curso_Nombre'],
                        'Actividad_Nombre': actividad.get('nombre', 'Sin nombre'),
                        'Puntos_Posibles': actividad.get('puntos', 0)
                    })
            except:
                continue
        
        if detalle_simple:
            df_detalle = pd.DataFrame(detalle_simple)
            df_detalle.to_excel(writer, sheet_name='Desglose_Actividades', index=False)
    
    logging.info(f"📤 Informe generado exitosamente: {nombre_archivo}")
    logging.info(f"📊 RESUMEN DEL INFORME:")
    logging.info(f"   • Total cursos analizados: {len(cursos_periodo)}")
    logging.info(f"   • Total actividades encontradas: {total_actividades}")
    logging.info(f"   • Total ponderación máxima: {total_ponderacion} puntos")
    logging.info(f"   • Promedio actividades por curso: {round(promedio_actividades, 2)}")
    logging.info(f"   • Promedio ponderación por curso: {round(promedio_ponderacion, 2)} puntos")
    logging.info(f"   • Cursos sin actividades: {cursos_sin_actividades}")
    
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

    term_id = input("\n🧾 Ingrese el ID del periodo (ej: 1163): ").strip()
    cursos_periodo = api.obtener_cursos_por_periodo(args.account_id, term_id)
    logging.info(f"📘 Cursos en el periodo {term_id}: {len(cursos_periodo)}")
    log_total = []

    while True:
        print("\n🧭 MENÚ PRINCIPAL")
        print("1. Aplicar fechas a TODOS los cursos del periodo")
        print("2. Aplicar fechas a uno o más cursos (IDs separados por coma)")
        print("3. Cambiar de periodo académico")
        print("4. Exportar reporte a Excel")
        print("5. 📊 NUEVO: Generar informe de actividades por curso")
        print("6. Salir")
        opcion = input("Seleccione una opción (1-6): ").strip()

        if opcion == "1":
            filtro = definir_filtro()
            for curso in cursos_periodo:
                log = aplicar_fechas_a_curso(api, curso['id'], actividades_df, curso['name'], filtro)
                log_total.extend(log)
        elif opcion == "2":
            ids_input = input("🔎 IDs de cursos separados por coma: ").strip()
            ids = [i.strip() for i in ids_input.split(",") if i.strip().isdigit()]
            filtro = definir_filtro()
            for cid in ids:
                curso = next((c for c in cursos_periodo if str(c['id']) == cid), None)
                if curso:
                    log = aplicar_fechas_a_curso(api, cid, actividades_df, curso['name'], filtro)
                    log_total.extend(log)
                else:
                    logging.warning(f"⚠️ El curso {cid} no pertenece al periodo actual.")
        elif opcion == "3":
            term_id = input("\n🧾 Ingrese el ID del periodo (ej: 1163): ").strip()
            cursos_periodo = api.obtener_cursos_por_periodo(args.account_id, term_id)
            logging.info(f"📘 Cursos en el periodo {term_id}: {len(cursos_periodo)}")
        elif opcion == "4":
            if not log_total:
                logging.warning("⚠️ No hay datos para exportar aún.")
            else:
                df_log = pd.DataFrame(log_total)
                nombre_archivo = f"log_actualizacion_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                df_log.to_excel(nombre_archivo, index=False)
                logging.info(f"📤 Log exportado a {nombre_archivo}")
        elif opcion == "5":
            # NUEVA FUNCIONALIDAD: Generar informe de actividades
            if not cursos_periodo:
                logging.warning("⚠️ No hay cursos cargados. Primero seleccione un periodo académico.")
            else:
                try:
                    nombre_archivo = generar_informe_actividades(api, cursos_periodo, term_id)
                    print(f"\n✅ Informe generado exitosamente: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe: {str(e)}")
        elif opcion == "6":
            print("👋 Saliendo de la aplicación...")
            break
        else:
            logging.error("❌ Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()