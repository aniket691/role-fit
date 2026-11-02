window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data || data.source !== "careerpilot") return;

  if (data.type === "PING") {
    window.postMessage({ source: "careerpilot-extension", type: "PONG" }, "*");
    return;
  }

  if (data.type === "START_FILL") {
    chrome.runtime.sendMessage(
      {
        type: "START_FILL",
        token: data.token,
        jobUrl: data.jobUrl,
        sessionId: data.sessionId,
        apiBase: data.apiBase,
      },
      (response) => {
        const ok = Boolean(response?.ok) && !chrome.runtime.lastError;
        window.postMessage(
          {
            source: "careerpilot-extension",
            type: "FILL_ACK",
            ok,
            error: response?.error || chrome.runtime.lastError?.message || "",
          },
          "*",
        );
      },
    );
  }
});

// Announce presence as soon as the bridge injects (helps after extension reload).
window.postMessage({ source: "careerpilot-extension", type: "PONG" }, "*");
