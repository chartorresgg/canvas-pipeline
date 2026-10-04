"""Genera informes de calificaciones de los cursos elegidos.

Solo lectura: no modifica ninguna calificación.

Los cursos se eligen desde un menú: por períodos completos, o cursos
específicos por ID, por búsqueda de nombre o código, o desde un archivo
CSV/TXT. Hay tres tipos de informe:
    a) Nota por actividad: cada actividad de cada estudiante.
    b) Nota por curso: puntos obtenidos frente a posibles por estudiante.
    c) Ambos.

Salida:
    Excel en data/06_notas/ (informe_notas_…_<fecha>.xlsx), con hojas de
    detalle, estadísticas, cursos procesados, entregas sin calificar y
    entregas tardías; en modo períodos, una hoja por período.

Uso:
    python scripts/06_notas/nota_actividad.py
"""
import sys
import pandas as pd
from datetime import datetime
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import get_output_dir


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler()]
    )


# ---------------------- GESTIÓN DE PERÍODOS ----------------------

def obtener_periodos_usuario():
    print("\n🧾 CONFIGURACIÓN DE PERÍODOS ACADÉMICOS")
    print("Puede ingresar uno o varios períodos separados por comas")
    print("Ejemplo: 1163 o 1163,1164,1165")

    while True:
        periodos_input = input("\nIngrese el/los ID(s) de período(s): ").strip()
        if not periodos_input:
            print("❌ Debe ingresar al menos un período")
            continue
        try:
            periodos_list = [p.strip() for p in periodos_input.split(',') if p.strip()]
            periodos_validados = []
            for periodo in periodos_list:
                if periodo.isdigit():
                    periodos_validados.append(periodo)
                else:
                    print(f"❌ '{periodo}' no es un ID válido")
                    break
            else:
                if periodos_validados:
                    print(f"✅ Períodos seleccionados: {', '.join(periodos_validados)}")
                    return periodos_validados
        except Exception as e:
            print(f"❌ Error procesando los períodos: {str(e)}")
        print("⚠️ Intente nuevamente")


def cargar_cursos_multiples_periodos(client, account_id, periodos_list):
    logging.info(f"🔄 Cargando cursos de {len(periodos_list)} período(s)...")
    cursos_por_periodo = {}
    total_cursos = 0

    for periodo in periodos_list:
        logging.info(f"📘 Obteniendo cursos del período {periodo}...")
        try:
            cursos = list(client.paginate(
                f"accounts/{account_id}/courses",
                params={"enrollment_term_id": periodo, "per_page": 100},
                operation=f"Cursos del período {periodo}",
            ))
            cursos_por_periodo[periodo] = cursos
            total_cursos += len(cursos)
            logging.info(f"✅ Período {periodo}: {len(cursos)} cursos encontrados")
        except Exception as e:
            logging.error(f"❌ Error obteniendo cursos del período {periodo}: {str(e)}")
            cursos_por_periodo[periodo] = []

    logging.info(f"🎯 Total cursos encontrados: {total_cursos} en {len(periodos_list)} período(s)")
    return cursos_por_periodo


# ---------------------- SELECCIÓN DE CURSOS ESPECÍFICOS ----------------------

def obtener_cursos_especificos_por_ids():
    print("\n📚 SELECCIÓN DE CURSOS ESPECÍFICOS POR ID")
    print("Ingrese los IDs de cursos separados por comas")
    print("Ejemplo: 12345,67890,11223")

    while True:
        cursos_input = input("\nIngrese el/los ID(s) de curso(s): ").strip()
        if not cursos_input:
            print("❌ Debe ingresar al menos un ID de curso")
            continue
        try:
            cursos_ids = [c.strip() for c in cursos_input.split(',') if c.strip()]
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


