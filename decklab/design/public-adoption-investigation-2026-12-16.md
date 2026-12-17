# Making Deck Lab Broadly Useful and Adoptable (2026-12-16)

**Date:** 2026-12-16  
**Baseline:** `main` at `bf0901d4` (after the Dec 11–14 scanner/audit overhaul and PR `#185` UI simplification + in-memory asset bundling)  
**Scope:** Read-only investigation across product positioning, installation/packaging, database/runtime architecture, hardcoded household/regional/auth/format assumptions, Day-0 first-run UX, and Deck Lab's differentiating capabilities (Forge simulations, exact-printing card scanning, and MTG ecosystem interoperability). Every code citation and runtime metric below was cross-checked against the repository.

---

## Executive Summary

Free cloud tools (**Moxfield**, **Archidekt**, **ManaBox**, **EDHREC**) already cover ~80% of Deck Lab's surface area with zero installation. Asking outside Magic: The Gathering players to self-host a general deckbuilder loses immediately.

Deck Lab already has **four genuine unfair advantages** that cloud incumbents cannot easily match, but today they are hidden behind an hour-long household sysadmin setup, Australian defaults, and household-only ERP surfaces:

1. **Unlimited local AI deck benchmarking & paired A/B swap testing** inside the deck workflow (Forge gauntlet + 100k-hand mana modeling + "never-cast" card diagnostics tied to free owned replacements).
2. **Simultaneous multi-deck physical copy allocation & deduplicated shopping** across 5–20+ active builds.
3. **Exact-printing & finish physical card scanning** (set code, collector number, expansion symbol, List stamp, and `★`/`•` foil star) plus **in-place deck-box and storage audits**—addressing the printing/foil bottleneck that art-only mobile scanners punt on.
4. **Zero-paywall, local-first data ownership (GPL-3.0)** with no collection or binder caps.

**Recommended direction — Two Apps, One Shared Engine:**
Rather than forcing one product to serve two contradictory audiences, split the *product* cleanly while sharing the core Python engines:

