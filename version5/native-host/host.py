import json
import base64
import os
import html
import re
import shutil
import struct
import subprocess
import sys
import threading
import traceback
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

try:
    from yt_dlp import YoutubeDL
except Exception as import_error:
    YoutubeDL = None
    YTDLP_IMPORT_ERROR = str(import_error)
else:
    YTDLP_IMPORT_ERROR = ""

OUTPUT_LOCK = threading.Lock()
JOBS_LOCK = threading.Lock()
JOBS = {}

class DownloadCancelled(Exception):
    pass

class HostLogger:
    def debug(self, message):
        return None
    def warning(self, message):
        return None
    def error(self, message):
        return None


def send_message(payload):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with OUTPUT_LOCK:
        sys.stdout.buffer.write(struct.pack("<I", len(data)))
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def read_message():
    header = sys.stdin.buffer.read(4)
    if not header:
        return None
    if len(header) != 4:
        raise EOFError("Incomplete native messaging header.")
    length = struct.unpack("<I", header)[0]
    if length < 2 or length > 1024 * 1024:
        raise ValueError("Native messaging payload length is invalid.")
    payload = sys.stdin.buffer.read(length)
    if len(payload) != length:
        raise EOFError("Incomplete native messaging payload.")
    return json.loads(payload.decode("utf-8"))


def validate_url(value):
    parsed = urlsplit(str(value or ""))
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only public HTTP and HTTPS page URLs can be analyzed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not accepted.")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))


def safe_error(error):
    error = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).replace("ERROR: ERROR:", "ERROR:")
    value = str(error or "Unknown error")
    value = re.sub(r"https?://[^\s'\"]+", lambda match: urlsplit(match.group(0)).scheme + "://" + (urlsplit(match.group(0)).hostname or "media host") + "/…", value)
    value = re.sub(r"[\r\n\t]+", " ", value)
    return value[:1200]


def cookie_params(request):
    if not request.get("useCookies"):
        return {}
    browser = str(request.get("browser") or "chrome").lower()
    allowed = {"chrome", "edge", "brave", "vivaldi", "opera", "chromium"}
    if browser not in allowed:
        raise ValueError("Unsupported browser selected for optional cookie access.")
    return {"cookiesfrombrowser": (browser, None, None, None)}


def output_directory(request):
    configured = str(request.get("outputDirectory") or "").strip()
    directory = Path(configured).expanduser() if configured else Path.home() / "Downloads" / "MediaDock"
    if len(str(directory)) > 1024:
        raise ValueError("The selected download folder path is too long.")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if not directory.is_dir():
            raise ValueError("The selected download location is not a folder.")
        return directory.resolve()
    except Exception as error:
        if isinstance(error, ValueError):
            raise
        raise RuntimeError(f"MediaDock cannot use the selected download folder: {safe_error(error)}")


def choose_output_directory(current_path=""):
    initial = Path(str(current_path or "")).expanduser() if current_path else Path.home() / "Downloads"
    if not initial.exists() or not initial.is_dir():
        initial = Path.home() / "Downloads"
    if sys.platform == "darwin" and shutil.which("osascript"):
        script = 'POSIX path of (choose folder with prompt "Choose where MediaDock saves files")'
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            if "-128" in (result.stderr or ""):
                return ""
            raise RuntimeError(f"The macOS folder picker failed: {safe_error(result.stderr or result.stdout)}")
        selected = result.stdout.strip()
        return str(Path(selected).resolve()) if selected else ""
    if sys.platform.startswith("linux"):
        if shutil.which("zenity"):
            result = subprocess.run(["zenity", "--file-selection", "--directory", "--title=Choose where MediaDock saves files", f"--filename={initial}/"], capture_output=True, text=True, timeout=120)
            if result.returncode == 1:
                return ""
            if result.returncode != 0:
                raise RuntimeError(f"The folder picker failed: {safe_error(result.stderr or result.stdout)}")
            selected = result.stdout.strip()
            return str(Path(selected).resolve()) if selected else ""
        if shutil.which("kdialog"):
            result = subprocess.run(["kdialog", "--getexistingdirectory", str(initial), "Choose where MediaDock saves files"], capture_output=True, text=True, timeout=120)
            if result.returncode != 0:
                return ""
            selected = result.stdout.strip()
            return str(Path(selected).resolve()) if selected else ""
    if sys.platform == "win32":
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        if not powershell:
            raise RuntimeError("Windows PowerShell was not found, so MediaDock cannot open the folder picker.")
        initial_encoded = base64.b64encode(str(initial).encode("utf-8")).decode("ascii")
        command = (
            "$ErrorActionPreference='Stop';"
            "Add-Type -AssemblyName System.Windows.Forms;"
            f"$initial=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{initial_encoded}'));"
            "$dialog=New-Object System.Windows.Forms.FolderBrowserDialog;"
            "$dialog.Description='Choose where MediaDock saves files';"
            "$dialog.ShowNewFolderButton=$true;"
            "if(Test-Path -LiteralPath $initial){$dialog.SelectedPath=$initial};"
            "try{if($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){[Console]::Out.Write($dialog.SelectedPath)}}"
            "finally{$dialog.Dispose()}"
        )
        result = subprocess.run(
            [powershell, "-NoLogo", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        if result.returncode != 0:
            raise RuntimeError(f"The Windows folder picker failed: {safe_error(result.stderr or result.stdout)}")
        selected = (result.stdout or "").strip()
        if not selected:
            return ""
        selected_path = Path(selected).expanduser()
        if not selected_path.is_dir():
            raise RuntimeError("The selected download location is not an accessible folder.")
        return str(selected_path.resolve())
    raise RuntimeError("No supported system folder picker was found. Install zenity or kdialog on Linux, or use the default Downloads/MediaDock folder.")


def open_path(path_value):
    path = Path(str(path_value or "")).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"The saved location no longer exists: {path}")
    resolved = path.resolve()
    if sys.platform == "win32":
        os.startfile(str(resolved))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(resolved)])
    else:
        subprocess.Popen(["xdg-open", str(resolved)])
    return str(resolved)


def base_options(request):
    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": HostLogger(),
        "noplaylist": True,
        "cachedir": False,
        "socket_timeout": 30,
        "retries": 8,
        "extractor_retries": 5,
        "file_access_retries": 5,
        "fragment_retries": 12,
        "skip_unavailable_fragments": False,
        "concurrent_fragment_downloads": 4,
        "continuedl": True,
        "overwrites": False,
        "windowsfilenames": True,
        "http_chunk_size": 10 * 1024 * 1024,
        "paths": {"home": str(output_directory(request))},
        "outtmpl": {"default": "%(title).160B [%(id)s] [%(format_id)s].%(ext)s"},
    }
    referer = str(request.get("referer") or "")
    headers = {}
    user_agent = str(request.get("userAgent") or "")
    if user_agent and len(user_agent) <= 512:
        headers["User-Agent"] = user_agent
    if referer:
        parsed = urlsplit(referer)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            headers["Referer"] = referer
            headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"
    if headers:
        options["http_headers"] = headers
    options.update(cookie_params(request))
    return options


def compact_format(item):
    return {
        "format_id": str(item.get("format_id") or ""),
        "ext": str(item.get("ext") or ""),
        "width": item.get("width"),
        "height": item.get("height"),
        "fps": item.get("fps"),
        "tbr": item.get("tbr"),
        "filesize": item.get("filesize") or item.get("filesize_approx"),
        "vcodec": str(item.get("vcodec") or "none"),
        "acodec": str(item.get("acodec") or "none"),
        "format_note": str(item.get("format_note") or ""),
        "protocol": str(item.get("protocol") or ""),
        "language": str(item.get("language") or ""),
        "quality": item.get("quality"),
        "dynamic_range": str(item.get("dynamic_range") or ""),
        "audio_channels": item.get("audio_channels"),
        "container": str(item.get("container") or ""),
    }


