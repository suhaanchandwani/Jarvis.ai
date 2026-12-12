import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jarvis import apps, intent


class NavigationTests(unittest.TestCase):
    def test_site_and_followup_use_the_default_browser(self):
        with patch.object(apps, "_recent_site", ("", 0)), patch.object(apps, "mac_run", return_value=Mock(returncode=0)) as run:
            self.assertEqual(intent.handle("Hey Jarvis, could you open YouTube?"), "Opening YouTube.")
            run.assert_called_with(["open", "https://www.youtube.com/"])
            intent.handle("Now search for jazz & blues there")
            run.assert_called_with(["open", "https://www.youtube.com/results?search_query=jazz+%26+blues"])

    def test_explicit_destination_and_case_sensitive_paths(self):
        self.assertEqual(intent.parse("take me to example.org/AbC"), ("open_app", {"app":"example.org/AbC","query":""}))
        self.assertEqual(intent.parse("open YouTube and then search for Live Jazz")[1]["query"], "Live Jazz")
        self.assertEqual(intent.parse("open Music")[1]["app"], "music")
        self.assertEqual(intent.parse("open my Music folder")[0], "_finder")

    def test_failed_open_does_not_set_context(self):
        with patch.object(apps, "_recent_site", ("", 0)), patch.object(apps, "mac_run", return_value=Mock(returncode=1)):
            self.assertIn("couldn't", apps.open_app("YouTube"))
            self.assertIsNone(apps.navigation("now search for jazz"))

    def test_finder_requires_one_match(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(apps.Path, "home", return_value=Path(temp)), patch.object(apps, "mac_run", return_value=Mock(returncode=0)) as run:
            folder = Path(temp) / "Downloads"
            folder.mkdir()
            for name in ("notes.pdf", "notes draft.pdf"):
                (folder / name).touch()
            self.assertIn("2 matches", intent.handle("show me note in Downloads"))
            run.assert_not_called()
            intent.handle("the second one")
            run.assert_called_with(["open", "-R", str(folder / "notes.pdf")])
            intent.handle("reveal notes.pdf in Downloads")
            run.assert_called_with(["open", "-R", str(folder / "notes.pdf")])

    def test_open_named_folder_from_spotlight(self):
        path = str(Path.home() / "Downloads" / "sample archive")
        with patch.object(apps, "mac_run", side_effect=[
            Mock(returncode=0, stdout=path + "\0"), Mock(returncode=0),
        ]) as run:
            self.assertEqual(intent.handle("Take me to my Sample Archive folder."), "Opened sample archive.")
            run.assert_called_with(["open", path])
