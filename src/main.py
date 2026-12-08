"""FastAPI application."""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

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


async def _warm_up(pipeline: YouTubeIntelligencePipeline) -> None:
    try:
        await pipeline.transcriber.warm_up()
        logger.info("Whisper model loaded")
    except Exception:
        logger.exception("Whisper warm-up failed; it will be retried on the first request")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = get_config()
    tasks = [asyncio.create_task(_periodic_cleanup(config.cleanup_interval_seconds))]
    if config.warm_up_model:
        tasks.append(asyncio.create_task(_warm_up(get_pipeline())))
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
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


@app.exception_handler(ValidationFailure)
async def _validation_failure(request: Request, exc: ValidationFailure):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ConfigurationError)
async def _configuration_error(request: Request, exc: ConfigurationError):
    logger.error("Configuration error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "Service is misconfigured"})


@app.exception_handler(ExternalServiceError)
async def _external_error(request: Request, exc: ExternalServiceError):
    logger.error("Upstream error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "An upstream service failed; try again later"})


@app.exception_handler(Exception)
async def _unexpected_error(request: Request, exc: Exception):
    logger.error("Unhandled error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal processing error"})


@app.post("/api/v1/process", response_model=PipelineResponse)
@limiter.limit(process_limit)
async def process_video(
    request: Request,
    response: Response,
    body: PipelineRequest,
    pipeline: YouTubeIntelligencePipeline = Depends(get_pipeline),
):
    """Run the full pipeline. Rate limited per IP (RATE_LIMIT_PER_HOUR)."""
    return await pipeline.process(body)


@app.post("/api/v1/cleanup", response_model=CleanupResponse)
@limiter.limit(cleanup_limit)
async def trigger_cleanup(
    request: Request,
    response: Response,
    pipeline: YouTubeIntelligencePipeline = Depends(get_pipeline),
):
    """Delete temp files older than MAX_FILE_AGE_HOURS."""
    return CleanupResponse(status="success", **await pipeline.cleanup_old_files())


@app.get("/api/v1/stats", response_model=StorageStats)
async def get_storage_stats(pipeline: YouTubeIntelligencePipeline = Depends(get_pipeline)):
    return StorageStats(**await pipeline.get_storage_stats())
