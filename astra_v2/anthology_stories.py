"""Original standalone story anthology. No external API, copied plots or paid services."""
import hashlib
import re

PLOTS = [
 ("the-fox-and-the-stuck-garden-gate","The Fox and the Stuck Garden Gate","animal adventure","A fox discovers why a garden gate will not open.",[
  ("A KEY UNDER THE ROOTS","At the old garden gate, a fox spotted a brass key beneath the roots and picked it up.","forest","THE KEY","reveal"),
  ("THE GATE WOULD NOT MOVE","The fox pushed the key into the gate lock and turned it, but the heavy gate stayed shut.","door","STILL LOCKED","build"),
  ("THE HIDDEN HINGE","The fox pulled wet leaves away from the lower hinge and found a small stone wedged beneath it.","forest","THE REAL BLOCK","twist"),
  ("THE GARDEN OPENS","The fox pulled the stone free, then pushed the gate open and stepped into the bright garden.","door","A CLEAR WAY","payoff")]),
 ("the-library-of-unwritten-books","The Library of Unwritten Books","fantasy","A librarian finds a shelf of books that write themselves.",[
 ("THE EMPTY BOOK","Every night, a blank book appeared on the library desk.","door","THE DISCOVERY","reveal"),
 ("WORDS APPEARED","The pages described a stranger who would arrive before dawn.","signal","THE WARNING","build"),
 ("THE STRANGER ARRIVED","The stranger carried a book with the librarian's name on its cover.","robot","THE TWIST","twist"),
 ("SHE WROTE THE ENDING","Instead of following the prediction, she wrote her own final page.","door","THE CHOICE","payoff")]),
 ("the-robot-who-collected-laughter","The Robot Who Collected Laughter","comedy","A lonely repair robot learns why people laugh.",[
 ("A ROBOT TOLD A JOKE","Its first joke was so bad that the whole workshop went silent.","robot","THE JOKE","reveal"),
 ("IT TRIED AGAIN","The robot practiced funny faces in every mirror it could find.","robot","THE PRACTICE","build"),
 ("THE ACCIDENT","It slipped on a paintbrush and landed inside a bucket of glitter.","robot","THE SURPRISE","twist"),
 ("EVERYONE LAUGHED","The robot finally understood that joy did not require perfection.","robot","THE PAYOFF","payoff")]),
 ("the-ocean-above-the-city","The Ocean Above the City","surreal fantasy","An ocean appears in the sky and a child discovers its secret.",[
 ("FISH SWAM ABOVE","One morning, fish were swimming across the sky like clouds.","planet","IMPOSSIBLE SKY","reveal"),
 ("A CHILD FOLLOWED","A child watched a glowing jellyfish drift toward an old lighthouse.","signal","FOLLOW IT","build"),
 ("THE LIGHTHOUSE SPOKE","Its lamp had been projecting memories of a vanished ocean.","door","THE SECRET","twist"),
 ("THE WATER RETURNED","The child restored the lamp and the town remembered how to protect its shore.","forest","NEW TIDE","payoff")]),
 ("the-museum-of-tomorrows","The Museum of Tomorrows","mystery","A night guard finds tomorrow's artifacts in a locked museum.",[
 ("TOMORROW ON DISPLAY","A museum guard found a newspaper dated one day ahead.","door","FUTURE NEWS","reveal"),
 ("A BROKEN BRIDGE","The front page showed a bridge collapsing at noon.","signal","COUNTDOWN","build"),
 ("A HIDDEN EXHIBIT","Behind the wall, a machine was collecting warnings from possible futures.","robot","THE MACHINE","twist"),
 ("A DIFFERENT HEADLINE","The guard warned the city, and the next newspaper showed an empty bridge.","door","FUTURE CHANGED","payoff")]),
 ("the-garden-on-the-moon","The Garden on the Moon","hopeful science fiction","A gardener grows the first flower in a forgotten lunar greenhouse.",[
 ("ONE GREEN LEAF","A gardener found a living leaf inside an abandoned lunar dome.","forest","FIRST LEAF","reveal"),
 ("NO WATER LEFT","The greenhouse pumps were broken and the last water tank was empty.","planet","THE PROBLEM","build"),
 ("ICE UNDER THE FLOOR","She discovered frozen water beneath the greenhouse foundation.","planet","HIDDEN WATER","twist"),
 ("THE FIRST FLOWER","She melted the ice and watched a blue flower open beneath the stars.","forest","NEW BEGINNING","payoff")]),
 ("the-shadow-that-was-late","The Shadow That Was Late","absurd mystery","A boy notices his shadow arriving five seconds late.",[
 ("THE SHADOW WAITED","His shadow kept moving five seconds after he stopped.","door","FIVE SECONDS","reveal"),
 ("A SECRET MESSAGE","It pointed toward a locked door beneath the stairs.","signal","FOLLOW ME","build"),
 ("AN OLD PROJECTOR","Behind the door, a forgotten projector was replaying his grandfather's films.","robot","THE REVEAL","twist"),
 ("ONE LAST DANCE","He played the final reel and danced with the shadow on the wall.","door","THE MEMORY","payoff")]),
 ("the-train-to-nowhere","The Train to Nowhere","adventure","A lost traveler boards a train that stops at forgotten places.",[
 ("NO STATION NAME","The midnight train arrived without a destination on its sign.","ship","ALL ABOARD","reveal"),
 ("EMPTY PLATFORMS","Each stop revealed a place erased from every map.","door","LOST PLACES","build"),
 ("THE LAST TICKET","A conductor showed her a ticket printed with her childhood home.","signal","THE TICKET","twist"),
 ("A PLACE REMEMBERED","She stepped off and found the garden she thought was gone forever.","forest","HOME AGAIN","payoff")]),
 ("the-last-firefly","The Last Firefly","nature fantasy","A child follows the last firefly to revive a dark forest.",[
 ("ONE LIGHT LEFT","The forest went dark except for a single firefly.","forest","LAST LIGHT","reveal"),
 ("A HIDDEN PATH","The insect led a child through trees that had stopped blooming.","forest","FOLLOW THE GLOW","build"),
 ("THE SILENT SPRING","A blocked stream had dried the roots of the oldest tree.","planet","THE CAUSE","twist"),
 ("LIGHTS RETURNED","The child cleared the stream and thousands of fireflies lit the night.","forest","THE FOREST GLOWS","payoff")]),
 ("the-baker-and-the-sunrise","The Baker Who Borrowed Sunrise","whimsical comedy","A baker finds a way to bring morning to a sleepy town.",[
 ("THE SUN DID NOT RISE","A baker opened his shop and discovered the town was still dark.","planet","NO MORNING","reveal"),
 ("AN ODD DELIVERY","A small robot delivered a glowing jar labeled sunrise.","robot","SPECIAL DELIVERY","build"),
 ("THE JAR OPENED","Golden light spilled into the streets and every clock began ringing.","signal","LIGHT RETURNS","twist"),
 ("BREAKFAST FOR EVERYONE","The baker shared warm bread as the town welcomed its first bright morning.","forest","GOOD MORNING","payoff")]),
 ("the-cat-and-the-clocktower","The Cat in the Clocktower","animal adventure","A curious cat discovers why the town's clock has stopped.",[
 ("MIDNIGHT FOREVER","A cat noticed that every clock in town showed midnight.","door","TIME FROZEN","reveal"),
 ("UP THE TOWER","It climbed a staircase filled with gears and old feathers.","robot","THE CLIMB","build"),
 ("A BIRD WAS TRAPPED","A little bird had become stuck between the clock's giant gears.","robot","THE SECRET","twist"),
 ("TIME MOVED AGAIN","The cat freed the bird and the bells rang across the waking town.","signal","DING DONG","payoff")]),
 ("the-fox-and-the-stolen-sunrise","The Fox Who Borrowed Sunrise","animal fantasy","A fox tries to return a missing sunrise to a sleepy valley.",[
 ("THE SKY STAYED DARK","A small fox woke to discover that the sun had not risen over the valley.","forest","MISSING MORNING","reveal"),
 ("A LIGHT IN THE HILLS","Following a golden glow, the fox found a frightened firefly carrying a tiny spark.","signal","FOLLOW THE GLOW","build"),
 ("THE SPARK WAS A KEY","The spark opened an ancient lantern on the hilltop, releasing the morning light.","door","THE SECRET","twist"),
 ("MORNING CAME BACK","The valley brightened, and the fox curled up beside the lantern as birds began to sing.","forest","SUNRISE RETURNS","payoff")]),
 ("the-little-robot-and-the-kite","The Little Robot and the Kite","cartoon adventure","A repair robot builds a kite that teaches it to fly.",[
 ("THE KITE FLEW AWAY","A little robot watched its handmade kite escape over the workshop roof.","robot","KITE ESCAPES","reveal"),
 ("CHASE THROUGH THE TOWN","It followed the kite across rooftops and under the town's old clocktower.","door","ROOFTOP CHASE","build"),
 ("THE WIND WAS HELPING","At the tower, the robot discovered the kite was guiding it toward a broken weather vane.","signal","HIDDEN MESSAGE","twist"),
 ("THE SKY WAS FULL OF KITES","The robot repaired the vane and the townspeople filled the bright sky with colorful kites.","planet","FLY TOGETHER","payoff")]),
 ("the-bear-who-fixed-the-moon","The Bear Who Fixed the Moon","whimsical comedy","A bear mistakes the moon's reflection for a broken moon.",[
 ("THE MOON WAS IN PIECES","A bear saw the moon shattered across the ripples of a mountain lake.","planet","BROKEN MOON","reveal"),
 ("HE FETCHED HIS TOOLS","He carried a toolbox to the shore and tried to collect every shining fragment.","robot","REPAIR TIME","build"),
 ("A FROG SHOWED HIM","A frog jumped into the lake and the pieces danced again, revealing the trick of the water.","forest","THE REVEAL","twist"),
 ("THE BEAR LAUGHED","When the lake became still, the moon looked whole again and the bear packed away his tools.","planet","MOON RESTORED","payoff") ]),
 ("the-penguin-who-delivered-snow","The Penguin Who Delivered Snow","animal comedy","A penguin tries to deliver winter to a town that has never seen snow.",[
 ("A PACKAGE OF SNOW","A penguin arrived at the desert post office carrying a box of snow.","forest","SPECIAL DELIVERY","reveal"),
 ("THE BOX WAS MELTING","The postmaster raced to find shade before the snow disappeared.","door","HURRY UP","build"),
 ("THE CLOUD MACHINE","Inside the box was a tiny machine that could make one snow cloud.","robot","THE SECRET","twist"),
 ("A SNOWY SURPRISE","The penguin switched it on and the whole town celebrated its first snowfall.","planet","WINTER ARRIVES","payoff")]),
 ("the-monkey-and-the-missing-banana","The Monkey and the Missing Banana","animal comedy","A monkey detective discovers who keeps stealing the bananas.",[
 ("BANANAS VANISHED","Every morning, one banana disappeared from the monkey's kitchen.","forest","THE MYSTERY","reveal"),
 ("TINY FOOTPRINTS","The monkey followed little footprints past the market and into a garden.","door","FOLLOW CLUES","build"),
 ("A HUNGRY ROBOT","Behind a wall, a tiny robot was using banana peels to fuel its toy car.","robot","THE CULPRIT","twist"),
 ("THE GREAT BANANA RACE","The monkey traded a basket of peels for a ride and they raced home laughing.","ship","CASE CLOSED","payoff")]),
 ("the-dog-who-guarded-the-stars","The Dog Who Guarded the Stars","animal fantasy","A brave puppy returns fallen stars to the night sky.",[
 ("STARS FELL DOWN","A puppy woke to find three bright stars glowing in the backyard.","planet","FALLEN STARS","reveal"),
 ("THE SKY WENT DARK","As more stars fell, the puppy carried them toward the tallest hill.","forest","THE CLIMB","build"),
 ("A KITE BECAME A LADDER","A lost kite caught a strong wind and lifted the glowing stars above the clouds.","ship","THE PLAN","twist"),
 ("THE SKY SPARKLED AGAIN","The puppy released the stars and watched the night sky light up once more.","planet","MISSION COMPLETE","payoff")]),
 ("the-turtle-and-the-speedy-clock","The Turtle and the Speedy Clock","animal comedy","A turtle learns that slowing down can save a runaway town clock.",[
 ("TIME RAN TOO FAST","A turtle noticed that the town clock was spinning faster than everyone could walk.","signal","TOO FAST","reveal"),
 ("EVERYONE RUSHED","The rabbit tried to stop the gears but kept slipping on the tower stairs.","door","HURRY","build"),
 ("A SMALL STONE","The turtle found a loose stone beneath the clock and carefully fixed the wobbly gear.","robot","SLOW AND STEADY","twist"),
 ("TIME FELT RIGHT","The bells rang at the correct hour and the town finally enjoyed a peaceful afternoon.","forest","ALL FIXED","payoff")]),
 ("the-cloud-that-wanted-a-hat","The Cloud That Wanted a Hat","whimsical comedy","A tiny cloud searches for the perfect hat before a windy parade.",[
 ("A CLOUD WANTED A HAT","A little cloud floated into town wearing a paper hat that immediately blew away.","planet","HAT TROUBLE","reveal"),
 ("EVERY HAT FLEW OFF","It tried a giant helmet, a flowerpot and even a bright umbrella.","door","TRY AGAIN","build"),
 ("THE RAINBOW RIBBON","A child tied a colorful ribbon to a kite and offered it to the cloud.","ship","A BETTER IDEA","twist"),
 ("THE PARADE BEGAN","The cloud wore its rainbow kite proudly and shaded everyone at the parade.","forest","PERFECT FIT","payoff")]),
 ("the-raccoon-and-the-midnight-bakery","The Raccoon and the Midnight Bakery","animal mystery","A raccoon investigates the mysterious smell of bread at midnight.",[
 ("BREAD AT MIDNIGHT","A raccoon smelled fresh bread coming from a bakery that had been closed for years.","door","WHO IS BAKING","reveal"),
 ("FLOUR ON THE FLOOR","Tiny flour footprints led through the dark kitchen to a locked cupboard.","signal","FOLLOW THE TRAIL","build"),
 ("THE SECRET BAKER","Inside, a little robot had been baking bread for the neighborhood's stray animals.","robot","THE REVEAL","twist"),
 ("A FEAST FOR ALL","The raccoon opened the doors and every hungry animal joined the midnight feast.","forest","SHARE THE BREAD","payoff")]),
 ("the-otter-and-the-floating-library","The Otter's Floating Library","animal adventure","An otter rescues a drifting library.",[["THE LIBRARY DRIFTED","An otter saw the village library floating away on a wooden raft.","forest","RIVER TROUBLE","reveal"],["A TURTLE BRIDGE","The otter asked turtles to make a path across the river.","forest","TEAMWORK","build"],["BOOKS IN LANTERNS","The librarian had protected every book inside sealed lantern boxes.","signal","SAFE BOOKS","twist"],["A FLOATING FESTIVAL","The raft became a reading room and the village celebrated.","ship","STORY TIME","payoff"]]),
 ("the-mouse-and-the-giant-bell","The Mouse and the Giant Bell","animal comedy","A tiny mouse wakes a sleeping town.",[["A SILENT MORNING","A mouse discovered the town's morning bell had stopped ringing.","door","SLEEPY TOWN","reveal"],["TOO SMALL TO PULL","The heavy bell rope lifted the mouse into the air.","robot","UP WE GO","build"],["THE WIND HELPED","The mouse attached the rope to a swinging gate in the wind.","signal","SMART IDEA","twist"],["THE TOWN AWOKE","The bell rang and everyone cheered for the little mouse.","forest","RING RING","payoff"]]),
 ("the-owl-and-the-backwards-map","The Owl's Backwards Map","animal mystery","An owl solves a forest map mystery.",[["WRONG WAY ARROWS","An owl found a map with arrows pointing toward dead ends.","forest","LOST MAP","reveal"],["THREE WRONG TURNS","The owl searched a hollow tree, a pond and an empty cave.","door","NO TREASURE","build"],["A POND REFLECTION","The map reflected in moonlit water and showed the correct path.","signal","SECRET CLUE","twist"],["SEEDS OF TOMORROW","The treasure was a box of seeds for a new forest garden.","forest","NEW BEGINNING","payoff"]]),
 ("the-rabbit-and-the-lost-shadow","The Rabbit's Lost Shadow","whimsical comedy","A rabbit searches for its missing shadow.",[["WHERE IS MY SHADOW","A rabbit stepped outside and could not find its shadow.","planet","MISSING","reveal"],["CHASE THROUGH GARDENS","The rabbit followed strange shapes behind bushes and fences.","forest","FOLLOW IT","build"],["THE CLOUD MOVED","A cloud drifted away from the moon and the shadow returned.","planet","MOONLIGHT","twist"],["A SHADOW DANCE","The rabbit danced with its shadow until the morning.","forest","DANCE TIME","payoff"]]),
]

