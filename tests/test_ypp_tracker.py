import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from astra_v2.ypp_tracker import YppInputError, evaluate, format_human

REPO_ROOT = Path(__file__).resolve().parents[1]


def status(**overrides):
    base = {
        "subscribers": 0,
        "shorts_views_90d": 0,
        "as_of": "2027-01-01",
    }
    base.update(overrides)
    return base


class TierThresholdTests(unittest.TestCase):
    def test_fan_funding_met_at_exact_boundary(self):
        report = evaluate(status(subscribers=500, shorts_views_90d=3_000_000))
        self.assertTrue(report["tiers"]["fan_funding"]["met"])
        self.assertTrue(report["fan_funding_ready"])
        self.assertEqual(report["tiers"]["fan_funding"]["progress_pct"], 100.0)

    def test_fan_funding_unmet_just_below_boundary(self):
        report = evaluate(status(subscribers=499, shorts_views_90d=3_000_000))
        self.assertFalse(report["tiers"]["fan_funding"]["met"])
        self.assertEqual(
            report["tiers"]["fan_funding"]["shortfall"]["subscribers"], 1
        )
        report = evaluate(status(subscribers=500, shorts_views_90d=2_999_999))
        self.assertFalse(report["tiers"]["fan_funding"]["met"])
        self.assertEqual(
            report["tiers"]["fan_funding"]["shortfall"]["shorts_views_90d"], 1
        )

    def test_ad_tier_met_at_exact_boundary_pre_feb(self):
        report = evaluate(
            status(subscribers=1_000, shorts_views_90d=10_000_000)
        )
        self.assertTrue(report["tiers"]["ad_pre_feb_2027"]["met"])
        self.assertTrue(report["application_ready"])
        self.assertEqual(report["applicable_ad_tier"], "ad_pre_feb_2027")
        # The higher post-Feb bar is not met by the same numbers.
        self.assertFalse(report["tiers"]["ad_from_feb_2027"]["met"])

    def test_ad_tier_unmet_just_below_boundary(self):
        report = evaluate(
            status(subscribers=999, shorts_views_90d=10_000_000)
        )
        self.assertFalse(report["application_ready"])
        report = evaluate(
            status(subscribers=1_000, shorts_views_90d=9_999_999)
        )
        self.assertFalse(report["application_ready"])
        self.assertEqual(
            report["tiers"]["ad_pre_feb_2027"]["shortfall"][
                "shorts_views_90d"
            ],
            1,
        )

    def test_watch_hours_path_can_satisfy_tier(self):
        report = evaluate(
            status(
                subscribers=1_000,
                shorts_views_90d=0,
                watch_hours_12m=4_000,
            )
        )
        self.assertTrue(report["tiers"]["ad_pre_feb_2027"]["met"])
        self.assertTrue(report["application_ready"])
        # 4,000 hours does not satisfy the 8,000-hour post-Feb bar.
        self.assertFalse(report["tiers"]["ad_from_feb_2027"]["met"])

    def test_missing_watch_hours_is_unmet_not_assumed(self):
        report = evaluate(status(subscribers=1_000, shorts_views_90d=0))
        hours = report["tiers"]["ad_pre_feb_2027"]["watch_hours_12m"]
        self.assertFalse(hours["provided"])
        self.assertFalse(hours["met"])
        self.assertIsNone(hours["shortfall"])
        self.assertFalse(report["application_ready"])

    def test_progress_and_shortfall_math(self):
        report = evaluate(status(subscribers=250, shorts_views_90d=1_500_000))
        fan = report["tiers"]["fan_funding"]
        self.assertEqual(fan["subscribers"]["progress_pct"], 50.0)
        self.assertEqual(fan["shorts_views_90d"]["progress_pct"], 50.0)
        self.assertEqual(fan["progress_pct"], 50.0)
        self.assertEqual(fan["shortfall"]["subscribers"], 250)
        self.assertEqual(fan["shortfall"]["shorts_views_90d"], 1_500_000)

    def test_progress_capped_at_100(self):
        report = evaluate(
            status(subscribers=50_000, shorts_views_90d=99_000_000)
        )
        for tier in report["tiers"].values():
            self.assertEqual(tier["progress_pct"], 100.0)
            self.assertTrue(tier["met"])

    def test_keep_qualifying_monthly(self):
        report = evaluate(status(shorts_views_90d=10_000_000))
        keep = report["keep_qualifying_monthly"]
        self.assertTrue(keep["met"])
        self.assertEqual(keep["shortfall"], 0)
        self.assertEqual(keep["sustained_views_per_day"], 111_112)
        report = evaluate(status(shorts_views_90d=9_000_000))
        self.assertFalse(report["keep_qualifying_monthly"]["met"])
        self.assertEqual(report["keep_qualifying_monthly"]["shortfall"], 1_000_000)


