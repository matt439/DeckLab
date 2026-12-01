# TODO: open work

An index of open work, one row per item; each row points to the doc that owns the detail. The rules for editing it are at the end, in [How to read this file](#how-to-read-this-file). A fresh thread starts here: read **NOW**, then the owner of the row it picks up.

## NOW

**The only ordering in this file.** Keep every `DECISION` row here. Keep this block to the current aim and the next few actions; results go in their owners (HISTORY.md for what shipped).

**Current direction (2026-12-01).** Prioritise physical collection management and evaluating current or proposed decks, with buying and orders secondary. Start the [simplification plan](decklab/design/product-simplification.md#1-retire-at-the-table) with the historical game download. Verify what each viewer can retrieve before retiring **At the table**. Design retained workflows for [one account managing a collection](decklab/design/product-simplification.md#start-with-one-collector). Several people can play its decks without recording who uses each deck or accessory.

**Sessions and decisions.** The rows below track the shipped app. Use the simplification plan to select the checks that still apply as each workflow changes.

- **Household phones and iPad.** Use the [feature review walkthrough](decklab/design/feature-focus-review-2026-11-22.md#household-acceptance) to test physical readiness, storage and box audits (`E8-S28`, `E7-S32`), partial collections, buying and receiving, and first card entry. Resume drafts across devices (`E2-S16`), check touch and layout (`E2-S22`, `E11-S30`), global search (`E11-S31`), simulated pod controls and results (`E9-S11`), VoiceOver (`E11-S55`), real card and token photos from each phone and the [bulk scan timing trial](decklab/design/scanning-spike.md#compare-cards-per-hour) (`E7-S32`), and cold/repeat load timings (`E11-S64`). The [Safari Simulator evidence](decklab/safari/EVIDENCE.md) covers repeat functional checks on earlier builds.
- **Deck building.** Try the deck-linked checklist during an actual deck change (`E5-S44`). Revisit the precon tuning session (`E9-S40`) with the proposed assistant cuts. The plan's real-game retirement supersedes the Game log replay session (`E4-S35`).
- **Signed-in browser and wake.** Check the off page, deck save and photo upload (`E11-S02`), browser policy and camera (`E11-S63`), and real phone access, scanning and timed wake on the Linux installation (`E11-S58`). The wake-on-request check (`E11-S59`) follows the owner-authenticated NAS update (`E11-S75`, deferred). Time a real request through the hardened gate.
- **Forge and XMage.** Qualify Syr Elenora's engine behavior (`FG#4`), the corrected XMage bridge on the installed server (`E3-S40`), the separate Forge side-build speed/winner comparison (`FG#2`), and the published-precon pod (`E3-S55`). The plan's field retirement supersedes the live exclusion session (`E3-S23`). Real Forge runs need Matt's OK and run one workflow at a time on an idle PC. The completed replay and pod games are recorded in [PLAN.md](decklab/PLAN.md#details).
- **People.** Matt reviews and publishes the draft release (`E11-S49`). Arrange User2's device and [testing session](decklab/design/user-testing-user2.md) (`E11-S28`).
- **Waiting for data.** The earlier-lists browser check (`E3-S50`) needs a deck with several genuinely tested lists. The last server review found none.

## Deck Lab: access and privacy

**Owner:** [design/stories.md](decklab/design/stories.md), E10; privacy rules in [design/privacy-by-default.md](decklab/design/privacy-by-default.md), implementation slices and dependencies in [design/member-template.md §4](decklab/design/member-template.md#4-what-shipped-and-the-remaining-build-order).

| id | status | pri | size | item |
|---|---|---|---|---|
| `E10-S41` | DEFERRED | could | L | Per-deck public (decision A): only once someone wants it. |
| `E10-S18` | DEFERRED | could | M | Small person-space items (`E10-S18` first-visit landing, `E4-S19` game players): only if a member asks. Check Settings, Visits first. |

## Deck Lab: decks, kit and the table

**Owner:** [design/stories.md](decklab/design/stories.md), E1, E2, E4 and E8.

| id | status | pri | size | item |
|---|---|---|---|---|
| `E2-S16` | DECISION | could | L | Implementation built, including Quick edit and new-deck drafts. Left: same-profile resume, competing drafts and save/discard across the household's real devices; fixtures cannot qualify touch/Safari or device durability. |
| `E2-S22` | DECISION | must | M | Physical hardware/touch-usability follow-up on the household's iPhones and M2 11-inch iPad; the six-configuration Safari Simulator suite passes, on the P1 redesign since 2026-11-05 ([evidence](decklab/safari/EVIDENCE.md)). |

## Deck Lab: collection, orders and buying

**Owner:** [design/stories.md](decklab/design/stories.md), E5, E6 and E7. [Design discussion on building decks with a partially recorded collection](decklab/design/playing-with-a-partial-collection.md).

| id | status | pri | size | item |
|---|---|---|---|---|
| `E5-S15` | DEFERRED | should | M | User1 asks from the page for a card or a Forge run, Matt approves (`E3-S13`); not urgent. |
| `E5-S44` | DECISION | should | M | Try the [deck-linked checklist](decklab/design/stories.md#e5-s44) during a physical deck change. Later slices cover sleeved cards and reviewed transfers between decks. |
| `E7-S32` | DECISION | could | L | Try 10–20 real photos per phone (foils, sleeves, older cards and tokens) and [time a known stack](decklab/design/scanning-spike.md#compare-cards-per-hour) through live capture, gridded images and reviewed import. |

## Deck Lab: Commander nights

**Owner:** [design/stories.md](decklab/design/stories.md), E4 for playing at the table and [E9](decklab/design/stories.md#e9-commander-nights) for Commander nights.

| id | status | pri | size | item |
|---|---|---|---|---|
| `E9-S11` | DECISION | could | L | Real 16-game rotated pod, statistics and Stop/resume passed 2026-11-18 after the replay gate. Left: chooser, progress pill and result acceptance on the actual phone/iPad. |
| `E9-S40` | DECISION | should | M | Review the [early-interaction swaps](decklab/design/stories.md#e9-s40) with a player tuning a real precon. |
| `E4-S35` | DEFERRED | could | S | The [simplification plan](decklab/design/product-simplification.md) retires real-game recording. Reconcile the pending replay check when removing it. |

## Deck Lab: testing and Forge

**Owner:** [design/stories.md](decklab/design/stories.md), E3 and E11. [PLAN.md, Still to do](decklab/PLAN.md#still-to-do) owns `FG#4`. Its [Forge experiment details](decklab/PLAN.md#details) cover `FG#2` and `FG#3`.

| id | status | pri | size | item |
|---|---|---|---|---|
| `E3-S50` | WAITING | could | M | Check Show earlier lists in a browser once several tested lists exist for a deck. The 2026-11-18 scan found none. |
| `E3-S23` | DEFERRED | could | M | The [simplification plan](decklab/design/product-simplification.md) retires field membership. Reconcile the pending live exclusion check when removing it. |
| `FG#4` | DECISION | should | M+pc | Ordinary pilot's cast veto traced. Run the [two-game Syr Elenora / Lu Meng control](decklab/forge-trial/syr-elenora-pilot.md) in an approved idle window, then review both cast observers. |
| `E11-S28` | DECISION | should | M | Run the user-testing session with User2 from the prepared [checklist](decklab/design/user-testing-user2.md) (confirm his device first), then the follow-up review and stories. |
| `FG#2` | DECISION | should | L+pc | Agree an idle window for the [side-build speed and winner comparison](decklab/PLAN.md#details). The 2.0.16 replay was complete at the 2026-11-18 review. |
| `FG#3` | DEFERRED | could | M+pc | More experiment games (AI profiles, team-pump fix, override sets), decided with `FG#2`'s replay; the clean `fiery` test ran 2026-10-21 (C4 does what `fiery` does). |
| `E3-S40` | DECISION | should | L+pc | Corrected isolated bridge passed 8 positive games and independent identity/outcome checks. Left: deploy and qualify it live; earlier negative receipts remain, with genuine unsupported identities explicit. |
| `E3-S55` | DECISION | should | L+pc | Run the [published-precon pod](decklab/design/stories.md#e3-s55) with real Forge in an approved idle window and check the rotated seat results. |

## Deck Lab: running it

**Owner:** [design/stories.md](decklab/design/stories.md), E11.

| id | status | pri | size | item |
|---|---|---|---|---|
| `E11-S30` | DECISION | should | L | Try the [revised phone workflows](decklab/design/phone-visual-review-2026-11-30.md#build-order-and-phone-walkthrough) on a household iPhone. Check tap accuracy, Safari scrolling, the software keyboard, VoiceOver order and recognition with real card art. |
| `E11-S31` | DECISION | could | M | Global search in the top bar ([stories.md](decklab/design/stories.md#e11-s31)) is built and its `/` decided (2026-10-31): Matt checks the iPad field and phone sheet on devices. |
| `E11-S58` | DECISION | should | L | Full live smoke passed 16/16 with no warnings/failures/skips and a clean idle build (2026-11-18). Left: actual phones/card photographs and timed hardened-gate wake. |
| `E11-S49` | DECISION | could | M | Release zips, installs without git, the newer-release line and release notes are built; `v0.1.0` tagged 2026-11-14 and its draft release made; left: Matt publishes the draft. |
| `E11-S50` | DEFERRED | could | L | One Windows installer (winget Python and PostgreSQL, release zip, generated postgres password, config questions, services, one firewall prompt, phone address); after `E11-S49`. |
| `E11-S51` | DEFERRED | could | M | Update command for release installs (backup, replace, migrate, restart); after `E11-S49`. |
| `E11-S52` | DEFERRED | could | L | First-run setup page on the PC (home profiles, optional Enable simulations); after `E11-S50`. |
| `E11-S59` | DECISION | could | L | Installed gate/tunnel/Worker/Access and nightly timer reviewed 2026-11-18; timer wake observed in journal. Left: hardened gate deployment and timed real request wake with `E11-S75`. |
| `E11-S02` | DECISION | should | S | The "Deck Lab is off" Worker is deployed (`decklab/cloudflare/`): Matt checks a signed-in save, a photo upload, and the page with Deck Lab stopped. |
| `E11-S55` | DECISION | could | M | Accessibility audits and fixes of every page, both densities, done (2026-11-04); left: a check with a real screen reader (VoiceOver on the household's devices). |
| `E11-S57` | DEFERRED | could | L | A Linux install route (a script or container); after `E11-S50` (Windows first, Matt, 2026-10-31) and `E11-S49`. |
| `E11-S63` | DECISION | could | S | Live HTTP policy headers verified directly/through gate 2026-11-18. Left: real Safari/device scanning, browser-console and home-page wake checks; desktop automation unavailable. |
| `E11-S64` | DECISION | could | S | Live gzip/immutable versioned assets verified directly/through gate 2026-11-18. Left: phone/iPad cold/repeat timings; pre-change device baseline unavailable, no measured gain. |
| `E11-S75` | DEFERRED | could | M | Earlier NAS gate source/stack remains deployed. Authenticated HomeOps deployment is prepared and deferred until the owner is home to authenticate; hardening/bounds and real WOL checks follow. |

## Areas with no open rows

A new row for one of these gets its section back.

| area | owner | a row returns with |
|---|---|---|
| Magic decks and buying | Deck Lab's deck list (`python -m decklab.db deck list`) and Shopping (`#/shopping`: deliveries, the purchase queue) | a deck or buying project that spans sessions |
| Pokémon | `pokemon/collection.csv`, `pokemon/wishlist.csv` | a change Matt asks for |
| Deck Lab's known low issues | HISTORY.md, each feature's "Known low issues" | one getting in the way |
| Deck Lab: code hygiene | [SOURCE_AUDIT.md, Maintenance backlog](decklab/SOURCE_AUDIT.md#maintenance-backlog), E11-S36 to E11-S43 in [design/stories.md](decklab/design/stories.md) | a bounded maintenance task |

---

## How to read this file

Rules for writing it: read them before editing a row, not before picking one.

**This file is an index, not a work order.** One row per open item: an id, a status, two grades, one clause and a pointer. Why an item matters, how to build it and its acceptance criteria belong in its owner (usually its story in [design/stories.md](decklab/design/stories.md)); a second copy here goes stale unnoticed.

1. **A row leaves this file in the same commit that finishes it.** Flip the story's status in stories.md, add the dated entry to HISTORY.md, and delete the row; no closed rows stay here. An emptied section becomes one line under "Areas with no open rows".
2. **The owner is the source of truth.** When this file and its owner disagree, this file is stale.
3. **When part of an item lands, replace the clause with what's left;** don't append to it. Keep a row under about 300 characters.
4. **New work starts as a story** under a persona in stories.md (see [design/README.md](decklab/design/README.md)), then gets a row here. Work with no story (Forge, the database move) gets an `FG#` or `DB#` id, owned by PLAN.md.
5. **NOW changes only when its items finish or Matt reorders them.**
6. **Keep a ready reserve, not invented work.** When the queue runs low, check existing stories against the code before promoting them. Give each `OPEN` item a concrete first slice in its owner, name real dependencies, and separate coding from device checks, dates and costly runs. Story coverage in the design model is broader than this scheduled queue.

**`id`:** a stable handle, not an order. A story's id where one owns the item (`E10-S03`), else `FG#n` (Forge) or `DB#n` (database); a retired id is never reused. Other ids an item covers are named in its clause.

**`status`**, a closed list:
- `OPEN`: a concrete next slice is ready to work; later dependencies and acceptance gates are in its owner.
- `DECISION`: the next step needs Matt (a call, or his presence or devices). Always listed in NOW.
- `WAITING`: waits for a date or an outside event (a release, the end of a check week).
- `BLOCKED`: can't be worked today (a busy PC, a missing prerequisite).
- `DEFERRED`: paused by priority; picked up only when NOW admits it or its condition is met.

**`pri`:** the story's MoSCoW priority for its persona: `must` · `should` · `could`. Things Matt decided against (budgets, arrival dates, offline deck lists, Forge result backups) are `not_wanted` stories and never get rows.

**`size`:** as in the design model: `S` a session or less · `M` a few sessions · `L` a week or more · `XL` several weeks. `+pc` means the real cost is idle PC time for Forge games, run serially.

**Privacy:** like the design files, this is committed to a public repo, so anyone may read it. Nothing about tuning one player's decks against another's, no prices paid, no wishlist notes.
