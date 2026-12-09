import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from jobnow.config import CrawlOptions
from jobnow.db.offer_store import OfferStore
from jobnow.http.fetch_text import FetchText
from jobnow.sources.eldorado.sitemap import fetch_sitemap_entries
from jobnow.sync.crawl import CrawlDeps, CrawlResult, crawl_offers
from jobnow.sync.diff import diff_sitemap
from jobnow.sync.meta import META_LAST_COMPLETED_AT, META_LAST_SITEMAP_AT, META_SITEMAP_OFFERS, SYNC_LOCK
from jobnow.util.log import Log
from jobnow.util.sleep import Sleep
from jobnow.util.time import Now, iso_timestamp


@dataclass(frozen=True)
class SyncOptions:
    sitemap_url: str
    min_sitemap_ratio: float
    lock_ttl_ms: int
    max_pages_per_pass: int
    """Pages fetched per pass. Short passes re-read the sitemap often,
    so new offers jump the queue even during the initial fill."""
    crawl: CrawlOptions


@dataclass(frozen=True)
class SyncDeps:
    store: OfferStore
    fetch_text: FetchText
    sleep: Sleep
    log: Log
    now: Now
    owner: str
    """Unique id of this process (lock owner)."""


@dataclass(frozen=True)
class LockedReport:
    status: Literal["locked"] = "locked"


@dataclass(frozen=True)
class PassReport:
    status: Literal["done", "stopped"]
    sitemap_offers: int
    removed_from_sitemap: int
    removal_blocked: bool
    to_fetch: int
    remaining: int
    """Pages left for the next passes (to_fetch beyond max_pages_per_pass)."""
    crawl: CrawlResult


SyncReport = LockedReport | PassReport


async def run_sync(deps: SyncDeps, options: SyncOptions, stop: asyncio.Event) -> SyncReport:
    """One sync pass: sitemap -> remove missing offers -> fetch up to max_pages_per_pass new pages (newest first).

    Safe to stop at any time; the next pass continues where this one ended.
    """
    store, log, now = deps.store, deps.log, deps.now

    def hold_lock() -> bool:
        return store.try_acquire_lock(SYNC_LOCK, deps.owner, options.lock_ttl_ms, int(now().timestamp() * 1000))

    if not hold_lock():
        log("another process is syncing; skipping")
        return LockedReport()

    try:
        entries = await fetch_sitemap_entries(options.sitemap_url, deps.fetch_text)
        diff = diff_sitemap(entries, store.ids(), store.expired_ids(), options.min_sitemap_ratio)
        if not diff.removal_allowed:
            log(f"sitemap has only {len(entries)} offers vs {store.count()} stored; removals skipped")
        removed = store.remove(diff.to_remove)
        store.forget_expired(diff.to_forget)
        store.set_meta(META_LAST_SITEMAP_AT, iso_timestamp(now()))
        store.set_meta(META_SITEMAP_OFFERS, str(len(entries)))
        batch = diff.to_fetch[: options.max_pages_per_pass]
        remaining = len(diff.to_fetch) - len(batch)
        log(
            f"sitemap: {len(entries)} offers, removed {removed}, expired skipped {diff.skipped_expired}, "
            f"to fetch {len(diff.to_fetch)} (this pass {len(batch)})"
        )

        crawl_deps = CrawlDeps(
            store=store, fetch_text=deps.fetch_text, sleep=deps.sleep, log=log, now=now, heartbeat=hold_lock
        )
        crawl = await crawl_offers(batch, crawl_deps, options.crawl, stop)
        # "Completed" = the database caught up with the whole sitemap with zero failed pages.
        if not crawl.stopped and remaining == 0 and crawl.failed == 0:
            store.set_meta(META_LAST_COMPLETED_AT, iso_timestamp(now()))

        return PassReport(
            status="stopped" if crawl.stopped else "done",
            sitemap_offers=len(entries),
            removed_from_sitemap=removed,
            removal_blocked=not diff.removal_allowed,
            to_fetch=len(diff.to_fetch),
            remaining=remaining,
            crawl=crawl,
        )
    finally:
        store.release_lock(SYNC_LOCK, deps.owner)


@dataclass(frozen=True)
class SyncLoop:
    stop: Callable[[], Awaitable[None]]
    """Stops the loop and waits until it has ended (the lock is released on the way out)."""


def start_sync_loop(
    run: Callable[[asyncio.Event], Awaitable[SyncReport]],
    interval_ms: float,
    backlog_pause_ms: float,
    lock_retry_ms: float,
    sleep: Sleep,
    log: Log,
) -> SyncLoop:
    """Runs sync now, then again after each pass ends (shortly while there is a backlog), until stopped.

    Must be called with a running event loop.
    """
    stop_event = asyncio.Event()

    async def loop() -> None:
        while not stop_event.is_set():
            wait_ms = interval_ms
            try:
                report = await run(stop_event)
                if isinstance(report, LockedReport):
                    wait_ms = lock_retry_ms
                elif report.status == "done" and (report.remaining > 0 or report.crawl.failed > 0):
                    wait_ms = backlog_pause_ms
            except Exception as error:
                log(f"sync failed: {error}")
            await sleep(wait_ms, stop_event)

    task = asyncio.create_task(loop())

    async def stop() -> None:
        stop_event.set()
        task.cancel()  # also interrupts a page request in flight
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return SyncLoop(stop=stop)
