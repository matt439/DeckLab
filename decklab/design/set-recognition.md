# Training the set recognizers

Deck Lab uses two small image classifiers during printing review. One recognizes the printed set code in the collector line, including partly obscured lettering. The other recognizes the expansion symbol on the type line. Both return scores for the visible mark and can abstain. The scanner uses the marks alongside the name, illustration and collector number. A mark alone can describe several printings. The List, for example, can reproduce the original set code and symbol.

## Training images

Run the tools from the repository root. The generator uses Pillow, Deck Lab's local public Scryfall catalogue and the pinned Keyrune font. The catalogue comes from `python -m decklab.lib.cards update`. Physical-card photographs are reserved for acceptance.

```console
python scripts/fetch_set_symbol_assets.py
python scripts/generate_set_dataset.py --output decklab/data/set-dataset-v3 --workers 8
```

Each output directory holds a ZIP of PNG crops and a JSONL manifest per task and split. A manifest row identifies the image within the ZIP, its class, rendering source and simulated camera condition. `dataset.json` records the seed, classes and source hashes. `symbol-aliases.json` maps a visible glyph to its catalogue aliases. The generator requires a new output directory.

The default vocabulary uses conventional paper releases. A catalogue code on a digital record alone is insufficient evidence that the physical face bears that code or symbol. Use `--codes FDN KHC M21` for a focused experiment. Symbol classes with identical glyphs share one label. Unsupported releases and layouts can still use Deck Lab's existing printing comparison.

The December 7 corpus has 149 visible code classes and 246 symbol classes covering 260 distinct set codes between them. It contains 84,032 training crops and 19,000 validation crops, including 4,096 training negatives and 1,600 validation negatives for each model. The seed is `675822`. A catalogue refresh or a different set of locally available fonts changes the generated data.

The code images are 128 × 48 RGB crops. The validation split uses separate font families. The 160 × 96 symbol crops share the canonical glyph outline across splits, with held-out paper tints and metallic gradient angles in validation. The generator varies crop registration, pixel resolution, grain, focus, movement, JPEG quality, reflections and localized occlusion. This synthetic validation measures how well a model recognizes known marks under new rendering conditions.

The synthetic images include unsupported code-like strings, unfamiliar shapes, wrong regions and unreadable patches. Unsupported identities are kept disjoint across training, calibration and the final stress test. Locally cached, intact public digital card faces provide a separate check of the scanner's ability to locate and recognize printed marks. The training generator renders its own text, symbols and surrounding frame materials.

