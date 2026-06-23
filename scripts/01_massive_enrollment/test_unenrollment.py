#!/usr/bin/env python3
"""
Script de prueba manual para depurar la desmatriculación de 00_enrollment.py.
"""

import sys
from pathlib import Path
from colorama import Fore, init

sys.path.insert(0, str(Path(__file__).resolve().parent))

from importlib.machinery import SourceFileLoader
_module = SourceFileLoader("enrollment00", str(Path(__file__).resolve().parent / "00_enrollment.py")).load_module()
EnrollmentManager = _module.EnrollmentManager

init(autoreset=True)


def test_unenrollment():
    print(Fore.CYAN + "🧪 Test de Desmatriculación")
    print("=" * 50)

    manager = EnrollmentManager()

    course_id = int(input("Ingrese el ID del curso para probar: "))
    user_id = int(input("Ingrese el ID del usuario para probar: "))

    print(Fore.BLUE + f"\n🔍 Probando desmatriculación de usuario {user_id} del curso {course_id}")

    print(Fore.YELLOW + "\n1. Verificando matriculaciones actuales...")
    enrollments = manager.get_user_enrollments(course_id, user_id)

    if not enrollments:
        print(Fore.GREEN + "✅ Usuario no está matriculado en el curso")
        return

    print(Fore.BLUE + f"📋 Encontradas {len(enrollments)} matriculaciones:")
    for i, enr in enumerate(enrollments, 1):
        print(f"   {i}. ID: {enr.get('id')}, Estado: {enr.get('enrollment_state')}, "
              f"Rol: {enr.get('role')}")

    print(Fore.YELLOW + "\n2. Probando desmatriculación...")
    success = manager.unenroll_user(course_id, user_id)

    if success:
        print(Fore.GREEN + "✅ Desmatriculación exitosa")
    else:
        print(Fore.RED + "❌ Desmatriculación fallida")

    print(Fore.YELLOW + "\n3. Verificando resultado...")
    enrollments_after = manager.get_user_enrollments(course_id, user_id)

    if not enrollments_after:
        print(Fore.GREEN + "✅ Usuario desmatriculado correctamente")
    else:
        print(Fore.RED + f"❌ Usuario aún tiene {len(enrollments_after)} matriculaciones activas")
        for enr in enrollments_after:
            print(f"   - ID: {enr.get('id')}, Estado: {enr.get('enrollment_state')}")


def main():
    print(Fore.CYAN + "🚀 Test de Desmatriculación - Canvas LMS")
    print("=" * 60)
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
