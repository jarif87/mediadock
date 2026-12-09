import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "native-host"))
import host

class FakeStdin:
    def __init__(self, value):
        self.buffer = io.BytesIO(value)

class FakeStdout:
    def __init__(self):
        self.buffer = io.BytesIO()

class HostTests(unittest.TestCase):
    def test_accepts_http_url(self):
        self.assertEqual(host.validate_url("https://example.com/watch?v=1"), "https://example.com/watch?v=1")

    def test_rejects_non_http_url(self):
        with self.assertRaises(ValueError):
            host.validate_url("file:///etc/passwd")

    def test_rejects_embedded_credentials(self):
        with self.assertRaises(ValueError):
            host.validate_url("https://user:pass@example.com/video")

    def test_compacts_format_metadata(self):
        value = host.compact_format({"format_id": 137, "height": 1080, "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4"})
        self.assertEqual(value["format_id"], "137")
        self.assertEqual(value["height"], 1080)
        self.assertEqual(value["acodec"], "none")

    def test_video_only_format_adds_audio(self):
        info = {"formats": [{"format_id": "137", "vcodec": "avc1", "acodec": "none"}]}
        self.assertEqual(host.selected_format_spec(info, {"formatId": "137"}), "137+bestaudio/best")

    def test_progressive_format_does_not_add_audio(self):
        info = {"formats": [{"format_id": "22", "vcodec": "avc1", "acodec": "mp4a"}]}
        self.assertEqual(host.selected_format_spec(info, {"formatId": "22"}), "22")

    def test_rejects_stale_format(self):
        with self.assertRaises(ValueError):
            host.selected_format_spec({"formats": []}, {"formatId": "137"})

    def test_blocks_drm_format(self):
        info = {"formats": [{"format_id": "drm1", "vcodec": "avc1", "acodec": "none", "has_drm": True}]}
        with self.assertRaisesRegex(RuntimeError, "Protected content"):
            host.selected_format_spec(info, {"formatId": "drm1"})

    def test_redacts_url_query_in_errors(self):
        value = host.safe_error("HTTP 403 https://media.example/video?token=secret&sig=secret")
        self.assertNotIn("secret", value)
        self.assertIn("media.example", value)

    def test_youtube_requires_supported_deno(self):
        with patch.object(host, "deno_is_ready", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "Deno 2.3"):
                host.require_youtube_runtime("https://www.youtube.com/watch?v=abc")

    def test_non_youtube_does_not_require_deno(self):
        with patch.object(host, "deno_is_ready", return_value=False):
            host.require_youtube_runtime("https://example.com/watch/abc")

    def test_ffmpeg_hls_inputs_accept_nonstandard_segment_extensions_without_local_files(self):
        with patch.object(host, "ffmpeg_cookie_option", return_value=""):
            args = host.ffmpeg_input_args(
                {"referer": "https://player.example/watch/1", "userAgent": "MediaDock test"},
                "https://cdn.example/master.m3u8?token=redacted"
            )
        self.assertIn("-allowed_segment_extensions", args)
        self.assertEqual(args[args.index("-allowed_segment_extensions") + 1], "ALL")
        self.assertIn("-extension_picky", args)
        self.assertEqual(args[args.index("-extension_picky") + 1], "0")
        self.assertIn("-allowed_extensions", args)
        self.assertIn("-protocol_whitelist", args)
        protocols = args[args.index("-protocol_whitelist") + 1].split(",")
        self.assertIn("https", protocols)
        self.assertNotIn("file", protocols)
        self.assertEqual(args[-2:], ["-i", "https://cdn.example/master.m3u8?token=redacted"])

    def test_cookie_access_is_opt_in(self):
        self.assertEqual(host.cookie_params({}), {})
        self.assertIn("cookiesfrombrowser", host.cookie_params({"useCookies": True, "browser": "edge"}))

    def test_uses_user_selected_output_directory(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            result = host.output_directory({"outputDirectory": directory})
            self.assertEqual(result, Path(directory).resolve())
            self.assertTrue(result.is_dir())

    def test_default_output_directory_is_created(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            with patch.object(host.Path, "home", return_value=Path(home)):
                result = host.output_directory({})
            self.assertEqual(result, Path(home) / "Downloads" / "MediaDock")
            self.assertTrue(result.is_dir())

    def test_lists_all_video_audio_and_subtitle_formats(self):
        formats = [
            {"format_id": "v360", "height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "tbr": 500},
            {"format_id": "v720", "height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "tbr": 1500},
            {"format_id": "v1080", "height": 1080, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "tbr": 3000},
            {"format_id": "a128", "vcodec": "none", "acodec": "mp4a", "ext": "m4a", "tbr": 128},
        ]
        info = {"title": "Test", "formats": formats, "subtitles": {"en": [{"name": "English"}]}, "automatic_captions": {"es": [{"name": "Spanish"}]}}
        class FakeYDL:
            def __init__(self, options):
                self.options = options
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def extract_info(self, url, download=False):
                return info
        with patch.object(host, "YoutubeDL", FakeYDL), patch.object(host, "require_youtube_runtime"):
            result = host.list_formats({"url": "https://example.com/watch/1"})
        self.assertEqual([item["height"] for item in result["videoFormats"]], [1080, 720, 360])
        self.assertEqual(len(result["audioFormats"]), 1)
        self.assertEqual({(item["code"], item["automatic"]) for item in result["subtitleLanguages"]}, {("en", False), ("es", True)})

    def test_srt_output_verification_requires_timing_and_cue_text(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            valid = Path(directory) / "valid.srt"
            valid.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
            self.assertTrue(host.verify_media_output(valid, "subtitle"))
            invalid = Path(directory) / "invalid.srt"
            invalid.write_text("not a subtitle", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "valid SRT timing"):
                host.verify_media_output(invalid, "subtitle")

    def test_media_output_verification_uses_ffprobe_stream_type(self):
        import tempfile
        class FakeResult:
            returncode = 0
            stdout = '{"streams":[{"codec_type":"video"}]}'
            stderr = ""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "video.mp4"
            path.write_bytes(b"media")
            with patch.object(host.shutil, "which", return_value="ffprobe"), patch.object(host.subprocess, "run", return_value=FakeResult()):
                self.assertTrue(host.verify_media_output(path, "video"))
                with self.assertRaisesRegex(RuntimeError, "does not contain a readable audio stream"):
                    host.verify_media_output(path, "audio")

    def test_vtt_to_srt_conversion(self):
        source = "WEBVTT\n\n00:00:01.000 --> 00:00:02.500 align:start\nHello &amp; welcome\n"
        result = host.convert_vtt_text(source)
        self.assertIn("1\n00:00:01,000 --> 00:00:02,500\nHello & welcome", result)

    def test_vtt_to_srt_handles_optional_hours(self):
        source = "WEBVTT\n\n00:12.250 --> 00:14.000\nSubtitle line\n"
        result = host.convert_vtt_text(source)
        self.assertIn("00:00:12,250 --> 00:00:14,000", result)


    def test_windows_folder_picker_uses_powershell_sta_dialog(self):
        import tempfile
        class FakeResult:
            returncode = 0
            stderr = ""
            def __init__(self, stdout):
                self.stdout = stdout
        with tempfile.TemporaryDirectory() as directory:
            selected = Path(directory) / "Chosen folder"
            selected.mkdir()
            with patch.object(host.sys, "platform", "win32"), patch.object(host.shutil, "which", return_value="powershell.exe"), patch.object(host.subprocess, "run", return_value=FakeResult(str(selected))) as run:
                result = host.choose_output_directory(directory)
            self.assertEqual(Path(result), selected.resolve())
            command = run.call_args.args[0]
            self.assertIn("-STA", command)
            self.assertIn("System.Windows.Forms.FolderBrowserDialog", command[-1])
            self.assertNotIn("tkinter", command[-1].lower())


    def test_native_message_framing(self):
        payload = json.dumps({"command": "ping"}).encode()
        framed = len(payload).to_bytes(4, "little") + payload
        with patch.object(host.sys, "stdin", FakeStdin(framed)):
            self.assertEqual(host.read_message(), {"command": "ping"})

    def test_rejects_generic_file_job_kind(self):
        with patch.object(host, "YoutubeDL", object()), patch.object(host, "require_youtube_runtime"):
            with self.assertRaisesRegex(ValueError, "only downloads video, audio and subtitles"):
                host.run_download({"url": "https://example.com/file", "kind": "file"}, host.threading.Event())

    def test_direct_download_worker_uses_native_media_conversion_path(self):
        request = {"command": "download_direct", "kind": "video", "jobId": "direct123", "tabId": 4}
        expected = {"outputPath": "C:/MediaDock/test.mp4", "filename": "test.mp4", "kind": "video"}
        with patch.object(host, "run_direct_media", return_value=expected) as direct, patch.object(host, "send_message") as send:
            host.download_worker(request, host.threading.Event())
        direct.assert_called_once()
        self.assertEqual(send.call_args.args[0]["type"], "JOB_DONE")
        self.assertEqual(send.call_args.args[0]["outputPath"], expected["outputPath"])

    def test_direct_media_fetches_then_verifies_mp4_output(self):
        import tempfile
        class FakeResponse:
            status = 200
            headers = {"Content-Type": "video/mp4", "Content-Length": "10"}
            def __init__(self): self.chunks = [b"fake-media", b""]
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def getcode(self): return 200
            def read(self, size=-1): return self.chunks.pop(0)
        class FakeOpener:
            def open(self, request, timeout=60):
                self.request = request
                return FakeResponse()
        class FakeProcess:
            returncode = 0
            def poll(self): return 0
            def wait(self, timeout=None): return 0
        with tempfile.TemporaryDirectory() as directory:
            opener = FakeOpener()
            def fake_popen(command, stdout=None, stderr=None):
                Path(command[-1]).write_bytes(b"verified mp4")
                return FakeProcess()
            with patch.object(host, "ensure_ffmpeg"), \
                 patch.object(host, "output_directory", return_value=Path(directory)), \
                 patch.object(host.urllib.request, "build_opener", return_value=opener), \
                 patch.object(host.shutil, "which", side_effect=lambda name: "/fake/ffmpeg" if name == "ffmpeg" else "/fake/ffprobe"), \
                 patch.object(host.subprocess, "Popen", side_effect=fake_popen), \
                 patch.object(host, "verify_media_output", return_value=True), \
                 patch.object(host, "send_message"):
                result = host.run_direct_media({
                    "url": "https://cdn.example/media?id=123", "kind": "video", "jobId": "direct123",
                    "tabId": 4, "title": "Example clip", "referer": "https://site.example/watch/1",
                    "sourceExt": "mp4", "useCookies": False
                }, host.threading.Event())
            self.assertTrue(Path(result["outputPath"]).is_file())
            self.assertEqual(Path(result["outputPath"]).suffix, ".mp4")
            self.assertEqual(opener.request.get_header("Referer"), "https://site.example/watch/1")

    def test_native_message_output_framing(self):
        fake = FakeStdout()
        with patch.object(host.sys, "stdout", fake):
            host.send_message({"type": "PING_RESULT", "ok": True})
        raw = fake.buffer.getvalue()
        length = int.from_bytes(raw[:4], "little")
        self.assertEqual(json.loads(raw[4:4 + length]), {"type": "PING_RESULT", "ok": True})

if __name__ == "__main__":
    unittest.main()