Keyrune v3.19.0 is by Andrew Gioia. The asset fetcher verifies the CSS, font and license from commit `e117dcf` against pinned SHA-256 digests. The upstream license covers the prepared font, CSS and glyphs, and identifies the underlying Magic set symbols as Wizards of the Coast trademarks. [Keyrune license](https://github.com/andrewgioia/keyrune/blob/e117dcf159157c45ad0d8f23dc5f5106f4ced865/LICENSE.md)

## Fitting and running

Use a training Python with PyTorch, NumPy, Pillow, ONNX and ONNX Runtime. The trainer chooses CUDA when available or accepts `--device cpu`. A server only needs the scanner's optional CPU dependencies and the portable classifier ZIP.

```console
python scripts/train_set_models.py --data decklab/data/set-dataset-v3 --out decklab/data/set-models
python -m decklab.lib.set_model_bundle pack decklab/data/set-models decklab/data/set-models.zip
python -m decklab.lib.set_model_bundle install decklab/data/set-models.zip
python -m decklab.lib.set_model_bundle status
```

The training command writes a separate ONNX graph, label map and evaluation report for each cue. It uses part of the synthetic validation split to select the epoch, calibrate probabilities and set the confidence needed to suggest a mark. The reported synthetic scores come from the remaining examples. Whole-card digital validation also exercises card detection, crop extraction and ranking alongside existing reference-image comparison. [Install the optional models on another PC](../../SELF-HOSTING.md#optional-set-recognition-for-printing-review)

The December 7 build used 24 epochs per model on an RTX 5080 with PyTorch `2.12.0.dev20260308+cu128`, NumPy `2.4.2`, Pillow `12.1.1`, ONNX `1.20.1` and ONNX Runtime `1.24.3` for training and export. Image generation used the application environment's Pillow `13.0.0`. Two independent fits produced byte-identical ONNX graphs. The portable pair was installed and tested with ONNX Runtime `1.30.0` on Windows and Ubuntu under WSL. The input sizes and preprocessing are fixed in each graph. The accompanying JSON files carry the labels, temperature, confidence threshold and graph digest.

## Frozen-model results, December 7

**Isolated marks.** A fresh rendering seed (`675823`) produced 26,120 evaluation crops. It used two further code font families, Verdana and Segoe UI. Neither appeared in training or model selection. Each cue had 56 examples per known class and 2,000 unreadable or unsupported examples. The confidence cutoffs were fixed before this run at 0.9770 for lettering and 0.9811 for symbols. The first-choice columns below include every known mark, even when the model abstained. The last two columns measure the suggestions that cleared the cutoff.

| Cue | Known examples | Correct first choice | Correct first choice with partial occlusion | Known examples receiving a suggestion | Correct suggestions across all examples |
| --- | ---: | ---: | ---: | ---: | ---: |
| Printed code | 8,344 | 99.58% | 96.74% | 98.41% | 8,206 / 8,215 |
| Expansion symbol | 13,776 | 99.23% | 96.05% | 91.35% | 12,584 / 12,593 |

A separate test reserved entire unsupported identities. Across eight renderings apiece the code model incorrectly suggested a known code on 36/1,912 views of 239 unfamiliar strings. One-character neighbours accounted for 25 of those suggestions. The symbol model gave no suggestions on 160 views of 20 unfamiliar glyphs.

To reproduce the fresh-crop test on Windows, use a new output directory for each run. The one training sample per class in this extra directory satisfies the archive format. The evaluator reads its validation split and checks its pixels against the earlier corpus.

```powershell
python scripts/generate_set_dataset.py --output decklab/data/set-dataset-frozen-v3 --seed 675823 --workers 8 --train-per-class 1 --train-unknown 1 --validation-per-class 56 --validation-unknown 2000 --validation-font "$env:WINDIR/Fonts/verdanab.ttf" --validation-font "$env:WINDIR/Fonts/segoeuib.ttf"
python scripts/evaluate_set_models.py --models decklab/data/set-models --data decklab/data/set-dataset-frozen-v3 --training-data decklab/data/set-dataset-v3 --output decklab/data/set-models/evaluation/fresh-rerun.json
```

**Finding the marks on cards.** On the unaltered digital fronts of 109 held-out card identities from 66 sets, at least one cue made a suggestion on 86 cards. All 79 emitted code suggestions and all 60 emitted symbol suggestions matched the set. A card could contribute to both counts.

The known-name visual comparison ranked all 109 exact printings first when the corresponding reference front was present. With each query's own reference removed, the existing image comparison ranked the correct set first on 2/109. Adding the two models raised that to 67/109, with the right set among the first three on 86/109. The combined comparison made 30 incorrect first-set suggestions and left 12 cards without a suggestion. The same-art subset accounted for 72 cards, with the correct set first on 34 after adding the models, up from zero. On eight modern cards tested with footer OCR enabled, both versions placed the correct set first on five and among the first three on all eight. The larger comparison isolates the gain over reference matching for a known name.

**Glare and missing detail.** A separate full-card renderer placed the marks in 260 invented card fronts and produced seven views of each. It supplied the card corners and exercised the normal mark locator and CPU models. On clear views at least one cue correctly identified the set on 197/260. With glare over the middle of the set lettering, the two cues together gave 174 correct sets, two wrong sets and 84 abstentions. On its own, the damaged code supplied four correct suggestions and two wrong ones across 149 fronts bearing a code. With glare on the symbol, the symbol alone supplied 49 correct suggestions and zero wrong across 246 symbol-bearing fronts. When both marks were covered or absent, both models abstained on all 520 views. At the lowest simulated resolution, the two cues together gave six correct sets, one wrong set and 253 abstentions. These counts include localization failures.

The ZIP's SHA-256 is `7f79956f63027582bd8cca61f6a918a22ace4f45191731d6f7684af48b057a60`. Model build reports are in `decklab/data/set-models/evaluation/`. On this checkout `frozen-synthetic.json`, `code-oov-holdout.json` and `symbol-oov-holdout.json` hold the crop results. The full-card results are in `decklab/data/set-model-evaluation/original-final.json` and `scenes-final.json`. Run these checks from the repo root.

```console
python scripts/set_model_oov.py --models decklab/data/set-models --cohort holdout
python scripts/eval_set_model_references.py --models decklab/data/set-models --cohort holdout --limit 260
python scripts/eval_set_model_scenes.py --models decklab/data/set-models --cases 260 --seed 41873106
```

## Physical acceptance

Use **Compare printings with photo** on real cards whose editions you already know. Include same-name, same-art reprints, a partly covered code, a sleeved card with glare, an older card with no footer code, and a card outside the model vocabulary. Record the first suggestion, whether the right printing appears in the first three, and which suggestions you would have had to correct. The collector still chooses the printing and finish before recording a copy. [Existing scanner trial](scanning-spike.md#compare-cards-per-hour)
