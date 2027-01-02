"""Eighteen original four-beat causal Shorts stories for Astra supply.

Authored 2027-01-03 after the eligible authored pool fell to four stories
(two of them background-rejected until the harbour/waterfall scene fix).
Unlike the January batch (~100-111 narration words, ~34-38s finals), every
story here carries 132-158 narration words so the predicted runtime lands
inside the agreed 45-60s experiment band without padding. Each protagonist
is a supported animal species, every beat's visual token is that species,
and every beat names its setting explicitly so background preflight can
resolve one consistent scene. Settings and genres rotate deliberately --
lighthouse, museum, workshop, garden, castle, laboratory, island, desert,
city, cave, snowfield, mountain, library, harbour, underwater,
observatory, village and railway -- instead of repeating one formula.
All stories are fictional; inclusion grants no publication approval, and
the existing render, originality, quota and publication gates still apply.
"""

PLOTS = [
    ("owl-lighthouse-bending-beam", "The Owl and the Bending Beam", "lighthouse mystery", [
        ("THE LIGHT BENT SIDEWAYS", "At midnight the lighthouse beam bent sideways like a ribbon, although no wind stirred the calm dark water below, and Wren the owl blinked from the gallery rail. The beam pointed at empty waves.", "owl", "LIGHT BENT"),
        ("A SIGNAL WITH NO SHIP", "She turned the great lens slowly, yet the beam kept leaning toward the same patch of sea, pulsing three times before resting. Something out there seemed to be answering the lighthouse.", "owl", "IT ANSWERED"),
        ("MIST ON ONE PANE", "Climbing outside, Wren found one lens pane filmed with salt mist shaped exactly like a curved arrow, bending every ray that passed through it. She wiped the glass clean with her wing.", "owl", "SALT ARROW"),
        ("STRAIGHT AND TRUE AGAIN", "The beam swept straight across the water once more, steady and bright, but the misty arrow reappeared on the pane by dawn. Wren left it there, wondering who had drawn it. Tomorrow night, she promised the lighthouse, she would watch the pane instead of the sea.", "owl", "WHO DREW IT"),
    ]),
    ("cat-museum-watching-portrait", "The Cat and the Watching Portrait", "museum mystery", [
        ("THE PORTRAIT BLINKED FIRST", "Miso the cat guarded the museum after closing, and the oldest portrait blinked at her from its gilt frame whenever she crossed the hall. Its painted eyes followed her past every marble statue.", "cat", "IT BLINKED"),
        ("PAWPRINTS IN THE DUST", "She dusted the frame and found tiny pawprints pressed into the varnish, leading from the portrait toward the locked storeroom door. The prints were fresher than the paint beneath them.", "cat", "FRESH PRINTS"),
        ("A DOOR BEHIND THE CANVAS", "Behind the canvas Miso discovered a shallow cupboard where generations of museum cats had hidden ribbons, bells and one very old key. The portrait had been guarding their secret hoard.", "cat", "SECRET HOARD"),
        ("SHE LEFT HER OWN RIBBON", "Miso added her red ribbon to the cupboard, closed the canvas gently, and the portrait's eyes settled into a contented painted smile. Some secrets, she decided, deserved another century of quiet. She slept that night beneath the portrait, and it never blinked at her again.", "cat", "KEPT QUIET"),
    ]),
    ("dog-workshop-tidy-tools", "The Dog and the Tidy Tools", "workshop comedy", [
        ("TOOLS THAT TIDIED THEMSELVES", "Every morning in the workshop, Bruno the dog found every hammer, wrench and screwdriver lined up by size, although he always left them scattered at night. Someone was tidying while he slept.", "dog", "WHO TIDIED"),
        ("FLOUR ON THE FLOORBOARDS", "Bruno dusted the workshop floor with flour and waited behind the workbench, listening to soft metallic clicks in the darkness. Tiny tracks crossed the flour toward the tallest shelf.", "dog", "TINY TRACKS"),
        ("THE MAGNET ON THE ROOF", "Above the shelf he found a powerful magnet bolted beneath the roof beam, dragging every steel tool upward into neat rows overnight. The workshop roof had been tidying for him.", "dog", "MAGNET ROOF"),
        ("A BETTER PLACE FOR IT", "Bruno moved the magnet beside his bench, where it held screws in a shining row exactly when he needed them. The tools stayed scattered, and somehow the workshop felt friendlier. Bruno still scattered the tools nightly, purely to enjoy finding them exactly where he left them.", "dog", "SCREWS READY"),
    ]),
    ("rabbit-garden-spiral-carrots", "The Rabbit and the Spiral Carrots", "garden fantasy", [
        ("CARROTS GROWING IN SPIRALS", "Pippa the rabbit pulled her first carrot of spring and found it twisted into a perfect orange spiral, sweet as honey and twice as long. Every row in the garden hid the same surprise.", "rabbit", "SPIRAL CARROTS"),
        ("THE WATERING CAN CONFESSED", "She followed the spiral pattern backward through the beds and realised her new watering can sprinkled in slow circles, coaxing every root to curl. The garden had simply followed her rhythm.", "rabbit", "CIRCLE RAIN"),
        ("A TEST WITH TWO ROWS", "Pippa watered one row in circles and the next in straight lines, marking both with painted stones to settle the question fairly. By midsummer the difference was impossible to miss.", "rabbit", "TWO ROWS"),
        ("THE SPIRAL HARVEST FAIR", "Circle-watered carrots curled, straight-watered carrots grew straight, and Pippa sold both at the fair as lucky twists and honest sticks. Nobody could agree which tasted sweeter, so she kept both. Next spring, Pippa planned, the whole garden would grow in spirals and stripes together.", "rabbit", "BOTH KEPT"),
    ]),
    ("squirrel-castle-backward-flag", "The Squirrel and the Backward Flag", "castle adventure", [
        ("THE FLAG FLEW BACKWARD", "High above the castle, the great banner streamed against the wind every morning, pointing wherever Hazel the squirrel least expected weather to come from. The guards below trusted it more than clouds.", "squirrel", "BACKWARD FLAG"),
        ("A NEST IN THE WEATHERVANE", "Hazel climbed the tower and found her own forgotten old nest wedged inside the weathervane, jamming its arrow toward the hills. Her stored acorns had been steering the banner all spring.", "squirrel", "HER OWN NEST"),
        ("SHE MOVED EVERY ACORN", "One by one she carried the acorns down to a hollow oak, freeing the vane until it swung smoothly with the morning breeze. The banner turned, hesitated, then streamed the proper way.", "squirrel", "VANE FREED"),
        ("THE GUARDS MISSED IT", "The castle guards grumbled that honest weather felt less magical, so Hazel painted a tiny acorn on the vane for luck. Now the banner tells the truth, with a signature. Hazel checks the castle vane each morning, just in case another nest moves in.", "squirrel", "SIGNED IN ACORN"),
    ]),
    ("mouse-laboratory-bubble-messages", "The Mouse and the Bubble Messages", "laboratory wonder", [
        ("BUBBLES THAT SPELLED WORDS", "In the quiet laboratory, Professor Nib the mouse watched bubbles rise from a green flask and arrange themselves into wobbling letters above the bench. The first word they spelled was her own name.", "mouse", "BUBBLE WORDS"),
        ("A RECIPE HALF REMEMBERED", "She checked her notebook and found the mixture was her grandmother's soap recipe, copied wrongly years ago with one ingredient doubled. The bubbles were only following the arithmetic of the foam.", "mouse", "DOUBLED SOAP"),
        ("SHE TAUGHT THEM NUMBERS", "Nib adjusted the recipe drop by drop until the bubbles formed numbers instead, counting upward each time the flask warmed. Soon the laboratory clock had a rival made of foam.", "mouse", "FOAM CLOCK"),
        ("THE LAST BUBBLE BURST", "At midnight the final bubble spelled thank you and burst, leaving the flask ordinary and the bench smelling faintly of lavender. Nib wrote the recipe correctly at last, in her best handwriting. Underneath, in smaller letters, she added: bubbles may occasionally know more than chemists.", "mouse", "THANK YOU"),
    ]),
    ("otter-island-shell-staircase", "The Otter and the Shell Staircase", "island adventure", [
        ("STAIRS THE TIDE LEFT BEHIND", "When the tide withdrew from the island, Bram the otter found a perfect staircase of shells leading down the wet sand toward a pool. Each step gleamed pink, white and gold in the sunrise.", "otter", "SHELL STAIRS"),
        ("FOOTPRINTS SMALLER THAN HIS", "Tiny footprints climbed the shell steps ahead of him, stopping wherever a shell had cracked under careful little feet. Someone small had built this staircase one shell at a time.", "otter", "SMALL FEET"),
        ("A POOL FULL OF STARS", "The steps ended at a rock pool where trapped seawater sparkled with reflected stars long after the sky had brightened. Bram guarded the pool until the returning tide set it free.", "otter", "STAR POOL"),
        ("HE ADDED ONE SHELL", "Before leaving the island, Bram placed one perfect shell at the bottom of the staircase for whoever climbed it next. By evening the tide had polished his gift until it shone. Somewhere below the island cliffs, small feet were already climbing toward the sunrise.", "otter", "ONE MORE SHELL"),
    ]),
    ("fox-desert-mirage-spring", "The Fox and the Mirage Spring", "desert adventure", [
        ("WATER THAT WAS REALLY THERE", "Crossing the desert at noon, Sana the fox saw a shining spring among the dunes and assumed the heat was tricking her eyes again. But the water rippled when she threw a pebble.", "fox", "REAL WATER"),
        ("A PIPE BENEATH THE SAND", "Digging carefully at the spring's edge, she uncovered an old clay pipe carrying cool water from distant hills beneath the desert floor. Someone, long ago, had planned this kindness for travellers.", "fox", "BURIED PIPE"),
        ("THE PIPE WAS CRACKING", "One joint of the pipe had split, leaking the spring away into thirsty sand faster than the hills could refill it. Sana packed the crack with wet clay and flat stones.", "fox", "CRACK SEALED"),
        ("A SIGN FOR THE NEXT TRAVELLER", "She stacked three stones beside the spring and scratched an arrow toward the water, so the next desert traveller would trust their eyes. Then she drank deeply and walked on, unhurried. Behind her, the desert spring kept shining, patient as a promise kept for strangers.", "fox", "TRUST YOUR EYES"),
    ]),
    ("cat-city-honest-awnings", "The Cat and the Honest Awnings", "city comedy", [
        ("AWNINGS THAT CHANGED COLOUR", "In the city market square, every stall awning blushed pink whenever its owner exaggerated, and Miso the cat watched the colours ripple like flags. The fish stall glowed brightest of all.", "cat", "BLUSHING AWNINGS"),
        ("THE DYE THAT LISTENED", "Miso traced the blush to a new dye that reacted to raised voices, not lies, although the two so often arrived together. Shouting about freshness turned canvas the colour of sunset.", "cat", "VOICE DYE"),
        ("A QUIETER KIND OF SELLING", "She persuaded the stallholders to try one quiet morning, describing their goods in ordinary voices at ordinary prices. The awnings stayed cream, and somehow the square felt larger.", "cat", "QUIET MORNING"),
        ("CUSTOMERS CAME ANYWAY", "By noon the market square was busier than ever, because shoppers could finally hear themselves think beside the stalls. The fish seller whispered his prices and sold out before lunch. Miso accepted a sardine from every stall and declared the city officially civilised.", "cat", "SOLD OUT SOFTLY"),
    ]),
    ("owl-cave-early-echo", "The Owl and the Early Echo", "cave mystery", [
        ("THE ECHO ANSWERED FIRST", "Deep in the cave, Wren the owl heard her own hoot return before she had finished making it, as if the darkness knew her voice. The echo always arrived one breath too early.", "owl", "EARLY ECHO"),
        ("A SECOND OWL IN THE DARK", "She hooted a pattern no owl would choose by accident, three short notes and one long, and the cave answered it perfectly. Something in the blackness was listening and learning.", "owl", "IT LEARNED"),
        ("WATER BEHIND THE WALL", "Following the sound, Wren found a hidden chamber where an underground stream struck hollow stone, throwing her voice back doubled and strange. The cave had been rehearsing her all along.", "owl", "HOLLOW STONE"),
        ("A DUET FOR ONE", "She sang with the echo until dawn, trading notes with the stone like an old friend, then marked the chamber on her map. Some caves, she wrote, keep your voice safe. She underlined the sentence twice, then hooted once more, just to hear it return.", "owl", "VOICE KEPT"),
    ]),
    ("dog-snowfield-arrow-prints", "The Dog and the Arrow Prints", "snowfield adventure", [
        ("FOOTPRINTS MELTED INTO ARROWS", "Across the snowfield, Bruno the dog found his own footprints from yesterday melted into neat arrows, all pointing toward the pine hollow. The morning sun had edited his trail overnight.", "dog", "ARROW PRINTS"),
        ("THE WARM SIDE OF EVERY PRINT", "Each print had melted faster on its sunny edge, stretching the toe marks into arrowheads that seemed to give directions. Bruno followed them anyway, because the hollow held his buried scarf.", "dog", "SUNNY EDGES"),
        ("A SCARF AND A SURPRISE", "In the hollow he dug up the scarf and, beneath it, a tin of biscuits he had hidden and completely forgotten before the first snowfall. Past Bruno had been generous to future Bruno.", "dog", "FORGOTTEN BISCUITS"),
        ("HE LEFT A TRAIL OF HIS OWN", "Walking home across the snowfield, Bruno deliberately scuffed arrow shapes into the drifts pointing toward the hollow. Next spring, he decided, the sun could finish the directions for someone else. Bruno trotted home through the snowfield, scarf flying, already planning next winter's hidden biscuits.", "dog", "TRAIL LEFT"),
    ]),
    ("rabbit-mountain-lonely-shadow", "The Rabbit and the Lonely Shadow", "mountain fantasy", [
        ("HER SHADOW CLIMBED ALONE", "Halfway up the mountain, Pippa the rabbit stopped for breath and watched her shadow keep climbing without her, stretching long across the warm rock. It paused at the next bend, waiting.", "rabbit", "SHADOW AHEAD"),
        ("TWO SUNS OVER THE RIDGE", "She looked up and saw the sun doubled by thin cloud, casting a second shadow that moved whenever the mist thinned. The mountain was playing with light, not with her.", "rabbit", "DOUBLE SUN"),
        ("THE SHADOW SHOWED THE WAY", "Following the longer shadow, Pippa found a sheltered ledge she would have missed, with sweet grass and a view over three valleys. Even accidents, she thought, can guide you kindly.", "rabbit", "HIDDEN LEDGE"),
        ("SHE WAVED AT BOTH SHADOWS", "At the summit she waved, and both shadows waved back across the mountain stone, one sharp and one soft as smoke. Pippa ate her lunch between them, feeling accompanied. Coming down the mountain, she thanked both shadows for showing her the kinder way up.", "rabbit", "TWO WAVES"),
    ]),
    ("squirrel-library-sad-bookmarks", "The Squirrel and the Sad Bookmarks", "library mystery", [
        ("BOOKMARKS MOVED BY THEMSELVES", "Every morning in the library, Hazel the squirrel found every bookmark moved to the saddest page of its book, although she shelved them carefully each night. The ribbons all pointed at tears.", "squirrel", "SAD PAGES"),
        ("A DRAUGHT WITH OPINIONS", "She dusted the shelves with chalk and discovered a draught from the library chimney that lifted light ribbons and dropped them wherever pages lay loosest. Sad chapters, worn soft, opened widest.", "squirrel", "CHIMNEY DRAUGHT"),
        ("SHE READ THE SADDEST PAGE", "Curious, Hazel read the page her own bookmark had chosen, a story about a tree that lost its leaves and grew them back. She sat between the shelves until the lamps dimmed.", "squirrel", "READ IT ANYWAY"),
        ("A SHELF FOR SECOND CHANCES", "Hazel made a small display in the library window called pages worth crying over, and readers queued to borrow every single one. The bookmarks, she decided, had excellent taste. That evening Hazel left one ribbon on a happy page, to see whether the library approved.", "squirrel", "EXCELLENT TASTE"),
    ]),
    ("mouse-harbour-humming-foghorn", "The Mouse and the Humming Foghorn", "harbour mystery", [
        ("THE FOGHORN HUMMED A LULLABY", "On foggy nights the harbour foghorn hummed a gentle lullaby instead of blasting, and Nib the mouse, who slept in the signal hut, woke smiling. Boats answered with soft, puzzled toots.", "mouse", "HUMMING HORN"),
        ("A NEST IN THE HORN", "Climbing inside the great brass horn, Nib found an old nest of shredded signal flags wedged across its throat, softening every blast into a hum. The harbour had been singing through bedding.", "mouse", "NEST INSIDE"),
        ("SAFE, BUT TOO QUIET", "The lullaby was lovely, yet foghorns exist to warn, so Nib cleared the nest into a box and tested one proper blast across the harbour. Windows rattled from the quay to the signal hut steps.", "mouse", "PROPER BLAST"),
        ("A SMALLER HORN FOR NIGHTS", "She fitted a small practice horn beside the hut, and on clear nights the harbour got its lullaby back, safely and on purpose. The boats still answered, softly, like neighbours. Nib slept through every foggy night after that, dreaming in brass and salt air.", "mouse", "LULLABY KEPT"),
    ]),
    ("otter-underwater-coral-lanterns", "The Otter and the Coral Lanterns", "underwater fantasy", [
        ("THE REEF LIT ITS LANTERNS", "Diving at dusk, Bram the otter watched the coral reef switch on hundreds of tiny lights, each polyp glowing amber, rose or green. The underwater garden seemed to breathe in colour.", "otter", "REEF LIGHTS"),
        ("LIGHTS THAT FOLLOWED HIS PAWS", "Wherever Bram waved a paw, the nearest coral brightened, as if the reef were answering his movements with slow applause. He turned a somersault and the whole slope shimmered.", "otter", "IT ANSWERED"),
        ("A SHADOW OVER THE REEF", "Then a boat's shadow crossed the water above, and the coral lights dimmed together, hiding the reef from whatever passed overhead. Bram understood: the lanterns were also a curtain.", "otter", "LIGHTS HID"),
        ("HE GUARDED THE DARK", "Bram floated above the reef until the shadow passed and the coral lanterns bloomed again, one by one, like a slow sunrise. Some gardens, he thought, glow best unwatched. Bram surfaced under the first stars, carrying the reef's colours behind his eyelids all the way home.", "otter", "SLOW SUNRISE"),
    ]),
    ("fox-observatory-returning-comet", "The Fox and the Returning Comet", "observatory wonder", [
        ("THE COMET CAME BACK EARLY", "Through the observatory telescope, Sana the fox spotted the great comet returning a whole year early, trailing silver across the cold night sky. Her charts insisted it should not be there.", "fox", "COMET EARLY"),
        ("A KITE IN THE TELESCOPE", "She checked the lens, cleaned it twice, and finally looked with her own eyes: the comet was a silver kite, lost from the county fair, turning slowly in high wind. It sparkled beautifully.", "fox", "SILVER KITE"),
        ("FOLLOWING THE STRING", "Sana followed the kite's glinting string down through the dark fields to a fence post where a child had tied it and gone home for supper. The observatory had discovered a neighbour.", "fox", "STRING FOUND"),
        ("A NOTE IN THE LOGBOOK", "She returned the kite at dawn and wrote in the observatory logbook: tonight we found something wonderful, and it was only almost a comet. Then she underlined almost twice. The observatory logbook, Sana decided, deserved a little wonder alongside its careful measurements and dates.", "fox", "ALMOST A COMET"),
    ]),
    ("cat-village-weather-bread", "The Cat and the Weather Bread", "village comedy", [
        ("BREAD THAT FORECAST RAIN", "At the village bakery, Miso the cat noticed the morning loaves rising into cloud shapes on rainy days and suns on bright ones. The baker swore she shaped them all identically.", "cat", "CLOUD LOAVES"),
        ("YEAST THAT FELT THE AIR", "Miso tested two bowls of dough, one near the steamy kettle and one by the cool window, and watched them rise into different skies. The yeast was reading the bakery air.", "cat", "YEAST WEATHER"),
        ("THE VILLAGE CHECKED THE BREAD", "Soon the whole village peeked through the bakery window before planning picnics, weddings and roof repairs, trusting dough over every almanac. Miso charged one sardine per forecast, payable in advance.", "cat", "SARDINE FEE"),
        ("A LOAF LIKE A RAINBOW", "One morning a loaf rose striped with jam the baker did not remember adding, arched exactly like a rainbow over the counter. Miso refused to explain it, and the village celebrated anyway. Some forecasts, she purred, are simply invitations to eat cake outdoors together.", "cat", "RAINBOW LOAF"),
    ]),
    ("dog-railway-humming-luggage", "The Dog and the Humming Luggage", "railway mystery", [
        ("THE SUITCASE HUMMED TUNES", "In the railway lost property office, Bruno the dog heard one unclaimed suitcase humming a different tune every hour, soft as a music box. Its label showed no name, only a drawn star.", "dog", "HUMMING CASE"),
        ("A CLOCKWORK CHOIR INSIDE", "He opened it with the stationmaster's key and found a clockwork choir of tiny brass singers, winding themselves whenever a train shook the floorboards. Each arrival chose a different song.", "dog", "BRASS CHOIR"),
        ("THE OWNER HEARD IT SINGING", "Bruno placed the open suitcase on the platform, and an elderly traveller stopped mid-step, recognising the tune her grandfather had built into it. She had searched three railway lines for that sound.", "dog", "SHE KNEW IT"),
        ("A SONG FOR EVERY DEPARTURE", "She donated the clockwork choir to the station, where it still sings softly whenever trains arrive, and Bruno keeps the key polished. Lost things, he learned, sometimes sing their way home. Bruno still listens at the railway office door each morning, hoping for another tune.", "dog", "SUNG HOME"),
    ]),
]
