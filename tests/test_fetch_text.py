import asyncio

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
        assert await create_fetch_text(client, 15_000)("https://example.test/a") == "Łódź"
    assert seen[0].headers["user-agent"] == "test/1"


async def test_raises_http_error_with_retry_after() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "30"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HttpError) as raised:
            await create_fetch_text(client, 15_000)("https://example.test/a")
    assert (raised.value.status, raised.value.retry_after_ms) == (429, 30_000)


def test_parse_retry_after_reads_numbers_like_javascript() -> None:
    assert parse_retry_after("1e1") == 10_000
    assert parse_retry_after("0x10") == 16_000
    assert parse_retry_after("1_0") is None  # Python's float() would read 10
    assert parse_retry_after("inf") is None
    assert parse_retry_after("Infinity") is None


async def test_drops_a_leading_byte_order_mark_like_fetch() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content="﻿<html>".encode())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await create_fetch_text(client, 15_000)("https://example.test/a") == "<html>"


async def test_the_timeout_covers_the_whole_request() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(TimeoutError):
            await create_fetch_text(client, 50)("https://example.test/a")
