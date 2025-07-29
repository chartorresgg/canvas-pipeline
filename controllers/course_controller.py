"""
Course controller for Canvas LMS operations.
Implements business logic for course-related operations.
"""

import pandas as pd
from typing import List, Optional, Dict, Any
from datetime import datetime
from colorama import Fore, Style

from models.course import Course, CourseManager
from utils.api_client import api_client
from utils.validators import validate_file_path, ValidationError
from utils.helpers import load_excel_data, save_data_to_excel, generate_timestamp, print_progress


class CourseController:
    """Controller for course-related business logic."""
    
    def __init__(self):
        """Initialize the course controller."""
        self.course_manager = CourseManager()
    
    def create_courses_from_excel(self, excel_file: str, account_id: int, source_course_id: Optional[int] = None) -> List[Course]:
        """
        Create courses from Excel file data.
        
        Args:
            excel_file: Path to Excel file containing course data
            account_id: Canvas account ID where courses will be created
            source_course_id: Optional source course ID for content copying
            
        Returns:
            List of created Course objects
        """
        try:
            # Read Excel file
            df = pd.read_excel(excel_file)
            print(Fore.BLUE + f"📊 Leyendo {len(df)} cursos desde {excel_file}")
            
            created_courses = []
            
            for index, row in df.iterrows():
                try:
                    # Extract course data
                    course_name = row.get('NOMBRE_CURSO', row.get('course_name', ''))
                    sis_course_id = row.get('ID SIS', row.get('sis_course_id', ''))
                    
                    if not course_name:
                        print(Fore.YELLOW + f"⚠️  Fila {index + 1}: Nombre de curso vacío, saltando...")
                        continue
                    
                    # Create course
                    course = self.course_manager.create_course(
                        name=course_name,
                        course_code=course_name,
                        account_id=account_id,
                        sis_course_id=sis_course_id[:25] if sis_course_id else None,
                        term_id=1228,  # Default term ID
                        offer=True
                    )
                    
                    if course:
                        created_courses.append(course)
                        print(Fore.GREEN + f"✅ Curso creado: {course.name} (ID: {course.id})")
                        
                        # Copy content if source course is provided
                        if source_course_id:
                            if self.course_manager.copy_course(source_course_id, course.id):
                                print(Fore.GREEN + f"📋 Contenido copiado al curso {course.name}")
                            else:
                                print(Fore.RED + f"❌ Error al copiar contenido al curso {course.name}")
                    else:
                        print(Fore.RED + f"❌ Error al crear curso: {course_name}")
                        
                except Exception as e:
                    print(Fore.RED + f"❌ Error en fila {index + 1}: {e}")
                    continue
            
            print(Fore.GREEN + f"\n🎉 Proceso completado. {len(created_courses)} cursos creados exitosamente.")
            return created_courses
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al procesar archivo Excel: {e}")
            return []
    
    def create_courses_with_content_migration(self, excel_file: str, account_id: int, source_course_id: int, 
                                           output_file: str = None) -> Dict[str, Any]:
        """
        Create courses from Excel and copy content from source course.
        
        Args:
            excel_file: Path to Excel file containing course data
            account_id: Canvas account ID where courses will be created
            source_course_id: Source course ID for content copying
            output_file: Optional output file for logging results
            
        Returns:
            Dictionary with operation results
        """
        try:
            # Validate inputs
            validate_file_path(excel_file, "excel")
            
            # Load Excel data
            df = load_excel_data(excel_file)
            print(Fore.BLUE + f"📊 Procesando {len(df)} cursos desde {excel_file}")
            
            # Remove duplicates
            df_unique = df.drop_duplicates(subset=['NOMBRE_CURSO'])
            print(Fore.CYAN + f"📋 {len(df_unique)} cursos únicos encontrados")
            
            results = {
                'total_processed': len(df_unique),
                'successful_creations': 0,
                'successful_migrations': 0,
                'failed_creations': 0,
                'failed_migrations': 0,
                'created_courses': [],
                'errors': []
            }
            
            # Process each course
            for index, row in df_unique.iterrows():
                try:
                    print_progress(index + 1, len(df_unique), "Creando cursos")
                    
                    # Extract course data
                    course_name = row.get('NOMBRE_CURSO', '')
                    sis_course_id = row.get('ID SIS', '')
                    
                    if not course_name:
                        results['errors'].append(f"Fila {index + 1}: Nombre de curso vacío")
                        continue
                    
                    # Create course with exact payload structure from original script
                    course = self.course_manager.create_course(
                        name=course_name,
                        course_code=course_name,
                        account_id=account_id,
                        sis_course_id=sis_course_id[:25] if sis_course_id else None,
                        term_id=1228,
                        offer="true"  # Use string "true" instead of boolean True
                    )
                    
                    if course:
                        results['successful_creations'] += 1
                        results['created_courses'].append({
                            'name': course.name,
                            'id': course.id,
                            'sis_course_id': course.sis_course_id
                        })
                        
                        print(Fore.GREEN + f"✅ Curso creado: {course.name} (ID: {course.id})")
                        
                        # Copy content from source course
                        migration_success = self.course_manager.copy_course(source_course_id, course.id)
                        
                        if migration_success:
                            results['successful_migrations'] += 1
                            print(Fore.GREEN + f"📋 Migración iniciada para el curso {course.name}")
                        else:
                            results['failed_migrations'] += 1
                            results['errors'].append(f"Curso {course.name}: Error al iniciar migración de contenido")
                            print(Fore.RED + f"❌ Error al iniciar migración de contenido para el curso {course.name}")
                    else:
                        results['failed_creations'] += 1
                        results['errors'].append(f"Curso {course_name}: Error al crear")
                        print(Fore.RED + f"❌ Error al crear curso: {course_name}")
                        
                except Exception as e:
                    results['failed_creations'] += 1
                    results['errors'].append(f"Fila {index + 1}: {str(e)}")
                    print(Fore.RED + f"❌ Error en fila {index + 1}: {e}")
                    continue
            
            # Save results to file
            if output_file or results['created_courses']:
                if not output_file:
                    timestamp = generate_timestamp()
                    output_file = f"cursos_creados_{timestamp}.txt"
                
                self._save_course_results(results['created_courses'], output_file)
                print(Fore.GREEN + f"📄 Resultados guardados en: {output_file}")
            
            # Print summary
            self._print_creation_summary(results)
            
            return results
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al procesar archivo Excel: {e}")
            return {
                'total_processed': 0,
                'successful_creations': 0,
                'successful_migrations': 0,
                'failed_creations': 0,
                'failed_migrations': 0,
                'created_courses': [],
                'errors': [str(e)]
            }
    
    def _save_course_results(self, created_courses: List[Dict[str, Any]], output_file: str) -> bool:
        """
        Save course creation results to file.
        
        Args:
            created_courses: List of created course data
            output_file: Output file path
            
        Returns:
            True if successful
        """
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                for course in created_courses:
                    f.write(f"{course['name']}, {course['id']}\n")
            return True
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar resultados: {e}")
            return False
    
    def _print_creation_summary(self, results: Dict[str, Any]) -> None:
        """
        Print course creation summary.
        
        Args:
            results: Results dictionary
        """
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.GREEN + "📊 RESUMEN DE CREACIÓN DE CURSOS")
        print(Fore.CYAN + "=" * 60)
        
        print(Fore.YELLOW + f"📋 Total procesado: {results['total_processed']}")
        print(Fore.GREEN + f"✅ Cursos creados exitosamente: {results['successful_creations']}")
        print(Fore.RED + f"❌ Cursos fallidos: {results['failed_creations']}")
        print(Fore.GREEN + f"📋 Migraciones exitosas: {results['successful_migrations']}")
        print(Fore.RED + f"❌ Migraciones fallidas: {results['failed_migrations']}")
        
        if results['errors']:
            print(Fore.RED + f"\n❌ Errores encontrados ({len(results['errors'])}):")
            for error in results['errors'][:5]:  # Show first 5 errors
                print(Fore.RED + f"   - {error}")
            if len(results['errors']) > 5:
                print(Fore.RED + f"   ... y {len(results['errors']) - 5} errores más")
    
    def update_course_dates(self, course_ids: List[int], start_date: datetime, end_date: datetime) -> Dict[str, Any]:
        """
        Update course dates for multiple courses.
        
        Args:
            course_ids: List of course IDs to update
            start_date: New start date
            end_date: New end date
            
        Returns:
            Dictionary with results summary
        """
        results = {
            'successful': 0,
            'failed': 0,
            'errors': []
        }
        
        print(Fore.BLUE + f"📅 Actualizando fechas para {len(course_ids)} cursos...")
        
        for course_id in course_ids:
            try:
                course = self.course_manager.update_course(
                    course_id=course_id,
                    start_at=start_date.isoformat(),
                    end_at=end_date.isoformat()
                )
                
                if course:
                    results['successful'] += 1
                    print(Fore.GREEN + f"✅ Curso {course_id} actualizado")
                else:
                    results['failed'] += 1
                    results['errors'].append(f"Curso {course_id}: Error en API")
                    print(Fore.RED + f"❌ Error al actualizar curso {course_id}")
                    
            except Exception as e:
                results['failed'] += 1
                results['errors'].append(f"Curso {course_id}: {str(e)}")
                print(Fore.RED + f"❌ Error en curso {course_id}: {e}")
        
        print(Fore.GREEN + f"\n📊 Resumen: {results['successful']} exitosos, {results['failed']} fallidos")
        return results
    
    def get_courses_by_account(self, account_id: int, **filters) -> List[Course]:
        """
        Get courses for a specific account with optional filtering.
        
        Args:
            account_id: Canvas account ID
            **filters: Additional filters for the API request
            
        Returns:
            List of Course objects
        """
        try:
            courses = self.course_manager.get_courses(account_id=account_id, **filters)
            print(Fore.GREEN + f"📚 Encontrados {len(courses)} cursos en la cuenta {account_id}")
            return courses
        except Exception as e:
            print(Fore.RED + f"❌ Error al obtener cursos: {e}")
            return []
    
    def export_courses_to_excel(self, courses: List[Course], output_file: str) -> bool:
        """
        Export courses data to Excel file.
        
        Args:
            courses: List of Course objects
            output_file: Output Excel file path
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Convert courses to DataFrame
            data = []
            for course in courses:
                data.append({
                    'ID': course.id,
                    'Nombre': course.name,
                    'Código': course.course_code,
                    'SIS ID': course.sis_course_id,
                    'Estado': course.workflow_state,
                    'Creado': course.created_at.strftime('%Y-%m-%d %H:%M:%S') if course.created_at else '',
                    'Actualizado': course.updated_at.strftime('%Y-%m-%d %H:%M:%S') if course.updated_at else ''
                })
            
            df = pd.DataFrame(data)
            df.to_excel(output_file, index=False)
            
            print(Fore.GREEN + f"📊 {len(courses)} cursos exportados a {output_file}")
            return True
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al exportar cursos: {e}")
            return False
    
    def bulk_course_operations(self, operation: str, course_ids: List[int], **kwargs) -> Dict[str, Any]:
        """
        Perform bulk operations on courses.
        
        Args:
            operation: Operation type ('publish', 'unpublish', 'delete', 'copy')
            course_ids: List of course IDs
            **kwargs: Additional parameters for the operation
            
        Returns:
            Dictionary with results summary
        """
        results = {
            'successful': 0,
            'failed': 0,
            'errors': []
        }
        
        print(Fore.BLUE + f"🔄 Ejecutando operación '{operation}' en {len(course_ids)} cursos...")
        
        for course_id in course_ids:
            try:
                if operation == 'publish':
                    course = self.course_manager.update_course(course_id, offer=True)
                elif operation == 'unpublish':
                    course = self.course_manager.update_course(course_id, offer=False)
                elif operation == 'delete':
                    success = self.course_manager.delete_course(course_id)
                    course = None if success else False
                elif operation == 'copy' and 'source_course_id' in kwargs:
                    success = self.course_manager.copy_course(kwargs['source_course_id'], course_id)
                    course = None if success else False
                else:
                    results['failed'] += 1
                    results['errors'].append(f"Operación '{operation}' no soportada")
                    continue
                
                if course is not False:  # Success
                    results['successful'] += 1
                    print(Fore.GREEN + f"✅ Curso {course_id}: {operation} completado")
                else:
                    results['failed'] += 1
                    results['errors'].append(f"Curso {course_id}: Error en operación")
                    print(Fore.RED + f"❌ Curso {course_id}: Error en {operation}")
                    
            except Exception as e:
                results['failed'] += 1
                results['errors'].append(f"Curso {course_id}: {str(e)}")
                print(Fore.RED + f"❌ Error en curso {course_id}: {e}")
        
        print(Fore.GREEN + f"\n📊 Resumen: {results['successful']} exitosos, {results['failed']} fallidos")
        return results 