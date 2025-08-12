"""
Canvas API client for making authenticated requests with error handling.
"""

import requests
import logging
from typing import Optional, Dict, Any, List
from colorama import Fore, Style
from .config import config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('canvas_automation.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class CanvasAPIClient:
    """Centralized Canvas API client with error handling and logging."""
    
    def __init__(self):
        """Initialize the API client with configuration."""
        self.base_url = config.CANVAS_API_URL
        self.headers = config.get_headers()
        self.session = requests.Session()
        self.session.headers.update(self.headers)
    
    def _print_status(self, response: requests.Response, operation: str = "") -> None:
        """Print colored status response."""
        if response.status_code == 200:
            color = Fore.GREEN
            status = "✅"
        else:
            color = Fore.RED
            status = "❌"
        
        message = f"{status} {response.status_code} >> {response.reason}"
        if operation:
            message = f"{operation}: {message}"
        
        print(color + message + Style.RESET_ALL)
    
    def _handle_response(self, response: requests.Response, operation: str = "") -> Optional[Dict[str, Any]]:
        """Handle API response with error checking and logging."""
        self._print_status(response, operation)
        
        if response.status_code == 200:
            try:
                return response.json()
            except ValueError:
                logger.warning(f"Non-JSON response for {operation}")
                return {"success": True, "message": "Operation completed"}
        else:
            logger.error(f"API Error {response.status_code}: {response.text}")
            return None
    
    def get(self, endpoint: str, params: Optional[Dict] = None, operation: str = "") -> Optional[Dict[str, Any]]:
        """Make GET request to Canvas API."""
        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.get(url, params=params)
            return self._handle_response(response, operation)
        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed for {operation}: {e}")
            return None
    
    def post(self, endpoint: str, data: Optional[Dict] = None, operation: str = "") -> Optional[Dict[str, Any]]:
        """Make POST request to Canvas API."""
        url = f"{self.base_url}{endpoint}"
        try:
            # Use form data instead of JSON for Canvas API compatibility
            response = self.session.post(url, data=data)
            return self._handle_response(response, operation)
        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed for {operation}: {e}")
            return None
    
    def put(self, endpoint: str, data: Optional[Dict] = None, operation: str = "") -> Optional[Dict[str, Any]]:
        """Make PUT request to Canvas API."""
        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.put(url, json=data)
            return self._handle_response(response, operation)
        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed for {operation}: {e}")
            return None
    
    def delete(self, endpoint: str, params: Optional[Dict] = None, operation: str = "") -> Optional[Dict[str, Any]]:
        """Make DELETE request to Canvas API."""
        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.delete(url, params=params)
            self._print_status(response, operation)
            
            # For DELETE requests, success is determined by status code
            if response.status_code in [200, 204]:
                return {"success": True, "message": "Operation completed successfully"}
            else:
                logger.error(f"DELETE failed {response.status_code}: {response.text}")
                return None
        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed for {operation}: {e}")
            return None


# Global API client instance
api_client = CanvasAPIClient() 