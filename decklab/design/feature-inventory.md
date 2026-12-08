# Deck Lab feature inventory

**Reviewed 2 December 2026**

Deck Lab’s main jobs are managing a physical Magic collection and finding out how well a deck works. Buying the missing cards and checking in deliveries follow those jobs. This inventory covers regular browser features, the tools available to administrators and server operators, and the conditions some features require. [Product direction](product-simplification.md)

## Features by importance

The order reflects expected use by a collector who builds and plays physical decks, mostly Commander. Frequent tasks come first. A less frequent feature moves up when it does something distinctive for physical collection management or deck evaluation. The estimates are based on the implemented workflows. Visit counts show page opens, so task frequency remains an estimate. [Household acceptance and usage evidence](feature-focus-review-2026-11-22.md#household-acceptance)

When workflows compete for the same entry point, the higher rank gets the default view, the main action or the earlier position. Give the lower-ranked workflow a named secondary action even when that adds a step. A visit that starts with a saved link or an explicit choice opens that workflow directly, subject to the usual access checks.

Player tasks use four tiers. **Core** covers the tasks that carry the two main jobs. **High** covers regular supporting tasks and distinctive features that help with either job. **Supporting** covers steps that come up in particular circumstances. **Specialized** covers narrow cases, optional experiments and access to legacy records. Accessibility, account isolation and recovery can matter throughout a session even when users rarely open a dedicated control. **Operator** features serve administrators and self-hosters. **Development** entries describe restricted or maintainer facilities.

| Rank | Workflow | Expected use | What stands out |
|---:|---|---|---|
| 1 | [Open, edit and check availability on a saved deck](#deck-library-and-saved-decks) | Most deck sessions | The editor and live availability use the same collection and respect what is already packed elsewhere. Basic list editing is common. |
| 2 | [Search, add and correct collection copies](#collection) | Most collection sessions and before rebuilding | Exact printing and finish tracking are common. Using them to find loose, held and incoming copies makes the records actionable. |
| 3 | [Pack decks together and reconcile their physical boxes](#build-decks-and-check-the-physical-box) | Each physical build, transfer or box audit | One plan allocates competing copies across decks. Confirmed sections, printings and physical placeholders determine what is held. Editing a proposed list leaves the recorded box in place. |
| 4 | [Analyse a deck and compare a proposed edit](#checking-comparing-and-exporting-lists) | Each substantial brew or revision | Curve and comparison are common. Opening-turn mana and role checks feed into finding a free replacement and comparing the change in the same editor. |
| 5 | [Run a Forge benchmark or test a specific change](#simulations-and-deck-experiments) | When tuning a deck or evaluating a proposed change | Deck Lab attaches the standard outside sample, paired games and results to exact revisions of the household’s own decks. The same workflow works for a deck idea with an empty collection. |
| 6 | [Work out what to buy across several decks](#deciding-what-to-buy) | Each purchase decision | The shopping list allocates a copy once across the selected decks and accounts for incoming orders. An ordinary missing-card list is common. |
| 7 | [Check Commander legality, bracket and pregame disclosures](#build-for-a-commander-night) | Each new Commander list and before a meaningful change or social night | The list’s declared target, detected bracket, cited issues, known combos and household venue notes sit together. |
| 8 | [Assign sleeves and boxes and find cards in storage](#storage-sleeves-and-packing) | When building, moving or filing cards | Kit assignment, sleeve quantities, box fit and storage locations are part of the physical build workflow. |
| 9 | [Record an order and check in an exact or partial delivery](#orders-products-and-deliveries) | Each household order and delivery | Pending copies affect shopping. Received copies become available for packing, and outstanding lines stay on the order. |
| 10 | [Scan or import collection cards](#adding-cards-importing-and-scanning) | When starting a collection or acquiring a batch | Scanning and import are common. Deck Lab also reuses capture for physical counting and keeps the original import. |
| 11 | [Look up a card, a printing or a ruling](#find-and-inspect-a-card-from-anywhere) | Regularly while editing and checking cards | Card data and pictures are common. Where permitted, the lookup also points to the collection’s copies and the decks using them. |
| 12 | [Manage physical tokens and prepare kit for the table](#tokens-reminders-dice-and-counters) | When building a token deck or packing for play | The same two-faced physical card is counted once, with needs and packed assignments tracked across decks. |
| 13 | [Discover commanders or published precons the collection can support](#creating-and-editing-decks) | When choosing a new build | Coverage distinguishes free copies, cards already held elsewhere and incoming copies. The selected list can become an idea. |
| 14 | [Keep deck history, drafts and private wishlists](#creating-and-editing-decks) | During longer brews, with wishlist use as needed | Versions and wishlists are common. Deck Lab keeps a shared collection’s wishlist and drafts private to each profile. |
| 15 | [Check copies at home with a partial collection](#check-copies-at-home) | When collection records are incomplete | An explicit per-copy checklist lets someone check, set aside or buy cards while the collection is still being recorded. |
| 16 | [Share a collection selectively and undo eligible changes](#sharing-personal-spaces-and-changes) | Setup, sharing changes and recovery | Each collection controls what other profiles may read. Supported audit entries show the proposed reversal before it is saved. |
| 17 | [Test four-player Commander or cross-check with XMage](#changes-precons-and-other-simulators) | Occasional deeper testing | A configured XMage bridge can compare the same frozen 1v1 lists in two engines. Published-precon pods and the installed bridge have open qualification work. |
| 18 | [Export, print or recover older records](#checking-comparing-and-exporting-lists) | On demand during migration, preparation or recovery | List export is common. Deck Lab preserves archived lists and older physical planning notes with their access rules. |

### Comparison with similar apps

- Deck editing, list history, tags, analysis and manual playtesting are established deck-builder features. Archidekt also offers deck comparison and collection integration. Deckbox documents inventory history and restoration. These are useful features to rank by how often someone needs them. [Moxfield feature guide](https://github.com/moxfield/moxfield-public/wiki/Features) · [Archidekt release notes](https://archidekt.com/news/28409148) · [Deckbox collection history](https://deckbox.org/premium)
- ManaBox registers built decks, finds and moves exact or alternate printings between decks and binders, checks for missing cards and supports scanning. Deck Lab’s strongest physical workflow is coordinating several builds from one pool, checking a box by section, reconciling what the box actually holds, and carrying those reservations into shopping, storage and kit. [ManaBox physical decks](https://www.manabox.app/guides/decks/collection-decks/) · [Missing cards](https://www.manabox.app/guides/decks/missing-cards/) · [Scanner](https://www.manabox.app/guides/scanner/getting-started/)
- Dedicated simulators also automate opponents, compare changes or simulate Commander pods. Deck Lab’s advantage for this household is having those tests in the same saved deck workflow as the analysis, collection and buying decisions. Running two local engines on the same saved lists is a narrower diagnostic feature. [MTG Carlo](https://mtgcarlo.com/) · [Commander Arena](https://commanderarena.app/how-it-works.html) · [Deck Lab’s XMage workflow](cross-simulator.md)
- Self-hosting and independent sharing controls determine where the household’s records live and who can browse them. That can be a reason to choose Deck Lab even though setup and sharing changes are infrequent. [Self-hosting guide](../../SELF-HOSTING.md) · [Privacy model](privacy-by-default.md)

## Find a feature by area

The catalogue has **189 player tasks** and **54 administrator or operator tasks**, plus 3 restricted or development entries. Each detailed table starts with its highest-priority tasks. The [menu map](#where-the-web-features-live) lists the entry points in the browser.

| Feature area | Entries | Jump to a task |
|---|---:|---|
| [Decks and the editor](#deck-library-deck-pages-and-editor) | 43 | [Browse saved decks](#deck-library-and-saved-decks) · [Create and edit](#creating-and-editing-decks) · [Check, compare and export](#checking-comparing-and-exporting-lists) |
| [Collection](#collection-scanning-and-tokens) | 31 | [Find and manage copies](#collection) · [Add, import and scan](#adding-cards-importing-and-scanning) · [Tokens, reminders and dice](#tokens-reminders-dice-and-counters) |
| [Buying and deliveries](#buying-wishlists-orders-and-deliveries) | 24 | [Wishlist and shortages](#deciding-what-to-buy) · [Check copies at home](#check-copies-at-home) · [Shop references](#shop-references) · [Orders and receipts](#orders-products-and-deliveries) |
| [Physical storage and packing](#storage-sleeves-and-packing) | 32 | [Sleeves and boxes](#sleeves--boxes) · [Storage setup and audits](#storage-setup-filing-and-counts) · [Pack or check a deck box](#build-decks-and-check-the-physical-box) |
| [Commander and opening-turn analysis](#commander-and-opening-turn-analysis) | 18 | [Model opening turns and mana](#model-opening-turns-and-mana) · [Prepare for Commander night](#build-for-a-commander-night) |
| [Simulations](#simulations-and-deck-experiments) | 24 | [Outside opponents and saved results](#outside-opponents-and-saved-results) · [Test changes, precons and pods](#changes-precons-and-other-simulators) · [Run controls and commands](#run-controls-and-operator-tools) |
| [Shared features, accounts and administration](#navigation-card-reference-accounts-and-administration) | 37 | [Profiles and navigation](#getting-around-profiles-and-help) · [Search and card viewer](#find-and-inspect-a-card-from-anywhere) · [Sharing and undo](#sharing-personal-spaces-and-changes) · [Administration](#administration-in-the-browser) |
| [Self-hosting and operator tools](#self-hosting-and-operator-tools) | 37 | [Run the server](#running-and-maintaining-a-deck-lab-server) · [Backups and maintenance](#database-care-and-account-maintenance) · [Collection commands](#working-with-the-collection-from-the-command-line) · [Restricted and development tools](#restricted-and-development-only-facilities) |

### Choices that can look like the same feature

| When you ask… | The choices Deck Lab gives you |
|---|---|
| **Can I play this deck tonight?** | The saved list describes the build you want. The **Collection availability** summary above the cards shows what the collection covers. **Packed in this box** describes the physical build, and **Review box** compares the record with the cards in hand. [Deck and physical-play guide](../README.md#collection-and-physical-play) |
| **Do I need to buy this card?** | In **Shopping**, choose one or more decks and copy the quantities still needed to build them together. A private **checklist** records what you checked by hand. A **Wishlist** saves a personal interest. The household purchase queue records a buying decision, and an **order** records cards already ordered. [Shopping guide](../README.md#shopping-and-deliveries) |
| **Where do these copies go?** | A **storage location** says where to find loose copies. **Where these go** offers advice after an addition. **Pack decks** works out pulls and transfers for selected builds. Confirming a change to **Packed in this box** changes what other decks can use. [Storage and physical play](../README.md#collection-and-physical-play) |
| **How does this deck play?** | Open the deck’s **Analysis** tab for format checks, mana curve and roles. Expand **Opening hands and land drops** to see the expected draws and access to mana. Choose **Test** in the deck header to test the saved list against outside opponents. **Deck tests** also offers paired tests of edits. [Deck page](../README.md#a-decks-page) |
| **How do I get this precon into Deck Lab?** | Start a deck idea from its published list to edit or test it in Analysis. **Precons we could build** compares published lists with the cards in your collection. For an **owned** precon, review the physical cards in Collection. For a product on a recorded order, receive its delivery and choose whether to keep it intact. [Published-list starter](../web/editor-import.js) · [Owned precon entry](../web/precon-add.js) · [Receiving](../web/receipts.js) |

### Where the web features live

| Entry point | Destinations and addresses |
|---|---|
| Main navigation | **Decks** `#/library` (default), **Collection** `#/collection`, **Shopping** `#/shopping` for your collection. |
| Scan `#/audit` | Collectors start in **Add**. **Audit** opens the **Deck box** and **Storage section** picker. An audit-only profile starts at that picker. Close the scanner to open **Review or undo a scan-to-add batch** on the Scan page if you can add copies. |
| Collection | Open **Pack decks** `#/assembly` directly. Editors can choose **Add a card** or **Add by scan or import…** at the top. **Collection tools** contains **Storage map** `#/collection?view=map`, **Tokens** `#/tokens` and **Sleeves & boxes** `#/accessories`. |
| More → Manage cards and kit | **Wishlist** `#/wishlist`. |
| More → Help and settings | **Changes & undo** `#/activity`, **Help** `#/help` with historical game downloads and draft recovery. |
| Account menu, also in More on smaller screens | **Who sees what** `#/visibility` for people with sharing controls, **Administration** `#/settings` for admins. |
| From Decks or an individual deck | **Deck** `#/deck`, **New deck** `#/new`, **Edit deck** `#/edit`, **History** `#/history`, **Compare decks** `#/compare`, **Compare lists** in the editor. |
| From an eligible built deck | **Review** in the header opens **Review box** `#/box-review`. **More → Pack or take apart** goes to `#/assembly`. |
| From home’s Shopping | **Receive** beside a pending delivery opens **Receive delivery** `#/receipt`. |
| From a saved deck | **Test** in the deck header opens the benchmark in **Deck tests**, which also contains **Test a proposed change**. Older Simulate bookmarks open the named deck or the library. Saved result links still open **Matchup** `#/matchup`, **Test of a change** `#/variant` and **Simulate a four-player pod** `#/forge-pods`. |

The router also handles direct card links. Permissions determine which destinations appear and which details they show. [Route table](../web/core.js) · [Router](../web/app.js) · [Navigation menus](../web/shell.js)

### Walk through the 18 workflows

Start each task at its normal entry point in a fixture collection. From the default view, check the first action’s visible label and viewport placement before opening any menu or disclosure. Then follow the visible controls to the task and check that secondary tools open under the named menu or disclosure. Run the suites with `python scripts/ui_review.py --suite NAME --strict-console`.

| Rank | Walkthrough | Browser checks |
|---:|---|---|
| 1 | On desktop, choose **Preview**, then click a deck title to open **Cards**. Return to **Decks** and verify the selection and filters. Choose **Edit** in the deck header, change a quantity, save and reopen the list. Check **Collection availability**, then use **Missing**, **On the way** or **Held elsewhere**. On **Missing**, choose **Find substitutes** when reviewing swaps. | `composition`, `deck-evaluation`, `phone-workflows` |
| 2 | In **Collection**, find a free copy and reopen its filtered address. Choose **Add a card** to enter an exact printing and finish. Find it by set and number in **Card list**, open **Edit copies**, then change its quantity and confirm the saved row. On a phone, the edit button is beside the card picture. Open **Filter cards** for a narrower search or **Condition, language, notes & location** for metadata. | `deck-evaluation`, `shell-layout` |
| 3 | Choose two decks with **Pack decks**, check a contested copy, and resume the checklist. From a built deck choose **Review**, count or scan, pause a partial count, and return to **Review count**. Preview and save a corrected box, then verify that the released copy is available in Collection. | `packing-checklist`, `phone-workflows` |
| 4 | Open **Analysis** and choose **Lands** in the first view to inspect **Land count** even when the count is on target. Read the mana curve and open the finding that calls for a change. For a suggested dual land, choose **Propose in editor**. Use **Compare lists** to check the printing, quantities and colour sources against the saved list before saving. | `deck-evaluation`, `compare-baselines` |
| 5 | Open a saved deck on phone and desktop and choose **Test** in the header to open **Forge gauntlet** directly from the initial **Cards** view. Check the sample and planned games before choosing **Start Forge gauntlet**, then reopen the tested list from **Earlier outside tests**. For paired games, choose **Test a proposed change** in **Deck tests**, make a same-size edit and review its sample before starting. Open **Saved change tests**, read the list IDs and opponent breakdown, then go Back to the open history. | `deck-evaluation`, `hierarchy-simulation` |
| 6 | In **Shopping**, choose competing decks and check the combined shortage. Adjust a quantity, return to the active **What to buy** tab and **Copy list**. For an estimate affected by a physical reservation, open **Check copies at home**. At home open **Purchase queue** for queue and order tools. | `buying-list`, `shopping-navigation` |
| 7 | In Commander **Analysis**, open a flagged **Deck rules** verdict or **At the Commander table → Review rules** to find the offending card. Compare the declared aim with the detected floor. Choose **Pregame disclosures** at the top of Analysis to open **What opponents will face**. Choose **Sources and limits** for check dates and sources. | `bracket-fixes`, `deck-evaluation` |
| 8 | From **Collection tools** open **Sleeves & boxes** and check a box’s capacity. In **Pack decks**, choose fitting sleeves and a box. Open **Storage map**, find an exact printing and use **Audit section → Count by hand**. Save a difference, reopen the audit and check that the collection quantity stayed the same. | `packing-checklist`, `ui-priorities` |
| 9 | In **Shopping → Orders & deliveries**, preview and save an order. Choose **Receive** and use **Everything arrived as ordered** for an exact delivery. On a second order, use **Split copies** to correct the arrived printing and leave the rest pending. If the confirmation is missing, use **Check current delivery** to see what remains. | `buying-list`, `receipt-layout` |
| 10 | From the top of **Collection**, choose **Add by scan or import… → Scan new copies**. Present a card to the camera, or stop the camera to take a photo, enter a name or open **Batch tools** for grid and scanner files. Review and import the staged cards. Use **Import a list** to review a UTF-8 file and its source rows. If a save reply is missing, choose **Check import history** before trying again. | `first-use` |
| 11 | Open global search and read **Rules → Rulings** on a phone or **Rulings** beside the card on desktop. Check **Your copies** and the exact address in **Card links**. Close the viewer and verify focus returns to the search result. From Collection, check long deck-use text at enlarged text sizes and find another printing by set and collector number. | `shell-layout`, `card-viewer-details` |
| 12 | Open **Collection tools → Tokens**, find the same physical card by either face, and open **Tokens still needed**. Record a named counter under **More → Dice and counters**. Open **Pack or take apart** on the built deck and check **Take along** for the paired token and recorded counter coverage. | `families`, `assembly-counters` |
| 13 | Open **Decks → More → Find a deck to build**. In **Find commanders**, search for a commander, review its available cards and use **New deck from it** to save an idea. In **Find precons**, check free copies, deliveries and **Matching copies held elsewhere** before starting an idea. Use **Check saved idea** if creation cannot be confirmed. | `deck-evaluation`, `precon-ideas` |
| 14 | In **Edit cards**, open **A draft kept for later → Resume draft**. Use **History → View saved list** to check a prior printing and quantity, then open that list as a draft and Undo the change. Add a card and edit its details in **Wishlist**. If the edit cannot be confirmed, use **Check current wishlist**. | `draft-recovery`, `deck-evaluation`, `wishlist-checks` |
| 15 | In **Shopping → More → Check copies at home**, mark a physical copy **Set aside** or **Buy**, save and reopen as the same profile. If confirmation is missing, choose **Check saved checklist**. When Shopping cannot calculate counts, open its checklist directly and check the saved deck’s list or resume the standalone list. | `buying-list` |
| 16 | In the account menu open **Who sees what** and preview sharing. Confirm the switch and verify what a second profile can read, then return it to **Private**. In **Changes & undo**, filter changes, open **Review undo**, and check that a confirmed reversal appears alongside the original change. | `families`, `collection-undo` |
| 17 | In Commander **Deck tests**, open **Four-player and XMage tests**. Check a pod's seats and remaining games before starting, including a published precon lineup when available. In **Open simulator checks**, choose another saved deck and compare the two results. After an unconfirmed start, refresh the check before starting again. Confirm Stop during a progress update and verify the completed games are kept. | `forge-pods`, `crosscheck` |
| 18 | Open **More → Export & print** and copy or download the plain list. Under **Printing and other formats**, check the categorized copy, offline play sheet and eligible proxies. If clipboard access fails, copy the selected text. Use **History** or **View saved history** for an earlier list, and open **Help → Game history** to download the records visible to your profile. | `deck-evaluation`, `draft-recovery` |

## Deck library, deck pages and editor

### Deck library and saved decks

| Feature | Importance | What you can do and where |
|---|---|---|
| Open a saved deck | Core | Start with the list on **Cards**. Choose **Analysis** for rules, mana curve, opening consistency, role counts and simulation results. Previous/next controls move between decks. |
| Read the decklist | Core | **Cards** shows rows or pictures, quantities, printings and sections for the main deck, commander, companion and sideboard as applicable. Group main-deck cards by type or your categories. Open a card from the list, or go straight to a shortage from a library tile. |
| Browse the deck shelf | Core | **Decks** shows cover art, colours, format, build status, main and sideboard counts, bracket where applicable, and permitted readiness and token information. Switch between your collection’s decks and all visible decks, including public decks from other spaces. A wide screen has a selectable list with a preview of key cards, curve, guide and results. |
| Find and sort decks | Core | Search titles and choose format, build status or sort order. **More filters** on wide screens holds colour identity, archetype, availability and eligible box-check date filters. **Filter** opens the full set on a phone. The address keeps the filters and wide-screen selection. |
| See what the collection covers | Core | With inventory access, use **Collection availability** above the card list for totals and buying links. Filter **Cards** to Missing, On the way or Held elsewhere. Relevant rows show the source of incoming or held cards and the listed versus owned printing. The main availability count excludes basic lands. If the database is unreachable, the page labels the last recorded counts as out of date. |
| Build or review the physical box | Core | **Build deck** opens packing on an eligible unbuilt deck. **Review** on a built deck opens the physical count directly. Use **More → Pack or take apart** for the packing checklist, or **Collection → Pack decks** to choose several decks and resume a saved checklist. |
| Read the play guide | High | **Cards → How to play** shows the deck author’s game plan, mulligan advice, matchups or other topics they wrote. Open mentioned cards in place. A changed-list notice and, in the deck’s own space, a list of mentioned cards that left the deck help the author update the guide. |
| Choose a library picture | Supporting | Pick a card from the deck, search for a particular printing’s art, switch back to the automatic cover, or undo a change. Available from the library or the deck’s **More** menu to someone who can edit the deck. |
| Save usual opponents | Supporting | Link decks in the same space that usually play against each other. See links chosen from either side. The packing picker groups these decks under **Usual opponents**. |
| Rename a deck | Supporting | Preview and confirm the new title and address. Old links resolve to the new address, with history and matchup references retained. An editor can recover a draft kept under the old address. |
| Retire and restore a deck | Supporting | For an editable deck that is no longer built, review and confirm retirement with a reason. It leaves the library. Its history, saved lists and matchup results remain accessible, and an authorised editor can restore the deck from History. |
| Read an older Alternative list | Specialized | **Cards → Archived Alternative list** preserves the original list and substitution notes for its own collection. Public deck readers can see the cards and the substitution notes previously shared in the current write-up. A deck with notes alone offers **Archived substitution notes**. Older links to the second list open its archive. |
| Read an older availability table | Specialized | **Cards → Archived availability table** preserves the saved counts, prices and handwritten notes. History offers the archived table from the selected revision. Only the deck’s own collection and local scripts can read that raw text. **Cards** shows live availability to viewers with collection access. |
| Browse product decks and pairings | Specialized | Expand Products to open the visible read-only lists inside a sealed product. Pick two Beginner Box halves to see their combined 40-card list. Use a product list or pairing as the starting point for a personal editable deck. |

[Library](../web/library.js) · [Box-check filters](../web/library-boxchecks.js) · [Deck page and actions](../web/deck.js) · [List availability](../web/deck-availability.js) · [Buying estimates](../web/deck-prices.js) · [Library stories](stories.md#e1-find-plan-and-choose-decks)

### Creating and editing decks

| Feature | Importance | What you can do and where |
|---|---|---|
| Start a deck | Core | Create and name a casual or Commander idea in your collection. Start empty, import a list, start from recorded cards, copy another deck’s Planned list, or use a published precon. **I own this precon** opens physical intake. |
| Edit on a phone, tablet or computer | Core | Phone **Quick edit** has quantity steppers, per-card menus, an Add cards sheet, deck details, notes, check and save. The full editor adds a picture-stack view and an Add/Stats/Checks panel. |
| Find cards for the draft | Core | Search names, rules text or types, including supported Scryfall-style terms. Narrow by colour, type, mana value or free copies, or use **My collection**. Consult ownership and prices and add one, four or a typed quantity. **Other card sources** holds Wishlist and Commander recommendations. |
| Edit lines and sections | Core | Add or remove copies, change a printing and finish, move a line between eligible sections, and undo changes. Select alternate printings using owned-copy counts where visible. The editor tracks main deck, sideboard, commander and companion independently. |
| Check a draft and save it | Core | Inspect rule warnings, unknown cards, mana/curve, availability, shortages, prices and blocking errors before saving. A half-built deck can be saved with rule warnings. **Compare lists** shows changes against the latest saved list. Keep the proposed edit as a separate idea or save to the original deck. |
| Paste or import a public deck link | High | Review an Arena/MTGO-style pasted list or a public Moxfield/Archidekt URL. Select individual lines, inspect sections, printings, categories and available-copy counts, and choose Add or Replace. Unknown names get suggestions. Apply the selection as one undoable draft edit. |
| Set deck details | High | Change build status, archetype, sleeves, box and Commander target bracket as applicable. Check what is physically packed in **Review box**. |
| Find a substitute for a shortage | High | Inspect free candidates for a missing card and apply a chosen replacement to the proposed edit. Compare it with the saved list before saving. |
| Recover an unsaved edit | High | Undo, resume or discard the local draft, including new decks and Considering edits. If someone else saves first, review the conflict and explicitly reapply changes to the latest deck. |
| Keep a draft across devices | High | Choose **Save draft for later**. On another device, open the same deck and expand **A draft kept for later** to review the saved device, time and base revision, then resume or discard it. New decks offer **A new deck kept for later**. |
| Find a deck to build from the pool | Supporting | In **Decks → More → Find a deck to build**, open commander or published-precon rankings without starting a draft. **Build from my cards** also opens these rankings and the card finder in the editor. Coverage distinguishes free cards, expected deliveries and remaining shortages. |
| Reuse selected cards from another deck | Supporting | In an existing editor, choose a saved deck from the same space, tick the lines to import, inspect availability against the destination draft and apply together. Commander duplicates and off-identity cards start unticked where appropriate. |
| Keep cards to consider | Supporting | Add candidates to **Considering** by name and quantity, adjust copies, or remove them. After review, move a candidate into the Planned main deck or sideboard with any existing printing, finish and category. It starts counting towards the deck when moved. |
| Categorise and reuse labels | Supporting | Assign a custom category to a line, group and count cards by category, or use the categories in draw-odds calculations. **Suggest categories** proposes roles for unlabelled lines for explicit selection. The picker can reuse labels from the viewer’s own space. |
| Find a replacement for a problem card | Supporting | When saved simulation evidence flags a spell as stuck or never cast, review free cards of similar type, colour and mana value and open the swap for testing. A Commander draft over 100 also links to its separate cut review. |
| Maintain the deck write-up | Supporting | Edit the deck notes and guide. Mark the write-up current after checking it against the latest list. Earlier substitution notes are part of the archive on Cards. |
| Read and recover earlier versions | Supporting | **History** shows revisions with their actor, time, message, card and header changes. Inspect a saved list, compare it with today’s deck, reopen its intended list as an edit or read the Alternative archive and saved availability table from that revision with the corresponding access. |
| Download an older or inaccessible draft | Specialized | **Help → Your deck drafts → Recover a deck draft** downloads the signed-in profile’s new, copied, saved-deck or former Alternative drafts. It can include same-browser drafts or drafts for decks the profile can no longer edit. |
| Try a change to a visible deck | Specialized | On tablet or desktop, an eligible deck you can read but cannot edit offers a temporary editor with checks and testing. Inventory checks follow the collection’s visibility. |

[Editor entry points](../web/editor-deckpage.js) · [Starting and importing](../web/editor-import.js) · [Card editing](../web/editor-lines.js) · [Checking and saving](../web/editor-save.js) · [Revision history](../web/history.js) · [Editing stories](stories.md#e2-build-and-edit-a-deck)

### Checking, comparing and exporting lists

| Feature | Importance | What you can do and where |
|---|---|---|
| Check local deck rules | Core | **Analysis** shows minimum size and allowed copies for casual 60-card play, including exceptions printed on cards. Commander has its own legality, identity and bracket checks. The check describes the list currently selected. |
| Inspect the curve | Core | See the distribution of spells by mana value as a chart or table, average mana value and the cards in a cost band. |
| Check land count | Core | Compare the deck’s land and mana-source counts with the recommended count, including the effect of inexpensive card draw and mana sources. Inspect the formula, inputs, worked result, rule of thumb and dated sources. |
| Check colour requirements | Core | See the hardest spell requirement in each colour, how many sources produce it, what turn needs it and the contributing cards. Sideboard spells are checked against the main deck’s sources. Where available, **Propose in editor** shows how a free dual land could replace a basic, and **Compare lists** shows the change in land sources. |
| Inspect composition and roles | Core | Explore card types, functional roles, category totals, creature types and keywords with their cards. With inventory access, find role candidates in the deck’s colours, separating free now from on the way. Commander has additional reference ranges and role targets. |
| Compare two decklists | High | From Decks or a deck’s **More**, pick two visible decks or a saved revision for comparison. Compare the curves on one scale, lands, colour sources, roles and types. Inspect per-section card, quantity and printing differences. Swap sides or choose new lists. |
| Compare against a baseline | Supporting | Use a History revision or a published MTGJSON precon as a side. Read the changes in cards, mana, role counts and bracket using current card data. |
| Compare shared copies and results | Supporting | For current lists, see nonbasic cards both want and how many copies their shared pool covers, when permitted. Open any available saved Forge head-to-head results with their respective list versions. |
| Export a decklist | Supporting | **More → Export & print** leads with **Copy decklist** and **Download decklist** for the displayed list. **Printing and other formats** contains **Copy with categories** for re-import and the available print layouts. |
| Print missing-card proxies | Supporting | Print a card-sized proxy per missing copy of the Planned list. If its art is unavailable, the proxy uses the card face’s text. Requires confirmed shortages and access to the deck’s inventory. Print box labels from the deck’s box information. |

[Deck checks and statistics](../web/stats.js) · [Two-list comparison](../web/compare.js) · [History and precon baselines](../web/compare-baselines.js) · [Export options](../web/deck-print.js) · [Play sheet contents](../web/deck-tools.js)

## Collection, scanning and tokens

### Collection

Collection opens in the viewer’s space with **Add a card** and **Find cards**. The space picker includes other inventories the viewer can read. **Card list** shows individual printings. Open **Scan** from the main navigation to check a deck box or storage section, or add newly acquired copies. **Collection tools → Storage map** shows how cards are filed.

| Feature | Importance | What you can do and where |
|---|---|---|
| Search the recorded pool | Core | In **Find cards**, search names and rules text, filter by colour identity, type, role and mana value, or combine terms such as `o:"draw a card"`, `-t:land` and `mv<=2`. Reopening the filtered address restores the search. |
| Find an available copy | Core | Filter for **Free now**, **On the way**, **Held** or **Spare**. Open a card to see its counts and permitted holder links. **Card list** shows the recorded printings. Only home has incoming orders. If the database is unreachable, the collection labels cached counts as recorded. |
| Browse exact printings | Core | **Card list** shows set and collector number, finish, quantity, condition, language, notes, reference price and availability per row. Search by name or printing, sort by individual fields or filing order, and open a picture or printing preview. |
| Enter or correct one printing | Core | **Add a card** or **Edit copies** opens the exact-printing form with name suggestions and an illustrated picker. Select finish and copies, then expand **Condition, language, notes & location** if needed. Adding an existing printing and finish increases its quantity. Ordinary basic lands are generally left out. |
| Reduce or remove copies | Core | Record why cards left. Review shortages if a built deck or intact product holds those copies. If someone changed the row, compare the current values, reapply your edits or choose which conflicting fields to keep. |
| Find loose copies or incomplete records | High | Filter the list to copies in storage, a named location, rows with no location, or rows missing condition or language. See counts in decks and loose, plus recorded box printings and estimates from a list. |
| Find spare cards | Supporting | **Spare** deducts held and wanted copies, including the needs of eligible idea/building decks. Inspect the calculation and copy a price-free list for your space. Uncertain printing assignments are marked for physical checking. |
| Edit details or locations in bulk | Supporting | Under **Card list → Edit rows**, review selected rows or every filtered row. Set condition, language or both, filling blanks or explicitly replacing recorded values. A separate action assigns or clears the filing location, with an old/new preview. |
| Export cards or a member’s space | Supporting | Download the visible collection as CSV. A member with a personal space can also download a ZIP of their cards, tokens, dice, storage locations, raw collection imports and saved deck lists with notes. |
| File new arrivals | Supporting | **Where these go** identifies new copies intended for a deck or loose storage when that can be determined. The new copies count toward deck availability immediately. |
| Explore decks using recorded cards | Supporting | The read-only **Explore collection** menu links to **Find commanders** and **Find precons**. The deck-creation tools also expose these searches. Review commander role coverage or a published list’s coverage, missing cards and estimated cost, then start an idea where permitted. |

Sources include the [Collection page and menus](../web/collection.js), [Card list](../web/collection-rows.js), [bulk edits](../web/collection-bulk.js) and [collection stories](stories.md#e7-keep-the-collection-accurate).

### Adding cards, importing and scanning

| Feature | Importance | What you can do and where |
|---|---|---|
| Import a collection file | High | Preview Deck Lab CSV, ManaBox, Moxfield, Deckbox, Archidekt, Dragon Shield, supported Delver Lens presets, TCGplayer CSV or plain text with quantity, name, set and collector number. The sheet includes export guidance and a blank CSV template. |
| Review and reconcile import problems | High | Check cards and quantities, omitted plain basics, ambiguous or invalid rows and possible exact repeat uploads. Fix the source, skip problem rows, or exclude whole source-set groups when offered. Retained copies are added in one change with the original upload preserved. |
| Register a preconstructed deck you own | High | Search published paper precons, preview contents and exclusions, choose a deck title and save its cards and built deck together. Where offered, choose fixed bonus cards and confirm physical token quantities and faces. Random extras require individual identification. |
| Scan a single card or enter its name | High | **Collection → Add by scan or import… → Scan new copies** opens the camera. Stop it to take a photo, upload a card image or type its name. These choices also appear if the camera is unavailable. Server-side text recognition proposes exact printings. Ambiguous matches need a choice. Name entry also works when the server has no photo reader. |
| Review uncertain scans and metadata | High | Park uncertain matches for later review, resolve or skip them, select another printing, and correct copies, finish, condition and language. Set defaults for subsequent cards. The scanned language takes precedence when readable. |
| Save a scan or take it to another session | High | Review the pending list as an import, go back to fix it, or download its identified rows as CSV and re-import later. A successful scan import reports elapsed time and saved copies per hour. Closing can discard unsaved rows. |
| Start with a small pile | Supporting | **Collection → Add a card** opens the printing form. Beside it, **Add by scan or import…** offers **Scan new copies**, **Import a list** and **Add a precon**. |
| Retain differences among copies | Supporting | When imports or receipts merge different conditions or languages under the same printing and finish, the row notes retain the breakdown. Supported source flags for signed, altered and misprinted copies can carry through. |
| Scan a stack with a live camera | Supporting | **Scan** opens the camera in **Add** for collectors. Hold the first card in the guide, then move it out before presenting another identical copy. Use **Review** in the bottom tray to check the batch before importing it. Live camera access requires a supported secure browser context. |
| Scan a binder page or scanner batch | Supporting | Under **Batch tools**, align a grid over an upright image, choose occupied slots and review the cropped cards individually. Open up to 100 already-cropped scanner images together. |
| Reuse scanning for counts | Supporting | **Scan** offers deck box and storage section checks. Both reuse camera, image and typed-name input. They report missing and extra cards and skipped photos. A complete deck section scan fills **Review box**, and a complete eligible storage scan can save a dated audit. |
| Register a Secret Lair drop | Specialized | **Add a precon** also finds supported drops. Preview a cards-only addition, including eligible fixed bonus and optional token cards. |

Sources include the [add and scan chooser](../web/collection-scan.js), [file formats](../lib/api/collection_import.py), [set-group review](../web/collection-import-groups.js), [precon intake](../web/precon-add.js), [capture modes and audits](../README.md#scan-a-stack-or-binder-page) and [open physical scan checks](../../TODO.md#deck-lab-collection-orders-and-buying). The ordinary scan screen supports file-based hand-off. Server-backed resumable capture has no ordinary entry screen. [Batch receipt runtime](collection-batch-receipt-runtime.md)

### Tokens, reminders, dice and counters

| Feature | Importance | What you can do and where |
|---|---|---|
| Check what a deck makes | High | **Deck → Cards → Tokens** shows the source cards, matching owned faces, possible stand-ins and why they differ, copies packed elsewhere, incoming copies and sleeve orientation. Expand sideboard-only and opponent tokens separately. Scryfall’s links determine which needs can be identified. |
| Find a physical token card | Supporting | **Tokens** shows front and back, quantity, printing, example art where needed and decks that use it. Search either face and filter **In decks**, **To check** or **Not used**. A double-sided physical card counts once. |
| Maintain token and reminder cards | Supporting | Add, edit or remove a physical row with front and optional back, details for each face, printing and collector numbers, finish, quantity and notes. The editor suggests face names, extracts traits from a description, distinguishes an unrecorded back from a verified single side, and asks about duplicates and conflicting edits. |
| Scan token cards | Supporting | **Tokens → More → Scan token cards** reads a photo, proposes token, emblem or reminder faces, and allows typed corrections. Check the front and explicitly record the back if known, review the pending rows and add them together. |
| Find missing tokens and deliveries | Supporting | See which tokens built/building decks and intact products make that have no fitting owned card. At home, inspect token orders on the way and open the corresponding order or receipt. |
| Keep dice and counters | Supporting | **Tokens → More → Dice and counters** opens the inventory for adding, editing and removing dice and counters. A deck’s Cards tab reports coverage for the counter kinds its cards use, including generic dice or counters. |
| Estimate how many to bring | Specialized | Where the displayed list has suitable saved Forge games, see typical and maximum simultaneous token counts and any gap against the cards owned. These are estimates from the simulated games. |
| Record and redistribute packed tokens | Specialized | See a built deck’s packed token cards or the single shared record for an intact product. Under **Tokens → Packed token allocation → Review token allocation**, preview how the available cards and spares can cover built decks and intact products, then apply the permitted plan. |

Sources include the [Tokens page](../web/tokens.js), [token editing](../web/tokens-edit.js), [token scanning](../web/tokens-scan.js), [deck token needs](../web/deck-tokens.js), [allocation review](../web/token-plan.js) and [dice inventory](../web/dice.js).

## Buying, wishlists, orders and deliveries

### Deciding what to buy

| Feature | Importance | What you can do and where |
|---|---|---|
| Shopping list | Core | Open **Shopping → Cards to buy** and select up to twelve saved decks in your collection. Use **Find and buy cards** from a deck’s availability panel to start with that deck selected. Available copies count once across the selection. See which decks need each card, copies available now, copies already on the way at home and how many more to buy. |
| Review and copy | Core | Adjust quantities or leave a card off the purchase list. **Copy list** uses the selected quantities and names. When provisional box counts or excess reservations affect the result, **Check copies at home** opens a private checklist and the estimated rows stay visible for reference. |
| Cost to finish a deck | High | See the cheapest paper estimate, using nonfoil first and falling back to foil or etched when there is no nonfoil price. On a built deck, open **Collection availability** to find **Buying estimates**, compare specified printings, and check missing prices, currency and exchange rate. |
| Shared purchase queue | High | At home, review what is already queued before adding selected quantities. The queue records what the household intends to buy. A queued copy still counts as missing until ordered or acquired. Home’s collector can change its quantity, notes, printing or state, or remove it with a reason. |
| Private wishlist | Supporting | In **Wishlist**, search for a card, inspect its art, add it, choose a favourite printing, keep notes and a source or deck link, remove it and undo removal. Each signed-in person has their own list, including in a shared space. |
| Wishlist in deck building | Supporting | See which of your decks are short of a wished-for card and whether copies are available. In the editor, **Other card sources → My wishlist** shows suitable cards and keeps the wished-for printing when adding one. |
| Buy a tested change | Specialized | On an eligible saved home variant, see added cards still needed, queued copies, dated references and estimates. A home admin can review and queue one missing addition, choosing any nonfoil or a particular printing and finish. Availability depends on the saved test still matching the deck. |

[Wishlist](../web/wishlist.js) · [Private checklists](../web/upgrade-checklist.js) · [Deck estimates](../web/deck-prices.js) · [Shopping](../web/shopping.js) · [Buying stories](stories.md#e5-decide-what-to-buy)

### Check copies at home

| Feature | Importance | What you can do and where |
|---|---|---|
| Private checklist without a complete collection | Supporting | Open **More → Check copies at home** in the Library or Shopping. Shopping also offers it directly when it cannot count cards. Enter an optional deck name and one card name per physical copy, up to 200 copies. Save and resume as the same profile. |
| Checklist for a saved deck | Supporting | In an ordinary casual or Commander deck in your space, keep a separate private checklist shared across its list versions. Add names by hand, pick a card and quantity from the displayed list, or start from a proposed stand-in. Works with an empty recorded collection. |
| Decide what to look for or buy | Supporting | Mark each copy **Check at home**, **Set aside** or **Buy**. See the totals, remove copies and copy a shop list grouped by card name from the Buy rows. Mark a purchased copy Set aside when you have it. These decisions are separate from collection counts, deck reservations and the shared queue. |

The deck-linked checklist is implemented. A household trial during a physical deck change is open. Registering already-sleeved cards while leaving loose stock unchecked and transferring a copy between two partially recorded decks are follow-on proposals. [Checklist implementation](../web/upgrade-checklist.js) · [Story E5-S44](stories.md#e5-s44)

### Shop references

| Feature | Importance | What you can do and where |
|---|---|---|
| Dated shop reference | Supporting | A household queue row can record a shop, price and date checked. Read the reference alongside the card. Group queue rows **By shop** to copy the relevant names and quantities. Current retailer availability still needs checking before placing an order. Orders and queue entries can also cite private buying research. |

[Buying and deliveries](../README.md#shopping-and-deliveries) · [Research sources](../lib/purchases.py)

### Orders, products and deliveries

Home profiles can read the shared orders and receipt board. The home collector with admin access records and corrects orders, checks in deliveries and resolves follow-ups. Personal spaces have their own collection and wishlist.

| Feature | Importance | What you can do and where |
|---|---|---|
| Incoming deliveries | High | **Shopping → Orders & deliveries** lists pending and partly received orders. **Receive** opens the checking board. Expand an order for its components, picture strip, quantities and arrival checks. Relevant decks show which missing copies these orders cover. |
| Record an order | High | Start with the reviewed purchase list using **Record ordered cards…**, or open **Record an order**. Enter seller, order date and notes for a purchase already placed. Search cards and pick printings, paste lists or enter CSV for cards, tokens with face pairings, or a sealed product. Set arrival checks and select the queue rows/quantities fulfilled. Preview and save incoming copies, queue deductions and deck availability together. |
| Receipt checklist | High | **Receive delivery** shows each pending part in Pictures or List, with card art and quantities, decks that use the card and checks for the selected row or whole part. Filter to unchecked, checked or needs attention, inspect individual rows and move through the pictures. |
| Physical corrections | High | At receipt, choose **Split copies** when only some copies differ. Correct the printing, finish, condition, language or notes, or merge split copies back. For tokens check both faces, swap them or verify a blank back. Fill blank condition or language in bulk and clear checked arrival notes. |
| Whole, mixed and partial arrivals | High | Choose the parts and exact rows or copies that came, or use **Everything arrived as ordered**, confirm blank token backs or tick a part's checks together. Receive a product whole, keeping it intact or breaking it into storage. Unticked singles and tokens stay on the way. |
| Resume, review and record | High | Resume the check in the same browser/profile while the inventory revision matches. Set the arrival date, preview blockers, changed records and copies still pending, then record. Continue the outstanding delivery after a partial receipt. |
| Where these go | High | See prospective destinations while checking a delivery. After recording, see which cards and sleeves go to which deck, which decks are ready or still waiting, and where other cards are usually filed. Follow the packing link once the deck is ready. The household collector gets a dismissible notice about newly arrived deck cards on their next visit. |
| Follow-ups and history | High | Finish outstanding physical checks after receipt, with a short Undo window. Reopen a past order from history or search by a card or token name to find matching delivery contents. Eligible saved queue and order/queue changes can also be reviewed for Undo in Activity. |
| Published product contents | Supporting | Fill a product from a published MTGJSON list, review guaranteed-list extras and expected bonus cards, and add confirmation checks. Random contents and unverified physical tokens stay separate. A manual product list can also include deck sections or several named decks. |
| Order and check corrections | Supporting | **Edit order…** corrects seller, date, notes and sources. Add or withdraw arrival checks for a pending part, optionally tying one to a specific original card/token row. Correct card printing, finish or other details, token face pairings, and pending product contents, name, format or preorder status. |
| Split, cancel and remove | Supporting | Split selected physical quantities into a later shipment and choose which part(s) retain each check. Mark or unmark additional copies of already owned printings. Cancel a pending part with optional restoration of its recorded queue demand, or remove a mistaken unreceived order and restore its recorded demand. Review affected quantities and any queue restoration first. |
| Product decks and pairings | Specialized | Browse read-only decklists generated from qualifying products. Open the nine pairings available for each Beginner Box half as playable 40-card lists. Product status distinguishes ordered, preordered, owned intact, broken up and cancelled. Ordered/preordered decks are home-only. An intact product has one shared kit and packed-token record across its decks. |
| Operator order tools | Operator | The CLI can list/show/export component rows, preview and apply order, product, watchlist and receipt changes, check orders/queue for inconsistencies, attach a product to an existing order, and merge unreceived same-seller orders sent as one parcel. |

[Orders](../web/shopping-orders.js) · [Corrections](../web/shopping-order-edit.js) · [Shipment splits](../web/shopping-order-split.js) · [Order commands](../db/inv_orders.py) · [Product decks and pairings](../lib/decks/__init__.py) · [Receipt board](../web/receipts.js) · [Receipt shortcuts](../web/receipt-bulk.js) · [Receipt saving](../web/receipt-workflow.js) · [Arrival notices](../web/arrival-notices.js) · [Order and receipt stories](stories.md#e6-record-orders-and-receive-cards)

## Storage, sleeves and packing

### Sleeves & boxes

| Feature | Importance | What you can do and where |
|---|---|---|
| Accessory catalogue | High | In **Sleeves & boxes** (`#/accessories`), browse the collection’s equipment by kind. Open an item for its picture, quantity, notes, shop link and visible holders. |
| Choose sleeves and a box | High | From a building or built deck, its editor or the packing workflow, select existing kit, create an accessory in the picker, clear an assignment, or keep eligible legacy text. A building deck can have kit reserved before it has its cards. An idea acquires kit once building starts. |
| Fit, shortage and missing-kit checks | High | The picker leads with available choices that fit. Open **Other choices** to review shortages, small boxes or boxes in use. Use **Clear sleeves** or **Clear deck box** to remove the current choice. **Decks missing kit** in the catalogue shows built decks that still need sleeves or a box. |
| Record or change an accessory | Supporting | Add, edit or remove eligible rows. Record kind, name, brand, colour, quantity, optional link and notes. Add sleeve packs to the count with preset quantities. Record a box's capacity in sleeved cards. Keep a used-up design with quantity zero. If another person edits the list, review conflicting fields and reapply changes. |
| Accessory pictures | Supporting | Fetch a picture from a product or image link and review the guessed fields, or choose a photo from the device. Preview, crop, restore the whole picture, replace or remove it. The catalogue shows thumbnails and opens the full picture in detail. |
| Collection and published equipment | Supporting | The collector manages all the kit in their physical collection and can make that catalogue publicly readable. Pickers restrict what can be assigned to each deck and conceal private holder details. |
| Share or transfer a design | Supporting | Inspect **Used by**, confirm reuse of a sleeve design or move sleeves from another editable holder in one change. Multiple holders may use the same design. Plans flag selected decks with the same sleeves. |
| Intact-product kit | Supporting | Choose the home collection’s sleeves and box for the whole owned, intact product, from its deck page or the **Products kept intact** panel. Sleeve need includes all of its decks. After receipt the product page can preview and confirm **Break up** to release the cards and kit, or **Keep intact** to reserve the existing copies again. |
| Recover notes on former home accessories | Specialized | In **Help → Your original accessory notes**, the original profile can download the notes on kit it owned individually before conversion. Notes on previously shared kit stay on the item. |

[Accessory catalogue and assignment picker](../web/accessories.js) · [Pictures](../web/accessory-pictures.js) · [Product storage](../web/product-storage.js) · [Kit stories](stories.md#e8-sleeves-boxes-and-storage)

### Storage setup, filing and counts

| Feature | Importance | What you can do and where |
|---|---|---|
| Record and use a printing's location | High | Set or clear a location on an exact collection row, reuse suggested or existing locations, filter by location or missing location, and apply locations across rows. The Card list can sort printings in physical filing order. Build decks shows where to pull or return cards. **Where these go** suggests existing locations after an addition or delivery. |
| Storage map | High | In Collection tools, see physical sections in order, scaled by expected loose copies. Open a section or filing divider to search expected printings and tokens. Expand **Audit section** for the last check, its outstanding differences and whether expected contents have changed. |
| Configure a space's storage | Supporting | Open **Storage map**, then **Collection tools → Storage setup**, or start from the Card list. Add, rename, remove and reorder containers. Set capacity, sleeved storage, the physical order of sections and an optional default container for cards without a location. |
| Filing rules | Supporting | Choose name, set and collector number, card group/colour/mana value, or no particular order per container. For grouped storage, assign sections to creatures, spells, lands or tokens. Preview changes to counts, over-capacity containers, location assignments and filing suggestions before saving. |
| Current storage capacity | Supporting | The Card list shows loose playing cards, unplaced copies and over-capacity containers. The Storage map includes loose tokens in each container’s occupied places. Counts use the viewed collection’s stock and locations. |
| Audit a storage section | Supporting | A household participant or personal collector can **Count by hand**, **Scan** or **Look up cards** against the expected section. Record missing, surplus, identified extra printings and unidentified copies. Review and save the latest private audit. Unresolved differences keep the section marked **Needs review**. |
| Follow up on a storage difference | Supporting | Compare current and scanned loose counts per printing or token. Keep the current quantity or preview the owned-total change from accepting the scanned one. Unresolved rows can be reopened from Audit. Saving an audit by itself does not adjust inventory. |

[Storage setup](../web/storage-setup.js) · [Locations and capacity](../web/storage-locations.js) · [Map and audit guide](../README.md#audit-a-storage-section)

### Build decks and check the physical box

**Collection → Pack decks** (`#/assembly`) uses the collector’s own pool. **Build deck** on an eligible unbuilt deck or **More → Pack or take apart** on a built deck starts the same packing workflow. Choose **Review** on a built deck to go straight to the count. The [private card checklists](#check-copies-at-home) track prospective additions and purchases.

| Feature | Importance | What you can do and where |
|---|---|---|
| Choose decks that must exist together | Core | Pick up to 12 eligible decks, including product decks, to compare their saved lists against the same pool. Start from **Built and being built**, select individually or clear the plan. Usual opponents are grouped for quick selection. Switch between selected decks' instructions. |
| Allocate competing copies | Core | See which selected decks need the same cards, how many each gets, copies waiting or missing, and holdings elsewhere. Prioritise free copies of an eligible card for a particular deck or reset priorities to selection order. Review an intact product separately to release its cards. |
| Pull, transfer and return cards | Core | Use picture checklists for pulls, transfers, returns, basic lands and placeholders. Each transfer names the card, quantity, source deck, receiving deck and any recorded printing. Tick it after moving the copies. Confirm the build to record the box contents. |
| Resume packing | Core | Reopen Pack decks with the same profile to recover the selected decks, lists, packing choices and ticks. Each profile has a private checklist. The plan checks current allocations again before using saved progress. Tick a deck’s card checks together, clear ticks or undo a bulk action. |
| Finish the build | Core | Confirm remaining required card tasks, review box contents, sleeves and deck box, and mark the selected eligible lists built together. This records the physical sections, chosen printings, packed tokens and placeholders and reserves the cards. The intended list can still contain unassembled cards. |
| Count a deck box by hand | Core | Choose **Review** in the deck header for a focused box count, or **Count by hand** in **Collection → Pack decks** for the picture sheet. Check recorded sections, including basic lands, sideboard and physical placeholders. Tick expected quantities, enter actual counts including zero, or add identified extras. **Review count** stays in view during the focused count. **Pause count** preserves unfinished work in the same tab. |
| Act on a box discrepancy | Core | Follow a count into Collection to verify a printing and its total, or open an intended list in the editor and return. After fixing the physical box, save a matching check. In a scan review, **Preview corrected box** shows the observed physical list, changes to card reservations and token implications before saving a corrected box and check date. |
| Review the box | Core | **Packed in this box** shows main and sideboard counts, differences from the saved list, unassembled cards, placeholders, recorded printings and the last check. An older home box inferred from its Alternative list has provisional counts until it is checked. The Library can filter built decks by check date. |
| Take a built deck apart | Core | Expand **Take this deck apart** and walk through the recorded physical cards, placeholders, packed tokens, sleeves and box to return them. **Mark deck taken apart** changes the deck to building, releases the cards and kit and keeps its intended lists. |
| Scan a deck for differences | High | Choose **Scan → Audit → Deck box**, then select the deck and section. **Audit box** on a built deck starts at its main deck. Count placeholders separately and set token cards aside. **Use this count** carries a complete section into **Review box**, where each card or printing difference has a current and scanned choice. Review the combined choices and save the check or corrected box. |
| Choose the physical sideboard | High | Assemble the full main deck with the entire sideboard, no sideboard or specified quantities of individual sideboard cards. See the cards that remain intended and which are still missing or incoming. |
| Exact printings in the box | High | At a pull tile or its large view choose a set, collector number and finish, leave the choice unknown, or split copies between printings. The picker accounts for the other selected decks’ choices. Review or edit the optional record on a built deck in your collection or during a hand count. |
| Physical placeholders | Supporting | For unavailable cards choose a named, free spare or any spare card. See which card it represents and when the intended card becomes available. Finishing installs the placeholders and reserves named physical copies. Deck pages show what is standing in for what. |
| Token cards, reminders and counters | Supporting | Open the optional token and reminder sections below the required card tasks. See available, shared, incoming and missing token cards, which face to use, opponent-only needs and effects to check by hand. Counter and dice suggestions appear once for the selection, in Take-along when available. **Manage token cards** opens the full inventory on Tokens. |
| Take-along list | Supporting | For a selection of already-built decks on their built lists, tick and print an optional list of decks, boxes, sleeves, packed tokens, counters/dice and the collection’s playmats for the table. |
| Print a box label | Specialized | Open **More → Export & print → Printing and other formats → Print box label** on an eligible deck. Print the built deck’s title and colours, or a single label for an intact product and the decks in its box. |

[Packing plan](../web/assembly.js) · [Sideboard scope and box summary](../web/assembly-sections.js) · [Competing copies](../web/assembly-overlap.js) · [Saved checklist](../web/assembly-progress.js) · [Physical choices and disassembly](../web/assembly-sheets.js) · [Take-along list](../web/assembly-takealong.js) · [Box labels](../web/deck-label.js) · [Box counts](../web/assembly-boxcheck.js) · [Box corrections](../web/box-repair.js)

The PC also exposes accessory list, show, check, add, edit and remove commands, picture put/remove, product kit inspection/assignment and storage setup show/set with a preview. Deck text commands can set deck kit. These are separate entry points for maintaining the same records. [Accessory and image commands](../db/inv_accessories.py) · [Product kit commands](../db/product_kit.py) · [Storage commands](../db/storage_cli.py)

## Commander and opening-turn analysis

### Model opening turns and mana

| Feature | Importance | What you can do and where |
|---|---|---|
| Run a draw and mana check | High | Expanding **Analysis → Opening hands and land drops** loads or runs a repeatable opening-turn model against an empty table (100,000 games per setup by default). Switch between going first, going second and the multiplayer Commander setup. Inspect assumptions, sources, cards handled specially and effects the model skips. |
| Inspect opening hands and land drops | High | For each modelled setup, see kept-hand sizes and mulligans, the chance of playing lands on schedule by turn, missed land drops, and how often the deck gets stuck or floods. |
| Inspect colour and mana use | High | See access to each colour by turn, how often a spell has enough total mana but the wrong colours, mana left unspent, and the timing of the first large spell. **Spells the mana fails most** ranks the worst colour waits by card, frequency and average duration. |
| Take a play sheet to the table | Supporting | From the deck menu, print the shown list, stand-in mappings and play guide, or download a dated HTML copy to read offline. The Commander version includes its pregame bracket and combo details when loaded. |
| Calculate draw odds | Supporting | In **Analysis → Chance to draw**, select card names, all lands or a builder-defined category, choose a turn from 1 to 20 and play or draw. See the exact chance of finding any selected card, or both when selecting two names. The calculation uses the opening seven and normal draws. |
| Check commander timing | Specialized | See each commander’s earliest affordable first cast by turn and average, including games where it never became affordable. |

Sources include the [deck tabs](../web/deck.js), [play guide](../web/guide.js), [play sheet](../web/deck-tools.js), [draw odds](../web/stats.js), [practice model results](../web/practice.js) and [Commander timing and colour waits](../web/practice-insights.js).

### Build for a Commander night

| Feature | Importance | What you can do and where |
|---|---|---|
| Check Commander legality | Core | In **Analysis → At the Commander table → Review rules** and in editor checks, see size including commanders, copy-limit exceptions, commander eligibility, valid pairs, colour identity, supported deck-construction and companion checks, and Commander bans. Draft warnings identify offending cards and allow a save for further work. |
| Review bracket and pregame disclosures | High | Choose **Pregame disclosures** at the top of **Analysis** to open **What opponents will face** for Game Changers, mass land denial, extra turns, tutors and known combos. **At the Commander table** shows the declared target and detected floor, with a qualification when evidence is incomplete or out of date. Home viewers can compare the deck with the saved venue aim, bracket range and house rules. **Sources and limits** opens the data dates and official tutor guidance. |
| Inspect complete combos | High | In Analysis or on a printed play sheet, see fully held Commander Spellbook two- and three-card combos, including commander-specific pieces. See what each produces, any payoff it needs and which two-card combos affect the counted minimum. Three-card matches are disclosed separately. |
| Find an owned card for a role | High | The editor can find free cards in the commander's colours. In **Analysis**, compare actual role counts with sourced Commander template targets and open the free cards that could fill a short role. Inventory access controls these suggestions. |
| Check answers to opposing threats | High | **Analysis → What it can answer** groups interaction against creatures, artifacts, enchantments, planeswalkers, nonland permanents, graveyards and spells on the stack. Expand card names, targeted or mass effects and their speed. Unchecked kinds and measured gaps are labelled. |
| Find commanders the collection supports | Supporting | From **Decks → More → Find a deck to build → Find commanders**, rank singles and eligible pairs by cards free now and on the way. Inspect shortages, roles and lands before choosing a commander. The same ranking is available from **Build from my cards** in the editor or **Explore collection** in a read-only collection. |
| Find common cards for a commander | Supporting | **Cards → See EDHREC ideas** shows cards with inclusion rates, source date and, where permitted, availability and estimated prices. Filter by deck membership or availability and choose a budget, expensive, bracket or theme page when available. Consider a card through the editor, or use the editor's EDHREC finder for a new or changed commander or pair. |
| Review possible cuts | Supporting | **Review cuts** on an eligible Commander list or draft brings together cached EDHREC inclusion, role surpluses and qualifying Forge evidence. Review a named card, move it to Considering in an editable draft, or inspect a free replacement to test. |
| Find combos one card away | Supporting | **Analysis → One card away** lists legal missing pieces in colour identity, their effects, price estimates and potential bracket changes. Inventory readers see free, incoming, held or needed copies. An editor of the Planned list can consider a piece. |
| See bracket effects while adding cards | Supporting | Game Changer marks appear on eligible Commander editor suggestions, including the finder, EDHREC and wishlist ideas and Considering. When the previous check supports it, a mark explains that adding the card would push the count above target. |
| Find cuts to meet a bracket target | Specialized | If the counted minimum exceeds the target, inspect the smallest applicable cut options, including choices between Game Changers. Eligible editors can inspect free replacements, see which reintroduce the problem and prepare a legal swap for testing. |
| See official changes that affect decks | Specialized | Expand **Game Changer and ban changes** below the Decks filters. Its summary counts affected decks, and its details show the changed cards and data dates. Deck checks also flag data or bracket rules older than a known Wizards announcement. |

Sources include [commander candidates](../web/commander-candidates.js), [EDHREC ideas](../web/deck-edhrec.js), [cut evidence](../web/deck-cuts.js), [Commander checks and disclosures](../web/commander-readiness.js), [bracket fixes](../web/bracket-fixes.js), [answers](../web/deck-answers.js), [near combos](../web/deck-near-combos.js), [official changes](../web/library-official.js) and [night settings](../web/commander-night.js).

## Simulations and deck experiments

Open a saved deck and choose **Test** in the deck header. It opens the benchmark in **Deck tests**. A first deck can play Forge’s standard outside opponents even in an empty collection. A run requires permission, locally installed software and the opponent data it uses. Saved results follow the visibility of every participating deck. [Deck page](../web/deck.js) · [Simulation permissions](../lib/api/simulations.py)

### Outside opponents and saved results

| Feature | Importance | What you can do and where |
|---|---|---|
| Standard outside test | High | Choose **Test** in the deck header to open **Forge gauntlet**. Select the games per opponent and check the planned count and estimated time. **Start Forge gauntlet** uses the standard sample of 20 Commander or 24 constructed opponents when the catalogue provides them. Commander plays head-to-head here. |
| Read an outside test | High | Read the overall result first. Open **Results by group and opponent** for ahead/even/behind/unsettled counts, groups by colour, style and tier, and individual opponents hardest first. |
| Track outside tests across edits | High | See the previous score after a change. Compare both lists on shared opponents, inspect which opponents moved, and open a timeline of up to eight tested earlier lists with additions and cuts. Open **Earlier outside tests** for the original standard or custom sample, tested cards where captured, engine and individual matchup results. The multi-list walkthrough still needs a deck with enough genuine history. |
| Browse saved head-to-head results | High | In **Deck tests → Saved one-on-one matchups**, open earlier Forge duels involving this deck and an opponent visible to you. Each result identifies the tested lists. |
| Inspect one matchup | High | Read the verdict, confidence range and age, wins and draws, going first versus second, game length, timeouts, pilot limitations and run details. |
| Spot tested decks in the library | Supporting | For either format, inspect a deck’s benchmark against the standard outside opponents. Earlier-list and partial results are labelled. Open Analysis for the evidence behind it. |
| Simulated card performance | Supporting | Read how often a card was drawn, cast, stuck in hand or in hand by turn three, the average casting turn and the win-rate split. Browse one matchup or a deck’s pooled results, see limited evidence and inspect stuck/never-cast cards. On eligible never-cast spells, review free replacements from the visible pool and start a swap test. |
| Simulated development | Supporting | On a deck, see observed lands in play and cards drawn through rounds 1–10, with medians, ranges and counts of usable games for each round. |

[Deck samples and histories](../web/gauntlet.js) · [Matchup results](../web/matchups-results.js) · [Card and round evidence](../web/matchups-cards.js)

### Changes, precons and other simulators

| Feature | Importance | What you can do and where |
|---|---|---|
| Test a draft change | High | **Test a proposed change** opens the editor. **Test this change** compares a saved list with an eligible same-size edit before saving. Forge plays both lists on the same games against the standard outside opponents. |
| Read and act on a change test | High | On **Test of a change**, see additions and cuts, the difference in win rate and its range, unchanged outcomes and differences by opponent. Apply the tested list in the editor for review. Historical tests retain their original opponents. |
| Test a precon before buying | Supporting | From New deck, choose **Use a published precon list** and save the idea. Choose **Test** in the deck header to test it. An older saved trial keeps its list and results. Its collector can choose **Keep as a deck idea** to include it in buying and packing decisions. |
| Simulate a four-player Commander pod | Specialized | From a Commander deck’s **Deck tests → Four-player and XMage tests**, choose four distinct saved lists, or the selected deck and a published three-precon lineup. **Check this pod** reviews the lists, rotated seats, outstanding games and time estimate before opening Start. |
| Read and resume simulated pods | Specialized | Open a saved pod to review win shares, ranges against an equal 25% share, draws, excluded clock stops, incomplete games and the exact lists. Published-precon runs add source links and the selected deck’s results by seat. Stop and later check/play the remaining games. Live qualification of the published-precon lineup remains open. |
| Cross-check with another simulator | Specialized | From **Deck tests**, expand **Four-player and XMage tests** or **XMage cross-check** and **Open simulator checks**. Choose a saved opponent and games per engine. Run Forge and XMage on the frozen 1v1 lists and see separate ranges, unfinished outcomes, unsupported lists and disagreement. The installed XMage bridge still needs qualification. |

[Change tests](../web/variant.js) · [Published-list starter](../web/editor-import.js) · [Forge pods](../web/forge-pods.js) · [Independent simulator](cross-simulator.md) · [Outstanding checks](../../TODO.md)

### Run controls and operator tools

| Feature | Importance | What you can do and where |
|---|---|---|
| Monitor and stop runs | High | Open **Active and unfinished runs** in Deck tests or the top-bar run activity indicator for progress and waiting work. A viewer with stop permission can stop the run and keep completed games. Admins can also stop hidden work through an anonymous control. |
| Recover interrupted work | High | The starter can review an interrupted supported test and resume it when its saved inputs still qualify, or dismiss the offer. Resuming uses existing checkpoints. |
| Control who can run and how much CPU to use | Operator | In Administration, an admin can allow only admins, allow anyone or pause new simulations, and cap workers across web and CLI runs. Disabled run controls explain the policy. Reading results and modelling opening hands remain available. A member request/approval queue is deferred. |
| Use the Forge CLI | Operator | Inspect readiness, saved results, card figures and AI limitations. Play a duel, test a change or run an outside sample. Inspect occupied worker slots and the shared warm pool. |
| Build the outside opponent catalogue | Operator | CLI operators build, refresh or preview screened EDHREC, MTGJSON and bundled Forge opponent lists. Inspect list changes and sample impact, list/show opponents, save deterministic filtered samples, estimate/play one and group the saved results. |
| Read one simulated game turn by turn | Operator | CLI only. Replay a supported saved game by number or select a loss, longest game or timeout. Read land plays, casts, combat, life and available end hands alongside saved/replayed outcomes, in text or JSON. Requires a compatible installed engine. |
| Test a size change or an unchanged list | Operator | CLI operators can compare independently sampled legal lists of different sizes or run a paired control on unchanged cards. These experiments have separate results. |
| Run an independent simulator from the CLI | Operator | Preview frozen inputs, run a matchup or bounded swap in both engines, select one diagnostic engine, and list/read saved receipts. Separate tools build and qualify the optional bridge. |
| Maintain Forge evidence and AI configuration | Operator | Operator tools inspect pilots and decision logs, manage card-script overrides, replay stale matchups under a new engine, stage results, compare seeded builds, check card logging and warm workers, sample fresh/warm replays and qualify an upgrade. |
| Run controlled and overnight experiments | Operator | Operators can plan experiments against a control, select arms and generate reports separately from ordinary results. The Windows trial harness can prepare, budget, preflight, supervise, resume, monitor and report a larger overnight run. |

[Activity indicator](../web/runs-pill.js) · [Recovery](run-recovery.md) · [Run policy](../lib/api/simulations.py) · [Forge command catalogue](../lib/forge/cli.py) · [Gauntlet commands](../lib/forge/cli_gauntlet.py) · [Independent simulator setup](cross-simulator.md) · [Overnight trial harness](../forge-trial/overnight.py)

## Navigation, card reference, accounts and administration

### Getting around, profiles and help

| Feature | Importance | What you can do and where |
|---|---|---|
| Navigate on a phone, tablet or desktop | Core | Use the top navigation on wider screens and bottom tabs on smaller ones. **More** groups destinations by task, filtered for the viewer. The avatar holds personal controls. Child pages have a way back, many views have a direct address, and Back restores the reading position or dismisses a sheet. |
| Keyboard and assistive navigation | High | **Skip to content**, visible keyboard focus, dialog focus return, arrow-key navigation, screen-reader status messages, reduced-motion support and layouts for enlarged text help people use the same controls. Open **Keyboard shortcuts** or press **?** for the current page. Single-character shortcuts can be turned off per profile on this browser. |
| Recover after a connection or page failure | High | Startup can retry. A configured wake gate can wake the PC and return the visitor to their page. Browser failures can supply a short reference to keep for the operator. |
| Choose or switch person | Supporting | At home, **Who are you?** lists the home profiles, puts the last one used first and opens Decks for the chosen person. **Switch person** is in the profile menu. The shared-device chooser returns after more than 30 minutes in the background. |
| Remember this device | Supporting | Turn **This is my device** on or off in the home account menu. A remembered device opens as that person and keeps the choice while away. |
| Sign in from outside home | Supporting | Sign in using a configured email through Cloudflare Access. The login selects the profile. People with their own separate space use that sign-in even on the home Wi-Fi. |
| Home Screen launch | Supporting | Use the browser's **Add to Home Screen** on a phone or iPad to open Deck Lab like an app. Reading deck and collection data requires the server. |
| Appearance | Supporting | Choose **Auto**, **Light** or **Dark** in the avatar menu. The theme follows the profile across devices. **Reload Deck Lab** refreshes the current page. |
| Terminology and first use | Supporting | **More → Help** explains Idea/Building/Built, the saved list, proposed edits, older Alternative lists, the packing record and placeholders, checking physical copies, availability and simulation. Links open the relevant task. An empty library or collection offers routes to add the first deck or cards. |
| Status while doing other things | Supporting | The Shopping badge counts deliveries still due. The household collector can open the relevant decks from a **Cards arrived** notice, dismiss it and undo the dismissal. The run indicator opens active simulations. Version, database and card-data warnings appear when relevant, with technical detail and related admin links restricted by role. |
| Notice a save on another device | Supporting | A deck page, editor or Collection can show **Saved on another device** with **Reload**. Open edits are preserved while the person decides how to proceed. |

[Shell and navigation](../web/shell.js) · [Startup and profiles](../web/app.js) · [App manifest](../web/manifest.webmanifest) · [Keyboard help](../web/keyboard-help.js) · [Help](../web/settings.js) · [Arrival notices](../web/arrival-notices.js) · [Other-device changes](../web/changes.js) · [Status warnings](../web/version.js) · [Error references](../web/error-references.js)

### Find and inspect a card from anywhere

| Feature | Importance | What you can do and where |
|---|---|---|
| Global search | Core | Type in **Search decks and cards**, tap the search icon on a phone, or press **/**. Visible deck titles come first. If the card catalogue is unavailable, deck matches stay usable and **Retry card search** appears below them. Use **See all** for a longer result set. In the editor, **/** finds a card to add. |
| Read the card or look up a ruling | High | **Rules** opens card text and mana symbols on a phone. On a wide screen they appear beside the picture. **Rulings** is just below the text when available. **Card links** contains Scryfall and, in Commander contexts, EDHREC. |
| Find your copies and the decks using them | High | Expand **Your copies** or the named space's copies to see recorded printings, finishes, quantities and locations. The viewer can show which decks hold or want the card and how many copies are free. Inventory and deck visibility control the detail. |
| Search result availability | Supporting | A collection match shows recorded availability and deck use, so you can distinguish free copies from copies held in decks before opening the result. |
| Browse card art | Supporting | Open a linked card name or picture from its current list. Swipe, use Previous/Next, or use the arrow keys, Home and End. **Flip** shows a second printed face when available. Closing returns to the list. Supported deck rows also offer a quick pointer preview. |
| Link to a particular card | Supporting | **Card links → Card link** opens a direct Deck Lab address for the card, including the displayed set and collector number when known. A recipient's access still controls their copy and location details. |
| Look up Commander interactions | Supporting | The viewer can flag a Game Changer and list known two-card combos, partners, commander requirements, results, bracket floors and whether a payoff is needed. It credits and links to the Commander Spellbook source when available. |
| Choose a printing and finish | Supporting | Wherever an action needs a printing, the shared picker shows artwork, set, collector number, available finishes and recorded copies. Owned and cheaper candidates surface first when the list is capped. Use **Find printing** with a set code and collector number to reach another edition. The calling workflow can also offer an unspecified printing. |

[Global search](../web/global-search.js) · [Card viewer](../web/card-viewer.js) · [Card addresses, copies and references](../web/card-viewer-details.js) · [Printing picker](../web/cards-ui.js) · [Quick preview](../web/deck.js)

### Sharing, personal spaces and changes

| Feature | Importance | What you can do and where |
|---|---|---|
| Home and personal spaces | Core | One account manages the household’s physical pool, decks and kit. A member with a separate space uses their own decks, cards, tokens, historical game records, accessories and wishlist. Each collector edits the physical records in their own space. Every collector packs and makes a shopping list from their own pool. Household orders, receipts and the purchase queue stay in home. |
| Visibility within a shared record | High | Public decklists, write-ups and eligible history can be read independently of inventory counts. Hidden decks in games, holdings and accessory assignments are anonymized. The roster filters people by visibility. Settings and wishlists remain personal, and admin status grants no right to open another space's private items. |
| Public or Private by category | Supporting | **Who sees what** has separate switches for a space's collection and tokens, decks and write-ups, Game history, and each collection’s accessory records and pictures. The collector controls their collection’s switches. Owners can revoke access for future reads and downloads. Opponent-specific sideboard plans stay private. Public allows reading by signed-in profiles and trusted home-network visitors, including before profile selection. |
| Preview sharing | Supporting | Before **Make public**, see the audience and the number of records or pictures involved. The decks preview also flags write-ups mentioning purchases. If counts are unavailable, the choice to proceed without the preview is explicit. |
| Browse the change history | Supporting | **More → Changes & undo** lists visible changes by day with their actor, time, source and reason. Open **Filter changes** to narrow by person or kind and **Affected records** to see a multi-record change. Load older changes or follow a card, deck or order link. Admins can also see system changes. |
| Review and save an undo | Supporting | **Review undo** checks current eligibility and shows what would be restored or removed. Supported records include collection and token additions, removals and corrections, qualifying multi-row changes, whole imports, eligible past trades and receipts, purchase-queue edits and eligible order-plus-queue changes, own wishlist changes, accessory details, quantity, kind, crop and eligible photo or product-kit changes. Ownership, later changes and current use can prevent reversal. Saving records a new change. |
| Download past games and sideboard plans | Specialized | **More → Help → Game history** exports historical duels, Commander pods and eligible opponent-specific sideboard plans as JSON. **Who are you?** has a public download on the trusted home network. The current permissions determine which lists, notes and labels are included. |

[Sharing controls](../web/visibility.js) · [Permissions](../lib/permissions.py) · [Member tools](../web/member-tools.js) · [Personal copy](../lib/api/space_download.py) · [Activity](../web/activity.js) · [Historical game downloads](../README.md#download-game-history) · [Undo support](../README.md#activity) · [Order and queue Undo](../web/activity-undo-order-queue.js) · [Product kit Undo](../web/activity-undo-product-kit.js)

### Administration in the browser

| Feature | Importance | What you can do and where |
|---|---|---|
| Simulation policy and workers | Operator | In **Administration → Decks & simulations**, an admin chooses **Only admins**, **Anyone** or **Paused** and sets how many Forge workers may run at once. Saved results remain readable according to deck visibility. |
| Commander night | Operator | A home admin records the usual night, venue, bracket aim and published range, house rules and last-checked date. Home Commander deck pages compare their declared target with those notes. |
| Pricing settings | Operator | In **Buying**, a home admin chooses the estimate currency, enabled price-check shops and listing restrictions for minimum condition and English-only comparisons. The page shows where the active settings come from. |
| Set up members | Operator | In **Members & visits**, a home admin can review and add a personal-space member or replace a member email. The operator separately updates the Cloudflare Access policy and checks sign-in. |
| Visit history | Operator | Admins see first/last use, home or remote access, active days, recently opened pages and most-opened pages with counts. |
| Version and update status | Operator | In **Service & data**, inspect the running build, check for updates, see release information when available and tell when the page or server needs reloading or restarting. The page also reports card data and price provenance. |
| Restart the server | Operator | A home admin can review restart availability, see a warning for busy work, explicitly restart and reload once the service returns. Local code changes can block the restart. |
| Database maintenance history | Operator | See recorded backup, export, integrity-check and restore-check results, their last success, recent runs and whether a check is overdue. **Refresh history** reads the records. |
| Reference facts to review | Operator | **Service & data** identifies hand-maintained facts due for a review, such as Commander bracket rules, mana-source benchmarks and assumptions about the EDHREC page layout. An official change can trigger a review ahead of its normal interval. |
| Downloaded source health | Operator | Inspect the last successful fetch and last failure for card data, exchange rates, rulings, Commander Spellbook, MTGJSON, EDHREC and the simulation catalogue. |
| Page-error references | Operator | A home admin can look up reported browser failures by reference, time, page kind and error type. |

[Administration panels](../web/settings.js) · [Reference facts](../lib/api/reference_facts.py) · [Member setup](../web/settings-members.js) · [Pricing](../web/settings-pricing.js) · [Commander night](../web/commander-night.js) · [Restart and releases](../web/settings-restart.js) · [Operational records](../web/settings-observability.js)

## Self-hosting and operator tools

### Running and maintaining a Deck Lab server

These features belong to the person running the server. Most only appear at a terminal or when the installation needs attention.

| Feature | Importance | What you can do and where |
|---|---|---|
| Install and configure a household | Operator | Follow the manual setup for Python, PostgreSQL, the local configuration, home profiles, personal spaces and card data. Choose the listening address, port, time zone and optional components. The example configurations and private records repository let a self-hoster supply their own details and research. |
| Start and stop the server | Operator | Run in a terminal or use the Deck Lab launcher. On Windows and Linux, `homenet` installs, starts, gracefully stops, restarts or removes a background service. Windows can start it at logon. Linux can start it through a systemd user service. macOS supports foreground use, with operator-managed jobs if desired. |
| Recover after a server crash | Operator | Windows' optional watchdog retries unexpected exits and respects an intentional stop. Linux's service manager restarts after errors. Both limit failed restarts. |
| Reach it on the home network | Operator | Open the server on the PC or from a phone, tablet or laptop. The home listener checks the requesting network and offers home profiles. The Windows network setup helper configures local network access. |
| Sign in remotely | Operator | An optional Cloudflare Tunnel and Access sign-in identify configured members by email alias. The server runs the tunnel, verifies the login and applies the profile's permissions. Remote access requires explicit roles. The off-page Worker can explain an unavailable server and offer a retry. |
| Run trusted local scripts | Operator | The HTTP API supports same-machine script requests on the home listener. Linux checks the connecting account. Other supported platforms can require a configured script secret. The direct database CLI is a separate operator interface. |
| Wake on demand | Operator | An optional always-on network storage (NAS) device runs a gate that wakes the PC by Wake-on-LAN, shows progress, opens the requested page when ready and offers retry on timeout. Remote requests can use the Worker and a separate authenticated wake tunnel. |
| Keep a session or job awake | Operator | On supported systems the server holds the PC awake for active use, data updates and runs. Nightly jobs and simulation commands can also hold it awake. Idle polling lets the PC sleep again. The server reconnects its tunnel after waking. |
| Check setup and network health | Operator | `decklab.doctor` reports core checks and suggested fixes plus optional Forge, Java, OCR, time-zone and backup checks. `homenet status` diagnoses the service, local addresses, network/firewall, tunnel and its version, sign-in configuration, and applicable sleep/wake issues. |
| Check a whole installation | Operator | `decklab.smoke` exercises database roles, backup tools, card data, network sources, the app and API on a temporary server, service state, time zone, keep-awake support, OCR and an optional real Forge game. Offline, no-Forge and no-server options narrow the check. |
| Run with interrupted dependencies | Operator | The server reports database outages and pending migrations, offers retries and uses cached reads where supported. It rechecks database health and syncs configured profiles when PostgreSQL becomes available. Locally cached card/reference data can serve through source outages. There is no general offline copy of the site when the server is off. |
| Diagnose errors and alerts | Operator | Read rotating local logs for server requests, errors, watchdog and database jobs. Browser and server errors can supply a reference for troubleshooting. An optional external monitor receives bounded nightly results and watchdog failure alerts. |
| Update a Git installation | Operator | On Windows/Linux, preview or apply a clean fast-forward on the main or stable-release channel. The updater checks for active work, handles changed Python packages, backs up before migrations, updates a configured Forge installation, restarts as needed, and runs the smoke check. macOS documents a manual update sequence. |
| Package and identify a release | Operator | Build a reproducible zip from tracked files with a checksum, version, source fingerprints and migration manifest. The release workflow drafts notes and a release on a version tag. A zip install can report its version and check for a newer published release. The tracker lists publication, a zip-install updater, one-step installers and browser-led first-run setup as remaining work. |

Sources include the [self-hosting guide](../../SELF-HOSTING.md), [network and identity rules](../../SECURITY.md), [wake gate](../wakegate/README.md), [server management commands](../lib/homenet/__init__.py), [update command](../update.py), [smoke check](../smoke.py) and [release follow-up](../../TODO.md#deck-lab-running-it).

### Database care and account maintenance

| Feature | Importance | What you can do and where |
|---|---|---|
| Create and migrate the database | Operator | `db setup` creates separate owner, application and read-only roles, applies migrations and copies profiles. `migrate` applies pending migrations and `sync-profiles` reconciles the configured roster. |
| Inspect the database | Operator | `db status` reports schema versions, pending migrations, inventory and personal-state counts, backups, checks, warnings and disk usage. `db sql` runs read-only queries with table or CSV output. |
| Attribute changes and review visits | Operator | Audited operations store who changed which rows, when and why. CLI data writes can name the actor. List commands for potentially private records provide relay notices. `db visits` reports per-profile usage and page visits for a chosen date window. |
| Preview and protect data edits | Operator | Supported write commands preview changes, compare an expected revision/hash or receipt token and save an operation together. Removal and cancellation operations record reasons. Each deck’s next availability read includes the committed change. |
| Back up and prune | Operator | `db backup` stages a PostgreSQL dump locally and can copy it to another disk or NAS. `prune` applies daily/weekly retention. Optional age encryption protects outbound copies and supports decrypting them for restore. |
| Verify or restore data | Operator | `restore-check` tries the latest backup in a scratch database. `digest` produces or compares row counts and content hashes. `restore` can verify a dump before replacing a database and applying pending migrations. The move guide uses these tools to switch PCs or operating systems. |
| Export readable data | Operator | `db export` writes a versioned, readable database export to a separate Git repository and can push it. An optional home-only export excludes other spaces and designated private records. `db inventory export` writes a snapshot of cards, tokens, imports, orders, queue, products, decks and accessories in their file formats for inspection. |
| Check integrity | Operator | `db check` checks accessories, tokens, orders and queue, deck availability and revisions, audit links, and an export/read-back comparison. `--history` shows past results and warnings. |
| Schedule overnight work | Operator | `db nightly` backs up, prunes dumps and old visits, exports, checks integrity, periodically verifies restoration and snapshots enabled shops. It reports stale sources and disk pressure. An optional warning flags unusually large table-count drops. `db schedule` installs/removes/inspects the nightly task or timer, previews systemd units and prints a Linux wake-timer setup. |
| Export or remove a departing member | Operator | `db space export` writes a scoped copy of the member’s collection, tokens, dice, storage and stock checks, original imports and current or retired decks. `space remove` previews or applies deletion against a verified export, preserves the other side of shared historical games and identifies follow-up configuration changes. `space recover` reconciles an interrupted removal. |
| Report visibility | Operator | `db visibility list` reports Public/Private switches. `visibility set` can change a home switch. Members control their own switches on the page. |

Sources include the [database command registry](../db/__main__.py), [backup and export privacy options](backup-privacy.md), [nightly job](../db/nightly.py), [member departure reference](../README.md#member-export-and-departure) and [visibility commands](../db/visibility_cli.py).

### Working with the collection from the command line

The `db` commands below run as `python -m decklab.db`. The companion modules live under `decklab.lib`. These are also useful entry points for capabilities described in the player sections above.

| Feature | Importance | What you can do and where |
|---|---|---|
| Collection records | Operator | `db collection` lists a space as CSV, lists storage locations, merges files while retaining raw imports, edits rows, applies a reviewed replacement file, and finds/adds precons or Secret Lair drops. |
| Deck files and history | Operator | `db deck` lists or shows decks, pulls a deck text to a file, pushes an edited text, creates or deletes a deck, and reads its history or a particular revision, including any archived list, table and notes. |
| Tokens, dice, storage and kit | Operator | `db tokens` lists/checks/adds/edits/removes token records. `db dice` manages owned dice and counters. `db storage` shows or replaces a space's containers, capacities and sections. `db accessories` lists, shows, checks and changes kit. `db image` adds/replaces or removes accessory photos. |
| Purchase queue and private wants | Operator | `db watchlist` lists, adds, changes, removes or applies CSV edits to the shared purchase queue. `db wishlist` lists, adds, updates or removes a profile's private entries. |
| Orders, products and delivery | Operator | `db order` lists, inspects, adds, corrects, splits, cancels, removes or merges orders/components, manages arrival checks and marks extra copies. `db product` adds or corrects a product, keeps it intact or breaks it up, and reads/sets its kit and packed tokens. `db receive` previews and records deliveries. |
| Card data and photographs | Operator | `cards update/show/search` refreshes and searches the Scryfall index or describes a card. Updates also refresh related rulings, combos, official-list checks and exchange-rate information. `scan` reads images or OCR text, ranks printing matches and checks recognition-engine availability. |
| Deck, pool and kit reports | Operator | `stats`, `pool` and `tokens` report deck composition, available/needed copies, and physical tokens to bring. `edhrec`, `combos near` and `precons coverage` give Commander ideas, one-card-away combinations and published lists covered by a space's free cards. `purchases`, `accessories` and `tokens` can independently check their records. |
| Shop checks | Operator | `shops lookup` checks one card at a shop. `snapshot` refreshes saved quotes for queued names. The `show` command puts the queue beside the saved quotes. |
| Practice, Forge and engine diagnostics | Operator | `goldfish` runs practice simulations. `forge` covers matchups, variants, outside opponents, stored results, card-level figures, one-game transcripts, seeded replay and worker capacity. Its operator commands also handle pilots, overrides, experiments, logs, staged results and engine/upgrade/soak checks. `crosscheck` prepares, plans, plays and reads independent simulator results. `decklab.xmage` builds or describes the optional bridge. |

Sources include the [inventory command modules](../db/), [command-line reference](../README.md#command-line-helpers), [shop commands](../lib/shops/__init__.py), [Forge command registry](../lib/forge/cli.py) and [cross-check commands](../lib/crosscheck/__main__.py).

### Restricted and development-only facilities

| Feature | Importance | What you can do and where |
|---|---|---|
| Recover a collection batch receipt (conditional API) | Development | A default-off setting permits a verified tunnel user to check the status of one exact owned batch and recover its original committed receipt. It requires compatible database support and has no ordinary browser entry point. |
| Resumable collection batch backend (development) | Development | The repository has transaction, draft, review and immutable receipt logic, candidate schema, an owner-only command to pause/enable an existing compatible policy, and isolated proofs. Normal startup installs no batch schema. The app exposes no batch write route or general collection-batch save/resume workflow. |
| Test and qualify changes (maintainer tools) | Development | Fixture and disposable PostgreSQL suites, Windows/Linux CI, Linux service checks, headless visual/interaction reviews, macOS Safari Simulator walkthroughs, release and public-repo audits, and isolated Forge/XMage experiments are maintenance workflows. They add no page for a household player. |

Sources include the [conditional receipt contract](collection-batch-receipt-runtime.md), [owner transition tool](collection-batch-owner-tool.md), [batch backend scope](dormant-collection-backend-release.md), [route dispatcher](../lib/feature_routes.py), [test reference](../README.md#tests) and [Safari walkthroughs](../safari/README.md).

## Coverage and limits

The unit here is a task or decision someone can recognise. For example, **scan a printing and review it before adding it** is one workflow even though it has multiple buttons, API calls and commands. A feature available from several pages can have several entry points. Details about home, personal spaces, admin access, local devices, optional data and engines appear alongside the affected feature. This is an inventory of the checked-out public code. Household usage frequency, ease of use on a real phone, and the configuration of a particular installation require different evidence. [Household walkthrough](feature-focus-review-2026-11-22.md#household-acceptance) · [Outstanding checks](../../TODO.md#now)

The design register tracks built, partial, missing and declined stories across 11 areas. A story can describe a safeguard, a verification task, or several controls. Some implemented stories remain partial while a device or live-engine check is outstanding. [Story register and definitions](stories.md#summary)

The six missing stories cover a household purchase-request and approval flow, making a single deck public independently, a Windows installer, an updater for installations made from release archives, a browser-based first-run setup form, and an all-in-one Linux installer. The private Pokémon full-art inventory and wishlist are maintained separately from the Magic app. Developer fixtures, screenshot suites and experimental builds are additional repository work and have no ordinary product menu. [Open work](../../TODO.md) · [Design scope](README.md#out-of-scope) · [Developer checks](../README.md#tests)
