import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class MediaDownloadCaptureTests(unittest.TestCase):
    def test_capture_is_enabled_for_media_only(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("downloads", manifest["permissions"])
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("function mediaDownloadDetails(item)", source)
        self.assertIn("function mediaDownloadEligible(item, enabled)", source)
        self.assertIn("MEDIA_EXTENSIONS.has(ext)", source)
        self.assertNotIn("download_file", source)
        self.assertNotIn("routeBrowserDownloads", source)

    def test_original_download_falls_back_when_native_capture_fails(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("async function resumeBrowserDownload(downloadId)", source)
        self.assertIn("await resumeBrowserDownload(item.id)", source)
        self.assertIn('finishMediaRoute(message.jobId, "fallback")', source)

    def test_media_download_listener_is_registered(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("chrome.downloads.onCreated.addListener(item =>", source)
        self.assertIn("routeMediaDownload(item)", source)

    def test_settings_describe_limited_media_capture(self):
        html = (ROOT / "options.html").read_text(encoding="utf-8")
        js = (ROOT / "options.js").read_text(encoding="utf-8")
        self.assertIn('id="routeMediaDownloads"', html)
        self.assertIn("does not replace the browser's global download manager", html)
        self.assertIn("routeMediaDownloads: true", js)

if __name__ == "__main__":
    unittest.main()