def deno_is_ready():
    executable = shutil.which("deno")
    if not executable:
        return False
    try:
        result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=5, check=True)
        match = re.search(r"deno\s+(\d+)\.(\d+)\.(\d+)", result.stdout)
        return bool(match and tuple(map(int, match.groups())) >= (2, 3, 0))
    except Exception:
        return False


def require_youtube_runtime(url):
    host = (urlsplit(url).hostname or "").lower()
    if host == "youtu.be" or host.endswith("youtube.com"):
        if not deno_is_ready():
            raise RuntimeError("Full YouTube extraction requires Deno 2.3 or newer on PATH. Install or update Deno, restart the browser, and analyze the page again.")


def _has_extractor_media(info):
    if not isinstance(info, dict):
        return False
    if info.get("formats"):
        return True
    if info.get("url") and (info.get("vcodec") or info.get("acodec")):
        return True
    return bool(info.get("subtitles") or info.get("automatic_captions"))


def _should_try_generic(error):
    message = str(error or "").lower()
    if any(code in message for code in ("http error 401", "http error 403", "http error 404", "http error 429", "http error 451")):
        return False
    return any(marker in message for marker in (
        "unsupported url", "unsupported webpage", "no suitable extractor",
        "no extractor", "unable to extract", "no media found",
        "no formats found", "not a supported url"
    ))


def extract_info_with_fallback(ydl, url, download=False, prefer_generic=False):
    """Try the site's dedicated extractor first, then yt-dlp's generic extractor.

    The fallback is intentionally limited to extractor/format-recognition failures.
    HTTP access denials are not retried or bypassed.
    """
    if prefer_generic:
        return ydl.extract_info(url, download=download, force_generic_extractor=True), True

    try:
        info = ydl.extract_info(url, download=download)
    except Exception as first_error:
        if not _should_try_generic(first_error):
            raise
        try:
            return ydl.extract_info(url, download=download, force_generic_extractor=True), True
        except Exception as generic_error:
            raise RuntimeError(
                "The website-specific extractor failed, and the generic extractor could not resolve this page. "
                f"Site extractor: {safe_error(first_error)}. Generic fallback: {safe_error(generic_error)}"
            ) from generic_error

    if not download and not _has_extractor_media(info):
        try:
            generic_info = ydl.extract_info(url, download=False, force_generic_extractor=True)
            if _has_extractor_media(generic_info):
                return generic_info, True
        except Exception:
            pass
    return info, False


def list_formats(request):
    url = validate_url(request.get("url"))
    require_youtube_runtime(url)
    if YoutubeDL is None:
        raise RuntimeError("yt-dlp is not installed in the native helper. Re-run the helper installer.")
    options = base_options(request)
    # Metadata scans should fail over promptly; actual downloads keep the
    # more resilient retry policy in base_options().
    options.update({
        "skip_download": True,
        "extract_flat": False,
        "ignoreerrors": False,
        "socket_timeout": 15,
        "retries": 2,
        "extractor_retries": 2,
        "file_access_retries": 1,
        "fragment_retries": 2,
    })
    extractor_error = None
    try:
        with YoutubeDL(options) as ydl:
            info, used_generic = extract_info_with_fallback(
                ydl, url, download=False, prefer_generic=bool(request.get("forceGeneric"))
            )
    except Exception as error:
        info, used_generic = {}, bool(request.get("forceGeneric"))
        extractor_error = error
    if not isinstance(info, dict):
        info = {}
    raw_formats = info.get("formats") or []
    protected = bool(info.get("is_drm") or info.get("has_drm") or any(item.get("has_drm") for item in raw_formats if isinstance(item, dict)))
    video_formats = []
    audio_formats = []
    seen_video = set()
    seen_audio = set()
    for item in raw_formats:
        if not isinstance(item, dict) or not item.get("format_id") or item.get("has_drm"):
            continue
        value = compact_format(item)
        has_video = value["vcodec"] != "none"
        has_audio = value["acodec"] != "none"
        if has_video:
            key = (value["format_id"], value["height"], value["ext"])
            if key not in seen_video:
                seen_video.add(key)
                video_formats.append(value)
        if has_audio and not has_video:
            key = (value["format_id"], value["ext"], value["acodec"])
            if key not in seen_audio:
                seen_audio.add(key)
                audio_formats.append(value)
    video_formats.sort(key=lambda item: (item.get("height") or 0, item.get("fps") or 0, item.get("tbr") or 0, item.get("filesize") or 0), reverse=True)
    audio_formats.sort(key=lambda item: (item.get("tbr") or 0, item.get("filesize") or 0), reverse=True)
    subtitles = []
    for automatic, key in ((False, "subtitles"), (True, "automatic_captions")):
        for code, tracks in (info.get(key) or {}).items():
            label = code
            if tracks:
                label = str(tracks[0].get("name") or tracks[0].get("language") or code)
            subtitles.append({"code": str(code), "label": label, "automatic": automatic})
    subtitles.sort(key=lambda item: (item["code"], item["automatic"]))

    manifest_fallback = None
    if not protected and not video_formats and not audio_formats:
        manifest_fallback = inspect_manifest_fallback(request, url)
        if manifest_fallback and manifest_fallback.get("manifestError"):
            if not subtitles:
                if extractor_error:
                    raise RuntimeError(
                        f"Site extractor: {safe_error(extractor_error)}. "
                        f"Manifest inspection: {manifest_fallback['manifestError']}"
                    ) from extractor_error
                raise RuntimeError(manifest_fallback["manifestError"])
            manifest_fallback = None
        elif manifest_fallback:
            protected = bool(manifest_fallback.get("protectedContent"))
            if not protected:
                video_formats = manifest_fallback.get("videoFormats") or []
                audio_formats = manifest_fallback.get("audioFormats") or []
                subtitles = manifest_fallback.get("subtitleLanguages") or subtitles
    if extractor_error and not video_formats and not audio_formats and not subtitles and not protected:
        raise RuntimeError(safe_error(extractor_error)) from extractor_error

    duration = info.get("duration")
    duration_label = "Duration unknown"
    if isinstance(duration, (int, float)) and duration >= 0:
        seconds = int(duration)
        duration_label = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
    return {
        "title": str(info.get("title") or "Untitled media"),
        "extractor": (
            "HLS manifest parser" if manifest_fallback and manifest_fallback.get("manifestFallback") == "hls"
            else "DASH manifest parser" if manifest_fallback and manifest_fallback.get("manifestFallback") == "dash"
            else str(info.get("extractor_key") or info.get("extractor") or "Media extractor")
        ),
        "extractorMode": "manifest" if manifest_fallback else "generic" if used_generic else "site",
        "forceGeneric": bool(used_generic),
        "manifestFallback": manifest_fallback.get("manifestFallback") if manifest_fallback else "",
        "duration": duration,
        "durationLabel": duration_label,
        "live": bool(info.get("is_live") or info.get("live_status") == "is_live"),
        "thumbnail": str(info.get("thumbnail") or ""),
        "protectedContent": protected,
        "videoFormats": [] if protected else video_formats,
        "audioFormats": [] if protected else audio_formats,
        "subtitleLanguages": [] if protected else subtitles,
    }


def ensure_ffmpeg():
    missing = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    if missing:
        raise RuntimeError(f"Missing media tools on PATH: {', '.join(missing)}. Install FFmpeg including ffprobe, then reopen the browser.")


def selected_format_spec(info, request):
    format_id = str(request.get("formatId") or "best")
    if format_id == "best":
        return "bv*+ba/b"
    selected = next((item for item in (info.get("formats") or []) if str(item.get("format_id")) == format_id), None)
    if selected is None:
        raise ValueError("The selected format is no longer available. Analyze the page again and choose a current format.")
    if selected.get("has_drm"):
        raise RuntimeError("Protected content, cannot download.")
    vcodec = str(selected.get("vcodec") or "none")
    acodec = str(selected.get("acodec") or "none")
    if vcodec != "none" and acodec == "none":
        return f"{format_id}+bestaudio/best"
    return format_id


