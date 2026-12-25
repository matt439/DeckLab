# Training the Set Recognizer Models

Deck Lab Scanner runs two small ONNX image classifiers alongside card-name OCR and artwork matching to identify a card's printing:

- **`code.onnx`** recognizes the printed set code in the collector line (128 × 48 RGB crops).
- **`symbol.onnx`** recognizes the expansion symbol on the type line (160 × 96 RGB crops).

Each model can recognize a visible mark, report a visibly unmarked position (`_absent`), or abstain on an unsupported, obstructed, or out-of-frame crop (`_unreadable`). The scanner combines those observations with the card name, artwork, collector number, and foil-dot cues (for example, printings from *The List* can reproduce their original set code and symbol).

---

## Prerequisites

Run all commands from the repository root.

- **Catalogue, dataset preparation, and CPU evaluation:** install the runtime/asset dependencies from `decklab/requirements-scan.txt` (Pillow, NumPy, ONNX Runtime, OpenCV). Preparing supplementary vector set symbols additionally requires `resvg-py==0.5.0`.
- **Model training:** use a Python environment with PyTorch, NumPy, Pillow, ONNX, and ONNX Runtime. `scripts/set_models/train_set_models.py` selects CUDA automatically when available or accepts `--device cpu`.

---

## 1. Build the Paper Set Registry and Synthetic Dataset

The dataset generator renders synthetic crops from Scryfall's paper card catalogue, the pinned Keyrune font, and standalone Scryfall expansion-symbol icons. Physical-card photographs are reserved for acceptance testing rather than training.

```console
python -m decklab.lib.cards update
python -m scripts.set_models.fetch_set_symbol_assets
python -m scripts.set_models.set_catalogue --refresh --fetch-icons --output decklab/data/set-dataset-assets/paper-set-catalogue.json
python -m scripts.set_models.generate_set_dataset --registry decklab/data/set-dataset-assets/paper-set-catalogue.json --output decklab/data/set-dataset --workers 8
```

### What each step produces

