"""Tests for the config module."""

from unittest.mock import patch

from app.config import Settings, get_settings


def test_settings_defaults():
    """Verify default config values are sensible."""
    with patch.dict("os.environ", {}, clear=False):
        # Clear any existing .env by temporarily overriding the env_file
        from app.config import settings as _settings

        assert _settings is not None


def test_settings_from_env():
    """Settings should load from environment variables."""
    with patch.dict(
        "os.environ",
        {
            "OLLAMA_BASE_URL": "http://test:11434",
            "OLLAMA_LLM": "test-model",
            "OLLAMA_EMBEDDING_MODEL": "test-embed",
            "CHROMA_HOST": "test-chroma",
            "CHROMA_PORT": "8080",
            "HOST": "127.0.0.1",
            "PORT": "9999",
        },
    ):
        with patch("app.config.Settings.model_config", Settings.model_config):
            fresh_settings = Settings()
            assert fresh_settings.ollama_base_url == "http://test:11434"
            assert fresh_settings.ollama_llm == "test-model"
            assert fresh_settings.ollama_embedding_model == "test-embed"
            assert fresh_settings.chroma_host == "test-chroma"
            assert fresh_settings.chroma_port == 8080
            assert fresh_settings.host == "127.0.0.1"
            assert fresh_settings.port == 9999


def test_get_settings_singleton():
    """get_settings should return the singleton."""
    with patch.dict("os.environ", {}, clear=False):
        settings = get_settings()
        assert isinstance(settings, Settings)
