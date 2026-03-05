"""FHIR R4 resource builder and persistence layer.

Builds standard HL7 FHIR R4 resources from domain objects and stores
them as JSONB in PostgreSQL.  Optionally forwards to an external FHIR
server if SANJEEVINI_FHIR_BASE_URL is configured.

Reference: https://www.hl7.org/fhir/overview.html
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from config import logger, settings
from db.models import EncounterRecord, FHIRResource, PatientRecord
from models import DiagnosticResult, Gender, ICD10Code, PatientEnrollmentRequest, SOAPNote


def _uid() -> str:
    return str(uuid.uuid4())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─── FHIR Resource Builders ──────────────────────────────────────────────────

def build_patient(req: PatientEnrollmentRequest, patient_id: Optional[str] = None) -> Dict[str, Any]:
    """Build a FHIR R4 Patient resource dict."""
    pid = patient_id or _uid()
    gender_map = {
        Gender.male: "male",
        Gender.female: "female",
        Gender.other: "other",
        Gender.unknown: "unknown",
    }
    resource: Dict[str, Any] = {
        "resourceType": "Patient",
        "id": pid,
        "meta": {"lastUpdated": _now_iso()},
        "name": [{"use": "official", "text": req.name}],
        "gender": gender_map.get(req.gender, "unknown"),
        "communication": [
            {
                "language": {
                    "coding": [{"system": "urn:ietf:bcp:47", "code": req.language}],
                    "text": req.language,
                },
                "preferred": True,
            }
        ],
    }
    if req.phone:
        resource["telecom"] = [{"system": "phone", "value": req.phone, "use": "mobile"}]
    if req.age:
        birth_year = datetime.now().year - req.age
        resource["birthDate"] = str(birth_year)
    if req.allergies:
        resource["extension"] = [
            {
                "url": "http://sanjeevini.ai/fhir/StructureDefinition/allergy-list",
                "valueString": ", ".join(req.allergies),
            }
        ]
    return resource


def build_encounter(
    patient_fhir_id: str,
    encounter_id: Optional[str] = None,
    chief_complaint: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a FHIR R4 Encounter resource dict."""
    eid = encounter_id or _uid()
    resource: Dict[str, Any] = {
        "resourceType": "Encounter",
        "id": eid,
        "meta": {"lastUpdated": _now_iso()},
        "status": "in-progress",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "AMB",
            "display": "Ambulatory",
        },
        "subject": {"reference": f"Patient/{patient_fhir_id}"},
        "period": {"start": _now_iso()},
    }
    if chief_complaint:
        resource["reasonCode"] = [{"text": chief_complaint}]
    return resource