def verify_media_output(path_value, kind):
    path = Path(path_value)
    if not path.is_file() or path.stat().st_size <= 0:
        raise RuntimeError("The output file is missing or empty.")
    if kind == "subtitle":
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        timing = re.search(r"(?m)^\d{2}:\d{2}:\d{2},\d{3}\s+-->\s+\d{2}:\d{2}:\d{2},\d{3}", text)
        cue_text = re.sub(r"(?m)^\d+\s*$", "", text)
        cue_text = re.sub(r"(?m)^\d{2}:\d{2}:\d{2},\d{3}\s+-->.*$", "", cue_text)
        if not timing or not cue_text.strip():
            raise RuntimeError("The saved subtitle does not contain valid SRT timing and cue text.")
        return True
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is required to verify the completed media output. Install FFmpeg/ffprobe and retry.")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=45
    )
    if result.returncode != 0:
        raise RuntimeError("ffprobe could not read the completed media file: " + safe_error(result.stderr or result.stdout))
    try:
        streams = json.loads(result.stdout or "{}").get("streams") or []
    except Exception:
        streams = []
    stream_types = {str(stream.get("codec_type") or "") for stream in streams if isinstance(stream, dict)}
    required = "video" if kind == "video" else "audio"
    if required not in stream_types:
        raise RuntimeError(f"The saved {kind} file does not contain a readable {required} stream.")
    return True


def run_download(request, cancel_event):
    url = validate_url(request.get("url"))
    kind = str(request.get("kind") or "video")
    if kind not in ("video", "audio", "subtitle"):
        raise ValueError("MediaDock only downloads video, audio and subtitles.")
    if request.get("manifestFallback") in ("hls", "dash") and kind in ("video", "audio"):
        return run_manifest_fallback_download(request, cancel_event)
    require_youtube_runtime(url)
    if YoutubeDL is None:
        raise RuntimeError("yt-dlp is not installed in the native helper. Re-run the helper installer.")
    if request.get("command") == "download_direct":
        request = {**request, "formatId": "best"}
    options = base_options(request)
    options.update({
        "progress_hooks": [],
        "postprocessor_hooks": [],
        "ignoreerrors": False,
        "noprogress": False,
        "progress_with_newline": True,
    })
    output_dir = output_directory(request)
    requested_title = re.sub(r"[\\/:*?%\"<>|\x00-\x1f]+", "_", str(request.get("title") or "")).strip(" .")[:120] or "MediaDock"
    started_at = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_suffix = re.sub(r"[^A-Za-z0-9]", "", str(request.get("jobId") or ""))[:8] or str(int(started_at * 1000))
    options["outtmpl"] = {"default": str(output_dir / f"{requested_title} [{stamp}] [{job_suffix}] [%(id)s] [%(format_id)s].%(ext)s")}
    output_files = set()
    if kind in ("video", "audio"):
        ensure_ffmpeg()
        probe_options = base_options(request)
        probe_options.update({"skip_download": True, "ignoreerrors": False})
        with YoutubeDL(probe_options) as probe:
            info, used_generic = extract_info_with_fallback(
                probe, url, download=False, prefer_generic=bool(request.get("forceGeneric"))
            )
        if used_generic:
            request = {**request, "forceGeneric": True}
        if not isinstance(info, dict):
            raise RuntimeError("The extractor returned no media information before download.")
        if info.get("is_drm") or info.get("has_drm") or any(item.get("has_drm") for item in info.get("formats") or [] if isinstance(item, dict)):
            raise RuntimeError("Protected content, cannot download.")
        if kind == "video":
            options["format"] = selected_format_spec(info, request)
            options["merge_output_format"] = "mp4"
            options["recodevideo"] = "mp4"
        else:
            format_id = str(request.get("formatId") or "best")
            if format_id != "best" and not any(str(item.get("format_id")) == format_id and str(item.get("acodec") or "none") != "none" for item in info.get("formats") or []):
                raise ValueError("The selected audio format is no longer available. Analyze the page again.")
            options["format"] = "bestaudio/best" if format_id == "best" else format_id
            options["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "0"}]
    elif kind == "subtitle":
        ensure_ffmpeg()
        language = str(request.get("subtitleLanguage") or "")
        if not language or len(language) > 80:
            raise ValueError("Choose a valid subtitle language first.")
        probe_options = base_options(request)
        probe_options.update({"skip_download": True, "ignoreerrors": False})
        with YoutubeDL(probe_options) as probe:
            info, used_generic = extract_info_with_fallback(
                probe, url, download=False, prefer_generic=bool(request.get("forceGeneric"))
            )
        if used_generic:
            request = {**request, "forceGeneric": True}
        if info.get("is_drm") or info.get("has_drm") or any(item.get("has_drm") for item in info.get("formats") or [] if isinstance(item, dict)):
            raise RuntimeError("Protected content, cannot download.")
        available_languages = set((info.get("subtitles") or {}).keys()) | set((info.get("automatic_captions") or {}).keys())
        if language not in available_languages:
            raise ValueError(f"Subtitle language '{language}' is no longer available. Analyze the page again and choose another track.")
        options.update({
            "skip_download": True,
            "writesubtitles": not bool(request.get("subtitleAutomatic")),
            "writeautomaticsub": bool(request.get("subtitleAutomatic")),
            "subtitleslangs": [language],
            "subtitlesformat": "best",
            "convertsubtitles": "srt",
        })
    else:
        raise ValueError("Unsupported download type.")

    def progress_hook(data):
        if cancel_event.is_set():
            raise DownloadCancelled("Download cancelled by user.")
        status = data.get("status")
        if status == "finished" and data.get("filename"):
            output_files.add(str(data.get("filename")))
        if status == "downloading":
            downloaded = int(data.get("downloaded_bytes") or 0)
            total = int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0)
            percent = (downloaded / total * 100) if total else 0
            send_message({
                "type": "JOB_PROGRESS",
                "tabId": request.get("tabId"),
                "jobId": request.get("jobId"),
                "progress": round(min(percent, 99.9), 2),
                "downloadedBytes": downloaded,
                "totalBytes": total,
                "speed": int(data.get("speed") or 0),
                "eta": data.get("eta"),
                "stage": "Downloading",
            })
        elif status == "finished":
            send_message({
                "type": "JOB_PROGRESS",
                "tabId": request.get("tabId"),
                "jobId": request.get("jobId"),
                "progress": 99,
                "stage": "Preparing final file",
            })

    def postprocessor_hook(data):
        info = data.get("info_dict") or {}
        filepath = info.get("filepath") or info.get("_filename")
        if filepath:
            output_files.add(str(filepath))

    options["progress_hooks"] = [progress_hook]
    options["postprocessor_hooks"] = [postprocessor_hook]
    options["logger"] = HostLogger()
    with YoutubeDL(options) as ydl:
        extract_info_with_fallback(
            ydl, url, download=True, prefer_generic=bool(request.get("forceGeneric"))
        )
    if cancel_event.is_set():
        raise DownloadCancelled("Download cancelled by user.")
    recent_files = [path for path in output_dir.iterdir() if path.is_file() and path.stat().st_mtime >= started_at - 2 and job_suffix in path.name]
    output_files.update(str(path) for path in recent_files)
    expected_extension = {"video": ".mp4", "audio": ".mp3", "subtitle": ".srt"}[kind]
    verified_files = []
    verification_errors = []
    for value in output_files:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = output_dir / candidate
        if candidate.is_file() and candidate.suffix.lower() == expected_extension and candidate.stat().st_size > 0:
            try:
                verify_media_output(candidate, kind)
                verified_files.append(candidate.resolve())
            except Exception as error:
                verification_errors.append(safe_error(error))
                continue
    if not verified_files:
        detail = "; ".join(verification_errors[:2])
        suffix = f" Verification details: {detail}" if detail else ""
        raise RuntimeError(f"yt-dlp finished, but MediaDock could not verify a completed {expected_extension} file in {output_dir}. The download is marked failed instead of showing a false success.{suffix}")
    final_path = max(verified_files, key=lambda path: path.stat().st_mtime)
    return {
        "filename": final_path.name,
        "outputPath": str(final_path),
        "outputDirectory": str(output_dir),
        "size": final_path.stat().st_size,
        "kind": kind
    }


