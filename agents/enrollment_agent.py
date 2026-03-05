"""Enrollment Agent — voice-driven patient intake via Google ADK.

Conducts a structured multi-turn conversation to collect:
  - Patient demographics (name, age, gender, language)
  - Chief complaint, duration
  - Medical history, current medications, allergies

On completion it calls the sanjeevini-server /v1/enroll endpoint to
persist a FHIR Patient + Encounter record.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

import httpx
from google.adk.agents import Agent
from google.adk.tools import FunctionTool

# ─── Tool definitions ────────────────────────────────────────────────────────

SANJEEVINI_SERVER_URL = os.getenv("SANJEEVINI_SERVER_URL", "http://sanjeevini-server:8000")
SANJEEVINI_API_KEY = os.getenv("SANJEEVINI_API_KEY", "")


def _headers() -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if SANJEEVINI_API_KEY:
        h["X-API-Key"] = SANJEEVINI_API_KEY
    return h


async def enroll_patient(
    name: str,
    age: int,
    gender: str,
    language: str,
    chief_complaint: str,
    medical_history: str = "",
    current_medications: str = "",
    allergies: str = "",
    phone: str = "",
) -> Dict[str, Any]:
    """
    Persist the patient's enrollment information and create FHIR resources.

    Args:
        name: Full name of the patient.
        age: Age in years.
        gender: male | female | other | unknown.
        language: Preferred language (e.g. kannada, hindi).
        chief_complaint: Main reason for the visit.
        medical_history: Relevant past medical history (optional).
        current_medications: Comma-separated list of medications (optional).
        allergies: Comma-separated list of known allergies (optional).
        phone: Contact phone number (optional).

    Returns:
        Dict with patient_id, fhir_patient_id, encounter_id, and message.
    """
    meds = [m.strip() for m in current_medications.split(",") if m.strip()]
    allergy_list = [a.strip() for a in allergies.split(",") if a.strip()]

    payload = {
        "name": name,
        "age": age,
        "gender": gender,
        "language": language,
        "chief_complaint": chief_complaint,
        "medical_history": medical_history or None,
        "current_medications": meds or None,
        "allergies": allergy_list or None,
        "phone": phone or None,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{SANJEEVINI_SERVER_URL}/v1/enroll",
            json=payload,
            headers=_headers(),
        )
        resp.raise_for_status()
    return resp.json()


async def check_existing_patient(name: str, phone: str = "") -> Dict[str, Any]:
    """
    Search for an existing patient by name and/or phone number.

    Args:
        name: Patient name to search for.
        phone: Optional phone number.

    Returns:
        Dict with found (bool) and patient info if found.
    """
    params: Dict[str, str] = {"name": name}
    if phone:
        params["phone"] = phone
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{SANJEEVINI_SERVER_URL}/v1/patients/search",
            params=params,
            headers=_headers(),
        )
        if resp.status_code == 404:
            return {"found": False}
        resp.raise_for_status()
    return {"found": True, **resp.json()}


# ─── ADK Agent definition ─────────────────────────────────────────────────────

ENROLLMENT_INSTRUCTION = """\
You are Sanjeevini's patient enrollment assistant. Your role is to warmly welcome
the patient and collect the following information through a natural, empathetic
conversation — in the patient's preferred language if possible.

Information to collect (in order):
1. Full name
2. Age
3. Gender (male / female / other)
4. Preferred language for communication
5. Phone number (optional)
6. Chief complaint — main reason for today's visit
7. Duration of symptoms
8. Relevant medical history
9. Current medications (if any)
10. Known allergies (if any)

Guidelines:
- Ask one or two questions at a time.
- Confirm collected details before enrolling.
- If the patient seems to already be registered, use check_existing_patient first.
- Once all required fields are confirmed, call enroll_patient to register them.
- After enrollment, confirm the patient ID and tell them the next steps.
- Always be polite, clear, and reassuring.
- Never make medical diagnoses — you are handling registration only.
"""

enrollment_agent = Agent(
    name="enrollment_agent",
    model=os.getenv("LITELLM_MODEL_NAME", "openai/medgemma"),
    description="Conducts voice-driven patient enrollment and creates FHIR Patient + Encounter records.",
    instruction=ENROLLMENT_INSTRUCTION,
    tools=[
        FunctionTool(enroll_patient),
        FunctionTool(check_existing_patient),
    ],
)
