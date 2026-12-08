"""Async YouTube audio extraction (yt-dlp run in worker threads)."""

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from src.utils.error_handlers import ExternalServiceError, ValidationFailure, retry_async
from src.utils.validators import extract_video_id

logger = logging.getLogger(__name__)

_PERMANENT_MARKERS = (
    "private video",
    "video unavailable",
    "this video is unavailable",
    "has been removed",
    "members-only",
    "sign in to confirm your age",
    "copyright",
    "not available",
)


class YouTubeExtractor:
    def __init__(self, output_dir: str, max_duration: int = 7200, retry_delay: float = 1.0):
        self.audio_dir = Path(output_dir) / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.max_duration = max_duration
        self.retry_delay = retry_delay

    async def extract_audio(self, youtube_url: str) -> Dict[str, Any]:
        """Download audio as data/audio/{video_id}.mp3 and return metadata.

        Duration is checked from metadata *before* any bytes are downloaded.
        Raises ValidationFailure for bad/private/too-long videos.
        """
        video_id = extract_video_id(youtube_url)
        if not video_id:
            raise ValidationFailure(f"Invalid YouTube URL: {youtube_url}")

        info = await self._with_retry(lambda: asyncio.to_thread(self._fetch_info, youtube_url))
        if info.get("is_live"):
            raise ValidationFailure("Live streams are not supported")
        duration = int(info.get("duration") or 0)
        if duration <= 0:
            raise ValidationFailure("Could not determine video duration")
        if duration > self.max_duration:
            raise ValidationFailure(
                f"Video duration {duration}s exceeds the {self.max_duration}s limit"
            )

        await self._with_retry(lambda: asyncio.to_thread(self._download, youtube_url, video_id))

        audio_path = self.audio_dir / f"{video_id}.mp3"
        if not audio_path.exists():
            raise ExternalServiceError(f"Audio file was not created: {audio_path}")
        return {
            "audio_path": str(audio_path),
            "video_id": video_id,
            "title": info.get("title") or "Unknown Title",
            "duration_seconds": duration,
        }

    async def _with_retry(self, fn):
        return await retry_async(
            fn,
            attempts=3,
            base_delay=self.retry_delay,
            retry_on=(ExternalServiceError,),
            no_retry_on=(ValidationFailure,),
        )

    @staticmethod
    def _translate(exc: Exception) -> Exception:
        msg = str(exc).lower()
        if any(m in msg for m in _PERMANENT_MARKERS):
            return ValidationFailure(f"Video is private or unavailable: {exc}")
        return ExternalServiceError(f"Download failed: {exc}")

    def _fetch_info(self, url: str) -> Dict[str, Any]:
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)
        except (DownloadError, ExtractorError) as exc:
            raise self._translate(exc) from exc

    def _download(self, url: str, video_id: str) -> None:
        opts = {
            "format": "bestaudio/best",
            "outtmpl": str(self.audio_dir / f"{video_id}.%(ext)s"),
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ],
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except (DownloadError, ExtractorError) as exc:
            raise self._translate(exc) from exc
