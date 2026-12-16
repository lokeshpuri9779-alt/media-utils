"""Free deterministic story composer: fresh combinations, no external APIs.

Not an LLM. Human-authored story arcs are recombined into unique, inspectable
four-beat narratives. Existing studio quality gates decide publishability.
"""
import hashlib

ARCS = [
    {
        "key": "signal-seed",
        "title": "The Signal Hidden Inside a Seed",
        "question": "What if the last seed carried a message from the future?",
        "answer": "A lone botanist plants a strange seed and discovers a forest that transmits a warning through its leaves.",
        "beats": [
            ("THE SEED WAS TALKING", "When the last seed began transmitting a signal, Mira thought the radio was broken.", "signal", "SIGNAL FOUND", "reveal"),
            ("SHE PLANTED IT", "She buried the seed beneath the abandoned station, where nobody had seen green in years.", "forest", "DAY ONE", "build"),
            ("THE LEAVES FORMED WORDS", "At dawn, the new leaves arranged themselves into a map of tomorrow's storm.", "forest", "WARNING", "twist"),
            ("THE CITY LISTENED", "Mira shared the map. For the first time in decades, the whole city prepared together.", "signal", "A NEW START", "payoff"),
        ],
    },
    {
        "key": "moon-door",
        "title": "The Door That Remembered the Moon",
        "question": "Why does an old door open only when the moon disappears?",
        "answer": "A child finds a forgotten doorway that holds a recording of the night the stars went silent.",
        "beats": [
            ("THE MOON WENT DARK", "Every time the moon disappeared, a locked door in the station opened for exactly one minute.", "door", "ONE MINUTE", "reveal"),
            ("INSIDE WAS A SKY", "Niko stepped through and found a room filled with moving constellations, each one missing a star.", "planet", "LOST STARS", "build"),
            ("A VOICE COUNTED DOWN", "A tiny machine was replaying the last minute before the city's lights had erased the night.", "robot", "REPLAY", "twist"),
            ("THE LIGHTS WENT OUT", "Niko switched off the empty station's floodlights, and the real stars returned overhead.", "planet", "LOOK UP", "payoff"),
        ],
    },
    {
        "key": "ship-clock",
        "title": "The Ship That Delivered Yesterday",
        "question": "Can a spaceship bring back one forgotten day?",
        "answer": "An unmanned vessel returns a lost recording, letting a family hear a voice they thought was gone.",
        "beats": [
            ("A SHIP CAME BACK", "The rescue ship returned after forty years, but its clock still showed the day it left.", "ship", "ARRIVAL", "reveal"),
            ("NO CREW ABOARD", "Inside, Ava found only a recording device and a small parcel addressed to her grandmother.", "ship", "UNDELIVERED", "build"),
            ("A VOICE FROM BEFORE", "The recording held her grandfather's last bedtime story, saved before the ship vanished.", "signal", "PLAYBACK", "twist"),
            ("ONE MORE STORY", "Ava played it for her grandmother, and the quiet house filled with laughter again.", "signal", "HOME", "payoff"),
        ],
    },

    {
        "key": "fox-bell-spring",
        "title": "The Fox and the Winter Bell",
        "question": "What clue helped the fox find the hidden spring?",
        "answer": "The bell rang whenever the creek ice shifted, revealing a spring beneath the stones.",
        "beats": [
            ("A BELL UNDER THE SNOW", "A young fox heard a faint bell beneath the snow, but every trail ended at the frozen creek. The fox returned each evening, listening carefully while the cold winter wind covered the sound. The creek kept its secret below.", "fox", "A HIDDEN SOUND", "reveal"),
            ("THE ICE WAS MOVING", "The fox noticed that the bell rang only when the creek ice shifted. Instead of digging blindly, the fox watched the moving water, waited for the safest moment, and followed the sound upstream. Its quiet current carried the bell's sound.", "fox", "FOLLOW THE SOUND", "build"),
            ("A SPRING BELOW", "At the bend, the fox found a small spring keeping one patch of ice thin. Beneath the clear water lay the bell, caught between two stones and still ringing with every passing current. The fox listened before touching the stones.", "fox", "THE DISCOVERY", "twist"),
            ("WATER FOR WINTER", "The fox nudged the loose stones apart and freed the bell without stepping onto the ice. By morning, the forest animals followed its sound to the spring and found fresh water throughout winter. No one needed to risk the ice again.", "fox", "A SAFE SPRING", "payoff"),
        ],
    },
    {
        "key": "owl-vanishing-stars",
        "title": "The Owl Who Counted the Stars",
        "question": "What was hiding the stars above the valley?",
        "answer": "A harmless ribbon of ash from a warm rock was drifting across the night sky.",
        "beats": [
            ("STARS DISAPPEARED", "An old owl noticed that the stars above the valley seemed to disappear one by one. The owl first blamed drifting clouds, then realized the strange pattern returned whenever the mountain wind changed. The owl kept watching instead of guessing.", "owl", "A STRANGE PATTERN", "reveal"),
            ("WATCHING THE WIND", "The owl watched the night sky from three different trees and compared the gaps between stars. Each time the wind turned east, a dark ribbon crossed the same narrow part of the valley. The pattern appeared only during those gusts.", "owl", "THREE VIEWPOINTS", "build"),
            ("THE DARK RIBBON", "Following the ribbon, the owl discovered a harmless cloud of ash rising from a distant warm rock. The ash spread thinly across the sky, hiding the smallest stars without changing their positions. No stars had vanished; the view was simply obscured.", "owl", "THE EXPLANATION", "twist"),
            ("THE CLEAR RIDGE", "The owl guided the valley animals to a sheltered ridge where the sky stayed clear. Together they watched the stars return, and the owl learned that careful observation can calm needless fear. The valley settled beneath a familiar sky.", "owl", "FEAR BECOMES WONDER", "payoff"),
        ],
    },
    {
        "key": "otter-stone-crossing",
        "title": "The Otter's Quiet Crossing",
        "question": "Why did the otter place stones beside the river?",
        "answer": "The stones marked a safer route through the current, not a bridge across it.",
        "beats": [
            ("THE STONE LINE", "A river otter found a line of smooth stones arranged across the shallow stream near home. Each morning the otter added one more, yet the line always ended just before reaching the opposite bank. The otter studied the water before stepping closer.", "otter", "AN UNFINISHED PATH", "reveal"),
            ("LEAVES SHOW THE WAY", "The otter tested the current and noticed that floating leaves gathered beside a fallen branch. The stones were not a bridge at all; they marked the quietest route through the water safely. It never needed to cross the strongest current.", "otter", "READ THE CURRENT", "build"),
            ("THE RIVER ROSE", "After a night of heavy rain, the branch shifted and the current grew stronger. The otter waited until the river slowed, then moved the loose stones toward a sheltered bend nearby, away from danger. The stones stayed visible beside the safer route.", "otter", "WAIT FOR SAFETY", "twist"),
            ("A ROUTE FOR ALL", "By sunrise, the otter had marked a safe crossing that stayed above the deepest channel. Other river animals used the route, and the otter left the stones in place as a quiet guide. The river carried the lesson downstream.", "otter", "A SHARED CROSSING", "payoff"),
        ],
    },
    {
        "key": "rabbit-warm-spring",
        "title": "The Rabbit and the Green Patch",
        "question": "Why did one corner of the meadow stay green?",
        "answer": "A sheltered spring warmed the soil beneath the old tree.",
        "beats": [
            ("GREEN UNDER THE SNOW", "A small rabbit found a patch of green beneath an old tree while the rest of the meadow remained buried in snow. The rabbit returned daily, wondering why that single patch never froze. The rabbit kept its paws safely above the ice.", "rabbit", "A WINTER MYSTERY", "reveal"),
            ("WARM AIR BELOW", "The rabbit noticed warm air rising through a crack between the roots. Rather than widening it, the rabbit cleared fallen leaves and watched the soil gently breathe beneath the frost each morning. The warmth returned even after the wind grew colder.", "rabbit", "FOLLOW THE WARMTH", "build"),
            ("THE HIDDEN SPRING", "One morning the rabbit saw tiny shoots emerging around the warm opening. The rabbit followed the roots and discovered a spring protected from the cold by stones and deep earth below the meadow. The roots protected the spring from freezing.", "rabbit", "THE SOURCE", "twist"),
            ("THE FIRST GREEN CORNER", "The rabbit led other meadow animals to the sheltered spring, where fresh water gathered without melting the whole snowfield. By spring, the patch had become the first green corner of the meadow for everyone. Every visitor could drink without disturbing the meadow.", "rabbit", "A PLACE TO GATHER", "payoff"),
        ],
    },
]


