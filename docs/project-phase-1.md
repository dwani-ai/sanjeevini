---
name: Sanjeevini Medical AI
overview: Build Sanjeevini — a multi-agent medical diagnostics system — on top of the dwani-ai/talk architecture, integrating a voice-based patient enrollment agent, MedASR-powered medical transcription, and MedGemma-powered diagnostics with SOAP note generation and FHIR-compatible output.
todos:
  - id: scaffold
    content: "Project scaffold: directory structure, .env.example, requirements.txt, compose.yml"
    status: pending
  - id: medasr-service
    content: MedASR service client and /v1/transcribe router
    status: pending
  - id: medgemma-service
    content: MedGemma service client with SOAP, symptom, and ICD prompt templates
    status: pending
  - id: fhir-layer
    content: FHIR R4 resource builder (Patient, Encounter, Condition, DocumentReference) with PostgreSQL storage
    status: pending
  - id: enrollment-agent
    content: Google ADK enrollment_agent for voice-driven patient intake
    status: pending
  - id: transcription-agent
    content: Google ADK transcription_agent integrating MedASR and MedGemma
    status: pending
  - id: diagnostics-agent
    content: Google ADK diagnostics_agent for SOAP notes and ICD-10 codes
    status: pending
  - id: orchestrator-agent
    content: Google ADK medical_orchestrator routing enrollment → transcription → diagnostics
    status: pending
  - id: server-app
    content: sanjeevini-server FastAPI app with all routers, auth, rate limiting, metrics
    status: pending
  - id: ui
    content: Sanjeevini UI React/Vite with Enrollment, Transcription, and Diagnostics tabs
    status: pending
  - id: compose
    content: Docker Compose file wiring all services with health checks
    status: pending
  - id: tests
    content: "Integration tests: audio → enrollment → transcription → diagnostics → FHIR output"
    status: pending
isProject: false
---

# Sanjeevini — Medical Diagnostics Multi-Agent System

## Architecture Overview

```mermaid
flowchart LR
  subgraph client["Client (SanjeeviniUI)"]
    ui["React SPA\n(voice + forms)"]
  end

  subgraph api["sanjeevini-server (FastAPI)"]
    s2s["POST /v1/speech_to_speech"]
    chat["POST /v1/chat"]
    enroll["POST /v1/enroll"]
    transcribe["POST /v1/transcribe"]
    diagnose["POST /v1/diagnose"]
  end

  subgraph agents["agents-service (FastAPI + Google ADK)"]
    enrollment["enrollment_agent"]
    transcription["transcription_agent"]
    diagnostics["diagnostics_agent"]
    orchestrator["medical_orchestrator"]
  end

  subgraph external["External Model Services"]
    medasr["MedASR\n(port 10803)"]
    tts["TTS-Indic\n(port 10804)"]
    medgemma["MedGemma LLM\n(port 10802, OpenAI-compat)"]
  end

  subgraph storage["Storage"]
    redis["Redis (sessions)"]
    postgres["PostgreSQL (patients/FHIR)"]
    fhir["FHIR Resources\n(Patient, Encounter,\nCondition, ClinicalNote)"]
  end

  ui -->|audio + session| s2s
  ui -->|text| chat
  s2s -->|audio| medasr
  medasr -->|transcript| s2s
  chat -->|mode=agent| agents
  s2s -->|mode=agent| agents

  orchestrator --> enrollment
  orchestrator --> transcription
  orchestrator --> diagnostics

  enrollment -->|LiteLLM| medgemma
  transcription -->|LiteLLM| medgemma
  diagnostics -->|LiteLLM| medgemma

  enrollment -->|store Patient FHIR| postgres
  transcription -->|store ClinicalNote FHIR| postgres
  diagnostics -->|store Condition FHIR + SOAP| postgres

  s2s -->|reply text| tts
  tts -->|mp3| ui
```

## Reference Stack (from dwani-ai/talk)

- `talk-server/main.py` — FastAPI app structure, CORS, rate limiting, auth middleware
- `talk-server/routers/chat.py` — `/v1/chat` and `/v1/speech_to_speech` pattern to replicate
- `compose.yml` — Docker Compose with `talk`, `talk-ui`, `agents`, `redis`, `postgres` services
- `.env.example` — Environment variable pattern for ASR/TTS/LLM URLs

## Project Structure to Build

