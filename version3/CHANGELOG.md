# MediaDock 1.0.0 — Corrective build

The public extension version intentionally remains **1.0.0** as requested.

## Latest fixes — 2026-12-09

- Hardened the MAIN-world Fetch observer with an explicit rejection handler on the original fetch promise. MediaDock returns the exact original promise unchanged, so the page still receives genuine request failures; ignored failures from observed fetches no longer surface as an observer-created unhandled rejection.
- Added resolution-specific accent colors to video quality cards (for example, 2160p, 1440p, 1080p, 720p, 480p and 360p), with a distinct fallback palette for uncommon resolutions and audio quality groups.
- Kept the existing extraction, format-selection and download flows unchanged.


## Universal compatibility improvements — 2026-12-09

- Added a second-stage yt-dlp generic extractor attempt for extractor-recognition failures; explicit HTTP access denials are not retried or bypassed.
- Added a native HLS parser fallback for master playlists, resolution variants and external audio renditions, with FFmpeg download support.
- Added a native DASH MPD parser fallback for video/audio representations and FFmpeg stream mapping; MPD ContentProtection and HLS SAMPLE-AES/key-format DRM signals are blocked.
- Detects extensionless HLS/DASH responses by inspecting bounded Fetch/XHR response bodies, including plain-text and XML responses.
- Resolves relative manifest URLs against the API response URL, not the top-level page URL.
- Carries the iframe/frame URL as the Referer into extraction and download requests.
- Refreshes expiring signed URLs when a player reissues an otherwise identical media resource.
- Improved unsupported-site errors so they distinguish unsupported page extraction from manifest access/parse failures.

## Detection and extraction corrections

- Removed false MP4 labels created solely from extensionless `<video>` element URLs.
- Kept progressive HTTP 206 byte-range MP4 responses eligible as direct media instead of discarding all partial responses as stream fragments.
- Added bounded scanning of inline player configuration and JSON Fetch/XHR responses for explicit `.m3u8` and `.mpd` references.
- Improved manifest hints from common URL query parameters.
- Detects extensionless direct-media responses when their `Content-Disposition` filename identifies a supported media extension.
- Removed the duplicate `manager.html` / `manager.js` page; downloads remain visible in the popup.
- Made the Windows native-helper install path stable and idempotent, so re-running setup updates one helper executable rather than creating timestamped orphan files.
- Improved MAIN-world Fetch/XHR response observation using response MIME types as well as URL extensions.
- Retained Resource Timing as a URL observation signal without treating initiator type alone as proof of MP4/MP3.
- Added SPA route-change rescanning and media-element event rescanning.
- Improved MIME mappings for common video, audio and subtitle resources.
- Added segmented-stream diagnostics without treating individual HLS/DASH fragments as complete videos.
- Prefer observed HLS/DASH manifests before generic page extraction when inspecting qualities.
- Prevent a URL identified as a manifest from remaining in the direct-MP4 list.
- Direct browser/DOM video and audio resources now use a dedicated fetch-and-FFmpeg conversion path, with output verification.
- Direct media requests preserve the page Referer and optionally use the user's selected browser cookie profile.
- The state namespace is now `md100_tab_` to avoid carrying stale data from the earlier build.

## Honest compatibility boundary

This build improves detection and direct-resource handling, but does not guarantee extraction from every website. DRM, restricted access, expired signed URLs, POST-only APIs, browser-only MSE buffers, closed shadow roots and unsupported proprietary players may remain unavailable. It does not bypass DRM or site access controls.

## Validation

- Python unit tests: see `RELEASE_VALIDATION.md`.
- JavaScript syntax, manifest and ZIP integrity checks are run before packaging.
- Live Chrome/Edge tests on the user's Windows machine have not been performed by this build environment.
