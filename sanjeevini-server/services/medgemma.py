"""MedGemma LLM service client.

Communicates with a MedGemma model served behind an OpenAI-compatible
/v1/chat/completions endpoint (e.g. vLLM, HuggingFace TGI).

Reference:
  https://developers.google.com/health-ai-developer-foundations/medgemma
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException

from config import LLM_TIMEOUT, logger, settings
from models import DiagnosticResult, ICD10Code, InvestigationRecommendation, SOAPNote

# ─── Prompt Templates ────────────────────────────────────────────────────────

_SOAP_SYSTEM_PROMPT = """\
You are MedGemma, an expert medical AI assistant. \
Given a raw clinical encounter transcript, produce a structured SOAP note.

Return your response as a JSON object with exactly these keys:
{
  "subjective": "<patient-reported symptoms, history, and chief complaint>",
  "objective": "<observable findings, vitals, physical exam, lab results>",
  "assessment": "<clinical diagnosis or impression>",
  "plan": "<treatment plan, medications prescribed, referrals, follow-up>"
}
Do not include anything outside the JSON object.
"""

_SYMPTOM_SYSTEM_PROMPT = """\
You are MedGemma, an expert medical AI assistant. \
Extract structured clinical information from the provided text.

Return a JSON object with these keys:
{
  "symptoms": ["<symptom 1>", ...],
  "medications_mentioned": ["<medication 1>", ...],
  "vitals": {"temperature": "...", "bp": "...", "pulse": "...", "spo2": "..."},
  "summary": "<one-paragraph clinical summary>"
}
Return only valid JSON.
"""

_DIAGNOSIS_SYSTEM_PROMPT = """\
You are MedGemma, an expert medical AI assistant specialised in differential diagnosis. \
Given a SOAP note or clinical summary, produce:
1. A ranked list of ICD-10 diagnosis codes with descriptions and a confidence score (0-1).
2. Recommended investigations (labs, imaging, referrals).

Return a JSON object:
{
  "icd10_codes": [
    {"code": "J06.9", "description": "Acute upper respiratory infection", "confidence": 0.85},
    ...
  ],
  "investigations": [
    {"type": "lab", "name": "Complete Blood Count", "rationale": "..."},
    {"type": "imaging", "name": "Chest X-Ray", "rationale": "..."}
  ]
}
Return only valid JSON.
"""

_PATIENT_EXTRACTION_PROMPT = """\
You are MedGemma. Extract patient registration information from the provided conversation or text.

Return a JSON object:
{
  "name": "<full name or null>",
  "age": <integer or null>,
  "gender": "<male|female|other|unknown>",
  "phone": "<phone number or null>",
  "language": "<preferred language or null>",
  "chief_complaint": "<main reason for visit or null>",
  "medical_history": "<relevant history or null>",
  "current_medications": ["<med 1>", ...],
  "allergies": ["<allergy 1>", ...]
}
Return only valid JSON.
"""


# ─── Core client ─────────────────────────────────────────────────────────────

async def _chat_complete(
    system_prompt: str,
    user_content: str,
    request_id: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 2048,
) -> str:
    """Call MedGemma's chat completion endpoint and return the assistant text."""
    url = f"{settings.medgemma_url}/v1/chat/completions"
    payload: Dict[str, Any] = {
        "model": settings.medgemma_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if request_id:
        headers["X-Request-ID"] = request_id

    logger.info("Calling MedGemma", extra={"url": url, "model": settings.medgemma_model})
    try:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="MedGemma service timed out")
    except httpx.HTTPStatusError as exc:
        logger.error("MedGemma error", extra={"status": exc.response.status_code})
        raise HTTPException(status_code=502, detail=f"MedGemma error: {exc.response.text}")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"MedGemma connection error: {exc}")

    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def _parse_json(text: str) -> Dict[str, Any]:
    """Extract and parse the first JSON object found in text."""
    # Strip markdown code fences if present
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find a JSON object within the text
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            return json.loads(match.group(0))
        raise HTTPException(status_code=502, detail=f"MedGemma returned non-JSON response: {text[:200]}")


