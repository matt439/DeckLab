# Scanning cards: the recognition spike (E7-S32, 2026-10-28)

E7-S32 wants Scan cards on the Collection page: photograph a card with a phone, get its printing, review a pending list, add it as one change. Its first slice was this spike: is recognition practical for Deck Lab, with no build step and standard-library Python? Short answer: **yes, for modern cards, by reading the text on the PC with Windows' own OCR engine**. The prototype is `decklab/lib/scan.py` (`python -m decklab.lib.scan PHOTO`), tested by `decklab/tests/test_scan.py`.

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

## Compare cards per hour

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
3. Start a wall clock with the stack or binder on the table. Include setup, laying out or feeding, capture, retries, printing and finish corrections, CSV transfer when used, review, saving, checking the result against the known list, and returning the cards to storage. Record correction time separately. For a flatbed or feeder, include the time spent producing the image files before opening Deck Lab and distinguish elapsed time from hands-on time.
4. Compare the saved quantities for each printing and finish with the known list. Count the correctly recorded physical copies once, plus any missing copies, extra copies or incorrect printings/finishes. Calculate **verified copies per hour** as correct copies × 3,600 ÷ elapsed seconds. Record the method, device and batch size beside the result.

Deck Lab reports copies saved per hour for the open scan session. The physical trial measures the complete job and can catch mistakes invisible to the receipt, such as two identical copies counted as one. A target of 1,000 verified copies/hour gives six minutes for a 100-card pile, or 14.4 seconds per four-card grid including handling and checking. This is a timing target. Results on real cards are still pending.
