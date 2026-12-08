import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class MediaDetectionTests(unittest.TestCase):
    def test_manifest_has_main_world_bridge_and_isolated_content_script(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        scripts = manifest["content_scripts"]
        self.assertEqual(scripts[0]["js"], ["page-bridge.js"])
        self.assertEqual(scripts[0]["world"], "MAIN")
        self.assertEqual(scripts[1]["js"], ["content.js"])
        self.assertEqual(scripts[1]["world"], "ISOLATED")
        self.assertEqual(scripts[0]["run_at"], "document_start")

    def test_no_generic_file_downloader_or_file_capture(self):
        background = (ROOT / "background.js").read_text(encoding="utf-8")
        host = (ROOT / "native-host" / "host.py").read_text(encoding="utf-8")
        self.assertNotIn("download_file", background)
        self.assertNotIn("download_file", host)
        self.assertNotIn("DIRECT_EXTENSIONS", background)
        self.assertIn("routeMediaDownloads", background)

    def test_only_video_audio_subtitle_extensions_are_in_content_script(self):
        source = (ROOT / "content.js").read_text(encoding="utf-8")
        for extension in ("mp4", "mp3", "vtt", "srt", "m3u8", "mpd"):
            self.assertIn(extension, source)
        for extension in ("pdf", "zip", "exe", "jpg", "json"):
            self.assertNotIn(f'"{extension}"', source)

    def test_page_bridge_observes_fetch_xhr_and_performance_without_consuming_body(self):
        source = (ROOT / "page-bridge.js").read_text(encoding="utf-8")
        self.assertIn("originalFetch.apply(this, args)", source)
        self.assertIn("XMLHttpRequest.prototype.open", source)
        self.assertIn('observe({ type: "resource", buffered: true })', source)
        self.assertNotIn("response.clone().text()", source)

    def test_background_only_accepts_media_types(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("if (!MEDIA_EXTENSIONS.has(ext) || !kind", source)
        self.assertNotIn("DIRECT_EXTENSIONS", source)
        self.assertNotIn("Content-Disposition", source)

    def test_fresh_session_namespace(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn('const STATE_PREFIX = "md430_tab_";', source)

    def test_http_access_denials_are_recorded(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("[401, 403, 429, 451]", source)
        self.assertIn("returned HTTP", source)

    def test_popup_has_only_video_audio_subtitles(self):
        popup = (ROOT / "popup.html").read_text(encoding="utf-8")
        self.assertIn('data-tab="video"', popup)
        self.assertIn('data-tab="audio"', popup)
        self.assertIn('data-tab="subtitles"', popup)
        self.assertNotIn('data-tab="files"', popup)
        self.assertNotIn('id="filesPanel"', popup)

    def test_manager_has_no_manual_generic_url_download(self):
        manager = (ROOT / "manager.html").read_text(encoding="utf-8")
        js = (ROOT / "manager.js").read_text(encoding="utf-8")
        self.assertNotIn('id="url"', manager)
        self.assertNotIn("chrome.downloads", js)
        self.assertIn('md430_tab_', js)

    def test_manifest_referenced_assets_exist(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        for icon in manifest.get("icons", {}).values():
            self.assertTrue((ROOT / icon).is_file(), icon)
        for action_icon in manifest.get("action", {}).get("default_icon", {}).values():
            self.assertTrue((ROOT / action_icon).is_file(), action_icon)
        for script in manifest.get("background", {}).get("service_worker", "").split():
            if script:
                self.assertTrue((ROOT / script).is_file(), script)
        for entry in manifest.get("content_scripts", []):
            for script in entry.get("js", []):
                self.assertTrue((ROOT / script).is_file(), script)

    def test_manifest_version(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "4.3.0")

if __name__ == "__main__":
    unittest.main()