def buscar_cursos_por_criterio(client, account_id, periodos_list):
    print("\n🔍 BÚSQUEDA DE CURSOS")
    termino_busqueda = input("Ingrese término de búsqueda (nombre o código): ").strip().lower()
    if not termino_busqueda:
        print("❌ Debe ingresar un término de búsqueda")
        return []

    print(f"\n🔄 Buscando '{termino_busqueda}' en {len(periodos_list)} período(s)...")
    cursos_encontrados = []

    for periodo in periodos_list:
        try:
            cursos_periodo = list(client.paginate(
                f"accounts/{account_id}/courses",
                params={"enrollment_term_id": periodo, "per_page": 100},
                operation=f"Buscar cursos en período {periodo}",
            ))
            for curso in cursos_periodo:
                # Canvas devuelve null (no ausencia de clave) en cursos sin
                # estos campos; .get con default no cubre ese caso.
                nombre = (curso.get('name') or '').lower()
                codigo = (curso.get('course_code') or '').lower()
                sis_id = (curso.get('sis_course_id') or '').lower()
                if termino_busqueda in nombre or termino_busqueda in codigo or termino_busqueda in sis_id:
                    curso['periodo_id'] = periodo
                    cursos_encontrados.append(curso)
        except Exception as e:
            logging.error(f"❌ Error buscando en período {periodo}: {str(e)}")

    return cursos_encontrados


def mostrar_y_seleccionar_cursos(cursos_encontrados):
    if not cursos_encontrados:
        print("❌ No se encontraron cursos con ese criterio")
        return []

    print(f"\n📋 CURSOS ENCONTRADOS ({len(cursos_encontrados)}):")
    print("-" * 100)
    for i, curso in enumerate(cursos_encontrados, 1):
        print(f"{i:3d}. [ID: {curso.get('id'):6d}] [Período: {curso.get('periodo_id', 'N/A')}] "
              f"{curso.get('course_code', 'Sin código')} - {curso.get('name', 'Sin nombre')[:60]}")
    print("-" * 100)
    print("\nOpciones: números por comas (1,3,5), rangos (1-10), combinación, 'todos' o 'cancelar'")

    seleccion = input("\nSeleccione cursos: ").strip().lower()
    if seleccion == 'cancelar':
        return []
    if seleccion == 'todos':
        print(f"✅ Seleccionados todos los {len(cursos_encontrados)} cursos")
        return cursos_encontrados

    try:
        indices = set()
        for parte in seleccion.split(','):
            parte = parte.strip()
            if '-' in parte:
                inicio, fin = parte.split('-')
                indices.update(range(int(inicio.strip()), int(fin.strip()) + 1))
            else:
                indices.add(int(parte))

        cursos_sel = []
        for idx in sorted(indices):
            if 1 <= idx <= len(cursos_encontrados):
                cursos_sel.append(cursos_encontrados[idx - 1])
            else:
                print(f"⚠️ Índice {idx} fuera de rango, ignorado")
        print(f"✅ Seleccionados {len(cursos_sel)} curso(s)")
        return cursos_sel
    except Exception as e:
        print(f"❌ Error procesando selección: {str(e)}")
        return []


def cargar_cursos_desde_archivo(client):
    print("\n📂 CARGAR CURSOS DESDE ARCHIVO")
    print("Formatos aceptados: TXT (un ID por línea) o CSV (columna 'course_id')")
    archivo = input("Ruta del archivo: ").strip()

    if not Path(archivo).exists():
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
            with open(archivo, 'r') as f:
                for linea in f:
                    linea = linea.strip()
                    if linea and linea.isdigit():
                        cursos_ids.append(int(linea))

        print(f"✅ Cargados {len(cursos_ids)} IDs desde {archivo}")
        return obtener_info_cursos_por_ids(client, cursos_ids)
    except Exception as e:
        print(f"❌ Error cargando archivo: {str(e)}")
        return []


def obtener_info_cursos_por_ids(client, cursos_ids):
    cursos_info = []
    print(f"🔄 Obteniendo información de {len(cursos_ids)} cursos...")

    for curso_id in cursos_ids:
        try:
            resultado = client.get(f"courses/{curso_id}", operation=f"Obtener curso {curso_id}")
            if isinstance(resultado, list) and resultado:
                cursos_info.append(resultado[0])
            elif isinstance(resultado, dict) and resultado.get('id'):
                cursos_info.append(resultado)
            else:
                logging.warning(f"⚠️ No se pudo obtener info del curso {curso_id}")
        except Exception as e:
            logging.error(f"❌ Error obteniendo curso {curso_id}: {str(e)}")

    print(f"✅ Información obtenida de {len(cursos_info)} curso(s)")
    return cursos_info


