"""ASTRA V2 publication controller: single run, durable journal, verifiable URLs."""
import json
import os
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from astra_v2.control import (
    PENDING_TTL_SECONDS, QUOTA_REASONS, REPORT_FILE, RESERVATION_TTL_SECONDS,
    STATE_FILE, begin_upload_attempt, dead_letter_record, due,
    indeterminate_reservations, mark_upload_attempt, persist_state_verified,
    quota_resume, parse_time, read_json, read_state_strict, state_for_day,
    sweep_stale_jobs, utcnow, write_json,
)
from astra_v2.creative import CreativeSkip, make_candidate
from astra_v2.youtube import Youtube, YoutubeError
from astra_v2.long_cadence import long_upload_due as historical_long_upload_due
from astra_v2.publication_quality import publication_rejection


def channel_config():
    cfg = read_json("channels.json")
    key = os.getenv("ASTRA_CHANNEL", cfg.get("default", "rayvan"))
    channel = (cfg.get("channels") or {}).get(key)
    if not channel or not channel.get("publish_enabled", False):
        raise RuntimeError("Invalid or disabled publishing channel.")
    expected = str(channel.get("expected_channel_id") or "")
    if not expected.startswith("UC") or len(expected) < 15:
        raise RuntimeError("Expected YouTube channel ID is invalid.")
    return key, expected


def reconcile(youtube, state):
    verified = []
    for video_id, item in list(state["pending"].items()):
        if not isinstance(item, dict):
            continue  # malformed record: sweep_stale_jobs dead-letters it
        status = youtube.status(video_id)
        visibility = status.get("privacyStatus")
        processing = status.get("uploadStatus")
        if visibility == "public" and processing == "processed":
            cid = item["content_id"]
            # Preserve the established learning database and public video feed.
            # Do not record a success until the API confirms public processing.
            import cloud_once as legacy
            legacy.CONTENT_META = {
                "content_id": cid, "format": item.get("format", "short"), "visibility": "public",
                "genre": item.get("genre", ""), "renderer": item.get("renderer") or "unknown",
            }
            legacy.record_video(video_id, item.get("title", "RAYVAN Short"))
            state["published"][cid] = {"video_id": video_id, "confirmed_at": utcnow().isoformat(),
                                        "uploaded_at": item.get("uploaded_at"),
                                        "format": item.get("format", "short"),
                                        "title": item.get("title", ""),
                                        "plot_key": item.get("plot_key", ""),
                                        "plot_fingerprint": item.get("plot_fingerprint", ""),
                                        "story_beats": item.get("story_beats") or [],
                                        **{key: item[key] for key in ("central_conflict", "decisive_choice", "resolution",
                                            "style", "style_pack", "creative_format", "pillar",
                                            "hook_type", "ending", "camera_move") if item.get(key)},
                                        "renderer": item.get("renderer") or "unknown"}
            # Record only API-confirmed public, processed uploads. A failed
            # history write must not misclassify an already-published video.
            try:
                from astra_v2.verified_story_history import record_confirmed
                recorded = record_confirmed(
                    os.getenv("ASTRA_STORY_HISTORY_PATH", "astra_story_history.json"),
                    cid, state["published"][cid])
                print("ASTRA_VERIFIED_STORY_HISTORY=" + ("recorded" if recorded else "already_present"))
            except (OSError, ValueError, TypeError) as history_error:
                print("ASTRA_VERIFIED_STORY_HISTORY=unavailable:" + type(history_error).__name__)
            if item.get("day") == state["day"]:
                state["confirmed_today"] += 1
            del state["pending"][video_id]
            verified.append(video_id)
        elif visibility == "private" or processing in ("failed", "rejected", "deleted"):
            review = {
                "reason": "video_not_public_or_processing_failed",
                "observed_at": utcnow().isoformat(),
                "content_id": item.get("content_id") if isinstance(item, dict) else None,
            }
            state.setdefault("needs_review", {})[video_id] = review
            # Terminal outcome: route to the dead-letter queue with the full
            # pending record preserved. Never auto-retry this content ID;
            # its reservation tombstone remains in place.
            dead_letter_record(
                state, f"pending:{video_id}", kind="pending",
                reason="video_not_public_or_processing_failed",
                record=item, content_id=review["content_id"], video_id=video_id)
            del state["pending"][video_id]
    return verified


