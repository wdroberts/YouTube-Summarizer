"""Async YouTube audio extraction (yt-dlp run in worker threads)."""

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict

import yt_dlp
from yt_dlp.networking.exceptions import network_exceptions
from yt_dlp.utils import DownloadError, ExtractorError

from src.utils.error_handlers import ExternalServiceError, ValidationFailure, retry_async
from src.utils.validators import extract_video_id

logger = logging.getLogger(__name__)


class YouTubeExtractor:
    def __init__(self, output_dir: str, max_duration: int = 7200, retry_delay: float = 1.0):
        self.audio_dir = Path(output_dir) / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.max_duration = max_duration
        self.retry_delay = retry_delay

    async def extract_audio(self, youtube_url: str) -> Dict[str, Any]:
        """Download audio as data/audio/{video_id}.mp3 and return metadata.

        The video is resolved once; duration/live checks run on that metadata before any
        bytes are downloaded. Raises ValidationFailure for bad/private/too-long videos.
        """
        video_id = extract_video_id(youtube_url)
        if not video_id:
            raise ValidationFailure(f"Invalid YouTube URL: {youtube_url}")

        info = await retry_async(
            lambda: asyncio.to_thread(self._extract, youtube_url, video_id),
            attempts=3,
            base_delay=self.retry_delay,
            retry_on=(ExternalServiceError,),
            no_retry_on=(ValidationFailure,),
        )

        audio_path = self.audio_dir / f"{video_id}.mp3"
        if not audio_path.exists():
            raise ExternalServiceError(f"Audio file was not created: {audio_path}")
        return {
            "audio_path": str(audio_path),
            "video_id": video_id,
            "title": info.get("title") or "Unknown Title",
            "duration_seconds": int(info["duration"]),
        }

    def _check(self, info: Dict[str, Any]) -> None:
        if info.get("is_live"):
            raise ValidationFailure("Live streams are not supported")
        duration = int(info.get("duration") or 0)
        if duration <= 0:
            raise ValidationFailure("Could not determine video duration")
        if duration > self.max_duration:
            raise ValidationFailure(
                f"Video duration {duration}s exceeds the {self.max_duration}s limit"
            )

    def _extract(self, url: str, video_id: str) -> Dict[str, Any]:
        """Resolve once, validate, then download using the already-resolved metadata."""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "format": "bestaudio/best",
            "outtmpl": str(self.audio_dir / f"{video_id}.%(ext)s"),
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ],
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                self._check(info)
                ydl.process_ie_result(info, download=True)
                return info
        except (DownloadError, ExtractorError) as exc:
            raise self._translate(exc) from exc

    @staticmethod
    def _translate(exc: Exception) -> Exception:
        """Map yt-dlp errors to ours using its typed signals, not message text.

        yt-dlp marks both "video unavailable" and network failures as `expected`, so a
        network cause is checked first; those are worth retrying, the rest are not.
        """
        inner = exc
        if isinstance(exc, DownloadError) and exc.exc_info and exc.exc_info[1] is not None:
            inner = exc.exc_info[1]
        cause = (getattr(inner, "exc_info", None) or (None, None, None))[1]
        if isinstance(inner, network_exceptions) or isinstance(cause, network_exceptions):
            return ExternalServiceError(f"Network failure while contacting YouTube: {exc}")
        if isinstance(inner, ExtractorError) and inner.expected:
            return ValidationFailure(f"Video is private or unavailable: {inner.orig_msg}")
        return ExternalServiceError(f"Download failed: {exc}")
