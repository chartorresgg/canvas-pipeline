# Canvas LMS Automation Project - Core Architecture

## 🏗️ Overview

This document describes the core architecture of the Canvas LMS Automation Project. The architecture follows a **Model-View-Controller (MVC)** pattern with additional layers for utilities and configuration management.

## 📁 Directory Structure

```
canvas_automation_project/
│
├── 📁 utils/                    # Core utilities and configuration
│   ├── __init__.py
│   ├── config.py               # Centralized configuration management
│   ├── api_client.py           # Canvas API client with error handling
│   ├── validators.py           # Input validation and sanitization
│   └── helpers.py              # File handling and data processing utilities
│
├── 📁 models/                   # Data models and API operations
│   ├── __init__.py
│   ├── course.py               # Course model and operations
│   ├── user.py                 # User model and operations
│   └── assignment.py           # Assignment model and operations
│
├── 📁 controllers/              # Business logic layer
│   ├── __init__.py
│   └── course_controller.py    # Course-related business logic
│
├── 📁 examples/                 # Example scripts
│   └── course_creation_example.py
│
├── 📁 scripts/                  # Legacy scripts (to be refactored)
├── 📁 data/                     # Data files
├── 📁 docs/                     # Documentation
├── 📁 tests/                    # Unit tests (future)
├── main.py                      # Main entry point
├── requirements.txt             # Dependencies
└── README.md                    # Project overview
```

## 🔧 Core Components

### 1. Configuration Management (`utils/config.py`)

**Purpose**: Centralized configuration management for API settings and environment variables.

**Key Features**:
- Environment variable management
- Token validation
- API URL configuration
- Headers generation

**Usage**:
```python
from utils.config import config

# Validate configuration
if not config.validate_config():
    print("Configuration error")

# Get API headers
headers = config.get_headers()
```

### 2. API Client (`utils/api_client.py`)

**Purpose**: Centralized Canvas API client with comprehensive error handling and logging.

**Key Features**:
- Automatic authentication
- Error handling and retry logic
- Structured logging
- Colored console output
- Session management

**Usage**:
```python
from utils.api_client import api_client

# GET request
response = api_client.get("courses/123", operation="Get Course")

# POST request
response = api_client.post("courses", data=course_data, operation="Create Course")

# PUT request
response = api_client.put("courses/123", data=update_data, operation="Update Course")

# DELETE request
response = api_client.delete("courses/123", operation="Delete Course")
```

### 3. Data Models (`models/`)

**Purpose**: Type-safe data models representing Canvas entities with API operations.

**Key Features**:
- Dataclass-based models
- API response parsing
- Type hints throughout
- CRUD operations

**Usage**:
```python
from models.course import Course, CourseManager

# Get a course
course = CourseManager.get_course(123)

# Create a course
new_course = CourseManager.create_course(
    name="My Course",
    course_code="COURSE001",
    account_id=1
)

# Update a course
updated_course = CourseManager.update_course(123, name="Updated Name")
```

### 4. Controllers (`controllers/`)

**Purpose**: Business logic layer that orchestrates operations using models and utilities.

**Key Features**:
- Complex business operations
- Data validation
- Error handling
- Progress reporting

**Usage**:
```python
from controllers.course_controller import CourseController

controller = CourseController()

# Create courses from Excel
courses = controller.create_courses_from_excel("courses.xlsx", account_id=1)

# Bulk operations
results = controller.bulk_course_operations('publish', course_ids)
```

### 5. Validators (`utils/validators.py`)

**Purpose**: Input validation and data sanitization utilities.

**Key Features**:
- File path validation
- Canvas ID validation
- Email validation
- Data structure validation
- Sanitization functions

**Usage**:
```python
from utils.validators import validate_file_path, validate_canvas_id

# Validate file
validate_file_path("data.xlsx", "excel")

# Validate Canvas ID
course_id = validate_canvas_id(123, "course")
```

### 6. Helpers (`utils/helpers.py`)

**Purpose**: Common utility functions for file handling, data processing, and formatting.

**Key Features**:
- Excel/CSV file operations
- Data cleaning and validation
- Progress bars
- File backup utilities
- Timestamp generation

