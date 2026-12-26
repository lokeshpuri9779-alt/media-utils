import os
import unittest
from unittest.mock import patch

from channel_state import canonical_channel_key, namespace, profile


class ChannelStateAliasTests(unittest.TestCase):
    def test_legacy_and_display_aliases_share_one_profile(self):
        for alias in ("rayvan", "channel2", "loki", "loki_the_game_changer"):
            with self.subTest(alias=alias):
                with patch.dict(os.environ, {"ASTRA_CHANNEL": alias}, clear=False):
                    self.assertEqual(canonical_channel_key(), "rayvan")
                    self.assertEqual(namespace(), "rayvan")
                    selected = profile()
                    self.assertEqual(selected["key"], "rayvan")
                    self.assertEqual(selected["expected_channel_id"], "UCc9fHSuRnqq_C2C0DpLyRRg")

    def test_unknown_alias_fails_closed(self):
        with self.assertRaises(RuntimeError):
            canonical_channel_key("unrecognized-channel")


if __name__ == "__main__":
    unittest.main()
