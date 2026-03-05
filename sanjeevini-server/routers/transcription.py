"""POST /v1/transcribe — audio → MedASR → structured transcript."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile

from config import logger
from deps import limiter, require_api_key
from models import ALLOWED_LANGUAGES, TranscriptionResult
from services.medasr import transcribe_audio

router = APIRouter(prefix="/v1", tags=["Transcription"])


@router.post(
    "/transcribe",
    summary="Transcribe medical audio via MedASR",
    response_model=TranscriptionResult,
    responses={
        200: {"description": "Transcript with optional word-level timestamps"},
        400: {"description": "Unsupported language or empty audio"},
        413: {"description": "File too large"},
        504: {"description": "MedASR timeout"},
    },
)
@limiter.limit("30/minute")
async def transcribe(
    request: Request,
    file: UploadFile = File(..., description="Audio file (WAV or MP3)"),
    language: str = Query("kannada", description=f"Audio language. One of: {sorted(ALLOWED_LANGUAGES)}"),
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    if language not in ALLOWED_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language '{language}'. Choose from {sorted(ALLOWED_LANGUAGES)}")

    request_id = getattr(request.state, "request_id", None)
    logger.info("Transcription request", extra={"language": language, "filename": file.filename, "request_id": request_id})

    result = await transcribe_audio(file=file, language=language, request_id=request_id)

    if not result.text:
        raise HTTPException(status_code=400, detail="No speech detected in the uploaded audio")

    return TranscriptionResult(
        transcript=result.text,
        language=result.language,
        duration_seconds=result.duration,
        words=result.words or [],
    )
