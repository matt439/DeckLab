# Deck Lab UI review with Percept

3 December 2026 · Deck Lab `da755bb38f82f5a5c64bc62a51fd58971abf0994` · Percept `81d5279e2d4536acebe36a8093994978c8064897`

## Coverage

The review followed [all 18 ranked workflows](feature-inventory.md#walk-through-the-18-workflows) at 57 decision points in synthetic Deck Lab fixtures. All 654 Percept episodes qualified at 393 and 1280 CSS px, at 100% and 125% CSS root text. Qualification verified the fixture and recorded evidence. The deterministic policies themselves recorded 375 verified successes, 278 misses and one actionable cue without a verified effect.

All 38 Deck Lab browser suites had a qualified attempt, with 859 passing case reports and unsuccessful attempts retained. The review accounted for all 246 inventory entries. A qualified browser-suite mapping or a passing component check covered at least one branch of 199 of the 201 browser and administration entries. All 104 selected component checks passed. Configured outside sign-in and Home Screen enrollment remain unexercised. The fixtures also leave household use, physical devices and real simulation engines for separate acceptance.

## Preserve purchase queue keyboard focus

The keyboard-focus follow-up is [E5-S45](stories.md#e5-s45) under the purchase queue workflow in [E5-S06](stories.md#e5-s06). The test uses synthetic cards in Chromium at 600 × 1000 CSS px, with the light theme, coarse-pointer emulation and 200% root text (32 CSS px).

1. On **Shopping → Purchase queue**, focus **Move** on the synthetic unchecked card. Verify that it is the active element.
2. Resize to 1000 CSS px wide, then to 1440 px, then back to 600 px. Keep the same page and row.
3. The intermittent result is focus moving at 1000 px to the card viewer button in the same row, even though the original **Move** node stays connected and CSS-visible. In the instrumented failure, focus stayed on the viewer through the remaining sizes.

The original and one instrumented run reproduced the transfer. A separate instrumented repeat passed all 20 cases. Preserve focus on the original action while it remains available and verify that pressing Enter after the resize still opens **Move**. The existing [queue browser case](../ui_review/shopping-queue-cards.js) performs the resize and checks node identity. The failing diagnostic and passing repeat are indexed in Percept's `qualification/qualified-index.json` under `shopping-queue-cards`.

## Design experiments

| Decision | Evidence | Candidate to test |
| --- | --- | --- |
| Find **Compare lists** while editing at 393 px | At 125% text the label wrapped across two rendered lines. The scripted browser clicked it successfully. The full structured policy matched it when a 110 CSS px test column kept the label intact. The reference and narrow profiles still exhausted 40 looks. | Compare a stable, dedicated **Compare lists** action against the current toolbar at 100% and 125% text, with the draft check settled and while it updates. |
| Find the sources and limits of Commander checks | On a 393 × 852 viewport, **About these checks** began 2419 CSS px down at 100% text and 2817 px down at 125%. The scripted browser opened it at both sizes. All three phone policies used their 40 looks without finding it. | Compare a **Sources and limits** link by **Deck rules** or the detected bracket. Verify that it opens the same disclosure and brings its heading into view while preserving the verdict. |

The full scanner also chose the wrong deck from repeated **Preview** labels before finding the intended row. On phone, the constrained policies missed **Everything arrived as ordered** at both text sizes while the scripted browser opened it. These observations support further experiments with row context and receipt placement. Percept measures discovery under its policy and observation budgets. Participant behavior requires participant evidence.

## Reproduce from Percept

Use the Percept commit above and a local Deck Lab checkout with [headless review prerequisites](../ui_review/README.md), plus Percept's contract dependencies. The launcher archives the reviewed Deck Lab revision and starts disposable synthetic data. Run from the Percept checkout. This example assumes sibling checkouts and a Windows Deck Lab virtual environment.

```powershell
$decklab = (Resolve-Path '../DeckLab').Path
$fixturePython = Join-Path $decklab '.venv/Scripts/python.exe'
$out = 'artifacts/decklab-percept-review'

python -m percept.decklab_review preview
python -m percept.decklab_review run --decklab $decklab --fixture-python $fixturePython --output $out
python -m percept.decklab_review run --decklab $decklab --fixture-python $fixturePython --output "$out/enlarged" --text-scale 125
python -m percept.decklab_review_qualification --decklab $decklab --fixture-python $fixturePython --output "$out/qualification"
python -m percept.decklab_review_components --decklab $decklab --fixture-python $fixturePython --output "$out/components"
python -m percept.decklab_review report --output $out --additional-discovery 'enlarged/discovery.json'
```

To investigate the focus issue alone, run `python -m percept.decklab_review_qualification --decklab $decklab --fixture-python $fixturePython --suite shopping-queue-cards --diagnose-native-drift --output "$out/queue-focus"` from Percept. Use a fresh output for each repeat. The instrumented result records the original **Move** node and the active control after each resize.

The suite counts include follow-up fixture runs. The capture retry used `--suite capture --relaxed-console` for expected missing opponent data. The Shopping and whole-order Undo retries used `--diagnose-native-drift` to open the current disclosures and match the current preview and Undo responses in the archived fixture. The qualification wrapper retains the original receipts and skips screenshot-dependent assertions.

The original report, full 246-entry ledger and raw receipts are in Percept's ignored `artifacts/decklab-ui-review-20261203/` directory. The decision paths and runners are versioned in Percept, so a fresh checkout can generate its own evidence.
