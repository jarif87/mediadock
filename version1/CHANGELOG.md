# MediaDock 4.3.0

## Focused media rebuild

- Removed the generic Files tab, arbitrary URL downloader, document/image/archive/program handling and generic original-file download engine.
- Restricted detection and download jobs to video, audio and subtitles.
- Added a MAIN-world page bridge at `document_start` to observe fetch/XHR response metadata, resource timing entries and Media Source Extensions signals without reading response bodies.
- Kept the isolated content script for DOM/media-element scanning and encrypted-media detection.
- Expanded network observation for HLS/DASH manifests and direct media MIME types, including extensionless media endpoints.
- Added media-only browser download capture for direct video/audio/subtitle downloads. Failed capture resumes the original browser download; this is not a browser-wide default-download-manager replacement.
- Added HTTP 401/403/429/451 diagnostics without storing request headers or credentials.
- Added a fresh `md430_tab_` session namespace to prevent stale results from older releases.
- Removed the old folder-sorting takeover script and generic browser download manager view.
- Added ffprobe stream verification for MP4/MP3 and SRT timing/cue validation before reporting success.
- Corrected the extension manifest version to 4.3.0 and updated the Windows native-host executable version stamp.

## Validation boundary

Static syntax checks and automated tests can validate the package structure and internal logic. Real Chrome/Edge behavior, Windows helper installation, and live extraction across target websites must still be tested on the user's computer. Universal detection is attempted; universal successful downloading cannot be guaranteed because sites control authentication, DRM, availability and server responses.
