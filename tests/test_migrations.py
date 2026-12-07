import sqlite3
from pathlib import Path

import pytest

from jobnow.db.migrations import MIGRATIONS, migrate, schema_version
from jobnow.db.offer_store import create_offer_store


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    return sqlite3.connect(path, autocommit=True)


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def test_creates_a_new_database_at_the_latest_version() -> None:
    conn = connect()
    assert migrate(conn) == len(MIGRATIONS)
    assert "search_tokens" in columns(conn, "offers")


def test_runs_only_the_missing_steps_and_keeps_the_data() -> None:
    conn = connect()
    v1 = ["CREATE TABLE t (a TEXT)"]
    v2 = [*v1, "ALTER TABLE t ADD COLUMN b TEXT"]

    assert migrate(conn, v1) == 1
    conn.execute("INSERT INTO t (a) VALUES ('kept')")

    assert migrate(conn, v2) == 2
    assert columns(conn, "t") == ["a", "b"]
    assert conn.execute("SELECT a FROM t").fetchone() == ("kept",)
    assert migrate(conn, v2) == 2  # nothing left to do


def test_rolls_back_a_failing_step_keeping_the_previous_version() -> None:
    conn = connect()
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, ["CREATE TABLE t (a TEXT)", "CREATE TABLE u (a TEXT); ALTER TABLE missing ADD COLUMN x"])
    assert schema_version(conn) == 1
    assert "u" not in [row[0] for row in conn.execute("SELECT name FROM sqlite_master")]  # first statement undone


def test_refuses_a_database_newer_than_the_server() -> None:
    conn = connect()
    conn.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="newer than this server"):
        migrate(conn)


def test_adopts_a_database_created_before_migrations_existed(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    # A pre-migrations database: same tables, user_version still 0.
    old = connect(path)
    old.executescript(MIGRATIONS[0])
    old.execute("INSERT INTO meta (key, value) VALUES ('sync.sitemapOffers', '15142')")
    assert schema_version(old) == 0
    old.close()

    store = create_offer_store(path)
    assert store.get_meta("sync.sitemapOffers") == "15142"
    store.close()

    reopened = connect(path)
    assert schema_version(reopened) == len(MIGRATIONS)
    reopened.close()
