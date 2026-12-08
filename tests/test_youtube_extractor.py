import asyncio
import time

import pytest

from src.services.youtube_extractor import YouTubeExtractor
from src.utils.error_handlers import ExternalServiceError, ValidationFailure

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.fixture
def ex(tmp_path):
    return YouTubeExtractor(str(tmp_path), max_duration=7200, retry_delay=0)


def fake_download(ex):
    def _dl(url, vid):
        (ex.audio_dir / f"{vid}.mp3").write_bytes(b"x")
    return _dl


async def test_success(ex, monkeypatch):
    monkeypatch.setattr(ex, "_fetch_info", lambda u: {"title": "T", "duration": 600})
    monkeypatch.setattr(ex, "_download", fake_download(ex))
    r = await ex.extract_audio(URL)
    assert r["video_id"] == "dQw4w9WgXcQ" and r["title"] == "T" and r["duration_seconds"] == 600
    assert r["audio_path"].endswith("dQw4w9WgXcQ.mp3")


async def test_invalid_url(ex):
    with pytest.raises(ValidationFailure):
        await ex.extract_audio("https://example.com/watch?v=dQw4w9WgXcQ")


async def test_too_long_rejected_before_download(ex, monkeypatch):
    monkeypatch.setattr(ex, "_fetch_info", lambda u: {"title": "T", "duration": 3 * 3600})
    called = []
    monkeypatch.setattr(ex, "_download", lambda u, v: called.append(1))
    with pytest.raises(ValidationFailure, match="exceeds"):
        await ex.extract_audio(URL)
    assert not called


async def test_live_rejected(ex, monkeypatch):
    monkeypatch.setattr(ex, "_fetch_info", lambda u: {"is_live": True})
    with pytest.raises(ValidationFailure):
        await ex.extract_audio(URL)


async def test_private_not_retried(ex, monkeypatch):
    calls = []

    def fetch(u):
        calls.append(1)
        raise ValidationFailure("private")

    monkeypatch.setattr(ex, "_fetch_info", fetch)
    with pytest.raises(ValidationFailure):
        await ex.extract_audio(URL)
    assert len(calls) == 1


async def test_network_failure_retried_three_times(ex, monkeypatch):
    calls = []

    def fetch(u):
        calls.append(1)
        raise ExternalServiceError("net")

    monkeypatch.setattr(ex, "_fetch_info", fetch)
    with pytest.raises(ExternalServiceError):
        await ex.extract_audio(URL)
    assert len(calls) == 3


def test_translate_private(ex):
    assert isinstance(ex._translate(Exception("Private video. Sign in")), ValidationFailure)
    assert isinstance(ex._translate(Exception("timed out")), ExternalServiceError)


async def test_concurrent_extractions_do_not_block(ex, monkeypatch):
    monkeypatch.setattr(ex, "_fetch_info", lambda u: (time.sleep(0.4), {"title": "T", "duration": 10})[1])
    monkeypatch.setattr(ex, "_download", fake_download(ex))
    urls = [f"https://youtu.be/{c * 11}" for c in "abc"]
    start = time.perf_counter()
    res = await asyncio.gather(*(ex.extract_audio(u) for u in urls))
    assert len(res) == 3
    assert time.perf_counter() - start < 0.9  # threads overlap; sequential would be ≥1.2


async def test_missing_duration_rejected(ex, monkeypatch):
    monkeypatch.setattr(ex, "_fetch_info", lambda u: {"title": "T"})
    with pytest.raises(ValidationFailure, match="duration"):
        await ex.extract_audio(URL)


def test_playlist_expansion_disabled(ex, monkeypatch):
    seen = []

    class FakeYDL:
        def __init__(self, opts):
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return {}

        def download(self, urls):
            pass

    monkeypatch.setattr("src.services.youtube_extractor.yt_dlp.YoutubeDL", FakeYDL)
    ex._fetch_info(URL)
    ex._download(URL, "dQw4w9WgXcQ")
    assert len(seen) == 2 and all(o["noplaylist"] is True for o in seen)
