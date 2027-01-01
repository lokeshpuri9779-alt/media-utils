"""Real animated Banyan pilot scene (synthetic proof, not production).

Lokesh: "This doesn't seem animation" -- the earlier proof moved a
still. This scene animates the characters themselves with the
articulated rigs in astra_v2.animation_engine: Kalu flies in with
flapping wings, lands with squash, crouches (anticipation), hops and
speaks (beak), Dadi walks in (walk cycle), raises her arm, recoils;
the wish-leaf falls spinning, inverts with a flash, gold coins rain
and bounce, then morph into fluttering leaves. Parallax layers,
camera push-in, diya flicker, leaf particles, burned captions.

Usage: python benchmarks/banyan_real_animation.py [out_dir]
"""
import hashlib
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from astra_v2 import animation_engine as ae
from astra_v2.caption_style import (CAPTION_BG_RGBA, CAPTION_SHADOW_RGBA,
                                    CAPTION_STROKE_RGBA, CAPTION_STROKE_WIDTH,
                                    CAPTION_TEXT_RGBA,
                                    composite_caption_background)
from astra_v2.colour_script import script_at

W, H, FPS, DUR = 1080, 1920, 30, 10.5
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
rng = np.random.default_rng(317)
COINS = [(rng.random(), rng.random(), rng.random(), rng.random())
         for _ in range(46)]
CANOPY = [(rng.random(), rng.random(), rng.random()) for _ in range(90)]
LEAVES_BG = ae.ParticleSystem("leaves", (W, H), count=34, seed=11)
SPARKS = ae.ParticleSystem("sparkles", (W, H), count=26, seed=5)


def clamp01(v):
    return max(0.0, min(1.0, v))


def seg(t, a, b):
    return clamp01((t - a) / (b - a))


def lerp(a, b, e):
    return a + (b - a) * e


def bez(p0, p1, p2, e):
    return tuple((1 - e) ** 2 * p0[i] + 2 * (1 - e) * e * p1[i]
                 + e ** 2 * p2[i] for i in range(2))


def sky(t):
    cs = script_at(t, DUR)  # colour script v2: dawn->wish->coins->leaf->dusk
    top = np.array(cs["sky_top"], float); mid = np.array(cs["sky_mid"], float)
    bot = np.array(cs["sky_bot"], float)
    rows = np.zeros((H, 1, 3))
    for y in range(H):
        p = y / H
        rows[y, 0] = top + (mid - top) * (p / 0.55) if p < 0.55 else \
            mid + (bot - mid) * ((p - 0.55) / 0.45)
    return Image.fromarray(np.repeat(rows, W, axis=1).astype(np.uint8))


_SKY_CACHE = {}


def sky_cached(t):
    k = round(t * 2) / 2
    if k not in _SKY_CACHE:
        _SKY_CACHE[k] = sky(k)
    return _SKY_CACHE[k]


def draw_background(d, t, pan):
    cs = script_at(t, DUR)
    # sun + far hills (slow parallax)
    sx = 790 - pan * 18
    d.ellipse((sx - 95, 300, sx + 95, 490), fill=(255, 214, 120, 255))
    d.ellipse((sx - 130, 265, sx + 130, 525), fill=(255, 190, 90, 60))
    for base, col, depth in ((1080, cs["hills_far"] + (255,), 30),
                             (1200, cs["hills_near"] + (255,), 55)):
        pts = [(-80, H)]
        for i in range(9):
            x = -80 + i * 155 - pan * depth
            pts.append((x, base - 130 * abs(math.sin(i * 1.7 + depth))))
        pts.append((W + 80, H))
        d.polygon(pts, fill=col)
    # village houses, lit windows (mid parallax)
    for i in range(6):
        x = 40 + i * 185 - pan * 80
        y = 1245 - (i % 2) * 36
        d.rectangle((x, y, x + 130, y + 120), fill=(58, 48, 66, 255))
        d.polygon([(x - 12, y), (x + 65, y - 62), (x + 142, y)],
                  fill=(40, 34, 52, 255))
        flick = 0.75 + 0.25 * math.sin(t * 7 + i * 2.4)
        d.rectangle((x + 42, y + 42, x + 78, y + 82),
                    fill=(255, int(190 * flick), 90, 255))
    # river band with moving sparkle dashes
    d.rectangle((-40, 1395, W + 40, 1475), fill=cs["river"] + (255,))
    for i in range(16):
        x = ((i * 173 + t * 90) % (W + 160)) - 80 - pan * 90
        d.line([(x, 1422 + (i % 3) * 18), (x + 52, 1422 + (i % 3) * 18)],
               fill=(190, 225, 245, 200), width=5)
    # ground
    d.rectangle((-40, 1470, W + 40, H + 40), fill=cs["ground"] + (255,))
    d.ellipse((-260 - pan * 120, 1430, 760 - pan * 120, 1660),
              fill=cs["ground_light"] + (255,))


