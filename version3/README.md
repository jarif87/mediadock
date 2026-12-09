# MediaDock 1.0.0 — Video, Audio & SRT

MediaDock is a Chromium Manifest V3 extension with a local Windows native helper. Its scope is limited to video, audio and subtitles. The extension version intentionally remains **1.0.0**.

## Supported outputs

- **Video:** inspect formats exposed by supported extractors or HLS/DASH manifests; save verified MP4.
- **Audio:** inspect available audio formats and save verified MP3.
- **Subtitles:** detect direct subtitle tracks and extractor-provided manual/automatic captions; save verified SRT.
- **Direct media URLs:** normalize directly observed video/audio resources to MP4/MP3 using FFmpeg.
- **Streaming:** observe HLS (`.m3u8`) and MPEG-DASH (`.mpd`) manifests, inspect them with yt-dlp, and use a native manifest parser/FFmpeg fallback when an accessible manifest is not recognized by the extractor.

## Detection pipeline

1. **Manifest injection:** `page-bridge.js` runs in the page's MAIN world at document start. `content.js` runs in the isolated world in accessible frames.
2. **DOM observation:** video/audio/source/track elements, current media sources, metadata, JSON-LD, dynamic DOM changes and open shadow roots.
3. **Network observation:** Fetch/XHR response MIME types, Resource Timing entries and Chromium `webRequest` response headers. Extensionless URLs are only classified as direct media when a real media response MIME type is available; a `<video>` tag alone is not proof that its URL is an MP4.
4. **Stream diagnostics:** HLS/DASH manifests are treated as stream sources. Individual `.ts`/`.m4s` fragments are not falsely listed as complete videos. MSE usage is reported as a diagnostic signal; arbitrary browser-managed MSE buffers are not exported.
5. **Extraction:** yt-dlp tries the site's dedicated extractor, then its generic extractor when the failure is an extractor-recognition problem. If a detected HLS/DASH manifest still has no formats, MediaDock inspects the manifest itself and can expose HLS variants or DASH representations. FFmpeg handles manifest fallback downloads, direct video/audio normalization and output conversion. Browser cookies are optional and remain local to the selected profile.
6. **Verification:** ffprobe must confirm a video/audio stream, or the SRT output must contain valid cue timing and text, before a job is marked successful.

## What this build corrects

- Stops guessing that every extensionless `<video>` URL is an MP4; direct files require a real file extension, media response MIME, or a media filename supplied by the response headers.
- Treats HTTP 206 as a possible byte-range response, not automatically as a fragment, so progressive MP4 files are not silently discarded.
- Scans bounded inline player configuration and small JSON, JavaScript, plain-text and XML API responses for explicit HLS/DASH manifest URLs; extensionless responses are also identified by their manifest body.
- Resolves relative manifest references against the API response URL instead of incorrectly resolving them against the top-level page.
- Preserves the frame URL as the Referer for iframe media, and refreshes signed/expiring manifest and direct-media URLs when the player reissues them.
- Adds a generic yt-dlp extractor retry for extractor-recognition failures, without retrying HTTP access denials.
- Adds a native HLS master/media playlist parser and DASH MPD representation parser as a fallback when yt-dlp returns no formats; selected HLS variants and readable DASH representations can be sent to FFmpeg.
- Adds SPA route-change and media-element event rescans.
- Prefers observed HLS/DASH manifests before generic page-level extraction.
- Removes a direct-media candidate when the same URL is later identified as a manifest.
- Adds stream-fragment diagnostics rather than treating a single segment as a full video.
- Uses a dedicated native fetch + FFmpeg conversion path for direct video/audio resources instead of asking a generic website extractor to re-interpret the raw media URL.
- Keeps the extension version at 1.0.0 and uses a fresh `md100_tab_` session-state namespace.

## Windows setup

1. Extract the ZIP to a permanent folder.
2. Open `edge://extensions` or `chrome://extensions`.
3. Enable Developer mode and choose **Load unpacked**.
4. Select the `MediaDock_1.0.0` folder containing `manifest.json`.
5. Close the browser and run `INSTALL-MEDIADOCK-WINDOWS.bat` once. It installs the local helper and registers it with your browser.
6. Restart the browser, then reload the extension. You do **not** need to run the BAT for normal use; run it again only when repairing/updating the native helper or its tools.
7. Open a video page, start playback, open MediaDock and choose **Refresh qualities**.
8. If a player exposes an HLS/DASH manifest, MediaDock tries that manifest before the page URL.

The installer uses winget to install Python, Deno and FFmpeg/ffprobe, builds the native helper and registers Native Messaging for supported Chromium browsers. Keep the extracted extension folder in place after loading unpacked.

## Download interface

- Download progress and completed jobs are shown inside the MediaDock popup.
- There is no separate `manager.html` page; the duplicate manager page was removed.
- Direct files are a collapsed fallback for standalone MP4/audio/subtitle URLs. They are not streaming resolutions and are kept separate from extractor-provided qualities.

## Settings

- **Automatic media capture:** only direct video/audio/subtitle browser downloads are eligible. It does not replace the browser's global download manager.
- **Browser cookie access:** disabled by default. Enable only for your own signed-in session and the matching browser profile. Cookies are read locally by yt-dlp/native helper; they are not sent to MediaDock servers.
- **Download location:** choose a folder or use `Downloads/MediaDock`.

## Compatibility boundary

MediaDock attempts detection on ordinary HTTP/HTTPS pages where the browser permits extension injection. It combines page-level observation, frame-aware Referer handling, dedicated and generic yt-dlp extractors, direct HLS/DASH manifest parsing, and FFmpeg. This is broad compatibility, not a guarantee that literally every website will work. DRM-protected streams, private content without authorized access, HTTP 401/403/429/451, geo restrictions, bot checks, POST-only or proprietary player APIs, closed shadow roots, inaccessible frames, expired signed URLs and browser-only MSE/blob buffers may remain unavailable. MediaDock does not bypass DRM, paywalls, CAPTCHAs or site access controls.

Detection is not the same as extractability. If a site exposes only MSE segments without a usable manifest or supported extractor, MediaDock reports that limitation rather than pretending the fragments are a complete video.

## Diagnostics

Open MediaDock → Diagnostics → Copy diagnostics. Diagnostics include page host, detection source, media counts, extractor format counts and errors. Sensitive URL query tokens are redacted.

## Validation boundary

Static checks and unit tests are performed in the build environment. Live Chrome/Edge installation, Windows native-helper build and actual third-party website downloads must still be tested on the target computer. This ZIP is a corrective build, not proof of universal live compatibility.
