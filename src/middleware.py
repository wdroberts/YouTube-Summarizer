"""Rate limiting (slowapi) wiring. Limits are resolved per request from Config."""

from fastapi import FastAPI
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from src.config import get_config

limiter = Limiter(key_func=get_remote_address, headers_enabled=True)


def process_limit() -> str:
    return f"{get_config().rate_limit_per_hour}/hour"


def cleanup_limit() -> str:
    return f"{get_config().rate_limit_cleanup_per_hour}/hour"


def setup_rate_limiting(app: FastAPI) -> Limiter:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
    return limiter
