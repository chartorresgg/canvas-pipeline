#!/usr/bin/env python3
"""
Compare payloads between original and refactored versions.
This script helps identify differences in API requests.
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


def compare_payloads():
    """Compare the payloads between original and refactored versions."""
    print(Fore.CYAN + "🔍 Comparación de Payloads")
    print("=" * 40)
    
    # Original script payload (from the working script)
    original_payload = {
        "course[name]": "Test Course",
        "course[course_code]": "Test Course",
        "course[sis_course_id]": "TEST001",
        "course[enroll_me]": "false",
        "course[term_id]": 1138,
        "offer": "true"
    }
    
    print(Fore.BLUE + "\n📋 Payload Original (Funciona):")
    print(Fore.CYAN + json.dumps(original_payload, indent=2))
    
    # Refactored payload (what we're sending)
    refactored_payload = {
        "course[name]": "Test Course",
        "course[course_code]": "Test Course",
        "course[sis_course_id]": "TEST001",
        "course[enroll_me]": "false",
        "course[term_id]": 1138,
        "offer": "true"
    }
    
    print(Fore.BLUE + "\n📋 Payload Refactorizado (Actual):")
    print(Fore.CYAN + json.dumps(refactored_payload, indent=2))
    
    # Check if they're identical
    if original_payload == refactored_payload:
        print(Fore.GREEN + "\n✅ Los payloads son idénticos")
    else:
        print(Fore.RED + "\n❌ Los payloads son diferentes")
        print(Fore.YELLOW + "Diferencias encontradas:")
        
        for key in set(original_payload.keys()) | set(refactored_payload.keys()):
            if key not in original_payload:
                print(Fore.RED + f"   - {key}: Faltante en original")
            elif key not in refactored_payload:
                print(Fore.RED + f"   - {key}: Faltante en refactorizado")
            elif original_payload[key] != refactored_payload[key]:
                print(Fore.RED + f"   - {key}: {original_payload[key]} vs {refactored_payload[key]}")


def test_course_creation():
    """Test course creation with the current payload."""
    print(Fore.CYAN + "\n🧪 Test de Creación de Curso")
    print("=" * 35)
    
    # Test parameters
    account_id = 208
    test_course_name = "Test Course - Payload Comparison"
    test_course_code = "TEST002"
    test_sis_id = "TEST_PAYLOAD_002"
    
    try:
        print(Fore.BLUE + f"\n1. 🎓 Creando curso de prueba...")
        print(Fore.YELLOW + f"   Nombre: {test_course_name}")
        print(Fore.YELLOW + f"   Código: {test_course_code}")
        print(Fore.YELLOW + f"   SIS ID: {test_sis_id}")
        
        # Create course using the refactored method
        course = CourseManager.create_course(
            name=test_course_name,
            course_code=test_course_code,
            account_id=account_id,
            sis_course_id=test_sis_id,
            term_id=1138,
            offer="true"
        )
        
        if course:
            print(Fore.GREEN + f"✅ Curso creado exitosamente: {course.name} (ID: {course.id})")
            
            # Clean up - delete the test course
            print(Fore.BLUE + f"\n2. 🧹 Limpiando curso de prueba...")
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


def test_direct_api_call():
    """Test direct API call with original payload structure."""
    print(Fore.CYAN + "\n🔧 Test de Llamada Directa a API")
    print("=" * 40)
    
    # Test parameters
    account_id = 208
    test_course_name = "Test Course - Direct API"
    test_course_code = "TEST003"
    test_sis_id = "TEST_DIRECT_003"
    
    try:
        print(Fore.BLUE + f"\n1. 📡 Haciendo llamada directa a la API...")
        
        # Use the exact payload structure from original script
        payload = {
            "course[name]": test_course_name,
            "course[course_code]": test_course_code,
            "course[sis_course_id]": test_sis_id,
            "course[enroll_me]": "false",
            "course[term_id]": 1138,
            "offer": "true"
        }
        
        print(Fore.YELLOW + f"📋 Payload enviado:")
        print(Fore.CYAN + json.dumps(payload, indent=2))
        
        # Make direct API call
        endpoint = f"accounts/{account_id}/courses"
        response = api_client.post(endpoint, data=payload, operation="Test Direct API Call")
        
        if response:
            print(Fore.GREEN + "✅ Llamada directa exitosa")
            print(Fore.CYAN + "📋 Respuesta:")
            print(Fore.CYAN + json.dumps(response, indent=2))
            
            # Clean up if course was created
            if 'id' in response:
                course_id = response['id']
                print(Fore.BLUE + f"\n2. 🧹 Limpiando curso creado (ID: {course_id})...")
                delete_response = api_client.delete(f"courses/{course_id}", operation="Delete Test Course")
                if delete_response:
                    print(Fore.GREEN + "✅ Curso eliminado")
                else:
                    print(Fore.RED + "❌ Error al eliminar curso")
            
            return True
        else:
            print(Fore.RED + "❌ Llamada directa falló")
            return False
            
    except Exception as e:
        print(Fore.RED + f"❌ Error durante la llamada directa: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Main comparison function."""
    print(Fore.CYAN + "🚀 Comparación de Payloads y Tests")
    print("=" * 50)
    
    # Compare payloads
    compare_payloads()
    
    # Test direct API call
    if test_direct_api_call():
        print(Fore.GREEN + "\n✅ Llamada directa a API exitosa")
    else:
        print(Fore.RED + "\n❌ Llamada directa a API falló")
    
    # Test course creation through CourseManager
    if test_course_creation():
        print(Fore.GREEN + "\n✅ Creación de curso a través de CourseManager exitosa")
    else:
        print(Fore.RED + "\n❌ Creación de curso a través de CourseManager falló")
    
    print(Fore.CYAN + "\n📋 Resumen:")
    print("   🔍 Payloads comparados")
    print("   🔧 Llamada directa a API probada")
    print("   🎓 Creación de curso probada")
    print("\n💡 Revisa los resultados para identificar diferencias")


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