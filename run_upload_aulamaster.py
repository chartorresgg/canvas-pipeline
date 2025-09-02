#!/usr/bin/env python3
"""
Launcher script for upload_aulamaster_refactored.py
Sets up the Python path correctly and runs the script.
"""

import os
import sys
import subprocess

def main():
    """Set up paths and run the upload script."""
    # Get the project root directory
    project_root = os.path.dirname(os.path.abspath(__file__))
    
    # Get the upload script directory
    upload_script_dir = os.path.join(project_root, "scripts", "04_upload_courses")
    
    # Change to the upload script directory
    os.chdir(upload_script_dir)
    
    # Add the current directory to Python path
    sys.path.insert(0, upload_script_dir)
    
    # Add the project root to Python path for utils imports
    sys.path.insert(0, project_root)
    
    # Run the main script
    script_path = os.path.join(upload_script_dir, "upload_aulamaster_refactored.py")
    
    try:
        # Use subprocess to run the script
        result = subprocess.run([sys.executable, script_path], check=True)
        return result.returncode
    except subprocess.CalledProcessError as e:
        print(f"Error running script: {e}")
        return e.returncode
    except Exception as e:
        print(f"Unexpected error: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
