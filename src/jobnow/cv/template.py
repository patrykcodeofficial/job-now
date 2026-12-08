import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from jobnow.cv.tailored import CvContent, CvLanguage


@dataclass(frozen=True)
class Page:
    width_mm: float = 210
    height_mm: float = 297
    margin_mm: float = 15


PAGE: Final = Page()
"""A4 page and margins; the PDF renderer measures against the same numbers."""

LABELS: Final[dict[CvLanguage, dict[str, str]]] = {
    "pl": {
        "summary": "Podsumowanie",
        "skills": "Umiejętności",
        "experience": "Doświadczenie",
        "projects": "Projekty",
        "education": "Edukacja",
        "languages": "Języki",
        "present": "obecnie",
    },
    "en": {
        "summary": "Summary",
        "skills": "Skills",
        "experience": "Experience",
        "projects": "Projects",
        "education": "Education",
        "languages": "Languages",
        "present": "present",
    },
}

SEPARATOR: Final = " · "
DATE_RANGE: Final = " – "

STYLE: Final = f"""
@page {{ size: A4; margin: {PAGE.margin_mm:g}mm; }}
html {{ font-family: "Segoe UI", Helvetica, Arial, sans-serif; font-size: 10pt; line-height: 1.4; color: #000; }}
body {{ margin: 0; display: flow-root; }}
h1, h2, p, ul {{ margin: 0; }}
a {{ color: inherit; text-decoration: none; }}
h1 {{ font-size: 20pt; font-weight: 600; line-height: 1.2; }}
.headline {{ font-size: 11pt; margin-top: 2pt; }}
.contact {{ color: #555; margin-top: 3pt; }}
.list span {{ white-space: nowrap; }}
h2 {{ font-size: 11pt; font-weight: 600; margin: 11pt 0 4pt; padding-bottom: 2pt; border-bottom: 0.75pt solid #ccc; break-after: avoid; }}
.item + .item {{ margin-top: 6pt; }}
.item {{ break-inside: avoid; }}
.row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12pt; }}
.when {{ color: #555; white-space: nowrap; }}
ul {{ padding-left: 13pt; margin-top: 2pt; }}
li + li {{ margin-top: 1pt; }}
.consent {{ color: #555; font-size: 8pt; margin-top: 12pt; }}
"""  # noqa: E501 (byte for byte the CSS of the Node version)
"""Layout A: one column, black text, gray secondary text and rules, nothing else."""

ESCAPES: Final = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
ESCAPE_RE = re.compile(r"[&<>\"']")


def escape_html(text: str) -> str:
    return ESCAPE_RE.sub(lambda m: ESCAPES[m.group()], text)


def display_url(url: str) -> str:
    """ "https://www.github.com/jan/" -> "github.com/jan" """
    return re.sub(r"/+$", "", re.sub(r"^www\.", "", re.sub(r"^https?://", "", url)))


def month_year(year_month: str) -> str:
    """ "2024-03" -> "03.2024" """
    return f"{year_month[5:7]}.{year_month[0:4]}"


def date_range(start: str, end: str | None, present: str) -> str:
    return f"{month_year(start)}{DATE_RANGE}{present if end is None else month_year(end)}"


def link(href: str, text: str) -> str:
    return f'<a href="{escape_html(href)}">{escape_html(text)}</a>'


def section(title: str, body: str) -> str:
    return f"<section>\n<h2>{escape_html(title)}</h2>\n{body}\n</section>"


def inline_list(html_items: Sequence[str], class_name: str = "list") -> str:
    """ "a · b · c"; lines break only between items, never inside one (e.g. a URL)."""
    return f'<p class="{class_name}">{SEPARATOR.join(f"<span>{i}</span>" for i in html_items)}</p>'


def bullets(items: Sequence[str]) -> str:
    return "" if not items else f"<ul>{''.join(f'<li>{escape_html(i)}</li>' for i in items)}</ul>"


def row(title: str, details: Sequence[str | None], note: str | None) -> str:
    """Bold title, normal details, gray right-aligned note (dates or URL)."""
    rest = ", ".join(d for d in details if d is not None)
    left = f"<p><strong>{escape_html(title)}</strong>{escape_html(f'{SEPARATOR}{rest}') if rest else ''}</p>"
    return f'<div class="row">{left}{"" if note is None else f'<p class="when">{note}</p>'}</div>'


def render_cv_html(cv: CvContent) -> str:
    """Full HTML document of the CV (one A4 page when it is short enough)."""
    label = LABELS[cv.language]
    basics = cv.basics
    contact = [
        *([escape_html(basics.location)] if basics.location else []),
        link(f"mailto:{basics.email}", basics.email),
        *([escape_html(basics.phone)] if basics.phone else []),
        *(link(item.url, display_url(item.url)) for item in basics.links),
    ]

    def dates(start: str, end: str | None) -> str:
        return escape_html(date_range(start, end, label["present"]))

    sections = [
        section(label["summary"], f"<p>{escape_html(cv.summary)}</p>"),
        section(
            label["skills"],
            "\n".join(
                f"<p><strong>{escape_html(g.name)}:</strong> {escape_html(', '.join(g.skills))}</p>" for g in cv.skills
            ),
        ),
    ]
    if cv.experience:
        items = [
            f'<div class="item">'
            f"{row(job.role, [job.company, job.location], dates(job.start, job.end))}"
            f"{bullets(job.highlights)}</div>"
            for job in cv.experience
        ]
        sections.append(section(label["experience"], "\n".join(items)))
    if cv.projects:
        items = [
            f'<div class="item">'
            f"{row(p.name, [p.description], None if p.url is None else link(p.url, display_url(p.url)))}"
            f"{bullets(p.highlights)}</div>"
            for p in cv.projects
        ]
        sections.append(section(label["projects"], "\n".join(items)))
    if cv.education:
        items = [
            f'<div class="item">{row(e.institution, [e.degree, e.field], dates(e.start, e.end))}</div>'
            for e in cv.education
        ]
        sections.append(section(label["education"], "\n".join(items)))
    if cv.languages:
        sections.append(
            section(
                label["languages"], inline_list([escape_html(f"{lang.name} ({lang.level})") for lang in cv.languages])
            )
        )

    if cv.consent:
        sections.append(f'<p class="consent">{escape_html(cv.consent)}</p>')

    body = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="{cv.language}">
<head>
<meta charset="utf-8">
<title>{escape_html(f"{basics.name} – CV")}</title>
<style>{STYLE}</style>
</head>
<body>
<header>
<h1>{escape_html(basics.name)}</h1>
<p class="headline">{escape_html(cv.headline)}</p>
{inline_list(contact, "list contact")}
</header>
{body}
</body>
</html>
"""
