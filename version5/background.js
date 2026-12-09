const HOST_NAME = "com.nikaorvion.mediadock";
const STATE_PREFIX = "md100_tab_";
const SUBTITLE_EXTENSIONS = new Set(["vtt", "srt", "ttml", "dfxp", "ass", "ssa"]);
const AUDIO_EXTENSIONS = new Set(["mp3", "m4a", "aac", "ogg", "opus", "wav", "flac"]);
const MANIFEST_EXTENSIONS = new Set(["m3u8", "mpd"]);
const FRAGMENT_EXTENSIONS = new Set(["ts", "m4s", "cmfv", "cmfa", "m4f"]);
const VIDEO_EXTENSIONS = new Set(["mp4", "webm", "mkv", "mov", "avi", "flv", "ogv"]);
const MEDIA_EXTENSIONS = new Set([...VIDEO_EXTENSIONS, ...AUDIO_EXTENSIONS, ...SUBTITLE_EXTENSIONS]);
const MIME_EXTENSIONS = new Map([
  ["video/mp4", "mp4"], ["video/webm", "webm"], ["video/quicktime", "mov"], ["video/x-matroska", "mkv"], ["video/x-flv", "flv"], ["video/x-msvideo", "avi"], ["video/ogg", "ogv"],
  ["audio/mpeg", "mp3"], ["audio/mp3", "mp3"], ["audio/mp4", "m4a"], ["audio/x-m4a", "m4a"], ["audio/aac", "aac"], ["audio/ogg", "ogg"], ["audio/opus", "opus"], ["audio/wav", "wav"], ["audio/x-wav", "wav"], ["audio/flac", "flac"], ["audio/webm", "webm"],
  ["text/vtt", "vtt"], ["application/x-subrip", "srt"], ["text/srt", "srt"], ["application/ttml+xml", "ttml"], ["application/dfxp+xml", "dfxp"]
]);
let nativePort = null;
let nativeConnectError = "";
const pending = new Map();
const downloadJobs = new Map();
const mediaRouteJobs = new Map();
const mediaRouteDownloadIds = new Set();
const observedSegmentHosts = new Set();

function makeId() {
  return crypto.randomUUID();
}

function tabKey(tabId) {
  return `${STATE_PREFIX}${tabId}`;
}

function safeHost(url) {
  try {
    return new URL(url).host;
  } catch {
    return "unknown host";
  }
}

function normalizeUrl(url) {
  try {
    const parsed = new URL(url);
    parsed.hash = "";
    return parsed.href;
  } catch {
    return String(url || "");
  }
}

function extensionOf(url) {
  try {
    const parsed = new URL(url);
    const pathExt = parsed.pathname.replace(/\/+$/, "").match(/\.([a-z0-9]{1,8})$/i)?.[1]?.toLowerCase() || "";
    if (pathExt) return pathExt;
    for (const key of ["format", "ext", "filetype", "type"]) {
      const value = String(parsed.searchParams.get(key) || "").trim().toLowerCase();
      if (MEDIA_EXTENSIONS.has(value) || MANIFEST_EXTENSIONS.has(value) || FRAGMENT_EXTENSIONS.has(value)) return value;
      if (/mpegurl/.test(value)) return "m3u8";
      if (/dash\+xml/.test(value)) return "mpd";
    }
    return "";
  } catch {
    return "";
  }
}

const EPHEMERAL_DIRECT_QUERY_PARAM = /^(?:token|access_token|auth|authorization|signature|sig|expires|expiry|policy|key-pair-id|hdnts|hdnea|session|sessionid|nonce|jwt|timestamp|ts|cachebuster|_cb|utm_.+|x-amz-.+|x-goog-.+|x-ms-.+|x-oss-.+)$/i;

function directItemIdentity(url) {
  try {
    const parsed = new URL(url);
    parsed.hash = "";
    const retained = [...parsed.searchParams.entries()]
      .filter(([key]) => !EPHEMERAL_DIRECT_QUERY_PARAM.test(key))
      .sort(([aKey, aValue], [bKey, bValue]) => aKey.localeCompare(bKey) || aValue.localeCompare(bValue));
    parsed.search = "";
    for (const [key, value] of retained) parsed.searchParams.append(key, value);
    return parsed.href;
  } catch {
    return normalizeUrl(url);
  }
}

function isGenericDirectFilename(value) {
  const name = String(value || "").split(/[\\/]/).pop().trim().toLowerCase();
  return !name || /^(?:download|media)(?:\.[a-z0-9]{1,10})?$/.test(name);
}

const directItemQueues = new Map();

function serializeDirectItem(tabId, operation) {
  const previous = directItemQueues.get(tabId) || Promise.resolve();
  const current = previous.catch(() => {}).then(operation);
  directItemQueues.set(tabId, current);
  return current.finally(() => {
    if (directItemQueues.get(tabId) === current) directItemQueues.delete(tabId);
  });
}

