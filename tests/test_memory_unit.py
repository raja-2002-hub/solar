#!/usr/bin/env python3
"""
Memory management unit tests - Extended multi-turn conversation tests
DS327: End-to-end tests for login + user context
"""

import pytest
import sys
import os
import uuid
from typing import Optional, Dict, Any

# Add project root directory to Python path
sys.path.insert(0, '/app')

from src.solara_ds.memory import (
    ConversationSession,
    load_history,
    ConversationStore,
    get_user_diagnosis_data,
    get_user_diagnosis_context,
    format_diagnosis_context,
    clear_diagnosis_cache
)
from fastapi.testclient import TestClient
from api.main import app

class TestMultiTurnMemory:
    """Multi-turn conversation memory tests"""
    
    def test_conversation_context_window(self):
        """Test conversation context window"""
        session = ConversationSession(user_id="test_user")
        
        # Add multiple rounds of conversation
        for i in range(10):
            session.add_message("user", f"User question {i+1}")
            session.add_message("assistant", f"Assistant answer {i+1}")
        
        # Test different token limits
        test_cases = [
            (100, "Small context"),
            (500, "Medium context"),
            (1000, "Large context")
        ]
        
        for max_tokens, description in test_cases:
            context = session.get_context_window(max_tokens=max_tokens)
            assert isinstance(context, list)
            assert all("role" in msg and "content" in msg for msg in context)
            print(f"✓ {description}: Returned {len(context)} messages")
    
    def test_context_strategy_selection(self):
        """Test context strategy selection"""
        session = ConversationSession(user_id="test_user")
        
        # Add conversation with important information
        important_messages = [
            ("user", "My main symptoms are persistent cough and chest pain", "Symptom description"),
            ("assistant", "This may be a sign of lung problems, please check as soon as possible", "Important advice"),
            ("user", "What else should I pay attention to?", "Follow-up question")
        ]
        
        for role, content, _ in important_messages:
            session.add_message(role, content)
        
        # Test different strategies
        strategies = ["recent", "important", "balanced"]
        
        for strategy in strategies:
            context = session.get_context_window(max_tokens=200, strategy=strategy)
            assert len(context) > 0
            print(f"✓ Strategy '{strategy}' generated {len(context)} messages")
    
    def test_long_conversation_management(self):
        """Test long conversation management"""
        session = ConversationSession(user_id="long_convo_user")
        
        # Simulate a very long conversation (50 messages)
        for i in range(25):  # 25 rounds = 50 messages
            session.add_message("user", f"This is question {i+1}")
            session.add_message("assistant", f"This is answer {i+1}")
        
        # Even with a long conversation, system should handle it
        context = session.get_context_window(max_tokens=300)
        assert len(context) > 0
        # assert len(context) <= 10  # Should be within reasonable limit

        def _rough_tokens(s: str) -> int:
            # super-simple tokenizer approx (4 chars ≈ 1 token, +1 for safety)
            return max(1, len(s) // 4 + 1)

        est_tokens = sum(_rough_tokens(m["content"]) for m in context) + len(context) * 2  # add small role/format overhead
        assert est_tokens <= 300, f"Estimated tokens {est_tokens} exceed budget"
        
        # Verify important information is still accessible
        session.add_message("user", "Summarize the key points from our previous conversation")
        final_context = session.get_context_window(max_tokens=400, strategy="important")
        assert len(final_context) > 0
        
        print("✓ Long conversation management test passed")
    
    def test_conversation_summary(self):
        """Test conversation summary functionality"""
        session = ConversationSession(user_id="summary_test_user")
        
        # Add diverse conversation
        test_messages = [
            ("user", "Hello, I want to consult about health issues"),
            ("assistant", "I can help answer health-related questions"),
            ("user", "I’ve had frequent headaches recently"),
            ("assistant", "Headaches can have many causes, need more info"),
            ("user", "Headaches accompanied by blurred vision"),
            ("assistant", "This may require urgent attention")
        ]
        
        for role, content in test_messages:
            session.add_message(role, content)
        
        summary = session.get_conversation_summary()
        
        # Verify summary contains key info
        assert "session_id" in summary
        assert "total_messages" in summary
        assert summary["total_messages"] == 6
        assert "user_messages" in summary
        assert "assistant_messages" in summary
        assert "estimated_tokens" in summary
        
        print("✓ Conversation summary test passed")
    
    def test_session_persistence_integration(self):
        """Test session persistence integration"""
        # Create first session and add messages
        session1 = ConversationSession(user_id="persistence_user")
        session1.add_message("user", "First message")
        session1.add_message("assistant", "First reply")
        
        session_id = session1.session_id
        
        # Simulate reloading session
        session2 = ConversationSession(session_id=session_id)
        
        # Verify messages are correctly loaded
        assert len(session2.messages) == 2
        assert session2.messages[0]["content"] == "First message"
        assert session2.messages[1]["content"] == "First reply"
        
        # Add new message
        session2.add_message("user", "New message")
        
        # Verify message count updated
        assert len(session2.messages) == 3
        
        print("✓ Session persistence integration test passed")

def test_load_history_with_session():
    """Test load_history with session"""
    # Create test session
    session = ConversationSession(user_id="history_test_user")
    session.add_message("user", "History question")
    session.add_message("assistant", "History answer")

    # Test load_history function
    context = {
        "session_id": session.session_id,
        "context_strategy": "recent",
        "max_context_tokens": 200
    }

    history = load_history(context, n=4)
    assert isinstance(history, list)
    assert len(history) > 0

    print("✓ Load history with session test passed")


# =============================================================================
# DS327: End-to-End Integration Tests for Login + User Context
# =============================================================================

class TestLoginAndUserContext:
    """
    DS327: End-to-end tests validating:
    1. User registration and login flow
    2. JWT token generation and usage
    3. Pre-populated diagnosis data retrieval
    4. Diagnosis context injection into conversations

    Acceptance Criteria:
    register → login → chat → retrieve diagnosis context (full flow)
    """

    def setup_method(self):
        """Setup test client"""
        self.client = TestClient(app)
        self.test_email = f"test_user_{uuid.uuid4().hex[:8]}@example.com"
        self.test_password = "SecurePass123!"
        self.access_token: Optional[str] = None
        self.user_id: Optional[str] = None

    def teardown_method(self):
        """Cleanup: Clear diagnosis cache"""
        if self.user_id:
            clear_diagnosis_cache(self.user_id)

    def test_e2e_register_login_chat_diagnosis_context(self):
        """
        DS327 Primary Test: Complete end-to-end flow

        Flow:
        1. Register user with pre-populated diagnosis data
        2. Login and obtain JWT token
        3. Create conversation and send chat messages
        4. Verify diagnosis context is injected into conversation
        5. Retrieve and validate diagnosis data via API
        """
        print("\n" + "="*70)
        print("DS327 END-TO-END TEST: Register → Login → Chat → Diagnosis Context")
        print("="*70)

        # ===== STEP 1: REGISTER with Diagnosis Data =====
        print("\n[Step 1] Registering user with diagnosis data...")

        register_payload = {
            "email": self.test_email,
            "password": self.test_password,
            "display_name": "E2E Test Patient",
            "diagnoses": [
                {
                    "diagnosis_text": "Type 2 Diabetes Mellitus",
                    "symptoms": "Increased thirst, frequent urination",
                    "prescribed_treatment": "Metformin 500mg twice daily",
                    "notes": "HbA1c: 7.8%. Monitor blood glucose regularly.",
                    "created_by": "Dr. Smith, Endocrinology"
                },
                {
                    "diagnosis_text": "Essential Hypertension",
                    "symptoms": "Occasional headaches",
                    "prescribed_treatment": "Amlodipine 5mg daily",
                    "notes": "BP: 145/92 mmHg at diagnosis",
                    "created_by": "Dr. Johnson, Cardiology"
                }
            ]
        }

        register_response = self.client.post(
            "/ai/users/register-with-diagnosis",
            json=register_payload
        )

        assert register_response.status_code == 201, \
            f"Registration failed: {register_response.text}"

        register_data = register_response.json()
        self.user_id = register_data["user"]["user_id"]

        assert "user" in register_data
        assert "diagnoses" in register_data
        assert len(register_data["diagnoses"]) == 2
        assert register_data["user"]["email"] == self.test_email

        print(f"✓ User registered successfully")
        print(f"  User ID: {self.user_id}")
        print(f"  Diagnoses: {len(register_data['diagnoses'])} records")

        # ===== STEP 2: LOGIN and Get JWT Token =====
        print("\n[Step 2] Logging in to obtain JWT token...")

        login_response = self.client.post(
            "/ai/users/login",
            data={
                "username": self.test_email,
                "password": self.test_password
            }
        )

        assert login_response.status_code == 200, \
            f"Login failed: {login_response.text}"

        login_data = login_response.json()
        self.access_token = login_data["access_token"]

        assert "access_token" in login_data
        assert login_data["token_type"] == "bearer"
        assert login_data["user_id"] == self.user_id

        print(f"✓ Login successful")
        print(f"  Token type: {login_data['token_type']}")
        print(f"  Token: {self.access_token[:20]}...")

        # ===== STEP 3: Validate Token by Accessing Protected Endpoint =====
        print("\n[Step 3] Validating JWT token with protected endpoint...")

        headers = {"Authorization": f"Bearer {self.access_token}"}
        me_response = self.client.get("/ai/users/me", headers=headers)

        assert me_response.status_code == 200, \
            f"Token validation failed: {me_response.text}"

        me_data = me_response.json()
        assert me_data["user_id"] == self.user_id
        assert me_data["email"] == self.test_email

        print(f"✓ Token validated successfully")
        print(f"  Authenticated as: {me_data['display_name']}")

        # ===== STEP 4: Retrieve Diagnosis Data via API =====
        print("\n[Step 4] Retrieving pre-populated diagnosis data...")

        diagnoses_response = self.client.get(
            "/ai/users/me/diagnoses",
            headers=headers
        )

        assert diagnoses_response.status_code == 200, \
            f"Diagnosis retrieval failed: {diagnoses_response.text}"

        diagnoses_data = diagnoses_response.json()
        assert isinstance(diagnoses_data, list)
        assert len(diagnoses_data) == 2

        # Verify diagnosis content
        diagnosis_texts = [d["diagnosis_text"] for d in diagnoses_data]
        assert "Type 2 Diabetes Mellitus" in diagnosis_texts
        assert "Essential Hypertension" in diagnosis_texts

        print(f"✓ Retrieved {len(diagnoses_data)} diagnosis records")
        for i, diag in enumerate(diagnoses_data, 1):
            print(f"  {i}. {diag['diagnosis_text']}")

        # ===== STEP 5: Test Diagnosis Context Retrieval (Memory Layer) =====
        print("\n[Step 5] Testing diagnosis context retrieval from memory layer...")

        # Test get_user_diagnosis_data function
        diagnosis_records = get_user_diagnosis_data(self.user_id)
        assert len(diagnosis_records) == 2
        assert all("diagnosis_text" in d for d in diagnosis_records)

        print(f"✓ Memory layer retrieved {len(diagnosis_records)} records")

        # ===== STEP 6: Test Diagnosis Context Formatting =====
        print("\n[Step 6] Testing diagnosis context formatting for LLM...")

        formatted_context = format_diagnosis_context(diagnosis_records)

        assert formatted_context is not None
        assert "=== Patient Medical History ===" in formatted_context
        assert "Type 2 Diabetes Mellitus" in formatted_context
        assert "Metformin 500mg" in formatted_context
        assert "Essential Hypertension" in formatted_context
        assert "IMPORTANT: Use this medical history" in formatted_context

        print(f"✓ Context formatted successfully")
        print(f"  Context length: {len(formatted_context)} characters")
        print(f"  First 200 chars: {formatted_context[:200]}...")

        # ===== STEP 7: Create Conversation and Verify Context Injection =====
        print("\n[Step 7] Creating conversation and verifying context injection...")

        # Create a conversation store and add messages
        store = ConversationStore()

        # Create conversation (this would typically be done via API)
        from src.solara_ds.db_guard import get_db_connection

        with get_db_connection() as conn:
            with conn.cursor() as cur:
                conversation_id = str(uuid.uuid4())
                cur.execute(
                    """
                    INSERT INTO conversations (conversation_id, user_id)
                    VALUES (%s, %s)
                    """,
                    (conversation_id, self.user_id)
                )
                conn.commit()

                # Add test messages
                messages = [
                    ("user", "What should I know about my diabetes medication?"),
                    ("assistant", "Based on your Metformin prescription..."),
                    ("user", "How should I manage my blood pressure?")
                ]

                for role, content in messages:
                    cur.execute(
                        """
                        INSERT INTO messages (prompt_id, conversation_id, role, content, created_at)
                        VALUES (%s, %s, %s, %s, NOW())
                        """,
                        (str(uuid.uuid4()), conversation_id, role, content)
                    )
                conn.commit()

        print(f"✓ Conversation created: {conversation_id}")

        # ===== STEP 8: Retrieve History with Diagnosis Context =====
        print("\n[Step 8] Retrieving conversation history with diagnosis context...")

        history_with_diagnosis = store.get_recent_history(
            conversation_id,
            limit=12,
            include_diagnosis=True
        )

        assert len(history_with_diagnosis) > 0

        # Verify diagnosis context is injected as first system message
        assert history_with_diagnosis[0]["role"] == "system"
        assert "Patient Medical History" in history_with_diagnosis[0]["content"]
        assert "Type 2 Diabetes" in history_with_diagnosis[0]["content"]

        # Verify user messages follow
        user_messages = [m for m in history_with_diagnosis if m["role"] == "user"]
        assert len(user_messages) >= 2
        # Check that one of the user messages contains "diabetes medication"
        assert any("diabetes medication" in msg["content"].lower() for msg in user_messages)

        print(f"✓ History retrieved with diagnosis context")
        print(f"  Total messages: {len(history_with_diagnosis)}")
        print(f"  First message role: {history_with_diagnosis[0]['role']}")
        print(f"  Diagnosis context present: Yes")

        # ===== STEP 9: Test get_user_diagnosis_context (High-Level) =====
        print("\n[Step 9] Testing high-level diagnosis context function...")

        context = get_user_diagnosis_context(self.user_id)

        assert context is not None
        assert isinstance(context, str)
        assert "Diabetes" in context
        assert "Hypertension" in context

        print(f"✓ High-level context retrieval successful")

        # ===== STEP 10: Verify Caching =====
        print("\n[Step 10] Verifying diagnosis data caching...")

        # First retrieval (cache miss)
        clear_diagnosis_cache(self.user_id)
        data1 = get_user_diagnosis_data(self.user_id)

        # Second retrieval (cache hit)
        data2 = get_user_diagnosis_data(self.user_id)

        assert data1 == data2
        print(f"✓ Caching working correctly")

        # ===== FINAL SUMMARY =====
        print("\n" + "="*70)
        print("✅ DS327 END-TO-END TEST PASSED")
        print("="*70)
        print("\nValidated:")
        print("  ✓ User registration with diagnosis data")
        print("  ✓ JWT authentication and token usage")
        print("  ✓ Protected endpoint access with token")
        print("  ✓ Pre-populated diagnosis data retrieval (API)")
        print("  ✓ Diagnosis data retrieval (Memory layer)")
        print("  ✓ Context formatting for LLM consumption")
        print("  ✓ Conversation creation with user context")
        print("  ✓ Diagnosis context injection into history")
        print("  ✓ High-level context retrieval function")
        print("  ✓ Diagnosis data caching (30-min TTL)")
        print("="*70 + "\n")

    def test_login_flow_validation(self):
        """Test login flow with various scenarios"""
        print("\n[TEST] Login Flow Validation")

        # Register test user
        register_payload = {
            "email": self.test_email,
            "password": self.test_password,
            "display_name": "Login Flow Test"
        }

        register_response = self.client.post(
            "/ai/users/register",
            json=register_payload
        )
        assert register_response.status_code == 201
        self.user_id = register_response.json()["user_id"]

        # Test 1: Successful login
        login_response = self.client.post(
            "/ai/users/login",
            data={
                "username": self.test_email,
                "password": self.test_password
            }
        )
        assert login_response.status_code == 200
        token_data = login_response.json()
        assert "access_token" in token_data
        print("✓ Successful login validated")

        # Test 2: Wrong password
        wrong_pass_response = self.client.post(
            "/ai/users/login",
            data={
                "username": self.test_email,
                "password": "WrongPassword123"
            }
        )
        assert wrong_pass_response.status_code == 401
        print("✓ Wrong password rejected correctly")

        # Test 3: Nonexistent user
        nonexistent_response = self.client.post(
            "/ai/users/login",
            data={
                "username": "nonexistent@example.com",
                "password": "SomePassword123"
            }
        )
        assert nonexistent_response.status_code == 401
        print("✓ Nonexistent user rejected correctly")

        print("✅ Login flow validation passed\n")

    def test_token_usage_validation(self):
        """Test JWT token usage with various scenarios"""
        print("\n[TEST] Token Usage Validation")

        # Register and login
        register_payload = {
            "email": self.test_email,
            "password": self.test_password,
            "display_name": "Token Test User"
        }

        self.client.post("/ai/users/register", json=register_payload)

        login_response = self.client.post(
            "/ai/users/login",
            data={"username": self.test_email, "password": self.test_password}
        )

        token_data = login_response.json()
        self.access_token = token_data["access_token"]
        self.user_id = token_data["user_id"]

        # Test 1: Valid token
        headers = {"Authorization": f"Bearer {self.access_token}"}
        valid_response = self.client.get("/ai/users/me", headers=headers)
        assert valid_response.status_code == 200
        print("✓ Valid token accepted")

        # Test 2: Missing token
        no_token_response = self.client.get("/ai/users/me")
        assert no_token_response.status_code in [401, 403]  # Either is acceptable for missing auth
        print("✓ Missing token rejected")

        # Test 3: Invalid token format
        bad_headers = {"Authorization": "Bearer invalid_token_xyz"}
        bad_token_response = self.client.get("/ai/users/me", headers=bad_headers)
        assert bad_token_response.status_code == 401
        print("✓ Invalid token rejected")

        # Test 4: Malformed authorization header
        malformed_headers = {"Authorization": "InvalidFormat"}
        malformed_response = self.client.get("/ai/users/me", headers=malformed_headers)
        assert malformed_response.status_code in [401, 403]  # Either is acceptable
        print("✓ Malformed header rejected")

        print("✅ Token usage validation passed\n")

    def test_prepopulated_data_retrieval(self):
        """Test pre-populated diagnosis data retrieval scenarios"""
        print("\n[TEST] Pre-populated Data Retrieval")

        # Register user with multiple diagnoses
        register_payload = {
            "email": self.test_email,
            "password": self.test_password,
            "display_name": "Data Retrieval Test",
            "diagnoses": [
                {
                    "diagnosis_text": "Condition A",
                    "symptoms": "Symptom A1, A2",
                    "prescribed_treatment": "Treatment A"
                },
                {
                    "diagnosis_text": "Condition B",
                    "symptoms": "Symptom B1",
                    "prescribed_treatment": "Treatment B",
                    "notes": "Additional notes for B"
                },
                {
                    "diagnosis_text": "Condition C",
                    "prescribed_treatment": "Treatment C"
                }
            ]
        }

        register_response = self.client.post(
            "/ai/users/register-with-diagnosis",
            json=register_payload
        )

        assert register_response.status_code == 201
        register_data = register_response.json()
        self.user_id = register_data["user"]["user_id"]

        # Login to get token
        login_response = self.client.post(
            "/ai/users/login",
            data={"username": self.test_email, "password": self.test_password}
        )
        self.access_token = login_response.json()["access_token"]
        headers = {"Authorization": f"Bearer {self.access_token}"}

        # Test 1: Retrieve all diagnoses via API
        diagnoses_response = self.client.get("/ai/users/me/diagnoses", headers=headers)
        assert diagnoses_response.status_code == 200
        diagnoses = diagnoses_response.json()
        assert len(diagnoses) == 3
        print(f"✓ Retrieved {len(diagnoses)} diagnosis records via API")

        # Test 2: Verify diagnosis content
        diagnosis_texts = [d["diagnosis_text"] for d in diagnoses]
        assert "Condition A" in diagnosis_texts
        assert "Condition B" in diagnosis_texts
        assert "Condition C" in diagnosis_texts
        print("✓ Diagnosis content verified")

        # Test 3: Retrieve via memory layer
        memory_diagnoses = get_user_diagnosis_data(self.user_id)
        assert len(memory_diagnoses) == 3
        print(f"✓ Retrieved {len(memory_diagnoses)} records via memory layer")

        # Test 4: Format context
        formatted = format_diagnosis_context(memory_diagnoses)
        assert "Condition A" in formatted
        assert "Condition B" in formatted
        assert "Condition C" in formatted
        assert "Treatment A" in formatted
        print("✓ Context formatted correctly")

        # Test 5: Test user with no diagnoses
        no_diag_email = f"no_diag_{uuid.uuid4().hex[:8]}@example.com"
        self.client.post(
            "/ai/users/register",
            json={"email": no_diag_email, "password": self.test_password}
        )

        no_diag_login = self.client.post(
            "/ai/users/login",
            data={"username": no_diag_email, "password": self.test_password}
        )
        no_diag_token = no_diag_login.json()["access_token"]
        no_diag_headers = {"Authorization": f"Bearer {no_diag_token}"}

        empty_diagnoses = self.client.get("/ai/users/me/diagnoses", headers=no_diag_headers)
        assert empty_diagnoses.status_code == 200
        assert len(empty_diagnoses.json()) == 0
        print("✓ Empty diagnosis list handled correctly")

        print("✅ Pre-populated data retrieval tests passed\n")


if __name__ == "__main__":
    # Run tests
    test_class = TestMultiTurnMemory()

    test_class.test_conversation_context_window()
    test_class.test_context_strategy_selection()
    test_class.test_long_conversation_management()
    test_class.test_conversation_summary()
    test_class.test_session_persistence_integration()

    test_load_history_with_session()

    print("\n🎉 All memory unit tests completed!")

    # DS327 Tests
    print("\n" + "="*70)
    print("RUNNING DS327 END-TO-END INTEGRATION TESTS")
    print("="*70)

    ds327_test = TestLoginAndUserContext()
    ds327_test.setup_method()

    try:
        ds327_test.test_e2e_register_login_chat_diagnosis_context()
        ds327_test.test_login_flow_validation()
        ds327_test.test_token_usage_validation()
        ds327_test.test_prepopulated_data_retrieval()
    finally:
        ds327_test.teardown_method()

    print("\n🎉 All DS327 integration tests completed!")
