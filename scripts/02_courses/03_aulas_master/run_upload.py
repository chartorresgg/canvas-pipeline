#!/usr/bin/env python3
"""
Wrapper script to run the refactored upload script with correct Python path setup.
"""

import sys
import os

# Add the current directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

# Add the project root to Python path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, project_root)

# Now import and run the main script
if __name__ == "__main__":
    from upload_aulamaster_refactored import main
    main()
