(() => {
if (globalThis.__careerpilotAutofillLoaded) return;
globalThis.__careerpilotAutofillLoaded = true;

const PANEL_ID = "careerpilot-autofill-panel";
const APPLY_SYNONYMS = [
  "easy apply",
  "apply now",
  "apply for this job",
  "apply for job",
  "submit application",
  "start application",
  "apply",
];

const FIELD_SYNONYMS = {
  full_name: ["full name", "legal name", "your name", "applicant name", "name", "candidate name"],
  email: ["email", "e-mail", "email address", "work email"],
  phone: ["phone", "mobile", "telephone", "phone number", "mobile number", "cell"],
  linkedin_url: ["linkedin", "linkedin url", "linkedin profile"],
  portfolio_url: ["portfolio", "website", "personal website", "github", "portfolio url"],
  city: ["city", "town", "current city"],
  country: ["country", "country/region", "nation"],
  salary_expectation: [
    "salary",
    "compensation",
    "expected pay",
    "expected salary",
    "desired salary",
    "pay expectation",
    "salary expectation",
    "current salary",
  ],
  currency: ["currency"],
  work_authorization: [
    "work authorization",
    "authorized to work",
    "legally authorized",
    "work permit",
    "eligible to work",
  ],
  needs_visa_sponsorship: [
    "sponsorship",
    "visa sponsorship",
    "require sponsorship",
    "need sponsorship",
    "will you require",
  ],
  notice_period_days: ["notice period", "notice", "availability", "when can you start", "start date"],
  cover_letter: ["cover letter", "coverletter", "why do you want", "additional information", "message"],
  resume_text: ["resume", "cv", "resume text"],
};

let dismissed = false;
let filling = false;
let scanTimer = null;

function normalize(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function fieldKeyForLabel(label) {
  const n = normalize(label);
  if (!n) return null;
  for (const [key, synonyms] of Object.entries(FIELD_SYNONYMS)) {
    for (const syn of synonyms) {
      if (n === syn || n.includes(syn)) return key;
    }
  }
  return null;
}

function labelForControl(el) {
  if (!el) return "";
  const aria = el.getAttribute("aria-label");
  if (aria) return aria;
  const labelledBy = el.getAttribute("aria-labelledby");
  if (labelledBy) {
    const node = document.getElementById(labelledBy.split(/\s+/)[0]);
    if (node) return node.textContent || "";
  }
  if (el.id) {
    const forLabel = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
    if (forLabel) return forLabel.textContent || "";
  }
  const parentLabel = el.closest("label");
  if (parentLabel) return parentLabel.textContent || "";
  const prev = el.previousElementSibling;
  if (prev && /label|span|div|p|legend/i.test(prev.tagName)) return prev.textContent || "";
  return el.getAttribute("name") || el.getAttribute("placeholder") || el.getAttribute("autocomplete") || "";
}

function setNativeValue(el, value) {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  const descriptor = Object.getOwnPropertyDescriptor(proto, "value");
  if (descriptor && descriptor.set) descriptor.set.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function fillSelect(el, value) {
  const target = normalize(value);
  let matched = false;
  for (const opt of Array.from(el.options || [])) {
    const text = normalize(opt.textContent);
    const val = normalize(opt.value);
    if (text === target || val === target || text.includes(target) || target.includes(text)) {
      el.value = opt.value;
      matched = true;
      break;
    }
  }
  if (!matched && /yes|true|y/.test(target)) {
    for (const opt of Array.from(el.options || [])) {
      if (/yes|true/.test(normalize(opt.textContent))) {
        el.value = opt.value;
        matched = true;
        break;
      }
    }
  }
  if (!matched && /no|false|n/.test(target)) {
    for (const opt of Array.from(el.options || [])) {
      if (/^no\b|false/.test(normalize(opt.textContent))) {
        el.value = opt.value;
        matched = true;
        break;
      }
    }
  }
  if (matched) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  return matched;
}

function collectControls() {
  return Array.from(document.querySelectorAll("input, textarea, select")).filter((el) => {
    if (el.disabled || el.readOnly) return false;
    const type = (el.getAttribute("type") || "").toLowerCase();
    if (["hidden", "submit", "button", "file", "image", "reset", "password"].includes(type)) return false;
    if (el.closest("button[type='submit'], input[type='submit']")) return false;
    return true;
  });
}

function controlLabelText(el) {
  return normalize(
    [el.getAttribute("aria-label"), el.textContent, el.getAttribute("title"), el.getAttribute("data-control-name")]
      .filter(Boolean)
      .join(" "),
  );
}

function isVisible(el) {
  if (!el || !el.getBoundingClientRect) return false;
  const rect = el.getBoundingClientRect();
  if (rect.width < 2 || rect.height < 2) return false;
  const style = window.getComputedStyle(el);
  return style.visibility !== "hidden" && style.display !== "none" && style.opacity !== "0";
}

function isApplyControlText(text) {
  if (!text) return false;
  // Prefer apply synonyms; allow "submit application" as Apply-open, not final-only "submit".
  if (APPLY_SYNONYMS.some((syn) => text === syn || text.startsWith(`${syn} `) || text.includes(` ${syn}`))) {
    // Exclude nav noise like "applications" alone.
    if (text === "applications" || text === "applied") return false;
    return true;
  }
  return false;
}

function findApplyControls() {
  const nodes = Array.from(document.querySelectorAll("a, button, [role='button'], input[type='button']"));
  const matches = [];
  for (const el of nodes) {
    if (!isVisible(el)) continue;
    const text = controlLabelText(el);
    if (!isApplyControlText(text)) continue;
    // Skip our own panel buttons.
    if (el.closest(`#${PANEL_ID}`)) continue;
    matches.push(el);
  }
  // Prefer shorter / more specific Apply controls (Easy Apply over random "Apply" in footer).
  matches.sort((a, b) => controlLabelText(a).length - controlLabelText(b).length);
  return matches;
}

function hasApplicationForm() {
  const controls = collectControls();
  if (controls.length < 2) return false;
  let scored = 0;
  for (const el of controls) {
    const key = fieldKeyForLabel(labelForControl(el)) || fieldKeyForLabel(el.name) || fieldKeyForLabel(el.autocomplete);
    if (key) scored += 1;
  }
  return scored >= 2 || controls.filter((el) => el.tagName === "TEXTAREA" || el.type === "email").length >= 1;
}

function pageLooksLikeJobApplySurface() {
  return findApplyControls().length > 0 || hasApplicationForm();
}

function getSessionMeta() {
  return new Promise((resolve) => {
    chrome.storage.local.get(["lastFillSession"], (data) => {
      resolve(data?.lastFillSession || null);
    });
  });
}

function requestFillPayload() {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage({ type: "REQUEST_FILL_PAYLOAD" }, (response) => {
      if (chrome.runtime.lastError) {
        resolve({ ok: false, error: chrome.runtime.lastError.message });
        return;
      }
      resolve(response || { ok: false, error: "No response from extension" });
    });
  });
}

function ensurePanel() {
  let panel = document.getElementById(PANEL_ID);
  if (panel) return panel;
  panel = document.createElement("div");
  panel.id = PANEL_ID;
  panel.style.cssText =
    "position:fixed;z-index:2147483647;right:16px;bottom:16px;width:320px;background:#0f172a;color:#f8fafc;padding:14px 16px;border-radius:14px;font:13px/1.45 system-ui,sans-serif;box-shadow:0 12px 32px rgba(0,0,0,.4);";
  panel.innerHTML = `
    <div style="font-weight:700;margin-bottom:6px;">CareerPilot Autofill</div>
    <div id="careerpilot-autofill-status" style="opacity:.95;margin-bottom:10px;"></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <button id="careerpilot-autofill-btn" type="button" style="flex:1;background:#3b82f6;color:#fff;border:0;border-radius:8px;padding:8px 12px;font-weight:600;cursor:pointer;">Autofill</button>
      <button id="careerpilot-autofill-dismiss" type="button" style="background:#334155;color:#fff;border:0;border-radius:8px;padding:8px 12px;cursor:pointer;">Dismiss</button>
    </div>
    <a id="careerpilot-autofill-open" href="http://localhost:5173/" target="_blank" rel="noreferrer" style="display:none;margin-top:10px;color:#93c5fd;font-size:12px;">Open CareerPilot</a>
  `;
  document.documentElement.appendChild(panel);
  panel.querySelector("#careerpilot-autofill-dismiss").addEventListener("click", () => {
    dismissed = true;
    panel.remove();
  });
  panel.querySelector("#careerpilot-autofill-btn").addEventListener("click", () => {
    handleAutofillClick();
  });
  return panel;
}

function setPanelState({ status, enableAutofill, showOpenLink }) {
  const panel = ensurePanel();
  const statusEl = panel.querySelector("#careerpilot-autofill-status");
  const btn = panel.querySelector("#careerpilot-autofill-btn");
  const link = panel.querySelector("#careerpilot-autofill-open");
  statusEl.textContent = status;
  btn.disabled = !enableAutofill || filling;
  btn.style.opacity = btn.disabled ? "0.55" : "1";
  btn.style.cursor = btn.disabled ? "default" : "pointer";
  btn.textContent = filling ? "Filling…" : "Autofill";
  link.style.display = showOpenLink ? "inline-block" : "none";
}

function showResultBanner(message, unmapped) {
  setPanelState({
    status:
      message +
      (unmapped?.length
        ? ` Couldn’t map: ${unmapped.join(", ")}. Fill those manually, then submit on the site.`
        : ""),
    enableAutofill: true,
    showOpenLink: false,
  });
}

async function waitForForm(timeoutMs = 4000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (hasApplicationForm()) return true;
    await new Promise((r) => setTimeout(r, 300));
  }
  return hasApplicationForm();
}

async function maybeClickApplyThenFill(payload) {
  if (!hasApplicationForm()) {
    const apply = findApplyControls()[0];
    if (apply) {
      try {
        apply.click();
      } catch {
        /* ignore */
      }
      await waitForForm(4500);
    }
  }
  await runFill(payload);
}

async function handleAutofillClick() {
  if (filling) return;
  filling = true;
  setPanelState({ status: "Loading your confirmed answers…", enableAutofill: false, showOpenLink: false });
  try {
    const response = await requestFillPayload();
    if (!response?.ok || !response.payload) {
      setPanelState({
        status: response?.error || "No confirmed Apply session. Confirm fields in CareerPilot first.",
        enableAutofill: false,
        showOpenLink: true,
      });
      return;
    }
    const payload = response.payload;
    payload._token = response.token || payload._token;
    payload._apiBase = response.apiBase || payload._apiBase;
    setPanelState({ status: "Filling form fields…", enableAutofill: false, showOpenLink: false });
    await maybeClickApplyThenFill(payload);
  } catch (error) {
    setPanelState({
      status: error instanceof Error ? error.message : String(error),
      enableAutofill: true,
      showOpenLink: true,
    });
  } finally {
    filling = false;
  }
}

async function runFill(payload) {
  const answers = payload.answers || {};
  const important = payload.important_fields || Object.keys(FIELD_SYNONYMS);
  const filled = [];
  const skipped = [];
  const seenKeys = new Set();

  for (const el of collectControls()) {
    const label = labelForControl(el);
    const key = fieldKeyForLabel(label) || fieldKeyForLabel(el.name) || fieldKeyForLabel(el.autocomplete);
    if (!key || !(key in answers)) continue;
    const value = answers[key];
    if (value == null || String(value).trim() === "") {
      skipped.push(key);
      continue;
    }
    if (el.tagName === "SELECT") {
      if (fillSelect(el, String(value))) {
        filled.push(key);
        seenKeys.add(key);
      } else skipped.push(key);
    } else if (el.type === "checkbox" || el.type === "radio") {
      const yes = /^(yes|true|y|1)$/i.test(String(value).trim());
      const no = /^(no|false|n|0)$/i.test(String(value).trim());
      const optLabel = normalize(label);
      if ((yes && /yes|true/.test(optLabel)) || (no && /no|false/.test(optLabel)) || (yes && el.type === "checkbox")) {
        el.checked = true;
        el.dispatchEvent(new Event("change", { bubbles: true }));
        filled.push(key);
        seenKeys.add(key);
      }
    } else {
      setNativeValue(el, String(value));
      filled.push(key);
      seenKeys.add(key);
    }
  }

  const unmapped = important.filter((key) => {
    const value = answers[key];
    if (value == null || String(value).trim() === "") return false;
    return !seenKeys.has(key);
  });

  const filledCount = new Set(filled).size;
  showResultBanner(
    filledCount === 0
      ? "No application fields found yet. Open the application form (click the site Apply if needed), then Autofill again."
      : `Filled ${filledCount} field(s). Review everything, then submit on the site yourself.`,
    unmapped.map((key) => (payload.field_labels && payload.field_labels[key]) || key),
  );

  chrome.runtime.sendMessage({
    type: "FILL_REPORT",
    sessionId: payload.session_id,
    token: payload._token,
    apiBase: payload._apiBase,
    filled_fields: [...new Set(filled)],
    skipped_fields: [...new Set(skipped)],
    unmapped_fields: unmapped,
  });
}

async function refreshPrompt() {
  if (dismissed || filling) return;
  if (!pageLooksLikeJobApplySurface()) {
    const existing = document.getElementById(PANEL_ID);
    if (existing) existing.remove();
    return;
  }

  const session = await getSessionMeta();
  if (session?.token) {
    const label = [session.title, session.company].filter(Boolean).join(" · ");
    setPanelState({
      status: label
        ? `Ready for ${label}. Click Autofill to fill this application.`
        : "Ready. Click Autofill to fill this application.",
      enableAutofill: true,
      showOpenLink: false,
    });
  } else {
    setPanelState({
      status: "Apply button detected. Confirm fields in CareerPilot first, then return here.",
      enableAutofill: false,
      showOpenLink: true,
    });
  }
}

function scheduleScan() {
  if (scanTimer) return;
  scanTimer = setTimeout(() => {
    scanTimer = null;
    refreshPrompt();
  }, 400);
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "RUN_FILL" && message.payload) {
    // Prefer showing the prompt; only auto-run if an application form is already visible.
    Promise.resolve()
      .then(async () => {
        if (hasApplicationForm()) {
          await runFill(message.payload);
        } else {
          dismissed = false;
          await refreshPrompt();
        }
      })
      .catch(() => {})
      .finally(() => {
        try {
          sendResponse({ ok: true });
        } catch {
          /* ignore */
        }
      });
    return true;
  }
  if (message?.type === "SHOW_AUTOFILL_PROMPT") {
    dismissed = false;
    refreshPrompt().finally(() => {
      try {
        sendResponse({ ok: true });
      } catch {
        /* ignore */
      }
    });
    return true;
  }
  return false;
});

// Do not auto-fill on load — show Autofill popup instead when Apply/form is detected.
chrome.storage.session.get(["pendingFillPayload"], () => {
  chrome.storage.session.remove("pendingFillPayload");
  refreshPrompt();
});

const observer = new MutationObserver(() => scheduleScan());
observer.observe(document.documentElement, { childList: true, subtree: true });
setInterval(() => refreshPrompt(), 2000);
window.addEventListener("focus", () => refreshPrompt());
})();
