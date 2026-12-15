"""Individually authored new microfiction arcs for the approved Shorts pipeline.

These are new story premises, not randomized permutations of a template.
Each still needs publication policy, studio render and full Creative Director QA.
"""


def catalog(story):
    stories = [
        story("paperplanet", "The Planet Made of Paper", "Why was a planet folding itself?", "A cartographer discovers the folding planet is sending a warning.",
              [("THE PLANET FOLDED", "A cartographer watched a distant planet fold like a sheet of paper.", "planet", "IMPOSSIBLE", "reveal"),
               ("A CREASED MESSAGE", "Each new crease formed a symbol on her star map.", "signal", "DECODING", "build"),
               ("THE HIDDEN WARNING", "Together the symbols revealed an asteroid heading toward her home.", "planet", "DANGER AHEAD", "twist"),
               ("A WORLD UNFOLDED", "She sent the warning, and the paper planet unfolded into a brilliant sail.", "ship", "MESSAGE DELIVERED", "payoff")]),
        story("lanterntrain", "The Train of Lost Lanterns", "Where do forgotten lanterns go?", "A station keeper follows the final train to restore a dark valley.",
              [("THE EMPTY TRAIN", "An empty train arrived carrying hundreds of unlit lanterns.", "ship", "LAST SERVICE", "reveal"),
               ("A NAME ON EACH GLASS", "The station keeper discovered a forgotten village name on every lantern.", "signal", "LOST PLACES", "build"),
               ("THE VALLEY BELOW", "A tunnel opened onto a valley whose lights had gone out years ago.", "door", "NO POWER", "twist"),
               ("LIGHTS CAME HOME", "She lit the first lantern, and the villagers carried the others into the night.", "forest", "WELCOME HOME", "payoff")]),
        story("cloudtailor", "The Tailor of Thunder", "Who repairs a torn storm cloud?", "A sky tailor stitches a storm together to save a dry orchard.",
              [("THE CLOUD TORE", "A young sky tailor saw a thundercloud split above the orchard.", "planet", "STORM BROKEN", "reveal"),
               ("RAIN FELL SIDEWAYS", "The torn cloud spilled its rain far beyond the thirsty trees.", "forest", "MISSED THE TREES", "build"),
               ("A THREAD OF LIGHT", "She used a bright rainbow as thread and stitched the cloud together.", "signal", "ONE LAST STITCH", "twist"),
               ("THE ORCHARD DRANK", "The repaired cloud rained gently, and the orchard filled with blossoms.", "forest", "RAIN RETURNED", "payoff")]),
        story("clockseed", "The Seed Inside the Clock", "Why did a clock grow leaves?", "A watchmaker finds a living seed inside a silent clock.",
              [("THE CLOCK SPROUTED", "A watchmaker found a green shoot growing through the hands of his oldest clock.", "clock", "TIME STOPPED", "reveal"),
               ("EVERY TICK A LEAF", "Whenever he wound the clock, another leaf opened.", "forest", "GROWING FAST", "build"),
               ("A GARDEN IN TIME", "The leaves showed a forgotten garden buried beneath the town square.", "door", "SECRET FOUND", "twist"),
               ("THE BELLS RETURNED", "He uncovered the garden, and the town clock began to ring again.", "clock", "NEW BEGINNING", "payoff")]),
        story("submarinestar", "The Star Beneath the Sea", "How did a star fall into the ocean?", "A submarine crew discovers a glowing star is a lost navigation beacon.",
              [("A STAR UNDERWATER", "A submarine crew spotted a tiny star shining on the ocean floor.", "planet", "DEEP SIGNAL", "reveal"),
               ("THE LIGHT MOVED", "The star drifted toward a canyon where their instruments stopped working.", "ship", "SIGNAL LOST", "build"),
               ("AN OLD BEACON", "Inside its glow they found a beacon from a ship lost decades earlier.", "signal", "IDENTIFIED", "twist"),
               ("THE WAY BACK", "They followed its light through the canyon and guided another lost vessel home.", "ship", "SAFE PASSAGE", "payoff")]),
        story("mirrorbird", "The Bird in the Mirror", "Why did a mirror show a different sky?", "A child follows a bird reflected in a mirror to rescue its nest.",
              [("THE WRONG SKY", "A child saw a bright blue bird inside a mirror on a rainy day.", "door", "STRANGE REFLECTION", "reveal"),
               ("A NEST IN DANGER", "The reflection showed a nest beside a river that was beginning to flood.", "forest", "RISING WATER", "build"),
               ("THE REAL RIVER", "She recognized the old bridge and ran to the river behind her house.", "ship", "FOUND IT", "twist"),
               ("WINGS AT DAWN", "She moved the nest to higher branches, and the bird sang outside her window.", "forest", "NEST SAVED", "payoff")]),
        story("moonbakery", "The Bakery at Moonrise", "Why did a bakery open only under moonlight?", "A baker follows silver flour to feed a stranded night traveler.",
              [("SILVER FLOUR", "A baker discovered his flour glowing whenever moonlight touched it.", "planet", "AFTER DARK", "reveal"),
               ("A TRAIL OF CRUMBS", "Tiny silver crumbs led from the bakery to an abandoned observatory.", "door", "FOLLOW THE TRAIL", "build"),
               ("THE HUNGRY VISITOR", "Inside he found a lost traveler whose small ship had run out of power.", "ship", "VISITOR FOUND", "twist"),
               ("BREAD FOR THE STARS", "The warm silver bread powered the ship, and the traveler left a new recipe.", "signal", "SAFE JOURNEY", "payoff")]),
        story("glassforest", "The Forest That Held the Wind", "Why had the wind stopped blowing?", "A ranger frees the wind trapped inside a forest of glass trees.",
              [("NOT A LEAF MOVED", "A ranger entered a forest where every tree stood perfectly still.", "forest", "NO WIND", "reveal"),
               ("WHISPERS IN GLASS", "She heard the sound of a storm trapped inside the clear trunks.", "signal", "LISTEN CLOSE", "build"),
               ("THE BROKEN FLUTE", "At the forest center she found a broken flute that once guided the wind.", "door", "MISSING NOTE", "twist"),
               ("THE FOREST BREATHED", "She repaired the flute and played one note, releasing a gentle breeze.", "forest", "WIND RETURNS", "payoff")]),
        story("echo-orchard", "The Orchard of Echoes", "Why did the trees repeat every word?", "A sound engineer discovers the orchard is echoing a lost distress call.",
              [("THE TREES REPLIED", "A sound engineer heard her own greeting return from an empty orchard.", "forest", "WHO ANSWERED", "reveal"),
               ("A VOICE IN THE BARK", "Each tree repeated a different fragment whenever the wind crossed its branches.", "tree", "BROKEN MESSAGE", "build"),
               ("THE MISSING CALL", "She assembled the fragments into a rescue call from a hiker trapped beyond the ridge.", "signal", "HELP BEYOND THE RIDGE", "twist"),
               ("THE ECHO FOUND HOME", "Rescuers followed the sound, found the hiker, and the orchard finally fell quiet.", "forest", "RESCUE COMPLETE", "payoff")]),
        story("tideglass", "The Glass That Held the Tide", "Why did a bottle contain an entire shoreline?", "A young diver uses a mysterious glass bottle to restore a vanished beach.",
              [("A BEACH IN A BOTTLE", "A diver found a glass bottle containing a tiny moving shoreline.", "ship", "TINY WAVES", "reveal"),
               ("THE TIDE WAS MISSING", "At home, she learned the nearby beach had lost its tide overnight.", "forest", "STILL WATER", "build"),
               ("THE BOTTLE CRACKED", "A hairline crack appeared as the tiny waves pushed against the glass.", "door", "TIME RUNNING OUT", "twist"),
               ("THE OCEAN RETURNED", "She opened the bottle at the empty shore, and the tide rolled back beneath the moon.", "ship", "TIDE RESTORED", "payoff")]),
        story("brassfirefly", "The Brass Firefly", "Can a machine learn where to shine?", "A clockmaker repairs a brass firefly that guides lost travelers through fog.",
              [("A LIGHT IN THE WORKSHOP", "A clockmaker found a brass firefly blinking beneath a pile of broken gears.", "clock", "TINY MACHINE", "reveal"),
               ("IT FOLLOWED NO ONE", "After repair, it flew in circles and ignored every lantern in the town.", "robot", "WRONG DIRECTION", "build"),
               ("THE FOG SIGNAL", "The clockmaker realized it was searching for a lighthouse bell hidden by thick fog.", "signal", "LISTEN FOR THE BELL", "twist"),
               ("A PATH OF GOLD", "When the bell rang, the firefly lit a safe path for every traveler crossing the marsh.", "forest", "GUIDED HOME", "payoff")]),
        story("winterseed", "The Seed That Remembered Spring", "How could a seed know the season had changed?", "A gardener discovers one seed carries the memory needed to revive a frozen greenhouse.",
              [("A GREEN SPARK IN ICE", "A gardener found one warm seed beneath the frozen floor of an abandoned greenhouse.", "forest", "STILL ALIVE", "reveal"),
               ("NOTHING WOULD GROW", "She planted it, but every leaf froze before it could unfold.", "door", "ANOTHER FAILURE", "build"),
               ("A MEMORY OF SUNLIGHT", "The seed opened only when she placed it beside an old glass panel that stored afternoon light.", "signal", "WARMTH REMEMBERED", "twist"),
               ("THE GREENHOUSE WOKE", "The seed grew into a flowering vine, warming the greenhouse enough for the other plants to return.", "forest", "SPRING RETURNS", "payoff")])
        ,
        story("rainclock", "The Clock That Borrowed Rain", "Who was stealing the clouds?", "A town clockmaker discovers the clock stores every raindrop before a drought.", [
            ("THE DRY STORM", "Clouds gathered over the town, but not a single drop reached the streets.", "planet", "NO RAIN", "reveal"),
            ("WATER IN THE GEARS", "The clockmaker heard tiny splashes inside the clock whenever its hands moved.", "clock", "HIDDEN WATER", "build"),
            ("THE LAST TURN", "She opened the gears and found a reservoir filling while the fields cracked.", "door", "DROUGHT REVEALED", "twist"),
            ("RAIN FOR EVERYONE", "She reset the clock to release the stored rain across the thirsty valley.", "forest", "RAIN RETURNS", "payoff")]),
        story("lighthousefox", "The Fox at the Lighthouse", "Why did the lighthouse go dark?", "A young fox follows a trail of blue shells to relight a lighthouse before ships reach the rocks.", [
            ("THE DARK BEAM", "A fox on the cliffs noticed the lighthouse beam had vanished in a storm.", "signal", "LIGHT OUT", "reveal"),
            ("SHELLS IN THE RAIN", "Blue shells glowed along a path leading beneath the lighthouse.", "forest", "FOLLOW THE GLOW", "build"),
            ("THE JAMMED LENS", "Inside, the fox found a fallen bell rope wedged against the turning lens.", "clock", "BLOCKED", "twist"),
            ("THE COAST SHONE", "The fox pulled the rope free and the lighthouse guided every ship past the rocks.", "ship", "SHIPS SAFE", "payoff")]),
        story("librarycloud", "The Library Above the Rain", "Who moved the town's missing books?", "A librarian discovers a cloud library collecting stories people have forgotten.", [
            ("BOOKS LIFTED AWAY", "Every night, one book floated from the library toward a cloud above the rooftops.", "planet", "MISSING BOOKS", "reveal"),
            ("A STAIR OF PAGES", "The librarian folded discarded pages into steps that reached the cloud.", "door", "UPWARD PATH", "build"),
            ("THE EMPTY SHELVES", "Inside, she found the books preserving memories the town had stopped telling.", "signal", "MEMORIES STORED", "twist"),
            ("STORIES CAME HOME", "She read one forgotten tale aloud and the books drifted back to their rightful shelves.", "forest", "MEMORY RESTORED", "payoff")]),
        story("rivercompass", "The Compass That Pointed to Kindness", "Why did a compass ignore north?", "A courier follows a strange compass to deliver help to the people who need it most.", [
            ("THE NEEDLE TURNED", "A courier's compass spun away from north whenever someone nearby needed help.", "clock", "WRONG DIRECTION", "reveal"),
            ("THE BRIDGE IN FOG", "It led her to a flooded bridge where a family waited on the far bank.", "ship", "PEOPLE STRANDED", "build"),
            ("THE FINAL DELIVERY", "After helping them cross, the needle pointed toward a stranded shepherd on the hill.", "signal", "ANOTHER CALL", "twist"),
            ("HOME BY SUNSET", "The courier helped each traveler and the compass finally settled, pointing toward her own home.", "forest", "JOURNEY COMPLETE", "payoff")]),
        story("midnightmuseum", "The Museum of Midnight", "Why did the exhibits move only at night?", "A night guard helps a tiny dinosaur return a stolen fossil to its proper place.", [
            ("FOOTPRINTS IN DUST", "A night guard found tiny footprints circling an empty fossil display.", "door", "SOMETHING MOVED", "reveal"),
            ("THE TINY RUNAWAY", "A little stone dinosaur stepped from the shadows carrying one missing bone.", "forest", "FOSSIL ALIVE", "build"),
            ("THE WRONG SKELETON", "The guard realized the bone belonged to a different exhibit damaged during a storm.", "clock", "MIXED UP", "twist"),
            ("THE PAST REBUILT", "Together they returned the bone, and every exhibit settled quietly before sunrise.", "signal", "MUSEUM RESTORED", "payoff")]),
        story("moonbridge", "The Bridge to the Sleeping Moon", "Why did the moon stop rising?", "Two siblings repair a bridge of light so the moon can rise above their winter village.", [
            ("THE MOON STOOD STILL", "Two siblings watched the moon hover above the mountain night after night.", "planet", "NO MOONRISE", "reveal"),
            ("A MISSING SPAN", "They discovered a gap in the silver bridge that carried moonlight over the ridge.", "door", "GAP IN LIGHT", "build"),
            ("THE SHATTERED LANTERN", "Their grandmother's lantern held the final piece of moonlight needed to mend it.", "lantern", "LAST SPARK", "twist"),
            ("NIGHT MOVED AGAIN", "They placed the spark in the gap and the moon rose, bathing the village in silver.", "planet", "MOONRISE", "payoff")]),
        story("pocketvolcano", "The Volcano in a Teacup", "Can a tiny volcano save a frozen village?", "A potter learns to redirect a miniature volcano's warmth into a frozen village.", [
            ("A WARM CUP", "A potter found a teacup that rumbled and glowed like a tiny volcano.", "clock", "STRANGE HEAT", "reveal"),
            ("THE VILLAGE FROZE", "A sudden frost covered the village while the teacup grew hotter on the kiln shelf.", "forest", "COLD ARRIVES", "build"),
            ("A CHANNEL OF CLAY", "The potter shaped a clay channel that carried the cup's gentle warmth beneath the streets.", "door", "A PLAN FOR HEAT", "twist"),
            ("WINDOWS GLOWED", "The village thawed safely, and the tiny volcano settled into a quiet red ember.", "signal", "WARMTH RESTORED", "payoff")]),
        story("paperboatrescue", "The Paper Boat Rescue", "How can a paper boat cross a flooded city?", "A child folds a map into a boat to guide neighbors across flooded streets.", [
            ("THE STREETS BECAME RIVERS", "After heavy rain, a child saw neighbors trapped on the far side of the square.", "ship", "FLOODWATERS", "reveal"),
            ("A MAP SET SAIL", "She folded an old town map into a paper boat and floated it into the current.", "door", "FOLLOW THE MAP", "build"),
            ("THE HIDDEN CHANNEL", "The boat traced a narrow alley where the water was shallow enough to cross safely.", "signal", "SAFE ROUTE", "twist"),
            ("EVERYONE CROSSED", "Neighbors followed the route together and reached the hill before the rain returned.", "forest", "RESCUED", "payoff")]),
        story("snowglobeweather", "The Snow Globe Forecast", "Why did tomorrow's weather appear in a snow globe?", "A meteorologist uses a mysterious globe to warn a mountain village of an avalanche.", [
            ("SNOW INSIDE GLASS", "A meteorologist saw a miniature mountain inside a snow globe change before each storm.", "planet", "TOMORROW'S SNOW", "reveal"),
            ("THE WHITE SLOPE", "The globe showed a fresh crack running down the mountain above the village.", "signal", "DANGER LINE", "build"),
            ("THE WARNING", "She recognized the crack as an avalanche path and alerted the village before dawn.", "door", "EVACUATE", "twist"),
            ("THE VALLEY STAYED SAFE", "The snow slid into an empty valley while every family watched from the shelter.", "forest", "NO ONE HARMED", "payoff")]),
        story("lastfirework", "The Last Firework Maker", "How could one quiet firework reunite a town?", "An aging maker creates a silent firework that projects memories across the night sky.", [
            ("NO ONE CAME", "The old firework maker prepared for the town festival, but nobody remembered its date.", "clock", "FORGOTTEN FESTIVAL", "reveal"),
            ("A BOX OF DRAWINGS", "She found children's drawings tucked inside the paper tubes from past festivals.", "door", "OLD MEMORIES", "build"),
            ("LIGHT WITHOUT NOISE", "She built one silent firework that painted those drawings across the clouds.", "signal", "MEMORIES IN LIGHT", "twist"),
            ("THE SQUARE FILLED", "Families recognized their pictures and returned to the square to celebrate together.", "forest", "TOWN REUNITED", "payoff")]),
        story("desertwell", "The Well That Remembered Rain", "Why did an empty well echo with thunder?", "A young engineer follows the well's echoes to uncover a buried rainwater system.", [
            ("THUNDER UNDERGROUND", "A young engineer heard thunder from a dry well beneath the desert square.", "signal", "SOUND BELOW", "reveal"),
            ("STONE MARKS", "She found old marks leading from the well toward dunes beyond the village.", "door", "ANCIENT ROUTE", "build"),
            ("THE BURIED CHANNEL", "Digging at the final mark revealed a blocked channel that once carried rainwater underground.", "ship", "WATER PATH", "twist"),
            ("THE WELL FILLED", "The villagers cleared the channel and the next storm filled their well instead of flooding the road.", "forest", "WATER SAVED", "payoff")]),
        story("starcartographer", "The Cartographer of Falling Stars", "Why did the stars fall in the same pattern?", "A mapmaker discovers falling stars are marking a safe route for migrating sky creatures.", [
            ("STARS ON THE HILLS", "A mapmaker found glowing stones falling onto the hills in a repeating pattern.", "planet", "A PATTERN", "reveal"),
            ("THE MAP CHANGED", "Each new stone marked a turn across the mountain pass that no map recorded.", "signal", "NEW ROUTE", "build"),
            ("WINGS IN THE DARK", "At the pass she saw a flock of sky creatures unable to cross the stormy ridge.", "ship", "LOST MIGRATION", "twist"),
            ("A PATH THROUGH STORMS", "She mapped the glowing trail and the flock followed it safely beyond the mountains.", "forest", "MIGRATION SAFE", "payoff")])

        ]
    otter = story(
        "harborbell",
        "The Otter and the Harbor Bell",
        "What did Neri discover in the harbor?",
        "A drifting bell buoy revealed the calmer channel.",
        [
            ("A BELL AT DUSK",
             "At dusk, Neri heard a bell. No boats moved across the quiet harbor. The sound stopped whenever the wind turned. Neri watched the water from stone steps. A long wave entered the narrow inlet. Then the bell rang once again.",
             "otter", "THE FIRST NOTE", "reveal"),
            ("THE PATTERN IN THE WAVES",
             "The same note followed every passing swell. Floating leaves gathered behind the harbor wall. Neri traced their circular movement. The current bent around the breakwater stones. Each wave carried the bell farther inland. The pattern pointed toward the outer rocks.",
             "otter", "FOLLOW THE SOUND", "build"),
            ("THE DRIFTING BUOY",
             "Beyond the marker, a buoy drifted. Its brass bell swung above water. The current pulled it toward the rocks. A second wave pushed it back again. Neri stayed on the stone ledge. He watched until the tide began easing.",
             "otter", "THE SOURCE", "twist"),
            ("THE SAFE CHANNEL",
             "At sunrise, the buoy settled beside the marker. Its bell answered the current. The sound showed boats the channel. Boats followed safer water home. Neri curled beside warm harbor steps. The morning tide grew quiet.",
             "otter", "SAFE WATER", "payoff"),
        ],
    )
    otter.update({
        "story_environment": "harbor",
        "story_cast": ("otter",),
        "visual_subshots_per_beat": 6,
        "no_watermark": True,
    })
    for beat in otter["story_beats"]:
        beat["story_environment"] = "harbor"
        beat["visual_prompt"] = f"Neri the otter at the harbor: {beat['speech']}"
        beat["sub"] = "THE HARBOR BELL"
        beat["artwork_asset_category"] = "background"
    stories.append(otter)
    return stories
