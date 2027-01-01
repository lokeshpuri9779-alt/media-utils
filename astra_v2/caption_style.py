"""Shared caption style: background 70% transparent (30% opacity).

Lokesh's spec (2027-01-01): caption background transparent 70%.
Alpha = round(0.30 * 255) = 77. Readability is carried by a strong
dark text stroke + shadow, not by an opaque band.
"""
from __future__ import annotations

CAPTION_BG_OPACITY = 0.30            # 30% opaque
CAPTION_BG_TRANSPARENCY = 0.70       # 70% transparent
CAPTION_BG_ALPHA = int(CAPTION_BG_OPACITY * 255 + 0.5)   # 77
CAPTION_BG_RGBA = (18, 16, 28, CAPTION_BG_ALPHA)
CAPTION_BG_HEX8 = "#12101c4d"        # same colour/alpha for CSS lanes
CAPTION_TEXT_RGBA = (255, 248, 230, 255)
CAPTION_STROKE_RGBA = (0, 0, 0, 235)
CAPTION_STROKE_WIDTH = 3
CAPTION_SHADOW_RGBA = (0, 0, 0, 200)


def composite_over(bg_rgba, base_rgb):
    """Alpha-composite caption background over a scene colour (RGB)."""
    a = bg_rgba[3] / 255.0
    return tuple(round(bg_rgba[i] * a + base_rgb[i] * (1 - a)) for i in range(3))


def _luminance(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb_a, rgb_b):
    la, lb = _luminance(rgb_a), _luminance(rgb_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def caption_contrast_report(scene_rgb):
    """Contrast of text and of its dark stroke vs composited background."""
    comp = composite_over(CAPTION_BG_RGBA, scene_rgb)
    return {
        "scene_rgb": scene_rgb,
        "composited_bg_rgb": comp,
        "bg_alpha": CAPTION_BG_ALPHA,
        "bg_opacity": round(CAPTION_BG_ALPHA / 255, 3),
        "bg_transparency": round(1 - CAPTION_BG_ALPHA / 255, 3),
        "text_contrast": round(contrast_ratio(CAPTION_TEXT_RGBA[:3], comp), 2),
        "stroke_contrast": round(contrast_ratio((0, 0, 0), comp), 2),
    }


def composite_caption_background(image, box, radius=34):
    """Draw the 70%-transparent caption band onto an RGBA image.

    Pillow's ImageDraw replaces pixels (including alpha) instead of
    blending, so the band must be alpha-composited via an overlay;
    drawing it directly would render opaque after convert("RGB").
    """
    from PIL import Image, ImageDraw
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).rounded_rectangle(box, radius, fill=CAPTION_BG_RGBA)
    image.alpha_composite(overlay)
    return image