class DateLogicTests(unittest.TestCase):
    def test_days_until_feb_first(self):
        self.assertEqual(evaluate(status())["days_until_2027_02_01"], 31)
        self.assertEqual(
            evaluate(status(as_of="2027-01-31"))["days_until_2027_02_01"], 1
        )
        self.assertEqual(
            evaluate(status(as_of="2027-02-01"))["days_until_2027_02_01"], 0
        )
        self.assertEqual(
            evaluate(status(as_of="2027-02-02"))["days_until_2027_02_01"], -1
        )

    def test_jan_31_still_uses_lower_bar(self):
        report = evaluate(
            status(
                subscribers=1_000,
                shorts_views_90d=10_000_000,
                as_of="2027-01-31",
            )
        )
        self.assertEqual(report["applicable_ad_tier"], "ad_pre_feb_2027")
        self.assertTrue(report["application_ready"])

    def test_feb_first_uses_higher_bar(self):
        report = evaluate(
            status(
                subscribers=1_000,
                shorts_views_90d=10_000_000,
                as_of="2027-02-01",
            )
        )
        self.assertEqual(report["applicable_ad_tier"], "ad_from_feb_2027")
        self.assertFalse(report["application_ready"])
        report = evaluate(
            status(
                subscribers=1_000,
                shorts_views_90d=20_000_000,
                as_of="2027-02-01",
            )
        )
        self.assertTrue(report["application_ready"])

    def test_required_to_10m_window_closed_after_jan_31(self):
        report = evaluate(status(as_of="2027-02-01"))
        self.assertIsNone(
            report["pace"]["required_views_per_day_to_10m_by_2027_01_31"]
        )
        self.assertIsNone(report["pace"]["days_remaining_to_apply_before_feb"])


