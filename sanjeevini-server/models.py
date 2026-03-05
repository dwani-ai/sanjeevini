from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# ─── Enums ───────────────────────────────────────────────────────────────────

ALLOWED_LANGUAGES = {
    "kannada", "hindi", "tamil", "telugu", "malayalam",
    "marathi", "bengali", "gujarati", "punjabi", "english",
}

ALLOWED_AGENTS = {
    "enrollment_agent",
    "transcription_agent",
    "diagnostics_agent",
    "medical_orchestrator",
}

DEFAULT_AGENT_NAME = "medical_orchestrator"


class ChatMode(str, Enum):
    llm = "llm"
    agent = "agent"


class Gender(str, Enum):
    male = "male"
    female = "female"
    other = "other"
    unknown = "unknown"


# ─── Request/Response Models ─────────────────────────────────────────────────

class ChatRequest(BaseModel):
    text: str = Field(..., description="User message text")
    mode: ChatMode = ChatMode.agent
    agent_name: Optional[str] = Field(None, description="Agent to route to")
    language: str = Field("kannada", description="Response language for TTS")

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_LANGUAGES:
            raise ValueError(f"language must be one of {sorted(ALLOWED_LANGUAGES)}")
        return normalized


class TranscriptionRequest(BaseModel):
    language: str = Field("kannada", description="Audio language")


class TranscriptionResult(BaseModel):
    transcript: str
    language: str
    duration_seconds: Optional[float] = None
    words: Optional[List[Dict[str, Any]]] = None


class PatientEnrollmentRequest(BaseModel):
    name: str
    age: int = Field(..., ge=0, le=120)
    gender: Gender = Gender.unknown
    language: str = Field("kannada", description="Preferred language")
    phone: Optional[str] = None
    chief_complaint: Optional[str] = None
    medical_history: Optional[str] = None
    current_medications: Optional[List[str]] = None
    allergies: Optional[List[str]] = None

    @field_validator("language")
    @classmethod
    def validate_enrollment_language(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_LANGUAGES:
            raise ValueError(f"language must be one of {sorted(ALLOWED_LANGUAGES)}")
        return normalized


class PatientEnrollmentResult(BaseModel):
    patient_id: str
    fhir_patient_id: str
    name: str
    encounter_id: Optional[str] = None
    message: str = "Patient enrolled successfully"


class SOAPNote(BaseModel):
    subjective: str = Field(..., description="Patient's reported symptoms and history")
    objective: str = Field(..., description="Observable findings, vitals, exam results")
    assessment: str = Field(..., description="Diagnosis or clinical impression")
    plan: str = Field(..., description="Treatment plan and follow-up")


class ICD10Code(BaseModel):
    code: str
    description: str
    confidence: Optional[float] = None


class InvestigationRecommendation(BaseModel):
    type: str = Field(..., description="lab | imaging | referral | other")
    name: str
    rationale: Optional[str] = None


class DiagnosticResult(BaseModel):
    soap_note: SOAPNote
    icd10_codes: List[ICD10Code] = Field(default_factory=list)
    symptoms: List[str] = Field(default_factory=list)
    medications_mentioned: List[str] = Field(default_factory=list)
    investigations: List[InvestigationRecommendation] = Field(default_factory=list)
    summary: str = ""
    fhir_encounter_id: Optional[str] = None
    fhir_condition_ids: List[str] = Field(default_factory=list)


class DiagnoseRequest(BaseModel):
    transcript: str = Field(..., description="Clinical encounter transcript text")
    patient_id: Optional[str] = Field(None, description="Existing patient FHIR ID")
    encounter_id: Optional[str] = None
    language: str = "english"

    @field_validator("language")
    @classmethod
    def validate_diagnose_language(cls, value: str) -> str:
        return value.strip().lower()
