"""
Course upload manager for handling course creation and content migration.
"""

import os
from typing import Optional, Dict, Any

from utils.api_client import api_client
from utils.config import config
from colorama import Fore


class CourseUploadManager:
    """Manages course creation and content migration operations."""
    
    def __init__(self):
        """Initialize course upload manager."""
        if not config.validate_config():
            raise ValueError("Configuration validation failed")
    
    def create_course(self, name: str, account_id: int = 1) -> int:
        """Create a new course and return its ID."""
        try:
            data = {
                "course[name]": name,
                "course[course_code]": name,
                "course[is_public]": False,
                "course[license]": "private",
                "enroll_me": True
            }
            
            response = api_client.post(f"accounts/{account_id}/courses", data=data, operation="Create Course")
            
            if response:
                course_id = response.get('id')
                print(Fore.GREEN + f"✅ Curso creado: {response.get('name')} (ID: {course_id})")
                return course_id
            else:
                raise Exception("Failed to create course")
                
        except Exception as e:
            raise Exception(f"Error al crear curso: {e}")
    
    def copy_template_content(self, source_course_id: str, destination_course_id: int) -> int:
        """Copy content from template to new course and return migration ID."""
        import time
        
        # First, validate that the source template exists and is accessible
        try:
            template_info = api_client.get(f"courses/{source_course_id}", operation="Validate Template")
            if not template_info:
                raise Exception(f"Template {source_course_id} not found or not accessible")
            print(Fore.CYAN + f"✅ Template validado: {template_info.get('name', 'Unknown')}")
        except Exception as e:
            print(Fore.RED + f"❌ Error validando plantilla: {e}")
            raise Exception(f"Template validation failed: {e}")
        
        # Try to copy content with retry logic
        max_retries = 3
        retry_delay = 10  # seconds
        
        for attempt in range(max_retries):
            try:
                json_data = {
                    "migration_type": "course_copy_importer",
                    "settings": {
                        "source_course_id": int(source_course_id)
                    }
                }
                
                print(Fore.YELLOW + f"📦 Intentando copiar contenido (intento {attempt + 1}/{max_retries})...")
                
                response = api_client.post(
                    f"courses/{destination_course_id}/content_migrations", 
                    data=json_data, 
                    operation="Copy Template Content"
                )
                
                if response:
                    migration_id = response.get('id')
                    print(Fore.GREEN + f"✅ Migración iniciada (Migration ID: {migration_id})")
                    return migration_id
                else:
                    raise Exception("Failed to start content migration")
                    
            except Exception as e:
                error_msg = str(e)
                if "500" in error_msg or "internal_server_error" in error_msg.lower():
                    if attempt < max_retries - 1:
                        print(Fore.YELLOW + f"⚠️ Error del servidor Canvas (intento {attempt + 1}). Reintentando en {retry_delay} segundos...")
                        time.sleep(retry_delay)
                        retry_delay *= 2  # Exponential backoff
                        continue
                    else:
                        raise Exception(f"Canvas server error after {max_retries} attempts: {e}")
                else:
                    raise Exception(f"Error al copiar contenido: {e}")
        
        raise Exception("Failed to start content migration after all retries")
    
    def wait_for_migration(self, course_id: int, migration_id: int, timeout: int = 300) -> bool:
        """Wait for content migration to complete."""
        import time
        
        print(Fore.YELLOW + "⌛ Esperando que termine la migración...")
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                response = api_client.get(
                    f"courses/{course_id}/content_migrations/{migration_id}",
                    operation="Check Migration Status"
                )
                
                if response:
                    state = response.get('workflow_state')
                    
                    if state == 'completed':
                        print(Fore.GREEN + "✅ Migración completada.")
                        return True
                    elif state == 'failed':
                        raise Exception("❌ La migración falló.")
                    elif state == 'running':
                        print(Fore.YELLOW + "⏳ Migración en progreso...")
                    else:
                        print(Fore.YELLOW + f"⏳ Estado de migración: {state}")
                
                time.sleep(5)
                
            except Exception as e:
                print(Fore.RED + f"❌ Error al verificar migración: {e}")
                time.sleep(5)
        
        raise Exception(f"❌ Timeout esperando migración después de {timeout} segundos")
    
    def upload_file(self, course_id: int, file_path: str, parent_folder_path: str = "/") -> int:
        """Upload a file to the course and return file ID."""
        try:
            import os
            
            file_name = os.path.basename(file_path)
            file_size = os.path.getsize(file_path)
            
            # Initialize upload
            params = {
                'name': file_name,
                'parent_folder_path': parent_folder_path,
                'size': file_size,
                'on_duplicate': 'rename'
            }
            
            response = api_client.post(f"courses/{course_id}/files", data=params, operation="Initialize File Upload")
            
            if not response:
                raise Exception("Failed to initialize file upload")
            
            upload_url = response.get('upload_url')
            upload_params = response.get('upload_params')
            
            if not upload_url or not upload_params:
                raise Exception("Invalid upload response")
            
            # Upload file
            with open(file_path, 'rb') as f:
                import requests
                files = {'file': (file_name, f)}
                upload_response = requests.post(upload_url, data=upload_params, files=files)
                upload_response.raise_for_status()
            
            file_info = upload_response.json()
            file_id = file_info.get('id')
            
            print(Fore.CYAN + f'📁 Subido: {file_name}')
            return file_id
            
        except Exception as e:
            raise Exception(f"Error al subir archivo {file_path}: {e}")
    
    def get_course_info(self, course_id: int) -> Optional[Dict[str, Any]]:
        """Get course information."""
        try:
            response = api_client.get(f"courses/{course_id}", operation="Get Course Info")
            return response
        except Exception as e:
            print(Fore.RED + f"❌ Error al obtener información del curso: {e}")
            return None
    
    def delete_course(self, course_id: int) -> bool:
        """Delete a course (use with caution)."""
        try:
            response = api_client.delete(f"courses/{course_id}", operation="Delete Course")
            if response is not None:
                print(Fore.GREEN + f"✅ Curso {course_id} eliminado")
                return True
            return False
        except Exception as e:
            print(Fore.RED + f"❌ Error al eliminar curso: {e}")
            return False
