"""Async transcription with Whisper (model runs in a worker thread)."""

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import aiofiles

from src.utils.error_handlers import ExternalServiceError, ValidationFailure, retry_async

logger = logging.getLogger(__name__)

VALID_MODELS = ("tiny", "base", "small", "medium", "large")


class AudioTranscriber:
    def __init__(self, model_name: str = "base", output_dir: str = "./data"):
        if model_name not in VALID_MODELS:
            raise ValueError(f"Unknown Whisper model '{model_name}'; choose from {VALID_MODELS}")
        self.model_name = model_name
        self.transcript_dir = Path(output_dir) / "transcripts"
        self.transcript_dir.mkdir(parents=True, exist_ok=True)
        self._model: Any = None
        self._load_lock = asyncio.Lock()
        # A Whisper model instance is not safe to call from several threads at once.
        self._run_lock = asyncio.Lock()

    async def warm_up(self) -> None:
        """Load the model ahead of the first request."""
        await self._ensure_model()

    async def _ensure_model(self) -> Any:
        async with self._load_lock:
            if self._model is None:
                import whisper  # imported lazily: heavy dependency

                self._model = await asyncio.to_thread(whisper.load_model, self.model_name)
        return self._model

    async def transcribe(
        self, audio_path: str, include_timestamps: bool = False, language: Optional[str] = None
    ) -> Dict[str, Any]:
        """Transcribe audio; retries once on failure. Saves data/transcripts/{video_id}.txt."""
        path = Path(audio_path)
        if not path.is_file():
            raise ValidationFailure(f"Audio file not found: {audio_path}")

        model = await self._ensure_model()
        options = {"language": language} if language else {}

        async def run() -> dict:
            async with self._run_lock:
                return await asyncio.to_thread(model.transcribe, str(path), **options)

        try:
            result = await retry_async(run, attempts=2, base_delay=0)
        except Exception as exc:
            raise ExternalServiceError(f"Transcription failed: {exc}") from exc

        text = result["text"].strip()
        transcript_path = self.transcript_dir / f"{path.stem}.txt"
        async with aiofiles.open(transcript_path, "w", encoding="utf-8") as f:
            await f.write(text)

        response: Dict[str, Any] = {
            "transcript": text,
            "language": result.get("language", "unknown"),
            "transcript_path": str(transcript_path),
        }
        if include_timestamps:
            response["segments"] = [
                {"start": s["start"], "end": s["end"], "text": s["text"].strip()}
                for s in result.get("segments", [])
            ]
        return response
