#!/usr/bin/env python3
"""
Template Diagnostic Script
Tests all available templates to identify which ones are working in Canvas.
"""

import sys
import os
from colorama import Fore, init

# Add current directory and project root to path for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)  # Project root first (for utils, config)
sys.path.insert(0, current_dir)  # Current directory second (for local modules)

from managers.template_manager import TemplateManager
from models.upload_config import UploadConfig

# Initialize colorama
init(autoreset=True)

def test_all_templates():
    """Test all available templates and report their status."""
    print(Fore.CYAN + "🔍 DIAGNÓSTICO DE PLANTILLAS - Canvas LMS")
    print("=" * 60)
    
    try:
        # Create a temporary config to get the template Excel path
        config = UploadConfig.from_user_input("test", "test", "")
        template_manager = TemplateManager(config.template_excel_path)
        
        print(Fore.GREEN + f"✅ {len(template_manager.templates)} plantillas cargadas desde Excel")
        print()
        
        working_templates = []
        failed_templates = []
        
        for i, template in enumerate(template_manager.templates, 1):
            print(Fore.YELLOW + f"🔍 Probando plantilla {i}/{len(template_manager.templates)}: {template.name}")
            
            try:
                from utils.api_client import api_client
                response = api_client.get(f"courses/{template.url_id}", operation="Test Template")
                
                if response:
                    print(Fore.GREEN + f"   ✅ FUNCIONAL - ID: {template.url_id}")
                    working_templates.append(template)
                else:
                    print(Fore.RED + f"   ❌ NO ACCESIBLE - ID: {template.url_id}")
                    failed_templates.append(template)
                    
            except Exception as e:
                print(Fore.RED + f"   ❌ ERROR - ID: {template.url_id} - {str(e)[:50]}...")
                failed_templates.append(template)
        
        # Summary
        print()
        print(Fore.CYAN + "=" * 60)
        print(Fore.CYAN + "📊 RESUMEN DEL DIAGNÓSTICO")
        print(Fore.CYAN + "=" * 60)
        print(Fore.GREEN + f"✅ Plantillas funcionales: {len(working_templates)}")
        print(Fore.RED + f"❌ Plantillas con problemas: {len(failed_templates)}")
        print()
        
        if working_templates:
            print(Fore.GREEN + "🎯 PLANTILLAS FUNCIONALES:")
            for template in working_templates:
                print(Fore.GREEN + f"   • {template.name} (ID: {template.url_id})")
        else:
            print(Fore.RED + "⚠️ No se encontraron plantillas funcionales")
        
        if failed_templates:
            print()
            print(Fore.RED + "⚠️ PLANTILLAS CON PROBLEMAS:")
            for template in failed_templates:
                print(Fore.RED + f"   • {template.name} (ID: {template.url_id})")
        
        print()
        print(Fore.CYAN + "💡 RECOMENDACIONES:")
        if working_templates:
            print(Fore.GREEN + "   • Use una de las plantillas funcionales listadas arriba")
            print(Fore.GREEN + "   • Si el script falla, pruebe con otra plantilla funcional")
        else:
            print(Fore.RED + "   • Todas las plantillas tienen problemas")
            print(Fore.RED + "   • Contacte al administrador de Canvas")
            print(Fore.RED + "   • Considere crear el curso sin plantilla")
        
        return len(working_templates) > 0
        
    except Exception as e:
        print(Fore.RED + f"❌ Error en el diagnóstico: {e}")
        return False

if __name__ == "__main__":
    try:
        success = test_all_templates()
        if success:
            print(Fore.GREEN + "\n🎉 Diagnóstico completado. Hay plantillas funcionales disponibles.")
        else:
            print(Fore.RED + "\n❌ Diagnóstico completado. No hay plantillas funcionales.")
            sys.exit(1)
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n⚠️ Diagnóstico interrumpido por el usuario.")
        sys.exit(1)
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {e}")
        sys.exit(1)









































































































