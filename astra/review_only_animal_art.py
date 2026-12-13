"""Deterministic animal character concepts; output is review-only and never production approved."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw

SIZE = 512
SPECIES = ("fox", "owl", "otter", "rabbit", "squirrel")
PALETTE = {
    "fox": ((202,105,48,255),(247,224,183,255),(65,42,35,255)),
    "owl": ((132,91,62,255),(232,210,164,255),(42,35,31,255)),
    "otter": ((132,91,65,255),(226,203,167,255),(48,38,31,255)),
    "rabbit": ((190,157,139,255),(242,224,210,255),(65,49,45,255)),
    "squirrel": ((164,100,53,255),(231,194,137,255),(56,39,29,255)),
}

def _species(story):
    raw = " ".join(str(story.get(k) or "") for k in ("story_subject","story_cast","title","visual_bible"))
    tokens = set(re.findall(r"[a-z]+", raw.lower()))
    found = [s for s in SPECIES if s in tokens]
    return found[0] if len(found) == 1 else None

def _sprite(species):
    fur, light, dark = PALETTE[species]
    im = Image.new("RGBA",(SIZE,SIZE),(0,0,0,0))
    d = ImageDraw.Draw(im,"RGBA")
    if species == "fox":
        d.polygon([(176,185),(205,65),(270,155)],fill=fur); d.polygon([(290,155),(355,65),(363,195)],fill=fur)
        d.ellipse((155,135,365,355),fill=fur); d.polygon([(188,267),(255,335),(322,267),(255,390)],fill=light)
        d.polygon([(287,245),(385,280),(305,306)],fill=light)
    elif species == "owl":
        d.polygon([(170,180),(185,65),(250,145)],fill=fur); d.polygon([(262,145),(335,65),(350,185)],fill=fur)
        d.ellipse((135,130,377,405),fill=fur); d.ellipse((168,185,270,295),fill=light); d.ellipse((245,185,347,295),fill=light)
        d.ellipse((195,220,240,265),fill=dark); d.ellipse((275,220,320,265),fill=dark)
        d.polygon([(235,275),(275,275),(255,315)],fill=(226,164,55,255))
    elif species == "otter":
        d.ellipse((110,170,405,410),fill=fur); d.ellipse((150,105,360,320),fill=fur)
        d.ellipse((170,255,345,385),fill=light); d.ellipse((145,165,195,220),fill=fur); d.ellipse((315,165,365,220),fill=fur)
        d.ellipse((205,225,225,245),fill=dark); d.ellipse((285,225,305,245),fill=dark); d.ellipse((237,265,275,292),fill=dark)
    elif species == "rabbit":
        d.ellipse((155,185,360,390),fill=fur); d.ellipse((155,42,235,245),fill=fur); d.ellipse((275,42,355,245),fill=fur)
        d.ellipse((176,60,218,215),fill=light); d.ellipse((292,60,335,215),fill=light); d.ellipse((188,235,328,355),fill=light)
        d.ellipse((202,220,222,242),fill=dark); d.ellipse((292,220,312,242),fill=dark); d.ellipse((245,270,270,291),fill=dark)
    else:
        d.ellipse((95,160,250,385),fill=fur); d.ellipse((145,185,365,420),fill=fur); d.ellipse((165,100,345,300),fill=fur)
        d.polygon([(175,145),(190,65),(240,135)],fill=fur); d.polygon([(270,135),(320,65),(330,155)],fill=fur)
        d.ellipse((200,235,310,345),fill=light); d.ellipse((205,205,225,225),fill=dark); d.ellipse((285,205,305,225),fill=dark)
        d.ellipse((245,255,270,275),fill=dark)
    if species != "owl":
        y = 215 if species in ("fox","rabbit") else 205
        for x in (211,291):
            d.ellipse((x-10,y-10,x+10,y+10),fill=dark)
            d.ellipse((x-4,y-6,x+1,y-1),fill=(255,255,255,255))
    d.ellipse((170,365,250,425),fill=light); d.ellipse((260,365,340,425),fill=light)
    return im

def generate_review_only_sprites(stories, output_root, limit=32):
    """Generate transparent sprites and a review queue, without touching art/manifest.json."""
    root = Path(output_root).resolve()
    folder = root / "review_only" / "animal_sprites"
    folder.mkdir(parents=True,exist_ok=True)
    rows = []
    for story in list(stories)[:max(0,min(int(limit),128))]:
        if not isinstance(story,dict): continue
        species = _species(story)
        content_id = str(story.get("content_id") or "").strip()
        if not species or not content_id: continue
        key = hashlib.sha256((content_id+":"+species).encode()).hexdigest()[:20]
        rel = Path("review_only")/"animal_sprites"/(key+".png")
        path = root/rel
        _sprite(species).save(path,format="PNG",optimize=True)
        rows.append({"asset_id":"review-animal-"+key,"story_content_id":content_id,"species":species,
                     "path":rel.as_posix(),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                     "status":"review_only","continuity_status":"not_verified","production_eligible":False,
                     "review_required":["semantic_match","character_continuity","scene_fit"]})
    queue = folder/"review_queue.json"
    queue.write_text(json.dumps({"assets":rows},indent=2)+"\n",encoding="utf-8")
    return {"generated":len(rows),"review_queue":str(queue),"production_approved":0}
