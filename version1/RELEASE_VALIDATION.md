# MediaDock 4.3.0 release validation

## Static validation targets

- Manifest JSON parses and reports version 4.3.0.
- Manifest-referenced scripts, HTML, CSS and icons exist.
- `page-bridge.js` runs in MAIN world at document_start; `content.js` remains isolated.
- Browser capture is limited to direct video/audio/subtitle media types.
- No generic file downloader, Files tab, arbitrary URL download input, or document/archive/image/program categories remain.
- Network capture ignores incidental page assets and records media MIME/extension responses plus HLS/DASH manifests.
- Session namespace is `md430_tab_`.
- Media success requires ffprobe stream verification or valid SRT cue/timing validation.
- HTTP 401/403/429/451 responses are surfaced in the diagnostics timeline.

## Required live tests on the target browser

- Install/reload on Chrome and Edge on Windows.
- Verify native host ping, Deno, FFmpeg and ffprobe detection.
- Test direct MP4, direct MP3 and direct SRT/VTT.
- Test an HLS manifest with multiple resolutions.
- Test a DASH manifest with separate audio/video streams.
- Test an iframe player and a nested cross-origin iframe where extension injection is allowed.
- Test a player using fetch/XHR and a player using MSE.
- Test a signed-in source with the user's explicit cookie-access opt-in.
- Test HTTP 403 and confirm that the UI reports failure and does not claim success.
- Test browser media download capture; confirm the original browser download resumes if MediaDock cannot take over.
- Verify the output with a separate media player and inspect the SRT text.

## Limitations

No extension can guarantee extraction from every website. DRM-protected, restricted, unsupported, browser-only, blob/MSE-buffer-only or POST-authenticated sources may remain unavailable. MediaDock does not bypass DRM or site access controls. Browser capture is limited to direct video/audio/subtitle download events and cannot replace the browser's global download manager.
