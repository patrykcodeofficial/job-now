import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from jobnow.cv.pdf import PageFit, PdfResult, RenderPdf, find_browser, measure_page_fit, mm_to_px
from jobnow.cv.render_cv import create_render_cv, slugify
from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.jobs.get_job import create_get_job
from jobnow.tools.cv import render_cv_tool
from jobnow.tools.registry import create_mcp_server
from tests.helpers import example_profile, make_offer, tailored_cv_input

BASE_NAME = "2026-12-07-lodzka-firma-sp-z-o-o-7"


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    s.upsert(make_offer(id=7, company="Łódzka Firma Sp. z o.o."))
    s.upsert(make_offer(id=8, is_expired=True))
    yield s
    s.close()


def fake_pdf(page_fill: float, inputs: list[str]) -> RenderPdf:
    """No browser in tests: the fake records the HTML and reports the given fit."""

    async def render_pdf(html: str) -> PdfResult:
        inputs.append(html)
        return PdfResult(pdf=b"%PDF-fake", fit=PageFit(fits_one_page=page_fill <= 1, page_fill=page_fill))

    return render_pdf


@asynccontextmanager
async def connect(store: OfferStore, render_pdf: RenderPdf, output_dir: Path) -> AsyncIterator[Client]:
    render_cv = create_render_cv(
        create_get_job(store),
        render_pdf,
        output_dir,
        lambda: datetime(2026, 12, 7, 23, 30),  # local time: still the 7th
    )
    tool = render_cv_tool(render_cv, example_profile)
    async with Client(create_mcp_server("test", "0.0.0", [tool], lambda _m: None)) as client:
        yield client


async def call(client: Client, **overrides: Any) -> CallToolResult:
    return await client.call_tool("render_cv", {**tailored_cv_input(), **overrides})


def text(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


async def test_writes_pdf_and_html_named_after_date_company_and_offer(store: OfferStore, tmp_path: Path) -> None:
    inputs: list[str] = []
    async with connect(store, fake_pdf(0.8, inputs), tmp_path / "cv") as client:
        result = await call(client)

    assert not result.is_error
    base = tmp_path / "cv" / BASE_NAME
    assert result.structured_content == {
        "pdfPath": f"{base}.pdf",
        "htmlPath": f"{base}.html",
        "fitsOnePage": True,
        "pageFill": 0.8,
    }
    assert Path(f"{base}.pdf").read_bytes() == b"%PDF-fake"
    assert Path(f"{base}.html").read_bytes().decode() == inputs[0]
    assert "Jan Kowalski" in inputs[0]


async def test_asks_to_shorten_a_cv_longer_than_one_page(store: OfferStore, tmp_path: Path) -> None:
    async with connect(store, fake_pdf(1.12, []), tmp_path / "cv") as client:
        result = await call(client)
    assert result.structured_content["fitsOnePage"] is False
    assert result.structured_content["pageFill"] == 1.12
    assert "About 12% longer than one A4 page" in result.structured_content["hint"]


async def test_rejects_a_cv_that_adds_to_the_profile_without_writing_files(store: OfferStore, tmp_path: Path) -> None:
    inputs: list[str] = []
    async with connect(store, fake_pdf(0.8, inputs), tmp_path / "cv") as client:
        result = await call(client, skills=[{"name": "Tech", "skills": ["React", "Kubernetes"]}])
    assert result.is_error
    assert re.search(r'does not match the profile[\s\S]*"Kubernetes" is not in the profile', text(result))
    assert inputs == []
    assert not (tmp_path / "cv").exists()


async def test_rejects_unknown_and_expired_offers(store: OfferStore, tmp_path: Path) -> None:
    async with connect(store, fake_pdf(0.8, []), tmp_path / "cv") as client:
        for offer_id in (999, 8):
            result = await call(client, offerId=offer_id)
            assert result.is_error
            assert text(result) == f"Offer {offer_id} not found: it may have expired or not been synced yet."


async def test_keeps_the_html_and_says_where_it_is_when_the_pdf_fails(store: OfferStore, tmp_path: Path) -> None:
    async def no_browser(_html: str) -> PdfResult:
        raise FileNotFoundError("No Chrome or Edge found.")

    async with connect(store, no_browser, tmp_path / "cv") as client:
        result = await call(client)
    assert result.is_error
    assert re.search(r"No Chrome or Edge found\. The HTML version is at .*\.html\.", text(result))
    assert (tmp_path / "cv" / f"{BASE_NAME}.html").exists()


def test_measures_content_against_the_printable_height_of_a4() -> None:
    printable_px = mm_to_px(297 - 2 * 15)
    assert measure_page_fit(printable_px * 0.5) == PageFit(fits_one_page=True, page_fill=0.5)
    assert measure_page_fit(printable_px) == PageFit(fits_one_page=True, page_fill=1)
    assert measure_page_fit(printable_px + 1) == PageFit(fits_one_page=False, page_fill=1)
    assert measure_page_fit(printable_px * 1.25) == PageFit(fits_one_page=False, page_fill=1.25)


def test_uses_browser_path_or_the_first_installed_browser() -> None:
    edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
    installed = {edge, "/opt/chrome"}

    def exists(path: str) -> bool:
        return path in installed

    assert find_browser(None, "win32", exists) == edge
    assert find_browser("/opt/chrome", "linux", exists) == "/opt/chrome"
    with pytest.raises(FileNotFoundError, match="BROWSER_PATH points to a missing file"):
        find_browser("/missing", "linux", exists)
    with pytest.raises(FileNotFoundError, match=r"No Chrome or Edge found[\s\S]*BROWSER_PATH"):
        find_browser(None, "linux", exists)


def test_slugifies_company_names() -> None:
    assert slugify("Łódzka Firma Sp. z o.o.") == "lodzka-firma-sp-z-o-o"
    assert slugify("!!!") == "company"
    assert len(slugify("A" * 60)) == 40
