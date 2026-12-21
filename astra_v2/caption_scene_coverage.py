"""Shared deterministic validation for source-scene to caption-sidecar coverage."""


def scene_caption_mapping_complete(candidate: dict, sidecar: dict) -> bool:
    """Verify spoken source scenes map to exact, ordered caption words."""
    scenes = candidate.get("performance_scenes")
    captions = sidecar.get("captions")
    if not isinstance(scenes, list) or not scenes or not isinstance(captions, list) or not captions:
        return False
    expected = {}
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            return False
        speech = " ".join(str(scene.get("speech") or scene.get("narration") or "").split())
        if not speech:
            continue
        scene_id = str(scene.get("scene_id") or scene.get("id") or f"scene_{index:02d}").strip()
        if not scene_id or scene_id in expected:
            return False
        expected[scene_id] = {"scene_index": index, "words": speech.split(), "captions": []}
    if not expected:
        return False
    last_scene_index = 0
    for row in captions:
        if not isinstance(row, dict):
            return False
        scene_id = row.get("scene_id")
        scene_index = row.get("scene_index")
        if not isinstance(scene_id, str) or not scene_id.strip() or type(scene_index) is not int:
            return False
        scene = expected.get(scene_id)
        if (scene is None or scene_index != scene["scene_index"]
                or scene["scene_index"] < last_scene_index
                or not isinstance(row.get("caption"), str) or not row["caption"].strip()):
            return False
        last_scene_index = scene["scene_index"]
        scene["captions"].extend(row["caption"].split())
    summary = sidecar.get("scene_caption_coverage")
    if (sidecar.get("scene_caption_coverage_complete") is not True
            or not isinstance(summary, list) or len(summary) != len(expected)
            or any(not isinstance(row, dict) for row in summary)):
        return False
    if any(not isinstance(row.get("scene_id"), str)
           or type(row.get("scene_index")) is not int
           or type(row.get("expected_words")) is not int
           or type(row.get("captioned_words")) is not int
           for row in summary):
        return False
    summary_by_id = {row.get("scene_id"): row for row in summary}
    if len(summary_by_id) != len(expected):
        return False
    for scene_id, scene in expected.items():
        coverage = summary_by_id.get(scene_id)
        if (scene["captions"] != scene["words"] or not isinstance(coverage, dict)
                or coverage.get("scene_index") != scene["scene_index"]
                or coverage.get("expected_words") != len(scene["words"])
                or coverage.get("captioned_words") != len(scene["words"])
                or coverage.get("coverage_complete") is not True):
            return False
    return True