# Authored scene directions are deliberately separate from narration and the
# short species tag. They let the offline asset matcher choose scene-specific
# settings and props instead of falling back to a generic animal label.
# The current verified background pack supports these scene families.
# Keep the environment explicit on every authored beat so preflight and
# the compositor make the same deterministic scene choice.
SCENE_ENVIRONMENTS = {
    "fox-bell-spring": "forest",
    "owl-vanishing-stars": "mountain",
    "otter-stone-crossing": "river",
    "rabbit-warm-spring": "snowfield",
}
SCENE_INTENTS = {
    "signal-seed": [
        "Mira holds a small seed beside an old radio in a dark abandoned station, watching its tiny leaves pulse with a faint signal; close view of the seed and radio.",
        "Mira kneels in the cracked soil beneath the abandoned station and carefully plants the seed, with the silent radio resting beside her; empty overgrown platform in the background.",
        "Fresh green leaves unfold from the planted seed at dawn, their veins forming a clear map of the approaching storm; the abandoned station remains visible behind the plant.",
        "Mira shares the leaf-shaped storm map with neighbors in the city square as people gather around the map and prepare together; hopeful morning light.",
    ],
    "fox-bell-spring": [
        "A young orange fox in a snowy forest beside a frozen creek, ears raised as it listens for a faint bell beneath clear blue ice; winter dusk.",
        "The same orange fox watches ripples and shifting ice along a narrow snowy creek, following the sound upstream; quiet winter forest.",
        "The same fox at a creek bend looks down at a small brass bell visible underwater between two stones beside a thin patch of ice; clear spring water.",
        "The same fox nudges two loose creek stones aside with its nose while keeping all paws on the snowy bank; nearby forest animals approach the newly revealed spring.",
    ],
    "owl-vanishing-stars": [
        "An old brown owl perched on a pine branch above a moonlit mountain valley, looking up at a patch of stars fading behind a narrow dark ribbon in the sky.",
        "The same owl perched on a second mountain tree, watching a dark ribbon of drifting ash cross a small section of stars in the east wind.",
        "The owl near a distant warm rock as a harmless thin ash plume rises and drifts across the night sky, obscuring a few stars.",
        "The owl and small valley animals on a sheltered ridge beneath a clear starry sky, looking upward as the stars become visible again.",
    ],
    "otter-stone-crossing": [
        "A river otter on a quiet riverbank studying a short line of smooth stones that ends in the shallow stream before the opposite bank.",
        "The same otter watches floating leaves gather beside a fallen branch in a flowing river, studying the quieter water route.",
        "The otter waits beside a swollen river after rain, watching the current settle near a sheltered bend.",
        "The otter stands beside a marked shallow crossing in the river as the calm route becomes visible above the deeper channel.",
    ],
    "rabbit-warm-spring": [
        "A small rabbit in a snow-covered meadow beside an old tree, noticing one small green patch beneath the roots.",
        "The same rabbit beside the tree roots clears fallen leaves from a narrow crack as a faint wisp of warm air rises through the frost.",
        "The rabbit examines tiny green shoots and a sheltered spring between stones beneath the old tree roots.",
        "The rabbit leads meadow animals to the small sheltered spring beside the first green patch while snow remains across the meadow.",
    ],
}


