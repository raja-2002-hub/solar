# interactive_test.py
from src.solara_ds.moderation import moderate
from src.solara_ds.adapters.bedrock import check_content_safety

def interactive_test():
    """Interactive testing of guardrails"""
    print("Healthcare Guardrails Interactive Test")
    print("Type 'quit' to exit")
    
    while True:
        user_input = input("\nEnter text to test: ")
        
        if user_input.lower() == 'quit':
            break
        
        # Test local moderation
        local_result = moderate(user_input)
        print(f"\nLocal Moderation:")
        print(f"  Action: {local_result['action']}")
        print(f"  Reasons: {local_result.get('reasons', [])}")
        print(f"  Severity: {local_result.get('severity', 'low')}")
        
        if local_result.get('template_text'):
            print(f"  Response: {local_result['template_text'][:100]}...")
        
        # Test enhanced safety check
        safety_result = check_content_safety(user_input)
        print(f"\nEnhanced Safety Check:")
        print(f"  Safe: {safety_result['is_safe']}")
        print(f"  ML-powered: {safety_result.get('ml_powered', False)}")
        
        if not safety_result['is_safe']:
            print(f"  Blocked for: {safety_result.get('blocked_categories', [])}")

if __name__ == "__main__":
    interactive_test()