def draw_banyan(d, t, pan):
    cs = script_at(t, DUR)
    ox = -pan * 130
    # aerial roots swinging
    for i in range(7):
        x = 190 + i * 105 + ox
        sway = 26 * math.sin(t * 1.3 + i * 1.1)
        pts = [(x + sway * (k / 6) ** 2, 430 + k * 150) for k in range(7)]
        d.line(pts, fill=(84, 62, 44, 255), width=13, joint="curve")
    # trunk + roots + branches
    d.polygon([(300 + ox, 1500), (360 + ox, 760), (430 + ox, 640),
               (540 + ox, 640), (590 + ox, 820), (640 + ox, 1500)],
              fill=(96, 68, 46, 255))
    for i, dx in enumerate((-190, -90, 130, 230)):
        d.polygon([(430 + ox, 1420), (470 + dx + ox, 1560),
                   (540 + dx + ox, 1560), (520 + ox, 1420)],
                  fill=(84, 60, 42, 255))
    for ang, ln in ((-150, 430), (-115, 500), (-70, 470), (-30, 430),
                    (195, 380)):
        end = ae.segment_end((480 + ox, 700), ln, ang)
        mid = ((480 + ox + end[0]) / 2, (700 + end[1]) / 2 - 40)
        d.line([(480 + ox, 700), mid, end], fill=(96, 68, 46, 255),
               width=44, joint="curve")
    # canopy blobs, each breathing/swaying on its own phase
    for i, (a, b, c) in enumerate(CANOPY):
        cx = 90 + a * 900 + ox + 14 * math.sin(t * 0.9 + c * 6.28)
        cy = 120 + b * 470 + 10 * math.cos(t * 0.7 + a * 6.28)
        r = 62 + c * 88
        base = cs["canopy"]; green = (base[0] + int(36 * c), base[1] + int(48 * a), base[2], 255)
        d.ellipse((cx - r, cy - r * 0.72, cx + r, cy + r * 0.72), fill=green)
    for i, (a, b, c) in enumerate(CANOPY[::3]):  # sunlit tops
        cx = 110 + a * 860 + ox + 14 * math.sin(t * 0.9 + c * 6.28)
        cy = 105 + b * 430
        r = 30 + c * 42
        d.ellipse((cx - r, cy - r * 0.6, cx + r, cy + r * 0.6),
                  fill=cs["canopy_light"] + (255,))


