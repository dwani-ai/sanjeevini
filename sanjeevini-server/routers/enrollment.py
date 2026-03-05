"""Patient enrollment router.

POST /v1/enroll         — register a patient (JSON body)
GET  /v1/patients/search — search patients by name/phone
GET  /v1/patients/{id}/encounter — get latest encounter for patient
GET  /v1/patients/{id}/history   — get diagnostic history
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from config import logger
from db.base import get_db
from db.models import EncounterRecord, PatientRecord
from deps import limiter, require_api_key
from models import PatientEnrollmentRequest, PatientEnrollmentResult
from services.fhir import enroll_patient

router = APIRouter(prefix="/v1", tags=["Enrollment"])


@router.post(
    "/enroll",
    summary="Enroll a new patient",
    response_model=PatientEnrollmentResult,
)
@limiter.limit("20/minute")
async def enroll(
    request: Request,
    payload: PatientEnrollmentRequest,
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> PatientEnrollmentResult:
    request_id = getattr(request.state, "request_id", None)
    logger.info("Patient enrollment", extra={"name": payload.name, "request_id": request_id})

    patient_fhir_id, encounter_fhir_id = await enroll_patient(payload, db)
    return PatientEnrollmentResult(
        # Keep a single canonical identifier for API clients.
        patient_id=patient_fhir_id,
        fhir_patient_id=patient_fhir_id,
        name=payload.name,
        encounter_id=encounter_fhir_id,
    )


@router.get("/patients/search", summary="Search patients by name or phone")
@limiter.limit("30/minute")
async def search_patients(
    request: Request,
    name: Optional[str] = Query(None),
    phone: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    if not name and not phone:
        raise HTTPException(status_code=400, detail="Provide at least name or phone")

    query = db.query(PatientRecord)
    if name:
        query = query.filter(PatientRecord.name.ilike(f"%{name}%"))
    if phone:
        query = query.filter(PatientRecord.phone == phone)

    patients = query.limit(10).all()
    if not patients:
        raise HTTPException(status_code=404, detail="No patients found")

    return {
        "patients": [
            {
                "fhir_patient_id": p.fhir_patient_id,
                "name": p.name,
                "phone": p.phone,
                "language": p.language,
                "created_at": p.created_at.isoformat(),
            }
            for p in patients
        ]
    }


@router.get("/patients/{patient_id}/encounter", summary="Get latest encounter for a patient")
async def get_patient_encounter(
    patient_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    enc = (
        db.query(EncounterRecord)
        .filter(EncounterRecord.fhir_patient_id == patient_id)
        .order_by(EncounterRecord.created_at.desc())
        .first()
    )
    if not enc:
        raise HTTPException(status_code=404, detail="No encounter found for this patient")
    return {
        "encounter_id": enc.fhir_encounter_id,
        "fhir_patient_id": enc.fhir_patient_id,
        "created_at": enc.created_at.isoformat(),
    }


@router.get("/patients/{patient_id}/history", summary="Get diagnostic history for a patient")
async def get_patient_history(
    patient_id: str,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    encounters = (
        db.query(EncounterRecord)
        .filter(EncounterRecord.fhir_patient_id == patient_id)
        .order_by(EncounterRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "patient_id": patient_id,
        "encounters": [
            {
                "encounter_id": e.fhir_encounter_id,
                "soap_note": e.soap_note,
                "created_at": e.created_at.isoformat(),
            }
            for e in encounters
        ],
    }
