#!/usr/bin/env python3
"""
Test suite for Diagnosis Data Storage and Retrieval API (DS325)

Tests registration with diagnosis data, retrieval, and authorization.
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
def cleanup_test_data(db_connection):
    """Clean up test users and diagnosis data after tests."""
    yield
    # Clean up test data
    with db_connection.cursor() as cur:
        cur.execute(
            "DELETE FROM users WHERE email LIKE 'diag_test_%@example.com'"
        )
        db_connection.commit()


class TestUserRegistrationWithDiagnosis:
    """Test user registration with pre-populated diagnosis data."""

    def test_register_with_single_diagnosis(self, cleanup_test_data):
        """Test registering a user with a single diagnosis."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Test Patient",
                "diagnoses": [
                    {
                        "diagnosis_text": "Type 2 Diabetes Mellitus",
                        "symptoms": "Increased thirst, frequent urination",
                        "prescribed_treatment": "Metformin 500mg twice daily",
                        "notes": "HbA1c: 7.8%",
                        "created_by": "Dr. Smith"
                    }
                ]
            },
        )

        assert response.status_code == 201
        data = response.json()
        # Response has nested structure: {"user": {...}, "diagnoses": [...]}
        assert "user" in data
        assert "user_id" in data["user"]
        assert data["user"]["email"]
        assert "diagnoses" in data
        assert len(data["diagnoses"]) == 1
        assert data["diagnoses"][0]["diagnosis_text"] == "Type 2 Diabetes Mellitus"
        assert data["diagnoses"][0]["symptoms"] == "Increased thirst, frequent urination"
        assert "diagnosis_id" in data["diagnoses"][0]

    def test_register_with_multiple_diagnoses(self, cleanup_test_data):
        """Test registering a user with multiple diagnosis records."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Multi-Diagnosis Patient",
                "diagnoses": [
                    {
                        "diagnosis_text": "Hypertension",
                        "symptoms": "Occasional headaches",
                        "prescribed_treatment": "Amlodipine 5mg daily",
                        "created_by": "Dr. Johnson"
                    },
                    {
                        "diagnosis_text": "Type 2 Diabetes",
                        "symptoms": "Fatigue, increased thirst",
                        "prescribed_treatment": "Metformin 1000mg twice daily",
                        "created_by": "Dr. Johnson"
                    },
                    {
                        "diagnosis_text": "Hyperlipidemia",
                        "symptoms": "Asymptomatic",
                        "prescribed_treatment": "Atorvastatin 20mg at bedtime",
                        "created_by": "Dr. Johnson"
                    }
                ]
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert len(data["diagnoses"]) == 3
        diagnosis_texts = [d["diagnosis_text"] for d in data["diagnoses"]]
        assert "Hypertension" in diagnosis_texts
        assert "Type 2 Diabetes" in diagnosis_texts
        assert "Hyperlipidemia" in diagnosis_texts

    def test_register_without_diagnosis(self, cleanup_test_data):
        """Test registering a user without diagnosis data (optional field)."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "No Diagnosis Patient"
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["diagnoses"] == []

    def test_register_with_minimal_diagnosis_data(self, cleanup_test_data):
        """Test registering with only required diagnosis fields."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Minimal Data Patient",
                "diagnoses": [
                    {
                        "diagnosis_text": "Essential Hypertension"
                        # All other fields are optional
                    }
                ]
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert len(data["diagnoses"]) == 1
        assert data["diagnoses"][0]["diagnosis_text"] == "Essential Hypertension"
        assert data["diagnoses"][0]["symptoms"] is None
        assert data["diagnoses"][0]["prescribed_treatment"] is None


class TestDiagnosisRetrieval:
    """Test diagnosis data retrieval endpoints."""

    @pytest.fixture
    def user_with_diagnoses(self, cleanup_test_data):
        """Create a test user with diagnosis data and return credentials + token."""
        email = f"diag_test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register user with diagnoses
        reg_response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": email,
                "password": password,
                "display_name": "Diagnosis Test User",
                "diagnoses": [
                    {
                        "diagnosis_text": "Asthma",
                        "symptoms": "Wheezing, shortness of breath",
                        "prescribed_treatment": "Albuterol inhaler PRN",
                        "created_by": "Dr. Williams"
                    },
                    {
                        "diagnosis_text": "Seasonal Allergies",
                        "symptoms": "Sneezing, runny nose",
                        "prescribed_treatment": "Cetirizine 10mg daily",
                        "created_by": "Dr. Williams"
                    }
                ]
            },
        )
        assert reg_response.status_code == 201
        user_data = reg_response.json()

        # Login to get token
        login_response = client.post(
            "/ai/users/login",
            json={"email": email, "password": password},
        )
        assert login_response.status_code == 200
        token = login_response.json()["access_token"]

        return {
            "email": email,
            "password": password,
            "user_id": user_data["user"]["user_id"],
            "token": token,
            "diagnoses": user_data["diagnoses"]
        }

    def test_get_current_user_diagnoses(self, user_with_diagnoses):
        """Test retrieving diagnoses for the current authenticated user."""
        response = client.get(
            "/ai/users/me/diagnoses",
            headers={"Authorization": f"Bearer {user_with_diagnoses['token']}"},
        )

        assert response.status_code == 200
        diagnoses = response.json()
        assert len(diagnoses) == 2
        diagnosis_texts = [d["diagnosis_text"] for d in diagnoses]
        assert "Asthma" in diagnosis_texts
        assert "Seasonal Allergies" in diagnosis_texts

    def test_get_user_diagnoses_by_id(self, user_with_diagnoses):
        """Test retrieving diagnoses by user_id."""
        response = client.get(
            f"/ai/users/{user_with_diagnoses['user_id']}/diagnoses",
            headers={"Authorization": f"Bearer {user_with_diagnoses['token']}"},
        )

        assert response.status_code == 200
        diagnoses = response.json()
        assert len(diagnoses) == 2

    def test_get_diagnoses_without_auth(self):
        """Test that diagnosis retrieval requires authentication."""
        response = client.get("/ai/users/me/diagnoses")
        assert response.status_code == 403  # Forbidden without auth

    def test_get_diagnoses_unauthorized_user(self, user_with_diagnoses, cleanup_test_data):
        """Test that users cannot access other users' diagnoses."""
        # Create another user
        other_email = f"diag_test_{uuid.uuid4().hex[:8]}@example.com"
        other_reg = client.post(
            "/ai/users/register",
            json={
                "email": other_email,
                "password": "OtherPass123!",
                "display_name": "Other User"
            },
        )
        other_user_id = other_reg.json()["user_id"]

        # Try to access first user's diagnoses with second user's token
        other_login = client.post(
            "/ai/users/login",
            json={"email": other_email, "password": "OtherPass123!"},
        )
        other_token = other_login.json()["access_token"]

        response = client.get(
            f"/ai/users/{user_with_diagnoses['user_id']}/diagnoses",
            headers={"Authorization": f"Bearer {other_token}"},
        )

        assert response.status_code == 403  # Forbidden


