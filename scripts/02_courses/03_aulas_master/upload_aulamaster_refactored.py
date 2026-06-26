#!/usr/bin/env python3
"""
Refactored Upload Courses Script - Canvas LMS Automation
Modular architecture with separated concerns and improved maintainability.
"""

import sys
import os
from colorama import Fore, Style, init

# Add current directory and project root to path for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, current_dir)  # Current directory first (for local modules)
sys.path.insert(0, project_root)  # Project root second (for api_client, config)

# Import managers and utilities
from managers.template_manager import TemplateManager
from managers.course_upload_manager import CourseUploadManager
from managers.file_structure_manager import FileStructureManager
from managers.content_migration_manager import ContentMigrationManager
from managers.page_updater import PageUpdater
from models.upload_config import UploadConfig
from local_utils.progress_tracker import ProgressTracker, StepTracker

# Initialize colorama
init(autoreset=True)


class AulaMasterUploader:
    """Main class for handling the complete course upload process."""
    
    def __init__(self):
        """Initialize the uploader with all required managers."""
        self.progress_tracker = ProgressTracker()
        self.template_manager = None
        self.course_upload_manager = None
        self.file_structure_manager = None
        self.content_migration_manager = None
        self.page_updater = None
        self.config = None
    
    def get_user_input(self) -> UploadConfig:
        """Get user input for course creation."""
        print(Fore.CYAN + "🚀 Canvas LMS - Upload AulaMaster Refactorizado")
        print("=" * 60)
        
        # Get ZIP file name
        print(Fore.YELLOW + "\nIngrese el NOMBRE del archivo .ZIP (sin extensión):")
        zip_name = input("Nombre del archivo ZIP: ").strip()
        
        # Get course name
        print(Fore.YELLOW + "\nIngrese el NOMBRE del nuevo curso:")
        course_name = input("Nombre del curso: ").strip()
        
        # Create configuration
        config = UploadConfig.from_user_input(zip_name, course_name, "")
        
        # Validate configuration
        try:
            config.validate()
            print(Fore.GREEN + "✅ Configuración válida")
        except ValueError as e:
            print(Fore.RED + f"❌ Error en configuración: {e}")
            raise
        
        return config
    
    def select_template(self, config: UploadConfig) -> str:
        """Select course template."""
        print(Fore.BLUE + "\n📋 Seleccionando plantilla...")
        
        try:
            self.template_manager = TemplateManager(config.template_excel_path)
            template = self.template_manager.display_selection_menu()
            return template.url_id
        except Exception as e:
            print(Fore.RED + f"❌ Error al seleccionar plantilla: {e}")
            raise
    
    def create_course(self, config: UploadConfig) -> int:
        """Create new course."""
        print(Fore.BLUE + "\n🎓 Creando curso...")
        
        try:
            self.course_upload_manager = CourseUploadManager()
            course_id = self.course_upload_manager.create_course(config.course_name, config.account_id)
            return course_id
        except Exception as e:
            print(Fore.RED + f"❌ Error al crear curso: {e}")
            raise
    
    def migrate_template_content(self, template_id: str, course_id: int) -> bool:
        """Migrate content from template."""
        print(Fore.BLUE + "\n📦 Migrando contenido desde plantilla...")
        
        try:
            self.content_migration_manager = ContentMigrationManager()
            success = self.content_migration_manager.migrate_template_content(template_id, course_id)
            return success
        except Exception as e:
            print(Fore.RED + f"❌ Error en migración de contenido: {e}")
            raise
    
    def prepare_file_structure(self, config: UploadConfig) -> str:
        """Prepare and correct file structure."""
        print(Fore.BLUE + "\n📁 Preparando estructura de archivos...")
        
        try:
            self.file_structure_manager = FileStructureManager(config.base_path)
            archivos_path = self.file_structure_manager.extract_and_prepare(
                config.zip_file_path, 
                config.temp_extract_folder
            )
            return archivos_path
        except Exception as e:
            print(Fore.RED + f"❌ Error al preparar estructura de archivos: {e}")
            raise
    
    def upload_files(self, course_id: int, archivos_path: str) -> dict:
        """Upload all files to the course."""
        print(Fore.BLUE + "\n📤 Subiendo archivos...")
        
        try:
            uploaded_files = self.content_migration_manager.upload_all_files(course_id, archivos_path)
            return uploaded_files
        except Exception as e:
            print(Fore.RED + f"❌ Error al subir archivos: {e}")
            raise
    
    def update_pages(self, course_id: int, config: UploadConfig, uploaded_files: dict) -> bool:
        """Update all course pages with content."""
        print(Fore.BLUE + "\n📝 Actualizando páginas del curso...")
        
        try:
            self.page_updater = PageUpdater()
            
            # Update presentation page
            if "1. Presentación/index.html" in uploaded_files:
                self.page_updater.update_page_with_iframe(
                    course_id, 
                    "inicio-presentacion",
                    uploaded_files["1. Presentación/index.html"]
                )
            
            # Update closure page
            if "5. Cierre/index.html" in uploaded_files:
                self.page_updater.update_page_with_iframe(
                    course_id, 
                    "cierre-retroalimentacion",
                    uploaded_files["5. Cierre/index.html"]
                )
            
            # Update complementary pages
            for unidad in range(1, 5):
                ruta_pdf = f"4. Complementos/U{unidad}_Lectura_Complementaria.pdf"
                if ruta_pdf in uploaded_files:
                    self.page_updater.update_complementary_page(
                        course_id, 
                        f"unidad-{unidad}-complementario",
                        uploaded_files[ruta_pdf], 
                        unidad
                    )
            
            # Update material de trabajo page
            self.page_updater.update_material_trabajo_page(
                course_id, 
                "material-de-trabajo", 
                uploaded_files
            )
            
            # Update front page
            self.page_updater.update_front_page(
                course_id, 
                config.course_name, 
                config.front_excel_path, 
                config.front_html_path
            )
            
            # Update material fundamental pages
            for unidad in range(1, 5):
                unit_files = {k: v for k, v in uploaded_files.items() 
                             if k.startswith(f"2. Material fundamental/") and f"U{unidad}_" in k}
                if unit_files:
                    self.page_updater.update_material_fundamental_page(
                        course_id, 
                        unidad, 
                        unit_files
                    )
            
            # Link PDFs to assignments
            self.page_updater.link_pdfs_to_assignments(course_id, uploaded_files)
            
            return True
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar páginas: {e}")
            raise
    
    def cleanup(self, config: UploadConfig) -> bool:
        """Clean up temporary files."""
        print(Fore.BLUE + "\n🧹 Limpiando archivos temporales...")
        
        try:
            success = self.content_migration_manager.cleanup_temp_files(config.temp_extract_folder)
            return success
        except Exception as e:
            print(Fore.RED + f"❌ Error en limpieza: {e}")
            return False
    
    def run(self) -> bool:
        """Run the complete upload process."""
        try:
            self.progress_tracker.start()
            
            # Step 1: Get user input
            self.progress_tracker.step("Obteniendo entrada del usuario")
            config = self.get_user_input()
            self.config = config
            
            # Step 2: Select template
            self.progress_tracker.step("Seleccionando plantilla")
            template_id = self.select_template(config)
            config.template_id = template_id
            
            # Step 3: Create course
            self.progress_tracker.step("Creando curso")
            course_id = self.create_course(config)
            
            # Step 4: Migrate template content
            self.progress_tracker.step("Migrando contenido desde plantilla")
            if not self.migrate_template_content(template_id, course_id):
                raise Exception("La migración de contenido falló")
            
            # Step 5: Prepare file structure
            self.progress_tracker.step("Preparando estructura de archivos")
            archivos_path = self.prepare_file_structure(config)
            
            # Step 6: Upload files
            self.progress_tracker.step("Subiendo archivos")
            uploaded_files = self.upload_files(course_id, archivos_path)
            
            # Step 7: Update pages
            self.progress_tracker.step("Actualizando páginas del curso")
            if not self.update_pages(course_id, config, uploaded_files):
                raise Exception("La actualización de páginas falló")
            
            # Step 8: Cleanup
            self.progress_tracker.step("Limpiando archivos temporales")
            self.cleanup(config)
            
            # Success
            self.progress_tracker.finish(f"✅ Proceso completado exitosamente. Curso creado con ID: {course_id}")
            
            # Print summary
            self.print_summary(course_id, uploaded_files)
            
            return True
            
        except Exception as e:
            self.progress_tracker.error(f"Error en el proceso: {e}")
            return False
    
    def print_summary(self, course_id: int, uploaded_files: dict) -> None:
        """Print a summary of the upload operation."""
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📊 RESUMEN DE LA OPERACIÓN")
        print(Fore.CYAN + "=" * 60)
        print(Fore.WHITE + f"🎓 Curso ID: {course_id}")
        print(Fore.WHITE + f"📁 Archivos subidos: {len(uploaded_files)}")
        print(Fore.WHITE + f"📋 Plantilla utilizada: {self.config.template_id}")
        print(Fore.WHITE + f"📦 ZIP procesado: {os.path.basename(self.config.zip_file_path)}")
        print(Fore.CYAN + "=" * 60)


def main():
    """Main entry point."""
    try:
        uploader = AulaMasterUploader()
        success = uploader.run()
        
        if success:
            print(Fore.GREEN + "\n🎉 ¡Proceso completado exitosamente!")
        else:
            print(Fore.RED + "\n❌ El proceso falló. Revise los errores anteriores.")
            sys.exit(1)
            
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n⚠️  Proceso interrumpido por el usuario.")
        sys.exit(1)
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
