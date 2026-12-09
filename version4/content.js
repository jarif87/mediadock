(() => {
  if (window.__mediadockContentLoaded) return;
  window.__mediadockContentLoaded = true;

  const manifestPattern = /\.(?:m3u8|mpd)(?:$|[?#])/i;
  const mediaExtensions = new Set([
    "mp4", "webm", "mkv", "mov", "avi", "flv", "ogv",
    "mp3", "m4a", "aac", "ogg", "opus", "wav", "flac",
    "vtt", "srt", "ttml", "dfxp", "ass", "ssa"
  ]);
  const audioExtensions = new Set(["mp3", "m4a", "aac", "ogg", "opus", "wav", "flac"]);
  const subtitleExtensions = new Set(["vtt", "srt", "ttml", "dfxp", "ass", "ssa"]);
  const videoExtensions = new Set(["mp4", "webm", "mkv", "mov", "avi", "flv", "ogv"]);
  const segmentExtensions = new Set(["ts", "m4s", "cmfv", "cmfa", "m4f"]);
  const seenDirect = new Set();
  const seenManifests = new Set();
  let protectedContent = false;
  let scheduled = false;
  let lastPageUrl = location.href;
  let contextWarningShown = false;

  function getExtensionRuntime() {
    try {
      if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.id || typeof chrome.runtime.sendMessage !== "function") return null;
      return chrome.runtime;
    } catch {
      return null;
    }
  }

  function sendExtensionMessage(payload) {
    const runtime = getExtensionRuntime();
    if (!runtime) {
      if (!contextWarningShown) {
        contextWarningShown = true;
        console.info("MediaDock: extension context is unavailable. Reload this page after updating or reloading MediaDock.");
      }
      return Promise.resolve({ ok: false, error: "MediaDock extension context is unavailable. Reload this page to reconnect it." });
    }
    try {
      const result = runtime.sendMessage(payload);
      if (result && typeof result.then === "function") {
        return result.catch(error => ({ ok: false, error: String(error?.message || error || "Message delivery failed.") }));
      }
      return Promise.resolve(result);
    } catch (error) {
      return Promise.resolve({ ok: false, error: String(error?.message || error || "Message delivery failed.") });
    }
  }

  function absolute(value, baseUrl = location.href) {
    try {
      return new URL(value, baseUrl || location.href).href;
    } catch {
      return "";
    }
  }

  function extension(value) {
    try {
      return new URL(value).pathname.match(/\.([a-z0-9]{1,10})$/i)?.[1]?.toLowerCase() || "";
    } catch {
      return "";
    }
  }

  function extensionFromMime(value) {
    const mime = String(value || "").split(";", 1)[0].trim().toLowerCase();
    return ({
      "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov", "video/x-matroska": "mkv", "video/x-flv": "flv", "video/x-msvideo": "avi", "video/ogg": "ogv",
      "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac", "audio/ogg": "ogg", "audio/opus": "opus", "audio/wav": "wav", "audio/x-wav": "wav", "audio/flac": "flac", "audio/webm": "webm",
      "text/vtt": "vtt", "application/x-subrip": "srt", "text/srt": "srt", "application/ttml+xml": "ttml", "application/dfxp+xml": "dfxp"
    })[mime] || "";
  }

  function kindFor(ext, tag, mime = "") {
    if (segmentExtensions.has(ext) || /^video\/mp2t$/i.test(mime)) return "";
    if (tag === "audio" || audioExtensions.has(ext) || /^audio\//i.test(mime)) return "audio";
    if (tag === "track" || subtitleExtensions.has(ext) || /subtitle|subrip|ttml|text\/vtt|dfxp/i.test(mime)) return "subtitle";
    if (tag === "video" || videoExtensions.has(ext) || /^video\//i.test(mime)) return "video";
    return "";
  }

  function addDirect(list, url, kind, filename, source, mime = "", sourceExtHint = "") {
    const resolved = absolute(url);
    if (!resolved || !/^https?:/i.test(resolved)) return;
    const urlExt = extension(resolved);
    const filenameExt = String(filename || "").match(/\.([a-z0-9]{1,10})$/i)?.[1]?.toLowerCase() || "";
    const sourceExt = mediaExtensions.has(urlExt) ? urlExt
      : mediaExtensions.has(sourceExtHint) ? sourceExtHint
        : mediaExtensions.has(filenameExt) ? filenameExt : extensionFromMime(mime);
    const mediaKind = kind || kindFor(sourceExt, "", mime);
    if (!mediaKind || !["video", "audio", "subtitle"].includes(mediaKind)) return;
    // Do not label an extensionless <video> URL as MP4 just because it is
    // attached to a video element. It may be a player endpoint or a blob/MSE
    // transport. Wait for a real file extension or response MIME instead.
    if (!sourceExt) return;
    const ext = sourceExt;
    if (!mediaExtensions.has(ext)) return;
    if (seenDirect.has(resolved)) return;
    seenDirect.add(resolved);
    list.push({ url: resolved, ext, sourceExt, kind: mediaKind, filename: filename || "", mime, source });
  }

  function addManifest(list, url, source, forcedExt = "") {
    const resolved = absolute(url);
    const ext = forcedExt || extension(resolved);
    if (!resolved || !/^https?:/i.test(resolved) || !manifestPattern.test(resolved) && !["m3u8", "mpd"].includes(ext) || seenManifests.has(resolved)) return;
    seenManifests.add(resolved);
    list.push({ url: resolved, ext, kind: "video", source });
  }

  function addManifestReferences(list, payload, source = "PLAYER_CONFIG", baseUrl = location.href) {
    if (!payload) return;
    const normalized = String(payload)
      .slice(0, 512 * 1024)
      .replace(/\\\//g, "/")
      .replace(/\\u002f/gi, "/")
      .replace(/\\x2f/gi, "/")
      .replace(/\\u003a/gi, ":")
      .replace(/\\u0026/gi, "&")
      .replace(/&amp;/gi, "&");
    const pattern = /(?:https?:\/\/|\/\/|\/)[^"'`<>\\\s]{1,1800}?\.(?:m3u8|mpd)(?:[?#][^"'`<>\\\s]*)?/gi;
    const candidates = new Set(normalized.match(pattern) || []);
    try {
      const decoded = decodeURIComponent(normalized);
      for (const candidate of decoded.match(pattern) || []) candidates.add(candidate);
    } catch {}
    for (const candidate of [...candidates].slice(0, 60)) {
      const resolved = absolute(candidate, baseUrl);
      const ext = /\.mpd(?:[?#]|$)/i.test(candidate) ? "mpd" : "m3u8";
      addManifest(list, resolved, source, ext);
    }
  }

  function markProtected() {
    if (protectedContent) return;
    protectedContent = true;
    void sendExtensionMessage({ type: "MEDIADOCK_PROTECTED" });
  }

  function scan() {
    scheduled = false;
    if (lastPageUrl !== location.href) {
      lastPageUrl = location.href;
      seenDirect.clear();
      seenManifests.clear();
      protectedContent = false;
    }

    const items = [];
    const manifests = [];
    const roots = [document];
    const visited = new Set();
    let mediaElements = 0;
    let blobPlayers = 0;

    while (roots.length) {
      const root = roots.pop();
      if (!root || visited.has(root)) continue;
      visited.add(root);
      const elements = root.querySelectorAll?.("video,audio,source,track,a[href],object[data],embed[src]") || [];
      for (const element of elements) {
        const tag = element.tagName.toLowerCase();
        const parentTag = tag === "source" ? String(element.parentElement?.tagName || "").toLowerCase() : "";
        const mediaTag = tag === "video" || tag === "audio" ? tag : parentTag;
        if (tag === "video" || tag === "audio") {
          mediaElements += 1;
          element.addEventListener("encrypted", markProtected, { once: true });
          for (const eventName of ["loadedmetadata", "durationchange", "play", "emptied"]) {
            element.addEventListener(eventName, scheduleScan, { passive: true });
          }
        }
        const declaredMime = String(element.getAttribute("type") || "").toLowerCase();
        const candidates = [
          element.currentSrc,
          element.src,
          element.href,
          element.data,
          element.getAttribute("src"),
          element.getAttribute("href"),
          element.getAttribute("data"),
          element.getAttribute("data-src"),
          element.getAttribute("data-url"),
          element.getAttribute("data-href")
        ].filter(Boolean);
        for (const candidate of candidates) {
          if (String(candidate).startsWith("blob:")) {
            blobPlayers += 1;
            continue;
          }
          const resolved = absolute(candidate);
          const ext = extension(resolved);
          if (manifestPattern.test(resolved)) {
            addManifest(manifests, resolved, `DOM:${tag}`);
          } else if (segmentExtensions.has(ext) || /^video\/mp2t$/i.test(declaredMime)) {
            void sendExtensionMessage({ type: "MEDIADOCK_STREAM_SEGMENT", payload: { url: resolved, ext: ext || "ts", mime: declaredMime } });
          } else {
            addDirect(items, resolved, kindFor(ext, mediaTag || tag, declaredMime), "", `DOM:${tag}`, declaredMime, ext);
          }
        }
      }
      for (const element of root.querySelectorAll?.("*") || []) {
        if (element.shadowRoot) roots.push(element.shadowRoot);
      }
    }

    for (const meta of document.querySelectorAll('meta[property="og:video"],meta[property="og:video:url"],meta[property="og:audio"],meta[name="twitter:player:stream"]')) {
      if (manifestPattern.test(absolute(meta.content))) addManifest(manifests, meta.content, "META");
      else addDirect(items, meta.content, meta.getAttribute("property")?.includes("audio") ? "audio" : "video", "", "META");
    }

    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const data = JSON.parse(script.textContent || "null");
        const stack = Array.isArray(data) ? [...data] : [data];
        while (stack.length) {
          const node = stack.pop();
          if (!node || typeof node !== "object") continue;
          if (Array.isArray(node)) stack.push(...node);
          else {
            if (String(node["@type"] || "").includes("VideoObject")) {
              const candidate = node.contentUrl;
              if (manifestPattern.test(absolute(candidate))) addManifest(manifests, candidate, "JSON-LD");
              else addDirect(items, candidate, "video", node.name || "", "JSON-LD");
            }
            stack.push(...Object.values(node).filter(value => value && typeof value === "object"));
          }
        }
      } catch {}
    }

    // Many third-party players keep their playlist URL in an inline player
    // configuration object instead of assigning it directly to <video>.
    // Inspect a bounded amount of inline script text for explicit manifest URLs.
    let scannedScriptBytes = 0;
    for (const script of document.querySelectorAll("script:not([src])")) {
      const text = script.textContent || "";
      if (!text) continue;
      const remaining = 1024 * 1024 - scannedScriptBytes;
      if (remaining <= 0) break;
      const sample = text.slice(0, Math.min(512 * 1024, remaining));
      scannedScriptBytes += sample.length;
      addManifestReferences(manifests, sample, "INLINE_PLAYER_CONFIG");
    }

    void sendExtensionMessage({
      type: "MEDIADOCK_PAGE_SCAN",
      payload: {
        pageUrl: location.href,
        pageTitle: document.title,
        items,
        manifests,
        mediaElements,
        blobPlayers,
        protectedContent
      }
    });
  }

  function scheduleScan() {
    if (scheduled) return;
    scheduled = true;
    setTimeout(scan, 300);
  }

  window.addEventListener("message", event => {
    if (event.source !== window || !event.data || event.data.source !== "MEDIADOCK_PAGE_BRIDGE") return;
    if (event.data.type === "MSE_DETECTED") {
      void sendExtensionMessage({ type: "MEDIADOCK_MSE_DETECTED" });
      return;
    }
    if (event.data.type === "SPA_NAVIGATION") {
      scheduleScan();
      return;
    }
    const hint = event.data.payload || {};
    if (!hint.url || !/^https?:/i.test(String(hint.url))) return;
    const url = absolute(hint.url);
    const ext = extension(url) || extensionFromMime(hint.mime || "") || String(hint.ext || "").toLowerCase();
    if (isManifestHint(ext, hint.mime) || hint.kind === "manifest") {
      void sendExtensionMessage({ type: "MEDIADOCK_RESOURCE_HINT", payload: { url, ext: ext || "m3u8", kind: "manifest", mime: hint.mime || "" } });
      return;
    }
    if (hint.kind === "segment") {
      void sendExtensionMessage({ type: "MEDIADOCK_STREAM_SEGMENT", payload: { url, ext, mime: hint.mime || "" } });
      return;
    }
    const kind = ["video", "audio", "subtitle"].includes(hint.kind) ? hint.kind : kindFor(ext, "", hint.mime || "");
    if (!mediaExtensions.has(ext) && !kind) return;
    const outputExt = mediaExtensions.has(ext) ? ext : kind === "video" ? "mp4" : kind === "audio" ? "mp3" : "vtt";
    void sendExtensionMessage({ type: "MEDIADOCK_RESOURCE_HINT", payload: { url, ext: outputExt, sourceExt: hint.sourceExt || ext, kind, mime: hint.mime || "", source: "PAGE_BRIDGE" } });
  });

  function isManifestHint(ext, mime) {
    const type = String(mime || "").toLowerCase();
    return ["m3u8", "mpd"].includes(ext) || /mpegurl|dash\+xml/.test(type);
  }

  document.addEventListener("encrypted", markProtected, true);
  const observer = new MutationObserver(scheduleScan);
  if (document.documentElement) observer.observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ["src", "href", "data", "data-src", "data-url"] });
  document.addEventListener("yt-navigate-finish", scheduleScan, true);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) scheduleScan(); });
  window.addEventListener("popstate", scheduleScan);
  window.addEventListener("hashchange", scheduleScan);
  const extensionRuntime = getExtensionRuntime();
  if (extensionRuntime) {
    try {
      extensionRuntime.onMessage.addListener(message => {
        if (message?.type === "MEDIADOCK_RESCAN") scheduleScan();
      });
    } catch {
      if (!contextWarningShown) {
        contextWarningShown = true;
        console.info("MediaDock: the extension context changed. Reload this page to reconnect MediaDock.");
      }
    }
  }
  scan();
})();
