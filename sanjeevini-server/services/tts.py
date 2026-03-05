"""TTS service client (dwani tts-indic-server compatible)."""
from __future__ import annotations

from typing import Optional

import httpx
from fastapi import HTTPException

from config import TTS_TIMEOUT, logger, settings


async def synthesize_speech(
    text: str,
    language: str = "kannada",
    request_id: Optional[str] = None,
) -> bytes:
    """Convert text to speech via TTS-Indic server and return MP3 bytes."""
    url = f"{settings.tts_url}/v1/audio/speech"
    headers = {"Content-Type": "application/json"}
    if request_id:
        headers["X-Request-ID"] = request_id

    logger.info("TTS request", extra={"url": url, "language": language, "chars": len(text)})
    try:
        async with httpx.AsyncClient(timeout=TTS_TIMEOUT) as client:
            resp = await client.post(url, json={"text": text, "language": language}, headers=headers)
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="TTS service timed out")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"TTS error: {exc.response.text}")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"TTS connection error: {exc}")

    audio = resp.content
    if not audio:
        raise HTTPException(status_code=502, detail="TTS returned empty audio")
    logger.info("TTS audio received", extra={"bytes": len(audio)})
    return audio
