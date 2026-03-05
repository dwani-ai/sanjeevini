"""Diagnostics Agent — MedGemma SOAP notes and ICD-10 codes via Google ADK.

Receives a structured transcript or SOAP draft and produces:
  - Complete SOAP note
  - ICD-10 differential diagnosis codes with confidence scores
  - Investigation recommendations (labs, imaging, referrals)
  - Stores Condition + DocumentReference FHIR resources
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import httpx
from google.adk.agents import Agent
from google.adk.tools import FunctionTool

SANJEEVINI_SERVER_URL = os.getenv("SANJEEVINI_SERVER_URL", "http://sanjeevini-server:8000")
SANJEEVINI_API_KEY = os.getenv("SANJEEVINI_API_KEY", "")


def _headers() -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if SANJEEVINI_API_KEY:
        h["X-API-Key"] = SANJEEVINI_API_KEY
    return h


async def generate_full_diagnosis(
    transcript: str,
    patient_id: Optional[str] = None,
    encounter_id: Optional[str] = None,
    language: str = "english",
) -> Dict[str, Any]:
    """
    Run the full MedGemma diagnostic pipeline on a clinical transcript.
    Produces SOAP note, ICD-10 codes, symptoms, medications, investigations,
    and persists FHIR Condition + DocumentReference records.

    Args:
        transcript: Clinical encounter text (raw or structured).
        patient_id: FHIR Patient ID for linking FHIR records.
        encounter_id: FHIR Encounter ID for linking FHIR records.
        language: Transcript language.

    Returns:
        DiagnosticResult JSON with soap_note, icd10_codes, investigations, etc.
    """
    payload: Dict[str, Any] = {"transcript": transcript, "language": language}
    if patient_id:
        payload["patient_id"] = patient_id
    if encounter_id:
        payload["encounter_id"] = encounter_id

    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(
            f"{SANJEEVINI_SERVER_URL}/v1/diagnose",
            json=payload,
            headers=_headers(),
        )
        resp.raise_for_status()
    return resp.json()


async def get_diagnostic_history(patient_id: str, limit: int = 5) -> Dict[str, Any]:
    """
    Retrieve past diagnostic records for a patient to provide clinical context.

    Args:
        patient_id: FHIR Patient ID.
        limit: Maximum number of past encounters to return.

    Returns:
        Dict with encounters list containing past SOAP notes and conditions.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{SANJEEVINI_SERVER_URL}/v1/patients/{patient_id}/history",
            params={"limit": limit},
            headers=_headers(),
        )
        if resp.status_code == 404:
            return {"encounters": []}
        resp.raise_for_status()
    return resp.json()


async def flag_critical_findings(
    icd10_codes: List[str],
    symptoms: List[str],
) -> Dict[str, Any]:
    """
    Check if any diagnoses or symptoms indicate a critical/emergency condition
    requiring immediate escalation.

    Args:
        icd10_codes: List of ICD-10 codes from the diagnosis.
        symptoms: List of reported symptoms.

    Returns:
        Dict with is_critical (bool), urgency_level (routine/urgent/emergency),
        and reason (str).
    """
    # Critical ICD-10 prefixes that warrant immediate escalation
    critical_prefixes = {
        "I21",  # Acute myocardial infarction
        "I63",  # Cerebral infarction (stroke)
        "I64",  # Stroke NOS
        "J96",  # Respiratory failure
        "R57",  # Shock
        "T71",  # Asphyxiation
        "S06",  # Intracranial injury
    }
    critical_symptoms = {
        "chest pain", "difficulty breathing", "shortness of breath",
        "loss of consciousness", "severe bleeding", "stroke symptoms",
        "unresponsive", "seizure",
    }

    is_critical = any(
        any(code.startswith(prefix) for prefix in critical_prefixes)
        for code in icd10_codes
    )
    symptom_match = any(
        cs in " ".join(s.lower() for s in symptoms)
        for cs in critical_symptoms
    )
    is_critical = is_critical or symptom_match

    if is_critical:
        return {
            "is_critical": True,
            "urgency_level": "emergency",
            "reason": "Critical diagnosis or symptom detected — immediate escalation required.",
        }
    return {"is_critical": False, "urgency_level": "routine", "reason": "No critical findings."}


# ─── ADK Agent definition ─────────────────────────────────────────────────────

DIAGNOSTICS_INSTRUCTION = """\
You are Sanjeevini's medical diagnostics assistant, powered by MedGemma.
Your role is to provide comprehensive clinical decision support.

Workflow:
1. Receive a clinical encounter transcript or SOAP draft.
2. If a patient ID is available, retrieve their diagnostic history for context.
3. Call generate_full_diagnosis to produce:
   - A complete SOAP note
   - Ranked ICD-10 differential diagnoses with confidence scores
   - Investigation recommendations (labs, imaging, referrals)
4. Call flag_critical_findings to check for emergency conditions.
5. If critical findings are detected, prominently alert the clinician.
6. Present the findings clearly with:
   - SOAP note summary
   - Top diagnoses with confidence scores
   - Recommended investigations
   - Any critical alerts
7. Emphasise that all AI-generated diagnoses must be reviewed by a licensed
   medical professional before clinical use.

Important:
- You assist clinicians — never replace clinical judgment.
- Flag uncertainty clearly; prefer high-confidence diagnoses.
- Always recommend professional review of AI outputs.
"""

diagnostics_agent = Agent(
    name="diagnostics_agent",
    model=os.getenv("LITELLM_MODEL_NAME", "openai/medgemma"),
    description=(
        "Generates SOAP notes, ICD-10 differential diagnoses, and investigation "
        "recommendations from clinical transcripts using MedGemma."
    ),
    instruction=DIAGNOSTICS_INSTRUCTION,
    tools=[
        FunctionTool(generate_full_diagnosis),
        FunctionTool(get_diagnostic_history),
        FunctionTool(flag_critical_findings),
    ],
)
