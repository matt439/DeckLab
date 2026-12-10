# Scanner state design review

**Implemented, 2026-12-10.** Each target owns its draft for the open scanner session. Each accepted capture has a stable identity inside that draft. The camera can still accept card B while the server reads card A.

The investigation used the production JavaScript in the disposable UI fixture with synthetic cards and controlled request timing. The table records the behavior before the fixes at `21e47fa2`. [Current scan flow](scan-system-flow.md) · [Scanner fixture](../tests/test_collection_scan_ui.py)

## Reproduced failures and acceptance criteria

| Try this | Observed at `21e47fa2` | Acceptance for a change |
|---|---|---|
| Count a Sideboard card, switch to Main deck, choose **Finish audit → Use this count**, then **Scan Sideboard** in the box review. | A second scanner opens on zero. The parked sideboard draft still contains one card. | Both entry points reopen the same section and its count. Starting a fresh count is explicit. [Box handoff](../web/scan-targets.js) · [Section entry](../web/assembly-boxcheck.js) |
| In a deck audit, count two editions of Llanowar Elves, one FDN 227 and one M19 314. Type **1** in the grouped quantity. | The total becomes one. The row still shows both editions. **Finish audit** carries neither edition into the section result. | Ask which copy was removed when the evidence differs. The row and the handoff both show the surviving edition. The existing **Remove one copy** picker already does the selection. [Quantity handling](../web/collection-scan-printings.js) · [Copy picker and numeric edit](../web/collection-scan-printings.js) |
| In Add, take two individual photos. Let the first stage automatically and the second require review. | Feedback identifies **Photo 2**. **Check these** calls the same capture **Photo 1**, its position among unresolved photos. | Assign the reference when the input is accepted. Feedback, review, retakes and discard all use it. Preserve page/slot and file labels for batch inputs. [Photo intake](../web/collection-scan.js) · [Result handoff](../web/collection-scan-read.js) · [Check label](../web/collection-scan.js) |
| Take two Add photos that need printing comparisons. Switch to storage while the first comparison runs, let it return, then switch back. | The first result is dropped. The second stays queued with **Compare** disabled and no worker running. Manual printing selection is still available. | On return, each retained photo has a result, an active comparison, or an available retry. Reopening the draft resumes eligible work exactly once. [Comparison worker](../web/collection-scan-visual.js) · [Batch activation](../web/camera-session.js) |
| Stage a card in Add. Switch to storage, capture a card, stop the camera during recognition, then dismiss and confirm **Discard batch**. | Both drafts close. The draining-camera message replaces the session warning about the other batches. Even with an empty active target, the heading and button use the singular. | **Discard this batch** affects the named target. Closing a session with other unsaved drafts identifies them and offers **Keep scanning** or **Discard all batches**. [Session dismissal](../web/camera-session.js) · [Drain warning](../web/collection-scan.js) |

## Editing rules

| Step | Allowed changes | What happens to work already underway |
|---|---|---|
| Choose a target | Open Add, a deck section or a storage section. Resume an existing draft for that target. | Pause new captures. Accepted reads finish in their original draft before switching. If the expected box or storage record has changed, keep the observations for a fresh comparison. |
| Capture | Add a presentation or withdraw a numbered mistake. Open a completed result for a quick copy or finish correction. Stop the camera or open the batch. | Each read settles its own capture. The shutter can accept the next card within the existing queue and photo limits. |
| Check one copy | Choose the missing name, printing or finish, retake that copy, defer it, or discard it. For a counted copy, adjustments apply to the selected copy or an explicitly added duplicate. | Pin the selected capture until the collector leaves it. An active read can finish without moving the controls to another card. A retake updates evidence under the same ID. After a tab hide releases the photo, that ID can still be identified by hand or retaken. |
| Review the batch | Correct counts, enter hand counts, resolve outstanding checks, resume capture, or continue to the destination. A grouped edit that would remove distinct evidence asks which copies it affects. | Stop new captures and settle accepted reads before finalizing a count. Counts on screen and counts handed off come from the same observations. |
| Preview and save | Add uses import review. A deck audit carries a section into the full box review. Storage can record an observation or preview chosen inventory corrections. Back returns to the draft for edits. | Bind the preview to the reviewed draft and the destination's expected revision. Changing observations invalidates that preview. While saving, accept one submission. On an uncertain response, check the recorded outcome before retrying. |

**Check later** leaves the capture in **Check these**. The audit shows provisional differences alongside the number of unidentified copies. **Use this count** and **Save audit** require every mandatory check to be resolved or discarded. A confidently named deck card already counts while its printing is optional. Add and storage require the printing and finish. [Deferral](../web/collection-scan-retry.js) · [Audit report](../web/card-audit.js)

## Regression coverage

- The box review reopens parked deck sections. The tests check the final section quantities, changing expectations and a fresh count after save. [Box drafts](../tests/test_scan_box_drafts_ui.py)
- Grouped reductions preserve the chosen editions. The tests inspect the printing evidence handed to the box editor. [Grouped quantities](../tests/test_scan_grouped_quantity_ui.py) · [Recount](../tests/test_card_audit_results_ui.py)
- A photo keeps its original number through a retake or discard. Grid slots and scanner files keep their references when individual reads fail. A late read can settle while the collector checks another numbered copy. [Photo identity](../tests/test_scan_photo_identity_ui.py) · [Grid and file captures](../tests/test_collection_scan_grid_captures.py) · [Pinned copy](../tests/test_scan_pinned_copy_ui.py)
- A retained comparison can finish in a parked draft. Reopening the draft runs eligible queued comparisons once and offers a retry after a failure. [Parked comparisons](../tests/test_scan_parked_comparisons_ui.py)
- Session close names the unsaved drafts. Discarding only the active batch restores the other work, including when recognition finishes during the confirmation. [Discard scope](../tests/test_scan_discard_scope_ui.py)
- Add, box and storage saves bind to reviewed observations. A lost response can be checked against recorded outcomes before retrying. Storage can keep the physical count when its expected record changes. [Import draft](../tests/test_scan_import_draft_ui.py) · [Box corrections](../tests/test_box_repair_ui.py) · [Storage conflicts](../tests/test_card_audit_section.py)

## How to tell whether it helped

The December 8 phone baseline was **12 of 19 storage captures needing a first-pass check**. A clearer review flow could make those checks quicker even at the same recognition accuracy. On the same known physical stack, compare time spent correcting, verified copies per hour, first-pass checks, missed or doubled copies, and wrong printings or finishes. Include review and save time. The existing storage target is below 10% requiring a first-pass check. Current phone performance remains unmeasured by this investigation. [Known-stack trial](scanning-spike.md#compare-cards-per-hour)
