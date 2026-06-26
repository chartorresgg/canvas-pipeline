"""
Configuration management for Canvas LMS Automation Project.
Centralizes all configuration settings and environment variables.
"""

import os
from typing import Optional


class Config:
    """Centralized configuration management."""
    
    # Canvas API Configuration
    CANVAS_API_URL = "https://poli.instructure.com/api/v1/"
    CANVAS_ACCOUNT_ID = 1
    
    # Environment variable names for tokens
    ACCESS_TOKEN_VAR = "ACCESS_TOKEN"
    ACCESS_TOKEN_VAR_ALT = "Access_Token"
    
    @classmethod
    def get_access_token(cls) -> Optional[str]:
        """Get Canvas access token from environment variables."""
        # Try both variable names for backward compatibility
        token = os.getenv(cls.ACCESS_TOKEN_VAR)
        if not token:
            token = os.getenv(cls.ACCESS_TOKEN_VAR_ALT)
        return token
    
    @classmethod
    def get_headers(cls) -> dict:
        """Get authorization headers for Canvas API requests."""
        token = cls.get_access_token()
        if not token:
            raise ValueError("Canvas access token not found in environment variables")
        
        return {
            "Authorization": f"Bearer {token}",
            "User-Agent": "PoligranCanvasToolkit/1.0 (solicitudesambientes@poligran.edu.co)",
            # Don't set Content-Type to let requests determine it automatically
        }
    
    @classmethod
    def validate_config(cls) -> bool:
        """Validate that all required configuration is present."""
        token = cls.get_access_token()
        if not token:
            print("❌ Error: Canvas Access Token not found")
            print(f"   Please set environment variable: {cls.ACCESS_TOKEN_VAR}")
            return False
        return True


# Global configuration instance
config = Config() 