function kindForExtension(ext, contentType = "") {
  if (AUDIO_EXTENSIONS.has(ext) || /^audio\//i.test(contentType)) return "audio";
  if (SUBTITLE_EXTENSIONS.has(ext) || /subtitle|subrip|ttml|text\/vtt/i.test(contentType)) return "subtitle";
  if (VIDEO_EXTENSIONS.has(ext) || /^video\//i.test(contentType)) return "video";
  return "";
}

function extensionForMime(contentType = "") {
  return MIME_EXTENSIONS.get(String(contentType || "").split(";", 1)[0].trim().toLowerCase()) || "";
}

function responseFilename(contentDisposition = "") {
  const header = String(contentDisposition || "");
  const extended = header.match(/filename\*\s*=\s*(?:UTF-8''|)(?:"([^"]+)"|([^;]+))/i);
  const basic = header.match(/filename\s*=\s*(?:"([^"]+)"|([^;]+))/i);
  let value = String(extended?.[1] || extended?.[2] || basic?.[1] || basic?.[2] || "").trim().replace(/^["']|["']$/g, "");
  if (!value) return "";
  try { value = decodeURIComponent(value); } catch {}
  return cleanFilename(value.replace(/\\/g, "/").split("/").pop());
}

function extensionFromFilename(value = "") {
  return String(value || "").match(/\.([a-z0-9]{1,8})$/i)?.[1]?.toLowerCase() || "";
}

function cleanFilename(value) {
  return String(value || "MediaDock download")
    .replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_")
    .replace(/\s+/g, " ")
    .replace(/[. ]+$/g, "")
    .slice(0, 150) || "MediaDock download";
}


function detectBrowserProfile() {
  const ua = typeof navigator !== "undefined" ? String(navigator.userAgent || "") : "";
  if (/Edg\//i.test(ua)) return "edge";
  if (/OPR\//i.test(ua)) return "opera";
  if (/Vivaldi/i.test(ua)) return "vivaldi";
  return "chrome";
}

async function getDownloadPreferences() {
  const detectedBrowser = detectBrowserProfile();
  const prefs = await chrome.storage.local.get({
    routeMediaDownloads: true,
    useBrowserCookies: false,
    browserForCookies: detectedBrowser,
    browserForCookiesManuallySet: false,
    outputDirectory: ""
  });
  if (!prefs.browserForCookiesManuallySet) prefs.browserForCookies = detectedBrowser;
  return prefs;
}

function emptyState(tabId) {
  return {
    tabId,
    pageUrl: "",
    pageTitle: "Current page",
    analysisUrl: "",
    analysisReferer: "",
    directItems: [],
    manifestItems: [],
    formats: null,
    analysisStatus: "idle",
    analysisError: "",
    jobs: [],
    protectedContent: false,
    pageMediaDetected: false,
    mediaElements: 0,
    blobPlayers: 0,
    mseDetected: false,
    segmentHosts: [],
    timeline: [],
    updatedAt: Date.now()
  };
}

async function getState(tabId) {
  const key = tabKey(tabId);
  const result = await chrome.storage.session.get(key);
  return { ...emptyState(tabId), ...(result[key] || {}) };
}

async function saveState(tabId, state) {
  state.updatedAt = Date.now();
  await chrome.storage.session.set({ [tabKey(tabId)]: state });
  const ready = (state.directItems || []).filter(item => item.downloadable).length + (state.manifestItems || []).length + (state.formats?.videoFormats?.length || 0) + (state.formats?.audioFormats?.length || 0) + (state.formats?.subtitleLanguages?.length || 0);
  await chrome.action.setBadgeBackgroundColor({ tabId, color: "#46b8a7" }).catch(() => {});
  await chrome.action.setBadgeText({ tabId, text: ready ? String(Math.min(99, ready)) : "" }).catch(() => {});
  chrome.runtime.sendMessage({ type: "MEDIADOCK_STATE_CHANGED", tabId }).catch(() => {});
}

async function addTimeline(tabId, step, status, detail) {
  const state = await getState(tabId);
  state.timeline = [...(state.timeline || []), { id: makeId(), time: Date.now(), step, status, detail: String(detail || "").slice(0, 500) }].slice(-250);
  await saveState(tabId, state);
}

async function resetPageState(tabId, pageUrl, pageTitle = "Current page") {
  const state = await getState(tabId);
  const normalized = normalizeUrl(pageUrl);
  if (state.pageUrl && normalized && normalizeUrl(state.pageUrl) !== normalized) {
    state.pageUrl = pageUrl;
    state.pageTitle = pageTitle || "Current page";
    state.analysisUrl = "";
    state.analysisReferer = "";
    state.directItems = [];
    state.manifestItems = [];
    state.formats = null;
    state.analysisStatus = "idle";
    state.analysisError = "";
    state.protectedContent = false;
    state.pageMediaDetected = false;
    state.mediaElements = 0;
    state.blobPlayers = 0;
    state.mseDetected = false;
    state.segmentHosts = [];
    await saveState(tabId, state);
    await addTimeline(tabId, "navigation", "reset", "Page changed; previous media results were cleared.");
  }
  return state;
}

function ensureNativePort() {
  if (nativePort) return nativePort;
  try {
    nativeConnectError = "";
    const port = chrome.runtime.connectNative(HOST_NAME);
    nativePort = port;
    port.onMessage.addListener(handleNativeMessage);
    port.onDisconnect.addListener(() => {
      const error = chrome.runtime.lastError?.message || "Native helper disconnected.";
      nativeConnectError = error;
      nativePort = null;
      for (const [requestId, item] of pending) {
        item.reject(new Error(error));
        pending.delete(requestId);
      }
      for (const [jobId, job] of downloadJobs) {
        if (job.status !== "done" && job.status !== "failed" && job.status !== "cancelled") {
          updateJob(job.tabId, jobId, "failed", { error: `Native helper disconnected: ${error}` }).catch(() => {});
        }
      }
      for (const [jobId, route] of mediaRouteJobs) {
        resumeBrowserDownload(route.downloadId).catch(() => {});
        mediaRouteJobs.delete(jobId);
        mediaRouteDownloadIds.delete(route.downloadId);
      }
    });
    return port;
  } catch (error) {
    nativeConnectError = error.message || String(error);
    throw new Error(`MediaDock helper is not installed. Run INSTALL-MEDIADOCK-WINDOWS.bat once, then restart your browser. Details: ${nativeConnectError}`);
  }
}

function sendNative(message, timeoutMs = 30000) {
  const port = ensureNativePort();
  const requestId = message.requestId || makeId();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(requestId);
      reject(new Error("MediaDock helper timed out before responding."));
    }, timeoutMs);
    pending.set(requestId, {
      resolve: value => { clearTimeout(timer); resolve(value); },
      reject: error => { clearTimeout(timer); reject(error); }
    });
    try {
      port.postMessage({ ...message, requestId });
    } catch (error) {
      clearTimeout(timer);
      pending.delete(requestId);
      reject(error);
    }
  });
}


function mediaDownloadDetails(item) {
  const target = /^https?:\/\//i.test(String(item?.finalUrl || "")) ? item.finalUrl : item?.url;
  if (!/^https?:\/\//i.test(String(target || ""))) return null;
  const sourceName = String(item?.filename || "").replace(/\\/g, "/").split("/").pop() || "";
  const filenameExt = sourceName.match(/\.([a-z0-9]{1,10})$/i)?.[1]?.toLowerCase() || "";
  const urlExt = extensionOf(target);
  const mime = String(item?.mime || "").split(";", 1)[0].trim().toLowerCase();
  const ext = MEDIA_EXTENSIONS.has(urlExt) ? urlExt
    : MEDIA_EXTENSIONS.has(filenameExt) ? filenameExt
      : extensionForMime(mime);
  const kind = kindForExtension(ext, mime);
  if (!MEDIA_EXTENSIONS.has(ext) || !kind) return null;
  return { url: target, ext, kind, mime, filename: cleanFilename(sourceName || `media.${ext}`) };
}

function mediaDownloadEligible(item, enabled) {
  if (!enabled || !item || item.state !== "in_progress") return false;
  if (!Number.isInteger(item.id) || !Number.isInteger(item.tabId) || item.tabId < 0) return false;
  if (item.byExtensionId) return false;
  if (item.danger && !["safe", "accepted", "allowlistedByPolicy"].includes(String(item.danger))) return false;
  return Boolean(mediaDownloadDetails(item));
}

async function resumeBrowserDownload(downloadId) {
  try {
    const [item] = await chrome.downloads.search({ id: downloadId });
    if (item?.state === "in_progress" && item.paused) await chrome.downloads.resume(downloadId);
  } catch {}
}

async function finishMediaRoute(jobId, outcome) {
  const route = mediaRouteJobs.get(jobId);
  if (!route) return;
  route.finalizing = true;
  mediaRouteJobs.delete(jobId);
  mediaRouteDownloadIds.delete(route.downloadId);
  if (outcome === "saved" || outcome === "cancelled") {
    try {
      const [item] = await chrome.downloads.search({ id: route.downloadId });
      if (item?.state === "in_progress") await chrome.downloads.cancel(route.downloadId);
      await chrome.downloads.erase({ id: route.downloadId });
    } catch {}
  } else {
    await resumeBrowserDownload(route.downloadId);
  }
}

async function routeMediaDownload(item) {
  if (!item || mediaRouteDownloadIds.has(item.id)) return;
  const prefs = await getDownloadPreferences();
  if (!mediaDownloadEligible(item, Boolean(prefs.routeMediaDownloads))) return;
  const media = mediaDownloadDetails(item);
  if (!media) return;
  mediaRouteDownloadIds.add(item.id);
  let paused = false;
  let jobId = "";
  try {
    await chrome.downloads.pause(item.id);
    const [pausedItem] = await chrome.downloads.search({ id: item.id });
    if (!pausedItem || pausedItem.state !== "in_progress" || !pausedItem.paused) return;
    paused = true;

    const ping = await sendNative({ command: "ping", tabId: item.tabId }, 10000);
    if (ping?.type !== "PING_RESULT" || !ping.ok) throw new Error("MediaDock's local media engine did not respond.");

    const tab = await chrome.tabs.get(item.tabId).catch(() => null);
    const state = await getState(item.tabId);
    jobId = makeId();
    mediaRouteJobs.set(jobId, { downloadId: item.id, tabId: item.tabId, finalizing: false });
    await updateJob(item.tabId, jobId, "queued", {
      kind: media.kind,
      progress: 0,
      stage: "Capturing browser media download",
      filename: media.filename,
      error: "",
      source: "Browser media download",
      browserDownloadId: item.id
    });
    await addTimeline(item.tabId, "browser-media-capture", "captured", `${media.filename} was handed to the MediaDock media engine.`);

    const accepted = await sendNative({
      command: "download_direct",
      jobId,
      requestId: makeId(),
      tabId: item.tabId,
      url: media.url,
      filename: media.filename,
      mime: media.mime,
      referer: pausedItem.referrer || tab?.url || state.pageUrl || "",
      userAgent: typeof navigator !== "undefined" ? navigator.userAgent : "",
      title: tab?.title || state.pageTitle || "MediaDock media",
      kind: media.kind,
      sourceExt: media.ext,
      useCookies: Boolean(prefs.useBrowserCookies),
      browser: prefs.browserForCookies,
      outputDirectory: prefs.outputDirectory || ""
    }, 30000);
    if (accepted?.type !== "JOB_ACCEPTED") throw new Error(accepted?.error || "MediaDock did not accept the media download.");
    if (!mediaRouteJobs.has(jobId)) return;
    const [stillPaused] = await chrome.downloads.search({ id: item.id });
    if (!stillPaused || stillPaused.state !== "in_progress" || !stillPaused.paused) {
      await sendNative({ command: "cancel", jobId, tabId: item.tabId }, 10000).catch(() => {});
      await finishMediaRoute(jobId, "cancelled");
    }
  } catch (error) {
    if (jobId) {
      mediaRouteJobs.delete(jobId);
      await updateJob(item.tabId, jobId, "failed", {
        kind: media.kind,
        stage: "Browser download resumed",
        filename: media.filename,
        error: `MediaDock could not capture this media request: ${error.message}. The original browser download was resumed.`
      }).catch(() => {});
      await addTimeline(item.tabId, "browser-media-capture", "fallback", "The media engine could not take over; the browser download was resumed.").catch(() => {});
    }
    if (paused) await resumeBrowserDownload(item.id);
    mediaRouteDownloadIds.delete(item.id);
  } finally {
    const stillRouted = [...mediaRouteJobs.values()].some(route => route.downloadId === item.id);
    if (!stillRouted) mediaRouteDownloadIds.delete(item.id);
  }
}

async function updateDirectItem(tabId, itemId, status, error = "", filename = "") {
  if (!itemId || tabId < 0) return;
  const state = await getState(tabId);
  const item = state.directItems.find(entry => entry.id === itemId);
  if (!item) return;
  item.status = status;
  item.error = error || "";
  if (filename) item.downloadedAs = filename;
  await saveState(tabId, state);
}

async function updateJob(tabId, jobId, status, fields = {}) {
  const state = await getState(tabId);
  const index = state.jobs.findIndex(job => job.jobId === jobId);
  const current = index >= 0 ? state.jobs[index] : { jobId, createdAt: Date.now(), progress: 0 };
  const next = { ...current, ...fields, status, updatedAt: Date.now() };
  if (index >= 0) state.jobs[index] = next;
  else state.jobs.unshift(next);
  state.jobs = state.jobs.slice(0, 30);
  downloadJobs.set(jobId, { tabId, status });
  await saveState(tabId, state);
}

async function handleNativeMessage(message) {
  const tabId = Number.isInteger(message.tabId) ? message.tabId : -1;
  if (message.type === "FORMATS_RESULT") {
    if (tabId >= 0) {
      const state = await getState(tabId);
      state.formats = message.formats || { videoFormats: [], audioFormats: [], subtitleLanguages: [] };
      state.analysisUrl = message.url || state.analysisUrl || state.pageUrl;
      state.protectedContent = Boolean(state.protectedContent || state.formats.protectedContent);
      state.analysisStatus = "ready";
      state.analysisError = "";
      await saveState(tabId, state);
      await addTimeline(tabId, "extractor", "done", `${state.formats.videoFormats.length} video formats, ${state.formats.audioFormats.length} audio formats, ${state.formats.subtitleLanguages.length} subtitle tracks.`);
    }
    pending.get(message.requestId)?.resolve(message);
    pending.delete(message.requestId);
    return;
  }
  if (message.type === "FORMATS_ERROR") {
    if (tabId >= 0) {
      const state = await getState(tabId);
      state.analysisStatus = "failed";
      state.analysisError = message.error || "Format extraction failed.";
      await saveState(tabId, state);
      await addTimeline(tabId, "extractor", "failed", state.analysisError);
    }
    pending.get(message.requestId)?.reject(new Error(message.error || "Format extraction failed."));
    pending.delete(message.requestId);
    return;
  }
  if (message.type === "JOB_ACCEPTED") {
    pending.get(message.requestId)?.resolve(message);
    pending.delete(message.requestId);
    return;
  }
  if (message.type === "JOB_PROGRESS") {
    await updateJob(tabId, message.jobId, "downloading", {
      progress: message.progress || 0,
      speed: message.speed || 0,
      eta: message.eta,
      downloadedBytes: message.downloadedBytes || 0,
      totalBytes: message.totalBytes || 0,
      stage: message.stage || "Downloading"
    });
    return;
  }
  if (message.type === "JOB_DONE") {
    const outputPath = typeof message.outputPath === "string" ? message.outputPath.trim() : "";
    if (!outputPath) {
      const error = "The helper reported completion without a verified file location. Close your browser, run the updated installer, then retry.";
      await updateJob(tabId, message.jobId, "failed", {
        progress: 100,
        filename: message.filename || "",
        outputPath: "",
        outputDirectory: message.outputDirectory || "",
        size: Number(message.size) || 0,
        kind: message.kind || "video",
        stage: "File location not verified",
        error
      });
      await updateDirectItem(tabId, message.itemId, "failed", error, message.filename || "");
      await addTimeline(tabId, "download", "failed", error);
      await finishMediaRoute(message.jobId, "fallback");
      return;
    }
    await updateJob(tabId, message.jobId, "done", {
      progress: 100,
      filename: message.filename || "",
      outputPath,
      outputDirectory: message.outputDirectory || "",
      size: Number(message.size) || 0,
      kind: message.kind || "video",
      stage: "Saved successfully",
      error: ""
    });
    await updateDirectItem(tabId, message.itemId, "done", "", message.filename || "");
    await addTimeline(tabId, "download", "done", message.filename || "Output file verified and saved.");
    await finishMediaRoute(message.jobId, "saved");
    return;
  }
  if (message.type === "JOB_CANCELLED") {
    await updateJob(tabId, message.jobId, "cancelled", { error: "" });
    await updateDirectItem(tabId, message.itemId, "detected", "");
    await addTimeline(tabId, "download", "cancelled", "Download cancelled by user.");
    await finishMediaRoute(message.jobId, "cancelled");
    return;
  }
  if (message.type === "JOB_ERROR") {
    const route = mediaRouteJobs.get(message.jobId);
    const error = message.error || "Unknown download error.";
    const visibleError = route ? `${error} The original browser media download was resumed.` : error;
    await updateJob(tabId, message.jobId, "failed", { error: visibleError, stage: route ? "Browser download resumed" : "Download failed" });
    await updateDirectItem(tabId, message.itemId, "failed", error);
    await addTimeline(tabId, "download", "failed", visibleError);
    if (route) await finishMediaRoute(message.jobId, "fallback");
    pending.get(message.requestId)?.reject(new Error(error));
    pending.delete(message.requestId);
    return;
  }
  if (message.type === "HOST_ERROR") {
    pending.get(message.requestId)?.reject(new Error(message.error || "Native helper error."));
    pending.delete(message.requestId);
    return;
  }
  if (message.requestId && pending.has(message.requestId)) {
    pending.get(message.requestId).resolve(message);
    pending.delete(message.requestId);
  }
}

function addDirectItem(tabId, item, source) {
  return serializeDirectItem(tabId, () => addDirectItemSerial(tabId, item, source));
}

async function addDirectItemSerial(tabId, item, source) {
  if (!item?.url || !/^https?:/i.test(item.url)) return;
  const identity = directItemIdentity(item.url);
  const filename = item.filename ? cleanFilename(item.filename) : "";
  const filenameExt = filename.match(/\.([a-z0-9]{1,10})$/i)?.[1]?.toLowerCase() || "";
  const mime = String(item.mime || "").split(";", 1)[0].trim().toLowerCase();
  const urlExt = extensionOf(item.url);
  const suppliedExt = String(item.ext || filenameExt || "").toLowerCase();
  const ext = MEDIA_EXTENSIONS.has(urlExt) ? urlExt
    : MEDIA_EXTENSIONS.has(suppliedExt) ? suppliedExt
      : extensionForMime(mime);
  const inferredKind = kindForExtension(ext, mime);
  const explicitKind = ["video", "audio", "subtitle"].includes(String(item.kind || "")) ? String(item.kind) : "";
  const kind = explicitKind || inferredKind;
  if (!MEDIA_EXTENSIONS.has(ext) || !kind || FRAGMENT_EXTENSIONS.has(ext)) return;

  const state = await getState(tabId);
  const existing = (state.directItems || []).find(entry => directItemIdentity(entry.url) === identity);
  if (existing) {
    if (!["downloading", "done"].includes(existing.status)) {
      // Refresh signed/expiring URLs when the player reissues the same media
      // resource. Identity is normalized for deduplication, but downloads use
      // the newest observed URL and its current token.
      if (normalizeUrl(existing.url) !== normalizeUrl(item.url)) existing.url = item.url;
      if (item.referer && existing.referer !== item.referer) existing.referer = item.referer;
      if (ext && ext !== "bin") existing.ext = ext;
      if (item.sourceExt && !existing.sourceExt) existing.sourceExt = String(item.sourceExt).slice(0, 12);
      if (mime && !existing.mime) existing.mime = mime;
      if (Number(item.size) > 0 && !(Number(existing.size) > 0)) existing.size = Number(item.size);
      if (filename && (isGenericDirectFilename(existing.filename) || !existing.filename)) existing.filename = filename;
      if (existing.kind !== kind) existing.kind = kind;
      if (item.source === "NETWORK" || !existing.source) existing.source = item.source || source || "DOM";
      if (existing.status === "ready") existing.status = "detected";
      if (isGenericDirectFilename(existing.filename) && state.pageTitle && state.pageTitle !== "Current page") {
        existing.filename = cleanFilename(`${state.pageTitle}.${ext}`);
      }
      await saveState(tabId, state);
    }
    return;
  }

  let displayFilename = filename;
  if (isGenericDirectFilename(displayFilename) && state.pageTitle && state.pageTitle !== "Current page") {
    displayFilename = cleanFilename(`${state.pageTitle}.${ext}`);
  }
  state.directItems.push({
    id: item.id || makeId(),
    url: item.url,
    referer: String(item.referer || "").slice(0, 2048),
    identity,
    ext,
    sourceExt: String(item.sourceExt || urlExt || extensionForMime(mime) || "").slice(0, 12),
    kind,
    mime,
    size: Number(item.size) || 0,
    filename: displayFilename || cleanFilename(`media.${ext}`),
    source: item.source || source || "DOM",
    downloadable: true,
    status: "detected"
  });
  state.directItems = state.directItems.slice(-120);
  await saveState(tabId, state);
}

function addManifestItem(tabId, url, source, forcedExt = "", referer = "") {
  return serializeDirectItem(tabId, () => addManifestItemSerial(tabId, url, source, forcedExt, referer));
}

async function addManifestItemSerial(tabId, url, source, forcedExt = "", referer = "") {
  if (!url || !/^https?:/i.test(url)) return;
  const ext = forcedExt || extensionOf(url);
  if (!MANIFEST_EXTENSIONS.has(ext)) return;
  const state = await getState(tabId);
  const normalized = directItemIdentity(url);
  // A player may initially expose an extensionless URL as a video element
  // candidate. Once the response is identified as HLS/DASH, keep only the
  // manifest entry rather than presenting the same URL as a fake MP4.
  const directCount = (state.directItems || []).length;
  state.directItems = (state.directItems || []).filter(item => directItemIdentity(item.url) !== normalized);
  const alreadyKnown = (state.manifestItems || []).find(item => directItemIdentity(item.url) === normalized);
  if (alreadyKnown) {
    let changed = state.directItems.length !== directCount;
    if (normalizeUrl(alreadyKnown.url) !== normalizeUrl(url)) {
      alreadyKnown.url = url;
      alreadyKnown.status = "detected";
      changed = true;
    }
    if (state.analysisUrl && directItemIdentity(state.analysisUrl) === normalized && normalizeUrl(state.analysisUrl) !== normalizeUrl(url)) {
      state.analysisUrl = url;
      changed = true;
    }
    if (referer && alreadyKnown.referer !== referer) { alreadyKnown.referer = String(referer).slice(0, 2048); changed = true; }
    if (referer && state.analysisUrl && directItemIdentity(state.analysisUrl) === normalized && state.analysisReferer !== referer) {
      state.analysisReferer = String(referer).slice(0, 2048);
      changed = true;
    }
    if (source && alreadyKnown.source !== source) { alreadyKnown.source = source; changed = true; }
    if (changed) await saveState(tabId, state);
    return;
  }
  state.manifestItems.push({ id: makeId(), url, ext, kind: "video", source: source || "NETWORK", referer: String(referer || "").slice(0, 2048), status: "detected" });
  state.manifestItems = state.manifestItems.slice(-30);
  await saveState(tabId, state);
  await addTimeline(tabId, "stream-manifest", "detected", `${ext.toUpperCase()} stream manifest detected. It can be inspected for available qualities.`);
}

async function notifyPageScan(tabId, payload, frameUrl = "") {
  const activeTab = await chrome.tabs.get(tabId).catch(() => null);
  const pageUrl = activeTab?.url || payload.pageUrl || "";
  const pageTitle = activeTab?.title || payload.pageTitle || "Current page";
  const state = await resetPageState(tabId, pageUrl, pageTitle);
  state.pageUrl = pageUrl || state.pageUrl;
  state.pageTitle = pageTitle || state.pageTitle;
  state.protectedContent = Boolean(state.protectedContent || payload.protectedContent);
  state.pageMediaDetected = Boolean(state.pageMediaDetected || state.mseDetected || payload.mediaElements || payload.blobPlayers || (payload.items || []).length || (payload.manifests || []).length);
  state.mediaElements = Math.max(state.mediaElements || 0, Number(payload.mediaElements) || 0);
  state.blobPlayers = Math.max(state.blobPlayers || 0, Number(payload.blobPlayers) || 0);
  await saveState(tabId, state);
  const referer = /^https?:/i.test(String(frameUrl || "")) ? frameUrl : pageUrl;
  for (const item of payload.items || []) await addDirectItem(tabId, { ...item, referer: item.referer || referer }, "DOM");
  for (const manifest of payload.manifests || []) await addManifestItem(tabId, manifest.url, manifest.source || "DOM", manifest.ext || "", manifest.referer || referer);
  await addTimeline(tabId, "page-scan", "done", `${payload.mediaElements || 0} media elements, ${payload.blobPlayers || 0} blob-backed players, ${(payload.items || []).length} direct media resources, ${(payload.manifests || []).length} stream manifests observed.`);
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const senderTabId = sender.tab?.id;
  if (message?.type === "MEDIADOCK_PAGE_SCAN" && Number.isInteger(senderTabId)) {
    notifyPageScan(senderTabId, message.payload || {}, sender.url || "").then(() => sendResponse({ ok: true })).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_RESOURCE_HINT" && Number.isInteger(senderTabId)) {
    const item = message.payload || {};
    const mime = String(item.mime || "").toLowerCase();
    const inferredManifestExt = /dash\+xml/.test(mime) ? "mpd" : /mpegurl/.test(mime) ? "m3u8" : "";
    const ext = String(item.ext || extensionOf(item.url || "") || inferredManifestExt).toLowerCase();
    if (MANIFEST_EXTENSIONS.has(ext) || item.kind === "manifest") {
      addManifestItem(senderTabId, item.url, "PAGE_BRIDGE", ext, sender.url || "").then(() => sendResponse({ ok: true })).catch(error => sendResponse({ ok: false, error: error.message }));
    } else {
      addDirectItem(senderTabId, { ...item, source: "PAGE_BRIDGE", referer: sender.url || "" }, "PAGE_BRIDGE").then(() => sendResponse({ ok: true })).catch(error => sendResponse({ ok: false, error: error.message }));
    }
    return true;
  }
  if (message?.type === "MEDIADOCK_STREAM_SEGMENT" && Number.isInteger(senderTabId)) {
    const segment = message.payload || {};
    const host = safeHost(segment.url || "");
    getState(senderTabId).then(async state => {
      const seen = Array.isArray(state.segmentHosts) ? state.segmentHosts : [];
      if (!seen.includes(host)) {
        state.segmentHosts = [...seen, host].slice(-20);
        await saveState(senderTabId, state);
        await addTimeline(senderTabId, "stream-segment", "observed", `Segmented media requests were observed from ${host}. MediaDock needs an accessible HLS/DASH manifest or supported extractor source; individual segments are not treated as complete videos.`);
      }
      sendResponse({ ok: true });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_MSE_DETECTED" && Number.isInteger(senderTabId)) {
    getState(senderTabId).then(async state => {
      if (!state.mseDetected) {
        state.mseDetected = true;
        state.pageMediaDetected = true;
        await saveState(senderTabId, state);
        await addTimeline(senderTabId, "player-detection", "detected", "Media Source Extensions player detected. MediaDock will use available manifests and network media observations; browser-managed buffers are not directly downloadable.");
      }
      sendResponse({ ok: true });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_PROTECTED" && Number.isInteger(senderTabId)) {
    getState(senderTabId).then(async state => {
      state.protectedContent = true;
      await saveState(senderTabId, state);
      await addTimeline(senderTabId, "protection-check", "blocked", "Encrypted Media Extensions protection detected. Downloads are disabled for this page.");
      sendResponse({ ok: true });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_GET_STATE") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    if (!Number.isInteger(tabId)) { sendResponse({ ok: false, error: "No active tab." }); return false; }
    getState(tabId).then(async state => {
      const tab = await chrome.tabs.get(tabId).catch(() => null);
      if (tab?.url && /^https?:/i.test(tab.url) && (!state.pageUrl || normalizeUrl(state.pageUrl) !== normalizeUrl(tab.url))) {
        state = emptyState(tabId);
        state.pageUrl = tab.url;
        state.pageTitle = tab.title || "Current page";
        await saveState(tabId, state);
      }
      sendResponse({ ok: true, state, helperError: nativeConnectError });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_ANALYZE") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    if (!Number.isInteger(tabId)) { sendResponse({ ok: false, error: "No active tab." }); return false; }
    getState(tabId).then(async state => {
      if (state.protectedContent) throw new Error("Protected content, cannot download.");
      state.analysisStatus = "fetching";
      state.analysisError = "";
      state.formats = null;
      state.pageUrl = message.pageUrl || state.pageUrl;
      state.pageTitle = message.title || state.pageTitle;
      state.analysisUrl = message.mediaUrl || state.pageUrl;
      state.analysisReferer = message.referer || state.pageUrl;
      await saveState(tabId, state);
      await addTimeline(tabId, "format-extraction", "started", `Analyzing ${safeHost(state.analysisUrl)} with the local extractor.`);
      const prefs = await getDownloadPreferences();
      const result = await sendNative({ command: "list_formats", tabId, url: state.analysisUrl, mediaExt: String(message.mediaExt || ""), referer: state.analysisReferer || state.pageUrl, userAgent: String(message.userAgent || ""), title: state.pageTitle, useCookies: Boolean(prefs.useBrowserCookies), browser: prefs.browserForCookies, outputDirectory: prefs.outputDirectory || "" }, 180000);
      sendResponse({ ok: true, result });
    }).catch(async error => {
      const state = await getState(tabId);
      state.analysisStatus = "failed";
      state.analysisError = error.message;
      await saveState(tabId, state);
      sendResponse({ ok: false, error: error.message, helperAvailable: Boolean(nativePort && !nativeConnectError) });
    });
    return true;
  }
  if (message?.type === "MEDIADOCK_DOWNLOAD_FORMAT") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    if (!Number.isInteger(tabId)) { sendResponse({ ok: false, error: "No active tab." }); return false; }
    getState(tabId).then(async state => {
      if (state.protectedContent) throw new Error("Protected content, cannot download.");
      const requestedKind = String(message.kind || "video");
      if (!["video", "audio", "subtitle"].includes(requestedKind)) throw new Error("MediaDock only supports video, audio and subtitles.");
      const jobId = makeId();
      await updateJob(tabId, jobId, "queued", { kind: requestedKind, progress: 0, stage: "Queued", error: "" });
      await addTimeline(tabId, "download", "queued", `${message.kind || "video"} format ${message.formatId || "best"} queued.`);
      const prefs = await getDownloadPreferences();
      const accepted = await sendNative({ command: "download", jobId, requestId: makeId(), tabId, url: state.analysisUrl || state.pageUrl, referer: state.analysisReferer || state.pageUrl, title: state.pageTitle, kind: requestedKind, formatId: String(message.formatId || "best"), subtitleLanguage: String(message.subtitleLanguage || "en"), subtitleAutomatic: Boolean(message.subtitleAutomatic), forceGeneric: Boolean(state.formats?.forceGeneric), manifestFallback: String(state.formats?.manifestFallback || ""), userAgent: String(message.userAgent || ""), useCookies: Boolean(prefs.useBrowserCookies), browser: prefs.browserForCookies, outputDirectory: prefs.outputDirectory || "" }, 30000);
      sendResponse({ ok: true, jobId, accepted });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_CANCEL_JOB") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    sendNative({ command: "cancel", jobId: message.jobId, tabId }, 10000)
      .then(result => sendResponse({ ok: Boolean(result.ok), result, error: result.error || "" }))
      .catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_DOWNLOAD_DIRECT") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    if (!Number.isInteger(tabId)) { sendResponse({ ok: false, error: "No active tab." }); return false; }
    getState(tabId).then(async state => {
      if (state.protectedContent) throw new Error("Protected content, cannot download.");
      const item = state.directItems.find(entry => entry.id === message.itemId);
      if (!item) throw new Error("The selected media item is no longer available. Rescan the page.");
      if (item.status === "downloading") throw new Error("This media item is already downloading.");
      const jobId = makeId();
      item.status = "downloading";
      item.error = "";
      item.jobId = jobId;
      await saveState(tabId, state);
      await updateJob(tabId, jobId, "queued", { kind: item.kind, progress: 0, stage: "Queued for conversion", error: "" });
      await addTimeline(tabId, "direct-download", "queued", `${item.ext.toUpperCase()} media will be saved as ${item.kind === "video" ? "MP4" : item.kind === "audio" ? "MP3" : "SRT"}.`);
      const prefs = await getDownloadPreferences();
      const accepted = await sendNative({ command: "download_direct", jobId, requestId: makeId(), itemId: item.id, tabId, url: item.url, filename: item.filename, mime: item.mime || "", referer: item.referer || state.pageUrl, userAgent: String(message.userAgent || ""), title: state.pageTitle, kind: item.kind, sourceExt: item.sourceExt || item.ext, useCookies: Boolean(prefs.useBrowserCookies), browser: prefs.browserForCookies, outputDirectory: prefs.outputDirectory || "" }, 30000);
      sendResponse({ ok: true, jobId, accepted, mode: "helper" });
    }).catch(async error => {
      await updateDirectItem(tabId, message.itemId, "failed", error.message).catch(() => {});
      sendResponse({ ok: false, error: error.message });
    });
    return true;
  }
  if (message?.type === "MEDIADOCK_RESCAN") {
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    chrome.tabs.sendMessage(tabId, { type: "MEDIADOCK_RESCAN" }).then(() => sendResponse({ ok: true })).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_CHOOSE_OUTPUT_DIR") {
    if (!sender.url?.startsWith(chrome.runtime.getURL(""))) { sendResponse({ ok: false, error: "This action is available only inside MediaDock." }); return false; }
    chrome.storage.local.get({ outputDirectory: "" }).then(async prefs => {
      const result = await sendNative({ command: "choose_output_dir", tabId: senderTabId ?? -1, currentPath: prefs.outputDirectory || "" }, 120000);
      if (result?.ok === false) throw new Error(result.error || "The folder picker could not be opened.");
      if (!result?.selectedPath) {
        sendResponse({ ok: true, cancelled: true });
        return;
      }
      await chrome.storage.local.set({ outputDirectory: result.selectedPath });
      sendResponse({ ok: true, cancelled: false, outputDirectory: result.selectedPath });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_OPEN_OUTPUT") {
    if (!sender.url?.startsWith(chrome.runtime.getURL(""))) { sendResponse({ ok: false, error: "This action is available only inside MediaDock." }); return false; }
    const tabId = Number.isInteger(message.tabId) ? message.tabId : senderTabId;
    if (!Number.isInteger(tabId)) { sendResponse({ ok: false, error: "No active tab." }); return false; }
    getState(tabId).then(async state => {
      const job = state.jobs.find(entry => entry.jobId === message.jobId);
      if (!job) throw new Error("The completed download could not be found in this tab.");
      const folder = message.mode === "folder";
      const targetPath = folder ? job.outputDirectory : job.outputPath;
      if (!targetPath) throw new Error("The saved file location was not recorded for this download.");
      const result = await sendNative({ command: folder ? "open_output_folder" : "open_output", path: targetPath, tabId }, 15000);
      if (result?.ok === false) throw new Error(result.error || "Could not open the saved output.");
      sendResponse({ ok: true });
    }).catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "MEDIADOCK_HELPER_PING") {
    sendNative({ command: "ping", tabId: senderTabId ?? -1 }, 10000)
      .then(result => sendResponse({ ok: true, result }))
      .catch(error => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  return false;
});

chrome.webRequest.onBeforeRequest.addListener(details => {
  if (!Number.isInteger(details.tabId) || details.tabId < 0) return;
  const ext = extensionOf(details.url);
  if (MANIFEST_EXTENSIONS.has(ext)) addManifestItem(details.tabId, details.url, "NETWORK", ext, details.documentUrl || details.initiator || "").catch(() => {});
}, { urls: ["<all_urls>"] });

chrome.webRequest.onHeadersReceived.addListener(details => {
  if (!Number.isInteger(details.tabId) || details.tabId < 0) return;
  if ([401, 403, 429, 451].includes(details.statusCode)) {
    const blockedExt = extensionOf(details.url);
    const looksLikeMedia = MEDIA_EXTENSIONS.has(blockedExt) || MANIFEST_EXTENSIONS.has(blockedExt) || FRAGMENT_EXTENSIONS.has(blockedExt) || details.type === "media";
    if (looksLikeMedia) {
      addTimeline(details.tabId, "network-response", "blocked", `${safeHost(details.url)} returned HTTP ${details.statusCode}. The server may require a signed-in session or may be restricting automated access.`).catch(() => {});
    }
    return;
  }
  if (details.statusCode !== 200 && details.statusCode !== 206) return;
  const headers = details.responseHeaders || [];
  const getHeader = name => headers.find(header => String(header.name || "").toLowerCase() === name)?.value || "";
  const contentType = getHeader("content-type").split(";", 1)[0].trim().toLowerCase();
  const pathExt = extensionOf(details.url);
  const dispositionName = responseFilename(getHeader("content-disposition"));
  const dispositionExt = extensionFromFilename(dispositionName);
  if (["text/html", "application/xhtml+xml"].includes(contentType)) return;

  const manifestExt = MANIFEST_EXTENSIONS.has(pathExt)
    ? pathExt
    : MANIFEST_EXTENSIONS.has(dispositionExt)
      ? dispositionExt
      : /dash\+xml/i.test(contentType)
        ? "mpd"
        : /mpegurl/i.test(contentType)
          ? "m3u8"
          : "";
  if (manifestExt) {
    addManifestItem(details.tabId, details.url, "NETWORK", manifestExt, details.documentUrl || details.initiator || "").catch(() => {});
    return;
  }
  // HTTP 206 only means "partial response". Progressive MP4 players commonly
  // use byte ranges, so do not discard every 206 response as a stream fragment.
  // Only known HLS/DASH fragment types are excluded from standalone media.
  if (FRAGMENT_EXTENSIONS.has(pathExt) || contentType === "video/mp2t") {
    const host = safeHost(details.url);
    const segmentKey = `${details.tabId}:${host}`;
    if (!observedSegmentHosts.has(segmentKey)) {
      observedSegmentHosts.add(segmentKey);
      addTimeline(details.tabId, "stream-segment", "observed", `Segmented media requests from ${host} were observed. A parent HLS/DASH manifest or supported extractor is needed to resolve the complete stream.`).catch(() => {});
    }
    return;
  }

  const ext = MEDIA_EXTENSIONS.has(pathExt) ? pathExt
    : MEDIA_EXTENSIONS.has(dispositionExt) ? dispositionExt
      : extensionForMime(contentType);
  const kind = kindForExtension(ext, contentType);
  if (!ext || !kind || !MEDIA_EXTENSIONS.has(ext)) return;
  if (!["media", "xmlhttprequest", "other", "main_frame"].includes(details.type)) return;

  const lengthHeader = getHeader("content-length") || "0";
  const size = Number(lengthHeader) || 0;
  addDirectItem(details.tabId, {
    url: details.url,
    referer: details.documentUrl || details.initiator || "",
    ext,
    kind,
    mime: contentType,
    size,
    filename: dispositionName || `media.${ext}`,
    source: "NETWORK"
  }, "NETWORK").catch(() => {});
}, { urls: ["<all_urls>"] }, ["responseHeaders"]);

async function downloadContextLink(tab, info) {
  const tabId = tab?.id;
  const url = String(info?.linkUrl || "");
  if (!Number.isInteger(tabId) || !/^https?:/i.test(url)) return;
  const ext = extensionOf(url);
  if (MANIFEST_EXTENSIONS.has(ext)) {
    await addManifestItem(tabId, url, "Context menu", ext, tab.url || "");
    await addTimeline(tabId, "context-media", "detected", `A ${ext.toUpperCase()} stream manifest was added. Open MediaDock and choose Inspect qualities.`);
    return;
  }
  if (FRAGMENT_EXTENSIONS.has(ext)) {
    throw new Error("This is a streaming segment, not a standalone media file. Open the parent page and inspect its stream qualities.");
  }
  const kind = kindForExtension(ext);
  if (!kind || !MEDIA_EXTENSIONS.has(ext)) {
    throw new Error("This link is not a recognized video, audio or subtitle resource.");
  }
  let filename = "";
  try { filename = decodeURIComponent(new URL(url).pathname.split("/").pop() || ""); } catch {}
  await addDirectItem(tabId, { url, ext, kind, filename, source: "Context menu", referer: tab.url || "" }, "Context menu");
  const state = await getState(tabId);
  const item = state.directItems.find(entry => directItemIdentity(entry.url) === directItemIdentity(url));
  if (!item) throw new Error("MediaDock could not add this media link.");
  if (state.protectedContent) throw new Error("Protected content, cannot download.");
  if (item.status === "downloading") throw new Error("This media item is already downloading.");
  const jobId = makeId();
  item.status = "downloading";
  item.error = "";
  item.jobId = jobId;
  await saveState(tabId, state);
  await updateJob(tabId, jobId, "queued", { kind: item.kind, progress: 0, stage: "Queued", error: "" });
  await addTimeline(tabId, "context-media", "queued", `${item.filename} was added from the media-link context menu.`);
  const prefs = await getDownloadPreferences();
  try {
    await sendNative({
      command: "download_direct",
      jobId,
      requestId: makeId(),
      itemId: item.id,
      tabId,
      url: item.url,
      filename: item.filename,
      mime: item.mime || "",
      referer: tab.url || "",
      userAgent: typeof navigator !== "undefined" ? navigator.userAgent : "",
      title: tab.title || "MediaDock media",
      kind: item.kind,
      sourceExt: item.sourceExt || item.ext,
      useCookies: Boolean(prefs.useBrowserCookies),
      browser: prefs.browserForCookies,
      outputDirectory: prefs.outputDirectory || ""
    }, 30000);
  } catch (error) {
    await updateJob(tabId, jobId, "failed", { error: error.message });
    await updateDirectItem(tabId, item.id, "failed", error.message);
    await addTimeline(tabId, "context-media", "failed", error.message);
    throw error;
  }
}

function clearTabState(tabId, url) {
  for (const key of [...observedSegmentHosts]) if (key.startsWith(`${tabId}:`)) observedSegmentHosts.delete(key);
  const state = emptyState(tabId);
  state.pageUrl = url || "";
  chrome.storage.session.set({ [tabKey(tabId)]: state }).then(() => chrome.action.setBadgeText({ tabId, text: "" })).catch(() => {});
}

chrome.webNavigation.onCommitted.addListener(details => {
  if (details.frameId === 0) clearTabState(details.tabId, details.url);
});

chrome.webNavigation.onHistoryStateUpdated.addListener(details => {
  if (details.frameId !== 0) return;
  clearTabState(details.tabId, details.url);
  chrome.tabs.sendMessage(details.tabId, { type: "MEDIADOCK_RESCAN" }).catch(() => {});
});

chrome.tabs.onRemoved.addListener(tabId => {
  chrome.storage.session.remove(tabKey(tabId)).catch(() => {});
  for (const key of [...observedSegmentHosts]) if (key.startsWith(`${tabId}:`)) observedSegmentHosts.delete(key);
});


chrome.downloads.onCreated.addListener(item => {
  routeMediaDownload(item).catch(() => {});
});

chrome.downloads.onChanged.addListener(delta => {
  if (!delta.state || delta.state.current !== "interrupted") return;
  if (delta.error?.current !== "USER_CANCELED") return;
  for (const [jobId, route] of mediaRouteJobs) {
    if (route.downloadId !== delta.id || route.finalizing) continue;
    sendNative({ command: "cancel", jobId, tabId: route.tabId }, 10000).catch(() => {});
    break;
  }
});

chrome.runtime.onInstalled.addListener(() => {
  getDownloadPreferences().then(values => chrome.storage.local.set(values));
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "mediadock-download-link",
      title: "Download media link with MediaDock",
      contexts: ["link"]
    });
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== "mediadock-download-link") return;
  downloadContextLink(tab, info).catch(error => {
    if (Number.isInteger(tab?.id)) addTimeline(tab.id, "context-download", "failed", error.message).catch(() => {});
  });
});

