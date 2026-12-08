# MediaDock native media helper

The local helper provides maintained media extraction, format lists, segmented HLS/DASH downloads, MP4/MP3 conversion and SRT subtitle output. It uses `yt-dlp[default]`, yt-dlp-ejs and Deno for supported extractor challenge solving, plus FFmpeg/ffprobe for conversion and output verification.

## Windows setup

1. Close your browser completely.
2. Extract the MediaDock ZIP to a permanent folder.
3. Load the extension folder unpacked from the browser's Extensions page.
4. Double-click `INSTALL-MEDIADOCK-WINDOWS.bat` in the project root.
5. Wait for setup to finish, then restart the browser.

The installer uses winget to install/update Python 3.12, Deno and FFmpeg/ffprobe, rebuilds the native helper, and registers Native Messaging for Chrome, Edge, Brave, Vivaldi, Opera and Chromium. It uses a versioned helper executable filename so an older binary is not overwritten. The extension ID and public key must remain unchanged.

## Media outputs

- Video: available formats are grouped by resolution. Video-only and audio-only streams are merged when available and converted to MP4. ffprobe must confirm a readable video stream.
- Audio: supported audio formats are converted to MP3. ffprobe must confirm a readable audio stream.
- Subtitles: manual or automatic tracks can be selected by language and converted to SRT. Direct VTT/SRT/TTML/ASS/SSA resources are also handled when accessible. The resulting SRT must contain valid cue timing and text.
- A job is only marked successful after output verification.

## Browser cookies

Browser-cookie access is disabled by default. Enable it only for your own signed-in session and the matching browser profile. Cookies are read locally by yt-dlp and are not uploaded. Close the selected browser if its cookie database is locked.

## Automatic media capture

The extension can pause a direct browser-started video/audio/subtitle download and ask the native helper to fetch and verify the same media. If the helper cannot reproduce the request, the original browser download resumes. This is not a browser-wide default downloader replacement and does not capture every blob, POST, browser-internal or restricted request.

## Limitations and troubleshooting

- No formats: the source may be unsupported, inaccessible, protected, or may require browser-only request state.
- HTTP 401/403/429/451: the server denied access or rate-limited the request. Refresh the page and, where appropriate, opt in to your own browser cookies. MediaDock cannot override server restrictions.
- DRM: MediaDock does not bypass Widevine, PlayReady, FairPlay or other DRM.
- MSE/blob players: MediaDock can flag MSE/blob playback and observe available manifests/resources, but cannot export arbitrary browser-managed buffers.
- YouTube: the installed yt-dlp EJS runtime uses Deno 2.3.0 or newer.
- MP4/MP3/SRT conversion or verification fails: confirm FFmpeg and ffprobe are installed, then rerun the installer.
