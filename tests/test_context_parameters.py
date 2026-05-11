#!/usr/bin/env python3
import pytest
import os
import sys

# 设置Python路径
sys.path.insert(0, '/app')

def test_basic_session_creation():
    """Testing Basic Conversation Creation Functionality"""
    try:
        from src.solara_ds.memory import ConversationSession
        
        # Create Conversation
        session = ConversationSession(user_id="test_user")
        
        # Adding Message
        session.add_message("user", "Hello")
        session.add_message("assistant", "Hi there!")
        
        # Get Context
        context = session.get_context_window(max_tokens=100)
        
        # Basic Verification
        assert isinstance(context, list)
        assert len(context) > 0
        assert session.session_id is not None
        
        print("✓ Basic conversation functions tested and approved")
        
    except Exception as e:
        pytest.fail(f"Basic Conversation Test Failed: {e}")

def test_session_id_persistence():
    """Test Session ID Persistence"""
    try:
        from src.solara_ds.memory import ConversationSession
        
        # Create the first session
        session1 = ConversationSession(user_id="test_user")
        session_id = session1.session_id
        
        # Create a second session using the same session_id (it should load the existing session)
        session2 = ConversationSession(session_id=session_id)
        
        # Verify that the session_id is identical
        assert session1.session_id == session2.session_id
        
        print("✓ Session ID Persistence Test Passed")
        
    except Exception as e:
        pytest.fail(f"Session ID Persistence Test Failed: {e}")

def test_context_strategies():
    """Testing different context policies"""
    try:
        from src.solara_ds.memory import ConversationSession
        
        # Create a session and add a message
        session = ConversationSession(user_id="test_user")
        for i in range(10):
            session.add_message("user", f"Message {i}")
            session.add_message("assistant", f"Response {i}")
        
        # Testing different strategies
        strategies = ["recent", "important", "balanced"]
        
        for strategy in strategies:
            context = session.get_context_window(max_tokens=200, strategy=strategy)
            assert isinstance(context, list)
            print(f"✓ The strategy ‘{strategy}’ returned {len(context)} messages.")
        
        print("✓ Context Policy Test Passed")
        
    except Exception as e:
        pytest.fail(f"Contextual policy test failed: {e}")

if __name__ == "__main__":
    # 运行测试
    test_basic_session_creation()
    test_session_id_persistence() 
    test_context_strategies()
    print("All basic tests passed!")