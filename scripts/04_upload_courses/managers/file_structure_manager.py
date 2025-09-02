"""
File structure manager for handling file organization and structure correction.
"""

import os
import sys
import re
from typing import Dict, List, Optional
from colorama import Fore

from models.file_structure import FileStructure
from local_utils.file_utils import FileUtils


class FileStructureManager:
    """Manages file structure operations and corrections."""
    
    def __init__(self, base_path: str):
        """Initialize file structure manager."""
        self.base_path = base_path
        self.file_structure = FileStructure(base_path=base_path)
    
    def extract_and_prepare(self, zip_path: str, extract_to: str) -> str:
        """Extract ZIP and prepare file structure."""
        try:
            # Clean temp folder if exists
            FileUtils.clean_temp_folder(extract_to)
            
            # Extract ZIP
            FileUtils.extract_zip(zip_path, extract_to)
            
            # Find and correct structure
            archivos_path = self.correct_file_structure(extract_to)
            
            return archivos_path
            
        except Exception as e:
            raise Exception(f"Error al preparar estructura de archivos: {e}")
    
    def correct_file_structure(self, base_folder: str) -> str:
        """Correct file structure and return path to '1. Archivos' folder."""
        print(Fore.YELLOW + "\n🔧 Verificando y corrigiendo estructura de carpetas...")
        
        # Find the '1. Archivos' folder
        archivos_path = self._find_and_rename_archivos_folder(base_folder)
        
        # Correct subfolder names
        self._correct_subfolder_names(archivos_path)
        
        # Rename PDF files in material fundamental
        self._rename_material_fundamental_files(archivos_path)
        
        # Rename PDF files in complementos
        self._rename_complementos_files(archivos_path)
        
        return archivos_path
    
    def _find_and_rename_archivos_folder(self, base_folder: str) -> str:
        """Find and rename the '1. Archivos' folder."""
        # Look for folder starting with "1" and containing "archivo"
        carpeta_1archivos_real = None
        for carpeta in os.listdir(base_folder):
            if carpeta.lower().startswith("1") and "archivo" in carpeta.lower():
                carpeta_1archivos_real = os.path.join(base_folder, carpeta)
                break
        
        if not carpeta_1archivos_real:
            raise FileNotFoundError("❌ No se encontró la carpeta tipo '1. Archivos'.")
        
        ruta_1archivos = os.path.join(base_folder, "1. Archivos")
        if carpeta_1archivos_real != ruta_1archivos:
            os.rename(carpeta_1archivos_real, ruta_1archivos)
            print(Fore.GREEN + f"✅ Carpeta renombrada a: {ruta_1archivos}")
        else:
            print(Fore.CYAN + "ℹ Carpeta '1. Archivos' ya tiene el nombre correcto.")
        
        return ruta_1archivos
    
    def _correct_subfolder_names(self, archivos_path: str) -> None:
        """Correct subfolder names according to standard mapping."""
        nombres_correctos = {
            "presentacion": "1. Presentación",
            "materialfundamental": "2. Material fundamental",
            "materialdetrabajo": "3. Material de trabajo",
            "complemento": "4. Complementos",
            "complementaria": "4. Complementos",
            "complementarias": "4. Complementos",
            "cierre": "5. Cierre",
            "presentación": "1. Presentación"
        }
        
        for subcarpeta in os.listdir(archivos_path):
            ruta_actual = os.path.join(archivos_path, subcarpeta)
            if not os.path.isdir(ruta_actual):
                continue
            
            nombre_limpio = subcarpeta.lower().replace(" ", "").replace("_", "").replace(".", "")
            for clave, nombre_correcto in nombres_correctos.items():
                if clave in nombre_limpio:
                    ruta_nueva = os.path.join(archivos_path, nombre_correcto)
                    if ruta_actual != ruta_nueva:
                        os.rename(ruta_actual, ruta_nueva)
                        print(Fore.GREEN + f"🔄 Subcarpeta '{subcarpeta}' → '{nombre_correcto}'")
                    break
            else:
                print(Fore.YELLOW + f"⚠ Subcarpeta no reconocida: {subcarpeta}")
    
    def _rename_material_fundamental_files(self, archivos_path: str) -> None:
        """Rename PDF files in '2. Material fundamental' folder."""
        ruta_matfund = os.path.join(archivos_path, "2. Material fundamental")
        if not os.path.isdir(ruta_matfund):
            print(Fore.YELLOW + "⚠ No existe carpeta '2. Material fundamental'. Omitiendo renombramiento de archivos.")
            return
        
        print(Fore.YELLOW + "\n📂 Renombrando archivos PDF en '2. Material fundamental'...")
        
        for archivo in os.listdir(ruta_matfund):
            if not FileUtils.is_pdf_file(archivo):
                continue
            
            # Extract unit number
            unidad = FileUtils.extract_unit_number(archivo)
            if not unidad:
                print(Fore.RED + f"❌ No se detectó unidad en: {archivo}")
                continue
            
            # Detect file type
            tipo = FileUtils.detect_file_type(archivo)
            if tipo == "Desconocido":
                print(Fore.YELLOW + f"⚠ Tipo no reconocido para archivo: {archivo}")
                continue
            
            # Generate new filename
            nombre_nuevo = FileUtils.generate_standard_filename(unidad, tipo, ".pdf")
            ruta_actual = os.path.join(ruta_matfund, archivo)
            ruta_nueva = os.path.join(ruta_matfund, nombre_nuevo)
            
            if ruta_actual != ruta_nueva:
                os.rename(ruta_actual, ruta_nueva)
                print(Fore.GREEN + f"🔄 '{archivo}' → '{nombre_nuevo}'")
            else:
                print(Fore.CYAN + f"ℹ '{archivo}' ya tiene el nombre correcto.")
    
    def _rename_complementos_files(self, archivos_path: str) -> None:
        """Rename PDF files in '4. Complementos' folder."""
        ruta_complementos = os.path.join(archivos_path, "4. Complementos")
        if not os.path.isdir(ruta_complementos):
            print(Fore.YELLOW + "⚠ No existe carpeta '4. Complementos'. Omitiendo renombramiento de archivos.")
            return
        
        print(Fore.YELLOW + "\n📂 Renombrando archivos PDF en '4. Complementos'...")
        
        for archivo in os.listdir(ruta_complementos):
            if not FileUtils.is_pdf_file(archivo):
                continue
            
            # Extract unit number
            unidad = FileUtils.extract_unit_number(archivo)
            if not unidad:
                print(Fore.RED + f"❌ No se detectó unidad en: {archivo}")
                continue
            
            # Generate new filename
            nombre_nuevo = FileUtils.generate_standard_filename(unidad, "Lectura_Complementaria", ".pdf")
            ruta_actual = os.path.join(ruta_complementos, archivo)
            ruta_nueva = os.path.join(ruta_complementos, nombre_nuevo)
            
            if ruta_actual != ruta_nueva:
                os.rename(ruta_actual, ruta_nueva)
                print(Fore.GREEN + f"🔄 '{archivo}' → '{nombre_nuevo}'")
            else:
                print(Fore.CYAN + f"ℹ '{archivo}' ya tiene el nombre correcto.")
    
    def get_all_files(self, archivos_path: str) -> List[str]:
        """Get all files in the archivos folder."""
        return FileUtils.get_all_files(archivos_path)
    
    def create_file_structure(self, archivos_path: str, uploaded_files: Dict[str, int]) -> FileStructure:
        """Create file structure from uploaded files."""
        self.file_structure = FileStructure(base_path=archivos_path)
        
        for relative_path, file_id in uploaded_files.items():
            self.file_structure.add_file(relative_path, file_id)
        
        return self.file_structure
    
    def get_file_structure(self) -> FileStructure:
        """Get current file structure."""
        return self.file_structure
    
    def validate_structure(self, archivos_path: str) -> bool:
        """Validate that the file structure is correct."""
        required_folders = [
            "1. Presentación",
            "2. Material fundamental", 
            "3. Material de trabajo",
            "4. Complementos",
            "5. Cierre"
        ]
        
        for folder in required_folders:
            folder_path = os.path.join(archivos_path, folder)
            if not os.path.isdir(folder_path):
                print(Fore.YELLOW + f"⚠ Carpeta requerida no encontrada: {folder}")
                return False
        
        print(Fore.GREEN + "✅ Estructura de archivos válida")
        return True
