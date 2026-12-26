# Deck Lab Architecture

Deck Lab is a public repository housing two standalone **Magic: The Gathering** tools that share a common domain library (`decklab/lib/`) without requiring a database server or cloud backend.

> The retired self-hosted household server (PostgreSQL, web app, wakegate, Cloudflare Worker, systemd) is preserved permanently at git tag `full-app-final`.

## System Overview

```mermaid
flowchart LR
    subgraph SIM["Deck Lab Simulator (Desktop)"]
        EXE["DeckLab.exe / companion/"]
        SQLITE["companion.sqlite3 (SQLite)"]
        WEB_SIM["Local Web UI (127.0.0.1:8644)"]
        FORGE["Forge AI + decklab-sim.jar"]
        EXE --> WEB_SIM
        EXE --> SQLITE
        EXE --> FORGE
    end

    subgraph LIB["Shared Domain Library (decklab/lib/)"]
        CARDS["cards.py / card_index.py"]
        DECKS["decks/"]
        STATS["stats/"]
        INTEROP["interop/"]
        GAUNTLET["gauntlet/"]
        FORGE_LIB["forge/"]
        SCAN_LIB["scan/"]
    end

    subgraph PWA["Deck Lab Scanner (Mobile PWA)"]
        SW["Service Worker (sw.js)"]
        CAM["camera/ Live Engine"]
        WRK["worker.js + worker/ + ORT WASM 1T"]
        AUDIT["ManaBox Audit Mode"]
        IDB["Cache Storage + localStorage"]
        CAM --> WRK
        WRK --> IDB
        SW --> IDB
        AUDIT --> IDB
    end

    EXE --> CARDS
    EXE --> DECKS
    EXE --> STATS
    EXE --> INTEROP
    EXE --> GAUNTLET
    EXE --> FORGE_LIB

    PWA -. "ManaBox CSV (7 Condition tokens)" .-> EXE
    SCAN_LIB -. "build_scanner_pwa_assets.py" .-> PWA
```

## Two Standalone Tools

### 1. Deck Lab Simulator (`decklab/companion/`)
- **Runtime:** Python standard library HTTP server + `tzdata`, backed by a single local SQLite file (`companion.sqlite3`). Packaged as a lean Windows `--onedir` app (`DeckLab.exe`) via `scripts/build_companion_exe.py` and `scripts/decklab_companion.spec`.
- **Network binding:** Loopback-only (`127.0.0.1`, default port `8644`, falling back to another free port if busy). No external listener or self-signed certificate.
- **Capabilities:** Deck import/export (text, Moxfield/Archidekt URLs, ManaBox CSV), 11-format legality, mana curves and Frank Karsten targets, Commander brackets and combo analysis, read-only ManaBox collection overlay, multi-deck buy lists, and local Forge AI simulations (1v1 gauntlets, A/B card-swap tests, 4-player Commander pods).
- **Packaging guardrails:** `decklab_companion.spec` explicitly excludes database and ML/CV bloat (`psycopg*`, `torch*`, `cv2*`, `onnxruntime*`, `numpy*`, `PIL*`, `pystray*`).

### 2. Deck Lab Scanner (`decklab/scanner_pwa/`)
- **Runtime:** Zero-PC, static HTTPS Progressive Web App running 6 local ONNX models (`detector`, `embed`, `search`, `en_PP-OCRv5_rec_mobile`, `code`, `symbol`) inside the browser via self-hosted `onnxruntime-web` (`WASM 1T`: `numThreads = 1`, `simd = true`, `proxy = false`).
- **Build pipeline:** `scripts/build_scanner_pwa_assets.py` bundles static shell files, `camera/`, `worker/`, icons, SHA-256-verified ORT WASM files, compact gzipped Scryfall lookups (`printings-min.json.gz`, `arts-min.json.gz`), and verified ONNX models into `dist/scanner-pwa/` with a deterministic `build_id` in `assets/manifest.json`.
- **Offline storage:**
  - `sw.js` precaches the app shell, `icons/`, `camera/`, and self-hosted `assets/ort/` files.
  - `worker.js` validates `manifest.json` schema and SHA-256 digests before caching all 6 ONNX models and gzipped lookups in Cache Storage, pruning stale entries after initialization.
  - **ManaBox Audit Mode** persists in-progress binder/deck scans locally in `localStorage` and exports lossless replacement CSVs, extras-only CSVs, or checkable deck fix checklists.
  - Optional Audit Batch `.zip` uploads post to a self-hosted zero-dependency receiver (`scripts/batch_receiver.py`) over HTTPS with Bearer token auth and strict JSON confirmation.

