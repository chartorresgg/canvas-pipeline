"""
Models module for course upload operations.
Contains data models for templates, file structures, and upload configurations.
"""

from .course_template import CourseTemplate
from .file_structure import FileStructure
from .upload_config import UploadConfig

__all__ = [
    'CourseTemplate',
    'FileStructure', 
    'UploadConfig'
]
