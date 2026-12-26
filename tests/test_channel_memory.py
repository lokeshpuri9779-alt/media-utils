import unittest

from channel_memory import channel_dataset, build_channel_memory
from channel_state import canonical_channel_key


class ChannelMemoryTests(unittest.TestCase):
    def setUp(self):
        self.data = {"videos": {
            "legacy": {"genre": "space"},
            "ray": {"genre": "fiction", "channel_key": "rayvan"},
            "loki_alias": {"genre": "tech", "channel_key": "channel2"},
        }}

    def test_unified_profile_inherits_all_same_channel_history(self):
        scoped = channel_dataset(self.data, "rayvan")
        self.assertEqual(set(scoped["videos"]), {"legacy", "ray", "loki_alias"})

    def test_legacy_channel2_name_resolves_to_unified_profile(self):
        scoped = channel_dataset(self.data, "channel2")
        self.assertEqual(set(scoped["videos"]), {"legacy", "ray", "loki_alias"})

    def test_all_display_names_resolve_to_one_channel_identity(self):
        self.assertEqual(canonical_channel_key("rayvan"), "rayvan")
        self.assertEqual(canonical_channel_key("channel2"), "rayvan")
        self.assertEqual(canonical_channel_key("loki"), "rayvan")
        self.assertEqual(canonical_channel_key("loki_the_game_changer"), "rayvan")

    def test_alias_memory_uses_canonical_channel_key(self):
        memory = build_channel_memory(self.data, "channel2")
        self.assertEqual(memory["channel_key"], "rayvan")
        self.assertEqual(memory["video_count"], 3)
        self.assertFalse(memory["guardrails"]["cross_channel_training"])


if __name__ == "__main__":
    unittest.main()
