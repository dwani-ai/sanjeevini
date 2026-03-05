"""Unit tests for MedASR service client."""
from __future__ import annotations

import io
import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock, patch

from services.medasr import transcribe_bytes, MedASRResult


@pytest.mark.asyncio
async def test_transcribe_bytes_success(mock_medasr_response):
    """MedASR returns a valid transcript."""
    mock_resp = MagicMock()
    mock_resp.json.return_value = mock_medasr_response
    mock_resp.raise_for_status = MagicMock()

    with patch("services.medasr.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        result = await transcribe_bytes(b"fake_audio", language="kannada")

    assert isinstance(result, MedASRResult)
    assert result.text == mock_medasr_response["text"]
    assert result.language == "kannada"
    assert result.duration == 12.5


@pytest.mark.asyncio
async def test_transcribe_bytes_timeout():
    """MedASR timeout raises HTTP 504."""
    from fastapi import HTTPException

    with patch("services.medasr.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(side_effect=httpx.TimeoutException("timed out"))
        mock_client_cls.return_value = mock_client

        with pytest.raises(HTTPException) as exc_info:
            await transcribe_bytes(b"fake_audio", language="kannada")
        assert exc_info.value.status_code == 504
