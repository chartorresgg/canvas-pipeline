#!/usr/bin/env python3
"""
Debug script for content migration issues.
This script helps identify problems with the content migration process.
"""

import sys
import os
import json
from colorama import Fore, Style, init

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from utils.config import config
from utils.api_client import api_client
from models.course import CourseManager

# Initialize colorama
init(autoreset=True)


def debug_content_migration():
    """Debug content migration process."""
    print(Fore.CYAN + "🔍 Debug de Migración de Contenido")
    print("=" * 50)
    
    # Test parameters
    account_id = 208
    source_course_id = 65022
    target_course_id = None  # Will be created
    
    try:
        # Step 1: Test source course access
        print(Fore.BLUE + f"\n1. 📚 Verificando curso fuente {source_course_id}...")
        source_course = CourseManager.get_course(source_course_id)
        if source_course:
            print(Fore.GREEN + f"✅ Curso fuente: {source_course.name}")
        else:
            print(Fore.RED + f"❌ No se puede acceder al curso fuente {source_course_id}")
            return False
        
        # Step 2: Create a test course
        print(Fore.BLUE + f"\n2. 🎓 Creando curso de prueba...")
        test_course = CourseManager.create_course(
            name="Debug Test Course",
            course_code="DEBUG001",
            account_id=account_id,
            sis_course_id="DEBUG_MIGRATION_001",
            term_id=1138,
            offer=True
        )
        
        if test_course:
            target_course_id = test_course.id
            print(Fore.GREEN + f"✅ Curso de prueba creado: {test_course.name} (ID: {target_course_id})")
        else:
            print(Fore.RED + "❌ Error al crear curso de prueba")
            return False
        
        # Step 3: Test content migration with detailed logging
        print(Fore.BLUE + f"\n3. 📋 Probando migración de contenido...")
        
        # Prepare migration data
        migration_data = {
            "migration_type": "course_copy_importer",
            "settings[source_course_id]": str(source_course_id)
        }
        
        print(Fore.YELLOW + f"📋 Datos de migración:")
        print(f"   Source Course ID: {source_course_id}")
        print(f"   Target Course ID: {target_course_id}")
        print(f"   Migration Type: {migration_data['migration_type']}")
        print(f"   Settings: {migration_data['settings[source_course_id]']}")
        
        # Make the API call directly to see the response
        print(Fore.BLUE + f"\n4. 🔗 Haciendo llamada directa a la API...")
        
        endpoint = f"courses/{target_course_id}/content_migrations"
        response = api_client.post(endpoint, data=migration_data, operation=f"Debug Migration {source_course_id} to {target_course_id}")
        
        if response:
            print(Fore.GREEN + "✅ Respuesta de la API recibida:")
            print(Fore.CYAN + json.dumps(response, indent=2))
            
            # Check if migration was initiated
            if 'id' in response:
                migration_id = response['id']
                print(Fore.GREEN + f"✅ Migración iniciada con ID: {migration_id}")
                
                # Check migration status
                print(Fore.BLUE + f"\n5. 📊 Verificando estado de migración...")
                status_response = CourseManager.get_migration_status(target_course_id, migration_id)
                
                if status_response:
                    print(Fore.GREEN + "✅ Estado de migración:")
                    print(Fore.CYAN + json.dumps(status_response, indent=2))
                else:
                    print(Fore.RED + "❌ No se pudo obtener el estado de migración")
            else:
                print(Fore.RED + "❌ No se recibió ID de migración en la respuesta")
        else:
            print(Fore.RED + "❌ No se recibió respuesta de la API")
            return False
        
        return True
        
    except Exception as e:
        print(Fore.RED + f"❌ Error durante el debug: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_api_client():
    """Test API client functionality."""
    print(Fore.CYAN + "\n🔧 Test del Cliente API")
    print("=" * 30)
    
    # Test GET request
    print(Fore.BLUE + "\n1. 📡 Probando GET request...")
    response = api_client.get("accounts/1", operation="Test GET")
    if response:
        print(Fore.GREEN + "✅ GET request exitoso")
    else:
        print(Fore.RED + "❌ GET request falló")
        return False
    
    # Test POST request with form data
    print(Fore.BLUE + "\n2. 📡 Probando POST request con form data...")
    test_data = {
        "test_key": "test_value",
        "another_key": "another_value"
    }
    
    # This will likely fail, but we want to see the response
    response = api_client.post("accounts/1", data=test_data, operation="Test POST Form Data")
    print(Fore.YELLOW + "📋 Respuesta del POST test:")
    if response:
        print(Fore.CYAN + json.dumps(response, indent=2))
    else:
        print(Fore.RED + "❌ POST request falló (esperado para este endpoint)")
    
    return True


def main():
    """Main debug function."""
    print(Fore.CYAN + "🚀 Debug de Migración de Contenido")
    print("=" * 50)
    
    # Test API client first
    if not test_api_client():
        print(Fore.RED + "\n❌ Falló el test del cliente API")
        return
    
    # Debug content migration
    if debug_content_migration():
        print(Fore.GREEN + "\n🎉 Debug completado exitosamente!")
        print(Fore.CYAN + "\n📋 Resumen:")
        print("   ✅ Cliente API funcionando")
        print("   ✅ Curso fuente accesible")
        print("   ✅ Creación de curso exitosa")
        print("   ✅ Migración iniciada")
        print("\n💡 Revisa los logs para más detalles")
    else:
        print(Fore.RED + "\n❌ Debug falló")
        print(Fore.YELLOW + "💡 Revisa los logs para más detalles")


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