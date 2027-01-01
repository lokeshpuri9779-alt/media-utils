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

from astra_v2.caption_style import (CAPTION_BG_RGBA, CAPTION_STROKE_RGBA,
                                    CAPTION_STROKE_WIDTH)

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


def _palette(phrase: str, index: int, asset_namespace: str = "") -> tuple[tuple[int, int, int], ...]:
    digest = hashlib.sha256(f"{asset_namespace}:{index}:{phrase}".encode("utf-8")).digest()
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
        "heart": {"heart", "love", "emotion"},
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

    if words.intersection({"switch", "toggle", "lever", "switches"}):
        # A distinctive industrial toggle switch, with a visible pivot and status lamps.
        draw.rounded_rectangle((cx-275,535,cx+275,965), radius=42,
                               fill=(24,43,57,255), outline=ink, width=14)
        draw.rounded_rectangle((cx-220,590,cx+220,910), radius=24,
                               outline=glow, width=8)
        draw.ellipse((cx-72,700,cx+72,844), fill=(9,24,38,255), outline=ink, width=8)
        draw.line((cx,770,cx+92,610), fill=(245,190,105,255), width=34)
        draw.ellipse((cx+54,560,cx+130,636), fill=(245,190,105,255), outline=ink, width=8)
        draw.ellipse((cx-165,625,cx-125,665), fill=(95,211,151,255), outline=ink, width=5)
        draw.ellipse((cx+125,625,cx+165,665), fill=(236,112,94,255), outline=ink, width=5)
        return "industrial_toggle_switch"
    if words.intersection({"warehouse", "factory", "loading", "dock", "shelves"}):
        # Warehouse interior with trusses, storage racks, crates and a lit loading bay.
        draw.polygon(((150,650),(cx,455),(930,650)), fill=(17,39,55,255), outline=ink)
        draw.line((150,650,cx,455,930,650), fill=glow, width=12)
        for x in (245,430,650,835):
            draw.line((x,640,x,1000), fill=ink, width=15)
            draw.line((x-75,760,x+75,760), fill=glow, width=8)
            draw.line((x-75,900,x+75,900), fill=glow, width=8)
            draw.rectangle((x-62,680,x+62,748), fill=(135,104,72,245), outline=ink, width=6)
            draw.rectangle((x-62,820,x+62,890), fill=(135,104,72,245), outline=ink, width=6)
        draw.rectangle((cx-110,680,cx+110,1000), fill=(8,22,38,255), outline=ink, width=10)
        draw.ellipse((cx-28,710,cx+28,766), fill=(245,190,105,255), outline=ink, width=5)
        return "warehouse_racking"
    if words.intersection({"sensor", "sensors", "radar", "motion", "encrypted", "encryption"}):
        # Motion sensor with a clear detection field and a tracked moving target.
        draw.rounded_rectangle((cx-125,720,cx+125,900), radius=28,
                               fill=(22,50,69,255), outline=ink, width=10)
        draw.ellipse((cx-42,765,cx+42,847), fill=glow, outline=ink, width=7)
        draw.arc((cx-290,540,cx+290,1120), 205,335, fill=ink, width=10)
        draw.arc((cx-390,430,cx+390,1230), 205,335, fill=glow, width=8)
        draw.line((cx,805,cx+250,570), fill=(245,190,105,255), width=9)
        draw.ellipse((cx+218,535,cx+282,599), fill=(245,190,105,255), outline=ink, width=6)
        return "motion_sensor"
    if words.intersection({"retail", "store", "shop", "customer", "checkout", "aisle", "aisles"}):
        # Top-down retail floor plan with shelves, checkout and a visible customer route.
        draw.rounded_rectangle((145,500,935,1010), radius=24,
                               fill=(13,35,49,255), outline=ink, width=12)
        for x in (270,440,610,780):
            draw.rounded_rectangle((x-42,575,x+42,820), radius=10,
                                   fill=(40,83,99,255), outline=glow, width=6)
            for y in (620,690,760):
                draw.line((x-28,y,x+28,y), fill=ink, width=5)
        draw.rectangle((680,875,870,965), fill=(35,91,76,255), outline=ink, width=8)
        route=((185,900),(185,840),(350,840),(350,470),(545,470),(545,850),(660,850),(660,920))
        draw.line(route, fill=(245,190,105,255), width=16, joint="curve")
        draw.polygon(((660,920),(615,885),(615,955)), fill=(245,190,105,255))
        return "retail_customer_flow"

    if words.intersection({"brain", "psychology", "memory", "neuron", "neurons"}):
        # Recognizable brain silhouette with separated hemispheres and folds.
        lobes = ((cx-165,575,cx-20,735),(cx-95,500,cx+70,680),
                 (cx+5,555,cx+170,730),(cx-135,690,cx+35,815),
                 (cx+35,680,cx+165,810))
        for bounds in lobes:
            draw.ellipse(bounds, fill=fill, outline=ink, width=8)
        draw.line((cx,545,cx,790), fill=glow, width=7)
        for x1,y1,x2,y2 in ((-105,620,-35,650),(45,620,110,660),
                            (-95,710,-30,735),(45,715,105,745)):
            draw.arc((cx+x1, y1, cx+x2, y2), 190, 345, fill=glow, width=6)
        return "brain"
    if words.intersection({"dna", "genome", "chromosome", "genetic"}):
        # Double helix with cross-rungs, drawn as a clear scientific subject.
        left, right = cx-105, cx+105
        points_a, points_b = [], []
        for step in range(17):
            y = 485 + step*23
            offset = int(78*math.sin(step*math.pi/4))
            points_a.append((cx+offset, y))
            points_b.append((cx-offset, y))
        draw.line(points_a, fill=glow, width=15)
        draw.line(points_b, fill=ink, width=15)
        for a, b in zip(points_a[::2], points_b[::2]):
            draw.line((a,b), fill=(228,239,250,190), width=5)
        return "dna"
    if words.intersection({"atom", "atomic", "electron", "electrons"}):
        # Atomic nucleus and intersecting electron orbits.
        draw.ellipse((cx-68,625,cx+68,761), fill=(245,190,105,245), outline=ink, width=7)
        # Two clean intersecting ellipses suggest orbital paths without private renderer APIs.
        draw.ellipse((cx-245,620,cx+245,765), outline=glow, width=7)
        draw.ellipse((cx-110,480,cx+110,905), outline=ink, width=7)
        draw.ellipse((cx-15,580,cx+15,610), fill=glow)
        return "atom"
    if words.intersection({"globe", "earth", "continent", "continents", "geography", "world"}):
        # Globe with latitude and longitude arcs.
        bounds = (cx-210,500,cx+210,920)
        draw.ellipse(bounds, fill=fill, outline=ink, width=10)
        draw.arc((cx-115,500,cx+115,920), 75,285, fill=glow, width=7)
        draw.arc((cx-115,500,cx+115,920), 255,105, fill=glow, width=7)
        draw.arc((cx-205,605,cx+205,815), 0,180, fill=ink, width=6)
        draw.arc((cx-205,605,cx+205,815), 180,360, fill=ink, width=6)
        draw.line((cx-205,710,cx+205,710), fill=glow, width=5)
        return "globe"
    if words.intersection({"india", "indian", "bharat"}):
        # Stylized Indian-subcontinent silhouette; intentionally not a boundary map.
        points = ((cx-100,475),(cx-15,520),(cx+75,585),(cx+115,675),
                  (cx+65,745),(cx+35,845),(cx-20,955),(cx-75,850),
                  (cx-115,735),(cx-155,650),(cx-130,555))
        draw.polygon(points, fill=fill, outline=ink)
        draw.line((cx-100,475,cx-15,520,cx+75,585), fill=glow, width=7)
        draw.ellipse((cx-18,660,cx+18,696), fill=(245,190,105,255), outline=ink, width=4)
        return "india_subcontinent"
    if words.intersection({"iceberg", "glacier", "glacial", "ice", "iceberg"}):
        # Iceberg above and below a visible waterline.
        draw.rectangle((140,735,940,765), fill=(55,151,184,210))
        draw.polygon(((cx-250,735),(cx-155,610),(cx-75,675),(cx+15,470),
                      (cx+100,650),(cx+185,575),(cx+265,735)),
                     fill=(180,224,242,235), outline=ink)
        draw.polygon(((cx-170,765),(cx-85,950),(cx+5,835),(cx+110,1000),
                      (cx+205,765)), fill=(67,144,177,210), outline=glow)
        return "iceberg"
    if words.intersection({"current", "currents", "gyre", "circulation", "oceanic"}):
        # Flowing ocean-current paths with directional arrowheads.
        for row in (570,700,830):
            points=[]
            for step in range(9):
                x=180+step*90
                y=row+int(35*math.sin(step*math.pi/2))
                points.append((x,y))
            draw.line(points, fill=glow, width=13)
            tip=points[-1]
            draw.polygon(((tip[0],tip[1]),(tip[0]-45,tip[1]-28),(tip[0]-45,tip[1]+28)), fill=ink)
        return "ocean_current"
    if words.intersection({"ocean", "oceanic", "sea", "waves", "wave", "underwater", "marine"}):
        for row, width in ((600,8),(690,10),(790,8),(890,7)):
            points = []
            for step in range(13):
                x = 150 + step*65
                y = row + int(20*math.sin(step*math.pi/2))
                points.append((x,y))
            draw.line(points, fill=glow if row in (600,790) else ink, width=width)
        draw.ellipse((cx-90,470,cx+90,650), outline=glow, width=8)
        return "ocean"
    if words.intersection({"volcano", "volcanic", "eruption", "lava"}):
        draw.polygon(((170,900),(390,625),(500,700),(cx,480),
                      (700,700),(810,620),(940,900)), fill=fill, outline=ink)
        draw.line((cx-70,600,cx,520,cx+75,610), fill=(245,151,86,255), width=24)
        for x,y,r in ((cx-130,510,12),(cx+115,470,16),(cx+30,420,10)):
            draw.ellipse((x-r,y-r,x+r,y+r), fill=(245,190,105,240))
        return "volcano"
    if words.intersection({"vault", "bank", "abandoned", "banker"}):
        # Heavy circular vault door, locking wheel and deep stone doorway.
        draw.rounded_rectangle((cx-285,500,cx+285,1010), radius=42,
                               fill=(10,27,43,255), outline=ink, width=15)
        draw.ellipse((cx-220,565,cx+220,1005), fill=(25,53,72,255),
                     outline=glow, width=15)
        draw.ellipse((cx-145,640,cx+145,930), outline=ink, width=13)
        draw.ellipse((cx-38,755,cx+38,831), fill=(197,158,86,255), outline=ink, width=8)
        for angle in range(0,360,45):
            rad=math.radians(angle)
            x1=cx+105*math.cos(rad); y1=785+105*math.sin(rad)
            x2=cx+205*math.cos(rad); y2=785+205*math.sin(rad)
            draw.line((x1,y1,x2,y2), fill=glow, width=13)
        return "bank_vault"
    if words.intersection({"letter", "document", "envelope", "founder", "faded"}):
        # Aged folded letter with visible ink lines and a wax seal.
        draw.polygon(((cx-255,560),(cx+210,520),(cx+255,990),(cx-215,1030)),
                     fill=(211,190,145,255), outline=ink)
        for row in range(5):
            y=650+row*58
            draw.line((cx-155,y,cx+145-(row%2)*45,y-8),
                      fill=(76,61,43,210), width=9)
        draw.ellipse((cx+80,850,cx+180,950), fill=(125,40,48,255), outline=ink, width=7)
        return "aged_letter"
    if words.intersection({"safe", "sealed", "compartment", "hidden", "key", "unlock"}):
        # Steel safe with a visible keyhole and a partly opened door.
        draw.rounded_rectangle((cx-250,520,cx+250,1010), radius=28,
                               fill=(32,55,70,255), outline=ink, width=14)
        draw.rounded_rectangle((cx-205,565,cx+205,965), radius=20,
                               outline=glow, width=9)
        draw.ellipse((cx-55,700,cx+55,810), outline=(245,190,105,255), width=14)
        draw.rounded_rectangle((cx-17,795,cx+17,880), radius=12,
                               fill=(245,190,105,255))
        draw.ellipse((cx+135,730,cx+175,770), fill=ink, outline=glow, width=5)
        return "sealed_safe"
    if words.intersection({"mayor", "town", "locals", "historians", "descendants"}):
        # Town-hall silhouette and a human figure framed as the central suspect.
        draw.polygon(((cx-285,690),(cx,500),(cx+285,690)), fill=fill, outline=ink)
        draw.rectangle((cx-245,690,cx+245,965), fill=fill, outline=ink, width=9)
        for x in (cx-165,cx-55,cx+55,cx+165):
            draw.rectangle((x-24,735,x+24,950), fill=(120,183,195,220), outline=ink, width=5)
        draw.ellipse((cx-48,555,cx+48,650), fill=(196,151,119,255), outline=ink, width=6)
        draw.polygon(((cx-105,710),(cx-75,645),(cx+75,645),(cx+105,710)),
                     fill=(115,135,160,255), outline=ink)
        return "town_hall_suspect"
    if words.intersection({"rupee", "rupees", "money", "currency", "cash", "finance", "financial"}):
        draw.ellipse((cx-205,520,cx+205,930), fill=(32,92,78,245), outline=ink, width=10)
        draw.ellipse((cx-175,550,cx+175,900), outline=glow, width=6)
        draw.text((cx,735), "₹", font=_font(210), fill=(248,225,166,255), anchor="mm",
                  stroke_width=3, stroke_fill=(7,35,45,255))
        return "rupee"
    if words.intersection({"coin", "coins", "savings", "profit", "profits", "investment", "investing"}):
        for x,y,r in ((cx-125,700,115),(cx+80,620,105),(cx+115,820,95)):
            draw.ellipse((x-r,y-r,x+r,y+r), fill=(191,139,59,245), outline=ink, width=8)
            draw.ellipse((x-r+18,y-r+18,x+r-18,y+r-18), outline=(255,224,145,255), width=6)
        return "coins"
    if words.intersection({"chart", "graph", "growth", "revenue", "business", "economy", "market", "sales"}):
        draw.line((250,900,250,520), fill=ink, width=12)
        draw.line((250,900,850,900), fill=ink, width=12)
        bars = ((340,760,445,900),(490,650,595,900),(640,540,745,900))
        for bounds in bars:
            draw.rounded_rectangle(bounds, radius=16, fill=glow, outline=ink, width=6)
        draw.line((310,700,470,620,590,660,790,480), fill=(245,190,105,255), width=13)
        draw.polygon(((790,480),(735,490),(780,535)), fill=(245,190,105,255))
        return "business_chart"
    if words.intersection({"microscope", "microscopic", "bacteria", "bacterium", "laboratory", "lab"}):
        draw.ellipse((cx-95,480,cx+45,620), fill=fill, outline=ink, width=8)
        draw.line((cx-25,590,cx+115,745), fill=glow, width=35)
        draw.line((cx+115,745,cx+35,830), fill=ink, width=25)
        draw.arc((cx-90,700,cx+210,960), 180,350, fill=glow, width=15)
        draw.line((cx-150,900,cx+180,900), fill=ink, width=12)
        return "microscope"
    if words.intersection({"magnify", "magnifying", "investigate", "investigation", "clue", "evidence", "mystery"}):
        draw.ellipse((cx-180,470,cx+160,810), fill=(18,52,78,170), outline=ink, width=18)
        draw.ellipse((cx-130,520,cx+110,760), outline=glow, width=9)
        draw.line((cx+100,765,cx+280,950), fill=ink, width=48)
        draw.line((cx+100,765,cx+280,950), fill=glow, width=12)
        return "magnifying_glass"
    if words.intersection({"eye", "eyes", "vision", "seeing", "attention", "focus"}):
        draw.ellipse((cx-245,590,cx+245,825), fill=fill, outline=ink, width=9)
        draw.arc((cx-245,570,cx+245,845), 190,350, fill=glow, width=12)
        draw.ellipse((cx-85,630,cx+85,800), fill=glow, outline=ink, width=8)
        draw.ellipse((cx-35,665,cx+35,735), fill=(7,20,36,255))
        return "eye"
    if words.intersection({"satellite", "satellites", "orbiter"}):
        # A compact satellite with a central bus, solar arrays and a dish antenna.
        draw.rounded_rectangle((cx-78,625,cx+78,785), radius=20, fill=fill, outline=ink, width=9)
        draw.rectangle((cx-340,650,cx-105,760), fill=(40,105,139,230), outline=ink, width=8)
        draw.rectangle((cx+105,650,cx+340,760), fill=(40,105,139,230), outline=ink, width=8)
        for x in range(cx-315,cx-115,42):
            draw.line((x,655,x,755), fill=glow, width=4)
        for x in range(cx+125,cx+325,42):
            draw.line((x,655,x,755), fill=glow, width=4)
        draw.line((cx,625,cx+75,520), fill=glow, width=10)
        draw.arc((cx+20,450,cx+185,615), 205,335, fill=ink, width=8)
        return "satellite"
    if words.intersection({"arctic", "antarctic", "polar", "northpole", "southpole"}):
        # Globe with a distinct polar cap to anchor the geographic setting.
        draw.ellipse((cx-210,510,cx+210,930), fill=fill, outline=ink, width=10)
        draw.arc((cx-120,510,cx+120,930), 70,290, fill=glow, width=7)
        draw.arc((cx-120,510,cx+120,930), 250,110, fill=glow, width=7)
        draw.pieslice((cx-210,510,cx+210,930), 205,335, fill=(190,231,246,245), outline=ink, width=5)
        return "polar_globe"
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
    if words.intersection({"transmitter", "signal", "radio", "antenna", "warning", "pulse", "receiver", "tower"}):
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


