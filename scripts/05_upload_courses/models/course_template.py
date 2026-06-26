"""
Course template model for managing course templates and their configurations.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any


@dataclass
class CourseTemplate:
    """Represents a course template with its configuration."""
    
    id: str
    name: str
    design_instructional: str
    formation_level: str
    typology: str
    url_id: str
    
    @classmethod
    def from_excel_row(cls, row: Dict[str, Any]) -> 'CourseTemplate':
        """Create a CourseTemplate from Excel row data."""
        return cls(
            id=str(row.get('ID URL DE LA PLANTILLA', '')),
            name=str(row.get('NOMBRE DE LA PLANTILLA', '')),
            design_instructional=str(row.get('DISEÑO INSTRUCCIONAL', '')),
            formation_level=str(row.get('NIVEL DE FORMACIÓN', '')),
            typology=str(row.get('TIPOLOGÍA', '')),
            url_id=str(row.get('ID URL DE LA PLANTILLA', ''))
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert template to dictionary."""
        return {
            'id': self.id,
            'name': self.name,
            'design_instructional': self.design_instructional,
            'formation_level': self.formation_level,
            'typology': self.typology,
            'url_id': self.url_id
        }
    
    def __str__(self) -> str:
        return f"{self.name} ({self.design_instructional} - {self.formation_level} - {self.typology})"
