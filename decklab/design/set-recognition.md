# Training the set recognizers

Deck Lab uses two small image classifiers during printing review. One recognizes the printed set code in the collector line and the other recognizes the expansion symbol on the type line. Each can recognize a visible mark, recognize a clear empty position, or abstain. The scanner combines those observations with the card name, illustration and collector number. The List, for example, can reproduce the original set code and symbol.

## Training images

Run the tools from the repository root. The generator uses Pillow, the public card catalogue, the pinned Keyrune font and standalone expansion-symbol assets. Preparing supplementary vector symbols requires `resvg-py==0.5.0` in the preparation environment. The registry records Scryfall's paper set entries, their release status, potential printed mark families, evidence sources and asset digests. Physical-card photographs are reserved for acceptance.

```console
python -m decklab.lib.cards update
python scripts/fetch_set_symbol_assets.py
python -m scripts.set_catalogue --refresh --fetch-icons --output decklab/data/set-dataset-assets/paper-set-catalogue-v4.1.json
python scripts/generate_set_dataset.py --registry decklab/data/set-dataset-assets/paper-set-catalogue-v4.1.json --output decklab/data/set-dataset-v4.1-final --workers 8
```

Each output directory holds a ZIP of PNG crops and a JSONL manifest per task and split. A manifest row identifies the image within the ZIP, its class, rendering source and simulated camera condition. `dataset.json` records the seed, classes and source hashes. `symbol-aliases.json` maps a visible glyph to its catalogue aliases. The generator requires a new output directory.

The December 8 registry covers 1,000 released paper set entries and eight announced entries. The word vocabulary includes all 1,008 catalogue codes plus three literal codes on paper promos, `PRM`, `J21` and `D15`. A promo or token can bear its parent set's code, and an old core set can have no printed code at all. The bundle carries the registry that maps visible marks back to candidate editions. On uncertain associations the collector can inspect the catalogue and choose. Identical symbol shapes share a model label.

New physical sets that arrive in a later card-index update become searchable as **Local card index** choices. A subsequent model build can teach the classifiers their new lettering or symbols and supply verified mappings.

The promo audit checked 226 digital fronts from 123 sets. Visual transcription agreed with an independent OCR read on 190 printings across 99 catalogue sets. The literal `PRM` appeared on 93 printings spanning 49 sets. Friday Night Magic 2017 #9 reads `FNM` and #12 reads `XLN`. The registry records individual card and printing identities when evidence only supports a particular printing. [Reviewed printed promo codes](evidence/printed-promo-codes.jsonl)

The final December 8 corpus contains 285,568 training and 61,520 development-validation crops, generated with seed `804261`. It includes 327 distinct rendered symbol shapes. The independent reporting set has 84,928 crops and seed `804262`. The source registry and its SHA-256 are archived with the data. A catalogue refresh or a different set of available fonts changes the generated examples.

The code images are 128 × 48 RGB crops. Validation uses separate font families. The 160 × 96 symbol crops share canonical glyph outlines across splits, with held-out paper tints and metallic gradients. After rendering a mark or a context patch, the generator introduces residual roll, displacement, scale error, shear, perspective distortion and clipping, alongside straight controls. Each manifest row records the projected corners, transform family and severity. Camera effects include reduced resolution, grain, defocus, movement, JPEG compression, glare and partial occlusion. About 89% of positive examples in each split have a geometric error.

A legible, visibly unmarked position has its own `_absent` class. An unsupported mark, obstruction or region that fell outside the usable image is `_unreadable`. At runtime a missing crop cannot trigger a positive absence finding. The scanner checks the surrounding printed detail before classifying a fallback crop as an unmarked position. This distinction matters on cards such as Volcanic Island, which first appeared in Beta. A named-card picker can offer Beta while omitting Alpha for that card.

