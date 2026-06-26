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

def cargar_cursos_multiples_periodos(api, account_id, periodos_list):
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
    todos_los_cursos = []
    for periodo, cursos in cursos_por_periodo.items():
        for curso in cursos:
            curso_con_periodo = curso.copy()
            curso_con_periodo['periodo_id'] = periodo
            todos_los_cursos.append(curso_con_periodo)
    return todos_los_cursos

# ---------------------- SELECCIÓN DE CURSOS PARA INFORMES ----------------------
def seleccionar_cursos_para_informe(cursos_por_periodo):
    print("\n🎯 SELECCIÓN DE CURSOS PARA EL INFORME")
    print("1. Generar informe para TODOS los cursos de todos los períodos")
    print("2. Generar informe para cursos ESPECÍFICOS (IDs separados por coma)")

    while True:
        opcion = input("Seleccione una opción (1-2): ").strip()

        if opcion == "1":
            total = sum(len(cursos) for cursos in cursos_por_periodo.values())
            print(f"✅ Se procesarán TODOS los cursos ({total} cursos en total)")
            return 'todos', None, cursos_por_periodo

        elif opcion == "2":
            ids_input = input("\n🔎 Ingrese los IDs de cursos separados por coma: ").strip()

            if not ids_input:
                print("❌ Debe ingresar al menos un ID")
                continue

            ids_solicitados = [i.strip() for i in ids_input.split(",") if i.strip().isdigit()]

            if not ids_solicitados:
                print("❌ No se ingresaron IDs válidos")
                continue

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
        url = f"{self.api_url}courses/{course_id}/users"
        params = {"enrollment_type": "teacher", "per_page": 100}
        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=10)
            if response.status_code == 200:
                return response.json()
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
        url = f"{self.api_url}courses/{course_id}/users"
        params = {"enrollment_type": "student", "per_page": 100}
        try:
            estudiantes_total = 0
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=10)
                if response.status_code == 200:
                    estudiantes = response.json()
                    estudiantes_total += len(estudiantes)
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None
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
        if not profesores:
            return "Sin profesor asignado", "Sin email"

        nombres_profesores = []
        emails_profesores = []

        for profesor in profesores:
            nombre = profesor.get('name', 'Sin nombre')
            email = profesor.get('email', profesor.get('login_id', 'Sin email'))
            nombres_profesores.append(nombre)
            emails_profesores.append(email)

        nombres_str = " | ".join(nombres_profesores)
        emails_str = " | ".join(emails_profesores)
        return nombres_str, emails_str

    # ----------------------------------------------------------------
    # NUEVOS MÉTODOS: BANCOS DE PREGUNTAS
    # ----------------------------------------------------------------

    def obtener_bancos_preguntas(self, course_id):
        """
        Obtiene todos los bancos de preguntas (Question Banks) del curso.

        Endpoint: GET /api/v1/courses/:course_id/question_banks
        Requiere el permiso 'manage_assignments' o 'read_question_banks' en Canvas.

        Retorna una lista de dicts con los metadatos de cada banco.
        En caso de error retorna una lista vacía junto con una cadena de descripción
        del error para facilitar el diagnóstico en el informe.
        """
        url = f"{self.api_url}courses/{course_id}/question_banks"
        params = {"per_page": 100}
        bancos = []

        try:
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)

                if response.status_code == 200:
                    bancos.extend(response.json())
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None  # Solo en la primera solicitud
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para obtener bancos del curso {course_id}")
                    return bancos, "Sin autorización"
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado al consultar bancos")
                    return bancos, "Curso no encontrado"
                else:
                    logging.warning(
                        f"⚠️ Código {response.status_code} al obtener bancos del curso {course_id}"
                    )
                    return bancos, f"HTTP {response.status_code}"

        except requests.exceptions.Timeout:
            logging.error(f"❌ Timeout al obtener bancos del curso {course_id}")
            return bancos, "Timeout"
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al obtener bancos del curso {course_id}: {str(e)}")
            return bancos, str(e)

        return bancos, None  # None = sin error

    def obtener_cantidad_preguntas_banco(self, course_id, bank_id):
        """
        Retorna el número total de preguntas en un banco específico.

        Endpoint: GET /api/v1/courses/:course_id/question_banks/:id/questions
        Itera por paginación para obtener el total real.

        Retorna un entero (0 si hay error).
        """
        url = f"{self.api_url}courses/{course_id}/question_banks/{bank_id}/questions"
        params = {"per_page": 100}
        total_preguntas = 0

        try:
            while url:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)

                if response.status_code == 200:
                    preguntas = response.json()
                    total_preguntas += len(preguntas)
                    url = response.links['next']['url'] if 'next' in response.links else None
                    params = None
                else:
                    logging.warning(
                        f"⚠️ Código {response.status_code} al obtener preguntas del banco "
                        f"{bank_id} (curso {course_id})"
                    )
                    break

        except requests.exceptions.Timeout:
            logging.error(f"❌ Timeout al obtener preguntas del banco {bank_id}")
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al obtener preguntas del banco {bank_id}: {str(e)}")

        return total_preguntas

    def obtener_metricas_bancos_preguntas(self, course_id):
        """
        Consolida las métricas de bancos de preguntas para un curso:

        Retorna un dict con:
          - total_bancos          (int)  : número de bancos encontrados
          - total_preguntas       (int)  : suma de todas las preguntas de todos los bancos
          - promedio_por_banco    (float): promedio de preguntas por banco (0 si no hay bancos)
          - detalle_bancos        (list) : lista con nombre y cantidad de cada banco
          - error                 (str|None): descripción del error si lo hubo, si no None
        """
        bancos, error_carga = self.obtener_bancos_preguntas(course_id)

        if error_carga:
            return {
                'total_bancos': 0,
                'total_preguntas': 0,
                'promedio_por_banco': 0.0,
                'detalle_bancos': [],
                'error': error_carga
            }

        detalle_bancos = []
        total_preguntas = 0

        for banco in bancos:
            bank_id = banco.get('id')
            bank_name = banco.get('title', 'Sin nombre')

            logging.info(f"    📚 Banco: '{bank_name}' (ID: {bank_id}) — contando preguntas...")
            qty = self.obtener_cantidad_preguntas_banco(course_id, bank_id)
            total_preguntas += qty

            detalle_bancos.append({
                'nombre': bank_name,
                'id': bank_id,
                'preguntas': qty
            })
            logging.info(f"       → {qty} pregunta(s)")

        total_bancos = len(bancos)
        promedio_por_banco = round(total_preguntas / total_bancos, 2) if total_bancos > 0 else 0.0

        return {
            'total_bancos': total_bancos,
            'total_preguntas': total_preguntas,
            'promedio_por_banco': promedio_por_banco,
            'detalle_bancos': detalle_bancos,
            'error': None
        }


