import json
import sqlite3
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from jobnow.db.migrations import migrate
from jobnow.jobs.offer import Offer
from jobnow.jobs.salary import MONTHLY_MULTIPLIER, SALARY_CURRENCY
from jobnow.jobs.search_tokens import normalize_text, to_search_tokens

IN_MEMORY: Final = ":memory:"
BUSY_TIMEOUT_S: Final = 5.0
"""How long a second process waits for a busy database before failing."""

REMOTE_WORK_MODE: Final = "remote"
NEWEST_FIRST: Final = "ORDER BY posted_at IS NULL, posted_at DESC, id DESC"

# Columns are named like the Offer fields. Lists and objects are stored as JSON text.
JSON_COLUMNS: Final = frozenset(
    {"work_modes", "workload_types", "contract_types", "cities", "keywords", "roles", "categories", "salaries"}
)
COLUMNS: Final = [
    "id",
    "slug",
    "url",
    "title",
    "company",
    "seniority",
    "work_modes",
    "workload_types",
    "contract_types",
    "cities",
    "keywords",
    "roles",
    "categories",
    "salaries",
    "posted_at",
    "is_expired",
    "source",
    "description",
    "details_source",
    "sitemap_lastmod",
    "fetched_at",
    "search_tokens",
]
UPSERT_SQL: Final = (
    f"INSERT INTO offers ({', '.join(COLUMNS)}) VALUES ({', '.join(f':{c}' for c in COLUMNS)}) "
    f"ON CONFLICT(id) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in COLUMNS if c != 'id')}"
)

MONTHLY_MIN_SQL: Final = (
    "json_extract(s.value, '$.min') * CASE json_extract(s.value, '$.period') "
    + " ".join(f"WHEN '{period}' THEN {multiplier}" for period, multiplier in MONTHLY_MULTIPLIER.items())
    + " END"
)
"""SQL: salary entry `s` converted to a monthly amount (NULL for unknown periods)."""

Param = str | int | float


def to_json(value: Any) -> str:
    """Compact JSON with raw UTF-8, byte-identical to JavaScript's JSON.stringify."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def to_row(offer: Offer) -> dict[str, Param | None]:
    data = offer.model_dump()  # camelCase keys, also inside the JSON columns (salaries: contractType, ...)

    def value(column: str) -> Any:
        return data[Offer.model_fields[column].alias or column]

    row: dict[str, Param | None] = {
        column: (to_json(value(column)) if column in JSON_COLUMNS else value(column))
        for column in COLUMNS
        if column not in ("is_expired", "search_tokens")
    }
    row["is_expired"] = 1 if offer.is_expired else 0
    tokens = to_search_tokens(offer.title, offer.company, *offer.keywords, *offer.roles, *offer.categories)
    row["search_tokens"] = f" {' '.join(tokens)} "
    return row


def from_row(row: sqlite3.Row) -> Offer:
    data = {column: row[column] for column in COLUMNS if column != "search_tokens"}
    for column in JSON_COLUMNS:
        data[column] = json.loads(data[column])
    data["is_expired"] = data["is_expired"] == 1
    return Offer.model_validate(data)


@dataclass(frozen=True)
class OfferFilter:
    terms: Sequence[str] = ()
    """Every term must be one of the offer's search tokens."""
    seniority: str | None = None
    remote: bool | None = None
    """True = remote is one of the work modes, False = it is not."""
    city: str | None = None
    """Matched against the offer's cities ignoring case and Polish letters."""
    contract_type: str | None = None
    min_monthly_salary: int | None = None
    """Lower end of a PLN salary range, per month, must reach this (same contract type when given)."""


@dataclass(frozen=True)
class OfferCandidate:
    """Just enough of an offer to rank it (e.g. against a CV profile)."""

    id: int
    keywords: list[str]
    posted_at: str | None


@dataclass(frozen=True)
class SearchPage:
    offers: list[Offer]
    total: int


