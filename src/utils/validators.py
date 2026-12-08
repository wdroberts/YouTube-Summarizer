"""Input validation helpers."""

import re
from typing import Optional

_ID_PATTERNS = (
    re.compile(r"(?:youtube\.com/watch\?(?:.*&)?v=|youtu\.be/|youtube\.com/(?:embed|shorts)/)([A-Za-z0-9_-]{11})"),
)
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> Optional[str]:
    for pat in _ID_PATTERNS:
        m = pat.search(url)
        if m:
            return m.group(1)
    return None


def is_valid_video_id(video_id: str) -> bool:
    """Guards file paths built from video IDs."""
    return bool(_VIDEO_ID_RE.match(video_id))