# ---------------------- INFORME DE ACTIVIDADES MULTI-PERÍODO ----------------------
def generar_informe_actividades_multiperiodo(api, cursos_por_periodo, ids_cursos_filtrar=None):
    """
    Genera un informe Excel con la sumatoria de actividades y ponderaciones por curso
    para múltiples períodos académicos.

    Columnas nuevas respecto a la versión anterior:
      - Total_Bancos_Preguntas    : cantidad de bancos del curso
      - Total_Preguntas_Bancos    : suma de preguntas en todos los bancos
      - Promedio_Preguntas_Banco  : promedio de preguntas por banco
      - Detalle_Bancos            : desglose "nombre(n preguntas)" por banco
      - Error_Bancos              : descripción del error si la consulta falló
    """
    if ids_cursos_filtrar:
        logging.info(f"📊 Generando informe para {len(ids_cursos_filtrar)} curso(s) específico(s)...")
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

        # Acumuladores nuevos para el resumen de período
        total_bancos_periodo = 0
        total_preguntas_periodo = 0

        for i, curso in enumerate(cursos_periodo, 1):
            if ids_cursos_filtrar and str(curso['id']) not in ids_cursos_filtrar:
                continue

            logging.info(
                f"📘 [{i}/{total_cursos}] {curso.get('name', 'Sin nombre')} (ID: {curso['id']})"
            )

            try:
                # --- Subgrupos ---
                tiene_subgrupos = api.verificar_tiene_subgrupos(curso['id'])
                if tiene_subgrupos == 'SÍ':
                    cursos_con_subgrupos += 1

                # --- Profesores ---
                profesores = api.obtener_profesores_curso(curso['id'])
                nombres_profesores, emails_profesores = api.procesar_informacion_profesor(profesores)

                # --- Estudiantes ---
                cantidad_estudiantes = api.obtener_estudiantes_matriculados(curso['id'])
                total_estudiantes_periodo += cantidad_estudiantes

                # --- Actividades ---
                actividades = api.obtener_actividades_canvas(curso['id'])
                cantidad_actividades = len(actividades)
                total_actividades_periodo += cantidad_actividades

                ponderacion_maxima = 0
                detalle_actividades = []
                tipos_actividad = {}

                for actividad in actividades:
                    puntos = actividad.get('points_possible') or 0
                    ponderacion_maxima += puntos
                    detalle_actividades.append({
                        'nombre': actividad.get('name', 'Sin nombre'),
                        'puntos': puntos
                    })
                    for tipo in actividad.get('submission_types', ['unknown']):
                        tipos_actividad[tipo] = tipos_actividad.get(tipo, 0) + 1

                total_ponderacion_periodo += ponderacion_maxima

                # ----------------------------------------------------------------
                # NUEVO: Bancos de preguntas
                # ----------------------------------------------------------------
                logging.info(f"  📚 Consultando bancos de preguntas del curso {curso['id']}...")
                metricas_bancos = api.obtener_metricas_bancos_preguntas(curso['id'])

                total_bancos        = metricas_bancos['total_bancos']
                total_preguntas     = metricas_bancos['total_preguntas']
                promedio_xbanco     = metricas_bancos['promedio_por_banco']
                detalle_bancos      = metricas_bancos['detalle_bancos']
                error_bancos        = metricas_bancos['error']

                total_bancos_periodo    += total_bancos
                total_preguntas_periodo += total_preguntas

                # Texto legible para la celda de detalle
                if detalle_bancos:
                    detalle_bancos_str = " | ".join(
                        f"{b['nombre']} ({b['preguntas']} preg.)" for b in detalle_bancos
                    )
                else:
                    detalle_bancos_str = "Sin bancos" if not error_bancos else f"Error: {error_bancos}"

                logging.info(
                    f"  🗂️  Bancos: {total_bancos} | "
                    f"Preguntas totales: {total_preguntas} | "
                    f"Promedio/banco: {promedio_xbanco}"
                )
                # ----------------------------------------------------------------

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
                    # --- NUEVAS COLUMNAS ---
                    'Total_Bancos_Preguntas': total_bancos,
                    'Total_Preguntas_Bancos': total_preguntas,
                    'Promedio_Preguntas_Banco': promedio_xbanco,
                    'Detalle_Bancos': detalle_bancos_str,
                    'Error_Bancos': error_bancos if error_bancos else '',
                    # -----------------------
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
                    'Total_Bancos_Preguntas': 0,
                    'Total_Preguntas_Bancos': 0,
                    'Promedio_Preguntas_Banco': 0.0,
                    'Detalle_Bancos': f'Error: {str(e)}',
                    'Error_Bancos': str(e),
                    'Estado_Curso': 'Error',
                    'Fecha_Inicio': 'Error',
                    'Fecha_Fin': 'Error',
                    'Tipos_Actividades': f'Error: {str(e)}',
                    'Detalle_Actividades': f'Error: {str(e)}'
                })

        # Resumen del período
        promedio_actividades_periodo  = total_actividades_periodo / total_cursos if total_cursos > 0 else 0
        promedio_ponderacion_periodo  = total_ponderacion_periodo / total_cursos if total_cursos > 0 else 0
        promedio_estudiantes_periodo  = total_estudiantes_periodo / total_cursos if total_cursos > 0 else 0
        porcentaje_subgrupos          = (cursos_con_subgrupos / total_cursos * 100) if total_cursos > 0 else 0
        promedio_bancos_periodo       = total_bancos_periodo / total_cursos if total_cursos > 0 else 0
        promedio_preguntas_periodo    = total_preguntas_periodo / total_cursos if total_cursos > 0 else 0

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
            'Promedio_Ponderacion': round(promedio_ponderacion_periodo, 2),
            # --- NUEVAS COLUMNAS EN RESUMEN ---
            'Total_Bancos_Preguntas': total_bancos_periodo,
            'Total_Preguntas_Bancos': total_preguntas_periodo,
            'Promedio_Bancos_Por_Curso': round(promedio_bancos_periodo, 2),
            'Promedio_Preguntas_Por_Curso': round(promedio_preguntas_periodo, 2),
        })

        logging.info(f"📊 RESUMEN PERÍODO {periodo_id}:")
        logging.info(f"   • Cursos: {total_cursos}")
        logging.info(f"   • Cursos con SUBGRUPOS: {cursos_con_subgrupos} ({porcentaje_subgrupos:.1f}%)")
        logging.info(f"   • Total estudiantes: {total_estudiantes_periodo}")
        logging.info(f"   • Total bancos de preguntas: {total_bancos_periodo}")
        logging.info(f"   • Total preguntas en bancos: {total_preguntas_periodo}")
        logging.info(f"   • Promedio bancos/curso: {promedio_bancos_periodo:.1f}")
        logging.info(f"   • Promedio preguntas/curso: {promedio_preguntas_periodo:.1f}")

    # ----------------------------------------------------------------
    # Generar archivo Excel
    # ----------------------------------------------------------------
    df_informe          = pd.DataFrame(informe_data)
    df_resumen_periodos = pd.DataFrame(resumen_por_periodo)

    total_cursos_procesados     = len(df_informe)
    total_actividades_global    = df_informe['Total_Actividades'].sum()
    total_ponderacion_global    = df_informe['Ponderacion_Maxima'].sum()
    total_estudiantes_global    = df_informe['Estudiantes_Matriculados'].sum()
    promedio_actividades_global = df_informe['Total_Actividades'].mean()
    promedio_ponderacion_global = df_informe['Ponderacion_Maxima'].mean()
    promedio_estudiantes_global = df_informe['Estudiantes_Matriculados'].mean()
    cursos_sin_actividades      = len(df_informe[df_informe['Total_Actividades'] == 0])
    cursos_sin_ponderacion      = len(df_informe[df_informe['Ponderacion_Maxima'] == 0])
    cursos_sin_estudiantes      = len(df_informe[df_informe['Estudiantes_Matriculados'] == 0])
    cursos_con_subgrupos_global = len(df_informe[df_informe['Tiene_Subgrupos'] == 'SÍ'])
    cursos_sin_subgrupos_global = len(df_informe[df_informe['Tiene_Subgrupos'] == 'NO'])
    cursos_error_subgrupos      = len(df_informe[df_informe['Tiene_Subgrupos'] == 'ERROR'])
    porcentaje_subgrupos_global = (
        cursos_con_subgrupos_global / total_cursos_procesados * 100
    ) if total_cursos_procesados > 0 else 0

    # Métricas globales de bancos
    total_bancos_global         = df_informe['Total_Bancos_Preguntas'].sum()
    total_preguntas_global      = df_informe['Total_Preguntas_Bancos'].sum()
    promedio_bancos_global      = df_informe['Total_Bancos_Preguntas'].mean()
    promedio_preguntas_global   = df_informe['Total_Preguntas_Bancos'].mean()
    cursos_sin_bancos           = len(df_informe[df_informe['Total_Bancos_Preguntas'] == 0])
    cursos_con_error_bancos     = len(df_informe[df_informe['Error_Bancos'] != ''])
    promedio_preguntas_x_banco  = (
        round(total_preguntas_global / total_bancos_global, 2)
        if total_bancos_global > 0 else 0
    )

    timestamp    = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = os.path.join(
        OUTPUT_DIR,
        f"informe_actividades_multiperiodo_{periodos_str}.xlsx"
    )

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:

        # Hoja principal
        df_informe.to_excel(writer, sheet_name='Detalle_Cursos', index=False)

        # Resumen por períodos
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)

        # ----------------------------------------------------------------
        # NUEVA HOJA: Resumen de bancos de preguntas por período
        # ----------------------------------------------------------------
        resumen_bancos_data = {
            'Métrica': [
                'Total Bancos de Preguntas (global)',
                'Total Preguntas en Bancos (global)',
                'Promedio Bancos por Curso (global)',
                'Promedio Preguntas por Curso (global)',
                'Promedio Preguntas por Banco (global)',
                'Cursos SIN bancos de preguntas',
                'Cursos con error al consultar bancos',
            ],
            'Valor': [
                total_bancos_global,
                total_preguntas_global,
                round(promedio_bancos_global, 2),
                round(promedio_preguntas_global, 2),
                promedio_preguntas_x_banco,
                cursos_sin_bancos,
                cursos_con_error_bancos,
            ]
        }
        pd.DataFrame(resumen_bancos_data).to_excel(
            writer, sheet_name='Resumen_Bancos_Preguntas', index=False
        )

        # ----------------------------------------------------------------
        # NUEVA HOJA: Ranking de cursos por cantidad de bancos
        # ----------------------------------------------------------------
        top_bancos = df_informe.nlargest(20, 'Total_Bancos_Preguntas')[[
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Total_Bancos_Preguntas',
            'Total_Preguntas_Bancos', 'Promedio_Preguntas_Banco', 'Detalle_Bancos'
        ]]
        top_bancos.to_excel(writer, sheet_name='Top20_Bancos_Preguntas', index=False)

        # ----------------------------------------------------------------
        # NUEVA HOJA: Cursos sin bancos de preguntas
        # ----------------------------------------------------------------
        df_sin_bancos = df_informe[df_informe['Total_Bancos_Preguntas'] == 0][[
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Email_Profesor', 'Estudiantes_Matriculados',
            'Total_Actividades', 'Error_Bancos'
        ]]
        if not df_sin_bancos.empty:
            df_sin_bancos.to_excel(writer, sheet_name='Cursos_Sin_Bancos', index=False)

        # Resumen global
        tipo_informe = (
            f"Filtrado ({total_cursos_procesados} cursos)"
            if ids_cursos_filtrar
            else f"Todos ({total_cursos_procesados} cursos)"
        )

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
                '─── Bancos de Preguntas ───',
                'Total Bancos de Preguntas',
                'Total Preguntas en Bancos',
                'Promedio Bancos por Curso',
                'Promedio Preguntas por Curso',
                'Promedio Preguntas por Banco',
                'Cursos sin Bancos',
                'Cursos con Error en Bancos',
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
                '───────────────────────────',
                total_bancos_global,
                total_preguntas_global,
                round(promedio_bancos_global, 2),
                round(promedio_preguntas_global, 2),
                promedio_preguntas_x_banco,
                cursos_sin_bancos,
                cursos_con_error_bancos,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        pd.DataFrame(resumen_global_data).to_excel(
            writer, sheet_name='Resumen_Global', index=False
        )

        # Análisis por período (Top 10 incluyendo bancos)
        for periodo_id in cursos_por_periodo.keys():
            df_periodo = df_informe[df_informe['Periodo_ID'] == periodo_id]
            if not df_periodo.empty:
                cols_base = [
                    'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID', 'Nombre_Profesor',
                    'Estudiantes_Matriculados', 'Total_Actividades', 'Ponderacion_Maxima',
                    'Total_Bancos_Preguntas', 'Total_Preguntas_Bancos',
                    'Promedio_Preguntas_Banco', 'Tiene_Subgrupos'
                ]

                df_periodo.nlargest(10, 'Total_Actividades')[cols_base].to_excel(
                    writer, sheet_name=f'Top10_Act_P{periodo_id}', index=False
                )
                df_periodo.nlargest(10, 'Ponderacion_Maxima')[cols_base].to_excel(
                    writer, sheet_name=f'Top10_Pond_P{periodo_id}', index=False
                )
                df_periodo.nlargest(10, 'Estudiantes_Matriculados')[cols_base].to_excel(
                    writer, sheet_name=f'Top10_Est_P{periodo_id}', index=False
                )
                # NUEVO: Top 10 por bancos de preguntas
                df_periodo.nlargest(10, 'Total_Bancos_Preguntas')[cols_base].to_excel(
                    writer, sheet_name=f'Top10_Bancos_P{periodo_id}', index=False
                )

        # Cursos sin actividades
        cols_sin_act = [
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Email_Profesor', 'Estudiantes_Matriculados',
            'Estado_Curso', 'Ponderacion_Maxima', 'Tiene_Subgrupos',
            'Total_Bancos_Preguntas', 'Total_Preguntas_Bancos'
        ]
        cursos_vacios = df_informe[df_informe['Total_Actividades'] == 0][cols_sin_act]
        if not cursos_vacios.empty:
            cursos_vacios.to_excel(writer, sheet_name='Cursos_Sin_Actividades', index=False)

        # Cursos sin estudiantes
        cols_sin_est = [
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Email_Profesor', 'Total_Actividades',
            'Ponderacion_Maxima', 'Tiene_Subgrupos',
            'Total_Bancos_Preguntas', 'Total_Preguntas_Bancos'
        ]
        df_sin_est = df_informe[df_informe['Estudiantes_Matriculados'] == 0][cols_sin_est]
        if not df_sin_est.empty:
            df_sin_est.to_excel(writer, sheet_name='Cursos_Sin_Estudiantes', index=False)

        # Análisis subgrupos
        df_informe[[
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Estudiantes_Matriculados', 'Total_Actividades',
            'Ponderacion_Maxima', 'Tiene_Subgrupos',
            'Total_Bancos_Preguntas', 'Total_Preguntas_Bancos'
        ]].to_excel(writer, sheet_name='Analisis_Subgrupos', index=False)

        cols_subgrupos_detalle = [
            'Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'SIS_Course_ID',
            'Nombre_Profesor', 'Email_Profesor', 'Estudiantes_Matriculados',
            'Total_Actividades', 'Ponderacion_Maxima',
            'Total_Bancos_Preguntas', 'Total_Preguntas_Bancos'
        ]
        df_con_sub = df_informe[df_informe['Tiene_Subgrupos'] == 'SÍ'][cols_subgrupos_detalle]
        if not df_con_sub.empty:
            df_con_sub.to_excel(writer, sheet_name='Cursos_Con_Subgrupos', index=False)

        df_sin_sub = df_informe[df_informe['Tiene_Subgrupos'] == 'NO'][cols_subgrupos_detalle]
        if not df_sin_sub.empty:
            df_sin_sub.to_excel(writer, sheet_name='Cursos_Sin_Subgrupos', index=False)

        df_err_sub = df_informe[df_informe['Tiene_Subgrupos'] == 'ERROR'][cols_subgrupos_detalle]
        if not df_err_sub.empty:
            df_err_sub.to_excel(writer, sheet_name='Cursos_Error_Subgrupos', index=False)

        # Resumen de profesores
        profesores_resumen = []
        for _, row in df_informe.iterrows():
            if row['Nombre_Profesor'] not in ['Sin profesor asignado', 'Error']:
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
                        'Ponderacion_Maxima': row['Ponderacion_Maxima'],
                        'Total_Bancos_Preguntas': row['Total_Bancos_Preguntas'],
                        'Total_Preguntas_Bancos': row['Total_Preguntas_Bancos'],
                    })
        if profesores_resumen:
            pd.DataFrame(profesores_resumen).to_excel(
                writer, sheet_name='Resumen_Profesores', index=False
            )

    logging.info(f"📤 Informe generado: {nombre_archivo}")
    logging.info(f"📊 ESTADÍSTICAS GLOBALES:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Total cursos: {total_cursos_procesados}")
    logging.info(f"   • Total bancos de preguntas: {total_bancos_global}")
    logging.info(f"   • Total preguntas en bancos: {total_preguntas_global}")
    logging.info(f"   • Promedio bancos/curso: {round(promedio_bancos_global, 2)}")
    logging.info(f"   • Promedio preguntas/curso: {round(promedio_preguntas_global, 2)}")
    logging.info(f"   • Promedio preguntas/banco: {promedio_preguntas_x_banco}")
    logging.info(f"   • Cursos sin bancos: {cursos_sin_bancos}")

    return nombre_archivo


