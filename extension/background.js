async function fetchFillPayload(apiBase, token) {
  const candidates = [
    String(apiBase || "").replace(/\/$/, ""),
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:8002",
    "http://localhost:8002",
  ].filter((item, index, all) => item && all.indexOf(item) === index);

  let lastError = null;
  for (const base of candidates) {
    try {
      const url = `${base}/api/apply-sessions/fill?token=${encodeURIComponent(token)}`;
      const response = await fetch(url, { method: "GET" });
      if (!response.ok) {
        const text = await response.text();
        lastError = new Error(text || `Fill fetch failed (${response.status})`);
        continue;
      }
      return { payload: await response.json(), apiBase: base };
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error("Could not reach CareerPilot API");
}

async function reportFilled(apiBase, token, sessionId, report) {
  const base = String(apiBase || "").replace(/\/$/, "");
  await fetch(`${base}/api/apply-sessions/filled`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      token,
      session_id: sessionId,
      filled_fields: report.filled_fields || [],
      skipped_fields: report.skipped_fields || [],
      unmapped_fields: report.unmapped_fields || [],
      notes: report.notes || "",
    }),
  });
}

/** Deliver fill payload without waiting for a content-script reply (avoids port-closed errors). */
async function runFillOnTab(tabId, payload) {
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ["contentScript.js"],
    });
  } catch {
    // Already injected or restricted page — still try messaging.
  }

  return new Promise((resolve) => {
    try {
      chrome.tabs.sendMessage(tabId, { type: "RUN_FILL", payload }, () => {
        void chrome.runtime.lastError;
        resolve({ ok: true });
      });
    } catch (error) {
      resolve({ ok: false, error: error instanceof Error ? error.message : String(error) });
    }
  });
}

async function showPromptOnTab(tabId) {
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ["contentScript.js"],
    });
  } catch {
    /* ignore */
  }
  return new Promise((resolve) => {
    chrome.tabs.sendMessage(tabId, { type: "SHOW_AUTOFILL_PROMPT" }, () => {
      void chrome.runtime.lastError;
      resolve({ ok: true });
    });
  });
}

function reply(sendResponse, payload) {
  try {
    sendResponse(payload);
  } catch {
    // Popup may have closed.
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "START_FILL") {
    (async () => {
      try {
        const { payload, apiBase } = await fetchFillPayload(message.apiBase, message.token);
        payload._token = message.token;
        payload._apiBase = apiBase;
        await chrome.storage.local.set({
          lastFillSession: {
            token: message.token,
            apiBase,
            sessionId: message.sessionId || payload.session_id,
            jobUrl: message.jobUrl || payload.job?.url || "",
            company: payload.job?.company || "",
            title: payload.job?.title || "",
            at: new Date().toISOString(),
          },
        });
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            company: payload.job?.company || "",
            title: payload.job?.title || "",
            status: "opening",
          },
        });
        const tab = await chrome.tabs.create({ url: message.jobUrl, active: true });
        reply(sendResponse, { ok: true });
        const listener = (tabId, info) => {
          if (tabId !== tab.id || info.status !== "complete") return;
          chrome.tabs.onUpdated.removeListener(listener);
          // Do not auto-fill empty LinkedIn job pages — show in-page Autofill popup instead.
          setTimeout(() => {
            showPromptOnTab(tab.id);
          }, 800);
        };
        chrome.tabs.onUpdated.addListener(listener);
      } catch (error) {
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            status: "error",
            error: error instanceof Error ? error.message : String(error),
          },
        });
        reply(sendResponse, {
          ok: false,
          error: error instanceof Error ? error.message : String(error),
        });
      }
    })();
    return true;
  }

  if (message?.type === "REQUEST_FILL_PAYLOAD") {
    (async () => {
      try {
        const stored = await chrome.storage.local.get(["lastFillSession"]);
        const session = stored.lastFillSession;
        if (!session?.token) {
          reply(sendResponse, {
            ok: false,
            error: "No confirmed Apply session. Start from CareerPilot → Apply first.",
          });
          return;
        }
        const { payload, apiBase } = await fetchFillPayload(session.apiBase, session.token);
        payload._token = session.token;
        payload._apiBase = apiBase;
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            company: payload.job?.company || session.company || "",
            title: payload.job?.title || session.title || "",
            status: "ready",
          },
        });
        reply(sendResponse, {
          ok: true,
          payload,
          token: session.token,
          apiBase,
        });
      } catch (error) {
        reply(sendResponse, {
          ok: false,
          error: error instanceof Error ? error.message : String(error),
        });
      }
    })();
    return true;
  }

  if (message?.type === "FILL_ACTIVE_TAB") {
    (async () => {
      try {
        const stored = await chrome.storage.local.get(["lastFillSession"]);
        const session = stored.lastFillSession;
        if (!session?.token) {
          reply(sendResponse, {
            ok: false,
            error: "No confirmed Apply session. Start from CareerPilot → Apply first.",
          });
          return;
        }
        const { payload, apiBase } = await fetchFillPayload(session.apiBase, session.token);
        payload._token = session.token;
        payload._apiBase = apiBase;
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            company: payload.job?.company || session.company || "",
            title: payload.job?.title || session.title || "",
            status: "filling",
          },
        });
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab?.id) {
          reply(sendResponse, { ok: false, error: "No active tab" });
          return;
        }
        if (tab.url && /^(chrome|chrome-extension|edge|about):/i.test(tab.url)) {
          reply(sendResponse, {
            ok: false,
            error: "Switch to the job application form tab (not chrome:// pages), then try again.",
          });
          return;
        }
        reply(sendResponse, { ok: true });
        await runFillOnTab(tab.id, payload);
      } catch (error) {
        reply(sendResponse, {
          ok: false,
          error: error instanceof Error ? error.message : String(error),
        });
      }
    })();
    return true;
  }

  if (message?.type === "FILL_REPORT") {
    (async () => {
      try {
        await reportFilled(message.apiBase, message.token, message.sessionId, message);
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            status: "filled",
            filled: (message.filled_fields || []).length,
            unmapped: (message.unmapped_fields || []).length,
          },
        });
      } catch (error) {
        await chrome.storage.session.set({
          lastFillStatus: {
            at: new Date().toISOString(),
            status: "error",
            error: error instanceof Error ? error.message : String(error),
          },
        });
      }
    })();
    return false;
  }

  return false;
});