@dataclass(frozen=True)
class OfferStore:
    """SQLite storage of offers. Functions, not methods: built by create_offer_store."""

    upsert: Callable[[Offer], None]
    get: Callable[[int], Offer | None]
    search: Callable[[OfferFilter, int, int], SearchPage]
    """Matching non-expired offers (filter, limit, offset), newest first, plus the total match count."""
    candidates: Callable[[OfferFilter], list[OfferCandidate]]
    """All matching non-expired offers, newest first."""
    remove: Callable[[Iterable[int]], int]
    """Deletes offers by id; returns how many were deleted."""
    ids: Callable[[], set[int]]
    mark_expired: Callable[[int, str], None]
    """Deletes the offer (if stored) and remembers its id as expired (id, at), so syncs stop downloading its page."""
    expired_ids: Callable[[], set[int]]
    """Ids remembered by mark_expired."""
    forget_expired: Callable[[Iterable[int]], int]
    """Forgets expired ids (e.g. gone from the sitemap); returns how many were forgotten."""
    count: Callable[[], int]
    get_meta: Callable[[str], str | None]
    set_meta: Callable[[str, str], None]
    try_acquire_lock: Callable[[str, str, int, int], bool]
    """Cross-process lock (name, owner, ttl_ms, now_ms), e.g. two MCP clients each starting the server.
    Succeeds when the lock is free, expired or already ours; extends it to now + ttl."""
    release_lock: Callable[[str, str], None]
    close: Callable[[], None]


