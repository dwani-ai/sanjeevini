"""Pytest configuration and fixtures for Sanjeevini tests."""
from __future__ import annotations

import sys
import os

# Ensure sanjeevini-server is on path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sanjeevini-server"))

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.fixture(scope="session")
def sample_transcript() -> str:
    return (
        "Patient is a 45-year-old male presenting with a 3-day history of fever, "
        "productive cough, and shortness of breath. Temperature 38.8°C, SpO2 94%. "
        "He has a history of hypertension and takes amlodipine 5mg daily. "
        "No known drug allergies. On examination, crackles heard in the right lower lobe."
    )


@pytest.fixture(scope="session")
def sample_enrollment_data() -> dict:
    return {
        "name": "Ramesh Kumar",
        "age": 45,
        "gender": "male",
        "language": "kannada",
        "phone": "9876543210",
        "chief_complaint": "Fever and cough for 3 days",
        "medical_history": "Hypertension",
        "current_medications": ["amlodipine 5mg"],
        "allergies": [],
    }


@pytest.fixture
def mock_medasr_response() -> dict:
    return {
        "text": (
            "Patient presents with fever of three days, cough with sputum, "
            "and difficulty breathing. SpO2 ninety four percent."
        ),
        "language": "kannada",
        "duration": 12.5,
        "words": [],
    }


@pytest.fixture
def mock_soap_response() -> dict:
    return {
        "subjective": "45-year-old male with 3-day fever, productive cough, dyspnoea.",
        "objective": "Temp 38.8°C, SpO2 94%, crackles right lower lobe.",
        "assessment": "Community-acquired pneumonia.",
        "plan": "Amoxicillin 500mg TDS x 7 days, follow up in 3 days.",
    }


@pytest.fixture
def mock_diagnosis_response() -> dict:
    return {
        "icd10_codes": [
            {"code": "J18.9", "description": "Pneumonia, unspecified", "confidence": 0.88},
            {"code": "J06.9", "description": "Acute upper respiratory infection", "confidence": 0.35},
        ],
        "investigations": [
            {"type": "lab", "name": "Complete Blood Count", "rationale": "To assess infection severity"},
            {"type": "imaging", "name": "Chest X-Ray", "rationale": "Confirm consolidation"},
        ],
    }
