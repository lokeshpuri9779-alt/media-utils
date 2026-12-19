"""Atomic compare-and-swap persistence for the serial journal.

Local-filesystem primitive for one trusted workspace, not a distributed lock.
A stale lock is deliberately not auto-removed; inspect it before recovery.
"""
from __future__ import annotations
import json
import os
import tempfile
from pathlib import Path
from typing import Any
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import append_journal_event, validate_serial_journal

MAX_JOURNAL_BYTES = 2 * 1024 * 1024

def _read_journal(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JOURNAL_BYTES:
        raise ValueError("serial_store_journal_missing_or_invalid")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("serial_store_journal_json_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError("serial_store_journal_not_object")
    validate_serial_journal(value)
    return value

def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)

def append_event_atomic(
    journal_path: str | Path, *, expected_journal_digest: str,
    event: str, lane: str, candidate_id: str, **fields: Any,
) -> dict[str, Any]:
    """CAS-append one validated event and atomically replace the journal."""
    path = Path(journal_path)
    if (not isinstance(expected_journal_digest, str) or len(expected_journal_digest) != 64
            or any(c not in "0123456789abcdef" for c in expected_journal_digest)):
        raise ValueError("serial_store_expected_digest_invalid")
    if not path.parent.exists() or path.parent.is_symlink() or not path.parent.is_dir():
        raise ValueError("serial_store_parent_directory_invalid")
    if path.is_symlink():
        raise ValueError("serial_store_journal_symlink_forbidden")
    lock_path = path.with_name(path.name + ".lock")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        lock_fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
    except FileExistsError as exc:
        raise ValueError("serial_store_lock_already_exists") from exc
    lock_stat = os.fstat(lock_fd)
    try:
        os.write(lock_fd, ("pid=" + str(os.getpid()) + chr(10)).encode("ascii"))
        os.fsync(lock_fd)
        current = _read_journal(path)
        if canonical_journal_digest(current) != expected_journal_digest:
            raise ValueError("serial_store_compare_and_swap_conflict")
        updated = append_journal_event(
            current, event=event, lane=lane, candidate_id=candidate_id, **fields
        )
        payload = json.dumps(updated, sort_keys=True, indent=2, ensure_ascii=False) + chr(10)
        if len(payload.encode("utf-8")) > MAX_JOURNAL_BYTES:
            raise ValueError("serial_store_journal_size_limit")
        descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".tmp.", dir=str(path.parent))
        temporary = Path(temporary_name)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            if path.is_symlink():
                raise ValueError("serial_store_journal_symlink_forbidden")
            os.replace(temporary, path)
            _fsync_directory(path.parent)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        result = validate_serial_journal(updated)
        return {
            "journal_digest": canonical_journal_digest(updated),
            "event_count": result["event_count"],
            "last_event_hash": result["last_event_hash"],
            "completed_lanes": result["completed_lanes"],
            "publication_authorized": False,
            "upload_called": False,
        }
    finally:
        os.close(lock_fd)
        try:
            current_lock = lock_path.lstat()
            if (current_lock.st_dev, current_lock.st_ino) == (lock_stat.st_dev, lock_stat.st_ino):
                lock_path.unlink()
                _fsync_directory(path.parent)
        except FileNotFoundError:
            pass
