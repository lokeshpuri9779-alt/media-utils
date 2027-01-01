"""Banyan colour script v2 — harmonious, high-contrast, identity-stable.

Principles (thumbnail/animation research): complementary hue pairs,
60-30-10 distribution, value contrast before hue, desaturated grounds
with saturated accents at ~10%, never two saturated complements at
equal brightness (edge vibration), identity colours fixed across
scenes so cast stays recognisable. Mirrors thumbnail_system PALETTES.
"""
from __future__ import annotations

IDENTITY = {
    "skin": (146, 88, 54), "dupatta": (255, 193, 7),
    "sari": (190, 40, 54), "sari_light": (224, 92, 66),
    "crow": (24, 26, 40), "crow_wing": (58, 62, 92),
    "beak": (255, 160, 0), "feather": (255, 193, 7),
    "leaf_gold": (255, 204, 0), "leaf_green": (104, 196, 84),
    "cream": (255, 248, 230),
}

# Scene scripts: sky gradient + environment + accent. Cool desaturated
# grounds, warm accents carry wish/gold beats.
SCENES = {
    "dawn_intro": {"sky_top": (38, 52, 120), "sky_mid": (0, 110, 128),
                   "sky_bot": (255, 196, 110), "hills_far": (52, 62, 104),
                   "hills_near": (30, 78, 66), "river": (0, 120, 140),
                   "ground": (46, 92, 48), "ground_light": (74, 128, 58),
                   "canopy": (28, 104, 56), "canopy_light": (128, 196, 84),
                   "trunk": (104, 70, 44), "accent": (255, 176, 0)},
    "wish": {"sky_top": (36, 24, 84), "sky_mid": (72, 44, 120),
             "sky_bot": (255, 176, 90), "hills_far": (44, 36, 88),
             "hills_near": (24, 64, 58), "river": (0, 100, 124),
             "ground": (38, 84, 46), "ground_light": (64, 116, 54),
             "canopy": (22, 92, 50), "canopy_light": (116, 184, 78),
             "trunk": (96, 64, 40), "accent": (255, 204, 0)},
    "coin_rain": {"sky_top": (38, 52, 120), "sky_mid": (150, 84, 110),
                  "sky_bot": (255, 204, 110), "hills_far": (58, 56, 100),
                  "hills_near": (32, 80, 64), "river": (0, 116, 136),
                  "ground": (48, 94, 48), "ground_light": (80, 132, 58),
                  "canopy": (30, 106, 54), "canopy_light": (140, 204, 88),
                  "trunk": (108, 72, 44), "accent": (255, 190, 0)},
    "leaf_morph": {"sky_top": (18, 74, 72), "sky_mid": (36, 128, 96),
                   "sky_bot": (255, 224, 150), "hills_far": (28, 84, 72),
                   "hills_near": (22, 88, 52), "river": (0, 128, 138),
                   "ground": (42, 100, 50), "ground_light": (86, 142, 62),
                   "canopy": (26, 112, 56), "canopy_light": (148, 212, 92),
                   "trunk": (100, 68, 42), "accent": (255, 128, 128)},
    "dusk_proverb": {"sky_top": (44, 28, 84), "sky_mid": (128, 62, 96),
                     "sky_bot": (255, 190, 110), "hills_far": (52, 42, 88),
                     "hills_near": (30, 72, 60), "river": (0, 104, 128),
                     "ground": (42, 88, 46), "ground_light": (70, 122, 56),
                     "canopy": (26, 98, 52), "canopy_light": (124, 190, 82),
                     "trunk": (102, 68, 42), "accent": (255, 193, 7)},
    "cliffhanger": {"sky_top": (20, 16, 58), "sky_mid": (44, 32, 96),
                    "sky_bot": (190, 110, 90), "hills_far": (34, 30, 72),
                    "hills_near": (20, 58, 52), "river": (0, 88, 112),
                    "ground": (34, 78, 44), "ground_light": (58, 108, 52),
                    "canopy": (20, 84, 46), "canopy_light": (104, 170, 74),
                    "trunk": (88, 58, 38), "accent": (255, 204, 0)},
}
EMOTION_SCENE = {"shock": "coin_rain", "joy": "leaf_morph",
                 "regret": "dusk_proverb", "curious": "wish",
                 "proud": "dawn_intro", "determined": "wish"}


def scene(name="dawn_intro"):
    return {**SCENES[name], **IDENTITY}


def lerp_colour(a, b, f):
    f = max(0.0, min(1.0, f))
    return tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def script_at(t, duration=10.5):
    """Colour script over the pilot arc: dawn -> wish -> coins ->
    leaf morph -> dusk. Returns interpolated scene dict."""
    stops = [(0.0, "dawn_intro"), (0.42, "wish"), (0.62, "coin_rain"),
             (0.82, "leaf_morph"), (1.0, "dusk_proverb")]
    p = max(0.0, min(1.0, t / duration)) if duration else 0.0
    for (p0, n0), (p1, n1) in zip(stops, stops[1:]):
        if p <= p1:
            f = (p - p0) / (p1 - p0) if p1 > p0 else 0.0
            a, b = SCENES[n0], SCENES[n1]
            return {**{k: lerp_colour(a[k], b[k], f) for k in a},
                    **IDENTITY}
    return scene("dusk_proverb")