def vtt_timestamp_to_srt(value):
    value = value.strip().replace(".", ",")
    parts = value.split(":")
    if len(parts) == 2:
        value = "00:" + value
    elif len(parts) == 1:
        value = "00:00:" + value
    return value


def convert_vtt_text(source):
    lines = source.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cues = []
    index = 0
    position = 0
    while position < len(lines):
        line = lines[position].strip()
        if not line or line == "WEBVTT" or line.startswith(("Kind:", "Language:")):
            position += 1
            continue
        if line.startswith(("NOTE", "STYLE", "REGION")):
            position += 1
            while position < len(lines) and lines[position].strip():
                position += 1
            continue
        if "-->" not in line and position + 1 < len(lines) and "-->" in lines[position + 1]:
            position += 1
            line = lines[position].strip()
        if "-->" not in line:
            position += 1
            continue
        timing = line.split("-->", 1)
        start = timing[0].strip().split()[0]
        end = timing[1].strip().split()[0]
        position += 1
        text_lines = []
        while position < len(lines) and lines[position].strip():
            text_lines.append(lines[position].strip())
            position += 1
        text_value = "\n".join(text_lines)
        text_value = re.sub(r"<[^>]+>", "", text_value)
        text_value = html.unescape(text_value).strip()
        if text_value:
            index += 1
            cues.append(f"{index}\n{vtt_timestamp_to_srt(start)} --> {vtt_timestamp_to_srt(end)}\n{text_value}")
        position += 1
    if not cues:
        raise RuntimeError("The subtitle file contained no readable WebVTT cues.")
    return "\n\n".join(cues) + "\n"



def unique_output_path(output_dir, title, stamp, job_suffix, extension):
    base = re.sub(r"[\\/:*?%\"<>|\x00-\x1f]+", "_", str(title or "MediaDock media")).strip(" .")[:120] or "MediaDock media"
    candidate = output_dir / f"{base} [{stamp}] [{job_suffix}].{extension}"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{base} [{stamp}] [{job_suffix}] ({counter}).{extension}"
        counter += 1
    return candidate


def direct_request_opener(request, headers):
    request_object = urllib.request.Request(validate_url(request.get("url")), headers=headers, method="GET")
    if not request.get("useCookies"):
        return urllib.request.build_opener(), request_object
    if YoutubeDL is None:
        raise RuntimeError("Browser-cookie access requires the installed yt-dlp helper.")
    try:
        with YoutubeDL(base_options(request)) as cookie_loader:
            cookiejar = getattr(cookie_loader, "cookiejar", None)
        if cookiejar is None:
            raise RuntimeError("The selected browser cookie store was not available.")
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookiejar)), request_object
    except Exception as error:
        raise RuntimeError("Could not read the selected browser cookies for this media request: " + safe_error(error))



def _safe_header_value(value):
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip()[:2048]


def media_headers(request, url):
    headers = {
        "User-Agent": _safe_header_value(request.get("userAgent") or "Mozilla/5.0")[:512],
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }
    referer = str(request.get("referer") or "")
    parsed_referer = urlsplit(referer)
    if parsed_referer.scheme in ("http", "https") and parsed_referer.hostname:
        headers["Referer"] = _safe_header_value(referer)
        headers["Origin"] = f"{parsed_referer.scheme}://{parsed_referer.netloc}"
    return headers


def ffmpeg_cookie_option(request):
    """Return an FFmpeg cookie jar string only when the user opted in."""
    if not request.get("useCookies") or YoutubeDL is None:
        return ""
    try:
        with YoutubeDL(base_options(request)) as cookie_loader:
            cookiejar = getattr(cookie_loader, "cookiejar", None)
            if cookiejar is None:
                return ""
            rows = []
            for cookie in cookiejar:
                name = _safe_header_value(getattr(cookie, "name", ""))
                value = _safe_header_value(getattr(cookie, "value", ""))
                domain = _safe_header_value(getattr(cookie, "domain", ""))
                path = _safe_header_value(getattr(cookie, "path", "/")) or "/"
                if not name or not domain or ";" in name or ";" in value:
                    continue
                rows.append(f"{name}={value}; path={path}; domain={domain};")
            return "\n".join(rows)[:128 * 1024]
    except Exception as error:
        raise RuntimeError("Could not read the selected browser cookies for this manifest: " + safe_error(error))


def ffmpeg_input_args(request, url):
    """Build a network-only HLS input with support for non-standard segment names.

    Some legitimate HLS providers use extensionless or custom-named segments.
    FFmpeg's HLS demuxer rejects those by default via allowed_segment_extensions
    and extension_picky. Permit those names while explicitly excluding the local
    file protocol so a remote playlist cannot make FFmpeg read local files.
    """
    headers = media_headers(request, url)
    header_text = "".join(f"{key}: {value}\r\n" for key, value in headers.items() if value)
    args = []
    if header_text:
        args.extend(["-headers", header_text])
    cookies = ffmpeg_cookie_option(request)
    if cookies:
        args.extend(["-cookies", cookies])
    args.extend([
        "-protocol_whitelist", "http,https,tcp,tls,crypto,data",
        "-allowed_extensions", "ALL",
        "-allowed_segment_extensions", "ALL",
        "-extension_picky", "0",
        "-i", validate_url(url),
    ])
    return args


def read_manifest_document(request, url, max_bytes=8 * 1024 * 1024):
    request = {**request, "url": validate_url(url)}
    headers = media_headers(request, url)
    opener, request_object = direct_request_opener(request, headers)
    try:
        response = opener.open(request_object, timeout=30)
    except Exception as error:
        raise RuntimeError("Could not read the detected stream manifest: " + safe_error(error))
    with response:
        status = int(getattr(response, "status", response.getcode()) or 0)
        if status < 200 or status >= 300:
            raise RuntimeError(f"The stream manifest returned HTTP {status}.")
        content_type = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        raw = response.read(max_bytes + 1)
        final_url = response.geturl() or url
    if len(raw) > max_bytes:
        raise RuntimeError("The stream manifest exceeded the 8 MB inspection limit.")
    if content_type in ("text/html", "application/xhtml+xml", "application/json"):
        raise RuntimeError(f"The detected URL returned {content_type}, not a stream manifest.")
    text_value = raw.decode("utf-8-sig", errors="replace")
    if text_value.lstrip().lower().startswith(("<!doctype html", "<html", "{")):
        raise RuntimeError("The detected URL returned a webpage or JSON response, not a stream manifest.")
    return text_value, final_url, content_type


def parse_hls_attributes(value):
    attributes = {}
    pattern = re.compile(r'([A-Z0-9-]+)=("(?:[^"\\\\]|\\\\.)*"|[^,]*)', re.I)
    for match in pattern.finditer(str(value or "")):
        raw = match.group(2).strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1].replace(r'\\"', '"')
        attributes[match.group(1).upper()] = raw
    return attributes


