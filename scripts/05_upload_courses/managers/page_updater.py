"""
Page updater manager for updating Canvas course pages with content.
"""

import os
import re
import pandas as pd
from typing import Dict, Optional

from utils.api_client import api_client
from local_utils.html_generator import HTMLGenerator
from colorama import Fore


class PageUpdater:
    """Manages Canvas page updates and content integration."""
    
    def __init__(self):
        """Initialize page updater."""
        pass
    
    def update_page_with_iframe(self, course_id: int, page_url: str, file_id: int) -> bool:
        """Update a page with iframe content."""
        try:
            html = HTMLGenerator.generate_iframe_html(course_id, file_id)
            
            data = {
                "wiki_page": {
                    "body": html, 
                    "editing_roles": "teachers"
                }
            }
            
            response = api_client.put(
                f"courses/{course_id}/pages/{page_url}", 
                data=data, 
                operation=f"Update Page {page_url}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar página '{page_url}'")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar página '{page_url}': {e}")
            return False
    
    def update_complementary_page(self, course_id: int, page_url: str, file_id: int, unit: int) -> bool:
        """Update complementary material page."""
        try:
            html = HTMLGenerator.generate_complementary_page_html(course_id, file_id, unit)
            
            data = {
                "wiki_page": {
                    "body": html, 
                    "editing_roles": "teachers"
                }
            }
            
            response = api_client.put(
                f"courses/{course_id}/pages/{page_url}", 
                data=data, 
                operation=f"Update Complementary Page {page_url}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar página '{page_url}'")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar página '{page_url}': {e}")
            return False
    
    def update_material_trabajo_page(self, course_id: int, page_url: str, files_data: Dict[str, int]) -> bool:
        """Update material de trabajo page."""
        try:
            html = HTMLGenerator.generate_material_trabajo_html(course_id, files_data)
            
            data = {
                "wiki_page": {
                    "body": html, 
                    "editing_roles": "teachers"
                }
            }
            
            response = api_client.put(
                f"courses/{course_id}/pages/{page_url}", 
                data=data, 
                operation=f"Update Material Trabajo Page {page_url}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar página '{page_url}'")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar página '{page_url}': {e}")
            return False
    
    def update_material_fundamental_page(self, course_id: int, unit: int, files_data: Dict[str, int]) -> bool:
        """Update material fundamental page for a specific unit."""
        try:
            html = HTMLGenerator.generate_material_fundamental_html(course_id, unit, files_data)
            page_url = f"unidad-{unit}-material-fundamental"
            
            data = {
                "wiki_page": {
                    "body": html, 
                    "editing_roles": "teachers"
                }
            }
            
            response = api_client.put(
                f"courses/{course_id}/pages/{page_url}", 
                data=data, 
                operation=f"Update Material Fundamental Page Unit {unit}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ Página unidad-{unit}-material-fundamental actualizada correctamente.")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar página unidad-{unit}-material-fundamental")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar página unidad-{unit}-material-fundamental: {e}")
            return False
    
    def update_front_page(self, course_id: int, course_name: str, excel_path: str, html_template_path: str) -> bool:
        """Update the front page of the course."""
        try:
            # Load Excel data
            df = pd.read_excel(excel_path, sheet_name="Cargar", header=None)
            contenido = {str(df.iloc[i, 0]).strip().lower(): str(df.iloc[i, 1]).strip() for i in range(len(df))}
            
            # Extract content
            url_video = contenido.get("url video inicial", "")
            texto_inicio = contenido.get("párrafo de inicio", "")
            texto_u1 = contenido.get("párrafo de introducción 1", "")
            texto_u2 = contenido.get("párrafo de introducción 2", "")
            texto_u3 = contenido.get("párrafo de introducción 3", "")
            texto_u4 = contenido.get("párrafo de introducción 4", "")
            texto_cierre = contenido.get("párrafo de cierre", "")
            
            if not url_video:
                raise ValueError("❌ No se encontró la URL del video en el archivo Excel.")
            
            # Load HTML template
            with open(html_template_path, 'r', encoding='utf-8') as f:
                template_html = f.read()
            
            # Replace placeholders
            html = template_html
            html = html.replace('<h2 class="course_title">INSERTAR NOMBRE DEL CURSO</h2>', f'<h2 class="course_title">{course_name}</h2>')
            html = html.replace('src="INSERTAR URL DEL VÍDEO"', f'src="{url_video}"')
            html = html.replace("courses/81673", f"courses/{course_id}")
            
            # Replace module content
            html = self._replace_module_content(html, "INICIO", texto_inicio)
            html = self._replace_module_content(html, "UNIDAD 1", texto_u1)
            html = self._replace_module_content(html, "UNIDAD 2", texto_u2)
            html = self._replace_module_content(html, "UNIDAD 3", texto_u3)
            html = self._replace_module_content(html, "UNIDAD 4", texto_u4)
            html = self._replace_module_content(html, "CIERRE", texto_cierre)
            
            # Update page
            data = {
                "wiki_page": {
                    "body": html, 
                    "editing_roles": "teachers"
                }
            }
            
            response = api_client.put(
                f"courses/{course_id}/pages/front-del-curso", 
                data=data, 
                operation="Update Front Page"
            )
            
            if response:
                print(Fore.GREEN + "✅ Página 'front-del-curso' actualizada correctamente.")
                return True
            else:
                print(Fore.RED + "❌ Error al actualizar página 'front-del-curso'")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar página principal: {e}")
            return False
    
    def _replace_module_content(self, html: str, module_name: str, new_text: str) -> str:
        """Replace module content in HTML template."""
        pattern = rf'(<p class="modulo-title-2">\s*{module_name}\s*</p>[\s\S]*?<div class="modulo-desc">)([\s\S]*?)(</div>)'
        return re.sub(pattern, rf'\1{new_text}\3', html, flags=re.IGNORECASE)
    
    def link_pdfs_to_assignments(self, course_id: int, files_data: Dict[str, int]) -> bool:
        """Link PDFs to assignments and discussions."""
        try:
            # Mapping of PDF files to activity names
            vinculos_pdf_actividad = {
                "U1_Actividad_Formativa.pdf": [
                    "Unidad 1 - Actividad formativa",
                    "Unidad 1 - Actividad formativa - Semana 2 a 7"
                ],
                "U2_Actividad_Sumativa.pdf": [
                    "Unidad 2 - Actividad de entrega 1"
                ],
                "U3_Actividad_Formativa.pdf": [
                    "Unidad 3 - Actividad formativa"
                ],
                "U3_Actividad_Sumativa.pdf": [
                    "Unidad 3 - Actividad de entrega 1"
                ],
                "U4_Actividad_Sumativa.pdf": [
                    "Unidad 4 - Actividad de entrega 2",
                    "Unidad 4 - Actividad de entrega final"
                ]
            }
            
            # Get course files
            files = self._get_course_files(course_id)
            pdf_files = {f["display_name"]: f for f in files if f["display_name"].endswith(".pdf")}
            
            # Get assignments and discussions
            assignments = self._get_assignments(course_id)
            discussions = self._get_discussions(course_id)
            
            # Link PDFs to activities
            for pdf_name, actividades in vinculos_pdf_actividad.items():
                file_info = pdf_files.get(pdf_name)
                if not file_info:
                    print(Fore.RED + f"❌ No se encontró el archivo '{pdf_name}'.")
                    continue
                
                file_id = file_info["id"]
                embed_code = HTMLGenerator.generate_pdf_embed_html(course_id, file_id, pdf_name)
                
                for actividad_nombre in actividades:
                    # Try to find in assignments first
                    actividad = self._find_activity(actividad_nombre, assignments)
                    es_foro = False
                    
                    if not actividad:
                        # Try to find in discussions
                        actividad = self._find_activity(actividad_nombre, discussions)
                        es_foro = True if actividad else False
                    
                    if not actividad:
                        print(Fore.YELLOW + f"⚠ Actividad no encontrada: {actividad_nombre}")
                        continue
                    
                    # Update activity
                    if es_foro:
                        self._update_discussion(course_id, actividad, embed_code)
                    else:
                        self._update_assignment(course_id, actividad, embed_code)
            
            return True
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al vincular PDFs: {e}")
            return False
    
    def _get_course_files(self, course_id: int) -> list:
        """Get all files from the course."""
        files = []
        url = f"courses/{course_id}/files?per_page=100"
        
        while url:
            response = api_client.get(url, operation="Get Course Files")
            if response:
                files.extend(response)
                # Handle pagination if needed
                break  # Simplified for now
            else:
                break
        
        return files
    
    def _get_assignments(self, course_id: int) -> list:
        """Get all assignments from the course."""
        response = api_client.get(f"courses/{course_id}/assignments?per_page=100", operation="Get Assignments")
        return response if response else []
    
    def _get_discussions(self, course_id: int) -> list:
        """Get all discussions from the course."""
        response = api_client.get(f"courses/{course_id}/discussion_topics?per_page=100", operation="Get Discussions")
        return response if response else []
    
    def _find_activity(self, nombre_objetivo: str, activities: list) -> Optional[dict]:
        """Find activity by name."""
        from local_utils.file_utils import FileUtils
        
        nombre_limpio = FileUtils.normalize_text(nombre_objetivo)
        for actividad in activities:
            if FileUtils.normalize_text(actividad.get("name", actividad.get("title", ""))) == nombre_limpio:
                return actividad
        return None
    
    def _update_assignment(self, course_id: int, assignment: dict, embed_code: str) -> bool:
        """Update assignment with PDF embed."""
        try:
            descripcion_actual = assignment.get('description') or ''
            
            # Remove any previous image
            descripcion_sin_img = re.sub(
                r'<div><img\s+src="https://moodin\.mipoli\.co/imgmooact/entregas\.jpg".*?</div>',
                '', descripcion_actual, flags=re.IGNORECASE | re.DOTALL
            ).strip()
            
            # New description with image at the beginning
            nueva_descripcion = f"{HTMLGenerator.generate_assignment_header_html()}\n<p>{embed_code}</p>\n<br>{descripcion_sin_img}"
            
            data = {"assignment": {"description": nueva_descripcion}}
            
            response = api_client.put(
                f"courses/{course_id}/assignments/{assignment['id']}", 
                data=data, 
                operation=f"Update Assignment {assignment.get('name', 'Unknown')}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ PDF vinculado correctamente a la tarea: {assignment.get('name', 'Unknown')}")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar tarea: {assignment.get('name', 'Unknown')}")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar tarea: {e}")
            return False
    
    def _update_discussion(self, course_id: int, discussion: dict, embed_code: str) -> bool:
        """Update discussion with PDF embed."""
        try:
            nueva_descripcion = f"{embed_code}<br><br>{discussion.get('message', '')}"
            
            data = {"message": nueva_descripcion}
            
            response = api_client.put(
                f"courses/{course_id}/discussion_topics/{discussion['id']}", 
                data=data, 
                operation=f"Update Discussion {discussion.get('title', 'Unknown')}"
            )
            
            if response:
                print(Fore.GREEN + f"✅ PDF vinculado correctamente al foro: {discussion.get('title', 'Unknown')}")
                return True
            else:
                print(Fore.RED + f"❌ Error al actualizar foro: {discussion.get('title', 'Unknown')}")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar foro: {e}")
            return False
