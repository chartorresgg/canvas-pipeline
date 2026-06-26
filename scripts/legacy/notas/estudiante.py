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

# ---------------------- API CANVAS ----------------------
class CanvasAPI:
    def __init__(self, api_url, token):
        self.api_url = api_url
        self.headers = {"Authorization": f"Bearer {token}"}

    def _get_paginado(self, url, params=None):
        """Obtiene todos los resultados paginados de un endpoint."""
        resultados = []
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=15)
                if response.status_code == 200:
                    data = response.json()
                    if isinstance(data, list):
                        resultados.extend(data)
                    else:
                        return data  # Respuesta de objeto único
                    url = response.links.get('next', {}).get('url')
                    params = None
                elif response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización: {url}")
                    break
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Recurso no encontrado: {url}")
                    break
                else:
                    logging.warning(f"⚠️ Código {response.status_code} para: {url}")
                    break
            except requests.exceptions.Timeout:
                logging.error(f"❌ Timeout: {url}")
                break
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error de conexión: {str(e)}")
                break
        return resultados

    # ---------- USUARIO ----------
    def obtener_usuario_por_sis_id(self, sis_id):
        """
        Busca un usuario por su SIS ID.
        Canvas acepta el prefijo sis_user_id: para identificar por SIS.
        """
        url = f"{self.api_url}users/sis_user_id:{sis_id}"
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 404:
                logging.error(f"❌ No se encontró ningún usuario con SIS ID: {sis_id}")
                return None
            elif response.status_code == 401:
                logging.error("❌ Sin autorización para buscar usuarios.")
                return None
            else:
                logging.error(f"❌ Error {response.status_code} al buscar usuario {sis_id}")
                return None
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error de conexión al buscar usuario: {str(e)}")
            return None

    # ---------- MATRÍCULAS ----------
    def obtener_matriculas_estudiante(self, user_id, solo_activas=False):
        """
        Obtiene todas las matrículas del estudiante.
        Incluye fecha de matrícula, nota general, estado.
        """
        url = f"{self.api_url}users/{user_id}/enrollments"
        params = {
            "type[]": "StudentEnrollment",
            "per_page": 100,
            "include[]": ["observed_users", "avatar_url"]
        }
        if solo_activas:
            params["state[]"] = "active"

        matriculas = self._get_paginado(url, params)
        return matriculas

    # ---------- CURSO ----------
    def obtener_curso(self, course_id):
        """
        Obtiene información detallada del curso, incluyendo el término/período.
        """
        url = f"{self.api_url}courses/{course_id}"
        params = {
            "include[]": ["term", "total_students", "teachers", "account"]
        }
        return self._get_paginado(url, params)

    # ---------- ACTIVIDADES Y NOTAS ----------
    def obtener_submissions_estudiante(self, course_id, user_id):
        """
        Obtiene todas las entregas/calificaciones del estudiante en un curso.
        Incluye la información de cada actividad (assignment).
        """
        url = f"{self.api_url}courses/{course_id}/students/submissions"
        params = {
            "student_ids[]": user_id,
            "include[]": ["assignment", "rubric_assessment"],
            "per_page": 100
        }
        return self._get_paginado(url, params)

    # ---------- ANALYTICS: ACCESOS ----------
    def obtener_actividad_estudiante_curso(self, course_id, user_id):
        """
        Obtiene los datos de actividad/acceso del estudiante en un curso.
        Requiere que el módulo Analytics esté habilitado en Canvas.
        Endpoint: /courses/{id}/analytics/users/{user_id}/activity
        """
        url = f"{self.api_url}courses/{course_id}/analytics/users/{user_id}/activity"
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                logging.warning(
                    f"⚠️ Analytics no disponible para curso {course_id} "
                    f"(código {response.status_code}). Puede no tener el módulo habilitado."
                )
                return {}
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error obteniendo analytics curso {course_id}: {str(e)}")
            return {}

    def obtener_analytics_assignments_estudiante(self, course_id, user_id):
        """
        Obtiene métricas de actividades (puntualidad, participación) del estudiante.
        Endpoint: /courses/{id}/analytics/users/{user_id}/assignments
        """
        url = f"{self.api_url}courses/{course_id}/analytics/users/{user_id}/assignments"
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                return []
        except requests.exceptions.RequestException:
            return []


