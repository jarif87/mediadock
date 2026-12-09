#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
EXTENSION_ID="djeliikngionikioljhlpkniifmccikl"
if [ ! -x "$ROOT/.build-venv/bin/python" ]; then python3 -m venv "$ROOT/.build-venv"; fi
"$ROOT/.build-venv/bin/python" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11 or newer is required"'
"$ROOT/.build-venv/bin/python" -m pip install --upgrade pip "yt-dlp[default]" pyinstaller
"$ROOT/.build-venv/bin/python" -m PyInstaller --clean --noconfirm --onefile --name mediadock_host --collect-all yt_dlp --collect-all yt_dlp_ejs "$ROOT/host.py"
HOST_BIN="$ROOT/dist/mediadock_host"
chmod 755 "$HOST_BIN"
MANIFEST="$ROOT/com.nikaorvion.mediadock.json"
python3 - "$HOST_BIN" "$MANIFEST" "$EXTENSION_ID" <<'PY'
import json,sys
payload={"name":"com.nikaorvion.mediadock","description":"MediaDock local media extraction helper","path":sys.argv[1],"type":"stdio","allowed_origins":["chrome-extension://"+sys.argv[3]+"/"]}
with open(sys.argv[2],"w",encoding="utf-8") as stream: json.dump(payload,stream)
PY
for directory in \
  "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts" \
  "$HOME/Library/Application Support/Microsoft Edge/NativeMessagingHosts" \
  "$HOME/Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts" \
  "$HOME/Library/Application Support/Vivaldi/NativeMessagingHosts" \
  "$HOME/Library/Application Support/com.operasoftware.Opera/NativeMessagingHosts" \
  "$HOME/Library/Application Support/Arc/User Data/NativeMessagingHosts"; do
  mkdir -p "$directory"
  cp "$MANIFEST" "$directory/com.nikaorvion.mediadock.json"
done
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then printf '%s\n' "Install FFmpeg with Homebrew: brew install ffmpeg"; fi
if ! command -v deno >/dev/null 2>&1; then printf '%s\n' "Install Deno 2.3 or newer: brew install deno"; fi
printf '%s\n' "MediaDock helper installed. Restart the browser."
