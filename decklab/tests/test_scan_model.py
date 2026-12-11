"""The scanner publishes a complete, verified local model for concurrent readers."""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from decklab.lib import scan_model


class ScanModelInstallTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "models" / "version"
        self.contents = {"detector.onnx": b"detector weights", "arts.json": b"catalogue"}
        assets = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in self.contents.items()}
        self.enterContext(patch.object(scan_model, "ASSETS", assets))
        self.download = self.enterContext(patch.object(scan_model, "_download", side_effect=self.download_file))

    def download_file(self, name, destination):
        destination.write_bytes(self.contents[name])

    def test_new_bundle_is_published_together_and_second_install_needs_no_network(self):
        def inspect_and_download(name, destination):
            self.assertFalse(self.directory.exists())
            self.download_file(name, destination)

        self.download.side_effect = inspect_and_download
        self.assertTrue(scan_model.install(self.directory))
        self.assertTrue(scan_model.installed(self.directory))
        self.assertTrue(scan_model.verified(self.directory))
        self.download.reset_mock()
        self.assertFalse(scan_model.install(self.directory))
        self.download.assert_not_called()

    def test_failed_fresh_download_does_not_publish_partial_bundle(self):
        def interrupt(name, destination):
            if name == "arts.json":
                destination.write_bytes(b"cata")
                raise OSError("transfer interrupted")
            self.download_file(name, destination)

        self.download.side_effect = interrupt
        with self.assertRaises(OSError):
            scan_model.install(self.directory)
        self.assertFalse(scan_model.installed(self.directory))
        self.assertFalse(self.directory.exists())
        self.download.side_effect = self.download_file
        self.assertTrue(scan_model.install(self.directory))
        self.assertTrue(scan_model.verified(self.directory))

    def test_same_size_corruption_is_repaired_only_after_download_passes_checksum(self):
        scan_model.install(self.directory)
        good = self.directory / "detector.onnx"
        damaged = self.directory / "arts.json"
        damaged.write_bytes(b"bad bytes")
        self.assertTrue(scan_model.installed(self.directory))
        self.assertFalse(scan_model.verified(self.directory))

        def bad_download(name, destination):
            destination.write_bytes(b"x" * len(self.contents[name]))

        self.download.side_effect = bad_download
        with self.assertRaises(ValueError):
            scan_model.install(self.directory)
        self.assertEqual(good.read_bytes(), self.contents[good.name])
        self.assertEqual(damaged.read_bytes(), b"bad bytes")
        self.download.side_effect = self.download_file
        self.assertTrue(scan_model.install(self.directory))
        self.assertTrue(scan_model.verified(self.directory))

    def test_missing_and_oversized_files_are_incomplete(self):
        scan_model.install(self.directory)
        art = self.directory / "arts.json"
        art.unlink()
        self.assertFalse(scan_model.installed(self.directory))
        self.assertFalse(scan_model.verified(self.directory))
        art.write_bytes(self.contents[art.name] + b"x")
        self.assertFalse(scan_model.installed(self.directory))
        self.assertFalse(scan_model.verified(self.directory))

    def test_concurrent_installers_publish_a_single_valid_bundle(self):
        start = Barrier(2)

        def install():
            start.wait(timeout=5)
            return scan_model.install(self.directory)

        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(install)
            second = workers.submit(install)
            changed = first.result(timeout=15), second.result(timeout=15)
        self.assertTrue(any(changed))
        self.assertTrue(scan_model.verified(self.directory))


class ScanModelSetupTests(unittest.TestCase):
    def test_offline_status_distinguishes_an_optional_reader_from_a_required_or_damaged_one(self):
        from decklab.lib import scan_visual

        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "reader.onnx"
        packages = {name: type("Package", (), {"__version__": "test"}) for name in ("cv2", "onnxruntime")}
        with patch.dict(sys.modules, packages), patch.object(scan_model, "verified", return_value=True), \
                patch.object(scan_model, "COLLECTOR_MODEL", path), patch.object(scan_visual, "available", return_value=True), \
                patch.object(scan_model.urllib.request, "urlopen") as fetch, redirect_stdout(StringIO()):
            self.assertEqual(scan_model._status(), 0)
            self.assertEqual(scan_model._status(collector=True), 1)
            path.write_bytes(b"truncated")
            self.assertEqual(scan_model._status(), 1)
        fetch.assert_not_called()

    def test_collector_is_opt_in_and_status_uses_the_same_requirement(self):
        with patch.object(scan_model.venv, "activate", return_value=None), \
                patch.object(scan_model.subprocess, "run"), patch.object(scan_model, "install"), \
                patch.object(scan_model, "install_collector") as install, \
                patch.object(scan_model, "_status", return_value=0) as status, redirect_stdout(StringIO()):
            self.assertEqual(scan_model.main(["install"]), 0)
            install.assert_not_called()
            self.assertEqual(scan_model.main(["install", "--collector"]), 0)
            install.assert_called_once_with()
            status.assert_called_with(collector=True)
            self.assertEqual(scan_model.main(["status", "--collector"]), 0)
            install.assert_called_once_with()

    def test_collector_install_verifies_before_repair_and_reuses_verified_file(self):
        from decklab.lib import scan_field_reader

        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "collector" / "reader.onnx"
        data = b"a verified reader"
        self.enterContext(patch.object(scan_field_reader, "MODEL_SHA", hashlib.sha256(data).hexdigest()))
        self.enterContext(patch.object(scan_model, "COLLECTOR_SIZE", len(data)))
        with patch.object(scan_model.urllib.request, "urlopen") as fetch:
            fetch.return_value = BytesIO(data)
            self.assertTrue(scan_model.install_collector(path))
            self.assertEqual(fetch.call_args.args[0].full_url, scan_model.COLLECTOR_URL)
            self.assertFalse(scan_model.install_collector(path))
            self.assertEqual(fetch.call_count, 1)
            damaged = b"x" * len(data)
            path.write_bytes(damaged)
            fetch.return_value = BytesIO(b"y" * len(data))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                scan_model.install_collector(path)
            self.assertEqual(path.read_bytes(), damaged)
            fetch.return_value = BytesIO(data)
            self.assertTrue(scan_model.install_collector(path))
            self.assertEqual(path.read_bytes(), data)

    def test_response_cannot_exceed_the_pinned_download_size(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(scan_model, "ASSETS", {"arts.json": (4, "")}), \
                patch.object(scan_model.urllib.request, "urlopen", return_value=BytesIO(b"x" * 10)):
            path = Path(tmp) / "arts.json"
            with self.assertRaises(ValueError):
                scan_model._download("arts.json", path)
            self.assertLessEqual(path.stat().st_size, 4)

    def test_status_with_missing_packages_explains_setup_without_installing(self):
        with patch.object(scan_model.venv, "activate"), patch.object(scan_model, "verified", return_value=True), \
                patch.dict(sys.modules, {"cv2": object(), "onnxruntime": None}), patch.object(scan_model, "install") as install, \
                patch.object(scan_model.subprocess, "run") as run, redirect_stdout(StringIO()) as output:
            self.assertEqual(scan_model.main(["status"]), 1)
        self.assertIn("scan_model install", output.getvalue())
        install.assert_not_called()
        run.assert_not_called()

    def test_failed_package_install_stops_before_model_downloads(self):
        with patch.object(scan_model.venv, "activate", return_value=None), \
                patch.object(scan_model.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["pip"])), \
                patch.object(scan_model, "install") as install, redirect_stderr(StringIO()):
            self.assertEqual(scan_model.main(["install"]), 1)
        install.assert_not_called()
