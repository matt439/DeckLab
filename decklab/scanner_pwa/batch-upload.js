/* Deck Lab Scanner — Pure ES module NAS Batch Upload client & settings UI controller.
 * Zero external dependencies, Node.js-testable: CORS fetch() upload with Bearer auth,
 * mixed-content protection, printable-ASCII header safety, and device-local settings. */

export const NAS_SETTINGS_STORAGE_KEY = "decklab-scanner-pwa-nas-v1";
export const DEFAULT_UPLOAD_TIMEOUT_MS = 90000;
export const DEFAULT_TEST_TIMEOUT_MS = 10000;

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

export function normalizeNasSettings(raw) {
  return {
    url: String(raw?.url || "").trim(),
    token: String(raw?.token || "").trim(),
    autoClear: Boolean(raw?.autoClear),
  };
}

export function validateNasUrl(rawUrl, pageProtocol = "") {
  const trimmed = String(rawUrl || "").trim();
  if (!trimmed) return { ok: false, url: "", error: "Enter your NAS upload URL." };
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch (_) {
    return { ok: false, url: "", error: "Enter a valid http:// or https:// URL." };
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { ok: false, url: "", error: "NAS URL must start with https:// or http://." };
  }
  const hostname = parsed.hostname.toLowerCase();
  if (pageProtocol === "https:" && parsed.protocol === "http:" && !LOOPBACK_HOSTS.has(hostname)) {
    return {
      ok: false,
      url: "",
      error: "HTTPS scanner requires an https:// NAS URL (browsers block plain http:// LAN uploads).",
    };
  }
  parsed.hash = "";
  parsed.search = "";
  const cleanPath = parsed.pathname.replace(/\/+$/, "");
  const normalized = `${parsed.origin}${cleanPath}`;
  return { ok: true, url: normalized, error: "" };
}

export function validateNasToken(rawToken) {
  const token = String(rawToken || "").trim();
  if (!token) return { ok: true, token: "", error: "" };
  if (!/^[\x20-\x7E]+$/.test(token)) {
    return { ok: false, token: "", error: "Upload token must contain only standard ASCII characters." };
  }
  return { ok: true, token, error: "" };
}

export function resolveNasEndpoints(rawUrl) {
  const parsed = new URL(String(rawUrl || "").trim());
  parsed.hash = "";
  parsed.search = "";
  const cleanPath = parsed.pathname.replace(/\/+$/, "");
  if (cleanPath.endsWith("/upload")) {
    const base = cleanPath.slice(0, -"/upload".length);
    return {
      uploadUrl: `${parsed.origin}${cleanPath}`,
      healthUrl: `${parsed.origin}${base}/health`,
    };
  }
  return {
    uploadUrl: `${parsed.origin}${cleanPath}/upload`,
    healthUrl: `${parsed.origin}${cleanPath}/health`,
  };
}

export function sanitizeHeaderValue(value, maxLen = 120) {
  return String(value || "")
    .replace(/[^\x20-\x7E]+/g, "")
    .trim()
    .slice(0, maxLen);
}

