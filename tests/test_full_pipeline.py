import asyncio

import pytest

from src.models.schemas import PipelineRequest, ResearchLink
from src.pipelines.full_pipeline import YouTubeIntelligencePipeline
from src.utils.error_handlers import ExternalServiceError

V = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={V}"


@pytest.fixture
def pipe(config, monkeypatch):
    p = YouTubeIntelligencePipeline(config)

    async def extract(url):
        (p.extractor.audio_dir / f"{V}.mp3").write_bytes(b"x")
        return {"audio_path": str(p.extractor.audio_dir / f"{V}.mp3"), "video_id": V, "title": "T", "duration_seconds": 60}

    async def transcribe(path, ts=False):
        (p.transcriber.transcript_dir / f"{V}.txt").write_text("hi")
        return {"transcript": "hello " * 100, "language": "en"}

    async def summarize(text, n):
        return "summary"

    async def links(summary, n):
        return [ResearchLink(url="https://a.edu/x", title="A", source_type=".edu", relevance_score=0.9)]

    monkeypatch.setattr(p.extractor, "extract_audio", extract)
    monkeypatch.setattr(p.transcriber, "transcribe", transcribe)
    monkeypatch.setattr(p.summarizer, "summarize", summarize)
    monkeypatch.setattr(p.linker, "generate_links", links)
    return p


def exists(p):
    return (p.cleanup.audio_dir / f"{V}.mp3").exists() or (p.cleanup.transcript_dir / f"{V}.txt").exists()


async def test_success_cleans_up(pipe):
    r = await pipe.process(PipelineRequest(youtube_url=URL))
    assert r.video_id == V and r.summary == "summary" and len(r.research_urls) == 1
    assert r.files_cleaned is True and not exists(pipe) and r.processing_time_seconds >= 0


async def test_auto_cleanup_false_keeps_files(pipe):
    r = await pipe.process(PipelineRequest(youtube_url=URL, auto_cleanup=False))
    assert r.files_cleaned is False and exists(pipe)


async def test_cleanup_on_success_config_off(pipe):
    pipe.config.cleanup_on_success = False
    r = await pipe.process(PipelineRequest(youtube_url=URL))
    assert r.files_cleaned is False and exists(pipe)


async def test_summarize_failure_retains_files_by_default(pipe, monkeypatch):
    async def boom(t, n):
        raise ExternalServiceError("x")

    monkeypatch.setattr(pipe.summarizer, "summarize", boom)
    with pytest.raises(ExternalServiceError):
        await pipe.process(PipelineRequest(youtube_url=URL))
    assert exists(pipe)


async def test_failure_cleans_when_configured(pipe, monkeypatch):
    pipe.config.cleanup_on_error = True

    async def boom(t, n):
        raise ExternalServiceError("x")

    monkeypatch.setattr(pipe.summarizer, "summarize", boom)
    with pytest.raises(ExternalServiceError):
        await pipe.process(PipelineRequest(youtube_url=URL))
    assert not exists(pipe)


async def test_extraction_failure_propagates(pipe, monkeypatch):
    async def boom(url):
        raise ExternalServiceError("net")

    monkeypatch.setattr(pipe.extractor, "extract_audio", boom)
    with pytest.raises(ExternalServiceError):
        await pipe.process(PipelineRequest(youtube_url=URL))


async def test_link_failure_returns_results_without_links(pipe, monkeypatch):
    async def boom(s, n):
        raise ExternalServiceError("search down")

    monkeypatch.setattr(pipe.linker, "generate_links", boom)
    r = await pipe.process(PipelineRequest(youtube_url=URL))
    assert r.research_urls == [] and r.summary == "summary"


async def test_concurrent_pipelines(pipe):
    res = await asyncio.gather(*(pipe.process(PipelineRequest(youtube_url=URL)) for _ in range(3)))
    assert len(res) == 3


async def test_timestamps_formatted_and_summary_uses_plain_text(pipe, monkeypatch):
    seen = {}

    async def transcribe(path, ts=False):
        return {"transcript": "plain text", "segments": [
            {"start": 0, "end": 5, "text": "hello"}, {"start": 3725, "end": 3730, "text": "later"}]}

    async def summarize(text, n):
        seen["text"] = text
        return "summary"

    monkeypatch.setattr(pipe.transcriber, "transcribe", transcribe)
    monkeypatch.setattr(pipe.summarizer, "summarize", summarize)
    r = await pipe.process(PipelineRequest(youtube_url=URL, include_timestamps=True))
    assert r.transcript == "[00:00] hello\n[1:02:05] later"
    assert seen["text"] == "plain text"


async def test_same_video_runs_are_serialized(pipe, monkeypatch):
    active, peak = 0, 0

    async def summarize(text, n):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.05)
        active -= 1
        return "summary"

    monkeypatch.setattr(pipe.summarizer, "summarize", summarize)
    await asyncio.gather(*(pipe.process(PipelineRequest(youtube_url=URL)) for _ in range(3)))
    assert peak == 1


async def test_video_locks_are_pruned(pipe):
    await pipe.process(PipelineRequest(youtube_url=URL))
    assert pipe._video_locks == {}
