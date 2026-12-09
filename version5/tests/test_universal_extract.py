import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST_PATH = ROOT / "native-host" / "host.py"
SPEC = importlib.util.spec_from_file_location("mediadock_host_universal_tests", HOST_PATH)
HOST = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HOST)


class FakeYoutubeDL:
    def __init__(self, first_error="Unsupported URL"):
        self.first_error = first_error
        self.calls = []

    def extract_info(self, url, download=False, force_generic_extractor=False):
        self.calls.append(bool(force_generic_extractor))
        if not force_generic_extractor:
            raise RuntimeError(self.first_error)
        return {"formats": [{"format_id": "generic-1", "height": 720}]}


class UniversalExtractorTests(unittest.TestCase):
    def test_generic_extractor_fallback_runs_after_unsupported_url(self):
        fake = FakeYoutubeDL()
        info, used_generic = HOST.extract_info_with_fallback(fake, "https://example.test/watch/1")
        self.assertTrue(used_generic)
        self.assertEqual(info["formats"][0]["format_id"], "generic-1")
        self.assertEqual(fake.calls, [False, True])

    def test_http_access_denial_is_not_retried_with_generic_extractor(self):
        fake = FakeYoutubeDL("HTTP Error 403: Forbidden")
        with self.assertRaisesRegex(RuntimeError, "403"):
            HOST.extract_info_with_fallback(fake, "https://example.test/watch/1")
        self.assertEqual(fake.calls, [False])

    def test_hls_master_playlist_extracts_resolution_and_audio_tracks(self):
        source = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",LANGUAGE="en",URI="audio/en.m3u8",DEFAULT=YES
#EXT-X-STREAM-INF:BANDWIDTH=2800000,AVERAGE-BANDWIDTH=2400000,RESOLUTION=1280x720,FRAME-RATE=30.000,CODECS="avc1.64001f,mp4a.40.2",AUDIO="aud"
720p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=854x480,CODECS="avc1.4d401f,mp4a.40.2",AUDIO="aud"
480p/index.m3u8
"""
        result = HOST.inspect_hls_manifest(source, "https://cdn.example.test/master.m3u8")
        self.assertEqual(result["manifestFallback"], "hls")
        self.assertEqual([item["height"] for item in result["videoFormats"]], [720, 480])
        self.assertEqual(result["videoFormats"][0]["mediaDockUrl"], "https://cdn.example.test/720p/index.m3u8")
        self.assertEqual(result["videoFormats"][0]["mediaDockAudioUrl"], "https://cdn.example.test/audio/en.m3u8")
        self.assertEqual(result["audioFormats"][0]["language"], "en")

    def test_hls_audio_only_variant_is_not_mislabeled_as_video(self):
        source = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=128000,CODECS="mp4a.40.2"
audio/only.m3u8
"""
        result = HOST.inspect_hls_manifest(source, "https://cdn.example.test/master.m3u8")
        self.assertEqual(result["videoFormats"], [])
        self.assertEqual(len(result["audioFormats"]), 1)
        self.assertEqual(result["audioFormats"][0]["mediaDockUrl"], "https://cdn.example.test/audio/only.m3u8")

    def test_single_hls_audio_playlist_is_classified_as_audio(self):
        from unittest.mock import patch
        from types import SimpleNamespace

        source = """#EXTM3U
#EXTINF:5,
audio0.ts
#EXTINF:5,
audio1.ts
"""
        parsed = HOST.inspect_hls_manifest(source, "https://cdn.example.test/audio.m3u8")
        with patch.object(HOST, "ensure_ffmpeg"), \
             patch.object(HOST.shutil, "which", return_value="/usr/bin/ffprobe"), \
             patch.object(HOST.subprocess, "run", return_value=SimpleNamespace(
                 returncode=0, stdout='{"streams":[{"codec_type":"audio","codec_name":"aac"}]}', stderr=""
             )):
            result = HOST.enrich_single_hls_media_playlist(
                {"url": "https://cdn.example.test/audio.m3u8", "useCookies": False},
                "https://cdn.example.test/audio.m3u8",
                parsed
            )
        self.assertEqual(result["videoFormats"], [])
        self.assertEqual(result["audioFormats"][0]["format_id"], "mdhls_a_0")

    def test_hls_sample_aes_is_marked_protected(self):
        source = """#EXTM3U
#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://protected-key"
#EXTINF:5,
segment.ts
"""
        result = HOST.inspect_hls_manifest(source, "https://cdn.example.test/master.m3u8")
        self.assertTrue(result["protectedContent"])
        self.assertEqual(result["videoFormats"], [])

    def test_dash_manifest_lists_representations(self):
        source = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period>
<AdaptationSet contentType="video" mimeType="video/mp4">
<Representation id="v1" bandwidth="2500000" width="1280" height="720" codecs="avc1.64001f"/>
<Representation id="v2" bandwidth="900000" width="854" height="480" codecs="avc1.4d401f"/>
</AdaptationSet>
<AdaptationSet contentType="audio" mimeType="audio/mp4" lang="en">
<Representation id="a1" bandwidth="128000" codecs="mp4a.40.2"/>
</AdaptationSet></Period></MPD>"""
        result = HOST.inspect_dash_manifest(source)
        self.assertEqual(result["manifestFallback"], "dash")
        self.assertEqual([item["height"] for item in result["videoFormats"]], [720, 480])
        self.assertEqual(result["audioFormats"][0]["language"], "en")

    def test_dash_content_protection_is_marked_protected(self):
        source = """<MPD><Period><ContentProtection schemeIdUri="urn:uuid:test"/>
<AdaptationSet contentType="video"><Representation height="720" width="1280"/></AdaptationSet>
</Period></MPD>"""
        result = HOST.inspect_dash_manifest(source)
        self.assertTrue(result["protectedContent"])
        self.assertEqual(result["videoFormats"], [])


if __name__ == "__main__":
    unittest.main()
