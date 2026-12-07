"""Settings: environment variables (all optional, same names as the Node version) and fixed constants."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Final
from urllib.parse import urljoin

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, NonNegativeInt, PositiveFloat, PositiveInt

from jobnow.model import NonEmpty

SERVER_NAME: Final = "jobnow-python"

MINUTE_MS: Final = 60 * 1000
HOUR_MS: Final = 60 * MINUTE_MS

DATA_DIR: Final = Path(__file__).resolve().parents[2] / ".data"
"""Personal data and the offer database: <repo>/.data, kept out of git."""

SITEMAP_PATH: Final = "/sitemap.xml"
MIN_SITEMAP_RATIO: Final = 0.5
LOCK_TTL_MS: Final = 10 * MINUTE_MS
MAX_PAGE_RETRIES: Final = 5
PROGRESS_EVERY_PAGES: Final = 100
BACKLOG_PAUSE_MS: Final = 30 * 1000


class Env(BaseModel):
    """Environment variables. Empty values are errors, like in the Node version."""

    model_config = ConfigDict(extra="ignore")

    # HTTP
    USER_AGENT: NonEmpty | None = None
    REQUEST_TIMEOUT_MS: PositiveInt = 15_000
    # Local copy of Eldorado
    ELDORADO_BASE_URL: AnyHttpUrl = AnyHttpUrl("https://czyjesteldorado.pl")
    DB_PATH: NonEmpty | None = None
    SYNC_ENABLED: bool = True
    SYNC_INTERVAL_HOURS: PositiveFloat = 1
    MAX_PAGES_PER_PASS: PositiveInt = 500
    PAGE_DELAY_MS: NonNegativeInt = 1500
    RETRY_BACKOFF_MS: PositiveInt = 30_000
    # CV generator
    PROFILE_PATH: NonEmpty | None = None
    CV_OUTPUT_DIR: NonEmpty | None = None
    BROWSER_PATH: NonEmpty | None = None
    # Application tracking
    APPLICATIONS_PATH: NonEmpty | None = None
    # REST API
    API_HOST: NonEmpty = "127.0.0.1"
    API_PORT: int = Field(default=8000, ge=1, le=65535)


@dataclass(frozen=True)
class CrawlOptions:
    page_delay_ms: int
    """Pause before every page request."""
    retry_backoff_ms: int
    """Wait after 429 / 5xx / network error when the server gives no Retry-After."""
    max_retries: int
    """Retries per page before giving up on it (it is retried on the next sync)."""
    progress_every: int
    """Log progress every N pages."""


@dataclass(frozen=True)
class SyncConfig:
    enabled: bool
    sitemap_url: str
    interval_ms: float
    backlog_pause_ms: int
    """Pause between passes while pages are still waiting to be fetched."""
    max_pages_per_pass: int
    min_sitemap_ratio: float
    """Skip removals when the sitemap shrinks below this fraction of stored offers."""
    lock_ttl_ms: int
    """Cross-process lock lease; must exceed the longest gap between pages (retries included)."""
    crawl: CrawlOptions


@dataclass(frozen=True)
class Config:
    name: str
    version: str
    user_agent: str
    request_timeout_ms: int
    db_path: Path
    profile_path: Path
    """Candidate profile (personal data, kept out of git under .data/)."""
    cv_output_dir: Path
    """Where render_cv writes PDF and HTML files."""
    browser_path: str | None
    """Chrome/Edge executable for PDFs; None = look in the usual install paths."""
    applications_path: Path
    """Offers the user applied to (personal data, separate from the rebuildable offer database)."""
    api_host: str
    api_port: int
    sync: SyncConfig


def server_version() -> str:
    try:
        return package_version(SERVER_NAME)
    except PackageNotFoundError:
        return "0.0.0"


def load_config(env: Mapping[str, str] | None = None) -> Config:
    parsed = Env.model_validate(dict(os.environ if env is None else env))
    version = server_version()
    return Config(
        name=SERVER_NAME,
        version=version,
        user_agent=parsed.USER_AGENT or f"{SERVER_NAME}/{version} (personal job search tool)",
        request_timeout_ms=parsed.REQUEST_TIMEOUT_MS,
        db_path=Path(parsed.DB_PATH) if parsed.DB_PATH else DATA_DIR / "jobnow.sqlite",
        profile_path=Path(parsed.PROFILE_PATH) if parsed.PROFILE_PATH else DATA_DIR / "profile.json",
        cv_output_dir=Path(parsed.CV_OUTPUT_DIR) if parsed.CV_OUTPUT_DIR else DATA_DIR / "cv",
        browser_path=parsed.BROWSER_PATH,
        applications_path=(
            Path(parsed.APPLICATIONS_PATH) if parsed.APPLICATIONS_PATH else DATA_DIR / "applications.json"
        ),
        api_host=parsed.API_HOST,
        api_port=parsed.API_PORT,
        sync=SyncConfig(
            enabled=parsed.SYNC_ENABLED,
            sitemap_url=urljoin(str(parsed.ELDORADO_BASE_URL), SITEMAP_PATH),
            interval_ms=parsed.SYNC_INTERVAL_HOURS * HOUR_MS,
            backlog_pause_ms=BACKLOG_PAUSE_MS,
            max_pages_per_pass=parsed.MAX_PAGES_PER_PASS,
            min_sitemap_ratio=MIN_SITEMAP_RATIO,
            lock_ttl_ms=LOCK_TTL_MS,
            crawl=CrawlOptions(
                page_delay_ms=parsed.PAGE_DELAY_MS,
                retry_backoff_ms=parsed.RETRY_BACKOFF_MS,
                max_retries=MAX_PAGE_RETRIES,
                progress_every=PROGRESS_EVERY_PAGES,
            ),
        ),
    )
