#!/usr/bin/env python3
"""
Test suite for User and Diagnosis table schema validation.
Tests for task ds323: Create User & Diagnosis Tables (Migration)
"""
import os
import uuid
import psycopg
import pytest
from src.solara_ds.db_guard import get_db_url


# --------------------
# Fixtures
# --------------------


@pytest.fixture(scope="module")
def db_conn():
    """Establish a database connection for the test module."""
    dsn = get_db_url()
    assert dsn, "DATABASE_URL / DSN is empty (get_db_url() returned falsy value)."

    conn = psycopg.connect(dsn)
    yield conn
    conn.close()


@pytest.fixture
def cursor(db_conn):
    """Provide a fresh cursor for each test."""
    cur = db_conn.cursor()
    yield cur
    db_conn.commit()
    cur.close()


# --------------------
# Test: Table Existence
# --------------------


def test_users_table_exists(cursor):
    """Verify that the users table exists in the database."""
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_name = 'users'
        );
        """
    )
    exists = cursor.fetchone()[0]
    assert exists, "Users table does not exist in the database"


def test_diagnosis_table_exists(cursor):
    """Verify that the diagnosis table exists in the database."""
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_name = 'diagnosis'
        );
        """
    )
    exists = cursor.fetchone()[0]
    assert exists, "Diagnosis table does not exist in the database"


# --------------------
# Test: Users Table Schema
# --------------------


def test_users_table_columns(cursor):
    """Verify that the users table has the required columns."""
    cursor.execute(
        """
        SELECT column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
        AND table_name = 'users'
        ORDER BY ordinal_position;
        """
    )
    columns = {row[0]: {"type": row[1], "nullable": row[2]} for row in cursor.fetchall()}

    # Check required columns exist
    assert "user_id" in columns, "user_id column missing"
    assert "email" in columns, "email column missing"
    assert "password_hash" in columns, "password_hash column missing"
    assert "hospital_id" in columns, "hospital_id (tenant_id) column missing"
    assert "created_at" in columns, "created_at column missing"

    # Check data types
    assert columns["user_id"]["type"] == "uuid", "user_id should be uuid type"
    assert columns["email"]["type"] == "text", "email should be text type"
    assert columns["password_hash"]["type"] == "text", "password_hash should be text type"
    assert columns["hospital_id"]["type"] == "text", "hospital_id should be text type"
    assert "timestamp" in columns["created_at"]["type"], "created_at should be timestamp type"

    # Check nullable constraints
    assert columns["user_id"]["nullable"] == "NO", "user_id should be NOT NULL"
    assert columns["email"]["nullable"] == "NO", "email should be NOT NULL"
    assert columns["password_hash"]["nullable"] == "NO", "password_hash should be NOT NULL"


def test_users_table_primary_key(cursor):
    """Verify that the users table has a primary key on user_id."""
    cursor.execute(
        """
        SELECT constraint_name
        FROM information_schema.table_constraints
        WHERE table_schema = 'public'
        AND table_name = 'users'
        AND constraint_type = 'PRIMARY KEY';
        """
    )
    result = cursor.fetchone()
    assert result is not None, "Users table should have a primary key"


def test_users_table_foreign_key_to_tenants(cursor):
    """Verify that the users table has a foreign key to tenants."""
    cursor.execute(
        """
        SELECT constraint_name, column_name
        FROM information_schema.key_column_usage
        WHERE table_schema = 'public'
        AND table_name = 'users'
        AND constraint_name LIKE '%fkey%';
        """
    )
    fkeys = cursor.fetchall()
    assert len(fkeys) > 0, "Users table should have at least one foreign key"

    # Check that hospital_id has a foreign key
    fkey_columns = [row[1] for row in fkeys]
    assert "hospital_id" in fkey_columns, "hospital_id should have a foreign key constraint"


# --------------------
# Test: Diagnosis Table Schema
# --------------------


def test_diagnosis_table_columns(cursor):
    """Verify that the diagnosis table has the required columns."""
    cursor.execute(
        """
        SELECT column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
        AND table_name = 'diagnosis'
        ORDER BY ordinal_position;
        """
    )
    columns = {row[0]: {"type": row[1], "nullable": row[2]} for row in cursor.fetchall()}

    # Check required columns exist
    assert "diagnosis_id" in columns, "diagnosis_id column missing"
    assert "user_id" in columns, "user_id column missing"
    assert "diagnosis_text" in columns, "diagnosis_text column missing"
    assert "symptoms" in columns, "symptoms column missing"
    assert "created_at" in columns, "created_at column missing"

    # Check data types
    assert columns["diagnosis_id"]["type"] == "uuid", "diagnosis_id should be uuid type"
    assert columns["user_id"]["type"] == "uuid", "user_id should be uuid type"
    assert columns["diagnosis_text"]["type"] == "text", "diagnosis_text should be text type"
    assert columns["symptoms"]["type"] == "text", "symptoms should be text type"

    # Check nullable constraints
    assert columns["diagnosis_id"]["nullable"] == "NO", "diagnosis_id should be NOT NULL"
    assert columns["user_id"]["nullable"] == "NO", "user_id should be NOT NULL"
    assert columns["diagnosis_text"]["nullable"] == "NO", "diagnosis_text should be NOT NULL"


def test_diagnosis_table_primary_key(cursor):
    """Verify that the diagnosis table has a primary key on diagnosis_id."""
    cursor.execute(
        """
        SELECT constraint_name
        FROM information_schema.table_constraints
        WHERE table_schema = 'public'
        AND table_name = 'diagnosis'
        AND constraint_type = 'PRIMARY KEY';
        """
    )
    result = cursor.fetchone()
    assert result is not None, "Diagnosis table should have a primary key"


