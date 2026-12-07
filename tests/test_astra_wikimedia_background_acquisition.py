import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from tools.astra_wikimedia_background_acquisition import acquire_candidates, _portrait_crop


class Response:
    headers = {"Content-Type": "image/jpeg"}
    def __init__(self, raw, final_url="https://thumb.wikimedia.org/thumb/example.jpg"):
        self.raw, self.final_url = raw, final_url
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def geturl(self): return self.final_url
    def read(self, limit=-1): return self.raw[:limit]


class WikimediaAcquisitionTests(unittest.TestCase):
    def _discovery(self):
        return {
            "schema": "astra.wikimedia-background-discovery.v1",
            "scenes": {"observatory": [{
                "title": "File:Observatory.jpg",
                "source": "https://upload.wikimedia.org/example.jpg",
                "preview_url": "https://thumb.wikimedia.org/thumb/example.jpg",
                "source_page": "https://commons.wikimedia.org/wiki/File:Observatory.jpg",
                "license": "CC-BY-4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "artist": "Jane Creator",
                "attribution": "Jane Creator, CC BY 4.0",
            }]},
        }

    def test_acquires_valid_asset_but_keeps_it_pending(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(self._discovery()), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue())):
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["acquired_count"], 1)
            self.assertFalse(report["approval_changed"])
            self.assertFalse(report["publication_authorized"])
            manifest = json.loads((root / "out/art/cinematic-background-intake.json").read_text())
            self.assertEqual(manifest["assets"][0]["status"], "pending_review")
            self.assertTrue((root / "out" / manifest["assets"][0]["path"]).is_file())

    def test_user_selected_moore_reef_is_attempted_before_other_underwater_candidates(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        data = self._discovery()
        first = dict(data["scenes"]["observatory"][0])
        first.update({
            "title": "File:Other underwater reef.jpg",
            "source": "https://upload.wikimedia.org/other.jpg",
            "preview_url": "https://thumb.wikimedia.org/thumb/other.jpg",
            "source_page": "https://commons.wikimedia.org/wiki/File:Other_underwater_reef.jpg",
        })
        selected = dict(first)
        selected.update({
            "title": "File:Moore Reef underwater ReefScape.jpg",
            "source": "https://upload.wikimedia.org/moore.jpg",
            "preview_url": "https://thumb.wikimedia.org/thumb/moore.jpg",
            "source_page": "https://commons.wikimedia.org/wiki/File:Moore_Reef_underwater_ReefScape.jpg",
        })
        data["scenes"] = {"underwater": [first, selected]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(data), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue())) as mocked:
                acquire_candidates(discovery, root / "out", limit_per_scene=1)
            first_request = mocked.call_args_list[0].args[0]
            self.assertIn("moore.jpg", first_request.full_url)

    def test_limits_repeated_creator_per_scene(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        discovery_data = self._discovery()
        duplicate = dict(discovery_data["scenes"]["observatory"][0])
        duplicate["title"] = "File:Observatory second angle.jpg"
        duplicate["source"] = "https://upload.wikimedia.org/second.jpg"
        duplicate["preview_url"] = "https://thumb.wikimedia.org/thumb/second.jpg"
        duplicate["source_page"] = "https://commons.wikimedia.org/wiki/File:Observatory_second_angle.jpg"
        discovery_data["scenes"]["observatory"].append(duplicate)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(discovery_data), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue())) as mocked:
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["acquired_count"], 1)
            self.assertEqual(mocked.call_count, 1)
            self.assertIn("creator_already_represented_in_scene",
                          [x["reason"] for x in report["failures"]])
    def test_retries_original_when_thumbnail_crop_is_too_small(self):
        small = io.BytesIO()
        Image.new("RGB", (1280, 960), (20, 40, 60)).save(small, format="JPEG")
        large = io.BytesIO()
        Image.new("RGB", (3114, 2336), (60, 80, 100)).save(large, format="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(self._discovery()), encoding="utf-8")
            responses = [
                Response(small.getvalue(), "https://thumb.wikimedia.org/thumb/example.jpg"),
                Response(large.getvalue(), "https://upload.wikimedia.org/example.jpg"),
            ]
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       side_effect=responses) as mocked:
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["acquired_count"], 1)
            self.assertEqual(mocked.call_count, 2)
            self.assertEqual(report["assets"][0]["dimensions"], [1314, 2336])
            self.assertFalse(report["approval_changed"])
            self.assertFalse(report["publication_authorized"])

    def test_retries_http_429_using_retry_after_header(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(self._discovery()), encoding="utf-8")
            throttled = urllib.error.HTTPError(
                "https://thumb.wikimedia.org/thumb/example.jpg", 429,
                "Too Many Requests", {"Retry-After": "3"}, None)
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       side_effect=[throttled, Response(buffer.getvalue())]) as mocked:
                with patch("tools.astra_wikimedia_background_acquisition.time.sleep") as sleeper:
                    report = acquire_candidates(discovery, root / "out", sleeper=sleeper)
                    self.assertEqual([call.args for call in sleeper.call_args_list], [(3.0,)])
            self.assertEqual(report["acquired_count"], 1)
            self.assertEqual(mocked.call_count, 2)
            self.assertFalse(report["approval_changed"])
            self.assertFalse(report["publication_authorized"])

    def test_serializes_commons_download_workers_after_rate_limit_observation(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        discovery_data = self._discovery()
        discovery_data["scenes"]["city"] = [dict(discovery_data["scenes"]["observatory"][0], artist="Another Creator")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(discovery_data), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue())):
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["download_workers"], 1)
            self.assertEqual(report["acquired_count"], 2)
            self.assertEqual(list(report["scene_counts"]), ["observatory", "city"])

    def test_rejects_redirect_outside_wikimedia(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(self._discovery()), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue(), "https://evil.example/file.jpg")):
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["acquired_count"], 0)
            self.assertEqual(report["failures"][0]["reason"], "untrusted_source_redirect")

    def test_rejects_https_to_http_redirect_even_on_allowed_host(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 1600), (40, 60, 80)).save(buffer, format="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "discovery.json"
            discovery.write_text(json.dumps(self._discovery()), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_acquisition.urllib.request.urlopen",
                       return_value=Response(buffer.getvalue(), "http://thumb.wikimedia.org/file.jpg")):
                report = acquire_candidates(discovery, root / "out")
            self.assertEqual(report["acquired_count"], 0)
            self.assertEqual(report["failures"][0]["reason"], "untrusted_source_redirect")

    def test_rejects_upscale_required_portrait_crop(self):
        with self.assertRaisesRegex(ValueError, "portrait_crop_resolution_too_low"):
            _portrait_crop(Image.new("RGB", (600, 1000)))


if __name__ == "__main__":
    unittest.main()
