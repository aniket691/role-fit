/** Bridge to the CareerPilot Chrome extension (content script on localhost). */

export type FillKickoff = {
  token: string;
  jobUrl: string;
  sessionId: string;
  apiBase?: string;
};

function preferredApiBase() {
  // Extension service worker talks to the API directly (more reliable than Vite proxy).
  return "http://127.0.0.1:8000";
}

export function detectExtension(timeoutMs = 1500): Promise<boolean> {
  return new Promise((resolve) => {
    let done = false;
    const finish = (value: boolean) => {
      if (done) return;
      done = true;
      window.removeEventListener("message", onMessage);
      resolve(value);
    };
    const onMessage = (event: MessageEvent) => {
      if (event.data?.source === "careerpilot-extension" && event.data?.type === "PONG") {
        finish(true);
      }
      if (event.data?.source === "careerpilot-extension" && event.data?.type === "FILL_ACK") {
        finish(true);
      }
    };
    window.addEventListener("message", onMessage);
    window.postMessage({ source: "careerpilot", type: "PING" }, "*");
    // Second ping in case the content script was still injecting.
    window.setTimeout(() => {
      window.postMessage({ source: "careerpilot", type: "PING" }, "*");
    }, 250);
    window.setTimeout(() => finish(false), timeoutMs);
  });
}

export function waitForFillAck(timeoutMs = 2500): Promise<boolean> {
  return new Promise((resolve) => {
    let done = false;
    const finish = (value: boolean) => {
      if (done) return;
      done = true;
      window.removeEventListener("message", onMessage);
      resolve(value);
    };
    const onMessage = (event: MessageEvent) => {
      if (event.data?.source === "careerpilot-extension" && event.data?.type === "FILL_ACK") {
        finish(Boolean(event.data.ok));
      }
    };
    window.addEventListener("message", onMessage);
    window.setTimeout(() => finish(false), timeoutMs);
  });
}

export function startExtensionFill(payload: FillKickoff) {
  const apiBase = payload.apiBase || preferredApiBase();
  window.postMessage(
    {
      source: "careerpilot",
      type: "START_FILL",
      token: payload.token,
      jobUrl: payload.jobUrl,
      sessionId: payload.sessionId,
      apiBase,
    },
    "*",
  );
}

export { preferredApiBase };
