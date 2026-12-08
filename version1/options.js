(() => {
  const routeMediaDownloads = document.getElementById("routeMediaDownloads");
  const useCookies = document.getElementById("useCookies");
  const browserForCookies = document.getElementById("browserForCookies");
  const browserProfileHint = document.getElementById("browserProfileHint");
  const outputDirectory = document.getElementById("outputDirectory");
  const chooseFolderButton = document.getElementById("chooseFolderButton");
  const resetFolderButton = document.getElementById("resetFolderButton");
  const folderStatus = document.getElementById("folderStatus");
  const saveStatus = document.getElementById("saveStatus");
  const saveButton = document.getElementById("saveButton");
  let selectedDirectory = "";

  function renderDirectory() {
    const label = selectedDirectory || "Downloads / MediaDock (default)";
    outputDirectory.textContent = label;
    outputDirectory.title = label;
  }

  function detectBrowserProfile() {
    const ua = navigator.userAgent || "";
    if (/Edg\//i.test(ua)) return "edge";
    if (/OPR\//i.test(ua)) return "opera";
    if (/Vivaldi/i.test(ua)) return "vivaldi";
    return "chrome";
  }

  function browserLabel(value) {
    return ({ chrome: "Google Chrome", edge: "Microsoft Edge", brave: "Brave", vivaldi: "Vivaldi", opera: "Opera", chromium: "Chromium" })[value] || value;
  }

  async function load() {
    const detectedProfile = detectBrowserProfile();
    const values = await chrome.storage.local.get({ routeMediaDownloads: true, useBrowserCookies: false, browserForCookies: detectedProfile, browserForCookiesManuallySet: false, outputDirectory: "" });
    routeMediaDownloads.checked = Boolean(values.routeMediaDownloads);
    useCookies.checked = Boolean(values.useBrowserCookies);
    const selectedProfile = values.browserForCookiesManuallySet ? values.browserForCookies : detectedProfile;
    browserForCookies.value = selectedProfile || "chrome";
    if (!values.browserForCookiesManuallySet) {
      await chrome.storage.local.set({ browserForCookies: browserForCookies.value });
    }
    if (browserProfileHint) browserProfileHint.textContent = `This browser appears to be ${browserLabel(detectedProfile)}. Use the matching profile where you are signed in.`;
    browserForCookies.disabled = !useCookies.checked;
    selectedDirectory = values.outputDirectory || "";
    renderDirectory();
  }

  useCookies.addEventListener("change", () => { browserForCookies.disabled = !useCookies.checked; });

  chooseFolderButton.addEventListener("click", async () => {
    chooseFolderButton.disabled = true;
    chooseFolderButton.textContent = "Opening folder picker…";
    folderStatus.textContent = "";
    try {
      const response = await chrome.runtime.sendMessage({ type: "MEDIADOCK_CHOOSE_OUTPUT_DIR" });
      if (!response?.ok) {
        const reason = response?.error || "The local helper did not return a folder.";
        throw new Error(`Folder selection failed: ${reason} Close the browser, run the updated installer, and try again.`);
      }
      if (response.cancelled) {
        folderStatus.textContent = "No folder change made.";
      } else {
        selectedDirectory = response.outputDirectory || "";
        renderDirectory();
        folderStatus.textContent = "Download folder updated.";
      }
    } catch (error) {
      folderStatus.textContent = error.message || "Folder selection failed. Run the updated Windows installer and try again.";
    } finally {
      chooseFolderButton.disabled = false;
      chooseFolderButton.textContent = "Choose folder";
    }
  });

  resetFolderButton.addEventListener("click", async () => {
    selectedDirectory = "";
    renderDirectory();
    try {
      await chrome.storage.local.set({ outputDirectory: "" });
      folderStatus.textContent = "Default folder restored.";
    } catch (error) {
      folderStatus.textContent = `Could not reset folder: ${error.message}`;
    }
  });

  saveButton.addEventListener("click", async () => {
    saveButton.disabled = true;
    try {
      await chrome.storage.local.set({
        routeMediaDownloads: routeMediaDownloads.checked,
        useBrowserCookies: useCookies.checked,
        browserForCookies: browserForCookies.value,
        browserForCookiesManuallySet: true,
        outputDirectory: selectedDirectory
      });
      saveStatus.textContent = "Settings saved.";
    } catch (error) {
      saveStatus.textContent = `Could not save settings: ${error.message}`;
    } finally {
      saveButton.disabled = false;
    }
  });

  load().catch(error => { saveStatus.textContent = `Could not load settings: ${error.message}`; });
})();