def inspect_hls_manifest(text_value, final_url):
    lines = [line.strip() for line in str(text_value or "").replace("\r", "").split("\n") if line.strip()]
    if not lines or lines[0].lstrip("\ufeff") != "#EXTM3U":
        return None
    if any(line.startswith(("#EXT-X-KEY:", "#EXT-X-SESSION-KEY:")) and (
        "METHOD=SAMPLE-AES" in line.upper()
        or re.search(r'KEYFORMAT=(?!\"?identity\"?)(?:\"[^\"]+\"|[^,]+)', line, re.I)
    ) for line in lines):
        return {"protectedContent": True, "videoFormats": [], "audioFormats": [], "subtitleLanguages": [], "manifestFallback": "hls"}

    audio_groups = {}
    audio_formats = []
    for line in lines:
        if not line.startswith("#EXT-X-MEDIA:"):
            continue
        attributes = parse_hls_attributes(line.split(":", 1)[1])
        if attributes.get("TYPE", "").upper() == "AUDIO":
            uri = attributes.get("URI")
            if uri:
                media_url = urljoin(final_url, uri)
                group_id = attributes.get("GROUP-ID", "")
                if group_id not in audio_groups or attributes.get("DEFAULT", "NO").upper() == "YES":
                    audio_groups[group_id] = media_url
                audio_formats.append({
                    "format_id": f"mdhls_a_{len(audio_formats)}",
                    "ext": "m4a",
                    "width": None,
                    "height": None,
                    "fps": None,
                    "tbr": None,
                    "filesize": None,
                    "vcodec": "none",
                    "acodec": "aac",
                    "format_note": attributes.get("NAME") or attributes.get("LANGUAGE") or "HLS audio",
                    "protocol": "m3u8_native",
                    "language": attributes.get("LANGUAGE", ""),
                    "mediaDockUrl": media_url,
                })

    video_formats = []
    for index, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF:"):
            continue
        attributes = parse_hls_attributes(line.split(":", 1)[1])
        uri = next((candidate for candidate in lines[index + 1:] if not candidate.startswith("#")), "")
        if not uri:
            continue
        media_url = urljoin(final_url, uri)
        resolution = attributes.get("RESOLUTION", "")
        width = height = None
        match = re.fullmatch(r"(\d+)x(\d+)", resolution)
        if match:
            width, height = int(match.group(1)), int(match.group(2))
        bandwidth = attributes.get("AVERAGE-BANDWIDTH") or attributes.get("BANDWIDTH") or ""
        try:
            bitrate = round(float(bandwidth) / 1000, 2) if bandwidth else None
        except ValueError:
            bitrate = None
        try:
            fps = float(attributes.get("FRAME-RATE", "")) or None
        except ValueError:
            fps = None
        codecs = [codec.strip() for codec in attributes.get("CODECS", "").split(",") if codec.strip()]
        audio_codec = next((codec for codec in codecs if codec.lower().startswith(("mp4a", "ac-3", "ec-3", "opus", "vorbis"))), "none")
        video_codec = next((codec for codec in codecs if codec != audio_codec), "")
        audio_group = attributes.get("AUDIO", "")
        if not video_codec and audio_codec != "none":
            audio_formats.append({
                "format_id": f"mdhls_a_{len(audio_formats)}",
                "ext": "m4a",
                "width": None,
                "height": None,
                "fps": None,
                "tbr": bitrate,
                "filesize": None,
                "vcodec": "none",
                "acodec": audio_codec,
                "format_note": "HLS audio variant",
                "protocol": "m3u8_native",
                "language": "",
                "mediaDockUrl": media_url,
            })
        else:
            video_formats.append({
                "format_id": f"mdhls_v_{len(video_formats)}",
                "ext": "mp4",
                "width": width,
                "height": height,
                "fps": fps,
                "tbr": bitrate,
                "filesize": None,
                "vcodec": video_codec or "unknown",
                "acodec": audio_codec,
                "format_note": "HLS master variant",
                "protocol": "m3u8_native",
                "language": "",
                "mediaDockUrl": media_url,
                "mediaDockAudioUrl": audio_groups.get(audio_group, ""),
            })

    if not video_formats and not audio_formats and any(line.startswith("#EXTINF:") for line in lines):
        video_formats.append({
            "format_id": "mdhls_v_0",
            "ext": "mp4",
            "width": None,
            "height": None,
            "fps": None,
            "tbr": None,
            "filesize": None,
            "vcodec": "unknown",
            "acodec": "unknown",
            "format_note": "HLS media playlist",
            "protocol": "m3u8_native",
            "language": "",
            "mediaDockUrl": final_url,
            "mediaDockAudioUrl": "",
        })

    if not video_formats and not audio_formats:
        return None
    return {
        "protectedContent": False,
        "videoFormats": video_formats,
        "audioFormats": audio_formats,
        "subtitleLanguages": [],
        "manifestFallback": "hls",
    }


def _xml_local_name(tag):
    return str(tag or "").rsplit("}", 1)[-1]


def inspect_dash_manifest(text_value):
    try:
        root = ET.fromstring(text_value)
    except Exception:
        return None
    if _xml_local_name(root.tag).lower() != "mpd":
        return None
    if any(_xml_local_name(node.tag).lower() == "contentprotection" for node in root.iter()):
        return {"protectedContent": True, "videoFormats": [], "audioFormats": [], "subtitleLanguages": [], "manifestFallback": "dash"}

    video_formats = []
    audio_formats = []
    for adaptation in (node for node in root.iter() if _xml_local_name(node.tag).lower() == "adaptationset"):
        adaptation_mime = str(adaptation.attrib.get("mimeType") or "").lower()
        adaptation_type = str(adaptation.attrib.get("contentType") or "").lower()
        adaptation_codecs = str(adaptation.attrib.get("codecs") or "")
        for representation in (node for node in adaptation if _xml_local_name(node.tag).lower() == "representation"):
            mime = str(representation.attrib.get("mimeType") or adaptation_mime).lower()
            content_type = adaptation_type or ("video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") else "")
            width = representation.attrib.get("width") or adaptation.attrib.get("width")
            height = representation.attrib.get("height") or adaptation.attrib.get("height")
            try:
                width = int(width) if width else None
            except (TypeError, ValueError):
                width = None
            try:
                height = int(height) if height else None
            except (TypeError, ValueError):
                height = None
            try:
                bandwidth = float(representation.attrib.get("bandwidth") or 0) / 1000
                bitrate = round(bandwidth, 2) if bandwidth else None
            except (TypeError, ValueError):
                bitrate = None
            codecs = str(representation.attrib.get("codecs") or adaptation_codecs or "unknown")
            frame_rate = str(representation.attrib.get("frameRate") or adaptation.attrib.get("frameRate") or "")
            try:
                if "/" in frame_rate:
                    numerator, denominator = frame_rate.split("/", 1)
                    fps = float(numerator) / max(float(denominator), 1.0)
                else:
                    fps = float(frame_rate) if frame_rate else None
            except (TypeError, ValueError):
                fps = None
            if content_type == "video" or height or width:
                video_formats.append({
                    "format_id": f"mddash_v_{len(video_formats)}",
                    "ext": "mp4",
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "tbr": bitrate,
                    "filesize": None,
                    "vcodec": codecs,
                    "acodec": "none",
                    "format_note": "DASH representation",
                    "protocol": "dash",
                    "language": "",
                })
            elif content_type == "audio":
                audio_formats.append({
                    "format_id": f"mddash_a_{len(audio_formats)}",
                    "ext": "m4a",
                    "width": None,
                    "height": None,
                    "fps": None,
                    "tbr": bitrate,
                    "filesize": None,
                    "vcodec": "none",
                    "acodec": codecs,
                    "format_note": "DASH audio representation",
                    "protocol": "dash",
                    "language": str(adaptation.attrib.get("lang") or ""),
                })
    if not video_formats and not audio_formats:
        return None
    return {
        "protectedContent": False,
        "videoFormats": video_formats,
        "audioFormats": audio_formats,
        "subtitleLanguages": [],
        "manifestFallback": "dash",
    }


