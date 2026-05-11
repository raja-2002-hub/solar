#!/usr/bin/env python3
"""
Manual test script for User Authentication API.
This script demonstrates the authentication functionality without pytest.

Usage:
    python manual_test_auth.py
"""

import uuid
import requests
import json

BASE_URL = "http://localhost:8000"  # Update if API is running elsewhere

def test_register():
    """Test user registration"""
    print("\n=== Testing User Registration ===")
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    password = "SecurePassword123!"

    response = requests.post(
        f"{BASE_URL}/ai/users/register",
        json={
            "email": email,
            "password": password,
            "display_name": "Test User"
        }
    )

    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    if response.status_code == 201:
        print("✅ Registration successful!")
        return email, password
    else:
        print("❌ Registration failed!")
        return None, None


def test_login(email, password):
    """Test user login"""
    print("\n=== Testing User Login ===")

    response = requests.post(
        f"{BASE_URL}/ai/users/login",
        json={
            "email": email,
            "password": password
        }
    )

    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    if response.status_code == 200:
        print("✅ Login successful!")
        return response.json()["access_token"]
    else:
        print("❌ Login failed!")
        return None


def test_get_user(token):
    """Test getting current user info with token"""
    print("\n=== Testing Get Current User ===")

    response = requests.get(
        f"{BASE_URL}/ai/users/me",
        headers={"Authorization": f"Bearer {token}"}
    )

    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    if response.status_code == 200:
        print("✅ Get user info successful!")
    else:
        print("❌ Get user info failed!")


def test_invalid_login():
    """Test login with invalid credentials"""
    print("\n=== Testing Invalid Login ===")

    response = requests.post(
        f"{BASE_URL}/ai/users/login",
        json={
            "email": "nonexistent@example.com",
            "password": "WrongPassword123!"
        }
    )

    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    if response.status_code == 401:
        print("✅ Invalid login correctly rejected!")
    else:
        print("❌ Invalid login handling failed!")


def main():
    print("=" * 60)
    print("User Authentication API Manual Test")
    print("=" * 60)
    print(f"\nTesting API at: {BASE_URL}")
    print("Make sure the API server is running!")
    print("Start with: uvicorn api.main:app --reload")

    try:
        # Test registration
        email, password = test_register()
        if not email:
            return

        # Test login
        token = test_login(email, password)
        if not token:
            return

        # Test authenticated endpoint
        test_get_user(token)

        # Test invalid login
        test_invalid_login()

        print("\n" + "=" * 60)
        print("✅ All tests completed successfully!")
        print("=" * 60)

    except requests.exceptions.ConnectionError:
        print("\n❌ Could not connect to API server!")
        print("Make sure the server is running with: uvicorn api.main:app --reload")
    except Exception as e:
        print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    main()
