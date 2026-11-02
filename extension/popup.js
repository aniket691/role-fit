const statusEl = document.getElementById("status");
const fillBtn = document.getElementById("fillBtn");

function renderStatus() {
  chrome.storage.session.get(["lastFillStatus"], (sessionData) => {
    chrome.storage.local.get(["lastFillSession"], (localData) => {
      const status = sessionData?.lastFillStatus;
      const saved = localData?.lastFillSession;
      if (status?.status === "error") {
        statusEl.textContent = `Error: ${status.error || "unknown"}`;
        return;
      }
      if (status?.status === "filled") {
        statusEl.textContent = `Last fill: ${status.filled || 0} fields filled, ${status.unmapped || 0} unmapped.`;
        return;
      }
      if (status?.status === "opening" || status?.status === "filling") {
        const label = [status.title, status.company].filter(Boolean).join(" · ");
        statusEl.textContent = `Ready: ${label || "session active"}. Open the application form, then Fill this tab.`;
        return;
      }
      if (saved?.token) {
        const label = [saved.title, saved.company].filter(Boolean).join(" · ");
        statusEl.textContent = `Session ready${label ? `: ${label}` : ""}. Open the form page, then Fill this tab.`;
        return;
      }
      statusEl.textContent = "No session yet. In CareerPilot click Apply → Confirm & open posting.";
    });
  });
}

fillBtn.addEventListener("click", () => {
  fillBtn.disabled = true;
  fillBtn.textContent = "Filling…";
  statusEl.textContent = "Sending fill to this tab…";
  chrome.runtime.sendMessage({ type: "FILL_ACTIVE_TAB" }, (response) => {
    fillBtn.disabled = false;
    fillBtn.textContent = "Fill this tab now";
    if (chrome.runtime.lastError) {
      statusEl.textContent = `Extension error: ${chrome.runtime.lastError.message}. Reload the extension on chrome://extensions and try again.`;
      return;
    }
    if (!response?.ok) {
      statusEl.textContent = response?.error || "Fill failed";
      return;
    }
    statusEl.textContent = "Fill sent. Look for the dark CareerPilot banner on the page.";
    renderStatus();
  });
});

renderStatus();
