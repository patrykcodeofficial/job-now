import os
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

from playwright.async_api import async_playwright

from jobnow.cv.template import PAGE, Page
from jobnow.util.numbers import round_half_up


@dataclass(frozen=True)
class PageFit:
    fits_one_page: bool
    page_fill: float
    """Content height / printable height of one page; above 1 = longer than one page."""


@dataclass(frozen=True)
class PdfResult:
    pdf: bytes
    fit: PageFit


RenderPdf = Callable[[str], Awaitable[PdfResult]]

BROWSER_CANDIDATES: Final[dict[str, tuple[str, ...]]] = {
    "win32": (
        "C:/Program Files/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    ),
    "linux": (
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/snap/bin/chromium",
        "/usr/bin/microsoft-edge",
    ),
    "darwin": (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ),
}
"""Installed browsers we can drive; no browser is ever downloaded."""

MM_PER_INCH: Final = 25.4
CSS_PX_PER_INCH: Final = 96


def mm_to_px(mm: float) -> float:
    return mm / MM_PER_INCH * CSS_PX_PER_INCH


def measure_page_fit(content_height_px: float, page: Page = PAGE) -> PageFit:
    """Content taller than the printable area of one page spills onto a second one."""
    fill = content_height_px / mm_to_px(page.height_mm - 2 * page.margin_mm)
    return PageFit(fits_one_page=fill <= 1, page_fill=round_half_up(fill, 2))


def find_browser(
    configured: str | None,
    platform: str = sys.platform,
    exists: Callable[[str], bool] = os.path.exists,
) -> str:
    """BROWSER_PATH when set, otherwise the first Chrome/Edge found in the usual places."""
    if configured is not None:
        if not exists(configured):
            raise FileNotFoundError(f"BROWSER_PATH points to a missing file: {configured}")
        return configured
    candidates = BROWSER_CANDIDATES.get(platform, ())
    for candidate in candidates:
        if exists(candidate):
            return candidate
    looked_in = ", ".join(candidates) or "nowhere for this OS"
    raise FileNotFoundError(
        f"No Chrome or Edge found to make the PDF (looked in: {looked_in}). "
        "Install one or set BROWSER_PATH to its executable."
    )


def create_pdf_renderer(browser_path: str | None) -> RenderPdf:
    """HTML -> A4 PDF in a headless installed browser, started for each document."""

    async def render_pdf(html: str) -> PdfResult:
        executable = find_browser(browser_path)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(executable_path=executable, headless=True)
            try:
                # Lay the page out at the printable width to measure how tall the content is when printed.
                width = int(round_half_up(mm_to_px(PAGE.width_mm - 2 * PAGE.margin_mm)))
                page = await browser.new_page(viewport={"width": width, "height": 1})
                await page.emulate_media(media="print")
                await page.set_content(html, wait_until="load")
                await page.evaluate("document.fonts.ready.then(() => true)")
                height = float(await page.evaluate("document.body.getBoundingClientRect().height"))
                pdf = await page.pdf(prefer_css_page_size=True, print_background=False, tagged=True)
            finally:
                await browser.close()
        return PdfResult(pdf=pdf, fit=measure_page_fit(height))

    return render_pdf
