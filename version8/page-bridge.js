(() => {
  "use strict";
  if (window.__mediadockPageBridgeInstalled) return;
  Object.defineProperty(window, "__mediadockPageBridgeInstalled", {
    value: true,
    configurable: false,
  });

  const DIRECT_EXTENSIONS = new Set([
    "mp4",
    "webm",
    "mkv",
    "mov",
    "avi",
    "flv",
    "ogv",
    "mp3",
    "m4a",
    "aac",
    "ogg",
    "opus",
    "wav",
    "flac",
    "vtt",
    "srt",
    "ttml",
    "dfxp",
    "ass",
    "ssa",
  ]);
  const MANIFEST_EXTENSIONS = new Set(["m3u8", "mpd"]);
  const SEGMENT_EXTENSIONS = new Set(["ts", "m4s", "cmfv", "cmfa", "m4f"]);
  const MIME_TO_EXTENSION = new Map([
    ["video/mp4", "mp4"],
    ["video/webm", "webm"],
    ["video/quicktime", "mov"],
    ["video/x-matroska", "mkv"],
    ["video/x-flv", "flv"],
    ["video/x-msvideo", "avi"],
    ["video/ogg", "ogv"],
    ["audio/mpeg", "mp3"],
    ["audio/mp3", "mp3"],
    ["audio/mp4", "m4a"],
    ["audio/x-m4a", "m4a"],
    ["audio/aac", "aac"],
    ["audio/ogg", "ogg"],
    ["audio/opus", "opus"],
    ["audio/wav", "wav"],
    ["audio/x-wav", "wav"],
    ["audio/flac", "flac"],
    ["audio/webm", "webm"],
    ["text/vtt", "vtt"],
    ["text/srt", "srt"],
    ["application/x-subrip", "srt"],
    ["application/ttml+xml", "ttml"],
    ["application/dfxp+xml", "dfxp"],
  ]);
  const seen = new Set();

  function pathExtension(value) {
    try {
      const url = new URL(value, location.href);
      const pathExt =
        url.pathname
          .replace(/\/+$/, "")
          .match(/\.([a-z0-9]{1,10})$/i)?.[1]
          ?.toLowerCase() || "";
      if (pathExt) return pathExt;
      for (const key of ["format", "ext", "filetype", "type"]) {
        const hint = String(url.searchParams.get(key) || "")
          .trim()
          .toLowerCase();
        if (
          MANIFEST_EXTENSIONS.has(hint) ||
          DIRECT_EXTENSIONS.has(hint) ||
          SEGMENT_EXTENSIONS.has(hint)
        )
          return hint;
        if (/mpegurl/.test(hint)) return "m3u8";
        if (/dash\+xml/.test(hint)) return "mpd";
      }
      return "";
    } catch {
      return "";
    }
  }

  function queryMime(value) {
    try {
      const url = new URL(value, location.href);
      for (const key of [
        "mime",
        "mime_type",
        "content_type",
        "response-content-type",
        "type",
      ]) {
        const candidate = url.searchParams.get(key);
        if (candidate && candidate.includes("/"))
          return candidate.split(";", 1)[0].trim().toLowerCase();
      }
      const format =
        url.searchParams.get("format") ||
        url.searchParams.get("ext") ||
        url.searchParams.get("filetype");
      if (format && MANIFEST_EXTENSIONS.has(format.toLowerCase())) {
        return format.toLowerCase() === "m3u8"
          ? "application/vnd.apple.mpegurl"
          : "application/dash+xml";
      }
      if (format && DIRECT_EXTENSIONS.has(format.toLowerCase()))
        return "application/x-mediadock-" + format.toLowerCase();
    } catch {}
    return "";
  }

  function classify(url, mime = "") {
    const type = String(mime || queryMime(url) || "")
      .split(";", 1)[0]
      .trim()
      .toLowerCase();
    const ext = pathExtension(url);
    if (MANIFEST_EXTENSIONS.has(ext) || /mpegurl|dash\+xml/i.test(type)) {
      return {
        kind: "manifest",
        ext: MANIFEST_EXTENSIONS.has(ext)
          ? ext
          : /dash\+xml/i.test(type)
            ? "mpd"
            : "m3u8",
      };
    }
    if (
      SEGMENT_EXTENSIONS.has(ext) ||
      type === "video/mp2t" ||
      type === "application/vnd.apple.mpegurl.segment"
    ) {
      return { kind: "segment", ext: ext || "ts" };
    }
    const mimeExt =
      MIME_TO_EXTENSION.get(type) ||
      type.match(/^application\/x-mediadock-([a-z0-9]+)$/i)?.[1] ||
      "";
    const directExt = DIRECT_EXTENSIONS.has(ext)
      ? ext
      : DIRECT_EXTENSIONS.has(mimeExt)
        ? mimeExt
        : "";
    if (directExt) {
      const kind =
        directExt === "vtt" ||
        directExt === "srt" ||
        ["ttml", "dfxp", "ass", "ssa"].includes(directExt)
          ? "subtitle"
          : directExt === "mp3" ||
              ["m4a", "aac", "ogg", "opus", "wav", "flac"].includes(
                directExt,
              ) ||
              type.startsWith("audio/")
            ? "audio"
            : "video";
      return { kind, ext: directExt };
    }
    return null;
  }

  function emit(url, mime = "", source = "PAGE", baseUrl = location.href) {
    try {
      const absolute = new URL(String(url || ""), baseUrl || location.href);
      if (!/^https?:$/.test(absolute.protocol)) return;
      const value = absolute.href;
      const result = classify(value, mime);
      if (!result) return;
      const type = String(mime || queryMime(value) || "")
        .split(";", 1)[0]
        .trim()
        .toLowerCase();
      const key = `${value}\n${type}\n${result.kind}`;
      if (seen.has(key)) return;
      seen.add(key);
      if (seen.size > 3000) seen.clear();
      window.postMessage(
        {
          source: "MEDIADOCK_PAGE_BRIDGE",
          payload: {
            url: value,
            mime: type,
            source,
            kind: result.kind,
            ext: result.ext,
            sourceExt: result.sourceExt || pathExtension(value),
          },
        },
        "*",
      );
    } catch {}
  }

  function emitManifestReferences(payload, baseUrl, source = "PLAYER_CONFIG") {
    if (!payload) return;
    const normalized = String(payload)
      .slice(0, 512 * 1024)
      .replace(/\\\//g, "/")
      .replace(/\\u002f/gi, "/")
      .replace(/\\x2f/gi, "/")
      .replace(/\\u003a/gi, ":")
      .replace(/\\u0026/gi, "&")
      .replace(/&amp;/gi, "&");
    const pattern =
      /(?:https?:\/\/|\/\/|\/)[^"'`<>\\\s]{1,1800}?\.(?:m3u8|mpd)(?:[?#][^"'`<>\\\s]*)?/gi;
    const candidates = new Set(normalized.match(pattern) || []);
    try {
      const decoded = decodeURIComponent(normalized);
      for (const candidate of decoded.match(pattern) || [])
        candidates.add(candidate);
    } catch {}
    for (const candidate of [...candidates].slice(0, 60)) {
      emit(
        candidate,
        /\.mpd(?:[?#]|$)/i.test(candidate)
          ? "application/dash+xml"
          : "application/vnd.apple.mpegurl",
        source,
        baseUrl || location.href,
      );
    }
  }

  try {
    const xhrOpen = XMLHttpRequest.prototype.open;
    const xhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url, ...rest) {
      try {
        this.__mediadockRequestedUrl = new URL(String(url), location.href).href;
        this.__mediadockMethod = String(method || "GET").toUpperCase();
      } catch {
        this.__mediadockRequestedUrl = "";
        this.__mediadockMethod = "GET";
      }
      return xhrOpen.call(this, method, url, ...rest);
    };
    XMLHttpRequest.prototype.send = function (...args) {
      this.addEventListener(
        "loadend",
        () => {
          try {
            const responseUrl =
              this.responseURL || this.__mediadockRequestedUrl;
            const mime = this.getResponseHeader("content-type") || "";
            emit(responseUrl, mime, "XHR");
            if (
              /(?:json|javascript|ecmascript|text\/plain|application\/xml|text\/xml)/i.test(
                mime,
              )
            ) {
              let body = "";
              if (this.responseType === "" || this.responseType === "text")
                body = this.responseText || "";
              else if (
                this.responseType === "json" &&
                this.response &&
                typeof this.response === "object"
              )
                body = JSON.stringify(this.response);
              const trimmed = String(body || "").trimStart();
              if (trimmed.startsWith("#EXTM3U")) {
                emit(
                  responseUrl,
                  "application/vnd.apple.mpegurl",
                  "XHR_MANIFEST",
                );
              } else if (
                /<(?:[a-z0-9_-]+:)?MPD\b/i.test(trimmed.slice(0, 4096))
              ) {
                emit(responseUrl, "application/dash+xml", "XHR_MANIFEST");
              }
              emitManifestReferences(body, responseUrl, "XHR_JSON");
            }
          } catch {}
        },
        { once: true },
      );
      return xhrSend.apply(this, args);
    };
  } catch {}

  try {
    const observeEntries = (entries) => {
      for (const entry of entries) {
        emit(entry.name, "", "PERFORMANCE");
      }
    };
    observeEntries(performance.getEntriesByType("resource").slice(-500));
    if (typeof PerformanceObserver === "function") {
      const observer = new PerformanceObserver((list) =>
        observeEntries(list.getEntries()),
      );
      observer.observe({ type: "resource", buffered: true });
    }
  } catch {}

  try {
    const prototype = window.MediaSource?.prototype;
    const originalAddSourceBuffer = prototype?.addSourceBuffer;
    if (originalAddSourceBuffer) {
      prototype.addSourceBuffer = function (...args) {
        window.postMessage(
          { source: "MEDIADOCK_PAGE_BRIDGE", type: "MSE_DETECTED" },
          "*",
        );
        return originalAddSourceBuffer.apply(this, args);
      };
    }
  } catch {}

  try {
    for (const method of ["pushState", "replaceState"]) {
      const original = history[method];
      history[method] = function (...args) {
        const result = original.apply(this, args);
        window.postMessage(
          { source: "MEDIADOCK_PAGE_BRIDGE", type: "SPA_NAVIGATION" },
          "*",
        );
        return result;
      };
    }
  } catch {}
})();
