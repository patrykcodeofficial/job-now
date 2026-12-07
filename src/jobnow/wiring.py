"""Builds the services from the config. Shared by both entry points: main.py (MCP) and api.py (REST)."""

import os
import uuid
from dataclasses import dataclass

from jobnow.applications.application_store import ApplicationStore
from jobnow.applications.mark_applied import MarkApplied, create_mark_applied
from jobnow.config import Config
from jobnow.cv.match_jobs import MatchJobs, create_match_jobs
from jobnow.cv.pdf import create_pdf_renderer
from jobnow.cv.profile import ReadProfile, create_profile_reader
from jobnow.cv.render_cv import RenderCv, create_render_cv
from jobnow.db.offer_store import OfferStore
from jobnow.http.fetch_text import FetchText
from jobnow.jobs.get_job import GetJob, create_get_job
from jobnow.jobs.search import SearchJobs, create_job_search
from jobnow.sync.sync import SyncDeps, SyncLoop, SyncOptions, run_sync, start_sync_loop
from jobnow.util.log import create_log
from jobnow.util.sleep import sleep
from jobnow.util.time import utc_now


@dataclass(frozen=True)
class Services:
    search_jobs: SearchJobs
    get_job: GetJob
    match_jobs: MatchJobs
    read_profile: ReadProfile
    render_cv: RenderCv
    mark_applied: MarkApplied
    applications: ApplicationStore


def create_services(config: Config, store: OfferStore, applications: ApplicationStore) -> Services:
    get_job = create_get_job(store)
    return Services(
        search_jobs=create_job_search(store),
        get_job=get_job,
        match_jobs=create_match_jobs(store, applications),
        read_profile=create_profile_reader(config.profile_path),
        render_cv=create_render_cv(get_job, create_pdf_renderer(config.browser_path), config.cv_output_dir, utc_now),
        mark_applied=create_mark_applied(store, applications, utc_now),
        applications=applications,
    )


def start_sync(config: Config, store: OfferStore, fetch_text: FetchText) -> SyncLoop:
    """Background sync with Eldorado. Must be called with a running event loop."""
    log = create_log("sync")
    deps = SyncDeps(
        store=store,
        fetch_text=fetch_text,
        sleep=sleep,
        log=log,
        now=utc_now,
        owner=f"{os.getpid()}-{uuid.uuid4()}",
    )
    options = SyncOptions(
        sitemap_url=config.sync.sitemap_url,
        min_sitemap_ratio=config.sync.min_sitemap_ratio,
        lock_ttl_ms=config.sync.lock_ttl_ms,
        max_pages_per_pass=config.sync.max_pages_per_pass,
        crawl=config.sync.crawl,
    )
    return start_sync_loop(
        run=lambda stop: run_sync(deps, options, stop),
        interval_ms=config.sync.interval_ms,
        backlog_pause_ms=config.sync.backlog_pause_ms,
        lock_retry_ms=config.sync.lock_ttl_ms,
        sleep=sleep,
        log=log,
    )