**Usage**:
```python
from utils.helpers import load_excel_data, save_data_to_excel, generate_timestamp

# Load Excel data
df = load_excel_data("data.xlsx")

# Save data
save_data_to_excel(data, "output.xlsx")

# Generate timestamp
timestamp = generate_timestamp()
```

## 🔄 Data Flow

### 1. Configuration → API Client → Models → Controllers

```
Configuration → API Client → Models → Controllers → Business Logic
     ↓              ↓           ↓          ↓            ↓
Environment    HTTP Requests  Data      Validation   Operations
Variables      Error Handling Objects   Business     Results
```

### 2. Example: Creating a Course

```python
# 1. Configuration validation
config.validate_config()

# 2. API client makes request
api_client.post("accounts/1/courses", data=course_data)

# 3. Model processes response
course = Course.from_api_response(response)

# 4. Controller orchestrates
controller.create_courses_from_excel("data.xlsx", account_id=1)
```

## 🛡️ Error Handling Strategy

### 1. Configuration Level
- Environment variable validation
- Token validation
- API URL validation

### 2. API Client Level
- HTTP status code handling
- Network error handling
- Response validation
- Retry logic

### 3. Model Level
- Data type validation
- Required field validation
- API response structure validation

### 4. Controller Level
- Business rule validation
- Bulk operation error handling
- Progress reporting

### 5. Validator Level
- Input sanitization
- File validation
- Data format validation

## 📊 Logging Strategy

### 1. Structured Logging
- File-based logging (`canvas_automation.log`)
- Console output with colors
- Different log levels (DEBUG, INFO, WARNING, ERROR)

### 2. Progress Reporting
- Visual progress bars
- Operation status updates
- Error summaries

### 3. Audit Trail
- API request/response logging
- Operation timestamps
- User action tracking

## 🔧 Configuration Management

### Environment Variables
```bash
# Required
ACCESS_TOKEN=your_canvas_token

# Optional (with defaults)
CANVAS_API_URL=https://poli.instructure.com/api/v1/
CANVAS_ACCOUNT_ID=1
```

### Configuration Validation
```python
from utils.config import config

# Validate all required settings
if not config.validate_config():
    print("Missing required configuration")
    sys.exit(1)
```

## 🚀 Migration Strategy

### Phase 1: Foundation (✅ Complete)
- [x] Core architecture setup
- [x] Configuration management
- [x] API client
- [x] Basic models
- [x] Validation utilities

### Phase 2: Model Expansion (🔄 In Progress)
- [ ] User management models
- [ ] Assignment management models
- [ ] Discussion/Forum models
- [ ] Quiz models

### Phase 3: Controller Implementation (📋 Planned)
- [ ] User controller
- [ ] Assignment controller
- [ ] Forum controller
- [ ] Quiz controller

### Phase 4: Script Migration (📋 Planned)
- [ ] Refactor existing scripts
- [ ] Update imports
- [ ] Add error handling
- [ ] Implement logging

### Phase 5: Testing & Documentation (📋 Planned)
- [ ] Unit tests
- [ ] Integration tests
- [ ] API documentation
- [ ] User guides

## 💡 Best Practices

### 1. Code Organization
- Keep models focused on data representation
- Use controllers for business logic
- Implement utilities for common operations
- Validate inputs at every level

### 2. Error Handling
- Always validate configuration before operations
- Use try-catch blocks for API calls
- Provide meaningful error messages
- Log errors for debugging

### 3. Performance
- Use session management for API calls
- Implement request batching where possible
- Cache frequently accessed data
- Use progress indicators for long operations

### 4. Security
- Never hardcode credentials
- Validate all inputs
- Sanitize data before API calls
- Use environment variables for secrets

## 🔍 Example Usage

See `examples/course_creation_example.py` for a complete demonstration of the architecture in action.

## 📚 Next Steps

1. **Implement remaining models** (User, Assignment, Discussion)
2. **Create additional controllers** for different entity types
3. **Add comprehensive testing** with unit and integration tests
4. **Migrate existing scripts** to use the new architecture
5. **Create user documentation** and tutorials
6. **Implement CLI interface** for easier usage

## 🤝 Contributing

When contributing to this project:

1. Follow the established architecture patterns
2. Add type hints to all functions
3. Include comprehensive docstrings
4. Add validation for all inputs
5. Implement proper error handling
6. Write tests for new functionality
7. Update documentation as needed 