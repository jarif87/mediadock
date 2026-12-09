# MediaDock 1.0.2 — Setup, Use & Troubleshooting

MediaDock is a Chromium Manifest V3 extension with a local native helper. It detects accessible video, audio and subtitle media on supported HTTP/HTTPS pages and saves verified **MP4**, **MP3** and **SRT** files.

This release focuses on a faster popup start, less repeated UI work, a smaller rounded popup and a cleaner source package. The existing page bridge, content-script detection, HLS/DASH parsing, extractor fallback, native download flow and output verification are retained.

## 1. Windows setup

### Requirements

- Windows 10 or Windows 11.
- Microsoft Edge or Google Chrome (Brave, Vivaldi, Opera and Chromium are also registered by the installer).
- Windows Package Manager (`winget`). It is included with current Windows App Installer builds.
- Internet access for the first native-helper build and package installation.

The installer checks for Python 3.11 or newer, Deno, FFmpeg and ffprobe. If required tools are missing, it uses `winget` to install them. It then creates a local build environment, installs yt-dlp and PyInstaller, builds the native helper, and registers the helper for the supported browsers.

### Install the extension

1. Extract the ZIP to a permanent folder, for example `C:\Users\YourName\Apps\MediaDock`.
2. Open the browser's extensions page:
   - Edge: `edge://extensions`
   - Chrome: `chrome://extensions`
3. Turn on **Developer mode**.
4. Choose **Load unpacked**.
5. Select the extracted MediaDock folder — the folder containing `manifest.json`.
6. Keep that folder in the same location. Do not move or delete it after loading the unpacked extension.

### Install the local helper

1. Close all browser windows before installing or updating the native helper.
2. In the extracted MediaDock folder, right-click `INSTALL-MEDIADOCK-WINDOWS.bat` and choose **Run as administrator**.
3. Wait for the installer to finish. It may take several minutes the first time because it installs tools and builds the helper.
4. A successful setup ends with **MediaDock helper setup completed** and lists the browsers that were registered.
5. Restart the browser.
6. Open MediaDock. The helper status should show **Connected** after the first scan or helper check.

You do not need to run the installer for every browser start or every download. Run it again only after updating MediaDock's native-host source, repairing a missing helper, or repairing Python/Deno/FFmpeg.

## 2. Update an existing installation

1. Extract the new ZIP into a permanent folder. Do not overwrite a folder that is currently in use by the browser.
2. Open the extensions page and remove the old unpacked MediaDock entry if you are replacing its folder.
3. Choose **Load unpacked** and select the new folder containing `manifest.json`.
4. Close every browser window.
5. Run `INSTALL-MEDIADOCK-WINDOWS.bat` as Administrator. This rebuilds and replaces the local helper.
6. Restart the browser.

The public extension key is retained, so the extension ID remains the same. If Windows reports that `mediadock_host.exe` is being used, close every browser window, check Task Manager for `mediadock_host.exe`, and run the installer again. Do not delete the installed helper while a browser is using it.

## 3. Using MediaDock

1. Open a page where you are authorized to access the media.
2. Start playback if the player only reveals its stream after playback begins.
3. Click the MediaDock toolbar icon.
4. MediaDock automatically starts a scan when the page has not been analyzed. Use **Refresh qualities** to scan again.
5. Choose a resolution or audio quality. If a quality has multiple formats, select the preferred format from its dropdown.
6. Choose **Download MP4**, **Download MP3** or **Download SRT**.
7. Follow the job status in the **Downloads** section. A job is marked complete only after the output has been verified.

The popup uses a compact 380 × 540 px viewport. Its content scrolls inside the rounded panel. Resolution cards keep their individual accent colors.

## 4. Settings

Open the gear icon in the popup to access Settings.

- **Download location:** choose a folder for saved files. The default is `Downloads/MediaDock`.
- **Automatic media capture:** optionally let MediaDock handle eligible direct browser downloads of video, audio or subtitle files. If the helper cannot fetch the same media, the browser's original download is resumed.
- **Browser cookie access:** disabled by default. Enable it only when you need your own signed-in browser session for a site you are authorized to use. Select the browser profile where you are signed in. Cookie data is read locally by the helper and is not uploaded by MediaDock.

Close the selected browser before using its cookie database if the browser locks that database.

## 5. What MediaDock detects

- Direct video and audio files when their URL or response MIME type identifies the media.
- Subtitle resources such as VTT, SRT, TTML, DFXP, ASS and SSA, where accessible.
- HLS (`.m3u8`) and MPEG-DASH (`.mpd`) manifests and their available variants/representations.
- Media URLs exposed through accessible video/audio elements, page network activity, Fetch/XHR responses, player configuration and accessible frames.
- Dedicated yt-dlp extractors, with a generic extractor fallback where appropriate.