AUTHORED_ART_DIRECTION = {
    "the-fox-and-the-stuck-garden-gate": {
        "story_environment": "garden",
        "story_cast": ["fox"],
        "visual_bible": {
            "style": "cinematic storybook 3D illustration, tactile natural materials, expressive but believable animal anatomy, warm directional light, detailed vertical composition",
            "characters": {"fox": "one small russet-red fox with a cream muzzle and chest, dark lower legs, amber eyes and a bushy white-tipped tail; identical proportions and markings in every scene"},
            "continuity": "The same gate, brass key, lower hinge and wedged stone remain spatially consistent."
        },
        "scenes": [
            {"environment": "garden gate threshold, exposed roots", "visual_prompt": "Vertical cinematic storybook frame: the same small russet-red fox with cream muzzle and white-tipped tail crouches at the left side of an old weathered timber garden gate, lifting a small brass key from beneath thick exposed roots; damp soil and tiny leaves in foreground, gate latch clearly visible, warm morning light, no text."},
            {"environment": "same garden gate and latch", "visual_prompt": "Vertical cinematic storybook frame: the same russet fox stands close to the identical timber gate, inserting the brass key into its iron lock and pushing with both forepaws; the gate remains visibly jammed shut, unchanged roots and hinge establish continuity, warm natural light, no text."},
            {"environment": "same gate, lower hinge at ground level", "visual_prompt": "Vertical cinematic storybook frame: the same fox crouches beside the gate's lower hinge, pulling wet leaves aside with one paw to reveal a small wedge-shaped stone trapped beneath the hinge; show the key still nearby and the gate still closed, precise readable action, no text."},
            {"environment": "same garden gate opening onto a sunlit garden", "visual_prompt": "Vertical cinematic storybook frame: the same fox has removed the wedge-shaped stone and pushes the now-free timber gate inward; the open gap reveals a bright lush garden beyond, brass key and exposed roots remain recognizable, hopeful morning light, no text."}
        ]
    },
    "the-robot-who-collected-laughter": {
        "story_environment": "small inventive workshop with workbenches, hand tools, mirrors, paintbrushes and a glitter bucket",
        "story_cast": ["repair robot", "workshop people"],
        "visual_bible": {
            "style": "cinematic storybook 3D illustration, playful physical comedy, tactile workshop detail, warm expressive lighting, vertical composition",
            "characters": {"repair robot": "one compact friendly repair robot, rounded teal metal body, cream face panel, two circular amber eyes, short articulated arms, small antenna with a yellow tip; same design throughout", "workshop people": "a small consistent group of adult workshop workers in muted work clothes, kept in the background"},
            "continuity": "Keep the same teal robot, workshop layout, workbench and glitter bucket across all scenes."
        },
        "scenes": [
            {"environment": "workshop workbench", "visual_prompt": "Vertical storybook 3D frame: the compact teal repair robot with cream face panel and amber eyes stands beside a workshop workbench, attempting to tell a joke to several workers; the workers exchange puzzled silent looks, tools and small repair parts establish the workshop, no written words or text."},
            {"environment": "workshop mirror corner", "visual_prompt": "Vertical storybook 3D frame: the same teal robot practices exaggerated funny faces in front of two different workshop mirrors, its short articulated arms raised and antenna tilted; reflections clearly show the same robot design, warm workshop light, no text."},
            {"environment": "workshop floor beside paint supplies", "visual_prompt": "Vertical storybook 3D frame: the same teal robot slips on a paintbrush and tumbles feet-up into an open bucket of glitter; a bright harmless glitter cloud bursts around it while the bucket remains on the workshop floor, dynamic comic action, no text."},
            {"environment": "workshop gathering area", "visual_prompt": "Vertical storybook 3D frame: the same teal robot stands safely beside the glitter bucket, sparkling with a little glitter as the same workers laugh warmly around it; the robot's amber eyes look delighted as it understands the joke was the accident, no text."}
        ]
    },
    "the-last-firefly": {
        "story_environment": "dark woodland with an old tree, a dried spring, tangled roots and a narrow stream channel",
        "story_cast": ["child", "firefly"],
        "visual_bible": {
            "style": "cinematic nature-fantasy storybook illustration, luminous firefly against deep forest tones, detailed foliage, gentle wonder, vertical composition",
            "characters": {"child": "one young child in a mustard-yellow raincoat, dark shorts and green boots, short dark hair; consistent scale and clothing", "firefly": "one tiny golden firefly with a softly glowing abdomen and delicate translucent wings; keep its warm glow consistent"},
            "continuity": "The same old tree and dry stream channel are visible landmarks; the forest becomes brighter only after the stream is cleared."
        },
        "scenes": [
            {"environment": "dark forest clearing beneath old tree", "visual_prompt": "Vertical nature-fantasy frame: in a nearly dark woodland clearing, one tiny golden firefly glows beside the roots of a huge old tree; the firefly is the only warm light, surrounding flowers are closed and the tree canopy is still, no text."},
            {"environment": "narrow woodland path between unbloomed trees", "visual_prompt": "Vertical nature-fantasy frame: the same child in a mustard-yellow raincoat and green boots follows the same glowing golden firefly along a narrow path between dark trees with closed flowers; the firefly leads just ahead at eye level, clear direction of travel, no text."},
            {"environment": "dry spring at the roots of the old tree", "visual_prompt": "Vertical nature-fantasy frame: the child kneels beside the old tree's dry spring and discovers a tangle of branches, leaves and stones blocking the stream channel; the same golden firefly hovers over the blockage, showing the cause of the dying flowers, no text."},
            {"environment": "restored stream through the same forest clearing", "visual_prompt": "Vertical nature-fantasy frame: the child has cleared the stream channel and clean water now runs around the old tree roots; flowers bloom and many golden fireflies illuminate the same woodland clearing, the original firefly remains nearest the child, no text."}
        ]
    },
    "the-dog-who-guarded-the-stars": {
        "story_environment": "quiet backyard leading to a grassy hill beneath a wide starry night sky",
        "story_cast": ["puppy", "fallen stars"],
        "visual_bible": {
            "style": "cinematic whimsical storybook 3D illustration, magical night lighting, readable silhouettes, soft atmospheric depth, vertical composition",
            "characters": {"puppy": "one small golden-cream puppy with floppy ears, a white chest patch and a blue collar; same markings and proportions throughout", "fallen stars": "three small warm-white five-point stars with gentle golden glow, no faces, identical shape and size"},
            "continuity": "The same puppy, blue collar and three glowing stars persist; the grassy hill and backyard form one connected location."
        },
        "scenes": [
            {"environment": "backyard grass beneath night sky", "visual_prompt": "Vertical whimsical storybook frame: the same small golden-cream puppy with floppy ears, white chest patch and blue collar discovers three warm-white glowing five-point stars resting in the backyard grass; the puppy leans forward in surprise, dark sky above, no text."},
            {"environment": "path from backyard toward tallest grassy hill", "visual_prompt": "Vertical whimsical storybook frame: the same puppy carefully carries the three glowing stars in a small open basket toward the tallest grassy hill as more stars fade from the sky; show the uphill path and darkening sky, no text."},
            {"environment": "hilltop beneath a strong night breeze", "visual_prompt": "Vertical whimsical storybook frame: at the hilltop, the same puppy watches a colorful lost kite catch a strong gust and lift the basket of three glowing stars upward like a gentle ladder toward the clouds; clear connection between kite, basket and stars, no text."},
            {"environment": "same hilltop under restored starry sky", "visual_prompt": "Vertical whimsical storybook frame: the same puppy releases the three warm-white stars from the hilltop and watches them rise into their places in a sparkling night sky; the colorful kite trails safely nearby, puppy's blue collar and markings remain identical, no text."}
        ]
    }
    ,
    "the-library-of-unwritten-books": {
        "story_environment": "quiet old library with towering shelves, a central reading desk, tall arched windows and a narrow entrance aisle",
        "story_cast": ["librarian", "stranger"],
        "visual_bible": {
            "style": "cinematic magical-realism storybook illustration, finely textured wood and paper, restrained amber lamplight, deep blue shadows, vertical composition",
            "characters": {
                "librarian": "one adult woman librarian with warm brown skin, dark hair in a low bun, round brass spectacles and a forest-green cardigan; same appearance in every scene",
                "stranger": "one adult traveler in a charcoal coat, carrying a worn leather book; face partly in soft shadow, same coat and book throughout"
            },
            "continuity": "The same central desk, blank cream book, tall shelves and arched windows anchor all scenes; the stranger's leather book bears the librarian's name only as a visual motif, never legible text."
        },
        "scenes": [
            {"environment": "central library desk after closing", "visual_prompt": "Vertical cinematic magical-realism frame: the same woman librarian in a forest-green cardigan and brass spectacles discovers a completely blank cream-bound book resting alone on the polished central desk; towering shelves recede behind her, one warm desk lamp illuminates the untouched pages, no readable text."},
            {"environment": "same desk beside a tall arched window", "visual_prompt": "Vertical cinematic magical-realism frame: the same librarian leans over the open cream book as faint ink strokes appear by themselves across its pages; show her surprised face and the empty aisle stretching toward the library entrance, atmospheric moonlight through the arched window, no legible writing."},
            {"environment": "library entrance aisle between tall shelves", "visual_prompt": "Vertical cinematic magical-realism frame: the same traveler in a charcoal coat stands at the end of the entrance aisle holding a worn leather book; the same librarian faces the stranger from beside the central desk, the leather cover has a small blank nameplate, shelves and arched window preserve the location, no readable text."},
            {"environment": "central desk under warm reading lamp", "visual_prompt": "Vertical cinematic magical-realism frame: the same librarian sits at the central desk and confidently writes her own ending in the cream book, closing the cover halfway with a determined expression; the stranger remains respectfully in the distant aisle, warm light overtakes the cool shadows, no readable text."}
        ]
    },
    "the-ocean-above-the-city": {
        "story_environment": "coastal city waterfront with rooftops, a hilltop lighthouse, and an immense ocean suspended in the sky",
        "story_cast": ["child", "glowing jellyfish"],
        "visual_bible": {
            "style": "surreal cinematic storybook 3D illustration, luminous aquatic details, atmospheric coastal architecture, rich twilight blues and sea-glass highlights, vertical composition",
            "characters": {
                "child": "one curious child with medium-brown skin, short curly dark hair, a mustard-yellow raincoat and teal backpack; identical clothing and proportions throughout",
                "jellyfish": "one translucent pale-cyan jellyfish with softly glowing bell and delicate trailing tentacles, floating gently in the air"
            },
            "continuity": "The floating ocean remains above the same coastal city; the old lighthouse is the visual anchor and its lamp causes the sky-ocean phenomenon."
        },
        "scenes": [
            {"environment": "city rooftop beneath the suspended ocean", "visual_prompt": "Vertical surreal storybook 3D frame: several small fish swim through a vast blue ocean suspended above a coastal city like a second sky; the same child in a mustard-yellow raincoat and teal backpack looks upward from a rooftop, rippling water surface overhead, clear skyline below, no text."},
            {"environment": "rooftop path leading toward the old lighthouse", "visual_prompt": "Vertical surreal storybook 3D frame: the same child follows a single glowing pale-cyan jellyfish drifting through the air toward an old stone lighthouse on the coast; floating fish silhouettes move high above, the lighthouse remains clearly visible ahead, twilight lighting, no text."},
            {"environment": "inside the lighthouse lantern room", "visual_prompt": "Vertical surreal storybook 3D frame: the same child stands inside the lighthouse lantern room beside its enormous glass lamp, where rotating beams project shimmering ocean memories into the air; the pale-cyan jellyfish hovers near the mechanism, old brass gears and coastal windows visible, no text."},
            {"environment": "coastal waterfront beneath a restored sky", "visual_prompt": "Vertical surreal storybook 3D frame: the lighthouse lamp now shines steadily over the same coastal city as the suspended ocean settles into a natural sea beyond the shore; the same child watches from the waterfront while fish return to the water and neighbors gather safely, hopeful dawn light, no text."}
        ]
    },
    "the-museum-of-tomorrows": {
        "story_environment": "quiet natural-history museum with a glass entrance, a bridge-model exhibit, a concealed archive chamber and a central gallery",
        "story_cast": ["night guard"],
        "visual_bible": {
            "style": "cinematic speculative-mystery storybook illustration, polished stone, glass display cases, cool midnight lighting with precise amber highlights, vertical composition",
            "characters": {
                "night guard": "one middle-aged museum guard with deep-brown skin, close-cropped salt-and-pepper hair, navy uniform jacket and a small flashlight; consistent face and uniform"
            },
            "continuity": "The same guard, flashlight and museum architecture recur; future warnings are shown through images and models, not readable headlines or explanatory text."
        },
        "scenes": [
            {"environment": "museum central gallery beside a display case", "visual_prompt": "Vertical cinematic mystery frame: the same night guard in a navy uniform discovers a freshly printed blank-front newspaper inside a locked glass display case; the guard holds a small flashlight while empty galleries and polished stone floors recede behind, show a date-like graphic without legible characters, no text."},
            {"environment": "bridge engineering exhibit in the same gallery", "visual_prompt": "Vertical cinematic mystery frame: the same guard studies a detailed miniature bridge model inside a glass case; a projected image shows the model bridge fractured at its center, the guard's flashlight catches the warning, surrounding museum displays remain dim, no readable text."},
            {"environment": "concealed archive chamber behind a gallery wall", "visual_prompt": "Vertical cinematic mystery frame: the same guard discovers a hidden mechanical archive behind a sliding museum wall, with brass gears, glass cylinders and glowing miniature scenes showing possible futures; the guard aims the flashlight at the machine's central projector, no text."},
            {"environment": "museum entrance gallery at first light", "visual_prompt": "Vertical cinematic mystery frame: the same guard stands by the museum's glass entrance after warning the city; outside, the real bridge is intact in the distance and a fresh blank-front newspaper rests in the guard's hand, pale dawn replaces midnight blue, no readable text."}
        ]
    },
    "the-garden-on-the-moon": {
        "story_environment": "abandoned lunar greenhouse beneath a transparent dome, with cracked floor panels, a dormant water tank and the lunar horizon beyond",
        "story_cast": ["gardener", "blue flower"],
        "visual_bible": {
            "style": "cinematic hopeful science-fiction storybook illustration, realistic lunar materials softened by botanical wonder, cool moonlight and delicate green-blue accents, vertical composition",
            "characters": {
                "gardener": "one adult woman astronaut-gardener wearing a practical ivory lunar work suit with muted green patches and a clear helmet; same suit and proportions in every scene",
                "blue flower": "one small vivid blue six-petal flower with a pale center, delicate stem and two leaves; retain the same species and appearance"
            },
            "continuity": "The same cracked greenhouse floor, transparent dome, dormant tank and distant lunar horizon remain consistent; water is revealed beneath the floor and the flower blooms only at the end."
        },
        "scenes": [
            {"environment": "abandoned lunar greenhouse beneath transparent dome", "visual_prompt": "Vertical cinematic science-fiction frame: the same astronaut-gardener in an ivory suit with muted green patches kneels beside a single living green leaf growing from dusty soil inside an abandoned lunar greenhouse; cracked floor panels and the transparent dome reveal the grey lunar horizon, no text."},
            {"environment": "greenhouse water station beside dormant tank", "visual_prompt": "Vertical cinematic science-fiction frame: the same gardener inspects a broken greenhouse pump and an empty cylindrical water tank, holding a small dry watering can; the lone green leaf remains visible in the background, cold lunar light through the dome, no text."},
            {"environment": "cracked greenhouse floor near the foundation", "visual_prompt": "Vertical cinematic science-fiction frame: the same gardener lifts a loose floor panel and discovers a thick seam of clear ice beneath the greenhouse foundation; the dormant tank and transparent dome remain visible behind, a glint of blue light reflects from the ice, no text."},
            {"environment": "same greenhouse after water restoration", "visual_prompt": "Vertical cinematic science-fiction frame: the same gardener watches a single vivid blue six-petal flower open in the greenhouse soil after melted ice flows through the repaired irrigation channel; the transparent dome frames the lunar horizon, the original green leaf remains nearby, gentle hopeful light, no text."}
        ]
    },
    "the-shadow-that-was-late": {
        "story_environment": "small family home with a stairwell, a locked under-stairs door and a concealed attic-film room",
        "story_cast": ["boy", "delayed shadow"],
        "visual_bible": {
            "style": "cinematic whimsical mystery storybook illustration, tactile painted walls and warm practical lighting, cool blue shadow effects, vertical composition",
            "characters": {
                "boy": "one school-age boy with medium-brown skin, short wavy dark hair, mustard sweatshirt, navy shorts and red canvas shoes; identical appearance in every scene",
                "delayed shadow": "a clearly recognizable silhouette matching the boy's body and clothing, always offset slightly behind his real movement; never a separate person"
            },
            "continuity": "The same hallway, wooden staircase, under-stairs door and old film projector recur; the shadow remains attached to the boy but visibly lags behind."
        },
        "scenes": [
            {"environment": "home hallway beside the staircase", "visual_prompt": "Vertical cinematic storybook mystery frame: the same boy in a mustard sweatshirt and navy shorts stands still in a warmly lit hallway, while his dark silhouette on the wall is still taking one step after he has stopped; show both the boy and the delayed shadow clearly, staircase and framed family photos in the background, no text."},
            {"environment": "bottom of the staircase beside the locked door", "visual_prompt": "Vertical cinematic storybook mystery frame: the same boy watches his delayed shadow stretch toward a small locked wooden door beneath the stairs, the shadow's arm pointing at the door a moment after the boy lowers his own arm; consistent clothing and hallway layout, suspenseful cool light, no text."},
            {"environment": "concealed attic-film room beyond the under-stairs door", "visual_prompt": "Vertical cinematic storybook mystery frame: the same boy opens the under-stairs door and discovers an old film projector casting a flickering family movie onto a plaster wall; dust floats in the projector beam, film reels and a small shelf fill the hidden room, the boy's delayed shadow falls across the projection, no readable text."},
            {"environment": "same hidden film room during the final reel", "visual_prompt": "Vertical cinematic storybook mystery frame: the same boy dances gently in front of the projector as the last family-film reel plays, his shadow finally moving in time beside him on the wall; preserve the mustard sweatshirt, red shoes, projector and warm film glow, tender closing mood, no text."}
        ]
    },
    "the-train-to-nowhere": {
        "story_environment": "midnight railway station, an old passenger train, forgotten rural platforms and a childhood garden at the final stop",
        "story_cast": ["traveler", "conductor"],
        "visual_bible": {
            "style": "cinematic atmospheric adventure storybook illustration, detailed vintage railway textures, misty moonlit blues and warm carriage lamps, vertical composition",
            "characters": {
                "traveler": "one adult woman traveler with medium-brown skin, shoulder-length dark hair, rust-red travel coat, cream scarf and a small olive suitcase; same face and clothes throughout",
                "conductor": "one elderly railway conductor with silver moustache, deep navy uniform, brass buttons and a dark peaked cap; same uniform and features throughout"
            },
            "continuity": "The same vintage midnight train and conductor recur at every stop; the traveler keeps the olive suitcase, and the final remembered garden is the destination revealed by the ticket."
        },
        "scenes": [
            {"environment": "misty midnight station platform", "visual_prompt": "Vertical cinematic adventure frame: the same woman traveler in a rust-red coat and cream scarf stands on an almost empty midnight platform holding an olive suitcase as a vintage passenger train arrives with warm glowing windows; its destination board is blank, old station lamps fade into mist, no readable text."},
            {"environment": "forgotten rural platform seen from the train doorway", "visual_prompt": "Vertical cinematic adventure frame: the same traveler steps down from the same vintage train onto an abandoned platform surrounded by overgrown tracks and forgotten buildings, the elderly conductor in a navy uniform waits by the open carriage door, moonlight and carriage lamps contrast, no text."},
            {"environment": "train compartment beneath a warm brass reading lamp", "visual_prompt": "Vertical cinematic adventure frame: the same elderly conductor presents the traveler with a single old paper ticket bearing a small painted image of a childhood garden; the traveler studies it in surprise inside the train compartment, olive suitcase beside her, rain-streaked window and brass lamp visible, no legible writing."},
            {"environment": "overgrown childhood garden beyond the final platform", "visual_prompt": "Vertical cinematic adventure frame: the same traveler steps from the train into a familiar childhood garden with a crooked wooden gate, old fruit tree and flowering path; she holds the olive suitcase and looks toward the remembered place as the same conductor watches from the carriage, first dawn light, no text."}
        ]
    },
    "the-baker-and-the-sunrise": {
        "story_environment": "sleepy small-town bakery and its adjoining cobbled street beneath a night sky that has not turned to morning",
        "story_cast": ["baker", "delivery robot"],
        "visual_bible": {
            "style": "warm whimsical storybook 3D illustration, tactile bread and bakery details, deep indigo night contrasted with golden sunrise light, vertical composition",
            "characters": {
                "baker": "one middle-aged baker with warm brown skin, thick dark moustache, cream apron over a pale-blue shirt and flour-dusted sleeves; same appearance in every scene",
                "delivery robot": "one small rounded brass-and-cream delivery robot with two glowing blue eyes, short tracked feet and a glass jar compartment; identical proportions throughout"
            },
            "continuity": "The same bakery counter, oven, front window and cobbled street recur; the glowing sunrise jar is handled carefully and its golden light spreads outward from the shop."
        },
        "scenes": [
            {"environment": "bakery front window before dawn", "visual_prompt": "Vertical whimsical 3D storybook frame: the same moustached baker in a cream apron opens the bakery door and looks up at a town still trapped in deep midnight darkness; warm ovens glow behind him, empty cobbled street and dark clock faces visible outside, no text."},
            {"environment": "bakery counter beside the warm oven", "visual_prompt": "Vertical whimsical 3D storybook frame: the same small brass-and-cream delivery robot stands on the bakery counter presenting a sealed glass jar filled with swirling golden light; the same baker leans forward in astonishment, bread racks and warm oven glow behind, no label or readable text."},
            {"environment": "bakery doorway opening onto the town street", "visual_prompt": "Vertical whimsical 3D storybook frame: the same baker carefully opens the glowing jar at the bakery doorway as a ribbon of golden sunrise light spills across the cobblestones and climbs the dark shopfronts; the same little robot stands beside him, nearby clocks begin to glow, no text."},
            {"environment": "town square outside the bakery at artificial sunrise", "visual_prompt": "Vertical whimsical 3D storybook frame: the same baker shares warm fresh bread with neighbors gathered in the now golden town square, the small brass-and-cream robot beside the bakery door; rooftops and windows glow with the first morning light, joyful but grounded scene, no text."}
        ]
    },
    "the-cat-and-the-clocktower": {
        "story_environment": "quiet old town square, towering mechanical clocktower and an intricate gear chamber behind its clock face",
        "story_cast": ["cat", "small bird"],
        "visual_bible": {
            "style": "cinematic animal-adventure storybook illustration, expressive but natural animal anatomy, rich copper gears, moonlit stone and warm dawn highlights, vertical composition",
            "characters": {
                "cat": "one small charcoal-grey cat with a white chin, white front paws and a narrow teal collar with a brass bell; same markings and proportions in every scene",
                "small bird": "one tiny golden-brown songbird with a pale cream chest and short dark tail feathers; consistent size and coloring"
            },
            "continuity": "The same stone clocktower and brass gear mechanism anchor all scenes; the bird is safely trapped between two large gears until the cat frees it, after which the clock resumes."
        },
        "scenes": [
            {"environment": "town square beneath the stopped clocktower", "visual_prompt": "Vertical cinematic animal-adventure frame: the same charcoal-grey cat with white paws and teal collar looks up at the enormous clocktower as every visible clock hand remains frozen at midnight; quiet empty square, moonlit stonework and dark clock face, no text."},
            {"environment": "spiral staircase inside the clocktower", "visual_prompt": "Vertical cinematic animal-adventure frame: the same cat climbs a narrow spiral staircase inside the clocktower, passing exposed brass gears, hanging pendulums and scattered old feathers; the teal collar and white paws remain clearly visible, dramatic shaft of moonlight, no text."},
            {"environment": "main gear chamber behind the clock face", "visual_prompt": "Vertical cinematic animal-adventure frame: the same cat carefully reaches toward a tiny golden-brown bird safely caught between two large stationary brass gears; the cat uses one white paw to make space without touching the bird, intricate clock mechanism fills the chamber, no text."},
            {"environment": "clocktower balcony overlooking the waking town", "visual_prompt": "Vertical cinematic animal-adventure frame: the same cat and freed golden-brown bird stand safely on the clocktower balcony as the great clock begins to move and its bells ring over the waking town; pale sunrise touches rooftops, cat's teal collar and white paws unchanged, no text."}
        ]
    }

}

