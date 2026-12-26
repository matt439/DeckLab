"""Tests for Deck Lab Simulator storage, Win32 tray, CLI args, and Wave 1 backend hardening."""
from __future__ import annotations

import ast
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from decklab.companion import __main__ as companion_main, tray
from decklab.companion.addons import AddonsManager
from decklab.companion.forge_runner import ForgeRunner
from decklab.companion.storage import DEFAULT_SETTINGS, CompanionStorage
from decklab.lib.forge import install as forge_install, presets as forge_presets

REPO = Path(__file__).resolve().parents[3]


class TestCompanionStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-comp-store-"))
        self.old_env = os.environ.get("DECKLAB_DATA_DIR")
        self.store = CompanionStorage(self.tmp)

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("DECKLAB_DATA_DIR", None)
        else:
            os.environ["DECKLAB_DATA_DIR"] = self.old_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults_settings_validation_and_lean_schema(self):
        self.assertTrue((self.tmp / "companion.sqlite3").is_file())
        self.assertEqual(os.environ.get("DECKLAB_DATA_DIR"), str(self.tmp))
        settings = self.store.get_settings()
        self.assertEqual(settings, DEFAULT_SETTINGS)
        self.assertEqual(set(settings.keys()), {"currency", "forge_dir", "forge_java", "theme"})
        self.assertEqual(settings["currency"], "USD")

        with sqlite3.connect(str(self.store.db_path)) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"decks", "collection_overlay", "forge_runs", "settings"})

        with sqlite3.connect(str(self.store.db_path)) as conn:
            conn.execute("INSERT OR REPLACE INTO settings (key, value_json) VALUES ('lan_enabled', 'true')")
            conn.commit()
        self.assertNotIn("lan_enabled", self.store.get_settings())

        updated = self.store.update_settings({"currency": "EUR", "theme": "dark"})
        self.assertEqual(updated["currency"], "EUR")
        self.assertEqual(updated["theme"], "dark")

        for bad in ({"currency": "XYZ"}, {"lan_enabled": True}, {"tls_enabled": True}, {"unknown_key": 1}):
            with self.assertRaises(ValueError):
                self.store.update_settings(bad)

    def test_decks_overlay_and_runs_crud(self):
        sample = self.store.create_sample_deck()
        self.assertEqual(sample["format"], "commander")
        self.assertIn("Ghalta, Primal Hunger", sample["deck_text"])
        self.assertEqual(len(self.store.list_decks()), 1)

        updated = self.store.update_deck(sample["id"], title="Ghalta Tuned", format="casual")
        self.assertEqual(updated["title"], "Ghalta Tuned")
        self.assertEqual(updated["format"], "casual")

        ov = self.store.set_overlay("manabox.csv", [{"name": "Sol Ring", "quantity": 2}], {"sol ring": 2}, 2, 1)
        self.assertEqual(ov["total_copies"], 2)
        self.assertEqual(self.store.get_overlay()["by_name"]["sol ring"], 2)

        with sqlite3.connect(str(self.store.db_path)) as conn:
            raw_items = conn.execute("SELECT items_json FROM collection_overlay WHERE id = 1").fetchone()[0]
        self.assertEqual(raw_items, "[]")

        run = self.store.create_forge_run(sample["id"], "gauntlet", preset="quick")
        self.assertEqual(run["status"], "running")
        done = self.store.update_forge_run(run["id"], status="done", summary={"win_rate": 0.55}, finished=True)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["summary"]["win_rate"], 0.55)
        self.assertTrue(done["finished_at"])

        # expected_status prevents late shutdown update from clobbering a completed run
        kept = self.store.update_forge_run(
            run["id"], status="stopped", summary={"phase": "late"}, finished=True, expected_status="running"
        )
        self.assertEqual(kept["status"], "done")
        self.assertEqual(kept["summary"]["win_rate"], 0.55)

        self.assertEqual(self.store.counts(), {"decks": 1, "forge_runs": 1, "overlay_copies": 2})
        self.assertTrue(self.store.clear_overlay())
        self.assertIsNone(self.store.get_overlay())
        self.assertTrue(self.store.delete_deck(sample["id"]))
        self.assertEqual(self.store.list_decks(), [])

    def test_corrupt_overlay_json_and_corrupt_db_recovery(self):
        self.store.set_overlay("ok.csv", [], {"sol ring": 1}, 1, 1)
        with sqlite3.connect(str(self.store.db_path)) as conn:
            conn.execute("UPDATE collection_overlay SET by_name_json = '{not-json' WHERE id = 1")
            conn.commit()
        self.assertEqual(self.store.get_overlay()["by_name"], {})

        with sqlite3.connect(str(self.store.db_path)) as conn:
            conn.execute("UPDATE collection_overlay SET by_name_json = '[]' WHERE id = 1")
            conn.commit()
        self.assertEqual(self.store.get_overlay()["by_name"], {})

        corrupt_dir = self.tmp / "corrupt"
        corrupt_dir.mkdir()
        (corrupt_dir / "companion.sqlite3").write_bytes(b"not a sqlite database at all" * 10)
        recovered = CompanionStorage(corrupt_dir)
        self.assertEqual(recovered.list_decks(), [])
        backups = list(corrupt_dir.glob("companion.sqlite3.corrupt-*"))
        self.assertTrue(backups)


