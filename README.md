# Deck Lab

Tools for **Magic: The Gathering** players who want fast local **Forge AI deck simulations** and an **offline mobile card scanner + ManaBox collection auditor** — with no database or server required.

## Two Tools

### 1. Deck Lab Simulator (`DeckLab.exe`)
A lean, localhost-only Windows desktop app for testing Magic decks with Forge AI and working seamlessly with ManaBox, Moxfield, and Archidekt.

- **Import & Export:** Paste decklists, import by Moxfield or Archidekt URL, or import/export ManaBox CSV and deck `.txt` files.
- **Forge AI Simulations:** Run 1v1 and Commander pod simulations, compare deck changes, and test against standard gauntlet sparring decks.
- **Zero-DB Local Storage:** Stores decks and results locally in SQLite — no PostgreSQL or server setup.
- **Docs & Packaging:** See [decklab/companion/README.md](decklab/companion/README.md) and `.github/workflows/companion-release.yml`.

### 2. Deck Lab Scanner (Offline Mobile PWA)
A zero-PC, 100% offline-capable mobile web app for scanning physical Magic cards (including set code, set symbol, and foil-dot detection) and auditing ManaBox collections.

- **On-Device Inference:** Runs 6 ONNX models locally in the browser using self-hosted `onnxruntime-web` (WASM 1T) and an offline Service Worker.
- **ManaBox Audit Mode:** Import your full `ManaBox_Collection.csv`, scan through binders and registered decks with live `found / expected` HUD feedback, auto-save multi-day progress locally, reconcile cards moved between containers, and export lossless replacement CSVs or interactive deck fix checklists.
- **Docs & Build:** See [decklab/scanner_pwa/README.md](decklab/scanner_pwa/README.md) and `scripts/build_scanner_pwa_assets.py`.

---

## Development

### Run Simulator from source
```powershell
python -m venv .companion-venv
.companion-venv\Scripts\python -m pip install -r decklab/companion/requirements-companion.txt
.companion-venv\Scripts\python -m decklab.companion
```

### Build and preview Scanner PWA locally
```powershell
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --data-dir decklab/data
python -m http.server -d dist/scanner-pwa 8765
```
Pass `--skip-models` to dry-run the static layout without local ONNX models.

### Build Windows `DeckLab.exe`
```powershell
python scripts/build_companion_exe.py --smoke-test --zip --version 0.1.0
```

### Run tests
```powershell
python scripts/test_fixtures.py
```

### Lint and repo guards
```powershell
uvx ruff==0.16.0 check --isolated --select E9,F63,F7,F82,F841,F811,B007,B023,PIE790,PIE807,PIE810,PERF102,UP012,UP034,UP037,SIM114,SIM115,C408,C420,RET503 .
python scripts/audit_source_lengths.py --check
python scripts/audit_public_repo.py --check
```

### Retrain scanner set/symbol ONNX models
See [docs/set-model-training.md](docs/set-model-training.md) for the end-to-end catalogue, Keyrune asset fetch, synthetic dataset generation, training, evaluation, and PWA bundling pipeline under `scripts/set_models/` (`set_catalogue.py`, `generate_set_dataset.py`, `train_set_models.py`, `evaluate_set_models.py`, `audit_set_coverage.py`).

---

## Project Docs & Archived App

- **Architecture overview:** [docs/architecture.md](docs/architecture.md)
- **Forge engine & IPC protocol:** [docs/forge-engine.md](docs/forge-engine.md)
- **Security boundaries & privacy policy:** [SECURITY.md](SECURITY.md)
- **Active roadmap:** [TODO.md](TODO.md)
- **Set-model training guide:** [docs/set-model-training.md](docs/set-model-training.md)
- **Scanner ML local evaluation report:** [docs/scanner-ml-eval-report.md](docs/scanner-ml-eval-report.md)
- **Archived self-hosted household app:** Deck Lab originally started as a self-hosted PostgreSQL + web server app for one household's collection. That full self-hosted version has been retired from `main` and preserved permanently at git tag [`full-app-final`](https://github.com/matt439/DeckLab/tree/full-app-final).

## License

See [LICENSE](LICENSE).
