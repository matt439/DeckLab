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

**Recommended positioning:** **Companion first, hub second** — *"The Local MTG Deck Testing Lab & Multi-Deck Inventory."* Let a newcomer paste a Moxfield/Archidekt URL and run mana + Forge benchmarks in 60 seconds with an empty collection, or drop in a ManaBox CSV to solve multi-deck copy overlap and buying—without demanding an immediate divorce from cloud tools.

**Recommended rollout:** Fix pre-release safety bugs first (**Phase 0**, ~1 week), ship an official **Docker Compose + 1-click Forge + bundled Scanner + Solo Mode** wedge for `r/selfhosted` and technical `r/EDH` brewers (**Phase 1**, ~2–3 weeks), close core paper-MTG table-stakes and two-way ecosystem interop (**Phase 2**, ~3–4 weeks), and then package a **portable desktop bundle with embedded relocatable PostgreSQL** plus a read-only SQLite card cache for non-technical players (**Phase 3**, ~4–6 weeks).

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

## 3. Architectural Trade-Offs & Traps to Avoid

### PostgreSQL vs. SQLite vs. Docker vs. Embedded Postgres

Deck Lab is deeply coupled to PostgreSQL: **98 non-test Python files (~27,881 LOC)** touch SQL/Postgres, alongside **33 migrations (1,125 LOC)** creating **48 tables across 3 schemas** (`public`, `audit`, `ops`), **65 PL/pgSQL audit triggers**, 3 roles with column-level grants, `text[]` arrays + GIN indexes, `jsonb` operators, `DEFERRABLE INITIALLY DEFERRED` constraints, `DISTINCT ON`, `pg_advisory_lock`, and `pg_export_snapshot()` / `pg_dump -Fc`.

| Option | Effort | Verdict |
|---|---|---|
| **(a) Rewrite user DB to SQLite / Dual-Backend** | XL (4–8+ weeks + ongoing maintenance tax) | **Do NOT do.** Maintaining parity across 33 migrations, 65 audit triggers, and 1,897 DB tests is a huge drag for little benefit once Docker/embedded Postgres hides the DB. |
| **(b) Official Docker Compose (App + `postgres:18` + auto-init)** | S (3–5 days) | **Build first (Phase 1).** Zero SQL rewrite; eliminates Python/PG/pgpass/Tesseract/macOS friction immediately for self-hosters. Needs 4 small fixes: `DECKLAB_ALLOWED_HOSTS` (`server_http.py:249`), `DECKLAB_DB_*` env vars, container-safe `same_device_problem` (`backup.py:344`), and graceful `homenet`/restart detection. |
| **(c) Embedded/Relocatable Postgres + `uv` Desktop Bundle** | M (2–3 weeks) | **Build second (Phase 3) after validating demand.** Private `initdb`/`pg_ctl` on a dedicated port + `uv`-managed Python + tray launcher (avoid PyInstaller, which breaks `sys.executable` subprocesses). Watch code-signing costs (Windows SmartScreen + macOS Gatekeeper/notarization, ~$99/yr Apple Dev + Windows signing cert); lead with GHCR Docker + `winget`/`Homebrew`/`uv` first. |
| **(d) Read-Only Local SQLite FTS5 for Card Index Only** | M (1–2 weeks) | **Recommended (Phase 3).** Keep PostgreSQL for user data, but replace `cards.py`'s 694 MB in-memory JSON dict with a local SQLite FTS5 card cache to drop idle server RAM to <80 MB and remove startup 503 walls. |

### Third-Party Data Redistribution & Legal Traps

- **Do NOT bundle scraped EDHREC JSONs in GitHub Releases:** EDHREC (Space Cow Media) has no public API and forbids automated harvesting/redistribution; hundreds of external installs running `gauntlet build` (~300 requests each to `json.edhrec.com`) also risk User-Agent blocking. **Safe alternative:** Ship a zero-fetch starter gauntlet built purely from **MIT-licensed MTGJSON** precons and **GPL-3.0 Forge** bundled decks (`quest/commanderprecons`, `quest/duels`, `quest/precons`), keeping EDHREC optional.
- **Do NOT mirror static Scryfall bulk dumps in GitHub Releases:** Scryfall expects apps to fetch `/bulk-data` directly under WotC's Fan Content Policy (and prices go stale after 24 hours). Stream and index `/bulk-data` directly on first launch with non-blocking UI progress. *(Commander Spellbook is MIT.)*

