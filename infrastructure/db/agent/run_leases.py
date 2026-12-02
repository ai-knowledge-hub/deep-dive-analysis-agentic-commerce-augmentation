"""Bounded renewal of an owned, unexpired SQLite execution lease."""

from contextlib import closing, contextmanager
import sqlite3
from threading import Event, Thread

from infrastructure.db.core.connection import get_connection


def renew_run_lock(conn, *, run_id: str, lock_token: str, ttl_seconds: int) -> bool:
    cursor = conn.execute(
        """UPDATE agent_runs
        SET last_heartbeat_at = datetime('now'),
            lock_expires_at = datetime('now', ?), updated_at = datetime('now')
        WHERE id = ? AND lock_token = ? AND lock_expires_at > datetime('now')""",
        (f"+{max(1, int(ttl_seconds))} seconds", run_id, lock_token),
    )
    conn.commit()
    return bool(cursor.rowcount)


@contextmanager
def maintain_run_lock(*, run_id: str, lock_token: str, ttl_seconds: int):
    # The heartbeat owns a separate short-lived connection, never a caller's
    # transaction or a thread-local connection surviving its worker thread.
    database = get_connection().execute("PRAGMA database_list").fetchone()[2]
    stopped, lost = Event(), Event()
    interval = max(0.1, ttl_seconds / 3)

    def renew():
        try:
            with closing(sqlite3.connect(database, timeout=1)) as conn:
                while not stopped.wait(interval):
                    if not renew_run_lock(
                        conn,
                        run_id=run_id,
                        lock_token=lock_token,
                        ttl_seconds=ttl_seconds,
                    ):
                        lost.set()
                        return
        except sqlite3.Error:
            lost.set()

    thread = Thread(target=renew, name="run-lease-heartbeat", daemon=True)
    thread.start()
    try:
        yield lambda: not lost.is_set()
    finally:
        stopped.set()
        thread.join()


def record_run_recovery_error(*, run_id: str, lock_token: str, error: str) -> None:
    conn = get_connection()
    conn.execute(
        """UPDATE agent_runs SET error_text = ?, updated_at = datetime('now')
        WHERE id = ? AND lock_token = ? AND lock_expires_at > datetime('now')
          AND status IN ('planned', 'running')""",
        (error, run_id, lock_token),
    )
    conn.commit()
