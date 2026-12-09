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
        self.assertIn("response.clone().body?.getReader()", source)
        self.assertIn("512 * 1024", source)

    def test_fetch_observer_handles_rejections_without_replacing_page_promise(self):
        source = (ROOT / "page-bridge.js").read_text(encoding="utf-8")
        self.assertIn('void result.catch(() => undefined);', source)
        self.assertIn('}, () => undefined).catch(() => undefined);', source)
        self.assertIn('return result;', source)

    def test_resolution_cards_have_distinct_accent_colors(self):
        popup = (ROOT / "popup.js").read_text(encoding="utf-8")
        css = (ROOT / "popup.css").read_text(encoding="utf-8")
        self.assertIn('const VIDEO_QUALITY_ACCENTS = new Map([', popup)
        self.assertIn('style="--quality-accent:${accent}"', popup)
        self.assertIn('var(--quality-accent', css)

    def test_background_only_accepts_media_types(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("if (!MEDIA_EXTENSIONS.has(ext) || !kind", source)
        self.assertNotIn("DIRECT_EXTENSIONS", source)
        self.assertNotIn("Content-Disposition", source)

    def test_fresh_session_namespace(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn('const STATE_PREFIX = "md100_tab_";', source)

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

    def test_download_manager_is_not_a_separate_page(self):
        popup = (ROOT / "popup.html").read_text(encoding="utf-8")
        self.assertNotIn("manager.html", popup)
        self.assertTrue((ROOT / "popup.html").is_file())
        self.assertFalse((ROOT / "manager.html").exists())
        self.assertFalse((ROOT / "manager.js").exists())
        self.assertIn('id="jobsList"', popup)
        self.assertIn('class="collapsible-section"><summary><span><strong>Direct file fallback', popup)

    def test_windows_native_helper_uses_a_stable_install_path(self):
        source = (ROOT / "native-host" / "install-windows.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $InstallDirectory "mediadock_host.exe"', source)
        self.assertNotIn('$InstallStamp = Get-Date', source)
        self.assertIn("You do not need to run this installer again for normal use.", source)

    def test_network_detection_uses_content_disposition_filename(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("responseFilename(getHeader(\"content-disposition\"))", source)
        self.assertIn("extensionFromFilename(dispositionName)", source)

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

    def test_page_bridge_resolves_relative_manifest_urls_against_api_response_url(self):
        source = (ROOT / "page-bridge.js").read_text(encoding="utf-8")
        self.assertIn("baseUrl || location.href", source)
        self.assertIn("emit(candidate,", source)
        self.assertIn("FETCH_MANIFEST", source)
        self.assertIn("text\\/plain", source)

    def test_popup_passes_manifest_extension_and_frame_referer(self):
        popup = (ROOT / "popup.js").read_text(encoding="utf-8")
        background = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("mediaUrl, mediaExt, referer:", popup)
        self.assertIn("state.analysisReferer || state.pageUrl", background)
        self.assertIn("item.referer || state.pageUrl", background)
        self.assertIn('manifestFallback: String(state.formats?.manifestFallback || "")', background)
        self.assertIn("forceGeneric: Boolean(state.formats?.forceGeneric)", background)

    def test_signed_media_urls_are_refreshed_when_tokens_change(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn("Refresh signed/expiring URLs", source)
        self.assertIn("alreadyKnown.url = url", source)

    def test_manifest_version(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "1.0.2")

    def test_page_bridge_uses_response_mime_and_does_not_guess_from_initiator(self):
        source = (ROOT / "page-bridge.js").read_text(encoding="utf-8")
        self.assertIn('response.headers?.get("content-type")', source)
        self.assertIn('emit(entry.name, "", "PERFORMANCE")', source)
        self.assertIn('emit(responseUrl, mime, "FETCH")', source)
        self.assertIn("Resource Timing exposes initiatorType", source)
        self.assertIn('dash\\+xml', source)
        self.assertIn("emitManifestReferences", source)
        self.assertNotIn("statusCode === 206", source)
        self.assertNotIn("response.clone().arrayBuffer()", source)

    def test_content_detects_extensionless_video_and_audio_element_sources(self):
        source = (ROOT / "content.js").read_text(encoding="utf-8")
        self.assertIn('tag === "video"', source)
        self.assertIn('tag === "audio"', source)
        self.assertIn('if (!sourceExt) return;', source)
        self.assertIn('sourceExt', source)
        self.assertIn('segmentExtensions.has(ext)', source)
        self.assertIn("addManifestReferences", source)

    def test_background_does_not_list_partial_byte_ranges_as_complete_files(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertNotIn('details.statusCode === 206 && contentRange', source)
        self.assertIn('HTTP 206 only means "partial response"', source)
        self.assertIn('FRAGMENT_EXTENSIONS.has(pathExt)', source)

    def test_popup_checks_observed_manifests_before_page_url(self):
        source = (ROOT / "popup.js").read_text(encoding="utf-8")
        self.assertIn('slice(-3).reverse()', source)
        self.assertIn('recentManifests.map(item => ({ url: item.url, ext: item.ext, referer: item.referer }))', source)


    def test_popup_does_not_wait_for_helper_ping_before_first_scan(self):
        source = (ROOT / "popup.js").read_text(encoding="utf-8")
        self.assertIn("async function initializePopup()", source)
        self.assertIn("void analyzePage()", source)
        self.assertNotIn("Promise.all([loadState(), pingHelper()", source)
        self.assertIn("function scheduleStateRefresh()", source)

    def test_scan_uses_bounded_recent_manifests(self):
        source = (ROOT / "popup.js").read_text(encoding="utf-8")
        self.assertIn("slice(-3).reverse()", source)

    def test_metadata_scan_has_faster_retry_policy_than_downloads(self):
        source = (ROOT / "native-host" / "host.py").read_text(encoding="utf-8")
        scan = source.split("def list_formats(request):", 1)[1].split("def ensure_ffmpeg():", 1)[0]
        self.assertIn('"socket_timeout": 15', scan)
        self.assertIn('"retries": 2', scan)
        self.assertIn('"extractor_retries": 2', scan)

    def test_extensionless_media_elements_are_not_guessed_as_mp4(self):
        source = (ROOT / "content.js").read_text(encoding="utf-8")
        self.assertIn("if (!sourceExt) return;", source)
        self.assertNotIn('mediaKind === "video" ? "mp4"', source)

    def test_json_and_inline_player_configs_are_scanned_for_manifests(self):
        bridge = (ROOT / "page-bridge.js").read_text(encoding="utf-8")
        content = (ROOT / "content.js").read_text(encoding="utf-8")
        self.assertIn("inspectJsonResponse", bridge)
        self.assertIn("emitManifestReferences", bridge)
        self.assertIn("INLINE_PLAYER_CONFIG", content)

    def test_206_byte_range_responses_are_not_discarded_as_fragments(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn('HTTP 206 only means "partial response"', source)
        self.assertNotIn('(details.statusCode === 206 && contentRange)', source)

    def test_stream_segments_are_not_added_as_complete_media(self):
        source = (ROOT / "background.js").read_text(encoding="utf-8")
        self.assertIn('message?.type === "MEDIADOCK_STREAM_SEGMENT"', source)
        self.assertIn('FRAGMENT_EXTENSIONS.has(pathExt)', source)
        self.assertIn('individual segments are not treated as complete videos', source)

if __name__ == "__main__":
    unittest.main()
