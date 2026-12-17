/* Deck Lab Scanner — Offline Service Worker.
 * Precaches the app shell and self-hosted onnxruntime-web WASM assets in
 * SHELL_CACHE so scanning and ManaBox CSV export work 100% offline after first open.
 * Model & lookup caches (decklab-scanner-pwa-*) are owned by worker.js and left intact. */
"use strict";

const SHELL_CACHE = "decklab-scanner-shell-v2";
const SHELL_FILES = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./spike.css",
  "./live-shim.js",
  "./app.js",
  "./audit-engine.js",
  "./audit-ui.js",
  "./worker.js",
  "./vendor/camera-stream.js",
  "./vendor/collection-scan-outline.js",
  "./vendor/collection-scan-quality.js",
  "./vendor/collection-scan-cues.js",
  "./vendor/collection-scan-live.js",
  "./vendor/collection-scan-camera.css",
  "./assets/manifest.json",
];

function isImmutableAsset(pathname) {
  return pathname.includes("/assets/ort/")
    || pathname.includes("/assets/models/")
    || pathname.endsWith(".gz");
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    await cache.addAll(SHELL_FILES);
    try {
      const resp = await cache.match("./assets/manifest.json");
      if (resp && resp.ok) {
        const manifest = await resp.json();
        const ortFiles = Object.values(manifest?.ort?.files || {})
          .map((entry) => (entry?.path ? `./${entry.path}` : null))
          .filter(Boolean);
        if (ortFiles.length) await cache.addAll(ortFiles);
      }
    } catch (_) {
      /* --skip-models builds or partial installs still succeed cleanly. */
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
  try {
    const resp = await fetch(request, { cache: "no-cache" });
    if (resp && resp.ok) {
      cache.put(request, resp.clone()).catch(() => {});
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

self.addEventListener("message", (event) => {
  if (event.data?.type === "CLEAR_SHELL_CACHE") {
    event.waitUntil(caches.delete(SHELL_CACHE));
  }
});
