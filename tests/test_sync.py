import asyncio
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from jobnow.config import CrawlOptions
from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.http.fetch_text import FetchText, HttpError
from jobnow.jobs.offer import Offer
from jobnow.sources.eldorado.sitemap import SitemapEntry
from jobnow.sync.crawl import CrawlDeps, CrawlResult, crawl_offers
from jobnow.sync.meta import META_LAST_COMPLETED_AT, META_LAST_SITEMAP_AT, META_SITEMAP_OFFERS, SYNC_LOCK
from jobnow.sync.sync import LockedReport, PassReport, SyncDeps, SyncOptions, SyncReport, run_sync, start_sync_loop
from tests.helpers import fixture

BASE = "https://czyjesteldorado.pl"
ALLEGRO = SitemapEntry(
    id=495509, url=f"{BASE}/praca/495509-junior-frontend-engineer-react-allegro", lastmod="2026-12-04"
)
ITMATCH = SitemapEntry(id=382232, url=f"{BASE}/praca/382232-react-native-fe-developer-it-match", lastmod="2026-12-05")
GONE = SitemapEntry(id=111, url=f"{BASE}/praca/111-gone", lastmod="2026-12-05")  # no page -> 404
PAGES = {
    ALLEGRO.url: fixture("offer-page-allegro.html"),
    ITMATCH.url: fixture("offer-page-no-salary.html"),
}
SITEMAP_INDEX = f"<sitemapindex><sitemap><loc>{BASE}/sitemap/jobs/1.xml</loc></sitemap></sitemapindex>"

CRAWL_OPTIONS = CrawlOptions(page_delay_ms=0, retry_backoff_ms=10, max_retries=2, progress_every=100)
SYNC_OPTIONS = SyncOptions(
    sitemap_url=f"{BASE}/sitemap.xml",
    min_sitemap_ratio=0.5,
    lock_ttl_ms=60_000,
    max_pages_per_pass=100,
    crawl=CRAWL_OPTIONS,
)
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)


def now() -> datetime:
    return NOW


async def no_sleep(_ms: float, _stop: asyncio.Event) -> None:
    return None


def jobs_sitemap(entries: Sequence[SitemapEntry]) -> str:
    urls = "".join(f"<url><loc>{e.url}</loc><lastmod>{e.lastmod}</lastmod></url>" for e in entries)
    return f"<urlset>{urls}</urlset>"


def fail(status: int, retry_after_ms: float | None = None) -> Callable[[], None]:
    def raise_error() -> None:
        raise HttpError(status, "x", retry_after_ms)

    return raise_error