- **App 1 — Personal Household Deck Lab (stays tailored to Matt's household):** Keeps PostgreSQL, orders/deliveries, sleeves/boxes, storage map, AU shops, Cloudflare Access, Wakegate, and casual 60-card rules untouched—no multi-tenant bloat and no need to refactor 156 `space == "home"` touchpoints across 76 files.
- **App 2 — Public Companion App for ManaBox / Moxfield / Archidekt Users (zero-DB Windows `.exe`):** A focused local workbench delivering Deck Lab's two hardest-to-replicate capabilities—**(1) Forge Deck Testing & Analysis** and **(2) Exact-Printing & Foil Scanning**—with lossless import/export back to **ManaBox CSV** and **Moxfield/Archidekt** (plus an optional read-only ManaBox collection CSV drop-in to highlight owned swap candidates and multi-deck overlap without becoming an inventory ERP).

Because ManaBox remains the user's system of record, the public companion needs **no PostgreSQL, no auth, no spaces, and no household ERP**—just a double-click Windows `.exe` (with local files / stdlib `sqlite3` under `%LOCALAPPDATA%`) and optional 1-click in-app Forge and Scanner packs.

---

## 1. Positioning, Target Audience & Differentiators

### Competitive Landscape

| Tool | What It Nails Today | Where Deck Lab Can Beat It |
|---|---|---|
| **Moxfield / Archidekt** | Zero-setup web/mobile deckbuilding, Commander Brackets, EDHREC integration, visual categories, social sharing | Goldfish-only testing; no unlimited local AI gauntlet or paired A/B swap harness; weak multi-deck physical copy allocation |
| **ManaBox / Dragon Shield** | Fast native mobile art scanning, generous free tier, mobile-first LGS lookups | Primarily matches by artwork (not collector line, set symbol, or foil star); paid binder/collection tiers; no local AI simulation |
| **Deckbox / TopDecked** | Collection/trade tracking and pricing | Subscription/cap paywalls; cloud lock-in; no local Forge testing or physical box-audit workflow |
| **Standalone Forge** | Full Magic rules engine + AI players | Dated desktop UI; no statistical paired A/B swap harness, mana modeling, or owned-pool integration |
| **Salubrious Snail / MTG Carlo** | Free web mana math / lightweight web simulation | Compute-capped; disconnected from owned collections, physical deck boxes, and shopping lists |

### Deck Lab's 4 Genuine Unfair Advantages

1. **Unlimited local AI benchmarking & paired A/B swap testing** ([gauntlet.md](gauntlet.md), [feature-inventory.md](feature-inventory.md)): Running thousands of local Forge games against a screened format gauntlet, paired swap tests (`deck-order-1` shared shuffles), 100k-hand mana modeling, and "never-cast" diagnostics linked directly to free owned replacements.
2. **Simultaneous multi-deck physical allocation & deduplicated shopping** ([feature-inventory.md](feature-inventory.md), [product-simplification.md](product-simplification.md)): Solves `r/EDH`'s top recurring cross-platform complaint—tracking competing physical copies across N active decks, generating pull/transfer checklists, reconciling physical boxes against planned lists, deduplicating multi-deck buy lists, and finding commanders/precons buildable from free cards.
3. **Exact-printing & finish physical scanning + in-place box/storage audits** ([scanner-robustness-investigation.md](scanner-robustness-investigation.md), [set-recognition.md](set-recognition.md)): ManaBox matches primarily by artwork rather than collector lines, set symbols, or foil marks. Out of 103,344 paper printings with front artwork in the local catalogue, **76,323 share artwork with another printing** and **50,832 offer multiple finishes**—meaning even *perfect* artwork matching uniquely resolves edition + finish for only **6,560 printings (~6.3%)** ([scanner-robustness-investigation.md](scanner-robustness-investigation.md#where-a-larger-redesign-earns-its-cost)). Unless a stack is already sorted by set (for ManaBox's *Lock Set*) and has no foils, collectors spend significant time manually tapping set pickers and foil toggles. Deck Lab combines artwork search with collector-line OCR (`★` vs `•` finish star, set code, collector number), expansion-symbol/set-code classifiers, and List stamp checks with zero-false-accept abstention—making end-to-end *verified exact printing + finish* throughput genuinely competitive or faster on unsorted mixed-set stacks, Commander staples, and foil-mixed piles, *provided* its model packaging and LAN HTTPS barriers are solved.
4. **Zero-paywall, local-first privacy (GPL-3.0):** Appeals to large-collection owners avoiding subscription caps or cloud shutdown risk, far more complete than niche self-hosted peers.

**What NOT to lead with:** Standard deck editing, Commander Brackets/Spellbook combos, and EDHREC suggestions (all free cloud table stakes); household order/delivery ERP; Cloudflare multi-member privacy controls; sleeve/dice/playmat catalogues.

### Target Persona Shift

Today's design ([personas.md](personas.md)) centers on one Australian household sharing a physical pool plus friends invited onto the household PC. `The self-hoster` persona currently has **zero known external installs** and only `could`-priority stories, while the three anti-personas explicitly reject market totals, standard constructed legality, and deck sharing—excluding most active MTG players.

- **Recommended Primary External Persona — The Solo "Paper EDH Engineer":** Owns 5–20+ decks and 2k–25k cards, already uses Moxfield/Archidekt + ManaBox, and wants empirical local deck testing (Forge + mana stats), multi-deck physical copy/shopping sanity, and accurate printing/foil tracking without subscriptions.
- **Secondary External Persona — MTG Homelabbers (`r/selfhosted` × `r/EDH`) & Small Playgroups:** Already run Docker/NAS servers and want a private, self-hosted "Jellyfin for Magic" with optional symmetric sharing.

---

## 2. Verified Adoption Blockers

### A. Installation, Runtime & Packaging Friction

| Blocker | Evidence & Verified Details | Severity | Effort to Fix |
|---|---|---|---|
| **14–23 manual sysadmin steps** | [SELF-HOSTING.md](../../SELF-HOSTING.md) (828 lines): Git, Python 3.14, PostgreSQL 16+, `.venv`, hand-edited `config.json`, `postgres` password/`pg_hba.conf`/`pgpass`, `db setup`, firewall rules, Task Scheduler/systemd. Onboarding automation stories (`E11-S50`–`S52`, `E11-S57`) remain deferred; `v0.1.0` draft (`E11-S49`) is unpublished. | Critical | S (Docker) / M (Desktop) |
| **External PostgreSQL 16+ & 3-role setup** | [../db/setup.py](../db/setup.py), [../db/conn.py](../db/conn.py): Requires system PG install, matching `pg_dump`/`pg_restore` major versions ([../smoke.py](../smoke.py)), SCRAM TCP auth troubleshooting on Linux, and missing `postgres` role on macOS Homebrew. | Critical | S (Docker) / M (Embedded PG) |
| **Artificial Python 3.14-only hard lock** | AST-parsing all **1,859 tracked `.py` files** at `feature_version=(3, 10)` through `(3, 13)` found **0 syntax errors** and **0 Python 3.13/3.14 stdlib dependencies** (the lone 3.14 kwarg `buffersize=24` in [../../scripts/generate_set_dataset.py](../../scripts/generate_set_dataset.py) is already version-guarded). Hard rejections live only at `decklab/lib/preflight_local.py:251` (`self.version == (3, 14)`) and `decklab/lib/db_failures.py:49` (`(major, minor) != (3, 14)`). Pinned wheel floors (`psycopg[binary]==3.3.6`, `Pillow==13.0.0`, `onnxruntime==1.30.0`, optional `numpy==2.5.5`) support `>=3.11` (`>=3.12` with scanner). Windows also lacks `tzdata` in [../requirements.txt](../requirements.txt). | High | XS (<1 day) |
| **LAN HTTP blocks live phone camera scanning** | `decklab/lib/server_http.py:1114` (`ThreadingHTTPServer`) has no TLS. Phones on `http://<LAN-IP>:8642` or `http://<host>.local:8642` have `window.isSecureContext === false`, disabling `getUserMedia` (`decklab/web/collection-scan-live.js:416-418`) and forcing tap-by-tap `<input type="file" capture>` unless Cloudflare Tunnel + Access is configured. | High | S (2–3 days) |
| **Release-ZIP & macOS upgrade/backup dead ends** | `decklab/update.py:377-379` refuses release ZIP installs and `update.py:653` refuses macOS. `decklab/lib/homenet/darwin.py` and `decklab/db/schedule.py:331-333` leave macOS on DIY `launchd` plists. Settings maintenance UI (`decklab/lib/api/maintenance.py`) is read-only—no one-click backup download or restore. | High | S–M |
| **First-launch data wall & idle RAM** | Initial `cards.update()` downloads ~118 MB (`default_cards.jsonl.gz` 77.6 MB, `oracle_tags` 5.9 MB, `rulings` 4.9 MB, Spellbook `variants` 29.4 MB); card/deck routes return HTTP 503 during indexing (`decklab/lib/api/carddata.py:77-93`). Loading `index.json.gz` (16 MB; 35,065 cards / 120,283 printings) spikes Python RSS from **14.1 MB → 693.6 MB** (measured live) before PostgreSQL or Forge. | Medium–High | M (1–2 weeks) |

### B. Household, Regional, Auth & Security Coupling

- **P0 Pre-Release Safety Hazard — Unintentional AU LGS scraping:** `decklab/lib/shops/__init__.py:82,112-124` defaults unset `"shops"` to every available adapter (`mtgmate.com.au`). Any public Docker or desktop rollout before flipping the default to `shops=[]` would cause outside installs to scrape a small Australian store nightly. *(Effort: XS)*
- **AU currency/locale defaults & missing Cardmarket EUR:** `decklab/lib/currency.py:21-25` defaults to `"AUD"` (even though 30 ECB currencies + USD are already supported); `en-AU` and `A$` are hardcoded in `decklab/web/index.html:2`, `core.js:24`, and `settings-pricing.js:64,71`; `decklab/lib/card_index.py:224-226` indexes only `usd`/`usd_foil`/`usd_etched`, discarding Scryfall's native Cardmarket `eur`/`eur_foil` prices; internal DB/API fields hardcode `price_aud`/`buy_under_aud`. *(Effort: S–M)*
- **No zero-config Solo Mode & Cloudflare-only remote auth:** Without `config.json`, `lib/config.py:126-143`, `db/profiles_sync.py:89-91`, and `lib/api/settings.py:241-261` block all writes with 403 (`"Choose who you are first"`). Even with 1 profile, `lib/api/guard.py:327-338` never auto-selects it. Remote auth accepts only Cloudflare Access RS256 JWTs (`lib/access.py:226-340`, `lib/tunnel.py:231-276`), while LAN 403-blocks any non-`home` profile (`server_http.py:563-582`). *(Effort: S for Solo Mode; M for generic reverse-proxy/OIDC headers; L for built-in local passwords/sessions)*
- **Unauthenticated LAN & Windows loopback threat model:** Binding `0.0.0.0:8642` with trust-on-header `X-Deck-Lab-Viewer` (`server_http.py:482,541`) lets any device on shared Wi-Fi, dorm networks, or a Docker bridge act as a `home` admin (edits, `server.restart`, Forge CPU DoS). On Windows, `script_peer_ok()` (`server_http.py:1096`) performs no peer-UID check and `script_secret` is optional. Solo/desktop installs should bind `127.0.0.1` by default with an explicit opt-in LAN toggle until real auth exists. *(Effort: S)*
- **Pervasive `space == "home"` coupling (156 matches across 76 files):**
  - `0004_inventory.sql:87-204` has no `space_id` on `product`, `purchase_order`, `order_*`, or `watchlist_item` (all globally `home`-only); `0006_decks_accessories.sql:41` hardcodes `space_id = 'home'`.
  - `lib/profiles.py:144-156` (`home_collector()`) allows only one household editor; other home profiles become audit-only. No second shared playgroup space can be created (`profiles.py:193-220`).
  - `BEGINNER_BOX = "fdn-beginner-box"` and `pairing/` IDs are wired into 14+ modules.
  - `lib/state/space_storage.py:48-51` auto-creates an unrequested 4-row, 2,400-card unsleeved box for `home`.
  - `lib/inventory/rules.py:93-95` (`ordinary_basic`) and `lib/pool.py:33,141` silently drop non-foil basic lands assuming the household has plenty.
  - `lib/config.py:161-178` (`records_repo`) and `lib/purchases.py:90-113` reference private on-disk `magic/buylists/...` paths. *(No `pokemon/` code exists in `decklab/lib/` or `decklab/db/`—docs only.)*

### C. Missing MTG Table-Stakes

- **Binary `('casual', 'commander')` format & single legality:** Enforced in `0006_decks_accessories.sql:33`, `lib/decks/deckfile.py:17,34`, and `lib/stats/__init__.py:418-490`, while `lib/card_index.py:195` stores only `commander_legality` from Scryfall's `legalities` object. Modern, Pauper, Pioneer, Standard, Legacy, Vintage, Brawl, and Cube/Limited players cannot validate banlists, sideboard caps, or 40-card Limited sizes—missing the 1v1 formats where Forge's AI excels most. *(Effort: M)*
- **Incomplete market valuation (smaller gap than expected):** Deck Lab *already* computes per-copy exact printing+finish estimates in Collection (`api/collection_edit.py:252-277`) and missing-cards buying totals (`lib/pool.py:684-718`, `web/deck-prices.js:39-41`) across 30 currencies. The actual missing slice is small: **full deck market value** (owned + missing, `pool.py:712-719` currently sums only `missing > 0`), **total collection market value** (`api/collection.py:263-329`), and **native Scryfall `eur`/`eur_foil`**. Keep *market valuation* (table stakes for budget pods and trades) separate from *spend/cost-basis tracking* (optional/off). *(Effort: S)*
- **Shareable deck output, Binders/For-Trade & offline LGS cache:** Zero shareable deck snapshots/links (`E10-S41` deferred); no lightweight Trade Binder / For-Trade grouping; no read-only offline PWA cache for checking "Do I own this?" or buy lists at an LGS without remote tunnel setup. *(Effort: M)*

### D. Distributing Differentiators (Forge, Scanner & Ecosystem Interop)

- **Forge simulation packaging:**
  - Deck Lab's fork (`decklab` branch, +2,480/-48 lines across 39 files over `forge-2.0.16`) is required for `AiSignals`, `LibraryOrder` (`deck-order-1` shared shuffles for paired swaps), `DeckLabServe` warm workers, card logs, and pilot switches. Both Deck Lab and Forge are **GPL-3.0**, cleanly permitting redistributed prebuilt fork ZIPs/Docker images with modification notices and corresponding source commit links (and OpenJDK GPLv2+CE notices if bundling a `jlink` JRE).
  - `matt439/forge` already publishes prebuilt release ZIPs (~429 MB), and card-script overrides (`lib/forge/overrides/`, `overrides.py:66-72`) are plain `.txt` files copied at runtime (never jarred).
  - **Remaining walls:** (1) `decklab/lib/forge/simjar.py:350-509` unconditionally requires local JDK 21+ (`javac` + `jar`) to compile Deck Lab's 11 Java classes (`java/decklab/*.java`) and hashes local `javac` path + Forge JAR `mtime_ns`; (2) `update.py:200-202` skips initial Forge install; (3) `gauntlet build` is CLI-only and makes ~300 requests to EDHREC; (4) `lib/forge/config.py:49-85` reserves 6 GB + 1.5 GB/worker, clamping 8 GB laptops to 1 worker where default 2,000-game gauntlet runs take 1.5–5+ hours. *(Keep CLI-only XMage hidden/opt-in.)*
- **Card scanner packaging:**
  - Five-tier DIY dependency reality today ([SELF-HOSTING.md](../../SELF-HOSTING.md), [../requirements-scan.txt](../requirements-scan.txt)): (1) Windows OCR or Linux/macOS `tesseract-ocr` + `util-linux`; (2) CPU ONNX artwork bundle (~50 MB pinned Oracle/ManaVault release); (3) separate `--collector` flag pulling 7.9 MB PP-OCRv5 from `www.modelscope.cn` (fragile Western mirror); (4) `set-models-expanded.zip` has **no public download**—outsiders must install PyTorch + `resvg-py`, generate 285k synthetic crops, and train on a GPU ([set-recognition.md](set-recognition.md)); (5) optional CUDA / `Qwen3-VL-2B` VLM.
  - Consolidating into one installable scanner pack (artwork ONNX + mirrored PP-OCRv5 + pre-trained `set-models-expanded.zip` once comfortable with Keyrune/WotC terms) plus LAN TLS unlocks the exact-set/foil scanning differentiator for outsiders.
- **MTG ecosystem import/export interop:**
  - **Strong base:** Collection CSV import (`collection_import_formats.py:17-83`) auto-detects **9 formats** (ManaBox, Moxfield, Deckbox, Archidekt, Dragon Shield, Delver Lens, TCGplayer, Deck Lab CSV, plain text) and maps condition scales.
  - **Critical gaps:**
    1. **Zero buy-cart exports:** Buying lists (`shopping-combined.js:321`, `shopping-buying.js:136`) output plain `qty Name` only—no **TCGplayer Mass Entry**, **Cardmarket Wants**, or **Card Kingdom** cart links.
    2. **Moxfield URL import 403s & data loss (`deck_link_import.py:47-212`):** Generic `User-Agent` triggers Moxfield Cloudflare 403s, misreported as `"isn't public or couldn't be found"`; rejects unlisted URLs; drops deck title, format, and `maybeboard`/`considering`.
    3. **Lossy, additive-only collection import (`card_index.py:209-244`, `collection_import.py:129-134`):** Ignores Scryfall printing `id` (causing mismatches on The List/promos); re-importing a ManaBox CSV **doubles quantities** (no Sync/Replace diff preview); rejects name-only lists and non-UTF-8 Excel CSVs (`collection-import-sheet.js:24,43,69-99`); no Cardmarket CSV importer; `api/space_download.py:28-30` 403-blocks `home` from browser ZIP download.
    4. **Brittle deck text import/export (`decklist.py:18-34`, `deck-tools.js:28-66`):** Rejects blank-line sideboards, `SB:` lines, and Archidekt `[Category]` tags; export always emits `*F*`/`*E*` (breaks Arena) with no Moxfield/Archidekt/Arena/Forge presets.

### E. Day-0 UX, Progressive Disclosure & Repo Front Door

- **Minute 0–1 household wall:** Empty config stops at a `SELF-HOSTING.md` dead end (`app.js:271-272`). Solo 1-profile installs still force `"Who are you?"` (`app.js:605-612`), label the user `"Household collector"` (`app.js:269`), hide `"This is my device"` inside the avatar menu (`shell.js:122-131`), and auto-logout after 30 minutes (`AWAY_MINUTES = 30`, `app.js:218`).
- **Minute 1–3 friction to 60-second value:** Empty `#/library` (`library.js:688-705`) puts `"Add a precon"` (which adds cards to *owned* inventory) ahead of pasting a decklist; pasting a Moxfield URL takes 5–6 clicks; empty `#/collection` (`collection.js:821-822`) shows passive text without action buttons; 0-card collections trigger `"99 missing from recorded copies"` alarms (`deck-availability.js:181`, `library.js:489`) while the partial-collection checklist is hidden in `More`.
- **Uninstalled capability walls & solo leakage:** Clicking **Test** without Forge hits a raw CLI error wall (`gauntlet.js:222-229`) bypassing the friendlier optional card (`matchups-overview.js:310-315`), and `/api/simulations` omits Forge readiness in `why_not`. Tapping **Scan** on mobile auto-launches the camera modal (`audit-page.js:38-41`) even when HTTPS/OCR isn't configured; it should show a clear readiness/setup prompt instead. Solo users see Sleeves & deck box panels, Purchase queue, Orders & deliveries, Members/Cloudflare Access, Visits, `Switch person`, `Who sees what`, and insider jargon (`Planned list`, `Packed in this box`, `Space`).
- **Frontend bundling note (verified):** PR `#185` (`web_bundle.py:117-192`, `server_http.py:1032-1086`) already rewrites `index.html` in memory to **3 immutable gzipped requests** (`/app.css` 124 KB gz, `/theme-boot.js`, `/app.js` 961 KB gz = **~1.08 MB gz cold**). Remaining tech debt is upfront 3.50 MB raw JS parse on mobile and global-scope coupling across 152 classic scripts (native ES modules / dynamic `import()` for heavy sub-apps is a P2 improvement).
- **Repo front door:** [README.md](../../README.md) (38 lines) has zero screenshots, GIFs, or demo, leads with household orders/sleeves/PostgreSQL/Python 3.14, and buries Forge testing and exact-printing scanning.

---

## 3. Recommended Architecture: Two Apps, One Shared Engine (Zero-DB Windows `.exe`)

### Why the Core Engines Already Decouple Cleanly

A direct dependency audit across all ~80 core engine modules (`decklab/lib/cards.py`, `card_index.py`, `forge/`, `gauntlet/`, `stats/`, `goldfish/`, `scan*.py`, `set_model_bundle.py`) confirms that the natural product boundary already exists in code:

- **Zero PostgreSQL imports in the core engines:** None of `cards.py`, `card_index.py`, `forge/`, `gauntlet/`, `stats/`, `goldfish/`, `scan*.py`, or `set_model_bundle.py` import `decklab.db`, `psycopg`, `spaces`, or `profiles`.
- **Tiny peripheral coupling only:** The scanner has zero DB/household imports (only 3 utility constants/helpers: `atomic_write`, `MAX_IMAGE`, and `inventory.rules` in `scan_vlm_resolve.py:16`). `stats/`, `goldfish/`, `gauntlet/`, and `forge/` touch household state only in `forge/field_policy_overlay.py` (household played-field overlays), `forge/field.py:434`, and CLI `__main__.py` wrappers.
- **Zero external OCR install on Windows:** [../lib/scan.py](../lib/scan.py) already uses Windows 10/11's built-in `Windows.Media.Ocr` via PowerShell.
- **No database server needed for the companion:** Active scan sessions, scratch decks imported from ManaBox/Moxfield, settings, and Forge run history fit cleanly in local files or a single Python stdlib `sqlite3` file under `%LOCALAPPDATA%`.

Keeping **one shared engine** (either two entrypoints/frontends in this repo or an extracted core package) guarantees every Forge, Scryfall, or scanner improvement made for Matt's household automatically benefits the public companion without maintaining forked code.

### Zero-DB Windows `.exe` Packaging Blueprint

Ship a standard **Windows installer (`Setup.exe` via Inno Setup)** or **portable ZIP** wrapping a **`--onedir` launcher `.exe`** (avoid PyInstaller `--onefile`, which extracts hundreds of MB to `%TEMP%` on every launch and triggers antivirus heuristics):

1. **Base app (~70–100 MB download):**
   - Embedded Python runtime + `Pillow` + CPU-only `onnxruntime` / `opencv-python-headless` / `numpy` (no PyTorch).
   - Thin local server bound to `127.0.0.1` + focused 2-tab UI (**Test & Tune Decks** + **Precision Scanner**) with a system-tray icon (auto-opens browser on `http://127.0.0.1:<port>`, or renders in an Edge WebView2 window via `pywebview`).
   - Direct Scryfall `/bulk-data` streaming on first launch into a local cache (ideally SQLite FTS5 so idle RAM stays <80 MB instead of ~694 MB).
2. **Optional 1-click in-app packs (downloaded to `%LOCALAPPDATA%`, or bundled in a "Full" installer):**
   - **Scanner Model Pack (~60–90 MB):** Oracle artwork ONNX + PP-OCRv5 collector reader (mirrored off `modelscope.cn`) + pre-trained `set-models-expanded.zip`.
   - **Forge Simulation Pack (~200–250 MB compressed / ~480 MB unpacked):** Prebuilt `matt439/forge` + CI-precompiled `decklab-sim.jar` + minimal **`jlink` Java 21 JRE (~50 MB)** + zero-EDHREC starter gauntlet (MIT MTGJSON precons + GPL-3.0 Forge bundled decks). **Zero Java/JDK install required.**

### Four Realistic `.exe` Gotchas to Plan For

1. **Refactor `simjar.py:350-509` once:** Currently refuses to run without local `javac.exe` and `jar.exe`. Updating it to verify and load a CI-precompiled `decklab-sim.jar` by `source_sha256` + Forge build is the single unlock that replaces a full JDK with a ~50 MB `jlink` JRE. *(Note: `forge/experiment.py:826` is the lone `sys.executable` subprocess in the core and is not needed for user deck testing.)*
2. **Windows Defender SmartScreen:** Unsigned `.exe` installers trigger the *"Windows protected your PC"* prompt (*More info → Run anyway*). Acceptable for early GitHub/`r/EDH` testers; later, **Azure Trusted Signing** (~USD $10/month) or **Winget / Scoop** distribution removes the friction.
3. **Phone live camera over Wi-Fi (HTTPS requirement):** USB/desktop webcams and phone-as-webcam tools (Phone Link, Camo) work immediately on `http://127.0.0.1` (`localhost` is a secure context). Live `getUserMedia` from a phone browser on Wi-Fi still requires HTTPS; the `.exe` should default to tap-to-capture photos on plain HTTP and offer optional local TLS / Tailscale / QR-code tunnel setup for live Wi-Fi viewfinder scanning.
4. **Lossless ManaBox CSV round-trip:** Index Scryfall printing `id` in [../lib/card_index.py](../lib/card_index.py) so exported ManaBox CSVs carry exact `Scryfall ID`, `Set code`, `Collector number`, `Foil` (`normal`/`foil`/`etched`), `Quantity`, and `Condition` with zero guesswork on re-import.

---

## 4. Architectural Trade-Offs & Legal Traps (If Generalizing the Full App Instead)

### PostgreSQL vs. SQLite vs. Docker (Only Relevant to Full-ERP Self-Hosting)

The full household app is deeply coupled to PostgreSQL: **98 non-test Python files (~27,881 LOC)** touch SQL/Postgres, alongside **33 migrations (1,125 LOC)** creating **48 tables across 3 schemas** (`public`, `audit`, `ops`), **65 PL/pgSQL audit triggers**, 3 roles with column-level grants, `text[]` arrays + GIN indexes, `jsonb` operators, `DEFERRABLE INITIALLY DEFERRED` constraints, `DISTINCT ON`, `pg_advisory_lock`, and `pg_export_snapshot()` / `pg_dump -Fc`.

| Option | Effort | Verdict |
|---|---|---|
| **(a) Rewrite household ERP DB to SQLite / Dual-Backend** | XL (4–8+ weeks + ongoing maintenance tax) | **Do NOT do.** Maintaining parity across 33 migrations, 65 audit triggers, and 1,897 DB tests is not justified—especially when the companion `.exe` needs no ERP DB at all. |
| **(b) Official Docker Compose for Full ERP (App + `postgres:18`)** | S (3–5 days) | **Best fallback if ever releasing the full household app.** Zero SQL rewrite; needs `DECKLAB_ALLOWED_HOSTS` (`server_http.py:249`), `DECKLAB_DB_*` env vars, container-safe `same_device_problem` (`backup.py:344`), and graceful `homenet`/restart detection. |
| **(c) Read-Only Local SQLite FTS5 for Card Index Only** | M (1–2 weeks) | **Recommended for both apps.** Replaces `cards.py`'s 694 MB in-memory JSON dict with a local SQLite FTS5 card cache, cutting idle RAM to <80 MB and eliminating startup 503 waits. |

### Third-Party Data Redistribution & Legal Traps (Applies to Both Paths)

- **Do NOT bundle scraped EDHREC JSONs in GitHub Releases:** EDHREC (Space Cow Media) has no public API and forbids automated harvesting/redistribution; hundreds of external installs running `gauntlet build` (~300 requests each to `json.edhrec.com`) also risk User-Agent blocking. **Safe alternative:** Ship a zero-fetch starter gauntlet built purely from **MIT-licensed MTGJSON** precons and **GPL-3.0 Forge** bundled decks (`quest/commanderprecons`, `quest/duels`, `quest/precons`), keeping EDHREC optional.
- **Do NOT mirror static Scryfall bulk dumps in GitHub Releases:** Scryfall expects apps to fetch `/bulk-data` directly under WotC's Fan Content Policy (and prices go stale after 24 hours). Stream and index `/bulk-data` directly on first launch with non-blocking UI progress. *(Commander Spellbook is MIT.)*

---

## 5. Concrete Phased Roadmap

### Recommended Primary Path: Public ManaBox Companion `.exe` (Shared Engine)

#### Phase 1 — Shared-Engine Readiness & Interop (~1.5–2 weeks)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P0** | Decouple the 5 tiny household/utility touches in core engines (`field_policy_overlay.py`, `scan_vlm_resolve.py:16`, `atomic_write`, `MAX_IMAGE`) behind clean interfaces so `cards`, `stats`, `forge`, `gauntlet`, and `scan*` import cleanly with zero `db`/`psycopg` dependency | `lib/forge/field_policy_overlay.py`, `lib/scan_vlm_resolve.py`, `lib/scan_diagnostics.py`, `lib/scan_printing_*.py` | S (2–3d) |
| **P0** | Zero-JDK Forge: precompile `decklab-sim.jar` in CI (bundle into `matt439/forge` releases + ~50 MB `jlink` Java 21 JRE), refactor `simjar.py:350-509` to load prebuilt JAR by `source_sha256`, ship zero-EDHREC starter gauntlet (MTGJSON + Forge bundled decks), add **Quick check** preset for 1–2 worker laptops | `lib/forge/simjar.py`, `lib/forge/config.py`, `lib/gauntlet/`, `matt439/forge` CI | M (1w) |
| **P0** | Lossless ManaBox & Moxfield/Archidekt round-trip: index Scryfall printing `id` + native `eur`/`eur_foil` in `card_index.py`; add exact **ManaBox CSV exporter** (`Scryfall ID`, `Set code`, `Collector number`, `Foil`, `Quantity`, `Condition`); fix Moxfield 403/unlisted/title/format/maybeboard import; broaden `decklist.py` for blank-line sideboards, `SB:`, Archidekt `[Category]`; add clean Moxfield/Archidekt/Arena/Forge deck exports | `lib/card_index.py`, `lib/deck_link_import.py`, `lib/decks/decklist.py`, new ManaBox CSV exporter | S–M (4–5d) |
| **P1** | Single-step Scanner Model Pack: fold `--collector` (PP-OCRv5 mirrored off `modelscope.cn`) + pre-trained `set-models-expanded.zip` (subject to Keyrune/WotC comfort) into one downloadable pack | `lib/scan_model.py`, `lib/set_model_bundle.py`, release assets | S (2–3d) |

#### Phase 2 — Focused Companion App & Windows `.exe` Release (~2–3 weeks)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P0** | Build thin zero-DB Companion server & 2-tab UI (**Test & Tune Decks** + **Precision Scanner**), storing scratch decks, scan batches, and Forge results in `%LOCALAPPDATA%` files / stdlib `sqlite3`, with optional read-only ManaBox collection CSV drop-in (owned swap highlights + multi-deck overlap) and TCGplayer/Cardmarket/Card Kingdom buy-cart export for missing cards | New companion entrypoint + thin web UI reusing shared engine APIs | M (1–1.5w) |
| **P0** | Package Windows `--onedir` `.exe` + Inno Setup installer (embedded Python + CPU ONNX/OpenCV/Pillow + Windows OCR + tray icon opening `http://127.0.0.1:<port>` + 1-click in-app downloads for Forge Pack and Scanner Pack, or "Full" installer); relax Python version gate to `>=3.11` (`>=3.12` with scanner) and include `tzdata` | Packaging scripts, Inno Setup script, `lib/preflight_local.py`, `lib/db_failures.py` | M (1w) |
| **P0** | Launch-ready public front door: visual `README.md` with screenshots/GIFs of Forge Gauntlet, Paired Swap Testing, and Exact-Printing/Foil Scanning (including `E7-S32` verified copies/hour benchmark vs. ManaBox) | `README.md` (or companion repo `README.md`) | S (2d) |

#### Phase 3 — Polish, Performance & Broader Reach (~3–4 weeks, post-feedback)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P1** | Read-only local SQLite FTS5 card index (cuts idle RAM from ~694 MB to <80 MB and removes startup 503 waits for both apps) | `lib/card_index.py`, `lib/cards.py` | M (1–2w) |
| **P1** | All Standard MTG Formats & Legality (persist full Scryfall `legalities` dict; add Standard, Pioneer, Modern, Pauper, Legacy, Vintage, Brawl, Limited, Cube alongside Commander and Casual) | `lib/card_index.py`, `lib/stats/` | M (1w) |
| **P1** | Seamless Wi-Fi Phone Scanning UX (optional local TLS cert / Tailscale / QR-code launcher on top of tap-to-capture and `localhost` webcam modes) | Companion server + UI | S (2–3d) |
| **P2** | Windows code signing (Azure Trusted Signing / Winget), Docker & Linux/macOS companion builds, and upstreaming neutral Forge patches (`AbstractMulligan`, virtual-thread AI, `AITimeoutTracker`, `LibraryOrder`) to Card-Forge | CI/release pipeline, `matt439/forge` | M |

### Note: If Also Keeping the Full Household App Publicly Self-Hostable
If Matt ever wants the full PostgreSQL household app itself to stay safely runnable by outside self-hosters, only four small P0 hygiene items are needed on the main app: (1) default `shops=[]` in `lib/shops/__init__.py` so outside installs never scrape `mtgmate.com.au`; (2) default currency to `USD`/locale; (3) relax the Python 3.14 lock to `>=3.11` + add `tzdata`; and (4) split NAS/Cloudflare/Wakegate out of `SELF-HOSTING.md` into `ADVANCED-OPS.md` alongside a minimal Docker Compose file.

---

## 6. Open Product Decisions

1. **Repo & packaging structure:** Should the public companion live as a **second entrypoint/package inside this repo** (easiest shared-engine iteration, separate GitHub release asset for the `.exe`) or in a **separate companion repo** importing the shared engine?
2. **Installer tiers:** Ship a **lean base `.exe` (~80 MB)** with 1-click in-app downloads for the Forge Pack (~220 MB) and Scanner Pack (~80 MB), a single **"All-in-One" installer (~350 MB)**, or both?
3. **Read-only ManaBox collection overlay:** Include an optional **"Drop ManaBox collection CSV"** overlay in the companion so users get owned-card swap suggestions and multi-deck missing-card deduplication without turning the companion into a persistent inventory app?
4. **Scanner release & benchmark:** Confirm comfort with publishing pre-trained `set-models-expanded.zip` (Keyrune/WotC trademark notice) in the Scanner Pack, and run the `E7-S32` known-stack trial to capture a concrete **"verified exact printing + finish copies/hour vs. ManaBox"** benchmark for the launch README.

---

## 2026-12-17 Update: Three-Product Split & Option 1 Naming

After building the initial two-tab Windows `.exe` prototype (`dist/DeckLab/`), a follow-up investigation across binary size, real-world scanning workflows, and mobile browser feasibility reversed the decision to bundle PC-tethered scanning inside `DeckLab.exe`.

### Measured Binary Size Breakdown (`dist/DeckLab/`)

Inspecting the initial prototype (`800` files, **232.30 MiB unpacked / 94.55 MiB zip**) showed that **80.7% (~81%) of unpacked weight** existed solely for the scanner:

| Component | Unpacked MiB | % Unpacked | ZIP MiB | % ZIP | Notes |
|---|---:|---:|---:|---:|---|
| `cv2` / OpenCV | 125.14 | 53.9% | 46.88 | 49.6% | `cv2.pyd` (85.86) + full FFmpeg DLL (39.27) for still photos |
| `onnxruntime` | 35.84 | 15.4% | 13.08 | 13.8% | `onnxruntime_pybind11_state.pyd` + `onnxruntime.dll` |
| `numpy` | 26.48 | 11.4% | 8.89 | 9.4% | `libscipy_openblas64` (19.64) + umath |
| Python runtime + stdlib + CRT | 21.02 | 9.0% | 8.76 | 9.3% | `python314.dll`, `libssl-3`/`libcrypto-3`, `sqlite3.dll` |
| `PIL` / Pillow | 12.87 | 5.5% | 6.56 | 6.9% | Only non-scan caller was `tray.py` (`_avif.pyd` alone = 7.53 MiB) |
| `DeckLab.exe` (bootloader + PYZ) | 9.81 | 4.2% | 9.64 | 10.2% | Core Python bytecode + `pystray` |
| `decklab/` assets + `tzdata` | 1.14 | 0.5% | 0.73 | 0.8% | Forge overrides/Java/`decklab-sim.jar`, web UI, fonts, zoneinfo |
| **Prototype Total** | **232.30** | **100%** | **94.55** | **100%** | **800 files** |

- Dropping `cv2`, `onnxruntime`, and `numpy` (zero Forge/stats/deck modules import them) cuts the build to **43.10 MiB unpacked (-81.4%) / ~24.0 MiB zip (-74.6%)**.
- Replacing `Pillow` + `pystray` in `tray.py` with a stdlib Win32 `ctypes` `Shell_NotifyIconW` tray icon cuts the build further to **~29.6 MiB unpacked (-87.3%) / ~17 MiB zip (-82.2%)**.
- Removing scanner/LAN/TLS code (`tls.py`, `scan_service.py`, `scanner-tab.js`, `scan_batches`/`scan_items`, LAN ACLs) also eliminates **2,175 LOC (31.9%)** of companion code and removes the entire `0.0.0.0` bind, Windows Firewall prompt, self-signed TLS cert warning, and QR pairing surface.

### Option 1 Naming: Three Focused Products

Deck Lab adopts **Option 1** naming so each workflow runs on its native device with zero cross-contamination:

1. **Deck Lab Home:** Matt's self-hosted PostgreSQL household server (`decklab/server.py`, `decklab/web/`, `decklab/db/`), keeping full collection ERP, orders/deliveries, sleeves & boxes, storage maps, Cloudflare Access, and household camera audits.
2. **Deck Lab (`DeckLab.exe`):** Lean (~17–24 MiB zip), strictly `127.0.0.1` Windows desktop app (`decklab/companion/`) focused exclusively on **Deck Analysis**, **11-format legality**, **Forge AI testing** (Gauntlet, Paired A/B Swaps, 4-Player Pods), and **Moxfield / Archidekt / ManaBox interop** (plus read-only ManaBox collection overlay & multi-deck buy lists).
3. **Deck Lab Scanner:** Separate zero-PC phone PWA linked to ManaBox and Deck Lab via lossless ManaBox CSV—eliminating the PC-on-same-Wi-Fi dealbreaker that breaks ~85% of real-world card scanning (pack cracks, LGS trades, couch sorting, and phone-mounted bulk scanning).

### Zero-PC PWA Scanner Spike Decision

Rather than keeping PC-tethered scanning in `DeckLab.exe` or jumping straight into a multi-month native mobile app, public scanning is gated on a **static PWA spike (`onnxruntime-web`)**:

- All 6 ONNX scanner models (`detector`, `embed`, `search`, `en_PP-OCRv5_rec_mobile`, `code`, `symbol`) total **49.04 MiB raw (43.57 MiB gzipped)**, use 100% standard opset 14–17 ops with zero custom ops, and need only ~82.7 MiB native ORT RAM.
- Hosting as a static HTTPS PWA (e.g. Cloudflare Pages with `COOP`/`COEP` headers) gives instant `getUserMedia` camera access with zero PC, zero firewall prompts, and offline caching, reusing Deck Lab's browser viewfinder while porting constrained CTC decoding and grayscale foil dot/star geometry to a pure JS Web Worker.
- Committing to a full public **Deck Lab Scanner** release is explicitly gated on physical iPhone Safari spike validation (confirming steady memory under iOS Jetsam limits with sequential model loading, acceptable `PP-OCRv5` title accuracy, and `<500 ms/card` throughput).

