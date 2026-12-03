"""SQLite storage for user profiles and reports.

Users live in the auth provider: here a user is just their user_id. Every
query on a user's rows filters by user_id, so one user can never see another
user's data, even through a guessed report id.

Each call opens its own short connection, so any thread or task can call in.

The database runs in WAL mode: a write appends new versions of pages to a log
instead of overwriting them, so reads never wait for a write. Each read sees
the data as it was when it started (never half of a change). Only writes take
the write lock, so that writers take turns.
"""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    user_id          TEXT PRIMARY KEY,
    profile_text     TEXT NOT NULL DEFAULT '',
    csv_uploaded_at  TEXT,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL,
    question     TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    reply        TEXT,  -- the writer's last chat message
    report_md    TEXT,  -- NULL if no report was written (e.g. it asked a question back)
    error        TEXT,  -- shown to the user when status is 'failed'
    created_at   TEXT NOT NULL,
    finished_at  TEXT
);

CREATE INDEX IF NOT EXISTS reports_by_user ON reports (user_id, created_at);
"""

ACTIVE = ("queued", "running")


class LimitReached(Exception):
    """The user may not start another report right now. The message says why."""


def now() -> str:
    """UTC time as ISO 8601. Strings in this format sort in time order."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        """
        A connection for reading. Takes no write lock, so it never waits for a
        writer: each query sees the data as last committed.
        """
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """
        A connection inside one write transaction, committed on success.
        BEGIN IMMEDIATE takes the write lock up front, so a check followed by
        an insert can't race with another request doing the same. Use it only
        for writes: it makes other writers wait.
        """
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        try:
            # WAL lets readers carry on while a write is in progress.
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
        finally:
            conn.close()

    # -- profiles ------------------------------------------------------------

    def get_profile(self, user_id: str) -> sqlite3.Row | None:
        with self._read() as conn:
            return conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()

    def save_profile_text(self, user_id: str, profile_text: str) -> None:
        with self._transaction() as conn:
            conn.execute(
                """INSERT INTO profiles (user_id, profile_text, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT (user_id) DO UPDATE
                   SET profile_text = excluded.profile_text, updated_at = excluded.updated_at""",
                (user_id, profile_text, now()),
            )

    def mark_csv_uploaded(self, user_id: str) -> None:
        with self._transaction() as conn:
            t = now()
            conn.execute(
                """INSERT INTO profiles (user_id, csv_uploaded_at, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT (user_id) DO UPDATE
                   SET csv_uploaded_at = excluded.csv_uploaded_at, updated_at = excluded.updated_at""",
                (user_id, t, t),
            )

    # -- reports -------------------------------------------------------------

    def create_report(self, user_id: str, question: str, daily_limit: int) -> str:
        """
        Queue a report and return its id.

        Raises LimitReached if the user already has one in progress, or has
        used today's allowance (UTC day; failed reports don't count).
        """
        with self._transaction() as conn:
            active = conn.execute(
                "SELECT 1 FROM reports WHERE user_id = ? AND status IN (?, ?)", (user_id, *ACTIVE)
            ).fetchone()
            if active:
                raise LimitReached("You already have a report in progress. Wait for it to finish.")

            start_of_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            (used,) = conn.execute(
                "SELECT COUNT(*) FROM reports WHERE user_id = ? AND created_at >= ? AND status != 'failed'",
                (user_id, start_of_day.isoformat(timespec="seconds")),
            ).fetchone()
            if used >= daily_limit:
                raise LimitReached(f"You've reached today's limit of {daily_limit} reports. Try again tomorrow.")

            report_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO reports (id, user_id, question, status, created_at) VALUES (?, ?, ?, 'queued', ?)",
                (report_id, user_id, question, now()),
            )
            return report_id

    def get_report(self, user_id: str, report_id: str) -> sqlite3.Row | None:
        with self._read() as conn:
            return conn.execute(
                "SELECT * FROM reports WHERE id = ? AND user_id = ?", (report_id, user_id)
            ).fetchone()

    def list_reports(self, user_id: str, limit: int = 50) -> list[sqlite3.Row]:
        with self._read() as conn:
            return conn.execute(
                """SELECT id, question, status, created_at, finished_at FROM reports
                   WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()

    def set_running(self, report_id: str) -> None:
        with self._transaction() as conn:
            conn.execute("UPDATE reports SET status = 'running' WHERE id = ?", (report_id,))

    def set_done(self, report_id: str, reply: str, report_md: str | None) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE reports SET status = 'done', reply = ?, report_md = ?, finished_at = ? WHERE id = ?",
                (reply, report_md, now(), report_id),
            )

    def set_failed(self, report_id: str, error: str) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE reports SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                (error, now(), report_id),
            )

    def fail_unfinished(self, error: str) -> int:
        """Mark every queued or running report as failed. Returns how many."""
        with self._transaction() as conn:
            cursor = conn.execute(
                "UPDATE reports SET status = 'failed', error = ?, finished_at = ? WHERE status IN (?, ?)",
                (error, now(), *ACTIVE),
            )
            return cursor.rowcount
