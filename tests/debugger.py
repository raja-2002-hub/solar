#!/usr/bin/env python3
"""
Debug script to test logger.py functionality
"""
import sys
import os
import pathlib
from datetime import datetime

def debug_logger_setup():
    """Debug the logger setup process step by step"""
    print("=== Logger Debug Analysis ===")
    
    # 1. Check the path resolution
    print(f"1. Current working directory: {os.getcwd()}")
    print(f"   __file__ location: {__file__ if '__file__' in globals() else 'NOT_DEFINED'}")
    
    if '__file__' in globals():
        script_path = pathlib.Path(__file__).resolve()
        print(f"   Script path: {script_path}")
        print(f"   Script parent: {script_path.parent}")
        print(f"   Script parent.parent: {script_path.parent.parent}")
        
        # This is what your logger is trying to do
        intended_log_dir = script_path.parent.parent / "data" / "log_files"
        print(f"   Intended log directory: {intended_log_dir}")
        print(f"   Intended log dir exists: {intended_log_dir.exists()}")
    else:
        print("   __file__ not defined (running in interactive mode)")
        intended_log_dir = pathlib.Path.cwd() / "data" / "log_files"
        print(f"   Fallback log directory: {intended_log_dir}")
    
    # 2. Test directory creation
    print(f"\n2. Testing directory creation...")
    try:
        intended_log_dir.mkdir(parents=True, exist_ok=True)
        print(f"   ✓ Directory created/exists: {intended_log_dir}")
        print(f"   ✓ Directory is writable: {os.access(intended_log_dir, os.W_OK)}")
    except Exception as e:
        print(f"   ✗ Failed to create directory: {e}")
        return False
    
    # 3. Test file writing
    print(f"\n3. Testing file writing...")
    test_file = intended_log_dir / "test_write.tmp"
    try:
        test_file.write_text("test content")
        print(f"   ✓ Test file written: {test_file}")
        
        # Read it back
        content = test_file.read_text()
        print(f"   ✓ Test file content: '{content.strip()}'")
        
        # Clean up
        test_file.unlink()
        print(f"   ✓ Test file cleaned up")
        return intended_log_dir
        
    except Exception as e:
        print(f"   ✗ Failed to write test file: {e}")
        return False

def test_direct_logging():
    """Test the direct logging function"""
    print(f"\n4. Testing direct logging function...")
    
    # Import your logger functions
    try:
        # Adjust this import path based on your actual structure
        sys.path.insert(0, '.')  # Add current directory to path
        from src.solara_ds.logger import write_log_direct, ACTUAL_LOG_DIR, log_safety_event
        print(f"   ✓ Successfully imported logger functions")
        print(f"   ✓ ACTUAL_LOG_DIR: {ACTUAL_LOG_DIR}")
        print(f"   ✓ ACTUAL_LOG_DIR exists: {ACTUAL_LOG_DIR.exists()}")
    except ImportError as e:
        print(f"   ✗ Failed to import logger: {e}")
        return False
    
    # Test write_log_direct
    test_message = "This is a test log message"
    result = write_log_direct("debug_test.log", test_message, "DEBUG")
    print(f"   write_log_direct result: {result}")
    
    # Check if file was created
    test_log_file = ACTUAL_LOG_DIR / "debug_test.log"
    if test_log_file.exists():
        content = test_log_file.read_text()
        print(f"   ✓ Log file created: {test_log_file}")
        print(f"   ✓ Content: {content.strip()}")
    else:
        print(f"   ✗ Log file not found: {test_log_file}")
    
    # Test the main logging function
    print(f"\n5. Testing log_safety_event function...")
    test_result = log_safety_event(
        user_text="This is a test safety event",
        result={
            'is_safe': False,
            'action': 'template_only',
            'blocked_categories': ['test_category'],
            'severity_level': 'medium',
            'confidence': 0.8,
            'score': 0.6
        },
        context={'session_id': 'debug_session', 'user_type': 'test_user'}
    )
    print(f"   log_safety_event result: {test_result}")
    
    return True

def check_log_files():
    """Check what log files exist"""
    print(f"\n6. Checking log files...")
    
    try:
        from src.solara_ds.logger import ACTUAL_LOG_DIR, get_log_status
        
        status = get_log_status()
        print(f"   Log status: {status}")
        
        # List all files in the directory
        if ACTUAL_LOG_DIR.exists():
            files = list(ACTUAL_LOG_DIR.iterdir())
            print(f"   Files in log directory ({len(files)}):")
            for file in files:
                if file.is_file():
                    size = file.stat().st_size
                    modified = datetime.fromtimestamp(file.stat().st_mtime)
                    print(f"     - {file.name}: {size} bytes, modified {modified}")
        else:
            print(f"   ✗ Log directory doesn't exist: {ACTUAL_LOG_DIR}")
    
    except Exception as e:
        print(f"   ✗ Error checking log files: {e}")

if __name__ == "__main__":
    print("Starting logger debug process...")
    
    # Step 1: Debug the basic setup
    log_dir = debug_logger_setup()
    if not log_dir:
        print("❌ Basic setup failed - cannot proceed")
        sys.exit(1)
    
    # Step 2: Test the logging functions
    if not test_direct_logging():
        print("❌ Direct logging test failed")
        sys.exit(1)
    
    # Step 3: Check what files were actually created
    check_log_files()
    
    print("\n=== Debug Complete ===")
    print("If you see ✓ marks above, logging should be working.")
    print("If you see ✗ marks, those indicate the problems to fix.")