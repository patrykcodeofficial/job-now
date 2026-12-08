import re
from typing import Any

from jobnow.cv.profile import Profile
from jobnow.cv.tailored import apply_tailored
from jobnow.cv.template import display_url, escape_html, render_cv_html
from tests.helpers import example_profile, tailored_cv

PROFILE = example_profile()


def html(profile: Profile = PROFILE, **overrides: Any) -> str:
    return render_cv_html(apply_tailored(profile, tailored_cv(**overrides)))


def text(doc: str) -> str:
    """Visible text in document order, roughly what a PDF text copy gives."""
    doc = re.sub(r"<style>[\s\S]*</style>|<title>.*</title>", "", doc)
    doc = re.sub(r"<[^>]+>", " ", doc)
    return re.sub(r"\s+", " ", doc).strip()


def test_prints_the_sections_in_order_with_polish_labels() -> None:
    doc = text(html())
    order = [
        "Jan Kowalski", "Frontend Developer (React, TypeScript)", "Wrocław", "Podsumowanie", "Umiejętności",
        "Doświadczenie", "Fullstack Developer", "Junior Frontend Developer", "Projekty", "JobNow", "Edukacja",
        "Języki",
    ]  # fmt: skip
    positions = [doc.find(s) for s in order]
    assert all(p >= 0 for p in positions)
    assert sorted(positions) == positions


def test_uses_english_labels_and_present_for_an_english_cv() -> None:
    doc = html(language="en")
    assert '<html lang="en">' in doc
    for label in ["Summary", "Skills", "Experience", "Projects", "Education", "Languages"]:
        assert f"<h2>{label}</h2>" in doc
    assert "03.2024 – present" in text(doc)
    assert "obecnie" not in doc


def test_prints_contact_dates_education_and_languages_from_the_profile() -> None:
    doc = text(html())
    assert (
        "Wrocław · jan.kowalski@example.com · +48 500 000 000 · github.com/your-username · "
        "linkedin.com/in/your-username"
    ) in doc
    assert "Fullstack Developer · Acme Software, Wrocław (hybrydowo) 03.2024 – obecnie" in doc
    assert "Junior Frontend Developer · Example Labs, zdalnie 01.2023 – 02.2024" in doc
    assert "Politechnika Wrocławska · Inżynier, Informatyka 10.2019 – 02.2023" in doc
    assert "polski (ojczysty) · angielski (B2)" in doc
    assert "Frontend: React, TypeScript Backend: Node.js" in doc


def test_escapes_html_everywhere() -> None:
    evil = PROFILE.model_copy(
        update={"basics": PROFILE.basics.model_copy(update={"name": '<script>alert("x")</script>'})}
    )
    doc = html(evil, summary="A & B <b>bold</b>", headline="\"Dev\" & 'Ops'")
    assert "<script>" not in doc
    assert "<b>" not in doc
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in doc
    assert "A &amp; B &lt;b&gt;bold&lt;/b&gt;" in doc
    assert "&quot;Dev&quot; &amp; &#39;Ops&#39;" in doc


def test_has_no_photo_tables_images_colors_or_consent_clause() -> None:
    doc = html()
    assert not re.search(r"<(img|table|svg)\b", doc)
    assert not re.search(r"RODO|GDPR|przetwarzanie", doc, re.IGNORECASE)
    assert sorted(set(re.findall(r"#[0-9a-f]{3,6}\b", doc, re.IGNORECASE))) == ["#000", "#555", "#ccc"]


def test_prints_the_consent_last_only_when_given() -> None:
    doc = text(html(consent="Wyrażam zgodę na przetwarzanie moich danych osobowych."))
    assert doc.endswith("angielski (B2) Wyrażam zgodę na przetwarzanie moich danych osobowych.")


def test_skips_empty_sections() -> None:
    doc = html(PROFILE.model_copy(update={"education": [], "languages": []}), projects=[])
    assert "Projekty" not in doc
    assert "Edukacja" not in doc
    assert "Języki" not in doc


def test_shortens_urls_and_escapes_text() -> None:
    assert display_url("https://www.github.com/jan/") == "github.com/jan"
    assert display_url("http://example.com/a?b=1") == "example.com/a?b=1"
    assert escape_html("<a href=\"x\">'&'</a>") == "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;"
