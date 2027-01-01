"""Renderer performance caches + opt-in encoder/single-pass/copy paths.

Caches must be pixel-identical to the uncached path and must revalidate
when the underlying file changes. Opt-ins must default to the historical
behaviour and reject out-of-guardrail values.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from astra import asset_library
from astra.asset_library import draw_asset_for_scene, load_assets


def _import_studio():
    try:
        import studio_renderer
        return studio_renderer
    except ImportError:
        # Local environments may lack runner deps; stub import-only modules.
        sys.modules.setdefault("httpx", types.ModuleType("httpx"))
        if "imageio_ffmpeg" not in sys.modules:
            mod = types.ModuleType("imageio_ffmpeg")
            mod.get_ffmpeg_exe = lambda: shutil.which("ffmpeg") or "ffmpeg"
            sys.modules["imageio_ffmpeg"] = mod
        import studio_renderer
        return studio_renderer


def _make_manifest(root: Path, colour=(200, 40, 40), category="background",
                   extra=None):
    art = root / "art" / "assets"
    art.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", (1080, 1920), (*colour, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((100, 100, 500, 500), fill=(10, 200, 90, 128))
    asset = art / "bg.png"
    im.save(asset)
    row = {"id": "bg", "path": "art/assets/bg.png", "category": category,
           "tags": ["synthetic", "benchmark"], "status": "approved",
           "sha256": hashlib.sha256(asset.read_bytes()).hexdigest()}
    if extra:
        row.update(extra)
    manifest = root / "art" / "manifest.json"
    manifest.write_text(json.dumps({"assets": [row]}), encoding="utf-8")
    return manifest, asset


class AssetCacheTests(unittest.TestCase):
    def setUp(self):
        asset_library._LOAD_CACHE.clear()
        asset_library._FITTED_CACHE.clear()

    def test_cached_draw_is_pixel_identical_and_reused(self):
        with tempfile.TemporaryDirectory() as td:
            manifest, _ = _make_manifest(Path(td))
            scene = {"visual_prompt": "synthetic benchmark"}
            frames = []
            for _ in range(3):
                frame = Image.new("RGB", (1080, 1920), (8, 12, 23))
                self.assertTrue(draw_asset_for_scene(
                    frame, scene, 0.5, manifest_path=manifest))
                frames.append(frame.tobytes())
            self.assertEqual(frames[0], frames[1])
            self.assertEqual(frames[0], frames[2])
            self.assertEqual(len(asset_library._FITTED_CACHE), 1)
            with patch.dict(os.environ, {"ASTRA_ASSET_CACHE": "0"}):
                frame = Image.new("RGB", (1080, 1920), (8, 12, 23))
                self.assertTrue(draw_asset_for_scene(
                    frame, scene, 0.5, manifest_path=manifest))
            self.assertEqual(frame.tobytes(), frames[0])

    def test_tampered_asset_is_revalidated_not_served_from_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest, asset = _make_manifest(root)
            self.assertEqual(len(load_assets(manifest)), 1)
            # Tamper: different bytes, manifest sha256 no longer matches.
            Image.new("RGBA", (1080, 1920), (1, 2, 3, 255)).save(asset)
            os.utime(asset, ns=(asset.stat().st_atime_ns,
                                asset.stat().st_mtime_ns + 1_000_000))
            self.assertEqual(load_assets(manifest), [])
            frame = Image.new("RGB", (1080, 1920), (8, 12, 23))
            self.assertFalse(draw_asset_for_scene(
                frame, {"visual_prompt": "synthetic benchmark"}, 0.0,
                manifest_path=manifest))

    def test_returned_rows_are_copies(self):
        with tempfile.TemporaryDirectory() as td:
            manifest, _ = _make_manifest(Path(td))
            first = load_assets(manifest)
            first[0]["id"] = "mutated"
            first[0]["_tags"].add("mutated")
            second = load_assets(manifest)
            self.assertEqual(second[0]["id"], "bg")
            self.assertNotIn("mutated", second[0]["_tags"])

    def test_signed_review_rows_bypass_manifest_cache(self):
        with tempfile.TemporaryDirectory() as td:
            manifest, _ = _make_manifest(
                Path(td), extra={"review_record": {"x": 1},
                                 "review_receipt_sha256": "0" * 64})
            self.assertIsNone(asset_library._manifest_fingerprint(manifest))
            load_assets(manifest)
            self.assertEqual(asset_library._LOAD_CACHE, {})


class StudioCacheAndEncoderTests(unittest.TestCase):
    def test_composite_cached_asset_pixel_identical_and_invalidates(self):
        studio = _import_studio()
        studio._FITTED_MEDIA_CACHE.clear()
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "media.png"
            Image.new("RGB", (1400, 1400), (30, 160, 220)).save(path)
            item = {"cache_image": str(path), "media_fit": "cover"}
            a = Image.new("RGB", (1080, 1920))
            studio.composite_cached_asset(a, item)
            b = Image.new("RGB", (1080, 1920))
            studio.composite_cached_asset(b, item)
            self.assertEqual(a.tobytes(), b.tobytes())
            self.assertEqual(len(studio._FITTED_MEDIA_CACHE), 1)
            Image.new("RGB", (1400, 1400), (220, 30, 30)).save(path)
            os.utime(path, ns=(path.stat().st_atime_ns,
                               path.stat().st_mtime_ns + 1_000_000))
            c = Image.new("RGB", (1080, 1920))
            studio.composite_cached_asset(c, item)
            self.assertNotEqual(c.tobytes(), a.tobytes())

    def test_encoder_defaults_preserve_production_settings(self):
        studio = _import_studio()
        with patch.dict(os.environ, {}, clear=False):
            for key in ("ASTRA_ENCODER_THREADS", "ASTRA_ENCODER_PRESET",
                        "ASTRA_ENCODER_CRF"):
                os.environ.pop(key, None)
            self.assertEqual(studio.encoder_settings(2),
                             {"preset": "fast", "crf": 18, "threads": 1,
                              "frame_workers": 2})

    def test_encoder_opt_ins_within_guardrails(self):
        studio = _import_studio()
        env = {"ASTRA_ENCODER_THREADS": "2",
               "ASTRA_ENCODER_PRESET": "veryfast", "ASTRA_ENCODER_CRF": "19"}
        with patch.dict(os.environ, env):
            s = studio.encoder_settings(2)
        self.assertEqual((s["preset"], s["crf"], s["threads"]),
                         ("veryfast", 19, 2))

    def test_encoder_rejects_out_of_guardrail_values(self):
        studio = _import_studio()
        for env in ({"ASTRA_ENCODER_CRF": "23"},
                    {"ASTRA_ENCODER_CRF": "15"},
                    {"ASTRA_ENCODER_THREADS": "0"},
                    {"ASTRA_ENCODER_THREADS": "9"},
                    {"ASTRA_ENCODER_THREADS": "many"},
                    {"ASTRA_ENCODER_PRESET": "ultrafast"},
                    {"ASTRA_ENCODER_PRESET": "veryslow"}):
            with patch.dict(os.environ, env):
                with self.assertRaises(ValueError):
                    studio.encoder_settings(1)


class SinglePassAndCopyTests(unittest.TestCase):
    def test_single_pass_command_shape(self):
        _import_studio()
        sys.modules.setdefault("premium_stories", types.ModuleType("premium_stories"))
        if not hasattr(sys.modules["premium_stories"], "catalog"):
            sys.modules["premium_stories"].catalog = lambda: []
        import fast_premium_renderer as fp
        cmd = fp.single_pass_command(
            "ffmpeg", ["a.png", "b.png"], [2.0, 1.5], ["cover", "wide"],
            Path("captions.ass"), Path("mix.wav"), Path("out.mp4"))
        joined = " ".join(cmd)
        self.assertEqual(cmd.count("libx264"), 1)
        self.assertIn("concat=n=2:v=1:a=0", joined)
        self.assertIn("ass='captions.ass'", joined)
        self.assertIn("-crf 19", joined)
        self.assertIn("pad=1080:1920", joined)  # wide/contain framing kept
        with self.assertRaises(ValueError):
            fp.single_pass_command("ffmpeg", ["a.png"], [1.0, 2.0],
                                   ["cover"], "c.ass", "a.wav", "o.mp4")
        with self.assertRaises(ValueError):
            fp.single_pass_command("ffmpeg", ["a.png"], [0], ["cover"],
                                   "c.ass", "a.wav", "o.mp4")

    def test_caption_final_copy_is_opt_in_only(self):
        _import_studio()
        from astra_v2.caption_only_renderer import _final_assembly_command
        default = _final_assembly_command(Path("s.txt"), Path("a.wav"),
                                          Path("f.mp4"))
        self.assertEqual(default[default.index("-c:v") + 1], "libx264")
        copied = _final_assembly_command(Path("s.txt"), Path("a.wav"),
                                         Path("f.mp4"),
                                         stream_copy_video=True)
        self.assertEqual(copied[copied.index("-c:v") + 1], "copy")
        self.assertNotIn("libx264", copied)
        self.assertIn("+genpts", copied)
        self.assertIn("+faststart", copied)


if __name__ == "__main__":
    unittest.main()
