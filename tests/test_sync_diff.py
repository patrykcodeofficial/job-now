from jobnow.sources.eldorado.sitemap import SitemapEntry
from jobnow.sync.diff import diff_sitemap


def entry(offer_id: int, lastmod: str | None = "2026-12-05") -> SitemapEntry:
    return SitemapEntry(id=offer_id, url=f"https://czyjesteldorado.pl/praca/{offer_id}-x", lastmod=lastmod)


def test_fetches_only_new_offers_newest_first_and_removes_gone_ones() -> None:
    stored = {1, 2, 3}  # 3 is gone from the sitemap
    diff = diff_sitemap([entry(1), entry(2, "2026-12-07"), entry(4), entry(5)], stored, set(), 0.5)

    assert [e.id for e in diff.to_fetch] == [5, 4]  # 2 has a new lastmod but is already stored
    assert diff.to_remove == [3]
    assert diff.removal_allowed


def test_fetches_everything_on_an_empty_database() -> None:
    diff = diff_sitemap([entry(1), entry(3), entry(2)], set(), set(), 0.5)
    assert [e.id for e in diff.to_fetch] == [3, 2, 1]
    assert diff.to_remove == []


def test_blocks_removals_when_the_sitemap_suddenly_shrinks() -> None:
    diff = diff_sitemap([entry(1), entry(2)], {1, 2, 3, 4, 5}, {9}, 0.5)  # 2 < 5 * 0.5
    assert not diff.removal_allowed
    assert diff.to_remove == []
    assert diff.to_forget == []


def test_skips_offers_already_found_expired_and_forgets_those_gone_from_the_sitemap() -> None:
    diff = diff_sitemap([entry(1), entry(4), entry(5)], {1}, {4, 9}, 0.5)  # 9 is gone from the sitemap

    assert [e.id for e in diff.to_fetch] == [5]
    assert diff.skipped_expired == 1
    assert diff.to_forget == [9]
