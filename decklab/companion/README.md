# Deck Lab Simulator (`DeckLab.exe`)

A lean (~17 MiB zip), strictly local (`127.0.0.1`) Windows desktop app for **Magic: The Gathering** players who manage their decks and binders in **Moxfield**, **Archidekt**, or **ManaBox** and want Deck Lab's local **Deck Analysis** and **Forge AI Simulation** engines with zero database server or cloud setup.

### Deck Lab Tools

| Tool | What it is |
|---|---|
| **Deck Lab Simulator** *(this app — `DeckLab.exe`)* | Lean, strictly `127.0.0.1` Windows desktop workbench for Deck Analysis, 11-format legality, Forge AI testing, and Moxfield / Archidekt / ManaBox interop. |
| **Deck Lab Scanner** | Separate zero-PC offline mobile PWA running ONNX models in-browser for physical card scanning and ManaBox collection/deck auditing (connected via lossless ManaBox CSV). |

*(The retired self-hosted server is archived permanently at git tag `full-app-final`.)*

---

## What Deck Lab Simulator Does

- **Deck Analysis & 11-Format Legality:** Import any deck by text, Moxfield/Archidekt URL, or ManaBox CSV. Inspect mana curves, Frank Karsten land targets, full legality across all 11 MTG formats (`Commander`, `Standard`, `Pioneer`, `Modern`, `Pauper`, `Legacy`, `Vintage`, `Brawl`, `Limited`, `Cube`, `Casual`), Commander brackets, Game Changers, complete two-card combos, and market value in `USD`, `EUR`, `GBP`, `AUD`, or `CAD`.
- **Local Forge AI Testing:** Run local **Forge** gauntlets (`Quick check` for laptops or `Standard gauntlet`), **paired A/B card-swap tests**, and **4-player Commander pods** on your own CPU with zero cloud caps.
- **Moxfield / Archidekt / ManaBox Interop & Buy Lists:** Export decks back to ManaBox, Moxfield, Archidekt, MTG Arena, or Forge `.dck`. Drop in a read-only **ManaBox collection CSV** overlay to highlight owned copies and generate deduplicated multi-deck buy lists for **TCGplayer** (`USD`), **Cardmarket** (`EUR`), and **Card Kingdom** (`USD`).

---

## Strictly Local Storage & Runtime

- **Lean local SQLite runtime:** Decks, the read-only collection overlay, Forge run records, and preferences live in one local SQLite file (`companion.sqlite3`). Runtime depends only on Python's standard library + `tzdata` (zero DB, ML, CV, or GUI tray dependencies).
- **Loopback-only (`127.0.0.1`):** The local HTTP server binds strictly to `127.0.0.1` (default port `8644`, picking another free port if busy). No `0.0.0.0` listener, no Windows Firewall prompts, and no self-signed certificates. Every request enforces strict loopback `Host`, `Origin`, and `Sec-Fetch-Site` checks, mutating JSON routes reject CORS-safelisted `Content-Type` values (HTTP 415), `/api/*` sends `Cache-Control: no-store`, and responses carry `X-Frame-Options: DENY` plus a strict `Content-Security-Policy` (no inline scripts).
- **Data location:** `%LOCALAPPDATA%\DeckLab` on Windows (`~/.local/share/DeckLab` on Linux/macOS), or any folder you point `DECKLAB_DATA_DIR` at.
- **Click-triggered Scryfall sync:** On first launch, Deck Lab Simulator opens immediately without downloading anything automatically. Open **Setup** and click to stream Scryfall's bulk card index in the background with live progress.

---

## Quick Start (`DeckLab.exe`)

1. Download and extract `DeckLab-windows-x64.zip` (or the versioned release zip `DeckLab-<ver>-windows-x64.zip`, verifying its `.sha256` checksum if desired).
2. Double-click `DeckLab\DeckLab.exe`.
   - Deck Lab Simulator starts silently in the Windows system tray (native Win32 tray icon) and opens in your default browser.
   - Double-click the tray icon or right-click for **Open Deck Lab** or **Quit**.
   - *(Unsigned local builds may show a Windows SmartScreen prompt on first run; choose **More info → Run anyway**.)*

Optional command-line flags (work for both `DeckLab.exe` and `python -m decklab.companion`):