- **`scripts/set_models/fetch_set_symbol_assets.py`** downloads and SHA-256-verifies Keyrune v3.19.0 (by Andrew Gioia, pinned commit `e117dcf`) — its CSS, font, and [upstream license](https://github.com/andrewgioia/keyrune/blob/e117dcf159157c45ad0d8f23dc5f5106f4ced865/LICENSE.md) (which covers the prepared font/CSS/glyphs and notes that the underlying Magic set symbols are Wizards of the Coast trademarks).
- **`python -m scripts.set_models.set_catalogue`** records Scryfall's paper sets, release status, candidate printed mark families, asset digests, and promo evidence from [`scripts/set_models/data/printed-promo-codes.jsonl`](../scripts/set_models/data/printed-promo-codes.jsonl) (190 manually transcribed promo printings across 99 sets, including literal `PRM`, `J21`, and `D15` codes; pass `--no-footer-evidence` to omit it). Individual printing identities are recorded when evidence supports only specific collector numbers.
- **`scripts/set_models/generate_set_dataset.py`** requires a new output directory and writes a ZIP of PNG crops plus a JSONL manifest per task and split (`train` / `validation`), along with `dataset.json` (seed, classes, source hashes) and `symbol-aliases.json` (visible glyph to catalogue aliases).

### Dataset design notes

- **Splits and augmentation:** Code crops hold out separate font families for validation; symbol crops share canonical glyph outlines across splits with held-out paper tints and metallic gradients. Positive crops include residual roll, displacement, scale error, shear, perspective distortion, and clipping (~89% have geometric perturbation) plus camera degradation (reduced resolution, grain, defocus, motion blur, JPEG compression, glare, and partial occlusion).
- **Absence vs. unreadable:** A legible, visibly empty slot uses `_absent`; an unsupported mark, obstruction, or out-of-bounds region uses `_unreadable`. At runtime in the offline Python evaluators, a missing crop never triggers a positive absence call — surrounding printed detail is checked before calling an edition unmarked (for example, *Volcanic Island* first appeared in Beta, so Alpha is excluded even with an unmarked type line). **Note:** In the browser PWA (`decklab/scanner_pwa/worker.js`), `_absent` unmarked-edition classification is currently offline-Python-only — the PWA discards `_absent` predictions and relies on visible set codes/symbols and manual selection. When both Alpha and Beta are valid candidates, physical corners (Alpha is more rounded than Beta) or white borders (Unlimited and later) distinguish them ([PSA's guide to Alpha](https://www.psacard.com/articles/articleview/8910/psa-set-registry-collecting-1993-magic-gathering-alpha-mtg-gaming-card)).
- **Disjoint OOV negatives:** Synthetic negatives include unsupported code-like strings, unfamiliar shapes, wrong card regions, and unreadable patches, kept disjoint across training, calibration, and out-of-vocabulary evaluation.

---

## 2. Train, Pack, Install, and Bundle for Scanner PWA

Train both classifiers, pack them into a verified portable ZIP bundle, install into `decklab/data/set-model/`, and rebuild the static Scanner PWA bundle:

```console
python -m scripts.set_models.train_set_models --data decklab/data/set-dataset --out decklab/data/set-models-expanded
python -m decklab.lib.scan.bundle pack decklab/data/set-models-expanded decklab/data/set-models-expanded.zip
python -m decklab.lib.scan.bundle install decklab/data/set-models-expanded.zip
python -m decklab.lib.scan.bundle status
python scripts/build_scanner_pwa_assets.py --out dist/scanner-pwa --data-dir decklab/data
```

- `train_set_models.py` exports `code.onnx`, `symbol.onnx`, their calibrated `.json` metadata, `paper-set-catalogue.json`, and evaluation reports. Part of the synthetic validation split is used for epoch selection, probability calibration, and cutoff tuning; the remainder produces the reported validation metrics.
- `decklab.lib.scan.bundle` verifies SHA-256 digests and schema compatibility before installing into `decklab/data/set-model/`.
- `build_scanner_pwa_assets.py` verifies the installed set-model bundle (via `bundle.installed_directory()` when pin verification is enabled), enforces pinned ORT versions and matching `catalogue_sha256`, copies and SHA-256-verifies `code.onnx` and `symbol.onnx` alongside the other 4 ONNX models and compact gzipped Scryfall lookups into `dist/scanner-pwa/`, includes metadata digests in `build_id`, and prunes stale output files. See [`decklab/scanner_pwa/README.md`](../decklab/scanner_pwa/README.md) for deployment details.

---

## 3. Coverage Audit and Offline Evaluation

### Catalogue coverage audit

Check every paper set against registered sources, exported model classes, and set lookup:

```console
python -m scripts.set_models.audit_set_coverage --models decklab/data/set-models-expanded
```

The report distinguishes sets with a verified own mark, shared/reproduced marks, confirmed unmarked symbol positions, and catalogue/manual lookup fallback.

### Fresh synthetic crop evaluation

Generate an independent reporting corpus (new seed and held-out code fonts) in a fresh directory and score the exported models against it:

```powershell
python -m scripts.set_models.generate_set_dataset --registry decklab/data/set-dataset-assets/paper-set-catalogue.json --output decklab/data/set-dataset-frozen --workers 8 --seed 804262 --train-per-class 1 --train-no-mark 1 --train-unknown 1 --validation-per-class 56 --validation-no-mark 1000 --validation-unknown 4000 --validation-font "$env:WINDIR/Fonts/verdanab.ttf" --validation-font "$env:WINDIR/Fonts/segoeuib.ttf"
python -m scripts.set_models.evaluate_set_models --models decklab/data/set-models-expanded --data decklab/data/set-dataset-frozen --training-data decklab/data/set-dataset --output decklab/data/set-model-evaluation/fresh-rerun.json
```

### Original-front, OOV, reference, and whole-card scene evaluations

Restore the pinned, unaltered public front images recorded in [`decklab/tests/fixtures/set-review-originals.jsonl`](../decklab/tests/fixtures/set-review-originals.jsonl) (51 printings across 37 sets and 50 distinct images, including early unmarked editions, art cards, tokens, and promo overlaps), then run the offline evaluators:

```console
python -m scripts.set_models.fetch_set_review_examples
python -m scripts.set_models.eval_set_model_coverage --models decklab/data/set-models-expanded --truth decklab/tests/fixtures/set-review-originals.jsonl --images decklab/data/set-eval-v4-originals --require-frozen --out decklab/data/set-model-evaluation/reviewed-rerun.json
python -m scripts.set_models.set_model_oov --models decklab/data/set-models-expanded --cohort holdout
python -m scripts.set_models.eval_set_model_references --models decklab/data/set-models-expanded --cohort holdout --limit 260
python -m scripts.set_models.eval_set_model_scenes --models decklab/data/set-models-expanded --cases 260 --seed 41873106
```

`eval_set_model_coverage.py` reads [`scripts/set_models/data/printed-promo-codes.jsonl`](../scripts/set_models/data/printed-promo-codes.jsonl) and the catalogue registry to exclude development Oracle families and exact exemplars from its broad unlabelled cohort (preventing train/eval leakage), and withholds byte-identical sibling fronts when scoring named-card printing reviews.

---

## 4. Reference Benchmarks and Physical Acceptance Targets

### Expanded-model synthetic benchmark (December 8, 2026)

Trained on 285,568 training and 61,520 validation crops (seed `804261`, 1,008 paper sets + `PRM`/`J21`/`D15`, 327 distinct rendered symbol shapes) and evaluated on 84,928 fresh crops (seed `804262`, held-out fonts) at calibrated cutoffs `0.96965` (code) and `0.95802` (symbol):

| Cue | Known crops | All conditions | Strong straightening error | Partial occlusion | Correct suggestions at cutoff |
| --- | ---: | ---: | ---: | ---: | ---: |
| Printed code | 56,616 | 96.89% | 91.76% | 93.02% | 52,157 / 52,283 |
| Expansion symbol | 18,312 | 95.60% | 94.16% | 89.30% | 14,034 / 14,059 |

- **Unmarked vs. unreadable:** Code confirmed 998/1,000 empty positions (0 false absence calls); symbol confirmed 991/1,000 empty positions (6 false absence calls across 18,312 marked crops). Neither reported absence on 4,000 unreadable crops per cue.
- **Unmarked originals (51 reviewed fronts):** 16/25 blank symbol positions called unmarked automatically, 9 left uncertain, 0 false unmarked calls on 26 marked fronts, and 0 incorrect positive set suggestions.

### Frozen physical acceptance targets

When validating a retrained bundle on real sleeved/unsleeved cards on phone hardware (prioritizing Commander staples, same-art precon reprints, older expansions with visible symbols, partially covered codes, glare, and out-of-vocabulary cards), score the first photo of each distinct card before manual intervention:

| Decision | Target | Scoring rule |
| --- | ---: | --- |
| Detect an unmarked symbol position | ≥80% sensitivity | Fraction of genuinely unmarked cards (clear or mildly misaligned first photo) automatically called unmarked; uncertain/missing counts as a miss. |
| Avoid a false unmarked call | ≥99% specificity | Fraction of genuinely marked cards receiving no automatic unmarked call; report abstentions separately. |
| Handle an obscured symbol position | ≤1% false unmarked calls | Fraction of glare/clipped/obstructed first photos erroneously called unmarked; report glare and clipping separately. |
| Shortlist the edition | ≥90% top-three set recall | Fraction of ordinary first scans with the true set in the top three distinct suggested sets. |