# ─── Public API ──────────────────────────────────────────────────────────────

async def generate_soap_note(transcript: str, request_id: Optional[str] = None) -> SOAPNote:
    """Generate a SOAP note from a clinical encounter transcript."""
    raw = await _chat_complete(_SOAP_SYSTEM_PROMPT, transcript, request_id=request_id)
    data = _parse_json(raw)
    return SOAPNote(
        subjective=data.get("subjective", ""),
        objective=data.get("objective", ""),
        assessment=data.get("assessment", ""),
        plan=data.get("plan", ""),
    )


async def extract_symptoms(text: str, request_id: Optional[str] = None) -> Dict[str, Any]:
    """Extract symptoms, medications, and vitals from clinical text."""
    raw = await _chat_complete(_SYMPTOM_SYSTEM_PROMPT, text, request_id=request_id)
    return _parse_json(raw)


async def generate_diagnosis(
    soap_or_summary: str,
    request_id: Optional[str] = None,
) -> tuple[List[ICD10Code], List[InvestigationRecommendation]]:
    """Produce ICD-10 codes and investigation recommendations from a SOAP note."""
    raw = await _chat_complete(_DIAGNOSIS_SYSTEM_PROMPT, soap_or_summary, request_id=request_id)
    data = _parse_json(raw)

    codes = [
        ICD10Code(
            code=item.get("code", ""),
            description=item.get("description", ""),
            confidence=item.get("confidence"),
        )
        for item in data.get("icd10_codes", [])
    ]
    investigations = [
        InvestigationRecommendation(
            type=item.get("type", "other"),
            name=item.get("name", ""),
            rationale=item.get("rationale"),
        )
        for item in data.get("investigations", [])
    ]
    return codes, investigations


async def extract_patient_info(text: str, request_id: Optional[str] = None) -> Dict[str, Any]:
    """Extract patient registration fields from free-form text or conversation."""
    raw = await _chat_complete(_PATIENT_EXTRACTION_PROMPT, text, request_id=request_id)
    return _parse_json(raw)


async def full_diagnostic_pipeline(
    transcript: str,
    request_id: Optional[str] = None,
) -> DiagnosticResult:
    """Run the full MedGemma pipeline: SOAP → symptoms → ICD-10 → investigations."""
    soap = await generate_soap_note(transcript, request_id=request_id)
    soap_text = f"Subjective: {soap.subjective}\nObjective: {soap.objective}\nAssessment: {soap.assessment}\nPlan: {soap.plan}"

    symptoms_data = await extract_symptoms(transcript, request_id=request_id)
    icd_codes, investigations = await generate_diagnosis(soap_text, request_id=request_id)

    return DiagnosticResult(
        soap_note=soap,
        icd10_codes=icd_codes,
        symptoms=symptoms_data.get("symptoms", []),
        medications_mentioned=symptoms_data.get("medications_mentioned", []),
        investigations=investigations,
        summary=symptoms_data.get("summary", ""),
    )


async def plain_chat(
    user_text: str,
    context: Optional[List[Dict[str, str]]] = None,
    request_id: Optional[str] = None,
) -> str:
    """General-purpose chat with MedGemma for the voice conversation interface."""
    system = (
        "You are Sanjeevini, a helpful medical AI assistant. "
        "Answer clearly and empathetically. Always recommend consulting a qualified doctor "
        "for medical decisions."
    )
    messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
    if context:
        messages.extend(context)
    messages.append({"role": "user", "content": user_text})

    url = f"{settings.medgemma_url}/v1/chat/completions"
    payload: Dict[str, Any] = {
        "model": settings.medgemma_model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 512,
    }
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if request_id:
        headers["X-Request-ID"] = request_id

    try:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="MedGemma service timed out")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"MedGemma error: {exc}")

    return resp.json()["choices"][0]["message"]["content"].strip()
