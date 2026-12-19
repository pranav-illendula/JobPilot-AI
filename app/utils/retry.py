"""Retry helpers with exponential backoff and rate-limit support."""

from __future__ import annotations

import functools
import random
import time
from typing import Callable, Tuple, Type, TypeVar

from app.utils.logging import get_logger

logger = get_logger("utils.retry")

T = TypeVar("T")


class QuotaExhaustedError(RuntimeError):
    """Raised when an API reports quota or rate-limit exhaustion."""


def retry_with_backoff(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: Tuple[Type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator for retrying transient failures with jittered exponential backoff."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exc: BaseException | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except QuotaExhaustedError:
                    raise
                except exceptions as exc:
                    last_exc = exc
                    if attempt >= max_attempts:
                        break
                    delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
                    delay += random.uniform(0.0, 0.5)
                    logger.warning(
                        "Attempt %d/%d failed for %s: %s. Retrying in %.2fs",
                        attempt,
                        max_attempts,
                        func.__name__,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator
