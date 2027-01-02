"""Opt-in backdrop composition for ASTRA Studio's existing Pillow renderer.

Preserves full-frame size and leaves captions/foreground actor compositing intact.
Uses original SVG library's scene/palette identities, drawn natively by Pillow
so no new runtime rasterization dependency is required.
"""
from __future__ import annotations
import hashlib
import re
import os
import math
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw
from astra_v2.visual_artifact_library import SCENES, PALETTES

SCENE_TERMS = {
    "observatory": ("observatory", "telescope", "planetarium", "stargazing"),
    "forest": ("log cabin", "mossy tree", "tree root", "plunge pool", "waterfall", "waterfalls", "forest", "woods", "woodland", "jungle", "rainforest"),
    # British "harbour" is the spelling the story forge authors; without it
    # harbour-set stories fail background preflight as scene_unresolved.
    "harbor": ("riverside festival", "river bridge", "river crossing", "river race", "riverbank", "riverside", "harbor", "harbour", "dock", "port", "marina", "seaport", "pier", "quay", "quayside", "jetty", "wharf", "river"),
    "library": ("sealed archive", "archive room", "archive", "archives", "archive stacks", "record room", "records room", "bookshelf", "bookshelves", "book stacks", "stacks", "shelves", "shelf", "reading room", "library", "bookstore"),
    # Bare "station" also means the International Space Station; require rail context.
    "railway": ("railway", "train", "train station", "railway station",
                "rail station", "station platform", "rail platform",
                "metro station", "subway station", "railroad", "locomotive"),
    "village": ("festival stage", "village stage", "town parade", "festival parade", "town festival", "village market", "bakery", "bakehouse", "harvest festival", "harvest", "farmland", "farm", "crop fields", "village", "hamlet", "countryside", "wooden cabin", "cabin"),
    "mountain": ("hillside tunnel", "mountain pass", "hill path", "hillside", "mountain", "summit", "mountains", "cliff", "peak", "gorge"),
    "desert": ("desert", "dune", "sand dunes", "oasis"),
    "underwater": ("underwater", "undersea", "under the sea", "beneath the sea", "ocean", "ocean floor", "seafloor", "coral", "seabed", "reef", "deep sea", "submarine", "sonar"),
    "space": ("space", "iss", "orbital", "orbit", "planet", "galaxy", "cosmos", "astronaut"),
    "laboratory": ("laboratory", "lab", "research lab", "science lab"),
    "garden": ("garden", "greenhouse", "botanical garden", "flower garden", "meadow", "lawn", "park gate", "community park"),
    "lighthouse": ("lighthouse", "beacon tower"),
    "cave": ("cave", "cavern", "grotto", "underground cavern"),
    "city": ("concert hall", "running track", "rehearsal room", "backstage", "city", "street", "downtown", "skyscraper", "metropolis",
            "clock tower", "market square", "marketplace", "town square", "hotel room", "hotel lobby"),
    "workshop": ("workshop", "mechanic", "garage", "repair shop"),
    "castle": ("castle", "fortress", "citadel"),
    "snowfield": ("winter cabin", "snowy drift", "snowy", "snowfield", "snow", "winter", "ice", "blizzard", "glacier", "tundra"),
    "island": ("island", "archipelago", "tropical island"),
    "museum": ("museum", "exhibition hall", "art gallery"),
}

def analyze_story_scene(shot):
    """One deterministic, side-effect-free scene decision for the full pipeline.

    Explicit storyboard locations outrank narration. Narrated beat headings and
    speech outrank legacy visual asset tags (e.g. planet or ship), which are not
    reliable evidence of the story's setting. Unknown environments stay unresolved
    rather than silently selecting unrelated artwork.
    """
    def match_field(key):
        value = shot.get(key)
        if not isinstance(value, str) or not value.strip():
            return None
        text = value.lower()
        matches = []
        for scene in SCENES:
            term = next((candidate for candidate in SCENE_TERMS[scene]
                         if re.search(r"\b" + re.escape(candidate) + r"\b", text)), None)
            if term:
                matches.append((len(term), scene, term))
        if not matches:
            return None
        _, scene, term = max(matches, key=lambda item: item[0])
        return {"scene": scene, "source_field": key,
                "matched_term": term, "needs_background": False}

    # Reliable authored setting and narration first.
    for key in ("story_environment", "scene_environment", "scene_location", "setting",
                "visual_prompt", "visual_intent", "headline", "speech"):
        result = match_field(key)
        if result:
            return result

    # A descriptive visual phrase (e.g. "A forest clearing") is a real
    # location cue and may refine a title-derived location. A bare token
    # (e.g. "planet", "ship", "orbit") is only an asset hint, so defer it.
    visual = shot.get("visual")
    if isinstance(visual, str) and len(visual.split()) > 1:
        result = match_field("visual")
        if result:
            return result

    result = match_field("story_title")
    if result:
        return result

    # Keep single-token storyboard tags usable when no stronger context exists.
    result = match_field("visual")
    if result:
        return result
    return {"scene": None, "source_field": None,
            "matched_term": None, "needs_background": True}