def longform_candidate_due(state, now, performance=None, enabled=None):
    """Long-form queue intake is opt-in and still obeys the 12-hour cadence."""
    if enabled is None:
        enabled = os.getenv("ASTRA_LONG_ENABLED", "0") == "1"
    return bool(enabled) and historical_long_upload_due(
        state, now, spacing_hours=12, performance=performance
    )


def long_upload_due(state, now, spacing_hours=24):
    """Conservative per-format cooldown, including uploads still processing."""
    latest = []
    for entry in (state.get("published") or {}).values():
        if isinstance(entry, dict) and entry.get("format") == "long":
            instant = parse_time(entry.get("uploaded_at") or entry.get("confirmed_at"))
            if instant:
                latest.append(instant)
    for entry in (state.get("pending") or {}).values():
        if isinstance(entry, dict) and entry.get("format") == "long":
            instant = parse_time(entry.get("uploaded_at"))
            if instant:
                latest.append(instant)
    for entry in (state.get("reserved") or {}).values():
        if isinstance(entry, dict) and entry.get("format") == "long":
            instant = parse_time(entry.get("at"))
            if instant:
                latest.append(instant)
    return not latest or now - max(latest) >= timedelta(hours=spacing_hours)


def restore_story_fingerprint_ledger(state, path=None):
    """Migrate verified publisher identities and verify the durable archive."""
    from astra_v2.story_ledger import (
        migrate_valid_fingerprints, repair_reconstructable_legacy_fingerprints,
        verify_restored_archive,
    )

    repaired = repair_reconstructable_legacy_fingerprints(state)
    target = path or os.getenv(
        "ASTRA_STORY_FINGERPRINT_LEDGER_PATH", "astra_story_fingerprints.json"
    )
    migrated = migrate_valid_fingerprints(target, state)
    verified = verify_restored_archive(target, state)
    return {
        "path": str(target),
        "coverage": migrated["coverage"],
        "reconstructed_legacy_fingerprints": repaired,
        "complete": migrated["complete"],
        "verified": verified["verified"],
        "archived_count": verified["archived_count"],
    }


def archive_reserved_story_identity(path, record):
    """Archive a valid identity before transfer; legacy missing hashes stay visible."""
    from astra_v2.story_ledger import archive_lifecycle_record

    fingerprint = record.get("plot_fingerprint") if isinstance(record, dict) else None
    if not fingerprint:
        return {"archived": False, "reason": "missing_fingerprint"}
    result = archive_lifecycle_record(path, record, "reserved")
    return {"archived": True, "archived_count": len(result["archived"])}


def _ttl_seconds_env(name, default, minimum, maximum):
    try:
        value = int(os.getenv(name, "") or default)
    except ValueError:
        return default
    return min(maximum, max(minimum, value))


