#!/usr/bin/env python3
import time
import pytest
from fastapi.testclient import TestClient
from api.main import app

client = TestClient(app)

def test_conversation_performance():
    print("=== Conversation System Performance Test ===")
    
    # Create session
    response = client.post("/ai/sessions", json={})
    session_id = response.json()["session_id"]
    
    # Test response time
    test_queries = [
        "Simple health consultation",
        "Complex medical problem description",
        "Follow-up question in multi-turn conversation",
        "Query requiring contextual understanding"
    ]
    
    response_times = []
    
    for i, query in enumerate(test_queries):
        start_time = time.time()
        
        response = client.post("/ai/answer", json={
            "query": query,
            "session_id": session_id,
            "k": 3
        })
        
        end_time = time.time()
        response_time = end_time - start_time
        response_times.append(response_time)
        
        assert response.status_code == 200
        print(f"✓ Query {i+1}: {response_time:.2f} seconds")
    
    # Performance analysis
    avg_time = sum(response_times) / len(response_times)
    max_time = max(response_times)
    
    print(f"\nPerformance Statistics:")
    print(f"Average response time: {avg_time:.2f} seconds")
    print(f"Maximum response time: {max_time:.2f} seconds")
    print(f"Total test queries: {len(test_queries)}")
    
    # Performance requirement: average response time should be less than 5 seconds
    assert avg_time < 5.0, f"Average response time {avg_time:.2f} seconds exceeded 5s limit"
    assert max_time < 10.0, f"Maximum response time {max_time:.2f} seconds exceeded 10s limit"
    
    print("🎉 Performance test passed!")

def test_concurrent_sessions():
    """Test concurrent session handling"""
    print("\n=== Concurrent Sessions Test ===")
    
    # Create multiple sessions
    sessions = []
    for i in range(3):
        response = client.post("/ai/sessions", json={
            "user_id": f"concurrent_user_{i}"
        })
        sessions.append(response.json()["session_id"])
    
    # Simulate concurrent requests
    import threading
    
    results = []
    
    def make_request(session_id, query_num):
        response = client.post("/ai/answer", json={
            "query": f"Concurrent test query {query_num}",
            "session_id": session_id,
            "k": 2
        })
        results.append((session_id, response.status_code))
    
    threads = []
    for i, session_id in enumerate(sessions):
        thread = threading.Thread(target=make_request, args=(session_id, i))
        threads.append(thread)
        thread.start()
    
    # Wait for all threads to finish
    for thread in threads:
        thread.join()
    
    # Verify all requests succeeded
    for session_id, status_code in results:
        assert status_code == 200, f"Session {session_id} request failed"
    
    print("✓ Concurrent sessions test passed")

if __name__ == "__main__":
    test_conversation_performance()
    test_concurrent_sessions()
    print("\n🎊 All performance tests completed!")
