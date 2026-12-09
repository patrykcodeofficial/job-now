import sqlite3
from collections.abc import Sequence
from typing import Final

MIGRATIONS: Final[tuple[str, ...]] = (
    # v1: initial schema. IF NOT EXISTS adopts databases created before migrations existed (version 0).
    # Identical to the Node version, so both can open the same database file.
    """
    CREATE TABLE IF NOT EXISTS offers (
      id              INTEGER PRIMARY KEY,
      slug            TEXT    NOT NULL,
      url             TEXT    NOT NULL,
      title           TEXT    NOT NULL,
      company         TEXT    NOT NULL,
      seniority       TEXT,
      work_modes      TEXT    NOT NULL,
      workload_types  TEXT    NOT NULL,
      contract_types  TEXT    NOT NULL,
      cities          TEXT    NOT NULL,
      keywords        TEXT    NOT NULL,
      roles           TEXT    NOT NULL,
      categories      TEXT    NOT NULL,
      salaries        TEXT    NOT NULL,
      posted_at       TEXT,
      is_expired      INTEGER NOT NULL,
      source          TEXT,
      description     TEXT,
      details_source  TEXT    NOT NULL,
      sitemap_lastmod TEXT,
      fetched_at      TEXT    NOT NULL,
      -- " token1 token2 " for whole-word keyword search (see to_search_tokens)
      search_tokens   TEXT    NOT NULL
    );
    CREATE INDEX IF NOT EXISTS offers_posted_at ON offers (posted_at);
    CREATE TABLE IF NOT EXISTS meta (
      key   TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS locks (
      name       TEXT PRIMARY KEY,
      owner      TEXT    NOT NULL,
      expires_at INTEGER NOT NULL
    );
    """,
    # v2: offers whose page said expired (or 404/410) while the sitemap still lists them.
    # Later passes skip them instead of downloading the same pages again on every pass.
    """
    CREATE TABLE expired_offers (
      id         INTEGER PRIMARY KEY,
      expired_at TEXT    NOT NULL
    );
    """,
)
"""Schema history. Step N brings the database from version N to N + 1 (version = PRAGMA user_version).
Only ever APPEND steps: existing databases have already run the old ones."""


def schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA user_version").fetchone()
    return int(row[0])


def migrate(conn: sqlite3.Connection, migrations: Sequence[str] = MIGRATIONS) -> int:
    """Runs the missing steps, each in its own transaction together with the version bump.

    BEGIN IMMEDIATE + re-reading the version makes it safe when two processes start at once.
    The connection must use autocommit=True, so executescript() does not commit on its own.
    Returns the final version.
    """
    while True:
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = schema_version(conn)
            if version > len(migrations):
                raise RuntimeError(
                    f"Database schema v{version} is newer than this server supports (v{len(migrations)}); "
                    "update the server."
                )
            if version == len(migrations):
                conn.execute("COMMIT")
                return version
            conn.executescript(migrations[version])
            conn.execute(f"PRAGMA user_version = {version + 1}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
