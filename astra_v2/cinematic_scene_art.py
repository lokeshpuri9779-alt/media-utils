"""Scene-specific, review-only cinematic background prototype.

Creates six original layered environments with different silhouettes, perspective,
foreground objects, and lighting. It does not approve assets or touch production.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = (720, 1280)
SCENES = ("forest", "observatory", "harbor", "desert", "library", "underwater")


def _gradient(size, top, bottom):
    w, h = size
    im = Image.new("RGB", size)
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(round(top[i] * (1-t) + bottom[i] * t) for i in range(3))
        d.line((0, y, w, y), fill=c)
    return im


def _poly(draw, points, fill):
    draw.polygon(points, fill=fill)


def render(scene: str, size=SIZE) -> Image.Image:
    if scene not in SCENES:
        raise ValueError("unknown_scene")
    w, h = size
    if w < 360 or h < 640:
        raise ValueError("resolution_too_small")
    seed = int(hashlib.sha256(scene.encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    palettes = {
        "forest": ((9, 27, 42), (91, 125, 104)),
        "observatory": ((10, 17, 46), (102, 87, 132)),
        "harbor": ((16, 34, 59), (224, 139, 100)),
        "desert": ((36, 33, 67), (225, 137, 92)),
        "library": ((17, 24, 39), (145, 94, 66)),
        "underwater": ((3, 22, 49), (16, 112, 132)),
    }
    im = _gradient(size, *palettes[scene])
    d = ImageDraw.Draw(im, "RGBA")
    # Atmospheric light source and distant haze are scene-positioned.
    light = {
        "forest": (int(w*.52), int(h*.34), int(w*.20)),
        "observatory": (int(w*.72), int(h*.24), int(w*.12)),
        "harbor": (int(w*.78), int(h*.34), int(w*.13)),
        "desert": (int(w*.68), int(h*.31), int(w*.14)),
        "library": (int(w*.50), int(h*.36), int(w*.09)),
        "underwater": (int(w*.50), int(h*.08), int(w*.22)),
    }[scene]
    lx, ly, lr = light
    for radius, alpha in ((lr, 14), (int(lr*.72), 20), (int(lr*.42), 34)):
        d.ellipse((lx-radius, ly-radius, lx+radius, ly+radius),
                  fill=(255, 220, 174, alpha))

    if scene == "forest":
        # A receding path and tree trunks create a clear vanishing point.
        horizon = int(h*.49)
        d.rectangle((0, horizon, w, h), fill=(24, 49, 51, 255))
        _poly(d, [(int(w*.43), horizon), (int(w*.57), horizon),
                  (w, h), (0, h)], (105, 91, 67, 255))
        _poly(d, [(int(w*.48), horizon), (int(w*.52), horizon),
                  (int(w*.68), h), (int(w*.32), h)], (156, 129, 88, 255))
        for side in (0, 1):
            for i in range(9):
                x = int((.02 + i*.105) * w) if side == 0 else int((.98-i*.105)*w)
                scale = .38 + i*.075
                base = int(h*(.53 + i*.052))
                trunk = max(9, int(w*.025*scale))
                d.rectangle((x-trunk//2, base-int(h*.35*scale), x+trunk//2, base),
                            fill=(20, 31, 35, 255))
                crown = int(w*.12*scale)
                for j in range(3):
                    yy = base-int(h*(.30+j*.075)*scale)
                    _poly(d, [(x, yy-int(crown*.9)), (x-crown, yy+crown),
                              (x+crown, yy+crown)], (19+j*5, 54+j*7, 52+j*4, 255))
        for _ in range(100):
            x, y = rng.randrange(w), rng.randrange(int(h*.15), int(h*.78))
            r = rng.randrange(2, 7)
            d.ellipse((x-r, y-r, x+r, y+r), fill=(218, 205, 145, rng.randrange(25, 85)))
    elif scene == "observatory":
        # Dome, telescope silhouette, star field and mountain horizon.
        for _ in range(180):
            x, y = rng.randrange(w), rng.randrange(int(h*.58))
            r = rng.choice((1, 1, 2, 3))
            d.ellipse((x-r, y-r, x+r, y+r), fill=(231, 229, 222, rng.randrange(100, 230)))
        horizon = int(h*.76)
        _poly(d, [(0,horizon),(int(w*.2),int(h*.62)),(int(w*.39),int(h*.75)),
                  (int(w*.66),int(h*.59)),(w,horizon),(w,h),(0,h)],
              (22, 32, 57, 255))
        cx, cy, radius = int(w*.51), int(h*.72), int(w*.30)
        d.pieslice((cx-radius,cy-radius,cx+radius,cy+radius),180,360,
                   fill=(35, 42, 58, 255), outline=(179, 153, 119, 255), width=max(3,w//180))
        d.rectangle((cx-radius,cy,cx+radius,cy+int(h*.08)), fill=(35,42,58,255))
        # Telescope tube angled toward a bright planet.
        d.line((int(w*.47),int(h*.74),int(w*.67),int(h*.43)),
               fill=(186, 177, 155, 255), width=max(12,w//38))
        d.ellipse((int(w*.63),int(h*.39),int(w*.71),int(h*.47)),
                  fill=(198, 185, 154, 255))
        d.rectangle((int(w*.43),int(h*.72),int(w*.49),int(h*.86)), fill=(20,27,40,255))
    elif scene == "harbor":
        horizon = int(h*.57)
        d.rectangle((0,horizon,w,h), fill=(25, 65, 87, 255))
        # Long sunset reflection.
        for i in range(28):
            yy = horizon + i*int(h*.014)
            span = int(w*(.04 + i*.009))
            d.line((w//2-span, yy, w//2+span, yy),
                   fill=(247, 179, 125, max(30, 155-i*4)), width=max(2,w//180))
        # Wharf, warehouses and cranes with distinct industrial geometry.
        d.rectangle((0,int(h*.62),int(w*.30),int(h*.78)), fill=(33,43,52,255))
        d.polygon([(0,int(h*.62)),(int(w*.15),int(h*.54)),(int(w*.30),int(h*.62))],
                  fill=(52,53,55,255))
        for x in (int(w*.12),int(w*.79),int(w*.91)):
            d.line((x,int(h*.18),x,int(h*.60)), fill=(35,42,50,255), width=max(6,w//90))
            d.line((x,int(h*.23),min(w,x+int(w*.16)),int(h*.23)),
                   fill=(35,42,50,255), width=max(5,w//110))
            d.line((min(w,x+int(w*.14)),int(h*.23),min(w,x+int(w*.14)),int(h*.44)),
                   fill=(35,42,50,255), width=max(3,w//180))
        # Boat hull and mast.
        _poly(d, [(int(w*.42),int(h*.72)),(int(w*.73),int(h*.72)),
                  (int(w*.68),int(h*.79)),(int(w*.49),int(h*.79))],
              (16,27,37,255))
        d.line((int(w*.57),int(h*.39),int(w*.57),int(h*.72)),
               fill=(27,35,43,255), width=max(5,w//120))
        d.polygon([(int(w*.56),int(h*.41)),(int(w*.44),int(h*.65)),
                   (int(w*.56),int(h*.65))], fill=(207,197,174,220))
    elif scene == "desert":
        # Layered dunes with a winding track and distant mesas.
        _poly(d, [(0,int(h*.63)),(int(w*.18),int(h*.47)),(int(w*.38),int(h*.61)),
                  (int(w*.62),int(h*.43)),(w,int(h*.61)),(w,h),(0,h)],
              (122, 75, 69, 255))
        _poly(d, [(0,int(h*.75)),(int(w*.30),int(h*.60)),(int(w*.55),int(h*.71)),
                  (int(w*.80),int(h*.55)),(w,int(h*.69)),(w,h),(0,h)],
              (173, 103, 76, 255))
        _poly(d, [(int(w*.43),h),(int(w*.55),h),(int(w*.53),int(h*.71)),
                  (int(w*.49),int(h*.65))], (222, 170, 113, 255))
        # Tall rock stacks.
        for x, scale in ((.15,.75),(.82,1.0)):
            xx=int(w*x); base=int(h*.64)
            d.rectangle((xx-int(w*.045*scale),base-int(h*.19*scale),
                         xx+int(w*.045*scale),base), fill=(78,56,62,255))
            d.ellipse((xx-int(w*.07*scale),base-int(h*.23*scale),
                       xx+int(w*.07*scale),base-int(h*.14*scale)),
                      fill=(100,66,66,255))
        for _ in range(45):
            x=rng.randrange(w); y=rng.randrange(int(h*.2),int(h*.58))
            r=rng.choice((1,2))
            d.ellipse((x-r,y-r,x+r,y+r),fill=(255,222,177,150))
    elif scene == "library":
        # Strong one-point perspective: shelves converge on a lit reading desk.
        van=(int(w*.50),int(h*.43))
        d.rectangle((0,int(h*.34),w,h), fill=(39,28,28,255))
        d.polygon([(0,int(h*.30)),van,(van[0],h),(0,h)], fill=(63,38,31,255))
        d.polygon([(w,int(h*.30)),van,(van[0],h),(w,h)], fill=(47,31,29,255))
        for side in (0,1):
            for row in range(5):
                yy=int(h*(.39+row*.105))
                x0=0 if side==0 else int(w*.56)
                x1=int(w*.44) if side==0 else w
                d.line((x0,yy,x1,yy-int(h*.08)),fill=(157,111,69,255),width=max(7,w//90))
                count=12
                for j in range(count):
                    t=j/(count-1)
                    xx=int(x0+(x1-x0)*t)
                    top=int(yy-int(h*.08)*t-rng.randrange(int(h*.035),int(h*.09)))
                    color=rng.choice(((121,57,43,255),(47,83,77,255),(172,126,69,255),
                                      (68,73,103,255),(134,87,61,255)))
                    d.rectangle((xx,top,xx+max(5,w//65),yy-3),fill=color)
        # Pool of warm light and a central table.
        d.ellipse((int(w*.35),int(h*.42),int(w*.65),int(h*.74)),
                  fill=(255,190,105,28))
        d.polygon([(int(w*.35),int(h*.70)),(int(w*.65),int(h*.70)),
                   (int(w*.79),int(h*.82)),(int(w*.21),int(h*.82))],
                  fill=(96,58,39,255))
        d.rectangle((int(w*.29),int(h*.81),int(w*.34),int(h*.93)),fill=(39,28,25,255))
        d.rectangle((int(w*.66),int(h*.81),int(w*.71),int(h*.93)),fill=(39,28,25,255))
        d.ellipse((int(w*.47),int(h*.57),int(w*.53),int(h*.63)),
                  fill=(255,221,150,230))
    elif scene == "underwater":
        # Surface caustics, shafts of light, fish and a coral-covered seabed.
        d.rectangle((0,int(h*.08),w,int(h*.12)),fill=(100,205,205,110))
        for i in range(7):
            x=int(w*(.12+i*.13))
            d.polygon([(x,0),(x+int(w*.05),0),(x+int(w*.22),int(h*.72)),
                       (x+int(w*.15),int(h*.72))], fill=(125,221,214,18))
        for _ in range(16):
            x=rng.randrange(w); y=rng.randrange(int(h*.15),int(h*.78)); r=rng.randrange(3,11)
            d.ellipse((x-r,y-r,x+r,y+r),outline=(180,235,230,95),width=2)
        # Distant rock shelves and foreground coral branches.
        _poly(d,[(0,int(h*.78)),(int(w*.22),int(h*.69)),(int(w*.43),int(h*.80)),
                 (int(w*.72),int(h*.68)),(w,int(h*.76)),(w,h),(0,h)],
              (13,53,62,255))
        for x in (int(w*.12),int(w*.28),int(w*.76),int(w*.9)):
            base=int(h*.92)
            for branch in range(4):
                top=base-rng.randrange(int(h*.12),int(h*.26))
                end=x+rng.randrange(-int(w*.10),int(w*.10))
                d.line((x,base,end,top),fill=rng.choice(((224,112,96,255),
                    (215,157,95,255),(101,187,166,255))),width=max(6,w//75))
                d.ellipse((end-7,top-7,end+7,top+7),fill=(235,161,129,255))
        # A small ray silhouette gives the scene a recognizable subject.
        cx,cy=int(w*.53),int(h*.48)
        d.polygon([(cx-int(w*.12),cy),(cx-int(w*.04),cy-int(h*.045)),
                   (cx,cy-int(h*.02)),(cx+int(w*.04),cy-int(h*.045)),
                   (cx+int(w*.12),cy),(cx,cy+int(h*.045))],
                  fill=(10,43,58,220))
        d.line((cx,cy+int(h*.035),cx+int(w*.05),cy+int(h*.12)),
               fill=(10,43,58,220),width=max(3,w//180))

    # Subtle atmospheric bloom keeps silhouettes readable and preserves texture.
    return im.filter(ImageFilter.GaussianBlur(radius=0.35))


def generate(output: Path, size=SIZE) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    manifest_assets = []
    for scene in SCENES:
        image = render(scene, size)
        name = f"{scene}.png"
        path = output / name
        image.save(path, optimize=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest_assets.append({
            "id": f"cinematic-prototype-{scene}",
            "kind": "background",
            "category": "background",
            "path": name,
            "sha256": digest,
            "width": size[0],
            "height": size[1],
            "tags": [scene, "cinematic", "environment", "background"],
            "source": "astra_v2.cinematic_scene_art",
            "license": "original_procedural",
            "status": "pending_review",
            "semantic_quality": "not_human_verified",
            "approved_for_publication": False,
        })
    manifest = {
        "schema_version": 1,
        "purpose": "review_only_prototype",
        "approved_for_publication": False,
        "assets": manifest_assets,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    return manifest


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    manifest=generate(args.output)
    print(json.dumps({"assets":len(manifest["assets"]),"approved_for_publication":False}))


if __name__ == "__main__":
    main()
