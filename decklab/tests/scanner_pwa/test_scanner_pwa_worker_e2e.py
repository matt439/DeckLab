"""End-to-end Node.js regression test for Deck Lab Scanner worker.js scanFrame pipeline."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerPwaWorkerE2ETests(unittest.TestCase):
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

    def test_scan_frame_runs_all_six_stages_end_to_end(self):
        worker_url = (PWA_DIR / "worker.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{ scanFrame, bindCatalogue }} from {json.dumps(worker_url)};

        class FakeTensor {{
          constructor(type, data, dims) {{
            this.type = type;
            this.data = data;
            this.dims = dims;
            this.disposed = false;
          }}
          dispose() {{ this.disposed = true; }}
        }}

        const alphabet = ["", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/·-*. ", " "];
        const charToIdx = new Map(alphabet.map((ch, i) => [ch, i]));
        function makeProbTensor(text, peak = 0.96, pad = 4) {{
          const seq = [];
          for (const ch of text) {{ seq.push(0); seq.push(charToIdx.get(ch)); }}
          for (let i = 0; i < pad; i++) seq.push(0);
          const vocab = alphabet.length;
          const other = (1 - peak) / Math.max(1, vocab - 1);
          const data = new Float32Array(seq.length * vocab);
          for (let t = 0; t < seq.length; t++) {{
            for (let c = 0; c < vocab; c++) {{
              data[t * vocab + c] = c === seq[t] ? peak : other;
            }}
          }}
          return new FakeTensor("float32", data, [1, seq.length, vocab]);
        }}

        // Build a synthetic 500x700 dark-bordered card with bright collector text bars
        // inside the footer box so locateCodeBox and runSetClassifiers execute too.
        const W = 500, H = 700;
        const rgba = new Uint8Array(W * H * 4);
        const setPx = (x, y, r, g, b) => {{
          if (x < 0 || x >= W || y < 0 || y >= H) return;
          const p = (y * W + x) * 4;
          rgba[p] = r; rgba[p + 1] = g; rgba[p + 2] = b; rgba[p + 3] = 255;
        }};
        for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {{
          const inCard = x >= 50 && x < 450 && y >= 70 && y < 630;
          const inFooter = inCard && y >= 575;
          if (!inCard) setPx(x, y, 220, 220, 220);
          else if (inFooter) setPx(x, y, 18, 18, 22);
          else setPx(x, y, 180, 170, 160);
        }}
        // White text strokes inside card footer for FDN · EN (triggers code box localization & CNN path).
        const fillRect = (x0, y0, x1, y1, r, g, b) => {{
          for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) setPx(x, y, r, g, b);
        }};
        // Card coords x:[50..450] (w=400), y:[70..630] (h=560).
        // code region in 1000x1395 is [15..240, 1265..1370] -> px x:[56..146], y:[578..620].
        // Draw 3 letters + dot + 2 letters centered around y=598.
        fillRect(72, 598, 76, 606, 240, 240, 240);
        fillRect(78, 598, 82, 606, 240, 240, 240);
        fillRect(84, 598, 88, 606, 240, 240, 240);
        fillRect(91, 601, 93, 603, 240, 240, 240);
        fillRect(96, 598, 100, 606, 240, 240, 240);
        fillRect(102, 598, 106, 606, 240, 240, 240);

        const reg = {{
          schema: 1,
          sets: {{
            fdn: {{ footer: {{ status: "own", families: ["fdn"] }}, symbol: {{ status: "own", families: ["fdn"] }} }},
            som: {{ footer: {{ status: "own", families: ["som"] }}, symbol: {{ status: "own", families: ["som"] }} }},
          }},
          symbol_assets: {{ fdn: {{ label: "sym_fdn" }}, som: {{ label: "sym_som" }} }},
        }};
        const printings = {{
          names: ["Steel Hellkite"],
          illustrations: ["art-1"],
          sets: {{ fdn: "Foundations", som: "Scars of Mirrodin" }},
          set_sizes: {{ fdn: [730] }},
          rows: [
            [0, "fdn", "681", 3, "id-fdn", 0, "", "rare", "en"],
            [0, "som", "205", 3, "id-som", 0, "", "rare", "en"],
          ],
          by_name: {{ "steel hellkite": [0, 1] }},
          by_illustration: [[0, 1]],
        }};

        function makeDeps({{ artTopScore, ppocrLines }}) {{
          const calls = {{ detector: 0, embed: 0, search: 0, ppocr: 0, code: 0, symbol: 0 }};
          let ppocrIdx = 0;
          // Scene is scaled so max(500,700) -> 640 => sceneW=457, sceneH=640.
          // Pass 1 & 2 return card quad covering [50..450, 70..630] in 500x700 space.
          const sc = 640 / 700;
          const makeDetOut = () => ({{
            quad: new FakeTensor("float32", new Float32Array([
              (50 * sc) / (640 / 256), (70 * sc) / (640 / 256),
              (450 * sc) / (640 / 256), (70 * sc) / (640 / 256),
              (450 * sc) / (640 / 256), (630 * sc) / (640 / 256),
              (50 * sc) / (640 / 256), (630 * sc) / (640 / 256),
            ]), [4, 2]),
            up: new FakeTensor("float32", new Float32Array([0, -4]), [2]),
            mid: new FakeTensor("float32", new Float32Array([
              ((250 * sc) - 457 / 2) / (640 / 256) + 128,
              ((350 * sc) - 640 / 2) / (640 / 256) + 128,
            ]), [2]),
            edge: new FakeTensor("float32", new Float32Array([(400 * sc) / (640 / 256)]), [1]),
          }});
          const makeDetOutCentered = (cx, cy, side) => ({{
            quad: new FakeTensor("float32", new Float32Array([
              ((50 * sc) - (cx - side / 2)) * 256 / side, ((70 * sc) - (cy - side / 2)) * 256 / side,
              ((450 * sc) - (cx - side / 2)) * 256 / side, ((70 * sc) - (cy - side / 2)) * 256 / side,
              ((450 * sc) - (cx - side / 2)) * 256 / side, ((630 * sc) - (cy - side / 2)) * 256 / side,
              ((50 * sc) - (cx - side / 2)) * 256 / side, ((630 * sc) - (cy - side / 2)) * 256 / side,
            ]), [4, 2]),
            up: new FakeTensor("float32", new Float32Array([0, -4]), [2]),
            mid: new FakeTensor("float32", new Float32Array([
              ((250 * sc) - (cx - side / 2)) * 256 / side,
              ((350 * sc) - (cy - side / 2)) * 256 / side,
            ]), [2]),
            edge: new FakeTensor("float32", new Float32Array([(400 * sc) * 256 / side]), [1]),
          }});
          const detMid = [250 * sc, 350 * sc];
          const detSide2 = Math.max(64, ((400 * sc) * (88 / 63)) / 0.6);

          return {{
            calls,
            ready: true,
            ort: {{ Tensor: FakeTensor }},
            alphabet,
            catalogue: reg,
            arts: [["Steel Hellkite", "art-1", "fdn", "681", 0, "normal"], ["Other", "art-2", "som", "205", 0, "normal"]],
            searchMask: new Float32Array([1, 1]),
            printings,
            illusIndex: new Map([["art-1", 0]]),
            metas: {{
              code: bindCatalogue({{ labels: ["_unreadable", "fdn", "som"], temperature: 1.0, min_confidence: 0.7, aliases: {{ fdn: ["fdn"], som: ["som"] }} }}, reg, "code"),
              symbol: bindCatalogue({{ labels: ["_unreadable", "sym_fdn", "sym_som"], temperature: 1.0, min_confidence: 0.7, aliases: {{ sym_fdn: ["fdn"], sym_som: ["som"] }} }}, reg, "symbol"),
            }},
            sessions: {{
              detector: {{
                outputNames: ["quad", "up", "mid", "edge"],
                async run() {{
                  calls.detector++;
                  return calls.detector === 1
                    ? makeDetOutCentered(457 / 2, 640 / 2, 640)
                    : makeDetOutCentered(detMid[0], detMid[1], detSide2);
                }},
              }},
              embed: {{
                outputNames: ["emb"],
                async run() {{ calls.embed++; return {{ emb: new FakeTensor("float32", new Float32Array([1, 0]), [1, 2]) }}; }},
              }},
              search: {{
                outputNames: ["idx", "scores"],
                async run() {{
                  calls.search++;
                  return {{
                    idx: new FakeTensor("int32", new Int32Array([0, 1]), [2]),
                    scores: new FakeTensor("float32", new Float32Array([artTopScore, 0.3]), [2]),
                  }};
                }},
              }},
              ppocr: {{
                outputNames: ["probs"],
                async run() {{
                  calls.ppocr++;
                  const line = ppocrLines[Math.min(ppocrIdx++, ppocrLines.length - 1)];
                  return {{ probs: makeProbTensor(line) }};
                }},
              }},
              code: {{
                outputNames: ["logits"],
                async run() {{ calls.code++; return {{ logits: new FakeTensor("float32", new Float32Array([-2, 5, -1]), [1, 3]) }}; }},
              }},
              symbol: {{
                outputNames: ["logits"],
                async run() {{ calls.symbol++; return {{ logits: new FakeTensor("float32", new Float32Array([-2, 5, -1]), [1, 3]) }}; }},
              }},
            }},
          }};
        }}

        // Case A: strong artwork match -> code + num OCR (2 calls), no title fallback.
        const depsA = makeDeps({{ artTopScore: 0.92, ppocrLines: ["FDN·EN", "R 0681"] }});
        const resA = await scanFrame(rgba, W, H, depsA);
        assert.equal(resA.found, true);
        assert.equal(resA.set, "fdn");
        assert.equal(resA.collector_number, "681");
        assert.equal(resA.confidence, "exact");
        assert.equal(depsA.calls.detector, 2);
        assert.equal(depsA.calls.embed, 1);
        assert.equal(depsA.calls.search, 1);
        assert.equal(depsA.calls.ppocr, 2);
        assert.ok(depsA.calls.code >= 1, `expected code CNN call, got ${{JSON.stringify(depsA.calls)}}`);

        // Case B: weak artwork score -> title strip OCR fallback (3rd ppocr call) resolves card.
        const depsB = makeDeps({{ artTopScore: 0.40, ppocrLines: ["FDN·EN", "R 0681", "STEEL HELLKITE"] }});
        const resB = await scanFrame(rgba, W, H, depsB);
        assert.equal(resB.found, true);
        assert.equal(resB.name, "Steel Hellkite");
        assert.equal(resB.set, "fdn");
        assert.equal(resB.collector_number, "681");
        assert.equal(resB.confidence, "exact");
        assert.equal(depsB.calls.ppocr, 3);

        console.log("WORKER_E2E_OK");
        """
        out = self._run_node(script)
        self.assertIn("WORKER_E2E_OK", out)

    def test_app_submit_catch_does_not_return_failed_masking_error(self):
        app_src = (PWA_DIR / "app.js").read_text(encoding="utf-8")
        catch_idx = app_src.index("if (ownsRead()) {")
        snippet = app_src[catch_idx:catch_idx + 320]
        self.assertIn('feedback.result("failed", label, null, 0, String(err?.message || err));', snippet)
        self.assertIn('return "error";', snippet)
        self.assertNotIn('return "failed";', snippet)


if __name__ == "__main__":
    unittest.main()
