"""Bring a database up to the current schema with ordered SQL scripts."""

import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources


class StoreError(Exception):
    """The database can't be opened or upgraded."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    """Read the packaged scripts, named like `0001_initial.sql`, in order."""
    migrations = []
    for file in (resources.files("photopost.store") / "migrations").iterdir():
        if match := re.fullmatch(r"(\d{4})_(\w+)\.sql", file.name):
            sql = file.read_text(encoding="utf-8")
            migrations.append(Migration(int(match[1]), match[2], sql))
    return sorted(migrations, key=lambda migration: migration.version)


def migrate(
    connection: sqlite3.Connection, migrations: list[Migration] | None = None
) -> None:
    """Apply every migration the database doesn't have yet.

    Each one runs in its own transaction, so a failure leaves the database at the
    last version that worked. The connection must be in autocommit mode, because
    `executescript` would otherwise commit the transaction early.
    """
    if migrations is None:
        migrations = load_migrations()
    versions = [migration.version for migration in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise StoreError(f"Migrations must be numbered 1, 2, 3, …; got {versions}")

    current = _current_version(connection)
    if current > len(migrations):
        raise StoreError(
            f"The database is at schema version {current}, but this version of "
            f"photopost only knows up to {len(migrations)}. Update photopost."
        )
    for migration in migrations[current:]:
        _apply(connection, migration)


def _current_version(connection: sqlite3.Connection) -> int:
    has_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
    ).fetchone()
    if not has_table:
        return 0
    row = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return row[0] or 0


def _apply(connection: sqlite3.Connection, migration: Migration) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        # Another process may have applied it while this one waited for the lock.
        if _current_version(connection) < migration.version:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_version ("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "applied_at TEXT NOT NULL)"
            )
            connection.executescript(migration.sql)
            connection.execute(
                "INSERT INTO schema_version (version, name, applied_at) "
                "VALUES (?, ?, ?)",
                (migration.version, migration.name, datetime.now(UTC).isoformat()),
            )
        connection.execute("COMMIT")
    except BaseException as error:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        if isinstance(error, sqlite3.Error):
            raise StoreError(
                f"Migration {migration.version} ({migration.name}) failed: {error}"
            ) from error
        raise
