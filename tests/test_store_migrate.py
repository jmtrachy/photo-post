import sqlite3

import pytest

from photopost.store import Store, StoreError
from photopost.store.migrate import Migration, load_migrations, migrate

FIRST = Migration(1, "first", "CREATE TABLE a (x INTEGER); INSERT INTO a VALUES (1);")
SECOND = Migration(2, "second", "ALTER TABLE a ADD COLUMN y INTEGER;")
BROKEN = Migration(2, "broken", "CREATE TABLE b (x INTEGER); SELECT nonsense;")


@pytest.fixture
def connection(tmp_path):
    connection = sqlite3.connect(tmp_path / "test.db", autocommit=True)
    yield connection
    connection.close()


def applied(connection):
    return connection.execute("SELECT version, name FROM schema_version").fetchall()


def tables(connection):
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name for (name,) in rows}


def test_fresh_database_is_created_and_migrated(tmp_path):
    path = tmp_path / "new" / "folder" / "photopost.db"
    Store(path).close()

    connection = sqlite3.connect(path)
    assert applied(connection) == [(m.version, m.name) for m in load_migrations()]
    assert tables(connection) >= {
        "runs",
        "photos",
        "run_photos",
        "exif",
        "bursts",
        "detections",
        "metrics",
        "flags",
        "finished_checks",
        "machine_decisions",
        "human_decisions",
        "metric_corrections",
        "player_tags",
    }
    connection.close()


def test_only_missing_migrations_run(connection):
    migrate(connection, [FIRST])
    migrate(connection, [FIRST, SECOND])
    migrate(connection, [FIRST, SECOND])

    assert applied(connection) == [(1, "first"), (2, "second")]
    assert connection.execute("SELECT x, y FROM a").fetchall() == [(1, None)]


def test_failed_migration_is_rolled_back(connection):
    with pytest.raises(StoreError, match=r"Migration 2 \(broken\) failed"):
        migrate(connection, [FIRST, BROKEN])

    assert applied(connection) == [(1, "first")]
    assert "b" not in tables(connection)
    migrate(connection, [FIRST, SECOND])
    assert applied(connection) == [(1, "first"), (2, "second")]


def test_database_from_a_newer_version_is_refused(connection):
    migrate(connection, [FIRST, SECOND])
    with pytest.raises(StoreError, match="Update photopost"):
        migrate(connection, [FIRST])


def test_gap_in_migration_numbers_is_refused(connection):
    with pytest.raises(StoreError, match="numbered"):
        migrate(connection, [SECOND])


def test_file_that_is_not_a_database_is_refused(tmp_path):
    path = tmp_path / "photopost.db"
    path.write_text("not a database, just some text " * 100)
    with pytest.raises(StoreError, match="Can't open"):
        Store(path)
