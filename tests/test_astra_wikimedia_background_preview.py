import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from tools.astra_wikimedia_background_preview import build_preview_sheets, _download_preview


class Response:
    headers = {"Content-Type": "image/jpeg"}
    def __init__(self, raw, final_url="https://thumb.wikimedia.org/wikipedia/commons/thumb/test.jpg"):
        self.raw, self.final_url = raw, final_url
    def geturl(self): return self.final_url
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, limit=-1): return self.raw[:limit]


class WikimediaBackgroundPreviewTests(unittest.TestCase):
    def test_builds_preview_without_approval_or_original_download(self):
        import io
        buf = io.BytesIO()
        Image.new("RGB", (120, 80), (30, 50, 70)).save(buf, format="JPEG")
        raw = buf.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            discovery = root / "candidates.json"
            discovery.write_text(json.dumps({
                "schema": "astra.wikimedia-background-discovery.v1",
                "scenes": {"city": [{
                    "title": "File:City.jpg",
                    "preview_url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/test.jpg",
                    "license": "CC-BY-4.0", "artist": "Photographer",
                }]},
            }), encoding="utf-8")
            with patch("tools.astra_wikimedia_background_preview.urllib.request.urlopen",
                       return_value=Response(raw)):
                summary = build_preview_sheets(discovery, root / "out")
            self.assertEqual(summary["preview_count"], 1)
            self.assertFalse(summary["originals_downloaded"])
            self.assertFalse(summary["approval_changed"])
            self.assertFalse(summary["publication_authorized"])
            self.assertTrue((root / "out/city-candidate-review.jpg").is_file())

    def test_rejects_https_to_http_redirect_even_on_allowed_host(self):
        with self.assertRaisesRegex(ValueError, "untrusted_preview_redirect"):
            _download_preview(
                "https://thumb.wikimedia.org/image.jpg",
                opener=lambda request, timeout: Response(b"not-used", "http://thumb.wikimedia.org/image.jpg"),
            )

    def test_rejects_untrusted_thumbnail_host(self):
        with self.assertRaisesRegex(ValueError, "untrusted_preview_url"):
            _download_preview("https://example.com/image.jpg")


if __name__ == "__main__":
    unittest.main()