# ---------------------- GENERADORES DE INFORME ----------------------

def generar_informe_cursos_especificos(client, cursos_seleccionados):
    logging.info(f"📊 Generando informe por actividad para {len(cursos_seleccionados)} curso(s)...")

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

            logging.info(f"📘 Curso {i}/{len(cursos_seleccionados)}: {curso_nombre} (ID: {curso['id']})")

            estudiantes = list(client.paginate(
                f"courses/{curso['id']}/users",
                params={"enrollment_type": "student", "per_page": 100},
                operation=f"Estudiantes del curso {curso['id']}",
            ))
            actividades = list(client.paginate(
                f"courses/{curso['id']}/assignments",
                params={"per_page": 100},
                operation=f"Actividades del curso {curso['id']}",
            ))

            total_estudiantes += len(estudiantes)
            total_actividades += len(actividades)
            logging.info(f"  👥 Estudiantes: {len(estudiantes)} | 📝 Actividades: {len(actividades)}")

            if not estudiantes or not actividades:
                logging.warning(f"  ⚠️ Curso {curso['id']} sin estudiantes o actividades, saltando...")
                continue

            for j, actividad in enumerate(actividades, 1):
                actividad_id = actividad.get('id')
                actividad_nombre = actividad.get('name', 'Sin nombre')
                ponderacion_maxima = actividad.get('points_possible') or 0

                calificaciones = list(client.paginate(
                    f"courses/{curso['id']}/assignments/{actividad_id}/submissions",
                    params={"include[]": ["user"], "per_page": 100},
                    operation=f"Calificaciones actividad {actividad_id}",
                ))

                for cal in calificaciones:
                    try:
                        user_data = cal.get('user', {})
                        if not user_data:
                            continue
                        nota = cal.get('score')
                        registro_notas.append({
                            'Nombre_Estudiante':  user_data.get('name', 'Sin nombre'),
                            'ID_SIS_Estudiante':  user_data.get('sis_user_id', 'Sin SIS ID'),
                            'Nombre_Curso':       curso_nombre,
                            'ID_Curso':           curso['id'],
                            'ID_SIS_Curso':       sis_course_id,
                            'URL_Curso':          course_url,
                            'ID_Actividad':       actividad_id,
                            'Nombre_Actividad':   actividad_nombre,
                            'Nota_Obtenida':      nota if nota is not None else 'Sin calificar',
                            'Ponderacion_Maxima': ponderacion_maxima,
                            'Periodo_ID':         periodo_id,
                            'Codigo_Curso':       curso_codigo,
                            'Estado_Submision':   cal.get('workflow_state', 'unknown'),
                            'Fecha_Submision':    cal.get('submitted_at', 'No enviado'),
                            'Intentos':           cal.get('attempt', 0),
                            'Tarde':              'Sí' if cal.get('late', False) else 'No',
                        })
                        total_calificaciones += 1
                    except Exception as e:
                        logging.error(f"      ❌ Error procesando calificación: {str(e)}")

        except Exception as e:
            logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")

    df_notas = pd.DataFrame(registro_notas)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = get_output_dir(__file__) / f"informe_notas_cursos_especificos_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df_notas.to_excel(writer, sheet_name='Notas_Detalladas', index=False)

        pd.DataFrame({
            'Métrica': ['Cursos Procesados', 'Total Estudiantes', 'Total Actividades',
                        'Total Calificaciones', 'Fecha del Informe'],
            'Valor': [len(cursos_seleccionados), total_estudiantes, total_actividades,
                      total_calificaciones, datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
        }).to_excel(writer, sheet_name='Estadisticas', index=False)

        pd.DataFrame([{
            'ID_Curso': c.get('id'), 'Nombre': c.get('name'),
            'Codigo': c.get('course_code'), 'ID_SIS': c.get('sis_course_id'),
            'Periodo': c.get('enrollment_term_id', 'N/A'),
        } for c in cursos_seleccionados]).to_excel(writer, sheet_name='Cursos_Procesados', index=False)

        sin_cal = df_notas[df_notas['Nota_Obtenida'] == 'Sin calificar']
        if not sin_cal.empty:
            sin_cal[['Nombre_Estudiante', 'ID_SIS_Estudiante', 'Nombre_Curso',
                      'Codigo_Curso', 'Nombre_Actividad', 'Ponderacion_Maxima',
                      'Estado_Submision']].to_excel(writer, sheet_name='Sin_Calificar', index=False)

        tardias = df_notas[df_notas['Tarde'] == 'Sí']
        if not tardias.empty:
            tardias[['Nombre_Estudiante', 'ID_SIS_Estudiante', 'Nombre_Curso', 'Codigo_Curso',
                      'Nombre_Actividad', 'Nota_Obtenida', 'Ponderacion_Maxima',
                      'Fecha_Submision']].to_excel(writer, sheet_name='Entregas_Tardias', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo}")
    logging.info(f"   • Cursos: {len(cursos_seleccionados)} | Estudiantes: {total_estudiantes} "
                 f"| Actividades: {total_actividades} | Calificaciones: {total_calificaciones}")
    return str(nombre_archivo)


def generar_informe_notas_por_curso_especificos(client, cursos_seleccionados):
    """
    Nota por curso por estudiante en escala real (suma de scores).
    Puntos_Obtenidos / Puntos_Posibles reflejan la escala configurada en Canvas (ej. 0-500).
    """
    logging.info(f"📊 Generando informe por curso para {len(cursos_seleccionados)} curso(s)...")
    registro = []

    for i, curso in enumerate(cursos_seleccionados, 1):
        course_id = curso['id']
        curso_nombre = curso.get('name', 'Sin nombre')
        logging.info(f"  📘 Curso {i}/{len(cursos_seleccionados)}: {curso_nombre} (ID: {course_id})")

        enrollments = list(client.paginate(
            f"courses/{course_id}/enrollments",
            params={"type[]": "StudentEnrollment", "include[]": "grades", "per_page": 100},
            operation=f"Enrollments del curso {course_id}",
        ))
        submissions = list(client.paginate(
            f"courses/{course_id}/students/submissions",
            params={"student_ids[]": "all", "include[]": "assignment", "per_page": 100},
            operation=f"Submissions del curso {course_id}",
        ))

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
                'Nombre_Estudiante':       user.get('name', 'Sin nombre'),
                'ID_SIS_Estudiante':       user.get('sis_user_id', 'Sin SIS ID'),
                'Nombre_Curso':            curso_nombre,
                'ID_Curso':                course_id,
                'ID_SIS_Curso':            curso.get('sis_course_id', 'Sin SIS ID'),
                'Codigo_Curso':            curso.get('course_code', 'Sin código'),
                'Periodo_ID':              curso.get('enrollment_term_id', 'N/A'),
                'URL_Curso':               f"https://poli.instructure.com/courses/{course_id}",
                'Puntos_Obtenidos':        round(pts['obtenidos'], 2),
                'Puntos_Posibles':         round(pts['posibles'], 2),
                'Actividades_Calificadas': pts['calificadas'],
                'Estado_Matricula':        enrollment.get('enrollment_state', 'unknown'),
            })

    df = pd.DataFrame(registro)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = get_output_dir(__file__) / f"informe_notas_por_curso_especificos_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Notas_Por_Curso', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo} ({len(df)} registros)")
    return str(nombre_archivo)