# ---------------------- INFORME DE FECHAS Y PONDERACIONES (sin cambios) ----------------------
def generar_informe_fechas_actividades_multiperiodo(api, cursos_por_periodo, ids_cursos_filtrar=None):
    if ids_cursos_filtrar:
        logging.info(f"📅 Generando informe detallado para {len(ids_cursos_filtrar)} curso(s)...")
    else:
        logging.info("📅 Generando informe detallado de fechas y ponderaciones...")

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
            if ids_cursos_filtrar and str(curso['id']) not in ids_cursos_filtrar:
                continue

            cursos_procesados_periodo += 1
            logging.info(f"📘 [{i}/{len(cursos_periodo)}] {curso.get('name', 'Sin nombre')} (ID: {curso['id']})")

            try:
                actividades = api.obtener_actividades_canvas(curso['id'])
                total_actividades_curso = len(actividades)
                ponderacion_total_curso = 0
                total_actividades_periodo += total_actividades_curso

                for actividad in actividades:
                    fecha_inicio        = actividad.get('unlock_at', 'No definida')
                    fecha_vencimiento   = actividad.get('due_at', 'No definida')
                    fecha_bloqueo       = actividad.get('lock_at', 'No definida')

                    ponderacion = actividad.get('points_possible') or 0
                    ponderacion_total_curso += ponderacion

                    tipo_submission    = ', '.join(actividad.get('submission_types', ['No definido']))
                    estado_publicacion = actividad.get('published', False)

                    actividades_detalladas.append({
                        'Periodo_ID': periodo_id,
                        'Curso_ID': curso['id'],
                        'Curso_Nombre': curso.get('name', 'Sin nombre'),
                        'Curso_Codigo': curso.get('course_code', 'Sin código'),
                        'Actividad_ID': actividad.get('id', 'Sin ID'),
                        'Actividad_Nombre': actividad.get('name', 'Sin nombre'),
                        'Ponderacion': ponderacion,
                        'Fecha_Inicio': formatear_fecha(fecha_inicio),
                        'Fecha_Vencimiento': formatear_fecha(fecha_vencimiento),
                        'Fecha_Bloqueo': formatear_fecha(fecha_bloqueo),
                        'Tipo_Submission': tipo_submission,
                        'Estado_Publicacion': 'Publicada' if estado_publicacion else 'No publicada',
                        'Descripcion': (
                            actividad.get('description', '')[:100] + '...'
                            if actividad.get('description') else 'Sin descripción'
                        )
                    })

                total_ponderacion_periodo += ponderacion_total_curso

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

        total_cursos_procesados += cursos_procesados_periodo
        resumen_periodos.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': cursos_procesados_periodo,
            'Total_Actividades': total_actividades_periodo,
            'Total_Ponderacion': total_ponderacion_periodo,
            'Promedio_Actividades_Por_Curso': round(
                total_actividades_periodo / cursos_procesados_periodo, 2
            ) if cursos_procesados_periodo > 0 else 0,
            'Promedio_Ponderacion_Por_Curso': round(
                total_ponderacion_periodo / cursos_procesados_periodo, 2
            ) if cursos_procesados_periodo > 0 else 0
        })

    df_actividades      = pd.DataFrame(actividades_detalladas)
    df_resumen_cursos   = pd.DataFrame(resumen_cursos)
    df_resumen_periodos = pd.DataFrame(resumen_periodos)

    total_actividades_global        = len(actividades_detalladas)
    total_ponderacion_global        = df_resumen_cursos['Ponderacion_Total'].sum()
    actividades_con_fecha_venc      = len([a for a in actividades_detalladas if a['Fecha_Vencimiento'] != 'No definida'])
    actividades_sin_ponderacion     = len([a for a in actividades_detalladas if a['Ponderacion'] == 0])

    periodos_str   = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = os.path.join(OUTPUT_DIR, f"informe_actividades.xlsx")

    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        df_actividades.to_excel(writer, sheet_name='Actividades_Detalladas', index=False)
        df_resumen_cursos.to_excel(writer, sheet_name='Resumen_Por_Cursos', index=False)
        df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)

        tipo_informe = (
            f"Filtrado ({total_cursos_procesados} cursos)"
            if ids_cursos_filtrar
            else f"Todos ({total_cursos_procesados} cursos)"
        )
        estadisticas_data = {
            'Métrica': [
                'Tipo de Informe', 'Períodos Analizados', 'Total Cursos Analizados',
                'Total Actividades Globales', 'Total Ponderación Global',
                'Actividades con Fecha de Vencimiento', 'Actividades sin Ponderación',
                'Promedio Actividades por Curso (Global)',
                'Promedio Ponderación por Curso (Global)', 'Fecha del Informe'
            ],
            'Valor': [
                tipo_informe,
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_procesados,
                total_actividades_global,
                total_ponderacion_global,
                actividades_con_fecha_venc,
                actividades_sin_ponderacion,
                round(total_actividades_global / total_cursos_procesados, 2) if total_cursos_procesados > 0 else 0,
                round(total_ponderacion_global / total_cursos_procesados, 2) if total_cursos_procesados > 0 else 0,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        pd.DataFrame(estadisticas_data).to_excel(
            writer, sheet_name='Estadisticas_Globales', index=False
        )

        for periodo_id in cursos_por_periodo.keys():
            actividades_periodo = [a for a in actividades_detalladas if a['Periodo_ID'] == periodo_id]
            if actividades_periodo:
                try:
                    fecha_limite = datetime.now() + pd.Timedelta(days=30)
                    actividades_proximas = []
                    for actividad in actividades_periodo:
                        if actividad['Fecha_Vencimiento'] != 'No definida':
                            try:
                                fecha_venc = datetime.strptime(actividad['Fecha_Vencimiento'], '%Y-%m-%d %H:%M:%S')
                                if fecha_venc <= fecha_limite:
                                    dias_restantes = (fecha_venc - datetime.now()).days
                                    act_copia = actividad.copy()
                                    act_copia['Dias_Restantes'] = dias_restantes
                                    actividades_proximas.append(act_copia)
                            except Exception:
                                continue
                    if actividades_proximas:
                        df_prox = pd.DataFrame(actividades_proximas).sort_values('Dias_Restantes')
                        df_prox.to_excel(writer, sheet_name=f'Proximas_P{periodo_id}', index=False)
                except Exception as e:
                    logging.warning(f"⚠️ No se pudo generar actividades próximas del período {periodo_id}: {str(e)}")

        actividades_sin_fechas = [
            a for a in actividades_detalladas
            if a['Fecha_Vencimiento'] == 'No definida'
            and a['Fecha_Inicio'] == 'No definida'
            and a['Fecha_Bloqueo'] == 'No definida'
        ]
        if actividades_sin_fechas:
            pd.DataFrame(actividades_sin_fechas).to_excel(
                writer, sheet_name='Actividades_Sin_Fechas', index=False
            )

    logging.info(f"📤 Informe detallado generado: {nombre_archivo}")
    return nombre_archivo


def formatear_fecha(fecha_str):
    if fecha_str and fecha_str != 'No definida':
        try:
            return datetime.fromisoformat(fecha_str.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
        except Exception:
            return fecha_str
    return 'No definida'


# ---------------------- LÓGICA DE APLICACIÓN MULTI-PERÍODO ----------------------
def aplicar_fechas_multiperiodo(api, cursos_por_periodo, actividades_df, filtro=None):
    logging.info(f"🔄 Aplicando fechas en {len(cursos_por_periodo)} período(s)...")
    log_total = []
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"🎓 APLICANDO FECHAS EN PERÍODO {periodo_id}")
        for curso in cursos_periodo:
            log_curso = aplicar_fechas_a_curso(
                api, curso['id'], actividades_df, curso['name'], filtro, periodo_id
            )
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
            ok, mensaje = api.actualizar_fecha(course_id, actividad_canvas, act['fecha_inicio'], act['fecha_fin'])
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
        logging.info(
            f"\n📘 Curso: {course_id}"
            + (f" | {nombre_curso}" if nombre_curso else "")
            + periodo_info
        )
        for linea in log_curso:
            logging.info(f"  ✅ {linea['actividad']} => {linea['fecha_inicio']} - {linea['fecha_fin']}")
        logging.info(f"🔢 Total actividades ajustadas en curso {course_id}: {actividades_aplicadas}")

    return log_curso


def aplicar_fechas_cursos_especificos_multiperiodo(api, cursos_por_periodo, ids_cursos, actividades_df, filtro=None):
    logging.info(f"🎯 Aplicando fechas a cursos específicos: {', '.join(ids_cursos)}")
    log_total = []
    cursos_encontrados = []
    cursos_no_encontrados = []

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
            cursos_encontrados.append({'curso': curso_encontrado, 'periodo': periodo_encontrado, 'id': curso_id})
        else:
            cursos_no_encontrados.append(curso_id)

    if cursos_no_encontrados:
        logging.warning(f"⚠️ Cursos no encontrados: {', '.join(cursos_no_encontrados)}")

    for item in cursos_encontrados:
        log_curso = aplicar_fechas_a_curso(
            api, item['curso']['id'], actividades_df, item['curso']['name'], filtro, item['periodo']
        )
        log_total.extend(log_curso)

    return log_total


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
    return None


def mostrar_resumen_periodos(cursos_por_periodo):
    print("\n📊 PERÍODOS CARGADOS:")
    total_cursos = 0
    for periodo_id, cursos in cursos_por_periodo.items():
        print(f"  🎓 Período {periodo_id}: {len(cursos)} cursos")
        total_cursos += len(cursos)
    print(f"  🎯 TOTAL: {total_cursos} cursos en {len(cursos_por_periodo)} período(s)")


OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data')

# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_csv_path = os.path.join(script_dir, 'activitiesmaster.csv')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    parser = argparse.ArgumentParser(
        description="Canvas LMS - Actualización masiva de fechas de actividades (Multi-Período)"
    )
    parser.add_argument('--csv', type=str, required=False, default=default_csv_path)
    parser.add_argument('--api_url', type=str, default='https://poli.instructure.com/api/v1/')
    parser.add_argument('--account_id', type=int, default=1)
    args = parser.parse_args()

    token = get_access_token()
    api   = CanvasAPI(args.api_url, token)

    try:
        actividades_df = cargar_archivo_csv(args.csv)
    except Exception as e:
        logging.error(e)
        sys.exit(1)

    periodos_list      = obtener_periodos_usuario()
    cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)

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
        print("6. 📊 Generar informe de actividades (incluye bancos de preguntas)")
        print("7. 📅 Generar informe detallado de fechas y ponderaciones")
        print("8. 📋 Ver resumen de períodos cargados")
        print("9. Salir")

        opcion = input("Seleccione una opción (1-9): ").strip()

        if opcion == "1":
            print(f"\n🚀 Aplicando fechas a TODOS los cursos ({total_cursos} cursos)")
            if input("¿Está seguro? (s/N): ").strip().lower() == 's':
                filtro = definir_filtro()
                log_cambios = aplicar_fechas_multiperiodo(api, cursos_por_periodo, actividades_df, filtro)
                log_total.extend(log_cambios)
                print(f"✅ Proceso completado. Se realizaron {len(log_cambios)} cambios.")
            else:
                print("❌ Operación cancelada")

        elif opcion == "2":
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
            mostrar_resumen_periodos(cursos_por_periodo)
            periodo_objetivo = input("\n🎓 Ingrese el ID del período objetivo: ").strip()

            if periodo_objetivo in cursos_por_periodo:
                cursos_periodo = cursos_por_periodo[periodo_objetivo]
                print(f"🚀 Aplicando fechas al período {periodo_objetivo} ({len(cursos_periodo)} cursos)")
                if input("¿Está seguro? (s/N): ").strip().lower() == 's':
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
                print(f"❌ El período {periodo_objetivo} no está cargado")

        elif opcion == "4":
            print("\n🔄 GESTIÓN DE PERÍODOS")
            print("1. Reemplazar períodos actuales")
            print("2. Agregar períodos adicionales")
            sub_opcion = input("Seleccione una opción (1-2): ").strip()

            if sub_opcion == "1":
                periodos_list      = obtener_periodos_usuario()
                cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
                total_cursos       = sum(len(c) for c in cursos_por_periodo.values())
                mostrar_resumen_periodos(cursos_por_periodo)
            elif sub_opcion == "2":
                nuevos_periodos = obtener_periodos_usuario()
                nuevos_cursos   = cargar_cursos_multiples_periodos(api, args.account_id, nuevos_periodos)
                for pid, cursos in nuevos_cursos.items():
                    if pid not in cursos_por_periodo:
                        cursos_por_periodo[pid] = cursos
                        logging.info(f"➕ Período {pid} agregado")
                    else:
                        logging.warning(f"⚠️ El período {pid} ya estaba cargado, se mantiene el anterior")
                total_cursos = sum(len(c) for c in cursos_por_periodo.values())
                mostrar_resumen_periodos(cursos_por_periodo)

        elif opcion == "5":
            if not log_total:
                logging.warning("⚠️ No hay datos para exportar.")
            else:
                df_log         = pd.DataFrame(log_total)
                timestamp      = datetime.now().strftime('%Y%m%d_%H%M%S')
                periodos_str   = '_'.join(list(cursos_por_periodo.keys()))
                nombre_archivo = os.path.join(
                    OUTPUT_DIR, f"log_actualizacion_multiperiodo_{periodos_str}_{timestamp}.xlsx"
                )
                df_log.to_excel(nombre_archivo, index=False)
                print(f"✅ Log exportado: {nombre_archivo}")

        elif opcion == "6":
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados.")
            else:
                try:
                    tipo_seleccion, ids_filtrar, cursos_filtrados = seleccionar_cursos_para_informe(
                        cursos_por_periodo
                    )
                    if tipo_seleccion:
                        nombre_archivo = generar_informe_actividades_multiperiodo(
                            api, cursos_filtrados, ids_filtrar
                        )
                        print(f"\n✅ Informe generado: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe: {str(e)}")

        elif opcion == "7":
            if not cursos_por_periodo or total_cursos == 0:
                logging.warning("⚠️ No hay cursos cargados.")
            else:
                try:
                    tipo_seleccion, ids_filtrar, cursos_filtrados = seleccionar_cursos_para_informe(
                        cursos_por_periodo
                    )
                    if tipo_seleccion:
                        nombre_archivo = generar_informe_fechas_actividades_multiperiodo(
                            api, cursos_filtrados, ids_filtrar
                        )
                        print(f"\n✅ Informe detallado generado: {nombre_archivo}")
                except Exception as e:
                    logging.error(f"❌ Error al generar el informe detallado: {str(e)}")

        elif opcion == "8":
            if cursos_por_periodo:
                mostrar_resumen_periodos(cursos_por_periodo)
            else:
                print("⚠️ No hay períodos cargados")

        elif opcion == "9":
            print("👋 Saliendo...")
            break

        else:
            logging.error("❌ Opción inválida.")


if __name__ == "__main__":
    main()