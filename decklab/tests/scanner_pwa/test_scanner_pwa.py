"""Unit tests for the Deck Lab Scanner offline mobile PWA asset builder and static shell contract."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest

from scripts import build_scanner_pwa_assets as builder


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"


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
            "./camera/outline-geom.js",
            "./camera/outline.js",
            "./camera/quality.js",
            "./camera/cues.js",
            "./camera/detector.js",
            "./camera/live-controls.js",
            "./camera/live.js",
            "./app.js",
        ]
        positions = [html.index(src) for src in script_order]
        self.assertEqual(positions, sorted(positions), "live camera scripts must load in exact dependency order")
        for audit_id in ("mode-scan-btn", "mode-audit-btn", "audit-workspace", "audit-live-host", "audit-root"):
            self.assertIn(audit_id, html, f"expected Audit UI hook '{audit_id}' in index.html")
        self.assertIn("geometry.js", builder.STATIC_FILES)
        self.assertIn("live-feedback.js", builder.STATIC_FILES)
        self.assertIn("session-ui.js", builder.STATIC_FILES)
        self.assertIn("result-ui.js", builder.STATIC_FILES)
        self.assertIn("worker/absence.js", builder.STATIC_FILES)
        self.assertIn("batch-export.js", builder.STATIC_FILES)
        self.assertIn("batch-upload.js", builder.STATIC_FILES)
        self.assertIn("audit-engine.js", builder.STATIC_FILES)
        self.assertIn("audit-ui.js", builder.STATIC_FILES)
        self.assertIn("audit.css", builder.STATIC_FILES)
        self.assertEqual(builder.BRAND_ICONS_DIR, ROOT / "decklab" / "assets" / "icons")
        self.assertFalse(hasattr(builder, "field_reader"))
        builder_src = (ROOT / "scripts" / "build_scanner_pwa_assets.py").read_text(encoding="utf-8")
        self.assertNotIn("from decklab.lib.scan.eval", builder_src)
        self.assertIn("models.COLLECTOR_SHA", builder_src)
        sw_src = (PWA_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn('SHELL_CACHE = "decklab-scanner-shell-v13"', sw_src)
        self.assertIn('"./scanner.css"', sw_src)
        self.assertIn('"./audit.css"', sw_src)
        self.assertIn('"./geometry.js"', sw_src)
        self.assertIn('"./live-feedback.js"', sw_src)
        self.assertIn('"./session-ui.js"', sw_src)
        self.assertIn('"./result-ui.js"', sw_src)
        self.assertIn('"./worker/absence.js"', sw_src)
        self.assertIn('"./batch-export.js"', sw_src)
        self.assertIn('"./batch-upload.js"', sw_src)
        self.assertIn('"./audit-engine.js"', sw_src)
        self.assertIn('"./audit-ui.js"', sw_src)
        for camera_name in builder.CAMERA_FILES:
            self.assertIn(f'"./camera/{camera_name}"', sw_src)
        for icon_name in builder.ICON_FILES:
            self.assertIn(f'"./icons/{icon_name}"', sw_src)
        # Lockstep guard: sw.js SHELL_FILES must exactly match build_scanner_pwa_assets.py.
        match = re.search(r"const\s+SHELL_FILES\s*=\s*\[(.*?)\];", sw_src, re.S)
        self.assertIsNotNone(match, "SHELL_FILES array not found in sw.js")
        sw_shell = set(re.findall(r'"([^"]+)"', match.group(1)))
        expected_shell = (
            {"./", "./assets/manifest.json"}
            | {f"./{n}" for n in builder.STATIC_FILES if n not in ("_headers", "sw.js")}
            | {f"./camera/{n}" for n in builder.CAMERA_FILES}
            | {f"./icons/{n}" for n in builder.ICON_FILES}
        )
        self.assertEqual(sw_shell, expected_shell, "sw.js SHELL_FILES drifted from build_scanner_pwa_assets.py")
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


if __name__ == "__main__":
    unittest.main()
