#!/usr/bin/env python3
"""
Refactored Massive Enrollment Script - Canvas LMS Automation Project
Uses the new core architecture for enrollment operations.

Original script: massive_enrollment.py
Refactored to use: models, controllers, utils
"""

import sys
import os
from typing import List, Dict, Any
from colorama import Fore, Style, init

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from utils.config import config
from utils.api_client import api_client
from controllers.enrollment_controller import EnrollmentController
from utils.validators import validate_file_path, ValidationError
from utils.helpers import generate_timestamp

# Initialize colorama
init(autoreset=True)

def main():
    """Main function for massive enrollment operations."""
    print(Fore.CYAN + "🚀 Canvas LMS - Matriculación Masiva (Versión Refactorizada)")
    print("=" * 70)
    
    # Step 1: Validate configuration
    print(Fore.BLUE + "\n1. 🔍 Validando configuración...")
    if not config.validate_config():
        print(Fore.RED + "❌ Configuración inválida. Por favor, configure ACCESS_TOKEN")
        return
    
    print(Fore.GREEN + "✅ Configuración válida")
    
    # Step 2: Test API connection
    print(Fore.BLUE + "\n2. 🔗 Probando conexión con Canvas API...")
    response = api_client.get("accounts/1", operation="Test API Connection")
    if not response:
        print(Fore.RED + "❌ Error al conectar con Canvas API")
        return
    
    print(Fore.GREEN + "✅ Conexión exitosa con Canvas API")
    
    # Step 3: Initialize controller
    print(Fore.BLUE + "\n3. 🎛️  Inicializando controlador de matriculaciones...")
    enrollment_controller = EnrollmentController()
    print(Fore.GREEN + "✅ Controlador inicializado")
    
    # Step 4: Load and validate Excel file
    print(Fore.BLUE + "\n4. 📊 Cargando archivo Excel...")
    
    # Define Excel file path
    base_path = os.path.dirname(os.path.abspath(__file__))
    excel_file = os.path.join(base_path, 'matriculaciones.xlsx')
    
    # Check if file exists in current directory, if not, try parent directory
    if not os.path.exists(excel_file):
        parent_dir = os.path.dirname(os.path.dirname(base_path))
        excel_file = os.path.join(parent_dir, '99_others', 'matriculaciones.xlsx')
    
    try:
        # Validate file exists
        validate_file_path(excel_file, "excel")
        print(Fore.GREEN + f"✅ Archivo Excel encontrado: {excel_file}")
        
    except ValidationError as e:
        print(Fore.RED + f"❌ Error de validación: {e}")
        print(Fore.YELLOW + "💡 Asegúrate de que el archivo 'matriculaciones.xlsx' esté en el directorio correcto")
        return
    except Exception as e:
        print(Fore.RED + f"❌ Error al validar archivo: {e}")
        return
    
    # Step 5: Process massive enrollment
    print(Fore.BLUE + "\n5. 📥 Procesando matriculaciones masivas...")
    
    # Show what the script will do
    print(Fore.YELLOW + "💡 El script procesará:")
    print("   📥 Matriculaciones (Matriculación = 1)")
    print("   📤 Desmatriculaciones (Matriculación = 0)")
    print("   🔄 Reintentos automáticos en caso de error")
    print("   📊 Reporte detallado de resultados")
    
    try:
        # Generate output file name
        timestamp = generate_timestamp()
        output_file = f"matriculaciones_resultados_{timestamp}.txt"
        
        # Process massive enrollment
        results = enrollment_controller.process_massive_enrollment(
            excel_file=excel_file,
            output_file=output_file,
            max_retries=3
        )
        
        if not results:
            print(Fore.RED + "❌ No se obtuvieron resultados del proceso")
            return
        
        # Step 6: Show detailed results
        print(Fore.BLUE + "\n6. 📈 Resultados detallados...")
        
        # Show successful operations
        if results['successful_enrollments'] > 0:
            print(Fore.GREEN + f"\n📥 Matriculaciones exitosas: {results['successful_enrollments']}")
        
        if results['successful_unenrollments'] > 0:
            print(Fore.GREEN + f"📤 Desmatriculaciones exitosas: {results['successful_unenrollments']}")
        
        # Show failed operations
        if results['failed_enrollments'] > 0:
            print(Fore.RED + f"❌ Matriculaciones fallidas: {results['failed_enrollments']}")
        
        if results['failed_unenrollments'] > 0:
            print(Fore.RED + f"❌ Desmatriculaciones fallidas: {results['failed_unenrollments']}")
        
        # Show error summary if any
        if results['errors']:
            print(Fore.RED + f"\n❌ Errores encontrados ({len(results['errors'])}):")
            for i, error in enumerate(results['errors'][:5], 1):  # Show first 5
                print(Fore.RED + f"   {i}. {error}")
            
            if len(results['errors']) > 5:
                print(Fore.RED + f"   ... y {len(results['errors']) - 5} errores más")
        
        # Step 7: Summary
        print(Fore.CYAN + "\n" + "=" * 70)
        print(Fore.GREEN + "🎉 Proceso de matriculación masiva completado!")
        print(Fore.CYAN + "=" * 70)
        
        print(Fore.YELLOW + "\n📋 Resumen de operaciones:")
        print("   ✅ Configuración validada")
        print("   ✅ Conexión API establecida")
        print("   ✅ Archivo Excel cargado y validado")
        print("   ✅ Matriculaciones procesadas")
        print("   ✅ Resultados exportados a archivo")
        
        print(Fore.BLUE + f"\n📁 Archivos generados:")
        print(f"   📄 {output_file}")
        
        print(Fore.GREEN + "\n🚀 Script refactorizado usando la nueva arquitectura:")
        print("   ✅ Modelos tipados (Enrollment)")
        print("   ✅ Controlador con lógica de negocio")
        print("   ✅ Validación de entrada robusta")
        print("   ✅ Manejo de errores estructurado")
        print("   ✅ Logging estructurado")
        print("   ✅ Progreso visual")
        print("   ✅ Reintentos automáticos")
        print("   ✅ Resumen detallado de operaciones")
        print("   ✅ Desmatriculación mejorada con logging detallado")
        
        print(Fore.YELLOW + "\n💡 Notas importantes:")
        print("   📋 Verifica manualmente en Canvas que las matriculaciones se hayan realizado")
        print("   📋 Revisa el archivo de resultados para detalles completos")
        print("   📋 Los errores se registran para análisis posterior")
        print("   📋 Se aplican reintentos automáticos para operaciones fallidas")
        print("   📋 Las desmatriculaciones ahora tienen logging detallado para mejor debugging")
        
    except Exception as e:
        print(Fore.RED + f"❌ Error durante el proceso: {e}")
        print(Fore.YELLOW + "💡 Si el error persiste, ejecuta el script de test para verificar la configuración:")
        print(Fore.CYAN + "   python scripts/01_massive_enrollment/test_unenrollment.py")
        return


