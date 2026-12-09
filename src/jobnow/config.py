"""Settings: environment variables (all optional, same names as the Node version) and fixed constants."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Annotated, Any, Final
from urllib.parse import urljoin

from pydantic import AnyHttpUrl, BaseModel, BeforeValidator, ConfigDict, Field

from jobnow.model import NonEmpty
from jobnow.util.numbers import js_number_from_text

SERVER_NAME: Final = "jobnow-python"

MINUTE_MS: Final = 60 * 1000
HOUR_MS: Final = 60 * MINUTE_MS


def _default_data_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "pyproject.toml").is_file():
        return repo_root / ".data"
    return Path.home() / ".jobnow"


DATA_DIR: Final = _default_data_dir()
"""Personal data and the offer database: <repo>/.data in checkouts, ~/.jobnow in installed wheels."""

SITEMAP_PATH: Final = "/sitemap.xml"
MIN_SITEMAP_RATIO: Final = 0.5
LOCK_TTL_MS: Final = 10 * MINUTE_MS
MAX_PAGE_RETRIES: Final = 5
PROGRESS_EVERY_PAGES: Final = 100
BACKLOG_PAUSE_MS: Final = 30 * 1000


TRUE_WORDS: Final = frozenset({"true", "1", "yes", "on", "y", "enabled"})
FALSE_WORDS: Final = frozenset({"false", "0", "no", "off", "n", "disabled"})


def string_bool(value: Any) -> Any:
    """The words zod's z.stringbool() accepts, in any letter case."""
    if not isinstance(value, str):
        return value
    word = value.lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise ValueError(f"expected one of {', '.join(sorted(TRUE_WORDS | FALSE_WORDS))}")


def js_number(value: Any) -> Any:
    """Text read as zod's z.coerce.number() reads it (JavaScript's Number()); it must give a finite number.
    Whole numbers come back as int."""
    if not isinstance(value, str):
        return value
    number = js_number_from_text(value)
    if math.isnan(number):
        raise ValueError("expected a number")
    if math.isinf(number):
        raise ValueError("expected a finite number")
    return int(number) if number.is_integer() else number


StringBool = Annotated[bool, BeforeValidator(string_bool)]
Number = Annotated[float, BeforeValidator(js_number)]
Integer = Annotated[int, BeforeValidator(js_number)]


class Env(BaseModel):
    """Environment variables, read the way the Node version reads them. Empty text values are errors."""

    model_config = ConfigDict(extra="ignore", strict=True)

    # HTTP
    USER_AGENT: NonEmpty | None = None
    REQUEST_TIMEOUT_MS: Integer = Field(default=15_000, gt=0)
    # Local copy of Eldorado
    ELDORADO_BASE_URL: AnyHttpUrl = AnyHttpUrl("https://czyjesteldorado.pl")
    DB_PATH: NonEmpty | None = None
    SYNC_ENABLED: StringBool = True
    SYNC_INTERVAL_HOURS: Number = Field(default=1, gt=0)
    MAX_PAGES_PER_PASS: Integer = Field(default=500, gt=0)
    PAGE_DELAY_MS: Integer = Field(default=1500, ge=0)
    RETRY_BACKOFF_MS: Integer = Field(default=30_000, gt=0)
    # CV generator
    PROFILE_PATH: NonEmpty | None = None
    CV_OUTPUT_DIR: NonEmpty | None = None
    BROWSER_PATH: NonEmpty | None = None
    # Application tracking
    APPLICATIONS_PATH: NonEmpty | None = None
    # REST API
    API_HOST: NonEmpty = "127.0.0.1"
    API_PORT: Integer = Field(default=8000, ge=1, le=65535)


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
