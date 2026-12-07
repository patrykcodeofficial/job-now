import asyncio
import time
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import Field, ValidationError

from jobnow.config import load_config
from jobnow.model import Model
from jobnow.util.numbers import round_half_up
from jobnow.util.sleep import sleep
from jobnow.util.time import iso_timestamp


def test_iso_timestamp_matches_javascript_to_iso_string() -> None:
    assert iso_timestamp(datetime(2026, 12, 4, 11, 33, 43, tzinfo=UTC)) == "2026-12-04T11:33:43.000Z"
    warsaw = timezone(timedelta(hours=1))
    assert iso_timestamp(datetime(2026, 12, 4, 12, 0, 0, 123_999, tzinfo=warsaw)) == "2026-12-04T11:00:00.123Z"


def test_round_half_up_rounds_halves_up_like_javascript() -> None:
    assert round_half_up(0.5) == 1
    assert round_half_up(2.5) == 3  # round() would give 2
    assert round_half_up(0.125, 2) == 0.13


async def test_sleep_returns_early_once_stopped() -> None:
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.01, stop.set)
    started = time.monotonic()
    await sleep(10_000, stop)
    assert time.monotonic() - started < 1


class Example(Model):
    offer_id: int
    nullable_note: str | None
    optional_hint: str | None = None
    tags: list[str] = Field(default_factory=list)


def test_model_uses_camel_case_and_leaves_out_absent_optionals() -> None:
    example = Example.model_validate({"offerId": 1, "nullableNote": None})
    assert example.model_dump() == {"offerId": 1, "nullableNote": None, "tags": []}
    assert Example(offer_id=1, nullable_note="x", optional_hint="y").model_dump()["optionalHint"] == "y"


def test_config_defaults_and_env_overrides() -> None:
    config = load_config({})
    assert config.sync.enabled
    assert config.sync.sitemap_url == "https://czyjesteldorado.pl/sitemap.xml"
    assert config.sync.interval_ms == 3_600_000
    assert config.user_agent.startswith("jobnow-python/")
    assert config.db_path.name == "jobnow.sqlite"

    custom = load_config({"SYNC_ENABLED": "false", "PAGE_DELAY_MS": "0", "DB_PATH": "x.sqlite"})
    assert not custom.sync.enabled
    assert custom.sync.crawl.page_delay_ms == 0
    assert str(custom.db_path) == "x.sqlite"


@pytest.mark.parametrize(
    ("value", "enabled"),
    [
        ("false", False),
        ("OFF", False),
        ("n", False),
        ("disabled", False),
        ("1", True),
        ("Yes", True),
        ("enabled", True),
    ],
)
def test_sync_enabled_takes_the_same_words_as_the_node_version(value: str, enabled: bool) -> None:
    assert load_config({"SYNC_ENABLED": value}).sync.enabled is enabled


@pytest.mark.parametrize(("value", "delay"), [("", 0), (" 250 ", 250), ("0x10", 16), ("1e3", 1000), ("5.0", 5)])
def test_numbers_are_read_like_javascript_reads_them(value: str, delay: int) -> None:
    assert load_config({"PAGE_DELAY_MS": value}).sync.crawl.page_delay_ms == delay


@pytest.mark.parametrize(
    "env",
    [
        {"SYNC_ENABLED": "t"},
        {"SYNC_ENABLED": ""},
        {"PAGE_DELAY_MS": "1.5"},
        {"PAGE_DELAY_MS": "Infinity"},
        {"DB_PATH": ""},
    ],
)
def test_rejects_the_values_the_node_version_rejects(env: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        load_config(env)
