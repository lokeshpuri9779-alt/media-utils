"""Render an opt-in Cinetic review MP4 from an ASTRA handoff, narration and timed SRT."""
from __future__ import annotations
import argparse
import json
import re
import subprocess
import sys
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

def render(handoff_path, audio_path, srt_path, output_path, scripts, font):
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
    weights = [max(1, len(str(x["narration"]).split())) for x in scenes]
    total = sum(weights)
    ends, acc = [], 0
    for weight in weights:
        acc += weight
        ends.append(duration * acc / total)

    def active_scene(t):
        for i, edge in enumerate(ends):
            if t < edge or i == len(ends) - 1:
                return i
        return len(ends) - 1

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
        "narration": str(audio_path), "captions": str(srt_path), "output": str(output_path)
    }
    output_path.with_suffix(".render.json").write_text(json.dumps(report, indent=2) + chr(10), encoding="utf-8")
    return report

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("handoff", "audio", "srt", "scripts", "font", "output"):
        p.add_argument("--" + arg, required=True, type=Path)
    a = p.parse_args()
    print("ASTRA_CINETIC_RENDER=" + json.dumps(render(a.handoff, a.audio, a.srt, a.output, a.scripts, a.font), sort_keys=True))

if __name__ == "__main__":
    main()
