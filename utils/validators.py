"""
Validation utilities for Canvas LMS Automation Project.
Provides input validation and data sanitization functions.
"""

import os
import re
from typing import Any, Dict, List, Optional, Union
from datetime import datetime
from colorama import Fore


class ValidationError(Exception):
    """Custom exception for validation errors."""
    pass


def validate_file_path(file_path: str, file_type: str = "file") -> bool:
    """
    Validate if a file path exists and is accessible.
    
    Args:
        file_path: Path to the file
        file_type: Type of file ("file", "directory", "excel", "csv")
        
    Returns:
        True if valid, raises ValidationError otherwise
    """
    if not file_path:
        raise ValidationError("Ruta de archivo no puede estar vacía")
    
    if not os.path.exists(file_path):
        raise ValidationError(f"El archivo no existe: {file_path}")
    
    if file_type == "file" and not os.path.isfile(file_path):
        raise ValidationError(f"La ruta no es un archivo: {file_path}")
    
    if file_type == "directory" and not os.path.isdir(file_path):
        raise ValidationError(f"La ruta no es un directorio: {file_path}")
    
    if file_type == "excel":
        if not file_path.lower().endswith(('.xlsx', '.xls')):
            raise ValidationError(f"El archivo debe ser Excel (.xlsx o .xls): {file_path}")
    
    if file_type == "csv":
        if not file_path.lower().endswith('.csv'):
            raise ValidationError(f"El archivo debe ser CSV: {file_path}")
    
    return True


def validate_canvas_id(canvas_id: Any, id_type: str = "course") -> int:
    """
    Validate and convert Canvas ID to integer.
    
    Args:
        canvas_id: Canvas ID to validate
        id_type: Type of ID ("course", "user", "assignment", etc.)
        
    Returns:
        Validated integer ID
        
    Raises:
        ValidationError: If ID is invalid
    """
    try:
        id_int = int(canvas_id)
        if id_int <= 0:
            raise ValidationError(f"ID de {id_type} debe ser un número positivo")
        return id_int
    except (ValueError, TypeError):
        raise ValidationError(f"ID de {id_type} debe ser un número válido: {canvas_id}")


def validate_email(email: str) -> bool:
    """
    Validate email format.
    
    Args:
        email: Email address to validate
        
    Returns:
        True if valid email format
    """
    if not email:
        return False
    
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))


def validate_date_string(date_str: str, date_format: str = "%Y-%m-%d") -> bool:
    """
    Validate date string format.
    
    Args:
        date_str: Date string to validate
        date_format: Expected date format
        
    Returns:
        True if valid date format
    """
    if not date_str:
        return False
    
    try:
        datetime.strptime(date_str, date_format)
        return True
    except ValueError:
        return False


def validate_course_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate course creation/update data.
    
    Args:
        data: Course data dictionary
        
    Returns:
        Validated and sanitized data dictionary
        
    Raises:
        ValidationError: If data is invalid
    """
    validated_data = {}
    
    # Required fields
    if 'name' not in data or not data['name'].strip():
        raise ValidationError("Nombre del curso es requerido")
    validated_data['name'] = data['name'].strip()
    
    if 'course_code' not in data or not data['course_code'].strip():
        raise ValidationError("Código del curso es requerido")
    validated_data['course_code'] = data['course_code'].strip()
    
    # Optional fields with validation
    if 'sis_course_id' in data and data['sis_course_id']:
        validated_data['sis_course_id'] = str(data['sis_course_id'])[:25]  # Canvas limit
    
    if 'account_id' in data:
        validated_data['account_id'] = validate_canvas_id(data['account_id'], "account")
    
    if 'term_id' in data:
        validated_data['term_id'] = validate_canvas_id(data['term_id'], "term")
    
    return validated_data


def validate_user_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate user creation/update data.
    
    Args:
        data: User data dictionary
        
    Returns:
        Validated and sanitized data dictionary
        
    Raises:
        ValidationError: If data is invalid
    """
    validated_data = {}
    
    # Required fields
    if 'name' not in data or not data['name'].strip():
        raise ValidationError("Nombre del usuario es requerido")
    validated_data['name'] = data['name'].strip()
    
    if 'short_name' not in data or not data['short_name'].strip():
        raise ValidationError("Nombre corto del usuario es requerido")
    validated_data['short_name'] = data['short_name'].strip()
    
    if 'sortable_name' not in data or not data['sortable_name'].strip():
        raise ValidationError("Nombre ordenable del usuario es requerido")
    validated_data['sortable_name'] = data['sortable_name'].strip()
    
    # Optional fields with validation
    if 'email' in data and data['email']:
        if not validate_email(data['email']):
            raise ValidationError(f"Email inválido: {data['email']}")
        validated_data['email'] = data['email'].strip()
    
    if 'sis_user_id' in data and data['sis_user_id']:
        validated_data['sis_user_id'] = str(data['sis_user_id'])
    
    return validated_data


def validate_enrollment_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate enrollment data.
    
    Args:
        data: Enrollment data dictionary
        
    Returns:
        Validated and sanitized data dictionary
        
    Raises:
        ValidationError: If data is invalid
    """
    validated_data = {}
    
    # Required fields
    if 'user_id' not in data:
        raise ValidationError("ID de usuario es requerido")
    validated_data['user_id'] = validate_canvas_id(data['user_id'], "user")
    
    if 'course_id' not in data:
        raise ValidationError("ID de curso es requerido")
    validated_data['course_id'] = validate_canvas_id(data['course_id'], "course")
    
    # Enrollment type validation
    valid_types = ['StudentEnrollment', 'TeacherEnrollment', 'TaEnrollment', 'DesignerEnrollment', 'ObserverEnrollment']
    enrollment_type = data.get('type', 'StudentEnrollment')
    if enrollment_type not in valid_types:
        raise ValidationError(f"Tipo de matriculación inválido: {enrollment_type}")
    validated_data['type'] = enrollment_type
    
    return validated_data


def sanitize_string(value: Any, max_length: Optional[int] = None) -> str:
    """
    Sanitize string value.
    
    Args:
        value: Value to sanitize
        max_length: Maximum length allowed
        
    Returns:
        Sanitized string
    """
    if value is None:
        return ""
    
    # Convert to string and strip whitespace
    sanitized = str(value).strip()
    
    # Remove special characters that might cause issues
    sanitized = re.sub(r'[<>"\']', '', sanitized)
    
    # Truncate if max_length is specified
    if max_length and len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
    
    return sanitized


def validate_api_response(response: Dict[str, Any], expected_keys: List[str] = None) -> bool:
    """
    Validate API response structure.
    
    Args:
        response: API response dictionary
        expected_keys: List of expected keys in response
        
    Returns:
        True if response is valid
        
    Raises:
        ValidationError: If response is invalid
    """
    if not isinstance(response, dict):
        raise ValidationError("Respuesta de API debe ser un diccionario")
    
    if expected_keys:
        missing_keys = [key for key in expected_keys if key not in response]
        if missing_keys:
            raise ValidationError(f"Respuesta de API falta claves requeridas: {missing_keys}")
    
    return True


def print_validation_errors(errors: List[str], operation: str = "Validación"):
    """
    Print validation errors in a formatted way.
    
    Args:
        errors: List of error messages
        operation: Name of the operation being validated
    """
    if errors:
        print(Fore.RED + f"\n❌ {operation} - Errores encontrados:")
        for i, error in enumerate(errors, 1):
            print(Fore.RED + f"   {i}. {error}")
        print()  # Empty line for spacing 