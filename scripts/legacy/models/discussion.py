"""
Discussion model for Canvas LMS operations.
Represents a Canvas discussion/forum and provides methods for discussion-related operations.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from utils.api_client import api_client


@dataclass
class Discussion:
    """Represents a Canvas discussion/forum."""
    
    id: int
    title: str
    course_id: int
    group_category_id: Optional[int] = None
    assignment_id: Optional[int] = None
    pinned: bool = False
    published: bool = True
    require_initial_post: Optional[bool] = None
    delayed_post_at: Optional[datetime] = None
    lock_at: Optional[datetime] = None
    discussion_type: Optional[str] = None
    workflow_state: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'Discussion':
        """Create a Discussion instance from API response data."""
        return cls(
            id=data.get('id'),
            title=data.get('title', ''),
            course_id=data.get('course_id'),
            group_category_id=data.get('group_category_id'),
            assignment_id=data.get('assignment_id'),
            pinned=data.get('pinned', False),
            published=data.get('published', True),
            require_initial_post=data.get('require_initial_post'),
            delayed_post_at=datetime.fromisoformat(data['delayed_post_at'].replace('Z', '+00:00')) if data.get('delayed_post_at') else None,
            lock_at=datetime.fromisoformat(data['lock_at'].replace('Z', '+00:00')) if data.get('lock_at') else None,
            discussion_type=data.get('discussion_type'),
            workflow_state=data.get('workflow_state'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert discussion to dictionary for API requests."""
        return {
            'id': self.id,
            'title': self.title,
            'course_id': self.course_id,
            'group_category_id': self.group_category_id,
            'assignment_id': self.assignment_id,
            'pinned': self.pinned,
            'published': self.published,
            'require_initial_post': self.require_initial_post,
            'delayed_post_at': self.delayed_post_at.isoformat() if self.delayed_post_at else None,
            'lock_at': self.lock_at.isoformat() if self.lock_at else None,
            'discussion_type': self.discussion_type,
            'workflow_state': self.workflow_state
        }
    
    @property
    def is_graded(self) -> bool:
        """Check if the discussion is graded."""
        return self.require_initial_post is not None or self.assignment_id is not None


@dataclass
class GroupCategory:
    """Represents a Canvas group category."""
    
    id: int
    name: str
    course_id: int
    group_limit: Optional[int] = None
    self_signup: Optional[str] = None
    auto_leader: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> 'GroupCategory':
        """Create a GroupCategory instance from API response data."""
        return cls(
            id=data.get('id'),
            name=data.get('name', ''),
            course_id=data.get('course_id'),
            group_limit=data.get('group_limit'),
            self_signup=data.get('self_signup'),
            auto_leader=data.get('auto_leader'),
            created_at=datetime.fromisoformat(data['created_at'].replace('Z', '+00:00')) if data.get('created_at') else None,
            updated_at=datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00')) if data.get('updated_at') else None
        )


class DiscussionManager:
    """Manages Canvas discussion operations."""
    
    @staticmethod
    def get_discussions(course_id: int, **params) -> List[Discussion]:
        """Get discussions for a course."""
        response = api_client.get(f"courses/{course_id}/discussion_topics", params=params, operation=f"Get Discussions for Course {course_id}")
        if response:
            return [Discussion.from_api_response(discussion_data) for discussion_data in response]
        return []
    
    @staticmethod
    def get_discussion(course_id: int, discussion_id: int) -> Optional[Discussion]:
        """Get a specific discussion."""
        response = api_client.get(f"courses/{course_id}/discussion_topics/{discussion_id}", operation=f"Get Discussion {discussion_id}")
        if response:
            return Discussion.from_api_response(response)
        return None
    
    @staticmethod
    def create_discussion(course_id: int, title: str, **kwargs) -> Optional[Discussion]:
        """Create a new discussion."""
        data = {
            "discussion_topic[title]": title,
            **kwargs
        }
        
        response = api_client.post(f"courses/{course_id}/discussion_topics", data=data, operation=f"Create Discussion in Course {course_id}")
        if response:
            return Discussion.from_api_response(response)
        return None
    
    @staticmethod
    def update_discussion(course_id: int, discussion_id: int, **kwargs) -> Optional[Discussion]:
        """Update an existing discussion."""
        data = {f"discussion_topic[{key}]": value for key, value in kwargs.items()}
        
        response = api_client.put(f"courses/{course_id}/discussion_topics/{discussion_id}", data=data, operation=f"Update Discussion {discussion_id}")
        if response:
            return Discussion.from_api_response(response)
        return None
    
    @staticmethod
    def delete_discussion(course_id: int, discussion_id: int) -> bool:
        """Delete a discussion."""
        response = api_client.delete(f"courses/{course_id}/discussion_topics/{discussion_id}", operation=f"Delete Discussion {discussion_id}")
        return response is not None
    
    @staticmethod
    def pin_discussion(course_id: int, discussion_id: int) -> bool:
        """Pin a discussion."""
        return DiscussionManager.update_discussion(course_id, discussion_id, pinned=True) is not None
    
    @staticmethod
    def unpin_discussion(course_id: int, discussion_id: int) -> bool:
        """Unpin a discussion."""
        return DiscussionManager.update_discussion(course_id, discussion_id, pinned=False) is not None
    
    @staticmethod
    def assign_to_group(course_id: int, discussion_id: int, group_category_id: int) -> bool:
        """Assign a discussion to a group category."""
        return DiscussionManager.update_discussion(course_id, discussion_id, group_category_id=group_category_id) is not None


class GroupCategoryManager:
    """Manages Canvas group category operations."""
    
    @staticmethod
    def get_group_categories(course_id: int, **params) -> List[GroupCategory]:
        """Get group categories for a course."""
        response = api_client.get(f"courses/{course_id}/group_categories", params=params, operation=f"Get Group Categories for Course {course_id}")
        if response:
            return [GroupCategory.from_api_response(category_data) for category_data in response]
        return []
    
    @staticmethod
    def get_group_category(course_id: int, category_id: int) -> Optional[GroupCategory]:
        """Get a specific group category."""
        response = api_client.get(f"courses/{course_id}/group_categories/{category_id}", operation=f"Get Group Category {category_id}")
        if response:
            return GroupCategory.from_api_response(response)
        return None
    
    @staticmethod
    def create_group_category(course_id: int, name: str, **kwargs) -> Optional[GroupCategory]:
        """Create a new group category."""
        data = {
            "name": name,
            **kwargs
        }
        
        response = api_client.post(f"courses/{course_id}/group_categories", data=data, operation=f"Create Group Category in Course {course_id}")
        if response:
            return GroupCategory.from_api_response(response)
        return None
    
    @staticmethod
    def find_group_category_by_name(course_id: int, name: str) -> Optional[GroupCategory]:
        """Find a group category by name."""
        categories = GroupCategoryManager.get_group_categories(course_id)
        for category in categories:
            if category.name.strip().upper() == name.strip().upper():
                return category
        return None 