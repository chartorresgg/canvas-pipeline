"""
Configuration for course templates and their settings.
"""

from typing import Dict, List, Any


class TemplatesConfig:
    """Configuration for course templates."""
    
    # Standard template folder names mapping
    FOLDER_MAPPING = {
        "presentacion": "1. Presentación",
        "materialfundamental": "2. Material fundamental", 
        "materialdetrabajo": "3. Material de trabajo",
        "complemento": "4. Complementos",
        "complementaria": "4. Complementos",
        "complementarias": "4. Complementos",
        "cierre": "5. Cierre",
        "presentación": "1. Presentación"
    }
    
    # File type mapping for material fundamental
    FILE_TYPE_MAPPING = {
        "material_fundamental": "Material_Fundamental",
        "lectura_fundamental": "Lectura_Fundamental", 
        "actividad_formativa": "Actividad_Formativa",
        "actividad_sumativa": "Actividad_Sumativa",
        "actividad": "Actividad"
    }
    
    # PDF to activity mapping
    PDF_ACTIVITY_MAPPING = {
        "U1_Actividad_Formativa.pdf": [
            "Unidad 1 - Actividad formativa",
            "Unidad 1 - Actividad formativa - Semana 2 a 7"
        ],
        "U2_Actividad_Sumativa.pdf": [
            "Unidad 2 - Actividad de entrega 1"
        ],
        "U3_Actividad_Formativa.pdf": [
            "Unidad 3 - Actividad formativa"
        ],
        "U3_Actividad_Sumativa.pdf": [
            "Unidad 3 - Actividad de entrega 1"
        ],
        "U4_Actividad_Sumativa.pdf": [
            "Unidad 4 - Actividad de entrega 2",
            "Unidad 4 - Actividad de entrega final"
        ]
    }
    
    # Image codes for different file types
    IMAGE_CODES = {
        "material_fundamental": "013INF00",
        "lectura_fundamental": "02LF0{unit}",
        "actividad_formativa": "04AF0{unit}",
        "actividad_sumativa": {
            2: "03AE01",
            4: "03AE02"
        },
        "complementary": "00LC0{unit}",
        "material_trabajo": "05MT0{unit}"
    }
    
    # Required folders for validation
    REQUIRED_FOLDERS = [
        "1. Presentación",
        "2. Material fundamental", 
        "3. Material de trabajo",
        "4. Complementos",
        "5. Cierre"
    ]
    
    # Excel sheet configurations
    EXCEL_CONFIG = {
        "template_sheet": "Sheet1",  # Default sheet for templates
        "front_sheet": "Cargar",     # Sheet for front page content
        "columns": {
            "template_id": "ID URL DE LA PLANTILLA",
            "template_name": "NOMBRE DE LA PLANTILLA",
            "design": "DISEÑO INSTRUCCIONAL",
            "level": "NIVEL DE FORMACIÓN",
            "typology": "TIPOLOGÍA"
        }
    }
    
    # Page URL mappings
    PAGE_URLS = {
        "presentation": "inicio-presentacion",
        "closure": "cierre-retroalimentacion",
        "material_trabajo": "material-de-trabajo",
        "complementary": "unidad-{unit}-complementario",
        "material_fundamental": "unidad-{unit}-material-fundamental",
        "front": "front-del-curso"
    }
    
    @classmethod
    def get_image_code(cls, file_type: str, unit: int = None) -> str:
        """Get image code for file type and unit."""
        if file_type in cls.IMAGE_CODES:
            code = cls.IMAGE_CODES[file_type]
            if isinstance(code, dict):
                return code.get(unit, "")
            elif "{unit}" in code:
                return code.format(unit=unit)
            else:
                return code
        return ""
    
    @classmethod
    def get_page_url(cls, page_type: str, unit: int = None) -> str:
        """Get page URL for page type and unit."""
        if page_type in cls.PAGE_URLS:
            url = cls.PAGE_URLS[page_type]
            if "{unit}" in url and unit:
                return url.format(unit=unit)
            return url
        return ""
    
    @classmethod
    def validate_folder_structure(cls, folders: List[str]) -> bool:
        """Validate that all required folders are present."""
        return all(folder in folders for folder in cls.REQUIRED_FOLDERS)
    
    @classmethod
    def get_pdf_activities(cls, pdf_name: str) -> List[str]:
        """Get activities for a specific PDF."""
        return cls.PDF_ACTIVITY_MAPPING.get(pdf_name, [])
    
    @classmethod
    def normalize_folder_name(cls, folder_name: str) -> str:
        """Normalize folder name according to standard mapping."""
        clean_name = folder_name.lower().replace(" ", "").replace("_", "").replace(".", "")
        
        for key, value in cls.FOLDER_MAPPING.items():
            if key in clean_name:
                return value
        
        return folder_name
