# Deck Lab user stories

Part of the design set: [README](README.md) (method and index), [personas](personas.md), [journeys](journeys.md), stories (this file) and [gap analysis](gap-analysis.md). Written 2026-10-13; every story was rechecked against the code and rewritten in the format below on 2026-10-19.

## How to read this file

Each story says who needs something, what they want and why:

> As a *persona*, I want *something*, so that *a reason*.

Its acceptance criteria use Given / When / Then: the starting state, the action, and what must then be true. They describe the behaviour wanted now, including the private-by-default rules (AGENTS.md, "Spaces"). A story counts as built only when every criterion holds in the code.

Each story's first line gives:

- **Persona**: from [personas.md](personas.md). Matt, User1, the space members (User2, User3, User4), User5 (`user5`, the first real member, whose setup is the template for every member: [member-template.md](member-template.md)), Claude Code (the command-line operator), the Self-hoster (someone outside the household running their own Deck Lab), and two outside roles: the Commander table (strangers at the shop's pods) and the tournament grinder (an anti-persona, for things deliberately not wanted).
- **Priority** (MoSCoW): `must`, `should`, `could`, or `wont` (not wanted, kept as a recorded decision).
- **Size**: `S` (a day or so), `M` (a few days), `L` (a week or more), `XL` (too big for one story; should be split).
- **Status**:
  - `built`: every acceptance criterion is met in the code.
  - `partial`: some criteria are met; the Gap says which aren't.
  - `missing`: none of the criteria is met.
  - `not_wanted`: left out by decision (always priority `wont`).

Under the criteria, each story may have:

- **Decided (Matt, date):** a decision still in force that the criteria alone don't show, such as why a story isn't wanted.
- **Now:** at most three lines on the current state, with a date and a link to its [HISTORY.md](../HISTORY.md) entry. The history of how a story got there is in HISTORY.md and git, not here.
- **Evidence:** the files and the functions, routes or tests that meet the criteria, never line numbers.
- **Gap:** for a partial or missing story, what isn't met yet.
- **Review note:** an unresolved story-quality issue, in one line.

Story numbers have gaps: ids are kept stable and never reused, and stories merged or dropped leave their numbers unused (E2-S04 was folded into E2-S22 and E5-S13 into E6-S01 on 2026-10-19). Pokémon isn't part of Deck Lab and has no stories.

## Summary

| Epic | Stories | Built | Partial | Missing | Not wanted |
|---|---:|---:|---:|---:|---:|
| [E1: Find, plan and choose decks](#e1-find-plan-and-choose-decks) | 21 | 21 | 0 | 0 | 0 |
| [E2: Build and edit a deck](#e2-build-and-edit-a-deck) | 29 | 26 | 2 | 0 | 1 |
| [E3: Test a deck](#e3-test-a-deck) | 46 | 42 | 4 | 0 | 0 |
| [E4: Get ready, play and learn](#e4-get-ready-play-and-learn) | 31 | 26 | 2 | 0 | 3 |
| [E5: Decide what to buy](#e5-decide-what-to-buy) | 42 | 38 | 1 | 1 | 2 |
| [E6: Record orders and receive cards](#e6-record-orders-and-receive-cards) | 26 | 24 | 0 | 0 | 2 |
| [E7: Keep the collection accurate](#e7-keep-the-collection-accurate) | 38 | 37 | 1 | 0 | 0 |
| [E8: Sleeves, boxes and storage](#e8-sleeves-boxes-and-storage) | 24 | 22 | 0 | 0 | 2 |
| [E9: Commander nights](#e9-commander-nights) | 35 | 32 | 2 | 0 | 1 |
| [E10: Members, access and privacy](#e10-members-access-and-privacy) | 38 | 34 | 1 | 1 | 2 |
| [E11: Run and trust the system](#e11-run-and-trust-the-system) | 88 | 70 | 10 | 4 | 4 |
| **Total** | **418** | **372** | **23** | **6** | **17** |

Generated from the story headers by `python scripts/audit_stories.py --write`; the lint workflow fails when this table or the design [README](README.md)'s epic table and totals disagree with them (`--check`). How each story got to its status is in its **Now** line and [HISTORY.md](../HISTORY.md).

---

## E1: Find, plan and choose decks

How Matt and User1 (and, more lightly, User2, User3, User4 and User5) find a deck in the library (#/library), choose its picture, open its deck page (#/deck) to see whether it can be built and how to play it, rename or retire it, and pick what to play tonight. Each viewer's library holds their own space's decks, plus any another space has made public. A plain "Deck Lab is off" message is enough while the PC is off (E11-S02); collector-value sorting and legality badges on casual decks aren't wanted.


**E1-S01** · User1 · must · M · built

As a themed-deck player, I want to see every deck as a recognisable picture with its colours, status and who plays it, so that I can find my deck by eye without reading a table.

- Given the library at #/library, when it loads, then each saved deck shows its cover card's art, colour pips, a status pill (Idea, Building, Built) and one facts line (who plays it, card count + sideboard, Commander bracket); product decks sit in their own folded Products part, without a pill.
- Given the viewer's own decks and another space's public decks, when the library shows All decks, then home decks come first, then each person's space with decks the viewer may see in a part that folds away, each split into casual and Commander.
- Given a tile, when it is tapped, then the deck page opens (on its Cards tab filtered to Missing when the Planned list misses cards).
- Given no decks match the filters, when the library draws, then it offers Show every deck or New deck.

Decided (Matt, 2026-10-13): User1 uses Deck Lab on her phone, so the library on a phone is one of her main surfaces.

Evidence:
- `decklab/web/library.js`: deckCover, deckPips, deckMeta, deckCard, personGroup, productsGroup
- `decklab/lib/api/deck_page.py`: decks_index
- `decklab/lib/api/library.py`: shelf_extras, deck_cover, deck_colors
- `decklab/tests/test_library_ui.py`: test_a_tile_is_one_link_with_art_pips_status_and_one_readiness_chip, test_a_persons_own_decks_have_no_extra_heading

**E1-S02** · User1 · must · S · built

As a themed-deck player, I want to narrow the library to my own decks, so that I don't have to scroll past Matt's decks to reach mine.

- Given User1 is the visitor, when "User1's decks" is chosen, then only home decks Played by wife and 'either' decks show.
- Given User2 is the visitor and another space has public decks, when "User2's decks" is chosen, then only his own space's decks show.
- Given either choice, when the address is bookmarked, then the same view opens again (all=1 for All decks).

Evidence:
- `decklab/web/library.js`: isMyDeck, libVisibleDecks, filtersHash
- `decklab/tests/test_library_ui.py`: test_a_member_with_only_their_own_decks_is_told_nothing_else_is_public

**E1-S03** · Matt · must · M · built

As a deck builder, I want to see at a glance which decks can be put together tonight and which are waiting on cards, so that we pick something we can actually play.

- Given a deck with every Planned list card here, when its tile shows, then it has no readiness chip and Ready first puts it ahead of decks waiting on cards.
- Given a deck missing cards, when its tile shows, then the chip says '8 to get' and, where true, '3 on the way' and 'Play-now list ready'.
- Given a built deck, when the list it was built from misses copies, then the chip says how many are to get for that list.
- Given availability that can't be confirmed, when the tile shows, then it says 'Availability needs checking' instead of a count.
- Given a viewer who may not see that space's inventory, when the library loads, then no chip or token line shows for that deck.

Evidence:
- `decklab/web/library.js`: deckReadiness, sortDecks, deckTokens
- `decklab/lib/api/deck_page.py`: decks_index, _index_counts, _index_tokens
- `decklab/tests/test_library_ui.py`: test_a_tile_is_one_link_with_art_pips_status_and_one_readiness_chip, test_the_token_line_names_each_token_once

**E1-S04** · Matt · should · S · built

As a deck builder, I want to filter the library by format, status and Planned list availability and to sort it, so that I can focus on, say, Commander decks still waiting on cards.

- Given the library, when Format, Status or availability (All cards here, Cards on the way, Cards to get, Availability needs checking) is chosen, then only matching decks show.
- Given a sort of Ready first, Recently changed or Name, when it is chosen, then the tiles reorder within each group.
- Given any filter or sort, when the page reloads or the address is shared, then the same filters apply.
- Given a phone, when filters are set, then they sit behind a 'Filter (n)' sheet with Clear filters.

Evidence:
- `decklab/web/library.js`: LIB_SORTS, LIB_READINESS, libraryFilters, filtersHash, libFilterSheet
- `decklab/tests/test_library_ui.py`: test_sorts_ready_first_recently_changed_and_name, test_the_phone_filter_sheet_counts_and_applies_filters

**E1-S05** · Matt · could · S · built

As a deck builder, I want to find a deck by typing part of its name, or by colour or archetype, so that I can reach it quickly once the shelf holds many decks and spaces.

- Given the library, when part of a title is typed, then only decks whose title matches show, across every visible group.
- Given a colour choice (for example blue and black), when it is applied, then only decks with those colours show.
- Given an archetype typed or chosen, when it is applied, then only decks whose Archetype header matches show.
- Given a search, when the address is bookmarked, then the search is kept like the other filters.

Evidence:
- `decklab/web/library.js`: retained native title input, `libMatchesColour`, exact normalized archetypes, `filtersHash` and guarded phone history landing
- `decklab/tests/test_library_title_search_ui.py`, `test_library_metadata_filters_ui.py` and `test_library_filter_history_ui.py`: matching, bookmarks, filter composition, scope, selection and native-history lifecycle

Now: built 2026-10-27 ([HISTORY.md](../HISTORY.md#library-colour-and-archetype-filters-2026-10-27-e1-s05)); all filters use existing authorized summaries. Includes colour choices allow additional colours; unknown and known colourless remain separate. Phone sheet closing retains the query without another list read.

**E1-S07** · User1 · should · M · built

As a themed-deck player, I want to choose which card's art pictures my deck in the library, including a particular printing, so that my themed decks look the way I like on the shelf.

- Given a deck I may change, when I open More > Change library picture… (or the library's More > Choose deck pictures), then I see Automatic plus the deck's cards as art tiles, with search and 'Different printing…'.
- Given a chosen card, when I save, then only the deck's `- **Cover card:**` line is written, as one revision, with Undo in a toast.
- Given Automatic, when I save, then the line is removed and the picture follows the commander or the most-copied non-land.
- Given a product or pairing, or a deck I may not change, when I look, then no picker is offered and the server refuses a save.

Evidence:
- `decklab/web/cover.js`: openCoverPicker, drawCoverPicker, saveCover
- `decklab/web/deck.js`: deckMoreItems; `decklab/web/library.js`: libCoverEditable
- `decklab/lib/api/cover.py`: save_cover, cover_cards
- `decklab/tests/test_cover.py`: test_set_cover_rewrites_only_its_line, test_who_may_choose_a_cover, test_one_revision_and_one_change_set
- `decklab/tests/test_library_ui.py`: test_the_picker_chooses_and_saves_with_undo

**E1-S11** · User1 · must · M · built

As a beginner, I want a short overview of what my deck is trying to do and how to play and mulligan it, so that I can play it well without reading the whole list.

- Given the Overview tab, when it opens, then it shows the verdict strip (average mana value, lands, colour sources, and for Commander the rules and bracket), the commander and key cards as large pictures, and How to play.
- Given Notes with a game plan, mulligan or sideboard guide, when How to play draws, then each is a folding topic whose card names open the card viewer.
- Given a list changed after the notes were written, when How to play draws, then a warning says the guide may be out of date.
- Given a deck without Notes, when the Overview opens, then it says 'No play guide yet' and how to add one.

Decided (Matt, 2026-10-13): Deck Lab shows the hand-written Notes; it doesn't write strategy or teach the general rules (E4-S07, not wanted).

Evidence:
- `decklab/web/deck.js`: overviewParts, keyCardsPart
- `decklab/web/stats.js`: statsVerdict
- `decklab/web/guide.js`: guideSection; `decklab/web/deck-tools.js`: guideCardText
- `decklab/lib/api/guide.py`: playing_guide
- `decklab/tests/test_guide.py`: test_stale_warning_and_product_empty_state

**E1-S12** · Matt · could · S · built

As a deck builder, I want a short summary of how strong a deck is against our other decks, where I first look at the deck, so that I can choose a deck for a tougher opponent without opening the Matchups tab.

- Given a deck with field results, when its Overview opens, then one line gives its field rank ('3rd of 10, likely 2nd-5th') with games played and a link to Against the field.
- Given a deck Forge is known to pilot poorly, when that line shows, then the caveat shows beside it.
- Given no field results, when the Overview opens, then it says none have been played, without starting a run.

Evidence:
- `decklab/web/deck-overview.js`: deckOverviewForge (field headline, games, link and no-results state, asking GET /api/field with `pilot=1`), deckOverviewPilot (the caveat)
- `decklab/lib/api/field_page.py`: field_view (`pilot`), _list_pilot (`forge.list_ai` with the entry's own pilot, counting only saved results the viewer may see)
- `decklab/web/field.js`: fvHeadline; `decklab/web/matchups-results.js`: pilotReason (the wording Matchups uses)
- `decklab/tests/test_deck_overview_ui.py`; `decklab/tests/test_field_api.py` FieldPilotTests; `decklab/tests/test_deck_privacy_readers.py` test_the_overview_s_pilot_counts_only_results_the_viewer_sees

Now (built 2026-10-29): the Overview's single field read carries the displayed list's pilot judgement, so when Forge pilots it poorly "Forge pilots this deck poorly" and Matchups' reason show beside the field line. A normal pilot shows nothing extra, and missing or failed AI data claims nothing. It follows the Planned/Play-now switch, a late answer for a list no longer on screen draws nothing, and no Forge games start.

Known low issue: the Overview judges with the list's own AI pilot (`pilots.pilot_for`), while the Matchups tab (`forge_runs._deck_matchups`) still uses the default pilot, so for a list with its own pilot in `simulation.json` the two can disagree. Aligning Matchups needs the test Sandbox's fake Forge to gain `pilots`.

**E1-S13** · Matt · could · L · built

As a deck builder, I want to compare two decks side by side (curve, colours, lands, card types, cards they both want, and how they've done against each other), so that choosing between two decks, or between two versions of an idea, doesn't mean flicking between pages.

- Given two lists chosen from the library or a deck page, when the comparison opens, then their stats verdicts and curves show side by side.
- Given cards both lists use, when the comparison opens, then they are listed with how many copies the pool can cover for both.
- Given saved Forge results or recorded games between them, when the comparison opens, then the latest result and the Head to head count are linked.

Now: built 2026-10-28 ([first slice](../HISTORY.md#compare-two-decks-side-by-side-2026-10-28-e1-s13), [shared cards and head to head](../HISTORY.md#compare-two-decks-the-cards-both-use-and-head-to-head-2026-10-28-e1-s13)). A deck page's More has **Compare with…**, and the library's More **Compare two decks…** (choose the first of the decks shown, then the second), each a sheet of the decks the viewer sees and, for a deck with both lists, its own other list; choosing opens the read-only `#/compare?a=<id>&b=<id>[&av=owned&bv=owned]` (a child page of Decks). It reads each list as its deck page does (GET /api/deck, the viewer's rights, so a deck the viewer may not see answers as missing, E10-S30's 404, and nothing of the other deck shows). Side by side: each deck's colours, title, format and card counts; In brief; both mana curves on one scale with each bar's cards; colour sources; card types. **Cards both use** (GET /api/compare/shared, `lib/api/compare.py`; both decks seen first) lists each card in both lists, basic lands left out, with each list's copies and, only for a viewer who sees the space's collection, the copies free for both at once (owned or on the way, less other built decks' and intact products' holds, the two compared decks' own counted free: `pool.free_copies`) against what both need, the short ones first; one deck's two lists need the larger count, and decks in separate spaces get no counts. **Head to head** shows the latest saved Forge result of the first list against the second (from its matchups, earlier lists faded as on the deck page), linked to the matchup page, or Play a matchup; and the Game log's games between the two lists (those saved under an id either deck had before a rename too) with each side's wins and draws, linked to `#/play?id=`. Each part loads after the stats with its own Try again.

Evidence:
- `decklab/web/compare.js`: showCompare, compareDraw, compareBrief, compareCurves, compareColours, compareTypes, compareShared, compareHeadToHead, compareLatestResult, compareGameParts, openCompareChooser, openCompareFirst
- `decklab/web/compare.css`
- `decklab/lib/api/compare.py`: shared_view; `decklab/lib/feature_routes.py` (compare, shared)
- `decklab/web/core.js`: ROUTES (compare); `decklab/web/app.js`: route
- `decklab/web/deck.js`: deckMoreItems (Compare with…), cardNames (a viewer group); `decklab/web/library.js`: drawLibrary's More (Compare two decks…)
- `decklab/web/stats.js`: drawCurve (a shared scale's top)
- `decklab/tests/test_compare_ui.py`, `decklab/tests/test_compare.py`

Gap: None for the story. Head to head counts only games and results of these two lists (any revision); a Forge result between other lists of the two decks isn't shown.

**E1-S18** · User1 · could · S · built

As a themed-deck player, I want to look at the decks inside our sealed products and start my own deck from one, so that I can try a precon idea without breaking the product.

- Given the library's folded Products part, when it is opened, then each product's decks show, read only and grouped by product, and its open state is remembered on this device.
- Given a product deck's page, when Save as a new deck is used, then its list is copied into a new editable casual or Commander deck and the product stays as it is.
- Given Try a Beginner Box pairing, when two halves are picked, then the 40-card pairing opens read only.

Evidence:
- `decklab/web/library.js`: productsGroup, LIB_PRODUCTS_KEY, pairingPicker
- `decklab/web/editor-deckpage.js`: deckActions
- `decklab/tests/test_library_ui.py`: test_products_fold_and_remember_and_their_caption_fits_the_viewer

**E1-S19** · Matt · should · L · built

As a deck builder, I want to rename a deck and to retire one I no longer want, from the deck page, so that the library stays tidy as ideas change, without losing a deck's history or matchups.

- Given a deck I may change (not a product or pairing), when I rename it from More > Rename deck…, then after a reviewed preview and confirmation its title and id change within its space and format, and its revisions and matchup results come with it; the old address still opens the deck.
- Given a deck that isn't built, when I retire it from More > Retire deck… with a reason, then it leaves the library, its history stays readable and it can be restored from History.
- Given a built deck, when I look, then Retire isn't offered; the server refuses a built deck (take it apart first) or one still holding sleeves or a deck box (clear them first), and `deck delete` refuses any deck holding kit, building or built (E8-S24).

Now: Retire built 2026-10-15 ([HISTORY.md, Retire and restore deck ideas](../HISTORY.md#retire-and-restore-deck-ideas-2026-10-15)); rename built 2026-10-16 ([HISTORY.md, Rename decks with retained history and links](../HISTORY.md#rename-decks-with-retained-history-and-links-2026-10-16)).

Evidence:
- `decklab/web/deck-rename.js`: canRenameDeck, openRenameDeck; `decklab/lib/api/rename.py`: preview_rename, rename_deck
- `decklab/web/deck-retirement.js`: canRetireDeck, openRetireDeck, openRestoreDeck
- `decklab/lib/api/retirement.py`: _physical, retire_deck, restore_deck
- `decklab/tests/test_deck_retirement_ui.py`: test_menu_is_only_for_editable_unbuilt_saved_decks
- `decklab/tests/test_deck_rename_ui.py`: test_menu_accepts_built_and_personal_editable_decks_but_not_products

**E1-S23** · User1 · must · M · built

As a beginner looking at cards on her phone, I want to open any card full-size over the list it's in, read its rules text, flip a double-faced card and swipe to the next one, so that I understand what a card does without leaving the deck or looking it up elsewhere.

- Given a card name or picture in a deck list, the Tokens page, Receive delivery or Activity, when it is tapped, then the card viewer opens on that card over the list, showing 'n / total'.
- Given the viewer on a phone, when User1 swipes left or right, then it moves to the next or previous card of that list without waiting for the picture.
- Given a double-faced card, when Flip is tapped, then its back's picture shows, and the Text button (or the side panel from 1,000 px) shows its rules text.
- Given the viewer is open, when the phone's Back button or Escape is used, then it closes and focus returns to what opened it.

Decided (Matt, 2026-10-13): User1 uses Deck Lab on her phone, so the phone's card viewer is one of her main surfaces.

Now: Swipes pass on the iPhone 15 Pro and in the Simulator suite (2026-10-15, [HISTORY.md, Card viewer: portrait size and swipe guidance](../HISTORY.md#card-viewer-portrait-size-and-swipe-guidance-2026-10-15)); the iPhone 17 Pro and iPad checks are in E2-S22.

Evidence:
- `decklab/web/card-viewer.js`: openCardViewer, stepViewer, flipViewer, toggleViewerText, viewerPointerUp, pushViewerEntry
- `decklab/tests/test_card_inspector.py`: test_viewer_faces_reading_errors_dismissal_focus_groups_and_swipes

**E1-S24** · Matt · could · M · built

As a deck builder starting from what we own, I want published precons ranked by how much of each one our free pool already covers, so that I can see which deck we could put together next with the fewest purchases.

- Given MTGJSON's precon lists and a space's pool, when the ranking opens, then each precon shows the share of its cards (plain basics left out) with a copy free for a new deck, best first, filtered by format.
- Given a precon in the ranking, when it is opened, then its missing cards show with their estimated AUD cost, and Start a deck from it makes a new idea deck with that list.
- Given a viewer who may not see the space's inventory, when the ranking is asked for, then it answers as the Collection page does (403, naming no one).

Decided (Matt, 2026-10-27): added from the comparison with MTGGoldfish's Super Brew.

Now: built 2026-10-28 ([HISTORY.md](../HISTORY.md#rank-precons-by-how-much-of-each-the-free-pool-covers-2026-10-28-e1-s24)). The Collection page's More has **Precons we could build…**: MTGJSON's paper precons ranked by the share of each one's cards (plain basics left out) with a copy free in the space (pool.free_copies: owned or on the way, less built decks and intact products), best first, then the fewest to find, with Commander / 60-card and kind-of-deck filters. Opening one lists its missing cards with AUD estimates and the rate and dates (pool.compare's prices), and **Start a deck from it** makes an idea deck with its list through POST /api/decks's path (deck.create), then opens it. Every list is kept in a compact index (`data/mtgjson/coverage.json`) filled in the background from MTGJSON's AllDeckFiles archive and, for new or recent decks, their own files; the ranking shows what's read meanwhile. Viewers who may not see the space's inventory get the Collection page's 403; nothing names the decks holding copies. On the PC, `python -m decklab.lib.precons coverage` prints the ranking.

Evidence:
- `decklab/lib/precon_coverage.py`: refresh, ensure, rank, _read_archive, _read_one, main (`python -m decklab.lib.precons coverage`)
- `decklab/lib/api/precon_coverage.py`: coverage_view, coverage_deck, start_deck (GET /api/precons/coverage, GET /api/precons/coverage/deck, POST /api/precons/start)
- `decklab/lib/precons.py`: deck_list, deck, cards_of (MTGJSON's precon lists)
- `decklab/lib/pool.py`: free_copies, compare
- `decklab/web/precon-coverage.js`: openCoverageSheet, rankPrecons, drawRanking, openCoveragePrecon, startCoverageDeck; `decklab/web/collection.js`: colHead
- `decklab/tests/test_precon_coverage.py`, `decklab/tests/test_precon_coverage_ui.py`

**E1-S25** · User1 · could · S · built

As a newer player reading a card, I want its official rulings under its rules text in the card viewer, so that I can settle a question at the table without searching the web.

- Given a card open in the card viewer, when it has rulings, then they show under its rules text, dated, folded away by default.
- Given a card with no rulings, when it is open, then nothing extra shows.
- Given card data without the rulings file, when a card is open, then the viewer says rulings aren't available yet.

Decided (Matt, 2026-10-27): added from the comparison with ManaBox and Dragon Shield. Rulings are Scryfall's, not explanations (E4-S07 stays not wanted).

Evidence:
- `decklab/lib/rulings.py`: update (a step of `cards update`: Scryfall's rulings bulk file reduced to rulings.json.gz by oracle id), for_card, updated
- `decklab/lib/api/card_rulings.py`: card_rulings (GET /api/cards/rulings)
- `decklab/web/card-viewer.js`: viewerRulingsPart, viewerRulingsParts
- `decklab/tests/test_rulings.py`: test_downloads_reduces_and_then_stays_fresh, test_failures_keep_the_rulings_on_the_pc, test_a_cards_rulings_none_and_not_yet, test_the_fold_none_not_yet_and_failures

---

**E1-S26** · Matt · could · M · built

As a deck builder comparing two lists, I want to see which cards and quantities differ, so that I can understand the changes without reading both lists line by line.

- Given two visible lists on Compare, when their differences open, then cards only on either side and changed quantities show separately for Commander, main deck and sideboard.
- Given the same card name in different printings, then the list difference counts its copies by name; any printing difference is labelled separately, never presented as a different card choice.
- Given the sides are swapped, then additions and removals reverse; comparing a list with itself shows no differences.
- Given a deck the viewer cannot see, then the comparison follows the existing missing-deck answer and reveals none of its cards; no collection counts are needed for this view.

Now (2026-10-28): Compare shows unique cards, quantity changes and separately labelled listed-printing changes from the two deck answers it already loaded. Commander, main deck, sideboard and companion remain separate; duplicate printing lines count by canonical card name, with unresolved names retained.

Evidence:
- `decklab/web/compare.js`: compareSectionCards, compareSectionDifferences, comparePrintingChange, compareDifferences.
- `decklab/web/compare.css`: bounded difference tables and wrapping names/printing facts.
- `decklab/tests/test_compare_ui.py`: 14 new cases cover section moves, duplicate/canonical names, basic lands, printing-only and combined redistribution, selected versions, swapped/identical lists and hidden decks; all 32 UI cases pass. 74 focused UI/API/source checks pass in total.

History-revision comparisons remain separate future work. Browser geometry and touch/Safari/device acceptance are unverified; the local-file browser preview was denied by URL policy. See [HISTORY.md](../HISTORY.md#compare-list-differences-2026-10-28-e1-s26).

**E1-S27** · User1 · should · S · built

As a player choosing tonight's 1v1 game, I want each deck to say when it was last played at home and how many games it has, and the library to sort by decks not played lately, so that we rotate through our built decks instead of reaching for the same two.

- Given a deck with recorded games the viewer may see, when the library or Overview loads, then it shows 'Last played <date> · N games' from those games only.
- Given a game whose other side is in a space the viewer can't see, when counts are made, then the game counts for the viewer's own deck but names no hidden deck.
- Given the 'Not played lately' sort, when chosen, then never-played decks come first, then oldest last-played.
- Given a deck with no games, then it says 'Not played at home yet'.

Evidence of the gap (TODO audit, 2026-10-29): web/library.js LIB_SORTS has only ready/recent/name; no last_played anywhere in web or lib/api; journeys.md E1 stage 3 lists 'last played' as an unbuilt opportunity; play records already carry dates and per-side snapshots.

Slice 1 built (2026-10-29): GET /api/decks gives each summary `played` ({last, games}, or null when the games can't be read) from `lib/api/library_played.py` `played_extras`: the Game log's own visibility and damage checks (`play_records._sees_record`, `_checked`), 1v1 records only (pods left out as `playLegacyGame` does), renamed decks' old ids resolved, a mirror counted once, and a hidden other side counted for the viewer's deck without naming it. The library's tiles and lab detail pane say "Last played <date> · N games" or "Not played at home yet", and `LIB_SORTS.played` ("Not played lately") puts never-played decks first, then the oldest last game. Tests: `decklab/tests/test_library_played.py`, `test_library_played_ui.py`. See [HISTORY.md](../HISTORY.md#last-played-in-the-library-2026-10-29-e1-s27-slice-1).

Slices 2 and 3 built (2026-10-29): GET /api/deck gives `played` from `library_played.deck_played`, the same games and counts for the one deck plus `since`, what its list changed after its last game. The list a game was played with is found by the sha256 its side recorded (a sideboard plan's game by its `base_sha256`): today's list when it still matches, else the newest of the deck's own saved revisions (`inventory.deck_revisions_with_text`, the History's, up to 100) that does; the difference is the History's own comparison (`history._list_changes`) of that list and today's, sent as section, name, count change and printing change, at most 30 with the rest counted. `since` is null when no list it was played with can be found (a product or pairing that changed, a list older than the revisions read, the comparison failing), and the page then says nothing about changes. The Overview's **Played at home** part (`web/deck-overview.js` `deckOverviewPlayed`) says "Last played <date> · N games" or "Not played at home yet", then "Its list hasn't changed since that game." or each card added, taken out or reprinted (the sideboard named, the Play-now list named when that was played), with a History link for the rest on a deck that isn't a product or pairing (read-only). Only this deck's own list is described, never the other side. Tests: `test_library_played.py` (`DeckPlayedTests`), `test_deck_overview_ui.py`. See [HISTORY.md](../HISTORY.md#last-played-on-the-deck-overview-2026-10-29-e1-s27-slices-2-and-3).

Known low issues: idea, building and product decks say "Not played at home yet" too; dates are raw ISO dates; on a day with several games and different lists, a game played with today's list wins, else the newest matching revision; no browser or device check.

First slice (TODO audit, 2026-10-29): Server: add last_played and games per deck to the library answer (lib/api/library.py shelf extras), computed from play records through the Game log's existing visibility filter, pods excluded from 1v1 counts as playLegacyGame does. Client: one tile facts fragment and a new LIB_SORTS entry in web/library.js. Fixture tests for counts, hidden-space exclusion and sort order. Overview line and 'changed since the last game' (diff of the last snapshot via compare.py) are slices 2 and 3.

**E1-S28** · Matt · could · M · built

As a player choosing what to play at home tonight, I want Deck Lab to suggest a few ready pairs of decks (one for each of us) that are evenly matched and not played lately, so that we pick a fair, fresh game in seconds.

- Given home's built casual decks the viewer may see, when suggestions are asked for, then up to 3 pairs are returned, one deck playable by each home player, each with plain reasons.
- Given a pair with at least 10 real games, then the real record decides evenness, else the Forge estimate, else 'unknown'.
- Given a deck not ready, then it isn't suggested.

Built (2026-10-29): `decklab/lib/play_pairs.py` `suggest(decks, games, forge_pairs, today)` is pure: only built casual decks marked ready take part, each pair seated one deck for each home player (an `either` deck takes the seat its partner leaves; two `either` decks make one pair), evenness from the two decks' real record once they have met 10 times (play_comparison's minimum, draws counting half), else the Forge share of their built lists, else unknown, in bands (even within 10 points of 50%, fairly even within 20, then unknown, then one-sided), then the pair never met or met longest ago, then the decks played longest ago; a deck is used once while another pair without it is left. Each pair has plain reasons (the record or Forge's share and games, too few real games, when they last met). GET /api/play/pairs (`decklab/lib/api/play_tonight.py` `pairs_view`) answers home profiles (and a script naming nobody) only: home's built casual decks they see, ready when the built list (`pool._built_version`) has nothing missing in home's pool and its availability is confirmed (the library's E1-S03 rule; `unconfirmed` counts the rest), the Game log's own visible two-player games (`library_played._games`, now with each game's result), and the Constructed field's saved pair rates (`forge.field.pair_rates` through `library_forge.pair_rates`, sharing the library's per-viewer cache; never a game played), each kept only when both its lists' versions are the two decks' built lists (a field addition can put a deck's other list in the field). A member or a request naming nobody gets `{"available": false, "pairs": []}` with no count; unreadable games suggest nothing, unreadable Forge numbers leave the real record. The Game log (`decklab/web/play-tonight.js`) shows **Tonight's pairs** above Record a game for home profiles only (not on one deck's Game log): each pair's two decks, who takes which, its reasons and **Use this pair**, which puts both lists in the quick record's pickers by seat (`playQuickChoose`); nothing is saved. Tests: `decklab/tests/test_play_pairs.py`, `test_play_tonight_ui.py`, `test_library_forge.py` (pair rates). See [HISTORY.md](../HISTORY.md#tonights-pairs-on-the-game-log-2026-10-29-e1-s28).

Known low issues: the real record counts every game between the two decks, whatever lists they were played with, while Forge's share is of today's built lists; Forge's point share is used without its interval; one pool warning (any unreadable deck) leaves every deck unconfirmed, as the library's chips do; no browser or device check.

**E1-S29** · Matt · could · S · built

As a deck builder sharing one pool, I want any card I open, from the card viewer or a global search result, to say which of our decks hold or want it and how many copies are free, so that I can judge a swap or a buy from wherever I see the card.

- Given a card opened in the card viewer from any list, when the viewer shows it, then under the opening list's own chip it names the decks of the viewer's space whose Planned or Play-now list has the card (built decks first, each "holds" or "wants" with the copies) and the free copies in that space's collection, under the inventory rule: counts and holders show only to a viewer who may see that space's inventory.
- Given a global search, when a result under "In your collection" or "Other cards" is shown, then it carries the same in short form ("in 2 decks · 1 free").
- Given a deck the viewer may not see, then it is never named or counted (E10-S30).
- Given a basic land, then the line says its copies in decks aren't tracked, as the Card list does.

Built (2026-11-02): the first slice. GET `/api/cards/decks` (`lib/api/card_decks.py`) answers one card's use in a space, only to viewers who may see that space's inventory (the Collection page's 403 otherwise), never naming or counting a deck the viewer can't see. Opened from the deck page or the Collection page, the card viewer shows it in a row of its own under Previous and Next: the decks that hold the card (built decks first, then intact products) or want it, with copies, and its free copies; a basic land says its copies in decks aren't tracked. Left: the viewer opened from other pages. Tests: `decklab/tests/test_card_decks.py`, `test_card_viewer_use_ui.py`. See [HISTORY.md](../HISTORY.md#card-viewer-which-decks-use-the-card-2026-11-02-e1-s29-first-slice).

Built (2026-11-03): global search's short form. To a viewer who may see the space's inventory, each card result under In your collection and Other cards says how many of the space's decks they may see hold or want it and its free copies ("in 2 decks · 1 free"); a basic land says its deck use isn't tracked; anyone else gets no new fields. `card_decks.deck_use` is the viewer's calculation for many names, worked out only for the results shown. Tests: `test_global_search_use.py`, `test_global_search_ui.py`. See [HISTORY.md](../HISTORY.md#global-search-a-cards-deck-use-2026-11-03-e1-s29).

Built (2026-11-04): the viewer's line from every page. `card-viewer.js` `viewerUseSpace` now names a space wherever the viewer opens: the deck page's or editor's deck's, the Collection page's, else the page's own `space` parameter or the viewer's own space, still only when the viewer may see that space's inventory (nothing is asked otherwise, and the server's 403 shows nothing). Tests: `test_card_viewer_use_ui.py`. See [HISTORY.md](../HISTORY.md#the-card-viewers-decks-line-on-every-page-2026-11-04-e1-s29).

**E1-S30** · Matt · could · M · built

As a deck builder about to re-test, I want Compare to take one of its History revisions, or the published precon it began as, as a side, so that I see what my changes did to its curve, colour sources, roles and bracket without making a second deck.

- Given a deck I may see, when Compare opens with its revision as a side, then that side is labelled "Revision N, <date>" and card differences and stat rows show against the deck now.
- Given a revision side, when the page shows, then Cards both use and Head to head are hidden, its bracket is labelled as judged by today's lists, with no kit, owned or missing counts.
- Given a revision naming a card the index doesn't know, when its stats are worked out, then they say unknown; a deck I can't see answers as missing.
- Given a precon picked from the precon search, when it is a side, then its MTGJSON list is compared, saving no deck.

Gap: Compare takes only saved decks' lists (E1-S13, E1-S26); History lists a revision's cards against the deck now, without stats; E3-S39 offers a precon only as a trial deck. From the product review of 2026-11-10, compared with Archidekt's Compare Decks and EDHPowerLevel's Scan a Precon. Needs Matt's decision: whether Add a precon records its precon in a header line, or the precon is always picked.

First slice: a same-deck revision side in `decklab/web/compare.js` reading GET /api/deck/revision, opt-in stats on that read in `decklab/lib/api/history.py`, and a link from `decklab/web/history.js`.

Built (2026-11-11): Compare accepts same-deck revisions with dates and current-list bracket qualification, or an explicitly picked cached MTGJSON precon without a saved header/deck/trial. Lean intrinsic list projections include card and directional stat deltas (curve, land sources, roles, bracket), without kit, prose, private counts or practice/results. Baseline sides suppress shared-card/head-to-head requests. History links preserve selected list availability; hidden decks remain missing before stats/revision validation and unknown cards produce unknown stats. Focused/model/HTTP tests and ten synthetic native captures pass; the full26-case suite remains available for final review. No actual deck/history, private inventory or external precon fetch was used.

**E1-S31** · Matt · could · M · built

As a deck builder looking a card up, often at the shop, I want the card viewer to link to the card's Scryfall page and list our own copies by printing and storage location, so that one place answers what the card is, whether we have it and where it is.

- Given a card in the viewer, when I tap "Open on Scryfall", then the shown printing's page, or an exact-name search when no printing is known, opens in a new tab with `rel="noopener noreferrer"`, and Deck Lab makes no request.
- Given a card opened in a Commander context, when the viewer shows, then an "Open on EDHREC" link is there on the same terms.
- Given a viewer who may see the space's inventory, when "Your copies" is unfolded, then each owned printing shows its finish, quantity and storage location; anyone else sees no such part, and another space's copies get the Collection page's 403.
- Given an address such as `#/card?name=`, when it is opened, then the viewer opens over the current page, showing nothing private before a profile is picked.

Gap: `decklab/web/card-viewer.js` has no outbound link, list of own copies by printing or bookmarkable address. Lookup (E11-S31), rulings (E1-S25), deck use (E1-S29) and storage locations (E8-S22) exist. Shop lines and write actions are left out. From the product review of 2026-11-10, compared with Archidekt's card overlay and ManaBox's card pages.

First slice: the Scryfall link in `decklab/web/card-viewer.js`, with a server-built `scryfall_url` from `decklab/lib/api/card_lookup.py` for a card without a printing.

<a id="e1-s32"></a>

**E1-S32** · Matt · should · S · built

As a deck builder looking up a card, I want to know when Deck Lab could only check some of my lists, so I can decide whether a spare copy really has no planned use.

- Given a readable list that wants the card and another visible list that fails to load, when I look in the card viewer or global search, then I see the known match and a short note that the check is incomplete.
- Given no matches, then “In no decks” requires a complete check of the visible lists. A hidden or out-of-space list cannot add a match or trigger the incomplete-check warning. The viewer still sees their permitted free count after physical holdings are deducted.

Built (2026-11-20): the card viewer and global search show **Deck check incomplete** when an eligible visible list fails to load. Known matches and permitted free-copy counts remain visible. **In no decks** requires a complete check. The card-use API and UI fixtures cover readable matches, empty results, visible read failures, and hidden and out-of-space lists.

---

## E2: Build and edit a deck

Covers making a deck and keeping it right: New deck and Start from, the full editor (from 600px) and the phone's Quick edit, Paste a list, the Planned and Play-now lists, owned vs needed against the space's pool and its other built decks, keeping the write-up current, history and undo, and the command-line route Claude Code uses (`deck pull`/`push`/`new`/`tables`). Drafts stay on the device they were started on unless the editor (full or Quick, a new deck's too) keeps one for later on the PC for the same profile (E2-S16), and the Play-now list's substitutes are hand-written (Packing's physical stand-ins, E4-S21, never change a list). Rename and retirement, with restore from History, are on the deck page (E1-S19). Legality badges on casual decks are deliberately not wanted.

Open: E2-S16, E2-S22.

Built (2026-11-11): the existing card viewer offers server-built shown-printing Scryfall links (exact-name search fallback), EDHREC in Commander contexts and a bookmarkable card address. Your copies loads lazily only for an authorized collection and lists owned printing/finish/count plus recorded-or-unset storage location, never notes, orders or prices. Independent copy guards run before validation/snapshot access. Card addresses open the existing modal over the current page (Library for a fresh opening), wait for a profile, retain the correct underlay and suppress stale profile/route/card replies.126 targeted fixtures pass with one qualification skip;13 contract/exact-URL golden checks and193 broader permission/search/printing/route checks pass after narrowing four misleading substring assertions. Eight strict synthetic native captures completed cleanly at data/ui-review/20261110T185450Z-96436dce; representative images were inspected. No write, migration, external lookup fetch or actual member data was used. Safari/touch acceptance remains separate.

**E2-S01** · Matt · must · L · built

As a deck builder, I want to start a new deck from a list I already have (a paste, a precon, another deck, a product or an old revision), so that I don't type a whole list by hand, and I start from cards we own.

- Given I may make a deck in my space, when I open #/new, then I can give a title and format (and, at home, who plays it: a member only herself) and choose Start from: a pasted list, a precon (only when I may see the space's inventory) or another deck.
- Given a product, Beginner Box pairing or History revision, when I choose Save as a new deck or Open as a draft, then the editor opens with that list and the original stays as it is.
- Given a new deck, when it is made, then it starts as idea, and a Commander deck with Target bracket 2.
- Given Claude at the PC, when it runs `deck new KIND SLUG --from FILE -m` and then `deck tables ID --reprice --apply`, then the deck exists with a filled, priced owned-vs-needed table.

Evidence:
- `decklab/web/editor-import.js`: startFromPart, openPreconStart, openDeckStart
- `decklab/web/editor-deckpage.js`: deckActions (Save as a new deck)
- `decklab/web/editor.js`: newDeckSpace, newDeckPlayer, allowedPlayers
- `decklab/lib/api/drafts.py`: _new_fields; `decklab/db/inv_decks.py`: _new, _tables
- `decklab/tests/test_deck_saving_db.py`: test_a_new_deck_and_a_taken_name

**E2-S02** · Matt · must · L · built

As a deck builder, I want to find and add cards quickly, seeing which copies are free in the pool, so that I build from what we own first and buy only to fill gaps.

- Given the full editor, when I type a name and press Enter, then 1 copy is added ('Added ✓ (now n)'), Shift adds 4, and '4 bolt' adds 4.
- Given the Add finder, when I tick Free copies only or filter by colour, type or mana value, then only matching cards show, each with copies owned and an A$ estimate.
- Given My collection, when it opens, then it lists cards free for this deck in its colours, with 'Did you mean' for misspellings.
- Given a line, when I open its printing sheet, then I can pick a printing (copies owned shown), move it to another section, or remove it.

Evidence:
- `decklab/web/editor-cards.js`: parseQuery, addCard, drawSearchControls, ownedBadge, openPrintings
- `decklab/lib/api/editor.py`: find_cards (GET /api/deck/find)

**E2-S03** · Matt · should · M · built

As a deck builder, I want to bring in a list from somewhere else and see what it changes before I accept it, so that a list from Claude, a website or a precon replaces or adds to mine without surprises.

- Given Paste a list…, when I paste an Arena/MTGO list, then I choose Add or Replace and see what changes before applying it.
- Given the pasted list has unknown names, when the preview shows, then they are listed first with suggestions, and nothing unknown is applied.
- Given I apply the paste, when I look at the editor, then the change can be undone like any other edit.

Evidence:
- `decklab/web/editor-import.js`: openPaste, mergeLines, replaceLines, afterBulkChange
- `decklab/lib/api/editor.py`: parse_list (POST /api/decklist/parse)
- `decklab/tests/test_editor_ui.py`: test_paste_adds_or_replaces_and_shows_the_difference

**E2-S05** · User1 · should · L · built

As a themed-deck player on my phone, I want to change my deck's cards, notes, header details and whole list from the phone, so that I can finish any edit on the device I started it on.

- Given a phone under 600px (or on its side), when I tap Edit on a deck I may edit, then the Quick edit opens with compact rows and steppers, and Add cards opens a search sheet that stays open for the next card.
- Given the Quick edit, when I open my deck, then I can edit its Notes and Substitutes and press Mark write-up as current.
- Given the Quick edit, when I open its details, then I can set Archetype and Built version, and for a building or built home deck its Sleeves and Deck box, as on the tablet.
- Given the Quick edit, when I choose Paste a list, then I get the same Add or Replace preview as the full editor.
- Given I press Save, when the save succeeds, then a toast confirms it and the change shows in History under my name.

Decided (Matt, 2026-10-13): User1 uses Deck Lab on her phone, so what the Quick edit can't do she can't do at all; raised from could to should.

Now: Built 2026-10-15 ([HISTORY.md, Complete the phone's Quick edit](../HISTORY.md#complete-the-phones-quick-edit-2026-10-15)). Physical-device checks are in E2-S22.

Evidence:
- `decklab/web/editor.js`: canBuildDecks, quickEditing
- `decklab/web/editor-screen.js`: mainTabs, notesPart; `decklab/web/editor-details.js`: detailsPart, drawDetails; `decklab/web/editor-lines.js`: stepper
- `decklab/web/editor-cards.js`: addPart, openAddSheet; `editor-import.js`: openPaste
- `decklab/tests/test_quick_editor_ui.py`: test_details_edit_the_same_fields_and_preserve_member_choices, test_add_sheet_opens_one_paste_sheet_and_add_preview_preserves_other_work
- `decklab/tests/test_workspace_ui.py`: test_phones_get_the_quick_edit_for_saved_and_new_decks

**E2-S06** · Matt · must · M · built

As a deck builder, I want to keep the deck I'm aiming for apart from the deck I can put together today, so that we can play now with stand-ins while the planned version waits for cards.

- Given a deck page, when I use the Planned / Play-now switch (with its 'i' explanation), then the list, marks and banner follow that list (&v=target|owned).
- Given a deck with no Play-now list, when I edit with v=owned, then Start it begins one as a copy of the Planned list, and saving it adds the '### Substitute version (owned and incoming cards)' list.
- Given a built deck with both lists, when I set Built version, then the pool counts that list as the one in use.
- Given Copy decklist or Print play sheet, when I use it, then it uses the list shown.

Evidence:
- `decklab/web/deck-availability.js`: versionPicker, availabilityBanner
- `decklab/web/editor-lines.js`: startOwned
- `decklab/lib/pool.py`: _built_version
- `decklab/web/deck-tools.js`: copyDeck, printDeck
- `decklab/tests/test_accessories.py`: test_built_decks_hold_their_built_version

**E2-S07** · Matt · should · L · built

As a deck builder, I want to know which owned cards could stand in for each missing card, and what each swap costs the deck, so that we can play a strong-enough version tonight and buy only what matters most.

- Given a card missing from the Planned list, when I look at it, then I see free owned cards of the same card type, sharing a colour, with mana value within 1.
- Given a suggested stand-in, when I pick it, then it goes into the Play-now list in place of the missing card.
- Given a swap in the Play-now list, when I look at it, then a note says what it costs the deck in strength, and I can edit that note in Substitutes.

Evidence:
- `decklab/lib/api/drafts.py`: PROSE_SECTIONS, with_prose (Substitutes prose)
- `decklab/web/editor-cards.js`: drawSearchControls (My collection: free cards in the deck's colours, not tied to a missing card)
- `decklab/web/editor-lines.js`: startOwned (the Play-now list starts as a copy)
- `decklab/lib/decks/swaps.py`: primary_type, colours_of, castable, fits, basics_for, rank_key, swap_note, names_card, derive_swaps, _share
- `decklab/lib/api/swaps.py`: suggest_swaps (GET /api/deck/swaps), suggest_draft_swaps (POST), view_swaps (deck_view's "swaps")
- `decklab/web/editor-swaps.js`: swapsAvailableFor, openSwapSheet, applySwap, withSwapNote, swapColumns, noteNaming; `decklab/web/deck-swaps.js`: deckSwapFinder, deckSwapsSection
- `decklab/tests/test_swaps_core.py`, `test_swaps_api.py`, `test_editor_swaps_ui.py`, `test_deck_swaps_ui.py`

Decided (Matt, 2026-10-19): a stand-in "plays a similar role" when it has the same card type, shares a colour and is within 1 of the missing card's mana value.

Now: Built 2026-10-20 (HISTORY.md, "Stand-ins for missing cards"). A short Play-now line's ⋯ Stand-ins… (and the deck page's Missing filter, via #/edit?…&swap=, offered only while the Play-now list is short of the card too) lists free owned cards of the same primary type, sharing a colour, mana value within 1 and castable in the deck (a land by the mana it makes and its identity; a casual deck's land makes only the deck's colours, or every colour); Use n swaps them in and adds a strength note to Substitutes once (a table row under its headings, else a bullet), which Deck Lab never rewrites; the Play-now list's swaps show with their notes to every viewer of the deck, each stand-in's copies shared out among the swaps naming it. Suggestions only for viewers who may see the space's inventory. Distinct from Packing's physical stand-ins (E4-S21).

**E2-S08** · Matt · must · L · built

As a deck builder, I want to see for each card whether it is in storage, held by another built deck or an intact product, on the way, or still to get, so that I know whether moving sleeves, waiting or buying will finish the deck.

- Given I may see the deck's space's inventory, when I open a deck, then the banner says Ready to build, Ready once N cards arrive, or N missing (about A$X) and N held by other decks.
- Given the Cards tab, when I filter by Missing, On the way or In other decks, then each card is marked ('1 of 2 missing', '1 on the way', '1 in <deck>').
- Given copies held elsewhere, when I open the price table, then 'Cards other decks are holding' says 'N short' or 'Enough left.'.
- Given a viewer who may see the deck but not its space's inventory, when they open it, then they see the list without owned, missing or on-the-way counts.
- Given Claude, when it runs `python -m decklab.lib.pool ID [--owned]`, then the same owned, on-the-way and in-use counts print.

Evidence:
- `decklab/web/deck-availability.js`: deckAvailability, availabilityBanner
- `decklab/web/deck.js`: CARD_FILTERS, markChips
- `decklab/web/deck-prices.js`: conflictsBox
- `decklab/lib/permissions.py`: sees_inventory
- `decklab/lib/pool.py`

**E2-S10** · User1 · must · M · built

As a beginner building a deck, I want to be told when my deck breaks a deck-building rule without being stopped from saving it, so that I can save a deck that's half done and still learn what it needs.

- Given a change, when I pause briefly, then the draft is checked and warnings show: under 60 cards, more than 4 copies, and for Commander 100 cards, singleton, colour identity, banned and eligibility.
- Given only warnings, when I press Save, then the save goes through.
- Given an unknown name, gold-bordered printing or bad quantity, when I press Save, then the save is blocked and the review sheet says why.
- Given a casual 60-card deck, when it is checked, then no ban list or format legality is applied.

Evidence:
- `decklab/web/editor-save.js`: CHECK_DELAY, scheduleCheck, blocksBox
- `decklab/lib/stats/__init__.py`: deck_rules
- `decklab/lib/api/drafts.py`: _rule_warnings
- `decklab/lib/api/card_lookup.py`: _pickable

**E2-S13** · User1 · should · M · built

As a beginner who learns a deck from its notes, I want the deck's write-up and How to play guide to match the current list, so that I don't follow a plan for cards that aren't in the deck any more.

- Given a save that changed a list, when it is saved, then the text gets 'Decklist changed in Deck Lab on <date>' and the Overview's How to play warns the guide may be out of date.
- Given the Notes tab, when I update the notes and press Mark write-up as current, then the line is removed on Save.
- Given Claude, when `deck list` shows a Decklist changed date, then it can pull the deck, update the prose, remove the line and push with `--expect`.
- Given hand-written prose, when Deck Lab saves the deck, then that prose is kept byte for byte.

Evidence:
- `decklab/lib/decks/edit.py`: mark_decklist_changed, apply_edit
- `decklab/web/guide.js`: guideSection
- `decklab/web/editor-screen.js`: notesPart
- `decklab/tests/test_editor_writeup.py`: test_mark_write_up_as_current

**E2-S14** · Matt · must · M · built

As a deck builder, I want to take back a mistake and go back to an earlier version of a list, so that I can try ideas freely.

- Given the editor, when I press '−' on a single copy or Remove, then the row reads 'Removed … Undo' in place, and Ctrl/Cmd+Z undoes any change.
- Given #/history?id=, when it opens, then revisions show newest first with who, when, message and the cards changed, and runs of saves that changed neither cards nor header are folded.
- Given a revision and the right to save the deck, when I choose Open … as a draft, then the editor opens that list and saving makes a new revision.
- Given Claude, when it runs `deck history ID` or `deck revision ID N`, then the same revisions print, a deleted deck's included.

Evidence:
- `decklab/web/editor-lines.js`: removedRow, undoRemove; `decklab/web/editor.js`: undoLast
- `decklab/web/history.js`: historyDraw, historyFolded, showRevisionEditor
- `decklab/lib/api/history.py`: deck_history, deck_revision
- `decklab/db/inv_decks.py`: _history, _revision
- `decklab/tests/test_editor_ui.py`: test_ctrl_z_takes_back_each_change

**E2-S15** · User1 · must · M · built

As one of two people (plus Claude) editing the household's decks, I want my unsaved changes kept and never overwritten by someone else's save, so that no work is lost when two of us edit the same deck.

- Given unsaved changes, when I leave and come back on the same device, then the draft is kept per person, deck and list.
- Given storage is blocked, when I try to leave, then the editor warns and asks me to save or discard.
- Given someone saved the deck after I opened it, when I save, then it is refused (409) naming who and when, with 'Load the latest and re-apply my changes'.
- Given Claude, when `deck push --expect N` names an old revision, then nothing is written.

Evidence:
- `decklab/web/editor-drafts.js`: draftKey, saveDraft; `decklab/web/editor.js`: confirmLeave
- `decklab/web/editor-save.js`: showConflict, reapplyLatest
- `decklab/lib/api/commits.py`: _conflict
- `decklab/db/inv_decks.py`: expected
- `decklab/tests/test_deck_saving_db.py`: test_the_409_names_who_saved_it_from_the_revisions

**E2-S16** · Matt · could · L · partial

Awaiting: phone, ipad

As a multi-device deck builder, I want to pick up an unsaved edit on another device, so that I can start on the iPad and finish at the PC.

- Given an unsaved draft on one device, when I open the same deck and list on another device as the same profile, then I am offered that draft.
- Given a draft on two devices, when I open one, then I am told which is newer and can choose.
- Given a draft is saved or discarded, when I look on the other device, then it is gone there too.

Evidence:
- `decklab/web/editor-drafts.js`: draftKey, saveDraft, readDraft (drafts only in the browser's storage)

Gap (before 2026-10-29): there was no server-side draft store and no drafts API; nothing was shared between devices.

First slice (reserve review, 2026-10-28): an explicit Save draft for later action and same-profile restore/discard, with a revision token so two clients cannot silently overwrite each other's draft. Store drafts privately per profile and deck; recheck deck access on every read and write. Preserve local drafts, show the saved deck revision they started from, and keep publishing a deck as its existing separate reviewed save. Two simulated clients cover the first slice; real-device acceptance and any live migration follow separately.

Now (2026-10-29, first slice): [drafts kept for later](../HISTORY.md#drafts-kept-for-later-2026-10-29-e2-s16-first-slice). Migration `0018_deck_drafts.sql` (written, not applied) adds `deck_draft`, one row per profile, deck and list with a revision that only grows; a discard leaves a tombstone, deleting the profile or deck removes its drafts, a rename carries them, and drafts are neither audited nor in the general export (a member's removal fingerprints, locks and deletes them). `GET`/`POST /api/deck/draft` (`lib/api/deck_drafts.py`) answer only the named viewer's own draft (nobody else's, an admin's or a script's), check the deck's visibility first (a hidden deck's 404), need deck.edit to keep one, and refuse a stale revision with 409. The server records which saved revision the draft started from. The full editor's ▾ menu has **Save draft for later**; opening the same deck and list on another device offers **Resume it** or **Discard it**, with the device, time, starting revision and which of it and this device's unsaved changes is newer; resuming rebases as a local draft does, and saving the deck clears the kept draft it resumed or kept (remembered in that device's own draft across reopening). Without the migration the read answers `available: false` and the editor behaves as before. Evidence: `state/deck_drafts.py`, `state/pg_deck_drafts.py`, MemoryStore, `web/editor-kept-drafts.js`, `tests/test_state_contract.py`, `tests/test_deck_drafts.py`, `tests/test_editor_kept_drafts_ui.py`, `tests/test_space_remove_preview.py`.

Second slice (2026-10-29): [the Quick edit and new decks](../HISTORY.md#drafts-kept-for-later-in-the-quick-edit-and-for-new-decks-2026-10-29-e2-s16-second-slice). The phone's Quick edit has **Save draft for later** in a ▾ shown only while there is a draft to keep. A never-saved new deck's draft is kept per profile, space and source deck (migration `0019_new_deck_drafts.sql`, written, not applied) through `GET`/`POST /api/deck/new-draft`, which ask on every read and write that the viewer may see the space and add decks to it (no admin override) and may see the deck it copies, before any draft is read; Create clears it from every device. Evidence: `lib/api/deck_drafts.py` (new_draft_view, save_new_draft), `state/pg_deck_drafts.py`, `web/editor-kept-drafts.js` (keptDraftAt), `web/editor-screen.js` (drawBar), `tests/test_deck_drafts.py`, `tests/test_editor_kept_drafts_ui.py`, `tests/test_space_export.py`, `tests/test_space_apply.py`.

Remaining (2026-11-11): acceptance on the household's real devices. TODO's recorded setup receipt already lists migrations 0018 and 0019 as applied by 2026-10-30; this goal performed no live migration. Check same-profile resume, competing kept/local drafts and save/discard across the actual household devices. Simulated clients do not establish touch/Safari or device durability acceptance.

**E2-S19** · User1 · could · S · built

As a home player looking at a deck Played by the other person, I want to try a change without saving it, so that I can suggest an improvement or see how it would play.

- Given a deck I may see but not edit and a screen 600px or wider, when I tap Try a change, then the editor opens without Save.
- Given changes in Try a change, when the checks run, then I see the same warnings, and owned counts show only if I may see the deck's space's inventory.
- Given a phone under 600px, when I view such a deck, then Try a change isn't offered, since testing a change against other decks needs the full editor.

Evidence:
- `decklab/web/editor-deckpage.js`: deckActions
- `decklab/lib/api/editor.py`: check_draft
- `decklab/tests/test_accounts_ui.py`: test_deck_page_offers_edit_only_on_decks_the_visitor_may_change
- `decklab/tests/test_api_permissions.py`: test_a_drafts_counts_come_only_from_a_pool_it_sees

**E2-S20** · Matt · should · M · built

As a deck builder finishing a deck, I want to set a deck's status, player, archetype, built version, sleeves and deck box while editing, so that the deck's header matches the physical deck.

- Given Deck details, when I set Status, Played by (home only), Archetype and Target bracket, then they are saved in the header lines.
- Given a building or built home deck, when I open the Sleeves or Deck box picker, then tiles show only accessories its player may use (their own and shared), with '75 needed · 100 owned · 25 spare', and a design other holders also use says "Also used by X" and can still be chosen.
- Given I move a deck from Built back to Building, when I save, then Built version, Sleeves and Deck box are removed.
- Given a person's deck, when it is saved with Played by, Sleeves or Deck box, then the save is refused.

Decided (Matt, 2026-10-13): one sleeve design may sleeve several decks; it's up to the players not to play two of them at once.

Evidence:
- `decklab/web/editor-details.js`: detailsPart, sleevesField, deckBoxField, kitTile
- `decklab/web/editor.js`: kitTaken
- `decklab/web/accessories.js`: accTakenWords, pickKit, kitChip
- `decklab/lib/api/drafts.py`: _read_draft (clears Built version and kit on Building; refuses a person's deck's Played by, Sleeves, Deck box)
- `decklab/tests/test_editor_contracts.py`: test_a_design_or_colour_another_holder_has_is_no_warning

**E2-S21** · Tournament grinder · wont · S · not_wanted

As a tournament grinder, I want legality and ban warnings on casual 60-card decks, so that decks stay tournament-legal.

- Given a casual 60-card deck, when it is checked, then no legality or ban badge or warning appears; only Commander decks get the ban list, colour identity and bracket checks.

Decided (Matt, 2026-09-26): casual decks ignore ban lists and format legality; any card ever printed is fine.

Evidence:
- `AGENTS.md`: How Magic gets played
- `decklab/lib/stats/__init__.py`: deck_rules

<a id="e2-s22"></a>

**E2-S22** · User1 · must · M · partial

Awaiting: phone, ipad

As a themed-deck player who uses Deck Lab mostly on a phone (and Matt on a tablet), I want the pages, especially saving an edit, the Quick edit's keyboard and menus, swiping in the card viewer and Receive delivery, safe areas and Add to Home Screen, checked and passing on the real iPhone 15 Pro, iPhone 17 Pro and M2 11-inch iPad test devices, so that I can trust a save made on my phone and use Deck Lab like an app.

- Given Deck Lab added to the Home Screen on an iPhone 15 Pro and an iPhone 17 Pro, when it is opened, then it runs standalone with the top bar and tab bar clear of the notch, Dynamic Island and home indicator.
- Given a deck open in the Quick edit on a real iPhone, when a card count is changed and saved with the on-screen keyboard open, then the save button stays reachable, the save succeeds, and the change shows in the deck's History.
- Given the Quick edit on a real iPhone, when I open Add cards with the keyboard up, then its search sheet stays above the keyboard; and when I use a line's ⋯ menu, then I can change the printing, move it to another section or remove it.
- Given the card viewer or Receive delivery on a real phone or the M2 11-inch iPad, when the user swipes left and right, then it moves one card at a time without scrolling the page behind it or going back in the browser.
- Given a Commander deck's Overview on a real iPhone, when it opens, then the bracket sentence (E9-S05) shows without scrolling.
- Given the device pass is done, when its results are recorded, then each failed check is fixed or entered as a known issue.

Decided (Matt, 2026-10-13): User1 uses Deck Lab on her phone, which makes this check matter more.

Now: Passed on the iPhone 15 Pro and M2 iPad in portrait and landscape, plus the 15 Pro's quantity field, keyboard-open Save, History, viewer swipes and the Safari Share fix (2026-10-15, [HISTORY.md, Real-device acceptance: first checks](../HISTORY.md#real-device-acceptance-first-checks-2026-10-15)). The [Safari Simulator suite](../safari/EVIDENCE.md) passes all six device and orientation configurations; use it for repeat regressions.

Evidence:
- `decklab/safari/EVIDENCE.md`
- `decklab/PLAN.md`: Still to do 10, "Phones and the iPad themselves"

Gap: Still to check on the real devices: the receipt panel's navigation and Close before the image and its swipe margins, the Quick edit's Add cards sheet with the keyboard and its ⋯ menu, keyboard-open Save and Home Screen use on the iPad, the Commander bracket sentence's place on the phone (E9-S05), and everything on the iPhone 17 Pro.

**E2-S23** · Matt · could · S · built

As a deck builder, I want a Considering list kept with each deck, so that cards I might add stay with the deck without counting in its lists, tables or packing.

- Given a deck, when cards are added to its Considering list, then they are saved with the deck, outside the Planned and Play-now lists, and never counted as needed, missing or in use.
- Given a card on the Considering list, when it is moved into the Planned list, then it leaves Considering in the same save.
- Given the Considering list, when it is shown, then each card says whether a copy is free in the pool.

Decided (Matt, 2026-10-27): added from the comparison with Moxfield's maybeboard.

Now: Built 2026-10-28 ([Considering list](../HISTORY.md#considering-list-2026-10-28-e2-s23)): a `## Considering` block of card lines is read beside the Planned and Play-now lists, so no table, pool, packing, sleeve, stats, tokens, Forge, print, box-check or `deck_line` reader counts it. The Cards tab lists it with each card's free copies (only to viewers who see the collection) and adds, removes or moves a card into the Planned list or sideboard, each one save (`POST /api/deck/considering`): a move is checked as a new Planned line, so a misspelled Considering name (only `deck push` writes one, and push names it) never reaches the Planned list; after a move, or a save with warnings or other decks' tables out of date, the deck page's box about the save shows them; Remove has an Undo toast.
E2-S26 supplies saved-deck Considering CRUD, local drafts, normal Save and atomic Planned/sideboard draft moves in full and Quick edit. `deck_line` SQL intentionally leaves Considering cards out.

Evidence:
- `decklab/lib/decks/considering.py`; `deckfile.py` parse_deck, `render.py` render_deck_file, `edit.py` apply_edit
- `decklab/lib/api/considering.py` (view, save_considering); `deck_page.py` deck_view; `drafts.py` _read_draft (known_considering); `saving.py` save_deck
- `decklab/web/deck-considering.js` (saveConsidering, removeConsidering); `decklab/db/inv_decks.py` after_notes
- `decklab/tests/test_deck_considering.py`, `decklab/tests/test_deck_considering_ui.py`, `decklab/tests/test_cli_write_previews.py`

Editor integration is separate ready work in E2-S26; this story's original first slice is built.

**E2-S24** · Matt · could · M · built

As a deck builder, especially for Commander, I want to tag a deck's cards with my own categories (ramp, draw, removal, win condition) and see the count per category, so that I can check a deck's balance at a glance.

- Given a deck's list, when a card is given a category, then it is saved with the deck and the list can be grouped by category instead of card type.
- Given a deck with categories, when its Stats open, then each category's card count shows.
- Given a card without a category, when the list is grouped by category, then it shows under Uncategorised.

Decided (Matt, 2026-10-27): added from the comparison with Archidekt's categories and Moxfield's tags.

Now (2026-10-28): [built](../HISTORY.md#own-card-categories-in-a-deck-2026-10-28-e2-s24): a decklist line may end with Moxfield's tag form, `1 Sol Ring (CMM) 410 #Ramp` (one per line; a Moxfield card with several tags keeps its first, and a paste says so). The parser keeps it as the line's category, saves write it back, and it's never part of the card's identity, so tables, pools, packing, the Assembled snapshot and Forge read the line without it. The editor's ⋯ > Category… sets or clears it (the deck's other categories offered), and a category-only save (named in the review sheet's "Changes to your categories") adds no "Decklist changed" line and leaves the table alone; a pasted Moxfield list keeps its tags. Considering lines (E2-S23) hold one too, and the Considering list's add, remove and move saves keep every line's category. The Cards tab's Group by Type | Category groups the 99 or main deck by category (Uncategorised last), the Stats tab's Your categories counts each one's copies in the Commander and Deck (a card's copies split across categories counted under each line's own), and the Chance to draw panel has a button per category that ticks every card with a copy in it.

Evidence:
- `decklab/lib/decks/decklist.py`: TAG_RE, _split_tags, tag_count, clean_category, DeckLine.category (compare=False), parse_line, format_line(category=False), categories
- `decklab/lib/decks/edit.py` apply_edit's "categories" and "considering" changes and `render.py` _block_text and _considering_edits (categories compared, DeckLine equality leaving them out); `api/considering.py` _page_line; `assembled.py` _value and `api/assembly_sections.py` task_key leave categories out
- `decklab/lib/api/drafts.py` _read_line (a line's "category", blocked when a line can't hold it), `card_lookup.py` _line_json ("category" only when set), `editor.py` parse_list
- `decklab/web/deck-categories.js`: categoryGroups, cardsGroupingToggle, categoryCounts, categoriesPanel, oddsCategoryButtons, openCategorySheet; `editor.js` newLine/sendLine/listSignature/categoryChanges, `editor-save.js` saveNow and reviewSave (changes.categories), `editor-lines.js` the ⋯ menu and categoryTag, `deck.js` deckGroups(data, by) and mergedLines(lines, byCategory)
- `decklab/tests/test_deck_categories.py`, `test_editor_ui.py` (a categories-only check saves); the goldens' "category-defaults" (`decklab/tests/golden_p4.py`)

Gap: One category per card (Archidekt and Moxfield allow several; a pasted card's extra tags are dropped); the `deck_line` table has no category column, so SQL can't ask which cards are tagged Ramp; product and pairing lists have none.

**E2-S25** · Matt · could · M · built

As a deck builder building from the pool, I want to search cards by rules text and type line (Scryfall-style terms such as `o:treasure t:creature`), so that I can find owned cards that do what a deck needs.

- Given the editor's card finder, when I type rules-text or type-line terms, then cards matching them show, with the existing colour, type and mana value filters still applying.
- Given the finder's My collection scope, when I search by rules text, then only cards with a copy free for this deck show.
- Given an unknown search term, when I search, then the finder says which term it didn't understand.

Decided (Matt, 2026-10-27): added from the comparison with Archidekt, Moxfield and TopDecked.

Now (2026-10-27): [built](../HISTORY.md#rules-text-and-type-line-search-2026-10-27-e2-s25): `o:` and `t:` terms (words or quoted phrases, all to match) beside the name words, in both scopes and with the filters; an unknown term is named back.

Evidence:
- `decklab/lib/api/editor.py`: find_cards, _find_terms (the terms, an unknown one as a 400 naming it), _term_fits (every face's type line and rules text, `~` for the card's name), _fits
- `decklab/web/editor-cards.js`: lookUp (an unknown term's message as it is, no close spellings after terms), hasFindTerms, the search box's tooltip
- `decklab/tests/test_editor_writeup.py`: FindCardsTests (terms, phrases, filters, My collection, unknown terms, a colon in a card name)

---

**E2-S26** · Matt · could · M · built

As a deck builder using the editor, I want to work on Considering alongside the deck's lists, so that I can collect alternatives and try them without leaving or saving my current edit.

- Given the full editor or Quick edit, when Considering is chosen, then its saved cards can be added, removed and changed without counting in Planned or Play-now.
- Given a Considering card, when it moves into Planned or its sideboard, then it leaves Considering and enters that section in the same draft change, which Undo can reverse.
- Given an unsaved edit, when a local draft is resumed or the edit is checked and saved, then Considering is preserved alongside the other lists in the same reviewed deck save.
- Given only Considering changes, then collection availability, packing, sleeve counts and the Decklist changed mark are unaffected; existing deck edit and inventory-read permissions still apply.

Built 2026-10-28: saved decks have a separate Considering area in full and Quick edit, with CRUD, local drafts/history/Undo, rebase, discard, check/review and normal Save. Alternatives remain outside playable counts, availability, packing and Forge. Missing legacy data and explicit empty arrays retain their distinct meanings; unknown baselines survive persistence until fetched.

Move to Planned or its sideboard validates the complete proposed pair before changing either list. It preserves every copy and supplied printing/finish/category, then pins checked defaults and commits one draft/Undo step. Play-now editors keep separate Planned state, so hidden Planned-only changes stay dirty and savable without starting or changing Play-now. Save/check use one existing atomic deck save.

Linked rebases compare complete pairs instead of replaying quantity deltas. Already-applied outcomes become clean; divergent latest data requires SHA/pair-bound acknowledgment of both complete replacement lists. Missing capabilities retain the local pair. Stale/detached controls, late checks/reloads/saves and replaced acknowledgment controls cannot authorize another state.

Evidence:
- `editor-considering.js` and thin editor/save/screen hooks: separate lifecycle and normalized reviews, preflight fidelity, linked pair/acceptance state and owned-editor target hydration/errors. No new route, loader or backend mutation path was needed for promotions.
- First-slice evidence: 33 new UI and nine backend cases, affected regressions and root's 161-case joint integration passed without skips.
- Promotion evidence: 31 new UI, 11 backend and affected regressions passed. Root's final promotion/first-slice/contracts integration passed 129 tests with no skips. Independent and root review, Ruff, syntax, diff and source-length checks are clear; editor.js is 1,198 lines.

New-deck controls wait until its first save. Browser/device and live-runtime acceptance remain unverified; no real-data save, database connection or Forge game qualified this work. See [HISTORY.md](../HISTORY.md#atomic-considering-draft-moves-2026-10-28-e2-s26).

**E2-S27** · User1 · could · S · built

As a beginner who learns a deck from its How to play guide, I want the guide to point out cards it mentions that have since left the deck, so that I don't plan around a card that isn't in my box.

- Given a deck whose saved revisions held a card now absent from both lists, when the guide text names it as a whole word, then How to play shows 'The guide mentions N cards no longer in the deck: A, B'.
- Given only current cards are named, then no note shows.
- Given a card name that is a common word but was never in the deck, then it is never flagged.

Now: built 2026-10-29 ([HISTORY.md](../HISTORY.md#departed-cards-in-how-to-play-2026-10-29-e2-s27)). GET /api/deck's `guide.departed` (`lib/api/guide.py` `departed_cards`) names the cards the guide's topics mention as whole words, case and all (a double-faced card by its front face too; longest name first, as the page's card links, so a departed "Forest" inside a current "Snow-Covered Forest" isn't flagged), that any of the deck's own latest 100 saved revisions held in its Planned or Play-now list and neither of today's lists holds: `{names, count}` in the order the guide first names them, at most 30 names. It is None outside the deck's own space (a public deck's readers included) and when the revisions can't be read. How to play shows "The guide mentions N cards no longer in the deck: A, B". Known limits: no browser or device check; a card renamed by Scryfall or written in another case in the guide isn't matched.

**E2-S28** · Matt · could · M · built

As a Commander deck builder trimming to 100, I want one view of my deck's cards with the countable reasons each might be cut, so that I choose cuts from evidence.

- Given a Commander deck, when See EDHREC ideas is set to Cuts, then the Planned list's non-land, non-commander cards show by ascending EDHREC inclusion, with cards absent from the cached page grouped as "Not on EDHREC's page for this commander", never as 0%.
- Given a card in a role above the Command Zone target, or one Forge marks stuck or never cast at E3-S15's game thresholds, when its row shows, then it names that reason as evidence, and no single worst card is named.
- Given a viewer who may change the deck, when a row is opened, then it offers Move to Considering and Test this swap; nothing is cut automatically.
- Given a Commander draft over 100 cards, when the editor shows it, then it says "N over 100" and links to the view.

Gap: no cut ranking exists. EDHREC ideas (E9-S07) only adds, role targets (E9-S26) only count on the Stats tab, and only never-cast cards have a next step (E3-S15, E3-S25); Considering is E2-S23 and E2-S26. A precon upgrade view is also unbuilt. From the product review of 2026-11-10, compared with Archidekt's EDHREC cuts and DeckCheck's DeckTrim.

First slice: a read-only Cuts filter: `cuts()` in `decklab/lib/edhrec.py`, returned by GET `/api/deck/edhrec` with role chips from `decklab/lib/stats/role_targets.py`, shown in `decklab/web/deck-edhrec.js`; tests in `decklab/tests/test_edhrec.py`.

Built (2026-11-11): Commander EDHREC ideas has a cached-only Cuts view/direct entry for Planned nonlands outside the commander. Known inclusion sorts ascending; absent, listed-without-counts and missing/corrupt-cache groups remain distinct, never guessed0%. Rows show overlapping cited role surpluses and optional current-visible-list settled Forge evidence (800games, nevercast30drawngames, stuck20copies/20%). Over100 drafts review their actual Planned list through a bounded list-only preview. Editable saved rows move to Considering with printing/category preserved in one local Undo step, or choose a free replacement into the existing explicit Test-this-change flow; new drafts first need a saved identity for those actions. Public readers get intrinsic evidence, no actions/inventory/raw CAS receipt. Tracked sheets and callbacks stay in their page/profile/frame.193 focused tests pass (one DB qualification skip), plus54 latest privacy/route checks including whole-response private-kit/table invariance. Full30 strict native captures passed and were inspected at data/ui-review/20261110T194741Z-933e7e05; the final backend-only noneditable receipt fix has focused coverage. No new store/schema, fetch, actual save or Forge game was used.

**E2-S29** · Matt · could · M · built

As a deck builder who tags cards with my own categories, I want Deck Lab to suggest categories for untagged cards, so that I don't tag every Sol Ring by hand.

- Given an editor draft with uncategorised lines, when Suggest categories is chosen, then a review list proposes one category per line from the roles Deck Lab derives (ramp, draw, removal, counterspell, board wipe), each line untickable, a multi-role card given one by a fixed priority.
- Given the review is applied, when the deck is saved, then only uncategorised lines have changed, as one Undo step, and the save is categories-only: no "Decklist changed" line and no table rewrite.
- Given a card the space's other decks tag, when its Category sheet opens, then that category is offered, from the viewer's own space only.
- Given saved decks with categories, when `python -m decklab.db sql` reads `deck_line`, then a category column says which lines are tagged Ramp.

Gap: categories are set by hand, one per line (E2-S24, whose Gap records the missing `deck_line` column). Role counts (E9-S26) are never written into categories, and nothing remembers a card's category across decks. Several categories per card stays out: it changes the deck text format. From the product review of 2026-11-10, compared with Moxfield's global tags and Archidekt's automatic categories.

First slice: Suggest categories, with no schema or text-format change: a role-to-category mapping in a new `decklab/lib/stats/category_suggest.py`, exposed through `decklab/lib/api/card_lookup.py`, and a review sheet in `decklab/web/deck-categories.js`; tests in `decklab/tests/test_deck_categories.py`.

Built (2026-11-11): Suggest categories explicitly reviews only untagged current-list lines, with untickable proposals and the explained Board wipe/Counterspell/Removal/Draw/Ramp priority. Applying is one local Undo; normal categories-only Save changes no decklist marker or availability table. Remembered choices load on demand from the viewer's actual own space's other decks, returning labels only with no deck identities/counts and no Public/admin override. Existing visible deck labels remain intrinsic list metadata. Page/person/route/sheet/frame/line checks reject stale or detached callbacks. Migration0027 adds nullable deck_line.category; a canonical-parser hook validates all legacy line identities before category-only projection and one maintenance audit in the schema transaction. Old-schema writers remain compatible, mismatches give check guidance, and failed backfills roll back schema/audit/receipt. Ten focused checks pass (one guarded PG class skip),56 category/route/web and74 existing category/core/inventory checks pass (overlap; nine skips in latter); four disposable-PG save/backfill/check/export/rollback cases are included for CI. No actual migration, database save or external metadata fetch was performed.

**E2-S30** · Matt · could · S · built

As a deck builder whose Planned list names particular printings, I want the deck page to say when I own a card only in another printing, so that I know which listed printings I don't have.

- Given a Planned-list card whose every line names one printing and finish, and whose copies are owned or on the way, when the Cards tab or price table shows it, then a quiet note says whether the space has that printing or only another, such as "Own another printing (FDN 227)".
- Given such a note, when the deck is read, then it is no warning, banner or status, and no count, reservation, table or saved text has changed.
- Given a viewer who may not see the deck's space's inventory, when the deck is read, then the answer carries no such fields.
- Given a built deck with a Printings in box record, when a card that record names is shown, then it has no note, and no note says a copy is free.

Gap: no deck-page mark compares a line's named printing with the collection. E5-S31 (built) shows as-listed prices for missing copies only. A per-deck printing preference and an exact-printing queue action are left out. From the product review of 2026-11-10, compared with Moxfield's collection check and ManaBox's missing-card matching.

Built 2026-11-10: `lib/listed_prices.py` `annotate_owned` (called by `pool.compare` for a Planned list only, with `pool.printing_counts` of the deck's space and the names in the deck's own effective Printings in box record left out) adds `own_printing` (`listed`/`other`), `own_printing_label`, `own_printing_more` and `own_printing_on_the_way` to live rows with copies owned or on the way whose every line names one printing and finish of that card. `web/deck-availability.js` `ownPrintingWords`; the Cards tab's card marks (`deck.js`) show a plain "Own another printing (M19 314)" chip, the card viewer and the price table (`deck-prices.js`) both states ("Own the listed printing (…)", "… on the way"). No count, total, banner, table or saved text changes; no wording about free copies; viewers without `sees_inventory` get no `owned` rows, so no fields. Choices made: the label on "other" names the other printing the space has most copies of (collection before incoming), with "and N more"; the list itself shows only the "another" case, to stay quiet; the editor's missing list isn't given the note. Left out as the story says: a per-deck printing preference and an exact-printing queue action. See [HISTORY.md](../HISTORY.md#the-printing-you-own-of-a-card-your-list-names-2026-11-10-e2-s30).

First slice: extend E5-S31's annotation to owned rows in `decklab/lib/listed_prices.py`, using `printing_counts` in `decklab/lib/pool.py` for live rows only, and render the note in `decklab/web/deck-prices.js` and `decklab/web/deck-availability.js`; tests beside `decklab/tests/test_listed_prices.py`.

**E2-S31** · Matt · could · M · built

As a deck builder who reuses groups of cards, I want to add chosen cards from another deck with a preview checked against the pool, so that I see which copies are free first.

- Given the editor of an existing deck, when Add cards from another deck is chosen, then a deck of the same space is picked and its lines show as a tickable list.
- Given that preview, or Paste a list's, when a viewer who may see the space's inventory opens it, then each card is marked free, in use, on the way or to buy, naming a hidden deck only as "one of the home decks".
- Given a Commander draft, when the preview opens, then cards outside the commander's colour identity or already in the list start unticked.
- Given ticked cards, when they are applied, then they join the draft as one Undo step, saved only by the normal Save.

Gap: an existing deck can't pull cards from another deck (Start from another deck needs an empty new deck), and Paste a list's preview has no pool marks or identity filter, though EDHREC ideas (E9-S07) and the finder (E2-S25) have both. No saved, named card bundle exists. From the product review of 2026-11-10, compared with Moxfield's Packages. Needs Matt's decision: whether stored, space-private bundles are wanted at all.

First slice: no new storage: "Add cards from another deck…" in `decklab/web/editor-import.js`, reusing the marks and identity test of `decklab/web/editor-edhrec.js` and `decklab/lib/api/editor.py`; tests in `decklab/tests/test_editor_ui.py`.

Built (2026-11-11): existing editors can choose another same-space real deck and review ticked cards with printing/finish/category retained. Paste uses the same per-line selection and independently guarded name-level pool facts, with generic hidden-holder names and no price lookup/exact-printing promise. Add allocates remaining physical/incoming copies after current draft demand and earlier selected rows; unchecked rows consume none, Replace starts from selected demand, and held incoming copies are not promised. Marks update in place with mode/selection. Commander duplicate/outside/unknown-identity defaults are unticked, preserving basic/own-text copy exceptions through existing rules. Applying is one normal Undo and only normal Save persists; no bundles or new storage. Page/person/frame/text/signature/connected-control and initial readOnly-mode guards prevent stale mutations while preserving Public Try a change drafts.257 initial regressions,210 revised editor/API/category/web and17 latest owned checks pass;56 latest import/manifest/reference/order checks also pass (overlap). Public-without-inventory whole responses stay invariant under hidden collection changes; stale inventory withholds marks. No actual save, collection write, metadata fetch or URL import was made.

**E2-S32** · Matt · could · M · built

As a deck builder moving lists between Deck Lab and other tools, I want exports that keep everything Deck Lab's paste reads and imports that accept more formats, so that nothing is lost or retyped.

- Given a deck with categories or foil and etched lines, when Copy with categories is chosen, then each line carries its finish mark and `#Category`, and pasting that text back gives the same lines.
- Given an Archidekt, Dragon Shield, Delver Lens or TCGplayer collection CSV, or a header-less text list of `qty name (SET) number` lines, when it is chosen on the Collection page's import, then it reaches the existing preview with unknown conditions and languages left blank.
- Given a file in none of the known layouts, when it is chosen, then the refusal names every layout accepted.

Built 2026-11-11 for offline files: deck exports retain foil/etched and bare-set printing details, with an explicit scoped Copy with categories action that round-trips tags. Collection import recognizes Archidekt, Dragon Shield, supported Delver presets, TCGplayer layouts and headerless quantity/name/set/number lists through the existing guarded preview/one-change apply. Comma/tab/semicolon and separator preambles preserve original line numbers, source groups and raw text. Unknown conditions/languages stay blank, contradictory finishes and ID-only layouts require review, and unknown layouts list every accepted format. Paid-price/folder/location values are never interpreted, summed or put in inventory fields; raw provenance remains private.

Evidence:235 broad export/import/group/scan/filing/deck-page checks and33 latest focused checks pass (overlap, one guarded DB skip). Disposable-PostgreSQL cases cover original raw bytes, one audit per import, no deck rows and explicit problem selection/refusal; real DB qualification awaits CI. Source links in collection_import_formats.py identify published/firsthand headers and developer presets, never personal rows. URL imports, external-ID lookup and storage-location import policy remain excluded; no outbound import, new schema or actual inventory write occurs. From the product review of 2026-11-10.

**E2-S33** · Matt · could · M · built

As a player improving an existing casual 60-card deck, I want Deck Lab to suggest the smallest change that addresses my goal using cards I can play tonight, so that I can learn what the change does without rebuilding the deck.

- Given an existing 60-card deck, when I ask for suggestions, then I state what I want to improve and which cards are off-limits; no suggestion cuts an off-limits card.
- Given the deck's Considering list, when additions are suggested, then they start from that list and use only enough free copies physically on hand in the deck's own space, excluding incoming cards and copies held by other built decks or intact products. The resulting list keeps its size and follows casual deck rules (normally at most four copies except basic lands, with no format or ban-list filter).
- Given a useful recommendation, then it proposes explicit cuts and additions with quantities: one copy out and one in by default, up to two out and two in when they test one idea or a small package. Two copies of the same card are one idea; the cap is not a target, and no suitable change is a valid answer.
- Given a proposal, then it explains how it addresses the stated goal and what is given up, as an expectation to try rather than a measured improvement. For example, replacing two expensive spells with two free Preordains could smooth early draws at the cost of late-game punch.
- Given a proposal, then I can try it at the table or explicitly review it through the existing editor and Test this change flow. Asking for suggestions never starts games or saves a deck; applying a reviewed draft still uses normal check/Save and existing test permissions.
- Given a viewer who cannot see the deck's space's inventory, then no availability-based suggestion is returned; existing deck visibility, edit and inventory-read rules apply, and no other space's cards or hidden deck names are exposed.

Requested 2026-11-17: "suggest two swaps I can actually play tonight", clarified as the smallest useful change, one by default and two when they work together. Three-card changes and broader deck rebuilding are outside the first scope.

Dependencies already built: Considering (E2-S23, E2-S26), free-copy replacement checks (E3-S25) and the editor's explicit Test this change flow (E3-S11, E3-S30). Those provide candidates, availability and testing; none recommends goal-based cuts and additions together. Commander cut evidence (E2-S28) is a separate feature.

Built (2026-11-17): the Planned list's Cards tab offers **Suggest a small swap…** under Considering on an editable saved casual deck with exactly 60 main-deck cards. Choose Get going sooner, Draw more cards or Find more answers, protect cuts with Keep these cards, then explicitly Suggest. The read-only POST `/api/deck/small-swaps` returns up to three alternative ideas, each one cut/add copy by default and optionally two copies of that same idea. Mana value, broad card type and existing role tags provide bounded reasons and trade-offs; these are hypotheses, never measured improvements. Different-card synergy packages are not inferred.

The deck's own space's physical copies supply candidates after incoming cards, other built/intact holds, all selected-list sections and current physical stand-ins are accounted for. Unknown list cards or incomplete inventory withhold suggestions. Casual copy exceptions are respected without a format/ban-list filter. Public deck/collection switches do not disclose private free-copy deductions; only actual own-space viewers or scripts receive them. Each addition retains its concrete Considering printing, finish and category.

Review fixes (2026-11-17): the mana gate checks cost symbols as well as card colours, so devoid cannot hide an off-colour requirement. Mandatory colourless, snow and unknown cost symbols are withheld until their sources can be qualified. Considering candidates pass the editor's new Planned-line checks before ranking and deduplication, so malformed printings, unsupported finishes and non-playable printings cannot hide valid alternatives. Setless source details stay unchanged for the linked move. Six additional regression checks pass with the 85-check focused suite; the original native/browser and physical-device boundaries remain.

Review in editor and Test this change fetch the current saved deck and refuse a changed hash, then create one linked local Planned/Considering draft. Existing unsaved changes require explicit replacement, and normal draft restore, Undo, rebase, check/Save and test permissions remain in charge. Page/profile/route/sheet/footer/request/quantity guards reject stale callbacks. A suggestion never saves, starts a game or changes inventory. The initial implementation is checked with synthetic API, fixture-pool, UI and rendered-browser scenarios; no household data write, actual Forge run or deployment is used. Physical device/table acceptance remains unverified. See [HISTORY.md](../HISTORY.md#small-swaps-from-considering-2026-11-17-e2-s33).

Evidence: `lib/decks/small_swaps.py`, `lib/api/small_swaps.py`, `web/deck-small-swaps.js`; `test_small_swaps.py`, `test_small_swaps_api.py`, `test_deck_small_swaps_ui.py`, `test_deck_small_swaps_draft_ui.py` and the headless `small-swaps` review suite. The 217 focused fixture checks and 12 strict native cases pass; source, story-count and public-repo audits pass.

---

<a id="e2-s34"></a>

**E2-S34** · Matt · should · M · built

As a Commander player waiting on a few cards, I want one draft of the deck I can sleeve tonight, so that I can decide which cards are worth buying after I have played it.

- Given a saved Commander list with confirmed shortages, when I ask for a Play-now draft, then it proposes stand-ins from physically free copies in my space, counting each copy once across the list. The commanders and any cards I lock stay in place.
- Given a proposed stand-in, then the review shows what it replaces, why it fits, and any change to the deck's roles, curve or mana. The review names any shortages it could not fill and shows the resulting Commander checks.
- Given I accept the selection, then it opens one Play-now editor draft with one Undo step and the regular check and Save. The Planned list remains available for the intended build.

**Gap.** E2-S06 starts Play-now as a copy of Planned and E2-S07 suggests a stand-in for one missing line at a time. E9-S39 starts a fresh deck from free copies. A player who already has a list still has to resolve each shortage individually.

**First slice.** Reuse the existing stand-in and pool checks in one preview for a saved Commander deck. Allocate available copies across the reviewed rows and test held, lent and incoming copies, insufficient stock, locked cards and saving the reviewed draft. Use fixture lists and inventory for the first checks.

**Now (2026-11-21).** Draft from free copies on a saved Commander's Play-now editor reviews shortages together, including unmatched and protected cards. Update preview applies changes to the locks. Use this draft creates one Undo step and leaves the regular check and Save available.

<a id="e2-s35"></a>

**E2-S35** · Space members · could · M · built

As a player sent a deck link by a friend, I want to open it in Deck Lab's import review, so that I can see which cards I can use and which I would need to get.

- Given a public Moxfield or Archidekt deck link, when I import it, then the existing review shows the cards in their sections and preserves printing and category details where the source supplies them and the importer supports them.
- Given I can see my space's inventory, then each recognized line shows the same free, held, on-the-way or to-buy information as the paste preview. I can apply my selection as an editor draft and check and save it there.
- Given the link is unsupported, private or unavailable, then the sheet explains the failure and offers Paste a list while keeping my current draft.

**Gap.** E2-S31 reviews pasted lists and selections from a saved Deck Lab deck. E2-S32 covers export round trips and offline collection files. A link shared in chat still needs to be opened and exported outside Deck Lab. [ManaBox import guide](https://www.manabox.app/guides/decks/import-export/)

**First slice.** Add reviewed link import for the two supported providers. Use fixtures for public responses, unavailable lists and retained drafts. Keep the provider lookup limited to public decklists and use the existing per-space review when showing collection facts.

**Now (2026-11-21).** Import a deck link from the editor's list import or a new deck's starting choices. Public Moxfield and Archidekt lists go through the same card, section and availability review as pasted lists. If a provider cannot supply the list, the editor keeps the draft and offers paste.

## E3: Test a deck

How a player finds out whether a deck works before playing or buying cards: instant stats on the deck page's Stats tab, practice games on the Practice tab, the Testing page (#/matchups, next to Decks since E3-S35) with its Popular decks board, Forge matchups and Rankings (#/matchup for a pair), the field rank and the gauntlet against popular outside decks on the deck page's Testing tab, paired tests of a change from the editor (#/variant), trials of precons the space doesn't own (E3-S39), and the simulations setting on #/settings. Matchups, fields, rankings and tests follow deck privacy: each viewer sees only results whose every side they may see, a member's field is their own space plus Public spaces, and a run may be stopped by whoever started it, anyone whose space's deck it uses, or an admin. Not yet covered: 4-player Commander pods, sideboard testing, comparing real games with Forge's predictions, and members asking for a run while only admins may start one. Forge results are files outside the database's backups by decision, since they can be replayed.

Open: E3-S13, E3-S23.

**E3-S01** · Matt · must · M · built

As a newer player building from the shared pool, I want to know whether a deck's land count, colour sources and curve are sound without doing the maths, so that I fix mana problems before playing or buying.

- Given a deck, when I open its Stats tab, then a verdict strip says in plain words whether the land count is low, slightly low, ok or high against Karsten's formula.
- Given a two-colour deck, when I read the colour sources, then colours stay in WUBRG order and each colour's hardest requirement is shown first with its verdict.
- Given the land-count formula, land-count rule of thumb, colour-source requirements or Commander bracket panel, when I open its source disclosure, then each cited source names its title and recorded date; an unknown date is labelled as unknown, never invented.
- Given the command line, when Claude runs `python -m decklab.lib.stats <deck-id> --json`, then it gets the same numbers.

Now: Built 2026-10-18 ([HISTORY.md, Dated Stats disclosures and guarded CLI receipts](../HISTORY.md#dated-stats-disclosures-and-guarded-cli-receipts-2026-10-18)).

Evidence:
- `decklab/web/stats.js`: statsVerdict, statsSourceCitation, sourcesPanel
- `decklab/lib/stats/colourcheck.py`: _hardest_first, _colour_check
- `decklab/lib/stats/__init__.py`: main (`--json`)
- `decklab/tests/test_stats_sources_ui.py`: test_unknown_dates_are_explicit_in_every_disclosure_and_the_source_list

**E3-S04** · Matt · should · M · built

As a deck builder, I want to know how often a deck mulligans, misses land drops or lacks a colour over many games, so that I can compare mana bases without playing hundreds of hands myself.

- Given a deck, when the Practice tab opens, then practice games report mulligan rate, land drops on time, screw and flood, colours by turn and first 4-drop, on the play and on the draw.
- Given a Commander deck, when the results show, then a multiplayer setup is included.
- Given the simulations setting is Paused, when I open the Practice tab, then practice games still run.
- Given a rule the simulated player follows, when I open its disclosure, then its source is named.

Evidence:
- `decklab/web/practice.js`: mulliganPanel, landDropPanel, stuckPanel, practiceColourPanel, firstBigPanel, practiceAbout
- `decklab/lib/api/practice.py`: goldfish (GET /api/goldfish, not gated by the simulations setting)
- `decklab/lib/goldfish/__init__.py`
- `decklab/tests/test_goldfish.py`: test_commander_free_mulligan_only_in_multiplayer, test_constructed_play_and_draw

**E3-S05** · Matt · must · L · built

As a player who plays 1v1 at home, I want to know which of two decks is stronger, without playing hundreds of games myself, so that I know what to improve before sitting down to play.

- Given two lists of the same format that I may see, when I start a run with Precise, Settle it, Quick look or a set number of games, then Forge plays them and saves the result.
- Given a run choice, when I pick it, then one rough time is shown and my choice follows me to other devices.
- Given four matchups are already playing, when I start another, then it queues.
- Given my run is queued, then its waiting message gives the combined remaining game workload of the runs ahead in that queue, including private runs without naming them. Adaptive budgets say "up to"; unknown sizes stay explicit. This is workload, not an estimated wait or a total across the PC's separate queues.
- Given #/matchups, when I look at the matrix, then each cell shows the latest win rate, with older-list results faded.

Evidence:
- `decklab/web/matchups.js`: runModeChoice, gamesChoice, roughTimeWords, saveGames, saveMode
- `decklab/lib/api/forge_runs.py`: MATCHUPS_AT_ONCE (4, max_queued 10)
- `decklab/web/matchups-overview.js`: matrixDecks, matchupMatrix, pairsOf
- `decklab/lib/api/settings.py`: matchup_mode and matchup_games profile settings
- `python -m decklab.lib.forge play`

Review note: size L bundling run modes, synced choice, queueing and the matrix; could be split.

**E3-S06** · Matt · should · M · built

As a user on any device, I want to see from any page that Forge is playing and how far along it is, and to stop a run, so that I can carry on with other things and stop a run that isn't needed.

- Given a run I may see waits or plays, when I'm on any page, then the top bar shows the run activity icon, and its details show each run's progress, the runs waiting and Stop.
- Given a visible run is queued, then its activity details include the same anonymous workload-ahead summary as its page; no other run's deck, player, result or identifier is disclosed by that summary.
- Given a run is playing, when I open it, then I see progress, the score so far and a live range, with no verdict until the end.
- Given I started a run, or it uses a deck of my space, or I'm an admin, when I press Stop, then the run stops and every finished game is kept; anyone else isn't offered Stop.
- Given the server stops, when it starts again, then checkpointed games are kept and labelled Recovered.

Now: Stop follows deck privacy since 2026-10-18 ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)); since 2026-10-25 the floating pill is an activity icon whose details hold progress and Stop (E11-S30 slice 6, Matt's section 6 decision 3; [HISTORY.md, P1 simulation components](../HISTORY.md#p1-simulation-components-2026-10-25-e11-s30-slice-6)).

Evidence:
- `decklab/web/runs-pill.js`: drawRunsPill, runDetailsParts, openRunDetails, runEntry
- `decklab/web/matchups-detail.js`: liveBox, stopRun
- `decklab/lib/api/forge_runs.py`: _live_range, _job_json, _coord_progress (may_stop from seen.can_stop)
- `decklab/lib/forge/checkpoints.py`: INTERRUPTED
- `decklab/tests/test_matchups_api.py`: test_stopping_a_run_keeps_the_games_it_finished

**E3-S07** · Matt · must · M · built

As a newer player without statistics training, I want a result in plain words, with how far I can trust it, so that I don't misread chance or Forge's mistakes as a real difference.

- Given a finished matchup, when I open it, then it leads with a sentence such as 'wins about 9 in 10' and a bar, with at most one caveat line.
- Given a deck Forge pilots poorly, when I read 'How far to trust these numbers', then a box names the flagged cards.
- Given a Commander result, when I read it, then it says Commander results are indicative only.
- Given results from an older list or an earlier engine, when shown, then they are marked and never pooled with new games.

Decided (Matt, 2026-10-13): this story is Matt's, not User1's; he doesn't think she reads Matchups or Stats.

Evidence:
- `decklab/web/matchups-results.js`: resultPart, caveatLine, trustPart, pilotFlag, COMMANDER_WORDS
- `decklab/web/matchups.js`: plainVerdict, favouriteWords, earlierEngine
- `decklab/web/matchups-detail.js`: earlierBox
- `decklab/tests/test_matchup_verdict.py`: test_the_page_and_the_command_line_say_the_same

**E3-S09** · Matt · must · L · built

As a deck builder, I want to see how a deck does against the decks of its space as a whole and where it ranks, so that I know which deck needs work most.

- Given a deck, when I open Against the field on its Matchups tab, then it shows the win rate against an average deck of its field and a rank with its likely range.
- Given matchups that differ from what the rating predicts, when shown, then they are listed as strong or weak.
- Given I press Play the field with a budget, when it runs, then it adds games where they narrow the answer most and the budget is saved per profile.
- Given a deck of a person's space, when measured on the page, then its field is that space's decks plus Public spaces' decks, and it never joins home's field; the command line's `forge field` keeps home's field.

Now: A member's deck is measured against its own and Public spaces' decks since 2026-10-18 ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)).

Evidence:
- `decklab/web/field.js`: fvHeadline, fvRows, fvPlayBox, fvSaveBudget
- `decklab/lib/api/field_page.py`: _field_options, _field_budget, _answer
- `decklab/lib/forge/field.py`: _field, plan, _alloc_left
- `decklab/tests/test_field_privacy.py`: test_members_field_has_own_and_public_spaces_but_home_field_does_not_auto_add_them, test_cli_default_is_still_homes_field_even_for_a_members_entry
- `decklab/tests/test_field_api.py`: test_the_budget_follows_the_profile

**E3-S10** · Matt · should · M · built

As a deck builder, I want one ranking of every deck of a format, best first, with their ranges, so that I can compare all decks at a glance instead of opening each one.

- Given saved results, when I open Rankings on #/matchups, then every current list of a format that I may see is listed by rating with its likely rank range, from results whose every side I may see.
- Given a list with too few games, when listed, then it is marked unsettled.
- Given a deck left out of the field, when listed, then it says why.
- Given lists with no games connecting them, when ranked, then each connected group is ranked on its own.

Now: Filtered by privacy since 2026-10-18 ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)).

Evidence:
- `decklab/web/matchups-overview.js`: muRefreshRankings, muDrawRankings, muRankingRow
- `decklab/lib/api/rankings.py`: rankings_view (`GET /api/rankings`)
- `decklab/lib/forge/rankings.py`: view, _excluded, _seen_result
- `decklab/tests/test_matchup_rankings_ui.py`: test_every_current_list_remains_visible_with_uncertainty_reasons_and_notes, test_disconnected_groups_sort_only_within_each_group

**E3-S11** · Matt · must · L · built

As a buyer who wants the most improvement per dollar, I want to find out whether swapping a card makes a deck better before I buy or move it, so that I don't spend money or sleeves on changes that do nothing.

- Given a changed main deck of the same size in the editor of a deck of my space, when I tap Test this change, then I can test against the field or one deck, until it's clear or as a Quick look, with a time estimate.
- Given the test runs, when it finishes, then it says Better, Worse, Makes little difference or Not settled yet, with each opponent's difference.
- Given a sideboard-only or size change, when I try to test it, then it is refused with the reason.
- Given a verdict, when I press Save this change, then the editor opens with the tested list, and testing never saves on its own.

Evidence:
- `decklab/web/variant.js`: vtTestState, vtOpenTestSheet, vtVerdictPanel, vtSaveChange, VT_SIDEBOARD, VT_SIZE
- `decklab/lib/forge/variants.py`: SIZE_CHANGED, SIDEBOARD_ONLY, run_test
- `decklab/lib/api/variant_page.py` (starting a test requires the base deck's own space)
- `python -m decklab.lib.forge variant`

**E3-S13** · User1 · could · M · partial

As a member who plays her own decks, I want to start a matchup for my deck, or ask for one, from my phone, so that I can see how my deck does without waiting for Matt to be at the PC.

- Given the simulations setting is Anyone, when I press Play, then my run starts.
- Given the setting is Only admins, when I look at Play, then the reason shows beside it ('Only an admin can start simulations right now.'), naming nobody.
- Given the setting is Only admins, when I ask for a run, then the request waits for an admin to approve.
- Given Paused, when anyone looks, then saved results and stopping still work.

Decided (Matt, 2026-10-13): User1 should be able to ask for a run from the page with Matt approving, but it's wanted, not urgent.

Evidence:
- `decklab/lib/api/simulations.py`: DEFAULT_MODE ('admins'), view
- `decklab/lib/permissions.py`: RUNS_ADMINS
- `decklab/lib/api/guard.py`: require_start
- `decklab/tests/test_api_permissions.py`: test_paused_starts_nothing

Gap: there's no way to ask for a run and no admin approval queue (criterion 3). The setting is all-or-nothing by role, with no per-person grant.

**E3-S14** · Matt · must · S · built

As an admin who also uses the PC for other things, I want to choose who may start simulations and how much of the PC they use, so that the household and members can use Deck Lab without simulations hogging the PC.

- Given Settings, when I pick Only admins, Anyone or Paused, then it is saved in the database and shows in Activity with who set it.
- Given I lower the Forge workers, when runs continue, then each run's next chunk uses the new limit, command-line runs included.
- Given the database can't be read, when someone tries to start, then the last mode read applies, else admins only.
- Given a member opens #/settings, when the page loads, then it says it's for admins.

Evidence:
- `decklab/web/settings.js`: showSettings, SIM_MODE_WORDS
- `decklab/lib/api/simulations.py`: _read (last mode read, else admins), change (saved with the actor)
- `decklab/lib/forge/slots.py`: limit, set_limit
- `decklab/tests/test_activity.py`: test_user1_sees_the_home_space_her_own_wishlist_and_the_simulations_setting
- `python -m decklab.lib.forge slots`

**E3-S15** · Matt · should · M · built

As a player who wants to improve between games, I want to know which cards underperform or never get cast, so that I know what to cut or replace.

- Given saved matchups of a list, when I open the deck's Matchups tab, then 'How its cards played' leads with spells stuck in hand and cards never cast.
- Given fewer than 800 card-log games, when shown, then the numbers are marked early.
- Given a card without 30 games each way, when shown, then it gets no verdict; lands never do.
- Given the card log is off, when shown, then the page says 'Per-card stats are off'.

Evidence:
- `decklab/web/matchups-cards.js`: cardStatsCoverage, cardStatsTable, CARD_STATS_GAMES, CARD_SPLIT_GAMES
- `decklab/lib/forge/cardstats.py`: MIN_CARD_GAMES, MIN_SPLIT_GAMES
- `decklab/web/matchups-overview.js` ('Per-card stats are off')
- `python -m decklab.lib.forge cards`

**E3-S19** · Matt · could · M · built

As a player preparing for games against a much more experienced space member, I want to test my decks against a chosen group of that space member's decks, so that I know which of my decks stands up best.

- Given a space member's deck is Public, when I start a matchup, then I can pick it as an opponent; a private one isn't offered.
- Given several chosen opponents, when I start a group run, then one view shows my deck's average against them.
- Given that space's collection is private, when I view the matchup, then only the list and results show, never its counts.

Evidence:
- `decklab/lib/permissions.py`: sees_deck (own space or Public, no admin override)
- `decklab/web/matchups-overview.js`: matrixDecks (built from the viewer's visible library)
- `decklab/lib/forge/cli_evaluate.py`: `forge field --opponents` (command line only)

Built (2026-11-05, as E3-S31): criterion 2, the group run of chosen opponents and its averaged view, on the Testing tab's Against chosen decks part and `forge field --group`. See E3-S31.

**E3-S20** · Claude Code · should · L · built

As an operator keeping Forge accurate for Matt, I want to replay stale results, check card-script overrides and run experiments without mixing them into real results, so that the numbers stay comparable after every engine change.

- Given an engine change, when I run `replay --dry-run`, then it lists matchups played on another engine with games needed and time.
- Given an experiment spec, when I run `experiment`, then its arms play on the control's games and never mix with matchups.
- Given overrides, when I run `overrides check`, then overrides that no longer match Forge's scripts are reported.
- Given runs from the page, when they play, then at most 4 matchups and 2 field or variant runs play at once, and every Forge process, command-line runs included, takes a slot under the shared worker limit.

Now: the criteria hold. Further experiment games and the next Forge upgrade with its full replay are follow-up work in PLAN.md, not unmet criteria.

Evidence:
- `decklab/lib/forge/cli_results.py`: _cmd_replay, _replay_plan
- `decklab/lib/forge/experiment.py`: load_spec, check_spec; `decklab/lib/forge/cli_evaluate.py`: _cmd_experiment
- `decklab/lib/forge/overrides.py`: check; `decklab/lib/forge/cli_commands.py`: _cmd_overrides
- `decklab/lib/api/forge_runs.py`: MATCHUPS_AT_ONCE, COORDINATORS_AT_ONCE; `decklab/lib/forge/slots.py`: limit
- `decklab/tests/test_forge_replay.py`: test_a_dry_run_lists_what_it_would_play

**E3-S23** · Matt · could · M · partial

As a deck builder who reads the field rank, I want to choose on the page which decks belong to the field for each format (for example leave out a deck Forge pilots badly), so that the average and ranking compare against the decks we actually play, without hand-editing a file.

- Given an admin on a home deck's field view, when they open 'Who's in the field', then every list the rules include or leave out is shown, with why.
- Given an admin, when they add or take out a list for Constructed or Commander, then it is saved as one change in the audit trail and the field view shows the new membership.
- Given a list taken out of the field, when a field rank is shown, then it says how many lists were left out by hand.
- Given a member, when they view their field, then they can see its membership but not change home's.

Evidence:
- `decklab/lib/forge/field.py`: _simulation_edits (reads `decklab/simulation.json`'s field add/remove)
- `decklab/lib/forge/rankings.py`: _excluded (exclusion reasons shown in Rankings)

Now: read-only membership slice built 2026-10-28 ([HISTORY.md](../HISTORY.md#read-only-field-membership-2026-10-28-e3-s23-slice)). Who's in the field shows current canonical lists/versions, fixed inclusion/exclusion reasons and visible manual-exclusion counts, with the assessed deck's membership separate from self-opponent eligibility. Members see only their visible field; names/counts and pairing readers follow visibility. The optional selector trace preserves legacy results and notes; incomplete/capped answers expose no partial totals. The bounded disclosure remains useful without games and keeps current membership apart from saved results. Root's 205 protected checks passed without skips, including 43 new fixtures and existing regressions; source checks and independent review pass.

Further evidence: `forge/field_membership.py`, optional `field._field` trace, `api/field_membership.py`, GET/HEAD route in `feature_routes.py`, `web/field-membership.js`, `field.js` retained mount, explicit script/source-contract registrations, and the three `test_field_membership*` modules.

Further slice (2026-10-28): field ranks and Rankings show how many visible current lists were actually removed by hand. A bounded observer records distinct canonical list/version removals during the same selection pass, before simulation-list deduplication. Duplicate directives and no-ops do not inflate it; incomplete reads, malformed configuration, ignored observers and overflow produce an unavailable count. The field carries the count inside its copied rating, so the existing hidden-opponent boundary removes both. Ranking mathematics, groups, game totals and current exclusion explanations stay unchanged. Rankings reuses that pass's parsed removal names instead of reading configuration again. The UI labels current-field context separately from saved games and rank denominators; it starts no request or write.

Identity foundation (2026-10-29): a pure checked incarnation resolver and explicit same-transaction PostgreSQL reader distinguish ordinary edits/renames from deletion and recreation. Complete bounded history and current text must agree; imported M-start history can establish only a labelled database baseline. The fixed result relays only the epoch and current revision/hash receipt. Fake connectors qualify the transaction and failure boundaries, without configured database access. The pure per-format policy now retains Include/Exclude/Use field rules by that full epoch, with strict validation, detached copies, CAS before no-op, capacity and revision-overflow checks. [Editing design](field-membership-editing.md) records both contracts and the remaining integration; these foundations do not yet change field selection or permit writes.

Persistence slice (2026-10-29): both stores now apply a policy CAS only after fresh epoch, exact text, explicit version and card-hash proof, including no-ops. PostgreSQL owns READ COMMITTED before audit insertion and obtains the shared inventory claim before its format lock; empty audits roll back. Memory uses an explicit locked fixture source with policy/audit rollback and fixed provider errors. Migration 0017 is unapplied; export/check registration and home-only Activity are built in source. Root's 402 guarded checks passed with 18 skips, including 114 new cases without skips. The loop stops after this commit as requested.

Selector slice (2026-10-29): home's field selection now applies the saved policy through `forge/field_policy_overlay.py`. For each current home house deck whose incarnation is proved (`pg_deck_epoch.read_many`, one read-only transaction, receipts tied to the pinned snapshot), an entry masks that deck's legacy directives; Include pins a list, Exclude takes it out as a counted manual exclusion, Use field rules restores the automatic choice. No store, an empty policy or the missing 0017 table give today's field exactly; a failed read or unproved deck keeps legacy selection with a note naming no deck and an unavailable membership/count. Member fields don't read home's policy. 25 new fixture checks pass.

Edit slice (2026-10-29): a home admin now changes the field on the page. Who's in the field's membership answer carries `can_edit` (a named home admin on a home field only), and its **Change the field** panel picks one current home house list of the format and Include this list, Leave the deck out or Follow the field rules. **Preview change** (`POST /api/field/policy/preview`, `api/field_choices.py`) writes nothing: it reads the format's policy and the list's proof (the stores' new `field_policy_review`: memory's fixture source, PostgreSQL's one read-only repeatable-read transaction, needing no 0017 table) and shows the current and proposed choice with the revision (a decimal string) and proof. **Save change** (`POST /api/field/policy`) sends exactly that back; the store's audited CAS rechecks both (409 on a stale revision or changed list), Exclude needs a reason kept only in the change history, and the membership is read again; the List, Choice and reason stay disabled while a save is in flight, so its confirmation or refusal always shows. New action `field.edit` (permissions): members, outside admins and requests naming nobody are refused before any store read, in words naming nobody; hidden decks answer as missing. Before migration 0017 the preview works and says so, and a save answers 503 with `python -m decklab.db migrate`. 23 new fixture checks (API over memory store, fake-SQL review, Node UI) pass with the neighbouring modules.

Fail-closed slice (2026-10-29): saved choices that can't be read no longer lapse silently. A missing 0017 table (or no store, or an empty policy) is still today's field; any other failed read, and a missing table after the same store has read that format's policy, refuse every field run and field test (`field.opponents(fail_closed=True)`, `run_field`, `variants`) with one sentence naming nobody: `POST /api/field/run` answers 503 without a job, `GET /api/field`'s `run_refused` disables Play the field with the sentence beside it, and Who's in the field's `choices_unreadable` shows fixed words with no rows or counts. Views keep the legacy selection with a note and unavailable counts; member fields never read home's choices; an unproved deck stays noted, not refused. 12 new fixture checks pass ([HISTORY.md](../HISTORY.md#field-runs-fail-closed-on-unreadable-field-choices-2026-10-29-e3-s23-fail-closed-slice)).

Remaining (2026-11-11): a saved field choice used in an actual browser and real run. TODO's recorded setup receipt lists 0017 as applied by 2026-10-30; this goal performed no live migration or policy change. Disposable PostgreSQL checks belong to required CI and do not establish that live acceptance. Existing config removals record no human reason, so the view does not invent one. The separately denied E1-S12 temporary correction/poor-AI caveat remains stopped.

Acceptance prepared (2026-11-18): a temporary opponent exclusion, real run
and restoration were authorised. Browser controls could not safely establish
the current URL, so the policy was left untouched. The browser preview/save,
policy-backed real run and restoration remain unqualified.

Awaiting: browser

First slice (reserve review, 2026-10-28): a read-only Who's in the field view using the existing membership and exclusion calculations, filtered through the viewer's deck visibility before returning names or counts. Cover current lists, explicit exclusions, poor-AI reasons and missing results with fixtures. Follow with revision-checked, audited home-admin membership changes that invalidate the field view but start no games; do not change the household's real field during development. E3-S19's chosen-opponent runs are a later dependent slice, not a second membership implementation.

**E3-S24** · Matt · could · S · built

As a deck builder, I want the chance of drawing a card, or any of a group of cards, by a chosen turn, so that I know how reliably the deck finds its key pieces.

- Given a deck and a card or category (E2-S24) in it, when I pick a turn and play or draw, then the exact chance of seeing at least one by that turn shows.
- Given a Commander deck, when the chance is worked out, then the library size and starting hand follow Commander's.
- Given the result, when it shows, then it says it ignores mulligans and card draw.

Decided (Matt, 2026-10-27): added from the comparison with TopDecked's hypergeometric calculator.

Now: Built 2026-10-27 ([HISTORY.md, Chance to draw on the Stats tab](../HISTORY.md#chance-to-draw-on-the-stats-tab-2026-10-27-e3-s24)). The group is the cards ticked in the panel; once E2-S24's categories exist, a category is one more way to tick them.

Evidence:
- `decklab/web/stats.js`: drawOddsPanel, chanceOfAtLeastOne, cardsSeenBy
- `decklab/tests/test_stats_draw_odds.py`: test_a_card_and_a_group_by_a_chosen_turn_on_the_play_or_draw, test_commander_draws_from_the_99_and_defaults_to_the_draw

**E3-S25** · Matt · should · M · built

As a deck builder improving a deck with cards we already own, I want each card Forge marks as stuck or never cast to offer free pool cards that could fill its slot, and to test that swap, so that I fix weak slots for free before buying anything.

- Given a card marked 'Drawn, never cast' on the Matchups tab, when the viewer may see the deck's space's inventory, then up to 5 free, castable pool cards of a similar role are offered with a note.
- Given a copy held by a built deck or intact product, then it isn't offered.
- Given a viewer without inventory rights, then no replacements are shown.
- Given 'Test this swap', then the variant sheet opens prefilled with the swap.

Evidence of the gap (TODO audit, 2026-10-29): matchups-cards.js marks never-cast and stuck spells (E3-S15) with no next step; swaps.py ranks stand-ins only for missing cards; variants need a hand-made draft.

Now: built 2026-10-29 in three slices ([replacements API](../HISTORY.md#free-pool-replacements-for-a-listed-card-2026-10-29-e3-s25), [Matchups tab](../HISTORY.md#free-replacements-and-test-this-swap-on-the-matchups-tab-2026-10-29-e3-s25), [dual lands](../HISTORY.md#free-dual-lands-for-a-short-colour-2026-10-29-e3-s25)): criteria 1 to 4, plus free dual lands for a short colour on the Stats tab.

Slice 1, built 2026-10-29 ([HISTORY.md, Free pool replacements for a listed card](../HISTORY.md#free-pool-replacements-for-a-listed-card-2026-10-29-e3-s25)): the server half of criteria 1 to 3. `swaps.ranked` is the one ranking both the stand-ins for missing cards and the new replacements use; GET /api/deck/replacements?id=&version=&card= offers up to 5 free, castable pool cards of the same type, a shared colour and mana value within 1 for a card of the list's Deck section, each with its swap note and AUD estimate (the answer carrying the rate and price dates, as GET /api/deck/swaps does), never counting copies other built decks or intact products hold or the list's own; a viewer without the space's inventory gets 403 after the deck's 404.

Evidence:
- `decklab/lib/decks/swaps.py`: ranked, MAX_REPLACEMENTS
- `decklab/lib/api/swaps.py`: suggest_replacements (and _free_for, _colours, shared with suggest_swaps)
- `decklab/tests/test_replacements_api.py`: test_a_never_cast_creature_gets_free_castable_creatures, test_copies_held_by_built_decks_or_the_list_itself_are_not_offered, test_only_cards_castable_in_the_deck, test_a_public_deck_without_its_inventory_shows_no_replacements, test_a_members_space_uses_its_own_pool

Built 2026-10-29 too ([HISTORY.md, Free replacements and Test this swap on the Matchups tab](../HISTORY.md#free-replacements-and-test-this-swap-on-the-matchups-tab-2026-10-29-e3-s25)): criteria 1 to 4 on the page. On the deck page's "How its cards played", each spell in the lead's Drawn, never cast list asks GET /api/deck/replacements once per list on screen, only for an ordinary deck whose space's collection the viewer may see (`deckSwapsOffered`), and shows its Free replacements with their notes, free copies and On the way; a 400, 403 or 404 shows nothing, any other failure says so with Try again. Each candidate's Test this swap swaps up to its `max_qty` copies off the Deck lines (the candidate in its default printing), saves that as the editor's draft (asking first before replacing another, as the test page's Save this change does) and opens `#/edit?…&test=change`, whose editor opens its Test this change sheet (or toasts why the draft can't be tested) and drops `test=` from the address.

Evidence (slice 2):
- `decklab/web/deck-swaps.js`: neverCastReplacements, drawReplacements, testReplacementSwap, replacementSwapList
- `decklab/web/matchups-cards.js`: standOutParts' `replace`, deckCardStats' `data`; `decklab/web/variant.js`: vtOpenTestFromRoute (called from editor.js showEditor)
- `decklab/tests/test_deck_replacements_ui.py`: test_a_spell_never_cast_gets_its_free_replacements, test_nothing_without_the_collection_or_on_a_refusal, test_test_this_swap_opens_the_editor_with_the_swap, test_the_swap_list, test_the_editor_opens_the_test_sheet_from_the_address

Built 2026-10-29 too ([HISTORY.md, Free dual lands for a short colour](../HISTORY.md#free-dual-lands-for-a-short-colour-2026-10-29-e3-s25)): slice 3. When the Stats tab's colour check finds a single colour short, the colour sources panel offers **Free dual lands for <colour>** (only an ordinary deck whose space's collection the viewer may see). Opening it asks GET /api/deck/dual-lands?id=&version= once: up to 5 free lands of the deck's space (never another built deck's, an intact product's or the list's own copies) whose produced mana includes a short colour and another of the deck's colours (never a utility land whose identity alone has them), castable in the deck (a casual deck never gets a land needing a commander), each with the basic of the Deck section it would replace (one of a colour it also makes that isn't short first; never one of a short colour it doesn't make), the copies it could take, whether it may enter tapped and a note; each has the same Test this swap. A viewer without the space's inventory gets the replacements' 403, and the page shows nothing.

Evidence (slice 3):
- `decklab/lib/decks/dual_lands.py`: short_colours, deck_basics, makes_colours, replaced_basic, dual_lands
- `decklab/lib/api/swaps.py`: suggest_dual_lands; `decklab/web/deck-swaps.js`: shortColourLands, dualLandsBody (from stats.js colourPanel)
- `decklab/tests/test_dual_lands_api.py`: test_free_duals_making_the_short_colour_and_another, test_which_basic_each_replaces, test_a_commander_deck_one_copy_and_its_command_tower, test_a_public_deck_without_its_inventory_shows_no_lands, test_a_members_space_uses_its_own_pool, test_a_land_making_only_colourless_is_no_dual
- `decklab/tests/test_dual_lands_ui.py`: test_a_short_colour_lists_its_free_dual_lands_once, test_only_with_a_short_colour_and_the_collection, test_test_this_swap_saves_the_land_for_its_basic

Not covered: a gold or hybrid group's own shortfall (a land making one of its colours shows up for that colour's check).

**E3-S26** · Matt · could · S · built

As someone waiting on a Forge run, I want the page to say when the warm workers couldn't start and games play one process at a time, so that I know why the run is slower than its estimate.

- Given a running job with fallback set, when the matchup page or Playing now row shows progress, then the fallback sentence shows after the waiting sentence.
- Given fallback is null, then nothing extra shows.
- Given a member viewer, then only the sentence shows, with no worker counts or names.

Built 2026-10-29: the matchup page's live box shows `job.fallback` on its own line straight after the played or waiting words (`liveBox`), and each Playing now row (Matchups and the deck page's Matchups tab, `runningRow`) after its waiting or progress words; the Running item now carries `fallback` too (`forge_runs._running_json`). `runFallback` (web/matchups.js) shows it only for a playing run with a non-blank string, so null, blank, malformed or still-queued runs add nothing. The sentence is forge's fixed `pool.FALLBACK`, with no worker counts or names; a coordinator row and an admin's anonymous run row carry none. Fixtures: `test_matchup_fallback_ui.py`, `test_matchups_api.py`.

First slice (TODO audit, 2026-10-29): Read job.fallback in web/matchups-detail.js and matchups-overview.js progress lines; Node UI fixtures for set, null and member views.

**E3-S27** · Matt · should · S · built

As a deck builder reading the Matchups tab, I want the "Show matchups for" picker to show each deck's colours and a small picture, so that I can pick the deck I mean by eye instead of by a shortened name.

- Given the Matchups tab's home view, when I open "Show matchups for", then each deck shows its colour pips and a small crop of its library picture (cover card or automatic) beside its name, and the chosen deck shows the same in the closed control.
- Given a deck whose picture can't load, then its name and pips still show, as a library tile falls back.
- Given a keyboard or screen reader, then the picker keeps the select's behaviour: arrow keys, type-ahead, its label and the deck's full title.
- Given only decks the viewer may see, then the picker lists nothing else (unchanged).

Evidence of the gap (Matt, 2026-10-29): `decklab/web/matchups-overview.js` drawHome builds a native `<select id="mu-deck-pick">` whose options hold only `shortNames(decks)` text, with the title as a tooltip; a native option can't show art or pips. The library already has each deck's colours and picture.

Built (2026-10-29): `web/deck-picker.js` `deckListbox` replaces the select with a button and popover listbox (`aria-activedescendant`, arrows, Home/End, type-ahead, Escape), drawing each deck's picture (`library.js` `deckArtThumb`, falling back to its tint) and pips; held Enter after a choice doesn't reopen it (`keyboardMenuButton`). `HOME_DECK_KEY`, `choose()` and the decks offered are unchanged. Tests: `decklab/tests/test_matchup_deck_picker_ui.py`. The two-deck Play pickers can adopt it later. See [HISTORY.md](../HISTORY.md#matchups-deck-picker-with-pictures-and-pips-2026-10-29-e3-s27).

**E3-S28** · Matt · should · L · built

As a deck builder whose field holds only a handful of household decks, I want to play a deck against a balanced sample of popular outside decks and read the results by colour and style, so that I know what kinds of deck it beats and loses to, not just how it ranks at home.

- Given the command line on the PC, when I run `python -m decklab.lib.forge gauntlet build`, then a catalogue is written of EDHREC's average decks for its top commanders (`core` and `upgraded`), the newest MTGJSON Commander precons and Forge's bundled 60-card decks, each fixed, screened for the AI, tagged with its colours and style, and the build prints its counts and every deck left out with why; no page request ever fetches.
- Given EDHREC, when the build fetches, then it asks one request a second and caches the pages (average decks 30 days), and a failed fetch keeps the older copy.
- Given a `core` deck or precon whose minimum bracket is above 2, when it's catalogued, then it's re-tiered to `upgraded` with the reason in its fixes.
- Given filters, a size and a seed, when I run `gauntlet sample`, then the same sample is drawn every time, covering the colour groups and styles where it can, and saved under an id the page plays too.
- Given a house deck and a sample, when I run `gauntlet play` and `gauntlet view`, then its games are saved apart from the matchups' results (never in the field, Rankings, the ratings or per-card stats), and the view shows each opponent and each group's average with its range, saying it covers the sampled opponents only.

Now: built 2026-11-02 to the design in [gauntlet.md](gauntlet.md) ([HISTORY.md](../HISTORY.md#the-gauntlet-a-deck-against-popular-outside-decks-2026-11-02-e3-s28-e3-s29)); its decks are gitignored files, never Deck Lab decks or inventory. A parallel Commander run's throughput isn't measured yet, and the live server PC has no catalogue until one is built there.

Evidence:
- `decklab/lib/gauntlet/catalogue.py`: build, load, save; `edhrec_source.py`, `precon_source.py`, `forge_source.py`, `fixing.py` (retier, MAX_UNPLAYABLE_SHARE)
- `decklab/lib/gauntlet/tags.py`: tag, STYLES; `decklab/lib/gauntlet/sample.py`: choose, sample_id, DEFAULT_SIZE
- `decklab/lib/forge/gauntlet.py`: RESULTS_DIR, entries, plan, run, view; `decklab/lib/forge/field.py`: run_field's `opponent_entries`; `decklab/lib/forge/lists.py`: entry_from_cards
- `decklab/lib/forge/cli_gauntlet.py`: `gauntlet build|list|show|sample|plan|play|view`
- `decklab/tests/test_gauntlet_sources.py`, `test_gauntlet_fixing.py`, `test_gauntlet_tags.py`, `test_gauntlet_sample.py`, `test_gauntlet_run.py`, `test_gauntlet_together.py`

**E3-S29** · Matt · should · M · built

As a deck builder on the deck page, I want an "Against popular decks" part on the Matchups tab, so that I can start a gauntlet run and read its groups without the command line.

- Given a deck page's Matchups tab, when the format's catalogue exists, then "Against popular decks" offers a sample's size, colour, style and tier choices (in a closed disclosure that says them) and a budget (Quick look, Settle it or Precise: 50, 100 or 200 games an opponent, each with its time estimate), then **Play**; before a catalogue exists it shows the command that builds one.
- Given the simulations setting, when a viewer can't start runs, then Play is disabled with the reason, naming nobody; a running gauntlet can be stopped by whoever started it, someone of the deck's space or an admin.
- Given saved results, when shown, then they're grouped by colour, style, tier and number of colours, each group with its opponents, games, range and spread, and a group of one says it isn't a group; then each opponent, hardest first, with where it's from (an EDHREC average deck, linked, with its rank and deck count; an MTGJSON precon; a Forge deck), and EDHREC credited. Opponent rows don't link to matchup pages: they aren't house decks.
- Given a gauntlet run playing, then the Running list names it ("Gauntlet run of <deck>", linking to the part) to the deck's space, and to an admin of another space only anonymously.
- Given a deck the viewer may not see, then the answer is the missing deck's 404, and the part never names another house deck.

Now: built 2026-11-02 alongside E3-S28 ([HISTORY.md](../HISTORY.md#the-gauntlet-a-deck-against-popular-outside-decks-2026-11-02-e3-s28-e3-s29)).

Evidence:
- `decklab/lib/api/gauntlet_page.py`: `GET /api/gauntlet`, `GET /api/gauntlet/catalogue`, `POST /api/gauntlet/run`, `POST /api/gauntlet/stop` (lazy routes in `decklab/lib/feature_routes.py`)
- `decklab/web/gauntlet.js`, `decklab/web/gauntlet.css` (mounted from `decklab/web/deck.js`)
- `decklab/lib/api/forge_runs.py`: the Running list's `gauntlet` kind
- `decklab/tests/test_gauntlet_api.py`, `decklab/tests/test_gauntlet_ui.py`

<a id="e3-s30"></a>

**E3-S30** · Matt · could · M · built

As a deck builder testing a swap, I want Test this change to play against a gauntlet sample, so that I know whether the change helps against outside decks as well as the household's.

- Given the editor's Test this change or `forge variant`, when I choose a saved gauntlet sample as what to test against, then the changed list plays the base list's own gauntlet games (the same seeds and seats) from the gauntlet's results folder.
- Given the answer, when shown, then it gives the difference against the sample and by group, saying it covers those sampled opponents only.

Built (2026-11-05): the command line. `forge variant --gauntlet <sample id>|standard` (or `--against gauntlet:<sample id>`) plays the changed list on the base list's own gauntlet games (the same seeds and seats) in the gauntlet's results folder, never the field's. Its answer gives the paired difference against the whole sample and by colour, number of colours, style and tier (an opponent the catalogue didn't tag counts as Unknown), saying it covers those sampled opponents only (`forge/variants_gauntlet.py`; `variants.view`'s `groups` and `note`). Tests: `decklab/tests/test_variant_gauntlet.py`. See [HISTORY.md](../HISTORY.md#variant-tests-against-a-gauntlet-sample-2026-11-05-e3-s30-slice).

Built (2026-11-05): the page. The editor's Test this change sheet offers **Popular decks (N decks, a sample)**, the format's standard sample, once `GET /api/variant/estimate?against=gauntlet` says it's available (a catalogue built on the PC; never a mirror or a trial's own precon). `POST /api/variant/run {"against": "gauntlet"}` (or `"gauntlet:<sample id>"`) saves the standard sample and starts the command line's own test (the same id) in the gauntlet's results folder, and the view, the deck's Tests of changes list, Stop and Play more find it there (`lib/api/variant_page.py`). Its opponents are public sparring decks, always shown and never linked to the matchup page. The test page adds **By group** (`web/variant.js` `vtGroups`): a small table each for colour, number of colours, style and tier, each group's bar on the page's one scale, under the caveat that every range covers those sampled opponents only. Tests: `decklab/tests/test_variant_gauntlet_api.py`, `test_web_variant.py`. See [HISTORY.md](../HISTORY.md#test-this-change-against-popular-decks-2026-11-05-e3-s30). Known limits: no browser or device check; the sheet offers only the standard sample (a saved sample by id is the API's and the command line's).

Built (2026-11-20): **Try a change against this sample** on the deck's Testing tab opens the editor for that list and offers **Saved sample from Testing**. Starting that comparison requires a current successful estimate and an explicit Start. A missing sample, wrong format, failed estimate or refused start keeps the draft. Variant estimates and starts apply the Testing view's Same commander sample rules. API and editor fixtures exercise those cases and navigation away during an estimate or start.

**E3-S31** · Matt · could · M · built

As a player preparing against a space member's Public decks, I want E3-S19's group run of chosen opponents to reuse the gauntlet's run and group view, so that it doesn't need a second chosen-field mechanism.

- Given chosen house or Public decks the viewer may see, when a group run starts, then it plays them through `run_field`'s `opponent_entries` into the ordinary results folder, so its games count in the ratings.
- Given the results, when shown, then one view gives the deck's average against the chosen group, as the gauntlet's view does.

Built (2026-11-05): `lib/forge/group.py` checks, plans, runs and views a group of up to 12 chosen decks the viewer may see (their own space's, or a Public space's; never a trial or a Beginner Box half), played through `run_field`'s `opponent_entries` into the ordinary results folder, so the games count in Rankings and the ratings; its overall row is the gauntlet's `_group`. `GET /api/field/group`, `POST /api/field/group/run` and `/stop` (`lib/api/field_group.py`) answer a hidden chosen deck as a missing one before any 403, and a group run is shown (Running list, view, Stop's answer) only to a viewer who sees every chosen deck, while it waits too. A list plays one field or group run at a time, both ways, under one lock. The Testing tab's **Against chosen decks** part (`web/field-group.js`) and `forge field <deck> --group a,b` drive it. Tests: `test_forge_group.py`, `test_field_group_api.py`, `test_field_group_ui.py`. See [HISTORY.md](../HISTORY.md#play-a-deck-against-chosen-decks-2026-11-05-e3-s31).

**E3-S32** · Matt · could · S · built

As a deck builder reading the Matchups tab, I want the "Against popular decks" part to sit at a sensible width, so that it reads like the tab's other parts instead of stretching across the page.

- Given a deck page's Matchups tab on a wide screen, when "Against popular decks" is shown (its play box, groups and opponents), then it is no wider than the tab's other parts, its lines stay at a readable length, and the page never scrolls sideways because of it (today it does).
- Given a phone or a narrow window, then the part still fills the column as it does now.

Built (2026-11-03): `.gt-content`'s children kept a grid item's automatic minimum width, so the empty state's build command could push the page sideways, and on desktop the play box, text and group bars stretched across the whole wrap. In `web/gauntlet.css` the part is now one `minmax(0, 1fr)` column whose children may shrink, the build command and long names wrap, the part stops at 1,400 px (as `.mu-pair-body`), text at 72ch, the one-column play box at 40rem and the group list at 46rem; only widths and wrapping changed, so both themes and densities are as before. A headless check of a fixture page found no overflow at 500 to 2,560 px; the sideways scroll on Matt's desktop wasn't reproduced with synthetic data, so look at the live page once deployed. Tests: `decklab/tests/test_gauntlet_width_ui.py`. See [HISTORY.md](../HISTORY.md#against-popular-decks-at-the-matchups-tabs-width-2026-11-03-e3-s32).

**E3-S33** · Matt · should · M · built

As a deck builder, I want every Commander deck scored against the same standard sample of popular decks, with one headline figure first on its Overview and Matchups tab, so that I can compare decks, and a deck before and after a change, without reading every group.

- Given a format's catalogue, when the standard sample is drawn (seed `''`; Commander 20 opponents from `core` and `upgraded`, 60-card 24 `medium` and `hard` duels), then every deck of that format gets the same opponents, the page's default choice is the standard sample, and `gauntlet play --standard` fills exactly that sample from the command line.
- Given saved results, when the view or `GET /api/gauntlet/summary` answers, then it gives the equal-weight average over all the sample's opponents with its range, how many opponents have games out of how many, a tally of ahead, even, behind and not settled, the newest result's date, each opponent's verdict and date, and up to three hardest opponents; the summary reads saved games of the standard sample only, and never plans, estimates, saves a sample or plays.
- Given a deck's Overview, when it's a Commander deck, then "Against popular decks" is its first strength panel (after Forge field for a 60-card deck), in the states no catalogue, not tested, partly tested, done and playing, and its button opens the Matchups part without starting anything.
- Given a Commander deck's Matchups tab, then Against popular decks comes first, its headline above the groups, the results before the play box once there are games, and a sample other than the standard one is kept in the address (`&gsample=`) with **Back to the standard sample**.
- Given a deck the viewer may not see, then the summary answers as the missing deck's 404 before anything else; it never names a house deck, a file path or who started a run, and only an admin gets the build command.

Decided (Matt, 2026-11-03): Against popular decks is Deck Lab's lead feature. The Commander standard sample is 20 opponents from `core` and `upgraded` (seed `''`), not the page's old 12 `core`; results of other samples stay visible when chosen, but the headline and summary use only the standard sample.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#against-popular-decks-first-a-standard-sample-and-a-headline-2026-11-03-e3-s33-e3-s38)). The live server PC has no catalogue yet, so there it says popular decks aren't set up (TODO.md, `FG#4`).

Evidence:
- `decklab/lib/gauntlet/sample.py`: STANDARD, standard_sample; `decklab/lib/forge/gauntlet.py`: standard, view (`overall`, `played`, `of`, `tally`, `updated`, each opponent's `verdict`)
- `decklab/lib/api/gauntlet_page.py`: gauntlet_summary (`GET /api/gauntlet/summary`, a lazy route in `decklab/lib/feature_routes.py`), the answer's `standard` and `is_standard`; `decklab/lib/forge/cli_gauntlet.py`: `--standard`
- `decklab/web/deck-overview.js`: deckOverviewStrength, deckOverviewGauntlet; `decklab/web/gauntlet.js`: gtHeadline, gtStandardLine, gtAddress; `decklab/web/deck.js` (Commander's Matchups order)
- `decklab/tests/test_gauntlet_sample.py`: test_standard_is_twenty_core_and_upgraded_commander_decks; `test_gauntlet_summary.py`, `test_gauntlet_api.py`, `test_gauntlet_run.py`, `test_gauntlet_ui.py`, `test_deck_overview_ui.py`, `test_web_matchup_files.py`

**E3-S34** · Matt · should · M · built

As a deck builder who has just changed a list, I want its old popular-decks figure kept and marked out of date, and after a re-test the before and after side by side on the same opponents, so that an edit or a Forge upgrade never silently empties the result.

- Given a list changed since its last standard-sample test, when the summary, the Overview panel or the Matchups part shows, then the previous list's figure stays, muted, with "The list changed since its last test (<date>). Before: <rate> (<range>)."
- Given results from an older Forge or an older catalogue, then they're marked as such ("Results from an older Forge aren't shown.") instead of disappearing without a word.
- Given a re-test of the changed list, then the answer shows "Before this change <rate> (<range>) · Now <rate> (<range>), same <N> opponents", and an opponent row is marked moved only when its two ranges don't overlap; no significance is claimed.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#against-popular-decks-kept-through-a-change-2026-11-03-e3-s34)). The summary and `GET /api/gauntlet` answer `before`, `compare` and `older`, and the summary's state gains `stale_list` (the current list has no games, an earlier list has standard-sample games) and `stale_older` (no games under today's keys, but older results exist). The previous list is the most recent earlier saved revision whose playable list (`card_sha`'s sections) differs and has standard-sample games, at most 200 revisions read in pages of 25 and 20 distinct earlier lists (table-only revisions not parsed again), stopping at a deletion unless the next revision restores it, and at most 3 lists viewed, only lists with run notes in the deck's space; a bound that ends the search says "The list's older versions weren't all looked at.", and if the revisions can't be read, the answer says "The list's earlier versions can't be read now." The before and now figures average only the opponents both lists have rates against; a row is `moved` only when its two ranges don't overlap and both are meaningful. Older results are grouped by one engine (the newest group, never mixed) and given a reason: an older Forge, other settings, another AI pilot, an opponent's list changed in a catalogue rebuild, or unknown when today's Forge can't be confirmed. The Overview panel and the Matchups part show the old figure muted with Play under it (never run automatically), and nothing names who edited, a revision or who started a run. A run's notes now record its sample, the catalogue sha and whether it was the standard sample, for later use. The view's `_keep` never matched a saved result before (it read `side["id"]`, but saved sides keep their ids under `seen_as`), so until this fix the page and summary counted no saved games. Older results leave out opponents re-tested under today's Forge, and when the list and Forge both changed the earlier list's older results are said (`older.earlier`); the run-independent parts are kept a minute so Matchups' polls during a run don't redo them.

Evidence:
- `decklab/lib/api/gauntlet_before.py`: fields, previous (MAX_REVISIONS, MAX_VIEWS); `decklab/lib/api/gauntlet_page.py`: _keep, the `stale_list` and `stale_older` states
- `decklab/lib/forge/gauntlet.py`: compare, has_notes, notes_keys, older, play's note `extra`; `decklab/lib/forge/field.py`: _row, run_field's `note_extra`
- `decklab/web/gauntlet.js`: gtBeforeLine, gtOlderLine, the Moved chip and a row's Before; `decklab/web/deck-overview.js`: the stale states ("Test the new list", "Test it again"); `decklab/web/gauntlet.css`
- `decklab/tests/test_gauntlet_before.py`, `test_gauntlet_summary.py`, `test_gauntlet_ui.py`, `test_deck_overview_ui.py`

**E3-S35** · Matt · should · M · built

As a deck builder, I want Matchups renamed Testing and moved next to Decks, with a Popular decks board beside Matchups and Rankings, so that the lead feature is one click away and every deck's standing reads on one page.

- Given the top bar and the phone's tab bar, then the pages read Decks, Testing, Collection, Shopping, then More; the route stays `#/matchups`, so old links still work, and nothing new drops into More.
- Given the Testing page, when Popular decks is chosen (kept in `?view=`, Commander first), then each deck the viewer may see has a row: its standard-sample figure and range, "N of M" opponents, games, how old it is, its hardest opponent and a Details link to its Matchups part; hidden decks are left out entirely, and the board is labelled as not a rating, apart from Rankings.
- Given a row, then its own Play runs the standard sample through the usual simulations check; there's no Play all.

Decided (Matt, 2026-11-03): yes, rename Matchups to Testing and move it next to Decks, with the Popular decks board.

Current entry (2026-11-22): **Simulate** is in More. The deck and its proposed changes link to simulations in context, with **Against popular decks** as the leading choice. The board and its existing links still use `#/matchups`. [Feature focus review](feature-focus-review-2026-11-22.md)

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#testing-next-to-decks-with-the-popular-decks-board-2026-11-03-e3-s35)). The nav reads Decks, Testing, Collection, Shopping, More (a member's leaves out Shopping; `TAB_COUNT` stays 4), in the top bar and the tab bar alike; Testing is still `#/matchups`, and `#/testing` opens it with the address rewritten. Its heading, crumbs and tab title say Testing, and the deck page's Matchups tab is called Testing too (its key stays `matchups`, so `?tab=matchups`, `?tab=testing` and `?part=field|gauntlet` open it); "matchup" stays the word for one pairing. Popular decks is the page's first and default view (Popular decks, Matchups, Rankings, kept in `?view=`, else `testing.view`), Commander first (`testing.popularFormat`). `GET /api/gauntlet/board?format=commander|constructed` lists only the decks `guard.visible_decks` lets the viewer see (hidden ones never read, counted or named; Beginner Box halves and pairings left out), each its Planned list's standard-sample standing from the summary's own logic (`_summary_of`): overall and range, played of the sample, games, updated, hardest opponent, `before` and `older`, and the states `untested`, `partial`, `done`, `stale_list`, `stale_older` and `unreadable`, sorted by figure, then the out-of-date states, untested and unreadable. Rows are cached on their own result-file and run-note stamps (`forge/gauntlet.stamps`, `noted`), answers per format, viewer space and public spaces for up to 10 minutes; the history walk for an untested list runs at most 8 times a request, the rest said as "still being looked at". It never plans, estimates or plays, and carries no inventory fields, revisions or Rankings numbers. Each row has Details (the deck's Testing tab at the popular-decks part) and its own Play (`POST /api/gauntlet/run` with `expected_card_sha`, the standard sample at `fixed:100`, after a question), shown only when the simulations setting allows and nothing of that list waits or plays; there's no Play all. The intro says a figure isn't a rating and Rankings are separate. Known limits: no device check; partly tested rows rank by their figure among complete ones.

Evidence:
- `decklab/lib/api/gauntlet_board.py`: board_view, clear_cache, MAX_WALKS; `decklab/lib/api/gauntlet_page.py`: _summary_of; `decklab/lib/forge/gauntlet.py`: stamps, noted; `decklab/lib/feature_routes.py`: the `("gauntlet","board")` route
- `decklab/web/gauntlet-board.js`, `gauntlet-board.css` (`gb-`); `decklab/web/shell.js`, `core.js` (nav order, Testing), `app.js` (`#/testing`), `deck.js` (the Testing tab), `matchups-overview.js` (the three views)
- `decklab/tests/test_gauntlet_board.py`, `test_gauntlet_board_ui.py`, `test_shell_ui.py`, `test_feature_ui.py`, `test_deck_page_ui.py`

**E3-S36** · Matt · could · S · built

As a deck builder browsing the library, I want a Commander deck's popular-decks figure in its empty Forge slots and a sort by it, so that I can see which decks are strongest without opening each one.

- Given a Commander deck with standard-sample results, when the library shows it (tile line, lab row, detail pane), then the figure is shown labelled "vs popular", linking to its Testing tab's popular-decks part; a 60-card deck gets it as a second line in the detail pane.
- Given the library's sorts, then "Strongest vs popular decks" orders decks by that figure, untested decks last.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#popular-decks-standing-in-the-library-2026-11-03-e3-s36)). `GET /api/library/gauntlet` gives each deck the viewer may see (the board's `guard.visible_decks`, no Beginner Box half) its Planned list's standard-sample standing, from the board's own rows and caches (`gauntlet_board.standing`: a library load and a board load of one viewer build once): format, state, figure and range, played of the sample, games, updated, `before` and `older`, with each format's catalogue state and sample size; no hardest opponent, playing state, title, inventory fields or revisions. A format that can't be worked out is said as an error and its decks are left out, never shown as untested. The library reads it once a draw (`web/library-gauntlet.js`): a Commander tile's Forge line and lab row's Forge cell show the figure ("vs popular decks"; the cell `—` when untested, blank while loading), a figure from before the list's last change muted with "before the last change"; the detail pane has it as a Commander deck's hero figure and a 60-card deck's second block, with **Popular decks view** (the Testing tab's popular-decks part), the board's out-of-date words, or "Not tested against popular decks yet."; the sort **Strongest vs popular decks** ranks current figures by rate, then out of date, untested and unreadable. visual-design.md 4.1 and 4.2 changed with it (the Commander cell is no longer blank). Known limits: tiles and rows have no inner link (they're links already); the order settles once the numbers arrive; no device check.

Evidence:
- `decklab/lib/api/library_gauntlet.py`: library_gauntlet_view; `decklab/lib/api/gauntlet_board.py`: standing; `decklab/lib/feature_routes.py`: the `("library","gauntlet")` route
- `decklab/web/library-gauntlet.js` (libLoadGauntlet, libGauntlet, libGauntletLine, libGauntletRowCell, libDetailGauntlet, libGauntletRank); `decklab/web/library.js` (LIB_SORTS, sortDecks, deckRowForge); `library.css` (`lib-gauntlet`)
- `decklab/tests/test_library_gauntlet.py`, `test_library_ui.py`

**E3-S37** · Matt · could · S · built

As a deck builder saving an edit, I want to choose to re-test the deck against popular decks after saving, so that the before and after (E3-S34) is ready without a second visit.

- Given the editor, when I save with "Test against popular decks after saving (same <N> opponents)" ticked (unticked by default), then the standard sample's run starts after the save, through the simulations setting, sending the saved list's `expected_card_sha`.
- Given a refused run (paused, not allowed, a run already waiting), then the save still stands and the reason is shown, naming nobody.
- Given a Commander deck, then the choice is offered too.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#test-against-popular-decks-after-saving-2026-11-03-e3-s37)). The full editor of a saved deck's Planned list (not a new deck, Quick or the Play-now list), Commander and 60-card alike, offers "Test against popular decks after saving (same 20 opponents)" (24 for 60-card) beside the field re-test once the list is changed and `GET /api/gauntlet/catalogue` (read once then, not on a look) says the format's catalogue has a standard sample (its answer gained `standard`, drawn and never saved, with its `opponents`). It's unticked by default and remembered per profile on this device (`local` `editor.testPopular.<profile>`), outside the draft and its history; while the simulations setting refuses, it's shown unticked and disabled with the setting's reason (the remembered tick is kept for when runs are allowed again), and it's offered only once the Planned list itself changes (a prose or details edit asks for no run). Ticked, the save review says "Then tests the saved list against the same 20 popular decks (about 2,000 games)." and, after a confirmed save, one `POST /api/gauntlet/run` (the board's Play: the standard sample at `fixed:100`) is sent with the saved Planned list's `expected_card_sha`, the gate checked again. The editor's "Deck saved" box (or the deck page's saved box after Save & view) says it was requested or why not (the setting's reason, the server's own words for 403/409/503, an unconfirmed list or a lost answer), with **Popular decks view** (the deck's Testing tab at its popular-decks part); a refusal never retries, fails or undoes the save or the later draft. Known limits: a remembered tick asks for a run on every save of a changed list (one job a saved list; the server refuses a second while one waits); no device check.

Evidence:
- `decklab/web/editor-forge.js` (mountEditorPopularChoice, editorPopularCatalogue, editorPopularReviewLine, queueEditorPopularTest, editorRetestNotice, observeEditorRetest's slot); `decklab/web/editor-save.js` (doSave, drawReview); `decklab/web/editor-deckpage.js` (savedBox)
- `decklab/lib/api/gauntlet_page.py`: catalogue_view's `standard`
- `decklab/tests/test_editor_retest_ui.py` (8 new), `test_gauntlet_api.py`

**E3-S38** · Matt · should · M · built

As a deck builder, I want larger popular-decks runs, up to every playable deck of the chosen tiers for Commander, run overnight, so that the figure is as wide and as tight as the catalogue allows.

- Given the deck page's choices, then Commander offers 6, 12, 20, 40 or All (every playable deck of the chosen tiers, colours and styles, both of a commander's decks included) and 60-card 12, 24, 36, 72 or 144, at 50, 100 or 200 games an opponent; the API takes 1 to 300 opponents (`MAX_SIZE`), or `all` for Commander only, and refuses anything else with a 400.
- Given a choice, then the run's opponents, new games and time estimate show above Play, and when the high estimate is over 2 hours the page says plainly it's an overnight run and that Deck Lab keeps the PC awake while it plays; drawing, planning and estimating All costs no more than a normal sample.
- Given a gauntlet run playing, then the keep-awake check counts it as busy, holding a sleeping server PC awake until it ends.
- Given the command line, then `gauntlet sample|plan|play|view --size all` draws All too; an All sample has its own id, never shared with a normal sample.

Decided (Matt, 2026-11-03): the page offers runs up to every playable deck of the chosen tiers for Commander (about 201 in the catalogue: 59 core, 110 upgraded, 32 precon), run overnight; 60-card has no All (about 1,280 decks).

Now: built 2026-11-03 alongside E3-S33 ([HISTORY.md](../HISTORY.md#against-popular-decks-first-a-standard-sample-and-a-headline-2026-11-03-e3-s33-e3-s38)). Real overnight throughput isn't measured yet (TODO.md, `FG#4`).

Evidence:
- `decklab/lib/gauntlet/sample.py`: every, sample_id's `every`; `decklab/lib/forge/gauntlet.py`: draw's `size="all"`
- `decklab/lib/api/gauntlet_page.py`: SIZES, MAX_SIZE, OVERNIGHT_MINUTES, the budgets' `overnight`
- `decklab/lib/server_run.py`: _forge_runs_busy (the keep-awake provider)
- `decklab/web/gauntlet.js`: gtRunTime, gtMinutesWords
- `decklab/tests/test_gauntlet_sample.py`: test_every_is_all_the_playable_decks_and_has_its_own_id; `test_gauntlet_api.py` (sizes, `all`, overnight, the keep-awake provider), `test_gauntlet_ui.py`

**E3-S39** · Matt · should · M · built

As a deck builder thinking of buying a precon, I want to test a published precon my space doesn't own in Forge against our own decks and popular decks, so that I know whether it's worth buying before I buy it.

- Given someone who may add decks in a space (home's Matt and User1; a member in their own space), when they choose a precon in Testing's **Try a precon…** (or **Try it in Forge** in Precons we could build), then it's saved as an ordinary `idea` deck of that space with a `- **Trial:** precon <FILE>` line and opens at its Testing tab; nothing goes into the collection, and a second trial of the same precon in that space opens the first.
- Given a trial deck, then it's a normal private deck of its space: every deck and Forge-results privacy rule applies unchanged (a viewer outside the space gets the missing deck's 404, a space they can't see the hidden collection's 403), and starting a run follows the simulations setting, whose reason the sheet shows, naming nobody, when this viewer can't start one.
- Given a precon whose list is too small for the 60-card field and gauntlet (not Commander, under 60 cards), then it can't be tried and the reason is shown.
- Given a trial deck, then its own field and gauntlet runs play as any deck's, but it's never another deck's field opponent, a Rankings node, a missing card on Shopping or in the shop snapshot, an arrival notice, a Tables out of date row, or a choice in the play, Game log, Build decks or usual-opponents pickers; it stays in the library (a **Trying out** group), the Popular decks board ("Not owned"), Play a matchup's picker and search.
- Given a trial deck's gauntlet, then its own precon's catalogue copy is left out of its sample, and no house list ever plays or counts games against an identical list.
- Given a trial deck's Overview, then it can be removed (the ordinary retirement), kept as an ordinary idea (its Trial line removed), or the precon added once bought; when Add a precon (page or command line) adds a precon a trial of which is in that space, it offers to retire the trial, whose games follow the list to the bought deck.

Decided (Matt, 2026-11-03): a trial is a deck, not a virtual id: an ordinary `idea` deck of its space marked by its Trial line, so no new privacy exemption is needed. Runs follow the simulations setting, with no new run permission; making a trial needs only `deck.create`. After buying, Add a precon offers to retire the trial, and the bought deck keeps its games because results follow the list.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#try-a-precon-before-buying-it-2026-11-03-e3-s39)). A status other than idea removes the Trial line (someone is building it). A trial made with the default title leaves the bought deck "<title> 2". Known limits: no device check; the owned deck of the same precon isn't worked out (`owned_deck` is always null).

Evidence:
- `decklab/lib/decks/trial.py`: parse_trial, format_trial, set_trial, trial_of; `decklab/lib/decks/__init__.py`: list_decks's `trial`; `decklab/lib/decks/edit.py`: set_status
- `decklab/lib/api/precon_trial.py`: trial_view, start_trial, keep_trial, trials; `decklab/lib/api/precon_coverage.py`: built_list, create_idea, kind_and_cards, why_not_testable; `decklab/lib/api/precons.py`: add_precon's and plan_add's `trials`, _free_title; `decklab/db/inv_collection.py`: the add-precon line; `decklab/lib/feature_routes.py`: the `("precons","trial")` routes
- `decklab/lib/forge/field.py`: _field, _opponents; `decklab/lib/forge/rankings.py`: _catalog, _without_trials; `decklab/lib/gauntlet/__init__.py`: trial_excluded, without; `decklab/lib/forge/gauntlet.py`: plan, run, view's `exclude_ids`, _unmirrored; `decklab/lib/api/gauntlet_page.py`: _keep, job_key, _answer, run_gauntlet; `decklab/lib/api/gauntlet_board.py`; `decklab/lib/forge/cli_gauntlet.py`: _house_sample
- `decklab/lib/pool.py`: stale_tables; `decklab/lib/inventory/refresh.py`: table_blockers, plan_texts; `decklab/lib/api/shopping.py`, `shop_needs.py`, `arrivals.py`, `api/arrivals.py`, `api/receipts.py`, `api/play_records.py`, `api/assembly.py`, `api/opponents.py`, `api/card_decks.py`, `api/wishlist_short.py`, `api/collection_filing.py`
- `decklab/web/precon-trial.js` (openTrialSearch, openTrialPrecon, ptrTestingButton, ptrCoverageAction, ptrDeckNotice, ptrKeep, ptrTrialsPart, ptrRetireTrial); `library.js` (the Trying out group), `gauntlet-board.js`, `matchups-overview.js`, `precon-coverage.js`, `deck-overview.js`, `deck-retirement.js` (onRetired), `editor-deckpage.js`, `collection.js`
- `decklab/tests/test_precon_trial.py`, `test_precon_trial_exclusions.py`, `test_precon_trial_gauntlet.py`, `test_precon_trial_ui.py`

**E3-S40** · Matt · should · L · built

As a deck builder, I want to check a matchup or proposed change with an independent Magic simulator, so that a single engine's card support or AI mistakes do not decide which cards I build with or buy.

- Given a saved deck and a visible saved opponent of the same format, when I explicitly start a cross-check, then Forge and XMage play the frozen lists in separate result stores, with the engine and list identities recorded.
- Given a proposed card swap, then the command line can compare the original and changed lists against the same opponent within each engine; results retain both engines' figures and uncertainty instead of averaging their win rates.
- Given Commander, then the initial comparison explicitly means two-player Commander, never a four-player pod; casual decks have no tournament ban-list or rotation filter.
- Given an unsupported card, a failed game, a timeout or an unavailable engine, then the result says so, with no silently removed/replaced cards and no failure counted as a loss.
- Given another space's private deck or a changed saved list, then the existing visibility and simulations rules apply before a run starts or its results are shown; reading a page never starts games.
- Given Stop or server shutdown, then the cross-check stops its own work and retains only accurately described partial evidence. Its results never join Forge's field, rankings, popular-decks figures or per-card statistics.

Decided (Matt, 2026-11-09): implement as much as possible overnight and open a pull request. Forge remains the existing simulator; XMage is the first independent engine. No combined strength score, automatic background runs or deployment to the live server is implied.

Built (2026-11-09): the Testing tab's deliberate saved-list matchup check, command-line card-swap checks, separate immutable engine results and native XMage bridge. Guarded fixtures, disposable native casual/Commander games and headless Chromium checks passed. The [owner](cross-simulator.md) records exact qualification and limits; optional installation on the live server and household-device acceptance remain separate.

Live setup checked (2026-11-18, through HomeOps): the pinned XMage 1.4.63
archive matched its documented SHA-256; the private `xmage_dir` and original
bridge were configured and verified without installing an XMage service.
Two live attempts retained partial/unsupported receipts. Name-mapping fixes
were committed locally and qualified in isolation, leaving the live bridge
and those earlier receipts unchanged.

The corrected isolated build completed eight positive games: two Forge and
two XMage games in each of casual and Commander. Independent review matched
frozen plans, engine identities and completed outcomes, with no missing games,
failures, timeouts or unsupported cards in that small sample. Results stayed
separate; no agreement or combined win rate was claimed, and XMage seeded
reproducibility remains unproven. This qualifies bounded execution, not deck
strength or rules correctness. Galion is genuinely absent from the pinned
engine and Thranduil's implementation lacks the requested adventure identity.
Left: deploy the corrected bridge through the normal update path and repeat
bounded live qualification, preserving explicit unsupported-card limits.

**E3-S41** · Matt · could · M · built

As a deck builder tuning a mana base, I want the practice games to name the spells my mana fails and to try one-land swaps, so that I know which plain-basic change helps most.

- Given a deck's Practice tab, when the practice games have run, then the colour panel lists the worst few spells by the share of turns each sat in hand with enough mana but unpayable colours, with the average turns waited, labelled a simulation estimate.
- Given the same list and seed, then the per-spell figures are identical for one worker and for many.
- Given the Practice tab, when I ask for a what-if, then the list is replayed on the same seed with one basic of each of the deck's colours replacing a named cut, and with one always-tapped land replaced by a basic; the changes in stuck, colour screw, flood and mana used are shown.
- Given no change beats a stated threshold, then no best change is named.

Gap: the practice games report colour screw and stuck only as deck totals, and have no what-if runs. E3-S04 covers the deck-level figures, E3-S01 the land verdict and colour-source check, and E3-S25 free dual lands. From the product review of 2026-11-10, compared with Salubrious Snail's Color Analyzer and Tap Analyzer.

First slice: per-spell castability only: per-card counters in `decklab/lib/goldfish/engine.py`, a `cards.castability` list in `results.py`, a `GOLDFISH_VERSION` bump in `runs.py` and a "Spells the mana fails most" disclosure in `decklab/web/practice.js`.

Built (2026-11-11): the colour panel names up to five spells by simulated unpayable-colour share among turns held with enough mana, with exact opportunities and mean blocked turns among games that waited. Integer counters/chunks give identical one/many-worker output. Explicit one-basic trials replace the chosen Deck copy and one known always-tapped cut, one basic per deck colour, deduplicated, through the existing single Practice job queue. All arms replay original seed/mulligan/turn settings at the same capped20,000 games/setup, with no draft/deck/record created. Delta tables show stuck, colour screw/waste, flood and mana use. A fully measured best change needs at least1pp less stuck or colour screw with no more than1pp regressions in stuck/colour screw/flood; this is a screen, not significance or play advice. Short horizons with unknown risk metrics get no best claim. Hidden404 precedes payload details, fresh list/model/category cache keys fence baselines, and connected page/profile/route/list guards reject stale replies.207 combined fixtures and26 latest focused cases pass (overlap); diagnostic8 strict native states have confirmed cleanup, with final24 stable capture pending. No actual records, services, inventory or Forge games were used.

**E3-S42** · Matt · could · M · built

As a deck builder balancing a deck's roles, I want free owned cards by role for 60-card decks and, for Commander, the range comparable decks run beside each target, so that I fill a thin role from what we own.

- Given a casual 60-card deck whose space's inventory I may see, when I open a role on its Stats tab, then free pool cards are listed, in the colours of the list's non-land cards, with no Commander-legality filter and no target claimed; anyone else gets a Commander deck's 403 or 404.
- Given a Commander deck and a gauntlet catalogue, when I open its Stats tab, then each role shows a low, typical and high count from same-tier catalogue decks, with the catalogue's build date, deck count and "a range, not a recipe"; the cited target stays first.
- Given no catalogue or too few comparable decks, then the page says so and shows no band.

Gap: free cards by role and the role targets are Commander only (E9-S26); 60-card decks already show the role bars, and E2-S21 rules out legality checks there. From the product review of 2026-11-10, compared with Playgroup.gg's Deck Template checker. Needs Matt's decision: E9-S26's decision allows the commander's own EDHREC average beside the targets; whether a range from the gauntlet's same-tier decks, sparring partners and not advice, may sit there too.

First slice: casual decks only: a legality-free fit in `decklab/lib/decks/role_pool.py`, a casual branch in `decklab/lib/api/role_cards.py` replacing its 400, shown in `decklab/web/stats.js`.

Built (2026-11-11): Free cards by role supports ordinary casual lists using the selected list's non-land colours, without Commander legality or a claimed target, through the same hidden-deck/inventory guards. Commander Stats places a lazy comparable-ranges fold after the cited targets. Its intrinsic public-cache-only projection uses unique complete100-card playable same-tier catalogue decks (target Bracket2/core or3/upgraded), with low/typical/high25th/50th/75th percentiles, build date, deck count and 'a range, not a recipe'. Missing dates/tags/catalogue, unsupported tier or fewer than10 comparable decks yield no band. It never fetches, rebuilds, loads inventory for ranges or changes a target. Async panels retain profile/route/connected ownership.68 focused role/API/UI/privacy/declaration/web checks pass; Ruff and source bounds pass. No actual card pool/catalogue, recommendations, Forge run or source fetch was used.

**E3-S43** · Matt · could · S · built

As the person who runs the gauntlet, I want to see when the popular decks list was built and what a rebuild would change, so that a rebuild never orphans results by surprise.

- Given a built catalogue, when I open Testing's Popular decks board or a deck's Against popular decks, then one muted line reads "Popular decks list built <date>", with its short sha.
- Given a catalogue older than a stated age, then the line adds a plain note of its age; it never asks for a rebuild.
- Given a saved catalogue, when I run `python -m decklab.lib.forge gauntlet build`, then before saving it prints how many opponents' lists changed and whether the standard sample would change.
- Given `gauntlet export FILE` on one PC and `gauntlet import FILE` on another, then the catalogues and saved samples arrive with a verified sha, playable decks are screened again, and no house deck's results are included.

Status: partial. Now: the first slice is built (2026-11-10; [HISTORY.md](../HISTORY.md#when-the-popular-decks-list-was-built-and-what-a-rebuild-would-change-2026-11-10-e3-s43-first-slice)): the muted "Popular decks list built <date> (<short sha>)" line on the Popular decks board and a deck's Against popular decks, with its age from 90 days old and never a request to rebuild (`gauntlet_page.catalogue_stamp`, `gtBuiltLine`), and `gauntlet build`'s printed difference before saving and on a dry run (opponents' lists changed, joined, left; whether the standard sample would change: `lib/gauntlet/catalogue.difference`). Left: `gauntlet export FILE` / `gauntlet import FILE` (catalogues and saved samples with a verified sha, playable decks screened again, no house results), which waits for Matt's decision on `FG#4` (copy the development PC's catalogue to the server, or build its own).

Decided (Matt, 2026-11-13): each PC builds its own catalogue (`FG#4` builds the server's with `gauntlet build`), so criterion 4's `gauntlet export`/`import` isn't wanted and is withdrawn; the story is complete with criteria 1-3.

Withdrawn criterion 4 (kept for the record): `gauntlet export FILE` / `gauntlet import FILE` (catalogues and saved samples with a verified sha, playable decks screened again, no house deck's results). It waits for Matt's decision on FG#4: copy the development PC's catalogue to the server, or build its own there. Criteria 1-3 (the built line on the board and Testing tab, the age note from 90 days, and gauntlet build's printed difference) are done.

Gap: the catalogue already records its build date and sha (E3-S28), and E3-S34 explains results a rebuild set aside; there is no export or import yet. From the product review of 2026-11-10. Needs Matt's decision: whether `FG#4` copies the development PC's catalogue to the server or builds its own as planned.

First slice: the date line and the build difference only: the catalogue's `built` date and short sha in `decklab/lib/api/gauntlet_board.py`, drawn in `decklab/web/gauntlet-board.js` and `gauntlet.js`, and the printed difference in `decklab/lib/forge/cli_gauntlet.py`.

**E3-S44** · Matt · could · M · built

As a deck builder doubting a simulated result, I want to read one saved Forge game turn by turn, so that I can tell a deck problem from an AI misplay before cutting or buying cards on it.

- Given a saved matchup, when I run `python -m decklab.lib.forge game <deck-id> <deck-id> --game N` (or `--pick loss|longest|timeout`), then that game is replayed from its saved seed, lists and pilots and printed turn by turn: land drops, casts and failed casts, combat, life changes and each hand at the end; `--json` gives the same as data.
- Given the replay, then it never joins the matchup's results, the field, Rankings or per-card statistics.
- Given a Commander game, then the output says it matches the saved game by outcome only, and says when winner or turns differ from the record.
- Given a result from another engine or override set, then it is refused with the reason.

Gap: saved batches keep each game's number, winner, turns and loss reason, and games replay from their seeds, but only the operator's soak probe replays one and nothing renders it. E3-S15 covers stuck and never-cast cards across games and E3-S20 the operator's whole-matchup replay. A page sheet, under the simulations setting and deck privacy, comes later. From the product review of 2026-11-10, compared with Archidekt's playtester logs.

First slice: command line only: a new `decklab/lib/forge/transcript.py` (pick and render), the one-game replay lifted from `decklab/lib/forge/cli_soak.py` into a shared helper, and the subcommand in `cli_commands.py`.

Built (2026-11-11): forge game A B --game N (the saved zero-based number) or --pick loss/longest/timeout selects a saved matchup, with optional full-key/alternate-result-folder selection. It refuses unseeded/earlier/unverified engine or override sets before setup/run. The soak probe and command share one exact one-shot launch using stored dcks, seat order, pilots and seed. Human/JSON output retain turn-by-turn land/cast/failed-cast/combat/life lines, both end hands (explicitly not captured when unavailable), seat map and saved/replayed outcome/turn differences; Commander always says outcome-only comparison. Scratch files are cleaned, and no normal result/field/Rankings/per-card pipeline is called.85 focused transcript/CLI/engine/Forge checks pass (one native qualification skip), including committed native-log parsing, exact1-game arguments, refusal-before-launch and no-writer assertions. No actual replay or engine qualification ran in this source task.

**E3-S45** · Matt · could · M · built

As a deck builder reading Forge results, I want to see how a deck develops round by round in its simulated games, and a command-line check that two identical lists test as equal, so that I can tell why a deck loses and trust a tested swap's range.

- Given games played after this is built, when I open a deck's Testing tab, then it shows the median and spread of lands in play and cards drawn for rounds 1 to 10, labelled as simulated Forge games; a matchup with a side I may not see is left out, as for token peaks.
- Given a list whose saved matchups carry no tally, when the part is shown, then it says there are no tallied games yet.
- Given `forge variant` with a placebo option, when the unchanged list plays through the paired pipeline, then the result goes only to the experiments area, and a same-seed run is reported against the pair's engine-check noise floor, not as an exact zero.

Gap: the card log keeps no per-round tally, and an unchanged list is refused. E3-S04 covers goldfish land drops, E3-S15 per-card figures, E3-S11 the paired verdict, E7-S08 the token-peak tally this copies and E11-S15 the upgrade checks. From the product review of 2026-11-10, compared with Playgroup.gg and Archidekt.

First slice: an optional `development` tally per side and round in `decklab/lib/forge/cardlog.py`, pooled in a new `decklab/lib/forge/development.py` and shown as a small table from `decklab/web/matchups-cards.js`. The placebo option is a separate slice.

Built (2026-11-11): versioned optional round histograms, strict protocol validation, merge/warm-delta handling, current-pilot/engine and both-side visibility filtering, and the Testing table are implemented. Legacy/invalid/early-ended observations remain unknown, with coverage and observed median/min/max, never synthetic zero fills. A round is two global turns; actual draws exclude opening hands, tutors and returns. The CLI unchanged-list control uses the paired coordinator in isolated experiments and reports finite ranges against exact-pair same-install engine-check disagreements, withholding equality when evidence is absent. Matt separately authorized the bounded idle-PC real qualification: final serial cardlog-check passed12 Constructed and3 Commander seeded games across plain/patch/logging/fresh/warm comparisons, with valid development packets in all15 and zero invalid. The qualified Java source is60f69e2f7eedc5cefd6fc1022126e2451f88a224f03c1d558d118617822d81ce on2.0.15-decklab-52387e83f; only after that pass was CHECKED_SOURCE updated. Earlier attempts exposed subscriber/Turn-line ordering and a warm-hook lookup; both are fixed with regressions.103 latest fixture checks pass (one qualification skip), plus earlier195 broader checks. Fixed public qualification decks only: no household deck, saved matchup, database or installation/settings change. All qualification JVMs exited.

**E3-S46** · Matt · could · M · built

As a deck builder without statistics training, I want a result to warn me when many of its games stalled or its sample is thin, so that I don't act on a figure that rests on too little.

- Given a matchup where games ending in a time limit, a draw or an error exceed a stated share, when I read it on the page or the command line, then one caution line says so with the split by who went first; its field and gauntlet rows show it too.
- Given a popular-decks group row below a stated minimum of opponents or games, when shown, then it is muted and says it has too few.
- Given a token suggestion resting on few games that made the token, when shown, then it says so.
- Given the popular-decks part, when shown, then it says how many catalogue decks of each colour and style the AI screen left out, and calls its hardest opponents "lowest observed" unless their range clears 50%.

Gap: nothing reacts to a high share of stalled games, only a one-opponent gauntlet group gets a note, and token suggestions have no floor. E3-S07, E3-S09, E3-S10 and E3-S15 cover plain words, ranges, flags and per-card floors; E3-S28, E3-S29 and E7-S08 the gauntlet groups and token peaks. From the product review of 2026-11-10, compared with 17Lands and Playgroup.gg. Pick the threshold from saved results first.

First slice: a `STALL_SHARE` constant and stalled object in `decklab/lib/forge/views.py`, one caution line in `decklab/web/matchups-results.js` and `decklab/lib/forge/cli_output.py`, and a fixture test in `decklab/tests/test_forge.py`.

Built (2026-11-11): a declared10% engineering caution threshold adds one stalled-game line for draws/time limits/errors, including perspective-correct going-first/second/unknown-starter denominators, on matchup page/CLI and field/gauntlet rows. Existing win-rate estimators remain unchanged. Groups below3 compared opponents or300 games are muted with their floor; tokens made in fewer than20 games keep observed peaks but suggest no extra copies. New catalogue entries record AI-screen provenance; public counts show exclusions by overlapping colour and style, while old/unclassified exclusions remain explicitly unknown rather than guessed. Lowest-observed wording replaces overconfident hardest labels unless the range clears50%.220 focused saved-result/field/gauntlet/source/token/UI tests pass (one qualification skip), including threshold boundary, all-denominator pooling, starter reversal, source flags and old-engine/privacy cases. This is source-tested caution policy, not a new empirical calibration from live household games; no actual simulations/catalogue rebuild or private results were read.

**E3-S47** · Matt · could · M · built

As Matt, the household admin, I want a run that a restart cut short to be offered back to whoever started it, so that a long run isn't quietly left half played.

- Given runs playing or queued, when `python -m decklab.update` reaches its restart, then it stops with a plain message naming what is busy unless `--force`.
- Given a field, gauntlet or variant run stopped by a restart or a crash, when its starter next opens Deck Lab, then the run activity icon's details offer "Unfinished run: Play the rest" and Dismiss, only to that starter and only for decks they may still see.
- Given Play the rest, when pressed, then the original request passes the usual permission and simulations-setting checks and is planned again from the saved games, so nothing is played twice.
- Given a run that finished or that a person stopped, when its starter returns, then no offer is shown; nothing ever starts by itself.

Gap: the job queue is in memory only, so queued jobs and a run's unplayed remainder are dropped, and the update command restarts without looking. E3-S06 keeps checkpointed games, E11-S47 lists what a Settings restart would stop and E11-S60 is the update command. From the product review of 2026-11-10. Automatic resume and timed starts are left out; either would need Matt's decision. Check first that a gauntlet run tops up as a field run does.

First slice: give `decklab/update.py` the busy check from `decklab/lib/api/server_restart.py`, tested in `decklab/tests/test_update.py`. A new `decklab/lib/forge/run_journal.py` and the offer in `decklab/web/runs-pill.js` follow.

Built (2026-11-11): updater reads the existing named-home-admin local busy preview and refuses busy or unverified work before stop/restart unless --force; other guards remain. Durable starter-partitioned requests offer explicit Play the rest/Dismiss after interruption, never automatic. Fresh visibility, ordinary permissions/simulations policy, exact saved lists/participants/sample, canonical side/pilot identities and AI profile hashes are rechecked before atomic claim/enqueue. Existing checkpoints plan only the remainder; completion/person Stop removes offers. Signature checks precede completion cleanup, so a changed engine/pilot/participant plan cannot silently discard an old receipt even if its new plan is complete. OS session leases avoid process enumeration; live or unknown ownership cannot authorize resume. Bounded poll/read and mounted page/profile/frame guards preserve drafts and do not wake the PC.156 focused checks pass,61 prior coordinator regressions pass and ten latest replay/privacy/AI/pilot/zero-remainder cases pass (overlap); no schema required. Real crash/power/disk-fault operational acceptance is not claimed, and no live restart, run, privacy setting or private record was changed.

**E3-S48** · Matt · could · L · built

As a deck builder wondering about one more land or a cut with no replacement, I want to test a change that alters the deck's card count, so that I needn't compare two saved decks' results by eye.

- Given a main-deck change that alters the card count, when I run `forge variant` with a size-change option, then the changed list plays the base result's opponents, game count and engine, and the difference prints with its range and the words "not paired".
- Given such a test, when judged, then it is treated as two independent samples with its own margin, and says plainly that the range is wide and many more games are needed.
- Given its games, when saved, then they go under their own result kind and never enter paired results, the field, Rankings, ratings or per-card figures.
- Given a same-size change, when I test it, then it stays on the paired path as now; a list size Forge won't play is refused with the reason.

Gap: `decklab/lib/forge/variants.py` and `decklab/web/variant.js` refuse any size change, an accepted criterion of E3-S11 (built), which changes with this story. E3-S01 and E3-S04 already judge land counts without opponents, for far less Forge time. From the product review of 2026-11-10, compared with Salubrious Snail's one-extra-land idea. Needs Matt's decision: whether an answer that will usually read "Not settled yet" after hours of games is worth building.

First slice: command line only with a fixed game count: `run_unpaired` in `decklab/lib/forge/variants.py` and `unpaired_diff` in `decklab/lib/forge/seqstats.py`, tested in `decklab/tests/test_forge_seqstats.py`.

Built (2026-11-11; Matt approved OPEN feature defaults): explicit CLI `--size-change` with a fixed `--games N` or `--quick` plays both versions against the same opponents/count on one verified engine, with independent domain-separated seed streams. A same-size change stays paired. Constructed below60 and Commander other than100 are refused; the CLI also bounds work to1,000 cards and100,000 games per arm. The independent balanced MOVER95% difference has a separate default5-point equivalence margin, one fixed final look and explicit wide-range/more-games wording. Arms have their own validated `unpaired` result kind and isolated experiments directory; checkpoint reuse avoids duplicate completed games. Normal enumeration and per-card consumers reject this kind.12 control/CLI/math fixtures and two production-runner/disposable-fake-process checks pass, with195 broader legacy/qualification/engine checks passing before the final narrow guards. No actual game, saved household result or deck was touched.

**E3-S49** · Matt · could · M · built

As a Commander deck builder, I want to test my deck head to head against the popular builds of its own commander (EDHREC's core and upgraded average decks, and a published precon with the same commander, when the catalogue has them), so that I know whether my take plays better than the common one, without treating those lists as advice.

- Given a Commander deck, when I pick "Same commander" on its Testing tab, then the run plays every playable catalogue deck whose commanders match the deck's (a partner pair in either order), core, upgraded and precon alike, not one per commander.
- Given a 60-card deck, then the choice isn't offered and the API refuses it.
- Given a trial deck (E3-S39), then its own precon is never one of its opponents.
- Given the catalogue holds no deck with that commander, then the choice says so instead of starting an empty run.

Built (2026-11-12): a Commander deck's Against popular decks offers **Which decks: A balanced sample | Same commander**. Same commander plays every playable catalogue deck whose commanders match the deck's (a partner pair in either order, a double-faced commander by its front face, case ignored), core, upgraded and precon alike, most popular first (`sample.same_commander`, `commander_key`, `commanders_of`; `forge.gauntlet.same_commander`). Its sample id hashes the commander key, so it never matches a balanced or All sample's, and once played it's saved like any other sample. `GET /api/gauntlet?commander=same` and `POST /api/gauntlet/run` read the commanders from the deck's own Commander section, never from the request; any other value, a 60-card deck, a deck without a commander, and a size, colour, style, tier or saved sample sent with it get 400, after a hidden deck's 404. A trial's own precon is left out. With no matching deck the choice says so and is disabled, and a run is refused instead of starting empty. The CLI has `gauntlet plan|play|view <deck> --same-commander`. Tests: `decklab/tests/test_gauntlet_same_commander.py` (20, sample to Node-DOM UI), with the neighbouring gauntlet modules passing. That implementation check used fixtures; live results were qualified separately below.

Live coverage qualified through HomeOps (2026-11-18, after the replay gate):
the rebuilt catalogue supplied four matching entries representing three
distinct lists. The run saved 40 new unique games, with no failure, dropped
entry or game error, and every matching entry had at least ten games. Two
identical precon entries shared one 20-game result key; the other two keys
had ten games each. The view attributes 60 entry-games because that shared
precon result appears under both entries; those are not 60 unique games.
Saved coverage and the result view were inspected. This completes the real
result gap; general household touch/Safari acceptance remains in E11-S30.

**E3-S50** · Matt · could · M · partial

Awaiting: tested list history

As a deck builder tuning a deck over many edits, I want a short timeline of the deck's popular-decks figure for each earlier list that has standard-sample games, with what changed between them, so that I can see which edits actually helped.

- Given a deck with several tested earlier lists, then its Testing tab lists up to eight of them, newest first, each with its date, figure, range and opponents counted.
- Given two neighbouring lists, then their step compares only the opponents both were tested against, with the cards added and taken out between them; a pair with no shared opponents is left uncompared.
- Given a list tested only under an older Forge, catalogue or pilot, then it's listed muted, without a figure.
- Given the search stops at a bound, then the timeline says it isn't every list.

Built (2026-11-12): `GET /api/gauntlet/history` (`decklab/lib/api/gauntlet_history.py`) reuses `gauntlet_before`'s revision walk and bounds, which now date each list by the oldest revision of its newest unbroken run (a revision whose list can't be read ends a run, so a date is never pushed back over revisions that didn't hold that list). It answers today's list and up to 8 earlier lists with standard-sample results, newest first, each with its saved date, figure, range and opponents; a list tested only under older keys is muted without a figure. Each step between neighbours names the cards added and taken out and compares only the opponents both share (`no_shared` when there are none), and when a bound left out a list with run notes the timeline says it isn't every list. The Testing tab's Against popular decks gains **Show earlier lists** (`web/gauntlet.js`). Fixture tests only. Left: a live check of Show earlier lists against saved standard-sample runs on the server, for a deck with several saved lists.

Live data checked (2026-11-18): the home-deck history endpoints all returned
`complete: true`, one current list and no earlier standard-sample entries or
comparison steps. Two current lists had older-engine results, muted without a
figure. There is no suitable saved history for the requested multi-list browser
check yet; no deck revisions or games were created to manufacture that evidence.

**E3-S51** · Matt · could · S · built

As a deck builder reading Against popular decks, I want the typical round the deck wins in and the typical round it loses in, overall and by style group, so that I can tell whether it's too slow for the table.

- Given a deck's popular-deck games, then its results show the median (and middle half) of the turns of games won and of games lost, overall, per group and per opponent.
- Given draws, timeouts, errors or games without a round count, then they're left out and counted.
- Given fewer than five games won (or lost), then that side shows its count and no median.
- Given a Commander deck, then it's labelled "simulated Forge games, 1v1, turns each", with a note that the gauntlet isn't a four-player pod.

Built (2026-11-12): `decklab/lib/forge/views.py`'s `clock(games, side)` gives the median and middle half of the rounds of games won and of games lost. It leaves out draws, timeouts, errors and games without a round count, counts them, and gives no median below five games. `field._row` keeps each pair's round tally. The gauntlet attaches a clock to each opponent and pools the games (never the medians) for each group and the overall figure, labelled "simulated Forge games, turns each" (Commander: "1v1, turns each", with a note that it isn't a four-player pod), and `GET /api/gauntlet` passes them on. The Testing tab's Against popular decks shows the overall line under the headline and a line on each group and opponent, each with its left-out count; when no game was won or lost, the overall box says so and still counts them. Fixture tests only. Not covered: the Overview's gauntlet summary and the Popular decks board.

<a id="e3-s52"></a>

**E3-S52** · Matt · should · S · built

As a deck builder reading the Popular decks board, I want to see when games were played but Forge could not give a strength figure, so I can tell whether running more games would answer my question.

- Given 20 opponents with 100 saved games each and every result flagged as nonmeaningful, then the board and library detail report the played coverage and why the figure is unavailable. They show neither a percentage nor the invitation for an untested list.
- Given some usable opponents, then the figure still uses only eligible results. A new list with zero games and a list with games in only one seat each get wording that describes their own evidence.

Built (2026-11-20): the Popular decks board, Library detail and deck Testing tab show saved coverage and the reason when a rate is unavailable. Results flagged by Forge, results with games in only one seat and zero-game lists have distinct messages. Mixed samples label the evidence used for the rate. Synthetic fixtures cover the 20-opponent, 2,000-game flagged result. FG#4 owns the engine investigation.

<a id="e3-s53"></a>

**E3-S53** · Matt · should · M · built

As a player comparing my Commander deck with published lists, I want to know how many distinct games support the result when two catalogue entries use the same list.

- Given four catalogue entries sharing three matchup keys with 40 saved games, when the entries attribute 60 games between them, then the result shows 40 distinct games and retains all four entries with their source and per-entry coverage.
- Given repeated keys within a group, then each distinct matchup contributes once to the group's evidence minimums, strength estimate, uncertainty range and turn statistics. Showing the same results under a second source cannot narrow the range. A list may still appear in each colour or style it belongs to.
- Given a test of a card change against two sources of the same matchup, then the estimate, work scheduled, stopping decision and result count their shared games once. Both source entries remain visible. An older test whose verdict could have counted the games twice offers a fresh check using the saved games.

Built (2026-11-20): the Testing summary and read-only CLI show distinct matchups and games alongside coverage attributed to catalogue entries when a result is shared. Per-entry rows retain their source, games and shared key. Each key contributes once within a group to its evidence minimum, estimate, uncertainty and turn statistics. The 40/60 fixture retains four entries over three matchup keys and checks statistics against the single-source result.

<a id="e3-s54"></a>

**E3-S54** · Matt · could · S · built

As a deck builder choosing two cards that work together, I want the chance of drawing both by a chosen turn, so I can judge how often I will have the pair in hand.

- Given exactly two distinct card names selected in Stats, then I can read the chance of seeing at least one copy of each under the displayed list, turn and play/draw assumptions. The existing chance of seeing either card remains available.
- Given one copy of each in a 99-card library and seven cards seen, then the unrounded probability is `7 × 6 / (99 × 98)`. Multiple copies of one name, either list version and cards starting outside the library are accounted for.

Built (2026-11-20): Chance to draw shows both **Either card** and **Both cards** when exactly two names are selected. The selected turn and the by-turn table share the same natural-draw assumptions. The shown list supplies the library and merges printings of each name. `test_stats_draw_odds.py` covers every draw size of a small enumerated library, the 99-card singleton example, both list versions and cards outside the library.

---

<a id="e3-s55"></a>

**E3-S55** · Matt · should · L · partial

As a player taking a Commander deck to a social night, I want to test it against three published precons in a four-player pod, so that I can see how it plays in a multiplayer game even when it is my only saved deck.

- Given one saved Commander deck I may see, when I choose a lineup, then the preview names three engine-supported published precons and shows their list sources, the games still to play and the estimated time. Starting follows the existing simulation policy and explicit confirmation.
- Given the run finishes, then its results name the lineup and verified game counts, show the deck's results across the seat rotations and sit beside the other four-player simulations. The existing 1v1 Against popular decks figures stay tied to their own games.

**Gap.** Against popular decks (E3-S28) uses published lists in 1v1. Four-player pods (E9-S11) take four distinct visible saved decks. A player with one deck needs to create the other three in their library to test that lineup.

**First slice.** Offer a curated lineup from the existing catalogue and use the current pod preview, engine admission, rotation and result flow. Check the route, privacy and a representative lineup with fixtures. Qualify an actual run in an approved idle window.

**Now (2026-11-21).** Four-player pods offers a published-precon lineup with one saved deck and three stock lists from the Forge-screened catalogue. Review the sources, remaining games and estimate before Start. Saved results include the tested deck's record by starting seat.

Awaiting: approved idle forge run

## E4: Get ready, play and learn

This epic covers getting physical decks onto the table and learning from the games played: choosing the decks, pulling and sleeving the cards from home's shared pool on Build decks (#/assembly, the packing plan), reading a deck's How to play and practising opening hands, playing with sideboard plans, and recording the result on the Game log (#/play). Each game is seen only by the spaces whose decks it names, a side whose deck the viewer may not see shows only as words such as "one of the home decks", and each space changes only its own side (E10-S32). Teaching the rules is left to products like the Beginner Box, so Deck Lab keeps teaching minimal. User1 uses Deck Lab on her phone, so Build decks and the Game log on a phone matter most.

Open: E4-S19.

**E4-S01** · Matt · must · L · built

As a player getting ready for a game at home, I want one list of what to pull, move and put back to assemble the decks we're about to play from the shared pool, with each physical copy counted once, so that the decks can go together tonight without hunting through storage or double-booking a card.

- Given one or more home decks selected (up to 12), when the plan is worked out, then each deck shows steps for sleeves, pull from storage, move from other decks, basics, tokens, put back and pack, and no physical copy is assigned twice.
- Given a needed card held by a built deck or intact product outside the plan, then 'Copies reserved elsewhere' names the holder. A move is planned only for copies released by a donor deck whose revised saved list is also selected; selecting an unchanged donor or an intact product doesn't free its cards.
- Given the plan is opened from a home deck page's More menu, then that deck is preselected with the list shown (Planned or Play-now).
- Given a deck outside home's space, then the plan refuses it: as a missing deck when the viewer can't see it, else with the plain reason that Build decks is for home's decks. Anyone outside home gets 403 for the whole plan.

Now: Built 2026-10-15, with the reservation rule above. Physical-device testing remains with E2-S22.

Evidence:
- `decklab/web/assembly.js`: packDeck, renderAssemblyPlan ('Copies reserved elsewhere')
- `decklab/lib/api/assembly.py`: MAX_DECKS, _preview, _deck_sections, plan_counts, require_sees_home_records
- `decklab/web/deck.js`: deckBuildLink, the head's Build deck or Review build button with the deck and list
- `decklab/tests/test_collection_assembly.py`: AssemblyTests

**E4-S02** · User1 · should · M · built

As a player packing a deck alongside Matt, I want my progress through the packing plan to be the same on whichever device either of us is holding, so that we can split the pulling between us and not lose our place if the phone locks or we switch to the iPad.

- Given a card ticked on one device, when the same plan is opened on another device, then it shows as ticked.
- Given both people tick cards at once, then neither tick is lost.
- Given the plan changes (a deck added or removed), then ticks for tasks still in the plan are kept, and changed tasks need checking again.

Decided (Matt, 2026-10-13): User1 packs on her phone while Matt uses another device, so this is the usual case.

Now: Built 2026-10-15 ([HISTORY.md, Share Build decks progress across devices](../HISTORY.md#share-build-decks-progress-across-devices-2026-10-15)), home profiles only. Physical-device testing remains with E2-S22.

Evidence:
- `decklab/web/assembly-progress.js`: wirePackTicks, packSync, packClearTicks
- `decklab/lib/api/assembly_ticks.py`: packing_ticks
- `decklab/tests/test_assembly_ticks.py`: AssemblyTicksTests
- `decklab/tests/test_packing_state.py`: MemoryPackingTests, PgPackingTests
- `decklab/tests/test_assembly_progress_ui.py`

**E4-S03** · Matt · should · M · built

As a player who has just finished putting a deck together, I want to record from the packing plan that the deck is now physically built, with its sleeves and deck box, so that the shared pool counts its cards as in use and the library shows it as built, without a separate trip to the editor.

- Given every card check of a deck in the plan is ticked, when I choose Mark as built, then a review asks for its sleeves and deck box (its owner's or shared ones; kit already chosen while it was being built is prefilled and kept unless changed), and the deck's status becomes built in the same change.
- Given the deck has both lists, then the review asks which list was built (Built version); changing it returns to fresh card checks.
- Given the change is saved, then the affected decks' availability tables are refreshed in the same change; if a table can't be refreshed, then the result says so and links to Tables out of date.
- Given I cancel the review, then nothing is written; ticks alone never change a deck's status.

Now: Built 2026-10-15 ([HISTORY.md, Finish building and physical stand-ins](../HISTORY.md#finish-building-and-physical-stand-ins-2026-10-15)). Physical-device testing remains with E2-S22.

Evidence:
- `decklab/web/assembly.js`: packCanFinish, packMarkBuilt
- `decklab/web/assembly-sheets.js`: packReviewBuilt
- `decklab/lib/api/assembly_completion.py`: _BuildPlan
- `decklab/tests/test_assembly_completion.py`: AssemblyCompletionTests
- `decklab/tests/test_assembly_kit.py`, `decklab/tests/test_assembly_completion_ui.py`

**E4-S06** · User1 · must · M · built

As a beginner about to play a deck, I want to read how my deck is meant to win, what to look for in an opening hand and what to watch out for, in plain words with the cards' pictures a tap away, so that I can play it sensibly without asking Matt every turn.

- Given a deck whose Notes have game plan, mulligan, sideboard or watch-out topics, when I open the Overview tab, then How to play shows each as a folding topic, with card names that open the card viewer.
- Given the decklist changed after the notes were written, then a warning says the guide may be out of date.
- Given a deck with no such notes, then the page says 'No play guide yet' and what would fill it.
- Given purchase or simulation prose in the Notes, then it isn't shown in the guide.

Now: the guide is only what's written in the deck's Notes; Deck Lab doesn't write strategy itself.

Evidence:
- `decklab/lib/api/guide.py`: playing_guide
- `decklab/web/guide.js`: guideSection, guideInline
- `decklab/tests/test_guide.py`: ExtractionTests, GuideApiTests, GuideRenderingTests

**E4-S07** · User1 · wont · L · not_wanted

As a beginner who doesn't know all the rules yet, I want short explanations of the keywords, terms and turn steps that come up in my deck, so that I can learn the game while playing without looking things up elsewhere.

- Given a card in the viewer with a keyword (such as ward or flash), when I tap the keyword, then a one- or two-sentence plain explanation shows, citing its source.
- Given a deck, when I open How to play, then a 'Terms in this deck' topic lists the keywords its cards use.
- Given the explanations come from the official rules or Scryfall data, then they aren't written from memory.

Decided (Matt, 2026-10-13): teaching the rules in Deck Lab stays minimal; products like the Beginner Box do that. The in-context help that exists (How to play from the deck's Notes, including a hand-written Jargon topic, and the card viewer's rules text) stays.

Evidence:
- `decklab/lib/api/guide.py`: playing_guide (picks up a hand-written jargon topic)
- `decklab/web/card-viewer.js`: no keyword or glossary handling

**E4-S08** · User1 · must · S · built

As a beginner learning when to mulligan, I want to deal practice opening hands from my deck and take London mulligans, so that I get a feel for what this deck's hands look like before a real game.

- Given a deck page's Practice tab, when I deal a hand, then seven cards from the list shown are dealt as pictures with land and spell counts, and 'Keep or mulligan?'.
- Given I mulligan, then a new seven is dealt and I'm asked to choose cards for the bottom before keeping.
- Given a Commander deck, then I can choose to make the first mulligan free (off by default).
- Given I keep, then I can draw further cards, and nothing in the deck or inventory changes.

Evidence:
- `decklab/web/hands.js`: OpeningHand, manualHandsSection, handStatus, handCounts
- `decklab/tests/test_play_ui.py`: test_london_mulligan_draws_seven_and_bottoms_exactly_once, test_free_multiplayer_mulligan_reset_and_empty_library

**E4-S09** · User1 · could · M · built

As a beginner practising opening hands, I want to be told after I decide whether the hand I dealt is a keep for this deck, and why, in plain words, so that I learn this deck's mulligan decisions rather than guessing.

- Given a dealt opening hand, when I choose Keep or Mulligan, then the page says what the deck's keep rule would do (for example 'Keep: 3 lands and a 2-drop'), with its source.
- Given the deck's Notes have a mulligan topic, then that advice is shown next to the hand.
- Given a hand the rule calls borderline, then it says so instead of giving a firm answer.

Decided (Matt, 2026-10-13): teaching in Deck Lab stays minimal, so this is a could.

Evidence:
- `decklab/lib/api/keep_rule.py`: view (the goldfish's Karsten keep rule and its sources, read-only), keep_land (lands and spell // land cards, as the simulation counts)
- `decklab/lib/api/deck_page.py`: the practice payload's `keep_rule` and each main-deck line's `keep_land`
- `decklab/web/hands.js`: keepVerdict, keepAgreement, handAdvice/keepVerdictBox (shown after Keep or Mulligan, linked to its source), mulliganNotes, handCounts (counted as the rule counts)
- `decklab/tests/test_keep_rule.py`

Built (2026-11-12): after **Keep hand** or **Mulligan**, Deal a hand on the Practice tab says whether the deck's keep rule agrees, and why, in plain words about lands. The rule is the practice games' goldfish rule (Karsten's): keep 7 cards with 2 to 5 lands, 6 or 5 after bottoming with 2 to 4, always keep 4 or fewer; a free multiplayer seven is kept with 3 to 5 lands, and spell // land cards count as lands. `GET /api/deck` sends it read-only as `keep_rule` with each main-deck line's `keep_land`, and the verdict links to its source. A land count at either end of the range is borderline, and the page says either choice is fair. A hand judged at Mulligan is bottomed first, as the rule does, and the hand's counts line counts lands the same way. The Notes' Mulligans or Opening hand topic shows beside any dealt hand, with the stale-guide warning. Nothing is saved. Limits, by design: the verdict judges lands only, not curve or colours, and "borderline" is Deck Lab's reading of the range's ends, not the rule's own label.

**E4-S11** · User1 · must · M · built

As a player who has just finished a game at home, I want to record who won in one tap, with mulligans and notes only if I want them, so that we keep a history of our games without it feeling like paperwork.

- Given the Game log (or a deck's More > Game log), when I choose both decks and tap '<name> won' or Draw, then the game is reviewed by the server, shown in a toast with Undo for 8 seconds, and saved.
- Given More details, then I can set the date (not in the future), names, mulligans, a sideboard plan and notes.
- Given a saved game, then it keeps snapshots of both lists, and Correct this game keeps a preview step and offers only what's mine to change.
- Given neither deck is one I may edit, then the save is refused with 'A game you record needs one of your decks in it.'
- Given a deck I may not see, then I can't name it in a game (it answers as a missing deck), and a recorded side I may not see shows only as its space's words.

Now: the privacy rules were built 2026-10-18 ([HISTORY.md, Mixed Game-log records](../HISTORY.md#mixed-game-log-records-2026-10-18)).

Evidence:
- `decklab/web/play.js`: playQuickRecord, playListWords
- `decklab/lib/api/play_records.py`: _game, _snapshot, _view, save_game
- `decklab/lib/permissions.py`: play.record
- `decklab/tests/test_play_ui.py`: test_quick_record_undo_saves_nothing_and_hiding_the_page_saves_at_once, test_a_hidden_side_shows_its_words_only_and_goes_back_unchanged
- `decklab/tests/test_play_records.py`: PlayMemberRulesTests

**E4-S12** · Matt · should · S · built

As a player comparing our decks, I want to see head-to-head wins and draws between two decklists, and filter games by deck, so that we can see which of our decks has been doing well in real games.

- Given recorded games, when I open the Game log, then Head to head groups games with the same two lists and counts wins and draws per side.
- Given I filter by a deck, then only games with that deck are shown (the filter offers only decks I may see).
- Given a deck's list changes, then games with the old list are kept and grouped separately.

Evidence:
- `decklab/web/play.js`: playMatchupSummaries, playSideKey
- `decklab/lib/api/play_records.py`: play_overview
- `decklab/tests/test_play_ui.py`: test_session_summary_balances_seats_and_keeps_list_revisions_separate

**E4-S13** · Matt · could · M · built

As a player who uses Forge to judge decks, I want to see our real head-to-head record next to Forge's predicted win rate for the same two lists, so that I know how far Forge's verdicts hold up for our decks and our play.

- Given recorded games between two lists that also have a Forge result, when I open the pair's matchup page or Head to head, then both are shown side by side with the number of real games.
- Given only a few real games, then the page says the real record can't confirm or contradict Forge yet.
- Given the lists differ from Forge's (an older list), then they aren't paired.

Now (2026-10-26): [Real games is shown beside the Forge result](../HISTORY.md#real-games-beside-forge-results-2026-10-26-e4-s13) on a pair's matchup page. Only the same deck identities and historical main-deck/commander cards actually played count, with rename aliases and either recorded seat order handled. The separate human wins/draws/sample and plain wins-per-all-games share use a below-10 warning; ten or more games remain observational, not certification.

Evidence:
- `decklab/lib/api/play_comparison.py`, `forge_runs.py`: read-only aggregate over visible historical played sections, exact pair identities/cards, rename and seat mapping; printing choices and unused Sideboard/Companion sections are outside this comparison
- `decklab/web/matchups-play.js`, `matchups-results.js`: static Real games panel beside the verdict, explicit plain human denominator versus Forge's balanced headline, matching-scope note and honest unavailable/unsupported states without false zero counts
- `decklab/tests/test_play_comparison.py`, `test_matchups_play_ui.py`: historical changed/sideboarded cards, permissions, generic failures, strict counts/dates, reverse sides, zero/draws, 9/10 threshold, text escaping and no actions or extra reads

The panel exposes only aggregate counts and dates, with no player names, notes or game-record ids. It neither starts simulations nor changes Forge field ratings.

**E4-S14** · Matt · should · M · built

As a player playing best of three, I want to write down which sideboard cards come in and out against a particular opponent deck, so that between games I swap the same cards each time instead of deciding again at the table.

- Given a list with a sideboard and an opponent list, when I make a sideboard plan, then I set equal quantities in and out, and the deck itself never changes.
- Given either list changes later, then the plan shows as stale.
- Given I record a game using the plan, then the game stores the sideboarded list.
- Given someone else saved the plan meanwhile, then my save is refused and I'm asked to review it again.
- Given a plan, then it is only its deck's space's: the deck must be one of my space's, and an opponent I may not see is kept only as its space's words.

Evidence:
- `decklab/lib/api/play_records.py`: _plan_moves, _sideboard, _save, save_sideboard
- `decklab/web/play.js`: playPlanForm
- `decklab/tests/test_play_records.py`: PlayRecordsTests, PlayMemberRulesTests
- `decklab/tests/test_play_ui.py`: test_sideboard_form_uses_finite_source_quantities_and_reviews

**E4-S15** · User1 · should · S · built

As a player between games at the table, I want to see the sideboard plan for the deck I'm facing right where my deck is, so that I can swap cards in seconds without going to another page and matching list versions.

- Given my deck's page, when I pick the opponent's deck, then the matching sideboard plan shows its ins and outs as card pictures.
- Given no plan exists for that opponent, then the deck's Sideboard notes topic shows if there is one, with a link to make a plan.
- Given the plan is stale, then it's still shown, with a plain warning.

Now: Built 2026-10-15 ([HISTORY.md, Opponent sideboard plans on the deck page](../HISTORY.md#opponent-sideboard-plans-on-the-deck-page-2026-10-15)). Physical-device testing remains with E2-S22.

Evidence:
- `decklab/web/deck-sideboard.js`: deckSideboardSection, deckSideboardPlan, deckSideboardNotes
- `decklab/lib/api/play_records.py`: play_overview, _plan_cards
- `decklab/tests/test_deck_sideboard_ui.py`: DeckSideboardUiTests

**E4-S16** · Matt · could · L · built

As a player planning sideboards, I want to test a sideboard plan against its opponent in simulated games, so that I know the swap helps before relying on it in a real best of three.

- Given a saved plan, when I preview it, then its exact still-visible deck snapshots produce a printing-aware post-board list and a conditional game-budget guide, without changing lists or starting games; stale or unavailable pairs refuse safely.
- Given a sideboard plan, when I start a test, then Forge plays the sideboarded list against the opponent on the base list's games and gives a Better / Worse / Makes little difference verdict.
- Given the simulations setting doesn't let me start runs, then the reason shows beside Start.
- Given the plan's lists change, then the old test is marked as for an older list.

Now: Built 2026-10-29 ([HISTORY.md, Sideboard-plan tests](../HISTORY.md#sideboard-plan-tests-2026-10-29-e4-s16)). The read-only preview (2026-10-28) now starts a paired test of the post-board main list on the base list's games (`POST /api/play/sideboard-test`), behind the preview's checks and the simulations setting; **Tests of this plan** lists its verdicts and marks tests of an older list.

Evidence:
- `lib/api/sideboard_preview.py` and the GET-only `feature_routes.py` registration: own-space record visibility before validation, fixed hidden/removed-opponent refusals, one pinned current inventory, bounded complete rows, authoritative plan transfers and derived snapshot digest.
- `lib/api/sideboard_test.py`: start_sideboard_test (the preview first, so a hidden plan is a 404 before any 403; then require_start; Forge's entries bound to the record's verified snapshots; variant_page's _VariantRun, _ready and _submit), sideboard_tests (_for_plan, _today, older_list).
- `web/sideboard-preview.js`: explicit fetch, literal section/printing comparisons and full post-board list, spvStart (the simulations setting's reason under a disabled Start), spvTestsOpen and spvTestsAnswer (whole-answer validation, older-list marks), with the original profile/page/sheet/control guards.
- `decklab/tests/test_sideboard_test.py` (21 cases over the real forge package with test_variant_api's stand-in run_test) and `test_sideboard_test_ui.py` (10 Node DOM cases, a not-settled verdict included), with the preview's 24 backend and 22 UI cases.

Gap: Forge games are still best of one, so a test measures only the post-board main list against the opponent's game-one list; the sideboard itself and the opponent's own plan aren't played. Real Forge games keep the separate authorization and idle-PC gates; browser/device and actual PostgreSQL qualification were not run.

**E4-S17** · User1 · should · S · built

As a player taking a deck to the table, at home now and later at a Commander night, I want a printed sheet with the decklist and its play guide, so that I can check the list and the plan without a phone at the table.

- Given a deck page, when I choose More > Print play sheet, then the list shown (Planned or Play-now) and its How to play topics print.
- Given the list changed after the notes, then the sheet says the guide needs review, with the date.
- Given More > Copy decklist or Download decklist, then the list comes out in Arena/MTGO form.

Evidence:
- `decklab/web/deck-tools.js`: exportedDeck, downloadDeck, copyDeck, printDeck
- `decklab/tests/test_deck_tools.py`: test_export_preserves_selected_cards_faces_sections_and_printing

**E4-S18** · Matt · could · M · built

As a player at a social Commander night, I want to record a multiplayer game, including opponents who have no deck in Deck Lab, so that our Commander decks' real results are kept alongside our games at home.

- Given a 3- or 4-player pod, when I record a game, then I can name each seat with one of my space's decks or a free-text opponent and choose the winner.
- Given an opponent with no Deck Lab deck, then no deck snapshot is needed for that seat.
- Given these games, then Head to head keeps them apart from 1v1 games at home.

Now: Built 2026-10-28 ([HISTORY.md, Reviewed Commander pod records](../HISTORY.md#reviewed-commander-pod-records-2026-10-28-e4-s18-e9-s16)). Three or four stable seats, captured own-space Commander lists, private external labels, winner/draw, date and notes use explicit review/Save. Pods have their own cards and count, outside 1v1 results.

Evidence:
- `lib/state/pods.py`, `lib/state/play.py`: strict content discriminator, actual deck references and stable-seat validation, with unchanged legacy record bytes.
- `lib/api/play_pods.py`, `lib/api/play_records.py`, `lib/feature_routes.py`: permission-checked selectors, historical snapshot reuse, reviewed saves and separate overview buckets.
- `web/play-pods.js`, `web/play.js`, `web/compare.js`, `lib/api/play_comparison.py`: explicit form/review, literal labels, original-context guards and strict 1v1 separation.
- `lib/api/activity.py`, `lib/api/activity_summaries.py`, `db/space_remove.py`: private generic Activity and whole-record departure handling.
- `tests/test_pod_model.py`, `test_pod_store.py`, `test_pod_lifecycle.py`, `test_play_pods.py`, `test_play_pods_ui.py`: isolated model, fake-store, privacy, lifecycle, API and DOM fixtures. Genuine PostgreSQL, browser/device and Commander-night acceptance remain separate.

Implementation boundary: the version-1 envelope is preserved; explicit pod content has its own game version and seat list. Every captured deck belongs to the recording space. New/replacement selections require a current visible Commander list; corrections keep unchanged historical snapshots. Player/external commander labels remain private even when games are Public. Closing a form never saves. No migration or Forge pod engine is needed. This bounded slice preceded cross-device editor drafts because the game store already supplies revision checks and snapshots, while drafts need a separate private store and lifecycle. E4-S26's multiplayer counter can now build on this model.

**E4-S19** · Space members · could · S · partial

As a space member playing my own deck against Matt or User1, I want the game record to name both players correctly without typing, so that games between spaces show up properly in the Game log.

- Given home's decks are Public and I record a game of my deck against one, then the other side defaults to that deck's player's name, not 'Opponent'.
- Given the other player isn't a profile, then I can type a name.
- Given home's decks aren't Public, then I can't name one in a game (it answers as a missing deck; E10-S32).

Evidence:
- `decklab/web/play.js`: playPlayers (the other profile of the visitor's space, else 'Opponent'), playQuickRecord (More details name fields)
- `decklab/lib/api/play_records.py`: _game

Gap: Criterion 1 isn't met: playPlayers gives a person-space visitor 'Opponent' rather than the chosen deck's player. Home's decks can be made Public since E10-S28 (live 2026-10-19), but none is yet, so it can't be tried with real data.

**E4-S21** · User1 · should · M · built

As a player whose deck is still being built, I want to know, before tonight's game, which cards in the deck are stand-ins and what each one stands for, so that we both know what the stand-ins mean at the table.

- Given a deck with cards neither owned nor free, when the packing plan is made for it, then each such card gets a suggested stand-in (a free owned card), or 'Any spare card' if none fits.
- Given the chosen stand-ins, when Overview or Build decks is opened, then it lists 'X stands for Y' with Y's picture and rules text one tap away.
- Given the play sheet is printed, then it records the stand-in mappings alongside the unchanged logical decklist.
- Given a stand-in is chosen and saved for the deck, then it is kept for the next game until the real card arrives.
- Given the real card is received, when the deck is next packed, then the plan says which stand-in to retire, and finishing that plan records the repack.

Now: Built 2026-10-15 ([HISTORY.md, Finish building and physical stand-ins](../HISTORY.md#finish-building-and-physical-stand-ins-2026-10-15)). These are physical markers, not strategic substitutes (those are E2-S07).

Evidence:
- `decklab/lib/decks/standins.py`: set_choices, install_stand_ins, physical_counts
- `decklab/lib/api/assembly_markers.py`: plan_standins
- `decklab/lib/api/assembly_standins.py`: save_standins
- `decklab/web/deck-standins.js`: deckStandinsSection; `decklab/web/deck-tools.js`: printDeck
- `decklab/tests/test_assembly_standins.py`, `decklab/tests/test_deck_standins_ui.py`

**E4-S22** · Matt · should · S · built

As a player who plays the same opponent at home, I want each deck to say which decks it's usually played against, so that we pick a fair pair for tonight without having to remember which deck goes with which.

- Given a deck with its usual opponents recorded (one or more deck ids, in the same space), when its deck page opens, then the Overview names each one with a link to its page, and the opponent's page names this deck in return.
- Given a viewer who may not see one of the two decks, then that link isn't shown to them.
- Given Build decks or a new Forge matchup, when one deck is picked, then its usual opponents are offered first.
- Given an opponent deck is deleted, then the link is dropped and no page shows a broken one.

Now: Built 2026-10-15 ([HISTORY.md, Usual opponents on decks and pickers](../HISTORY.md#usual-opponents-on-decks-and-pickers-2026-10-15)).

Evidence:
- `decklab/lib/decks/opponents.py`: parse_usual_opponents, set_usual_opponents
- `decklab/lib/api/opponents.py`: opponents_view, save_opponents
- `decklab/web/deck-opponents.js`: deckOpponentsSection, openDeckOpponents
- `decklab/tests/test_opponents.py`, `decklab/tests/test_deck_opponents_ui.py`, `decklab/tests/test_usual_opponent_pickers_ui.py`

**E4-S23** · Matt · should · S · built

As a player who has already gathered a deck's cards, I want to confirm a clear group of packing checks in one action, so that I can finish building without ticking every card individually.

- Given the packing plan, when I choose Tick all card checks for a deck, then that deck's unchecked card checks for the displayed list and scope are marked together, and I can still change individual checks.
- Given other decks, optional kit and token checks, or a sideboard outside that scope, then their checks stay as they were.
- Given I undo it, then only that action's changes are reversed.
- Given a bulk confirmation, then progress, physical availability and the separate Mark as built review stay distinct and accurate; missing and incoming cards stay unresolved.

Now: Built 2026-10-16 ([HISTORY.md, Bulk packing card checks](../HISTORY.md#bulk-packing-card-checks-2026-10-16)).

Evidence:
- `decklab/web/assembly-progress.js`: packBulkControl, packBulkTasks
- `decklab/tests/test_assembly_bulk_ui.py`: AssemblyBulkUiTests
- `decklab/tests/test_assembly_bulk_safeguards.py`: BulkPackingSafeguardsTests

**E4-S24** · Matt · should · M · built

As a player building a deck, I want to assemble its main deck separately from its sideboard, so that a playable main deck can be ready while some or all sideboard cards remain unbuilt or missing.

- Given a deck with a sideboard, when I open its packing plan, then I can choose the main deck with no sideboard, the whole sideboard, or chosen sideboard quantities.
- Given a complete main deck and an incomplete or missing sideboard, when I finish the main-deck build, then the missing sideboard doesn't block it and its unfinished state stays clear.
- Given only some sideboard copies are physically assembled, then reservations, kit counts and progress reflect those actual cards, while the intended sideboard list remains available.
- Given a smaller sideboard than the one already packed, then the plan shows the Put back actions and the review names the removals.
- Given an omitted or missing sideboard card, then its remaining intent can still be found for that deck (E5-S23).

Now: Built 2026-10-16; the main deck is always built complete (or with the Play-now list and stand-ins), and sideboard-first or partial-main builds aren't offered ([HISTORY.md, Main-only builds, partial sideboards and retained deck intent](../HISTORY.md#main-only-builds-partial-sideboards-and-retained-deck-intent-2026-10-16)).

Evidence:
- `decklab/lib/decks/assembled.py`: install, clear
- `decklab/lib/api/assembly_sections.py`: sideboard_choices, recipe
- `decklab/web/assembly-sections.js`: packSideboardChoice, remainingIntentPart
- `decklab/tests/test_assembled_model.py`, `decklab/tests/test_assembly_sections_ui.py`, `decklab/tests/test_assembly_sections_safeguards.py`

**E4-S25** · Matt · could · S · built

As a player who wants to play a Planned list before every card has arrived, I want to print proxies of the missing cards, so that we can play the deck as planned at home now.

- Given a deck with missing Planned-list cards, when Print proxies is chosen, then a page of card-sized images of those cards (one per missing copy) opens ready to print.
- Given the printed page, when it is printed at 100%, then each card is 63 × 88 mm.
- Given a card in the Play-now list's stand-ins, when proxies are printed, then the sheet notes which stand-in each proxy covers.

Decided (Matt, 2026-10-27): added from the comparison with proxy sites. Proxies are for casual home games only, where legality is ignored.

Built 2026-10-27: More's **Print proxies** on the deck page, for a viewer who sees the deck's space's inventory, prints one 63 × 88 mm picture (the large one, with a double-faced card's back after its front; a card with no picture as its words) for each missing Planned-list copy, nine to a page, after a first page listing them in print order with the stand-in each covers and the copies on the way (not printed). From the Play-now list it reads the Planned list first. Nothing is saved.

Evidence:
- `decklab/web/deck-print.js`: printProxies, proxyCopies, proxyPiece, proxyIntro, offersProxies; printCardSheet and cardSizePages, the card-size layout a box label (E8-S21) can reuse
- `decklab/web/deck.js`: deckMoreItems (Print proxies)
- `decklab/web/deck-tools.css`: the `cards` page (6 mm margin) and `.card-page`, `.proxy-card`
- `decklab/tests/test_deck_proxies_ui.py`

**E4-S26** · Matt · could · M · built

As a player at the table, I want a life counter on my phone (life, poison, commander damage, a timer) that ends by recording the game, so that keeping score and logging the result are one step.

- Given two decks chosen from the Game log, when the counter starts, then each player's life (20, or 40 for Commander) shows full screen with large tap targets.
- Given a two-player game in progress, when a player reaches 0 or concedes, then Record result opens with the winner filled in.
- Given a two-player Commander game, when commander damage is tracked, then it is kept per source commander and reaching 21 opens the result review.
- Given E4-S18's 3–4-seat game records, when a pod counter ends, then each seat's life and commander damage have been tracked separately and its reviewed result saves as a pod, outside 1v1 totals.
- Given a pod, when a seat is marked out, then the remaining seats continue; the result review opens when one remains or End game is chosen. Commander damage remains separate per source commander, including a player with more than one commander.

Decided (Matt, 2026-10-27): added from the comparison with TopDecked. Multiplayer results remain E4-S18.

Now: built 2026-10-29 ([HISTORY.md](../HISTORY.md#source-aware-two-player-life-counter-2026-10-29-e4-s26)). New two-player counters keep actual commander sources separately; the pod counter does the same for three or four seats. Counts resume locally, while results enter explicit reviewed game forms and retain the normal 1v1/pod separation.

Evidence:
- `web/life-source-model.js`: strict v2 packets, 20/40 life, independent sources including own commanders, poison, concede, Undo and source-preserving new-session transitions.
- `web/life-counter.js`: v2 and labelled legacy launchers, scoped local storage, owned taps/holds, terminal-release handoff, wake/visibility guards and session-safe cleanup.
- `web/play.js`: `lifeSourceReview` and the v2-only ordinary result form, explicit current list/plan replacements and verified preview/save responses; normal corrections and quick-record timing are unchanged.
- `web/pod-life-model.js`, `web/pod-life-counter.js`, `web/play-pods.js`: three/four-seat counts, separate partner sources, first-out continuation and explicit pod result review.
- `tests/test_life_source_model_ui.py`, `test_life_source_counter_ui.py`, `test_life_source_bridge_ui.py`, the three `test_pod_life_*_ui.py` suites and `test_life_counter_ui.py`: guarded pure-model, fake storage/DOM, gesture, ownership, stale-choice and legacy regression checks.

Compatibility: existing v1 aggregate counters remain explicitly labelled legacy. Their bytes are retained until an actual user change; no positive historical total is assigned to a current commander, split between partners or silently reset. New games use v2. Changed/deleted selectors can still resume counting but need explicit current replacements before recording; changed selected sideboard plans require a current-plan or None acknowledgement. Held terminal counts open the form only on a matching foreground release, while interrupted gestures leave an explicit Record action. All result saves remain explicit.

Rules: [Wizards' current Comprehensive Rules](https://media.wizards.com/2026/downloads/MagicCompRules%2020260925.txt), checked via [the official rules page](https://magic.wizards.com/en/rules) on 2026-10-29, keep damage from each commander separate (903.10a and 702.124d); stable own-source identities also cover control changes. The counter is bookkeeping, not a card-rules engine. Actual browser/device and Commander-night acceptance remain separate; E2-S22 owns the household hardware check.

**E4-S27** · User1 · wont · S · not_wanted

As a player who packed two decks for a game at home, I want Deck Lab to offer to record the result the next time I open it, so that the Game log gets filled without my remembering to open it.

- Given a Packing plan in which two decks of the viewer's space were pulled within the last day (their shared ticks, or Finish building), when the library or either deck's page opens, then one dismissable notice offers "Record last night's game: A against B", opening the Game log's one-tap record with both decks chosen (E4-S11).
- Given the result is recorded, or the notice dismissed, then it doesn't come back for that packing session.
- Given the two decks aren't both the viewer's to see, then no notice is shown.
- Given nothing was packed, then nothing changes.

Decided (Matt, 2026-11-03): recording games isn't necessary, so nothing prompts for it. The Game log stays as it is, for whoever chooses to use it; features that read it (last played, tonight's pairs, pod records) stay empty without games.

**E4-S28** · Matt · should · M · built

As Matt, building a deck on an iPad, I want Build decks to be easy to find and to work from big pictures, so that I can put a deck together with the device propped beside the storage box.

- Given a home deck, when I open its page, then **Build deck** (**Review build** once built) is on the head beside Edit, not in More; a trial of a precon not owned has neither, as Build decks doesn't offer it.
- Given a plan at any width, then its cards are picture tiles at least 220 px wide from a tablet up, two across on a phone, and token tiles are the same size with the normal picture.
- Given a tile opened in the big view, then the same tick is beside the card, and while the Text panel is shut it says what the tick means and for which deck.
- Given a card with several printings, then a drop-down on the tile and in the big view chooses one, its code and number first so a closed drop-down still tells them apart, with Split between printings for a mix.
- Given two decks in a plan, when one picks a printing's copies, then the other is offered only what's left, so finishing them together is never refused over an optional record.
- Given a deck's tokens, then they're pictures with a name and one short line, longer words in the big view, ticked on the tile or there; a token with no card has no tick.
- Given tokens missing, unticked, unsaved or unreadable, then Mark as built, "All packed." and the bar's counts don't wait for them: the step is unnumbered and headed Tokens (optional).

Decided (Matt, 2026-11-04, building on an iPad): "thumbnails for cards need to be bigger. need to be able to tick off cards from big view. make it easier to select printings, perhaps from drop down list. token list has a huge amount of text and no images at all. i couldnt find where to get to deck building page, despite having done it before. the button to build deck needs to be with normal deck page, not in the more dropdown. tokens should not prevent ability to build deck, they are always optional. tokens can be scraps of paper so cant gate on them."

Now: built 2026-11-04 ([HISTORY.md](../HISTORY.md#build-decks-on-an-ipad-2026-11-04-e4-s28)); tried in headless Chrome with iPad-sized touch emulation, not yet on the iPad.

Evidence:
- `decklab/web/deck.js`: deckBuildLink; `assembly.js`: packTile, PACK_TILE_SIZES; `assembly-switcher.js`: packViewerPanel, packViewerSync, packViewerTask, packOpenCard; `printings-in-box.js`: packPrintingRoom, packPrintingPicks, packPrintingMake; `assembly-tokens.js`; `assembly-progress.js`: wirePackTicks; `cards-ui.js`: tokenTile, tokNormal
- `decklab/lib/api/assembly_printings.py`: annotate's set_name; `decklab/lib/api/assembly_tokens.py`
- `decklab/tests/test_assembly_big_view_ui.py`, `test_assembly_tokens_ui.py`, `test_assembly_tokens.py`, `test_deck_page_ui.py`

**E4-S29** · Matt · could · M · built

As Matt, packing for a Commander night, I want the counters and dice my chosen decks use shown in Build decks, and one take-along list for built decks, so that I leave home with everything the pod needs.

- Given decks chosen in Build decks, when the Tokens (optional) step shows, then it lists the counter kinds and dice those decks use, merged, each naming its decks and marked covered, covered by an any-kind item, or not covered. Kinds only, never a count, labelled an estimate.
- Given the counters can't be worked out, then the plan, its ticks and Mark as built carry on without them, as for tokens.
- Given a viewer who may not see home's inventory, then no counter or dice line shows, and kit names show only to their owners.
- Given every chosen home deck is already built, then one tickable, printable list gives each deck's box and sleeves, its Token cards line and the merged counter and dice kinds, with the viewer's own and shared playmats as a reminder line.

Built 2026-11-10: Build decks preserves counter estimates and merges each kind with its selected deck sources. Coverage is checked once across all selected decks; generic items are allocated deterministically across distinct kinds rather than independently per deck. Each deck's optional Tokens step shows its read-only counter/dice reminders and the whole-plan coverage wording. Failed reads/estimates show unknown coverage, and migration-not-ready stays explicit. No reminder creates a tick, reservation or required build task; existing token tick identities and Mark as built stay unchanged. Home-inventory guards and kit privacy stay as before.

Evidence: `lib/api/assembly_counters.py`, `assembly.py`, `assembly_ticks.py`, `web/assembly-tokens.js`, `assembly.js`; focused summary/key/UI/privacy fixtures and inventory contracts pass. The opt-in synthetic headless `assembly-counters` suite covers ready, failed and unmigrated states in both themes at phone/tablet/desktop widths. Its expanded 30/30 reminder/take-along cases passed on stable source `3356869`, with complete cleanup (HISTORY's overnight handoff). Actual household device acceptance remains separate.

Also built 2026-11-10: a whole-plan take-along checklist appears for ordinary home decks whose selected lists match the saved physical builds. Each deck's visible sleeves/box and packed Token cards record, merged counter/dice kinds and only the viewer's own/shared playmats are projected from the existing permitted readers. Hidden kit stays unavailable; unknown or partial counter estimates never claim coverage. The checklist uses existing optional shared packing ticks, with task contexts bound to physical receipts; it changes no card task, build eligibility, deck or inventory. Print take-along list uses the same permitted data/current checks and existing print-sheet styling, guarded against stale page/profile/plan/control state.

Evidence: `assembly_takealong.py`, `assembly-takealong.js`, their backend/UI fixtures and the narrow packing-golden adapter. Focused checks cover own/shared-only playmats, hidden-row response invariance, physical-list mismatch, unchanged reads, stale print actions, optional tick failures and required-progress independence. The expanded `assembly-counters` synthetic suite covers 30 reminder/take-along cases with a stubbed system print call; native printing and household device acceptance are not claimed. E7-S24 supplies the existing needs/cover model, E4-S28 the optional Tokens step and E1-S28 pairs. From the product review of 2026-11-10, compared with Magic Life Counter; implemented under Matt's overnight four-item goal.

**E4-S30** · Matt · could · S · built

As Matt, heading to a Commander night, I want to download a deck's play sheet as one file, so that I can keep it on my phone without going through the print dialog.

- Given a deck page, when Download play sheet is chosen from More, then one HTML file named for the deck is saved, holding what Print play sheet builds: the list, stand-ins, a Commander deck's At the table part, the guide-needs-review warning and every guide section.
- Given the saved file, then it has no pictures or scripts, opens with Deck Lab off, and says when it was saved and that it may be out of date.
- Given the printed sheet, then the file holds nothing more: no owned, missing or on-the-way counts and no kit.

Gap: only the plain decklist downloads (`downloadDeck` in `web/deck-tools.js`); the play sheet goes only to the print dialog. E9-S27 built the sheet's At the table part; E11-S02 and E11-S59 cover Deck Lab being off or asleep. From the product review of 2026-11-10, compared with ManaBox's offline use. Needs Matt's decision: he declined cached offline lists (E11-S27), and a phone's print dialog can probably save the sheet as a PDF, so this is a small convenience, not an offline feature. Opening a saved file on iOS Safari is unverified.

First slice: split `printDeck` in `web/deck-tools.js` into a `playSheet(data)` builder and a print wrapper, add `downloadPlaySheet(data)` on `downloadDeck`'s Blob pattern, wire it beside Print play sheet in `web/deck.js`, tested like `tests/test_commander_print_ui.py`.

Built (2026-11-11): Download play sheet saves a deck-named HTML file from the exact shared print builder, including list, stand-ins, Commander facts and all guide sections/review warnings, plus a UTC saved date and stale-copy note. Its whitelist serialization retains text structure and symbol words without pictures, scripts, active attributes, links, kit or inventory extras. No further request or record/cache is made. The More callback belongs to the original page/profile.43 focused print/stand-in/web checks pass, including malicious text, no extra data, no writes and unchanged printed facts. Opening a local saved file on iOS remains an unverified platform behavior, not a claimed device receipt.

**E4-S31** · Matt · could · M · built

As Matt, who records a game from the life counter now and then, I want to delete a game saved by mistake and the result form to keep what the counter knew, so that the Game log holds only real games.

- Given a saved 1v1 or pod game of my space, when I choose Delete this game, give a reason and confirm, then it leaves the Game log as one audited change. A game changed since I opened it is refused.
- Given a game another space recorded, then no delete is offered and the request is refused; one I can't see answers as a missing game.
- Given the deletion on Activity, then its row quotes neither notes nor reason outside the recording space.
- Given a counter game ends, when the result form opens, then game length, each seat's reason and order out, and final life totals are filled in as optional fields.

Built 2026-11-11 under the all-OPEN feature approval: legacy and pod records have one audited, revision-checked delete with a reason/confirmation sheet and positive delete capability. Only the recording space may delete; hidden records answer404 first, and activity reasons/notes stay private even when deck lists are Public. Optional reviewed counter facts carry duration, final life and elimination reason/order into result forms, with explicit clearing and normal-edit preservation. New packets retain elimination order; old packet bytes and snapshot hashes remain compatible, with unknown old tie ordering left unknown. No migration or automatic game record is made.

Evidence:188 comprehensive state/API/HTTP/bridge/web checks pass (one separate DB skip), plus132 overlapping activity/privacy/bridge checks. Memory/transaction-shaped PG fixtures cover CAS/audit rollback; a real-PG case is separately guarded for CI. The eight-case native-control smoke passed with clean source/cleanup and no record POST; phone result/delete layouts were inspected and new fieldsets aligned with shared styles. Hand-entered extras such as who went first/best-of-three links remain excluded. From the product review of 2026-11-10, compared with Playgroup.gg and MTG Compendium.

**E4-S32** · Matt · could · M · built

As Matt, keeping score for a Commander pod on my phone, I want the pod counter to keep the screen on and both counters to say when they can't, so that the phone doesn't dim mid-game without my knowing why.

- Given a pod counter where the browser supports a screen wake lock, then the screen is held on while it's open, asked for again when the page comes back into view, and released on close.
- Given either counter where the wake lock isn't available (the plain home address), then one line says "Screen may sleep on this address; your count is saved".
- Given several mis-taps, when Undo is repeated, then each goes back through a short bounded history, and Undo never brings back an ended or recorded game.
- Given chosen decks whose cards use poison, energy or experience counters, or make the Monarch or Initiative reminder cards, then those markers start on and can be switched off.

Built 2026-11-11: both modern counters use a shared guarded wake-lock helper, re-request on visible return and release stale/acquired locks on close. Unsupported/rejected locks have honest saved/unsaved fallback wording. All counters keep up to 20 frame-local Undo steps; ended/recorded games cannot be resurrected. Validated optional marker state supports poison, energy, experience, Monarch and Initiative, defaulted from the chosen visible lists' rules only. Marker controls use the existing filter-chip states. Older local packets remain readable and old v1 bytes survive resume; no historical snapshot or play record is rewritten by these presentation hints.

Evidence: `play_markers.py`, `life-counter-tools.js`, life/pod models and controls, and scoped marker/Undo/wake/privacy fixtures. 222 targeted tests pass (one DB qualification skip); smoke rendering passed 8/8 cases with simulated Wake Lock and complete cleanup. The full `life-counters` matrix has 24 synthetic cases, including supported/unavailable wake, both themes and phone/tablet/desktop controls. Real device wake/Safari acceptance remains separate. From the product review of 2026-11-10, compared with Lifetap, Playgroup.gg and Magic Life Counter.

**E4-S33** · Matt · wont · L · not_wanted

As Matt, learning a new deck before taking it to the table, I want to play a kept practice hand out by hand, so that I can see how its first turns go without a Forge game.

- Given a hand kept on the Practice tab, when Play it out is chosen, then I can play a card from hand to a battlefield, tap and untap it, and move it to a graveyard, with no rules enforced, and Undo takes back one step at a time.
- Given Next turn, then everything untaps, a card is drawn and the turn count rises, and a status line gives the turn, lands in play and library size.
- Given a Commander deck, then its commander sits in a command zone with a count of times cast.
- Given the board is closed, then nothing was saved: no deck, inventory, game record or note changes.

Gap: Deal a hand (E4-S08) stops after the draw: `web/hands.js` has only hand and library. E4-S09 (keep-or-mulligan feedback) and the automated goldfish are separate. Token tiles and counters are a later slice; a saved note and a life counter are left out. From the product review of 2026-11-10, compared with Moxfield's and Archidekt's playtesters and ManaStack. Needs Matt's decision: whether a solo board with no rules engine is practice for the physical deck, or the digital play Deck Lab doesn't do.

Decided (Matt, 2026-11-13): not wanted. Magic here is played with physical cards; Deal a hand and keep-or-mulligan cover the opening and Forge covers how a deck plays, so a manual board with no rules engine would be digital play for little gain (free playtesters such as Moxfield's already exist).

**E4-S34** · Matt · could · M · built

As Matt, who plays mostly Commander pods, I want each deck's recorded pod games rolled up into one line, so that I can see how it has done at the table without counting records myself.

- Given a deck with at least the minimum number of recorded pod games I may see, when its Game log opens, then one line above the pod records gives pods won of pods played, the fair share for those seat counts and a Wilson range, draws counted apart.
- Given fewer games than the minimum, then the line says only that there aren't enough pod games yet.
- Given the pods that deck lost, then the outside commander labels that most often won are named, only to the space that recorded them.
- Given records the viewer can't see, then they add nothing to any count; a renamed deck's games still count.

Built 2026-11-11 under the all-OPEN approval: a deck-filtered Game log rolls up only pod records already admitted to that viewer. It needs 10 decided pods; draws are separate and outside the win denominator. Fair share is the mean of1/table-size, with the existing95% Wilson range. Duplicate targets, unresolved/non-results are excluded, renamed decks use pinned aliases, and below the minimum only the insufficient-games line shows. Top-three external commander winners in losses are named only for the recording space, never public outsiders. No additional inventory/card/record read or write is made.

Evidence:176 broad play/pod/bridge/web fixtures pass (one DB class skip), plus67 overlapping focused checks. Tests cover varying3/4-seat baselines, draws/minimum/Wilson, repeated/ambiguous targets, aliases/no-extra-read, hidden records/private labels, optional-failure preservation and no-write audit invariance. The ordinary read-only paragraph uses existing wrapping styles; native record or device acceptance is not inferred. Seat splits/winning turn/ratings remain excluded. From the product review of 2026-11-10.

---

<a id="e4-s35"></a>

**E4-S35** · Matt · could · S · partial

As a player whose Commander table is staying together, I want to start another game with the same seats, so that we can play again without setting up each player and deck from scratch.

- Given I have saved a pod game in my space, when I choose Play another with these seats, then the new setup starts with the same seat order, players and deck choices, including external commanders. I can change any seat before starting.
- Given a saved deck has since changed or is unavailable, then the setup asks me to confirm the current list or choose a replacement. Starting the new game resets the counters and timer. Saving its result creates a separate record.

**Gap.** The Game log and pod counter already save reviewed pod games (E4-S18, E4-S26, E9-S16). A successful save returns to the Game log, and Start a pod opens a fresh setup.

**First slice.** Open the existing counter setup with the roster from the just-saved pod. Exercise an external seat, a changed deck, fresh counters and the recording-space boundary in fixtures, then try two consecutive games on a phone.

**Now (2026-11-21).** Play another with these seats in the Game log opens a fresh counter setup with the saved players, decks and external commanders in order. Changed lists need an explicit choice. Recording the result creates a separate game.

Awaiting: phone

## E5: Decide what to buy

How Matt, with User1's wishes and Claude's research, goes from "this deck is short" to a decided purchase. On the page: each deck's sortable Prices table of converted Scryfall estimates, and Shopping's Decks still missing cards, Missing cards across decks, To buy, By shop and Long-term plan, with queue add, edit, move and remove for admins and reprint notices from cached Scryfall data. Live Australian shop checks, dated buylists and `watchlist apply` stay with Claude on the PC; recording an order, which reduces the queue rows it fulfils (Shopping's New order or `order add --fulfils`), belongs to E6. By design there are no spending totals and no collection value.

Open: E5-S15.

**E5-S01** · Matt · must · M · built

As a deck builder, I want to see what a deck is short of and roughly what those cards would cost in AUD, so that I can tell whether finishing it is worth spending on before any research.

- Given a home deck with missing cards, when I open its Cards tab, then the Prices section's price table lists each short card with need, can use, missing and an estimated A$ for one copy, plus a total.
- Given the estimates, when I read the table, then it says they are the cheapest non-foil printing's Scryfall US price with its price date, converted at the stated ECB rate and date, and suggests checking a shop before buying.
- Given nothing is missing, when I open the tab, then it says "Nothing to buy".
- Given I may not see that deck's space's inventory, when I open the deck, then no counts or prices are shown.

Evidence:
- `decklab/web/deck-prices.js`: ownedSection, ownedTable, ownedRow
- `decklab/lib/api/deck_page.py`: deck_view
- `decklab/lib/pool.py`: compare, owned_vs_needed
- `decklab/tests/test_deck_prices_ui.py`: test_hidden_failed_and_unpriced_inventory_remain_distinct_and_sort_fetches_nothing

**E5-S03** · Matt · must · S · built

As a buyer, I want one view of which home decks are still missing cards, so that I can choose which deck to shop for next.

- Given home decks whose Planned list misses cards, when I open #/shopping, then "Decks still missing cards" lists them, built and being built before ideas, fewest missing first.
- Given a deck has cards on the way or long-term rows, when it is listed, then chips show those counts.
- Given I tap a deck, then its Cards tab opens filtered to Missing.

Evidence:
- `decklab/lib/api/shopping_missing.py`: gather
- `decklab/lib/api/shopping.py`: _overview
- `decklab/web/shopping.js`: shopDecksMissing, shopDeckMissing
- `decklab/tests/test_shopping_ui.py`: test_decks_still_missing_cards_and_the_long_term_plan

**E5-S04** · Matt · should · M · built

As a buyer, I want the missing cards of all home decks in one list without duplicates, each naming the decks that want it and whether it's already queued, so that I can spot cards that serve several decks (and later Commander) and buy them first.

- Given two home decks both miss a card, when I open Missing cards across decks on #/shopping, then the card appears once, naming both decks with each one's shortfall and the total.
- Given a card already has a queue row, then the list shows that row's purpose, copies, state and dated reference price instead of suggesting it again.
- Given a token or reminder card shares a playable card's name, then it is never counted as that card's purchase.
- Given the card data isn't ready or a deck can't be read, then the list says so (naming the deck) rather than showing an empty or falsely complete list.

Now: Built 2026-10-15 ([HISTORY.md, Combined buying views and sortable missing-card prices](../HISTORY.md#combined-buying-views-and-sortable-missing-card-prices-2026-10-15)). The totals add each deck's separate shortfall, so shared collection copies may count for more than one deck.

Evidence:
- `decklab/lib/api/shopping_missing.py`: gather, is_token, unavailable
- `decklab/web/shopping-buying.js`: shopMissingCards, shopMissingCard, shopMissingQueue
- `decklab/tests/test_shopping_missing.py`: test_canonical_aliases_share_one_row_and_every_matching_queue_purpose_and_state_is_preserved, test_missing_card_data_is_explicitly_unavailable_while_orders_and_queue_still_show
- `decklab/tests/test_shopping_buying_ui.py`: test_same_name_token_never_annotates_a_playable_shortfall_even_after_redraw

**E5-S05** · Matt · must · M · built

As a buyer, I want a purchase queue that records each card I've decided to buy: how many, for which deck, any printing or an exact one, and its state, so that decisions survive between sessions and shops and don't get lost in buylist prose.

- Given a decision to buy, when Claude runs `watchlist set --add` with a name, state, quantity, purpose and source, then one row is added as one audited change.
- Given a row whose printing is exact, when it is saved, then set, collector number and finish are required, or the row is refused.
- Given the queue, when I open #/shopping, then To buy shows each row that isn't long-term with its picture, copies, deck, printing and a chip for any state other than ready.

Evidence:
- `decklab/db/inv_orders.py`: watchlist_list, watchlist_set, watchlist_remove, watchlist_apply
- `decklab/lib/inventory/orders.py`: queue_row, set_queue, remove_queue
- `decklab/lib/purchases.py`: read_queue
- `decklab/web/shopping.js`: shopQueueRow, shopPrinting
- `decklab/tests/test_inventory_orders.py`: test_watchlist_commands

**E5-S06** · Matt · should · L · built

As a buyer, I want to change the purchase queue myself on the page, including from my phone or iPad, so that I don't need Claude at the PC for a small decision made away from the desk.

- Given I'm an admin on #/shopping, when I change a row's state, then it is saved as one audited change by me, and refused if the queue changed meanwhile.
- Given a queued card, when I edit its copies or notes, then the new values are saved without changing its printing, purpose or research details.
- Given a queued card in To buy or Long-term plan, when I use Move, then I can choose any other purchase category; the card moves once saved, keeping its quantity, printing, purpose and research details.
- Given I remove a row, then I'm asked for a reason, which goes into the audit trail.
- Given I add a card on #/shopping, when I give its name, state, copies and deck (any non-foil printing by default, or an exact one), then one row is added as one audited change by me.
- Given I'm User1, then the queue is read-only for me; a profile outside home can't open Shopping at all.

Decided (Matt, 2026-10-13): Matt changes the queue on the pages himself, not only through Claude at the PC, so this is a should rather than a could.

Now: Built 2026-10-15 ([HISTORY.md, Edit the purchase queue on Shopping](../HISTORY.md#edit-the-purchase-queue-on-shopping-2026-10-15); Move: [Move purchase-queue cards between categories](../HISTORY.md#move-purchase-queue-cards-between-categories-2026-10-15)). Checks on the real phone and iPad are E2-S22's.

Evidence:
- `decklab/lib/api/shopping_queue.py`: save_queue_state
- `decklab/web/shopping.js`: shopQueueSheet, shopRemoveQueueSheet, shopSaveQueue, shopQueueMove, shopMoveQueue
- `decklab/tests/test_shopping_queue.py`: test_new_actions_are_admin_only_and_refuse_impersonation, test_crud_records_the_actor_and_removal_reason_without_position_churn, test_stale_and_partial_revisions_are_refused_before_resolving_the_row
- `decklab/tests/test_shopping_queue_manage_ui.py`: test_remove_requires_a_reason_and_reindexes_the_remaining_rows

**E5-S07** · Matt · must · S · built

As a buyer, I want each queued card to carry the lowest Australian price seen, the shop, whether it was in stock and the date checked, so that I judge deals against Australian in-stock prices, not converted US ones.

- Given Claude has checked shops, when it runs `watchlist apply --csv` with the updated copy, then the queue matches the file in one change.
- Given a row has a reference price, then a shop and a checked date are required, or the row is refused.
- Given a queued row with a reference price, when I view it on Shopping, then it shows "Reference price A$X at <shop>, checked <date>", with "Out of stock when checked" when it was out of stock, even without a card picture.

Now: Built 2026-10-15 ([HISTORY.md, Combined buying views and sortable missing-card prices](../HISTORY.md#combined-buying-views-and-sortable-missing-card-prices-2026-10-15)). The price and stock describe the recorded check, not today's availability.

Evidence:
- `decklab/lib/inventory/orders.py`: queue_row, replace_queue
- `decklab/web/shopping-buying.js`: shopReference
- `decklab/web/shopping.js`: shopQueueRow, shopPrice
- `decklab/tests/test_shopping_buying_ui.py`: test_reference_price_and_check_date_are_visible_without_card_data_or_image
- `decklab/tests/test_purchases.py`: test_queue_has_explicit_state_and_dated_reference_price

**E5-S08** · Matt · could · XL · built

As a buyer, I want current Australian shop prices and stock for the cards I'm considering, without asking Claude to check by hand, so that I know what a deck will really cost here today.

- Given a missing or queued card, when I view it, then I see prices from named Australian shops with stock and the time they were fetched.
- Given a shop can't be reached, then its price is marked unknown rather than replaced by a converted US price.
- Given no Australian price is known, then any converted figure is labelled an estimate with its rate date.

Now (2026-10-28): the first slice is built ([HISTORY.md](../HISTORY.md#mtgmate-daily-prices-for-the-purchase-queue-2026-10-28-e5-s08-e5-s19)): a daily MTGMate snapshot of the purchase queue's card names, shown on Shopping under each queued row's recorded reference price with its fetch time; a shop that couldn't be read shows "price unknown" (criterion 2). Criterion 3 was already met by the deck price table's labelled estimates.

Now (2026-10-29): `lib/shops.py` is a package of per-shop adapters ([HISTORY.md](../HISTORY.md#shop-adapters-2026-10-29-e5-s08-slice)): `lib/shops/base.py` is the common interface (who a shop is, its name page's address and how to read it, never a fetch), `lib/shops/mtgmate.py` MTGMate's adapter, and the package keeps the session, snapshot file, matching and command unchanged. MTGMate's parsing is tested on saved synthetic pages. Remaining: research a second Australian shop (its robots.txt and page format, which needs a live check) and add its adapter; the snapshot still reads one shop.

Now (2026-10-31): a second shop's adapter is built ([HISTORY.md](../HISTORY.md#a-second-shops-adapter-games-portal-2026-10-31-e5-s08-slice)): of the Australian shops checked, Games Portal's robots.txt allows its search and its search page is readable from plain HTML, so `lib/shops/gamesportal.py` reads it (set, number, finish, condition, AUD price as listed and whether it's available), tested on saved synthetic pages. It's asked only by hand (`python -m decklab.lib.shops lookup NAME --shop gamesportal`); no scheduled task contacts it, and the snapshot still reads MTGMate. Remaining: Matt decides whether the nightly snapshot reads both shops, then Shopping and deck Prices show more than one shop.

Evidence:
- `decklab/lib/shops/base.py`: Adapter (the per-shop interface: key, name, site, robots_url, name_url, parse_name_page), robots_rules/allowed (robots.txt read first, every `*` group merged, its Crawl-delay kept), fetch_page; `decklab/lib/shops/mtgmate.py`: parse_name_page (MTGMate's name page's card table); `decklab/lib/shops/gamesportal.py`: name_url (the shop's `/search?q=..&type=product`), parse_name_page (the products' `data-product-variants` JSON: the SKU's set, number, language and finish, the public title's condition and finish checked against it, `unknown` when neither says, SKU-less variants left out, AUD cents, `available` as stock 1/0), ADAPTER registered in ADAPTERS; `decklab/lib/shops/__init__.py`: ADAPTERS, Session (one adapter's requests, one a name, spaced), take/refresh (the snapshot in `decklab/data/shops/mtgmate.json`, at most once in 20 hours), pick/match (a row's printing and finish, cheapest nonfoil in stock for an any-printing row), nightly; `python -m decklab.lib.shops snapshot|show|lookup` (`lookup NAME --shop gamesportal`, by hand only)
- `decklab/db/nightly.py`: `_shop_prices`, the nightly task's last step (never a failed night; at most 45 minutes of requests a night, the names least recently read first, the rest keeping their last result)
- `decklab/lib/api/shop_prices.py`: enrich/for_row (GET /api/shopping's `shop_snapshot` and each queued row's; the queue write's answer again), home records viewers only through `shopping.py`'s guard
- `decklab/lib/buying_needs.py`: shared saved-target counting, explicit no-target/unavailable/counted phases and partial proof status; Shopping retains queue annotation, pictures, ordering and early returns in its adapter. Root's 113 protected foundation tests pass without skips (2026-10-28); nightly input behavior is unchanged in this structural slice.
- `decklab/web/shopping-snapshot.js`: shopSnapshotLine (the shop's price, stock, printing link and fetch time, or unknown/not listed)
- `decklab/lib/cards.py`: cheapest_usd (Scryfall USD only); `decklab/web/deck-prices.js`: ownedSection (the converted-estimate note)
- `decklab/tests/test_shops.py`, `decklab/tests/test_shop_adapters.py` (the interface, MTGMate over `decklab/tests/fixtures/shops/mtgmate/` and Games Portal over `decklab/tests/fixtures/shops/gamesportal/`), `decklab/tests/test_shopping_snapshot_ui.py`, `decklab/tests/test_db_ops.py` (NightlyTests)

Further slice (2026-10-28): Shopping's combined missing rows now show saved MTGMate nonfoil evidence from the same capture as the queue. Generic needs choose the cheapest stocked nonfoil independently of exact queue requests, with no foil fallback or Back/New-in-stock chips. Unit price, selected-printing stock and original per-entry fetch time stay separate from shortfall/queue counts; carried records retain their date. Canonical/front-name aliases use captured prepared card-index maps without loading a file; ambiguous aliases, malformed facts and bounds produce fixed unknowns. No nonfoil listing and no saved check remain distinct. The display starts no request, write or refresh and creates no basket total. Existing queue matching and nested copied queue facts are unchanged.

Qualification: root's protected ten-target integration passed 147 tests without skips, including 22 new backend/API and 14 new Node UI cases. Disposable HTTP/queue fixtures, one-capture/absent-cache checks, privacy-before-reader sentinels, malformed Unicode/URL/date facts and unchanged queue quantities are covered. Independent review, Node syntax, Ruff, source lengths and whitespace pass. No real shop cache, retailer request, inventory or running server was accessed for qualification; browser/device acceptance remains unrun.

Further slice (2026-10-28): missing rows in home deck Prices show the same strict cached nonfoil unit-price facts, separately from their named printing/finish and converted estimates. Original-selector visibility, home inventory and home-record checks run before the single capture; Public collections/decks and member spaces never grant home cache coverage. Whole per-card bodies retain their facts through sorting, with original-profile-object and table/frame/control guards. Root's 169 protected integration tests pass without skips, including 33 new API/UI cases ([HISTORY.md](../HISTORY.md#saved-shop-checks-in-deck-prices-2026-10-28-e5-s08-slice)). No shop request, observation write, price multiplication or total change was added.

Further slice (2026-10-28): nightly lookup includes proven saved-home missing names from the shared counting kernel, within its existing 45-minute global budget. One fresh persisted inventory revision supplies queue and home-only counting; member decks are excluded before parsing while home's built/intact reservations remain. Queue spellings and carried dates are preserved; canonical identity deduplicates only additional missing names. Pool uncertainty, invalid home holders/aliases, stale/preview data and limits keep the exact queue fallback, with fixed notices; proven partial targets remain explicit. Early and locked age checks use the latest saved cache. Root's 181 protected integration tests pass without skips, including 46 new helper/refresh cases ([HISTORY.md](../HISTORY.md#nightly-shop-checks-for-saved-home-shortfalls-2026-10-28-e5-s08-slice)). No live job or retailer was invoked for qualification.

Decided (Matt, 2026-10-31): the nightly snapshot reads Games Portal as well as MTGMate, at the same polite pace within each shop's robots.txt, and Shopping and deck Prices show both shops.

Now (2026-10-31, built): both shops are read ([HISTORY.md](../HISTORY.md#two-shops-in-the-nightly-snapshot-2026-10-31-e5-s08)). Criterion 1's "named Australian shops" is MTGMate and Games Portal: each queued row, combined missing card and home deck Prices missing card shows one line a shop with its price, stock (Games Portal's pages say only available or not, so its line never gives a count) and its own fetch time. Each shop is its own run, cache file (`decklab/data/shops/<key>.json`) and lock, so one shop that can't be read is "price unknown" on its own line beside the other's price (criterion 2). The shops are read side by side, one thread a shop on its own host at its own robots.txt pace, each within the existing 45-minute budget, so the night's shop step stays at about 45 minutes rather than doubling. The answers keep MTGMate's `shop_snapshot` and add `shop_snapshots`, every shop's in order. Tested on fixture shops only; no real snapshot of either shop was run for this.

Evidence (2026-10-31): `decklab/lib/shops/__init__.py`: SNAPSHOT_ADAPTERS, snapshot_path/load/_lock per adapter, refresh(adapter=), refresh_shops (side by side, failures per shop), nightly, `snapshot [--shop KEY]`, `show`; `decklab/lib/api/shop_prices.py`: capture (every shop's file), by_shop, for_row_shops, enrich (`shop_snapshots`); `decklab/lib/api/shop_missing_prices.py`: Projection per adapter, each shop's own link pages, enrich_shops; `decklab/web/shopping-snapshot.js`: SHOP_SNAPSHOT_SHOPS, shopSnapshotList, shopSnapshotMarker (every shop's gist), shopMissingSnapshotLine (a line a shop); `decklab/tests/test_shops_two_shops.py`, `decklab/tests/test_shops_two_shops_ui.py`.

Gap (not a criterion): other Australian shops have no source. Cached-name provenance is not a new Scryfall per-printing identity check. Budgeted coverage can take several nights at each shop, with original carried dates kept explicit. The first real nightly run of Games Portal hasn't been watched yet.

Implementation boundary for the nightly slice: reuse the shared saved-target counting kernel, with the queue and optional needs captured from one fresh persisted inventory revision. Count under a home-only read view so member decks, Public ones included, are not parsed or sent; retain home's products and other physical reservations. Resolve raw and canonical deck identities before counting, and freeze the names before any shop request. Preserve existing queue spellings so their saved matches and carried dates still work; canonical identity prevents adding duplicate missing names. Missing-data failure leaves queue snapshots working; incomplete pools prove no missing names, while individually proven decks may supply a clearly partial scan. Keep the existing 45-minute global request budget, oldest-first ordering, crawl delay, locking, age gate and original carried timestamps. A 5,000-name union limit falls back to the complete queue rather than silently truncating. Manual snapshot/dry-run stay queue-only. No wishlist, editor draft, live job activation or real retailer request is needed for development.

Review note: XL and dependent on retailers with no public API; split per shop (MTGMate first) and into fetching vs showing, and a daily snapshot may do.

**E5-S09** · Matt · should · M · built

As a buyer, I want to see, for one shop, every queue row last seen there, long-term rows included, with stock and the checked date, so that I can top up an order from that shop and share postage.

- Given queue rows with a recorded shop, when I pick that shop in By shop on #/shopping, then every row last seen there is listed, with long-term rows marked as such.
- Given a row was out of stock at its last check, then it is shown apart from in-stock rows and rows whose stock is unknown.
- Given a row has no recorded shop, then it is listed under "Not checked at any shop".

Now: Built 2026-10-15 ([HISTORY.md, Combined buying views and sortable missing-card prices](../HISTORY.md#combined-buying-views-and-sortable-missing-card-prices-2026-10-15)). Its value depends on the recorded shop checks being kept current.

Evidence:
- `decklab/web/shopping-buying.js`: shopByShop
- `decklab/web/shopping.js`: drawShopping
- `decklab/tests/test_shopping_buying_ui.py`: test_shop_groups_include_long_term_and_keep_stock_yes_no_unknown_separate, test_shop_selection_filters_recorded_research_without_writing

**E5-S10** · Matt · must · S · built

As a buyer, I want to keep a long-term plan of cards for decks I'll build later, separate from what I'm buying now, so that any shop order can be topped up from it without buying early for no reason.

- Given a card for a planned deck, when it is added with state long_term, then it stays out of To buy.
- Given long-term rows, when I open #/shopping, then "Long-term plan" groups them by deck, 12 at first then Show all, explained as add-ons to an order to share its postage.
- Given a deck becomes the next to build, when its rows are changed to ready, then they move to To buy.

Evidence:
- `decklab/web/shopping.js`: shopLongTerm, SHOP_LONG_TERM_SHOWN, drawShopping
- `decklab/tests/test_shopping_ui.py`: test_decks_still_missing_cards_and_the_long_term_plan

**E5-S11** · Matt · should · M · built

As a buyer, I want to know before buying whether a card is about to be reprinted, so that I can check whether waiting changes the buying decision.

- Given a missing or queued playable card with an earlier released paper printing and an upcoming paper printing in the cached Scryfall data, when I view its buying row, then it names the upcoming set and ISO release date, with the snapshot date and coverage limits beside it.
- Given a card is waiting for a reprint, when it is queued, then its state is waiting_for_reprint and To buy shows "Waiting for reprint"; the state changes only by an explicit queue edit.
- Given a waiting row has a usable past price-check date and a later paper reprint's release date has passed, then the row offers "Check prices again" for a manual review.
- Given the check date is missing, invalid or in the future, or the reprint data is unavailable, then a waiting row explains the uncertainty and offers a manual check without claiming an old printing is newly released.
- Given I open the manual review, then it keeps my exact-printing and finish preference and dated reference price, shows dated printing sources and Scryfall's USD price, and lets me copy the exact card name; opening or closing it changes nothing saved.

Now: Built 2026-10-16 ([HISTORY.md, Dated reprint details and manual price-review offers](../HISTORY.md#dated-reprint-details-and-manual-price-review-offers-2026-10-16)). It sees only paper printings already in the local Scryfall snapshot, not every announced set, and a passed release date proves neither stock nor a lower price.

Evidence:
- `decklab/lib/reprints.py`: for_card
- `decklab/lib/api/reprints.py`: evidence, enrich
- `decklab/web/shopping-reprints.js`: reprintInfo, openReprintPriceCheck
- `decklab/tests/test_reprints.py`: test_waiting_row_with_unknown_or_future_check_gets_manual_review_not_old_release_claim
- `decklab/tests/test_shopping_reprints_ui.py`: test_due_offer_opens_manual_sources_and_preserves_category_prices_and_exact_specification

**E5-S12** · Claude Code · must · S · built

As the command-line operator, I want to save each round of buying research as a dated record that queue rows can point to, so that later sessions and Matt can see why a card was queued and what prices and stock were seen that day.

- Given research, when I write it, then it goes to `magic/buylists/<date>-<topic>.md`, starting with the historical-research banner, and is committed.
- Given a queue row or order record, when it is saved, then its source must name an existing buylist, or a deck that exists, was renamed or was retired with its history; any other path is refused.
- Given new prices later, then a new dated buylist is written instead of editing the old one.

Evidence:
- `decklab/lib/purchases.py`: source_exists
- `decklab/lib/inventory/orders.py`: queue_row
- `decklab/tests/test_purchases.py`: test_a_source_naming_a_deck_is_looked_for_among_the_snapshots_decks
- `AGENTS.md`: "Researching what to buy"

Review note: Criteria 1 and 3 are Claude's process rules, checked against `magic/buylists/` and AGENTS.md rather than Deck Lab's code.

**E5-S14** · User1 · must · S · built

As a themed-deck player, I want a private list of cards I'd like, with the printing I like for its art, so that I remember them and can show Matt which ones I mean.

- Given I'm signed in as User1, when I add a card on #/wishlist, then it's saved at once, and its sheet lets me set notes, printing and source.
- Given Matt or anyone else asks for my wishlist, then they get 403, admin included.
- Given I remove a card, then Undo puts it back in its old place with its notes, printing and source.
- Given a card is owned or on the way in my own space's pool (home's, for User1), then the tile shows those counts.

Decided (Matt, 2026-10-13): User1 uses Deck Lab on her phone, so the wishlist on a phone is one of her main surfaces.

Evidence:
- `decklab/lib/api/wishlists.py`: get_wishlist, change_wishlist, _view
- `decklab/lib/api/guard.py`: require_sees_wishlist
- `decklab/web/wishlist.js`: drawWishlist, openWishlistSheet, wishlistAvailability
- `decklab/tests/test_wishlist_server.py`: test_only_the_owner_reads_it
- `decklab/tests/test_wishlist_ui.py`: test_remove_has_an_undo_that_puts_the_card_back_as_it_was

**E5-S15** · User1 · should · M · missing

As a themed-deck player, I want to ask for a card on my wishlist to be bought, without managing the purchase queue, so that cards for my decks get bought without me having to remember to tell Matt.

- Given a card on my wishlist, when I ask for it to be bought, then it takes 3 taps or fewer and the request names the card, my chosen printing and the deck it's for.
- Given a request, when Matt opens #/shopping, then he sees it and can turn it into a queue row or decline it, and I see which he did.
- Given my wishlist notes, then they are not copied into the request or the audit message unless I write them into the request.

Decided (Matt, 2026-10-13): User1 should be able to ask from the page, with Matt approving, though she'd probably also just say it in person; wanted but not urgent.

Evidence:
- `decklab/web/wishlist.js`: no request action
- `decklab/lib/api/shopping.py`, `shopping_queue.py`, `wishlists.py`: no request route

Gap: No request object, API or page links a wishlist card to the queue. Accepting a request could use the built queue write (E5-S06, `shopping_queue.py`).

Review note: The second criterion bundles accept, decline and the answer back to User1, and could split.

**E5-S16** · User1 · should · S · built

As a themed-deck player, I want to see what is queued and on the way for my decks, so that I know which cards are coming without asking.

- Given I'm User1, when I open #/shopping, then I see On the way, To buy, Decks still missing cards and the Long-term plan read-only, with delivery details but no edit, Receive or Done controls.
- Given a queued card's purpose or source names a home deck, then the row links to that deck's title.
- Given any profile outside home (a member such as User2 or User5), then Shopping isn't in their navigation and /api/shopping answers 403.

Now: Built 2026-10-14 ([HISTORY.md, Milestones](../HISTORY.md#milestones), "Cards on the way and links from Shopping"); home-only since E10-S29 (2026-10-18).

Evidence:
- `decklab/lib/api/shopping.py`: shopping_overview, _link_decks
- `decklab/lib/api/guard.py`: require_sees_home_records
- `decklab/web/core.js`: seesHomeInventory
- `decklab/web/shopping.js`: shopQueueRow, shopLongTerm
- `decklab/tests/test_shopping_ui.py`: test_a_member_sees_delivery_details_not_receive_or_done, test_queue_links_deck_titles_without_interfering_with_the_card_viewer

**E5-S17** · Matt · could · M · built

As a deck builder, I want a tested swap that needs a card I don't own to show what that card costs in Australia, and let me put it in the queue, so that I can act on a "Better" verdict right away, judging improvement per dollar.

- Given a variant test of a home deck adds a card not owned, when the verdict is shown, then the card's Australian reference price, shop and checked date appear when one is recorded, else a labelled estimate.
- Given I'm an admin, when I choose to queue it, then a queue row is added for that deck with the test as its source, as one audited change.
- Given the card is already queued, then the result says so instead.

Built read-only slice (2026-10-28): finished visible home variant results include Buying information for the additions for home-record readers only. Saved Commander/Main cards supply the tested recipe; current preserved Sideboard/Companion are included only when the current playable fingerprint matches the saved base or variant. A divergent, incomplete or unavailable recipe has unknown availability, while the saved verdict remains readable.

Full recipe demand consumes existing copies before attributing readiness, incoming coverage and missing copies to net additions. Other built decks/intact holds and the tested deck's own identity are handled through normal pool semantics; queue intent is a separate annotation. Every matching queued state/purpose retains its printing/finish context. Applicable recorded AUD references show shop/check date; otherwise a labelled cached Scryfall estimate shows printing/finish and both the numeric FX rate/date and price date. No network/FX refresh or queue write occurs.

Evidence:
- `api/variant_buying.py`, guarded `variant_page.py` enrichment: one pinned buying snapshot, conservative recipe/delta validation, bounded/explicit omissions and unavailable fallback without losing the verdict.
- `variant.js`/CSS: home-only read-only facts, partial/unknown/unpriced and zero-AUD handling, explicit omission labels and sequenced profile/route-bound refreshes.
- Root's combined protected API/UI/privacy batch passed 66 tests without skips, including 31 new backend and 11 new UI cases. Independent/root review, whole-repo Ruff, syntax, length and diff checks pass. Final guarded discovery preserved all 9,123 baseline cases under the class-move map; 9,353 current cases are unique with no import errors.

Built reviewed queue action (2026-10-28): home admins explicitly preview one missing added card, defaulting to any nonfoil or preserving the selected exact printing/finish. The server fixes quantity/deck/source and binds its short-lived actor/listener receipt to the entire saved result, inventory/deck revisions, current deck SHA and proposal. The fresh transaction rechecks all facts and delegates one existing watchlist operation. All states, purposes and printing/finish choices of an existing playable-card request block a duplicate and are shown for Shopping review. Supported deck provenance plus a saved-test note is used; price/stock observations are never invented from estimates. The UI prevents stale/detached/profile/route callbacks from saving or showing another context's response, discards attempted save receipts and directs uncertain outcomes to Shopping.

Queue evidence: `api/variant_queue.py`, the two `feature_routes.py` POST registrations, `variant.js`/CSS, 28 new backend and 12 new UI fixture cases. Root's combined protected queue/buying/API/privacy/UI integration passed 119 tests without skips. Browser/device and genuine PostgreSQL/runtime audit qualification remain separate and unverified. See [HISTORY.md](../HISTORY.md#reviewed-shopping-requests-from-saved-tests-2026-10-28-e5-s17).

**E5-S18** · Matt · must · S · built

As a buyer, I want estimates to default to the cheapest paper printing, non-foil, any set, so that I pay for playability, not collector premiums.

- Given a card with several printings, when an estimate is worked out, then it uses the cheapest non-foil paper printing, leaving out digital, oversized and memorabilia (such as gold-bordered) printings, and falls back to foil or etched only when no non-foil printing has a price.

Now: The queue's any/exact printing rules are E5-S05's, and an exact row being fulfilled only by its printing is E6-S01's.

Evidence:
- `decklab/lib/cards.py`: cheapest_usd, UNPLAYABLE_PRICE_SET_TYPES

**E5-S19** · Matt · could · L · built

As a buyer, I want to hear when a card waiting for stock is back in stock at an Australian shop, so that I don't miss it while it's available.

- Given a waiting_for_stock row, when a check finds it in stock, then the row shows the shop, price and date, and Shopping highlights it.
- Given no check has run, then nothing claims the card is in stock.

Now (2026-10-28): built with E5-S08's first slice ([HISTORY.md](../HISTORY.md#mtgmate-daily-prices-for-the-purchase-queue-2026-10-28-e5-s08-e5-s19)): a Waiting for stock row MTGMate's daily snapshot finds in stock is highlighted **Back in stock** with the shop's price, stock and fetch time; a row in stock now but not in the snapshot before is marked **Newly in stock**. Without a snapshot, or for a row it didn't check, nothing claims stock.

Evidence:
- `decklab/lib/shops/__init__.py`: match (back_in_stock, newly_in_stock against the snapshot's "previous")
- `decklab/web/shopping-snapshot.js`: shopSnapshotLine, shopSnapshotBack; `decklab/web/shopping.js`, `decklab/web/shopping-queue.js`: the `shop-queue-back` highlight in both densities
- `decklab/tests/test_shops.py`: test_a_waiting_row_found_in_stock_is_back_and_newly_in_stock; `decklab/tests/test_shopping_snapshot_ui.py`: test_a_waiting_row_back_in_stock_is_marked

Gap: the mark shows when Shopping is opened; nothing is pushed to a phone or e-mailed (phone notifications, E11-S54, aren't wanted). Both MTGMate and Games Portal are checked since 2026-10-31 (E5-S08).

**E5-S20** · Matt · wont · S · not_wanted

As a buyer, I want Deck Lab never to total what I've spent, store what I paid, or ask me about it, so that buying stays about the decks, not a budget.

- Given an order is recorded, then no price or total is stored with it.
- Given any page, then no spend total, price-paid field or "you have spent" summary appears.

Decided (Matt, 2026-09-26): no budget or spending tracking; requests for spending totals or price-paid fields are declined.

Evidence:
- `AGENTS.md`: "No budget tracking"; Orders, "Never store prices or spending totals"

**E5-S21** · Matt · wont · S · not_wanted

As a buyer, I want no tracking of what my owned cards are worth or how their prices change, so that cards are judged by how they play, not as assets.

- Given owned cards, then no page shows collection value, value history or price alerts on owned cards.
- Given prices on the pages, then they appear only as dated, labelled estimates or reference prices for cards still to buy.

Decided (Matt, 2026-09-26): Magic is collected to play, so cards are judged by how they play, not by collector value.

Evidence:
- `AGENTS.md`: "What each game is for"
- `decklab/web/deck-prices.js`: ownedSection

**E5-S22** · Matt · should · S · built

As a buyer looking at a deck's missing cards, I want to sort its price table by estimated cost, name or copies missing, so that I can see the expensive gaps first when I judge improvement per dollar.

- Given a deck's price table, when I tap the ~AUD missing heading, then rows sort by estimated missing cost, highest first, and a second tap reverses it; cards with no price stay last.
- Given the table, when the Card or Missing heading is tapped, then rows sort by name or by copies missing.
- Given a sorted table, then the total row stays last and the sorted heading shows its direction to screen readers (aria-sort).
- Given a phone width, when the table is sorted, then the same sort works in the table's compact layout.

Now: Built 2026-10-15 ([HISTORY.md, Combined buying views and sortable missing-card prices](../HISTORY.md#combined-buying-views-and-sortable-missing-card-prices-2026-10-15)). Sorting is local to the shown table and fetches or saves nothing.

Evidence:
- `decklab/web/deck-prices.js`: ownedTable, ownedMissingPrice
- `decklab/tests/test_deck_prices_ui.py`: test_cost_sorts_extended_estimates_highest_first_then_reverses_with_unknown_last, test_native_header_buttons_expose_one_aria_sort_and_keep_keyboard_focus, test_compact_phone_table_uses_the_same_cost_and_missing_controls

**E5-S23** · Matt · should · M · built

As a deck builder, I want intended missing cards, including an unfinished sideboard, to remain associated with their deck, so that building what I can play now does not lose what I still want for that deck.

- Given a main deck built while sideboard cards remain missing or left out, when I open the built deck's Overview or the packing preview, then "Still intended for this deck" lists each unassembled card with its section and intended quantity, with missing and on-the-way copies shown separately.
- Given the deck is taken apart, rebuilt or its build scope changes, then its saved Planned and Play-now lists keep the intended cards, the packing preview for the next build lists them again under "Still intended for this deck", and no intended copy is counted twice.
- Given intentions are shown, then they follow the deck's existing deck and inventory permissions, and no wishlist or queue row is created or changed.

Now: Built 2026-10-16 ([HISTORY.md, Main-only builds, partial sideboards and retained deck intent](../HISTORY.md#main-only-builds-partial-sideboards-and-retained-deck-intent-2026-10-16)). The deck's saved lists are the lasting record of intent; building with an incomplete sideboard is E4-S24's.

Evidence:
- `decklab/lib/api/assembly_intent.py`: project
- `decklab/web/assembly-sections.js`: remainingIntentPart, deckAssemblySection
- `decklab/lib/api/assembly.py`: remaining_intent (packing preview)
- `decklab/tests/test_assembly_intent.py`: test_main_only_retains_owned_waiting_and_missing_sideboard_separately, test_same_name_in_main_and_sideboard_consumes_availability_only_once, test_building_preview_keeps_chosen_list_intent_and_actual_page_has_no_build, test_only_inventory_viewers_receive_actual_build_and_retained_intent

**E5-S24** · Matt · could · S · built

As Matt, ordering singles from several shops, I want to copy one shop's list from Shopping's By shop, so that I can paste it into that shop's search or basket without retyping each card.

- Given By shop lists a shop's cards, when I choose Copy this shop's list, then the clipboard holds one line per card as `<quantity> <exact Scryfall name>`, the format shops' bulk search and deck import accept, and a toast says how many cards were copied.
- Given a row whose printing is `exact`, then its line also names the set, collector number and finish, so the requested printing is preserved.
- Given a viewer who can't see home's records, then there is no By shop and nothing to copy.

Now (2026-10-28): every named shop in By shop has one Copy list action for its current queued rows, including all states and long-term plans. Quantities and exact printing/finish requests remain in the copied text; clipboard failure opens the same selectable text. Home viewers with read access can copy without order-edit rights.

Evidence:
- `decklab/web/shopping-buying.js`: shopCopyList, shopCopyShop, shopCloseCopySheets, shopByShop.
- `decklab/web/shopping.css`: sibling Copy controls, with a stacked phone layout.
- `decklab/tests/test_shopping_copy_ui.py`: 16 cases cover scope/identity/finishes, read-only access, stale and pending actions, clipboard failures and focus after redraw. All 113 focused Shopping checks pass.

The base format is quantity plus canonical name; explicit requests retain human-readable set/number and `[finish]` suffixes, without claiming every shop parses those suffixes automatically. Browser/device and actual clipboard behavior remain unverified; all clipboard tests use mocks. See [HISTORY.md](../HISTORY.md#copy-one-shops-list-2026-10-28-e5-s24).

**E5-S25** · Matt · should · M · built

As a buyer who has decided to build a deck, I want to put its missing cards on the purchase queue (To buy or Long-term) in one reviewed action, so that planning a deck's buys doesn't mean adding rows one at a time or asking Claude at the PC.

- Given a home deck with missing Planned cards and an admin viewer, when 'Queue missing cards…' is opened, then it lists each card with copies = missing minus copies already queued for that deck, any nonfoil printing, and a state choice.
- Given Save, when the queue revision is current, then one audited watchlist change adds the rows with the deck as source.
- Given the queue changed since the review, then nothing is saved and a new review is asked for.
- Given User1, then the action is not offered.

Evidence of the gap (TODO audit, 2026-10-29): shopping_queue.py accepts only state/add/edit/remove for one row; E9-S12's long-term plan relies on Claude running watchlist set --add per row.

Built (2026-10-29): a home admin's **Queue missing cards…** under the Cards tab's Missing filter (`web/deck-queue-missing.js`) reviews (`POST /api/shopping/queue/missing`, writing nothing) each missing Planned card's copies less those already queued for the deck in any state (by source, alias or `for`), any nonfoil printing, To buy or Long-term, and names any existing identical request whose state the copies would join. Save (`save_queue_state` action `add_many`, `lib/api/shopping_queue_missing.py`, inventory operation `watchlist.add_many` in `lib/inventory/queue_many.py`) works the cards out again inside the change and saves one audited watchlist change with the deck as source; a stale revision or a changed review saves nothing and asks for a new review. User1, members, products and pairings are neither offered it nor allowed; token cards are excluded. Tests: `decklab/tests/test_shopping_queue_missing.py`, `test_deck_queue_missing_ui.py`. Live audit row and phone-width checks not done. See [HISTORY.md](../HISTORY.md#queue-a-decks-missing-cards-2026-10-29-e5-s25).

First slice (TODO audit, 2026-10-29): Add action 'add_many' to lib/api/shopping_queue.py save_queue_state with the existing expected-revision check, deduping against rows already queued for the deck; a review sheet on the deck's Cards tab Missing filter. Fixture tests: dedupe, conflict refusal, read-only member/User1, tokens excluded.

**E5-S26** · Matt · should · S · built

As Matt reading Shopping's To buy table, I want each row to stay one or two lines deep, so that I can scan the queue without the Ref AUD column making every row tall.

- Given a queue row with a reference price and an MTGMate snapshot, when the table shows, then the Ref AUD cell holds the price and one short snapshot marker, and the snapshot's full words (fetch time, stock, Back in stock) are in the row's notes and research (…) part.
- Given a row with no reference price, then the cell shows a short marker with an accessible "Reference price not recorded" label instead of wrapped words; Shop and Stock do the same.
- Given a phone width, then the casual (card) layout is unchanged.

Evidence of the gap (Matt, 2026-10-29): `decklab/web/shopping-queue.js` puts the whole `.shop-snapshot` block into the `.shop-q-price` cell in the lab layout (`shopQueuePut(tr.querySelector(".shop-q-price"), snapshot)`), and unknown cells hold full sentences (`shopQueueUnknown("Reference price not recorded")`), so the narrow numeric column wraps over several lines.

Built (2026-10-29): in the lab layout Ref AUD holds the price and one marker (a stock dot, or a Back pill), labelled with the snapshot's gist; the full snapshot moves into the row's … extra row, offered for every row with a snapshot; unknown Ref AUD, Shop, Stock, For and Checked cells are one labelled dash; the column stays on one line. The casual layout is unchanged. Tests: `decklab/tests/test_shopping_queue_compact_ui.py`, `test_shopping_queue_table_ui.py`. See [HISTORY.md](../HISTORY.md#compact-to-buy-table-2026-10-29-e5-s26).

**E5-S27** · Matt · should · M · built

As a buyer ordering from several Australian shops, I want Shopping to propose the fewest-shops basket from the daily snapshot and each shop's postage rules, so that sharing postage stops being hand work in Claude's buylists.

- Given the purchase queue and the latest shop snapshot (E5-S08), when I open Shopping's Baskets, then for each shop it lists the ready rows the snapshot found in stock there with their price and the basket's total, the ready rows no checked shop has, and the long-term and waiting rows in stock there that would lift the basket over the shop's free-postage threshold, each marked as an add-on.
- Given postage rules (a flat postage and a free-postage threshold per shop, set in Settings by a home admin; blank means unknown), then each basket says its postage or that it's unknown, and the plan prefers fewer shops when the postage saved outweighs the price difference, showing both ways.
- Given an exact-printing row, then only a listing of that printing counts; an `any` row takes the cheapest in-stock listing.
- Given a shop the snapshot couldn't read, or a row it didn't check, then the basket says so and claims no stock.
- Given a basket, then Copy this shop's list (E5-S24) copies exactly its rows, and nothing here changes the queue, records an order or stores a price paid.

Built (2026-11-02): the first slice. GET `/api/shopping` gains a `baskets` field (`lib/api/shop_baskets.py`, home-record readers only, while some shop has a saved snapshot; no shop is contacted), drawn as Shopping's Baskets after By shop (`web/shopping-baskets.js`). Each shop (MTGMate, then Games Portal) lists its ready rows in stock with the listing found, price, stock and fetch time, MTGMate's short stock counted as only the copies it has, a total over the priced rows naming how many have no price, the rows it can't vouch for (printing not confirmed, couldn't be read, not checked) claiming no stock, and long-term and waiting rows in stock marked Add-on with their own total (deferred rows left out). A shop whose snapshot couldn't be read says so; the ready rows no checked shop has are listed with each shop's reason. An exact row counts only its printing; an `any` row takes the matcher's choice. Copy this shop's list (E5-S24) copies the basket's ready rows at the copies it counts, and is disabled after a local queue change until a refresh. Nothing is written. Tests: `decklab/tests/test_shop_baskets.py`, `test_shopping_baskets_ui.py`. See [HISTORY.md](../HISTORY.md#shoppings-baskets-from-the-daily-snapshot-2026-11-02-e5-s27-first-slice).

Built (2026-11-04): the second slice. Each price-check shop's flat postage and free-postage threshold are one audited household record (migration `0021_shop_postage.sql`, `lib/state/shop_postage.py`), set in Settings' Shops' postage by a home admin (GET/PUT `/api/shop-postage`, `lib/api/shop_postage.py`, `web/settings-postage.js`; blank is unknown). Each basket says its postage, free over the threshold, or unknown (`lib/api/shop_plan.py`'s `postage`), and marks the add-ons that reach free postage at the smallest total (`reach`). The fewest-shops plan (`plan`, `web/shopping-plan.js`) tries every combination of read shops, buys each ready row at the cheapest of them, adds each shop's postage, never recommends one that covers fewer cards, prefers the lowest total then fewer shops, and shows buying each card where it's cheapest beside it; with a used shop's postage unknown it takes the fewest shops and says postage wasn't weighed. Copy this shop's list works on the plan's shops too. Tests: `test_shop_plan.py`, `test_shopping_plan_ui.py`, `test_shop_postage_db.py`. See [HISTORY.md](../HISTORY.md#shop-postage-and-the-fewest-shops-plan-2026-11-04-e5-s27).

**E5-S28** · Matt · should · M · built

As a buyer with several unbuilt decks drawing on one pool, I want to pick decks on Shopping and see what to buy so that all of them can be built at the same time, so that I don't buy for one deck a card another chosen deck will take.

Current entry (2026-11-22): the **Combined shortages** workspace compares what the chosen Planned lists need together. It shows physical copies and incoming copies separately and opens **Pack decks together** with the same lists.

- Given two or more decks of the viewer's space, when I choose them under Missing cards across decks, then the list shows each card's shortfall with the chosen decks built together: each free copy counted once, copies held by other built decks and intact products not counted, and cards on the way counted as E5-S04 counts them.
- Given the chosen set, then each card names which chosen decks share the shortage, and the total rises above the sum of the single-deck shortfalls where they compete.
- Given the result, then Queue these (E5-S25's write) puts the combined shortfall on the queue in one reviewed change, each row's `for` naming the decks.
- Given a viewer who may not see home's inventory, then the control is absent, as the rest of Shopping is.

Built (2026-11-02): the first slice. GET `/api/shopping/combined?decks=ID,ID[,...]` (`lib/api/shopping_combined.py`; the readers of GET `/api/shopping`, anyone else 403 before any read; a hidden or missing deck the usual 404; 2 to 12 home decks, no products, pairings or member decks) adds the chosen decks' Planned lists and compares them once with home's pool: each free copy counted once, other built decks' and intact products' copies not free, a chosen built deck keeping its own, cards on the way counted and labelled, plain basics left out, no prices. Each card gives the combined want, free and missing, the single-deck shortfalls' sum, the chosen decks that want it and the other holders (a hidden deck as "one of the home decks"); an incomplete pool or an unreadable deck makes the answer not ready rather than too low. Shopping's Build decks together (`web/shopping-combined.js`), under Missing cards across decks, chooses the decks in a sheet and draws the list. Tests: `decklab/tests/test_shopping_combined.py`, `test_shopping_combined_ui.py`. See [HISTORY.md](../HISTORY.md#build-decks-together-on-shopping-2026-11-02-e5-s28-first-slice).

Built (2026-11-04): Queue these and each card's queue rows. Each card of the combined list shows its matching purchase queue rows (any purpose or state, from Shopping's current queue, as Missing cards shows them). A home admin's **Queue these…** opens the reviewed sheet of a deck's Queue missing cards… (`web/deck-queue-missing.js`, `openQueueCombinedSheet`): POST `/api/shopping/queue/combined` (`lib/api/shopping_queue_combined.py`, writing nothing) gives each card's combined shortfall less the copies already queued for any chosen deck (by source, alias, title or a decks-together label naming it), any nonfoil printing, To buy or Long-term; Save (`save_queue_state` action `add_combined`, one audited `watchlist.add_many` change) works it out again and refuses a stale or changed review. Each row's `for` names the decks (their titles, sorted, joined by ` + `), with no source (a row names one source) and the deck ids in its notes; a single deck's Queue missing cards… counts such a row for each deck it names. After a save Shopping reloads with the same decks chosen. Tests: `test_shopping_queue_combined.py`, `test_shopping_combined_ui.py`. See [HISTORY.md](../HISTORY.md#queue-these-for-decks-built-together-2026-11-04-e5-s28).

**E5-S29** · Matt · could · S · built

As a buyer reading a shop's price, I want to see what a queued card's price and stock were on earlier days, so that I can tell whether its price is trending up or down, and a usual price from a dear one, before ordering.

- Given a queued card the nightly snapshot has checked more than once, when I open its row on Shopping, then it shows the dated prices and stock seen at each shop over the kept period (each day's reading kept 90 days), lowest first.
- Given the card leaves the queue (bought or removed), then its history goes with the next prune; nothing is ever kept for cards in the collection.
- Given no history, then the row says only today's reading, as now.

Decided (Matt, 2026-11-03): wanted, to see whether a queued card's price is trending up or down. It stays inside E5-S21, which rules out tracking owned cards' prices: only cards still to buy have history, and it goes when they leave the queue.

First slice: the nightly snapshot keeps each day's reading per shop and card name for 90 days (pruned with the queue), and `python -m decklab.lib.shops history NAME` prints it; Shopping's row comes next.

Built (2026-11-03): the first slice. Each nightly snapshot also keeps the day's reading of every queued name in a compact history file beside that shop's snapshot (`mtgmate.history.json`, `gamesportal.history.json`; `lib/shops/history.py`), one reading a day (a second run that day replaces it), 90 days, and only while the name is on the queue: a name that leaves it, and everything once the queue is empty, goes at the next run. The snapshot readers (Shopping, deck Prices, Baskets) never load it. `python -m decklab.lib.shops history NAME [--shop KEY] [--json]` prints each day's price and stock at each shop, the lowest in-stock price marked. Left: Shopping's row showing the history. Tests: `decklab/tests/test_shops_history.py`. See [HISTORY.md](../HISTORY.md#a-queued-cards-price-history-2026-11-03-e5-s29-first-slice).

Built (2026-11-04): Shopping's row. GET `/api/shopping/price-history?name=` (`lib/api/shop_history.py`) answers Shopping's readers only (home's record readers, checked first) with `shops history NAME --json`'s report for a name on the purchase queue (one not queued has no days); it reads the history files only when asked, so Shopping's overview still never loads them. A queued row with a snapshot has **Price history** beside its snapshot line (`web/shopping-history.js`; in the wide table it moves with the snapshot into the row's details), opening a sheet with each shop's lowest in-stock price and day(s) first, then each day kept, newest first, with price, stock (Games Portal's without a count) and printing; a shop with no readings says the row shows today's. Tests: `decklab/tests/test_shop_price_history.py`, `test_shopping_snapshot_ui.py`. See [HISTORY.md](../HISTORY.md#price-history-on-shoppings-queued-rows-2026-11-04-e5-s29).

**E5-S30** · User1 · could · S · built

As a themed-deck player with a wishlist, I want my wishlist cards shown while I build and my decks' needs shown on my wishlist, so that the cards I'd like and the decks that want them meet without my asking Matt.

- Given the editor's Add panel, when I tick My wishlist, then it lists my own wishlist's cards that fit the deck (in a Commander deck, its colour identity), each marked free, in use or to buy as the EDHREC ideas tick marks cards; a card I add keeps its wished printing when one is chosen.
- Given my Wishlist page, when a listed card is in the Planned list of a deck I may see and that deck is short of it, then the entry says so ("The Free Peoples is short of this card"), under the inventory rule for counts.
- Given anyone else, then nothing of my wishlist shows: both views read only the signed-in profile's own list (E5-S14, E10-S11).

Built (2026-11-02): the first slice. Each wishlist entry carries `short_in` (`lib/api/wishlist_short.py`), the owner's own space's decks they may see whose Planned list is short of the card, worked out against the one pool the wishlist already loads, only when the owner may see that space's collection; a deck it can't fully count is skipped and `short_warnings` says some couldn't be counted, naming none. The page shows a "Short in N decks" chip and, in the card's sheet, "A (2 copies) and B are short of this card." with each deck linked. Left: the editor Add panel's My wishlist tick. Tests: `decklab/tests/test_wishlist_short.py`, `test_wishlist_short_ui.py`. See [HISTORY.md](../HISTORY.md#wishlist-decks-short-of-a-wished-card-2026-11-02-e5-s30-first-slice).

Built (2026-11-04): the editor's My wishlist tick. GET `/api/deck/wishlist` (`lib/api/wishlist_ideas.py`) reads only the signed-in profile's own wishlist (403 for a request naming nobody; a hidden deck the usual 404) and gives the cards that fit the deck: in a Commander deck, inside the draft commander's colour identity (or the saved Commander section's) and legal in Commander; in a casual deck, every card; never a basic land or the commander. Each carries its wished printing and, only to a viewer who may see the deck's space's inventory, the EDHREC ideas' marks (free, in use, to buy with its AUD estimate, on the way). The Add panel of a saved or new casual or Commander deck (`web/editor-wishlist.js`) has a **My wishlist** tick beside EDHREC ideas when a profile is chosen, asked once per editor, revision, kind and draft commander, narrowed by the typed name and filters on the page, without the draft's cards; a card added keeps its wished printing, as one change. Tests: `decklab/tests/test_wishlist_ideas.py`, `test_editor_wishlist_ui.py`. See [HISTORY.md](../HISTORY.md#my-wishlist-in-the-editors-add-panel-2026-11-04-e5-s30).

**E5-S31** · Matt · should · S · built

As a buyer reading a deck's missing cost, I want to know it's for the cheapest printings and what the printings my list names would cost, so that a dear foil commander still to buy doesn't hide behind a small total.

- Given a deck with missing cards, when I see its banner, then the total says it's at the cheapest printings ("12 missing, about A$14.18 at the cheapest printings"), as every live A$ figure prices them (AGENTS.md's default).
- Given missing copies of a card whose every line names one printing other than the priced one, then the Cards tab's price table and the editor's missing list show its price as listed ("As listed (FIC 207 foil): A$560.00 each"); owned and on-the-way copies aren't counted.
- Given the listed copies would cost at least A$5 more and at least 50% more than the cheapest for that card, then the banner adds a second line naming the dearest three ("As listed: Y'shtola, Night's Blessed (FIC 207 foil) about A$560.00"), then "and N more" and the total as listed.
- Given a viewer who may not see the deck's space's inventory, then none of it shows, as the missing counts don't.

Built 2026-11-02: `cards.printing_usd` / `cards.price_aud_printing` (the Collection's own-printing prices use it too), `lib/listed_prices.py` (pool.compare's live rows for a Planned list only, the deck page's and the editor's; never the Play-now list, swaps or precons: `listed_printing`, `listed_finish`, `listed_aud_each`, `listed_aud_missing`, `listed_material`, and `totals.as_listed` / `aud_missing_as_listed` only when material), `web/deck-availability.js`, `web/deck-prices.js`, `web/editor-save.js`. The saved deck text and its table keep the cheapest printing. A card listed in several printings, or with a line naming none, keeps only the cheapest price.

**E5-S32** · Matt · could · S · built

As Matt, whose Deck Lab runs on a server PC, I want Shopping to carry on when an order's or queue row's research file isn't on that PC's disk, so that one buylist not yet pulled there doesn't hide the queue, the deliveries and the follow-ups.

- Given a queue row or order record whose `source` names a buylist or report missing from the records checkout, when I open Shopping, then every row and order is listed, a "needs attention" box names each one with its missing path, and the top bar's delivery notice still works.
- Given a structurally unreadable record (bad JSON, a missing payload, an invalid kind or status) or a coverage problem, when I open Shopping, then it still refuses as now.
- Given a missing source, when `python -m decklab.lib.purchases --check`, the nightly `db check`, the tokens check or an order or watchlist write runs, then it is still an error.

Gap: `purchases.overview()` raises on the first missing source, so `GET /api/shopping` answers 500 for the whole page (the queue, the deliveries and E6-S18's follow-ups), and its `warnings` list is always empty. Write-time checks in `decklab/lib/inventory/orders.py` already stop bad rows being saved, so what is left is drift on disk afterwards. From the product review of 2026-11-10.

Built 2026-11-10: `purchases.overview(strict=False)` (`read_records` and `read_queue` take a `missing` list) turns a missing non-deck source into a warning. `lib/api/shopping.py` calls it non-strict, so `GET /api/shopping` lists every row and order, and `data.warnings` names each order, and the queue rows grouped by source, with the missing path. `web/shopping.js` already drew `data.warnings` in its "Some shopping records need attention" box, so the page code is unchanged. Structural problems, coverage problems and a deck source that isn't a deck still answer 500. The strict readers are unchanged: `purchases --check`, `db check`, the tokens check, the order and watchlist writes. `smoke.py`'s `records_repo` warning is reworded. Nothing is left.

First slice: give `overview()` in `decklab/lib/purchases.py` a `strict` keyword (default strict) that turns a missing non-deck source into a warning, call it non-strict from `decklab/lib/api/shopping.py`, and draw `data.warnings` in a warn box in `decklab/web/shopping.js`; reword `decklab/smoke.py`'s `records_repo` warning.

**E5-S33** · Matt · should · M · built

As Matt, reading the shops' snapshot before ordering, I want a wrong or cut-short match to say so, so that I don't trust "not listed" or a price trend when the shop was only partly read or my printing wasn't the one compared.

- Given a queue row whose `printing` is `exact`, or whose finish is foil or etched, when I open its Price history, then each day's reading and the lowest in-stock day are for that row's own printing and finish.
- Given a Games Portal search whose first page was full, when its result shows on Shopping or in Baskets, then the line says "first page only, more results not read".
- Given an exact row where the shop lists the card but in no matching set, when its shop line shows, then it says "listed, but not matched to your printing" and names the shop's sets.
- Given a queue row for a token card, when its shop line shows, then it says token cards aren't checked at this shop.

Gap: the snapshot, both adapters and the 90-day history are built (E5-S08, E5-S19, E5-S29), but `history.day_summary` always picks as an any-printing row, `gamesportal.py` reads one page with no flag for more, `pick()` compares set codes with no tolerance, and `queue_names()` has no token test. From the product review of 2026-11-10, compared with Cardmarket's Shopping Wizard and TCGplayer's optimiser.

Built 2026-11-10 (status: built). All four criteria: Price history is read for the queue row's own printing and finish (history.py's day_summary/report take the row; GET /api/shopping/price-history takes row=<queue_row>, 409 when the row is no longer that card's; shopping-history.js sends it and names the scope; `shops history NAME --row N`); Games Portal entries read from a full page or one linking a further page are marked partial and say "first page only, more results not read" on Shopping, in Baskets, missing cards, deck Prices and the history; an exact row matches with tolerance (case, spaces, leading zeros, lib/shops/rows.py) and otherwise says "listed, but not matched to your printing" with the shop's sets (status not_matched); a token row is never looked up and its line says token cards aren't checked at this shop (status token). Left as it was, outside the criteria: on Shopping's snapshot line and in Baskets an any-printing row with a foil or etched finish is still answered with the cheapest nonfoil (pick()'s existing rule); only its Price history follows the finish. Tolerance is deliberately narrow: no set-code alias table between Scryfall's and the shops' codes (a mismatch shows as not_matched with the shop's sets). Not checked against the live shops or a real browser; an existing snapshot gains the partial flag at its next nightly run.

First slice: `day_summary` and `report` in `decklab/lib/shops/history.py` take the queue row, `decklab/lib/api/shop_history.py` accepts a row selector and `decklab/web/shopping-history.js` sends it.

**E5-S34** · Matt · should · M · built

As Matt, comparing shops for cards to play with, I want each shop line to say the condition and language of the listing it chose, and to follow one household preference, so that the cheapest price isn't a damaged or non-English copy.

- Given a snapshot listing that isn't near mint or isn't English, when its shop line shows on Shopping or a deck's Prices, then the line names the condition and language ("Lightly Played, Japanese"); an unknown one reads as unknown, never as near mint or English.
- Given Games Portal's listings, when the snapshot is taken, then language is its own field, and older entries in the "Lightly Played, JA" form still read correctly.
- Given a home admin's setting for a minimum condition and for English only or any language, when listings are matched, then shop lines, Baskets, the Fewest shops plan and price history's lowest day follow it, and a line says when a cheaper copy was skipped.
- Given no setting chosen, when listings are matched, then every listing counts as now.

Gap: `pick()` and `_cheapest()` in `decklab/lib/shops/__init__.py` never read condition, `match()` returns none, and `gamesportal.py` folds language into the condition text, so every consumer (E5-S08, E5-S19, E5-S27, E5-S29) inherits the choice unseen. From the product review of 2026-11-10, compared with TCGplayer's optimiser, Mana Pool and Cardsphere.

First slice: display only: add `language` to `LISTING_FIELDS` in `decklab/lib/shops/base.py`, emit it from `gamesportal.py`, return condition and language from `match()`, and show them in `decklab/web/shopping-snapshot.js`.

Built (2026-11-11): saved listings separate condition/language, including older Games Portal comma-language evidence; unknowns stay explicit. Home admins can choose minimum condition and/or English-only in Prices; neutral defaults preserve every existing pick. Revision-checked pricing v2 (migration0025) preserves v1/currency/shops and protects preferences from older clients. One frozen preference drives shop lines, deck/missing Prices, eligible exact-printing basket variants, Fewest shops totals and history lows; cheaper rejected/no-eligible choices are explained. Unknown facts fail only the named restriction. Last verified settings hold during outages; without them no qualifying price is claimed. Generic unit facts expose only an applied flag, not the private setting.291 broad checks pass (two guarded DB skips),80 latest focused and61 CLI/default-store review checks pass;33 strict version/rules checks cover explicitnull/bool/string rejection and unversioned compatibility. Guarded PG v2/readiness/rollback cases await CI. No actual setting, vendor request, purchase or migration was made.

**E5-S35** · Matt · could · M · built

As Matt, keeping the purchase queue's reference prices, I want to record a shop's snapshot reading as a row's reference from Shopping, so that the references and the snapshot stop being two price worlds I reconcile on the PC.

- Given a queue row with a shop's snapshot line that was really read, when a home admin chooses "Use this as the reference", then a preview shows the old and new `listed_aud`, `listed_at`, `in_stock` and `checked`, and confirming saves them as one audited watchlist change.
- Given a queue changed since the page loaded, a carried or unread shop, or an unconfirmed printing, when it is confirmed, then nothing is saved; User1 and members are never offered it.
- Given a row whose price today is its lowest in-stock price in the kept 90 days, when Shopping shows it, then its snapshot line says so.

Gap: Back in stock and the price history sheet are built (E5-S19, E5-S29), but `decklab/lib/api/shopping_queue.py` deliberately keeps the four reference fields out of the page's edits. A reviewed bulk version follows the single row; an optional buy-under target per row (never a price paid) needs a column and a migration and comes last. From the product review of 2026-11-10, compared with MTGGoldfish's and Deck Lotus's price alerts. Needs Matt's decision: letting the page overwrite recorded retailer observations, and what `listed_aud` then means.

First slice: a previewed `reference` action in `decklab/lib/api/shopping_queue.py` that re-reads the shop's saved snapshot on the server, with its button in `decklab/web/shopping-snapshot.js`.

**E5-S36** · Matt · could · S · built

As Matt, about to queue or order a single, I want to be told when that printing is the bonus card of a product already on its way, so that I don't buy a copy the box will bring.

- Given a pending home product whose list has the printing as a bonus card (E6-S29), when a home admin adds it to the purchase queue (`watchlist set --add`, Shopping's queue adds, a variant's queue action) or orders it (`order add --cards` or `--fulfils`, Shopping's Record an order), then the preview warns "expected as the bonus card in <product>", and the save is never refused nor its exit code changed.
- Given an order that holds both the product and a single of its bonus card, when it's previewed, then the same warning shows.
- Given the pool's "every card in … is already in the collection" warning for a component whose printing came as a product's bonus card, when it shows, then it says so beside the `order extra-copies` hint; nothing is marked automatically.
- Given User1 or a member, when they see these screens, then the warning shows only to viewers who may read home's records (`permissions.sees_home_records`).

Built 2026-11-11: one snapshot-derived helper matches exact set/collector-number/finish against pending products' bonus extras, excluding display commanders and unusable status records. It advises on watchlist adds/bulk adds, order/fulfils previews (including a product and single in the same order), Shopping's printing choice and saved-variant reviews. The pool's already-owned warning explains recorded bonus provenance beside an explicit extra-copies command; nothing is marked automatically. Matching never changes quantities, refusals or exit codes; malformed optional annotation data produces no advisory instead of blocking a valid save. Home-only guards precede the catalog/source read and no notes or other-space records are published.

Evidence: `inventory/bonus_warnings.py`, orders/queue and Shopping/variant adapters, pool guard; 53 focused and 358 broad pool/shopping/queue/variant/sealed checks pass (groups overlap, 61 expected DB/platform skips in the broad run). Coverage includes exact printing/finish, status consistency, same-order content, CLI preview/save, variant apply, optional-null UI and home/member privacy. From the bonus-card investigation of 2026-11-10; uses E6-S29's existing extras rows without fetching a source or modifying orders.

Built (2026-11-11; Matt approved OPEN feature defaults): Shopping can explicitly preview and save one or selected ready-row retailer observations as one audited queue change, with all four old/new values and confirmed printing/source evidence. References are selected dated retailer observations, not automatically maintained historical minima; a higher overwrite needs the same review. Optional AUD per-copy market targets (migration0026) and lowest-kept90-day marks share exact printing/finish and the fresh household listing preference. Actor-bound expiring previews recheck queue/source/preference receipts within the existing atomic operation. Unknown saves offer refresh rather than retry; filters and group expansion survive successful refresh. Legacy CSV/schema reads stay blank, nonblank old-schema writes refuse, and CLI/export/check parity preserve price-free intent.353 broad checks pass (46 guarded DB/platform skips),17 latest API/UI and27 owned checks pass (overlap); four disposable-PG cases await CI. No real records, vendor request, schema activation, purchase or order was performed.

**E5-S37** · Matt · should · M · built

As Matt, the buyer, I want To buy to mark queued cards that no home deck is missing any more (or that are queued for more copies than the decks now miss), so that I don't order a card a gift, trade, precon or decklist change already made unnecessary.

- Given a queued card with printing `any`, when no home deck misses it any more, then its row says "No deck is missing this now", with Edit and Remove; when the decks miss fewer copies than are queued, it says how many fewer.
- Given an exact-printing row, a token card, a row whose deck can't be found or a pool that can't be worked out, then the row says nothing rather than "covered".
- Given the mark, then nothing is written: the queue changes only through Edit or Remove.

Built (2026-11-12): `decklab/lib/api/shopping_queue_need.py` `annotate` runs after `shopping_missing.gather` from the same snapshot, inside Shopping's optional-annotation boundary (a failure leaves every row unmarked). It compares all of a card's eligible rows together (printing `any`, not a token, linked to a counted, non-trial home deck), long-term rows included, and marks a card only when at most one counted deck's Planned list needs it (`buying_needs` records which decks need each card); with two or more decks each count sees the same free pool, so the row stays silent. To buy says "No deck is missing this now", or "Decks now miss N fewer than queued", with Edit… and Remove… beside it. Nothing is written, and a queue write drops that card's marks until the next read. Matt may still change the wording or whether long-term rows show it.

**E5-S38** · Matt · should · S · built

As Matt, choosing a shop basket, I want Shopping to list the token cards my built decks make but have no card for, as optional add-ons to look for at that shop, so that a big order doesn't go out without the tokens the decks need.

- Given Shopping's baskets, when home's built decks make tokens with no card that fits, then each basket has a collapsed note "Token cards your decks make but you don't have (not checked at this shop)" listing them, with how many decks want each and a Copy names action.
- Given a token already on order, or one only the opponent gets (E7-S23), then it isn't listed.
- Given the list, then nothing is queued or added to Record this order, and no price or stock is claimed.
- Given a viewer who can't see home's records, then the list isn't sent; given the token reader fails, the baskets still answer without it.

Built (2026-11-12): `GET /api/shopping` has a `token_addons` field (`decklab/lib/api/shopping_token_addons.py`), built from the tokens' existing gaps reader and sent only to home-record readers. Each basket that was read gets the collapsed note "Token cards your decks make but you don't have (not checked at this shop)", listing each token with how many decks want it and a Copy names action (`web/shopping-baskets.js`). A token already on order, one only the opponent gets, and one with only a differing stand-in owned (as the Tokens page's gaps reader) are left out. Nothing is queued or added to Record this order, no price or stock is claimed, and a failed token reader leaves the baskets answering without the note. Tests: `test_shopping_token_addons`, `test_shopping_token_addons_ui`.

<a id="e5-s39"></a>

**E5-S39** · Matt · should · M · built

As the buyer, I want a shop's last copy allocated to only one queue row, so the list I take to the shop can actually be filled.

- Given an exact-printing row and an any-printing row competing for one counted listing, then the basket covers at most one copy. If another printing can fill the flexible row, the exact request keeps its eligible copy and both rows can be filled.
- Given optional add-ons, copied shop lists or an order prefill, then their offered quantities respect the same allocation. A shop that reports only “in stock” keeps its existing qualification about unknown quantities.

Built (2026-11-20): the basket and plan share each counted listing's stock across the eligible queue rows. When both rows can be filled, a flexible row can take another printing to leave the sought printing for an exact request. Copy and order review use the actual allocation, and optional add-ons use the stock left by the ready rows. Fixtures cover counted stock, unknown quantities and split-plan order review.

<a id="e5-s40"></a>

**E5-S40** · Matt · should · M · built

As the buyer, I want Shopping to compare the price of each remaining copy, so I can see when splitting one card across two shops costs less.

- Given two requested copies, one shop with eligible copies at A$1 and A$20, another with two at A$5 each, and zero postage, then By price and the recommended plan both show A$6 with one copy from each shop.
- Given a postage charge, a stock limit or an unknown price, then each displayed plan shows the quantities and known charges it actually used. The recommendation still gives priority to covering the most requested copies.
- Given a costlier eligible listing that unlocks free postage, then the recommended basket can use that listing and the item-price comparison keeps its own allocation. The plan shows the selected printings and flags any search limit or unresolved postage.

Built (2026-11-20): the planner compares the cost of the allocated cards and their delivery. It can split a row or choose a different eligible printing to reach free postage. At zero postage, the A$1 and A$5 copies form the A$6 split in the fixture. When an unpriced copy could change a shop's charge, postage stays unknown. A bounded search keeps a feasible allocation and the page says when another allocation could cost less. Small synthetic baskets are checked against exhaustive enumeration.

<a id="e5-s41"></a>

**E5-S41** · Matt · should · S · built

As the buyer, I want the shop plan to count every ready copy I asked for, so I can see what I still need after following it.

- Given one ready copy in stock and two ready copies unavailable at every checked shop, then coverage reads “1 of 3” and the two missing copies are identifiable. A failed shop check remains distinguishable from a confirmed lack of stock.
- Given optional long-term add-ons, then they are outside that denominator. With no ready copies in stock, Shopping still gives the unmet count and the available reasons.

Built (2026-11-20): coverage counts every ready copy. The plan lists unmet quantities and distinguishes confirmed lack of stock from incomplete checks, including when zero copies are covered. Long-term add-ons stay outside coverage. Synthetic API and UI tests cover mixed, empty and all-unavailable plans.

<a id="e5-s42"></a>

**E5-S42** · Matt · should · M · built

As a player deciding which decks to finish first, I want to compare two groups against the same collection, deliveries and saved shop listings before adding anything to the purchase queue.

- Each alternative counts its selected Planned lists together. It shows the copies already here, the shortages a confirmed delivery covers and what remains to buy. A copy can count once in each alternative.
- If the group needing fewer singles costs more delivered, the comparison shows why. A full quote includes stock, item prices and postage. Missing information leaves the completion cost unknown, and a limited search is identified.
- Comparing changes no records. I can choose one alternative and open the usual queue review.

Built (2026-11-20): **Compare deck groups** under Shopping's **Build decks together** compares two choices of 2–12 home decks. The card breakdown names the deliveries each group depends on. The estimates reuse the basket planner, show selected listings and postage, and flag incomplete checks or unconfirmed copies. See [comparison endpoint](../lib/api/shopping_compare.py) and [fixture tests](../tests/test_shopping_compare.py).

<a id="e5-s43"></a>

**E5-S43** · Space members · should · M · built

As a player with a partly recorded collection, I want to check just the cards I'm considering for my next deck change, so I can decide what to pull or buy before I've entered a decklist.

- Given an empty or populated library, I can open **Check cards for a deck** from Decks, optionally name my checklist and enter card names without looking up printings.
- Given two copies of the same card, both start at **Check at home**. If I set aside one and decide to buy the other, my copied shop list shows one copy. I can correct either choice.
- Given a saved checklist, I can reopen it as the same profile and continue where I stopped. Another profile, including one sharing my collection, sees only its own checklist. My decklists, inventory and home purchase queue keep their existing records.

Built 2026-11-20 for home and invited profiles. [History](../HISTORY.md#check-cards-for-a-deck-2026-11-20-e5-s43) · [Design discussion](playing-with-a-partial-collection.md)

Evidence: [profile endpoint](../lib/api/deck_checklist.py), [checklist storage](../lib/state/upgrade_checklist.py), [library and checklist fixtures](../tests/test_upgrade_checklist_ui.py).

---

<a id="e5-s44"></a>

**E5-S44** · Space members · should · M · partial

As a player who only records part of my collection, I want to check and pick up cards from the deck I am changing, so that I can keep the deck useful while loose copies are still unchecked.

- Given a saved deck and selected cards or proposed swaps, when I open its checklist, then it starts with those names and quantities. I can return to the same private checklist from that deck, including when the recorded collection is empty.
- Given I check a row at home or buy the copy I was looking for, then I can mark the number of copies I set aside in that checklist. The shop list contains only the copies I chose to buy, and the deck still shows which copies I need to check.

**Gap.** E5-S43 keeps one standalone private checklist per profile. A player opening a saved deck must re-enter selected card names in that checklist and go back to it separately after shopping. [Partial-collection design](playing-with-a-partial-collection.md) · [ManaBox physical-deck guide](https://www.manabox.app/guides/decks/collection-decks/)

**First slice.** Open a checklist from a saved deck, prefill selected rows, and keep the existing per-copy choices and copy-to-shop action. A player can confirm purchases as Set aside from the same deck. Check draft and profile isolation and try the workflow with someone making an actual deck change.

**Follow-on slices.** Let players register the cards already sleeved in a deck, starting from a modified precon or their current list, with loose stock left unchecked. Then offer one reviewed transfer for a physical copy between two tracked decks. With permission to edit both, confirm the copy and update both lists together, or leave both as they were if the review has gone stale.

**Now (2026-11-21).** Card checklist on the deck's Cards tab keeps per-copy checks, shopping choices and set-aside counts in a private list for that profile and deck. Choose cards and quantities from the displayed list, or start with a stand-in. Saving the checklist works with an empty recorded collection.

Awaiting: household deck change

## E6: Record orders and receive cards

Home's buying, from placing an order to its cards sitting in the right deck or in storage: singles, token singles, sealed products, pending orders shown as on the way, correcting, splitting, cancelling and removing pending orders, the Receive delivery check-off board, arrival checks and follow-ups. Each change has a page control on Shopping or Receive delivery and a command (`order …`, `product add|edit`, `receive [--expect]`), saved as one audited change with the deck tables it refreshes. Order changes, receipts and follow-ups need a home admin; User1 sees the same pages read-only, and nobody outside home sees them at all, since person spaces have no orders, products or deliveries. Orders never store prices or spending totals, and physical-device acceptance is tracked in E2-S22.


**E6-S01** · Claude Code · must · L · built

As Claude Code, operating for Matt, I want to record a new order (singles, token singles and sealed products) in one audited, previewable change that also reduces the watchlist rows it fulfils, so that the record, the queue and the decks' on-the-way counts never disagree.

- Given cards, tokens and product CSVs in the scratchpad, when I run `order add ... --fulfils 'NAME@FOR=QTY' --dry-run`, then nothing is saved and the output lists the components, the watchlist reductions and the decks whose tables would change.
- Given the same command without `--dry-run`, when it succeeds, then the record, components, product, watchlist reductions and refreshed deck tables are one change set by Claude (or the `--actor`) with my `-m` message.
- Given a card name or printing the card index doesn't know, when I run it, then it is refused with exit 1 and names the row.
- Given a watchlist row whose printing is `exact`, when the order doesn't hold that printing in the quantity asked, then the whole order is refused.
- Given an order after which the deck tables couldn't be refreshed, when I run it without `--force`, then it is refused and says why.
- Given a real order for more copies of printings already owned, when I give `--extra-copies C` (or later `order extra-copies ID C`), then it saves without `--force` and the pool doesn't warn about that component.

Evidence:
- `decklab/db/inv_orders.py`: order_add, order_extra_copies, _run, _refresh_refusal
- `decklab/lib/inventory/orders.py`: add_order, _fulfil, check_printings, extra_copies
- `decklab/tests/test_inventory_orders.py`: test_adding_an_order_records_everything_in_one_change, test_dry_run_saves_nothing, test_a_change_that_would_stop_the_refresh_is_refused_unless_forced, test_an_order_added_with_extra_copies_marked
- `decklab/tests/test_shopping_orders.py`: test_fulfilment_must_be_present_in_the_order_and_match_exact_printings

**E6-S02** · Matt · should · L · built

As Matt, the buyer, I want to record an order I've just placed when I'm away from the PC, so that its cards count as on the way straight away without waiting for a session with Claude.

- Given I'm a home admin on #/shopping, when I start a new order, then I can give the seller, the date, the cards (by search or a pasted list), token cards, a product and arrival checks, and pick the watchlist rows it fulfils.
- Given the entered order, when I preview it, then it shows the same checks, watchlist reductions and deck-table changes as `order add --dry-run`, from the same operation.
- Given I confirm, when it saves, then it is one change set by me and appears under On the way; a preview made on an older inventory, or by another person, can't be saved.
- Given User1 or anyone outside home, when they open Shopping, then no order form is offered and the API refuses them.

Decided (Matt, 2026-10-14): every part of the order process (recording, changing, cancelling, removing) must be possible on the pages, not only through Claude at the PC; changing orders is E6-S24.

Now: Built 2026-10-15 ([HISTORY.md, Record placed orders on Shopping](../HISTORY.md#record-placed-orders-on-shopping-2026-10-15)).

Evidence:
- `decklab/lib/api/shopping_orders.py`: preview_order, apply_order
- `decklab/web/shopping-orders.js`: shopOrderSheet, shopOrderPreview
- `decklab/tests/test_shopping_orders.py`: test_mixed_preview_matches_cli_operation_without_writes_and_save_uses_one_operation, test_members_and_outsiders_are_refused_before_inventory_or_preview_lookup
- `decklab/tests/test_shopping_orders_ui.py`: test_order_form_needs_admin_home_permission_and_revision

**E6-S03** · User1 · must · S · built

As User1, the themed-deck player, I want to see which of my deck's missing cards are already ordered, and on which order, so that I know whether tonight's game needs stand-ins.

- Given a home deck with cards in a pending order, when I open its deck page, then the banner says how many cards are on the way (for example 'Ready once 3 cards arrive') and names the orders and products they come from.
- Given the Cards tab, when I filter to On the way, then each such card shows an 'N on the way' chip naming its order or product and whether it's ordered or preordered.
- Given the price table, when I open it, then each on-the-way card is labelled with its order or product ('1 on the way (order 2026-01-01-example)').
- Given a viewer outside home, when they see a deck in their own space, then home's orders are never counted or named.

Decided (Matt, 2026-10-13): orders don't get an expected arrival date (E6-S23), so this story only names the order.

Now: Built 2026-10-14.

Evidence:
- `decklab/lib/pool.py`: incoming_sources
- `decklab/web/deck-availability.js`: incomingBannerSources, incomingSourceChip, availabilityBanner
- `decklab/tests/test_api_incoming.py`: test_recorded_order_identity_and_only_required_copies, test_products_keep_identity_and_ordered_or_preordered_status, test_home_sources_hidden_from_other_spaces_without_loading_pool, test_personal_pool_does_not_count_home_orders

**E6-S04** · Matt · must · M · built

As Matt, the buyer, I want one shared view of every delivery still on the way, what it holds and what to check when it comes, so that User1 and I know what's coming without asking Claude.

- Given pending orders, when Matt or User1 opens #/shopping, then On the way lists each as 'seller · topic' with a picture strip, notes and arrival checks.
- Given a part already received or a preordered product, when its card shows, then it carries a Part received or Preordered chip.
- Given deliveries waiting, when a home profile has any page open, then the top bar's Shopping shows their count.
- Given anyone outside home (User2 or another member), when they request /api/shopping, then they get 403 ("The shopping list, deliveries and packing plan are private."), naming no one, and Shopping isn't in their navigation.

Evidence:
- `decklab/web/shopping.js`: shopOrderTitle, shopOrderChip, shopStrip, shopDelivery
- `decklab/web/shell.js`: loadDeliveries, showDeliveries
- `decklab/web/core.js`: seesHomeInventory
- `decklab/lib/api/shopping.py`: shopping_overview (guard.require_sees_home_records)
- `decklab/tests/test_shopping_ui.py`: test_deliveries_are_titled_by_seller_and_topic_with_pictures_checks_and_receive

**E6-S05** · Claude Code · must · M · built

As Claude Code, operating for Matt, I want to correct a pending order's rows and arrival checks, and split off rows that will come separately, before it arrives, so that the record matches what the shop actually sends.

- Given a pending cards or tokens component, when I run `order edit ID C --csv FILE`, then its rows are replaced only if the total quantity (and each name's copies, for cards) stay the same.
- Given a component, when I run `order checks ID C --add TEXT` or `--withdraw N`, then the check list changes, and a pending check can't be resolved before arrival.
- Given a pending component, when I run `order split ID C --new-id NEW --take ROW[:QTY]`, then those rows move to a new pending component and each check goes to both parts unless `--move-check` or `--keep-check` says otherwise.
- Given any of these with `--dry-run`, when I run it, then nothing is saved and the change is shown.

The same changes on Shopping are E6-S24.

Evidence:
- `decklab/db/inv_orders.py`: order_edit, order_checks, order_split, _write
- `decklab/lib/inventory/orders.py`: edit_order, order_checks, split_order
- `decklab/tests/test_inventory_orders.py`: test_editing_a_pending_component, test_checks_are_added_resolved_and_cleared, test_splitting_a_component_keeps_the_totals

**E6-S06** · Matt · should · M · built

As Matt, the buyer, I want to receive only the cards that came when a shop sends an order in several parcels, so that the cards that arrived become free to use while the rest stay on the way.

- Given an order with several components, when I tick 'This arrived' on some on #/receipt, then only those are received.
- Given part of one cards or tokens component arrived, when I tick just those rows (or use Split copies for part of a quantity), then only they are received, in one change, and the rest stays a pending component with its open checks and its share of the fulfilled queue intent.
- Given nothing ticked in a component, when I preview, then no unticked card is received; a product always arrives whole.

Now: Built 2026-10-15 ([HISTORY.md, Receive only the checked copies](../HISTORY.md#receive-only-the-checked-copies-2026-10-15)).

Evidence:
- `decklab/web/receipt-workflow.js`: rcptRequest, rcptAssignments, previewDelivery, applyDelivery
- `decklab/lib/inventory/receive_partial.py`: prepare
- `decklab/lib/api/receipts.py`: preview_receipt, apply_receipt
- `decklab/tests/test_receive_partial.py`: test_preview_and_apply_split_one_quantity_with_one_apply_and_conserve_physical_supply, test_products_always_refuse_individual_row_selection
- `decklab/tests/test_receipts_ui.py`: test_several_parts_ask_what_arrived

**E6-S07** · Matt · should · M · built

As Matt, the buyer, I want to cancel the part of an order a shop couldn't supply, with the reason recorded, so that its cards stop counting as on the way and the queue shows them as still to buy.

- Given a pending cards, tokens or product component, when I use Shopping's **Cancel part…** or Claude runs `order cancel ID C -m ... --reason ...`, then it is kept as cancelled with the reason, never counts as incoming, and the deck tables are refreshed in the same change.
- Given the order's recorded fulfilment intent, when I cancel, then Shopping offers those queue quantities back, checked by default, and previews the exact rows and warnings first; the command line restores them only with `--restore-queue`.
- Given a product list or token names corrected since the order, when it is cancelled, then the original recorded request is what's restorable, with a warning to review; no replacement intent is guessed. A quantity is never restored twice across a cancellation and a later removal.
- Given an older order without recorded fulfilment intent, when it is cancelled, then no queue rows are guessed and the preview and result say the queue needs a manual review.
- Given buylists that link the cancelled payload, when it is cancelled, then the command lists them for a hand fix.
- Given an order's components are edited or split before cancelling, then a price-free ledger in its `audit_notes` still knows which queue rows each component fulfilled; restored rows keep their existing queue details, and recreated rows have blank price, shop and date fields.

Now: Built 2026-10-15 ([HISTORY.md, Cancelling and removing orders, with queue restoration](../HISTORY.md#cancelling-and-removing-orders-with-queue-restoration-2026-10-15)).

Evidence:
- `decklab/lib/inventory/order_lifecycle.py`: cancel
- `decklab/lib/inventory/order_fulfilment.py`: record, restore
- `decklab/web/shopping-order-edit.js`: shopOrderCancelSheet, shopOrderEndSheet
- `decklab/tests/test_order_lifecycle.py`: test_tracked_split_cancel_and_remove_restore_each_copy_once, test_historical_order_never_guesses_queue_rows, test_declined_offer_is_consumed_before_later_removal
- `decklab/tests/test_order_cancel_cli.py`: test_cancel_opt_in_restores_recorded_quantities_in_the_same_apply

**E6-S08** · Matt · should · M · built

As Matt, the buyer, I want to correct or remove a sealed product I recorded wrongly while it's still pending, so that a wrong product doesn't hold cards on the way or confuse the decks' tables.

- Given a pending product, when its card list, name, format, status (ordered or preordered) or notes are wrong, then Shopping's **Correct product…** or `product edit STEM` replaces only the fields given, previewed (`--dry-run`), in one audited change that refreshes the affected deck tables.
- Given a pending product recorded by mistake, when I cancel its part or remove its mistaken order with a reason, then its cards stop counting as on the way and the deck tables refresh; queue quantities follow E6-S07's rules.
- Given a product already owned, received or cancelled, when a correction is tried, then it is refused.

Now: Built 2026-10-15 ([HISTORY.md, Correct pending products on Shopping](../HISTORY.md#correct-pending-products-on-shopping-2026-10-15)).

Evidence:
- `decklab/lib/inventory/product_ops.py`: edit_product
- `decklab/db/inv_orders.py`: product_edit
- `decklab/web/shopping-order-rows.js`: shopOrderProductSheet
- `decklab/tests/test_pending_products.py`: test_only_supplied_fields_change_and_empty_text_clears, test_cli_validation_refuses_owned_and_empty_corrections
- `decklab/tests/test_order_lifecycle.py`: test_cancel_product_retains_history_but_leaves_pool_library_and_packing

**E6-S09** · Matt · must · L · built

As Matt, the buyer, I want to check a delivery card by card against pictures, fixing printing, finish, condition and language as I go, so that the collection records the physical cards that actually arrived.

- Given a pending delivery, when I open #/receipt?order=<id>, then each part is a grid of card pictures (a dashed frame when the printing isn't recorded) with a tick, chips for attention and the decks that use it.
- Given a card's sheet, when I choose Different printing…, a finish, condition or language, or Split copies, then the row changes on the board only.
- Given the board, when I filter by Not checked or Needs attention, or use Tick all, then the grid and the sticky progress bar follow.
- Given I reload mid-check, when the inventory hasn't changed, then 'Resume your check' brings back my ticks and edits.

Evidence:
- `decklab/web/receipts.js`: rcptToolbar, rcptTools, rcptTile, rcptUnrecorded, rcptCardFields, rcptSplit
- `decklab/web/receipt-workflow.js`: rcptProgress, rcptSaveDraft, rcptOfferDraft
- `decklab/lib/api/receipts.py`: receipt_view, _deck_uses
- `decklab/tests/test_receipts_ui.py`: test_the_board_shows_pictures_chips_and_the_tiles_open_the_viewer_as_a_group, test_the_check_is_kept_and_offered_back_after_a_reload

**E6-S10** · Matt · must · M · built

As Matt, the buyer, I want to see in plain words what an arrival will change before I record it, and have it all saved together, so that a half-recorded delivery can't leave the collection and the decks out of step.

- Given every arrived card ticked, when I tap Preview, then it lists what goes into the collection and tokens, which decks' tables change, and any blockers linked to their card.
- Given the preview, when I confirm within 30 minutes and the inventory hasn't changed, then the receipt and refreshed tables save as one change by me; the preview is used once, only by the profile that made it.
- Given a Collection or Tokens save in between, when I confirm, then it asks for a new preview (409).
- Given User1, when she opens the same page, then she sees the board read-only and can't record it; anyone outside home is refused the page.

Evidence:
- `decklab/lib/api/receipts.py`: PREVIEW_LIFETIME, preview_receipt, _load_preview, apply_receipt
- `decklab/web/receipt-workflow.js`: rcptClientBlockers, previewDelivery, rcptPreviewSheet
- `decklab/web/receipts.js`: drawReceiptReadOnly
- `decklab/tests/test_receipts_api.py`: test_a_stale_form_and_a_stale_preview_are_refused, test_a_preview_is_used_once_by_the_profile_that_made_it, test_the_view_is_home_records_only
- `decklab/tests/test_receipts_ui.py`: test_a_member_sees_the_tiles_read_only

**E6-S11** · Claude Code · must · M · built

As Claude Code, operating for Matt, I want to record an arrival from the command line with the physical facts the user reported, so that a delivery Matt tells me about at the PC is saved the same way the page saves it.

- Given `receive --order ID` without `--apply`, when I run it, then it previews the selected components and their blockers, and prints a token for that preview.
- Given a cards component with checks, or any tokens component, when I apply without `--verified C`, then it is refused.
- Given corrected rows in `--rows C=FILE`, when the totals (and each name's copies) match, then the receipt uses them.
- Given a preview's token, when I apply with `--expect TOKEN` and the inventory, components, rows, date or checks have changed since, then nothing is saved; without `--expect`, apply re-checks the blockers against the inventory at that moment.
- Given the tables can't be refreshed, when it saves, then it exits 3 and says why.

The preview binding is E11-S20.

Now: `--expect` built 2026-10-18 ([HISTORY.md, Dated Stats disclosures and guarded CLI receipts](../HISTORY.md#dated-stats-disclosures-and-guarded-cli-receipts-2026-10-18)).

Evidence:
- `decklab/db/inv_receive.py`: register, run, _preview_token
- `decklab/lib/inventory/receive.py`: blockers, _edited, receive
- `decklab/tests/test_receipt_cli_preview.py`: test_any_inventory_change_refuses_before_receipt_audit_or_deck_changes, test_invalid_preview_has_no_token_and_legacy_apply_still_revalidates
- `decklab/tests/test_receipts_api.py`: test_rows_from_a_file_replace_the_recorded_ones, test_a_refresh_that_fails_after_the_receipt_exits_3

**E6-S12** · Matt · should · S · built

As Matt, the buyer, I want to know where each newly arrived card goes, so that I can sleeve cards straight into the decks waiting for them and store the rest.

- Given a recorded arrival, when the board is replaced, then 'Where these go' groups the new cards by the deck waiting for them, with its sleeves when they're the viewer's to see.
- Given cards no deck is waiting for, when it shows, then they are listed for the storage box.
- Given a product, when it shows, then a kept-intact one goes to its own decks and a broken-up one to storage.

Evidence:
- `decklab/web/receipt-workflow.js`: rcptWhereTheyGo
- `decklab/lib/api/receipts.py`: _kits
- `decklab/tests/test_receipts_ui.py`: test_success_says_where_the_cards_go_and_offers_no_second_receipt
- `decklab/tests/test_receipts_api.py`: test_sleeves_show_only_for_built_decks_whose_kit_the_viewer_sees

**E6-S14** · Matt · must · S · built

As Matt, the buyer, I want to choose, when a sealed product arrives, whether it stays as its own deck(s) or goes into storage, so that its cards are counted as held or free correctly.

- Given a product on #/receipt, when it shows, then its cards are grouped by deck and section with 'Keep it as its own deck(s)' and 'Break it up into storage'.
- Given no choice made, when I preview, then it asks me to choose.
- Given 'no', when recorded, then its cards join the pool unsleeved and its sleeves and deck box are cleared; given 'yes', its cards stay held.

Evidence:
- `decklab/web/receipts.js`: rcptIntactChoice, rcptProductGrid
- `decklab/web/receipt-workflow.js`: rcptClientBlockers
- `decklab/lib/inventory/receive.py`: receive
- `decklab/tests/test_receive_order.py`: test_a_product_needs_an_intact_choice_and_leaves_out_plain_basics, test_a_product_receipt_upgrades_a_legacy_status_and_clears_the_kit_when_broken_up
- `decklab/tests/test_receipts_ui.py`: test_a_product_needs_its_choice_and_shows_its_cards

**E6-S17** · Matt · should · M · built

As Matt, the buyer, I want token singles I order to be received with their real front and back recorded, so that the token list matches the physical cards decks can grab.

- Given a tokens component on #/receipt, when I open a token's sheet, then I can Swap front and back, rename a face or mark Back is blank.
- Given a tokens component, when I record it, then it must be verified, keep the physical pairing and have no unresolved pairing note.
- Given the receipt, when saved, then the tokens join the token cards and never change decklists, the playable pool or the watchlist.

Evidence:
- `decklab/web/receipts.js`: rcptTokenFields
- `decklab/web/receipt-workflow.js`: rcptClientBlockers
- `decklab/lib/inventory/receive.py`: _token_rows, blockers
- `decklab/tests/test_receipts_ui.py`: test_a_tokens_back_must_be_confirmed_and_can_be_swapped
- `decklab/tests/test_receipts_api.py`: test_an_unverified_or_unresolved_token_reverse_is_refused

**E6-S18** · Matt · should · S · built

As Matt, the buyer, I want to close the checks left open after a delivery (a product's tokens, a card's condition) once I've done them, so that follow-ups don't pile up and I can see what's really left to check.

- Given open checks on received components, when I open #/shopping, then Follow-ups lists each with its delivery.
- Given I tap Done as an admin, when 8 seconds pass without Undo, then it is resolved and kept as a verified check.
- Given User1, when she views Follow-ups, then she sees them without Done.
- Given the command line, when Claude runs `order checks ID C --resolve N`, then the same resolve is saved.

Evidence:
- `decklab/web/shopping.js`: shopFollowUp, shopDone
- `decklab/lib/api/shopping.py`: resolve_check
- `decklab/lib/inventory/orders.py`: order_checks
- `decklab/tests/test_shopping_ui.py`: test_done_marks_a_follow_up_after_its_undo_time, test_a_member_sees_delivery_details_not_receive_or_done
- `decklab/tests/test_shopping_checks.py`: test_a_check_is_resolved_into_verified_checks_as_one_change

**E6-S19** · User1 · could · M · built

As User1, the themed-deck player, I want to be told when a delivery holding cards for my deck has been recorded, so that I know the deck is ready without checking the page.

- Given a receipt that frees cards for a deck Played by me, when it is recorded, then my next visit shows a notice naming the deck and how many cards arrived.
- Given I've seen the notice, when I dismiss it, then it doesn't come back for that receipt.

Now: built 2026-10-28 ([HISTORY.md](../HISTORY.md#arrival-notices-2026-10-28-e6-s19)). Both receipt paths (the Receipts page's apply and `receive --apply`) compare each home Casual and Commander deck's planned list before and after the receipt (copies here and free, up to what it needs, basics left out; within one player's notice each received copy counts once, built decks first) and keep a notice in each matching home player's own settings (`profile_setting`, no migration; Played by `either` tells both; a random key per receipt, so two receipts at once never overwrite each other, split over several settings when it names many decks, the newest 8 kept). The page shows it above every page after the profile is picked, each deck linked with its count; Dismiss has Undo and then removes only that notice. Only the home player it's for reads it (GET /api/arrivals answers none to anyone else, a script included), and a deck they may not see, or deleted since, is left out. Keeping a notice never fails the receipt.

Evidence:
- `decklab/lib/arrivals.py`: supplied, record, notices, dismiss
- `decklab/lib/api/arrivals.py`: arrivals_view, dismiss_arrivals; `decklab/lib/api/receipts.py`: apply_receipt; `decklab/db/inv_receive.py`: run, _say_arrivals
- `decklab/web/arrival-notices.js`: loadArrivalNotices, arrivalNotice, dismissArrival
- `decklab/tests/test_arrivals.py`: test_the_page_receipt_tells_only_the_decks_player_how_many_cards_came, test_the_command_line_receipt_records_and_says_who_is_told, test_nobody_else_sees_it, test_dismissing_removes_it_for_good_and_only_the_one_shown, test_one_copy_wanted_by_several_unbuilt_decks_is_counted_once, test_two_receipts_kept_at_once_never_write_over_each_other, test_a_long_list_is_split_over_parts_within_a_settings_length, test_a_renamed_deck_is_found_under_its_new_name
- `decklab/tests/test_arrival_notices_ui.py`: test_dismiss_waits_for_undo_then_saves_only_for_the_same_person, test_the_same_person_picked_again_within_undo_time_keeps_the_notice_dismissed

Gap: no push or email outside a visit (the notice waits for the next one); a member's own space has no orders, so no notices there (E6-S22).

**E6-S20** · Claude Code · should · S · built

As Claude Code, operating for Matt, I want a check of every order, receipt state and queue field after changing orders, so that broken records are caught before they confuse a deck's counts.

- Given orders and the watchlist, when I run `python -m decklab.lib.purchases --check`, then it reports record coverage, receipt-state and queue-field problems and exits 1 on any.
- Given the database is unreachable, when I run it, then it exits 2.
- Given the nightly `db check`, when it runs, then the orders and queue checks are part of it.

Evidence:
- `decklab/lib/purchases.py`: main, overview, _coverage
- `decklab/db/check.py`: _orders
- `decklab/tests/test_purchases.py`: test_unrecorded_delivery_fails_visibly, test_product_receipt_status_must_agree

**E6-S22** · Space members · wont · M · not_wanted

As a person-space member (like User2 or User5), I want orders and on-the-way cards in my own space, so that cards I've bought count before they arrive.

- Given a member records an order in their own space, when Deck Lab works out their decks' needs, then its cards count as on the way.

Now: person spaces have no orders, products or watchlist by design (AGENTS.md, "Spaces"); members add cards once they have them.

**E6-S23** · User1 · wont · M · not_wanted

As a themed-deck player waiting for cards, I want to see roughly when each delivery for my deck is expected to arrive, or that no date is known, so that I can tell whether the cards will be here before our next game.

- Given an order with an expected arrival date or range recorded, when User1 views a deck with cards on the way from it, then the deck page and Shopping show 'expected about <date>' next to that order.
- Given an order with no expected date, when it is shown, then it says 'Arrival date not known' and the order date, never a guessed date.
- Given an expected date that has passed and the component still pending, when it is shown, then it is marked overdue.

Decided (Matt, 2026-10-13): orders don't get an expected arrival date; naming the order a card is on the way in stays (E6-S03).

**E6-S24** · Matt · should · L · built

As Matt, the buyer, I want to change, cancel and remove orders on Shopping, not only record them, so that fixing an order never waits for Claude at the PC and never needs anyone to change the database by hand.

- Given a pending cards or tokens component, when I'm a home admin on #/shopping, then I can edit its rows (as `order edit`), add or withdraw an arrival check (as `order checks`), split off rows that will come separately (as `order split`) and cancel it with a reason (as `order cancel`), each previewed and saved as one audited change by me.
- Given a pending product, when I'm on #/shopping, then I can correct its card list, name, format, status and notes, or cancel it with a reason (E6-S08).
- Given a pending cards or product component, when I'm a home admin, then I can mark or unmark it as extra copies (as `order extra-copies`), previewed and saved as one audited change; token components are refused.
- Given an order recorded by mistake, when I remove it with a reason, then the record, its components and its product go, its cards stop counting as on the way, its recorded queue quantities come back (E6-S07's rules) and the deck tables refresh, in one audited change; removal is refused once any part has been received.
- Given an order's record fields (seller, date, notes, sources), when one is wrong, then I can change it on the page at any receipt status (as `order record`).
- Given a preview, when another device saves a change to the inventory first, then mine can't be saved and asks for a new preview.
- Given User1 or anyone outside home, when they open Shopping, then none of these controls is offered and the API refuses them.

Decided (Matt, 2026-10-14): Deck Lab must never rely on direct database changes for any part of the order process: every fix has a page control and a command.

Now: Built 2026-10-15 ([HISTORY.md, Correct order records and pending checks on Shopping](../HISTORY.md#correct-order-records-and-pending-checks-on-shopping-2026-10-15); [Correct pending order rows and additional copies](../HISTORY.md#correct-pending-order-rows-and-additional-copies-on-shopping-2026-10-15); [Split pending shipments](../HISTORY.md#split-pending-shipments-on-shopping-2026-10-15)).

Evidence:
- `decklab/web/shopping-order-edit.js`, `shopping-order-rows.js`, `shopping-order-split.js`: shopOrderEditSheet, shopOrderRowsSheet, shopOrderExtraSheet, shopOrderSplitSheet, shopOrderRemoveSheet
- `decklab/lib/api/shopping_order_changes.py`: preview_order_change, apply_order_change
- `decklab/lib/inventory/order_records.py`: record_order; `order_lifecycle.py`: remove
- `decklab/tests/test_shopping_order_changes.py`: test_stale_preview_and_transaction_race_cannot_overwrite_newer_corrections, test_members_are_refused_on_both_listeners_before_inventory_or_token_lookup
- `decklab/tests/test_order_lifecycle.py`: test_removal_refuses_any_received_part_owned_intact_or_shared_product

**E6-S25** · Claude Code · should · S · built

As Claude Code splitting a pending order for a partial shipment, I want a part split off a component marked as extra copies of owned printings to keep that mark, so that the split doesn't bring back the pool warning that blocks every deck-table refresh and receipt.

- Given a pending cards component marked as extra copies, when order split moves rows into a new component, then the new component id is added to the mark in the same change and the preview says so.
- Given a marked product component is split, when the pool is read, then it doesn't warn that every card is already in the collection.
- Given both parts are marked, when order extra-copies --undo runs on either part, then only that part loses the mark.

Evidence of the gap (TODO audit, 2026-10-29): split_order never reads rules.extra_copies (grep finds the mark only in add_order and order.extra_copies); order_merge.py carries it; HISTORY lists it as a known low issue; AGENTS.md tells the operator to re-mark by hand.

Built (2026-10-29): `split_order` copies the source part's mark to the new part with `rules.with_extra_copies`, as `order merge` does, and its summary (CLI preview, `--dry-run`, Shopping's split preview) says so; `--undo` on either part removes only that part's mark. Products can't be split, so the product case is that refusal with the mark kept. AGENTS.md, the README and the CLI help were updated. Tests: `decklab/tests/test_inventory_orders.py`, `test_shopping_order_split.py`, `test_shopping_order_split_ui.py`. See [HISTORY.md](../HISTORY.md#a-split-keeps-the-extra-copies-mark-2026-10-29-e6-s25).

**E6-S26** · Matt · should · S · built

As Matt, having just recorded a delivery, I want 'Where these go' to say which decks now have every Planned card here and which still wait, with a Packing plan link, so that I go straight from unpacking to building.

- Given a receipt that supplies a deck's last missing Planned cards, when it is applied, then that deck's panel says 'Ready to build' with a link to #/assembly?deck=<id>.
- Given a deck still short after the receipt, then its panel says 'Still N to get'.
- Given a viewer without home inventory rights, then no counts are shown.

Evidence of the gap (TODO audit, 2026-10-29): receipt-workflow.js 'Where these go' groups cards by deck and kit only, with no readiness or #/assembly link; arrival-notices.js says only 'N cards for Deck'.

Built (2026-10-29): `POST /api/receipt/apply` returns `readiness` ({deck id: {missing, coming}}, `lib/api/receipts.py` `_readiness`) for the home decks whose tables it refreshed, worked out in the saved snapshot as the deck banner counts them, only for viewers who see home's inventory and that deck, and empty on any failure without failing the receipt. `rcptReadyLine` in `web/receipt-workflow.js` draws Ready to build (a link to `#/assembly?deck=<id>`), Ready once N arrive, or Still N to get under each deck in Where these go. Tests: `decklab/tests/test_receipts_api.py`, `test_receipt_destinations_ui.py`. Arrival-notice wording and preselecting several decks remain ideas, not criteria. See [HISTORY.md](../HISTORY.md#ready-to-build-after-a-receipt-2026-10-29-e6-s26).

First slice (TODO audit, 2026-10-29): Have the receipt apply answer include each 'Where these go' deck's post-receipt Planned missing count from the refreshed tables, and draw the readiness word and Packing plan link in web/receipt-workflow.js rcptWhereTheyGo. Fixture tests: completed deck, short deck, no-inventory viewer. Arrival-notice wording and multi-deck preselect later.

**E6-S27** · Matt · should · M · built

As Matt recording a delivery that has both playable cards and token cards, I want to confirm it with far fewer steps, so that recording an ordinary arrival isn't a long list of blockers.

- Given a delivery whose parts all arrived as recorded, when I choose "Everything arrived as ordered", then every part is selected and every card ticked in one step, with one confirmation, not one per part.
- Given token rows whose back the order recorded, or that were ordered as single-sided, when they're ticked, then they need no separate back confirmation; only rows the order flagged as unverified, or whose back is genuinely unknown, ask, and one "Backs are as recorded / blank" action answers all of them.
- Given a part's arrival checks, when I tick them, then one "All checks done" per part ticks them all, and the remaining blockers are listed once per part, not once per row.
- Given any of these shortcuts, then the receipt still sends the same `verified` components and rows, and the server's rules (tokens need verification, exact pairing, no guessed condition or language) are unchanged.

Evidence of the gap (Matt, 2026-10-29): `decklab/web/receipt-workflow.js` rcptClientBlockers lists a blocker for each unselected part, each part with no ticked card, each ticked token row whose back is open, and each unticked check. `decklab/web/receipts.js` rcptBackOpen treats every blank back without a `single-sided verified` note as open, so every ordinary single-sided token blocks; Tick all works one part at a time, each with its own confirmation (rcptTickAll).

Built (2026-10-29): `web/receipt-bulk.js` adds **Everything arrived as ordered**, a token part's **Backs as recorded or blank** (writing `single-sided verified` only on the rows left ticked; unconfirmed pairings still ask one by one) and **All checks done** for a part with two or more checks, each behind one confirmation; blockers are grouped per part. The mixed fixture delivery reaches Preview in 3 actions instead of 13, with the same request body as by hand; the server is unchanged. Tests: `decklab/tests/test_receipt_bulk_ui.py`. See [HISTORY.md](../HISTORY.md#fewer-steps-for-a-delivery-that-came-as-ordered-2026-10-29-e6-s27).

**E6-S28** · Matt · could · S · built

As Matt, having just bought a shop's basket, I want to open Record an order already filled in from it, so that I don't retype the cards, pick each printing and tick each queue row again.

- Given a basket or a plan shop on Shopping, when a home admin with order rights chooses "Record this order…", then the Record an order sheet opens with the shop as seller, today's date, and the basket's ready rows as cards at the copies it counts, each with the snapshot listing's set, number and finish; no price is carried.
- Given the seeded sheet, when it opens, then the matching queue rows are ticked as fulfilled at no more than the basket's copies, add-ons start out of the order, and it says the printings came from the snapshot and need checking; its preview and audited save are unchanged.
- Given User1, a member, or baskets older than the current queue, when Baskets shows, then the button doesn't.

Gap: Baskets and the plan (E5-S27) offer only Copy this shop's list (E5-S24), and the order sheet (E6-S02) opens empty; nothing passes a basket to it. From the product review of 2026-11-10, compared with TCGplayer's Cart Optimizer and Deck Lotus's cart hand-off. Needs Matt's decision: E5-S27 says nothing in Baskets records an order, so he must agree to a hand-off to the reviewed sheet.

First slice: client only: an optional seed for `shopOrderSheet` in `decklab/web/shopping-orders.js`, and a seed builder with the button in `decklab/web/shopping-baskets.js` and `decklab/web/shopping-plan.js`.

Built (2026-11-11; Matt approved OPEN feature defaults): current Baskets and recommended plan shops open Record this order with seller/today and exact counted snapshot printings, using each shop's cheapest-first stock prefix and merged physical printing counts. The sheet explicitly asks to check those printings against the actual order; condition/language/notes stay blank, no prices or market targets transfer, and add-ons start excluded. Matching queue fulfilment counts are ticked; normal printing edits, preview and token-bound save remain unchanged. Current source membership, person, route, connected control and original queue revision are rechecked; uncertain/private/stale handoffs refuse locally.157 broad checks pass (16 guarded DB skips), seven new interaction checks pass, and38 latest order/UI checks pass (16 skips; overlap). No actual order, purchase or vendor request was made.

**E6-S29** · Matt · should · M · built

As Matt recording an order with a sealed product, I want the product's always-included bonus card on its list, so that decks show it as on the way and I don't buy it again as a single.

- Given a product MTGJSON lists with a fixed bonus card (a set file's `sealedProduct[].contents.card` beside its `contents.deck`), when I fill its list from the published list (`order add --product … --from-mtgjson FILE`, `product add`, or Shopping's Record an order), then the deck's cards and the bonus card are filled in, the bonus card in an `extras` section at MTGJSON's stated finish, with "Include its bonus card" ticked by default.
- Given an `extras` row, then it's the collection's only: it counts as on the way for decks needing that printing ("1 on the way (<product>)"), is added to the collection at receipt with condition and language blank, and is never a line of the product's deck pages.
- Given an `extras` row, when the order is saved, then its component gets the arrival check "Confirm <card> was in the box"; a box that held another card is corrected with `product edit` before receipt.
- Given a hand-written product list holding a published deck's printings but not its fixed bonus card, when it's previewed, then it warns and offers to add it; the save is never refused.
- Given a product MTGJSON lists with no fixed bonus card, then nothing is said.
- Given random contents (a `pack`, such as a `bonus-*` sheet or a Commander deck's Collector Booster sample pack, `sealed`, or `variable`), when the preview shows, then they're named as random and never added.

Decided (Matt, 2026-11-10): Deck Lab may fetch MTGJSON's set files and cache them (a week), but only while making a preview, never on a page load or a write; "Include its bonus card" starts ticked, the arrival check being the backstop, as no Wizards source says a bonus card is guaranteed; a drop MTGJSON lists with no bonus card gets no warning.

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#a-sealed-products-bonus-card-on-its-list-2026-11-10-e6-s29)). From the bonus-card investigation of 2026-11-10: in `SLD.json.gz` each Stardew Valley drop (and its foil edition) has exactly one `contents.card`, SLD 7188, 7189 or 7190; 526 of 798 Secret Lair products with a deck have none. Already-received products aren't backfilled.

Evidence:
- `decklab/lib/sealed.py`: extract, contents, product_list, missing_cards, missing_bonus, with_bonus, check_text
- `decklab/lib/inventory/rules.py`: EXTRAS_SECTION, extras_row, product_reads_as_decks; `decklab/lib/decks/__init__.py`: _product_lines; `decklab/lib/inventory/model.py`: Product.is_deck
- `decklab/lib/precons.py`: PRODUCT_TYPES, deck_list/search/find(products=)
- `decklab/db/inv_orders.py`: order add and product add `--from-mtgjson`, `--no-bonus-cards`, _bonus_notes; `decklab/db/inv_collection.py`: `collection precons --products`
- `decklab/lib/api/precons.py`: product_list_view (GET /api/precons/product); `decklab/lib/api/shopping_orders.py`: _bonus_fix
- `decklab/web/shopping-orders.js`: Fill from a published list, the bonus tick, bonusOffer
- `decklab/tests/test_sealed.py`

<a id="e6-s30"></a>

**E6-S30** · Matt · could · S · built

As the person checking a delivery, I want to find a past order by card or token name, so I can locate its original record without opening orders one by one.

- Given several past orders, when I search for a card or either printed face of a recorded token, then matching orders show the matched item, quantity and component status with a way to open the existing order detail.
- Given a cancelled component, then its match is labelled cancelled. Clearing the search restores the full history, and a search with no matches says so.

Built (2026-11-20): the folded Order history in Shopping filters the loaded records by card or token name. Matches show the recorded quantity and component status with the existing delivery link. The search includes either face of a paired token, announces when no order matches and can be cleared to restore the history. `test_shopping_ui.py` covers delivered and cancelled components, paired tokens and local-only filtering.

---

## E7: Keep the collection accurate

How the inventory stays true to the physical cards. Each space's own people add, fix and remove cards on the Collection page (single cards, an app export, Add a precon) and token cards on the Tokens page; Matt and User1 both edit home's, each member only their own, and Claude does bulk and member upkeep from the PC (`collection merge`, `collection edit` and `collection apply`, `collection add-precon --space`). Repeat imports, sales and trades, and cards held by built decks are all flagged, other decks' out-of-date tables are listed with Update all rather than refreshed automatically, and the nightly `db check` looks for drift.

Open: E7-S32.

**E7-S01** · Matt · must · M · built

As a deck builder sharing one pool, I want to add or fix a single card's printing, finish, quantity, condition, language and notes, so that the collection matches the cards in my hands without help from the PC.

- Given I may edit home's collection, when I add a printing already listed on the Collection page's Card list, then its quantity goes up instead of a second row appearing.
- Given a card's condition or language is unknown, when I save it, then the field stays blank (shown as '?') and is never set to NM or English.
- Given someone saved the collection after I opened it, when I save, then I get 'Load the latest and re-apply my changes', a per-field Yours/Theirs choice or 'Discard my changes', and nothing is overwritten.

Evidence:
- `decklab/web/collection.js`: drawCollectionRows, COL_CONDITIONS
- `decklab/web/collection-cards.js`: colSend, showCollectionConflict
- `decklab/lib/inventory/ops_collection.py`: add
- `decklab/lib/api/collection_edit.py`: save_card
- `decklab/tests/test_collection_ops.py`: test_add_a_listed_printing_adds_to_it_and_blanks_what_differs; `decklab/tests/test_collection_edit.py`: test_a_stale_sha_is_409_with_the_rows_now

**E7-S02** · Space members · should · L · built

As a member with my own collection, I want to bring in a collection app's export instead of typing each card, so that my space's collection is complete without hours of entry.

- Given a ManaBox, Moxfield, Deckbox or collection-columns CSV of up to 4 MB and 20,000 rows, when I preview it on my own space's Collection page, then each row is matched to a Scryfall printing and plain basics are dropped.
- Given rows with problems, when I apply, then they block the import unless I choose to leave them out.
- Given I apply, then the quantities are added in one change and the upload is kept unchanged as one of the space's raw imports.

Decided (Matt, 2026-10-13): the space members may use Deck Lab only occasionally, and mostly on phones if they do, so this is a should; the same import serves home's collection.

Evidence:
- `decklab/lib/api/collection_edit.py`: MAX_IMPORT, MAX_IMPORT_ROWS, _source_rows, read_upload, import_preview, import_apply
- `decklab/lib/inventory/ops_collection.py`: merge
- `decklab/web/collection.js`: openImportSheet, drawImportPreview
- `decklab/tests/test_collection_ops.py`: test_import_merges_and_keeps_the_raw_file; `decklab/tests/test_collection_edit.py`: test_ordinary_basics_are_not_added

**E7-S03** · Space members · could · M · built

As an experienced player with older cards, I want import problems shown grouped by set, with a way to leave out a whole set at once, so that I can fix or skip an old set's rows quickly in a large export.

- Given an export with unmatched rows from several sets, when I preview it, then the problems are grouped under each set name with a count.
- Given a group, when I choose to leave it out, then every row in it is skipped and the rest can be applied.
- Given a 5,000-row export, when I preview it, then the preview finishes and lists the groups before anything is applied.

Now (2026-10-28): the import preview groups source-set problems and offers unchecked whole-group exclusions, explicitly counting valid copies too. Every excluded source row is reviewable. Retained counts use unmerged contributions, so groups sharing a final printing remain independent. Apply sends only the frozen token-bound IDs and keeps unresolved retained problems blocking.

Evidence:
- `decklab/lib/api/collection_import.py`: read_review, review_rows; `collection_edit.py`: import_preview, _selected_import, import_apply; `inventory/ops_collection.py`: durable deliberate-exclusion audit text.
- `decklab/web/collection-import-groups.js`: source-group projection and native review controls, retained/excluded source facts and current-context guards; `collection.js`: small lifecycle/apply hooks and legacy flat fallback.
- `test_collection_import_groups.py`: 16 backend cases, including stale/repeat/profile fences, raw BOM/CRLF preservation, shared final identities and a 5,000-row preview.
- `test_collection_import_groups_ui.py`: 12 cases including exact identities, frozen choices, late permission checks, stale repreview and a 5,000-row render with zero writes. The broader protected UI/source run passed 86 checks; final affected assertions passed.

Browser/device performance and native acceptance remain unverified. Qualifying checks use fixtures with database connections disabled; real PostgreSQL qualification is not claimed. See [HISTORY.md](../HISTORY.md#import-source-groups-review-ui-2026-10-28-e7-s03).

**E7-S04** · Matt · should · S · built

As a deck builder, I want to be warned when an import looks like a file already imported into this space, so that the same cards aren't counted twice.

- Given an upload whose content matches one of the space's raw imports, when I preview it, then the preview says it was already imported, on what date and by whom.
- Given that warning, when I still apply, then it's added (merges stay additive) and the change records that it was a repeat.
- Given `collection merge` of a file already imported, then it warns that the merge is an additive repeat and the change records it.

Now: built 2026-10-15 ([HISTORY.md, Collection import and reduction guards](../HISTORY.md#collection-import-and-reduction-guards-2026-10-15)).

Evidence:
- `decklab/lib/inventory/ops_collection.py`: repeat_imports, merge
- `decklab/lib/api/collection_edit.py`: import_preview, import_apply
- `decklab/web/collection-guards.js`: colRepeatImportWarning
- `decklab/tests/test_collection_edit.py`: test_repeat_preview_is_same_space_exact_bytes_and_metadata_only, test_intentional_repeat_is_additive_and_records_the_repeat_in_the_audit_message
- `decklab/tests/test_collection_ops.py`: test_repeat_imports_match_exact_content_within_one_space_and_guard_the_reviewed_set

**E7-S05** · Matt · must · L · built

As a deck builder who bought a precon at the shop, I want its cards added and its list ready as a built deck in one step, so that I can play it tonight and its cards count as in use.

- Given a paper precon on MTGJSON, when I preview it from the Collection page's More > Add a precon…, then I see its cards as tiles, an editable deck title and its token cards.
- Given I add it, then its cards go into the space's collection (plain basics left out, condition and language blank) and a built deck is made, its table worked out with those cards added, in one change.
- Given a precon with an unmatched card or a list that breaks a new-deck rule, or a title whose deck name is taken, when I preview or add it, then it's refused with the reason and nothing is saved.
- Given Claude on the PC, when it runs `collection add-precon CODE`, then the same cards and deck are made as on the page, and `--dry-run` saves nothing.

Evidence:
- `decklab/web/precon-add.js` (from `collection.js` on 2026-11-05): openPreconSheet, drawPreconPreview
- `decklab/lib/api/precons.py`: precon_preview, add_precon, _precon_refused
- `decklab/db/inv_collection.py`: collection add-precon
- `decklab/tests/test_precons.py`: test_adds_the_cards_and_the_deck_in_one_change, test_refusals_change_nothing
- `decklab/tests/test_precon_cli.py`: test_the_same_deck_as_the_page, test_a_dry_run_previews_the_cards_and_the_deck_and_saves_nothing

**E7-S06** · Matt · could · M · built

As a deck builder, I want a precon's token cards offered for adding when I add the precon, so that its decks' token needs are met without typing each token.

- Given a precon preview lists token cards, when I add it, then I can add them too as token rows marked for checking (printing and back unconfirmed).
- Given I skip them, then the deck page's Tokens part still shows them as not owned.

Evidence:
- `decklab/web/precon-token-choices.js`, `precon-add.js`: explicit per-entry physical quantities/front choices, default unchecked, exact receipts, fresh-preview conflicts and owned controls
- `decklab/lib/precon_tokens.py`, `decklab/lib/api/precons.py`, `decklab/lib/inventory/ops_decks.py`: explicit source counts, unconfirmed separate rows, one atomic precon change
- `decklab/db/inv_collection.py`: add-precon --add-tokens; `decklab/tests/test_precon_tokens.py`, `test_precon_tokens_cli.py`, `test_precon_tokens_ui.py`
- `decklab/tests/test_precon_token_choices.py`, `test_precon_token_choices_api.py`, `test_precon_token_choices_cli.py`, `test_precon_token_choices_pg.py`, `test_precon_token_choices_ui.py`: unknown counts, paired-face choices, zero skips, bound CSV, atomic persistence and UI ownership

Now (2026-10-27): unknown counts remain blank for explicit confirmation; one face is chosen for an ambiguous entry, and zero skips an entry. Users count each physical card once across paired-face source entries. Every positive entry remains a separate row with printing, finish and reverse face unknown, saved with collection/deck as one change. Skipping is still the default; CLI choice files bind the reviewed source hash.

Validation: 200 affected checks passed, including guarded disposable PostgreSQL cases, and twelve synthetic browser width/theme cases passed. Malformed or unchecked names still refuse only the optional batch. No count, pairing or printing is inferred; household data and real-device acceptance were untouched.

**E7-S07** · Matt · must · L · built

As a player who grabs token cards for games, I want to record each physical token or reminder card with its real front and back, details and printing when known, so that Deck Lab can tell me which decks it serves and which tokens we lack.

- Given the Tokens page, when I add a card with Scryfall face names, then unknown details and printings stay blank and the front/back pairing is kept.
- Given a card that matches an existing row, when I add it, then I'm offered 'Add N to that card', and 'Keep it as a separate card' only when either row isn't fully known.
- Given a built or building deck (or, at home, an intact product) makes a token with no owned card, then it's listed under 'Tokens your decks make that you don't have'.

Evidence:
- `decklab/web/tokens.js`: drawTokens, showTokenSameRow, tokMissingPanel
- `decklab/lib/api/tokens.py`: tokens_view
- `decklab/lib/tokens/__init__.py`: gaps
- `decklab/db/inv_tokens.py`: tokens add|edit|remove
- `decklab/tests/test_api_tokens.py`: test_the_same_card_asks_first, test_known_cards_cant_be_kept_apart

**E7-S08** · Matt · could · M · built

As a player packing for a game, I want each token's Tokens line to suggest how many of that token a game usually needs, so that I pack enough markers.

- Given a deck with recorded Forge games, when I open its Tokens part, then each token it makes shows a suggested count: the most of that token on the battlefield at once in a typical game of those runs, labelled as an estimate from Deck Lab's simulations.
- Given a deck with no Forge games, then no count is shown and the line says why.
- Given the suggested count is more than the matching token cards owned, then the line says how many more are needed (information, not a purchase).

Evidence:
- `decklab/lib/tokens/__init__.py`: gaps (needs from Scryfall's all_parts links, with no count)
- `decklab/lib/forge/cardlog.py` (`Game._token`, `add`, `merge_record`, `tokens_less`): each game's peak per side and token name (the most on the battlefield at once, from `DL|zone` moves of ids created from "-"), tallied into the batch record's `"tokens"` as games by peak, capped at `PEAK_CAP`; `decklab/lib/forge/pool_models.py` (`_cards_delta`): the warm pool's per-game parts
- `decklab/tests/test_forge_cardlog_tokens.py`: peaks, sides, what isn't a token, end lines, bad games, the cap, merging and per-game parts, and one real game (`fixtures/forge/cardlog-tokens-s1001.log`)
- `decklab/lib/forge/saved.py` (`_token_tally`, `_pooled_tokens`): a result's tallied batches pooled, the key's shape checked, batches without it (or with an earlier card log's record) counted as "untallied"; `decklab/lib/forge/tokenpeaks.py` (`list_token_peaks`): over a list's saved results with today's card-log engine, each kept by the viewer's `keep`, another engine's games counted as "other_engine_games"
- `decklab/lib/tokens/peaks.py` (`annotate`): logged names matched to needs (name or face, with or without " Token"), peak, "most games at most" (9 in 10 of the games that made one), more than the cards that fit, and why there are none; `decklab/lib/api/token_peaks.py` (`with_peaks`) for deck_view's tokens; `decklab/web/token-peaks.js` (`tokenPeakLine`, `tokenPeaksPart`)
- `decklab/tests/test_token_peaks.py`: pooling and malformed tallies, a list's results, mirrors, keep, today's engine and only another engine's games, matching, shared names, the opponent's, emblems and Copy, the cap, why there are none, the page pieces, and the deck page's privacy (a hidden matchup adds nothing; a member gets no Tokens part)

Built (2026-10-29, slices 1 and 2; [HISTORY.md](../HISTORY.md#suggested-token-counts-on-the-deck-page-2026-10-29-e7-s08-slice-2)): every batch played with the card log since 2026-10-29 records, per side, how many games each token peaked at 1, 2, 3... on the battlefield, and the deck page's Tokens part pools that over the list's saved matchups whose every side the viewer sees: each of the deck's own tokens says "Estimate from simulated games: Forge games peaked at N; most games at most M (G games of T made one)" and how many more that is than the cards that fit, only to the Tokens part's viewers (the space's inventory readers). Without tallied games the part says why (no saved games, or only games played before the tally). Records saved before 2026-10-29 have no tally, so real counts appear once matchups are played again; no Forge game was run for this. Tokens sharing a name are counted together (Forge logs a name only), and the opponent's tokens, emblems, reminders and Copy get no count.

**E7-S09** · Matt · must · M · built

As someone who has just changed the collection, I want one place listing every deck whose owned-vs-needed table is now out of date, with Update all, so that deck pages and the library stop showing wrong counts without opening each deck.

- Given a Collection page save or import left tables out of date, when it finishes, then the page says how many decks are out of date and links to the Decks page's Tables out of date list.
- Given the list, when I tap Update all, then every table I may change is refreshed with today's prices in one change; decks I can't change are said to wait for whoever plays them.
- Given a deck blocks the refresh (an unknown card, no table, no decklist), then the list names that deck and why and leaves it out of Update all; a space whose pool is incomplete gets a note that its tables wait until it's fixed.
- Given Receive delivery leaves tables it couldn't update, then its note links to the same list.
- Given a space's inventory I may not see, then none of its decks are listed.

Now: built 2026-10-13. Token cards never change a table, so the Tokens page leaves nothing out of date. The list has been checked in page tests, not yet on a phone.

Evidence:
- `decklab/web/library-tables.js`: libTablesPanel, staleTablesNote, tablesLaterNote, TABLES_HREF
- `decklab/lib/api/saving.py`: stale_view, update_tables
- `decklab/lib/inventory/refresh.py`: table_blockers
- `decklab/lib/api/collection_edit.py`: _stale_tables
- `decklab/tests/test_library_ui.py`: test_the_list_names_stale_and_blocked_decks_and_updates_all_in_one_change, test_an_incomplete_collection_holds_its_space_s_tables

**E7-S11** · Matt · should · S · built

As a player who sometimes sells or trades cards, I want to record why copies left the collection, for any reduction, so that the history shows sales and trades and not just disappearing cards.

- Given I remove a whole row on the Card list, when I confirm, then I can give an optional reason (with Sold and Traded as quick picks) that goes into the audit trail.
- Given I lower a quantity, when I save, then I'm asked for the same optional reason.
- Given the save meets a conflict and is retried, then the reason is kept.

Now: built 2026-10-15 ([HISTORY.md, Collection import and reduction guards](../HISTORY.md#collection-import-and-reduction-guards-2026-10-15)).

Evidence:
- `decklab/web/collection-guards.js`: colReasonControl, askCollectionReduction, colReductionReason
- `decklab/lib/api/collection_edit.py`: save_card
- `decklab/tests/test_collection_guards_ui.py`: test_reduction_quick_pick_and_optional_blank_reason
- `decklab/tests/test_collection_reduction_api.py`: test_confirmed_quantity_reduction_keeps_its_optional_audit_reason, test_confirmed_reduction_is_one_audited_change_with_its_reason

**E7-S12** · Matt · should · S · built

As a deck builder sharing one pool, I want to be warned when a card I remove or reduce is held by a built deck or an intact product, so that I don't leave a deck's records claiming a card that's gone.

- Given copies in use in a built deck or an intact product of the same space, when I remove or reduce a card below what's in use, then the sheet names the holders and suggests taking the cards out of the deck (or breaking up the product) first, and nothing is saved until I choose to continue.
- Given I still remove it, when I refresh its table from Tables out of date, then it shows the shortage.

Now: built 2026-10-15 ([HISTORY.md, Collection import and reduction guards](../HISTORY.md#collection-import-and-reduction-guards-2026-10-15)). Collection saves still don't refresh tables themselves (E7-S09).

Evidence:
- `decklab/lib/api/collection_guards.py`: reduction_warnings
- `decklab/lib/api/collection_edit.py`: _reduction_guard, save_card
- `decklab/web/collection-guards.js`: askCollectionReduction
- `decklab/tests/test_collection_reduction_api.py`: test_reduction_warns_with_holders_and_writes_nothing
- `decklab/tests/test_collection_guards_ui.py`: test_in_use_warning_names_decks_and_requires_an_explicit_override

**E7-S13** · User1 · must · M · built

As a player who shares the pool, I want to see which cards are free in storage and which are in decks, so that I can pick cards for my decks without asking Matt.

- Given I may see home's inventory, when I open the Collection page's Find cards, then each tile reads like '3 owned · 2 free' or 'all in decks'.
- Given the availability filter 'Free now', then only cards with free copies show.
- Given I'm one of home's people, then I can also change home's collection.
- Given someone views a collection that isn't their own space's (only once its owner has made it public), then it's read-only, without edit controls; a deck they can't see that holds cards is named only as "one of the home decks", and home's orders, receipts and Build decks stay refused.

Now: User1's edit rights in home's collection built 2026-10-18 ([HISTORY.md, Collections and tokens are seen only in their own space](../HISTORY.md#collections-and-tokens-are-seen-only-in-their-own-space-2026-10-18)).

Evidence:
- `decklab/web/collection.js`: colCountWords, COL_AVAILABILITY, colHead
- `decklab/lib/api/collection.py`: editable, collection_view
- `decklab/lib/permissions.py`: sees_inventory, SPACE_ACTIONS
- `decklab/tests/test_collection_assembly.py`: test_owned_free_held_and_incoming_are_distinct, test_availability_filters
- `decklab/tests/test_public_collection_games.py`: test_public_collection_is_read_only_for_admins_and_members, test_home_public_collection_keeps_records_private_and_holders_anonymous

**E7-S15** · Matt · could · M · built

As a person filing new cards, I want after an import or merge a list of which new cards a deck is waiting for and which go to storage, so that I sleeve them into the right deck straight away.

- Given an import or a precon added, when it's applied, then a 'Where these go' list groups the new cards by the deck waiting for them, and the rest under storage.
- Given Receive delivery, then the same grouping shows after an arrival.

Built ordinary-import slice (2026-10-28): a successful Collection CSV import now offers Where these go, grouped by waiting own-space deck and storage. Exact positive printing deltas come from the locked merge after exclusions; the exact committed snapshot supplies one pool. Existing free copies are consumed globally before allocating new copies, so each added copy is assigned at most once. Physical holds, Assembled/stand-ins and incoming copies remain distinct; Considering is outside deck demand.

The response is informational. Invalid, incomplete or oversized calculations say Destination unknown without failing a saved import or inferring storage. Only the initiating profile/space receives the one-use frozen notice; detached, closed, route/profile and late-answer guards preserve it. First paint is capped at 100 printing lines across groups, with bounded Show more.

Built precon handoff (2026-10-28): the locked `precon.add` can opt into exact added-printing facts and proof of its newly created deck. Advice uses the exact committed snapshot, supplies that deck's proved new physical holdings first, and allocates remaining copies with the shared prior-stock/new-copy ledger. Missing or inconsistent proof/holdings gives unknown advice without failing the saved cards/deck. The existing saved-deck box keeps the frozen profile/space-bound guide, original navigation, warnings and token count; tokens never enter playable-card destinations. CLI precon defaults and output stay unchanged.

Precon evidence: `inventory/ops_decks.py`, `api/precons.py`, the shared filing helpers and `editor-deckpage.js`; 14 new backend and nine new UI cases. Root's protected integration passed 172 tests without skips, including ordinary filing, precon/token consumers and saved-box regressions; root review, Ruff, syntax, diff and length guards pass.

Built explicit single-card Add handoff (2026-10-28): the locked add optionally captures its positive printing delta, including copies merged into a listed row. Its response and advice use the exact committed snapshot. Card-list messages and Find-cards notices reuse the frozen own-profile/space guide; stale original controls and late success/failure callbacks cannot replay an Add or redraw a newer context. Edit, quantity increases through Edit, swaps, reductions and removals gain no addition advice. An explicit add-as-new after a removed-row conflict does. No raw import or extra data write is created, and optional advice failures retain successful saves.

Single-card evidence: `inventory/ops_collection.py`, `api/collection_edit.py`, shared filing helpers and `collection-cards.js`; 11 new backend and 14 new UI cases. Root's protected integration passed 186 tests without skips, including ordinary/precon advice, collection saves, UI ownership/conflicts and reductions. Independent/root review, Ruff, syntax, diff and length guards pass.

Evidence:
- `inventory/ops_collection.py`: opt-in JSON-only added-printing receipts; `api/collection_edit.py`: compatible optional exact-snapshot return and saved-import hook.
- `api/collection_filing.py`, `web/collection-filing.js` and small Collection/loader hooks: bounded own-space allocation and read-only destination panels. No receipt structural extraction or whole Inventory in Summary.extra.
- Root's final protected integration passed 113 tests without skips (23 new backend, 15 new UI, existing collection-edit and group consumers). Additional protected UI/source and nine precon compatibility checks passed. Root review and independent source checks are clear; source-length, Ruff, syntax and diff checks pass.

Built CLI merge handoff (2026-10-28): real merges opt into locked printing facts and use the exact returned snapshot for both stale-table notes and filing advice. An explicit internal CLI path reads only that selected space, without a synthetic profile or actor permissions; web guards/defaults stay unchanged. The bounded console guide groups printing copies by deck/storage, labels unknown and zero-copy results, and counts omitted lines after the 100-line display cap. Advice/format/output failure never changes a successful merge to failure or suggests repeating it. Dry-run, raw bytes, repeat/refusal, attribution and existing exit contracts remain intact.

CLI evidence: `db/inv_collection.py`, explicit `api/collection_filing.after_cli_merge`, 10 new allocator and 14 new CLI fixture cases. Root's protected integration passed 107 tests without skips; after the independent review's closed-stream finding was fixed, the final 14-case CLI module passed. Ruff, diff and length guards pass.

Receive delivery retains its existing grouping. Advice changes no packing, reservations, deck/status or locations. Genuine PostgreSQL and browser/device qualification remain unverified. Member upkeep relayed outside that space still reports counts/completion only. See [HISTORY.md](../HISTORY.md#where-cli-merged-copies-go-2026-10-28-e7-s15).

**E7-S16** · Matt · should · M · built

As an admin, I want the data checked every night for broken rules and stale tables, so that I hear about drift before it misleads a deck page.

- Given the nightly task runs, then `db check` checks, in one snapshot, the accessories, every space's tokens, the orders and queue, the deck tables (stale ones as a warning), the decks' invariants and the export's files round trip, and records the run.
- Given a sub-check failed or the last check is old, then a warning shows at the top of the page to an admin only.
- Given I run `python -m decklab.db check --history`, then I see the recent runs.

Evidence:
- `decklab/db/check.py`: run, history
- `decklab/db/nightly.py`
- `decklab/lib/dbstatus.py`: checks_warning
- `decklab/web/version.js`: databaseMessages
- `decklab/tests/test_db_check.py`: test_a_consistent_database_passes_every_sub_check, test_stale_deck_tables_are_a_warning_not_a_failure

**E7-S17** · Claude Code · must · M · built

As the command-line operator, I want to add cards from a scan, trade or gift as one checked, audited change, so that bulk entry is safe and visible on Activity.

- Given a CSV in the collection's columns, when I run `collection merge FILE [--space S] -m "..."`, then every row and name is checked first and nothing is written if one fails.
- Given it succeeds, then the quantities are added on the identity key, the file is kept as a raw import and the change shows on Activity as Claude's (or the `--actor`'s).
- Given `--dry-run`, then it prints the per-printing additions, the skipped basics and the raw import it would keep, and saves nothing.

Now: `--dry-run` built 2026-10-18 ([HISTORY.md, Non-writing CLI merge, token and deck previews](../HISTORY.md#non-writing-cli-merge-token-and-deck-previews-2026-10-18)).

Evidence:
- `decklab/db/inv_collection.py`: _check_names, read_file, _merge
- `decklab/lib/inventory/ops_collection.py`: merge
- `decklab/tests/test_collection_ops.py`: test_merge_refuses_a_name_that_isnt_scryfalls

**E7-S18** · Matt · could · S · built

As a person filling in old entries, I want to find rows with no condition or language and set several at once, so that the details get recorded in one sitting.

- Given the Card list, when I filter to rows whose condition or language isn't recorded, then only those show.
- Given a filtered set, when I choose one condition and language for the ticked rows, then they're saved in one change.

Now (2026-10-28): native Card list checks select exact printing keys independently of the inspector. A separate selected-row review lists the frozen keys and their facts; the original whole-filter action remains available. Filtering, refreshes and conflicts only narrow a selected batch, with dropped selections disclosed before another save.

Evidence:
- `decklab/web/collection-rows.js`: lab/casual row checks and selected/shown counts; `collection-bulk.js`: one shared selection Set, exact-key review, revision/conflict narrowing, pending guards and focus recovery.
- `decklab/lib/api/collection_edit.py`: the existing bulk_set operation still saves condition/language as one change, preserving Only fill in blanks, quantities and notes.
- `decklab/tests/test_collection_selection_ui.py`: 25 new cases; all 163 focused UI/source checks pass. Root's 41 combined group/selection checks passed with database connections prohibited.

Browser geometry, touch/Safari and household-device acceptance remain unverified. See [HISTORY.md](../HISTORY.md#select-collection-rows-for-details-2026-10-28-e7-s18).

**E7-S21** · Matt · could · L · built

As an owner of built decks in the shared pool, I want to check a built deck's box against its recorded list and note any card that's missing or extra, so that the records stay true to the physical decks after many swaps between games.

- Given a built deck, when I start a box check, then every card of its built list (every section) is shown as a picture tile with a tick, like Build decks.
- Given the check is finished, when a card wasn't found or an extra card was found, then it lists the differences and offers to fix the list or the collection, each as its own change.
- Given a box check is saved, when the deck page is opened, then it shows the date the box was last checked.
- Given a deck not checked for a long time, when the library is shown, then it can be filtered to decks due for a check.

Now (2026-10-27): box reviews, dates, Library filters, the Collection and Editor offers and [correcting the recorded box](../HISTORY.md#correct-the-recorded-box-from-a-box-check-2026-10-27-e7-s21) are built for ordinary home built decks. The correction previews, then saves the observed physical build and the check date as one change; lists, collection, kit and packed token cards stay as written.

Evidence:
- `decklab/lib/decks/boxcheck.py`, `decklab/lib/api/box_check.py`: section- and role-aware differences, exact source receipts, private date-only save through the normal deck write lock
- `decklab/web/assembly-boxcheck.js`, `decklab/web/assembly.js`, `decklab/web/deck-availability.js`: blank local counts, picture ticks, reviewed differences, guarded Save check date and a private historical date note
- `decklab/tests/test_box_check_model.py`, `test_box_check_api.py`, `test_box_check_ui.py`, `test_box_check_pg.py`: model, permissions, stale/uncertain outcomes, unchanged-list/date-only persistence and disposable database checks
- `decklab/lib/api/deck_page.py`, `decklab/web/library-boxchecks.js`, `decklab/web/library.js`: private request-local index dates, strict cutoff/unrecorded filters and historical selected-deck note
- `decklab/tests/test_library_box_check_api.py`, `test_library_boxchecks_ui.py`, `test_library_boxchecks_history_ui.py`: date scope and privacy, malformed/omitted summaries, combined filters, retained input, URL and phone Back behavior
- `decklab/web/box-collection.js`, `assembly-boxcheck.js`, `collection.js`, `collection-cards.js`: one-shot guarded handoff, source-deck/current-row/exact-name checks, explicit printing/finish/total and fresh conflict review through ordinary collection writes
- `decklab/tests/test_box_collection_ui.py`: marker roles, scope/history/ownership guards, blank totals, duplicate-printing refusal, stale source and separate collection-only writes
- `decklab/web/box-editor.js`, `assembly-boxcheck.js`, `editor.js`, `editor-screen.js`, `app.js`: existing-version choice, fresh source/permission checks and memory-only context after normal current/alias draft restoration/rebase, without applying observation values
- `decklab/tests/test_box_editor_ui.py`, `test_box_editor_drafts_ui.py`: source and busy/ownership races, draft preservation, version/route guards, stale-context retirement and unchanged physical/date/packing state
- `decklab/lib/decks/boxrepair.py`, `decklab/lib/api/box_repair.py` (POST /api/deck/box-repair): the observed build as the Assembled snapshot and installed stand-ins, read back exactly before a result-bound save, with freed/held cards, collection shortfalls and packed token cards in the preview
- `decklab/web/box-repair.js`, `assembly-boxcheck.js`: Correct the recorded box in the difference review, Preview corrected box, Save corrected box
- `decklab/tests/test_box_repair_api.py`, `test_box_repair_ui.py`: preview without writes, printings kept, markers dropped, reservations and stale tables, refusals

Now (2026-11-05, Matt's request): the box check is a wide sheet on a desktop, and each card the box holds that the collection owns in two or more printings asks which printing is in the box (a drop-down for one copy, a count per printing otherwise, starting from the deck's Printings in box record). Changed choices are listed in the difference review and saved to the Printings in box line in the same save as the check date, checked as any Printings in box save is; Correct the recorded box doesn't carry them.

- `decklab/lib/api/box_check_printings.py`, `box_check.py`, `assembly.py`: the offers (owned printings, copies other boxes' records leave, this deck's record) and the optional `printings` of POST /api/deck/box-check
- `decklab/web/box-check-printings.js`, `assembly-boxcheck.js`, `assembly.css`: the picker, its review summary and receipt, and the wide sheet
- `decklab/tests/test_box_check_printings_api.py`, `test_box_check_printings_ui.py`: offers only for several printings, one save with the date, kept and cleared records, refusals, review, locking and receipt checks

Gap: none against the criteria. Member-space and product box checks are future scope, and real-device and household acceptance is separate. The date and name-only art certify no current contents, printing or finish; a printing chosen in the check is the person's record, as on the deck page.

**E7-S22** · Matt · could · M · built

As a player who sometimes trades cards, I want to record a trade as one event, with the cards that left and the cards that came in, so that the history shows what a card was traded for, not an unrelated removal and a separate addition.

- Given the Collection page, when I record a trade, then I pick the owned cards that left and enter the cards that came in, in the collection's columns.
- Given a trade is saved, when the Activity page shows it, then it is one change set naming both sides and an optional who-with note, with no prices.
- Given cards that left are in a built deck, when the trade is previewed, then it warns which decks lose them.
- Given the trade is saved, when it finishes, then the deck tables are refreshed or the Tables out of date list names each affected deck.

Evidence:
- `decklab/web/collection-guards.js`: colReasonControl (Traded as a removal reason, E7-S11)
- `decklab/web/collection-trade.js`: openTradeSheet, previewTrade, drawTradeReview, saveTrade (the Collection page's Record a trade)
- `decklab/lib/api/collection_trade.py`: preview_trade, save_trade (POST /api/collection/trade/preview and /api/collection/trade: the same `collection.trade`, held copies needing the preview's review token, the tables it would leave out of date)
- `decklab/db/collection_trade.py`, `decklab/lib/inventory/ops_collection.py` (`collection.trade`): `collection trade --out FILE --in FILE [--with T] -m "..."` saves both sides as one change set, its message naming them and the who-with note and its reason "Traded", with no prices; `--dry-run` names the built decks that lose cards and the tables it would leave out of date, a save refuses held copies without `--allow-in-use` and names the tables now out of date
- `decklab/lib/inventory/undo_mixed.py` (`trade_undo`), `decklab/lib/api/activity_mixed_undo.py`, `decklab/web/activity-undo.js`: Activity's whole-trade Undo (GET/POST /api/activity/mixed-undo): a change `collection.trade` saved (its trade reason and its message's trade words, `undo_mixed.trade_change`), previewed with both sides and saved as one new change that removes the cards that came in and restores those that left, under the import Undo's rules, with the deck tables worked out again; `PgInventory.undo_change_words` reads the reason and message
- `decklab/tests/test_collection_trade.py`: the operation on files and PostgreSQL (one change set, no raw import, the row Undo never reverses part of it) and the command's preview, in-use refusal and file checks
- `decklab/tests/test_collection_trade_api.py`, `decklab/tests/test_collection_trade_ui.py`: the page's preview and save, own people only, held copies, stale rows and the sheet
- `decklab/tests/test_inventory_undo_trade.py`, `test_activity_trade_undo_api.py`, `test_activity_trade_undo_ui.py`, `test_inventory_undo_mixed_pg.py`: the whole-trade Undo's preview, exact inverse, later-change and held-card refusals, the trade's reason and words (a `collection apply` with a trade's reason isn't one), own space's people only and the review sheet, also through the real audit trail

Now (2026-10-28): `collection trade` on the PC ([HISTORY.md](../HISTORY.md#record-a-trade-from-the-pc-2026-10-27-e7-s22)), the Collection page's Record a trade ([HISTORY.md](../HISTORY.md#record-a-trade-on-the-collection-page-2026-10-27-e7-s22)) and Activity's [whole-trade Undo](../HISTORY.md#undo-a-whole-trade-2026-10-28-e7-s22) are built.

**E7-S23** · Matt · could · M · built

As a player, I want the tokens a deck's cards make for the opponent listed apart from its own, so that I know which markers to hand across the table.

- Given a deck with a card whose rules text gives the opponent a token, when I open its Tokens part, then that token is listed under its own heading for the opponent.
- Given a token the deck's cards can make for either player, then it's listed with the deck's own and marked as possibly the opponent's.
- Given the library's token line and Build decks' token tiles, then the opponent's tokens are counted separately from the deck's own.

Evidence:
- `decklab/lib/tokens/__init__.py`: the note that some listed tokens appear only for the opponent; all_parts links don't say who gets the token
- `decklab/lib/tokens/sides.py` (`card_side`, `side`): reads each making card's rules text sentence by sentence (the sentences naming the token first, else every sentence that creates a token) and says whether the token lands on the deck's own side, the opponent's ("target opponent creates", "under an opponent's control") or either ("its controller creates", "each player creates"), reading only the subject after a clause's last "and" unless it's a joint "you and target opponent each"; a token several cards make is the deck's own only when every card makes it for the deck
- `decklab/lib/tokens/__init__.py` (`deck_tokens`): each need's `side` (`own`, `opponent` or `either`), `side_from` (the cards that may give it away) and `side_words` ("For your opponent: …" or "Maybe your opponent's: …", always "(approximate)"; None for the deck's own), and the deck printout's line
- `decklab/web/tokens.js` (`tokenNeed`): the words under a need's "Made by" on the deck page's Tokens part, only when it may be the opponent's. Now (2026-11-02): moved to `decklab/web/deck-tokens.js` (E7-S33), in the opened row's body
- `decklab/web/deck.js` (`tokensSection`, `deckTokensChip`): the opponent's tokens under their own "For your opponent (approximate)" heading after the deck's own (an "either" token stays with the deck's own, marked), and left out of the Overview's chip. Now (2026-11-02): `tokensSection` moved to `decklab/web/deck-tokens.js` (E7-S33), and the heading is a closed "For your opponent (N, approximate)" disclosure
- `decklab/lib/tokens/needs.py` (`brief`): the library brief's "opponent", the uncovered tokens only the opponent gets, left out of "none", "differs" and "incoming"; `decklab/web/library.js` (`deckTokens`): their own "For your opponent: …" chip
- `decklab/web/assembly.js` (`assemblyTokenTasks`): Build decks' and the Packing plan's lines for the opponent's tokens after the deck's own, each starting "For your opponent: ", with the same tick ids. Now (2026-11-04): moved to `decklab/web/assembly-tokens.js` as picture tiles under a "For your opponent" heading (E4-S28), the same tick ids
- `decklab/tests/test_token_sides.py`: the classifier's sentences, the needs' sides from test cards added to the fixture index, the printout, the brief counting them apart, and no token part or brief (so no side) for a viewer outside the space; `test_feature_ui_tokens.py`: the deck page's line and heading, the Overview chip, the library chip and the packing lines; `golden_p4.py`'s "opponent-token-defaults"

Now (2026-10-29): built. The classifier, the per-need side, words and deck-page line ([HISTORY.md](../HISTORY.md#whose-side-a-token-lands-on-2026-10-29-e7-s23-slice-1)), then the opponent's heading and the separate counts in the library line and the packing ticks ([HISTORY.md](../HISTORY.md#the-opponents-tokens-counted-apart-2026-10-29-e7-s23-slice-2)).

Known low issues: the side is read from words, so it stays approximate. The Packing plan's Shared tokens panel and Finish building's packed Token cards line still treat an opponent's token like the deck's own (one card packed in its box, to hand across).

**E7-S24** · Matt · could · L · built

As a player, I want our dice and counters recorded and checked against what decks need, so that I know whether we have enough for a game.

- Given the Tokens page, when I record dice or counters (kind, colour or design, quantity), then they're kept as their own owned items, separate from token cards.
- Given a deck whose cards use counters (such as +1/+1, loyalty or poison), when I open its Tokens part, then it lists the counter kinds it needs and whether owned dice or counters cover them.
- Given dice or counters are changed, then no decklist, playable pool or owned-vs-needed table changes.

Evidence:
- `decklab/lib/tokens/counters.py` (`text_kinds`, `card_kinds`, `deck_counters`): the counter kinds and dice a list's cards call for, read from each card's (and face's) rules text, reminder text included: the word or P/T right before "counter(s)" ("a shield counter", "a -1/-1 counter", Scryfall's minus sign too), unless it only counts, points or counters a spell ("another counter", "may counter target spell", "Zack Fair's counters"); {E} as energy; "roll a d20" or "two six-sided dice" as a die; planeswalkers' loyalty, battles' defense and Sagas' lore from the type line; and Scryfall keywords printed without their reminder text (undying +1/+1, persist -1/-1, infect -1/-1 and poison, toxic poison, suspend time, ...). Each kind is grouped as on permanents, on players (poison, energy, experience, rad, ticket) or a die, with the cards that use it and whether only sideboard cards do; approximate, and never a count
- `decklab/lib/tokens/__init__.py` (`deck_tokens`): the result's `counters`, so only viewers who may see the space's inventory get them, as with the deck's tokens; the deck printout's "Counters and dice (approximate)" lines. `lib/api/assembly_ticks.py` leaves them out of the packing plan
- `decklab/web/tokens.js` (`tokenCountersPart`) and `deck.js`: the deck page's Tokens part lists them under "Counters and dice", read-only, also when the list makes no tokens. Now (2026-11-02): moved to `decklab/web/deck-tokens.js` (E7-S33), one closed "Counters and dice: …" disclosure
- `decklab/tests/test_token_counters.py`: the kinds and non-kinds from sentences, types, faces and keywords, a deck's needs from test cards added to the fixture index (order, grouping, sideboard-only, nothing else in the tokens answer changing), the printout, and no token part (so no counters) for a viewer outside the space; `test_feature_ui_tokens.py`: the deck page's list; `golden_p4.py`'s "counter-defaults"
- `decklab/lib/inventory/dice_rules.py`, `ops_dice.py` (`dice.add`, `dice.edit`, `dice.remove`), `pg_dice.py` and migration `0020_dice_counters.sql` (applied 2026-10-31): owned dice and counters as their own per-space inventory part (`dice.csv`, the audited `dice_counter` table), read as none and refused with the migration's name until 0020 is applied; nothing in a decklist, the pool or a table changes (criterion 3)
- `decklab/lib/api/dice.py` (`GET /api/dice`, `POST /api/dice/save`, the token cards' privacy) and `decklab/web/dice.js`: the Tokens page's Dice and counters panel (criterion 1); `lib/tokens/dice_cover.py` and `deck_page._with_dice`: each counter need marked covered, any-kind stands in or not covered, for the Tokens part's readers only (criterion 2); `python -m decklab.db dice list|add|edit|remove` (`db/inv_dice.py`)
- `decklab/tests/test_dice_counters.py`, `test_dice_counters_api.py`, `test_dice_counters_ui.py`; `test_dice_counters_pg.py` (skips without a disposable database)

Decided (Matt, 2026-10-31): the recommended record shape. One row per owned item: die or counter; a die's size (d4, d6, d8, d10, d12, d20 or spindown); a counter's kind (blank: generic); its colour or design (one line); quantity 0-9999; notes. A counter of a named kind covers that kind first; dice and generic counters cover any kind left.

Now (2026-10-31): every criterion is built in source ([HISTORY.md](../HISTORY.md#owned-dice-and-counters-2026-10-31-e7-s24-slice-2)); the read-only slice came first ([2026-10-29](../HISTORY.md#the-counters-and-dice-a-deck-uses-2026-10-29-e7-s24-slice-1)).

Decided (Matt, 2026-10-31): one row per owned item: type (die or counter), die size for dice (d6, d20, spindown), counter kind (+1/+1, poison, loyalty, ...; blank is generic), colour or design, quantity and notes. A counter of a named kind covers that kind first; generic dice and counters cover any kind left. The migration is applied only with Matt's OK.

Now (2026-10-31): migration 0020 was applied on the live database with Matt's OK, so dice and counters can be recorded (the household's list starts empty).


**E7-S25** · Claude Code · should · S · built

As Claude Code, operating for Matt, I want to change one collection row's condition, language, notes or quantity from the command line, so that a fix Matt tells me about at the PC (such as sealed cards being NM) doesn't wait for him to open the Collection page.

- Given `collection edit SET NUMBER FINISH [--space S] [--condition C] [--language L] [--notes T] [--quantity N] --expect SHA -m "..."`, when the row exists and the collection hasn't changed since the listing that printed SHA, then only the given fields change, as one audited change; `""` clears a field.
- Given the collection changed since SHA, when I run it, then nothing is saved and it says to list again.
- Given `--dry-run`, then it prints the row before and after and the decks whose tables would go out of date, and saves nothing.
- Given a quantity change to 0, or a removal, then it needs a non-blank `--reason` (AGENTS.md: ask Matt why before removing sold or traded cards).
- Given an ordinary basic land, or a condition or language the merge rules don't allow, then it's refused with the same rules as the Collection page.
- Given a row in a member's space, then it's changed only when that member asked (directly or through Matt), as for `collection merge --space`.

Evidence:
- `decklab/db/inv_collection.py`: `_edit` (collection.edit / collection.remove, the page's `_text` and `match` checks, `reduction_warnings` as the in-use refusal, `--allow-in-use`), `_list`'s sha on stderr
- `decklab/tests/test_collection_ops.py`: CollectionEditCliTests

Built 2026-10-21. Raised 2026-10-20 when ten sealed Secret Lair lands merged with blank conditions had to be fixed on the page. A reduction below what built decks or intact products hold is refused unless `--allow-in-use` (the page's review step); changing a row's printing or finish stays the page's.

**E7-S26** · Claude Code · should · S · built

As Claude Code, operating for Matt or a space's owner, I want to change or remove many collection rows in one command and one change, so that a fix covering a whole precon or product (such as its cards' condition and language) is one audited change, not one `collection edit` a row.

- Given `collection apply FILE [--space S] --expect SHA -m "..."`, with FILE an edited copy of `collection list`'s output, when the collection hasn't changed since the listing that printed SHA, then every row whose quantity, condition, language or notes differs is changed, and every row at quantity 0 is removed, all as one audited change set.
- Given FILE leaves rows out (cut off, filtered or only a header), then nothing is saved and it says how many are left out, unless `--remove-missing` makes them removals too.
- Given FILE is the listing exactly as printed (Windows line endings or a byte-order mark included), when I run it, then it says there's nothing to change and saves nothing.
- Given a changed field, then it's checked as `collection edit` checks it (the page's text, formula and card checks, NM, LP, MP, HP or DMG, Scryfall's language codes, a quantity from 0 to 9999).
- Given a row whose identity key isn't in the collection, a changed name, a key listed twice or columns that aren't the collection's, then nothing is saved and it says why, pointing new cards to `collection merge`.
- Given removals, then saving needs a non-blank `--reason`; given reductions below what built decks or intact products hold, then saving is refused, listing each, unless `--allow-in-use`.
- Given `--dry-run`, then it prints the counts changed, removed and unchanged, each change and removal, the in-use warnings and the decks whose tables would go out of date, and saves nothing.

Now: built 2026-10-21 ([HISTORY.md, Many collection rows in one change](../HISTORY.md#many-collection-rows-in-one-change-2026-10-21-e7-s26)), after 89 `collection edit`s (89 change sets) set Matt's Hatsune Miku precon cards to NM and `en` that day.

Evidence:
- `decklab/db/inv_collection.py`: `_apply`, `_read_listing`, `_plan` (with `collection edit`'s `_field`, `_matched`, `_listed` and `_save`)
- `decklab/lib/inventory/ops_collection.py`: `apply_rows` (collection.apply: the edits and removals run as collection.edit and collection.remove, in one change)
- `decklab/tests/test_collection_ops.py`: CollectionApplyCliTests, PgCollectionApplyTests

**E7-S27** · Matt · should · S · built

As Matt, who keeps every card not in a deck unsleeved in the storage box, I want to see each collection row's estimated price and sort the Card list by it, most valuable first or cheapest first, so that I can find the expensive cards worth sleeving while they're in storage.

- Given the Card list, then each row shows ~A$ each: Scryfall's USD price of that row's own printing and finish (foil and etched priced as such, not the cheapest printing) converted at the ECB rate, with a note under the list saying it's an estimate, Scryfall's price date and the rate and its date.
- Given I tap the ~A$ each heading, then rows sort most valuable first; a second tap sorts cheapest first; rows Scryfall has no price for show a dash and stay last both ways; the sort is remembered like the other columns'.
- Given a save or an import, then the prices come back with the new rows; given no rate can be had, then the rows still show and the note says why there are no prices.
- Given a phone width, then the price stays a column of the list.

Now: built 2026-10-22 ([HISTORY.md, Prices on the Card list](../HISTORY.md#prices-on-the-card-list-2026-10-22-e7-s27)), after sorting the home collection by value from the PC to choose which storage cards to sleeve. The prices are read-only estimates for a row's copies; there's no collection total (no budget tracking). Which copies are in storage is E7-S28.

Evidence:
- `decklab/lib/api/collection_edit.py`: `_prices` (in `rows_view`, `save_card` and `merge_upload`'s answers)
- `decklab/web/collection.js`: `colPrices`, `colPrice`, `colShownRows`, `colPriceCell`, `drawColPriceNote`
- `decklab/tests/test_collection_edit.py`: test_rows_come_with_prices_of_their_own_printing_and_finish, test_without_a_rate_rows_show_and_say_why_there_are_no_prices
- `decklab/tests/test_collection_prices_ui.py`: test_price_sorts_most_valuable_first_then_reverses_with_unpriced_last, test_a_save_s_prices_replace_the_old_ones, test_a_conflict_s_rows_come_with_their_prices, test_without_prices_the_note_says_why

**E7-S28** · Matt · should · S · built

As Matt, who sleeves the valuable cards in the storage box, I want the Card list to show only the rows with copies in storage, and how many of a row's copies are in decks, so that sorted by price it's the list of storage cards to sleeve.

- Given the Card list, when I tick In storage only, then rows whose every copy is held by a built deck or a product kept intact are hidden; the label counts the rows left.
- Given a row with copies in decks, then under its copies it says "1 in a deck", "2 in decks" or "all in decks", counts only, never which decks.
- Given the decks hold a card in a printing their lists don't name and more than one row could be it, then the copies go to the cheapest rows and the note ends in "?", with a title saying it's a guess to check against the decks.
- Given a basic land row, then it's always listed, since basics in decks aren't tracked, and the note under the list says so while the filter is on.
- Given the decks can't be worked out, then the filter isn't offered and the rows still show.

Now: built 2026-10-22 ([HISTORY.md, In storage only on the Card list](../HISTORY.md#in-storage-only-on-the-card-list-2026-10-22-e7-s28)). On the live home collection 341 held copies were placed, one of them as a guess.

Evidence:
- `decklab/lib/pool.py`: `InUse.printings`, `_count_printings`
- `decklab/lib/api/collection_edit.py`: `_storage`, `_extras`
- `decklab/web/collection.js`: `colStorage`, `colHeld`, `colInStorage`, `colHeldNote`, `drawColRowList`
- `decklab/tests/test_collection_edit.py`: test_storage_counts_give_held_copies_to_named_printings_then_the_cheapest
- `decklab/tests/test_collection_prices_ui.py`: test_in_storage_only_hides_rows_whose_copies_are_all_in_decks, test_in_storage_only_is_offered_only_when_the_decks_could_be_read

**E7-S29** · Matt · should · S · built

As Matt, whose Card list has 91 rows with no condition or language recorded (nearly all English), I want to set a condition and a language on every row the list shows at once, so that I don't open 91 card sheets one at a time.

- Given the Card list with a search or filters (such as Condition or language not recorded), when I choose Set condition & language…, then the sheet acts on the rows shown, and says how many of how many.
- Given I choose a condition (NM, LP, MP, HP or DMG), a language, or both, then the sheet says what Save will do before I save ("Sets language English on 91 rows and condition NM on 60 rows; 31 already have a condition"); Leave as is leaves that field alone.
- Given Only fill in blanks is ticked (it is to start), then a row that already has that field keeps it; unticked, it's overwritten.
- Given some shown rows' notes say their merged copies had differing conditions or languages, then the sheet says how many, and notes are never changed; nor are quantities or names.
- Given I save, then it's one change in Activity ("edit 91 rows in the home collection"), the list redraws with the new rows, and rows already as asked aren't touched; given the collection changed meanwhile, then nothing is saved, the latest rows show, and the summary is worked out again for them, never for more rows than it was opened on.
- Given a phone width, then the button wraps with the toolbar's filters and the sheet is the shared sheet (full width on a phone); a viewer who can't change the collection doesn't see the button.

Now: built 2026-10-22 ([HISTORY.md, Condition and language on many rows](../HISTORY.md#condition-and-language-on-many-rows-2026-10-22-e7-s29)). The page's counterpart of `collection apply` (E7-S26).

Evidence:
- `decklab/lib/api/collection_edit.py`: `bulk_set`, `_bulk_keys` (POST /api/collection/bulk, one collection.apply)
- `decklab/lib/inventory/ops_collection.py`: `message` (collection.apply's words beforehand)
- `decklab/web/collection-bulk.js`: `colBulkButton`, `colBulkSync`, `colBulkPlan`, `colBulkWords`, `colBulkCleared`, `colBulkBusy`, `openBulkSheet`, `drawBulkSheet`, `saveBulk`
- `decklab/tests/test_collection_edit.py`: BulkTests
- `decklab/tests/test_collection_bulk_ui.py`: test_it_acts_on_the_shown_rows_and_says_what_save_will_do, test_save_posts_the_rows_it_changes_and_shows_the_answer, test_a_condition_and_overwrite_post_every_shown_row_and_lock_the_sheet, test_when_nothing_is_shown_after_a_save_the_search_keeps_the_focus, test_a_refresh_that_clears_a_filter_never_widens_it, test_a_refresh_that_leaves_nothing_shown_says_so, test_a_search_narrows_it_and_read_only_has_no_button, test_a_changed_collection_shows_the_latest_and_saves_nothing
- Not checked in a browser at a phone width: the button and sheet use the shared toolbar and sheet, which wrap and fill a phone's width

**E7-S30** · User5 · should · S · built

As User5, a member with my own space, I want to download my collection from the Collection page, so that my cards are mine to take to another app or keep as a backup.

- Given my own space's Collection page, when I choose Download (in its More menu), then I get a CSV in the collection's columns (name, set, collector_number, finish, quantity, condition, language, notes), sorted by set and collector number, named after the space and the date.
- Given a viewer who may not see that space's collection, then there's no Download and the request answers as the collection page does ("That collection isn't public.").
- Given the file, when it's imported back through the Collection page's import, then it reads as the collection columns.

Now: built 2026-10-25 ([HISTORY.md, Download a collection](../HISTORY.md#download-a-collection-2026-10-25-e7-s30)). Raised by the 2026-10-24 usage review, when export was command-line only.

Evidence:
- `decklab/lib/api/collection_edit.py`: `download_view` (GET /api/collection/download, guard.require_sees_inventory)
- `decklab/web/collection.js`: `downloadCollection`, `colHead` (More's Download collection (CSV))
- `decklab/tests/test_collection_edit.py`: DownloadTests
- `decklab/tests/test_inventory_privacy.py`: test_another_spaces_collection_and_tokens_answer_as_a_missing_space
- `decklab/tests/test_accounts_ui.py`: test_download_saves_the_spaces_collection_for_whoever_sees_it
- Not checked in a browser or on a phone: saving a Blob through a link's `download` is how the deck page's Download decklist already works

**E7-S31** · Matt · could · M · built

As Matt, who keeps some products intact in their own box, I want an intact product to say which token cards it packs, as a built deck's Token cards line does, so that other decks don't count those cards as free and the product isn't told it has none.

- Given an owned product kept intact, when I choose its packed token cards (on its deck page, or `product set-tokens` on the PC), then they're saved with its sleeves and deck box as one change, and the space's other decks count them as in use.
- Given a product with packed token cards, when it's broken up, then they're freed in the same change, as its sleeves and deck box are.
- Given the Tokens page's Plan packed token cards, then intact products are planned with the built decks, each deck of a product getting its tokens from the product's cards.
- Given a product with no packed token cards, then the too-few warning still counts it as wanting one card of each row it uses, as now.

Evidence:
- `decklab/db/migrations/0014_product_token_cards.sql`, `decklab/lib/inventory/ops_products.py`, `decklab/db/product_tokens.py`: a guarded product record, legacy status readers and atomic clearing on break-up
- `decklab/lib/tokens/products.py`, `plan_products.py`, `reserve.py`, `optimise.py`: actual producer relation, separate subdeck demands sharing physical capacity, one product record and conservative fixed fallback
- `decklab/lib/inventory/ops_token_plan.py`, `decklab/lib/api/token_plan.py`, `decklab/web/token-plan.js`: one reviewed mixed plan, all changed permissions and original receipts checked before any writes
- `decklab/lib/api/product_tokens.py`, `deck_page.py`, `decklab/web/product-tokens.js`: home-only picker shared across generated product deck routes; no product record or status receipt through public collection/deck access
- `decklab/tests/test_product_tokens.py`, `test_product_tokens_api.py`, `test_product_tokens_cli.py`, `test_product_tokens_pg.py`, `test_product_token_reservations.py`, `test_product_tokens_ui.py`
- `decklab/tests/test_product_token_planning.py`, `test_token_plan_mixed.py`, `test_token_plan_mixed_pg.py`, `test_product_token_plan_ui.py`: physical quantities, product membership, atomic mixed writes, permissions, races, scoped UI and uncertain outcomes

Now (2026-10-27): manual records and automatic mixed planning are implemented. Each actual product subdeck has its own demand, with one physical capacity and one saved record for the box. Products whose complete token needs cannot be calculated, or with no detected needs, retain their records; blank still means unknown packing. Break-up clears the record with kit. Migration 0014 and activation have not been performed on the live database or server.

Validation includes 296 affected checks and twelve synthetic Chromium width/theme cases with one guarded fixture mixed save. Household data, actual devices and Forge were not used.

**E7-S32** · Matt · could · L · partial

Awaiting: phone

As a person adding a stack of new cards, I want to scan them with my phone's camera into the collection, so that I don't need another app's export to add cards.

- Given the Collection page on a phone, when Scan cards is chosen, then each card held to the camera is recognised with its set and collector number, and added to a pending list.
- Given the pending list, when it is reviewed, then each row can be corrected (printing, finish, condition) before Add saves them all as one change, as an import does.
- Given a card the scanner can't read, when it fails, then the row can be typed in by name.
- Given a loose stack, when the player presents each card to a live phone camera or webcam, then a stationary card counts once and the player can present another identical copy after clearing the guide.
- Given a photo or flatbed scan of a regular grid, when the player selects occupied slots, then each selected slot is cropped from the original and follows the same printing review.
- Given already-cropped scanner files, selecting up to 100 together lets the player review one physical card per file.
- Given a successful scan import, then the player sees the saved physical copies per hour including time spent reviewing the batch.

Decided (Matt, 2026-10-27): added from the comparison with ManaBox, Dragon Shield and Delver Lens. Scanning in ManaBox and importing (E7-S02) remains the route until this is built.

Now: the Scan cards sheet is built (2026-10-29, [HISTORY.md](../HISTORY.md#scan-cards-on-the-collection-page-2026-10-29-e7-s32)): the Collection page's More, **Scan cards…**, takes photos with the phone's camera (the file input's `capture`), shrinks each to 2000 px and sends it to `POST /api/collection/scan`, which reads it on the PC (the spike's `scan.ocr`/`scan.propose`, 2026-10-28, [scanning-spike.md](scanning-spike.md)) and answers proposed printings without writing anything, for the space's own people only. A card read with both its name and the bottom line's set code and number joins the pending list (other printings offered instead); when only the name or only the bottom line is read, or reprints share the number read and no set code settles it, the visitor chooses the printing; when nothing is read, they type the name. Review hands the list, with copies, finish and condition, to the import preview, so it's added as one change with its raw import; until it's imported, **Back to the scanned list** reopens the sheet with the same pending cards to fix a problem the preview found (or after a failed preview).

Since 2026-10-29 ([HISTORY.md](../HISTORY.md#scan-cards-printing-and-language-on-the-pending-list-2026-10-29-e7-s32)) each pending card has its own printing and language: a choice of the printings the scan proposed for that card's name (or the typed name's; another card's proposals never become its choices), each with the copies of that printing and finish, with **Other printings…** opening the shared printing picker (`pickPrinting`, GET /api/cards/printings, which counts the visitor's own space's copies, the space scanned into) for the card's others, and a language choice of Scryfall's codes, starting as the language read off the card and otherwise **Not recorded** (blank, never assumed English). A change of printing keeps the finish when the printing has it (the scan's answer now gives each proposal's `finishes`); a change that makes two pending cards the same printing, finish, condition and language joins them. Both go to the import preview in the CSV, and **Back to the scanned list** keeps them with each card's choices.

Since 2026-10-31 ([HISTORY.md](../HISTORY.md#scan-token-cards-on-the-tokens-page-2026-10-31-e7-s32-slice)) token cards scan onto the Tokens page: its More, **Scan token cards…**, for the space's own people, sends each photo to `POST /api/tokens/scan`, which proposes token, emblem and reminder faces (`scan.propose_tokens`: a printing only when the bottom line read one, `t` + the code read first, nothing proposed for the back) without writing anything. The pending list keeps each card's back blank until chosen, a printing only when read or chosen, details and finish blank, and Add sends it to `POST /api/tokens/scan/add` as one `tokens.add_many` change, never merging into a listed row.

Evidence:
- `decklab/lib/scan.py`: read_lines, propose, windows_ocr, tesseract_ocr, ocr, main
- `decklab/lib/api/collection_scan.py`: scan_photo (POST /api/collection/scan), OCR (the injectable engine), _photo, _read_photo
- `decklab/web/collection-scan.js`: openScanSheet, colScanShrink, scanPhoto, drawScanResult, findScanName, addScanCard, colScanJoin, colScanSetPrinting, colScanOther, colScanPrinting, drawScanPending, colScanCsv, reviewScan, colScanBack; `decklab/web/collection.js`: colHead's Scan cards, previewImport, drawImportPreview; `decklab/web/collection-import-groups.js`: drawImportGroupOutcome
- `decklab/tests/test_collection_scan_api.py`: test_a_photo_is_answered_with_its_printing_and_nothing_is_written, test_the_photo_is_kept_only_while_it_is_read, test_only_the_space_s_own_people_may_scan_into_it, test_an_engine_that_cant_read_is_a_plain_sentence_and_no_proposals, test_a_proposal_previews_as_a_collection_columns_import, test_a_pending_card_s_other_printings_count_the_scanning_space_s_own_copies; `decklab/tests/test_collection_scan_ui.py`: test_photos_fill_the_pending_list_and_review_previews_them_as_an_import, test_reprints_sharing_the_number_read_are_chosen_not_guessed, test_a_preview_with_problems_or_failing_goes_back_to_the_scanned_list, test_an_unread_photo_offers_the_name_and_its_printings, test_a_pending_card_s_printing_is_chosen_from_the_scan_s_proposals, test_a_proposal_s_finish_stays_when_the_printing_chosen_has_it, test_other_printings_open_the_shared_printing_picker, test_language_is_as_read_else_not_recorded_and_goes_to_the_preview, test_a_language_change_joining_another_row_adds_its_copies
- `decklab/tests/test_scan.py` (with test_reprints_sharing_the_number_read_are_not_taken_as_certain), `decklab/tests/scan_image.py` (the spike's; a synthetic bottom line, no card scan)
- Token cards: `decklab/lib/scan.py`: propose_tokens; `decklab/lib/api/tokens_scan.py`: scan_token (POST /api/tokens/scan), add_scanned (POST /api/tokens/scan/add); `decklab/lib/tokens/ops.py`: add_many (tokens.add_many); `decklab/web/tokens-scan.js`: openTokenScan, drawTokenScanResult, addTypedToken, tokScanBack, tokScanRows, reviewTokenScan, addTokenScan; `decklab/web/tokens.js`: drawTokens's Scan token cards
- `decklab/tests/test_tokens_scan_api.py`: test_the_face_and_its_printing_read_agree, test_a_printing_without_the_face_read_is_offered_not_taken, test_a_photo_is_answered_with_token_faces_and_nothing_is_written, test_only_the_space_s_own_people_may_scan_its_tokens, test_the_scanned_list_is_added_as_one_change, test_a_card_already_listed_is_kept_as_a_row_of_its_own, test_rows_are_checked_and_nothing_is_saved_when_one_is_wrong, test_two_fully_known_rows_are_refused_naming_the_row; `decklab/tests/test_tokens_scan_ui.py`: test_photos_fill_the_pending_list_and_add_sends_one_change, test_the_back_stays_blank_until_chosen, test_a_changed_list_keeps_the_cards_and_asks_again

The bulk scanning slice (2026-11-20) adds live camera capture and selectable grid slots to Collection, plus elapsed-time reporting through the completed import. Individual photos and manual entry still use the same review flow. [Guide](../README.md#scan-a-stack-or-binder-page) · [Live capture](../web/collection-scan-live.js) · [Grid capture](../web/collection-scan-grid.js) · [Import timing tests](../tests/test_collection_scan_rate_ui.py)

The scan audit (2026-11-22) compares physical counts in the viewer's own space. A built deck uses its saved physical card names across all sections and shows a temporary comparison. A storage section uses loose copies by set, collector number and finish, with hand counts for printed tokens. The report names missing and extra cards and flags skipped photos. Correct the observations in the open sheet. A complete storage scan can save the same dated audit as a hand count (`E8-S28`). [Scan audit guide](../README.md#scan-to-audit-a-deck-or-storage-section)

Gap: Real phone and webcam capture, printed card and token photos, reflection through sleeves and binder pockets, and end-to-end physical throughput await a hands-on check.

Next slice: try 10–20 real photos per household phone, including old cards, foils, sleeves and tokens. Run the [100-card comparison](scanning-spike.md#compare-cards-per-hour) with the physical stack and check exact printing, finish and quantity against the saved copies.

**E7-S33** · Matt · should · S · built

As a player looking at a deck's Cards tab, I want its Tokens part to be short, so that I can see at a glance which tokens need a look without reading a paragraph per token.

- Given every token is ready, when I open the Tokens part, then there's no summary line and no chip on any row; otherwise the summary line names only what needs a look ("1 to check · 1 you don't have"), counting a token whose cards are all packed in other decks as "packed in other decks", as its row says.
- Given a token, then it's one compact row (at least 44px to tap): a small picture, its name with P/T, a chip in the short state words only when it isn't ready (or "Maybe opponent's" for a token either player may get), and on the right a short count ("8 cards", "Packed 4") and Forge's short estimate ("Forge est. ≤4") when there is one.
- Given a row, when I open it, then it shows what the token is, everything that makes it, whose side it may land on, the full state words, the full estimate sentence, the cards to grab, in use and on the way, and the stand-ins with why each differs.
- Given the sideboard-only tokens, the opponent's tokens and the counters and dice, then each is a closed disclosure with its count or kinds ("For your opponent (3, approximate)"; "Counters and dice: +1/+1, Poison", with a chip only for Not covered), and the opponent's rows don't repeat whose they are.
- Given what Scryfall's links and the saved games can't say (copies, unlinked tokens, how needs are worked out, where suggested counts come from or why there are none), then it's one closed "What Deck Lab can't see, and how it works these out" disclosure.
- Given an intact product's deck page, then its whole-product packed record is shown once above the rows and each row shows its card count, never "Packed N": the record covers all the product's decks, so a per-deck count would claim more than this deck holds.

Evidence:
- `decklab/web/deck-tokens.js` (`tokensSection`, `tokenNeedList`, `tokenNeed`, `tokPackedHere`, `tokenCountersPart`, `tokenUnseenPart`, `deckPackedTokens`, with `openPackedTokens` and `mergedTokenCards` moved from `deck.js`): native `<details>` rows, so the words stay on the page for find-in-page and the keyboard; `tokCountWords` now leaves out "ready" and counts a token packed only in other decks apart; "Packed N" is worked out before `mergedTokenCards` joins cards that read the same
- `decklab/web/token-peaks.js` (`tokenPeakShort`; `tokenPeaksPart` without its own disclosure); `decklab/web/deck.css` (`.token-row`, `.deck-tokens-group`)
- `decklab/tests/test_feature_ui_tokens.py` (no ready chip or summary, the compact row, the body's words, the groups, the packed line's folded sleeving words, the short estimate, a merged card's packed count, the summary for a token packed elsewhere), `test_product_tokens_ui.py` (a product's rows: card counts, no "Packed N", its record drawn once), `test_dice_counters_ui.py`, `test_token_peaks.py`, `test_deck_page_ui.py`, `test_web_pages.py`

Now (2026-11-02): built ([HISTORY.md](../HISTORY.md#a-shorter-tokens-part-on-the-cards-tab-2026-11-02-e7-s33)). No API change; the Packing plan, Build decks and the Tokens page keep their words.

**E7-S34** · Matt · could · M · built

As Matt, building from what the household owns, I want the card searches to take mana value ranges and the same typed terms everywhere, so that "mana value 2 or less" is one query in either.

- Given the editor's finder or the Collection page's Find cards, when I type `mv<=2`, `mv>=5` or `mv=3`, then only cards in that mana value range are listed.
- Given the Collection page's Find cards search, when I type `o:` or `t:` terms, then they filter by rules text and type line as in the editor's finder, and the other words still match name and rules text.
- Given `-o:` or `-t:` in either search, when it runs, then cards matching that term are left out.
- Given a term neither search knows, when it runs, then both give the same sentence listing the known terms.

Built 2026-11-11: editor and Collection share `api/card_terms.py` for rules/type terms, negation and mana-value comparisons. It preserves aliases, quoted/open/phone phrases, multiface type/rules and self-name substitution. Ordinary words keep the editor's name matching versus Collection's name/rules semantics; existing colour identity/free/incoming/location controls are unchanged. Typed mv=7 means exactly7, while the old dropdown7 still means7+. Both endpoints use the same known-term diagnostic and refuse hidden collections before parsing; invalid terms don't load a pool or write anything.

Evidence: 11 new parser/endpoint/privacy/UI checks and95 isolated search checks pass. The broad356 run passed355 with only a concurrent play-delete script-inventory update outstanding in another feature; that integration is checked at the stable batch. Existing editor helper names remain compatibility aliases. Keyword/power/rarity/set terms, OR and new filter chips remain excluded as designed. From the product review of 2026-11-10, compared with Archidekt, Scryfall and Moxfield search.

**E7-S35** · Matt · could · M · built

As Matt, scanning a stack of new cards, I want to set a condition, language and finish once for the cards that follow and to park unsure scans, so that no card is dropped or guessed.

- Given the Scan cards sheet, when I set Keep for the next cards (condition, language, finish), then each card added afterwards starts with those values, a language read off the card wins over the kept one, and a kept finish applies only to a printing that has it.
- Given no kept values, or the sheet reopened, when a card is scanned, then its condition is blank and its language only what the card showed, as now.
- Given a scan Deck Lab isn't sure of, when I take the next photo, then the unsure one stays in a Check these list with its proposals.
- Given the Check these list isn't empty, when I choose Review, then it's refused or warns, and no unresolved card reaches the import preview.

Built 2026-11-11: Scan cards keeps condition/language/finish only after explicit Keep for the next cards, within that sheet. Existing pending cards stay unchanged, a read language wins and a kept finish needs printing support. Unsure proposals remain in Check these until chosen, found by name or explicitly skipped; Review refuses unresolved entries. The list is capped at 50 metadata-only entries and keeps no photo/raw OCR. Reopening (including Back from import) resets kept settings while preserving resolved facts. Old/hidden/detached/profile/route/overlay controls cannot apply defaults or add cards.

Evidence: 27 current interaction checks and the broader 95 scan/API/token/layout/web checks pass (overlap); Ruff, Node syntax and source guards pass. The ordinary reviewed one-change import path and backend/token scan are unchanged. Actual card-photo acceptance remains with E7-S32. From the product review of 2026-11-10.

**E7-S36** · Matt · could · M · built

As Matt, before a trade at shop night, I want a Spares list of the copies no deck in our space holds or still wants, so that I don't trade away a card a planned deck needs.

- Given the Collection page, when I choose Spare, then each card shows its copies left after those built decks and intact products hold and those the space's building and idea decks' Planned lists still want (trial decks left out), with a reason such as "4 owned, 1 in a built deck, 1 wanted by an idea deck: 2 spare".
- Given the Spare list, when I choose Copy list, then proven allocations use `N Name (SET) number` and finish markers, without prices/values/totals. Unknown physical printing assignments stay name/quantity-only with an explicit check-the-cards note; no printing is guessed.
- Given a viewer who may not see the space's inventory, when they ask for it, then the answer is "That collection isn't public.", and a reason names no deck the viewer can't see.

Built 2026-11-11: Find cards' Spare filter subtracts built/intact holds, every non-trial building/idea Planned list and Considering, and protects one total copy of each viewer-owned wishlist name without double-counting. Incoming and basics are excluded. Copy covers all matching pages, uses proven printing/finish allocations and explicit name-only uncertainty otherwise. Incomplete/stale protected sources withhold the spare claim. Only actual same-space viewers/scripts calculate spares: Public collection outsiders get fixed unavailable output before pool/private-plan/wishlist reads, invariant under hidden plan changes. No holds, inventory or trade state changes.

Evidence:104 latest focused/integration,327 earlier broad and16 new counting/API/UI tests pass (overlapping groups), plus Ruff/Node/source checks. Coverage includes same-space privacy, unknown physical assignments, filter pagination/copy/fallback and conservation-based single-printing proof. Cross-member offers/matches remain excluded because they change privacy boundaries. From the product review of 2026-11-10, compared with Deckbox, Dex and ManaArchive.

**E7-S37** · Matt · could · L · built

As Matt, lending cards to family and friends, I want Deck Lab to record copies lent out and their return, so that a lent card doesn't look free.

- Given free copies of a card, when I lend some to a named borrower (free text) with a date, then it's one audited change, and lending more than the free copies is refused.
- Given an open loan, when a deck's owned-vs-needed table or the pool is worked out, then the lent copies aren't free, and the table's Notes say "1 lent out".
- Given an open loan, when I record its return, then it's one audited change, the copies are free again, and the decks whose tables are now out of date are named.
- Given anyone who can't see the space's inventory, when they read any page, warning or refusal, then no loan or borrower appears, and a loan never adds cards to another space.

Gap: nothing records a loan, so `decklab/lib/pool.py` counts lent loose copies as free; a storage location (E8-S22) doesn't reduce them, and a trade (E7-S22) removes ownership. A lent built deck's mark is a later slice. No due dates or reminders. Needs Matt's decision: whether the household lends cards often enough to keep such records. From the product review of 2026-11-10, compared with OpenMTG.

First slice: a `card_loan` migration with its `UNDO_MIGRATION` entry, a new `decklab/lib/inventory/ops_loans.py`, `python -m decklab.db collection lend|return|loans`, and open loans as one more holder in `decklab/lib/pool.py` with the table's "lent out" label.

Built (2026-11-11): Collection More → Loans and collection lend/return/loans record exact-printing, dated loose-card batches and audited whole returns, with private borrower/notes. Ownership stays in the collection. Lend capacity uses proven physical/intact holds and conservative unlocated-printing bounds, never incoming or guessed allocations. Open loans reduce pool/table/Spares/arrival availability; fresh-operation guards also protect against collection reductions and new built/recorded holders consuming lent supply. Checks stay within touched spaces, so another member's damaged loans cannot block a home change. Private API details remain actual-space-only even for Public inventory; ordinary table/download/Activity projections omit borrower fields, and noninventory public-deck output is invariant. Migration0024 has audit/rollback and optional old-schema refusal plus export/member/check parity.381 broad,158 parity and111 final integration checks pass (overlap;14/2/1 guarded DB skips), with guarded PG transaction/rollback coverage for CI. No live migration, loan, collection or borrower record was made; built-deck lending/basic allocations/due dates/reminders are outside this loose-card story.

**E7-S38** · Matt · could · L · built

As Matt, importing or receiving copies of one printing that differ, I want the row's note to say how the copies differ, so that what a receipt's checks or an export recorded isn't lost.

- Given copies of one printing with different or partly unknown conditions or languages, when they're merged by an import, `collection merge` or a receipt, then the field stays blank and the row's note gives the counts, such as "Copies: 2 NM, 1 not recorded".
- Given a ManaBox export marking copies Misprint or Altered, or a Deckbox export marking them Signed, when it's imported, then the row's note says so ("1 signed").
- Given rows carrying the older general note, when the Set condition & language sheet counts merged rows, then old and new notes both count.
- Given these merges, when the row is saved, then the identity key, the eight CSV columns and what decks reserve are unchanged.

Gap: `merge_rows` in `decklab/lib/inventory/rules.py` and the import preview in `decklab/lib/api/collection_import.py` write only a general note, and the importers map only condition and language. E7-S02 built the imports, E7-S29 the bulk sheet. Needs Matt's decision: real per-copy sub-rows are the L-sized part, and AGENTS.md says the identity key doesn't separate copies; only the notes slice is proposed. From the product review of 2026-11-10, compared with ManaArchive, Moxfield, CardCastle and Archidekt.

First slice: a counted breakdown replacing the general note in both places, the Misprint, Altered and Signed columns in the importers, and both note prefixes in `decklab/web/collection-bulk.js`.

Built (2026-11-11): counted note breakdowns for mixed or partly unknown condition/language and positive vendor copy marks survive imports, merges, receipts and CSV round trips. Existing row fields override older observations; invalid/stale breakdowns remain unknown/prose. The bulk sheet recognizes old/new notes. The eight columns, printing identity and reservations are unchanged; no per-copy sub-rows were added. Partial splits scale only uniform evidence and otherwise refuse before writes until the actual facts are supplied. Validation includes 360 broad and94 latest focused checks (overlap;31 and5 guarded database skips), receipt remainder/archive conservation, malformed/bounded counts and unchanged import atomicity. No real cards/imports/receipts changed.

**E7-S39** · Matt · should · S · built

As Matt adding a precon I opened, I want its fixed bonus card added too, so that the collection holds every card the box always has.

- Given a precon whose sealed product MTGJSON lists with a fixed bonus card (E6-S29's `sealed.contents`, `decklab/lib/sealed.py`), when Add a precon previews it (the page and `collection add-precon --dry-run`), then the bonus card shows under its own heading, ticked, unticked from the start when the space already has that printing.
- Given it's ticked, when the precon is added, then it's added to the collection in the same change, as the display commander is: never a deck line, condition and language blank, its note "bonus card in <precon>".
- Given the command line and a precon with a bonus card, when it's added without `--dry-run`, then it needs `--bonus-cards include` or `skip`, and refuses without one.
- Given random contents in the box, when the preview shows, then its note names them ("plus a 2-card sample pack (random, not added)") in place of the general RANDOM_NOTE.

Decided (Matt, 2026-11-10): as E6-S29's.

Built 2026-11-10: the page previews fixed bonus cards separately with exact-printing defaults, native checkboxes and a live collection total. Selected cards, their raw import and the new deck are saved in the same existing operation; the bonus cards never enter the deck list. The command line requires `--bonus-cards include|skip` when saving a precon with fixed bonus cards. Page previews and CLI dry runs may fetch the sealed source; saves use the cache, compare its source receipt and check the collection receipt again in the operation. An unavailable/changed source or collection needs fresh review. Random contents are named and never imported.

Evidence: `lib/api/precon_bonus.py`, `lib/api/precons.py`, `db/inv_collection.py`, `web/precon-add.js`; `test_precon_bonus.py` covers a real cached sealed extract, exact defaults and finish, explicit choices, CLI, stale-source/collection refusal, native checkbox ownership/recovery, and rollback after a late deck-create failure. Existing precon/token/import and sealed-reader suites pass. The stable-source `precon-bonus` Chromium matrix passed 6/6 cases at phone/tablet/desktop widths in both themes, including explicit stale-preview recovery and intercepted request receipts (HISTORY's overnight handoff). PostgreSQL and actual household devices were not qualified by this source task. From the bonus-card investigation of 2026-11-10.

**E7-S40** · Matt · could · M · built

As Matt who bought Secret Lair drops, I want to add one from Add a precon as cards only, so that a drop's cards and its bonus card reach the collection without typing the list.

- Given a Secret Lair drop in MTGJSON's deck list, when I search Add a precon, then it's offered, marked as cards only.
- Given a drop, when it's previewed and added, then its cards and its fixed bonus card (E7-S39's tick) are added in one change with no deck made, condition and language blank, the raw import kept, and any trial or table notes as for other precons.
- Given a drop's token cards, then they follow Add its token cards too as for other precons.

Decided (Matt, 2026-11-10): wanted.

Built 2026-11-11: Add a precon and `collection add-precon` offer Secret Lair drops as cards only. The reviewed fixed cards, bonus choices, optional confirmed token rows and raw import are saved by one existing `precon.add` operation, without creating a deck, deck history, tables or a deck-revision change. The preview hides deck-title controls; success is a cards-only receipt with existing filing, table and trial reminders. Source receipts bind product type, normalized base list and bonus content, so a changed source cannot silently change the operation into deck creation. Trial/coverage readers remain deck-only.

Evidence: 14 new API/CLI/Node UI fixtures, 193 core/legacy precon regressions and 101 secondary regressions pass. Disposable-PostgreSQL tests cover one audit set, unchanged deck tables/revisions and late token rollback; they are guarded locally and await CI. `precon-bonus` has 12 synthetic rendered cases for normal precons and drops; final capture waits for the batch's stable source. From the bonus-card investigation of 2026-11-10.

---


**E7-S41** · Matt · should · M · built

As someone with physical cards but no recorded list, I want a small-batch starting path so that I can begin without preparing a spreadsheet or recording everything in one sitting.

- An editable empty Collection offers Start with physical cards before export import, and Card list has the same path. More keeps it available after the first batch.
- The guide offers loose-card photo/manual entry, an unchanged precon shortcut and file import without writing inventory itself. It explains duplicate quantities and small reviewed batches.
- Pending scan/manual cards can be explicitly downloaded as collection CSV, then reopened through Import cards for a fresh preview before one guarded add. Resolve/skip uncertain photos first; photos and OCR text never enter the file.
- The UI warns that closing loses unsaved pending cards, checks download failure without discarding the list, and tells users not to import a downloaded batch they already added. No automatic cross-device draft is claimed.

Built 2026-11-15 with synthetic fixture/browser evidence only. Real camera/foil/sleeve recognition and physical Safari remain unqualified. A server-backed resumable batch with stable batch identity remains a future direction. E7-S32 owns live and grid capture and the real-photo evaluation.


<a id="e7-s42"></a>

**E7-S42** · Matt · should · S · built

As someone looking for a physical card, I want Collection to distinguish a copy lent out from one in a deck box, so I know where to look and how many copies I can use now.

- Given two owned copies with one on loan and none in a deck, then my Collection shows one lent and one free. For a mix of deck, loan and loose copies, the counts reconcile to the owned printing and the free count excludes loans.
- Given a loan and no deck holding the card, then the card viewer and global search count zero decks and still deduct the loan from free copies. Only the space's own people see loan details. Broad collection and search results carry no borrower names or notes. Cards with untracked or uncertain assignments keep those qualifications.

Built (2026-11-20): Card list reserves active loans by exact printing and shows lent, deck and free counts separately. Find cards offers **Lent out**, and storage totals exclude lent copies. The card viewer and global search deduct loans from free copies and count only actual decks as deck matches. Broad results carry quantities only. Fixtures cover mixed holdings, returns, restricted viewers and uncertain printing assignments.

---

## E8: Sleeves, boxes and storage

The physical side of home's shared pool: each built deck and each product kept intact is in one sleeve design and one deck box, every other card sits unsleeved in the storage box, and moving a card between decks means changing its sleeve. Deck Lab records the sleeves, deck boxes and playmats (each Matt's, User1's or shared, and since E8-S26 each member's own, for their own decks) on the Sleeves & boxes page, a built deck's Sleeves and Deck box lines and an intact product's kit, warns when a holder has too few sleeves or a box that is full or too small, and lets one sleeve design sleeve several holders. Choosing a deck's kit needs the right to edit that deck; an owner may make their kit public (read-only), and members never see private kit. Accessory prices are not wanted.

**E8-S01** · Matt · must · M · built

As Matt, who owns several packs of sleeves, deck boxes and a playmat, I want to record each accessory I own once, with its picture, how many sleeves or boxes I have and how many cards a box holds, so that Deck Lab can tell me whether a deck's kit is enough without me counting by hand.

- Given a shop link, when I add a row on #/accessories and press Find picture, then the picture, kind, brand, name and sleeve count are guessed and I can correct them before saving.
- Given a deck box row, when I fill in Holds (sleeved cards), then the capacity is saved; for sleeves and playmats the field isn't offered.
- Given a used-up row, when I set its quantity to 0, then it stays for history; a deck box at 0 can't be chosen, and a sleeves row at 0 is shown as 'N sleeves short' and warned about in the kit.
- Given someone else saved the list since I opened it, when I save, then I get Load the latest and re-apply my changes or Discard, not a silent overwrite.

Evidence:
- `decklab/web/accessory-pictures.js`: findPicture; `decklab/web/accessories.js`: accApplyGuess, showAccessoryConflict, accTaken, kitChip
- `decklab/lib/accessory_fetch.py`: guess; `decklab/lib/api/accessories.py`: fetch_picture, save_accessory
- `decklab/lib/inventory/ops_accessories.py`: set_kit (a deck box at quantity 0 refused)
- `decklab/tests/test_api_accessories.py`: test_a_deck_box_capacity_is_saved_and_cleared_with_its_kind, test_a_changed_list_is_409_with_the_latest_view, test_a_deck_box_with_quantity_0_is_a_clear_409
- `decklab/tests/test_accessory_fetch.py`: test_og_image_relative_url_and_guesses

**E8-S02** · User1 · should · M · built

As User1, adding sleeves from her phone, I want to add a picture of a sleeve pack from my phone's photos or camera, so that I can record sleeves bought from a shop whose site blocks downloads, or sleeves I already have at home.

- Given the Add or Edit sheet, when I choose Photo from this device and save the row, then the picture is stored with the row in one change (JPEG, PNG or WebP, at most 4 MiB).
- Given a photo that is too large, unsupported or damaged, when I save, then I'm told why and neither the row nor its stored picture changes.
- Given I cancel, navigate away or switch person before saving, then the chosen photo is discarded and nothing is written.
- Given a stored photo, when I open the row, then I can crop it as with a fetched picture.

Now: built 2026-10-15 ([HISTORY.md, Product storage and device pictures](../HISTORY.md#product-storage-and-device-pictures-2026-10-15)), tested with synthetic photos; acceptance on the physical devices is E2-S22.

Evidence:
- `decklab/web/accessory-pictures.js`: local selection, preview and crop
- `decklab/lib/accessory_upload.py`: decode
- `decklab/tests/test_accessory_upload_ui.py`, `decklab/tests/test_api_accessory_upload.py`

<a id="e8-s03"></a>

**E8-S03** · Matt · could · S · built

As Matt, opening Sleeves & boxes on the phone in a shop, I want the list to load quickly, so that I can check what sleeves I have before buying more.

- Given the accessories list, when it opens on a phone, then each tile loads a small thumbnail rather than the full picture.
- Given a tile, when I open it, then the full picture is shown.

Built (2026-11-20): Sleeves & boxes list tiles request WebP thumbnails up to 256 pixels on the longest side. The detail keeps the original and saved crop. The thumbnail cache reuses encoded previews by source digest after each request's existing viewer and picture-version checks. Fixtures cover a 768 × 1280 portrait, crop, replacement, removal and permission revocation.

**E8-S04** · User1 · must · M · built

As User1, who has her own sleeves and boxes, I want my accessories to be mine, seen and changed only by me, with some shared ones we both use, so that my things stay my own even though Matt is the admin.

- Given a row owned by user1 and her kit is private, when Matt opens #/accessories, then her row isn't listed.
- Given that row, when Matt asks for its picture, then he gets 404.
- Given a deck whose kit is User1's, when Matt sees anything that names it as a holder, then it is named only as 'one of User1's decks' (and Matt's to her as 'one of Matt's decks').
- Given User1 makes her kit public, when Matt opens #/accessories, then he sees her rows read-only and can't change, crop or choose them.
- Given a shared row, when either of us opens the page, then both see and may change it.
- Given a deck Played by wife, when its sleeves are chosen, then only User1's and shared rows are offered.
- Given User1 changes a row, when Activity is read, then the change is attributed to her and the row shows only to its owner.

Now: on the home network Matt and User1 are told apart by the profile picked on the page, not a login (E10-S35).

Evidence:
- `decklab/lib/permissions.py`: accessory_owners, accessory_readers
- `decklab/lib/accessories.py`: visible, usable, hidden_title
- `decklab/lib/api/accessories.py`: image_file
- `decklab/tests/test_api_accessories.py`: test_a_picture_is_its_owners, test_shared_sleeves_name_a_hidden_holder_only_as_theirs
- `decklab/tests/test_public_accessories.py`: test_read_only_rows_cannot_be_saved_assigned_or_have_pictures_staged; `decklab/tests/test_activity.py`: test_an_accessory_row_is_its_owners_only_admins_included

**E8-S05** · User1 · must · M · built

As User1, who has finished putting one of her decks together, I want to choose its sleeves and deck box from my phone, so that the deck records the kit it's actually in, without needing the iPad or the PC.

- Given a building or built deck I may change, when I tap Choose… under Sleeves on its Overview, then a picker shows my and shared designs with '75 needed · 100 owned · 25 spare' or 'N short'.
- Given a deck idea, when I open its Overview, then it says an idea has no sleeves or deck box and they're chosen once I start building it or when it's marked built.
- Given I pick a deck box, when its capacity is smaller than the deck, then the tile says 'Too small: holds 80' as a warning, not a refusal.
- Given I save, then the deck text's Sleeves and Deck box lines hold accessory ids and the change is one revision.
- Given a built deck, when I set its status back to building or idea and save it on the page, then its Built version, Sleeves and Deck box lines are removed and its kit is free again; a building deck made an idea loses its Sleeves and Deck box lines the same way.

Evidence:
- `decklab/web/deck.js`: deckKit, deckKitTile; `decklab/web/accessories.js`: kitChip, drawKitPicker
- `decklab/lib/api/accessories.py`: assign_accessory; `decklab/lib/api/drafts.py` (kit lines cleared when a deck is taken apart)
- `decklab/tests/test_deck_kit_ui.py`: test_an_idea_overview_explains_when_and_where_kit_is_chosen, test_the_sleeve_picker_shows_spare_zero_and_short_after_this_decks_need
- `decklab/tests/test_assembly_sections_safeguards.py`: test_take_apart_clears_only_physical_state_and_rebuild_installs_a_new_generation

**E8-S07** · Matt · wont · S · not_wanted

As Matt, sharing a pool with User1, I want every built deck and intact product to have its own sleeve design and colour, so that cards that end up on the wrong side of the table can be sorted by their backs.

- Given a design held by another built deck, when I open the picker, then it shows 'In use: X' and can't be chosen except by moving it.
- Given two holders whose sleeves share a colour, then each shows a warning and `accessories check` reports it.

Decided (Matt, 2026-10-13): one sleeve design may sleeve several decks, and it's up to the players not to play both at once. E8-S20 replaces this story; its Used by line still leads a stray card's back to its possible decks.

**E8-S08** · Matt · could · S · built

As Matt, I want to move a sleeve design from one deck to another in one step, when I'm taking the sleeves off the other deck rather than sharing them, so that re-sleeving a deck is recorded in one change.

- Given a design held by another deck I may change, when I choose Move them here (or Take them from X when several holders could give them), then this deck gets it and the other loses it in one change.
- Given the other holder is a deck I may not change (another owner's, or an 'either' deck for User1), then no move is offered, it's named only as I may see it, and a forced request is refused with 403.
- Given the other deck no longer holds the design when I move it, then nothing is taken from it; given this deck was saved meanwhile, then the move is refused naming who changed it.

Now: since 2026-10-18 a move needs the right to edit both decks ([HISTORY.md, Choosing a deck's kit needs deck.edit](../HISTORY.md#choosing-a-decks-kit-needs-deckedit-2026-10-18)).

Evidence:
- `decklab/web/accessories.js`: pickKit
- `decklab/lib/api/accessories.py`: assign_accessory (move_from)
- `decklab/lib/inventory/ops_accessories.py`: set_kit (a change with expect applies only while the holder still holds that design)
- `decklab/tests/test_api_accessories.py`: test_move_from_clears_the_old_holder_in_the_same_change, test_a_refused_move_changes_neither_holder, test_moving_sleeves_off_a_deck_she_cant_edit_is_refused

**E8-S09** · Matt · must · S · built

As Matt, keeping a product intact, I want a product kept intact to have one sleeve design and one deck box, like a built deck, so that its cards stay out of the pool and its kit is counted like any other deck's.

- Given an owned product kept intact, when I open Products kept intact on #/accessories or the product's deck page, then I can Choose… its sleeves and deck box.
- Given its sleeves, then the need is the total of all its decks.
- Given a product that isn't owned and intact, when I try to give it sleeves, then it's refused ('Only a deck being built or built, or a product kept intact, has sleeves or a deck box').
- Given an intact product, then only shared accessories are offered, and its design may also be one a built deck uses.

Evidence:
- `decklab/web/accessories.js`: accProductsPanel; `decklab/web/deck.js`: deckKitTile
- `decklab/lib/accessories.py`: _product_sections, kit
- `decklab/lib/inventory/kit.py`: can_hold; `decklab/lib/inventory/ops_accessories.py`: CANT_HOLD
- `decklab/lib/api/guard.py`: holder_owner
- `decklab/tests/test_accessories.py`: test_owned_intact_products_hold_their_columns, test_a_product_deck_counts_its_whole_product

**E8-S10** · Matt · wont · M · not_wanted

As Matt, with a product that holds several decks, I want each deck inside an intact product to have its own sleeves, so that two decks from one product can be played against each other without mixing their cards.

- Given an intact product with two decks, when I choose sleeves, then I can choose per deck.
- Given per-deck sleeves, then each deck's need is its own card count.

Decided (Matt, 2026-10-13): one sleeve design may sleeve several decks and it's up to the players not to play both at once, so one design and one deck box cover the whole product.

Evidence:
- `decklab/lib/inventory/kit.py`: FIELDS (one sleeves and one deck box per product)
- `decklab/lib/accessories.py`: _product_sections (all its decks make one need)

**E8-S11** · Matt · should · M · built

As Matt, I want to decide on the page whether an owned product stays intact or is broken up into storage, also after it arrived, so that its cards become free for other decks when I stop playing it as a product, without asking Claude.

- Given a product delivery, when I receive it on #/receipt, then I choose Keep it as its own deck(s) or Break it up into storage.
- Given an owned intact product, when I choose Break up on its deck page's Product storage panel and confirm the preview, then it becomes intact no, its sleeves and deck box are cleared and the deck tables refresh, in one change.
- Given an owned broken-up product with deck lists, when I choose Keep intact and confirm, then its existing collection copies count as in use.
- Given the inventory or decks changed after the preview, when I confirm, then I'm asked to review again.
- Given another owner's private kit on the product, then neither choice can clear or reactivate it.

Now: built 2026-10-15 ([HISTORY.md, Product storage and device pictures](../HISTORY.md#product-storage-and-device-pictures-2026-10-15)).

Evidence:
- `decklab/web/product-storage.js`: productStorageSection, openProductStorage
- `decklab/lib/api/products.py`: preview_storage, apply_storage
- `decklab/tests/test_product_storage.py`: test_break_preview_matches_shared_operation_without_writing_then_saves_once, test_keep_intact_reserves_cards_without_adding_to_collection_or_restoring_old_kit, test_private_old_kit_is_masked_and_admin_cannot_clear_it
- `decklab/tests/test_product_storage_ui.py`

**E8-S14** · Matt · could · S · built

As Matt, taking a built deck apart, I want one list of every card to unsleeve and return to storage, with the sleeves and box to put away, so that nothing is left in the box.

- Given a built deck I'm taking apart, when I open its take-apart checklist on Build decks, then it lists every card in the deck to unsleeve and put back in storage.
- Given that checklist, then it also names the sleeves and deck box to put away.

Evidence:
- `decklab/lib/api/assembly_takeapart.py`: authoritative physical sections, installed markers, packed tokens and authorized kit refs
- `decklab/web/assembly-sheets.js`: local checks and explicit existing SHA-bound status save
- `decklab/tests/test_assembly_takeapart.py`, `test_assembly_takeapart_ui.py`: source fidelity, malformed records, privacy, lifecycle and safe completion

Now: built 2026-10-27 ([HISTORY.md](../HISTORY.md#whole-deck-take-apart-checklist-2026-10-27-e8-s14)); every recorded physical card and kit item is checked before the optional status save. Newer intended lists stay saved, and only the taken-apart participant leaves the refreshed plan.

Related scope: E11-S30's [slice 13](visual-design.md#7-rollout) owns intact-product take-apart and transfer. Reuse presentation where useful, while keeping this whole-deck checklist's acceptance separate.

**E8-S15** · Matt · could · S · built

As Matt, I want a built deck's sleeves to follow when the deck changes hands between me and User1 (or becomes 'either'), so that the deck isn't left using sleeves its new player can't see or change.

- Given a built deck in Matt's sleeves, when Matt saves it with Played by changed and the sleeves left as they are, then nothing is saved: to 'either' it's 400 naming whose sleeves they are, and to wife it's 403, as User1's kit is hers to choose.
- Given an editor who can't see a built deck's kit, when they change its Played by, then it's 403 without naming the kit's owner.
- Given that refusal, then the same step offers to choose the new player's or shared sleeves, to clear them, or to let the sleeves' owner hand them on, so the change of player can go ahead.

Evidence:
- `decklab/lib/api/saving.py`: _require_kit_moves
- `decklab/lib/api/guard.py`: require_kit_choice
- `decklab/lib/accessories.py`: _not_theirs (the warning for kit written outside the page)

Built permitted-transition slice (2026-10-28): visible editable kit is reviewed with Played by, both fields and permitted replacements/clears, as one local history/Undo step. Normal check/Save carries the complete triple. A real compound operation clears old kit, saves the player without kit and assigns the final kit against that player, including unchanged shared-kit handoffs. Existing private-owner policy is unchanged.

Recognized-choice intent is optional, bounded and never authorization: both APIs require complete matching fields and owner/deck authority before accessory readers, then recheck recognized IDs/kinds/ownership in the fresh operation. Deleted IDs cannot silently become legacy text; genuine old text remains compatible. Markers survive drafts, resume, Undo and rebase, with malformed or mismatched intent kept blocking until explicit review. Resumed changed-player catalogs use bounded own/shared facts and current ownership, preserve fields/markers through loading/failure, and refuse stale requests, detached retries, old-player catalogs and legacy fallback for known IDs.

Further evidence: `api/editor.py`, `saving._KitThenSave`/`reviewed_kit_rows`, `editor-details.js`, normal `editor-save.js` payload and minimal `editor.js` persistence/cache hooks. Root's protected nine-module/class integration passed 208 tests without skips, including 29 new backend and 30 new UI cases, contracts, old/Quick editing and Considering promotions. The necessary isolated contract loader was updated; editor.js remains 1,198 lines. Independent/root review, syntax, Ruff, diff and length checks pass.

Now: source criteria complete 2026-10-28. The two actual kit-owner refusals carry a fixed generic tag. Check and Save preserve the draft and offer generic owner hand-off guidance, Keep editing and explicit Refresh and reapply draft, without a kit-existence preflight or private names. Refresh is bound to the current page/profile/route/sheet/frame and original footer control; failure preserves the draft and deliberate retry, while stale answers cannot apply. Ordinary 403/404/409 paths remain unchanged. Hidden nulls never prove a kit exists, and a real accessory transfer remains separately owner-authorized. Root's final protected integration passed 114 tests without skips, including 32 backend and 40 UI cases; independent/root review and source checks pass. Genuine PostgreSQL and browser/device qualification remain unrun. See [HISTORY.md](../HISTORY.md#guidance-after-a-private-kit-refusal-2026-10-28-e8-s15).

**E8-S16** · Space members · should · S · built

As User2, with his own space, I want the household's sleeves and boxes kept out of my pages, so that I see only what applies to me.

- Given User2 signed in through decklab.example.com and home's kit owners keep their kit private, when he opens #/accessories, then he sees none of their rows (only his own, E8-S26), and their /accessory-img/ pictures answer as missing.
- Given an owner has made their kit public, then he sees it read-only and can't change or choose it.
- Given he opens any deck page, the library, the editor or history, then no Sleeves, Deck box or kit warnings of home's kit appear.
- Given his own deck, when he saves it, then a Sleeves or Deck box line may name only his own kit (E8-S26).
- Given a home-network request names User2 (header, ?profile=, ?viewer= or a body's profile), then it gets 403 'Sign in through decklab.example.com'.

Now: members are refused at home since 2026-10-18 ([HISTORY.md, Only scripts read everything](../HISTORY.md#only-scripts-read-everything-and-the-home-chooser-offers-home-profiles-2026-10-18)); public kit is E10-S33 ([HISTORY.md, Public readers](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)). Since E8-S26 (2026-11-08) a member has kit of their own, so #/accessories is no longer a 403 for him: it lists his own rows only.

Evidence:
- `decklab/lib/permissions.py`: accessory_owners, sees_accessories
- `decklab/lib/api/guard.py`: require_sees_accessories, hide_kit
- `decklab/lib/server_http.py`: _home_only, _accessory_image
- `decklab/tests/test_script_rule.py`: test_a_member_named_at_home_is_sent_to_decklab_example
- `decklab/tests/test_public_accessories.py`: test_reader_helpers_do_not_widen_write_helpers_even_for_an_admin

**E8-S18** · Claude Code · should · S · built

As Claude Code, working for Matt at the PC, I want typed commands to list, check, add, edit and remove accessories and pictures, and to set any holder's kit, so that I can make kit changes safely without SQL or files.

- Given `accessories list` printed a sha, when I run `accessories edit ID --expect SHA -m`, then a list changed since is refused.
- Given a removal, when I omit `--reason`, then it's refused; a row a holder uses can't be removed.
- Given `accessories check`, when a rule is broken, then it prints each problem and exits 1.
- Given `product kit STEM` printed a sha for an owned intact product, when I run `product set-kit STEM --expect SHA` with one or both kit choices and a nonblank `-m`, then those choices save in one change, `none` clears one, an omitted one stays, and a stale sha is refused.
- Given a deck holding sleeves or a deck box (building or built), when I run `deck delete`, then it's refused until its kit is cleared (a built deck taken apart).

Evidence:
- `decklab/db/inv_accessories.py`: _check, _write, expected
- `decklab/db/product_kit.py`: show, save
- `decklab/tests/test_inventory_accessories.py`: test_a_token_is_the_viewers_and_a_stale_one_refuses, test_a_used_row_cant_be_removed_change_kind_or_owner
- `decklab/tests/test_product_kit_cli.py`: test_set_both_then_clear_one_preserves_omitted_field_and_other_data, test_short_prefix_and_uppercase_work_but_stale_or_malformed_tokens_do_not
- `decklab/tests/test_inventory_decks.py`: test_delete_refuses_a_built_deck_with_a_kit, test_delete_refuses_a_building_deck_with_a_kit

**E8-S19** · Matt · could · M · built

As Matt, I want to know roughly how full the storage box is, so that I know before an order whether the unsleeved cards will still fit in the 4-row box (about 2,400 cards).

- Given home's collection and the cards in built decks and intact products, when I open the Collection page, then it shows how many cards are in storage against the box's capacity.
- Given storage is over capacity, then it says so in plain words.
- Given known pending deliveries, then a separate labelled forecast shows the additional unsleeved copies and exclusions; unknown contents remain unknown rather than counting as zero.

Now: first slice built 2026-10-28 with E8-S22 ([HISTORY.md](../HISTORY.md#storage-locations-and-the-storage-boxs-count-2026-10-28-e8-s22-e8-s19)). Home's Card list says "Storage box: about N of 2,400 cards": the copies not held by built decks or intact products (the In storage only counts), basic-land rows left out and named, and so are copies whose recorded location isn't one of the box's rows ("Binder"; none recorded, or one starting "Row N", counts as in the box), against `config.json`'s `storage_box_capacity` (2,400 when unset). Over capacity it says so in a warning box. Rows answers carry `storage_box` (null outside home or when the copies in decks can't be worked out).

Evidence:
- `decklab/lib/api/collection_locations.py`: storage_box, capacity; `decklab/lib/api/collection_edit.py`: _extras
- `decklab/web/storage-locations.js`: drawColStorageBox; `decklab/web/collection-rows.js`
- `decklab/tests/test_collection_locations.py` (StorageBoxTests), `test_collection_locations_ui.py`

Now: conditional known-pending scenario built 2026-10-28 ([HISTORY.md](../HISTORY.md#conditional-storage-scenario-for-pending-deliveries-2026-10-28-e8-s19)). Home-record readers inspect known pending loose copies beside the unchanged current count, with explicit assumptions, source/printing details and basic/off-box/product/token exclusions. Current holder-shortfall overlap is separate and never deducted; pending product storage is undecided until receipt. Invalid/ambiguous/capped/stale sources and unavailable locations remain unknown, never a complete zero or promise that an order fits. Root's protected 216-case integration passed without skips, including 34 new backend and 25 new UI fixtures plus existing consumers; source checks and independent review pass.

Further evidence: `api/collection_forecast.py`, separate `collection_edit._extras.storage_forecast`, validated/frozen facts and bounded local details in `storage-locations.js`, the row-view mount and owned/coalesced `colEnsureRows`, plus `test_collection_forecast.py` and `test_collection_forecast_ui.py`. Work bounds precede record validation, rendering and home-only holder parsing; malformed replies never revive private or old facts. Optional advice does not change a collection write's success or conflict contract.

Scope: the Card list's labelled known-loose-copy scenario meets the stated criteria; physical token accounting and Find cards placement are possible future improvements. Genuine PostgreSQL and browser/device acceptance remain unrun, and no live order, receipt, migration or server action qualified the source.

**E8-S20** · Matt · must · M · built

As Matt, with more decks than sleeve designs, I want several built decks and intact products to use the same sleeves row, so that I can sleeve decks in the sleeves we have, and it's up to us not to play two decks in the same sleeves against each other.

- Given a building or built deck, when I open the Sleeves picker on the deck page or in the editor, then a design other holders use can be chosen as it is, and its tile names those holders ('Also used by X', or 'one of User1's decks' for a holder I can't see).
- Given I choose a design another holder already uses, on the deck page, in the editor or on Finish building, when I pick it, then I'm warned first ("Use X here too?", naming the other holders, a hidden one as "one of User1's decks") and it's saved only if I confirm; both holders then keep it in one change.
- Given `deck push`, `deck new` or `product set-kit` gives a holder a design another holder already uses, when it saves (or previews), then it's accepted and prints a warning naming the other holders.
- Given two holders in the same sleeves, or with the same sleeve colour, when `accessories check` or a deck's kit warnings run, then neither is reported as a problem, and the deck page's Sleeves tile names the other holders plainly ("Also sleeves X").
- Given a sleeves row used by several holders, when its count is checked, then each holder is checked against the row's quantity on its own, not the sum.
- Given a sleeves row on #/accessories, when I look at it, then its Used by line lists every holder, so a stray card's back still leads to its possible decks.
- Given two decks in the same sleeves are both chosen on Build decks, when the plan shows, then it notes that they share sleeves, as a note and not a block.

Decided (Matt, 2026-10-13): one sleeve design may sleeve several decks; it's up to the players not to play both at once. Deck boxes keep their quantity rule. (Matt, 2026-10-19): choosing kit already in use warns; a deck box with a spare one free doesn't.

Now: the warning when choosing shared sleeves, and the deck page's "Also sleeves" line, were added 2026-10-19 ([HISTORY.md, Warn when sleeves already in use are chosen](../HISTORY.md#warn-when-sleeves-already-in-use-are-chosen-2026-10-19)).

Evidence:
- `decklab/lib/inventory/ops_accessories.py`: set_kit
- `decklab/lib/accessories.py`: kit, check
- `decklab/web/accessories.js`: accTaken, accTakenWords, pickKit, accCard, accDetails
- `decklab/web/editor-details.js`: pickKitTile; `decklab/web/deck.js`: deckKitTile
- `decklab/db/inv_decks.py`: _sharing_warnings; `decklab/db/product_kit.py`: save (both via accessories.sharing_warning)
- `decklab/lib/api/assembly.py`: _sleeve_notes
- `decklab/tests/test_accessories.py`: test_shared_design_is_counted_per_holder, test_same_colour_different_design_is_no_warning; `decklab/tests/test_assembly_kit.py`: test_shared_sleeves_can_be_chosen_for_both_decks; `decklab/tests/test_editor_contracts.py`: test_sleeves_another_deck_uses_are_warned_about_before_they_are_chosen

**E8-S21** · Matt · could · S · built

As Matt, who keeps every built deck in its own box, I want to print a label for a deck box with the deck's name and a QR code to its deck page, so that scanning the box opens its list, plan and stand-ins.

- Given a built deck, when Print box label is chosen, then a label with the title, colours, who plays it and a QR code to its deck page opens ready to print.
- Given the QR code, when it is scanned by a signed-in person who may see the deck, then the deck page opens; anyone else sees what a missing deck shows.
- Given an intact product, when its label is printed, then it links to its product deck pages.

Decided (Matt, 2026-10-27): added from the comparison with TopDecked's QR sharing and Delver's NFC tags.

Now: first slice built 2026-10-27 ([HISTORY.md](../HISTORY.md#print-a-deck-box-label-with-a-qr-code-2026-10-27-e8-s21)). A built deck's More has **Print box label**: one 63 × 88 mm label with the deck's colour symbols, title, who plays it (home decks only) and a QR code to its deck page, drawn on the page by `web/qr.js` (byte mode, level M, versions 1 to 10). The code opens the tunnel's address when Deck Lab has one (GET /api/me's `address`), else the page's own. A scan by someone who may not see the deck gets the missing-deck answer, since the deck page asks /api/deck as always (E10-S30's 404). Intact product labels followed on 2026-10-28 ([HISTORY.md](../HISTORY.md#an-intact-products-box-label-2026-10-28-e8-s21)): an owned product kept intact gets **Print box label** in the More of each of its deck pages, one label for its one box with the product's name, the colours across its decks, each deck's name and one QR code to its first deck page (its own page for a single unnamed deck), from GET /api/deck's `box_label`, given only to viewers of home's records. That page's Product storage part lists **Decks in this box**, each a link, so a scan reaches every deck.

Evidence:
- `decklab/web/qr.js`: qrMatrix, qrSvg, qrReedSolomon
- `decklab/web/deck-label.js`: offersBoxLabel, productBoxLabel, boxLabelAddress, boxLabelTarget, boxLabelDecks, boxLabelPiece, printBoxLabel
- `decklab/lib/api/product_label.py`: box_label (GET /api/deck's `box_label`, `decklab/lib/api/deck_page.py`: deck_view); `decklab/web/product-storage.js`: productBoxDecks
- `decklab/web/deck.js`: deckMoreItems (Print box label)
- `decklab/web/deck-print.js`: printCardSheet and cardSizePages (E4-S25's card-size print layout)
- `decklab/lib/tunnel.py`: public_address; `decklab/lib/server_http.py`: GET /api/me's `address`
- `decklab/tests/test_deck_label_ui.py`, `decklab/tests/test_tunnel.py`, `decklab/tests/test_server.py` (test_me_gives_the_tunnels_address_for_printed_links)
- `decklab/tests/test_product_label.py`; `decklab/tests/test_api_decks.py` (test_a_product_kept_intact)

Gap: none for the story's criteria; not yet printed on a real printer or scanned from paper.

**E8-S22** · Matt · could · M · built

As a player pulling cards from the 4-row storage box, I want each storage copy to have a place (row and section), so that the packing plan tells me where to find it.

- Given a collection row, when a location is set (such as row 2, section G-K, or a binder), then it is saved with the row.
- Given the packing plan, when it lists a card to pull from storage, then its location shows beside it.
- Given cards put back from a deck, when the put-back steps show, then each card's location shows too.

Decided (Matt, 2026-10-27): added from the comparison with ManaBox's card locations. It pairs with E8-S19 (how full the box is).

Now: first slice built 2026-10-28 ([HISTORY.md](../HISTORY.md#storage-locations-and-the-storage-boxs-count-2026-10-28-e8-s22-e8-s19)). A collection row may record one storage location (one line, at most 40 characters, such as `Row 2, B` or `Binder`; whitespace tidied, no control characters or formula start). The card sheet's **Storage location** field (suggesting Row 1 to Row 4 and the space's locations in use) saves it in that row's one audited change; an edit without it keeps it, a printing or finish change takes it along, and removing the row removes it. The Card list shows it after each row's storage words; Build decks names it on each tile pulled from storage and each put back (`storage_locations`, every recorded location of the card's home rows, since the plan allocates by name). It's kept apart from the rows (`locations.csv` in the snapshot and export, `collection_card.location` in the database: migration `0016_collection_locations.sql`), so the rows' sha256 and `collection list`'s CSV stay eight columns. On the PC: `collection edit --location` and `collection locations`. Before migration 0016 every location reads blank, the page and Build decks say locations aren't available yet, and saving one is refused with nothing written; other edits work. Undo never changes a location: a location-only update isn't offered for Undo and doesn't block undoing an earlier change to its row (single-row or whole-change: the "changed since" checks skip it), and a row a whole-change Undo brings back (a trade's given-away row) comes back without one.

Evidence:
- `decklab/db/migrations/0016_collection_locations.sql`; `decklab/lib/inventory/pg_locations.py` (schema probe, refusal before 0016), `pg.py` (snapshot, diff), `table_rows.py` (`_location_rows`), `model.py` (LocationRow, `locations_of`, `with_locations`, `without_stray_locations`), `files.py` (`locations_sheet`), `changes.py` (settling), `rules.py` (`clean_location`)
- `decklab/lib/inventory/ops_collection.py`: add/edit `location`; `undo.py`, `undo_mixed.py` (`_same` skips location), `pg.py` (`_NOT_LOCATION_ONLY` in undo_latest and undo_latest_rows): rows recorded with a location
- `decklab/lib/api/collection_locations.py`, `collection_edit.py` (`_extras`, `save_card`); `decklab/lib/api/assembly_locations.py`
- `decklab/db/inv_collection.py`: `collection edit --location`, `collection locations`
- `decklab/web/storage-locations.js`; `collection-cards.js`, `collection-rows.js`, `assembly.js` (packDeck)
- `decklab/tests/test_collection_locations.py`, `test_collection_locations_pg.py`, `test_collection_locations_ui.py`, `test_inventory_undo_mixed_pg.py` (test_storage_locations_neither_block_nor_change_whole_change_undo)

Gap: migration 0016 not applied to the live database; not tried with real cards on a phone. Locations are per printing row, so a card with copies in several places lists every place. Member spaces can record locations, but Build decks is home's only.

---

**E8-S23** · Matt · could · M · built

As a person filing a batch of cards, I want to filter by storage location and set one location for several rows at once, so that recording where I put the cards does not mean opening every card sheet.

- Given the Collection Card list, when a location or No location recorded is chosen, then only matching rows show alongside the existing search and filters.
- Given a reviewed batch, when a location is assigned or explicitly cleared, then the exact affected rows and their old/new locations are shown and saved as one audited change.
- Given a collection row or its location changed after review, then nothing is silently overwritten and the batch is re-reviewed without adding other rows.
- Given the save, then quantities, condition, language, notes, deck lists and physical holdings stay unchanged; only the space's own people may edit and missing migration support is explained.

Built 2026-10-28: Card list filters by All locations, No location recorded or an exact location, alongside existing filters. A chosen location remains selected at zero matches. Shown-row and selected-row actions use one selection owner and freeze exact printing keys. Reviews show each printing, copy count and old/new location; clearing is explicit.

The location-only operation validates both the collection and independent location hashes, keys, capability and readable/valid source under the backend lock, including no-ops. Conflicts return one coherent fresh snapshot and narrow the review without admitting other rows. Invalid/orphan source rows block rebuilding. Quantities, notes, other row facts, deck bytes and holdings are unchanged, and no table refresh runs.

Evidence:
- `storage-locations.js`, small hooks in `collection-rows.js`, `collection-bulk.js` and `collection.js`: stable native filters, frozen reviews, pending/context/focus guards and a 50,000-key/4 MiB cap including the injected profile envelope.
- `api/collection_locations.py`, `feature_routes.py`, `inventory/ops_collection.py`: the protected `POST /api/collection/locations/bulk` route and pure `collection.locations` operation (`refresh=False`).
- Protected runs passed 41 focused backend, 59 existing collection-edit and 106 UI/source checks, without skips. Independent backend/UI review and root review are clear; source files remain below 1,200 lines.
- [HISTORY.md](../HISTORY.md#reviewed-bulk-storage-locations-2026-10-28-e8-s23) records the initial fixture-selector correction and separate parallel script-list integration. Genuine PostgreSQL audit/rollback and browser/device qualification remain unverified; no household migration or server action was performed.

---

**E8-S24** · Matt · should · M · built

As Matt, sleeving a deck while I'm still putting it together, I want to choose its sleeves and deck box while its status is building, so that the kit it's going into is recorded and kept for it before the deck is finished.

- Given a home deck whose status is building, when I open its Overview, the editor's Deck details, the Quick edit or the Packing plan, then I can choose its sleeves and deck box as for a built deck, with the same owner and visibility rules; a deck idea is still refused ('Only a deck being built or built, or a product kept intact, has sleeves or a deck box').
- Given a building deck holding kit, then its sleeve need and deck box capacity are counted from its Planned list (every section) whichever list is shown, its deck box counts toward the box's quantity, sharing warnings name it, a row it uses can't be removed, re-kinded or given to an owner it can't use, and `accessories check` doesn't call its lines strays (an idea's lines still are).
- Given a building deck without kit, then it raises no new warning or problem and still reserves no cards; the "no sleeves" reminder and the Sleeves & boxes page's **Decks needing sleeves** list stay built-only, though its pickers offer the building deck.
- Given a building deck holding kit, when I mark it built (Finish building, the editor or `deck push`), then its kit is prefilled and kept unless I change it, and its own deck box isn't counted against it.
- Given a built deck taken apart (back to building), or any deck made an idea, when it's saved, then its Sleeves and Deck box lines are removed; a text save or `deck push` keeping them is refused, and `deck new` refuses kit on an idea.
- Given a building deck holding kit, when its Played by changes, then the same player-and-kit review as a built deck's (E8-S15) applies; when I delete or retire it, then it's refused until its kit is cleared.
- Given a delivery bringing cards for a building deck holding sleeves, then Receive delivery's **Where these go** names those sleeves.

Decided (Matt, 2026-11-03): the holder statuses are building and built (`HOLDER_STATUSES`); taking a built deck apart still clears its kit, since its cards go back into storage unsleeved; building decks reserve no cards.

Now: built 2026-11-03 ([HISTORY.md](../HISTORY.md#sleeves-and-a-deck-box-while-a-deck-is-being-built-2026-11-03-e8-s24)); not yet tried on the household's devices.

Evidence:
- `decklab/lib/decks/deckfile.py`: HOLDER_STATUSES, frees_kit; `decklab/lib/accessories.py`: _scan, kit, check; `decklab/lib/inventory/ops_accessories.py`: _Holder.can_hold; `decklab/lib/inventory/ops_decks.py`: same_kit, delete, create
- `decklab/lib/api/saving.py`, `drafts.py`, `editor.py`, `guard.py` (accessories_changed), `deck_page.py` (_view_kit), `receipts.py`, `accessories.py` (holders_options' `status`); `decklab/db/inv_decks.py`: _push_op
- `decklab/web/core.js`: holdsKit; `editor.js`, `editor-details.js`, `editor-save.js`, `deck.js` (deckKit), `assembly.js` (assemblyKit), `accessories.js`
- `decklab/tests/test_accessories.py`: test_building_decks_hold_their_planned_list, test_a_building_deck_counts_toward_a_deck_box, test_a_building_deck_without_kit_makes_no_problem, test_holder_statuses_agree
- `decklab/tests/test_api_accessories.py`: test_a_building_deck_takes_kit_for_its_planned_list, test_a_deck_idea_is_400, test_holders_options_list_building_decks_with_their_status; `test_inventory_accessories.py`: test_a_building_deck_holds_kit_and_its_deck_box
- `decklab/tests/test_inventory_decks.py`: test_delete_refuses_a_building_deck_with_a_kit, test_a_building_deck_keeps_its_kit_until_it_is_made_an_idea, test_create_refuses_kit_on_an_idea; `test_inv_decks.py`: test_push_gives_a_building_deck_kit_and_refuses_an_idea_kit, test_new_refuses_kit_on_an_idea
- `decklab/tests/test_editor.py`: test_a_building_deck_chooses_its_kit_then_keeps_it_when_built, test_a_building_deck_made_an_idea_clears_its_kit_first; `test_editor_player_kit.py` (every case also on a building deck); `test_api_permissions_inventory.py` (kit visibility also on building decks)
- `decklab/tests/test_assembly_kit.py`: test_a_building_decks_chosen_kit_is_prefilled_and_kept; `test_deck_kit_ui.py`: test_a_building_deck_shows_its_tiles_and_chooses_its_kit; `test_deck_retirement.py`: test_building_deck_holding_kit_cannot_be_retired; `test_receipts_api.py`: test_sleeves_show_for_building_decks_too_but_never_ideas

**E8-S25** · Matt · should · M · built

As Matt, or anyone setting up Deck Lab with their own cards, I want to say what my storage is like, so that "storage" on Deck Lab's pages means how I really keep my cards, not one household's box.

- Given a space, when I open its storage setting, then I can describe its storage: its containers (a box, a binder, a shelf), each with a name, its capacity and its sections, and how cards are ordered inside.
- Given a saved storage setting, when I use Build decks' Storage order, the Card list's storage fill, a location's suggestions or Where these go, then each follows that setting rather than the fixed four-row box and its colour and type order.
- Given a space with no setting, then home keeps today's behaviour and any other space sees plain wording that assumes no particular box.

Decided (Matt, 2026-11-04): today "storage" really only means how Matt does it, so it needs to become a setting.

Decided (Matt, 2026-11-13): part 4 of [storage-setting.md](storage-setting.md) as proposed: one record per space, edited on the Collection page by its own people; home's Row 1 to Row 4 hold creatures, spells, lands and token cards; the rules colour-type, set, name and none; a sleeved flag per container; `storage_box_capacity` seeds home's built-in box until its first save; storage follows a Public collection, read-only; a new install's home keeps the built-in box and opts out by saving no containers; containers stay apart from accessories.

Built (2026-11-13), slices 2 and 3: the `space_storage` table (migration `0028_space_storage.sql`, not applied live), its store read and write with a revision and the audit trail (`lib/state/space_storage.py`, `pg_space_storage.py`, `lib/storage_setting.py`), `storage.edit` (the space's own people, no admin override), `GET`/`PUT /api/storage?space=`, `python -m decklab.db storage show|set` (`--expect`, `-m`, `--actor`, `--dry-run`, refused before 0028), and the table in the export, `db check`, admission, removal, the member export and Activity ("Storage setup updated", only to the space's own people). The Card list counts per container from the setup (the one-box sentences kept for one container), location suggestions and the bulk review's example come from its sections (a member's space no longer gets home's Row 1 to 4), and the pending-delivery scenario routes by container. Home's built-in box now matches only Row 1 to Row 4. Tests: `test_space_storage`, `test_collection_locations_ui`, `test_collection_locations_bulk_ui`, `test_where_these_go_locations`; `test_space_storage_pg` runs in CI's database jobs.

Built (2026-11-13), slice 4: the Collection page's More, **Storage setup…** (`web/storage-setup.js`), also the count line's **Change…**, for the space's own people: containers with name, kind, capacity, sections (one per line, or `4 rows`), order and sleeved, added, removed and moved, and where cards with no location go; a preview (`POST /api/storage/preview`, writing nothing) of the counts now and after, the recorded locations that would change container (by count) and the new suggestions; Save sends the revision read, a setup saved meanwhile offers Load the latest, and before 0028 nothing can be saved. Tests: `test_storage_setup_ui`, `test_collection_locations` (`StoragePreviewTests`).

Built (2026-11-13), slice 5: Build decks' second card order follows home's default container's rule (the plan's `storage_order`, `lib/api/assembly_locations.py`): `colour-type` keeps Storage order as it was; `set` offers **Set order**, a divider per set in collector-number order from the printing of home's copy filed there, basics and token cards keeping their own steps; `name`, `none` and no default container offer only Name (the saved choice comes back later). Tests: `test_assembly_storage_order_ui`, `test_collection_locations` (`StorageOrderTests`).

Built (2026-11-13), slice 6: the words. Receive delivery (`GET /api/receipt`'s `storage_default`, always home's), Where these go (every filing answer's `storage_default`, the collection's own space's, so a member gets their own container and never home's), the CLI merge guide (`  Storage (<container>):`) and Build decks' Put back (`storage_order`'s `sleeved`) name the default container and say "unsleeved" only for one that isn't sleeved; with no default container, "To storage" and "your loose cards". Home's built-in heading is now "To Storage box". Tests: `test_receipt_destinations_ui`, `test_collection_filing_ui`, `test_assembly_storage_order_ui`, `test_receipts_api`, `test_collection_locations` (`StorageWordsTests`), `test_collection_merge_filing_cli`.

Built (2026-11-13), slice 7: sections from the rule (a colour-type container's optional `holds`, {section: creatures|spells|lands|tokens}, each group once; home's built-in box Row 1 creatures, Row 2 spells, Row 3 lands, Row 4 token cards; the Storage setup sheet's "What each section holds"; Where these go, Receive delivery, `collection merge` and Build decks' colour-type dividers name each card's section, "Row 1 · Creatures"); Build decks grouped by container (with two or more containers, `storage_order`'s `containers` and `placed`: each card under the first recorded location that matches a container, "Somewhere else", or the default container when none is recorded, then that container's own rule and sections); and Shopping's storage fill (`GET /api/shopping`'s `storage_fill`, home-record readers only: home's containers with a capacity, now and once pending orders arrive, from the Card list's count and pending scenario). Tests: `test_storage_sections`, `test_storage_setup_ui`, `test_collection_locations` (`StorageOrderTests`), `test_assembly_storage_order_ui`, `test_shopping_storage`, `test_shopping_storage_ui`.

Deployment: done 2026-11-14. Home's live collection had no recorded locations (0 of 1,075 rows), so none could leave the box; the server's update applied 0028 after its backup.

Built (2026-11-21): Each collection’s Card list offers its saved storage order. The sort works on exact printing rows across pages and filters. The setup sheet shows the filing order in the main form and Preview. Home’s Build decks also follows the saved section sequence and can sort by recorded placement with no default container. [Storage setup guide](../README.md#sort-cards-as-you-store-them)


**E8-S26** · Space members · should · M · built

As User5, a member with my own space, I want to record my own sleeves, deck boxes and playmats and choose them for my own decks, so that Deck Lab checks my decks' kit as it does the household's.

- Given User5 opens #/accessories, then he sees only his own rows (and any owner's kit made public, read-only), adds, edits and removes his own with their pictures, and Whose offers only him; home's rows, pictures, holders and products stay hidden from him.
- Given his own deck being built or built, when he chooses its sleeves or deck box (its Overview, the editor's Deck details, the Quick edit, or `deck push` on the PC), then only his own rows are offered and accepted: never home's, the shared ones included, and never another member's.
- Given his decks hold his kit, then the enough-sleeves, deck box quantity and capacity warnings, `accessories check`, the library and deck page's kit tiles, and the taken-apart and idea rules all apply to them as to home's.
- Given Matt or User1, then nothing of User5's kit is shown to them unless User5 makes his kit public (Settings' switch, E10-S28), and a choice for another space's deck is an ordinary refusal naming nobody.
- Given his kit's Activity rows and its Public/Private flips, then they're his only.

Asked (Matt, 2026-11-08): other users (members such as User5) have their own sleeves, deck boxes and playmats. Built as: a member's kit is theirs alone; home's shared kit is the household's, and no kit is lent between spaces (each space is a separate physical collection).

Now: built 2026-11-08 ([HISTORY.md](../HISTORY.md#members-own-sleeves-deck-boxes-and-playmats-2026-11-08-e8-s26)). No migration: the `accessory` table's owner column already takes any profile id. Member products, the Packing plan and Printings in box stay home's.

Evidence:
- `decklab/lib/permissions.py`: accessory_owners (a member's own id); `decklab/lib/accessories.py`: member_owners, space_owner, deck_owner, usable, uses_words, _scan (every space's decks), check
- `decklab/lib/api/guard.py`: holder_owner, require_kit_choice; `decklab/lib/api/accessories.py`: _holder_id, _hidden_holder; `decklab/lib/inventory/ops_accessories.py`: _Holder; `decklab/lib/inventory/ops_decks.py`: HOME_ONLY, check_kit; `decklab/lib/api/drafts.py`, `editor.py`, `deck_page.py`; `decklab/lib/state/visibility.py`: kit_owners; `decklab/lib/api/activity_home.py`: visibility_row
- `decklab/web/core.js`: accessoryOwnerOf, accessoryUsable, seesAccessoriesAs; `deck.js` (deckKit), `editor.js`, `editor-details.js`, `editor-save.js`, `accessories.js`
- `decklab/tests/test_member_accessories.py`; `test_permissions.py`, `test_accessories.py`, `test_api_permissions_inventory.py`, `test_public_accessories.py` (the rules updated)

**E8-S27** · Matt · could · S · built

As Matt, unpacking a delivery or an import, I want Where these go's "To storage" group to say where each card's copies are already filed (and which have no location yet), so that new copies go next to the old ones.

- Given a receipt, import, precon add or single-card Add with storage advice, then each "To storage" line says "Usually in Row 2, B" (at most three locations, then "and N more") or "No location recorded yet", from the same snapshot the advice is built from.
- Given a database without migration 0016, then locations show as unavailable.
- Given the lookup fails, then the save and its other advice stand.

Built (2026-11-12): Build decks' name-keyed location lookup moved to `lib/api/storage_places.py` (`by_name`, `advice`), shared by `assembly_locations` and a bounded `storage_locations` field on the receipt's answer (`lib/api/receipts.py`) and the filing advice's answer (`lib/api/collection_filing.py`), each read from the same saved snapshot as its advice and only for that answer's own readers; the CLI `collection merge` advice prints the same words. `web/storage-locations.js` renders each To storage line's "Usually in Row 2, B" (at most three, then "and N more") or "No location recorded yet" for `receipt-workflow.js` and `collection-filing.js`. Without migration 0016 the lines say locations aren't available yet, and a failed lookup drops only the location words. Tests: `tests/test_where_these_go_locations.py`, `tests/test_where_these_go_locations_ui.py`.

**E8-S28** · Matt · should · M · built

As a collection owner, I want to see how big each storage section is and count one section at a time, so I can check the physical cards against Deck Lab.

- Given a storage setup, the Storage map shows every physical section in order and sizes its bar by expected loose copies. Colour and type dividers such as White creatures open inside their physical section. Recorded locations take precedence. Small and empty dividers can be reached by keyboard and touch.
- Given a section with a saved audit, opening it shows the latest date, differences and whether the expected checklist changed. An outstanding difference is visible on the section and its collapsed row until a clean recount. Opening or starting a count writes nothing.
- Given a completed hand count or scan, review missing, surplus, identified extras and the count of any unidentified copies before saving. Save checks the current section and audit revision and records the result privately.
- Given a saved difference with an exact identity, open the relevant collection or token record to check its location or verified owned total. Save any correction through the ordinary inventory editor, then return to the same section. Keep unresolved differences in the latest audit for a later recount.

Built (2026-11-22): [Storage audit guide](../README.md#audit-a-storage-section). The map and count review use the same section server endpoint with a section receipt. Migration `0031` stores one latest audit per section in its own space. Fixture tests cover classification, allocation, stale counts, private access and isolated PostgreSQL persistence. Chromium exercises the proportional map and count flow with synthetic data.
---

## E9: Commander nights

Getting the household's Commander decks ready for social Commander nights at a local shop, where staff make 4-player pods and the shop publishes a bracket range. The editor checks the Commander deck rules and a minimum bracket from Game Changers, mass land denial and extra turns; a Commander deck's Overview opens with a plain bracket sentence, what opponents will face and the dates of the card data behind them, and home admins can record the usual night's aim and house rules. Practice games use the free multiplayer mulligan, and Forge plays Commander decks 1v1 only, marked indicative. Two-card combos (from Commander Spellbook) and Wizards' latest Commander announcement are checked too (2026-10-21). The Game log records three/four-player pods separately from 1v1 (E4-S18/E9-S16, 2026-10-28). EDHREC ideas are on the deck page and in the editor, a new deck's included (E9-S07, 2026-10-29). Multiplayer counters/simulations remain separate work.

Open: E9-S11, E9-S21, E9-S22.

**E9-S02** · Matt · must · M · built

As a deck builder, I want to know straight away when my list breaks a Commander deck rule, so that the deck I bring is legal for the night.

- Given a Commander draft, when it isn't exactly 100 cards with the commander, then the Checks panel says how many it has.
- Given a second copy of a non-basic card, when the draft is checked, then it names the card, unless the card's own text allows more copies.
- Given a card outside the commander's colour identity or on the Commander ban list, when the draft is checked, then that card is named.
- Given two commanders without matching partner abilities, or a commander that can't be one, when the draft is checked, then it says why.
- Given any of these, when I save, then the save goes ahead (warnings, not blocks).

Evidence:
- `decklab/lib/stats/commander.py`: _commander_checks, _copies_allowed, _can_be_commander, _partners
- `decklab/lib/api/drafts.py`: _rule_warnings
- `decklab/lib/api/editor.py`: check_draft (POST /api/deck/check)
- `decklab/web/stats.js`: commanderPanel
- `decklab/tests/test_stats.py`: TestCommander (test_size_counts_commander_not_companion, test_singleton, test_colour_identity, test_ban_list), TestCommanderPairs

**E9-S03** · Matt · must · M · built

As a player aiming at a social bracket, I want to see the lowest bracket my list fits and what pushes it up, compared with the bracket I'm aiming at, so that I bring a deck that matches the pod's power.

- Given a Commander deck, when I open its Stats tab, then I see 'Minimum bracket' with the Game Changers, mass land denial and extra-turn cards behind it.
- Given the list's minimum bracket is above the Target bracket, when I edit it, then the Checks panel warns and names the cards involved.
- Given Scryfall's oracle tags can't be read, when the check runs, then it says mass land denial and extra turns weren't counted.
- Given the deck page head, when the deck has a target bracket, then the facts line shows 'Bracket N'.

Decided (Matt, 2026-10-13): the household aims for Bracket 2 at Commander nights, which matches the Target bracket 2 a new Commander deck starts with (E2-S01).

Evidence:
- `decklab/lib/stats/commander.py`: min_bracket, _commander_checks
- `decklab/lib/api/drafts.py`: _rule_warnings (the Target bracket warning)
- `decklab/web/stats.js`: commanderPanel
- `decklab/web/deck.js`: deckHeadMeta
- `decklab/tests/test_stats.py`: test_bracket, test_min_bracket_thresholds

**E9-S04** · Claude Code · should · S · built

As the operator recommending Commander cards, I want Deck Lab's Game Changers and ban-list checks to show the date of the card data they used and to warn when it's old, so that I know when to check the live lists before trusting them.

- Given the local card or tag data is more than 7 days old, or its date is unknown or in the future, when a Commander deck is checked, then the Overview and the Stats tab's Commander rules say the checks may be out of date and give the dates.
- Given the bracket panel, when it lists Game Changers, then it shows the date of the Scryfall card data used (which covers Game Changers and the ban list) and the date of the community effect tags.
- Given a check runs, then it uses the loaded data only, without fetching or rebuilding anything.

Decided (Matt, 2026-10-19): checking a recommended card against live Scryfall is Claude's workflow (AGENTS.md's accuracy rules), not Deck Lab's; knowing when the official lists change is E9-S24.

Now: Built 2026-10-15 ([HISTORY.md, Commander pregame summary and card-data dates](../HISTORY.md#commander-pregame-summary-and-card-data-dates-2026-10-15)).

Evidence:
- `decklab/lib/stats/commander.py`: _data_dates, _source_date
- `decklab/lib/cards.py`: MAX_BULK_AGE
- `decklab/web/commander-readiness.js`: commanderDataNote; `decklab/web/stats.js`: commanderPanel
- `decklab/tests/test_commander_readiness.py`: test_old_source_data_is_stale_even_when_the_other_source_is_fresh, test_missing_and_invalid_source_dates_are_unknown_and_stale, test_future_source_dates_are_displayed_but_not_trusted_as_fresh
- `decklab/tests/test_commander_readiness_ui.py`: test_data_freshness_and_unknown_dates_are_visible_in_both_panels

**E9-S05** · User1 · should · S · built

As a beginner bringing a Commander deck to a social night, I want my deck's bracket in one plain sentence I can say at the table, so that I can answer 'what bracket is your deck?' honestly without knowing the rules in detail.

- Given a Commander deck, when I open it, then the Overview's first section shows a sentence such as 'Aims for Bracket 2: no Game Changers, extra turns or mass land denial found.'
- Given the deck has cards that raise its bracket, when I read the sentence, then it names them and says the lowest bracket they need when that's above the aim.
- Given the card checks are incomplete (no tag data, cards without data), when I read the sentence, then it never gives an all-clear.
- Given things Deck Lab can't judge (combos, speed, intent), when I read the section, then a short note says they aren't checked and that the card checks alone don't establish a bracket.

The printable play sheet keeps the one-line sentence. On the Overview, rule problems lead,
followed by the labelled bracket aim and detected minimum. E9-S06's **What opponents will face**
holds the card-level evidence, including the tutors from E9-S29. [November 30 review](information-hierarchy-2026-11-30.md)

Now: Built on the page 2026-10-15 ([HISTORY.md, Commander pregame summary and card-data dates](../HISTORY.md#commander-pregame-summary-and-card-data-dates-2026-10-15)). Whether it shows without scrolling on a real iPhone is checked with E2-S22.

Evidence:
- `decklab/web/commander-readiness.js`: commanderReadiness
- `decklab/tests/test_commander_readiness_ui.py`: test_clean_summary_is_first_and_distinguishes_aim_from_certification, test_named_raising_cards_and_effects_open_the_existing_viewer, test_missing_tags_and_unknown_names_never_get_an_all_clear_sentence, test_no_target_and_cedh_aim_are_not_invented_classifications

**E9-S06** · Commander table · should · M · built

As a player at the pod facing a stranger's deck, I want to be told before the game about anything un-fun in their deck (Game Changers, mass land denial, extra turns), so that the game is the one I expected at a social bracket.

- Given a Commander deck page, when it has Game Changers, mass land denial or extra-turn cards, then they are listed under 'What opponents will face' in plain words, and the section opens by itself.
- Given none of these is found, when the section shows, then it says none was found among the checked cards; given the effect data couldn't be read, it says that effect wasn't checked.
- Given the section, then it says what isn't checked (combos, speed, intent) and that community tags can miss or over-flag cards.

Two-card combos are E9-S23.

Now: Built 2026-10-15 ([HISTORY.md, Commander pregame summary and card-data dates](../HISTORY.md#commander-pregame-summary-and-card-data-dates-2026-10-15)).

Evidence:
- `decklab/web/commander-readiness.js`: commanderReadiness
- `decklab/lib/stats/commander.py`: _commander_checks
- `decklab/tests/test_commander_readiness.py`: test_missing_tags_never_claim_no_tagged_effects, test_known_effects_keep_existing_lists_and_minimum
- `decklab/tests/test_commander_readiness_ui.py`: test_named_raising_cards_and_effects_open_the_existing_viewer

**E9-S07** · Matt · could · L · built

As a newer player choosing cards for a commander, I want to see what is commonly played with my commander, marked owned, free or to buy, so that I fill the 99 from proven ideas, starting with the pool I already have.

- Given a Commander deck in the editor, when I open its ideas, then I see the commander's commonly played cards from EDHREC with the date they were fetched.
- Given an idea I own a free copy of, when it's listed, then it says so and adds to the deck in one tap.
- Given EDHREC can't be reached, when I open the ideas, then the page says so and the rest of the editor works.

Now (2026-10-28): [EDHREC ideas](../HISTORY.md#edhrec-ideas-for-a-commander-2026-10-28-e9-s07). `python -m decklab.lib.edhrec <deck-id>` fetches the commander's page from EDHREC's JSON (`json.edhrec.com/pages/commanders/<slug>.json`, the slug from the commander's name; two commanders tried in both orders, following the redirect EDHREC sends for the order it doesn't use), keeps it a week in `decklab/data/edhrec/` with the time it was fetched, and prints it grouped by EDHREC's categories with each card's share of decks, marked in the deck, free, in use (never naming the deck) or to buy with its AUD estimate in the deck's own space. Cards outside the commander's colour identity or not legal in Commander are checked again against Scryfall's data and left out, and basic lands are skipped. A failed fetch keeps the older copy (saying why) and isn't retried for 5 minutes; with nothing cached it's a plain message. On the deck page, a Commander deck's Cards tab has **See EDHREC ideas…** (GET `/api/deck/edhrec`, asked only when the sheet opens): the same list and date, filtered to Not in the deck, Free, To buy or All; the marks and prices only for a viewer who sees the space's inventory; and **Consider**, which adds a card to the deck's Considering list (E2-S23) in one save, for whoever may change the deck.
Now (2026-10-29, editor slice): a saved Commander deck's editor has an **EDHREC ideas** tick in the Add panel (`web/editor-edhrec.js`, reusing GET `/api/deck/edhrec`, asked when the tick is first set and again only after a save or a change of deck, profile, route or list). It lists the commander's ideas in EDHREC's order with the fetched date, leaves out cards already in the draft (with a count), and narrows them by the typed name and the colour, type and mana-value filters, 24 at a time; More shows the next ideas not yet listed, so draft changes between pages never skip or repeat one. Each shows its share of decks, and free, in other decks, to buy (with an AUD estimate) or on the way only when the server sent marks, never naming a deck. Picking one adds it to the chosen section as one draft change and Undo step, with nothing saved until Save. Late answers are ignored; EDHREC's own failure wording shows and the plain search keeps working.
Now (2026-10-29, draft commander slice): [the editor's ideas follow the draft's commander](../HISTORY.md#edhrec-ideas-for-the-editors-draft-commander-2026-10-29-e9-s07). GET `/api/deck/edhrec` takes `commander` and `commander2` (exact card names, checked against the card index; 400 for one Deck Lab doesn't know), and the ideas are then theirs: their EDHREC page and colour identity, while the marks, Considering and `sha256` stay the saved deck's, and the hidden deck's 404 and the inventory rule for marks come first as before. The editor sends its Commander section's one or two cards, so a changed or unsaved commander needs no save; with no commander, or more than two, it asks nothing and says why, and a change of commander asks again (a refused one included, or one still being asked, whose late answer is ignored).
Now (2026-10-29, new decks and narrowed pages; built): [a never-saved deck's ideas and EDHREC's budget, bracket and theme pages](../HISTORY.md#edhrec-ideas-for-a-new-deck-and-edhrecs-narrowed-pages-2026-10-29-e9-s07). GET `/api/deck/edhrec` with no `id` takes `commander` (and `commander2`) and `space`, the space checked as a new deck's (the viewer's own by default; a space whose decks they can't see answers 403 as a missing one); the marks count that space's pool with nothing in the deck, only for a viewer who sees its inventory, and there's no `sha256` or Consider. The new-deck editor's EDHREC ideas tick sends it once a commander is in the Commander section. `page` narrows the ideas to EDHREC's Budget or Expensive page, a Commander Brackets page or one of the themes EDHREC lists for the commander (the answer's `pages`), each kept in the cache apart; the deck page's sheet has a **Page** choice, and a page EDHREC hasn't got says so with the choice still there. `python -m decklab.lib.edhrec <deck-id> --page PAGE` does the same.

Evidence:
- `decklab/lib/edhrec.py`: name_slug, commander_slugs, fetch (_one, reduce_page), ideas, main
- `decklab/lib/api/edhrec.py`: edhrec_view (GET /api/deck/edhrec); `decklab/lib/feature_routes.py`
- `decklab/web/deck-edhrec.js`: deckEdhrecSection, openEdhrecSheet, edhrecMarkWords, considerEdhrecCard; `deck.js` cardsParts
- `decklab/lib/api/edhrec.py`: _draft_commanders; `decklab/lib/edhrec.py` ideas(commanders=)
- `decklab/lib/api/edhrec.py`: edhrec_view with no id (drafts._new_space), _page; `decklab/lib/edhrec.py`: page_choices, _themes, fetch(page=), UnknownPage
- `decklab/web/editor-edhrec.js`: editorEdhrecOffered, editorEdhrecPath; `decklab/web/deck-edhrec.js`: drawEdhrecPicker
- `decklab/tests/test_edhrec.py`: NewDeckTests, NarrowedPageTests; `test_editor_edhrec_ui.py` test_a_new_deck_asks_by_its_commander_and_space; `test_deck_edhrec_ui.py` test_the_page_choice_narrows_the_ideas
- `decklab/web/editor-edhrec.js`: editorEdhrecLookUp, editorEdhrecAnswer, editorEdhrecToggle, editorEdhrecDraftChanged, editorEdhrecSide, drawEditorEdhrecNote; hooks in `editor-cards.js` (lookUp, drawSearchControls, searchResultSide, cardData)
- `decklab/tests/test_edhrec.py`, `decklab/tests/test_deck_edhrec_ui.py`, `decklab/tests/test_editor_edhrec_ui.py`

Review note (2026-10-29): left as known limits, not criteria: with a draft commander, "in the deck" and free copies still count the saved Planned list (the editor leaves out the draft's own cards itself); the partner-pair slug order and the narrowed pages' layout are guesses not checked against live EDHREC; the editor has no Page choice (only the deck page's sheet); checked with fixtures only, not in a browser.

**E9-S08** · Matt · must · M · built

As a deck builder working from the shared pool, I want to see the cards I own that fit my commander's colours and aren't held by another deck, so that I build from the pool first and buy only to fill gaps.

- Given a Commander deck in the editor, when I open My collection, then it lists free cards within the commander's colour identity.
- Given the finder's colour filter, when I set it, then results are cards whose colour identity is within those colours.
- Given a card held by another built deck or an intact product of the same space, when the deck page's Cards tab shows it to a viewer who may see that space's inventory, then it's marked 'in <deck>'.

Evidence:
- `decklab/web/editor-cards.js`: deckColours
- `decklab/lib/api/editor.py`: find_cards (scope owned), _fits
- `decklab/web/deck.js`: CARD_FILTERS ('held'), markChips
- `decklab/tests/test_editor_writeup.py`: test_my_collection_lists_free_copies_in_the_decks_colours

**E9-S09** · Matt · should · S · built

As a player new to multiplayer, I want to practise Commander opening hands with the free first mulligan and see how the mana holds up, so that I know when to keep a hand at the table.

- Given a Commander deck's Practice tab, when I deal a hand, then the commander stays out of the library and the first mulligan is free.
- Given practice games, when they finish, then a Multiplayer setup shows the mulligan rate, land drops and colour sources.
- Given the Stats tab, when it counts colour sources, then it uses the 99-card tables with multiplayer rules.

Evidence:
- `decklab/web/hands.js`: manualHandsSection
- `decklab/lib/goldfish/common.py`: SETUPS, SETUPS_BY_KIND
- `decklab/web/practice.js`: mulliganPanel, landDropPanel, practiceColourPanel
- `decklab/lib/stats/colourcheck.py`: _colour_check
- `decklab/tests/test_goldfish.py`: test_commander_free_mulligan_only_in_multiplayer; `decklab/tests/test_stats.py`: test_commander_uses_the_99_card_table

**E9-S10** · Matt · could · M · built

As a deck builder, I want to compare my Commander deck's strength with the household's other Commander decks in 1v1, so that I can tell whether it's roughly as strong as they are.

- Given two Commander decks, when I play a matchup, then Forge plays them as 1v1 Commander and the result says Commander results are indicative only.
- Given a home Commander deck, when I open Against the field, then it is rated against the home Commander decks.
- Given Forge's AI never casts a deck's commander, when the result shows, then it says the result means nothing for that deck.

Pods and bracket fit are E9-S11 and E9-S21.

Evidence:
- `decklab/web/matchups-results.js`: COMMANDER_WORDS, trustPart, caveatLine
- `decklab/lib/forge/field.py`: _field
- `decklab/tests/test_matchups_api.py`: test_commander_decks_play_commander_decks

**E9-S11** · Matt · could · L · partial

As a player going to 4-player pods, I want to start a run of 4-player Commander games from the page against decks of a similar bracket, so that I see how my deck keeps up at the table it will actually sit at.

- Given four Commander decks I may see (my space's, or a public space's) with similar target brackets, when I start a pod run, then Forge plays pods with the seats rotated between batches.
- Given a pod run is going, when I look at the page, then its progress shows in the Forge playing pill.

Evidence:
- `decklab/lib/forge/pods.py`: isolated cold-process samples, shared worker leases, rotated seats, checkpoints and fresh seeds for resumed partial batches
- `decklab/lib/api/forge_pods.py`: four visible Commander lists, recorded target brackets at most one apart, reviewed list/engine key and normal simulation permissions
- `decklab/web/forge-pods.js`: Testing's chooser, explicit Check/Start, saved results and guarded progress/Stop
- `decklab/lib/api/forge_runs.py`: four-seat coordinator visibility and the shared Forge playing pill
- `decklab/tests/test_forge_pods.py`, `test_forge_pods_api.py`, `test_forge_pods_integration.py`, `test_forge_pods_ui.py`, `test_run_recovery_pods.py`: disposable fixtures, no real Forge or household records

Implementation requested by Matt and built in source (2026-11-16), including
explicit recovery, all-four visibility and member export/removal guards. The
game counts are 16, 32, 64 and 128; the starting choices are Planned lists.
This does not claim the targets certify equal power or predict a social table.

Live engine qualification passed through HomeOps (2026-11-18, after the
replay gate): 16 saved games produced 16 winners, with no draw, clock timeout,
AI timeout or failure. The summary was checked against the raw saved outcomes.
Four rotations put each deck in each seat for four games. A real Stop left
one completed game saved, reported stopped and removed its coordinator job.
Resume preserved that game (seed 1,000,000), retried the first batch as attempt
1 with seed 2,000,000 for its remaining three games, and finished the planned
sample without duplicating the retained outcome.

Awaiting: phone, ipad

Left: check the chooser, progress pill and results on the actual household
phone and iPad. API/engine evidence does not qualify those touch/browser views.

**E9-S12** · Matt · should · S · built

As a buyer planning a Commander deck I'll build later, I want its cards kept as a long-term buying plan, so that any shop order can be topped up with them to share postage.

- Given Claude adds the deck's buys with `watchlist set --add --state long_term`, when I open #/shopping, then they show under Long-term plan grouped by deck.
- Given the deck becomes the next one to build, when Claude promotes its rows to ready, then they move to To buy.
- Given an order fulfils queued rows, when it's recorded with `--fulfils`, then the rows drop in the same change.

Evidence:
- `decklab/web/shopping.js`: SHOPPING_STATES, SHOP_QUEUE_STATES, shopQueueRow
- `decklab/lib/inventory/orders.py`: add_order, _fulfil
- `decklab/tests/test_shopping_ui.py`: test_decks_still_missing_cards_and_the_long_term_plan
- `decklab/tests/test_order_fulfilment.py`

**E9-S16** · User1 · could · M · built

As a player back from a Commander night, I want to note how my deck did in each pod, against which commanders, so that we remember what worked and change the deck with the table in mind.

- Given the Game log, when I record a pod game, then I can enter up to four players, the commanders faced (opponents without a Deck Lab deck included) and who won.
- Given recorded pod games, when I open my deck's Game log, then they show apart from 1v1 games at home.
- Given a pod record, when it's saved, then it's one change set in Activity by me, seen only in my space. Making the Game log Public shares the read-only result, not Activity or private opponent labels.

Now: Built 2026-10-28 with E4-S18 ([HISTORY.md](../HISTORY.md#reviewed-commander-pod-records-2026-10-28-e4-s18-e9-s16)). The deck-filtered Game log has separate pod records, private external commander labels and explicit review/Save; results never enter 1v1 totals.

Evidence:
- `lib/api/play_pods.py`, `lib/api/play_records.py`, `web/play-pods.js`: recorded lists or private external opponents in three/four stable seats, winner/draw and corrections.
- `lib/api/activity.py`, `lib/api/activity_summaries.py`, `db/space_remove.py`: one own-space change, generic summary and departure cleanup through the existing guarded workflow.
- `tests/test_play_pods.py`, `test_play_pods_ui.py`, `test_pod_lifecycle.py`: deck filters, privacy/Public projections, review/conflicts, literal labels and private audit fixtures. Real devices, PostgreSQL and a Commander night were not used to qualify it.

**E9-S17** · Space members · could · S · built

As an experienced space member with my own Commander deck, I want to see my deck's Commander checks and bracket, and the household's Commander decks when they're shared, so that games against home's decks and shop nights use decks of similar power.

- Given my deck in my space, when I open its Stats tab, then I see the Commander rules and the minimum bracket.
- Given home has made its decks public, when I open a home Commander deck, then I see its list, stats and bracket but not home's owned or missing counts while home's collection is private.
- Given home's decks are private (the default), when I open a home deck, then it answers as a missing deck.
- Given my deck, when a Commander matchup or field run has been played, then I can read the result; my field is my own space's decks plus public spaces' decks.

Evidence:
- `decklab/lib/permissions.py`: sees_deck, sees_inventory
- `decklab/lib/api/guard.py`: public_deck_spaces, sees_deck
- `decklab/lib/forge/field.py`: _field
- `decklab/tests/test_deck_visibility.py`: test_a_member_gets_only_his_own_decks, test_the_switches_extend_it_with_one_set
- `decklab/tests/test_field_privacy.py`: test_members_field_has_own_and_public_spaces_but_home_field_does_not_auto_add_them

**E9-S18** · Matt · wont · XL · not_wanted

As a player aiming at fun at a social table, I want a measure of whether my deck is fun to play against, so that I could tune for the table's enjoyment, not only for winning.

- Given a Commander deck, when the measure is shown, then it says what it is based on and that it's a guide, not a verdict.

Decided (Matt, 2026-10-19): not wanted: 'fun' has no testable measure, and the bracket sentence and What opponents will face (E9-S05, E9-S06) cover the pregame conversation.

**E9-S20** · Matt · could · M · built

As a player heading to a Commander night, I want to note the bracket we're aiming for at the night and any shop house rules, and see them on our Commander deck pages, so that I can compare our plans with what that table expects.

- Given a home admin, when they record the usual Commander night in Settings (a name, and optionally the venue, the household's target bracket, the published bracket range, house-rule notes and the date checked), then it's saved as one change in Activity; anything left blank stays unknown, and nothing is filled in or guessed.
- Given a home viewer on a home Commander deck page, when a night is recorded, then its aim and published range show beside the deck's own Target bracket, with any difference stated; profiles of other spaces never see it, an admin included.
- Given house-rule notes, when they show, then they're shown as written with the date checked (or 'unknown'), as notes for before the game, not as enforced rules or a claim that the deck fits.
- Given no night is recorded, then nothing extra appears; given the notes can't be read, then the page says so rather than claiming none were saved; and a recorded night's note still shows when the card checks or the deck's inventory figures are unavailable.
- Given someone else changed or cleared the notes since I opened them, when I save, then my older copy can't overwrite theirs; clearing needs a reason and a confirmation.

Decided (Matt, 2026-10-13): one usual-night note, not an events calendar or a live venue feed; venue facts are entered by hand and never seeded.

Now: Built 2026-10-16 ([HISTORY.md, Private household Commander-night notes](../HISTORY.md#private-household-commander-night-notes-2026-10-16)).

Evidence:
- `decklab/lib/state/commander_night.py`: normalize, clear_reason
- `decklab/lib/api/commander_night.py`: view, change, projection; `decklab/lib/permissions.py`: sees_commander_night
- `decklab/web/commander-night.js`: commanderNightPart, commanderNightSettings, saveCommanderNight
- `decklab/tests/test_commander_night_api.py`: test_home_admin_saves_one_change_home_member_reads_and_unknowns_stay_unknown
- `decklab/tests/test_commander_night_ui.py`: test_projection_is_quiet_when_absent_and_defends_home_boundaries, test_concurrent_save_preserves_inputs_and_requires_explicit_reload

**E9-S21** · Matt · could · M · built

As a player reading a pod run, I want each deck's share of wins with a range, so that I don't read too much into a few pod games.

- Given a finished pod run, when I read it, then it shows each deck's share of wins with a range.
- Given pod games don't replay exactly, when I read the result, then it says they're statistics only.

Evidence (2026-11-16):
- `decklab/lib/forge/pods.py`: per-deck win shares and 95% Wilson intervals; draws count in the denominator, clock stops do not, failed batches stay explicit
- `decklab/web/forge-pods.js`: four independent figures, 25% equal-share reference, counts and a statistics-only caveat, separate from all 1v1 results
- `decklab/tests/test_forge_pods.py`, `test_forge_pods_ui.py`: known outcomes, rotation and zero-count/partial samples; real-engine qualification remains E9-S11

**E9-S22** · Matt · could · S · built

As a player who may not be allowed to start simulations, I want to see why beside a pod run's Start, so that I know whom to ask rather than wondering why nothing happens.

- Given the simulations setting, when I'm not allowed to start runs, then the reason shows beside the pod run's Start, in words naming nobody.

Evidence:
- `decklab/lib/api/simulations.py`: view (why_not, used beside the other Play and Start buttons)
- `decklab/lib/permissions.py`: reason
- `decklab/lib/api/forge_pods.py`: the same simulation permission on Start; fresh visibility before permission refusals
- `decklab/web/forge-pods.js`: the reason beside Start, with no names and no automatic run
- `decklab/tests/test_forge_pods_api.py`, `test_forge_pods_ui.py`: paused/admin-only guidance and blocked activation (built 2026-11-16)

**E9-S23** · Matt · should · M · built

As a player bringing a Commander deck to a pod, I want to be told when my list holds both pieces of a known two-card combo, so that I can say so at the table and keep a deck aimed at Bracket 2 within what that bracket expects.

- Given a two-card combo whose pieces are both in the list (commander and deck), when the deck is checked, then What opponents will face names the combo, from a published combo list, with that list's date.
- Given the combo list can't be read, when the section shows, then it says combos weren't checked rather than that none were found.

Decided (Matt, 2026-10-21, every recommended answer in [commander-sources.md](commander-sources.md#matts-calls)): only standalone infinite or game-ending combos raise the minimum to Bracket 3, and a standalone one that destroys lands counts as mass land denial (Bracket 4); locks, draws, near-infinites and combos needing a payoff are listed in softer words ("needs a payoff") and raise nothing; no early-game hint (Spellbook's `bracketTag`, EDHREC's votes); no decklist is ever sent to Spellbook. The words are "holds both pieces of", never a claimed breach.

Now: Built 2026-10-21. `cards update` downloads Commander Spellbook's public export as a step of its own (conditional, kept on failure, never blocking the card index) and reduces it to its Commander-legal two-card combos, matched on the PC by oracle id (the Commander, Companion and Deck sections; a piece that must be the commander only as the commander). Combos of three or more cards, combos needing a card that isn't named, and intent stay unchecked, and the page says so.

Evidence:
- `decklab/lib/combos.py`: update, reduce_export, find, bracket_floor
- `decklab/lib/cards.py`: _update_combos
- `decklab/lib/stats/commander.py`: _combo_check, min_bracket
- `decklab/web/commander-readiness.js`: comboFindings, commanderReadiness; `decklab/web/stats.js`: commanderPanel
- `decklab/tests/test_combos.py`; `decklab/tests/test_commander_readiness.py`: TwoCardComboTests; `decklab/tests/test_commander_readiness_ui.py`: test_a_raising_combo_is_named_in_the_lead_and_listed_with_its_link, test_an_unreadable_combo_list_is_not_checked_and_incomplete

**E9-S24** · Matt · should · M · built

As a player aiming at a bracket, I want to know when the official Commander Brackets or Game Changers list changes, so that a deck checked against an older list isn't shown as fitting when it may not.

- Given the official Brackets or Game Changers list changed after the local card data's date, when a Commander deck is checked, then the checks say the list changed on that date and may be out of date, even when the data is under 7 days old.
- Given the date of the latest official change can't be read, when a deck is checked, then the page says it's unknown rather than that the list is current.

Decided (Matt, 2026-10-21, every recommended answer in [commander-sources.md](commander-sources.md#e9-s24-when-the-official-lists-change)): a daily conditional, gzipped check of Wizards' sitemap is fine; the Commander format page is never fetched (Wizards' terms); a new Commander announcement warns until the card data and the bracket rules are newer than it, even when it changed nothing; the bracket rules are marked as reviewed by setting `constants.BRACKET_RULES_DATE` to the announcement's date.

Now: Built 2026-10-21. `cards update` (so the server's daily card data check too) checks Wizards' sitemap at most once a day, as a step of its own that never fails the update, and keeps the newest Commander announcement (its date from its URL, never `lastmod`) in `decklab/data/scryfall/official_lists.json`; a failed check keeps the last good one. The Commander checks read it from the PC only: they warn while the card data is no newer than the announcement, or the bracket rules are older, and say the date is unknown when no check worked in 7 days. A new post means "announced, may have changed", never "changed".

Evidence:
- `decklab/lib/official_lists.py`: update, newest_announcement, announcement_date, read
- `decklab/lib/cards.py`: _update_official_lists
- `decklab/lib/stats/constants.py`: BRACKET_RULES_DATE
- `decklab/lib/stats/commander.py`: _official, _data_dates
- `decklab/web/commander-readiness.js`: commanderDataNote, officialNotes (also in `decklab/web/stats.js`'s commanderPanel)
- `decklab/tests/test_official_lists.py`; `decklab/tests/test_commander_readiness.py`: OfficialListTests; `decklab/tests/test_commander_readiness_ui.py`: test_wizards_latest_announcement_is_shown_and_never_called_current_unless_checked

**E9-S25** · Matt · could · M · built

As a player building a Commander deck, I want to see combos the deck is one card away from, and whether that card is free in our pool, so that I spot cheap upgrades and know what I'd be adding to the bracket.

- Given a Commander deck, when its Commander checks open, then two-card combos with one piece in the deck and the other in the commander's colours are listed, the missing piece marked free, on the way or to buy.
- Given a deck aimed at a bracket, when a near combo would raise its minimum bracket, then the list says so.

Decided (Matt, 2026-10-27): added from the comparison with Archidekt's Commander Spellbook tab.

Now: built 2026-10-28 ([HISTORY.md](../HISTORY.md#combos-one-card-away-2026-10-28-e9-s25)). `combos.find(..., near=True)` returns the two-card combos with exactly one piece in the main deck (a commander-only piece counts only as the commander, and a missing piece that must be the commander is never offered). The Commander checks keep those whose missing piece fits the commander's colour identity and is legal in Commander (the ban list from the card data), as `bracket.near_combos` (at most 100, most serious first, with the total), each with the deck's minimum bracket if the piece were added (its combo's floor, plus the card itself as a Game Changer, mass land denial or extra turn). The deck page adds an AUD estimate for every reader, whether it's on the Considering list, and, only for a viewer who sees the space's collection, whether a copy is free, on the way, in another deck or to buy. The Stats tab's **One card away** panel lists them free first, says when a piece would put the deck above the bracket it aims for, and offers **Add to Considering** (E2-S23) to whoever may edit the deck.

Evidence:
- `decklab/lib/combos.py`: find (complete two-card combos, E9-S23; `near=True`, E9-S25)
- `decklab/lib/stats/commander.py`: _near_combo_check, NEAR_MAX
- `decklab/lib/api/near_combos.py`: annotate, _availability; `deck_page.py` deck_view
- `decklab/web/deck-near-combos.js`: nearCombosPanel, nearComboItem; `stats.js` statsSection
- `decklab/tests/test_combos.py` (NearTests), `test_commander_readiness.py` (NearComboTests), `test_near_combos.py`, `test_near_combos_ui.py`

Gap: Only two-card combos (Spellbook's three-card combos two pieces away aren't offered); combos beyond the 100 most serious aren't sent, so a free piece among them isn't shown; the in-use state doesn't say which deck holds the copies; the Overview's At the Commander table doesn't mention them.

**E9-S26** · Matt · could · M · built

As a deck builder filling a Commander 99 from the shared pool, I want each role on the Stats tab (ramp, draw, removal, sweepers) to list the free pool cards in the commander's colours that fill it, so that I can top up a thin role with cards we already own.

- Given a Commander deck's Stats roles, when the viewer may see its space's inventory and opens a role, then free owned cards with that role tag inside the commander's colour identity are listed, not already in the deck.
- Given copies held by built decks or intact products, then they are excluded.
- Given the tag file is unavailable, then the panel says tags are unavailable rather than showing nothing.

Evidence:
- `decklab/lib/decks/role_pool.py` (`free_by_role`, `fits`, `MAX_PER_ROLE`): the pure rules. A candidate has a copy free for the deck (`pool.free_copies`: owned and on the way, less other built decks' and intact products' copies; never a basic land), isn't in the list (any section, the commander too, and for a Play-now list with no Commander section the Planned list's commander, whose identity it takes), has a colour identity within the commanders' and is legal in Commander; each role lists at most 10, most-printed first, then by name, and counts the rest. The roles are the Stats tab's (`cards.ROLES`, each card's `roles` in the card index, built from Scryfall's oracle tags with their child tags), so a listed card is one the role's bar would count. It sits beside `lib/decks/swaps.py` rather than in `lib/stats`, which the API tests replace with a stand-in module
- `decklab/lib/api/role_cards.py` (`role_cards`): `GET /api/deck/role-cards?id=&version=target|owned` (`feature_routes.py`), with GET /api/deck/replacements' reading rule (a hidden deck is the missing deck's 404, a product or pairing a 400, then 403 "That collection isn't public." for a viewer who may not see the space's inventory), then 400 for a casual deck or a Commander deck with no commander. Each role says its tag and whether the card data holds it (`cards.info()`'s role tag counts); `tags_available` is false when it holds none. It names no other deck
- `decklab/web/stats.js` (`rolePoolPart`, `rolePoolBody`): **Free cards by role** under the role bars of a Commander deck whose collection the visitor may see (the deck answer's `owned`), asked for once when opened; each role's cards with their free copies and how many are on the way, "None free in the commander's colours.", an untagged role or "Role tags are unavailable" when the card data has no role tags, a refusal's reason, and Try again after any other failure
- `decklab/lib/stats/role_targets.py` (`CATEGORIES`, `SOURCE`, `role_targets`): the template's figures, from "Commander Deckbuilding Template for the New Era", the Command Zone episode 658 (2025-02-18, https://www.youtube.com/watch?v=OSNV6224cHg), checked 2026-10-31: 38 lands, 10 ramp, 12 card advantage, 12 targeted disruption, 6 mass disruption, about 30 plan cards. The episode page names the categories; the numbers come from three written summaries of it (listed in `SOURCE["figures_from"]`), which all give 38/10/12/12/6; note.com gives ramp as 10-12 (12 for a commander costing 4 or more), and for plan cards note.com and farseek give about 30 (the categories overlapping) while the GitHub copy gives about 22, adding to exactly 100. Each category says what Deck Lab counts: lands as the Lands panel counts them, the ramp role, the draw role (narrower than card advantage), removal or counterspell cards that aren't board wipes (the removal tag holds the sweeper tag), the board wipe role (narrower than mass disruption), and nothing for plan cards. `deck_stats` returns `role_targets` for Commander decks (None otherwise), cited as source `command-zone-658`
- `decklab/web/stats.js` (`roleTargetMark`, `roleTargetsPart`): the Ramp, Card draw and Board wipes bars of a Commander deck show their target and Below, At or Above (listed at 0 too), and **Role targets: Command Zone template, episode 658 (2025-02-18)** under the bars lists every category with its target, the list's count, what is counted and "Not counted" for plan cards
- `decklab/tests/test_role_targets.py` (the figures and source, the mapping, counting and status, and `GET /api/deck`'s stats for a Commander deck, its Play-now list, a casual deck and a hidden deck) and `test_role_targets_ui.py` (the bars, the table and a casual deck under Node)
- `decklab/tests/test_role_cards.py` (the rules on test cards, and the API in the fixture sandbox: colour identity, held and on-the-way copies, the Play-now list (one without its commander too), untagged roles and no tags, bad requests, the route, a member's own pool, a public deck without its inventory, no holder named) and `test_role_cards_ui.py` (the panel under Node)

Now (2026-10-31): built. The three criteria were built on 2026-10-29 ([HISTORY.md](../HISTORY.md#free-cards-by-role-on-the-stats-tab-2026-10-29-e9-s26)), and the cited role targets on 2026-10-31 ([HISTORY.md](../HISTORY.md#commander-role-targets-on-the-stats-tab-2026-10-31-e9-s26-role-targets)).

Decided (Matt, 2026-10-31): the role targets come from the Command Zone's deck-building template, cited with its version and date when built; the commander's EDHREC average may show beside it.

Gap: the template's numbers come from written summaries of the episode, not from the episode's own page (which has no numbers); they agree on lands, card advantage and both disruptions, but one gives ramp as 10-12 and one about 22 plan cards rather than about 30. Card advantage and mass disruption are counted more narrowly than the template means them, and plan cards not at all. The commander's EDHREC average per role (which Matt's decision allows beside the targets) isn't shown: the EDHREC cache holds card lists, not role counts.

**E9-S27** · User1 · could · S · built

As a newer player taking a Commander deck to a social night without a phone, I want the printed play sheet to carry the bracket sentence, what opponents will face and the detected two-card combos, so that I can answer the table's questions from paper.

- Given a Commander deck whose bracket answer is loaded, when Print play sheet is used, then an 'At the table' section prints the E9-S05 sentence, the Game Changers, mass land denial, extra turns and combos with the card-data date.
- Given those facts haven't loaded, then the sheet prints that they weren't loaded rather than guessing.
- Given a casual deck, then no Commander section prints.

Evidence of the gap (TODO audit, 2026-10-29): printDeck prints title, list, stand-ins and guide only (no bracket/combo text); E11-S27 offline lists is not_wanted, so paper is the offline route.

Now: built 2026-10-29 ([HISTORY.md](../HISTORY.md#at-the-table-on-the-printed-play-sheet-2026-10-29-e9-s27)). Print play sheet adds an **At the table** part after the stand-ins for a Commander deck, from the shown list's Commander checks the deck page already loaded (no fetch): the Overview's own sentence (the target bracket, the bracket the cards and floor-raising combos imply, and the cards named, as plain text), Game Changers, mass land denial and extra turns (each named, none found, or not checked), the two-card combos the list holds with what each does and whether it needs a payoff or counts for the bracket (or none found, or not checked) with the combo list's date, cards without data, a deck-rules warning, what the checks don't cover, and the card data's dates and freshness notes. When the checks weren't loaded it prints that, never a sentence; a casual deck prints no such part. It reads only the list's own facts, never the one-card-away combos' availability or prices or the household's Commander night. Sideboard plans per opponent for casual decks, the TODO audit's suggested later slice, aren't part of this story's criteria and aren't built.

Evidence:
- `decklab/web/commander-readiness.js`: commanderTableFacts, commanderTableSentence, comboWords, commanderPrintPart (commanderReadiness reads the same facts)
- `decklab/web/deck-tools.js`: printDeck
- `decklab/tests/test_commander_print_ui.py`; `decklab/tests/test_commander_readiness_ui.py` (unchanged, the page's sentence)

**E9-S28** · Matt · could · M · built

As a deck builder choosing the next Commander deck to build from what we own, I want our free legendary creatures ranked by how far the free pool could fill a deck for each, so that I start the deck the pool already supports.

- Given the Collection page's More, when I open Commanders we could build, then it lists each free creature that may be a commander (Scryfall's commander legality and E9-S02's eligibility rules, partners and backgrounds included), with the free pool's cards in its colour identity counted by E9-S26's role targets (ramp, draw, removal, sweepers, lands) and a coverage figure, best first.
- Given a candidate, when I open it, then it shows the free cards by role, says which roles fall short, and offers New deck from it and See EDHREC ideas (E9-S07's cached list, fetched on demand, never for every candidate at once).
- Given a card held by a built deck or an intact product, then it isn't a free candidate, though its row may say which deck holds it.
- Given a viewer who may not see the space's inventory, then the control is absent; a member sees it for their own space.

Built (2026-11-04): the first slice. The Collection page's More, **Commanders we could build…** (`web/commander-candidates.js`), lists every card with a copy free in the space that may be a commander alone (`lib/stats/commander.py`'s `_can_be_commander`) and is legal in Commander, ranked by `lib/decks/commander_pool.py` (`candidates`): the free cards in its colour identity counted by name for the Command Zone template's ramp, card advantage, targeted and mass disruption (`lib/stats/role_targets.py`'s CATEGORIES, as the Stats tab counts them), each up to its target, as a share of 40; free non-basic lands shown but not counted (basics fill them), plan cards not counted, the free non-land cards breaking ties. A candidate with a partner ability says so. Opening one shows each category beside its target and which fall short. `GET /api/commanders/candidates?space=&limit=` (`lib/api/commander_candidates.py`) follows the Collection page's reading rule (403 for a viewer who may not see the space's inventory, so a member sees it for their own space) and names no deck holding copies. Tests: `decklab/tests/test_commander_candidates.py`, `test_commander_candidates_ui.py`. See [HISTORY.md](../HISTORY.md#commanders-we-could-build-2026-11-04-e9-s28-first-slice).

Built (2026-11-04): the second slice. Opening a candidate asks `GET /api/commanders/candidate?name=&space=` (`lib/api/commander_candidates.py`, `commander_pool.cards_for`), the same reading rule, and lists its free cards by name under each template category (the lands' are its free non-basic lands), with how many each is short, then the free non-land cards that fit no counted category; each list most-printed first, at most 40, the rest counted. It offers **New deck from it**, the new-deck editor with the card as its commander and title in the candidate's space (`#/new?kind=commander&commander=`, `editor-import.js`'s `startFromCommander`: one change, one Undo step; a new-deck draft already holding cards is kept and says so), shown only to a viewer who may add decks there, and **See EDHREC ideas…**, the deck page's sheet asked for that commander and space (`/api/deck/edhrec?commander=&space=`, as the new-deck editor asks), only when opened. Tests: `test_commander_candidates.py`, `test_commander_candidates_ui.py`, `test_commander_start_ui.py`. See [HISTORY.md](../HISTORY.md#commanders-we-could-build-by-name-with-new-deck-and-edhrec-2026-11-04-e9-s28-second-slice).

Built (2026-11-05): the third slice. Pairs of free cards that may be two commanders together are rows of their own, ranked with the single candidates by the same coverage over the union of their colour identities (`lib/decks/commander_pool.py`'s `pairs`). The pairing rules are the Commander checks' own (`lib/stats/commander.py`'s `_pairing`, each half able to lead or being the Background a "Choose a Background" commander takes): partner, partner with, partner—[text] such as Friends forever, Choose a Background and Doctor's companion. Both need a copy free. The work is bounded: at most 200 cards are tried as halves (most-printed first) and the best 100 pairs kept, and the answer's `pairs` (`found`, `left_out`, `untried`) and the sheet say what was left out. Opening a pair (`GET /api/commanders/candidate?name=&partner=`) shows both cards and their free cards by role. **New deck from it** starts the editor with both commanders (`#/new?kind=commander&commander=&partner=`, `startFromCommander(name, partner)`: one change, one Undo step), and **See EDHREC ideas…** asks for the pair (`commander2`). A card that may lead whose every copy a built deck or an intact product holds is a held row (`commander_pool.held`). Held rows are listed apart after the free ones under "Held by a deck", each counted against the free pool only, and never mixed into the ranking. Each names the decks holding it as the Collection page names holders (`collection._holders`: a deck the viewer may not see is "one of the home decks", a product only to home's record readers). Opening a held row shows it too. The reading rule is unchanged (403 first). Tests: `test_commander_candidates_pairs.py`, `test_commander_candidates.py`, `test_commander_candidates_ui.py`, `test_commander_start_ui.py`. See [HISTORY.md](../HISTORY.md#commanders-we-could-build-pairs-and-held-commanders-2026-11-05-e9-s28-third-slice).

**E9-S29** · Matt · should · S · built

As a player bringing a deck to a social bracket, I want the bracket check to count the deck's tutors, so that the one part of the official bracket text the page says it doesn't check is checked.

- Given a Commander deck, when its Stats tab shows Minimum bracket and the Overview its bracket sentence and What opponents will face, then they list the tutors found (cards whose oracle tag is a tutor, with the date of the tag data) and say what the current official bracket text says about tutors at the target bracket, read from the official list source E9-S24 keeps, never from a remembered rule.
- Given the tag data or the official text can't be read, then the check says tutors weren't counted, as it does for mass land denial and extra turns.
- Given a tutor count, then nothing is blocked: it informs the sentence, and the Checks panel warns only where the official text sets a number.
- Given a casual deck, then nothing changes.

Built (2026-11-02): the first slice. `lib/stats/tutors.py` counts a card as a tutor when Scryfall's oracle tags put it anywhere under `tutor`, other than only under `tutor-land` (land searches, named apart; the `tutor-to` tags never make a land search a tutor), through a new `cards.tag_branches`; `commander.py` adds `bracket["tutors"]`, and the Stats tab's Minimum bracket shows "Tutors found: N", the cards and the tag data's date. It never raises the minimum bracket or blocks anything. Without the tag file the reasons say tutors weren't counted, with mass land denial and extra turns; a file without a `tutor` tag says so too. Casual decks are unchanged. Left: the Overview's bracket sentence, What opponents will face and the printout; what the official bracket text says about tutors (Deck Lab keeps only the announcement's date and link, not its text); and a Checks warning where that text sets a number. Tests: `decklab/tests/test_stats.py`, `test_stats_tutors_ui.py`. See [HISTORY.md](../HISTORY.md#tutors-counted-in-the-bracket-check-2026-11-02-e9-s29-first-slice).

Built (2026-11-04): the second slice. The Overview's At the Commander table names the tutors found at the end of its bracket sentence (as card links), What opponents will face has a Tutors line (the names, none found, or not counted when the tag data can't be read) with a note that land searches aren't counted and tutors don't change the bracket, and the printed play sheet's At the table carries the same sentence and line as text. Tutors never change the lead's words, the bracket or whether What opponents will face opens; an answer without tutors (an older server) says nothing about them. Tests: `test_commander_readiness_ui.py`, `test_commander_print_ui.py`. See [HISTORY.md](../HISTORY.md#tutors-named-on-the-overview-and-the-printout-2026-11-04-e9-s29).

Built (2026-11-05): the official text. `constants.BRACKET_TUTORS` keeps Wizards' wording on tutors, read 2026-11-05 from the Commander Brackets Beta Update of 2025-10-21, which removed the tutor restrictions from every bracket ("rely on Game Changers to catch the most efficient tutors"); only Bracket 4's "Players expect" list names tutors, and the 2026-02-09 update doesn't mention them. `stats.tutors.tutor_rules` adds `bracket["tutor_rules"]`, "not known" while Wizards' latest Commander announcement (E9-S24) is newer than the wording's `reviewed_through` or its date is unknown. The Stats tab's Minimum bracket, the Overview's What opponents will face and the printout quote it at the target bracket. The text sets no number, so there is no Checks warning and nothing is blocked. Upkeep: re-read `BRACKET_TUTORS` after a new Commander announcement. Tests: `test_commander_readiness.py`, `test_commander_readiness_ui.py`, `test_commander_print_ui.py`, `test_stats_tutors_ui.py`. See [HISTORY.md](../HISTORY.md#the-official-bracket-text-on-tutors-2026-11-05-e9-s29).

**E9-S30** · Matt · could · S · built

As Matt, building a Commander deck towards a target bracket, I want a Game Changer mark on a card before I add it, so that I see its bracket cost while choosing, not a moment later in the Checks panel.

- Given a Commander deck's editor, when the finder, EDHREC ideas, My wishlist ideas or Considering rows list a card Scryfall flags as a Game Changer, then the row carries a Game Changer chip that doesn't move the quantity stepper.
- Given the draft's last check holds its bracket, when adding the card would take the Game Changer count past a bracket's limit and above the Target bracket, then the chip says it would put the deck at Bracket N, above its target; the live check stays the authority.
- Given a casual 60-card deck, then no chip shows anywhere (E2-S21).

Gap: the shared card JSON has no game_changer field, though the card index stores it, so no picker can mark a card before it's added. E9-S03's live check names the Game Changers seconds after adding, E9-S25 covers combo pieces one card away, and the finder's stepper and the EDHREC and wishlist ideas already handle cards in the draft. From the product review of 2026-11-10, compared with Table Commander, Moxfield and Archidekt.

Built (2026-11-10): the whole story. `_card_json` carries `game_changer`; a Commander draft's checked bracket carries `with_game_changer` (from `stats`' new `minimum_with_game_changer`). `editor-cards.js`'s `gameChangerChip` marks flagged cards in the finder, EDHREC ideas, My wishlist (all through `searchResultSide`) and Considering rows (`markEditorConsideringRows`), outside the quantity stepper. From the last check's Planned-list bracket it says "would put the deck at Bracket N, above its target" when one more Game Changer would pass a bracket's limit and the Target bracket, and is redrawn after every check (`syncGameChangerChips`). A 60-card deck shows no chip. Nothing left. Not looked at in a real browser (Node DOM fixture tests only). Tests: `test_game_changer_chip.py`, `test_editor_game_changer_ui.py`. See [HISTORY.md](../HISTORY.md#a-game-changer-chip-on-commander-picker-rows-2026-11-10-e9-s30).

First slice: add game_changer to `_card_json` in `decklab/lib/api/card_lookup.py`, draw the chip in `decklab/web/editor-cards.js` from the bracket `editor-save.js` holds, and reuse it in `editor-edhrec.js`, `editor-wishlist.js` and `editor-considering.js`, with an API test and a UI test.

**E9-S31** · Matt · could · M · built

As Matt, taking a deck to a social Commander night, I want the page to say which cuts would bring the counted minimum bracket down to the deck's Target bracket, so that fixing a deck that reads too high is a quick swap I can test.

- Given a Commander deck whose minimum bracket is above its Target bracket, when I open its Stats tab or Overview, then a To fit Bracket N list gives the fewest cuts from the counts the minimum uses, such as any 1 of these 4 Game Changers, and says the counted minimum would then be N, never that the deck is Bracket N.
- Given the tag or combo data can't be read, then it says it can't work this out, never an all-clear.
- Given a viewer who sees the space's inventory and may edit the deck, then each card to cut offers E3-S25's free replacements and Test this swap, leaving out or marking any that would raise the minimum again.

Gap: nothing works out the cuts. The cards and combos behind the minimum are already named (E9-S03, E9-S05, E9-S06, E9-S23), and E3-S25 and E9-S26 supply replacements. A fast-mana line is left out, being close to the early-game hint declined on 2026-10-21 (E9-S23). From the product review of 2026-11-10, compared with ScrollVault, Table Commander and DeckCheck.

First slice: a pure `bracket_fixes` beside `min_bracket` in `decklab/lib/stats/commander.py`, then the list in `decklab/web/stats.js` and `decklab/web/commander-readiness.js`, reusing `decklab/web/deck-swaps.js` for replacements.

Built (2026-11-11): Stats and Overview show an exact bounded minimum-cut plan for the counted floor, with overlapping combo pieces and compact any-K-of-N Game Changer choices. Unknown or malformed inputs and exhausted search remain unavailable. Permitted inventory editors select a concrete option, freshly check free replacements against all selected cuts and see unsafe/unknown candidates disabled. Commander/Companion replacements are explicit section changes; Test also requires the whole single swap to pass existing rules. Public/read-only views carry no raw text receipt. Scoped reload and fresh receipt checks preserve local drafts and ordinary Check/Save/Start gates.201 focused tests pass (one existing qualification skip), plus66 replacement/privacy/legacy-swap/HTTP checks; ten strict Chromium smoke states pass with clean completion/cleanup. These are fixtures, not real Commander games or device acceptance.

**E9-S32** · Matt · could · M · built

As Matt, practising a Commander deck, I want the goldfish to report when the commander is cast and to count the mana sources it still skips, so that I know how often the commander is out on time and artifact-ramp decks stop reading as short of mana.

- Given a Commander deck's practice result, then each setup shows commander cast by turn N (by turn, the average turn, and never), per commander for a pair, worded as the earliest affordable turn, not advice.
- Given one-shot sacrifice mana, charge-counter rocks, abilities that tap another creature, or rocks that don't untap, when a class is modelled, then its cards move from What isn't counted to the cards read in a special way, each class behind its own fixture.
- Given a deck with E2-S24 categories, when I pick a category, a count and a turn, then the result gives the rate of games with at least that many of its cards cast by that turn.

Gap: the engine already casts the commander and the page names the cards it doesn't model (E3-S04), but the cast turn shows only through the first big spell, the named source classes aren't counted, and the goldfish doesn't read categories (E3-S24 gives a draw chance only). From the product review of 2026-11-10, compared with Salubrious Snail and Playgroup.gg.

First slice: the cast turn only. Record it in `decklab/lib/goldfish/engine.py`, report it from `decklab/lib/goldfish/results.py` with a new cache version, and a panel in `decklab/web/practice.js`.

Built (2026-11-11): Practice cachev6 records each commander's independent first affordable cast by turn, mean among games with a cast and not cast by the horizon, under the fixed model's choices rather than play advice. Physical-copy category histograms answer category/count/turn milestones without rerunning or changing seed/play choices; unresolved category data remains unknown. Explicit finite self-sacrifice, charge-counter (including supported smallest-producing kicker/Sunburst/banked-release forms), helper-creature and no-normal-untap sources track costs/body/tap/charge state through cloned plans and selected-turn adoption. Ready ordinary mana creatures cannot double-pay helper costs; unsupported modes stay noted. Each class has conservation fixtures, including front-face bodies and exact bounded Sunburst mask coalescing. Fixed chunks/integer merges preserve one/many-worker results.207 combined source/API/UI/route cases pass;26 latest what-if/UI/resources/metrics cases pass after a conservative missing-metric screen guard. Diagnostic8 strict Chromium cases passed with cleanup; final24-case stable capture remains to run. No actual database, household record, Forge run or service changed.

**E9-S33** · Matt · could · M · built

As Matt, bringing a deck to the shop's Commander pods, I want the three-card combos my deck fully holds listed beside its two-card ones, so that I know about them before an opponent points one out.

- Given a Commander deck holding all three named cards of a Commander Spellbook combo with no unnamed pieces, when I open What opponents will face, the Stats tab or the printed play sheet, then it is listed under a Three-card combos heading, capped with a total, and a commander plus two cards counts as a commander plus one does now.
- Given a three-card combo, then it never raises the minimum bracket, and the page says so; the note on what isn't checked now says four or more cards.
- Given a three-card match that is a two-card combo plus a spare piece, then it isn't listed twice.
- Given the combo data can't be read, then it says three-card combos weren't checked.

Gap: the local reduction keeps only two-card combos (E9-S23), and One card away (E9-S25) stays two-card. No early-combo flag is part of this: Matt decided on 2026-10-21 (E9-S23) to show no early-game hint, so reviving one needs Matt's decision. From the product review of 2026-11-10, compared with Commander Spellbook's Find My Combos and Table Commander.

First slice: let `decklab/lib/combos.py` reduce and match three pieces into a separate lazily loaded file, add `three_card_combos` in `decklab/lib/stats/commander.py` outside `min_bracket`, and add the heading in `decklab/web/commander-readiness.js` and `decklab/web/stats.js`.

Built (2026-11-11): explicit card-data update reduces the cached public export into a separate three_card.json; page reads load it lazily without a fetch. Only complete Commander-legal three-named-piece recipes with one copy each and no templates/unreleased pieces match, respecting commander-only requirements. A pair achieving all the triple's named outcomes suppresses the spare-piece recipe; a necessary third payoff with a new result remains. Stats, What opponents will face and the printed sheet show a separate Three-card combos heading, total and capped25 findings, cached date, unavailable states and explicit no-bracket/no-early-timing wording. Triples never enter min_bracket or cuts. Missing pair data also withholds a positive deduplicated triple claim.164 focused combo/stats/readiness/print/default checks pass, and both complete historical inventory golden cases pass. Narrow compatibility removes only exact role-derived category proposals and the exact unavailable-triple default; real triple facts, wrong labels and all counted bracket values still compare. No actual metadata download, deck write, inventory read or game was run for this story.

**E9-S34** · Matt · should · M · built

As Matt, heading to the shop's Commander night, I want one list of home's Commander decks showing each deck's counted minimum bracket against the night's recorded aim and range, whether it's built, its stand-ins, when its box was last checked and when it was last played, so that I pick a deck that fits the pod without opening every deck page.

- Given a recorded Commander night, then the list sorts home's Commander decks (no trials or retired decks) into fits, above the aim (naming the cards that decide the minimum) and unknown; a built deck is judged on its built version.
- Given unread card data, tags or combos, or no recorded night, then a deck is unknown, never shown as fitting.
- Given a viewer, then only decks they may see are listed, and stand-ins and the box-checked date only to inventory readers.
- Given a deck whose checks don't finish in time, then it's listed as unknown.

Built (2026-11-12): Commander night has **Show the line-up** after Tonight's pairs, for the home profiles (`GET /api/commander-night/lineup`, `lib/api/commander_lineup.py`, the pure `lib/commander_lineup.py` `lineup()`). It sorts home's Commander decks into Fits the night (the counted minimum at or below the lowest of the night's limit, the household aim and the top of the published range), Above the aim (naming the cards that decide the minimum) and Unknown (no recorded night, aim or range, an unknown card, unread tags or combos, a failed check, or checks that didn't finish within the 20-second budget); Unknown is never shown as fitting. A built deck is judged on its built list, any other on its Planned list; trials, products, pairings and retired decks aren't listed, and decks follow `guard.visible_decks`. Each deck shows whether it's built, its target bracket, its stand-ins (inventory readers only), its box-checked date (home record readers only) and when it was last played. Nothing is fetched or saved. Tests: `test_commander_lineup`, `test_commander_lineup_api`, `test_commander_lineup_ui`. A check already running isn't interrupted when the budget runs out, so the answer can be late by that check's time, but it never gives that deck a verdict.

**E9-S35** · Matt · should · M · built

As Matt, taking a Commander deck to pods of strangers' decks, I want the Stats tab to count what my interaction can hit (creatures, artifacts, enchantments, planeswalkers, any nonland permanent, graveyards, spells on the stack), targeted or mass, and how much is instant speed, so that I notice before the night that the deck has no answer to an artifact or graveyard deck, and can fill the gap from the pool.

- Given a Commander deck, then Stats lists each kind with its card names, split into targeted and mass and into instant and sorcery speed.
- Given a kind whose tag the card data lacks, then it says "not checked", never zero; with no tag file at all, the panel says why.
- Given a 60-card deck, then the panel isn't shown in this slice.

Built (2026-11-12): the Stats tab of a Commander deck lists the cards that can deal with creatures, artifacts, enchantments, planeswalkers, any nonland permanent, graveyards and spells on the stack, each split into targeted, mass or not split, and by instant, sorcery or on-a-permanent speed (`lib/stats/answers.py`, `web/deck-answers.js`), read from Scryfall's oracle tags through `cards.tag_members`, which now remembers tags the file lacks and takes `missing_ok`, so the 16 tags take one parse. A kind whose tag the data lacks says "not checked", never zero, and with no tag file the panel says why; 60-card decks get no panel. The tag names were checked against the real oracle tags file on 2026-11-12 and indexed in `reviewed.py`. Not covered: suggesting cards from the pool to fill a gap, and a panel for 60-card decks.

**E9-S36** · Matt · should · M · built

As Matt, aiming our Commander decks at a bracket, I want to see which cards became or stopped being Game Changers, or were banned or unbanned in Commander, when the card data last changed, and which of our decks hold them, so that I know which decks to re-check before the next night.

- Given a card-data update that changes a card's Game Changer flag or Commander legality, then Deck Lab keeps that change with both data dates.
- Given a kept change, then a read-only view lists the cards and the Commander decks the viewer may see that hold them, with each deck's counted minimum on today's flags.
- Given the old card data can't be read, then no change is claimed; given saving the change fails, the update still succeeds.

Built (2026-11-12): `official_lists.diff_official(old, new)` compares the Game Changer flags and Commander legality of the old and new indexes. `cards._update_index` reads the old flags before `write_index` overwrites them, and `record_changes` atomically saves the last change that wasn't empty, with both data dates, to `decklab/data/scryfall/official_changes.json`. An old index that can't be read claims no change, and a failed save is logged without failing the update. The read-only `GET /api/official-changes` (`lib/api/official_changes.py`, filtered by `guard.deck_reader`, trials left out) lists the changed cards with the Commander decks the viewer may see that hold them (each deck's Built version, else its Planned list) and each deck's counted minimum bracket on today's flags; the Decks page shows it read-only (`web/library-official.js`). Tests: `test_official_changes.py`, `test_library_official_ui.py`.

**E9-S37** · Matt · could · M · built

As Matt, sitting down across from a commander I don't know, I want to open that card in Deck Lab and see whether it's a Game Changer and which known two-card combos it is a piece of, from the combo list already on the PC, so that I know what to watch for without sending anyone's decklist anywhere.

- Given any card opened in the card viewer, then it shows a Game Changer chip when it is one.
- Given the cached two-card combo list, then the viewer has a collapsed "Known two-card combos with this card (N)" part: each other piece, whether it must be the commander, its bracket floor and a Commander Spellbook link, with the list's date and credit, capped at 25 with the total.
- Given the list is missing or unreadable, then it says combos weren't checked, never "none".
- Given the lookup, then no deck, space or network fetch is involved.

Built (2026-11-12): `combos.with_card(oracle_id)` gives the two-card combos a card is a piece of, from the cached list alone, ordered as `find()` orders them, raising `ComboListError` when the list can't be read. The public read-only `GET /api/cards/combos?name=` (`lib/api/card_combos.py`) answers the card's exact name, `game_changer` and `checked`, and when the list was read its date, version, credit and total with at most 25 combos (other pieces, which must be the commander, up to three results, the bracket floor and a Commander Spellbook link); it reads no deck, space, profile, inventory or network. The card viewer shows a Game Changer chip and a collapsed "Known two-card combos with this card (N)" part with the cap line, date and credit; an unread list says combos weren't checked, never none, and a failure is retried on the next opening. Tests: `test_card_combos`, `test_card_viewer_combos_ui`. Not covered: a real browser pass and the live combo list.

**E9-S38** · Matt · could · S · built

As a Commander builder checking a list in the editor, I want the bracket box to say each thing once in clean sentences, so that I can read the verdict at a glance before a shop night.

- Given a list with no Game Changers, then "No Game Changers" appears once.
- Given a target bracket, then it's its own sentence ("Target bracket: 2."), and no label shows nested brackets such as ") (".
- Given Compare's bracket row, then "today's lists" is in the row's heading, not appended to the label.

Built (2026-11-12): the editor's bracket box drops its own "No Game Changers." when the server's reason already starts with it, and the target is its own sentence ("Target bracket: 2."), so no label shows ") (". Compare's In brief heading reads "Bracket (today's lists)" when any side is a saved revision or a precon, and `ui_review/compare-baselines.js` still finds that text. Test: `decklab/tests/test_bracket_wording_ui.py` (Node).

<a id="e9-s39"></a>

**E9-S39** · Matt · should · L · built

As a Commander player building from my collection, I want to pick a commander or pair, keep my theme cards, and review a first draft I can sleeve tonight.

- Given an eligible commander or pair, the draft aims for 100 cards including its commanders. It explains its choices and shows any open slots when the pool falls short.
- Given a card with multiple roles, it can help each relevant role while occupying one physical slot. The selection respects colour identity, Commander legality, available copies and cards already committed elsewhere.
- Incoming cards cannot fill tonight's deck. The preview identifies any ordinary basics it draws from the assumed supply.
- I can lock eligible theme cards and review the resulting proposal before applying it to the editor. Applying is one local Undo step, and saving uses the existing deck editor.

Built (2026-11-20): Collection's **Commanders we could build → Build from cards free tonight** opens the new editor's preview. Picks show their reasons, role coverage, land sources and open slots. Roles can overlap. Spell selection uses creature types shared with the commander or locks, available cached EDHREC inclusion, and mana values. The normal deck checks remain available for the resulting list. See [Commander draft selection](../lib/decks/commander_draft.py) and its [request and selection tests](../tests/test_commander_draft.py).

Selection also considers specific abilities in the commander’s rules text. Examples include artifact casts, creatures meeting a printed power threshold, creating matching tokens, and cards leaving the player's graveyard. A five-precon [study of ten public pools](commander-starter-study.md) records which picks changed, which role gaps remained and where the revised draft still passed useful cards.

---

<a id="e9-s40"></a>

**E9-S40** · Matt · should · M · partial

As a Commander player upgrading a precon for social play, I want a few paired cuts and additions that serve a goal, so that I can make a useful change and know what it means for the next game.

- Given a saved Commander deck and its selected stock precon, when I choose a goal such as smoother mana or more interaction, then I can review paired cuts and additions for my current list. Each pair shows the reason, the trade-off, the copies I can use and any impact on the deck's Commander checks or target bracket.
- Given I choose a proposal, then it opens a reviewed editor draft that keeps the commander and 100-card list. I can check and save it or explicitly test the change through the existing Testing workflow.

**Gap.** Compare already shows the differences from a stock list (E1-S30), and Commander has EDHREC ideas and cuts (E9-S07 and E2-S28). The goal-based small-swap workflow (E2-S33) serves casual 60-card decks. A player upgrading a precon still has to pair the cuts and additions themselves. [EDHREC precon upgrade guide](https://edhrec.com/guides/how-to-use-edhrec#precon-upgrades)

**First slice.** Start with one goal and a small set of paired swaps for a current saved list. Reuse the existing stock-list picker, Commander checks, pool review and editor draft. Qualify the proposals in fixtures and ask a player to review them for a precon they are tuning.

**Now (2026-11-21).** Compare with a published precon, then choose Find early interaction. The review uses the saved Planned list and free copies, shows each trade-off and checks the resulting list. Review in editor or Test this change opens the same proposed draft for a final review.

Awaiting: player review

## E10: Members, access and privacy

Who Deck Lab's profiles are, where each one's cards and decks live, and who may see or change what. Matt (admin) and User1 share the home space. User2, User3, User4 and User5 (`user5`, the template for every member) each have their own space and sign in through decklab.example.com. Each space's collection, decks and games, and each kit owner's accessories, are private until the owner makes them Public. That grants read-only access to configured profiles through Cloudflare Access and to trusted home-network visitors, including visitors who have yet to pick a profile. Admins follow the same read rules as everyone else. The command line can read every space and follows the documented relay limits. [Member template](member-template.md) · [Privacy by default](privacy-by-default.md)

Open: E10-S18, E10-S41.

**E10-S01** · Matt · must · L · built

As Matt, the household's admin, I want each person's cards and decks kept apart from the home's shared pool and from each other, so that owned-vs-needed, in-use counts and tokens are worked out per physical collection, and nobody's cards get mixed up.

- Given User2's profile has space `user2`, when a deck is made in his space, then its id is `user2/<kind>/<slug>` and its owned-vs-needed table counts only User2's collection.
- Given a home receipt is applied, when deck tables refresh, then no deck in a person's space is rewritten.
- Given a person's space, when its pool is worked out, then nothing is ever on the way (there are no orders, products or watchlist there).
- Given a person's deck, when a save adds Played by, Sleeves or Deck box, then the save is refused.

Evidence:
- `decklab/lib/pool.py`: load_pool, _load_person_pool
- `decklab/lib/inventory/refresh.py`: spaces_of
- `decklab/lib/inventory/ops_decks.py`: HOME_ONLY
- `decklab/lib/spaces.py`: split_deck_id

**E10-S02** · User1 · must · M · built

As User1, a home member, I want to change my own decks, wishlist and settings and home's collection and tokens, while Matt's and the house's ('either') decks stay his to change, so that I can tweak my decks without worrying about breaking his.

- Given User1 saves a home deck Played by wife, then the save succeeds and Activity shows it as User1's.
- Given she opens a deck Played by user or either, then Edit is replaced by Try a change, and POST `/api/deck/save` answers 403 'You can change the home decks played by you.'
- Given she saves home's collection or tokens, then it succeeds as one change by User1 (E10-S43), while receipts, orders and products answer 403 'Only an admin can change the receipts.' (orders, products).
- Given she records a game, when one of its decks is one she may change, then it saves; otherwise it's refused with 'A game you record needs one of your decks in it.'

Evidence:
- `decklab/lib/permissions.py`: _deck_reason, reason, _ADMIN_WORDS, SPACE_ACTIONS
- `decklab/web/core.js`: canEditDeck
- `decklab/web/editor-deckpage.js`: Try a change
- `decklab/tests/test_api_permissions.py`: DeckRouteTests, AdminRouteTests

**E10-S03** · Matt · must · M · built

As Matt, the household's admin, I want whoever is picked on the home network to have the same rights as through the tunnel, so that a slip on a shared device can't change home's records or someone else's deck.

- Given User1 is picked at home, when she saves a deck Played by user or applies a receipt, then it is refused with the same reason as remotely.
- Given a home-network request names User2 or User5 (header, `?profile=`, `?viewer=` or a body's profile), then it answers 403 'Sign in through decklab.example.com' (E10-S35).
- Given a script on the PC (loopback, `X-Deck-Lab-Script: 1`, no viewer) writes, then it passes; any other request naming nobody is refused.
- Given a refused save, then the answer holds only `{"error"}`, nothing of home's.

Decided (Matt, 2026-10-13): the picked profile is trusted rather than a login, so the home network's rules stop slips, not a deliberate lie; only home profiles can be picked there.

Evidence:
- `decklab/lib/permissions.py`: reason, is_admin
- `decklab/lib/access.py`: SIGN_IN_OUTSIDE, script
- `decklab/lib/server_http.py`: _is_script
- `decklab/lib/api/settings.py`: _writer
- `decklab/tests/test_script_rule.py`: HomeListenerTests, ScriptRuleTests

**E10-S04** · User1 · must · M · built

As User1, sharing a household device with Matt, I want to say who I am quickly, and have the device ask again after it has been put down, so that my saves and game records are labelled as mine and I see my own wishlist and sleeves, not Matt's.

- Given the page is opened on the home network, when no one is chosen, then the 'Who are you?' screen lists the home profiles with the last choice first.
- Given the tab has been in the background for more than 30 minutes and 'This is my device' isn't ticked, when it comes back, then the chooser shows again.
- Given unsaved edits in the editor, when Switch person is chosen, then the page asks before switching.
- Given 'This is my device' is ticked in the avatar menu, when the tab returns after hours, then it opens as that person.

Decided (Matt, 2026-10-13): User1 mostly uses her phone, where 'This is my device' keeps her picked; the story stays written for a shared device.

Evidence:
- `decklab/web/app.js`: switchProfile, AWAY_MINUTES, backFromAway, drawWho, homeProfiles
- `decklab/web/shell.js`: isMyDevice, toggleMyDevice

**E10-S05** · User1 · must · L · built

As User1, away from home, I want to reach Deck Lab with just my email, no password to remember, so that I can check whether my cards have come or look at my deck from my phone anywhere.

- Given her email is in the Access policy and in her profile's emails, when she enters the one-time code at decklab.example.com, then Deck Lab opens as User1 with 'Signed in as User1' and no chooser.
- Given the login lasts a month, when she returns within it, then she isn't asked for a code again.
- Given she is signed in remotely, when the page loads, then nothing offers to switch to another person.

Now: the second criterion is Cloudflare's configuration, checked by hand in the Zero Trust dashboard.

Evidence:
- `decklab/lib/access.py`: me, NOT_SET_UP
- `decklab/web/app.js`: chooseProfile ('Signed in as')

**E10-S06** · Matt · must · M · built

As Matt, the household's admin, I want only people with a set-up email to get in from the internet, and anything doubtful refused, so that the household's decks, collection and wishlists aren't open to strangers.

- Given a visitor passes Cloudflare Access with an email no profile lists, when any page or API is requested, then Deck Lab answers 403 'This email isn't set up in Deck Lab'.
- Given a request carries Cloudflare headers or the public hostname, when it reaches the home listener on 8642, then it is refused with 421.
- Given the tunnel's config.yml routes anywhere but Deck Lab's tunnel listener, when the server starts, then the tunnel isn't started and `homenet status` reports it.
- Given a profile's email changes, when Activity shows it, then the row reads 'An email address changed', without the address.

Decided (Matt, 2026-10-18): members outside the household, starting with User5, get in the same way, one exact email in the Access policy and their profile, never a whole domain.

Evidence:
- `decklab/lib/access.py`: NOT_SET_UP
- `decklab/lib/server_http.py`: TUNNEL_ONLY
- `decklab/lib/tunnel.py`: ingress_problems
- `decklab/lib/homenet/commands.py`: check_tunnel
- `decklab/lib/api/activity.py`: EMAIL_CHANGED

**E10-S08** · Space members · must · M · built

As User2, User3 or User4, with my own space, I want to change my own collection, tokens, decks and wishlist and nothing of anyone else's, so that I can keep my cards up to date without any risk to the household's.

- Given User2 is signed in, when he imports a ManaBox export on `#/collection?space=user2`, then it applies to his space as one change by User2.
- Given home's decks are private, when he opens a home deck's address, then it answers as a missing deck; given they are public, then it offers Try a change, not Edit, and a save is refused with 'That's one of the home decks; you can change the decks in your own collection.'
- Given he makes a new deck, when he picks where it goes, then only his own space is offered.
- Given he asks for `#/collection?space=user3`, then the server answers 403 'That collection isn't public.', naming no one.

Now: User5's space follows this story as the space members' do.

Evidence:
- `decklab/lib/permissions.py`: _deck_reason, SPACE_ACTIONS, summary
- `decklab/lib/api/guard.py`: require_sees_inventory, COLLECTION_HIDDEN, require_sees_deck
- `decklab/web/core.js`: createTargets
- `decklab/tests/test_inventory_privacy.py`: AdminNarrowingTests

**E10-S09** · Space members · wont · M · not_wanted

As a member with my own space, I want to read the household's decklists, guides, stats and matchups without seeing the home's card counts, so that I know what I might face in games against home's decks while the household's collection stays theirs.

- Given User3 opens a home deck, when the page loads, then he sees the list, How to play, Stats, Practice and Matchups, with no availability banner, card marks, token lines or price table.
- Given he opens the library, then home decks show without readiness chips or token lines, and no sleeves or deck boxes appear anywhere.
- Given he looks for Shopping, the Packing plan or Sleeves & boxes, then they aren't in his navigation, and their APIs answer 403.

Decided (Matt, 2026-10-13): reversed by private by default: home's decklists are seen only by home unless home makes its decks public (E10-S30). Not wanted since E10-S30 shipped on 2026-10-18.

Now: hiding the counts survives, for a public deck whose space's collection is private.

Evidence:
- `decklab/lib/api/guard.py`: require_sees_inventory, hide_kit

**E10-S10** · User1 · must · S · built

As User1, a home member, I want to see Shopping, deliveries and the packing plan, even though I can't change orders or receipts, so that I know what's coming for my decks and can pack for a game, while Matt keeps receipts and orders.

- Given User1 opens `#/shopping`, then she sees deliveries, the queue, decks still missing cards and the long-term plan, with no Done buttons on follow-ups.
- Given she opens Receive delivery, then it is read-only, and POST `/api/receipt/apply` answers 403 'Only an admin can change the receipts.'
- Given she opens `#/assembly` (Build decks), then she can tick cards to pack, the ticks are shared with her other devices, and nothing in the inventory changes.

Evidence:
- `decklab/lib/permissions.py`: sees_home_records, _ADMIN_WORDS
- `decklab/web/shopping.js`: Done shown only with mayDo("orders")
- `decklab/web/receipts.js`: drawReceiptReadOnly
- `decklab/web/assembly-progress.js`: packSync
- `decklab/lib/api/guard.py`: the `/api/assembly/ticks` rule

**E10-S11** · User1 · must · S · built

As User1, I want my wishlist seen only by me, not even by the admin, so that I can note cards I like, gift ideas included, without anyone reading them.

- Given Matt (admin) is signed in, when the page asks for GET `/api/profiles/user1/wishlist`, then it answers 403 'A wishlist is private...'.
- Given User1 changes her wishlist, when anyone else opens Activity, then the row isn't shown, and the change's message and reason aren't either.
- Given a home request naming nobody that isn't a script, when it asks for any wishlist, then it is refused too.
- Given the PC's command line, when `wishlist list` is run, then it still reads every list (a documented exception).

Evidence:
- `decklab/lib/permissions.py`: sees_wishlist
- `decklab/lib/api/guard.py`: require_sees_wishlist, WISHLIST_HIDDEN
- `decklab/tests/test_activity.py`: WishlistPrivacyTests
- `decklab/db/wishlist_cli.py`

**E10-S12** · User1 · should · M · built

As User1, I want my own sleeves, deck boxes and playmats kept apart from Matt's, with shared ones we both use, so that I manage my own kit for my decks, and the members don't see the household's kit unless we make it public.

- Given User1's kit is private, when Matt opens `#/accessories`, then her rows aren't listed, and a deck holding one is named only as 'one of User1's decks'.
- Given User1 chooses sleeves for a deck Played by wife, then only her own and shared rows are offered.
- Given User2 requests `/api/accessories` or an accessory picture, then the answer is 403, unless the owner made it public (E10-S33).
- Given the home network, when the chooser names User1, then she sees her own and shared rows (the pick is trusted, not a login; see E8-S16).

Evidence:
- `decklab/lib/permissions.py`: accessory_owners, ACCESSORIES_PRIVATE
- `decklab/lib/api/guard.py`: require_kit_choice, sees_kit, accessory_readers
- `decklab/lib/accessories.py`: hidden_title
- `decklab/tests/test_api_accessories.py`: OwnerTests

**E10-S15** · Space members · could · S · built

As a member with my own space, I want Activity to show only my own space's changes, without the household's details, so that I can see what happened to my cards without seeing into anyone else's.

- Given User4 opens `#/activity`, then he sees his own collection, token and deck changes, his settings and the simulations mode changes, and no home inventory rows.
- Given a change set has no row he may see, then it isn't listed at all.
- Given a game record with one of his decks and a home deck, when he reads its headline, then the home deck isn't named beyond what he may see.

Decided (Matt, 2026-10-13): the space members will use Deck Lab rarely, mostly on phones, so this is a could.

Now: built 2026-10-18 by E10-S32 and E10-S34 ([HISTORY.md, Activity stays within its space](../HISTORY.md#activity-stays-within-its-space-2026-10-18)).

Evidence:
- `decklab/lib/permissions.py`: activity_scope, sees_play_record
- `decklab/lib/api/activity.py`: visible_change, _row
- `decklab/tests/test_activity.py`: VisibilityTests

**E10-S17** · Matt · could · L · built

As Matt, the admin, I want to add a member or change someone's email without editing files on the PC, so that bringing someone in is quick and I can't break config.json with a typo.

- Given the Settings page, when Matt adds a person with a name, an email and 'own space', then the profile and space are made and synced to the database in one audited change.
- Given an entry is invalid (reserved id, missing plays_as for a home profile), then it is refused with the reason instead of being silently left out.
- Given a new email, then the page reminds him to add it to the Cloudflare Access policy, and `homenet status` warns about profiles whose email can't sign in.
- Given emails, then they are never sent to the page except to the admin on this panel.

Now: built 2026-10-26 ([HISTORY.md](../HISTORY.md#local-sign-in-readiness-and-member-management-completion-2026-10-26-e10-s17)). Settings can add a private own-space member or replace an existing member email through reviewed, audited publication and recovery. Local status reports known configuration blockers; no real member change, Access policy or sign-in is claimed.

Evidence:
- `decklab/lib/profiles.py`: tolerant parsing, position/code diagnostics, strict local `read_checked` and shared `supported_email` validator
- `decklab/lib/homenet/profile_config.py`: local-only static sign-in positions/codes for legacy roles, absent/unsupported aliases and cross-profile duplicates; `commands.py`: install preflight
- `decklab/db/profiles_sync.py`, `setup.py`: refusal before connection/setup and one validated snapshot
- `test_profile_config_validation.py`, `test_homenet_profile_diagnostics.py`, `test_profile_config_privacy.py`: compatibility, side-effect gates and request privacy
- `decklab/lib/profile_config.py`, `decklab/db/profile_edits.py`, `decklab/db/profiles_sync.py`: raw-config and membership receipts, exact web-actor audit, private pending publication journal and coordinated local recovery/sync
- `decklab/lib/api/members.py`, `decklab/web/settings-members.js`: named-home-admin-only member creation/email review, guarded receipts, private panel lifetime and explicit Access-policy reminder
- `test_members_api.py`, `test_settings_members_ui.py`: authorization-before-read, strict payload scope, stale and uncertain outcomes, exact receipt validation and retired form controls
- `decklab/db/profile_admission.py`, `profile_edits.create`, `POST /api/settings/member`: strict unused-id admission, fixed Member/own-space creation, exact three-row INSERT audit and guarded append-publication recovery
- `test_profile_admission.py`, `test_profile_create_pg.py`: creation validation, retained membership/private/audit/Forge provenance and disposable persistence/recovery coverage

Verification limits: status diagnoses known local blockers only, without querying the Access policy or verifying a real sign-in. Each intended address still needs its separate policy and sign-in check. [E11-S02](#e11-s02) retains the signed-in household workflow checks; those do not establish coverage for every new member/address. Local parsing remains tolerant outside pending-publication refusal, and household activation remains separate.

**E10-S18** · Space members · could · M · partial

As a space member visiting Deck Lab for the first time, I want to land on my own deck, with only the pages that mean something to me, so that I'm not lost among the household's tools on my first visit.

- Given User3 signs in for the first time, when the library opens, then it shows 'Mine' (his decks) by default.
- Given he has one deck, then the page leads him to it, with a short note on what he can and can't see.
- Given he has no game records, then the Game log opens with its plain note (E10-S24), and given no Activity of his own, then Activity says what will appear there once his cards change.
- Given Shopping, the Build decks page and Sleeves & boxes, then they are hidden from him.

Decided (Matt, 2026-10-13): the space members will use Deck Lab rarely, mostly on phones. User5's first visit follows this story too.

Evidence:
- `decklab/web/library.js`: filters.all (Mine unless `?all=1`)
- `decklab/web/play.js`: playNoGamesWords
- `decklab/web/activity.js`: activityNothing
- `decklab/web/core.js`: ROUTES

Gap: no first-visit note, no landing on a sole deck, and Activity's empty state says only 'Nothing you can see has changed yet.'

**E10-S19** · User1 · could · S · built

As User1, a home member, I want home's inventory to stay visible only to Matt and me, even if someone in another space were made an admin, so that giving someone extra rights over their own space doesn't open the household's cards to them.

- Given a profile with role admin and a person space, when it opens `#/shopping`, then it is refused like any other person.
- Given that profile, when it opens a home deck, then it answers as a missing deck (E10-S30), so no home count reaches it.
- Given Matt (home admin), then he sees home's inventory and no other space's (E10-S29).

Now: built 2026-10-18 with E10-S29 ([HISTORY.md, Collections and tokens are seen only in their own space](../HISTORY.md#collections-and-tokens-are-seen-only-in-their-own-space-2026-10-18)).

Evidence:
- `decklab/lib/permissions.py`: inventory_spaces, sees_home_records, activity_scope, summary
- `decklab/tests/test_permissions.py`: InventoryRuleTests, SummaryTests

**E10-S22** · Matt · wont · S · not_wanted

As Matt, I want internet access to require a configured login, so that Deck Lab stays a private tool.

- Given any page, then there is no public internet share link or open sign-up.
- Given an internet visitor without a configured email, then Access or Deck Lab refuses the request.

Decided (Matt, 2026-10-18): remote access requires a configured profile through Cloudflare Access. Public access also includes read-only visits from the trusted home network. Adding a remote member requires an email on the Access policy.

**E10-S23** · User1 · could · S · built

As a member who switches between a phone and a household device, I want my theme and my matchup and field run choices to follow me to whichever device I use, so that Deck Lab looks and behaves the same for me everywhere without setting it up on each device.

- Given User1 picks Dark in the avatar menu on her phone, when she opens Deck Lab as herself on another device, then it is dark there too.
- Given she changes a matchup's games or mode, when she opens a matchup on another device, then it starts with her choice.
- Given she picks a field run budget (Quick look, Settle it, Precise), when she opens a field run on another device, then that budget is preselected.
- Given a setting can't be saved, when she changes it, then a toast says so and the device keeps its local choice.

Now: built 2026-10-15 with E3-S09; checks on physical devices are E2-S22's.

Evidence:
- `decklab/lib/api/settings.py`: SETTINGS, put_settings
- `decklab/web/app.js`: changeTheme
- `decklab/web/field.js`: fvSaveBudget
- `decklab/lib/api/field_page.py`: default_budget

**E10-S24** · Matt · must · M · built

As Matt, the household's admin, I want the household's Game log kept to User1 and me, with others seeing only games that include one of their own decks or games made public, so that our games at home stay ours.

- Given User2 is the viewer, when he opens `#/play` or GET `/api/play`, then only games with a deck in his space or a space whose games are public, and only sideboard plans of his own decks, are returned, and no other game, plan or count reaches the page.
- Given Matt or User1 is the viewer, when they open the Game log, then they see every game and plan with a home deck in it.
- Given a viewer with no games, when they open the Game log, then it opens empty with a plain note.
- Given the rule, then it's one rule in `decklab/lib/permissions.py` used by both the Game log and Activity, though Activity never widens for public games.

Now: built 2026-10-13; its admin branch was removed and public games added by E10-S29, E10-S32 and E10-S28 (2026-10-18).

Evidence:
- `decklab/lib/permissions.py`: sees_play_record
- `decklab/lib/api/play_records.py`: _owner_ids, _view
- `decklab/web/play.js`: playNoGamesWords
- `decklab/tests/test_play_records.py`: PlayMemberRulesTests

**E10-S25** · Matt · should · M · built

As the household admin, I want to see whether User1 and the members use Deck Lab and which pages they open, so that I have usage evidence for deciding which features are worth building.

- Given a profile opens a page, through the tunnel (named by its Cloudflare Access login) or on the home network (named by the profile picked), when the page loads, then the day, the channel (home or remote) and the route are recorded, with the deck's id only for a deck the visitor may see.
- Given a request from a script or one naming nobody, when it's served, then nothing is recorded.
- Given the Settings page's Visits panel or `python -m decklab.db visits`, when an admin opens it, then each profile shows its first and last seen, the days it visited and the pages it opened, and profiles not seen yet are listed as such.
- Given Matt opens Visits, then another space's private deck shows as 'one of User2's decks', with no id.
- Given a viewer who isn't an admin, when they ask for GET `/api/visits`, then the answer is 403.
- Given days older than about 400, when the nightly runs, then they're deleted.

Decided (Matt, 2026-10-18): Visits stays for members too, and a member's invite tells them Matt sees which days they used Deck Lab and which pages they opened.

Evidence:
- `decklab/lib/visits.py`: CHANNELS, DECK_ROUTES
- `decklab/lib/api/visits.py`: beacon, _requester_sees
- `decklab/db/visits.py`
- `decklab/web/app.js`: noteVisit
- `decklab/tests/test_visits.py`: RecorderTests, BeaconTests, ViewTests

**E10-S28** · Matt · must · M · built

As Matt, I want one switch for each thing our space owns (collection, decks, games, and each kit owner's sleeves, boxes and playmats), all starting private, so that nothing of ours is seen outside the household until one of us chooses to make it public.

- Given the database after migration 0012, when no switch has been flipped, then `python -m decklab.db visibility list` shows every thing as Private.
- Given User1 is the viewer, when she opens Who sees what in the avatar menu, then she sees switches for home's collection, decks and games, her own kit and the shared kit, and none for Matt's kit or another space.
- Given User2 or User5 is the viewer, then he sees switches only for his own collection, decks and games.
- Given any switch, then it reads Private or Public. Public grants read-only access to configured visitors through Cloudflare Access and to visitors on the trusted home network, including before profile selection. The decks switch also says the Alternative list can hint at what's owned.
- Given Matt makes home's decks public, then one change set by Matt is saved, and Activity shows 'Make the home decks public' to Matt and User1 only.
- Given Matt sends a flip for User2's space, then the answer is 403 'Only the owner can change who sees this.', naming no one.
- Given Claude is asked to flip a member's switch, then there is no command for it (`visibility set` takes home's switches only): the member does it on the page.
- Given GET `/api/me` on the home network with User1 picked, then its `may` is User1's, including `visibility`; and after she flips a switch the page fetches it again.
- Given the database can't be read and nothing is cached, when a rule asks for the switches, then everything counts as private.
- Given User2's profile is removed and synced, then his visibility rows are deleted in the same change set.
- Given the nightly, then the table is exported and covered by the restore check's digests, and `check` flags a row whose owner is neither a space nor a kit owner (a home profile or shared; E11-S48).

Decided (Matt, 2026-10-18): one switch per list (per-deck public is E10-S41); either home profile flips home's switches and the `shared` kit, and the last flip wins; Claude never flips a member's switch, even on a request Matt relays.

Now: built 2026-10-18, live since 2026-10-19 (migration 0012 applied, server restarted) ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)). Nothing has been made public yet.

Evidence:
- `decklab/lib/state/visibility.py`: switch, message
- `decklab/lib/api/visibility.py`: controls, change, OWNER_ONLY
- `decklab/lib/visibility.py`: snapshot, pinned
- `decklab/web/visibility.js`: drawVisibility
- `decklab/tests/test_visibility_api.py`: VisibilityApiTests; `decklab/tests/test_visibility_foundation.py`: VisibilityDatabaseTests

**E10-S29** · Space members · must · L · built

As User2 or User5, with my own space, I want my collection and tokens seen only by me unless I make them public, and changed only by me even then, so that the admin can't browse or edit my cards on the page.

- Given User2's collection is private, when Matt opens `#/collection?space=user2`, then the answer is 403 'That collection isn't public.', naming no one.
- Given it is public, when Matt opens it, then he sees it read-only; and POST `/api/collection/save`, `/collection/import/preview`, `/collection/import/apply`, `/api/tokens/save` and `/api/precons/add` for space user2 each answer 403 with only `{"error"}`, even with a stale sha256.
- Given Matt asks for GET `/api/precons/preview?space=user2`, then the answer is 403, so no deck id is probed.
- Given home's collection is public, when User2 or User5 opens `#/shopping`, `#/receipt` or `#/assembly`, then they aren't in his navigation and their APIs answer 403.
- Given home's collection is public, when User2 opens Collection or Tokens, then he sees no order ids, no pending token orders and no warnings about orders or products; rows on the way show only a count.
- Given home's collection is public but its decks private, when User2 opens Collection or Tokens, then decks are named only as 'one of the home decks'.
- Given User3 edits his own deck while home's collection is public, when he opens the printing picker or pastes a list, then the counts and default printings are User3's, not home's.
- Given Matt opens User5's Collection, Tokens, decks or Game log on the page before anything is public, then each answers as for a missing space, and User5's Activity rows don't reach him.
- Given the PC's command line, when `collection merge --space user2` runs, then it still works.

Decided (Matt, 2026-10-13): admin writes in other spaces are removed from the page; Matt asks Claude, who uses the command line (E10-S36). Shopping, receipts and the packing plan stay home's, whatever the switches say.

Now: built 2026-10-18 with E10-S43, live with E10-S28's switches since 2026-10-19 ([HISTORY.md, Collections and tokens are seen only in their own space](../HISTORY.md#collections-and-tokens-are-seen-only-in-their-own-space-2026-10-18)). Supersedes E10-S19.

Evidence:
- `decklab/lib/permissions.py`: sees_inventory, inventory_spaces, sees_home_records
- `decklab/lib/api/guard.py`: COLLECTION_HIDDEN, require_space_write, require_sees_home_records
- `decklab/lib/api/inventory_views.py`: on-the-way labels reduced to counts outside home
- `decklab/tests/test_inventory_privacy.py`: AdminNarrowingTests, DeckNamesTests, PoolCountsTests

**E10-S30** · Matt · must · XL · built

As Matt, I want each space's decks seen only by that space unless it makes them public, so that the household's decks and plans stay ours until we choose to show them, and a member's stay theirs.

- Given home's decks are private, when User5 asks for GET `/api/decks`, then no home deck, product deck or pairing is in it, his library says 'Nothing else is public yet.', and `halves`, `usual_opponents`, `shelf_extras`, `aliases`, `edited`, `revision` and `decks_revision` are worked out over his own decks only.
- Given he asks for `/api/deck`, `/deck/edit`, `/deck/history`, `/deck/revision`, `/deck/cards`, `/goldfish`, `/api/field`, `/api/opponents`, the cover picker, the rename or retire preview, or POST `/api/deck/check` on `casual/gruul-ramp`, or 'Save as a new deck' from `product/...`, then each answers exactly what a missing id answers (404 "No deck 'casual/gruul-ramp'").
- Given he asks for the history or a revision of a retired deck, or posts a restore, whose former space isn't his, then the answer is the same 404, checked before the revision lookup.
- Given he posts `/api/deck/save`, `/deck/cover`, `/deck/check` or `/tables/update` naming a home deck, deleted or not, then the answer is the same 404, never a 403, a 409 or a title: the deck rule comes first, then permission, then the conflict.
- Given GET `/api/play`, then `lists`, `decks` and `warnings` hold or name only decks he may see.
- Given GET `/api/rankings`, then its rows and ratings are worked out only over decks he may see.
- Given GET `/api/matchups`, `?running=1`, `/api/matchup?key=`, `/api/variant?test=` or `/api/variants?id=` for anything with a side he may not see, then nothing of it reaches him (404 for a key, test or id), and `by`, `stopped_by` and `cancelled_by` from other spaces read 'someone'.
- Given a run, when someone posts stop for a matchup, field run or variant test, then it stops only for an admin, its starter, or an owner of one of its decks (E10-S31), and an admin sees a run he may not see as an anonymous item.
- Given home's products, then product and pairing decks go only to home's profiles (owned ones also when home's decks are public), and ordered or preordered products never leave home.
- Given home's decks are public, then User2 sees them read-only, with Try a change but no Edit, and their counts only if home's collection is public too.
- Given a wishlist entry whose source is a hidden deck, then the page shows the path, not the deck.
- Given User2 opens a hidden home deck's address, then Visits records no deck id; and given Matt opens Visits, then User2's private deck shows as 'one of User2's decks'.

Decided (Matt, 2026-10-13): a public deck shows its text as written, and the admin role doesn't override.

Now: built 2026-10-18 ([HISTORY.md, Decks are seen only in their own space](../HISTORY.md#decks-are-seen-only-in-their-own-space-2026-10-18)); its deferred readers were finished by E10-S28, E10-S29, E10-S31, E10-S32 and E10-S34 the same day.

Evidence:
- `decklab/lib/permissions.py`: sees_deck, deck_spaces
- `decklab/lib/api/guard.py`: sees_deck, public_deck_spaces, no_deck, require_sees_deck, visible_decks, hidden_deck, _home_only
- `decklab/lib/api/forge_runs.py`: _Seen, HIDDEN_RUN
- `decklab/tests/test_deck_visibility.py`: LibraryTests, PageTests, PlayAndVisitsTests
- `decklab/tests/test_deck_privacy_readers.py`: ReaderTests, WriteOracleTests, ForgeFilterTests

Review note: XL; it was delivered as two halves (the library and deck pages, then the bypassing readers, writes and Forge filter).

**E10-S31** · Matt · must · L · built

As Matt, I want Forge results, runs and fields to follow the decks' visibility exactly, so that a matchup never shows a list its viewer may not see, and nobody loses results for their own list.

- Given a result whose `seen_as` names only a home deck, and User2's deck has the identical list, when User2 opens his deck, then the result shows under his deck, never under the home deck's id or title.
- Given a deck page, then its matchups, earlier results, per-card stats and "cards the AI can't play" count only results whose both sides the viewer sees.
- Given User2 runs a field run of his own deck, then its field is his space's decks plus the decks of spaces with decks public; and with nothing public the answer is 400 "There's no other deck in the <format> field for it to play."
- Given a home deck's field, then it is today's field, the existing field notes still load, and a non-home viewer's view leaves out ordered products and any member they can't see, with the rating fitted only over results they may see.
- Given the simulations mode is `everyone`, when User5 starts a matchup, field run or variant test, then every side must be his own or public, and a variant's base deck must be in his own space.
- Given User1 asks to test a change to one of User2's public decks, then `/api/variant/run` answers 403, while a matchup run against it is allowed.
- Given a run User4 can see, when he posts stop, then it stops only if he started it or one of its decks is his own; given a run he can't see, then the answer is 404; and given Matt, then the pill shows it as 'A run of one of User4's decks' with Stop.
- Given a starter from another space, then results and runs name them 'someone'.
- Given the PC's command line, when `python -m decklab.lib.forge field` runs, then it is unchanged.

Decided (Matt, 2026-10-13): results take their decks' visibility and are never made public on their own; variant tests only of a deck in the viewer's own space; an admin may stop any run, shown anonymously.

Now: built 2026-10-18 ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)); no real Forge games were run for it.

Evidence:
- `decklab/lib/api/forge_runs.py`: _Seen
- `decklab/lib/api/field_page.py`: _seen_field, stop_field
- `decklab/lib/forge/field.py`: NO_OPPONENTS
- `decklab/lib/api/variant_page.py`: _sees_test
- `decklab/tests/test_forge_privacy.py`: SavedVisibilityTests, StopIdentityTests; `decklab/tests/test_field_privacy.py`: FieldPrivacyTests

**E10-S32** · Matt · must · M · built

As Matt, I want the Game log seen only by a record's own spaces unless a space makes its games public, and each space to change only its own side of a game, so that no admin or member reads games they weren't part of, a game with someone else's deck doesn't show its list, and nobody rewrites the other side's notes.

- Given User4's games are private, when Matt opens `#/play`, then no game with only User4's decks appears.
- Given a game of User5's deck against a home deck, with home's decks private, when User5 views it, edits it or receives its saved answer, then the home side reads 'one of the home decks', with no list snapshot.
- Given that game was recorded by Matt, when User5 edits it, then he may change only his own side (his deck and his mulligans); the result and notes stay Matt's to change, and a body changing them answers 403.
- Given a sideboard plan, then only its deck's space may read or change it, even in a record that names a deck of another space, and even when that space's games are public.
- Given someone posts an edit of a record they may not see with a stale sha, then the answer is 404, not 409.
- Given Activity, when anyone reads a game's change set, then no side they may not see is named, and older 'Save game A vs B' messages show only to viewers who see both decks.
- Given User5 records a game against a deck that is neither his own nor public, then the answer is 404, so no game naming a private home deck reaches Matt's and User1's Game log.

Decided (Matt, 2026-10-18): a game's date, result and notes stay with the space that recorded it.

Now: built 2026-10-18 ([HISTORY.md, Mixed Game-log records](../HISTORY.md#mixed-game-log-records-2026-10-18)); the `games` switch came with E10-S28.

The [historical game download](../README.md#download-game-history) follows these same read rules. Each request checks the current switches. A mixed-space duel can therefore produce different files for its two participants, and withdrawing Public games removes that space's grant for subsequent downloads.

Evidence:
- `decklab/lib/api/play_records.py`: _view, _owner_ids, SIDE_MESSAGE, RESULT_MESSAGE
- `decklab/lib/permissions.py`: sees_play_record
- `decklab/lib/api/activity.py`: visible_change
- `decklab/tests/test_play_records.py`: PlayMemberRulesTests

**E10-S33** · User1 · should · M · built

As User1, I want to make my sleeves, deck boxes and playmats public while only I can change them, so that I can show them off without anyone else choosing them for decks.

- Given User1's kit is public, when Matt opens `#/accessories`, then her rows show read-only, grouped under her name, with no Edit, and their pictures load.
- Given that, when Matt chooses sleeves for a deck Played by wife, saves one of her rows or stages a picture for it, then the answer is 403.
- Given her kit is public but home's decks private, when User2 or User5 views it, then holders read 'a home deck' and no holder or product list is sent to him.
- Given she makes it private again, when Matt's browser asks for one of her pictures, then it is refused at once (pictures are sent no-cache).
- Given any accessories save by Matt, then its sha256 covers only rows he may change, so a change of User1's never makes his save conflict.

Decided (Matt, 2026-10-13): Matt flips `matt`, User1 flips `user1`, and either home profile flips `shared` (the last flip wins).

Now: built 2026-10-18 ([HISTORY.md, Public readers, owner controls and Forge privacy](../HISTORY.md#public-readers-owner-controls-and-forge-privacy-2026-10-18)).

Evidence:
- `decklab/lib/api/accessories.py`: accessories_view, _hidden_holder, _sees_holder
- `decklab/lib/api/guard.py`: accessory_readers, sees_kit
- `decklab/tests/test_api_accessories.py`: ViewTests, PictureTests, OwnerTests

**E10-S34** · Matt · should · M · built

As Matt, I want Activity, profile settings and the simulations setting to show each viewer only their own space's changes and details plus system rows, so that being admin doesn't show me the members' changes or Claude's messages about their cards, and a member doesn't learn who else uses Deck Lab.

- Given Claude merges cards into User4's collection, when Matt opens Activity, then the change isn't listed and its `-m` message never reaches him.
- Given User4's collection is public, then Matt still doesn't see its Activity rows.
- Given Matt, then he still sees profile, email and space rows and change sets with no rows.
- Given a change set with rows in two spaces, from the command line or the page (such as an Update all naming every rewritten deck's title), then its message shows only to a viewer who sees every row.
- Given User1 asks for `/api/profiles/matt/settings`, or User5 for any id but his own, then the answer is 403.
- Given User5 asks for GET `/api/simulations`, then he gets only the mode and a reason naming nobody ('Only an admin can start simulations right now. Saved results still show.'); `by`, `since` and the worker counts go only to whoever may change the setting.

Decided (Matt, 2026-10-13): making something public never widens Activity, and Claude's command-line messages about a private space reach no one outside it.

Now: built 2026-10-18 ([HISTORY.md, Activity stays within its space](../HISTORY.md#activity-stays-within-its-space-2026-10-18); [The roster, settings and simulations are seen per viewer](../HISTORY.md#the-roster-settings-and-simulations-are-seen-per-viewer-2026-10-18)).

Evidence:
- `decklab/lib/permissions.py`: activity_scope, RUNS_ADMINS
- `decklab/lib/api/activity.py`: visible_change
- `decklab/lib/api/settings.py`: own_settings_id, SETTINGS_HIDDEN
- `decklab/lib/api/simulations.py`: view
- `decklab/tests/test_roster_privacy.py`: SettingsTests, SimulationsTests

**E10-S35** · Matt · must · S · built

As Matt, I want only scripts on the PC to read everything when no profile is named, and the home network's chooser to offer only home profiles, so that neither a phone on the home Wi-Fi nor someone picking a member's name can read a private space.

- Given a request to the home listener from 127.0.0.1 or ::1 with `X-Deck-Lab-Script: 1` and no viewer, when it asks for `/api/collection?space=user2`, then it is answered in full.
- Given a request from another home-network device naming nobody, or the PC's browser before a profile is picked (no script header), when it asks for `/api/collection?space=user2`, then it is refused unless User2's collection is public.
- Given the tunnel's listener on 127.0.0.1, when a request carries the script header, then it gets nothing extra.
- Given the home network's 'Who are you?', when it lists profiles, then only Matt and User1 are offered, never User5 or a space member.
- Given a home-network request whose `X-Deck-Lab-Viewer` names User2 or User5, when it reaches any route, then the answer is 403 'Sign in through decklab.example.com'.
- Given a job thread (Forge coordinator, goldfish), when it reads decks, then it reads every space.
- Given the call sites that treat naming nobody as everything (history, commits, dbstatus, visits, simulations, editor), then each asks `guard.script()`, and `guard.local()` still means 'not through the tunnel'.

Decided (Matt, 2026-10-13): members always sign in through decklab.example.com, from the home Wi-Fi too.

Now: built 2026-10-18 ([HISTORY.md, Only scripts read everything, and the home chooser offers home profiles](../HISTORY.md#only-scripts-read-everything-and-the-home-chooser-offers-home-profiles-2026-10-18)).

Evidence:
- `decklab/lib/server_http.py`: _is_script
- `decklab/lib/access.py`: script, SIGN_IN_OUTSIDE
- `decklab/lib/api/guard.py`: script, local
- `decklab/web/app.js`: homeProfiles
- `decklab/tests/test_script_rule.py`: HomeListenerTests, ScriptRuleTests

**E10-S36** · Claude Code · must · S · built

As Claude Code, I want a command that adds a published precon to any space, so that Matt can still onboard a member's precon now that the page doesn't let him write in their space.

- Given `python -m decklab.db collection add-precon CODE --space user4 -m "..." --dry-run`, then it previews the cards to add (plain basics left out) and the deck it would make, the same as the page's Add a precon.
- Given it is run without `--dry-run`, then the cards and the built deck are saved in one change set, with the deck's table worked out after the cards are added.
- Given a title whose deck name is already taken in that space, then it is refused with the existing deck's id.
- Given it saves, then its last line gives the counts added and the deck id, so Claude can tell Matt it's done without passing on the list.

Decided (Matt, 2026-10-18): Matt passing on a member's request counts as the owner asking, for upkeep only (merges, `add-precon`, table refreshes); Claude reports counts and 'done', never the contents.

Now: built 2026-10-18 ([HISTORY.md, A precon from the command line](../HISTORY.md#a-precon-from-the-command-line-2026-10-18)).

Evidence:
- `decklab/db/inv_collection.py`: _add_precon, _precons
- `decklab/lib/api/precons.py`: plan_add, add_precon
- `decklab/tests/test_precon_cli.py`: CommandLineTests

**E10-S37** · User5 · should · S · built

As User5, looking at a deck someone made public, I want its history to show only what any outsider may read, so that I see when and how the list changed without reading the household's command-line messages or who in their space saved it.

- Given a public home deck, when User5 asks for GET `/api/deck/history`, then each revision's message follows Activity's `as_written` rule: a message he may not read shows as a plain summary, not Claude's `-m` subject or a git commit subject.
- Given a revision saved by a table refresh from an order or receipt, then it reads 'Tables refreshed', with no order id.
- Given a revision saved by a profile of another space, then its actor reads 'someone'.
- Given the page, then it shows only what the server sends; nothing is masked in the browser.
- Given a viewer in the deck's own space, then the history reads in full.

Now: built 2026-10-18 ([HISTORY.md, Public-deck history subjects stay private](../HISTORY.md#public-deck-history-subjects-stay-private-2026-10-18)).

Evidence:
- `decklab/lib/api/history.py`: SOMEONE, 'Tables refreshed'
- `decklab/lib/api/activity.py`: visible_change (as_written)
- `decklab/tests/test_history_privacy.py`: HistoryPrivacyTests

**E10-S38** · User5 · must · S · built

As User5, a member, I want to see only my own profile and those of people who made something public, so that I don't learn who else uses Deck Lab or how its household is set up, and nobody learns that I do.

- Given nothing is public, when User5 asks for GET `/api/profiles`, then the answer holds only his own profile, plus the admin's display name for 'ask Matt' wording, with no role, space or `plays_as`.
- Given User2 has made his decks public, then User2's profile is listed too, by name only.
- Given any refusal, such as a 403 from `/api/collection?space=user2` or a deck route, then its body names no space or profile the viewer can't see.
- Given Matt or User1, then the roster gives home's profiles in full, and other spaces' profiles follow the same rule.

Now: built 2026-10-18, live with E10-S28's switches since 2026-10-19 ([HISTORY.md, The roster, settings and simulations are seen per viewer](../HISTORY.md#the-roster-settings-and-simulations-are-seen-per-viewer-2026-10-18)).

Evidence:
- `decklab/lib/api/settings.py`: profiles, _public_spaces, _admin_names
- `decklab/lib/api/guard.py`: COLLECTION_HIDDEN, INVENTORY_HIDDEN, HIDDEN_SPACE
- `decklab/web/app.js`: keepRoster, adminWords
- `decklab/tests/test_roster_privacy.py`: RosterTests, RefusalWordsTests

**E10-S39** · Matt · must · S · built

As Matt, I want the page's code to hold no real names, deck titles or results, so that a member reading the JavaScript learns nothing of the household that the server wouldn't send him.

- Given `web/`, when it is read, then examples and comments use neutral names and decks, not home's deck titles, a real win rate or household names.
- Given the test suite, then a test reads every file under `web/` and fails on any configured profile's id or name or any deck title in the database's export or test fixtures.
- Given a new example is added later with a real name, then that test fails.

Now: built 2026-10-18 ([HISTORY.md, The page's code names nobody](../HISTORY.md#the-pages-code-names-nobody-2026-10-18)).

Evidence:
- `decklab/tests/test_web_no_personal_data.py`: NoPersonalDataTests
- `decklab/lib/forge/cli_output.py` (the reworded caveats)

**E10-S40** · Claude Code · should · M · built

As Claude Code, when a member stops using Deck Lab, I want one command that gives them their data and then removes their space, so that they leave with their cards and decks and nothing of theirs stays behind.

- Given `python -m decklab.db space export user5 DIR`, then it writes User5's collection, token cards, raw imports and decks (each deck's text) into a new DIR, in the old files' formats, with a manifest of their hashes.
- Given `space remove user5 --export DIR --expect SHA -m "..." --reason "..." --dry-run`, then it previews every row and file it would remove or redact: collection, tokens, raw imports, decks with their history, play records naming his decks, Forge results of only his decks, wishlist, settings and switches.
- Given it is run without `--dry-run`, then all of that is removed in one audited change set, and a removal without a matching export is refused.
- Given a play record with a deck of another space, then that space's side stays, and his side reads 'a removed deck'.
- Given an interrupted removal, then `space recover UUID` restores or finishes it from its journal.
- Given the removal, then the command reminds Matt to take User5's email out of the Access policy and his profile out of `decklab/config.json`.

Now: built 2026-10-18, live since 2026-10-19 (migration 0013 applied) ([HISTORY.md, Guarded member departure and crash recovery](../HISTORY.md#guarded-member-departure-and-crash-recovery-2026-10-18)). No member has left yet.

Evidence:
- `decklab/db/inv_space.py`: register, _reminders
- `decklab/db/space_export.py`: export_to, matching_export
- `decklab/db/space_remove.py`: preview, transformed_record
- `decklab/db/space_apply.py`: apply, recover
- `decklab/tests/test_space_apply.py`: RemovalApplyTests; `decklab/tests/test_space_export.py`: MemberExportTests

**E10-S41** · User5 · could · L · missing

As User5, I want to make one deck public without making all my decks public, so that I can show Matt the deck we'll play next week and keep the rest to myself.

- Given User5's decks switch is Private, when he makes one deck public on its page, then only that deck is readable to others, read-only.
- Given a matchup between that deck and a home deck, then it shows to a viewer only when both sides are visible to them, deck by deck.
- Given he makes his whole decks list public, then the per-deck choices no longer narrow it, and turning the list back to Private keeps them as they were.
- Given he deletes the deck, then its switch goes with it.

Decided (Matt, 2026-10-18): one switch per list for now; per-deck public is worth building only once someone actually wants it, since every Forge rule then works per deck instead of per space.

Evidence:
- `decklab/lib/api/guard.py`: sees_deck, public_deck_spaces (per space only)

Gap: switches exist only per space's list; there is no per-deck switch.

**E10-S42** · Matt · must · S · built

As Matt, I want choosing sleeves or a deck box to need the right to edit that deck, so that the API can't change a deck's kit that its page wouldn't let you change.

- Given User1 picked at home or signed in, when she posts `/api/accessories/assign` for a deck Played by user or either, then the answer is 403 'You can change the home decks played by you.', and nothing is saved.
- Given an intact product, then the assignment needs the product's kit rights (home's records to see, and the shared kit), not `products.edit`.
- Given a deck she may edit, then the assignment works as before.
- Given the Sleeves & boxes picker, then it offers to take or move sleeves only from holders the viewer may edit.

Now: built 2026-10-18 ([HISTORY.md, Choosing a deck's kit needs deck.edit](../HISTORY.md#choosing-a-decks-kit-needs-deckedit-2026-10-18)).

Evidence:
- `decklab/lib/api/accessories.py`: assign_accessory, _require_holder_rights
- `decklab/lib/inventory/ops_accessories.py`: _Holder
- `decklab/web/accessories.js`: movable
- `decklab/tests/test_api_accessories.py`: AssignTests

Review note: criterion 2 is the builder's reading of 'the product rights'; Matt hasn't confirmed it (requiring `products.edit` would take the product kit choice away from User1).

**E10-S43** · User1 · must · S · built

As User1, a home member, I want to change home's collection and tokens as Matt can, so that I can add the cards we get and fix a miscount without asking him.

- Given User1 is signed in or picked at home, when she saves home's collection, imports into it, adds a precon or saves home's tokens, then it succeeds as one change by User1.
- Given receipts, orders, products and the watchlist, then they stay a home admin's to change.
- Given a member of another space, then home's collection and tokens stay closed to them.

Now: built 2026-10-18 with E10-S29 ([HISTORY.md, Collections and tokens are seen only in their own space](../HISTORY.md#collections-and-tokens-are-seen-only-in-their-own-space-2026-10-18)).

Evidence:
- `decklab/lib/permissions.py`: SPACE_ACTIONS, ADMIN_ACTIONS
- `decklab/lib/api/collection_edit.py`, `decklab/lib/api/tokens.py`, `decklab/lib/api/precons.py`
- `decklab/tests/test_inventory_privacy.py`: HomeMemberTests

**E10-S44** · User5 · could · M · built

As User5, a member with my own space, I want one download of my whole space and one list of the cards my decks still need, so that I keep a safety copy and a shopping list without anyone else handling my data.

- Given User5 on his Collection page, when he picks Download my space (zip) in More, then he gets one zip from a single snapshot: his collection, token cards, dice, storage locations, raw imports and each deck's Markdown text, marked as a personal copy, never a departure export.
- Given anyone else, an admin included, when they ask for that download, then the answer is the same 403 as for a collection that isn't public.
- Given User5 on his Decks page, when he opens Cards to get, then it lists the missing cards across his own decks, each with the decks wanting it, and Copy list gives quantity and name.
- Given either view, then nothing is stored: no queue, orders or shop prices (E6-S22 stands).

Gap: the whole-space export is a command on the PC only (E10-S40), and the missing-cards view across decks is home's Shopping only; a member has the collection CSV (E7-S30) and per-deck decklists. Needs Matt's decision: whether Cards to get is wanted beside E6-S22, and whether home gets the download. From the product review of 2026-11-10, compared with ManaBox and Deckbox.

First slice: a new `decklab/lib/api/space_download.py` streams the files `snapshot` in `decklab/db/space_export.py` builds, with a More item in `decklab/web/collection.js`.

Built (2026-11-11): named members can Download my space from their own Collection and open a stateless Cards to get sheet from Decks. Home and other-space/admin/script/public-reader requests receive the same collection403 before reads. The zip uses one read-only repeatable-read personal projection, excluding departure-only profile/email/settings/wishlist/mixed-game/draft/visit queries; files carry a personal-only manifest, never a departure receipt. Streaming temp artifacts retain two-download admission through send/HEAD/disconnect cleanup and bounded files/bytes. Needs sum all own ordinary non-trial Planned decks against one pool, without prices/orders/queue or a saved plan, and withhold partial counts when unproven. Stale profile/page replies and copy/download controls cannot cross visits.46 focused backend/UI/route/web/export checks passed (one guarded DB class),11 latest focused passed; four strict native member captures passed and were inspected. Disposable PG projection/invariance cases are included for CI. No actual member records or personal download was used.

**E10-S45** · Matt · could · M · built

As Matt, the admin, I want the picture fetch pinned to the address it checked and the routes an outside member can reach bounded, so that a signed-in member's link can't be aimed at home-network addresses or fill the PC's memory and disk.

- Given Find picture with a link whose host answers a public address when checked and a home-network one a moment later, when the fetch connects, on the first request and every redirect, then it dials only an address it checked, with the certificate still checked against the original name.
- Given several picture fetches at once, then the extra ones are refused with a 429.
- Given staged pictures beyond a set count or size, then the oldest are pruned.
- Given a scan photo over about 4,000 pixels a side, then it is refused before any reading, and on Linux Tesseract runs under a memory limit.

Built 2026-11-11 under the all-OPEN approval: picture requests dial only checked numeric addresses while keeping the original HTTP Host and verified TLS/SNI name; redirects retain validation and no-proxy/private-address rules. The active wrapped TLS socket is deadline-tracked. Four concurrent fetches are admitted, with429 beyond; staged previews retain age expiry and oldest-pruning at64 files/64MiB under a staging lock. Card/token scans reject more than4000px per side before OCR. Linux Tesseract uses prlimit with512MiB address space, OMP1 and the existing60-second timeout, failing safely without the limiter. The browser's existing2000px canvas already fits.

Evidence:148 transport/scan tests pass (one native skip), plus132 accessory upload/member/Public/privacy/scanner tests (two existing skips), with changing-resolver/no-second-lookup and original certificate/SNI proofs. Source/whitespace guards pass. DNS follows OS resolver timeouts; concurrency remains bounded during resolution, and the watchdog enforces socket work rather than claiming a DNS wall-clock guarantee. No live URLs/photos/records/config were used or changed. Native Linux OCR/photo acceptance remains with the existing device gates; no general rate limiter is introduced. From the product review of 2026-11-10.

**E10-S46** · Space members · should · M · built

As a member (or User1, for home) about to make my decks, collection, games or kit Public, I want to see who can read it and what they would get before I confirm.

- Given a Private switch, when its owner turns it on, then a confirm sheet names both audiences, shows counts from their own space (decks, collection rows and cards, token rows, games or kit rows), and for decks lists the ones whose write-ups mention orders or purchases. The switch changes on confirmation.
- Given the preview can't be worked out, then the sheet says so and still offers Confirm.
- Given anyone but the owner, an admin included, then the preview is refused before anything is read, and it never names another space, deck or person.
- Given a Public switch, then turning it Private stays one tap.

Built (2026-11-12): `GET /api/visibility/preview?owner=&thing=` (`decklab/lib/api/visibility_preview.py`) applies `change()`'s ownership rule before anything is read, with no admin or script override, and a refusal never names another space, deck or person. It gives counts from the owner's own space only (decks, collection rows and cards, token rows, games or kit rows) and, for decks, lists up to a cap the ones whose write-ups mention orders or purchases; decklists, the owned-vs-needed table and play-sequencing wording ("in order to", turn, play, casting or mana order) are ignored. A preview that can't be worked out says so. In `decklab/web/visibility.js`, Who sees what opens a confirm sheet before a switch turns Public, and nothing changes until Confirm; a failed preview still offers Confirm, and turning a switch Private stays one tap. Tests: `decklab/tests/test_visibility_preview.py`, `test_visibility_ui.py`. Nothing is Public yet, and Claude never changes a member's switch.

---

## E11: Run and trust the system

Keeping Deck Lab running, safe and believable, by Matt as the household's admin and by Claude Code working for him at the PC. It covers the server and its Cloudflare tunnel and "Deck Lab is off" page, the PostgreSQL database with its nightly backup, export, check and restore check, the audit trail on #/activity, the `python -m decklab.db` commands Claude works through (previews, `--expect` guards, `-m` messages, exit codes), the card data's background refresh, Forge upkeep and the Safari Simulator suite. Every write is one audited change set, Matt's own command-line writes are recorded as his, and backups are checked by restoring them.

Open: E11-S02, E11-S28, E11-S30, E11-S31, E11-S49 to E11-S52, E11-S58 (its checks on the Linux PC).

**E11-S01** · Matt · must · M · built

As Matt, the household admin, I want to start, stop and restart Deck Lab from any window and see in one place whether it, its network and its tunnel are healthy, so that the household and members can reach it and I know what to fix when they can't.

- Given the task is installed, when I run `homenet start`, then it waits for the page to answer and prints its addresses, or shows the log lines written since this start.
- Given one server is running, when I run `start` again, then no second server starts and I'm told so.
- Given matchups are playing, when I run `homenet stop`, then they save every finished game before the server ends.
- Given the code changed since the server started, when I run `homenet status`, then it warns that the server is still running the old code and should be restarted.
- Given `homenet status` reports any PROBLEM line (server, network, firewall, tunnel), when it ends, then it exits 1.

Evidence:
- `decklab/lib/homenet/commands.py`: cmd_start, _start_task, cmd_stop, cmd_restart, cmd_status, check_tunnel
- `decklab/lib/homenet/checks.py`: check_network, check_firewall, exit_code
- `decklab/lib/server_run.py`: _stop_handler, _wait_for_matchup, FORGE_STOP_WAIT
- `scripts/decklab.cmd`; `decklab/README.md`, "Stop, start and restart"
- `decklab/tests/test_homenet.py`, `test_homenet_checks.py`

**E11-S02** · Matt · should · S · partial

Awaiting: phone

As Matt, the household admin, I want members away from home to be told plainly when Deck Lab's PC is off or the server isn't started, so that they don't think it's broken.

- Given the server isn't running, when User1 opens decklab.example.com after signing in, then she sees a page saying Deck Lab is off (503, retrying by itself every 30 seconds), not a raw Cloudflare error; an `/api/` request gets a 503 JSON answer with reason `off`.
- Given the PC comes back, when she reloads (or the page retries), then the live page opens.
- Given the server answers, when any request passes through, then it reaches Deck Lab unchanged.

Decided (Matt, 2026-10-13): a friendly "Deck Lab is off" message is enough; cached last-seen deck lists are not wanted (E11-S27).

Now: the Worker was deployed on both hostnames behind Access on 2026-10-17 ([HISTORY.md, The "Deck Lab is off" Worker](../HISTORY.md#the-deck-lab-is-off-worker-and-the-user-testing-checklist-2026-10-17)).

Evidence:
- `decklab/cloudflare/worker.mjs`: handle, isOff, offResponse, OFF_STATUSES; `off-page.mjs`: offPage; `wrangler.toml`
- `decklab/lib/server_http.py`: ORIGIN_HEADER (`X-Deck-Lab-Origin` on every answer, in _send)
- `decklab/cloudflare/test/worker.test.mjs`; `decklab/tests/test_cloudflare_worker.py`: test_the_worker_tests_pass, test_the_worker_looks_for_the_servers_header
- `decklab/README.md`, "From outside the home"

Gap: checked live only without a sign-in (Access answers first). Matt still has to check, signed in on a phone, the off page with Deck Lab stopped and then started again, and a deck save and an accessory photo upload through the Worker; and at the next Worker deploy, deploy with README's `--config wrangler.local.toml` (The real routes; from E11-S62, 2026-11-13).

**E11-S03** · Matt · must · L · built

As Matt, the household admin, I want the database backed up, copied off site and checked every night, with a restore actually tested, so that I can trust the data now that it no longer lives in git.

- Given the nightly task is installed, when 03:30 passes with me logged on, then backup, prune, the visits' prune, export and check run, and each is recorded in ops.backup_run.
- Given a night was missed because the PC was off, when it is next on, then the nightly runs as soon as possible.
- Given the last good restore check is older than `restore_check_days` (28), when nightly runs, then the newest dump is restored to a scratch database and its row counts and content digests are compared.
- Given a step failed, when I run `python -m decklab.db status`, then it shows the last dump, export, restore check and check that worked, a failed restore check or check with its detail, and a warning when the last good dump is too old; `check --history` lists each check run with its failed sub-checks, and `decklab/data/logs/db.log` names any failed step.
- Given the copy to the NAS fails, when backup runs, then the dump stays in the staging folder and the command exits 1.

Evidence:
- `decklab/db/schedule.py`: task_xml (03:30, InteractiveToken, StartWhenAvailable)
- `decklab/db/nightly.py`: run, _restore_check_if_due, restore_check_due
- `decklab/db/backup.py`: run_backup, copy_to, run_restore_check, status
- `decklab/db/check.py`: run, history
- `decklab/README.md`, "Backups", "The nightly check", "The nightly task"

**E11-S04** · Matt · should · M · built

As Matt, the household admin, I want the move to the database finished by retiring the file rollback once I'm confident in it, with a week of side-by-side checks written up, so that the old rollback tooling stops costing upkeep without risking data.

- Given the database had run cleanly for two nights, when Matt said yes on 2026-10-14, then phase 5b removed the rollback tooling and gates, after tagging the last commit that had them (`pre-phase5b`).
- Given the week of nightly checks from 2026-10-13 to 2026-10-19, when it ended, then a report in `magic/reports/` says whether every night's dump, prune, export, check and restore check worked, and names any failure.
- Given the week has ended (from 2026-10-20), when I run `python -m decklab.db status`, then it says the side-by-side checks ended on 2026-10-19.
- Given the week has ended, when the nightly decides whether a restore check is due, then it goes by the default `restore_check_days` (28), since `config.json` no longer overrides it.

Now: the week ended clean on 2026-10-19 ([HISTORY.md, The week of side-by-side checks ended](../HISTORY.md#database-the-week-of-side-by-side-checks-ended-2026-10-19-db1)).

Evidence:
- `magic/reports/2026-10-19-database-check-week.md`
- `decklab/config.json`: database.side_by_side_until
- `decklab/db/backup.py`: side_by_side_until, status
- `decklab/db/conn.py`: DEFAULTS (restore_check_days)

**E11-S05** · Matt · must · M · built

As Matt, the household admin, I want to be warned on any page, in plain words, when the server needs a restart, migrations are pending, a backup is stale or a check failed, so that I notice problems without opening a terminal.

- Given the checkout's code differs from the running server's, when anyone loads a page, then the banner asks for a reload or says the PC needs a restart.
- Given the last backup or check is older than `stale_backup_hours` (36) or a check failed, when an admin loads a page, then the banner says so, and a member doesn't see that detail.
- Given the database can't be reached, when anyone loads a page, then they're told wishlists, settings and play records can't be saved right now, and (when the inventory copy is stale) that the collection, decks, orders, products, watchlist and accessories can't be saved either; writes answer 503 quickly.
- Given a page update on an iPhone or iPad, when I use Reload page from the avatar menu or the update banner, then a fresh page and versioned scripts and styles load without clearing website data, and the current route and the editor's unsaved-changes guard are kept.

Evidence:
- `decklab/web/version.js`: versionInfo, databaseMessages, reloadDeckLab, showVersionWarning
- `decklab/web/shell.js`, `decklab/web/index.html`: `#menu-reload`
- `decklab/lib/dbstatus.py`: check, checks_warning, view; `decklab/lib/build.py` (restart_required, assets_changed)
- `decklab/lib/server_http.py` (`?v=` on every script and stylesheet URL)
- `decklab/README.md`, "The database warning banner"

**E11-S06** · Matt · must · L · built

As Matt, the household admin, I want to see who changed what, when and why, Claude's changes included, filtered to what each viewer may see, so that I can check that the work done for me matches what I asked.

- Given any database write, when it is saved, then it is one change set with an actor, a source and a non-blank message (enforced by the database).
- Given I open #/activity, when I filter by person (Claude included) or by kind, then I see plain headlines grouped by day, with messages and reasons and links to decks, cards and orders.
- Given a change touched another space, or User1's wishlist or accessories, when I view Activity, then I don't see those rows, and I see a change's message and reason only when I may see every row of it; an admin has no override.

Now: Activity has stayed within each viewer's space since 2026-10-18 ([HISTORY.md, Activity stays within its space](../HISTORY.md#activity-stays-within-its-space-2026-10-18)).

Evidence:
- `decklab/db/conn.py`: change; `decklab/db/migrations/0001_foundation.sql`, `0006_decks_accessories.sql` (`btrim(message) <> ''`)
- `decklab/lib/api/activity.py`: activity_view, visible_change
- `decklab/web/activity.js`: activityKinds, activityPeople, activityDayName, activityLink
- `decklab/tests/test_activity_privacy.py`: test_web_and_cli_mixed_messages_and_reasons_are_hidden_even_from_actor_and_admin
- `decklab/README.md`, "Activity"

**E11-S07** · Matt · should · S · built

As Matt, the household admin, I want my own command-line changes told apart from Claude's in the audit trail, so that Activity says honestly who made each change.

- Given I run a `python -m decklab.db` write myself, when I name myself with `--actor matt`, then Activity shows it as Matt's from the command line.
- Given Claude runs the same command, when no actor is given, then it shows as Claude's.
- Given an actor isn't a known profile (or is blank or reserved), when a write is attempted, then it is refused before anything is read or written.

Now: built 2026-10-15 for every audited write command; system maintenance keeps its own actors ([HISTORY.md, Name the person making command-line changes](../HISTORY.md#name-the-person-making-command-line-changes-2026-10-15)).

Evidence:
- `decklab/db/cli_actor.py`: add_argument, resolve
- `decklab/tests/test_cli_actor.py`: test_every_audited_leaf_accepts_an_actor_and_defaults_to_none, test_unknown_actor_is_refused_without_an_audited_write, test_profile_and_default_actors_reach_the_audit_trail_and_preserve_wishlist_privacy
- `decklab/README.md`, "Naming the command-line actor"

**E11-S08** · Matt · could · L · built

As Matt, the household admin, I want to undo a wrong change from the audit trail, so that a mistaken receipt, merge or removal can be put right without asking Claude to work out the reverse.

- Given a simple change set (a collection or token edit), when I tap Undo on Activity, then an inverse change is previewed and saved as a new change set with its own message.
- Given rows have changed since, when I try to undo, then I'm told which rows conflict and nothing is written.
- Given a deck change, when I want it back, then the deck's History opens the old revision as a draft to save.

Completed source scope (2026-11-11): the remaining recorded forward families are implemented: token additions/removals with allocator moves, complete collection identity/mixed edits, schema-aware queue targets, combined accessory record/crop edits, product-only Shared-kit changes, and coupled order/queue lifecycles. Wishlist add/remove/set and the existing import/receipt/trade protocols cover their current writers; a deck change uses History as a draft. Every inverse remains a whole-source review, a fresh locked recheck and a new audited change, with conflicts refusing the whole operation. This is bounded recovery of recorded facts, not a guarantee that every historical change can safely be reversed.

Coupled order/queue completion: one unreceived order add with fulfilment, cancellation or removal that returns queue intent now reverses with its complete 1–50 queue rows and recorded card/token/product payloads, including proven sorted product-status survivor moves. One reason authorises the whole inverse. Ordinary refresh recomputes availability from current deck text; it never restores old authored lists, prose, categories, handwritten notes or private kit. Source/current/latest/ABA, current-context targets, exact order/item/queue/deck audit effects and unique newer audit IDs are proved before commit. Member/private-kit-only changes do not alter the review receipt; own queue and intrinsic home data still fence it. The corrected broader run passes 271 checks with four guarded PostgreSQL class skips; final focused 35 checks pass. Six new guarded PostgreSQL cases and the final rendered matrix are qualified separately below and in HISTORY.

Now (2026-10-26): Activity Undo supports narrow row UPDATE and collection INSERT/DELETE inverses, [removal of an unused added token-card row](../HISTORY.md#undo-one-unused-added-token-card-row-2026-10-26-e11-s08), and complete batches of 2-50 collection positive-quantity/condition/language/notes updates. Each uses an authoritative complete-source review and a separate audited inverse, with no partial batch selection. Quantity batches use `batch_update`; metadata-only sources retain `batch_metadata`. Decreases require full holder/Stand-ins certainty and whole-candidate aggregate capacity, without claiming printing freedom or moving packed cards. Historical notes restore verbatim as database text and display as wrapping literal text; malformed representations refuse before the inverse. The quantity extension passed 61 backend checks (12 actual PostgreSQL), 22 UI checks without skips and 12 isolated native light/dark cases with zero actual browser writes; the final combined Undo regression passed all 231 checks without skips. See [HISTORY.md](../HISTORY.md#undo-positive-collection-quantities-in-a-bounded-batch-2026-10-26-e11-s08). Deck History still opens an old revision as a draft. Since 2026-10-29 deleted token cards restore under fresh ids (one row, or a whole change of 2-50), and a whole change that added 2-50 token-card rows is removed together with one reason, all or nothing, under a pre-commit proof of exactly those DELETEs ([HISTORY.md](../HISTORY.md#remove-added-token-cards-together-2026-10-29-e11-s08-slice)). Since 2026-10-30 a change that only updated the values of 1-50 purchase-queue rows (a `watchlist set`, or a shop check's `watchlist apply` that kept every row in place) restores every row's recorded values in place, by id, for home's order editors, all or nothing, under a pre-commit proof of exactly those UPDATEs with positions unchanged ([HISTORY.md](../HISTORY.md#restore-purchase-queue-updates-2026-10-30-e11-s08-slice)). Since 2026-10-31 a change that only added 1-50 queue rows has them removed together with one reason, and one that only removed 1-50 has them restored as new rows under fresh ids in their old relative places, for the same viewers, all or nothing, under a pre-commit proof of exactly those DELETEs or INSERTs with every other row's position unchanged ([HISTORY.md](../HISTORY.md#undo-added-or-removed-purchase-queue-rows-2026-10-31-e11-s08-slice)). Also since 2026-10-31 a change that only edited 1-50 of a space's token-card rows (a `tokens edit` beyond its quantity or notes, or several rows at once) restores every row's recorded values in place, by id, for that space's own token editors, all or nothing, with the Tokens page's row, name and never-merge rules, the list's order and packed token cards kept, under a pre-commit proof of exactly those UPDATEs with positions unchanged ([HISTORY.md](../HISTORY.md#restore-edited-token-cards-in-place-2026-10-31-e11-s08-slice)). Also since 2026-10-31 a queue change that mixed updates, additions and removals of 2-50 rows (a shop check's `watchlist apply` that edited some rows and added or removed others, or an `add_many` that added rows and raised others) is undone whole in one inverse for the same viewers, with one reason when it removes a row, under the same per-row checks, latest-change fence for restored rows and a pre-commit proof of exactly those UPDATEs, DELETEs and INSERTs ([HISTORY.md](../HISTORY.md#undo-mixed-purchase-queue-changes-2026-10-31-e11-s08-slice)). Also since 2026-10-31 the 2-50 collection-row restore (`batch_add`) and removal (`batch_remove`) are proved before commit from their own audit rows and reason, like the other batch slices, or roll back; nothing outside Undo writes several collection INSERTs alone, and only `collection apply` writes several DELETEs alone ([HISTORY.md](../HISTORY.md#prove-collection-row-batch-undo-before-commit-2026-10-31-e11-s08-slice)). No real operation writes a token-card change that mixes edits with additions or removals (2026-10-31): every token write is one row, or only additions (`tokens.add_many`), and every other change touching token cards also writes orders, collection rows, decks or products; the only mixed shape is an addition or removal that also renumbered other rows' positions, which belongs with moved rows ([HISTORY.md](../HISTORY.md#no-mixed-token-card-undo-yet-nothing-makes-one-2026-10-31-e11-s08-slice)). Since 2026-11-04 a receipt that corrected a part's rows at the door is undone whole too: the rows go back as ordered with the order's fulfilment notes, under the same latest-audit and exact put-back checks ([HISTORY.md](../HISTORY.md#undo-a-receipt-that-corrected-its-rows-2026-11-04-e11-s08-slice)). Since 2026-11-05 Activity's wishlist Undo also reverses an addition that moved 1-50 other entries along to make room (an add at an index, such as the Wishlist page's Undo of a removal): the entry goes and the moved entries go back to their places, lowest first, in one new audited change, owner only, under the latest-owner-audit fence and a pre-commit receipt ([HISTORY.md](../HISTORY.md#undo-a-wishlist-addition-that-moved-other-entries-along-2026-11-05-e11-s08-slice)). Since 2026-11-05 a wishlist removal is also put back after later changes to the list, at its old position, when nothing since touched that position or the card ([HISTORY.md](../HISTORY.md#undo-a-wishlist-removal-after-later-changes-2026-11-05-e11-s08-slice)); no code writes a wishlist change of several entries, so none needs an inverse. Since 2026-11-06 a token-card edit that reordered the list is also restored, including its position-only source rows, under the latest-space-token-audit fence and a proof of the ordinary writer's exact UPDATEs, sorted stock, positions and unchanged packing; the preview shows only real value edits ([HISTORY.md](../HISTORY.md#undo-token-edits-that-reordered-the-list-2026-11-06-e11-s08-slice)). The remaining forward families listed at that point are covered by the 2026-11-11 extensions; the explicit safety and design boundaries below remain.

Product-only kit extension (2026-11-11): complete1–50 product_status-only kit changes now restore whole through ordinary kit.set, with recognised correctly typed Shared IDs on both sides, exact canonical owned/intact status, selected current product metadata/card lists, latest source/current kit and available-box proof. Unrelated private accessory/member data and global revisions do not enter the receipt. Exact opposite SQL rows and unique newer IDs, absent reason and unchanged other data are proved before commit. One initially unchecked whole-kit acknowledgement sends only source/receipt/confirm_kit. Mixed deck/product changes have no partial inverse and retain the required Deck History-to-draft/manual product workflow. Stale/preview data refuse; only the known0014 blank token_cards addition is normalized for legacy source/actual audit, never nonblank packing.89 focused cases were covered by the88-case broad run plus selected-product repeat;23 latest pure/API/UI checks pass after root legacy/stale fixes. Six guarded PG cases await CI. Diagnostic6 strict native states passed with cleanup; final18 stable states remain. No new storage, history/photo recovery or actual data change.

Combined crop/record extension (2026-11-11): a distinct accessory_photo_record_update restores crop plus all permitted text/link/capacity/count/owner/kind facts together, using fullRAW13 source/current/restored records, unchanged id/image, current-photo name/size/hash/version and exact one-row inverse audit under the normal lock. Owner/kind changes retain unused-kit proof; details/capacity/count corrections may retain current holders. Both current-photo crop views must decode before an independent initially unchecked photo acknowledgement, and a separate whole-record acknowledgement covers the actual count/units/sharing, including zero-stock references. Existing standalone actions keep exclusive flags. Row/photo races, tampered audit/receipts, changed UI ownership and unknown Save require refusal/reload without automatic retry.362 broad accessory checks pass with ten expected skips;54 focused and the final seven UI checks pass (overlap), with five guarded PG cases awaiting CI. Diagnostic8 strict native states passed with cleanup; full24 committed-source capture remains. No historical photo byte recovery or archive/retention/export expansion is introduced.

Whole collection source extension (2026-11-11): complete1–50 own-space identity/mixed changes now review every current/restored printing together, with explicit reason and whole physical-stock confirmation where needed. Ordinary writers reproduce the original and inverse; current/latest/full-candidate holder/Stand-in and aggregate checks apply, then commit proves unique positive newer actual audit IDs, exact rows/reason and unchanged other data. Current locations survive same-key details/count changes and uniquely provable printing replacements; ambiguous nonblank lineage and location-only recovery refuse rather than guess. Invalid historical names/printings are not invented.319 broader checks and28 latest feature checks pass, with five new guarded PG cases and a12-case render adapter awaiting qualification. No actual data changed.

Current source progress (2026-11-11): token additions/removals with position-only survivor moves now undo whole, including a single physical target hidden behind the first two move rows. Complete source/ownership/latest fences reconstruct and prove the ordinary forward effect; inverse allocator UPDATEs and fresh restored ids are proved before commit, preserving survivor facts and packing. Preview shows physical targets only, with the existing whole-count confirmation/reason, and keeps the50-total-audit-row source/inverse bound. Pure position-only/noncanonical sorting still refuses. The optional0026 queue target now round-trips historical14-column and current nullable numeric audit images; only that exact additive schema difference is normalized, and changed targets bind a fresh source/preference receipt. UI displays the AUD unit target, with no paid-price interpretation.149 executed token checks pass with two guarded PG classes skipped and three new real-PG cases included for CI;93 queue/schema/UI checks and88 latest combined checks pass (overlap). No live records changed. Remaining closure work is coupled queue/order inverses, reconstructable collection identity/mixed sources and the final actual-writer accessory/wishlist scope audit.

Evidence:
- `decklab/lib/inventory/undo.py`, `pg.py`, `decklab/lib/state/pg.py`: complete original audit source, latest original audit-row id, full after-state and inventory/deck revision checks under the normal write lock; one new inverse audit without changing the original
- `decklab/lib/api/activity_undo.py`, `activity.py`: advisory candidate hint, separate authorized own-space preview/apply, protected row-label conflicts and actual restored-row/save receipts
- `decklab/web/activity-undo.js`, `activity.js`, `history.js`: explicit Save Undo, no display-row write authority, unknown/stale outcomes require reload, bounded filter/page-depth refresh, and Open as a draft for deck revisions
- `decklab/tests/test_inventory_undo.py`, `test_activity_undo_api.py`, `test_activity_undo_ui.py`: source scope, collisions, changed/touched rows, held reductions, exact preview/receipt values and current UI ownership
- `decklab/tests/test_inventory_undo_insert.py`, `test_inventory_undo_insert_pg.py`, `test_activity_undo_insert_api.py`, `test_activity_undo_remove_ui.py`: single global INSERT eligibility, whole-row removal, strict physical-use proof, required reason/audit, null-restored absence receipts and unchanged UPDATE protocol
- `decklab/tests/test_inventory_undo_delete.py`, `test_inventory_undo_delete_pg.py`, `test_activity_undo_delete_api.py`, `test_activity_undo_add_ui.py`: single global DELETE scope, latest absent key, canonical paper/finish and exact add simulation, explicit whole-quantity ownership confirmation, full restored-row/added-key receipts and unchanged earlier protocols
- `decklab/tests/test_inventory_undo_batch.py`, `test_inventory_undo_batch_pg.py`, `test_activity_undo_batch_api.py`, `test_activity_undo_batch_ui.py`: 2-50 global positive-quantity/condition/language/notes UPDATE rows, unfiltered 51-row bound, own-space privacy before labels, unique/latest/full-current receipts, whole-candidate holder/Stand-ins and aggregate reduction checks, verbatim notes and malformed-text refusal, exact atomic inverse, complete keyed save receipts and literal wrapping UI text
- `decklab/lib/inventory/undo_token_batch_remove.py`, `test_inventory_undo_token_batch_insert.py`, `test_inventory_undo_token_batch_insert_pg.py`, `test_activity_undo_token_batch_insert_api.py`, `test_activity_undo_token_batch_remove_ui.py`: a whole change of 2-50 own-space token-card INSERTs removed together (2026-10-29), all or nothing, with one reason, counts-and-reasons-only refusals (edited or removed since, packed, unverified pairing, ambiguous identity, over 50), 404 for another space and a pre-commit proof of exactly those DELETEs with survivors, positions and packing unchanged
- `decklab/lib/inventory/undo_watchlist.py`, `api/activity_watchlist_undo.py`, `web/activity-undo-watchlist.js`, `test_inventory_undo_watchlist.py`, `test_activity_undo_watchlist_api.py`, `test_activity_undo_watchlist_ui.py`, `test_inventory_undo_watchlist_pg.py`: a whole change of 1-50 purchase-queue value UPDATEs restored in place (2026-10-30), home's `orders.edit` viewers only (404 for a member, 403 for User1 after review), counts-and-reasons-only refusals (moved, edited or removed since, not a valid queue row now, would repeat another row, over 50) and a pre-commit proof of exactly those UPDATEs, positions and other rows unchanged
- `decklab/lib/inventory/undo_watchlist_rows.py`, `test_inventory_undo_watchlist_rows.py`, `test_activity_undo_watchlist_rows_api.py`, `test_activity_undo_watchlist_rows_ui.py`, `test_inventory_undo_watchlist_rows_pg.py`: a whole change of 1-50 added purchase-queue rows removed with one reason, or 1-50 removed rows restored under fresh ids at their recorded relative positions (2026-10-31), the same viewers, counts-and-reasons-only refusals (edited or removed since, not a valid queue row now, would repeat another row, over 50), a restore refused once the queue has changed since the removal, a refused placement that would renumber a current row, and a pre-commit proof of exactly those DELETEs or INSERTs with every other row's position unchanged
- `decklab/lib/inventory/undo_collection_rows.py`, `test_inventory_undo_collection_rows.py`, `test_activity_undo_collection_rows_api.py`, `test_inventory_undo_collection_rows_pg.py`: a pre-commit proof (2026-10-31) of exactly the INSERTs or DELETEs of a 2-50 collection-row restore or removal, the saved collection and survivors' locations, nothing else changed and the reviewed reason, or rollback
- `decklab/lib/inventory/undo_watchlist_mixed.py`, `api/activity_watchlist_mixed_undo.py`, `web/activity-undo-watchlist.js`, `test_inventory_undo_watchlist_mixed.py`, `test_activity_undo_watchlist_mixed_api.py`, `test_activity_undo_watchlist_mixed_ui.py`, `test_inventory_undo_watchlist_mixed_pg.py`: a whole queue change of 2-50 rows mixing UPDATEs, INSERTs and DELETEs undone in one inverse (2026-10-31), composing the update and added/removed slices' checks, the same viewers, one reason only when an added row is removed, counts-and-reasons-only refusals (moved, edited or removed since, not a valid queue row now, would repeat another row, audit record unreadable, over 50), the latest-change fence when rows come back, a refused renumbering placement and a pre-commit proof of exactly those UPDATEs, DELETEs and INSERTs with every other row's position unchanged
- `decklab/lib/inventory/undo_token_edit.py`, `api/activity_token_edit_undo.py`, `web/activity-undo-tokens.js`, `test_inventory_undo_token_edit.py`, `test_activity_undo_token_edit_api.py`, `test_activity_undo_token_edit_ui.py`, `test_inventory_undo_token_edit_pg.py`: a whole change of 1-50 own-space token-card value UPDATEs restored in place (2026-10-31), the space's own `tokens.edit` viewers only (404 for another space, an admin's included), counts-and-reasons-only refusals (moved, edited or removed since, not a valid token row now, names or printing unchecked, would name the same card as another fully known row, would move in the list, would change or exceed packed token cards, over 50) and a pre-commit proof of exactly those UPDATEs, positions, other rows and packing unchanged
- `decklab/lib/inventory/undo_tokens.py`, `test_inventory_undo_token_insert.py`, `test_inventory_undo_token_insert_pg.py`, `test_activity_undo_token_insert_api.py`, `test_activity_undo_token_remove_ui.py`: verified token INSERT pairing and stable id/position, duplicate/packing/allocation refusals, one-row removal with unchanged survivors, physical-card totals and exact stable-id receipts

- `decklab/tests/test_inventory_undo_batch_insert.py`, `test_inventory_undo_batch_insert_pg.py`, `test_activity_undo_batch_insert_api.py`, `test_activity_undo_batch_remove_ui.py`: complete INSERT-only scope and 50/51 bounds, strict physical proofs, exact survivors/absence, real restoration/removal cycle, mixed raw-import refusal, reason, stale/ABA guards, atomic rollback and literal full-row UI

- `decklab/lib/state/wishlist_undo.py`, `pg_wishlist_undo.py`, `api/wishlist_undo.py`, `test_wishlist_undo.py`, `test_wishlist_undo_api.py`, `test_wishlist_undo_pg.py`, `test_activity_wishlist_undo_ui.py`: exact profile ownership before source/body authority, complete source, raw/null identity and list fences, audit ABA versions, same-connection inverse, exact actual audit/list receipt, rollback, unknown reply and literal metadata UI

Latest-owner wishlist entry additions/removals are implemented as `wishlist_remove`/`wishlist_add`, with explicit null/full-entry previews and no diff fields or stock controls. Only a single complete source that is still the latest own-list audit row qualifies, preventing logical-name ABA at another position. Ordinary same-cursor helpers must reproduce exact survivors or the old free position without moves; sparse/occupied slots refuse. Receipts prove actual full restoration or exact name absence, the whole list and a newer audit version. All 300 targeted checks passed without skips, including 45 guarded PostgreSQL and 129 UI checks; both actions passed 24 native cases with zero actual writes. See [HISTORY.md](../HISTORY.md#undo-the-latest-wishlist-entry-addition-or-removal-2026-10-26-e11-s08).

One exact owner-profile wishlist printing/notes/source UPDATE inverse is implemented through `/api/activity/wishlist-undo`. It preserves raw name/profile/position, validates both nullable printing pairs and proves the full global source and ordered list with latest target/owner audit evidence, and saves through one admitted connection and wishlist lock. Scripts, home companions and admins gain no override; historical source remains literal text without enrichment. The distinct profile-only protocol proves the actual entry, expected whole-list digest and a newer bigint audit revision. All 271 targeted checks passed without skips, including 39 guarded PostgreSQL and 120 UI checks; 12 isolated native cases passed with zero actual writes. Broader wishlist changes remain; see [HISTORY.md](../HISTORY.md#undo-a-wishlist-printing-preference-2026-10-26-e11-s08).

Whole added-row batch removal is implemented as `batch_remove`: 2-50 global own-space INSERTs, unique/latest/full current rows and both revisions, one complete ordinary-removal candidate and strict per-target nonbasic/unheld physical proofs. Any same-name holder refuses despite surplus. Exact survivors and other data, valid empty collections and actual unique removed-key receipts are checked; one reviewed removal reason covers the batch with no partial selection. Imports and receipts remain unavailable when their complete global audit includes other rows. All 387 final checks passed without skips, including 55 guarded disposable PostgreSQL and 104 UI cases. Twelve final isolated native cases passed, including focused reason visibility and zero actual browser writes. See [HISTORY.md](../HISTORY.md#remove-a-complete-unused-added-collection-batch-2026-10-26-e11-s08).

Whole deleted-row batch restoration is implemented as `batch_add`: 2-50 global own-space DELETE rows, unique/latest absent keys, exact canonical paper/finish and ordinary Add round-trips, both revisions and one atomic candidate/audit. Preview marks physical confirmation required and supplies full historical rows with `current: null`, never zero or UPDATE fields. One initially unchecked confirmation covers every recorded copy across all printings; cancel/reopen resets it, and fewer copies require manual Collection entry. All actual restored rows must match keyed receipts, with no partial selection or mixed UPDATE/DELETE source. The final combined group passed all 292 checks without skips, including 47 guarded disposable PostgreSQL and 46 UI checks; 12 native light/dark cases passed with zero actual browser writes. Independent final source/test/UI review is clear. See [HISTORY.md](../HISTORY.md#restore-a-complete-deleted-collection-row-batch-2026-10-26-e11-s08).

Whole imports and receipts (2026-10-27): Activity Undo reverses a complete collection import (`import_undo`, its space's own people) or a receipt of whole order parts (`receipt_undo`, home admins) as one audited change with a reason. Every written row must still be as the change left it and the latest touch; the inverse must restore exactly those rows and nothing else, checked on the database's rows; held cards, tracked basics and possibly packed tokens refuse. Receipts refresh the deck tables again; an import's upload stays kept. Split or extra-copy receipts remain unsupported (corrected ones are supported since 2026-11-04). See [HISTORY.md](../HISTORY.md#undo-a-whole-import-or-receipt-2026-10-27-e11-s08).

Evidence: `decklab/lib/inventory/undo_mixed.py`, `api/activity_mixed_undo.py`, `inventory/pg.py` (`undo_audit_rows`, `undo_latest_rows`), `web/activity-undo.js`; `test_inventory_undo_mixed.py`, `test_activity_mixed_undo_api.py`, `test_activity_mixed_undo_ui.py`, `test_inventory_undo_mixed_pg.py`.

Accessory text-row Undo is implemented (2026-10-27) for one global UPDATE changing only brand/name/colour/notes, using normal owner/shared permissions and exact full-row round-trips. It retains the current photo and kit, including unaudited image bytes; no historical-photo inverse is claimed. Complete source/latest-target and owner-scoped list receipts are rechecked under the inventory lock, without exposing global revisions or invalidating on another owner's private changes. The ordinary edit must produce exactly one opposite audit row and the full expected snapshot before commit. Verification builds an uncached provisional snapshot, preventing failed inverses from leaking into a later reused revision. All 644 final targeted checks passed without skips (106 guarded disposable PostgreSQL, 140 Undo UI); 12 isolated native cases passed with zero actual writes. See [HISTORY.md](../HISTORY.md#undo-accessory-text-details-2026-10-27-e11-s08).

The same accessory UPDATE protocol now also restores saved product-link/image-source URL strings, alone or mixed with the four earlier fields. Current/restored entries contain all ten metadata fields; diff membership includes the six text fields and recorded capacity. Exact ordinary URL forms/limits and raw round-trips remain required, without hostname normalization, fetching or clickable rendering. A restored image-source URL is explicitly not verified against the retained current photograph. New pure/API/PostgreSQL/UI coverage and the final focused result are recorded in [HISTORY.md](../HISTORY.md#restore-recorded-accessory-links-2026-10-27-e11-s08); the story remains partial.

One complete global image-free accessory INSERT can now be reversed as `accessory_remove`, removing the whole current record with one explicit audited reason. Full13 TEXT stock/capacity facts and null restoration have a distinct protocol from UPDATE meta10; exact source/current/latest/owner-scoped evidence, ordinary removal, complete survivors/other data and one actual DELETE receipt are required, including final-empty lists. Strict home deck/product/status and kit certainty refuse target references, wrong-kind/unresolved/legacy links, strays, malformed sources and photos/orphans. Eligibility is checked again under the same inventory lock; unrelated kit edits are preserved without a global revision receipt. See [HISTORY.md](../HISTORY.md#remove-one-unused-added-accessory-record-2026-10-27-e11-s08) for focused validation. Other accessory recovery remains.

Evidence: `decklab/lib/inventory/accessory_undo.py`, `api/accessory_undo.py`, `inventory/pg.py`, `web/activity-undo.js`; `test_accessory_undo.py`, `test_accessory_undo_api.py`, `test_accessory_undo_pg.py`, `test_activity_accessory_undo_ui.py` cover source/ownership, exact candidate/actual audit, rollback-cache revision reuse, scoped privacy and literal text review.

One image-free global accessory DELETE is also restorable as `accessory_add`, but only when ordinary Add derives the exact historical id/full13 row, leaving all survivors, kit and photos unchanged. Existing or later-touched ids, nonreproducible renamed identities, photo/orphan or uncertain/target kit references refuse generically without leaking candidate ids or a hidden namespace. Canonical empty current lists and reproducible suffixes are supported. Distinct null/full13/confirmation-required review and exact added-id/restored-row/scoped-digest/new-audit receipts require explicit `confirm_restore: true`. Positive stock is confirmed in addition to existing records; zero stock confirms reference-record intent without claiming owned stock increases. See [HISTORY.md](../HISTORY.md#restore-one-image-free-deleted-accessory-record-2026-10-27-e11-s08); broader recovery remains.

Recorded box capacity is also supported in the same UPDATE protocol, alone or with text details: exact blank/1-9999 TEXT on deck boxes, blank on other kinds, with META10/FIELDS7 and the same source/current/latest/scoped/actual-row proofs. Normal Edit semantics permit a held-box correction; existing fit warnings may change, while stock, kit assignments and photos stay unchanged. The review names sleeved-card capacity without claiming physical fit or adding ownership/reason controls. ADD/REMOVE retain independent exact13 schemas. See [HISTORY.md](../HISTORY.md#restore-recorded-box-capacity-2026-10-27-e11-s08); the story remains partial.

Recorded accessory quantity correction is also implemented as distinct `accessory_stock_update`: one global UPDATE must actually change canonical TEXT quantity 0-9999, optionally with the seven supported recorded details. Exact META11 current/restored facts and actual full-row audit proof preserve id/kind/owner/image/crop, current photographs and kit. Normal held-row Edit semantics retain shortage/availability warnings. Explicit whole-count consent distinguishes individual sleeves, items and a zero-stock reference record; Save sends source/expect plus `confirm_stock: true`, never proposed quantities or metadata. Other actions reject that flag. See [HISTORY.md](../HISTORY.md#restore-recorded-accessory-counts-2026-10-27-e11-s08); broader recovery and status counts remain unchanged.

An unused record's own/Shared owner correction is also implemented as distinct `accessory_owner_update`, with exact META11 including unchanged quantity and a separately confirmed access change. Both source owners must be writable and form exactly Shared plus one configured home profile, even for scripts. Complete kit certainty refuses held, stray, wrong-kind or unreadable references; a new reference blocks the locked save. Ordinary Edit retains photos/kit and exact source/latest/scoped/actual-audit proofs, including an absent audit reason. Supported details may accompany the owner change, while id/kind/stock/image/crop and all Public/Private switches remain unchanged. See [HISTORY.md](../HISTORY.md#restore-unused-accessory-sharing-2026-10-27-e11-s08); the story remains partial with unchanged counts.

An unused record's kind correction is also implemented as distinct `accessory_kind_update`/META11: a real kind difference, immutable id/owner/numeric quantity/image/crop, optional supported recorded details/capacity and explicit classification/whole-count consent. Both sides show their own sleeve/item units; zero retains reference-record intent. Complete kit certainty is checked before review and locked save, ordinary Edit retains photos/kit, and the exact restored list is sorted by kind/id with all survivors proved. Opposite actual audit and eleven-cell receipts retain the scoped/source/latest fences and absent audit reason. See [HISTORY.md](../HISTORY.md#restore-unused-accessory-kinds-2026-10-27-e11-s08); broader recovery and story counts remain unchanged.

Combined corrections made by ordinary accessory Edit are also implemented as `accessory_record_update`/META11 when at least two of owner/kind/quantity actually change. Both complete records and side-specific units are reviewed with one explicit classification/count/sharing confirmation. Id/image/crop stay exact; all supported recorded details may accompany the correction. Existing writable-owner and configured Shared/home pair rules, strict unused proof, normal Edit, sorted full survivors, actual opposite audit/absent reason, scoped latest/source/current fences and exact eleven-cell receipt apply. Earlier single-category action/flag contracts remain separate, and no partial correction is saved. See [HISTORY.md](../HISTORY.md#restore-combined-accessory-corrections-2026-10-27-e11-s08); broader recovery and story counts remain unchanged.

Crop-only recovery is also implemented as `accessory_crop_update`: exact RAW13 current/restored rows, one crop diff, pinned current-photo name/size/full hash/epoch version and explicit current-photo acknowledgement after both read-only views decode. Historical coordinates apply to the verified current bytes; no historical photograph is recovered. Source/current/latest/scoped and full photo fences are rechecked under the write lock, with actual target-byte reads on that same connection before and after ordinary Edit; changed current bytes, actual crop/photo drift or an unexpected audit reason roll back. Other cells, photos, stock, kit and visibility remain exact, including held rows, with exclusive photo consent and full raw/photo receipts. See [HISTORY.md](../HISTORY.md#restore-a-recorded-crop-on-the-current-photo-2026-10-27-e11-s08); broader recovery and story counts remain unchanged.

Deletion-restoration evidence: `test_accessory_undo_delete.py`, `test_accessory_undo_delete_api.py`, `test_accessory_undo_delete_pg.py`, `test_activity_accessory_add_undo_ui.py` cover ordinary-id reproduction, hidden namespace changes, empty current stock, additive/zero consent, exact actual INSERT, rollback, replay and literal historical review.

Insertion-removal evidence: `decklab/lib/inventory/accessory_undo_remove.py`, `test_accessory_undo_insert.py`, `test_accessory_undo_insert_api.py`, `test_accessory_undo_insert_pg.py`, `test_activity_accessory_remove_undo_ui.py` cover complete kit certainty, current/actual absence, audited reasons, empty stock, kit races and source-only UI recovery.

Deliberate boundaries: a complete source or inverse above 50 audited rows, unknown/changed source facts, ambiguous physical stock, invalid historical printings, noncanonical token sorting or an unprovable ordinary inverse refuse without a partial write. E8-S22 explicitly keeps locations outside Undo: location-only writes use the existing reviewed filing workflow, do not block an earlier row inverse, and no historical location is guessed. Current locations survive proven same-key/unique replacement recovery. Accessory photo bytes/hashes were never audited, so no historical-photo restoration is claimed; current-photo crop recovery requires its separate byte/version acknowledgement. Mixed deck/product kit sources use Deck History-to-draft and explicit product review. No current writer creates a wishlist bulk/name-rename source. Private visibility/ownership, live activation and retention/export scope stay as documented; no automatic retry or already-done claim is added.

Deleted-token review (2026-10-28): Activity now offers a distinct read-only eligibility check for one latest standalone own-space token DELETE. Exact historical facts, original identity/position, whole-list/key audit fences, current layout and complete packing must pass; ambiguous shared faces, duplicate printing identities, later changes or matching packed references refuse. Nothing is restored and no inverse is constructed. See [HISTORY.md](../HISTORY.md#review-one-deleted-token-card-record-2026-10-28-e11-s08-slice).

Deleted-token restoration (2026-10-29): that review is now the preview of `token_add`, which restores the row as a new one. Save needs `confirm_owned: true` after a checkbox stating the whole physical count; the review runs again inside the write transaction and its receipt (source and latest audit row ids, facts, token list sha, stock, layout, packing, both revisions) must match. Ordinary Add saves the row without an id, so the database assigns a fresh one, and before commit the same transaction proves one own-space INSERT with a new id (never the deleted or a survivor's) and the reviewed facts, survivors' ids, facts and positions unchanged, the same packing with the new card unheld and no other space changed, or rolls back. The deleted id is never reused and earlier packing is never reconnected; one audited change set. See [HISTORY.md](../HISTORY.md#restore-a-deleted-token-card-as-a-new-row-2026-10-29-e11-s08-slice).

Evidence: `inventory/undo_token_delete.py` (review, `apply`, `confirm`, `confirm_in_transaction`), the `undo.py` and `pg.py` hooks, `api/activity_undo.py` (`_token_added`) and `web/activity-undo.js`; `test_inventory_undo_token_restore.py` (a database-like fake apply runs the same proof, and `PgInventory.apply`'s own hook is checked with no database), `test_inventory_undo_token_delete.py`, `test_activity_undo_token_delete_api.py`, `test_activity_undo_token_add_ui.py` and `test_token_delete_reader.py`, plus `test_inventory_undo_token_restore_pg.py` (guarded disposable PostgreSQL: a real restore, a tampered proof's rollback and a claiming packed line; skipped without a disposable database). Actual PostgreSQL qualification, browser and device runs remain unrun.

Deleted-token batches (2026-10-29): a change of 2-50 own-space token-card DELETEs and nothing else is `token_batch_add`, restored the same way as one row: one preview listing every historical row and the whole physical count, one whole-count confirmation, the whole review run again inside the write, and before commit a proof (`undo_token_batch.confirm`, through the same `PgInventory.apply` hook) that exactly N own-space INSERTs were made with fresh ids carrying the reviewed facts, survivors and packing unchanged, or every INSERT rolls back. All or nothing: more than 50 rows, or any row that can't be restored (unverified printing or pairing, unreadable audit record, two rows that may be one card, a survivor that may be the same card, a packed line that could claim it, card data that can't check it), refuses the whole change, naming how many and why in fixed words; a change with any hidden or other row is missing, an admin included. See [HISTORY.md](../HISTORY.md#restore-deleted-token-cards-together-2026-10-29-e11-s08-slice).

Evidence: `inventory/undo_token_batch.py`, `api/activity_undo.py` (`_token_batch_project`, `_token_batch_added`), `web/activity-undo.js`; `test_inventory_undo_token_batch.py`, `test_activity_undo_token_batch_api.py`, `test_activity_undo_token_batch_ui.py` and `test_inventory_undo_token_batch_pg.py` (guarded disposable PostgreSQL, skipped without one).

The token allocator-move and coupled order/queue slices above supersede this former next-slice pointer. Final source scope and qualification are recorded with the 2026-11-11 completion below.

**E11-S09** · Claude Code · must · L · built

As Claude Code, the command-line operator, I want every write command to preview, guard against concurrent edits, save one change set and return a meaningful exit code, so that I can carry out Matt's requests without clobbering User1's edits or leaving half-done changes.

- Given an order, product, watchlist, `collection merge`, `collection add-precon`, token or `deck push` write, when I pass `--dry-run`, then nothing is saved and I see what would change (for order and product writes, the decks whose tables would change); `receive` previews unless given `--apply`.
- Given a deck, token or accessory write, when the `--expect` revision or sha is stale, then nothing is written and I'm told to read it again.
- Given a write that takes `-m`, when it is blank or a removal has no `--reason`, then it is refused; `receive` and `deck tables --apply` record a default message naming what they changed.
- Given an order or receipt saved but its deck tables not refreshed, when it ends, then the exit code is 3 and stderr says why; an unreachable database exits 2.

Evidence:
- `decklab/db/inv_orders.py`: register, FOLLOW_UP_FAILED
- `decklab/db/inv_tokens.py`: _write; `decklab/db/inv_accessories.py`: expected; `decklab/db/inv_decks.py`: expected, _push
- `decklab/db/inv_receive.py`: run
- `decklab/db/conn.py`: change (blank message refused); `decklab/db/__main__.py`: main

**E11-S10** · Claude Code · should · M · built

As Claude Code, the command-line operator, I want any write that leaves other decks' owned-vs-needed tables stale to name those decks and the follow-up command, or to refresh them in the same change, so that the tables never drift out of date because a follow-up step was forgotten.

- Given `collection merge` or `collection add-precon` succeeds, when other decks' tables are now stale, then it prints them and `python -m decklab.db deck tables --apply -m "..."`, or, when that would refuse, every problem in its way.
- Given `deck push` or `deck new` of a built deck changed what is in use, when other decks of its space are affected, then it names them too, not only its own deck.
- Given order, product and receive writes, when they save, then they refresh the tables in the same change.
- Given a token card is added, edited or removed, then no table changes, so the token commands say nothing about tables.

Now: built 2026-10-13. Left open (low): "now out of date" also lists decks that were already out of date before the write.

Evidence:
- `decklab/db/inv_decks.py`: stale_notes; `decklab/db/inv_collection.py`: _merge
- `decklab/lib/pool.py`: table_blockers
- `decklab/tests/test_collection_ops.py`: test_merge_names_the_space_s_decks_whose_tables_are_now_out_of_date
- `decklab/tests/test_inv_decks.py`: test_push_names_the_other_decks_whose_tables_are_out_of_date, test_push_names_what_would_stop_deck_tables

**E11-S12** · Claude Code · could · S · built

As Claude Code, the command-line operator, I want refusals and errors in plain words that describe the database world and say what to do next, so that I don't send Matt after files that no longer exist.

- Given a refusal or warning from a database-backed command or page, when it is shown, then it names the database record (a token row by its number in `tokens list`, a product by its name), never an old file such as `magic/tokens.csv line N` or `products/status.csv`. Names of scratch files the user handed in are kept.
- Given a stale `--expect` on a token, accessory or deck write, when it is refused, then it says what changed and which listing or pull to run again.
- Given the database is down, when any inventory command runs, then it exits 2 with one line saying so.

Now (2026-10-29): every inventory source is named in the database's words ("Row 2 of the home collection", "Product x's status", "Order x's cards", a split or merged payload by the order and component holding it, "order x's additions"), order and product refusals name the product or order rather than its file, a token row the read leaves out by the listed row before it, and a database-down command exits 2 with one line. See [HISTORY.md](../HISTORY.md#database-words-in-row-problems-and-product-and-order-messages-2026-10-29-e11-s12).

Evidence:
- `decklab/lib/inventory/paths.py`: describe, row_of, place, title, payload_owners, component_words; `decklab/lib/inventory/model.py`: Inventory.describe; `decklab/lib/inventory/files.py`: build, _card_problems, _token_read, _left_out, status_owner, _status_problems; `decklab/lib/inventory/rules.py`: parse_cards (numbered)
- `decklab/lib/accessories.py`: parse; `decklab/lib/pool.py`: read_card_csv, read_status, _load_pool; `decklab/lib/purchases.py`: _csv, _read_records, _coverage; `decklab/lib/inventory/orders.py`, `receive.py`, `product_ops.py`, `order_lifecycle.py`, `order_records.py`; `decklab/lib/api/library.py`: place_words
- `decklab/db/inv_tokens.py`: _write; `decklab/db/inv_accessories.py`: expected; `decklab/db/inv_decks.py`: expected; `decklab/db/__main__.py`: main (exit 2)
- `decklab/tests/test_database_words.py`; `decklab/tests/golden_p4.py`: phase5_wording

**E11-S13** · Matt · must · M · built

As Matt, the household admin, I want the card data (names, printings, oracle tags, Game Changers) kept fresh without me remembering to update it, so that name checks, stats and bracket checks use current Scryfall data.

- Given the server is running, when a day passes, then it checks the card data and downloads any bulk file over a week old.
- Given Scryfall can't be reached, when an update fails, then the local copy is kept and it retries in 10 minutes.
- Given I open Settings, About Deck Lab, when the page loads, then it shows the card data's state.
- Given a fresh clone, when I run `python -m decklab.lib.cards update`, then the index is built.

Evidence:
- `decklab/lib/cards.py`: update, MAX_BULK_AGE
- `decklab/lib/server_run.py`: _update_loop, UPDATE_EVERY, RETRY_AFTER
- `decklab/lib/api/carddata.py`: update_cards, status
- `decklab/web/settings.js`: showSettings (`#settings-cards`)
- `decklab/tests/test_cards.py`

**E11-S15** · Matt · should · L · built

As Matt, the household admin, I want a guided way to move Deck Lab's Forge onto a new release and check it, so that an upgrade like 2.0.16 doesn't silently break the card log, the overrides or the comparability of results.

- Given a new build is installed, when I run the post-build check, then cardlog-check, serve-check and the overrides' upstream check all run, with one summary.
- Given the engine changed, when the check ends, then it prints `replay --dry-run`'s games and rough time.
- Given the card log fails its check, when runs start, then they play plain Forge and the page says per-card stats are off.

Now: built 2026-10-21 ([HISTORY.md, A Forge upgrade check in one command](../HISTORY.md#a-forge-upgrade-check-in-one-command-2026-10-21-e11-s15)). `python -m decklab.lib.forge upgrade-check` runs cardlog-check, serve-check and `overrides check` in order, going on past a failure, with one summary (passed, failed and why, or skipped and why), then `replay --dry-run`'s matchups, games and rough time when saved results were played with another engine; it exits 0 only when all three passed. `--plan TAG` prints the rebase, build and install steps and runs nothing. The third criterion already held: a failed cardlog-check is noted (`simjar.record_failed`), runs then get no card log and play plain Forge, and the page's status note says "Per-card stats are off" with the reason. Not yet run on a real release: its first real use is the 2.0.16 upgrade (TODO.md, FG#2); the rebase and build stay manual.

Evidence:
- `decklab/lib/forge/cli_upgrade.py`: upgrade_check, _run_step, _print_replay, _plan, _cmd_upgrade_check
- `decklab/lib/forge/cli_results.py`: _print_replay_plan (replay --dry-run's lines, shared)
- `decklab/lib/forge/cli_checks.py`: _cardlog_check (record_failed on a failed check)
- `decklab/lib/forge/simjar.py`: record_failed, _checked_problem, card_log (not ready after a failed check)
- `decklab/lib/forge/runner.py`: the run's setup["card_log"] (plain Forge when it isn't ready)
- `decklab/web/matchups-overview.js`: forgeBox ("Per-card stats are off" and why)
- `decklab/tests/test_forge_upgrade_check.py`; `decklab/tests/test_forge_cardlog_check.py`: test_cardlog_check_notes_when_the_engine_plays_other_games_than_plain_forge; `decklab/tests/test_forge_simjar.py`: test_a_failed_check_turns_a_checked_version_off; `decklab/tests/test_web_matchup_files.py`: test_card_log_on_or_off_is_said
- `decklab/README.md`, "Deck Lab's own Forge" (Moving to a new Forge release)

**E11-S16** · Matt · could · L · built

As Matt, the household admin, I want to adopt AI fixes (card-script overrides, pilots) and run experiments with clear checks, so that Forge's verdicts get more trustworthy over time without breaking results.

- Given an experiment spec, when I run `forge experiment spec.json --dry-run`, then I see the games and time it would take.
- Given an experiment finished, when I read its report, then each arm says adopt, don't adopt or more games.
- Given I adopt an override set, when its matchups are re-keyed, then `replay --dry-run` lists what needs replaying.

Evidence:
- `decklab/lib/forge/cli_evaluate.py`: _cmd_experiment, _print_experiment_plan
- `decklab/lib/forge/experiment_analysis.py`: recommend
- `decklab/lib/forge/cli_commands.py`: _cmd_overrides; `decklab/lib/forge/cli_results.py`: _cmd_replay

Now: remaining-work time estimates built 2026-10-28 ([HISTORY.md](../HISTORY.md#remaining-experiment-game-time-estimates-2026-10-28-e11-s16-slice)). Text and additive JSON explain measured control, arm/control proxy, fallback or mixed timing, configured/assumed/unknown workers and heuristic exclusions. Exact already-loaded results supply rates; no extra saved-result scan occurs. Cached/skipped/extra-seed game counts stay unchanged, zero work reads no timing metadata, and optional failures leave the game plan usable. Positive sub-minute machine spans stay positive; text says under 1 minute. Arbitrary configuration arms keep the complete time unknown rather than presenting a partial sum. Root's protected 195-case integration passed without skips, including 54 new estimator/adapter/CLI fixtures; source checks and independent review pass.

Further evidence: pure `forge/experiment_estimate.py`, `experiment._plan_timing_metadata`/`_plan_estimate`, `cli_evaluate._print_experiment_estimate` and the three estimator/adapter/CLI test modules. Timing uses weighted aggregate v2 throughput without another worker division, rejects known worker mismatches, and requires 20 valid v1 observations. Arm timing remains a proxy because its key does not prove the current recipe. Queue/startup/deployment/shared-load costs and run readiness are not predicted.

Further slice (2026-10-28): explicit `--dry-run --local` intent reaches the estimator. Exact worker-only configuration arms with positive finite integer `forge_workers` requests use a labelled format fallback at that request, with per-arm `requested_workers` and `placement: local_assumed`. Text separates baseline workers from each matching arm's request. No saved throughput or control proxy is consulted for a configuration arm; requested capacity is an assumption before worker caps, chunks, contention and shared load. Unsupported or mixed configurations, invalid requests, unconfirmed formats and missing explicit local intent keep the complete total unavailable. Cached/skipped zero work and baseline estimates retain their existing behavior. No run path or setting changes.

Qualification: root's protected eight-module group passed 150 tests without skips, including 33 new pure/adapter/CLI cases. Existing read-only sentinels retain original result-read counts and reject runtime/write/child paths. Independent review, Ruff, source lengths and whitespace pass. Actual Forge and runtime acceptance remain unrun. See [HISTORY.md](../HISTORY.md#explicit-local-worker-experiment-estimates-2026-10-28-e11-s16-slice).

Closed (Matt, 2026-10-29): every criterion holds in the code (experiment `--dry-run` with games and time, each arm's adopt / don't adopt / more games, `replay --dry-run` after a re-key). Left out on closing: timing for other configuration combinations, an `overrides impact` preview and adoption without hand-editing `overrides/sets.json` or `simulation.json`; any of them comes back as a new story. Real experiment/Forge qualification stays separately gated. See [HISTORY.md](../HISTORY.md#experiment-checks-closed-2026-10-29-e11-s16).

Prerequisite built 2026-10-28 ([HISTORY.md](../HISTORY.md#read-only-experiment-planning-2026-10-28-e11-s16-prerequisite)): dry-run planning opts into explicit-kind read-only engine identity and layout. It preserves fork/control-key semantics without deployment, persistence or creating run folders, and refuses unconfirmed identity before cached-result reads. Normal run/measures defaults and the no-argument rankings reader remain unchanged. Root's protected 133-case integration passed without skips, including 19 new fixtures; source checks and independent review pass. Existing arm-folder/spec compatibility and real-run readiness remain separate. The estimate slice above uses this boundary.

Source feasibility note (2026-10-28): a `forge_workers=N` arm sets a per-ticket cap; server pool budgets, global slots, available chunks and concurrent pair jobs determine actual activity. Explicit local planning intent now permits a format fallback assuming requested local workers before caps/contention, with that limitation stated; it never proves effective capacity or rescales historical aggregate v2 throughput. Per-job estimates remain a serial budget; overlapping pair jobs can reduce elapsed time. See `experiment._play_knob_arm`/`_play_group`, `pool_service._service_job`, `pool_models.Ticket` and `slots._limited`. This source review performed no probes or games.

**E11-S17** · Matt · wont · M · not_wanted

As Matt, the household admin, I want simulation results protected like the rest of the data, so that a disk problem doesn't wipe weeks of Forge games.

- Given the nightly task runs, when it finishes, then the Forge results folder is copied somewhere off the PC, or status says plainly that it isn't covered.
- Given a restore, when I follow the runbook, then matchup results come back alongside the database.

Decided (Matt, 2026-10-13): Forge results don't need backing up; they can be regenerated.

**E11-S20** · Claude Code · could · S · built

As Claude Code, the command-line operator, I want a receive preview and its later `--apply` to be linked on the command line, so that a change made in between (a Tokens page save) can't slip into a receipt I previewed.

- Given I ran `receive --order ID`, when it prints a preview token, then `--apply --expect TOKEN` applies only if the inventory and the receipt's intent (order, selected components and rows, arrival date and supplied checks) match that preview.
- Given the inventory changed, when I apply with a stale token, then nothing is written and I'm told to preview again.
- Given no token, when I apply, then it re-checks its blockers at that moment.

Now: built 2026-10-18 ([HISTORY.md, Dated Stats disclosures and guarded CLI receipts](../HISTORY.md#dated-stats-disclosures-and-guarded-cli-receipts-2026-10-18)).

Evidence:
- `decklab/db/inv_receive.py`: register (`--expect TOKEN`), run, _preview_token
- `decklab/tests/test_receipt_cli_preview.py`: test_unchanged_preview_applies_once_and_refreshes_its_deck, test_any_inventory_change_refuses_before_receipt_audit_or_deck_changes, test_invalid_preview_has_no_token_and_legacy_apply_still_revalidates

**E11-S21** · Claude Code · could · S · built

As Claude Code, the command-line operator, I want command-line reads of private data outside the requester's own space or ownership to be labelled private, so that I don't repeat it to anyone outside that space, Matt included.

- Given I run `wishlist list user1`, when it prints, then a header says the list is private to its owner, and the wishlist commands' help says audit messages never quote wishlist notes.
- Given `accessories list` prints rows, when it prints, then each row not shared is marked private to its owner.
- Given `collection list --space user2`, `tokens list --space user2` or `deck list --space user2`, when it prints, then a header says the data is private to that space unless the owner made it public.

Now (2026-10-28): all five listed read commands emit advisory notices on stderr, preserving every stdout format, SHA and exit contract. Wishlists remain owner-private; token visibility follows collection, decks use their separate switch, and accessory rows distinguish individual/private owners and shared home kit. Public claims use a new command-local PgStore/private Breaker read once, never an older shared/cache fallback, with readiness/current-space checks and conservative fixed wording on failure. A Public deck switch does not publish inventory-derived status/errors or kit. No content/raw errors appear in notices, no access check was added, and actors remain attribution only. Wishlist help prohibits quoting notes in audit messages/removal reasons.

Evidence:
- `db/read_notices.py` and thin list hooks in `wishlist_cli.py`, `inv_collection.py`, `inv_tokens.py`, `inv_decks.py`, `inv_accessories.py`; original list AST bodies are unchanged after removing only notice imports/calls.
- `test_cli_read_notices.py`: 26 fake/disposable cases assert exact human/JSON/UTF-8 stdout and original hashes, stderr-only behavior even with absent/closed streams, fresh vs cached grants, private/Public/shared/unknown scopes and no unauthorized readers/writes.
- Root's protected combined notice/actor/merge/preview integration passed 56 tests without skips. An additional affected 68-case batch had two explicitly skipped real-database cases. Independent source/fixture review, root review, Ruff, diff and length checks pass.

Genuine PostgreSQL visibility-reader qualification remains unrun; no actual member/config/visibility data was inspected for this feature. See [HISTORY.md](../HISTORY.md#privacy-guidance-on-cli-reads-2026-10-28-e11-s21).

**E11-S23** · User5 · should · M · built

As a member who signs in through decklab.example.com (User2, User3, User4 or User5), I want Deck Lab to be running whenever I'd reasonably want it, not only when Matt has started it by hand, so that I can look at my decks without asking Matt to switch it on.

- Given Deck Lab's task is installed with start at logon, when the PC starts and Matt logs on, then Deck Lab and its tunnel start without anyone running a command.
- Given Matt wants it off, when he stops it, then it stays stopped until he starts it again or he next logs on.

Decided (Matt, 2026-10-13): Deck Lab starts at logon; starting before anyone logs on isn't wanted, since the PC stays logged on while it's on (E11-S24). Restarting after a crash is E11-S26.

Now: turned on 2026-10-13 with `homenet install --at-logon`.

Evidence:
- `decklab/lib/homenet/commands.py`: cmd_install (at_logon)
- `decklab/lib/homenet/task.py`: task_xml (LogonTrigger), parse_task_xml

**E11-S24** · Matt · wont · M · not_wanted

As the household admin, I want the nightly backup, export and check to run even on nights I'm not logged on to the PC, so that the data's safety net doesn't depend on my login.

- Given the PC is on and nobody is logged on, when the nightly time comes, then backup, prune, export and check run and are recorded in ops.backup_run.
- Given the NAS credentials, when the task runs without a logon, then it reaches the NAS without storing a password in the repo.

Decided (Matt, 2026-10-13): not wanted. The PC stays logged on while it's on; the nightly's catch-up run after the PC was off is in E11-S03, and the stale-backup warning in E11-S05.

**E11-S25** · Claude Code · could · M · built

As the command-line operator, I want `collection merge`, the `tokens add/edit/remove` commands, `deck push` and `receive` to offer the same preview and audit message as the order, product and watchlist writes, so that I can show Matt exactly what a change will do before writing, whichever command it is.

- Given `collection merge FILE --dry-run`, when it runs, then it prints the printings and quantities it would add, the basics it would skip and the raw import it would keep, and writes nothing.
- Given `tokens add`, `edit` or `remove` with `--dry-run`, when it runs, then it prints the row before and after and writes nothing.
- Given `deck push ID FILE --dry-run`, when it runs, then it prints the text diff against the current revision and its checks (table, names, tokens, sleeves and deck box) and writes nothing.
- Given `receive --apply`, when it saves, then it records a default message naming the order and the components received.
- Given any of these previews, when it runs, then it checks everything the real write checks (messages, reasons, `--expect`, kit rules).

Now: built 2026-10-18 ([HISTORY.md, Non-writing CLI merge, token and deck previews](../HISTORY.md#non-writing-cli-merge-token-and-deck-previews-2026-10-18)).

Evidence:
- `decklab/db/inv_collection.py`: register, _merge, _merge_preview
- `decklab/db/inv_tokens.py`: register, _write; `decklab/db/inv_decks.py`: register, _push
- `decklab/db/inv_receive.py`: run (default message)
- `decklab/tests/test_cli_write_previews.py`: test_merge_reports_deltas_skipped_basics_and_exact_raw_import_without_writing, test_token_previews_show_complete_before_and_after_rows, test_push_preview_shows_diff_and_checks_the_proposed_list, test_valid_and_refused_previews_leave_database_evidence_unchanged

**E11-S26** · User5 · could · S · built

As a member who signs in through decklab.example.com (User2, User3, User4 or User5), I want Deck Lab restarted if it stops unexpectedly, so that a crash doesn't leave it off until Matt notices.

- Given Deck Lab stopped unexpectedly (not by `homenet stop`), when the background task notices, then it restarts it within a few minutes.
- Given Matt stopped it on purpose, when the task checks, then it stays stopped.

Design (2026-10-20): a second task, "Deck Lab watchdog" (installed only with `install --at-logon`; plain `install` and `remove` delete it), runs `pythonw.exe -m decklab.lib.homenet ensure` every 5 minutes while Matt is logged on and starts the server through the "Deck Lab" task only when that task is there, enabled and starts at logon, nothing answers or holds the port, no live server is recorded, the logon and the last start that was asked for are both at least 2 minutes ago (so a check landing in the logon trigger's 30-second delay or in a start neither starts it early nor records a false restart), there's no stop marker (`decklab/data/stopped-<port>.json`, with the session's logon time: written by `homenet stop` and `server.py --stop` before they signal, by `install --at-logon --no-start` while Deck Lab is off, and by a server stopped on request (stop event, taskkill without /F, Ctrl+C, closing its console window); cleared by start, restart, install and by the server once it's listening, so the next logon also ends it, and ignored from an earlier logon) and it hasn't given up (3 restarts in a row that didn't stay up 10 minutes). A restart whose stop times out leaves a restart's marker instead, so the watchdog starts the server once it has stopped. A hung but live server isn't killed. A crash, a hard kill without a prior stop, or a shutdown counts as unexpected.

Now: built 2026-10-20 and turned on the same day: Matt ran `homenet install --at-logon --no-start` and `restart`, and `status` shows "OK Restart after a crash".

Evidence:
- `decklab/lib/homenet/watchdog.py`: decide (since, WATCHDOG_GRACE, a restart's marker), reset (asked_at), cmd_ensure, check_watchdog, status_lines
- `decklab/lib/homenet/task.py`: watchdog_xml, watchdog_arguments, parse_task_xml (repeats)
- `decklab/lib/homenet/commands.py`: cmd_install (_install_watchdog, _leave_off), cmd_stop, cmd_start, cmd_restart (a restart's marker), cmd_remove, main (ensure)
- `decklab/lib/control.py`: mark_stopped (restart), read_stopped, clear_stopped, logon_time; `decklab/lib/server_run.py` `_serve`, `ctrl_handler`/`_console_handler` (window closed); `decklab/server.py` `_stop`
- `decklab/tests/test_homenet_watchdog.py`, `test_control.py` (StopMarkerTests), `test_server_lifecycle.py` (CtrlCTests, MainTests)
- `decklab/README.md`, "Start it", "Stop, start and restart", "The log", "When a phone can't reach it"

**E11-S27** · User1 · wont · M · not_wanted

As a member away from home, I want my phone to show the last-seen state of a deck (its list and missing cards, labelled with when they were saved) while Deck Lab's PC is off, so that I can still check a deck.

- Given she visited a deck before, when the PC is off, then the phone shows the last-seen list and missing cards, labelled with when they were saved.
- Given the PC comes back, when she reloads, then the live page replaces the cached one.

Decided (Matt, 2026-10-13): when the PC is off, a friendly "Deck Lab is off" message is enough (E11-S02); cached last-seen deck lists are not wanted.

<a id="e11-s28"></a>

**E11-S28** · Matt · should · M · partial

Awaiting: member session

As Matt, I want to watch User2, an experienced Magic player using Deck Lab for the first time, do everyday jobs in it, so that I can find where a first-time user needs clearer navigation, wording or feedback.

- Given the session is being prepared, when the checklist is written, then it uses User2's usual device and browser (confirmed with him, not assumed), plain goal-based prompts without click-by-click instructions, and an observable success condition for each task; tasks may assume Magic fluency.
- Given the checklist is prepared, then it covers signing in at decklab.example.com and returning later; finding one of his decks; finding a card and reading its rules; explaining owned versus missing cards; making, saving and checking a small deck change; finding a card in his collection and updating its quantity; adding a card to his wishlist; and recording a game where his space supports it. Tasks follow what he wants to do and what exists on the day, using disposable data or changes he wants to keep, with cleanup agreed before any edits.
- Given card searching and filtering are tested, then a goal such as "Find creatures with vigilance" is included, combined with a colour or mana-value limit where supported; an unsupported filter is recorded as an unmet need.
- Given User2 attempts each task, when Matt observes, then he lets User2 try first, invites him to say what he expects, makes clear the software is being tested, and records unaided completion, completion with help or non-completion, with hesitations, wrong turns, unclear wording, errors and help kept apart from User2's comments.
- Given a task has been attempted, then the notes use a repeatable row: task and success condition; outcome; observed problem and where; help needed; User2's words or a labelled paraphrase; impact (blocks the task, needs help, or minor friction); follow-up; with date, device, browser and app version recorded once.
- Given the session ends, when feedback is collected, then it asks what was confusing, what felt easy, what is missing and whether he would use it without Matt there, keeping praise and unmet needs as well as failures, without treating one participant as representative.
- Given the notes are reviewed, then problems are ranked by impact, linked to existing or new stories, and actionable work is added to TODO.md; User2's private cards, decks, games and wishlist stay out of shared notes unless anonymised or he agrees.

Now: checklist prepared 2026-10-17 ([HISTORY.md, The "Deck Lab is off" Worker, and the user-testing checklist](../HISTORY.md#the-deck-lab-is-off-worker-and-the-user-testing-checklist-2026-10-17)); recheck its "where it is" notes on the day.

Evidence:
- `decklab/design/user-testing-user2.md` (tasks T1-T11 with success conditions, T9 the vigilance goal, section 5's per-task notes block)

Gap: criteria 2, 3 and 5 are met by the checklist. Still to do: confirm his device and browser with him, run the session, collect feedback and do the follow-up review (criteria 1, 4, 6, 7).

<a id="e11-s29"></a>

**E11-S29** · Matt · should · L · built

As Matt, I want repeatable automated Safari tests across simulated iPhones and iPads on my Mac, so that checking mobile changes is faster and more reliable than repeating the same tasks by hand on every device.

- Given a fresh clone on a supported Mac, when the documented setup is followed, then it installs pinned test dependencies and identifies the required Xcode, runtimes and simulator models; a missing prerequisite gives an actionable error.
- Given setup is complete, when one documented command runs, then it starts an isolated Deck Lab test instance with disposable fixture data and runs Safari tests for iPhone 15 Pro, iPhone 17 Pro and an 11-inch iPad in portrait and landscape, recording the exact model, runtime and source revision; an unavailable configuration is reported, never counted as a pass.
- Given receipt inspection opens, then the navigation controls and swipe hint are visible without scrolling, the image has its intended size and nothing overflows sideways; a native gesture on the image or its margin advances exactly one card, and vertical scrolling neither advances cards nor navigates back.
- Given Quick edit is used with the software keyboard showing, then Save is reachable, the edit persists and History attributes it correctly; card-viewer swipes, Share and Add to Home Screen, standalone safe areas and stale-page reload are covered too, using native UI rather than direct JavaScript calls.
- Given a run completes or fails, then it returns a useful exit code and a per-device, per-orientation report with assertions, failure screenshots and logs; layout checks measure visible bounds.
- Given tests save decks or receive deliveries, then they touch only disposable test data, never the household server, the production database or private household data, and fixture setup and cleanup are repeatable.
- Given the suite passes, then its evidence is recorded as Simulator coverage linked to E2-S22, separately from physical-device acceptance.

Now: built 2026-10-15; run `20261015T051426Z-59b4e5` passed all 60 checks on clean source ([HISTORY.md, Safari Simulator regressions validated](../HISTORY.md#safari-simulator-regressions-validated-2026-10-15)).

Evidence:
- `decklab/safari/README.md`, `decklab/safari/EVIDENCE.md`
- `decklab/safari/runner.py`: run_configuration, write_reports, Recorder
- `decklab/safari/fixture.py`: FixtureServer; `decklab/safari/flows.py`: receipt_layout, receipt_swipe
- `decklab/tests/test_safari_runner.py`, `test_safari_fixture.py`

<a id="e11-s30"></a>

**E11-S30** · Matt · should · L · partial

Awaiting: phone, ipad, screen reader

2026-11-07: the [visual-polish implementation and Chromium review](visual-polish-completion-2026-11-07.md) are complete, including remaining page/state families, receipt pointer/footer recovery, local reload persistence and actual 200% page zoom. This supersedes older component styling, not household acceptance: Safari/touch, software keyboards, screen readers, varied real art and production durability remain. The story stays partial.

The November 30 walkthrough covers the revised Deck Cards, Shopping, packing, real play and simulation screens at phone widths. Household Safari and VoiceOver acceptance is still open. [Implemented screens and fixture measurements](phone-visual-review-2026-11-30.md#implementation-and-fixture-results)

Popular decks now separates the average, its range and the coverage behind it. Shopping distinguishes incoming copies from queued purchases. The editor, delivery and Commander checks put blockers first. The review tracks the related changes in Collection, the library, rankings, pods, kit and maintenance. Household iPhone and VoiceOver acceptance remains open. [Information hierarchy and acceptance](information-hierarchy-2026-11-30.md#implementation-and-verification)

As Matt, I want Deck Lab to look like one app with two densities, casual on the phone and a "lab" on the desktop, so that User1 and the members find it friendly on their phones while I get a dense tool for building, buying and testing decks, and the Forge results that set it apart from collection apps are visible where we already look.

- Given the phone or the iPad in portrait, when any page opens, then it uses the casual density of [visual-design.md](visual-design.md): mana-tinted deck tiles, words for counts and 44 px targets.
- Given a window 1000 px or wider (the desktop or the iPad in landscape), when the library, a deck page, Matchups, Collection or Shopping opens, then it uses the lab density: a list beside the selected item's detail, mono numerals, and keyboard hints only with a fine pointer; on a touch screen every target stays 44 px.
- Given either density, then shared accent tokens define action and selection emphasis, deck identity colours remain distinct from actions, and both themes (light and dark) pass 4.5:1 text contrast.
- Given a tested casual deck, when the library or its Overview shows, then its field win rate and how long ago it was tested show without opening Matchups (E1-S12 separately retains the poor-AI caveat).
- Given the fonts, then Figtree and JetBrains Mono are self-hosted; the page still loads nothing from the internet.
- Given each rollout slice in visual-design.md section 7, when it ships, then it ships alone on the existing UI kit with its tests, a device check in both themes and UI-KIT.md updated in the same commit.

Decided (Matt, 2026-10-24): "P1, split lab + mana decks", chosen from three rounds of concepts and checked on the hard screens, dark mode and the iPad; light and dark stay a user setting. Also: the same chrome on every page (the editor keeps the tab bar); a running job shows only as an animated activity icon whose details (progress, Stop) open on a tap; portrait (under 1000 px, the iPad included) uses the phone's chrome and landscape the full top bar.

Now: slice 1, the self-hosted fonts, built 2026-10-24 ([HISTORY.md, Self-hosted typefaces](../HISTORY.md#self-hosted-typefaces-2026-10-24-e11-s30-slice-1)); criterion 5 is met. Slice 2, P1's colours in both themes, built 2026-10-24 ([HISTORY.md, P1 colour tokens](../HISTORY.md#p1-colour-tokens-2026-10-24-e11-s30-slice-2)). Slice 3, the density tokens, built 2026-10-24 ([HISTORY.md, P1 density tokens](../HISTORY.md#p1-density-tokens-2026-10-24-e11-s30-slice-3)). Slice 4, the shared components restyled (buttons, segmented, toggle chips, stepper, fields, menus, notices, sheets, the action bar, `table.data`), built 2026-10-24 ([HISTORY.md, P1 components](../HISTORY.md#p1-components-2026-10-24-e11-s30-slice-4)), with section 6 question 2 decided by Matt (changed lines teal, "Part received" a neutral outline, avatars per person). Slice 5, a deck's colour pieces (pips, stripe, tint, swatch) from its colour identity in one helper, used by the library and the deck page's head, built 2026-10-25 ([HISTORY.md, P1 deck colours](../HISTORY.md#p1-deck-colours-2026-10-25-e11-s30-slice-5)). Slice 6, Forge's result pieces (win-rate figure, range bar on 20–80%, freshness badge, flags, swap-test result) used on Matchups and the deck page's Forge parts, and the run activity icon with its details in place of the floating pill (Matt's section 6 decision 3), built 2026-10-25 ([HISTORY.md, P1 simulation components](../HISTORY.md#p1-simulation-components-2026-10-25-e11-s30-slice-6)). Slice 7, the shell, built 2026-10-25 ([HISTORY.md, P1 shell](../HISTORY.md#p1-shell-2026-10-25-e11-s30-slice-7)): the phone's header and tab bar under 1000 px (the iPad in portrait included), the lab's round nav pills, and the tab bar under every page's bar; without search (E11-S31). Slice 8, the library, built 2026-10-25 ([HISTORY.md, P1 library](../HISTORY.md#p1-library-2026-10-25-e11-s30-slice-8)): casual tiles with the owned bar, the lab's rows beside the selected deck's detail pane (J/K, Enter), and each tested casual deck's field win rate and freshness from a cached field average (Matt's choice), which meets criterion 4's library half.

Evidence:
- `decklab/design/visual-design.md` (the spec, the open questions and the rollout slices)
- `decklab/web/fonts/` and `decklab/fonts-licences/` (the woff2 files, their licences and the subset command); `decklab/web/base.css` (@font-face), `decklab/web/tokens.css` (--font, --font-mono), `decklab/web/index.html` (the preload); `decklab/lib/server_http.py`: STATIC_TYPES, STATIC_FOLDERS
- `decklab/tests/test_web.py`: test_the_typefaces_are_self_hosted_and_preloaded; `decklab/tests/test_server.py`: test_the_page_files_with_their_types, test_static_files_list
- `decklab/web/tokens.css` (P1's colours and shadows, light and dark); `decklab/tests/test_web.py`: test_themes
- `decklab/web/tokens.css` (the density tokens' three levels); `decklab/tests/test_device_layout_ui.py`: DensityTokenTests
- `decklab/web/components.css`, `decklab/web/cards-ui.css`, `decklab/web/base.css` (the P1 components); `decklab/tests/test_device_layout_ui.py`: ComponentTests
- `decklab/web/ui.js`: deckColourPieces; `decklab/web/library.js`: libColours, deckCover, deckCard; `decklab/web/deck.js`: deckHeader, deckPageColours; `decklab/lib/api/library.py`: deck_colors; `decklab/tests/test_device_layout_ui.py`: DeckColourTests, DeckColourUiTests; `decklab/tests/test_cover.py`: test_the_colours_of_a_list
- `decklab/web/shell.css` (the casual header and tab bar under 1000 px, the lab's nav pills, the iPad's 640 px tabs, the Matchups tab's dot), `decklab/web/shell.js`: TAB_COUNT, drawShell; `decklab/web/runs-pill.js`: drawRunsPill; `decklab/web/tokens.css`: --bar-h; `decklab/tests/test_device_layout_ui.py`: ShellTests; `decklab/tests/test_shell_ui.py`: test_the_nav_and_tab_bar_follow_who_is_looking, test_the_matchups_tab_has_a_dot_while_forge_plays
- `decklab/web/library.js`: deckCard, deckRow, libDetail, statusRows, libKeys, deckOwned, deckForgeLine, deckRowForge, libDetailForge; `decklab/web/ui.js`: ownedBar; `decklab/lib/api/library_forge.py`: library_forge_view; `decklab/lib/forge/field.py`: averages; `decklab/tests/test_library_ui.py`: test_the_lab_has_rows_beside_the_selected_decks_detail, test_tested_decks_have_a_forge_line_tiles_rows_and_detail; `decklab/tests/test_library_forge.py`
- `decklab/web/sim-ui.js`: winRateFigure, rangeBar, freshnessBadge, forgeFlag, swapResult; `decklab/web/runs-pill.js`: drawRunsPill, openRunDetails, runDetailsParts; `decklab/web/matchups-overview.js`: resultRow; `decklab/web/matchups-results.js`: resultPart; `decklab/web/field.js`: fvHeadline, fvChips, fvRows; `decklab/web/variant.js`: vtTestItem; `decklab/tests/test_device_layout_ui.py`: SimComponentTests, SimComponentUiTests; `decklab/tests/test_forge_stop_ui.py`; `decklab/tests/test_web_matchups.py`: RunsPillTests

Slice 9's first part built 2026-10-25: the lab hero, stripe and tint metadata, narrow folded actions, Overview's saved Forge field summary and newest swap test, and the identity-coloured mana curve (`deck-overview.js`, `deck-overview.css`, `test_deck_overview_ui.py`). The saved field summary meets criterion 4's Overview half. Five existing tabs are retained; run controls remain in Field view. Chromium fixture checks cover both themes at the nine documented viewport sizes with mouse input, not touch or Safari.

Slice 9's navigation and Last changed metadata built 2026-10-25: fresh server-visible previous/next links, filters and tab/list selection preserved, disabled ends, and actual recorded edit dates in the tint band. The narrow hero reserves navigation space for maximum-length titles. `test_deck_header_ui.py` and `test_deck_changed.py` cover the UI lifecycle, races, dates and server privacy.

Slice 10's first part built 2026-10-25: one selected deck's opponents as a mouse lab table, casual cards and coarse-input lab links, the simulations-mode chip, and shared Rankings figures. The shared entry model preserves pair choice, perspective, saved links and exception/permission handling. No field summary or residual is inferred from pair data.

Slice 10's selected-list summary built 2026-10-25: exact Planned or built Play-now context, the server's field rating/flags/first-player edge and newest recorded swap. Bounded cached reads follow the selection and reject stale answers; historical tests retain their tested cards. All tests focuses its existing destination and late content keeps it visible until manual scrolling. `test_matchup_selected_summary_ui.py` covers lifecycle, failures and independent refresh; `test_deck_overview_ui.py` covers the incoming link and scroll-anchor behavior.

Slice 11's Collection metadata built 2026-10-25: explicit unknowns and density-aware details, neutral special-finish pills, missing-details notice/storage filter, visibly named all-filtered-row bulk scope, and dated per-copy estimates. `collection-rows.js` extracts presentation from the existing editing/guard flows; supported language choices match the backend. `test_collection_metadata_ui.py` covers accessibility, filters, bulk scope and dates.

Slice 11's lab table columns built 2026-10-25: card identity/type and separate finish/usage metadata, honest unknowns, container-based hiding, 36px mouse rows and a named keyboard scroll region with local sticky header. Wide table widths fit their panes; the narrow 1000px edge retains local horizontal scrolling. `test_collection_columns_ui.py` checks metadata semantics, unchanged canonical data, hiding order and density floors.

Slice 11's Collection keys built 2026-10-25: filtered J/K selection across pages, Enter into the current card's viewer with fresh visible focus return, and guarded unknown-card edit/read-only fallbacks. The hint is fine-pointer/hover lab only. `test_collection_keys_ui.py` covers page boundaries, off-page Enter, captions, stale contexts and permissions.

Slice 11's Find cards presentation built 2026-10-25: casual name-level rows, identity markers, separate viewer groups and responsive search/filters, preserving the API's existing counts, card-colour matching, query/paging/space and edit guards. The card-colour default was kept only until question 6 was decided (2026-10-31: colour identity, built that day). `test_collection_find_layout_ui.py` covers counts/unknowns, identity versus colour, viewer groups, async guards and responsive source rules.

Slice 11's saved packing-list hint source built 2026-10-25: optional visible, uncontested printing hints, source list kind and an anonymous remainder beside unchanged held/guess counts. The existing pool read supplies the metadata; stand-ins, overcommit, guessed remainders and failed visibility reads never gain names. Product/home privacy and no-admin-override rules remain. Hints are not physical assignments or a current/historical list guarantee. `test_collection_sources.py` covers the evidence boundaries, privacy/failure cases, source kind, unchanged canonical data/hash and rows/save/conflict consistency. UI consumption and canonical swatches remain next.

Slice 11's saved-hint presentation built 2026-10-25: a static lab marker, full validated preview/casual/lab-viewer hints and source-kind links, with saved-list limits stated plainly. Malformed/older metadata stays anonymous; retained links recheck their current context before and after viewer close, and older save/conflict answers remove names without changing legacy counts. `test_collection_hints_ui.py` covers the boundaries and exact routes. A shared viewer-link contrast failure found in browser QA is fixed and guarded by `test_viewer_contrast.py`. Canonical Planned/library swatches remain next.

Slice 12's Shopping frame built 2026-10-25: 560px list pane, stacked through 1280px; retained delivery/follow-up Undo/history nodes, honest empty and last-row transitions, and focused jump destinations. Queue identity, write permissions, shortfall semantics and receipt contracts are retained. `test_shopping_layout_ui.py` covers these lifecycle and layout boundaries. Compact delivery expanders built 2026-10-25: native 54px-minimum rows, full metadata, 44px strips and unchanged checks/actions/full contents, with retained nodes/open state and focused keyboard activation. `test_shopping_delivery_layout_ui.py` covers counts, permissions, native structure, safe text and redraw/viewer retention. Queue grouping/radio matching built 2026-10-25: Ready/Waiting/Deferred and waiting reasons, unchanged Long-term deck groups, counts and marking on canonical rows, no duplicate research viewers/controls, append-only matching reveal and clearing focus. Canonical rows retain unknown/zero/date/stock/reprint facts. `test_shopping_buying_ui.py` and `test_shopping_queue_ui.py` cover state/identity/permission/revision/lifecycle boundaries. Focused Receive shortcut built 2026-10-25: R from the actual focused summary opens its current pending receipt after context/permission checks, with an accessible description and unchanged native expansion; `test_shopping_receive_keys_ui.py` covers these guards. Receive header/guidance frame built 2026-10-25: order/date, explicit copy progress, separate whole products and a 452px lab aside from selected/ticked loaded data, with unknown/basic destinations preserved. Actual Record-bar measurement and focus margins keep the scrollable pane clear; stale observers disconnect. `test_receipt_layout_ui.py` covers units/uncertainty/lifecycle and unchanged preview/apply. Dense lab queue built 2026-10-25: one attached real-table/card projection with moved original controls/viewer triggers, full saved facts, research disclosure and matching, local scrolling/sticky headers and fixed menus. Browser-found grid/padding/target sizing issues are fixed; `test_shopping_queue_table_ui.py` covers identity, focus and current revision lifecycle. Receive row-count labels built 2026-10-25: fill/Attention state explicitly counts rows while header/bar progress counts copies; the unequal-quantity regression in `test_receipts_ui.py` preserves hidden-row bulk and exact request scope. Compact Receive List built 2026-10-25: opt-in shared rows, sibling native checkboxes, 44px ordinary lab floor/divider with no grid gap, wrapping attention and pending split cues, exact descriptions, refused-change rollback and fresh sheet/filtered focus. `test_receipt_compact_ui.py` covers scope, metadata, input and focus guards; Pictures/read-only/products/layout preference stay unchanged. Ticked filter built 2026-10-25: view-only visibility, explicit empty recovery, compatible optional v1 draft preference and active/done guards, without preview invalidation or hidden-row bulk/request changes. `test_receipt_ticked_ui.py` covers these boundaries and both layouts' focus. Native Receive Pictures built 2026-10-25: whole-tile native labels and separate Inspect, with unique descriptions, current-state rollback, split/focus and guarded default/shared behavior. Casual .42/40px done cues and 28/52px check targets, lab 18/44px targets and 44px Inspect fit. `test_receipt_pictures_ui.py` covers these boundaries; receipt-tiles.js and registries keep rendering scoped. Component checks remain separate until row association is authoritative. Receive Record bar built 2026-10-25: one focusable Record arrival primary, described blockers and first-actionable focus; ready retains exact server review/confirmation/apply. Partial remainder/blank details stay non-blocking; native dates have real-day/type guards and the measured bar keeps guidance clear. `test_receipt_bar_ui.py` covers these boundaries and product/token/stale/recovery scope. Receive Planned destination swatches built 2026-10-25: existing permitted target sections supply optional canonical identity, with strict viewer/home/kind boundaries, cloned arrays and typed/local-index fallback preserving names/counts/canonical rows/fingerprint/read counts. Guidance, frozen success, inspection and plain chips retain routes/phrasing and the existing compact hiding; receipt colour tests cover these invariants. Receive selected-row context built 2026-10-25: retained loaded facts and one existing-inspector action resolve component/runtime row keys, with initial uncertainty, current edit/split/merge/draft facts, explicit hidden-part recovery and fresh close focus. No new API reads/forms/viewer groups/checks/canonical fields/draft or preview changes; selected-row tests cover these boundaries. Dense Shopping finish presentation built 2026-10-25: shared neutral 16px pills, full spoken/title requested facts and held collector numbers preserve waiting reasons and 36px rows. The preferred column is 156px with bounded scrolling; metadata/table tests guard intent and retained controls. Shopping saved metadata presentation built 2026-10-25: valid saved-day freshness, exact lab dates, factual unknown/zero values, casual printing/neutral finish pills and concise viewer names with full saved evidence captions. `test_shopping_metadata_ui.py` covers age boundaries, printing, captions and retained controls. Shopping Planned swatches built 2026-10-25: validated optional current-answer identity appears on linked queue rows/Long-term headings. Visibility precedes request-local target reads; unknown/colourless, source/revision invariants and narrow malformed-index fallback preserve physical counts and named holder hints. `test_shopping_colors.py`, `test_pool_optional_identity.py` and `test_shopping_colors_ui.py` cover backend/privacy/provenance and retained controls. Casual Shopping controls built 2026-10-25: By state/By shop reuses original immediate records and preserves saved categories, matching and Long-term reveal. Lab state groups restore the casual choice. One original Add node moves between header/round casual band with lifecycle and focus retained; `test_shopping_casual_controls_ui.py` covers writes, conflicts, permissions, delayed research and redraws. Post-record destination confidence corrected 2026-10-25: shared pre/post classification preserves unknown/basic destinations separately from storage and uses only frozen recorded copies. `test_receipt_destinations_ui.py` covers unavailable/known-empty/basic/split and partial-success scope without changing payloads or reads. The API also preserves per-row unknown logical names separately from known-empty deck needs; `test_receipts_api.py` checks alignment, picture independence, canonical fields, fingerprints and read/privacy boundaries.

Slice 11's Collection layout built 2026-10-25: the exact printing/finish preview beside the lab table, casual rows with 24-row Show more and focus progression, sticky search/filter sheet, recorded notes and alternate-printing warnings. Shared canonical rows and filters keep editing guards and bulk scope; storage wording retains guesses and untracked basic lands. `test_collection_layout_ui.py` covers lifecycle, permissions, selection, filters and increment behavior.

Question 6 decided and built 2026-10-31 ([HISTORY.md](../HISTORY.md#find-cards-filters-by-colour-identity-2026-10-31-e11-s30-question-6)): Find cards' colour filter, now labelled **Colour identity**, matches the identity the pips show. Choices are Any, Within each of the 31 colour sets (identity a subset, colourless cards fitting every choice) and Colourless only; older single-letter addresses still load. Evidence: `decklab/lib/api/collection.py`: _identity_choice, _within_identity; `decklab/web/collection.js`: colIdentityChoices, colIdentityValue; `decklab/tests/test_collection_assembly.py`: test_colour_matches_identity_within_the_chosen_colours; `decklab/tests/test_collection_find_layout_ui.py`: test_colour_identity_filter_offers_within_choices_and_matches_the_pips, test_older_and_hand_typed_colour_addresses_still_load. Gap: only the household's touch/Safari device check remains.

Slice 11's canonical Planned/library hint swatches built 2026-10-25: optional colour identity passes the existing source privacy gate and uses target sections already read by the pool. Unknown/index failures remove the swatch alone; known colourless is explicit. Source-kind links and owned-view hero colours remain independent. Dedicated backend/UI tests cover fallback, privacy, no extra projection reads and decorative rendering.

Slice 13's first chooser batch built 2026-10-25: reviewed Decks-sheet drawing, one chooser tree in a sheet below 1000px or a 300px rail, preserved groups/presets/twelve-participant/version/sideboard scope, guarded current-focus recovery and unchanged previews/saves. 236 integrated checks passed with zero skips and live DB/Python sockets blocked; 24 synthetic Chromium viewport/theme cases and native dismissal/capacity/recipe/error/breakpoint focus checks passed with actual data writes disabled. See [HISTORY.md](../HISTORY.md#packing-decks-chooser-and-responsive-rail-2026-10-25-e11-s30-slice-13). Remaining slice 13 presentation and human/device gates stay open.

Slice 13's selected participant data now carries optional canonical Planned identity from an already-read summary, with no extra reads or allocation/request/fingerprint change. Sixty-three guarded fixture checks passed, including full-plan equality and Planned-versus-physical divergence. The chooser UI is unchanged; the remaining presentation will consume this decoration.

Slice 13's casual deck switcher and packing-only whole-plan viewer built 2026-10-25: all id/version participants and original task nodes remain, hidden cards retain viewer order/captions, and global progress/completion still includes every participant. Native 0/1/2/12, return-trigger resize and focus checks passed; 252 integrated checks and 24 Chromium viewport/theme cases passed with actual data writes disabled. Exact printing labels remain unavailable from current representative-art/name-count data; rows/steps, done states and human/device gates remain.

Slice 13's retained finish bar built 2026-10-25: global card-copy meter, separate optional-step counts, a keyboard-reachable aria-disabled primary and current described guidance. The original readiness predicate and build-save path remain. 265 guarded integrated checks, 48 final Chromium viewport/theme cases and four zero-task cases passed. Ready review/Cancel, cleanup and resize focus passed natively with data writes disabled; the tool refused blocked-primary Enter, so blocked guidance activation remains fixture-only. See [HISTORY.md](../HISTORY.md#packing-copy-meter-and-retained-finish-guidance-2026-10-25-e11-s30-slice-13). Rows/steps, done states, exact-printing data and human/device gates remain.

Slice 13's lab card rows and scoped done card/checklist styles built 2026-10-25: original task/viewer nodes, per-action copy quantities, List-finish intent and bulk Undo remain. 274 guarded integrated checks and 48 final Chromium viewport/theme cases passed with browser data writes disabled. Native keyboard, transfer viewer/return and sorting retained scope; missing-image error fallback is fixture evidence. Completed-step folds/done badges, authoritative printing data and human/device gates remain. See [HISTORY.md](../HISTORY.md#compact-packing-rows-and-readable-done-states-2026-10-25-e11-s30-slice-13).

Slice 13's completed-step disclosures and done badges built 2026-10-25: nonempty exact task scope, guarded casual folding, manual reopen persistence, focus-preserving remote updates and exact original guide/viewer return. 290 guarded integrated checks and 48 final Chromium viewport/theme cases passed; native summary/task resize reveal, keyboard, sorting and controlled read-only remote responses passed with data writes disabled. Other slice 13 owner details and missing supporting contracts remain in rollout 13; the story stays partial. See [HISTORY.md](../HISTORY.md#packing-completed-step-disclosures-and-focus-safe-resize-2026-10-25-e11-s30-slice-13).

Slice 13's informational selected-card competition guidance built 2026-10-25: confirmed conserved existing step/aggregate facts, effective stand-in exclusion, only selected deck/list context and static pull/move pills outside existing controls. 299 guarded integrated checks and 24 final Chromium viewport/theme cases passed; needed/assigned copy facts stay distinct from physical pulling tasks. Native viewer/return, accessible full context and compact single-arrow disclosures passed with data writes disabled. No reallocation action or new allocation model is added. Remaining slice 13 contracts/workflow and human/device gates stay open; independent Editor work starts next. See [HISTORY.md](../HISTORY.md#selected-deck-card-competition-guidance-2026-10-25-e11-s30-slice-13).

Slice 14's saved Editor header and Deck-details frame built 2026-10-25: casual shared type/stripe tokens, canonical loaded draft identity, retained native fields/modes and guarded same-focus viewport reveal. 182 guarded integrated checks and 56 final Chromium viewport/theme/mode cases passed; native resize and Colourless/unknown Remove/Undo passed with actual writes disabled. Draft/check/save/leave functions stay unchanged. See [HISTORY.md](../HISTORY.md#saved-editor-header-and-retained-deck-details-2026-10-25-e11-s30-slice-14).

Slice 14's native search actions and current-owner results built 2026-10-26: labelled plain list, sibling Add/Inspect, aria-current highlight, compatible quantity/printing/section rules and exact controller/route/profile/mount/request guards. Added expiry and More retain original actions/viewer return; failed More retries the same page. Quick dismissal, replacement and editor close invalidate pending exact-Enter answers. 194 guarded integrated checks and 24 final Chromium viewport/theme cases passed; native keyboard, typed quantity/Sideboard, Inspect/return, controlled More failure/retry and a held exact-Enter reply after Quick dismissal/replacement passed with actual data writes disabled. Panes, rows, already-in-deck result steppers, docked search, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#native-editor-search-actions-and-current-owner-results-2026-10-26-e11-s30-slice-14).

Slice 14's casual row targets and Sideboard presentation built 2026-10-26: actual 44px stepper/More targets, wrapping Pictures footers, exact fine-pointer lab density, kind-correct size-exclusion notes, removed-only bands and original Undo. Optional Stand-ins precedes printing, moves and Remove without changing predicates or callbacks. 199 guarded integrated checks and 54 final Chromium layout/theme cases passed, including unknown-card fallback; native quantity/menu/exact Remove/Undo passed with actual data writes disabled. Retained panes, unsaved/selected row states, already-in-deck result steppers, docked search, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#casual-editor-row-targets-and-sideboard-context-2026-10-26-e11-s30-slice-14).

Slice 14's retained full-Editor pane frame built 2026-10-26: original Add/search, Stats, Checks and tabs; lab three-area projection, casual fold/tabs, exact scope guards, legitimate space changes and explicit Notes jumps. Native findings corrected list-name collapse, Checks heading overlap, header auto-blur and viewer/history return visibility without replacing controls or changing save flow. 224 guarded integrated checks and 52 final Chromium geometry/theme/mode cases passed with actual data writes disabled. Result steppers, remaining row/curve/Forge presentation, docked search, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#retained-editor-panes-and-visible-focus-2026-10-26-e11-s30-slice-14).

Slice 14's preferred-line search quantities built 2026-10-26: stable native controls, actual section/printing context, exact original Add resolver, original quantity/remove/Undo/history and once-only commit/focus guards. Busy/unrelated-modal answers paint without replaying rejected Add intent. 245 guarded integrated checks and 24 Chromium quantity layout/theme cases passed with actual writes disabled. Remaining row/curve/Forge presentation, docking, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#preferred-line-quantities-in-editor-search-2026-10-26-e11-s30-slice-14).

Slice 14's saved-list curve presentation built 2026-10-26: canonical gradient, common saved/current scale, grown/shrunk old-height marks, neutral deltas and exact spoken counts. New/copy/missing Play-now remain current-only; local hydration never changes saved quantities or invents unknown buckets. 255 guarded integrated checks and 28 final Chromium geometry/theme/boundary cases passed with actual writes blocked. Unsaved/selected rows, MV sorting, Forge presentation, docking, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#saved-list-editor-curve-comparison-2026-10-26-e11-s30-slice-14).

Slice 14's exact unsaved-row presentation built 2026-10-26: retained dots, prior counts and changed steppers from saved section/printing tallies, duplicate-safe descriptions and original Remove/Undo. A native Pictures count-clipping finding was corrected without changing its name clamp or trigger. 266 guarded integrated checks, 36 final layout/theme cases and four native Remove/Undo cases passed with actual writes blocked. Current viewer-caption freshness remains a separate existing follow-up; selected rows/MV, Forge, docking, bar and device work keep the story partial. See [HISTORY.md](../HISTORY.md#exact-unsaved-editor-row-presentation-2026-10-26-e11-s30-slice-14).

Current viewer-caption counts built 2026-10-26: in-place quantities and merged Remove/Undo update only the guarded existing row registration. 271 guarded integrated checks and six synthetic Chromium interaction cases passed; already-open text is not live-updated. No new shortcut. Matt subsequently approved keyboard conflict/focus fixes, contextual help and coherent fast routes as separate scoped work. See [HISTORY.md](../HISTORY.md#current-editor-viewer-captions-2026-10-26-e11-s30-slice-14).

Matt's approved desktop keyboard plan started 2026-10-26: shared menu/dialog ownership, Library/Deck guards and Collection sort/pager focus are built. 458 guarded UI/source checks and 16 synthetic Chromium interactions passed, with real data writes blocked. Editor reliability, contextual help and fast routes remain separate stages; global search remains E11-S31's scope choice. See [HISTORY.md](../HISTORY.md#page-and-menu-keyboard-reliability-2026-10-26-approved-desktop-shortcut-plan-step-1).

The approved keyboard plan's Editor reliability built 2026-10-26: exact shortcut/IME/event ownership, semantic row/bar Undo focus and stale callback guards; pre-save quantity typing remains live. 472 guarded checks and 16 synthetic Chromium Editor interactions passed, plus the existing Shopping R route in the completed fixture. Contextual help and fast routes follow separately. The source-only post-request main-input race remains a bar/Save-state limitation, not a claimed actual Save test. See [HISTORY.md](../HISTORY.md#editor-keyboard-reliability-and-undo-focus-2026-10-26-approved-desktop-shortcut-plan-step-1).

The approved plan's contextual keyboard help built 2026-10-26: all-profile avatar access, current command hints, guarded focus return and a per-profile browser-local single-character switch. 488 guarded checks and 19 synthetic Chromium cases passed with real writes blocked. Fast routes follow separately; global search remains E11-S31's scope choice. See [HISTORY.md](../HISTORY.md#contextual-keyboard-help-2026-10-26-approved-desktop-shortcut-plan-step-2).

The approved keyboard plan's current-page fast routes built 2026-10-26: question-mark help, F for existing Editor/Collection search and M for an exact focused Editor row's More. Editor slash remains compatible; global sources/grouping stays E11-S31. 506 guarded checks and 18 synthetic Chromium cases passed with actual writes blocked. All three keyboard stages are built, with device and other slice-14 gates still open. See [HISTORY.md](../HISTORY.md#current-page-keyboard-fast-routes-2026-10-26-approved-desktop-shortcut-plan-step-3).

Slice 14's retained Forge action panel built 2026-10-26: the existing secondary Test this change button and visible reason sit outside replaceable Stats content, with unchanged eligibility and callbacks. 520 guarded integrated checks and ten synthetic Chromium cases passed; no actual run/write. Results/badge/after-save behavior remain separate evidence-aware work. See [HISTORY.md](../HISTORY.md#retained-editor-forge-action-panel-2026-10-26-e11-s30-slice-14).

Slice 14's retained nonmodal search Dock built 2026-10-26: original search/query/controls, measured Save-bar and outside-focus clearance, exact Back/Paste/history takeover, guarded Escape and current keyboard/help/Undo integration. 560 guarded integrated checks plus 15 Chromium interactions and two final layout spot checks passed with actual writes blocked. Device acceptance and remaining row/MV/bar/Forge work stay open. See [HISTORY.md](../HISTORY.md#retained-nonmodal-editor-search-dock-2026-10-26-e11-s30-slice-14).

Now: slice 14 is implemented; slice 13 includes recorded activity, verified intact-product review and per-card movable-copy priorities (2026-10-27; [HISTORY.md](../HISTORY.md#per-card-packing-priorities-2026-10-27-e11-s30-slice-13)). Synthetic dark layout smoke is recorded; it does not claim full-data or device acceptance.

Receive's first explicit check-to-row slice is implemented: a newly authored check on an existing pending cards/tokens part can name one original row, backed by canonical payload/full-row and check ordinal/text proof. General stays the default, and Receive's inline context shares the original component-wide verification through local edits and splits. Persisted payload edits, shipment splits, merges and receipt invalidate links; uncertain saves require refresh and inspection. Migration 0015 is code only, with no live activation. The final backend run passed 214 of 216 tests with two existing private golden-commit fixture skips and no feature/database skips; all 194 UI/source checks and 12 native light/dark cases passed. One disposable check add/reload preserved all unrelated data, with zero arrival writes; real device acceptance remains open. See [HISTORY.md](../HISTORY.md#explicit-original-row-context-for-arrival-checks-2026-10-26-e11-s30-slice-12).

Inline verification placement is implemented for proven targets: the original single label/input moves to the first visible original-row piece, with general/unproved/hidden/unselected fallback in To check. Targeted fallback retains a visible original-row/printing caption. Node identity, checked state and owned focus survive filter/layout/rebuild/split/merge/Undo and explicit Resume; whole-part verification and requests/drafts remain unchanged. The full 208 UI checks and final 70-check caption delta passed without skips; independent caption review and 12 native light/dark cases are clear, with zero API writes and all fixture data unchanged. Actual device acceptance remains open; see [HISTORY.md](../HISTORY.md#inline-original-row-arrival-checks-2026-10-26-e11-s30-slice-12).

Slice 15's empty, loading and failed states built 2026-10-27: core.js `emptyBox`, `noneSelected`, `loadingBox` and `loadFailed`, every page brought to 4.10's rules, and failures that read as empty lists made into real failures with Try again. `test_empty_loading_ui.py` covers the pieces; 226 disposable-fixture Chromium renders at four sizes in both themes had no overflow. See [HISTORY.md](../HISTORY.md#empty-loading-and-failed-states-2026-10-27-e11-s30-slice-15).

Exact physical printing is recorded since 2026-10-27 (a built deck's Printings in box line, from Build decks' Which printing? or the deck page; [HISTORY.md](../HISTORY.md#printings-in-box-2026-10-27-e11-s30-slice-13)). Gap: touch/Safari/household-device acceptance remains (Collection's colour filter was decided and built 2026-10-31) (full-data dark was checked 2026-10-27, and Matchups with saved results in dark 2026-10-29). Independent ready reserve coding can continue. Section 6's question 4 is settled (Matt, 2026-10-25: only Building and Idea tiles show a status pill). The lab top bar's global search is E11-S31.

The 7 November rendered polish implements shared/task repairs, populated deck/library composition, shared typography, [narrow variant group evidence](visual-polish-variant-groups-2026-11-07.md), the [tablet header overflow fix](visual-polish-tablet-header-2026-11-07.md) and [receipt tools/empty Considering](visual-polish-receipt-considering-2026-11-07.md). Paired task captures cover the latest slice; earlier 40-case composition coverage includes QHD deck Overview. Receipt enlargement/pointer/footer qualification, remaining page/state families, other table typography, actual enlargement and household Safari/touch/art/screen-reader checks keep this story partial; the [visual direction](visual-polish-direction-2026-11-07.md) owns the next treatments.

Slice 14 implementation finished 2026-10-26: numeric MV and retained sorting, changed-row treatment, the owned action bar, exact saved-list Forge evidence and the guarded explicit post-save field choice are built. The field response never delays the successful-save UI or replaces later edits; the remaining physical/Safari checks, slice 13 contracts and slice 15 remain with the visual-design owner. Validation and limits are recorded in HISTORY.md.

Decided (Matt, 2026-10-31): Collection's colour filter matches **colour identity**, since Matt mostly plays Commander now (question 6 closed). Matt checks touch and Safari on the household's devices with the MacBook connected (2026-10-31).

<a id="e11-s31"></a>

**E11-S31** · Matt · could · M · partial

Awaiting: phone, ipad

As Matt, I want one search in the top bar that finds a deck or a card from any page, so that I don't have to open Decks or Collection first to find something.

- Given the lab top bar (1000 px and up), when I press `/` or click the search field, then I can type a deck's or a card's name and pick a result that opens its page; a page's own list search moves to `F` ([visual-design.md](visual-design.md) 3.3).
- Given the casual header, when I tap its search icon (a 300 px field on the iPad in portrait, 3.2), then the same search opens as a sheet, with 16 px text so iOS doesn't zoom.
- Given a viewer, then the results hold only the decks and collections that viewer may see (E10-S29, E10-S30), and a hidden one is never named.

Decided (Matt, 2026-10-25): left out of E11-S30's slice 7 (the shell) as its own story, since Deck Lab had no global search to restyle. Still to settle before building: what it searches (decks, the viewer's collection, every Scryfall card) and how results are grouped.

Decided (Matt, 2026-10-31): the search covers the decks the viewer may see, the viewer's own space's collection and every Scryfall card, grouped in that order as Decks, In your collection (with free and in-use counts) and Other cards, about 5 a group with a See all link; nothing outside the viewer's own space.

Now: built 2026-10-31 ([HISTORY.md](../HISTORY.md#global-search-in-the-top-bar-2026-10-31-e11-s31)). `GET /api/search?q=` (`lib/api/global_search.py`; text at most 100 characters, 5 items a group by default, 50 for one group's See all, totals counted to 200) answers the three groups from `guard.visible_decks` in the viewer's own space only (home's for a script naming nobody; another space's Public decks stay out), matched on the title as the library's title filter matches it, the viewer's own space's pool when `guard.sees_inventory` allows it (no group for a request naming nobody), matched as `cards.search_names` matches names, and `cards.search_names`, leaving every owned name out of Other cards. `global-search.js` puts a 300 px field before the avatar in the casual header from 600 px and the lab from 1000 px (280 px there, 200 px from 1000 to 1199 px, 16 px text below the lab) and a search icon opening the same search as a sheet under 600 px and on a phone on its side; typing waits 200 ms and drops answers to older text or another person. `/` goes to it outside text fields, menus and dialogs, and the keyboard help lists it.

Evidence: `decklab/tests/test_global_search.py` (14: groups and order, the Collection page's counts, owned cards matched as Other cards match them and never listed there, decks matched as the library matches titles, bounds and refusals, the route; a member, User1, Matt with no admin override, another space's Public decks left out, a home page naming nobody, a login that isn't set up, a script, an unreadable collection), `decklab/tests/test_global_search_ui.py` (8 Node DOM cases: groups, See all, the card viewer, keys, stale and other-person answers, the phone's sheet, the "Who are you?" screen) and `decklab/tests/test_device_layout_ui.py` (the field beside the avatar, the icon on a phone on its side).

Decided (Matt, 2026-10-31): the Editor and the new-deck page keep `/` for their own Find a card to add (with F); everywhere else `/` opens global search, which stays in the top bar there.

Gap: the iPad's field and the phone's sheet still need the touch and Safari check with E11-S30's device gates.

**E11-S32** · Matt · could · M · built

As Matt, publishing Deck Lab for others to run on their own PC, I want a ready-built copy of Deck Lab's Forge fork to download, so that a newcomer gets simulations without cloning and building Forge with Maven.

- Given a release of the fork (matt439/forge), then it holds the built install for the Forge release it's based on, with a checksum, and names that Forge version.
- Given SELF-HOSTING.md, when a newcomer reaches the Forge step, then the download is the first route and building from source is the second.
- Given a downloaded install, when `python -m decklab.lib.forge` checks it, then it says whether the install matches what this Deck Lab expects, and how to fix it if not.
- Given FG#2's rebase onto a new Forge, then making the next release is one documented step of the upgrade.

Evidence:
- The release [2.0.15-decklab-52387e83f](https://github.com/matt439/forge/releases/tag/2.0.15-decklab-52387e83f) on matt439/forge (published 2026-10-27): `forge-2.0.15-decklab-52387e83f.zip` and its `.sha256`, notes naming Forge 2.0.15, the build, commit and res hash
- The fork's `decklab/package.py`, `.github/workflows/decklab-release.yml` ("Deck Lab release") and `decklab/RELEASE.md`
- `SELF-HOSTING.md`, "Forge simulations": Download it, then Or build it from source
- `decklab/lib/forge/simjar.py`: `RELEASE`, `release_url`, `release_check`; `python -m decklab.lib.forge status`'s `build:` line
- `decklab/README.md`, "Deck Lab's own Forge": step 6 and "Moving to a new Forge release"

**E11-S33** · Matt · could · L · built

As Matt, publishing Deck Lab for others to run on their own PC, I want Deck Lab to run on Linux as fully as it does on Windows, so that a self-hoster on Linux doesn't hit Windows-only steps or failing tests.

- Given a Linux checkout, when the whole test suite runs, then it passes, with no test assuming Windows paths or a case-insensitive file system.
- Given Linux, when `python -m decklab.db schedule` runs, then the nightly backup, prune, export and check are set up through a systemd user timer (or cron) instead of Task Scheduler.
- Given Linux, when `python -m decklab.lib.homenet` installs or restarts the server, then it uses a systemd user service, and `status` reports it as on Windows.
- Given SELF-HOSTING.md, then the Linux route has no "a few tests fail" caveat and no hand-written service step.

Built (2026-10-27): [Linux support](../HISTORY.md#linux-support-2026-10-27-e11-s33). The whole suite passes on Linux with Python 3.14, and CI runs it there on every change in 4 Linux shards beside the 4 Windows ones; the database tests also passed against PostgreSQL 16 on Linux (apart from two that read the PC's own `config.json`, on any system). `schedule install|remove|status` manage a systemd user timer, `homenet install|start|stop|restart|remove|status` a systemd user service, and the server stops cleanly on SIGTERM. CI's `linux-services` job runs both under a real systemd user manager: install, restart, a crash that systemd restarts, stop, a terminal server stopped by SIGTERM, remove.

Evidence:
- `decklab/lib/systemd.py`, `decklab/db/schedule.py` (install_systemd, remove_systemd, status_systemd), `decklab/lib/homenet/service.py`, `decklab/lib/control.py` (_SignalListener, _request_stop_posix)
- `decklab/tests/test_linux_services.py`; `scripts/linux_services_check.sh` and `.github/workflows/tests.yml` (linux-services)
- `SELF-HOSTING.md`: the Linux route, with no caveat and no hand-written service step

**E11-S34** · Matt · could · M · built

As a self-hoster setting up Deck Lab, I want one preflight check before starting the server, so that I can see what is ready and which exact setup step is still needed.

- Given a fresh checkout, when the read-only preflight runs, then it checks the Python runtime, configuration validity, database driver/reachability/schema and card-cache readiness, reporting missing pieces without a traceback.
- Given Forge or its Java runtime is absent, then the result distinguishes optional simulation readiness from a blocker to the core app.
- Given a failed check, then it gives the relevant next setup command and a meaningful exit status; text and JSON outputs contain no credentials, emails or private record contents.
- Given any result, then the check installs, downloads, migrates, schedules and starts nothing, and plays no games, on either Windows or Linux.

Now (2026-10-28): `python -m decklab.doctor [--json]` reports ordered core checks and separate optional Java/Forge file facts, with fixed next steps and exit codes. It changes no application data and performs no setup, fetch, service or game action. See [HISTORY.md](../HISTORY.md#read-only-self-hosting-doctor-2026-10-28-e11-s34).

Evidence:
- `doctor.py` and `lib/preflight.py`: lazy adapters, fixed public catalog, dependency skips, sanitized failures/cancellation and matching text/JSON results; optional failures do not block the core app.
- `lib/preflight_local.py`: captured validated configuration, matching-runtime driver discovery without `.pth` execution, bounded structural index validation, and one app-role read-only metadata transaction with migration checksums and initialization markers. Multi-host lists are left unverified without contact; DNS is outside the per-address connection timeout.
- `lib/preflight_forge.py`: bounded injected file checks, explicit Java selection, declared version and archive prefixes; unsafe, link and reparse paths remain unverified. File presence does not qualify archives, the fork, card logging or game execution.
- Root's protected seven-module integration passed 231 tests without skips, including 22 report/CLI, 44 local-adapter and 25 optional-file cases. The cache compatibility fixture uses the actual index builder on disposable inputs. SELF-HOSTING.md step 7 and README document the command and limits.

Actual host, PostgreSQL app-role/schema behavior, Linux runtime and simulation execution qualification were not performed for this feature. No configured database, private configuration, actual cache, server or Forge installation was inspected by its tests. Existing status/setup commands and separate activation gates remain available.

**E11-S35** · Matt · could · M · built

As the household admin, I want to inspect database-maintenance history in Settings, so that I can tell whether the safety jobs are succeeding without opening a terminal.

- Given an admin opens Settings, then backup, export, integrity check and restore check each show the latest attempt separately from the last successful run, with dates and plain outcome words.
- Given a failed or stale latest attempt, then an older success is not presented as current health; never-run and unavailable states stay explicit, and no unrecorded running state is invented.
- Given job freshness is shown, then each job uses its existing interval, including restore_check_days for restore checks; an older restore check still within that interval is not labelled overdue just because a backup has a shorter interval.
- Given a member or unsigned request, then the history cannot be read; even the admin view includes no credentials, backup paths, private record contents or raw database errors.
- Given the history view, then loading or refreshing it runs no maintenance job and changes no schedules.

Now (2026-10-28): Settings shows the latest recorded attempt, independently queried last success and five recent outcomes for each of four fixed jobs. Attempts sort by actual start and ID, not completion insertion order. Backup/export freshness uses successful finish time, check freshness its start, with `stale_backup_hours`; export explicitly borrows that nightly grace. Restore uses its own `restore_check_days` from start, including the scheduler's exact due boundary. Missing, incomplete, malformed/future and unavailable states never invent Running or current health. E11-S03 and E11-S05's existing warnings stay built and unchanged.

Evidence:
- `api/maintenance.py` and the GET-only `feature_routes.py` registration: selected-admin gate before configuration/DB readers, one read-only repeatable-read app transaction and transaction clock, safe timestamps/outcome codes only, fixed sanitized failures.
- `web/settings.js`: responsive existing panel, independent latest/last-success text, manual refresh, validated public projection and profile object/ID, route, panel, request and focus ownership.
- 17 new backend and 24 new UI fixture cases; root's protected six-module integration passed 105 tests without skips, including Settings members, shell and version consumers.

Genuine PostgreSQL query/schema-role and browser/device qualification remain unrun. No actual job, schedule, migration, server or database probe was performed for this feature. See [HISTORY.md](../HISTORY.md#recorded-maintenance-history-in-settings-2026-10-28-e11-s35).

**E11-S36** · Claude Code · should · M · built

As the operator maintaining Deck Lab, I want the Tokens page split at its editing boundary, so that adding token features does not require working in an oversized script.

- Given the split, then the Tokens page and its add/edit/conflict sheets behave as before, including physical row identities and profile/route guards.
- Given classic browser loading and the test runners, then every new script is registered in the required order and existing global callers keep working.
- Given the length audit, then tokens.js and its extracted module are each at or below the existing 1,200-line limit, with no raised threshold or compressed code.

Now (2026-10-28): `tokens-edit.js` owns the unchanged add/edit/conflict workflow; `tokens.js` keeps the page, shared pieces and details parser. Both are below 1,200 lines. See [HISTORY.md](../HISTORY.md#tokens-workflow-split-and-source-length-ci-guard-2026-10-28-e11-s36-e11-s43).

Evidence:
- `decklab/web/tokens.js`, `decklab/web/tokens-edit.js`: all 16 extracted functions retain their bodies and global names, with shared state unchanged.
- `decklab/web/index.html`, `decklab/tests/test_web.py`: deferred browser and Node script registration directly after `tokens.js`, with an explicit ordering assertion.
- `decklab/tests/test_feature_ui_tokens.py`, `test_token_details_js.py`, `test_web_pages.py`: UI/conflict, parser-only parity and combined source contracts.

**E11-S37** · Claude Code · should · M · built

As the operator extending the editor, I want Paste and Start from separate from card search, so that new search scopes do not make the same module harder to understand.

- Given the extraction, then Paste/replace previews, Undo, precon starts and starts from another deck keep their current outputs and permissions.
- Given the editor and Quick edit, then shared state, viewport listeners and script initialisation retain their order and have one owner.
- Given existing callers and test loaders, then their global functions remain available and every extracted script is loaded explicitly without duplicate listeners.

Now (2026-10-28): all ten Paste/replace and Start from functions live in `decklab/web/editor-import.js`, loaded directly after `editor-cards.js` by the browser and shared Node runner. The moved bodies and retained executable source are unchanged; global callers, state and viewport listeners retain their owners. The editor script map and static-asset contracts include the new file.

Evidence:
- `editor-cards.js`: 876 lines; `editor-import.js`: 266 lines.
- 347 editor tests passed, plus focused asset/workspace checks and both JavaScript syntax checks.
- Independent moved-body, loader and state-ownership review found no issues. See [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#maintenance-backlog).

**E11-S38** · Claude Code · should · M · built

As the operator maintaining collection imports, I want CSV parsing separate from HTTP collection edits, so that changes to import formats and grouped problems can be reviewed without navigating unrelated writes.

- Given supported and malformed uploads, then parsing produces the same rows, source line numbers, skipped basics and refusals as before.
- Given callers or tests using the existing parser functions and mutable limits, then they still reach the authoritative implementation and limits rather than copied bindings.
- Given the import preview/apply flow, then permissions, preview lifetime, locking, stale checks and raw-upload retention remain unchanged.

Now (2026-10-28): eight CSV detection, conversion and upload-reading helpers live in `collection_import.py`, re-exported as the same function objects through `collection_edit.py`. Matching, mutable limits, previews, locks and writes retain their original owner. Both direct import orders work.

Evidence:
- `collection_edit.py`: 972 lines; `collection_import.py`: 169 lines.
- `test_collection_import_module.py`: five patch-ownership and import-order guards; all 166 focused parser/collection/precon/trade/scan/merge checks passed.
- AST review preserved all eight moved and 40 retained function bodies after owner-reference normalization. The integrated attempt and runtime limits are recorded in [HISTORY.md](../HISTORY.md#editor-import-workflow-split-2026-10-28-e11-s37).

**E11-S39** · Claude Code · could · M · built

As the operator maintaining the inventory backend, I want snapshot conversion separate from transaction coordination, so that row-format changes can be reviewed without disturbing locks and cache behaviour.

- Given the same database rows and schema capabilities, then the converted snapshot preserves canonical bytes, hidden token/watchlist identities, locations and both revisions.
- Given an inventory operation, then transaction boundaries, revision caches, lock acquisition, write diffs and rollback behaviour retain their current owners and outputs.
- Given existing imports and patched names, then they resolve to one authoritative owner and inventory-contract goldens remain unchanged.

Now (2026-10-29): `_render`, `SELECTS`, `_select`, `_status_columns`, `_status_tables` and `snapshot` moved unchanged to `decklab/lib/inventory/pg_snapshot.py` (167 lines), leaving `pg.py` at 1,002 lines with PgInventory, _diff, _take_lock, the row writers, revision/cache ownership and transaction coordination. pg re-exports the same objects and its loads and writes still look them up through pg, so existing patches of `pg._select` take effect; pg_snapshot imports nothing from pg, so either module can be imported first.

Evidence:
- AST comparison against the previous `pg.py`: all 6 moved definitions and 27 retained top-level definitions (40 methods) unchanged.
- `decklab/tests/test_inventory_pg_snapshot_module.py`: both import orders, identical re-exports, multiline cell line numbers, canonical ordering with hidden token/watchlist ids, locations and revision, and old-schema packed-token handling.
- 177 focused fixture tests pass with no golden changes; 97 database-integration cases skipped under the fixture runner.

Decided (Matt, 2026-10-31): the disposable-database qualification is authorized: a throwaway database on the PC's PostgreSQL server, dropped afterwards, never the live one.

Now (2026-10-31): the disposable-database qualification ran: 1,892 database-integration tests across the 104 modules that use `db_support` passed on throwaway `decklab_t_*` databases (4 skipped for their stated non-database reasons), the locations, deck persistence and rollback cases and `test_inventory_pg_decks`' `_select` patch included, after fixing 11 stale tests (none a product bug; HISTORY.md, "Database qualification on throwaway databases"). The live database was not touched.

**E11-S40** · Claude Code · should · M · built

As the operator changing Deck Lab's tests, I want large test modules split by responsibility without changing discovery, so that focused checks stay easy to find and sharding never loses or repeats cases.

- Given the split, then every pre-existing concrete test case is discovered exactly once; any deliberate new guards are accounted for separately.
- Given other tests importing shared fixtures or base classes, then those established support paths remain usable and concrete test classes are not re-exported.
- Given the four-shard suite, then all discovered tests belong to exactly one shard and fixture setup/cleanup retains its scope.

Built 2026-10-28: concrete PostgreSQL contract cases moved to `test_inventory_pg_contract.py`; accessory visibility and inventory-reader permission groups moved to `test_api_permissions_inventory.py`. Shared fixtures, base classes, mutable globals and patch owners stay at their established imports. No concrete test classes are re-exported.

Evidence:
- The four modules are 760/422 and 640/498 lines. All 51 moved cases and complete class bodies match after owner-reference normalization; all retained imports, definitions and executable module code match exactly.
- A guarded before/after comparison maps the three class moves and preserves all 9,123 original cases. Thirty separately added feature, guard and pool-fixture cases explain the current 9,153. No cases are lost, duplicated or import failures; every module belongs to one of four shards.
- Focused support-consumer qualification reported 290 tests with 53 skips. Integrated protected shards reported 8,575 tests with 420 skips and no remaining failures/errors, after correcting one unrelated flaky pool-fixture assumption in its own commit and rerunning that shard.
- [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#test-support-and-discovery-e11-s40) and [HISTORY.md](../HISTORY.md#inventory-contract-and-permission-test-groups-2026-10-28-e11-s40) record scope and evidence. Genuine PostgreSQL, named native runtime, real Forge and browser/device acceptance remain separate; fixture skips do not qualify them.

**E11-S41** · Claude Code · should · M · built

As the operator reading Deck Lab's source, I want comments and module headers to describe current storage, privacy and lifecycle behaviour, so that stale explanations do not guide a later change in the wrong direction.

- Given the named comment-audit scope, then claims about database/file backends, rollback, script order and viewer permissions match current implementation and callers.
- Given an intentional test backend, compatibility path or safety invariant, then its accurate explanation is retained; dated history remains dated history.
- Given each audited module, then findings record what was checked and corrected, without blanket deletion, repetitive prose or behaviour changes.

Now (2026-10-28): the named seven-module audit is complete. Storage and rollback comments describe the database runtime and fixture backend, editor load order matches index.html, and privacy/lifecycle comments match their current owners. Accurate compatibility and fixture explanations remain.

Evidence:
- `play_records.py`, `accessories.py`, `collection_edit.py`: canonical snapshots, actual lock scope, database writes and fixture-only file storage.
- `editor.js`, `tokens.js`, `deck.js`, `test_api_permissions.py`: current script map, visible-space choices, Overview/read guards and direct-script versus HTTP permission boundaries.
- Python executable AST and JavaScript outside comments are unchanged by the audit; syntax and diff checks pass. Findings and implementation owners are recorded in [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#comment-audit-e11-s41).

**E11-S42** · Claude Code · should · S · built

As the operator following repository instructions, I want developer command examples to match the current typed commands, so that upkeep follows the supported database workflow.

- Given receipt instructions, then they describe the supported preview/expect/apply contract without claiming a preview cannot bind a later apply.
- Given product-kit instructions, then they point to the implemented typed command rather than claiming no CLI exists.
- Given storage and rollback wording in the audited instructions, then current runtime guidance is database-only while historical tags and test-backend guidance keep their proper context.

Now (2026-10-28): AGENTS.md and README.md describe valid receipt previews bound by `--apply --expect TOKEN`, the implemented product-kit inspect/change commands and database-only runtime. Historical Git readers retain their accurate purpose; CLAUDE.md still includes the single AGENTS.md source.

Evidence:
- `AGENTS.md`: Logging new cards and Sleeves, deck boxes and playmats.
- `decklab/README.md`: matching receipt examples, product-kit guidance, file-backend history and current database banner.
- Safe help for receive, product kit, product set-kit and inventory passed; independent parser/operation review and diff checks passed, without a household read or write. See [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#developer-instruction-audit-e11-s42).

**E11-S43** · Claude Code · should · S · built

As the operator keeping source files maintainable, I want CI to run the existing length guard, so that files cannot silently grow beyond the repository's established review limit.

- Given the owned-source inventory is green, then the cheap CI workflow runs audit_source_lengths.py --check and fails on an owned file over 1,200 lines.
- Given ignored caches, pinned upstream exclusions or tracked/untracked source, then the check retains the existing inventory semantics and boundary, without needing PostgreSQL, card data or Forge.
- Given the workflow change, then lint's existing real-error rules remain in place and temporary-repository fixtures cover the check's boundary and exclusions.

Now (2026-10-28): lint runs the existing source-length guard and its isolated regression tests alongside the unchanged real-error Ruff command. The local inventory is green; hosted CI has not run for this change. See [HISTORY.md](../HISTORY.md#tokens-workflow-split-and-source-length-ci-guard-2026-10-28-e11-s36-e11-s43).

Evidence:
- `.github/workflows/lint.yml`: focused inventory tests and `python scripts/audit_source_lengths.py --check` on every push and pull request.
- `scripts/audit_source_lengths.py`: unchanged threshold, inventory and upstream exclusions.
- `decklab/tests/test_source_lengths.py`: seven temporary-Git tests cover 1,200/1,201 lines, tracked/untracked files, ignores, upstream copies, source suffixes, deleted files and report-only output without app data or services.

**E11-S44** · Claude Code · must · S · built

As the operator running source checks, I want a fixture-only default entry point whose guards run before discovery, so that ordinary code verification cannot authenticate against the configured database or read private configuration.

- Given the fixture runner or normal shard entry point, when tests are imported, then private configuration is treated as absent, genuine PostgreSQL connections are disabled, and database integration classes are skipped before their decorators or setup can probe.
- Given a saved-script multiprocessing child, then the same protections are installed before worker/test imports.
- Given fixture files, fake connectors and targeted or sharded discovery, then those checks still work, each discovered case belongs to one shard, and guards affect only the test process.
- Given a regression that breaks installation order, then fake connector/config sentinels fail safely without contacting a configured server or opening a real credential file.
- Given actual database or Windows runtime qualification, then the fixture runner makes no acceptance claim; explicit separately authorized integration work remains separate.

Built 2026-10-28: `scripts/test_fixtures.py` and the existing shard entry point share `scripts/fixture_runtime.py`. Guards install before imports and saved-script multiprocessing workers. Private-file IO and PostgreSQL connectors fail closed, inherited overlays/real-Forge opt-in are cleared, and known native/configured-resource child cases skip before setup. Disposable fixture IO and explicit connector fakes remain usable.

Evidence:
- `test_fixture_runner.py`: eight failure-safe fake-project regressions for import ordering, direct/raw IO, path aliases, connectors, native skips, sharding, startup failures and multiprocessing.
- Forty targeted cases passed with 15 explicit skips; guarded discovery preserved 9,152 unique cases across four shards, without import errors, duplicates or loss. Independent source review, Ruff, syntax, length and whitespace checks passed.
- AGENTS.md and README.md use the protected default commands. [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#fixture-only-test-entry-point-e11-s44) records the accident-prevention boundary: arbitrary ordinary child interpreters do not inherit in-memory guards. Full integrated fixture qualification is recorded separately; genuine database, native runtime and real Forge acceptance are not claimed.

**E11-S45** · Matt · should · M · built

As Matt moving Deck Lab's Forge to a new release, I want upgrade-check to run its checks against a scratch build folder before it replaces the installed one, so that a build that fails the card log or warm-equivalence checks never becomes the PC's Forge.

- Given upgrade-check --dir DIR, when it runs, then cardlog-check, serve-check and the overrides check use DIR and the summary names DIR.
- Given a failure in DIR, then the installed build's checked record is unchanged.
- Given --plan, then the staged check is listed before the install step.

Evidence of the gap (TODO audit, 2026-10-29): cli_upgrade.py upgrade-check has only --plan; HISTORY records 'checks the installed build only, with no --dir' as a known low issue; install._setup already takes a folder.

Built (2026-10-29): `upgrade-check --dir DIR` sets Forge up from DIR without noting its version (`cli_checks._staged_setup`, `install._setup(forge_dir=DIR, remember=False)`) and passes DIR to `cardlog-check`, `serve-check` and `overrides.check(forge_dir)`; a staged `cardlog-check` calls neither `simjar.record_checked` nor `record_failed`, the summary names DIR and says nothing was noted for the installed build, only a failed `cardlog-check` or `serve-check` says not to install (an override that no longer fits is left to `overrides make` after the install), and `--plan` lists the staged check (step 5) before the install (step 6). A blank, missing or installed folder is refused. Fake-Forge fixtures: `test_forge_upgrade_check.py` (`StagedUpgradeCheckTests`, `StagedCardlogCheckTests`) and `test_forge_overrides.py`. See [HISTORY.md](../HISTORY.md#a-staged-forge-build-checked-before-its-installed-2026-10-29-e11-s45).

**E11-S46** · Claude Code · should · S · built

As the operator maintaining Deck Lab, I want editor.js's draft storage and rebase functions moved into their own script, so that building E2-S16 doesn't break the 1,200-line CI guard.

- Given the move, when the browser and Node loaders run, then editor-drafts.js loads right after editor.js and every moved function keeps its global name and body.
- Given the existing editor draft, resume and rebase UI tests, then they pass unchanged.
- Given audit_source_lengths.py --check, then both files are under 1,200 lines with the threshold and exclusions unchanged.

Evidence of the gap (TODO audit, 2026-10-29): web/editor.js is 1,198 lines (wc), 2 under lint.yml's guard; E2-S16's slice adds draft code there.

Built (2026-10-29): the ten draft and rebase functions moved byte for byte into `web/editor-drafts.js`, loaded right after editor.js on the page and in every Node loader; editor.js is 1,017 lines and editor-drafts.js 187. `decklab/tests/test_editor_drafts_split.py` checks the moved set, load order, lengths and globals, and the existing editor draft, resume and rebase tests pass unchanged. See [HISTORY.md](../HISTORY.md#editor-drafts-in-their-own-file-2026-10-29-e11-s46).

**E11-S47** · Matt · should · S · built

As Matt, the household admin, I want to restart Deck Lab from its Settings page, on my phone through decklab.example.com too, so that a "Restart needed" banner doesn't wait until I'm at the PC.

- Given I'm a named home admin and the checkout's code is committed, when I press **Restart Deck Lab…** on Settings' About part and confirm, then the PC runs `homenet restart` and the page reloads once the new server answers.
- Given Forge matchups, field runs, variant tests or practice hands are running, when I confirm, then I'm told what would stop and must press **Restart anyway**.
- Given uncommitted application code, an unverifiable version, a server not started in the background on its usual port, or no task or service to start it again, then the restart is refused with why, and nothing stops.
- Given a member, an admin of another space, a request naming nobody or a script, then there's no control and the API refuses (no script bypass).
- Given the banner says a restart is needed, then a home admin's banner links to the restart.
- Migrations are never applied from the page (Matt, 2026-10-30): `python -m decklab.db migrate` stays on the PC.

Built (2026-10-30): `GET`/`POST /api/server/restart` (`lib/api/server_restart.py`, permission `server.restart`) starts `python -m decklab.lib.homenet restart --port P` as a separate process (Windows: no window, its own process group, out of the server's job when it may break away; Linux: its own transient unit through `systemd-run --user`), writing to `decklab/data/logs/restart.log`; `web/settings-restart.js` draws the control and waits for a server with another `started_at`. Fixtures: `test_server_restart.py`, `test_settings_restart_ui.py`. See [HISTORY.md](../HISTORY.md#restart-deck-lab-from-settings-2026-10-30-e11-s47).

**E11-S48** · Matt · could · M · built

As Matt, telling a stranger at Commander night to try Deck Lab on their own Windows PC, I want a new install's defaults to fit any household, so that it doesn't quietly fail on settings that only fit the original PC.

- Given a new Windows install with no `database.backup_dir`, when the nightly backup runs, then it keeps the dumps in `staging_dir` and copies them nowhere, as on Linux; the household's NAS share is set in its own `config.json`, never as a default.
- Given no `forge_workers` or `forge_xmx` in `config.json`, then the defaults come from the PC's logical cores and memory (leaving room for the server and PostgreSQL), not 16 workers of 1 GB with pinning.
- Given Java 21 or later installed by Oracle, Temurin, Microsoft's OpenJDK, Zulu or Corretto in their default folders, when Forge looks for Java on Windows, then it finds it without `forge_java`, a JDK (with javac) before a JRE and never an older Java. (The PATH stays unused on Windows: its `java.exe` may be a launcher.)
- Given `export_repo` and a git with no user name or email, when the nightly export commits, then it commits under a fixed local identity instead of failing.
- Given a config whose home profiles aren't `matt` and `user1`, then their accessories have owners and Public switches like the original household's (the kit owners and the switches' audit wording come from the profiles).

Decided (Matt, 2026-10-31): Windows first. A stranger tries Deck Lab on their own PC; family, friends and coworkers join Matt's instance as members instead (E10's member template).

Built (2026-10-31): [slice 1](../HISTORY.md#new-installs-keep-backups-local-and-find-more-javas-2026-10-31-e11-s48-slice-1), [slice 2](../HISTORY.md#forge-workers-sized-to-the-pc-2026-10-31-e11-s48-slice-2) and [slice 3](../HISTORY.md#the-exports-git-identity-and-kit-owners-from-the-profiles-2026-10-31-e11-s48-slice-3). Not tried on a real second household's PC.

Evidence:
- `db/conn.py` (`backup_dir` None); `lib/forge/install.py` (`find_java`, `JAVA_FOLDERS`, `JAVA_MIN`); `lib/config.py` (`_forge_workers`, `FORGE_WORKERS_MAX`); `db/export.py` (`_identity`, `IDENTITY`); `lib/state/visibility.py` (`kit_owners`, `message`), `db/visibility_cli.py`, `db/check.py` (`_visibility`)
- `test_db_ops.py` (`BackupDirDefaultTests`, `GitEnvTests`), `test_forge.py` (find_java), `test_config.py` (`test_forge_workers_default_fits_the_pc`), `test_visibility_foundation.py` (`test_kit_owners_are_the_configured_home_profiles`)

**E11-S49** · Matt · could · M · partial

Awaiting: release publication

As Matt, publishing Deck Lab for people who don't use git, I want versioned release zips of Deck Lab, so that an install can be made and updated without a git checkout and still knows its version.

- Given a version tag on main, when the release workflow runs, then it publishes a zip of the application (no private files), its `.sha256` and a version manifest (version, commit, the migrations it holds).
- Given an install from a release zip with no `.git`, then `/api/status`'s build, Settings' About and the Restart control read the version from the manifest, and Restart isn't refused as unverifiable.
- Given a newer release than the running one, then a home admin sees on Settings that a new version exists (checked at most once a day, nothing downloaded).
- Given a git checkout, then everything behaves as now.

Decided (Matt, 2026-10-31): publish versioned release zips; installs and updates stop assuming a git checkout.

Built (2026-11-04): the first slice. `scripts/make_release.py` makes the zip (tracked files only, `.github/` left out), its `.sha256` and `decklab/release.json` (version, commit, fingerprints, migrations), the same bytes for the same commit; `.github/workflows/release.yml` attaches them to a draft release on a version tag on main or by hand. Without `.git`, `lib/build.py` reads the manifest, so `/api/status` (`version`), Settings and Restart work on a release install. Tests: `decklab/tests/test_release.py`. See [HISTORY.md](../HISTORY.md#release-zips-2026-11-04-e11-s49-first-slice).

Built (2026-11-05): Settings says when a newer release is out. On a release install only (a git checkout asks nothing), `lib/release_check.py` asks GitHub for the repository's latest published release at most once a day, in a background thread, and saves the answer in the gitignored `decklab/data/release-check.json`. Nothing is downloaded. A home admin's Settings, About part (`GET /api/server/restart`'s `release`, `web/settings-restart.js`), names a newer release with a link to its page. Otherwise it says this is the newest, or that it couldn't check, with the date of the last good check. `config.json`'s `"release_check"` turns it off (`false`) or names another repository (`"owner/repo"`). Tests: `decklab/tests/test_release_check.py`, `test_settings_restart_ui.py`, `test_server_restart.py`.

Decided (Matt, 2026-11-13): tag `v0.1.0` on main once `FG#2` (Forge 2.0.16) is running on the server; version tags on main are also the git checkouts' stable update channel (E11-S84).

2026-11-14: with Matt's OK, `v0.1.0` was tagged on main's `bb3e46c` (the commit the live server runs, its `tests` and `ruff` passed), and `release.yml` made the draft release Deck Lab 0.1.0 (zip, SHA-256, manifest, provenance attestation). Gap: Matt publishes the draft; an update command for release installs (E11-S51).

**E11-S50** · Self-hoster · could · L · missing

As a newcomer who isn't comfortable with git or a terminal, I want one Windows installer that sets Deck Lab up from start to finish, so that I can try it on my PC and my phones without following a long guide.

- Given a Windows 11 PC with nothing installed, when I run the installer, then it installs pinned versions of Python and PostgreSQL (winget), downloads and checks the latest release (E11-S49), makes the `.venv`, writes `config.json` from a few plain questions (the household's names, a port), runs `db setup` with a postgres password it makes and keeps in `pgpass.conf` (I never type one), downloads the card data, and runs `homenet install --at-logon`, `schedule install` and the firewall setup with one administrator prompt.
- Given the end, then it runs `python -m decklab.doctor`, opens the page, and shows the address phones use (with a QR code), saying the phone must be on the same Wi-Fi.
- Given a step fails or is cancelled, then it says which step in plain words, and running it again carries on safely: nothing done is repeated or broken.
- Given it finishes, then Forge isn't installed (E11-S52 offers it) and nothing is reachable from outside the home network (no Cloudflare).
- Given SELF-HOSTING.md, then the installer is the first route and the manual steps the second.

Decided (Matt, 2026-10-31): Windows only for now; this is the strangers' route (family and friends join Matt's instance as members).

Gap: the only route is SELF-HOSTING.md's manual steps (about 14 to the first page, about 23 with phones and backups); the pieces exist (`db setup`, `homenet install`, `schedule install`, `network-setup.ps1 -Yes -Pythonw`, `doctor --json`) but nothing runs them in order.

**E11-S51** · Self-hoster · could · M · missing

As a self-hoster who installed from a release, I want one update command, so that I get Deck Lab's fixes without git, migrations or restarts by hand.

- Given a newer release, when I run the updater on the PC, then it downloads and checks it, takes a backup, replaces the application files (keeping `config.json`, `decklab/data/` and the `.venv`), updates the pinned packages, runs `python -m decklab.db migrate` and restarts the server.
- Given any step fails before the restart, then the previous version keeps running and the backup is named.
- Given a git checkout, then the updater refuses and points to `git pull`.
- Migrations still run only on the PC, never from the page (Matt, 2026-10-30, E11-S47).

Gap: updates are `git pull`, `db migrate` and a restart by hand (SELF-HOSTING.md); depends on E11-S49.

**E11-S52** · Self-hoster · could · L · missing

As a newcomer who has just installed Deck Lab, I want a first-run setup page on the PC, so that I can name the household's players and turn on simulations without editing JSON.

- Given a database with no profiles, when the page is opened on the PC itself (loopback only), then it asks for the home players' names and roles and saves them to `config.json` and the database (as `sync-profiles` does); from any other address it says to finish setup on the PC.
- Given setup is finished, then the setup page is gone and "Who are you?" lists the new profiles.
- Given **Enable simulations**, then it downloads the pinned Forge release (E11-S32) and checks its hash, finds a Java or offers to install one, sets `forge_dir`, `forge_java` and a worker count (E11-S48), and runs `forge cardlog-check`, showing progress; the core app works whether or not this is done.
- Given a config already holding profiles, then the page never appears.

Gap: profiles come only from a hand-edited `config.json`; Settings' Members panel adds only members with their own space; the Forge steps are manual (SELF-HOSTING.md, "Forge simulations").

**E11-S53** · Self-hoster · could · M · built

As a self-hoster outside Australia, I want my currency and price-check shops to be settings, so that prices are in my money and the nightly check doesn't query shops I can't buy from.

- Given no setting, then prices stay in AUD and the nightly shop check uses MTGMate and Games Portal, as now.
- Given another currency, then tables, Prices, Shopping and the purchase queue convert from Scryfall's USD with that currency's rate and label it; deck tables' rate statement names it, and repricing still refuses a statement worded otherwise.
- Given shops turned off, then the nightly task skips the shop check and Shopping says no shop snapshot is configured.
- Given an existing household, then nothing changes.

Decided (Matt, 2026-10-31): currency and shops become settings, defaulting to AUD.

Built (2026-11-04): the first slice, the shops. `config.json`'s `"shops"` (shop keys; unset means both, `[]` off) is read by `lib/shops.enabled_adapters()`; the nightly step, `shops snapshot`/`show`, Shopping (`shops_off`), Baskets and missing cards' shop lines honour it. Tests: `decklab/tests/test_shops_setting.py`. See [HISTORY.md](../HISTORY.md#price-check-shops-as-a-setting-2026-11-04-e11-s53-first-slice).

Built (2026-11-05): the second slice, the currency. `config.json`'s `"currency"` (an ECB code, or `"USD"` at a rate of 1; unset means AUD) is read by `lib/currency.py`; `cards.usd_to_aud()` fetches and caches that currency's rate in its own `fx-<code>.json`; a table repriced in it names it in its header (`| ~EUR each | ~EUR missing |`) and rate statement, and an AUD table reads and renders byte for byte as before. The deck page's Prices, the footer and the page's estimates (`aud()`) follow it, while shops' AUD listings stay A$ (`listedAud()`). Settings' About part says the currency and price-check shops, read-only. Tests: `decklab/tests/test_currency_setting.py`. See [HISTORY.md](../HISTORY.md#currency-as-a-setting-2026-11-05-e11-s53-second-slice).

Built (2026-11-05): the third slice, the labels and the control. Every Scryfall estimate on the page (Collection, the Stats tab, the variant buying summary, the editor, EDHREC and wishlist ideas, precon coverage) and on the command line (`pool`, `edhrec`, `combos`, `cards`) follows the currency; each price answer carries its own `currency` (added only when it isn't AUD, so AUD answers and output are byte for byte as before) and the page labels amounts from the answer, not the status. Shops' own listings, postage, the queue's reference prices and Activity's queue undo stay A$, as the shops charge in AUD. Settings' **Prices** part (home admins, `GET`/`PUT /api/pricing-setting`, `pricing.edit`) chooses the currency and the price-check shops, saved as one audited household record (`pricing_setting`, migration `0022_pricing_setting.sql`), not in `config.json`, whose `"currency"` and `"shops"` stay the fallback; no restart needed. Tests: `test_currency_labels.py`, `test_pricing_setting.py`, `test_pricing_setting_ui.py`, `test_pricing_setting_db.py`. See [HISTORY.md](../HISTORY.md#prices-in-settings-and-every-currency-label-2026-11-05-e11-s53-third-slice).

**E11-S54** · Matt · wont · L · not_wanted

As the household admin, I want to be told on my phone when something I'm waiting for happens, so that a card back in stock, a delivery recorded or a finished Forge run doesn't wait until someone opens a page.

- Given a profile that turned notices on for this device (Settings, per device, off by default), when an event for that profile happens, then the device gets a notice naming only the kind of event and "Open Deck Lab", never a card, deck, price or person; opening it lands on the page that shows the detail, under the usual rules.
- Given the events: a delivery recorded with cards for a deck Played by me (E6-S19), a waiting row back in stock (E5-S19), a Forge run I started finished or stopped, and for home admins a restart needed or a failed nightly check.
- Given a member, then only events of their own space can reach them, and nothing about home.
- Given the device revoked permission, or the push service refuses, then the subscription is dropped quietly and the in-app notices carry on as now.

Decided (Matt, 2026-11-03): no push notices. The in-app notices (the arrival notice, Back in stock, the run pill, the restart banner) are enough.

**E11-S55** · Matt · could · M · partial

Awaiting: screen reader

As the household admin whose members use phones and whose pages serve beginners, I want Deck Lab's pages checked for accessibility as one pass, so that every control can be reached, named and read by anyone, in both densities and themes.

- Given every page in both densities and both themes, when the audit runs, then it records for each: text and chip contrast against WCAG AA, every control's accessible name, focus order and visible focus, and behaviour under reduced motion; the findings go in a dated file under `decklab/design/`, with a story per fix slice.
- Given a finding, when it's fixed, then a fixture test keeps it fixed, as the existing UI tests do for the card viewer's dialog behaviour.
- Given UI-KIT.md, then it gains an Accessibility section saying what every component must do, next to Keyboard ownership.
- Given the pass is done, then no page behaves differently for a sighted mouse user.

Gap: UI-KIT.md covers focus, announcements and reduced motion for the card viewer and the run pill and gives the tiles' screen-reader words, but no page-wide audit exists and no test checks contrast. First slice: the audit of the library, the deck page and the Game log on a phone, written up before any fix.

Audited (2026-11-04): the library, the deck page and the Game log on a phone, in [accessibility-audit-phone-2026-11-04.md](accessibility-audit-phone-2026-11-04.md): contrast, names, touch targets and reduced motion pass there; five findings (focus hidden under the bars, the Game log's look-alike headings, 200 % text, a skipped heading level on Cards, long library tile names) each with a proposed fix slice.

Fixed (2026-11-04, Matt: "Do all"): every focusable control stops clear of the header, the deck tabs, the tab bar and a page's bar (`base.css`, `--focus-clear-top`/`-bottom`); a game's heading in the Game log names its decks and date for a screen reader and describes its buttons, as a pod's does; the tab bar's labels wrap at large text (`shell.js` keeps `--shell-bottom` at the bar's height), the skip link hides by its own height, the avatar's initial is capped (`--fs-avatar`); the Cards tab has a hidden h2 over its type groups; a library tile says its title before its colours; Collection's paging and Receive delivery's scrolls jump under reduced motion (`scrollBehaviour()`). UI-KIT.md has an Accessibility section. Test: `decklab/tests/test_phone_accessibility.py`. Still to do: the other pages, both densities, and a real screen reader.

Audited and fixed (2026-11-04, second slice): every other page and every page in the lab layout, in [accessibility-audit-pages-2026-11-04.md](accessibility-audit-pages-2026-11-04.md): contrast, labels, headings, reflow and reduced motion pass; focus now stops above Build decks' and Receive delivery's grown action bars (`watchPageBar()`, `--page-bar-h`); the editor fits a 320 px phone and 200 % text and has an h2 over its list; the search field drops `aria-expanded`; Sleeves & boxes, Shopping and the lab editor's landmarks have unique names; Compare's tables name their first column; Compare's titles and Build decks' Which printing? are 44 px on touch. Test: `decklab/tests/test_page_accessibility.py`. Still to do: a real screen reader.

**E11-S56** · Self-hoster · could · S · built

As a newcomer who has just installed Deck Lab and sees an empty library, I want the empty state to say how to get my first cards and deck in, so that I see Deck Lab working before I've typed anything.

- Given a space with no decks and no collection cards, when its library opens, then its empty state offers Add a precon (the Collection page's sheet, E7-S05), Import cards (a ManaBox, Moxfield or Deckbox export, E7-S02) and New deck, in that order, with one line each on what they do.
- Given a precon added that way, then its deck page, Build decks and Stats show real cards at once, as they do today, and the empty state is gone.
- Given a member's empty space, then the same empty state shows for them (their own Collection page has both sheets).
- Given a space with decks or cards, then nothing changes.

Built (2026-11-02): GET `/api/decks` says `own_collection_empty` only to a named viewer who may see their own space's collection. With no deck in the viewer's own space, an empty collection and no filter or search, the library shows "There are no decks or cards here yet." with Add a precon, Import cards and New deck, a line each, each offered only when allowed; the first two open the Collection page's sheets through `#/collection?open=precon|import`, which opens once and drops the parameter. Members' empty spaces get the same. Tests: `decklab/tests/test_library_start_api.py`, `test_library_start_ui.py`. See [HISTORY.md](../HISTORY.md#an-empty-spaces-library-shows-how-to-start-2026-11-02-e11-s56).

**E11-S57** · Self-hoster · could · L · missing

As a self-hoster on Linux, I want one install route, so that I don't follow SELF-HOSTING.md's manual steps by hand.

- Given a Linux PC or small server, when I run the install script (or a container recipe), then it installs or finds Python 3.14 and PostgreSQL, gets the release (E11-S49), makes the `.venv`, writes `config.json` from a few questions, runs `db setup`, downloads the card data and installs the systemd user service and timer (E11-S33), saying which step failed and carrying on safely when run again.
- Given the end, then it runs the doctor (E11-S34) and prints the address phones use.
- Given the updater (E11-S51), then it works on this install too.

Decided (Matt, 2026-10-31): Windows first; this waits for the Windows installer (E11-S50).

Gap: Linux has the systemd units and the full test suite (E11-S33) but only the manual steps of SELF-HOSTING.md; depends on E11-S49 and follows E11-S50.

**E11-S58** · Matt · should · L · built

As Matt, moving the live server from the Windows spare PC to a Linux PC, I want Deck Lab to run there as safely as it does on Windows (its data, its service, Forge, sleeping and scanning), so that the move needs no Windows-only step and nothing fails quietly.

- Given a `config.json` copied from Windows, when a folder setting is still a Windows or relative path on Linux, then backup, export and the smoke test refuse it, naming the setting; and a `backup_dir` on the PC's own disk (an unmounted NAS share) is refused rather than filled.
- Given Linux, when a matchup plays, then Forge reads its settings from each run's own folder and finds Java 21 or later, and its games run below normal priority.
- Given Linux and a `"wake"` block, when Deck Lab is in use or busy, then it holds the PC awake with `systemd-inhibit`, says honestly whether the hold is in place, and `homenet status` checks the Sleep and Wake setup; and a root wake timer for the nightly run is printed, never installed.
- Given Linux with `tesseract-ocr`, when a photo is scanned, then Tesseract reads it; without an engine, the pages ask for the name instead.
- Given the home listener, when a request comes from outside the home networks, then it's refused; and on Linux the script header counts only from this user's own connection.
- Given SELF-HOSTING.md, then it has the Linux steps and a route from a Windows server to a Linux one.

Built (2026-11-01): [Live server on Linux](../HISTORY.md#live-server-on-linux-2026-11-01-e11-s58). The fixture suite passes on Windows and on Linux (WSL Ubuntu, Python 3.14), with no real tool started.

Evidence:
- `decklab/lib/pathsetting.py`, `decklab/db/conn.py` (path_setting, pg_bin), `decklab/db/backup.py` (same_device_problem); `decklab/tests/test_db_paths.py`
- `decklab/lib/forge/runner_launch.py`, `decklab/lib/forge/install.py`, `decklab/lib/forge/processes.py`, `decklab/lib/forge/slots.py`; `decklab/tests/test_forge_linux.py`
- `decklab/lib/keepawake.py`, `decklab/lib/homenet/linux_power.py`, `decklab/db/systemd_units.py` (wake_units), `decklab/db/schedule.py` (wake_timer); `decklab/tests/test_keepawake.py`, `decklab/tests/test_linux_wake.py`, `decklab/tests/test_systemd_units.py`
- `decklab/lib/scan.py` (Tesseract TSV, engine_status); `decklab/tests/test_scan_tesseract.py`
- `decklab/lib/home_scope.py`, `decklab/lib/server_http.py`, `decklab/lib/api/guard.py`; `decklab/tests/test_linux_server.py`, `decklab/tests/test_script_rule.py`
- `decklab/lib/homenet/service.py`, `decklab/lib/homenet/linux_facts.py`, `decklab/lib/systemd.py`, `decklab/lib/api/server_restart.py`, `decklab/lib/hometime.py`, `decklab/smoke.py`, `decklab/update.py`, `scripts/decklab`; `decklab/tests/test_linux_services.py`, `decklab/tests/test_linux_ops.py`, `decklab/tests/test_smoke.py`
- `SELF-HOSTING.md` ("From a Windows server to a Linux one", step 12's Linux steps)

Qualified in WSL2 Ubuntu 26.04 (2026-11-02, a throwaway install with systemd, PostgreSQL 18, Tesseract 5.5 and OpenJDK 21): the database setup, backups, restore and the 1,897 database integration tests; the release Forge install, cardlog-check, upgrade-check and real Forge games, from the command line and the background service's warm pool; the systemd user service and nightly timer; `systemd-inhibit` under a polkit rule from the user service; `decklab.update`; and the smoke test and doctor. Its findings were fixed the same day (scanning's second Tesseract pass and faint set lines, the doctor's backup folders, `db status`'s failed dumps, Forge's default folder, and wording). At that point, real-server suspend/wake, phone access and actual card photos remained unqualified; the dated live evidence below records subsequent checks. E11-S93 covers the profile sync after PostgreSQL starts late. Linux core pinning, parent-death safety for Forge started from a terminal and timing the hardened gate's real wake remain open.

Live Linux evidence reviewed (2026-11-18): the journal records deep sleep from
2026-11-17 22:28:37 until 2026-11-18 03:29:03, when the installed system wake
timer fired. The following nightly ran from 03:30:02 to 04:08:10 and exited 0.
A smoke run without Forge passed 13 checks, with one configuration restart
warning and Forge deliberately skipped while the replay ran. The initial
Scryfall timeout passed a focused retry (6/6 checks). Installed Tesseract passed
synthetic readiness only. Real phone access, real card/token photographs and a
timed request through the wake gate remain acceptance gaps.

At session end, after the real-game queue, full live smoke passed all 16
checks with no warnings, failures or skips. Running/latest build checks were
clean and the final health report had no problems or warnings, with jobs and
worker slots idle. The physical-phone/photo and hardened-gate wake gaps above
remain; the clean smoke does not replace them.

**E11-S59** · Matt · could · L · partial

Awaiting: timed wake

As Matt, serving Deck Lab from a spare PC that uses power all day, I want the PC to sleep when nobody is using it and wake whenever anyone opens Deck Lab, at home or through decklab.example.com, so that it costs little to run without anyone having to switch it on.

- Given a `"wake"` block in `config.json`, when no real request has come for `idle_minutes` and nothing is busy (a Forge or practice job, the card update, a held Forge slot, the nightly), then Deck Lab stops holding the PC awake; the footer's and pill's timer polls (`X-Deck-Lab-Poll: 1`), `GET /api/status` and static files never count as use.
- Given the PC asleep, when someone opens Deck Lab on the home network, then the page goes through the NAS's wake gate, which sends a magic packet and shows a "Deck Lab is waking up" page until the PC answers, keeping the page's address; a poll, a write or a timer retry never wakes it.
- Given the PC asleep, when a signed-in visitor opens decklab.example.com, then the Worker asks the gate to wake the PC (with the Access service token) and shows the waking page, and the API answers `reason: "waking"`; an open tab's polls let the PC sleep.
- Given the PC has just woken, then the tunnel restarts at once, and `homenet status` checks Sleep and Wake (a sleep timeout, S3, a wake-armed device, the gate answering); the smoke test checks the gate sees the PC awake.

Now: built in code 2026-11-01 ([HISTORY.md](../HISTORY.md#wake-on-request-a-server-pc-that-sleeps-when-idle-2026-11-01)); Linux's `systemd-inhibit` hold came with E11-S58.

Evidence:
- `decklab/lib/keepawake.py`, `decklab/lib/server_run.py` (`_start_keep_awake`), `decklab/lib/server_http.py`; `decklab/tests/test_keepawake.py`
- `decklab/wakegate/` (`wakegate.py`, `compose.yaml`); `decklab/tests/test_wakegate.py`
- `decklab/cloudflare/worker.mjs`, `waking-page.mjs`; `decklab/cloudflare/test/`
- `decklab/web/core.js` (the wake hop); `decklab/tests/test_wake_hop_ui.py`
- `decklab/README.md` and `SELF-HOSTING.md`, "Sleeping and waking on request"

Live state reviewed (2026-11-18): the NAS gate, its tunnel, the Worker and its
existing Access integration are installed. The server's journal proves a deep
sleep ending at 03:29:03 when its installed wake timer fired, followed by the
successful scheduled nightly (E11-S58). This proves the installed timer path;
it does not time a magic-packet request through the gate. Left: qualify the
updated hardened NAS stack (E11-S75) and a real request wake end to end, with
the signed-in/device checks kept separate.

**E11-S60** · Matt · should · M · built

As Matt, keeping Deck Lab on a server PC that only takes updates and can't run the full test suite, I want one command to update it, a quick end-to-end check of it, and a safe way to move its database to another PC, so that an update or a move never leaves the household's data half-migrated or the server quietly broken.

- Given a clean checkout with an upstream, when I run `python -m decklab.update`, then it fast-forwards, reinstalls psycopg if it changed, backs up before pending migrations and migrates, installs the Forge release Deck Lab expects, restarts the server and runs the smoke test; it refuses changed tracked files and local commits, and `--dry-run` only says what it would do.
- Given a server PC, when I run `python -m decklab.smoke`, then it checks the database roles and migrations, backups, card data, the network sources, a throwaway server, the services and one real Forge game, and exits 1 on a failure; warnings are what a half-set-up server legitimately has.
- Given a move, when I run `db digest -o` on the old PC and `db restore DUMP --expect FILE --replace` on the new one, then the restore goes into a separate database, is compared row for row with the digest, gets any newer migrations, and only then takes the old one's place; it refuses a dump from a newer PostgreSQL, a database in use, and replacing one that holds decks without `--force`.
- Given SELF-HOSTING.md, then it has "Updating" and "Moving Deck Lab to another PC", including stopping the old PC writing to its stale copy.

Now: built 2026-11-01 ([HISTORY.md, updater and move](../HISTORY.md#the-server-pcs-updater-and-the-database-move-2026-11-01), [smoke test](../HISTORY.md#the-post-install-smoke-test-2026-11-01)); Linux came with E11-S58. Not yet run on the spare PC itself.

Evidence:
- `decklab/update.py`; `decklab/tests/test_update.py`
- `decklab/smoke.py`; `decklab/tests/test_smoke.py`
- `decklab/db/move.py` (`digest`, `restore`)
- `SELF-HOSTING.md` ("Updating", "11. Moving Deck Lab to another PC"); `decklab/README.md` (`digest`, `restore`)

**E11-S61** · Matt · could · S · built

As Matt, finding things on Deck Lab, I want to know whether the More menus help or hide things, so that what people use often is in plain sight.

Current entry (2026-11-22): Decks offers **Pack decks together** where supported, with **Build deck** or **Review build** on an individual deck. More includes the packing workspace, At the table, Simulate and Help at all widths. The [household walkthrough](feature-focus-review-2026-11-22.md#household-acceptance) checks whether players find the right task unprompted.

- Given the top bar's More and the deck page's More, when they're reviewed, then each item has a recorded answer: keep it there, move it into plain sight, or remove it, using Settings, Visits for how much pages are opened.
- Given that review, when Matt has decided, then the agreed moves are made and the reasons are recorded here.

Decided (Matt, 2026-11-04): he couldn't find Build decks on the iPad, though he had used it before, because it was in the deck page's More; investigate the More dropdown and whether it's beneficial.

Decided (Matt, 2026-11-13): the review's recommendation in short, as written.

Built (2026-11-13): Build decks is a pill in the lab's top bar from 1000 px only: its route keeps `nav: "more"` with `pill: true`, drawn by `shell.js` as `li.nav-wide` with its More item `nav-narrow` (`shell.css`), so a phone on its side, the upright iPad and the phone's More sheet keep it in More only; the menus' focus and arrow keys skip an item the stylesheet hides (`core.js` wireMenu). The deck Overview's Played at home panel links the Game log filtered to the deck (`#/play?id=`): Open the Game log once it has games; before then Record a game, only to a viewer who may record one with it (`/api/deck` played.can_record, the Game log's per-deck `play.record`), else Open the Game log. The Collection page's More no longer offers Build decks; every other item stays. Tests: `test_shell_ui` (pill, hidden-item focus), `test_deck_overview_ui`, `test_device_layout_ui`, `test_accounts_ui`, `test_library_played`. The top bar at 667, 932 and 1000 px in a real browser joins E11-S30's device check; weighing Tokens, Sleeves & boxes, Wishlist and Activity by the server's page counts (the review's item 4) is for when they're read.

**E11-S62** · Matt · should · S · built

As Matt, publishing Deck Lab's code in a public repo, I want the Worker's config to name no real zone and CI to stop the next such leak, so that the public-repo rule is checked, not only written down.

- Given `decklab/cloudflare/wrangler.toml`, when it's read, then its routes name only decklab.example.com placeholders, and README's "From outside the home" says how the real routes come from a gitignored local file or the deploy command.
- Given a tracked text file, when it holds an email address outside example.com and a small allow-list of test and tool addresses, then the lint check fails, naming the file.
- Given a tracked Cloudflare or wake gate config file, when a route, `zone_name`, `account_id` or `zone_id` isn't an example placeholder, then the check fails.
- Given the PC, where `config.json` exists, when the fixture suite runs, then the configured domain and emails are searched for in every tracked file.

Now: partial (2026-11-10): all four criteria are built ([HISTORY.md](../HISTORY.md#the-public-repo-leak-guard-2026-11-10-e11-s62)). `decklab/cloudflare/wrangler.toml` names only decklab.example.com placeholders (it already did, since the first public commit); the real routes go in a gitignored `wrangler.local.toml` (README, "The real routes"). `scripts/audit_public_repo.py --check`, with `decklab/tests/test_public_repo_audit.py`, runs in `lint.yml`: emails outside the example domains and a small allow-list; routes, `zone_name`, `hostname`, `account_id` and `zone_id` in Cloudflare and wake gate config files; and, where `config.json` exists, its emails, `allowed_hosts` and Access team and AUD tag in every file (the fixture suite runs it as a child process, since the runner hides `config.json`).

Evidence:
- `scripts/audit_public_repo.py`; `decklab/tests/test_public_repo_audit.py`; `.github/workflows/lint.yml`
- `decklab/cloudflare/wrangler.toml`, `.gitignore` (`wrangler.local.toml`); `decklab/README.md`, "The real routes"

Gap: only Matt's decision on a history rewrite. Run against the real config on 2026-11-10, the audit found nothing in the tree, and `git log --all -i -S` for each configured value (6 emails, the domain and its first label alone, the Access team address, the AUD tag) found no commit, so the history doesn't appear to hold the domain or emails as `config.json` has them and no rewrite looks needed. That search covers only values held in `config.json`; the README's wrangler `--config` and `--route` deploy steps were not run against wrangler.

Decided (Matt, 2026-11-13): no history rewrite. The leftover check of README's `--config wrangler.local.toml` deploy joins E11-S02's next Worker deploy.

**E11-S63** · Matt · could · S · partial

Awaiting: browser, phone, ipad, timed wake

As Matt, the household admin, I want Deck Lab's pages and API answers to refuse being framed and to carry a strict content policy, so that another site can't put the real page in a frame and borrow a signed-in person's clicks.

- Given any answer from the server, when its headers are read, then it has `X-Frame-Options: DENY` and a `Content-Security-Policy` with `frame-ancestors 'none'`; the `/sym` answer keeps its own stricter policy.
- Given an HTML answer, when its policy is read, then scripts, styles, fonts and connections come only from Deck Lab itself and images also from `data:` and `blob:`; a JSON answer has `default-src 'none'`.
- Given `index.html`, when a test reads it, then it has no inline script body and no `style=` attribute.
- Given an answer on the tunnel's listener, when its headers are read, then it has `Strict-Transport-Security`, which the home listener never sends, and a `Permissions-Policy` that leaves the camera to card scanning.

Now: partial (built 2026-11-10, both slices; awaiting the real-browser check; [HISTORY.md](../HISTORY.md#no-frames-and-a-content-policy-on-every-answer-2026-11-10-e11-s63)). Built: `X-Frame-Options: DENY`, a `Content-Security-Policy` with `frame-ancestors 'none'` and a `Permissions-Policy` (`camera=(self)`, others off) on every answer from `_send`; HTML answers get `PAGE_POLICY` (self only; images also `data:` and `blob:`; no `unsafe-inline`), all others `default-src 'none'`, `/sym` its own sandboxed policy plus `frame-ancestors`; `Strict-Transport-Security` only on the tunnel's listener; the theme script moved to `web/theme-boot.js`; `el()` sets styles through the style object so no `style=""` attribute is written. HSTS is a year for the host name only (no `includeSubDomains`, no preload). The home listener's page policy also names the configured wake gate's plain origin in `connect-src` (E11-S59's `openWakeGate`); the tunnel's never does.

Evidence:
- `decklab/lib/server_http.py` (`_send`, `PAGE_POLICY`, `DATA_POLICY`, `page_policy`); `decklab/web/theme-boot.js`; `decklab/web/core.js` (`el()`)
- `decklab/tests/test_server.py`, `test_server_access.py`, `test_symbols.py` and `test_web.py`

Gap: All four acceptance criteria are built and tested (with one deliberate exception to "connections only from Deck Lab itself": the home page may also read the configured wake gate's origin). What is left is the story's own "check real browsers and scanning (E7-S32) before shipping": Matt, on Safari/iPad/phone after the server is updated, watching the console for "Refused to..." lines, and confirming wake-on-request still opens the gate from a home page. Card scanning (E7-S32) needs the same check under the policy. From the product review of 2026-11-10.

Live HTTP checks (2026-11-18) confirmed the content policy,
`X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` through both
the direct home listener and the NAS gate. These are response checks only.
The desktop browser qualification could not start because automation could not
establish the current URL safely; Safari, device scanning, browser-console and
home-page wake-hop acceptance remain open.

**E11-S64** · Matt · could · S · partial

Awaiting: phone, ipad

As Matt, opening Deck Lab on a phone and the iPad, I want the page's scripts and stylesheets kept by the browser and sent compressed, so that a page load doesn't ask the server PC about some 190 files, each read and hashed again.

- Given a script or stylesheet request whose `v` equals the current web revision, when it's answered, then it carries `Cache-Control: private, max-age=31536000, immutable`; `index.html`, fonts, an unstamped request and a stale `v` keep today's `no-cache` and ETag.
- Given a text file (HTML, JS, CSS, JSON, SVG), when a client that accepts gzip asks for it, then the answer is gzipped with `Vary: Accept-Encoding` and an ETag of its own; fonts and pictures never are.
- Given a file edited or replaced by a `git pull`, when it's next asked for, then the new bytes are served without a restart.

Now: partial (built 2026-11-10, branch row/E11-S64; awaiting a timed load on a phone and the iPad; [HISTORY.md](../HISTORY.md#scripts-and-stylesheets-kept-by-the-browser-and-sent-compressed-2026-11-10-e11-s64)). Built (2026-11-10, branch row/E11-S64): all three acceptance criteria. `_static` serves from a per-file in-memory copy keyed on size and modified time, gzips text files on request with `Vary: Accept-Encoding` and a separate ETag (fonts and pictures never), and answers `private, max-age=31536000, immutable` only for a .js/.css whose `v` is the current web revision's stamp and whose file is the one fingerprinted (`build.asset_is_current`); everything else keeps `no-cache` and its ETag. Cases are in `decklab/tests/test_server_static_cache.py` (a new module, since `test_server.py` is near the 1,200-line limit).

Evidence:
- `decklab/lib/server_http.py` (`_static`, `static_body`, `StaticBody`, `accepts_gzip`); `decklab/lib/build.py` (`asset_is_current`, `web_revision`)
- `decklab/tests/test_server_static_cache.py`

Gap: Left: time a phone's and the iPad's load before and after on the live server (the gain is still unmeasured on a device); status partial until then. Accessory pictures, card images and API answers keep their caching. `private`, never `public`, so Cloudflare keeps nothing outside the login. From the product review of 2026-11-10.

Live HTTP checks (2026-11-18) verified gzip and immutable caching for a current
versioned asset through the direct home listener and NAS gate. No phone/iPad
cold or repeat load was timed. The pre-change device baseline is unavailable,
so there is no measured before/after gain to report.

**E11-S65** · Matt · could · M · built

As Matt, keeping every space private as routes are added, I want each route to declare who may use it and one test to probe them all, so that a new route without a guard fails CI before it reaches a member.

- Given the route tables in `decklab/lib/feature_routes.py`, when a row has no declared access class (such as `open`, `deck`, `home-records`, `admin`), then a fixture test fails.
- Given every row not marked `open`, when it's asked by nobody, by a member through the tunnel and by the other home profile, then a write is refused and another space's data answers 403, 404 or empty.
- Given `SECURITY.md`, when it's read, then it gives the two listeners, the script rule, the home chooser as an accepted risk and a new-route checklist.

Gap: the tables hold path, handler, query keys and body cap, and the rules of E10-S29, E10-S30, E10-S35 and E10-S38 are tested per area, but no row declares its permission and no test walks them. Docstrings in `server.py` and `permissions.py` still say an admin reads a member's collection and sees everything on Activity, and AGENTS.md says dice both are and aren't recorded. From the product review of 2026-11-10. Needs Matt's decision: whether `/img`, a GET that writes the image cache, should need a named viewer.

First slice: an `ACCESS` entry per row in `decklab/lib/feature_routes.py`, a new `decklab/tests/test_route_access.py` (the older routes of `server_http.py` by a hand list), and the stale statements fixed in `decklab/server.py`, `decklab/lib/permissions.py` and `AGENTS.md`. `SECURITY.md` and a check that the docs list every migration follow.

Built (2026-11-11): explicit access metadata covers each concrete feature route and a reviewed legacy inventory; declarations fail closed when absent and table-driven probes exercise existing handlers without weakening their guards. Seeded private targets are checked as nobody, a tunnel member, another home profile and a home admin where applicable, with invariant files/config/audit and no native/network worker activity. SECURITY.md describes listeners, script proof, trusted home chooser, Public projections, new-route review and migration inventory; stale security/dice statements are corrected. Existing public-card /img cache policy is preserved, as required by the user's unchanged-privacy boundary. Fifteen current route/declaration checks pass; earlier related listener/script/permission qualification is retained. No actual permission setting or data was changed.

**E11-S66** · Matt · could · S · built

As Matt, relying on a hand-written sign-in verifier and picture readers because Deck Lab uses only the standard library, I want them checked against independent vectors and damaged input, so that a later edit can't weaken the door members come through.

- Given a trimmed fixture of Project Wycheproof's RSA PKCS#1 v1.5 SHA-256 vectors (its Apache-2.0 notice kept), when each is run against `access.rsa_sha256_valid`, then valid ones pass and invalid and "acceptable" ones are refused.
- Given valid PNG, JPEG and WebP pictures changed by a seeded run of bit flips, truncation, length edits and repeated chunks, when they're decoded or checked, then each is accepted or refused with the usual refusal, never an unexpected exception.
- Given valid sign-in tokens changed the same way, when they're identified, then none is accepted unless it's byte-equal to the original.
- Given CI's shards, when the new tests run, then they're seeded, bounded by count and pass on Windows and Linux.

Gap: no outside vectors and no randomised test exist. The hand-written negative cases are built and stay: `decklab/tests/test_access.py` for the tokens (the sign-in of E10-S05 and E10-S06), `test_accessory_fetch.py` (E8-S01) and `test_api_accessory_upload.py` (E8-S02) for pictures. Two token cases are worth adding: a signature with an extra leading zero byte, and a header that is a JSON array. From the product review of 2026-11-10, compared with Project Wycheproof.

First slice: a new `decklab/tests/test_hostile_input.py` reusing the existing tests' picture and token builders with `random.Random(0)`, then the trimmed vector fixture under `decklab/tests/fixtures/`, looped in `decklab/tests/test_access.py`.

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#outside-vectors-and-seeded-damage-for-the-sign-in-verifier-and-picture-readers-2026-11-10-e11-s66)). Built (2026-11-10). All four criteria met: the trimmed Wycheproof fixture (`decklab/tests/fixtures/wycheproof/`, Apache-2.0 `LICENSE` and a README of the changes kept) is looped in `test_access.py` (`WycheproofTests`: 24 valid pass, 269 invalid and 3 acceptable refused); `decklab/tests/test_hostile_input.py` runs the seeded picture and token mutations, bounded by count. The token run found and fixed one fault: a signature whose last base64url character had spare bits set was accepted as a second spelling of a valid token; `access.py` now requires the encoder's own text for the signature. The two extra token cases (leading zero byte, JSON-array header) are added. Not yet run on Linux: it's standard library only with no paths beyond `pathlib`, and CI's shards will be the first Linux run. Nothing left.

**E11-S67** · Matt · could · S · built

As Matt, the only maintainer of a public repo that publishes release zips, I want its actions, images and dependencies pinned and their updates proposed to me, so that a changed upstream tag can't alter a release.

- Given `.github/dependabot.yml`, when a GitHub Action, psycopg, an npm package of the Safari or UI-review tools or a wake gate image has a newer version, then one grouped pull request a month proposes it.
- Given the three workflows, when they're read, then each `actions/*` use is pinned to a commit SHA with its version in a comment.
- Given `decklab/wakegate/compose.yaml`, when it's read, then cloudflared has a dated version tag, not `latest`, and Python a patch tag.
- Given a version tag, when `release.yml` makes the zip, then it also records a build-provenance attestation, and SELF-HOSTING.md gives `gh attestation verify` as an optional check beside the `.sha256`.

Gap: none of the four is built: `.github/` holds only the workflows, whose actions are pinned by major tag. Already in place: Dependabot's alerts, E11-S49's release only of a commit whose checks passed, and the Forge download's SHA-256 check. Checking an attestation inside Deck Lab waits for E11-S51's updater. From the product review of 2026-11-10, compared with OpenMTG's and Deck Lotus's pinned images. Not code: Matt checks in the repo's settings that secret scanning is on.

First slice: `.github/dependabot.yml` for `github-actions` and `pip`, SHAs in `release.yml`, `tests.yml` and `lint.yml`, and a dated cloudflared tag in `decklab/wakegate/compose.yaml`. The attestation follows before the first release is tagged.

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#supply-chain-upkeep-2026-11-10-e11-s67)). Built 2026-11-10 (all four criteria): `.github/dependabot.yml` (one monthly multi-ecosystem group over github-actions, pip in /decklab, npm in /decklab/safari and /decklab/ui_review, docker-compose in /decklab/wakegate); every `actions/*` use in the three workflows pinned to a commit SHA with its version comment; `decklab/wakegate/compose.yaml` on `cloudflare/cloudflared:2026.10.7` and `python:3.13.18-alpine`; `release.yml` attests the zip's build provenance and SELF-HOSTING.md gives `gh attestation verify` as an optional check. Tests: `decklab/tests/test_supply_chain.py`. Left: Matt checks secret scanning is on in the repo's settings (not code); the Dependabot file and the attestation step are unproven until GitHub runs them (first monthly pull request, first tagged release); the `postgres:18` CI service image stays a major tag (outside the story's criteria); checking an attestation inside Deck Lab waits for E11-S51.

**E11-S68** · Matt · could · M · built

As Matt, running Deck Lab on a headless server PC, I want its quiet failures to reach me, so that a shop unreadable for a week or an unbounded log doesn't wait until someone notices.

- Given `db.log`, when it passes a size cap, then it rotates as `server.log` does.
- Given a shop the nightly couldn't read for 3 nights running, when an admin opens any page or runs `db status`, then the warning says so with the date of the prices shown.
- Given a script error on a page, when it happens, then the person sees a reference in place of the raw message and file, and a home admin finds it in Settings with the page, error type and time, and no deck id, name or message text.
- Given an optional `"alerts"` address in `config.json`, when the nightly ends or the watchdog gives up, then the address is pinged, with step names and ok or failed only.

Gap: none of the four is built. E11-S05's footer warnings and `db status` must be opened; E11-S26's watchdog gives up silently; E5-S08 shows "price unknown" per shop, yet the nightly shop step always succeeds; `core.js` shows raw error text. From the product review of 2026-11-10, compared with OpenMTG's webhooks and Uptime Kuma. Needs Matt's decision: the ping is the operator's own monitor, but close to what E11-S54 declined.

First slice: rotation in `log()` of `decklab/db/conn.py`, per-shop failed nights in `decklab/lib/shops/__init__.py`, and the shop line in `checks_warning` of `decklab/lib/dbstatus.py`.

Built (2026-11-11): bounded DB-log rotation, distinct calendar-night shop-health receipts and named home-admin warnings, safe enum-only browser/server error references and a lazy home-admin Settings reader are implemented. Unexpected page errors no longer relay raw exception messages/filenames; known API refusals keep their fixed actionable messages. Optional alerts remain null/off, posting only fixed step/binary outcomes after nightly completion or the watchdog's first give-up transition. Rate, storage, client and socket bounds make monitoring advisory; local-only references are identified. Focused HTTP/UI/DB/nightly/watchdog fixtures pass with disposable-DB qualifications skipped locally. No actual endpoint, shops, private records, monitor setting or live service was exercised.

**E11-S69** · Matt · should · M · built

As Matt, keeping every space private, I want what leaves the server PC each night to hold no more than it must, so that a member's cards, decks, wishlist and email don't sit readable on a git host or a NAS share.

- Given `database.export_remote_scope` set to `home`, when the nightly export runs, then the pushed repo holds only home's tables and files: no `profile_email`, `wishlists/` or `magic/people/`, and no other space's rows; unset, the export is as today.
- Given an optional `database.backup_recipient` (a public key), when the nightly copies a dump to `backup_dir`, then the copy is encrypted and the nightly needs no secret or passphrase.
- Given encrypted copies, when restore-check or `db restore` runs, then it decrypts with a key file named in the config, and `db status` warns when the key is missing.

Gap: neither part is built. E11-S03's nightly writes the dump as it is and the export pushes every space's data as plain CSV; the only protections are access controls (a private repo, a dedicated NAS share). E10-S40 removes a departed member's data from the database, yet earlier export commits still hold it. From the product review of 2026-11-10. Needs Matt's decision: whether those access controls are enough; if not, whether to recreate the export repo, and where the private key is kept off the server.

First slice: a per-table scope in `decklab/db/export.py` from a new `database.export_remote_scope` setting in `decklab/db/conn.py`, with fixture tests. Encrypting the `backup_dir` copy in `decklab/db/backup.py` is the second slice.

Built offline (2026-11-11): optional home-only outbound export and age-encrypted off-PC dump copies, with decrypt/restore-check/status paths. Defaults remain unchanged. Home scope uses explicit table/file projections and excludes emails, all wishlists, member/mixed/audit/global preferences; scope markers/history/remote-ref checks require a fresh dedicated repository and never rewrite/delete old history. Native public-key encryption is an optional operator-installed CLI, with no plaintext NAS fallback after opt-in; private identities travel via stdin to a bounded native command, and decrypted temp files are private/cleaned. Existing restore/replace/force guards and row/digest proofs remain.157 targeted source/protocol checks pass with16 guarded DB skips, including unchanged-default behavior, no-key encryption, failure cleanup, scope/remote refusal and scoped participants. No actual key, crypto, export, remote, NAS, database or service was used. Activation, key placement and old archive retention remain explicit operator choices documented in backup-privacy.md.

**E11-S70** · Matt · could · S · built

As Matt, updating the server PC with `python -m decklab.update`, I want the old server stopped before the backup whenever migrations are pending, and a database newer than the code named as such, so that restoring the pre-migration backup loses no write and a rolled-back checkout explains itself.

- Given pending migrations and a running server, when I run the update, then the server is stopped before the backup and started again afterwards, on Linux as on Windows; with none pending it isn't stopped early.
- Given the backup or the migration fails, then the way-back text says the server is stopped and how to start it, and that a code-only rollback is fine when the applied migrations only added things.
- Given a database holding a migration this code doesn't have, when an admin opens Deck Lab, then the banner says the database is newer than this code, not that migrations need attention; nothing else is refused.
- Given `decklab/db/migrate.py` and the "Database" part of `decklab/README.md`, then both state the rule: add in one release, remove in a later one.

Gap: none of this is built. E11-S60's updater backs up and migrates while the old server still serves, and E11-S05's banner folds a newer database into its pending-migrations state. From the product review of 2026-11-10, compared with OpenMTG's start-up migrations.

First slice: in `decklab/update.py`, stop the server before the backup step when migrations are pending, with cases in `decklab/tests/test_update.py` and the wording in SELF-HOSTING.md's "Updating".

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#safer-schema-changes-in-the-updater-2026-11-10-e11-s70)). Built (2026-11-10). The updater stops a running server before the backup when migrations are pending, on every system, and starts it again afterwards (even with --no-restart); none pending, no early stop. A failed backup or migration says the server is stopped, how to start it, and when a code-only rollback is fine. A database with migrations later than every file here is migrate.DatabaseNewer, dbstatus's "database newer" state, and the admin banner says the database is newer than this code; nothing else is refused. migrate.py's docstring, README "Database" and SELF-HOSTING "Updating" state add-then-remove. Left: nothing to build. Not yet exercised on the live server (a real update with a pending migration), and the new database integration case (test_db_runtime CheckTests.test_a_database_newer_than_the_code_is_its_own_state) has only CI's database job to run it.

**E11-S71** · Matt · could · S · built

As Matt, relying on figures Deck Lab's authors looked up by hand, I want one list of those reference facts with the date each was last reviewed, and a line on Settings when one is overdue, so that land counts, role targets and EDHREC's page layout don't go stale unnoticed.

- Given the hand-maintained fact groups (bracket rules, tutor wording, Karsten's land and source figures, the Command Zone role targets, the EDHREC page shape and the gauntlet's average-deck shape), then one index in the code names each with its source, reviewed date and review interval, pointing at the existing constants.
- Given a group whose review is overdue, when an admin opens Settings, then one "Reference facts to review" line names it.
- Given Deck Lab's bracket rules are older than Wizards' newest Commander announcement, then the same line says so, without a Commander deck being opened.
- Given the EDHREC shape check, then its date is a constant in `decklab/lib/edhrec.py`, not a sentence in a docstring.

Gap: no index, time-based review signal or Settings line exists. E9-S24 and E9-S29 already date the bracket rules and tutor wording and warn on a deck's Commander readiness panel when an announcement is newer; E9-S26's role targets carry their checked date. From the product review of 2026-11-10, compared with EDHREC's changing figures and Playgroup.gg's weekly rebuilt bands.

First slice: add `decklab/lib/stats/reviewed.py` (the records and `due(today)`), show its overdue groups on the admin Settings page, and test it in `decklab/tests/test_reviewed.py`.

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#reference-facts-to-review-2026-11-10-e11-s71)). Built (2026-11-10): the index (`decklab/lib/stats/reviewed.py`: six groups, each with source, reviewed-date constant, interval and, for the two bracket groups, the announcement date reviewed through), `due(today, announced)`, admin-only `GET /api/settings/reference-facts`, and Settings' About line "Reference facts to review", which also names bracket rules or tutor wording older than Wizards' newest Commander announcement without a deck being opened. EDHREC's shape date is `edhrec.SHAPE_CHECKED`. Nothing left. Notes: the intervals (182 and 365 days) are the builder's choice, changeable in `reviewed.py`; the Karsten and bracket-rules reviewed dates were taken from the existing "looked up on 2026-09-29" comment; nothing is due today, so the line is hidden on the live page until a date lapses or a newer announcement is found.

**E11-S72** · Matt · could · S · built

As Matt, keeping Deck Lab's design model honest, I want the story counts worked out from the story headers by a script and checked in CI, so that the summary tables can't drift from the stories and nobody recounts them by hand.

- Given `decklab/design/stories.md`, when I run `python scripts/audit_stories.py --check`, then it counts built, partial, missing and not wanted stories per epic from the header lines and exits 1 when the summary table in stories.md or the epic table and totals in `decklab/design/README.md` disagree; `--write` rewrites those blocks.
- Given a pull request that flips a story's status without updating the tables, then the lint workflow fails, documentation-only changes included.
- Given the script exists, then the long hand recount paragraph under stories.md's summary is replaced by one line naming the script.
- Given a partial story with an optional `Awaiting:` line (such as `iphone, ipad` or `decision`), when I run `--sessions`, then the waiting checks are listed by device and compared with TODO.md's rows.

Gap: nothing parses stories.md; the counts are kept by hand and the design README's totals have already drifted from the headers. E11-S41 and E11-S42 (the comment and command-document audits) are the built neighbours. From the product review of 2026-11-10, compared with Playgroup.gg publishing data-quality figures beside results.

First slice: add `scripts/audit_stories.py` (standard library) with `--check` and `--write`, a fixture test in `decklab/tests/test_audit_stories.py` and a step in `.github/workflows/lint.yml`, correcting the design README's totals in the same change.

Now: built 2026-11-10 ([HISTORY.md](../HISTORY.md#story-counts-generated-from-the-story-headers-2026-11-10-e11-s72)). Status: built (2026-11-10). `scripts/audit_stories.py` counts the stories per epic from the header lines; `--check` (run by lint.yml with its fixture tests, documentation-only changes included) fails when stories.md's Summary table or design/README.md's epic table and totals line disagree or a header is malformed; `--write` rewrites only those blocks, idempotently; `--sessions` lists partial stories' optional Awaiting lines by device against TODO.md's rows. The hand recount paragraph under the Summary is one line naming the script. Evidence: `scripts/audit_stories.py` (parse_stories, count, fix_stories, fix_readme, sessions, main); `decklab/tests/test_audit_stories.py`; `.github/workflows/lint.yml` (Check story counts against the story headers); `decklab/README.md`. Gap: none for the story. Notes: after flipping a story's status or adding a story, run `python scripts/audit_stories.py --write` or lint (and test_audit_stories' repo check) fails. No story carries an Awaiting line yet (they are optional); `--sessions` names the partial stories with a DECISION row in TODO.md and no Awaiting line. The design README's hand-written "Must and should stories" line isn't checked; the script's plain output prints the figures to copy. The Gap's claim that the README totals had drifted was no longer true when this was built: all tables agreed.

**E11-S73** · Self-hoster · could · S · built

As a self-hoster running my own Deck Lab, I want the Beginner Box product code and the date and number locale each defined in exactly one place, so that what one household happens to own or where it lives isn't scattered through shared code.

- Given the code, when it's searched for the Beginner Box stem, then it's defined once in `decklab/lib/decks/__init__.py` and once as the page's prefix in `decklab/web/core.js`; `decklab/db/space_forge.py` and `decklab/lib/goldfish/cli.py` use the Python constant.
- Given the page scripts, when a date or number is formatted, then they use one locale constant or helper in `core.js`; no other script names `en-AU`.
- Given a new product-stem literal or raw locale string elsewhere in the code, then a fixture test fails, naming the file; docstrings and fixtures are left alone.
- Given the current household's install, then nothing it sees changes.

Built 2026-11-11: anonymous product-hash SQL and goldfish half filtering use `decks.BEGINNER_BOX`; the page retains its one canonical prefix. `core.js` defines the single LOCALE and all date/number formatters refer to that actual global binding, preserving en-AU and current formatting options under the approved documented defaults. The existing thousands helper accepts explicit options for Shopping as well. Python AST and Acorn lexical guards reject new runtime stem/locale literals and shadowed locale bindings while ignoring docstrings/comments/fixtures. No household setting, pilot choice, data or order changed; core remains1126 lines.

Evidence:136 core/guard/Python checks pass. The102-case affected UI run had one old E11-S78 wording expectation, corrected and rechecked with eight focused cases; the other101 passed. Tests exercise a changed canonical stem without a database or actual simulation. Source/whitespace guards pass. From the product review of 2026-11-10, compared with OpenMTG's admin-set choices; no new house-profile setting is introduced.

**E11-S74** · Matt · could · M · built

As Matt, changing a page built from many scripts sharing one global scope, I want CI to catch a call to a function that no longer exists and a page that throws in a real browser, and the router to close every sheet through one function, so that a renamed helper or a new sheet family can't break a page unnoticed.

- Given `decklab/web/app.js`, when the profile changes, the "Who are you?" screen draws or the route changes, then one `closeAllSheets()` closes every sheet family in today's order; a test fails when a top-level sheet-closing function in the page scripts isn't called by it.
- Given a page script calling a bare name that no script defines and that isn't a browser global, a local or a `typeof`-guarded name, when the fixture suite runs, then a test names the file and the name.
- Given a pull request, when CI runs, then a Linux job runs `python scripts/ui_review.py --smoke` in the runner's Chrome and fails on any page error or console error; it stays outside the required `tests` check until it has proved stable.

Built 2026-11-11: choose-profile, chooser and route transitions use one `closeAllSheets()` in the original close order. A lexical Acorn/eslint-scope audit checks every classic page script for unresolved bare calls and inventories global sheet closers; tests cover scopes, cross-file definitions and protected `typeof` paths without executing the source. Exact parser dependencies are pinned/locked and installed with scripts disabled before fixture CI. A separate Linux Chrome workflow runs the isolated capture smoke with strict page/console errors, retaining synthetic receipts and cleanup evidence; required tests/ruff gates and rules remain unchanged. Suppressed synthetic visit telemetry is fulfilled locally with 204 rather than making its intentional abort a console error; other unauthorized/external writes still abort.

Evidence: 65 targeted lexical/web/supply-chain/harness fixtures pass (one existing platform skip). The local CI-equivalent strict-console capture passed 12/12 cases, without page/console errors or unexpected requests and with complete cleanup (`data/ui-review/20261110T160223Z-a8403650/`). Hosted Linux CI remains to be observed on the final PR. Production has no npm dependency/build step; developer setup is documented in ui_review/README. From the product review of 2026-11-10.

**E11-S75** · Matt · could · M · partial

As Matt, leaving the wake gate running on the NAS, I want it to drop stalled connections, cap its threads and run in a locked-down container, so that a slow or careless client on the home network can't tie up the one thing that wakes the server PC.

- Given a client that connects to the gate and sends nothing, when about 10 seconds pass, then the gate closes the connection.
- Given more open connections than the gate's cap (about 32), when another arrives, then it's closed at once and the gate keeps answering.
- Given `decklab/wakegate/compose.yaml`, when the container starts, then it runs as a non-root user with a read-only filesystem, every capability dropped and no new privileges, and still sends the magic packet.
- Given Deck Lab on Windows or macOS, when a loopback request sends the script header without the install's secret, then it isn't treated as a script; Linux keeps its same-user check.

Code built 2026-11-11: the gate bounds accepted connections before creating handlers (32 by default), sets a 10-second idle socket timeout and releases capacity after timeout/error/close. Its compose service uses a non-root UID/GID, read-only root, no capabilities/no-new-privileges and disabled bytecode writes. The optional off-Linux script_secret mechanism requires one exact key header when configured, alongside every original loopback/listener/flag/no-viewer check; default compatibility and Linux's same-user rule remain unchanged. Supported smoke/member-maintenance clients propagate a configured key only to loopback; doctor validates it and the public leak guard recognizes it. No secret or live setting was generated or changed.

Evidence: actual disposable socket tests for silent/partial-header/stalled-body expiry, overload rejection and recovery use fake WOL. Focused groups 107 and 55 pass (overlapping, one platform skip); broader 114 server/access/lifecycle checks had one obsolete E11-S78 status expectation, corrected and rechecked. Source-length and whitespace guards pass. Actual updated non-root NAS/WOL acceptance remains pending with E11-S59; optional-secret activation is an operator choice. From the product review of 2026-11-10, compared with Deck Lotus's named API keys.

Live deployment inspected (2026-11-18): the NAS still runs the earlier source
and compose stack, without the current connection bounds and container
hardening. A silent connection remained open beyond 12 seconds. HomeOps
prepared an authenticated deployment path; Docker administration requires
operator authentication, so no updated stack was deployed or qualified in
this check. Real non-root operation, bounded connections and WOL remain open.

Deployment is deferred until the owner is home to authenticate NAS
administration. The existing stack remains in place until that session.

Awaiting: nas authentication

**E11-S76** · Matt · could · M · built

As Matt, trusting tests that mostly run on a files backend only the tests use, I want every inventory operation shown to have a test on the real database, and the code's own descriptions to stop talking about files, so that a newer feature can't work in the fixtures and fail on PostgreSQL.

- Given the operation kinds registered with `decklab.lib.inventory`, when the fixture suite runs, then a test fails for any kind that no database-backed test module (one using `db_support.DbTestCase`) exercises, apart from a listed set of known gaps.
- Given that list, when a gap is closed, then its operation suite also runs on the database in the existing shared-mixin style, and its name leaves the list; the list only shrinks.
- Given the module docstrings of `decklab/lib/decks/__init__.py`, `decklab/lib/tokens/__init__.py`, `decklab/lib/accessories.py`, `decklab/lib/pool.py` and `decklab/lib/purchases.py`, then they describe the database, not deck or inventory files under `magic/`.

Gap: no test checks that each operation has database coverage, and operations added since the move (dice and counters, storage locations and product packed tokens among them) may be tested on files only. The contract itself is built and required in CI: `test_inventory_contract.py`, `test_inventory_pg_contract.py` and the twice-run operation suites. From the product review of 2026-11-10. Needs Matt's decision: whether to replace the path-shaped order and product keys in `purchases.py` and `inventory/paths.py` with typed ids.

First slice: add `decklab/tests/test_inventory_backend_coverage.py` with its list of current gaps, give one files-only suite (dice, or bulk locations) a database subclass, and rewrite the stale docstrings.

Built (2026-11-11): the fixture coverage guard loads production operation definitions without a backend read and requires every registered kind to name a real DbTestCase suite; the active gap allowance is now empty. The initial allowance is frozen and can only shrink; dice.add/edit/remove have left it. A shared dice-operation mixin now runs on files and disposable PostgreSQL, checking sorted rows, conflicts, space isolation and actual insert/update/delete audit rows. Database CI independently records only changed, committed PgInventory.apply operations inside passing claimed DbTestCase methods, excluding seed setup, previews, noops, refusals and skipped/failed methods, and fails a shard for an unfulfilled claim. The five reader module docstrings are database-first, keeping path-shaped compatibility identifiers without presenting live inventory files. Existing identifier values stay compatible; a separate typed-id API redesign is not required for coverage.21 focused fixture checks pass (one guarded PostgreSQL class skip); actual PostgreSQL execution remains CI's separate qualification. The remaining direct-suite gaps were subsequently closed with successful-operation cases for collection.locations, deck.token_cards, tokens.add_many, watchlist.add_many and watchlist.target_edit. The new inventory.undo_order_queue kind has its own guarded database suite. Declarations alone do not establish coverage: CI must observe each claimed changed operation in passing disposable-database tests. No actual database or household data was accessed.

**E11-S77** · Matt · could · L · built

As Matt, with Deck Lab open on a phone while User1 edits on the iPad, I want an open page to notice that something in my space was saved elsewhere, so that I reload before working on an old copy instead of finding out at Save.

- Given a deck page, the editor or the Collection page open, when the deck or my space's inventory is saved from another device, then within a poll or two the page shows a quiet "Saved on another device" line with Reload; my unsaved draft is kept.
- Given my space's deck or inventory counter moves, then the page's cached library is dropped in one place.
- Given a member, when their page asks what changed, then the answer holds only their own space's counters, no ids and nothing about another space; a request naming nobody gets nothing.
- Given a tab left open, then these checks are timer polls: they never hold the server PC awake or wake it.

Gap: not built. Pages learn of another device's save only through a conflict at Save, which the built conflict flows (E2-S15 among them) handle without losing work. From the product review of 2026-11-10, compared with Archidekt's live collaborators and MTG Compendium's synced games. Needs Matt's decision: whether this is wanted at all, given he declined push notices (E11-S54).

First slice: a guarded `GET /api/changes` in a new `decklab/lib/api/changes.py`, polled by the timer in `decklab/web/runs-pill.js`, with one `noteRevisions()` in `decklab/web/core.js`; no stream yet.

Built (2026-11-11): guarded GET changes and bounded warm-JSON snapshot/commit-proof headers give opaque own-space inventory/deck tokens plus an already-visible deck-library token, with fresh visibility and explicit unverified states. No IDs/counts/actors/global revisions, hidden private kit/table data or cached-Public fallback enter signals; unknown player slots fail closed for kit. Public collections outside the viewer's own space retain explicit manual refresh. Central cache invalidation/owned epoch fills prevent racing/profile-stale answers from repopulating caches. Quiet deck/editor/own-Collection notices offer explicit Reload; drafts reapply/keep through existing checks and open modal edits block reload. Polls don't hold/wake the PC. Actual nested inventory writes propagate only committed snapshots for acknowledgement; read-only previews/noops/background reads and old-route writes cannot reset a page baseline or hide an unseen save.119 final broad,95 UI/source,78 privacy/library and42 HTTP/access groups pass (overlap), with63 latest review/race checks and guarded DB qualifications retained. No actual devices, live database, writes or privacy switches were exercised.

**E11-S78** · Self-hoster · should · M · built

As a newcomer whose install isn't working yet, I want every setup failure to say what's wrong and what to do next, so that I can fix it myself instead of reading "Try again in a minute" for something that never fixes itself.

- Given PostgreSQL isn't installed, isn't running or isn't listening on the configured port, when the doctor, `db setup`, `db status`, the server console or a page meets it, then each says nothing answered at host:port and how to check the service (Windows: the `postgresql-x64-NN` service, `Get-Service postgresql*`; Linux: `systemctl status postgresql`), whether libpq said "connection refused" or "connection timeout expired".
- Given PostgreSQL answers but Deck Lab can't sign in, or its roles don't exist yet, then they say to run `python -m decklab.db setup`; the doctor's database finding points to `python -m decklab.db status` for the cause, in plain words, and the console line names `decklab/data/logs/db.log`.
- Given the `postgres` password is refused on Windows, then `db setup`'s hint points to a troubleshooting entry with the Windows reset recipe (pg_hba.conf to trust, restart, `\password postgres`, back again), as POSIX already has.
- Given a PostgreSQL older than 16, then `db setup` refuses before creating anything, naming the version found.
- Given psycopg can't be imported, then the hint follows `venv.reason()`: make the `.venv` first when there isn't one, make it again when it was made by another Python.
- Given a Python other than 3.14, then the doctor names the version it found, and the server and `decklab.db` say so at start.
- Given port 8642 is held by another program, then the server says so and names `--port` and `config.json`'s `port`.
- Given a page with the database never reached, then it words the cause (no psycopg, nothing answering, not set up) without "as they were when it was last reached"; the "holds no inventory" banner says to run `db setup` on a new install, or restore a backup if there was data.
- Given the first start downloading card data, then the log says it's downloading, not that the index can't be loaded.
- Given simulations never set up (no `forge_java`, no `forge_dir`, no Forge folder), then the doctor shows one neutral "simulations not set up (optional, step 8)" line, not Java UNVERIFIED and Forge NEEDS SETUP.

Built 2026-11-11: setup diagnostics classify recognized network/authentication/missing-role-or-database failures, preferring SQLSTATE and retaining an honest unverified category for unknown causes. Doctor and page messages are fixed wording, while local CLI/db.log keep actionable detail. PostgreSQL version is checked before setup's role/database writes; unsupported Python is named before server/CLI startup (stop remains usable). Missing-driver guidance names the matching venv repair before package installation. A port occupied by another program points to --port/config.json. An inventory cache probe reads no records, so a first install never claims to show a retained snapshot. First card indexing is progress; never-configured simulations get one neutral optional finding. SELF-HOSTING.md has service/timeout troubleshooting and a bounded local Windows postgres password reset procedure.

Evidence: `lib/db_failures.py`, preflight/doctor, db.conn/setup/CLI, server startup, dbstatus and version.js; `test_setup_diagnostics.py` plus existing preflight/runtime/CLI/lifecycle tests cover sanitized classifications, write-free version refusal, cache truth, setup-vs-restore wording and optional simulation behavior. Targeted groups (146 and 112 tests, overlapping; three separate DB skips) pass. The password recipe follows PostgreSQL's HBA/psql docs; it was not executed on this install. E11-S68's log rotation remains separate. From the [first-run review of 2026-11-10](first-run-review-2026-11-10.md).

**E11-S79** · Self-hoster · should · S · built

As a newcomer editing `decklab/config.json` by hand, I want a mistake in it to be named with its line, and a missing file to be noticed, so that a stray comma doesn't end in a Python traceback or an empty "Who are you?" screen.

- Given a config.json with a UTF-8 byte-order mark, then it's read as if it had none.
- Given invalid JSON (a trailing comma, a single backslash in a Windows path), then the server, the `decklab.db` commands and the doctor each say "decklab/config.json isn't valid JSON: line L, column C" and nothing else of the file; the server doesn't print a traceback.
- Given a profile whose `role` isn't `admin` or `member`, or no usable admin, then the doctor and `homenet status` warn, while the profile still falls back to member.
- Given no config.json, then the server logs at start that it's missing and to copy `decklab/config.example.json` (SELF-HOSTING.md step 4), `/api/status` says the config is missing or unreadable (no contents), and the empty "Who are you?" box on the home listener says where profiles come from.
- Given no `timezone`, then dates follow the PC's own zone on a new install, or the example config carries `timezone` (needs Matt's decision: the UTC+10 fallback suits only his household).

Built 2026-11-10: the config loader and doctor accept a UTF-8 BOM. Malformed JSON reports the same sanitized line and column through the server, database command line and doctor's text/JSON output; server startup prints no traceback for this error. Non-object JSON and invalid UTF-8 also get fixed configuration messages. The doctor's provider still returns fixed code strings; its separate location callback accepts only bounded integer coordinates and never arbitrary adapter text (`config_errors.py`, `test_config_diagnostics.py`).

Also built 2026-11-10: a missing config logs setup guidance without changing the existing default-settings behavior. `/api/status` reports only a fixed ready/missing/unreadable state and guidance, never profile diagnostics or config contents. An empty home chooser names the local setup file and instructions. Doctor text/JSON and local homenet status warn about unknown roles or no usable admin through fixed codes; warnings don't change config readiness, dependencies, legacy roles or permissions. Config/status, chooser, role/privacy and lifecycle fixtures pass; native background-process checks remain separate.

Compatibility review: Forge's config update and the strict member-config reader also accept BOM JSON. Updater backups retain original bytes/newlines, and profile journals still verify byte-exact original digests (`test_update`, `test_profile_edits`).

Decided (Matt, 2026-11-13): without a zone, follow the PC's own; the example config carries the key. Built (2026-11-13): `lib/hometime.py` has no fixed UTC+10 any more: without `timezone` (missing, or blank as `config.example.json` now carries it) a receipt's arrival date and a game's date are this PC's own local date (its offset from the OS, no tzdata needed), the Linux timers name no zone and the time-zone checks have nothing to compare; a zone set that the PC has no data for makes only those dates fall back, and smoke and doctor warn. The household's config names `Australia/Brisbane` (AEST, Matt 2026-11-13), so its dates don't move. Tests: `test_linux_ops` (the OS's offset without tzdata, a moment the OS can't convert). E11-S52's setup page would ask for it later.

**E11-S80** · Self-hoster · should · M · built

As a newcomer reading SELF-HOSTING.md top-down, I want the required path short, ordered and in plain words, with the Windows traps named, so that I know which terminal to open, what to install, how long it takes and what to check after each step.

- Given the guide's top, then a "Before you start" box gives the time (core under an hour), disk and RAM (more with Forge), and a contents list marks steps 1 to 7 required and the rest optional; the platform table, the WSL and CI paragraph, the story id and the network ranges move lower.
- Given a "Quick start (Windows)" box, then it says to use PowerShell for every command, links each download, names Python's "Add python.exe to PATH" box and the Microsoft Store alias, checks `python --version` shows 3.14, keeps PostgreSQL's installer defaults, says to remember the password for step 5 (never in config.json), and says to run `python -m decklab.doctor` after each step.
- Given step 1 on Linux and macOS, then it has copy-paste `apt` and `brew` lines, including apt.postgresql.org where the distribution's PostgreSQL is below 16.
- Given step 4, then it says to replace alex/Alex, puts Linux notes under their own heading, drops the migration 0022 remark, shows `timezone` in the main example and says outside Australia to set `currency` and `shops`; the cmd `copy` note uses backslashes; JSON paths use forward slashes or doubled backslashes.
- Given step 9 on Windows, then the command is `homenet install --at-logon` (the watchdog comes with it), the firewall script follows it, the server and the nightly task need a signed-in session (with how to sign in automatically), the export repo is said to be made automatically, and the NAS and GitHub hardening is an optional part.
- Given a lost disk, then a "Restoring from a backup" part gives `homenet stop`, `db restore <newest dump> --replace --force`, start and smoke, without `digest.json`.
- Given "When something goes wrong", then it covers config.json isn't valid JSON, port in use, a phone can't connect (`homenet status`), the Python version, Forge and Java (`forge status`), and names `server.log` and `db.log`.
- Given README.md, then it says Windows and Linux both get the background service and nightly task, only macOS needs its own, outside access is optional, and git is required until a release is published (E11-S49).
- Given a quoted section name of decklab/README.md, then it's a link, and decklab/README.md has a contents list; its `## Database` opens with the roles and pgpass, its migration notes moved below, and its opening reads as a reference without household names or notes to a coding session.

Built 2026-11-11: SELF-HOSTING opens with planning allowances, required/optional contents and a PowerShell quick start with direct prerequisite links, Python3.14/PATH/Store-alias checks, password custody and incremental doctor guidance. Linux/macOS package examples use the versioned interpreter/PostgreSQL tools and link the vendor apt path when needed. Profile/timezone/path/currency/shop examples are explicit. Windows setup names at-logon/watchdog/firewall/sign-in behavior; optional NAS/export controls are separated. A lost-disk recovery path uses restore --replace --force without digest.json, and troubleshooting covers syntax, port, phone/network, interpreter, simulation and log locations.

The root README accurately names Windows/Linux background/nightly support, optional outside access and the release/git boundary. The full reference now has contents and a neutral opening; Database starts with roles/pgpass and keeps historical migration notes after current operations. Exact quoted reference headings are linked. Validation: both contents lists resolve against real headings outside fences, the main JSON example parses, restore flags match the guarded CLI parser, public audit/whitespace pass; current vendor download/package/authentication links were read. Commands are documentation, not executed installs or hardware qualification. From the [first-run review of 2026-11-10](first-run-review-2026-11-10.md).

**E11-S81** · Self-hoster · could · M · built

As a self-hoster who wants Deck Lab from outside the home, I want step 10 to walk me through making the Cloudflare Tunnel and Access application, so that I don't have to work it out from one household's finished setup.

- Given SELF-HOSTING.md step 10, then it numbers the steps: add the domain to Cloudflare; `cloudflared tunnel login`, `tunnel create`, `tunnel route dns`; an example `config.yml` with ingress to `http://127.0.0.1:8644` and `originRequest.access`; the Access application and policy, and where its team name and AUD tag are; the `config.json` blocks; then `homenet status` to check.
- Given decklab/README.md's "From outside the home", then it stays the reference, written for any install.

Built 2026-11-11: step10 is a numbered local-tunnel/Access walkthrough: prepare the domain/tool, login/create/route DNS, save a restricted full-hostname Access policy, identify team/AUD, write loopback8644 ingress with origin Access validation, merge private config blocks and check/start deliberately. It separates credentials from profiles and never implies login publishes a private space. The full reference is installation-neutral and links to the how-to. Current official tunnel, Access application, audience and origin-parameter docs were checked against `lib/tunnel.py`'s managed command and loopback listener.

Example validation exposed a small reader bug: nested audTag list items were treated as extra ingress rules. The reader now ignores nested lists and a regression preserves both real ingress rules. All32 tunnel fixtures pass; the guide's YAML/JSON parse through repository helpers, public/whitespace audits pass. No login, DNS, policy, credentials, tunnel or deployment was created by this documentation task. From the [first-run review of 2026-11-10](first-run-review-2026-11-10.md) (docs-readability 1).

**E11-S82** · Self-hoster · could · M · built

As a self-hoster on a Mac, I want either working background running, stop, restart, update and backups, or docs that say plainly what macOS lacks, so that nothing tells me my backups run when they don't.

- Given macOS, when `python -m decklab.smoke` runs, then the nightly backup step reports WARN (no scheduler: add a launchd or cron job for `python -m decklab.db nightly`) unless `ops.backup_run` shows a recent nightly; `schedule status` doesn't exit 0 as if all were well.
- Given macOS, then `homenet stop`, `start` and `restart` work (SIGTERM to the recorded pid; `launchctl kickstart -k` for a launchd job), or `update` skips them with a note and SELF-HOSTING.md gives a manual update; `scripts/decklab` runs the server in the foreground there; `homenet status` and the smoke test name no Windows checks or commands that fail.
- Given Homebrew's PostgreSQL, then setup works or says how: the superuser is configurable or the docs give `createuser -s postgres`, and the hints name `brew services`, not `systemctl`.
- Given a LaunchAgent wanted, then SELF-HOSTING.md ships a plist (PATH including Homebrew, KeepAlive, RunAtLoad) and a calendar job for `nightly`, or `schedule preview-launchd` prints them.
- Given a JDK in `/Library/Java/JavaVirtualMachines` or Homebrew, then Forge's Java discovery finds it.

Gap: on darwin `schedule status` exits 0, so the smoke test reports the nightly backup installed and working when nothing is scheduled; `homenet stop/start/restart` fail, so `update` fails; `decklab/db/conn.py` hard-codes `postgres` as the superuser; macOS gets one line each for launchd and cron. Needs Matt's decision: support macOS properly, or narrow the docs to terminal-only (the false backup PASS is fixed either way). From the [first-run review of 2026-11-10](first-run-review-2026-11-10.md) (linux-mac 0 to 4, 7, 8).

First slice: an unsupported result from `schedule status` off Windows and Linux in `decklab/db/schedule.py` and `decklab/db/__main__.py`, and a WARN in `decklab/smoke.py`'s schedule finding, with tests.

Built (2026-11-11): foreground/manual macOS is the documented built-in mode. Unsupported service/update actions give macOS instructions before native commands or fetches; schedule status exits nonzero. Smoke uses only a recent successful whole-nightly receipt for retrospective evidence, and never claims a future timer was checked. Migration 0023 adds those whole-run receipts without changing existing step exits. Homebrew/Postgres.app hints, two editable operator-managed LaunchAgent examples and Apple Silicon/Intel/system JDK discovery are included. Fixture validation covers unsupported/no-native behavior, wrapper routing, receipt age/result and fake JDK layouts; plist examples parse. No actual Mac scheduling/install or live backup was performed.

**E11-S83** · Self-hoster · could · M · built

As a newcomer opening Deck Lab for the first time, I want the page to explain its own words and offer only what fits my install, so that I can import my cards and make a first deck without reading the reference.

- Given one home player, then Played by isn't offered (or offers only the players the profiles have), and the raw word "wife" never shows; config.json accepts neutral aliases for `plays_as` (such as `first`/`second`) stored as today's values, and the docs say what `either` on a profile means and that two home players are the limit.
- Given the Status choice and the Planned/Play-now switch, then each has a one-line hint, and a short "What these words mean" page (Idea, Building, Built, Planned, Play-now, owned vs needed, Tables out of date) is linked from About.
- Given Import on the Collection page, then a plain "4 Lightning Bolt" or "4 Lightning Bolt (SET) 123" list is accepted (the deck parser already reads them) or the field says CSV only; each app's export location is named, with a blank template to download.
- Given an empty collection, then the Collection page offers the library's start box (Import, Add a precon, Scan, Add one card), not only Add card.
- Given card data still unavailable, then an admin sees the command and log path; a member the plain message.
- Given Forge not installed (rather than broken), then the page says simulations are optional and where to install them.
- Given exactly one home profile, then the chooser is skipped or offers "Remember me on this device" on itself (needs Matt's decision: the chooser on every visit is deliberate for shared devices).

Gap: `decklab/web/editor.js` always offers user, wife and either; the Status and list words have no hints in the page; collection import reads CSV only though the field says .txt; the empty Collection offers only Add card. E11-S52's setup page is separate. From the [first-run review of 2026-11-10](first-run-review-2026-11-10.md) (first-run-ui 3 to 9, database-and-config 6, docs-readability 9).

First slice: Played by offering only the players the profiles have, never a raw key, in `decklab/web/editor.js` and `decklab/web/app.js`, with one-line hints under Status and beside the Planned/Play-now switch.

Built (2026-11-11): Played by offers only configured home slots (and the shared option when applicable), retaining member restrictions and all player/kit draft gates; old absent slots display neutral words. Profile first/second aliases normalize to existing record values without rewriting config. Status/list hints and a static About-linked glossary explain the terms. Import now explicitly requires collection CSV/printing-tagged text, explains that a bare name list needs printing details, names each supported app's export location and supplies a blank CSV template without guessing owned printings. Empty Collection offers Import, precon, Scan and Add one card only to its current editor. Card-data recovery commands/log location are named-admin-only; a missing Forge install is informational/optional and broken installations keep their diagnostic.93 focused checks and46 overlapping web/version/observability checks pass; six strict synthetic phone captures completed cleanly and were inspected. No live config, cards, import, download, Forge or device acceptance was used.

**E11-S84** · Self-hoster · should · S · built

As a self-hoster keeping Deck Lab up to date, I want updates and release installs to leave my settings alone and to tell me when there's something to update to, so that a copy of my config isn't left where git can pick it up and a release install isn't refused a restart.

- Given `python -m decklab.update` copies config.json before a Forge update, then the copy is gitignored or kept under `decklab/data/`, so `git add .` can't pick up emails and tunnel settings.
- Given an unzipped release with its required config.json, then `build` doesn't count it as changed since the release, Settings' Restart is offered, and a test unzips a release, writes a config and expects it clean.
- Given `update` run in a release install, then it says to use the release update steps, not a raw git error.
- Given `decklab/simulation.json`, then an example ships and a local file is gitignored (or a local overlay), so editing it never blocks `update`.
- Given a git checkout, then self-hosters get a stable channel (tagged releases or a branch `update` follows), a short changelog, and a "N updates available" line (needs Matt's decision on the channel).

Built 2026-11-10: update's `config.json.before-forge-update` copy is gitignored. A release's local config is excluded only from the shipped-file comparison: adding or editing it leaves the release clean, while changes and removal still require restarting the running server. The updater recognizes a release before checking Python or running git and points to SELF-HOSTING.md's release update instructions. Tests unpack a release and configure it, retain code-change detection and exercise config edits/removal and the early update refusal (`test_release`, `test_build`, `test_update`).

Also built 2026-11-10: `simulation.example.json` ships neutral defaults, and optional gitignored `simulation.local.json` replaces the whole tracked simulation document for pilots and field edits. Both readers select it, the pilot cache notices creation/change/removal, and an unreadable override does not restore shipped choices. No existing file is rewritten; README explains copying existing customizations and moving local settings to another install. Fixture checks preserve default/adopted pilots, field membership and privacy.

Decided (Matt, 2026-11-13): version tags on main are the stable channel; a checkout follows main by default. Built (2026-11-13): `python -m decklab.update --channel release` (or config.json's `"update": {"channel": "release"}`; the flag wins) fetches tags without forcing and fast-forwards the branch only to the newest stable `vX.Y.Z` tag on its upstream (`lib/update_channel.py`): never a commit between tags, a pre-release or an older release, and a malformed channel is refused before fetching; every earlier safety check still runs. A home admin's Settings, About shows a git checkout's waiting updates (commits on its named upstream, or newer releases with the newest named), counted from git's last fetch with that fetch's household date, never fetching; an unreadable config.json says the channel is unknown. `release.yml` drafts the release notes with `scripts/release_notes.py` (the HISTORY.md entries since the previous version tag). Tests: `test_update_channel` (fake git and a real local clone), `test_release_notes`, `test_settings_restart_ui`, `test_server_restart`. Not yet exercised: a real release-channel update and a real release run (no release yet, E11-S49); E11-S51 owns the release updater.

**E11-S85** · Matt · should · M · built

As Matt, running Deck Lab on a headless spare PC, I want to be told when the Scryfall card data or the exchange rate has quietly stopped refreshing, and later every downloaded source in one place, so that name checks, prices, Game Changers and new precons don't go weeks out of date while every page looks fine.

- Given card data or an exchange rate older than its limit (derived from the existing update interval, so a day or two of retries doesn't trip it), then the admin's status footer, `homenet status` and the nightly's alerts say so in one fixed sentence naming `python -m decklab.lib.cards update`, quoting no raw error.
- Given an unknown or malformed date, then the warning says the age is unknown.
- Given MTGJSON, EDHREC, rulings, Commander Spellbook and the gauntlet catalogue, then a later Data sources panel shows each one's last good fetch and last failure.

Built (2026-11-12): `decklab/lib/card_freshness.py` is a pure judge of two dates read from disk, the Scryfall data the index was built from and the day the exchange rate was last fetched, with limits from the existing intervals plus two days of retries (card data 11 days, the rate 3). An unknown, malformed or future date has an unknown age and counts as not refreshing. The warning is one fixed sentence naming `python -m decklab.lib.cards update`, quoting no error or path, and `cards update` now refreshes the rate too. It shows in a named admin's `/api/status` (`cards.freshness`, the warning box's "Card data"), as a Card data line in `homenet status` on Windows and Linux, and as the nightly's `card data` heartbeat step, which never fails the night. `server_run.UPDATE_EVERY` comes from `card_freshness.CHECK_EVERY`, and the date parser moved here from `stats/commander.py`. `decklab/lib/source_health.py` keeps each download's last good fetch and last failure in `decklab/data/sources.json` (Scryfall's bulk files, the rate, rulings, Commander Spellbook, MTGJSON, EDHREC, the gauntlet build), served to admins by `GET /api/settings/data-sources` and shown in Settings' Data sources panel on **Show data sources**. Tests: `test_card_freshness`, `test_source_health`, `test_settings_data_sources_ui`. No live fetch or nightly was run.

**E11-S86** · Matt · should · S · built

As Matt, leaving Deck Lab running on the spare PC for months, I want status and the nightly to warn before the disk fills up and to show what is using the space, so that a full disk doesn't silently break backups, Forge results and the card update.

- Given the data folders, then `python -m decklab.db status` and `homenet status` show free space and each folder's size under fixed labels (backups, Forge results, gauntlet, shops, card data), never an absolute path.
- Given free space under the threshold, then they warn.
- Given a folder that can't be read or whose walk is cut short, then its size is unknown, never zero; two folders on one disk count the disk once.

Built (2026-11-12): `python -m decklab.db status`, `homenet status` (Windows and Linux) and the nightly's log show each disk's free space once, however many folders are on it, and the sizes of the backups, Forge results, gauntlet, shops and card data folders under those fixed labels, never a path. A disk below config.json's `disk_space.warn_below_gb` (default 10 GB) warns, and the nightly sends a `disk space` heartbeat step that never fails the night. A folder that can't be read, or whose walk hits its file or time limit, is unknown, never zero, and `db status` prints the disk lines even when the database can't be reached.

**E11-S87** · Matt · should · M · built

As Matt, relying on the nightly backups, I want the nightly to warn when the collection, decks, token cards, orders, wishlists or accessories shrank sharply since the previous good dump, so that a mistaken bulk removal or bad import is noticed while the daily dumps from before it still exist.

- Given a good nightly dump, when a watched table has fallen by more than the threshold since the previous dump with counts, then `db status` and the nightly's alerts say which table, from what count to what, and the earlier dump's date.
- Given the warning, then it gives whole-table counts only, never a space's or a row's contents.
- Given a watched table missing from either dump, then it says the table couldn't be compared.

Built (2026-11-12), off by default: `decklab/db/shrink.py` compares each watched table's whole-table count (collection_card, deck, token_card, purchase_order, wishlist_entry, accessory) in the newest good dump with the newest good dump at least 20 hours older, chosen by time so a manual or pre-update backup in between doesn't hide a loss. A table that shrank by more than 25% and at least 5 rows (`shrink_warn_percent` and `shrink_warn_rows` change them) gets a WARNING line in `db status` and db.log, and the nightly's `shrink` heartbeat step is sent as failed without failing the night. A table missing from either dump is reported as couldn't be compared. None of this runs until config.json's `database.shrink_warn` is true. Decided (Matt, 2026-11-13): the watched tables and thresholds as proposed, and the heartbeat carries the table and its counts. Built (2026-11-13): a shrink's heartbeat message names each shrunk table with its from and to counts and the earlier dump's date (whole-table counts only, bounded), still a warning that never fails the night (`test_db_shrink`).

Enabled and checked on the live Linux server (2026-11-18, authorised through
HomeOps): `database.shrink_warn` is true, with the agreed thresholds unchanged.
The production `nightly._shrink_check()` compared the actual successful dumps
of 2026-11-17 and 2026-11-18 and returned `(True, None)`; `db.log` recorded that
no watched table shrank sharply and `db status` was clean. This was the real
read-only comparison step, not a newly completed scheduled nightly run. The
private configuration and its pre-change backup remain mode 0600.

**E11-S88** · Matt · could · S · built

As Matt, whose members reach Deck Lab only through the Cloudflare Tunnel, I want `homenet status` and the smoke test to show the installed cloudflared version and warn when it's old, so that the tunnel doesn't stop when Cloudflare drops an old client that never updates itself.

- Given a configured tunnel and cloudflared found, then `homenet status` shows its version, and warns (the smoke test notes, never fails) when it's older than the limit, with the platform's upgrade command.
- Given output that can't be read, a timeout or no tunnel, then the line says unknown or isn't shown.
- Given the age limit, then it's a dated reviewed fact in `lib/stats/reviewed.py`, looked up from Cloudflare's current support policy, never remembered.

Built (2026-11-12): `decklab/lib/tunnel.py` asks the installed cloudflared for its version (`--version`, 10-second timeout) and judges its age from the build date (or the first of its version month without one) against `SUPPORT_DAYS` = 365, Cloudflare's "within one year of the most recent release". `homenet status` shows a Tunnel version line and, for an old version, warns with the platform's upgrade command (winget, apt, snap, brew or the GitHub release); the smoke test notes the version and never fails for it. Unreadable output, a timeout or no tunnel shows as unknown or adds no line. The limit is a dated reviewed fact (`cloudflared-support` in `lib/stats/reviewed.py`). Decided (Matt, 2026-11-13): the 365-day limit is confirmed. The check with a real cloudflared on the server PCs is part of E11-S58's server checks.

**E11-S89** · Matt · should · M · built

As Matt running Deck Lab and its tests, I want reading the profile list to stop re-checking every folder above config.json for links several times per call, so that pages listing decks answer faster and the Windows fixture suite stops spending a third of its time in those checks.

- Given one `read_settings()`, then each guarded path (the config file, the control folder and `pending.json`) is checked for links once, not about six times.
- Given a pending profile edit appearing during the read, then it's still refused as now; given a linked control or data folder, it's still refused.

Built (2026-11-12): `read_settings()` checks the config file, the control folder, `pending.json` and every folder above them for links once per call (`_guarded_pending()`, no cache across calls), down from about six times. It still looks for the pending journal before and after `config.load()`, and still refuses a linked or junctioned config, control or data folder. The journal's path is spelt once (`_control_path`, `_journal_path`, `JOURNAL_NAME`, `journal_file()`), so reads and `require_ready()` check the same file. Tests: `decklab/tests/test_profile_config_reads.py`.

**E11-S90** · Matt · should · M · built

As a home player opening the Game log or Build decks, I want Deck Lab to read each deck once per request, so that these pages don't slow down with the square of the library's size.

- Given one request, then each deck's text is parsed at most once, however many lookups it makes.
- Given a returned deck summary, then changing it changes no other caller's copy; given a write, the next read sees it.

Built (2026-11-12): the deck library is read once per inventory snapshot (`decklab/lib/decks/library_cache.py`): its parses, summaries, product decks and Beginner Box pairings are kept on the snapshot object, so each deck's text is parsed at most once per request across `find_summary`, `list_decks`, `load_deck`, the Game log's record lookups and Build decks (`GET /api/assembly` and its preview, usual opponents, packing, stand-ins, sections and completion, through `decks.parsed_stored`). Every caller gets its own copy, and a write's new snapshot is read afresh. Write paths still parse on their own, by design. Tests: `decklab/tests/test_deck_library_cache.py` (parse counts, copies, writes, growth linear in the library).

**E11-S91** · Matt · should · S · built

As Matt merging pull requests that must pass `tests`, I want the fixture suite free of timing races, so that a green change isn't blocked or re-run because a test checked a server thread before it finished.

- Given `test_member_self_service`'s download test, then it waits, with a deadline, for the server thread to close the stream before asserting it.
- Given `test_server`'s one-log-line-per-request test, then it counts only the lines of its own requests, not a previous test's late line.

Built (2026-11-12): `test_member_self_service`'s download test waits, with a deadline, for its stream to close. `test_server`'s log tests count only their own lines: each request carries its own probe, found by `own_log_lines(before, probe, count)` with a deadline, never by position, and the Content-Length test waits for its own two lines before checking for a traceback. Repeated runs of both modules pass.

**E11-S92** · Matt · could · S · built

As Matt running `python -m decklab.lib.stats` or `goldfish` at the PC, I want a missing deck or Play-now list, a pairing's `--owned` or an unreachable database to end in one sentence with the documented exit code, and the `--all` table to show the same Commander mulligan figure as the page.

- Given a deck that can't be found or read, then `stats` and `goldfish` print one line and exit 1 (in `--all`, skip that deck with a note); given an unreachable database, exit 2; `tokens` does the same for the database.
- Given a Commander deck in `goldfish --all`, then its mulligan column shows "kept fewer than 7", the page's figure, and 60-card decks keep today's rate.

Built (2026-11-12): `decklab/lib/stats/__init__.py` and `goldfish/cli.py` catch a missing or unreadable deck, a missing Play-now list and a pairing's `--owned` (one line, exit 1; `--all` skips the deck with a note on stderr), and an unreachable database (exit 2), as does `decklab/lib/tokens`. goldfish's headline gains `kept_fewer_than_7` beside the unchanged `mulligan_rate`, and the `--all` table's mull% uses it for setups with a free first mulligan, as the page does. Tests: `decklab/tests/test_deck_cli_errors.py` (23).

<a id="e11-s93"></a>

**E11-S93** · Self-hoster · should · S · built

As a self-hoster whose database starts after Deck Lab, I want my configured profiles to become available when PostgreSQL comes up, so I can use the app without a manual sync or restart.

- Given the background server starts while PostgreSQL is unreachable, when a later health check first finds it ready, then the server runs the existing profile sync against the current configuration. Subsequent healthy checks do not repeat a successful sync.
- Given a foreground server or shutdown before recovery, then no deferred sync starts. An ordinary sync refusal or failure still gives the operator its existing diagnostic.

Built (2026-11-20): the background server runs the existing profile sync against the current configuration on the first usable PostgreSQL check. The periodic checker can supply that result after a startup outage. Foreground runs and shutdown before recovery skip the sync. A sync refusal retains its server-log diagnostic. `test_server_lifecycle.py` covers repeated healthy checks, refusal, stopping before recovery, and recovery through the real checker thread with a mock database.
