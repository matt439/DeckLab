# What should stand out in Deck Lab

30 November 2026 · Design review against `c099475` · E11-S30

**Start with Popular decks. Give the win rate the strongest type, keep its estimated range directly underneath, and explain the 95% confidence level once for the board.** Then apply the same reasoning to the places where emphasis can change a decision about buying cards, saving a list or recording a delivery.

Deck Lab already has a type scale, three readable text colours, a warning palette and separate button styles. The recurring problem is *which fact gets which treatment*. On Simulate a date gets a coloured badge while the result gets nearly the same size as its sample count. In Quick Edit a price estimate can precede the reason Save is blocked. In a shop basket the largest amount can represent only the copies with known prices. Each needs a different first line.

## Popular decks

![Current and proposed Popular decks results on a dark phone, using the same invented decks and figures. The proposal separates the average win rate from its range and gives a partly tested result a visible qualification.](information-hierarchy-2026-11-30/simulate.webp)

In the study, **Woodland Council averages 64%**, with an estimated range of 61–67%. **Lantern Spirits averages 67%**, but only three of its twenty opponents have been tested. That difference in coverage matters when comparing the decks. The amber qualification belongs to the second result.

**The average is the result.** The endpoints give a range for that same estimate. The 95% describes the confidence interval calculation. The coverage line answers a separate question about how much testing took place. Forge balances going first and second and weights each eligible distinct matchup equally. A run with excluded matchups can have more saved games than games contributing to the rate. The result applies to this 1v1 sample. [Board](../web/gauntlet-board.js#L187) · [Coverage and exclusions](../web/gauntlet.js#L235) · [Grouping](../lib/forge/gauntlet.py#L354) · [Average and interval](../lib/forge/seqstats.py#L576)

Today the phone gives the estimate 16px semibold, its caption 13px, and both the interval and game coverage 14px in the same secondary ink. The interval line starts with the confidence level. Read down the left edge and it looks like a second score. An amber age badge sits above both. The shared figure's accessible name includes the interval and game count, then the adjacent text can announce them again. [Row styles](../web/gauntlet-board.css#L20) · [Figure styles](../web/sim-ui.css#L16) · [Accessible name](../web/sim-ui.js#L65)

| Where the eye goes | Recommended treatment |
|---|---|
| Which deck and list? | Keep the thumbnail and full, wrapping title. Keep the list version beside the identity. |
| How did it do? | Set the percentage in large, semibold, neutral ink with **Average win rate** attached. Align successive rows so someone can scan down the results. |
| How precise is that estimate? | **Estimated range** and its endpoints share one quieter line. The board's **How to read results** disclosure explains that each range is a 95% confidence interval for the average against the sampled opponents. Keep Forge, format and 1v1 scope visible when it is closed. |
| What evidence backs it? | Group opponent coverage and game count beneath the result. Give ordinary test age regular text. Keep the real date available. Show any difference between played and rated matchups with the score it qualifies. |
| What can I do? | On a completed row **Details** leads to the evidence. **Review run estimate** stays available to eligible viewers. On an untested row, **Test deck** becomes the useful action. Keep the explicit estimate and confirmation. |

Priority changes with state. **Partly tested** belongs beside a partial score with its coverage. **Earlier list** belongs before a historical score. **No usable win rate** and its reason take the figure's place when games exist but supply no rate. **Untested** is a different outcome. Keep a real 0% and a genuinely unavailable interval distinct. An unreadable list leads with its problem. The scope, rate, interval and coverage should each be heard once in the same order a sighted reader encounters them. [Current states and actions](../web/gauntlet-board.js#L221)

The same distinction applies above the results. A person reading saved simulations can give the allowed-to-run policy little attention. Someone trying to start a run needs the reason when it is unavailable. Keep the ordinary policy summary quiet and give the specific reason prominence at the run action. Keep four-player pods visibly separate from the 1v1 board. [Simulate header and gate](../web/matchups-overview.js#L526)

## Buying and building

![Current and proposed Shopping combined-shortage rows with the same invented card requirements. The proposal makes the quantity to buy prominent and groups the arithmetic and queue information underneath.](information-hierarchy-2026-11-30/workflow.webp)

**Combined shortages.** The section already leads with a total and lets the player expand each card. Inside each row, however, quantity to buy, quantity wanted and copies available now share a single metadata string. A purchase-queue badge can draw the eye first. Lead each card with **copies to buy**, including the unit. Group the inputs underneath so the arithmetic can be checked. Incoming copies have already reduced the shortfall. Queued copies are a buying intention and remain separately labelled. Keep the selected decks, per-deck quantities and any stock held elsewhere reachable in the disclosure. [Result and row](../web/shopping-combined.js#L178)

For Lantern of Echoes, the two decks want eight copies. Three available now and one incoming leave **four to buy**. Two copies appear in the purchase queue. The row still needs to say four, even when the buying plan already mentions the card.

### High priority

**By shop.** A basket can display a positive **Total** followed by “for 0 priced rows.” In a synthetic two-copy row with one price missing, the calculation returned A$3.25, zero fully priced rows and one incomplete row. Label the amount **Known card subtotal A$3.25** and put **Some copies unpriced** beside it. With full coverage use **Card subtotal**. With no known price say so. Keep postage on its own labelled line and optional add-ons below the required basket. The per-row partial subtotal already follows this pattern. [Total renderer](https://github.com/matt439/DeckLab/blob/c099475a323c941dc1e319faead1c1459a5c2312/decklab/web/shopping-baskets.js#L121) · [Partial row](https://github.com/matt439/DeckLab/blob/c099475a323c941dc1e319faead1c1459a5c2312/decklab/web/shopping-baskets.js#L64) · [Subtotal calculation](https://github.com/matt439/DeckLab/blob/c099475a323c941dc1e319faead1c1459a5c2312/decklab/lib/api/shop_baskets.py#L114)

**Quick Edit → Checks.** Missing copies, estimated price, blocking problems and warnings can appear in that order in one bold sentence. A player trying to save can mistake buying the cards for the remedy. Lead with **1 problem blocks saving** and the first fix. Give advisories and physical shortages separate labelled lines. The editor footer already gives blockers precedence. [Checks summary](../web/editor-save.js#L227) · [Editor footer](../web/editor-screen.js#L1076)

**Receive delivery.** The action bar can repeat the instruction to select a part. Once a part is selected, a bold tick count appears above the quieter reason Record cannot proceed. Show the selection instruction once. While blocked, lead with the first actionable reason and keep progress underneath. Once eligible, lead with the checked copies and the review action. Keep a required reload prominent. Unticked copies can remain pending and blank condition/language can be accepted. Preserve the product-only path and the action that focuses the first blocker. [Action bar](../web/receipt-workflow.js#L72) · [State transitions](../web/receipt-workflow.js#L105)

**Commander Overview.** A paragraph naming cards, combos and tutors can precede a small “Deck rules need attention” or incomplete-check line. It refers the player to “Stats” while the destination reads **Check deck**. Lead with the playability problem and a **Check deck** link. Give the declared bracket aim and detected minimum their own labels. Keep card-level evidence under **What opponents will face**. The Check deck panel already groups successful checks and exposes failures. [Overview](../web/commander-readiness.js#L215) · [Checks](../web/stats.js#L991)

### When the player changes the filter or sort

**Collection → Find cards.** Owned quantity stays bold on the right of a phone row even after selecting **Free now**, **On the way** or **Spare**. Give the active filter's labelled count that position. For a card with six owned and one free, **1 free now** answers the free-copy search. Keep ownership underneath. Carry untracked basic-land allocation and uncertain printing assignment into the visible answer when relevant. [Row and tile](../web/collection.js#L740)

**Library and deck readiness.** A Ready first tile can show inventory, recorded games, Forge, kit and box status together. A collection can cover the list while the recorded box holds a different list. Under **Ready first**, pair a known box mismatch with the inventory verdict. Under a strength sort, lead with the scoped simulation result and its partial or historical qualification. Preserve deck identity and show counts only to permitted viewers. [Library](../web/library.js#L802) · [Inventory verdict](../web/deck-availability.js#L145) · [Box comparison](../web/assembly-sections.js#L162)

## Other places to apply the same rule

| Surface | What should be easy to pick out |
|---|---|
| **Deck vs deck and Rankings** | Touch matchup rows put a bare range beside a win rate. Give the range a visible label. Rankings gives the rating percentage its largest type. Lead Rankings with **Rank 3 of 8** and its likely rank within that connected group. Keep the modelled rating labelled, alongside any unsettled or excluded status. [Matchup rows](../web/matchups-overview.js#L467) · [Ranking row](../web/matchups-overview.js#L742) |
| **Simulated and recorded pods** | In a simulated four-player result, align the four deck names and win shares as peers, with the 25% equal-share reference and interval convention stated once. In the real Game log a single paragraph combines wins, draws, fair share and range. Lead with **Won 4 of 12 decided pods**, keep draws beside that denominator and label the table-size-adjusted benchmark separately. Preserve exclusions and the insufficient-games state. [Forge pod results](../web/forge-pods.js#L435) · [Real pod results](../web/play-pods.js#L116) · [Worked fixture](../tests/test_pod_results_ui.py#L13) |
| **Sleeves and boxes** | The picker can put “10 sleeves short” last in small muted text while an assignment earns bold amber. Lead with the shortfall or known capacity problem. Use the counts underneath to explain it. Keep shared use, a move from another deck and unknown capacity explicit. [Picker](../web/accessories.js#L938) · [Existing deck kit warning](../web/accessories.js#L144) |
| **Administration** | Maintenance opens with the time history was checked. Give a failed or overdue job name and outcome more emphasis than routine success and timestamps. Distinguish inability to read history from a recorded failure. [Maintenance panel](../web/settings.js#L271) |

Three existing screens show what to keep. **Build decks** pairs its main progress count with “card copies pulled” and separates optional steps. **Activity** gives the change the headline and sets the actor/source and time underneath. **Global search** leads with the matching name, followed by relevant availability. These are good patterns for progress, history and identity. [Packing](../web/assembly-finish.js#L86) · [Activity](../web/activity.css#L17) · [Search](../web/global-search.js#L244)

## How to use the existing type and colour

| Role | Treatment |
|---|---|
| **Answer or blocker** | Pick the fact that answers the user's current question. Use full ink and semibold. A comparison board can afford a larger numeral. A sentence such as **Reload this delivery before recording** gains more from first position and clear wording than oversized type. |
| **Identity, unit and scope** | Keep the deck/card name legible and attached to the result. Set units and short labels in the upright reading font. Use tabular figures for comparable quantities and keep signs, percent symbols and currency attached to their values. Align repeated results in a stable position. |
| **Supporting evidence** | Use regular body or metadata type and secondary ink. Keep related label/value pairs closer together than different facts. Allow a whole pair to wrap. On desktop, a shared column heading can carry the unit. Restore it locally when columns stack on a phone. |
| **Dates, provenance and method** | Use the existing metadata step (14px on a standard phone, 13px in the lab) and readable tertiary ink on plain surfaces. A disclosure can hold a repeated definition or detailed arithmetic. Leave the qualifier that changes the current answer visible. |
| **Attention and action** | Use violet for actions/selection and existing status colours with explicit words. An amber **Partly tested** earns attention because it affects comparison. A saved test date usually reads well as plain text. Keep focus indicators and touch targets when reducing a button's visual weight. |
| **Italics** | Use for a short aside, quotation or established card-text convention where a change of voice matters. Keep scores, units, warnings, prices and controls upright. Use weight for the decisive words, spacing for grouping and colour for meaning. |

The current full, secondary and tertiary inks on the standard row surface have contrast ratios of approximately **16.3, 9.9 and 6.7 to 1 in light**, and **14.0, 9.9 and 6.4 to 1 in dark**. The decorative fourth ink is about 3.2 and 3.5 to 1 respectively. Deck Lab already reserves it for marks. Keep ordinary text at 4.5 to 1 or higher on its *actual* background, including selected and tinted rows. Check that the hierarchy still reads with colour removed. [Theme tokens](../web/tokens.css#L161) · [W3C contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [W3C use of colour](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html)

## Implementation order and acceptance

1. **Prove the result row on Popular decks.** Ask a reader, with the help closed, “Which deck shows the higher average? What range goes with it? Which has fuller opponent coverage?” Then ask where to find the confidence level and whether a partial or earlier-list result can be compared on the same terms. Try untested, excluded, missing-interval, 0% and inaccessible states. Check that Details and estimate review still reach the right deck.
2. **Prove the same approach on buying and blockers.** Using Combined shortages, ask “How many copies are still needed across both decks? How many are already incoming? Which are only queued?” Repeat with a shared card and with all shortages covered by incoming copies. Use a partially priced basket and ask what amount is known and whether it includes postage. In Quick Edit and Receive, ask what prevents continuing, act on it and check which information takes priority afterwards.
3. **Apply it where the task changes the answer.** Start with Commander readiness, Find cards and the library. Then extend to rankings, pods, kit and maintenance. Reuse a shared component when the units, qualifiers and missing-value behaviour match. Review the phone card and desktop table together.

For each slice, capture the same fixture before and after at 393px and in the lab, in light and dark. At 320 CSS px and with enlarged text, long titles, units, full endpoints and actions should wrap and remain reachable. Check a coarse-pointer tablet as well as a fine-pointer desktop. Inspect reading and focus order, duplicate announcements and labels with colour suppressed. Compare how many results remain visible once the first result is in view. Finish on a household iPhone with ordinary scrolling and VoiceOver, asking the task questions above without explaining the layout first. [Fixture harness](../ui_review/README.md) · [W3C reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)

## Evidence

The supplied phone image establishes the initial misreading. Both design studies used the current app renderer, invented records, placeholder art and a 393 × 852 coarse-pointer Chromium viewport. Each right-hand image is a temporary browser preview with the same records as the image on its left. The artwork and deck results in the public figures are synthetic.

| Check in Chromium 158 | Observed |
|---|---|
| **Popular decks**, dark | The preview increases the score from 16px to 32px and the label from 13px to 16px. The two rows grow from 203/225px to 221/243px, an 18px cost per row. Scope is still visible, and opening **How to read results** reveals the 95% definition. |
| **Combined shortages**, light | The quantity to buy moves from 14px regular text to a 24px bold numeral with a 16px semibold unit. The first closed row grows from 133.5px to 158.2px. The extra line exposes the incoming copy needed to reconcile the quantities. |
| **Narrow preview** | Both proposals fit a 320px-wide viewport with the CSS root font doubled. Row actions and disclosures retain at least 44px of height. This exercise covered the pictured records. |
| **Receive delivery**, current phone UI in both themes | In an unselected multipart receipt the selection prompt appears twice. Selecting the first part puts **0/12 ✓** at 14px semibold above the actionable reason at 14px regular. Ticking the first two-copy row changes the count to **2/12 ✓** and makes the review available. |
| **Quick Edit**, current 1440 × 900 dark UI | A synthetic Commander draft with an invalid title showed **12 missing · 1 problem · 3 warnings** as one 14px bold line. The blocker box does follow it. Its 16px heading is semibold, while the 16px advisory heading is bold. |

The other findings come from the linked renderers and calculations. The fixture suites for the current board, shop baskets and recorded-pod summary passed 53 tests. The existing phone checks exercise multiple board states and verify that the result text appears. Understanding it at a glance still needs to be tried on a phone. The prior walkthrough covers the changes already shipped for deck identity, cards, packing and the game launcher. [Fixture routes and repeat commands](../ui_review/README.md) · [Current board checks](../ui_review/phone-workflows.js#L190) · [Earlier phone walkthrough](phone-visual-review-2026-11-30.md#implementation-and-fixture-results) · [Earlier typography study](visual-polish-typography-2026-11-07.md)

## Implementation and verification

**Popular decks.** In the implemented phone fixture, Woodland Council shows **64% Average win rate**, an estimated range of **61–67%**, and **20 of 20 opponents · 2,000 games**. Lantern Spirits shows 67%, but its partial label identifies three tested opponents and the row says how many games contributed to the rate. **How to read results** supplies the 95% definition once. The first score grew from 16 to 32 CSS px. Its row grew from 203 to 222 px. With the first row in view, two complete results fit above the phone tabs, down from three. Six fit on the desktop, down from eight. The accessibility tree contains the first rate, interval and coverage once each. [Implemented Popular decks at 393 px](information-hierarchy-2026-11-30/implemented-popular-decks.png)

**Buying.** Lantern of Echoes leads with **4 copies to buy**. Eight wanted, three available and one incoming explain the four. The two queued copies stay on a separate line. The first closed row grew from 134 to 170 CSS px, and its quantity grew from 14 to 24 px. Opening the source details at 320 px with doubled text now keeps the page at 320 px and the next deck selection reachable. With one priced copy and one unpriced copy, the basket shows **Known card subtotal A$3.25** and **Some copies unpriced**. Postage and optional add-ons have their own lines. [Implemented Combined shortages at 393 px](information-hierarchy-2026-11-30/implemented-combined-shortages.png)

**Forms, cards and deck readiness.** A blocked draft lists the first fix above its advisories and physical shortages. Receive delivery shows its first blocker, then the checked copies or selected product when review is available. A changed delivery offers a reload. The Commander Overview links to the relevant **Check deck** section and labels the declared aim and detected minimum. Find cards puts the selected count first. Ready first pairs the library's inventory verdict with a known box mismatch. Under the strength sort, an earlier or partial result carries that qualification with the score.

At 320 px with doubled text, the Quick Edit footer moves into the document flow. The full counts and the word **Unsaved** each fit on one line, and Undo is reachable after scrolling. Giving a long spare card's name the full row width reduced its height from 1,380 to 731 CSS px in the same fixture. At 393 px the revised list still fits six complete Free now rows or four Spare rows.

**Matchups, pods, kit and maintenance.** The ranking fixture reads **Rank 3 of 8**, then **Likely rank 2–6**, before its modelled rating. The four simulated pod shares use one 25% reference. The real pod example reads **Won 4 of 12 decided pods** with one draw counted separately. Sleeve and box choices show shortages and fit problems before assignment details. A failed or overdue job leads maintenance history, and a history read failure has its own message.

The guarded Chromium suites exercise invented records in both themes at 393, 820 and 1440 CSS px and at 320 px with enlarged text. The board and forms suites exercise application routes. The secondary suite mounts the production components with matched records and records their accessibility trees. Repeat the three `hierarchy-` suites with the [fixture commands](../ui_review/README.md). The remaining household check is ordinary scrolling, touch, VoiceOver and the unaided task questions in [Implementation order and acceptance](#implementation-order-and-acceptance).
