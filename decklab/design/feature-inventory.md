# Deck Lab feature inventory

**1 December 2026 · Source revision `e1a4339`**

For the proposed cuts and implementation order, see the [product simplification plan](product-simplification.md).

The household starts with **Decks**, **Collection** and **Shopping**. Open one saved deck and there are five tabs to choose from, covering its overview, cards, deck checks, practice and simulation. Many more features live a level deeper. For example, lending a card starts in **Collection → Manage collection**, while recording part of a parcel starts in **Shopping → Orders & deliveries**. [Navigation](../web/core.js) · [Deck tabs](../web/deck.js)

## Find a feature

**292 catalogue entries across eight areas.** Each entry groups related actions. The totals include player features, administration and operator tools. For a shorter read focused on confusion, start with the [five overlapping workflows](#choices-that-can-look-like-the-same-feature) and the [menu map](#where-the-web-features-live).

| Feature area | Entries | Jump to a task |
|---|---:|---|
| [Decks and the editor](#deck-library-deck-pages-and-editor) | 44 | [Browse saved decks](#deck-library-and-saved-decks) · [Create and edit](#creating-and-editing-decks) · [Check, compare and export](#checking-comparing-and-exporting-lists) |
| [Collection](#collection-scanning-and-tokens) | 33 | [Find and manage copies](#collection) · [Add, import and scan](#adding-cards-importing-and-scanning) · [Tokens, reminders and dice](#tokens-reminders-dice-and-counters) |
| [Buying and deliveries](#buying-wishlists-orders-and-deliveries) | 36 | [Wishlist and shortages](#deciding-what-to-buy) · [Check copies at home](#check-copies-at-home) · [Shop prices and baskets](#shop-research-and-baskets) · [Orders and receipts](#orders-products-and-deliveries) |
| [Physical storage and packing](#storage-sleeves-and-packing) | 31 | [Sleeves and boxes](#sleeves--boxes) · [Storage setup and audits](#storage-setup-filing-and-counts) · [Pack or check a deck box](#build-decks-and-check-the-physical-box) |
| [Commander, practice and real games](#commander-practice-and-games-at-the-table) | 40 | [Practice hands and mana](#practice-and-learn-a-deck) · [Counters and game records](#play-and-record-real-games) · [Prepare for Commander night](#build-for-a-commander-night) |
| [Simulations](#simulations-and-deck-experiments) | 34 | [Opponents and rankings](#outside-opponents-saved-decks-and-rankings) · [Test changes, precons and pods](#changes-precons-and-other-simulators) · [Run controls and commands](#run-controls-and-operator-tools) |
| [Shared features, accounts and administration](#navigation-card-reference-accounts-and-administration) | 37 | [Profiles and navigation](#getting-around-profiles-and-help) · [Search and card viewer](#find-and-inspect-a-card-from-anywhere) · [Sharing and undo](#sharing-personal-spaces-and-changes) · [Administration](#administration-in-the-browser) |
| [Self-hosting and operator tools](#self-hosting-and-operator-tools) | 37 | [Run the server](#running-and-maintaining-a-deck-lab-server) · [Backups and maintenance](#database-care-and-account-maintenance) · [Collection commands](#working-with-the-collection-from-the-command-line) · [Restricted and development tools](#restricted-and-development-only-facilities) |

### Choices that can look like the same feature

| When you ask… | The choices Deck Lab gives you |
|---|---|
| **Can I play this deck tonight?** | The **Planned** list describes the build you want. An **Alternative list** substitutes other cards and can still depend on a delivery. For Commander, **Build from cards free tonight** starts a new draft around an available commander. **Draft from free copies** proposes substitutions for shortages in an existing deck. **Packed in this box** records the cards actually assigned to the box. A box check compares that record with the cards in hand. [Deck and physical-play guide](../README.md#collection-and-physical-play) |
| **Do I need to buy this card?** | A private **checklist** records what you checked by hand. **Missing cards** calculates gaps from recorded inventory. **Combined shortages** accounts for copies several decks need simultaneously. A **Wishlist** saves a personal interest. The household purchase queue records a buying decision, and an **order** records cards already ordered. [Shopping guide](../README.md#shopping-and-deliveries) |
| **Where do these copies go?** | A **storage location** says where to find loose copies. **Where these go** offers advice after an addition. **Pack decks together** works out pulls and transfers for selected builds. Confirming a change to **Packed in this box** changes what other decks can use. [Storage and physical play](../README.md#collection-and-physical-play) |
| **How does this deck play?** | **Check deck** describes the list. **Practice** lets you deal a hand or estimate mana and casting consistency. **Simulate** plays computer opponents. **At the table** keeps a live counter and records games people actually played. The resulting numbers answer different questions. [Deck tabs](../web/deck.js) · [At the table](../web/play.js) |
| **How do I get this precon into Deck Lab?** | You can look up its published list, compare it with cards in your collection, or try a stock list against simulated opponents. Adding an **owned** precon reviews actual cards and creates a deck. Receiving an ordered product also records its delivery and whether the product stays intact. [Precon entry](../web/precon-add.js) · [Precon trials](../web/precon-trial.js) · [Receiving](../web/receipts.js) |

### Where the web features live

| Entry point | Destinations and addresses |
|---|---|
| Main navigation | **Decks** `#/library` (default), **Collection** `#/collection`, **Shopping** `#/shopping` (home only). |
| More → Play and prepare | **At the table** `#/play`, **Simulate** `#/matchups`, **Pack decks together** `#/assembly` (home only). |
| More → Manage cards and kit | **Tokens** `#/tokens`, **Sleeves & boxes** `#/accessories`, **Wishlist** `#/wishlist`. |
| More → Help and settings | **Changes & undo** `#/activity`, **Help** `#/help`. |
| Account menu, also in More on smaller screens | **Who sees what** `#/visibility` for people with sharing controls, **Administration** `#/settings` for admins. |
| From Decks or an individual deck | **Deck** `#/deck`, **New deck** `#/new`, **Edit deck** `#/edit`, **History** `#/history`, **Compare decks** `#/compare`, **Test of a change** `#/variant`. |
| From Shopping or Simulate | **Receive delivery** `#/receipt`, **Matchup** `#/matchup`, **Simulate a four-player pod** `#/forge-pods`. |
| Direct card links and older bookmarks | `#/card` opens the card viewer directly. `#/testing` redirects to Simulate. Specific decks, cards, receipts and results use query parameters to identify the subject. |

The route table contains **22 named destinations**. The router handles the card viewer separately. Permissions determine which destinations appear and which details they show. Tabs, menus, sheets, and command-line tools account for much of the feature list below. [Route table](../web/core.js) · [Router](../web/app.js) · [Navigation menus](../web/shell.js)

## Deck library, deck pages and editor

### Deck library and saved decks

| Feature | What you can do and where |
|---|---|
| Browse the deck shelf | **Decks** shows cover art, colours, format, player, build status, main and sideboard counts, bracket where applicable, and permitted readiness and token information. Switch between your decks and all visible decks, including public decks from other spaces. A wide screen has a selectable list with a preview of key cards, curve, guide and results. |
| Find and sort decks | Search titles and filter by format, build status, colour identity, archetype and Planned-list availability. At home, filter recorded box checks by missing check or cutoff date. Sort by readiness, recent change, least recent 1v1 play, strength against popular decks or name. The address keeps the filters and wide-screen selection. |
| Choose a library picture | Pick a card from the deck, search for a particular printing’s art, switch back to the automatic cover, or undo a change. Available from the library or the deck’s **More** menu to someone who can edit the deck. |
| Browse product decks and pairings | Expand Products to open the visible read-only lists inside a sealed product. Pick two Beginner Box halves to see their combined 40-card list. Use a product list or pairing as the starting point for a personal editable deck. |
| Read a deck overview | See the deck’s key cards, recent change, mana and rules summary, curve, last recorded play and saved simulation evidence. Jump to Cards, Check deck, Practice or Simulate. Previous/next controls move between decks. |
| Read the play guide | **Overview → How to play** shows the deck author’s game plan, mulligan advice, matchups or other topics they wrote. Open mentioned cards in place. A changed-list notice and, in the deck’s own space, a list of mentioned cards that left the deck help the author update the guide. |
| View the Planned or Alternative list | Switch between the intended build and its saved substitute version, keeping the current tab. Each list has its own cards and availability. An Alternative list may use expected deliveries. The recorded physical box can differ from either list. |
| Read the decklist | **Cards** shows rows or pictures, quantities, printings and sections for the main deck, commander, companion and sideboard as applicable. Group main-deck cards by type or your categories. Open a card from the list, or go straight to a shortage from a library tile. |
| See what the records cover | With access to the space’s inventory, filter **Cards** to Missing, On the way, Held elsewhere or Lent out. See quantities and available source details, including orders or products, other holds and the listed versus owned printing. The main availability count excludes ordinary basics. |
| Update saved availability | Check a deck’s saved owned-vs-needed table against today’s collection. Refresh one deck, or use **Availability needs updating** in the library to review changed or blocked tables and update the ones you may edit together. |
| Build or review the physical box | Open the packing or box review directly from a home deck. **Pack decks together** on the library opens the multi-deck workflow. The physical features are detailed under packing and storage. |
| Save usual opponents | Link decks in the same space that usually play against each other. See links chosen from either side. The selected decks are offered first when packing together or choosing a compatible simulation opponent. |
| Rename a deck | Preview and confirm the new title and address. Old links resolve to the new address, with history and matchup references retained. An editor can recover a draft kept under the old address. |
| Retire and restore a deck | For an editable deck that is no longer built, review and confirm retirement with a reason. It leaves the library. Its history, saved lists and matchup results remain accessible, and an authorised editor can restore the deck from History. |

[Library](../web/library.js) · [Box-check filters](../web/library-boxchecks.js) · [Deck page and actions](../web/deck.js) · [Availability and list switch](../web/deck-availability.js) · [Buying estimates](../web/deck-prices.js) · [Library stories](stories.md#e1-find-plan-and-choose-decks)

### Creating and editing decks

| Feature | What you can do and where |
|---|---|
| Start a deck | Create a casual or Commander idea, name it, and set the home player where applicable. Start empty, import a list, start from recorded cards, copy another deck’s Planned list, or use a published precon. The starting choices also lead to a precon trial and recording an owned precon. |
| Find a deck to build from the pool | **Build from my cards** opens the card finder, Commander candidates for that format, or a ranking of published precons. The precon ranking separates physically free cards, expected deliveries and remaining shortages, with format/kind filters and estimates. A chosen precon can become a new idea. |
| Edit on a phone, tablet or computer | Phone **Quick edit** has quantity steppers, per-card menus, an Add cards sheet, deck details, notes, check and save. The full editor adds a picture-stack view and an Add/Stats/Checks panel. |
| Find cards for the draft | Search names, rules text or types, including supported Scryfall-style terms. Narrow by colour, type, mana value or free copies. Use **My collection**, consult ownership and prices in the configured estimate currency, and add one, four or a typed quantity. The editor also offers cards from your private wishlist, retaining a wished-for printing. |
| Edit lines and sections | Add or remove copies, change a printing and finish, move a line between eligible sections, and undo changes. Select alternate printings using owned-copy counts where visible. The editor tracks main deck, sideboard, commander and companion independently. |
| Paste or import a public deck link | Review an Arena/MTGO-style pasted list or a public Moxfield/Archidekt URL. Select individual lines, inspect sections, printings, categories and available-copy counts, and choose Add or Replace. Unknown names get suggestions. Apply the selection as one undoable draft edit. |
| Reuse selected cards from another deck | In an existing editor, choose a saved deck from the same space, tick the lines to import, inspect availability against the destination draft and apply together. Commander duplicates and off-identity cards start unticked where appropriate. |
| Set deck details | Change Idea, Building or Built status, archetype, home player, built-list version, sleeves, box and Commander target bracket as applicable. When changing a home deck’s player, review the permitted kit choices together. |
| Start or tune an Alternative list | Copy the Planned list to start. For individual missing cards, review substitute candidates with their mana, role fit, free or incoming quantities and trade-offs. Choose quantities for the alternative draft and keep written substitution notes. |
| Draft a Commander alternative from physical copies | In a saved Commander deck’s Alternative editor, choose **Draft from free copies**, protect essential cards and review substitutions for multiple shortages together. The preview allocates free physical copies once, explains role/curve/mana changes and lists unresolved shortages. Apply the chosen draft in one Undo step. |
| Keep cards to consider | Add candidates to **Considering** by name and quantity, adjust copies, or remove them. After review, move a candidate into the Planned main deck or sideboard with any existing printing, finish and category. It starts counting towards the deck when moved. |
| Categorise and reuse labels | Assign a custom category to a line, group and count cards by category, or use the categories in draw-odds calculations. **Suggest categories** proposes roles for unlabelled lines for explicit selection. The picker can reuse labels from the viewer’s own space. |
| Suggest a small casual swap | For a saved 60-card main deck, choose an aim such as earlier plays, more draw or more answers. Protect cards, then review up to three one-for-one ideas using free physical copies from Considering, with a two-copy option when available. Open the idea as an editor draft or test it. |
| Find a replacement for a problem card | When saved simulation evidence flags a spell as stuck or never cast, review free cards of similar type, colour and mana value and open the swap for testing. A Commander draft over 100 also links to its separate cut review. |
| Maintain the deck write-up | The Notes tab edits the guide and substitute notes. Mark the write-up current after checking it against the latest list. |
| Check a draft and save it | Inspect rule warnings, unknown cards, mana/curve, availability, shortages, prices and blocking errors before saving. A half-built deck can be saved with rule warnings. Save in place or save and view the deck. |
| Try a change to a visible deck | On tablet or desktop, an eligible deck you can read but cannot edit offers a temporary editor with checks and testing. Inventory checks follow the collection’s visibility. |
| Recover an unsaved edit | Undo, resume or discard the local draft, including new decks and Considering edits. If someone else saves first, review the conflict and explicitly reapply changes to the latest deck. |
| Keep a draft across devices | A profile can explicitly **Save draft for later**, see the source device, time and base revision, resume or discard it on another device and resolve competing drafts. This includes Quick edit and unsaved new decks. Real household cross-device acceptance is still open. |
| Read and recover earlier versions | **History** shows saved revisions with actor, time, message, card additions/removals/moves, printing and header changes. Inspect an older list, compare it with today’s, or reopen its Planned or Alternative list as an editor draft for a new revision. |

[Editor entry points](../web/editor-deckpage.js) · [Starting and importing](../web/editor-import.js) · [Card editing](../web/editor-lines.js) · [Small swaps](../web/deck-small-swaps.js) · [Checking and saving](../web/editor-save.js) · [Revision history](../web/history.js) · [Editing stories](stories.md#e2-build-and-edit-a-deck)

### Checking, comparing and exporting lists

| Feature | What you can do and where |
|---|---|
| Check local deck rules | **Check deck** shows minimum size and allowed copies for casual 60-card play, including exceptions printed on cards. Commander has its own legality, identity and bracket checks. The check describes the list currently selected. |
| Inspect the curve | See the distribution of spells by mana value as a chart or table, average mana value and the cards in a cost band. |
| Check land count | Compare the deck’s land and mana-source counts with the recommended count, including the effect of inexpensive card draw and mana sources. Inspect the formula, inputs, worked result, rule of thumb and dated sources. |
| Check colour requirements | See the hardest spell requirement in each colour, how many sources produce it, what turn needs it and the contributing cards. Sideboard spells are checked against the main deck’s sources. Where available, review a free dual land and the basic it could replace as a draft swap. |
| Inspect composition and roles | Explore card types, functional roles, category totals, creature types and keywords with their cards. With inventory access, find role candidates in the deck’s colours, separating free now from on the way. Commander has additional reference ranges and role targets. |
| Compare two decklists | From Decks or a deck’s **More**, pick two visible decks or two lists of the same deck. Compare the curves on one scale, lands, colour sources, roles and types. Inspect per-section card, quantity and printing differences. Swap sides or choose new lists. |
| Compare against a baseline | Use a History revision or a published MTGJSON precon as a side. Read the changes in cards, mana, role counts and bracket using current card data. |
| Compare shared copies and results | For current lists, see nonbasic cards both want and how many copies their shared pool covers, when permitted. Read recorded 1v1 wins/draws and saved Forge head-to-head results with their respective list versions. |
| Export a decklist | **More → Export & print** copies or downloads the displayed list with sections and printing/finish details. **Copy with categories** includes the builder’s category labels for re-import. |
| Print missing-card proxies | Print one card-sized image per missing copy of the **Planned list**, even when viewing the Alternative list. Requires access to the deck’s inventory. Box labels and QR codes are a separate physical-box action. |

[Deck checks and statistics](../web/stats.js) · [Two-list comparison](../web/compare.js) · [History and precon baselines](../web/compare-baselines.js) · [Export options](../web/deck-print.js) · [Play sheet contents](../web/deck-tools.js)

## Collection, scanning and tokens

### Collection

Collection opens on **Find cards** in the viewer’s space. The space picker includes other inventories the viewer can read. **Card list** shows individual printings. **Storage map** leads to the physical filing and audit tools described below.

| Feature | What you can do and where |
|---|---|
| Search the recorded pool | In **Find cards**, search names and rules text, filter by colour identity, type, role and mana value, or combine terms such as `o:"draw a card"`, `-t:land` and `mv<=2`. Reopening the filtered address restores the search. |
| Find an available copy | Filter for **Free now**, **On the way**, **Held**, **Lent out** or **Spare**. Open a card to see its counts, permitted holder links and recorded copies. Only home has incoming orders. |
| Find cards available for trade | **Spare** deducts held, lent and wanted copies, including the needs of eligible idea/building decks. Inspect the calculation and copy a price-free list for your space. Uncertain printing assignments are marked for physical checking. |
| Browse exact printings | **Card list** shows set and collector number, finish, quantity, condition, language, notes, reference price and availability per row. Search by name or printing, sort by individual fields or filing order, and open a picture or printing preview. |
| Find loose copies or incomplete records | Filter the list to copies in storage, a named location, rows with no location, or rows missing condition or language. See counts in decks, on loan and loose, plus recorded box printings and estimates from a list. |
| Enter or correct one printing | **Add cards → Enter one** or **Edit copies** opens name suggestions and an illustrated printing picker. Select finish, copies, condition, language and notes. Adding an existing printing and finish increases its quantity. Ordinary basic lands are generally left out. |
| Reduce or remove copies | Record why cards left. Review shortages if a built deck or intact product holds those copies. If someone changed the row, compare the current values, reapply your edits or choose which conflicting fields to keep. |
| Edit details or locations in bulk | Under **Card list → Edit rows**, review selected rows or every filtered row. Set condition, language or both, filling blanks or explicitly replacing recorded values. A separate action assigns or clears the filing location, with an old/new preview. |
| Lend cards and record returns | **Manage collection → Loans** records the exact loose printing, quantity, borrower, date and optional note. See active loans, include returned loans, and record a whole loan’s return. Borrower details stay with the space. |
| Record a two-sided trade | **Manage collection → Record a trade** combines outgoing and incoming printings, quantities, optional trading partner and message. Preview resulting holdings, affected decks and stale availability tables before saving one event. |
| Export cards or a member’s space | Download the visible collection as CSV. A member with a personal space can also download a ZIP of their cards, tokens, dice, storage locations, raw collection imports and saved deck lists with notes. |
| File new arrivals and refresh deck counts | **Where these go** identifies new copies intended for a deck or loose storage when that can be determined. A stale-table notice links to the Decks list of affected decks, where permitted tables can be refreshed together. |
| Explore decks using recorded cards | The read-only **Explore collection** menu links to **Find commanders** and **Find precons**. The deck-creation tools also expose these searches. Review commander role coverage or a published list’s coverage, missing cards and estimated cost, then start an idea where permitted. |

Sources include the [Collection page and menus](../web/collection.js), [Card list](../web/collection-rows.js), [bulk edits](../web/collection-bulk.js), [loans](../web/collection-loans.js), [trades](../web/collection-trade.js) and [collection stories](stories.md#e7-keep-the-collection-accurate).

### Adding cards, importing and scanning

| Feature | What you can do and where |
|---|---|
| Start with a small pile | **Collection → Add cards** offers **Enter one**, **Scan**, **Import a list** or **Add a precon**. A player can enter just the cards in front of them and return for the rest later. |
| Import a collection file | Preview Deck Lab CSV, ManaBox, Moxfield, Deckbox, Archidekt, Dragon Shield, supported Delver Lens presets, TCGplayer CSV or plain text with quantity, name, set and collector number. The sheet includes export guidance and a blank CSV template. |
| Review and reconcile import problems | Check cards and quantities, omitted plain basics, ambiguous or invalid rows and possible exact repeat uploads. Fix the source, skip problem rows, or exclude whole source-set groups when offered. Retained copies are added in one change with the original upload preserved. |
| Retain differences among copies | When imports or receipts merge different conditions or languages under the same printing and finish, the row notes retain the breakdown. Supported source flags for signed, altered and misprinted copies can carry through. |
| Register a preconstructed deck you own | Search published paper precons, preview contents and exclusions, choose a deck title and save its cards and built deck together. Where offered, choose fixed bonus cards and confirm physical token quantities and faces. Random extras require individual identification. |
| Register a Secret Lair drop | **Add a precon** also finds supported drops. Preview a cards-only addition, including eligible fixed bonus and optional token cards. |
| Scan a single card or enter its name | In **Add cards → Scan**, take a photo, upload a card image or type its name. Server-side text recognition proposes exact printings. Ambiguous matches need a choice. Name entry also works when the server has no photo reader. |
| Scan a stack with a live camera | A fixed phone or webcam captures a settled card once. Clear the guide before presenting another identical copy. Live camera access requires a supported secure browser context. |
| Scan a binder page or scanner batch | Align a grid over an upright image, choose occupied slots and review the cropped cards individually. Open up to 100 already-cropped scanner images together. |
| Review uncertain scans and metadata | Park uncertain matches for later review, resolve or skip them, select another printing, and correct copies, finish, condition and language. Set defaults for subsequent cards. The scanned language takes precedence when readable. |
| Save a scan or take it to another session | Review the pending list as an import, go back to fix it, or download its identified rows as CSV and re-import later. A successful scan import reports elapsed time and saved copies per hour. Closing can discard unsaved rows. |
| Reuse scanning for counts | The deck and storage audit tools reuse camera, image and typed-name input. They report missing and extra cards and skipped photos. A deck scan gives a temporary comparison. A complete eligible storage scan can save a dated audit. |

Sources include the [add and scan chooser](../web/collection-scan.js), [file formats](../lib/api/collection_import.py), [set-group review](../web/collection-import-groups.js), [precon intake](../web/precon-add.js), [capture modes and audits](../README.md#scan-a-stack-or-binder-page) and [open physical scan checks](../../TODO.md#deck-lab-collection-orders-and-buying). The ordinary scan screen supports file-based hand-off. Server-backed resumable capture has no ordinary entry screen. [Batch receipt runtime](collection-batch-receipt-runtime.md)

### Tokens, reminders, dice and counters

| Feature | What you can do and where |
|---|---|
| Find a physical token card | **Tokens** shows front and back, quantity, printing, example art where needed and decks that use it. Search either face and filter **In decks**, **To check** or **Not used**. A double-sided physical card counts once. |
| Maintain token and reminder cards | Add, edit or remove a physical row with front and optional back, details for each face, printing and collector numbers, finish, quantity and notes. The editor suggests face names, extracts traits from a description, distinguishes an unrecorded back from a verified single side, and asks about duplicates and conflicting edits. |
| Scan token cards | **Tokens → More → Scan token cards** reads a photo, proposes token, emblem or reminder faces, and allows typed corrections. Check the front and explicitly record the back if known, review the pending rows and add them together. |
| Find missing tokens and deliveries | See which tokens built/building decks and intact products make that have no fitting owned card. At home, inspect token orders on the way and open the corresponding order or receipt. |
| Check what a deck makes | **Deck → Cards → Tokens** shows the source cards, matching owned faces, possible stand-ins and why they differ, copies packed elsewhere, incoming copies and sleeve orientation. Expand sideboard-only and opponent tokens separately. Scryfall’s links determine which needs can be identified. |
| Estimate how many to bring | Where the displayed list has suitable saved Forge games, see typical and maximum simultaneous token counts and any gap against the cards owned. These are estimates from the simulated games. |
| Record and redistribute packed tokens | See a built deck’s packed token cards or the single shared record for an intact product. Under **Tokens → Advanced → Review token allocation**, preview how the available cards and spares can cover built decks and intact products, then apply the permitted plan. |
| Keep dice and counters | **Tokens → Advanced** adds, edits and removes dice and counter records with kind, design/colour, quantity and notes. A deck’s Cards tab reports coverage for the counter kinds its cards use, including generic dice or counters. |

Sources include the [Tokens page](../web/tokens.js), [token editing](../web/tokens-edit.js), [token scanning](../web/tokens-scan.js), [deck token needs](../web/deck-tokens.js), [allocation review](../web/token-plan.js) and [dice inventory](../web/dice.js).

## Buying, wishlists, orders and deliveries

### Deciding what to buy

| Feature | What you can do and where |
|---|---|
| Private wishlist | In **Wishlist**, search for a card, inspect its art, add it, choose a favourite printing, keep notes and a source or deck link, remove it and undo removal. Each signed-in person has their own list, including in a shared space. |
| Wishlist in deck building | See which of your decks are short of a wished-for card and whether copies are available. The editor's **My wishlist** shows suitable cards for the deck, including Commander restrictions, and carries the wished-for printing into the list. |
| Manual and calculated shop lists | **Find and buy cards** on Decks or a saved deck offers a private per-copy checklist for a partial collection. The recorded-collection option on a deck can copy that list's missing cards. A personal-space member can also choose **Use recorded collection → Copy combined shortages** across their own saved Planned lists, allocating each available copy once and excluding trials and lent-out copies. |
| Cost to finish a deck | In **Buying estimates**, see shortages, deliveries, loans and cards held elsewhere. Sort by missing quantity, name or estimated cost. Compare the cheapest nonfoil paper printings with those specified in the list. Estimates identify unpriced cards, the price date and exchange rate. Home record readers can also see saved retailer checks. |
| Shared purchase queue | Under **Shopping → What to buy**, home profiles see intended quantities, purposes/decks, notes, printing choices and dated shop references. Home admins can add a card, choose any or an exact printing and finish, change copies or notes, move it between Ready to buy, Waiting for stock, Waiting for reprint, Deferred and Long-term, or remove it with a reason. Long-term plans group by deck. |
| Shortages across home decks | **Decks still missing cards** links to individual decks' missing cards. **Missing cards across decks** groups the same card across those lists, shows who wants it and matching queue rows, and sums the shortages from checking each list separately. Eligible queue rows flag when the decks now need fewer or no copies. |
| Combined shortages | Select 2–12 home decks to finish at once. See what each wants, what is held, what the common pool covers and the remaining copies when each copy is allocated once. Follow **Pack these decks** to physical packing. |
| Compare two buying plans | Compare two groups of home decks, optionally copying the first selection to the second. See the cards on hand, deliveries each choice depends on, remaining demand, shop listings, postage and estimated delivered cost or unknowns. A chosen group can go to queue review. |
| Queue missing cards in bulk | A home admin can review one deck's Planned shortages or the combined selection, see quantities already queued, select cards and save the remainder as Ready to buy or Long-term in one change. |
| Buy a tested change | On an eligible saved home variant, see added cards still needed, queued copies, dated references and estimates. A home admin can review and queue one missing addition, choosing any nonfoil or a particular printing and finish. Availability depends on the saved test still matching the deck. |

[Wishlist](../web/wishlist.js) · [Deck editor wishlist](../web/editor-wishlist.js) · [Considering](../web/deck-considering.js) · [Find and buy cards](../web/upgrade-checklist.js) · [Personal shortages](../web/member-tools.js) · [Deck estimates](../web/deck-prices.js) · [Shopping](../web/shopping.js) · [Combined shortages](../web/shopping-combined.js) · [Compare groups](../web/shopping-compare.js) · [Queue review](../web/deck-queue-missing.js) · [Buying stories](stories.md#e5-decide-what-to-buy)

### Check copies at home

| Feature | What you can do and where |
|---|---|
| Private checklist without a complete collection | In the Library, open **Find and buy cards → Check copies at home**. Enter an optional deck name and one card name per physical copy, up to 200 copies. Save and resume the checklist on another device as the same profile. |
| Checklist for a saved deck | In an ordinary casual or Commander deck in your space, keep a separate private checklist shared across its list versions. Add names by hand, pick a card and quantity from the displayed list, or start from a proposed stand-in. Works with an empty recorded collection. |
| Decide what to look for or buy | Mark each copy **Check at home**, **Set aside** or **Buy**. See the totals, remove copies and copy a shop list grouped by card name from the Buy rows. Mark a purchased copy Set aside when you have it. These decisions are separate from collection counts, deck reservations and the shared queue. |

The deck-linked checklist is implemented. A household trial during a physical deck change is open. Registering already-sleeved cards while leaving loose stock unchecked and transferring a copy between two partially recorded decks are follow-on proposals. [Checklist implementation](../web/upgrade-checklist.js) · [Story E5-S44](stories.md#e5-s44)

### Shop research and baskets

| Feature | What you can do and where |
|---|---|
| Buying research behind a decision | Orders and queue entries can cite a dated buylist, report or deck source. A self-hoster can keep research in a separate private records checkout. Shopping identifies missing research files alongside the affected records so people can still use the queue and deliveries. |
| By shop | Mark all queue rows last checked at a particular shop, including long-term purchases, or show which lack a shop check. Copy the shop's list for use elsewhere. |
| Dated prices and stock | The household can enable nightly MTGMate checks for queued cards and confirmed shortages in saved home decks. See the selected listing, AUD price, printing, condition, language, stock, retailer link and fetch time. Distinguish unmatched printings and partial, old or missing checks. Token and reminder cards require a manual shop check. Games Portal only has saved history. |
| Stock and price signals | See **Back in stock** or **Newly in stock** on eligible queue rows. **Price history** shows the chosen printing/finish across dated readings for up to 90 days while queued, including the lowest in-stock days. These signals appear in Shopping. |
| Recorded references and buy-under targets | A home admin can choose **Use this as the reference** or review readings for selected ready rows. Preview old and new price, shop, stock and check date. Set or clear an optional per-copy AUD target and see when an in-stock reading meets it. |
| Reprint and bonus-card checks | On eligible shortage/queue rows, inspect upcoming paper printings, source dates and coverage. **Check prices again** preserves the desired finish, links sources and copies the name for manual checking after a reprint. Queue and order reviews warn about exact printings expected as a pending product's bonus. |
| Per-shop baskets | See which ready copies each shop can supply, actual listing tiers and quantities, uncovered copies, known item subtotals and postage. See waiting and long-term add-ons that could reach free postage, and copy a shop's list. |
| Recommended basket and alternatives | Compare the recommended plan with buying each copy where cheapest and other shop combinations. The planner allocates each available copy once across requests, can split a card across listings or shops, and shows unmet quantities, unpriced copies and unknown postage. |
| Token add-ons | A basket can list and copy the token and reminder names that home built decks and intact products need, with how many decks want them. These are suggestions for manual lookup and stay outside the order until explicitly added. |
| Record a purchased basket | **Record this order…** carries allocated playable-card quantities, printings and queue fulfilment into the ordinary order form. Review what was actually purchased before saving. |

[Research sources](../lib/purchases.py) · [By shop](../web/shopping-buying.js) · [Snapshots](../web/shopping-snapshot.js) · [History](../web/shopping-history.js) · [Price references](../web/shopping-references.js) · [Reprints](../web/shopping-reprints.js) · [Baskets](../web/shopping-baskets.js) · [Plans](../web/shopping-plan.js) · [Basket to order](../web/shopping-basket-order.js) · [Settings](../web/settings-pricing.js) · [Shop commands and current retailer coverage](../README.md#shopping-and-deliveries)

### Orders, products and deliveries

Home profiles can read the shared orders and receipt board. A home admin records and corrects orders, checks in deliveries and resolves follow-ups. Personal spaces have their own collection and wishlist.

| Feature | What you can do and where |
|---|---|
| Incoming deliveries | **Shopping → Orders & deliveries** lists pending and partly received orders, seller, components, quantities, picture strips, all contents and arrival checks. See incoming supply on relevant decks and forecast the effect of pending deliveries on storage. |
| Record an order | Enter seller, order date and notes for a purchase already placed. Search cards and pick printings, paste lists or enter CSV for cards, tokens with face pairings, or a sealed product. Set arrival checks and select the queue rows/quantities fulfilled. Preview and save incoming copies, queue deductions and deck availability together. |
| Published product contents | Fill a product from a published MTGJSON list, review guaranteed-list extras and expected bonus cards, and add confirmation checks. Random contents and unverified physical tokens stay separate. A manual product list can also include deck sections or several named decks. |
| Order and check corrections | **Edit order…** corrects seller, date, notes and sources. Add or withdraw arrival checks for a pending part, optionally tying one to a specific original card/token row. Correct card printing, finish or other details, token face pairings, and pending product contents, name, format or preorder status. |
| Split, cancel and remove | Split selected physical quantities into a later shipment and choose which part(s) retain each check. Mark or unmark additional copies of already owned printings. Cancel a pending part with optional restoration of its recorded queue demand, or remove a mistaken unreceived order and restore its recorded demand. Review affected quantities and deck tables first. |
| Operator order tools | The CLI can list/show/export component rows, preview and apply order, product, watchlist and receipt changes, check orders/queue for inconsistencies, attach a product to an existing order, and merge unreceived same-seller orders sent as one parcel. |
| Product decks and pairings | Browse read-only decklists generated from qualifying products. Open the nine pairings available for each Beginner Box half as playable 40-card lists. Product status distinguishes ordered, preordered, owned intact, broken up and cancelled. Ordered/preordered decks are home-only. An intact product has one shared kit and packed-token record across its decks. |
| Receipt checklist | **Receive delivery** shows each pending part in Pictures or List, with card art and quantities, decks that use the card and checks for the selected row or whole part. Filter to unchecked, checked or needs attention, inspect individual rows and move through the pictures. |
| Physical corrections | At receipt, correct printing, finish, condition, language or notes, split copies that differ and merge them back. For token cards check front and back, swap the faces or verify a blank back. Enter missing condition/language in bulk and clear checked arrival notes. |
| Whole, mixed and partial arrivals | Choose the parts and exact rows or copies that came, or use **Everything arrived as ordered**, confirm blank token backs or tick a part's checks together. Receive a product whole, keeping it intact or breaking it into storage. Unticked singles and tokens stay on the way. |
| Resume, review and record | Resume the check in the same browser/profile while the inventory revision matches. Set the arrival date, preview blockers, changed records, deck tables and copies still pending, then record. Continue the outstanding delivery after a partial receipt. |
| Where these go | See prospective destinations while checking a delivery. After recording, see which cards and sleeves go to which deck, which decks are ready or still waiting, and where other cards are usually filed. Follow the packing link or update availability tables if needed. The relevant home player gets a dismissible notice about newly arrived deck cards on their next visit. |
| Follow-ups and history | Finish outstanding physical checks after receipt, with a short Undo window. Reopen a past order from history or search by a card or token name to find matching delivery contents. Eligible saved queue and order/queue changes can also be reviewed for Undo in Activity. |

[Orders](../web/shopping-orders.js) · [Corrections](../web/shopping-order-edit.js) · [Shipment splits](../web/shopping-order-split.js) · [Order commands](../db/inv_orders.py) · [Product decks and pairings](../lib/decks/__init__.py) · [Receipt board](../web/receipts.js) · [Receipt shortcuts](../web/receipt-bulk.js) · [Receipt saving](../web/receipt-workflow.js) · [Arrival notices](../web/arrival-notices.js) · [Order and receipt stories](stories.md#e6-record-orders-and-receive-cards)

## Storage, sleeves and packing

### Sleeves & boxes

| Feature | What you can do and where |
|---|---|
| Accessory catalogue | In **Sleeves & boxes** (`#/accessories`), browse by owner and filter All, Sleeves, Deck boxes or Playmats. Open an item for its picture, quantity, notes, shop link and visible holders. |
| Record or change an accessory | Add, edit or remove eligible rows. Record owner, kind, name, brand, colour, quantity, optional link and notes. Add sleeve packs to the count with preset quantities. Record a box's capacity in sleeved cards. Keep a used-up design with quantity zero. If another person edits the list, review conflicting fields and reapply changes. |
| Accessory pictures | Fetch a picture from a product or image link and review the guessed fields, or choose a photo from the device. Preview, crop, restore the whole picture, replace or remove it. The catalogue shows thumbnails and opens the full picture in detail. |
| Personal, shared and published equipment | At home, each person manages their own and shared items. In a separate space, a member manages their own kit. An owner can make their kit publicly readable. Pickers restrict what can be assigned to each deck and conceal private holder details. |
| Choose sleeves and a box | From a building or built deck, its editor or the packing workflow, select existing kit, create an accessory in the picker, clear an assignment, or keep eligible legacy text. A building deck can have kit reserved before it has its cards. An idea acquires kit once building starts. |
| Fit, shortage and missing-kit checks | See sleeves needed, owned, spare or short, box capacity and whether all boxes of a design are in use. The accessories page lists built decks needing sleeves. A small box triggers a warning. A zero-quantity or fully allocated box cannot be assigned again. |
| Share or transfer a design | Inspect **Used by**, confirm reuse of a sleeve design or move sleeves from another editable holder in one change. Multiple holders may use the same design. Plans flag selected decks with the same sleeves. |
| Hand a deck to a new player | In Deck details, review **Played by**, sleeves and box together. Choose permitted replacements or clear fields, undo the draft change or save it. A private-kit refusal keeps the draft and gives hand-off and refresh options. |
| Intact-product kit | Choose shared sleeves and a shared box for the whole owned, intact product, from its deck page or the **Products kept intact** panel. Sleeve need includes all of its decks. After receipt the product page can preview and confirm **Break up** to release the cards and kit, or **Keep intact** to reserve the existing copies again. |

[Accessory catalogue and assignment picker](../web/accessories.js) · [Pictures](../web/accessory-pictures.js) · [Product storage](../web/product-storage.js) · [Kit stories](stories.md#e8-sleeves-boxes-and-storage)

### Storage setup, filing and counts

| Feature | What you can do and where |
|---|---|
| Configure a space's storage | In **Collection → Storage map → Storage setup** or from the Card list, add, rename, remove and reorder containers such as boxes, binders and shelves. Set capacity, sleeved storage, sections in physical order and an optional default container for cards without a location. |
| Filing rules | Choose name, set and collector number, card group/colour/mana value, or no particular order per container. For grouped storage, assign sections to creatures, spells, lands or tokens. Preview changes to counts, over-capacity containers, location assignments and filing suggestions before saving. |
| Record and use a printing's location | Set or clear a location on an exact collection row, reuse suggested or existing locations, filter by location or missing location, and apply locations across rows. The Card list can sort printings in physical filing order. Build decks shows where to pull or return cards. **Where these go** suggests existing locations after an addition or delivery. |
| Capacity and incoming stock | Collection gives approximate loose-card counts by container, unplaced cards and capacity warnings. Home viewers can explore the effect of known incoming loose copies, sources and exclusions. Shopping's **On the way** shows container fill now and after known deliveries. Undecided products and unknown quantities remain visible as uncertainties. |
| Storage map | In Collection, see physical sections in order, scaled by expected loose copies. Open a section or a filing divider, including a small or empty one. See its expected printings and token rows, latest audit date, outstanding differences and whether the expected contents changed. |
| Audit a storage section | An owner can **Count by hand**, **Scan** or **Look up cards** against the expected section. Record missing, surplus, identified extra printings and unidentified copies. Review and save the latest private audit. Unresolved differences keep the section marked **Needs review**. |
| Follow up on a storage difference | From a saved audit, open the exact collection or token row. Check or correct its location or verified total using the ordinary editor, return to the section and recount. Saving an audit by itself does not adjust inventory. |

[Storage setup](../web/storage-setup.js) · [Locations and capacity](../web/storage-locations.js) · [Shopping forecast](../web/shopping-storage.js) · [Map and audit guide](../README.md#audit-a-storage-section)

### Build decks and check the physical box

**Pack decks together** (`#/assembly`) uses the home's shared pool. A deck page can open the same workflow as **Build deck** or **Review build**. Separate-space members can use the [private card checklists](#check-copies-at-home).

| Feature | What you can do and where |
|---|---|
| Choose decks that must exist together | Pick up to 12 eligible decks, including product decks, with a list version for each. Start from **Built and being built**, select individually or clear the plan. Usual opponents are grouped for quick selection. Switch between selected decks' instructions. |
| Choose the physical sideboard | Assemble the full main deck with the entire sideboard, no sideboard or specified quantities of individual sideboard cards. See the cards that remain intended and which are still missing or incoming. |
| Allocate competing copies | See which selected decks need the same cards, how many each gets, copies waiting or missing, and holdings elsewhere. Prioritise free copies of an eligible card for a particular deck or reset priorities to selection order. Review an intact product separately to release its cards. |
| Pull, move, resleeve and return | Follow picture checklists for sleeves and box, cards to pull from storage, transfers from selected donor decks, basic lands, placeholders, cards to put back, and cards to keep in the box. Sort by name or physical storage order. Open large card pictures to read and tick the same instructions. |
| Physical placeholders | For unavailable cards choose a named, free spare or any spare card. See which card it represents and when the intended card becomes available. Finishing installs the placeholders and reserves named physical copies. Deck pages show what is standing in for what. |
| Exact printings in the box | At a pull tile or its large view choose a set, collector number and finish, leave the choice unknown, or split copies between printings. The picker accounts for the other selected decks’ choices. Review or edit the optional record on a built home deck or during a hand count. |
| Shared packing progress | Tick an action as you complete it. Both home players and their devices see progress and the latest update. Tick a deck's card checks together, clear checks or undo the bulk action. The finish bar shows remaining work and leads to the next outstanding check. |
| Token cards, reminders and counters | See available, shared, incoming and missing token cards, which face to use, reminders, opponent-only needs and effects to check by hand. Open the full token-card inventory within the plan, tick optional token tasks and inspect counter/dice coverage across the selected decks. |
| Finish the build | Confirm remaining required card tasks, review box contents, sleeves and deck box, and mark the selected eligible lists built together. This records the physical sections, chosen printings, packed tokens and placeholders and reserves the cards. The intended list can still contain unassembled cards. |
| Take-along list | For a selection of already-built decks on their built lists, tick and print an optional list of decks, boxes, sleeves, packed tokens, counters/dice and your own or shared playmats for the table. |
| Review the box and print its label | **Packed in this box** shows the recorded version and main/sideboard counts, list differences, unassembled cards, placeholders, recorded printings and last check. Print a card-size label for a built deck with its colours, home player and a QR link, or one for an intact product listing all its decks with one QR code. The home Library can filter built decks never checked or checked before a chosen date. |
| Count a deck box by hand | For a recorded home box, tick expected quantities or enter actual counts by section, including zero and physical placeholders. Add identified extras, compare discrepancies, pause and resume in the same tab, and optionally save a check date and printing choices. |
| Act on a box discrepancy | Follow a count into Collection to verify a printing and its total, or open an intended list in the editor and return. **Correct the recorded box** previews the observed physical list, changes to card reservations and token implications before saving a corrected box and check date. |
| Scan a deck for differences | From an eligible deck in your own space, compare the scanned main deck, commanders, companion and sideboard against the recorded box. Count unnamed placeholders manually and set tokens aside. This comparison is temporary. Eligible home boxes also offer the separate saved hand check. |
| Take a built deck apart | Walk through the recorded physical cards, placeholders, packed tokens, sleeves and box to return them. After checking the list, **Mark deck taken apart** changes the deck to building, releases the cards and kit and keeps its intended lists. |

[Packing plan](../web/assembly.js) · [Sideboard scope and box summary](../web/assembly-sections.js) · [Competing copies](../web/assembly-overlap.js) · [Shared checks](../web/assembly-progress.js) · [Physical choices and disassembly](../web/assembly-sheets.js) · [Take-along list](../web/assembly-takealong.js) · [Box labels](../web/deck-label.js) · [Box counts](../web/assembly-boxcheck.js) · [Box corrections](../web/box-repair.js)

The PC also exposes accessory list, show, check, add, edit and remove commands, picture put/remove, product kit inspection/assignment and storage setup show/set with a preview. Deck text commands can set deck kit. These are separate entry points for maintaining the same records. [Accessory and image commands](../db/inv_accessories.py) · [Product kit commands](../db/product_kit.py) · [Storage commands](../db/storage_cli.py)

## Commander, practice and games at the table

### Practice and learn a deck

| Feature | What you can do and where |
|---|---|
| Take a play sheet to the table | From the deck menu, print the shown list, stand-in mappings and play guide, or download a dated HTML copy to read offline. The Commander version includes its pregame bracket and combo details when loaded. |
| Deal a practice hand | In **Practice**, choose an available list, shuffle and deal seven card pictures. See land and spell counts, keep or take London mulligans, pick the cards to bottom in order, draw further cards or start over. Commander offers a free first multiplayer mulligan. A Beginner Box half points to its playable pairings. |
| Get feedback on a mulligan | After choosing, compare the hand with the sourced land-count rule. See why it agrees, disagrees or calls the decision borderline, alongside the deck's own opening-hand advice when available. |
| Calculate draw odds | In **Check deck → Chance to draw**, select card names, all lands or a builder-defined category, choose a turn from 1 to 20 and play or draw. See the exact chance of finding any selected card, or both when selecting two names. The calculation uses the opening seven and normal draws. |
| Run a draw and mana check | Opening **Practice** loads or runs a repeatable opening-turn model against an empty table (100,000 games per setup by default). Switch between going first, going second and the multiplayer Commander setup. Inspect assumptions, sources, cards handled specially and effects the model skips. |
| Inspect opening hands and land drops | For each practice setup, see kept-hand sizes and mulligans, the chance of playing lands on schedule by turn, missed land drops, and how often the deck gets stuck or floods. |
| Inspect colour and mana use | See access to each colour by turn, how often a spell has enough total mana but the wrong colours, mana left unspent, and the timing of the first large spell. **Spells the mana fails most** ranks the worst colour waits by card, frequency and average duration. |
| Check commander and category timing | See each commander's earliest affordable first cast, turn-by-turn and average, including games where it never became affordable. For lists with categories, choose a category, quantity and turn to see how often that many cards were cast. |
| Try one basic land | Choose a named card to replace with one basic of each eligible colour, with an additional always-tapped land comparison when available. Run the same seeded draws for each option and read changes in stuck games, colour trouble, flood and mana use before editing the list. |

Sources include the [deck tabs](../web/deck.js), [play guide](../web/guide.js), [play sheet](../web/deck-tools.js), [manual hands](../web/hands.js), [draw odds](../web/stats.js), [practice model results](../web/practice.js) and [timing and land trials](../web/practice-insights.js).

### Play and record real games

| Feature | What you can do and where |
|---|---|
| Choose tonight's decks | In **At the table → Choose decks for tonight**, home players can see up to three ready pairs of built casual decks, one per player, ranked by closeness and how recently they played. Read the reasons and use a pair to fill both deck selectors. The same disclosure holds the Commander night line-up. |
| Start from a deck | Open **At the table** from the shown deck and list to start, record or review games for it. When a linked list or packed box no longer matches, choose the lists physically in use. |
| Run a two-player life counter | Choose two lists and player names. Track life from 20 for casual or 40 for Commander, elapsed time, poison and damage received from each commander, including partners. Adjust by one or five, concede, declare a winner or draw, or end when a loss threshold is reached. |
| Run a three- or four-seat Commander counter | Set up your saved Commander deck and other saved decks or external players. Track 40 life for each seat, poison and damage by source commander, including a second external commander. A player can go out while the rest keep playing. |
| Use table markers | On either counter, track energy and experience per player, and who has the Monarch or Initiative. Available card data turns relevant markers on initially. Change the markers or poison setting at the table. |
| Keep a game in progress | The counter requests screen wake where supported, saves the game on this device under the current profile, and offers Resume. Undo recent counter changes while the game is in progress. Ending a counter opens a review from which an eligible player can record the result. |
| Quick-record a duel | In **At the table → 1v1 → Record a finished game**, choose the lists and tap the winner or Draw. Optional details include date, player names, mulligans, sideboard plans and notes. There is an eight-second Undo window. At least one deck must be yours to record with. |
| Record a Commander pod | In **Commander pod**, set three or four seats in order, using at least one of your space's Commander decks. Enter external player and commander labels, date, notes and winner or draw, then review and save. External labels stay within the recording space. |
| Bring counter details into the record | A finished counter can prefill game length, final life totals, why each seat went out and in what order. Review the optional details before saving. |
| Play another pod with the same seats | From your space's saved pod, reuse its seat order, players and external commanders. Confirm changed lists or replace unavailable decks, edit the setup and start a fresh counter. Consecutive games on a household phone still await a hands-on check. |
| Browse game history | Filter by deck and by All, Pods or 1v1. Read dated results and the recorded decklist snapshots, including historical versions. The deck Overview also reports when the deck last played and list changes since. Private sides of mixed-space records stay concealed. |
| Correct or delete a record | Review corrections to your own side of a mixed-space duel. The recording space controls the shared result, date and notes. Correct a saved pod, or delete a mistaken duel or pod from the recording space after giving a reason and confirming. |
| Compare real results | **1v1 head to head** groups wins and draws by the two exact recorded lists, keeping revised and sideboarded lists separate. Where the two played lists match a supported Forge matchup, its results page shows the human record beside the simulated rate and flags small samples. |
| Review a deck's pod record | Filter game history by deck to see wins, draws, the equal share expected for its table sizes and a 95% interval once enough decided pods exist. The recording space can also see the most frequent winning outside commanders. |
| Keep opponent-specific sideboard plans | In **At the table** or deck Overview, choose the opponent and list versions, pair equal quantities in and out and save notes. Read the swaps as card pictures between games and use the plan when recording a duel. Changed lists are flagged. Deck sideboard notes appear when there is no matching plan. |
| Preview or test the post-board list | An existing plan can show the exact before/after list with printings, a proposed game count and any previous tests. Eligible users can start a paired Forge test against that opponent, with the original and post-board lists playing the same seeded games. |

Sources include the [Game log](../web/play.js), [tonight's pairs](../web/play-tonight.js), [pod recording and rematches](../web/play-pods.js), [duel counter](../web/life-counter.js), [pod counter](../web/pod-life-counter.js), [counter details](../web/play-counter-details.js), [duel comparisons](../web/matchups-play.js), [sideboard plans](../web/deck-sideboard.js) and [post-board preview](../web/sideboard-preview.js).

### Build for a Commander night

| Feature | What you can do and where |
|---|---|
| Find commanders the collection supports | From **New deck → Commander → Build from my cards → Find commanders**, or **Explore collection → Find commanders** in a read-only collection, search and rank singles and eligible pairs by coverage of the deck's roles using free and incoming cards. Inspect shortages, available cards by role and non-basic lands. Held or lent commanders are listed separately. Open EDHREC ideas or start a deck from a candidate. |
| Build a first draft from free cards | **Build from cards free tonight** aims for 100 cards around the chosen commander or pair. Lock theme cards, review why cards were picked, overlapping role coverage, land sources, assumed basics and open slots. Apply the proposal in one undoable editor step. Cards still coming cannot fill a slot tonight. |
| Find an owned card for a role | The editor can find free cards in the commander's colours. In **Check deck**, compare actual role counts with sourced Commander template targets and open the free cards that could fill a short role. Inventory access controls these suggestions. |
| Find common cards for a commander | **Cards → See EDHREC ideas** shows cards with inclusion rates, source date and, where permitted, availability and estimated prices. Filter by deck membership or availability and choose a budget, expensive, bracket or theme page when available. Consider a card through the editor, or use the editor's EDHREC finder for a new or changed commander or pair. |
| Review possible cuts | **Review cuts** on an eligible Commander list or draft brings together cached EDHREC inclusion, role surpluses and qualifying Forge evidence. Review a named card, move it to Considering in an editable draft, or inspect a free replacement to test. |
| Check Commander legality | In **Check deck** and editor checks, see size including commanders, copy-limit exceptions, commander eligibility, valid pairs, colour identity and Commander bans. Draft warnings identify offending cards and allow a save for further work. |
| Review bracket and pregame disclosures | **Overview → At the Commander table** shows the declared target and detected minimum. **What opponents will face** names Game Changers, mass land denial, extra turns, tutors and known combos. Read the data dates, the official tutor guidance and what the checks could establish. |
| Inspect complete combos | In Overview, Check deck or a play sheet, see fully held Commander Spellbook two- and three-card combos, including commander-specific pieces. See what each produces, any payoff it needs and which two-card combos affect the counted minimum. Three-card matches are disclosed separately. |
| Find combos one card away | **Check deck → One card away** lists legal missing pieces in colour identity, their effects, price estimates and potential bracket changes. Inventory readers see free, incoming, held or needed copies. An editor of the Planned list can consider a piece. |
| See bracket effects while adding cards | Game Changer marks appear on eligible Commander editor suggestions, including the finder, EDHREC and wishlist ideas and Considering. When the previous check supports it, a mark explains that adding the card would push the count above target. |
| Find cuts to meet a bracket target | If the counted minimum exceeds the target, inspect the smallest applicable cut options, including choices between Game Changers. Eligible editors can inspect free replacements, see which reintroduce the problem and prepare a legal swap for testing. |
| Check answers to opposing threats | **Check deck → What it can answer** groups interaction against creatures, artifacts, enchantments, planeswalkers, nonland permanents, graveyards and spells on the stack. Expand card names, targeted or mass effects and their speed. Unchecked kinds and measured gaps are labelled. |
| Upgrade a published precon for early interaction | In **Compare decks**, select a published precon alongside an eligible saved Commander deck and choose **Find early interaction**. Review one-for-one additions from free copies, cuts, reasons, trade-offs and rule/bracket effects. Open a proposal in the editor to save or test. Early interaction is the implemented goal. |
| See official changes that affect decks | When card data changes, the Decks page can list added or removed Game Changers and Commander bans or unbans, the two data dates and visible decks to recheck. Deck checks also flag data or bracket rules older than a known Wizards announcement. |
| Pick a Commander deck for the venue | In **At the table → Choose decks for tonight → Commander night line-up**, check home's eligible Commander decks against the recorded aim and range. See which fit, exceed the aim or need checking, plus deciding cards, packed version, stand-ins, box-check and last-played dates when available. |

Sources include [commander candidates](../web/commander-candidates.js), [draft selection](../lib/decks/commander_draft.py), [EDHREC ideas](../web/deck-edhrec.js), [cut evidence](../web/deck-cuts.js), [Commander checks and disclosures](../web/commander-readiness.js), [bracket fixes](../web/bracket-fixes.js), [answers](../web/deck-answers.js), [near combos](../web/deck-near-combos.js), [precon upgrades](../web/precon-upgrades.js), [official changes](../web/library-official.js), [night settings](../web/commander-night.js) and [line-up](../web/commander-lineup.js).

## Simulations and deck experiments

**More → Simulate** has three views, **Popular decks**, **Deck vs deck** and **Rankings**. A deck’s **Simulate** tab brings several of the same tools to one list. A run requires permission, locally installed software and any opponent data it uses. Saved results follow the visibility rules for the participating decks. [Navigation](../web/core.js) · [Simulation views](../web/matchups-overview.js)

### Outside opponents, saved decks and rankings

| Feature | What you can do and where |
|---|---|
| Popular decks board | Compare visible decks of one format against the same outside opponents. See average win rate, likely range, games and coverage, open detailed results or review the run estimate. Untested, partial, out-of-date and played-without-a-usable-rate each have a distinct explanation. |
| Standard outside test | On a deck, play the repeatable standard sample of 20 Commander or 24 constructed opponents. Choose Quick look, Settle it or Precise and see opponents, new games, estimated time and overnight status before starting. Commander plays head-to-head here. |
| Custom outside opponents | Choose sample size, colours, style and tier, up to all eligible Commander entries. Reopen a previously played sample by link, return to the standard sample or test a change against the saved sample. |
| Same-commander opponents | Test against outside lists led by the same commander or partner pair, where the catalogue has matches. The sample can include average lists and stock precons. A trial deck skips its own precon. |
| Read an outside test | Read the overall average, ahead/even/behind/unsettled counts, groups by colour, number of colours, style and tier, and individual opponents hardest first. See sources, catalogue date, median winning/losing turn, excluded outcomes and distinct games when entries share a list. |
| Track outside tests across edits | See the previous score after a change. Compare both lists on shared opponents, inspect which opponents moved, and open a timeline of up to eight tested earlier lists with additions and cuts. Older engine, pilot and catalogue evidence is labelled. The multi-list walkthrough still needs a deck with enough genuine history. |
| Spot tested decks in the library | Read a deck’s saved simulation summary from the library or Overview and sort by strength against popular decks. The library also shows a field figure where available. |
| Simulate a 1v1 matchup | Choose two same-format saved lists, including eligible product decks and pairings. Choose a list version, a usual opponent when configured, and Quick look, Settle it, Precise or a fixed game count. The estimate uses prior speed when available. |
| Browse saved head-to-head results | Under **Deck vs deck**, choose a deck by its picture/colours, then open a sorted opponent row. See unplayed opponents, the selected list’s field summary and latest change test. The opponent list appears on desktop and phone. |
| Inspect one matchup | Read the verdict, confidence range and age, then open wins/draws, going first versus second, game length, speed, timeouts, stalled games, AI/pilot limitations and run details. Swap sides, follow the decks, revisit earlier lists or engines and add games to an eligible result. |
| Compare actual play with a prediction | On the matchup, see visible human results, sample size and dates for the same two historical lists, including the actual main deck used after sideboarding. The page keeps human and simulated totals separate. |
| Simulated card performance | Read how often a card was drawn, cast, stuck in hand or in hand by turn three, the average casting turn and the win-rate split. Browse one matchup or a deck’s pooled results, see limited evidence and inspect stuck/never-cast cards. On eligible never-cast spells, review free replacements from the visible pool and start a swap test. |
| Simulated development | On a deck, see observed lands in play and cards drawn through rounds 1–10, with medians, ranges and counts of usable games for each round. |
| Play the field | Play against the eligible decks of the format. See the average, coverage, likely rank, unexpectedly strong or weak matchups and individual opponents. Existing matchup games count toward the requested budget. |
| Field membership | Open **Who’s in the field** to see included and excluded visible lists and reasons. A named home admin can preview and save a specific home list, exclude its deck with a reason or restore the normal rules. The real policy-backed browser/run walkthrough remains open. |
| Play a chosen group | Select up to 12 visible same-format opponents, including other spaces’ Public decks, and see the group average, coverage and individual results. Games contribute to ordinary field rankings when the lists qualify. |
| Field rankings | Compare current lists by estimated strength, likely rank range and games. Tied list identities share evidence. The view shows unsettled, unrated and excluded entries and ranks disconnected groups separately. |

[Popular decks board](../web/gauntlet-board.js) · [Deck samples and histories](../web/gauntlet.js) · [Matchup results](../web/matchups-results.js) · [Card-level and round-level evidence](../web/matchups-cards.js) · [Field results](../web/field.js) · [Field membership](../web/field-membership.js) · [Chosen groups](../web/field-group.js)

### Changes, precons and other simulators

| Feature | What you can do and where |
|---|---|
| Test a draft change | From the editor, test a same-size change to the cards that play. Compare the saved list and draft using the same games against one opponent, the field, the standard outside sample or a saved sample. Choose a quick test or play until the difference is settled. A saved sideboard plan can supply a post-board test. |
| Read and act on a change test | On **Test of a change**, see the exact additions/cuts, difference in win rate and range, unchanged outcomes and differences per opponent or outside group. Open prior tests, play more, or take the tested list into the editor for review and save. |
| Retest after saving | The full editor of an eligible saved deck offers opt-in retests against the field or the standard popular sample after a qualifying list edit. The save and the run each report their own outcome. |
| Try a precon before buying | Search published precons, inspect the stock list and Forge eligibility, create a named trial idea and test it against saved decks or outside opponents. Reopen an existing trial, keep it as an idea, remove it or open the separate owned-precon workflow. |
| Simulate a four-player Commander pod | From Simulate, select four distinct saved Commander decks, or one saved deck and a supported published three-precon lineup from the catalogue. Check the lists, rotated seats, outstanding games and time estimate, then start a 16-, 32-, 64- or 128-game sample. |
| Read and resume simulated pods | Open a saved pod to review win shares, ranges against an equal 25% share, draws, excluded clock stops, incomplete games and the exact lists. Published-precon runs add source links and the selected deck’s results by seat. Stop and later check/play the remaining games. Live qualification of the published-precon lineup remains open. |
| Cross-check with another simulator | From a deck’s Simulate tab, choose a visible saved opponent and games per engine. Explicitly run Forge and XMage on the frozen 1v1 lists and see separate ranges, unfinished outcomes, unsupported lists and disagreement. Requires a configured local XMage bridge. The corrected bridge’s installed-server qualification remains open. |

[Change tests](../web/variant.js) · [Post-save retests](../web/editor-forge.js) · [Precon trials](../web/precon-trial.js) · [Forge pods](../web/forge-pods.js) · [Independent simulator](cross-simulator.md) · [Outstanding checks](../../TODO.md)

### Run controls and operator tools

| Feature | What you can do and where |
|---|---|
| Monitor and stop runs | The global activity indicator and Simulate page show visible playing and queued runs, progress, remaining time and worker fallback. Authorized viewers can stop a run and keep completed games. Admins can also stop a hidden run through an anonymous control. Queued work can show the remaining game count when the time is unknown. |
| Recover interrupted work | The starter can explicitly resume or dismiss an interrupted field, chosen-group, outside-sample or change test when the exact inputs still qualify. Saved matchup checkpoints can also be picked up without counting the same games twice. |
| Control who can run and how much CPU to use | In Administration, an admin can allow only admins, allow anyone or pause new simulations, and cap workers across web and CLI runs. Disabled run controls explain the policy. Reading results and practice hands remain available. A member request/approval queue is deferred. |
| Use the Forge CLI | On the PC, inspect readiness, saved results, card figures and AI limitations, play a matchup or group, show/plan/play a field, run or extend a variant and read machine-readable output where offered. Inspect occupied worker slots and the shared warm pool. |
| Build the outside opponent catalogue | CLI operators build, refresh or preview screened EDHREC, MTGJSON and bundled Forge opponent lists. Inspect list changes and sample impact, list/show opponents, save deterministic filtered samples, estimate/play one and group the saved results. |
| Read one simulated game turn by turn | CLI only. Replay a supported saved game by number or select a loss, longest game or timeout. Read land plays, casts, combat, life and available end hands alongside saved/replayed outcomes, in text or JSON. Requires a compatible installed engine. |
| Test a size change or an unchanged list | CLI only. Compare independently sampled legal lists with different main-deck sizes, or run an unchanged-list paired control against one opponent, the field or a gauntlet sample, optionally checking measured engine noise. These are isolated experiment results. |
| Run an independent simulator from the CLI | Preview frozen inputs, run a matchup or bounded swap in both engines, select one diagnostic engine, and list/read saved receipts. Separate tools build and qualify the optional bridge. |
| Maintain Forge evidence and AI configuration | Operator tools inspect pilots and decision logs, manage card-script overrides, replay stale matchups under a new engine, stage results, compare seeded builds, check card logging and warm workers, sample fresh/warm replays and qualify an upgrade. |
| Run controlled and overnight experiments | Operators can plan experiments against a control, select arms and generate reports separately from ordinary results. The Windows trial harness can prepare, budget, preflight, supervise, resume, monitor and report a larger overnight run. |

[Activity indicator](../web/runs-pill.js) · [Recovery](run-recovery.md) · [Run policy](../lib/api/simulations.py) · [Forge command catalogue](../lib/forge/cli.py) · [Gauntlet commands](../lib/forge/cli_gauntlet.py) · [Independent simulator setup](cross-simulator.md) · [Overnight trial harness](../forge-trial/overnight.py)

## Navigation, card reference, accounts and administration

### Getting around, profiles and help

| Feature | What you can do and where |
|---|---|
| Choose or switch person | At home, **Who are you?** lists the home profiles, puts the last one used first and opens Decks for the chosen person. **Switch person** is in the profile menu. The shared-device chooser returns after more than 30 minutes in the background. |
| Remember this device | Turn **This is my device** on or off in the home account menu. A remembered device opens as that person and keeps the choice while away. |
| Sign in from outside home | Sign in using a configured email through Cloudflare Access. The login selects the profile. People with their own separate space use that sign-in even on the home Wi-Fi. |
| Navigate on a phone, tablet or desktop | Use the top navigation on wider screens and bottom tabs on smaller ones. **More** groups destinations by task, filtered for the viewer. The avatar holds personal controls. Child pages have a way back, many views have a direct address, and Back restores the reading position or dismisses a sheet. |
| Home Screen launch | Use the browser's **Add to Home Screen** on a phone or iPad to open Deck Lab like an app. Reading deck and collection data requires the server. |
| Appearance and saved defaults | Choose **Auto**, **Light** or **Dark** in the avatar menu. The theme and saved matchup/field run choices follow the profile across devices. **Reload Deck Lab** refreshes the current page. |
| Keyboard and assistive navigation | **Skip to content**, visible keyboard focus, dialog focus return, arrow-key navigation, screen-reader status messages, reduced-motion support and layouts for enlarged text help people use the same controls. Open **Keyboard shortcuts** or press **?** for the current page. Single-character shortcuts can be turned off per profile on this browser. |
| Terminology and first use | **More → Help** explains Idea/Building/Built, the planned and alternative lists, the packing record, substitutes and placeholders, checking physical copies, availability and simulation. Links open the relevant task. An empty library or collection offers routes to add the first deck or cards. |
| Status while doing other things | The Shopping badge counts deliveries still due. A home player can open the relevant decks from a **Cards arrived** notice, dismiss it and undo the dismissal. The run indicator opens active simulations. Version, database and card-data warnings appear when relevant, with technical detail and related admin links restricted by role. |
| Notice a save on another device | A deck page, editor or Collection can show **Saved on another device** with **Reload**. Open edits are preserved while the person decides how to proceed. |
| Recover after a connection or page failure | Startup can retry. A configured wake gate can wake the PC and return the visitor to their page. Browser failures can supply a short reference to keep for the operator. |

[Shell and navigation](../web/shell.js) · [Startup and profiles](../web/app.js) · [App manifest](../web/manifest.webmanifest) · [Keyboard help](../web/keyboard-help.js) · [Help](../web/settings.js) · [Arrival notices](../web/arrival-notices.js) · [Other-device changes](../web/changes.js) · [Status warnings](../web/version.js) · [Error references](../web/error-references.js)

### Find and inspect a card from anywhere

| Feature | What you can do and where |
|---|---|
| Global search | Type in **Search decks and cards**, tap the search icon on a phone, or press **/**. Results group visible decks, cards in your collection and other catalogue cards. Open a deck or card, or use **See all** to open filtered Decks, Collection, or a longer set of catalogue matches. In the editor, **/** finds a card to add. |
| Search result availability | A collection match shows recorded availability and deck use, so you can distinguish free copies from copies held in decks before opening the result. |
| Browse card art | Open a linked card name or picture from its current list. Swipe, use Previous/Next, or use the arrow keys, Home and End. **Flip** shows a second printed face when available. Closing returns to the list. Supported deck rows also offer a quick pointer preview. |
| Read the card or look up a ruling | **Text** shows card details, mana symbols and rules alongside or behind the picture. Expand dated rulings and their sources when available. **Open on Scryfall** and, in Commander contexts, **Open on EDHREC** lead to the external references. |
| Link to a particular card | **Card link** opens a direct Deck Lab address for the card, including the displayed set and collector number when known. A recipient's access still controls their copy and location details. |
| Look up Commander interactions | The viewer can flag a Game Changer and list known two-card combos, partners, commander requirements, results, bracket floors and whether a payoff is needed. It credits and links to the Commander Spellbook source when available. |
| Find your copies and the decks using them | Expand **Your copies** or the named space's copies to see recorded printings, finishes, quantities and locations. The viewer can show which decks hold or want the card and how many copies are free. Inventory and deck visibility control the detail. |
| Choose a printing and finish | Wherever an action needs a printing, the shared picker shows artwork, set, collector number, available finishes and recorded copies. Owned and cheaper candidates surface first when the list is capped. The calling workflow can also offer an unspecified printing. |

[Global search](../web/global-search.js) · [Card viewer](../web/card-viewer.js) · [Card addresses, copies and references](../web/card-viewer-details.js) · [Printing picker](../web/cards-ui.js) · [Quick preview](../web/deck.js)

### Sharing, personal spaces and changes

| Feature | What you can do and where |
|---|---|
| Home and personal spaces | Home players share the physical pool. A member with a separate space uses their own decks, cards, tokens, games, accessories and wishlist. The page offers actions according to space, role, deck player and kit ownership. Household shopping, receipts and the combined packing plan stay in home. |
| Public or Private by category | **Who sees what** has separate switches for a space's collection and tokens, decks and write-ups, game log, and each owner's accessory records and pictures. Either home profile can change the home/shared switches. Owners can revoke access. Public allows reading by signed-in profiles and trusted home-network visitors, including before profile selection. |
| Preview sharing | Before **Make public**, see the audience and the number of records or pictures involved. The decks preview also flags write-ups mentioning purchases. If counts are unavailable, the choice to proceed without the preview is explicit. |
| Visibility within a shared record | Public decklists, write-ups and eligible history can be read independently of inventory counts. Hidden decks in games, holdings and accessory assignments are anonymized. The roster filters people by visibility. Settings and wishlists remain personal, and admin status grants no right to open another space's private items. |
| Browse the change history | **More → Changes & undo** lists visible changes by day, who made each one, when, its source, reason and affected rows. Filter by person or kind, expand **Show all**, load older changes or follow a card, deck or order link. Admins can also see system changes. |
| Review and save an undo | **Review undo** checks current eligibility and shows what would be restored or removed. Supported records include collection and token additions, removals and corrections, qualifying multi-row changes, whole imports, trades and receipts, purchase-queue edits and eligible order-plus-queue changes, own wishlist changes, accessory details, quantity, ownership, kind, crop and eligible photo or product-kit changes. Ownership, later changes and current use can prevent reversal. Saving records a new change. |

[Sharing controls](../web/visibility.js) · [Permissions](../lib/permissions.py) · [Member tools](../web/member-tools.js) · [Personal copy](../lib/api/space_download.py) · [Activity](../web/activity.js) · [Undo support](../README.md#activity) · [Order and queue Undo](../web/activity-undo-order-queue.js) · [Product kit Undo](../web/activity-undo-product-kit.js)

### Administration in the browser

| Feature | What you can do and where |
|---|---|
| Simulation policy and workers | In **Administration → Decks & simulations**, an admin chooses **Only admins**, **Anyone** or **Paused** and sets how many Forge workers may run at once. Saved results remain readable according to deck visibility. |
| Commander night | A home admin records the usual night, venue, bracket aim and published range, house rules and last-checked date. Home Commander deck pages compare their declared target with those notes. |
| Pricing settings | In **Buying**, a home admin chooses the estimate currency, enabled price-check shops and listing restrictions for minimum condition and English-only comparisons. The page shows where the active settings come from. |
| Shop postage | A home admin records each shop's flat postage and free-postage threshold for purchase planning. Unknown values may be left blank. |
| Set up members | In **Members & visits**, a home admin can review and add a personal-space member or replace a member email. The operator separately updates the Cloudflare Access policy and checks sign-in. |
| Visit history | Admins see first/last use, home or remote access, active days, recently opened pages and most-opened pages with counts. |
| Version and update status | In **Service & data**, inspect the running build, check for updates, see release information when available and tell when the page or server needs reloading or restarting. The page also reports card data and price provenance. |
| Restart the server | A home admin can review restart availability, see a warning for busy work, explicitly restart and reload once the service returns. Local code changes can block the restart. |
| Database maintenance history | See recorded backup, export, integrity-check and restore-check results, their last success, recent runs and whether a check is overdue. **Refresh history** reads the records. |
| Reference facts to review | **Service & data** identifies hand-maintained facts due for a review, such as Commander bracket rules, mana-source benchmarks and assumptions about the EDHREC page layout. An official change can trigger a review ahead of its normal interval. |
| Downloaded source health | Inspect the last successful fetch and last failure for card data, exchange rates, rulings, Commander Spellbook, MTGJSON, EDHREC and the simulation catalogue. |
| Page-error references | A home admin can look up reported browser failures by reference, time, page kind and error type. |

[Administration panels](../web/settings.js) · [Reference facts](../lib/api/reference_facts.py) · [Member setup](../web/settings-members.js) · [Pricing](../web/settings-pricing.js) · [Postage](../web/settings-postage.js) · [Commander night](../web/commander-night.js) · [Restart and releases](../web/settings-restart.js) · [Operational records](../web/settings-observability.js)

## Self-hosting and operator tools

### Running and maintaining a Deck Lab server

These features belong to the person running the server. Most only appear at a terminal or when the installation needs attention.

| Feature | What you can do and where |
|---|---|
| Install and configure a household | Follow the manual setup for Python, PostgreSQL, the local configuration, home profiles, personal spaces and card data. Choose the listening address, port, time zone and optional components. The example configurations and private records repository let a self-hoster supply their own details and research. |
| Start and stop the server | Run in a terminal or use the Deck Lab launcher. On Windows and Linux, `homenet` installs, starts, gracefully stops, restarts or removes a background service. Windows can start it at logon. Linux can start it through a systemd user service. macOS supports foreground use, with operator-managed jobs if desired. |
| Recover after a server crash | Windows' optional watchdog retries unexpected exits and respects an intentional stop. Linux's service manager restarts after errors. Both limit failed restarts. |
| Reach it on the home network | Open the server on the PC or from a phone, tablet or laptop. The home listener checks the requesting network and offers home profiles. The Windows network setup helper configures local network access. |
| Sign in remotely | An optional Cloudflare Tunnel and Access sign-in identify configured members by email alias. The server runs the tunnel, verifies the login and applies the profile's permissions. Remote access requires explicit roles. The off-page Worker can explain an unavailable server and offer a retry. |
| Run trusted local scripts | The HTTP API supports same-machine script requests on the home listener. Linux checks the connecting account. Other supported platforms can require a configured script secret. The direct database CLI is a separate operator interface. |
| Wake on demand | An optional always-on network storage (NAS) device runs a gate that wakes the PC by Wake-on-LAN, shows progress, opens the requested page when ready and offers retry on timeout. Remote requests can use the Worker and a separate authenticated wake tunnel. |
| Keep a session or job awake | On supported systems the server holds the PC awake for active use, data updates and runs. Nightly jobs and simulation commands can also hold it awake. Idle polling lets the PC sleep again. The server reconnects its tunnel after waking. |
| Check setup and network health | `decklab.doctor` reports core checks and suggested fixes plus optional Forge, Java, OCR, time-zone and backup checks. `homenet status` diagnoses the service, local addresses, network/firewall, tunnel and its version, sign-in configuration, and applicable sleep/wake issues. |
| Check a whole installation | `decklab.smoke` exercises database roles, backup tools, card data, network sources, the app and API on a temporary server, service state, time zone, keep-awake support, OCR and an optional real Forge game. Offline, no-Forge and no-server options narrow the check. |
| Run with interrupted dependencies | The server reports database outages and pending migrations, offers retries and uses cached reads where supported. It rechecks database health and syncs configured profiles when PostgreSQL becomes available. Locally cached card/reference data can serve through source outages. There is no general offline copy of the site when the server is off. |
| Diagnose errors and alerts | Read rotating local logs for server requests, errors, watchdog and database jobs. Browser and server errors can supply a reference for troubleshooting. An optional external monitor receives bounded nightly results and watchdog failure alerts. |
| Update a Git installation | On Windows/Linux, preview or apply a clean fast-forward on the main or stable-release channel. The updater checks for active work, handles changed Python packages, backs up before migrations, updates a configured Forge installation, restarts as needed, and runs the smoke check. macOS documents a manual update sequence. |
| Package and identify a release | Build a reproducible zip from tracked files with a checksum, version, source fingerprints and migration manifest. The release workflow drafts notes and a release on a version tag. A zip install can report its version and check for a newer published release. The tracker lists publication, a zip-install updater, one-step installers and browser-led first-run setup as remaining work. |

Sources include the [self-hosting guide](../../SELF-HOSTING.md), [network and identity rules](../../SECURITY.md), [wake gate](../wakegate/README.md), [server management commands](../lib/homenet/__init__.py), [update command](../update.py), [smoke check](../smoke.py) and [release follow-up](../../TODO.md#deck-lab-running-it).

### Database care and account maintenance

| Feature | What you can do and where |
|---|---|
| Create and migrate the database | `db setup` creates separate owner, application and read-only roles, applies migrations and copies profiles. `migrate` applies pending migrations and `sync-profiles` reconciles the configured roster. |
| Inspect the database | `db status` reports schema versions, pending migrations, inventory and personal-state counts, backups, checks, warnings and disk usage. `db sql` runs read-only queries with table or CSV output. |
| Attribute changes and review visits | Audited operations store who changed which rows, when and why. CLI data writes can name the actor. List commands for potentially private records provide relay notices. `db visits` reports per-profile usage and page visits for a chosen date window. |
| Preview and protect data edits | Supported write commands preview changes, compare an expected revision/hash or receipt token and save an operation together. Removal and cancellation operations record reasons. Pool-affecting operations either refresh availability tables or report which need attention. |
| Back up and prune | `db backup` stages a PostgreSQL dump locally and can copy it to another disk or NAS. `prune` applies daily/weekly retention. Optional age encryption protects outbound copies and supports decrypting them for restore. |
| Verify or restore data | `restore-check` tries the latest backup in a scratch database. `digest` produces or compares row counts and content hashes. `restore` can verify a dump before replacing a database and applying pending migrations. The move guide uses these tools to switch PCs or operating systems. |
| Export readable data | `db export` writes a versioned, readable database export to a separate Git repository and can push it. An optional home-only export excludes other spaces and designated private records. `db inventory export` writes a snapshot of cards, tokens, imports, orders, queue, products, decks and accessories in their file formats for inspection. |
| Check integrity | `db check` checks accessories, tokens, orders and queue, deck availability and revisions, audit links, and an export/read-back comparison. `--history` shows past results and warnings. |
| Schedule overnight work | `db nightly` backs up, prunes dumps and old visits, exports, checks integrity, periodically verifies restoration and snapshots enabled shops. It reports stale sources and disk pressure. An optional warning flags unusually large table-count drops. `db schedule` installs/removes/inspects the nightly task or timer, previews systemd units and prints a Linux wake-timer setup. |
| Export or remove a departing member | `db space export` writes a scoped copy of the member's collection, tokens, original imports and current/retired decks. `space remove` previews or applies deletion against a verified export, preserves the other side of shared games and identifies follow-up configuration changes. `space recover` reconciles an interrupted removal. |
| Report visibility | `db visibility list` reports Public/Private switches. `visibility set` can change a home switch. Members control their own switches on the page. |

Sources include the [database command registry](../db/__main__.py), [backup and export privacy options](backup-privacy.md), [nightly job](../db/nightly.py), [member departure reference](../README.md#member-export-and-departure) and [visibility commands](../db/visibility_cli.py).

### Working with the collection from the command line

The `db` commands below run as `python -m decklab.db`. The companion modules live under `decklab.lib`. These are also useful entry points for capabilities described in the player sections above.

| Feature | What you can do and where |
|---|---|
| Collection records | `db collection` lists a space as CSV, lists storage locations, merges files while retaining raw imports, edits rows, applies a reviewed replacement file, finds/adds precons or Secret Lair drops, records trades and lists/lends/returns exact-printing loans. |
| Deck files and history | `db deck` lists or shows decks, pulls a deck text to a file, pushes an edited text, creates or deletes a deck, reads its history or a particular revision, and checks or refreshes owned-vs-needed tables. |
| Tokens, dice, storage and kit | `db tokens` lists/checks/adds/edits/removes token records. `db dice` manages owned dice and counters. `db storage` shows or replaces a space's containers, capacities and sections. `db accessories` lists, shows, checks and changes kit. `db image` adds/replaces or removes accessory photos. |
| Purchase queue and private wants | `db watchlist` lists, adds, changes, removes or applies CSV edits to the shared purchase queue. `db wishlist` lists, adds, updates or removes a profile's private entries. |
| Orders, products and delivery | `db order` lists, inspects, adds, corrects, splits, cancels, removes or merges orders/components, manages arrival checks and marks extra copies. `db product` adds or corrects a product, keeps it intact or breaks it up, and reads/sets its kit and packed tokens. `db receive` previews and records deliveries. |
| Card data and photographs | `cards update/show/search` refreshes and searches the Scryfall index or describes a card. Updates also refresh related rulings, combos, official-list checks and exchange-rate information. `scan` reads images or OCR text, ranks printing matches and checks recognition-engine availability. |
| Deck, pool and kit reports | `stats`, `pool` and `tokens` report deck composition, available/needed copies, and physical tokens to bring. `edhrec`, `combos near` and `precons coverage` give Commander ideas, one-card-away combinations and published lists covered by a space's free cards. `purchases`, `accessories` and `tokens` can independently check their records. |
| Shop checks | `shops lookup` checks one card at a shop. `snapshot` refreshes saved quotes for queued names, `show` puts the queue beside the saved quotes and `history` reads dated price/stock observations. |
| Practice, Forge and engine diagnostics | `goldfish` runs practice simulations. `forge` covers matchups, fields, variants, outside opponents, stored results, card-level figures, one-game transcripts, seeded replay and worker capacity. Its operator commands also handle pilots, overrides, experiments, logs, staged results and engine/upgrade/soak checks. `crosscheck` prepares, plans, plays and reads independent simulator results. `decklab.xmage` builds or describes the optional bridge. |

Sources include the [inventory command modules](../db/), [command-line reference](../README.md#command-line-helpers), [shop commands](../lib/shops/__init__.py), [Forge command registry](../lib/forge/cli.py) and [cross-check commands](../lib/crosscheck/__main__.py).

### Restricted and development-only facilities

| Feature | What you can do and where |
|---|---|
| Recover a collection batch receipt (conditional API) | A default-off setting permits a verified tunnel user to check the status of one exact owned batch and recover its original committed receipt. It requires compatible database support and has no ordinary browser entry point. |
| Resumable collection batch backend (development) | The repository has transaction, draft, review and immutable receipt logic, candidate schema, an owner-only command to pause/enable an existing compatible policy, and isolated proofs. Normal startup installs no batch schema. The app exposes no batch write route or general collection-batch save/resume workflow. |
| Test and qualify changes (maintainer tools) | Fixture and disposable PostgreSQL suites, Windows/Linux CI, Linux service checks, headless visual/interaction reviews, macOS Safari Simulator walkthroughs, release and public-repo audits, and isolated Forge/XMage experiments are maintenance workflows. They add no page for a household player. |

Sources include the [conditional receipt contract](collection-batch-receipt-runtime.md), [owner transition tool](collection-batch-owner-tool.md), [batch backend scope](dormant-collection-backend-release.md), [route dispatcher](../lib/feature_routes.py), [test reference](../README.md#tests) and [Safari walkthroughs](../safari/README.md).

## Coverage and limits

The unit here is a task or decision someone can recognise. For example, **lend a printing and record its return** is one workflow even though it has multiple buttons, API calls and commands. A feature available from several pages can have several entry points. Details about home, personal spaces, admin access, local devices, optional data and engines appear alongside the affected feature. This is an inventory of the checked-out public code. Household usage frequency, ease of use on a real phone, and the configuration of a particular installation require different evidence. [Household walkthrough](feature-focus-review-2026-11-22.md#household-acceptance) · [Outstanding checks](../../TODO.md#now)

The design register covers **418 stories across 11 areas**. It records 372 built, 23 partial, six missing and 17 deliberately excluded. A story can describe a safeguard, a verification task, or several controls. Some implemented stories remain partial while a device or live-engine check is outstanding. [Story register and definitions](stories.md#summary)

The six missing stories cover a household purchase-request and approval flow, making a single deck public independently, a Windows installer, an updater for installations made from release archives, a browser-based first-run setup form, and an all-in-one Linux installer. The private Pokémon full-art inventory and wishlist are maintained separately from the Magic app. Developer fixtures, screenshot suites and experimental builds are additional repository work and have no ordinary product menu. [Open work](../../TODO.md) · [Design scope](README.md#out-of-scope) · [Developer checks](../README.md#tests)
