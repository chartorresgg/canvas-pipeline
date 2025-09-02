"""
Upload configuration model for managing upload settings and parameters.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any
import os


@dataclass
class UploadConfig:
    """Configuration for course upload operations."""
    
    # File paths
    zip_file_path: str
    temp_extract_folder: str
    template_excel_path: str
    front_excel_path: str
    front_html_path: str
    
    # Course settings
    course_name: str
    template_id: str
    account_id: int = 1
    
    # API settings
    api_url: str = "https://poli.instructure.com/api/v1/"
    
    # File processing settings
    base_path: str = r'C:\Users\ceguzman\Documents'
    
    @classmethod
    def from_user_input(cls, zip_name: str, course_name: str, template_id: str) -> 'UploadConfig':
        """Create configuration from user input."""
        base_path = r'C:\Users\ceguzman\Documents'
        zip_file_path = os.path.join(base_path, f"{zip_name}.zip")
        temp_extract_folder = os.path.join(base_path, f"{zip_name}_temp")
        
        # Template paths
        template_excel_path = r'C:\Users\ceguzman\OneDrive - Politécnico Grancolombiano (1)\1 - Engineer Sytems\Programmer\2 - Python\00_scripts_apicanvas\scripts\04_upload_courses\templates_aulasmaster.xlsx'
        front_excel_path = r'C:\Users\ceguzman\OneDrive - Politécnico Grancolombiano (1)\1 - Engineer Sytems\Programmer\2 - Python\00_scripts_apicanvas\scripts\04_upload_courses\GM_ESC562.xlsx'
        front_html_path = r'C:\Users\ceguzman\OneDrive - Politécnico Grancolombiano (1)\1 - Engineer Sytems\Programmer\2 - Python\00_scripts_apicanvas\scripts\04_upload_courses\course_front.html'
        
        return cls(
            zip_file_path=zip_file_path,
            temp_extract_folder=temp_extract_folder,
            template_excel_path=template_excel_path,
            front_excel_path=front_excel_path,
            front_html_path=front_html_path,
            course_name=course_name,
            template_id=template_id
        )
    
    def validate(self) -> bool:
        """Validate configuration settings."""
        errors = []
        
        # Check if zip file exists
        if not os.path.isfile(self.zip_file_path):
            errors.append(f"ZIP file not found: {self.zip_file_path}")
        
        # Check if template excel exists
        if not os.path.isfile(self.template_excel_path):
            errors.append(f"Template Excel file not found: {self.template_excel_path}")
        
        # Check if front excel exists
        if not os.path.isfile(self.front_excel_path):
            errors.append(f"Front Excel file not found: {self.front_excel_path}")
        
        # Check if front html exists
        if not os.path.isfile(self.front_html_path):
            errors.append(f"Front HTML file not found: {self.front_html_path}")
        
        # Check required fields
        if not self.course_name.strip():
            errors.append("Course name is required")
        
        if not self.template_id.strip():
            errors.append("Template ID is required")
        
        if errors:
            raise ValueError(f"Configuration validation failed:\n" + "\n".join(f"- {error}" for error in errors))
        
        return True
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            'zip_file_path': self.zip_file_path,
            'temp_extract_folder': self.temp_extract_folder,
            'template_excel_path': self.template_excel_path,
            'front_excel_path': self.front_excel_path,
            'front_html_path': self.front_html_path,
            'course_name': self.course_name,
            'template_id': self.template_id,
            'account_id': self.account_id,
            'api_url': self.api_url,
            'base_path': self.base_path
        }
    
    def __str__(self) -> str:
        return f"UploadConfig(course='{self.course_name}', template='{self.template_id}', zip='{os.path.basename(self.zip_file_path)}')"
