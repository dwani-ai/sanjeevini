import logging
import os
import sys

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    medasr_url: str = "http://localhost:10803"
    medgemma_url: str = "http://localhost:10802"
    medgemma_model: str = "google/medgemma-4b-it"
    tts_url: str = "http://localhost:10804"

    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+psycopg://sanjeevini:sanjeevini@localhost:5432/sanjeevini"

    api_key: str = ""
    fhir_base_url: str = ""

    session_ttl_seconds: int = 86400
    session_context_limit: int = 20
    session_max_history: int = 40

    asr_timeout: float = 60.0
    tts_timeout: float = 30.0
    llm_timeout: float = 120.0
    max_upload_bytes: int = 52_428_800  # 50 MB

    enable_metrics: bool = True
    enable_tracing: bool = False
    enforce_env: bool = False

    agent_base_url: str = "http://agents:8081"
    agents_api_key: str = ""

    model_config = {"env_prefix": "SANJEEVINI_"}


settings = Settings()

logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("sanjeevini")

ASR_TIMEOUT = settings.asr_timeout
TTS_TIMEOUT = settings.tts_timeout
LLM_TIMEOUT = settings.llm_timeout