def infer_consistent_story_scene(story):
    """Return a taxonomy-backed shared setting, never a renderer-only guess.

    An explicit story-level setting wins. Otherwise, inherit a scene only when
    every beat that supplies a recognizable setting agrees on the same scene.
    Unknown-only and conflicting stories remain unresolved; no generic
    'meadow' or unrelated background is silently assigned.
    """
    if not isinstance(story, dict):
        return None
    top = story.get("story_environment")
    if isinstance(top, str) and top.strip():
        resolved = analyze_story_scene({"story_environment": top})["scene"]
        if resolved:
            return resolved
    beats = story.get("story_beats")
    if not isinstance(beats, (list, tuple)):
        return None
    # Preserve the established opening-location continuity rule. A later
    # explicit shot may override it locally, while unresolved shots can still
    # inherit the known opening scene.
    if beats and isinstance(beats[0], dict):
        opening = analyze_story_scene(beats[0])["scene"]
        if opening:
            return opening
    scenes = {
        result["scene"]
        for beat in beats if isinstance(beat, dict)
        for result in (analyze_story_scene(beat),)
        if result["scene"]
    }
    if len(scenes) == 1:
        return next(iter(scenes))
    if scenes:
        return None
    # If the authored beats contain no recognizable setting, a single
    # taxonomy-backed visual-bible location may supply the shared backdrop.
    # Multiple distinct or unresolved locations remain ambiguous and fail closed.
    locations = (story.get("visual_bible") or {}).get("locations")
    if isinstance(locations, dict):
        bible_scenes = {
            result["scene"]
            for description in locations.values()
            if isinstance(description, str)
            for result in (analyze_story_scene({"visual_prompt": description}),)
            if result["scene"]
        }
        if len(bible_scenes) == 1:
            return next(iter(bible_scenes))
    return None


def choose_scene(shot):
    return analyze_story_scene(shot)["scene"]

