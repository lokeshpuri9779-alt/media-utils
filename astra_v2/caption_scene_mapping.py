"""Shared validation for source-scene to burned-in caption text mapping.

This proves text identity and coverage only; it does not prove forced audio
alignment or independent audiovisual review.
"""
from __future__ import annotations


def scene_caption_mapping_report(candidate: dict, sidecar: dict) -> dict:
    scenes = candidate.get("performance_scenes")
    captions = sidecar.get("captions")
    if not isinstance(scenes, list) or not scenes or not isinstance(captions, list) or not captions:
        return {"complete": False, "scene_count": 0, "reason": "scene_or_caption_rows_missing"}
    expected = {}
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            return {"complete": False, "scene_count": 0, "reason": "source_scene_invalid"}
        speech = " ".join(str(scene.get("speech") or scene.get("narration") or "").split())
        if not speech:
            continue
        scene_id = str(scene.get("scene_id") or scene.get("id") or f"scene_{index:02d}").strip()
        if not scene_id or scene_id in expected:
            return {"complete": False, "scene_count": len(expected), "reason": "scene_identity_invalid"}
        expected[scene_id] = {"scene_index": index, "words": speech.split(), "captions": []}
    if not expected:
        return {"complete": False, "scene_count": 0, "reason": "spoken_source_scenes_missing"}
    last_scene_index = 0
    for row in captions:
        if not isinstance(row, dict):
            return {"complete": False, "scene_count": len(expected), "reason": "caption_row_invalid"}
        scene_id = row.get("scene_id")
        scene = expected.get(scene_id)
        scene_index = row.get("scene_index")
        if (scene is None or scene_index != scene["scene_index"]
                or type(scene_index) is not int or scene_index < last_scene_index
                or not isinstance(row.get("caption"), str) or not row["caption"].strip()):
            return {"complete": False, "scene_count": len(expected), "reason": "caption_scene_identity_or_order_mismatch"}
        last_scene_index = scene_index
        scene["captions"].extend(row["caption"].split())
    summary = sidecar.get("scene_caption_coverage")
    if sidecar.get("scene_caption_coverage_complete") is not True or not isinstance(summary, list):
        return {"complete": False, "scene_count": len(expected), "reason": "scene_coverage_summary_missing"}
    if any(not isinstance(row, dict) for row in summary):
        return {"complete": False, "scene_count": len(expected), "reason": "scene_coverage_summary_row_invalid"}
    summary_by_id = {row.get("scene_id"): row for row in summary}
    if (len(summary) != len(expected) or len(summary_by_id) != len(expected)
            or set(summary_by_id) != set(expected)):
        return {"complete": False, "scene_count": len(expected), "reason": "scene_coverage_summary_ambiguous"}
    for scene_id, scene in expected.items():
        coverage = summary_by_id.get(scene_id)
        if (scene["captions"] != scene["words"] or not isinstance(coverage, dict)
                or coverage.get("scene_index") != scene["scene_index"]
                or coverage.get("expected_words") != len(scene["words"])
                or coverage.get("captioned_words") != len(scene["words"])
                or coverage.get("coverage_complete") is not True):
            return {"complete": False, "scene_count": len(expected), "reason": "scene_caption_text_coverage_mismatch"}
    return {"complete": True, "scene_count": len(expected), "reason": "exact_scene_text_mapping_verified"}