The popup checks the newest observed player manifests first, then checks the page URL. It limits automatic manifest attempts to the three most recently observed candidates to avoid spending time probing a long list of stale player URLs. Use **Streaming sources → Inspect qualities** to inspect a specific detected manifest.

## 6. Performance notes

- The popup no longer waits for a native-helper ping before displaying the page state or starting its first scan.
- The native helper is checked during the scan and its detailed tool status is refreshed after the initial result.
- Repeated tab-state refreshes are debounced, and the popup reuses the active-tab information while it remains open.
- Metadata-only format scans use shorter network timeouts and fewer retries than downloads. Download retry settings remain more resilient and are not reduced by this optimization.
- The automatic scan checks up to three newest manifests plus the page URL. This keeps common scans quicker; a specific manifest can still be inspected manually from Streaming sources.

A slow website, an overloaded player API, a large manifest or a server that is not responding can still make an individual scan take longer.

## 7. Troubleshooting

### Popup says “Setup needed”

Close the browser, run `INSTALL-MEDIADOCK-WINDOWS.bat` as Administrator, wait for the success message, and restart the browser. Confirm that the extension is enabled.

### Popup takes a long time to show

This release avoids waiting for the native helper check before showing the popup. If the popup still opens slowly, reload the unpacked extension from the browser extensions page and restart the browser. Also check whether the browser is under heavy CPU or memory load.

### No qualities appear

Start playback, choose **Refresh qualities**, and expand **Streaming sources**. Some players expose their manifest only after playback begins. If a manifest is listed, use **Inspect qualities** on that source. You can open **Diagnostics → Copy diagnostics** to collect a redacted report.

### A media source is detected but the download fails

Detection does not guarantee that the source is directly downloadable. The URL may have expired, require a fresh signed request, need your authorized browser session, or be inaccessible to the local helper. Refresh the page and rescan. If appropriate, opt in to your own browser cookies in Settings. Never send cookies, authorization headers or signed URL tokens to support.

### “Unsupported URL”

The website may not have a dedicated yt-dlp extractor. MediaDock also attempts generic extraction and accessible HLS/DASH manifests. If none exposes a readable media stream, the source may be unsupported or require browser-only state.

### HTTP 401, 403, 429 or 451

The website refused the request or rate-limited it. Refresh the page and retry later. If you are authorized and signed in, you may opt in to your own browser cookies. MediaDock does not override server restrictions.

### Native helper is locked during update

Close all Edge/Chrome/Brave/Vivaldi/Opera/Chromium windows. In Task Manager, end `mediadock_host.exe` only if it is still running after all browsers are closed. Then rerun the installer as Administrator. A Resource Monitor search for `mediadock_host.exe` under **CPU → Associated Handles** can help identify a remaining file lock.

### FFmpeg, ffprobe or Deno is missing

Run the installer again as Administrator. It checks the required tools and rebuilds the native helper. Restart the browser when it completes.

## 8. Privacy, compatibility and safety limits

MediaDock processes media locally through the browser extension and native helper. Browser-cookie access is opt-in and disabled by default. Diagnostics redact common signed-query parameters; review diagnostics before sharing them.

MediaDock aims for broad compatibility, not a guarantee that every website will work. DRM-protected streams, private content without authorized access, expired signed URLs, geo restrictions, bot checks, CAPTCHAs, paywalls, POST-only/proprietary APIs, inaccessible frames and browser-managed MSE/blob buffers may remain unavailable. MediaDock does not bypass DRM, paywalls, CAPTCHAs, authentication requirements or website access controls.

Only download media that you own or are authorized to save, and follow the website's terms and applicable law.

## 9. Third-party components

The native helper is built locally from `native-host/host.py` using yt-dlp and PyInstaller. Deno and FFmpeg/ffprobe are installed separately by the Windows installer. These projects have their own licenses and distribution terms:

- yt-dlp: https://github.com/yt-dlp/yt-dlp
- yt-dlp-ejs: https://github.com/yt-dlp/ejs
- Deno: https://deno.com/
- FFmpeg: https://ffmpeg.org/
- PyInstaller: https://pyinstaller.org/

The ZIP does not include the local build virtual environment or a prebuilt native-host executable. The installer creates the build environment and executable on the user's computer.

## 10. Release checks

Before packaging, the project is checked with the included Python unit tests, JavaScript syntax checks, Python compilation and ZIP integrity checks. Automated checks do not replace testing the extension in the user's browser and on the actual website being used.