def run():
    state = state_for_day(read_state_strict(STATE_FILE))
    report = {"at": utcnow().isoformat(), "outcome": "starting",
              "video_url": None, "channel": None}
    reservation_ttl = _ttl_seconds_env(
        "ASTRA_RESERVATION_TTL_SECONDS", RESERVATION_TTL_SECONDS, 300, 86400)
    pending_ttl = _ttl_seconds_env(
        "ASTRA_PENDING_TTL_SECONDS", PENDING_TTL_SECONDS, 3600, 30 * 86400)
    # Dead-letter stale reservations before anything else. Pending uploads
    # are swept only after reconcile() below gives YouTube one last chance
    # to confirm them. Sweeping never requeues: tombstones stay reserved.
    report["dead_lettered"] = sweep_stale_jobs(
        state, reservation_ttl_seconds=reservation_ttl,
        pending_ttl_seconds=pending_ttl, include_pending=False)
    report["indeterminate_reservations"] = indeterminate_reservations(state)
    upload_attempt_id = None
    upload_started = False
    upload_accepted = False
    try:
        ledger_status = restore_story_fingerprint_ledger(state)
        report["story_fingerprint_ledger"] = ledger_status
        print("ASTRA_STORY_FINGERPRINT_LEDGER=" + json.dumps(ledger_status, sort_keys=True))
        channel_name, expected_id = channel_config()
        report["channel"] = channel_name
        with Youtube(expected_id) as youtube:
            youtube_channel = youtube.authorize()
            report["confirmed_prior"] = reconcile(youtube, state)
            report["dead_lettered"] += sweep_stale_jobs(
                state, reservation_ttl_seconds=reservation_ttl,
                pending_ttl_seconds=pending_ttl, include_pending=True)
            # Learn from real YouTube views/likes/comments on a bounded cadence,
            # even if this scheduled slot is not due to publish. This is
            # observation, never purchased traffic or artificial engagement.
            last_feedback = parse_time(state.get("last_feedback_attempt_at"))
            if not last_feedback or utcnow() - last_feedback >= timedelta(hours=12):
                # Feedback is observation only: failures never block publishing,
                # but they must never be invisible either. Every attempt records
                # a structured feedback_state into durable publisher state
                # (persisted in finally) and the run report, fail-closed:
                # unknown/error is recorded as such, never as success.
                feedback = {"checked_at": utcnow().isoformat(),
                            "status": "error", "stage": "starting"}
                state["last_feedback_attempt_at"] = feedback["checked_at"]
                learning = None
                try:
                    import cloud_once as legacy
                    feedback["stage"] = "refresh_performance"
                    legacy.refresh_performance()
                    learning = legacy.load_performance()
                except Exception as feedback_error:
                    feedback.update(status="error",
                                    error_type=type(feedback_error).__name__)
                    print("ASTRA_FEEDBACK=error stage=refresh_performance type="
                          + type(feedback_error).__name__)
                if learning is not None:
                    try:
                        feedback["stage"] = "refresh_analytics"
                        from autonomy import refresh_analytics
                        refresh_analytics(learning, datetime.now(ZoneInfo("Asia/Kolkata")))
                        analytics_state = learning.get("analytics_state") or {}
                        feedback.update(
                            analytics_status=analytics_state.get("status", "unknown"),
                            analytics_checked_at=analytics_state.get("checked_at"),
                            videos_updated=analytics_state.get("videos_updated", 0),
                            queries_attempted=analytics_state.get("queries_attempted", 0),
                            queries_succeeded=analytics_state.get("queries_succeeded", 0),
                            dominant_failure_class=analytics_state.get("dominant_failure_class"),
                            scope_hint=analytics_state.get("scope_hint"),
                            credential_attempts=analytics_state.get("credential_attempts") or [],
                        )
                        from astra_v2.stage_feedback import record
                        record("analytics", "private_reports",
                               "pass" if analytics_state.get("videos_updated", 0) else "unknown",
                               evidence={"status": analytics_state.get("status"),
                                         "videos_updated": analytics_state.get("videos_updated", 0),
                                         "queries_attempted": analytics_state.get("queries_attempted", 0),
                                         "queries_succeeded": analytics_state.get("queries_succeeded", 0),
                                         "dominant_failure_class": analytics_state.get("dominant_failure_class")},
                               action=analytics_state.get("scope_hint") or "")
                    except Exception as feedback_error:
                        feedback.update(status="error",
                                        error_type=type(feedback_error).__name__)
                        print("ASTRA_FEEDBACK=error stage=refresh_analytics type="
                              + type(feedback_error).__name__)
                    try:
                        feedback["stage"] = "channel_memory"
                        from channel_memory import refresh_channel_memory
                        memory = refresh_channel_memory(learning)
                        feedback["channel_memory_videos"] = memory.get("video_count", 0)
                        from astra_v2.stage_feedback import record
                        record("learning", "channel_memory",
                               "pass" if memory.get("video_count", 0) else "unknown",
                               evidence={"video_count": memory.get("video_count", 0)})
                    except Exception as feedback_error:
                        feedback.setdefault("channel_memory_error_type",
                                            type(feedback_error).__name__)
                        print("ASTRA_FEEDBACK=error stage=channel_memory type="
                              + type(feedback_error).__name__)
                    finally:
                        # Persist analytics_state even if a later stage failed;
                        # otherwise a memory error erases the analytics verdict.
                        try:
                            legacy.save_performance(learning)
                        except Exception as save_error:
                            feedback.update(status="error", stage="save_performance",
                                            error_type=type(save_error).__name__)
                if feedback["status"] != "error" or "analytics_status" in feedback:
                    # Status mirrors the analytics verdict; only a clean
                    # analytics pass may read as active.
                    feedback["status"] = feedback.get("analytics_status", "error")
                    feedback.pop("stage", None)
                state["feedback_state"] = feedback
                try:
                    from astra_v2.feedback_health import (
                        record_feedback_failure, record_feedback_success)
                    if feedback.get("status") == "error":
                        record_feedback_failure(
                            state, RuntimeError(feedback.get("error_type") or "feedback error"))
                    else:
                        record_feedback_success(state, feedback)
                except Exception:
                    pass
                report["feedback"] = feedback
                print("ASTRA_FEEDBACK=" + json.dumps(
                    {k: feedback.get(k) for k in
                     ("status", "analytics_status", "queries_attempted",
                      "queries_succeeded", "videos_updated",
                      "dominant_failure_class", "error_type")},
                    sort_keys=True))
            limit = min(100, max(1, int(os.getenv("ASTRA_MAX_DAILY_UPLOADS", "100"))))
            interval = max(5, int(os.getenv("ASTRA_MIN_UPLOAD_INTERVAL_MINUTES", "5")))
            allowed, reason = due(state, utcnow(), limit=limit, spacing_minutes=interval)
            if not allowed:
                report.update(outcome="skipped", reason=reason)
                return report
            long_due = longform_candidate_due(state, utcnow(), performance=read_json("performance.json"))
            review_required = os.getenv("ASTRA_REQUIRE_INDEPENDENT_VIDEO_REVIEW", "0") == "1"
            report["longform_due"] = bool(long_due)
            print("ASTRA_LONGFORM_DUE=" + str(bool(long_due)).lower())
            live_ids, live_titles = youtube.recent(youtube_channel)
            # Restore complete historical identities, including the independent
            # pre-reset ledger. A missing or malformed ledger blocks publishing.
            from astra_v2.proposal_history import protected_content_ids
            history_args = (
                os.getenv("ASTRA_PUBLISHER_STATE_PATH", str(STATE_FILE)),
                os.getenv("ASTRA_STORY_HISTORY_PATH", "astra_story_history.json"),
            )
            protected_ids = protected_content_ids(*history_args)
            previous_ids = set(state["published"]) | set(state.get("reserved", {}))
            previous_ids.update(item.get("content_id", "") for item in state["pending"].values()
                                if isinstance(item, dict))
            # Dead-lettered content IDs stay blocked pending manual
            # reconciliation; expiry is never a retry signal.
            previous_ids.update(entry.get("content_id", "")
                                for entry in (state.get("dead_letter") or {}).values()
                                if isinstance(entry, dict))
            previous_ids.update(protected_ids)
            print("ASTRA_QUEUE_EXCLUSIONS=" + json.dumps({"state_ids": len(previous_ids), "youtube_ids": len(live_ids), "anthology_matches": [{"content_id": cid, "state": cid in previous_ids, "youtube": cid in live_ids} for cid in ("rayvan-anthology-90c111ee3cab7400", "rayvan-anthology-535144f2435abf94")]}))
            with tempfile.TemporaryDirectory(prefix="astra-v2-") as temp:
                video = Path(temp) / "short.mp4"
                try:
                    # Prefer previously rendered, approved MP4s from the durable
                    # queue; never skip duplicate/format/channel safety checks.
                    candidate = None
                    candidate_from_preload = False
                    # Shorts remain primary. Never render a long episode
                    # synchronously here (slow render could suppress Shorts);
                    # the dedicated long-form workflow pre-renders artifacts.
                    # When the 12h long cadence is due, consume one verified
                    # long artifact from that lane. All downstream gates
                    # (cooldown recheck, publication rejection, duplicates,
                    # channel/quota) still apply unchanged.
                    if long_due:
                        report["longform_selection"] = "preloaded_long_artifact_due"
                        print("ASTRA_LONGFORM_SELECTION=preloaded_long_artifact_due")
                    # Warehouse intake is opt-in. No implicit fallback after a claim:
                    # a failed restore must not silently render/upload another item.
                    if candidate is None and os.getenv("ASTRA_WAREHOUSE_PUBLISH", "0") == "1":
                        from astra_v2.warehouse_preload import take as take_warehouse
                        candidate = take_warehouse(video)
                        if candidate is not None:
                            from astra_v2.creative import inspect_video
                            candidate["media"] = inspect_video(video, candidate["format"])
                            candidate_from_preload = True
                    preload_enabled = os.getenv("ASTRA_PRELOAD_ENABLED", "1") == "1"
                    if candidate is None and os.getenv("ASTRA_WAREHOUSE_PUBLISH", "0") != "1" and (preload_enabled or long_due):
                        try:
                            from astra_v2.preload_queue import take
                            # Long-due intake works even while general Shorts
                            # preload consumption is disabled, but then only
                            # long artifacts may be taken (only_long).
                            candidate = take(previous_ids | live_ids, live_titles, video,
                                             allow_long=bool(long_due),
                                             only_long=bool(long_due and not preload_enabled))
                        except Exception as queue_error:
                            report["queue_error_type"] = type(queue_error).__name__
                            print("ASTRA_PRELOAD_FALLBACK=" + type(queue_error).__name__)
                            import traceback
                            print("ASTRA_PRELOAD_EXCEPTION_DETAIL=" + str(queue_error)[:500])
                            traceback.print_exc()
                    if candidate is None:
                        if os.getenv("ASTRA_WAREHOUSE_PUBLISH", "0") == "1":
                            report.update(outcome="skipped", reason="warehouse_queue_empty")
                            return report
                        if os.getenv("ASTRA_PRELOAD_ONLY", "0") == "1":
                            report.update(outcome="skipped", reason=("preload_queue_error" if report.get("queue_error_type") else "preload_queue_empty"))
                            return report
                        if review_required:
                            # A newly rendered candidate cannot have a genuine
                            # independent full-video review in this same run.
                            # Wait for a reviewer-signed preload rather than
                            # generating an inevitably unreviewed upload attempt.
                            report.update(
                                outcome="quality_skip",
                                reason="no_matching_signed_preload_review",
                            )
                            return report
                        candidate = make_candidate(video, previous_ids | live_ids, live_titles)
                    else:
                        candidate_from_preload = bool(candidate.get("queue_artifact_id") or candidate.get("warehouse_claim"))
                        if candidate_from_preload:
                            print("ASTRA_PRELOAD_CONSUMED=" + candidate["content_id"])
                except CreativeSkip as exc:
                    from astra_v2.stage_feedback import record
                    record("quality", "candidate_selection", "fail", evidence={"reason": str(exc)[:200]}, action="Diagnose story supply and creative gate failures")
                    report.update(outcome="quality_skip", reason=str(exc)[:250], story_selection=getattr(exc, "selection", None) or {})
                    return report
                if candidate.get("format") == "long" and not historical_long_upload_due(
                    state, utcnow(), spacing_hours=12, performance=read_json("performance.json")):
                    report.update(outcome="skipped", reason="longform_12h_cooldown")
                    return report
                rejection = publication_rejection(candidate)
                if (rejection and candidate_from_preload and not candidate.get("warehouse_claim")
                        and os.getenv("ASTRA_WAREHOUSE_PUBLISH", "0") != "1"
                        and os.getenv("ASTRA_PRELOAD_ONLY", "0") != "1"):
                    # Old queue artifacts can predate the current publication
                    # policy. Never upload them; render a fresh approved story
                    # instead of wasting every scheduled slot on stale media.
                    print("ASTRA_PRELOAD_REJECTED=" + json.dumps({
                        "content_id": candidate.get("content_id"),
                        "reason": rejection, "action": "fresh_candidate_fallback",
                    }))
                    try:
                        candidate = make_candidate(video, previous_ids | live_ids, live_titles)
                    except CreativeSkip as exc:
                        report.update(outcome="quality_skip", reason=str(exc)[:250], story_selection=getattr(exc, "selection", None) or {})
                        return report
                    rejection = publication_rejection(candidate)
                if candidate.get("format") == "short":
                    caption_qa = candidate.get("caption_qa")
                    if (not isinstance(caption_qa, dict)
                            or caption_qa.get("status") != "pass"
                            or caption_qa.get("burned_in") is not True
                            or caption_qa.get("covered_scenes") != caption_qa.get("scene_count")
                            or int(caption_qa.get("covered_words") or 0) < 1):
                        report.update(outcome="quality_skip", reason="shorts_burned_in_caption_qa_missing_or_failed",
                                      content_id=candidate.get("content_id"))
                        print("ASTRA_SHORTS_CAPTION_QA=blocked")
                        return report
                    report["caption_qa"] = {
                        "status": caption_qa["status"],
                        "burned_in": caption_qa["burned_in"],
                        "covered_scenes": caption_qa["covered_scenes"],
                        "scene_count": caption_qa["scene_count"],
                        "caption_phrases": caption_qa.get("caption_phrases", 0),
                    }
                    print("ASTRA_SHORTS_CAPTION_QA=pass")
                if rejection:
                    report.update(outcome="quality_skip", reason=rejection)
                    return report
                cid = candidate["content_id"]
                title = candidate["title"]
                # Re-read durable identities at the final upload decision;
                # never rely only on the pre-render exclusion snapshot.
                final_protected_ids = protected_content_ids(*history_args)
                if cid in live_ids | previous_ids | final_protected_ids or title.casefold().strip() in live_titles:
                    report.update(outcome="duplicate_blocked", content_id=cid)
                    return report
                # An external, independently authorized FULL-MP4 visual review
                # can be required before reserving a video ID or uploading.
                # Existing schedules are unchanged until the controlled
                # reviewer/key/evidence handoff is deliberately configured.
                supported_review_candidate = (
                    candidate.get("format") == "short"
                    and candidate.get("genre") == "fiction"
                )
                if review_required and not supported_review_candidate:
                    # The signed reviewer contract supports adaptive 2–24-beat
                    # fiction Shorts. Do not let another format or genre bypass
                    # the exact-video review interlock.
                    report["semantic_video_review"] = {
                        "status": "not_supported", "required": True}
                    report.update(
                        outcome="quality_skip",
                        reason="semantic_video_review_candidate_type_not_supported",
                        content_id=cid,
                    )
                    return report
                if supported_review_candidate:
                    report["semantic_video_review"] = {
                        "status": "not_verified", "required": review_required}
                    if (review_required or
                            (os.getenv("ASTRA_SEMANTIC_REVIEW_PACKET")
                             and os.getenv("ASTRA_SEMANTIC_REVIEW_DECISION"))):
                        from astra_v2.semantic_video_gate import evaluate
                        verification = evaluate(
                            candidate, video,
                            packet_path=os.getenv("ASTRA_SEMANTIC_REVIEW_PACKET"),
                            review_path=os.getenv("ASTRA_SEMANTIC_REVIEW_DECISION"),
                            public_key=os.getenv("ASTRA_SEMANTIC_REVIEW_PUBLIC_KEY"),
                        )
                        report["semantic_video_review"] = {
                            "status": verification["status"],
                            "reason": verification["reason"],
                            "required": review_required,
                        }
                        if review_required and not verification["verified"]:
                            # Skip BEFORE reservation, YouTube transfer, or
                            # publication: absent evidence is never approval.
                            report.update(
                                outcome="quality_skip",
                                reason="semantic_video_review_" + verification["reason"],
                                content_id=cid,
                            )
                            return report
                # Report whether character memory is eligible for this Short.
                # This is diagnostic only: it never changes upload eligibility.
                report["character_memory"] = (
                    "approved" if candidate.get("character_approved") is True
                    and candidate.get("format") == "short"
                    and isinstance(candidate.get("character_id"), str)
                    and bool(candidate.get("character_id"))
                    else "not_approved_or_missing_identity"
                )
                # Optional continuity metadata must never abort a valid upload.
                # Invalid approved records are diagnosed and skipped; publication
                # policy, duplicate checks, and verified persistence stay intact.
                if candidate.get("character_approved") is True and candidate.get("format") == "short":
                    try:
                        from astra_v2.character_manifest_bridge import build_character_manifests
                        from astra_v2.character_bootstrap import register_approved_character
                        from astra_v2.character_snapshot import read_snapshot
                        snapshot_path = Path("character-continuity.json")
                        snapshot = (
                            read_snapshot(snapshot_path) if snapshot_path.is_file()
                            else {"version": 1, "characters": {}}
                        )
                        character_id = candidate.get("character_id")
                        manifest_dir = Path("runtime-health")
                        manifest_dir.mkdir(parents=True, exist_ok=True)
                        if character_id not in snapshot["characters"]:
                            staged = register_approved_character(snapshot, candidate)
                            first_state = staged["characters"][character_id]
                            build_character_manifests(candidate, first_state)
                            write_json(manifest_dir / "character-first-candidate.json", {
                                "content_id": cid,
                                "character_id": character_id,
                                "character_name": candidate["character_name"],
                                "character_approved": True,
                                "format": "short",
                                "character_episode": candidate["character_episode"],
                            })
                            report["character_memory"] = "first_episode_staged"
                        else:
                            proposal, episode = build_character_manifests(
                                candidate, snapshot["characters"][character_id]
                            )
                            write_json(manifest_dir / "character-proposal.json", proposal)
                            write_json(manifest_dir / "character-episode.json", episode)
                            report["character_memory"] = "existing_episode_staged"
                    except (ValueError, TypeError, KeyError) as exc:
                        report["character_memory"] = "invalid_approved_metadata"
                        report["character_memory_error"] = type(exc).__name__
                        print("ASTRA_CHARACTER_MEMORY=invalid_approved_metadata", type(exc).__name__)
                description = candidate["description"] + "\nASTRA-V2-ID:" + cid
                # Do not create a local transfer reservation when the warehouse
                # upload interlock is disabled; no YouTube transfer has started.
                if (candidate.get("warehouse_claim")
                        and os.getenv("ASTRA_WAREHOUSE_UPLOAD_ENABLED", "0") != "1"):
                    raise RuntimeError("warehouse_publisher_confirmation_not_enabled")
                if candidate.get("warehouse_claim"):
                    from astra_v2.warehouse_preload import renew_before_upload
                    renew_before_upload(candidate["warehouse_claim"])
                # Reserve identity and interval BEFORE upload; never auto-retry an
                # indeterminate transfer as this risks a duplicate public video.
                # The attempt-ledger entry must be provably durable (atomic
                # write + fsync + strict read-back) before the transfer
                # starts; persist_state_verified raises otherwise.
                upload_attempt_id = begin_upload_attempt(state, cid, {
                    "title": title, "format": candidate["format"],
                    "plot_key": candidate.get("plot_key", ""),
                    "plot_fingerprint": candidate.get("plot_fingerprint", ""),
                    "story_beats": candidate.get("story_beats") or [],
                    **{key: candidate[key] for key in ("central_conflict", "decisive_choice", "resolution") if candidate.get(key)},
                    "renderer": candidate.get("renderer") or "unknown",
                }, ttl_seconds=reservation_ttl)
                state["last_attempt_at"] = utcnow().isoformat()
                state["attempts"] += 1
                ledger_path = os.getenv(
                    "ASTRA_STORY_FINGERPRINT_LEDGER_PATH", "astra_story_fingerprints.json"
                )
                ledger_record = state["reserved"][cid]
                ledger_result = archive_reserved_story_identity(ledger_path, ledger_record)
                print("ASTRA_STORY_FINGERPRINT_RESERVATION=" + json.dumps(
                    {"content_id": cid, **ledger_result}, sort_keys=True
                ))
                persist_state_verified(STATE_FILE, state, content_id=cid,
                                       attempt_id=upload_attempt_id)
                upload_started = True
                video_id = youtube.upload(
                    video, title, description, candidate["synthetic"],
                    made_for_kids=candidate.get("made_for_kids"))
                upload_accepted = True
                mark_upload_attempt(state, upload_attempt_id, "accepted",
                                    video_id=video_id)
                state["pending"][video_id] = {
                    "content_id": cid, "title": title, "day": state["day"],
                    "attempt_id": upload_attempt_id,
                    "uploaded_at": utcnow().isoformat(),
                    "expires_at": (utcnow() + timedelta(seconds=pending_ttl)).isoformat(),
                    "genre": candidate["genre"], "format": candidate["format"],
                    "plot_key": candidate.get("plot_key", ""),
                    "plot_fingerprint": candidate.get("plot_fingerprint", ""),
                    "story_beats": candidate.get("story_beats") or [],
                    **{key: candidate[key] for key in ("central_conflict", "decisive_choice", "resolution") if candidate.get(key)},
                    "renderer": candidate.get("renderer") or "unknown",
                }
                persist_state_verified(STATE_FILE, state, content_id=cid,
                                       attempt_id=upload_attempt_id,
                                       video_id=video_id)
                # Transfer may have taken most of the lease. Extend ownership
                # before checking YouTube status and recording publication.
                # If renewal fails, retain accepted upload evidence and stop:
                # an uncertain transfer must never be retried automatically.
                if candidate.get("warehouse_claim"):
                    renew_before_upload(candidate["warehouse_claim"])
                result = youtube.status(video_id)
                if (candidate.get("warehouse_claim") and result.get("privacyStatus") == "public"
                        and result.get("uploadStatus") == "processed"):
                    from astra_v2.warehouse_preload import confirm_publication
                    confirm_publication(candidate["warehouse_claim"], video_id, result)
                if result.get("privacyStatus") != "public":
                    raise RuntimeError("YouTube did not confirm public visibility: review uploaded video.")
                # Thumbnail failures must not duplicate or invalidate an accepted upload.
                # YouTube's custom-thumbnail endpoint is for eligible long-form videos;
                # Shorts cannot be assigned arbitrary cover files here.
                if candidate.get("format") == "long":
                    wide_cover = video.with_name(video.stem + "_cover_wide.jpg")
                    if wide_cover.is_file():
                        try:
                            youtube.set_thumbnail(video_id, wide_cover)
                            report["thumbnail"] = "applied"
                        except Exception as thumbnail_error:
                            report["thumbnail"] = "not_applied_" + type(thumbnail_error).__name__
                    else:
                        report["thumbnail"] = "cover_missing"
                confirmed = reconcile(youtube, state)
                report.update(
                    outcome="published" if video_id in confirmed else "processing",
                    video_url="https://www.youtube.com/watch?v=" + video_id,
                    content_id=cid, media=candidate["media"],
                    renderer=candidate.get("renderer") or "unknown",
                )
                return report
    except YoutubeError as exc:
        if upload_started and not upload_accepted and upload_attempt_id:
            # A quota rejection is a known outcome; any other transfer error
            # is indeterminate. Both dead-letter and stay duplicate-blocked:
            # never auto-retry an upload whose outcome is not proven absent.
            mark_upload_attempt(
                state, upload_attempt_id,
                "rejected_quota" if exc.reason in QUOTA_REASONS else "indeterminate",
                reason=str(exc))
        state["last_error"] = str(exc)
        if exc.reason in QUOTA_REASONS:
            state["blocked_until"] = quota_resume(utcnow(), exc.reason).isoformat()
            state["quota_reason"] = exc.reason
            report.update(outcome="quota_pause", reason=exc.reason)
            return report
        report.update(outcome="failure", reason=str(exc))
        raise
    except Exception as exc:
        if upload_started and not upload_accepted and upload_attempt_id:
            mark_upload_attempt(state, upload_attempt_id, "indeterminate",
                                reason=str(exc))
        state["last_error"] = str(exc)[:300]
        report.update(outcome="failure", reason=str(exc)[:300])
        raise
    finally:
        state["last_outcome"] = report["outcome"]
        # Persist a bounded, non-sensitive production outcome so scheduled-run
        # failures remain diagnosable even when Actions logs are unavailable.
        state["last_production_result"] = {
            "at": report["at"],
            "outcome": str(report["outcome"])[:80],
            "reason": str(report.get("reason") or "")[:250],
            "content_id": str(report.get("content_id") or "")[:160],
            "video_url": str(report.get("video_url") or "")[:250],
            "story_selection": report.get("story_selection") or {},
        }
        write_json(STATE_FILE, state)
        report.update(
            attempts_today=state["attempts"],
            confirmed_today=state["confirmed_today"],
            pending=len(state["pending"]),
            dead_letter=len(state.get("dead_letter") or {}),
            blocked_until=state.get("blocked_until") or None,
        )
        write_json(REPORT_FILE, report)
        print("ASTRA_V2_RESULT=" + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    run()
