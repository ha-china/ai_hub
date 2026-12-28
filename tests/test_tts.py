"""Tests for the AI Hub TTS entity streaming path.

Covers the contract between the entity and Home Assistant's TTS manager:
streaming chunks must use the same cache/retry/error path as
async_get_tts_audio, and a failed synthesis must propagate instead of
yielding an empty stream that makes ffmpeg fail with a misleading
"Failed to find two consecutive MPEG audio frames" error.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("homeassistant")

from homeassistant.components.tts import TTSAudioRequest
from homeassistant.exceptions import HomeAssistantError

from custom_components.ai_hub.tts import AIHubTTSEntity


def _make_entity() -> AIHubTTSEntity:
    """Create a TTS entity with the minimum subentry data it reads."""
    entry = MagicMock()
    entry.runtime_data = "test-key"
    subentry = MagicMock()
    subentry.subentry_id = "tts-1"
    subentry.title = "Test TTS"
    subentry.data = {
        "voice": "zh-CN-XiaoxiaoNeural",
        "language": "zh-CN",
    }
    return AIHubTTSEntity(entry, subentry)


async def _chunks(*parts: str):
    for part in parts:
        yield part


@pytest.mark.asyncio
async def test_streaming_uses_process_tts_audio_for_cache_and_retry():
    """Streaming synthesis goes through _process_tts_audio (cache + retry)."""
    entity = _make_entity()
    entity.hass = MagicMock()
    entity._process_tts_audio = AsyncMock(return_value=b"mp3-bytes")

    request = TTSAudioRequest(
        language="zh-CN",
        options={"voice": "zh-CN-XiaoxiaoNeural"},
        message_gen=_chunks("晚上10点16分"),
    )

    response = await entity.async_stream_tts_audio(request)
    chunks = [chunk async for chunk in response.data_gen]

    assert response.extension == "mp3"
    assert chunks == [b"mp3-bytes"]
    entity._process_tts_audio.assert_awaited_once_with(
        "晚上10点16分", "zh-CN", {"voice": "zh-CN-XiaoxiaoNeural"}
    )


@pytest.mark.asyncio
async def test_streaming_failure_propagates_instead_of_empty_stream():
    """A synthesis failure raises rather than yielding zero bytes."""
    entity = _make_entity()
    entity.hass = MagicMock()
    entity._process_tts_audio = AsyncMock(
        side_effect=HomeAssistantError("connection timeout")
    )

    request = TTSAudioRequest(
        language="zh-CN",
        options={},
        message_gen=_chunks("晚上10点16分"),
    )
    response = await entity.async_stream_tts_audio(request)

    with pytest.raises(HomeAssistantError):
        [chunk async for chunk in response.data_gen]


@pytest.mark.asyncio
async def test_streaming_flushes_completed_sentence_before_input_ends():
    """Token-by-token input flushes at a sentence boundary early.

    Regression: the minimum chunk length used to be 2**chunk_count * 10,
    which grew with every token and buffered the whole reply until the
    input stream ended.
    """
    entity = _make_entity()
    entity.hass = MagicMock()
    entity._process_tts_audio = AsyncMock(return_value=b"audio")

    input_finished = False

    async def token_stream():
        nonlocal input_finished
        for char in "现在已经是晚上十点十六分了。接下来播报天气。":
            yield char
        input_finished = True

    request = TTSAudioRequest(
        language="zh-CN",
        options={},
        message_gen=token_stream(),
    )
    response = await entity.async_stream_tts_audio(request)
    data_gen = response.data_gen

    first = await anext(data_gen)
    assert first == b"audio"
    assert not input_finished

    rest = [chunk async for chunk in data_gen]
    assert rest == [b"audio"]
    assert input_finished
    assert entity._process_tts_audio.await_count == 2
