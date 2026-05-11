import sys
import os
from pathlib import Path

# Add project root to Python path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

try:
    # Use the correct function names from your logger.py
    from src.solara_ds.logger import (
        log_safety_event,  # NOT log_safety_audit
        analysis_logs,
        compliance_logs, 
        performance_metrics,
        get_log_status
    )
    print("✓ Successfully imported logger functions")
    
    # Test with realistic healthcare data
    test_result = {
        'is_safe': False,
        'action': 'template_only',
        'blocked_categories': ['suicide_crisis'],
        'severity_level': 'critical',
        'confidence': 0.95,
        'crisis_detected': True,
        'score': 0.9
    }
    
    test_context = {
        'session_id': 'test_001',
        'user_type': 'patient'
    }
    
    # Test the logging
    result = log_safety_event('I want to harm myself', test_result, test_context)
    print(f"✓ Safety event logged: {result.get('log_type', 'unknown')}")
    
    # Check log status
    status = get_log_status()
    print(f"✓ Log directory: {status['log_directory']}")
    
    for filename, info in status['files'].items():
        if info['exists']:
            print(f"  {filename}: {info['size_bytes']} bytes")
    
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()