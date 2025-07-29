#!/usr/bin/env python3
"""
Example script demonstrating the new core architecture.
This script shows how to use the models, controllers, and utilities together.
"""

import sys
import os
from datetime import datetime
from colorama import Fore, Style, init

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.config import config
from utils.api_client import api_client
from controllers.course_controller import CourseController
from models.course import CourseManager
from utils.validators import validate_file_path, ValidationError
from utils.helpers import load_excel_data, save_data_to_excel, generate_timestamp

# Initialize colorama
init(autoreset=True)


def main():
    """Main example function demonstrating the architecture."""
    print(Fore.CYAN + "🚀 Canvas LMS Automation - Architecture Example")
    print("=" * 60)
    
    # Step 1: Validate configuration
    print(Fore.BLUE + "\n1. 🔍 Validando configuración...")
    if not config.validate_config():
        print(Fore.RED + "❌ Configuración inválida. Saliendo...")
        return
    
    print(Fore.GREEN + "✅ Configuración válida")
    
    # Step 2: Test API connection
    print(Fore.BLUE + "\n2. 🔗 Probando conexión con Canvas API...")
    response = api_client.get("accounts/1", operation="Test API Connection")
    if response:
        print(Fore.GREEN + "✅ Conexión exitosa con Canvas API")
    else:
        print(Fore.RED + "❌ Error al conectar con Canvas API")
        return
    
    # Step 3: Initialize controllers
    print(Fore.BLUE + "\n3. 🎛️  Inicializando controladores...")
    course_controller = CourseController()
    course_manager = CourseManager()
    print(Fore.GREEN + "✅ Controladores inicializados")
    
    # Step 4: Example operations
    print(Fore.BLUE + "\n4. 📚 Ejemplos de operaciones...")
    
    # Example 1: Get courses from account
    print(Fore.YELLOW + "\n   📖 Obteniendo cursos de la cuenta...")
    try:
        courses = course_controller.get_courses_by_account(account_id=1, per_page=5)
        if courses:
            print(Fore.GREEN + f"   ✅ Encontrados {len(courses)} cursos")
            for course in courses[:3]:  # Show first 3
                print(f"      - {course.name} (ID: {course.id})")
        else:
            print(Fore.YELLOW + "   ⚠️  No se encontraron cursos")
    except Exception as e:
        print(Fore.RED + f"   ❌ Error: {e}")
    
    # Example 2: Export courses to Excel
    print(Fore.YELLOW + "\n   📊 Exportando cursos a Excel...")
    try:
        if courses:
            timestamp = generate_timestamp()
            output_file = f"courses_export_{timestamp}.xlsx"
            success = course_controller.export_courses_to_excel(courses, output_file)
            if success:
                print(Fore.GREEN + f"   ✅ Cursos exportados a {output_file}")
            else:
                print(Fore.RED + "   ❌ Error al exportar cursos")
    except Exception as e:
        print(Fore.RED + f"   ❌ Error: {e}")
    
    # Example 3: Create course (if you have proper permissions)
    print(Fore.YELLOW + "\n   🎓 Ejemplo de creación de curso...")
    try:
        # This is just an example - you might not have permissions to create courses
        test_course_data = {
            'name': 'Curso de Prueba - Arquitectura',
            'course_code': 'TEST001',
            'account_id': 1,
            'sis_course_id': f'TEST_{generate_timestamp()}',
            'term_id': 1138
        }
        
        print(Fore.CYAN + f"   📝 Datos del curso: {test_course_data['name']}")
        print(Fore.CYAN + f"   🔑 Código: {test_course_data['course_code']}")
        
        # Note: This might fail if you don't have course creation permissions
        # Uncomment the following lines if you want to test course creation
        """
        course = course_manager.create_course(**test_course_data)
        if course:
            print(Fore.GREEN + f"   ✅ Curso creado: {course.name} (ID: {course.id})")
        else:
            print(Fore.RED + "   ❌ Error al crear curso (posible falta de permisos)")
        """
        print(Fore.YELLOW + "   ⚠️  Creación de curso omitida (requiere permisos)")
        
    except Exception as e:
        print(Fore.RED + f"   ❌ Error: {e}")
    
    # Example 4: Bulk operations
    print(Fore.YELLOW + "\n   🔄 Ejemplo de operaciones masivas...")
    try:
        # Get some course IDs for demonstration
        if courses:
            course_ids = [course.id for course in courses[:3]]
            print(Fore.CYAN + f"   📋 IDs de cursos para operaciones: {course_ids}")
            
            # Example bulk operation (publish courses)
            results = course_controller.bulk_course_operations('publish', course_ids)
            print(Fore.GREEN + f"   ✅ Operación masiva completada: {results['successful']} exitosos")
        else:
            print(Fore.YELLOW + "   ⚠️  No hay cursos para operaciones masivas")
    except Exception as e:
        print(Fore.RED + f"   ❌ Error: {e}")
    
    # Example 5: File validation
    print(Fore.YELLOW + "\n   📁 Ejemplo de validación de archivos...")
    try:
        # Test with a non-existent file
        test_file = "non_existent_file.xlsx"
        try:
            validate_file_path(test_file, "excel")
            print(Fore.GREEN + f"   ✅ Archivo válido: {test_file}")
        except ValidationError as e:
            print(Fore.RED + f"   ❌ Error de validación: {e}")
        
        # Test with current script file
        current_script = __file__
        try:
            validate_file_path(current_script, "file")
            print(Fore.GREEN + f"   ✅ Archivo válido: {current_script}")
        except ValidationError as e:
            print(Fore.RED + f"   ❌ Error de validación: {e}")
            
    except Exception as e:
        print(Fore.RED + f"   ❌ Error: {e}")
    
    # Summary
    print(Fore.CYAN + "\n" + "=" * 60)
    print(Fore.GREEN + "🎉 Ejemplo de arquitectura completado exitosamente!")
    print(Fore.CYAN + "=" * 60)
    
    print(Fore.YELLOW + "\n📋 Resumen de características demostradas:")
    print("   ✅ Configuración centralizada")
    print("   ✅ Cliente API con manejo de errores")
    print("   ✅ Modelos de datos tipados")
    print("   ✅ Controladores con lógica de negocio")
    print("   ✅ Validación de entrada")
    print("   ✅ Utilidades de archivos")
    print("   ✅ Logging estructurado")
    print("   ✅ Manejo de errores robusto")
    
    print(Fore.BLUE + "\n🚀 Próximos pasos:")
    print("   1. Refactorizar scripts existentes para usar esta arquitectura")
    print("   2. Implementar más controladores (usuarios, actividades)")
    print("   3. Agregar pruebas unitarias")
    print("   4. Crear documentación completa")
    print("   5. Implementar interfaz de línea de comandos")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 