import unittest


class DuoSettingConsistencyTests(unittest.TestCase):
    def test_resolved_setting_is_authoritative_and_unresolved_setting_is_inferred(self):
        from astra_v2.pillow_scene_direction import story_setting

        # The compositor's resolved environment is authoritative even when
        # narration mentions another place; the renderer must not swap sets.
        self.assertEqual(
            story_setting({
                'speech': 'They arrived at the library.',
                'story_environment': 'harbor',
            }),
            'harbor',
        )

        # Without a resolved environment, a location stated in narration is
        # still available to the scene-setting inference.
        self.assertEqual(
            story_setting({'speech': 'They arrived at the library.'}),
            'library',
        )

        # Incidental props do not replace an already resolved setting.
        self.assertEqual(
            story_setting({
                'speech': 'The fox carried a book.',
                'story_environment': 'harbor',
            }),
            'harbor',
        )


if __name__ == '__main__':
    unittest.main()
