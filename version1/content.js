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

  function absolute(value) {
    try {
      return new URL(value, location.href).href;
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
      "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac", "audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav", "audio/flac": "flac", "audio/webm": "webm",
      "text/vtt": "vtt", "application/x-subrip": "srt", "text/srt": "srt", "application/ttml+xml": "ttml"
    })[mime] || "";
  }

  function kindFor(ext, tag, mime = "") {
    if (tag === "audio" || audioExtensions.has(ext) || /^audio\//i.test(mime)) return "audio";
    if (tag === "track" || subtitleExtensions.has(ext) || /subtitle|subrip|ttml|text\/vtt/i.test(mime)) return "subtitle";
    if (videoExtensions.has(ext) || /^video\//i.test(mime)) return "video";
    return "";
  }

  function addDirect(list, url, kind, filename, source, mime = "") {
    const resolved = absolute(url);
    if (!resolved || !/^https?:/i.test(resolved)) return;
    const urlExt = extension(resolved);
    const filenameExt = String(filename || "").match(/\.([a-z0-9]{1,10})$/i)?.[1]?.toLowerCase() || "";
    const suppliedExt = mediaExtensions.has(urlExt) ? urlExt : mediaExtensions.has(filenameExt) ? filenameExt : extensionFromMime(mime);
    const ext = suppliedExt;
    if (!mediaExtensions.has(ext)) return;
    const mediaKind = kind || kindFor(ext, "", mime);
    if (!mediaKind) return;
    if (seenDirect.has(resolved)) return;
    seenDirect.add(resolved);
    list.push({ url: resolved, ext, kind: mediaKind, filename: filename || "", mime, source });
  }

  function addManifest(list, url, source, forcedExt = "") {
    const resolved = absolute(url);
    const ext = forcedExt || extension(resolved);
    if (!resolved || !/^https?:/i.test(resolved) || !manifestPattern.test(resolved) && !["m3u8", "mpd"].includes(ext) || seenManifests.has(resolved)) return;
    seenManifests.add(resolved);
    list.push({ url: resolved, ext, kind: "video", source });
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
        if (tag === "video" || tag === "audio") {
          mediaElements += 1;
          element.addEventListener("encrypted", markProtected, { once: true });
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
          } else {
            addDirect(items, resolved, kindFor(ext, tag, declaredMime), "", `DOM:${tag}`, declaredMime);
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
    const hint = event.data.payload || {};
    if (!hint.url || !/^https?:/i.test(String(hint.url))) return;
    const url = absolute(hint.url);
    const ext = extension(url) || extensionFromMime(hint.mime || "");
    if (isManifestHint(ext, hint.mime)) {
      void sendExtensionMessage({ type: "MEDIADOCK_RESOURCE_HINT", payload: { url, ext, kind: "manifest", mime: hint.mime || "" } });
      return;
    }
    if (!mediaExtensions.has(ext)) return;
    void sendExtensionMessage({ type: "MEDIADOCK_RESOURCE_HINT", payload: { url, ext, kind: kindFor(ext, "", hint.mime || ""), mime: hint.mime || "", source: "PAGE_BRIDGE" } });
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
