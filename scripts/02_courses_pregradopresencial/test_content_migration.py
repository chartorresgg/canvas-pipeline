#!/usr/bin/env python3
"""
Test script for content migration functionality.
This script tests the course creation and content migration process.
"""

import sys
import os
from colorama import Fore, Style, init

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from utils.config import config
from utils.api_client import api_client
from models.course import CourseManager
from controllers.course_controller import CourseController

# Initialize colorama
init(autoreset=True)


def test_content_migration():
    """Test content migration functionality."""
    print(Fore.CYAN + "🧪 Test de Migración de Contenido")
    print("=" * 50)
    
    # Step 1: Validate configuration
    print(Fore.BLUE + "\n1. 🔍 Validando configuración...")
    if not config.validate_config():
        print(Fore.RED + "❌ Configuración inválida")
        return False
    
    print(Fore.GREEN + "✅ Configuración válida")
    
    # Step 2: Test API connection
    print(Fore.BLUE + "\n2. 🔗 Probando conexión con Canvas API...")
    response = api_client.get("accounts/1", operation="Test API Connection")
    if not response:
        print(Fore.RED + "❌ Error al conectar con Canvas API")
        return False
    
    print(Fore.GREEN + "✅ Conexión exitosa con Canvas API")
    
    # Step 3: Test course creation
    print(Fore.BLUE + "\n3. 🎓 Probando creación de curso...")
    
    # Test parameters
    account_id = 208
    source_course_id = 65022
    test_course_name = "Test Course - Content Migration"
    test_course_code = "TEST001"
    
    try:
        # Create a test course
        course = CourseManager.create_course(
            name=test_course_name,
            course_code=test_course_code,
            account_id=account_id,
            sis_course_id="TEST_MIGRATION_001",
            term_id=1138,
            offer=True
        )
        
        if course:
            print(Fore.GREEN + f"✅ Curso de prueba creado: {course.name} (ID: {course.id})")
            
            # Step 4: Test content migration
            print(Fore.BLUE + f"\n4. 📋 Probando migración de contenido desde curso {source_course_id}...")
            
            migration_success = CourseManager.copy_course(source_course_id, course.id)
            
            if migration_success:
                print(Fore.GREEN + f"✅ Migración iniciada exitosamente")
                print(Fore.YELLOW + "💡 Nota: La migración puede tomar varios minutos en completarse")
                
                # Step 5: Clean up (optional)
                print(Fore.BLUE + f"\n5. 🧹 Limpiando curso de prueba...")
                
                # Uncomment the following lines if you want to delete the test course
                # delete_success = CourseManager.delete_course(course.id)
                # if delete_success:
                #     print(Fore.GREEN + "✅ Curso de prueba eliminado")
                # else:
                #     print(Fore.RED + "❌ Error al eliminar curso de prueba")
                
                print(Fore.YELLOW + "⚠️  Curso de prueba mantenido para verificación manual")
                
                return True
            else:
                print(Fore.RED + "❌ Error al iniciar migración de contenido")
                return False
        else:
            print(Fore.RED + "❌ Error al crear curso de prueba")
            return False
            
    except Exception as e:
        print(Fore.RED + f"❌ Error durante la prueba: {e}")
        return False


def test_api_endpoints():
    """Test individual API endpoints."""
    print(Fore.CYAN + "\n🔧 Test de Endpoints de API")
    print("=" * 40)
    
    # Test source course access
    source_course_id = 65022
    print(Fore.BLUE + f"\n1. 📚 Verificando acceso al curso fuente {source_course_id}...")
    
    source_course = CourseManager.get_course(source_course_id)
    if source_course:
        print(Fore.GREEN + f"✅ Curso fuente encontrado: {source_course.name}")
    else:
        print(Fore.RED + f"❌ No se pudo acceder al curso fuente {source_course_id}")
        return False
    
    # Test account access
    account_id = 208
    print(Fore.BLUE + f"\n2. 📊 Verificando acceso a la cuenta {account_id}...")
    
    response = api_client.get(f"accounts/{account_id}", operation=f"Test Account Access {account_id}")
    if response:
        print(Fore.GREEN + f"✅ Acceso a cuenta confirmado")
    else:
        print(Fore.RED + f"❌ Error al acceder a la cuenta {account_id}")
        return False
    
    return True


def main():
    """Main test function."""
    print(Fore.CYAN + "🚀 Test de Funcionalidad de Migración de Contenido")
    print("=" * 60)
    
    # Test API endpoints first
    if not test_api_endpoints():
        print(Fore.RED + "\n❌ Falló la verificación de endpoints")
        return
    
    # Test content migration
    if test_content_migration():
        print(Fore.GREEN + "\n🎉 ¡Todas las pruebas pasaron exitosamente!")
        print(Fore.CYAN + "\n📋 Resumen:")
        print("   ✅ Configuración válida")
        print("   ✅ Conexión API establecida")
        print("   ✅ Creación de curso exitosa")
        print("   ✅ Migración de contenido iniciada")
        print("\n💡 Verifica manualmente en Canvas que el contenido se haya copiado correctamente")
    else:
        print(Fore.RED + "\n❌ Algunas pruebas fallaron")
        print(Fore.YELLOW + "💡 Revisa los logs para más detalles")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 