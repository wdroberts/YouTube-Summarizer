import asyncio
import time

import pytest
from yt_dlp.networking.exceptions import TransportError
from yt_dlp.utils import DownloadError, ExtractorError

from src.services.youtube_extractor import YouTubeExtractor
from src.utils.error_handlers import ExternalServiceError, ValidationFailure

VID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VID}"


class FakeYDL:
    """Stands in for yt_dlp.YoutubeDL; class attributes configure and record behaviour."""

    info = {"title": "T", "duration": 600}
    extract_error = None
    delay = 0.0
    calls = []
    opts_seen = []
    audio_dir = None

    def __init__(self, opts):
        type(self).opts_seen.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        type(self).calls.append(("extract_info", download))
        time.sleep(self.delay)
        if self.extract_error:
            raise self.extract_error
        return dict(self.info)

    def process_ie_result(self, info, download=True):
        type(self).calls.append(("process_ie_result", download))
        (type(self).audio_dir / f"{VID}.mp3").write_bytes(b"x")


@pytest.fixture
def ex(tmp_path, monkeypatch):
    FakeYDL.info = {"title": "T", "duration": 600}
    FakeYDL.extract_error = None
    FakeYDL.delay = 0.0
    FakeYDL.calls, FakeYDL.opts_seen = [], []
    e = YouTubeExtractor(str(tmp_path), max_duration=7200, retry_delay=0)
    FakeYDL.audio_dir = e.audio_dir
    monkeypatch.setattr("src.services.youtube_extractor.yt_dlp.YoutubeDL", FakeYDL)
    return e


async def test_success_resolves_video_once(ex):
    r = await ex.extract_audio(URL)
    assert r["video_id"] == VID and r["title"] == "T" and r["duration_seconds"] == 600
    assert r["audio_path"].endswith(f"{VID}.mp3")
    assert FakeYDL.calls == [("extract_info", False), ("process_ie_result", True)]
    assert len(FakeYDL.opts_seen) == 1  # one YoutubeDL instance: no second resolution


async def test_playlist_expansion_disabled(ex):
    await ex.extract_audio(URL)
    assert FakeYDL.opts_seen[0]["noplaylist"] is True


async def test_invalid_url(ex):
    with pytest.raises(ValidationFailure):
        await ex.extract_audio("https://example.com/watch?v=dQw4w9WgXcQ")


async def test_too_long_rejected_before_download(ex):
    FakeYDL.info = {"title": "T", "duration": 3 * 3600}
    with pytest.raises(ValidationFailure, match="exceeds"):
        await ex.extract_audio(URL)
    assert ("process_ie_result", True) not in FakeYDL.calls


async def test_missing_duration_rejected(ex):
    FakeYDL.info = {"title": "T"}
    with pytest.raises(ValidationFailure, match="duration"):
        await ex.extract_audio(URL)


async def test_live_rejected(ex):
    FakeYDL.info = {"is_live": True, "duration": 10}
    with pytest.raises(ValidationFailure, match="Live"):
        await ex.extract_audio(URL)


async def test_private_video_is_not_retried(ex):
    FakeYDL.extract_error = ExtractorError("Private video. Sign in", expected=True)
    with pytest.raises(ValidationFailure, match="private or unavailable"):
        await ex.extract_audio(URL)
    assert FakeYDL.calls.count(("extract_info", False)) == 1


async def test_unexpected_error_retried_three_times(ex):
    FakeYDL.extract_error = ExtractorError("something broke")  # expected=False
    with pytest.raises(ExternalServiceError):
        await ex.extract_audio(URL)
    assert FakeYDL.calls.count(("extract_info", False)) == 3


async def test_concurrent_extractions_do_not_block(ex):
    FakeYDL.delay = 0.4
    start = time.perf_counter()
    res = await asyncio.gather(*(ex.extract_audio(URL) for _ in range(3)))
    assert len(res) == 3
    assert time.perf_counter() - start < 0.9  # threads overlap; sequential would be >= 1.2


def test_translate_uses_typed_signals_not_text():
    t = YouTubeExtractor._translate
    # message text mentions "private" but yt-dlp says it is not an expected error
    assert isinstance(t(ExtractorError("private key mismatch bug", expected=False)), ExternalServiceError)
    # wording changed, still an expected (user-facing) error -> permanent
    assert isinstance(t(ExtractorError("Totally new wording", expected=True)), ValidationFailure)
    # DownloadError wraps the original exception in exc_info
    wrapped = DownloadError("x", exc_info=(ExtractorError, ExtractorError("gone", expected=True), None))
    assert isinstance(t(wrapped), ValidationFailure)


def test_translate_network_failure_is_retryable_even_if_expected():
    try:
        raise TransportError("connection reset")
    except TransportError:
        err = ExtractorError("Unable to download webpage")  # yt-dlp marks this expected=True
    assert err.expected is True
    assert isinstance(YouTubeExtractor._translate(err), ExternalServiceError)
