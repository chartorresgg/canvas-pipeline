#!/usr/bin/env python3
"""
Canvas LMS Automation Project - Main Entry Point
Provides a menu-based interface to access different automation scripts.
"""

import sys
import os
from colorama import Fore, Style, init
from utils.config import config

# Initialize colorama
init(autoreset=True)


def print_banner():
    """Print project banner."""
    banner = """
╔══════════════════════════════════════════════════════════════╗
║                Canvas LMS Automation Project                 ║
║                                                              ║
║  Automatización de tareas en Canvas LMS mediante API       ║
║  Optimización de gestión de cursos, usuarios y actividades ║
╚══════════════════════════════════════════════════════════════╝
    """
    print(Fore.CYAN + banner)


def print_menu():
    """Print main menu options."""
    menu = """
📋 MENÚ PRINCIPAL
═══════════════════════════════════════════════════════════════

1.  🎓 Gestión de Cursos
    ├── Crear cursos base
    ├── Actualizar configuraciones
    └── Gestionar BluePrints

2.  👥 Gestión de Usuarios
    ├── Matriculación masiva
    ├── Exportar usuarios
    └── Gestionar roles

3.  📝 Gestión de Actividades
    ├── Actualizar fechas
    ├── Ampliar actividades
    └── Gestionar foros

4.  📊 Reportes y Consultas
    ├── Generar reportes
    ├── Consultar configuraciones
    └── Análisis de datos

5.  ⚙️  Configuración
    ├── Validar configuración
    ├── Probar conexión API
    └── Ver logs

0.  🚪 Salir

═══════════════════════════════════════════════════════════════
    """
    print(Fore.YELLOW + menu)


def validate_environment():
    """Validate that the environment is properly configured."""
    print(Fore.BLUE + "🔍 Validando configuración...")
    
    if not config.validate_config():
        print(Fore.RED + "❌ Configuración inválida. Por favor, configure las variables de entorno.")
        return False
    
    print(Fore.GREEN + "✅ Configuración válida")
    return True


def test_api_connection():
    """Test Canvas API connection."""
    print(Fore.BLUE + "🔍 Probando conexión con Canvas API...")
    
    try:
        from utils.api_client import api_client
        response = api_client.get("accounts/1", operation="Test API Connection")
        
        if response:
            print(Fore.GREEN + "✅ Conexión exitosa con Canvas API")
            return True
        else:
            print(Fore.RED + "❌ Error al conectar con Canvas API")
            return False
    except Exception as e:
        print(Fore.RED + f"❌ Error: {e}")
        return False


def show_course_management():
    """Show course management submenu."""
    print(Fore.CYAN + "\n🎓 GESTIÓN DE CURSOS")
    print("═══════════════════════════════════════════════════")
    print("1. Crear cursos base")
    print("2. Actualizar configuraciones")
    print("3. Gestionar BluePrints")
    print("0. Volver al menú principal")
    
    choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
    
    if choice == "1":
        print(Fore.GREEN + "📁 Ejecutando: Crear cursos base")
        # TODO: Import and run course creation script
    elif choice == "2":
        print(Fore.GREEN + "📁 Ejecutando: Actualizar configuraciones")
        # TODO: Import and run configuration update script
    elif choice == "3":
        print(Fore.GREEN + "📁 Ejecutando: Gestionar BluePrints")
        # TODO: Import and run blueprint management script
    elif choice == "0":
        return
    else:
        print(Fore.RED + "❌ Opción inválida")


def show_user_management():
    """Show user management submenu."""
    print(Fore.CYAN + "\n👥 GESTIÓN DE USUARIOS")
    print("═══════════════════════════════════════════════════")
    print("1. Matriculación masiva")
    print("2. Exportar usuarios")
    print("3. Gestionar roles")
    print("0. Volver al menú principal")
    
    choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
    
    if choice == "1":
        print(Fore.GREEN + "📁 Ejecutando: Matriculación masiva")
        # TODO: Import and run massive enrollment script
    elif choice == "2":
        print(Fore.GREEN + "📁 Ejecutando: Exportar usuarios")
        # TODO: Import and run user export script
    elif choice == "3":
        print(Fore.GREEN + "📁 Ejecutando: Gestionar roles")
        # TODO: Import and run role management script
    elif choice == "0":
        return
    else:
        print(Fore.RED + "❌ Opción inválida")


def show_activity_management():
    """Show activity management submenu."""
    print(Fore.CYAN + "\n📝 GESTIÓN DE ACTIVIDADES")
    print("═══════════════════════════════════════════════════")
    print("1. Actualizar fechas")
    print("2. Ampliar actividades")
    print("3. Gestionar foros")
    print("0. Volver al menú principal")
    
    choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
    
    if choice == "1":
        print(Fore.GREEN + "📁 Ejecutando: Actualizar fechas")
        # TODO: Import and run date update script
    elif choice == "2":
        print(Fore.GREEN + "📁 Ejecutando: Ampliar actividades")
        # TODO: Import and run activity extension script
    elif choice == "3":
        print(Fore.GREEN + "📁 Ejecutando: Gestionar foros")
        # TODO: Import and run forum management script
    elif choice == "0":
        return
    else:
        print(Fore.RED + "❌ Opción inválida")


def show_reports():
    """Show reports submenu."""
    print(Fore.CYAN + "\n📊 REPORTES Y CONSULTAS")
    print("═══════════════════════════════════════════════════")
    print("1. Generar reportes")
    print("2. Consultar configuraciones")
    print("3. Análisis de datos")
    print("0. Volver al menú principal")
    
    choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
    
    if choice == "1":
        print(Fore.GREEN + "📁 Ejecutando: Generar reportes")
        # TODO: Import and run report generation script
    elif choice == "2":
        print(Fore.GREEN + "📁 Ejecutando: Consultar configuraciones")
        # TODO: Import and run configuration query script
    elif choice == "3":
        print(Fore.GREEN + "📁 Ejecutando: Análisis de datos")
        # TODO: Import and run data analysis script
    elif choice == "0":
        return
    else:
        print(Fore.RED + "❌ Opción inválida")


def show_configuration():
    """Show configuration submenu."""
    print(Fore.CYAN + "\n⚙️  CONFIGURACIÓN")
    print("═══════════════════════════════════════════════════")
    print("1. Validar configuración")
    print("2. Probar conexión API")
    print("3. Ver logs")
    print("0. Volver al menú principal")
    
    choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
    
    if choice == "1":
        validate_environment()
    elif choice == "2":
        test_api_connection()
    elif choice == "3":
        print(Fore.GREEN + "📁 Mostrando logs...")
        # TODO: Show log files
    elif choice == "0":
        return
    else:
        print(Fore.RED + "❌ Opción inválida")


def main():
    """Main application loop."""
    print_banner()
    
    # Validate environment on startup
    if not validate_environment():
        print(Fore.RED + "❌ No se puede continuar sin configuración válida")
        return
    
    while True:
        print_menu()
        choice = input(Fore.YELLOW + "\nSeleccione una opción: ").strip()
        
        if choice == "1":
            show_course_management()
        elif choice == "2":
            show_user_management()
        elif choice == "3":
            show_activity_management()
        elif choice == "4":
            show_reports()
        elif choice == "5":
            show_configuration()
        elif choice == "0":
            print(Fore.GREEN + "👋 ¡Hasta luego!")
            break
        else:
            print(Fore.RED + "❌ Opción inválida. Por favor, seleccione una opción válida.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 
