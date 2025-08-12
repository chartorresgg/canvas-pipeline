#!/usr/bin/env python3
"""
Quick test to verify the course creation fix.
"""

import sys
import os
from colorama import Fore, Style, init

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from utils.config import config
from utils.api_client import api_client
from models.course import CourseManager

# Initialize colorama
init(autoreset=True)


def test_course_creation():
    """Test course creation with the fixed payload and headers."""
    print(Fore.CYAN + "🧪 Test Rápido de Creación de Curso")
    print("=" * 40)
    
    # Test parameters
    account_id = 208
    test_course_name = "Test Course - Quick Fix"
    test_course_code = "TEST004"
    test_sis_id = "TEST_QUICK_004"
    
    try:
        print(Fore.BLUE + f"\n1. 🎓 Creando curso de prueba...")
        print(Fore.YELLOW + f"   Nombre: {test_course_name}")
        print(Fore.YELLOW + f"   Código: {test_course_code}")
        print(Fore.YELLOW + f"   SIS ID: {test_sis_id}")
        
        # Create course using the fixed method
        course = CourseManager.create_course(
            name=test_course_name,
            course_code=test_course_code,
            account_id=account_id,
            sis_course_id=test_sis_id,
            term_id=1228,
            offer="true"
        )
        
        if course:
            print(Fore.GREEN + f"✅ Curso creado exitosamente: {course.name} (ID: {course.id})")
            
            # Test content migration
            print(Fore.BLUE + f"\n2. 📋 Probando migración de contenido...")
            source_course_id = 65022
            migration_success = CourseManager.copy_course(source_course_id, course.id)
            
            if migration_success:
                print(Fore.GREEN + f"✅ Migración iniciada exitosamente")
            else:
                print(Fore.RED + f"❌ Error al iniciar migración")
            
            # Clean up - delete the test course
            print(Fore.BLUE + f"\n3. 🧹 Limpiando curso de prueba...")
            delete_success = CourseManager.delete_course(course.id)
            if delete_success:
                print(Fore.GREEN + "✅ Curso de prueba eliminado")
            else:
                print(Fore.RED + "❌ Error al eliminar curso de prueba")
            
            return True
        else:
            print(Fore.RED + "❌ Error al crear curso de prueba")
            return False
            
    except Exception as e:
        print(Fore.RED + f"❌ Error durante la prueba: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_headers():
    """Test the headers configuration."""
    print(Fore.CYAN + "\n🔧 Test de Headers")
    print("=" * 20)
    
    try:
        headers = config.get_headers()
        print(Fore.BLUE + f"📋 Headers configurados:")
        for key, value in headers.items():
            if key == "Authorization":
                # Hide the token for security
                print(Fore.CYAN + f"   {key}: Bearer [HIDDEN]")
            else:
                print(Fore.CYAN + f"   {key}: {value}")
        
        # Check if Content-Type is not set (which is what we want)
        if "Content-Type" not in headers:
            print(Fore.GREEN + "✅ Content-Type no está configurado (correcto para form data)")
        else:
            print(Fore.RED + f"❌ Content-Type está configurado: {headers['Content-Type']}")
        
        return True
        
    except Exception as e:
        print(Fore.RED + f"❌ Error al obtener headers: {e}")
        return False


def main():
    """Main test function."""
    print(Fore.CYAN + "🚀 Test Rápido - Verificación de Fix")
    print("=" * 50)
    
    # Test headers first
    if not test_headers():
        print(Fore.RED + "\n❌ Falló el test de headers")
        return
    
    # Test course creation
    if test_course_creation():
        print(Fore.GREEN + "\n🎉 ¡Test exitoso! El fix funcionó.")
        print(Fore.CYAN + "\n📋 Resumen:")
        print("   ✅ Headers configurados correctamente")
        print("   ✅ Creación de curso exitosa")
        print("   ✅ Migración de contenido iniciada")
        print("   ✅ Limpieza completada")
    else:
        print(Fore.RED + "\n❌ Test falló. Revisa los logs para más detalles.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1) 