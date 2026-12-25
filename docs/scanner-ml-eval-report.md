# Scanner ML Local Evaluation Report

Baseline read-only evaluation of the installed **Deck Lab Scanner** set-code and set-symbol ONNX bundle (`decklab/data/set-model/current` -> `cc4902b643cf20a4917693631d35d47394835e7f876d69839078e009ec50b8c6`, format 2).

All commands ran locally on CPU without modifying model weights, training data, or evaluation fixtures.

## Evaluated Bundle & Local Assets

- **Active set-model bundle (`cc4902b6...`, format 2):**
  - `code.onnx` (8.29 MB) + `code.json` (1,013 labels, `temperature = 0.8523`, `min_confidence = 0.9696`, `min_absence_confidence = 0.9936`)
  - `symbol.onnx` (3.30 MB) + `symbol.json` (329 labels: `314` `keyrune_hex`, `13` `svg`, `2` special; `temperature = 1.0085`, `min_confidence = 0.9580`, `min_absence_confidence = 0.7`)
  - `paper-set-catalogue.json` (1.34 MB, 1,008 paper sets)
- **Legacy bundle on disk (`e589cca0...`, format 1):** `code.onnx` (4.00 MB, 150 labels), `symbol.onnx` (3.21 MB, 247 labels), no `paper-set-catalogue.json`.
- **Visual & OCR models (`scan-model/retrain-20261202T164227090042Z`):** `arts.json` (18.1 MB), `detector.onnx` (12.6 MB), `embed.onnx` (5.1 MB), `search.onnx` (14.3 MB), `manifest.json`, plus `scan-model/collector/en_PP-OCRv5_rec_mobile.onnx` (7.87 MB). *(Note: `printings.json` at 127 MB is listed in `manifest.json` but absent on disk; `visual.available()` and `printing_match.available()` still return `True`.)*
- **Supporting data & fixtures:** Scryfall bulk index (updated 2026-12-07), Keyrune v3.19.0 + 13 Scryfall SVG icon masks, 1,056 cached normal/large fronts (`normal`: 181, `large`: 41, `small`: 251), `decklab/tests/fixtures/set-review-originals.jsonl` (51 rows, 37 sets, 35 oracle IDs), and `scripts/set_models/data/printed-promo-codes.jsonl` (190 rows, 99 sets).

### Evaluations Not Run Offline

- `scripts/set_models/evaluate_set_models.py` — no synthetic training/validation archive (`decklab/data/set-dataset*`) present locally.
- `scripts/set_models/eval_set_model_coverage.py --truth` — local image cache covers only `2/51` rows of `set-review-originals.jsonl` (`tsb/100`, `tblb/27`) and `0/190` rows of `printed-promo-codes.jsonl`.

## Catalogue Coverage Audit (`audit_set_coverage`, `as_of=2026-12-08`)

- **Total paper sets:** `1,008 / 1,008`, **`0` issues**.
- **Modes by release status:**
  - Released: `322` `direct`, `354` `shared_or_reproduced`, `15` `absence_group_only`, `309` `manual_only`.
  - Announced: `4` `direct`, `2` `shared_or_reproduced`, `2` `manual_only`.
  - Total: `326` `direct`, `356` `shared_or_reproduced`, `15` `absence_group_only` (`2ed`, `3ed`, `4bb`, `4ed`, `ced`, `cei`, `cmb1`, `cmb2`, `fbb`, `lea`, `leb`, `palp`, `pelp`, `plst`, `sum`), `311` `manual_only` (`promo`: 128, `memorabilia`: 101, `token`: 31, `box`: 18, `funny`: 16, `minigame`: 15, `starter`: 1, `vanguard`: 1).
- **Tentative / uncertain metadata:**
  - All `311` `manual_only` sets have tentative matches (`262` uncertain/uncertain, `45` uncertain/unmarked, `4` unmarked/uncertain).
  - `paper-set-catalogue.json` lists `376` uncertain footers and `353` uncertain symbols (`264` uncertain on both). Key promo/special sets (`p23`, `pw24`, `f17`, `pj21`, `30a`, `wc00`) still have `symbol` status `uncertain`; `aznr` and `cmb2` have `footer` status `uncertain`.
