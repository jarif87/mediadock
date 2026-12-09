# MediaDock 1.0.0 — Release validation

## Automated validation performed in the build environment

- Manifest JSON parses and remains at version `1.0.0`.
- Manifest-referenced scripts, HTML, CSS and icons exist.
- `page-bridge.js` runs in MAIN world at `document_start`; `content.js` remains isolated.
- MAIN-world bridge observes Fetch/XHR response MIME types and Resource Timing; it reads only bounded clones of JSON responses to find explicit manifest URLs and never consumes the page's original response.
- Content detection supports direct media MIME and extensionless URLs only when a real media response MIME is observed; a video/audio element alone is not treated as proof of MP4/MP3.
- HLS/DASH manifests are distinct from `.ts`/`.m4s` segments.
- Popup quality inspection tries observed manifests before the generic page URL.
- Direct video/audio browser/DOM resources use the native fetch + FFmpeg conversion path.
- Direct subtitle resources retain the SRT conversion path.
- Session namespace is `md100_tab_`.
- Generic document/archive/image/program downloader features remain excluded.
- Media success requires ffprobe stream verification or valid SRT cue/timing validation.

## Required live tests on the target browser

- Install/reload on Chrome and Edge on Windows.
- Verify native host ping, Deno, FFmpeg and ffprobe detection.
- Test direct MP4, extensionless video URL, direct MP3/audio URL and direct SRT/VTT.
- Test an HLS master manifest with multiple resolutions.
- Test a DASH manifest with separate audio/video streams.
- Test an iframe player and nested cross-origin iframe where injection is allowed.
- Test a player using Fetch/XHR and one using MSE.
- Test a signed-in source with explicit opt-in to the user's own browser cookies.
- Test HTTP 403 and confirm that the UI reports failure rather than success.
- Verify output files with a separate media player and inspect the SRT text.

## Known limitations

No extension can guarantee extraction from every website. DRM-protected, restricted, unsupported, browser-only, blob/MSE-buffer-only or POST-authenticated sources may remain unavailable. MediaDock does not bypass DRM or site access controls. A segment URL is not a complete video; a usable manifest or extractor source is required to resolve segmented streams.

## Test results for this archive

- Python unit tests: **50 passed**.
- JavaScript syntax checks with Node.js: passed for all extension JS files.
- Python compilation: passed.
- Manifest, asset references, extension ID/native-host ID match: passed.
- Local HTTP direct-video smoke test: passed; FFmpeg produced an MP4 verified by ffprobe.
- Local HTTP direct-audio smoke test: passed; FFmpeg produced an MP3 verified by ffprobe.
- Local HTTP WebVTT-to-SRT smoke test: passed; generated SRT passed cue/timing validation.
- Live Chrome/Edge installation and third-party website tests: **not performed** in this build environment.
- yt-dlp website extraction could not be live-tested in this environment because yt-dlp is not installed here; the Windows installer builds the helper with `yt-dlp[default]` and yt-dlp EJS.

## Additional corrective checks in this package

- Extensionless `<video>` URLs are no longer mislabeled as MP4 without a file extension or response MIME.
- HTTP 206 responses are not automatically discarded; only known HLS/DASH fragment types are treated as fragments.
- Inline player configuration and bounded JSON API response text are scanned for explicit HLS/DASH manifest URLs.
- Download job display is consolidated in the extension popup; the duplicate manager page is removed.
- Windows helper installation uses a stable `%LOCALAPPDATA%\\Programs\\MediaDock\\mediadock_host.exe` path.
- The BAT remains a one-time installer for normal use; re-run only to repair/update the native helper or its tools.
- Network response detection also recognizes supported media filenames in `Content-Disposition` when the URL has no extension and the MIME type is generic.\n