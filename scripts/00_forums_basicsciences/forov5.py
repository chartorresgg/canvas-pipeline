import os
import sys
import requests
import pandas as pd
from colorama import Fore, Style, init
from typing import Dict, List, Optional
import json

init(autoreset=True)

class CanvasForumManager:
    def __init__(self):
        self.ACCESS_TOKEN = os.getenv('Access_Token')
        if not self.ACCESS_TOKEN:
            print(Fore.RED + "❌ Error: No se encontró el token de acceso. Configura la variable de entorno 'Access_Token'")
            sys.exit(1)
            
        self.API_URL = 'https://poli.instructure.com/api/v1'
        self.HEADERS = {"Authorization": f"Bearer {self.ACCESS_TOKEN}"}
        self.resultados = []
        self.df_cursos = None
        self.course_ids = []
        
        # Actividades específicas a procesar
        self.actividades_deseadas = [
            'Foro: Desarrollo del trabajo - Escenarios 3, 4 y 5',
            'Unidad 2 - Actividad de entrega'
        ]
        
        self.load_course_data()

    def load_course_data(self):
        """Cargar datos de cursos desde el archivo Excel"""
        try:
            base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            file_path = os.path.join(base_path, 'Ciencias_Basicas.xlsx')
            
            if not os.path.exists(file_path):
                print(Fore.RED + f"❌ Error: No se encontró el archivo {file_path}")
                sys.exit(1)
                
            self.df_cursos = pd.read_excel(file_path, sheet_name='Foros')
            self.df_cursos = self.df_cursos.dropna(subset=['canvas_course_id'])
            self.course_ids = self.df_cursos['canvas_course_id'].astype(int).tolist()
            
            print(Fore.GREEN + f"✅ Cargados {len(self.course_ids)} cursos desde el archivo Excel")
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al cargar datos de cursos: {str(e)}")
            sys.exit(1)

    def get_all_group_categories(self, course_id: int) -> Dict[int, str]:
        """Obtener todos los conjuntos de grupos de un curso"""
        url = f"{self.API_URL}/courses/{course_id}/group_categories"
        try:
            response = requests.get(url, headers=self.HEADERS, timeout=10)
            if response.status_code == 200:
                return {cat["id"]: cat["name"] for cat in response.json()}
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error de conexión al obtener grupos del curso {course_id}: {str(e)}")
        return {}

    def get_assignment_details(self, course_id: int, assignment_id: int) -> Dict:
        """Obtener detalles de una tarea específica"""
        if not assignment_id:
            return {}
            
        url = f"{self.API_URL}/courses/{course_id}/assignments/{assignment_id}"
        try:
            response = requests.get(url, headers=self.HEADERS, timeout=10)
            if response.status_code == 200:
                data = response.json()
                return {
                    'points_possible': data.get("points_possible"),
                    'unlock_at': data.get("unlock_at"),
                    'due_at': data.get("due_at"),
                    'lock_at': data.get("lock_at"),
                    'rubric_settings': data.get("rubric_settings"),
                    'rubric': data.get("rubric"),
                    'use_rubric_for_grading': data.get("use_rubric_for_grading", False)
                }
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error al obtener detalles de tarea {assignment_id}: {str(e)}")
        
        return {
            'points_possible': None, 'unlock_at': None, 'due_at': None, 'lock_at': None,
            'rubric_settings': None, 'rubric': None, 'use_rubric_for_grading': False
        }

    def get_course_settings(self, course_id: int) -> Dict:
        """Obtener configuración del curso, incluyendo configuración de SpeedGrader"""
        url = f"{self.API_URL}/courses/{course_id}/settings"
        try:
            response = requests.get(url, headers=self.HEADERS, timeout=10)
            if response.status_code == 200:
                data = response.json()
                return {
                    'filter_speed_grader_by_student_group': data.get("filter_speed_grader_by_student_group", False),
                    'course_name': data.get("name", ""),
                    'course_code': data.get("course_code", "")
                }
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error al obtener configuración del curso {course_id}: {str(e)}")
        
        return {
            'filter_speed_grader_by_student_group': False,
            'course_name': "",
            'course_code': ""
        }

    def check_rubric_association(self, assignment_details: Dict) -> Dict:
        """Verificar si una tarea tiene rúbrica asociada"""
        has_rubric = False
        rubric_id = None
        rubric_title = ""
        use_rubric_for_grading = assignment_details.get('use_rubric_for_grading', False)
        
        # Verificar si hay rúbrica en los detalles de la tarea
        rubric_data = assignment_details.get('rubric')
        if rubric_data and len(rubric_data) > 0:
            has_rubric = True
            # La primera entrada del rubric array contiene información de la rúbrica
            if isinstance(rubric_data, list) and len(rubric_data) > 0:
                rubric_info = rubric_data[0]
                if isinstance(rubric_info, dict):
                    rubric_title = rubric_info.get('title', 'Sin título')
            
        # También verificar rubric_settings si está disponible
        rubric_settings = assignment_details.get('rubric_settings')
        if rubric_settings and isinstance(rubric_settings, dict):
            rubric_id = rubric_settings.get('id')
            if rubric_settings.get('title'):
                rubric_title = rubric_settings.get('title', rubric_title)
                has_rubric = True
        
        return {
            'has_rubric': has_rubric,
            'rubric_id': rubric_id,
            'rubric_title': rubric_title,
            'use_rubric_for_grading': use_rubric_for_grading
        }
        """Buscar un foro específico por su título"""
        url = f"{self.API_URL}/courses/{course_id}/discussion_topics?per_page=100"
        try:
            response = requests.get(url, headers=self.HEADERS, timeout=10)
            if response.status_code == 200:
                discussions = response.json()
                for discussion in discussions:
                    if discussion.get('title') == title:
                        return discussion
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error al buscar foro en curso {course_id}: {str(e)}")
        return None

    def read_forum_configuration(self):
        """Opción 1: Leer configuración de todos los cursos"""
        print(Fore.CYAN + "\n" + "="*60)
        print(Fore.CYAN + "📖 LEYENDO CONFIGURACIÓN DE FOROS")
        print(Fore.CYAN + "="*60)
        
        self.resultados = []
        
        for course_id in self.course_ids:
            try:
                course_name = self.df_cursos[self.df_cursos['canvas_course_id'] == course_id]['course_name'].values[0]
                group_categories = self.get_all_group_categories(course_id)
                course_settings = self.get_course_settings(course_id)
                
                url = f"{self.API_URL}/courses/{course_id}/discussion_topics?per_page=100"
                response = requests.get(url, headers=self.HEADERS, timeout=10)

                if response.status_code == 200:
                    discussions = response.json()
                    for discussion in discussions:
                        title = discussion.get('title', 'Sin título')
                        
                        # Solo procesar las actividades deseadas
                        if title not in self.actividades_deseadas:
                            continue
                            
                        group_cat_id = discussion.get('group_category_id')
                        assignment_id = discussion.get('assignment_id')
                        pinned = discussion.get('pinned', False)
                        graded = discussion.get('require_initial_post') is not None or assignment_id is not None
                        published = discussion.get('published', None)

                        # Obtener detalles de la tarea si existe
                        assignment_details = self.get_assignment_details(course_id, assignment_id) if assignment_id else {}
                        points_possible = assignment_details.get('points_possible')
                        fecha_inicio = assignment_details.get('unlock_at') or discussion.get('delayed_post_at')
                        fecha_fin = assignment_details.get('lock_at') or discussion.get('lock_at')

                        # Verificar información de rúbrica
                        rubric_info = self.check_rubric_association(assignment_details)

                        # Determinar estado de configuración
                        if group_cat_id:
                            group_name = group_categories.get(group_cat_id, 'Desconocido')
                            estado = 'Correcto' if group_name == "SUBGRUPOS" else f'Asociado a: {group_name}'
                        else:
                            group_name = ''
                            estado = 'No es grupal'

                        self.resultados.append({
                            'course_id': course_id,
                            'course_name': course_name,
                            'discussion_title': title,
                            'group_category_id': group_cat_id,
                            'group_category_name': group_name,
                            'estado_configuracion': estado,
                            'assignment_id': assignment_id,
                            'points_possible': points_possible,
                            'pinned': pinned,
                            'graded': graded,
                            'fecha_inicio': fecha_inicio,
                            'fecha_fin': fecha_fin,
                            'published': published,
                            # Nuevos campos para rúbrica
                            'has_rubric': rubric_info['has_rubric'],
                            'rubric_id': rubric_info['rubric_id'],
                            'rubric_title': rubric_info['rubric_title'],
                            'use_rubric_for_grading': rubric_info['use_rubric_for_grading'],
                            # Nuevo campo para configuración de SpeedGrader
                            'speedgrader_filter_by_group': course_settings['filter_speed_grader_by_student_group']
                        })

                    print(Fore.GREEN + f"✅ {course_id} - {course_name}")
                else:
                    print(Fore.RED + f"❌ Error en curso {course_id} - Código: {response.status_code}")
                    
            except Exception as e:
                print(Fore.RED + f"❌ Error procesando curso {course_id}: {str(e)}")

        print(Fore.CYAN + f"\n✅ Configuración leída de {len(self.course_ids)} cursos")
        print(Fore.CYAN + f"📊 Se encontraron {len(self.resultados)} foros de las actividades especificadas")

    def associate_subgroups(self):
        """Opción 2: Asociar foros al grupo SUBGRUPOS"""
        if not self.resultados:
            print(Fore.YELLOW + "\n⚠️  Primero debes leer la configuración (Opción 1)")
            return

        print(Fore.CYAN + "\n" + "="*60)
        print(Fore.CYAN + "👥 ASOCIANDO FOROS A SUBGRUPOS")
        print(Fore.CYAN + "="*60)

        cambios_realizados = 0
        
        for resultado in self.resultados:
            if resultado['estado_configuracion'] == 'Correcto':
                continue  # Ya está asociado correctamente
                
            course_id = resultado['course_id']
            title = resultado['discussion_title']
            
            # Obtener categorías de grupo
            group_categories = self.get_all_group_categories(course_id)
            subgrupos_id = next((gid for gid, name in group_categories.items() 
                               if name.strip().upper() == "SUBGRUPOS"), None)

            if not subgrupos_id:
                print(Fore.RED + f"❌ No se encontró grupo 'SUBGRUPOS' en curso {course_id}")
                continue

            # Buscar el foro
            discussion = self.get_discussion_by_title(course_id, title)
            if not discussion:
                print(Fore.RED + f"❌ No se encontró el foro '{title}' en curso {course_id}")
                continue

            # Actualizar configuración
            success = self.update_discussion_settings(course_id, discussion['id'], 
                                                    {'group_category_id': subgrupos_id})
            if success:
                cambios_realizados += 1
                resultado['estado_configuracion'] = 'Correcto'
                resultado['group_category_id'] = subgrupos_id
                resultado['group_category_name'] = 'SUBGRUPOS'

        print(Fore.GREEN + f"\n✅ Se realizaron {cambios_realizados} asociaciones a SUBGRUPOS")

    def pin_forums(self):
        """Opción 3: Fijar foros (pinned = True)"""
        if not self.resultados:
            print(Fore.YELLOW + "\n⚠️  Primero debes leer la configuración (Opción 1)")
            return

        print(Fore.CYAN + "\n" + "="*60)
        print(Fore.CYAN + "📌 FIJANDO FOROS")
        print(Fore.CYAN + "="*60)

        cambios_realizados = 0
        
        for resultado in self.resultados:
            if resultado['pinned']:
                continue  # Ya está fijado
                
            course_id = resultado['course_id']
            title = resultado['discussion_title']

            # Buscar el foro
            discussion = self.get_discussion_by_title(course_id, title)
            if not discussion:
                print(Fore.RED + f"❌ No se encontró el foro '{title}' en curso {course_id}")
                continue

            # Actualizar configuración
            success = self.update_discussion_settings(course_id, discussion['id'], {'pinned': True})
            if success:
                cambios_realizados += 1
                resultado['pinned'] = True

        print(Fore.GREEN + f"\n✅ Se fijaron {cambios_realizados} foros")

    def generate_report(self):
        """Opción 4: Generar informe de configuraciones"""
        if not self.resultados:
            print(Fore.YELLOW + "\n⚠️  Primero debes leer la configuración (Opción 1)")
            return

        print(Fore.CYAN + "\n" + "="*60)
        print(Fore.CYAN + "📊 GENERANDO INFORME")
        print(Fore.CYAN + "="*60)

        # Crear DataFrame y exportar
        df_resultados = pd.DataFrame(self.resultados)
        
        # Generar archivos de reporte
        timestamp = pd.Timestamp.now().strftime("%Y%m%d_%H%M%S")
        csv_filename = f'reporte_configuracion_foros_{timestamp}.csv'
        excel_filename = f'reporte_configuracion_foros_{timestamp}.xlsx'
        
        # Exportar a CSV
        df_resultados.to_csv(csv_filename, index=False, encoding='utf-8-sig')
        
        # Exportar a Excel con formato
        with pd.ExcelWriter(excel_filename, engine='openpyxl') as writer:
            df_resultados.to_excel(writer, sheet_name='Configuración Foros', index=False)
            
        # Mostrar resumen en consola
        print(Fore.WHITE + "\n📈 RESUMEN DEL INFORME:")
        print("-" * 50)
        
        total_foros = len(df_resultados)
        foros_correctos = len(df_resultados[df_resultados['estado_configuracion'] == 'Correcto'])
        foros_fijados = len(df_resultados[df_resultados['pinned'] == True])
        foros_publicados = len(df_resultados[df_resultados['published'] == True])
        foros_con_rubrica = len(df_resultados[df_resultados['has_rubric'] == True])
        foros_rubrica_para_calificar = len(df_resultados[df_resultados['use_rubric_for_grading'] == True])
        cursos_con_speedgrader_filtrado = len(df_resultados[df_resultados['speedgrader_filter_by_group'] == True])
        
        print(f"📊 Total de foros analizados: {total_foros}")
        print(f"✅ Asociados correctamente a SUBGRUPOS: {foros_correctos}")
        print(f"📌 Foros fijados (pinned): {foros_fijados}")
        print(f"🌐 Foros publicados: {foros_publicados}")
        print(f"📋 Foros con rúbrica asociada: {foros_con_rubrica}")
        print(f"📝 Foros con rúbrica para calificación: {foros_rubrica_para_calificar}")
        print(f"🎯 Cursos con SpeedGrader filtrado por grupo: {cursos_con_speedgrader_filtrado}")
        
        # Mostrar estados de configuración
        estados = df_resultados['estado_configuracion'].value_counts()
        print(f"\n🔧 Estados de configuración:")
        for estado, cantidad in estados.items():
            print(f"  - {estado}: {cantidad}")
        
        # Mostrar información de rúbricas
        if foros_con_rubrica > 0:
            print(f"\n📋 Información de Rúbricas:")
            rubricas_unicas = df_resultados[df_resultados['has_rubric'] == True]['rubric_title'].value_counts()
            for rubrica, cantidad in rubricas_unicas.head(5).items():  # Top 5 más comunes
                print(f"  - '{rubrica}': {cantidad} foro(s)")
            if len(rubricas_unicas) > 5:
                print(f"  ... y {len(rubricas_unicas) - 5} rúbricas más")
        
        print(Fore.GREEN + f"\n✅ Archivos generados:")
        print(Fore.GREEN + f"   📄 {csv_filename}")
        print(Fore.GREEN + f"   📊 {excel_filename}")

    def update_discussion_settings(self, course_id: int, discussion_id: int, settings: Dict) -> bool:
        """Actualizar configuración de un foro"""
        url = f"{self.API_URL}/courses/{course_id}/discussion_topics/{discussion_id}"
        try:
            response = requests.put(url, headers=self.HEADERS, json=settings, timeout=10)
            if response.status_code == 200:
                settings_str = ", ".join([f"{k}={v}" for k, v in settings.items()])
                print(Fore.YELLOW + f"📌 Foro actualizado (curso {course_id}): {settings_str}")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar foro en curso {course_id}. Código: {response.status_code}")
                return False
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error de conexión al actualizar foro: {str(e)}")
            return False

    def show_menu(self):
        """Mostrar menú principal"""
        print(Fore.CYAN + Style.BRIGHT + "\n" + "="*60)
        print(Fore.CYAN + Style.BRIGHT + "🎯 GESTOR DE CONFIGURACIÓN DE FOROS CANVAS")
        print(Fore.CYAN + Style.BRIGHT + "="*60)
        print(Fore.WHITE + "1. 📖 Leer la configuración de los cursos")
        print(Fore.WHITE + "2. 👥 Asociar la pestaña de SUBGRUPOS")  
        print(Fore.WHITE + "3. 📌 Fijar los foros (pinned = True)")
        print(Fore.WHITE + "4. 📊 Generar informe de configuraciones de foros")
        print(Fore.WHITE + "5. 🚪 Salir")
        print(Fore.CYAN + "="*60)

    def run(self):
        """Ejecutar el programa principal"""
        while True:
            self.show_menu()
            
            try:
                opcion = input(Fore.MAGENTA + "\n🔸 Selecciona una opción (1-5): ").strip()
                
                if opcion == '1':
                    self.read_forum_configuration()
                elif opcion == '2':
                    self.associate_subgroups()
                elif opcion == '3':
                    self.pin_forums()
                elif opcion == '4':
                    self.generate_report()
                elif opcion == '5':
                    print(Fore.GREEN + "\n👋 ¡Hasta luego!")
                    break
                else:
                    print(Fore.RED + "❌ Opción no válida. Por favor selecciona un número del 1 al 5.")
                    
                input(Fore.YELLOW + "\n⏸️  Presiona Enter para continuar...")
                
            except KeyboardInterrupt:
                print(Fore.YELLOW + "\n\n⚠️  Programa interrumpido por el usuario.")
                break
            except Exception as e:
                print(Fore.RED + f"❌ Error inesperado: {str(e)}")
                input(Fore.YELLOW + "⏸️  Presiona Enter para continuar...")

if __name__ == "__main__":
    try:
        manager = CanvasForumManager()
        manager.run()
    except Exception as e:
        print(Fore.RED + f"❌ Error al inicializar el programa: {str(e)}")
        input("Presiona Enter para salir...")