- **Label alias resolution:**
  - `799 / 1,011` trained code labels have no physical aliases in `code.json` (`212` resolve to attested physical aliases).
  - `29 / 327` trained symbol labels have no physical aliases (all `29` resolve via `catalogue_icons`).
  - `190 / 190` rows in `printed-promo-codes.jsonl` are present in `code.json` labels and catalogue `footer.families`, and all `24` distinct `symbol_identity` values in `set-review-originals.jsonl` resolve in `symbol.json`.

## Benchmark Metrics

### Reference Fronts (`eval_set_model_references`, `--limit 48 --ocr-samples 8`)

| Cohort | Families / Sets | Detected | Wrong Accepted | Known Code (raw / acc) | Detected Code (raw / acc) | Known Symbol (raw / acc) | Detected Symbol (raw / acc) | Withheld Fused Set Top-1 (Top-3) vs Baseline | OCR Read |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `holdout` (frames: 2015=36, 2003=9, 1997=3) | 48 / 48 | 48/48 | 0 | 36/36 / 35/36 | 32/36 / 31/36 | 44/48 / 22/48 | 43/48 / 20/48 | 20/48 (33/48) vs 0/48 | 7/8 |
| `development` | 48 / 6 | 48/48 | 0 | — / 46/46 | — | 47/48 / 31/48 | — | 37/48 (43/48) vs 1/48 | — |

Holdout withheld `printing_top1` reached `18/48` (`top3`: `33/48`).

### Broad Unlabelled Coverage (`eval_set_model_coverage`, 48 fronts, 43 sets, 0 overlap with exemplars/dev)

- Frames represented: `2015` (42), `2003` (6). Zero unmarked/blank-symbol ambiguity cases or forbidden-set controls due to local cache composition.
- Exact code: `42` present (`41` containing the named set; `1` `plst/CMR-3` legitimately voted `cmr`), `6` unreadable.
- Exact symbol: `17` present (`17` containing the named set), `31` unreadable.
- Workflow (`--workflow-limit 12`): `correct_first_set = 9/11`, `top3 = 10/11` (missed `mrd/31` empty; `m14/3` ranked `plst` ahead of `m14`).
- Severe corner perturbation drops code present to `9/48` and symbol present to `2/48`.
- Detected-corner trial produced `1` false `_absent` vote on a 2015-frame Commander footer (`scd/72`).

### Whole-Card Scenes (`eval_set_model_scenes`, 94 fronts, 90 physical sets, 1,692 views, seed `41873106`)

| Condition | Code Correct / Total | Symbol Correct / Total | Notes |
| --- | ---: | ---: | --- |
| `clear` | 67 / 70 | 46 / 75 | 0 wrong; empty absent: code `9/24`, symbol `6/19` |
| `code_glare` | 14 / 70 | — | 2 wrong accepted votes (`msc -> mbc`, `moc -> mdc`) |
| `motion` | 0 / 70 | 21 / 75 | Severe blur impact on small footer characters |
| `low_resolution` | 0 / 70 | 2 / 75 | Below readable character/glyph resolution |
| `corners_mild` | 59 / 70 | 35 / 75 | Moderate drop from detector jitter |
| `corners_severe` | 1 / 70 | 0 / 75 | Near-total loss under severe corner error |
| `absent` | 9 / 94 absent | 12 / 94 absent | 0 false positives |
| `obscured` | — | — | `94 / 94` `both_no_vote` |

On `core_unmarked` controls, `6/6` suggested both Alpha and Beta across `clear`, `glare`, `absent`, and `miss_guide`.

*(Note: during Wave 1A, `eval_set_model_scenes.py:499` crashed with `TypeError` because it passed `cat_doc` instead of `args.models` to `set_model._bind_catalogue`; scenes metrics above were collected via an in-memory workaround. Both that bug and the missing `--out` flag in `set_model_oov.py` are now fixed in the repository.)*

