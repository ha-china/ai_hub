"""Tests for the AI Hub config flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("voluptuous")

from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from custom_components.ai_hub.config_flow import (
    AIHubConfigFlow,
    AIHubSubentryFlowHandler,
    STEP_USER_DATA_SCHEMA,
    validate_input,
)
from custom_components.ai_hub.config_flow_validation import normalize_subentry_input
from custom_components.ai_hub import _build_initial_subentries
from custom_components.ai_hub.consts import (
    CONF_CHAT_URL,
    CONF_CUSTOM_API_KEY,
    CONF_LLM_PROVIDER,
    CONF_CHAT_MODEL,
    CONF_PROMPT,
    CONF_RECOMMENDED,
    CONF_TEMPERATURE,
    RECOMMENDED_CONVERSATION_OPTIONS,
)


@pytest.fixture
def mock_hass():
    """Create a mock Home Assistant instance."""
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])
    return hass


@pytest.fixture
def flow(mock_hass):
    """Create a config flow instance."""
    flow = AIHubConfigFlow()
    flow.hass = mock_hass
    return flow


class TestValidateInput:
    """Tests for validate_input function."""

    @pytest.mark.asyncio
    async def test_valid_api_key(self, mock_hass):
        """Test validation with valid API key."""
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_post.return_value.__aenter__.return_value = mock_response

            data = {CONF_API_KEY: "valid_key"}
            await validate_input(mock_hass, data)
            # Should not raise exception

    @pytest.mark.asyncio
    async def test_invalid_api_key(self, mock_hass):
        """Test validation with invalid API key."""
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 401
            mock_post.return_value.__aenter__.return_value = mock_response

            data = {CONF_API_KEY: "invalid_key"}
            with pytest.raises(ValueError, match="invalid_auth"):
                await validate_input(mock_hass, data)

    @pytest.mark.asyncio
    async def test_connection_error(self, mock_hass):
        """Test validation with connection error."""
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_post.side_effect = Exception("Connection error")

            data = {CONF_API_KEY: "test_key"}
            with pytest.raises(Exception, match="Connection error"):
                await validate_input(mock_hass, data)

    @pytest.mark.asyncio
    async def test_empty_api_key_skips_validation(self, mock_hass):
        """Test validation skips network call when API key is empty."""
        with patch("aiohttp.ClientSession.post") as mock_post:
            await validate_input(mock_hass, {CONF_API_KEY: ""})

            mock_post.assert_not_called()


class TestAIHubConfigFlow:
    """Tests for AIHubConfigFlow."""

    @pytest.mark.asyncio
    async def test_form_show(self, flow):
        """Test the initial form is shown."""
        result = await flow.async_step_user(None)

        assert result["type"] == "form"
        assert result["step_id"] == "user"
        assert result["data_schema"] == STEP_USER_DATA_SCHEMA

    @pytest.mark.asyncio
    async def test_form_success(self, flow):
        """Test successful form submission."""
        with patch("custom_components.ai_hub.config_flow.validate_input"):
            result = await flow.async_step_user({CONF_API_KEY: "test_api_key"})

        assert result["type"] == "create_entry"
        assert result["data"] == {CONF_API_KEY: "test_api_key"}

    @pytest.mark.asyncio
    async def test_form_success_without_api_key(self, flow):
        """Test setup can complete without a main API key."""
        with patch("custom_components.ai_hub.config_flow.validate_input") as mock_validate:
            result = await flow.async_step_user({CONF_API_KEY: "   "})

        assert result["type"] == "create_entry"
        mock_validate.assert_called_once()
        # The key is stripped before validation and persistence
        assert result["data"] == {CONF_API_KEY: ""}

    @pytest.mark.asyncio
    async def test_form_invalid_auth(self, flow):
        """Test form submission with invalid auth."""
        with patch("custom_components.ai_hub.config_flow.validate_input") as mock_validate:
            # validate_input signals invalid auth via ValueError("invalid_auth")
            mock_validate.side_effect = ValueError("invalid_auth")

            result = await flow.async_step_user({CONF_API_KEY: "invalid_key"})

        assert result["type"] == "form"
        assert result["errors"] == {"base": "invalid_auth"}

    @pytest.mark.asyncio
    async def test_form_cannot_connect(self, flow):
        """Test form submission with connection error."""
        with patch("custom_components.ai_hub.config_flow.validate_input") as mock_validate:
            import aiohttp
            mock_validate.side_effect = aiohttp.ClientError("Cannot connect")

            result = await flow.async_step_user({CONF_API_KEY: "test_key"})

        assert result["type"] == "form"
        assert result["errors"] == {"base": "cannot_connect"}

    @pytest.mark.asyncio
    async def test_form_cannot_connect_with_detail(self, flow):
        """Connection errors carry a detail suffix; the base reason survives."""
        with patch("custom_components.ai_hub.config_flow.validate_input") as mock_validate:
            mock_validate.side_effect = ValueError("cannot_connect:connection refused")

            result = await flow.async_step_user({CONF_API_KEY: "test_key"})

        assert result["type"] == "form"
        assert result["errors"] == {"base": "cannot_connect"}

    def test_get_supported_subentry_types(self, flow):
        """Test getting supported subentry types."""
        subentry_types = AIHubConfigFlow.async_get_supported_subentry_types(None)

        assert "conversation" in subentry_types
        assert "ai_task_data" in subentry_types
        assert "tts" in subentry_types
        assert "stt" in subentry_types
        assert "translation" in subentry_types

        assert subentry_types["conversation"] == AIHubSubentryFlowHandler
        assert subentry_types["translation"] == AIHubSubentryFlowHandler


class TestAIHubSubentryFlowHandler:
    """Tests for AIHubSubentryFlowHandler."""

    @pytest.fixture
    def subentry_flow(self, mock_hass):
        """Create a subentry flow instance."""
        config_entry = MagicMock(spec=config_entries.ConfigEntry)
        config_entry.subentries = {}
        subentry = {"data": {}}

        flow = AIHubSubentryFlowHandler()
        flow.hass = mock_hass
        flow.__dict__["_entry"] = config_entry
        flow.__dict__["handler"] = (config_entry, "conversation", None)
        flow.__dict__["_reconfigure_subentry"] = subentry
        flow.__dict__["context"] = {"source": "user"}
        return flow

    @pytest.mark.asyncio
    async def test_init_form_show(self, subentry_flow):
        """Test the initial form is shown."""
        with patch.object(AIHubSubentryFlowHandler, "_is_new", new_callable=PropertyMock, return_value=True):
            with patch.object(AIHubSubentryFlowHandler, "_subentry_type", new_callable=PropertyMock, return_value="conversation"):
                result = await subentry_flow.async_step_init(None)

        assert result["type"] == "form"
        assert result["step_id"] == "init"
        assert "data_schema" in result

    @pytest.mark.asyncio
    async def test_recommended_mode_toggle(self, subentry_flow):
        """Test recommended mode toggling."""
        user_input = {
            CONF_RECOMMENDED: False,
            CONF_PROMPT: "Custom prompt",
            CONF_CHAT_MODEL: "custom_model",
            CONF_TEMPERATURE: 0.5,
        }

        # Set initial recommended mode
        subentry_flow.last_rendered_recommended = True
        subentry_flow.options = RECOMMENDED_CONVERSATION_OPTIONS.copy()

        with patch.object(AIHubSubentryFlowHandler, "_is_new", new_callable=PropertyMock, return_value=True):
            with patch.object(AIHubSubentryFlowHandler, "_subentry_type", new_callable=PropertyMock, return_value="conversation"):
                result = await subentry_flow.async_step_init(user_input)

        # Should re-render form with advanced options
        assert result["type"] == "form"

    @pytest.mark.asyncio
    async def test_conversation_subentry_with_recommended_mode(self, subentry_flow):
        """First submission in recommended mode re-renders to load chat models."""
        subentry_flow.options = RECOMMENDED_CONVERSATION_OPTIONS.copy()
        subentry_flow.last_rendered_recommended = True

        with patch.object(AIHubSubentryFlowHandler, "_is_new", new_callable=PropertyMock, return_value=True):
            with patch.object(AIHubSubentryFlowHandler, "_subentry_type", new_callable=PropertyMock, return_value="conversation"):
                result = await subentry_flow.async_step_init({CONF_RECOMMENDED: True})

        assert result["type"] == "form"
        assert result["step_id"] == "init"

    @pytest.mark.asyncio
    async def test_tts_subentry(self, subentry_flow):
        """Test TTS subentry."""
        subentry_flow.options = {"recommended": True}

        with patch.object(AIHubSubentryFlowHandler, "_is_new", new_callable=PropertyMock, return_value=True):
            with patch.object(AIHubSubentryFlowHandler, "_subentry_type", new_callable=PropertyMock, return_value="tts"):
                result = await subentry_flow.async_step_init({CONF_RECOMMENDED: True})

        assert result["type"] == "form"

    @pytest.mark.asyncio
    async def test_translation_subentry(self, subentry_flow):
        """Test translation subentry uses the generic flow."""
        subentry_flow.options = {"recommended": True}

        with patch.object(AIHubSubentryFlowHandler, "_is_new", new_callable=PropertyMock, return_value=True):
            with patch.object(AIHubSubentryFlowHandler, "_subentry_type", new_callable=PropertyMock, return_value="translation"):
                result = await subentry_flow.async_step_init({CONF_RECOMMENDED: True})

        assert result["type"] == "form"


class TestNormalizeSubentryInput:
    """Tests for config-time chat URL normalization."""

    @pytest.mark.asyncio
    async def test_openai_base_url_without_key_is_normalized_locally(self, mock_hass):
        """OpenAI-compatible base URLs should be normalized even without probing."""
        data = {
            CONF_LLM_PROVIDER: "openai_compatible",
            CONF_CHAT_URL: "https://example.com/v1",
            CONF_CHAT_MODEL: "test-model",
            CONF_CUSTOM_API_KEY: "",
        }

        normalized = await normalize_subentry_input(mock_hass, data)

        assert normalized[CONF_CHAT_URL] == "https://example.com/v1/chat/completions"

    @pytest.mark.asyncio
    async def test_openai_base_url_probes_and_persists_responses_endpoint(self, mock_hass):
        """Config-time probing should persist /responses when chat completions is unsupported."""
        data = {
            CONF_LLM_PROVIDER: "openai_compatible",
            CONF_CHAT_URL: "https://example.com/v1",
            CONF_CHAT_MODEL: "test-model",
            CONF_CUSTOM_API_KEY: "test-key",
        }

        async def _response(status: int, text: str = ""):
            response = AsyncMock()
            response.status = status
            response.text = AsyncMock(return_value=text)
            return response

        chat_ctx = AsyncMock()
        chat_ctx.__aenter__.return_value = await _response(404, "not found")
        responses_ctx = AsyncMock()
        responses_ctx.__aenter__.return_value = await _response(200)

        with patch("aiohttp.ClientSession.post", side_effect=[chat_ctx, responses_ctx]) as mock_post:
            normalized = await normalize_subentry_input(mock_hass, data)

        assert normalized[CONF_CHAT_URL] == "https://example.com/v1/responses"
        assert mock_post.call_args_list[0].args[0] == "https://example.com/v1/chat/completions"
        assert mock_post.call_args_list[1].args[0] == "https://example.com/v1/responses"


class TestInitialSubentries:
    """Tests for initial subentry creation defaults."""

    def test_without_api_key_creates_no_default_services(self):
        """Empty API key should not precreate any service subentries."""
        subentries = _build_initial_subentries("")

        assert subentries == []

    def test_with_api_key_creates_all_default_services(self):
        """Configured API key should precreate all default service subentries."""
        subentries = _build_initial_subentries("test-key")

        assert [subentry.subentry_type for subentry in subentries] == [
            "conversation",
            "ai_task_data",
            "tts",
            "stt",
            "translation",
        ]
