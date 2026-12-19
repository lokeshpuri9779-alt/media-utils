import unittest

from astra_v2.caption_lane_batch_manifest import LANES, SCHEMA, validate_manifest


def manifest():
    return {
        "schema": SCHEMA,
        "execution_mode": "dry_run",
        "entries": [
            {
                "lane": lane,
                "source_run_id": str(900000 + index),
                "artifact_name": f"astra-caption-release-bundle-{900000 + index}",
            }
            for index, lane in enumerate(LANES)
        ],
    }


class CaptionLaneBatchManifestTests(unittest.TestCase):
    def test_accepts_exact_nine_unique_lane_and_run_pairs(self):
        result = validate_manifest(manifest())
        self.assertEqual(result["entry_count"], 9)
        self.assertEqual([row["lane"] for row in result["entries"]], list(LANES))
        self.assertEqual(result["execution_mode"], "dry_run")

    def test_rejects_missing_or_extra_entries(self):
        value = manifest()
        value["entries"].pop()
        with self.assertRaisesRegex(ValueError, "exactly_nine"):
            validate_manifest(value)
        value = manifest()
        value["entries"].append(dict(value["entries"][0]))
        with self.assertRaisesRegex(ValueError, "exactly_nine"):
            validate_manifest(value)

    def test_rejects_duplicate_lane_or_run(self):
        value = manifest()
        value["entries"][1]["lane"] = value["entries"][0]["lane"]
        with self.assertRaisesRegex(ValueError, "lane_invalid_or_duplicate"):
            validate_manifest(value)
        value = manifest()
        value["entries"][1]["source_run_id"] = value["entries"][0]["source_run_id"]
        value["entries"][1]["artifact_name"] = value["entries"][0]["artifact_name"]
        with self.assertRaisesRegex(ValueError, "run_id_invalid_or_duplicate"):
            validate_manifest(value)

    def test_rejects_artifact_run_mismatch_and_untrusted_names(self):
        value = manifest()
        value["entries"][0]["artifact_name"] = "other-artifact"
        with self.assertRaisesRegex(ValueError, "artifact_identity_mismatch"):
            validate_manifest(value)
        value = manifest()
        value["entries"][0]["artifact_name"] += "-suffix"
        with self.assertRaisesRegex(ValueError, "artifact_identity_mismatch"):
            validate_manifest(value)

    def test_rejects_live_execution_mode_in_manifest(self):
        value = manifest()
        value["execution_mode"] = "publish"
        with self.assertRaisesRegex(ValueError, "must_default_to_dry_run"):
            validate_manifest(value)


if __name__ == "__main__":
    unittest.main()
