"""A local model transfer must preserve label/graph pairs and the previous active version."""
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from decklab.lib import set_model_bundle as bundle


class SetModelTransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.temp / "export"
        self.source.mkdir()
        self.root = self.temp / "server"
        self.zip = self.temp / "transfer.zip"
        self.enterContext(patch.object(bundle, "_require_crop_packages"))
        self.cpu = self.enterContext(patch("decklab.lib.scan_set_model.available", return_value=True))
        for task in bundle.TASKS:
            self.graph(task, f"synthetic-test-{task}".encode())
        (self.source / "training-log.txt").write_text("local training only")

    def graph(self, task, content):
        (self.source / f"{task}.onnx").write_bytes(content)
        metadata = {"task": task, "version": 1, "sha256": hashlib.sha256(content).hexdigest()}
        (self.source / f"{task}.json").write_text(json.dumps(metadata), encoding="utf-8")

    def test_reproducible_transfer_and_restore(self):
        checksum = bundle.pack(self.source, self.zip)
        copy = self.temp / "second.zip"
        self.assertEqual(checksum, bundle.pack(self.source, copy))
        with zipfile.ZipFile(copy) as archive:
            self.assertEqual(set(archive.namelist()), {*bundle.LIMITS, bundle.MANIFEST})
        self.assertIsNone(bundle.installed_directory(self.root))
        directory = bundle.install(copy, checksum.upper(), self.root)
        self.assertEqual(bundle.installed_directory(self.root), directory)
        self.assertEqual(bundle.install(copy, checksum, self.root), directory)
        damaged = directory / "code.onnx"
        damaged.write_bytes(b"x" * damaged.stat().st_size)
        self.assertIsNone(bundle.installed_directory(self.root))
        bundle.install(self.zip, checksum, self.root)
        self.assertEqual(bundle.installed_directory(self.root), directory)
        self.assertEqual(damaged.read_bytes(), (self.source / damaged.name).read_bytes())

    def test_refused_transfer_preserves_active_models(self):
        checksum = bundle.pack(self.source, self.zip)
        original = bundle.install(self.zip, checksum, self.root)
        self.graph("code", b"version two")
        second = self.temp / "second.zip"
        bundle.pack(self.source, second)
        with self.assertRaisesRegex(ValueError, "supplied SHA-256"):
            bundle.install(second, checksum, self.root)
        bad = self.temp / "bad.zip"
        with zipfile.ZipFile(second) as source, zipfile.ZipFile(bad, "w") as target:
            for name in source.namelist():
                content = source.read(name)
                target.writestr(name, b"wrong label pairing" if name == "code.onnx" else content)
        with self.assertRaisesRegex(ValueError, "corresponding version"):
            bundle.install(bad, root=self.root)
        self.assertEqual(bundle.installed_directory(self.root), original)
        self.cpu.return_value = False
        with self.assertRaisesRegex(ValueError, "CPU runtime could not load"):
            bundle.install(second, root=self.root)
        self.assertEqual(bundle.installed_directory(self.root), original)
        with zipfile.ZipFile(second, "a") as archive:
            archive.writestr("../outside", b"unused")
        with self.assertRaisesRegex(ValueError, "Expected exactly"):
            bundle.install(second, root=self.root)
        self.assertFalse((self.root / "outside").exists())
        self.assertEqual(bundle.installed_directory(self.root), original)

    def test_previous_archive_can_restore_a_prior_pair(self):
        bundle.pack(self.source, self.zip)
        old = bundle.install(self.zip, root=self.root)
        self.graph("symbol", b"retrained")
        new_zip = self.temp / "updated.zip"
        bundle.pack(self.source, new_zip)
        new = bundle.install(new_zip, root=self.root)
        self.assertNotEqual(old, new)
        self.assertEqual(bundle.installed_directory(self.root), new)
        bundle.install(self.zip, root=self.root)
        self.assertEqual(bundle.installed_directory(self.root), old)

    def test_status_checks_that_both_sessions_load(self):
        bundle.pack(self.source, self.zip)
        active = bundle.install(self.zip, root=self.root)
        with patch.object(bundle, "ROOT", self.root), \
                patch("decklab.lib.scan_set_model.available", side_effect=(False, True)) as available, \
                redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
            self.assertEqual(bundle.main(["status"]), 1)
            self.assertIn("could not load", err.getvalue())
            self.assertEqual(bundle.main(["status"]), 0)
            self.assertIn("Set models ready (CPU)", out.getvalue())
            available.assert_called_with(active)


class SetModelRuntimeSetupTests(unittest.TestCase):
    def test_missing_crop_library_reports_the_install_command(self):
        with patch.dict(sys.modules, {"PIL.Image": None}):
            with self.assertRaisesRegex(ValueError, r"PIL\.Image.*python -m decklab\.lib\.scan_model install"):
                bundle._require_cpu(Path("unused"))


if __name__ == "__main__":
    unittest.main()
