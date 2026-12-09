# MediaDock 1.0.0 native media helper

The local helper supports three media outputs only: MP4 video, MP3 audio and SRT subtitles. It uses `yt-dlp[default]` plus yt-dlp EJS/Deno for supported website extractors and HLS/DASH manifests, and FFmpeg/ffprobe for direct-media conversion and output verification.

## Windows setup

1. Close the browser.
2. Extract the ZIP to a permanent folder.
3. Load the `MediaDock_1.0.0` extension folder unpacked from the browser Extensions page.
4. Run `INSTALL-MEDIADOCK-WINDOWS.bat` from the project root once.
5. Wait for the helper build and Native Messaging registration to finish, then restart the browser.

You do not need to run the BAT for every download or every browser start. Re-run it only if the local helper is missing, the helper source/build has been updated, or FFmpeg/Deno/Python needs repair.

The installer uses winget to install/update Python 3.12, Deno and FFmpeg/ffprobe, rebuilds the native helper and registers Native Messaging for Chrome, Edge, Brave, Vivaldi, Opera and Chromium. The extension ID and public manifest key must remain unchanged.

## Media handling

- **Website pages and manifests:** yt-dlp lists supported video/audio formats and manual/automatic subtitle tracks. HLS/DASH manifests can be downloaded with the extractor when accessible.
- **Direct video/audio URLs:** the helper performs an HTTP GET using the page Referer and the user's optional local browser-cookie profile, writes a temporary source file, converts it to MP4/MP3 with FFmpeg and verifies it with ffprobe.
- **Direct subtitle URLs:** accessible SRT/VTT/TTML/DFXP/ASS/SSA resources are converted to SRT and validated for cue timing and text.
- A job is only marked successful after output verification.

## Browser cookies

Browser-cookie access is disabled by default. Enable it only for your own signed-in session and the matching browser profile. Cookies are read locally and are not uploaded. Close the selected browser if its cookie database is locked.

## Automatic media capture

The extension can pause a direct browser-started video/audio/subtitle download and ask the native helper to fetch and verify the same media. If the helper cannot reproduce the request, the original browser download resumes. This is not a browser-wide default downloader replacement and cannot capture every blob, POST, browser-internal or restricted request.

## Limitations and troubleshooting

- No formats: the source may be unsupported, inaccessible, protected, or may require browser-only request state.
- HTTP 401/403/429/451: the server denied access or rate-limited the request. Refresh the page and, where appropriate, opt in to your own browser cookies. MediaDock cannot override server restrictions.
- DRM: MediaDock does not bypass Widevine, PlayReady, FairPlay or other DRM.
- MSE/blob players: MediaDock can report MSE/blob playback and observe accessible manifests/resources, but cannot export arbitrary browser-managed buffers.
- Segments: a `.ts`/`.m4s` fragment is not a complete video. HTTP 206 alone only means a partial byte-range response and can occur with a normal MP4; MediaDock no longer discards every 206 response, and the helper still verifies that the fetched output is a complete playable file.
- YouTube: the installed yt-dlp EJS runtime uses Deno 2.3.0 or newer.
- MP4/MP3/SRT conversion or verification fails: confirm FFmpeg and ffprobe are installed, then rerun the installer.
