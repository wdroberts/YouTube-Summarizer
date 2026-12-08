import pytest

from src.services.transcriber import AudioTranscriber
from src.utils.error_handlers import ExternalServiceError, ValidationFailure


class FakeModel:
    def __init__(self, fail_times=0):
        self.calls, self.fail_times = 0, fail_times

    def transcribe(self, path, **kw):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("boom")
        return {
            "text": " hello world ",
            "language": kw.get("language", "en"),
            "segments": [{"start": 0.0, "end": 1.0, "text": " hello world "}],
        }


@pytest.fixture
def audio(tmp_path):
    p = tmp_path / "audio" / "abcdefghijk.mp3"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"x")
    return str(p)


def make(tmp_path, model):
    t = AudioTranscriber("base", str(tmp_path))
    t._model = model
    return t


async def test_transcribe_saves_file(tmp_path, audio):
    r = await make(tmp_path, FakeModel()).transcribe(audio)
    assert r["transcript"] == "hello world" and "segments" not in r
    assert (tmp_path / "transcripts" / "abcdefghijk.txt").read_text() == "hello world"


async def test_timestamps(tmp_path, audio):
    r = await make(tmp_path, FakeModel()).transcribe(audio, include_timestamps=True)
    assert r["segments"] == [{"start": 0.0, "end": 1.0, "text": "hello world"}]


async def test_missing_file(tmp_path):
    with pytest.raises(ValidationFailure):
        await make(tmp_path, FakeModel()).transcribe(str(tmp_path / "nope.mp3"))


async def test_retries_once(tmp_path, audio):
    m = FakeModel(fail_times=1)
    assert (await make(tmp_path, m).transcribe(audio))["transcript"] == "hello world"
    assert m.calls == 2


async def test_fails_after_retry(tmp_path, audio):
    m = FakeModel(fail_times=5)
    with pytest.raises(ExternalServiceError):
        await make(tmp_path, m).transcribe(audio)
    assert m.calls == 2


async def test_concurrent(tmp_path, audio):
    import asyncio
    t = make(tmp_path, FakeModel())
    res = await asyncio.gather(*(t.transcribe(audio) for _ in range(3)))
    assert len(res) == 3


def test_bad_model(tmp_path):
    with pytest.raises(ValueError):
        AudioTranscriber("huge", str(tmp_path))


async def test_warm_up_loads_model_once(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    loads = []
    fake = SimpleNamespace(load_model=lambda name: loads.append(name) or FakeModel())
    monkeypatch.setitem(sys.modules, "whisper", fake)
    t = AudioTranscriber("base", str(tmp_path))
    await t.warm_up()
    await t.warm_up()
    assert loads == ["base"] and t._model is not None
