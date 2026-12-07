import math
from collections.abc import Awaitable, Callable

import httpx

FetchText = Callable[[str], Awaitable[str]]


class HttpError(Exception):
    """Non-2xx response."""

    def __init__(self, status: int, url: str, retry_after_ms: float | None = None) -> None:
        super().__init__(f"HTTP {status} for {url}")
        self.status = status
        self.url = url
        self.retry_after_ms = retry_after_ms
        """From the Retry-After header, when the server sends it (seconds only; HTTP dates are ignored)."""


def parse_retry_after(header: str | None) -> float | None:
    if not header:
        return None
    try:
        seconds = float(header)
    except ValueError:
        return None
    return seconds * 1000 if math.isfinite(seconds) else None


def create_http_client(user_agent: str, timeout_ms: int) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent": user_agent}, timeout=timeout_ms / 1000, follow_redirects=True)


def create_fetch_text(client: httpx.AsyncClient) -> FetchText:
    """GET returning the body as UTF-8 text. Non-2xx responses raise HttpError."""

    async def fetch_text(url: str) -> str:
        response = await client.get(url)
        if not response.is_success:
            raise HttpError(response.status_code, url, parse_retry_after(response.headers.get("retry-after")))
        return response.content.decode("utf-8", errors="replace")

    return fetch_text
