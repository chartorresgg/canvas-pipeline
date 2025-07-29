"""
Helper utilities for Canvas LMS Automation Project.
Provides common utility functions for file handling, data processing, and formatting.
"""

import os
import sys
import json
import csv
from typing import Any, Dict, List, Optional, Union
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
from colorama import Fore, Style


def get_project_root() -> Path:
    """Get the project root directory."""
    return Path(__file__).parent.parent


def ensure_directory(path: str) -> bool:
    """
    Ensure a directory exists, create if it doesn't.
    
    Args:
        path: Directory path
        
    Returns:
        True if directory exists or was created successfully
    """
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except Exception:
        return False


def get_file_extension(file_path: str) -> str:
    """Get file extension from path."""
    return Path(file_path).suffix.lower()


def is_excel_file(file_path: str) -> bool:
    """Check if file is an Excel file."""
    return get_file_extension(file_path) in ['.xlsx', '.xls']


def is_csv_file(file_path: str) -> bool:
    """Check if file is a CSV file."""
    return get_file_extension(file_path) == '.csv'


def load_excel_data(file_path: str, sheet_name: Optional[str] = None) -> pd.DataFrame:
    """
    Load data from Excel file.
    
    Args:
        file_path: Path to Excel file
        sheet_name: Name of sheet to load (optional)
        
    Returns:
        DataFrame with loaded data
    """
    try:
        if sheet_name:
            return pd.read_excel(file_path, sheet_name=sheet_name)
        else:
            return pd.read_excel(file_path)
    except Exception as e:
        raise ValueError(f"Error loading Excel file {file_path}: {e}")


def load_csv_data(file_path: str, encoding: str = 'utf-8') -> pd.DataFrame:
    """
    Load data from CSV file.
    
    Args:
        file_path: Path to CSV file
        encoding: File encoding
        
    Returns:
        DataFrame with loaded data
    """
    try:
        return pd.read_csv(file_path, encoding=encoding)
    except Exception as e:
        raise ValueError(f"Error loading CSV file {file_path}: {e}")


def save_data_to_excel(data: Union[pd.DataFrame, List[Dict]], file_path: str, sheet_name: str = "Sheet1") -> bool:
    """
    Save data to Excel file.
    
    Args:
        data: DataFrame or list of dictionaries to save
        file_path: Output file path
        sheet_name: Sheet name
        
    Returns:
        True if successful
    """
    try:
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data
        
        df.to_excel(file_path, sheet_name=sheet_name, index=False)
        return True
    except Exception as e:
        print(Fore.RED + f"Error saving to Excel: {e}")
        return False


def save_data_to_csv(data: Union[pd.DataFrame, List[Dict]], file_path: str, encoding: str = 'utf-8') -> bool:
    """
    Save data to CSV file.
    
    Args:
        data: DataFrame or list of dictionaries to save
        file_path: Output file path
        encoding: File encoding
        
    Returns:
        True if successful
    """
    try:
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data
        
        df.to_csv(file_path, index=False, encoding=encoding)
        return True
    except Exception as e:
        print(Fore.RED + f"Error saving to CSV: {e}")
        return False


def format_datetime(dt: datetime, format_str: str = "%Y-%m-%d %H:%M:%S") -> str:
    """
    Format datetime object to string.
    
    Args:
        dt: Datetime object
        format_str: Format string
        
    Returns:
        Formatted datetime string
    """
    if dt is None:
        return ""
    return dt.strftime(format_str)


def parse_datetime(date_str: str, format_str: str = "%Y-%m-%d %H:%M:%S") -> Optional[datetime]:
    """
    Parse datetime string to datetime object.
    
    Args:
        date_str: Date string
        format_str: Format string
        
    Returns:
        Datetime object or None if parsing fails
    """
    if not date_str:
        return None
    
    try:
        return datetime.strptime(date_str, format_str)
    except ValueError:
        return None