class PaceMathTests(unittest.TestCase):
    def test_required_views_per_day_to_jan_31(self):
        # 2027-01-22..31 inclusive = 10 days; 1M shortfall -> 100k/day.
        report = evaluate(
            status(shorts_views_90d=9_000_000, as_of="2027-01-22")
        )
        pace = report["pace"]
        self.assertEqual(pace["days_remaining_to_apply_before_feb"], 10)
        self.assertEqual(pace["required_views_per_day_to_10m_by_2027_01_31"], 100_000)

    def test_required_views_per_day_rounds_up(self):
        # On 2027-01-31 one day remains, so the whole shortfall is due.
        report = evaluate(
            status(shorts_views_90d=9_999_999, as_of="2027-01-31")
        )
        self.assertEqual(
            report["pace"]["required_views_per_day_to_10m_by_2027_01_31"], 1
        )
        # 20M bar: 11M shortfall over 90 days rounds up.
        report = evaluate(status(shorts_views_90d=9_000_000))
        self.assertEqual(
            report["pace"]["required_views_per_day_to_20m_over_90d"],
            -(-11_000_000 // 90),
        )
        self.assertEqual(
            report["pace"]["sustained_views_per_day_for_20m_90d"], 222_223
        )

    def test_required_per_day_zero_when_already_met(self):
        report = evaluate(status(shorts_views_90d=25_000_000))
        self.assertEqual(
            report["pace"]["required_views_per_day_to_10m_by_2027_01_31"], 0
        )
        self.assertEqual(
            report["pace"]["required_views_per_day_to_20m_over_90d"], 0
        )

    def test_required_avg_views_per_video(self):
        report = evaluate(
            status(
                shorts_views_90d=9_000_000,
                as_of="2027-01-22",
                uploads_per_day=4,
            )
        )
        per_video = report["pace"]["required_avg_views_per_video"]
        self.assertEqual(per_video["to_10m_by_2027_01_31"], 25_000)
        self.assertEqual(per_video["to_20m_over_90d"], -(-11_000_000 // 90) // 4 + 1)

    def test_per_video_none_without_uploads_per_day(self):
        report = evaluate(status(shorts_views_90d=9_000_000))
        self.assertIsNone(
            report["pace"]["required_avg_views_per_video"]["to_10m_by_2027_01_31"]
        )

    def test_projection_from_history(self):
        # Mean pace 50k/day, 1M shortfall to 10M -> 20 days after Jan 22.
        report = evaluate(
            status(
                shorts_views_90d=9_000_000,
                as_of="2027-01-22",
                daily_views_history=[40_000, 60_000],
            )
        )
        pace = report["pace"]
        self.assertEqual(pace["current_daily_pace"], 50_000.0)
        self.assertEqual(pace["projected_date_to_10m_views"], "2027-02-11")
        # 11M shortfall to 20M -> 220 days after Jan 22.
        self.assertEqual(pace["projected_date_to_20m_views"], "2027-08-30")

    def test_projection_already_met_and_zero_pace(self):
        report = evaluate(
            status(shorts_views_90d=10_000_000, daily_views_history=[1])
        )
        self.assertEqual(
            report["pace"]["projected_date_to_10m_views"], "2027-01-01"
        )
        report = evaluate(
            status(shorts_views_90d=0, daily_views_history=[0, 0])
        )
        self.assertIsNone(report["pace"]["projected_date_to_10m_views"])

    def test_no_history_no_projection(self):
        report = evaluate(status(shorts_views_90d=9_000_000))
        self.assertIsNone(report["pace"]["current_daily_pace"])
        self.assertIsNone(report["pace"]["projected_date_to_10m_views"])


class InvalidInputTests(unittest.TestCase):
    def assert_invalid(self, data):
        with self.assertRaises(YppInputError):
            evaluate(data)

    def test_not_an_object(self):
        self.assert_invalid([1, 2, 3])
        self.assert_invalid("nope")
        self.assert_invalid(None)

    def test_missing_required_fields(self):
        self.assert_invalid({"shorts_views_90d": 0, "as_of": "2027-01-01"})
        self.assert_invalid({"subscribers": 0, "as_of": "2027-01-01"})
        self.assert_invalid({"subscribers": 0, "shorts_views_90d": 0})

    def test_unknown_field_rejected(self):
        self.assert_invalid(status(revenue_estimate=123))

    def test_negative_and_wrong_types(self):
        self.assert_invalid(status(subscribers=-1))
        self.assert_invalid(status(shorts_views_90d=-5))
        self.assert_invalid(status(subscribers="1000"))
        self.assert_invalid(status(subscribers=1000.0))
        self.assert_invalid(status(subscribers=True))
        self.assert_invalid(status(watch_hours_12m=-1))
        self.assert_invalid(status(watch_hours_12m="4000"))
        self.assert_invalid(status(watch_hours_12m=float("nan")))
        self.assert_invalid(status(watch_hours_12m=float("inf")))

    def test_bad_dates(self):
        self.assert_invalid(status(as_of="01/01/2027"))
        self.assert_invalid(status(as_of="2027-13-01"))
        self.assert_invalid(status(as_of="2027-02-30"))
        self.assert_invalid(status(as_of="2027-01-01T00:00:00"))
        self.assert_invalid(status(as_of=20270101))

    def test_bad_optional_fields(self):
        self.assert_invalid(status(uploads_per_day=0))
        self.assert_invalid(status(uploads_per_day=-3))
        self.assert_invalid(status(uploads_per_day="3"))
        self.assert_invalid(status(daily_views_history=[]))
        self.assert_invalid(status(daily_views_history="lots"))
        self.assert_invalid(status(daily_views_history=[100, -1]))
        self.assert_invalid(status(daily_views_history=[100, True]))
        self.assert_invalid(status(daily_views_history=[float("nan")]))


class CliTests(unittest.TestCase):
    def run_cli(self, payload, *extra_args):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "status.json"
            if isinstance(payload, str):
                path.write_text(payload, encoding="utf-8")
            else:
                path.write_text(json.dumps(payload), encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "astra_v2.ypp_tracker", str(path),
                 *extra_args],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=60,
            )

    def test_cli_json_smoke(self):
        result = self.run_cli(
            status(
                subscribers=1_000,
                shorts_views_90d=10_000_000,
                uploads_per_day=3,
                daily_views_history=[120_000, 130_000],
            ),
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["application_ready"])
        self.assertIn("disclaimer", report)
        self.assertIn("does not guarantee", report["disclaimer"])

    def test_cli_human_output_has_disclaimer(self):
        result = self.run_cli(status(subscribers=10, shorts_views_90d=100))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Application-ready", result.stdout)
        self.assertIn("Disclaimer:", result.stdout)
        self.assertIn("does not guarantee", result.stdout)

    def test_cli_invalid_input_fails_closed(self):
        result = self.run_cli(status(subscribers=-1), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("subscribers", result.stderr)

    def test_cli_malformed_json_and_nan_fail_closed(self):
        self.assertEqual(self.run_cli("{not json").returncode, 2)
        nan_payload = (
            '{"subscribers": 0, "shorts_views_90d": 0, '
            '"as_of": "2027-01-01", "watch_hours_12m": NaN}'
        )
        result = self.run_cli(nan_payload)
        self.assertEqual(result.returncode, 2)
        self.assertIn("non-finite", result.stderr)

    def test_format_human_directly(self):
        text = format_human(evaluate(status(as_of="2027-03-01")))
        self.assertIn("window closed", text)
        self.assertIn("Disclaimer:", text)


if __name__ == "__main__":
    unittest.main()
