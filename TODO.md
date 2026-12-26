# Deck Lab — Open Work

The retired self-hosted household app is archived at git tag `full-app-final`. Open work below tracks the two active public tools.

## Completed Recently

- Architecture overview ([docs/architecture.md](docs/architecture.md)), Forge engine & IPC reference ([docs/forge-engine.md](docs/forge-engine.md)), and local Scanner ML evaluation report ([docs/scanner-ml-eval-report.md](docs/scanner-ml-eval-report.md)).
- Offline ML evaluation tooling fixes: fixed `eval_set_model_scenes.py` `_bind_catalogue` argument and added optional `--out` flag to `set_model_oov.py`.
- Forge IPC/pool hardening: post-`Popen` cleanup in `pool/queue.py`, retiring suspect workers on incomplete `done` in `pool/reader.py`, stopping orphaned tickets on send error and closing `makefile("rwb")` streams / strict `wire["key"]` check in `pool/service.py`, `DL|zone` pipe-safe splitting and zero-key cleanup in `cardlog.py`, synchronized `say()` and bounded late-cancel tracking in `DeckLabServe.java`, and guarded end-of-game error logging in `GameLoop.java`.

## Active Roadmap

- **Deck Lab Scanner (Mobile PWA)**
  - Real-world iPhone Safari verification of ManaBox Audit Mode across binders and registered decks.
  - Harden `code.onnx` against horizontal clipping and glare on 1-character neighbours; review `symbol.onnx` confidence calibration on real Scryfall fronts; investigate corner-perturbation resilience and missed footer crops (see [docs/scanner-ml-eval-report.md](docs/scanner-ml-eval-report.md)).
  - Expand offline cached fronts to cover `decklab/tests/fixtures/set-review-originals.jsonl` for `--truth` coverage regression testing.
  - Production asset staging and iPhone verification for `.github/workflows/scanner-pages-deploy.yml` (optional custom domain).
  - Periodic Scryfall lookup rebuilds and `code.onnx` / `symbol.onnx` retrains as new Magic sets release.
- **Deck Lab Simulator (`DeckLab.exe`)**
  - Publish first public Windows draft release via `.github/workflows/companion-release.yml`.
  - Decide whether to remove or retain dormant post-`full-app-final` TCP pool service helpers (`pool/__init__.py`, `pool/service.py`).
  - Keep Forge fork (`decklab` branch) and precompiled `decklab-sim.jar` updated for new sets.
