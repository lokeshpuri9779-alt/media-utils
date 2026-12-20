"""CPU-safe foreground interaction props for existing ASTRA Pillow scenes.

Draw only when the action and narration explicitly support the prop.
Coordinates follow the existing 1080x1920 character focal area.
"""
import math
import re
from PIL import ImageDraw
from astra_v2.story_action_motion import offset


def prop_for_shot(shot):
    text = " ".join(str(shot.get(k) or "") for k in
                    ("visual_intent", "visual_prompt", "speech", "action")).lower()
    action = shot.get("story_action", "idle")
    if re.search(r"\b(?:orchard gate|gate|hinge|latch|twine|knot)\b", text):
        return "orchard_gate"
    if action in ("carry", "pick", "push", "pull") and re.search(
            r"\b(?:box|boxes|parcel|parcels|crate|crates|package|packages|cart|carts)\b", text):
        return "parcel"
    if action == "repair" and re.search(
            r"\b(?:tool|tools|hammer|wrench|repair|repairs|repaired|fix|fixes|fixed)\b", text):
        return "tool"
    return None


def draw_broken_bridge(image, shot):
    """Render the explicitly narrated missing-plank hazard behind story actors."""
    text = " ".join(str(shot.get(k) or "") for k in
                    ("visual_intent", "visual_prompt", "speech", "action")).lower()
    if not (re.search(r"\\briver\\b", text)
            and re.search(r"\\bbridge\\b", text)
            and re.search(r"\\bbroken plank\\b", text)):
        return False
    d = ImageDraw.Draw(image)
    wood, edge = (174, 125, 83), (97, 72, 62)
    for x0, x1 in ((90, 510), (700, 990)):
        d.rectangle((x0, 1140, x1, 1194), fill=wood, outline=edge, width=7)
        for x in range(x0 + 66, x1, 68):
            d.line((x, 1143, x, 1191), fill=edge, width=5)
    d.polygon(((489, 1142), (520, 1154), (503, 1175), (514, 1191),
               (488, 1191)), fill=(127, 91, 67))
    d.polygon(((717, 1142), (684, 1151), (701, 1173), (686, 1191),
               (720, 1191)), fill=(127, 91, 67))
    shard = ((588, 1137), (631, 1149), (686, 1260),
             (646, 1282), (611, 1215), (592, 1194))
    d.polygon(shard, fill=(194, 137, 83))
    d.line(shard + (shard[0],), fill=edge, width=7)
    d.line((611, 1170, 644, 1222), fill=(241, 178, 115), width=6)
    for x in (125, 930):
        d.rectangle((x, 1025, x + 19, 1140), fill=edge)
    d.line((135, 1055, 498, 1055), fill=(196, 157, 108), width=11)
    d.line((709, 1055, 940, 1055), fill=(196, 157, 108), width=11)
    return True


def draw_interaction_prop(image, shot, t):
    """Draw a prop near the moving character; return False when unsupported."""
    prop = prop_for_shot(shot)
    if prop is None:
        return False
    if not math.isfinite(t):
        raise ValueError("invalid interaction time")
    action = shot.get("story_action", "idle")
    text = " ".join(str(shot.get(k) or "") for k in
                    ("visual_intent", "visual_prompt", "speech", "action")).lower()
    dx, dy = offset(action, t)
    d = ImageDraw.Draw(image)
    if prop == "parcel":
        # Held parcels follow body motion; pushed/pulled parcels remain at ground.
        if action in ("push", "pull"):
            x, y = 745 + dx, 1050
        elif action == "pick":
            progress = max(0.0, min(1.0, t / 1.0))
            progress = progress * progress * (3.0 - 2.0 * progress)
            x, y = 665 + dx, round(1060 - 200 * progress)
        else:
            x, y = 665 + dx, 860 + dy
        state = shot.get("story_prop_state")
        d.rounded_rectangle((x-72, y-65, x+72, y+65),
                            radius=12, fill=(190, 137, 80),
                            outline=(70, 52, 40), width=7)
        if state == "damaged":
            # A visible split is shown only when the authored continuity state
            # explicitly marks this specific parcel as damaged.
            d.line((x-22, y-58, x+2, y-18, x-13, y+8, x+24, y+58),
                   fill=(65, 43, 34), width=8)
        elif state == "repaired":
            # Repaired parcels retain their identity and show a clear tape seam.
            d.rectangle((x-12, y-63, x+12, y+63), fill=(222, 194, 137))
        d.line((x-72, y-10, x+72, y-10), fill=(236, 204, 142), width=9)
        d.line((x, y-65, x, y+65), fill=(236, 204, 142), width=9)
    elif prop == "orchard_gate":
        # Fixed orchard frame; condition state changes both hinge and twine.
        gate_left, gate_right = 350, 820
        post_top, post_bottom = 650, 1240
        d.rectangle((gate_left-24,post_top,gate_left+24,post_bottom),
                    fill=(111,76,48),outline=(65,48,37),width=7)
        d.rectangle((gate_right-24,post_top,gate_right+24,post_bottom),
                    fill=(111,76,48),outline=(65,48,37),width=7)
        swing = int(48*math.sin(t*4.0)) if action in ("open","push","pull") else 0
        panel_right = gate_right+swing
        d.polygon([(gate_left+24,post_top+45),(panel_right,post_top+85),
                   (panel_right,post_bottom-45),(gate_left+24,post_bottom-5)],
                  fill=(151,105,63),outline=(65,48,37))
        for yy in (post_top+175,post_top+390):
            d.line((gate_left+38,yy,panel_right-12,yy+35),fill=(93,65,43),width=22)
        state = shot.get("story_prop_state")
        if state == "damaged":
            hinge_x = gate_right + 34
        elif state == "repaired":
            hinge_x = gate_right
        else:
            hinge_x = gate_right + 16
        d.ellipse((hinge_x-22,post_bottom-125,hinge_x+22,post_bottom-81),
                  fill=(142,154,164),outline=(47,55,62),width=6)
        d.line((gate_right,post_bottom-102,hinge_x,post_bottom-102),
               fill=(142,154,164),width=15)
        if re.search(r"\b(?:twine|knot)\b", text):
            snapped = (state == "damaged" or
                       (state is None and bool(re.search(
                           r"\b(?:snap|snapped|snaps|broken)\b", text))))
            y = post_top+110
            if snapped:
                d.line((gate_left+35,y,gate_left+155,y-35),fill=(205,177,126),width=8)
                d.line((gate_left+210,y+32,gate_left+315,y-10),fill=(205,177,126),width=8)
            else:
                d.line((gate_left+35,y,gate_left+145,y+28,gate_left+210,y-12,
                        gate_left+285,y+20),fill=(205,177,126),width=9)
                d.ellipse((gate_left+185,y-32,gate_left+235,y+18),
                          outline=(205,177,126),width=7)
    else:
        # Repair tool follows the actor's gesture, not a separate random path.
        x = 650 + dx
        y = 900 + dy + round(14 * math.sin(t * 8))
        d.line((x, y-35, x+28, y+42), fill=(111, 77, 54), width=16)
        d.rounded_rectangle((x-36, y-48, x+44, y-20),
                            radius=6, fill=(115, 132, 148))
        state = shot.get("story_prop_state")
        if state == "damaged":
            d.line((x-2, y-38, x+5, y-25, x-5, y-12),
                   fill=(55, 60, 68), width=5)
        elif state == "repaired":
            d.line((x-22, y-32, x+30, y-32),
                   fill=(225, 190, 112), width=9)
    return True
