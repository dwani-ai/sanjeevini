"""Integration tests — full pipeline: enrollment → transcription → diagnostics → FHIR.

These tests use the FastAPI TestClient with mocked external services (MedASR, MedGemma, TTS).
No live service connections are required.
"""
from __future__ import annotations

import io
import json
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import AsyncClient, ASGITransport


def _make_medasr_mock(transcript: str):
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"text": transcript, "language": "kannada", "duration": 5.0, "words": []}
    mock_resp.raise_for_status = MagicMock()
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=mock_resp)
    return client


def _make_llm_mock_sequence(responses: list[dict]):
    call_idx = [0]

    def _factory(*args, **kwargs):
        idx = call_idx[0]
        call_idx[0] += 1
        r = responses[idx % len(responses)]
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"choices": [{"message": {"content": json.dumps(r)}}]}
        mock_resp.raise_for_status = MagicMock()
        client = AsyncMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.post = AsyncMock(return_value=mock_resp)
        return client

    return _factory


SOAP_RESPONSE = {
    "subjective": "45M, fever 3 days, cough.",
    "objective": "Temp 38.8°C, SpO2 94%.",
    "assessment": "Community-acquired pneumonia.",
    "plan": "Amoxicillin 500mg TDS 7 days.",
}
SYMPTOM_RESPONSE = {
    "symptoms": ["fever", "cough", "dyspnoea"],
    "medications_mentioned": ["amlodipine"],
    "vitals": {"temperature": "38.8"},
    "summary": "Probable pneumonia.",
}
DIAGNOSIS_RESPONSE = {
    "icd10_codes": [
        {"code": "J18.9", "description": "Pneumonia, unspecified", "confidence": 0.88},
    ],
    "investigations": [
        {"type": "lab", "name": "CBC", "rationale": "Infection markers"},
        {"type": "imaging", "name": "CXR", "rationale": "Confirm consolidation"},
    ],
}


@pytest.mark.asyncio
async def test_enroll_patient_endpoint(sample_enrollment_data):
    """POST /v1/enroll creates a patient and returns FHIR IDs."""
    from main import app

    with patch("routers.enrollment.enroll_patient") as mock_enroll:
        pat_id = str(uuid.uuid4())
        enc_id = str(uuid.uuid4())
        mock_enroll.return_value = (pat_id, enc_id)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/v1/enroll", json=sample_enrollment_data)

    assert resp.status_code == 200
    data = resp.json()
    assert data["fhir_patient_id"] == pat_id
    assert data["encounter_id"] == enc_id
    assert data["name"] == "Ramesh Kumar"


@pytest.mark.asyncio
async def test_transcribe_endpoint():
    """POST /v1/transcribe returns transcript from MedASR."""
    from main import app

    with patch("services.medasr.httpx.AsyncClient", return_value=_make_medasr_mock(
        "Patient has fever and cough for three days."
    )):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            fake_audio = io.BytesIO(b"RIFF....fake_wav_data")
            resp = await client.post(
                "/v1/transcribe?language=kannada",
                files={"file": ("test.wav", fake_audio, "audio/wav")},
            )

    assert resp.status_code == 200
    data = resp.json()
    assert "transcript" in data
    assert len(data["transcript"]) > 0


@pytest.mark.asyncio
async def test_diagnose_endpoint(sample_transcript):
    """POST /v1/diagnose returns SOAP note and ICD-10 codes."""
    from main import app

    llm_factory = _make_llm_mock_sequence([SOAP_RESPONSE, SYMPTOM_RESPONSE, DIAGNOSIS_RESPONSE])

    with patch("services.medgemma.httpx.AsyncClient", side_effect=llm_factory):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/v1/diagnose",
                json={"transcript": sample_transcript, "language": "english"},
            )

    assert resp.status_code == 200
    data = resp.json()
    assert "soap_note" in data
    assert data["soap_note"]["assessment"]
    assert len(data["icd10_codes"]) > 0
    assert data["icd10_codes"][0]["code"] == "J18.9"
    assert len(data["investigations"]) > 0


@pytest.mark.asyncio
async def test_full_pipeline_enrollment_then_diagnose(sample_enrollment_data, sample_transcript):
    """End-to-end: enroll patient, then diagnose — FHIR records linked."""
    from main import app

    llm_factory = _make_llm_mock_sequence([SOAP_RESPONSE, SYMPTOM_RESPONSE, DIAGNOSIS_RESPONSE])
    pat_id = str(uuid.uuid4())
    enc_id = str(uuid.uuid4())

    with patch("routers.enrollment.enroll_patient", return_value=(pat_id, enc_id)), \
         patch("services.medgemma.httpx.AsyncClient", side_effect=llm_factory), \
         patch("routers.diagnostics.save_diagnostic_result", new_callable=AsyncMock) as mock_save:

        # Set return value for save_diagnostic_result
        from models import DiagnosticResult, SOAPNote, ICD10Code, InvestigationRecommendation
        mock_save.return_value = DiagnosticResult(
            soap_note=SOAPNote(**SOAP_RESPONSE),
            icd10_codes=[ICD10Code(code="J18.9", description="Pneumonia", confidence=0.88)],
            symptoms=["fever", "cough"],
            medications_mentioned=["amlodipine"],
            investigations=[InvestigationRecommendation(type="lab", name="CBC")],
            summary="Probable pneumonia.",
            fhir_encounter_id=enc_id,
            fhir_condition_ids=[str(uuid.uuid4())],
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Step 1: Enroll
            enroll_resp = await client.post("/v1/enroll", json=sample_enrollment_data)
            assert enroll_resp.status_code == 200
            enrolled = enroll_resp.json()

            # Step 2: Diagnose (linked to patient)
            diag_resp = await client.post("/v1/diagnose", json={
                "transcript": sample_transcript,
                "patient_id": enrolled["fhir_patient_id"],
                "encounter_id": enrolled["encounter_id"],
            })
            assert diag_resp.status_code == 200
            diag = diag_resp.json()

    assert diag["fhir_encounter_id"] == enc_id
    assert len(diag["fhir_condition_ids"]) > 0
    assert diag["soap_note"]["assessment"]


@pytest.mark.asyncio
async def test_health_endpoint():
    """GET /health returns 200 OK."""
    from main import app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
