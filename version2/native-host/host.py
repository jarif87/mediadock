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
from urllib.parse import urlsplit, urlunsplit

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


def list_formats(request):
    url = validate_url(request.get("url"))
    require_youtube_runtime(url)
    if YoutubeDL is None:
        raise RuntimeError("yt-dlp is not installed in the native helper. Re-run the helper installer.")
    options = base_options(request)
    options.update({"skip_download": True, "extract_flat": False, "ignoreerrors": False})
    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)
    if not isinstance(info, dict):
        raise RuntimeError("The extractor returned no media metadata.")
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
    duration = info.get("duration")
    duration_label = "Duration unknown"
    if isinstance(duration, (int, float)) and duration >= 0:
        seconds = int(duration)
        duration_label = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
    return {
        "title": str(info.get("title") or "Untitled media"),
        "extractor": str(info.get("extractor_key") or info.get("extractor") or "Media extractor"),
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
    require_youtube_runtime(url)
    if YoutubeDL is None:
        raise RuntimeError("yt-dlp is not installed in the native helper. Re-run the helper installer.")
    kind = str(request.get("kind") or "video")
    if kind not in ("video", "audio", "subtitle"):
        raise ValueError("MediaDock only downloads video, audio and subtitles.")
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
            info = probe.extract_info(url, download=False)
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
            info = probe.extract_info(url, download=False)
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
        ydl.download([url])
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
