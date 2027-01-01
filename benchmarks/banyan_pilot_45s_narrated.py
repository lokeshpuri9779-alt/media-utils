"""Backwards Banyan pilot 45s with REAL Kokoro narration (synthetic proof).

Kokoro-82M (Apache-2.0) via kokoro-onnx int8, free/local. Narrator
af_heart, Dadi line af_bella. Music ducked under speech, procedural
SFX, captions synced to narration slots, comment prompt + cliffhanger.
Two-pass loudnorm -14 LUFS / -1.5 dBTP. Not published.

Usage: KOKORO_DIR=~/workspace/.tts python benchmarks/banyan_pilot_45s_narrated.py [out_dir]
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import banyan_pilot_45s as pilot
import banyan_real_animation as base
from astra_v2 import animation_engine as ae
from astra_v2.caption_style import (CAPTION_BG_RGBA, CAPTION_SHADOW_RGBA,
                                    CAPTION_STROKE_RGBA, CAPTION_STROKE_WIDTH,
                                    CAPTION_TEXT_RGBA,
                                    composite_caption_background)

W, H, FPS, DUR, SR = pilot.W, pilot.H, pilot.FPS, pilot.DUR, pilot.SR
FONT = base.FONT
seg = base.seg

# (start, end, caption, voice) -- hook frame 0, comment prompt + cliffhanger end
CAPTIONS = [
    (0.0, 3.5, "This tree grants every wish... backwards!", "af_heart"),
    (3.5, 6.0, "In Kesarwadi village, everyone knew the rule.", "af_heart"),
    (6.0, 9.5, "Everyone, except Kalu, the greediest crow alive.", "af_heart"),
    (9.5, 13.0, "So Kalu whispered: give me gold coins, forever!", "af_heart"),
    (13.0, 16.0, "The golden leaf flipped. Backwards, remember?", "af_heart"),
    (16.0, 20.0, "Gold! Gold! Gold! It was raining coins!", "af_heart"),
    (20.0, 24.0, "Then, pop, pop, pop, every coin turned to leaves.", "af_heart"),
    (24.0, 28.0, "Every single coin. Even the one under his wing.", "af_heart"),
    (28.0, 32.0, "Dadi Kamla laughed so hard, her bangles sang.", "af_heart"),
    (32.0, 37.0, "Gold sits in a box. Leaves feed a whole street.", "af_bella"),
    (37.0, 41.0, "Tomorrow, Kalu wishes again. A bigger beak!", "af_heart"),
    (41.0, 45.0, "What could possibly go wrong? Comment your guess!", "af_heart"),
]
pilot.CAPTIONS = [(a, b, t) for a, b, t, _v in CAPTIONS]


def caption(d, t):
    text, start = CAPTIONS[0][2], 0.0
    for a, _b, txt, _v in CAPTIONS:
        if t >= a:
            text, start = txt, a
    pop = ae.ease_out_back(seg(t, start, start + 0.28))
    size = int(56 * (0.72 + 0.28 * pop))
    font = ImageFont.truetype(FONT, size)
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=font) > W - 150 and cur:
            lines.append(cur); cur = word
        else:
            cur = trial
    lines.append(cur)
    band_h = 64 + len(lines) * int(size * 1.22)
    composite_caption_background(d._image, (36, H - band_h - 200, W - 36, H - 200), 34)  # 70% transparent
    y = H - band_h - 200 + 30
    for line in lines:
        tw = d.textlength(line, font=font)
        d.text(((W - tw) / 2 + 3, y + 3), line, font=font, fill=CAPTION_SHADOW_RGBA,
               stroke_width=CAPTION_STROKE_WIDTH, stroke_fill=CAPTION_SHADOW_RGBA)
        d.text(((W - tw) / 2, y), line, font=font, fill=CAPTION_TEXT_RGBA,
               stroke_width=CAPTION_STROKE_WIDTH, stroke_fill=CAPTION_STROKE_RGBA)
        y += int(size * 1.22)
    # engagement: comment prompt pill during final cliffhanger beat
    if t >= 41.0:
        lab = "Comment your guess!"
        lf = ImageFont.truetype(FONT, 40)
        tw = d.textlength(lab, font=lf)
        bounce = 6 * math.sin((t - 41) * 6)
        d.rounded_rectangle(((W - tw) / 2 - 26, 150 + bounce,
                             (W + tw) / 2 + 26, 224 + bounce), 34,
                            fill=(214, 48, 49, 235))
        d.text(((W - tw) / 2, 164 + bounce), lab, font=lf,
               fill=(255, 255, 255, 255))


pilot.caption = caption


def narration():
    """Kokoro TTS per caption slot; returns (float32 mono 48k, report)."""
    from kokoro_onnx import Kokoro
    kdir = os.path.expanduser(os.environ.get("KOKORO_DIR", "~/workspace/.tts"))
    kokoro = Kokoro(os.path.join(kdir, "kokoro-v1.0.int8.onnx"),
                    os.path.join(kdir, "voices-v1.0.bin"))
    out = np.zeros(int(SR * DUR), dtype=np.float64)
    report = []
    for a, b, text, voice in CAPTIONS:
        slot = b - a - 0.35
        samples, sr = kokoro.create(text, voice=voice, speed=1.05, lang="en-us")
        dur = len(samples) / sr
        speed = 1.05
        if dur > slot:  # bounded speed-up to fit slot, never truncate
            speed = min(1.35, 1.05 * dur / slot)
            samples, sr = kokoro.create(text, voice=voice, speed=speed,
                                        lang="en-us")
            dur = len(samples) / sr
        # resample 24k -> 48k linear
        x = np.interp(np.linspace(0, len(samples) - 1, int(dur * SR)),
                      np.arange(len(samples)), samples.astype(np.float64))
        # RMS normalise speech to -19 dBFS, peak ceiling 0.89
        rms = np.sqrt(np.mean(x ** 2)) or 1.0
        x = x * (10 ** (-19 / 20) / rms)
        peak = np.max(np.abs(x))
        if peak > 0.89:
            x *= 0.89 / peak
        i0 = int((a + 0.15) * SR)
        ln = min(len(x), len(out) - i0)
        out[i0:i0 + ln] += x[:ln]
        report.append({"start": a, "end": b, "text": text, "voice": voice,
                       "speech_s": round(float(dur), 2), "speed": round(speed, 3),
                       "words": len(text.split()),
                       "wpm": round(len(text.split()) / dur * 60)})
    return out, report


def music_sfx(speech_mask):
    """Procedural tanpura/manjira/SFX, ducked under speech."""
    n = int(SR * DUR)
    t = np.arange(n) / SR
    mix = np.zeros(n)
    for i, f in enumerate((146.83, 220.0, 293.66, 146.83)):
        cyc = (t + i * 1.1) % 4.4
        env = np.exp(-cyc * 1.1)
        mix += 0.10 * env * (np.sin(2 * np.pi * f * t)
                             + 0.4 * np.sin(2 * np.pi * f * 2 * t)
                             + 0.15 * np.sin(2 * np.pi * f * 3 * t))
    for bt in np.arange(0.5, DUR, 1.0):
        i0 = int(bt * SR); ln = int(0.35 * SR)
        tt = np.arange(ln) / SR
        amp = 0.16 if 16 <= bt < 20 else 0.07
        mix[i0:i0 + ln] += amp * np.exp(-tt * 18) * (
            np.sin(2 * np.pi * 2637 * tt) + 0.6 * np.sin(2 * np.pi * 3951 * tt))
    vrng = np.random.default_rng(7)

    def add(at, sig):
        i0 = int(at * SR); ln = min(len(sig), n - i0)
        if ln > 0:
            mix[i0:i0 + ln] += sig[:ln]
    tt = np.arange(int(1.2 * SR)) / SR
    add(12.2, 0.22 * np.exp(-tt * 3) * np.sin(2 * np.pi * (1568 + 300 * tt) * tt))
    tt = np.arange(int(0.8 * SR)) / SR
    add(15.5, 0.30 * np.sin(np.pi * tt / 0.8) ** 2 *
        np.convolve(vrng.normal(0, 1, len(tt)), np.ones(60) / 60, mode="same") * 3)
    for k in range(46):
        at = 16.2 + vrng.random() * 3.4
        tt = np.arange(int(0.18 * SR)) / SR
        add(at, 0.10 * np.exp(-tt * 42) *
            np.sin(2 * np.pi * vrng.uniform(2800, 4600) * tt))
    for at in (9.7, 10.6, 41.5, 42.4):
        tt = np.arange(int(0.32 * SR)) / SR
        f0 = 620 - 260 * tt / 0.32
        phase = 2 * np.pi * np.cumsum(f0) / SR
        add(at, 0.16 * np.sin(np.pi * tt / 0.32) *
            (np.sin(phase) + 0.5 * np.sin(2 * phase)
             + 0.3 * vrng.normal(0, 1, len(tt))))
    tt = np.arange(int(4 * SR)) / SR
    add(20.2, 0.05 * np.sin(np.pi * tt / 4) *
        np.convolve(vrng.normal(0, 1, len(tt)), np.ones(24) / 24, mode="same") * 2.4)
    # ducking: -9 dB under speech, smoothed envelope
    gain = np.where(speech_mask, 10 ** (-9 / 20), 1.0)
    k = int(0.12 * SR)
    gain = np.convolve(gain, np.ones(k) / k, mode="same")
    return mix * gain


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    speech, report = narration()
    mask = np.abs(speech) > 0.01
    # dilate mask 0.25s for ducking hold
    k = int(0.25 * SR)
    mask = np.convolve(mask.astype(float), np.ones(k), mode="same") > 0
    mix = speech + music_sfx(mask)
    mix = np.tanh(mix * 1.05) * 0.89
    stereo = (np.stack([mix, mix * 0.97], axis=1) * 32767).astype(np.int16)

    silent = os.path.join(out_dir, "_narr_silent.mp4")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
         "-preset", "medium", silent],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    hashes, diffs, prev, sheet = [], [], None, []
    sheet_times = [2, 8, 11.5, 17.5, 22, 34, 39, 43]
    n = int(FPS * DUR)
    for i in range(n):
        t = i / FPS
        frame = pilot.frame_at(t)
        proc.stdin.write(frame.tobytes())
        hashes.append(hashlib.sha256(frame.tobytes()).hexdigest())
        arr = np.asarray(frame.resize((135, 240)), dtype=np.float32)
        if prev is not None:
            diffs.append(float(np.abs(arr - prev).mean()))
        prev = arr
        if any(abs(t - s) < 1 / (2 * FPS) for s in sheet_times):
            sheet.append(frame.resize((270, 480)))
    proc.stdin.close(); proc.wait()

    wav = os.path.join(out_dir, "_narr_audio.wav")
    with wave.open(wav, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(stereo.tobytes())
    meas = subprocess.run(
        ["ffmpeg", "-i", wav, "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True).stderr
    stats = json.loads(meas[meas.rindex("{"):meas.rindex("}") + 1])
    mp4 = os.path.join(out_dir, "banyan_pilot_45s_narrated.mp4")
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:"
          f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
          f"measured_LRA={stats['input_lra']}:"
          f"measured_thresh={stats['input_thresh']}:"
          f"offset={stats['target_offset']},aresample=48000")
    subprocess.run(
        ["ffmpeg", "-y", "-i", silent, "-i", wav, "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-af", af, "-c:a", "aac", "-b:a", "384k",
         "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
         "-shortest", mp4], check=True, capture_output=True)
    meas2 = subprocess.run(
        ["ffmpeg", "-i", mp4, "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True).stderr
    final = json.loads(meas2[meas2.rindex("{"):meas2.rindex("}") + 1])
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", mp4],
        capture_output=True, text=True).stdout)
    cols = 4
    rows = math.ceil(len(sheet) / cols)
    contact = Image.new("RGB", (cols * 270, rows * 480), (20, 20, 20))
    for i, f in enumerate(sheet):
        contact.paste(f, ((i % cols) * 270, (i // cols) * 480))
    contact_path = os.path.join(out_dir, "banyan_pilot_45s_narrated_contact_sheet.png")
    contact.save(contact_path)
    words = sum(r["words"] for r in report)
    speech_s = sum(r["speech_s"] for r in report)
    metrics = {
        "duration_s": float(probe["format"]["duration"]), "fps": FPS,
        "size": [W, H], "frames": n, "distinct_frames": len(set(hashes)),
        "mean_frame_diff": round(float(np.mean(diffs)), 3),
        "narration": {"engine": "Kokoro-82M int8 via kokoro-onnx (Apache-2.0)",
                      "voices": ["af_heart", "af_bella"], "lines": report,
                      "total_words": words, "speech_s": round(speech_s, 2),
                      "overall_wpm_speech": round(words / speech_s * 60)},
        "engagement": {"hook_frame0": CAPTIONS[0][2],
                       "comment_prompt": "Comment your guess! (41-45s pill + caption)",
                       "cliffhanger": CAPTIONS[-2][2] + " " + CAPTIONS[-1][2]},
        "audio": {"integrated_lufs": float(final["input_i"]),
                  "true_peak_dbtp": float(final["input_tp"]),
                  "music_ducking_db": -9},
        "mp4_bytes": os.path.getsize(mp4),
        "mp4_sha256": hashlib.sha256(open(mp4, "rb").read()).hexdigest(),
        "caption_background": {"rgba": [18, 16, 28, 77], "opacity": 0.302,
                               "transparency": 0.698,
                               "note": "70% transparent per Lokesh spec"},
        "synthetic_proof_not_published": True}
    with open(os.path.join(out_dir, "banyan_pilot_45s_narrated_metrics.json"), "w") as fh:
        json.dump(metrics, fh, indent=2)
    for tmp in (silent, wav):
        os.remove(tmp)
    print(json.dumps(metrics, indent=2))
    print(contact_path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/banyan-narrated")
