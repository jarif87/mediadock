# MediaDock 1.0.0 — Installation, User Guide & Troubleshooting

MediaDock is a Chromium Manifest V3 browser extension by **NikaOrvion**. It detects accessible video, audio and subtitle resources on webpages and uses a local native helper to inspect and save supported media.

**Supported output formats**

| Media type | Saved format |
|---|---|
| Video | MP4 |
| Audio | MP3 |
| Subtitles | SRT |

The extension manifest version remains **1.0.0**. This package is based on the working `version3.zip` build. The only application-interface change in this package is a narrower, shorter popup with a consistent rounded design. Detection, extraction, format selection, download, background, content-script and native-helper source logic are retained unchanged.

---

## 1. Before you install

### Supported browsers

The included native-helper installer registers MediaDock for these Chromium-based browsers:

- Google Chrome
- Microsoft Edge
- Brave
- Vivaldi
- Opera
- Chromium

Firefox and Safari are not supported by this package.

### Requirements

**Windows:** The included installer uses Windows Package Manager (`winget`) to check/install:

- Python 3.11 or newer (the installer installs Python 3.12 if needed)
- Deno JavaScript runtime
- FFmpeg and `ffprobe`

The native-helper build script installs `yt-dlp[default]` and PyInstaller into a local `native-host/.build-venv` environment. An internet connection is required for first-time dependency installation and updates.

**Linux and macOS:** The platform scripts are provided in `native-host/`. Install Python 3.11+, Deno 2.3+, FFmpeg and `ffprobe` using your platform's package manager before running the relevant script. The script installs the Python helper build dependencies.

### Keep the extracted folder in a permanent location

MediaDock is loaded as an unpacked extension. Do not delete, rename or move the extracted folder after installation. The browser and Native Messaging registration refer to files inside that folder.

---

## 2. Windows installation — Chrome or Edge

Use these steps for a first-time installation.

### Step 1 — Extract the ZIP

1. Download the MediaDock ZIP.
2. Right-click it and choose **Extract All**.
3. Extract it to a permanent location, for example:
   `C:\Users\<your-user>\Documents\MediaDock`
4. Open the extracted folder and confirm that `manifest.json` is directly inside it.

Do not select the `native-host` subfolder in the browser. Select the project folder that contains `manifest.json`.

### Step 2 — Load the extension

For Microsoft Edge:

1. Open `edge://extensions`.
2. Turn on **Developer mode**.
3. Select **Load unpacked**.
4. Choose the extracted MediaDock project folder — the folder containing `manifest.json`.
5. Confirm that MediaDock appears in the extensions list and is enabled.

For Google Chrome, use `chrome://extensions` and follow the same steps.

For Brave, use `brave://extensions`. For Vivaldi, use `vivaldi://extensions`. For Opera, open its extensions manager and enable Developer mode before loading the unpacked folder.

### Step 3 — Install the native helper

The browser extension needs the local native helper for media extraction, conversion and verified downloads.

1. Close all browser windows for the browser(s) you are setting up.
2. In the extracted MediaDock project folder, double-click:
   `INSTALL-MEDIADOCK-WINDOWS.bat`
3. If Windows or the package manager asks for permission, approve the installation.
4. Wait for the installer to finish. It checks the required tools, creates the local Python build environment, builds `mediadock_host.exe`, installs the helper and registers Native Messaging for the supported Chromium browsers.
5. The success message should say **MediaDock helper installed successfully** and list the browsers registered.
6. Press a key to close the installer.

The installer builds the helper from the included source. The generated `.build-venv`, `build` and `dist` folders are created locally during setup; they are intentionally not included in this clean source ZIP.

### Step 4 — Restart and verify

1. Reopen Chrome or Edge.
2. Open the extensions page and confirm MediaDock is enabled.
3. Open a normal webpage and click the MediaDock toolbar icon.
4. The helper status should change to **Connected** after startup.