def create_scene_plate(phrase: str, output: str | Path, index: int = 0,
                       asset_namespace: str = "") -> Path:
    """Create a full-bleed abstract cinematic plate with layered visual depth."""
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    image = _gradient((WIDTH, HEIGHT), _palette(phrase, index, asset_namespace)).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    digest = hashlib.sha256(f"scene:{asset_namespace}:{index}:{phrase}".encode("utf-8")).digest()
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
    """Shadowed text on a 70%-transparent background plate (alpha 77/255)."""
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
    while len(lines) > 2 and font_size > 36:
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
    widths = [draw.textbbox((0, 0), line, font=font)[2] for line in lines]
    plate_w = max(widths) + 72
    draw.rounded_rectangle(
        ((WIDTH - plate_w) // 2, y - 26, (WIDTH + plate_w) // 2,
         y + block_height + 18), radius=30, fill=CAPTION_BG_RGBA)
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        x = (WIDTH - (box[2] - box[0])) // 2
        draw.text((x+3, y+5), line, font=font, fill=(0, 0, 0, 185),
                  stroke_width=5, stroke_fill=(0, 0, 0, 150))
        draw.text((x, y), line, font=font, fill=(250, 252, 255, 255),
                  stroke_width=CAPTION_STROKE_WIDTH,
                  stroke_fill=CAPTION_STROKE_RGBA)
        y += line_height
    overlay.save(target, "PNG", optimize=True)
    return target


def camera_motion_filter(duration: float, fps: int = 30, reverse: bool = False) -> str:
    """Return a static portrait framing filter without zoom or camera drift."""
    return (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},setsar=1"
    )
