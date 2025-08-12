"""
Enrollment model for Canvas LMS operations.
Represents Canvas enrollments and provides methods for enrollment-related operations.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from utils.api_client import api_client


@dataclass
class Enrollment:
    """Represents a Canvas enrollment."""
    
    id: int
    user_id: int
    course_id: int
    enrollment_state: str
    role_id: Optional[int] = None
    role: Optional[str] = None
    type: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_activity_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'Enrollment':
        """Create an Enrollment instance from API response data."""
        return cls(
            id=data.get('id'),
            user_id=data.get('user_id'),
            course_id=data.get('course_id'),
            enrollment_state=data.get('enrollment_state'),
            role_id=data.get('role_id'),
            role=data.get('role'),
            type=data.get('type'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None,
            last_activity_at=datetime.fromisoformat(data['last_activity_at'].replace('Z', '+00:00')) if data.get('last_activity_at') else None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert enrollment to dictionary for API requests."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'course_id': self.course_id,
            'enrollment_state': self.enrollment_state,
            'role_id': self.role_id,
            'role': self.role,
            'type': self.type
        }


class EnrollmentManager:
    """Manages Canvas enrollment operations."""
    
    @staticmethod
    def get_enrollments(course_id: int, **params) -> List[Enrollment]:
        """Get enrollments for a course."""
        response = api_client.get(f"courses/{course_id}/enrollments", params=params, operation=f"Get Enrollments for Course {course_id}")
        if response:
            return [Enrollment.from_api_response(enrollment_data) for enrollment_data in response]
        return []
    
    @staticmethod
    def get_user_enrollments(course_id: int, user_id: int) -> List[Enrollment]:
        """Get enrollments for a specific user in a course."""
        response = api_client.get(f"courses/{course_id}/enrollments", params={"user_id": user_id}, operation=f"Get User Enrollments {user_id} in Course {course_id}")
        if response:
            return [Enrollment.from_api_response(enrollment_data) for enrollment_data in response]
        return []
    
    @staticmethod
    def enroll_user(course_id: int, user_id: int, role_id: int, enrollment_state: str = "active") -> Optional[Enrollment]:
        """Enroll a user in a course."""
        data = {
            "enrollment[user_id]": user_id,
            "enrollment[enrollment_state]": enrollment_state,
            "enrollment[role_id]": role_id
        }
        
        response = api_client.post(f"courses/{course_id}/enrollments", data=data, operation=f"Enroll User {user_id} in Course {course_id}")
        if response:
            return Enrollment.from_api_response(response)
        return None
    
    @staticmethod
    def unenroll_user(course_id: int, user_id: int) -> bool:
        """Unenroll a user from a course."""
        # First get current enrollments for the user
        enrollments = EnrollmentManager.get_user_enrollments(course_id, user_id)
        
        if not enrollments:
            print(f"ℹ️ Usuario {user_id} no está matriculado en el curso {course_id}")
            return True  # User not enrolled, consider it successful
        
        print(f"📤 Desmatriculando usuario {user_id} del curso {course_id} ({len(enrollments)} matriculaciones encontradas)")
        
        # Delete each enrollment
        successful_deletions = 0
        total_enrollments = len(enrollments)
        
        for enrollment in enrollments:
            print(f"  🗑️ Eliminando matriculación {enrollment.id}...")
            response = api_client.delete(
                f"courses/{course_id}/enrollments/{enrollment.id}", 
                params={"task": "delete"}, 
                operation=f"Unenroll User {user_id} from Course {course_id}"
            )
            
            if response and response.get('success'):
                successful_deletions += 1
                print(f"    ✅ Matriculación {enrollment.id} eliminada exitosamente")
            else:
                print(f"    ❌ Error al eliminar matriculación {enrollment.id}")
        
        # Consider successful if at least one enrollment was deleted or user had no enrollments
        success = successful_deletions > 0 or total_enrollments == 0
        print(f"📊 Resultado: {successful_deletions}/{total_enrollments} matriculaciones eliminadas")
        
        return success
    
    @staticmethod
    def update_enrollment(course_id: int, enrollment_id: int, **kwargs) -> Optional[Enrollment]:
        """Update an enrollment."""
        data = {f"enrollment[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"courses/{course_id}/enrollments/{enrollment_id}", data=data, operation=f"Update Enrollment {enrollment_id}")
        if response:
            return Enrollment.from_api_response(response)
        return None
    
    @staticmethod
    def get_enrollment_by_id(course_id: int, enrollment_id: int) -> Optional[Enrollment]:
        """Get a specific enrollment by ID."""
        response = api_client.get(f"courses/{course_id}/enrollments/{enrollment_id}", operation=f"Get Enrollment {enrollment_id}")
        if response:
            return Enrollment.from_api_response(response)
        return None 