@lru_cache(maxsize=64)
def _cached_pack_background(root_path, scene, identity, video_format, size, shot_number=None, selection_index=None):
    """Return both decoded art and its verified provenance, cached per shot."""
    from astra_v2.quality_asset_selector import select_assets
    from PIL import ImageOps
    root = Path(root_path)
    # The configured graphic-novel derivative style is specific to the
    # observatory art set. Applying it globally silently filters out otherwise
    # approved city, forest, underwater, and other scene backgrounds.
    selected_style = (
        os.getenv("ASTRA_ASSET_PACK_STYLE") if scene == "observatory" else None
    ) or ("graphic-novel-illustration" if scene == "observatory" else None)
    candidates = select_assets(root, kind="background", tags=(scene,),
                               style=selected_style,
                               video_format=video_format, limit=50)
    # A preferred derivative style must not make an otherwise approved
    # environment disappear. Retry against the same scene and format without
    # the optional style filter; select_assets still enforces approval,
    # integrity, license, and format constraints.
    if not candidates and selected_style is not None:
        candidates = select_assets(root, kind="background", tags=(scene,),
                                   style=None, video_format=video_format,
                                   limit=50)
    if not candidates:
        return None
    seed = int.from_bytes(hashlib.sha256(str(identity).encode()).digest()[:4], "big")
    # Reuse an environment's style but vary the actual artwork viewpoint by
    # authored shot. A story-stable identity alone previously reused ONE PNG
    # for every beat, even when 50 verified alternatives were available.
    count = len(candidates)
    stride = max(1, count // 4)
    while math.gcd(stride, count) != 1:
        stride += 1
    offset = (int(selection_index) if selection_index is not None else
              (int(shot_number) - 1) if shot_number is not None else 0)
    chosen = candidates[(seed + offset * stride) % count]
    with Image.open(root / chosen["path"]) as source:
        decoded = source.convert("RGB")
        chosen = dict(chosen)
        chosen["decoded_rgb_sha256"] = hashlib.sha256(
            str(decoded.size).encode("ascii") + b"\0" + decoded.tobytes()
        ).hexdigest()
        backdrop = ImageOps.fit(decoded, size,
                                method=Image.Resampling.LANCZOS)
    return backdrop, chosen


def apply_pack_background(image, shot, identity, *, root=None, video_format="shorts",
                          shot_number=None, selection_index=None):
    """Apply a validated background and audit what the compositor really used."""
    from astra_v2.asset_usage_audit import observe
    if video_format not in ("shorts", "long"):
        raise ValueError("invalid video format")
    if shot_number is not None and (not isinstance(shot_number, int) or shot_number < 1):
        raise ValueError("shot_number must be a positive integer")
    analysis = analyze_story_scene(shot)
    scene = analysis["scene"]
    if analysis["needs_background"]:
        observe(shot_number, analysis, "scene_unresolved", identity)
        return image
    configured = root or os.getenv("ASTRA_ASSET_PACK_ROOT")
    if not configured:
        observe(shot_number, analysis, "root_unconfigured", identity)
        return image
    root_path = str(Path(configured).resolve())
    if not (Path(root_path) / "art" / "manifest.json").is_file():
        observe(shot_number, analysis, "manifest_missing", identity)
        return image
    # Avoid reusing decoded artwork across calls unless the restored pack is
    # explicitly immutable. Otherwise selection must revalidate changed files.
    cache_allowed = (os.getenv("ASTRA_ASSET_PACK_ENABLED") == "1" and
                     os.getenv("ASTRA_ASSET_PACK_IMMUTABLE") == "1")
    loader = _cached_pack_background if cache_allowed else _cached_pack_background.__wrapped__
    selection = loader(root_path, scene, str(identity), video_format, image.size,
                       shot_number, selection_index)
    if selection is None:
        observe(shot_number, analysis, "no_matching_background", identity)
        return image
    backdrop, chosen = selection
    rendered = Image.blend(image.convert("RGB"), backdrop, 0.65)
    observe(shot_number, analysis, "selected", identity,
            asset=chosen, before=image, after=rendered)
    return rendered

def apply_backdrop(image, shot, identity):
    if image.mode != "RGB" or image.size != (1080,1920):
        raise ValueError("ASTRA artifact backdrop requires RGB 1080x1920")
    scene=choose_scene(shot)
    if scene is None:
        return image
    seed=int.from_bytes(hashlib.sha256((str(identity) + "|" + scene).encode()).digest()[:4],"big")
    palette=PALETTES[seed%len(PALETTES)]
    bg,accent,light,star=palette
    # Upper half environmental silhouette; actors and captions remain rendered
    # later by the existing Studio pipeline.
    overlay=Image.new("RGBA",image.size,(0,0,0,0))
    d=ImageDraw.Draw(overlay)
    if scene in {"city","village","castle","library","museum","workshop","laboratory"}:
        for i in range(7):
            x=i*165-25
            h=200+(seed//(i+1))%230
            d.rectangle((x,940-h,x+130,940),fill=accent+"99")
            for yy in range(940-h+35,925,65):
                d.rectangle((x+30,yy,x+55,yy+22),fill=light+"88")
    elif scene in {"forest","garden","island","snowfield","mountain","desert"}:
        for i in range(7):
            x=i*190-80
            peak=380+(seed//(i+1))%260
            d.polygon(((x,950),(x+100,950-peak),(x+220,950)),fill=accent+"99")
    elif scene in {"observatory","lighthouse","railway","harbor","space"}:
        d.ellipse((240,380,840,980),outline=light+"99",width=22)
        d.polygon(((280,940),(360,530),(720,530),(800,940)),fill=accent+"88")
    else:
        for i in range(11):
            x=(seed+i*193)%1080
            y=300+(seed//(i+1))%600
            r=15+(i*11)%70
            d.ellipse((x-r,y-r,x+r,y+r),outline=light+"99",width=7)
    # Distinct scene identity marker prevents identical silhouette variants.
    scene_code = SCENES.index(scene) + 1
    for bit in range(5):
        if scene_code & (1 << bit):
            x = 80 + bit * 32
            d.rounded_rectangle((x, 1000, x + 22, 1022), radius=5, fill=light + "bb")
    # Confine environmental art to the upper scene region. Existing subject,
    # headline, and caption drawing retain ownership of their own layers.
    overlay.paste((0, 0, 0, 0), (0, 1100, 1080, 1920))
    image.paste(Image.alpha_composite(image.convert("RGBA"),overlay).convert("RGB"))
    return image
