import asyncio
import math
from collections.abc import Awaitable, Callable

import httpx

from jobnow.util.numbers import js_number_from_text

FetchText = Callable[[str], Awaitable[str]]


class HttpError(Exception):
    """Non-2xx response."""

    def __init__(self, status: int, url: str, retry_after_ms: float | None = None) -> None:
        super().__init__(f"HTTP {status} for {url}")
        self.status = status
        self.url = url
        self.retry_after_ms = retry_after_ms
        """From the Retry-After header, when the server sends it (seconds only; HTTP dates are ignored)."""


MAX_RETRY_AFTER_MS = 300_000.0


def parse_retry_after(header: str | None) -> float | None:
    if not header or not header.strip():
        return None
    seconds = js_number_from_text(header.strip())
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds * 1000, MAX_RETRY_AFTER_MS)


def create_http_client(user_agent: str, timeout_ms: int) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent": user_agent}, timeout=timeout_ms / 1000, follow_redirects=True)


def create_fetch_text(client: httpx.AsyncClient, timeout_ms: int) -> FetchText:
    """GET returning the body as UTF-8 text (a leading BOM dropped, like fetch's res.text()).
    Non-2xx responses raise HttpError. timeout_ms limits the whole request, body included (TimeoutError)."""

    async def fetch_text(url: str) -> str:
        async with asyncio.timeout(timeout_ms / 1000):
            response = await client.get(url)
        if not response.is_success:
            raise HttpError(response.status_code, url, parse_retry_after(response.headers.get("retry-after")))
        return response.content.decode("utf-8-sig", errors="replace")

    return fetch_text
