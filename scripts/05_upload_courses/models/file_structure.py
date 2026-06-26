"""
File structure model for managing file organization and naming conventions.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
import os


@dataclass
class FileStructure:
    """Represents the file structure for course content."""
    
    base_path: str
    files: Dict[str, int] = field(default_factory=dict)  # relative_path -> file_id
    folders: List[str] = field(default_factory=list)
    
    # Standard folder names mapping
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
    
    def add_file(self, relative_path: str, file_id: int) -> None:
        """Add a file to the structure."""
        self.files[relative_path] = file_id
    
    def get_file_id(self, relative_path: str) -> Optional[int]:
        """Get file ID by relative path."""
        return self.files.get(relative_path)
    
    def get_files_by_folder(self, folder_name: str) -> Dict[str, int]:
        """Get all files in a specific folder."""
        return {
            path: file_id 
            for path, file_id in self.files.items() 
            if path.startswith(folder_name)
        }
    
    def get_files_by_pattern(self, pattern: str) -> Dict[str, int]:
        """Get files matching a pattern."""
        return {
            path: file_id 
            for path, file_id in self.files.items() 
            if pattern in path
        }
    
    def normalize_folder_name(self, folder_name: str) -> str:
        """Normalize folder name according to standard mapping."""
        clean_name = folder_name.lower().replace(" ", "").replace("_", "").replace(".", "")
        
        for key, value in self.FOLDER_MAPPING.items():
            if key in clean_name:
                return value
        
        return folder_name
    
    def get_unit_files(self, unit_number: int) -> Dict[str, int]:
        """Get all files for a specific unit."""
        return {
            path: file_id 
            for path, file_id in self.files.items() 
            if f"U{unit_number}_" in os.path.basename(path)
        }
    
    def __str__(self) -> str:
        return f"FileStructure(base_path='{self.base_path}', files={len(self.files)}, folders={len(self.folders)})"
