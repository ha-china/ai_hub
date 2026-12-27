"""Tests for the TTS cache (utils/tts_cache.py).

Covers the contract used by tts.py: get/put round trip, prosody-aware cache
keys, TTL expiry, LRU eviction and oversized-audio skipping. Pure Python —
no Home Assistant imports required.
"""

from __future__ import annotations

import time

from custom_components.ai_hub.utils.tts_cache import TTSCache


class TestGetPutRoundTrip:
    """Basic get/put behaviour."""

    def test_put_then_get_returns_same_audio(self):
        cache = TTSCache(max_size=10, ttl_seconds=60)
        assert cache.put("你好", "zh-CN-XiaoxiaoNeural", b"audio-1") is True
        assert cache.get("你好", "zh-CN-XiaoxiaoNeural") == b"audio-1"

    def test_get_unknown_text_returns_none(self):
        cache = TTSCache()
        assert cache.get("不存在", "zh-CN-XiaoxiaoNeural") is None

    def test_different_text_does_not_collide(self):
        cache = TTSCache()
        cache.put("第一句", "voice-a", b"audio-1")
        cache.put("第二句", "voice-a", b"audio-2")
        assert cache.get("第一句", "voice-a") == b"audio-1"
        assert cache.get("第二句", "voice-a") == b"audio-2"

    def test_different_voice_does_not_collide(self):
        cache = TTSCache()
        cache.put("同一段话", "voice-a", b"audio-a")
        cache.put("同一段话", "voice-b", b"audio-b")
        assert cache.get("同一段话", "voice-a") == b"audio-a"
        assert cache.get("同一段话", "voice-b") == b"audio-b"

    def test_stats_track_hits_and_misses(self):
        cache = TTSCache()
        cache.put("文本", "voice", b"data")
        cache.get("文本", "voice")
        cache.get("未命中", "voice")
        stats = cache.get_stats()
        assert stats.hits == 1
        assert stats.misses == 1


class TestProsodyAwareKeys:
    """Pitch/rate/volume must be part of the cache key.

    Regression test: tts.py used to build its own md5 key that included
    prosody, while TTSCache.get/put only keyed on (text, voice) — a contract
    mismatch that crashed synthesis and could serve wrong-prosody audio.
    """

    def test_same_text_different_pitch_is_not_served(self):
        cache = TTSCache()
        cache.put("同句", "voice", b"default-pitch", pitch="+0Hz")
        assert cache.get("同句", "voice", pitch="+5Hz") is None
        assert cache.get("同句", "voice", pitch="+0Hz") == b"default-pitch"

    def test_same_text_different_rate_is_not_served(self):
        cache = TTSCache()
        cache.put("同句", "voice", b"normal-rate", rate="+0%")
        assert cache.get("同句", "voice", rate="-20%") is None

    def test_same_text_different_volume_is_not_served(self):
        cache = TTSCache()
        cache.put("同句", "voice", b"loud", volume="+50%")
        assert cache.get("同句", "voice", volume="-50%") is None

    def test_full_prosody_round_trip(self):
        cache = TTSCache()
        prosody = ("+2Hz", "+10%", "-5%")
        cache.put("句子", "voice", b"audio", *prosody)
        assert cache.get("句子", "voice", *prosody) == b"audio"

    def test_none_and_default_prosody_do_not_collide(self):
        cache = TTSCache()
        cache.put("句子", "voice", b"no-prosody")
        # A stored entry without prosody is not returned when prosody given.
        assert cache.get("句子", "voice", pitch="+0Hz") is None
        # And vice versa.
        cache.put("句子2", "voice", b"with-prosody", pitch="+0Hz")
        assert cache.get("句子2", "voice") is None


class TestTtlExpiry:
    """Expired entries are dropped on access."""

    def test_expired_entry_returns_none(self):
        cache = TTSCache(ttl_seconds=0.05)
        cache.put("快过期", "voice", b"data")
        time.sleep(0.08)
        assert cache.get("快过期", "voice") is None

    def test_fresh_entry_still_hits(self):
        cache = TTSCache(ttl_seconds=60)
        cache.put("未过期", "voice", b"data")
        time.sleep(0.01)
        assert cache.get("未过期", "voice") == b"data"


class TestLruEviction:
    """Oldest entries are evicted when at capacity."""

    def test_capacity_is_respected(self):
        cache = TTSCache(max_size=2, ttl_seconds=60)
        cache.put("一", "voice", b"1")
        cache.put("二", "voice", b"2")
        cache.put("三", "voice", b"3")
        stats = cache.get_stats()
        assert stats.current_size == 2
        # The oldest entry ("一") was evicted.
        assert cache.get("一", "voice") is None
        assert cache.get("二", "voice") == b"2"
        assert cache.get("三", "voice") == b"3"

    def test_accessed_entries_survive_eviction(self):
        cache = TTSCache(max_size=2, ttl_seconds=60)
        cache.put("一", "voice", b"1")
        cache.put("二", "voice", b"2")
        # Touch "一" so it becomes most-recently-used.
        cache.get("一", "voice")
        cache.put("三", "voice", b"3")
        # "二" is now the LRU victim.
        assert cache.get("二", "voice") is None
        assert cache.get("一", "voice") == b"1"


class TestOversizedAudio:
    """Audio above max_audio_size is skipped, not stored."""

    def test_oversized_audio_is_rejected(self):
        cache = TTSCache(max_size=10, ttl_seconds=60, max_audio_size=8)
        assert cache.put("大音频", "voice", b"x" * 9) is False
        assert cache.get("大音频", "voice") is None

    def test_audio_at_limit_is_stored(self):
        cache = TTSCache(max_size=10, ttl_seconds=60, max_audio_size=8)
        assert cache.put("边界", "voice", b"x" * 8) is True
        assert cache.get("边界", "voice") == b"x" * 8
