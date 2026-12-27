"""Config-level tests for the built-in intent sentence/response YAML files.

Validates the intent-name cleanup against OHF-Voice/intents (main) and
Core 2026.12.3:

- Renamed/merged/removed intent names must no longer appear anywhere.
- Every declared intent name must be either a real upstream/Core intent or a
  documented ai_hub custom intent.

Pure Python + PyYAML — no Home Assistant imports required.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

CONFIG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "ai_hub" / "intents" / "config"
SENTENCES_DIR = CONFIG_DIR / "sentences"
RESPONSES_DIR = CONFIG_DIR / "responses"

# All intents registered by Core 2026.12.3 (intent + domain integrations).
# HassOpenCover/HassCloseCover/HassToggle/HassStopMoving/HassShoppingListLastItems/
# HassHumidifierSetpoint/HassHumidifierMode are registered without official
# sentences; listed for completeness of the allowed namespace.
CORE_INTENTS = {
    # intent integration (+ timers)
    "HassTurnOn",
    "HassTurnOff",
    "HassToggle",
    "HassGetState",
    "HassNevermind",
    "HassSetPosition",
    "HassStopMoving",
    "HassStartTimer",
    "HassCancelTimer",
    "HassCancelAllTimers",
    "HassIncreaseTimer",
    "HassDecreaseTimer",
    "HassPauseTimer",
    "HassUnpauseTimer",
    "HassTimerStatus",
    "HassGetCurrentDate",
    "HassGetCurrentTime",
    "HassRespond",
    "HassClimateGetTemperature",
    # assist_satellite
    "HassBroadcast",
    # climate
    "HassClimateSetTemperature",
    "HassClimateSetFanMode",
    # cover (deprecated upstream, no sentences — allowed namespace only)
    "HassOpenCover",
    "HassCloseCover",
    # fan
    "HassFanSetSpeed",
    # humidifier (no sentences)
    "HassHumidifierSetpoint",
    "HassHumidifierMode",
    # lawn_mower
    "HassLawnMowerStartMowing",
    "HassLawnMowerDock",
    # light
    "HassLightSet",
    # media_player
    "HassMediaPause",
    "HassMediaUnpause",
    "HassMediaNext",
    "HassMediaPrevious",
    "HassMediaPlayerMute",
    "HassMediaPlayerUnmute",
    "HassSetVolume",
    "HassSetVolumeRelative",
    "HassMediaSearchAndPlay",
    # shopping_list
    "HassShoppingListAddItem",
    "HassShoppingListCompleteItem",
    "HassShoppingListLastItems",
    # todo
    "HassListAddItem",
    "HassListCompleteItem",
    "HassListRemoveItem",
    # vacuum
    "HassVacuumStart",
    "HassVacuumReturnToBase",
    "HassVacuumCleanArea",
    # weather
    "HassGetWeather",
}

# ai_hub custom intents that are intentionally not upstream names.
AI_HUB_CUSTOM_INTENTS = {
    "CameraAnalyzeIntent",
    "AIAssistantIntent",
}

ALLOWED_INTENTS = CORE_INTENTS | AI_HUB_CUSTOM_INTENTS

# Names removed/renamed in the 2026.12 cleanup (audit vs OHF-Voice/intents +
# Core 2026.12.3). None of these exist upstream nor in Core.
REMOVED_INTENTS = {
    "HassCoverSetPosition",  # -> HassSetPosition
    "HassCoverGetState",  # -> HassGetState
    "HassClimateSetMode",  # no Core intent layer; sentences go to the LLM layer
    "HassClimateSetSwingMode",  # ditto
    "HassClimateSetHumidity",  # ditto
    "HassLightSetTemperature",  # merged into HassLightSet
    "HassMediaMute",  # -> HassMediaPlayerMute
    "HassMediaUnmute",  # -> HassMediaPlayerUnmute
    "HassValveOpen",  # -> HassTurnOn
    "HassValveClose",  # -> HassTurnOff
    "HassVacuumSetMode",  # no Core intent
    "HassActivateScene",  # merged into HassTurnOn
    "HassNotifyIntent",  # dead config, never existed in Core
    "MassPlayMediaAssist",  # -> HassMediaSearchAndPlay
}


def _iter_yaml_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.yaml"))


def _load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def _declared_intent_names(data: dict) -> set[str]:
    intents = data.get("intents")
    if not isinstance(intents, dict):
        return set()
    return {name for name in intents if isinstance(name, str)}


def test_sentences_directory_exists():
    assert SENTENCES_DIR.is_dir()
    assert list(SENTENCES_DIR.glob("*.yaml")), "sentence YAML files missing"


def test_no_removed_intent_names_in_sentences():
    offenders: dict[str, set[str]] = {}
    for path in _iter_yaml_files(SENTENCES_DIR):
        declared = _declared_intent_names(_load_yaml(path))
        bad = declared & REMOVED_INTENTS
        if bad:
            offenders[path.name] = bad
    assert not offenders, f"removed intent names still declared: {offenders}"


def test_no_removed_intent_names_in_responses():
    offenders: dict[str, set[str]] = {}
    for path in _iter_yaml_files(RESPONSES_DIR):
        data = _load_yaml(path)
        responses = data.get("responses")
        intents = responses.get("intents") if isinstance(responses, dict) else None
        if not isinstance(intents, dict):
            continue
        bad = {name for name in intents if name in REMOVED_INTENTS}
        if bad:
            offenders[path.name] = bad
    assert not offenders, f"removed intent names still in responses: {offenders}"


def test_all_declared_intent_names_are_known():
    unknown: dict[str, set[str]] = {}
    for path in _iter_yaml_files(SENTENCES_DIR):
        declared = _declared_intent_names(_load_yaml(path))
        bad = declared - ALLOWED_INTENTS
        if bad:
            unknown[path.name] = bad
    assert not unknown, f"intent names not in Core/OHF-Voice nor documented custom set: {unknown}"


def test_response_keys_match_known_intents():
    unknown: dict[str, set[str]] = {}
    for path in _iter_yaml_files(RESPONSES_DIR):
        data = _load_yaml(path)
        responses = data.get("responses")
        intents = responses.get("intents") if isinstance(responses, dict) else None
        if not isinstance(intents, dict):
            continue
        bad = {name for name in intents if isinstance(name, str) and name not in ALLOWED_INTENTS}
        if bad:
            unknown[path.name] = bad
    assert not unknown, f"response keys not in Core/OHF-Voice nor documented custom set: {unknown}"


def test_local_intent_files_declare_sentences():
    """Files contributing local interception config must carry sentences."""
    empty: list[str] = []
    for path in _iter_yaml_files(SENTENCES_DIR):
        data = _load_yaml(path)
        if "local_intents" not in data:
            continue
        declared = _declared_intent_names(data)
        has_sentences = False
        intents = data.get("intents", {})
        for intent_config in intents.values():
            if isinstance(intent_config, dict):
                for block in intent_config.get("data", []):
                    if isinstance(block, dict) and block.get("sentences"):
                        has_sentences = True
        if not declared or not has_sentences:
            empty.append(path.name)
    assert not empty, f"local_intents files without usable sentences: {empty}"


def test_renamed_intents_are_present():
    """Spot-check that renames landed on the expected canonical names."""
    expected = {
        "cover_HassSetPosition.yaml": "HassSetPosition",
        "cover_HassGetState.yaml": "HassGetState",
        "media_player_HassMediaPlayerMute.yaml": "HassMediaPlayerMute",
        "media_player_HassMediaPlayerUnmute.yaml": "HassMediaPlayerUnmute",
        "media_player_HassMediaSearchAndPlay.yaml": "HassMediaSearchAndPlay",
        "valve_HassTurnOn.yaml": "HassTurnOn",
        "valve_HassTurnOff.yaml": "HassTurnOff",
    }
    for filename, intent_name in expected.items():
        data = _load_yaml(SENTENCES_DIR / filename)
        assert intent_name in _declared_intent_names(data), f"{filename} missing {intent_name}"


def test_light_set_includes_color_temperature():
    """HassLightSetTemperature sentences were merged into HassLightSet."""
    data = _load_yaml(SENTENCES_DIR / "light_HassLightSet.yaml")
    sentences: list[str] = []
    for block in data["intents"]["HassLightSet"]["data"]:
        sentences.extend(block.get("sentences", []))
    assert any("色温" in sentence for sentence in sentences)


def test_turn_on_includes_scene_sentences():
    """HassActivateScene sentences were merged into HassTurnOn."""
    data = _load_yaml(SENTENCES_DIR / "homeassistant_HassTurnOn.yaml")
    sentences: list[str] = []
    for block in data["intents"]["HassTurnOn"]["data"]:
        sentences.extend(block.get("sentences", []))
    assert any("场景" in sentence for sentence in sentences)
