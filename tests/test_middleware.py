import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from slowapi import Limiter
from slowapi.util import get_remote_address

import src.main as main
from src.middleware import setup_rate_limiting
import src.middleware as mw


@pytest.fixture
def small_app(monkeypatch):
    """Fresh limiter so counters don't leak between tests."""
    limiter = Limiter(key_func=get_remote_address, headers_enabled=True)
    monkeypatch.setattr(mw, "limiter", limiter)
    app = FastAPI()
    setup_rate_limiting(app)

    @app.get("/a")
    @limiter.limit("2/minute")
    async def a(request: Request, response: Response):
        return {"ok": True}

    @app.get("/b")
    @limiter.limit("1/minute")
    async def b(request: Request, response: Response):
        return {"ok": True}

    @app.get("/free")
    async def free():
        return {"ok": True}

    return TestClient(app)


def test_allows_within_limit_and_sets_headers(small_app):
    r = small_app.get("/a")
    assert r.status_code == 200
    assert r.headers["X-RateLimit-Limit"] == "2"
    assert r.headers["X-RateLimit-Remaining"] == "1"


def test_blocks_after_limit_with_retry_after(small_app):
    for _ in range(2):
        assert small_app.get("/a").status_code == 200
    r = small_app.get("/a")
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_limits_are_per_endpoint(small_app):
    small_app.get("/b")
    assert small_app.get("/b").status_code == 429
    assert small_app.get("/a").status_code == 200


def test_unlimited_route(small_app):
    assert all(small_app.get("/free").status_code == 200 for _ in range(10))


def test_process_endpoint_limit_comes_from_config(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    from src.config import get_config
    get_config.cache_clear()
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "3")
    get_config.cache_clear()
    assert mw.process_limit() == "3/hour"
    get_config.cache_clear()
