import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from astra_v2 import agnes_video_adapter as adapter


class Response(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class AgnesVideoAdapterTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "ASTRA_AGNES_VIDEO_ENABLED": "1",
            "ASTRA_AGNES_FREE_CONFIRMED": "1",
            "AGNES_API_KEY": "test-secret",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_disabled_without_explicit_free_confirmation(self):
        with patch.dict(os.environ, {"ASTRA_AGNES_FREE_CONFIRMED": "0"}):
            self.assertFalse(adapter.enabled())
            with self.assertRaisesRegex(RuntimeError, "Agnes disabled"):
                adapter.submit_clip("A detailed cinematic scene of a fox crossing a snowy forest.")

    def test_submit_uses_bounded_portrait_request_and_hides_key(self):
        captured = {}

        def fake_open(request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.get_header("Authorization")
            captured["payload"] = json.loads(request.data.decode())
            captured["timeout"] = timeout
            return Response(b'{"video_id":"task-123"}')

        with patch.object(adapter.urllib.request, "urlopen", side_effect=fake_open):
            result = adapter.submit_clip(
                "A detailed cinematic scene of a fox crossing a snowy forest.",
                duration=5, seed=42,
            )
        self.assertEqual(result["task_id"], "task-123")
        self.assertEqual(captured["url"], adapter.API_BASE + "/v1/videos")
        self.assertEqual(captured["payload"]["model"], "agnes-video-v2.0")
        self.assertEqual(captured["payload"]["num_frames"], 121)
        self.assertEqual(captured["payload"]["width"], 768)
        self.assertEqual(captured["payload"]["height"], 1152)
        self.assertEqual(captured["authorization"], "Bearer test-secret")
        self.assertNotIn("test-secret", repr(captured["payload"]))

    def test_rejects_unsupported_duration_and_dimensions_before_network(self):
        with patch.object(adapter.urllib.request, "urlopen") as opened:
            with self.assertRaises(ValueError):
                adapter.submit_clip("A detailed cinematic scene of a fox crossing a snowy forest.", duration=60)
            with self.assertRaises(ValueError):
                adapter.submit_clip("A detailed cinematic scene of a fox crossing a snowy forest.",
                                     width=1920, height=1080)
        opened.assert_not_called()

    def test_wait_returns_only_valid_http_video_url(self):
        responses = iter([
            Response(b'{"status":"processing","progress":20}'),
            Response(b'{"status":"completed","video_url":"https://cdn.example/video.mp4"}'),
        ])
        with patch.object(adapter.urllib.request, "urlopen", side_effect=lambda *a, **k: next(responses)):
            result = adapter.wait_for_clip("task-123", poll_interval=1, sleep=lambda _: None)
        self.assertEqual(result["video_url"], "https://cdn.example/video.mp4")

    def test_wait_rejects_http_and_private_or_credentialed_urls(self):
        urls = [
            "http://cdn.example/video.mp4",
            "https://127.0.0.1/video.mp4",
            "https://192.168.1.20/video.mp4",
            "https://localhost/video.mp4",
            "https://user:pass@cdn.example/video.mp4",
            "https://cdn.example:8443/video.mp4",
        ]
        for url in urls:
            with self.subTest(url=url):
                payload = json.dumps({"status": "completed", "video_url": url}).encode()
                with patch.object(adapter.urllib.request, "urlopen", return_value=Response(payload)):
                    with self.assertRaisesRegex(RuntimeError, "video URL"):
                        adapter.wait_for_clip("task-123", sleep=lambda _: None)

    def test_wait_rejects_non_http_url(self):
        with patch.object(adapter.urllib.request, "urlopen",
                          return_value=Response(b'{"status":"completed","video_url":"file:///tmp/x.mp4"}')):
            with self.assertRaisesRegex(RuntimeError, "invalid video URL"):
                adapter.wait_for_clip("task-123", sleep=lambda _: None)

    def test_wait_honors_cancellation_before_polling(self):
        with patch.object(adapter.urllib.request, "urlopen") as opened:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                adapter.wait_for_clip("task-123", cancel_check=lambda: True)
        opened.assert_not_called()

    def test_failed_task_does_not_leak_provider_payload(self):
        with patch.object(adapter.urllib.request, "urlopen",
                          return_value=Response(b'{"status":"failed","error":"private details"}')):
            with self.assertRaisesRegex(RuntimeError, "generation failed") as error:
                adapter.wait_for_clip("task-123", sleep=lambda _: None)
        self.assertNotIn("private details", str(error.exception))


if __name__ == "__main__":
    unittest.main()
