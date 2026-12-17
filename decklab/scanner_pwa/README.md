# Deck Lab Scanner — Offline Zero-PC Phone PWA

**Deck Lab Scanner** is a self-contained static HTTPS Progressive Web App that runs Deck Lab's proven live camera engine (`decklab/web/collection-scan-live.js` + `outline` + `quality` + `cues`) and all 6 local ONNX recognition models (`detector`, `embed`, `search`, `en_PP-OCRv5_rec_mobile`, `code`, `symbol`) directly inside the phone browser via self-hosted `onnxruntime-web` (`WASM 1T`) — with **zero PC**, **zero external CDN runtime requests**, exact printing + foil (`★` vs `•`) recognition, **100% offline support** after first load, and lossless 15-column **ManaBox CSV** export via the iOS Share Sheet.

## Build & Deploy

### Step 1 — Build the static Cloudflare Pages bundle

On a PC that has Deck Lab's Scryfall card index (`decklab/data/scryfall/index.json.gz`), visual scanner models (`python -m decklab.lib.scan_model install --collector`), and trained set models (`decklab/data/set-model/`), run:

```powershell
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --data-dir decklab/data
```

This creates `dist/scanner-pwa/` containing:
- Static PWA files (`_headers`, `manifest.webmanifest`, `index.html`, `spike.css`, `live-shim.js`, `sw.js`, `worker.js`, `app.js`)
- `vendor/` — verbatim copies of Deck Lab's household live camera modules (`camera-stream.js`, `collection-scan-outline.js`, `collection-scan-quality.js`, `collection-scan-cues.js`, `collection-scan-live.js`, `collection-scan-camera.css`)
- `assets/ort/` — SHA-256-verified self-hosted `onnxruntime-web@1.21.0` WASM 1T runtime (`ort.wasm.min.mjs`, `ort-wasm-simd-threaded.mjs`, `ort-wasm-simd-threaded.wasm`)
- `assets/printings-min.json.gz` (~3.2 MiB gzipped compact paper printing lookup + MTGJSON set sizes)
- `assets/arts-min.json.gz` (~1.9 MiB gzipped stripped `search.onnx` artwork gallery)
- `assets/models/` — SHA-256-verified `detector.onnx`, `embed.onnx`, `search.onnx`, `en_PP-OCRv5_rec_mobile.onnx`, `code.onnx`, `symbol.onnx`, `code.json`, `symbol.json`, `paper-set-catalogue.json`, and `ppocr-dict.json`
- `assets/manifest.json` — deterministic `build_id`, byte sizes, and SHA-256 hashes

> Dry-run without local ONNX models: pass `--skip-models` to verify the static layout and manifest stub.

### Step 2 — Deploy to Cloudflare Pages (HTTPS + COOP/COEP)

Cloudflare Pages serves `_headers` automatically, providing HTTPS (required for rear `getUserMedia` camera access), `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `no-cache` on `/sw.js`, and immutable caching for `/assets/ort/*`, `/assets/models/*`, and `/assets/*.gz`.

```powershell
npx wrangler pages deploy dist/scanner-pwa --project-name decklab-scanner
```

### Offline & Runtime Architecture

- **Single-threaded WASM (`WASM 1T`):** Runs `ort.wasm.min.mjs` with `numThreads = 1`, `simd = true`, `proxy = false`, loading all 6 ONNX models sequentially (~326 ms/card on iPhone Safari, lowest RAM / zero Jetsam crashes).
- **100% Offline After First Open:** `sw.js` precaches the app shell + `vendor/` + self-hosted `assets/ort/` WASM files in `decklab-scanner-shell-v1`, while `worker.js` caches all 6 ONNX models, `printings-min.json.gz`, `arts-min.json.gz`, and `manifest.json` in `decklab-scanner-pwa-v1`. Once the top bar shows **Offline Ready**, the app can be opened and used in Airplane Mode or a zero-signal game store.
- **Local PC preview:** `python -m http.server -d dist/scanner-pwa 8765` serves locally on `http://localhost:8765`.
