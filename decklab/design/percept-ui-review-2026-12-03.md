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

## Follow-up verification

**Purchase queue keyboard focus.** Closing the card viewer restores the opener immediately. In the original build, the later `close` event restored it a second time and could take focus back from **Move**. The new browser case places focus on **Move** between those two events and reproduces the fault with the reviewed code. With the fix, strict Chromium passed all 20 queue cases. At 600 × 1000 with coarse pointer emulation and 200% text, the original **Move** button stayed focused across all nine resize steps in each theme. Enter opened its category chooser with no queue writes and the saved queue matched its initial state. The local receipts are `percept-queue-focus-pinned-baseline` and `percept-queue-focus-pinned-candidate` under `decklab/data/ui-review/`.

The matched Percept runs used the same synthetic starting states, policies and observation budgets at 100% and 125% root text. The baseline used `da755bb`. The candidate used that fixture archive with a hash-verified overlay of the changed web source. Both plans accepted the old and new visible cues where labels differed. All 36 episodes in each run qualified, with every independently scripted control confirming the target and effect. Policies verified 18 successes in the baseline and 19 in the candidate.

| Change | Independent browser check | Percept before and after |
| --- | --- | --- |
| **Compare lists** has its own row in the editor footer. | At 393 × 852, the same 361 × 44 CSS px button kept its position and focus through a held draft check and its completion at both text sizes. Enter opened the expected saved-versus-draft difference. The 320 × 480 case also passed at 200%. | At 100%, full stayed at 0 looks and reference went from 10 to 7. At 125%, full went from a miss to 0 looks in both draft states. Reference still missed at 125%, and narrow missed at both sizes. |
| **Sources and limits** sits in the **Deck rules** verdict. | At 393 × 852 and both text sizes, Enter opened the original **About these checks** disclosure and brought its summary into view and focus. The rule and bracket verdicts stayed the same. The 320 px case also passed at 200%. | All three profiles missed the original phone disclosure within 40 looks. Full reached the shortcut at 0 looks at 100% and 18 at 125%. Reference and narrow still missed. |
| The Library's **Preview** names the deck and sits below its link. | The first activation at 1280 × 852 opened the identified deck and selected its matching detail pane at both text sizes. The action stayed on one line for the reviewed deck. Wide-row checks verified that titles retained room beside availability. | Full tried the wrong button three times before opening the intended deck in the baseline at both sizes. With named actions it activated the intended deck first, at 0 looks and 18 looks respectively. Reference at 100% went from 7 to 9 looks. Reference at 125% and narrow at both sizes had activated the intended generic button in the baseline and missed the longer named action in the candidate. |
| **Everything arrived as ordered** sits beneath the delivery heading. | At 393 × 852 and both text sizes, the shortcut was visible on first load before **Order details**. Cancel restored focus. **Tick everything** updated the checks, then the separate review and recording flow verified the receipt. **Split copies** retained its own path. | The action moved from y=286 to y=238 at 100% and from y=317 to y=269 at 125%. Full stayed at 0 looks and both constrained profiles still missed. The full sentence remains the visible cue. |

**Advanced tests.** The ranked review from Percept also found that opening **Four-player and XMage tests** could leave the first new heading below the viewport. The 1280 × 852 baseline reproduced it at both text sizes. In the candidate, opening the disclosure scrolled 53 CSS px at 100% text and 59 CSS px at 125%. Enter and pointer activation both revealed the **Four-player Commander pod** heading. Keyboard focus stayed on the summary and Tab reached **Choose a pod**. Closing restored the prior Deck tests address. The local receipts are `percept-advanced-frozen-baseline` and `percept-advanced-final` under `decklab/data/ui-review/`. [Browser checks](../ui_review/forge-pods.js)

The constrained policies match each cue within one readable text chunk. Their phone spans were 110 and 79 CSS px. A scratch **All as ordered** button kept the same confirmation and still missed under both policies at both sizes. A separate offline Library check used the title and its row to propose a point inside the original intended **Preview** button at both sizes. That check measured the proposed point from saved geometry. The live first clicks are in the matched runs.

