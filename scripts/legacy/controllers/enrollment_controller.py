"""
Enrollment controller for Canvas LMS operations.
Implements business logic for enrollment-related operations.
"""

import pandas as pd
from typing import List, Optional, Dict, Any
from datetime import datetime
from colorama import Fore, Style
import time

from models.enrollment import Enrollment, EnrollmentManager
from utils.api_client import api_client
from utils.validators import validate_file_path, ValidationError
from utils.helpers import load_excel_data, save_data_to_excel, generate_timestamp, print_progress


class EnrollmentController:
    """Controller for enrollment-related business logic."""
    
    def __init__(self):
        """Initialize the enrollment controller."""
        self.enrollment_manager = EnrollmentManager()
    
    def process_massive_enrollment(self, excel_file: str, output_file: str = None, max_retries: int = 3) -> Dict[str, Any]:
        """
        Process massive enrollment/unenrollment from Excel file.
        
        Args:
            excel_file: Path to Excel file containing enrollment data
            output_file: Optional output file for logging results
            max_retries: Maximum number of retries for failed operations
            
        Returns:
            Dictionary with operation results
        """
        try:
            # Validate inputs
            validate_file_path(excel_file, "excel")
            
            # Load Excel data
            df = load_excel_data(excel_file)
            print(Fore.BLUE + f"📊 Procesando {len(df)} operaciones de matriculación desde {excel_file}")
            
            # Validate required columns
            required_columns = ['Matriculación', 'role', 'id_user', 'url_course']
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                raise ValidationError(f"Columnas requeridas faltantes: {missing_columns}")
            
            results = {
                'total_processed': len(df),
                'successful_enrollments': 0,
                'successful_unenrollments': 0,
                'failed_enrollments': 0,
                'failed_unenrollments': 0,
                'skipped_rows': 0,
                'errors': [],
                'processed_operations': []
            }
            
            # Process each row
            for index, row in df.iterrows():
                try:
                    print_progress(index + 1, len(df), "Procesando matriculaciones")
                    
                    # Extract and validate data
                    action = self._extract_action(row)
                    if action is None:
                        results['skipped_rows'] += 1
                        results['errors'].append(f"Fila {index + 2}: Acción inválida")
                        continue
                    
                    role_id = self._extract_role_id(row)
                    user_id = self._extract_user_id(row)
                    course_id = self._extract_course_id(row)
                    
                    if any(x is None for x in [role_id, user_id, course_id]):
                        results['skipped_rows'] += 1
                        results['errors'].append(f"Fila {index + 2}: Datos inválidos")
                        continue
                    
                    # Process enrollment/unenrollment with retry logic
                    operation_result = self._process_enrollment_operation(
                        action, course_id, user_id, role_id, max_retries
                    )
                    
                    # Record results
                    if operation_result['success']:
                        if action == 1:  # Enrollment
                            results['successful_enrollments'] += 1
                            print(Fore.GREEN + f"✅ Usuario {user_id} matriculado en curso {course_id}")
                        else:  # Unenrollment
                            results['successful_unenrollments'] += 1
                            print(Fore.GREEN + f"✅ Usuario {user_id} desmatriculado del curso {course_id}")
                    else:
                        if action == 1:  # Enrollment
                            results['failed_enrollments'] += 1
                            print(Fore.RED + f"❌ Error al matricular usuario {user_id} en curso {course_id}")
                        else:  # Unenrollment
                            results['failed_unenrollments'] += 1
                            print(Fore.RED + f"❌ Error al desmatricular usuario {user_id} del curso {course_id}")
                        
                        results['errors'].append(f"Fila {index + 2}: {operation_result['error']}")
                    
                    # Record processed operation
                    results['processed_operations'].append({
                        'row': index + 2,
                        'action': 'enrollment' if action == 1 else 'unenrollment',
                        'user_id': user_id,
                        'course_id': course_id,
                        'role_id': role_id,
                        'success': operation_result['success'],
                        'error': operation_result.get('error')
                    })
                    
                except Exception as e:
                    results['skipped_rows'] += 1
                    results['errors'].append(f"Fila {index + 2}: {str(e)}")
                    print(Fore.RED + f"❌ Error en fila {index + 2}: {e}")
                    continue
            
            # Save results to file
            if output_file or results['processed_operations']:
                if not output_file:
                    timestamp = generate_timestamp()
                    output_file = f"matriculaciones_resultados_{timestamp}.txt"
                
                self._save_enrollment_results(results, output_file)
                print(Fore.GREEN + f"📄 Resultados guardados en: {output_file}")
            
            # Print summary
            self._print_enrollment_summary(results)
            
            return results
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al procesar archivo Excel: {e}")
            return {
                'total_processed': 0,
                'successful_enrollments': 0,
                'successful_unenrollments': 0,
                'failed_enrollments': 0,
                'failed_unenrollments': 0,
                'skipped_rows': 0,
                'errors': [str(e)],
                'processed_operations': []
            }
    
    def _extract_action(self, row) -> Optional[int]:
        """Extract and validate action from row."""
        try:
            action = int(row.get('Matriculación', 0))
            if action not in [0, 1]:
                return None
            return action
        except (ValueError, TypeError):
            return None
    
    def _extract_role_id(self, row) -> Optional[int]:
        """Extract and validate role ID from row."""
        try:
            return int(row.get('role', 0))
        except (ValueError, TypeError):
            return None
    
    def _extract_user_id(self, row) -> Optional[int]:
        """Extract and validate user ID from row."""
        try:
            return int(row.get('id_user', 0))
        except (ValueError, TypeError):
            return None
    
    def _extract_course_id(self, row) -> Optional[int]:
        """Extract and validate course ID from row."""
        try:
            return int(row.get('url_course', 0))
        except (ValueError, TypeError):
            return None
    
    def _process_enrollment_operation(self, action: int, course_id: int, user_id: int, role_id: int, max_retries: int) -> Dict[str, Any]:
        """Process enrollment operation with retry logic."""
        action_name = "matriculación" if action == 1 else "desmatriculación"
        print(f"🔄 Procesando {action_name} para usuario {user_id} en curso {course_id}")
        
        for attempt in range(max_retries):
            try:
                if action == 1:  # Enrollment
                    print(f"  📥 Intentando matricular usuario {user_id} con rol {role_id}...")
                    enrollment = self.enrollment_manager.enroll_user(course_id, user_id, role_id)
                    if enrollment:
                        print(f"    ✅ Matriculación exitosa")
                        return {'success': True}
                    else:
                        print(f"    ❌ Matriculación fallida - sin respuesta de API")
                        return {'success': False, 'error': 'API returned no response'}
                else:  # Unenrollment
                    print(f"  📤 Intentando desmatricular usuario {user_id}...")
                    success = self.enrollment_manager.unenroll_user(course_id, user_id)
                    if success:
                        print(f"    ✅ Desmatriculación exitosa")
                        return {'success': True}
                    else:
                        print(f"    ❌ Desmatriculación fallida")
                        return {'success': False, 'error': 'Failed to unenroll user'}
                    
            except Exception as e:
                print(f"    ❌ Error en intento {attempt + 1}: {e}")
                if attempt == max_retries - 1:
                    return {'success': False, 'error': str(e)}
                print(f"    ⏳ Reintentando en {2 ** attempt} segundos...")
                time.sleep(2 ** attempt)  # Exponential backoff
        
        return {'success': False, 'error': 'Max retries exceeded'}
    
    def _save_enrollment_results(self, results: Dict[str, Any], output_file: str) -> bool:
        """
        Save enrollment results to file.
        
        Args:
            results: Results dictionary
            output_file: Output file path
            
        Returns:
            True if successful
        """
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write("RESULTADOS DE MATRICULACIÓN MASIVA\n")
                f.write("=" * 50 + "\n\n")
                
                f.write(f"Total procesado: {results['total_processed']}\n")
                f.write(f"Matriculaciones exitosas: {results['successful_enrollments']}\n")
                f.write(f"Desmatriculaciones exitosas: {results['successful_unenrollments']}\n")
                f.write(f"Matriculaciones fallidas: {results['failed_enrollments']}\n")
                f.write(f"Desmatriculaciones fallidas: {results['failed_unenrollments']}\n")
                f.write(f"Filas omitidas: {results['skipped_rows']}\n\n")
                
                if results['errors']:
                    f.write("ERRORES:\n")
                    f.write("-" * 20 + "\n")
                    for error in results['errors']:
                        f.write(f"- {error}\n")
                    f.write("\n")
                
                f.write("OPERACIONES PROCESADAS:\n")
                f.write("-" * 30 + "\n")
                for op in results['processed_operations']:
                    status = "✅ ÉXITO" if op['success'] else "❌ FALLO"
                    f.write(f"Fila {op['row']}: {op['action'].upper()} - Usuario {op['user_id']} en Curso {op['course_id']} - {status}\n")
                    if not op['success'] and op.get('error'):
                        f.write(f"  Error: {op['error']}\n")
            
            return True
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar resultados: {e}")
            return False
    
    def _print_enrollment_summary(self, results: Dict[str, Any]) -> None:
        """
        Print enrollment summary.
        
        Args:
            results: Results dictionary
        """
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.GREEN + "📊 RESUMEN DE MATRICULACIÓN MASIVA")
        print(Fore.CYAN + "=" * 60)
        
        print(Fore.YELLOW + f"📋 Total procesado: {results['total_processed']}")
        print(Fore.GREEN + f"✅ Matriculaciones exitosas: {results['successful_enrollments']}")
        print(Fore.GREEN + f"✅ Desmatriculaciones exitosas: {results['successful_unenrollments']}")
        print(Fore.RED + f"❌ Matriculaciones fallidas: {results['failed_enrollments']}")
        print(Fore.RED + f"❌ Desmatriculaciones fallidas: {results['failed_unenrollments']}")
        print(Fore.YELLOW + f"⚠️  Filas omitidas: {results['skipped_rows']}")
        
        if results['errors']:
            print(Fore.RED + f"\n❌ Errores encontrados ({len(results['errors'])}):")
            for error in results['errors'][:5]:  # Show first 5 errors
                print(Fore.RED + f"   - {error}")
            if len(results['errors']) > 5:
                print(Fore.RED + f"   ... y {len(results['errors']) - 5} errores más")
    
    def get_course_enrollments(self, course_id: int, **filters) -> List[Enrollment]:
        """
        Get enrollments for a specific course.
        
        Args:
            course_id: Canvas course ID
            **filters: Additional filters for the API request
            
        Returns:
            List of Enrollment objects
        """
        try:
            enrollments = self.enrollment_manager.get_enrollments(course_id, **filters)
            print(Fore.GREEN + f"📚 Encontrados {len(enrollments)} matriculados en el curso {course_id}")
            return enrollments
        except Exception as e:
            print(Fore.RED + f"❌ Error al obtener matriculados: {e}")
            return []
    
    def export_enrollments_to_excel(self, enrollments: List[Enrollment], output_file: str) -> bool:
        """
        Export enrollments data to Excel file.
        
        Args:
            enrollments: List of Enrollment objects
            output_file: Output Excel file path
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Convert enrollments to DataFrame
            data = []
            for enrollment in enrollments:
                data.append({
                    'ID': enrollment.id,
                    'Usuario ID': enrollment.user_id,
                    'Curso ID': enrollment.course_id,
                    'Estado': enrollment.enrollment_state,
                    'Rol ID': enrollment.role_id,
                    'Rol': enrollment.role,
                    'Tipo': enrollment.type,
                    'Creado': enrollment.created_at.strftime('%Y-%m-%d %H:%M:%S') if enrollment.created_at else '',
                    'Actualizado': enrollment.updated_at.strftime('%Y-%m-%d %H:%M:%S') if enrollment.updated_at else ''
                })
            
            df = pd.DataFrame(data)
            df.to_excel(output_file, index=False)
            
            print(Fore.GREEN + f"📊 {len(enrollments)} matriculados exportados a {output_file}")
            return True
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al exportar matriculados: {e}")
            return False 