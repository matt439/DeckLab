# Deck Lab: design model

A formal, user-centred design model of Deck Lab, first written on 2026-10-13: who it's for, what they're trying to do, what each of them needs, and how much of that is built.

- **Written:** 2026-10-13
- **Earlier coverage reviews.** A first-run review on 2026-11-10 ([first-run-review-2026-11-10.md](first-run-review-2026-11-10.md)) added seven self-hoster stories, E11-S78 to E11-S84, for a newcomer's install and first use. A product review on 2026-11-10 compared Deck Lab with similar tools, checked each proposal against the code and the backlog, and added 53 missing stories for the parts no story covered in [stories.md](stories.md); Pokémon and Build decks for a member's space were proposed too and left out, as recorded non-goals. Before that, the full code recheck was 2026-10-19. Targeted reviews on 2026-10-28 added five feature and eight maintenance stories and corrected stale E1-S12 and E7-S18 summaries; the counts below were recounted from all story headers. E11-S44 was added later for the fixture-only test entry point. An expansion review on 2026-10-31 added twelve missing stories for work no story covered (see the October [reserve review](gap-analysis.md#ready-reserve)). A review of the personas and stories against the code on 2026-11-04 found no built story the code fails, recounted every table, cut stale Gap lines, and added the self-hoster persona and the stories E11-S59 and E11-S60 for built work no story covered. The maintenance evidence and split boundaries are in [SOURCE_AUDIT.md](../SOURCE_AUDIT.md#maintenance-backlog). Private by default and guarded member departure are built and live since migrations 0012 and 0013 were applied on 2026-10-19. Physical-device acceptance remains E2-S22.
- **Covers:** Deck Lab, the home-network and decklab.example.com deck page, and the `python -m decklab.db` commands Claude Code works through. Magic only.
- **Doesn't replace:** [TODO.md](../../TODO.md) (the open-work index and NOW order), [PLAN.md](../PLAN.md) (the details of non-story work), [HISTORY.md](../HISTORY.md) (what shipped), [UI-KIT.md](../UI-KIT.md) and [UI-REVIEW.md](../UI-REVIEW.md) (the page's pieces and the redesign's reasons).

## The files

| File | What's in it |
|---|---|
| README.md | This page: the method, the index, how to keep it up to date |
| [Public adoption investigation](public-adoption-investigation-2026-12-16.md) | December 16 investigation into making Deck Lab broadly useful and adoptable, plus the December 17 three-product split (**Deck Lab Home**, lean `127.0.0.1` **Deck Lab**, and zero-PC PWA **Deck Lab Scanner** spike), measured binary breakdown, and roadmap. |
| [Feature inventory](feature-inventory.md) | What people can do in Deck Lab, where to find each feature, who sees it, and which tools run only on the server PC. |
| [Scan system flow](scan-system-flow.md) | Live capture and queued recognition, partial detections and confirmation prompts, and where Add and audits save their results. |
| [Scanner robustness investigation](scanner-robustness-investigation.md) | Independent physical-photo results, a collector-line reader comparison and the next experiments for first-pass accuracy and verified copies per hour. |
| [Percept UI review](percept-ui-review-2026-12-03.md) | December 3 assessment of the 18 ranked workflows, the intermittent purchase queue focus loss and candidate design comparisons. |
| [Product simplification plan](product-simplification.md) | The target Collection, Decks and Shopping workflows, features to retire, implementation order and completion checks. |
| [personas.md](personas.md) | Who Deck Lab is for (and isn't), each with goals, facts, assumptions and a critique |
| [journeys.md](journeys.md) | Scenarios and a journey map for each epic, step by step, with the pain points |
| [Building decks with a partially recorded collection](playing-with-a-partial-collection.md) | Adoption hypothesis, the private upgrade checklist (E5-S43), and other ideas for reducing physical collection upkeep |
| [stories.md](stories.md) | The user stories, by epic, each with acceptance criteria, a priority and a status |
| [visual-design.md](visual-design.md) | The look Deck Lab is moving to (Matt's pick of 2026-10-24, "P1": casual on the phone, a lab on the desktop): tokens, the density switch, components, per-page notes, open questions and the rollout slices of E11-S30 |
| [Deck Lab on a phone](phone-visual-review-2026-11-30.md) | November 30 design review, implemented screens and fixture measurements for Deck Cards, Shopping, packing, simulations and real games. Includes the household phone walkthrough. |
| [What should stand out in Deck Lab](information-hierarchy-2026-11-30.md) | Paired phone studies for Popular decks and Combined shortages, the implemented changes across Deck Lab, and the fixture and household checks. |
| [rendered-ui-review-2026-11-07.md](rendered-ui-review-2026-11-07.md) | Rendered review of 2026-11-07: four reproduced findings, synthetic screenshot/API evidence, receipt observations, explicit coverage limits and the pending continuation |
| [rendered-ui-review-2026-11-07-pass2.md](rendered-ui-review-2026-11-07-pass2.md) | Follow-up rendered review: member/editor/Testing findings, native and headless evidence, exact responsive measurements and remaining acceptance limits |
| [Headless UI review](../ui_review/README.md) | Repeatable guarded fixture, headless capture matrix, editor qualification, setup and cleanup commands; no desktop input |
| [gap-analysis.md](gap-analysis.md) | What's built, partial and missing for each persona, and a roadmap from it |
| [privacy-by-default.md](privacy-by-default.md) | Private-by-default ownership and the read-only Public audience, including home-network visitors. Covers the switches, each surface, Forge and the phased stories E10-S28 to E10-S36. See [member-template.md](member-template.md) for E10-S37 to E10-S43. |
| [member-template.md](member-template.md) | Matt's accepted member decisions of 2026-10-18 and, in §4, what shipped and in what order; all of it is built and live since 2026-10-19 except per-deck public (E10-S41, deferred). User5's invite was sent on 2026-10-18 |
| [storage-setting.md](storage-setting.md) | E8-S25's first slice (2026-11-05): every place that assumes the household's 4-row storage box or its colour-and-type order, the proposed per-space storage setting (containers, sections, ordering rules, who edits it, defaults, the Collection page's Storage setup…), its build order and the questions for Matt |
| [more-menus-review.md](more-menus-review.md) | E11-S61's review of 2026-11-05: every More menu's items at each width, what each opens, its other ways in, and a keep, move or remove recommendation for Matt to decide |
| [first-run-review-2026-11-10.md](first-run-review-2026-11-10.md) | A review of installing and using Deck Lab as a newcomer (2026-11-10): the verdict, the first-run path step by step, ranked issues and all 76 verified findings, owned by E11-S78 to E11-S84 |
| [user-testing-user2.md](user-testing-user2.md) | The prepared session checklist for E11-S28: the opening script, preparation and cleanup, goal-based tasks with success conditions, observation rules, the notes table, closing questions and the privacy rules for the notes |

## The method

1. **Evidence first.** Each epic started from what Deck Lab really does: the code (`decklab/web/`, `decklab/lib/api/`, `decklab/lib/inventory/`, `decklab/lib/permissions.py` and the rest), [PLAN.md](../PLAN.md), [HISTORY.md](../HISTORY.md), the UI documents, CLAUDE.md and the deck list. Nothing was taken from memory where a file could say it.
2. **Goal-directed personas.** Each persona has end goals, experience goals and life goals, the tasks and devices they use, and their frustrations. Every claim is marked as a **fact** (from the repo or what the user has said) or an **assumption** (a guess to check with the person). Each persona was then critiqued through three lenses: is it true to the evidence, is it respectful and private enough for the members who may read it, and is it specific enough to decide a design question with (and does the set leave anyone out).
3. **Scenarios.** Short, concrete stories of a persona using Deck Lab for a real job ("User1 picks a deck to play tonight on a phone").
4. **Journey maps, one per epic.** The steps, the page or command at each step, what the persona thinks and feels, and where it goes wrong.
5. **User stories.** "As a <persona>, I want <goal>, so that <reason>", each with Given/When/Then acceptance criteria that can be checked against the page or a command.
6. **Priorities and statuses.** Each story has a MoSCoW priority (must, should, could, won't) for its persona, and a status: **built**, **partial**, **missing** or **not wanted**. Every status was then checked adversarially against the code: a second pass tried to prove each "built" wrong and each "missing" already there, and changed the status where it could.
7. **A completeness critic.** A last pass looked for journeys with no stories, personas with no stories, and parts of Deck Lab no story covers, and filled the gaps.
8. **Gap analysis and roadmap.** The must and should stories that aren't built, by persona, ranked into a roadmap and compared with PLAN.md's "Still to do".

## The personas

Details in [personas.md](personas.md).

| Id | Persona | Kind |
|---|---|---|
| `matt` | Matt, the deck builder and buyer | Primary |
| `user1` | User1, the themed-deck player | Primary (for the phone surfaces: deck page, library, Wishlist, Packing plan) |
| `user5` | User5 (`user5`), the member: the first real member, whose setup is the template for every member | Secondary |
| `space-members` | User2, User3 and User4, the person-space members, on the same terms as User5 | Secondary |
| `commander-table` | The Commander-night table at a local game store | Supplementary (served, never uses Deck Lab) |
| `self-hoster` | The self-hoster: someone outside the household running their own Deck Lab | Secondary (added 2026-11-04) |
| `claude-code` | Claude Code, the command-line operator | Non-human actor |
| `anti-collector` | The value collector | Anti-persona |
| `anti-grinder` | The tournament grinder | Anti-persona |
| `anti-stranger` | The stranger on the internet | Anti-persona |

Matt also keeps Deck Lab running as the household's admin; those operator duties are noted separately in his persona and covered by E11.

## The epics

Each epic has a journey in [journeys.md](journeys.md) and its stories in [stories.md](stories.md).

| Epic | Title | What it covers | Built | Partial | Missing | Not wanted |
|---|---|---|---|---|---|---|
| E1 | Find, plan and choose decks | The library (`#/library`), deck ideas, cover pictures, the decklist, guide and availability on Cards, choosing what to play | 18 | 0 | 0 | 3 |
| E2 | Build and edit a deck | New deck, the editor and the phone Quick edit, the saved list, proposed edits, live availability, archived lists and history, `deck pull/push/new` | 23 | 2 | 0 | 4 |
| E3 | Test a deck | Analysis, opening consistency, Forge duels and four-player pods, paired change tests, XMage cross-checks and simulation permissions | 34 | 3 | 0 | 9 |
| E4 | Get ready, play and learn | The packing plan (`#/assembly`), tokens to grab, How to play and printed play sheets | 13 | 0 | 0 | 18 |
| E5 | Decide what to buy | Review and copy the cards needed for one or more decks in the collector’s space, check copies at home, keep private wishlists and checklists, and manage the household purchase queue | 29 | 1 | 1 | 12 |
| E6 | Record orders and receive cards | `order add\|edit\|checks\|split\|cancel`, products, on the way, Receive delivery (`#/receipt`), follow-ups, keeping a product intact | 23 | 0 | 0 | 3 |
| E7 | Keep the collection accurate | The Collection page (`#/collection`), imports and Add a precon, `collection merge`, Tokens (`#/tokens`), removals, current availability, `db check` | 33 | 1 | 0 | 4 |
| E8 | Sleeves, boxes and storage | Sleeves & boxes (`#/accessories`), Sleeves and Deck box lines, the Choose… picker, kit warnings, put-back steps, the storage box | 20 | 0 | 0 | 4 |
| E9 | Commander nights | Commander rules and the minimum bracket, multiplayer opening consistency, Forge's four-player pods, getting ready for the social Commander night | 29 | 1 | 0 | 5 |
| E10 | Members, access and privacy | Roles and spaces, the read and write rules, "Who are you?", decklab.example.com behind Cloudflare Access, Activity (`#/activity`), Visits on Settings, private by default | 32 | 1 | 1 | 4 |
| E11 | Run and trust the system | The server and tunnel, database maintenance, audit trail, typed commands, Forge upkeep, Settings, Safari regressions, visual design and code hygiene | 69 | 10 | 4 | 5 |

## Headline counts

- **10 personas:** two primary, three secondary (User5, the space members and the self-hoster), one supplementary, one non-human actor and three anti-personas.
- **11 epics, 419 stories:** 323 built, 19 partial, 6 missing and 71 not wanted (generated, with the epic rows above, from the story headers by `python scripts/audit_stories.py --write`; the lint workflow checks them).
- **Must and should stories, 2026-12-01.** Matt has 129 built and 4 partial. User1 has 26 built, 1 partial and 1 missing. The space members have 7 built and 1 partial. The self-hoster has 5 built, Claude Code 24, User5 4 and the Commander table 1. [Coverage by persona](gap-analysis.md#coverage-per-persona)

The 2026-11-20 audit checked the remaining work against its owners and the implementation. It identified 12 coding tasks that can start with fixtures, including a correction to testing a deck change against popular decks. The redesign still needs household device acceptance. The current work order and the remaining checks are in [TODO.md](../../TODO.md#now).

## Decisions

Matt answered the model's open questions on 2026-10-13, and accepted the member template's decisions A to K on 2026-10-18. The answers are listed, question and answer, under [Answered 2026-10-13](personas.md#answered-2026-10-13) and [Answered 2026-10-18](personas.md#answered-2026-10-18) in personas.md; each story a decision still shapes has a **Decided (Matt, date)** line in [stories.md](stories.md), and the counts above include them. The questions still open are at the end of [personas.md](personas.md#open-questions-to-validate-with-matt).

## Using and keeping it up to date

- **When a feature ships,** change its stories' status in [stories.md](stories.md) (missing to partial or built), replace the story's **Now** line (at most three lines, dated, linking its [HISTORY.md](../HISTORY.md) entry) and its **Evidence** (the files and the functions, routes or tests that meet the criteria, never line numbers), and cut its **Gap** to what's still unmet, or remove it. The story's history belongs in HISTORY.md and git, not in the story. Update the summary counts in stories.md, the epic counts here and the persona counts in [gap-analysis.md](gap-analysis.md).
- **A new request starts as a story** under a persona: "As <persona>, I want…, so that…", with Given/When/Then criteria, a priority, a size, the status `missing` and a **Gap** line. A decision that the criteria don't show goes in a **Decided (Matt, date)** line. Ids are never reused: a merged or dropped story leaves its number unused, and a split takes new numbers. If no persona fits, say so: either it's for a persona not yet written, or it's for an anti-persona and probably not wanted.
- **[TODO.md](../../TODO.md) is the index of open work,** in the order NOW gives; its rows use story ids (such as `E7-S03`) and point here for the detail. PLAN.md keeps the details of non-story work (Forge, the database move). This folder doesn't schedule work.
- **When a story ships,** flip its status here and delete its TODO.md row in the same commit.
- **HISTORY.md records what shipped,** as now. A dated line there is the evidence a story's status change points to.
- **Assumptions are to be checked.** When User1 or another member confirms or corrects something marked as an assumption in [personas.md](personas.md), change it to a fact (with the date) or fix it, and recheck the stories that rest on it.
- **Recheck statuses against the code,** not against this folder, before using them to decide anything. The statuses were last rechecked against the code in full on 2026-10-19; the 2026-11-04 review checked every partial and missing story and the stories built since 2026-10-27.

## Out of scope

- **Pokémon.** The Pokémon side is a CSV inventory of full-art singles (`pokemon/`), not part of Deck Lab.
- **MTG Arena** and any digital play. Deck Lab is for physical cards.
- **Budgets and spending.** No spending totals, prices paid or collection value, by the household's decision. Estimated prices to buy missing cards are in scope; what was paid isn't.
- **Format legality on casual decks,** ban lists and rotation for 60-card play (the tournament grinder anti-persona). Commander's ban list and brackets are in scope.
- **An open-internet site.** Remote access always requires sign-in. See the [Public audience rule](privacy-by-default.md#the-rule) for access on the home network.