def generar_informe_notas_multiperiodo(client, cursos_por_periodo):
    logging.info("📊 Generando informe por actividad para múltiples períodos...")

    registro_notas = []
    resumen_por_periodo = []
    total_cursos_global = 0
    total_estudiantes_global = 0
    total_actividades_global = 0
    total_calificaciones_global = 0

    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        estudiantes_periodo = actividades_periodo = calificaciones_periodo = cursos_procesados = 0

        for i, curso in enumerate(cursos_periodo, 1):
            try:
                curso_nombre = curso.get('name', 'Sin nombre')
                curso_codigo = curso.get('course_code', 'Sin código')
                sis_course_id = curso.get('sis_course_id', 'Sin SIS ID')
                course_url = f"https://poli.instructure.com/courses/{curso['id']}"

                logging.info(f"  📘 Curso {i}/{len(cursos_periodo)}: {curso_nombre} (ID: {curso['id']})")

                estudiantes = list(client.paginate(
                    f"courses/{curso['id']}/users",
                    params={"enrollment_type": "student", "per_page": 100},
                    operation=f"Estudiantes del curso {curso['id']}",
                ))
                actividades = list(client.paginate(
                    f"courses/{curso['id']}/assignments",
                    params={"per_page": 100},
                    operation=f"Actividades del curso {curso['id']}",
                ))

                estudiantes_periodo += len(estudiantes)
                actividades_periodo += len(actividades)
                logging.info(f"    👥 {len(estudiantes)} estudiantes | 📝 {len(actividades)} actividades")

                if not estudiantes or not actividades:
                    logging.warning(f"    ⚠️ Sin estudiantes o actividades, saltando...")
                    continue

                for actividad in actividades:
                    actividad_id = actividad.get('id')
                    ponderacion_maxima = actividad.get('points_possible') or 0

                    calificaciones = list(client.paginate(
                        f"courses/{curso['id']}/assignments/{actividad_id}/submissions",
                        params={"include[]": ["user"], "per_page": 100},
                        operation=f"Calificaciones actividad {actividad_id}",
                    ))

                    for cal in calificaciones:
                        try:
                            user_data = cal.get('user', {})
                            if not user_data:
                                continue
                            nota = cal.get('score')
                            registro_notas.append({
                                'Nombre_Estudiante':  user_data.get('name', 'Sin nombre'),
                                'ID_SIS_Estudiante':  user_data.get('sis_user_id', 'Sin SIS ID'),
                                'Nombre_Curso':       curso_nombre,
                                'ID_Curso':           curso['id'],
                                'ID_SIS_Curso':       sis_course_id,
                                'URL_Curso':          course_url,
                                'ID_Actividad':       actividad_id,
                                'Nombre_Actividad':   actividad.get('name', 'Sin nombre'),
                                'Nota_Obtenida':      nota if nota is not None else 'Sin calificar',
                                'Ponderacion_Maxima': ponderacion_maxima,
                                'Periodo_ID':         periodo_id,
                                'Codigo_Curso':       curso_codigo,
                                'Estado_Submision':   cal.get('workflow_state', 'unknown'),
                                'Fecha_Submision':    cal.get('submitted_at', 'No enviado'),
                                'Intentos':           cal.get('attempt', 0),
                                'Tarde':              'Sí' if cal.get('late', False) else 'No',
                            })
                            calificaciones_periodo += 1
                        except Exception as e:
                            logging.error(f"      ❌ Error procesando calificación: {str(e)}")

                cursos_procesados += 1

            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso['id']}: {str(e)}")

        resumen_por_periodo.append({
            'Periodo_ID':                    periodo_id,
            'Cursos_Procesados':             cursos_procesados,
            'Total_Estudiantes':             estudiantes_periodo,
            'Total_Actividades':             actividades_periodo,
            'Total_Calificaciones':          calificaciones_periodo,
            'Promedio_Estudiantes_Por_Curso': round(estudiantes_periodo / cursos_procesados, 2) if cursos_procesados else 0,
            'Promedio_Actividades_Por_Curso': round(actividades_periodo / cursos_procesados, 2) if cursos_procesados else 0,
        })
        total_cursos_global += cursos_procesados
        total_estudiantes_global += estudiantes_periodo
        total_actividades_global += actividades_periodo
        total_calificaciones_global += calificaciones_periodo

    df_notas = pd.DataFrame(registro_notas)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = get_output_dir(__file__) / f"informe_notas_estudiantes_{periodos_str}_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df_notas.to_excel(writer, sheet_name='Notas_Detalladas', index=False)
        pd.DataFrame(resumen_por_periodo).to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)

        pd.DataFrame({
            'Métrica': ['Períodos Analizados', 'Total Cursos', 'Total Estudiantes',
                        'Total Actividades', 'Total Calificaciones', 'Fecha del Informe'],
            'Valor': [', '.join(list(cursos_por_periodo.keys())), total_cursos_global,
                      total_estudiantes_global, total_actividades_global,
                      total_calificaciones_global, datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
        }).to_excel(writer, sheet_name='Estadisticas_Globales', index=False)

        for periodo_id in cursos_por_periodo.keys():
            df_p = df_notas[df_notas['Periodo_ID'] == periodo_id]
            if not df_p.empty:
                df_p[['Nombre_Estudiante', 'ID_SIS_Estudiante', 'Nombre_Curso', 'Codigo_Curso',
                       'ID_SIS_Curso', 'Nombre_Actividad', 'Nota_Obtenida', 'Ponderacion_Maxima',
                       'Estado_Submision', 'Tarde']].to_excel(writer, sheet_name=f'Notas_P{periodo_id}', index=False)

        sin_cal = df_notas[df_notas['Nota_Obtenida'] == 'Sin calificar']
        if not sin_cal.empty:
            sin_cal[['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante', 'Nombre_Curso',
                      'Codigo_Curso', 'Nombre_Actividad', 'Ponderacion_Maxima',
                      'Estado_Submision']].to_excel(writer, sheet_name='Sin_Calificar', index=False)

        tardias = df_notas[df_notas['Tarde'] == 'Sí']
        if not tardias.empty:
            tardias[['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante', 'Nombre_Curso',
                      'Codigo_Curso', 'Nombre_Actividad', 'Nota_Obtenida', 'Ponderacion_Maxima',
                      'Fecha_Submision']].to_excel(writer, sheet_name='Entregas_Tardias', index=False)

        if not df_notas.empty:
            df_notas.groupby(['Periodo_ID', 'Nombre_Estudiante', 'ID_SIS_Estudiante']).agg(
                Total_Actividades=('Nota_Obtenida', 'count'),
                Ponderacion_Total=('Ponderacion_Maxima', 'sum'),
                Cursos_Matriculado=('Nombre_Curso', lambda x: len(x.unique())),
            ).round(2).reset_index().to_excel(writer, sheet_name='Resumen_Estudiantes', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo}")
    logging.info(f"   • Períodos: {len(cursos_por_periodo)} | Cursos: {total_cursos_global} "
                 f"| Estudiantes: {total_estudiantes_global} | Calificaciones: {total_calificaciones_global}")
    return str(nombre_archivo)


def generar_informe_notas_por_curso_multiperiodo(client, cursos_por_periodo):
    """
    Nota por curso por estudiante en escala real (suma de scores).
    Puntos_Obtenidos / Puntos_Posibles reflejan la escala configurada en Canvas (ej. 0-500).
    """
    logging.info("📊 Generando informe por curso para múltiples períodos...")
    registro = []

    for periodo_id, cursos in cursos_por_periodo.items():
        logging.info(f"🎓 Período {periodo_id}: {len(cursos)} cursos")
        for i, curso in enumerate(cursos, 1):
            course_id = curso['id']
            curso_nombre = curso.get('name', 'Sin nombre')
            logging.info(f"  📘 Curso {i}/{len(cursos)}: {curso_nombre} (ID: {course_id})")

            enrollments = list(client.paginate(
                f"courses/{course_id}/enrollments",
                params={"type[]": "StudentEnrollment", "include[]": "grades", "per_page": 100},
                operation=f"Enrollments del curso {course_id}",
            ))
            submissions = list(client.paginate(
                f"courses/{course_id}/students/submissions",
                params={"student_ids[]": "all", "include[]": "assignment", "per_page": 100},
                operation=f"Submissions del curso {course_id}",
            ))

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
                    'Nombre_Estudiante':       user.get('name', 'Sin nombre'),
                    'ID_SIS_Estudiante':       user.get('sis_user_id', 'Sin SIS ID'),
                    'Nombre_Curso':            curso_nombre,
                    'ID_Curso':                course_id,
                    'ID_SIS_Curso':            curso.get('sis_course_id', 'Sin SIS ID'),
                    'Codigo_Curso':            curso.get('course_code', 'Sin código'),
                    'Periodo_ID':              periodo_id,
                    'URL_Curso':               f"https://poli.instructure.com/courses/{course_id}",
                    'Puntos_Obtenidos':        round(pts['obtenidos'], 2),
                    'Puntos_Posibles':         round(pts['posibles'], 2),
                    'Actividades_Calificadas': pts['calificadas'],
                    'Estado_Matricula':        enrollment.get('enrollment_state', 'unknown'),
                })

    df = pd.DataFrame(registro)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = get_output_dir(__file__) / f"informe_notas_por_curso_{periodos_str}_{timestamp}.xlsx"

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Notas_Por_Curso', index=False)
        for periodo_id in cursos_por_periodo.keys():
            df_p = df[df['Periodo_ID'] == periodo_id]
            if not df_p.empty:
                df_p.to_excel(writer, sheet_name=f'Notas_P{periodo_id}', index=False)

    logging.info(f"📤 Informe generado: {nombre_archivo} ({len(df)} registros)")
    return str(nombre_archivo)