# Keep additional authored batches modular while preserving one canonical catalog.
from astra_v2.anthology_art_direction_batch_4 import BATCH as _ART_DIRECTION_BATCH_4
AUTHORED_ART_DIRECTION.update(_ART_DIRECTION_BATCH_4)

from astra_v2.anthology_art_direction_batch_5 import BATCH as _ART_DIRECTION_BATCH_5
AUTHORED_ART_DIRECTION.update(_ART_DIRECTION_BATCH_5)

def _plot_fingerprint(beats):
    """Return a stable narration fingerprint, excluding cosmetic scene labels."""
    narration = " ".join(str(beat[1]) for beat in beats).casefold()
    normalized = " ".join(re.sub(r"[^a-z0-9 ]", " ", narration).split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def catalog():
    stories = []
    for key, title, genre_label, answer, beats in PLOTS:
        cid = "rayvan-anthology-" + hashlib.sha256(key.encode()).hexdigest()[:16]
        authored_direction = AUTHORED_ART_DIRECTION.get(key, {})
        directions = authored_direction.get("scenes", ())
        story_metadata = {name: value for name, value in authored_direction.items()
                          if name != "scenes"}
        stories.append({
            "genre": "fiction", "kind": "original_anthology",
            # This flag means the narrative is compatible with the current
            # renderer/publication contract; it does not approve generated art.
            # Scene artwork remains independently review-gated downstream.
            "production_ready": True,
            "art_direction_status": "requires_artwork_review",
            **story_metadata,
            "content_id": cid, "title": title, "plot_fingerprint": _plot_fingerprint(beats), "hook": beats[0][0],
            "question": beats[0][1], "answer": answer, "source": "",
            "keywords": ["original fiction", genre_label],
            "story_beats": [
                {"headline": h, "speech": speech, "visual": visual,
                 **({"visual_prompt": directions[index]["visual_prompt"],
                     "scene_environment": directions[index]["environment"]}
                    if index < len(directions) else {}),
                 "label": label, "story_beat": role, "sub": "AN ORIGINAL RAYVAN STORY",
                 "duration": 2.1}
                for index, (h, speech, visual, label, role) in enumerate(beats)
            ],
        })
    return stories

from astra_v2.anthology_art_direction_batch_6 import BATCH as _ART_DIRECTION_BATCH_6
AUTHORED_ART_DIRECTION.update(_ART_DIRECTION_BATCH_6)
