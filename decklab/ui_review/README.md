# Headless UI review

Run the rendered review against disposable synthetic data, without moving the
mouse, sending desktop keystrokes or opening a visible browser window. The
command owns its fixture and browser processes and checks their cleanup.

This is development tooling. It never starts Deck Lab's normal server, connects
to the household database, reads the private configuration or runs Forge.

## Setup once

Requirements: the project's Python, Node.js 20.19+ (20.x), 22.13+ (22.x), or 24+
with npm, and an installed
Chrome, Chromium or Edge executable. Chrome on the development PC is detected
automatically; `--browser` can name another compatible executable. No browser
download or global npm install is performed.

From the repository root:

```powershell
python scripts/ui_review.py --setup
```

This explicitly runs `npm ci --ignore-scripts` in this folder, installing the
lockfile's `playwright-core` 1.65.0, Acorn 8.19.0 and eslint-scope 9.1.2 under
the gitignored `node_modules/`. The parser/scope tools also power fixture checks
for undefined JavaScript calls and the global sheet-closer inventory. It checks
the prerequisites and exits without starting a fixture or browser. Normal review
runs never install or update dependencies.

For fixture tests alone, no browser is needed: run
`npm ci --ignore-scripts --prefix decklab/ui_review` before
`python scripts/test_fixtures.py` when Node is available. The fixture CI jobs do
this explicitly; production Deck Lab still has no npm dependency or build step.

## Repeat a review

```powershell
python scripts/ui_review.py
```

The default runs the 44-case capture matrix followed by the editor interaction
qualification. The fixture is fresh for each invocation; the editor suite does
not depend on a draft or browser left behind by an earlier review.

Output goes to a new timestamped folder under `decklab/data/ui-review/`, which is
gitignored. The command prints its location. Inspect `README.md`, `run.json` and
the `capture/` and `editor/` subfolders there. Each suite retains screenshots,
source/runtime provenance, DOM measurements, request classifications and actual
browser cleanup flags. A screenshot being captured is not an automatic visual
or accessibility pass.

Useful variations:

```powershell
python scripts/ui_review.py --suite ui-priorities
python scripts/ui_review.py --check
python scripts/ui_review.py --smoke
python scripts/ui_review.py --suite capture
python scripts/ui_review.py --suite editor
python scripts/ui_review.py --suite composition
python scripts/ui_review.py --suite variant-layout
python scripts/ui_review.py --suite shell-layout
python scripts/ui_review.py --suite task-layout
python scripts/ui_review.py --suite receipt-layout
python scripts/ui_review.py --suite families --strict-console
python scripts/ui_review.py --suite collection-undo --strict-console
python scripts/ui_review.py --suite shopping-navigation
python scripts/ui_review.py --suite shopping-queue-cards
python scripts/ui_review.py --suite zoom
python scripts/ui_review.py --suite crosscheck --strict-console
python scripts/ui_review.py --suite queue-workload --strict-console
python scripts/ui_review.py --suite forge-pods --strict-console
python scripts/ui_review.py --suite assembly-counters --strict-console
python scripts/ui_review.py --suite packing-checklist --strict-console
python scripts/ui_review.py --suite buying-list --strict-console
python scripts/ui_review.py --suite draft-recovery --strict-console
python scripts/ui_review.py --suite wishlist-checks --strict-console
python scripts/ui_review.py --suite deck-evaluation --strict-console
python scripts/ui_review.py --suite precon-ideas --strict-console
python scripts/ui_review.py --suite precon-bonus
python scripts/ui_review.py --suite first-use --strict-console
python scripts/ui_review.py --suite card-viewer-details --strict-console
python scripts/ui_review.py --suite deck-cuts --strict-console
python scripts/ui_review.py --suite phone-workflows --strict-console
python scripts/ui_review.py --suite hierarchy-simulation --strict-console
python scripts/ui_review.py --suite hierarchy-forms-cards --strict-console
python scripts/ui_review.py --suite hierarchy-secondary --strict-console
python scripts/ui_review.py --smoke --suite capture --strict-console
python scripts/ui_review.py --output C:/Temp/decklab-ui-review-01
python scripts/ui_review.py --browser "C:/Program Files/Google/Chrome/Application/chrome.exe"
```

