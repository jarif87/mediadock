const list = document.getElementById("list");
const status = document.getElementById("status");
let snapshot = "";

function button(label, action) {
  const element = document.createElement("button");
  element.className = "secondary-button";
  element.textContent = label;
  element.addEventListener("click", async () => {
    element.disabled = true;
    try { await action(); } catch (error) { status.textContent = error.message; }
    await render();
  });
  return element;
}

function mediaJobs(session) {
  const jobs = [];
  for (const [key, state] of Object.entries(session || {})) {
    if (!key.startsWith("md430_tab_") || !state || !Array.isArray(state.jobs)) continue;
    for (const job of state.jobs) {
      if (!["video", "audio", "subtitle"].includes(job.kind)) continue;
      jobs.push({ ...job, tabId: Number(state.tabId), pageTitle: state.pageTitle || "Web page" });
    }
  }
  return jobs.sort((a, b) => Number(b.updatedAt || b.createdAt || 0) - Number(a.updatedAt || a.createdAt || 0));
}

async function render() {
  try {
    const session = await chrome.storage.session.get(null);
    const jobs = mediaJobs(session);
    const next = JSON.stringify(jobs.map(job => [job.jobId, job.status, job.progress, job.filename, job.error]));
    if (next === snapshot) return;
    snapshot = next;
    list.replaceChildren();
    if (!jobs.length) {
      const empty = document.createElement("p");
      empty.textContent = "No MediaDock media downloads yet. Open a video page and choose a video, audio or subtitle output.";
      list.append(empty);
      return;
    }
    for (const job of jobs) {
      const row = document.createElement("div");
      row.style.padding = "14px 0";
      row.style.borderBottom = "1px solid #304247";
      const name = document.createElement("strong");
      name.textContent = job.filename || `${job.kind} download`;
      const meta = document.createElement("p");
      const progress = Math.max(0, Math.min(100, Number(job.progress) || 0));
      meta.textContent = `${job.kind.toUpperCase()} · ${String(job.status || "queued").toUpperCase()} · ${progress.toFixed(1)}% · ${job.pageTitle}`;
      const detail = document.createElement("p");
      detail.textContent = job.error || job.stage || "";
      row.append(name, meta);
      if (detail.textContent) row.append(detail);
      if (job.status === "done" && job.outputPath) {
        row.append(button("Open file", async () => {
          const result = await chrome.runtime.sendMessage({ type: "MEDIADOCK_OPEN_OUTPUT", tabId: job.tabId, jobId: job.jobId, mode: "file" });
          if (!result?.ok) throw new Error(result?.error || "Could not open the file.");
        }));
        row.append(button("Show folder", async () => {
          const result = await chrome.runtime.sendMessage({ type: "MEDIADOCK_OPEN_OUTPUT", tabId: job.tabId, jobId: job.jobId, mode: "folder" });
          if (!result?.ok) throw new Error(result?.error || "Could not open the folder.");
        }));
      } else if (["queued", "downloading"].includes(job.status)) {
        row.append(button("Cancel", async () => {
          const result = await chrome.runtime.sendMessage({ type: "MEDIADOCK_CANCEL_JOB", tabId: job.tabId, jobId: job.jobId });
          if (!result?.ok) throw new Error(result?.error || "Could not cancel the download.");
        }));
      }
      list.append(row);
    }
  } catch (error) {
    status.textContent = `Could not load MediaDock jobs: ${error.message}`;
  }
}

render();
setInterval(render, 1000);
