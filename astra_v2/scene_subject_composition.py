"""Deterministic focal-subject framing for varied story-shot composition.

This changes placement and scale only; it does not claim semantic matching.
"""
from PIL import Image


# Subject drawings use a common full-frame coordinate system. Crop their
# non-transparent bounds, then place the crop at a controlled focal point.
LAYOUTS = {
    "center": (0.92, 0.50, 0.48),
    "left": (0.82, 0.32, 0.48),
    "right": (0.82, 0.68, 0.48),
    "close": (1.12, 0.50, 0.43),
    "wide": (0.72, 0.50, 0.52),
}


def compose_subject_layer(layer, layout="center"):
    """Return an RGBA layer with the subject framed using a named layout."""
    if not isinstance(layer, Image.Image):
        raise TypeError("subject layer must be a PIL image")
    rgba = layer.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    result = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    if bounds is None:
        return result
    scale, center_x, center_y = LAYOUTS.get(str(layout), LAYOUTS["center"])
    subject = rgba.crop(bounds)
    width = max(1, round(subject.width * scale))
    height = max(1, round(subject.height * scale))
    subject = subject.resize((width, height), Image.Resampling.LANCZOS)
    x = round(rgba.width * center_x - width / 2)
    y = round(rgba.height * center_y - height / 2)
    result.alpha_composite(subject, (x, y))
    return result
