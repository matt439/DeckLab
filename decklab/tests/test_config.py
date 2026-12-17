"""Tests for decklab.lib.config defaults and file overlay behavior.

Run from the repo root: python scripts/test_fixtures.py
"""
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib import config


class ConfigTests(unittest.TestCase):

    def test_forge_defaults_fit_measured_limits(self):
        self.assertEqual(config.FORGE_WORKERS_MAX, 16)
        self.assertEqual(config.DEFAULTS["forge_workers"], config._forge_workers())
        for retired in ("port", "forge_batch_games", "xmage_dir", "goldfish_workers", "scan_vlm"):
            self.assertNotIn(retired, config.DEFAULTS)

    def test_forge_workers_default_fits_the_pc(self):
        # About one worker per physical core, 1.5 GB each after 6 GB reserved, capped at 16, min 1.
        cases = {(32, 64): 16, (64, 256): 16, (16, 32): 8, (8, 16): 4, (12, 16): 6, (8, 8): 1, (2, 4): 1}
        for (cpus, ram), workers in cases.items():
            with self.subTest(cpus=cpus, ram=ram):
                self.assertEqual(config._forge_workers(cpus, ram), workers)
        with mock.patch.object(config, "_ram_gb", return_value=None):
            self.assertEqual(config._forge_workers(32), 16)             # memory unknown: cores only
        ram = config._ram_gb()
        self.assertTrue(ram is None or ram > 0)

    def test_config_json_overrides_the_defaults(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        path = tmp / "config.json"
        with mock.patch.object(config, "CONFIG_FILE", path):
            self.assertEqual(config.load(), config.DEFAULTS)
            path.write_text(json.dumps({"forge_workers": 12}), encoding="utf-8")
            self.assertEqual(config.load(), {**config.DEFAULTS, "forge_workers": 12})

    def test_the_harness_extra_file_is_merged_over_config_json(self):
        # DECKLAB_CONFIG_EXTRA: one log line names the file.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        path, extra = tmp / "config.json", tmp / "extra.json"
        path.write_text(json.dumps({"forge_workers": 12, "forge_pool_idle_s": 60}), encoding="utf-8")
        extra.write_text(json.dumps({"forge_pool_idle_s": 120, "forge_performance_mode": False}), encoding="utf-8")
        config._said.clear()
        self.addCleanup(config._said.clear)
        stderr = io.StringIO()
        with mock.patch.object(config, "CONFIG_FILE", path), mock.patch.dict(os.environ, {config.EXTRA_ENV: str(extra)}), \
                mock.patch("sys.stderr", stderr):
            self.assertEqual(config.load(), {**config.DEFAULTS, "forge_workers": 12, "forge_pool_idle_s": 120,
                                             "forge_performance_mode": False})
            config.load()
            lines = stderr.getvalue().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertIn(str(extra), lines[0])
            # A file that can't be read as settings is left out, and said once.
            for text in ("[1, 2]", "{not json"):
                extra.write_text(text, encoding="utf-8")
                config._said.clear()
                stderr.truncate(0)
                stderr.seek(0)
                self.assertEqual(config.load(), {**config.DEFAULTS, "forge_workers": 12, "forge_pool_idle_s": 60})
                config.load()
                self.assertEqual(len(stderr.getvalue().splitlines()), 1)
                self.assertIn("can't be read", stderr.getvalue())
        with mock.patch.object(config, "CONFIG_FILE", path), mock.patch.dict(os.environ, {config.EXTRA_ENV: ""}):
            self.assertEqual(config.load()["forge_pool_idle_s"], 60)


if __name__ == "__main__":
    unittest.main()
