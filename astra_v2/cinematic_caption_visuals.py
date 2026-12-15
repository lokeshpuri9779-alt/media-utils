"""Story-aware locally drawn cinematic plates and floating caption overlays.

Scenes use deterministic illustrated harbor elements keyed to story language.
No network, stock media, or paid image APIs are used.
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


def _gradient(size, top, bottom):
    width, height = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[i] * (1-t) + bottom[i] * t) for i in range(3))
        draw.line((0, y, width, y), fill=color)
    return image


def _has(text: str, *words: str) -> bool:
    return any(word in text for word in words)


def create_scene_plate(phrase: str, output: str | Path, index: int = 0) -> Path:
    """Draw a story-aware harbor scene with changing subjects and actions."""
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = str(phrase).lower()
    digest = hashlib.sha256((str(index) + ":" + text).encode("utf-8")).digest()
    dawn = _has(text, "dawn", "morning", "sunrise")
    storm = _has(text, "wind", "rough", "restless", "shadow", "dark", "winter")
    lit = _has(text, "light", "lantern", "lamp", "flame", "beam", "reflector", "flash")
    boat = _has(text, "boat", "vessel", "fishing", "channel", "harbor", "rocks", "sea")
    rocks = _has(text, "rock", "channel", "narrow")
    glass = _has(text, "glass", "shelter", "reflector", "mirror")
    keeper = _has(text, "keeper", "carried", "placed", "remembered", "turned", "repaired")
    sky_top = (38, 67, 91) if dawn else ((8, 18, 37) if storm else (17, 42, 66))
    sky_bottom = (210, 132, 77) if dawn else ((27, 48, 72) if storm else (52, 91, 111))
    image = _gradient((WIDTH, HEIGHT), sky_top, sky_bottom).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")

    # Distant coastline and layered sea establish a consistent cinematic world.
    horizon = 1110 + (digest[0] % 90)
    draw.polygon([(0, horizon-120), (150, horizon-205), (330, horizon-145),
                  (520, horizon-230), (760, horizon-130), (930, horizon-195),
                  (1080, horizon-115), (1080, HEIGHT), (0, HEIGHT)],
                 fill=(8, 25, 39, 255))
    for layer in range(5):
        y = horizon + 110 + layer * 130
        points = []
        for x in range(-30, WIDTH+60, 60):
            yy = y + math.sin((x + index*31 + layer*47) / 115) * (15 + layer*3)
            points.append((x, int(yy)))
        points.extend([(WIDTH+40, HEIGHT), (-40, HEIGHT)])
        draw.polygon(points, fill=(14+layer*3, 54+layer*5, 72+layer*4, 235))

    # Moon/sun glow is tied to the story's time and light state.
    if dawn:
        sun_x = 170 + digest[1] % 700
        draw.ellipse((sun_x-115, horizon-430, sun_x+115, horizon-200),
                     fill=(255, 205, 130, 225))
        draw.ellipse((sun_x-165, horizon-480, sun_x+165, horizon-150),
                     fill=(255, 194, 117, 45))
    elif lit:
        glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gx = 740 if index % 2 else 320
        gd.ellipse((gx-210, horizon-600, gx+210, horizon-180),
                   fill=(255, 190, 92, 65))
        image = Image.alpha_composite(image, glow)
        draw = ImageDraw.Draw(image, "RGBA")

    # Lighthouse: recognizable architecture, with a lantern room and balcony.
    tower_x = 820 if index % 2 else 205
    tower_base = horizon + 40
    tower_top = horizon - 640
    draw.polygon([(tower_x-76, tower_base), (tower_x-48, tower_top+80),
                  (tower_x+48, tower_top+80), (tower_x+76, tower_base)],
                 fill=(25, 31, 39, 255))
    draw.rectangle((tower_x-64, tower_top+45, tower_x+64, tower_top+112),
                   fill=(37, 43, 48, 255))
    draw.rectangle((tower_x-94, tower_top+105, tower_x+94, tower_top+132),
                   fill=(16, 24, 32, 255))
    draw.rectangle((tower_x-53, tower_top+3, tower_x+53, tower_top+70),
                   fill=(22, 31, 41, 255), outline=(180, 194, 196, 180), width=7)
    draw.polygon([(tower_x-67, tower_top+5), (tower_x, tower_top-42),
                  (tower_x+67, tower_top+5)], fill=(17, 26, 35, 255))
    for wy in (horizon-350, horizon-150, horizon+65):
        draw.rectangle((tower_x-13, wy, tower_x+13, wy+52),
                       fill=(238, 179, 104, 180) if lit else (9, 17, 24, 255))

    # Keeper silhouette appears when the narration describes a human action.
    if keeper:
        kx = tower_x + (115 if tower_x < WIDTH//2 else -115)
        ky = horizon + 5
        draw.ellipse((kx-27, ky-145, kx+27, ky-91), fill=(8, 15, 22, 255))
        draw.polygon([(kx-35, ky-95), (kx+35, ky-95), (kx+48, ky+15),
                      (kx-48, ky+15)], fill=(8, 15, 22, 255))
        draw.line((kx-18, ky-40, kx-68, ky+5), fill=(8, 15, 22, 255), width=18)
        draw.line((kx+18, ky-40, kx+60, ky-72), fill=(8, 15, 22, 255), width=18)
        if lit:
            draw.ellipse((kx+48, ky-93, kx+76, ky-65), fill=(255, 194, 92, 255))

    # A beam sweeps toward the channel only when the story reaches illumination.
    if lit and _has(text, "beam", "sweep", "light", "lantern", "flash"):
        direction = 1 if tower_x < WIDTH//2 else -1
        bx = tower_x + direction*700
        draw.polygon([(tower_x, tower_top+34), (bx, horizon-230),
                      (bx, horizon+35)], fill=(255, 218, 142, 48))
        draw.line((tower_x, tower_top+35, bx, horizon-95),
                  fill=(255, 230, 170, 125), width=7)

    # Boat position progresses across the channel as the story advances.
    if boat:
        progress = (index % 9) / 8
        boat_x = int(170 + progress*700)
        boat_y = horizon + 10 + int(math.sin(index*0.8)*18)
        draw.polygon([(boat_x-125, boat_y), (boat_x+118, boat_y),
                      (boat_x+72, boat_y+55), (boat_x-82, boat_y+55)],
                     fill=(8, 17, 25, 255))
        draw.polygon([(boat_x-12, boat_y-115), (boat_x-12, boat_y-8),
                      (boat_x+68, boat_y-8)], fill=(220, 211, 183, 225))
        draw.line((boat_x-15, boat_y-125, boat_x-15, boat_y+2),
                  fill=(13, 23, 30, 255), width=9)
        draw.line((boat_x-95, boat_y+65, boat_x+90, boat_y+65),
                  fill=(190, 219, 221, 150), width=5)

    # Hazardous rocks become visible near the channel, not in every scene.
    if rocks:
        for n in range(4):
            rx = 300 + n*175 + (digest[n] % 55)
            ry = horizon + 125 + (n % 2)*75
            draw.polygon([(rx-70, ry+50), (rx-42, ry-25), (rx+8, ry-62),
                          (rx+58, ry-8), (rx+80, ry+50)],
                         fill=(7, 18, 25, 255))
            draw.line((rx-35, ry-12, rx+10, ry-45),
                      fill=(105, 128, 129, 120), width=5)

    # Glass shelter / reflector is an explicit object in relevant story beats.
    if glass:
        # Shift to a close, legible action insert: the sheltered lamp and reflector
        # become the foreground subject instead of another distant lighthouse plate.
        sx = 610 + (digest[2] % 90)
        sy = 760 + (digest[3] % 55)
        draw.rounded_rectangle((sx-220, sy-270, sx+220, sy+270), radius=28,
                               fill=(10, 28, 42, 205),
                               outline=(214, 235, 238, 235), width=18)
        draw.rectangle((sx-178, sy-225, sx+178, sy+225),
                       fill=(143, 204, 217, 48),
                       outline=(180, 218, 226, 220), width=9)
        # Reflector, warm lamp core, and a keeper's arm placing it behind glass.
        draw.ellipse((sx-92, sy-105, sx+92, sy+79),
                     fill=(255, 199, 111, 235))
        draw.ellipse((sx-150, sy-165, sx+150, sy+135),
                     outline=(255, 211, 130, 115), width=18)
        draw.line((sx-330, sy+210, sx-95, sy+30),
                  fill=(8, 15, 22, 255), width=54)
        draw.line((sx-95, sy+30, sx-35, sy-28),
                  fill=(8, 15, 22, 255), width=36)
        draw.line((sx-178, sy-225, sx+178, sy+225),
                  fill=(224, 235, 226, 120), width=7)

    # Wind and weather have visible directional movement, not decorative geometry.
    if storm:
        for n in range(9):
            y = 260 + n*83
            x = (digest[n] * 3 + n*119) % WIDTH
            draw.arc((x-160, y-25, x+180, y+60), 195, 335,
                     fill=(204, 222, 230, 65), width=5)

    # Vignette keeps captions legible while leaving the illustration full bleed.
    vignette = Image.new("L", (WIDTH, HEIGHT), 0)
    vd = ImageDraw.Draw(vignette)
    vd.ellipse((-240, -180, WIDTH+240, HEIGHT+180), fill=210)
    vignette = vignette.filter(ImageFilter.GaussianBlur(180))
    shade = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shade.putalpha(Image.eval(vignette, lambda p: 68 - int(p*0.22)))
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
        candidate = (current + " " + word).strip()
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
            candidate = (current + " " + word).strip()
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
    """Apply a restrained continuous push-in or pull-out across a scene."""
    if duration <= 0 or fps <= 0:
        raise ValueError("Camera motion requires positive duration and frame rate")
    zoom = "max(1.0,1.12-on*0.0008)" if reverse else "min(1.12,1+on*0.0008)"
    return (
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':"
        f"y='ih/2-(ih/zoom/2)':d=1:s={WIDTH}x{HEIGHT}:fps={fps}"
    )
