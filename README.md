# Sanjeevini — Medical AI Agents for Diagnostics

A multi-agent medical diagnostics system built on the [dwani-ai/talk](https://github.com/dwani-ai/talk) architecture, powered by Google Health AI Developer Foundations.

## Pipeline

```
Patient voice (Kannada/Hindi/…)
       │
       ▼ MedASR (speech-to-text, medical domain)
  Raw Transcript
       │
       ▼ enrollment_agent (Google ADK)
  FHIR Patient + Encounter
       │
       ▼ transcription_agent (Google ADK)
  Structured Clinical Note
       │
       ▼ diagnostics_agent (Google ADK + MedGemma)
  SOAP Note + ICD-10 Codes + Investigations
       │
       ▼ FHIR Condition + DocumentReference (PostgreSQL)
```

## Services

| Service | Port | Description |
|---------|------|-------------|
| `sanjeevini-ui` | 80 | React/Vite SPA (Enrollment / Transcription / Diagnostics tabs) |
| `sanjeevini-server` | 8000 | FastAPI backend — ASR, LLM, FHIR |
| `agents` | 8081 | Google ADK agents service |
| `redis` | 6379 | Session storage |
| `postgres` | 5432 | FHIR resource storage (JSONB) |

**External model services (self-hosted or on-host):**

| Service | Port | Reference |
|---------|------|-----------|
| MedASR | 10803 | [google-health/medasr](https://developers.google.com/health-ai-developer-foundations/medasr) |
| MedGemma (vLLM) | 10802 | [google/medgemma](https://developers.google.com/health-ai-developer-foundations/medgemma) |
| TTS-Indic | 10804 | [dwani-ai/tts-indic-server](https://github.com/dwani-ai/tts-indic-server) |

## Quick Start

```bash
# 1. Clone and configure
cp .env.example .env
# Edit .env: set SANJEEVINI_MEDASR_URL, SANJEEVINI_MEDGEMMA_URL, SANJEEVINI_TTS_URL

# 2. Start all services
docker compose up -d

# 3. Open the UI
open http://localhost
```

## Local Development

```bash
# Backend
cd sanjeevini-server
pip install -r requirements.txt
python main.py

# Agents
cd agents
pip install -r requirements.txt
python main.py

# UI
cd sanjeevini-ui
npm install
npm run dev   # → http://localhost:5173
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/enroll` | Register patient, create FHIR Patient + Encounter |
| `POST` | `/v1/transcribe` | Transcribe audio via MedASR |
| `POST` | `/v1/diagnose` | SOAP note + ICD-10 via MedGemma |
| `POST` | `/v1/chat` | Text chat with medical agent |
| `POST` | `/v1/speech_to_speech` | Voice → MedASR → Agent → TTS → MP3 |
| `GET`  | `/v1/patients/search` | Find patients by name/phone |
| `GET`  | `/v1/patients/{id}/history` | Past encounter history |
| `GET`  | `/v1/encounters/{id}/summary` | Full visit summary |
| `GET`  | `/health` | Health check |

## Running Tests

```bash
pip install -r tests/requirements-test.txt -r sanjeevini-server/requirements.txt
pytest
```

## References

- [Google Health AI Developer Foundations](https://developers.google.com/health-ai-developer-foundations)
- [MedASR](https://developers.google.com/health-ai-developer-foundations/medasr)
- [MedGemma](https://developers.google.com/health-ai-developer-foundations/medgemma)
- [FHIR R4](https://www.hl7.org/fhir/overview.html)
- [dwani-ai/talk](https://github.com/dwani-ai/talk)

---

> ⚠ All AI-generated diagnostic outputs must be reviewed by a licensed medical professional before clinical use.