def show_help():
    """Show help information."""
    help_text = """
📖 AYUDA - Matriculación Masiva Refactorizada

Este script procesa matriculaciones y desmatriculaciones masivas en Canvas LMS desde un archivo Excel.

FUNCIONALIDADES:
- Lee datos de matriculación desde archivo Excel
- Procesa matriculaciones y desmatriculaciones masivas
- Valida datos de entrada
- Aplica reintentos automáticos
- Genera reporte detallado de operaciones
- Manejo de errores robusto
- Progreso visual del proceso
- Desmatriculación mejorada con logging detallado

ARCHIVOS REQUERIDOS:
- matriculaciones.xlsx (con columnas: Matriculación, role, id_user, url_course)
- Variable de entorno ACCESS_TOKEN

FORMATO DEL ARCHIVO EXCEL:
- Matriculación: 1 = matricular, 0 = desmatricular
- role: ID del rol en Canvas
- id_user: ID del usuario en Canvas
- url_course: ID del curso en Canvas

USO:
python massive_enrollment_refactored.py                    # Ejecutar script principal
python massive_enrollment_refactored.py help              # Mostrar esta ayuda
python massive_enrollment_refactored.py config            # Mostrar configuración
python massive_enrollment_refactored.py test              # Información sobre testing

TESTING:
Para probar la funcionalidad de desmatriculación:
python scripts/01_massive_enrollment/test_unenrollment.py

ARQUITECTURA:
- Usa modelos tipados (Enrollment)
- Controlador con lógica de negocio
- Validación de entrada robusta
- Manejo de errores estructurado
- Logging y progreso visual
- Reintentos automáticos
- Resumen detallado de operaciones
- Desmatriculación mejorada con debugging detallado
"""
    print(Fore.CYAN + help_text)


def show_configuration():
    """Show current configuration."""
    config_info = """
⚙️  CONFIGURACIÓN ACTUAL

Parámetros del script:
- Max retries: 3 (reintentos automáticos)
- Enrollment state: active (estado por defecto)
- Output format: TXT (archivo de resultados)

Archivo Excel esperado:
- Nombre: matriculaciones.xlsx
- Columnas requeridas: Matriculación, role, id_user, url_course
- Ubicación: Mismo directorio o ../99_others/

Variable de entorno:
- ACCESS_TOKEN: Token de Canvas LMS

Roles comunes en Canvas:
- 3: StudentEnrollment (Estudiante)
- 4: TeacherEnrollment (Profesor)
- 5: TaEnrollment (Asistente)
- 6: DesignerEnrollment (Diseñador)
- 7: ObserverEnrollment (Observador)
"""
    print(Fore.CYAN + config_info)


if __name__ == "__main__":
    try:
        # Check for command line arguments
        if len(sys.argv) > 1:
            if sys.argv[1] in ['-h', '--help', 'help']:
                show_help()
            elif sys.argv[1] in ['-c', '--config', 'config']:
                show_configuration()
            elif sys.argv[1] in ['-t', '--test', 'test']:
                print(Fore.CYAN + "🧪 Modo de prueba activado")
                print(Fore.YELLOW + "💡 Ejecutando test de desmatriculación...")
                print(Fore.CYAN + "💡 Ejecuta el script de test completo:")
                print(Fore.GREEN + "   python scripts/01_massive_enrollment/test_unenrollment.py")
                print(Fore.CYAN + "💡 O ejecuta el script principal para procesar el archivo Excel:")
                print(Fore.GREEN + "   python scripts/01_massive_enrollment/massive_enrollment_refactored.py")
            else:
                print(Fore.RED + f"❌ Argumento desconocido: {sys.argv[1]}")
                print(Fore.YELLOW + "💡 Opciones disponibles:")
                print(Fore.CYAN + "   help    - Mostrar ayuda")
                print(Fore.CYAN + "   config  - Mostrar configuración")
                print(Fore.CYAN + "   test    - Información sobre testing")
                print(Fore.CYAN + "   (sin argumentos) - Ejecutar script principal")
        else:
            main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1)
        