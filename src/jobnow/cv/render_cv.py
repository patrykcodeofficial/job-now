import asyncio
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Final

from jobnow.cv.pdf import RenderPdf
from jobnow.cv.profile import Profile
from jobnow.cv.tailored import TailoredCv, apply_tailored, validate_tailored
from jobnow.cv.template import render_cv_html
from jobnow.cv.types import RenderCvResult
from jobnow.errors import NotFoundError, UserError
from jobnow.jobs.get_job import GetJob
from jobnow.jobs.search_tokens import normalize_text
from jobnow.util.numbers import round_half_up
from jobnow.util.time import Now, local_date

RenderCv = Callable[[Profile, TailoredCv], Awaitable[RenderCvResult]]
"""Raises NotFoundError / UserError for problems the AI client should fix (unknown offer, rule breaks)."""

MAX_SLUG_LENGTH: Final = 40
FALLBACK_SLUG: Final = "company"


def slugify(text: str) -> str:
    """ "Firma Łódź Sp. z o.o." -> "firma-lodz-sp-z-o-o" """
    slug = re.sub(r"[^a-z0-9]+", "-", normalize_text(text))[:MAX_SLUG_LENGTH].strip("-")
    return slug or FALLBACK_SLUG


def write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def create_render_cv(get_job: GetJob, render_pdf: RenderPdf, output_dir: Path, now: Now) -> RenderCv:
    """Checks the CV against the profile, then writes `<date>-<company>-<offerId>.html` and `.pdf`."""

    async def render_cv(profile: Profile, cv: TailoredCv) -> RenderCvResult:
        offer = get_job(cv.offer_id)
        if offer is None:
            raise NotFoundError(f"Offer {cv.offer_id} not found: it may have expired or not been synced yet.")
        problems = validate_tailored(profile, cv)
        if problems:
            raise UserError(
                "The CV does not match the profile. Fix every point and call render_cv again:\n- "
                + "\n- ".join(problems)
            )

        html = render_cv_html(apply_tailored(profile, cv))
        base = output_dir / f"{local_date(now())}-{slugify(offer.company)}-{offer.id}"
        html_path = base.with_name(f"{base.name}.html")
        pdf_path = base.with_name(f"{base.name}.pdf")
        await asyncio.to_thread(write_file, html_path, html.encode())
        try:
            result = await render_pdf(html)
        except Exception as error:
            raise RuntimeError(f"{error} The HTML version is at {html_path}.") from error
        await asyncio.to_thread(write_file, pdf_path, result.pdf)

        fit = result.fit
        percent_too_long = max(1, int(round_half_up((fit.page_fill - 1) * 100)))
        return RenderCvResult(
            pdf_path=str(pdf_path),
            html_path=str(html_path),
            fits_one_page=fit.fits_one_page,
            page_fill=fit.page_fill,
            hint=None
            if fit.fits_one_page
            else f"About {percent_too_long}% longer than one A4 page. Shorten the summary, drop the least "
            "relevant highlights or projects, then call render_cv again.",
        )

    return render_cv
