"""Render a Backwards Banyan episode review package on a GitHub runner.

Kokoro narration is fail-closed: if the voice engine/model is unavailable
the render aborts instead of shipping a placeholder voice.  Output is a
review package only (publisher_eligible=False); publishing remains behind
the signed authorisation chain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "benchmarks"))

SR = 48000


def kokoro_narration(captions, duration, voice="af_heart", speed=1.04):
    """Synthesise each caption at its timeline slot; return float array."""
    import numpy as np
    from studio_renderer import voice_engine
    from astra_v2.narration_text import prepare_for_tts

    engine = voice_engine()  # downloads+checksum-verifies model on runner
    track = np.zeros(int(SR * duration), dtype=np.float64)
    for start, end, text in captions:
        samples, rate = engine.create(prepare_for_tts(text), voice=voice,
                                      speed=speed, lang="en-us")
        samples = np.asarray(samples, dtype=np.float64)
        if len(samples) == 0 or not np.isfinite(samples).all():
            raise RuntimeError(f"empty narration for caption: {text!r}")
        if rate != SR:  # Kokoro native 24 kHz -> linear resample to 48 kHz
            idx = np.linspace(0, len(samples) - 1,
                              int(len(samples) * SR / rate))
            samples = np.interp(idx, np.arange(len(samples)), samples)
        slot = int((end - start) * SR)
        if len(samples) > slot:  # fit slot without truncating words mid-way:
            idx = np.linspace(0, len(samples) - 1, slot)  # gentle time-fit
            samples = np.interp(idx, np.arange(len(samples)), samples)
        i0 = int(start * SR)
        track[i0:i0 + len(samples)] += samples[:len(track) - i0]
    peak = float(abs(track).max()) if len(track) else 0.0
    if peak <= 0:
        raise RuntimeError("narration track is silent; refusing to render")
    return track * (0.89 / peak) if peak > 0.89 else track


def write_srt(captions, path):
    def ts(s):
        ms = int(round((s - int(s)) * 1000))
        return f"00:{int(s)//60:02d}:{int(s)%60:02d},{ms:03d}"
    with open(path, "w") as fh:
        for i, (a, b, text) in enumerate(captions, 1):
            fh.write(f"{i}\n{ts(a)} --> {ts(b)}\n{text}\n\n")


def render(out_dir, episode=0, allow_placeholder=False):
    import numpy as np
    import banyan_pilot_45s as pilot
    from astra_v2.github_automation import banyan_package_plan, review_manifest
    from astra_v2.media_qa import validate_media_file
    from astra_v2.thumbnail_system import thumbnail_variants

    os.makedirs(out_dir, exist_ok=True)
    narration, voice_label = None, "synthetic placeholder (explicit opt-in)"
    if not allow_placeholder:
        narration = kokoro_narration(pilot.CAPTIONS, pilot.DUR)
        voice_label = "kokoro af_heart"
        pilot.SHOW_PLACEHOLDER_LABEL = False

    silent = os.path.join(out_dir, "_silent.mp4")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{pilot.W}x{pilot.H}", "-r", str(pilot.FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
         "-preset", "medium", silent],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    for i in range(int(pilot.FPS * pilot.DUR)):
        proc.stdin.write(pilot.frame_at(i / pilot.FPS).tobytes())
    proc.stdin.close(); proc.wait()

    wav = os.path.join(out_dir, "_audio.wav")
    with wave.open(wav, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pilot.synth_audio(narration=narration).tobytes())

    meas = subprocess.run(
        ["ffmpeg", "-i", wav, "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True).stderr
    stats = json.loads(meas[meas.rindex("{"):meas.rindex("}") + 1])
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:"
          f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
          f"measured_LRA={stats['input_lra']}:"
          f"measured_thresh={stats['input_thresh']}:"
          f"offset={stats['target_offset']},aresample=48000")
    mp4 = os.path.join(out_dir, "episode.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-i", silent, "-i", wav, "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-af", af, "-c:a", "aac", "-b:a", "384k",
         "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
         "-shortest", mp4], check=True, capture_output=True)
    for tmp in (silent, wav):
        os.remove(tmp)

    write_srt(pilot.CAPTIONS, os.path.join(out_dir, "captions.srt"))
    plan = banyan_package_plan(episode)
    for v in thumbnail_variants("GOLD TURNED TO LEAVES", character="kalu",
                                fmt="shorts", seed=f"banyan-{episode}"):
        v["image"].save(os.path.join(
            out_dir, f"thumbnail_{v['variant']}.png"))
    # Motion diversity is report-only: a near-static pilot warns in
    # media_qa.json but never blocks the render or any publication gate.
    qa = validate_media_file(
        mp4, profile="shorts_volume_1080x1920_30fps_45_60_v1",
        motion_enabled=True)
    with open(os.path.join(out_dir, "media_qa.json"), "w") as fh:
        json.dump(qa, fh, indent=2, default=str)
    manifest = review_manifest(
        kind="banyan_episode", title=plan["title"],
        artifacts=sorted(os.listdir(out_dir)) + ["review_manifest.json"],
        gates={"media_qa": bool(qa.get("pass", False)),
               "packaging_qa": plan["gates"]["packaging_qa"]},
        extra={"episode_index": episode, "voice": voice_label,
               "episode_sha256": hashlib.sha256(
                   open(mp4, "rb").read()).hexdigest(),
               "media_qa_profile": "shorts_volume_1080x1920_30fps_45_60_v1"})
    with open(os.path.join(out_dir, "review_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2, default=str)
    print(json.dumps(manifest, indent=2, default=str))
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(prog="banyan_episode_render")
    p.add_argument("--out", default="review-package/banyan")
    p.add_argument("--episode", type=int, default=0)
    p.add_argument("--allow-placeholder", action="store_true",
                   help="local proof only; never set in production workflow")
    args = p.parse_args(argv)
    render(args.out, args.episode, args.allow_placeholder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
