#!/usr/bin/env python3
"""
Test script for debugging unenrollment issues in massive_enrollment_refactored.py
"""

import sys
import os
from colorama import Fore, Style, init

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from utils.config import config
from utils.api_client import api_client
from models.enrollment import EnrollmentManager

# Initialize colorama
init(autoreset=True)

def test_unenrollment():
    """Test unenrollment functionality."""
    print(Fore.CYAN + "🧪 Test de Desmatriculación")
    print("=" * 50)
    
    # Test parameters - CHANGE THESE TO YOUR TEST VALUES
    test_course_id = int(input("Ingrese el ID del curso para probar: "))
    test_user_id = int(input("Ingrese el ID del usuario para probar: "))
    
    print(Fore.BLUE + f"\n🔍 Probando desmatriculación de usuario {test_user_id} del curso {test_course_id}")
    
    # Step 1: Check if user is enrolled
    print(Fore.YELLOW + "\n1. Verificando matriculaciones actuales...")
    enrollments = EnrollmentManager.get_user_enrollments(test_course_id, test_user_id)
    
    if not enrollments:
        print(Fore.GREEN + "✅ Usuario no está matriculado en el curso")
        return
    
    print(Fore.BLUE + f"📋 Encontradas {len(enrollments)} matriculaciones:")
    for i, enrollment in enumerate(enrollments, 1):
        print(f"   {i}. ID: {enrollment.id}, Estado: {enrollment.enrollment_state}, Rol: {enrollment.role}")
    
    # Step 2: Test unenrollment
    print(Fore.YELLOW + "\n2. Probando desmatriculación...")
    success = EnrollmentManager.unenroll_user(test_course_id, test_user_id)
    
    if success:
        print(Fore.GREEN + "✅ Desmatriculación exitosa")
    else:
        print(Fore.RED + "❌ Desmatriculación fallida")
    
    # Step 3: Verify unenrollment
    print(Fore.YELLOW + "\n3. Verificando resultado...")
    enrollments_after = EnrollmentManager.get_user_enrollments(test_course_id, test_user_id)
    
    if not enrollments_after:
        print(Fore.GREEN + "✅ Usuario desmatriculado correctamente")
    else:
        print(Fore.RED + f"❌ Usuario aún tiene {len(enrollments_after)} matriculaciones activas")
        for enrollment in enrollments_after:
            print(f"   - ID: {enrollment.id}, Estado: {enrollment.enrollment_state}")

def test_api_connection():
    """Test API connection."""
    print(Fore.CYAN + "🔗 Test de Conexión API")
    print("=" * 30)
    
    # Test basic API connection
    response = api_client.get("accounts/1", operation="Test API Connection")
    if response:
        print(Fore.GREEN + "✅ Conexión API exitosa")
    else:
        print(Fore.RED + "❌ Error de conexión API")
        return False
    
    return True

def main():
    """Main test function."""
    print(Fore.CYAN + "🚀 Test de Desmatriculación - Canvas LMS")
    print("=" * 60)
    
    # Step 1: Validate configuration
    print(Fore.BLUE + "\n1. 🔍 Validando configuración...")
    if not config.validate_config():
        print(Fore.RED + "❌ Configuración inválida. Por favor, configure ACCESS_TOKEN")
        return
    
    print(Fore.GREEN + "✅ Configuración válida")
    
    # Step 2: Test API connection
    print(Fore.BLUE + "\n2. 🔗 Probando conexión con Canvas API...")
    if not test_api_connection():
        return
    
    # Step 3: Test unenrollment
    print(Fore.BLUE + "\n3. 🧪 Probando funcionalidad de desmatriculación...")
    test_unenrollment()
    
    print(Fore.CYAN + "\n" + "=" * 60)
    print(Fore.GREEN + "🎉 Test completado!")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Test interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 