def kalu_pose(t, pan):
    ox = -pan * 150
    perch = (465 + ox, 1246)
    if t < 2.4:  # flight in, arc, flap, legs extend to land
        e = ae.ease_in_out(seg(t, 0, 2.4))
        x, y = bez((-70, 500), (280, 640), perch, e)
        x += ox * e
        y += 16 * math.sin(t * 21) * (1 - e)  # flap bob
        return ae.CrowPose(x, y, 340, body_angle=lerp(16, -4, e),
                           wing_angle=ae.crow_flap_angle(t),
                           head_angle=-8, tail_angle=10 * math.sin(t * 6),
                           leg_tuck=1 - seg(t, 1.9, 2.4),
                           expression="determined")
    squash = 0.0; x, y = perch; wing = ae.crow_flap_angle(t, flying=False)
    beak = 0.0; head = -6.0; expr = "curious"; leg_swing = 0.0
    if t < 2.75:  # landing squash + settle
        squash = -0.30 * math.sin(math.pi * seg(t, 2.4, 2.75))
        wing = lerp(48, 16, seg(t, 2.4, 2.75))
    elif t < 3.3:  # anticipation crouch before the hop
        e = seg(t, 3.0, 3.3)
        squash = -0.26 * ae.ease_in(e); y += 22 * e; head = 12 * e
    elif t < 4.0:  # hop: stretch up, arc, land squash
        e = seg(t, 3.3, 4.0)
        y -= 190 * math.sin(math.pi * e); x += 70 * e
        squash = 0.30 * math.sin(math.pi * min(1, e * 1.15)) \
            - (0.34 * seg(t, 3.82, 4.0) if t > 3.82 else 0)
        wing = -58 * math.sin(math.pi * e) + 10
        leg_swing = math.sin(e * math.pi * 2)
        expr = "determined"
    else:
        x += 70
    if 4.0 <= t < 5.0:  # speaking the wish: beak pulses, wing gesture
        beak = 0.25 + 0.75 * abs(math.sin((t - 4.0) * 11))
        head = -26; wing = -38 + 14 * math.sin((t - 4.0) * 7)
        expr = "determined"
    if 5.0 <= t < 6.2:  # tracks the falling leaf
        head = lerp(-34, 16, seg(t, 5.0, 6.2)); expr = "alarmed"
        beak = 0.35
    if 6.2 <= t < 8.4:  # excited hops under coin rain
        hop = abs(math.sin((t - 6.2) * 7.5))
        y -= 66 * hop; squash = 0.18 * hop - 0.20 * (1 - hop)
        wing = -52 * hop + 12; beak = 0.8; expr = "joyful"
        head = -20
    if t >= 8.4:  # leaves?! recoil, then laugh-hop
        e = seg(t, 8.4, 8.9)
        x -= 46 * ae.ease_out_back(e); head = 14
        expr = "alarmed" if t < 9.3 else "joyful"
        beak = 0.9 if t < 9.3 else 0.55 + 0.4 * abs(math.sin(t * 9))
        if t >= 9.3:
            y -= 44 * abs(math.sin((t - 9.3) * 8))
    return ae.CrowPose(x, y, 340, wing_angle=wing, head_angle=head,
                       beak_open=beak, tail_angle=12 * math.sin(t * 5.2),
                       leg_swing=leg_swing, squash=squash, expression=expr)


def dadi_pose(t, pan):
    ox = -pan * 150
    if t < 2.9:  # walk in from the right
        e = ae.ease_in_out(seg(t, 0.2, 2.9))
        return ae.DadiPose(lerp(1260, 828, e) + ox, 1625, 700, facing=-1,
                           walk_phase=t * 7.2, walking=1 - seg(t, 2.55, 2.9),
                           head_angle=-6, t=t)
    arm = seg(t, 4.8, 5.6) - seg(t, 6.4, 7.0) + seg(t, 9.2, 9.8)
    head = lerp(-8, -30, seg(t, 4.8, 5.8)) + 26 * seg(t, 6.2, 7.2)
    lean = 9 * ae.ease_out_back(seg(t, 6.2, 6.7)) * (1 - seg(t, 7.4, 8.2))
    expr = "curious"
    if 5.2 <= t < 6.2 or 8.4 <= t < 9.3:
        expr = "alarmed"
    elif t >= 6.2:
        expr = "joyful"
    bounce = -16 * abs(math.sin((t - 9.2) * 8)) if t >= 9.2 else 0
    return ae.DadiPose(828 + ox, 1625 + bounce, 700, facing=-1,
                       arm_raise=max(0.0, min(1.0, arm)), head_angle=head,
                       lean=lean, expression=expr, t=t)