The local Percept follow-up folder `artifacts/decklab-percept-fix-validation/` holds `matched-results.md`, the raw `baseline-final` and `candidate-final` runs, and the candidate source hashes. `artifacts/decklab-percept-fix-harness/README.md` records the repeat commands and the setup for held draft checks. The nine native Chromium suites `shopping-queue-cards`, `editor`, `deck-evaluation`, `composition`, `receipt-layout`, `forge-pods`, `card-viewer-details`, `task-layout` and `buying-list` passed with strict console and cleanup on the same application files. Run each with `python scripts/ui_review.py --suite <name> --strict-console`. Local receipts are under `decklab/data/ui-review/percept-verified-*`.

The Buying-list test now waits for the reviewed deck selection's response. A replay on the original application reproduced its test failure by delivering the earlier pair's response before the requested single deck's response. With the deck selection matched, the reordered replay and the full Buying-list walkthrough passed. The final walkthrough receipt is `percept-verified-buying-list-waiter-fixed`. [Buying-list browser assertions](../ui_review/buying-list.js)

## Review the first entry point (4 December)

The December 1 simplification retired the standalone **Simulate** page, previously **Testing**, in `91eca29`. The benchmark had been relabelled **Test this deck**. The December 2 ordering change in `6dc8d3a` placed the entire **Deck tests** disclosure after the mana and role checks, grouping the rank 5 benchmark with specialized tests. The browser walkthrough used the disclosure's known selector, and the composition test required its position after the checks. In the Percept baseline, the disclosure began 1753 CSS px down at 393 × 852 and 2003 px down at 125% text. Seven of twelve synthetic policy trials missed it, although the independent browser control opened it. The December 3 follow-up addressed the secondary simulator disclosure. [Workflow ranks](feature-inventory.md#features-by-importance) · [Benchmark walkthrough](../ui_review/deck-benchmark.js) · [Composition checks](../ui_review/composition.js)

**Forge gauntlet** now opens the estimate and moves focus to the gauntlet from the top of Analysis. The browser case starts at the Cards tab with the disclosure closed. In Chromium the named button was fully visible at y=332 on a 393 × 852 viewport at 125% text and y=457 on a 1280 × 900 viewport at 100%. Only the separate **Start Forge gauntlet** action sent a start request. Use the normal landing state when reviewing whether an entry is discoverable. A fixture that opens the expected menu or disclosure in advance can check the workflow after entry. [Benchmark walkthrough](../ui_review/deck-benchmark.js)

| Workflow | Earlier entry | Current entry |
| --- | --- | --- |
| Commander pregame disclosures (#7) | The ordering change removed the top **At the Commander table** shortcut. The pregame disclosure started 2170 CSS px down on the reviewed phone and 2557 px down at 125% text. | **Pregame disclosures** beside **Forge gauntlet** opens and focuses **What opponents will face**. [Analysis](../web/stats.js) · [Commander table](../web/commander-readiness.js) |
| Scan or import collection cards (#10) | Batch intake started in **Collection tools**. The Percept intake scenario opened the menu in advance. | **Scan or import…** beside **Add a card** opens the existing chooser directly. [Collection actions](../web/collection.js) · [Intake walkthrough](../ui_review/first-use.js) |
| Read land-count details (#4) | The **Lands** verdict was actionable when the count was off target or incomplete. Eight of twelve synthetic policy trials missed the detail. | **Lands** opens and focuses **Land count** for any computed verdict. [Lands verdict](../web/stats.js) |

The browser walkthrough rejected a **Pregame disclosures** button under the **Bracket** verdict because it began at y=851 on the 393 × 852 phone fixture. In the Analysis header it began at y=370 and stayed fully visible at 125% text. The healthy **Lands** verdict was also fully visible at 125% text. Both actions opened and focused the original disclosures on phone and desktop. [Analysis walkthrough](../ui_review/deck-evaluation.js)

The first-use walkthrough checked that **Add a card** and **Scan or import…** fit in the initial Collection viewport on phone, tablet and desktop. Its disposable phone cases saved a scan with simulated text recognition and imported a plain-text list through the direct action. [Collection walkthrough](../ui_review/first-use.js)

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
