"""Analytics feedback must be visible and distinctly classified, fail-closed."""
import os
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

import autonomy
import reach_reports


def http_error(code, body):
    response = httpx.Response(
        code, json=body,
        request=httpx.Request("GET", "https://example.invalid/?access_token=SECRET"))
    return httpx.HTTPStatusError("SECRET", request=response.request, response=response)


API_DISABLED = {"error": {"code": 403, "message": "project 123 SECRET",
                          "status": "PERMISSION_DENIED",
                          "details": [{"reason": "SERVICE_DISABLED"}]}}
SCOPE = {"error": {"code": 403, "message": "SECRET",
                   "details": [{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]}}


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 4, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        self.data = {"videos": {"v1": {"published_at": "2026-12-30T10:00:00+05:30"}}}
        autonomy.LAST_CREDENTIAL_ATTEMPTS.clear()

    def test_api_disabled_is_distinct_and_leaks_nothing(self):
        with patch.object(autonomy, "_credential",
                          return_value=("tok", "mock", {"https://www.googleapis.com/auth/yt-analytics.readonly"})), \
             patch.object(autonomy, "_query_analytics",
                          side_effect=http_error(403, API_DISABLED)):
            autonomy.refresh_analytics(self.data, self.now, force=True)
        state = self.data["analytics_state"]
        self.assertEqual(state["status"], "api_disabled")
        self.assertEqual(state["dominant_failure_class"], "api_disabled")
        self.assertEqual(state["failures"][0]["google_reason"], "SERVICE_DISABLED")
        self.assertIn("Enable", state["scope_hint"])
        self.assertEqual(state["queries_attempted"], 4)
        self.assertEqual(state["queries_succeeded"], 0)
        self.assertTrue(state["checked_at"])
        self.assertNotIn("SECRET", str(self.data))
        self.assertNotIn("123", str(state["failures"]))

    def test_scope_insufficient_is_awaiting_scope(self):
        with patch.object(autonomy, "_credential",
                          return_value=("tok", "mock", set())), \
             patch.object(autonomy, "_query_analytics",
                          side_effect=http_error(403, SCOPE)):
            autonomy.refresh_analytics(self.data, self.now, force=True)
        state = self.data["analytics_state"]
        self.assertEqual(state["status"], "awaiting_scope")
        self.assertIn("yt-analytics.readonly", state["scope_hint"])

    def test_revoked_token_is_credential_error_not_awaiting_scope(self):
        env = {"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "cs",
               "YOUTUBE_ANALYTICS_REFRESH_TOKEN": "stored",
               "YOUTUBE_FULL_REFRESH_TOKEN": "", "YOUTUBE_REFRESH_TOKEN": ""}
        with patch.dict(os.environ, env), \
             patch.object(autonomy, "_access_token",
                          side_effect=http_error(400, {"error": "invalid_grant",
                                                       "error_description": "SECRET"})):
            autonomy.refresh_analytics(self.data, self.now, force=True)
        state = self.data["analytics_state"]
        self.assertEqual(state["status"], "credential_error")
        outcomes = {(a["source"], a["outcome"]) for a in state["credential_attempts"]}
        self.assertIn(("analytics", "credential_invalid"), outcomes)
        self.assertNotIn("SECRET", str(self.data))
        self.assertNotIn("stored", str(state["credential_attempts"]))

    def test_missing_token_stays_awaiting_scope_with_attempts(self):
        env = {"YOUTUBE_ANALYTICS_REFRESH_TOKEN": "",
               "YOUTUBE_FULL_REFRESH_TOKEN": "", "YOUTUBE_REFRESH_TOKEN": ""}
        with patch.dict(os.environ, env):
            autonomy.refresh_analytics(self.data, self.now, force=True)
        state = self.data["analytics_state"]
        self.assertEqual(state["status"], "awaiting_scope")
        self.assertTrue(all(a["outcome"] == "missing_token"
                            for a in state["credential_attempts"]))

    def test_scope_missing_token_recorded(self):
        env = {"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "cs",
               "YOUTUBE_ANALYTICS_REFRESH_TOKEN": "stored",
               "YOUTUBE_FULL_REFRESH_TOKEN": "", "YOUTUBE_REFRESH_TOKEN": ""}
        with patch.dict(os.environ, env), \
             patch.object(autonomy, "_access_token", return_value="tok"), \
             patch.object(autonomy, "_token_scopes",
                          return_value={"https://www.googleapis.com/auth/youtube.upload"}):
            autonomy.refresh_analytics(self.data, self.now, force=True)
        state = self.data["analytics_state"]
        self.assertEqual(state["status"], "awaiting_scope")
        self.assertIn("scope_missing",
                      {a["outcome"] for a in state["credential_attempts"]})

    def test_reach_credential_error_distinct(self):
        env = {"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "cs",
               "YOUTUBE_ANALYTICS_REFRESH_TOKEN": "stored",
               "YOUTUBE_FULL_REFRESH_TOKEN": "", "YOUTUBE_REFRESH_TOKEN": "",
               "YOUTUBE_COMMUNITY_REFRESH_TOKEN": ""}
        with patch.dict(os.environ, env), \
             patch.object(autonomy, "_access_token",
                          side_effect=http_error(400, {"error": "invalid_grant"})):
            reach_reports.refresh_reach(self.data, self.now, force=True)
        self.assertEqual(self.data["reach_state"]["status"], "credential_error")
        self.assertTrue(self.data["reach_state"]["credential_attempts"])

    def test_classify_unknown_stays_unknown(self):
        info = autonomy.classify_error(ValueError("SECRET"))
        self.assertEqual(info["failure_class"], "unknown")
        self.assertNotIn("SECRET", str(info))


if __name__ == "__main__":
    unittest.main()
