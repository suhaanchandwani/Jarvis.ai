import threading
import unittest
from unittest.mock import patch

from jarvis import ui


class BundledUITests(unittest.TestCase):
    @patch.dict("os.environ", {"JARVIS_LAUNCHER_PID": "42"})
    def test_installed_bundle_does_not_rebuild_interface(self):
        with patch.object(ui.os.path, "isfile", return_value=True), \
             patch.object(ui, "_sources_newer_than", return_value=True), \
             patch.object(ui.subprocess, "run") as build, \
             patch.object(ui.subprocess, "Popen") as launch:
            ui.UI(threading.Event())._launch()
        build.assert_not_called()
        launch.assert_called_once()
