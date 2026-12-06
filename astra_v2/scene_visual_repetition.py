"""Detect near-identical scene compositions in decoded review frames.

This is a conservative visual-diversity diagnostic, not semantic scene
understanding. It never approves or rejects publication on its own.
"""
from __future__ import annotations

from PIL import Image


def _dhash(image: Image.Image) -> int:
    """Difference hash of the central action area, excluding titles/captions."""
    width, height = image.size
    crop = image.crop((int(width * .10), int(height * .22),
                       int(width * .90), int(height * .76)))
    gray = crop.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    value = 0
    bit = 0
    for y in range(8):
        for x in range(8):
            if gray.getpixel((x, y)) > gray.getpixel((x + 1, y)):
                value |= 1 << bit
            bit += 1
    return value


def visual_repetition_report(frames, max_hamming_distance: int = 6) -> dict:
    """Report similar central compositions without interpreting their meaning."""
    if not isinstance(frames, (list, tuple)) or not frames:
        raise ValueError("visual_repetition_requires_frames")
    if type(max_hamming_distance) is not int or not 0 <= max_hamming_distance <= 64:
        raise ValueError("invalid_visual_similarity_threshold")
    hashes = []
    for frame in frames:
        if not isinstance(frame, Image.Image) or frame.width < 16 or frame.height < 16:
            raise ValueError("invalid_visual_repetition_frame")
        hashes.append(_dhash(frame))
    pairs = []
    repeated_scenes = set()
    for left in range(len(hashes)):
        for right in range(left + 1, len(hashes)):
            distance = (hashes[left] ^ hashes[right]).bit_count()
            if distance <= max_hamming_distance:
                repeated_scenes.update((left + 1, right + 1))
                pairs.append({
                    "scene_a": left + 1,
                    "scene_b": right + 1,
                    "hash_distance": distance,
                })
    return {
        "method": "central_action_area_difference_hash",
        "max_hamming_distance": max_hamming_distance,
        "sampled_scene_count": len(hashes),
        "unique_visual_ratio": round(
            (len(hashes) - len(repeated_scenes)) / len(hashes), 4
        ),
        "repetition_detected": bool(pairs),
        "repeated_scene_pairs": pairs,
        "semantic_quality": "not_verified",
        "publication_approval": False,
    }
