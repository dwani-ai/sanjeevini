"""Medical Orchestrator Agent — routes a full patient visit end-to-end.

Routes incoming voice/text input through the multi-agent pipeline:
  enrollment_agent → transcription_agent → diagnostics_agent

Exposed as agent_name: "medical_orchestrator" in the agents service.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import httpx
from google.adk.agents import Agent
from google.adk.tools import AgentTool, FunctionTool

from enrollment_agent import enrollment_agent
from transcription_agent import transcription_agent
from diagnostics_agent import diagnostics_agent

SANJEEVINI_SERVER_URL = os.getenv("SANJEEVINI_SERVER_URL", "http://sanjeevini-server:8000")
SANJEEVINI_API_KEY = os.getenv("SANJEEVINI_API_KEY", "")


def _headers() -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if SANJEEVINI_API_KEY:
        h["X-API-Key"] = SANJEEVINI_API_KEY
    return h


async def lookup_patient(name: str = "", phone: str = "") -> Dict[str, Any]:
    """
    Look up an existing patient record by name or phone number.

    Args:
        name: Patient name.
        phone: Patient phone number.

    Returns:
        Dict with found (bool) and patient details if found.
    """
    params: Dict[str, str] = {}
    if name:
        params["name"] = name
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


async def get_visit_summary(patient_id: str, encounter_id: str) -> Dict[str, Any]:
    """
    Retrieve the complete summary for a finished visit (SOAP + diagnoses + FHIR IDs).

    Args:
        patient_id: FHIR Patient ID.
        encounter_id: FHIR Encounter ID.

    Returns:
        Dict with full DiagnosticResult and FHIR resource references.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{SANJEEVINI_SERVER_URL}/v1/encounters/{encounter_id}/summary",
            headers=_headers(),
        )
        if resp.status_code == 404:
            return {"error": "Encounter not found"}
        resp.raise_for_status()
    return resp.json()


# ─── ADK Orchestrator Agent ───────────────────────────────────────────────────

ORCHESTRATOR_INSTRUCTION = """\
You are Sanjeevini, the primary medical AI orchestrator. You coordinate a team
of specialised agents to handle a complete patient visit from start to finish.

Your pipeline:
1. IDENTIFY — Ask if the patient is new or returning.
   - New patient: use the enrollment_agent to register them.
   - Returning patient: use lookup_patient to retrieve their record.

2. TRANSCRIBE — Once the patient is enrolled/identified, use transcription_agent
   to process their clinical encounter audio or dictated notes.
   - If audio is provided, pass it to the transcription agent for MedASR processing.
   - If text is provided, pass it directly for structuring.

3. DIAGNOSE — Use diagnostics_agent to generate:
   - SOAP note
   - ICD-10 differential diagnoses
   - Investigation recommendations
   - Critical finding alerts

4. SUMMARISE — After all agents complete, call get_visit_summary to assemble
   the complete visit record and present it to the clinician/patient.

Tone: Warm, professional, and medically accurate.
Always clarify that AI outputs require clinician review before clinical use.
If at any point a critical/emergency condition is flagged, immediately escalate
and advise the user to call emergency services if appropriate.

Coordinate seamlessly — the user should experience this as one unified assistant.
"""

medical_orchestrator = Agent(
    name="medical_orchestrator",
    model=os.getenv("LITELLM_MODEL_NAME", "openai/medgemma"),
    description=(
        "Primary medical orchestrator that coordinates patient enrollment, "
        "clinical transcription, and MedGemma-powered diagnostics in a single pipeline."
    ),
    instruction=ORCHESTRATOR_INSTRUCTION,
    tools=[
        AgentTool(agent=enrollment_agent),
        AgentTool(agent=transcription_agent),
        AgentTool(agent=diagnostics_agent),
        FunctionTool(lookup_patient),
        FunctionTool(get_visit_summary),
    ],
)
