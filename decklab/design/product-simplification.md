# Deck Lab simplification plan

**1 December 2026 · The four workflows and the review of further candidates are complete.**

Deck Lab has two primary jobs. A player can manage a physical collection, including the decks and kit it is packed into. They can also find out how well a current or proposed deck works, even if they own none of its cards. Buying the missing cards and recording their arrival comes next. The [feature inventory](feature-inventory.md) ranks the current workflows.

The [18 workflow walkthroughs](feature-inventory.md#walk-through-the-18-workflows) map the ordinary entry points after the 2 December pass to the fixture-browser checks.

| Destination | What the player comes here to do |
|---|---|
| **Collection** | Find, add, import or correct cards. Find their printings and locations, manage tokens and accessories, pack decks together, and check what is in a box. |
| **Decks** | Create or import a list, edit it, understand its strengths and weaknesses, and test a proposed change. Keep **Build deck** or **Review** on the relevant deck. |
| **Shopping** | Work out what this collection needs and copy a list to buy. A collection with order tracking can also queue purchases and receive its own deliveries. |

### Start with one collector

One account manages a physical collection. Any number of people can play its decks or use its accessories. A single collector can keep all the records for those players. If several people do the bookkeeping, they can take turns using the same account. Edits are attributed to that account. Live co-editing and separate player profiles within the collection are outside the target workflow.

| Workflow | Today | Planned treatment |
|---|---|---|
| Find cards, manage storage and kit, build and evaluate lists | Each collector manages the cards, decks, tokens, storage and accessories in their own collection. A deck records its sleeves and box. | Bring the list and its evaluation together on the deck in section 3. |
| Pack and check a deck box | Home and personal collectors can pack their own decks together, resume one checklist under the same account, confirm what is in a box and take a deck apart. | Keep the deck header’s **Build deck** or **Review** link. |
| Decide what to buy | Each collector can open Shopping from a deck or select several lists in their own space. They can review quantities, copy the result and check uncertain copies at home. | Keep wants and checklists private to the account. |
| Record orders and deliveries | Orders, product records and receipts belong to home. Personal spaces have no incoming orders. | All collectors can finish and copy a shopping list. Home keeps its purchase queue, orders and receipts. Extending those to personal spaces would reopen E6-S22 in a separate change. [Order stories](stories.md#e6-record-orders-and-receive-cards) |

**Implemented on 1 December.** Migration `0033_home_collection` moves home kit to the household collection in one transaction. It keeps each item's ID, quantity, picture and links to decks and intact products. It removes the player field from current home deck headers and preserves earlier revisions. Private kit labels in pre-conversion deck history stay restricted to their original readers. Ambiguous ownership stops the migration before any change is saved. The consolidated kit starts private. [Upgrade fixtures](../tests/test_home_collection_migration.py)

Each collector edits their own collection. Household participants can also audit the shared physical cards using their own accounts. The audit review lets them accept or keep each observed difference. Existing profiles keep their own wishlists, notes and draft history. In **Help**, the original profile can download notes formerly recorded on its individual home accessories. Previously shared notes stay with the item. **Your deck drafts** lets the same profile download a saved edit, including a draft kept only in the browser they used. Public visibility grants read access. Server-wide controls such as simulation permissions stay administrative. [Household account setup](../../SELF-HOSTING.md#4-write-decklabconfigjson) · [Current member model](member-template.md)

**Completion check.** The PostgreSQL upgrade fixture starts with individually owned and shared home kit, a separate personal collection, a deck and an intact product. It checks their IDs, picture bytes and assignments after conversion, and rolls back an interrupted attempt. In Chromium, the former home player can download their own notes and drafts. Switching the same browser to the collector keeps the two profiles’ downloads separate. [Upgrade fixture](../tests/test_home_collection_migration.py) · [Private recovery walkthrough](../ui_review/draft-recovery.js)

### 1. Retire At the table

The [game history download](../README.md#download-game-history) preserves historical duels, Commander pods and opponent-specific sideboard plans. Help offers it to the current viewer. A trusted home visitor can download public records from the profile chooser. Owners can withdraw access to future downloads under **Who sees what → Game history**.

**Retired on 1 December.** Deck Lab no longer records games at the table. The counters, table markers, rematches, game-history screens, head-to-head and pod statistics, tonight’s pair suggestions, venue line-ups and opponent-specific sideboard tests have been removed. The library, deck pages and simulation results no longer use human game records. Decks keep their ordinary sideboard slots and handwritten notes. Home Commander decks show the household’s saved venue, bracket and house rules in **Check deck**. Forge can still simulate four-player games.

**Completion check.** Before retirement, HTTP fixtures compared both parties’ downloads of a mixed-space duel with what each could read in the Game log. The [download fixtures](../tests/test_play_download.py) cover a hidden opponent list, an owner-only sideboard plan, private pod labels and withdrawal of public access. In a Chromium fixture walkthrough, switching game visibility to Private removed the previously public duel from the next visitor download.

### 2. Keep packing, storage and accessories in Collection

Put **Pack decks**, **Storage map**, **Tokens** and **Sleeves & boxes** under Collection. Use one packing workflow whether someone selects one deck or several. Resolve previews, progress, physical allocations, box checks and confirmations against that collection. Keep pulls, transfers, returns, placeholders, exact printings, packed tokens, section audits and take-apart. Keep accessory pictures, playmats, dice and counters, sleeve assignments and quantities, box fit, filing locations and current capacity. Check that the account can edit the collection and guard against a stale checklist when resuming. [Physical collection workflows](feature-inventory.md#storage-sleeves-and-packing)

**Physical workflows simplified on 1 December**

| Removed | What the collector does now |
|---|---|
| Step-by-step resleeving instructions | Review the card, quantity, source deck and receiving deck, then confirm the physical move when marking the decks built. Each deck keeps its sleeve assignment. |
| QR codes on deck and intact-product labels | Print a card-sized label with the box name and colours. A product label also identifies the decks inside. |
| Capacity forecasts after pending deliveries | Check current occupancy and over-capacity warnings in Collection. Packing shows sleeve shortages and box fit. Shopping shows how many copies are on the way. |

**First packing slice (1 December).** Open **Collection → Pack decks** to compare up to twelve lists against the collector’s physical copies. Deck selection, list version, copy priorities, kit and printing choices, and checked pulls can be resumed by the same profile. Reopening checks the current plan. A changed physical plan needs a fresh review, and an older device cannot overwrite a newer checklist. Confirming a build reserves the copies for that deck. Taking it apart frees them in the same collection.

**Completion check.** Give two decks one loose copy they both need. Preview both together and show the one-copy shortage. Choose the deck to pack, select its kit and tick a pull. Close and reopen the checklist under the same account. The selected deck, list, choices and ticks return. Confirm the build and check that the other deck still needs a copy. Take the first deck apart and confirm the copy is free again. Repeat in a separate collection. Its copies cannot fill the first collection’s shortage, and a public reader cannot change either box.

The [Chromium walkthrough](../ui_review/packing-checklist.js) exercises this sequence for home and personal collectors in separate browser sessions. It also moves a known printing between two boxes, checks current storage capacity and opens card-sized deck and product labels in print media. The [build fixtures](../tests/test_packing_collection_build.py) cover partial printing records, stale transfers and public write refusals. The [database tests](../tests/test_packing_checklist_pg.py) check concurrent saves and migration from the former shared ticks.

### 3. Put deck evaluation on the deck

Replace Overview, Cards, Check deck, Practice and Simulate with two tabs. **Cards** holds the list, editing and import, deck notes, availability, and the link to the physical build. **Analysis** covers format rules, curve, land drops, colour sources, opening consistency, draw, ramp and interaction. Commander adds colour identity, legality, bracket disclosures and combos already in the list. A player investigating a weakness can open the relevant cards and look for an owned replacement. [Deck editor and checks](feature-inventory.md#deck-library-deck-pages-and-editor)

Older decks could save an **Alternative list** alongside the intended build, usually with substitutes for missing cards. The physical box can differ from either. Some older built decks have only their Alternative list as a record of what is packed.

Use the current saved list and a recoverable proposed edit for tuning. Support comparing them, keeping a separate idea when wanted, and reading older revisions. Keep existing box records and make retired Alternative lists and their substitution notes recoverable. For home decks whose only packing record was an Alternative list, use the full household collection audit after the simplification to confirm what is in each box. Until then, availability for cards in those boxes is provisional. Show current availability from the pool automatically. Preserve handwritten table notes and dated price snapshots when retiring the manual table-refresh action.

Keep **Forge gauntlet** and **Test this change** in Analysis. Use Forge’s standard outside opponents for the repeatable duel benchmark and for paired tests of eligible same-size edits, so even a collector’s first deck has opponents. Show the list tested, opponents, game count and uncertainty alongside the result. Label Commander duel evidence as 1v1. Keep the four-player Forge option and qualify the fixed published-precon lineup before using it as a reference. Keep **XMage** as the optional independent 1v1 cross-check against a compatible saved opponent on the same frozen lists, with separate engine results and explicit unsupported or unfinished games. The installed XMage bridge still has a qualification task. [Simulation inventory](feature-inventory.md#simulations-and-deck-experiments) · [XMage workflow and qualification](cross-simulator.md)

Retire the standalone Simulate destination, household field rankings and exclusions, custom opponent groups, and the practice drills for mulligans, category timing and one-basic-land experiments. Fold the useful mana and opening-hand results into Analysis. Retain the run permissions, worker limits, progress, stop and recovery controls needed by the supported tests.

**Deck page and proposed edits (1 December).** **Cards** opens the list, availability, written notes and physical build. **Analysis** brings together the format and card-role checks, curve, colour sources, opening consistency, land drops and simulation tests. The manual mulligan, category-timing and one-basic-land drills are retired. Earlier deck links open the corresponding tab or section.

After changing cards in the editor, choose **Compare lists** to compare the proposed cards with the latest saved revision. The same draft can be resumed, saved to the source deck, or kept as a separately named idea. A list edit preserves the source box’s reservations, including when an edit adds or removes the Alternative list used by an older built deck. A home box inferred from that list qualifies availability for the deck and for lists competing for its cards. A matching physical count, a confirmed correction or a repack confirms the box.

The [Chromium walkthrough](../ui_review/deck-evaluation.js) pastes a 100-card Commander list into an empty personal collection and compares the findings with the same list in a stocked home collection. It then recovers a proposed swap in a fresh browser session, keeps a separate idea, saves the edited source and checks the exact printings still reserved in the box. [Box reservation fixtures](../tests/test_provisional_box.py)

**One editable list and live availability (1 December).** On **Cards**, an older deck’s **Archived Alternative list** shows its original list and substitution notes. Public deck readers see the archived cards and any substitution notes previously shown in the current write-up. Only the deck’s own collection sees raw comments and notes after the Alternative list. Older revisions expose only the parsed cards to public readers. History keeps the corresponding archive with its revision. A collector can recover their own unsaved second-list draft through **Help → Your deck drafts**. When an older draft of the intended list contains unsaved substitution notes, its owner can download a private copy before resuming work on the cards and ordinary Notes. Editing the intended list leaves existing box reservations in place, including the provisional holdings of older home boxes.

Availability comes from the deck’s collection. A receipt, transfer or other pool change takes effect the next time the list is read. On **Cards**, deck owners can open **Archived availability table** to recover the original handwritten notes, saved counts and dated prices. **History → View saved list and compare** shows the table for that revision, including **View saved list** on a retired deck. The raw table can identify holders and orders, so only members of the deck’s collection and local scripts can read it. The [Chromium walkthrough](../ui_review/deck-evaluation.js) checks the older bookmarks, archive contents for an owner and a public reader, and the change in availability after a personal collector adds a copy.

**Deck tests and saved results (1 December, header updated 4 December).** On a playable list, choose **Test** in the deck header. The shortcut opens **Deck tests** in **Analysis** with the standard outside opponents for the list’s format, including for the first deck in an empty collection. **Test this change** compares an eligible same-size edit with the saved list using the same opponents and paired games. Saving or comparing a draft starts no games. Commander has a four-player Forge option on the same tab. The optional XMage check uses a compatible saved opponent and reports each engine’s completed and unfinished games separately.

**Earlier outside tests** opens the deck's saved Forge results across standard and custom samples. Select a receipt to see the tested list when its cards were captured, the opponents, recorded engine and win-rate ranges. These results remain readable after the catalogue changes or is removed.

The standalone Simulate page, household rankings, field exclusions and custom opponent groups have retired. Old deck-specific links open Analysis, and saved result links still open their evidence. **Active and unfinished runs** shows progress, permits an authorised stop, and lets the starter review a supported interrupted run before resuming. The [Chromium walkthrough](../ui_review/deck-evaluation.js) checks the benchmark, stopping, recovery and old links with disposable home and personal collections. Live qualification of the published-precon pod and the installed XMage bridge remains in the [work index](../../TODO.md#deck-lab-testing-and-forge).

**Completion check.** Paste a Commander list into an empty collection and inspect the same deck-quality findings an owner would get. On a deck with recorded box contents, try a swap and compare the lists. The cards in the box stay reserved until someone confirms the physical change. A reader can tell a Forge duel, a four-player result and an XMage cross-check apart.

### 4. Shorten the buying and ordering workflow

Start from one deck’s missing cards, or choose several decks to build at once and allocate each available copy once. Show what is already on the way, a cheapest-printing estimate, and a way to check uncertain copies at home. Review quantities, copy the list or queue the selected cards. Record what was actually ordered, receive all or part, correct discrepancies, and add the delivered printings to the collection. The account’s wishlist and checklist stay private to that account. [Buying and deliveries](feature-inventory.md#buying-wishlists-orders-and-deliveries)

Cut the summed report of independently calculated shortages, comparisons between two buying plans, alternative shop baskets, postage optimization, price histories, buy-under targets and reprint monitoring. Keep a usable purchase list and order history. A straightforward shop reference can accompany a card.

**Completion check.** Run the same two-deck shortage in a personal space and at home. With one loose copy and two planned decks that each need one, either deck can use it and building both calls for one more. Queueing the missing copy adds no supply. Ordering it at home covers the purchase need there, but packing still waits for delivery. In a separate partial-receipt case, include an unrelated old deck with no availability table. Receive one of two ordered copies. One enters inventory, one stays incoming, and the old deck needs no edit. Home’s incoming copies cannot cover a personal-space shortage.

**Shopping list and deliveries (1 December).** On a deck, **Find and buy cards** opens its list. In **Shopping → Cards to buy**, choose up to twelve saved decks from the same collection. Their lists share the available supply, including incoming copies at home. Review the quantities to copy and their dated cheapest-printing estimates. **Check copies at home** opens the current profile’s private checklist.

Home can review those quantities against the purchase queue, or use **Record ordered cards** to enter the printings actually purchased. **Orders & deliveries** keeps the incoming orders, receipts, follow-ups and history. The summed shortage report, buying-plan comparison, alternative shop baskets, postage optimization, price history, buy-under targets and reprint monitoring have retired. A queue row can retain a dated shop reference.

The [buying walkthrough](../ui_review/buying-list.js) follows the one-copy case through the home and personal shopping lists, the home queue, order and packing preview. It also records one corrected printing from a two-copy delivery and checks the outstanding printing and the unrelated deck’s revision. The [allocation fixtures](../tests/test_shopping_combined.py) cover foreign deck IDs, cards held by other decks and unavailable collection data.

### Further candidates

**Dedicated precon trials retired (1 December).** To test a stock list before buying it, open **New deck → Other ways to start → Use a published precon list**, save it as an idea and open **Analysis → Deck tests**. The picker checks the playable sections and their printings before filling the draft. An unreadable source line leaves the draft available to try again. In **Precons we could build**, **Start a deck from it** makes the same kind of idea. To record a box you physically own, use **Collection → Add by scan or import… → Add a precon**.

Old trial bookmarks lead into the new-deck editor and respect an existing draft. A previously saved trial keeps its deck address, history, test results and exclusion from buying and packing. The collector can choose **Keep as a deck idea** or change its build status when they want to use that list. Adding the physical precon records its own built deck and cards. [Saved trial fixtures](../tests/test_precon_trial.py)

**Completion check.** In Chromium, home and personal collectors each saved the same 60-card published list, opened its tests, then recorded the owned precon. Only the physical intake added the eight tracked copies. A public reader could read an older trial's archived test. The collector converted the trial and reopened the same eight-game result and tested list at the original address. [Published-list walkthrough](../ui_review/precon-ideas.js)

**Decisions implemented on 1 December**

| Feature | Decision |
|---|---|
| Automatic Commander deck generator | Retired **Build from cards free tonight**. Choose a commander or pair, find available cards by role, and add the cards you want in the editor. Existing deck lines, saved drafts and commander links still open. [Commander candidates](../web/commander-candidates.js) |
| Specialist swap assistants | Retired **Suggest a small swap** for casual decks and **Find early interaction** for precons. Move cards from Considering, use the owned-card finder or follow a replacement suggested in Analysis. A manually edited list can be compared and tested, and prior results remain on the deck. |
| Trade and loan administration | Retired two-sided trade entry, lending and returns. Use ordinary collection edits for incoming and outgoing copies. Eligible historical trades can still be reviewed and reversed as a whole in Activity. [Trade Undo](../lib/inventory/undo_mixed.py) |
| Advanced intake scanners | Kept camera, grid and batch intake, reviewed imports and shared deck and storage audit inputs. The household timing trial measures which capture mode works best for a known stack. [Timing trial](scanning-spike.md#compare-cards-per-hour) |
| Visit analytics | Kept page and request counts, the admin Visits view, the CLI report and the 400-day expiry. [Visit recorder](../lib/visits.py) · [Retention](../db/visits.py) |

**Completion check.** In Chromium, a collector chose a commander and found a free card by role. A personal collector opened an older partner bookmark and recovered the pair in the editor. On a 60-card list, a collector moved a card from Considering to the sideboard and saved it with the main deck intact. The collection walkthrough opened Scan for both collectors and checked access to Visits. The first-use walkthrough checked that camera and grid controls were available and reviewed a batch. [Commander editor](../ui_review/editor.js) · [Deck and collection walkthrough](../ui_review/deck-evaluation.js) · [Scan walkthrough](../ui_review/first-use.js)

### Delivery

Work through the numbered sections in order. For each one, update navigation, direct links, help, affected story decisions and fixture coverage in the same change. Exercise both home and personal-space paths with fixture data. Preserve permissions, scoped exports, relevant Undo actions and collection totals as workflows change. Backups, restore checks and server diagnostics continue as operator tools. Update the open-work index as each slice lands. [Work index](../../TODO.md#now) · [Access rules](privacy-by-default.md)
