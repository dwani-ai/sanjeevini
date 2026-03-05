"""Sanjeevini Medical AI — FastAPI backend server.

Architecture mirrors dwani-ai/talk talk-server with medical extensions:
  - MedASR transcription
  - MedGemma diagnostics (SOAP + ICD-10)
  - FHIR R4 persistence
  - Google ADK multi-agent orchestration
"""
from __future__ import annotations

import argparse
import os
import uuid
from typing import Dict, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi.errors import RateLimitExceeded

from config import logger, settings
from db.base import init_db
from deps import limiter
from routers import chat, diagnostics, enrollment, health, transcription

# ─── App ─────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Sanjeevini — Medical AI API",
    description=(
        "Multi-agent medical diagnostics system: voice enrollment, "
        "MedASR transcription, MedGemma SOAP + ICD-10 diagnostics, FHIR R4 storage."
    ),
    version="1.0.0",
    redirect_slashes=False,
    openapi_tags=[
        {"name": "Health", "description": "Service health check"},
        {"name": "Enrollment", "description": "Patient registration and FHIR Patient resources"},
        {"name": "Transcription", "description": "MedASR audio transcription"},
        {"name": "Diagnostics", "description": "MedGemma SOAP notes and ICD-10 diagnoses"},
        {"name": "Chat", "description": "Voice and text chat interface"},
    ],
)
app.state.limiter = limiter


# ─── Tracing ─────────────────────────────────────────────────────────────────

def _setup_tracing() -> None:
    if not settings.enable_tracing:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": "sanjeevini-server"}))
        endpoint = os.getenv("SANJEEVINI_OTEL_ENDPOINT", "").strip() or None
        exporter = OTLPSpanExporter(endpoint=endpoint) if endpoint else OTLPSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
    except Exception as exc:
        logger.warning("Tracing setup skipped: %s", exc)


def _setup_metrics() -> None:
    if not settings.enable_metrics:
        return
    Instrumentator(excluded_handlers=["/health"]).instrument(app).expose(app, endpoint="/metrics")


_setup_tracing()
_setup_metrics()


# ─── Startup ──────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def on_startup() -> None:
    try:
        init_db()
        logger.info("Database tables initialised")
    except Exception as exc:
        logger.warning("DB init failed (continuing): %s", exc)

    if settings.enforce_env:
        required = ["SANJEEVINI_MEDASR_URL", "SANJEEVINI_MEDGEMMA_URL", "SANJEEVINI_TTS_URL"]
        missing = [k for k in required if not os.getenv(k)]
        if missing:
            raise RuntimeError(f"Missing required env vars: {missing}")


# ─── Error handlers ───────────────────────────────────────────────────────────

def _error_body(status_code: int, message: str, request_id: str = "") -> dict:
    return {
        "error": {
            "code": str(status_code),
            "message": message,
            "request_id": request_id or str(uuid.uuid4()),
        },
        "detail": message,
    }


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    rid = getattr(request.state, "request_id", str(uuid.uuid4()))
    resp = JSONResponse(status_code=429, content=_error_body(429, "Rate limit exceeded.", rid))
    resp.headers["Retry-After"] = "60"
    return resp


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    rid = getattr(request.state, "request_id", str(uuid.uuid4()))
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return JSONResponse(status_code=exc.status_code, content=_error_body(exc.status_code, detail, rid))


# ─── CORS ─────────────────────────────────────────────────────────────────────

_CORS_ORIGINS = [
    "http://localhost",
    "http://localhost:5173",
    "http://localhost:11080",
    "http://127.0.0.1:5173",
    "http://sanjeevini-ui",
]


def _allow_origin(origin: Optional[str]) -> bool:
    if not origin:
        return False
    return origin in _CORS_ORIGINS or (
        origin.startswith("https://") and origin.endswith(".sanjeevini.ai")
    )


@app.middleware("http")
async def cors_middleware(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method == "OPTIONS" and _allow_origin(origin):
        return Response(
            status_code=200,
            headers={
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, X-Session-ID, X-Request-ID, X-API-Key",
                "Access-Control-Max-Age": "86400",
            },
        )
    response = await call_next(request)
    if _allow_origin(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, X-Session-ID, X-Request-ID, X-API-Key"
        )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response


# ─── Routers ──────────────────────────────────────────────────────────────────

app.include_router(health.router)
app.include_router(enrollment.router)
app.include_router(transcription.router)
app.include_router(diagnostics.router)
app.include_router(chat.router)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