def build_condition(
    patient_fhir_id: str,
    encounter_fhir_id: str,
    icd10: ICD10Code,
    condition_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a FHIR R4 Condition resource for a single ICD-10 code."""
    cid = condition_id or _uid()
    return {
        "resourceType": "Condition",
        "id": cid,
        "meta": {"lastUpdated": _now_iso()},
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                    "code": "active",
                }
            ]
        },
        "verificationStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-ver-status",
                    "code": "provisional" if (icd10.confidence or 1.0) < 0.8 else "confirmed",
                }
            ]
        },
        "code": {
            "coding": [
                {
                    "system": "http://hl7.org/fhir/sid/icd-10",
                    "code": icd10.code,
                    "display": icd10.description,
                }
            ],
            "text": icd10.description,
        },
        "subject": {"reference": f"Patient/{patient_fhir_id}"},
        "encounter": {"reference": f"Encounter/{encounter_fhir_id}"},
        "recordedDate": _now_iso(),
    }


def build_clinical_note(
    patient_fhir_id: str,
    encounter_fhir_id: str,
    soap: SOAPNote,
    note_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a FHIR R4 DocumentReference for the SOAP clinical note."""
    import base64

    nid = note_id or _uid()
    soap_text = (
        f"SUBJECTIVE:\n{soap.subjective}\n\n"
        f"OBJECTIVE:\n{soap.objective}\n\n"
        f"ASSESSMENT:\n{soap.assessment}\n\n"
        f"PLAN:\n{soap.plan}"
    )
    encoded = base64.b64encode(soap_text.encode()).decode()
    return {
        "resourceType": "DocumentReference",
        "id": nid,
        "meta": {"lastUpdated": _now_iso()},
        "status": "current",
        "type": {
            "coding": [
                {
                    "system": "http://loinc.org",
                    "code": "34109-9",
                    "display": "Note",
                }
            ]
        },
        "subject": {"reference": f"Patient/{patient_fhir_id}"},
        "context": {"encounter": [{"reference": f"Encounter/{encounter_fhir_id}"}]},
        "date": _now_iso(),
        "content": [
            {
                "attachment": {
                    "contentType": "text/plain",
                    "data": encoded,
                    "title": "SOAP Note",
                }
            }
        ],
    }


# ─── Persistence helpers ──────────────────────────────────────────────────────

def _save_fhir(db: Session, resource: Dict[str, Any]) -> None:
    """Upsert a FHIR resource into the fhir_resources table."""
    rid = resource.get("id", _uid())
    rtype = resource.get("resourceType", "Unknown")
    existing = db.get(FHIRResource, rid)
    if existing:
        existing.payload = resource
        existing.updated_at = datetime.now(timezone.utc)
    else:
        db.add(FHIRResource(id=rid, resource_type=rtype, resource_id=rid, payload=resource))
    db.flush()


async def _forward_to_fhir_server(resource: Dict[str, Any]) -> None:
    """Optionally forward resource to an external FHIR R4 server."""
    base = settings.fhir_base_url
    if not base:
        return
    rtype = resource.get("resourceType", "")
    rid = resource.get("id", "")
    url = f"{base}/{rtype}/{rid}"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.put(url, json=resource, headers={"Content-Type": "application/fhir+json"})
            resp.raise_for_status()
        logger.info("FHIR resource forwarded", extra={"url": url})
    except Exception as exc:
        logger.warning("FHIR forward failed (non-fatal)", extra={"url": url, "error": str(exc)})


# ─── High-level operations ────────────────────────────────────────────────────

async def enroll_patient(
    req: PatientEnrollmentRequest,
    db: Session,
) -> tuple[str, str]:
    """
    Build Patient + Encounter FHIR resources, persist, and return
    (patient_fhir_id, encounter_fhir_id).
    """
    patient_fhir_id = _uid()
    encounter_fhir_id = _uid()

    patient_resource = build_patient(req, patient_id=patient_fhir_id)
    encounter_resource = build_encounter(
        patient_fhir_id=patient_fhir_id,
        encounter_id=encounter_fhir_id,
        chief_complaint=req.chief_complaint,
    )

    _save_fhir(db, patient_resource)
    _save_fhir(db, encounter_resource)

    # Index tables for fast lookup
    db.add(
        PatientRecord(
            id=_uid(),
            fhir_patient_id=patient_fhir_id,
            name=req.name,
            phone=req.phone,
            language=req.language,
        )
    )
    db.add(
        EncounterRecord(
            id=_uid(),
            fhir_encounter_id=encounter_fhir_id,
            fhir_patient_id=patient_fhir_id,
        )
    )
    db.commit()

    await _forward_to_fhir_server(patient_resource)
    await _forward_to_fhir_server(encounter_resource)

    logger.info(
        "Patient enrolled",
        extra={"patient_fhir_id": patient_fhir_id, "encounter_fhir_id": encounter_fhir_id},
    )
    return patient_fhir_id, encounter_fhir_id


async def save_diagnostic_result(
    patient_fhir_id: str,
    encounter_fhir_id: str,
    result: DiagnosticResult,
    db: Session,
) -> DiagnosticResult:
    """
    Persist Condition + DocumentReference FHIR resources from a DiagnosticResult.
    Returns the result updated with FHIR IDs.
    """
    condition_ids: List[str] = []

    for icd in result.icd10_codes:
        cond = build_condition(patient_fhir_id, encounter_fhir_id, icd)
        _save_fhir(db, cond)
        condition_ids.append(cond["id"])
        await _forward_to_fhir_server(cond)

    note = build_clinical_note(patient_fhir_id, encounter_fhir_id, result.soap_note)
    _save_fhir(db, note)
    await _forward_to_fhir_server(note)

    # Update encounter record with SOAP text
    enc_record = (
        db.query(EncounterRecord)
        .filter(EncounterRecord.fhir_encounter_id == encounter_fhir_id)
        .first()
    )
    if enc_record:
        enc_record.soap_note = (
            f"S: {result.soap_note.subjective}\n"
            f"O: {result.soap_note.objective}\n"
            f"A: {result.soap_note.assessment}\n"
            f"P: {result.soap_note.plan}"
        )

    db.commit()
    result.fhir_encounter_id = encounter_fhir_id
    result.fhir_condition_ids = condition_ids
    return result
