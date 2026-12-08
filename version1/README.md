# MediaDock 4.3.0 — Universal Media Capture (Video · Audio · SRT)

MediaDock is a Chromium Manifest V3 extension with a Windows/macOS/Linux native helper. Its scope is deliberately limited to video, audio and subtitles. It does not download documents, images, archives, installers or arbitrary files.

## What MediaDock does

- **Video:** detect supported direct media and extractor sources, list available formats/resolutions, combine separate audio/video streams when available, and save verified MP4 output.
- **Audio:** detect supported audio sources, list available audio formats and save verified MP3 output.
- **Subtitles:** detect direct subtitle resources and extractor-provided manual/automatic tracks, convert supported formats and save verified SRT output.
- **Streaming:** observe HLS (`.m3u8`) and MPEG-DASH (`.mpd`) manifests and inspect them with the local extractor.
- **Automatic media capture:** optionally pause a direct browser-initiated video/audio/subtitle download and hand the media request to MediaDock. If the native engine cannot fetch it, the original browser download resumes.
- **Download manager:** show MediaDock jobs, progress, errors and verified outputs. The UI does not display a successful state until the native helper verifies the final output.

## Detection architecture

MediaDock combines independent observation paths:

1. **DOM scan:** video/audio/source/track elements, metadata, JSON-LD and open shadow roots.
2. **MAIN-world page bridge:** observes fetch/XHR response metadata and Performance Resource Timing entries without reading or consuming response bodies. It also flags Media Source Extensions usage.
3. **Chromium `webRequest`:** observes response URLs and MIME types in the extension context, including manifests and direct media responses.
4. **yt-dlp:** uses maintained extractors for supported websites and streaming manifests.
5. **Native media engine:** uses FFmpeg/ffprobe for MP4/MP3/SRT conversion and verifies the completed output before marking a job successful.

Detection is not the same as extractability. A player may use a blob URL, MSE segments, expiring signatures, POST-only requests, custom headers, or a proprietary API. The page bridge can identify some of these signals but cannot reconstruct every browser-managed stream. MSE detection does not mean that the media buffer itself can be exported.

## Universal compatibility policy

MediaDock attempts media observation on every ordinary HTTP/HTTPS page where the browser permits extension injection. It uses yt-dlp's maintained extractor catalogue plus network-level media observation rather than a fixed website allowlist.

**No extension can guarantee successful downloads from literally every website.** DRM-protected streams, private content without an authorized session, HTTP 401/403/429/451 responses, geo restrictions, bot checks, unsupported proprietary players and browser-only request flows may prevent extraction. MediaDock does not bypass DRM, paywalls, CAPTCHAs, account controls or server restrictions. It must report these failures rather than show fake formats or fake success.

## Browser download integration

Automatic capture is limited to direct video/audio/subtitle downloads. It does not replace Chrome/Edge's browser-wide download manager. The browser may still handle unsupported media requests, blob/data URLs, POST-generated downloads, browser-internal downloads and requests the native helper cannot reproduce. On a failed takeover, MediaDock resumes the original browser download.

## Windows setup

1. Extract the ZIP to a permanent folder.
2. Open `edge://extensions` or `chrome://extensions`.
3. Enable Developer mode and choose **Load unpacked**.
4. Select the `MediaDock_4.3.0` folder containing `manifest.json`.
5. Double-click `INSTALL-MEDIADOCK-WINDOWS.bat` and wait for setup to finish.
6. Restart the browser and reload the extension page.
7. Open a supported video page, then use **Rescan** or **Refresh qualities**.

The installer uses winget to install Python 3.12, Deno and FFmpeg/ffprobe, builds the native helper and registers it for Chrome, Edge, Brave, Vivaldi, Opera and Chromium. The extension ID and public manifest key are retained from the supplied project. Keep the extracted folder in place after loading unpacked.

## Settings

- **Automatic media capture:** enabled by default; only direct video/audio/subtitle browser downloads are eligible.
- **Browser cookie access:** disabled by default. Enable only for your own signed-in session and a browser profile you control. Cookies are read locally by yt-dlp; they are not sent to MediaDock servers.
- **Download location:** choose a folder or use `Downloads/MediaDock`.

## Output verification

- Video: output must be `.mp4` and ffprobe must confirm a readable video stream.
- Audio: output must be `.mp3` and ffprobe must confirm a readable audio stream.
- Subtitles: output must be `.srt` and contain valid timing plus cue text.

A failed verification is a failed job. MediaDock does not label a non-empty but invalid file as successful.

## Diagnostics

Open MediaDock → Diagnostics → Copy diagnostics. Diagnostics include page host, detection source, media counts, extractor format counts, status and errors. Media URLs and query tokens are excluded.

## Validation boundary

This archive can be statically validated in the build environment. Live browser installation, the Windows native-host installer and real-site downloads still require testing on the target computer. No claim of universal live compatibility is made without that test evidence.