@dataclass
class FakeFetch:
    """Fake HTTP: sitemap + pages from fixtures; `overrides` can raise errors per URL."""

    sitemap_entries: Sequence[SitemapEntry] = ()
    overrides: dict[str, list[Callable[[], None]]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    async def __call__(self, url: str) -> str:
        self.calls.append(url)
        queued = self.overrides.get(url, [])
        if queued:
            queued.pop(0)()
        if url.endswith("/sitemap.xml"):
            return SITEMAP_INDEX
        if "/sitemap/jobs/" in url:
            return jobs_sitemap(self.sitemap_entries)
        if url not in PAGES:
            raise HttpError(404, url)
        return PAGES[url]


def stored_offer(offer_id: int, lastmod: str) -> Offer:
    return Offer.model_validate(
        {
            "id": offer_id,
            "slug": f"{offer_id}-old",
            "url": f"{BASE}/praca/{offer_id}-old",
            "title": "Old",
            "company": "Old Co",
            "seniority": None,
            "work_modes": [],
            "workload_types": [],
            "contract_types": [],
            "cities": [],
            "keywords": [],
            "roles": [],
            "categories": [],
            "salaries": [],
            "posted_at": None,
            "is_expired": False,
            "source": None,
            "description": None,
            "details_source": "page_data",
            "sitemap_lastmod": lastmod,
            "fetched_at": "2026-12-01T00:00:00.000Z",
        }
    )


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    yield s
    s.close()


def sync_deps(store: OfferStore, fetch_text: FetchText) -> SyncDeps:
    return SyncDeps(store=store, fetch_text=fetch_text, sleep=no_sleep, log=lambda _m: None, now=now, owner="me")


async def sync(store: OfferStore, fetch_text: FetchText, options: SyncOptions = SYNC_OPTIONS) -> SyncReport:
    return await run_sync(sync_deps(store, fetch_text), options, asyncio.Event())


def as_pass(report: SyncReport) -> PassReport:
    assert isinstance(report, PassReport)
    return report


# --- run_sync ---


async def test_first_run_downloads_all_sitemap_offers(store: OfferStore) -> None:
    report = as_pass(await sync(store, FakeFetch([ALLEGRO, ITMATCH])))

    assert (report.status, report.sitemap_offers, report.to_fetch) == ("done", 2, 2)
    assert (report.crawl.saved, report.crawl.failed) == (2, 0)
    assert (allegro := store.get(ALLEGRO.id)) is not None
    assert allegro.company == "Allegro"
    assert (itmatch := store.get(ITMATCH.id)) is not None
    assert itmatch.company == "IT MATCH"
    assert store.get_meta(META_SITEMAP_OFFERS) == "2"
    assert store.get_meta(META_LAST_COMPLETED_AT) == "2026-12-07T12:00:00.000Z"


async def test_remembers_expired_and_gone_offers_and_does_not_download_them_again(store: OfferStore) -> None:
    logs: list[str] = []
    expired_page = PAGES[ALLEGRO.url].replace('isExpired\\":false', 'isExpired\\":true')
    fetch = FakeFetch([ALLEGRO, ITMATCH, GONE])

    async def pages(url: str) -> str:
        return expired_page if url == ALLEGRO.url else await fetch(url)

    deps = SyncDeps(store=store, fetch_text=pages, sleep=no_sleep, log=logs.append, now=now, owner="me")
    first = as_pass(await run_sync(deps, SYNC_OPTIONS, asyncio.Event()))
    assert (first.to_fetch, first.crawl.saved, first.crawl.removed) == (3, 1, 2)
    assert store.expired_ids() == {ALLEGRO.id, GONE.id}

    fetch.calls.clear()
    second = as_pass(await run_sync(deps, SYNC_OPTIONS, asyncio.Event()))
    assert (second.to_fetch, second.crawl.saved, second.crawl.removed) == (0, 0, 0)
    assert [url for url in fetch.calls if "/praca/" in url] == []
    assert "sitemap: 3 offers, removed 0, expired skipped 2, to fetch 0 (this pass 0)" in logs

    await sync(store, FakeFetch([ITMATCH, GONE]))
    assert store.expired_ids() == {GONE.id}  # gone from the sitemap -> forgotten


async def test_next_run_fetches_only_new_offers_and_removes_missing_ones(store: OfferStore) -> None:
    store.upsert(stored_offer(ALLEGRO.id, "2026-12-01"))  # stored; lastmod changed -> still not refetched
    store.upsert(stored_offer(111, "2026-12-01"))  # gone from sitemap -> removed

    fetch = FakeFetch([ALLEGRO, ITMATCH])  # ITMATCH is new
    report = as_pass(await sync(store, fetch))

    assert (report.status, report.removed_from_sitemap, report.to_fetch) == ("done", 1, 1)
    assert ALLEGRO.url not in fetch.calls
    assert (allegro := store.get(ALLEGRO.id)) is not None
    assert allegro.title == "Old"
    assert (itmatch := store.get(ITMATCH.id)) is not None
    assert itmatch.company == "IT MATCH"
    assert store.get(111) is None


async def test_skips_when_another_process_holds_the_lock(store: OfferStore) -> None:
    store.try_acquire_lock(SYNC_LOCK, "other", 60_000, NOW_MS)
    fetch = FakeFetch([ALLEGRO])

    assert await sync(store, fetch) == LockedReport()
    assert fetch.calls == []


async def test_fetches_at_most_max_pages_per_pass_newest_first(store: OfferStore) -> None:
    fetch = FakeFetch([ALLEGRO, ITMATCH])
    options = replace(SYNC_OPTIONS, max_pages_per_pass=1)

    first = as_pass(await sync(store, fetch, options))
    assert (first.status, first.to_fetch, first.remaining, first.crawl.saved) == ("done", 2, 1, 1)
    assert store.get(ALLEGRO.id) is not None  # 495509 > 382232: newer id goes first
    assert store.get_meta(META_LAST_COMPLETED_AT) is None
    assert store.get_meta(META_LAST_SITEMAP_AT) == "2026-12-07T12:00:00.000Z"

    second = as_pass(await sync(store, fetch, options))
    assert (second.status, second.to_fetch, second.remaining, second.crawl.saved) == ("done", 1, 0, 1)
    assert store.get_meta(META_LAST_COMPLETED_AT) == "2026-12-07T12:00:00.000Z"


async def test_releases_the_lock_after_a_run(store: OfferStore) -> None:
    await sync(store, FakeFetch([ALLEGRO]))
    assert store.try_acquire_lock(SYNC_LOCK, "other", 60_000, NOW_MS)


# --- crawl_offers ---


async def crawl(
    store: OfferStore,
    fetch_text: FetchText,
    entries: Sequence[SitemapEntry] = (ALLEGRO,),
    stop: asyncio.Event | None = None,
    waits: list[float] | None = None,
) -> CrawlResult:
    recorded = [] if waits is None else waits

    async def record_sleep(ms: float, _stop: asyncio.Event) -> None:
        recorded.append(ms)

    deps = CrawlDeps(store=store, fetch_text=fetch_text, sleep=record_sleep, log=lambda _m: None, now=now)
    return await crawl_offers(entries, deps, CRAWL_OPTIONS, stop or asyncio.Event())


async def test_retries_after_429_honouring_retry_after(store: OfferStore) -> None:
    waits: list[float] = []
    fetch = FakeFetch(overrides={ALLEGRO.url: [fail(429, 5000), fail(503)]})
    result = await crawl(store, fetch, waits=waits)

    assert (result.saved, result.failed) == (1, 0)
    assert waits == [0, 5000, 0, 10, 0]  # delay, Retry-After, delay, backoff, delay


async def test_logs_retries_the_way_the_node_version_does(store: OfferStore) -> None:
    logs: list[str] = []

    async def no_sleep(_ms: float, _stop: asyncio.Event) -> None:
        pass

    fetch = FakeFetch(overrides={ALLEGRO.url: [fail(429, 1500)]})
    deps = CrawlDeps(store=store, fetch_text=fetch, sleep=no_sleep, log=logs.append, now=now)
    await crawl_offers([ALLEGRO], deps, CRAWL_OPTIONS, asyncio.Event())

    assert logs[0] == f"page {ALLEGRO.id}: Error: HTTP 429 for x; retry 1/2 in 1500ms"


async def test_gives_up_on_a_page_after_max_retries_and_continues(store: OfferStore) -> None:
    fetch = FakeFetch(overrides={ALLEGRO.url: [fail(429), fail(429), fail(429)]})
    result = await crawl(store, fetch, [ALLEGRO, ITMATCH])

    assert (result.saved, result.failed) == (1, 1)
    assert store.get(ITMATCH.id) is not None


async def test_removes_offers_whose_page_is_gone(store: OfferStore) -> None:
    store.upsert(stored_offer(ALLEGRO.id, "2026-12-04"))
    fetch = FakeFetch(overrides={ALLEGRO.url: [fail(404)]})

    assert (await crawl(store, fetch)).removed == 1
    assert store.get(ALLEGRO.id) is None
    assert store.expired_ids() == {ALLEGRO.id}


async def test_does_not_retry_parse_errors(store: OfferStore) -> None:
    async def fetch_text(_url: str) -> str:
        return "<html>no data</html>"

    result = await crawl(store, fetch_text)
    assert (result.failed, result.saved) == (1, 0)


async def test_stops_when_stopped(store: OfferStore) -> None:
    stop = asyncio.Event()
    stop.set()
    fetch = FakeFetch()

    result = await crawl(store, fetch, [ALLEGRO, ITMATCH], stop)
    assert (result.stopped, result.saved) == (True, 0)
    assert fetch.calls == []


# --- start_sync_loop ---


def done_pass(remaining: int) -> PassReport:
    return PassReport(
        status="done",
        sitemap_offers=2,
        removed_from_sitemap=0,
        removal_blocked=False,
        to_fetch=remaining + 1,
        remaining=remaining,
        crawl=CrawlResult(saved=1),
    )


async def test_loop_waits_lock_retry_backlog_pause_or_interval_and_stops_cleanly() -> None:
    waits: list[float] = []
    reports: list[SyncReport] = [LockedReport(), done_pass(5), done_pass(0)]
    runs = 0
    third_pause = asyncio.Event()

    async def run(_stop: asyncio.Event) -> SyncReport:
        nonlocal runs
        runs += 1
        return reports.pop(0) if reports else done_pass(0)

    async def fake_sleep(ms: float, stop: asyncio.Event) -> None:
        waits.append(ms)
        if len(waits) == 3:  # stop during the 3rd pause
            stop.set()
            third_pause.set()
        await asyncio.sleep(0)

    loop = start_sync_loop(
        run, interval_ms=1000, backlog_pause_ms=20, lock_retry_ms=50, sleep=fake_sleep, log=lambda _m: None
    )
    await asyncio.wait_for(third_pause.wait(), timeout=1)
    await loop.stop()

    assert runs == 3
    assert waits == [50, 20, 1000]  # locked -> lock retry, backlog -> short pause, caught up -> interval
