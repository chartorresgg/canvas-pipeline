"""
Managers module for course upload operations.
Contains specialized managers for different aspects of the upload process.
"""

from .course_upload_manager import CourseUploadManager
from .content_migration_manager import ContentMigrationManager
from .file_structure_manager import FileStructureManager
from .template_manager import TemplateManager
from .page_updater import PageUpdater

__all__ = [
    'CourseUploadManager',
    'ContentMigrationManager', 
    'FileStructureManager',
    'TemplateManager',
    'PageUpdater'
]