export function formatByteSize(bytes) {
  const n = Math.max(0, Number(bytes) || 0);
  if (n < 1024) return `${Math.round(n)} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function defaultStorage() {
  try {
    return typeof localStorage !== "undefined" ? localStorage : null;
  } catch (_) {
    return null;
  }
}

export function loadNasSettings(storage = defaultStorage()) {
  try {
    const raw = storage?.getItem?.(NAS_SETTINGS_STORAGE_KEY);
    if (!raw) return normalizeNasSettings(null);
    return normalizeNasSettings(JSON.parse(raw));
  } catch (_) {
    return normalizeNasSettings(null);
  }
}

export function saveNasSettings(storage = defaultStorage(), settings = {}) {
  const normalized = normalizeNasSettings(settings);
  let saved = false;
  try {
    if (typeof storage?.setItem === "function") {
      storage.setItem(NAS_SETTINGS_STORAGE_KEY, JSON.stringify(normalized));
      saved = true;
    }
  } catch (_) {
    saved = false;
  }
  return { ...normalized, _saved: saved };
}

export function clearNasSettings(storage = defaultStorage()) {
  try {
    storage?.removeItem?.(NAS_SETTINGS_STORAGE_KEY);
  } catch (_) {
    /* Ignore storage errors. */
  }
  return normalizeNasSettings(null);
}

async function parseJsonSafe(resp) {
  try {
    return await resp.json();
  } catch (_) {
    return null;
  }
}

function makeAbortTimer(timeoutMs) {
  if (typeof AbortController !== "function" || !(timeoutMs > 0)) {
    return { signal: undefined, cancel: () => {} };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return { signal: controller.signal, cancel: () => clearTimeout(timer) };
}

export async function testNasConnection(settings, {
  fetchImpl = globalThis.fetch,
  pageProtocol = "",
  timeoutMs = DEFAULT_TEST_TIMEOUT_MS,
} = {}) {
  const urlCheck = validateNasUrl(settings?.url, pageProtocol);
  if (!urlCheck.ok) return { ok: false, message: urlCheck.error, status: 0, data: null };
  const tokenCheck = validateNasToken(settings?.token);
  if (!tokenCheck.ok) return { ok: false, message: tokenCheck.error, status: 0, data: null };
  if (typeof fetchImpl !== "function") {
    return { ok: false, message: "Fetch API unavailable in this browser.", status: 0, data: null };
  }
  const { healthUrl } = resolveNasEndpoints(urlCheck.url);
  const headers = {};
  if (tokenCheck.token) headers.Authorization = `Bearer ${tokenCheck.token}`;
  const { signal, cancel } = makeAbortTimer(timeoutMs);
  try {
    const resp = await fetchImpl(healthUrl, {
      method: "GET",
      mode: "cors",
      credentials: "omit",
      cache: "no-store",
      headers,
      signal,
    });
    const data = await parseJsonSafe(resp);
    if (resp.status === 401 || resp.status === 403) {
      return { ok: false, status: resp.status, data, message: "Unauthorized — check your NAS upload token." };
    }
    if (!resp.ok) {
      return { ok: false, status: resp.status, data, message: data?.error || `NAS returned HTTP ${resp.status}.` };
    }
    if (!data || data.ok !== true || data.app !== "decklab-batch-receiver") {
      return {
        ok: false,
        status: resp.status,
        data,
        message: "Unexpected response — URL did not return a Deck Lab receiver JSON health check.",
      };
    }
    if (data.auth_required && !data.authenticated) {
      return { ok: false, status: resp.status, data, message: "NAS requires an upload token — enter it above." };
    }
    return { ok: true, status: resp.status, data, message: "Connected to NAS receiver ✓" };
  } catch (err) {
    if (err?.name === "AbortError") {
      return { ok: false, status: 0, data: null, message: "NAS connection timed out." };
    }
    return {
      ok: false,
      status: 0,
      data: null,
      message: "Could not reach NAS — check HTTPS URL, tunnel/proxy, and CORS.",
    };
  } finally {
    cancel();
  }
}

export async function uploadBatchBundle({
  bytes,
  filename,
  label = "",
  settings,
  fetchImpl = globalThis.fetch,
  pageProtocol = "",
  timeoutMs = DEFAULT_UPLOAD_TIMEOUT_MS,
  onLine = true,
} = {}) {
  if (onLine === false) {
    return {
      ok: false,
      status: 0,
      data: null,
      message: "Offline — scans kept locally. Export (.zip) or retry on Wi-Fi.",
    };
  }
  const urlCheck = validateNasUrl(settings?.url, pageProtocol);
  if (!urlCheck.ok) return { ok: false, status: 0, data: null, message: urlCheck.error };
  const tokenCheck = validateNasToken(settings?.token);
  if (!tokenCheck.ok) return { ok: false, status: 0, data: null, message: tokenCheck.error };
  if (!(bytes?.length > 0)) {
    return { ok: false, status: 0, data: null, message: "No scan batch to upload." };
  }
  if (typeof fetchImpl !== "function") {
    return { ok: false, status: 0, data: null, message: "Fetch API unavailable in this browser." };
  }

  const { uploadUrl } = resolveNasEndpoints(urlCheck.url);
  const safeName = sanitizeHeaderValue(filename, 120) || "decklab-batch.zip";
  const safeLabel = sanitizeHeaderValue(label, 120);
  const headers = {
    "Content-Type": "application/zip",
    "X-DeckLab-Filename": safeName,
  };
  if (safeLabel) headers["X-DeckLab-Label"] = safeLabel;
  if (tokenCheck.token) headers.Authorization = `Bearer ${tokenCheck.token}`;

  const { signal, cancel } = makeAbortTimer(timeoutMs);
  try {
    const resp = await fetchImpl(uploadUrl, {
      method: "POST",
      mode: "cors",
      credentials: "omit",
      headers,
      body: bytes,
      signal,
    });
    const data = await parseJsonSafe(resp);
    if (resp.ok) {
      if (!data || data.ok !== true || typeof data.saved_as !== "string" || !data.saved_as.trim()) {
        return {
          ok: false,
          status: resp.status,
          data,
          message: "Unexpected HTTP 2xx response (not a confirmed receiver JSON receipt) — scans kept locally.",
        };
      }
      const savedAs = data.saved_as.trim();
      const sentBytes = Number.isFinite(data.bytes) ? data.bytes : bytes.length;
      return {
        ok: true,
        status: resp.status,
        savedAs,
        bytes: sentBytes,
        data,
        message: `Sent ${savedAs} (${formatByteSize(sentBytes)})`,
      };
    }
    if (resp.status === 401 || resp.status === 403) {
      return {
        ok: false,
        status: resp.status,
        data,
        message: `NAS rejected upload token (HTTP ${resp.status}) — check NAS settings.`,
      };
    }
    if (resp.status === 413) {
      return {
        ok: false,
        status: resp.status,
        data,
        message: "Batch exceeds NAS size limit (HTTP 413) — use Export Batch (.zip).",
      };
    }
    return {
      ok: false,
      status: resp.status,
      data,
      message: data?.error || `NAS upload failed (HTTP ${resp.status}).`,
    };
  } catch (err) {
    if (err?.name === "AbortError") {
      return { ok: false, status: 0, data: null, message: "NAS upload timed out — scans kept locally." };
    }
    return {
      ok: false,
      status: 0,
      data: null,
      message: "Could not reach NAS (check HTTPS URL and CORS/tunnel) — scans kept locally.",
    };
  } finally {
    cancel();
  }
}

export function createNasUploadUi({
  ui,
  getBundle,
  onUploadedClear,
  showToast,
  storage = defaultStorage(),
  pageProtocol = "",
  fetchImpl = undefined,
}) {
  let settings = loadNasSettings(storage);
  let uploading = false;
  let lastExportable = false;

  const setStatus = (text, tone = "muted") => {
    if (!ui.nasStatus) return;
    ui.nasStatus.textContent = text || "";
    ui.nasStatus.className = `mono-sm ${tone}`;
  };

  const isConfigured = () => Boolean(settings.url);

  const readDraft = () => normalizeNasSettings({
    url: ui.nasUrlInput ? ui.nasUrlInput.value : settings.url,
    token: ui.nasTokenInput ? ui.nasTokenInput.value : settings.token,
    autoClear: ui.nasAutoclearInput ? ui.nasAutoclearInput.checked : settings.autoClear,
  });

  const populateInputs = () => {
    if (ui.nasUrlInput) ui.nasUrlInput.value = settings.url;
    if (ui.nasTokenInput) ui.nasTokenInput.value = settings.token;
    if (ui.nasAutoclearInput) ui.nasAutoclearInput.checked = Boolean(settings.autoClear);
  };

  const syncButtons = (hasExportable = lastExportable) => {
    lastExportable = Boolean(hasExportable);
    const configured = isConfigured();
    if (ui.nasSettingsBtn) {
      ui.nasSettingsBtn.classList?.toggle?.("is-configured", configured);
    }
    if (ui.uploadBatchBtn) {
      ui.uploadBatchBtn.classList?.toggle?.("btn-primary", configured);
      ui.uploadBatchBtn.textContent = uploading ? "Sending…" : "Send to NAS";
      ui.uploadBatchBtn.disabled = uploading || !lastExportable;
    }
    if (ui.exportBatchBtn) {
      ui.exportBatchBtn.classList?.toggle?.("btn-primary", !configured);
    }
  };

  const openSettings = () => {
    if (ui.nasSettingsPanel) ui.nasSettingsPanel.hidden = false;
    ui.nasSettingsBtn?.setAttribute("aria-expanded", "true");
    ui.nasUrlInput?.focus?.();
  };

  const closeSettings = () => {
    if (ui.nasSettingsPanel) ui.nasSettingsPanel.hidden = true;
    ui.nasSettingsBtn?.setAttribute("aria-expanded", "false");
  };

  const sendCurrentBatch = async () => {
    if (uploading) return { ok: false, skipped: true };
    if (!isConfigured()) {
      openSettings();
      showToast?.("Set your NAS upload URL first");
      return { ok: false, skipped: true };
    }
    uploading = true;
    syncButtons();
    try {
      const bundle = await getBundle?.();
      if (!bundle?.bytes?.length) {
        showToast?.("No scan batch to upload");
        return { ok: false, skipped: true };
      }
      const res = await uploadBatchBundle({
        bytes: bundle.bytes,
        filename: bundle.filename,
        label: bundle.label || "",
        settings,
        fetchImpl: fetchImpl || globalThis.fetch,
        pageProtocol,
        onLine: typeof navigator === "undefined" ? true : navigator.onLine !== false,
      });
      if (res.ok) {
        setStatus(res.message, "nas-status-ok");
        showToast?.(res.message);
        if (settings.autoClear) {
          try {
            await onUploadedClear?.(bundle.snapshot || null);
          } catch (clearErr) {
            const warnMsg = `Uploaded to NAS, but failed to clear local session: ${clearErr?.message || clearErr}`;
            setStatus(warnMsg, "nas-status-err");
            showToast?.(warnMsg);
          }
        }
      } else {
        setStatus(res.message, "nas-status-err");
        showToast?.(res.message);
      }
      return res;
    } catch (err) {
      const msg = `NAS upload failed: ${err?.message || err}`;
      setStatus(msg, "nas-status-err");
      showToast?.(msg);
      return { ok: false, message: msg };
    } finally {
      uploading = false;
      syncButtons();
    }
  };

  populateInputs();
  syncButtons(false);

  ui.nasSettingsBtn?.addEventListener("click", () => {
    if (ui.nasSettingsPanel?.hidden) {
      populateInputs();
      openSettings();
    } else {
      closeSettings();
    }
  });

  ui.nasSaveBtn?.addEventListener("click", () => {
    const draft = readDraft();
    const urlCheck = validateNasUrl(draft.url, pageProtocol);
    if (!urlCheck.ok) { setStatus(urlCheck.error, "nas-status-err"); return; }
    const tokenCheck = validateNasToken(draft.token);
    if (!tokenCheck.ok) { setStatus(tokenCheck.error, "nas-status-err"); return; }
    const saved = saveNasSettings(storage, { url: urlCheck.url, token: tokenCheck.token, autoClear: draft.autoClear });
    const persisted = saved._saved !== false;
    settings = normalizeNasSettings(saved);
    populateInputs();
    if (!persisted) {
      setStatus("Could not save NAS settings to device storage (quota exceeded or blocked).", "nas-status-err");
      syncButtons();
      showToast?.("Could not save NAS settings");
      return;
    }
    setStatus("Saved NAS upload settings.", "nas-status-ok");
    syncButtons();
    closeSettings();
    showToast?.("Saved NAS upload settings");
  });

  ui.nasTestBtn?.addEventListener("click", async () => {
    const draft = readDraft();
    if (ui.nasTestBtn) ui.nasTestBtn.disabled = true;
    setStatus("Testing connection…", "muted");
    try {
      const res = await testNasConnection(draft, {
        fetchImpl: fetchImpl || globalThis.fetch,
        pageProtocol,
      });
      setStatus(res.message, res.ok ? "nas-status-ok" : "nas-status-err");
    } finally {
      if (ui.nasTestBtn) ui.nasTestBtn.disabled = false;
    }
  });

  ui.nasClearBtn?.addEventListener("click", () => {
    settings = clearNasSettings(storage);
    populateInputs();
    setStatus("Cleared NAS settings.", "muted");
    syncButtons();
    showToast?.("Cleared NAS settings");
  });

  ui.uploadBatchBtn?.addEventListener("click", () => { sendCurrentBatch(); });

  return {
    isConfigured,
    isUploading: () => uploading,
    openSettings,
    closeSettings,
    syncButtons,
    sendCurrentBatch,
  };
}
