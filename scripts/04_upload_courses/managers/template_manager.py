"""
Template manager for handling course templates and their selection.
"""

import pandas as pd
from typing import List, Optional
from colorama import Fore

from models.course_template import CourseTemplate


class TemplateManager:
    """Manages course templates and template selection."""
    
    def __init__(self, excel_path: str):
        """Initialize template manager with Excel file path."""
        self.excel_path = excel_path
        self.templates: List[CourseTemplate] = []
        self._load_templates()
    
    def _load_templates(self) -> None:
        """Load templates from Excel file."""
        try:
            df = pd.read_excel(self.excel_path)
            df.columns = [col.strip().upper() for col in df.columns]
            
            for _, row in df.iterrows():
                template = CourseTemplate.from_excel_row(row)
                self.templates.append(template)
            
            print(Fore.GREEN + f"✅ {len(self.templates)} plantillas cargadas")
        except Exception as e:
            raise Exception(f"Error al cargar plantillas: {e}")
    
    def get_designs(self) -> List[str]:
        """Get unique design instructional options."""
        return list(set(template.design_instructional for template in self.templates))
    
    def get_formation_levels(self) -> List[str]:
        """Get unique formation levels."""
        return list(set(template.formation_level for template in self.templates))
    
    def get_typologies(self, design: str) -> List[str]:
        """Get typologies for a specific design."""
        return list(set(
            template.typology 
            for template in self.templates 
            if template.design_instructional == design
        ))
    
    def get_template(self, design: str, level: str, typology: str) -> Optional[CourseTemplate]:
        """Get template by criteria."""
        for template in self.templates:
            if (template.design_instructional == design and 
                template.formation_level == level and 
                template.typology == typology):
                return template
        return None
    
    def display_selection_menu(self) -> CourseTemplate:
        """Display interactive selection menu and return selected template."""
        print(Fore.YELLOW + "\nSeleccione el DISEÑO INSTRUCCIONAL:")
        designs = self.get_designs()
        for i, design in enumerate(designs, 1):
            print(f"{i}. {design}")
        
        design_idx = int(input("Opción: ")) - 1
        selected_design = designs[design_idx]
        
        print(Fore.YELLOW + "\nSeleccione el NIVEL DE FORMACIÓN:")
        levels = self.get_formation_levels()
        for i, level in enumerate(levels, 1):
            print(f"{i}. {level}")
        
        level_idx = int(input("Opción: ")) - 1
        selected_level = levels[level_idx]
        
        print(Fore.YELLOW + "\nSeleccione la TIPOLOGÍA:")
        typologies = self.get_typologies(selected_design)
        for i, typology in enumerate(typologies, 1):
            print(f"{i}. {typology}")
        
        typology_idx = int(input("Opción: ")) - 1
        selected_typology = typologies[typology_idx]
        
        template = self.get_template(selected_design, selected_level, selected_typology)
        if template:
            print(Fore.GREEN + f"\nPlantilla seleccionada: {template.name} (ID: {template.url_id})")
            return template
        else:
            raise ValueError("No se encontró la plantilla seleccionada")
    
    def get_template_by_id(self, template_id: str) -> Optional[CourseTemplate]:
        """Get template by ID."""
        for template in self.templates:
            if template.url_id == template_id:
                return template
        return None
    
    def list_templates(self) -> None:
        """List all available templates."""
        print(Fore.CYAN + "\n📋 Plantillas disponibles:")
        for i, template in enumerate(self.templates, 1):
            print(f"{i}. {template}")
    
    def validate_template(self, template_id: str) -> bool:
        """Validate if template exists."""
        return self.get_template_by_id(template_id) is not None
    
    def validate_template_in_canvas(self, template_id: str) -> bool:
        """Validate if template exists and is accessible in Canvas."""
        try:
            from utils.api_client import api_client
            
            response = api_client.get(f"courses/{template_id}", operation="Validate Template in Canvas")
            if response:
                print(Fore.GREEN + f"✅ Plantilla {template_id} válida en Canvas: {response.get('name', 'Unknown')}")
                return True
            else:
                print(Fore.RED + f"❌ Plantilla {template_id} no encontrada en Canvas")
                return False
        except Exception as e:
            print(Fore.RED + f"❌ Error validando plantilla en Canvas: {e}")
            return False
    
    def find_working_template(self) -> Optional[CourseTemplate]:
        """Find a template that is accessible in Canvas."""
        print(Fore.BLUE + "🔍 Buscando plantillas funcionales en Canvas...")
        
        for template in self.templates:
            try:
                from utils.api_client import api_client
                response = api_client.get(f"courses/{template.url_id}", operation="Test Template Access")
                if response:
                    print(Fore.GREEN + f"✅ Plantilla funcional encontrada: {template.name} (ID: {template.url_id})")
                    return template
            except Exception:
                continue
        
        print(Fore.RED + "❌ No se encontraron plantillas funcionales en Canvas")
        return None
