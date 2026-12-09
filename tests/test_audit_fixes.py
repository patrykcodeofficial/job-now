"""Regression tests for P0/P1/P2 audit fixes across jobnow-python."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from jobnow.api import create_app
from jobnow.applications.application_store import create_application_store
from jobnow.config import load_config
from jobnow.cv.match import skill_key
from jobnow.cv.profile import parse_profile
from jobnow.db.offer_store import create_offer_store
from jobnow.errors import UserError
from jobnow.http.fetch_text import MAX_RETRY_AFTER_MS, parse_retry_after
from jobnow.jobs.search import create_job_search
from jobnow.jobs.types import SearchJobsParams
from jobnow.sources.eldorado.offer_page import extract_page_job, flight_text_row, parse_offer_page
from jobnow.sources.eldorado.sitemap import SitemapEntry, parse_jobs_sitemap, parse_sitemap_index
from jobnow.wiring import create_services


def test_skill_key_handles_space_separated_js_suffix() -> None:
    assert skill_key("React JS") == "react"
    assert skill_key("Node JS") == "node"
    assert skill_key("Vue JS") == "vue"
    assert skill_key("JS") == "javascript"


def test_parse_retry_after_rejects_whitespace_negative_and_caps_huge_values() -> None:
    assert parse_retry_after(None) is None
    assert parse_retry_after("   ") is None
    assert parse_retry_after("-5") is None
    assert parse_retry_after("12") == 12_000.0
    assert parse_retry_after("999999") == MAX_RETRY_AFTER_MS


def test_profile_rejects_javascript_and_file_urls() -> None:
    bad = {
        "basics": {
            "name": "Jan",
            "headline": "Dev",
            "email": "jan@example.com",
            "links": [{"label": "XSS", "url": "javascript:alert(1)"}],
        },
        "summary": "Developer",
        "skills": ["Python"],
    }
    with pytest.raises(UserError):
        parse_profile(bad)


def test_consecutive_rsc_text_rows_without_newline_are_resolved() -> None:
    first = "First section text"
    second = "Second section text"
    payload = f"1a:T{len(first.encode()):x},{first}1b:T{len(second.encode()):x},{second}\n"
    assert flight_text_row(payload, "1a") == first
    assert flight_text_row(payload, "1b") == second


def test_malformed_next_flight_json_falls_back_to_json_ld() -> None:
    html = (
        '<script>self.__next_f.push([1,"\\"job\\":{\\"id\\": broken_json"])</script>'
        '<script type="application/ld+json">'
        '{"@type":"JobPosting","title":"Python Dev","hiringOrganization":{"name":"Acme"}}'
        "</script>"
    )
    assert extract_page_job(html) is None
    entry = SitemapEntry(id=42, url="https://czyjesteldorado.pl/praca/42-python-dev", lastmod=None)
    offer = parse_offer_page(html, entry, datetime(2026, 12, 9, tzinfo=UTC))
    assert offer.details_source == "json_ld"
    assert offer.title == "Python Dev"


def test_sitemap_constrains_urls_to_allowed_origin() -> None:
    index_xml = (
        "<sitemapindex>"
        "<sitemap><loc>https://czyjesteldorado.pl/sitemap/jobs/1.xml</loc></sitemap>"
        "<sitemap><loc>https://evil.example/sitemap/jobs/2.xml</loc></sitemap>"
        "</sitemapindex>"
    )
    origin = ("https", "czyjesteldorado.pl")
    assert parse_sitemap_index(index_xml, allowed_origin=origin) == [
        "https://czyjesteldorado.pl/sitemap/jobs/1.xml",
    ]
    jobs_xml = (
        "<urlset>"
        "<url><loc>https://czyjesteldorado.pl/praca/10-dev</loc></url>"
        "<url><loc>https://evil.example/praca/11-phish</loc></url>"
        "</urlset>"
    )
    entries = parse_jobs_sitemap(jobs_xml, allowed_origin=origin)
    assert [e.id for e in entries] == [10]


def test_punctuation_only_keyword_returns_empty_not_all_offers() -> None:
    store = create_offer_store(":memory:")
    try:
        entry = SitemapEntry(id=7, url="https://czyjesteldorado.pl/praca/7-dev", lastmod=None)
        html = (
            '<script type="application/ld+json">'
            '{"@type":"JobPosting","title":"Python Dev","hiringOrganization":{"name":"Acme"}}'
            "</script>"
        )
        store.upsert(parse_offer_page(html, entry, datetime(2026, 12, 9, tzinfo=UTC)))
        search = create_job_search(store)
        res = search(SearchJobsParams(keyword="!!!"))
        assert res.total == 0
        assert res.jobs == []
    finally:
        store.close()


def test_api_rejects_huge_offer_id_with_422_instead_of_500() -> None:
    store = create_offer_store(":memory:")
    try:
        config = load_config({"SYNC_ENABLED": "false"})
        services = create_services(config, store, create_application_store(config.applications_path))
        client = TestClient(create_app(services))
        resp = client.get("/jobs/99999999999999999999999")
        assert resp.status_code == 422
    finally:
        store.close()
