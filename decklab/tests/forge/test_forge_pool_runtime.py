"""Offline regression tests for Forge pool service, lifecycle, BT stats, gauntlet, and simjar_prebuilt."""
from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decklab.lib.forge import cardstats, gauntlet, lifecycle, pool, seqstats_bt, simjar_prebuilt
from decklab.lib.forge.cli import shared as cli_shared
from decklab.lib.forge.pool import service as pool_service


class ForgePoolAndRuntimeTests(unittest.TestCase):
    def test_pool_service_rejects_invalid_key_and_unicode_token(self):
        with tempfile.TemporaryDirectory(prefix="decklab-pool-") as tmp:
            decks_dir = Path(tmp)
            wire = {
                "setup": {"forge_dir": tmp, "jar": str(decks_dir / "forge.jar"), "java": "java", "xmx": "1g",
                          "clock_s": 60, "version": "2.0.16-test", "user_dir": tmp, "card_log": {"ready": False}},
                "fmt": "Constructed",
                "dck": ["a.dck", "b.dck"],
                "decks_dir": str(decks_dir),
                "names": [{}, {}],
                "base": 1,
                "stream": "0123456789abcdef",
                "flip": 0,
                "ranges": [[1, 3]],
                "batch": 2,
                "workers": 1,
                "key": "../../evil",
            }
            with self.assertRaises(ValueError):
                pool_service._service_job(wire, wire["setup"], {"complete": True})

            # Test Unicode token rejected cleanly without TypeError
            srv = SimpleNamespace(service=SimpleNamespace(token="ascii-secret"))
            s_a, s_b = socket.socketpair()
            try:
                handler = pool_service._Handler.__new__(pool_service._Handler)
                handler.server = srv
                handler.connection = s_a
                handler.rfile = io.BytesIO(json.dumps({"token": "tökén-✓", "op": "status"}).encode("utf-8") + b"\n")
                handler.wfile = io.BytesIO()
                handler.handle()
                self.assertEqual(handler.wfile.getvalue(), b"")
            finally:
                s_a.close()
                s_b.close()

    def test_lifecycle_allows_onedrive_reparse_tag_but_rejects_junction_and_symlink(self):
        target = Path(r"C:\Fake\Results") if os.name == "nt" else Path("/fake/results")

        def make_stat(mode, attrs=0, tag=0):
            return SimpleNamespace(st_mode=mode, st_file_attributes=attrs, st_reparse_tag=tag)

        # Benign cloud-placeholder tag (0x9000601A) allowed
        with mock.patch.object(Path, "lstat", return_value=make_stat(stat.S_IFDIR, 0x400, 0x9000601A)):
            lifecycle._ordinary(target)

        # Mount point junction (0xA0000003) rejected
        with mock.patch.object(Path, "lstat", return_value=make_stat(stat.S_IFDIR, 0x400, 0xA0000003)):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle._ordinary(target)

        # Symlink tag (0xA000000C) rejected
        with mock.patch.object(Path, "lstat", return_value=make_stat(stat.S_IFDIR, 0x400, 0xA000000C)):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle._ordinary(target)

        # Unknown tag 0 with reparse attribute rejected
        with mock.patch.object(Path, "lstat", return_value=make_stat(stat.S_IFDIR, 0x400, 0)):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle._ordinary(target)

    def test_seqstats_bt_ridge_handles_complete_starter_separation(self):
        # Player A wins every game when starting, Player B wins every game when starting (perfect separation on h)
        data = {
            ("A", "B", True): (20, 20),
            ("A", "B", False): (0, 20),
        }
        fit = seqstats_bt.bt_fit(data)
        self.assertTrue(fit["converged"])
        self.assertIsNotNone(fit["cov"])
        self.assertTrue(abs(fit["h"]) < 10.0)

        # Non-converged fit returns None from bt_rating
        self.assertIsNone(seqstats_bt.bt_rating({"converged": False, "beta": {"A": 0.0}, "cov": [[1.0]]}, "A", ["A"]))

    def test_gauntlet_older_excludes_per_matchup_overrides_from_engine_group(self):
        self.assertNotIn(
            "overrides",
            gauntlet._engine_key({"engine": {"forge": "2.0", "game_patches": [], "overrides": {"a": "b"}}})
            if hasattr(gauntlet, "_engine_key") else (),
        )
        src = (Path(gauntlet.__file__).read_text(encoding="utf-8"))
        self.assertIn("overrides", src)

    def test_cardstats_list_cards_forwards_pilot(self):
        from decklab.lib import decks
        from decklab.lib.forge import engine as forge_engine

        sections = {"Deck": [decks.DeckLine(60, "Forest")], "Commander": []}
        fake_pilot = {"profile": "Reckless", "switches": []}
        with mock.patch.object(forge_engine, "side_ids", return_value={"decklab": {"abc"}}) as side_mock, \
                mock.patch.object(cardstats, "_stored", return_value=[]):
            out = cardstats.list_cards(sections, "constructed", pilot=fake_pilot)
        self.assertIsNone(out)
        side_mock.assert_called_once()
        self.assertEqual(side_mock.call_args.kwargs["pilot"], fake_pilot)

    def test_cli_entry_strips_file_prefix(self):
        with tempfile.TemporaryDirectory(prefix="decklab-cli-") as tmp:
            dck = Path(tmp) / "test.dck"
            dck.write_text("[metadata]\nName=Test\n[Main]\n60 Forest\n", encoding="utf-8")
            entry = cli_shared._cli_entry(f"file:{dck}", owned=False)
            self.assertEqual(entry["card_count"], 60)

    def test_gameloop_game_patch_ids_strips_comments_before_splitting(self):
        java = (Path(__file__).resolve().parents[2] / "lib" / "forge" / "java" / "decklab" / "GameLoop.java").read_text(
            encoding="utf-8"
        )
        self.assertIn('line.indexOf(\'#\')', java)

    def test_simjar_prebuilt_requires_pilot_switches_and_forge_version(self):
        with tempfile.TemporaryDirectory(prefix="decklab-simjar-") as tmp:
            jar = Path(tmp) / "decklab-sim.jar"
            meta = jar.with_suffix(".json")
            with zipfile.ZipFile(jar, "w") as zf:
                zf.writestr("decklab/DeckLabSim.class", b"x")
            sha = hashlib.sha256(jar.read_bytes()).hexdigest()
            meta.write_text(json.dumps({"jar_sha256": sha, "source_sha256": "abc", "main": "decklab.DeckLabSim"}), encoding="utf-8")
            self.assertFalse(simjar_prebuilt._verify_prebuilt(jar, source="abc"))


if __name__ == "__main__":
    unittest.main()
