"""Unit tests for FHIR resource builder."""
from __future__ import annotations

import pytest
from models import Gender, ICD10Code, PatientEnrollmentRequest, SOAPNote
from services.fhir import (
    build_patient,
    build_encounter,
    build_condition,
    build_clinical_note,
)


def test_build_patient_required_fields(sample_enrollment_data):
    req = PatientEnrollmentRequest(**sample_enrollment_data)
    resource = build_patient(req, patient_id="test-pid-001")

    assert resource["resourceType"] == "Patient"
    assert resource["id"] == "test-pid-001"
    assert resource["name"][0]["text"] == "Ramesh Kumar"
    assert resource["gender"] == "male"
    assert resource["communication"][0]["language"]["text"] == "kannada"
    assert resource["telecom"][0]["value"] == "9876543210"


def test_build_patient_generates_id_when_not_provided(sample_enrollment_data):
    req = PatientEnrollmentRequest(**sample_enrollment_data)
    r1 = build_patient(req)
    r2 = build_patient(req)
    assert r1["id"] != r2["id"]


def test_build_encounter_fields():
    enc = build_encounter(
        patient_fhir_id="pat-001",
        encounter_id="enc-001",
        chief_complaint="Fever and cough",
    )
    assert enc["resourceType"] == "Encounter"
    assert enc["id"] == "enc-001"
    assert enc["subject"]["reference"] == "Patient/pat-001"
    assert enc["status"] == "in-progress"
    assert enc["reasonCode"][0]["text"] == "Fever and cough"


def test_build_condition_icd10():
    icd = ICD10Code(code="J18.9", description="Pneumonia, unspecified", confidence=0.88)
    cond = build_condition("pat-001", "enc-001", icd, condition_id="cond-001")

    assert cond["resourceType"] == "Condition"
    assert cond["code"]["coding"][0]["code"] == "J18.9"
    assert cond["subject"]["reference"] == "Patient/pat-001"
    assert cond["verificationStatus"]["coding"][0]["code"] == "confirmed"


def test_build_condition_low_confidence_is_provisional():
    icd = ICD10Code(code="J06.9", description="URTI", confidence=0.45)
    cond = build_condition("pat-001", "enc-001", icd)
    assert cond["verificationStatus"]["coding"][0]["code"] == "provisional"


def test_build_clinical_note_base64():
    import base64
    soap = SOAPNote(
        subjective="Fever 3 days",
        objective="Temp 38.8",
        assessment="Pneumonia",
        plan="Antibiotics",
    )
    note = build_clinical_note("pat-001", "enc-001", soap, note_id="note-001")

    assert note["resourceType"] == "DocumentReference"
    content_data = note["content"][0]["attachment"]["data"]
    decoded = base64.b64decode(content_data).decode()
    assert "SUBJECTIVE:" in decoded
    assert "Pneumonia" in decoded
