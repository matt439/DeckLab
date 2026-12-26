"""Unit tests for Deck Lab Scanner desktop webcam manual focus lock & slider."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
CAMERA_DIR = ROOT / "decklab" / "scanner_pwa" / "camera"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerPwaManualFocusTests(unittest.TestCase):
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

    def test_focus_capabilities_constraints_and_persistence(self):
        stream_path = str((CAMERA_DIR / "stream.js").resolve())
        script = f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";

        const store = new Map();
        const sandbox = {{
          WeakSet, Object, Array, Number, Boolean, String, Math, JSON, Promise,
          localStorage: {{
            getItem: (k) => (store.has(k) ? store.get(k) : null),
            setItem: (k, v) => store.set(k, String(v)),
            removeItem: (k) => store.delete(k),
          }},
        }};
        vm.runInContext(fs.readFileSync({json.dumps(stream_path)}, "utf8"), vm.createContext(sandbox), {{ filename: "stream.js" }});

        // 1. Full UVC webcam with manual + continuous + focusDistance range.
        const applied = [];
        const uvcTrack = {{
          readyState: "live",
          label: "Desk Webcam",
          getCapabilities: () => ({{ focusMode: ["continuous", "manual"], focusDistance: {{ min: 0, max: 255, step: 5 }} }}),
          getSettings: () => ({{ deviceId: "cam-1", focusMode: "continuous", focusDistance: 120 }}),
          applyConstraints: async (c) => {{ applied.push(c); }},
        }};
        const caps = sandbox.colLiveTrackFocusCapabilities(uvcTrack);
        assert.equal(caps.supportsManual, true);
        assert.equal(caps.supportsContinuous, true);
        assert.equal(caps.hasRange, true);
        assert.equal(caps.min, 0);
        assert.equal(caps.max, 255);
        assert.equal(caps.step, 5);
        assert.equal(caps.currentDistance, 120);

        const plain = (v) => JSON.parse(JSON.stringify(v));

        // Apply manual focus with out-of-range value -> clamped to [0, 255].
        const r1 = await sandbox.colLiveApplyTrackFocus(uvcTrack, {{ manual: true, distance: 310 }});
        assert.deepEqual(plain(r1), {{ ok: true, manual: true, distance: 255 }});
        assert.deepEqual(plain(applied.at(-1)), {{ advanced: [{{ focusMode: "manual", focusDistance: 255 }}] }});

        // Switch back to continuous autofocus.
        const r2 = await sandbox.colLiveApplyTrackFocus(uvcTrack, {{ manual: false }});
        assert.deepEqual(plain(r2), {{ ok: true, manual: false, distance: null }});
        assert.deepEqual(plain(applied.at(-1)), {{ advanced: [{{ focusMode: "continuous" }}] }});

        // 2. Manual-only track without focusDistance range.
        const manualOnly = {{
          readyState: "live",
          getCapabilities: () => ({{ focusMode: ["continuous", "manual"] }}),
          getSettings: () => ({{ deviceId: "cam-2" }}),
          applyConstraints: async (c) => {{ applied.push(c); }},
        }};
        const caps2 = sandbox.colLiveTrackFocusCapabilities(manualOnly);
        assert.equal(caps2.supportsManual, true);
        assert.equal(caps2.hasRange, false);
        const r3 = await sandbox.colLiveApplyTrackFocus(manualOnly, {{ manual: true, distance: 50 }});
        assert.deepEqual(plain(r3), {{ ok: true, manual: true, distance: null }});
        assert.deepEqual(plain(applied.at(-1)), {{ advanced: [{{ focusMode: "manual" }}] }});

        // 3. Unsupported / fixed-focus track returns null and ok:false.
        const fixedTrack = {{
          readyState: "live",
          getCapabilities: () => ({{ focusMode: ["continuous"] }}),
          getSettings: () => ({{}}),
          applyConstraints: async () => {{}},
        }};
        assert.equal(sandbox.colLiveTrackFocusCapabilities(fixedTrack), null);
        assert.equal((await sandbox.colLiveApplyTrackFocus(fixedTrack, {{ manual: true }})).ok, false);

        // 4. Per-camera preference persistence.
        const key = sandbox.colLiveFocusKey(uvcTrack);
        assert.equal(key, "cam-1");
        assert.equal(sandbox.colLiveLoadFocusPref(key), null);
        assert.equal(sandbox.colLiveSaveFocusPref(key, {{ manual: true, distance: 85 }}), true);
        assert.deepEqual(plain(sandbox.colLiveLoadFocusPref(key)), {{ manual: true, distance: 85 }});

        console.log("FOCUS_HELPERS_OK");
        """
        out = self._run_node(script)
        self.assertIn("FOCUS_HELPERS_OK", out)

    def test_live_js_and_css_wire_manual_focus_controls(self):
        live_src = (
            (CAMERA_DIR / "live.js").read_text(encoding="utf-8")
            + "\n"
            + (CAMERA_DIR / "live-controls.js").read_text(encoding="utf-8")
        )
        css_src = (
            (CAMERA_DIR / "camera.css").read_text(encoding="utf-8")
            + "\n"
            + (CAMERA_DIR / "controls.css").read_text(encoding="utf-8")
        )
        for symbol in (
            "col-scan-focus-lock",
            "col-scan-focus-range",
            "colLiveTrackFocusCapabilities",
            "colLiveApplyTrackFocus",
            "colLiveLoadFocusPref",
            "colLiveSaveFocusPref",
            "syncFocusControls",
        ):
            self.assertIn(symbol, live_src)
        self.assertIn(".col-scan-focus-range", css_src)


if __name__ == "__main__":
    unittest.main()
