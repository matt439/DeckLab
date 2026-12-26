# Deck Lab

Deck Lab is a public repository containing two standalone **Magic: The Gathering** tools:

1. **Deck Lab Simulator** (`decklab/companion/`): a lean, localhost-only desktop app (`DeckLab.exe`) for Forge AI deck simulations and ManaBox/Moxfield/Archidekt deck interop.
2. **Deck Lab Scanner** (`decklab/scanner_pwa/`): a zero-PC, offline mobile PWA running 6 ONNX models in-browser for physical card scanning (set + foil detection) and ManaBox collection/deck auditing.

The retired self-hosted household server (PostgreSQL, web app, wakegate, Cloudflare Worker, systemd) is archived permanently at git tag `full-app-final`.

## Public Repo Privacy Rules

- **Never commit personal data here:** no real names beyond Matt's, no real email addresses, no real domains, LAN IPs, MAC addresses, Cloudflare account/zone IDs, or personal card collection exports.
- Use `example.com` for any test emails or hosts.
- `python scripts/audit_public_repo.py --check` runs in CI (`lint.yml`) and fails on non-example email addresses, non-placeholder Wrangler config hosts/IDs, age private keys, or any configured personal values from a local gitignored `decklab/config.json`.

## Repository Layout

```
.github/workflows/
  tests.yml                       # Fixture suite in 2 shards each on Windows & Linux (required check: `tests`)
  lint.yml                        # Ruff, source-length guard, public-repo audit (required check: `ruff`)
  scanner-pages-deploy.yml        # Scanner PWA Cloudflare Pages build & deploy workflow
  companion-release.yml           # Draft Windows GitHub Release for DeckLab.exe with provenance attestation
docs/
  set-model-training.md           # Set-code & set-symbol ONNX dataset, training, eval & bundling guide
decklab/
  assets/
    fonts/                        # Subset Figtree & JetBrains Mono .woff2 webfonts
    fonts-licences/               # SIL OFL 1.1 licences and fontTools subsetting notes
    icons/                        # Shared brand PNG icons (favicon, PWA & iOS icons)
  companion/                      # Deck Lab Simulator desktop app (Python stdlib HTTP + SQLite + web UI)
    requirements-companion.txt    # Pinned runtime dependency (tzdata) for Simulator
    web/                          # Simulator HTML, CSS, JS, and symbols.js
  scanner_pwa/                    # Deck Lab Scanner offline mobile PWA (HTML/CSS/JS + Service Worker)
    camera/                       # Live camera engine modules bundled into dist/scanner-pwa/camera/
    worker/                       # Pure ES modules for CTC decoding, footer geometry & candidate ranking
  lib/
    cards.py, card_index.py       # Scryfall card/printing index & lookup
    decks/                        # Decklist parsing helpers
    forge/                        # Forge AI simulation engine (`cli/`, `experiment/`, `pool/`, `runner/`, `variants/` + core)
    gauntlet/                     # Sparring gauntlet catalogue, EDHREC/MTGJSON precon sources, tagging, sampling
    interop/                      # ManaBox CSV (exact 7 official Condition tokens), deck export, link imports, buy carts
    scan/                         # Core ONNX card/set-model runtime, bundle & crop helpers
      eval/                       # Offline scanner/printing evaluation & OCR helpers (not imported by core `scan/`)
    stats/                        # Mana curve, colour sources, Commander bracket & combo analysis
  tests/                          # Unittest fixture suite (run via scripts/test_fixtures.py or scripts/test_shard.py)
    simulator/                    # Deck Lab Simulator API, core, Forge runner, interop, build & release tests
    forge/                        # Forge engine, simjar, lifecycle, checkpoints, pilots & experiment tests
    scanner_pwa/                  # Scanner PWA shell, asset-build & ManaBox Audit Mode tests
    scan_ml/                      # ONNX scanner runtime, set-model bundle, dataset & eval tests
    shared/                       # Shared domain library tests (cards, combos, commander, gauntlet, stats)
    ci/                           # CI change selection, fixture runner, sharding, audit & supply-chain tests
    fixtures/                     # Shared offline test fixtures
  simulation.json                 # Shared Forge simulation presets and pilot settings
  simulation.example.json         # Clean template for simulation.local.json overrides
  requirements-scan.txt           # Optional CPU runtime/eval & PWA asset-build deps (Pillow, NumPy, ORT, OpenCV; PyTorch separate for training)
scripts/
  set_models/                     # Set-code & set-symbol ONNX CLI pipeline (`lib/` holds non-CLI helpers)
    lib/                          # Shared catalogue, dataset, geometry & metrics helpers
    data/printed-promo-codes.jsonl # 190 manually transcribed promo-printing footer observations
  build_companion_exe.py          # PyInstaller Windows .exe packager + smoke test
  companion_launcher.py           # PyInstaller entrypoint for DeckLab.exe
  decklab_companion.spec          # PyInstaller spec (strictly excludes DB/ML bloat)
  release_notes_companion.py      # Generates GitHub Release notes for DeckLab.exe
  build_scanner_pwa_assets.py     # Builds static dist/scanner-pwa/ bundle (gzip lookups, ONNX, ORT WASM)
  build_simjar.py                 # Precompiles decklab-sim.jar against a Forge install
  audit_source_lengths.py         # Guard: owned source files must stay <= 800 lines
  audit_public_repo.py            # Guard: no personal emails/domains, Wrangler IDs, or age keys
  batch_receiver.py               # Optional zero-dependency HTTPS-friendly NAS receiver for Audit Batch .zip uploads
  ci_changes.py                   # Docs-only / already-tested-PR CI change selector
  test_fixtures.py                # Default safe fixture test runner (accepts dotted names like decklab.tests.ci.test_source_lengths)
  test_shard.py                   # Balanced CI shard runner (uses scripts/test_weights.json)
```

## Conventions & Guardrails

- **Source length limit:** Every owned `.py`, `.js`, `.css`, `.html`, `.java`, `.ps1`, and `.spec` file must stay at or below **800 lines** (`python scripts/audit_source_lengths.py --check`).
- **Supply-chain pins:** GitHub Actions in `.github/workflows/` must stay pinned to full 40-char commit SHAs with `# vX.Y.Z` trailing comments (`decklab/tests/ci/test_supply_chain.py`).
- **ManaBox CSV Condition enum:** Always emit ONLY ManaBox's 7 exact official lowercase Condition tokens (`mint`, `near_mint`, `excellent`, `good`, `light_played`, `played`, `poor`).
- **Tests before merge:** Run `python scripts/test_fixtures.py` (or targeted `python scripts/test_fixtures.py decklab.tests.<group>.<module>`), `python scripts/audit_source_lengths.py --check`, `python scripts/audit_public_repo.py --check`, and `uvx ruff==0.16.0 check --isolated --select E9,F63,F7,F82,F841,F811,B007,B023,PIE790,PIE807,PIE810,PERF102,UP012,UP034,UP037,SIM114,SIM115,C408,C420,RET503 .`.
