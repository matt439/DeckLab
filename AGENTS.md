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
  companion-release.yml           # Draft Windows GitHub Release for DeckLab.exe with provenance attestation
docs/
  set-model-training.md           # Set-code & set-symbol ONNX dataset, training, eval & bundling guide
decklab/
  companion/                      # Deck Lab Simulator desktop app (Python stdlib HTTP + SQLite + web UI)
    requirements-companion.txt    # Pinned runtime dependency (tzdata) for Simulator
    web/shared/                   # Shared CSS, symbols.js, fonts, and icons
  scanner_pwa/                    # Deck Lab Scanner offline mobile PWA (HTML/CSS/JS + Service Worker)
    vendor/                       # Live camera engine modules bundled into dist/scanner-pwa/vendor/
  fonts-licences/                 # SIL OFL 1.1 licences and fontTools subsetting notes for bundled fonts
  lib/
    cards.py, card_index.py       # Scryfall card/printing index & lookup
    decks/                        # Decklist parsing helpers
    forge/                        # Forge AI simulation engine, simjar, pilots, variants, overrides
    gauntlet/                     # Sparring gauntlet catalogue, tagging, and sampling
    interop/                      # ManaBox CSV (exact 7 official Condition tokens), deck export, buy carts
    stats/                        # Mana curve, colour sources, Commander bracket & combo analysis
    scan*.py                      # ONNX card/set-model runtime, eval & dataset helpers
  tests/                          # Unittest fixture suite (run via scripts/test_fixtures.py)
  simulation.json                 # Shared Forge simulation presets and pilot settings
  simulation.example.json         # Clean template for simulation.local.json overrides
  requirements-scan.txt           # Optional CPU runtime/eval & PWA asset-build deps (Pillow, NumPy, ORT, OpenCV; PyTorch separate for training)
scripts/
  data/printed-promo-codes.jsonl  # 190 manually transcribed promo-printing footer observations
  build_companion_exe.py          # PyInstaller Windows .exe packager + smoke test
  companion_launcher.py           # PyInstaller entrypoint for DeckLab.exe
  decklab_companion.spec          # PyInstaller spec (strictly excludes DB/ML bloat)
  release_notes_companion.py      # Generates GitHub Release notes for DeckLab.exe
  build_scanner_pwa_assets.py     # Builds static dist/scanner-pwa/ bundle (gzip lookups, ONNX, ORT WASM)
  build_simjar.py                 # Precompiles decklab-sim.jar against a Forge install
  train_set_models.py             # Set-code and set-symbol ONNX model training pipeline
  generate_set_dataset.py         # Synthetic dataset generator for set models
  audit_source_lengths.py         # Guard: owned source files must stay <= 1,200 lines
  audit_public_repo.py            # Guard: no personal emails/domains, Wrangler IDs, or age keys
  test_fixtures.py                # Default safe fixture test runner
  test_shard.py                   # Balanced CI shard runner (uses scripts/test_weights.json)
```

## Conventions & Guardrails

- **Source length limit:** Every owned `.py`, `.js`, `.css`, `.html`, `.java`, and `.ps1` file must stay at or below **1,200 lines** (`python scripts/audit_source_lengths.py --check`).
- **Supply-chain pins:** GitHub Actions in `.github/workflows/` must stay pinned to full 40-char commit SHAs with `# vX.Y.Z` trailing comments (`decklab/tests/test_supply_chain.py`).
- **ManaBox CSV Condition enum:** Always emit ONLY ManaBox's 7 exact official lowercase Condition tokens (`mint`, `near_mint`, `excellent`, `good`, `light_played`, `played`, `poor`).
- **Tests before merge:** Run `python scripts/test_fixtures.py`, `python scripts/audit_source_lengths.py --check`, `python scripts/audit_public_repo.py --check`, and `uvx ruff==0.16.0 check --isolated --select E9,F63,F7,F82 .`.
