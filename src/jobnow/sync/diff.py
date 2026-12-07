from collections.abc import Sequence, Set
from dataclasses import dataclass

from jobnow.sources.eldorado.sitemap import SitemapEntry


@dataclass(frozen=True)
class SitemapDiff:
    to_fetch: list[SitemapEntry]
    """Offers not stored yet, newest (highest id) first.
    Stored offers are not refetched when their lastmod changes: the source bumps it
    almost daily for most offers without changing the content."""
    to_remove: list[int]
    """Stored offers that are no longer in the sitemap."""
    removal_allowed: bool
    """False when the safety guard blocked removals."""


def diff_sitemap(entries: Sequence[SitemapEntry], stored: Set[int], min_sitemap_ratio: float) -> SitemapDiff:
    """min_sitemap_ratio is a safety guard: if the sitemap has fewer than this fraction of stored offers,
    treat it as a broken sitemap and remove nothing."""
    in_sitemap = {e.id for e in entries}
    to_fetch = sorted((e for e in entries if e.id not in stored), key=lambda e: e.id, reverse=True)
    removal_allowed = len(entries) >= len(stored) * min_sitemap_ratio
    to_remove = sorted(i for i in stored if i not in in_sitemap) if removal_allowed else []
    return SitemapDiff(to_fetch=to_fetch, to_remove=to_remove, removal_allowed=removal_allowed)
