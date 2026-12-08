"""Pydantic request/response models."""

import re
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

_YOUTUBE_RE = re.compile(
    r"^(?:https?://)?(?:www\.|m\.)?"
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/)|youtu\.be/)"
    r"[A-Za-z0-9_-]{11}(?:[&?#/].*)?$"
)


class PipelineRequest(BaseModel):
    youtube_url: str = Field(..., description="YouTube video URL")
    max_summary_words: int = Field(default=500, ge=300, le=600)
    num_research_links: int = Field(default=5, ge=1, le=5)
    include_timestamps: bool = False
    auto_cleanup: bool = Field(default=True, description="Delete temp files when done")

    @field_validator("youtube_url")
    @classmethod
    def validate_youtube_url(cls, v: str) -> str:
        v = v.strip()
        if not _YOUTUBE_RE.match(v):
            raise ValueError("Invalid YouTube URL")
        return v


class ResearchLink(BaseModel):
    url: str
    title: str
    source_type: str  # .edu, .org, .gov, publication, news
    relevance_score: float = Field(..., ge=0.0, le=1.0)


class PipelineResponse(BaseModel):
    video_id: str
    title: str
    duration_seconds: int
    transcript: str
    summary: str
    research_urls: List[ResearchLink]
    processing_time_seconds: float
    files_cleaned: bool = False


class CleanupResponse(BaseModel):
    status: str
    audio_files_deleted: int
    transcript_files_deleted: int


class StorageStats(BaseModel):
    audio_files: int
    transcript_files: int
    total_size_mb: float


class HealthCheckResponse(BaseModel):
    status: str
    service: str


class ErrorDetail(BaseModel):
    detail: str
    error: Optional[str] = None
