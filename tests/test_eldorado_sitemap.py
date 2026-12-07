import pytest

from jobnow.sources.eldorado.sitemap import (
    SitemapEntry,
    fetch_sitemap_entries,
    parse_jobs_sitemap,
    parse_sitemap_index,
)
from tests.helpers import fixture


def test_index_returns_only_job_sitemaps() -> None:
    assert parse_sitemap_index(fixture("sitemap-index.xml")) == [
        "https://czyjesteldorado.pl/sitemap/jobs/1.xml",
        "https://czyjesteldorado.pl/sitemap/jobs/2.xml",
        "https://czyjesteldorado.pl/sitemap/jobs/3.xml",
        "https://czyjesteldorado.pl/sitemap/jobs/4.xml",
    ]


def test_jobs_sitemap_extracts_id_url_and_lastmod() -> None:
    entries = parse_jobs_sitemap(fixture("sitemap-jobs.xml"))
    assert len(entries) == 3
    assert entries[0] == SitemapEntry(
        id=476802,
        url="https://czyjesteldorado.pl/praca/476802-power-platform-specialist-tqlo-sp-z-o-o",
        lastmod="2026-12-03",
    )


def test_jobs_sitemap_skips_urls_that_are_not_offers() -> None:
    assert parse_jobs_sitemap("<urlset><url><loc>https://czyjesteldorado.pl/about</loc></url></urlset>") == []


async def test_downloads_index_and_job_sitemaps_and_dedupes_by_id() -> None:
    fetched: list[str] = []

    async def fetch_text(url: str) -> str:
        fetched.append(url)
        return fixture("sitemap-index.xml" if url.endswith("sitemap.xml") else "sitemap-jobs.xml")

    entries = await fetch_sitemap_entries("https://czyjesteldorado.pl/sitemap.xml", fetch_text)

    assert len(fetched) == 5  # index + 4 job sitemaps
    assert len(entries) == 3  # same 3 offers in each fixture -> deduped


async def test_fails_when_the_index_has_no_job_sitemaps() -> None:
    async def fetch_text(_url: str) -> str:
        return "<sitemapindex/>"

    with pytest.raises(ValueError, match="No job sitemaps"):
        await fetch_sitemap_entries("x", fetch_text)


def test_an_impossible_offer_id_makes_the_whole_sitemap_invalid_like_in_the_node_version() -> None:
    with pytest.raises(ValueError, match="Invalid offer id 0"):
        parse_jobs_sitemap("<urlset><url><loc>https://czyjesteldorado.pl/praca/0-x</loc></url></urlset>")


def test_reads_only_ascii_digits_and_the_end_of_the_path_like_javascript() -> None:
    xml = (
        "<urlset><url><loc>https://czyjesteldorado.pl/praca/\u0663-x</loc></url>"
        "<url><loc>https://czyjesteldorado.pl/praca/7-x/more</loc></url></urlset>"
    )
    assert parse_jobs_sitemap(xml) == []
