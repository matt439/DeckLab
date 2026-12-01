# Deck Lab simplification plan

**1 December 2026 · Implementation in progress**

Deck Lab has two primary jobs. A player can manage a physical collection, including the decks and kit it is packed into. They can also find out how well a current or proposed deck works, even if they own none of its cards. Buying the missing cards and recording their arrival comes next. The [feature inventory](feature-inventory.md) describes the starting point.

| Destination | What the player comes here to do |
|---|---|
| **Collection** | Find, add, import or correct cards. Find their printings and locations, manage tokens and accessories, pack decks together, and check what is in a box. |
| **Decks** | Create or import a list, edit it, understand its strengths and weaknesses, and test a proposed change. Keep **Build / Review box** on the relevant deck. |
| **Shopping** | Work out what this collection needs and copy a list to buy. A collection with order tracking can also queue purchases and receive its own deliveries. |

### Start with one collector

One account manages a physical collection. Any number of people can play its decks or use its accessories. A single collector can keep all the records for those players. If several people do the bookkeeping, they can take turns using the same account. Edits are attributed to that account. Live co-editing and separate player profiles within the collection are outside the target workflow.

| Workflow | Today | Planned treatment |
|---|---|---|
| Find cards, manage storage and kit, build and evaluate lists | Personal spaces already have their own cards, decks, tokens, storage and accessories. | Decks and kit belong to the collection. Remove the **Played by** field, player filters, accessory-owner choices and hand-off steps. Keep which sleeves and box a deck uses, their quantities and where the cards are. |
| Pack and check a deck box | Full packing, saved box checks and repairs use the home pool. Personal spaces can already do a temporary deck scan. | Pack one or several decks, save and resume a single checklist, confirm box contents, correct a discrepancy and take a deck apart. Retire the live checklist synchronization between players. |
| Decide what to buy | Personal spaces can copy shortages across their own decks and keep private checklists. The full Shopping page and purchase queue are home-only. | Give every collector a direct route to select decks, count competing copies once and copy the resulting list. The account's wants and checklists are private to that account. |
| Record orders and deliveries | Orders, product records and receipts belong to home. Personal spaces have no incoming orders. | All collectors can finish and copy a shopping list. Home keeps its purchase queue, orders and receipts. Extending those to personal spaces would reopen E6-S22 in a separate change. [Order stories](stories.md#e6-record-orders-and-receive-cards) |

Convert the existing home collection in one pass. Keep its card pool together and assign all home kit to the household collection account, including kit previously recorded under either home player. Keep the quantities, pictures and links to the decks and intact products that use them. Once those links are preserved, remove the home player assignments. This conversion needs no hand-off from the second player.

Each account edits its own collection. Separate collections remain independent. Profile-private wishlists, notes and drafts retain their existing access and stay recoverable. Public visibility still grants read access only, and server-wide controls such as simulation permissions stay administrative. [Current member model](member-template.md) · [Current feature access](feature-inventory.md#sharing-personal-spaces-and-changes)

### 1. Retire At the table

Start with a read-only download of historical games and sideboard plans while the existing profiles and screens are available. Apply the current game, deck and plan visibility rules to each download. Keep the download reachable after the screens are retired, and keep the Public games switch so an owner can withdraw access to future downloads. [Game visibility](../lib/api/play_records.py) · [Pod visibility](../lib/api/play_pods.py)

Remove live duel and pod counters, table markers, game recording, rematches, game-history screens, head-to-head and pod statistics, and opponent-specific sideboard plans and tests. Retire tonight’s pair suggestions and venue line-ups. Keep the household’s saved venue, bracket and house-rule notes with its Commander deck checks. Follow the retired features into the library, deck Overview, comparison pages, simulation results and admin settings to remove shortcuts, filters and summaries that rely on human game records. Decks still have sideboard slots and written notes. Commander deck checks and simulated four-player games belong in Analysis. [Real games and sideboarding](feature-inventory.md#play-and-record-real-games)

**Completion check.** Compare downloads of the same mixed-space duel from both participating accounts with what each can see today. Include a hidden opponent list, a private sideboard plan and a pod with private seat labels. Turn off Public games and repeat as an unrelated reader. Once these checks pass, retire game recording at both the page and API. A player can still use a deck, its ordinary sideboard and its analysis without entering a game result.

**First slice (1 December).** The [game history download](../README.md#download-game-history) is available from Help, Game history and the trusted home network’s profile chooser. [HTTP fixtures](../tests/test_play_download.py) compare the files with the Game log for both parties to a mixed duel and check private plans, pod labels and withdrawal. In a Chromium fixture walkthrough, switching Game log to Private removed the previously public duel from the next visitor download. The next slice removes the recording screens, APIs and their dependent features.

### 2. Keep packing, storage and accessories in Collection

Put **Pack decks**, **Storage map**, **Tokens** and **Sleeves & boxes** under Collection. Use one packing workflow whether someone selects one deck or several. Resolve previews, progress, physical allocations, box checks and confirmations against that collection. Keep pulls, transfers, returns, placeholders, exact printings, packed tokens, section audits and take-apart. Keep accessory pictures, playmats, dice and counters, sleeve assignments and quantities, box fit, filing locations and current capacity. Check that the account can edit the collection and guard against a stale checklist when resuming. [Physical collection workflows](feature-inventory.md#storage-sleeves-and-packing)

| Remove | What the player still needs |
|---|---|
| Step-by-step resleeving instructions | Identify the physical copy, where it comes from, and which deck receives it. Keep the sleeve assignment and the confirmed transfer. |
| QR codes on deck and intact-product labels | Print the ordinary label with enough information to identify the box. |
| Capacity forecasts after pending deliveries | Show current occupancy and capacity warnings, sleeve shortages, and whether the deck fits its box. Incoming card quantities still count in Shopping. |

**Completion check.** Give two decks one loose copy they both need. Preview both together and show the one-copy shortage. Choose the deck to pack, select its kit and tick a pull. Close and reopen the checklist under the same account. The selected deck, list, choices and ticks return. Confirm the build and check that the other deck still needs a copy. Take the first deck apart and confirm the copy is free again. Repeat in a separate collection. Its copies cannot fill the first collection’s shortage, and a public reader cannot change either box.

### 3. Put deck evaluation on the deck

Replace Overview, Cards, Check deck, Practice and Simulate with two tabs. **Cards** holds the list, editing and import, deck notes, availability, and the link to the physical build. **Analysis** covers format rules, curve, land drops, colour sources, opening consistency, draw, ramp and interaction. Commander adds colour identity, legality, bracket disclosures and combos already in the list. A player investigating a weakness can open the relevant cards and look for an owned replacement. [Deck editor and checks](feature-inventory.md#deck-library-deck-pages-and-editor)

Today a deck can have a **Planned list** (the cards you want) and an optional **Alternative list** (a second saved version of the same deck, usually with substitutes for cards you’re missing). The physical box can differ from both. An older built deck may use its Alternative list as the only record of what is packed.

Use the current saved list and a recoverable proposed edit for tuning. Support comparing them, keeping a separate idea when wanted, and reading older revisions. Keep existing box records and make retired Alternative lists and their substitution notes recoverable. For home decks whose only packing record was an Alternative list, use the full household collection audit after the simplification to confirm what is in each box. Until then, availability for cards in those boxes is provisional. Show current availability from the pool automatically. Preserve handwritten table notes and dated price snapshots when retiring the manual table-refresh action.

Keep **Test this deck** and **Test this change** in Analysis. Use Forge’s standard outside opponents for the repeatable duel benchmark and for paired tests of eligible same-size edits, so even a collector’s first deck has opponents. Show the list tested, opponents, game count and uncertainty alongside the result. Label Commander duel evidence as 1v1. Keep the four-player Forge option and qualify the fixed published-precon lineup before using it as a reference. Keep **XMage** as the optional independent 1v1 cross-check against a compatible saved opponent on the same frozen lists, with separate engine results and explicit unsupported or unfinished games. The installed XMage bridge still has a qualification task. [Simulation inventory](feature-inventory.md#simulations-and-deck-experiments) · [XMage workflow and qualification](cross-simulator.md)

Retire the standalone Simulate destination, household field rankings and exclusions, custom opponent groups, and the practice drills for mulligans, category timing and one-basic-land experiments. Fold the useful mana and opening-hand results into Analysis. Retain the run permissions, worker limits, progress, stop and recovery controls needed by the supported tests.

**Completion check.** Paste a Commander list into an empty collection and inspect the same deck-quality findings an owner would get. On a deck with recorded box contents, try a swap and compare the lists. The cards in the box stay reserved until someone confirms the physical change. A reader can tell a Forge duel, a four-player result and an XMage cross-check apart.

### 4. Shorten the buying and ordering workflow

Start from one deck’s missing cards, or choose several decks to build at once and allocate each available copy once. Show what is already on the way, a cheapest-printing estimate, and a way to check uncertain copies at home. Review quantities, copy the list or queue the selected cards. Record what was actually ordered, receive all or part, correct discrepancies, and add the delivered printings to the collection. The account’s wishlist and checklist stay private to that account. [Buying and deliveries](feature-inventory.md#buying-wishlists-orders-and-deliveries)

Cut the summed report of independently calculated shortages, comparisons between two buying plans, alternative shop baskets, postage optimization, price histories, buy-under targets and reprint monitoring. Keep a usable purchase list and order history. A straightforward shop reference can accompany a card.

**Completion check.** Run the same two-deck shortage in a personal space and at home. With one loose copy and two planned decks that each need one, either deck can use it and building both calls for one more. Queueing the missing copy adds no supply. Ordering it at home covers the purchase need there, but packing still waits for delivery. In a separate partial-receipt case, include an unrelated old deck with no availability table. Receive one of two ordered copies. One enters inventory, one stays incoming, and the old deck needs no edit. Home’s incoming copies cannot cover a personal-space shortage.

### Further candidates

After the four changes above, review dedicated precon trial decks, automatic deck generators, specialist swap assistants, trade and loan administration, advanced collection-intake scanners and visit analytics. Each is a candidate for a separate cut. Keep ordinary precon import, owned-card search and reviewed intake. Any scanner change needs to preserve the inputs used for box and storage audits. Outstanding loans must still be returnable and excluded from free copies.

### Delivery

Work through the numbered sections in order. For each one, update navigation, direct links, help, affected story decisions and fixture coverage in the same change. Exercise both home and personal-space paths with fixture data. Preserve permissions, scoped exports, relevant Undo actions and collection totals as workflows change. Backups, restore checks and server diagnostics continue as operator tools. Update the open-work index as each slice lands. [Work index](../../TODO.md#now) · [Access rules](privacy-by-default.md)
