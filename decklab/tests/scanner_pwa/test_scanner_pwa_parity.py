"""Parity and security regression tests for Deck Lab Scanner PWA and batch_receiver.py."""
from __future__ import annotations

import http.client
import io
import json
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from scripts import batch_receiver

PWA_DIR = Path(__file__).resolve().parents[2] / "scanner_pwa"


class ScannerWorkerParityTests(unittest.TestCase):
    def _run_node(self, script: str) -> dict:
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=str(PWA_DIR),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, f"Node failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
        return json.loads(proc.stdout)

    def test_ctc_number_strings_and_footer_identity(self):
        out = self._run_node(
            """
            import { footerIdentity, scoreLogprobs } from "./worker/ctc.js";
            const unmarked = footerIdentity("lea", "1", {
              lea: { footer: { status: "unmarked", general_families: [] } }
            });
            const uncertain = footerIdentity("xyz", "5", {
              xyz: { footer: { status: "uncertain", general_families: [] } }
            });
            // Exercise scoreLogprobs on non-digit-prefixed collector number "A-12"
            const alphabet = ["", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789- "];
            const makeLp = (text) => {
              const V = alphabet.length;
              return Array.from(text, (ch) => {
                const row = new Float32Array(V).fill(-10);
                row[alphabet.indexOf(ch)] = -0.01;
                return row;
              });
            };
            const res = scoreLogprobs(
              [makeLp("TST EN")],
              [makeLp("A-12")],
              alphabet,
              [{ set: "tst", collector_number: "A-12" }],
              { tst: { footer: { status: "present", general_families: ["tst"] } } }
            );
            console.log(JSON.stringify({ unmarked, uncertain, res }));
            """
        )
        self.assertEqual(out["unmarked"][0], [])
        self.assertEqual(out["uncertain"][0], ["xyz"])
        self.assertIsNotNone(out["res"])
        self.assertEqual(out["res"]["top1"], ["tst", "a-12"])

    def test_ranker_dfc_art_tie_break_and_foil_only_finish(self):
        out = self._run_node(
            """
            import { rankCandidatePrintings } from "./worker/ranker.js";
            const finishMask = (arr) => arr.reduce((m, f) => m | (f === "nonfoil" ? 1 : f === "foil" ? 2 : 4), 0);
            const buildDb = (items) => {
              const names = [], nameIdx = new Map();
              const illustrations = [], illusIdx = new Map();
              const rows = [], by_name = {}, by_illustration = {};
              const sets = {};
              for (const r of items) {
                const nKey = r.name.toLowerCase();
                if (!nameIdx.has(nKey)) { nameIdx.set(nKey, names.length); names.push(r.name); }
                const ni = nameIdx.get(nKey);
                let ii = -1;
                if (r.illustration_id) {
                  if (!illusIdx.has(r.illustration_id)) { illusIdx.set(r.illustration_id, illustrations.length); illustrations.push(r.illustration_id); }
                  ii = illusIdx.get(r.illustration_id);
                }
                const rowIdx = rows.length;
                rows.push([ni, r.set, r.collector_number, finishMask(r.finishes), `${r.set}-${r.collector_number}`, ii, r.set_name || "", "common", "en"]);
                sets[r.set] = r.set_name || "";
                (by_name[nKey] = by_name[nKey] || []).push(rowIdx);
                if (ii >= 0) (by_illustration[ii] = by_illustration[ii] || []).push(rowIdx);
              }
              return { db: { names, illustrations, rows, by_name, by_illustration, sets }, illusIndex: illusIdx };
            };
            const pair = buildDb([
              { name: "Card One", set: "plst", collector_number: "ABC-1", set_name: "The List", finishes: ["nonfoil"], illustration_id: "art-front" },
              { name: "Card One", set: "abc", collector_number: "1", set_name: "Alpha Set", finishes: ["nonfoil"], illustration_id: "art-front" },
            ]);
            const canon = rankCandidatePrintings({
              artCandidates: [{ name: "Card One", illustration_id: "art-front", score: 0.92 }],
              titleMatchName: "Card One",
              ctcResult: { top1: ["abc", "1"], codeLp: -0.1, numLp: -0.1, tot: -0.2, margin: 5, accepted: true },
              greedyCode: "abc",
              greedyNumber: "1",
              setVotes: { code: [], symbol: [] },
              setObserved: {},
              foilResult: { foil: false },
              printingsDb: pair.db,
              illusIndex: pair.illusIndex,
              registry: {
                abc: { name: "Alpha Set", footer: { status: "present", general_families: ["abc"] } },
                plst: { name: "The List", footer: { status: "present", general_families: ["abc"] } },
              },
            });
            const foil = buildDb([
              { name: "Foil Card", set: "foi", collector_number: "9", set_name: "Foil Only", finishes: ["foil"], illustration_id: "art-foil" },
            ]);
            const foilOnly = rankCandidatePrintings({
              artCandidates: [{ name: "Foil Card", illustration_id: "art-foil", score: 0.95 }],
              titleMatchName: "Foil Card",
              ctcResult: { top1: ["foi", "9"], codeLp: -0.1, numLp: -0.1, tot: -0.2, margin: 5, accepted: true },
              greedyCode: "foi",
              greedyNumber: "9",
              setVotes: { code: [], symbol: [] },
              setObserved: {},
              foilResult: { foil: false },
              printingsDb: foil.db,
              illusIndex: foil.illusIndex,
              registry: { foi: { name: "Foil Only", footer: { status: "present", general_families: ["foi"] } } },
            });
            const tieData = buildDb([
              { name: "Tie Card", set: "s1", collector_number: "1", set_name: "Set 1", finishes: ["nonfoil"], illustration_id: "art-tie" },
              { name: "Tie Card", set: "s2", collector_number: "1", set_name: "Set 2", finishes: ["nonfoil"], illustration_id: "art-tie" },
            ]);
            const tie = rankCandidatePrintings({
              artCandidates: [{ name: "Tie Card", illustration_id: "art-tie", score: 0.90 }],
              titleMatchName: "Tie Card",
              ctcResult: { top1: ["s0", "1"], codeLp: -0.1, numLp: -0.1, tot: -0.2, margin: 5, accepted: true },
              greedyCode: "",
              greedyNumber: "",
              setVotes: { code: [], symbol: [] },
              setObserved: {},
              foilResult: { finish: "unknown" },
              printingsDb: tieData.db,
              illusIndex: tieData.illusIndex,
              registry: {
                s1: { name: "Set 1", footer: { status: "present", general_families: ["s0"] } },
                s2: { name: "Set 2", footer: { status: "present", general_families: ["s0"] } },
              },
            });
            console.log(JSON.stringify({ canon, foilOnly, tie }));
            """
        )
        self.assertEqual(out["canon"]["set"], "abc")
        self.assertEqual(out["foilOnly"]["finish"], "foil")
        self.assertEqual(out["tie"]["confidence"], "review")

    def test_worker_and_upload_and_refresh_hardening_guards(self):
        worker_js = (PWA_DIR / "worker.js").read_text(encoding="utf-8")
        upload_js = (PWA_DIR / "batch-upload.js").read_text(encoding="utf-8")
        app_js = (PWA_DIR / "app.js").read_text(encoding="utf-8")

        self.assertIn("opChain", worker_js)
        self.assertIn("schema === 1", worker_js)
        self.assertIn("pruneStaleCacheEntries", worker_js)
        self.assertIn("SET_LINE_RE", worker_js)
        self.assertIn('data.app !== "decklab-batch-receiver"', upload_js)
        self.assertIn('typeof data.saved_as !== "string"', upload_js)
        self.assertIn("clearUploadedSnapshot", app_js)
        self.assertIn("if (!shell.ok)", app_js)
        self.assertIn("sessionGen", app_js)


