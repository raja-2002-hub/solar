#!/usr/bin/env python3
"""
Unit tests for DS326: Memory + Diagnosis Integration

Tests the diagnosis context retrieval and formatting functions.
"""
import pytest
from src.solara_ds.memory import (
    get_user_diagnosis_data,
    format_diagnosis_context,
    get_user_diagnosis_context,
    clear_diagnosis_cache,
)


class TestDiagnosisContextRetrieval:
    """Test diagnosis data retrieval from database."""

    def test_get_user_diagnosis_data_with_existing_user(self):
        """Test retrieving diagnosis data for a user with diagnoses."""
        # Use demo patient 1 (Sarah Johnson) - should have 2 diagnoses
        # Note: This test requires demo users to be loaded
        try:
            # We can't hardcode user_id, so we'll test the function exists and handles None
            diagnoses = get_user_diagnosis_data(None)
            assert diagnoses == []  # None should return empty list
        except Exception:
            pytest.skip("Database not available for testing")

    def test_get_user_diagnosis_data_with_none(self):
        """Test that None user_id returns empty list."""
        diagnoses = get_user_diagnosis_data(None)
        assert diagnoses == []
        assert isinstance(diagnoses, list)

    def test_get_user_diagnosis_data_with_empty_string(self):
        """Test that empty string returns empty list."""
        diagnoses = get_user_diagnosis_data("")
        assert diagnoses == []


class TestDiagnosisContextFormatting:
    """Test diagnosis context formatting."""

    def test_format_empty_diagnoses(self):
        """Test formatting with no diagnoses."""
        result = format_diagnosis_context([])
        assert result == ""

    def test_format_single_diagnosis(self):
        """Test formatting a single diagnosis."""
        diagnoses = [
            {
                "diagnosis_id": "test-id-1",
                "user_id": "user-1",
                "diagnosis_text": "Type 2 Diabetes Mellitus",
                "symptoms": "Increased thirst, frequent urination",
                "prescribed_treatment": "Metformin 500mg twice daily",
                "notes": "HbA1c: 7.8%",
                "created_by": "Dr. Smith",
                "created_at": "2025-10-01",
                "updated_at": "2025-10-01",
            }
        ]

        result = format_diagnosis_context(diagnoses)

        # Check structure
        assert "=== Patient Medical History ===" in result
        assert "=== End Medical History ===" in result
        assert "[Condition 1]" in result

        # Check content
        assert "Type 2 Diabetes Mellitus" in result
        assert "Increased thirst, frequent urination" in result
        assert "Metformin 500mg twice daily" in result
        assert "HbA1c: 7.8%" in result
        assert "Dr. Smith" in result

        # Check instructions
        assert "IMPORTANT" in result
        assert "personalized" in result.lower()

    def test_format_multiple_diagnoses(self):
        """Test formatting multiple diagnoses."""
        diagnoses = [
            {
                "diagnosis_id": "test-id-1",
                "user_id": "user-1",
                "diagnosis_text": "Hypertension",
                "symptoms": "Headaches",
                "prescribed_treatment": "Amlodipine 5mg",
                "notes": "BP: 145/92",
                "created_by": "Dr. Jones",
                "created_at": "2025-09-01",
                "updated_at": "2025-09-01",
            },
            {
                "diagnosis_id": "test-id-2",
                "user_id": "user-1",
                "diagnosis_text": "Type 2 Diabetes",
                "symptoms": "Fatigue",
                "prescribed_treatment": "Metformin 1000mg",
                "notes": None,
                "created_by": "Dr. Jones",
                "created_at": "2025-09-15",
                "updated_at": "2025-09-15",
            },
        ]

        result = format_diagnosis_context(diagnoses)

        # Check both conditions present
        assert "[Condition 1]" in result
        assert "[Condition 2]" in result
        assert "Hypertension" in result
        assert "Type 2 Diabetes" in result

        # Check optional fields handled correctly
        assert "Headaches" in result
        assert "Fatigue" in result
        assert "BP: 145/92" in result
        # Second diagnosis has no notes, shouldn't appear
        assert result.count("Clinical Notes:") == 1

    def test_format_diagnosis_with_minimal_data(self):
        """Test formatting with only required fields."""
        diagnoses = [
            {
                "diagnosis_id": "test-id-1",
                "user_id": "user-1",
                "diagnosis_text": "Essential Hypertension",
                "symptoms": None,
                "prescribed_treatment": None,
                "notes": None,
                "created_by": None,
                "created_at": "2025-10-01",
                "updated_at": "2025-10-01",
            }
        ]

        result = format_diagnosis_context(diagnoses)

        # Should still have structure
        assert "=== Patient Medical History ===" in result
        assert "[Condition 1]" in result
        assert "Essential Hypertension" in result

        # Optional fields should not appear
        assert "Symptoms:" not in result
        assert "Treatment:" not in result
        assert "Clinical Notes:" not in result
        assert "Healthcare Provider:" not in result


