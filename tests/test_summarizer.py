import asyncio
from types import SimpleNamespace

import httpx
import openai
import pytest

from src.services.summarizer import ContentSummarizer
from src.utils.error_handlers import ConfigurationError, ExternalServiceError, ValidationFailure

TRANSCRIPT = "word " * 200


def resp(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def rate_limit():
    r = httpx.Response(429, request=httpx.Request("POST", "http://x"))
    return openai.RateLimitError("slow down", response=r, body=None)


def auth_error():
    r = httpx.Response(401, request=httpx.Request("POST", "http://x"))
    return openai.AuthenticationError("bad key", response=r, body=None)


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes, self.calls, self.prompts = list(outcomes), 0, []

    async def create(self, **kw):
        self.calls += 1
        self.prompts.append(kw["messages"][1]["content"])
        o = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(o, Exception):
            raise o
        return resp(o)


def make(outcomes, **kw):
    s = ContentSummarizer("k", retry_delay=0, **kw)
    s.client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions(outcomes)))
    return s


async def test_summarize():
    assert await make(["summary " * 400]).summarize(TRANSCRIPT, 500) == ("summary " * 400).strip()


async def test_short_transcript():
    with pytest.raises(ValidationFailure):
        await make(["x"]).summarize("too short")


async def test_retries_rate_limit():
    s = make([rate_limit(), rate_limit(), "ok " * 450])
    assert await s.summarize(TRANSCRIPT)
    assert s.client.chat.completions.calls == 3


async def test_retries_exhausted():
    s = make([rate_limit()])
    with pytest.raises(ExternalServiceError):
        await s.summarize(TRANSCRIPT)
    assert s.client.chat.completions.calls == 3


async def test_auth_error_not_retried():
    s = make([auth_error()])
    with pytest.raises(ConfigurationError):
        await s.summarize(TRANSCRIPT)
    assert s.client.chat.completions.calls == 1


async def test_long_transcript_is_chunked():
    s = make(["part " * 250], chunk_words=1000)
    await s.summarize("w " * 2500)
    assert s.client.chat.completions.calls == 4  # 3 chunks + final pass


async def test_concurrent():
    s = make(["ok " * 450])
    assert len(await asyncio.gather(*(s.summarize(TRANSCRIPT) for _ in range(3)))) == 3


async def test_readability(monkeypatch):
    import textstat  # real scoring needs NLTK's cmudict corpus, which may be unavailable offline
    monkeypatch.setattr(textstat, "flesch_kincaid_grade", lambda t: 14.2)
    monkeypatch.setattr(textstat, "flesch_reading_ease", lambda t: 20.0)
    r = await ContentSummarizer.readability("The epistemological ramifications of quantum decoherence remain contested.")
    assert r["flesch_kincaid_grade"] > 10