The `draft-recovery` suite uses two synthetic home profiles in the same browser to check Help’s
downloads of saved-list, new-deck and device-only drafts and each former owner’s private accessory notes after the one-collector conversion.
It also retries the game-history download after one invalid reply. A household collector and a participant in a separate collection download from the disposable state store, with different results and redacted notes or opponent lists according to access.

The standalone `wishlist-checks` suite saves an addition and edits notes in a disposable private list. It withholds an edit's confirmation, verifies the current entry after one write, and opens the other profile in the same browser to check isolation. Its write allowlist applies only to the two fixture wishlists. The capture suite's imported Wishlist checks remain read-only.

The `first-use` suite checks Help, empty Collection, and intake guidance across phone, tablet and desktop layouts. Its phone-width scan case opens the camera from Scan in Add mode, checks capture and printing feedback and enters import review from the bottom tray. With camera permission denied, it opens a Collection scan link from Library and adds copies by photo and name. Browser Back from the import preview must restore both scanned rows. After reviewing again and saving, one Back must return to Library. Scanning the same printing again and discarding that batch must preserve the first save. A separate collection imports a headerless text file, recovers from a withheld confirmation using import history, and verifies the saved copy and the unchanged home collection. The browser allows import writes only in the intake suite.

The `shared-audits` suite also opens Scan as the collector with a physical card already in the synthetic camera frame. It withholds the first Add recognition reply while the user opens the Audit target picker, then presents a different card in a storage audit. Switching between Add and the section must restore each batch’s own card. Closing and discarding the session must stop the camera and leave the inventory unchanged. Selecting the same Scan tab again must open a fresh Add batch.

The storage camera fixture presents a weak foil mark on a two-finish printing and chooses Non-foil in the automatic prompt. It also presents a clear repeated non-foil mark and checks the automatic count. A missing edition opens its own prompt, and retry and cancel use the same video element and camera track. In Add mode the fixture swipes a 12-printing list, selects an edition beyond the initial screen and checks the resulting finish and quantity in the import preview.

Run `python scripts/ui_review.py --suite scanner-finish --strict-console` to check finish choices in intake at 320 × 568 and a storage audit at 393 × 852. Two fixture printings share a footer. A nonfoil copy resolves with one tap, while a foil copy still needs a printing choice. The walkthrough also checks direct printing selection, counted quantities and the first-pass summary with a synthetic camera.

Run `python scripts/ui_review.py --suite shared-audits --strict-console` to scan a deck and storage section as the second household profile. It reviews mixed current/scanned choices on a 1440 × 900 laptop viewport and at 393 and 320 pixels, and checks the saved box and inventory in the disposable fixture. The phone opens its camera on an empty guide in one run and over an existing card in another. Both runs capture automatically. The desktop camera also starts with a card already in view. A simulated missing set code exercises the partial-read message, whole-card retry and collector-text close-up. The desktop test checks the capture, partial and completion tones scheduled by Web Audio. The retry uses the fixture’s deterministic OCR and must leave one counted copy.

At 320 pixels the deck audit also receives a synthetic illustration match. The test confirms the name, compares printings with the captured photo and explicitly selects the edition and finish for that same copy.

The simulated handheld run uses touch input at 320 × 568, 393 × 700 and 393 × 852. The fixture checks that the guide stays clear of the controls, that canceling a fresh retry preserves the copy and that an earlier card can be corrected beside the live preview. It also exercises the review list, landscape, enlarged text and Camera settings. It holds the first recognition reply while four presentations are captured. A clear guide and a ready tone separate identical copies. An immediate swap stays latched until the tester explicitly captures the next card. A marker on each group of cards checks that an older unresolved item retains its own image for live and end-of-batch review. The fixture checks the multi-card recording, the automatic printing suggestion and the counted quantity before and after confirmation. A conflicting pair of frames stays in review. These camera frames and OCR responses are synthetic.

On 5 December 2026, both audit flows passed on a MacBook running macOS 27.0.1 with desktop Safari 27.0.1 (1470 × 789 CSS pixels) and Chromium 158. Using the second household profile, keeping one recorded quantity and accepting another raised one printing’s owned total from three to four. In the deck audit the same profile accepted one additional card, kept its printing unassigned, and saved a 61-card box. Safari also showed the capture cue and the FDN 227 printing result above the live preview using simulated camera input. This run used disposable cards and deterministic recognition.

