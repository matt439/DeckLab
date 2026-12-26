"""Unit tests for Deck Lab Scanner PWA JavaScript modules, worker pipeline, and Service Worker."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from decklab.lib.interop import manabox
from scripts import build_scanner_pwa_assets as builder


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is required for scanner PWA JS checks")
class TestScannerPwaJavaScript(unittest.TestCase):
    def _run_node(self, script):
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.fail(f"Node test failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc.stdout

    def test_node_syntax_check_app_and_worker(self):
        js_paths = [
            *(PWA_DIR / name for name in builder.STATIC_FILES if name.endswith(".js")),
            *(builder.CAMERA_SRC_DIR / name for name in builder.CAMERA_FILES if name.endswith(".js")),
        ]
        for path in js_paths:
            proc = subprocess.run(
                [NODE, "--check", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"node --check failed on {path.name}: {proc.stderr}")

    def test_manabox_csv_export_matches_python_interop(self):
        app_url = (PWA_DIR / "app.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{ MANABOX_COLUMNS, exportManaboxCsv, mergeScanIntoSession }} from {json.dumps(app_url)};
        const items = [
          {{
            name: 'Teysa, Orzhov Scion',
            set: 'gpt',
            set_name: 'Guildpact, "Classic"',
            collector_number: '134',
            finish: 'nonfoil',
            rarity: 'rare',
            quantity: 2,
            scryfall_id: '9eb856e6-8f63-4048-9818-cc3e65748855',
            lang: 'en',
          }},
          {{
            name: 'Sol Ring',
            set: 'cmm',
            set_name: 'Commander Masters',
            collector_number: '97',
            finish: 'foil',
            rarity: 'uncommon',
            quantity: 1,
            scryfall_id: '33333333-3333-3333-3333-333333330097',
            lang: 'en',
          }},
          {{
            name: 'Arcane Signet',
            set: 'cmr',
            set_name: 'Commander Legends',
            collector_number: '697',
            finish: 'etched',
            rarity: 'common',
            quantity: 3,
            scryfall_id: '55555555-5555-5555-5555-555555550697',
            condition: 'lightly_played',
            lang: 'de',
          }},
        ];
        const csv = exportManaboxCsv(items);
        let sess = [];
        let merged = mergeScanIntoSession(sess, items[1]);
        merged = mergeScanIntoSession(merged.session, items[1]);
        assert.equal(merged.session.length, 1);
        assert.equal(merged.session[0].quantity, 2);
        console.log(JSON.stringify({{ columns: MANABOX_COLUMNS, csv }}));
        """
        out = json.loads(self._run_node(script))
        self.assertEqual(tuple(out["columns"]), manabox.MANABOX_COLUMNS)
        parsed = manabox.parse_manabox_csv(out["csv"], lookup={})
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual(parsed["total_copies"], 6)
        self.assertEqual(len(parsed["items"]), 3)
        self.assertEqual(parsed["items"][0]["name"], "Teysa, Orzhov Scion")
        self.assertEqual(parsed["items"][0]["set_name"], 'Guildpact, "Classic"')
        self.assertEqual(parsed["items"][0]["finish"], "nonfoil")
        self.assertEqual(parsed["items"][1]["finish"], "foil")
        self.assertEqual(parsed["items"][2]["finish"], "etched")
        self.assertEqual(parsed["items"][2]["condition"], "light_played")
        self.assertEqual(parsed["items"][2]["language"], "de")

    def test_worker_ctc_foil_dot_homography_and_ranker(self):
        worker_url = (PWA_DIR / "worker.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{
          scoreLogprobs,
          greedyDecode,
          dotMetrics,
          isCompactDot,
          analyzeSeparatorRow,
          computeHomography,
          warpPerspectiveRgba,
          softmaxTemperature,
          bindCatalogue,
          classifySetScores,
          footerIdentity,
          rankCandidatePrintings,
        }} from {json.dumps(worker_url)};

        const alphabet = ["", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/·-*. ", " "];
        function makeEmission(text, peak = 0.96, pad = 4) {{
          const c2i = new Map(alphabet.map((ch, i) => [ch, i]));
          const seq = [];
          for (const ch of text) {{ seq.push(0); seq.push(c2i.get(ch)); }}
          for (let i = 0; i < pad; i++) seq.push(0);
          const vocab = alphabet.length;
          const other = (1 - peak) / Math.max(1, vocab - 1);
          const data = new Float64Array(seq.length * vocab);
          for (let t = 0; t < seq.length; t++) {{
            for (let c = 0; c < vocab; c++) {{
              data[t * vocab + c] = Math.log(c === seq[t] ? peak : other);
            }}
          }}
          return {{ data, steps: seq.length, vocab }};
        }}

        // 1. Constrained CTC decoding matches FDN 681 over SOM 205 cleanly.
        const paper = [
          {{ set: "fdn", collector_number: "681", name: "Steel Hellkite" }},
          {{ set: "som", collector_number: "205", name: "Steel Hellkite" }},
        ];
        const codeLp = makeEmission("FDN·EN");
        const numLp = makeEmission("R 0681");
        assert.equal(greedyDecode(codeLp.data, codeLp.steps, codeLp.vocab, alphabet), "FDN·EN");
        const ctc = scoreLogprobs([codeLp], [numLp], alphabet, paper, null, {{ setSizes: {{ fdn: [730] }} }});
        assert.equal(ctc.accepted, true);
        assert.deepEqual(ctc.top1, ["fdn", "681"]);
        assert.equal(ctc.language, "en");
        assert.ok(ctc.margin > 5.0);

        // Pre-2023 fraction "002/274 C" works with MTGJSON setSizes.
        const fracCtc = scoreLogprobs(
          [makeEmission("M21·EN")],
          [makeEmission("002/274 C")],
          alphabet,
          [
            {{ set: "m21", collector_number: "2", name: "Opt" }},
            {{ set: "xln", collector_number: "65", name: "Opt" }},
          ],
          null,
          {{ setSizes: {{ m21: [274] }} }},
        );
        assert.equal(fracCtc.accepted, true);
        assert.deepEqual(fracCtc.top1, ["m21", "2"]);

        // 2. Foil star ★ vs nonfoil dot • geometry analyzer.
        function renderFooterRow(kind) {{
          const w = 220, h = 44;
          const gray = new Uint8Array(w * h).fill(245);
          const fillRect = (x0, y0, x1, y1, val = 20) => {{
            for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) gray[y * w + x] = val;
          }};
          // Left set-code bars ("FDN"): 3 tall letters, height 28 (y=8..36)
          fillRect(10, 8, 28, 36);
          fillRect(34, 8, 52, 36);
          fillRect(58, 8, 76, 36);
          // Right language bars ("EN"): 2 tall letters, height 28 (y=8..36)
          fillRect(126, 8, 144, 36);
          fillRect(150, 8, 168, 36);
          // Centered separator around (cx=101, cy=22)
          const cx = 101, cy = 22;
          if (kind === "dot") {{
            const r = 6.2;
            for (let y = 14; y <= 30; y++) {{
              for (let x = 93; x <= 109; x++) {{
                if (Math.hypot(x - cx, y - cy) <= r) gray[y * w + x] = 18;
              }}
            }}
          }} else {{
            // 5-pointed star ★ with crisp points (outer R=8.8, inner r=3.3)
            const outerR = 8.8, innerR = 3.3;
            const poly = [];
            for (let k = 0; k < 10; k++) {{
              const ang = -Math.PI / 2 + (k * Math.PI) / 5;
              const rad = (k % 2 === 0) ? outerR : innerR;
              poly.push([cx + rad * Math.cos(ang), cy + rad * Math.sin(ang)]);
            }}
            const inside = (px, py) => {{
              let c = false;
              for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {{
                const [xi, yi] = poly[i], [xj, yj] = poly[j];
                if (((yi > py) !== (yj > py)) && (px < ((xj - xi) * (py - yi)) / (yj - yi) + xi)) c = !c;
              }}
              return c;
            }};
            for (let y = 10; y <= 34; y++) {{
              for (let x = 89; x <= 113; x++) {{
                if (inside(x + 0.5, y + 0.5)) gray[y * w + x] = 18;
              }}
            }}
          }}
          return {{ gray, w, h }};
        }}

        const dotRow = renderFooterRow("dot");
        const dotRes = analyzeSeparatorRow(dotRow.gray, dotRow.w, dotRow.h);
        assert.equal(dotRes.finish, "nonfoil", `expected nonfoil dot, got ${{JSON.stringify(dotRes)}}`);
        assert.equal(dotRes.mark, "dot");
        assert.equal(isCompactDot(dotRes.metrics), true);

        const starRow = renderFooterRow("star");
        const starRes = analyzeSeparatorRow(starRow.gray, starRow.w, starRow.h);
        assert.equal(starRes.finish, "foil", `expected foil star, got ${{JSON.stringify(starRes)}}`);
        assert.equal(starRes.mark, "star");
        assert.equal(isCompactDot(starRes.metrics), false);
        assert.ok(starRes.metrics.star5 > 0.055, `star5 too low: ${{starRes.metrics.star5}}`);

        // 3. Perspective homography warp recovers rotated corner pixels cleanly.
        const src = new Uint8Array(20 * 20 * 4);
        for (let y = 0; y < 20; y++) for (let x = 0; x < 20; x++) {{
          const p = (y * 20 + x) * 4;
          src[p] = x * 10; src[p + 1] = y * 10; src[p + 2] = 50; src[p + 3] = 255;
        }}
        const hMat = computeHomography([[0, 0], [10, 0], [10, 10], [0, 10]], [[4, 4], [14, 4], [14, 14], [4, 14]]);
        const warped = warpPerspectiveRgba(src, 20, 20, hMat, 10, 10, true);
        assert.equal(warped[0], 40);
        assert.equal(warped[1], 40);

        // 4. Set model softmax + catalogue binding + printing ranker.
        const reg = {{
          schema: 1,
          sets: {{
            fdn: {{ footer: {{ status: "own", families: ["fdn"] }}, symbol: {{ status: "own", families: ["fdn"] }} }},
            som: {{ footer: {{ status: "own", families: ["som"] }}, symbol: {{ status: "own", families: ["som"] }} }},
          }},
          symbol_assets: {{ fdn: {{ label: "sym_fdn" }}, som: {{ label: "sym_som" }} }},
        }};
        const codeMeta = bindCatalogue({{
          labels: ["_unreadable", "fdn", "som"],
          temperature: 1.0,
          min_confidence: 0.7,
          aliases: {{ fdn: ["fdn"], som: ["som"] }},
        }}, reg, "code");
        const probs = softmaxTemperature(new Float32Array([-3, 4.2, -1]), codeMeta.labels, codeMeta.temperature);
        const setClass = classifySetScores({{ code: probs }}, {{ code: codeMeta }});
        assert.deepEqual(setClass.votes.code, ["fdn"]);

        const db = {{
          names: ["Steel Hellkite"],
          illustrations: ["art-1"],
          sets: {{ fdn: "Foundations", som: "Scars of Mirrodin" }},
          rows: [
            [0, "fdn", "681", 3, "id-fdn", 0, "", "rare", "en"],
            [0, "som", "205", 3, "id-som", 0, "", "rare", "en"],
          ],
          by_name: {{ "steel hellkite": [0, 1] }},
          by_illustration: [[0, 1]],
        }};
        const illusIdx = new Map([["art-1", 0]]);
        const ranked = rankCandidatePrintings({{
          artCandidates: [{{ name: "Steel Hellkite", illustration_id: "art-1", score: 0.92 }}],
          titleMatchName: "",
          ctcResult: ctc,
          greedyCode: "fdn",
          greedyNumber: "681",
          setVotes: setClass.votes,
          foilResult: starRes,
          printingsDb: db,
          illusIndex: illusIdx,
          registry: reg.sets,
        }});
        assert.equal(ranked.set, "fdn");
        assert.equal(ranked.collector_number, "681");
        assert.equal(ranked.finish, "foil");
        assert.equal(ranked.scryfall_id, "id-fdn");
        assert.equal(ranked.confidence, "exact");

        // 5. Prototype property names (e.g. OCR reading "constructor" or "toString") must never crash.
        for (const protoKey of ["constructor", "toString", "__proto__", "valueOf"]) {{
          assert.deepEqual(footerIdentity(protoKey, "001", reg.sets), [[protoKey.toLowerCase()], "001"]);
          const protoRanked = rankCandidatePrintings({{
            artCandidates: [{{ name: protoKey, illustration_id: "", score: 0.7 }}],
            titleMatchName: protoKey,
            ctcResult: null,
            greedyCode: protoKey,
            greedyNumber: "1",
            setVotes: {{ code: [], symbol: [] }},
            foilResult: {{ finish: "unknown", mark: "none" }},
            printingsDb: db,
            illusIndex: illusIdx,
            registry: reg.sets,
          }});
          assert.equal(protoRanked, null);
        }}
        console.log("ALL_JS_OK");
        """
        out = self._run_node(script)
        self.assertIn("ALL_JS_OK", out)
        # Ensure fetchCachedBytes reads ArrayBuffer once rather than resp.clone() (avoids iOS Safari tee spike).
        worker_src = (PWA_DIR / "worker.js").read_text(encoding="utf-8")
        self.assertNotIn("resp.clone()", worker_src)

    def test_live_scanner_pipeline_and_pick_better(self):
        app_url = (PWA_DIR / "app.js").resolve().as_uri()
        scripts_to_load = [
            str((builder.CAMERA_SRC_DIR / name).resolve())
            for name in builder.CAMERA_FILES
            if name.endswith(".js")
        ]
        script = f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";
        import {{ pickBetterScan }} from {json.dumps(app_url)};

        // 1. Load camera/shim.js + all 5 live scanner scripts in exact browser order.
        class MockNode {{
          constructor(tag) {{
            this.tagName = String(tag).toUpperCase();
            this.children = [];
            this.attrs = new Map();
            this.dataset = {{}};
            this.style = {{ setProperty() {{}} }};
            this.classList = {{
              add() {{}}, remove() {{}}, toggle() {{}}, contains() {{ return false; }},
            }};
            this.hidden = false;
            this.disabled = false;
            this.textContent = "";
            this.isConnected = true;
            this.parentNode = null;
          }}
          setAttribute(k, v) {{ this.attrs.set(k, String(v)); if (k === "hidden") this.hidden = true; }}
          getAttribute(k) {{ return this.attrs.has(k) ? this.attrs.get(k) : null; }}
          removeAttribute(k) {{ this.attrs.delete(k); if (k === "hidden") this.hidden = false; }}
          addEventListener() {{}}
          removeEventListener() {{}}
          append(...nodes) {{
            for (const n of nodes) {{
              if (n && typeof n === "object") n.parentNode = this;
              this.children.push(n);
            }}
          }}
          insertBefore(node, ref) {{
            if (node && typeof node === "object") node.parentNode = this;
            const i = this.children.indexOf(ref);
            if (i >= 0) this.children.splice(i, 0, node);
            else this.children.push(node);
          }}
          replaceChildren(...nodes) {{ this.children = []; this.append(...nodes); }}
          querySelector() {{ return null; }}
          contains() {{ return false; }}
          focus() {{}}
        }}

        const storageMap = new Map();
        const mockWindow = {{
          isSecureContext: true,
          localStorage: {{
            getItem: (k) => (storageMap.has(k) ? storageMap.get(k) : null),
            setItem: (k, v) => storageMap.set(k, String(v)),
            removeItem: (k) => storageMap.delete(k),
          }},
          addEventListener() {{}},
          removeEventListener() {{}},
        }};
        const mockDocument = {{
          hidden: false,
          activeElement: null,
          createElement: (tag) => new MockNode(tag),
          createElementNS: (_, tag) => new MockNode(tag),
          addEventListener() {{}},
          removeEventListener() {{}},
        }};
        const sandbox = {{
          window: mockWindow,
          document: mockDocument,
          navigator: {{ mediaDevices: {{ getUserMedia: async () => ({{ getTracks: () => [], getVideoTracks: () => [] }}) }} }},
          Node: MockNode,
          performance,
          setTimeout,
          clearTimeout,
          Math, Number, Array, Set, Map, WeakSet, Promise, Error, Object, String, Boolean,
          Uint8Array, Uint16Array, Uint32Array, Int8Array, Int16Array, Float64Array,
        }};
        sandbox.globalThis = sandbox;
        const ctx = vm.createContext(sandbox);
        for (const filePath of {json.dumps(scripts_to_load)}) {{
          vm.runInContext(fs.readFileSync(filePath, "utf8"), ctx, {{ filename: filePath }});
        }}

        // 2. Verify all live scanner globals loaded cleanly and pruned helpers are absent.
        const globals = vm.runInContext(`({{
          hasDetector: typeof ColScanLiveDetector === "function",
          hasOutline: typeof ColScanOutline === "function",
          hasLive: typeof colScanLive === "function",
          hasQuality: typeof colLiveTextQuality === "function",
          hasCues: typeof colScanCues === "function",
          hasLease: typeof createScannerCameraLease === "function",
          hasDebug: typeof colScanDebug !== "undefined",
          hasFooterCrop: typeof colScanFooterCrop !== "undefined",
          hasDeferReview: typeof colScanDeferReviewEnabled !== "undefined",
          hasRetryHint: typeof colScanObserveRetryHint !== "undefined",
          hasPhotoBase64: typeof colScanPhotoBase64 !== "undefined",
          width: COL_LIVE_WIDTH,
          height: COL_LIVE_HEIGHT,
        }})`, ctx);
        assert.equal(globals.hasDetector, true);
        assert.equal(globals.hasOutline, true);
        assert.equal(globals.hasLive, true);
        assert.equal(globals.hasQuality, true);
        assert.equal(globals.hasCues, true);
        assert.equal(globals.hasLease, true);
        assert.equal(globals.hasDebug, false);
        assert.equal(globals.hasFooterCrop, false);
        assert.equal(globals.hasDeferReview, false);
        assert.equal(globals.hasRetryHint, false);
        assert.equal(globals.hasPhotoBase64, false);
        assert.equal(globals.width, 40);
        assert.equal(globals.height, 56);

        // 3. Drive ColScanLiveDetector through learn-surface -> card settle -> capture -> latch -> unlatch.
        const states = vm.runInContext(`(() => {{
          const det = new ColScanLiveDetector();
          det.reset();
          const W = COL_LIVE_WIDTH, H = COL_LIVE_HEIGHT;
          const empty = new Uint8Array(W * H).fill(210);
          // Learn plain desk background over 3 frames (>= 160ms).
          det.advance(empty, 100);
          det.advance(empty, 200);
          det.advance(empty, 300);
          const learned = Boolean(det.empty);

          // Present a crisp dark-bordered Magic card with printed interior contrast inside the 40x56 guide.
          const card = new Uint8Array(W * H).fill(210);
          for (let y = 4; y < 52; y++) {{
            for (let x = 4; x < 36; x++) {{
              const onBorder = x < 6 || x >= 34 || y < 6 || y >= 50;
              card[y * W + x] = onBorder ? 18 : (((x * 3 + y * 5) % 2 === 0) ? 185 : 55);
            }}
          }}
          const s1 = det.advance(card, 400);
          const s2 = det.advance(card, 500);
          const s3 = det.advance(card, 600);
          // While card stays in guide, detector remains latched ("clear") and never double-fires.
          const held = det.advance(card, 700);
          // Removing card back to empty background unlatches (>= 80ms).
          det.advance(empty, 800);
          const cleared = det.advance(empty, 920);
          return {{ learned, s1, s2, s3, held, cleared, latchedAfterClear: det.latched }};
        }})()`, ctx);
        assert.equal(states.learned, true);
        assert.equal(states.s1, "steady");
        assert.equal(states.s2, "steady");
        assert.equal(states.s3, "capture");
        assert.equal(states.held, "clear");
        assert.equal(states.cleared, "waiting");
        assert.equal(states.latchedAfterClear, false);

        // 4. Verify colScanLive(...) constructs cleanly without pruned legacy hooks.
        const liveApi = vm.runInContext(`(() => {{
          const live = colScanLive({{
            isCurrent: () => true,
            canScan: () => true,
            canCapture: () => true,
            captureError: () => {{}},
            interrupted: () => {{}},
            submit: async () => "ok",
            feedback: {{ unlock() {{}}, attachCues() {{}}, capture() {{}}, ready() {{}}, closeLatest() {{}} }},
          }});
          return {{
            hasElement: Boolean(live.element),
            hasTray: Boolean(live.tray),
            hasStart: typeof live.start === "function",
            hasStop: typeof live.stop === "function",
            hasFinish: typeof live.finish === "function",
            hasWithdraw: typeof live.withdraw === "function",
            hasResumeReads: typeof live.resumeReads === "function",
            hasDebug: "debug" in live,
            hasModeSlot: "modeSlot" in live,
            hasPauseForRetry: "pauseForRetry" in live,
          }};
        }})()`, ctx);
        assert.deepEqual({{ ...liveApi }}, {{
          hasElement: true,
          hasTray: true,
          hasStart: true,
          hasStop: true,
          hasFinish: true,
          hasWithdraw: true,
          hasResumeReads: true,
          hasDebug: false,
          hasModeSlot: false,
          hasPauseForRetry: false,
        }});

        // 5. Verify pickBetterScan arbitration across all 4 confidence tiers (exact > high > review > low).
        const miss = {{ found: false, reason: "No card" }};
        const low = {{ found: true, confidence: "low", evidence: {{ ctcAccepted: false, artScore: 0.99 }} }};
        const review = {{ found: true, confidence: "review", evidence: {{ ctcAccepted: false, artScore: 0.72 }} }};
        const high = {{ found: true, confidence: "high", evidence: {{ ctcAccepted: false, artScore: 0.65 }} }};
        const exact = {{ found: true, confidence: "exact", evidence: {{ ctcAccepted: true, artScore: 0.60 }} }};
        const exactBetterArt = {{ found: true, confidence: "exact", evidence: {{ ctcAccepted: true, artScore: 0.94 }} }};
        assert.equal(pickBetterScan(miss, low), low);
        assert.equal(pickBetterScan(low, miss), low);
        assert.equal(pickBetterScan(low, review), review);
        assert.equal(pickBetterScan(review, low), review);
        assert.equal(pickBetterScan(review, high), high);
        assert.equal(pickBetterScan(high, review), high);
        assert.equal(pickBetterScan(low, high), high);
        assert.equal(pickBetterScan(high, exact), exact);
        assert.equal(pickBetterScan(exact, exactBetterArt), exactBetterArt);
        console.log("LIVE_PIPELINE_OK");
        """
        out = self._run_node(script)
        self.assertIn("LIVE_PIPELINE_OK", out)
        worker_src = (PWA_DIR / "worker.js").read_text(encoding="utf-8")
        self.assertIn("api.env.wasm.numThreads = 1;", worker_src)
        self.assertIn('executionProviders: ["wasm"]', worker_src)
        self.assertIn("fetchManifestOfflineSafe", worker_src)
        sw_src = (PWA_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn("decklab-scanner-shell-", sw_src)
        self.assertNotIn("decklab-scanner-pwa-v1", sw_src)

    def test_refresh_shell_cache_atomic_and_offline_safe(self):
        app_url = (PWA_DIR / "app.js").resolve().as_uri()
        sw_path = str((PWA_DIR / "sw.js").resolve())
        script = f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";
        import {{ requestShellRefresh }} from {json.dumps(app_url)};

        const baseHref = "https://example.com/scanner/";
        const store = new Map();
        const cacheMap = (name) => {{
          if (!store.has(name)) store.set(name, new Map());
          const entries = store.get(name);
          return {{
            async put(req, resp) {{ entries.set(new URL(typeof req === "string" ? req : req.url, baseHref).href, resp); }},
            async match(req) {{ return entries.get(new URL(typeof req === "string" ? req : req.url, baseHref).href); }},
            async keys() {{ return Array.from(entries.keys(), (url) => ({{ url }})); }},
            async delete(req) {{ return entries.delete(typeof req === "string" ? new URL(req, baseHref).href : req.url); }},
            async addAll(list) {{ for (const r of list) await this.put(r, {{ ok: true }}); }},
          }};
        }};
        const listeners = {{}};
        let offline = false;
        const fetchCalls = [];
        const makeResp = (body) => ({{
          ok: true, status: 200, body,
          clone() {{ return makeResp(body); }},
          async json() {{ return JSON.parse(body); }},
        }});
        const sandbox = {{
          URL, Set, Map, Promise, Error, Object, String, Boolean, Array,
          self: {{
            location: {{ href: baseHref, origin: "https://example.com" }},
            addEventListener: (ev, fn) => {{ listeners[ev] = fn; }},
            skipWaiting: async () => {{}},
            clients: {{ claim: async () => {{}} }},
          }},
          caches: {{
            open: async (name) => cacheMap(name),
            keys: async () => Array.from(store.keys()),
            delete: async (name) => store.delete(name),
          }},
          fetch: async (url, init) => {{
            fetchCalls.push({{ url, cache: init?.cache }});
            if (offline) throw new Error("Network offline");
            if (url === "./assets/manifest.json") {{
              return makeResp(JSON.stringify({{ schema: 1, ort: {{ files: {{ wasm: {{ path: "assets/ort/ort.wasm.min.mjs" }} }} }} }}));
            }}
            return makeResp(`fresh:${{url}}`);
          }},
        }};
        vm.runInContext(fs.readFileSync({json.dumps(sw_path)}, "utf8"), vm.createContext(sandbox), {{ filename: "sw.js" }});

        // Pre-seed shell cache with a stale file that should be pruned on online refresh.
        const seedCache = await sandbox.caches.open("decklab-scanner-shell-v13");
        await seedCache.put("./stale-old-asset.js", makeResp("stale"));
        await seedCache.put("./index.html", makeResp("old-index"));

        const sendRefresh = () => {{
          const ch = new MessageChannel();
          const waited = [];
          const reply = new Promise((resolve) => {{ ch.port1.onmessage = (e) => {{ ch.port1.close(); resolve(e.data); }}; }});
          listeners.message({{ data: {{ type: "REFRESH_SHELL_CACHE" }}, ports: [ch.port2], waitUntil: (p) => waited.push(p) }});
          return Promise.all([reply, ...waited]).then(([res]) => res);
        }};

        // 1. Offline refresh fails cleanly WITHOUT wiping or mutating the working shell cache.
        offline = true;
        const offRes = await sendRefresh();
        assert.equal(offRes.ok, false);
        assert.equal((await seedCache.match("./index.html")).body, "old-index");
        assert.ok(await seedCache.match("./stale-old-asset.js"));

        // 2. Online refresh fetches all SHELL_FILES + ORT files with cache:"reload", updates cache, and prunes stale keys.
        offline = false;
        fetchCalls.length = 0;
        const onRes = await sendRefresh();
        assert.equal(onRes.ok, true);
        assert.equal(onRes.cacheName, "decklab-scanner-shell-v13");
        assert.ok(fetchCalls.length >= 22);
        assert.equal(fetchCalls.every((c) => c.cache === "reload"), true);
        assert.equal((await seedCache.match("./index.html")).body, "fresh:./index.html");
        assert.equal((await seedCache.match("./icons/apple-touch-icon.png")).body, "fresh:./icons/apple-touch-icon.png");
        assert.equal((await seedCache.match("./assets/ort/ort.wasm.min.mjs")).body, "fresh:./assets/ort/ort.wasm.min.mjs");
        assert.equal(await seedCache.match("./stale-old-asset.js"), undefined);

        // 3. app.js requestShellRefresh awaits MessageChannel reply and handles timeouts / null controller.
        const mockController = {{
          postMessage(msg, transfer) {{
            assert.equal(msg.type, "REFRESH_SHELL_CACHE");
            setTimeout(() => transfer[0].postMessage({{ ok: true, refreshed: 20 }}), 10);
          }},
        }};
        const ack = await requestShellRefresh(mockController, {{ timeoutMs: 500 }});
        assert.equal(ack.ok, true);
        assert.equal(ack.refreshed, 20);

        const hungController = {{ postMessage() {{}} }};
        const timedOut = await requestShellRefresh(hungController, {{ timeoutMs: 25 }});
        assert.equal(timedOut.ok, false);
        assert.equal(timedOut.timedOut, true);
        assert.equal((await requestShellRefresh(null)).skipped, true);
        console.log("REFRESH_SHELL_OK");
        """
        out = self._run_node(script)
        self.assertIn("REFRESH_SHELL_OK", out)
        app_src = (PWA_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("requestShellRefresh", app_src)
        self.assertNotIn("CLEAR_SHELL_CACHE", app_src)

    @unittest.skipUnless((PWA_DIR / "audit-engine.js").is_file(), "Requires audit-engine.js")
    def test_audit_ui_helpers_and_contract(self):
        audit_ui_url = (PWA_DIR / "audit-ui.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{
          AUDIT_STORAGE_KEY,
          displayFinish,
          safeFileSlug,
          formatAuditTrayOutcome,
          containerCtaSpec,
        }} from {json.dumps(audit_ui_url)};

        assert.equal(AUDIT_STORAGE_KEY, "decklab-scanner-pwa-audit-v1");
        assert.equal(displayFinish("nonfoil"), "normal");
        assert.equal(displayFinish("foil"), "foil");
        assert.equal(displayFinish("etched"), "etched");
        assert.equal(safeFileSlug("Commander: Atraxa / Superfriends!"), "commander-atraxa-superfriends");

        const matched = formatAuditTrayOutcome(
          {{ status: "matched", set: "cmm", collector_number: "97", finish: "foil", detail: "" }},
          "Live card 4",
        );
        assert.equal(matched.status, "added");
        assert.equal(matched.stateLabel, "✓ Matched #4");
        assert.equal(matched.detailText, "CMM #97 · foil");

        const mismatch = formatAuditTrayOutcome(
          {{ status: "printing_mismatch", set: "som", collector_number: "205", finish: "nonfoil", detail: "Expected FDN #681 normal" }},
          "Live card 5",
        );
        assert.equal(mismatch.status, "review");
        assert.equal(mismatch.stateLabel, "~ Printing differs #5");
        assert.equal(mismatch.detailText, "Expected FDN #681 normal");

        const moved = formatAuditTrayOutcome(
          {{ status: "moved", set: "cmm", collector_number: "97", finish: "nonfoil", detail: "Listed in Trade Binder" }},
          "Live card 6",
        );
        assert.equal(moved.status, "review");
        assert.equal(moved.stateLabel, "⇄ Moved #6");
        assert.equal(moved.detailText, "Listed in Trade Binder");

        const extra = formatAuditTrayOutcome(
          {{ status: "unlisted", set: "fdn", collector_number: "1", finish: "nonfoil", detail: "Not in ManaBox export" }},
          "Live card 7",
        );
        assert.equal(extra.status, "review");
        assert.equal(extra.stateLabel, "+ Extra #7");
        assert.equal(extra.detailText, "Not in ManaBox export");

        assert.equal(containerCtaSpec({{ countedTotal: 0, expectedTotal: 81 }}).primaryLabel, "Start Audit");
        assert.equal(containerCtaSpec({{ countedTotal: 47, expectedTotal: 81 }}).primaryLabel, "Resume");
        assert.equal(containerCtaSpec({{ countedTotal: 81, expectedTotal: 81 }}).primaryLabel, "Review & Sync");

        // Verify cleanShareMime strips ";charset=utf-8" for iOS Safari Web Share UTType matching.
        const appMod = await import({json.dumps((PWA_DIR / "app.js").resolve().as_uri())});
        assert.equal(appMod.cleanShareMime("text/csv;charset=utf-8"), "text/csv");
        assert.equal(appMod.cleanShareMime("text/plain;charset=utf-8"), "text/plain");
        assert.equal(appMod.cleanShareMime(""), "text/plain");

        // Verify >=6-container dashboard filter keeps the same <input> DOM node mounted across keystrokes.
        class FakeEl {{
          constructor(tag) {{
            this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {{}}; this.listeners = {{}};
            this.style = {{ cssText: "" }}; this.className = ""; this.value = ""; this._text = "";
            this.classList = {{ add() {{}}, remove() {{}} }};
          }}
          set textContent(v) {{ this._text = String(v ?? ""); this.children = []; }}
          get textContent() {{ return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); }}
          setAttribute(k, v) {{ this.attrs[k] = String(v); }}
          addEventListener(ev, fn) {{ (this.listeners[ev] ||= []).push(fn); }}
          dispatch(ev) {{ for (const fn of this.listeners[ev] || []) fn({{ preventDefault() {{}} }}); }}
          append(...nodes) {{ this.children.push(...nodes); }}
          replaceChildren(...nodes) {{ this.children = [...nodes]; }}
          querySelectorAll(cls) {{
            const out = [];
            const walk = (n) => {{
              for (const c of n.children || []) {{
                if (typeof c === "object") {{
                  if ((c.className || "").split(/\\s+/).includes(cls)) out.push(c);
                  walk(c);
                }}
              }}
            }};
            walk(this); return out;
          }}
        }}
        const memStore = new Map();
        globalThis.localStorage = {{
          getItem: (k) => (memStore.has(k) ? memStore.get(k) : null),
          setItem: (k, v) => memStore.set(k, String(v)),
          removeItem: (k) => memStore.delete(k),
        }};
        globalThis.document = {{ createElement: (t) => new FakeEl(t) }};
        globalThis.window = {{ confirm: () => true }};
        const {{ createAuditController }} = await import({json.dumps(audit_ui_url)});
        const root = new FakeEl("div");
        createAuditController({{ root }});
        const sixRows = ["Binder Name,Binder Type,Name,Set code,Collector number,Quantity"];
        for (let i = 1; i <= 6; i++) sixRows.push(`Deck ${{i}},deck,Sol Ring,CMM,97,1`);
        const picker = root.children[0].children[0].children[2].children[1];
        picker.files = [{{ name: "six.csv", text: async () => sixRows.join("\\n") }}];
        picker.dispatch("change");
        await new Promise((r) => setTimeout(r, 15));
        const filterInput = root.querySelectorAll("audit-filter")[0];
        assert.ok(filterInput, "Expected search filter when >=6 containers");
        assert.equal(root.querySelectorAll("audit-container-card").length, 6);
        filterInput.value = "Deck 3";
        filterInput.dispatch("input");
        assert.equal(root.querySelectorAll("audit-filter")[0], filterInput, "Filter <input> must stay mounted");
        assert.equal(root.querySelectorAll("audit-container-card").length, 1);
        console.log("AUDIT_UI_OK");
        """
        out = self._run_node(script)
        self.assertIn("AUDIT_UI_OK", out)
        app_src = (PWA_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("typeof navigator.share === \"function\"", app_src)
        self.assertIn("appState.live?.draining", app_src)
        self.assertIn("appState.captureHistory.get(label)", app_src)
        self.assertIn("feedback.latestToggle.dataset.source", app_src)
        self.assertIn("URL.revokeObjectURL(url), 5000", app_src)
        css_src = (PWA_DIR / "audit.css").read_text(encoding="utf-8")
        self.assertIn(".col-scan-main-camera > .btn[hidden]", css_src)
        self.assertIn("max-width: min(14rem, 100%)", css_src)
        self.assertIn(".audit-filter", css_src)
        self.assertIn("font-size: 1rem;", css_src)


if __name__ == "__main__":
    unittest.main()
