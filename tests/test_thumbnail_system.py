import unittest

from astra_v2.thumbnail_system import (
    Packaging, contrast_ratio, hook_variants, packaging_qa, render_thumbnail,
    score_hook, score_title, thumbnail_text_ok, thumbnail_variants,
)
from astra_v2.content_portfolio import PILLARS


class TitleTests(unittest.TestCase):
    def test_good_title_passes(self):
        r = score_title("He wished for gold coins Part 1", part=1)
        self.assertTrue(r["pass"], r)

    def test_part_not_last_penalised(self):
        r = score_title("Part 1 he wished for gold coins today")
        self.assertIn("part_number_not_last", r["issues"])

    def test_question_and_clickbait_penalised(self):
        r = score_title("You won't believe this shocking wish?")
        self.assertFalse(r["pass"])


class HookTests(unittest.TestCase):
    def test_every_pillar_has_scored_variants(self):
        for p in PILLARS:
            vs = hook_variants(p["id"])
            self.assertEqual(len(vs), 3, p["id"])
            self.assertTrue(all(v["publisher_eligible"] is False for v in vs))
            self.assertGreaterEqual(vs[0]["score"], vs[-1]["score"])

    def test_intro_greeting_fails(self):
        self.assertFalse(score_hook("Welcome guys in this video today")["pass"])


class ThumbnailTests(unittest.TestCase):
    def test_text_rule(self):
        self.assertTrue(thumbnail_text_ok("GOLD TURNED LEAVES"))
        self.assertFalse(thumbnail_text_ok("one two three four five"))

    def test_render_sizes_and_determinism(self):
        a = render_thumbnail("GOLD TURNED LEAVES", fmt="shorts")
        b = render_thumbnail("GOLD TURNED LEAVES", fmt="shorts")
        self.assertEqual(a.size, (1080, 1920))
        self.assertEqual(a.tobytes(), b.tobytes())
        self.assertEqual(render_thumbnail("WISH BACKWARDS", character="dadi",
                                          fmt="long").size, (1280, 720))

    def test_variants_distinct(self):
        vs = thumbnail_variants("GOLD TURNED LEAVES")
        self.assertEqual(len({v["image"].tobytes() for v in vs}), 3)

    def test_contrast(self):
        self.assertGreater(contrast_ratio((255, 255, 255), (0, 0, 0)), 20)


class PackagingTests(unittest.TestCase):
    def test_coherent_package_passes(self):
        r = packaging_qa(Packaging(
            title="He wished for gold coins Part 1",
            thumbnail_text="GOLD TURNED LEAVES",
            hook="This tree grants wishes backwards. He wished for gold.",
            payoff="The gold coins turned into leaves at dawn.",
            part=1))
        self.assertTrue(r["pass"], r)
        self.assertFalse(r["publisher_eligible"])

    def test_clickbait_mismatch_fails(self):
        r = packaging_qa(Packaging(
            title="Free money secret revealed today now",
            thumbnail_text="FREE MONEY NOW",
            hook="Kalu wished for gold under the banyan tree.",
            payoff="Coins became leaves."))
        self.assertFalse(r["pass"])
        self.assertTrue(any("clickbait" in i or "title:" in i
                            for i in r["issues"]))


if __name__ == "__main__":
    unittest.main()


class PaletteV2Tests(unittest.TestCase):
    def test_all_palettes_pass_contrast_floors(self):
        from astra_v2.thumbnail_system import palette_report
        for name, r in palette_report().items():
            self.assertTrue(r["pass"], (name, r))
            self.assertGreaterEqual(r["text_on_bg"], 4.5, name)
            self.assertGreaterEqual(r["crow_on_halo"], 7, name)

    def test_colour_scripts_cover_emotions(self):
        from astra_v2.thumbnail_system import COLOUR_SCRIPTS, EMOTION_PALETTE, PALETTES
        for script in COLOUR_SCRIPTS.values():
            self.assertIn(script["palette"], PALETTES)
        for pal in EMOTION_PALETTE.values():
            self.assertIn(pal, PALETTES)

    def test_identity_colours_fixed_across_palettes(self):
        from astra_v2.thumbnail_system import PALETTES
        for key in ("skin", "dupatta", "crow", "beak", "feather"):
            self.assertEqual(len({p[key] for p in PALETTES.values()}), 1, key)
