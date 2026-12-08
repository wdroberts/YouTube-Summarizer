import asyncio
import pytest
from fastapi.testclient import TestClient

import src.main as main
from src.config import get_config
from src.models.schemas import PipelineResponse
from src.utils.error_handlers import ExternalServiceError, ValidationFailure


class FakePipeline:
    def __init__(self, exc=None):
        self.exc = exc

    async def process(self, req):
        if self.exc:
            raise self.exc
        return PipelineResponse(
            video_id="dQw4w9WgXcQ", title="T", duration_seconds=1, transcript="t", summary="s",
            research_urls=[], processing_time_seconds=0.1, files_cleaned=True,
        )

    async def cleanup_old_files(self):
        return {"audio_files_deleted": 2, "transcript_files_deleted": 1}

    async def get_storage_stats(self):
        return {"audio_files": 1, "transcript_files": 1, "total_size_mb": 0.5}


@pytest.fixture
def client():
    main.limiter.reset()
    c = TestClient(main.app, raise_server_exceptions=False)
    yield c
    main.app.dependency_overrides.clear()


def use(monkeypatch, exc=None):
    main.app.dependency_overrides[main.get_pipeline] = lambda: FakePipeline(exc)


BODY = {"youtube_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}


def test_health_and_root(client):
    assert client.get("/health").json()["status"] == "healthy"
    assert client.get("/").status_code == 200
    assert client.get("/docs").status_code == 200


def test_process_ok(client, monkeypatch):
    use(monkeypatch)
    r = client.post("/api/v1/process", json=BODY)
    assert r.status_code == 200 and r.json()["files_cleaned"] is True


def test_invalid_url_422(client, monkeypatch):
    use(monkeypatch)
    assert client.post("/api/v1/process", json={"youtube_url": "https://example.com/x"}).status_code == 422


@pytest.mark.parametrize("exc,code", [(ValidationFailure("bad"), 400), (ExternalServiceError("x"), 503), (RuntimeError("x"), 500)])
def test_error_mapping(client, monkeypatch, exc, code):
    use(monkeypatch, exc)
    assert client.post("/api/v1/process", json=BODY).status_code == code


def test_process_rate_limited(client, monkeypatch):
    use(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "2")
    get_config.cache_clear()
    codes = [client.post("/api/v1/process", json=BODY).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_cleanup_and_stats(client, monkeypatch):
    use(monkeypatch)
    assert client.post("/api/v1/cleanup").json()["audio_files_deleted"] == 2
    assert client.get("/api/v1/stats").json()["total_size_mb"] == 0.5


async def test_lifespan_warms_model_and_shuts_down_cleanly(monkeypatch):
    warmed = []

    class P:
        class transcriber:
            @staticmethod
            async def warm_up():
                warmed.append(1)

    monkeypatch.setattr(main, "get_pipeline", lambda: P())
    async with main.lifespan(main.app):
        await asyncio.sleep(0.05)
    assert warmed == [1]


async def test_lifespan_survives_warm_up_failure(monkeypatch):
    class P:
        class transcriber:
            @staticmethod
            async def warm_up():
                raise RuntimeError("no whisper installed")

    monkeypatch.setattr(main, "get_pipeline", lambda: P())
    async with main.lifespan(main.app):
        await asyncio.sleep(0.05)


async def test_lifespan_skips_warm_up_when_disabled(monkeypatch):
    monkeypatch.setenv("WARM_UP_MODEL", "false")
    get_config.cache_clear()

    def boom():
        raise AssertionError("pipeline should not be built at startup")

    monkeypatch.setattr(main, "get_pipeline", boom)
    async with main.lifespan(main.app):
        pass
