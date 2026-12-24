"""The studio monitor uses the existing authenticated media route."""
import unittest

from tubepilot.server import _summary


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.project = {
            "id": "episode", "channel": "my-channel", "status": "ready", "updated_at": "sample",
            "outputs": {"video": "video.mp4", "preview": "preview.mp4", "thumbnail": "thumbnail.jpg"},
        }

    def test_prefer_preview_without_changing_thumbnail(self):
        summary = _summary(self.project)
        self.assertEqual(summary["preview_url"], "/media/my-channel/episode/preview.mp4?v=sample")
        self.assertEqual(summary["thumbnail"], "/media/my-channel/episode/thumbnail.jpg?v=sample")

    def test_older_project_can_play_full_render(self):
        self.project["outputs"].pop("preview")
        self.assertEqual(_summary(self.project)["preview_url"], "/media/my-channel/episode/video.mp4?v=sample")

    def test_standalone_short_uses_its_own_output(self):
        self.project.update(format="short", outputs={"shorts": [{"file": "short_1.mp4"}]})
        self.assertEqual(_summary(self.project)["preview_url"], "/media/my-channel/episode/short_1.mp4?v=sample")
        self.project["format"] = "long"
        self.assertIsNone(_summary(self.project)["preview_url"])

    def test_no_preview_of_incomplete_or_cleaned_files(self):
        for changes in ({"status": "editing"}, {"status": "failed"}, {"outputs": {}},
                        {"cleaned": {"reason": "expired"}}, {"channel": None}):
            with self.subTest(changes=changes):
                self.assertIsNone(_summary({**self.project, **changes})["preview_url"])
