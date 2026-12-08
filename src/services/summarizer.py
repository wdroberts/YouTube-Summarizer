"""Async college-level summarization via an OpenAI chat model."""

import asyncio
import logging
from typing import Any, Dict, List

import openai
import textstat
from openai import AsyncOpenAI

from src.utils.error_handlers import ConfigurationError, ExternalServiceError, ValidationFailure, retry_async

logger = logging.getLogger(__name__)

MIN_TRANSCRIPT_WORDS = 50
_RETRYABLE = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.InternalServerError,
)


class ContentSummarizer:
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4",
        chunk_words: int = 3000,
        retry_delay: float = 2.0,
    ):
        self.client = AsyncOpenAI(api_key=api_key)
        self.model = model
        self.chunk_words = chunk_words  # keeps each request inside the model's context window
        self.retry_delay = retry_delay
        self._slots = asyncio.Semaphore(3)  # caps concurrent API calls, avoiding 429 retry churn

    async def summarize(self, transcript: str, max_words: int = 500) -> str:
        words = transcript.split()
        if len(words) < MIN_TRANSCRIPT_WORDS:
            raise ValidationFailure(
                f"Transcript too short to summarize ({len(words)} words; need {MIN_TRANSCRIPT_WORDS})"
            )

        if len(words) > self.chunk_words:
            chunks = [
                " ".join(words[i : i + self.chunk_words])
                for i in range(0, len(words), self.chunk_words)
            ]
            partials = await asyncio.gather(
                *(self._complete(self._prompt(c, max(150, max_words // 2))) for c in chunks)
            )
            source = "\n\n".join(partials)
        else:
            source = transcript

        summary = await self._complete(self._prompt(source, max_words))
        count = len(summary.split())
        if not (max_words - 100 <= count <= max_words + 100):
            logger.warning("Summary length %d outside %d±100 words", count, max_words)
        return summary

    @staticmethod
    def _prompt(text: str, max_words: int) -> str:
        return (
            "Summarize this video transcript for a college student.\n\n"
            "Requirements:\n"
            f"- Length: about {max_words} words (±100 words acceptable)\n"
            "- Reading level: college (advanced vocabulary, complex sentences)\n"
            "- Include: key arguments, main examples, important context\n"
            "- Avoid: filler, unnecessary jargon, repetition\n"
            "- Style: clear, engaging, academically appropriate\n\n"
            f"Transcript:\n{text}\n\nSummary:"
        )

    async def _complete(self, prompt: str) -> str:
        async with self._slots:
            return await self._complete_unbounded(prompt)

    async def _complete_unbounded(self, prompt: str) -> str:
        async def call() -> str:
            try:
                resp = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You write rigorous, clear summaries of educational content."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.5,
                    max_tokens=1200,
                )
            except openai.AuthenticationError as exc:
                raise ConfigurationError("Invalid OpenAI API key") from exc
            except _RETRYABLE:
                raise
            except openai.OpenAIError as exc:
                raise ExternalServiceError(f"OpenAI request failed: {exc}") from exc
            content = (resp.choices[0].message.content or "").strip()
            if not content:
                raise ExternalServiceError("OpenAI returned an empty summary")
            return content

        try:
            return await retry_async(
                call,
                attempts=3,
                base_delay=self.retry_delay,
                retry_on=_RETRYABLE,
                no_retry_on=(ConfigurationError, ExternalServiceError),
            )
        except _RETRYABLE as exc:
            raise ExternalServiceError(f"OpenAI unavailable after 3 attempts: {exc}") from exc

    @staticmethod
    async def readability(text: str) -> Dict[str, Any]:
        def calc() -> Dict[str, Any]:
            return {
                "flesch_kincaid_grade": textstat.flesch_kincaid_grade(text),
                "flesch_reading_ease": textstat.flesch_reading_ease(text),
                "word_count": len(text.split()),
            }

        return await asyncio.to_thread(calc)
