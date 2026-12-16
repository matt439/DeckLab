# Deck Lab Desktop (`DeckLab.exe`)

A zero-database, local Windows desktop app for **Magic: The Gathering** players who manage their decks and binders in **ManaBox**, **Moxfield**, or **Archidekt** and want Deck Lab's two heavyweight local engines without setting up PostgreSQL, Docker, or a home server:

1. **Test & Tune Decks (Forge Engine):** Import any deck by text, Moxfield/Archidekt URL, or ManaBox CSV. Check mana curves, Frank Karsten land counts, full legality across all 11 MTG formats (`Commander`, `Standard`, `Pioneer`, `Modern`, `Pauper`, `Legacy`, `Vintage`, `Brawl`, `Limited`, `Cube`, `Casual`), Commander brackets and near-combos, and market value in your chosen currency (`USD`, `EUR`, `GBP`, `AUD`, `CAD`). Run local **Forge** gauntlets (`Quick check` for laptops or `Standard gauntlet`), **paired A/B card-swap tests**, and **4-player Commander pods**, then drop in a read-only **ManaBox collection CSV** to build deduplicated multi-deck buy lists for **TCGplayer**, **Cardmarket**, and **Card Kingdom** or export back to ManaBox, Moxfield, Archidekt, MTG Arena, or Forge `.dck`.
2. **Precision Scanner → ManaBox CSV:** Capture physical cards with a desktop webcam, drag-and-drop photos, or your phone on local Wi-Fi. Identify exact set, collector number, and foil/etched/nonfoil finish, review uncertain printings side-by-side, and export a lossless **ManaBox CSV** ready to import straight into your binder.

---

## Zero-Database Local Setup

- **No PostgreSQL and no `psycopg`:** Decks, scan batches, collection overlays, Forge run records, and preferences are stored in a single local SQLite file (`companion.sqlite3`).
- **Private by default:** The local server binds strictly to `127.0.0.1` (default port `8644`, picking another free port if busy). Phone access over your LAN is opt-in from the **Setup & Add-ons** drawer.
- **Data location:** `%LOCALAPPDATA%\DeckLab` on Windows (`~/.local/share/DeckLab` on Linux/macOS), or any folder you point `DECKLAB_DATA_DIR` at.
- **Non-blocking Scryfall sync:** On first launch, Deck Lab opens immediately and streams the Scryfall bulk card index in the background with live progress in the Setup drawer.

---

## Quick Start (`DeckLab.exe`)

1. Download and extract `DeckLab-windows-x64.zip` (optional: verify its checksum against `DeckLab-windows-x64.zip.sha256`).
2. Double-click `DeckLab\DeckLab.exe`.
   - Deck Lab starts silently in the Windows system tray and opens in your default browser.
   - Right-click the tray icon for **Open Deck Lab**, **LAN Phone QR**, or **Quit**.
   - *(Unsigned local builds may show a Windows SmartScreen prompt on first run; choose **More info → Run anyway**.)*

Optional command-line flags (work for both `DeckLab.exe` and `python -m decklab.companion`):

```powershell
DeckLab.exe --port 8644 --no-browser --no-tray
```

---

## 1-Click Add-on Packs (Setup Drawer)

Open **Setup & Add-ons** in the top bar whenever you want to enable simulations or camera scanning:

- **Forge Pack:** Auto-detects an existing local Forge (`C:\Tools\forge-decklab`) and Java 21+ install, or downloads Deck Lab's Forge build plus an Eclipse Temurin Java 21 JRE in one click and builds a zero-EDHREC starter gauntlet from Forge's bundled decks and MTGJSON precons. When `decklab-sim.jar` is prebuilt into the bundle, per-card Forge stats work with a **JRE alone** (no JDK required).
- **Scanner Model Pack:** Downloads the local ONNX card-detection and collector-number models in one click. You can also drop in a local `set-models-expanded.zip` bundle for exact set-symbol recognition.
- **Phone on Wi-Fi:** Toggle **LAN Phone Mode** to display a scannable QR code for your phone. Plain HTTP tap-to-capture works immediately on mobile browsers; generating the optional local self-signed HTTPS certificate enables a live camera viewfinder directly on your phone.

---

## Running from Source

Runs cleanly in its own virtual environment without installing PostgreSQL or modifying the household `.venv`:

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

The build script uses an isolated `uv` environment at `.build-venv/` (never touching `.venv/`), optionally precompiles `decklab-sim.jar` if a local Forge install + Java JDK are present, builds the `--onedir` bundle with PyInstaller, checks that neither `psycopg` nor `torch` entered the bundle, and can run an automated HTTP smoke test and create a release ZIP:

```powershell
# Standard build + automated smoke test
python scripts/build_companion_exe.py --smoke-test

# Clean rebuild + smoke test + distributable ZIP and SHA-256
python scripts/build_companion_exe.py --clean --smoke-test --zip
```

Useful build flags:

| Flag | What it does |
|---|---|
| `--clean` | Deletes `.build-venv/`, `build/`, and `dist/DeckLab/` before rebuilding from scratch. |
| `--console` | Builds `DeckLab.exe` with an attached console window for diagnosing startup issues. |
| `--skip-simjar` | Skips precompiling `decklab-sim.jar` into `decklab/lib/forge/prebuilt/`. |
| `--forge-dir <dir>` | Points `scripts/build_simjar.py` at a specific Forge install folder. |
| `--smoke-test` | Launches `dist/DeckLab/DeckLab.exe --no-browser --no-tray` in a temporary `DECKLAB_DATA_DIR`, verifies `GET /api/status` returns `{"ok": true, "app": "Deck Lab"}`, and stops it cleanly. |
| `--zip` | Packages `dist/DeckLab/` into `dist/DeckLab-windows-x64.zip` and writes `dist/DeckLab-windows-x64.zip.sha256`. |

Build artifacts live in gitignored folders (`.build-venv/`, `build/`, `dist/`, `decklab/lib/forge/prebuilt/`).