def create_offer_store(path: str | Path) -> OfferStore:
    """SQLite-backed offer storage. Use ":memory:" for tests."""
    if str(path) != IN_MEMORY:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_S, autocommit=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if str(path) != IN_MEMORY:
        conn.execute("PRAGMA journal_mode = WAL")
    migrate(conn)
    lock = threading.RLock()  # one connection, possibly used from several threads (e.g. FastAPI)

    def transaction[T](fn: Callable[[], T], mode: str = "DEFERRED") -> T:
        with lock:
            conn.execute(f"BEGIN {mode}")
            try:
                result = fn()
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            return result

    def query(sql: str, params: Sequence[Param | None] = ()) -> list[sqlite3.Row]:
        with lock:
            return conn.execute(sql, params).fetchall()

    def filter_sql(f: OfferFilter) -> tuple[str, list[Param]]:
        """`FROM offers WHERE ...` for non-expired offers matching the filter, with its parameters."""
        where = ["is_expired = 0"]
        params: list[Param] = []
        for term in f.terms:
            where.append("instr(search_tokens, ?) > 0")
            params.append(f" {term} ")
        if f.seniority is not None:
            where.append("seniority = ?")
            params.append(f.seniority)
        if f.remote is not None:
            negation = "" if f.remote else "NOT "
            where.append(f"{negation}EXISTS (SELECT 1 FROM json_each(work_modes) WHERE value = ?)")
            params.append(REMOTE_WORK_MODE)
        if f.city is not None:
            # Stored names as written by the source ("Wrocław"); match "wroclaw", "WROCŁAW", ...
            wanted = normalize_text(f.city)
            stored = query("SELECT DISTINCT c.value AS city FROM offers, json_each(offers.cities) c")
            names = [row["city"] for row in stored if normalize_text(row["city"]) == wanted]
            placeholders = ", ".join("?" for _ in names)
            where.append(f"EXISTS (SELECT 1 FROM json_each(cities) WHERE value IN ({placeholders}))" if names else "0")
            params.extend(names)
        if f.contract_type is not None:
            where.append("EXISTS (SELECT 1 FROM json_each(contract_types) WHERE value = ?)")
            params.append(f.contract_type)
        if f.min_monthly_salary is not None:
            same_contract = "" if f.contract_type is None else " AND json_extract(s.value, '$.contractType') = ?"
            where.append(
                "EXISTS (SELECT 1 FROM json_each(salaries) s WHERE json_extract(s.value, '$.currency') = ?"
                f"{same_contract} AND {MONTHLY_MIN_SQL} >= ?)"
            )
            params.append(SALARY_CURRENCY)
            if f.contract_type is not None:
                params.append(f.contract_type)
            params.append(f.min_monthly_salary)
        return f"FROM offers WHERE {' AND '.join(where)}", params

    def upsert(offer: Offer) -> None:
        with lock:
            conn.execute(UPSERT_SQL, to_row(offer))

    def get(offer_id: int) -> Offer | None:
        rows = query("SELECT * FROM offers WHERE id = ?", (offer_id,))
        return from_row(rows[0]) if rows else None

    def search(f: OfferFilter, limit: int, offset: int) -> SearchPage:
        sql, params = filter_sql(f)
        total = int(query(f"SELECT COUNT(*) AS n {sql}", params)[0]["n"])
        rows = query(f"SELECT * {sql} {NEWEST_FIRST} LIMIT ? OFFSET ?", [*params, limit, offset])
        return SearchPage(offers=[from_row(r) for r in rows], total=total)

    def candidates(f: OfferFilter) -> list[OfferCandidate]:
        sql, params = filter_sql(f)
        rows = query(f"SELECT id, keywords, posted_at {sql} {NEWEST_FIRST}", params)
        return [OfferCandidate(id=r["id"], keywords=json.loads(r["keywords"]), posted_at=r["posted_at"]) for r in rows]

    def remove(offer_ids: Iterable[int]) -> int:
        ids = list(offer_ids)

        def delete_all() -> int:
            return sum(conn.execute("DELETE FROM offers WHERE id = ?", (i,)).rowcount for i in ids)

        return transaction(delete_all)

    def ids() -> set[int]:
        return {int(r["id"]) for r in query("SELECT id FROM offers")}

    def mark_expired(offer_id: int, at: str) -> None:
        def mark() -> None:
            conn.execute("DELETE FROM offers WHERE id = ?", (offer_id,))
            conn.execute(
                "INSERT INTO expired_offers (id, expired_at) VALUES (?, ?) "
                "ON CONFLICT(id) DO UPDATE SET expired_at = excluded.expired_at",
                (offer_id, at),
            )

        transaction(mark)

    def expired_ids() -> set[int]:
        return {int(r["id"]) for r in query("SELECT id FROM expired_offers")}

    def forget_expired(offer_ids: Iterable[int]) -> int:
        ids = list(offer_ids)

        def delete_all() -> int:
            return sum(conn.execute("DELETE FROM expired_offers WHERE id = ?", (i,)).rowcount for i in ids)

        return transaction(delete_all)

    def count() -> int:
        return int(query("SELECT COUNT(*) AS n FROM offers")[0]["n"])

    def get_meta(key: str) -> str | None:
        rows = query("SELECT value FROM meta WHERE key = ?", (key,))
        return str(rows[0]["value"]) if rows else None

    def set_meta(key: str, value: str) -> None:
        with lock:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def try_acquire_lock(name: str, owner: str, ttl_ms: int, now_ms: int) -> bool:
        def acquire() -> bool:
            row = conn.execute("SELECT owner, expires_at FROM locks WHERE name = ?", (name,)).fetchone()
            if row is not None and row["owner"] != owner and row["expires_at"] > now_ms:
                return False
            conn.execute(
                "INSERT INTO locks (name, owner, expires_at) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET owner = excluded.owner, expires_at = excluded.expires_at",
                (name, owner, now_ms + ttl_ms),
            )
            return True

        return transaction(acquire, "IMMEDIATE")

    def release_lock(name: str, owner: str) -> None:
        with lock:
            conn.execute("DELETE FROM locks WHERE name = ? AND owner = ?", (name, owner))

    def close() -> None:
        with lock:
            conn.close()

    return OfferStore(
        upsert=upsert,
        get=get,
        search=search,
        candidates=candidates,
        remove=remove,
        ids=ids,
        mark_expired=mark_expired,
        expired_ids=expired_ids,
        forget_expired=forget_expired,
        count=count,
        get_meta=get_meta,
        set_meta=set_meta,
        try_acquire_lock=try_acquire_lock,
        release_lock=release_lock,
        close=close,
    )
