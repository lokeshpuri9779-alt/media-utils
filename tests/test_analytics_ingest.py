"""Offline tests for astra_v2.analytics_ingest (exported analytics only).

No network, credentials, rendering, or publishing is involved.
"""
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from astra_v2.analytics_ingest import (
    IngestError, aggregate, ingest, load_export, parse_rows, quality_score,
)

ROOT = Path(__file__).resolve().parents[1]

# Studio-style export: aliased headers, Total row, commas, h:mm:ss duration,
# percent retention, an unknown column that must be ignored.
STUDIO_CSV = """Content,Video title,Genre,Views,Engaged views,Watch time (hours),Average view duration,Average percentage viewed (%),Subscribers,Likes,Shares,Duration,Some unknown column
Total,,,,,,,,,,,,
space1,Black hole basics,space,"1,000",800,12.5,0:00:42,84.0,10,50,5,0:00:50,ignore me
space2,Nebula tour,space,900,700,11.0,0:00:40,80.0,8,40,4,0:00:50,x
space3,Exoplanet hunt,space,800,620,10.0,0:00:39,78.0,6,35,3,0:00:50,x
tech1,Gadget review,tech,1000,400,6.0,0:00:20,40.0,2,20,1,0:00:50,x
tech2,App tips,tech,900,380,5.5,0:00:21,42.0,1,18,1,0:00:50,x
tech3,Phone tricks,tech,800,340,5.0,0:00:19,38.0,1,15,0,0:00:50,x
"""


def rows(*specs):
    """Build raw API-style rows from (video_id, genre, views, retention)."""
    return [{"video_id": vid, "genre": genre, "views": views,
             "averageViewPercentage": retention, "subscribersGained": subs}
            for vid, genre, views, retention, subs in specs]


class IngestParsingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_studio_csv_aliases_total_row_and_weights(self):
        path = self.write("export.csv", STUDIO_CSV)
        result = ingest(path)
        self.assertEqual(result["source"]["rows_in"], 7)
        self.assertEqual(result["source"]["rows_used"], 6)
        self.assertEqual(result["source"]["skipped"],
                         [{"row": 1, "reason": "missing_video_id"}])
        self.assertEqual(result["key"], "genre")
        self.assertEqual(result["mode"], "learn")
        self.assertEqual(result["winner"], "space")
        self.assertEqual(result["evidence"], {"space": 3, "tech": 3})
        self.assertAlmostEqual(sum(result["genre_weights"].values()), 1.0,
                               places=3)
        self.assertGreater(result["genre_weights"]["space"],
                           result["genre_weights"]["tech"])
        # analytics_feedback-compatible per-group selection_weight in 1..2.
        for group in result["groups"].values():
            self.assertGreaterEqual(group["selection_weight"], 1.0)
            self.assertLessEqual(group["selection_weight"], 2.0)
        top = result["ranked_videos"][0]
        self.assertEqual(top["video_id"], "space1")
        self.assertEqual(top["views"], 1000.0)  # comma number parsed
        self.assertEqual(top["avg_view_duration_s"], 42.0)  # h:mm:ss parsed

    def test_json_list_and_api_report_shapes(self):
        data = rows(("a", "space", 500, 80, 5), ("b", "space", 500, 82, 5),
                    ("c", "space", 500, 78, 5))
        path = self.write("export.json", json.dumps(data))
        self.assertEqual(ingest(path)["winner"], "space")

        api = {"columnHeaders": [{"name": "video"}, {"name": "genre"},
                                 {"name": "views"},
                                 {"name": "averageViewPercentage"}],
               "rows": [["a", "tech", 500, 70], ["b", "tech", 500, 72],
                        ["c", "tech", 500, 68]]}
        path = self.write("api.json", json.dumps(api))
        result = ingest(path)
        self.assertEqual(result["winner"], "tech")
        self.assertEqual(result["source"]["rows_used"], 3)

    def test_header_aliases_and_fraction_retention(self):
        raw = [{"Video ID": "a", "creative_format": "quiz", "view_count": "2K",
                "retention": 0.85, "subs_gained": 3},
               {"Video ID": "b", "creative_format": "quiz", "view_count": 900,
                "retention": "80%", "subs_gained": 2},
               {"Video ID": "c", "creative_format": "quiz", "view_count": 800,
                "retention": 75, "subs_gained": 1}]
        videos, _ = parse_rows(raw)
        self.assertEqual([v.retention_pct for v in videos], [85.0, 80.0, 75.0])
        self.assertEqual(videos[0].views, 2000.0)
        result = aggregate(videos)  # no genre column -> format is the key
        self.assertEqual(result["key"], "format")
        self.assertEqual(result["winner"], "quiz")

    def test_retention_derived_from_avd_and_duration(self):
        raw = [{"video_id": "a", "genre": "space", "views": 500,
                "averageViewDuration": 30, "duration": 60},
               {"video_id": "b", "genre": "space", "views": 500,
                "averageViewDuration": "0:00:36", "duration": "0:01:00"},
               {"video_id": "c", "genre": "space", "views": 500,
                "averageViewDuration": 45}]  # no duration -> 60s proxy
        videos, _ = parse_rows(raw)
        self.assertEqual([v.retention_pct for v in videos], [50.0, 60.0, 75.0])
        self.assertEqual([v.retention_source for v in videos],
                         ["derived_avd_duration", "derived_avd_duration",
                          "avd_proxy_60s"])

    def test_missing_required_columns_fail_closed(self):
        for raw in ([{"video_id": "a", "genre": "space", "retention": 80}],
                    [{"genre": "space", "views": 100, "retention": 80}],
                    [{"video_id": "a", "genre": "space", "views": 100}]):
            with self.assertRaises(IngestError):
                parse_rows(raw)

    def test_malformed_rows_skip_counted_or_strict(self):
        raw = rows(("a", "space", 500, 80, 0), ("b", "space", 500, 80, 0),
                   ("c", "space", 500, 80, 0))
        raw += [{"video_id": "bad", "genre": "space", "views": "lots",
                 "averageViewPercentage": 80},
                {"video_id": "zero", "genre": "space", "views": 0,
                 "averageViewPercentage": 80},
                {"video_id": "noret", "genre": "space", "views": 500}]
        videos, report = parse_rows(raw)
        self.assertEqual(len(videos), 3)
        self.assertEqual([s["reason"] for s in report["skipped"]],
                         ["missing_or_invalid_views",
                          "zero_views_no_evidence", "missing_retention_signal"])
        with self.assertRaises(IngestError):
            parse_rows(raw, strict=True)
        with self.assertRaises(IngestError):  # nothing usable at all
            parse_rows(raw[3:])

    def test_duplicates_keep_most_views_and_exclusions(self):
        raw = rows(("a", "space", 100, 50, 0), ("a", "space", 900, 80, 0),
                   ("b", "space", 500, 80, 0), ("c", "space", 500, 80, 0),
                   ("owner-test", "space", 5000, 99, 0))
        videos, report = parse_rows(raw, exclude_ids={"owner-test"})
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(report["excluded"], 1)
        kept = {v.video_id: v for v in videos}
        self.assertEqual(kept["a"].views, 900.0)
        self.assertNotIn("owner-test", kept)


