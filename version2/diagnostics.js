(() => {
  const params = new URLSearchParams(location.search);
  const tabId = Number(params.get("tabId"));
  const summary = document.getElementById("summary");
  const timeline = document.getElementById("timeline");
  let latestState = null;

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
  }

  function time(value) {
    return new Date(value).toLocaleString();
  }

  async function refresh() {
    try {
      const response = await chrome.runtime.sendMessage({ type: "MEDIADOCK_GET_STATE", tabId });
      if (!response?.ok) throw new Error(response?.error || "No diagnostics available.");
      latestState = response.state;
      const jobs = latestState.jobs || [];
      summary.textContent = `${latestState.pageTitle || "Unknown page"} · ${latestState.directItems?.length || 0} direct media resources · ${latestState.formats?.videoFormats?.length || 0} video formats · ${jobs.length} download jobs · Protected: ${latestState.protectedContent ? "Yes" : "No"}`;
      const events = (latestState.timeline || []).slice().reverse();
      timeline.innerHTML = events.length ? events.map(event => `<article class="event"><div class="time">${escapeHtml(time(event.time))}</div><div class="step">${escapeHtml(event.step)}</div><div class="status ${escapeHtml(event.status)}">${escapeHtml(event.status)}</div><div class="detail">${escapeHtml(event.detail)}</div></article>`).join("") : `<div class="event">No timeline events yet.</div>`;
    } catch (error) {
      summary.textContent = `Diagnostics error: ${error.message}`;
    }
  }

  async function copy() {
    if (!latestState) await refresh();
    if (!latestState) return;
    const output = {
      extension: "MediaDock 1.0.0",
      tabId,
      capturedAt: new Date().toISOString(),
      pageTitle: latestState.pageTitle,
      pageHost: (() => { try { return new URL(latestState.pageUrl).host; } catch { return "unknown"; } })(),
      protectedContent: latestState.protectedContent,
      analysisUrlHost: (() => { try { return new URL(latestState.analysisUrl || latestState.pageUrl).host; } catch { return "unknown"; } })(),
      pageMediaDetected: latestState.pageMediaDetected,
      mediaElements: latestState.mediaElements || 0,
      blobPlayers: latestState.blobPlayers || 0,
      mseDetected: Boolean(latestState.mseDetected),
      manifestItems: (latestState.manifestItems || []).map(item => ({ ext: item.ext, source: item.source, status: item.status })),
      formatCounts: {
        video: latestState.formats?.videoFormats?.length || 0,
        audio: latestState.formats?.audioFormats?.length || 0,
        subtitles: latestState.formats?.subtitleLanguages?.length || 0
      },
      directItems: (latestState.directItems || []).map(item => ({ kind: item.kind, ext: item.ext, source: item.source, filename: item.filename, status: item.status })),
      jobs: latestState.jobs || [],
      timeline: latestState.timeline || []
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(output, null, 2));
      summary.textContent = "Diagnostics copied. Media URLs and query tokens were excluded.";
    } catch (error) {
      summary.textContent = `Copy failed: ${error.message}`;
    }
  }

  document.getElementById("refresh").addEventListener("click", refresh);
  document.getElementById("copy").addEventListener("click", copy);
  refresh();
})();
