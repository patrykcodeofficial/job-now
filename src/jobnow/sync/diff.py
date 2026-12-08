from collections.abc import Sequence, Set
from dataclasses import dataclass

from jobnow.sources.eldorado.sitemap import SitemapEntry


@dataclass(frozen=True)
class SitemapDiff:
    to_fetch: list[SitemapEntry]
    """Offers neither stored nor known to be expired, newest (highest id) first.
    Stored offers are not refetched when their lastmod changes: the source bumps it
    almost daily for most offers without changing the content. Expired offers are not refetched either."""
    to_remove: list[int]
    """Stored offers that are no longer in the sitemap."""
    to_forget: list[int]
    """Known expired offers that are no longer in the sitemap (nothing left to skip)."""
    skipped_expired: int
    """Sitemap offers skipped because their page already said expired."""
    removal_allowed: bool
    """False when the safety guard blocked removals."""


def diff_sitemap(
    entries: Sequence[SitemapEntry], stored: Set[int], expired: Set[int], min_sitemap_ratio: float
) -> SitemapDiff:
    """min_sitemap_ratio is a safety guard: if the sitemap has fewer than this fraction of stored offers,
    treat it as a broken sitemap and remove nothing."""
    in_sitemap = {e.id for e in entries}
    not_stored = [e for e in entries if e.id not in stored]
    to_fetch = sorted((e for e in not_stored if e.id not in expired), key=lambda e: e.id, reverse=True)
    removal_allowed = len(entries) >= len(stored) * min_sitemap_ratio
    to_remove = sorted(i for i in stored if i not in in_sitemap) if removal_allowed else []
    to_forget = sorted(i for i in expired if i not in in_sitemap) if removal_allowed else []
    return SitemapDiff(
        to_fetch=to_fetch,
        to_remove=to_remove,
        to_forget=to_forget,
        skipped_expired=len(not_stored) - len(to_fetch),
        removal_allowed=removal_allowed,
    )
