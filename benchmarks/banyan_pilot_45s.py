"""Backwards Banyan pilot-length animated episode (synthetic proof).

45s, 1080x1920, 30fps, multi-scene: village intro -> Kalu wish ->
coin rain -> leaf morph/chaos -> Dadi proverb -> echo cliffhanger.
Articulated CrowPose/DadiPose rigs from astra_v2.animation_engine,
scene cuts + whip/fade transitions, burned captions, procedural
music/SFX and a clearly-labelled synthetic placeholder voice
(Kokoro unavailable in this environment; captions carry the story).
Audio mastered two-pass loudnorm to -14 LUFS / -1.5 dBTP, 48kHz.

Usage: python benchmarks/banyan_pilot_45s.py [out_dir]
Not production video; nothing published.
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

import banyan_real_animation as base
from astra_v2 import animation_engine as ae
from astra_v2.caption_style import (CAPTION_BG_RGBA, CAPTION_SHADOW_RGBA,
                                    CAPTION_STROKE_RGBA, CAPTION_STROKE_WIDTH,
                                    CAPTION_TEXT_RGBA,
                                    composite_caption_background)

W, H, FPS, DUR = 1080, 1920, 30, 45.0
FONT = base.FONT
seg, lerp, bez, clamp01 = base.seg, base.lerp, base.bez, base.clamp01
rng = np.random.default_rng(45)
SHOW_PLACEHOLDER_LABEL = True
COINS = [(rng.random(), rng.random(), rng.random(), rng.random())
         for _ in range(64)]

# (start, end, caption) -- narration script; placeholder voice follows it
CAPTIONS = [
    (0.0, 3.5, "This tree grants wishes — backwards."),
    (3.5, 6.0, "In Kesarwadi village, everyone knew it."),
    (6.0, 9.5, "Everyone except Kalu, the greediest crow alive."),
    (9.5, 13.0, "Kalu whispered: give me gold coins, forever!"),
    (13.0, 16.0, "The golden leaf flipped..."),
    (16.0, 20.0, "GOLD! GOLD! GOLD! It was raining coins!"),
    (20.0, 24.0, "Then the coins turned into leaves."),
    (24.0, 28.0, "Every coin. Even the one under his wing."),
    (28.0, 32.0, "Dadi Kamla laughed and said,"),
    (32.0, 37.0, "Gold sits in a box. Leaves feed a street."),
    (37.0, 41.0, "Tomorrow, Kalu wishes again: a bigger beak."),
    (41.0, 45.0, "What could possibly go wrong?"),
]
SCENES = [(0, 6, "village_intro"), (6, 13, "kalu_wish"),
          (13, 20, "coin_rain"), (20, 28, "leaf_morph"),
          (28, 37, "dadi_proverb"), (37, 45, "echo_cliffhanger")]


def scene_of(t):
    for a, b, name in SCENES:
        if a <= t < b:
            return name, t - a, b - a
    return "echo_cliffhanger", t - 37, 8.0


def kalu(t, pan):
    """Kalu pose across the whole episode timeline."""
    ox = -pan * 150
    perch = (465 + ox, 1246)
    if t < 6:  # intro: flies a loop over village, lands on perch
        e = ae.ease_in_out(seg(t, 0.5, 5.6))
        x, y = bez((-80, 620), (420, 380), perch, e)
        y += 16 * math.sin(t * 21) * (1 - e) + 60 * math.sin(e * math.pi)
        return ae.CrowPose(x + ox * e, y, 320, body_angle=lerp(14, -4, e),
                           wing_angle=ae.crow_flap_angle(t), head_angle=-8,
                           leg_tuck=1 - seg(t, 5.0, 5.6),
                           expression="joyful")
    squash, x, y = 0.0, perch[0], perch[1]
    wing = ae.crow_flap_angle(t, flying=False)
    beak, head, expr = 0.0, -6.0, "curious"
    if t < 6.5:
        squash = -0.3 * math.sin(math.pi * seg(t, 6, 6.5))
    if 7.5 <= t < 9.5:  # struts/hops toward trunk, greedy
        e = seg(t, 7.5, 9.5)
        x += 90 * e; y -= 40 * abs(math.sin(e * math.pi * 3))
        expr, head = "determined", -14
    elif t >= 9.5:
        x += 90
    if 9.5 <= t < 13:  # speaking wish
        beak = 0.25 + 0.75 * abs(math.sin((t - 9.5) * 10))
        head, expr = -28, "determined"
        wing = -40 + 16 * math.sin((t - 9.5) * 6)
    if 13 <= t < 16:  # tracks leaf
        head = lerp(-34, 18, seg(t, 13, 16)); expr, beak = "alarmed", 0.4
    if 16 <= t < 20:  # excited hops in coin rain
        hop = abs(math.sin((t - 16) * 7.5))
        y -= 70 * hop; squash = 0.18 * hop - 0.2 * (1 - hop)
        wing, beak, expr, head = -54 * hop + 12, 0.85, "joyful", -22
    if 20 <= t < 24:  # recoil at leaves
        e = seg(t, 20, 20.6)
        x -= 50 * ae.ease_out_back(e); expr, beak, head = "alarmed", 0.95, 14
    if 24 <= t < 28:  # sad droop, leaf on head
        droop = seg(t, 24, 25)
        y += 26 * droop; head = 30 * droop; expr = "curious"
        wing = 26 * droop
    if 28 <= t < 37:  # listens to Dadi, slowly perks
        head = lerp(24, -10, seg(t, 30, 36))
        expr = "curious" if t < 34 else "joyful"
        y += 20 * (1 - seg(t, 30, 36))
    if t >= 37:  # echo: proud pose, beak dreams bigger (scale pulse)
        e = seg(t, 37, 38)
        y -= 30 * e + 36 * abs(math.sin((t - 38) * 6)) * seg(t, 38, 39)
        expr, head = "joyful", -24
        beak = 0.5 + 0.45 * abs(math.sin(t * 8))
        wing = -46 + 12 * math.sin(t * 5)
    return ae.CrowPose(x, y, 340, wing_angle=wing, head_angle=head,
                       beak_open=beak, tail_angle=12 * math.sin(t * 5.2),
                       squash=squash, expression=expr)


def dadi(t, pan):
    ox = -pan * 150
    if t < 4:  # intro walk across village
        e = ae.ease_in_out(seg(t, 0, 4))
        return ae.DadiPose(lerp(1180, 850, e) + ox, 1625, 680, facing=-1,
                           walk_phase=t * 7.2, walking=1 - seg(t, 3.6, 4),
                           head_angle=-6, t=t)
    if t < 27:  # watches from side, reacts
        arm = seg(t, 12.5, 13.2) - seg(t, 15, 15.8)
        head = lerp(-8, -32, seg(t, 13, 15)) + 30 * seg(t, 16, 18)
        expr = "alarmed" if 13 <= t < 17 else ("joyful" if t >= 20 else "curious")
        bounce = -14 * abs(math.sin((t - 20) * 8)) if 20 <= t < 23 else 0
        return ae.DadiPose(850 + ox, 1625 + bounce, 680, facing=-1,
                           arm_raise=max(0.0, min(1.0, arm)), head_angle=head,
                           expression=expr, t=t)
    if t < 37:  # proverb: steps centre, arm raised, laughs
        e = ae.ease_in_out(seg(t, 27, 29))
        x = lerp(850, 770, e) + ox
        walking = seg(t, 27, 27.4) * (1 - seg(t, 28.6, 29))
        arm = seg(t, 31.5, 32.5)
        bounce = -12 * abs(math.sin((t - 32) * 7)) if t >= 32 else 0
        return ae.DadiPose(x, 1625 + bounce, 720, facing=-1,
                           walk_phase=t * 7.2, walking=walking,
                           arm_raise=arm, head_angle=-12,
                           expression="joyful" if t >= 31 else "curious", t=t)
    # echo: waves goodbye, walks off right
    e = ae.ease_in_out(seg(t, 40, 45))
    return ae.DadiPose(lerp(770, 1240, e) + ox, 1625, 700, facing=1,
                       walk_phase=t * 7.2, walking=seg(t, 40, 40.6),
                       arm_raise=1 - seg(t, 40, 41), head_angle=-8,
                       expression="joyful", t=t)


def wish_leaf(d, t, pan):
    ox = -pan * 150
    if 12.2 <= t < 16:  # falls spinning
        e = ae.ease_in(seg(t, 12.2, 16))
        x = 580 + ox + 130 * math.sin((t - 12.2) * 4.2) * (1 - e * 0.5)
        y, gold = lerp(360, 920, e), t < 15.2
        spin, rot = math.cos((t - 12.2) * 9), 38 * math.sin((t - 12.2) * 4.2)
    elif 16 <= t < 28:  # inverted leaf drifts, settles on Kalu head ~24
        e = ae.ease_in_out(seg(t, 16, 24))
        x, y = bez((580 + ox, 920), (520 + ox, 980), (548 + ox, 1062), e)
        if t >= 24:
            y += 4 * math.sin(t * 6)
        spin, rot, gold = math.cos(t * 3), 24 * math.sin(t * 2.2), False
    elif t >= 41:  # echo: new golden bud above Kalu, growing
        e = seg(t, 41, 45)
        x, y = 560 + ox + 40 * math.sin(t * 2), lerp(760, 660, e)
        spin, rot, gold = math.cos(t * 4), 20 * math.sin(t * 3), True
    else:
        return
    scale = 1.0 if t < 41 else 0.4 + 0.6 * seg(t, 41, 45)
    wdt, hgt = 150 * max(0.22, abs(spin)) * scale, 190 * scale
    leaf = Image.new("RGBA", (280, 280), (0, 0, 0, 0))
    ld = ImageDraw.Draw(leaf)
    col = (250, 196, 52, 255) if gold else (120, 196, 74, 255)
    edge = (190, 128, 20, 255) if gold else (62, 140, 52, 255)
    ld.ellipse((140 - wdt, 140 - hgt * 0.85, 140 + wdt, 140 + hgt * 0.85),
               fill=(255, 220, 110, 70))
    ld.polygon([(140 - wdt / 2, 140), (140, 140 - hgt / 2),
                (140 + wdt / 2, 140), (140, 140 + hgt / 2)],
               fill=col, outline=edge, width=7)
    ld.line([(140, 140 - hgt / 2), (140, 140 + hgt / 2)], fill=edge, width=6)
    leaf = leaf.rotate(rot, resample=Image.Resampling.BILINEAR, expand=True)
    d._image.alpha_composite(leaf, (int(x - leaf.size[0] / 2),
                                    int(y - leaf.size[1] / 2)))


def coins(d, t, pan):
    if t < 16.1:
        return
    ox = -pan * 150
    morph = seg(t, 20, 21.2)
    fade = 1 - seg(t, 26.5, 28)
    if fade <= 0:
        return
    for i, (a, b, c, e0) in enumerate(COINS):
        start = 16.1 + a * 2.2
        if t < start:
            continue
        age = t - start
        x0, ground = 110 + b * 860 + ox, 1500 + c * 210
        fall = 0.95 + 0.45 * e0
        if age < fall:
            y = lerp(220, ground, (age / fall) ** 2)
        else:
            ba = age - fall
            y = ground - 150 * math.exp(-2.4 * ba) * abs(math.sin(ba * 9))
        if morph > 0:
            y -= morph * (130 + 280 * c) * (0.6 + 0.4 * math.sin(t * 3 + i))
            x0 += morph * 170 * math.sin(t * 2.4 + i * 1.7)
        spin = abs(math.cos(age * (6 + 5 * c) + i))
        r = 30 + 16 * e0
        gold, leafc = (252, 198, 54), (104, 186, 70)
        col = tuple(int(lerp(gold[k], leafc[k], morph)) for k in range(3)) \
            + (int(255 * fade),)
        edge = tuple(int(lerp((196, 138, 24)[k], (58, 128, 48)[k], morph))
                     for k in range(3)) + (int(255 * fade),)
        wdt = max(5, r * (0.25 + 0.75 * spin))
        if morph < 0.5:
            d.ellipse((x0 - wdt, y - r, x0 + wdt, y + r), fill=col,
                      outline=edge, width=5)
            d.ellipse((x0 - wdt * 0.55, y - r * 0.55, x0 + wdt * 0.55,
                       y + r * 0.55), outline=edge, width=4)
        else:
            rot = 40 * math.sin(t * 3 + i)
            pts = []
            for lx, ly in ((-1, 0), (0, -0.55), (1, 0), (0, 0.55)):
                rx, ry = ae._rot(lx * r, ly * r, rot)
                pts.append((x0 + rx, y + ry))
            d.polygon(pts, fill=col, outline=edge, width=4)


def caption(d, t):
    text, start = CAPTIONS[0][2], 0.0
    for a, _b, txt in CAPTIONS:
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
    if not SHOW_PLACEHOLDER_LABEL:
        return
    # placeholder-voice label, small, top
    lab = "synthetic placeholder voice"
    lf = ImageFont.truetype(FONT, 30)
    tw = d.textlength(lab, font=lf)
    d.rounded_rectangle(((W - tw) / 2 - 18, 160, (W + tw) / 2 + 18, 214), 24,
                        fill=(18, 16, 28, 170))
    d.text(((W - tw) / 2, 170), lab, font=lf, fill=(255, 230, 170, 255))


def frame_at(t):
    name, st, sdur = scene_of(t)
    pan = 0.35 * math.sin(t * 0.14) + 0.25 * seg(t, 0, DUR)
    img = base.SKY.copy().convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    base.draw_background(d, t, pan)
    base.draw_banyan(d, t, pan)
    ox = -pan * 150
    d.ellipse((315 + ox, 1320, 630 + ox, 1520), fill=(104, 100, 108, 255))
    d.ellipse((355 + ox, 1348, 590 + ox, 1420), fill=(132, 128, 136, 255))
    kp, dp = kalu(t, pan), dadi(t, pan)
    d.ellipse((kp.x - 150, 1408, kp.x + 150, 1452), fill=(52, 72, 38, 255))
    d.ellipse((dp.x - 150, 1606, dp.x + 150, 1652), fill=(52, 72, 38, 255))
    ae.draw_dadi(d, dp)
    ae.draw_crow(d, kp)
    wish_leaf(d, t, pan)
    coins(d, t, pan)
    img = base.LEAVES_BG.draw(img.convert("RGB"), t).convert("RGBA")
    if 16 <= t < 28:
        img = base.SPARKS.draw(img.convert("RGB"), t).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    base.foreground(d, t, pan)
    # inversion flash at 16s
    if 16 <= t < 16.6:
        e = seg(t, 16, 16.6)
        img.alpha_composite(Image.new(
            "RGBA", (W, H), (255, 236, 170, int(160 * (1 - e)))))
        d = ImageDraw.Draw(img, "RGBA")
        r = 60 + 640 * ae.ease_out(e)
        d.ellipse((580 + ox - r, 920 - r, 580 + ox + r, 920 + r),
                  outline=(255, 220, 110, int(230 * (1 - e))), width=14)
    # scene transition: whip/fade dip at cuts (except start)
    for cut in (6, 13, 20, 28, 37):
        if abs(t - cut) < 0.18:
            a = int(190 * (1 - abs(t - cut) / 0.18))
            img.alpha_composite(Image.new("RGBA", (W, H), (16, 14, 26, a)))
    d = ImageDraw.Draw(img, "RGBA")
    caption(d, t)
    # camera: per-scene push/pull + shake at flash
    zoom_map = {"village_intro": (1.0, 1.06), "kalu_wish": (1.06, 1.14),
                "coin_rain": (1.14, 1.05), "leaf_morph": (1.05, 1.12),
                "dadi_proverb": (1.12, 1.18), "echo_cliffhanger": (1.18, 1.04)}
    z0, z1 = zoom_map[name]
    zoom = lerp(z0, z1, ae.ease_in_out(seg(st, 0, sdur)))
    shake = 10 * math.exp(-(t - 16) * 9) * math.sin(t * 70) if t >= 16 else 0
    cw, ch = int(W / zoom), int(H / zoom)
    cx, cy = W / 2 + 30 * pan + shake, H / 2 - 60 * pan
    left = max(0, min(W - cw, int(cx - cw / 2)))
    top = max(0, min(H - ch, int(cy - ch / 2)))
    return img.convert("RGB").crop((left, top, left + cw, top + ch)) \
        .resize((W, H), Image.Resampling.BILINEAR)


# ---------------- procedural audio ----------------
SR = 48000


def synth_audio(narration=None):
    """narration: optional float array at SR; music ducks under it.
    None keeps the labelled placeholder voice (local proof only)."""
    n = int(SR * DUR)
    t = np.arange(n) / SR
    mix = np.zeros(n)
    # tanpura drone Sa-Pa-Sa (D3=146.83) slow pluck cycle
    for i, f in enumerate((146.83, 220.0, 293.66, 146.83)):
        cyc = (t + i * 1.1) % 4.4
        env = np.exp(-cyc * 1.1) * (cyc < 4.4)
        mix += 0.10 * env * (np.sin(2 * np.pi * f * t)
                             + 0.4 * np.sin(2 * np.pi * f * 2 * t)
                             + 0.15 * np.sin(2 * np.pi * f * 3 * t))
    # manjira bells on beat grid, brighter in coin rain
    for bt in np.arange(0.5, DUR, 1.0):
        i0 = int(bt * SR); ln = int(0.35 * SR)
        tt = np.arange(ln) / SR
        amp = 0.16 if 16 <= bt < 20 else 0.07
        mix[i0:i0 + ln] += amp * np.exp(-tt * 18) * (
            np.sin(2 * np.pi * 2637 * tt) + 0.6 * np.sin(2 * np.pi * 3951 * tt))
    vrng = np.random.default_rng(7)
    if narration is not None:
        voice = np.asarray(narration, dtype=np.float64)[:n]
        # duck music/SFX bed ~8 dB under speech with smoothed envelope
        env = np.abs(voice)
        k = max(1, int(0.05 * SR))
        env = np.convolve(env, np.ones(k) / k, mode="same")
        duck = 1.0 - 0.6 * np.clip(env * 6.0, 0, 1)
        mix = mix * duck + voice
    # placeholder voice: syllable formant buzz following captions
    for a, b, text in ([] if narration is not None else CAPTIONS):
        words = text.replace("—", " ").split()
        syl = max(3, sum(max(1, len(w) // 3) for w in words))
        span = (b - a) * 0.92
        base_f = 165 if a >= 28 and a < 37 else 128  # Dadi higher
        for s in range(syl):
            st = a + 0.08 + span * s / syl
            ln = int(min(0.19, span / syl * 0.82) * SR)
            i0 = int(st * SR)
            if i0 + ln > n:
                break
            tt = np.arange(ln) / SR
            f0 = base_f * (1 + 0.16 * math.sin(s * 1.7) + vrng.normal(0, 0.03))
            env = np.sin(np.pi * np.arange(ln) / ln) ** 1.5
            voice = sum((1.0 / k) * np.sin(2 * np.pi * f0 * k * tt)
                        for k in range(1, 9))
            formant = 0.7 + 0.3 * np.sin(2 * np.pi * 620 * tt)
            mix[i0:i0 + ln] += 0.34 * env * voice * formant / 2.2
    # SFX: leaf chime 12.2, inversion whoosh+flash 15.6-16.2, coin clinks,
    # crow caw synth at wish/echo, leaf flutter 20-24
    def add(at, sig):
        i0 = int(at * SR); ln = min(len(sig), n - i0)
        if ln > 0:
            mix[i0:i0 + ln] += sig[:ln]
    tt = np.arange(int(1.2 * SR)) / SR
    add(12.2, 0.22 * np.exp(-tt * 3) * np.sin(2 * np.pi * (1568 + 300 * tt) * tt))
    tt = np.arange(int(0.8 * SR)) / SR
    noise = vrng.normal(0, 1, len(tt))
    add(15.5, 0.30 * np.sin(np.pi * tt / 0.8) ** 2 *
        np.convolve(noise, np.ones(60) / 60, mode="same") * 3)
    for k in range(46):  # coin clinks
        at = 16.2 + vrng.random() * 3.4
        tt = np.arange(int(0.18 * SR)) / SR
        f = vrng.uniform(2800, 4600)
        add(at, 0.10 * np.exp(-tt * 42) * np.sin(2 * np.pi * f * tt))
    for at in (9.7, 10.6, 41.5, 42.4):  # caw: harsh descending buzz
        tt = np.arange(int(0.32 * SR)) / SR
        f0 = 620 - 260 * tt / 0.32
        phase = 2 * np.pi * np.cumsum(f0) / SR
        add(at, 0.16 * np.sin(np.pi * tt / 0.32) *
            (np.sin(phase) + 0.5 * np.sin(2 * phase) + 0.3 * vrng.normal(0, 1, len(tt))))
    tt = np.arange(int(4 * SR)) / SR  # leaf flutter
    add(20.2, 0.05 * np.sin(np.pi * tt / 4) *
        np.convolve(vrng.normal(0, 1, len(tt)), np.ones(24) / 24, mode="same") * 2.4)
    # gentle limiter, stereo
    mix = np.tanh(mix * 1.15) * 0.89
    stereo = np.stack([mix, mix * 0.97], axis=1)
    return (stereo * 32767).astype(np.int16)


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    silent = os.path.join(out_dir, "_pilot45_silent.mp4")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
         "-preset", "medium", silent],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    hashes, diffs, prev, sheet = [], [], None, []
    sheet_times = [2, 5, 8, 11.5, 14.5, 17.5, 19, 22, 26, 30, 34, 39, 42, 44.5]
    n = int(FPS * DUR)
    for i in range(n):
        t = i / FPS
        frame = frame_at(t)
        proc.stdin.write(frame.tobytes())
        hashes.append(hashlib.sha256(frame.tobytes()).hexdigest())
        arr = np.asarray(frame.resize((135, 240)), dtype=np.float32)
        if prev is not None:
            diffs.append(float(np.abs(arr - prev).mean()))
        prev = arr
        if any(abs(t - s) < 1 / (2 * FPS) for s in sheet_times):
            sheet.append(frame.resize((270, 480)))
    proc.stdin.close(); proc.wait()

    wav = os.path.join(out_dir, "_pilot45_audio.wav")
    with wave.open(wav, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(synth_audio().tobytes())

    # two-pass loudnorm to -14 LUFS / -1.5 dBTP
    meas = subprocess.run(
        ["ffmpeg", "-i", wav, "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True).stderr
    stats = json.loads(meas[meas.rindex("{"):meas.rindex("}") + 1])
    mp4 = os.path.join(out_dir, "banyan_pilot_45s.mp4")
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
    # verify loudness of final file
    meas2 = subprocess.run(
        ["ffmpeg", "-i", mp4, "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True).stderr
    final = json.loads(meas2[meas2.rindex("{"):meas2.rindex("}") + 1])
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", mp4],
        capture_output=True, text=True).stdout)
    cols, rows = 5, math.ceil(len(sheet) / 5)
    contact = Image.new("RGB", (cols * 270, rows * 480), (20, 20, 20))
    for i, f in enumerate(sheet):
        contact.paste(f, ((i % cols) * 270, (i // cols) * 480))
    contact_path = os.path.join(out_dir, "banyan_pilot_45s_contact_sheet.png")
    contact.save(contact_path)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    metrics = {
        "duration_s": float(probe["format"]["duration"]), "fps": FPS,
        "size": [v["width"], v["height"]], "frames": n,
        "distinct_frames": len(set(hashes)),
        "mean_frame_diff": round(float(np.mean(diffs)), 3),
        "min_frame_diff": round(float(np.min(diffs)), 3),
        "scenes": [s[2] for s in SCENES],
        "audio": {"codec": a["codec_name"], "sample_rate": a["sample_rate"],
                  "channels": a["channels"],
                  "integrated_lufs": float(final["input_i"]),
                  "true_peak_dbtp": float(final["input_tp"]),
                  "voice": "synthetic placeholder (Kokoro unavailable locally)",
                  "music_sfx": "procedural tanpura/manjira/chime/whoosh/clinks/caw"},
        "mp4_bytes": os.path.getsize(mp4),
        "mp4_sha256": hashlib.sha256(open(mp4, "rb").read()).hexdigest(),
        "synthetic_proof_not_published": True}
    with open(os.path.join(out_dir, "banyan_pilot_45s_metrics.json"), "w") as fh:
        json.dump(metrics, fh, indent=2)
    for tmp in (silent, wav):
        os.remove(tmp)
    print(json.dumps(metrics, indent=2))
    print(contact_path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/banyan-pilot45")
