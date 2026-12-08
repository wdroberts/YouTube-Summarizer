"""Pipeline exception types and retry helper."""

import asyncio
import logging
from typing import Awaitable, Callable, Tuple, Type, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")


class PipelineError(Exception):
    """Base class for pipeline errors."""


class ValidationFailure(PipelineError):
    """Bad input: invalid URL, private video, over duration limit. Maps to HTTP 400."""


class ExternalServiceError(PipelineError):
    """Upstream/service failure. Maps to HTTP 502/503."""


class ConfigurationError(PipelineError):
    """Missing/invalid configuration (e.g. bad API key). Maps to HTTP 503."""


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    attempts: int = 3,
    base_delay: float = 1.0,
    retry_on: Tuple[Type[BaseException], ...] = (Exception,),
    no_retry_on: Tuple[Type[BaseException], ...] = (),
) -> T:
    """Run fn with exponential backoff (base_delay * 2**n)."""
    for attempt in range(attempts):
        try:
            return await fn()
        except no_retry_on:
            raise
        except retry_on as exc:
            if attempt == attempts - 1:
                raise
            delay = base_delay * (2**attempt)
            logger.warning("Attempt %d/%d failed (%s); retrying in %.1fs", attempt + 1, attempts, exc, delay)
            await asyncio.sleep(delay)
    raise RuntimeError("unreachable")
