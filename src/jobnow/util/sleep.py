import asyncio
import contextlib
from collections.abc import Awaitable, Callable

Sleep = Callable[[float, asyncio.Event], Awaitable[None]]


async def sleep(ms: float, stop: asyncio.Event) -> None:
    """Waits `ms` milliseconds; returns early (without raising) once `stop` is set."""
    if stop.is_set():
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=ms / 1000)