---

## 4. Concrete Phased Roadmap

### Phase 0 — Pre-Release Safety & Quick Wins (~1 week)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P0** | Disable AU shop scraping by default (`shops=[]`); default currency to `USD`/locale; remove hardcoded `en-AU`/`A$` | `lib/shops/__init__.py`, `lib/currency.py`, `web/core.js`, `web/index.html`, `web/settings-pricing.js` | XS |
| **P0** | Relax Python 3.14 lock to `>=3.11` (`>=3.12` with scanner) and add `tzdata` for Windows | `lib/preflight_local.py`, `lib/db_failures.py`, `lib/preflight.py`, `decklab/requirements.txt` | XS |
| **P0** | Default Solo Mode (auto-provision/auto-enter 1 profile, disable 30-min idle logout) + bind `127.0.0.1` by default (opt-in LAN toggle) | `lib/config.py`, `lib/api/guard.py`, `lib/server_http.py`, `web/app.js` | S |
| **P0** | Rewrite `README.md` with visual screenshots/GIFs leading with Analysis, Forge Gauntlet, Multi-Deck Allocation & Exact-Printing Scanning; split NAS/Cloudflare/Wakegate out of `SELF-HOSTING.md` into `ADVANCED-OPS.md` | `README.md`, `SELF-HOSTING.md`, `ADVANCED-OPS.md` | S |

### Phase 1 — Homelab & Brewer Wedge: 1-Command Docker + 1-Click Forge + Bundled Scanner (~2–3 weeks)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P0** | Official `docker-compose.yml` + GHCR image (App + `postgres:18` + auto `db setup`/`migrate` + optional `forge` & `scanner` profiles) | `Dockerfile`, `docker-compose.yml`, `lib/server_http.py:249`, `db/backup.py:344`, `db/conn.py` | S (3–5d) |
| **P0** | Zero-JDK Forge: precompile `decklab-sim.jar` in CI (bundle into `matt439/forge` release ZIPs + optional `jlink` JRE), refactor `simjar.py` to load prebuilt JAR by `source_sha256`, add `forge install` CLI/Settings button, ship zero-EDHREC starter gauntlet (MTGJSON + Forge bundled decks), add **Quick check** preset for 1–2 worker laptops | `lib/forge/simjar.py`, `lib/forge/config.py`, `update.py`, `lib/gauntlet/`, `matt439/forge` CI | M (1–1.5w) |
| **P0** | 60-second Day-0 onboarding & progressive disclosure: paste decklist/URL + sample deck on empty `#/library`; paste box + name-only support + buttons on empty `#/collection`; suppress missing-card alarms on empty collections; replace Forge CLI error wall with add-on card; show clean Scan readiness prompt instead of auto-launching camera; move Orders/Deliveries/Purchase Queue, Sleeves/Boxes, Storage Map, Members, Visits behind opt-in toggles | `web/library.js`, `web/collection.js`, `web/collection-import-sheet.js`, `web/editor-import.js`, `web/deck-availability.js`, `web/gauntlet.js`, `web/audit-page.js`, `web/settings.js` | S–M (1w) |
| **P1** | Optional LAN TLS (`--tls-cert`/`--tls-key` on `server_http.py`) + Caddy / Tailscale Serve recipe in Docker docs to unlock live phone scanning without Cloudflare | `lib/server_http.py`, `SELF-HOSTING.md` | S (2–3d) |
| **P1** | Single-step Scanner Model Pack: fold `--collector` (PP-OCRv5 mirrored off `modelscope.cn`) + pre-trained `set-models-expanded.zip` (subject to Keyrune/WotC comfort) into one `scan_model install` / Docker profile | `lib/scan_model.py`, `lib/set_model_bundle.py`, release assets | S |
| **P1** | In-app Backup Download in Settings + remove `home` 403 block on `space_download.py` + release-ZIP self-updater (`E11-S51`) | `lib/api/maintenance.py`, `lib/api/space_download.py`, `decklab/update.py` | S–M |