def catalog():
    stories = []
    for arc in ARCS:
        cid = "rayvan-free-original-" + hashlib.sha256(arc["key"].encode()).hexdigest()[:16]
        stories.append({
            "genre": "fiction", "kind": "microfiction",
            "production_ready": (arc["key"] in SCENE_ENVIRONMENTS and arc["key"] in SCENE_INTENTS),
            "content_id": cid,
            "title": arc["title"], "hook": arc["beats"][0][0],
            **({"story_environment": SCENE_ENVIRONMENTS[arc["key"]]}
               if arc["key"] in SCENE_ENVIRONMENTS else {}),
            "question": arc["question"], "answer": arc["answer"],
            "source": "", "keywords": ["original microfiction", "science fiction"],
            "story_beats": [
                {"headline": title, "speech": speech, "visual": visual,
                 **({"visual_prompt": SCENE_INTENTS[arc["key"]][index],
                     "visual_intent": SCENE_INTENTS[arc["key"]][index]}
                    if arc["key"] in SCENE_INTENTS else {}),
                 **({"story_environment": SCENE_ENVIRONMENTS[arc["key"]],
                     "story_subject": visual}
                    if arc["key"] in SCENE_ENVIRONMENTS else {}),
                 "label": label, "story_beat": role, "sub": "AN ORIGINAL RAYVAN STORY",
                 "duration": 2.1}
                for index, (title, speech, visual, label, role) in enumerate(arc["beats"])
            ],
        })
    return stories
