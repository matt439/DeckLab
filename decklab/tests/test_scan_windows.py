"""Exercise pipe lifetime and timeouts on every OS, without requiring a Windows OCR language."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib import scan_windows


_FAKE_ENGINE = """
import base64, json, sys, time
from pathlib import Path
for request in sys.stdin.buffer:
    path = Path(base64.b64decode(request).decode("utf-8"))
    if path.name == "wait":
        time.sleep(10)
    if path.name == "broken":
        print('#< CLIXML', flush=True)
        break
    reply = {"error": "image"} if path.name == "bad-picture" else {"lines": [str(path), "FDN • EN"]}
    print(json.dumps(reply), flush=True)
"""


class WindowsWorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = scan_windows.Worker()
        self.addCleanup(self.worker.close)
        # Use real OS pipes, including closure on timeout. Only the binary being run is replaced.
        popen = subprocess.Popen

        def launch(command, **kwargs):
            self.assertEqual(command[0], "PowerShell")
            return popen([sys.executable, "-u", "-c", _FAKE_ENGINE], **kwargs)

        self.launched = self.enterContext(mock.patch.object(scan_windows.subprocess, "Popen", side_effect=launch))

    def read(self, filename, timeout=5):
        return self.worker.read("PowerShell", filename, timeout)

    def test_paths_are_data_and_a_stack_initializes_the_engine_once(self):
        for filename in ("one", "Éowyn's $card (1).png"):
            self.assertEqual(self.read(filename), [str(Path(filename).resolve()), "FDN • EN"])
        self.assertEqual(self.launched.call_count, 1)

    def test_a_timeout_kills_the_old_worker_before_a_retry(self):
        self.read("first")
        first = self.worker.process
        with self.assertRaisesRegex(scan_windows.WorkerError, "too long"):
            self.read("wait", timeout=0.1)
        self.assertIsNotNone(first.poll())
        self.assertEqual(self.read("second")[0], str(Path("second").resolve()))
        self.assertEqual(self.launched.call_count, 2)

    def test_review_timeout_while_another_scan_owns_the_worker_leaves_it_running(self):
        self.read("first")
        first = self.worker.process
        with self.worker.lock, self.assertRaisesRegex(scan_windows.WorkerError, "too long"):
            self.read("second", timeout=.01)
        self.assertIs(self.worker.process, first)
        self.assertEqual(self.read("third")[0], str(Path("third").resolve()))

    def test_idle_shutdown_releases_the_engine_and_a_later_scan_starts_it_again(self):
        with mock.patch.object(scan_windows, "IDLE_SECONDS", 0.05):
            self.read("first")
            timer = self.worker.timer
            if timer:
                timer.join(5)
        self.assertIsNone(self.worker.process)
        self.read("second")
        self.assertEqual(self.launched.call_count, 2)

    def test_protocol_errors_are_plain_messages_and_the_worker_recovers(self):
        with self.assertRaisesRegex(scan_windows.WorkerError, "isn't a picture Windows can open"):
            self.read("bad-picture")
        with self.assertRaisesRegex(scan_windows.WorkerError, "^The OCR engine couldn't read the photo\\.$"):
            self.read("broken")
        self.assertEqual(self.read("third")[-1], "FDN • EN")
