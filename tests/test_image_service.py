"""Tests for services_lib/image.py camera loading paths.

Requires Home Assistant (skipped automatically when it is not installed);
runs in CI where homeassistant is pinned. The failure-path cases are the
regression test for the invalid `camera.CameraEntityImageError` symbol
(which never existed in HA Core) that used to mask the original error.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("homeassistant")

from homeassistant.core import HomeAssistantError  # noqa: E402
from homeassistant.exceptions import ServiceValidationError  # noqa: E402

from custom_components.ai_hub.services_lib import image as image_module  # noqa: E402
from custom_components.ai_hub.services_lib.image import load_image_from_camera  # noqa: E402


def _make_hass(with_entity: bool = True):
    states = SimpleNamespace(
        get=lambda entity_id: object() if with_entity else None,
    )
    return SimpleNamespace(states=states)


@pytest.mark.asyncio
async def test_rejects_non_camera_entity_id():
    with pytest.raises(ServiceValidationError) as excinfo:
        await load_image_from_camera(_make_hass(), "light.not_a_camera")
    assert excinfo.value.translation_key == "image_invalid_camera_entity"


@pytest.mark.asyncio
async def test_rejects_unknown_camera_entity():
    with pytest.raises(ServiceValidationError) as excinfo:
        await load_image_from_camera(_make_hass(with_entity=False), "camera.missing")
    assert excinfo.value.translation_key == "image_camera_not_found"


@pytest.mark.asyncio
async def test_camera_error_is_wrapped_not_masked(monkeypatch):
    """HA errors must surface as ServiceValidationError, not AttributeError.

    Regression test: the except clause used to reference
    `camera.CameraEntityImageError`, a symbol that does not exist anywhere in
    HA Core, so exception matching itself raised AttributeError and hid the
    real failure.
    """

    async def _fail(hass, entity_id, timeout=10):
        raise HomeAssistantError("Unable to get image")

    monkeypatch.setattr(image_module.camera, "async_get_image", _fail)
    with pytest.raises(ServiceValidationError) as excinfo:
        await load_image_from_camera(_make_hass(), "camera.front_door")
    assert excinfo.value.translation_key == "image_camera_fetch_failed"


@pytest.mark.asyncio
async def test_camera_timeout_is_wrapped(monkeypatch):
    async def _timeout(hass, entity_id, timeout=10):
        raise TimeoutError("camera timed out")

    monkeypatch.setattr(image_module.camera, "async_get_image", _timeout)
    with pytest.raises(ServiceValidationError) as excinfo:
        await load_image_from_camera(_make_hass(), "camera.front_door")
    assert excinfo.value.translation_key == "image_camera_fetch_failed"


@pytest.mark.asyncio
async def test_success_returns_image_content(monkeypatch):
    class _Image:
        content = b"jpeg-bytes"

    async def _ok(hass, entity_id, timeout=10):
        return _Image()

    monkeypatch.setattr(image_module.camera, "async_get_image", _ok)
    result = await load_image_from_camera(_make_hass(), "camera.front_door")
    assert result == b"jpeg-bytes"


@pytest.mark.asyncio
async def test_empty_image_content_is_rejected(monkeypatch):
    class _Image:
        content = None

    async def _empty(hass, entity_id, timeout=10):
        return _Image()

    monkeypatch.setattr(image_module.camera, "async_get_image", _empty)
    with pytest.raises(ServiceValidationError) as excinfo:
        await load_image_from_camera(_make_hass(), "camera.front_door")
    assert excinfo.value.translation_key == "image_camera_unavailable"


class TestExtractGeneratedImagePayload:
    """Both SiliconFlow (images) and OpenAI-compatible (data) response shapes."""

    def test_siliconflow_images_with_url(self):
        from custom_components.ai_hub.services_lib.image_utils import (
            extract_generated_image_payload,
        )

        payload = extract_generated_image_payload(
            {"images": [{"url": "https://cdn.example.com/img.jpg"}], "seed": 1}
        )
        assert payload == {"url": "https://cdn.example.com/img.jpg"}

    def test_openai_data_with_url(self):
        from custom_components.ai_hub.services_lib.image_utils import (
            extract_generated_image_payload,
        )

        payload = extract_generated_image_payload(
            {"data": [{"url": "https://cdn.example.com/img.jpg"}]}
        )
        assert payload == {"url": "https://cdn.example.com/img.jpg"}

    def test_openai_data_with_b64(self):
        from custom_components.ai_hub.services_lib.image_utils import (
            extract_generated_image_payload,
        )

        payload = extract_generated_image_payload({"data": [{"b64_json": "abcd"}]})
        assert payload == {"image_base64": "abcd"}

    def test_missing_payload_raises(self):
        from homeassistant.exceptions import HomeAssistantError

        from custom_components.ai_hub.services_lib.image_utils import (
            extract_generated_image_payload,
        )

        with pytest.raises(HomeAssistantError):
            extract_generated_image_payload({"timings": {"inference": 0.1}})
