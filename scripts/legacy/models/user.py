"""
User model for Canvas LMS operations.
Represents a Canvas user and provides methods for user-related operations.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from utils.api_client import api_client


@dataclass
class User:
    """Represents a Canvas user."""
    
    id: int
    name: str
    sortable_name: str
    short_name: str
    sis_user_id: Optional[str] = None
    integration_id: Optional[str] = None
    login_id: Optional[str] = None
    email: Optional[str] = None
    locale: Optional[str] = None
    time_zone: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'User':
        """Create a User instance from API response data."""
        return cls(
            id=data.get('id'),
            name=data.get('name', ''),
            sortable_name=data.get('sortable_name', ''),
            short_name=data.get('short_name', ''),
            sis_user_id=data.get('sis_user_id'),
            integration_id=data.get('integration_id'),
            login_id=data.get('login_id'),
            email=data.get('email'),
            locale=data.get('locale'),
            time_zone=data.get('time_zone'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert user to dictionary for API requests."""
        return {
            'id': self.id,
            'name': self.name,
            'sortable_name': self.sortable_name,
            'short_name': self.short_name,
            'sis_user_id': self.sis_user_id,
            'integration_id': self.integration_id,
            'login_id': self.login_id,
            'email': self.email,
            'locale': self.locale,
            'time_zone': self.time_zone
        }


@dataclass
class Enrollment:
    """Represents a user enrollment in a course."""
    
    id: int
    user_id: int
    course_id: int
    type: str  # StudentEnrollment, TeacherEnrollment, etc.
    role: str
    enrollment_state: str
    sis_course_id: Optional[str] = None
    sis_user_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'Enrollment':
        """Create an Enrollment instance from API response data."""
        return cls(
            id=data.get('id'),
            user_id=data.get('user_id'),
            course_id=data.get('course_id'),
            type=data.get('type', ''),
            role=data.get('role', ''),
            enrollment_state=data.get('enrollment_state', ''),
            sis_course_id=data.get('sis_course_id'),
            sis_user_id=data.get('sis_user_id'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )


class UserManager:
    """Manages Canvas user operations."""
    
    @staticmethod
    def get_user(user_id: int) -> Optional[User]:
        """Get a user by ID."""
        response = api_client.get(f"users/{user_id}", operation=f"Get User {user_id}")
        if response:
            return User.from_api_response(response)
        return None
    
    @staticmethod
    def get_users(account_id: Optional[int] = None, **params) -> List[User]:
        """Get users with optional filtering."""
        endpoint = "users"
        if account_id:
            endpoint = f"accounts/{account_id}/users"
        
        response = api_client.get(endpoint, params=params, operation="Get Users")
        if response:
            return [User.from_api_response(user_data) for user_data in response]
        return []
    
    @staticmethod
    def create_user(name: str, short_name: str, sortable_name: str, **kwargs) -> Optional[User]:
        """Create a new user."""
        data = {
            "user[name]": name,
            "user[short_name]": short_name,
            "user[sortable_name]": sortable_name,
            **kwargs
        }
        
        response = api_client.post("accounts/1/users", data=data, operation="Create User")
        if response:
            return User.from_api_response(response)
        return None
    
    @staticmethod
    def update_user(user_id: int, **kwargs) -> Optional[User]:
        """Update an existing user."""
        data = {f"user[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"users/{user_id}", data=data, operation=f"Update User {user_id}")
        if response:
            return User.from_api_response(response)
        return None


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
    def enroll_user(course_id: int, user_id: int, enrollment_type: str = "StudentEnrollment", **kwargs) -> Optional[Enrollment]:
        """Enroll a user in a course."""
        data = {
            "enrollment[user_id]": user_id,
            "enrollment[type]": enrollment_type,
            **kwargs
        }
        
        response = api_client.post(f"courses/{course_id}/enrollments", data=data, operation=f"Enroll User {user_id} in Course {course_id}")
        if response:
            return Enrollment.from_api_response(response)
        return None
    
    @staticmethod
    def remove_enrollment(course_id: int, enrollment_id: int) -> bool:
        """Remove a user enrollment from a course."""
        response = api_client.delete(f"courses/{course_id}/enrollments/{enrollment_id}", operation=f"Remove Enrollment {enrollment_id}")
        return response is not None
    
    @staticmethod
    def update_enrollment(course_id: int, enrollment_id: int, **kwargs) -> Optional[Enrollment]:
        """Update an enrollment."""
        data = {f"enrollment[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"courses/{course_id}/enrollments/{enrollment_id}", data=data, operation=f"Update Enrollment {enrollment_id}")
        if response:
            return Enrollment.from_api_response(response)
        return None 