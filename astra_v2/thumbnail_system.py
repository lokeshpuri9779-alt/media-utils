"""RAYVAN packaging: thumbnails, titles, hooks — views levers, CTR-safe.

Opt-in, additive. ``publisher_eligible`` is always False: packaging never
approves publication. Clickbait mismatch is a hard QA failure: thumbnail
text/title claims must share content words with the hook/payoff supplied.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

__all__ = [
    "PALETTES", "COLOUR_SCRIPTS", "EMOTION_PALETTE",
    "palette_report", "EMOTIONS", "score_title", "thumbnail_text_ok",
    "render_thumbnail", "thumbnail_variants", "packaging_qa",
    "hook_variants", "score_hook", "contrast_ratio",
]

# Palette v2 (Lokesh: "use better colour palette"). Research basis:
# complementary hue pairs (blue/orange, teal/coral, green/coral,
# violet/yellow, teal/sindoor-red), 60-30-10 distribution, value
# contrast first: desaturated dark ground (60%), character on a warm
# halo disc (30%), one saturated accent (10%). Old v1 grounds were
# bright-on-bright (sunset text contrast 2.35:1); v2 text >=8:1 on
# every ground, dark crow reads against halo >=11:1, Dadi skin/dupatta
# separated by halo + cool ground. Identity colours (skin, dupatta,
# crow ink, beak, turmeric feather) are fixed across palettes so the
# cast stays recognisable while the ground rotates.
_IDENTITY = {"skin": (146, 88, 54), "dupatta": (255, 193, 7),
             "crow": (24, 26, 40), "crow_wing": (58, 62, 92),
             "beak": (255, 160, 0), "feather": (255, 193, 7),
             "leaf_gold": (255, 204, 0), "leaf_green": (104, 196, 84)}
PALETTES = {
    # blue ground / marigold-orange accent (complementary)
    "sunset": {"bg": (38, 52, 120), "bg2": (20, 26, 72),
               "deep": (16, 20, 58), "accent": (255, 176, 0),
               "halo": (255, 214, 120), "text": (255, 250, 235),
               "ink": (12, 14, 36), **_IDENTITY},
    # deep teal ground / coral accent
    "river": {"bg": (0, 84, 96), "bg2": (0, 44, 64),
              "deep": (0, 36, 52), "accent": (255, 140, 80),
              "halo": (255, 205, 150), "text": (255, 250, 235),
              "ink": (4, 26, 34), **_IDENTITY},
    # forest ground / coral-pink accent (green-magenta family, softened)
    "leaf": {"bg": (18, 74, 48), "bg2": (8, 42, 30),
             "deep": (6, 34, 24), "accent": (255, 128, 128),
             "halo": (255, 224, 150), "text": (255, 250, 235),
             "ink": (6, 28, 18), **_IDENTITY},
    # violet ground / yellow accent (highest-luminance pairing)
    "night": {"bg": (36, 24, 84), "bg2": (16, 12, 48),
              "deep": (12, 9, 38), "accent": (255, 204, 0),
              "halo": (255, 226, 140), "text": (255, 250, 235),
              "ink": (10, 8, 30), **_IDENTITY},
    # teal ground / sindoor-red accent (red-teal complementary)
    "sindoor": {"bg": (0, 78, 88), "bg2": (0, 40, 54),
                "deep": (0, 32, 44), "accent": (255, 102, 102),
                "halo": (255, 214, 160), "text": (255, 248, 230),
                "ink": (4, 24, 30), **_IDENTITY},
}
# Colour scripts: scene/emotion -> palette + accent behaviour. Warm
# accents carry wish/gold beats; cool grounds carry night/regret;
# never two saturated complements at equal brightness (vibration).
COLOUR_SCRIPTS = {
    "dawn_intro": {"palette": "river", "mood": "cool ground, warm first light"},
    "wish": {"palette": "night", "mood": "violet dark, gold leaf pops"},
    "shock_reveal": {"palette": "sunset", "mood": "blue ground, marigold burst"},
    "coin_rain": {"palette": "sunset", "mood": "amber accent at 10% only"},
    "leaf_morph": {"palette": "leaf", "mood": "forest ground, coral counterpoint"},
    "regret": {"palette": "river", "mood": "desaturated teal, muted accent"},
    "joy_finale": {"palette": "leaf", "mood": "green ground, warm halo"},
    "festival": {"palette": "sindoor", "mood": "teal ground, sindoor red"},
    "cliffhanger": {"palette": "night", "mood": "darkest ground, single gold leaf"},
}
EMOTION_PALETTE = {"shock": "sunset", "joy": "leaf", "regret": "river",
                   "curious": "night", "proud": "sindoor"}


def palette_report():
    """Contrast audit per palette; text/halo/crow must clear floors."""
    out = {}
    for name, pal in PALETTES.items():
        out[name] = {
            "text_on_bg": round(contrast_ratio(pal["text"], pal["bg"]), 2),
            "text_on_bg2": round(contrast_ratio(pal["text"], pal["bg2"]), 2),
            "accent_on_bg": round(contrast_ratio(pal["accent"], pal["bg"]), 2),
            "halo_on_bg": round(contrast_ratio(pal["halo"], pal["bg"]), 2),
            "crow_on_halo": round(contrast_ratio(pal["crow"], pal["halo"]), 2),
            "skin_on_halo": round(contrast_ratio(pal["skin"], pal["halo"]), 2),
        }
        out[name]["pass"] = (out[name]["text_on_bg"] >= 4.5
                             and out[name]["crow_on_halo"] >= 7
                             and out[name]["halo_on_bg"] >= 4.5)
    return out


EMOTIONS = ("shock", "joy", "regret", "curious", "proud")
_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is",
         "it", "this", "that", "with", "but", "he", "she", "they", "you"}


def _words(s):
    return [w for w in re.findall(r"[a-z0-9']+", (s or "").lower())
            if w not in _STOP and len(w) > 2]


def contrast_ratio(c1, c2):
    def lum(c):
        def f(v):
            v /= 255.0
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (f(x) for x in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    l1, l2 = sorted((lum(c1), lum(c2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


# ---------------------------------------------------------------- titles
def score_title(title, part=None):
    """21-40 chars ideal, Part N last, statement hooks beat questions."""
    t = (title or "").strip()
    issues, score = [], 100
    n = len(t)
    if n < 21:
        score -= 25; issues.append("too_short_under_21")
    elif n > 40:
        score -= min(40, (n - 40) * 2); issues.append("too_long_over_40")
    if t.endswith("?"):
        score -= 15; issues.append("question_hook_weaker_than_statement")
    if t.isupper() and n > 8:
        score -= 10; issues.append("all_caps")
    if re.search(r"\b(part|ep|episode)\b", t, re.I) and not re.search(
            r"(part|ep|episode)\s*\d+\s*$", t, re.I):
        score -= 15; issues.append("part_number_not_last")
    if part is not None and not re.search(rf"part\s*{part}\s*$", t, re.I):
        score -= 10; issues.append("part_suffix_missing")
    if not _words(t):
        score -= 30; issues.append("no_content_words")
    if re.search(r"you won'?t believe|shocking|mind.?blown|gone wrong", t, re.I):
        score -= 20; issues.append("clickbait_phrase")
    return {"title": t, "chars": n, "score": max(0, score), "issues": issues,
            "pass": score >= 70, "publisher_eligible": False}


def thumbnail_text_ok(text):
    w = (text or "").strip().split()
    return 1 <= len(w) <= 4 and len(text) <= 28


# ---------------------------------------------------------------- hooks
_HOOK_TEMPLATES = {
    "backwards_banyan": [
        "This tree grants wishes backwards. {subject} wished for {thing}.",
        "{subject} wished for {thing}. The tree gave the opposite.",
        "One wish. One backwards tree. {subject} regretted it fast."],
    "what_if": [
        "Dig through Earth. You fall up for 42 minutes.",
        "What if {thing} stopped for one day? Everything changes.",
        "One impossible change. Tested in 40 seconds."],
    "sounds_fake_facts": [
        "Sounds fake, but {subject} is completely real.",
        "This Indian village has no doors. Nobody steals anything.",
        "{thing} sounds invented. It is checked and true."],
    "guess_quiz": [
        "Three options. Only one is true. Guess before Kalu.",
        "Bigger or smaller? Most people guess wrong.",
        "Spot the lie before the leaf falls."],
    "ranking_countdown": [
        "Number one is not what you think. Watch till the end.",
        "Ranked worst to best. You ranked it wrong.",
        "Five {thing}, one impossible winner."],
    "science_visualised": [
        "Inside {thing}, something invisible is moving right now.",
        "Zoom in a million times. This is what you see.",
        "You cannot see it. It runs your whole body."],
    "comedy_skits": [
        "Kalu told one tiny lie. The bazaar exploded.",
        "He sold the same mango nine times. To the same elephant.",
        "One absurd object. Total village chaos."],
    "satisfying_process": [
        "Watch raw {thing} become something beautiful.",
        "Hidden steps nobody shows you. Loop perfect ending.",
        "From nothing to finished in 40 seconds."],
    "geography_india_wonders": [
        "This place in India should not exist. It does.",
        "{subject} looks impossible on a map. It is real.",
        "No doors, no locks, no theft. One real village."],
    "psychology_tricks": [
        "Your brain just did it. Try it now.",
        "Stare here. Your eyes will lie to you.",
        "One named effect. You feel it in 5 seconds."],
    "optical_visual_puzzles": [
        "Stare and see what is hidden here.",
        "Count them all. Almost everyone misses one.",
        "Which is bigger? Your eyes say the wrong one."],
}


def score_hook(hook):
    h = (hook or "").strip()
    w = h.split()
    issues, score = [], 100
    if len(w) > 14:
        score -= 20; issues.append("hook_over_14_words")
    if len(w) < 4:
        score -= 20; issues.append("hook_too_thin")
    if h.endswith("?"):
        score -= 15; issues.append("question_not_statement")
    if re.match(r"(welcome|hello|hi guys|in this video)", h, re.I):
        score -= 40; issues.append("intro_greeting_kills_retention")
    if not re.search(r"\d|backwards|impossible|never|nobody|only|one\b|wrong|real|hidden|opposite", h, re.I):
        score -= 15; issues.append("no_curiosity_gap_marker")
    return {"hook": h, "words": len(w), "score": max(0, score),
            "issues": issues, "pass": score >= 70, "publisher_eligible": False}


def hook_variants(pillar, subject="Kalu", thing="gold"):
    templates = _HOOK_TEMPLATES.get(pillar) or _HOOK_TEMPLATES["backwards_banyan"]
    out = []
    for t in templates:
        h = t.format(subject=subject, thing=thing)
        out.append({**score_hook(h), "pillar": pillar})
    return sorted(out, key=lambda x: -x["score"])


# ---------------------------------------------------------------- rigs
def _font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_crow(d, cx, cy, s, emotion, pal):
    """Close-up Kalu: body, wing, beak, turmeric tail feather, eye emotion."""
    ink = pal["crow"]
    d.polygon([(cx - 0.55*s, cy + 0.55*s), (cx - 1.15*s, cy + 1.25*s),
               (cx - 0.25*s, cy + 1.05*s)], fill=ink)  # tail
    d.polygon([(cx - 0.45*s, cy + 0.6*s), (cx - 0.95*s, cy + 1.3*s),
               (cx - 0.55*s, cy + 1.32*s)], fill=pal["feather"])  # turmeric feather
    d.ellipse([cx - 0.75*s, cy - 0.55*s, cx + 0.75*s, cy + 1.05*s], fill=ink)
    d.ellipse([cx - 0.55*s, cy - 0.05*s, cx + 0.35*s, cy + 0.85*s],
              fill=pal["crow_wing"])  # wing
    d.ellipse([cx - 0.52*s, cy - 1.25*s, cx + 0.68*s, cy - 0.05*s], fill=ink)  # head
    beak_open = 0.28 if emotion in ("shock", "joy") else 0.08
    d.polygon([(cx + 0.55*s, cy - 0.85*s), (cx + 1.45*s, cy - 0.62*s),
               (cx + 0.55*s, cy - 0.45*s)], fill=pal["beak"])
    d.polygon([(cx + 0.55*s, cy - 0.45*s), (cx + 1.25*s, cy - 0.45*s + beak_open*s),
               (cx + 0.5*s, cy - 0.22*s)], fill=(230, 126, 0))
    ex, ey, er = cx + 0.18*s, cy - 0.82*s, 0.21*s
    d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(255, 255, 255))
    pr = er * (0.55 if emotion == "shock" else 0.42)
    d.ellipse([ex - pr, ey - pr, ex + pr, ey + pr], fill=(10, 10, 16))
    d.ellipse([ex - pr*0.4, ey - pr*0.7, ex + pr*0.1, ey - pr*0.2],
              fill=(255, 255, 255))
    if emotion in ("shock", "curious"):  # raised brow
        d.line([ex - er, ey - er - 0.16*s, ex + er, ey - er - 0.26*s],
               fill=pal["accent"], width=max(3, int(0.07*s)))
    if emotion == "regret":  # droopy lid
        d.pieslice([ex - er, ey - er, ex + er, ey + er], 180, 360, fill=ink)


def _draw_dadi(d, cx, cy, s, emotion, pal):
    """Close-up Dadi Kamla: turmeric dupatta, glasses, expression, bangles."""
    skin, dup = pal["skin"], pal["dupatta"]
    d.pieslice([cx - 0.95*s, cy - 1.35*s, cx + 0.95*s, cy + 0.75*s], 180, 360,
               fill=dup)  # dupatta arc
    d.ellipse([cx - 0.62*s, cy - 1.05*s, cx + 0.62*s, cy + 0.35*s], fill=skin)
    d.pieslice([cx - 0.68*s, cy - 1.22*s, cx + 0.68*s, cy - 0.25*s], 180, 360,
               fill=(240, 240, 240))  # grey hair
    for sx in (-1, 1):  # glasses + eyes
        ex = cx + sx * 0.3*s
        d.ellipse([ex - 0.2*s, cy - 0.62*s, ex + 0.2*s, cy - 0.22*s],
                  outline=(30, 20, 20), width=max(3, int(0.05*s)))
        er = 0.07*s if emotion != "shock" else 0.1*s
        d.ellipse([ex - er, cy - 0.42*s - er, ex + er, cy - 0.42*s + er],
                  fill=(20, 12, 10))
    d.line([cx - 0.1*s, cy - 0.42*s, cx + 0.1*s, cy - 0.42*s],
           fill=(30, 20, 20), width=max(3, int(0.05*s)))
    if emotion == "joy":
        d.arc([cx - 0.3*s, cy - 0.25*s, cx + 0.3*s, cy + 0.3*s], 15, 165,
              fill=(90, 30, 30), width=max(4, int(0.07*s)))
    elif emotion == "shock":
        d.ellipse([cx - 0.14*s, cy - 0.08*s, cx + 0.14*s, cy + 0.28*s],
                  fill=(90, 30, 30))
    else:  # knowing smile
        d.arc([cx - 0.28*s, cy - 0.3*s, cx + 0.34*s, cy + 0.22*s], 20, 140,
              fill=(90, 30, 30), width=max(4, int(0.06*s)))
    d.ellipse([cx - 0.07*s, cy - 0.95*s, cx + 0.07*s, cy - 0.81*s],
              fill=(198, 40, 40))  # bindi
    # raised arm with bangles
    d.line([cx + 0.55*s, cy + 0.75*s, cx + 1.15*s, cy - 0.35*s], fill=skin,
           width=max(6, int(0.22*s)))
    for i in range(3):
        bx = cx + (0.92 + i * 0.09) * s
        by = cy + (0.02 - i * 0.16) * s
        d.ellipse([bx - 0.13*s, by - 0.13*s, bx + 0.13*s, by + 0.13*s],
                  outline=(198, 40, 40), width=max(3, int(0.06*s)))


def _leaf(d, cx, cy, s, color):
    d.polygon([(cx, cy - s), (cx + 0.55*s, cy), (cx, cy + s), (cx - 0.55*s, cy)],
              fill=color)
    d.line([cx, cy - s, cx, cy + s], fill=(90, 60, 10), width=max(2, int(0.06*s)))


def render_thumbnail(text, character="kalu", emotion="shock", palette="sunset",
                     fmt="shorts", seed="rayvan"):
    """Shorts cover 1080x1920 or long-form 1280x720. Text <=4 words."""
    if not thumbnail_text_ok(text):
        raise ValueError("thumbnail text must be 1-4 words, <=28 chars")
    if emotion not in EMOTIONS:
        raise ValueError(f"unknown emotion {emotion}")
    pal = PALETTES[palette]
    W, H = (1080, 1920) if fmt == "shorts" else (1280, 720)
    _grad = Image.new("RGB", (1, H))
    _grad.putdata([tuple(int(pal["bg"][i] + (pal["bg2"][i] - pal["bg"][i])
                             * (_y / max(1, H - 1))) for i in range(3))
                   for _y in range(H)])
    img = _grad.resize((W, H))
    d = ImageDraw.Draw(img, "RGBA")
    # sun disc + hills + banyan silhouette + diyas
    d.ellipse([W*0.72, H*0.03, W*1.08, H*0.03 + W*0.36], fill=pal["accent"])  # 10% accent disc
    d.ellipse([-W*0.3, H*0.72, W*0.75, H*1.15], fill=pal["deep"])
    d.ellipse([W*0.35, H*0.8, W*1.3, H*1.2], fill=pal["ink"])
    tx = W * 0.16
    d.rectangle([tx - W*0.035, H*0.34, tx + W*0.035, H*0.82], fill=pal["ink"])
    d.ellipse([tx - W*0.24, H*0.08, tx + W*0.24, H*0.42], fill=pal["deep"])
    rng = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    for i in range(14):  # falling leaves, deterministic
        lx = (rng >> (i % 16)) % W
        ly = (rng * (i + 3)) % int(H * 0.6)
        _leaf(d, lx, ly, 16 + (i % 3) * 7, pal["accent"])
    _leaf(d, W*0.86, H*0.16, W*0.055, pal["leaf_gold"])  # golden wish-leaf
    s = W * (0.30 if fmt == "shorts" else 0.17)
    cx = W * (0.52 if fmt == "shorts" else 0.72)
    cy = H * (0.52 if fmt == "shorts" else 0.58)
    # warm halo disc: value separation for dark crow / warm skin (30% zone)
    _hr = s * 1.28
    d.ellipse([cx - _hr, cy - _hr, cx + _hr, cy + _hr], fill=pal["halo"])
    d.ellipse([cx - _hr, cy - _hr, cx + _hr, cy + _hr],
              outline=pal["accent"], width=max(6, int(W * 0.008)))
    if character == "dadi":
        _draw_dadi(d, cx, cy, s, emotion, pal)
    else:
        _draw_crow(d, cx, cy, s, emotion, pal)
    # big readable text, top band, stroke for contrast
    words = text.upper().split()
    if fmt == "long":
        lines = words
    elif len(words) > 2:
        lines = [" ".join(words[:2]), " ".join(words[2:])]
    else:
        lines = [text.upper()]
    size = int(W * (0.135 if fmt == "shorts" else 0.095))
    font = _font(size)
    y = H * 0.045
    max_tw = W * (0.92 if fmt == "shorts" else 0.58)
    for line in lines:
        if not line:
            continue
        tw = d.textlength(line, font=font)
        while tw > max_tw and size > 40:
            size = int(size * 0.92); font = _font(size)
            tw = d.textlength(line, font=font)
        x = (W - tw) / 2 if fmt == "shorts" else W * 0.04
        d.text((x, y), line, font=font, fill=pal["text"],
               stroke_width=max(4, size // 14), stroke_fill=pal["ink"])
        y += size * 1.12
    return img


def thumbnail_variants(text, character="kalu", fmt="shorts", seed="rayvan"):
    """A/B/C variants: emotion x palette x layout seed, all CTR-safe text."""
    combos = [("shock", "sunset"), ("joy", "river"), ("curious", "sindoor")]
    return [{"variant": chr(65 + i), "emotion": e, "palette": p,
             "image": render_thumbnail(text, character, e, p, fmt,
                                       seed=f"{seed}-{i}")}
            for i, (e, p) in enumerate(combos)]


# ---------------------------------------------------------------- QA
@dataclass
class Packaging:
    title: str
    thumbnail_text: str
    hook: str
    payoff: str = ""
    part: int | None = None
    palette: str = "sunset"
    issues: list = field(default_factory=list)


def packaging_qa(pkg: Packaging):
    """Coherence: title/thumbnail/hook must promise what payoff delivers."""
    issues = []
    t = score_title(pkg.title, pkg.part)
    h = score_hook(pkg.hook)
    if not t["pass"]:
        issues += [f"title:{i}" for i in t["issues"]]
    if not h["pass"]:
        issues += [f"hook:{i}" for i in h["issues"]]
    if not thumbnail_text_ok(pkg.thumbnail_text):
        issues.append("thumbnail_text_over_4_words")
    pal = PALETTES[pkg.palette]
    ratio = contrast_ratio(pal["text"], pal["bg"])
    if ratio < 4.5:  # WCAG AA floor for thumbnail text
        issues.append(f"low_text_contrast_{ratio:.2f}")
    promise = set(_words(pkg.title)) | set(_words(pkg.thumbnail_text))
    truth = set(_words(pkg.hook)) | set(_words(pkg.payoff))
    overlap = promise & truth
    if promise and not overlap:
        issues.append("clickbait_mismatch_no_shared_content_words")
    # thumbnail must not just repeat the whole title (wasted curiosity gap)
    if set(_words(pkg.thumbnail_text)) and set(_words(pkg.thumbnail_text)) >= set(_words(pkg.title)):
        issues.append("thumbnail_repeats_title_no_gap")
    return {"pass": not issues, "issues": issues, "title_score": t["score"],
            "hook_score": h["score"], "contrast": round(ratio, 2),
            "shared_words": sorted(overlap), "publisher_eligible": False}