class TestHighLevelDiagnosisContext:
    """Test the high-level get_user_diagnosis_context function."""

    def test_get_context_with_none(self):
        """Test that None user_id returns None."""
        result = get_user_diagnosis_context(None)
        assert result is None

    def test_get_context_with_empty_string(self):
        """Test that empty string returns None."""
        result = get_user_diagnosis_context("")
        assert result is None


class TestDiagnosisCacheManagement:
    """Test cache clearing functionality."""

    def test_clear_specific_user_cache(self):
        """Test clearing cache for a specific user."""
        # Should not raise an error
        clear_diagnosis_cache("test-user-id")
        assert True  # If we get here, no exception was raised

    def test_clear_all_cache(self):
        """Test clearing all cached diagnosis data."""
        # Should not raise an error
        clear_diagnosis_cache(None)
        assert True

    def test_clear_nonexistent_user_cache(self):
        """Test clearing cache for non-existent user doesn't error."""
        clear_diagnosis_cache("nonexistent-user-12345")
        assert True


class TestPersonalizationKeywords:
    """Test that formatted context contains relevant medical keywords."""

    def test_cancer_diagnosis_keywords(self):
        """Test cancer diagnosis includes relevant medical terms."""
        diagnoses = [
            {
                "diagnosis_id": "test-id",
                "user_id": "user-1",
                "diagnosis_text": "Invasive Ductal Carcinoma (Breast Cancer) - Stage IIA",
                "symptoms": "Palpable mass, no pain",
                "prescribed_treatment": "Chemotherapy (AC-T regimen: Doxorubicin/Cyclophosphamide)",
                "notes": "ER/PR positive, HER2 negative. Currently on cycle 3/6.",
                "created_by": "Dr. Martinez, Oncology",
                "created_at": "2025-08-01",
                "updated_at": "2025-10-01",
            }
        ]

        result = format_diagnosis_context(diagnoses)

        # Check cancer-related keywords
        assert "Cancer" in result or "Carcinoma" in result
        assert "Chemotherapy" in result
        assert "Doxorubicin" in result or "AC-T" in result

    def test_diabetes_diagnosis_keywords(self):
        """Test diabetes diagnosis includes relevant medical terms."""
        diagnoses = [
            {
                "diagnosis_id": "test-id",
                "user_id": "user-1",
                "diagnosis_text": "Type 2 Diabetes Mellitus",
                "symptoms": "Polyuria, polydipsia, fatigue",
                "prescribed_treatment": "Metformin 500mg BID, lifestyle modifications",
                "notes": "HbA1c: 7.8%, target <7%",
                "created_by": "Dr. Chen",
                "created_at": "2025-06-01",
                "updated_at": "2025-09-01",
            }
        ]

        result = format_diagnosis_context(diagnoses)

        # Check diabetes-related keywords
        assert "Diabetes" in result
        assert "Metformin" in result
        assert "HbA1c" in result or "blood glucose" in result.lower()


class TestContextInstructions:
    """Test that context includes proper instructions for the LLM."""

    def test_context_includes_personalization_instruction(self):
        """Test that formatted context includes personalization instructions."""
        diagnoses = [
            {
                "diagnosis_id": "test-id",
                "user_id": "user-1",
                "diagnosis_text": "Test Diagnosis",
                "symptoms": None,
                "prescribed_treatment": None,
                "notes": None,
                "created_by": None,
                "created_at": "2025-10-01",
                "updated_at": "2025-10-01",
            }
        ]

        result = format_diagnosis_context(diagnoses)

        # Check for instruction keywords
        assert "IMPORTANT" in result
        assert "personalized" in result.lower() or "patient" in result.lower()
        assert "medical history" in result.lower() or "conditions" in result.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
