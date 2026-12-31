"""Bridge exact-scene artwork review packets to the opt-in free image preproducer.

Dry-run is the default. Execution requires an explicit CLI flag and the
existing free-tier-only provider confirmation; generated images remain
review-only until a distinct human reviewer signs their exact hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from astra_v2.character_consistency import (
    conditioning_record,
    reference_image_sha256,
    validate_seed,
)
from astra_v2.omniroute_image_assets import (
    _call_generator,
    configured_free_image_providers,
    generate_free_image_with_failover,
    image_quality_report,
    provider_conditioning_support,
    store_asset,
)

MAX_TASKS = 576
MAX_PROMPT_CHARS = 2048


def _digest(value):
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                        indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _validated_request(task):
    if not isinstance(task, dict):
        return None, "invalid_task"
    request = task.get("illustration_request")
    if not isinstance(request, dict) or request.get("status") != "prepared_not_submitted":
        return None, (request.get("reason", "prompt_not_prepared")
                      if isinstance(request, dict) else "prompt_not_prepared")
    content_id = task.get("content_id")
    scene_id = task.get("scene_id")
    if (not isinstance(content_id, str) or not content_id.strip()
            or request.get("story_content_id") != content_id
            or not isinstance(scene_id, str) or not scene_id.strip()
            or request.get("review_scene_id") != scene_id
            or not isinstance(request.get("source_scene_ordinal"), str)
            or not request["source_scene_ordinal"].strip()
            or not _digest(request.get("story_visual_sha256"))
            or not isinstance(request.get("prompt"), str)
            or not request["prompt"].strip()
            or len(request["prompt"]) > MAX_PROMPT_CHARS
            or request.get("provider_submitted") is not False
            or request.get("asset_generated") is not False
            or request.get("continuity_status") != "not_verified"):
        return None, "invalid_scene_prompt_binding"
    prompt = request["prompt"]
    identity = {
        "content_id": content_id,
        "scene_id": scene_id,
        "source_scene_ordinal": request["source_scene_ordinal"],
        "story_visual_sha256": request["story_visual_sha256"],
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }
    request_sha256 = hashlib.sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {**identity, "request_sha256": request_sha256, "prompt": prompt}, ""


def _cached_asset(root, request):
    record = root / "requests" / ("gap-" + request["request_sha256"] + ".json")
    if not record.is_file():
        return None
    saved = json.loads(record.read_text(encoding="utf-8"))
    path = (root / saved["path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("cached_asset_path_invalid")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != saved.get("sha256") or saved.get("prompt_sha256") != request["prompt_sha256"]:
        raise ValueError("cached_asset_integrity_mismatch")
    quality = image_quality_report(raw, "scene")
    if not quality["passed"]:
        raise ValueError("cached_asset_quality_failed")
    return {**saved, "quality": quality}


def preproduce_gap_packet(packet, root, *, limit=3, execute=False, generator=None,
                          character_seed=None, reference_image=None):
    """Prepare a dry-run manifest or generate a bounded set of review-only images."""
    if (not isinstance(packet, dict)
            or packet.get("kind") != "astra_independent_scene_artwork_review_packet"
            or packet.get("semantic_quality") != "not_verified"
            or packet.get("automatic_image_generation") is not False
            or packet.get("automatic_approval") is not False
            or packet.get("publication_approval") is not False
            or packet.get("publication_triggered") is not False):
        raise ValueError("untrusted_artwork_review_packet")
    tasks = packet.get("tasks")
    if not isinstance(tasks, list) or len(tasks) > MAX_TASKS:
        raise ValueError("invalid_artwork_review_tasks")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("invalid_generation_limit")
    if type(execute) is not bool:
        raise ValueError("invalid_execution_mode")
    validate_seed(character_seed)
    reference_sha256 = reference_image_sha256(reference_image)

    root = Path(root).resolve()
    requests, seen = [], set()
    output = []
    for task in tasks:
        request, reason = _validated_request(task)
        if request is None:
            output.append({
                "content_id": task.get("content_id") if isinstance(task, dict) else None,
                "scene_id": task.get("scene_id") if isinstance(task, dict) else None,
                "status": "not_prepared",
                "reason": reason,
                "provider_submitted": False,
                "asset_generated": False,
                "approved": False,
                "production_ready": False,
            })
            continue
        if request["request_sha256"] in seen:
            raise ValueError("duplicate_scene_prompt_request")
        seen.add(request["request_sha256"])
        requests.append((task, request))

    provider = generator
    provider_available = generator is not None
    if execute and generator is None:
        provider_available = bool(configured_free_image_providers())
        provider = generate_free_image_with_failover if provider_available else None

    calls = 0
    for task, request in requests:
        base = {
            "content_id": request["content_id"],
            "story_content_id": request["content_id"],
            "scene_id": request["scene_id"],
            "source_scene_ordinal": request["source_scene_ordinal"],
            "story_visual_sha256": request["story_visual_sha256"],
            "prompt_sha256": request["prompt_sha256"],
            "request_sha256": request["request_sha256"],
        }
        if not execute:
            output.append({**base, "status": "prepared_not_submitted",
                           "provider_submitted": False, "asset_generated": False,
                           "approved": False, "production_ready": False})
            continue
        attempted = False
        try:
            cached = _cached_asset(root, request)
            if cached is not None and (character_seed is not None
                                       or reference_sha256 is not None):
                saved_conditioning = cached.get("character_conditioning") or {}
                if (saved_conditioning.get("character_seed") != character_seed
                        or saved_conditioning.get("reference_image_sha256") != reference_sha256):
                    cached = None  # regenerate under the requested conditioning
            if cached is not None:
                output.append({**base, **cached, "status": "cached_review_only",
                               "provider_submitted": False, "asset_generated": True,
                               "continuity_status": "not_verified",
                               "approved": False, "production_ready": False})
                continue
            if provider is None:
                output.append({**base, "status": "provider_not_configured",
                               "provider_submitted": False, "asset_generated": False,
                               "approved": False, "production_ready": False})
                continue
            if calls >= limit:
                output.append({**base, "status": "pending_budget",
                               "provider_submitted": False, "asset_generated": False,
                               "approved": False, "production_ready": False})
                continue
            seed_applied = reference_applied = False
            if provider is generate_free_image_with_failover:
                # One budget unit is one actual provider request, including failover.
                attempt_counter = []
                image_bytes = provider(
                    request["prompt"], max_attempts=limit - calls,
                    attempt_counter=attempt_counter,
                    **({"seed": character_seed} if character_seed is not None else {}),
                    **({"reference_image": reference_image}
                       if reference_image is not None else {}),
                )
                calls += len(attempt_counter)
                attempted = bool(attempt_counter)
                if image_bytes is not None:
                    support = [provider_conditioning_support(config)
                               for config, _ in configured_free_image_providers()]
                    if support:
                        seed_applied = all(s["seed"] for s in support)
                        reference_applied = all(s["reference_image"] for s in support)
            else:
                # Injected test/custom providers represent one request per call.
                calls += 1
                attempted = True
                image_bytes, seed_applied, reference_applied = _call_generator(
                    provider, request["prompt"], seed=character_seed,
                    reference_image=reference_image)
            if image_bytes is None:
                output.append({**base, "status": "provider_not_configured",
                               "provider_submitted": attempted, "asset_generated": False,
                               "approved": False, "production_ready": False})
                continue
            asset = store_asset(
                image_bytes, root, kind="scene", prompt=request["prompt"],
                source="omniroute",
                conditioning=conditioning_record(
                    seed=character_seed, reference_sha256=reference_sha256,
                    seed_applied=seed_applied,
                    reference_applied=reference_applied))
            saved = {**asset, "prompt_sha256": request["prompt_sha256"]}
            _atomic_json(root / "requests" / ("gap-" + request["request_sha256"] + ".json"),
                         saved)
            output.append({**base, **saved, "status": "review_only",
                           "provider_submitted": True, "asset_generated": True,
                           "continuity_status": "not_verified",
                           "approved": False, "production_ready": False})
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            # Keep prompts, credentials, and arbitrary provider responses out of diagnostics.
            output.append({**base, "status": "generation_failed",
                           "error": type(exc).__name__,
                           "provider_submitted": attempted,
                           "asset_generated": False,
                           "approved": False, "production_ready": False})

    return {
        "schema_version": 1,
        "kind": "astra_artwork_gap_preproduction_result",
        "mode": "execute_free_provider" if execute else "dry_run",
        "task_count": len(tasks),
        "prepared_count": len(requests),
        "provider_calls": calls,
        "status": ("review_only" if execute and any(
            row.get("status") in ("review_only", "cached_review_only") for row in output
        ) else "dry_run" if not execute else "no_assets_generated"),
        "assets": output,
        "continuity_status": "not_verified",
        "independent_review_required": True,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--packet", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--execute", action="store_true",
                        help="Call only explicitly configured free-tier image providers")
    args = parser.parse_args()
    if args.execute:
        if os.getenv("ASTRA_OMNI_IMAGE_ALLOW_PAID", "0") != "0":
            raise ValueError("Paid image generation is not permitted")
        if os.getenv("ASTRA_OMNI_IMAGE_FREE_CONFIRMED") != "1":
            raise ValueError("Explicit free-tier confirmation required")
    packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
    result = preproduce_gap_packet(packet, args.root, limit=args.limit,
                                   execute=args.execute)
    _atomic_json(args.output, result)
    print("ASTRA_ART_GAP_PREPRODUCTION=" + json.dumps({
        "status": result["status"], "prepared": result["prepared_count"],
        "provider_calls": result["provider_calls"],
        "publication_approval": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