# ---------------------- HELPERS DE FORMATO ----------------------
def formatear_fecha(fecha_str):
    if not fecha_str:
        return "No definida"
    try:
        return datetime.fromisoformat(
            fecha_str.replace('Z', '+00:00')
        ).strftime('%Y-%m-%d %H:%M')
    except Exception:
        return str(fecha_str)

def formatear_nota(valor):
    if valor is None:
        return "Sin calificar"
    try:
        return round(float(valor), 2)
    except (ValueError, TypeError):
        return str(valor)


# ---------------------- SOLICITUD DE SIS ID ----------------------
def solicitar_sis_id():
    print("\n" + "="*70)
    print("🎓 CANVAS LMS - REPORTE DE ESTUDIANTE POR SIS ID")
    print("="*70)
    while True:
        sis_id = input("\n🆔 Ingrese el SIS ID del estudiante: ").strip()
        if not sis_id:
            print("❌ Debe ingresar un SIS ID.")
            continue
        return sis_id

def elegir_alcance_cursos():
    print("\n📚 ¿Qué cursos desea incluir en el reporte?")
    print("  1. Solo cursos activos (matriculado actualmente)")
    print("  2. Todos los cursos (historial completo)")
    while True:
        opcion = input("Seleccione (1/2): ").strip()
        if opcion == "1":
            return True   # solo_activas = True
        elif opcion == "2":
            return False  # solo_activas = False
        print("❌ Opción inválida.")


