"""Unit tests for the Deck Lab Scanner offline mobile PWA and asset builder."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from decklab.lib.interop import manabox
from scripts import build_scanner_pwa_assets as builder


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


def _encode_varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _encode_bytes_field(field_num, payload):
    tag = (field_num << 3) | 2
    return _encode_varint(tag) + _encode_varint(len(payload)) + payload


def _make_mock_onnx(metadata_props=None, body=b"mock-graph"):
    """Build a minimal valid ONNX ModelProto protobuf with optional metadata_props."""
    out = bytearray()
    # Field 1: ir_version (varint = 8)
    out.extend(_encode_varint((1 << 3) | 0))
    out.extend(_encode_varint(8))
    # Field 7: graph (length-delimited dummy bytes)
    out.extend(_encode_bytes_field(7, body))
    # Field 14: repeated StringStringEntryProto metadata_props
    for key, value in (metadata_props or {}).items():
        entry = (
            _encode_bytes_field(1, key.encode("utf-8"))
            + _encode_bytes_field(2, value.encode("utf-8"))
        )
        out.extend(_encode_bytes_field(14, entry))
    return bytes(out)


def _write_synthetic_data_dir(data_dir):
    """Populate a self-contained synthetic data directory for build_bundle tests."""
    # 1. Scryfall index.json.gz
    scry_dir = data_dir / "scryfall"
    scry_dir.mkdir(parents=True)
    index = {
        "version": 5,
        "built_at": "2026-12-16T00:00:00+00:00",
        "printings": {
            "fdn": {
                "681": {
                    "id": "11111111-1111-1111-1111-111111111681",
                    "name": "Steel Hellkite",
                    "finishes": ["nonfoil", "foil"],
                    "lang": "en",
                    "games": ["paper", "arena"],
                    "digital": False,
                    "illustration_id": "aaaa1111-0000-0000-0000-000000000001",
                    "set_name": "Foundations",
                    "rarity": "rare",
                },
            },
            "som": {
                "205": {
                    "id": "22222222-2222-2222-2222-222222222205",
                    "name": "Steel Hellkite",
                    "finishes": ["nonfoil", "foil"],
                    "lang": "en",
                    "games": ["paper"],
                    "digital": False,
                    "illustration_id": "aaaa1111-0000-0000-0000-000000000001",
                    "set_name": "Scars of Mirrodin",
                    "rarity": "rare",
                },
            },
            "cmm": {
                "97": {
                    "id": "33333333-3333-3333-3333-333333330097",
                    "name": "Sol Ring",
                    "finishes": ["nonfoil", "foil", "etched"],
                    "lang": "en",
                    "games": ["paper"],
                    "digital": False,
                    "illustration_id": "bbbb2222-0000-0000-0000-000000000002",
                    "set_name": "Commander Masters",
                    "rarity": "uncommon",
                },
            },
            "dmr": {
                "215": {
                    "id": "44444444-4444-4444-4444-444444440215",
                    "name": "Fire // Ice",
                    "finishes": ["nonfoil"],
                    "lang": "en",
                    "games": ["paper"],
                    "digital": False,
                    "illustration_id": "cccc3333-0000-0000-0000-000000000003",
                    "illustration_id_front_alt": "cccc3333-0000-0000-0000-000000000004",
                    "set_name": "Dominaria Remastered",
                    "rarity": "uncommon",
                },
            },
            "y24": {
                "1": {
                    "id": "99999999-9999-9999-9999-999999990001",
                    "name": "Alchemy Digital Only",
                    "finishes": ["nonfoil"],
                    "lang": "en",
                    "games": ["arena"],
                    "digital": True,
                    "illustration_id": "dddd4444-0000-0000-0000-000000000005",
                    "set_name": "Alchemy 2024",
                    "rarity": "mythic",
                },
            },
        },
    }
    with gzip.open(scry_dir / "index.json.gz", "wt", encoding="utf-8") as gz:
        json.dump(index, gz)

    # 2. MTGJSON SetList.json
    mtgjson_dir = data_dir / "mtgjson"
    mtgjson_dir.mkdir(parents=True)
    (mtgjson_dir / "SetList.json").write_text(json.dumps({
        "data": [
            {"code": "FDN", "baseSetSize": 272, "totalSetSize": 730, "isOnlineOnly": False},
            {"code": "Y24", "baseSetSize": 30, "totalSetSize": 30, "isOnlineOnly": True},
        ],
    }), encoding="utf-8")

    # 3. Artwork models + arts.json
    scan_dir = data_dir / "scan-model" / "retrain-20261202T164227090042Z"
    scan_dir.mkdir(parents=True)
    arts = [
        {
            "name": "Steel Hellkite",
            "illustration_id": "aaaa1111-0000-0000-0000-000000000001",
            "set": "fdn",
            "collector_number": "681",
            "face": 0,
            "layout": "normal",
            "oracle_id": "unused-extra-field",
            "released_at": "2024-11-15",
        },
        {
            "name": "Sol Ring",
            "illustration_id": "bbbb2222-0000-0000-0000-000000000002",
            "set": "cmm",
            "collector_number": "97",
            "face": 0,
            "layout": "normal",
            "unused_blob": "should-be-stripped",
        },
    ]
    (scan_dir / "arts.json").write_text(json.dumps(arts), encoding="utf-8")
    for fname in ("detector.onnx", "embed.onnx", "search.onnx"):
        (scan_dir / fname).write_bytes(_make_mock_onnx(body=f"mock-{fname}".encode()))

    # 4. PP-OCRv5 collector model with real protobuf character metadata
    coll_dir = data_dir / "scan-model" / "collector"
    coll_dir.mkdir(parents=True)
    chars = "\n".join(list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/·-*."))
    (coll_dir / "en_PP-OCRv5_rec_mobile.onnx").write_bytes(
        _make_mock_onnx(metadata_props={"character": chars}, body=b"mock-ppocr"),
    )

    # 5. Set-model bundle (code + symbol + paper-set-catalogue)
    set_root = data_dir / "set-model"
    rev = "a" * 64
    rev_dir = set_root / rev
    rev_dir.mkdir(parents=True)
    (set_root / "current").write_text(rev + "\n", encoding="ascii", newline="\n")
    catalogue = {
        "schema": 1,
        "sets": {
            "fdn": {"name": "Foundations", "symbol": {"status": "own", "families": ["fdn"]},
                    "footer": {"status": "own", "families": ["fdn"]}},
            "som": {"name": "Scars of Mirrodin", "symbol": {"status": "own", "families": ["som"]},
                    "footer": {"status": "own", "families": ["som"]}},
        },
        "symbol_assets": {"fdn": {"label": "sym_fdn"}, "som": {"label": "sym_som"}},
        "catalogue_icons": {},
    }
    cat_bytes = json.dumps(catalogue).encode("utf-8")
    (rev_dir / "paper-set-catalogue.json").write_bytes(cat_bytes)
    cat_sha = hashlib.sha256(cat_bytes).hexdigest()

    for task, size, labels, aliases in (
        ("code", [128, 48], ["_unreadable", "fdn", "som"], {"fdn": ["fdn"], "som": ["som"]}),
        ("symbol", [160, 96], ["_unreadable", "sym_fdn", "sym_som"], {"sym_fdn": ["fdn"], "sym_som": ["som"]}),
    ):
        onnx_bytes = _make_mock_onnx(body=f"mock-{task}".encode())
        (rev_dir / f"{task}.onnx").write_bytes(onnx_bytes)
        meta = {
            "version": 1,
            "task": task,
            "sha256": hashlib.sha256(onnx_bytes).hexdigest(),
            "catalogue_sha256": cat_sha,
            "size": size,
            "labels": labels,
            "temperature": 1.0,
            "min_confidence": 0.7,
            "aliases": aliases,
        }
        (rev_dir / f"{task}.json").write_text(json.dumps(meta), encoding="utf-8")

    # 6. Cached synthetic onnxruntime-web WASM files (keeps unit tests 100% offline)
    ort_dir = data_dir / "scanner-pwa-ort" / builder.DEFAULT_ORT_VERSION
    ort_dir.mkdir(parents=True)
    for fname in builder.ORT_FILES:
        (ort_dir / fname).write_bytes(f"mock-{fname}".encode("ascii"))


class TestScannerPwaAssetBuilder(unittest.TestCase):
    def test_static_headers_and_manifest_contract(self):
        headers = (PWA_DIR / "_headers").read_text(encoding="utf-8")
        self.assertIn("Cross-Origin-Opener-Policy: same-origin", headers)
        self.assertIn("Cross-Origin-Embedder-Policy: require-corp", headers)
        self.assertIn("/sw.js\n  Cache-Control: no-cache", headers)
        self.assertIn("/assets/manifest.json\n  Cache-Control: no-cache", headers)
        self.assertIn("/assets/ort/*", headers)
        self.assertIn("/assets/models/*", headers)
        self.assertIn("/assets/*.gz", headers)
        self.assertIn("Cache-Control: public, max-age=31536000, immutable", headers)

        manifest = json.loads((PWA_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "Deck Lab Scanner")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["theme_color"], "#5b34d6")
        icon_entries = {(icon.get("src"), icon.get("sizes"), icon.get("type")) for icon in manifest.get("icons", [])}
        self.assertIn(("./icons/icon-192.png", "192x192", "image/png"), icon_entries)
        self.assertIn(("./icons/icon-512.png", "512x512", "image/png"), icon_entries)

        css = (PWA_DIR / "scanner.css").read_text(encoding="utf-8")
        self.assertIn("[hidden] { display: none !important; }", css)
        html = (PWA_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="apple-touch-icon" href="./icons/apple-touch-icon.png">', html)
        for forbidden in ("Spike Benchmark", "runtime-mode", "stress-btn", "diagnostics-panel", "spike.css", "./vendor/"):
            self.assertNotIn(forbidden, html, f"retired chrome/path '{forbidden}' should not appear in index.html")
        self.assertLess(
            html.index("./scanner.css"),
            html.index("./camera/camera.css"),
            "scanner.css must load before camera/camera.css",
        )
        script_order = [
            "./camera/shim.js",
            "./camera/stream.js",
            "./camera/outline.js",
            "./camera/quality.js",
            "./camera/cues.js",
            "./camera/live.js",
            "./app.js",
        ]
        positions = [html.index(src) for src in script_order]
        self.assertEqual(positions, sorted(positions), "live camera scripts must load in exact dependency order")
        for audit_id in ("mode-scan-btn", "mode-audit-btn", "audit-workspace", "audit-live-host", "audit-root"):
            self.assertIn(audit_id, html, f"expected Audit UI hook '{audit_id}' in index.html")
        self.assertIn("batch-export.js", builder.STATIC_FILES)
        self.assertIn("audit-engine.js", builder.STATIC_FILES)
        self.assertIn("audit-ui.js", builder.STATIC_FILES)
        self.assertEqual(builder.BRAND_ICONS_DIR, ROOT / "decklab" / "assets" / "icons")
        self.assertFalse(hasattr(builder, "field_reader"))
        builder_src = (ROOT / "scripts" / "build_scanner_pwa_assets.py").read_text(encoding="utf-8")
        self.assertNotIn("from decklab.lib.scan.eval", builder_src)
        self.assertIn("models.COLLECTOR_SHA", builder_src)
        sw_src = (PWA_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn('SHELL_CACHE = "decklab-scanner-shell-v6"', sw_src)
        self.assertIn('"./scanner.css"', sw_src)
        self.assertIn('"./batch-export.js"', sw_src)
        self.assertIn('"./audit-engine.js"', sw_src)
        self.assertIn('"./audit-ui.js"', sw_src)
        for camera_name in builder.CAMERA_FILES:
            self.assertIn(f'"./camera/{camera_name}"', sw_src)
        for icon_name in builder.ICON_FILES:
            self.assertIn(f'"./icons/{icon_name}"', sw_src)
        self.assertIn("REFRESH_SHELL_CACHE", sw_src)
        self.assertNotIn("CLEAR_SHELL_CACHE", sw_src)
        self.assertNotIn("decklab-scanner-pwa-v1", sw_src)

    def test_full_build_exports_compact_lookups_models_dict_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            out_dir = root / "dist"
            _write_synthetic_data_dir(data_dir)

            rc = builder.main(["--out", str(out_dir), "--data-dir", str(data_dir), "--no-verify-pins"])
            self.assertEqual(rc, 0)

            for static_name in builder.STATIC_FILES:
                self.assertTrue((out_dir / static_name).is_file(), f"missing static file {static_name}")
            for camera_name in builder.CAMERA_FILES:
                dst = out_dir / "camera" / camera_name
                src = builder.CAMERA_SRC_DIR / camera_name
                self.assertTrue(dst.is_file(), f"missing camera file {camera_name}")
                self.assertEqual(dst.read_bytes(), src.read_bytes(), f"camera/{camera_name} must match scanner_pwa/camera verbatim")
            self.assertFalse((out_dir / "vendor").exists())
            for icon_name in builder.ICON_FILES:
                dst = out_dir / "icons" / icon_name
                src = builder.BRAND_ICONS_DIR / icon_name
                self.assertTrue(dst.is_file(), f"missing icon {icon_name}")
                self.assertEqual(dst.read_bytes(), src.read_bytes(), f"icons/{icon_name} must match BRAND_ICONS_DIR")

            manifest = json.loads((out_dir / "assets" / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(manifest["models_skipped"])
            self.assertEqual(manifest["app"], "Deck Lab Scanner")
            self.assertRegex(manifest["build_id"], r"^[0-9a-f]{12}$")
            self.assertTrue(manifest["ort"]["self_hosted"])
            self.assertEqual(manifest["ort"]["wasm_esm_url"], "./assets/ort/ort.wasm.min.mjs")
            self.assertEqual(manifest["ort"]["wasm_base"], "./assets/ort/")
            self.assertEqual(set(manifest["ort"]["files"].keys()), set(builder.ORT_FILES.keys()))
            self.assertEqual(
                set(manifest["models"].keys()),
                {"detector", "embed", "search", "ppocr", "code", "symbol"},
            )

            # Verify every SHA-256 and byte length in manifest.json matches disk bytes.
            for entry in (*manifest["data"].values(), *manifest["models"].values(), *manifest["ort"]["files"].values()):
                target = out_dir / entry["path"]
                self.assertTrue(target.is_file(), entry["path"])
                self.assertEqual(target.stat().st_size, entry["bytes"])
                self.assertEqual(builder.sha256_file(target), entry["sha256"])
                if "meta_path" in entry:
                    meta_file = out_dir / entry["meta_path"]
                    self.assertEqual(meta_file.stat().st_size, entry["meta_bytes"])
                    self.assertEqual(builder.sha256_file(meta_file), entry["meta_sha256"])

            # Verify printings-min.json.gz filters digital=True and keeps exact columns + lookups.
            with gzip.open(out_dir / "assets" / "printings-min.json.gz", "rt", encoding="utf-8") as gz:
                printings = json.load(gz)
            self.assertEqual(printings["columns"], builder.PRINTING_COLUMNS)
            self.assertEqual(len(printings["rows"]), 4)
            self.assertNotIn("alchemy digital only", printings["by_name"])
            self.assertIn("steel hellkite", printings["by_name"])
            self.assertEqual(len(printings["by_name"]["steel hellkite"]), 2)
            self.assertIn("fire", printings["by_name"])  # split front face indexed
            self.assertIn("cccc3333-0000-0000-0000-000000000004", printings["illustrations"])
            self.assertEqual(printings["set_sizes"], {"fdn": [272, 730]})
            sol_idx = printings["by_name"]["sol ring"][0]
            sol_row = printings["rows"][sol_idx]
            self.assertEqual(sol_row[3], 7)  # nonfoil(1) | foil(2) | etched(4)
            self.assertEqual(sol_row[7], "uncommon")

            # Verify arts-min.json.gz strips extra fields and preserves exact order.
            with gzip.open(out_dir / "assets" / "arts-min.json.gz", "rt", encoding="utf-8") as gz:
                arts = json.load(gz)
            self.assertEqual(arts["columns"], builder.ART_COLUMNS)
            self.assertEqual(arts["count"], 2)
            self.assertEqual(arts["rows"][0][0], "Steel Hellkite")
            self.assertEqual(arts["rows"][1][0], "Sol Ring")
            self.assertEqual(len(arts["rows"][0]), 6)

            # Verify PP-OCRv5 alphabet extracted cleanly from protobuf metadata.
            ppocr_dict = json.loads((out_dir / "assets" / "models" / "ppocr-dict.json").read_text(encoding="utf-8"))
            self.assertEqual(ppocr_dict["alphabet"][0], "")
            self.assertEqual(ppocr_dict["alphabet"][-1], " ")
            self.assertIn("A", ppocr_dict["alphabet"])
            self.assertIn("·", ppocr_dict["alphabet"])
            self.assertEqual(ppocr_dict["count"], len(ppocr_dict["alphabet"]))

    def test_skip_models_exports_static_files_and_manifest_stub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "dist"
            empty_data = root / "empty-data"
            empty_data.mkdir()

            rc = builder.main(["--out", str(out_dir), "--data-dir", str(empty_data), "--skip-models"])
            self.assertEqual(rc, 0)
            for static_name in builder.STATIC_FILES:
                self.assertTrue((out_dir / static_name).is_file())
            for camera_name in builder.CAMERA_FILES:
                self.assertTrue((out_dir / "camera" / camera_name).is_file())
            for icon_name in builder.ICON_FILES:
                dst = out_dir / "icons" / icon_name
                self.assertTrue(dst.is_file(), f"missing icon {icon_name} in --skip-models bundle")
                self.assertEqual(dst.read_bytes(), (builder.BRAND_ICONS_DIR / icon_name).read_bytes())
            manifest = json.loads((out_dir / "assets" / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["models_skipped"])
            self.assertEqual(manifest["models"], {})

    def test_corrupted_set_model_sha_fails_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            out_dir = root / "dist"
            _write_synthetic_data_dir(data_dir)
            (data_dir / "set-model" / ("a" * 64) / "code.onnx").write_bytes(b"corrupted-bytes")

            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                builder.build_bundle(out_dir, data_dir, verify_pins=False, log=lambda *_: None)
            rc = builder.main(["--out", str(out_dir), "--data-dir", str(data_dir), "--no-verify-pins"])
            self.assertEqual(rc, 1)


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
            PWA_DIR / "sw.js",
            PWA_DIR / "app.js",
            PWA_DIR / "batch-export.js",
            PWA_DIR / "audit-ui.js",
            PWA_DIR / "worker.js",
            *(builder.CAMERA_SRC_DIR / name for name in builder.CAMERA_FILES if name.endswith(".js")),
        ]
        if (PWA_DIR / "audit-engine.js").is_file():
            js_paths.append(PWA_DIR / "audit-engine.js")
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
              return makeResp(JSON.stringify({{ ort: {{ files: {{ wasm: {{ path: "assets/ort/ort.wasm.min.mjs" }} }} }} }}));
            }}
            return makeResp(`fresh:${{url}}`);
          }},
        }};
        vm.runInContext(fs.readFileSync({json.dumps(sw_path)}, "utf8"), vm.createContext(sandbox), {{ filename: "sw.js" }});

        // Pre-seed shell cache with a stale file that should be pruned on online refresh.
        const seedCache = await sandbox.caches.open("decklab-scanner-shell-v6");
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
        assert.equal(onRes.cacheName, "decklab-scanner-shell-v6");
        assert.ok(fetchCalls.length >= 19);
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
        css_src = (PWA_DIR / "scanner.css").read_text(encoding="utf-8")
        self.assertIn(".col-scan-main-camera > .btn[hidden]", css_src)
        self.assertIn("max-width: min(14rem, 100%)", css_src)
        self.assertIn(".audit-filter", css_src)
        self.assertIn("font-size: 1rem;", css_src)


if __name__ == "__main__":
    unittest.main()
