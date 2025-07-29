#!/usr/bin/env python3
"""
Refactored Course Creation Script - Canvas LMS Automation Project
Uses the new core architecture for course creation and content migration.

Original script: 10 - CrearCursosBase.py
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
from controllers.course_controller import CourseController
from utils.validators import validate_file_path, ValidationError
from utils.helpers import generate_timestamp

# Initialize colorama
init(autoreset=True)


def main():
    """Main function for course creation and content migration."""
    print(Fore.CYAN + "🚀 Canvas LMS - Creación de Cursos Base (Versión Refactorizada)")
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
    print(Fore.BLUE + "\n3. 🎛️  Inicializando controlador de cursos...")
    course_controller = CourseController()
    print(Fore.GREEN + "✅ Controlador inicializado")
    
    # Step 4: Configuration
    print(Fore.BLUE + "\n4. ⚙️  Configuración de parámetros...")
    
    # Define parameters (can be made configurable)
    account_id = 208
    source_course_id = 65022
    
    print(Fore.CYAN + f"   📊 Account ID: {account_id}")
    print(Fore.CYAN + f"   📋 Source Course ID: {source_course_id}")
    
    # Step 5: Load and validate Excel file
    print(Fore.BLUE + "\n5. 📊 Cargando archivo Excel...")
    
    # Define Excel file path
    base_path = os.path.dirname(os.path.abspath(__file__))
    excel_file = os.path.join(base_path, 'GruposPorFranja.xlsx')
    
    # Check if file exists in current directory, if not, try parent directory
    if not os.path.exists(excel_file):
        parent_dir = os.path.dirname(os.path.dirname(base_path))
        excel_file = os.path.join(parent_dir, '99_others', 'GruposPorFranja.xlsx')
    
    try:
        # Validate file exists
        validate_file_path(excel_file, "excel")
        print(Fore.GREEN + f"✅ Archivo Excel encontrado: {excel_file}")
        
    except ValidationError as e:
        print(Fore.RED + f"❌ Error de validación: {e}")
        print(Fore.YELLOW + "💡 Asegúrate de que el archivo 'GruposPorFranja.xlsx' esté en el directorio correcto")
        return
    except Exception as e:
        print(Fore.RED + f"❌ Error al validar archivo: {e}")
        return
    
    # Step 6: Create courses with content migration
    print(Fore.BLUE + "\n6. 🎓 Creando cursos con migración de contenido...")
    
    try:
        # Generate output file name
        timestamp = generate_timestamp()
        output_file = f"cursos_creados_{timestamp}.txt"
        
        # Create courses with content migration
        results = course_controller.create_courses_with_content_migration(
            excel_file=excel_file,
            account_id=account_id,
            source_course_id=source_course_id,
            output_file=output_file
        )
        
        if not results:
            print(Fore.RED + "❌ No se obtuvieron resultados del proceso")
            return
        
        # Step 7: Show detailed results
        print(Fore.BLUE + "\n7. 📈 Resultados detallados...")
        
        if results['created_courses']:
            print(Fore.GREEN + f"\n📋 Cursos creados exitosamente ({len(results['created_courses'])}):")
            for i, course in enumerate(results['created_courses'][:10], 1):  # Show first 10
                print(Fore.GREEN + f"   {i}. {course['name']} (ID: {course['id']})")
            
            if len(results['created_courses']) > 10:
                print(Fore.YELLOW + f"   ... y {len(results['created_courses']) - 10} cursos más")
        
        # Show error summary if any
        if results['errors']:
            print(Fore.RED + f"\n❌ Errores encontrados ({len(results['errors'])}):")
            for i, error in enumerate(results['errors'][:5], 1):  # Show first 5
                print(Fore.RED + f"   {i}. {error}")
            
            if len(results['errors']) > 5:
                print(Fore.RED + f"   ... y {len(results['errors']) - 5} errores más")
        
        # Step 8: Summary
        print(Fore.CYAN + "\n" + "=" * 70)
        print(Fore.GREEN + "🎉 Proceso de creación de cursos completado!")
        print(Fore.CYAN + "=" * 70)
        
        print(Fore.YELLOW + "\n📋 Resumen de operaciones:")
        print("   ✅ Configuración validada")
        print("   ✅ Conexión API establecida")
        print("   ✅ Archivo Excel cargado y validado")
        print("   ✅ Cursos creados desde Excel")
        print("   ✅ Contenido migrado desde curso fuente")
        print("   ✅ Resultados exportados a archivo")
        
        print(Fore.BLUE + f"\n📁 Archivos generados:")
        print(f"   📄 {output_file}")
        
        print(Fore.GREEN + "\n🚀 Script refactorizado usando la nueva arquitectura:")
        print("   ✅ Modelos tipados (Course)")
        print("   ✅ Controlador con lógica de negocio")
        print("   ✅ Validación de entrada")
        print("   ✅ Manejo de errores robusto")
        print("   ✅ Logging estructurado")
        print("   ✅ Progreso visual")
        print("   ✅ Migración de contenido automática")
        
        print(Fore.YELLOW + "\n💡 Notas importantes:")
        print("   📋 La migración de contenido puede tomar varios minutos")
        print("   📋 Verifica manualmente en Canvas que el contenido se haya copiado")
        print("   📋 Los cursos creados están disponibles para uso inmediato")
        print("   📋 Revisa el archivo de resultados para detalles completos")
        
    except Exception as e:
        print(Fore.RED + f"❌ Error durante el proceso: {e}")
        return


def show_help():
    """Show help information."""
    help_text = """
📖 AYUDA - Creación de Cursos Base Refactorizado

Este script crea cursos en Canvas LMS desde un archivo Excel y copia contenido desde un curso fuente.

FUNCIONALIDADES:
- Lee datos de cursos desde archivo Excel
- Crea cursos en Canvas con parámetros específicos
- Copia contenido desde un curso fuente
- Genera reporte de cursos creados
- Manejo de errores robusto
- Progreso visual del proceso

ARCHIVOS REQUERIDOS:
- GruposPorFranja.xlsx (con columnas NOMBRE_CURSO, ID SIS)
- Variable de entorno ACCESS_TOKEN

PARÁMETROS CONFIGURABLES:
- Account ID: 208 (cuenta donde se crean los cursos)
- Source Course ID: 65022 (curso fuente para copiar contenido)
- Term ID: 1138 (período académico)

USO:
python 10_CrearCursosBase_refactored.py

ARQUITECTURA:
- Usa modelos tipados (Course)
- Controlador con lógica de negocio
- Validación de entrada robusta
- Manejo de errores estructurado
- Logging y progreso visual
- Migración de contenido automática
"""
    print(Fore.CYAN + help_text)


def show_configuration():
    """Show current configuration."""
    config_info = """
⚙️  CONFIGURACIÓN ACTUAL

Parámetros del script:
- Account ID: 208
- Source Course ID: 65022
- Term ID: 1138
- Offer: true
- Enroll me: false

Archivo Excel esperado:
- Nombre: GruposPorFranja.xlsx
- Columnas requeridas: NOMBRE_CURSO, ID SIS
- Ubicación: Mismo directorio o ../99_others/

Variable de entorno:
- ACCESS_TOKEN: Token de Canvas LMS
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
            else:
                print(Fore.RED + f"❌ Argumento desconocido: {sys.argv[1]}")
                print(Fore.YELLOW + "💡 Usa 'python 10_CrearCursosBase_refactored.py help' para ver la ayuda")
        else:
            main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 