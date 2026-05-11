#!/usr/bin/env python3
"""
Tests for User Authentication API
Tests registration, login, and JWT token validation
"""
import pytest
import uuid
from fastapi.testclient import TestClient
from api.main import app
import psycopg
from src.solara_ds.db_guard import get_db_url
import re

client = TestClient(app)


@pytest.fixture
def db_connection():
    """Provide a database connection for tests."""
    db_url = get_db_url()
    try:
        conn = psycopg.connect(db_url)
    except Exception as e:
        if isinstance(e, psycopg.OperationalError) and "@db:" in db_url:
            alt = re.sub(r"@db:(?=\d)", "@localhost:", db_url)
            conn = psycopg.connect(alt)
        else:
            raise
    yield conn
    conn.close()


@pytest.fixture
def cleanup_test_users(db_connection):
    """Clean up test users after each test."""
    yield
    # Clean up test users
    try:
        # Rollback any failed transaction first
        db_connection.rollback()
        with db_connection.cursor() as cur:
            cur.execute(
                "DELETE FROM users WHERE email LIKE 'test_%@example.com' OR email = 'testuser@example.com'"
            )
            db_connection.commit()
    except Exception:
        # If cleanup fails, rollback and continue
        db_connection.rollback()


class TestUserRegistration:
    """Test user registration endpoint."""

    def test_register_user_success(self, cleanup_test_users):
        """Test successful user registration."""
        response = client.post(
            "/ai/users/register",
            json={
                "email": f"test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Test User",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert "user_id" in data
        assert data["email"]
        assert data["display_name"] == "Test User"
        assert "password" not in data  # Password should not be returned
        assert "password_hash" not in data

    def test_register_user_with_hospital(self, cleanup_test_users, db_connection):
        """Test user registration with hospital_id."""
        # Ensure tenant exists
        with db_connection.cursor() as cur:
            cur.execute(
                "INSERT INTO tenants (tenant_id, display_name) VALUES ('TEST_HOSPITAL', 'Test Hospital') ON CONFLICT DO NOTHING"
            )
            db_connection.commit()

        response = client.post(
            "/ai/users/register",
            json={
                "email": f"test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Hospital User",
                "hospital_id": "TEST_HOSPITAL",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["hospital_id"] == "TEST_HOSPITAL"

    def test_register_user_duplicate_email(self, cleanup_test_users):
        """Test registration with duplicate email."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"

        # First registration
        response1 = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": "SecurePassword123!",
                "display_name": "Test User",
            },
        )
        assert response1.status_code == 201

        # Attempt duplicate registration
        response2 = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": "DifferentPassword456!",
                "display_name": "Another User",
            },
        )
        assert response2.status_code == 400
        assert "already exists" in response2.json()["detail"].lower()

    def test_register_user_invalid_email(self):
        """Test registration with invalid email format."""
        response = client.post(
            "/ai/users/register",
            json={
                "email": "not-an-email",
                "password": "SecurePassword123!",
                "display_name": "Test User",
            },
        )
        assert response.status_code == 422  # Validation error

    def test_register_user_short_password(self):
        """Test registration with password too short."""
        response = client.post(
            "/ai/users/register",
            json={
                "email": f"test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "short",
                "display_name": "Test User",
            },
        )
        assert response.status_code == 422  # Validation error

    def test_register_user_nonexistent_hospital(self):
        """Test registration with non-existent hospital_id."""
        response = client.post(
            "/ai/users/register",
            json={
                "email": f"test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "hospital_id": "NONEXISTENT_HOSPITAL",
            },
        )
        assert response.status_code == 400
        assert "does not exist" in response.json()["detail"].lower()


class TestUserLogin:
    """Test user login endpoint."""

    @pytest.fixture
    def registered_user(self, cleanup_test_users):
        """Create a test user for login tests."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        response = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "display_name": "Test Login User",
            },
        )
        assert response.status_code == 201
        user_data = response.json()

        return {
            "user_id": user_data["user_id"],
            "email": email,
            "password": password,
        }

    def test_login_success(self, registered_user):
        """Test successful login."""
        response = client.post(
            "/ai/users/login",
            json={
                "email": registered_user["email"],
                "password": registered_user["password"],
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["user_id"] == registered_user["user_id"]
        assert data["email"] == registered_user["email"]

    def test_login_wrong_password(self, registered_user):
        """Test login with incorrect password."""
        response = client.post(
            "/ai/users/login",
            json={
                "email": registered_user["email"],
                "password": "WrongPassword123!",
            },
        )

        assert response.status_code == 401
        assert "incorrect" in response.json()["detail"].lower()

    def test_login_nonexistent_user(self):
        """Test login with non-existent email."""
        response = client.post(
            "/ai/users/login",
            json={
                "email": "nonexistent@example.com",
                "password": "SomePassword123!",
            },
        )

        assert response.status_code == 401
        assert "incorrect" in response.json()["detail"].lower()

    def test_login_invalid_email_format(self):
        """Test login with invalid email format."""
        response = client.post(
            "/ai/users/login",
            json={
                "email": "not-an-email",
                "password": "SomePassword123!",
            },
        )
        # Either 401 (not found/unauthorized) or 422 (validation error) is acceptable
        assert response.status_code in [401, 422]


class TestAuthenticatedEndpoints:
    """Test endpoints that require authentication."""

    @pytest.fixture
    def authenticated_user(self, cleanup_test_users):
        """Register and login a user, return token."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register
        reg_response = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "display_name": "Auth Test User",
            },
        )
        assert reg_response.status_code == 201

        # Login
        login_response = client.post(
            "/ai/users/login",
            json={"email": email, "password": password},
        )
        assert login_response.status_code == 200
        token_data = login_response.json()

        return {
            "token": token_data["access_token"],
            "user_id": token_data["user_id"],
            "email": email,
        }

    def test_get_current_user_success(self, authenticated_user):
        """Test getting current user info with valid token."""
        response = client.get(
            "/ai/users/me",
            headers={"Authorization": f"Bearer {authenticated_user['token']}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["user_id"] == authenticated_user["user_id"]
        assert data["email"] == authenticated_user["email"]
        assert "password" not in data

    def test_get_current_user_no_token(self):
        """Test getting current user without token."""
        response = client.get("/ai/users/me")
        assert response.status_code == 403  # Forbidden without auth

    def test_get_current_user_invalid_token(self):
        """Test getting current user with invalid token."""
        response = client.get(
            "/ai/users/me",
            headers={"Authorization": "Bearer invalid_token_here"},
        )
        assert response.status_code == 401  # Unauthorized


class TestTokenValidation:
    """Test JWT token validation."""

    def test_token_contains_user_info(self, cleanup_test_users):
        """Test that JWT token contains correct user information."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register
        client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "display_name": "Token Test User",
            },
        )

        # Login
        login_response = client.post(
            "/ai/users/login",
            json={"email": email, "password": password},
        )
        token = login_response.json()["access_token"]

        # Use token to get user info
        user_response = client.get(
            "/ai/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert user_response.status_code == 200
        user_data = user_response.json()
        assert user_data["email"] == email


class TestMultiTenantAuthentication:
    """Test authentication with multi-tenant support."""

    @pytest.fixture
    def setup_tenants(self, db_connection):
        """Create test tenants."""
        try:
            # Rollback any failed transaction first
            db_connection.rollback()
            with db_connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO tenants (tenant_id, display_name)
                    VALUES ('HOSPITAL_A', 'Hospital A'),
                           ('HOSPITAL_B', 'Hospital B')
                    ON CONFLICT DO NOTHING
                    """
                )
                db_connection.commit()
        except Exception:
            db_connection.rollback()
            raise

    def test_same_email_different_hospitals(
        self, setup_tenants, cleanup_test_users
    ):
        """Test that same email can be registered in different hospitals."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register in Hospital A
        response_a = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "hospital_id": "HOSPITAL_A",
            },
        )
        assert response_a.status_code == 201

        # Register same email in Hospital B
        response_b = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "hospital_id": "HOSPITAL_B",
            },
        )
        assert response_b.status_code == 201

        # Different user_ids
        assert response_a.json()["user_id"] != response_b.json()["user_id"]

    def test_login_with_specific_hospital(self, setup_tenants, cleanup_test_users):
        """Test login with specific hospital_id."""
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register in Hospital A
        client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "hospital_id": "HOSPITAL_A",
            },
        )

        # Login with Hospital A
        response = client.post(
            "/ai/users/login",
            json={
                "email": email,
                "password": password,
                "hospital_id": "HOSPITAL_A",
            },
        )
        assert response.status_code == 200
        assert response.json()["hospital_id"] == "HOSPITAL_A"

        # Try login with wrong hospital
        response_wrong = client.post(
            "/ai/users/login",
            json={
                "email": email,
                "password": password,
                "hospital_id": "HOSPITAL_B",
            },
        )
        assert response_wrong.status_code == 401  # Should fail