```
sanjeevini/
├── sanjeevini-server/          # FastAPI backend (fork of talk-server)
│   ├── main.py
│   ├── config.py
│   ├── models.py               # Pydantic models: PatientEnrollment, SOAPNote, DiagnosticResult
│   ├── deps.py
│   ├── services/
│   │   ├── medasr.py           # MedASR transcription client
│   │   ├── medgemma.py         # MedGemma LLM client (OpenAI-compat)
│   │   ├── tts.py              # TTS client
│   │   ├── fhir.py             # FHIR resource builder/serialiser
│   │   └── session.py          # Redis session management
│   └── routers/
│       ├── enrollment.py       # POST /v1/enroll (voice → patient FHIR)
│       ├── transcription.py    # POST /v1/transcribe (audio → MedASR → SOAP)
│       ├── diagnostics.py      # POST /v1/diagnose (text/audio → MedGemma)
│       ├── chat.py             # POST /v1/chat + /v1/speech_to_speech
│       └── health.py
├── agents/                     # Google ADK agents service
│   ├── main.py
│   ├── enrollment_agent.py     # Voice-driven patient enrollment
│   ├── transcription_agent.py  # MedASR → structured transcript
│   ├── diagnostics_agent.py    # MedGemma SOAP + ICD codes
│   ├── orchestrator.py         # Routes tasks to sub-agents
│   └── requirements.txt
├── sanjeevini-ui/              # React/Vite SPA (fork of talk-ui)
│   ├── src/
│   │   ├── components/
│   │   │   ├── EnrollmentTab.tsx
│   │   │   ├── TranscriptionTab.tsx
│   │   │   └── DiagnosticsTab.tsx
│   │   └── App.tsx
├── .env.example
├── compose.yml
├── requirements.txt
└── model_requirements.txt
```

---

## Step-by-Step Implementation Plan

### Step 1 — Project Scaffold & Configuration

- Copy the `compose.yml`, `.env.example`, and `main.py` patterns from dwani-ai/talk as the base
- Create `.env.example` with medical-specific variables:
  - `SANJEEVINI_MEDASR_URL` (MedASR endpoint, port 10803)
  - `SANJEEVINI_MEDGEMMA_URL` (MedGemma OpenAI-compat endpoint, port 10802)
  - `SANJEEVINI_TTS_URL` (TTS-Indic endpoint, port 10804)
  - `SANJEEVINI_FHIR_BASE_URL` (optional FHIR server)
  - `SANJEEVINI_REDIS_URL`, `SANJEEVINI_DATABASE_URL`
- Create `requirements.txt`:
  - `fastapi`, `uvicorn`, `httpx`, `pydantic>=2`, `slowapi`, `redis`, `sqlalchemy`, `psycopg[binary]`, `fhir.resources`, `google-adk`, `litellm`, `prometheus-fastapi-instrumentator`
- Create `model_requirements.txt`:
  - `transformers`, `torch`, `accelerate`, `huggingface_hub` (for running MedASR/MedGemma locally if needed)

### Step 2 — MedASR Transcription Service

