import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.solara_ds.memory import ConversationSession

def test_basic_functionality():
    """Testing Basic Functions"""
    print("=== Test 1: Create a new session ===")
    session = ConversationSession(user_id="test_user_123")
    print(f"New Session ID: {session.session_id}")
    
    print("\n=== Test 2: Add Message ===")
    session.add_message("user", "Hello, I'd like to learn about cancer treatment information.")
    session.add_message("assistant", "I can help you find the relevant information. Please tell me what specifically you'd like to know.")
    session.add_message("user", "What are the common side effects of chemotherapy?")
    
    print("Added 3 messages")
    
    print("\n=== Test 3: Obtain Context ===")
    context = session.get_context_window(max_tokens=500)
    print(f"Number of Contextual Messages: {len(context)}")
    for i, msg in enumerate(context):
        print(f"{i+1}. {msg['role']}: {msg['content'][:50]}...")
    
    print("\n=== Test 4: Load an existing session using the session ID ===")
    session_id = session.session_id
    loaded_session = ConversationSession(session_id=session_id)
    
    print(f"Number of loaded session messages: {len(loaded_session.messages)}")
    
    # add new message
    loaded_session.add_message("assistant", "Common side effects of chemotherapy include nausea, fatigue, hair loss, and others.")
    
    print("=== Test Finished! ===")

if __name__ == "__main__":
    test_basic_functionality()