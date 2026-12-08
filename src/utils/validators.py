"""Input validation helpers."""

import re
from typing import Optional

YOUTUBE_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.|m\.)?"
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})(?:[&?#/].*)?$"
)
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> Optional[str]:
    m = YOUTUBE_URL_RE.match(url.strip())
    return m.group(1) if m else None


def is_valid_video_id(video_id: str) -> bool:
    """Guards file paths built from video IDs."""
    return bool(_VIDEO_ID_RE.match(video_id))
