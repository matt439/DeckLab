# Scan system flow

The shared **Scan** page handles new copies, deck box audits, and storage section audits. The camera, the read queue, and the batch each track a different milestone. **Captured** means the camera has accepted the presentation and you can move the card. Recognition produces a result for the open batch. The destination's save action records the change. [Scanner guide](../README.md#scan-a-stack-or-binder-page)

The December 10 review records the five failures behind the current draft and capture rules. [Scanner state design review](scan-state-design.md)

## From input to saved record

```mermaid
---
config:
  flowchart:
    nodeSpacing: 20
    rankSpacing: 32
---
flowchart TD
    target["Open Add or choose an audit target"] --> input{"How is the copy counted?"}
    input --> live["Live camera and read queue"]
    input --> photo["Single photo, grid slots, or scanner files"]
    input --> name["Look up a name and choose the card"]
    input -->|Audit only| hand["Enter token or placeholder counts by hand"]
    live --> read["Server reads the photo"]
    photo --> read
    read --> enough{"Enough evidence for this target?"}
    enough -->|Yes| batch["Stage copy or count in this batch"]
    enough -->|Needs review| checks["Check these and resolve the capture"]
    checks -.-> compare["Optional photo comparison suggests printings"]
    compare -.-> checks
    checks -->|Retry the same copy| read
    checks -->|Identify this copy| batch
    checks -->|Discard| discard["Remove this capture"]
    name --> batch
    batch -->|Add| import["Preview import → Add copies to collection"]
    batch -->|Audit| audit["Finish audit and compare observed with expected counts"]
    hand --> audit
    audit -->|Deck box| deck["Use this count → complete box count → Review scan findings"]
    deck -->|Chosen counts match record| box["Save check date or confirm provisional box contents"]
    deck -->|Chosen counts differ| repair["Preview corrected box → Save corrected box"]
    audit -->|Storage section| storage["Save audit, or preview choices and save reviewed changes"]
    audit -->|Storage recording unavailable| report["Close temporary report"]
```

Grid slots and scanner files submit one image at a time. If an image or request fails, the collector can retry or deselect the failed slot or file. A failed live capture or individual photo goes into **Check these** under its original reference. For an eligible retained photo, the dotted branch ranks possible printings in a separate request that can overlap the next read. [Grid and file processing](../web/collection-scan-grid.js) · [Read errors](../web/collection-scan-read.js) · [Printing comparison](../web/collection-scan-visual.js)

In **Add**, review the import and confirm any increase to a printing already owned. In a **Deck box** audit, set tokens aside and hand-count marked placeholders. **Use this count** transfers one section to the full box check. Choose the current or scanned value for each difference. Matching counts let you record the check date and chosen printings. If the chosen quantities differ from the box record, **Preview corrected box** shows what the box will reserve before **Save corrected box**. [Import preview](../web/collection-import-sheet.js) · [Box review](../web/assembly-boxcheck.js) · [Box correction](../web/box-repair.js)

In a **Storage section** audit, hand-count printed tokens. **Save audit** records the observations. To change owned quantities, choose how to handle the differences, then use **Preview choices** and **Save reviewed choices**. When current counts are available but audit recording is unavailable, the comparison ends at **Close report**. [Hand counts and audit report](../web/card-audit.js) · [Storage scan target](../web/scan-targets.js) · [Storage review](../web/collection-storage-map.js)

## Live camera and concurrent reads

The camera can capture B while the queue reads A. Each accepted capture counts at most one copy, even when the camera sends two frames. The manual shutter can capture the next card before automatic removal detection has rearmed.

```mermaid
---
config:
  sequence:
    actorMargin: 32
    messageMargin: 28
    mirrorActors: false
    wrap: true
---
sequenceDiagram
    actor U as Collector
    participant C as Camera
    participant Q as Read queue
    participant S as Server
    participant R as Batch review

    U->>C: Present card A
    C->>C: Track the edges and check the fields this target needs, or accept a shutter tap
    C->>C: Start encoding A's frame or frames
    C-)Q: Enqueue A while encoding finishes
    C-->>U: Captured. Move the card out.
    par Automatic capture of B if there is room
        U->>C: Remove A and present B
        C->>C: Detect removal, rearm, then detect stable B
        C-)Q: Enqueue B
    and Queue reads A
        Q->>Q: Wait for A's JPEGs
        Q->>S: Send primary and optional alternate
        S->>S: OCR, artwork fallback, printing checks
        S->>S: Check every distinct alternate, including after a complete primary read
        S-->>Q: One result for A, or a read error
        Q->>R: Stage one copy or keep A for review
    end
    opt Required check opens
        R->>C: Pause new captures
        R->>Q: Hold later reads and let any active read finish
        R-->>U: Show the check for this capture
        U->>R: Resolve, retry, defer, or discard
        R->>Q: Release pause on capture and queued reads
    end
    opt Queue has another card and review is clear
        Q->>S: Read the next queued card
    end
```

When the card shifts in the guide, the detector can compare its printed pattern inside the tracked edges. It keeps up to two settled frames so the second can preserve detail that a reflection obscures in the first. A deck-box audit can capture a clear title through footer glare. Add and storage also check glare over the collector text and set symbol. If a required field is obscured, the detector allows up to 1.3 seconds from the start of stability for a clearer view. A persistent framing or handling hint reveals the manual shutter after two seconds. [Frame selection](../web/collection-scan-quality.js) · [Live detector](../web/collection-scan-live.js)

