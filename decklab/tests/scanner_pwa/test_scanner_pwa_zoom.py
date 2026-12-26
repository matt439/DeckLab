"""Unit tests for Deck Lab Scanner live camera digital zoom."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
CAMERA_DIR = ROOT / "decklab" / "scanner_pwa" / "camera"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerPwaDigitalZoomTests(unittest.TestCase):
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

    def test_zoom_limits_clamping_formatting_and_persistence(self):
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
        vm.runInContext(
          fs.readFileSync({json.dumps(stream_path)}, "utf8"),
          vm.createContext(sandbox),
          {{ filename: "stream.js" }},
        );

        // Resolution-aware max zoom keeps the upright card short edge >= 360px.
        assert.equal(sandbox.colLiveMaxZoom(3840, 2160, true), 3);
        assert.equal(sandbox.colLiveMaxZoom(2160, 3840, false), 3);
        assert.equal(sandbox.colLiveMaxZoom(2560, 1440, true), 3);
        assert.equal(sandbox.colLiveMaxZoom(1920, 1080, true), 2.6);
        assert.equal(sandbox.colLiveMaxZoom(1920, 1080, false), 1.85);
        assert.equal(sandbox.colLiveMaxZoom(1440, 1080, true), 2.5);
        assert.equal(sandbox.colLiveMaxZoom(1280, 720, true), 1.75);
        assert.equal(sandbox.colLiveMaxZoom(320, 240, true), 1);
        assert.equal(sandbox.colLiveMaxZoom(0, 0, false), 1);

        // Clamping snaps to 0.05x steps within [1, maxZoom].
        assert.equal(sandbox.colLiveClampZoom(0.5, 2.6), 1);
        assert.equal(sandbox.colLiveClampZoom(1.23, 2.6), 1.25);
        assert.equal(sandbox.colLiveClampZoom(1.22, 2.6), 1.2);
        assert.equal(sandbox.colLiveClampZoom(4.0, 2.6), 2.6);
        assert.equal(sandbox.colLiveClampZoom(NaN, 2.6), 1);
        assert.equal(sandbox.colLiveClampZoom(2.0, 1), 1);

        // Formatting omits trailing hundredth zero only.
        assert.equal(sandbox.colLiveFormatZoom(1), "1.0×");
        assert.equal(sandbox.colLiveFormatZoom(1.5), "1.5×");
        assert.equal(sandbox.colLiveFormatZoom(1.25), "1.25×");
        assert.equal(sandbox.colLiveFormatZoom(2), "2.0×");

        // Per-camera persistence stays isolated and clamped to [1, 3].
        assert.equal(sandbox.colLiveLoadZoomPref("cam-a"), null);
        assert.equal(sandbox.colLiveSaveZoomPref("cam-a", 1.73), true);
        assert.equal(sandbox.colLiveSaveZoomPref("cam-b", 4.5), true);
        assert.equal(sandbox.colLiveLoadZoomPref("cam-a"), 1.75);
        assert.equal(sandbox.colLiveLoadZoomPref("cam-b"), 3);
        assert.equal(sandbox.colLiveLoadZoomPref("toString"), null);

        console.log("ZOOM_MATH_OK");
        """
        out = self._run_node(script)
        self.assertIn("ZOOM_MATH_OK", out)

    def test_zoomed_crop_outline_region_and_still_crop(self):
        outline_geom_path = str((CAMERA_DIR / "outline-geom.js").resolve())
        outline_path = str((CAMERA_DIR / "outline.js").resolve())
        script = f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";

        const sandbox = {{ Math, Number, Array, Uint8Array, Uint16Array, Uint32Array, Int8Array, Int16Array, Float64Array }};
        const ctx = vm.createContext(sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(outline_geom_path)}, "utf8"), ctx, {{ filename: "outline-geom.js" }});
        vm.runInContext(fs.readFileSync({json.dumps(outline_path)}, "utf8"), ctx, {{ filename: "outline.js" }});

        const vw = 1920, vh = 1080;
        const base = sandbox.colScanLiveCrop(vw, vh, true, 1);
        assert.equal(base.zoom, 1);
        assert.equal(base.sideways, true);
        assert.ok(Math.abs((base.x + base.width / 2) - vw / 2) <= 1);
        assert.ok(Math.abs((base.y + base.height / 2) - vh / 2) <= 1);

        for (const z of [1, 1.5, 2, 2.6]) {{
          const crop = sandbox.colScanLiveCrop(vw, vh, true, z);
          assert.equal(crop.zoom, z);
          assert.ok(Math.abs(crop.width / crop.height - 88 / 63) < 0.01);
          assert.ok(Math.abs((crop.x + crop.width / 2) - vw / 2) <= 1);
          assert.ok(Math.abs((crop.y + crop.height / 2) - vh / 2) <= 1);
          if (z > 1) assert.ok(Math.abs(crop.height - base.height / z) <= 1.5);

          const region = sandbox.colOutlineRegion({{ videoWidth: vw, videoHeight: vh }}, crop);
          assert.ok(crop.x >= region.x);
          assert.ok(crop.y >= region.y);
          assert.ok(crop.x + crop.width <= region.x + region.width);
          assert.ok(crop.y + crop.height <= region.y + region.height);

          // Card quad strictly inside the zoomed guide keeps the exact zoomed crop.
          const pad = 0.08;
          const quad = [
            [(crop.x + crop.width * pad) / vw, (crop.y + crop.height * pad) / vh],
            [(crop.x + crop.width * (1 - pad)) / vw, (crop.y + crop.height * pad) / vh],
            [(crop.x + crop.width * (1 - pad)) / vw, (crop.y + crop.height * (1 - pad)) / vh],
            [(crop.x + crop.width * pad) / vw, (crop.y + crop.height * (1 - pad)) / vh],
          ];
          const still = sandbox.colOutlineStillCrop({{ videoWidth: vw, videoHeight: vh }}, crop, quad);
          assert.equal(still, crop);
        }}

        console.log("ZOOM_CROP_OK");
        """
        out = self._run_node(script)
        self.assertIn("ZOOM_CROP_OK", out)

    def test_zoom_controls_ui_presets_sliders_and_pinch(self):
        scripts = [
            str((CAMERA_DIR / name).resolve())
            for name in ("shim.js", "stream.js", "cues.js")
        ]
        script = f"""
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import vm from "node:vm";

        class MockNode {{
          constructor(tag) {{
            this.tagName = String(tag).toUpperCase();
            this.children = [];
            this.attrs = new Map();
            this.dataset = {{}};
            this.listeners = new Map();
            this.hidden = false;
            this.disabled = false;
            this.value = "";
            this.textContent = "";
            this.focused = false;
          }}
          setAttribute(k, v) {{ this.attrs.set(k, String(v)); }}
          getAttribute(k) {{ return this.attrs.has(k) ? this.attrs.get(k) : null; }}
          removeAttribute(k) {{ this.attrs.delete(k); }}
          addEventListener(ev, fn) {{
            const list = this.listeners.get(ev) || [];
            list.push(fn);
            this.listeners.set(ev, list);
          }}
          dispatch(ev, payload = {{}}) {{
            let prevented = false;
            const event = {{
              ...payload,
              preventDefault() {{ prevented = true; }},
              stopPropagation() {{}},
            }};
            for (const fn of this.listeners.get(ev) || []) fn(event);
            return prevented;
          }}
          append(...nodes) {{ this.children.push(...nodes); }}
          replaceChildren(...nodes) {{ this.children = [...nodes]; }}
          focus() {{ this.focused = true; }}
        }}

        const sandbox = {{
          window: {{}},
          document: {{
            createElement: (tag) => new MockNode(tag),
            createElementNS: (_, tag) => new MockNode(tag),
            addEventListener() {{}},
          }},
          Node: MockNode,
          Math, Number, Boolean, String, Array, Set, Map, WeakSet, Object, JSON, Promise, setTimeout, clearTimeout,
        }};
        const ctx = vm.createContext(sandbox);
        for (const p of {json.dumps(scripts)}) {{
          vm.runInContext(fs.readFileSync(p, "utf8"), ctx, {{ filename: p }});
        }}

        const previewSlot = new MockNode("div");
        const events = [];
        let here = true;
        const ctrl = sandbox.colScanZoomControls({{
          previewSlot,
          isHere: () => here,
          onZoomChange: (z, opts) => events.push({{ z, persist: opts.persist }}),
        }});

        // Hidden while inactive or when maxZoom <= 1.
        assert.equal(ctrl.element.hidden, true);
        assert.equal(ctrl.settingsField.hidden, true);
        ctrl.setActive(true);
        ctrl.configure({{ maxZoom: 1, zoom: 1 }});
        assert.equal(ctrl.element.hidden, true);
        assert.equal(ctrl.settingsField.hidden, true);

        // Visible with dynamic preset filtering on 1080p sideways (max 2.6x).
        ctrl.configure({{ maxZoom: 2.6, zoom: 1 }});
        assert.equal(ctrl.element.hidden, false);
        assert.equal(ctrl.settingsField.hidden, false);
        const presets = ctrl.bar.children[0].children[0].children;
        assert.deepEqual(presets.map((b) => b.hidden), [false, false, false, false, true]);

        // Toggle expands bar and focuses slider; Escape collapses and returns focus.
        ctrl.toggle.dispatch("click");
        assert.equal(ctrl.toggle.hidden, true);
        assert.equal(ctrl.bar.hidden, false);
        assert.equal(ctrl.range.focused, true);
        ctrl.bar.dispatch("keydown", {{ key: "Escape" }});
        assert.equal(ctrl.toggle.hidden, false);
        assert.equal(ctrl.bar.hidden, true);
        assert.equal(ctrl.toggle.focused, true);

        // Preset click commits with persist=true and updates toggle readout + zoomed attr.
        presets[1].dispatch("click"); // 1.5x
        assert.equal(ctrl.toggle.textContent, "1.5×");
        assert.equal(ctrl.toggle.getAttribute("data-zoomed"), "true");
        assert.equal(presets[1].getAttribute("aria-pressed"), "true");
        assert.deepEqual(events.at(-1), {{ z: 1.5, persist: true }});

        // Step buttons (+/- 0.1x).
        const [minusBtn, , plusBtn] = ctrl.bar.children[1].children;
        plusBtn.dispatch("click");
        assert.deepEqual(events.at(-1), {{ z: 1.6, persist: true }});
        minusBtn.dispatch("click");
        assert.deepEqual(events.at(-1), {{ z: 1.5, persist: true }});

        // Viewfinder slider input previews (persist=false) and change persists (persist=true).
        ctrl.range.value = "2.1";
        ctrl.range.dispatch("input");
        assert.deepEqual(events.at(-1), {{ z: 2.1, persist: false }});
        assert.equal(ctrl.settingsRange.value, "2.1");
        ctrl.range.dispatch("change");
        assert.deepEqual(events.at(-1), {{ z: 2.1, persist: true }});

        // Settings slider + 1x reset stay synced.
        ctrl.settingsRange.value = "2.5";
        ctrl.settingsRange.dispatch("input");
        assert.deepEqual(events.at(-1), {{ z: 2.5, persist: false }});
        assert.equal(ctrl.range.value, "2.5");
        const settingsReset = ctrl.settingsField.children[1].children[2];
        settingsReset.dispatch("click");
        assert.deepEqual(events.at(-1), {{ z: 1, persist: true }});
        assert.equal(ctrl.toggle.getAttribute("data-zoomed"), null);

        // Two-finger pinch-to-zoom prevents default page zoom and persists on touchend.
        const preventedStart = previewSlot.dispatch("touchstart", {{
          touches: [{{ clientX: 0, clientY: 0 }}, {{ clientX: 100, clientY: 0 }}],
        }});
        assert.equal(preventedStart, true);
        const preventedMove = previewSlot.dispatch("touchmove", {{
          touches: [{{ clientX: 0, clientY: 0 }}, {{ clientX: 150, clientY: 0 }}],
        }});
        assert.equal(preventedMove, true);
        assert.deepEqual(events.at(-1), {{ z: 1.5, persist: false }});
        previewSlot.dispatch("touchend", {{ touches: [{{ clientX: 0, clientY: 0 }}] }});
        assert.deepEqual(events.at(-1), {{ z: 1.5, persist: true }});

        // Deactivating hides and collapses.
        ctrl.toggle.dispatch("click");
        ctrl.setActive(false);
        assert.equal(ctrl.element.hidden, true);
        assert.equal(ctrl.bar.hidden, true);

        console.log("ZOOM_UI_OK");
        """
        out = self._run_node(script)
        self.assertIn("ZOOM_UI_OK", out)

    def test_zoom_wiring_and_flash_clamping(self):
        live_src = (
            (CAMERA_DIR / "live.js").read_text(encoding="utf-8")
            + "\n"
            + (CAMERA_DIR / "live-controls.js").read_text(encoding="utf-8")
        )
        shim_src = (CAMERA_DIR / "shim.js").read_text(encoding="utf-8")
        camera_css = (
            (CAMERA_DIR / "camera.css").read_text(encoding="utf-8")
            + "\n"
            + (CAMERA_DIR / "controls.css").read_text(encoding="utf-8")
        )
        cues_css = (CAMERA_DIR / "cues.css").read_text(encoding="utf-8")

        for symbol in (
            "colScanZoomControls",
            "colLiveMaxZoom",
            "colLiveClampZoom",
            "colLiveLoadZoomPref",
            "colLiveSaveZoomPref",
            "session.cameraKey",
            "colScanSetHudCount",
            ".08 / zoom",
            ".05 / zoom",
        ):
            self.assertIn(symbol, live_src)
        self.assertIn("zoom out", shim_src)
        self.assertIn("zoom in", shim_src)
        self.assertIn(".col-scan-zoom-toggle", camera_css)
        self.assertIn(".col-scan-zoom-bar", camera_css)
        self.assertIn("inset-block: max(0px, calc((100% - 100cqh) / 2));", cues_css)
        self.assertIn("inset-inline: max(0px, calc((100% - 100cqw) / 2));", cues_css)


if __name__ == "__main__":
    unittest.main()
