import json
import unittest
import urllib.error
from email.message import Message
from unittest.mock import patch

from tools.astra_wikimedia_background_discovery import (SCENE_QUERIES, _request_json, discover_all, discover_scene, score_scene_relevance)


def _response(payload):
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps(payload).encode("utf-8")
    return Response()


class WikimediaBackgroundDiscoveryTests(unittest.TestCase):
    def test_retries_http_429_and_honors_retry_after(self):
        headers = Message()
        headers["Retry-After"] = "0"
        throttled = urllib.error.HTTPError("https://commons.wikimedia.org/w/api.php", 429,
                                           "Too Many Requests", headers, None)
        opener = unittest.mock.Mock(side_effect=[throttled, _response({"query": {"pages": []}})])
        sleeper = unittest.mock.Mock()
        result = _request_json({"action": "query"}, opener=opener, sleep=sleeper)
        self.assertEqual(result, {"query": {"pages": []}})
        self.assertEqual(opener.call_count, 2)
        sleeper.assert_called_once_with(0.0)

    def test_retries_commons_cirrussearch_busy_error(self):
        busy = _response({"error": {"code": "cirrussearch-too-busy-error"}})
        success = _response({"query": {"pages": []}})
        opener = unittest.mock.Mock(side_effect=[busy, busy, success])
        sleeper = unittest.mock.Mock()
        result = _request_json({"action": "query"}, opener=opener, sleep=sleeper)
        self.assertEqual(result, {"query": {"pages": []}})
        self.assertEqual(opener.call_count, 3)
        self.assertEqual([call.args[0] for call in sleeper.call_args_list], [1, 2])

    def _payload(self, *, license_name="CC BY 4.0", license_url="https://creativecommons.org/licenses/by/4.0/"):
        return {"query": {"pages": [{
            "title": "File:Night observatory.jpg",
            "imageinfo": [{
                "url": "https://upload.wikimedia.org/example.jpg",
                "thumburl": "https://thumb.wikimedia.org/example-thumb.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Night_observatory.jpg",
                "width": 900, "height": 1600, "mime": "image/jpeg",
                "extmetadata": {
                    "LicenseShortName": {"value": license_name},
                    "LicenseUrl": {"value": license_url},
                    "Artist": {"value": "<a>Jane Creator</a>"},
                    "Attribution": {"value": "Jane Creator / CC BY 4.0"},
                },
            }],
        }]}}

    def test_returns_metadata_only_candidates(self):
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(self._payload())):
            items = discover_scene("observatory", limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["license"], "CC-BY-4.0")
        self.assertFalse(items[0]["downloaded"])
        self.assertFalse(items[0]["approval_changed"])
        self.assertEqual(items[0]["discovery_status"], "candidate_only")

    def test_uses_search_response_thumbnail_without_extra_api_request(self):
        payload = self._payload()
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)) as mocked:
            items = discover_scene("observatory", limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["preview_url"],
                         "https://thumb.wikimedia.org/example-thumb.jpg")
        self.assertEqual(mocked.call_count, len(SCENE_QUERIES["observatory"]))

    def test_missing_thumbnail_does_not_fall_back_to_full_resolution_original(self):
        payload = self._payload()
        payload["query"]["pages"][0]["imageinfo"][0].pop("thumburl")
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("observatory", limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["preview_url"], "")

    def test_retries_metadata_only_when_commons_rejects_thumbnail_parameter(self):
        payload = self._payload()
        payload["query"]["pages"][0]["imageinfo"][0].pop("thumburl", None)
        calls = []
        def opener(request, timeout=25):
            calls.append(request.full_url)
            if "iiurlwidth" in request.full_url:
                return _response({"error": {"code": "urlparamnormal"}})
            return _response(payload)
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   side_effect=opener):
            items = discover_scene("observatory", limit=1)
        self.assertEqual(len(items), 1)
        self.assertEqual(len(calls), 2)
        self.assertIn("iiurlwidth", calls[0])
        self.assertNotIn("iiurlwidth", calls[1])
        self.assertEqual(items[0]["preview_url"], "")

    def test_deduplicates_multiple_variants_of_same_commons_file(self):
        payload = self._payload()
        duplicate = json.loads(json.dumps(payload["query"]["pages"][0]))
        duplicate["imageinfo"][0]["url"] = "https://upload.wikimedia.org/example.jpg?width=800"
        payload["query"]["pages"].append(duplicate)
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("observatory")
        self.assertEqual(len(items), 1)
    def test_filters_obvious_scuba_diver_foreground(self):
        payload = self._payload()
        payload["query"]["pages"][0]["title"] = "File:Scuba diver on coral reef.jpg"
        payload["query"]["pages"][0]["imageinfo"][0]["extmetadata"]["ImageDescription"] = {
            "value": "A scuba diver swimming above a coral reef"
        }
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            self.assertEqual(discover_scene("underwater"), [])

    def test_filters_underwater_portraits_archaeology_and_reef_decor(self):
        for title in (
            "File:Underwater portrait of a female snorkeler hiding.jpg",
            "File:Black Sea Underwater Archaeological Expedition.jpg",
            "File:Artificial Reef Decor.jpg",
        ):
            with self.subTest(title=title):
                payload = self._payload()
                payload["query"]["pages"][0]["title"] = title
                with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                           return_value=_response(payload)):
                    self.assertEqual(discover_scene("underwater"), [])

    def test_filters_underwater_signage_as_background_candidate(self):
        result = score_scene_relevance(
            "underwater", "File:RMS Rhone National Park sign on ocean floor.jpg"
        )
        self.assertFalse(result["eligible"])
        self.assertIn("sign on ocean floor", result["rejected_terms"])

    def test_filters_underwater_diagram_candidates(self):
        payload = self._payload()
        payload["query"]["pages"][0]["title"] = "File:Seagrass ecosystem infographic.jpg"
        payload["query"]["pages"][0]["imageinfo"][0]["extmetadata"]["ImageDescription"] = {
            "value": "Educational illustration diagram of a seagrass ecosystem"
        }
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            self.assertEqual(discover_scene("underwater"), [])

    def test_filters_underwater_ecosystem_diagram_from_title_without_description(self):
        payload = self._payload()
        payload["query"]["pages"][0]["title"] = (
            "File:Interdependencies of coral reef, seagrass and mangrove ecosystems.png"
        )
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            self.assertEqual(discover_scene("underwater"), [])

    def test_searches_multiple_distinct_scene_queries(self):
        payload = self._payload()
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)) as mocked:
            items = discover_scene("observatory", limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(mocked.call_count, len(SCENE_QUERIES["observatory"]))
        self.assertIn("astronomical observatory", items[0]["search_query"])
    def test_accepts_cc_by_sa_4_license_with_exact_url(self):
        payload = self._payload(license_name="CC BY-SA 4.0",
                                license_url="https://creativecommons.org/licenses/by-sa/4.0/")
        payload["query"]["pages"][0]["title"] = "File:City skyline at dusk.jpg"
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("city")
        self.assertEqual(items[0]["license"], "CC-BY-SA-4.0")

    def test_normalizes_commons_http_cc0_license_url(self):
        payload = self._payload(license_name="CC0 1.0",
                                license_url="http://creativecommons.org/publicdomain/zero/1.0/deed.en")
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("observatory")
        self.assertEqual(items[0]["license"], "CC0-1.0")
        self.assertTrue(items[0]["license_url"].startswith("https://"))
    def test_rejects_unapproved_license_family(self):
        payload = self._payload(license_name="CC BY-NC 4.0",
                                license_url="https://creativecommons.org/licenses/by-nc/4.0/")
        payload["query"]["pages"][0]["title"] = "File:City skyline at dusk.jpg"
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            self.assertEqual(discover_scene("city"), [])

    def test_rejects_landscape_source_that_would_require_upscaling(self):
        payload = self._payload()
        info = payload["query"]["pages"][0]["imageinfo"][0]
        info["width"], info["height"] = 1600, 900
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            self.assertEqual(discover_scene("desert"), [])

    def test_accepts_high_resolution_landscape_crop(self):
        payload = self._payload()
        payload["query"]["pages"][0]["title"] = "File:Desert sand dunes landscape.jpg"
        info = payload["query"]["pages"][0]["imageinfo"][0]
        info["width"], info["height"] = 2000, 1400
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("desert")
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["requires_portrait_crop"])
        self.assertEqual(items[0]["portrait_crop_dimensions"], [787, 1400])

    def test_all_scene_report_is_non_authorizing(self):
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(self._payload())):
            report = discover_all(limit=2)
        self.assertEqual(set(report["scenes"]), {"observatory", "city", "underwater", "desert"})
        self.assertTrue(report["metadata_only"])
        self.assertFalse(report["images_downloaded"])
        self.assertFalse(report["intake_manifest_modified"])
        self.assertFalse(report["approval_changed"])
        self.assertFalse(report["publication_authorized"])

    def test_rejects_unknown_scene(self):
        with self.assertRaisesRegex(ValueError, "unknown_scene"):
            discover_scene("mars")

    def test_scene_relevance_rejects_telescope_equipment_closeup(self):
        result = score_scene_relevance("observatory", "Telescope eyepiece close-up")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "hard_negative_metadata_match")

    def test_scene_relevance_requires_environment_not_related_object(self):
        result = score_scene_relevance("observatory", "Astronomical telescope")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "no_scene_environment_match")

    def test_scene_relevance_accepts_city_skyline(self):
        result = score_scene_relevance("city", "Panoramic city skyline at dusk")
        self.assertTrue(result["eligible"])
        self.assertGreaterEqual(result["score"], 35)

    def test_scene_relevance_rejects_underwater_collage(self):
        result = score_scene_relevance("underwater", "Coral reef ecosystem collage")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "hard_negative_metadata_match")

    def test_relevance_can_use_description_when_title_is_generic(self):
        result = score_scene_relevance("underwater", "File:Ocean photo.jpg",
                                       "Wide-angle coral reef underwater landscape")
        self.assertTrue(result["eligible"])
        self.assertIn("coral reef", result["matched_terms"])

    def test_scene_relevance_rejects_species_closeup_as_underwater_background(self):
        result = score_scene_relevance(
            "underwater",
            "Pepino de mar (Holothuria fuscogilva)",
            "Sea cucumber found near coral reefs",
        )
        self.assertFalse(result["eligible"])
        self.assertIn("sea cucumber", result["rejected_terms"])

    def test_scene_relevance_rejects_taxonomic_coral_specimen_as_background(self):
        result = score_scene_relevance(
            "underwater",
            "Coral (Acropora hemprichii), Red Sea",
            "Coral specimen photographed underwater near a reef",
        )
        self.assertFalse(result["eligible"])
        self.assertIn("coral (", result["rejected_terms"])

    def test_scene_relevance_rejects_observatory_construction_site(self):
        result = score_scene_relevance(
            "observatory",
            "ESO telescope dome under construction",
        )
        self.assertFalse(result["eligible"])
        self.assertIn("under construction", result["rejected_terms"])

    def test_scene_relevance_rejects_desert_road_and_vehicle_plate(self):
        result = score_scene_relevance(
            "desert",
            "Road through the desert landscape",
            "Vehicle travelling on a desert road",
        )
        self.assertFalse(result["eligible"])
        self.assertTrue(result["rejected_terms"])

    def test_scene_relevance_rejects_desert_plant_specimen(self):
        result = score_scene_relevance(
            "desert",
            "Ephedra nevadensis shrub in rocky desert landscape",
        )
        self.assertFalse(result["eligible"])
        self.assertIn("shrub", result["rejected_terms"])

    def test_scene_relevance_rejects_city_construction_plate(self):
        result = score_scene_relevance(
            "city",
            "Skyline Tower under construction with scaffolding",
        )
        self.assertFalse(result["eligible"])
        self.assertTrue(result["rejected_terms"])

    def test_underwater_search_includes_wide_environment_queries(self):
        queries = SCENE_QUERIES["underwater"]
        self.assertIn("underwater reef wide angle photography", queries)
        self.assertIn("underwater marine landscape panorama", queries)
        self.assertIn("seagrass meadow underwater landscape", queries)
        self.assertIn("underwater cave ocean landscape", queries)
        self.assertGreaterEqual(len(queries), 8)
        self.assertLessEqual(len(queries), 12)
    def test_underwater_search_includes_broad_recall_queries(self):
        queries = SCENE_QUERIES["underwater"]
        self.assertIn("underwater", queries)
        self.assertIn("underwater reef", queries)
        self.assertIn("underwater ocean", queries)
        self.assertIn("underwater landscape", queries)
        self.assertGreaterEqual(len(queries), 8)
        self.assertLessEqual(len(queries), 12)

    def test_scene_relevance_accepts_generic_underwater_environment_title(self):
        result = score_scene_relevance("underwater", "File:Underwater seascape photography.jpg")
        self.assertTrue(result["eligible"])
        self.assertIn("underwater", result["matched_terms"])

    def test_scene_relevance_rejects_single_fish_portrait_even_with_underwater_term(self):
        result = score_scene_relevance(
            "underwater", "File:Underwater fish portrait.jpg", "A single fish species photographed underwater"
        )
        self.assertFalse(result["eligible"])
        self.assertIn("fish species", result["rejected_terms"])

    def test_scene_relevance_accepts_wide_environmental_underwater_plates(self):
        for title in (
            "Underwater kelp forest landscape",
            "Seagrass meadow underwater landscape",
            "Underwater cave ocean landscape",
            "Underwater reef wall panorama",
        ):
            with self.subTest(title=title):
                self.assertTrue(score_scene_relevance("underwater", title)["eligible"])

    def test_discovery_records_relevance_evidence(self):
        payload = self._payload()
        payload["query"]["pages"][0]["title"] = "File:Night observatory dome.jpg"
        with patch("tools.astra_wikimedia_background_discovery.urllib.request.urlopen",
                   return_value=_response(payload)):
            items = discover_scene("observatory")
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["scene_relevance"]["eligible"])
        self.assertIn("observatory", items[0]["scene_relevance"]["matched_terms"])

if __name__ == "__main__":
    unittest.main()
