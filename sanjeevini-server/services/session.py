"""Redis-backed session management for multi-turn conversations."""
from __future__ import annotations

import json
from collections import deque
from typing import Dict, List, Optional

import redis.asyncio as aioredis

from config import logger, settings

_redis_client: Optional[aioredis.Redis] = None


def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


def _session_key(session_id: str) -> str:
    return f"sanjeevini:session:{session_id}"


async def get_session_context(session_id: str) -> List[Dict[str, str]]:
    """Retrieve message history for a session (up to context limit)."""
    try:
        r = get_redis()
        raw = await r.get(_session_key(session_id))
        if not raw:
            return []
        history: List[Dict[str, str]] = json.loads(raw)
        limit = settings.session_context_limit
        return history[-limit:] if len(history) > limit else history
    except Exception as exc:
        logger.warning("Session read failed", extra={"session_id": session_id, "error": str(exc)})
        return []


async def append_to_session(session_id: str, user_text: str, assistant_text: str) -> None:
    """Append a turn to the session history."""
    try:
        r = get_redis()
        key = _session_key(session_id)
        raw = await r.get(key)
        history: List[Dict[str, str]] = json.loads(raw) if raw else []
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": assistant_text})
        if len(history) > settings.session_max_history * 2:
            history = history[-(settings.session_max_history * 2):]
        await r.setex(key, settings.session_ttl_seconds, json.dumps(history))
    except Exception as exc:
        logger.warning("Session write failed", extra={"session_id": session_id, "error": str(exc)})


async def clear_session(session_id: str) -> None:
    try:
        r = get_redis()
        await r.delete(_session_key(session_id))
    except Exception as exc:
        logger.warning("Session delete failed", extra={"session_id": session_id, "error": str(exc)})