class AggregationTests(unittest.TestCase):
    def test_shrinkage_math_and_viral_video_cannot_dominate(self):
        # One huge viral video in "viral" vs three solid videos in "steady".
        raw = rows(("v1", "viral", 1_000_000, 95, 0),
                   ("s1", "steady", 1000, 80, 0), ("s2", "steady", 1000, 80, 0),
                   ("s3", "steady", 1000, 80, 0),
                   ("t1", "tech", 1000, 40, 0), ("t2", "tech", 1000, 40, 0),
                   ("t3", "tech", 1000, 40, 0))
        videos, _ = parse_rows(raw)
        result = aggregate(videos, prior_strength=10.0)
        # Independent recomputation of the documented formula.
        evidence = videos
        global_mean = (sum(math.log1p(v.views) * v.quality_score
                           for v in evidence)
                       / sum(math.log1p(v.views) for v in evidence))
        self.assertAlmostEqual(result["global"]["weighted_mean_score"],
                               round(global_mean, 3), places=3)
        w = math.log1p(1000)
        expected_steady = (3 * w * 80 + 10 * global_mean) / (3 * w + 10)
        self.assertAlmostEqual(result["groups"]["steady"]["shrunk_score"],
                               round(expected_steady, 3), places=3)
        # Shrunk toward global mean, i.e. below its raw mean of 80 here
        # only if global < 80; and viral's single video earns no weight.
        self.assertLess(result["groups"]["viral"]["shrunk_score"], 95.0)
        self.assertFalse(result["groups"]["viral"]["eligible"])
        self.assertNotIn("viral", result["genre_weights"])
        self.assertEqual(result["winner"], "steady")

    def test_min_sample_guard_explore_mode(self):
        raw = rows(("a", "space", 500, 90, 0), ("b", "space", 500, 90, 0),
                   ("c", "tech", 10, 90, 0), ("d", "tech", 10, 90, 0),
                   ("e", "tech", 10, 90, 0))
        videos, _ = parse_rows(raw)
        result = aggregate(videos)
        self.assertEqual(result["mode"], "explore")
        self.assertEqual(result["genre_weights"], {})
        self.assertIsNone(result["winner"])
        self.assertIn("only 2 evidence", result["groups"]["space"]
                      ["ineligible_reason"])
        # tech videos are below the 25-view evidence floor entirely.
        self.assertEqual(result["groups"]["tech"]["eligible_videos"], 0)
        self.assertEqual(result["global"]["below_min_views"], 3)
        # Explicitly lowering the guard is the caller's documented choice.
        lowered = aggregate(videos, min_videos=2, min_views_per_video=5,
                            min_group_views=20)
        self.assertEqual(lowered["mode"], "learn")
        self.assertEqual(set(lowered["genre_weights"]), {"space", "tech"})

    def test_configurable_and_composite_key(self):
        raw = [{"video_id": str(i), "genre": "space", "hook": hook,
                "views": 500, "averageViewPercentage": retention}
               for i, (hook, retention) in enumerate(
                   [("question", 85)] * 3 + [("statement", 45)] * 3)]
        videos, _ = parse_rows(raw)
        by_hook = aggregate(videos, key="hook")
        self.assertEqual(by_hook["winner"], "question")
        composite = aggregate(videos, key="genre,hook")
        self.assertEqual(composite["winner"], "space|question")
        with self.assertRaises(IngestError):
            aggregate(videos, key="nonexistent_column")

    def test_quality_score_retention_first_bounded_bonuses(self):
        videos, _ = parse_rows([{
            "video_id": "a", "genre": "space", "views": 100,
            "averageViewPercentage": 130,  # Shorts loops can exceed 100
            "likes": 100, "shares": 100, "subscribersGained": 100,
            "engaged_views": 100}])
        # 100 capped retention + 12 + 10 + 18 + 8 capped bonuses.
        self.assertEqual(quality_score(videos[0]), 148.0)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "astra_v2.analytics_ingest", *args],
            cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_cli_smoke_writes_weights_json(self):
        export = self.dir / "export.csv"
        export.write_text(STUDIO_CSV, encoding="utf-8")
        out = self.dir / "weights.json"
        proc = self.run_cli(str(export), "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["winner"], "space")
        self.assertIn("genre_weights", result)

    def test_cli_stdout_and_exclude_file(self):
        export = self.dir / "export.csv"
        export.write_text(STUDIO_CSV, encoding="utf-8")
        policy = self.dir / "learning_policy.json"
        policy.write_text(json.dumps(
            {"excluded_video_ids": ["space1", "space2", "space3"]}),
            encoding="utf-8")
        proc = self.run_cli(str(export), "--exclude-file", str(policy))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["source"]["excluded"], 3)
        self.assertEqual(result["winner"], "tech")

    def test_cli_fail_closed_writes_no_output(self):
        export = self.dir / "bad.csv"
        export.write_text("video_id,genre\na,space\n", encoding="utf-8")
        out = self.dir / "weights.json"
        proc = self.run_cli(str(export), "--out", str(out))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("missing required", proc.stderr)
        self.assertFalse(out.exists())

    def test_performance_join_supplies_genre(self):
        # Raw Studio export: no genre column at all.
        export = self.dir / "studio.csv"
        export.write_text(
            "Content,Views,Average percentage viewed (%)\n"
            "s1,1000,84\ns2,900,80\ns3,800,78\n"
            "t1,1000,40\nt2,900,42\nt3,800,38\n", encoding="utf-8")
        with self.assertRaises(IngestError):
            ingest(export)
        performance = self.dir / "performance.json"
        performance.write_text(json.dumps({"videos": {
            **{f"s{i}": {"genre": "space"} for i in (1, 2, 3)},
            **{f"t{i}": {"genre": "tech", "creative_format": "quiz"}
               for i in (1, 2, 3)}}}), encoding="utf-8")
        result = ingest(export, performance_path=performance)
        self.assertEqual(result["winner"], "space")
        self.assertEqual(
            result["source"]["metadata_filled_from_performance"], 6)
        proc = self.run_cli(str(export), "--performance", str(performance),
                            "--key", "format")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        by_format = json.loads(proc.stdout)
        # Space rows have no format: ungrouped, never a winning "unknown".
        self.assertEqual(by_format["global"]["ungrouped_videos"], 3)
        self.assertEqual(by_format["winner"], "quiz")
        self.assertNotIn("unknown", by_format["groups"])

    def test_load_export_rejects_bad_json(self):
        path = self.dir / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(IngestError):
            load_export(path)


if __name__ == "__main__":
    unittest.main()
