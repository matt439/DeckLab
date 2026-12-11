# Scanning cards: the recognition spike (E7-S32, 2026-10-28)

E7-S32 wants Scan cards on the Collection page: photograph a card with a phone, get its printing, review a pending list, add it as one change. Its first slice was this spike: is recognition practical for Deck Lab, with no build step and standard-library Python? Short answer: **yes, for modern cards, by reading the text on the PC with Windows' own OCR engine**. The prototype is `decklab/lib/scan.py` (`python -m decklab.lib.scan PHOTO`), tested by `decklab/tests/test_scan.py`.

The [December 11 robustness investigation](scanner-robustness-investigation.md) compares Deck Lab with another scanner on the same physical photos, tests an alternative collector-line reader and sets out the next camera and finish experiments.

## Recognizing cards when OCR struggles (2026-12-05 investigation)

### Implemented scanner

The optional printed set-code and expansion-symbol models add two visual clues to the printing comparison. [Training and validation](set-recognition.md)

The optional local CPU recognizer runs when the original scan leaves the name unresolved. The scanner presents plausible names for the collector to confirm and preserves confident OCR reads. A separate, on-demand comparison aligns references for the chosen name and ranks the likely editions. It fetches missing public images in bounded batches and shows the number it could compare. [Use the scanner](../README.md#scan-a-stack-or-binder-page) · [Install the model](../../SELF-HOSTING.md#optional-artwork-recognition-for-scanning-cards)

On the 57 public physical card examples below, the integrated Windows scanner ranked the correct name first on all 57, up from 28. The scan sheet required a click on the 39 illustration suggestions. The other 18 names were automatic OCR reads. Under Linux in WSL the correct name ranked first on 55/57, up from 13/57. Windows retained all 32 correct automatic printings across the 307 Sol Ring frames with zero incorrect automatic selections. On the 39 title-only crops it retained 34 correct first names.

With reference pictures cached, the on-demand comparison ranked the exact Sol Ring edition first for 20 of the 21 physical copies on Windows and Linux. Median time was 1.16 seconds for 141 references on Windows and 0.75 seconds for 134 on Linux. Starting with an empty image cache on Windows, a single KHC 104 scan ranked the right printing first using the straightened collector text and five downloaded pictures in 6.3 seconds. These measurements cover recognition and review suggestions on public photographs. The household phone trial measures the time people spend confirming and correcting results.

### Investigated options

The earlier scanner read the title and collector line first. Its visual check compared an 8×6 colour pattern with up to 32 cached reference pictures. It could reorder choices for a known name or corroborate a footer. When OCR produced no candidate, that check returned immediately. Searching an independent catalogue of illustrations lets a scan recover even when the text is unreadable. [Cached-art matcher](../lib/scan_art.py)

### What changed the first suggestion

The following comparisons used the same inputs for Deck Lab's Windows recognizer at `66235dd2` and the December 2 Oracle/ManaVault model. Oracle detected the card, straightened it and searched its supplied catalogue of 52,446 distinct illustrations. Neither recognizer was given the name. Each column counts how often the **first suggested name** was correct. An empty answer counts as a miss.

| Input | Deck Lab | Oracle |
|---|---:|---:|
| Eight vintage cards in six public photographs, including three equal grid crops | 0/8 | 8/8 |
| Fifteen other vintage card photographs, including sleeves and reflections | 7/15 | 14/15 |
| Eight close-ups including white-bordered cards and possible List reprints | 8/8 | 7/8 |
| Twenty-six different cards cropped from three photographs of groups | 13/26 | 26/26 |
| Thirty distinct reference cards with simulated tilt, blur, glare and JPEG compression | 25/30 | 29/30 |

Across the four physical samples, Deck Lab ranked the right name first on 28/57 and Oracle on 55/57. On the fifteen-card set, OCR recognized the one card that Oracle missed. Using Oracle when OCR had no suggestion recovered the other eight. The thirty simulated photos used seed 20261205 and were derived from the same underlying Scryfall pictures as the references. [Vintage photographs](https://tmikonen.github.io/quantitatively/2020-01-01-magic-card-detector/) · [Fifteen-card set](https://github.com/amscotti/MTG_identifier/tree/f35629bfde17739778cff80fa218ed0589778e47/Unidentified) · [Close-ups](https://github.com/brettvitaz/mtg-scanner/tree/main/samples)

For the 26 grid cards, each recognizer received the same hand-cropped cell at the original resolution. The three group photos contained 14 distinct Alpha names and 12 more recent names. One transcribed label was corrected by checking the pictured Power Sink after the model disagreed. This measures recognition inside a cell. On Linux under WSL, Deck Lab with Tesseract 5.5.0 put the correct name first on 7/26 grid crops, 3/15 vintage photographs and 2/8 close-ups. On a separate set of 39 real photos with the title visible and much of the card cut off, Windows Deck Lab recovered 34 names and Oracle recovered 12. [Group photographs](https://github.com/tmikonen/magic_card_detector/tree/master/example) · [Additional scanner samples](https://github.com/brettvitaz/mtg-scanner/tree/main/samples/test) · [Partial cards](https://github.com/LauriHursti/visions-datasets)

**Hardware.** Oracle took about 30 ms per warm scan on four CPU threads on the development PC, including detection and catalogue search. JPEG decoding, initial resizing, model loading, OCR and network time were outside that measurement. A generic DINOv2-Small model took 8.7 ms on the RTX 5080 and 84 ms on four CPU threads with its own 1,713-printing search, including JPEG decoding. With the whole image as input it ranked 26/30 names correctly on the simulated glare set. The catalogue size and pipelines differ. The CPU result makes the Magic-specific model a practical first experiment on the server. [Oracle model and catalogue](https://github.com/cfbender/manavault/releases/tag/scanner-bundle-retrain-20261202T164227090042Z) · [Recognition pipeline](https://github.com/cfbender/oracle/blob/main/docs/pipeline.md) · [DINOv2-Small](https://huggingface.co/facebook/dinov2-small)

### What identifies an edition

The public Sol Ring evaluation has 21 physical copies from different editions, all with the same illustration, filmed on a plain background. The 307 frames are repeated views of those copies. The first available frame per edition gives each copy one vote. The first stage ran on the original camera image with automatic corner detection. Printing results were scored by Scryfall printing ID, including the two List reprints. [Camera frames and labels](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14)

| Method | First frame of each edition | All 307 frames |
|---|---|---|
| Deck Lab on the original image | Correct edition first on 10/21, top three on 11/21 | Correct edition first on 99/307, top three on 111/307 |
| Oracle illustration search | Correct art first on 21/21 | Correct art first on 307/307 |
| Oracle followed by set-symbol and footer comparison | Correct edition first on 17/21, top three on 19/21 | Correct edition first on 234/307, top three on 250/307 |
| CollectorVision's Cornelius and Milo, December 4 catalogue | Correct edition first on 14/21, top three on 18/21 | Correct edition first on 207/307, top three on 264/307 |

Deck Lab automatically selected 4 correct printings on the first 21 frames and 32 on all 307, with zero incorrect automatic selections. Running the existing scanner on the first 21 images straightened using Oracle's detected corners raised that to 10 correct and zero wrong. In a separate diagnostic using the dataset's reference-assisted corners on all 307 frames, OCR automatically selected 89 correct and six wrong printings. Geometry helps, but an OCR error can still identify the wrong edition.

Oracle returns one representative printing per illustration. All 307 frames returned the same representative. To rank editions, the experiment compared the detected card against all 41 English paper references with this illustration in the local catalogue. It straightened the card to 336×468 pixels and averaged the normalized grayscale correlations for the expansion symbol and lower-left footer, allowing six pixels of displacement. This took about 11 ms per frame. When the true reference was removed, 73/307 incorrect matches still cleared a score gap of 0.07. That same gap yielded only one incorrect selection with the full set of references.

CollectorVision searches printings directly. It used both image orientations, 115,088 indexed faces and about 79 ms per warm scan on the development CPU. It put the right printing in the first three choices for 236 of the 275 frames that Deck Lab left unresolved. Its first suggestion disagreed with five of Deck Lab's 32 correct automatic matches. The model developer also published and evaluated on the Sol Ring benchmark. [Milo model and licence](https://huggingface.co/HanClinto/milo) · [Tested catalogue](https://github.com/HanClinto/CollectorVisionCatalog/releases/tag/catalog-v2-2026-12-04)

A slower CPU option takes the recognized name and aligns each candidate printing to the scan using local image features (SIFT). In a separate trial it searched all 139 paper Sol Ring fronts with reference images in Deck Lab's catalogue. Starting from automatically detected card outlines, it kept the geometrically plausible matches and ranked those by the expansion symbol and footer. It ranked the correct printing first for 21/21 first frames and 41/42 middle and last frames of those same videos, taking about 1.3 seconds per frame. With the correct reference withheld, 38/42 later frames produced a wrong match scoring at least as high as the lowest first-choice score in the complete-gallery run. This is a candidate for an on-demand printing check when several editions remain plausible.

### Proposed first change

Run the local illustration search when a scan leaves the identity unresolved. For a deck audit, surface the candidate name even when the edition is uncertain. For intake and storage, use the detected corners to read the original-resolution collector line and rank the matching printings by symbol, footer and reprint marks. Preserve a strong existing OCR match. A conflicting read, missing reference, or finish that the image cannot settle belongs in review. Check that a card is present before offering a match. In a test on ten non-card photographs and three blank images, raw nearest-neighbour search returned a card for every image, including Whiteout for a blank white frame. The detector's size and orientation checks rejected all thirteen. The upstream criteria for a strong single frame accepted 47 of the 57 whole-card examples and all 47 names were correct. [Upstream scan decisions](https://github.com/cfbender/manavault/blob/main/assets/react/src/pages/scan/scan-decision.ts)

Keep photos within the existing temporary scan request and use a versioned local model and catalogue. The tested Oracle bundle ran with ONNX Runtime 1.30 on CPU. Its source repository specifies MPL-2.0. Confirm terms for redistributing the release weights and catalogue before including them in a Deck Lab release. [Oracle source and licence](https://github.com/cfbender/oracle)

Test this as a ranked suggestion first. On the household scanning devices, compare current and proposed recognition on the same labelled pile, including sleeves, foils, old frames, shared-art reprints, cards missing from the model catalogue and empty frames. Count correct names, correct and wrong automatic printings, and how often the right printing is among the first three. The existing physical trial includes retries, choosing a finish, correcting errors and saving the batch in its verified copies/hour measure. [Household comparison](#compare-cards-per-hour)

## Printing recognition in the audit scanner (2026-12-05)

During an audit a collector can retry a partial read by photographing the whole card again or by filling a horizontal guide with its printed collector text. The close-up can combine a newly read set with a number already read from that copy. It checks the card’s known paper printings. Conflicting text and indistinguishable reprints require review. [Audit guide](../README.md#scan-to-audit-a-deck-or-storage-section)

In a test with 22 cached reference cards, Windows OCR and Tesseract each identified 21 exact printings from the set line plus a previously read number. The remaining original and its List reprint shared the footer, so both engines left the choice to the collector. Across the set-line and full-footer crops on both engines (88 reads), neither selected a wrong printing. These were cropped reference images. Camera focus and reflections from sleeves still need a physical check.

Live capture fits the card’s long edge along the camera’s long edge. On a 1920 × 1080 feed the sideways guide supplies a 950 × 1327 upright image to OCR. Keeping the card upright in that same feed supplies 680 × 950. That gives the small footer text about 40% more pixels across each letter when the card fills the sideways guide. An upright card filling a portrait feed of the same resolution gives comparable detail. Photos, live stills and scanner crops retain up to 3000 pixels on the long side. If a JPEG exceeds the 4 MiB upload limit, the browser retries the captured image at up to 2000 pixels.

A Tesseract 5.5.0 comparison used 24 randomly sampled public reference images (672 × 936, seed 20261205). Both guide sizes used the same cards on a plain background with mild blur and JPEG compression. With the card at 70% of the guide’s width and height, correct automatic printing matches rose from 15/24 to 20/24 in the larger crop. At 90% fill, the counts were 21/24 and 20/24. At that size the larger crop already exceeded the source image’s resolution. None of the 96 scans automatically selected an incorrect printing.

If the enlarged strips yield a number without a set, the scanner also reads the original. When the printing is still unresolved, Windows OCR can take one closer look at the lower-left collector panel. In a separate Windows test, 36 public reference cards were each scanned at three sizes. Correct automatic set and number matches rose from 49/108 to 54/108 with all previous matches retained and no incorrect selections. At the smallest size (360 pixels wide), median reading time rose from 76 to 117 ms. Both comparisons used reference pictures. [Physical scan trial](#compare-cards-per-hour)

The current scanner reads the title and collector details separately from the rest of the card. When it recognizes the name and several printings remain possible, it compares the illustration with pictures already in the server’s image cache. The comparison can surface older printings beyond the first page of suggestions. Reprints that share an illustration can appear together. Compare the set and collector number on the physical card, and choose its finish. On a deck audit, **Choose printing** records that choice for the latest counted copy. [Audit scanning guide](../README.md#scan-to-audit-a-deck-or-storage-section)

In a local check, 20 cached reference pictures from five cards were dimmed, blurred, given a simulated sleeve border and JPEG-compressed. With only the card name supplied, the matching printing ranked first in all 20. Thirteen pictures also produced other similar-art choices. Comparing the art took a median of 13 ms with a cold reference-vector cache and 10 ms warm on the development PC. The test used transformed reference images. Physical camera accuracy and verified copies per hour still need the [100-card trial](#compare-cards-per-hour).

A Linux comparison used the same 20 cached public reference images before and after the scanner change. Half included a table margin, slight rotation, blur and JPEG recompression. The timed portion ran in WSL with Tesseract and a loaded card index. Median server recognition fell from 343 ms to 129 ms. A single correct printing was recognized on 12 of 20 images, up from 2. The new scanner offered the correct printing on all 20 images, including four whose original and List reprints shared a footer. Neither run made a wrong automatic printing selection. On a separate set of 15 images, correct automatic selections rose from 1 to 12 and median recognition fell from 385 ms to 141 ms. These figures cover recognition on a development PC. Physical camera focus, sleeves, lighting and time spent checking the result are part of the [100-card trial](#compare-cards-per-hour).

## What a card prints

A card from 2015 on prints its collector number, rarity, set code and language in the bottom-left corner, in three layouts:

| Since | Bottom line | Example |
|---|---|---|
| Foundations (late 2024) | rarity, number; set • language | `R 0107` / `FDN • EN` |
| March of the Machine (2023) | number, rarity; set • language | `0227 C` / `MOM • EN` |
| Magic Origins (2015) | number/total, rarity; set • language | `002/274 C` / `M21 • EN` |

A foil swaps the dot for a star (`FDN ★ EN`). The set code and number name one printing in the card index (`cards.printing(set, number)`); the name at the top says whether it's the right card. Cards before 2015 print only a number (or nothing): for them the name is all there is, and the printing has to be chosen.

## The options checked

| Option | On this PC / the phones | Verdict |
|---|---|---|
| **Windows OCR** (`Windows.Media.Ocr`, part of Windows 10 and 11) through Windows PowerShell 5.1's WinRT bridge | Installed, with the en-GB and en-US recognisers; nothing to install. About 0.3 s a scan, 0.7 s on a 2000-pixel photo, plus PowerShell's start. | **Use it.** Reads the name and bottom line well (results below). Windows only: on Linux it's absent, and the scanner says so and falls back to typing the name. |
| **Tesseract** | Not installed (not on the PATH, no `C:\Program Files\Tesseract-OCR`). | Supported by the prototype when it's on the PATH (`--engine tesseract`, untried); the way to scan on a Linux host (`apt install tesseract-ocr`). Not needed on the PC. |
| **Browser `TextDetector`** (Shape Detection API) | Chrome ships it only behind `#enable-experimental-web-platform-features`; Safari only as an experimental Feature Flag, off by default. | **Not usable**: nobody's phone has it on, and turning flags on isn't a household setup. `BarcodeDetector` is the part that shipped (Android Chrome, macOS), and cards have no barcodes. |
| **`getUserMedia`** (a live camera view in the page) | Needs a secure context, such as Deck Lab's HTTPS address or localhost on the server PC. A phone opening the home PC's plain HTTP address can use the photo picker. | Deferred in the first build. The later live feed selects a frame in the browser and sends it to the existing server OCR. |
| **`<input type="file" accept="image/*" capture="environment">`** | Opens the phone's camera app on iOS Safari and Android Chrome, on http and https alike, and hands back the full-resolution photo: 12 to 48 MP, often 3 to 8 MB as JPEG (or HEIC on an iPhone), so over a 4 MiB upload cap. | **Use it, shrunk in the page first.** The page draws the photo on a canvas, its long side at most 2000 px (the resolution of the "made like a phone photo" row below, measured at 82% first), and sends it as a JPEG (quality about 0.85, well under 1 MiB) to the PC. That also turns an iPhone's HEIC into a JPEG, and the browser applies the photo's rotation when drawing it. The upload's cap can then stay at 4 MiB, as the Sleeves & boxes page's **Photo from this device** (`lib/accessory_upload.py`). |
| **Perceptual hashing** against Scryfall's pictures of each candidate printing | Needs the photo decoded: no JPEG decoder in the standard library; Pillow is in this PC's system Python, put there for other projects, not in Deck Lab's `.venv` or CI. Windows' `BitmapDecoder` could decode and shrink a photo to 32×32 through the same PowerShell bridge. It would also need the card found and squared up in the photo (edge and corner finding) and Scryfall's picture of every candidate printing (a name with 30 printings is 30 downloads the first time, cached in `data/images/`). | **Not now.** Heavy for what it adds: it only helps the cards OCR can't place (older cards), where choosing from the name's printings works. Worth another look only if real use shows the name-only cases are common. |
| **ManaBox export, then Import** (E7-S02) | Built. | A comparison workflow for a big stack. The October scanner focused on a handful of new cards. |

## How the prototype reads a card

`scan.ocr(path)` runs Windows' engine (or Tesseract) and returns the lines read; `scan.propose(lines)` turns them into printings from the card index, best first:

- **Bottom line:** each layout above; common misreadings fixed (`O`, `D` for `0`, `l`, `I`, `|` for `1` in a number; `FON` tried as `FDN`, `MI9` as `M19` in a set code); power and toughness (`2/4`) and names like "Old Man of the Sea" aren't numbers; rules text in capitals isn't a set line.
- **Name:** one of the first two lines (lower down, "Vigilance" is a keyword, not the card), matched exactly, else closely ("Éowynt Lady of Rohan" is Éowyn, Lady of Rohan).
- **Proposals:** `name and number` when the set code (if read) and number name a printing of the card read; `number` when they name a printing but the name differs or wasn't read (flagged "check it's this card"); `name` for the name's paper printings, newest first, when no set code agrees. Finish is foil only when a star was read and the printing has a foil; the language is the one printed (EN, JP, CS...). Unknown condition stays blank.
- Nothing is written and nothing is fetched. A missing engine, a timeout or an unreadable photo is a plain message ending "Type the card's name instead."

## Results

Run on the 175 card pictures in this PC's Scryfall picture cache (`data/images/large`, 672×936), with the card index of 2026-10-28 (the benchmark script isn't committed: it needs Pillow to blur and shrink the pictures):

| Pictures | Right printing first | Right printing offered | Wrong first | Nothing |
|---|---|---|---|---|
| As Scryfall has them | 155 (89%) | 164 (94%) | 9 | 2 |
| Made like a phone photo: about 2000 px tall, blurred, tilted, dimmer, JPEG quality 60 | 144 (82%) | 164 (94%) | 7 | 4 |
| Half size (bottom line about 5 px tall) | 58 (33%) | 153 (87%) | 17 | 5 |

The misses are cards whose bottom line names a different "set" than Scryfall's: tokens (`BLB` printed, Scryfall's `tblb`), The List (`DSK` printed, Scryfall's `plst DSK-3`), Final Fantasy's stylised names, and cards before 2015, where only the name is offered. "Offered" counts the right printing anywhere in the list, mostly among a name's printings. The half-size row is the warning: the name still reads, but the bottom line needs to be at least about 9 pixels tall, so **the card should fill most of the photo**. Shrunk to 2000 px as the page will send it, a card filling the frame has its bottom line about 20 pixels tall; one filling only half the frame is back near the half-size row, so the sheet should say "fill the frame with the card". If real photos read worse than this, raise the shrink to 3000 px (still under 4 MiB as a JPEG at 0.85) before anything else.

Not tried: real phone photos (there's no camera on this PC). Glare on foils and sleeves, and the black-bordered text on a dark frame under poor light, are the likely problems; 20 real photos of the household's cards would settle it.

## Recommendation

Build Scan cards in this order:

1. **Built 2026-10-29** (with step 2's review of copies, finish and condition and its Add, through the import preview; HISTORY.md, "Scan cards on the Collection page"): `POST /api/collection/scan` (one photo, shrunk in the page to at most 2000 px on its long side and sent as a JPEG, at most 4 MiB, the space's own people only, like the Collection page's other writes) runs `scan.ocr` and `scan.propose` on the PC and answers the proposals; the Collection page's **Scan cards** sheet takes photos with the file input above, adds a card to a pending list in the browser when its name and bottom line name exactly one printing (otherwise the visitor chooses from the proposals), and on failure offers the name finder. Photos are kept only while read (a temporary file), never stored.
2. **Partly built 2026-10-29:** the pending list's review (copies, finish, condition) and **Add**, which sends the rows to `import_preview`/`import_apply` as a collection-columns import, so the scan is one change with a raw import kept, as an import is. **Still to do:** each row's printing from the existing printing picker (today it changes only by taking the card out and choosing again) and its language (today only what the photo read).
3. **Built 2026-10-31** (HISTORY.md, "Scan token cards on the Tokens page"): Tokens: `scan.propose_tokens` tries `t` + the code read, so a token card names its printing, for the Tokens page's **Scan token cards…** (`POST /api/tokens/scan`), added as one change. Not yet tried on real token photos.

The October spike deferred image matching, a live view and browser OCR. The [collection scanning guide](../README.md#scan-a-stack-or-binder-page) covers the subsequent live and grid capture modes.

## Decisions for Matt

- **Windows only, to start:** scanning works on the PC's Windows OCR engine. If Deck Lab moves to the Linux host, it needs `tesseract-ocr` installed there (a system package, not a Python one): agree, or scanning stays a Windows feature.
- **No new Python dependencies:** Pillow, OpenCV and onnxruntime are on this PC for other projects but aren't Deck Lab's; nothing here uses them. Image matching would be the reason to add one, and it isn't recommended.
- **Try it on real photos:** take 10 to 20 photos of cards (a few foils, a few sleeved, one old card) on each phone, copy them to the PC, and run `python -m decklab.lib.scan <photos>`. Run them at full size and shrunk to 2000 px on the long side (as the page will send them), since the page shrinks every photo to keep under the 4 MiB upload cap. If the bottom line reads on most, build the next slice.
- **Which phones:** the file input works on both the iPhone/iPad and Android, at home and through the tunnel; nothing needs the phone's settings changed.

## First-pass recognition targets

The [handheld recognition research](scanner-recognition-research.md) compares pixel fusion, guided glare removal, document OCR, other trading-card scanners and GPU inference against the physical card trials.

These are product targets for the **first presentation of a physical Magic card**. A collector should be able to present a card once and trust each field the scanner fills in. The higher specificity targets reflect the cost of silently counting a different card or recording the wrong printing or finish.

| Field | Sensitivity target | Specificity target | What counts as a correct automatic result |
|---|---:|---:|---|
| Card name | ≥98% | ≥99.9% | The deck audit would count the correct canonical card, including the correct identity for a double-faced card. |
| Set | ≥95% | ≥99.5% | The scanner confirms the correct catalogue set for the physical printing. A finish question can remain open. |
| Holo state | Best effort | ≥99.5% of nonfoil copies avoid a false reflective call | Measure how often the scanner identifies reflective copies, explicitly identifies nonfoil copies, gets the exact finish wrong, or leaves it for the collector. Report foil and etched separately when the physical labels distinguish them. |

The first-pass storage target is **fewer than ten manual printing checks per 100 physical presentations**. A printing check means the collector has to identify the card or inspect its set, number, stamp or artwork. If choosing the physical finish settles the copy, record a finish-only choice. If that choice leaves two possible editions and the collector must inspect the printing, count one printing check for that copy. A printing established with the collector's help earns no automatic edition credit. Keep missed presentations, duplicates and wrong automatic entries visible alongside both forms of review. The timed trial includes all taps and corrections through save.

**Finish-first replay, December 11.** We replayed four recordings of the same ten physically labelled cards. Each time the revised scanner asked for finish first, the test tapped the labelled finish through the normal review flow, then checked the staged edition, finish and quantity. Linux needed a printing check on nine presentations, down from ten. It resolved the other with a finish tap, still completed 29 automatically and missed the same shutter. Windows completed 36 automatically, needed three printing checks and missed one shutter in both versions. In the separate dimmed copy of the ten-photo run, Linux printing checks fell from three to one. Two finish taps resolved the printing, one copy needed only its finish on both versions, and six remained fully automatic. Neither engine recorded a wrong copy. These were simulated taps on recorded images. A new physical trial will measure actual tap and inspection time.

**Sensitivity** counts correct automatic decisions among all presentations with known truth for that field. A missed shutter, wrong answer, or request for manual confirmation earns no credit. A suggested name, highlighted edition, default finish or collector-supplied stack finish earns no credit as an automatic recognition. Two frames of one card are one trial.

**Specificity** for name and set asks whether the scanner avoids accepting a particular wrong answer. Choose a plausible alternative before running each trial, such as a similar name or the same card in another set. Also measure empty tables, sleeves and printed labels separately: any automatic card identification on those is a false positive. For holo state, count a reflective call on a known nonfoil as a false positive. Abstention avoids a false positive, so report explicit correct, wrong and withheld counts alongside specificity. Also report **all** wrong automatic answers, including ones that happened to be different from the chosen alternative.

### Wrong names in a 3,000-card audit

**At least 99% of complete 3,000-card audits should finish with zero wrong automatic names.** Count every wrong automatic identity, phantom entry and extra copy counted from one presentation. Record missed presentations and manual reviews separately. Report the number of clean audits out of all fully labelled audits of this size.

Also track wrong entries divided by **all automatically counted names** (the false discovery rate). The working ceiling is **one wrong entry per 300,000 automatic names**, or approximately **99.99967% precision**. At that rate, 3,000 automatic entries have 0.01 expected errors. The probability of one or more errors among those entries is at most 1%, even if errors sometimes cluster. Directly measuring whole audits also covers variable numbers of automatic entries and exposes a device or lighting condition that concentrates errors.

A 0.1% chance of *any* wrong name per entry would average three wrong names per 3,000 automatic entries. The 99.9% specificity target above only describes rejection of a designated false name. The scorer reports both measures and the upper confidence bound on wrong entries. Even a run with zero wrong entries needs 898,719 independent, representative automatic counts before its one-sided 95% upper bound meets the proposed per-count ceiling. On the audit measure, 299 independent clean audits would put the corresponding lower bound above 99%. These are qualification sample sizes, not prerequisites for a useful small phone trial.

### Score a trial

Use physically verified labels recorded before scanning, mixed-finish stack settings and ordinary camera defaults. Include first-time users, different phones, sleeves, foils, etched finishes, old frames, shared-art reprints, dim light, reflections, tilt, movement and missed or duplicate shutters. Keep results by condition and device alongside the overall rates. Use digital fronts for controlled name/set comparisons. A digital image supplies no physical finish truth. Keep unknown labels out of that field's denominator and report how many were unknown.

The phone trial below is a quick regression check. To claim a target for household use, use fresh held-out presentations and report a one-sided 95% lower confidence bound for each rate. Replaying the same stack or rendering multiple distortions of one front gives repeatability evidence. With independent trials and zero errors, reaching a 99.9% lower bound takes at least 2,995 applicable negatives. A 99.5% lower bound takes 598. Keep ordinary and hard-negative results visible separately. [Exact binomial confidence limits](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/exacbici.htm)

Run `python scripts/scan_quality_metrics.py LABELLED.json --out REPORT.json` to score a phone trial. Keep the labels and recordings private. Enter the first automatic result before retries or corrections. Leave any withheld field out of `accepted`. Enter a missed presentation with `"missed_capture": true` and an empty `accepted` object. If the scanner captured the tabletop instead, also record the no-card result. Track extra shutters per physical copy alongside the field scores.

For a storage trial, include the collector number in the ground truth and record `storage_review` for each captured card. Use `automatic` for a copy that needed no help, `finish_only` when the only question was the finish, and `printing_check` when the collector had to identify the printing. Use `finish_first` while the finish answer could still lead to a printing check. Once the collector answers, record the actual review path and keep the original automatic fields. A labelled run reports the printing-check rate through all physical presentations and shows which cases still lack an outcome.

```json
{
  "presentations": [
    {
      "expected": {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "foil"},
      "impostor": {"name": "Elvish Mystic", "set": "m19"},
      "accepted": {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227"},
      "storage_review": "finish_only"
    },
    {"expected": null, "accepted": {}}
  ]
}
```

The first copy earned automatic name and exact printing credit. The collector supplied the finish, so it counts as a finish-only choice and the automatic foil reading is recorded as withheld. The second is an empty-guide control. For the clean-audit measure, assign each row an `audit_id` and list each completed ID in the top-level `complete_audits` array. A complete audit includes exactly 3,000 labelled physical card presentations plus all its extra shutter results. Record a duplicate automatic count as an additional row with the same audit ID, `"expected": null` and the name the scanner counted. Keep any unlabelled automatic names visible in the report until the ground truth is established.

To repeat the separate digital lighting, motion, reflection and framing comparisons, run `python scripts/eval_scan_robustness.py --cards 12 --out REPORT.json` on an installation with the public front cache. The report records the input frame hashes, available engines and scanner decisions.

### December 11 storage scan

An experienced Deck Lab user presented ten cards. The phone automatically photographed all ten and kept two views of each. The storage audit counted six copies immediately and asked the collector to resolve four. All ten final choices agreed with the previously photographed reference stack. The camera delivered 2160 × 3840 video at 15 frames per second. Household qualification also needs first-time use on a budget phone in dim indoor light.

One question asked about a finish when the identified printing came only in nonfoil. The two readings of the printed mark disagreed. The scanner now uses the catalogue when an identified edition has exactly one finish. The other three checks involved a stray collector number from outside the footer, a broken-up collector row and a name that extended beyond the usual title crop. Reading the collector text in place and checking marks across the two original exposures helped distinguish regular and date-stamped printings.

The motion recording also showed the instruction to rest the card on a table during ordinary handheld capture. The camera now leaves the hold-still instruction in place for the first two seconds of settling. Specific warnings about dark, blurred or reflective lettering can appear sooner. A camera that opens on an unreadably dark first card can show the lighting instruction and offer the shutter before it has seen an empty table.

| Linux replay, same ten presentations | Correct automatic names | Correct automatic editions | Correct complete copies | Wrong automatic counts |
|---|---:|---:|---:|---:|
| Recorded photos, previous → revised | 9 → 10 | 7 → 10 | 6 → 10 | 0 → 0 |
| Darker, smaller copies of those photos, previous → revised | 10 → 10 | 6 → 7 | 4 → 6 | 0 → 0 |

Names use the deck audit's automatic count decision. Editions and complete copies use the storage audit. Windows completed all ten original presentations both times. The second row uses the same exposures reduced to 634 pixels wide, scaled to 55% brightness, with deterministic noise (standard deviation 2.5 on an 8-bit scale) and JPEG quality 85. The scorer compared the first decision with the reference for that physical copy. These runs reuse saved images and bypass live handling, focus and shutter timing.

In the dim replay, a dark edge inside the card could be mistaken for its bottom edge, cutting off the collector number. The scanner can now check a nearby four-sided outline under adjusted contrast and then read the original pixels. On another copy both original photos showed a centred dot beside the same set, number and language. A wider text read added an impossible spelling of that set code. The scanner now retains the two measured marks for the identified edition. A real competing code or finish still needs a check.

Four copies still needed a person in this dim replay. One had the right edition and needed its finish. Two needed to distinguish regular and foil-only date-stamped editions. The fourth had conflicting collector numbers. For the first three, the next experiment is to retain a second view with a clearer finish mark and measure whether that identifies more copies without misclassifying genuine foils. The physical comparison still needs a budget phone in ordinary household lighting.

Across four recordings of this same ten-card stack, automatic complete copies rose from 24/40 to 29/40 on Linux and from 35/40 to 36/40 on Windows. Both withheld the extra empty-table capture. One physical presentation lacked a shutter image and stays in the denominator. Neither engine accepted a wrong name, edition or finish on the stack. In the separate Windows test with two different physical editions of the same card deliberately paired, the revised and preceding scanners both withheld the edition on 375/420 pairs and accepted one side on 45/420. These earlier totals combine finish and printing checks. The household printing-check target still needs a fresh physical trial.

A separate Linux replay exposed a false automatic two-letter card name on a textured table. With no corroborating collector number, such a short read from the fixed guide now needs evidence from the physical title bar or matching artwork. The revised scanner withheld every deck name on 20 generated table textures, including the one the previous version accepted.

### December 10 qualification

Three existing phone recordings contained 30 intended presentations of nine distinct printings. One intended card had no usable shutter image, and there was one extra shutter on the empty table. Each recognition engine saw the same retained pictures. Counts below include the missed presentation. The baseline is the preceding local scanner at `238e51d8`. “Complete” means the correct printing and finish could be recorded without intervention.

| Native OCR | Correct automatic names | Wrong automatic names | Correct set and number | Correct reflective | Explicitly correct nonfoil | Complete |
|---|---:|---:|---:|---:|---:|---:|
| Windows, baseline → revised | 27 → 27 / 30 | 1 → 0 | 25 → 26 / 30 | 3 → 4 / 6 | 21 → 21 / 24 | 24 → 25 / 30 |
| Linux Tesseract, baseline → revised | 27 → 25 / 30 | 0 → 0 | 23 → 20 / 30 | 3 → 3 / 6 | 18 → 16 / 24 | 21 → 19 / 30 |

Both revised engines withheld the empty table, rejected all 30 designated wrong-name and wrong-set alternatives, and made zero false reflective calls on the 24 nonfoil presentations. All six foil presentations showed the same printing. Etched cards and new users still need physical qualification. Linux sent more genuine cards to review when the frames disagreed. It falls furthest short on fully automatic printing and finish. Replaying 3,185 recorded motion samples preserved all 31 baseline shutter times. The saved guide samples cannot show which new full-resolution exposure the revised selector would retain.

On 12 public digital fronts under nine repeatable capture conditions, the correct first name rose from 94/108 to 106/108 and correct automatic names from 50 to 54. Correct automatic sets stayed at 23/108. The baseline counted two printed labels among five no-card controls. The revised scanner withheld all five. There were zero wrong names among its 54 automatic counts. This repeated-front benchmark has no physical finish labels and contains no complete 3,000-card audit.

## Compare cards per hour

**Storage audit stuck after the eighth card (2026-12-10).** The phone captured the first eight presentations automatically. After the eighth, it kept asking for removal while the camera showed the empty tabletop. The first manual shutter press at 111.1 seconds photographed the background. The last card also needed the manual shutter. The tabletop had already appeared between cards, but refocusing exposed enough texture for the detector to treat it as a possible partial card.

On the recorded motion, the revised detector kept the first eight shutter times. It recognized the empty guide at 82.8 seconds, 3.1 seconds after the eighth automatic shutter, and captured the next presentation at 93.7 seconds. The same card left the guide and was presented again during troubleshooting, producing another shutter in replay. The final card triggered at 180.5 seconds, before its recorded manual press at 182.6 seconds. This measures shutter decisions on the retained frames. A new phone run is needed to measure the resulting photos and recognition. The 21-copy pose trial and 420-pair swap trial below retained their previous results.

**Repeat ten-card phone run (2026-12-10).** The same labelled stack went through intake in 127 seconds. The phone captured ten copies and automatically staged two. On the earlier storage run it captured ten and automatically counted four in 124 seconds. Feeding the recorded responses into either interface gave the same first-pass results. Running the earlier and deployed Linux recognizers on the newer photos also produced the same two automatic decisions.

With the revised recognizer, Linux and Windows each automatically identified eight of the ten newer captures with the correct name, printing and finish. Both engines correctly counted all ten earlier captures in replay and sent deliberately mismatched frames to review. They retained every first-pass decision and automatic finish on the 21 physical copies, 20 reference images and six promo checks described below.

On the newer run, one card extended below the fixed camera guide. Replaying its outline positions showed that the revised capture crop would include the lower edge. The saved photos contain only the original crop, so the effect of keeping those extra pixels needs another phone run.

**Ten-capture storage replay (2026-12-10).** The household recording contained ten captures with two original photos each. Six captures needed a first-pass check on the phone. Replaying those photos through Linux Tesseract, artwork recognition and the mixed-finish storage scanner reproduced all ten original decisions. After the collector-text and finish changes, Linux and Windows both counted all ten automatically. Every name, set, collector number and finish matched the separately labelled stack. Pairing the primary photo of one card with the alternate photo of another still sent the capture to review on both systems. The replay measures recognition and review. Time handling the stack, missed presentations and duplicate captures still need the physical trial below.

Both engines also retained their previous decisions on the 21 labelled physical Sol Ring copies and 20 clean or transformed reference images described below. Windows correctly counted 15 of the 21 copies and 8 of the 20 reference images automatically. Linux correctly counted 11 and 3 respectively. Three genuine promo references, including a foil-only promo-pack card with a printed dot, went to review in both single-photo and two-frame tests on each engine.

**Capture on opening the camera (2026-12-08).** A replay opened the guide directly on each of 21 physical Sol Ring copies. All 21 first poses triggered a capture. Chromium supplied the production guide crops. The trial held each of the 307 photographed poses for 1.35 seconds using 90 ms frame intervals. It produced no extra captures as the same copy moved or tilted, and none on the 13 non-card controls. In a separate swap test, 416 of 420 pairs of different cards produced both captures with another scene between them. Starting on the first card matched the earlier result with an explicitly calibrated background. Three recorded phone motion traces also captured one card each when replayed with automatic detection. These measurements cover shutter timing and duplicate prevention. The storage trial below measures which captured cards need a person to identify the printing or finish. [Labelled camera frames](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14)

**Storage first-pass baseline (2026-12-08).** In a household phone run, 12 of 19 captured cards needed some form of help (63.2%). The screenshot contains the queue but no camera frames or breakdown of printing checks and finish-only choices. For the repeat trial, track each physical copy through review and compare every automatically counted name, printing and finish with the labelled stack. The current target allows at most one manual printing check on 19 physical copies, or nine on 100. Record finish-only choices, misses, duplicates and incorrect automatic entries separately.

**Finish accuracy (2026-12-08).** Track incorrect automatic finishes separately from cards that asked for a choice. When an identified printing offers several finishes, the scanner checks the second camera frame when available. A clear printed symbol beside matching collector details can settle a finish. The scanner can also corroborate a centered dot or star glyph across two distinct images of the same printing. In a Tesseract crop experiment, even two different photographs of a centered dot produced an ASCII asterisk in both. Asterisks alone therefore leave the finish unconfirmed. A premium mark still leaves a choice if the edition comes in both foil and etched. The handheld comparison should include verified foils and non-foils for the same edition and record the OCR engine used. [Audit controls](../README.md#scan-to-audit-a-deck-or-storage-section)

On Windows, 21 physical Sol Ring copies with the same artwork went from 21 first-pass checks to six (28.6%) with the mixed-finish storage settings. Each copy supplied its first two chronological public keyframes. All 15 automatically counted editions matched their independent labels and each has only one catalogued finish. The photographs were preselected for clarity, and the two frames can be farther apart than an actual phone burst. In particular, the earlier scanner had treated the newly framed Mystery Booster 2 Sol Ring as a possible stamped reproduction of multiple earlier printings. [Labelled physical copies](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14) · [Mystery Booster 2 treatments](https://magic.wizards.com/en/news/feature/whats-inside-mystery-booster-2)

The existing 20-set reference sample went from 18 first-pass storage checks to 12. Ten inputs were clean JPEGs and ten had simulated blur, tilt and table margins. All eight automatically counted editions matched. Six of the remaining checks involved a possible stamped reprint. These results predate the separate counts for printing checks and finish-only choices.

**Automatic printing recovery (2026-12-08).** Two scanner recordings and the camera image inside a phone screenshot were replayed through recognition and the collection, deck and storage scanner interfaces. All three staged the expected edition without a set choice on Windows OCR and Linux Tesseract with artwork recognition. The Linux run also passed with the optional set registry removed. With only Tesseract and Pillow, the screenshot still yielded its literal set code and number. One recording with a missed title still needed a name check. These replays cover the recognition and review decision. A new live phone session is needed to measure elapsed time with the physical stack.

A separate Linux intake replay used the 47 ordinary card entries in the [public reference panel](../tests/fixtures/set-review-originals.jsonl). The panel emphasizes difficult editions. It includes 32 entries without a printed set code and 24 without an expansion symbol. Automatic identification rose from seven correct editions to eight. The remaining 39 went to review, with zero incorrect automatic selections. Two editions newly resolved, while an uncertain code on a Friday Night Magic promo sent a previously automatic edition to review.

**Handheld capture after a background change (2026-12-08).** A 30-second phone recording began while the scanner was waiting for the previous card to leave. It stayed there for all 326 frames. The earlier recording omitted the previous card’s appearance, so the replay tool used low-detail frames without an outline to infer its removal. The replay then captured the next card once, at 9.7 seconds. The live scanner compares against the captured card. If that sample is unavailable, as it can be after a retry, the collector can clear the guide over the original mat or a plain surface, or tap **Capture next card** with the next copy in view.

With simulated camera movement applied to public photos, the scanner captured the first presentation of all 21 physical Sol Ring copies. Moving those copies through 307 recorded poses, including partly out of the guide, produced zero extra captures. Switching between two copies with a different textured scene in between succeeded in 354 of 420 simulated swaps. The remaining 66 stayed waiting for removal. None of the intervening scenes triggered a capture. The next phone trial should check the same transitions with consecutive physical copies. [Labelled camera frames](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14)

**Physical border and footer (2026-12-08).** On a handheld storage-audit screenshot, the preview followed the printed rules panel and left the footer outside its outline. The revised detector searches across a visible dark rim for its outer edge. In Chrome, the first labelled frame for each of 21 different physical Sol Ring copies reached at least 90% intersection over union with the labelled card area, up from 15 of 21. Across all 307 frames from those copies, 267 reached 90%, up from 220. On 15 vintage photos, the number of outlines covering both sampled positions in the lower-left footer rose from seven to nine. Those positions were 8% and 23% across and 96.5% down the reference-aligned card. The same two of 13 non-card controls produced outlines. These checks measure the purple outline. OCR uses the full rectangular guide. [Labelled camera frames](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14) · [Vintage card photos](https://github.com/amscotti/MTG_identifier/tree/f35629bfde17739778cff80fa218ed0589778e47/Unidentified)

**Live outline (2026-12-07).** In desktop Chrome the outline overlapped the labelled card area by at least 80% (intersection over union) on the first frame of all 21 physical Sol Ring copies. Across all 307 frames, 252 of 259 fully inside the search region and 27 of 48 partly outside met that threshold. These frames use a white background and were selected for sharpness. On a separate set of 15 vintage-card close-ups with sleeves and reflections, 12 met the same threshold against corners estimated by aligning reference scans. Two of 13 non-card control images also produced an outline. The outline is a framing cue. Card identification and counting still use the scan result. Try it with the household’s playmat and handheld phone during the physical trial. [Labelled camera frames](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14) · [Vintage card photos](https://github.com/amscotti/MTG_identifier/tree/f35629bfde17739778cff80fa218ed0589778e47/Unidentified)

**Two views of one copy (2026-12-06).** The Windows recognizer read the first two chronological public keyframes for each of the same 21 Sol Ring copies described above. Using only the first frame produced four correct strong edition matches, zero wrong matches and 17 unresolved copies. Retrying an uncertain read with the second frame produced six correct matches, zero wrong matches and 15 unresolved copies. Median server recognition time rose from 0.13 to 0.27 seconds. These are OCR and recognition results for one physical copy per edition. The source keyframes were already filtered for blur and the paired frames were a median of 60 source frames apart. A handheld phone trial is still needed to measure how it chooses frames within a short burst and how many reviewed copies a person records per hour. [Public source frames](https://huggingface.co/datasets/HanClinto/solring-eval/tree/11f4c7ba2201dfc67df88093ed49ca8013f23b14)

The December 6 household trial reported continued difficulty with a phone, a MacBook Air camera and a separate webcam. On the phone, one hand held the device and the other held the card. Follow-up choices required scrolling, and a previous card's green result stayed visible while capture was disabled. Include this handheld setup in the next trial. Check whether someone can present two successive copies and resolve an earlier partial read without losing their place. [Hands-free controls](../README.md#scan-a-stack-or-binder-page)

In the disposable Chromium storage audit, with three copies counted and one to check, the December 7 phone overlay increased the visible card guide from 152 × 213 to 208 × 291 CSS pixels at 320 × 568. At 393 × 700 it grew from 249 × 348 to 304 × 425, and at 393 × 852 from 318 × 444 to 339 × 473. These measurements describe the guide on screen with a synthetic portrait feed. [Browser fixture](../ui_review/README.md)

On the phone, start one run from **Scan** and another from **Audit box** on a deck. With one hand holding the phone, present two identical copies and a same-art reprint. Use the tray to check the earlier printing, then return to the camera and present the next card. Record any missed or doubled copies and whether you had to set down the phone. Include the time spent reviewing the final count.

For a loose box, compare handheld auto-capture, a fixed phone or webcam, individual photos, and four cards laid out for one photo or flatbed scan. For a binder, also time a full page with the cards already in their pockets. [ManaBox scanning](https://manabox.app/guides/scanner/getting-started/) and [single-binder CSV export](https://manabox.app/guides/collection/import-export/) give an existing route into Deck Lab to time alongside them.

1. Prepare a known list of 100 eligible physical copies with printing, finish and quantity. Include adjacent identical copies, same-art reprints, sleeves, foils, older cards and a double-faced card counted once. For binder pages, note the occupied pockets and count any copies behind the visible card. Ordinary basic lands that Deck Lab skips can be recorded separately.
2. Give each method a practice batch, then time the same cards twice, varying the order of the methods. Use fresh disposable collections for the timed imports. Import adds quantities, so a repeated trial in the original collection would add the cards again.
3. Start a wall clock with the stack or binder on the table. Include setup, laying out or feeding, capture, retries, printing and finish corrections, CSV transfer when used, review, saving, checking the result against the known list, and returning the cards to storage. Record correction time, manual printing checks and finish-only choices separately. For a flatbed or feeder, include the time spent producing the image files before opening Deck Lab and distinguish elapsed time from hands-on time.
4. Compare the saved quantities for each printing and finish with the known list. Count the correctly recorded physical copies once, plus any missing copies, extra copies or incorrect printings/finishes. Calculate **verified copies per hour** as correct copies × 3,600 ÷ elapsed seconds. Record the method, device and batch size beside the result.

Deck Lab reports copies saved per hour for the open scan session. The physical trial measures the complete job and can catch mistakes invisible to the receipt, such as two identical copies counted as one. A target of 1,000 verified copies/hour gives six minutes for a 100-card pile, or 14.4 seconds per four-card grid including handling and checking. This is a timing target. Results on real cards are still pending.