## Shared Library (`decklab/lib/`)

| Package / Module | Purpose | Primary Consumers |
| --- | --- | --- |
| `cards.py`, `card_index.py` | Scryfall bulk card/printing index, updates, and lookups | Simulator, Forge CLI, Scanner build, tests |
| `decks/` | Decklist parsing and normalization helpers | Simulator, Forge CLI, tests |
| `stats/` | Mana curve, color sources, Commander bracket, and combo analysis | Simulator, tests |
| `interop/` | ManaBox CSV (strictly the 7 official lowercase Condition tokens), deck export, link imports, buy carts | Simulator, tests |
| `gauntlet/` | Sparring gauntlet catalogue, EDHREC/MTGJSON precon sources, tagging, sampling | Simulator, Forge CLI, tests |
| `forge/` | Forge AI engine, warm worker pool, Java harness (`decklab-sim.jar`), A/B variants, CLI | Simulator, Forge CLI, scripts, tests |
| `scan/` (`eval/` subpackage) | CPU ONNX scanner runtime, set-model bundle verification/packing, crops, and offline evaluators | Set-model pipeline, Scanner asset build, tests |

## Security & Privacy Boundaries

- **Simulator HTTP hardening:** Strict loopback `Host`, `Origin`, and `Sec-Fetch-Site` validation; mutating JSON routes reject CORS-safelisted `Content-Type` values (HTTP `415`); `/api/*` sends `Cache-Control: no-store`; responses set `X-Frame-Options: DENY` and a strict `Content-Security-Policy` with no inline `<script>` or inline event handlers (`onclick=`).
- **Scanner PWA headers (`_headers`):** Applied by Cloudflare Pages (which serves the app over HTTPS, as `getUserMedia` requires): `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: same-origin`, `X-Frame-Options: DENY`, and a strict `Content-Security-Policy` (`wasm-unsafe-eval` only for ORT WASM, zero inline scripts, zero external CDN runtime requests).
- **Receiver hardening (`scripts/batch_receiver.py`):** Bearer token authentication, optional origin allowlist, streamed temp-file writes, ZIP entry/size limits and CRC verification before saving, and non-overwriting filename deduplication (`-2.zip`, `-3.zip`, ...).
- **ManaBox CSV contract:** Only the 7 official lowercase Condition tokens are emitted: `mint`, `near_mint`, `excellent`, `good`, `light_played`, `played`, `poor`.
- **Public-repo privacy:** No real personal emails, domains, LAN IPs, MAC addresses, Cloudflare account/zone IDs, age keys, or personal collection exports. Test hosts/emails use `example.com`.

## CI & Verification Guardrails

| Workflow / Script | What It Enforces |
| --- | --- |
| `.github/workflows/tests.yml` | Runs `scripts/test_shard.py` in 2 balanced shards on both Windows and Linux (`scripts/test_weights.json`) |
| `.github/workflows/lint.yml` | Ruff lint checks, source-length guard, and public-repo privacy audit |
| `.github/workflows/companion-release.yml` | Draft Windows GitHub Release for `DeckLab.exe` with provenance attestation |
| `scripts/audit_source_lengths.py --check` | Every owned `.py`, `.js`, `.css`, `.html`, `.java`, `.ps1`, and `.spec` file stays `<= 800` lines |
| `scripts/audit_public_repo.py --check` | Blocks non-`example.com` emails, non-placeholder Wrangler hosts/IDs, age keys, and configured personal values |
| `decklab/tests/ci/test_supply_chain.py` | GitHub Actions pinned to full 40-char commit SHAs with `# vX.Y.Z` trailing comments |

## Related Documentation

- [Forge engine architecture & IPC protocol](forge-engine.md)
- [Set-model training & bundling guide](set-model-training.md)
- [Scanner ML local evaluation report](scanner-ml-eval-report.md)
- [Deck Lab Simulator README](../decklab/companion/README.md)
- [Deck Lab Scanner PWA README](../decklab/scanner_pwa/README.md)