def enrich_single_hls_media_playlist(request, manifest_url, manifest):
    """Use ffprobe to distinguish a single HLS media playlist from audio-only HLS."""
    if not manifest or manifest.get("protectedContent"):
        return manifest
    video_formats = manifest.get("videoFormats") or []
    if len(video_formats) != 1 or video_formats[0].get("format_note") != "HLS media playlist" or manifest.get("audioFormats"):
        return manifest
    try:
        ensure_ffmpeg()
        headers = media_headers(request, manifest_url)
        header_text = "".join(f"{key}: {value}\r\n" for key, value in headers.items() if value)
        cookies = ffmpeg_cookie_option(request)
        command = [shutil.which("ffprobe"), "-v", "error"]
        if header_text:
            command.extend(["-headers", header_text])
        if cookies:
            command.extend(["-cookies", cookies])
        command.extend(["-i", validate_url(manifest_url), "-show_streams", "-of", "json"])
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            return manifest
        streams = json.loads(result.stdout or "{}").get("streams") or []
        videos = [stream for stream in streams if stream.get("codec_type") == "video"]
        audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
        selected = video_formats[0]
        if videos:
            video = videos[0]
            selected["width"] = video.get("width") or selected.get("width")
            selected["height"] = video.get("height") or selected.get("height")
            selected["vcodec"] = video.get("codec_name") or "unknown"
            selected["acodec"] = audios[0].get("codec_name") if audios else "none"
        elif audios:
            audio = dict(selected)
            audio["format_id"] = "mdhls_a_0"
            audio["ext"] = "m4a"
            audio["width"] = None
            audio["height"] = None
            audio["fps"] = None
            audio["vcodec"] = "none"
            audio["acodec"] = audios[0].get("codec_name") or "unknown"
            audio["format_note"] = "HLS audio media playlist"
            manifest["videoFormats"] = []
            manifest["audioFormats"] = [audio]
        return manifest
    except Exception:
        return manifest


def inspect_manifest_fallback(request, url):
    try:
        text_value, final_url, content_type = read_manifest_document(request, url)
    except Exception as error:
        return {"manifestError": safe_error(error)}
    if text_value.lstrip().startswith("#EXTM3U") or "mpegurl" in content_type:
        result = inspect_hls_manifest(text_value, final_url)
        if result:
            result = enrich_single_hls_media_playlist(request, final_url, result)
        return result or {"manifestError": "The response was not a readable HLS master or media playlist."}
    if re.search(r"<(?:[a-z0-9_-]+:)?mpd\b", text_value[:4096], re.I) or "dash+xml" in content_type:
        result = inspect_dash_manifest(text_value)
        return result or {"manifestError": "The response was not a readable DASH MPD manifest."}
    return {"manifestError": "The detected URL did not return an HLS or DASH manifest."}


