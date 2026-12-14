"""Prepared SQLite databases for the Alembic migration tests.

Replaying the whole migration history from an empty file costs several seconds
(every DDL statement is its own autocommit, so SQLite syncs to disk each time).
A migration test only needs "a database at revision X" before it runs the
migration under test, so ``upgrade_cached`` builds that state once, keeps the
file in a shared cache directory and hands each test a copy.

The migration under test (and every later upgrade/downgrade) still runs for
real through ``alembic.command``; only the replay of the earlier history is
cached.

Cache safety:
- The cache directory is keyed by a hash of every revision file, ``env.py``,
  ``alembic.ini``, ``uv.lock`` and the app code, so editing a migration or
  bumping a dependency never serves a stale database.
- Files are written under a temp name and moved in with ``os.replace``, so
  parallel xdist workers never see a half-written file. Two workers may build
  the same revision at once; both results are identical and the last one wins.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import event
from sqlalchemy.engine import Engine, make_url

from alembic import command

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ALEMBIC_INI = _BACKEND_DIR / "alembic.ini"
_cache_dir: Path | None = None


@event.listens_for(Engine, "connect")
def _fast_sqlite(dbapi_connection, _record) -> None:
    """Skip fsync on SQLite test databases.

    Alembic runs each DDL statement as its own autocommit on SQLite, so every
    statement otherwise waits for a disk sync. These files are throwaway scratch
    databases; losing them on a crash costs nothing. Only on-disk databases are
    touched (the migration tests' files, including their real ``command.upgrade``
    and ``downgrade`` runs); the in-memory engines the rest of the suite uses
    keep their defaults whichever xdist worker imported this module.
    """
    if not type(dbapi_connection).__module__.startswith("sqlite3"):
        return
    cursor = dbapi_connection.cursor()
    try:
        on_disk = any(row[2] for row in cursor.execute("PRAGMA database_list"))
        if on_disk:
            cursor.execute("PRAGMA synchronous=OFF")
            cursor.execute("PRAGMA journal_mode=MEMORY")
    finally:
        cursor.close()


def _cache_root() -> Path:
    global _cache_dir
    if _cache_dir is None:
        digest = hashlib.sha256()
        # Some migrations import app constants, so app code is part of the key.
        files = sorted((_BACKEND_DIR / "alembic" / "versions").glob("*.py"))
        files.append(_BACKEND_DIR / "alembic" / "env.py")
        files.append(_BACKEND_DIR / "alembic.ini")
        files.append(_BACKEND_DIR / "uv.lock")  # SQLAlchemy / Alembic versions
        files.extend(sorted((_BACKEND_DIR / "app").rglob("*.py")))
        for path in files:
            digest.update(str(path.relative_to(_BACKEND_DIR)).encode())
            digest.update(path.read_bytes())
        _cache_dir = (
            Path(tempfile.gettempdir()) / f"jarvis-migration-cache-{digest.hexdigest()[:16]}"
        )
        _cache_dir.mkdir(parents=True, exist_ok=True)
    return _cache_dir


def _sqlite_path(config: Config) -> Path | None:
    url = make_url(config.get_main_option("sqlalchemy.url") or "")
    if not url.drivername.startswith("sqlite") or not url.database or url.database == ":memory:":
        return None
    return Path(url.database)


def _cached_file(revision: str) -> Path:
    return _cache_root() / f"{revision}.db"


def _build(revision: str, script: ScriptDirectory) -> Path:
    """Return the cached DB file at ``revision``, building it if missing."""
    target = _cached_file(revision)
    if target.exists():
        return target
    # Nearest cached ancestor (newest first); fall back to an empty database.
    start: Path | None = None
    for ancestor in script.iterate_revisions(revision, "base"):
        candidate = _cached_file(ancestor.revision)
        if candidate.exists():
            start = candidate
            break
    scratch = Path(tempfile.mkdtemp(prefix="build-", dir=_cache_root()))
    try:
        work = scratch / "work.db"
        if start is not None:
            shutil.copyfile(start, work)
        config = Config(str(_ALEMBIC_INI))
        config.set_main_option("sqlalchemy.url", f"sqlite:///{work}")
        command.upgrade(config, revision)
        os.replace(work, target)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return target


def upgrade_cached(config: Config, revision: str) -> None:
    """Drop-in for ``command.upgrade(config, revision)`` on a fresh database.

    Leaves the database named by ``config``'s ``sqlalchemy.url`` at ``revision``.
    Falls back to a real ``command.upgrade`` if the target is not a fresh
    on-disk SQLite file.
    """
    destination = _sqlite_path(config)
    if destination is None or (destination.exists() and destination.stat().st_size > 0):
        command.upgrade(config, revision)
        return
    script = ScriptDirectory.from_config(Config(str(_ALEMBIC_INI)))
    resolved = script.get_revision(revision)
    if resolved is None:
        command.upgrade(config, revision)
        return
    source = _build(resolved.revision, script)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