class TestWin32Tray(unittest.TestCase):
    def test_tray_imports_zero_third_party_packages(self):
        tray_path = REPO / "decklab" / "companion" / "tray.py"
        tree = ast.parse(tray_path.read_text(encoding="utf-8"), filename=str(tray_path))
        allowed = set(sys.stdlib_module_names) | {"__future__"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed, f"Non-stdlib import in tray.py: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                self.assertIn(top, allowed, f"Non-stdlib from-import in tray.py: {node.module}")

    def test_run_tray_returns_false_on_non_windows(self):
        with mock.patch.object(tray.sys, "platform", "linux"):
            self.assertFalse(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))

    def test_controller_handles_double_click_open_and_quit(self):
        opened: list[str] = []
        quits: list[int] = []
        ctrl = tray._TrayController(lambda: "http://127.0.0.1:8644", lambda: quits.append(1))
        with mock.patch.object(tray.webbrowser, "open", side_effect=opened.append):
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_LBUTTONDBLCLK, lambda: 0))
            self.assertEqual(opened, ["http://127.0.0.1:8644"])
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_RBUTTONUP, lambda: tray.ID_OPEN))
            self.assertEqual(opened, ["http://127.0.0.1:8644", "http://127.0.0.1:8644"])
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_CONTEXTMENU, lambda: 0))
            self.assertEqual(quits, [])
            self.assertTrue(ctrl.handle_tray_callback(tray.WM_RBUTTONUP, lambda: tray.ID_QUIT))
            self.assertEqual(quits, [1])
            ctrl.quit_app()
            self.assertEqual(quits, [1])

    def test_find_icon_path_prefers_bundled_companion_assets_ico(self):
        with tempfile.TemporaryDirectory(prefix="dl-tray-ico-") as td:
            root = Path(td)
            assets = root / "companion_assets"
            assets.mkdir()
            brand_assets = root / "brand_assets"
            (brand_assets / "icons").mkdir(parents=True)
            ico = assets / "decklab.ico"
            brand_ico = brand_assets / "icons" / "decklab.ico"
            ico.write_bytes(b"\x00\x00\x01\x00")
            brand_ico.write_bytes(b"\x00\x00\x01\x00")
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertEqual(tray.find_icon_path(), ico)
            ico.unlink()
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertEqual(tray.find_icon_path(), brand_ico)
            brand_ico.unlink()
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertIsNone(tray.find_icon_path())

    def test_run_tray_win32_dispatches_and_degrades_cleanly_on_error(self):
        with (
            mock.patch.object(tray.sys, "platform", "win32"),
            mock.patch.object(tray, "_run_win32_tray", return_value=True) as mock_run,
        ):
            self.assertTrue(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))
            mock_run.assert_called_once()
        with (
            mock.patch.object(tray.sys, "platform", "win32"),
            mock.patch.object(tray, "_run_win32_tray", side_effect=OSError("headless")),
        ):
            self.assertFalse(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))