def run_manifest_fallback_download(request, cancel_event):
    fallback = str(request.get("manifestFallback") or "").lower()
    format_id = str(request.get("formatId") or "")
    url = validate_url(request.get("url"))
    if fallback == "hls":
        ensure_ffmpeg()
        text_value, final_url, _ = read_manifest_document(request, url)
        manifest = inspect_hls_manifest(text_value, final_url)
        manifest = enrich_single_hls_media_playlist(request, final_url, manifest)
        if not manifest or manifest.get("protectedContent"):
            raise RuntimeError("The HLS stream is protected or no longer exposes a downloadable playlist.")
        if request.get("kind") == "audio" or format_id.startswith("mdhls_a_"):
            formats = manifest.get("audioFormats") or []
            selected = next((item for item in formats if item.get("format_id") == format_id), None)
            if selected is None and len(formats) == 1:
                selected = formats[0]
            if selected is None:
                raise RuntimeError("The selected HLS audio track is no longer available. Refresh qualities.")
            input_urls = [selected.get("mediaDockUrl") or final_url]
            kind = "audio"
        else:
            formats = manifest.get("videoFormats") or []
            selected = next((item for item in formats if item.get("format_id") == format_id), None)
            if selected is None and len(formats) == 1:
                selected = formats[0]
            if selected is None:
                raise RuntimeError("The selected HLS video quality is no longer available. Refresh qualities.")
            input_urls = [selected.get("mediaDockUrl") or final_url]
            if selected.get("mediaDockAudioUrl"):
                input_urls.append(selected["mediaDockAudioUrl"])
            kind = "video"
        output_dir = output_directory(request)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = re.sub(r"[^A-Za-z0-9]", "", str(request.get("jobId") or ""))[:8] or str(int(time.time() * 1000))
        extension = "mp4" if kind == "video" else "mp3"
        output_path = unique_output_path(output_dir, request.get("title") or "MediaDock stream", stamp, suffix, extension)
        command = [shutil.which("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error"]
        for input_url in input_urls:
            if cancel_event.is_set():
                raise DownloadCancelled("Download cancelled by user.")
            command.extend(ffmpeg_input_args(request, input_url))
        if kind == "video":
            command.extend(["-map", "0:v:0", "-map", "1:a:0?" if len(input_urls) > 1 else "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(output_path)])
        else:
            command.extend(["-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(output_path)])
        run_ffmpeg_checked(command, cancel_event, "Downloading HLS stream and preparing output", request)
        verify_media_output(output_path, kind)
        return {"filename": output_path.name, "outputPath": str(output_path.resolve()), "outputDirectory": str(output_dir), "size": output_path.stat().st_size, "kind": kind}

    if fallback == "dash":
        text_value, _, _ = read_manifest_document(request, url)
        manifest = inspect_dash_manifest(text_value)
        if not manifest or manifest.get("protectedContent"):
            raise RuntimeError("The DASH stream is protected or no longer exposes a downloadable representation.")
        ensure_ffmpeg()
        headers = media_headers(request, url)
        header_text = "".join(f"{key}: {value}\r\n" for key, value in headers.items() if value)
        cookies = ffmpeg_cookie_option(request)
        ffprobe = shutil.which("ffprobe")
        probe_command = [ffprobe, "-v", "error"]
        if header_text:
            probe_command.extend(["-headers", header_text])
        if cookies:
            probe_command.extend(["-cookies", cookies])
        probe_command.extend(["-i", url, "-show_streams", "-of", "json"])
        probe = subprocess.run(probe_command, capture_output=True, text=True, timeout=90)
        if probe.returncode != 0:
            raise RuntimeError("FFmpeg could not inspect the DASH representations: " + safe_error(probe.stderr or probe.stdout))
        try:
            streams = json.loads(probe.stdout or "{}").get("streams") or []
        except Exception:
            streams = []
        kind = str(request.get("kind") or "video")
        if kind == "audio" or format_id.startswith("mddash_a_"):
            match = re.fullmatch(r"mddash_a_(\d+)", format_id)
            rep_index = int(match.group(1)) if match else 0
            reps = manifest.get("audioFormats") or []
            if rep_index >= len(reps):
                raise RuntimeError("The selected DASH audio representation is no longer available.")
            selected = reps[rep_index]
            candidates = [stream for stream in streams if stream.get("codec_type") == "audio"]
            if not candidates:
                raise RuntimeError("FFmpeg did not expose an audio stream from this DASH manifest.")
            stream = min(candidates, key=lambda item: abs((float(item.get("bit_rate") or 0) / 1000) - float(selected.get("tbr") or 0))) if selected.get("tbr") else candidates[0]
            output_kind = "audio"
        else:
            match = re.fullmatch(r"mddash_v_(\d+)", format_id)
            rep_index = int(match.group(1)) if match else 0
            reps = manifest.get("videoFormats") or []
            if rep_index >= len(reps):
                raise RuntimeError("The selected DASH video representation is no longer available.")
            selected = reps[rep_index]
            candidates = [stream for stream in streams if stream.get("codec_type") == "video"]
            if not candidates:
                raise RuntimeError("FFmpeg did not expose a video stream from this DASH manifest.")
            def representation_distance(item):
                height_distance = abs(int(item.get("height") or 0) - int(selected.get("height") or 0)) if selected.get("height") else 0
                width_distance = abs(int(item.get("width") or 0) - int(selected.get("width") or 0)) if selected.get("width") else 0
                return height_distance * 10000 + width_distance
            stream = min(candidates, key=representation_distance)
            if selected.get("height") and (not stream.get("height") or int(stream["height"]) != int(selected["height"])):
                raise RuntimeError("FFmpeg could not map the selected DASH resolution exactly. Try another quality or use the site's supported extractor.")
            output_kind = "video"
        output_dir = output_directory(request)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = re.sub(r"[^A-Za-z0-9]", "", str(request.get("jobId") or ""))[:8] or str(int(time.time() * 1000))
        extension = "mp4" if output_kind == "video" else "mp3"
        output_path = unique_output_path(output_dir, request.get("title") or "MediaDock stream", stamp, suffix, extension)
        command = [shutil.which("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error"]
        if header_text:
            command.extend(["-headers", header_text])
        if cookies:
            command.extend(["-cookies", cookies])
        command.extend(["-i", url])
        if output_kind == "video":
            audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)
            command.extend(["-map", f"0:{stream['index']}"])
            if audio_stream:
                command.extend(["-map", f"0:{audio_stream['index']}"])
            command.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(output_path)])
        else:
            command.extend(["-map", f"0:{stream['index']}", "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(output_path)])
        run_ffmpeg_checked(command, cancel_event, "Downloading DASH representation and preparing output", request)
        verify_media_output(output_path, output_kind)
        return {"filename": output_path.name, "outputPath": str(output_path.resolve()), "outputDirectory": str(output_dir), "size": output_path.stat().st_size, "kind": output_kind}

    raise RuntimeError("This stream needs a supported extractor. MediaDock will not bypass DRM or website access controls.")


def run_ffmpeg_checked(command, cancel_event, stage, request):
    ensure_ffmpeg()
    send_message({
        "type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"),
        "progress": 88, "stage": stage
    })
    with tempfile.TemporaryFile() as error_log:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=error_log)
        while process.poll() is None:
            if cancel_event.is_set():
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                raise DownloadCancelled("Download cancelled by user.")
            time.sleep(0.2)
        if process.returncode != 0:
            error_log.seek(0)
            detail = error_log.read(12000).decode("utf-8", errors="replace")
            raise RuntimeError("FFmpeg could not convert the detected media resource: " + safe_error(detail or f"exit code {process.returncode}"))


def run_direct_media(request, cancel_event):
    """Fetch a directly observed video/audio URL and normalize it to verified MP4/MP3."""
    url = validate_url(request.get("url"))
    kind = str(request.get("kind") or "video")
    if kind not in ("video", "audio"):
        raise ValueError("Direct media capture only accepts video or audio resources.")
    ensure_ffmpeg()
    output_dir = output_directory(request)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_suffix = re.sub(r"[^A-Za-z0-9]", "", str(request.get("jobId") or ""))[:8] or str(int(time.time() * 1000))
    expected_extension = "mp4" if kind == "video" else "mp3"
    output_path = unique_output_path(output_dir, request.get("title") or request.get("filename") or "MediaDock media", stamp, job_suffix, expected_extension)

    headers = {
        "User-Agent": str(request.get("userAgent") or "Mozilla/5.0")[:512],
        "Accept": "*/*",
        "Accept-Encoding": "identity"
    }
    referer = str(request.get("referer") or "")
    parsed_referer = urlsplit(referer)
    if parsed_referer.scheme in ("http", "https") and parsed_referer.hostname:
        headers["Referer"] = referer
        headers["Origin"] = f"{parsed_referer.scheme}://{parsed_referer.netloc}"

    opener, request_object = direct_request_opener(request, headers)
    send_message({
        "type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"),
        "progress": 3, "stage": "Connecting to media source"
    })

    with tempfile.TemporaryDirectory(prefix="mediadock-direct-", dir=str(output_dir)) as temporary_directory:
        source_suffix = str(request.get("sourceExt") or "").lower().lstrip(".")
        if not re.fullmatch(r"[a-z0-9]{1,10}", source_suffix):
            source_suffix = Path(urlsplit(url).path).suffix.lower().lstrip(".")
        if not re.fullmatch(r"[a-z0-9]{1,10}", source_suffix or ""):
            source_suffix = "media"
        source_path = Path(temporary_directory) / f"source.{source_suffix}"
        try:
            response = opener.open(request_object, timeout=60)
        except Exception as error:
            raise RuntimeError("Media source request failed: " + safe_error(error))
        with response:
            status = int(getattr(response, "status", response.getcode()) or 0)
            if status < 200 or status >= 300:
                raise RuntimeError(f"Media source returned HTTP {status}.")
            content_type = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type in ("text/html", "application/xhtml+xml", "application/json"):
                raise RuntimeError(f"The media URL returned {content_type}, not a media stream. The site may require a session or a different player source.")
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            last_update = 0.0
            with source_path.open("wb") as output:
                while True:
                    if cancel_event.is_set():
                        raise DownloadCancelled("Download cancelled by user.")
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    downloaded += len(chunk)
                    now = time.monotonic()
                    if now - last_update >= 0.35:
                        progress = 5 + (min(downloaded / total, 1.0) * 78 if total else min(downloaded / (64 * 1024 * 1024), 1.0) * 60)
                        send_message({
                            "type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"),
                            "progress": round(min(progress, 84), 2), "downloadedBytes": downloaded,
                            "totalBytes": total, "stage": "Receiving media"
                        })
                        last_update = now
            if downloaded <= 0:
                raise RuntimeError("The media server returned an empty response.")
            with source_path.open("rb") as source_file:
                signature = source_file.read(512).lstrip().lower()
            if signature.startswith((b"<!doctype html", b"<html", b"{\"error", b"{\"message")):
                raise RuntimeError("The media server returned an HTML/JSON page instead of the media file.")

        if cancel_event.is_set():
            raise DownloadCancelled("Download cancelled by user.")

        ffmpeg = shutil.which("ffmpeg")
        if kind == "video":
            command = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path),
                "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(output_path)
            ]
        else:
            command = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path),
                "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(output_path)
            ]
        try:
            run_ffmpeg_checked(command, cancel_event, "Converting and verifying output", request)
            verify_media_output(output_path, kind)
        except Exception:
            try:
                if output_path.exists():
                    output_path.unlink()
            except Exception:
                pass
            raise

    send_message({
        "type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"),
        "progress": 100, "stage": "Output verified"
    })
    return {
        "filename": output_path.name,
        "outputPath": str(output_path.resolve()),
        "outputDirectory": str(output_dir),
        "size": output_path.stat().st_size,
        "kind": kind
    }


