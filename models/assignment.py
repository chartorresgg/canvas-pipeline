"""
Assignment model for Canvas LMS operations.
Represents a Canvas assignment and provides methods for assignment-related operations.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from utils.api_client import api_client


@dataclass
class Assignment:
    """Represents a Canvas assignment."""
    
    id: int
    name: str
    course_id: int
    assignment_group_id: int
    points_possible: Optional[float] = None
    due_at: Optional[datetime] = None
    unlock_at: Optional[datetime] = None
    lock_at: Optional[datetime] = None
    description: Optional[str] = None
    submission_types: Optional[List[str]] = None
    allowed_attempts: Optional[int] = None
    published: Optional[bool] = None
    workflow_state: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'Assignment':
        """Create an Assignment instance from API response data."""
        return cls(
            id=data.get('id'),
            name=data.get('name', ''),
            course_id=data.get('course_id'),
            assignment_group_id=data.get('assignment_group_id'),
            points_possible=data.get('points_possible'),
            due_at=datetime.fromisoformat(data['due_at'].replace('Z', '+00:00')) if data.get('due_at') else None,
            unlock_at=datetime.fromisoformat(data['unlock_at'].replace('Z', '+00:00')) if data.get('unlock_at') else None,
            lock_at=datetime.fromisoformat(data['lock_at'].replace('Z', '+00:00')) if data.get('lock_at') else None,
            description=data.get('description'),
            submission_types=data.get('submission_types', []),
            allowed_attempts=data.get('allowed_attempts'),
            published=data.get('published'),
            workflow_state=data.get('workflow_state'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert assignment to dictionary for API requests."""
        return {
            'id': self.id,
            'name': self.name,
            'course_id': self.course_id,
            'assignment_group_id': self.assignment_group_id,
            'points_possible': self.points_possible,
            'due_at': self.due_at.isoformat() if self.due_at else None,
            'unlock_at': self.unlock_at.isoformat() if self.unlock_at else None,
            'lock_at': self.lock_at.isoformat() if self.lock_at else None,
            'description': self.description,
            'submission_types': self.submission_types,
            'allowed_attempts': self.allowed_attempts,
            'published': self.published,
            'workflow_state': self.workflow_state
        }


class AssignmentManager:
    """Manages Canvas assignment operations."""
    
    @staticmethod
    def get_assignment(course_id: int, assignment_id: int) -> Optional[Assignment]:
        """Get an assignment by ID."""
        response = api_client.get(f"courses/{course_id}/assignments/{assignment_id}", operation=f"Get Assignment {assignment_id}")
        if response:
            return Assignment.from_api_response(response)
        return None
    
    @staticmethod
    def get_assignments(course_id: int, **params) -> List[Assignment]:
        """Get assignments for a course."""
        response = api_client.get(f"courses/{course_id}/assignments", params=params, operation=f"Get Assignments for Course {course_id}")
        if response:
            return [Assignment.from_api_response(assignment_data) for assignment_data in response]
        return []
    
    @staticmethod
    def create_assignment(course_id: int, name: str, assignment_group_id: int, **kwargs) -> Optional[Assignment]:
        """Create a new assignment."""
        data = {
            "assignment[name]": name,
            "assignment[assignment_group_id]": assignment_group_id,
            **kwargs
        }
        
        response = api_client.post(f"courses/{course_id}/assignments", data=data, operation=f"Create Assignment in Course {course_id}")
        if response:
            return Assignment.from_api_response(response)
        return None
    
    @staticmethod
    def update_assignment(course_id: int, assignment_id: int, **kwargs) -> Optional[Assignment]:
        """Update an existing assignment."""
        data = {f"assignment[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"courses/{course_id}/assignments/{assignment_id}", data=data, operation=f"Update Assignment {assignment_id}")
        if response:
            return Assignment.from_api_response(response)
        return None
    
    @staticmethod
    def delete_assignment(course_id: int, assignment_id: int) -> bool:
        """Delete an assignment."""
        response = api_client.delete(f"courses/{course_id}/assignments/{assignment_id}", operation=f"Delete Assignment {assignment_id}")
        return response is not None
    
    @staticmethod
    def duplicate_assignment(course_id: int, assignment_id: int) -> Optional[Assignment]:
        """Duplicate an assignment."""
        response = api_client.post(f"courses/{course_id}/assignments/{assignment_id}/duplicate", operation=f"Duplicate Assignment {assignment_id}")
        if response:
            return Assignment.from_api_response(response)
        return None 