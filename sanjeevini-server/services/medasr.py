"""MedASR service client.

Wraps Google Health AI's MedASR model served behind an OpenAI-compatible
/v1/audio/transcriptions endpoint (same interface as the dwani asr-indic-server).

Reference:
  https://developers.google.com/health-ai-developer-foundations/medasr
  https://colab.research.google.com/github/google-health/medasr/blob/main/notebooks/quick_start_with_hugging_face.ipynb
"""
from __future__ import annotations

import io
from typing import Any, Dict, Optional

import httpx
from fastapi import HTTPException, UploadFile

from config import ASR_TIMEOUT, logger, settings


class MedASRResult:
    def __init__(self, text: str, language: str, words: Optional[list] = None, duration: Optional[float] = None):
        self.text = text
        self.language = language
        self.words = words or []
        self.duration = duration


async def transcribe_audio(
    file: UploadFile,
    language: str,
    request_id: Optional[str] = None,
) -> MedASRResult:
    """Send audio to MedASR and return the transcription result."""
    audio_bytes = await file.read()
    if len(audio_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Audio file exceeds maximum allowed size")

    filename = file.filename or "audio.wav"
    content_type = file.content_type or "audio/wav"

    headers: Dict[str, str] = {}
    if request_id:
        headers["X-Request-ID"] = request_id

    url = f"{settings.medasr_url}/v1/audio/transcriptions"
    logger.info("Sending audio to MedASR", extra={"url": url, "language": language, "size": len(audio_bytes)})

    try:
        async with httpx.AsyncClient(timeout=ASR_TIMEOUT) as client:
            resp = await client.post(
                url,
                files={"file": (filename, io.BytesIO(audio_bytes), content_type)},
                data={"language": language, "response_format": "verbose_json"},
                headers=headers,
            )
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="MedASR service timed out")
    except httpx.HTTPStatusError as exc:
        logger.error("MedASR returned error", extra={"status": exc.response.status_code, "body": exc.response.text})
        raise HTTPException(status_code=502, detail=f"MedASR error: {exc.response.text}")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"MedASR connection error: {exc}")

    data: Dict[str, Any] = resp.json()
    text: str = data.get("text", "").strip()
    words = data.get("words", [])
    duration = data.get("duration")

    logger.info("MedASR transcription done", extra={"chars": len(text), "language": language})
    return MedASRResult(text=text, language=language, words=words, duration=duration)


async def transcribe_bytes(
    audio_bytes: bytes,
    language: str,
    filename: str = "audio.wav",
    request_id: Optional[str] = None,
) -> MedASRResult:
    """Transcribe raw audio bytes (used from ADK agent tool calls)."""
    headers: Dict[str, str] = {}
    if request_id:
        headers["X-Request-ID"] = request_id

    url = f"{settings.medasr_url}/v1/audio/transcriptions"
    try:
        async with httpx.AsyncClient(timeout=ASR_TIMEOUT) as client:
            resp = await client.post(
                url,
                files={"file": (filename, io.BytesIO(audio_bytes), "audio/wav")},
                data={"language": language, "response_format": "verbose_json"},
                headers=headers,
            )
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="MedASR service timed out")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"MedASR error: {exc}")

    data: Dict[str, Any] = resp.json()
    return MedASRResult(
        text=data.get("text", "").strip(),
        language=language,
        words=data.get("words", []),
        duration=data.get("duration"),
    )
