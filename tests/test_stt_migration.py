"""Tests for the 2.3 -> 2.4 STT model migration.

Ensures only STT subentries pointing at models that are no longer selectable
are moved to the new default, and that manual choices among still-supported
models are preserved.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.ai_hub import async_migrate_entry
from custom_components.ai_hub.consts import (
    CONF_STT_MODEL,
    SILICONFLOW_STT_MODELS,
    STT_DEFAULT_MODEL,
    SUBENTRY_STT,
    SUBENTRY_TTS,
)

REMOVED_MODEL = "FunAudioLLM/SenseVoiceSmall"


class _FakeConfigEntries:
    def __init__(self) -> None:
        self.entry_updates: list[dict] = []
        self.subentry_updates: list[tuple[str, dict]] = []

    def async_update_entry(self, entry, **kwargs):
        for key, value in kwargs.items():
            object.__setattr__(entry, key, value)
        self.entry_updates.append(kwargs)
        return True

    def async_update_subentry(self, entry, subentry, **kwargs):
        # Real signature takes the ConfigSubentry object (not its id).
        self.subentry_updates.append((subentry.subentry_id, kwargs))
        return True


def _entry(subentries, minor_version: int = 3):
    return SimpleNamespace(
        version=2,
        minor_version=minor_version,
        subentries={s.subentry_id: s for s in subentries},
    )


def _stt(subentry_id: str, model: str | None, title: str = "custom title"):
    data = {"recommended": False}
    if model is not None:
        data[CONF_STT_MODEL] = model
    return SimpleNamespace(
        subentry_id=subentry_id,
        subentry_type=SUBENTRY_STT,
        title=title,
        data=data,
    )


@pytest.mark.asyncio
async def test_removed_model_is_migrated_to_default():
    hass = SimpleNamespace(config_entries=_FakeConfigEntries())
    subentry = _stt("s1", REMOVED_MODEL)
    entry = _entry([subentry])

    assert await async_migrate_entry(hass, entry) is True

    assert len(hass.config_entries.subentry_updates) == 1
    sid, kwargs = hass.config_entries.subentry_updates[0]
    assert sid == "s1"
    assert kwargs["data"][CONF_STT_MODEL] == STT_DEFAULT_MODEL
    # custom title must be preserved
    assert kwargs["title"] == "custom title"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", SILICONFLOW_STT_MODELS)
async def test_supported_manual_model_is_preserved(model):
    """A manual choice among still-selectable models must NOT be overwritten."""
    hass = SimpleNamespace(config_entries=_FakeConfigEntries())
    subentry = _stt("s1", model)
    entry = _entry([subentry])

    await async_migrate_entry(hass, entry)

    assert hass.config_entries.subentry_updates == []


@pytest.mark.asyncio
async def test_non_stt_subentry_untouched():
    hass = SimpleNamespace(config_entries=_FakeConfigEntries())
    tts = SimpleNamespace(
        subentry_id="t1",
        subentry_type=SUBENTRY_TTS,
        title="AI Hub",
        data={"recommended": True},
    )
    entry = _entry([tts])

    await async_migrate_entry(hass, entry)

    assert hass.config_entries.subentry_updates == []


@pytest.mark.asyncio
async def test_minor_version_bumped_to_4():
    hass = SimpleNamespace(config_entries=_FakeConfigEntries())
    entry = _entry([])

    await async_migrate_entry(hass, entry)

    assert entry.minor_version == 4
