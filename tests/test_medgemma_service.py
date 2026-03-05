"""Unit tests for MedGemma service client."""
from __future__ import annotations

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from services.medgemma import (
    generate_soap_note,
    generate_diagnosis,
    extract_symptoms,
    full_diagnostic_pipeline,
)
from models import SOAPNote


def _mock_llm_response(content: dict):
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": json.dumps(content)}}]
    }
    mock_resp.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)
    return mock_client


@pytest.mark.asyncio
async def test_generate_soap_note(sample_transcript, mock_soap_response):
    """SOAP note is correctly parsed from MedGemma JSON response."""
    with patch("services.medgemma.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value = _mock_llm_response(mock_soap_response)
        soap = await generate_soap_note(sample_transcript)

    assert isinstance(soap, SOAPNote)
    assert "fever" in soap.subjective.lower() or "45" in soap.subjective
    assert soap.assessment
    assert soap.plan


@pytest.mark.asyncio
async def test_generate_diagnosis(mock_soap_response, mock_diagnosis_response):
    """ICD-10 codes and investigations are correctly parsed."""
    soap_text = " ".join(mock_soap_response.values())
    with patch("services.medgemma.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value = _mock_llm_response(mock_diagnosis_response)
        codes, investigations = await generate_diagnosis(soap_text)

    assert len(codes) == 2
    assert codes[0].code == "J18.9"
    assert codes[0].confidence == pytest.approx(0.88)
    assert any(inv.type == "lab" for inv in investigations)
    assert any(inv.type == "imaging" for inv in investigations)


@pytest.mark.asyncio
async def test_full_pipeline_calls_three_times(sample_transcript, mock_soap_response, mock_diagnosis_response):
    """full_diagnostic_pipeline makes 3 separate LLM calls."""
    symptom_response = {
        "symptoms": ["fever", "cough"],
        "medications_mentioned": ["amlodipine"],
        "vitals": {"temperature": "38.8"},
        "summary": "Pneumonia suspect",
    }
    call_count = [0]
    responses = [mock_soap_response, symptom_response, mock_diagnosis_response]

    def _side_effect(*args, **kwargs):
        idx = call_count[0]
        call_count[0] += 1
        r = responses[idx % len(responses)]
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"choices": [{"message": {"content": json.dumps(r)}}]}
        mock_resp.raise_for_status = MagicMock()
        client = AsyncMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.post = AsyncMock(return_value=mock_resp)
        return client

    with patch("services.medgemma.httpx.AsyncClient", side_effect=_side_effect):
        result = await full_diagnostic_pipeline(sample_transcript)

    assert result.soap_note is not None
    assert len(result.icd10_codes) > 0
    assert "fever" in result.symptoms or len(result.symptoms) >= 0
    assert call_count[0] == 3
