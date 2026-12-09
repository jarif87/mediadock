# MediaDock 1.0.1 — HLS compatibility update

## Fixed

- Fixed FFmpeg HLS downloads that failed when a provider used non-standard or extensionless segment filenames.
- Added FFmpeg HLS input options `allowed_extensions=ALL`, `allowed_segment_extensions=ALL`, and `extension_picky=0` for manifest-based downloads.
- Restricted nested HLS input protocols to HTTP/HTTPS and their required transport/crypto protocols; the local `file` protocol is excluded.
- Preserved Referer, Origin, User-Agent and optional browser-cookie handling.
- Kept the existing HLS/DASH parser, quality selection, resolution colors, direct media path, and DRM/access-control protections.

## Compatibility boundary

This specifically fixes an FFmpeg HLS segment-extension rejection like the one shown in the user's screenshot. It does not guarantee every website: expired signatures, missing session credentials, inaccessible frames, POST-only player APIs, DRM and site access controls may still prevent extraction.

## Validation

- Unit regression test confirms the HLS input options and network-only protocol whitelist.
- Local HTTP HLS test with a custom `.chunk` segment extension passed with FFmpeg 7.1.5 and ffprobe.
- Python unit tests, JavaScript syntax checks, Python compilation and ZIP integrity checks are recorded in `RELEASE_VALIDATION.md`.
- Live testing against the user's third-party websites remains required.
