# Deck Lab Scanner — iPhone Safari Zero-PC PWA Spike

**Deck Lab Scanner** is a self-contained static HTTPS Progressive Web App that runs Deck Lab's 6 local ONNX card-recognition models (`detector`, `embed`, `search`, `en_PP-OCRv5_rec_mobile`, `code`, `symbol`) directly inside the phone browser via `onnxruntime-web` — with **zero PC**, **zero `opencv.js`**, exact printing + foil (`★` vs `•`) recognition, and lossless 15-column **ManaBox CSV** export via the iOS Share Sheet.

This spike validates real-world **iPhone Safari** memory stability (Jetsam), warm scan latency, printing/foil accuracy, and ManaBox import before committing to a full production port.

## 3-Step Setup & Deployment

### Step 1 — Build the static Cloudflare Pages bundle

On a PC that has Deck Lab's Scryfall card index (`decklab/data/scryfall/index.json.gz`), visual scanner models (`python -m decklab.lib.scan_model install --collector`), and trained set models (`decklab/data/set-model/`), run:

```powershell
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --data-dir decklab/data
```

This creates `dist/scanner-pwa/` containing:
- Static PWA files (`_headers`, `manifest.webmanifest`, `index.html`, `spike.css`, `worker.js`, `app.js`)
- `assets/printings-min.json.gz` (~3–4 MiB gzipped compact paper printing lookup + MTGJSON set sizes)
- `assets/arts-min.json.gz` (~3–4 MiB gzipped stripped `search.onnx` artwork gallery)
- `assets/models/` — SHA-256-verified `detector.onnx`, `embed.onnx`, `search.onnx`, `en_PP-OCRv5_rec_mobile.onnx`, `code.onnx`, `symbol.onnx`, `code.json`, `symbol.json`, `paper-set-catalogue.json`, and `ppocr-dict.json` (extracted directly from the PP-OCRv5 ONNX metadata)
- `assets/manifest.json` — byte sizes, SHA-256 hashes, and pinned `onnxruntime-web` version

> Dry-run without local ONNX models: pass `--skip-models` to verify the static layout and manifest stub.

### Step 2 — Deploy to Cloudflare Pages (HTTPS + COOP/COEP)

Cloudflare Pages serves `_headers` automatically, giving you HTTPS (required for rear `getUserMedia` camera access), `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, and immutable caching for `/assets/models/*` and `/assets/*.gz`.

**Option A — Wrangler CLI:**
```powershell
npx wrangler pages deploy dist/scanner-pwa --project-name decklab-scanner
```

**Option B — Dashboard drag-and-drop:**
1. Open Cloudflare Dashboard -> **Workers & Pages** -> **Create** -> **Pages** -> **Direct Upload**.
2. Drag the `dist/scanner-pwa` folder onto the upload zone and deploy.

Verify on the deployed URL that the telemetry header shows **`COOP/COEP: OK`**.

### Step 3 — iPhone Safari Acceptance Checklist

Open the Cloudflare Pages HTTPS URL in **Safari on iPhone** (test both directly in Safari and via **Share -> Add to Home Screen** standalone mode) using **iOS Safe (WASM 1T)** mode first, then compare **WASM Multi-Thread** and **WebGPU (Experimental)**.

| Check | Pass Threshold | How to Verify |
|---|---|---|
| **Cold & Warm Load** | Cold load completes sequentially without tab reload; warm reload shows `Cache: warm` and loads offline | Watch per-model timing chips (`detector` -> `symbol`), then reload the page and confirm `✓` cache hits |
| **Zero Jetsam Crash (Stability)** | **0 tab reloads / crashes across 20+ consecutive scans** | Snap a card and tap **Run 10× Stress Test on Current Frame** twice in a row (20 back-to-back full passes), plus 10+ live physical card swaps |
| **Warm Throughput** | **< 500 ms/card** warm (`Total / Card` avg) | Check the per-stage timing bar (`Detect`, `Embed+Search`, `PP-OCRv5`, `Set+Sym`, `Foil Dot`, `Total / Card`) |
| **Exact Printing Accuracy** | Correctly distinguishes heavily reprinted cards (e.g. *Sol Ring*, *Command Tower*, *Arcane Signet*) across sets | Scan 10+ reprints from different sets using live **Snap Card** and **Pick Saved Photo(s)**; verify CTC / Code CNN / Sym CNN chips |
| **Foil Star `★` vs Nonfoil Dot `•`** | Distinguishes modern foil (`★`) vs nonfoil (`•`) accurately without manual override | Scan modern nonfoil (`Dot • nonfoil`) and traditional foil (`Star ★ foil`) cards; verify finish pill and tap-to-toggle override |
| **Lossless ManaBox Import** | 100% lossless import into the iOS **ManaBox** app (name, set, collector number, finish, Scryfall ID, quantity) | Tap **Export / Share ManaBox CSV**, send via iOS Share Sheet to **ManaBox** (or save to **Files** and import), and verify every card matches its exact printing & foil state |

## Runtime Modes & Notes

- **iOS Safe (WASM 1T)** *(default)*: Sets `ort.env.wasm.numThreads = 1` with WASM SIMD enabled and loads all 6 models strictly sequentially to avoid WebKit pthread/JSEP memory spikes on iOS Safari.
- **WASM Multi-Thread**: Uses 2–4 WASM threads when `crossOriginIsolated` is active (`COOP/COEP: OK`). Test carefully on iOS Safari with the 10× Stress Test before trusting it for long sessions.
- **WebGPU (Experimental)**: Attempts WebGPU execution providers with automatic WASM fallback per session.
- **Local PC preview**: `python -m http.server -d dist/scanner-pwa 8765` works on `http://localhost:8765` (note: `http.server` does not send `_headers`, so `COOP/COEP` stays off and it runs safely in `WASM 1T` mode).
