import pytest

from src.config import Config


@pytest.fixture
def config(tmp_path):
    return Config(
        openai_api_key="test",
        search_api_key="test",
        storage_path=str(tmp_path),
        _env_file=None,
    )


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    from src.config import get_config

    monkeypatch.setenv("OPENAI_API_KEY", "x")
    get_config.cache_clear()
    yield
    get_config.cache_clear()