# ---------------------- HELPERS DE MENÚ ----------------------

def mostrar_resumen_periodos(cursos_por_periodo):
    print("\n📊 PERÍODOS CARGADOS:")
    total_cursos = 0
    for periodo_id, cursos in cursos_por_periodo.items():
        print(f"  🎓 Período {periodo_id}: {len(cursos)} cursos")
        total_cursos += len(cursos)
    print(f"  🎯 TOTAL: {total_cursos} cursos en {len(cursos_por_periodo)} período(s)")


def seleccionar_tipo_informe():
    print("\n📋 TIPO DE INFORME A GENERAR")
    print("  a) Nota por ACTIVIDAD  — detalle de cada actividad por estudiante")
    print("  b) Nota por CURSO      — puntos obtenidos/posibles por estudiante")
    print("  c) AMBOS               — genera los dos informes")
    while True:
        tipo = input("Seleccione tipo (a/b/c): ").strip().lower()
        if tipo in ('a', 'b', 'c'):
            return tipo
        print("❌ Opción inválida. Ingrese a, b o c.")


# ---------------------- FUNCIÓN PRINCIPAL ----------------------

def main():
    setup_logging()

    if not config.validate():
        sys.exit(1)

    client = CanvasClient()
    account_id = config.CANVAS_ACCOUNT_ID

    cursos_por_periodo = {}
    periodos_list = []
    cursos_especificos = []
    modo_seleccion = None

    while True:
        print("\n" + "=" * 80)
        print("🎓 CANVAS LMS - GENERADOR DE INFORMES DE NOTAS")
        print("=" * 80)

        if modo_seleccion == 'periodos' and cursos_por_periodo:
            total = sum(len(c) for c in cursos_por_periodo.values())
            print(f"📊 Modo actual: PERÍODOS COMPLETOS ({len(cursos_por_periodo)} período(s), {total} cursos)")
        elif modo_seleccion == 'especificos' and cursos_especificos:
            print(f"📊 Modo actual: CURSOS ESPECÍFICOS ({len(cursos_especificos)} curso(s))")
        else:
            print("📊 Modo actual: NO CONFIGURADO")

        print("\n🧭 MENÚ PRINCIPAL")
        print("-" * 80)
        print("CONFIGURACIÓN:")
        print("  1. 📅 Configurar por PERÍODOS ACADÉMICOS")
        print("  2. 🎯 Seleccionar CURSOS ESPECÍFICOS")
        print("     ├─ a) Por IDs de curso")
        print("     ├─ b) Búsqueda por nombre/código")
        print("     └─ c) Desde archivo (CSV/TXT)")
        print()
        print("REPORTES:")
        print("  3. 📊 Generar informe de notas")
        print("  4. 📋 Ver resumen de configuración")
        print()
        print("OPCIONES:")
        print("  5. 🔄 Limpiar configuración")
        print("  6. 🚪 Salir")
        print("-" * 80)

        opcion = input("Seleccione una opción: ").strip()

        if opcion == "1":
            periodos_list = obtener_periodos_usuario()
            cursos_por_periodo = cargar_cursos_multiples_periodos(client, account_id, periodos_list)
            if sum(len(c) for c in cursos_por_periodo.values()) > 0:
                modo_seleccion = 'periodos'
                cursos_especificos = []
                mostrar_resumen_periodos(cursos_por_periodo)
            else:
                logging.error("❌ No se encontraron cursos en los períodos especificados")

        elif opcion == "2":
            print("\n🎯 SELECCIÓN DE CURSOS ESPECÍFICOS")
            print("  a) Por IDs de curso")
            print("  b) Búsqueda por nombre/código")
            print("  c) Desde archivo CSV/TXT")
            print("  d) Volver")
            sub = input("Método (a/b/c/d): ").strip().lower()

            if sub == 'a':
                ids = obtener_cursos_especificos_por_ids()
                if ids:
                    cursos_especificos = obtener_info_cursos_por_ids(client, ids)
                    if cursos_especificos:
                        modo_seleccion = 'especificos'
                        cursos_por_periodo = {}

            elif sub == 'b':
                if not periodos_list:
                    print("\n⚠️ Primero especifique períodos para buscar")
                    periodos_list = obtener_periodos_usuario()
                if periodos_list:
                    encontrados = buscar_cursos_por_criterio(client, account_id, periodos_list)
                    if encontrados:
                        cursos_especificos = mostrar_y_seleccionar_cursos(encontrados)
                        if cursos_especificos:
                            modo_seleccion = 'especificos'
                            cursos_por_periodo = {}

            elif sub == 'c':
                cursos_especificos = cargar_cursos_desde_archivo(client)
                if cursos_especificos:
                    modo_seleccion = 'especificos'
                    cursos_por_periodo = {}

        elif opcion == "3":
            if modo_seleccion == 'periodos' and cursos_por_periodo:
                total = sum(len(c) for c in cursos_por_periodo.values())
                print(f"\n🚀 Configuración: {total} cursos de {len(cursos_por_periodo)} período(s)")
                print("⏳ Este proceso puede tomar varios minutos...")
                tipo_informe = seleccionar_tipo_informe()
                if input("¿Desea continuar? (s/N): ").strip().lower() == 's':
                    try:
                        if tipo_informe in ('a', 'c'):
                            archivo = generar_informe_notas_multiperiodo(client, cursos_por_periodo)
                            print(f"\n✅ Informe por actividad: {archivo}")
                        if tipo_informe in ('b', 'c'):
                            archivo = generar_informe_notas_por_curso_multiperiodo(client, cursos_por_periodo)
                            print(f"\n✅ Informe por curso: {archivo}")
                    except Exception as e:
                        logging.error(f"❌ Error generando informe: {str(e)}")

            elif modo_seleccion == 'especificos' and cursos_especificos:
                print(f"\n🚀 Configuración: {len(cursos_especificos)} curso(s) específico(s)")
                tipo_informe = seleccionar_tipo_informe()
                if input("¿Desea continuar? (s/N): ").strip().lower() == 's':
                    try:
                        if tipo_informe in ('a', 'c'):
                            archivo = generar_informe_cursos_especificos(client, cursos_especificos)
                            print(f"\n✅ Informe por actividad: {archivo}")
                        if tipo_informe in ('b', 'c'):
                            archivo = generar_informe_notas_por_curso_especificos(client, cursos_especificos)
                            print(f"\n✅ Informe por curso: {archivo}")
                    except Exception as e:
                        logging.error(f"❌ Error generando informe: {str(e)}")
            else:
                print("⚠️ Primero debe configurar cursos (opción 1 o 2)")

        elif opcion == "4":
            if modo_seleccion == 'periodos' and cursos_por_periodo:
                mostrar_resumen_periodos(cursos_por_periodo)
            elif modo_seleccion == 'especificos' and cursos_especificos:
                print(f"\nModo: CURSOS ESPECÍFICOS — {len(cursos_especificos)} curso(s)")
                for i, c in enumerate(cursos_especificos, 1):
                    print(f"  {i:3d}. [ID: {c.get('id')}] {c.get('course_code', 'N/A')} - {c.get('name', '')[:50]}")
            else:
                print("⚠️ No hay configuración activa")

        elif opcion == "5":
            if input("¿Limpiar la configuración actual? (s/N): ").strip().lower() == 's':
                cursos_por_periodo = {}
                cursos_especificos = []
                periodos_list = []
                modo_seleccion = None
                print("✅ Configuración limpiada")

        elif opcion == "6":
            print("👋 Saliendo de la aplicación...")
            break

        else:
            print("❌ Opción inválida.")


if __name__ == "__main__":
    main()
