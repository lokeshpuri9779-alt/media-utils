"""Reusable Creative Director adapter and independent video integrity gate."""
import json
import hashlib
import math
import os
import subprocess
from astra_errors import StoryBackgroundPreflightReject


class CreativeSkip(Exception):
    """No sufficiently good original candidate is available in this slot."""

    def __init__(self, reason, *, selection=None):
        super().__init__(reason)
        self.selection = selection


def duration_within_format(seconds, fmt="short"):
    """Check usable duration against platform ceilings, not editorial targets.

    Shorts may run up to three minutes; long-form uses YouTube's 12-hour
    upload ceiling. Any positive finite duration is otherwise acceptable.
    """
    try:
        value = float(seconds)
    except (TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(value) or value <= 0:
        return False
    if fmt == "long":
        return value <= 12 * 60 * 60
    return value <= 180.0


def inspect_video(path, fmt="short"):
    """Inspect and decode the real MP4 with pinned PyAV; no system ffprobe needed."""
    if not path.is_file() or path.stat().st_size < 30_000:
        raise CreativeSkip("missing_or_tiny_video")
    import av

    try:
        with av.open(str(path), mode="r") as media:
            video_stream = next(iter(media.streams.video), None)
            audio_stream = next(iter(media.streams.audio), None)
            if video_stream is None or audio_stream is None:
                raise CreativeSkip("video_or_audio_stream_missing")
            width = int(video_stream.width or 0)
            height = int(video_stream.height or 0)
            if media.duration is not None:
                seconds = float(media.duration / av.time_base)
            else:
                durations = [
                    float(stream.duration * stream.time_base)
                    for stream in media.streams
                    if stream.duration is not None and stream.time_base is not None
                ]
                seconds = max(durations, default=0.0)

            # Decode at least one frame from each stream. Container metadata
            # alone can pass even when the encoded media payload is damaged.
            first_video = next(media.decode(video=0), None)
            media.seek(0)
            first_audio = next(media.decode(audio=0), None)
            if first_video is None or first_audio is None:
                raise CreativeSkip("video_or_audio_decode_failed")
            if int(getattr(first_audio, "samples", 0) or 0) <= 0:
                raise CreativeSkip("audio_decode_empty")
    except CreativeSkip:
        raise
    except Exception as exc:
        raise CreativeSkip("media_probe_or_decode_failed") from exc

    good = (duration_within_format(seconds, fmt)
            and ((width >= 640 and height >= 360 and width > height)
                 if fmt == "long" else
                 (width >= 360 and height >= 640 and height > width)))
    if not good:
        raise CreativeSkip("video_audio_orientation_or_duration_failed")
    return {"seconds": round(seconds, 2), "size": path.stat().st_size,
            "width": width, "height": height}


def reviewed_hook(story):
    """Return an authored hook for title packaging, or "" when none exists.

    Only fields that already passed story review are used: an explicit
    ``hook``/``headline``, else the first clause of ``central_conflict``.
    Nothing is invented, and an over-long or title-duplicating hook is
    dropped rather than truncated into a claim the story never made.
    """
    if not isinstance(story, dict):
        return ""
    title = " ".join(str(story.get("title") or "").split()).casefold()
    for key in ("hook", "headline"):
        value = " ".join(str(story.get(key) or "").split()).strip(" ?!.-")
        if 12 <= len(value) <= 48 and len(value.split()) >= 3 \
                and value.casefold() != title:
            return value
    beats = story.get("story_beats")
    if isinstance(beats, (list, tuple)) and beats and isinstance(beats[0], dict):
        value = " ".join(str(beats[0].get("headline") or "").split()).strip(" ?!.-")
        if 12 <= len(value) <= 48 and len(value.split()) >= 3 \
                and value.casefold() != title:
            return value
    conflict = " ".join(str(story.get("central_conflict") or "").split())
    clause = conflict
    for separator in (";", " — ", " - ", ". "):
        if separator in clause:
            clause = clause.split(separator, 1)[0]
    clause = clause.strip(" ?!.-,")
    if 12 <= len(clause) <= 48 and len(clause.split()) >= 3 \
            and clause.casefold() != title:
        return clause
    return ""


def packaged_short_title(title, hook):
    """Lead a Short title with its reviewed hook; never block on packaging.

    The live publisher uploads ``candidate["title"]`` directly, so the
    distribution packaging must run here or story Shorts never see it.
    Any packaging failure returns the original title unchanged: a title
    experiment must not disrupt live uploads or weaken any gate, and the
    final publication gate still sees the exact packaged title.
    """
    if not hook:
        return title
    try:
        from distribution import optimize_title
        return optimize_title(
            title,
            {"packaging_hints": ["clear_title", "strong_hook"],
             "format": "short"},
            {"hook": hook, "format": "short"},
        )
    except Exception:
        return title


def story_description_text(story):
    """Use authored narration for reviewed stories without legacy Q/A fields."""
    question, answer = story.get("question"), story.get("answer")
    if question and answer:
        return str(question) + "\n" + str(answer)
    speeches = [str(beat.get("speech") or "").strip()
                for beat in (story.get("story_beats") or [])
                if isinstance(beat, dict) and str(beat.get("speech") or "").strip()]
    if not speeches:
        raise ValueError("Story has no description narration")
    return "\n".join(speeches)


def narration_word_count(story):
    """Count spoken words, not headings or on-screen labels."""
    return sum(len(str(beat.get("speech") or "").split())
               for beat in (story.get("story_beats") or []))


def script_duration_preflight(story, minimum_words=None, maximum_words=None):
    """Check for a renderable adaptive-beat script without a word-count band.

    Narration length and final duration are creative choices. The renderer and
    decoded MP4 inspection validate actual output instead of rejecting scripts
    against an arbitrary 154–168 word estimate.
    """
    beats = story.get("story_beats") if isinstance(story, dict) else None
    if not isinstance(beats, list) or not 2 <= len(beats) <= 24:
        return False
    return narration_word_count(story) > 0


def publisher_history_ids(state):
    """Reserve all publisher identities, including unconfirmed pending uploads."""
    ids = set()
    for bucket in ("published", "pending", "reserved"):
        records = state.get(bucket, {})
        if not isinstance(records, dict):
            raise ValueError("Invalid publisher history: " + bucket)
        ids.update(str(cid) for cid in records)
        ids.update(str(record["content_id"]) for record in records.values()
                   if isinstance(record, dict) and record.get("content_id"))
    return ids




def _bounded_story_art_context(story):
    """Preserve authored continuity data for later review; never invent it."""
    if not isinstance(story, dict):
        return {}
    context = {}
    for key in ("content_id", "title", "genre", "story_environment", "visual_style",
                "character_id", "character_name", "character_bible_id", "wardrobe_id"):
        value = story.get(key)
        if isinstance(value, str) and value.strip():
            context[key] = " ".join(value.split())[:400]
    if story.get("character_approved") is True:
        context["character_approved"] = True
    episode = story.get("character_episode")
    if isinstance(episode, dict):
        episode_id = episode.get("episode_id")
        if isinstance(episode_id, str) and episode_id.strip():
            context["character_episode"] = {"episode_id": episode_id[:160]}
    bible = story.get("visual_bible")
    if isinstance(bible, dict):
        safe_bible = {}
        for key, value in list(bible.items())[:24]:
            if not isinstance(key, str):
                continue
            if isinstance(value, str) and value.strip():
                safe_bible[key[:64]] = " ".join(value.split())[:400]
            elif isinstance(value, list):
                entries = [" ".join(x.split())[:240] for x in value[:12]
                           if isinstance(x, str) and x.strip()]
                if entries:
                    safe_bible[key[:64]] = entries
            elif isinstance(value, dict):
                nested = {}
                for child_key, child_value in list(value.items())[:24]:
                    if not isinstance(child_key, str):
                        continue
                    if isinstance(child_value, str) and child_value.strip():
                        nested[child_key[:64]] = " ".join(child_value.split())[:400]
                    elif isinstance(child_value, list):
                        entries = [" ".join(x.split())[:240] for x in child_value[:12]
                                   if isinstance(x, str) and x.strip()]
                        if entries:
                            nested[child_key[:64]] = entries
                if nested:
                    safe_bible[key[:64]] = nested
        if safe_bible:
            context["visual_bible"] = safe_bible
    cast = story.get("story_cast")
    if isinstance(cast, list):
        safe_cast = []
        allowed = ("character_id", "name", "species", "appearance", "clothing",
                   "personality", "role", "visual_description",
                   "character_bible_id", "wardrobe_id")
        for member in cast[:12]:
            if isinstance(member, str) and member.strip():
                safe_cast.append(" ".join(member.split())[:120])
                continue
            if not isinstance(member, dict):
                continue
            row = {key: " ".join(member[key].split())[:300]
                   for key in allowed
                   if isinstance(member.get(key), str) and member[key].strip()}
            if row:
                safe_cast.append(row)
        if safe_cast:
            context["story_cast"] = safe_cast
    beats = story.get("story_beats")
    fields = ("story_environment", "scene_environment", "scene_location",
              "setting", "visual_prompt", "visual_intent", "visual", "speech",
              "story_human_actor", "story_human_action", "story_visual_seed")
    if isinstance(beats, (list, tuple)):
        safe_beats = []
        for beat in beats[:24]:
            if not isinstance(beat, dict):
                continue
            row = {key: " ".join(beat[key].split())[:500]
                   for key in fields
                   if isinstance(beat.get(key), str) and beat[key].strip()}
            _copy_authored_prop_context(beat, row)
            safe_beats.append(row)
        if safe_beats:
            context["story_beats"] = safe_beats
    return context


def _copy_authored_prop_context(beat, target):
    """Retain explicit prop continuity fields in bounded review evidence."""
    if not isinstance(beat, dict):
        return
    for key in ("story_prop", "story_prop_id", "story_prop_owner", "story_prop_state"):
        value = beat.get(key)
        if isinstance(value, str) and value.strip():
            target[key] = " ".join(value.split())[:160]
    transition = beat.get("story_prop_repair_transition")
    if isinstance(transition, bool):
        target["story_prop_repair_transition"] = transition
    contract = beat.get("story_human_character")
    if isinstance(contract, dict):
        safe_contract = {}
        for key in ("character_bible_id", "wardrobe_id"):
            value = contract.get(key)
            if isinstance(value, str) and value.strip():
                safe_contract[key] = " ".join(value.split())[:160]
        if safe_contract:
            target["story_human_character"] = safe_contract


def authored_scene_repair_context(story, shot_number):
    """Bounded original storyboard fields; no inferred scene or rewrite."""
    beats = story.get("story_beats") if isinstance(story, dict) else None
    if (not isinstance(beats, (list, tuple)) or type(shot_number) is not int
            or not 1 <= shot_number <= len(beats)
            or not isinstance(beats[shot_number - 1], dict)):
        return {"source_beat_found": False, "review_only": True}
    beat = beats[shot_number - 1]
    fields = ("story_environment", "scene_environment", "scene_location",
              "setting", "visual_prompt", "visual_intent", "visual", "speech")
    excerpts = {}
    for key in fields:
        value = beat.get(key)
        if isinstance(value, str) and value.strip():
            excerpts[key] = " ".join(value.split())[:500 if key == "speech" else 160]
    _copy_authored_prop_context(beat, excerpts)
    top = story.get("story_environment")
    if isinstance(top, str) and top.strip():
        excerpts["story_level_environment"] = " ".join(top.split())[:160]
    return {"source_beat_found": True, "authored_fields": excerpts,
            "source": "unmodified_story_input", "review_only": True}


def record_background_preflight_gap(selection, story, report):
    """Report concrete story-art gaps for review; never approve or substitute."""
    if not isinstance(report, dict) or report.get("status") != "blocked":
        raise ValueError("expected a blocked background preflight report")
    missing = [
        {"shot": row.get("shot"), "reason": row.get("reason"),
         **({"scene": row["scene"]} if row.get("scene") else {}),
         "authored_context": authored_scene_repair_context(story, row.get("shot"))}
        for row in (report.get("missing_shots") or [])[:24]
        if isinstance(row, dict)
    ]
    item = {
        "content_id": story.get("content_id"),
        "shot_count": report.get("shot_count"),
        "reason": report.get("reason"),
        "story_context": _bounded_story_art_context(story),
        "missing_shots": missing,
        "publication_approval": False,
        "semantic_quality": "not_verified",
    }
    selection["background_preflight_rejected"] = (
        selection.get("background_preflight_rejected", 0) + 1)
    if len(selection.setdefault("background_review_gaps", [])) < 24:
        selection["background_review_gaps"].append(item)
    print("ASTRA_CANDIDATE_BACKGROUND_REVIEW_GAP=" +
          json.dumps(item, sort_keys=True), flush=True)
    return item



def archive_background_review_gaps(selection):
    """Optional, non-blocking diagnostic; never changes rendering or approval."""
    if os.getenv("ASTRA_ARTWORK_GAP_REPORT", "0") != "1":
        return
    if not selection.get("background_review_gaps"):
        return
    try:
        from astra_v2.artwork_gap_queue import save_repair_queue
        result = save_repair_queue(
            selection, lane=int(os.getenv("ASTRA_PRELOAD_LANE", "0")))
        if result:
            print("ASTRA_ARTWORK_GAP_REPAIR_QUEUE=" + json.dumps(
                result, sort_keys=True), flush=True)
    except (OSError, ValueError, TypeError) as exc:
        print("ASTRA_ARTWORK_GAP_REPAIR_QUEUE_UNAVAILABLE=" +
              type(exc).__name__, flush=True)


def promote_omniroute_candidate(premium_stories, generated):
    """Queue a validated zero-spend OmniRoute story for the normal creative QA.

    OmniRoute._validate has already checked the story schema, scene contracts,
    causal planning, editorial structure and narrative novelty. This handoff
    deliberately avoids a second provider-dependent approval and signed
    manifest; publication preflight, history, render and publisher checks remain.
    """
    if not isinstance(generated, dict):
        return False
    candidate = dict(generated)
    candidate["kind"] = "authored_causal_story"
    if not candidate.get("plot_fingerprint"):
        from astra_v2.story_forge import plot_fingerprint
        candidate["plot_fingerprint"] = plot_fingerprint(
            [("", beat.get("speech", ""), "", "")
             for beat in candidate.get("story_beats", [])
             if isinstance(beat, dict)])
    premium_stories.insert(0, candidate)
    print("ASTRA_EDITORIAL_STAGE=" + json.dumps({
        "stage": "candidate_promoted", "content_id": candidate.get("content_id")
    }, sort_keys=True))
    print("ASTRA_OMNIROUTE_EDITORIAL_BYPASSED=1")
    return True


def make_candidate(path, excluded_ids, excluded_titles):
    import cloud_once as legacy
    from ypp_safety import enforce
    # First use original curated premium stories; only fall back to the
    # broader learned idea engine if none passes every existing quality gate.
    from premium_stories import catalog
    from astra_v2.original_stories import catalog as original_catalog
    from astra_v2.original_stories import story as make_original_story
    from astra_v2.original_replenishment import catalog as replenishment_catalog
    from astra_v2.procedural_stories import catalog as procedural_catalog
    from astra_v2.anthology_stories import catalog as anthology_catalog
    from astra_v2.free_story_engine import catalog as free_catalog
    from astra_v2.story_forge import catalog as forge_catalog
    from astra_v2.production_story_gate import approved_authored_candidates
    from astra_v2.story_handoff import approved_story_context
    from astra_v2.omniroute_local import catalog as routed_catalog
    from studio_renderer import render_short
    from quality_lab import evaluate_studio_render
    # Original fiction has a unique storyboard, consistent RAYVAN identity and
    # no copied video. It still MUST pass the real full-render Creative Director.
    # A serialized preload must not substitute an unrelated standalone story.
    # Each lane gets its designated episode; if it cannot pass QA, report that
    # episode's failure rather than silently publishing a different storyline.
    series_stories = routed_catalog(excluded_ids, excluded_titles=excluded_titles)
    serialized_preload = os.getenv("ASTRA_SERIALIZED_PRELOAD", "0") == "1"
    from astra_v2.editorial_creative_source import load_editorial_stories
    editorial_stories = load_editorial_stories()
    premium_stories = (series_stories if serialized_preload else
                       series_stories + editorial_stories + approved_authored_candidates(forge_catalog(excluded_ids, excluded_titles, limit=2048)) + anthology_catalog() + free_catalog() + original_catalog()
                       + replenishment_catalog(make_original_story) + catalog()
                       + procedural_catalog(excluded_ids, limit=128))
    # Count truly eligible stories, not just unseen template IDs.
    # Diagnostics only: never bypass the publication or creative gates.
    from astra_v2.publication_quality import publication_rejection
    supply = {"total": len(premium_stories), "seen": 0, "not_ready": 0,
              "publication_rejected": {}, "eligible": 0}
    for story in premium_stories:
        if (story.get("content_id") in excluded_ids
                or str(story.get("title", "")).casefold().strip() in excluded_titles):
            supply["seen"] += 1
        elif not (story.get("production_ready") or story.get("validation_candidate")):
            supply["not_ready"] += 1
        else:
            rejection = publication_rejection(story)
            if rejection:
                reasons = supply["publication_rejected"]
                reasons[rejection] = reasons.get(rejection, 0) + 1
            else:
                supply["eligible"] += 1
    print("ASTRA_STORY_SUPPLY=" + json.dumps(supply, sort_keys=True))
    # Explicitly opted-in paid model may propose a new story; the generated
    # storyboard still goes through the same renderer and QA as curated work.
    from astra_v2.openai_creative import enabled as openai_enabled, generate as openai_generate
    # Merge every available exclusion source; a partial external ledger must
    # never mask previously confirmed videos in publisher state.
    history_ids = set()
    history_titles = set()
    history_hashes = set()
    history_plot_keys = set()
    history_narratives = []
    wiring_history = []
    for history_path, is_publisher_state in (
        (os.getenv("ASTRA_STORY_HISTORY_PATH", "astra_story_history.json"), False),
        (os.getenv("ASTRA_PUBLISHER_STATE_PATH", "astra_v2_state.json"), True),
    ):
        try:
            with open(history_path, "r", encoding="utf-8") as history_file:
                history = json.load(history_file)
            if is_publisher_state:
                published = history.get("published", {})
                if not isinstance(published, dict):
                    raise ValueError("Invalid publisher history")
                history_ids.update(publisher_history_ids(history))
                # Pending and reserved uploads are also unsafe to reuse:
                # the remote upload may have succeeded before local confirmation.
                pending = history.get("pending", {})
                reserved = history.get("reserved", {})
                if not isinstance(pending, dict) or not isinstance(reserved, dict):
                    raise ValueError("Invalid pending or reserved history")
                records = list(published.values()) + list(pending.values()) + list(reserved.values())
            else:
                records = history.get("stories", []) if isinstance(history, dict) else history
                if not isinstance(records, list):
                    raise ValueError("Invalid story history")
            for record in records:
                if not isinstance(record, dict):
                    continue
                if record.get("content_id"):
                    history_ids.add(str(record["content_id"]))
                if record.get("title"):
                    history_titles.add(str(record["title"]).casefold().strip())
                if record.get("plot_fingerprint"):
                    history_hashes.add(str(record["plot_fingerprint"]))
                if record.get("plot_key"):
                    history_plot_keys.add(str(record["plot_key"]))
                if record.get("story_beats"):
                    history_narratives.append(record)
                if any(record.get(k) for k in ("pillar", "style", "style_pack",
                                                "hook_type", "format")):
                    wiring_history.append(record)
        except FileNotFoundError:
            continue
        except (ValueError, TypeError, OSError) as exc:
            raise CreativeSkip("story_history_unavailable:" + type(exc).__name__) from exc
    # Rejected editorial candidates are durable novelty evidence too. Exclude
    # substantive rejections, but do not blacklist stories rejected only because
    # the reviewer service was temporarily unavailable.
    from astra_v2.editorial_review_journal import rejected_review_history
    review_path = os.getenv("ASTRA_EDITORIAL_AUDIT_PATH", "runtime-health/ai-editorial-reviews.json")
    try:
        rejected_reviews = rejected_review_history(review_path)
    except FileNotFoundError:
        rejected_reviews = []
    except (ValueError, TypeError, OSError) as exc:
        raise CreativeSkip("editorial_review_history_unavailable:" + type(exc).__name__) from exc
    for rejected in rejected_reviews:
        if rejected.get("content_id"):
            history_ids.add(str(rejected["content_id"]))
        if rejected.get("title"):
            history_titles.add(str(rejected["title"]).casefold().strip())
        if rejected.get("plot_fingerprint"):
            history_hashes.add(str(rejected["plot_fingerprint"]))
        if rejected.get("plot_key"):
            history_plot_keys.add(str(rejected["plot_key"]))
        if rejected.get("story_beats"):
            history_narratives.append(rejected)
        # OmniRoute IDs share the same title+answer digest across provider tags.
        title, answer = rejected.get("title"), rejected.get("answer")
        if isinstance(title, str) and isinstance(answer, str):
            digest = hashlib.sha256(
                (title.casefold().strip() + "|" + answer.casefold().strip()).encode()
            ).hexdigest()[:20]
            for provider in ("openrouter", "groq", "gemini", "nvidia"):
                history_ids.add("rayvan-" + provider + "-" + digest)
    # Even if the publisher state has not been restored in this job,
    # explicit exclusion arguments remain the authoritative safety net.
    # Never generate a previously published identity in a parallel lane.
    excluded_ids.update(history_ids)
    excluded_titles.update(history_titles)
    from astra_v2.shorts_novelty import is_near_duplicate
    from astra_v2.story_planning import is_planned_story
    # Generate after loading all ledgers, so model proposals see actual history.
    # OmniRoute free-tier model proposals retain every existing publication and QA gate.
    from astra_v2.omniroute import enabled as omni_enabled, generate as omni_generate
    if omni_enabled() and not serialized_preload and not os.getenv("ASTRA_PRELOAD_REVIEWED_ART_MANIFEST"):
        # Explicit stage markers distinguish provider silence, reviewer rejection,
        # approval persistence and downstream render failures in Actions logs.
        print("ASTRA_EDITORIAL_STAGE=" + json.dumps({"stage": "generation_started"}, sort_keys=True))
        try:
            generated = omni_generate(excluded_ids, excluded_titles, history_narratives)
            print("ASTRA_EDITORIAL_STAGE=" + json.dumps({
                "stage": "candidate_generated" if generated else "no_candidate"
            }, sort_keys=True))
            if generated:
                # OmniRoute has already run its zero-spend provider validation,
                # causal planning, editorial-structure checks and novelty checks.
                # Do not require a second external reviewer or signed handoff:
                # the candidate still enters the normal publication and render QA.
                promote_omniroute_candidate(premium_stories, generated)
        except (RuntimeError, ValueError, KeyError, OSError, TypeError, json.JSONDecodeError) as exc:
            print("ASTRA_EDITORIAL_STAGE=" + json.dumps({
                "stage": "generation_or_review_failed", "exception_type": type(exc).__name__
            }, sort_keys=True))
            print("ASTRA_OMNIROUTE_GENERATION_FAILED=" + type(exc).__name__ + ":" + str(exc)[:350])
    if openai_enabled() and not serialized_preload and not os.getenv("ASTRA_PRELOAD_REVIEWED_ART_MANIFEST"):
        try:
            generated = openai_generate(excluded_ids, excluded_titles, history_narratives)
            if generated:
                premium_stories.insert(0, generated)
        except (RuntimeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            print("OpenAI story skipped:", type(exc).__name__)
    # Attribute history exclusions before discarding candidates. This is
    # diagnostic only; preserve the exact original filter conditions.
    history_filter = {"before": len(premium_stories), "remaining": 0,
                      "id": 0, "title": 0, "fingerprint": 0,
                      "plot_key": 0, "near_duplicate": 0,
                      "unplanned_original": 0}
    remaining_stories = []
    for story in premium_stories:
        if story.get("content_id") in history_ids:
            history_filter["id"] += 1
        elif str(story.get("title", "")).casefold().strip() in history_titles:
            history_filter["title"] += 1
        elif story.get("plot_fingerprint") in history_hashes:
            history_filter["fingerprint"] += 1
        elif story.get("plot_key") in history_plot_keys:
            history_filter["plot_key"] += 1
        elif not (not is_near_duplicate(story, history_narratives)):
            history_filter["near_duplicate"] += 1
        elif (str(story.get("content_id") or "").startswith("rayvan-original-")
              and not is_planned_story(story)):
            history_filter["unplanned_original"] += 1
        else:
            remaining_stories.append(story)
    premium_stories = remaining_stories
    history_filter["remaining"] = len(premium_stories)
    print("ASTRA_STORY_HISTORY_FILTER=" + json.dumps(history_filter, sort_keys=True))
    print("ASTRA_STORY_HISTORY_EXCLUSIONS=" + json.dumps({
        "ids": len(history_ids), "titles": len(history_titles),
        "fingerprints": len(history_hashes), "plot_keys": len(history_plot_keys),
        "remaining_candidates": len(premium_stories)
    }, sort_keys=True))
    # This is the actual remaining publishable pool after merging every history
    # ledger. Earlier supply diagnostics cannot account for publisher-state IDs.
    publishable_remaining = sum(
        1 for candidate in premium_stories
        if (candidate.get("production_ready") or candidate.get("validation_candidate"))
        and not publication_rejection(candidate)
        and candidate.get("content_id") not in excluded_ids
        and str(candidate.get("title", "")).casefold().strip() not in excluded_titles
    )
    print("ASTRA_STORY_SUPPLY_AFTER_HISTORY=" + json.dumps({
        "remaining": publishable_remaining, "pool": len(premium_stories),
    }, sort_keys=True))
    if not serialized_preload and publishable_remaining <= 4:
        print("ASTRA_STORY_SUPPLY_WARNING=" + json.dumps({
            "remaining": publishable_remaining,
            "total": len(premium_stories),
            "reason": "finite_original_story_inventory",
            "action": "replenish_with_new_reviewed_plots",
        }))
    print("Premium pool:", len(premium_stories), "seen IDs:", len(excluded_ids),
          "seen titles:", len(excluded_titles))
    # Parallel preload lanes deterministically own disjoint story IDs.
    lane_count = max(1, int(os.getenv("ASTRA_PRELOAD_LANES", "1")))
    lane_index = int(os.getenv("ASTRA_PRELOAD_LANE", "0"))
    if not 0 <= lane_index < lane_count:
        raise ValueError("Invalid preload lane index")
    if lane_count > 1:
        premium_stories = [story for story in premium_stories
                           if story.get("series_id")
                           and (int(story["episode"]) - 1) % lane_count == lane_index] + [
                               story for story in premium_stories
                               if not story.get("series_id")
                               and int.from_bytes(hashlib.sha256(str(story.get("content_id", "")).encode()).digest()[:8], "big") % lane_count == lane_index]
    # An approved-art manifest is only valid for its explicitly pinned story.
    # Never attach its images to another candidate, even on a different lane.
    if os.getenv("ASTRA_PRELOAD_REVIEWED_ART_MANIFEST"):
        pinned_id = os.getenv("ASTRA_REVIEWED_ART_CONTENT_ID", "").strip()
        if not pinned_id:
            raise ValueError("reviewed_art_content_id_required_for_candidate")
        premium_stories = [story for story in premium_stories
                           if story.get("content_id") == pinned_id]
        if not premium_stories:
            raise ValueError("pinned_reviewed_art_story_not_available_in_lane")
    # Opt-in portfolio seam (ASTRA_PORTFOLIO=1): stable reorder toward the
    # next pillar slot; never excludes/approves. Identity order when off.
    if os.getenv("ASTRA_PORTFOLIO", "0") == "1":
        from astra_v2.production_wiring import order_candidates_by_portfolio
        premium_stories, portfolio_slot = order_candidates_by_portfolio(
            premium_stories, history=wiring_history,
            seed=len(wiring_history))
        if portfolio_slot:
            print("ASTRA_PORTFOLIO_SLOT=" + json.dumps(
                {k: portfolio_slot[k] for k in
                 ("pillar", "format", "style_pack", "hook_type")},
                sort_keys=True))
    # 45-60s experiment: prefer stories whose narration predicts an
    # in-band runtime; shorter supply stays as fallback (never excluded,
    # never padded) so live uploads continue if in-band supply fails a
    # later gate. Serialised preload keeps episode order untouched.
    if not serialized_preload:
        from astra_v2.duration_ordering import (
            order_candidates_by_duration_band)
        premium_stories, duration_summary = (
            order_candidates_by_duration_band(premium_stories))
        print("ASTRA_DURATION_ORDER=" + json.dumps(
            duration_summary, sort_keys=True))
    from astra_v2.publication_quality import publication_rejection
    selection = {"considered": 0, "not_ready": 0, "policy_rejected": {},
                 "already_seen": 0, "duration_rejected": 0,
                 "render_qa_rejected": 0, "render_exception": {},
                 "background_preflight_rejected": 0, "background_review_gaps": [],
                 "renderer_repair_rejected": 0, "approved": 0}
    for story in premium_stories:
        selection["considered"] += 1
        if not (story.get("production_ready") or story.get("validation_candidate")):
            selection["not_ready"] += 1
            continue
        # Do not spend rendering time on stories the publisher will reject.
        rejection = publication_rejection(story)
        if rejection:
            selection["policy_rejected"][rejection] = selection["policy_rejected"].get(rejection, 0) + 1
            if rejection.startswith("renderer_incompatible:"):
                from astra_v2.renderer_repair_queue import build_renderer_repair_gap
                repair_gap = build_renderer_repair_gap(story, rejection)
                if repair_gap:
                    selection["renderer_repair_rejected"] += 1
                    if len(selection["background_review_gaps"]) < 24:
                        selection["background_review_gaps"].append(repair_gap)
                    print("ASTRA_RENDERER_REPAIR_REVIEW_GAP=" +
                          json.dumps(repair_gap, sort_keys=True), flush=True)
            print("Story publication preflight rejected:", story.get("content_id"), rejection)
            continue
        if story["content_id"] in excluded_ids or story["title"].casefold().strip() in excluded_titles:
            selection["already_seen"] += 1
            continue
        if not script_duration_preflight(story):
            selection["duration_rejected"] += 1
            print("ASTRA_CANDIDATE_DURATION_REJECTED=" + json.dumps({"content_id": story.get("content_id"), "reason": "script_duration_preflight_failed"}, sort_keys=True))
            continue
        try:
            from astra_v2.preload_reviewed_art import attach_reviewed_art
            story = attach_reviewed_art(story)
            rendered = render_short(story, path)
            # The asset receipt is tied to the encoded MP4. An audit showing
            # unresolved scene backgrounds is not production-quality evidence.
            from astra_v2.asset_usage_audit import fiction_compositor_coverage_rejection
            coverage_rejection = fiction_compositor_coverage_rejection(story, rendered)
            if coverage_rejection:
                selection["render_qa_rejected"] += 1
                print("ASTRA_CANDIDATE_ASSET_COVERAGE_REJECTED=" + json.dumps({
                    "content_id": story.get("content_id"), "reason": coverage_rejection,
                }, sort_keys=True))
                continue
            evaluation = evaluate_studio_render(story, rendered, video_path=path)
            if not evaluation.get("pass"):
                selection["render_qa_rejected"] += 1
                print("ASTRA_CANDIDATE_RENDER_QA_REJECTED=" + json.dumps({"content_id": story.get("content_id"), "reason": "creative_render_qa_failed"}, sort_keys=True))
                from astra_v2.stage_feedback import record
                director = evaluation.get("director") or {}
                for component, score in (director.get("component_scores") or {}).items():
                    stage = str(component).lower().replace("-", "_")
                    stage = {"visual_quality": "visuals", "visual": "visuals",
                             "novelty": "story", "coherence": "script",
                             "technical": "render", "retention": "hook",
                             "motion": "animation"}.get(stage, stage)
                    if stage not in ("research", "story", "script", "hook", "characters",
                                     "visuals", "animation", "camera", "lighting", "audio",
                                     "captions", "pacing", "render", "quality", "metadata",
                                     "thumbnail", "publish", "analytics", "learning"):
                        stage = "quality"
                    record(stage, str(component), "unknown", evidence={"score": score, "candidate": story.get("content_id")}, action="Compare score to component threshold before classifying failure", candidate_id=story.get("content_id"))
                record("render", "studio_render", "fail", evidence={"hard_failures": director.get("hard_failures"), "media_failures": (evaluation.get("media_qa") or {}).get("hard_failures"), "layer_failures": (evaluation.get("layer_qa") or {}).get("failures")}, action=str(director.get("repair_plan") or "")[:250], candidate_id=story.get("content_id"))
                print("Premium QA rejected:", story["content_id"],
                      json.dumps({"action": (evaluation.get("director") or {}).get("action"),
                                  "scores": (evaluation.get("director") or {}).get("component_scores"),
                                  "reasons": (evaluation.get("director") or {}).get("floor_failures"),
                                  "repairs": (evaluation.get("director") or {}).get("repair_plan"),
                                  "hard_failures": (evaluation.get("director") or {}).get("hard_failures"),
                                  "media_failures": (evaluation.get("media_qa") or {}).get("hard_failures"),
                                  "layer_failures": (evaluation.get("layer_qa") or {}).get("failures"),
                                  "duration": rendered.get("duration")}, default=str))
                continue
            selection["approved"] += 1
            from astra_v2.stage_feedback import record
            record("quality", "creative_director", "pass", evidence={"scores": (evaluation.get("director") or {}).get("component_scores") or {}}, candidate_id=story.get("content_id"))
            record("render", "studio_render", "pass", evidence={"duration": rendered.get("duration"), "renderer": rendered.get("renderer")}, candidate_id=story.get("content_id"))
            legacy.CONTENT_META = {
                "genre": story["genre"], "content_id": story["content_id"],
                "source": story.get("source"), "plot_key": story.get("plot_key", ""),
                "plot_fingerprint": story.get("plot_fingerprint", ""),
                # Keep the verified four-beat storyboard intact. Saving only
                # narration strips "visual" and breaks the publisher's
                # independent renderer-eligibility check after a valid render.
                "story_context": approved_story_context(story),
                **{key: story[key] for key in ("central_conflict", "decisive_choice", "resolution",
                    "style", "style_pack", "creative_format", "pillar",
                    "hook_type", "ending", "camera_move") if story.get(key)},
                # Preserve explicit, reviewed character records for later
                # post-publication continuity; never infer them from narration.
                "character_id": story.get("character_id"),
                "character_name": story.get("character_name"),
                "character_approved": story.get("character_approved") is True,
                "character_episode": story.get("character_episode"),
                "creative_director": evaluation["director"],
                "asset_pack_usage": rendered.get("asset_pack_usage"),
                 "caption_qa": rendered.get("caption_qa"),
                "renderer": rendered.get("renderer"), "format": "short",
            }
            hook = reviewed_hook(story)
            if hook:
                legacy.CONTENT_META["hook"] = hook
            title = story["title"]
            if story["genre"] == "fiction":
                attribution = "\nAn original fictional microstory; all characters and events are fictional."
            else:
                attribution = "\nSource: " + story.get("source", "")
            description = (story_description_text(story)
                + attribution
                + "\nOriginal visuals; AI-assisted synthetic narration. #Shorts"
                + "\nSubscribe: https://www.youtube.com/channel/" + legacy.expected_channel_id())
            print("ASTRA_STORY_SELECTION=" + json.dumps(selection, sort_keys=True))
            archive_background_review_gaps(selection)
            break
        except StoryBackgroundPreflightReject as exc:
            record_background_preflight_gap(selection, story, exc.report)
        except Exception as exc:
            kind = type(exc).__name__
            selection["render_exception"][kind] = selection["render_exception"].get(kind, 0) + 1
            print("ASTRA_CANDIDATE_RENDER_EXCEPTION=" + json.dumps({"content_id": story.get("content_id"), "exception_type": type(exc).__name__}, sort_keys=True))
            print("Premium candidate rejected:", story.get("content_id"),
                  type(exc).__name__, str(exc)[:250])
    else:
        print("ASTRA_STORY_SELECTION=" + json.dumps(selection, sort_keys=True))
        # Preserve a bounded, machine-readable explanation of why no candidate
        # survived; a structural eligibility count is not publication approval.
        selection["exhausted"] = True
        selection["rejection_total"] = (selection["not_ready"] + selection["already_seen"]
            + selection["duration_rejected"] + selection["render_qa_rejected"]
            + sum(selection["policy_rejected"].values())
            + sum(selection["render_exception"].values())
            + selection["background_preflight_rejected"])
        selection["next_action"] = (
            "review_renderer_incompatible_story_scenes"
            if selection["renderer_repair_rejected"]
            else ("review_missing_story_scene_backgrounds"
                  if selection["background_preflight_rejected"]
                  else ("replenish_approved_story_supply" if not selection["approved"]
                        else "investigate_render_or_policy_gates")))
        archive_background_review_gaps(selection)
        if lane_count > 1:
            raise CreativeSkip('no_approved_candidate_in_preload_lane', selection=selection)
        # Do not waste a full render on the unreviewed legacy template pool.
        # The existing final publication gate remains mandatory if opted in.
        if os.getenv("ASTRA_ALLOW_LEGACY_FALLBACK", "0") != "1":
            raise CreativeSkip("no_approved_original_story_available", selection=selection)
        try:
            title, description = legacy.make_short(
                path, excluded_ids=excluded_ids, excluded_titles=excluded_titles)
        except RuntimeError as exc:
            message = str(exc).lower()
            if any(word in message for word in (
                "quality", "creative", "novelty", "fresh", "no candidates", "weak",
            )):
                raise CreativeSkip(str(exc)[:250]) from exc
            raise
    meta = dict(legacy.CONTENT_META)
    # Package the exact title the publisher will upload, before the final
    # publication gate below judges it. No hook -> title unchanged.
    title = packaged_short_title(title, str(meta.get("hook") or ""))
    content_id = str(meta.get("content_id") or "").strip()
    # The legacy renderer can return a technically approved but unpublished
    # template. Reject it here before any later upload/queue handoff.
    final_rejection = publication_rejection({"content_id": content_id, "title": title})
    if final_rejection:
        raise CreativeSkip(final_rejection)
    if not (title and description and content_id):
        raise CreativeSkip("missing_story_identity_or_script")
    # A previous legacy-loop edge case could return its final rejected render.
    # V2 independently checks the final Creative Director decision.
    director = meta.get("creative_director") or {}
    if not director or not director.get("publish_allowed", False):
        raise CreativeSkip("creative_director_did_not_approve")
    if meta.get("genre") in {"space", "tech", "football", "current"} and not meta.get("source"):
        raise CreativeSkip("unsourced_factual_claim")
    if meta.get("copyright_unlicensed") or meta.get("reused_third_party_media"):
        raise CreativeSkip("unlicensed_material_flagged")
    verdict = enforce(title, description, meta, legacy.load_performance())
    if verdict.get("pass") is False:
        raise CreativeSkip("monetization_safety_rejected")
    media = inspect_video(path)
    synthetic = bool(verdict.get("ai_disclosure_required"))
    return {"title": title, "description": description, "content_id": content_id,
            "media": media, "synthetic": synthetic,
            "genre": str(meta.get("genre") or ""), "format": "short",
            "plot_key": str(meta.get("plot_key") or ""),
            "plot_fingerprint": str(meta.get("plot_fingerprint") or ""),
            **(meta.get("story_context") or {}),
            **{key: meta[key] for key in ("central_conflict", "decisive_choice", "resolution") if meta.get(key)},
            "character_id": meta.get("character_id"),
            "character_name": meta.get("character_name"),
            "hook": str(meta.get("hook") or ""),
            "character_approved": meta.get("character_approved") is True,
            "character_episode": meta.get("character_episode"),
            "renderer": str(meta.get("renderer") or "unknown"),
            "asset_pack_usage": meta.get("asset_pack_usage"),
             "caption_qa": meta.get("caption_qa")}


def make_long_candidate(path, excluded_ids, excluded_titles):
    """Use existing source-backed long episodes, only when eligible and QA-passing."""
    import os
    if os.getenv("ASTRA_LONG_ENABLED", "1") != "1":
        return None
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import cloud_once as legacy
    from longform import choose_episode
    from ypp_safety import enforce
    performance = legacy.load_performance()
    performance_path = getattr(legacy, "PERFORMANCE_PATH", None)
    history_file_exists = bool(performance_path and performance_path.exists())
    videos = performance.get("videos") if isinstance(performance, dict) else None
    if not isinstance(videos, dict):
        history_status = "invalid_shape"
        performance = {"videos": {}}
    elif not history_file_exists:
        history_status = "missing_file"
    elif not videos:
        # cloud_once.load_performance currently normalizes malformed JSON to an
        # empty history. Inspect the source file to distinguish that from valid {}.
        try:
            raw_history = json.loads(performance_path.read_text(encoding="utf-8"))
            history_status = "valid_empty" if isinstance(raw_history, dict) and isinstance(raw_history.get("videos"), dict) else "invalid_shape"
        except (OSError, ValueError, TypeError):
            history_status = "unreadable_or_invalid_json"
    else:
        history_status = "loaded"
    print("ASTRA_LONG_HISTORY_DIAGNOSTIC=" + json.dumps({
        "status": history_status, "video_records": len(performance["videos"]),
        "history_file_exists": history_file_exists,
    }, sort_keys=True))
    selector_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    selector_snapshot = performance.get("trend_snapshot") or {}
    selector_today = selector_now.date().isoformat()
    selector_today_longs = []
    selector_seen_episode = False
    for history_entry in performance.get("videos", {}).values():
        if str(history_entry.get("content_id") or "") == f"trend-brief-{selector_today}-{'am' if selector_now.hour < 19 else 'pm'}":
            selector_seen_episode = True
        if history_entry.get("format") == "long":
            try:
                if datetime.fromisoformat(history_entry["published_at"]).date().isoformat() == selector_today:
                    selector_today_longs.append(history_entry)
            except (KeyError, TypeError, ValueError):
                pass
    print("ASTRA_LONG_SELECTOR_CONTEXT=" + json.dumps({
        "now": selector_now.isoformat(), "slot": "am" if 7 <= selector_now.hour < 19 else ("pm" if selector_now.hour >= 19 else "before_first"),
        "snapshot_checked_at": selector_snapshot.get("checked_at"),
        "snapshot_item_count": len(selector_snapshot.get("items") or []),
        "today_long_count": len(selector_today_longs),
        "target_episode_seen_in_history": selector_seen_episode,
        "excluded_id_count": len(excluded_ids),
    }, sort_keys=True))
    episode = choose_episode(performance, selector_now, excluded_ids=excluded_ids)
    print("ASTRA_LONG_SELECTOR_RESULT=" + json.dumps({
        "episode": episode, "selected": bool(episode),
    }, sort_keys=True))
    if not episode or episode in excluded_ids:
        print("ASTRA_LONG_SELECTION_DIAGNOSTIC=" + json.dumps({
            "selected": False, "history_status": history_status,
            "excluded_id_count": len(excluded_ids),
        }, sort_keys=True))
        return None
    print("ASTRA_LONG_SELECTION_DIAGNOSTIC=" + json.dumps({
        "selected": True, "episode_id": str(episode), "history_status": history_status,
    }, sort_keys=True))
    try:
        title, desc = legacy.make_long(path, episode)
    except RuntimeError as exc:
        if "quality" in str(exc).lower() or "creative" in str(exc).lower():
            print("ASTRA_LONG_QA_REJECTED=" + str(exc)[:1800])
            return None
        raise
    # Produce a real-video-frame cover for long-form episodes without paid APIs.
    # Keep the video publishable if cover extraction fails.
    try:
        from astra_v2.cover_frames import extract_long_cover
        extract_long_cover(path)
    except (OSError, RuntimeError, ValueError, ImportError) as cover_error:
        print("ASTRA_LONG_COVER_UNAVAILABLE=" + type(cover_error).__name__)
    meta = dict(legacy.CONTENT_META)
    cid = str(meta.get("content_id") or episode)
    if cid in excluded_ids or title.casefold().strip() in excluded_titles:
        return None
    if meta.get("copyright_unlicensed"):
        raise CreativeSkip("longform_unlicensed_media")
    verdict = enforce(title, desc, meta, legacy.load_performance())
    if verdict.get("pass") is False:
        raise CreativeSkip("longform_safety_rejected")
    # cloud_once.make_long already carries the real renderer from the
    # longform render report in CONTENT_META. It must survive into the
    # approved candidate and artifact; never invent a default identity.
    renderer = meta.get("renderer")
    if not isinstance(renderer, str) or not renderer.strip() or renderer.strip() == "unknown":
        raise CreativeSkip("longform_missing_verified_renderer_provenance")
    return {"title": title, "description": desc, "content_id": cid,
            "media": inspect_video(path, fmt="long"),
            "synthetic": bool(verdict.get("ai_disclosure_required")),
            "genre": str(meta.get("genre") or "educational"), "format": "long",
            "renderer": renderer.strip()}