When both early editions are possible, compare the physical corners. Alpha's corners are more rounded than Beta's. Unlimited has a white border, a feature it shares with several later editions. [PSA's guide to Alpha](https://www.psacard.com/articles/articleview/8910/psa-set-registry-collecting-1993-magic-gathering-alpha-mtg-gaming-card)

The synthetic images include unsupported code-like strings, unfamiliar shapes, wrong regions and unreadable patches. Unsupported identities are kept disjoint across training, calibration and the final stress test. Locally cached, intact public digital card faces provide a separate check of the scanner's ability to locate and recognize printed marks. The training generator renders its own text, symbols and surrounding frame materials.

Keyrune v3.19.0 is by Andrew Gioia. The asset fetcher verifies the CSS, font and license from commit `e117dcf` against pinned SHA-256 digests. The upstream license covers the prepared font, CSS and glyphs, and identifies the underlying Magic set symbols as Wizards of the Coast trademarks. [Keyrune license](https://github.com/andrewgioia/keyrune/blob/e117dcf159157c45ad0d8f23dc5f5106f4ced865/LICENSE.md)

## Fitting and running

Use a training Python with PyTorch, NumPy, Pillow, ONNX and ONNX Runtime. The trainer chooses CUDA when available or accepts `--device cpu`. A server only needs the scanner's optional CPU dependencies and the portable classifier ZIP.

```console
python scripts/train_set_models.py --data decklab/data/set-dataset-v4.1-final --out decklab/data/set-models-expanded
python -m decklab.lib.set_model_bundle pack decklab/data/set-models-expanded decklab/data/set-models-expanded.zip
python -m decklab.lib.set_model_bundle install decklab/data/set-models-expanded.zip
python -m decklab.lib.set_model_bundle status
```

The training command writes a separate ONNX graph, label map and evaluation report for each cue. It uses part of the synthetic validation split to select the epoch, calibrate probabilities and set the confidence needed to suggest a mark. The reported synthetic scores come from the remaining examples. Whole-card digital validation also exercises card detection, crop extraction and ranking alongside existing reference-image comparison. [Install the optional models on another PC](../../SELF-HOSTING.md#optional-set-recognition-for-printing-review)

To review coverage, run `python scripts/audit_set_coverage.py --models decklab/data/set-models-expanded`. This checks each paper set against the registered sources, exported classes, and set lookup. The report distinguishes physical evidence for a mark, marks shared with other releases, visibly unmarked editions and catalogue matches that need checking.

| Strongest supported route before the name is known | Released sets | Including announced sets |
| --- | ---: | ---: |
| At least one verified mark of the set's own | 322 | 326 |
| Shared or reproduced marks | 354 | 356 |
| A confirmed empty symbol position | 15 | 15 |
| Catalogue comparison or manual lookup | 309 | 311 |
| **Total** | **1,000** | **1,008** |

An own mark can appear on just some printings or on another product as well. Across the catalogue, 124 sets have at least one supported positive mark that maps to a single set. Of the 311 entries in the last route, 309 can be offered as tentative catalogue matches. League Tokens 2012 and 2013 rely on manual lookup. Once a card name is known, Deck Lab can also use its art, collector number and available reference fronts.

For the original-front benchmark, run `python scripts/fetch_set_review_examples.py` to restore the pinned, unaltered public images. The reviewed manifest records the mark visible on each front, the official image URL and its SHA-256. It contains 51 printings from 37 sets and 50 distinct images. The two Collectors' Editions of Black Lotus have identical public fronts. When withholding a reference image, the evaluator removes its byte-identical siblings as well. The labelled sample includes early editions, art cards, tokens and overlapping promo marks. [Review manifest](../tests/fixtures/set-review-originals.jsonl)

## Expanded-model results, December 8

The model cutoffs, crop locator and printing-order rules were fixed before the final runs. Code suggestions require a calibrated score of at least 0.96965 and symbol suggestions at least 0.95802. Empty-slot decisions have a separate threshold and an intact-context check. The symbol decision can also use the combination of a clear, visibly empty type line and separate evidence of a legacy collector footer.

**Fresh synthetic crops.** The CPU run used 84,928 images generated with new randomness, including code fonts held out from the original training and validation splits. The percentages below give the first-choice accuracy across known visible marks, including examples on which the scanner would decline to suggest a set.

| Cue | Known crops | All conditions | Strong residual straightening error | Partial occlusion | Correct suggestions at the deployed cutoff |
| --- | ---: | ---: | ---: | ---: | ---: |
| Printed code | 56,616 | 96.89% | 91.76% | 93.02% | 52,157 / 52,283 |
| Expansion symbol | 18,312 | 95.60% | 94.16% | 89.30% | 14,034 / 14,059 |

The code model confirmed 998/1,000 visibly empty positions with zero false absence calls. The symbol model confirmed 991/1,000 empty positions and incorrectly called six of the 18,312 marked crops empty. Neither model reported absence on the 4,000 unreadable examples for its cue. A separate challenge reserved unsupported identities. The models made 31 false visible-code suggestions across 1,600 views and one false symbol suggestion across 880 views. All 31 code errors were on strings one character away from a known code. The three additional promo strings had 166 correct first choices across 168 known crops.

To reproduce the December 8 fresh-crop study on Windows, use revision `966a8381`, generate the reporting set in a new directory and score it with the deployed graphs and thresholds. Subsequent generators also sample a curved type-line frame for the unmarked-symbol class.

```powershell
python scripts/generate_set_dataset.py --registry decklab/data/set-dataset-assets/paper-set-catalogue-v4.1.json --output decklab/data/set-dataset-frozen-v4.1-final --workers 8 --seed 804262 --train-per-class 1 --train-no-mark 1 --train-unknown 1 --validation-per-class 56 --validation-no-mark 1000 --validation-unknown 4000 --validation-font "$env:WINDIR/Fonts/verdanab.ttf" --validation-font "$env:WINDIR/Fonts/segoeuib.ttf"
python scripts/evaluate_set_models.py --models decklab/data/set-models-expanded --data decklab/data/set-dataset-frozen-v4.1-final --training-data decklab/data/set-dataset-v4.1-final --output decklab/data/set-model-evaluation/fresh-v4.1-rerun.json
```

**Unmarked originals.** On the 51 reviewed printings, the scanner using its own card detector reported 16 of 25 genuinely blank symbol positions as unmarked. It left the other nine uncertain. It never reported absence on the 26 visibly marked fronts. It emitted two correct symbol suggestions and nine correct code suggestions on this deliberately varied sample, with no incorrect positive suggestions. The named review offered both Alpha and Beta in all eight cases where both were expected. It offered Beta in the other two expected groups without inventing Alpha; seven of the ten opened automatically as unmarked. The correct unmarked edition appeared in 23 of the 24 applicable named reviews. The exception was the playtest printing of Patient Turtle, which remained reachable through the full printing picker.

**Incorrectly estimated corners.** Using the same untouched image bytes, the original-front benchmark moved the four supplied corners away from their actual positions. With mild error averaging 1.4% of the card diagonal, it correctly called 16 of 25 blank symbol positions and accepted 14 of 16 visible code labels. At 7.0% average error, it called 2 of 25 blanks and accepted 1 of 16 codes. Neither condition produced a false unmarked result. These cases measure the whole crop-and-classify path when the supplied corners are wrong.

An independent scene renderer made 1,524 invented fronts in 18 conditions, for 27,432 whole-card views. On the identical pixels of fronts whose visible mark was correctly recognized with exact corners, mild corner error retained 1,028/1,273 code readings and 238/430 symbol readings. Severe error retained 43/1,273 codes and 1/430 symbols. Both Alpha and Beta were offered on all six clear classic ambiguity controls. There was one false empty-footer call after a detector miss and zero false empty-symbol calls across the full scene sweep. Raw mark readings are scored separately from suggestions of a physical set, since some invented words and glyphs deliberately lack a verified mapping.

Of the 696 scene cases with a known physical mapping, the scanner offered the correct set in 627 with exact corners, 510 with mild corner error and 20 with severe corner error. In the clear group, 99 correct sets were offered on their own and 528 alongside another plausible set. The remaining 69 produced no set suggestion. Throughout the sweep, 18 wrong code votes and six wrong symbol votes cleared their cutoffs. Partial glare accounted for 13 of the wrong code votes. All six wrong symbol votes came from severe corner error.

**Known-name review across sets.** A separate cohort had 277 distinct card identities across 114 sets and 11 product categories. It excluded the Oracle families used to develop the detector and those of the catalogue examples. On the 259 applicable named reviews, when the exact reference and byte-identical copies were withheld, the complete review placed the correct catalogue set first 171 times and in the first three 223 times. A repeat of the older, narrower 109-card visual comparison gave 57 correct first-set suggestions and 84 in the first three, compared with 67 and 86 respectively for the 260-set pair. With exact references present, both versions ranked all 109 printings first.

The historical 109-card runs withheld the query's printing key. Current runs of the narrower comparison also withhold byte-identical sibling images and record their printing keys in the report.

The portable expanded ZIP is `decklab/data/set-models-expanded.zip` with SHA-256 `1d7cd64d2ba3c4b16380243ef95cf2863d33e9890b943c60affa9f319ea5c273`. Its registry SHA-256 is `910aa8ff2f02a8b9b8925a115f3871000257907c82af8ec60033d5200fdc9f85`. The installed registry and the training export produced byte-identical coverage reports. The original-front and whole-card reports are under `decklab/data/set-model-evaluation/`. This command repeats the reviewed original benchmark against a verified local export.

```console
python scripts/eval_set_model_coverage.py --models decklab/data/set-models-expanded --truth decklab/tests/fixtures/set-review-originals.jsonl --images decklab/data/set-eval-v4-originals --require-frozen --out decklab/data/set-model-evaluation/reviewed-rerun.json
```

## Earlier 260-set model, December 7

The December 7 build used 24 epochs per model on an RTX 5080. Two independent fits produced identical ONNX graphs. The portable pair was installed and tested with ONNX Runtime `1.30.0` on Windows and Ubuntu under WSL. Its code vocabulary covered 149 paper codes and its symbol vocabulary covered 246 shapes.

**Isolated marks.** A fresh rendering seed (`675823`) produced 26,120 evaluation crops. It used two further code font families, Verdana and Segoe UI. Neither appeared in training or model selection. Each cue had 56 examples per known class and 2,000 unreadable or unsupported examples. The confidence cutoffs were fixed before this run at 0.9770 for lettering and 0.9811 for symbols. The first-choice columns below include every known mark, even when the model abstained. The last two columns measure the suggestions that cleared the cutoff.

| Cue | Known examples | Correct first choice | Correct first choice with partial occlusion | Known examples receiving a suggestion | Correct suggestions across all examples |
| --- | ---: | ---: | ---: | ---: | ---: |
| Printed code | 8,344 | 99.58% | 96.74% | 98.41% | 8,206 / 8,215 |
| Expansion symbol | 13,776 | 99.23% | 96.05% | 91.35% | 12,584 / 12,593 |

A separate test reserved entire unsupported identities. Across eight renderings apiece the code model incorrectly suggested a known code on 36/1,912 views of 239 unfamiliar strings. One-character neighbours accounted for 25 of those suggestions. The symbol model gave no suggestions on 160 views of 20 unfamiliar glyphs.

The following commands reproduce the December 7 test from revision `07cd1fae`. The one training sample per class in the extra directory satisfies the archive format. The evaluator reads its validation split and checks its pixels against the earlier corpus.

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

The priority for automatic set identification is cards people play, especially Commander staples, precon reprints with the same artwork, and older expansions with a visible set symbol. On the [known physical stack](scanning-spike.md#compare-cards-per-hour), report how many first presentations filled in the correct set without a tap, how many filled in the wrong set, and how many left the set unresolved. A finish-only question can still count as a correct set identification. Report Alpha and Beta separately if tested; they are low-priority checks for ambiguous fronts.

**Targets frozen December 8, 2026, before the real-card phone trial.** The baseline is Deck Lab revision `966a8381` with expanded model ZIP SHA-256 `1d7cd64d2ba3c4b16380243ef95cf2863d33e9890b943c60affa9f319ea5c273`. Physical acceptance is pending.

| Decision | Frozen target | How to score it |
| --- | ---: | --- |
| Detect an unmarked symbol position | ≥80% sensitivity | Among genuinely unmarked cards with a clear or mildly misaligned first photo, count the fraction the scanner automatically calls unmarked. An uncertain or missing result is a miss. |
| Avoid a false unmarked call | ≥99% specificity | Among genuinely marked cards, count the fraction receiving no automatic unmarked call. Pool across sets and report abstentions separately. |
| Handle an obscured symbol position | ≤1% false unmarked calls | Among first photos where glare, clipping or another obstruction prevents inspection of the symbol position, count the fraction the scanner automatically calls unmarked. Report glare and clipping counts separately alongside the pooled rate. |
| Shortlist the edition | ≥90% top-three set recall | Among ordinary first scans, count the fraction with the actual set among the first three distinct sets suggested, in display order. An empty shortlist or one missing the set is a miss. |

Use **Compare printings with photo** on cards whose physical edition and symbol presence you have checked. Include same-name, same-art reprints, a partly covered code, a sleeved card with glare, an older card with no footer code, and a card outside the model vocabulary. Label the capture conditions before inspecting the result. Score the first photo of each distinct card. Count an unmarked call only when the scanner reports one automatically. Record a collector opening **No set symbol on this card?** as a manual action.

Use the phone scanner's detected corners and record the result before manual intervention. Record the numerator and denominator for each target. A category with no examples stays unmeasured. Log whether a retake recovers a miss, keeping the original first-photo score. [Existing scanner trial](scanning-spike.md#compare-cards-per-hour)
