import base64
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_lane_platform_observer import (
    _normalize_title,
    observe_and_sign_caption_lane_platform_preflight,
)
from astra_v2.caption_lane_platform_preflight import verify_caption_lane_platform_preflight

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class Response:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.get_calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, data):
        return Response({"access_token": "read-only-token"})

    def get(self, url, params, headers=None):
        self.get_calls.append((url, params))
        if url.endswith("/tokeninfo"):
            return Response({"scope": "https://www.googleapis.com/auth/youtube.readonly"})
        if url.endswith("/channels"):
            return Response({"items": [{
                "id": CHANNEL,
                "contentDetails": {"relatedPlaylists": {"uploads": "UUuploads"}},
            }]})
        if url.endswith("/playlistItems"):
            return Response({"items": [{
                "contentDetails": {"videoId": "video-1"},
            }]})
        if url.endswith("/videos"):
            return Response({"items": [{
                "id": "video-1",
                "snippet": {
                    "title": "An older upload",
                    "description": "ASTRA-ID:old-candidate",
                    "publishedAt": "2026-12-18T08:00:00Z",
                },
                "status": {"privacyStatus": "public", "uploadStatus": "processed"},
                "processingDetails": {"processingStatus": "succeeded"},
            }]})
        raise AssertionError("unexpected endpoint: " + url)


class CaptionLanePlatformObserverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.preview = {
            "schema": "astra.caption.lane_queue_preview.v1",
            "candidate_id": "candidate-1",
            "lane": "caption_only_nonfiction",
            "release_authorized": False,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
            "queue_record_preview": {"title": "A new candidate title"},
            "evidence": {"candidate_sha256": "a" * 64,
                         "video_sha256": "b" * 64, "captions_sha256": "c" * 64},
        }
        self.fresh = {
            "schema": "astra.caption.lane_fresh_preflight.v1",
            "candidate_id": "candidate-1",
            "publisher_eligibility_granted": False,
            "external_platform_quota_checked": False,
            "queue_written": False, "published": False,
        }
        (self.bundle / "caption-lane-queue-preview.json").write_text(json.dumps(self.preview))
        (self.bundle / "caption-lane-fresh-preflight.json").write_text(json.dumps(self.fresh))
        self.key = Ed25519PrivateKey.generate()
        self.private_path = self.root / "observer.pem"
        self.private_path.write_bytes(self.key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        self.private_path.chmod(0o600)
        public = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.public_path = self.root / "observer.pub"
        self.public_path.write_text(base64.b64encode(public).decode("ascii"))
        self.output = self.bundle / "platform-preflight.json"

    def tearDown(self):
        self.tmp.cleanup()

    def observe(self, **changes):
        args = {
            "bundle_dir": self.bundle, "output_path": self.output,
            "expected_channel_id": CHANNEL, "observer_id": "observer-local-01",
            "daily_limit": 5, "studio_daily_limit_confirmed": True,
            "no_pending_resumable_sessions_confirmed": True,
            "client_id": "client", "client_secret": "secret",
            "refresh_token": "refresh",
            "observer_private_key_path": self.private_path,
            "observer_public_key_path": self.public_path,
            "now": NOW, "client_factory": FakeClient,
        }
        args.update(changes)
        return observe_and_sign_caption_lane_platform_preflight(**args)

    def test_title_normalization_preserves_unicode_and_nfkc_equivalence(self):
        self.assertEqual(_normalize_title("東京の未来！"), "東京の未来")
        self.assertNotEqual(_normalize_title("東京の未来"), _normalize_title("大阪の未来"))
        self.assertEqual(_normalize_title("Ｃａｆé — UPDATE"), _normalize_title("Café update"))

    def test_observes_read_only_history_signs_and_verifies_receipt(self):
        result = self.observe()
        self.assertEqual(result["status"], "caption_lane_platform_preflight_signed_read_only")
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])
        verified = verify_caption_lane_platform_preflight(
            bundle_dir=self.bundle, receipt_path=self.output,
            trusted_public_key=self.public_path.read_text(),
            expected_channel_id=CHANNEL, now=NOW,
        )
        self.assertEqual(verified["platform_duplicate_check"], "clear")
        self.assertFalse(verified["published"])

    def test_serial_jit_gate_is_revalidated_and_bound_into_signed_receipt(self):
        from datetime import timedelta
        from astra_v2.caption_lane_serial_journal import SCHEMA as JOURNAL_SCHEMA

        journal_path = self.root / "serial-journal.json"
        candidate_path = self.root / "candidate.json"
        journal_path.write_text(json.dumps({
            "schema": JOURNAL_SCHEMA,
            "initial_state_commit": "a" * 40,
            "events": [],
        }))
        candidate_path.write_text(json.dumps({
            "candidate_id": "candidate-1",
            "content_type": "brain_puzzle",
        }))
        self.fresh.update({
            "authorization_verified": True,
            "authorization_expires_at": (NOW + timedelta(minutes=10)).isoformat(),
            "snapshot": {
                "source_branch": "astra-state",
                "source_commit": "a" * 40,
                "fetched_at": (NOW - timedelta(seconds=30)).isoformat(),
                "age_seconds": 30,
                "sha256": "d" * 64,
            },
            "projection_sha256": "e" * 64,
            "admission": {"admission_preflight": "pass"},
            "fresh_duplicate_history_checked": True,
            "fresh_internal_daily_quota_and_spacing_checked": True,
            "external_platform_duplicate_check_required": True,
        })
        (self.bundle / "caption-lane-fresh-preflight.json").write_text(json.dumps(self.fresh))
        result = self.observe(
            serial_journal_path=journal_path,
            serial_candidate_path=candidate_path,
        )
        self.assertTrue(result["serial_jit_gate_bound"])
        verified = verify_caption_lane_platform_preflight(
            bundle_dir=self.bundle, receipt_path=self.output,
            trusted_public_key=self.public_path.read_text(),
            expected_channel_id=CHANNEL, now=NOW,
        )
        self.assertRegex(verified["serial_jit_gate_sha256"], r"^[0-9a-f]{64}$")

    def test_serial_jit_gate_rejects_wrong_next_lane_before_youtube_observation(self):
        from datetime import timedelta
        from astra_v2.caption_lane_serial_journal import SCHEMA as JOURNAL_SCHEMA

        journal_path = self.root / "serial-journal.json"
        candidate_path = self.root / "candidate.json"
        journal_path.write_text(json.dumps({
            "schema": JOURNAL_SCHEMA,
            "initial_state_commit": "a" * 40,
            "events": [],
        }))
        candidate_path.write_text(json.dumps({
            "candidate_id": "candidate-1",
            "content_type": "science_explained",
        }))
        self.fresh.update({
            "authorization_verified": True,
            "authorization_expires_at": (NOW + timedelta(minutes=10)).isoformat(),
            "snapshot": {
                "source_branch": "astra-state",
                "source_commit": "a" * 40,
                "fetched_at": (NOW - timedelta(seconds=30)).isoformat(),
                "age_seconds": 30,
                "sha256": "d" * 64,
            },
            "projection_sha256": "e" * 64,
            "admission": {"admission_preflight": "pass"},
            "fresh_duplicate_history_checked": True,
            "fresh_internal_daily_quota_and_spacing_checked": True,
            "external_platform_duplicate_check_required": True,
        })
        (self.bundle / "caption-lane-fresh-preflight.json").write_text(json.dumps(self.fresh))
        with self.assertRaisesRegex(ValueError, "candidate_lane_not_next"):
            self.observe(
                serial_journal_path=journal_path,
                serial_candidate_path=candidate_path,
            )
        self.assertFalse(self.output.exists())

    def test_requires_manual_studio_quota_and_pending_session_attestations(self):
        with self.assertRaisesRegex(ValueError, "daily_limit_confirmation_required"):
            self.observe(studio_daily_limit_confirmed=False)
        with self.assertRaisesRegex(ValueError, "no_pending_resumable_sessions_confirmation_required"):
            self.observe(no_pending_resumable_sessions_confirmed=False)
        self.assertFalse(self.output.exists())

    def test_rejects_duplicate_candidate_id_and_title(self):
        class DuplicateClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/videos"):
                    return Response({"items": [{
                        "id": "video-1",
                        "snippet": {
                            "title": "A new candidate title",
                            "description": "ASTRA-ID:candidate-1",
                            "publishedAt": "2026-12-18T08:00:00Z",
                        },
                        "status": {"privacyStatus": "public", "uploadStatus": "processed"},
                        "processingDetails": {"processingStatus": "succeeded"},
                    }]})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "duplicate_detected"):
            self.observe(client_factory=DuplicateClient)
        self.assertFalse(self.output.exists())

    def test_paginates_complete_upload_history_before_signing(self):
        class PaginatedClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/playlistItems"):
                    if not params.get("pageToken"):
                        return Response({
                            "items": [{"contentDetails": {"videoId": "video-1"}}],
                            "nextPageToken": "page-2",
                        })
                    return Response({
                        "items": [{"contentDetails": {"videoId": "video-2"}}],
                    })
                if url.endswith("/videos"):
                    ids = params["id"].split(",")
                    return Response({"items": [{
                        "id": video_id,
                        "snippet": {
                            "title": "An unrelated older upload " + video_id,
                            "description": "ASTRA-ID:unrelated-" + video_id,
                            "publishedAt": "2026-12-17T08:00:00Z",
                        },
                        "status": {"privacyStatus": "private", "uploadStatus": "processed"},
                        "processingDetails": {"processingStatus": "succeeded"},
                    } for video_id in ids]})
                return super().get(url, params, headers)
        result = self.observe(client_factory=PaginatedClient)
        self.assertTrue(result["history_complete"])
        self.assertTrue(self.output.exists())

    def test_fails_closed_when_video_details_are_missing(self):
        class IncompleteClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/videos"):
                    return Response({"items": []})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "video_details_incomplete"):
            self.observe(client_factory=IncompleteClient)
        self.assertFalse(self.output.exists())

    def test_refuses_existing_receipt(self):
        self.output.write_text("keep")
        with self.assertRaisesRegex(ValueError, "already_exists"):
            self.observe()
        self.assertEqual(self.output.read_text(), "keep")

    def test_rejects_oauth_scope_with_write_permissions(self):
        class BroadScopeClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/tokeninfo"):
                    return Response({"scope": (
                        "https://www.googleapis.com/auth/youtube.readonly "
                        "https://www.googleapis.com/auth/youtube.upload"
                    )})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "read_only_scope_only"):
            self.observe(client_factory=BroadScopeClient)
        self.assertFalse(self.output.exists())

    def test_rejects_authenticated_channel_mismatch(self):
        class WrongChannelClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/channels"):
                    return Response({"items": [{
                        "id": "UC" + "z" * 22,
                        "contentDetails": {"relatedPlaylists": {"uploads": "UUuploads"}},
                    }]})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "channel_mismatch"):
            self.observe(client_factory=WrongChannelClient)
        self.assertFalse(self.output.exists())

    def test_blocks_visible_upload_still_processing(self):
        class ProcessingClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/videos"):
                    return Response({"items": [{
                        "id": "video-1",
                        "snippet": {
                            "title": "An older upload",
                            "description": "ASTRA-ID:old-candidate",
                            "publishedAt": "2026-12-18T08:00:00Z",
                        },
                        "status": {"privacyStatus": "private", "uploadStatus": "uploaded"},
                        "processingDetails": {"processingStatus": "processing"},
                    }]})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "processing_pending"):
            self.observe(client_factory=ProcessingClient)
        self.assertFalse(self.output.exists())

    def test_blocks_when_operator_confirmed_rolling_24h_cap_is_reached(self):
        class AtCapClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/videos"):
                    return Response({"items": [{
                        "id": "video-1",
                        "snippet": {
                            "title": "An older upload",
                            "description": "ASTRA-ID:old-candidate",
                            "publishedAt": "2026-12-18T08:00:00Z",
                        },
                        "status": {"privacyStatus": "public", "uploadStatus": "processed"},
                        "processingDetails": {"processingStatus": "succeeded"},
                    }]})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "daily_publication_cap_reached"):
            self.observe(daily_limit=1, client_factory=AtCapClient)
        self.assertFalse(self.output.exists())

    def test_blocks_when_minimum_spacing_has_not_elapsed(self):
        class RecentClient(FakeClient):
            def get(self, url, params, headers=None):
                if url.endswith("/videos"):
                    return Response({"items": [{
                        "id": "video-1",
                        "snippet": {
                            "title": "An older upload",
                            "description": "ASTRA-ID:old-candidate",
                            "publishedAt": "2026-12-18T09:59:00Z",
                        },
                        "status": {"privacyStatus": "public", "uploadStatus": "processed"},
                        "processingDetails": {"processingStatus": "succeeded"},
                    }]})
                return super().get(url, params, headers)
        with self.assertRaisesRegex(ValueError, "minimum_publication_spacing_blocked"):
            self.observe(client_factory=RecentClient)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
