"""
Discussion controller for Canvas LMS operations.
Implements business logic for discussion/forum-related operations.
"""

import pandas as pd
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
from colorama import Fore, Style

from models.discussion import Discussion, DiscussionManager, GroupCategory, GroupCategoryManager
from models.assignment import Assignment, AssignmentManager
from utils.validators import validate_file_path, ValidationError
from utils.helpers import load_excel_data, save_data_to_csv, generate_timestamp, print_progress


class DiscussionController:
    """Controller for discussion-related business logic."""
    
    def __init__(self):
        """Initialize the discussion controller."""
        self.discussion_manager = DiscussionManager()
        self.group_category_manager = GroupCategoryManager()
        self.assignment_manager = AssignmentManager()
    
    def analyze_discussions_from_excel(self, excel_file: str, sheet_name: str = 'Foros') -> List[Dict[str, Any]]:
        """
        Analyze discussions from Excel file data.
        
        Args:
            excel_file: Path to Excel file containing course data
            sheet_name: Name of the sheet to read
            
        Returns:
            List of discussion analysis results
        """
        try:
            # Validate and load Excel file
            validate_file_path(excel_file, "excel")
            df_cursos = load_excel_data(excel_file, sheet_name)
            
            # Clean and validate data
            df_cursos = df_cursos.dropna(subset=['canvas_course_id'])
            course_ids = df_cursos['canvas_course_id'].astype(int).tolist()
            
            print(Fore.BLUE + f"📊 Analizando {len(course_ids)} cursos desde {excel_file}")
            
            resultados = []
            
            for i, course_id in enumerate(course_ids):
                try:
                    print_progress(i + 1, len(course_ids), "Analizando cursos")
                    
                    # Get course name
                    course_name = df_cursos[df_cursos['canvas_course_id'] == course_id]['course_name'].values[0]
                    
                    # Get group categories
                    group_categories = self.group_category_manager.get_group_categories(course_id)
                    group_categories_dict = {cat.id: cat.name for cat in group_categories}
                    
                    # Get discussions
                    discussions = self.discussion_manager.get_discussions(course_id, per_page=100)
                    
                    if discussions:
                        for discussion in discussions:
                            # Get assignment details if discussion has an assignment
                            assignment_details = {}
                            if discussion.assignment_id:
                                assignment = self.assignment_manager.get_assignment(course_id, discussion.assignment_id)
                                if assignment:
                                    assignment_details = {
                                        'points_possible': assignment.points_possible,
                                        'unlock_at': assignment.unlock_at,
                                        'due_at': assignment.due_at,
                                        'lock_at': assignment.lock_at
                                    }
                            
                            # Determine status
                            estado = ''
                            group_name = ''
                            if discussion.group_category_id:
                                group_name = group_categories_dict.get(discussion.group_category_id, 'Desconocido')
                                estado = 'Correcto' if group_name == "SUBGRUPOS" else 'Asociado a otro grupo'
                            else:
                                estado = 'No es grupal'
                            
                            # Add to results
                            resultados.append({
                                'course_id': course_id,
                                'course_name': course_name,
                                'discussion_title': discussion.title,
                                'group_category_id': discussion.group_category_id,
                                'group_category_name': group_name,
                                'estado_configuracion': estado,
                                'assignment_id': discussion.assignment_id,
                                'points_possible': assignment_details.get('points_possible'),
                                'pinned': discussion.pinned,
                                'graded': discussion.is_graded,
                                'fecha_inicio': assignment_details.get('unlock_at') or discussion.delayed_post_at,
                                'fecha_fin': assignment_details.get('lock_at') or discussion.lock_at,
                                'published': discussion.published
                            })
                        
                        print(Fore.GREEN + f"✅ Configuración leída de: {course_id} - {course_name}")
                    else:
                        print(Fore.YELLOW + f"⚠️  No se encontraron foros en el curso {course_id} - {course_name}")
                        
                except Exception as e:
                    print(Fore.RED + f"❌ Error al analizar curso {course_id}: {e}")
                    resultados.append({
                        'course_id': course_id,
                        'course_name': course_name if 'course_name' in locals() else 'Desconocido',
                        'discussion_title': None,
                        'group_category_id': None,
                        'group_category_name': None,
                        'estado_configuracion': 'Error',
                        'assignment_id': None,
                        'points_possible': None,
                        'pinned': None,
                        'graded': None,
                        'fecha_inicio': None,
                        'fecha_fin': None,
                        'published': None
                    })
            
            print(Fore.GREEN + f"\n🎉 Análisis completado. {len(resultados)} foros analizados.")
            return resultados
            
        except Exception as e:
            print(Fore.RED + f"❌ Error al procesar archivo Excel: {e}")
            return []
    
    def filter_discussions_by_titles(self, results: List[Dict[str, Any]], desired_titles: List[str]) -> List[Dict[str, Any]]:
        """
        Filter discussion results by specific titles.
        
        Args:
            results: List of discussion analysis results
            desired_titles: List of discussion titles to filter by
            
        Returns:
            Filtered list of results
        """
        if not desired_titles:
            return results
        
        filtered_results = []
        for result in results:
            if result['discussion_title'] in desired_titles:
                filtered_results.append(result)
        
        print(Fore.CYAN + f"📋 Filtrados {len(filtered_results)} foros de {len(results)} totales")
        return filtered_results
    
    def export_discussion_analysis(self, results: List[Dict[str, Any]], output_file: str = None) -> bool:
        """
        Export discussion analysis results to CSV.
        
        Args:
            results: List of discussion analysis results
            output_file: Output file path (optional)
            
        Returns:
            True if successful
        """
        try:
            if not output_file:
                timestamp = generate_timestamp()
                output_file = f"reporte_configuracion_foros_{timestamp}.csv"
            
            df_resultados = pd.DataFrame(results)
            success = save_data_to_csv(df_resultados, output_file, encoding='utf-8-sig')
            
            if success:
                print(Fore.GREEN + f"📊 Resultados guardados en '{output_file}'")
                return True
            else:
                print(Fore.RED + "❌ Error al guardar resultados")
                return False
                
        except Exception as e:
            print(Fore.RED + f"❌ Error al exportar resultados: {e}")
            return False
    
    def bulk_pin_discussions(self, results: List[Dict[str, Any]], confirm: bool = False) -> Dict[str, Any]:
        """
        Pin discussions in bulk.
        
        Args:
            results: List of discussion analysis results
            confirm: Whether to skip confirmation prompt
            
        Returns:
            Dictionary with operation results
        """
        results_summary = {
            'successful': 0,
            'failed': 0,
            'errors': []
        }
        
        # Filter discussions that are not already pinned
        unpinned_discussions = [r for r in results if not r['pinned']]
        
        if not unpinned_discussions:
            print(Fore.YELLOW + "⚠️  Todos los foros ya están fijados")
            return results_summary
        
        if not confirm:
            response = input(Fore.MAGENTA + f"\n¿Deseas fijar {len(unpinned_discussions)} foros? (sí/no): ").strip().lower()
            if response not in ['sí', 'si', 's']:
                print(Fore.CYAN + "🚫 Operación cancelada")
                return results_summary
        
        print(Fore.BLUE + f"📌 Fijando {len(unpinned_discussions)} foros...")
        
        for i, result in enumerate(unpinned_discussions):
            try:
                print_progress(i + 1, len(unpinned_discussions), "Fijando foros")
                
                course_id = result['course_id']
                title = result['discussion_title']
                
                # Find discussion by title
                discussions = self.discussion_manager.get_discussions(course_id, per_page=100)
                target_discussion = None
                
                for discussion in discussions:
                    if discussion.title == title:
                        target_discussion = discussion
                        break
                
                if target_discussion:
                    success = self.discussion_manager.pin_discussion(course_id, target_discussion.id)
                    if success:
                        results_summary['successful'] += 1
                        print(Fore.GREEN + f"✅ Foro fijado: {title}")
                    else:
                        results_summary['failed'] += 1
                        results_summary['errors'].append(f"Foro {title}: Error al fijar")
                        print(Fore.RED + f"❌ Error al fijar foro: {title}")
                else:
                    results_summary['failed'] += 1
                    results_summary['errors'].append(f"Foro {title}: No encontrado")
                    print(Fore.RED + f"❌ Foro no encontrado: {title}")
                    
            except Exception as e:
                results_summary['failed'] += 1
                results_summary['errors'].append(f"Foro {result.get('discussion_title', 'Desconocido')}: {str(e)}")
                print(Fore.RED + f"❌ Error en foro {result.get('discussion_title', 'Desconocido')}: {e}")
        
        print(Fore.GREEN + f"\n📊 Resumen: {results_summary['successful']} exitosos, {results_summary['failed']} fallidos")
        return results_summary
    
    def bulk_assign_to_subgroups(self, results: List[Dict[str, Any]], confirm: bool = False) -> Dict[str, Any]:
        """
        Assign discussions to SUBGRUPOS group category in bulk.
        
        Args:
            results: List of discussion analysis results
            confirm: Whether to skip confirmation prompt
            
        Returns:
            Dictionary with operation results
        """
        results_summary = {
            'successful': 0,
            'failed': 0,
            'errors': []
        }
        
        if not confirm:
            response = input(Fore.MAGENTA + f"\n¿Deseas asociar {len(results)} foros al grupo 'SUBGRUPOS'? (sí/no): ").strip().lower()
            if response not in ['sí', 'si', 's']:
                print(Fore.CYAN + "🚫 Operación cancelada")
                return results_summary
        
        print(Fore.BLUE + f"👥 Asociando {len(results)} foros al grupo SUBGRUPOS...")
        
        for i, result in enumerate(results):
            try:
                print_progress(i + 1, len(results), "Asociando grupos")
                
                course_id = result['course_id']
                title = result['discussion_title']
                
                # Find SUBGRUPOS group category
                subgrupos_category = self.group_category_manager.find_group_category_by_name(course_id, "SUBGRUPOS")
                
                if not subgrupos_category:
                    results_summary['failed'] += 1
                    results_summary['errors'].append(f"Curso {course_id}: No se encontró grupo 'SUBGRUPOS'")
                    print(Fore.RED + f"❌ No se encontró grupo 'SUBGRUPOS' en el curso {course_id}")
                    continue
                
                # Find discussion by title
                discussions = self.discussion_manager.get_discussions(course_id, per_page=100)
                target_discussion = None
                
                for discussion in discussions:
                    if discussion.title == title:
                        target_discussion = discussion
                        break
                
                if target_discussion:
                    success = self.discussion_manager.assign_to_group(course_id, target_discussion.id, subgrupos_category.id)
                    if success:
                        results_summary['successful'] += 1
                        print(Fore.GREEN + f"✅ Foro asociado: {title}")
                    else:
                        results_summary['failed'] += 1
                        results_summary['errors'].append(f"Foro {title}: Error al asociar")
                        print(Fore.RED + f"❌ Error al asociar foro: {title}")
                else:
                    results_summary['failed'] += 1
                    results_summary['errors'].append(f"Foro {title}: No encontrado")
                    print(Fore.RED + f"❌ Foro no encontrado: {title}")
                    
            except Exception as e:
                results_summary['failed'] += 1
                results_summary['errors'].append(f"Foro {result.get('discussion_title', 'Desconocido')}: {str(e)}")
                print(Fore.RED + f"❌ Error en foro {result.get('discussion_title', 'Desconocido')}: {e}")
        
        print(Fore.GREEN + f"\n📊 Resumen: {results_summary['successful']} exitosos, {results_summary['failed']} fallidos")
        return results_summary
    
    def get_discussion_statistics(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Get statistics from discussion analysis results.
        
        Args:
            results: List of discussion analysis results
            
        Returns:
            Dictionary with statistics
        """
        if not results:
            return {}
        
        total_discussions = len(results)
        pinned_count = sum(1 for r in results if r['pinned'])
        graded_count = sum(1 for r in results if r['graded'])
        published_count = sum(1 for r in results if r['published'])
        
        # Group category statistics
        group_stats = {}
        for result in results:
            group_name = result['group_category_name'] or 'Sin grupo'
            group_stats[group_name] = group_stats.get(group_name, 0) + 1
        
        # Status statistics
        status_stats = {}
        for result in results:
            status = result['estado_configuracion']
            status_stats[status] = status_stats.get(status, 0) + 1
        
        return {
            'total_discussions': total_discussions,
            'pinned_count': pinned_count,
            'graded_count': graded_count,
            'published_count': published_count,
            'group_statistics': group_stats,
            'status_statistics': status_stats
        } 