def wish_leaf(d, t, pan):
    if t < 4.6:
        return
    ox = -pan * 150
    if t < 6.2:  # falls spinning, swaying
        e = ae.ease_in(seg(t, 4.6, 6.2))
        x = 565 + ox + 130 * math.sin((t - 4.6) * 4.4) * (1 - e * 0.5)
        y = lerp(390, 930, e)
        spin = math.cos((t - 4.6) * 9.0)          # foreshorten = spin
        rot = 38 * math.sin((t - 4.6) * 4.4)
        gold = True
    else:  # inverted: green-gold, drifts to Kalu's head
        e = ae.ease_in_out(seg(t, 6.2, 10.2))
        x, y = bez((565 + ox, 930), (500 + ox, 1000), (585 + ox, 1048), e)
        spin = math.cos((t - 6.2) * 3.0); rot = 24 * math.sin(t * 2.2)
        gold = False
    wdt, hgt = 150 * max(0.22, abs(spin)), 190
    leaf = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
    ld = ImageDraw.Draw(leaf)
    col = (250, 196, 52, 255) if gold else (120, 196, 74, 255)
    edge = (190, 128, 20, 255) if gold else (62, 140, 52, 255)
    ld.ellipse((130 - wdt * 0.95, 130 - hgt * 0.8,
                130 + wdt * 0.95, 130 + hgt * 0.8),
               fill=(255, 220, 110, 70))
    ld.polygon([(130 - wdt / 2, 130), (130, 130 - hgt / 2),
                (130 + wdt / 2, 130), (130, 130 + hgt / 2)], fill=col,
               outline=edge, width=7)
    ld.line([(130, 130 - hgt / 2), (130, 130 + hgt / 2)], fill=edge, width=6)
    leaf = leaf.rotate(rot, resample=Image.Resampling.BILINEAR, expand=True)
    d._image.alpha_composite(leaf, (int(x - leaf.size[0] / 2),
                                    int(y - leaf.size[1] / 2)))


def coins_and_leaves(d, t, pan):
    if t < 6.3:
        return
    ox = -pan * 150
    morph = seg(t, 8.4, 9.3)
    for i, (a, b, c, e0) in enumerate(COINS):
        start = 6.3 + a * 1.5
        if t < start:
            continue
        age = t - start
        x0 = 130 + b * 820 + ox
        ground = 1510 + c * 190
        fall_dur = 0.95 + 0.45 * e0
        if age < fall_dur:  # gravity fall
            y = lerp(230, ground, (age / fall_dur) ** 2)
        else:  # decaying bounces, then settle
            ba = age - fall_dur
            y = ground - 150 * math.exp(-2.6 * ba) * abs(math.sin(ba * 9.0))
        if morph > 0:  # flutter up and sideways as leaves
            y -= morph * (120 + 260 * c) * (0.6 + 0.4 * math.sin(t * 3 + i))
            x0 += morph * 150 * math.sin(t * 2.4 + i * 1.7)
        spin = abs(math.cos(age * (6 + 5 * c) + i))
        r = 30 + 16 * e0
        gold = (252, 198, 54); leafc = (104, 186, 70)
        col = tuple(int(lerp(gold[k], leafc[k], morph)) for k in range(3)) + (255,)
        edge = tuple(int(lerp((196, 138, 24)[k], (58, 128, 48)[k], morph))
                     for k in range(3)) + (255,)
        wdt = max(5, r * (0.25 + 0.75 * spin))
        if morph < 0.5:  # coin disc with inner ring + shine
            d.ellipse((x0 - wdt, y - r, x0 + wdt, y + r), fill=col,
                      outline=edge, width=5)
            d.ellipse((x0 - wdt * 0.55, y - r * 0.55, x0 + wdt * 0.55,
                       y + r * 0.55), outline=edge, width=4)
            if spin > 0.75:
                d.line([(x0 - wdt * 0.4, y - r * 0.5),
                        (x0 + wdt * 0.1, y + r * 0.2)],
                       fill=(255, 244, 190, 255), width=6)
        else:  # leaf shape
            rot = 40 * math.sin(t * 3 + i)
            pts = []
            for lx, ly in ((-1, 0), (0, -0.55), (1, 0), (0, 0.55)):
                rx, ry = ae._rot(lx * r, ly * r, rot)
                pts.append((x0 + rx, y + ry))
            d.polygon(pts, fill=col, outline=edge, width=4)


