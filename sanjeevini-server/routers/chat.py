"""Chat router — text chat and speech-to-speech endpoints.

POST /v1/chat              — text in, text/JSON out
POST /v1/speech_to_speech  — audio in, MP3 out (via MedASR → agent/LLM → TTS)
"""
from __future__ import annotations

import base64
import os
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from config import logger, settings
from deps import limiter, require_api_key
from models import ALLOWED_AGENTS, ALLOWED_LANGUAGES, DEFAULT_AGENT_NAME, ChatRequest
from services.medasr import transcribe_audio
from services.medgemma import plain_chat
from services.session import append_to_session, get_session_context
from services.tts import synthesize_speech

router = APIRouter(prefix="/v1", tags=["Chat"])
_MAX_SESSION_ID_LEN = 128


async def _call_agent(agent_name: str, text: str, session_id: Optional[str], request_id: Optional[str]) -> str:
    """Forward a text message to the agents service and return the reply."""
    url = f"{settings.agent_base_url}/v1/agents/{agent_name}/chat"
    payload: Dict[str, Any] = {"message": text, "session_id": session_id}
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if settings.agents_api_key:
        headers["X-API-Key"] = settings.agents_api_key
    if request_id:
        headers["X-Request-ID"] = request_id

    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Agent service timed out")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Agent service error: {exc}")

    return resp.json().get("reply", "")


@router.post("/chat", summary="Text chat with medical agent or LLM")
@limiter.limit("60/minute")
async def chat(
    request: Request,
    payload: ChatRequest,
    _: None = Depends(require_api_key),
) -> Dict[str, Any]:
    text = (payload.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text must not be empty")

    request_id = getattr(request.state, "request_id", None)
    session_id = (request.headers.get("X-Session-ID") or "").strip() or None
    if session_id and len(session_id) > _MAX_SESSION_ID_LEN:
        raise HTTPException(status_code=400, detail="X-Session-ID too long")

    if payload.mode == "agent":
        agent_name = payload.agent_name or DEFAULT_AGENT_NAME
        if agent_name not in ALLOWED_AGENTS:
            raise HTTPException(status_code=400, detail=f"Unknown agent. Choose from {ALLOWED_AGENTS}")
        reply = await _call_agent(agent_name, text, session_id=session_id, request_id=request_id)
    else:
        context = await get_session_context(session_id) if session_id else []
        reply = await plain_chat(text, context=context, request_id=request_id)

    if session_id:
        await append_to_session(session_id, text, reply)

    return {"user": text, "reply": reply}


@router.post(
    "/speech_to_speech",
    summary="Voice conversation — audio in, MP3 out",
    responses={
        200: {"description": "MP3 audio response", "content": {"audio/mp3": {}}},
        400: {"description": "Invalid language or empty audio"},
        413: {"description": "File too large"},
        504: {"description": "External service timeout"},
    },
)
@limiter.limit("20/minute")
async def speech_to_speech(
    request: Request,
    file: UploadFile = File(...),
    language: str = Query("kannada", description=f"Audio language. One of: {sorted(ALLOWED_LANGUAGES)}"),
    mode: str = Query("agent", description="'llm' for direct MedGemma or 'agent' for multi-agent pipeline"),
    agent_name: Optional[str] = Query(None),
    _: None = Depends(require_api_key),
) -> Response:
    if language not in ALLOWED_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language '{language}'")
    if mode not in {"llm", "agent"}:
        raise HTTPException(status_code=400, detail="mode must be 'llm' or 'agent'")

    request_id = getattr(request.state, "request_id", None)
    session_id = (request.headers.get("X-Session-ID") or "").strip() or None
    if session_id and len(session_id) > _MAX_SESSION_ID_LEN:
        raise HTTPException(status_code=400, detail="X-Session-ID too long")

    # 1. Transcribe with MedASR
    asr_result = await transcribe_audio(file=file, language=language, request_id=request_id)
    text = asr_result.text
    if not text:
        raise HTTPException(status_code=400, detail="No speech detected in audio")

    # 2. Get LLM / agent reply
    if mode == "agent":
        selected_agent = agent_name or DEFAULT_AGENT_NAME
        if selected_agent not in ALLOWED_AGENTS:
            raise HTTPException(status_code=400, detail=f"Unknown agent: {selected_agent}")
        reply_text = await _call_agent(selected_agent, text, session_id=session_id, request_id=request_id)
    else:
        context = await get_session_context(session_id) if session_id else []
        reply_text = await plain_chat(text, context=context, request_id=request_id)

    if not reply_text:
        raise HTTPException(status_code=502, detail="Empty reply from model")

    if session_id:
        await append_to_session(session_id, text, reply_text)

    # 3. Synthesise speech
    audio_bytes = await synthesize_speech(reply_text, language=language, request_id=request_id)

    return_json = request.query_params.get("format") == "json"
    if return_json:
        return JSONResponse({
            "transcription": text,
            "reply": reply_text,
            "audio_base64": base64.b64encode(audio_bytes).decode(),
        })

    return Response(
        content=audio_bytes,
        media_type="audio/mp3",
        headers={
            "Content-Disposition": 'inline; filename="response.mp3"',
            "Cache-Control": "no-cache",
            "X-Transcription": text[:200],
        },
    )