```powershell
DeckLab.exe --port 8644 --data-dir "D:\DeckLabData" --no-browser --no-tray
```

---

## Setup & Add-ons Drawer

Open **Setup** in the top bar whenever you want to download or refresh local data:

- **Scryfall Card Data:** Streams Scryfall's bulk card data once into `%LOCALAPPDATA%\DeckLab\scryfall` for offline mana curves, 11-format legality, Commander brackets, and prices.
- **Forge Pack:** Auto-detects an existing local Forge (`C:\Tools\forge-decklab`) and Java 21+ install, or downloads Deck Lab's Forge build plus a matching OS/architecture Eclipse Temurin Java 21 JRE (verified via SHA-256) in one click and builds a zero-EDHREC starter gauntlet from Forge's bundled decks and MTGJSON precons. When `decklab-sim.jar` is prebuilt into the bundle, per-card Forge stats work with a **JRE alone** (no JDK required).

---

## Running from Source

Runs cleanly in an isolated virtual environment without touching any other repository `.venv`:

```powershell
# Using uv (recommended)
uv venv .companion-venv
uv pip install --python .companion-venv -r decklab/companion/requirements-companion.txt
.companion-venv\Scripts\python -m decklab.companion
```

Or with standard `venv` + `pip`:

```powershell
python -m venv .companion-venv
.companion-venv\Scripts\python -m pip install -r decklab/companion/requirements-companion.txt
.companion-venv\Scripts\python -m decklab.companion
```

Set `DECKLAB_DATA_DIR` before launching if you want to keep data in a custom folder:

```powershell
$env:DECKLAB_DATA_DIR = "D:\DeckLabData"
.companion-venv\Scripts\python -m decklab.companion
```

---

## Building `DeckLab.exe` Yourself

The build script creates an isolated environment at `.build-venv/` (using `uv` when available, or falling back to standard `python -m venv` + `pip` when `uv` is absent — never touching `.venv/`). It installs `tzdata` plus build-only `pyinstaller` and `pillow` (used solely at build time to generate `build/decklab.ico` from `decklab/assets/icons/icon-512.png`), bundles only Simulator's web UI (`decklab/companion/web/`), favicon (`decklab/assets/icons/icon-32.png`), and fonts (`figtree.woff2`, `jetbrains-mono.woff2`), optionally precompiles `decklab-sim.jar` when a local Forge install + Java JDK are present, builds the `--onedir` bundle with PyInstaller, enforces bundle hygiene (failing if any of `psycopg*`, `torch*`, `cv2*`, `onnxruntime*`, `numpy*`, `PIL*`, or `pystray*` appear inside `dist/DeckLab/`), and can run an automated HTTP smoke test and create a release ZIP:

```powershell
# Standard build + automated smoke test
python scripts/build_companion_exe.py --smoke-test

# Clean rebuild + smoke test + versioned release ZIP and SHA-256
python scripts/build_companion_exe.py --clean --smoke-test --zip --version 0.1.0
```

Useful build flags:

| Flag | What it does |
|---|---|
| `--clean` | Deletes `.build-venv/`, `build/`, and `dist/DeckLab/` before rebuilding from scratch. |
| `--console` | Builds `DeckLab.exe` with an attached console window for diagnosing startup issues. |
| `--skip-simjar` | Skips precompiling `decklab-sim.jar` into `decklab/lib/forge/prebuilt/`. |
| `--forge-dir <dir>` | Points `scripts/build_simjar.py` at a specific Forge install folder. |
| `--java <path>` | Points `scripts/build_simjar.py` at a specific Java JDK executable (`javac`/`jar`). |
| `--smoke-test` | Launches `dist/DeckLab/DeckLab.exe --no-browser --no-tray` in a temporary `DECKLAB_DATA_DIR`, verifies `GET /api/status` returns `{"ok": true, "app": "Deck Lab"}`, and stops it cleanly. |
| `--zip` | Packages `dist/DeckLab/` into `dist/DeckLab-windows-x64.zip` (or `dist/DeckLab-<ver>-windows-x64.zip` with `--version`) and writes its `.sha256` file. |
| `--version <ver>` | Optional version label used for the release zip filename (e.g. `0.1.0`). |

Build artifacts live in gitignored folders (`.build-venv/`, `build/`, `dist/`, `decklab/lib/forge/prebuilt/`).