def foreground(d, t, pan):
    ox = -pan * 210  # fastest layer
    for i in range(26):  # grass tufts
        x = (i * 97) % (W + 160) - 80 + ox
        sway = 12 * math.sin(t * 2.6 + i * 1.3)
        for k in (-1, 0, 1):
            d.line([(x, 1920), (x + k * 22 + sway, 1790 - (i % 4) * 26)],
                   fill=(52, 84, 40, 255), width=11)
    for i in range(5):  # diyas with flickering flames
        x = 120 + i * 225 + ox
        y = 1696 + (i % 2) * 40
        flick = 0.78 + 0.22 * math.sin(t * 11 + i * 2.7) * math.sin(t * 4.3 + i)
        d.ellipse((x - 74 * flick, y - 66 * flick, x + 74 * flick, y + 30),
                  fill=(146, 116, 58, 255))
        d.polygon([(x - 52, y), (x + 52, y), (x + 30, y + 34),
                   (x - 30, y + 34)], fill=(122, 66, 38, 255))
        fh = 52 * flick
        d.polygon([(x - 13, y - 2), (x + 4 * math.sin(t * 13 + i), y - fh),
                   (x + 13, y - 2)], fill=(255, 196, 84, 255))
        d.polygon([(x - 6, y - 2), (x, y - fh * 0.55), (x + 6, y - 2)],
                  fill=(255, 246, 205, 255))


CAPTIONS = [(0.0, "This tree grants wishes — backwards."),
            (3.0, "Kalu wished for gold coins..."),
            (6.2, "GOLD! GOLD! GOLD!"),
            (8.4, "The gold turned to leaves.")]


def caption(d, t):
    text, start = CAPTIONS[0][1], 0.0
    for s0, txt in CAPTIONS:
        if t >= s0:
            text, start = txt, s0
    pop = ae.ease_out_back(seg(t, start, start + 0.28))
    size = int(58 * (0.72 + 0.28 * pop))
    font = ImageFont.truetype(FONT, size)
    # wrap to two lines max
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=font) > W - 150 and cur:
            lines.append(cur); cur = word
        else:
            cur = trial
    lines.append(cur)
    band_h = 64 + len(lines) * int(size * 1.22)
    composite_caption_background(d._image, (36, H - band_h - 42, W - 36, H - 42), 34)  # 70% transparent
    y = H - band_h - 42 + 30
    for line in lines:
        tw = d.textlength(line, font=font)
        d.text(((W - tw) / 2 + 3, y + 3), line, font=font, fill=CAPTION_SHADOW_RGBA,
               stroke_width=CAPTION_STROKE_WIDTH, stroke_fill=CAPTION_SHADOW_RGBA)
        d.text(((W - tw) / 2, y), line, font=font, fill=CAPTION_TEXT_RGBA,
               stroke_width=CAPTION_STROKE_WIDTH, stroke_fill=CAPTION_STROKE_RGBA)
        y += int(size * 1.22)


