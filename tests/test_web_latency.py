import threading
import unittest
from unittest.mock import patch

from jarvis import web


class WebLatencyTests(unittest.TestCase):
    def test_good_snippets_skip_slow_provider_and_article_downloads(self):
        release = threading.Event()
        snippets = [
            {"url": f"https://example.com/{i}", "title": f"Source {i}", "snippet": f"Fact {i}."}
            for i in range(3)
        ]
        with patch.object(web, "_wikipedia", side_effect=lambda _: release.wait(3)), \
             patch.object(web, "_ddg_instant", return_value=""), \
             patch.object(web, "_ddg_lite", return_value=[]), \
             patch.object(web, "_ddg_html", return_value=snippets), \
             patch.object(web, "_SOURCE_GRACE", 0.03), \
             patch.object(web, "_page_text") as fetch:
            try:
                result = web.search_web("example")
                self.assertIn("Fact 2.", result)
                fetch.assert_not_called()
            finally:
                release.set()

    def test_sparse_results_can_still_read_an_article(self):
        result = {"url": "https://example.com/article", "title": "Source", "snippet": ""}
        with patch.object(web, "_wikipedia", return_value=""), \
             patch.object(web, "_ddg_instant", return_value=""), \
             patch.object(web, "_ddg_html", return_value=[]), \
             patch.object(web, "_ddg_lite", return_value=[result]), \
             patch.object(web, "_page_text", return_value="Article body.") as fetch:
            self.assertEqual(web.search_web("example"), "From Source: Article body.")
            fetch.assert_called_once_with(result["url"], 1600)
