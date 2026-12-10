"""Send and retrieve synthetic scan diagnostics through the normal HTTP routes."""

import http.client
import json
import os
import threading
from contextlib import closing
from unittest import mock

from decklab.lib import access, scan_diagnostics, server_http
from decklab.lib.api import scan_diagnostics as api
from decklab.tests import test_collection_edit as collection

SEND = "/api/collection/scan-diagnostics"
DOWNLOAD = "/api/settings/scan-diagnostics"
RECORDING = {
    "format": "decklab-scan-debug", "version": 2, "transfer": "compact", "events": [], "motion": [], "samples": [],
    "captures": [{"source": "Live card 1", "recognition": {"read": {"name": "Sol Ring"}}}],
}


class ScanDiagnosticsTransferTests(collection.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.server = server_http.make_server("127.0.0.1", 0, web_dir=self.box.root)
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.addCleanup(self.worker.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, data=None, viewer="matt", write_header=True):
        headers = {"X-Deck-Lab-Viewer": viewer} if viewer else {}
        if write_header:
            headers["X-Deck-Lab"] = "1"
        if data is not None:
            headers["Content-Type"] = "application/json"
        with closing(http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)) as client:
            client.request(method, path, body=None if data is None else json.dumps(data), headers=headers)
            response = client.getresponse()
            return response.status, response.headers, json.loads(response.read())

    def test_household_auditor_sends_home_admin_downloads_and_retry_keeps_one_file(self):
        self.assertEqual(self.request("GET", DOWNLOAD)[0], 404)
        payload = {"profile": "user1", "space": "home", "recording": RECORDING}
        for _ in range(2):
            status, _, receipt = self.request("POST", SEND, payload, viewer="user1")
            self.assertEqual(status, 200, receipt)
        self.assertTrue(receipt["ok"])
        self.assertEqual(set(receipt), {"ok", "id"})
        files = list((self.box.data / "scan-diagnostics").iterdir())
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0], scan_diagnostics.latest_recording())
        self.assertIn(receipt["id"], files[0].name)
        status, headers, recording = self.request("GET", DOWNLOAD)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store, private")
        self.assertIn(files[0].name, headers["Content-Disposition"])
        self.assertEqual(recording, RECORDING)
        for viewer in ("user1", "user2", None):
            status, _, body = self.request("GET", DOWNLOAD, viewer=viewer)
            self.assertEqual(status, 403)
            self.assertNotIn("Sol Ring", json.dumps(body))
        self.assertEqual(self.writes, [])

    def test_private_spaces_anonymous_and_mismatched_sends_are_refused(self):
        payload = {"profile": "matt", "space": "home", "recording": RECORDING}
        for viewer in (None, "user1"):
            self.assertEqual(self.request("POST", SEND, payload, viewer=viewer)[0], 403)
        self.assertEqual(self.request("POST", SEND, payload, write_header=False)[0], 403)
        with access.using({"profile": "user2", "remote": True}):
            for space in ("user2", "home"):
                self.assertApiError(403, self.call, api.receive, "user2", space=space, recording=RECORDING)
        self.assertFalse((self.box.data / "scan-diagnostics").exists())

    def test_bad_and_oversized_recordings_do_not_write(self):
        for recording, expected in ((dict(RECORDING, transfer="full"), 400),
                                    (dict(RECORDING, samples=[{}] * 4), 400),
                                    (dict(RECORDING, captures=["bad"]), 400),
                                    (dict(RECORDING, photo="x" * api.MAX_BODY), 413)):
            status, _, _ = self.request("POST", SEND, {"profile": "matt", "space": "home", "recording": recording})
            self.assertEqual(status, expected)
        self.assertFalse((self.box.data / "scan-diagnostics").exists())

    def test_retention_and_failed_write_keep_existing_recordings(self):
        unrelated = self.box.data / "scan-diagnostics" / "notes.txt"
        unrelated.parent.mkdir()
        unrelated.write_text("keep", encoding="utf-8")
        with mock.patch.object(scan_diagnostics, "KEEP", 2):
            for index in range(2):
                scan_diagnostics.save(dict(RECORDING, duration_ms=index))
                os.utime(scan_diagnostics.latest_recording(), ns=(index, index))
            kept = set(unrelated.parent.iterdir())
            with mock.patch.object(scan_diagnostics, "atomic_write", side_effect=OSError("internal path")):
                with access.viewing("matt"):
                    self.assertApiError(503, self.call, api.receive, space="home", recording=RECORDING)
            self.assertEqual(set(unrelated.parent.iterdir()), kept)
            scan_diagnostics.save(dict(RECORDING, duration_ms=2))
        self.assertEqual(len(list(unrelated.parent.iterdir())), 3)
        self.assertEqual(json.loads(scan_diagnostics.latest_recording().read_bytes())["duration_ms"], 2)
        self.assertTrue(unrelated.exists())
