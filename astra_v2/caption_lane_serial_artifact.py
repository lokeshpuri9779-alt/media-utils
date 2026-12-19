"""Verify the exact GitHub artifact ZIP bytes and safely extract its journal.

The caller must obtain run/artifact metadata from GitHub's API. This module
checks the downloaded archive digest, ZIP structure, and journal contents.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
from typing import Any

from astra_v2.caption_lane_serial_journal import validate_serial_journal

MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_JOURNAL_BYTES = 2 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 5 * 1024 * 1024
JOURNAL_NAMES = {"serial-journal.json", "journal.json"}


def validate_artifact_zip(archive_bytes: bytes, *, expected_digest: str) -> dict[str, Any]:
    if not isinstance(archive_bytes, bytes) or not archive_bytes or len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("serial_artifact_archive_size_invalid")
    if not isinstance(expected_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_digest):
        raise ValueError("serial_artifact_api_digest_invalid")
    actual_digest = "sha256:" + hashlib.sha256(archive_bytes).hexdigest()
    if actual_digest != expected_digest:
        raise ValueError("serial_artifact_archive_digest_mismatch")

    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes))
        infos = zf.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("serial_artifact_zip_invalid") from exc

    names: set[str] = set()
    journal_infos = []
    total_size = 0
    for info in infos:
        name = info.filename
        if (not name or name.startswith(("/", "\\\\")) or "\\\\" in name
                or any(part in ("", ".", "..") for part in name.rstrip("/").split("/"))):
            raise ValueError("serial_artifact_zip_path_invalid")
        if name in names:
            raise ValueError("serial_artifact_zip_duplicate_path")
        names.add(name)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise ValueError("serial_artifact_zip_symlink_forbidden")
        if info.flag_bits & 0x1:
            raise ValueError("serial_artifact_zip_encrypted_forbidden")
        if info.is_dir():
            continue
        total_size += info.file_size
        if total_size > MAX_TOTAL_UNCOMPRESSED:
            raise ValueError("serial_artifact_zip_uncompressed_size_invalid")
        if name.rsplit("/", 1)[-1] in JOURNAL_NAMES:
            journal_infos.append(info)

    if len(journal_infos) != 1:
        raise ValueError("serial_artifact_journal_file_ambiguous")
    journal_info = journal_infos[0]
    if journal_info.file_size <= 0 or journal_info.file_size > MAX_JOURNAL_BYTES:
        raise ValueError("serial_artifact_journal_size_invalid")
    try:
        raw = zf.read(journal_info)
        journal = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("serial_artifact_journal_json_invalid") from exc
    if not isinstance(journal, dict):
        raise ValueError("serial_artifact_journal_not_object")
    journal_result = validate_serial_journal(journal)
    return {
        "archive_digest": actual_digest,
        "journal_path": journal_info.filename,
        "journal": journal,
        "journal_digest": hashlib.sha256(
            json.dumps(journal, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "journal_event_count": journal_result["event_count"],
        "completed_lanes": journal_result["completed_lanes"],
    }
