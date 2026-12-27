"""Render a silent 9:16 Cinetic motion-graphics smoke sample and verify its MP4."""

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scripts", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    args = parser.parse_args()

    if not args.font.is_file():
        raise SystemExit("font_not_found")
    sys.path.insert(0, str(args.scripts.resolve()))
    import skia as sk
    import graphic as gr
    import stage as st

    width, height, fps, seconds = 1080, 1920, 30, 4
    typeface = sk.Typeface.MakeFromFile(str(args.font.resolve()))
    if typeface is None:
        raise SystemExit("font_could_not_be_loaded")
    title_font = sk.Font(typeface, 76)
    caption_font = sk.Font(typeface, 43)
    label_font = sk.Font(typeface, 31)

    def scene(t, frame):
        surface = sk.Surface(width, height)
        canvas = surface.getCanvas()
        canvas.clear(0xFF101A2B)

        # A solar disc and an animated path make the motion visibly time-based.
        background = sk.Paint(AntiAlias=True, Color=0xFF101A2B)
        canvas.drawRect(sk.Rect.MakeWH(width, height), background)
        center_x, center_y = width / 2, 820
        pulse = 1.0 + 0.035 * math.sin(t * math.pi * 2)
        ring = sk.Paint(AntiAlias=True, Color=0xFF365A78, Style=sk.Paint.kStroke_Style, StrokeWidth=7)
        canvas.drawCircle(center_x, center_y, 245 * pulse, ring)
        sun = sk.Paint(AntiAlias=True, Color=0xFFFFC66D)
        canvas.drawCircle(center_x, center_y, 155, sun)
        ray = sk.Paint(AntiAlias=True, Color=0xFFFFE3A8, StrokeWidth=8, StrokeCap=sk.Paint.kRound_Cap)
        for k in range(12):
            angle = (k * math.tau / 12) + t * 0.12
            x1 = center_x + math.cos(angle) * 185
            y1 = center_y + math.sin(angle) * 185
            x2 = center_x + math.cos(angle) * 220
            y2 = center_y + math.sin(angle) * 220
            canvas.drawLine(x1, y1, x2, y2, ray)

        # Electrons travel along a visible circuit-like route.
        progress = (t / seconds) % 1.0
        ex = 250 + progress * 580
        ey = 1210 + 45 * math.sin(progress * math.tau)
        circuit = sk.Paint(AntiAlias=True, Color=0xFF64D7C4, Style=sk.Paint.kStroke_Style, StrokeWidth=9)
        path = sk.Path()
        path.moveTo(220, 1200)
        path.cubicTo(390, 1040, 700, 1370, 860, 1200)
        canvas.drawPath(path, circuit)
        dot = sk.Paint(AntiAlias=True, Color=0xFFFFFFFF)
        canvas.drawCircle(ex, ey, 23, dot)

        white = sk.Paint(AntiAlias=True, Color=0xFFF4F7FB)
        mint = sk.Paint(AntiAlias=True, Color=0xFF8CE6D7)
        muted = sk.Paint(AntiAlias=True, Color=0xFFB7C7D8)
        headline = "SUNLIGHT ENTERS" if t < 2 else "ELECTRICITY FLOWS"
        caption = "Sunlight reaches the cell." if t < 2 else "Charge moves through a circuit."
        canvas.drawString("ASTRA SCIENCE", 92, 180, label_font, mint)
        canvas.drawString(headline, 92, 330, title_font, white)
        canvas.drawString("PHOTONS  →  CHARGE  →  CURRENT", 92, 1510, label_font, mint)
        canvas.drawString(caption, 92, 1690, caption_font, white)
        canvas.drawString("VISUAL-ONLY CINECTIC PORTRAIT TEST", 92, 1820, label_font, muted)
        return gr.rgb(surface.makeImageSnapshot())

    args.output.parent.mkdir(parents=True, exist_ok=True)
    st.render(scene, args.output, seconds, width, height, fps, samples=1, threads=2, crf=20)
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate,nb_frames",
        "-show_entries", "format=duration", "-of", "json", str(args.output)
    ], text=True))
    stream = probe["streams"][0]
    if (stream.get("codec_name") != "h264" or stream.get("width") != width
            or stream.get("height") != height or stream.get("r_frame_rate") != "30/1"
            or int(stream.get("nb_frames", 0)) != seconds * fps):
        raise SystemExit("cinetic_portrait_mp4_contract_failed:" + json.dumps(probe, sort_keys=True))
    report = {
        "status": "cinetic_portrait_visual_smoke_pass",
        "width": width, "height": height, "fps": fps,
        "frames": seconds * fps, "duration_seconds": seconds,
        "codec": "h264", "audio": "not included; visual-only smoke test",
        "path": str(args.output),
    }
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("ASTRA_CINETIC_PORTRAIT_SMOKE=" + json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