If it remains disconnected, see [Troubleshooting](#11-troubleshooting).

---

## 3. Linux and macOS installation

The Windows `.bat` installer is not used on Linux or macOS. The relevant native-helper scripts are:

- Linux: `native-host/install-linux.sh`
- macOS: `native-host/install-macos.sh`

Before running a script, install:

- Python 3.11 or newer
- Deno 2.3 or newer
- FFmpeg and `ffprobe`

Then:

1. Extract the project folder to a permanent location.
2. Load the unpacked extension from the browser's extensions page using the folder containing `manifest.json`.
3. Open a terminal in the extracted project folder.
4. On Linux, run:
   `bash native-host/install-linux.sh`
5. On macOS, run:
   `bash native-host/install-macos.sh`
6. Wait for the helper build and Native Messaging registration to finish.
7. Restart the browser and check the MediaDock popup for **Connected**.

The supplied scripts register supported Chrome, Edge, Brave, Vivaldi and Opera locations. The macOS script also includes an Arc Native Messaging location. Browser-specific extension loading and platform security settings may vary.

---

## 4. First use — detect and download media

1. Open a webpage containing a video or audio player.
2. Start playback and allow the player to load its media source.
3. Click the MediaDock toolbar icon.
4. Review the current page information and detected media counts.
5. Select **Refresh qualities** to request available formats.
6. Choose the required resolution or audio quality.
7. Select the relevant download button.
8. Follow the job in the **Downloads** section of the popup. A job is considered complete only after the helper verifies the output.

### Video

MediaDock displays video qualities exposed by a supported extractor or an accessible HLS/DASH manifest. Video output is saved as MP4 when the source can be processed and verified.

### Audio

MediaDock displays available audio formats and saves supported audio output as MP3.

### Subtitles

MediaDock can list supported subtitle tracks and save supported subtitle output as SRT.

### Direct file fallback

The collapsed **Direct file fallback** sections list standalone video, audio or subtitle resources detected on the page. These are direct files, not streaming quality variants. A single `.ts` or `.m4s` segment is not a complete video.

### Streaming sources

The **Streaming sources** section lists detected HLS (`.m3u8`) and DASH (`.mpd`) manifests. A detected manifest does not automatically mean that its formats are downloadable: the manifest must be accessible and readable, and the website must permit the request.

---

## 5. Popup layout

This package changes only popup presentation:

- Popup width is reduced to **380 px**.
- Popup maximum height is reduced to **560 px**; longer content scrolls inside the popup.
- The popup and its cards use a consistent rounded design.
- Existing resolution-specific colors are retained.

No detection, extraction, format-selection, download, background or native-helper logic has been intentionally changed.

---

## 6. Settings

Open MediaDock Settings using the gear button in the popup.

### Download location

- Default location: `Downloads/MediaDock`.
- Select **Choose folder** to choose another output directory.
- Select **Use default folder** to restore the default location.

### Automatic media capture

This option is enabled by default in the current build.

When a supported direct video, audio or subtitle file download is initiated by a webpage, MediaDock can pause the browser transfer and hand the resource to its local helper. If the helper cannot access the same resource, the original browser download is resumed.

This is media-only handling. It does not replace the browser's global download manager and cannot take over every blob, POST-based, browser-internal or restricted request.

### Browser cookie access

Cookie access is **disabled by default**.

Some websites require the user's existing signed-in session to access media. If you choose to enable this option:

1. Open Settings.
2. Enable **Allow the local helper to read browser cookies**.
3. Select the browser profile where you are signed in.
4. Save settings.

Only enable this for your own browser profile and content you are authorized to access. Cookies are read locally by the helper; do not share cookie databases, exported cookies, session tokens or diagnostic data containing secrets. Close the selected browser if its cookie database is locked.

---

## 7. Diagnostics

If media is detected but no formats appear, or a download fails:

1. Open the MediaDock popup on the affected webpage.
2. Open **Diagnostics**.
3. Select **Copy diagnostics**.
4. Share the copied diagnostic report when asking for help.

Diagnostics are intended to include page host, detection source, media counts, extractor format counts, download jobs and timeline errors. URL query tokens are redacted by the diagnostics view, but review copied data before sharing it. Never share passwords, cookies, authorization headers or session tokens.

---

## 8. Troubleshooting

### Popup says “Checking helper” or never shows “Connected”

- Confirm that the extension is enabled.
- Confirm that the extracted project folder has not been moved or deleted.
- Close the browser and run `INSTALL-MEDIADOCK-WINDOWS.bat` again to repair the helper registration.
- Restart the browser after installation.
- If setup reports a file-in-use error, close all browser windows and retry. Do not delete the installed helper while it may be running.

### No video or audio qualities appear

- Start playback before opening MediaDock.
- Select **Refresh qualities**.
- Try **Rescan** if the player loaded after the page opened.
- Expand **Streaming sources** to see whether an HLS or DASH manifest was detected.
- Open Diagnostics and review the reported detection and extraction errors.

Some players do not expose a usable media URL or manifest to browser extensions.

### A source is detected but the download fails

Detection and downloadability are separate steps. A media URL can be visible while the server still requires a session, a signed request, a specific request method or other site-controlled state.

- Refresh the webpage and try again if the media URL may have expired.
- For your own signed-in session, you may opt in to the matching browser-cookie profile in Settings.
- Check that FFmpeg and `ffprobe` are installed and available to the helper.
- Review Diagnostics for the actual HTTP or FFmpeg error.

### HTTP 401, 403, 429 or 451

These responses indicate that the server denied, restricted or rate-limited the request. Refreshing the page or using your own authorized session may help when the website supports it. MediaDock does not bypass server restrictions, bot checks, paywalls or access controls.

### FFmpeg or output verification errors

- Confirm that `ffmpeg` and `ffprobe` are installed.
- Run the native-helper installer again if the tools are missing or cannot be found.
- Confirm that the source is a complete media resource or a usable manifest, not an individual stream fragment.
- Try again after refreshing the page if the source URL is signed or temporary.

### Browser cookie database is locked

Close the browser profile selected in Settings, then retry. Do not copy or upload the browser cookie database.

### Windows installer cannot find `winget`

Install or update **App Installer** from Microsoft Store, reopen a terminal or browser session if needed, and run the installer again.

### Windows installer cannot find Python, Deno, FFmpeg or ffprobe

Allow the installer to finish installing the required tools. If a newly installed command is not found, restart Windows and rerun the installer. The build requires Python 3.11 or newer; the Windows script installs Python 3.12 when needed.

---

## 9. Updating MediaDock

1. Keep a copy of the current project folder until the replacement is confirmed working.
2. Extract the updated package to a permanent folder.
3. Open the browser extensions page.
4. If you are replacing the unpacked extension folder, remove the old unpacked entry or use **Load unpacked** to select the new folder containing `manifest.json`.
5. Restart the browser and verify **Connected**. This package changes only popup styling and documentation, so an already-installed, connected native helper does not need to be rebuilt.

Run `INSTALL-MEDIADOCK-WINDOWS.bat` only for first-time native-helper setup, if the helper is disconnected or needs repair, or when a future update changes the native-helper source or its tools. Do not run the installer before every download or every browser launch.

Keep the extension ID and the `key` in `manifest.json` unchanged. Do not edit the extension ID, Native Messaging host name or allowed origin.

---

## 10. Uninstalling

### Remove the browser extension

1. Open the browser's extensions page.
2. Find MediaDock.
3. Select **Remove** and confirm.

### Remove the Windows native helper

1. Close all supported browsers.
2. Open PowerShell in the extracted project folder.
3. Run:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\native-host\uninstall-windows.ps1"
   ```

4. Confirm that the script reports the native-helper registrations and installed helper files were removed.
5. Delete the extracted MediaDock project folder when it is no longer needed.

The uninstall script removes the registered Native Messaging entries and the installed helper under the current Windows user. It does not uninstall shared Python, Deno or FFmpeg packages.

---

## 11. Compatibility and security boundaries

MediaDock uses page-level observation, DOM and network signals, frame-aware Referer handling, yt-dlp extractors, HLS/DASH manifest inspection and FFmpeg. Compatibility depends on what the browser and website make accessible.

The following may remain unavailable:

- DRM-protected streams (including Widevine, PlayReady and FairPlay).
- Private content when the user does not have authorized access.
- HTTP access denials, rate limits, geo restrictions, bot checks or expired signed URLs.
- POST-only or proprietary player APIs that cannot be reproduced by the helper.
- Inaccessible cross-origin frames or browser-restricted resources.
- Browser-managed MSE or `blob:` buffers when no usable manifest or extractable source is exposed.
- Players that expose only isolated segments without a usable manifest or supported extractor.

MediaDock does **not** bypass DRM, paywalls, CAPTCHAs, authentication requirements or website access controls. Universal detection is not a guarantee that every website or stream can be downloaded.

---

## 12. Privacy and local processing

- The extension communicates with a native helper installed on the user's computer through Chromium Native Messaging.
- Media processing and file conversion are performed locally with the installed helper and FFmpeg.
- Browser cookie access is opt-in and disabled by default.
- Cookies should only be used for the user's own browser profile and authorized content.
- Diagnostics redact URL query tokens, but users should inspect diagnostic output before sharing it.
- The extension needs network access to inspect and retrieve media from the webpages the user visits.

---

## 13. Project files

| File or folder | Purpose |
|---|---|
| `manifest.json` | Chromium extension manifest and permissions |
| `popup.html`, `popup.css`, `popup.js` | Popup interface and its existing behavior |
| `options.html`, `options.css`, `options.js` | User settings |
| `background.js` | Extension background service worker |
| `content.js` | Isolated-world page observation |
| `page-bridge.js` | Main-world Fetch/XHR and page-resource observation |
| `diagnostics.html`, `diagnostics.css`, `diagnostics.js` | Diagnostic timeline and copy function |
| `icons/` | Extension icons |
| `native-host/host.py` | Local media helper source |
| `native-host/build-host.ps1` | Windows helper build script |
| `native-host/install-windows.ps1` | Windows dependency, helper and browser registration installer |
| `native-host/uninstall-windows.ps1` | Windows native-helper uninstaller |
| `native-host/install-linux.sh` | Linux helper installer |
| `native-host/install-macos.sh` | macOS helper installer |
| `tests/` | Existing helper and media-capture tests |

The native helper's generated build environment and compiled output are created locally by the installer and are not required in the source ZIP.

---

## 14. Third-party components

The native helper build installs third-party components from their official package sources:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — GNU General Public License v3.0 or later.
- [yt-dlp-ejs](https://github.com/yt-dlp/ejs) — Unlicense; the project also includes components under their respective MIT/ISC terms.
- [Deno](https://deno.com/) — installed separately; consult the Deno distribution's license.
- [FFmpeg](https://ffmpeg.org/) — installed separately; licensing depends on the selected build and enabled codecs.
- [PyInstaller](https://pyinstaller.org/) — used to package the local native helper.

Review the respective upstream projects and the license terms of the binaries installed on your system before redistributing a built package.

---

## 15. Validation notes

The source package includes the existing tests under `tests/`. Automated checks can validate source syntax and local test behavior, but they cannot prove that every browser, website or live stream will work.

Live testing should be performed on the target computer after installation. Test at least:

- Native helper connection in the chosen browser.
- A direct MP4, MP3 and subtitle resource.
- An accessible HLS master playlist with multiple resolutions.
- An accessible DASH manifest.
- A permitted iframe player.
- A signed-in site only when using the user's own opted-in browser profile.
- A denied or protected resource to confirm MediaDock reports the restriction instead of claiming success.

**This package intentionally keeps the working version3 application logic and extension manifest version unchanged.**
