"""Regression tests for Wave 3 Scanner PWA fixes."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


def _run_node(script: str) -> None:
    if not NODE:
        raise unittest.SkipTest("Node.js unavailable")
    proc = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"Node script failed (rc={proc.returncode}):\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")


class TestScannerPwaWave3Regressions(unittest.TestCase):
    def test_audit_partial_printing_rows_and_warnings_and_mismatch_export(self):
        audit_url = (PWA_DIR / "audit-engine.js").resolve().as_uri()
        _run_node(f"""
        import assert from "node:assert/strict";
        import {{
          parseManaboxCollectionCsv, createAuditState, recordAuditScan,
          exportReconciledBinderCsv, reconcileContainer,
        }} from {json.dumps(audit_url)};

        const csv = [
          "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Condition,Language,Purchase price currency",
          "Sol Ring,CMM,Commander Masters,,normal,uncommon,1,,,,,false,near_mint,en,",
          "Mana Crypt,CMM,Commander Masters,,normal,mythic,1,,,,,false,near_mint,en,",
          "Arcane Signet,,Commander Masters,99,surge foil,common,1,,,,,false,totally_bad,en,",
        ].join("\\n");
        const parsed = parseManaboxCollectionCsv(csv);
        assert.equal(parsed.totalCopies, 3);
        assert.equal(parsed.containers[0].expected.length, 3, "partial-printing rows must NOT merge distinct card names");
        assert.ok(parsed.warnings.some((w) => w.includes("unrecognized finish")));
        assert.ok(parsed.warnings.some((w) => w.includes("unrecognized condition")));

        // Mismatch export: different printing with missing scanned set_name must NOT reuse expected set_name
        const base = parseManaboxCollectionCsv([
          "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Condition,Language,Purchase price currency",
          "Sol Ring,CMM,Commander Masters,97,normal,uncommon,1,mb-1,sid-1,1.00,false,false,near_mint,en,USD",
        ].join("\\n"));
        let st = createAuditState(base);
        const cid = st.containerOrder[0];
        st = recordAuditScan(st, cid, {{
          name: "Sol Ring", set: "fdn", set_name: "", collector_number: "200", finish: "nonfoil", scryfall_id: "sid-2",
        }}).state;
        const outCsv = exportReconciledBinderCsv(st, cid);
        assert.ok(!outCsv.includes("FDN,Commander Masters,200"), outCsv);
        assert.ok(outCsv.includes("FDN,FDN,200"), outCsv);

        // Finish-only mismatch preserves expected scryfall_id when scanned scryfall_id is empty
        let st2 = createAuditState(base);
        st2 = recordAuditScan(st2, cid, {{
          name: "Sol Ring", set: "cmm", set_name: "", collector_number: "97", finish: "foil", scryfall_id: "",
        }}).state;
        const outCsv2 = exportReconciledBinderCsv(st2, cid);
        assert.ok(outCsv2.includes("sid-1"), outCsv2);
        assert.ok(outCsv2.includes("CMM,Commander Masters,97,foil"), outCsv2);
        """)

    def test_geometry_singular_and_nan_guards(self):
        geom_url = (PWA_DIR / "geometry.js").resolve().as_uri()
        _run_node(f"""
        import assert from "node:assert/strict";
        import {{ clamp, computeHomography, invert3x3, applyHomography, warpPerspectiveRgba }} from {json.dumps(geom_url)};

        assert.equal(clamp(NaN, 0, 10), 0);
        assert.equal(clamp(Infinity, 0, 10), 0);
        const collinear = computeHomography([[0, 0], [10, 0], [10, 10], [0, 10]], [[0, 0], [1, 1], [2, 2], [3, 3]]);
        assert.equal(collinear, null);
        assert.equal(invert3x3([NaN, 0, 0, 0, 1, 0, 0, 0, 1]), null);
        assert.deepEqual(applyHomography([1, 0, 0, 0, 1, 0, 0, 0, 0], 1, 2), [0, 0]);
        const rgba = new Uint8Array(16 * 16 * 4);
        const warped = warpPerspectiveRgba(rgba, 16, 16, [NaN, 0, 0, 0, 1, 0, 0, 0, 1], 4, 4);
        assert.equal(warped.length, 4 * 4 * 4);
        """)

    def test_ranker_fmb1_code_match_and_non_finite_scores(self):
        ranker_url = (PWA_DIR / "worker" / "ranker.js").resolve().as_uri()
        _run_node(f"""
        import assert from "node:assert/strict";
        import {{ rankCandidatePrintings }} from {json.dumps(ranker_url)};

        const db = {{
          names: ["Sol Ring"],
          illustrations: ["ill-1"],
          sets: {{ lea: "Alpha", fmb1: "Mystery Booster Retail" }},
          rows: [
            [0, "lea", "1", 1, "id-lea", 0, "Alpha", "uncommon", "en"],
            [0, "fmb1", "1", 1, "id-fmb1", 0, "Mystery Booster Retail", "uncommon", "en"],
          ],
          by_name: {{ "sol ring": [0, 1] }},
          by_illustration: [[0, 1]],
        }};
        const illusIndex = new Map([["ill-1", 0]]);
        const res = rankCandidatePrintings({{
          artCandidates: [{{ name: "Sol Ring", illustration_id: "ill-1", score: 0.9 }}],
          setVotes: {{ code: [], symbol: [] }},
          setObserved: {{}},
          setStates: {{ symbol: "absent" }},
          foilResult: {{ finish: "unknown" }},
          printingsDb: db,
          illusIndex,
          registry: {{
            lea: {{ symbol: {{ can_be_absent: true }}, footer: {{ families: [] }} }},
            fmb1: {{ symbol: {{ can_be_absent: false }}, footer: {{ families: ["fmb1"] }} }},
          }},
        }});
        assert.equal(res.set, "lea", "lea must win tie-break over stamped fmb1 reprint");
        assert.equal(res.confidence, "high", "fmb1 tieRank penalty prevents false tiedTop downgrade to review");

        const resNaN = rankCandidatePrintings({{
          artCandidates: [{{ name: "Sol Ring", illustration_id: "ill-1", score: NaN }}],
          setVotes: {{ code: ["lea"], symbol: [] }},
          setObserved: {{ code: {{ label: "fmb1" }} }},
          setStates: {{}},
          foilResult: {{ finish: "unknown" }},
          printingsDb: db,
          illusIndex,
          registry: {{
            lea: {{ footer: {{ families: ["lea"] }} }},
            fmb1: {{ footer: {{ families: ["fmb1"] }} }},
          }},
        }});
        assert.ok(Number.isFinite(resNaN.candidates[0].score));
        assert.ok(!resNaN.candidates[0].reasons.includes("code-cnn"), "observed label must intersect codeVotes");
        """)

    def test_worker_parse_greedy_fields_and_absence_even_border(self):
        worker_url = (PWA_DIR / "worker.js").resolve().as_uri()
        absence_url = (PWA_DIR / "worker" / "absence.js").resolve().as_uri()
        _run_node(f"""
        import assert from "node:assert/strict";
        import {{ parseGreedyFields }} from {json.dumps(worker_url)};
        import {{ isAbsenceFrameVisible }} from {json.dumps(absence_url)};

        assert.deepEqual(parseGreedyFields("FDNJP", "P 0042"), {{ code: "fdn", number: "42" }});
        assert.deepEqual(parseGreedyFields("PLSTEN", "T 0007"), {{ code: "plst", number: "7" }});
        assert.deepEqual(parseGreedyFields("C 17 • EN", "R 0227"), {{ code: "c17", number: "227" }});
        assert.deepEqual(parseGreedyFields("PM21EN", "M 0001"), {{ code: "pm21", number: "1" }});

        // Clamped flat-color image fails border-rail verification when rgba is supplied
        const w = 200, h = 280;
        const flat = new Uint8Array(w * h * 4);
        flat.fill(20);
        for (let i = 3; i < flat.length; i += 4) flat[i] = 255;
        const clamped = [[0, 0], [1, 0], [1, 1], [0, 1]];
        assert.equal(isAbsenceFrameVisible(w, h, clamped, flat), false);

        // Synthetic black-bordered card with uniform 8px rails passes border-rail check
        const bordered = new Uint8Array(w * h * 4);
        for (let y = 0; y < h; y++) {{
          for (let x = 0; x < w; x++) {{
            const p = (y * w + x) * 4;
            const inArt = x >= 8 && x < w - 8 && y >= 8 && y < h - 8;
            const v = inArt ? 200 : 12;
            bordered[p] = v; bordered[p + 1] = v; bordered[p + 2] = v; bordered[p + 3] = 255;
          }}
        }}
        assert.equal(isAbsenceFrameVisible(w, h, clamped, bordered), true);
        """)

    def test_sw_rejects_captive_portal_manifest_and_non_html_check(self):
        sw_path = str((PWA_DIR / "sw.js").resolve())
        _run_node(f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";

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
        const makeResp = (body, ct = "application/javascript") => ({{
          ok: true, status: 200, body,
          headers: {{ get: (k) => (String(k).toLowerCase() === "content-type" ? ct : null) }},
          clone() {{ return makeResp(body, ct); }},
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
          fetch: async (url) => {{
            if (url === "./assets/manifest.json") return makeResp("<html>captive portal</html>", "text/html");
            return makeResp("good", url.endsWith("/") || url.endsWith(".html") ? "text/html" : "application/javascript");
          }},
        }};
        vm.runInContext(fs.readFileSync({json.dumps(sw_path)}, "utf8"), vm.createContext(sandbox), {{ filename: "sw.js" }});
        const cache = await sandbox.caches.open("decklab-scanner-shell-v13");
        await cache.put("./assets/ort/ort.wasm.min.mjs", makeResp("wasm-ok", "application/javascript"));

        const ch = new MessageChannel();
        const waited = [];
        const reply = new Promise((resolve) => {{ ch.port1.onmessage = (e) => {{ ch.port1.close(); resolve(e.data); }}; }});
        listeners.message({{ data: {{ type: "REFRESH_SHELL_CACHE" }}, ports: [ch.port2], waitUntil: (p) => waited.push(p) }});
        const res = await Promise.all([reply, ...waited]).then(([r]) => r);
        assert.equal(res.ok, false, "captive-portal HTML manifest must fail refresh");
        assert.equal((await cache.match("./assets/ort/ort.wasm.min.mjs")).body, "wasm-ok", "cached ORT must not be pruned");
        """)

    def test_audit_ui_partial_binder_warning_and_confirm_uses_missing_count(self):
        audit_ui_src = (PWA_DIR / "audit-ui.js").read_text(encoding="utf-8")
        self.assertIn("m.missingCount || 0", audit_ui_src)
        self.assertNotIn("m.short", audit_ui_src)
        self.assertIn('typeof window.confirm === "function"', audit_ui_src)
        self.assertIn("window.confirm(", audit_ui_src)
        self.assertIn("Show more (", audit_ui_src)

        result_ui_src = (PWA_DIR / "result-ui.js").read_text(encoding="utf-8")
        self.assertIn("appState.batchStore.add({ id, entry, cardJpeg: null, footerJpeg: null })", result_ui_src)
        self.assertIn("setCrops?.(id, cardJpeg, footerJpeg)", result_ui_src)

        batch_upload_src = (PWA_DIR / "batch-upload.js").read_text(encoding="utf-8")
        self.assertIn("Uploaded to NAS, but failed to clear local session:", batch_upload_src)

        headers = (PWA_DIR / "_headers").read_text(encoding="utf-8")
        self.assertIn("base-uri 'self'", headers)
        self.assertIn("form-action 'none'", headers)
        self.assertIn("http://[::1]:*", headers)
        self.assertIn("/manifest.webmanifest", headers)

        controls_css = (PWA_DIR / "camera" / "controls.css").read_text(encoding="utf-8")
        self.assertIn("accent-color: var(--camera-lock);", controls_css)


if __name__ == "__main__":
    unittest.main()
