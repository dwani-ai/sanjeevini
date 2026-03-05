"""Sanjeevini Agents Service.

FastAPI application that exposes Google ADK agents via HTTP.
Each agent is accessible at POST /v1/agents/{agent_name}/chat.
"""
from __future__ import annotations

import os
import uuid
import logging
from typing import Any, Dict, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from pydantic import BaseModel
from prometheus_fastapi_instrumentator import Instrumentator

from diagnostics_agent import diagnostics_agent
from enrollment_agent import enrollment_agent
from orchestrator import medical_orchestrator
from transcription_agent import transcription_agent

# ─── App ─────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Sanjeevini Agents Service",
    description="Google ADK medical agents: enrollment, transcription, diagnostics, orchestrator.",
    version="1.0.0",
)
logger = logging.getLogger("sanjeevini-agents")

_AGENTS = {
    "enrollment_agent": enrollment_agent,
    "transcription_agent": transcription_agent,
    "diagnostics_agent": diagnostics_agent,
    "medical_orchestrator": medical_orchestrator,
}

def _build_session_service(agent_name: str):
    """
    Prefer Redis-backed ADK sessions when available; fall back to in-memory.
    This keeps local development resilient while enabling persistent sessions
    in production deployments.
    """
    redis_url = os.getenv("AGENTS_REDIS_URL", "").strip()
    if redis_url:
        try:
            # Optional import: not all ADK versions expose RedisSessionService.
            from google.adk.sessions import RedisSessionService  # type: ignore
            try:
                return RedisSessionService(redis_url=redis_url, namespace=f"sanjeevini:{agent_name}")
            except TypeError:
                # Compatibility path for ADK versions with different ctor signatures.
                return RedisSessionService(redis_url)
        except Exception as exc:
            logger.warning("Redis session backend unavailable; using in-memory sessions: %s", exc)
    return InMemorySessionService()


_session_services = {
    name: _build_session_service(name) for name in _AGENTS
}
_runners: Dict[str, Runner] = {
    name: Runner(
        agent=agent,
        app_name=f"sanjeevini_{name}",
        session_service=_session_services[name],
    )
    for name, agent in _AGENTS.items()
}

# CORS
_ALLOWED_ORIGINS = [o.strip() for o in os.getenv("AGENTS_ALLOWED_ORIGINS", "http://localhost").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Metrics
if os.getenv("AGENTS_ENABLE_METRICS", "1") == "1":
    Instrumentator(excluded_handlers=["/healthz"]).instrument(app).expose(app, endpoint="/metrics")

_AGENTS_API_KEY = os.getenv("AGENTS_API_KEY", "")


# ─── Auth ─────────────────────────────────────────────────────────────────────

async def _check_key(x_api_key: Optional[str]) -> None:
    if _AGENTS_API_KEY and x_api_key != _AGENTS_API_KEY:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


# ─── Request/Response models ──────────────────────────────────────────────────

class AgentChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None


class AgentChatResponse(BaseModel):
    reply: str
    agent_name: str
    session_id: str


# ─── Routes ──────────────────────────────────────────────────────────────────

@app.get("/healthz", tags=["Health"])
async def healthz() -> Dict[str, str]:
    return {"status": "ok", "agents": list(_AGENTS.keys())}


@app.post("/v1/agents/{agent_name}/chat", response_model=AgentChatResponse, tags=["Agents"])
async def agent_chat(
    agent_name: str,
    payload: AgentChatRequest,
    request: Request,
) -> AgentChatResponse:
    await _check_key(request.headers.get("X-API-Key"))

    if agent_name not in _AGENTS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown agent '{agent_name}'. Available: {list(_AGENTS.keys())}",
        )

    session_id = payload.session_id or str(uuid.uuid4())
    runner = _runners[agent_name]
    session_svc = _session_services[agent_name]

    # Ensure session exists
    existing = await session_svc.get_session(
        app_name=f"sanjeevini_{agent_name}", user_id="user", session_id=session_id
    )
    if existing is None:
        await session_svc.create_session(
            app_name=f"sanjeevini_{agent_name}", user_id="user", session_id=session_id
        )

    from google.genai import types as genai_types

    content = genai_types.Content(
        role="user",
        parts=[genai_types.Part(text=payload.message)],
    )

    reply_parts: list[str] = []
    async for event in runner.run_async(
        user_id="user",
        session_id=session_id,
        new_message=content,
    ):
        if event.is_final_response() and event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    reply_parts.append(part.text)

    reply = " ".join(reply_parts).strip() or "I'm processing your request."

    return AgentChatResponse(
        reply=reply,
        agent_name=agent_name,
        session_id=session_id,
    )


if __name__ == "__main__":
    port = int(os.getenv("AGENTS_PORT", "8081"))
    uvicorn.run(app, host="0.0.0.0", port=port)
