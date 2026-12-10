# Scan system flow

The shared **Scan** page handles new copies, deck box audits, and storage section audits. The camera, the read queue, and the batch each track a different milestone. **Captured** means the camera has accepted the presentation and you can move the card. Recognition produces a result for the open batch. The destination's save action records the change. [Scanner guide](../README.md#scan-a-stack-or-binder-page)

## From input to saved record

```mermaid
---
config:
  flowchart:
    nodeSpacing: 20
    rankSpacing: 32
---
flowchart TD
    target["Open Scan and choose a target"] --> input{"How is the card entered?"}
    input --> live["Live camera and read queue"]
    input --> photo["Single photo, grid slots, or scanner files"]
    input --> name["Type a name and choose card details"]
    live --> read["Server reads the photo"]
    photo --> read
    read --> enough{"Enough evidence for this target?"}
    enough -->|Yes| batch["Stage copy or count in this batch"]
    enough -->|Needs review| checks["Check these and resolve the capture"]
    checks -.-> compare["Optional photo comparison suggests printings"]
    compare -.-> checks
    checks -->|Retry photo or close-up| read
    checks -->|Confirm enough detail| batch
    checks -->|Discard| discard["Remove this capture"]
    name --> batch
    batch --> save{"Finish or review by target"}
    save -->|Add| import["Review import → confirm → add to collection"]
    save -->|Deck box| deck["Use this count → Review scan findings → save box review"]
    save -->|Storage section| storage["Save audit or preview and apply selected changes"]
```

Grid slots and scanner files submit one image at a time through the same recognition endpoint. A typed name uses the card catalogue. The dotted branch is a separate, asynchronous request that supplies ranked choices to an eligible review. Its result can arrive while the next photo is being read. [Grid and file processing](../web/collection-scan-grid.js) · [Name lookup and batch review](../web/collection-scan.js) · [Printing comparison](../web/collection-scan-visual.js)

**Use this count** hands a deck section's observations to box review. A change to the recorded physical box contents requires a corrected-box preview and confirmation. A storage audit can save the observations for later or apply selected changes after previewing their effect on owned quantities. [Box review](../web/assembly-boxcheck.js) · [Box correction](../web/box-repair.js) · [Storage review](../web/collection-storage-map.js)

## Live camera and concurrent reads

The `par` block shows work that can overlap. Open arrows hand captured images to the queue without waiting for recognition. Each presentation can contribute one copy, with an optional second frame of the same card.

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
    C->>C: Stable in guide or shutter tap
    C-)Q: Queue A and start JPEG encoding
    C-->>U: Captured. Move the card out.
    par Camera can capture B
        U->>C: Remove A and present B
        C->>C: Detect removal and rearm
        C-)Q: Queue B if there is room
    and Queue reads A
        Q->>Q: Wait for A's JPEGs
        Q->>S: Send primary and optional alternate
        S->>S: OCR, artwork fallback, printing checks
        S->>S: If needed, read alternate of A
        S-->>Q: Result or error
        Q->>R: Assess A and update the batch
    end
    opt Required check opens
        R->>Q: Let any active read finish. Hold later reads.
        U->>R: Confirm, retry, defer, or discard
        R->>Q: Release pause when review closes
    end
    Q->>S: Read the next queued card
