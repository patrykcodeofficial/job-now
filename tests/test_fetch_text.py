import httpx
import pytest

from jobnow.http.fetch_text import HttpError, create_fetch_text, parse_retry_after


def test_parse_retry_after_reads_seconds_only() -> None:
    assert parse_retry_after("5") == 5000
    assert parse_retry_after("0.5") == 500
    assert parse_retry_after(None) is None
    assert parse_retry_after("Wed, 21 Oct 2026 07:28:00 GMT") is None  # HTTP dates are ignored


async def test_returns_utf8_text_and_sends_the_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content="Łódź".encode())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), headers={"User-Agent": "test/1"}) as client:
        assert await create_fetch_text(client)("https://example.test/a") == "Łódź"
    assert seen[0].headers["user-agent"] == "test/1"


async def test_raises_http_error_with_retry_after() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "30"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HttpError) as raised:
            await create_fetch_text(client)("https://example.test/a")
    assert (raised.value.status, raised.value.retry_after_ms) == (429, 30_000)