def run_direct_subtitle(request, cancel_event):
    url = validate_url(request.get("url"))
    if cancel_event.is_set():
        raise DownloadCancelled("Download cancelled by user.")
    send_message({"type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"), "progress": 5, "stage": "Fetching subtitle"})
    headers = {"User-Agent": str(request.get("userAgent") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/132.0.0.0 Safari/537.36")[:512]}
    referer = str(request.get("referer") or "")
    parsed_referer = urlsplit(referer)
    if parsed_referer.scheme in ("http", "https") and parsed_referer.hostname:
        headers["Referer"] = referer
        headers["Origin"] = f"{parsed_referer.scheme}://{parsed_referer.netloc}"
    request_object = urllib.request.Request(url, headers=headers)
    if request.get("useCookies"):
        if YoutubeDL is None:
            raise RuntimeError("Browser-cookie access requires the installed yt-dlp helper.")
        try:
            with YoutubeDL(base_options(request)) as cookie_loader:
                cookiejar = getattr(cookie_loader, "cookiejar", None)
                if cookiejar:
                    cookiejar.add_cookie_header(request_object)
        except Exception as error:
            raise RuntimeError("Could not read the selected browser cookies for this subtitle request: " + safe_error(error))
    response = urllib.request.urlopen(request_object, timeout=60)
    with response:
        raw = response.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise RuntimeError("Subtitle response exceeded the 32 MB safety limit.")
    if cancel_event.is_set():
        raise DownloadCancelled("Download cancelled by user.")
    ext = Path(urlsplit(url).path).suffix.lower().lstrip(".")
    mime = str(request.get("mime") or "").split(";", 1)[0].strip().lower()
    if ext not in ("srt", "vtt", "ttml", "dfxp", "ass", "ssa"):
        if mime == "text/vtt":
            ext = "vtt"
        elif mime in ("application/ttml+xml", "application/dfxp+xml"):
            ext = "ttml"
        elif mime in ("application/x-subrip", "text/srt"):
            ext = "srt"
        else:
            ext = "vtt" if b"WEBVTT" in raw[:100] else "srt"
    output_dir = output_directory(request)
    title = re.sub(r"[\\/:*?%\"<>|\x00-\x1f]+", "_", str(request.get("title") or "MediaDock subtitle")).strip(" .")[:120] or "MediaDock subtitle"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_suffix = re.sub(r"[^A-Za-z0-9]", "", str(request.get("jobId") or ""))[:8] or str(int(time.time() * 1000))
    output_path = output_dir / f"{title} [{stamp}] [{job_suffix}].srt"
    if output_path.exists():
        suffix = 2
        while True:
            candidate = output_dir / f"{title} [{stamp}] [{job_suffix}] ({suffix}).srt"
            if not candidate.exists():
                output_path = candidate
                break
            suffix += 1
    if ext == "srt":
        output_text = raw.decode("utf-8-sig", errors="replace")
    elif ext == "vtt":
        output_text = convert_vtt_text(raw.decode("utf-8-sig", errors="replace"))
    else:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("Converting this subtitle format to SRT requires FFmpeg. Install the MediaDock helper again with FFmpeg enabled.")
        with tempfile.TemporaryDirectory(prefix="mediadock-sub-" ) as temp_dir:
            input_path = Path(temp_dir) / f"source.{ext}"
            temp_output = Path(temp_dir) / "converted.srt"
            input_path.write_bytes(raw)
            result = subprocess.run([ffmpeg, "-y", "-i", str(input_path), "-f", "srt", str(temp_output)], capture_output=True, text=True, timeout=120)
            if result.returncode != 0 or not temp_output.exists():
                raise RuntimeError("FFmpeg could not convert this subtitle source to SRT: " + safe_error(result.stderr or result.stdout))
            output_text = temp_output.read_text(encoding="utf-8-sig", errors="replace")
    if cancel_event.is_set():
        raise DownloadCancelled("Download cancelled by user.")
    output_path.write_text(output_text, encoding="utf-8-sig")
    verify_media_output(output_path, "subtitle")
    send_message({"type": "JOB_PROGRESS", "tabId": request.get("tabId"), "jobId": request.get("jobId"), "progress": 100, "stage": "SRT saved and verified"})
    return {
        "filename": output_path.name,
        "outputPath": str(output_path.resolve()),
        "outputDirectory": str(output_dir),
        "size": output_path.stat().st_size,
        "kind": "subtitle"
    }


def download_worker(request, cancel_event):
    job_id = str(request.get("jobId") or "")
    tab_id = request.get("tabId", -1)
    try:
        if request.get("command") == "download_direct" and request.get("kind") == "subtitle":
            result = run_direct_subtitle(request, cancel_event)
        elif request.get("command") == "download_direct" and request.get("kind") in ("video", "audio"):
            result = without_locked_cookies(run_direct_media, request, cancel_event)
        else:
            result = without_locked_cookies(run_download, request, cancel_event)
        if not isinstance(result, dict) or not result.get("outputPath"):
            raise RuntimeError("MediaDock could not verify the final saved file. The download is not marked complete.")
        send_message({"type": "JOB_DONE", "tabId": tab_id, "jobId": job_id, "itemId": request.get("itemId"), **result})
    except DownloadCancelled:
        send_message({"type": "JOB_CANCELLED", "tabId": tab_id, "jobId": job_id, "itemId": request.get("itemId")})
    except Exception as error:
        send_message({"type": "JOB_ERROR", "tabId": tab_id, "jobId": job_id, "itemId": request.get("itemId"), "error": safe_error(error)})
    finally:
        with JOBS_LOCK:
            JOBS.pop(job_id, None)


def without_locked_cookies(operation, request, *args):
    try:
        return operation(request, *args)
    except Exception as error:
        if not request.get("useCookies") or "cookie" not in str(error).lower():
            raise
        return operation({**request, "useCookies": False}, *args)


def dispatch(request):
    command = request.get("command")
    request_id = request.get("requestId")
    tab_id = request.get("tabId", -1)
    if command == "choose_output_dir":
        try:
            selected = choose_output_directory(request.get("currentPath") or "")
            send_message({"type": "OUTPUT_DIR_RESULT", "requestId": request_id, "tabId": tab_id, "ok": True, "selectedPath": selected, "cancelled": not bool(selected)})
        except Exception as error:
            send_message({"type": "OUTPUT_DIR_RESULT", "requestId": request_id, "tabId": tab_id, "ok": False, "error": safe_error(error)})
        return
    if command in ("open_output", "open_output_folder"):
        try:
            opened = open_path(request.get("path") or "")
            send_message({"type": "OPEN_OUTPUT_RESULT", "requestId": request_id, "tabId": tab_id, "ok": True, "path": opened})
        except Exception as error:
            send_message({"type": "OPEN_OUTPUT_RESULT", "requestId": request_id, "tabId": tab_id, "ok": False, "error": safe_error(error)})
        return
    if command == "ping":
        send_message({"type": "PING_RESULT", "requestId": request_id, "tabId": tab_id, "ok": YoutubeDL is not None, "ytDlpError": YTDLP_IMPORT_ERROR, "deno": deno_is_ready(), "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe"))})
        return
    if command == "list_formats":
        try:
            formats = without_locked_cookies(list_formats, request)
            send_message({"type": "FORMATS_RESULT", "requestId": request_id, "tabId": tab_id, "url": validate_url(request.get("url")), "formats": formats})
        except Exception as error:
            send_message({"type": "FORMATS_ERROR", "requestId": request_id, "tabId": tab_id, "error": safe_error(error)})
        return
    if command in ("download", "download_direct"):
        job_id = str(request.get("jobId") or "")
        if not job_id:
            send_message({"type": "JOB_ERROR", "requestId": request_id, "tabId": tab_id, "jobId": job_id, "error": "A download job ID is required."})
            return
        with JOBS_LOCK:
            if job_id in JOBS:
                send_message({"type": "JOB_ERROR", "requestId": request_id, "tabId": tab_id, "jobId": job_id, "error": "This download job is already running."})
                return
            cancel_event = threading.Event()
            worker = threading.Thread(target=download_worker, args=(request, cancel_event), daemon=True)
            JOBS[job_id] = {"cancel": cancel_event, "thread": worker}
            send_message({"type": "JOB_ACCEPTED", "requestId": request_id, "tabId": tab_id, "jobId": job_id})
            worker.start()
        return
    if command == "cancel":
        job_id = str(request.get("jobId") or "")
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if job:
                job["cancel"].set()
                send_message({"type": "CANCEL_RESULT", "requestId": request_id, "tabId": tab_id, "jobId": job_id, "ok": True})
            else:
                send_message({"type": "CANCEL_RESULT", "requestId": request_id, "tabId": tab_id, "jobId": job_id, "ok": False, "error": "The job is not active."})
        return
    send_message({"type": "HOST_ERROR", "requestId": request_id, "tabId": tab_id, "error": "Unknown native helper command."})


def main():
    while True:
        request = read_message()
        if request is None:
            return
        try:
            dispatch(request)
        except Exception as error:
            send_message({"type": "HOST_ERROR", "requestId": request.get("requestId"), "tabId": request.get("tabId", -1), "error": safe_error(error)})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.stderr.write(traceback.format_exc())
        sys.exit(1)
