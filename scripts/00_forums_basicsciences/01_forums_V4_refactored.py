#!/usr/bin/env python3
"""
Refactored Forum Analysis Script - Canvas LMS Automation Project
Uses the new core architecture for forum/discussion analysis and management.

Original script: 01_forums_V4.py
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
from controllers.discussion_controller import DiscussionController
from utils.validators import validate_file_path, ValidationError
from utils.helpers import generate_timestamp

# Initialize colorama
init(autoreset=True)


def main():
    """Main function for forum analysis and management."""
    print(Fore.CYAN + "🚀 Canvas LMS - Análisis de Foros (Versión Refactorizada)")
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
    print(Fore.BLUE + "\n3. 🎛️  Inicializando controlador de foros...")
    discussion_controller = DiscussionController()
    print(Fore.GREEN + "✅ Controlador inicializado")
    
    # Step 4: Load and analyze data
    print(Fore.BLUE + "\n4. 📊 Analizando datos de foros...")
    
    # Define Excel file path
    base_path = os.path.dirname(os.path.abspath(__file__))
    excel_file = os.path.join(base_path, 'Ciencias_Basicas.xlsx')
    
    try:
        # Validate file exists
        validate_file_path(excel_file, "excel")
        
        # Analyze discussions from Excel
        resultados = discussion_controller.analyze_discussions_from_excel(
            excel_file=excel_file,
            sheet_name='Foros'
        )
        
        if not resultados:
            print(Fore.RED + "❌ No se obtuvieron resultados del análisis")
            return
        
        print(Fore.GREEN + f"✅ Análisis completado: {len(resultados)} foros analizados")
        
    except ValidationError as e:
        print(Fore.RED + f"❌ Error de validación: {e}")
        return
    except Exception as e:
        print(Fore.RED + f"❌ Error al analizar datos: {e}")
        return
    
    # Step 5: Filter specific activities
    print(Fore.BLUE + "\n5. 🔍 Filtrando actividades específicas...")
    
    actividades_deseadas = [
        'Foro: Desarrollo del trabajo - Escenarios 3, 4 y 5',
        'Unidad 2 - Actividad de entrega'
    ]
    
    filtered_results = discussion_controller.filter_discussions_by_titles(
        results=resultados,
        desired_titles=actividades_deseadas
    )
    
    if not filtered_results:
        print(Fore.YELLOW + "⚠️  No se encontraron foros con los títulos especificados")
        return
    
    print(Fore.GREEN + f"✅ Filtrado completado: {len(filtered_results)} foros encontrados")
    
    # Step 6: Export results
    print(Fore.BLUE + "\n6. 📊 Exportando resultados...")
    
    timestamp = generate_timestamp()
    output_file = f"reporte_configuracion_foros_{timestamp}.csv"
    
    success = discussion_controller.export_discussion_analysis(
        results=filtered_results,
        output_file=output_file
    )
    
    if not success:
        print(Fore.RED + "❌ Error al exportar resultados")
        return
    
    # Step 7: Show statistics
    print(Fore.BLUE + "\n7. 📈 Estadísticas del análisis...")
    
    stats = discussion_controller.get_discussion_statistics(filtered_results)
    
    if stats:
        print(Fore.CYAN + f"   📊 Total de foros: {stats['total_discussions']}")
        print(Fore.CYAN + f"   📌 Foros fijados: {stats['pinned_count']}")
        print(Fore.CYAN + f"   📝 Foros calificados: {stats['graded_count']}")
        print(Fore.CYAN + f"   ✅ Foros publicados: {stats['published_count']}")
        
        print(Fore.YELLOW + "\n   📋 Distribución por grupos:")
        for group_name, count in stats['group_statistics'].items():
            print(Fore.YELLOW + f"      - {group_name}: {count}")
        
        print(Fore.YELLOW + "\n   📋 Distribución por estado:")
        for status, count in stats['status_statistics'].items():
            print(Fore.YELLOW + f"      - {status}: {count}")
    
    # Step 8: Interactive operations
    print(Fore.BLUE + "\n8. 🔧 Operaciones interactivas...")
    
    # Option 1: Pin discussions
    print(Fore.MAGENTA + "\n¿Deseas fijar (pinned = True) los foros filtrados?")
    pin_response = input(Fore.CYAN + "   Respuesta (sí/no): ").strip().lower()
    
    if pin_response in ['sí', 'si', 's']:
        pin_results = discussion_controller.bulk_pin_discussions(
            results=filtered_results,
            confirm=True
        )
        
        if pin_results['successful'] > 0:
            print(Fore.GREEN + f"✅ {pin_results['successful']} foros fijados exitosamente")
        if pin_results['failed'] > 0:
            print(Fore.RED + f"❌ {pin_results['failed']} foros fallaron al fijar")
    else:
        print(Fore.CYAN + "🚫 No se fijaron foros")
    
    # Option 2: Assign to SUBGRUPOS
    print(Fore.MAGENTA + "\n¿Deseas asociar los foros filtrados al grupo 'SUBGRUPOS'?")
    group_response = input(Fore.CYAN + "   Respuesta (sí/no): ").strip().lower()
    
    if group_response in ['sí', 'si', 's']:
        group_results = discussion_controller.bulk_assign_to_subgroups(
            results=filtered_results,
            confirm=True
        )
        
        if group_results['successful'] > 0:
            print(Fore.GREEN + f"✅ {group_results['successful']} foros asociados exitosamente")
        if group_results['failed'] > 0:
            print(Fore.RED + f"❌ {group_results['failed']} foros fallaron al asociar")
    else:
        print(Fore.CYAN + "🚫 No se asociaron foros a grupos")
    
    # Step 9: Summary
    print(Fore.CYAN + "\n" + "=" * 70)
    print(Fore.GREEN + "🎉 Análisis de foros completado exitosamente!")
    print(Fore.CYAN + "=" * 70)
    
    print(Fore.YELLOW + "\n📋 Resumen de operaciones:")
    print("   ✅ Configuración validada")
    print("   ✅ Conexión API establecida")
    print("   ✅ Datos analizados desde Excel")
    print("   ✅ Foros filtrados por criterios")
    print("   ✅ Resultados exportados a CSV")
    print("   ✅ Estadísticas generadas")
    print("   ✅ Operaciones interactivas completadas")
    
    print(Fore.BLUE + f"\n📁 Archivos generados:")
    print(f"   📊 {output_file}")
    
    print(Fore.GREEN + "\n🚀 Script refactorizado usando la nueva arquitectura:")
    print("   ✅ Modelos tipados (Discussion, GroupCategory)")
    print("   ✅ Controlador con lógica de negocio")
    print("   ✅ Validación de entrada")
    print("   ✅ Manejo de errores robusto")
    print("   ✅ Logging estructurado")
    print("   ✅ Progreso visual")


def show_help():
    """Show help information."""
    help_text = """
📖 AYUDA - Análisis de Foros Refactorizado

Este script analiza la configuración de foros en cursos de Canvas LMS.

FUNCIONALIDADES:
- Analiza foros desde archivo Excel
- Filtra foros por títulos específicos
- Exporta resultados a CSV
- Fija foros (pinned = True)
- Asocia foros al grupo 'SUBGRUPOS'
- Genera estadísticas detalladas

ARCHIVOS REQUERIDOS:
- Ciencias_Basicas.xlsx (con hoja 'Foros')
- Variable de entorno ACCESS_TOKEN

USO:
python 01_forums_V4_refactored.py

ARQUITECTURA:
- Usa modelos tipados (Discussion, GroupCategory)
- Controlador con lógica de negocio
- Validación de entrada robusta
- Manejo de errores estructurado
- Logging y progreso visual
"""
    print(Fore.CYAN + help_text)


if __name__ == "__main__":
    try:
        # Check for help argument
        if len(sys.argv) > 1 and sys.argv[1] in ['-h', '--help', 'help']:
            show_help()
        else:
            main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1) 