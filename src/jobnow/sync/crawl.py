import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

import httpx

from jobnow.config import CrawlOptions
from jobnow.db.offer_store import OfferStore
from jobnow.http.fetch_text import FetchText, HttpError
from jobnow.sources.eldorado.offer_page import parse_offer_page
from jobnow.sources.eldorado.sitemap import SitemapEntry
from jobnow.util.log import Log
from jobnow.util.sleep import Sleep
from jobnow.util.time import Now

GONE_STATUSES: Final = frozenset({404, 410})


@dataclass(frozen=True)
class CrawlDeps:
    store: OfferStore
    fetch_text: FetchText
    sleep: Sleep
    log: Log
    now: Now
    heartbeat: Callable[[], bool] | None = None
    """Called after every page; return False to stop (e.g. lock lost)."""


@dataclass
class CrawlResult:
    saved: int = 0
    removed: int = 0
    failed: int = 0
    stopped: bool = False


PageOutcome = Literal["saved", "removed", "failed", "stopped"]


def is_retryable(error: Exception) -> bool:
    if isinstance(error, HttpError):
        return error.status == 429 or error.status >= 500
    # network failures and our request timeout
    return isinstance(error, httpx.TransportError | TimeoutError)


async def crawl_one(entry: SitemapEntry, deps: CrawlDeps, options: CrawlOptions, stop: asyncio.Event) -> PageOutcome:
    attempt = 0
    while True:
        await deps.sleep(options.page_delay_ms, stop)
        if stop.is_set():
            return "stopped"
        try:
            offer = parse_offer_page(await deps.fetch_text(entry.url), entry, deps.now())
            if offer.is_expired:
                deps.store.remove([entry.id])
                return "removed"
            deps.store.upsert(offer)
            return "saved"
        except Exception as error:
            if stop.is_set():
                return "stopped"
            if isinstance(error, HttpError) and error.status in GONE_STATUSES:
                deps.store.remove([entry.id])
                return "removed"
            if is_retryable(error) and attempt < options.max_retries:
                retry_after = error.retry_after_ms if isinstance(error, HttpError) else None
                wait_ms = retry_after if retry_after is not None else options.retry_backoff_ms
                deps.log(f"page {entry.id}: {error}; retry {attempt + 1}/{options.max_retries} in {wait_ms:.0f}ms")
                await deps.sleep(wait_ms, stop)
                attempt += 1
                continue
            deps.log(f"page {entry.id} failed: {error}")
            return "failed"


async def crawl_offers(
    entries: Sequence[SitemapEntry], deps: CrawlDeps, options: CrawlOptions, stop: asyncio.Event
) -> CrawlResult:
    """Downloads offer pages one by one (paced) and stores them. Expired / gone offers are removed."""
    result = CrawlResult()
    for index, entry in enumerate(entries):
        outcome = await crawl_one(entry, deps, options, stop)
        if outcome == "stopped":
            result.stopped = True
            break
        setattr(result, outcome, getattr(result, outcome) + 1)
        done = index + 1
        if done % options.progress_every == 0 or done == len(entries):
            deps.log(
                f"crawl {done}/{len(entries)}: saved {result.saved}, removed {result.removed}, failed {result.failed}"
            )
        if deps.heartbeat is not None and not deps.heartbeat():
            deps.log("crawl stopped: lock lost")
            result.stopped = True
            break
    return result
