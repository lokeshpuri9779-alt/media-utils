import astra_v2.preflight as preflight


def test_reconcile_only_mode_never_checks_render_due_or_starts_generation(monkeypatch):
    state = {
        "version": 2,
        "day": "2026-12-05",
        "attempts": 1,
        "confirmed_today": 0,
        "last_outcome": "quality_skip",
        "pending": {
            "video-processing-1": {
                "content_id": "story-1",
                "title": "A pending story",
                "uploaded_at": "2026-12-05T10:00:00+00:00",
            }
        },
        "published": {},
    }

    class FakeYoutube:
        def __init__(self, expected_id):
            assert expected_id == "UC1234567890123456789012"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def authorize(self):
            return {"id": "UC1234567890123456789012"}

        def status(self, video_id):
            assert video_id == "video-processing-1"
            return {"privacyStatus": "public", "uploadStatus": "uploaded"}

    monkeypatch.setenv("ASTRA_RECONCILE_ONLY", "1")
    monkeypatch.setenv("ASTRA_CHANNEL", "rayvan")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(preflight, "read_json", lambda path: state)
    monkeypatch.setattr(preflight, "state_for_day", lambda value: value)
    writes = []
    monkeypatch.setattr(preflight, "write_json", lambda path, value: writes.append((path, value)))
    monkeypatch.setattr(preflight, "Youtube", FakeYoutube)
    monkeypatch.setattr(preflight, "channel_config", lambda: ("rayvan", "UC1234567890123456789012"))
    monkeypatch.setattr(
        preflight,
        "due",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("render due must not run")),
    )


    report = preflight.main()

    assert report["outcome"] == "processing"
    assert report["render_due"] is False
    assert report["reason"] == "status_reconciliation_only"
    assert report["pending_video_ids"] == ["video-processing-1"]
    assert state["last_outcome"] == "quality_skip"
    assert all(path != preflight.STATE_FILE for path, _ in writes)
    assert state["pending"]["video-processing-1"]
