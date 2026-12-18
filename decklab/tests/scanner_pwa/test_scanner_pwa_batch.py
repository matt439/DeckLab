"""Unit tests for Deck Lab Scanner Audit Batch (.zip) capture, cropping, and manifest export."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerPwaBatchExportTests(unittest.TestCase):
    def _run_node(self, script):
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.fail(
                f"Node test failed (rc={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout

    def test_batch_zip_bundle_readable_by_python_zipfile(self):
        batch_url = (PWA_DIR / "batch-export.js").resolve().as_uri()
        with tempfile.TemporaryDirectory() as tmp:
            zip_out = Path(tmp) / "bundle.zip"
            script = f"""
            import assert from "node:assert/strict";
            import fs from "node:fs";
            import {{
              BATCH_SCHEMA_VERSION,
              buildBatchZipBundle,
              formatBatchFilename,
            }} from {json.dumps(batch_url)};

            assert.equal(BATCH_SCHEMA_VERSION, 1);
            assert.equal(
              formatBatchFilename("deck:my-commander!", new Date("2026-12-18T00:00:00Z")),
              "decklab-batch-deck-my-commander-2026-12-18.zip",
            );
            assert.equal(
              formatBatchFilename("", new Date("2026-12-18T00:00:00Z")),
              "decklab-batch-scan-batch-2026-12-18.zip",
            );

            const entries = [
              {{
                id: "b-1",
                capturedAt: "2026-12-18T01:02:03.000Z",
                source: "Live card 1",
                found: true,
                confidence: "exact",
                name: "Sol Ring",
                set: "cmm",
                set_name: "Commander Masters",
                collector_number: "97",
                finish: "foil",
                finishes: ["nonfoil", "foil", "etched"],
                rarity: "uncommon",
                scryfall_id: "33333333-3333-3333-3333-333333330097",
                lang: "en",
                candidates: [
                  {{ name: "Sol Ring", set: "cmm", collector_number: "97", scryfall_id: "33333333-3333-3333-3333-333333330097", rarity: "uncommon" }},
                ],
                evidence: {{ artScore: 0.96, ctcAccepted: true, foilMark: "star", foilStar5: 0.91 }},
                reason: "",
                manual: false,
                userEdited: false,
              }},
              {{
                id: "b-2",
                capturedAt: "2026-12-18T01:02:08.000Z",
                source: "Live card 2",
                found: false,
                confidence: "failed",
                name: "",
                set: "",
                set_name: "",
                collector_number: "",
                finish: "nonfoil",
                finishes: [],
                rarity: "",
                scryfall_id: "",
                lang: "en",
                candidates: [],
                evidence: null,
                reason: "No card detected in frame.",
                manual: false,
                userEdited: false,
              }},
            ];

            const crops = new Map([
              ["b-1", {{ cardJpeg: new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0, 1, 2, 3]), footerJpeg: new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0, 4, 5]) }}],
              ["b-2", {{ cardJpeg: new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0, 9, 8, 7]), footerJpeg: null }}],
            ]);

            const bundle = buildBatchZipBundle(entries, crops, {{
              label: "creatures-w",
              date: new Date("2026-12-18T01:05:00Z"),
            }});
            assert.equal(bundle.filename, "decklab-batch-creatures-w-2026-12-18.zip");
            assert.equal(bundle.manifest.summary.totalCaptures, 2);
            assert.equal(bundle.manifest.summary.recognizedCount, 1);
            assert.equal(bundle.manifest.summary.failedCount, 1);
            assert.equal(bundle.manifest.summary.withCropsCount, 2);
            fs.writeFileSync({json.dumps(str(zip_out))}, bundle.bytes);
            console.log("ZIP_BUILT_OK");
            """
            out = self._run_node(script)
            self.assertIn("ZIP_BUILT_OK", out)

            with zipfile.ZipFile(zip_out, "r") as zf:
                self.assertIsNone(zf.testzip())
                names = set(zf.namelist())
                self.assertEqual(
                    names,
                    {"batch.json", "crops/001-card.jpg", "crops/001-footer.jpg", "crops/002-card.jpg"},
                )
                manifest = json.loads(zf.read("batch.json").decode("utf-8"))
                self.assertEqual(manifest["schemaVersion"], 1)
                self.assertEqual(manifest["batchLabel"], "creatures-w")
                self.assertEqual(manifest["summary"]["totalCaptures"], 2)
                self.assertEqual(manifest["summary"]["failedCount"], 1)
                self.assertEqual(manifest["items"][0]["evidence"]["foilMark"], "star")
                self.assertEqual(manifest["items"][0]["cardCrop"], "crops/001-card.jpg")
                self.assertEqual(manifest["items"][0]["footerCrop"], "crops/001-footer.jpg")
                self.assertFalse(manifest["items"][1]["found"])
                self.assertEqual(manifest["items"][1]["cardCrop"], "crops/002-card.jpg")
                self.assertIsNone(manifest["items"][1]["footerCrop"])
                self.assertEqual(zf.read("crops/001-card.jpg"), bytes([0xFF, 0xD8, 0xFF, 0xE0, 1, 2, 3]))
                self.assertEqual(zf.read("crops/001-footer.jpg"), bytes([0xFF, 0xD8, 0xFF, 0xE0, 4, 5]))
                self.assertEqual(zf.read("crops/002-card.jpg"), bytes([0xFF, 0xD8, 0xFF, 0xE0, 9, 8, 7]))

    def test_crop_card_and_footer_rectifies_corners_and_handles_fallback(self):
        batch_url = (PWA_DIR / "batch-export.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{ cropCardAndFooterRgba, createBatchStore }} from {json.dumps(batch_url)};

        // Build a synthetic 200x200 frame where the card occupies [0.1..0.9, 0.1..0.9],
        // top half of the card is red (220, 20, 20) and bottom-left footer is blue (20, 40, 230).
        const W = 200, H = 200;
        const rgba = new Uint8Array(W * H * 4);
        for (let y = 0; y < H; y++) {{
          for (let x = 0; x < W; x++) {{
            const p = (y * W + x) * 4;
            const inCard = x >= 20 && x < 180 && y >= 20 && y < 180;
            const inFooter = x >= 20 && x < 105 && y >= 162 && y < 180;
            if (inFooter) {{ rgba[p] = 20; rgba[p + 1] = 40; rgba[p + 2] = 230; rgba[p + 3] = 255; }}
            else if (inCard) {{ rgba[p] = 220; rgba[p + 1] = 20; rgba[p + 2] = 20; rgba[p + 3] = 255; }}
            else {{ rgba[p] = 10; rgba[p + 1] = 10; rgba[p + 2] = 10; rgba[p + 3] = 255; }}
          }}
        }}

        const corners = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]];
        const rectified = cropCardAndFooterRgba(rgba, W, H, corners);
        assert.equal(rectified.card.width, 420);
        assert.equal(rectified.card.height, 586);
        assert.equal(rectified.footer.width, 420);
        assert.equal(rectified.footer.height, 126);

        // Center of rectified card should be red.
        const midCard = (Math.floor(586 / 2) * 420 + Math.floor(420 / 2)) * 4;
        assert.ok(rectified.card.rgba[midCard] > 200, "card center red");
        assert.ok(rectified.card.rgba[midCard + 2] < 40, "card center low blue");

        // Center of rectified footer should be blue.
        const midFooter = (Math.floor(126 / 2) * 420 + Math.floor(420 / 2)) * 4;
        assert.ok(rectified.footer.rgba[midFooter + 2] > 200, "footer center blue");
        assert.ok(rectified.footer.rgba[midFooter] < 40, "footer center low red");

        // Fallback with null corners scales large frame to max side 640 and sets footer=null.
        const big = new Uint8Array(800 * 400 * 4);
        const fb = cropCardAndFooterRgba(big, 800, 400, null);
        assert.equal(fb.card.width, 640);
        assert.equal(fb.card.height, 320);
        assert.equal(fb.footer, null);

        // In-memory store fallback (Node has no indexedDB) tracks add/update/remove/counts/clear.
        const store = createBatchStore();
        await store.init();
        await store.add({{ id: "x1", entry: {{ found: true, name: "Plains", set: "fdn", collector_number: "282", finish: "nonfoil" }}, cardJpeg: new Uint8Array([1, 2]) }});
        await store.add({{ id: "x2", entry: {{ found: false, name: "" }}, cardJpeg: new Uint8Array([3, 4]) }});
        assert.deepEqual(store.counts(), {{ total: 2, recognized: 1, failed: 1, crops: 2 }});
        await store.update("x1", {{ finish: "foil", userEdited: true }});
        assert.equal(store.list()[0].entry.finish, "foil");
        assert.equal(store.list()[0].entry.userEdited, true);
        await store.remove("x2");
        assert.deepEqual(store.counts(), {{ total: 1, recognized: 1, failed: 0, crops: 1 }});
        await store.clear();
        assert.deepEqual(store.counts(), {{ total: 0, recognized: 0, failed: 0, crops: 0 }});
        console.log("CROP_AND_STORE_OK");
        """
        out = self._run_node(script)
        self.assertIn("CROP_AND_STORE_OK", out)

    def test_html_and_css_expose_batch_export_controls(self):
        html = (PWA_DIR / "index.html").read_text(encoding="utf-8")
        css = (PWA_DIR / "scanner.css").read_text(encoding="utf-8")
        for hook in ("export-batch-btn", "batch-label-input", "batch-label-presets"):
            self.assertIn(hook, html)
        self.assertIn(".batch-label-input", css)


if __name__ == "__main__":
    unittest.main()