The browser reads the oldest queued capture first and awaits one recognition request at a time. The camera can still watch for removal and accept more presentations while there is room for queued images and retained review photos. The server serializes ordinary card and token photo recognition. If the lock is busy, the server returns HTTP 429 and a live read can retry. Printing comparison uses its own lock. [Camera queue](../web/collection-scan-live.js) · [Recognition and lock](../lib/api/collection_scan.py) · [Printing review lock](../lib/api/scan_printings.py) · [Request retries](../web/collection-scan-visual.js)

On entry, the viewfinder can request camera permission while Add loads or the collector chooses an audit target. Capture becomes available once the selected batch takes over the camera. [Camera session](../web/camera-session.js)

| Event | What happens to accepted captures |
|---|---|
| **Review** or a required check opens | The active read finishes. Later captures wait while you review or retake. |
| **Switch Add or audit target** | Capture pauses while accepted reads finish in the old batch. Each target keeps its own counts and checks. An active camera carries over to the selected batch. |
| **Stop camera** | The camera releases immediately. Accepted reads finish and remain available for review. |
| **Undo a capture** | A queued or in-flight capture can be withdrawn without rearming the camera for the card still in view. |
| **Discard this batch** | The named target is cleared. When another draft has unsaved work, the scanner returns to it. |
| **Close the scanner with other unsaved drafts** | The confirmation names the affected targets. **Keep scanning** returns to the draft. **Discard all batches** clears the session. |
| **Hide the tab** | The camera stops and retained review photos are released. Staged counts stay in the open batch. Interrupted live captures appear in **Check these**, and late live results are ignored. |

[Camera lifecycle](../web/collection-scan-live.js) · [Target switching](../web/camera-session.js) · [Current-result guards](../web/collection-scan-read.js)

## Confirming a partial detection

Each live check belongs to a numbered capture. A deck box can count a confident name immediately, even when two frames disagree on the edition but agree on the name. Add and storage need a printing and finish. Single photos, grid slots and scanner files can also leave entries in **Check these** for batch review. [Result assessment](../web/collection-scan-printings.js) · [Recognition results](../web/collection-scan.js)

```mermaid
flowchart TD
    result["Recognition returns for capture #N"] --> enough{"Enough evidence for this target?"}
    enough -->|Yes| count["Count this copy once"]
    count -.->|Deck audit, printing incomplete| optional["Check optional printing or keep scanning"]
    enough -->|No| waiting["Keep #N in Check these"]
    waiting -->|Camera playing and controls free| pause["Pause new captures and later reads"]
    pause --> prompt["After the active read, show the check for #N"]
    prompt -->|Confirm enough detail| count
    prompt -->|Check later| defer["Resume scanning. Reopen #N from the batch."]
    prompt -->|Retry card or audit close-up| retry["Read the same physical copy again"]
    retry -->|Improved evidence| enough
    retry -->|Failed, conflicting, or no improvement| prompt
    defer -->|Finish audit| provisional["See provisional differences and return to #N before saving"]
    prompt -->|Discard scan| discard["Remove #N"]
```

| What is known | Prompt |
|---|---|
| A deck audit still needs the card’s name, or Add or storage lacks a trusted name | **Identify card** |
| Name and collector number, with the set missing | **Check set code** |
| Name and set, with the collector number missing | **Check collector number** |
| Several editions share the printed details and a stamp distinguishes them | Check the specified stamp on this copy and choose its printing |
| Known name with another unresolved printing question | **Check printing** |
| Identified printing with an unresolved finish | **Choose finish**. If catalogue finishes are unavailable, the collector can retry the lookup. |

If another review, picker, retake, or settings panel is open, a required live prompt waits until those controls are free. **Check later** leaves the same capture in **Check these**. **Finish audit** can show provisional differences and the outstanding count. **Use this count** and **Save audit** become available once each mandatory check is resolved or discarded. Optional deck printing checks can carry forward with their counted name. [Prompt timing and review actions](../web/collection-scan-retry.js) · [Audit report](../web/card-audit.js)

Choosing a printing can lead to **Choose finish** within the same review. When Add or storage has a trusted name and a missing collector field, **Tilt and rescan** asks for another whole-card view of that numbered copy. The new view has to identify the card again. A conflicting name or collector detail leaves the original check open. An audit also offers **Read set close-up** or **Read number close-up** to read just the missing text. [Printing and finish choices](../web/collection-scan-printings.js) · [Retry controls](../web/collection-scan-retry.js)

## Finding the part to change

| Where the behavior breaks down | Start here |
|---|---|
| The card stays in view with no capture cue, or one presentation is captured twice | Camera detection, capture, and the removal latch. [Camera detector](../web/collection-scan-live.js) |
| A numbered capture stays on **Reading**, or later captures stop entering the queue | Queue admission, read retries, and the capture pause rules. [Live queue](../web/collection-scan-live.js) · [Read request](../web/collection-scan-read.js) |
| The scan asks about the wrong detail, or asks too often | The target's evidence rules and the per-copy prompt. [Result assessment](../web/collection-scan-printings.js) · [Prompt selection](../web/collection-scan-retry.js) |
| An accepted count reaches the wrong review or save path | The batch handoff and the target's save step. [Scanner session](../web/camera-session.js) · [Batch review](../web/collection-scan.js) |

**Record scans** follows captures and their results. It can also record guide samples when the shutter never fires. **Stop recording** waits up to 45 seconds for outstanding results. When PC diagnostics are enabled, the server temporarily holds the original photos as it reads them. **Send diagnostics to PC** saves them with the recording. [Recording and replay](../README.md#record-a-missed-live-scan)
