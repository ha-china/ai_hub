"""Tests for migration and diagnostics fixes from the 2026.12.3 audit.

Covers:
- A3: `async_update_subentry` must receive the ConfigSubentry object (the
  real HA API rejects a bare subentry_id string with AttributeError).
- A4/A5: diagnostics `_get_system_info` must not reference non-existent
  `hass.config.version` / `hass.config.units.name` attributes.

The migration tests follow the stub conventions of tests/test_stt_migration.py.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.ai_hub import async_migrate_entry
from custom_components.ai_hub.consts import (
    SUBENTRY_AI_TASK,
    SUBENTRY_CONVERSATION,
)
from custom_components.ai_hub.diagnostics import _get_system_info

HA_STUB = pytest.importorskip  # placeholder to keep pytest from linting; see below


class _StrictConfigEntries:
    """Fake that mimics the real async_update_subentry contract.

    HA Core reads `subentry.subentry_id` on the second argument, so passing a
    bare id string raises AttributeError — exactly the bug fixed here.
    """

    def __init__(self) -> None:
        self.subentry_updates: list[tuple[str, dict]] = []

    def async_update_entry(self, entry, **kwargs):
        return True

    def async_update_subentry(self, entry, subentry, **kwargs):
        if not hasattr(subentry, "subentry_id"):
            raise TypeError(
                "async_update_subentry requires a ConfigSubentry object, got "
                f"{type(subentry).__name__}"
            )
        self.subentry_updates.append((subentry.subentry_id, kwargs))
        return True


def _subentry(subentry_id: str, subentry_type: str, title: str, data: dict):
    return SimpleNamespace(
        subentry_id=subentry_id,
        subentry_type=subentry_type,
        title=title,
        data=data,
    )


class TestUpdateSubentryTakesObject:
    """A3 regression: migration branches pass the subentry object."""

    @pytest.mark.asyncio
    async def test_legacy_conversation_title_migration(self):
        hass = SimpleNamespace(config_entries=_StrictConfigEntries())
        subentry = _subentry("c1", SUBENTRY_CONVERSATION, "对话助手", {"recommended": True})
        entry = SimpleNamespace(
            version=2,
            minor_version=1,
            subentries={"c1": subentry},
        )

        assert await async_migrate_entry(hass, entry) is True
        assert len(hass.config_entries.subentry_updates) == 1
        sid, kwargs = hass.config_entries.subentry_updates[0]
        assert sid == "c1"
        assert "title" in kwargs

    @pytest.mark.asyncio
    async def test_legacy_ai_task_title_migration(self):
        hass = SimpleNamespace(config_entries=_StrictConfigEntries())
        subentry = _subentry("a1", SUBENTRY_AI_TASK, "AI任务", {"recommended": True})
        entry = SimpleNamespace(
            version=2,
            minor_version=1,
            subentries={"a1": subentry},
        )

        assert await async_migrate_entry(hass, entry) is True
        updated = dict(hass.config_entries.subentry_updates)
        assert "a1" in updated

    @pytest.mark.asyncio
    async def test_up_to_date_entry_skips_title_migration(self):
        hass = SimpleNamespace(config_entries=_StrictConfigEntries())
        subentry = _subentry("c1", SUBENTRY_CONVERSATION, "AI 对话", {"recommended": True})
        entry = SimpleNamespace(
            version=2,
            minor_version=4,
            subentries={"c1": subentry},
        )

        assert await async_migrate_entry(hass, entry) is True
        assert hass.config_entries.subentry_updates == []


class TestSystemInfoDiagnostics:
    """A4/A5 regression: no ghost attributes on hass.config."""

    def test_version_comes_from_const(self):
        from custom_components.ai_hub import diagnostics as diag_module

        hass = SimpleNamespace(
            config=SimpleNamespace(
                time_zone="Asia/Shanghai",
                language="zh-CN",
                units=SimpleNamespace(temperature_unit="°C"),
            )
        )
        info = _get_system_info(hass)
        assert info["home_assistant_version"] == diag_module.__version__
        assert info["temperature_unit"] == "°C"

    def test_units_object_is_read_not_named(self):
        """`hass.config.units.name` never existed — only real fields are used."""
        units = SimpleNamespace(temperature_unit="°C")
        hass = SimpleNamespace(
            config=SimpleNamespace(
                time_zone="UTC",
                language="en",
                units=units,
            )
        )
        info = _get_system_info(hass)
        assert "units" not in info
        assert info["temperature_unit"] == "°C"

    def test_missing_units_falls_back_to_unknown(self):
        hass = SimpleNamespace(
            config=SimpleNamespace(
                time_zone="UTC",
                language="en",
                units=None,
            )
        )
        info = _get_system_info(hass)
        assert info["temperature_unit"] == "unknown"