- Create `sanjeevini-server/services/medasr.py`
- Wrap the [MedASR HuggingFace quickstart](https://colab.research.google.com/github/google-health/medasr/blob/main/notebooks/quick_start_with_hugging_face.ipynb) into an async httpx client that calls `SANJEEVINI_MEDASR_URL/v1/audio/transcriptions`
- Input: audio file (WAV/MP3), language code
- Output: raw transcript text + word-level timestamps
- Create `routers/transcription.py`: `POST /v1/transcribe` accepts audio upload → calls MedASR → returns structured transcript JSON

### Step 3 — MedGemma Diagnostics Service

- Create `sanjeevini-server/services/medgemma.py`
- Wrap [MedGemma API](https://developers.google.com/health-ai-developer-foundations/medgemma) via the OpenAI-compatible client (same pattern as `call_llm` in dwani-ai/talk's `services.py`)
- Three prompt templates:
  1. **SOAP Note generation** — given transcript, produce Subjective/Objective/Assessment/Plan
  2. **Symptom extraction** — extract structured symptoms, medications, vitals
  3. **Differential diagnosis** — given symptoms, suggest differential diagnoses with ICD-10 codes
- Create `routers/diagnostics.py`: `POST /v1/diagnose` accepts transcript text → calls MedGemma → returns `DiagnosticResult` (SOAP + ICD codes)

### Step 4 — FHIR Resource Layer

- Create `sanjeevini-server/services/fhir.py`
- Use the `fhir.resources` Python package to build standard FHIR R4 resources:
  - `Patient` — from enrollment data (name, DOB, gender, language)
  - `Encounter` — per clinical visit
  - `Condition` — from ICD-10 codes produced by MedGemma
  - `DocumentReference` (ClinicalNote) — the SOAP note as a FHIR document
- Store serialised FHIR JSON in PostgreSQL (jsonb column) — no external FHIR server required initially
- Optionally forward to an external FHIR server via `SANJEEVINI_FHIR_BASE_URL`

### Step 5 — Voice Enrollment Agent (Google ADK)

- Create `agents/enrollment_agent.py` using Google ADK's `Agent` class (same pattern as dwani-ai/talk's ADK agents)
- The agent conducts a structured voice interview to collect:
  - Patient name, age, gender, preferred language
  - Chief complaint, duration, medical history, current medications, allergies
- Uses multi-turn conversation with session state stored in Redis
- On completion, calls `fhir.py` to create a `Patient` + `Encounter` FHIR resource
- Exposed via `POST /v1/agents/enrollment_agent/chat`

### Step 6 — Medical Transcription Agent (Google ADK)

- Create `agents/transcription_agent.py`
- Receives audio (or pre-transcribed text) from a clinical encounter
- Tool calls: `transcribe_audio(audio_bytes)` → MedASR → raw text
- Tool calls: `structure_transcript(raw_text)` → MedGemma → structured clinical note
- Returns structured note + attaches to the open `Encounter` FHIR resource

### Step 7 — Diagnostics Agent (Google ADK)

- Create `agents/diagnostics_agent.py`
- Receives the structured transcript from the transcription agent
- Tool calls:
  - `generate_soap_note(transcript)` → MedGemma
  - `extract_conditions(soap_note)` → ICD-10 codes via MedGemma
  - `suggest_investigations(conditions)` → lab/imaging recommendations
- Stores `Condition` and SOAP `DocumentReference` FHIR resources
- Returns full diagnostic report

### Step 8 — Medical Orchestrator Agent

- Create `agents/orchestrator.py`
- Routes a patient visit end-to-end:
  1. Calls `enrollment_agent` (if new patient) or loads existing `Patient` FHIR
  2. Calls `transcription_agent` on the visit audio
  3. Calls `diagnostics_agent` on the transcript
  4. Assembles and returns the complete visit summary
- Exposed as `agent_name: "medical_orchestrator"` in the agents service

### Step 9 — sanjeevini-server FastAPI App

- Modelled directly on `talk-server/main.py`
- Include routers: `enrollment`, `transcription`, `diagnostics`, `chat` (speech_to_speech), `health`
- `speech_to_speech` endpoint: audio → MedASR → medical_orchestrator agent → TTS → MP3
- Session management: Redis (same as dwani-ai/talk pattern)
- Auth: optional API key via `SANJEEVINI_API_KEY`
- Rate limiting via `slowapi`
- Metrics via `prometheus-fastapi-instrumentator`

### Step 10 — Sanjeevini UI (React/Vite)

- Fork the `talk-ui` from dwani-ai/talk as base
- Add three medical-specific tabs:
  - **Enrollment Tab** — voice-driven patient registration, displays captured patient card
  - **Transcription Tab** — audio upload or live recording, shows transcript + structured clinical note
  - **Diagnostics Tab** — displays SOAP note, ICD codes, differential diagnoses, investigation recommendations
- Language selector supports Indian languages (Kannada, Hindi, Tamil, etc.) via MedASR's multilingual support

### Step 11 — Docker Compose & Deployment

- `compose.yml` with services:
  - `sanjeevini-server` (port 8000)
  - `sanjeevini-ui` (port 80)
  - `agents` (port 8081)
  - `redis:7-alpine` (port 6379)
  - `postgres:16-alpine` (port 5432)
  - Optional: `medasr` container if self-hosting (GPU required, ≥24 GB VRAM)
  - Optional: `medgemma` container (vLLM serving MedGemma, port 10802)
- Health checks on all services (same pattern as dwani-ai/talk's `compose.yml`)
- GPU profile for model services

### Step 12 — Testing & Validation

- Unit tests for each service (`medasr.py`, `medgemma.py`, `fhir.py`) using `pytest` + `httpx.AsyncClient`
- Integration test: upload `kannada_female.wav` → enrollment → transcription → diagnostics → assert FHIR Patient created
- Use MedASR's [quickstart notebook](https://colab.research.google.com/github/google-health/medasr/blob/main/notebooks/quick_start_with_hugging_face.ipynb) and [fine-tuning notebook](https://colab.sandbox.google.com/github/google-health/medasr/blob/main/notebooks/fine_tune_with_hugging_face.ipynb) for validating transcription quality on medical audio

---

## Key External Dependencies

- **MedASR** — `google-health/medasr` on HuggingFace; self-hosted or via [asr-indic-server](https://github.com/dwani-ai/asr-indic-server) with MedASR weights
- **MedGemma** — `google/medgemma` on HuggingFace; served via vLLM (OpenAI-compat API) at port 10802
- **TTS** — [dwani-ai/tts-indic-server](https://github.com/dwani-ai/tts-indic-server) at port 10804 (for voice responses in Indian languages)
- **FHIR** — `fhir.resources` Python package; optional external FHIR R4 server
- **Google ADK** — `google-adk` Python package for agent orchestration

## Data Flow Summary

```mermaid
sequenceDiagram
  participant P as Patient(voice)
  participant UI as SanjeeviniUI
  participant S as sanjeevini-server
  participant O as medical_orchestrator
  participant E as enrollment_agent
  participant T as transcription_agent
  participant D as diagnostics_agent
  participant MA as MedASR
  participant MG as MedGemma
  participant DB as PostgreSQL(FHIR)

  P->>UI: speak (Kannada/Hindi/etc.)
  UI->>S: POST /v1/speech_to_speech (audio)
  S->>MA: transcribe audio
  MA-->>S: raw transcript
  S->>O: orchestrate(transcript, session_id)
  O->>E: enroll_patient(transcript)
  E->>MG: extract patient info
  E->>DB: store Patient FHIR
  O->>T: transcribe_encounter(transcript)
  T->>MG: structure clinical note
  T->>DB: store Encounter + ClinicalNote FHIR
  O->>D: diagnose(structured_note)
  D->>MG: generate SOAP + ICD codes
  D->>DB: store Condition + DocumentReference FHIR
  O-->>S: full diagnostic report
  S->>UI: TTS audio response + JSON report
```