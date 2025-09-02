#!/usr/bin/env python3
"""
Test script to debug import issues.
"""

import os
import sys

def test_imports():
    """Test various imports to see what works."""
    print("Testing imports...")
    
    # Test 1: Check current directory
    print(f"Current directory: {os.getcwd()}")
    print(f"Python path: {sys.path[:3]}")
    
    # Test 2: Try to import models
    try:
        import models
        print("✅ models imported successfully")
    except Exception as e:
        print(f"❌ models import failed: {e}")
    
    # Test 3: Try to import models.file_structure
    try:
        from models.file_structure import FileStructure
        print("✅ FileStructure imported successfully")
    except Exception as e:
        print(f"❌ FileStructure import failed: {e}")
    
    # Test 4: Try to import local_utils
    try:
        import local_utils
        print("✅ local_utils imported successfully")
    except Exception as e:
        print(f"❌ local_utils import failed: {e}")
    
    # Test 5: Try to import managers
    try:
        import managers
        print("✅ managers imported successfully")
    except Exception as e:
        print(f"❌ managers import failed: {e}")

if __name__ == "__main__":
    test_imports()

