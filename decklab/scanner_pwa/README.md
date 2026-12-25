# Deck Lab Scanner — Offline Zero-PC Phone PWA

**Deck Lab Scanner** is a self-contained static HTTPS Progressive Web App that runs Deck Lab Scanner's live camera engine (`decklab/scanner_pwa/camera/live.js` + `outline.js` + `quality.js` + `cues.js`) and all 6 local ONNX recognition models (`detector`, `embed`, `search`, `en_PP-OCRv5_rec_mobile`, `code`, `symbol`) directly inside the phone browser via self-hosted `onnxruntime-web` (`WASM 1T`) — with **zero PC**, **zero external CDN runtime requests**, exact printing + foil (`★` vs `•`) recognition, **100% offline support** after first load, lossless 15-column **ManaBox CSV** export, and **ManaBox Collection & Deck Audit Mode**.

## Modes

- **Scan Mode (`app.js`, `batch-export.js`, `batch-upload.js`):** Auto-captures steady cards from the rear camera (or batch-scans saved/camera photos), identifies exact set + collector number + finish (`normal` / `foil` / `etched`), supports inline printing & finish correction, and exports either an **Audit Batch `.zip`** (full `batch.json` scan evidence + perspective-rectified card and bottom-left collector-footer JPEG crops, including failed captures) via **Send to NAS** or the iOS Share Sheet, or ManaBox's exact 15-column CSV.
- **ManaBox Audit Mode (`audit-engine.js`, `audit-ui.js`):** Import a full-collection or single-binder ManaBox CSV export directly on-device, pick any built deck or binder, and live-scan or photo-scan physical cards against your ManaBox list. Highlights matched cards, wrong printings/finishes, missing/extra copies, and cards moved between containers, then syncs back via:
  - **Binders:** Lossless replacement CSV (preserving purchase prices, currencies, conditions, languages, misprint/altered flags, and untouched ManaBox IDs via lossless row merging, with a missing-card confirmation guard before replacing) or extras-only CSV.
  - **Decks:** Interactive checkable fix checklist (copyable as text) and reconciled deck `.txt` export.
  - Supports toggling plain basic lands (`Plains`, `Island`, `Swamp`, `Mountain`, `Forest`) and persists progress locally in `localStorage`.

## Build & Deploy

### Step 1 — Build the static Cloudflare Pages bundle

**Full build (with ONNX models & lookups):** requires Deck Lab's Scryfall card index (`decklab/data/scryfall/index.json.gz`), visual scanner models (`python -m decklab.lib.scan.models install --collector`), and trained set models (`decklab/data/set-model/`):

```powershell
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --data-dir decklab/data
```

**Static dry-run (`--skip-models`):** copies the static PWA shell, icons, and live camera modules and writes a manifest stub without requiring local ONNX models or Scryfall data:

```powershell
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --skip-models
```

Optional build flags:
- `--no-verify-pins` — skip upstream SHA-256 pin verification for custom/test model bundles
- `--ort-version <ver>` / `--ort-cdn-base <url>` — override the pinned `onnxruntime-web` WASM version or fetch base

This creates `dist/scanner-pwa/` containing:
- Static PWA files (`_headers`, `manifest.webmanifest`, `index.html`, `scanner.css`, `audit.css`, `sw.js`, `geometry.js`, `worker.js`, `worker/absence.js`, `worker/ctc.js`, `worker/footer.js`, `worker/ranker.js`, `live-feedback.js`, `session-ui.js`, `result-ui.js`, `app.js`, `batch-export.js`, `batch-upload.js`, `audit-engine.js`, `audit-ui.js`)
- `icons/` — iOS Home Screen & web manifest PNG icons (`apple-touch-icon.png`, `icon-192.png`, `icon-512.png`)
- `camera/` — Deck Lab Scanner's live camera modules (`shim.js`, `stream.js`, `outline-geom.js`, `outline.js`, `quality.js`, `cues.js`, `detector.js`, `live-controls.js`, `live.js`, `camera.css`, `cues.css`)
- `assets/ort/` — SHA-256-verified self-hosted `onnxruntime-web@1.21.0` WASM 1T runtime (`ort.wasm.min.mjs`, `ort-wasm-simd-threaded.mjs`, `ort-wasm-simd-threaded.wasm`)
- `assets/printings-min.json.gz` (~3.2 MiB gzipped compact paper printing lookup + MTGJSON set sizes)
- `assets/arts-min.json.gz` (~1.9 MiB gzipped stripped `search.onnx` artwork gallery)
- `assets/models/` — SHA-256-verified `detector.onnx`, `embed.onnx`, `search.onnx`, `en_PP-OCRv5_rec_mobile.onnx`, `code.onnx`, `symbol.onnx`, `code.json`, `symbol.json`, `paper-set-catalogue.json`, and `ppocr-dict.json`
- `assets/manifest.json` — deterministic `build_id`, byte sizes, and SHA-256 hashes