### Phase 2 — Broad Paper-MTG Table-Stakes & Ecosystem Interop (~3–4 weeks)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P0** | Two-way Ecosystem Buying & Deck Interop: **TCGplayer Mass Entry**, **Cardmarket Wants**, and **Card Kingdom** export/cart links; fix Moxfield 403/unlisted/title/format/maybeboard import; broaden `decklist.py` for blank-line sideboards, `SB:`, Archidekt `[Category]`; add clean Moxfield/Archidekt/Arena/Forge export presets | `lib/deck_link_import.py`, `lib/decks/decklist.py`, `web/shopping-combined.js`, `web/shopping-buying.js`, `web/deck-tools.js` | S–M |
| **P1** | Lossless Collection Sync: index Scryfall printing `id` + native `eur`/`eur_foil` in `card_index.py`; add **Sync/Replace (diff preview)** CSV import mode alongside additive merge; Cardmarket CSV importer; make non-foil basic land tracking opt-in | `lib/card_index.py`, `lib/api/collection_import.py`, `lib/inventory/rules.py` | M |
| **P1** | All Standard MTG Formats & Legality: persist full Scryfall `legalities` dict; replace binary `('casual', 'commander')` lock with editable `format` (`commander`, `standard`, `pioneer`, `modern`, `pauper`, `legacy`, `vintage`, `brawl`, `limited`, `cube`, `casual`) + optional legality toggle | `0006_decks_accessories.sql` (new migration), `lib/card_index.py`, `lib/decks/deckfile.py`, `lib/stats/` | M |
| **P1** | Full Deck & Collection Market Value Totals (separate from spend/cost-basis) + lightweight Binders / For-Trade grouping | `lib/pool.py`, `lib/api/collection.py`, `web/deck-prices.js`, `web/collection.js` | S–M |
| **P1** | Generic Self-Hosted Auth (reverse-proxy/OIDC headers for Authelia/Authentik/Tailscale + optional local passwords), static shareable deck snapshots, and read-only offline PWA cache for LGS phone lookups | `lib/access.py`, `lib/server_http.py`, `web/manifest.webmanifest` + service worker | M |

### Phase 3 — Mainstream Non-Technical Adoption (~4–6 weeks, once Phase 1–2 validate demand)

| Pri | Item | Key Files / Scope | Effort |
|---|---|---|---|
| **P1** | Portable Desktop Bundle with Embedded Relocatable PostgreSQL (`initdb`/`pg_ctl` on private port + `uv` Python + tray launcher for Windows/macOS/Linux; `E11-S50`/`S57` evolved) | Installer/launcher packaging | M (2–3w) |
| **P2** | Read-only local SQLite FTS5 card index (drops idle server RAM from ~694 MB to <80 MB and eliminates startup 503 waits) | `lib/card_index.py`, `lib/cards.py` | M (1–2w) |
| **P2** | Lazy-load heavy frontend sub-apps (scanner, receipts, assembly, `activity-undo.js`) via native ES modules / dynamic `import()` to cut mobile JS parse and untangle global-scope coupling | `decklab/web/`, `lib/web_bundle.py` | M |
| **P2** | Upstream neutral Forge patches (`AbstractMulligan` sleep, virtual-thread AI eval, `AITimeoutTracker`, generic `LibraryOrder`/listener hooks) to Card-Forge to reduce fork maintenance drift | `matt439/forge` | M |

---

## 5. Open Product Decisions

Before converting this roadmap into stories in [stories.md](stories.md) and [TODO.md](../../TODO.md), four deliberate choices in [AGENTS.md](../../AGENTS.md) and [personas.md](personas.md) need explicit confirmation:

1. **Distribution wedge:** Start with the **Docker Compose + 1-click Forge + bundled Scanner** wedge to get the first external users quickly, or invest directly in a **standalone desktop app** first?
2. **Reversing the 3 anti-persona exclusions:** Approve adding (a) **full deck & collection market value totals** (while keeping *spend/cost-basis tracking* off or opt-in), (b) **all standard MTG formats & banlists** alongside Casual 60, and (c) **shareable static deck exports/snapshots**?
3. **Opt-in household modules:** Move Orders/Deliveries/Purchase Queue, Sleeves/Boxes/Storage Map, and multi-user Spaces/Visits behind **opt-in feature flags** (kept on for existing household configs, off by default on fresh installs)?
4. **Scanner release & benchmark:** Confirm comfort with publishing pre-trained `set-models-expanded.zip` (Keyrune/WotC trademark notice) in a bundled scanner pack, and use the `E7-S32` known-stack trial to publish a concrete **"verified exact printing + finish copies/hour vs. ManaBox"** benchmark in [README.md](../../README.md).
