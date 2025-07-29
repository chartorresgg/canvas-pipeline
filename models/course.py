"""
Course model for Canvas LMS operations.
Represents a Canvas course and provides methods for course-related operations.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from utils.api_client import api_client


@dataclass
class Course:
    """Represents a Canvas course."""
    
    id: int
    name: str
    course_code: str
    sis_course_id: Optional[str] = None
    account_id: Optional[int] = None
    term_id: Optional[int] = None
    workflow_state: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'Course':
        """Create a Course instance from API response data."""
        return cls(
            id=data.get('id'),
            name=data.get('name', ''),
            course_code=data.get('course_code', ''),
            sis_course_id=data.get('sis_course_id'),
            account_id=data.get('account_id'),
            term_id=data.get('term_id'),
            workflow_state=data.get('workflow_state'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert course to dictionary for API requests."""
        return {
            'id': self.id,
            'name': self.name,
            'course_code': self.course_code,
            'sis_course_id': self.sis_course_id,
            'account_id': self.account_id,
            'term_id': self.term_id,
            'workflow_state': self.workflow_state
        }


class CourseManager:
    """Manages Canvas course operations."""
    
    @staticmethod
    def get_course(course_id: int) -> Optional[Course]:
        """Get a course by ID."""
        response = api_client.get(f"courses/{course_id}", operation=f"Get Course {course_id}")
        if response:
            return Course.from_api_response(response)
        return None
    
    @staticmethod
    def get_courses(account_id: Optional[int] = None, **params) -> List[Course]:
        """Get courses with optional filtering."""
        endpoint = "courses"
        if account_id:
            endpoint = f"accounts/{account_id}/courses"
        
        response = api_client.get(endpoint, params=params, operation="Get Courses")
        if response:
            return [Course.from_api_response(course_data) for course_data in response]
        return []
    
    @staticmethod
    def create_course(name: str, course_code: str, account_id: int, **kwargs) -> Optional[Course]:
        """Create a new course."""
        data = {
            "course[name]": name,
            "course[course_code]": course_code,
            "course[enroll_me]": "false",
            "course[term_id]": kwargs.get('term_id', 1138),
            "offer": kwargs.get('offer', "true")
        }
        
        # Add SIS course ID if provided
        if 'sis_course_id' in kwargs and kwargs['sis_course_id']:
            data["course[sis_course_id]"] = kwargs['sis_course_id']
        
        # Add any other kwargs that start with 'course['
        for key, value in kwargs.items():
            if key.startswith('course[') or key in ['term_id', 'offer', 'sis_course_id']:
                continue  # Already handled above
            data[f"course[{key}]"] = value
        
        response = api_client.post(f"accounts/{account_id}/courses", data=data, operation="Create Course")
        if response:
            return Course.from_api_response(response)
        return None
    
    @staticmethod
    def update_course(course_id: int, **kwargs) -> Optional[Course]:
        """Update an existing course."""
        data = {f"course[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"courses/{course_id}", data=data, operation=f"Update Course {course_id}")
        if response:
            return Course.from_api_response(response)
        return None
    
    @staticmethod
    def delete_course(course_id: int) -> bool:
        """Delete a course."""
        response = api_client.delete(f"courses/{course_id}", operation=f"Delete Course {course_id}")
        return response is not None
    
    @staticmethod
    def copy_course(source_course_id: int, target_course_id: int) -> bool:
        """Copy content from one course to another."""
        data = {
            "migration_type": "course_copy_importer",
            "settings[source_course_id]": str(source_course_id)
        }
        
        response = api_client.post(f"courses/{target_course_id}/content_migrations", data=data, operation=f"Copy Course {source_course_id} to {target_course_id}")
        
        # Check if the migration was initiated successfully
        if response:
            # The response should contain migration information
            # We can optionally check the migration status later
            return True
        return False
    
    @staticmethod
    def get_migration_status(course_id: int, migration_id: int) -> Optional[Dict[str, Any]]:
        """Get the status of a content migration."""
        response = api_client.get(f"courses/{course_id}/content_migrations/{migration_id}", operation=f"Get Migration Status {migration_id}")
        return response 