## OOV & Confusion Analysis

### Out-of-Vocabulary Stress (`set_model_oov`, `cohort=holdout`, `per_group=100`, `seed=19870403`)

- **Code OOV (200 identities, 1,600 crops):** `20` false votes (`1.25%`), `0` false absences, `1,223` unreadable, `17` identities with any false vote.
  - Primary drivers: `geometry-clip-x` (`12/180 = 6.67%`), `partial` (`6/200 = 3.00%`), `severity-strong` (`14/535 = 2.62%`), `one-character-neighbour` (`18/800 = 2.25%`) vs `unrelated-code` (`2/800 = 0.25%`).
  - Top accepted OOV inputs: `PHP9` (2), `WC49` (2), `NAFR` (2). Top wrong targets: `wc99` (2), `mafr` (2).
- **Symbol OOV (110 identities: 10 unseen-shape + 100 procedural novel silhouettes, 880 crops):** `1` false vote (`0.11%`), `0` false absences, `82` unreadable.
  - Single false vote: unseen-shape `e97c -> e90e` under `jpeg` / `geometry-roll` / `severity-mild`.

### Real-Front Failure Modes

1. **Over-conservative symbol abstention:** On `digital-holdout`, `22 / 26` known-symbol abstentions were already `raw_top1` correct — clustered just below `min_confidence = 0.9580` (`akh/233`: `0.9576`, `fut/129`: `0.9554`, `mrd/141`: `0.9510`, `woc/148`: `0.9500`, `mic/95`: `0.9448`, `tsb/100`: `0.9424`, `avr/10`: `0.9362`, `frc/21`: `0.9338`). Only 4 were `raw_top1` misses (`m19/232 -> e611`, `soi/31` unlocalized, `mid/113` rank 13, `5dn/165 -> e9b0`).
2. **Code glare & clipping confusions:** The only 2 wrong accepted votes across 1,692 scene views occurred under `code_glare` on single-character neighbours: `msc -> mbc` (`0.9915`) and `moc -> mdc` (`0.9927`), mirroring the `geometry-clip-x` (`6.67%`) OOV vulnerability.
3. **Detected-corner localization misses:** `eval_set_model_references` (`holdout`) missed footer localization on `3/36` modern fronts (`eoc/84`, `mid/113`, `jmp/239`) and returned `_unreadable` on `j25/504` (rank 2, conf `0.9996`). `eval_set_model_coverage` logged 1 false `_absent` vote on `scd/72` under perturbed corners.

## Prioritized Improvement Roadmap

1. **Tooling fixes (completed):** Fix `eval_set_model_scenes.py:499` to pass `args.models` to `set_model._bind_catalogue` and add `--out` to `set_model_oov.py` for read-only audits.
2. **Code classifier glare & horizontal-clipping hardening:** Augment and evaluate 1-character neighbour protection against horizontal clipping (`geometry-clip-x`: `6.67%` false votes) and specular glare (`msc -> mbc`, `moc -> mdc` at `>0.99` confidence).
3. **Symbol threshold & calibration review:** Revisit `symbol.onnx` temperature scaling / cutoff on real Scryfall fronts without sacrificing OOV precision (`22/26` holdout abstentions are already `raw_top1` correct).
4. **Corner-detector & footer-crop resilience:** Investigate the 3 missed footer crops (`eoc/84`, `mid/113`, `jmp/239`), the `scd/72` false `_absent` under detected corners, and severe corner-perturbation drops (`9/48` code, `2/48` symbol in broad eval).
5. **Expand offline ground-truth cache:** Cache the remaining `49/51` `set-review-originals.jsonl` fronts to unlock offline `--truth` coverage regression tests.
6. **Catalogue curation & asset check:** Review the `311` `manual_only` sets and `264` dual-uncertain sets in future curation passes, and confirm whether missing `printings.json` in `scan-model/retrain-20261202T164227090042Z` is expected.