# ---------------------- CONSTRUCCIÓN DEL REPORTE ----------------------
def construir_reporte_estudiante(api, usuario, matriculas):
    """
    Itera sobre cada matrícula del estudiante y recolecta:
    - Datos del curso y período
    - Nota general del curso
    - Notas por actividad
    - Accesos al curso (analytics)
    """
    user_id        = usuario['id']
    nombre_usuario = usuario.get('name', 'Sin nombre')
    sis_id         = usuario.get('sis_user_id', 'Sin SIS ID')
    email          = usuario.get('email', usuario.get('login_id', 'Sin email'))

    logging.info(f"👤 Procesando estudiante: {nombre_usuario} | SIS: {sis_id} | Email: {email}")
    logging.info(f"📋 Total matrículas encontradas: {len(matriculas)}")

    # ---- Acumuladores ----
    filas_cursos        = []   # Una fila por curso
    filas_actividades   = []   # Una fila por actividad
    filas_accesos       = []   # Una fila por dato de acceso

    for idx, matricula in enumerate(matriculas, 1):
        course_id       = matricula.get('course_id')
        estado_matricula = matricula.get('enrollment_state', 'unknown')

        # Nota general del curso (viene dentro de la matrícula)
        grades          = matricula.get('grades', {})
        nota_final_pct  = formatear_nota(grades.get('final_score'))
        nota_final_grd  = grades.get('final_grade', 'Sin nota')
        nota_actual_pct = formatear_nota(grades.get('current_score'))
        nota_actual_grd = grades.get('current_grade', 'Sin nota')

        fecha_matricula = formatear_fecha(matricula.get('created_at'))
        fecha_inicio    = formatear_fecha(matricula.get('start_at'))
        fecha_fin       = formatear_fecha(matricula.get('end_at'))

        logging.info(
            f"  [{idx}/{len(matriculas)}] Procesando curso ID {course_id} "
            f"| Matrícula: {fecha_matricula} | Estado: {estado_matricula}"
        )

        # ---- Información del curso y período ----
        curso_info      = api.obtener_curso(course_id)
        if not isinstance(curso_info, dict):
            curso_info  = {}

        nombre_curso    = curso_info.get('name', 'Sin nombre')
        codigo_curso    = curso_info.get('course_code', 'Sin código')
        sis_course_id   = curso_info.get('sis_course_id', 'Sin SIS ID')
        estado_curso    = curso_info.get('workflow_state', 'unknown')
        course_url      = f"https://poli.instructure.com/courses/{course_id}"

        # Término / Período
        term            = curso_info.get('term', {}) or {}
        nombre_periodo  = term.get('name', 'Sin período')
        inicio_periodo  = formatear_fecha(term.get('start_at'))
        fin_periodo     = formatear_fecha(term.get('end_at'))

        # Fechas del curso
        fecha_inicio_curso = formatear_fecha(curso_info.get('start_at'))
        fecha_fin_curso    = formatear_fecha(curso_info.get('end_at'))

        # ---- Notas por actividad (se obtienen antes para calcular puntos reales del curso) ----
        submissions = api.obtener_submissions_estudiante(course_id, user_id)
        logging.info(f"    📝 Actividades encontradas: {len(submissions)}")

        # ---- Puntos reales en la escala del curso (ej. 0-500) ----
        # Se suman los scores individuales de cada submission calificada.
        # Esto refleja la escala real configurada en Canvas, no el porcentaje.
        puntos_obtenidos    = 0.0
        puntos_posibles     = 0.0
        actividades_calificadas = 0

        for sub in submissions:
            assignment = sub.get('assignment', {}) or {}
            score      = sub.get('score')
            posibles   = assignment.get('points_possible')

            if score is not None:
                try:
                    puntos_obtenidos += float(score)
                    actividades_calificadas += 1
                except (ValueError, TypeError):
                    pass

            if posibles is not None:
                try:
                    puntos_posibles += float(posibles)
                except (ValueError, TypeError):
                    pass

        puntos_obtenidos = round(puntos_obtenidos, 2)
        puntos_posibles  = round(puntos_posibles, 2)

        logging.info(
            f"    🏆 Puntos del curso: {puntos_obtenidos} / {puntos_posibles} "
            f"({actividades_calificadas} actividades calificadas)"
        )

        # ---- Fila del curso ----
        filas_cursos.append({
            'SIS_ID_Estudiante':          sis_id,
            'Nombre_Estudiante':          nombre_usuario,
            'Email_Estudiante':           email,
            'ID_Curso':                   course_id,
            'Nombre_Curso':               nombre_curso,
            'Codigo_Curso':               codigo_curso,
            'SIS_ID_Curso':               sis_course_id,
            'URL_Curso':                  course_url,
            'Periodo_Nombre':             nombre_periodo,
            'Periodo_Inicio':             inicio_periodo,
            'Periodo_Fin':                fin_periodo,
            'Fecha_Inicio_Curso':         fecha_inicio_curso,
            'Fecha_Fin_Curso':            fecha_fin_curso,
            'Estado_Curso':               estado_curso,
            'Estado_Matricula':           estado_matricula,
            'Fecha_Matricula':            fecha_matricula,
            # ── Nota en escala real del curso (0-500 o la que corresponda) ──
            'Puntos_Obtenidos':           puntos_obtenidos,
            'Puntos_Posibles':            puntos_posibles,
            'Actividades_Calificadas':    actividades_calificadas,
            # ── Porcentaje reportado por Canvas (referencia) ──
            'Nota_Final_%':               nota_final_pct,
            'Nota_Final_Letra':           nota_final_grd,
            'Nota_Actual_%':              nota_actual_pct,
            'Nota_Actual_Letra':          nota_actual_grd,
        })

        for sub in submissions:
            assignment  = sub.get('assignment', {}) or {}
            act_nombre  = assignment.get('name', 'Sin nombre')
            act_puntos  = formatear_nota(assignment.get('points_possible'))
            act_tipo    = ', '.join(assignment.get('submission_types', ['unknown']))
            act_publicada = 'Sí' if assignment.get('published', False) else 'No'

            fecha_vencimiento = formatear_fecha(assignment.get('due_at'))
            fecha_entrega     = formatear_fecha(sub.get('submitted_at'))
            fecha_calificada  = formatear_fecha(sub.get('graded_at'))

            nota_obtenida     = formatear_nota(sub.get('score'))
            nota_pct          = formatear_nota(sub.get('grade'))
            estado_entrega    = sub.get('workflow_state', 'unsubmitted')
            entrega_tarde     = 'Sí' if sub.get('late', False) else 'No'
            entrega_faltante  = 'Sí' if sub.get('missing', False) else 'No'
            intentos          = sub.get('attempt') or 0

            filas_actividades.append({
                'SIS_ID_Estudiante':   sis_id,
                'Nombre_Estudiante':   nombre_usuario,
                'ID_Curso':            course_id,
                'Nombre_Curso':        nombre_curso,
                'Codigo_Curso':        codigo_curso,
                'Periodo_Nombre':      nombre_periodo,
                'ID_Actividad':        sub.get('assignment_id'),
                'Nombre_Actividad':    act_nombre,
                'Tipo_Actividad':      act_tipo,
                'Publicada':           act_publicada,
                'Ponderacion_Maxima':  act_puntos,
                'Nota_Obtenida':       nota_obtenida,
                'Nota_%':              nota_pct,
                'Estado_Entrega':      estado_entrega,
                'Entrega_Tarde':       entrega_tarde,
                'Entrega_Faltante':    entrega_faltante,
                'Intentos':            intentos,
                'Fecha_Vencimiento':   fecha_vencimiento,
                'Fecha_Entrega':       fecha_entrega,
                'Fecha_Calificada':    fecha_calificada,
            })

        # ---- Accesos al curso (Analytics) ----
        actividad = api.obtener_actividad_estudiante_curso(course_id, user_id)

        # El endpoint retorna un objeto con contadores por tipo de acción
        if actividad and isinstance(actividad, dict):
            participaciones = actividad.get('participations', [])
            vistas          = actividad.get('page_views', {})

            # Resumen de vistas por fecha
            for fecha, conteo in vistas.items():
                filas_accesos.append({
                    'SIS_ID_Estudiante': sis_id,
                    'Nombre_Estudiante': nombre_usuario,
                    'ID_Curso':          course_id,
                    'Nombre_Curso':      nombre_curso,
                    'Periodo_Nombre':    nombre_periodo,
                    'Fecha':             fecha,
                    'Tipo':              'page_view',
                    'Conteo':            conteo,
                })

            for participacion in participaciones:
                filas_accesos.append({
                    'SIS_ID_Estudiante': sis_id,
                    'Nombre_Estudiante': nombre_usuario,
                    'ID_Curso':          course_id,
                    'Nombre_Curso':      nombre_curso,
                    'Periodo_Nombre':    nombre_periodo,
                    'Fecha':             formatear_fecha(participacion.get('created_at')),
                    'Tipo':              participacion.get('url', 'participación'),
                    'Conteo':            1,
                })
        else:
            # Si Analytics no está disponible, registrar igual con nota
            filas_accesos.append({
                'SIS_ID_Estudiante': sis_id,
                'Nombre_Estudiante': nombre_usuario,
                'ID_Curso':          course_id,
                'Nombre_Curso':      nombre_curso,
                'Periodo_Nombre':    nombre_periodo,
                'Fecha':             'N/D',
                'Tipo':              'Analytics no disponible',
                'Conteo':            0,
            })

    return filas_cursos, filas_actividades, filas_accesos


