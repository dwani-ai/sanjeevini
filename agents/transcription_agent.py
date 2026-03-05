"""Transcription Agent — MedASR → structured clinical note via Google ADK.

Receives raw audio (as bytes) or pre-transcribed text from a clinical
encounter, transcribes via MedASR, then uses MedGemma to produce a
structured clinical note, and attaches it to the open FHIR Encounter.
"""
from __future__ import annotations

import base64
import os
from typing import Any, Dict, Optional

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


async def transcribe_encounter_audio(
    audio_base64: str,
    language: str = "kannada",
    filename: str = "encounter.wav",
) -> Dict[str, Any]:
    """
    Transcribe a clinical encounter audio recording using MedASR.

    Args:
        audio_base64: Base64-encoded audio file content (WAV or MP3).
        language: Spoken language in the audio.
        filename: Original filename hint.

    Returns:
        Dict with transcript (str), language, duration_seconds, words list.
    """
    audio_bytes = base64.b64decode(audio_base64)
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{SANJEEVINI_SERVER_URL}/v1/transcribe",
            files={"file": (filename, audio_bytes, "audio/wav")},
            data={"language": language},
            headers={"X-API-Key": SANJEEVINI_API_KEY} if SANJEEVINI_API_KEY else {},
        )
        resp.raise_for_status()
    return resp.json()


async def structure_transcript(
    transcript: str,
    patient_id: Optional[str] = None,
    encounter_id: Optional[str] = None,
    language: str = "english",
) -> Dict[str, Any]:
    """
    Send a raw transcript to the diagnostics endpoint to produce a
    structured SOAP note, ICD-10 codes, and investigation recommendations.

    Args:
        transcript: Raw text from MedASR or provided directly.
        patient_id: FHIR Patient ID (optional, for linking records).
        encounter_id: FHIR Encounter ID (optional, for linking records).
        language: Language of the transcript.

    Returns:
        Full DiagnosticResult JSON with soap_note, icd10_codes, etc.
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


async def get_patient_encounter(patient_id: str) -> Dict[str, Any]:
    """
    Retrieve the latest open encounter for a patient.

    Args:
        patient_id: FHIR Patient ID.

    Returns:
        Dict with encounter_id and status, or empty if none found.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{SANJEEVINI_SERVER_URL}/v1/patients/{patient_id}/encounter",
            headers=_headers(),
        )
        if resp.status_code == 404:
            return {}
        resp.raise_for_status()
    return resp.json()


# ─── ADK Agent definition ─────────────────────────────────────────────────────

TRANSCRIPTION_INSTRUCTION = """\
You are Sanjeevini's medical transcription assistant. Your role is to:

1. Receive clinical encounter audio or transcript text from the user.
2. If audio is provided (as base64), transcribe it using transcribe_encounter_audio.
3. Pass the transcript (or user-provided text) to structure_transcript to
   produce a structured SOAP note, ICD-10 codes, and investigation recommendations.
4. Present the structured note clearly to the user.
5. Confirm with the patient/clinician that the transcription is accurate.
6. If the patient ID is known, retrieve their open encounter and link the note.

Guidelines:
- Handle medical terminology carefully and preserve accuracy.
- If transcription confidence seems low, flag uncertain sections.
- Never alter clinical facts — report them as transcribed.
- After structuring, summarise key findings for the clinician.
"""

transcription_agent = Agent(
    name="transcription_agent",
    model=os.getenv("LITELLM_MODEL_NAME", "openai/medgemma"),
    description=(
        "Transcribes clinical encounter audio via MedASR and structures the "
        "transcript into a SOAP note with ICD-10 codes using MedGemma."
    ),
    instruction=TRANSCRIPTION_INSTRUCTION,
    tools=[
        FunctionTool(transcribe_encounter_audio),
        FunctionTool(structure_transcript),
        FunctionTool(get_patient_encounter),
    ],
)