class BatchReceiverHardeningTests(unittest.TestCase):
    def _make_zip_bytes(self, entries: dict[str, bytes]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, data in entries.items():
                zf.writestr(name, data)
        return buf.getvalue()

    def test_token_matches_handles_non_ascii_without_type_error(self):
        self.assertFalse(batch_receiver._token_matches("tökén-✓", "expected-ascii-token"))
        self.assertTrue(batch_receiver._token_matches("tökén-✓", "tökén-✓"))

    def test_validate_zip_rejects_decompression_bomb_and_excess_entries(self):
        bomb_zip = self._make_zip_bytes({"batch.json": b"{}", "big.bin": b"A" * 100_000})
        with zipfile.ZipFile(io.BytesIO(bomb_zip)) as zf:
            with self.assertRaises(ValueError):
                batch_receiver._validate_zip_stream(zf, max_uncompressed_bytes=4096)

        with tempfile.TemporaryDirectory(prefix="decklab-rx-") as tmp:
            too_many = Path(tmp) / "many.zip"
            with zipfile.ZipFile(too_many, "w", compression=zipfile.ZIP_STORED) as zf:
                for i in range(batch_receiver.MAX_ZIP_ENTRIES + 1):
                    zf.writestr(f"e/{i}", b"")
            with zipfile.ZipFile(too_many) as zf:
                with self.assertRaises(ValueError):
                    batch_receiver._validate_zip_stream(zf, max_uncompressed_bytes=10_000_000)

    def test_http_error_closes_keepalive_and_concurrency_cap_returns_503(self):
        with tempfile.TemporaryDirectory(prefix="decklab-rxsrv-") as tmp:
            srv = batch_receiver.create_server(
                out_dir=Path(tmp),
                host="127.0.0.1",
                port=0,
                token="secret-token-123",
                allow_origins=("https://scanner.example.com",),
            )
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request(
                        "POST",
                        "/upload",
                        body=b"not-a-zip",
                        headers={
                            "Authorization": "Bearer wrong-tökén",
                            "Content-Type": "application/zip",
                            "Connection": "keep-alive",
                        },
                    )
                    resp = conn.getresponse()
                    self.assertEqual(resp.status, 401)
                    self.assertEqual(resp.getheader("Connection", "").lower(), "close")
                    resp.read()
                finally:
                    conn.close()

                # Saturate concurrency semaphore and confirm immediate 503.
                sem = srv.upload_slots
                acquired = [sem.acquire(blocking=False) for _ in range(batch_receiver.MAX_CONCURRENT_UPLOADS)]
                self.assertTrue(all(acquired))
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request(
                            "POST",
                            "/upload",
                            body=self._make_zip_bytes({"batch.json": b"{}"}),
                            headers={
                                "Authorization": "Bearer secret-token-123",
                                "Content-Type": "application/zip",
                            },
                        )
                        resp = conn.getresponse()
                        self.assertEqual(resp.status, 503)
                        resp.read()
                    finally:
                        conn.close()
                finally:
                    for _ in acquired:
                        sem.release()
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
