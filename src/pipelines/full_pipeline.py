"""Async orchestration of extract -> transcribe -> summarize -> research -> cleanup."""

import asyncio
import logging
import time
from collections import defaultdict
from typing import Dict

from src.config import Config
from src.models.schemas import PipelineRequest, PipelineResponse, ResearchLink
from src.services.cleanup_service import CleanupService
from src.services.research_linker import ResearchLinker
from src.services.summarizer import ContentSummarizer
from src.services.transcriber import AudioTranscriber
from src.services.youtube_extractor import YouTubeExtractor
from src.utils.validators import extract_video_id

logger = logging.getLogger(__name__)


class YouTubeIntelligencePipeline:
    def __init__(self, config: Config):
        self.config = config
        self.extractor = YouTubeExtractor(config.storage_path, config.max_video_duration_seconds)
        self.transcriber = AudioTranscriber(config.whisper_model, config.storage_path)
        self.summarizer = ContentSummarizer(config.openai_api_key, config.openai_model)
        self.linker = ResearchLinker(config.search_api_key, config.search_provider)
        self.cleanup = CleanupService(config.storage_path, config.max_file_age_hours)
        self._video_locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @staticmethod
    def _format_timestamps(segments: list) -> str:
        def stamp(sec: float) -> str:
            m, s = divmod(int(sec), 60)
            h, m = divmod(m, 60)
            return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

        return "\n".join(f"[{stamp(seg['start'])}] {seg['text']}" for seg in segments)

    async def process(self, request: PipelineRequest) -> PipelineResponse:
        # Same video => same temp file paths, so concurrent runs for it must not overlap.
        key = extract_video_id(request.youtube_url) or request.youtube_url
        async with self._video_locks[key]:
            return await self._process(request)

    async def _process(self, request: PipelineRequest) -> PipelineResponse:
        start = time.perf_counter()
        video_id = None
        try:
            t = time.perf_counter()
            extraction = await self.extractor.extract_audio(request.youtube_url)
            video_id = extraction["video_id"]
            logger.info("[%s] extracted in %.1fs", video_id, time.perf_counter() - t)

            t = time.perf_counter()
            transcription = await self.transcriber.transcribe(
                extraction["audio_path"], request.include_timestamps
            )
            transcript = transcription["transcript"]
            shown_transcript = transcript
            if request.include_timestamps and transcription.get("segments"):
                shown_transcript = self._format_timestamps(transcription["segments"])
            logger.info("[%s] transcribed in %.1fs", video_id, time.perf_counter() - t)

            t = time.perf_counter()
            summary = await self.summarizer.summarize(transcript, request.max_summary_words)
            logger.info("[%s] summarized in %.1fs", video_id, time.perf_counter() - t)

            links = await self._links(summary, request.num_research_links)

            files_cleaned = False
            if request.auto_cleanup and self.config.cleanup_on_success:
                result = await self.cleanup.cleanup_video_files(video_id)
                files_cleaned = result["audio_deleted"] and result["transcript_deleted"]

            elapsed = round(time.perf_counter() - start, 2)
            logger.info("[%s] pipeline finished in %.2fs", video_id, elapsed)
            return PipelineResponse(
                video_id=video_id,
                title=extraction["title"],
                duration_seconds=extraction["duration_seconds"],
                transcript=shown_transcript,
                summary=summary,
                research_urls=links,
                processing_time_seconds=elapsed,
                files_cleaned=files_cleaned,
            )
        except Exception:
            if video_id and request.auto_cleanup and self.config.cleanup_on_error:
                await self.cleanup.cleanup_video_files(video_id)
            elif video_id:
                logger.info("[%s] keeping temp files for debugging", video_id)
            raise

    async def _links(self, summary: str, n: int) -> list[ResearchLink]:
        try:
            return await self.linker.generate_links(summary, n)
        except Exception as exc:  # link failure must not fail the whole run
            logger.warning("Research link generation failed: %s", exc)
            return []

    async def cleanup_old_files(self) -> Dict[str, int]:
        return await self.cleanup.cleanup_old_files()

    async def get_storage_stats(self):
        return await self.cleanup.get_storage_stats()