def frame_at(t):
    pan = ae.ease_in_out(seg(t, 0, DUR))          # slow drift right
    img = sky_cached(t).copy().convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    draw_background(d, t, pan)
    draw_banyan(d, t, pan)
    # perch stone + shadows
    ox = -pan * 150
    d.ellipse((315 + ox, 1320, 630 + ox, 1520), fill=(104, 100, 108, 255))
    d.ellipse((355 + ox, 1348, 590 + ox, 1420), fill=(132, 128, 136, 255))
    kp, dp = kalu_pose(t, pan), dadi_pose(t, pan)
    d.ellipse((kp.x - 150, 1408, kp.x + 150, 1452), fill=(52, 72, 38, 255))
    d.ellipse((dp.x - 150, 1606, dp.x + 150, 1652), fill=(52, 72, 38, 255))
    ae.draw_dadi(d, dp)
    ae.draw_crow(d, kp)
    wish_leaf(d, t, pan)
    coins_and_leaves(d, t, pan)
    img = LEAVES_BG.draw(img.convert("RGB"), t).convert("RGBA")
    if t >= 6.2:
        img = SPARKS.draw(img.convert("RGB"), t).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    foreground(d, t, pan)
    # inversion flash + expanding ring at 6.2s
    if 6.2 <= t < 6.75:
        e = seg(t, 6.2, 6.75)
        overlay = Image.new("RGBA", (W, H),
                            (255, 236, 170, int(165 * (1 - e))))
        img.alpha_composite(overlay)
        d = ImageDraw.Draw(img, "RGBA")
        r = 60 + 620 * ae.ease_out(e)
        d.ellipse((565 + ox - r, 930 - r, 565 + ox + r, 930 + r),
                  outline=(255, 220, 110, int(230 * (1 - e))), width=14)
    caption(d, t)
    # camera push-in (crop zoom toward the action) + tiny shake at flash
    zoom = lerp(1.0, 1.13, ae.ease_in_out(seg(t, 0, DUR)))
    shake = 10 * math.exp(-(t - 6.2) * 9) * math.sin(t * 70) if t >= 6.2 else 0
    cw, ch = int(W / zoom), int(H / zoom)
    cx = W / 2 + 30 * pan + shake
    cy = H / 2 - 60 * pan
    left = max(0, min(W - cw, int(cx - cw / 2)))
    top = max(0, min(H - ch, int(cy - ch / 2)))
    return img.convert("RGB").crop((left, top, left + cw, top + ch)) \
        .resize((W, H), Image.Resampling.BILINEAR)


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    mp4 = os.path.join(out_dir, "banyan_real_animation.mp4")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
         "-preset", "medium", "-movflags", "+faststart", mp4],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    hashes, diffs, prev, sheet = [], [], None, []
    sheet_times = [0.8, 2.2, 3.6, 4.6, 5.6, 6.35, 7.4, 8.8, 9.8, 10.4]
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
    gif = os.path.join(out_dir, "banyan_real_animation.gif")
    subprocess.run(
        ["ffmpeg", "-y", "-i", mp4, "-vf",
         "fps=15,scale=360:-1:flags=lanczos,split[a][b];"
         "[a]palettegen=max_colors=128[p];[b][p]paletteuse",
         gif], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cols = 5
    rows = math.ceil(len(sheet) / cols)
    contact = Image.new("RGB", (cols * 270, rows * 480), (20, 20, 20))
    for i, f in enumerate(sheet):
        contact.paste(f, ((i % cols) * 270, (i // cols) * 480))
    contact_path = os.path.join(out_dir, "banyan_real_contact_sheet.png")
    contact.save(contact_path)
    metrics = {"duration_s": DUR, "fps": FPS, "size": [W, H], "frames": n,
               "distinct_frames": len(set(hashes)),
               "mean_frame_diff": round(float(np.mean(diffs)), 3),
               "min_frame_diff": round(float(np.min(diffs)), 3),
               "mp4_bytes": os.path.getsize(mp4),
               "gif_bytes": os.path.getsize(gif),
               "mp4_sha256": hashlib.sha256(open(mp4, "rb").read()).hexdigest()}
    with open(os.path.join(out_dir, "banyan_real_metrics.json"), "w") as fh:
        json.dump(metrics, fh, indent=2)
    print(json.dumps(metrics, indent=2))
    print(contact_path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/banyan-anim")