The read-only `card-viewer-details` suite checks direct card addresses, rulings, copy disclosure and links. It opens a card from global search at phone and desktop widths, verifies that the ruling request matches the displayed printing, and checks focus on return. It also caps the disposable printing shortlist to exercise exact lookup through the fixture server and the selected finish back in Collection. The `shell-layout` suite checks that long deck-use text can scroll by keyboard while leaving the card image visible under CSS root-font stress.

The `buying-list` walkthrough starts on a deck and compares two planned decks
with one loose copy in each of two collections. Both collectors copy the missing
card. At home it goes onto the queue, then into an order with the actual printing.
The packing preview counts the copy when it arrives. A second order arrives in
part with a different printing. The browser receives an incomplete reply from
that fixture write and uses **Check current delivery** to find the received part
and its unchecked remainder. The walkthrough checks the exact inventory rows,
the pending copy and the saved revision of an unrelated older deck. The second
home profile can inspect the delivery read-only.

The same suite saves a per-copy decision and checks the saved checklist after
withholding the acknowledgement. It reopens progress in a fresh browser context,
checks a separate deck checklist, and exercises Shopping's direct fallback
when availability cannot be calculated. A second home profile sees its own checklist.

The `deck-evaluation` suite pastes a 100-card Commander list into an empty personal collection.
Its Cards and Analysis tabs show the same list, rules, mana curve, roles and opening odds as
the stocked home deck. The collector compares a proposed swap, keeps the draft, resumes it
in a fresh browser, creates a separate idea and saves the edited list. The fixture checks the
box's reserved copies and exact printings after each step. An old Alternative editor bookmark
opens the archived list on Cards. Its substitution note, handwritten availability note and dated
estimate survive the edit. A reader of the public deck sees the old cards and published
substitution write-up. The collector keeps the post-list note and archived availability
table. Adding one missing card to the personal collection reduces its deck's shortage by
one on the next visit. The personal collector tests their first deck against the two
outside opponents in the fixture. The same walkthrough at home follows the former
Simulate bookmark back to the deck. Both collectors review the game estimate, start
and stop the benchmark, read its retained results and tested list, and open an
interrupted request from **Active and unfinished runs**. The paired walkthrough
checks the launch request's saved list and sample, opens the matching saved result and
tested proposal, then goes back to the open history. Browser intercepts answer the
engine requests.

The suite also checks the downloaded plain list and offline play sheet, copies a categorized list after withholding clipboard access, and opens saved history after an active fixture list fails to load. A separate collector prints proxies with unreadable fixture images. Chromium checks the card-size text fallback and print-sheet cleanup without opening a native print dialog.

The `precon-ideas` suite opens the old precon bookmarks as a home collector and a
personal collector. Each saves a cached published list as an idea, opens **Analysis
→ Deck tests** and checks the collection before and after. Each then records an
owned copy through the separate intake review. Each also searches for a commander
from the library, saves an idea from the result and checks the collection again.
The home precon ranking case checks for a saved idea after the fixture withholds
its confirmation. A personal collector can read an
older public home trial and its saved eight-game result. Its owner can cancel the
conversion or keep its list as an ordinary idea at the same address. The saved
opponent, tested cards and list ID remain readable after conversion.

The opt-in `phone-workflows` suite exercises Deck Cards, packing, paired Forge test results
and the game history download at 393px in light and 320px in dark, including
200% root-font stress. It checks that a public deck with private inventory shows
its list without a substitutes lookup. Synthetic missing lines cover absent art,
two printings in different sections and separate viewer and substitute targets.
The packing walkthrough opens and changes a selection, then visits a fixture with
no eligible decks. The paired test shows the stopping point, matched opponents and the reason an opponent was omitted.
The download walkthrough opens an old game bookmark and Help, then reads the JSON
file from both participating accounts and checks their access to the mixed duel.
It opens the household venue notes from a Commander deck and checks the same
public deck as a member of another collection.