# ---------------------- GENERACIÓN DEL EXCEL ----------------------
def generar_excel(usuario, filas_cursos, filas_actividades, filas_accesos, output_dir='.'):
    sis_id      = usuario.get('sis_user_id', 'desconocido')
    nombre      = usuario.get('name', 'Estudiante').replace(' ', '_')
    timestamp   = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_arch = os.path.join(output_dir, f"reporte_{sis_id}_{nombre}_{timestamp}.xlsx")

    df_cursos       = pd.DataFrame(filas_cursos)
    df_actividades  = pd.DataFrame(filas_actividades)
    df_accesos      = pd.DataFrame(filas_accesos)

    os.makedirs(output_dir, exist_ok=True)

    with pd.ExcelWriter(nombre_arch, engine='openpyxl') as writer:

        # ── Hoja 1: Resumen del estudiante ──────────────────────────────
        resumen_data = {
            'Campo': [
                'Nombre',
                'SIS ID',
                'Email / Login',
                'Canvas User ID',
                'Total cursos en reporte',
                'Total actividades en reporte',
                'Fecha del reporte'
            ],
            'Valor': [
                usuario.get('name', 'N/D'),
                usuario.get('sis_user_id', 'N/D'),
                usuario.get('email', usuario.get('login_id', 'N/D')),
                usuario.get('id', 'N/D'),
                len(filas_cursos),
                len(filas_actividades),
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        pd.DataFrame(resumen_data).to_excel(writer, sheet_name='Resumen_Estudiante', index=False)

        # ── Hoja 2: Cursos y notas generales ────────────────────────────
        if not df_cursos.empty:
            df_cursos.to_excel(writer, sheet_name='Cursos_y_Notas_Generales', index=False)
        else:
            pd.DataFrame([{'Nota': 'Sin cursos encontrados'}]).to_excel(
                writer, sheet_name='Cursos_y_Notas_Generales', index=False)

        # ── Hoja 3: Notas por actividad ──────────────────────────────────
        if not df_actividades.empty:
            df_actividades.to_excel(writer, sheet_name='Notas_Por_Actividad', index=False)

            # ── Hoja 4: Actividades sin calificar ───────────────────────
            sin_calificar = df_actividades[df_actividades['Nota_Obtenida'] == 'Sin calificar']
            if not sin_calificar.empty:
                sin_calificar.to_excel(writer, sheet_name='Sin_Calificar', index=False)

            # ── Hoja 5: Entregas tardías ─────────────────────────────────
            tardias = df_actividades[df_actividades['Entrega_Tarde'] == 'Sí']
            if not tardias.empty:
                tardias.to_excel(writer, sheet_name='Entregas_Tardias', index=False)

            # ── Hoja 6: Actividades faltantes ───────────────────────────
            faltantes = df_actividades[df_actividades['Entrega_Faltante'] == 'Sí']
            if not faltantes.empty:
                faltantes.to_excel(writer, sheet_name='Actividades_Faltantes', index=False)

            # ── Hoja 7: Resumen de notas por curso ───────────────────────
            try:
                # Solo filas donde la nota es numérica para poder promediar
                df_num = df_actividades.copy()
                df_num['Nota_Obtenida_Num'] = pd.to_numeric(
                    df_num['Nota_Obtenida'], errors='coerce'
                )
                resumen_por_curso = df_num.groupby(
                    ['ID_Curso', 'Nombre_Curso', 'Codigo_Curso', 'Periodo_Nombre']
                ).agg(
                    Total_Actividades         = ('ID_Actividad', 'count'),
                    Actividades_Calificadas   = ('Nota_Obtenida_Num', 'count'),
                    Puntos_Obtenidos          = ('Nota_Obtenida_Num', 'sum'),
                    Puntos_Posibles           = ('Ponderacion_Maxima', 'sum'),
                    Entregas_Tardias          = ('Entrega_Tarde', lambda x: (x == 'Sí').sum()),
                    Actividades_Faltantes     = ('Entrega_Faltante', lambda x: (x == 'Sí').sum()),
                ).round(2).reset_index()
                resumen_por_curso.to_excel(writer, sheet_name='Resumen_Por_Curso', index=False)
            except Exception as e:
                logging.warning(f"⚠️ No se pudo generar el resumen por curso: {str(e)}")

        # ── Hoja 8: Accesos al curso (Analytics) ─────────────────────────
        if not df_accesos.empty:
            df_accesos.to_excel(writer, sheet_name='Accesos_Analytics', index=False)

    logging.info(f"📤 Reporte generado exitosamente: {nombre_arch}")
    return nombre_arch


# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Canvas LMS - Reporte completo de estudiante por SIS ID"
    )
    parser.add_argument(
        '--api_url', type=str,
        default='https://poli.instructure.com/api/v1/',
        help='URL base de la API de Canvas'
    )
    parser.add_argument(
        '--output_dir', type=str,
        default=os.path.join(
            os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data'
        ),
        help='Directorio donde se guardará el reporte Excel'
    )
    args = parser.parse_args()

    token = get_access_token()
    api   = CanvasAPI(args.api_url, token)

    while True:
        # 1. Solicitar SIS ID
        sis_id = solicitar_sis_id()

        # 2. Buscar usuario
        logging.info(f"🔍 Buscando usuario con SIS ID: {sis_id}...")
        usuario = api.obtener_usuario_por_sis_id(sis_id)

        if not usuario:
            print(f"\n❌ No se encontró ningún usuario con SIS ID: '{sis_id}'")
            reintentar = input("¿Desea ingresar otro SIS ID? (s/N): ").strip().lower()
            if reintentar != 's':
                print("👋 Saliendo...")
                sys.exit(0)
            continue

        print(f"\n✅ Usuario encontrado:")
        print(f"   👤 Nombre:       {usuario.get('name')}")
        print(f"   🆔 SIS ID:       {usuario.get('sis_user_id')}")
        print(f"   📧 Email/Login:  {usuario.get('email', usuario.get('login_id', 'N/D'))}")
        print(f"   🔑 Canvas ID:    {usuario.get('id')}")

        # 3. Elegir alcance
        solo_activas = elegir_alcance_cursos()

        # 4. Obtener matrículas
        logging.info("📚 Obteniendo matrículas del estudiante...")
        matriculas = api.obtener_matriculas_estudiante(usuario['id'], solo_activas=solo_activas)

        if not matriculas:
            print("⚠️ El estudiante no tiene matrículas en el alcance seleccionado.")
            continuar = input("¿Desea consultar otro estudiante? (s/N): ").strip().lower()
            if continuar != 's':
                print("👋 Saliendo...")
                break
            continue

        tipo_alcance = "activas" if solo_activas else "históricas"
        print(f"\n📋 Se encontraron {len(matriculas)} matrícula(s) {tipo_alcance}.")
        confirmar = input("¿Desea continuar con la generación del reporte? (s/N): ").strip().lower()

        if confirmar != 's':
            print("❌ Operación cancelada.")
            continuar = input("¿Desea consultar otro estudiante? (s/N): ").strip().lower()
            if continuar != 's':
                break
            continue

        # 5. Construir el reporte
        print("\n⏳ Generando reporte... esto puede tomar varios minutos.\n")
        try:
            filas_cursos, filas_actividades, filas_accesos = construir_reporte_estudiante(
                api, usuario, matriculas
            )

            # 6. Exportar a Excel
            nombre_archivo = generar_excel(
                usuario,
                filas_cursos,
                filas_actividades,
                filas_accesos,
                output_dir=args.output_dir
            )

            print(f"\n✅ Reporte generado exitosamente:")
            print(f"   📄 Archivo: {nombre_archivo}")
            print(f"\n📊 Resumen:")
            print(f"   • Cursos procesados:     {len(filas_cursos)}")
            print(f"   • Actividades:           {len(filas_actividades)}")
            sin_cal = sum(1 for r in filas_actividades if r['Nota_Obtenida'] == 'Sin calificar')
            tardias = sum(1 for r in filas_actividades if r['Entrega_Tarde'] == 'Sí')
            faltantes = sum(1 for r in filas_actividades if r['Entrega_Faltante'] == 'Sí')
            print(f"   • Sin calificar:         {sin_cal}")
            print(f"   • Entregas tardías:      {tardias}")
            print(f"   • Actividades faltantes: {faltantes}")
            print(f"   • Registros de accesos:  {len(filas_accesos)}")

        except Exception as e:
            logging.error(f"❌ Error generando el reporte: {str(e)}")

        # 7. Consultar otro estudiante
        print()
        continuar = input("¿Desea consultar otro estudiante? (s/N): ").strip().lower()
        if continuar != 's':
            print("👋 Saliendo de la aplicación...")
            break


if __name__ == "__main__":
    main()
    