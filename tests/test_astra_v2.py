"""Offline safety tests; run before every ASTRA V2 publishing job."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from astra_v2.control import due, quota_resume, state_for_day, write_json, read_json
from astra_v2.creative import CreativeSkip, inspect_video
from astra_v2.run import reconcile, long_upload_due
from astra_v2.youtube import Youtube, YoutubeError, reason_for


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 8, 13, 0, tzinfo=timezone.utc)

    def test_daily_reset_keeps_deduplication(self):
        state = state_for_day(None, self.now)
        state["attempts"] = 48
        state["published"]["story-1"] = {"video_id": "abc"}
        future = state_for_day(state, self.now + timedelta(days=1))
        self.assertEqual(future["attempts"], 0)
        self.assertIn("story-1", future["published"])

    def test_daily_cap(self):
        state = state_for_day(None, self.now)
        state["attempts"] = 48
        self.assertEqual(due(state, self.now)[1], "daily_cap")

    def test_interval(self):
        state = state_for_day(None, self.now)
        state["last_attempt_at"] = self.now.isoformat()
        self.assertEqual(due(state, self.now + timedelta(minutes=10))[1], "min_interval")
        self.assertTrue(due(state, self.now + timedelta(minutes=26))[0])

    def test_quota_backoff(self):
        state = state_for_day(None, self.now)
        resume = quota_resume(self.now, "uploadLimitExceeded")
        self.assertGreaterEqual(resume, self.now + timedelta(hours=24))
        state["blocked_until"] = resume.isoformat()
        self.assertEqual(due(state, self.now)[1], "quota_cooldown")

    def test_atomic_json(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "state.json"
            write_json(target, {"version": 2})
            self.assertEqual(read_json(target)["version"], 2)



class LongFormCooldownTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
        self.state = state_for_day(None, self.now)

    def test_first_long_upload_is_due(self):
        self.assertTrue(long_upload_due(self.state, self.now))

    def test_recent_short_upload_does_not_delay_long_form(self):
        self.state["published"]["short-1"] = {
            "format": "short", "confirmed_at": self.now.isoformat()}
        self.assertTrue(long_upload_due(self.state, self.now))

    def test_published_long_has_24_hour_interval(self):
        earlier = self.now - timedelta(hours=23, minutes=59)
        self.state["published"]["long-1"] = {
            "format": "long", "uploaded_at": earlier.isoformat()}
        self.assertFalse(long_upload_due(self.state, self.now))
        self.assertTrue(long_upload_due(self.state, self.now + timedelta(minutes=1)))

    def test_processing_long_still_blocks_second_long(self):
        self.state["pending"]["video-1"] = {
            "content_id": "long-1", "format": "long",
            "uploaded_at": (self.now - timedelta(hours=1)).isoformat()}
        self.assertFalse(long_upload_due(self.state, self.now))

    def test_reserved_long_still_blocks_second_long(self):
        self.state["reserved"] = {"long-1": {
            "format": "long", "at": (self.now - timedelta(hours=1)).isoformat(),
            "result": "transfer_pending"}}
        self.assertFalse(long_upload_due(self.state, self.now))

    def test_long_metadata_survives_reconciliation(self):
        self.state["pending"]["video-1"] = {
            "content_id": "long-1", "format": "long",
            "uploaded_at": (self.now - timedelta(minutes=2)).isoformat(),
            "day": self.state["day"]}
        youtube = Mock()
        youtube.status.return_value = {
            "privacyStatus": "public", "uploadStatus": "processed"}
        with patch.dict("sys.modules", {"cloud_once": SimpleNamespace(
                CONTENT_META={}, record_video=lambda video_id, title: None)}):
            self.assertEqual(reconcile(youtube, self.state), ["video-1"])
        self.assertEqual(self.state["published"]["long-1"]["format"], "long")
        self.assertFalse(long_upload_due(self.state, self.now))





class DurableLongFormCadenceTests(unittest.TestCase):
    """A journal rollover must not erase the 24-hour public upload guard."""

    def setUp(self):
        from astra_v2.long_cadence import long_upload_due
        self.check = long_upload_due
        self.now = datetime(2026, 10, 11, 12, 0, tzinfo=timezone.utc)
        self.state = state_for_day(None, self.now)

    def test_missing_performance_history_blocks_long_only(self):
        self.assertFalse(self.check(self.state, self.now, performance={}))
        self.assertFalse(self.check(self.state, self.now, performance={"videos": None}))

    def test_historical_public_long_allows_second_after_12_hours(self):
        history = {"videos": {"public-long": {
            "format": "long", "visibility": "public",
            "published_at": (self.now - timedelta(hours=23)).isoformat(),
        }}}
        self.assertTrue(self.check(self.state, self.now, performance=history))

    def test_unresolved_long_transfer_blocks_even_after_24_hours(self):
        self.state["reserved"] = {"indeterminate": {
            "format": "long", "result": "transfer_pending",
            "at": (self.now - timedelta(days=7)).isoformat(),
        }}
        self.assertFalse(self.check(self.state, self.now, performance={"videos": {}}))

    def test_pending_long_blocks_and_short_reservation_does_not(self):
        self.state["pending"]["long-video"] = {
            "format": "long", "content_id": "long-one",
        }
        self.assertFalse(self.check(self.state, self.now, performance={"videos": {}}))
        self.state["pending"].clear()
        self.state["reserved"] = {"short-one": {"format": "short"}}
        self.assertTrue(self.check(self.state, self.now, performance={"videos": {}}))

    def test_invalid_public_long_date_fails_closed(self):
        history = {"videos": {"public-long": {
            "format": "long", "visibility": "public", "published_at": "invalid",
        }}}
        self.assertFalse(self.check(self.state, self.now, performance=history))

class YoutubeTests(unittest.TestCase):
    def test_quota_reason(self):
        response = Mock()
        response.json.return_value = {"error": {"errors": [{"reason": "uploadLimitExceeded"}]}}
        self.assertEqual(reason_for(response), "uploadLimitExceeded")

    def test_wrong_authorized_channel_blocks_upload(self):
        youtube = Youtube("UC_expected_123456789")
        try:
            with patch.dict("os.environ", {
                "YOUTUBE_CLIENT_ID": "id", "YOUTUBE_CLIENT_SECRET": "secret",
                "YOUTUBE_REFRESH_TOKEN": "refresh",
            }):
                token_response = Mock(status_code=200)
                token_response.json.return_value = {"access_token": "temporary"}
                youtube.client.post = Mock(return_value=token_response)
                youtube.get = Mock(return_value={"items": [{"id": "UC_other_123456789"}]})
                with self.assertRaisesRegex(RuntimeError, "channel_mismatch"):
                    youtube.authorize()
        finally:
            youtube.client.close()

    def test_invalid_grant_reason_is_reported_safely(self):
        response = Mock()
        response.json.return_value = {"error": "invalid_grant",
                                      "error_description": "Sensitive server message"}
        self.assertEqual(reason_for(response), "invalid_grant")

    def test_fallback_oauth_preserves_exact_channel_lock(self):
        expected = "UCc9fHSuRnqq_C2C0DpLyRRg"
        youtube = Youtube(expected)
        failed = Mock(status_code=400)
        failed.json.return_value = {"error": "invalid_grant"}
        worked = Mock(status_code=200)
        worked.json.return_value = {"access_token": "temporary-access-token"}
        try:
            with patch.dict("os.environ", {
                "YOUTUBE_CLIENT_ID": "id-primary",
                "YOUTUBE_CLIENT_SECRET": "secret-primary",
                "YOUTUBE_REFRESH_TOKEN": "invalid-refresh",
                "YOUTUBE_COMMUNITY_CLIENT_ID": "id-community",
                "YOUTUBE_COMMUNITY_CLIENT_SECRET": "secret-community",
                "YOUTUBE_COMMUNITY_REFRESH_TOKEN": "valid-refresh",
                "ASTRA_OAUTH_PRIORITY": "primary",
            }, clear=True):
                youtube.client.post = Mock(side_effect=[failed, worked])
                youtube.get = Mock(return_value={
                    "items": [{"id": expected, "contentDetails": {}}]})
                self.assertEqual(youtube.authorize()["id"], expected)
                self.assertEqual(youtube.credential_alias, "community")
                self.assertEqual(youtube.client.post.call_count, 2)
        finally:
            youtube.client.close()

    def test_channel_mismatched_backup_is_refused(self):
        youtube = Youtube("UCc9fHSuRnqq_C2C0DpLyRRg")
        good_refresh = Mock(status_code=200)
        good_refresh.json.return_value = {"access_token": "temporary"}
        try:
            with patch.dict("os.environ", {
                "YOUTUBE_COMMUNITY_CLIENT_ID": "cid",
                "YOUTUBE_COMMUNITY_CLIENT_SECRET": "csecret",
                "YOUTUBE_COMMUNITY_REFRESH_TOKEN": "refresh",
            }, clear=True):
                youtube.client.post = Mock(return_value=good_refresh)
                youtube.get = Mock(return_value={
                    "items": [{"id": "UCwrongchannel123456789"}]})
                with self.assertRaisesRegex(RuntimeError, "channel_mismatch"):
                    youtube.authorize()
                self.assertIsNone(youtube.token)
        finally:
            youtube.client.close()

    def test_pending_processing_not_a_confirmed_success(self):
        state = state_for_day()
        state["pending"]["vid123"] = {"content_id": "story-123", "day": state["day"]}
        youtube = Mock()
        youtube.status.return_value = {"privacyStatus": "public", "uploadStatus": "uploaded"}
        self.assertEqual(reconcile(youtube, state), [])
        self.assertEqual(state["confirmed_today"], 0)
        youtube.status.return_value = {"privacyStatus": "public", "uploadStatus": "processed"}
        # Reconciliation can be tested without importing the heavy Studio runtime.
        with patch.dict("sys.modules", {"cloud_once": SimpleNamespace(CONTENT_META={},
                             record_video=lambda video_id, title: None)}):
            self.assertEqual(reconcile(youtube, state), ["vid123"])
        self.assertEqual(state["confirmed_today"], 1)
        self.assertIn("story-123", state["published"])

    def test_private_video_never_counted(self):
        state = state_for_day()
        state["pending"]["vid123"] = {"content_id": "story-123", "day": state["day"]}
        youtube = Mock()
        youtube.status.return_value = {"privacyStatus": "private", "uploadStatus": "processed"}
        self.assertFalse(reconcile(youtube, state))
        self.assertFalse(state["published"])
        self.assertIn("vid123", state["needs_review"])


class QualityTests(unittest.TestCase):
    @staticmethod
    def _fake_media(width, height, seconds, has_audio=True):
        import av

        class FakeMedia:
            def __init__(self):
                self.streams = SimpleNamespace(
                    video=[SimpleNamespace(width=width, height=height)],
                    audio=[SimpleNamespace()] if has_audio else [],
                )
                self.duration = int(seconds * av.time_base)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def seek(self, offset):
                return None

            def decode(self, video=None, audio=None):
                if video == 0:
                    return iter([SimpleNamespace(width=width, height=height)])
                if audio == 0 and has_audio:
                    return iter([SimpleNamespace(samples=1024)])
                return iter([])

        return FakeMedia()

    def test_requires_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "short.mp4"
            video.write_bytes(b"0" * 35000)
            media = self._fake_media(1080, 1920, 28, has_audio=False)
            with patch("av.open", return_value=media):
                with self.assertRaises(CreativeSkip):
                    inspect_video(video)

    def test_longform_landscape_audio_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "long.mp4"
            video.write_bytes(b"0" * 35000)
            media = self._fake_media(1920, 1080, 240, has_audio=True)
            with patch("av.open", return_value=media):
                self.assertEqual(inspect_video(video, fmt="long")["seconds"], 240.0)
            with patch("av.open", return_value=media):
                with self.assertRaises(CreativeSkip):
                    inspect_video(video, fmt="short")


class WatchdogTests(unittest.TestCase):
    def test_watchdog_detects_stale_confirmed_video(self):
        from astra_v2.health import assess
        now = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)
        state = state_for_day(None, now)
        state["published"]["old"] = {"confirmed_at": (now - timedelta(hours=26)).isoformat()}
        self.assertEqual(assess(state, now)[0], "unhealthy")

    def test_watchdog_is_independent_of_publication_enablement_settings(self):
        from astra_v2.health import assess
        now = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)
        state = state_for_day(None, now)
        state["published"]["old"] = {"confirmed_at": (now - timedelta(hours=30)).isoformat()}
        # The health API accepts no publication switch; it only reports journal health.
        self.assertEqual(assess(state, now)[0], "unhealthy")

    def test_watchdog_flags_unresolved_upload_without_publication_switch(self):
        from astra_v2.health import assess
        now = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)
        state = state_for_day(None, now)
        state["pending"]["video"] = {"uploaded_at": (now - timedelta(hours=5)).isoformat()}
        self.assertEqual(assess(state, now)[0], "unhealthy")

    def test_watchdog_reports_missing_approved_story_as_blocked_not_runtime_failure(self):
        from astra_v2.health import assess
        now = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)
        state = state_for_day(None, now)
        state["last_outcome"] = "quality_skip"
        state["last_workflow_result"] = {"reason": "no_approved_original_story_available"}
        self.assertEqual(assess(state, now), ("blocked", "no_approved_original_story_available"))

    def test_watchdog_respects_initial_grace(self):
        from astra_v2.health import assess
        now = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)
        state = state_for_day(None, now)
        self.assertEqual(assess(state, now)[0], "healthy")


class PreflightTests(unittest.TestCase):
    def test_public_processed_video_is_confirmed_once_and_fed_back(self):
        import os
        from astra_v2.preflight import reconcile_pending
        with tempfile.TemporaryDirectory() as directory:
            prior = Path.cwd()
            os.chdir(directory)
            try:
                write_json("performance.json", {"videos": {}, "strategy": {"retain": True}})
                state = state_for_day()
                state["pending"]["video123"] = {
                    "content_id": "original-story-one", "title": "The Last Lightkeeper",
                    "format": "short", "genre": "fiction", "day": state["day"],
                    "plot_key": "lightkeeper-rescue",
                    "plot_fingerprint": "fingerprint-lightkeeper-001",
                    "story_beats": ["signal", "rescue", "safe_return"],
                    "renderer": "studio-7.3.0",
                }
                youtube = Mock()
                youtube.status.return_value = {
                    "privacyStatus": "public", "uploadStatus": "processed",
                }
                confirmed, pending, review = reconcile_pending(youtube, state, "rayvan")
                self.assertEqual((confirmed, pending, review), (["video123"], [], []))
                self.assertEqual(state["confirmed_today"], 1)
                self.assertIn("original-story-one", state["published"])
                published = state["published"]["original-story-one"]
                self.assertEqual(published["plot_key"], "lightkeeper-rescue")
                self.assertEqual(published["plot_fingerprint"], "fingerprint-lightkeeper-001")
                self.assertEqual(published["story_beats"], ["signal", "rescue", "safe_return"])
                self.assertEqual(published["renderer"], "studio-7.3.0")
                self.assertEqual(published["genre"], "fiction")
                saved = read_json("performance.json")
                self.assertTrue(saved["strategy"]["retain"])
                self.assertEqual(saved["videos"]["video123"]["visibility"], "public")
                self.assertIn("video123", Path("SHORTS.md").read_text())
                self.assertEqual(reconcile_pending(youtube, state, "rayvan")[0], [])
                self.assertEqual(state["confirmed_today"], 1)
            finally:
                os.chdir(prior)

    def test_unfinished_video_stays_pending_and_is_not_reported_as_success(self):
        from astra_v2.preflight import reconcile_pending
        state = state_for_day()
        state["pending"]["video123"] = {"content_id": "story123", "day": state["day"]}
        youtube = Mock()
        youtube.status.return_value = {
            "privacyStatus": "public", "uploadStatus": "uploaded",
        }
        confirmed, pending, review = reconcile_pending(youtube, state, "rayvan")
        self.assertEqual((confirmed, pending, review), ([], ["video123"], []))
        self.assertEqual(state["confirmed_today"], 0)
        self.assertIn("video123", state["pending"])

    def test_private_video_is_never_claimed_public(self):
        from astra_v2.preflight import reconcile_pending
        state = state_for_day()
        state["pending"]["video123"] = {"content_id": "story123", "day": state["day"]}
        youtube = Mock()
        youtube.status.return_value = {
            "privacyStatus": "private", "uploadStatus": "processed",
        }
        confirmed, pending, review = reconcile_pending(youtube, state, "rayvan")
        self.assertEqual((confirmed, pending, review), ([], [], ["video123"]))
        self.assertFalse(state["published"])
        self.assertEqual(state["confirmed_today"], 0)
        self.assertIn("video123", state["needs_review"])

if __name__ == "__main__":
    unittest.main()