The three `hierarchy-` suites use the same phone, tablet and desktop widths in both themes, including a 320px viewport with doubled root text. `hierarchy-simulation` exercises the verdict and explanation for a paired Forge result. `hierarchy-forms-cards` follows Quick Edit, Receive delivery, Commander Analysis and Find cards. `hierarchy-secondary` mounts the production library, four-player results, kit and maintenance components with invented records and captures their reading order. Each suite writes screenshots and measurements to its output directory. [Review questions and results](../design/information-hierarchy-2026-11-30.md#implementation-and-verification)

The opt-in `precon-bonus` suite exercises six synthetic bonus-card reviews across
phone, tablet and desktop widths in both themes. Native checkbox clicks, exact
request receipts and explicit recovery from a source conflict are intercepted
without writing inventory. `assembly-counters` has 30 counter/dice and take-along
cases across the same widths/themes: ready/failed/unmigrated reminders and
ready/failed take-along lists. Optional checks use intercepted in-memory replies;
the guarded print action uses a stubbed system dialog and actual print CSS.
One additional phone-width case records a counter through the real fixture API, checks the saved list after a missing confirmation, and reads the counter coverage and single paired token from the built deck's take-along list.

The `shopping-navigation` suite checks the shortcuts for the purchase list, queue
and shop references. It exercises keyboard and pointer heading jumps, opens
Orders & deliveries, changes a purchase quantity, and expands the deck links and
incoming copies for a card. It checks control bounds in both themes, on narrow
screens and with doubled text.

The opt-in `shopping-queue-cards` suite renders four invented queue rows with
unchecked, priced, exact, deferred, unknown, partial and back-in-stock facts. It
checks the casual cards and reference/shop/action bounds at 320, 393, 430, 600,
820 and 999px, 200% CSS root-font stress at 320 and 600px, and the existing lab
tables at 1000 and 1440px, in both themes. Native Move/Escape, cancelled Details
and card-viewer controls keep their original
focus targets. By state/By shop and density round trips must retain the same
viewer, reference, shop snapshots and write-control nodes. Lab columns
retain local horizontal scrolling. No app write or retailer fetch is allowed;
phone and enlarged-text captures still require visual inspection.

`--check` does not start any application processes. `--smoke` captures a desktop
paired result in light, a narrow coarse-pointer receipt in dark and the ten Wishlist/guide
cases (12 cases total); the editor suite still runs its complete interaction
sequence. `--suite` selects one suite.
The opt-in 38-case `composition` suite adds populated Commander and casual Cards tabs,
multi-deck library and empty/failed states at short phone, tablet, laptop and QHD
sizes in both themes. Its `--smoke` subset is 20 matched deck and library captures,
including library work areas at a consistent 80px top clearance. Top-of-page
captures retain the synthetic stale-table warning; the scrolled captures expose
the actual rows/detail instead of inferring composition from hidden content.
The complete suite also captures the QHD Commander Cards tab in both themes and the written guide
after scrolling, tests native library selection, and confirms the saved Commander
deck response is unchanged. Its fixtures use the ordinary deck and guide
readers, with invented records and placeholder art. Scores and a realistic mana
base are not being assessed. `all` retains the original capture/editor suites;
run `composition` separately when changing these page compositions.

The opt-in `queue-workload` suite exercises a queued synthetic member test and
the native top-bar activity sheet/popover at phone and desktop widths in both
themes, including enlarged text. Exact, capped, partially unknown and wholly
unknown anonymous work summaries must fit their containers. Responses are
intercepted; no run is started or stopped and no household data is read.

The opt-in `forge-pods` suite opens the pod chooser on a Commander deck, checks that
the selected deck keeps its seat, and chooses three opponents. It checks reviewed
Check and Start requests, global run progress, simulation-policy guidance and complete
or partial win shares at phone, tablet and desktop widths in both themes. The
published-precon case reviews three sourced opponents, the remaining games and
the time estimate. It recovers that exact run after an unconfirmed Start, then
stops it and checks the partial result. Every
pod response is intercepted in the browser: no Forge game or inventory/state
write reaches the fixture. Screenshots still need visual inspection, and this
does not qualify real Forge or physical devices.

The opt-in `crosscheck` suite exercises the XMage cross-check on the deck's Analysis
tab, in light and dark at phone, tablet and desktop widths. Ready saved
results, an unavailable engine, running and partial games, failed reads and
loading states use explicitly intercepted synthetic responses. It checks that
the collapsed section makes no request, the opponent picker remains usable and
the two scores stay separate. Opening an earlier receipt shows its frozen opponent,
list ID, completed games and unfinished games. One Commander case opens the tools
by keyboard, reloads the same panel, recovers an unconfirmed Start with a read,
and holds Stop open through a progress update before confirming. No engine or database write is made; these
captures qualify rendering only, not native XMage behavior or device acceptance.

The opt-in 58-case `shell-layout` suite measures header siblings, search form/input,
focus decoration, activity control and viewport bounds in both themes. Cases cover
320/393/599/600/624/625/699/700/820/999/1000/1199/1200/1440px, short landscape,
explicit root-font stress, home library/receipt headers and a synthetic active run.
The run is an invented read adapter; no Forge process is started. Ordinary keyboard
events exercise `/` search focus or sheet opening, Escape, and forward and reverse
tab order through the admin and member account panels. At 600px the search check dismisses
a pending request, retries it and returns from the card viewer to the same result. In short
landscape both menus scroll to their last link at normal and enlarged text. The 14-case
smoke subset covers phone portrait and landscape, tablet, desktop and enlarged headers.
It checks the phone's canvas, header and page backgrounds in both themes. `all` still
means capture/editor only. Additional 600px search-focus screenshots expose the actual ring
and allocation. Physical software keyboards remain unqualified.

The opt-in 26-case `variant-layout` suite captures the existing popular-decks
variant adapter at 320/393/599/600/624/625/820/1440px, short 740×360 landscape,
explicit 320/600px CSS root-font stress, and failed/running 393px states, in both themes.
Complete-result captures anchor By group at an 80px top clearance, with two
supplementary 393px captures targeting By number of colours for unknown and
negative evidence (shorter pages can reach their bottom scroll limit first); failed/running
captures retain the top-of-page verdict/progress. The suite records every group
cell, bar, axis label and its text fragments, container width/font, explicit roles and a browser
accessibility snapshot. Counts exclude decorative hidden unit labels in the
comparison text while retaining raw rendered text separately. Assertions preserve
the four finished synthetic rows, counts, no-difference state, common numerical scale and
native explanation disclosure; running results retain progress and have no finished
group table. Configured Playwright viewport, layout/visual viewports and document
overflow are recorded separately, with up to fifteen visible elements that extend
past the configured width for bounded diagnosis. Layout expansion/overflow remains diagnostic in
the matched baseline, rather than being rejected as a harness viewport mismatch
or automatically labelled a group-layout defect. Its smoke
subset is eight cases. `all` continues to mean capture/editor only.

The opt-in 28-case `task-layout` suite captures receipt tools at
320/393/430/600/820/1440px and empty Considering at 320/393/820/1440px,
in both themes, plus explicit CSS root-font stress at 320/600px for each task.
The real responsive editor selects Quick or full mode. Receipt captures retain
top-of-page and 80px toolbar anchors; editor captures anchor the alternatives
section, subject to the page's scroll limit. Supplemental PNGs show Tools,
Considering help and Add. The suite checks local receipt selection, layout,
filter and note preferences, plus opening/closing Add and unchanged saved-deck
responses. Ordinary cases use pointer clicks; the eight root-font cases use
native keyboard activation. This distinction preserves baseline pointer/footer
occlusion as a separate finding, rather than calling it fixed by a keyboard
pass. Overflow is diagnostic at each retained snapshot; transitions can still
have unmeasured geometry. No fill, bulk tick, preview, arrival or Save is
invoked. Its smoke subset is eight ordinary phone/tablet cases. `all` still
means capture/editor only.

The opt-in `receipt-layout` suite qualifies ordinary pointer input, Tools layout
switches, the last card, native date input, Record's pointer hit area without
activating it, and keyboard clearance. It includes explicit CSS root-font stress,
short landscape, a 24-copy parcel and a two-part parcel with a local copy split.
It checks keyboard focus on clearing an empty filter, and reviews and cancels
bulk actions with hidden or corrected copies.
Reload requires explicit Resume and must retain exactly the local checking draft;
the saved receipt response stays unchanged. No preview or arrival write is allowed.

The opt-in `families` suite covers Collection Find/Card list, Shopping, Tokens,
accessories, Activity, Settings and Wishlist in both themes at phone,
tablet and desktop widths. Its 111 cases include empty primary lists, unavailable
and pending GET responses. The smoke run captures 43 cases. Settings additionally covers
320/375/393/430/820/1440px (320/393/1440px in smoke), with explicit 200% CSS root-font
stress at 320px and 393px in both themes. Its loaded forms include the condition/language
preferences and a long member email. The Chromium assertions check document width,
panel/control bounds, vertical scrolling and focus within each selected section.
A round trip through the four sections preserves an unsaved form entry. The Card
list walkthrough opens **Storage capacity** and reads the current count against the box’s limit.
The Activity and database-only Settings panels use invented read adapters. Tokens,
accessories, queued cards and larger parcels are seeded only in the owned temporary
inventory. The Tokens walkthrough opens from Collection tools, finds the same physical card from either face, inspects its two faces and checks the missing-token entry and personal collection access. The known resource messages for injected 503 cases are recorded separately from unexpected console errors.

One `families` case uses the account menu to preview a real sharing change in the disposable fixture. It checks the saved switch after withholding its reply, verifies a second profile can read the published collection, revokes the grant and checks that profile again. Only the fixture's visibility route accepts these writes. `collection-undo` uses an in-memory Activity feed and intercepted receipts to verify that a pending save keeps the sheet open, an uncertain reply asks for a reload, and a confirmed reversal appears beside its original entry.

The opt-in `zoom` suite uses fresh owned Chrome profiles below the private runtime
to compare 100% and 200% **actual browser page zoom** at fixed physical window sizes.
It requires CDP zoom=2, a halved CSS layout viewport, doubled CSS-to-device scale
and unchanged outer window width; unsupported browser preferences fail the suite.
It uses the same origin/write guards as the other suites. All 12 task/page families
are captured in both themes; native editor Remove/Undo/More and a long blocked Save
review preserve the saved deck. This is desktop Chromium page zoom, separately
from CSS root-font stress, OS text scaling or physical Safari/touch acceptance.

Explicit output directories must be new or empty and must not pass through
symlinks/junctions. Prior evidence is never overwritten or pruned.

The equivalent module entry point is `python -m decklab.ui_review`. The wrapper
script can also be invoked by its full path from another working directory.

## What is exercised

The capture matrix uses both themes and DPR 2:

- A completed paired test with its overall difference, range and stopping point at 1440px, 320px and a short 393×700 viewport.
- Failed/running variant results, a member result, and failed/stale pair results.
- Receipt Pictures at exactly 429, 430, 999 and 1000 CSS pixels, independently
  with fine and coarse pointer emulation. One local checkbox is selected to
  expose the blank-metadata recovery control; arrival is never recorded.
- A 320px editor with explicit 200% **CSS root-font stress**. This is not browser
  zoom, OS text scaling or a claim that every absolute-size control doubled.
- Wishlist local Notes/Source/printing through Zoom and Close/Escape/Back at
  390px coarse and 1440px fine, plus unknown-count sheets at 390px. Known-zero
  and positive-count tiles are checked too. Saved Wishlist digests stay unchanged;
  explicit sheet closure reopens saved values. No final Save is clicked.
- Library How to play at 1440px and copied guide destinations at 390px: Cards,
  guide focus and sticky clearance, plus desktop Back/Forward, in both themes.

Capture and composition measurements include bounded element text, typography,
spacing and editor row allocations. Absent samples remain null; they are
not evidence about an element's appearance. The matrices retain explicit viewport,
pointer and theme settings, including the existing QHD root enlargement.
Native paired-test and receipt help disclosures are opened and closed through their summaries
after each PNG, retaining the local receipt selection. Coarse receipt recovery must
measure at least 44px; root-font editor identity/printing must retain at least 80%
of the row width. These bounded assertions do not qualify every page or device.

The editor suite uses ordinary Playwright clicks to remove the three fixture
rows, open the blocked empty-list Save review, return with Keep editing and
measure the live Undo/Discard state. It records whether the reviewed footer
problem reproduces; it does not require that bug to remain. Visible row Undo
restores the local list, and the seeded kept draft can be resumed. Saved deck
data and the server's kept draft must stay unchanged.

Screenshots and measurements expose the actual HTML/CSS. The only layout
injection is the explicitly labelled root-font stress. Simulation results and
member identity transport are fixtures, not measured games or authentication.

## Isolation and cleanup

- There is no existing-server URL option. The parent starts a dedicated worker
  on an ephemeral IPv4 loopback port. Readiness must match the owned worker PID,
  run token and fresh runtime marker; an HTTP identity challenge must also pass.
- Before application imports, the worker installs the fixture runtime guards.
  Its FileInventory, MemoryStore, card index and images live beneath the owned
  temporary runtime. The worker denies external Python socket/DNS operations,
  database/download/worker access and subprocess launches. These are process-local
  accident guards, not an OS sandbox or protection against malicious code.
- The worker and browser permit dry-run deck checks. The dedicated
  `packing-checklist` suite also permits packing previews, checklist saves,
  kit assignments, storage section audits, build confirmation, take-apart, box checks and corrections on
  its temporary inventory. It previews and saves a physical box correction,
  checks that the intended list still matches its earlier revision and verifies
  the released printing in Collection.
  It tests the shared-copy shortage, reopening a saved checklist in a fresh browser
  context and reserving and releasing the chosen card at home and in a personal collection.
  Each collector opens their own deck box in Sleeves & boxes, checks its quantity and capacity,
  and chooses sleeves and a box through Pack decks. At phone width they search for an exact printing
  in the Storage map, save and reopen a count difference and verify that the inventory rows and hash are unchanged.
  Both collectors review the source, destination and recorded printing of a transfer,
  confirm it and check the same copy in its new box. Their Card list and Storage map show
  the current over-capacity container. Headless print media checks the card-size deck
  labels and the household’s shared label for a two-deck product with a stubbed print dialog.
  The browser blocks external page requests, visits and simulation starts.
- Each browser context has a temporary profile. The helper never attaches to the
  user's Chrome, copies cookies or changes a visible browser's settings.
- Normal completion, helper failures and Ctrl+C request cooperative browser and
  fixture shutdown. A bounded fallback targets only owned child processes, not
  every Chrome process. The parent verifies the private runtime's resolved path
  before removing it. Output evidence remains available on failure.
- `run.json` records browser closure, fixture exit and temporary-directory removal
  separately. Missing closure evidence is not called successful cleanup.

The default time limit is 180 seconds; `--timeout` can change it. Exit 0 means the
harness completed and cleanup was confirmed, **not** that the product passed a
design review. Exit 1 means a capture/assertion/cleanup/source-consistency failure;
2 means prerequisites or invocation failed; 130 means interrupted.

Do not edit application/tool source during a capture run: before/after source
fingerprints detect changes and mark the evidence incomplete. The desktop remains
available for other work throughout a headless run.

## Fixture limits

The checked-in JSON adapters are deliberately invented renderer inputs. Scores,
ordering and repeated explanatory prose are not evidence about production results.
Pair detail is sparse and a failed variant retains illustrative result rows. These cases exercise renderer
branches; do not report those adapter choices as application defects.

The synthetic identity transport lets ordinary own-space permission checks run,
but result adapters bypass the production result-read/masking path. A temporary
home Public switch provides a read-only control; no real visibility is changed.
The fixture's images are placeholders. Offscreen lazy images and fixed bars in
full-page captures have their normal browser capture limits.

Physical Safari/iPhone/iPad, actual touch/keyboard ergonomics, screen readers,
real-art recognition, database durability and production result semantics remain
separate acceptance work. Keep fixture gaps, execution failures, observations and
confirmed UI defects distinct in the written report.

## Keeping the tool useful

`fixture.py` owns the synthetic records, read-only adapters and guarded transport;
`data/` owns the invented result payloads. `capture.js` owns matrix cases and DOM
measurements; `wishlist-checks.js` and `repair-checks.js` own local Wishlist and
guide interactions; `editor.js` owns editor sequences; `task-layout.js` owns
receipt tools and empty Considering comparisons; `common.js` owns browser
isolation, requests, cancellation and artifact sanitization. `runner.py` owns
setup, source provenance and child-process lifecycle.

Add new cases through these bounded fixtures. Do not make the tool convenient by
pointing it at a household server, loading private config, allowing arbitrary
writes or attaching a desktop browser. Default outputs stay out of git; inspect
the selected screenshots and JSON before adding dated evidence to the public
design reports.

Validate tooling changes with:

```powershell
python scripts/test_fixtures.py decklab.tests.test_ui_review
python scripts/ui_review.py --smoke
```

After a case/selector/fixture change, run the affected suite (or the full default
command) and inspect its PNGs and measurements. Browser qualification is explicit
and is not part of the default Python fixture suite or an installed schedule.
