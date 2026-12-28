"""Render an opt-in Cinetic review MP4 from an ASTRA handoff, narration and timed SRT."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

_TIME = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")

def _time(value):
    m = _TIME.fullmatch(value.strip())
    if not m:
        raise ValueError("invalid_srt_timestamp")
    h, minute, sec, ms = map(int, m.groups())
    if minute > 59 or sec > 59:
        raise ValueError("invalid_srt_timestamp")
    return h * 3600 + minute * 60 + sec + ms / 1000

def parse_srt(path):
    raw = Path(path).read_text(encoding="utf-8-sig").strip()
    if not raw:
        raise ValueError("captions_empty")
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdigit():
            raise ValueError("malformed_srt_block")
        parts = lines[1].split("-->")
        if len(parts) != 2:
            raise ValueError("malformed_srt_timing")
        start, end = _time(parts[0]), _time(parts[1])
        text = " ".join(x.strip() for x in lines[2:] if x.strip())
        if end <= start or not text or (cues and start < cues[-1]["end"]):
            raise ValueError("invalid_or_overlapping_srt_cue")
        cues.append({"start": start, "end": end, "text": text})
    return cues

def _probe_audio(path):
    value = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ], text=True).strip()
    duration = float(value)
    if not 0 < duration <= 180:
        raise ValueError("audio_duration_out_of_bounds")
    return duration

def _wrap(text, limit=29):
    lines, current = [], ""
    for word in text.split():
        candidate = (current + " " + word).strip()
        if len(candidate) > limit and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines[:3]

def render(handoff_path, audio_path, srt_path, output_path, scripts, font, scene_timings=None):
    handoff = json.loads(Path(handoff_path).read_text(encoding="utf-8"))
    if handoff.get("schema") != "astra.cinetic.handoff.v1" or handoff.get("status") != "review_only_cinematic_handoff":
        raise ValueError("unsupported_or_non_review_handoff")
    scenes = handoff.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("handoff_scenes_missing")
    audio_path, srt_path, output_path, font = map(Path, (audio_path, srt_path, output_path, font))
    if not audio_path.is_file() or not srt_path.is_file() or not font.is_file():
        raise FileNotFoundError("audio_srt_or_font_missing")
    cues = parse_srt(srt_path)
    duration = _probe_audio(audio_path)
    if cues[-1]["end"] > duration + 0.25:
        raise ValueError("caption_timing_exceeds_audio_duration")
    if output_path.exists():
        raise FileExistsError(output_path)
    sys.path.insert(0, str(Path(scripts).resolve()))
    import skia as sk
    import graphic as gr
    import stage as st

    width, height, fps = 1080, 1920, 30
    face = sk.Typeface.MakeFromFile(str(font.resolve()))
    if face is None:
        raise ValueError("font_could_not_be_loaded")
    title_font, head_font = sk.Font(face, 58), sk.Font(face, 52)
    caption_font, small_font = sk.Font(face, 43), sk.Font(face, 27)
    white = sk.Paint(AntiAlias=True, Color=0xFFF5F7FA)
    mint = sk.Paint(AntiAlias=True, Color=0xFF8CE6D7)
    muted = sk.Paint(AntiAlias=True, Color=0xFFB7C7D8)
    bg = sk.Paint(AntiAlias=True, Color=0xFF101A2B)
    panel = sk.Paint(AntiAlias=True, Color=0xE0182A3D)
    title = str(handoff["story"]["title"])[:48]
    if scene_timings is None:
        raise ValueError("exact_scene_timings_required_for_candidate_render")
    if len(scene_timings) != len(scenes):
        raise ValueError("scene_timing_count_mismatch")
    previous_end = 0.0
    for timing in scene_timings:
        start, end = float(timing["start"]), float(timing["end"])
        if start < previous_end - 0.01 or end <= start or end > duration + 0.25:
            raise ValueError("invalid_scene_timing_order_or_bounds")
        previous_end = end

    def active_scene(t):
        for i, timing in enumerate(scene_timings):
            if float(timing["start"]) <= t < float(timing["end"]):
                return i
        return max(0, min(len(scenes) - 1,
                          next((i for i, x in enumerate(scene_timings)
                                if t < float(x["start"])), len(scenes) - 1)))

    def active_caption(t):
        return next((x["text"] for x in cues if x["start"] <= t < x["end"]), "")

    def draw(canvas, text, x, y, font, paint):
        canvas.drawString(text, x, y, font, paint)

    def frame(t, frame_no):
        surface = sk.Surface(width, height)
        canvas = surface.getCanvas()
        canvas.clear(0xFF101A2B)
        canvas.drawRect(sk.Rect.MakeWH(width, height), bg)
        i = active_scene(t)
        scene = scenes[i]
        draw(canvas, "ASTRA / CINETIC", 72, 130, small_font, mint)
        draw(canvas, title, 72, 260, title_font, white)
        draw(canvas, f"SCENE {i + 1:02d} OF {len(scenes):02d}", 72, 400, small_font, muted)
        headline = str(scene["headline"])[:34]
        draw(canvas, headline, 72, 690, head_font, mint)
        visual = _wrap(str(scene["visual_intent"]), 31)
        for n, line in enumerate(visual):
            draw(canvas, line, 72, 810 + n * 54, small_font, white)
        caption = active_caption(t)
        if caption:
            canvas.drawRoundRect(sk.Rect.MakeLTRB(48, 1370, 1032, 1780), 26, 26, panel)
            for n, line in enumerate(_wrap(caption)):
                draw(canvas, line, 82, 1480 + n * 65, caption_font, white)
        draw(canvas, "REVIEW ONLY • NOT APPROVED FOR PUBLISHING", 72, 1850, small_font, muted)
        return gr.rgb(surface.makeImageSnapshot())

    output_path.parent.mkdir(parents=True, exist_ok=True)
    picture = output_path.with_name(output_path.stem + ".picture-only.mp4")
    try:
        st.render(frame, picture, duration, width, height, fps, samples=1, threads=2, crf=19)
        subprocess.run([
            "ffmpeg", "-hide_banner", "-v", "error", "-n", "-i", str(picture),
            "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest",
            "-movflags", "+faststart", str(output_path)
        ], check=True)
    finally:
        picture.unlink(missing_ok=True)
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output_path)
    ], text=True))
    video = next((x for x in probe["streams"] if x.get("codec_type") == "video"), None)
    audio = next((x for x in probe["streams"] if x.get("codec_type") == "audio"), None)
    if not video or not audio or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise ValueError("final_mp4_must_contain_h264_and_aac")
    if (video.get("width"), video.get("height"), video.get("r_frame_rate")) != (width, height, "30/1"):
        raise ValueError("final_mp4_portrait_contract_failed")
    report = {
        "status": "review_only_cinetic_render_pass", "published": False,
        "width": width, "height": height, "fps": fps,
        "duration_seconds": float(probe["format"]["duration"]),
        "video_codec": video["codec_name"], "audio_codec": audio["codec_name"],
        "scene_count": len(scenes), "caption_cues": len(cues),
        "scene_timing_source": "astra_caption_manifest_exact_scene_ids_and_timestamps",
        "narration": str(audio_path), "captions": str(srt_path), "output": str(output_path)
    }
    output_path.with_suffix(".render.json").write_text(json.dumps(report, indent=2) + chr(10), encoding="utf-8")
    return report


def _write_srt_from_astra_manifest(manifest_path, handoff_path, destination):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    handoff = json.loads(Path(handoff_path).read_text(encoding="utf-8"))
    rows = manifest.get("captions")
    if (manifest.get("burned_in") is not True
            or manifest.get("caption_coverage_complete") is not True
            or manifest.get("scene_caption_coverage_complete") is not True
            or manifest.get("fps") != 30
            or not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("source_video_sha256") or ""))
            or not isinstance(rows, list) or not rows):
        raise ValueError("astra_caption_manifest_missing_complete_burned_in_cues")
    scenes = handoff.get("scenes") or []
    source_ids = [str(x.get("source_scene_id") or "") for x in scenes]
    if not source_ids or not all(source_ids) or len(set(source_ids)) != len(source_ids):
        raise ValueError("handoff_source_scene_ids_missing_or_duplicate")
    grouped = {sid: [] for sid in source_ids}
    cues, previous_end = [], 0.0
    for row in rows:
        start, end = float(row.get("start", -1)), float(row.get("end", -1))
        text = " ".join(str(row.get("caption") or "").split())
        sid = str(row.get("scene_id") or "")
        if sid not in grouped or start < previous_end - 0.01 or end <= start or not text:
            raise ValueError("caption_manifest_scene_or_timing_invalid")
        grouped[sid].append((start, end))
        cues.append((start, end, text))
        previous_end = end
    if any(not grouped[sid] for sid in source_ids):
        raise ValueError("caption_manifest_does_not_cover_every_scene")
    scene_timings = [{"start": min(x[0] for x in grouped[sid]),
                      "end": max(x[1] for x in grouped[sid])} for sid in source_ids]
    def stamp(value):
        total_ms = int(round(value * 1000))
        hours, rem = divmod(total_ms, 3600000)
        minutes, rem = divmod(rem, 60000)
        seconds, millis = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
    lines = []
    for i, (start, end, caption) in enumerate(cues, 1):
        lines.extend([str(i), f"{stamp(start)} --> {stamp(end)}", caption, ""])
    Path(destination).write_text("\n".join(lines), encoding="utf-8")
    return scene_timings


def render_from_astra_mp4(handoff_path, source_mp4, captions_json, output_path, scripts, font):
    """Render with the real ASTRA voice track and scene timing from its caption manifest."""
    source_mp4 = Path(source_mp4)
    if not source_mp4.is_file():
        raise FileNotFoundError("astra_source_mp4_missing")
    manifest = json.loads(Path(captions_json).read_text(encoding="utf-8"))
    actual_digest = hashlib.sha256(source_mp4.read_bytes()).hexdigest()
    if manifest.get("source_video_sha256") != actual_digest:
        raise ValueError("caption_manifest_source_mp4_checksum_mismatch")
    with tempfile.TemporaryDirectory(prefix="astra-cinetic-source-") as tmp:
        audio = Path(tmp) / "astra-narration.wav"
        srt = Path(tmp) / "astra-captions.srt"
        scene_timings = _write_srt_from_astra_manifest(captions_json, handoff_path, srt)
        subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", str(source_mp4),
                        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "24000",
                        "-c:a", "pcm_s16le", str(audio)], check=True)
        with wave.open(str(audio), "rb") as wav:
            samples = wav.readframes(wav.getnframes())
            if not samples or len(set(samples)) <= 1:
                raise ValueError("extracted_astra_narration_is_silent")
        return render(handoff_path, audio, srt, output_path, scripts, font,
                      scene_timings=scene_timings)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--handoff", required=True, type=Path)
    p.add_argument("--scripts", required=True, type=Path)
    p.add_argument("--font", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--source-mp4", required=True, type=Path)
    p.add_argument("--captions-json", required=True, type=Path)
    a = p.parse_args()
    result = render_from_astra_mp4(a.handoff, a.source_mp4, a.captions_json,
                                   a.output, a.scripts, a.font)
    print("ASTRA_CINETIC_RENDER=" + json.dumps(result, sort_keys=True))

if __name__ == "__main__":
    main()
