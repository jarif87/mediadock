# MediaDock 1.0.1 — Release validation

## Automated checks completed

- Manifest JSON parses and version is `1.0.1`; extension key is retained to preserve the existing extension ID.
- Manifest-referenced scripts, HTML, CSS and icons exist.
- JavaScript syntax checks pass for all extension JS files.
- Python compilation passes.
- Python unit tests: **64 passed**.
- HLS FFmpeg input arguments include `allowed_extensions=ALL`, `allowed_segment_extensions=ALL`, and `extension_picky=0`.
- HLS nested protocol whitelist includes HTTP/HTTPS, TCP/TLS, crypto and data, and excludes local `file`.
- Full `run_manifest_fallback_download` local HTTP regression with a custom `.chunk` segment filename succeeds; ffprobe verifies the MP4 video stream.
- Existing HLS/DASH parsers, direct-media flow, output verification and DRM checks remain covered by tests.

## Required manual checks on the user's Windows browser

1. Load the `MediaDock_1.0.1` unpacked extension.
2. Close Edge/Chrome and run `INSTALL-MEDIADOCK-WINDOWS.bat` as Administrator once; it rebuilds the native helper from the included updated source.
3. Restart the browser and confirm MediaDock shows **Connected**.
4. Re-test the same third-party page that previously failed with `not in allowed_segment_extensions`.
5. Test direct MP4, HLS with normal `.ts` segments, HLS with custom/extensionless segment names, DASH, audio-only HLS and subtitles.
6. If a site still fails, use Diagnostics → Copy diagnostics. Never share cookies, authorization headers or signed query tokens.

## Known limitations

No extension can guarantee extraction from every website. DRM-protected, restricted, expired, POST-only, unsupported, inaccessible-frame or browser-buffer-only sources may remain unavailable. MediaDock does not bypass DRM or website access controls.