```

The browser reads the oldest queued capture first and awaits one recognition request at a time. The camera can still watch for removal and accept more presentations while there is room for queued images and retained review photos. The server serializes ordinary card and token photo recognition. If the lock is busy, the server returns HTTP 429 and a live read can retry. Printing comparison uses its own lock. [Camera queue](../web/collection-scan-live.js) · [Recognition and lock](../lib/api/collection_scan.py) · [Printing review lock](../lib/api/scan_printings.py) · [Request retries](../web/collection-scan-visual.js)

On entry, the viewfinder can request camera permission while Add loads or the collector chooses an audit target. Capture becomes available once the selected batch takes over the camera. [Camera session](../web/camera-session.js)

| Event | What happens to accepted captures |
|---|---|
| **Review** or a required check opens | The active read finishes. Later captures wait while you review or retake. |
| **Switch Add or audit target** | Capture pauses and accepted reads finish in the old batch. The selected batch takes over the shared camera. |
| **Stop camera** | The camera releases immediately. Accepted reads finish and remain available for review. |
| **Undo a capture** | A queued or in-flight capture can be withdrawn without rearming the camera for the card still in view. |
| **Discard batch** or hide the page | Discard clears the batch. Hiding the page stops the camera, interrupts pending work, and guards against late results. |

[Camera lifecycle](../web/collection-scan-live.js) · [Target switching](../web/camera-session.js) · [Current-result guards](../web/collection-scan-read.js)

## Confirming a partial detection

The scanner attaches this check to the numbered capture. Live review can open when the camera is playing and another review, picker, retake, or settings panel has released control. Opening the check pauses new captures and waits for any active read. [Result assessment](../web/collection-scan-printings.js) · [Prompt and review timing](../web/collection-scan-retry.js)

```mermaid
flowchart TD
    result["Recognition returns for capture #N"] --> enough{"Enough evidence for this scan target?"}
    enough -->|Yes| count["Stage the count and continue"]
    enough -->|No| waiting["Keep #N in Check these"]
    waiting --> ready{"Can live review open now?"}
    ready -->|Not yet| later["Keep #N waiting for review"]
    ready -->|Yes| pause["Pause new captures and let the active read finish"]
    pause --> prompt["Show the specific check for #N"]
    prompt -->|Confirm enough detail| count
    prompt -->|Check later| defer["Leave #N unresolved and resume"]
    prompt -->|Retry or close-up| retry["Read the same copy again"]
    retry --> enough
    prompt -->|Discard scan| discard["Remove #N and resume"]
```

| What is known | Prompt |
|---|---|
| The name is uncertain or there are artwork suggestions | **Identify card** |
| Name and collector number, with the set missing | **Check set code** |
| Name and set, with the collector number missing | **Check collector number** |
| Name with several plausible editions | **Check printing** |
| Printing with an unresolved finish | **Choose finish** |

Choosing a set or printing can lead to **Choose finish** within the same review. **Check later** keeps the entry in **Check these**. In an audit, **Keep for review** moves an unidentified photo to **Review unidentified photos**, where it can be reopened before saving. When a check closes, the read queue can resume or another pending check can open. [Printing and finish choices](../web/collection-scan-printings.js) · [Review actions](../web/collection-scan-retry.js) · [Audit review](../web/card-audit.js)

A **Deck box** audit can count a confident name and offer **Check optional printing** while scanning continues. **Add** and **Storage section** need the printing and finish before staging the copy. In an audit, a known name with an incomplete collector line can offer **Read set close-up** or **Read number close-up** for the same copy. [Evidence rules](../web/collection-scan-printings.js) · [Close-up controls](../web/collection-scan-retry.js)

## Finding the part to change

| Where the behavior breaks down | Start here |
|---|---|
| The card stays in view with no capture cue, or one presentation is captured twice | Camera detection, capture, and the removal latch. [Camera detector](../web/collection-scan-live.js) |
| A numbered capture stays on **Reading**, or later captures stop entering the queue | Queue admission, read retries, and the capture pause rules. [Live queue](../web/collection-scan-live.js) · [Read request](../web/collection-scan-read.js) |
| The scan asks about the wrong detail, or asks too often | The target's evidence rules and the per-copy prompt. [Result assessment](../web/collection-scan-printings.js) · [Prompt selection](../web/collection-scan-retry.js) |
| An accepted count reaches the wrong review or save path | The batch handoff and the target's save step. [Scanner session](../web/camera-session.js) · [Batch review](../web/collection-scan.js) |

**Record scans** follows captures and their results even while reads are still in flight. It can also record guide samples when the shutter never fires. Stopping the recording waits for captured results or a 45-second timeout. Sending the recording to the PC is a separate action. [Recording and replay](../README.md#record-a-missed-live-scan)
