(() => {
  const $ = selector => document.querySelector(selector);
  const state = { tabId: -1, tab: null, data: null, activeTab: "video", helperReady: false, helperChecked: false, helperInfo: null, helperWarning: "", outputDirectory: "", subtitleGroups: [], autoAnalysisStarted: false };
  let stateRefreshTimer = null;
  const message = payload => chrome.runtime.sendMessage(payload);

  // Stable, resolution-specific accents. Unknown resolutions and audio groups
  // use the ordered fallback palette so adjacent quality cards remain distinct.
  const VIDEO_QUALITY_ACCENTS = new Map([
    [4320, "#c084fc"], [2160, "#a78bfa"], [1440, "#60a5fa"],
    [1080, "#38bdf8"], [900, "#22d3ee"], [720, "#34d399"],
    [576, "#84cc16"], [540, "#a3e635"], [480, "#fbbf24"],
    [360, "#fb923c"], [240, "#fb7185"], [144, "#f472b6"]
  ]);
  const QUALITY_ACCENT_PALETTE = [
    "#38bdf8", "#34d399", "#fbbf24", "#fb923c", "#c084fc",
    "#f472b6", "#60a5fa", "#a3e635", "#fb7185", "#22d3ee"
  ];

  function qualityAccent(group, index, kind) {
    if (kind === "video" && VIDEO_QUALITY_ACCENTS.has(Number(group.height))) {
      return VIDEO_QUALITY_ACCENTS.get(Number(group.height));
    }
    return QUALITY_ACCENT_PALETTE[index % QUALITY_ACCENT_PALETTE.length];
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
  }

  function humanSize(bytes) {
    const size = Number(bytes) || 0;
    if (!size) return "Size unknown";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = size;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
    return `${value.toFixed(unit ? 1 : 0)} ${units[unit]}`;
  }

  function codecName(value) {
    const codec = String(value || "").toLowerCase();
    if (!codec || codec === "none") return "";
    if (codec.startsWith("avc") || codec.includes("h264")) return "H.264";
    if (codec.startsWith("hev") || codec.startsWith("hvc") || codec.includes("hevc")) return "HEVC";
    if (codec.startsWith("vp9")) return "VP9";
    if (codec.startsWith("vp8")) return "VP8";
    if (codec.startsWith("av01") || codec.includes("av1")) return "AV1";
    if (codec.startsWith("mp4a") || codec.includes("aac")) return "AAC";
    if (codec.includes("opus")) return "Opus";
    if (codec.includes("vorbis")) return "Vorbis";
    return codec.split(".")[0].toUpperCase();
  }

  function protocolName(value) {
    const protocol = String(value || "").toLowerCase();
    if (protocol.includes("m3u8")) return "HLS";
    if (protocol.includes("dash")) return "DASH";
    if (protocol === "http" || protocol === "https") return "Direct";
    return "";
  }

  function formatVariantLabel(format, kind) {
    const parts = [];
    if (format.ext) parts.push(String(format.ext).toUpperCase());
    const codec = codecName(kind === "audio" ? format.acodec : format.vcodec);
    if (codec) parts.push(codec);
    if (kind === "video") parts.push(format.acodec && format.acodec !== "none" ? "Audio included" : "Video only");
    if (format.fps) parts.push(`${format.fps} fps`);
    if (format.tbr) parts.push(`${Math.round(Number(format.tbr))} kbps`);
    if (format.filesize) parts.push(humanSize(format.filesize));
    const protocol = protocolName(format.protocol);
    if (protocol) parts.push(protocol);
    return parts.join(" · ") || `Format ${format.format_id || "available"}`;
  }

  function formatSummary(format, kind) {
    const parts = [];
    if (format.ext) parts.push(String(format.ext).toUpperCase());
    const codec = codecName(kind === "audio" ? format.acodec : format.vcodec);
    if (codec) parts.push(codec);
    if (kind === "video") parts.push(format.acodec && format.acodec !== "none" ? "Video + audio" : "Video only · audio will be added");
    if (format.fps) parts.push(`${format.fps} fps`);
    if (format.tbr) parts.push(`${Math.round(Number(format.tbr))} kbps`);
    if (format.filesize) parts.push(humanSize(format.filesize));
    return parts.join(" · ");
  }

  function formatSignature(format) {
    return [
      format.height || "",
      format.width || "",
      format.fps || "",
      format.ext || "",
      format.vcodec || "",
      format.acodec || "",
      Math.round(Number(format.tbr) || 0),
      Math.round((Number(format.filesize) || 0) / 524288),
      format.protocol || "",
      format.dynamic_range || "",
      format.audio_channels || ""
    ].join("|");
  }

  function formatRank(format) {
    const protocol = String(format.protocol || "").toLowerCase();
    const ext = String(format.ext || "").toLowerCase();
    const videoCodec = String(format.vcodec || "").toLowerCase();
    const audioIncluded = format.acodec && format.acodec !== "none" ? 1 : 0;
    return (Number(format.tbr) || 0) * 100
      + (ext === "mp4" ? 80 : 0)
      + (videoCodec.startsWith("avc") ? 35 : 0)
      + audioIncluded * 20
      + (protocol === "https" || protocol === "http" ? 15 : 0);
  }

  function uniqueFormats(formats) {
    const bySignature = new Map();
    for (const format of formats || []) {
      const signature = formatSignature(format);
      const existing = bySignature.get(signature);
      if (!existing || formatRank(format) > formatRank(existing)) bySignature.set(signature, format);
    }
    return [...bySignature.values()].sort((a, b) => formatRank(b) - formatRank(a));
  }

  function groupVideoFormats(formats) {
    const groups = new Map();
    for (const format of uniqueFormats(formats)) {
      const height = Number(format.height) || 0;
      const label = height ? `${height}p` : Number(format.width) ? `${format.width}px` : "Other video";
      if (!groups.has(label)) groups.set(label, { label, height, variants: [] });
      groups.get(label).variants.push(format);
    }
    return [...groups.values()].sort((a, b) => b.height - a.height || a.label.localeCompare(b.label));
  }

  function groupAudioFormats(formats) {
    const groups = new Map();
    for (const format of uniqueFormats(formats)) {
      const bitrate = Number(format.tbr) || 0;
      const rounded = bitrate ? Math.round(bitrate / 8) * 8 : 0;
      const label = rounded ? `${rounded} kbps` : `${String(format.ext || "Audio").toUpperCase()} audio`;
      if (!groups.has(label)) groups.set(label, { label, bitrate: rounded, variants: [] });
      groups.get(label).variants.push(format);
    }
    return [...groups.values()].sort((a, b) => b.bitrate - a.bitrate || a.label.localeCompare(b.label));
  }

  function groupSubtitleTracks(tracks) {
    const groups = new Map();
    for (const track of tracks || []) {
      const code = String(track.code || "");
      if (!groups.has(code)) groups.set(code, { code, label: track.label || code, variants: [] });
      const group = groups.get(code);
      if (!group.variants.some(item => Boolean(item.automatic) === Boolean(track.automatic))) group.variants.push(track);
    }
    return [...groups.values()].sort((a, b) => a.label.localeCompare(b.label));
  }

  function setMessage(text, isError = false) {
    const element = $("#analysisMessage");
    element.textContent = text || "";
    element.classList.toggle("error", isError);
  }

  function friendlyExtractionError(value, directCount = 0) {
    const message = String(value || "");
    const suffix = directCount
      ? ` ${directCount} direct media source${directCount === 1 ? " was" : "s were"} detected separately below.`
      : "";
    if (/web client only works when logged in|requires? (?:a )?logged.?in|login required/i.test(message)) {
      return "This Vimeo source requires a signed-in session. Open Settings → Browser cookie access, enable access to your own session, choose the detected browser profile where you are signed in, save, then refresh qualities. Cookie access remains local and opt-in." + suffix;
    }
    if (/HTTP Error 403|403 Forbidden|returned HTTP 403/i.test(message)) {
      return "The website refused the extractor request (HTTP 403). If you are authorized to view this page, try enabling your own browser cookies in Settings and retry. If the server still returns 403, MediaDock cannot access that source." + suffix;
    }
    if (/unsupported url/i.test(message)) {
      return "No dedicated extractor recognized this page. MediaDock also tried its generic extractor and the detected player manifests, but could not resolve a readable stream. If this is your own signed-in session, enable Browser cookie access in Settings and retry. DRM-protected or access-denied streams cannot be bypassed." + suffix;
    }
    if (/no usable formats|no media formats|no formats found/i.test(message)) {
      return "MediaDock detected the page, but the player did not expose a readable video, audio or subtitle format. Check Diagnostics for manifest, session and HTTP response details." + suffix;
    }
    return message + suffix;
  }

  function setTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll(".tab").forEach(button => button.classList.toggle("active", button.dataset.tab === tab));
    document.querySelectorAll(".panel").forEach(panel => panel.classList.toggle("active", panel.id === `${tab}Panel`));
  }

  function renderOutputLocation() {
    const path = state.outputDirectory || "";
    const label = path || "Downloads / MediaDock (default)";
    $("#outputDirectory").textContent = label;
    $("#outputDirectory").title = label;
  }

  function renderHelper() {
    const element = $("#helperStatus");
    const setupHint = $("#setupHint");
    if (!state.helperChecked && !state.helperReady) {
      element.textContent = "Ready to scan";
      element.className = "helper-status pending";
      element.title = "The local helper is checked when the first scan starts.";
      setupHint.classList.add("hidden");
      return;
    }
    if (!state.helperReady) {
      element.textContent = "Setup needed";
      element.className = "helper-status failed";
      setupHint.classList.remove("hidden");
      return;
    }
    setupHint.classList.add("hidden");
    const missing = [];
    if (state.helperInfo && (!state.helperInfo.ffmpeg || !state.helperInfo.ffprobe)) missing.push("FFmpeg missing");
    if (state.helperInfo && !state.helperInfo.deno) missing.push("Deno missing");
    element.textContent = missing.length ? "Needs update" : "Connected";
    element.className = `helper-status ${missing.length ? "pending" : "ready"}`;
    element.title = missing.length ? `Missing components: ${missing.join(", ")}. Run the MediaDock Windows installer again.` : "MediaDock helper is ready.";
    if (missing.length) state.helperWarning = `Missing ${missing.join(" and ")}; some conversions or YouTube extraction may fail.`;
  }

  function renderFormatRows(target, formats, kind) {
    const groups = kind === "video" ? groupVideoFormats(formats) : groupAudioFormats(formats);
    if (!groups.length) {
      target.innerHTML = `<div class="empty-state">${kind === "video" ? "No video qualities were returned. Refresh qualities to scan again." : "No audio qualities were returned for this page."}</div>`;
      return;
    }
    target.innerHTML = groups.map((group, index) => {
      const variants = group.variants;
      const primary = variants[0];
      const options = variants.map((format, variantIndex) => `<option value="${escapeHtml(format.format_id)}" ${variantIndex === 0 ? "selected" : ""}>${escapeHtml(formatVariantLabel(format, kind))}</option>`).join("");
      const hasAlternatives = variants.length > 1;
      const subtitle = kind === "video"
        ? `${primary.fps ? `${primary.fps} fps · ` : ""}${variants.length} format${variants.length === 1 ? "" : "s"}`
        : `${variants.length} source format${variants.length === 1 ? "" : "s"}`;
      const summary = formatSummary(primary, kind);
      const title = kind === "video" ? group.label : `${group.label} audio`;
      const buttonLabel = kind === "video" ? "Download MP4" : "Download MP3";
      const accent = qualityAccent(group, index, kind);
      return `<article class="quality-card" style="--quality-accent:${accent}" data-group-index="${index}" data-resolution="${escapeHtml(group.label)}">
        <div class="quality-head">
          <div><div class="quality-title">${escapeHtml(title)}</div><span class="quality-subtitle">${escapeHtml(subtitle)}</span></div>
          ${hasAlternatives ? `<span class="quality-count">${variants.length} options</span>` : `<span class="quality-count">Best match</span>`}
        </div>
        ${hasAlternatives ? `<label class="variant-control"><span>Choose format</span><select class="variant-select">${options}</select></label>` : `<div class="quality-summary single-summary">${escapeHtml(formatVariantLabel(primary, kind))}</div>`}
        <div class="quality-footer"><span class="quality-summary selected-summary">${escapeHtml(summary)}</span><button class="download-button format-download" data-kind="${kind}" data-format-id="${escapeHtml(primary.format_id)}">${buttonLabel}</button></div>
      </article>`;
    }).join("");

    target.querySelectorAll(".quality-card").forEach(card => {
      const select = card.querySelector(".variant-select");
      const summary = card.querySelector(".selected-summary");
      const button = card.querySelector(".format-download");
      if (select) {
        select.addEventListener("change", () => {
          const selected = formats.find(format => String(format.format_id) === select.value);
          if (!selected) return;
          summary.textContent = formatSummary(selected, kind);
          button.dataset.formatId = selected.format_id;
        });
      }
      button.addEventListener("click", () => startDownload(kind, button.dataset.formatId, "", false, button));
    });
  }

  function populateSubtitleLanguages() {
    const search = $("#subtitleSearch");
    const languageSelect = $("#subtitleLanguageSelect");
    const query = String(search?.value || "").trim().toLowerCase();
    const matches = state.subtitleGroups.filter(group => `${group.label} ${group.code}`.toLowerCase().includes(query));
    const previous = languageSelect.value;
    languageSelect.innerHTML = matches.map(group => `<option value="${escapeHtml(group.code)}">${escapeHtml(group.label)} (${escapeHtml(group.code)})</option>`).join("");
    if (matches.some(group => group.code === previous)) languageSelect.value = previous;
    else if (matches.length) languageSelect.selectedIndex = 0;
    populateSubtitleSources();
  }

  function populateSubtitleSources() {
    const languageSelect = $("#subtitleLanguageSelect");
    const sourceSelect = $("#subtitleSourceSelect");
    const button = $("#subtitleDownloadButton");
    const group = state.subtitleGroups.find(item => item.code === languageSelect.value);
    if (!group) {
      sourceSelect.innerHTML = "";
      sourceSelect.disabled = true;
      button.disabled = true;
      return;
    }
    sourceSelect.innerHTML = group.variants.map(track => `<option value="${track.automatic ? "true" : "false"}">${track.automatic ? "Auto-generated" : "Uploaded subtitle"}</option>`).join("");
    sourceSelect.disabled = group.variants.length < 2;
    button.disabled = false;
  }

  function renderSubtitles(tracks) {
    state.subtitleGroups = groupSubtitleTracks(tracks);
    if (!state.subtitleGroups.length) {
      $("#subtitleFormats").innerHTML = `<div class="empty-state">No subtitle tracks were returned for this page.</div>`;
      return;
    }
    $("#subtitleFormats").innerHTML = `<article class="quality-card subtitle-picker-card">
      <div class="quality-head"><div><div class="quality-title">Choose a subtitle</div><span class="quality-subtitle">${state.subtitleGroups.length} languages available</span></div><span class="quality-count">SRT output</span></div>
      <label class="variant-control"><span>Find language</span><input id="subtitleSearch" class="variant-input" type="search" placeholder="Search by language or code" autocomplete="off"></label>
      <label class="variant-control"><span>Language</span><select id="subtitleLanguageSelect" class="variant-select"></select></label>
      <label class="variant-control"><span>Subtitle source</span><select id="subtitleSourceSelect" class="variant-select"></select></label>
      <div class="quality-footer"><span class="quality-summary">Saved as .srt</span><button id="subtitleDownloadButton" class="download-button">Download SRT</button></div>
    </article>`;
    $("#subtitleSearch").addEventListener("input", populateSubtitleLanguages);
    $("#subtitleLanguageSelect").addEventListener("change", populateSubtitleSources);
    $("#subtitleDownloadButton").addEventListener("click", () => startDownload("subtitle", "", $("#subtitleLanguageSelect").value, $("#subtitleSourceSelect").value === "true", $("#subtitleDownloadButton")));
    populateSubtitleLanguages();
  }

  function renderFormats() {
    const formats = state.data?.formats;
    if (state.data?.protectedContent || formats?.protectedContent) {
      const blocked = `<div class="empty-state">Protected content, cannot download. MediaDock does not bypass DRM.</div>`;
      $("#videoFormats").innerHTML = blocked;
      $("#audioFormats").innerHTML = blocked;
      $("#subtitleFormats").innerHTML = blocked;
      ["videoCount", "audioCount", "subtitleCount"].forEach(id => document.getElementById(id).textContent = "0");
      $("#videoSummary").textContent = "Protected content";
      $("#audioSummary").textContent = "Protected content";
      $("#subtitleSummary").textContent = "Protected content";
      return;
    }

    const video = formats?.videoFormats || [];
    const audio = formats?.audioFormats || [];
    const subtitles = formats?.subtitleLanguages || [];
    const videoGroups = groupVideoFormats(video);
    const audioGroups = groupAudioFormats(audio);
    const subtitleGroups = groupSubtitleTracks(subtitles);

    const direct = state.data?.directItems || [];
    const directVideo = direct.filter(item => item.kind === "video").length;
    const directAudio = direct.filter(item => item.kind === "audio").length;
    const directSubtitles = direct.filter(item => item.kind === "subtitle").length;
    // Tab badges count selectable extractor formats only. Standalone files are
    // shown separately as fallbacks and must not masquerade as stream qualities.
    $("#videoCount").textContent = String(videoGroups.length);
    $("#audioCount").textContent = String(audioGroups.length);
    $("#subtitleCount").textContent = String(subtitleGroups.length);
    $("#videoSummary").textContent = video.length ? `${videoGroups.length} resolutions · ${video.length} source formats` : directVideo ? `No stream qualities. ${directVideo} standalone file fallback${directVideo === 1 ? "" : "s"} below.` : "No streaming qualities detected yet.";
    $("#audioSummary").textContent = audio.length ? `${audioGroups.length} audio quality levels · ${audio.length} source formats` : directAudio ? `No stream qualities. ${directAudio} standalone audio fallback${directAudio === 1 ? "" : "s"} below.` : "No streaming audio qualities detected yet.";
    $("#subtitleSummary").textContent = subtitles.length ? `${subtitleGroups.length} languages available` : directSubtitles ? `${directSubtitles} standalone subtitle file${directSubtitles === 1 ? "" : "s"} below.` : "No subtitle tracks detected yet.";

    if (!state.helperReady && state.helperChecked) {
      const helperCard = `<div class="helper-card"><strong>One-time setup needed</strong><p>Extract MediaDock and run <b>INSTALL-MEDIADOCK-WINDOWS.bat</b>. Restart your browser after setup.</p></div>`;
      $("#videoFormats").innerHTML = helperCard;
      $("#audioFormats").innerHTML = helperCard;
      $("#subtitleFormats").innerHTML = helperCard;
      return;
    }
    if (!state.helperReady && !state.helperChecked) {
      const connecting = `<div class="empty-state">MediaDock connects its local engine when a scan starts.</div>`;
      $("#videoFormats").innerHTML = connecting;
      $("#audioFormats").innerHTML = connecting;
      $("#subtitleFormats").innerHTML = connecting;
      return;
    }

    renderFormatRows($("#videoFormats"), video, "video");
    renderFormatRows($("#audioFormats"), audio, "audio");
    renderSubtitles(subtitles);
  }

  function renderManifestItems() {
    const items = state.data?.manifestItems || [];
    $("#streamSection").classList.toggle("hidden", items.length === 0);
    if (!items.length) {
      $("#manifestItems").innerHTML = "";
      return;
    }
    $("#manifestItems").innerHTML = items.map(item => `<article class="manifest-card"><div class="file-icon">${escapeHtml(item.ext.toUpperCase())}</div><div class="direct-info"><strong>${escapeHtml(item.ext.toUpperCase())} stream</strong><span>${escapeHtml(item.source)} · ${escapeHtml(item.status)}</span></div><button class="secondary-button inspect-manifest" data-item-id="${escapeHtml(item.id)}">Inspect qualities</button></article>`).join("");
    $("#manifestItems").querySelectorAll(".inspect-manifest").forEach(button => button.addEventListener("click", () => {
      const item = items.find(entry => entry.id === button.dataset.itemId);
      if (item) analyzePage(item.url, item.ext, item.referer);
    }));
  }

  function directCard(item) {
    const icon = String(item.ext || "MEDIA").toUpperCase().slice(0, 6);
    const meta = [item.ext ? item.ext.toUpperCase() : "Unknown format", item.size ? humanSize(item.size) : "Size unknown", item.source || "Detected"].join(" · ");
    const status = item.status === "done" ? "Saved" : item.status === "downloading" ? "Downloading" : item.status === "failed" ? "Failed" : "Detected";
    const action = item.kind === "video" ? "Download MP4" : item.kind === "audio" ? "Download MP3" : item.kind === "subtitle" ? "Download SRT" : "Download media";
    const preview = item.kind === "video" || item.kind === "audio" ? `<button class="secondary-button direct-preview" data-item-id="${escapeHtml(item.id)}">Preview</button>` : "";
    const saved = item.downloadedAs ? `<span>Saved as ${escapeHtml(item.downloadedAs)}</span>` : "";
    const error = item.error ? `<span class="job-error">${escapeHtml(item.error)}</span>` : "";
    return `<article class="direct-card"><div class="file-icon">${escapeHtml(icon)}</div><div class="direct-info"><strong>${escapeHtml(item.filename || "Download")}</strong><span>${escapeHtml(meta)} · ${escapeHtml(status)}</span>${error}${saved}</div>${preview}<button class="download-button direct-download" data-item-id="${escapeHtml(item.id)}" ${item.status === "downloading" ? "disabled" : ""}>${item.status === "done" ? "Download again" : item.status === "downloading" ? "Downloading…" : item.status === "failed" ? "Retry" : action}</button></article>`;
  }

  function renderDirectItems() {
    const items = (state.data?.directItems || []).filter(item => item.downloadable && ["video", "audio", "subtitle"].includes(item.kind));
    const protectedContent = Boolean(state.data?.protectedContent);
    const categories = [
      ["video", "#videoDirectSection", "#videoDirectItems"],
      ["audio", "#audioDirectSection", "#audioDirectItems"],
      ["subtitle", "#subtitleDirectSection", "#subtitleDirectItems"]
    ];
    for (const [kind, sectionSelector, listSelector] of categories) {
      const list = items.filter(item => item.kind === kind);
      const section = $(sectionSelector);
      const target = $(listSelector);
      section.classList.toggle("hidden", !list.length || protectedContent);
      target.innerHTML = protectedContent ? "" : list.map(directCard).join("");
    }
    document.querySelectorAll(".direct-download").forEach(button => button.addEventListener("click", () => downloadDirect(button.dataset.itemId, button)));
    document.querySelectorAll(".direct-preview").forEach(button => button.addEventListener("click", () => previewDirect(button.dataset.itemId)));
  }

  function mediaKindLabel(kind) {
    if (kind === "video") return "video";
    if (kind === "audio") return "audio";
    if (kind === "subtitle") return "subtitles";
    return "media";
  }

  function readyMessage(job) {
    if (job.kind === "video") return "Your video is ready to watch.";
    if (job.kind === "audio") return "Your audio is ready to play.";
    if (job.kind === "subtitle") return "Your subtitles are ready.";
    return "Your media file is saved and verified.";
  }

  function jobHeadline(job) {
    const kind = mediaKindLabel(job.kind);
    const stage = String(job.stage || "");
    if (job.status === "queued") return `Preparing ${kind}…`;
    if (job.status === "downloading" && /process|prepar|merge|convert|postprocess/i.test(stage)) return `Preparing ${kind}…`;
    if (job.status === "downloading") return `Downloading ${kind}…`;
    if (job.status === "done" && job.outputPath) return `${kind.charAt(0).toUpperCase()}${kind.slice(1)} ready`;
    if (job.status === "failed") return `${kind.charAt(0).toUpperCase()}${kind.slice(1)} download failed`;
    if (job.status === "cancelled") return `${kind.charAt(0).toUpperCase()}${kind.slice(1)} download cancelled`;
    return `${kind.charAt(0).toUpperCase()}${kind.slice(1)} download`;
  }

  function jobStageLabel(job) {
    const kind = mediaKindLabel(job.kind);
    const stage = String(job.stage || "");
    if (job.status === "queued") return "Waiting to start";
    if (job.status === "downloading" && /process|prepar|merge|convert|postprocess/i.test(stage)) return `Preparing ${kind}`;
    if (job.status === "downloading") return `Downloading ${kind}`;
    if (job.status === "done") return "Saved successfully";
    if (job.status === "failed") return "Could not complete";
    if (job.status === "cancelled") return "Cancelled";
    return stage;
  }

  function renderJobs() {
    const jobs = state.data?.jobs || [];
    if (!jobs.length) {
      $("#jobsList").innerHTML = `<div class="empty-state">No downloads started.</div>`;
      return;
    }
    $("#jobsList").innerHTML = jobs.map(job => {
      const progress = Math.max(0, Math.min(100, Number(job.progress) || 0));
      const canCancel = ["queued", "downloading"].includes(job.status);
      const eta = Number.isFinite(Number(job.eta)) && Number(job.eta) > 0 ? `ETA ${Math.ceil(Number(job.eta))}s` : "";
      const verified = job.status === "done" && Boolean(job.outputPath);
      const statusLabel = verified ? "READY" : job.status === "queued" ? "QUEUED" : job.status === "downloading" ? (/process|prepar|merge|convert|postprocess/i.test(String(job.stage || "")) ? "PREPARING" : "DOWNLOADING") : job.status === "failed" ? "FAILED" : job.status === "cancelled" ? "CANCELLED" : "WAITING";
      const result = verified ? `<div class="job-result">${readyMessage(job)}</div>` : "";
      const outputInfo = job.filename ? `<div class="job-file">${escapeHtml(job.filename)}${job.size ? ` · ${humanSize(job.size)}` : ""}</div>` : "";
      const outputActions = verified ? `<div class="job-actions"><button class="secondary-button open-output" data-job-id="${escapeHtml(job.jobId)}">Open file</button><button class="secondary-button open-output-folder" data-job-id="${escapeHtml(job.jobId)}">Show folder</button></div>` : "";
      const speed = job.speed ? `${humanSize(job.speed)}/s` : "";
      const metrics = [speed, eta].filter(Boolean).join(" · ");
      return `<article class="job-card"><div class="job-top"><strong>${escapeHtml(jobHeadline(job))}</strong><span class="job-status ${escapeHtml(job.status)}">${escapeHtml(statusLabel)}</span></div><div class="progress-track"><div class="progress-fill" style="width:${progress}%"></div></div><div class="job-meta"><span>${progress.toFixed(1)}% · ${escapeHtml(jobStageLabel(job))}</span><span>${escapeHtml(metrics)}</span></div>${result}${outputInfo}${job.error ? `<div class="job-error">${escapeHtml(job.error)}</div>` : ""}${outputActions}${canCancel ? `<button class="cancel-button" data-job-id="${escapeHtml(job.jobId)}">Cancel download</button>` : ""}</article>`;
    }).join("");
    $("#jobsList").querySelectorAll(".cancel-button").forEach(button => button.addEventListener("click", () => cancelJob(button.dataset.jobId, button)));
    $("#jobsList").querySelectorAll(".open-output").forEach(button => button.addEventListener("click", () => openJobOutput(button.dataset.jobId, "file", button)));
    $("#jobsList").querySelectorAll(".open-output-folder").forEach(button => button.addEventListener("click", () => openJobOutput(button.dataset.jobId, "folder", button)));
  }

  function render() {
    const data = state.data;
    if (!data) return;
    $("#pageTitle").textContent = data.pageTitle || state.tab?.title || "Current page";
    $("#pageUrl").textContent = data.pageUrl || state.tab?.url || "";
    if (data.protectedContent) setMessage("Protected content, cannot download.", true);
    else if (data.analysisStatus === "failed") setMessage(data.analysisError || "Analysis failed.", true);
    else if (data.analysisStatus === "fetching") setMessage("Finding available qualities…");
    else if (data.analysisStatus === "ready") setMessage("Scan complete. Choose a quality to download.");
    else setMessage(state.helperWarning);
    renderOutputLocation();
    renderHelper();
    renderFormats();
    renderManifestItems();
    renderDirectItems();
    renderJobs();
  }

  async function getActiveTab() {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    return tabs[0] || null;
  }

  async function loadOutputLocation() {
    const values = await chrome.storage.local.get({ outputDirectory: "" });
    state.outputDirectory = values.outputDirectory || "";
    renderOutputLocation();
  }

  async function loadState() {
    if (!state.tab || !Number.isInteger(state.tab.id)) state.tab = await getActiveTab();
    if (!state.tab || !Number.isInteger(state.tab.id)) {
      setMessage("No active tab is available.", true);
      return;
    }
    state.tabId = state.tab.id;
    $("#pageTitle").textContent = state.tab.title || "Current page";
    $("#pageUrl").textContent = state.tab.url || "";
    const response = await message({ type: "MEDIADOCK_GET_STATE", tabId: state.tabId });
    if (!response?.ok) throw new Error(response?.error || "Could not read current tab state.");
    state.data = response.state;
    if (!state.data.pageUrl) state.data.pageUrl = state.tab.url;
    if (!state.data.pageTitle || state.data.pageTitle === "Current page") state.data.pageTitle = state.tab.title;
    if (state.data.formats) {
      state.helperReady = true;
      state.helperChecked = true;
    }
    render();
  }

  function scheduleStateRefresh() {
    if (stateRefreshTimer) clearTimeout(stateRefreshTimer);
    stateRefreshTimer = setTimeout(() => {
      stateRefreshTimer = null;
      loadState().catch(() => {});
    }, 120);
  }

  async function pingHelper() {
    try {
      const result = await message({ type: "MEDIADOCK_HELPER_PING" });
      state.helperInfo = result?.result || null;
      state.helperReady = Boolean(result?.ok && result.result?.ok);
      if (state.helperReady) {
        const missing = [];
        if (!state.helperInfo.ffmpeg || !state.helperInfo.ffprobe) missing.push("FFmpeg/ffprobe");
        if (!state.helperInfo.deno) missing.push("Deno");
        state.helperWarning = missing.length ? `Missing ${missing.join(" and ")}; some conversions or YouTube extraction may fail.` : "";
      } else {
        state.helperWarning = "Run the one-time MediaDock installer to enable quality detection and conversion.";
      }
    } catch {
      state.helperReady = false;
      state.helperInfo = null;
      state.helperWarning = "Run the one-time MediaDock installer to enable quality detection and conversion.";
    }
    renderHelper();
  }

  async function analyzeTarget(mediaUrl, mediaExt = "", referer = "") {
    const response = await message({ type: "MEDIADOCK_ANALYZE", tabId: state.tabId, pageUrl: state.tab.url, mediaUrl, mediaExt, referer: referer || state.tab.url, title: state.tab.title, userAgent: navigator.userAgent });
    if (!response?.ok) {
      if (typeof response?.helperAvailable === "boolean") {
        state.helperChecked = true;
        state.helperReady = response.helperAvailable;
        renderHelper();
        renderFormats();
      }
      throw new Error(response?.error || "The extractor did not return formats.");
    }
    state.helperChecked = true;
    state.helperReady = true;
    const formats = response.result?.formats || null;
    if (state.data && formats) {
      state.data.formats = formats;
      state.data.analysisStatus = "ready";
      state.data.analysisError = "";
      state.data.analysisUrl = mediaUrl;
    }
    render();
    const available = (formats?.videoFormats?.length || 0) + (formats?.audioFormats?.length || 0) + (formats?.subtitleLanguages?.length || 0);
    if (!available && !formats?.protectedContent) throw new Error("No usable formats were returned for this source.");
    return response;
  }

  async function analyzePage(preferredMediaUrl = "", preferredMediaExt = "", preferredMediaReferer = "") {
    if (!state.tab?.url || !/^https?:/i.test(state.tab.url)) {
      setMessage("Open a normal HTTP or HTTPS website to inspect media.", true);
      return;
    }
    if (state.data?.protectedContent) {
      setMessage("Protected content, cannot download.", true);
      return;
    }
    const button = $("#analyzeButton");
    button.disabled = true;
    button.textContent = "Scanning…";
    setMessage("Checking the page and resolving available qualities…");
    // Prefer a manifest observed from the actual player before asking the generic
    // page extractor. This avoids stopping at a weak page-level result when the
    // player has already exposed its HLS/DASH source.
    const recentManifests = [...(state.data?.manifestItems || [])].slice(-3).reverse();
    const targets = preferredMediaUrl
      ? [{ url: preferredMediaUrl, ext: preferredMediaExt, referer: preferredMediaReferer }]
      : [...recentManifests.map(item => ({ url: item.url, ext: item.ext, referer: item.referer })), { url: state.tab.url, ext: "", referer: state.tab.url }];
    const errors = [];
    try {
      const seenTargets = new Set();
      for (const target of targets) {
        if (!target?.url || seenTargets.has(target.url)) continue;
        seenTargets.add(target.url);
        try {
          await analyzeTarget(target.url, target.ext, target.referer || state.tab.url);
          const mode = state.data?.formats?.manifestFallback
            ? `${String(state.data.formats.manifestFallback).toUpperCase()} manifest parser`
            : state.data?.formats?.forceGeneric ? "generic extractor" : "site extractor";
          setMessage(target.url === state.tab.url ? `Available qualities are grouped by resolution below (${mode}).` : `Player stream qualities are grouped by resolution below (${mode}).`);
          setTab("video");
          void pingHelper();
          return;
        } catch (error) {
          errors.push(`${new URL(target.url).hostname}: ${error.message}`);
          if (state.helperChecked && !state.helperReady) break;
        }
      }
      const details = errors.slice(0, 4).join(" | ") || "No supported media source was found.";
      const directCount = (state.data?.directItems || []).filter(item => item.kind === "video" || item.kind === "audio").length;
      await loadState().catch(() => {});
      setMessage(friendlyExtractionError(details, directCount), true);
      if (state.helperReady) void pingHelper();
    } finally {
      button.disabled = false;
      button.textContent = "Refresh qualities";
    }
  }

  async function startDownload(kind, formatId, subtitleLanguage = "", subtitleAutomatic = false, button = null) {
    if (state.data?.protectedContent) {
      setMessage("Protected content, cannot download.", true);
      return;
    }
    if (button) {
      button.disabled = true;
      button.classList.add("queued");
      button.textContent = "Queued…";
    }
    setMessage("Queued. Preparing your selected media output.");
    try {
      const response = await message({ type: "MEDIADOCK_DOWNLOAD_FORMAT", tabId: state.tabId, kind, formatId, subtitleLanguage, subtitleAutomatic, userAgent: navigator.userAgent });
      if (!response?.ok) throw new Error(response?.error || "Download could not be queued.");
      setMessage("Download queued. Progress is shown below.");
      await loadState();
    } catch (error) {
      setMessage(error.message, true);
      if (button) {
        button.disabled = false;
        button.classList.remove("queued");
        button.textContent = kind === "video" ? "Download MP4" : kind === "audio" ? "Download MP3" : "Download media";
      }
    }
  }

  function previewDirect(itemId) {
    const item = state.data?.directItems?.find(entry => entry.id === itemId);
    if (!item) return;
    const overlay = $("#previewOverlay");
    const video = $("#previewVideo");
    const audio = $("#previewAudio");
    $("#previewTitle").textContent = item.filename;
    $("#previewError").textContent = "";
    video.pause();
    audio.pause();
    video.removeAttribute("src");
    audio.removeAttribute("src");
    video.load();
    audio.load();
    if (item.kind === "audio") {
      video.classList.add("hidden");
      audio.classList.remove("hidden");
      audio.src = item.url;
      audio.load();
      audio.play().catch(error => { $("#previewError").textContent = `Preview could not start: ${error.message}`; });
    } else {
      audio.classList.add("hidden");
      video.classList.remove("hidden");
      video.src = item.url;
      video.load();
      video.play().catch(error => { $("#previewError").textContent = `Preview could not start: ${error.message}`; });
    }
    overlay.classList.remove("hidden");
  }

  function closePreview() {
    const video = $("#previewVideo");
    const audio = $("#previewAudio");
    video.pause();
    audio.pause();
    video.removeAttribute("src");
    audio.removeAttribute("src");
    video.load();
    audio.load();
    $("#previewOverlay").classList.add("hidden");
  }

  async function downloadDirect(itemId, button) {
    button.disabled = true;
    button.classList.add("queued");
    button.textContent = "Queued…";
    const selectedItem = state.data?.directItems?.find(entry => entry.id === itemId);
    setMessage(`Queued. Preparing your ${mediaKindLabel(selectedItem?.kind || "video")}.`);
    try {
      const response = await message({ type: "MEDIADOCK_DOWNLOAD_DIRECT", tabId: state.tabId, itemId, userAgent: navigator.userAgent });
      if (!response?.ok) throw new Error(response?.error || "Direct download failed.");
      setMessage("Download queued. Progress is shown below.");
      await loadState();
    } catch (error) {
      setMessage(error.message, true);
      button.disabled = false;
      button.classList.remove("queued");
      button.textContent = "Retry";
    }
  }

  async function openJobOutput(jobId, mode, button) {
    button.disabled = true;
    button.textContent = mode === "file" ? "Opening…" : "Opening…";
    try {
      const response = await message({ type: "MEDIADOCK_OPEN_OUTPUT", tabId: state.tabId, jobId, mode });
      if (!response?.ok) throw new Error(response?.error || "Could not open the saved output.");
    } catch (error) {
      setMessage(error.message, true);
    } finally {
      button.disabled = false;
      button.textContent = mode === "file" ? "Open file" : "Show folder";
    }
  }

  async function cancelJob(jobId, button) {
    button.disabled = true;
    button.textContent = "Cancelling…";
    const response = await message({ type: "MEDIADOCK_CANCEL_JOB", tabId: state.tabId, jobId });
    if (!response?.ok) setMessage(response.error || "Could not cancel the job.", true);
    await loadState();
  }

  function openSettingsAtLocation() {
    chrome.tabs.create({ url: chrome.runtime.getURL("options.html#download-location") });
  }

  document.querySelectorAll(".tab").forEach(button => button.addEventListener("click", () => setTab(button.dataset.tab)));
  $("#analyzeButton").addEventListener("click", () => analyzePage());
  $("#rescanButton").addEventListener("click", async () => {
    try {
      await message({ type: "MEDIADOCK_RESCAN", tabId: state.tabId });
      await new Promise(resolve => setTimeout(resolve, 500));
      await loadState();
      await analyzePage();
    } catch (error) { setMessage(error.message, true); }
  });
  $("#openPageButton").addEventListener("click", () => state.tab?.id && chrome.tabs.update(state.tab.id, { active: true }));
  $("#settingsButton").addEventListener("click", () => chrome.runtime.openOptionsPage());
  $("#changeFolderButton").addEventListener("click", openSettingsAtLocation);
  $("#diagnosticsButton").addEventListener("click", () => chrome.tabs.create({ url: chrome.runtime.getURL(`diagnostics.html?tabId=${state.tabId}`) }));
  $("#closePreview").addEventListener("click", closePreview);
  $("#previewOverlay").addEventListener("click", event => { if (event.target === $("#previewOverlay")) closePreview(); });
  chrome.runtime.onMessage.addListener(incoming => {
    if (incoming?.type === "MEDIADOCK_STATE_CHANGED" && incoming.tabId === state.tabId) scheduleStateRefresh();
  });

  async function initializePopup() {
    const outputTask = loadOutputLocation().catch(() => {});
    await loadState();
    if (state.data?.formats) {
      void pingHelper();
    } else if (state.data && state.data.analysisStatus !== "fetching" && !state.autoAnalysisStarted) {
      state.autoAnalysisStarted = true;
      void analyzePage();
    }
    await outputTask;
  }

  initializePopup().catch(error => setMessage(error.message, true));
})();
