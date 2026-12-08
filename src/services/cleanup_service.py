"""Async cleanup of temporary audio/transcript files."""

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import aiofiles.os

from src.utils.validators import is_valid_video_id

logger = logging.getLogger(__name__)


class CleanupService:
    def __init__(self, storage_path: str, max_file_age_hours: int = 24):
        self.storage_path = Path(storage_path)
        self.max_file_age_hours = max_file_age_hours
        self.audio_dir = self.storage_path / "audio"
        self.transcript_dir = self.storage_path / "transcripts"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.transcript_dir.mkdir(parents=True, exist_ok=True)

    async def cleanup_video_files(
        self, video_id: str, cleanup_audio: bool = True, cleanup_transcript: bool = True
    ) -> Dict[str, bool]:
        """Delete files for one video. A flag set to False reports False for that file."""
        if not is_valid_video_id(video_id):
            return {"audio_deleted": False, "transcript_deleted": False}
        audio, transcript = await asyncio.gather(
            self._delete_file(self.audio_dir / f"{video_id}.mp3") if cleanup_audio else _false(),
            self._delete_file(self.transcript_dir / f"{video_id}.txt") if cleanup_transcript else _false(),
        )
        return {"audio_deleted": audio, "transcript_deleted": transcript}

    async def cleanup_old_files(self) -> Dict[str, int]:
        """Delete files whose mtime is older than max_file_age_hours."""
        cutoff = time.time() - self.max_file_age_hours * 3600
        audio, transcripts = await asyncio.gather(
            self._cleanup_dir(self.audio_dir, cutoff),
            self._cleanup_dir(self.transcript_dir, cutoff),
        )
        return {"audio_files_deleted": audio, "transcript_files_deleted": transcripts}

    async def get_storage_stats(self) -> Dict[str, Any]:
        (a_count, a_bytes), (t_count, t_bytes) = await asyncio.gather(
            self._dir_stats(self.audio_dir), self._dir_stats(self.transcript_dir)
        )
        return {
            "audio_files": a_count,
            "transcript_files": t_count,
            "total_size_mb": round((a_bytes + t_bytes) / (1024 * 1024), 3),
        }

    async def _cleanup_dir(self, directory: Path, cutoff: float) -> int:
        old = [p for p, st in await self._scan(directory) if st.st_mtime < cutoff]
        results = await asyncio.gather(*(self._delete_file(p) for p in old))
        return sum(results)

    async def _dir_stats(self, directory: Path):
        files = await self._scan(directory)
        return len(files), sum(st.st_size for _, st in files)

    @staticmethod
    async def _scan(directory: Path) -> List[Tuple[Path, os.stat_result]]:
        """List regular files with their stat info in one worker-thread hop."""

        def scan() -> List[Tuple[Path, os.stat_result]]:
            found = []
            try:
                with os.scandir(directory) as it:
                    for entry in it:
                        if entry.name == ".gitkeep":
                            continue
                        try:
                            if entry.is_file():
                                found.append((Path(entry.path), entry.stat()))
                        except OSError:
                            continue
            except OSError as exc:
                logger.warning("Cannot list %s: %s", directory, exc)
            return found

        return await asyncio.to_thread(scan)

    @staticmethod
    async def _delete_file(path: Path) -> bool:
        try:
            await aiofiles.os.remove(path)
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            logger.error("Error deleting %s: %s", path, exc)
            return False


async def _false() -> bool:
    return False
