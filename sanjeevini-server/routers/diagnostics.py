"""Diagnostics router.

POST /v1/diagnose                    — run full MedGemma pipeline on transcript
GET  /v1/encounters/{id}/summary     — retrieve visit summary
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from config import logger
from db.base import get_db
from db.models import EncounterRecord, FHIRResource
from deps import limiter, require_api_key
from models import DiagnoseRequest, DiagnosticResult
from services.fhir import save_diagnostic_result
from services.medgemma import full_diagnostic_pipeline

router = APIRouter(prefix="/v1", tags=["Diagnostics"])


@router.post(
    "/diagnose",
    summary="Run MedGemma diagnostics pipeline on a clinical transcript",
    response_model=DiagnosticResult,
)
@limiter.limit("10/minute")
async def diagnose(
    request: Request,
    payload: DiagnoseRequest,
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> DiagnosticResult:
    request_id = getattr(request.state, "request_id", None)
    logger.info("Diagnostics request", extra={"transcript_len": len(payload.transcript), "request_id": request_id})

    if not payload.transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript must not be empty")

    result = await full_diagnostic_pipeline(payload.transcript, request_id=request_id)

    # Persist FHIR records if patient/encounter IDs are provided
    if payload.patient_id:
        encounter_id = payload.encounter_id
        if not encounter_id:
            enc = (
                db.query(EncounterRecord)
                .filter(EncounterRecord.fhir_patient_id == payload.patient_id)
                .order_by(EncounterRecord.created_at.desc())
                .first()
            )
            if enc:
                encounter_id = enc.fhir_encounter_id

        if encounter_id:
            result = await save_diagnostic_result(
                patient_fhir_id=payload.patient_id,
                encounter_fhir_id=encounter_id,
                result=result,
                db=db,
            )

    return result


@router.get(
    "/encounters/{encounter_id}/summary",
    summary="Retrieve complete visit summary for an encounter",
)
async def get_encounter_summary(
    encounter_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    enc = (
        db.query(EncounterRecord)
        .filter(EncounterRecord.fhir_encounter_id == encounter_id)
        .first()
    )
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found")

    # Fetch associated Condition resources using Postgres JSONB path.
    conditions = (
        db.query(FHIRResource)
        .filter(
            FHIRResource.resource_type == "Condition",
            FHIRResource.payload["encounter"]["reference"].astext == f"Encounter/{encounter_id}",
        )
        .all()
    )

    return {
        "encounter_id": encounter_id,
        "fhir_patient_id": enc.fhir_patient_id,
        "soap_note": enc.soap_note,
        "conditions": [c.payload for c in conditions],
        "created_at": enc.created_at.isoformat(),
    }
