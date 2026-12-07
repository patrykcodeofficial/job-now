import re
from dataclasses import dataclass
from urllib.parse import urlparse

from jobnow.http.fetch_text import FetchText
from jobnow.model import MAX_SAFE_INTEGER

LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
URL_BLOCK_RE = re.compile(r"<url>(.*?)</url>", re.DOTALL)
LASTMOD_RE = re.compile(r"<lastmod>\s*([^<\s]+)\s*</lastmod>")
JOBS_SITEMAP_PATH_RE = re.compile(r"/sitemap/jobs/[0-9]+\.xml\Z")
OFFER_ID_RE = re.compile(r"/praca/([0-9]+)-[^/]+\Z")


@dataclass(frozen=True)
class SitemapEntry:
    id: int
    url: str
    lastmod: str | None


def parse_sitemap_index(xml: str) -> list[str]:
    """From the sitemap index, returns URLs of job sitemaps (/sitemap/jobs/N.xml)."""
    return [loc for loc in LOC_RE.findall(xml) if JOBS_SITEMAP_PATH_RE.search(loc)]


def parse_jobs_sitemap(xml: str) -> list[SitemapEntry]:
    """From a job sitemap, returns offers (id taken from /praca/<id>-<slug>). Non-offer URLs are skipped."""
    entries: list[SitemapEntry] = []
    for body in URL_BLOCK_RE.findall(xml):
        loc = LOC_RE.search(body)
        if loc is None:
            continue
        url = loc.group(1)
        match = OFFER_ID_RE.search(urlparse(url).path)
        if match is None:
            continue
        offer_id = int(match.group(1))
        if not 0 < offer_id <= MAX_SAFE_INTEGER:
            # Like the Node version: an impossible id makes the whole sitemap invalid, nothing is removed.
            raise ValueError(f"Invalid offer id {offer_id} in the sitemap: {url}")
        lastmod = LASTMOD_RE.search(body)
        entries.append(SitemapEntry(id=offer_id, url=url, lastmod=lastmod.group(1) if lastmod else None))
    return entries


async def fetch_sitemap_entries(index_url: str, fetch_text: FetchText) -> list[SitemapEntry]:
    """Downloads the sitemap index and all job sitemaps; returns unique offers (the last entry per id wins)."""
    job_sitemaps = parse_sitemap_index(await fetch_text(index_url))
    if not job_sitemaps:
        raise ValueError(f"No job sitemaps found in {index_url}")
    by_id: dict[int, SitemapEntry] = {}
    for url in job_sitemaps:
        for entry in parse_jobs_sitemap(await fetch_text(url)):
            by_id[entry.id] = entry
    return list(by_id.values())
