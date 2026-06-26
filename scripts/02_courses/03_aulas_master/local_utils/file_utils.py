"""
File utilities for course upload operations.
Handles file operations, ZIP extraction, and file structure management.
"""

import os
import zipfile
import shutil
import re
import unicodedata
from typing import List, Dict, Optional
from colorama import Fore


class FileUtils:
    """Utility class for file operations."""
    
    @staticmethod
    def extract_zip(zip_path: str, extract_to: str) -> None:
        """Extract ZIP file to specified directory."""
        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(extract_to)
            print(Fore.GREEN + f'✅ ZIP extraído en: {extract_to}')
        except Exception as e:
            raise Exception(f"Error al extraer ZIP: {e}")
    
    @staticmethod
    def clean_temp_folder(folder_path: str) -> None:
        """Clean temporary folder if it exists."""
        if os.path.exists(folder_path):
            shutil.rmtree(folder_path)
            print(Fore.YELLOW + f"🗑️  Carpeta temporal limpiada: {folder_path}")
    
    @staticmethod
    def find_archivos_folder(base_folder: str) -> str:
        """Find the '1. Archivos' folder in the extracted content."""
        for root, dirs, files in os.walk(base_folder):
            if "1. Archivos" in dirs:
                return os.path.join(root, "1. Archivos")
        raise FileNotFoundError("No se encontró la carpeta '1. Archivos'.")
    
    @staticmethod
    def normalize_text(text: str) -> str:
        """Normalize text by removing accents and special characters."""
        text = str(text).lower()
        text = unicodedata.normalize('NFD', text)
        text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
        text = text.replace("_", "").replace("-", "").replace(" ", "")
        return text
    
    @staticmethod
    def get_all_files(folder_path: str) -> List[str]:
        """Get all files in a folder recursively."""
        files = []
        for root, dirs, filenames in os.walk(folder_path):
            for filename in filenames:
                full_path = os.path.join(root, filename)
                files.append(full_path)
        return files
    
    @staticmethod
    def get_relative_path(full_path: str, base_path: str) -> str:
        """Get relative path from base path."""
        return os.path.relpath(full_path, base_path).replace("\\", "/")
    
    @staticmethod
    def validate_file_exists(file_path: str, description: str = "archivo") -> None:
        """Validate that a file exists."""
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"❌ No se encontró el {description}: {file_path}")
    
    @staticmethod
    def validate_folder_exists(folder_path: str, description: str = "carpeta") -> None:
        """Validate that a folder exists."""
        if not os.path.isdir(folder_path):
            raise FileNotFoundError(f"❌ No se encontró la {description}: {folder_path}")
    
    @staticmethod
    def get_file_size(file_path: str) -> int:
        """Get file size in bytes."""
        return os.path.getsize(file_path)
    
    @staticmethod
    def get_file_extension(file_path: str) -> str:
        """Get file extension."""
        return os.path.splitext(file_path)[1].lower()
    
    @staticmethod
    def is_pdf_file(file_path: str) -> bool:
        """Check if file is a PDF."""
        return FileUtils.get_file_extension(file_path) == '.pdf'
    
    @staticmethod
    def is_html_file(file_path: str) -> bool:
        """Check if file is an HTML file."""
        return FileUtils.get_file_extension(file_path) == '.html'
    
    @staticmethod
    def extract_unit_number(filename: str) -> Optional[int]:
        """Extract unit number from filename."""
        match = re.search(r'u\s?(\d)', filename.lower()) or re.search(r'unidad\s?(\d)', filename.lower())
        return int(match.group(1)) if match else None
    
    @staticmethod
    def detect_file_type(filename: str) -> str:
        """Detect file type based on filename."""
        filename_lower = filename.lower()
        
        if "material" in filename_lower and "fundamental" in filename_lower:
            return "Material_Fundamental"
        elif "lectura" in filename_lower:
            return "Lectura_Fundamental"
        elif "formativa" in filename_lower:
            return "Actividad_Formativa"
        elif "sumativa" in filename_lower:
            return "Actividad_Sumativa"
        elif "actividad" in filename_lower:
            return "Actividad"
        else:
            return "Desconocido"
    
    @staticmethod
    def generate_standard_filename(unit_number: int, file_type: str, extension: str = ".pdf") -> str:
        """Generate standard filename for course files."""
        return f"U{unit_number}_{file_type}{extension}"
    
    @staticmethod
    def create_folder_if_not_exists(folder_path: str) -> None:
        """Create folder if it doesn't exist."""
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
            print(Fore.CYAN + f"📁 Carpeta creada: {folder_path}")
    
    @staticmethod
    def copy_file(source: str, destination: str) -> None:
        """Copy file from source to destination."""
        try:
            shutil.copy2(source, destination)
            print(Fore.GREEN + f"📋 Archivo copiado: {os.path.basename(source)}")
        except Exception as e:
            raise Exception(f"Error al copiar archivo {source}: {e}")
    
    @staticmethod
    def move_file(source: str, destination: str) -> None:
        """Move file from source to destination."""
        try:
            shutil.move(source, destination)
            print(Fore.GREEN + f"📋 Archivo movido: {os.path.basename(source)}")
        except Exception as e:
            raise Exception(f"Error al mover archivo {source}: {e}")
