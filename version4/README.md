# MediaDock 1.0.1 — Video, Audio & SRT

MediaDock is a Chromium Manifest V3 extension with a local Windows native helper. It detects supported video, audio and subtitle resources across accessible HTTP/HTTPS pages and saves verified MP4, MP3 and SRT outputs.

## 1.0.1 HLS compatibility fix

The previous build detected HLS qualities on some third-party players but FFmpeg rejected their segment URLs with `not in allowed_segment_extensions`. The HLS fallback now accepts non-standard and extensionless segment names while restricting nested requests to network protocols (no local `file` protocol). Referer, Origin, User-Agent and optional browser-cookie handling remain in place.

## Detection and extraction

- Page bridge observes Fetch/XHR response MIME types, Resource Timing and bounded player/API responses for explicit HLS/DASH references.
- Content scripts inspect accessible frames, video/audio/source/track elements, inline player configuration, SPA changes and media events.
- yt-dlp uses dedicated extractors and a generic extractor fallback for recognition failures. HTTP access denials are not retried or bypassed.
- Native HLS and DASH parsers expose accessible variants/representations when the extractor cannot.
- FFmpeg handles HLS/DASH fallback downloads and direct media normalization. HLS nested requests are network-only.
- ffprobe verifies output streams before a download is marked successful.

## Windows upgrade

1. Extract the ZIP to a permanent folder.
2. Open `edge://extensions` or `chrome://extensions`, enable Developer mode, and load the `MediaDock_1.0.1` folder. If the old unpacked version is still loaded, remove it first; the extension ID remains the same because the manifest key is retained.
3. Close Edge/Chrome completely.
4. Run `INSTALL-MEDIADOCK-WINDOWS.bat` as Administrator once. It rebuilds the native helper from the updated `native-host/host.py` and updates the stable installed helper.
5. Restart the browser and verify MediaDock shows **Connected**.
6. Open a permitted video page, start playback, and choose **Refresh qualities**.

The installer is needed once for this update, not for routine browser use. Keep the extracted extension folder in place.

## Downloads and settings

- Video outputs: MP4. Audio outputs: MP3. Subtitle outputs: SRT.
- Download progress is shown in the popup.
- Browser-cookie access is optional and disabled by default; enable it only for your own signed-in browser profile.
- Output location can be configured in Settings; default is `Downloads/MediaDock`.

## Compatibility and safety limits

MediaDock aims for broad compatibility, not a guarantee of every website. DRM-protected streams, private content without authorized access, expired signed URLs, HTTP 401/403/429/451, geo restrictions, bot checks, POST-only/proprietary APIs, inaccessible frames and browser-only MSE/blob buffers may remain unavailable. It does not bypass DRM, paywalls, CAPTCHAs or site access controls. Detection does not guarantee that a stream is extractable.

## Diagnostics

Open MediaDock → Diagnostics → Copy diagnostics. Sensitive URL query tokens are redacted. Do not share browser cookies or session tokens.
