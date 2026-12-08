(() => {
  "use strict";
  if (window.__mediadockPageBridgeInstalled) return;
  Object.defineProperty(window, "__mediadockPageBridgeInstalled", { value: true, configurable: false });

  const mediaPattern = /\.(?:mp4|webm|mkv|mov|avi|flv|ogv|mp3|m4a|aac|ogg|opus|wav|flac|vtt|srt|ttml|dfxp|ass|ssa)(?:$|[?#])/i;
  const manifestPattern = /\.(?:m3u8|mpd)(?:$|[?#])/i;
  const mediaMimePattern = /^(?:video\/|audio\/|text\/vtt|application\/(?:x-subrip|ttml\+xml))/i;
  const manifestMimePattern = /mpegurl|dash\+xml/i;
  const seen = new Set();

  function emit(url, mime = "", source = "PAGE") {
    try {
      const absolute = new URL(String(url || ""), location.href);
      if (!/^https?:$/.test(absolute.protocol)) return;
      const type = String(mime || "").split(";", 1)[0].trim().toLowerCase();
      const value = absolute.href;
      if (!manifestPattern.test(value) && !mediaPattern.test(value) && !mediaMimePattern.test(type) && !manifestMimePattern.test(type)) return;
      const key = `${value}\n${type}`;
      if (seen.has(key)) return;
      seen.add(key);
      if (seen.size > 1500) seen.clear();
      window.postMessage({
        source: "MEDIADOCK_PAGE_BRIDGE",
        payload: { url: value, mime: type, source }
      }, "*");
    } catch {}
  }

  // Observe dynamically fetched manifests and media responses without consuming or changing their bodies.
  try {
    const originalFetch = window.fetch;
    if (typeof originalFetch === "function") {
      window.fetch = function (...args) {
        const requestedUrl = typeof args[0] === "string" ? args[0] : args[0]?.url;
        const result = originalFetch.apply(this, args);
        result.then(response => {
          try { emit(response.url || requestedUrl, response.headers?.get("content-type") || "", "FETCH"); } catch {}
        }).catch(() => {});
        return result;
      };
    }
  } catch {}

  try {
    const xhrOpen = XMLHttpRequest.prototype.open;
    const xhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url, ...rest) {
      try { this.__mediadockRequestedUrl = new URL(String(url), location.href).href; } catch { this.__mediadockRequestedUrl = ""; }
      return xhrOpen.call(this, method, url, ...rest);
    };
    XMLHttpRequest.prototype.send = function (...args) {
      this.addEventListener("loadend", () => {
        try { emit(this.responseURL || this.__mediadockRequestedUrl, this.getResponseHeader("content-type") || "", "XHR"); } catch {}
      }, { once: true });
      return xhrSend.apply(this, args);
    };
  } catch {}

  // Performance entries catch resources loaded by player code that does not use the wrapped fetch/XHR APIs.
  try {
    const observe = () => {
      const entries = performance.getEntriesByType("resource");
      for (const entry of entries.slice(-300)) emit(entry.name, "", "PERFORMANCE");
    };
    observe();
    if (typeof PerformanceObserver === "function") {
      const observer = new PerformanceObserver(list => {
        for (const entry of list.getEntries()) emit(entry.name, "", "PERFORMANCE");
      });
      observer.observe({ type: "resource", buffered: true });
    }
  } catch {}

  // Flag Media Source Extensions usage for diagnostics; this does not expose or reconstruct DRM media buffers.
  try {
    const prototype = window.MediaSource?.prototype;
    const originalAddSourceBuffer = prototype?.addSourceBuffer;
    if (originalAddSourceBuffer) {
      prototype.addSourceBuffer = function (...args) {
        window.postMessage({ source: "MEDIADOCK_PAGE_BRIDGE", type: "MSE_DETECTED" }, "*");
        return originalAddSourceBuffer.apply(this, args);
      };
    }
  } catch {}
})();
