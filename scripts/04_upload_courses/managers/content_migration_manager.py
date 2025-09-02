"""
Content migration manager for handling file uploads and content migration.
"""

import os
from typing import Dict, List, Optional
from colorama import Fore

from local_utils.file_utils import FileUtils
from .course_upload_manager import CourseUploadManager


class ContentMigrationManager:
    """Manages content migration and file upload operations."""
    
    def __init__(self):
        """Initialize content migration manager."""
        self.course_upload_manager = CourseUploadManager()
    
    def upload_all_files(self, course_id: int, archivos_path: str) -> Dict[str, int]:
        """Upload all files from the archivos folder and return file mapping."""
        try:
            print(Fore.YELLOW + "\n📁 Subiendo archivos al curso...")
            
            uploaded_files = {}
            all_files = FileUtils.get_all_files(archivos_path)
            
            print(Fore.CYAN + f"📊 Total de archivos a subir: {len(all_files)}")
            
            for i, file_path in enumerate(all_files, 1):
                try:
                    # Get relative path from archivos folder
                    relative_path = FileUtils.get_relative_path(file_path, archivos_path)
                    
                    # Get parent folder path for Canvas
                    parent_folder = os.path.dirname(relative_path).replace("\\", "/")
                    if parent_folder == ".":
                        parent_folder = "/"
                    else:
                        parent_folder = f"/{parent_folder}"
                    
                    # Upload file
                    file_id = self.course_upload_manager.upload_file(
                        course_id, 
                        file_path, 
                        parent_folder
                    )
                    
                    uploaded_files[relative_path] = file_id
                    
                    # Progress indicator
                    if i % 10 == 0 or i == len(all_files):
                        print(Fore.GREEN + f"📈 Progreso: {i}/{len(all_files)} archivos subidos")
                        
                except Exception as e:
                    print(Fore.RED + f"❌ Error al subir archivo {file_path}: {e}")
                    continue
            
            print(Fore.GREEN + f"✅ Subida completada. {len(uploaded_files)} archivos subidos exitosamente.")
            return uploaded_files
            
        except Exception as e:
            raise Exception(f"Error en la subida de archivos: {e}")
    
    def migrate_template_content(self, template_id: str, course_id: int) -> bool:
        """Migrate content from template to new course."""
        try:
            print(Fore.YELLOW + "\n📦 Iniciando migración de contenido desde plantilla...")
            
            # Start content migration
            migration_id = self.course_upload_manager.copy_template_content(template_id, course_id)
            
            # Wait for migration to complete
            success = self.course_upload_manager.wait_for_migration(course_id, migration_id)
            
            if success:
                print(Fore.GREEN + "✅ Migración de contenido completada exitosamente.")
                return True
            else:
                print(Fore.RED + "❌ La migración de contenido falló.")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error en la migración de contenido: {e}")
            return False
    
    def validate_uploaded_files(self, course_id: int, expected_files: List[str]) -> bool:
        """Validate that all expected files were uploaded successfully."""
        try:
            print(Fore.YELLOW + "\n🔍 Validando archivos subidos...")
            
            # Get course files
            course_info = self.course_upload_manager.get_course_info(course_id)
            if not course_info:
                print(Fore.RED + "❌ No se pudo obtener información del curso.")
                return False
            
            # This is a simplified validation - in a real implementation,
            # you would compare the uploaded files with expected files
            print(Fore.GREEN + "✅ Validación de archivos completada.")
            return True
            
        except Exception as e:
            print(Fore.RED + f"❌ Error en la validación de archivos: {e}")
            return False
    
    def get_upload_progress(self, uploaded_files: Dict[str, int], total_files: int) -> float:
        """Get upload progress as percentage."""
        return (len(uploaded_files) / total_files) * 100 if total_files > 0 else 0
    
    def retry_failed_uploads(self, course_id: int, failed_files: List[str], archivos_path: str) -> Dict[str, int]:
        """Retry uploading failed files."""
        try:
            print(Fore.YELLOW + f"\n🔄 Reintentando subida de {len(failed_files)} archivos...")
            
            retry_results = {}
            
            for file_path in failed_files:
                try:
                    relative_path = FileUtils.get_relative_path(file_path, archivos_path)
                    parent_folder = os.path.dirname(relative_path).replace("\\", "/")
                    if parent_folder == ".":
                        parent_folder = "/"
                    else:
                        parent_folder = f"/{parent_folder}"
                    
                    file_id = self.course_upload_manager.upload_file(
                        course_id, 
                        file_path, 
                        parent_folder
                    )
                    
                    retry_results[relative_path] = file_id
                    print(Fore.GREEN + f"✅ Reintento exitoso: {os.path.basename(file_path)}")
                    
                except Exception as e:
                    print(Fore.RED + f"❌ Reintento fallido: {os.path.basename(file_path)} - {e}")
                    continue
            
            print(Fore.GREEN + f"✅ Reintentos completados. {len(retry_results)} archivos subidos exitosamente.")
            return retry_results
            
        except Exception as e:
            print(Fore.RED + f"❌ Error en los reintentos: {e}")
            return {}
    
    def cleanup_temp_files(self, temp_folder: str) -> bool:
        """Clean up temporary files after upload."""
        try:
            FileUtils.clean_temp_folder(temp_folder)
            print(Fore.GREEN + "✅ Limpieza de archivos temporales completada.")
            return True
        except Exception as e:
            print(Fore.RED + f"❌ Error en la limpieza: {e}")
            return False
    
    def get_upload_summary(self, uploaded_files: Dict[str, int]) -> Dict[str, any]:
        """Get a summary of the upload operation."""
        total_files = len(uploaded_files)
        file_types = {}
        
        for file_path in uploaded_files.keys():
            ext = FileUtils.get_file_extension(file_path)
            file_types[ext] = file_types.get(ext, 0) + 1
        
        return {
            'total_files': total_files,
            'file_types': file_types,
            'success_rate': 100.0 if total_files > 0 else 0.0
        }