def generate_timestamp() -> str:
    """Generate current timestamp string."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def create_backup_filename(original_path: str, suffix: str = "_backup") -> str:
    """
    Create backup filename with timestamp.
    
    Args:
        original_path: Original file path
        suffix: Suffix to add before extension
        
    Returns:
        Backup filename
    """
    path = Path(original_path)
    timestamp = generate_timestamp()
    return str(path.parent / f"{path.stem}{suffix}_{timestamp}{path.suffix}")


def backup_file(file_path: str) -> Optional[str]:
    """
    Create backup of a file.
    
    Args:
        file_path: Path to file to backup
        
    Returns:
        Path to backup file or None if failed
    """
    try:
        if not os.path.exists(file_path):
            return None
        
        backup_path = create_backup_filename(file_path)
        import shutil
        shutil.copy2(file_path, backup_path)
        return backup_path
    except Exception as e:
        print(Fore.RED + f"Error creating backup: {e}")
        return None


def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Clean DataFrame by removing empty rows and columns.
    
    Args:
        df: DataFrame to clean
        
    Returns:
        Cleaned DataFrame
    """
    # Remove completely empty rows
    df = df.dropna(how='all')
    
    # Remove completely empty columns
    df = df.dropna(axis=1, how='all')
    
    # Strip whitespace from string columns
    for col in df.select_dtypes(include=['object']):
        df[col] = df[col].astype(str).str.strip()
    
    return df


def validate_dataframe_columns(df: pd.DataFrame, required_columns: List[str]) -> List[str]:
    """
    Validate that DataFrame has required columns.
    
    Args:
        df: DataFrame to validate
        required_columns: List of required column names
        
    Returns:
        List of missing columns
    """
    missing_columns = []
    for col in required_columns:
        if col not in df.columns:
            missing_columns.append(col)
    
    return missing_columns


def print_progress(current: int, total: int, operation: str = "Procesando"):
    """
    Print progress bar.
    
    Args:
        current: Current item number
        total: Total number of items
        operation: Operation description
    """
    if total == 0:
        return
    
    percentage = (current / total) * 100
    bar_length = 30
    filled_length = int(bar_length * current // total)
    bar = '█' * filled_length + '░' * (bar_length - filled_length)
    
    print(f"\r{Fore.BLUE}{operation}: {bar} {percentage:.1f}% ({current}/{total})", end='', flush=True)
    
    if current == total:
        print()  # New line when complete


def format_file_size(size_bytes: int) -> str:
    """
    Format file size in human readable format.
    
    Args:
        size_bytes: Size in bytes
        
    Returns:
        Formatted size string
    """
    if size_bytes == 0:
        return "0B"
    
    size_names = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while size_bytes >= 1024 and i < len(size_names) - 1:
        size_bytes /= 1024.0
        i += 1
    
    return f"{size_bytes:.1f}{size_names[i]}"


def get_file_info(file_path: str) -> Dict[str, Any]:
    """
    Get file information.
    
    Args:
        file_path: Path to file
        
    Returns:
        Dictionary with file information
    """
    try:
        stat = os.stat(file_path)
        return {
            'size': format_file_size(stat.st_size),
            'size_bytes': stat.st_size,
            'modified': datetime.fromtimestamp(stat.st_mtime),
            'created': datetime.fromtimestamp(stat.st_ctime),
            'extension': get_file_extension(file_path)
        }
    except Exception:
        return {}


def safe_filename(filename: str) -> str:
    """
    Convert filename to safe version.
    
    Args:
        filename: Original filename
        
    Returns:
        Safe filename
    """
    import re
    # Remove or replace unsafe characters
    safe = re.sub(r'[<>:"/\\|?*]', '_', filename)
    # Remove leading/trailing spaces and dots
    safe = safe.strip('. ')
    return safe


def create_log_filename(operation: str, extension: str = ".log") -> str:
    """
    Create log filename with timestamp.
    
    Args:
        operation: Operation name
        extension: File extension
        
    Returns:
        Log filename
    """
    timestamp = generate_timestamp()
    safe_operation = safe_filename(operation)
    return f"{safe_operation}_{timestamp}{extension}"


def merge_dataframes(dfs: List[pd.DataFrame], on_column: Optional[str] = None) -> pd.DataFrame:
    """
    Merge multiple DataFrames.
    
    Args:
        dfs: List of DataFrames to merge
        on_column: Column to merge on (optional)
        
    Returns:
        Merged DataFrame
    """
    if not dfs:
        return pd.DataFrame()
    
    if len(dfs) == 1:
        return dfs[0]
    
    result = dfs[0]
    for df in dfs[1:]:
        if on_column and on_column in result.columns and on_column in df.columns:
            result = result.merge(df, on=on_column, how='outer')
        else:
            result = pd.concat([result, df], ignore_index=True)
    
    return result 