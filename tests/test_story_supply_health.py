import unittest

from astra_v2.free_story_engine import catalog as free_catalog
from astra_v2.story_supply_health import supply_report


def story(cid, title, ready=True, kind="authored_causal_story"):
    return {"content_id": cid, "title": title, "kind": kind,
            "production_ready": ready,
            "story_beats": [{"speech": "A fox found a bell beside the river.",
                             "visual": "fox"}]}


class SupplyHealthTests(unittest.TestCase):
    def test_breakdown_by_reason(self):
        report = supply_report({
            "authored": [story("a", "Alpha"), story("b", "Beta")],
            "drafts": [story("c", "Gamma", ready=False,
                             kind="unreviewed_causal_draft")],
        }, excluded_ids={"b"})
        self.assertEqual(report["eligible"], 1)
        self.assertEqual(report["status"], "critical")
        self.assertEqual(report["action"], "replenish_authored_batch_now")
        self.assertEqual(
            report["totals"]["not_ready:unreviewed_causal_draft"], 1)
        self.assertEqual(report["totals"]["seen"], 1)
        self.assertFalse(report["publisher_eligible"])

    def test_healthy_pool(self):
        report = supply_report(
            {"authored": [story(f"id{i}", f"Title {i}") for i in range(20)]})
        self.assertEqual(report["status"], "healthy")
        self.assertEqual(report["eligible"], 20)

    def test_free_catalog_human_arcs_stay_not_ready(self):
        # signal-seed/moon-door/ship-clock have human protagonists, which
        # the directed-icon renderer does not support; they must stay
        # not_ready until verified scene artwork exists. Only the four
        # animal arcs are production-ready.
        stories = free_catalog()
        self.assertEqual(len(stories), 7)
        self.assertEqual(
            sum(1 for s in stories if s["production_ready"]), 4)


class SupplyBatchTests(unittest.TestCase):
    def test_jan2027_batch_enters_approved_supply(self):
        from astra_v2.authored_batch_supply_jan2027 import PLOTS
        from astra_v2.production_story_gate import (
            approved_authored_candidates)
        from astra_v2.story_forge import catalog as forge_catalog
        self.assertEqual(len(PLOTS), 24)
        titles = {row[1] for row in PLOTS}
        approved = approved_authored_candidates(
            forge_catalog(set(), set(), limit=2048))
        approved_titles = {s["title"] for s in approved}
        self.assertTrue(titles <= approved_titles)


if __name__ == "__main__":
    unittest.main()
