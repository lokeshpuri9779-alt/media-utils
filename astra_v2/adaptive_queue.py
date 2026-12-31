"""SQLite-backed atomic lease queue for prevalidated video packages.

SQLite is transactional for workers sharing one database file. GitHub Actions
runners do not share a filesystem: production requires an externally persistent
transactional database and durable artifact storage before adoption.

Reliability contract: ready packages carry a TTL and are dead-lettered (never
claimed) once stale; reserved packages whose lease expires are dead-lettered
as indeterminate by :meth:`Queue.sweep_expired` and are never auto-requeued,
because an upload may have succeeded before confirmation. Dead-letter rows
retain their full record plus reason for manual reconciliation.
"""
from __future__ import annotations
import sqlite3
import time
import uuid
from pathlib import Path

DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60

# Additive columns; migrated in-place so pre-existing queue files keep working.
_ADDED_COLUMNS = {
    "enqueued_at": "REAL",
    "expires_at": "REAL",
    "attempts": "INTEGER NOT NULL DEFAULT 0",
    "dead_letter_reason": "TEXT",
    "dead_lettered_at": "REAL",
}


class Queue:
    def __init__(self, database):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS packages (
                content_id TEXT PRIMARY KEY, artifact_uri TEXT NOT NULL,
                sha256 TEXT NOT NULL, approval_digest TEXT NOT NULL,
                qa_digest TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready',
                lease_token TEXT, lease_until REAL, video_id TEXT UNIQUE)""")
            existing = {row[1] for row in db.execute("PRAGMA table_info(packages)")}
            for column, declaration in _ADDED_COLUMNS.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE packages ADD COLUMN {column} {declaration}")

    def _db(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.execute("PRAGMA busy_timeout=30000")
        # A claimed reservation must survive a crash before any upload starts:
        # WAL + FULL synchronous fsyncs each commit instead of relying on the
        # OS page cache.
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def enqueue(self, content_id, artifact_uri, sha256, approval_digest, qa_digest,
                *, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
        values = (content_id, artifact_uri, sha256, approval_digest, qa_digest)
        if not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError("validated_package_fields_required")
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("invalid_ttl")
        now = time.time() if now is None else now
        expires_at = None if ttl_seconds is None else now + ttl_seconds
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("""INSERT INTO packages
                    (content_id,artifact_uri,sha256,approval_digest,qa_digest,
                     enqueued_at,expires_at)
                    VALUES (?,?,?,?,?,?,?)""", (*values, now, expires_at))
                db.commit()
            except Exception:
                db.rollback()
                raise

    def _sweep_ready_locked(self, db, now):
        """Dead-letter TTL-expired ready rows. Caller holds the write txn."""
        rows = db.execute("""SELECT content_id FROM packages
            WHERE status='ready' AND expires_at IS NOT NULL AND expires_at<=?
            ORDER BY rowid""", (now,)).fetchall()
        for (content_id,) in rows:
            db.execute("""UPDATE packages SET status='dead_letter',
                dead_letter_reason='ready_ttl_expired', dead_lettered_at=?
                WHERE content_id=? AND status='ready'""", (now, content_id))
        return [row[0] for row in rows]

    def sweep_expired(self, *, now=None):
        """Dead-letter stale ready jobs and indeterminate expired leases.

        Returns ``[{"content_id": ..., "reason": ...}]`` for rows routed by
        this call. Reserved rows are never returned to ``ready``: their
        upload outcome is unknown and needs manual reconciliation.
        """
        now = time.time() if now is None else now
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                routed = [{"content_id": cid, "reason": "ready_ttl_expired"}
                          for cid in self._sweep_ready_locked(db, now)]
                rows = db.execute("""SELECT content_id FROM packages
                    WHERE status='reserved' AND lease_until IS NOT NULL
                    AND lease_until<? ORDER BY rowid""", (now,)).fetchall()
                for (content_id,) in rows:
                    db.execute("""UPDATE packages SET status='dead_letter',
                        dead_letter_reason='reservation_expired_outcome_unknown',
                        dead_lettered_at=? WHERE content_id=?
                        AND status='reserved'""", (now, content_id))
                    routed.append({
                        "content_id": content_id,
                        "reason": "reservation_expired_outcome_unknown"})
                db.commit()
                return routed
            except Exception:
                db.rollback()
                raise

    def dead_letters(self):
        with self._db() as db:
            rows = db.execute("""SELECT content_id,dead_letter_reason,
                dead_lettered_at,enqueued_at,expires_at,attempts
                FROM packages WHERE status='dead_letter'
                ORDER BY dead_lettered_at,rowid""").fetchall()
        keys = ("content_id", "reason", "dead_lettered_at", "enqueued_at",
                "expires_at", "attempts")
        return [dict(zip(keys, row), auto_retry=False) for row in rows]

    def claim(self, *, lease_seconds=900, now=None):
        if lease_seconds <= 0:
            raise ValueError("invalid_lease")
        now = time.time() if now is None else now
        token = uuid.uuid4().hex
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                # Stale ready packages are dead-lettered in the same
                # transaction, so they can never be claimed by this or a
                # racing worker.
                self._sweep_ready_locked(db, now)
                row = db.execute("""SELECT content_id,artifact_uri,sha256,
                    approval_digest,qa_digest,expires_at FROM packages
                    WHERE status='ready'
                    AND (expires_at IS NULL OR expires_at>?)
                    ORDER BY rowid LIMIT 1""", (now,)).fetchone()
                if row is None:
                    db.commit()
                    return None
                db.execute("""UPDATE packages SET status='reserved',lease_token=?,
                    lease_until=?,attempts=attempts+1
                    WHERE content_id=? AND status='ready'""",
                    (token, now + lease_seconds, row[0]))
                db.commit()
                return dict(zip(("content_id","artifact_uri","sha256",
                                 "approval_digest","qa_digest","expires_at"), row),
                            lease_token=token, lease_until=now + lease_seconds)
            except Exception:
                db.rollback()
                raise

    def confirm(self, content_id, lease_token, video_id, *, now=None):
        if not all(isinstance(v, str) and v.strip()
                   for v in (content_id, lease_token, video_id)):
            raise ValueError("confirmation_evidence_required")
        now = time.time() if now is None else now
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                changed = db.execute("""UPDATE packages SET status='published',
                    video_id=?, lease_until=NULL WHERE content_id=? AND
                    status='reserved' AND lease_token=? AND lease_until>=?""",
                    (video_id, content_id, lease_token, now)).rowcount
                if changed != 1:
                    raise ValueError("invalid_or_expired_lease")
                db.commit()
            except Exception:
                db.rollback()
                raise

    def expired(self, *, now=None):
        """List expired reservations for external YouTube reconciliation.

        Never auto-requeue: an upload may have succeeded before confirmation.
        Purely observational; use :meth:`sweep_expired` to dead-letter them.
        """
        now = time.time() if now is None else now
        with self._db() as db:
            return [r[0] for r in db.execute("""SELECT content_id FROM packages
                WHERE status='reserved' AND lease_until<?""", (now,))]

    def status(self, content_id):
        with self._db() as db:
            row = db.execute("SELECT status FROM packages WHERE content_id=?",
                             (content_id,)).fetchone()
            return row[0] if row else None
