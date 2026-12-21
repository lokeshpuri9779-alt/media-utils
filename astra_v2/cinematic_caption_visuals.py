"""Procedural cinematic scene plates and floating caption overlays.

All visuals are generated locally with Pillow. No stock footage, network calls,
hosted image models, or paid APIs are used. Background motion is applied by FFmpeg
during the final render; caption overlays remain crisp and independently positioned.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

WIDTH, HEIGHT = 1080, 1920


def _font(size: int):
    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _palette(phrase: str, index: int) -> tuple[tuple[int, int, int], ...]:
    digest = hashlib.sha256(f"{index}:{phrase}".encode("utf-8")).digest()
    palettes = (
        ((5, 12, 30), (12, 45, 72), (37, 102, 126)),
        ((18, 8, 32), (65, 24, 76), (132, 57, 89)),
        ((5, 24, 25), (12, 72, 67), (51, 126, 103)),
        ((22, 14, 7), (84, 47, 19), (153, 94, 42)),
        ((8, 13, 34), (34, 49, 100), (83, 91, 153)),
    )
    return palettes[digest[0] % len(palettes)]


def _gradient(size: tuple[int, int], colors):
    """Build the vertical gradient with vectorized rows, avoiding per-pixel Python loops."""
    import numpy as np

    width, height = size
    top, middle, bottom = colors
    split = max(1, min(height - 1, round((height - 1) * 0.62)))
    first = np.linspace(top, middle, split + 1, dtype=np.float32)
    second = np.linspace(middle, bottom, height - split, dtype=np.float32)[1:]
    rows = np.concatenate((first, second), axis=0)
    pixels = np.repeat(np.clip(rows, 0, 255).astype(np.uint8)[:, None, :], width, axis=1)
    return Image.fromarray(pixels, "RGB")


def _semantic_motif(phrase: str) -> str | None:
    """Select a literal visual motif only when the narration names one."""
    words = set(__import__("re").findall(r"[a-z]+", phrase.lower()))
    groups = {
        "rocket": {"rocket", "spaceship", "spacecraft", "launch", "astronaut", "orbit"},
        "compass": {"compass", "navigation", "direction", "north", "explore", "explorer"},
        "mountain": {"mountain", "peak", "climb", "summit", "hill"},
        "book": {"book", "read", "library", "page", "chapter"},
        "clock": {"clock", "time", "hour", "minute", "watch", "deadline"},
        "key": {"key", "unlock", "locked", "door", "cipher"},
        "wrench": {"wrench", "machine", "mechanic", "repair", "engine", "tool"},
        "leaf": {"leaf", "plant", "tree", "forest", "nature", "green"},
        "heart": {"heart", "love", "pulse", "emotion"},
        "moon": {"moon", "lunar", "night"},
        "sun": {"sun", "solar", "sunlight", "daylight"},
        "cloud": {"cloud", "weather", "rain", "storm"},
        "flower": {"flower", "bloom", "petal", "garden"},
        "shield": {"shield", "protect", "defense", "safety"},
        "anchor": {"anchor", "ship", "sailor", "ocean", "harbor"},
        "lantern": {"lantern", "light", "glow", "lamp"},
        "bell": {"bell", "ring", "alarm"},
        "star": {"star", "stellar", "constellation", "galaxy"},
    }
    for motif, vocabulary in groups.items():
        if words.intersection(vocabulary):
            return motif
    return None


def _draw_story_subject(draw, phrase: str, digest: bytes) -> str | None:
    """Draw a simple, recognizable foreground illustration for named story objects."""
    import re

    words = set(re.findall(r"[a-z]+", phrase.lower()))
    ink = (226, 239, 250, 235)
    fill = (17, 45, 68, 235)
    glow = (115, 205, 225, 220)
    cx = WIDTH // 2

    if words.intersection({"observatory", "telescope"}):
        # Observatory dome, supporting building and a visibly angled telescope.
        draw.rectangle((300, 720, 780, 865), fill=fill, outline=ink, width=8)
        draw.arc((300, 440, 780, 900), 180, 360, fill=ink, width=10)
        draw.line((300, 670, 780, 670), fill=ink, width=8)
        draw.line((510, 690, 690, 505), fill=glow, width=34)
        draw.line((510, 690, 690, 505), fill=ink, width=7)
        draw.ellipse((655, 470, 725, 540), outline=glow, width=8)
        for x in (365, 455, 625, 715):
            draw.rectangle((x, 765, x+38, 830), fill=(238, 192, 112, 220))
        return "observatory"
    if words.intersection({"asteroid", "meteor", "comet", "planet"}):
        # Faceted asteroid body with craters and a short motion trail.
        draw.line((250, 680, 390, 610), fill=glow, width=8)
        draw.line((280, 735, 405, 675), fill=ink, width=5)
        points = [(cx-180,650),(cx-135,540),(cx-35,490),(cx+105,520),
                  (cx+190,625),(cx+145,755),(cx+20,815),(cx-120,770)]
        draw.polygon(points, fill=fill, outline=ink)
        for x,y,r in ((cx-75,620,30),(cx+65,590,22),(cx+85,710,35),(cx-70,730,18)):
            draw.ellipse((x-r,y-r,x+r,y+r), fill=(6,23,42,220), outline=glow, width=5)
        return "asteroid"
    if words.intersection({"village", "town", "houses", "house", "homes"}):
        # Three varied house silhouettes with roofs, doors and lit windows.
        houses = ((180,650,420,850),(420,570,665,850),(670,670,900,850))
        for left,top,right,bottom in houses:
            roof_y = top + 80
            draw.polygon(((left-25,roof_y),(left+(right-left)//2,top-35),
                          (right+25,roof_y)), fill=glow, outline=ink)
            draw.rectangle((left,roof_y,right,bottom), fill=fill, outline=ink, width=7)
            draw.rectangle((left+(right-left)//2-25,bottom-105,
                            left+(right-left)//2+25,bottom), fill=(8,22,38,255), outline=ink, width=4)
            for wx in (left+35,right-75):
                draw.rectangle((wx,roof_y+35,wx+42,roof_y+88),
                               fill=(246,205,126,240), outline=ink, width=4)
        draw.line((125,855,955,855), fill=ink, width=8)
        return "village"
    if words.intersection({"transmitter", "signal", "radio", "antenna", "warning"}):
        # Radio mast with broadcast waves.
        draw.line((cx,470,cx-115,855), fill=ink, width=12)
        draw.line((cx,470,cx+115,855), fill=ink, width=12)
        for y in (610,720,820):
            draw.line((cx-80,y,cx+80,y), fill=glow, width=8)
        draw.ellipse((cx-32,430,cx+32,494), fill=glow, outline=ink, width=6)
        for radius in (105,175,245):
            draw.arc((cx-radius,410-radius,cx+radius,410+radius),
                     205,335,fill=glow,width=7)
        return "transmitter"
    if words.intersection({"map", "atlas", "chart"}):
        # Open folded map with route and location marker.
        draw.polygon(((260,540),(500,480),(760,545),(820,820),
                      (565,760),(310,835)), fill=fill, outline=ink)
        draw.line((500,480,565,760), fill=ink, width=7)
        draw.line((760,545,820,820), fill=ink, width=7)
        draw.line((350,735,465,650,610,680,735,575), fill=glow, width=10)
        draw.ellipse((690,530,750,590), fill=(245,190,105,255), outline=ink, width=5)
        return "map"
    if words.intersection({"student", "astronaut", "pilot", "scientist"}):
        # A simple human figure with a lab/explorer silhouette.
        draw.ellipse((cx-72,450,cx+72,594), fill=(196,151,119,255), outline=ink, width=7)
        draw.rounded_rectangle((cx-145,590,cx+145,855), radius=65,
                               fill=glow, outline=ink, width=8)
        draw.line((cx-105,670,cx-235,790), fill=ink, width=26)
        draw.line((cx+105,670,cx+235,790), fill=ink, width=26)
        return "person"
    if words.intersection({"star", "stars", "sky", "galaxy", "constellation"}):
        # Star field with one emphasized moving point and connected constellation.
        for j in range(9):
            x = 250 + (digest[j] * 2)
            y = 470 + (digest[j+9] % 300)
            r = 7 + digest[j+18] % 12
            draw.ellipse((x-r,y-r,x+r,y+r), fill=glow)
        points = ((380,620),(510,500),(645,610),(770,480))
        draw.line(points, fill=ink, width=7)
        draw.ellipse((cx-40,555,cx+40,635), fill=(255,219,132,255), outline=ink, width=7)
        return "starfield"
    return None


def create_scene_plate(phrase: str, output: str | Path, index: int = 0) -> Path:
    """Create a full-bleed abstract cinematic plate with layered visual depth."""
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    image = _gradient((WIDTH, HEIGHT), _palette(phrase, index)).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    digest = hashlib.sha256(f"scene:{index}:{phrase}".encode("utf-8")).digest()
    # Large soft orbital forms give the camera move visible parallax-like detail.
    cx = 160 + digest[1] * 2.3
    cy = 360 + digest[2] * 3.1
    radius = 260 + digest[3]
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow, "RGBA")
    gd.ellipse((cx-radius, cy-radius, cx+radius, cy+radius),
               fill=(95, 190, 220, 26))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    image = Image.alpha_composite(image, glow)
    draw = ImageDraw.Draw(image, "RGBA")
    # Draw a literal story object after the glow layer so it remains prominent.
    subject = _draw_story_subject(draw, phrase, digest)
    motif = None
    if subject is None:
        # Keep the deterministic icon fallback for other supported literal nouns.
        motif = _semantic_motif(phrase)
        if motif:
            from astra_v2.procedural_visual_library import MOTIFS, draw_icon
            motif_id = MOTIFS.index(motif)
            variant = digest[7] % 10
            decoration = digest[8] % 10
            draw_icon(draw, motif_id * 100 + variant * 10 + decoration,
                      WIDTH // 2, 650, size=390)
    has_illustration = subject is not None or motif is not None
    # Keep the decorative orbital arcs only on abstract plates; recognizable
    # story subjects need a clean silhouette and uncluttered caption-safe space.
    if not has_illustration:
        for n in range(7):
            offset = n * 42
            draw.arc((300-offset, 520-offset, 1180+offset, 1400+offset),
                     start=188, end=345, fill=(205, 231, 245, 24 + n * 2), width=3)
    for n in range(12):
        x = (digest[(n + 4) % len(digest)] * 4 + n * 73) % WIDTH
        y = (digest[(n + 12) % len(digest)] * 6 + n * 117) % HEIGHT
        r = 2 + digest[(n + 20) % len(digest)] % 5
        draw.ellipse((x-r, y-r, x+r, y+r), fill=(224, 242, 255, 90))
    # Add the secondary geometric anchor only when no literal art was selected.
    if not has_illustration:
        anchor_x = 260 + digest[5] * 2
        anchor_y = 500 + digest[6] * 2
        draw.ellipse((anchor_x-180, anchor_y-180, anchor_x+180, anchor_y+180),
                     outline=(220, 239, 255, 95), width=5)
        draw.ellipse((anchor_x-125, anchor_y-125, anchor_x+125, anchor_y+125),
                     outline=(220, 239, 255, 55), width=2)
        draw.line((anchor_x-300, anchor_y+210, anchor_x+360, anchor_y-250),
                  fill=(210, 235, 255, 55), width=3)
    # Subtle vignette preserves contrast without a text panel.
    vignette = Image.new("L", (WIDTH, HEIGHT), 0)
    vd = ImageDraw.Draw(vignette)
    vd.ellipse((-240, -180, WIDTH+240, HEIGHT+180), fill=210)
    vignette = vignette.filter(ImageFilter.GaussianBlur(180))
    shade = Image.new("RGBA", image.size, (0, 0, 0, 95))
    shade.putalpha(Image.eval(vignette, lambda p: 95 - int(p * 0.35)))
    image = Image.alpha_composite(image, shade)
    image.convert("RGB").save(target, "PNG", optimize=True)
    return target


def create_floating_caption(phrase: str, output: str | Path, index: int = 0) -> Path:
    """Create transparent, shadowed text with no opaque card or lower-third strip."""
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    words = str(phrase).split()
    font_size = 76 if len(words) <= 4 else 68
    font = _font(font_size)
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] > 900 and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    while len(lines) > 2 and font_size > 48:
        font_size -= 4
        font = _font(font_size)
        lines, current = [], ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if draw.textbbox((0, 0), candidate, font=font)[2] > 900 and current:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
    if len(lines) > 2:
        raise ValueError("Caption phrase exceeds the two-line floating-caption limit")
    line_height = font_size + 22
    block_height = len(lines) * line_height
    # Alternate between two safe floating positions; never reserve a fixed strip.
    y = 1040 + (index % 3 - 1) * 92
    y = min(max(820, y), HEIGHT - block_height - 250)
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        x = (WIDTH - (box[2] - box[0])) // 2
        draw.text((x+3, y+5), line, font=font, fill=(0, 0, 0, 185),
                  stroke_width=5, stroke_fill=(0, 0, 0, 150))
        draw.text((x, y), line, font=font, fill=(250, 252, 255, 255),
                  stroke_width=2, stroke_fill=(8, 16, 30, 210))
        y += line_height
    overlay.save(target, "PNG", optimize=True)
    return target


def camera_motion_filter(duration: float, fps: int = 30, reverse: bool = False) -> str:
    """Return a static portrait framing filter without zoom or camera drift."""
    return (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},setsar=1"
    )
