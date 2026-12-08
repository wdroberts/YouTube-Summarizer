"""FastAPI application."""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response

from src.config import get_config
from src.middleware import cleanup_limit, limiter, process_limit, setup_rate_limiting
from src.models.schemas import (
    CleanupResponse,
    HealthCheckResponse,
    PipelineRequest,
    PipelineResponse,
    StorageStats,
)
from src.pipelines.full_pipeline import YouTubeIntelligencePipeline
from src.utils.error_handlers import ConfigurationError, ExternalServiceError, ValidationFailure

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

_pipeline: Optional[YouTubeIntelligencePipeline] = None


def get_pipeline() -> YouTubeIntelligencePipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = YouTubeIntelligencePipeline(get_config())
    return _pipeline


async def _periodic_cleanup(interval: int) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            result = await get_pipeline().cleanup_old_files()
            logger.info("Scheduled cleanup removed %s", result)
        except Exception:
            logger.exception("Scheduled cleanup failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_periodic_cleanup(get_config().cleanup_interval_seconds))
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(
    title="YouTube Intelligence Pipeline",
    description="Extract, transcribe, summarize and research YouTube videos. "
    "For personal/educational use only; respect YouTube's Terms of Service and copyright.",
    version="1.0.0",
    lifespan=lifespan,
)
setup_rate_limiting(app)


@app.get("/")
async def root():
    return {"message": "YouTube Intelligence Pipeline API", "version": "1.0.0", "docs": "/docs"}


@app.get("/health", response_model=HealthCheckResponse)
async def health_check():
    return HealthCheckResponse(status="healthy", service="youtube-intelligence-pipeline")


@app.post("/api/v1/process", response_model=PipelineResponse)
@limiter.limit(process_limit)
async def process_video(request: Request, response: Response, body: PipelineRequest):
    """Run the full pipeline. Rate limited per IP (RATE_LIMIT_PER_HOUR)."""
    try:
        return await get_pipeline().process(body)
    except ValidationFailure as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ConfigurationError as exc:
        logger.error("Configuration error: %s", exc)
        raise HTTPException(status_code=503, detail="Service is misconfigured")
    except ExternalServiceError as exc:
        logger.error("Upstream error: %s", exc)
        raise HTTPException(status_code=503, detail="An upstream service failed; try again later")
    except Exception:
        logger.exception("Pipeline error")
        raise HTTPException(status_code=500, detail="Internal processing error")


@app.post("/api/v1/cleanup", response_model=CleanupResponse)
@limiter.limit(cleanup_limit)
async def trigger_cleanup(request: Request, response: Response):
    """Delete temp files older than MAX_FILE_AGE_HOURS."""
    try:
        r = await get_pipeline().cleanup_old_files()
    except Exception:
        logger.exception("Cleanup error")
        raise HTTPException(status_code=500, detail="Cleanup failed")
    return CleanupResponse(status="success", **r)


@app.get("/api/v1/stats", response_model=StorageStats)
async def get_storage_stats():
    try:
        return StorageStats(**await get_pipeline().get_storage_stats())
    except Exception:
        logger.exception("Stats error")
        raise HTTPException(status_code=500, detail="Failed to get stats")
