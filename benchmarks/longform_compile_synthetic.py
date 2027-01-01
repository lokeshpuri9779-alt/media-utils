"""Synthetic 60s compile proof: intro -> bridge/episode x3 -> outro.

Scaled-down (1280x720, 15fps) structural proof of the compile pipeline —
chapter cards, pillarboxed vertical scenes, transitions, audio bed.
Not production video, never published.
"""
import json, math, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

W, H, FPS, DUR = 1280, 720, 15, 60
SEGMENTS = [("INTRO HOOK", 6, (180, 60, 40)), ("BRIDGE", 4, (40, 90, 60)),
            ("EP 1: GOLD COINS", 12, (200, 150, 40)),
            ("BRIDGE", 4, (40, 90, 60)), ("EP 2: BIGGER BEAK", 12, (60, 60, 140)),
            ("BRIDGE", 4, (40, 90, 60)), ("EP 3: OBEYED VOICE", 12, (120, 50, 130)),
            ("OUTRO: FORWARDS WISH", 6, (30, 120, 110))]


def frame(t):
    acc = 0
    for label, dur, col in SEGMENTS:
        if t < acc + dur:
            u = (t - acc) / dur
            break
        acc += dur
    im = Image.new("RGB", (W, H), tuple(int(c * (0.55 + 0.45 * u)) for c in col))
    d = ImageDraw.Draw(im)
    # pillarboxed vertical scene card, sliding in
    x = int(W // 2 - 180 + 60 * math.sin(t * 0.8))
    d.rounded_rectangle((x, 60, x + 360, H - 60), radius=24,
                        fill=(245, 235, 210))
    d.ellipse((x + 110, 180 + int(30 * math.sin(t * 2)), x + 250, 320),
              fill=(30, 30, 30))  # Kalu silhouette bobbing
    d.text((40, 40), label, fill=(255, 255, 255))
    d.text((40, H - 50), f"{int(t)//60}:{int(t)%60:02d} / 1:00",
           fill=(255, 255, 255))
    d.rectangle((0, H - 8, int(W * t / DUR), H), fill=(255, 200, 60))
    return im


def main(out):
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    sr = 48000
    t = np.arange(sr * DUR) / sr
    audio = (0.12 * np.sin(2 * np.pi * 220 * t)
             + 0.06 * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
    import tempfile, wave
    wav = Path(tempfile.mktemp(suffix=".wav"))
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((audio * 32767).astype(np.int16).tobytes())
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "pipe:0", "-i", str(wav),
           "-c:v", "libx264", "-preset", "fast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=9", "-shortest",
           "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    hashes = set()
    import hashlib
    for i in range(FPS * DUR):
        im = frame(i / FPS)
        hashes.add(hashlib.sha256(im.tobytes()).hexdigest())
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    if proc.wait(timeout=180):
        raise RuntimeError("encode failed")
    probe = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams",
         "-of", "json", str(out)]))
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    metrics = {"file": str(out), "duration_s": float(probe["format"]["duration"]),
               "width": v["width"], "height": v["height"],
               "frames": FPS * DUR, "distinct_frames": len(hashes),
               "size_bytes": out.stat().st_size,
               "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
               "synthetic": True, "publisher_eligible": False}
    out.with_suffix(".json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/longform_proof.mp4")
