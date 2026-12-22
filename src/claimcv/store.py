"""SQLite persistence. One file, foreign keys on, every write in a transaction."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core.models import Job

SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE profile_versions (
  version INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dedup_key TEXT NOT NULL UNIQUE,
  data TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'inbox',
  origin TEXT NOT NULL DEFAULT 'manual',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('letter', 'cv')),
  version INTEGER NOT NULL,
  text TEXT NOT NULL,
  author TEXT NOT NULL CHECK (author IN ('composer', 'model', 'you')),
  created_at TEXT NOT NULL,
  UNIQUE (job_id, kind, version)
);
CREATE TABLE sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  board TEXT NOT NULL,
  org TEXT NOT NULL,
  scanned_at TEXT,
  UNIQUE (provider, board)
);
CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""

STATUSES = ("inbox", "preparing", "applied", "interview", "offer", "rejected", "dropped")


class NotFoundError(LookupError):
    pass


class ConflictError(RuntimeError):
    """Someone saved a newer version first."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.executescript(f"BEGIN; {_SCHEMA} PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
            elif version != SCHEMA_VERSION:
                raise RuntimeError(f"database version {version} is not supported by this release")

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA journal_mode = WAL")
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    # -- profile

    def profile_source(self) -> tuple[int, str]:
        with self._open() as db:
            row = db.execute(
                "SELECT version, source FROM profile_versions ORDER BY version DESC LIMIT 1"
            ).fetchone()
        return (row["version"], row["source"]) if row else (0, "")

    def save_profile(self, source: str, base_version: int) -> int:
        with self._write() as db:
            current = db.execute("SELECT coalesce(max(version), 0) FROM profile_versions").fetchone()[0]
            if current != base_version:
                raise ConflictError("profile")
            cursor = db.execute(
                "INSERT INTO profile_versions (source, created_at) VALUES (?, ?)", (source, _now())
            )
            return int(cursor.lastrowid or 0)

    # -- jobs

    def add_job(self, job: Job, dedup_key: str, origin: str = "manual") -> tuple[int, bool]:
        """Returns (id, created). An existing posting is refreshed; your status is kept."""
        data = job.model_dump_json()
        with self._write() as db:
            row = db.execute("SELECT id, data FROM jobs WHERE dedup_key = ?", (dedup_key,)).fetchone()
            if row:
                if row["data"] != data:
                    db.execute(
                        "UPDATE jobs SET data = ?, updated_at = ? WHERE id = ?",
                        (data, _now(), row["id"]),
                    )
                return int(row["id"]), False
            cursor = db.execute(
                "INSERT INTO jobs (dedup_key, data, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (dedup_key, data, origin, _now(), _now()),
            )
            return int(cursor.lastrowid or 0), True

    @staticmethod
    def _job(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "job": Job.model_validate_json(row["data"]),
            "status": row["status"],
            "origin": row["origin"],
            "created_at": row["created_at"],
        }

    def jobs(self) -> list[dict[str, Any]]:
        with self._open() as db:
            return [self._job(row) for row in db.execute("SELECT * FROM jobs ORDER BY id DESC")]

    def job(self, job_id: int) -> dict[str, Any]:
        with self._open() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise NotFoundError("job")
        return self._job(row)

    def update_job(self, job_id: int, job: Job) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE jobs SET data = ?, updated_at = ? WHERE id = ?",
                (job.model_dump_json(), _now(), job_id),
            )

    def set_status(self, job_id: int, status: str) -> None:
        if status not in STATUSES:
            raise ValueError("unknown status")
        with self._write() as db:
            changed = db.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?", (status, _now(), job_id)
            ).rowcount
            if not changed:
                raise NotFoundError("job")
            self._event(db, job_id, "status", status)

    def delete_job(self, job_id: int) -> None:
        with self._write() as db:
            if not db.execute("DELETE FROM jobs WHERE id = ?", (job_id,)).rowcount:
                raise NotFoundError("job")

    # -- drafts

    def draft(self, job_id: int, kind: str) -> dict[str, Any] | None:
        with self._open() as db:
            row = db.execute(
                "SELECT version, text, author, created_at FROM drafts WHERE job_id = ? AND kind = ?"
                " ORDER BY version DESC LIMIT 1",
                (job_id, kind),
            ).fetchone()
        return dict(row) if row else None

    def draft_versions(self, job_id: int, kind: str) -> list[dict[str, Any]]:
        with self._open() as db:
            rows = db.execute(
                "SELECT version, text, author, created_at FROM drafts WHERE job_id = ? AND kind = ?"
                " ORDER BY version DESC LIMIT 100",
                (job_id, kind),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_draft(self, job_id: int, kind: str, text: str, author: str, base_version: int) -> int:
        with self._write() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone():
                raise NotFoundError("job")
            current = db.execute(
                "SELECT coalesce(max(version), 0) FROM drafts WHERE job_id = ? AND kind = ?",
                (job_id, kind),
            ).fetchone()[0]
            if current != base_version:
                raise ConflictError("draft")
            db.execute(
                "INSERT INTO drafts (job_id, kind, version, text, author, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (job_id, kind, current + 1, text, author, _now()),
            )
            return int(current) + 1

    # -- sources and events

    def sources(self) -> list[dict[str, Any]]:
        with self._open() as db:
            return [dict(row) for row in db.execute("SELECT * FROM sources ORDER BY org")]

    def add_source(self, provider: str, board: str, org: str) -> int:
        with self._write() as db:
            db.execute(
                "INSERT INTO sources (provider, board, org) VALUES (?, ?, ?)"
                " ON CONFLICT (provider, board) DO UPDATE SET org = excluded.org",
                (provider, board, org),
            )
            row = db.execute(
                "SELECT id FROM sources WHERE provider = ? AND board = ?", (provider, board)
            ).fetchone()
            return int(row["id"])

    def delete_source(self, source_id: int) -> None:
        with self._write() as db:
            if not db.execute("DELETE FROM sources WHERE id = ?", (source_id,)).rowcount:
                raise NotFoundError("source")

    def mark_scanned(self, source_id: int) -> None:
        with self._write() as db:
            db.execute("UPDATE sources SET scanned_at = ? WHERE id = ?", (_now(), source_id))

    @staticmethod
    def _event(db: sqlite3.Connection, job_id: int, kind: str, detail: str) -> None:
        db.execute(
            "INSERT INTO events (job_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
            (job_id, kind, detail, _now()),
        )

    def record(self, job_id: int, kind: str, detail: dict[str, Any]) -> None:
        with self._write() as db:
            self._event(db, job_id, kind, json.dumps(detail, ensure_ascii=False))

    def events(self, job_id: int) -> list[dict[str, Any]]:
        with self._open() as db:
            rows = db.execute(
                "SELECT kind, detail, created_at FROM events WHERE job_id = ? ORDER BY id",
                (job_id,),
            )
            return [dict(row) for row in rows]