class TestCompanionCliArgs(unittest.TestCase):
    def test_parse_args_keeps_local_flags_and_rejects_removed_lan_tls_flags(self):
        parsed = companion_main.parse_args(["--port", "9001", "--data-dir", "/tmp/dl", "--no-browser", "--no-tray"])
        self.assertEqual(parsed.port, 9001)
        self.assertEqual(parsed.data_dir, "/tmp/dl")
        self.assertTrue(parsed.no_browser)
        self.assertTrue(parsed.no_tray)
        for removed in (["--lan"], ["--host", "0.0.0.0"], ["--tls-cert", "a.pem"], ["--tls-key", "a.key"]):
            with self.subTest(removed=removed):
                with mock.patch("sys.stderr"):
                    with self.assertRaises(SystemExit):
                        companion_main.parse_args(removed)


class TestWave1AddonsAndRunnerRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-wave1-"))
        self.old_env = os.environ.get("DECKLAB_DATA_DIR")
        self.store = CompanionStorage(self.tmp)
        self.addons = AddonsManager(self.store)
        self.runner = ForgeRunner(self.store, self.addons)

    def tearDown(self):
        self.runner.stop_all(timeout=2.0)
        self.addons.stop_all(timeout=2.0)
        if self.old_env is None:
            os.environ.pop("DECKLAB_DATA_DIR", None)
        else:
            os.environ["DECKLAB_DATA_DIR"] = self.old_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_jre_home(self, root: Path, major: int = 21) -> Path:
        (root / "bin").mkdir(parents=True, exist_ok=True)
        exe = "java.exe" if os.name == "nt" else "java"
        java_bin = root / "bin" / exe
        java_bin.write_bytes(b"fake-java")
        (root / "release").write_text(f'JAVA_VERSION="{major}.0.2"\n', encoding="utf-8")
        return java_bin

    def _make_forge_dir(self, root: Path, *, with_jar: bool = True, with_scripts: bool = True) -> Path:
        root.mkdir(parents=True, exist_ok=True)
        if with_jar:
            with zipfile.ZipFile(root / "forge-gui-desktop-2.0.16-jar-with-dependencies.jar", "w") as zf:
                zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n")
        if with_scripts:
            scripts = root / forge_install.SCRIPTS_ZIP
            scripts.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(scripts, "w") as zf:
                zf.writestr("s/sol_ring.txt", "Name:Sol Ring\n")
        return root

    def test_forge_status_accepts_java_exe_home_and_decouples_simjar(self):
        java_exe = self._make_jre_home(self.tmp / "jre", major=21)
        fdir = self._make_forge_dir(self.tmp / "forge-install")
        self.store.update_settings({"forge_java": str(java_exe), "forge_dir": str(fdir)})
        with mock.patch("decklab.lib.forge.simjar.readiness", return_value={"ready": False, "problem": "No JDK"}):
            st = self.addons.forge_status()
        self.assertTrue(st["ready"], st)
        self.assertIsNone(st["problem"])
        self.assertEqual(st["card_log"]["problem"], "No JDK")

    def test_find_java_windows_uses_home_dir_for_java_home_and_managed_jre(self):
        home_dir = self.tmp / "win-java-home"
        home_java = home_dir / "bin" / "java.exe"
        home_java.parent.mkdir(parents=True)
        home_java.write_bytes(b"fake")
        (home_dir / "release").write_text('JAVA_VERSION="21.0.3"\n', encoding="utf-8")

        managed_dir = self.tmp / "forge-data" / "jre"
        managed_java = managed_dir / "bin" / "java.exe"
        managed_java.parent.mkdir(parents=True)
        managed_java.write_bytes(b"fake")
        (managed_dir / "release").write_text('JAVA_VERSION="21.0.4"\n', encoding="utf-8")

        with (
            mock.patch.object(forge_install, "_windows", return_value=True),
            mock.patch.object(forge_install.common, "DATA_DIR", self.tmp / "forge-data"),
            mock.patch.dict(os.environ, {"ProgramFiles": str(self.tmp / "empty-pf"), "JAVA_HOME": str(home_dir)}),
        ):
            self.assertEqual(forge_install.find_java(), home_java)

        with (
            mock.patch.object(forge_install, "_windows", return_value=True),
            mock.patch.object(forge_install.common, "DATA_DIR", self.tmp / "forge-data"),
            mock.patch.dict(os.environ, {"ProgramFiles": str(self.tmp / "empty-pf"), "JAVA_HOME": ""}, clear=False),
        ):
            self.assertEqual(forge_install.find_java(), managed_java)

    def test_start_forge_install_reports_gauntlet_failures_and_redownloads_incomplete_forge(self):
        java_exe = self._make_jre_home(self.tmp / "jre", major=21)
        incomplete_forge = self._make_forge_dir(self.tmp / "incomplete", with_jar=True, with_scripts=False)
        self.store.update_settings({"forge_java": str(java_exe), "forge_dir": str(incomplete_forge)})

        def fake_install_forge(dest, **_kwargs):
            self._make_forge_dir(Path(dest))
            return {"forge_dir": str(dest), "jar": "forge.jar", "version": "2.0.16", "url": "https://example.com/f.zip"}

        def fake_detect(extra_dirs=None):
            fdir = self.store.get_settings().get("forge_dir") or str(incomplete_forge)
            return {
                "ready": False,
                "forge_dir": fdir,
                "java": str(java_exe),
                "has_jdk": False,
                "problem": "Forge's card scripts are missing from its folder.",
            }

        with (
            mock.patch.object(forge_presets, "detect_local_forge", side_effect=fake_detect),
            mock.patch.object(forge_presets, "install_forge_release", side_effect=fake_install_forge) as dl_mock,
            mock.patch("decklab.lib.gauntlet.starter.build_starter_gauntlet", side_effect=RuntimeError("boom")),
        ):
            self.addons.start_forge_install()
            th = self.addons._threads.get("forge")
            if th is not None:
                th.join(timeout=5.0)
        dl_mock.assert_called_once()
        task = self.addons.task_status("forge")
        self.assertEqual(task["state"], "error")
        self.assertIn("starter gauntlet failed", task["error"])

    def test_forge_runner_rejects_bad_payload_types_and_shutdown_starts(self):
        deck = self.store.create_sample_deck()
        with mock.patch.object(self.addons, "forge_status", return_value={"ready": True, "presets": forge_presets.GAUNTLET_PRESETS}):
            for bad in (
                {"deck_id": deck["id"], "kind": "variant", "remove": [123], "add": []},
                {"deck_id": deck["id"], "kind": "variant", "remove": [[]], "add": []},
                {"deck_id": deck["id"], "kind": "pod", "games": {}},
                {"deck_id": deck["id"], "kind": "pod", "games": True},
            ):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        self.runner.start_run(bad)

        self.runner.stop_all(timeout=1.0)
        with self.assertRaises(RuntimeError):
            self.runner.start_run({"deck_id": deck["id"], "kind": "gauntlet"})

    def test_presets_rejects_insecure_redirect_and_smoke_checks_all_assets(self):
        with self.assertRaises(ValueError):
            forge_presets._ValidatingRedirectHandler().redirect_request(
                mock.Mock(full_url="https://example.com/a.json"),
                None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/",
            )

        with mock.patch.object(forge_presets.urllib.request, "build_opener") as opener_mock:
            opener_mock.return_value.open.side_effect = urllib.error.URLError("blocked")
            with self.assertRaises(urllib.error.URLError):
                forge_presets._fetch_json("https://example.com/meta.json")

        from scripts import build_companion_exe as bce
        bundle = self.tmp / "bundle"
        (bundle / "_internal" / "decklab" / "lib" / "scan").mkdir(parents=True)
        (bundle / "_internal" / "decklab" / "lib" / "scan" / "ort.py").write_text("# bad\n", encoding="utf-8")
        with self.assertRaises(bce.BuildError):
            bce.verify_bundle_hygiene(bundle)

        # Ensure concurrent _sync_forge_config writes valid JSON
        errors = []
        def sync_many():
            try:
                for _ in range(10):
                    self.runner._sync_forge_config()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=sync_many) for _ in range(3)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