def test_diagnosis_table_foreign_key_to_users(cursor):
    """Verify that the diagnosis table has a foreign key to users."""
    cursor.execute(
        """
        SELECT constraint_name, column_name
        FROM information_schema.key_column_usage
        WHERE table_schema = 'public'
        AND table_name = 'diagnosis'
        AND constraint_name LIKE '%fkey%';
        """
    )
    fkeys = cursor.fetchall()
    assert len(fkeys) > 0, "Diagnosis table should have at least one foreign key"

    # Check that user_id has a foreign key
    fkey_columns = [row[1] for row in fkeys]
    assert "user_id" in fkey_columns, "user_id should have a foreign key constraint"


def test_diagnosis_table_indexes(cursor):
    """Verify that the diagnosis table has appropriate indexes."""
    cursor.execute(
        """
        SELECT indexname
        FROM pg_indexes
        WHERE schemaname = 'public'
        AND tablename = 'diagnosis';
        """
    )
    indexes = [row[0] for row in cursor.fetchall()]

    # Check for user_id index
    assert any("user_id" in idx for idx in indexes), "Should have an index on user_id"

    # Check for created_at index
    assert any("created_at" in idx for idx in indexes), "Should have an index on created_at"


# --------------------
# Test: Data Operations
# --------------------


def test_insert_user_and_diagnosis(cursor, db_conn):
    """Test inserting a user and associated diagnosis record."""
    # First, ensure we have a tenant
    test_tenant_id = "test_hospital_001"
    cursor.execute(
        """
        INSERT INTO tenants(tenant_id, display_name, status)
        VALUES (%s, %s, %s)
        ON CONFLICT (tenant_id) DO NOTHING;
        """,
        (test_tenant_id, "Test Hospital", "active")
    )
    db_conn.commit()

    # Insert a test user
    test_user_id = uuid.uuid4()
    test_email = f"test_{uuid.uuid4()}@example.com"

    cursor.execute(
        """
        INSERT INTO users(user_id, email, password_hash, hospital_id)
        VALUES (%s, %s, %s, %s)
        RETURNING user_id;
        """,
        (test_user_id, test_email, "hashed_password_123", test_tenant_id)
    )
    inserted_user_id = cursor.fetchone()[0]
    assert inserted_user_id == test_user_id, "User insertion failed"

    # Insert a diagnosis for the user
    test_diagnosis_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO diagnosis(diagnosis_id, user_id, diagnosis_text, symptoms)
        VALUES (%s, %s, %s, %s)
        RETURNING diagnosis_id;
        """,
        (test_diagnosis_id, test_user_id, "Type 2 Diabetes", "Increased thirst, frequent urination")
    )
    inserted_diagnosis_id = cursor.fetchone()[0]
    assert inserted_diagnosis_id == test_diagnosis_id, "Diagnosis insertion failed"

    # Verify the relationship
    cursor.execute(
        """
        SELECT d.diagnosis_text, u.email
        FROM diagnosis d
        JOIN users u ON d.user_id = u.user_id
        WHERE d.diagnosis_id = %s;
        """,
        (test_diagnosis_id,)
    )
    result = cursor.fetchone()
    assert result is not None, "Failed to retrieve joined data"
    assert result[0] == "Type 2 Diabetes", "Diagnosis text mismatch"
    assert result[1] == test_email, "User email mismatch"

    # Cleanup
    cursor.execute("DELETE FROM diagnosis WHERE diagnosis_id = %s;", (test_diagnosis_id,))
    cursor.execute("DELETE FROM users WHERE user_id = %s;", (test_user_id,))
    db_conn.commit()


def test_cascade_delete_diagnosis_on_user_delete(cursor, db_conn):
    """Test that deleting a user cascades to delete their diagnosis records."""
    # First, ensure we have a tenant
    test_tenant_id = "test_hospital_002"
    cursor.execute(
        """
        INSERT INTO tenants(tenant_id, display_name, status)
        VALUES (%s, %s, %s)
        ON CONFLICT (tenant_id) DO NOTHING;
        """,
        (test_tenant_id, "Test Hospital 2", "active")
    )
    db_conn.commit()

    # Insert a test user
    test_user_id = uuid.uuid4()
    test_email = f"cascade_test_{uuid.uuid4()}@example.com"

    cursor.execute(
        """
        INSERT INTO users(user_id, email, password_hash, hospital_id)
        VALUES (%s, %s, %s, %s);
        """,
        (test_user_id, test_email, "hashed_password_456", test_tenant_id)
    )

    # Insert a diagnosis for the user
    test_diagnosis_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO diagnosis(diagnosis_id, user_id, diagnosis_text, symptoms)
        VALUES (%s, %s, %s, %s);
        """,
        (test_diagnosis_id, test_user_id, "Hypertension", "High blood pressure, headaches")
    )
    db_conn.commit()

    # Delete the user
    cursor.execute("DELETE FROM users WHERE user_id = %s;", (test_user_id,))
    db_conn.commit()

    # Verify the diagnosis was also deleted (CASCADE)
    cursor.execute(
        """
        SELECT COUNT(*) FROM diagnosis WHERE diagnosis_id = %s;
        """,
        (test_diagnosis_id,)
    )
    count = cursor.fetchone()[0]
    assert count == 0, "Diagnosis should have been deleted when user was deleted (CASCADE)"
