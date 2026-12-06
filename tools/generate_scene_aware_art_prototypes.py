"""Generate deterministic, scene-aware ASTRA environment plates for human review.

These are original procedural illustrations, not photographs or cinematic footage.
Every output is explicitly pending review and cannot enter production selection.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SCENES = {
    "forest": ((12, 31, 31), (89, 117, 72), (10, 43, 38)),
    "castle": ((20, 25, 48), (137, 113, 103), (34, 39, 62)),
    "cave": ((8, 15, 27), (68, 86, 98), (19, 29, 43)),
    "city": ((18, 29, 55), (77, 108, 147), (20, 38, 66)),
    "desert": ((75, 44, 29), (221, 155, 91), (104, 60, 37)),
    "garden": ((22, 49, 42), (119, 157, 95), (33, 75, 57)),
    "harbor": ((11, 34, 55), (87, 136, 161), (14, 58, 77)),
    "island": ((8, 48, 66), (95, 171, 170), (18, 83, 91)),
    "laboratory": ((15, 35, 48), (86, 157, 171), (20, 53, 70)),
    "library": ((31, 25, 37), (145, 108, 75), (58, 41, 44)),
    "lighthouse": ((12, 33, 48), (102, 148, 170), (21, 49, 66)),
    "mountain": ((15, 31, 49), (111, 143, 163), (31, 52, 69)),
    "museum": ((32, 31, 43), (151, 130, 100), (58, 49, 57)),
    "observatory": ((7, 17, 43), (68, 90, 143), (19, 31, 68)),
    "railway": ((22, 30, 42), (118, 120, 119), (43, 46, 52)),
    "snowfield": ((30, 49, 70), (164, 190, 202), (54, 81, 100)),
    "space": ((4, 8, 27), (63, 68, 123), (15, 20, 56)),
    "underwater": ((3, 28, 51), (25, 116, 143), (5, 57, 81)),
    "village": ((38, 42, 49), (179, 131, 83), (70, 63, 59)),
    "workshop": ((34, 31, 29), (151, 105, 65), (66, 47, 36)),
}


def blend(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def gradient(size, top, bottom):
    w, h = size
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(h):
        c = blend(top, bottom, y / max(1, h - 1))
        for x in range(w):
            px[x, y] = c
    return im


def polygon(draw, pts, fill):
    draw.polygon(pts, fill=fill)


def glow_layer(size, center, radius, color, opacity=110):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = center
    for r in range(radius, 0, -12):
        alpha = int(opacity * (1 - r / radius) ** 1.7)
        d.ellipse((x-r, y-r, x+r, y+r), fill=(*color, alpha))
    return layer.filter(ImageFilter.GaussianBlur(18))


def draw_scene(scene, size, seed):
    rng = random.Random(f"{scene}:{seed}")
    w, h = size
    top, middle, dark = SCENES[scene]
    im = gradient(size, top, blend(middle, top, .38))
    d = ImageDraw.Draw(im, "RGBA")
    horizon = int(h * rng.uniform(.52, .68))
    sun = (int(w * rng.uniform(.25, .75)), int(h * rng.uniform(.2, .48)))
    im = Image.alpha_composite(im.convert("RGBA"), glow_layer(size, sun, int(min(w,h)*.2), middle))
    d = ImageDraw.Draw(im, "RGBA")
    d.ellipse((sun[0]-w*.055, sun[1]-w*.055, sun[0]+w*.055, sun[1]+w*.055),
              fill=(*blend(middle, (255, 224, 170), .45), 210))

    # Atmospheric depth: three independently varied silhouette layers.
    for layer, factor in enumerate((.78, .9, 1.0)):
        base = int(horizon + layer * h * .075)
        color = (*blend(dark, middle, .25 + layer*.17), 235)
        points = [(0, h)]
        x = 0
        while x <= w:
            peak = rng.randint(int(h*.035), int(h*.14))
            points.append((x, base - peak))
            x += rng.randint(max(18, w//14), max(25, w//8))
        points.extend([(w, h)])
        polygon(d, points, color)

    # Scene-specific foreground geometry and unmistakable environmental cues.
    accent = (*blend(middle, (235, 203, 151), .45), 235)
    if scene in {"forest", "garden"}:
        for x in range(-20, w+30, max(45, w//8)):
            trunk = rng.randint(int(w*.018), int(w*.035))
            y = rng.randint(int(h*.35), int(h*.62))
            d.rectangle((x, y, x+trunk, h), fill=(*dark, 245))
            for k in range(4):
                yy = y - k*int(h*.07)
                rx = rng.randint(int(w*.055), int(w*.11))
                polygon(d, [(x+trunk//2, yy-int(h*.13)), (x-rx, yy+int(h*.04)),
                            (x+trunk+rx, yy+int(h*.04))], (*blend(dark, middle, .18), 235))
    elif scene in {"mountain", "snowfield"}:
        for i in range(4):
            x = int(w*(i-.5)/3)
            peak = int(h*rng.uniform(.25,.48))
            polygon(d, [(x-int(w*.24), h), (x, peak), (x+int(w*.25), h)],
                    (*blend(dark, middle, .2+i*.12), 245))
            polygon(d, [(x, peak), (x-int(w*.055), peak+int(h*.09)),
                        (x, peak+int(h*.07)), (x+int(w*.06), peak+int(h*.1))],
                    (220, 229, 231, 220) if scene=="snowfield" else (165,178,184,170))
    elif scene in {"city", "village", "museum", "library", "castle"}:
        count = 7 if scene in {"city","village"} else 4
        for i in range(count):
            bw = rng.randint(int(w*.07), int(w*.18))
            x = int(i*w/count) + rng.randint(-8,8)
            bh = rng.randint(int(h*.18), int(h*.48))
            y = h-bh
            d.rectangle((x,y,x+bw,h), fill=(*dark,245))
            if scene=="castle":
                d.rectangle((x+bw*.35,y-int(h*.12),x+bw*.65,y),fill=(*dark,245))
                polygon(d,[(x+bw*.25,y-int(h*.12)),(x+bw*.5,y-int(h*.22)),(x+bw*.75,y-int(h*.12))],(*dark,245))
            for wx in range(x+8, x+bw-4, max(10,int(w*.025))):
                for wy in range(y+12,h-12,max(18,int(h*.045))):
                    d.rectangle((wx,wy,wx+4,wy+7),fill=(*accent[:3],rng.randint(90,210)))
    elif scene in {"harbor","island","lighthouse"}:
        water = int(h*.69)
        d.rectangle((0,water,w,h), fill=(9,43,62,230))
        for _ in range(60):
            x=rng.randrange(w); y=rng.randrange(water,h)
            d.line((x,y,x+rng.randint(8,70),y),fill=(*accent[:3],rng.randint(35,125)),width=2)
        if scene=="lighthouse":
            x=int(w*.68); y=int(h*.34)
            d.rectangle((x-int(w*.025),y,x+int(w*.025),water),fill=(214,207,183,245))
            d.rectangle((x-int(w*.04),y-int(h*.025),x+int(w*.04),y),fill=(*dark,255))
            d.polygon([(x-int(w*.055),y-int(h*.025)),(x,y-int(h*.085)),(x+int(w*.055),y-int(h*.025))],fill=accent)
        else:
            polygon(d,[(0,water),(int(w*.25),water-int(h*.18)),(int(w*.55),water-int(h*.06)),(w,water),(w,h),(0,h)],(*dark,255))
    elif scene in {"underwater"}:
        for _ in range(35):
            x=rng.randrange(w); y=rng.randrange(h)
            r=rng.randint(2,10)
            d.ellipse((x-r,y-r,x+r,y+r),outline=(160,220,230,100),width=2)
        for x in range(0,w,max(40,w//12)):
            height=rng.randint(int(h*.08),int(h*.24))
            d.arc((x-30,h-height,x+50,h+height),180,330,fill=(48,150,139,190),width=8)
    elif scene in {"space","observatory"}:
        for _ in range(180):
            x=rng.randrange(w); y=rng.randrange(int(h*.8))
            r=rng.choice((1,1,2,3))
            d.ellipse((x-r,y-r,x+r,y+r),fill=(225,232,255,rng.randint(80,230)))
        if scene=="observatory":
            cx=int(w*.55); cy=int(h*.72); r=int(w*.22)
            d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=(177,192,219,240),width=max(5,w//80))
            d.line((cx,cy,cx+int(w*.24),cy-int(h*.22)),fill=(177,192,219,240),width=max(5,w//70))
    elif scene in {"laboratory","workshop","railway"}:
        for i in range(5):
            x=int(w*(.1+i*.2))
            d.line((x,int(h*.28),x,h),fill=(*accent[:3],130),width=max(3,w//180))
        if scene=="railway":
            polygon(d,[(int(w*.35),h),(int(w*.46),horizon),(int(w*.54),horizon),(int(w*.67),h)],(22,24,29,255))
            for i in range(10):
                y=int(horizon+(h-horizon)*i*i/100)
                d.line((int(w*.35-(y-horizon)*.1),y,int(w*.67+(y-horizon)*.1),y),fill=(180,155,115,200),width=3)
    elif scene=="desert":
        for i in range(4):
            y=int(h*(.62+i*.09))
            d.arc((-w*.2,y-int(h*.15),w*1.2,y+int(h*.25)),180,350,fill=(*accent[:3],150),width=5)
    elif scene=="cave":
        d.ellipse((-w*.25,-h*.2,w*1.25,h*.82),outline=(*accent[:3],90),width=max(12,w//18))
        for x in range(0,w,max(35,w//12)):
            polygon(d,[(x,0),(x+rng.randint(10,35),0),(x+rng.randint(5,25),rng.randint(int(h*.12),int(h*.28)))],(*dark,245))
    # Restrained grain-like specks provide texture without external assets.
    for _ in range(1200):
        x=rng.randrange(w); y=rng.randrange(h)
        d.point((x,y),fill=(255,255,255,rng.randint(3,18)))
    return im.convert("RGB")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--width",type=int,default=720)
    parser.add_argument("--height",type=int,default=1280)
    parser.add_argument("--variants",type=int,default=1)
    args=parser.parse_args()
    if min(args.width,args.height,args.variants)<1 or args.variants>20:
        raise SystemExit("dimensions and variants must be positive; variants <= 20")
    args.output.mkdir(parents=True,exist_ok=True)
    assets=[]
    art_dir = args.output / "art"
    art_dir.mkdir(parents=True, exist_ok=True)
    for scene in sorted(SCENES):
        for index in range(args.variants):
            asset_id=f"prototype-{scene}-{index+1:02d}"
            path=art_dir/f"{asset_id}.png"
            image=draw_scene(scene,(args.width,args.height),index)
            image.save(path,optimize=True)
            assets.append({
                "id":asset_id,"path":f"art/{path.name}","kind":"background",
                "license":"original",
                "source":"ASTRA original procedural scene prototype generated by tools/generate_scene_aware_art_prototypes.py",
                "artist":"ASTRA original procedural artwork generator",
                "tags":[scene,"background","prototype"],
                "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                "status":"pending_review","semantic_quality":"not_verified",
                "approved_for_publication":False,
            })
    manifest = json.dumps({"schema_version":1,"assets":assets,
                           "note":"Original procedural prototypes; human review required."},
                          indent=2)
    (args.output/"manifest.json").write_text(manifest, encoding="utf-8")
    (art_dir/"manifest.json").write_text(manifest, encoding="utf-8")
    print(json.dumps({"assets":len(assets),"scenes":len(SCENES),
                      "approved_for_publication":False},sort_keys=True))


if __name__=="__main__":
    main()
