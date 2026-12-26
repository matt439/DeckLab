/* Deck Lab Scanner — Offline Service Worker.
 * Precaches the app shell, icons, and self-hosted onnxruntime-web WASM assets in
 * SHELL_CACHE so scanning and ManaBox CSV export work 100% offline after first open.
 * Model & lookup caches (decklab-scanner-pwa-*) are owned by worker.js and left intact. */
"use strict";

const SHELL_CACHE = "decklab-scanner-shell-v13";
const SHELL_FILES = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./icons/apple-touch-icon.png",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./scanner.css",
  "./audit.css",
  "./geometry.js",
  "./live-feedback.js",
  "./session-ui.js",
  "./result-ui.js",
  "./app.js",
  "./batch-export.js",
  "./batch-upload.js",
  "./audit-engine.js",
  "./audit-ui.js",
  "./worker.js",
  "./worker/absence.js",
  "./worker/ctc.js",
  "./worker/footer.js",
  "./worker/ranker.js",
  "./camera/shim.js",
  "./camera/stream.js",
  "./camera/outline-geom.js",
  "./camera/outline.js",
  "./camera/quality.js",
  "./camera/cues.js",
  "./camera/detector.js",
  "./camera/live-controls.js",
  "./camera/live.js",
  "./camera/camera.css",
  "./camera/controls.css",
  "./camera/cues.css",
  "./assets/manifest.json",
];

function resolveManifestOrtFiles(manifest) {
  return Object.values(manifest?.ort?.files || {})
    .map((entry) => (entry?.path ? `./${entry.path}` : null))
    .filter(Boolean);
}

function isImmutableAsset(pathname) {
  return pathname.includes("/assets/ort/")
    || pathname.includes("/assets/models/")
    || pathname.endsWith(".gz");
}

function isExpectedResponse(urlStr, resp) {
  if (!resp || !resp.ok) return false;
  const ct = String(resp.headers?.get?.("Content-Type") || "").split(";")[0].trim().toLowerCase();
  if (!ct) return true;
  const path = String(urlStr || "").split(/[?#]/, 1)[0].toLowerCase();
  if (path.endsWith("/assets/manifest.json")) return ct.includes("json");
  if (path.endsWith("/") || path.endsWith(".html")) return ct.includes("html");
  return ct !== "text/html";
}

function isValidManifest(manifest) {
  return Boolean(manifest && typeof manifest === "object" && manifest.schema === 1);
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    const reqs = SHELL_FILES.map((rel) => new Request(rel, { cache: "reload" }));
    await cache.addAll(reqs);
    const resp = await cache.match("./assets/manifest.json");
    if (resp && resp.ok) {
      let ortFiles = [];
      try {
        const parsed = await resp.json();
        ortFiles = isValidManifest(parsed) ? resolveManifestOrtFiles(parsed) : [];
      } catch (_) {
        ortFiles = [];
      }
      if (ortFiles.length) await cache.addAll(ortFiles.map((rel) => new Request(rel, { cache: "reload" })));
    }
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(
      names
        .filter((name) => name.startsWith("decklab-scanner-shell-") && name !== SHELL_CACHE)
        .map((name) => caches.delete(name)),
    );
    await self.clients.claim();
  })());
});

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  const resp = await fetch(request);
  if (resp && resp.ok && new URL(request.url).pathname.includes("/assets/ort/")) {
    const cache = await caches.open(SHELL_CACHE);
    cache.put(request, resp.clone()).catch(() => {});
  }
  return resp;
}

async function networkFirst(request, isNavigate) {
  const cache = await caches.open(SHELL_CACHE);
  const reqUrl = typeof request === "string" ? request : (request?.url || "");
  try {
    const resp = await fetch(request, { cache: "no-cache" });
    if (resp && resp.ok && (isNavigate || isExpectedResponse(reqUrl, resp))) {
      cache.put(request, resp.clone()).catch(() => {});
      return resp;
    }
    const cached = await cache.match(request);
    if (cached) return cached;
    if (isNavigate) {
      const shell = await cache.match("./index.html");
      if (shell) return shell;
    }
    if (resp && resp.ok && !isNavigate && !isExpectedResponse(reqUrl, resp)) {
      throw new Error("Unexpected response type for shell asset.");
    }
    return resp;
  } catch (_) {
    const cached = await cache.match(request);
    if (cached) return cached;
    if (isNavigate) {
      const shell = await cache.match("./index.html");
      if (shell) return shell;
    }
    throw new Error("Offline and resource not cached.");
  }
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (isImmutableAsset(url.pathname)) {
    event.respondWith(cacheFirst(req));
    return;
  }
  event.respondWith(networkFirst(req, req.mode === "navigate"));
});

async function refreshShellCache() {
  const baseHref = self.location?.href || "http://localhost/";
  const keepUrls = new Set();
  const entries = await Promise.all(SHELL_FILES.map(async (rel) => {
    const resp = await fetch(rel, { cache: "reload" });
    if (!resp || !resp.ok) throw new Error(`HTTP ${resp?.status || 0} refreshing ${rel}`);
    if (!isExpectedResponse(rel, resp)) throw new Error(`Unexpected Content-Type refreshing ${rel}`);
    keepUrls.add(new URL(rel, baseHref).href);
    return [rel, resp];
  }));
  const manifestEntry = entries.find(([rel]) => rel === "./assets/manifest.json");
  let manifest = null;
  if (manifestEntry) {
    manifest = await manifestEntry[1].clone().json();
    if (!isValidManifest(manifest)) throw new Error("Invalid manifest schema refreshing shell cache.");
  }
  const ortRels = resolveManifestOrtFiles(manifest);
  const ortEntries = await Promise.all(ortRels.map(async (rel) => {
    const resp = await fetch(rel, { cache: "reload" });
    if (!resp || !resp.ok) throw new Error(`HTTP ${resp?.status || 0} refreshing ${rel}`);
    if (!isExpectedResponse(rel, resp)) throw new Error(`Unexpected Content-Type refreshing ${rel}`);
    keepUrls.add(new URL(rel, baseHref).href);
    return [rel, resp];
  }));
  const allEntries = [...entries, ...ortEntries];
  const cache = await caches.open(SHELL_CACHE);
  await Promise.all(allEntries.map(([rel, resp]) => cache.put(rel, resp)));
  if (typeof cache.keys === "function") {
    const keys = await cache.keys();
    await Promise.all(
      keys
        .filter((req) => !keepUrls.has(new URL(req.url, baseHref).href))
        .map((req) => cache.delete(req)),
    );
  }
  return { refreshed: allEntries.length, cacheName: SHELL_CACHE };
}

self.addEventListener("message", (event) => {
  if (event.data?.type !== "REFRESH_SHELL_CACHE") return;
  const port = event.ports?.[0] || null;
  event.waitUntil(
    refreshShellCache()
      .then((result) => {
        port?.postMessage({ ok: true, ...result });
      })
      .catch((error) => {
        port?.postMessage({ ok: false, error: String(error?.message || error) });
      }),
  );
});