### Step 2 — Deploy to Cloudflare Pages (HTTPS + COOP/COEP)

Cloudflare Pages serves `_headers` automatically, providing HTTPS (required for rear `getUserMedia` camera access), `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: same-origin`, `X-Frame-Options: DENY`, a strict `Content-Security-Policy` (no inline scripts; `wasm-unsafe-eval` for ORT WASM), `no-cache` on `/sw.js` and `/assets/manifest.json`, `max-age=86400` on unversioned `/assets/ort/*`, and immutable caching for `/assets/models/*` and `/assets/*.gz`.

```powershell
npx wrangler pages deploy dist/scanner-pwa --project-name decklab-scanner
```

### Offline & Runtime Architecture

- **Single-threaded WASM (`WASM 1T`):** Runs `ort.wasm.min.mjs` with `numThreads = 1`, `simd = true`, `proxy = false`, loading all 6 ONNX models sequentially (~326 ms/card on iPhone Safari, lowest RAM / zero Jetsam crashes).
- **100% Offline After First Open:** `sw.js` precaches the app shell, `icons/`, `camera/`, and self-hosted `assets/ort/` WASM files in `decklab-scanner-shell-v13`, while `worker.js` caches all 6 ONNX models, `printings-min.json.gz`, `arts-min.json.gz`, and `manifest.json` in `decklab-scanner-pwa-v1` (validating manifest schema and SHA-256 digests before caching and pruning stale entries after initialization). Once the top bar shows **Offline Ready**, the app can be opened and used in Airplane Mode or a zero-signal game store.
- **Offline-Safe Refresh:** Clicking **Refresh offline data** awaits `REFRESH_SHELL_CACHE` over a `MessageChannel`, re-fetching `SHELL_FILES` (including all ORT files) with `{ cache: "reload" }` atomically into `decklab-scanner-shell-v13` and aborting on any failure or timeout before clearing the worker model cache and rebooting — leaving the working offline shell and cached models untouched on flaky connections or offline.
- **Local PC preview:** `python -m http.server -d dist/scanner-pwa 8765` serves locally on `http://localhost:8765`.

## Direct NAS Batch Upload (Optional)

Skip cloud drives by sending Audit Batch `.zip` files directly from **Scan Session → Send to NAS** to your own NAS running the zero-dependency receiver `scripts/batch_receiver.py` behind HTTPS (Cloudflare Tunnel, Tailscale Serve, or a reverse proxy).

1. **Generate a Bearer token:**

```powershell
python scripts/batch_receiver.py --generate-token
```

2. **Run with Python (on your NAS or behind your tunnel/proxy):**

```powershell
python scripts/batch_receiver.py --out-dir /path/to/audit-batches --host 127.0.0.1 --port 8787 --token "<your-token>" --allow-origin https://scanner.example.com
```

3. **Or run with zero-build Docker:**

```powershell
docker run -d --name decklab-batch-receiver --restart unless-stopped `
  -p 127.0.0.1:8787:8787 `
  -v /path/to/audit-batches:/data `
  -v /path/to/batch_receiver.py:/app/batch_receiver.py:ro `
  -e DECKLAB_UPLOAD_TOKEN="<your-token>" `
  -e DECKLAB_ALLOW_ORIGIN="https://scanner.example.com" `
  python:3.12-slim python /app/batch_receiver.py --out-dir /data --host 0.0.0.0 --port 8787
```

4. **Expose over HTTPS:** Point Cloudflare Tunnel, Tailscale Serve (`tailscale serve --bg 8787`), or your reverse proxy at `http://127.0.0.1:8787` (e.g. `https://nas-upload.example.com/upload`). Browsers block plain `http://` LAN requests from an `https://` PWA.

5. **Configure on your phone:** Tap **NAS ⚙** in **Scan Session**, enter your HTTPS upload URL and Bearer token, tap **Test**, then **Save**. Settings are stored strictly in device `localStorage` (showing an error if browser storage is full). Both **Test** and **Send to NAS** require strict JSON confirmation from `decklab-batch-receiver` (`ok: true`, plus matching `app` or `saved_as`) so captive-portal HTML responses cannot look like success. On upload, the receiver streams the body to a temp file, enforces ZIP entry/size caps and CRC integrity before saving, and auto-suffixes duplicate filenames (`-2.zip`, `-3.zip`, ...) without overwriting. Optional **Auto-clear session after send** removes only the uploaded snapshot, preserving any new scans captured while the upload was in flight.