class TestAddDiagnosisToExistingUser:
    """Test adding diagnosis records to existing users."""

    @pytest.fixture
    def authenticated_user(self, cleanup_test_data):
        """Create and authenticate a user without initial diagnosis."""
        email = f"diag_test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePassword123!"

        # Register user
        reg_response = client.post(
            "/ai/users/register",
            json={
                "email": email,
                "password": password,
                "display_name": "Add Diagnosis Test User"
            },
        )
        assert reg_response.status_code == 201
        user_id = reg_response.json()["user_id"]

        # Login
        login_response = client.post(
            "/ai/users/login",
            json={"email": email, "password": password},
        )
        token = login_response.json()["access_token"]

        return {"user_id": user_id, "token": token}

    def test_add_diagnosis_to_user(self, authenticated_user):
        """Test adding a diagnosis to an existing user."""
        response = client.post(
            f"/ai/users/{authenticated_user['user_id']}/diagnoses",
            headers={"Authorization": f"Bearer {authenticated_user['token']}"},
            json={
                "diagnosis_text": "Migraine Headache",
                "symptoms": "Severe unilateral headache, photophobia, nausea",
                "prescribed_treatment": "Sumatriptan 50mg PRN, avoid triggers",
                "created_by": "Dr. Lee"
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["diagnosis_text"] == "Migraine Headache"
        assert "diagnosis_id" in data
        assert data["user_id"] == authenticated_user["user_id"]

    def test_add_diagnosis_unauthorized(self, authenticated_user, cleanup_test_data):
        """Test that users cannot add diagnoses to other users' accounts."""
        # Create another user
        other_email = f"diag_test_{uuid.uuid4().hex[:8]}@example.com"
        other_reg = client.post(
            "/ai/users/register",
            json={
                "email": other_email,
                "password": "OtherPass123!",
                "display_name": "Other User"
            },
        )

        # Login as other user
        other_login = client.post(
            "/ai/users/login",
            json={"email": other_email, "password": "OtherPass123!"},
        )
        other_token = other_login.json()["access_token"]

        # Try to add diagnosis to first user
        response = client.post(
            f"/ai/users/{authenticated_user['user_id']}/diagnoses",
            headers={"Authorization": f"Bearer {other_token}"},
            json={
                "diagnosis_text": "Test Diagnosis",
                "created_by": "Unauthorized"
            },
        )

        assert response.status_code == 403


class TestDiagnosisDatabaseConstraints:
    """Test database-level constraints and relationships."""

    def test_diagnosis_cascade_delete(self, db_connection, cleanup_test_data):
        """Test that diagnosis records are deleted when user is deleted."""
        email = f"diag_test_{uuid.uuid4().hex[:8]}@example.com"

        # Create user with diagnosis via API
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": email,
                "password": "SecurePassword123!",
                "display_name": "Cascade Test User",
                "diagnoses": [
                    {
                        "diagnosis_text": "Test Diagnosis",
                        "created_by": "Dr. Test"
                    }
                ]
            },
        )
        assert response.status_code == 201
        response_data = response.json()
        user_id = response_data["user"]["user_id"]
        diagnosis_id = response_data["diagnoses"][0]["diagnosis_id"]

        # Verify diagnosis exists
        with db_connection.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM diagnosis WHERE diagnosis_id = %s",
                (diagnosis_id,)
            )
            count_before = cur.fetchone()[0]
            assert count_before == 1

        # Delete user
        with db_connection.cursor() as cur:
            cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
            db_connection.commit()

        # Verify diagnosis was cascade-deleted
        with db_connection.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM diagnosis WHERE diagnosis_id = %s",
                (diagnosis_id,)
            )
            count_after = cur.fetchone()[0]
            assert count_after == 0, "Diagnosis should be cascade-deleted with user"

    def test_diagnosis_requires_valid_user(self, db_connection):
        """Test that diagnosis cannot be created with invalid user_id (foreign key constraint)."""
        with db_connection.cursor() as cur:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cur.execute(
                    """
                    INSERT INTO diagnosis (user_id, diagnosis_text)
                    VALUES (%s, %s)
                    """,
                    (str(uuid.uuid4()), "Test Diagnosis")
                )


class TestDiagnosisDataIntegrity:
    """Test data validation and integrity."""

    def test_diagnosis_text_required(self, cleanup_test_data):
        """Test that diagnosis_text is required."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Test User",
                "diagnoses": [
                    {
                        # Missing diagnosis_text
                        "symptoms": "Test symptoms"
                    }
                ]
            },
        )

        assert response.status_code == 422  # Validation error

    def test_diagnosis_timestamps_created(self, cleanup_test_data):
        """Test that created_at and updated_at timestamps are set."""
        response = client.post(
            "/ai/users/register-with-diagnosis",
            json={
                "email": f"diag_test_{uuid.uuid4().hex[:8]}@example.com",
                "password": "SecurePassword123!",
                "display_name": "Timestamp Test User",
                "diagnoses": [
                    {
                        "diagnosis_text": "Test Diagnosis",
                        "created_by": "Dr. Test"
                    }
                ]
            },
        )

        assert response.status_code == 201
        diagnosis = response.json()["diagnoses"][0]
        assert "created_at" in diagnosis
        assert "updated_at" in diagnosis
        assert diagnosis["created_at"] is not None
        assert diagnosis["updated_at"] is not None
