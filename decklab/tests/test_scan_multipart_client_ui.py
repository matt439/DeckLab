"""WS-E client tests: binary multipart/form-data upload contract, Blob retention,
lazy base64 conversion for secondary endpoints, and JSON fallback."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui

MULTIPART_FIXTURE = """
  function bytesToBase64(bytes) {
    let binary = '';
    for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
    return btoa(binary);
  }
  class FakeBlob {
    constructor(parts = [], options = {}) {
      const chunks = parts.map(p => p instanceof Uint8Array ? p : new TextEncoder().encode(String(p)));
      const total = chunks.reduce((n, c) => n + c.length, 0);
      this.bytes = new Uint8Array(total);
      let off = 0;
      for (const c of chunks) { this.bytes.set(c, off); off += c.length; }
      this.size = total;
      this.type = options.type || '';
    }
  }
  class FakeFormData {
    constructor() { this.entriesList = []; }
    append(name, value, filename) { this.entriesList.push({name, value, filename}); }
    getAll(name) { return this.entriesList.filter(e => e.name === name).map(e => e.value); }
  }
  globalThis.Blob = window.Blob = FakeBlob;
  globalThis.FormData = window.FormData = FakeFormData;
  let readerCalls = 0;
  globalThis.FileReader = class {
    readAsDataURL(blob) {
      readerCalls++;
      const encoded = blob && blob.bytes ? bytesToBase64(blob.bytes) : 'QUJD';
      this.result = 'data:image/jpeg;base64,' + encoded;
      this.onload();
    }
  };
  let blobUrlSeq = 0;
  const revokedUrls = [];
  globalThis.URL = window.URL = {
    createObjectURL: () => 'blob:mock-' + (++blobUrlSeq),
    revokeObjectURL: u => revokedUrls.push(u),
  };
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanMultipartClientTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + MULTIPART_FIXTURE + scenario)

    def test_live_burst_sends_binary_multipart_matching_contract_without_base64_bloat(self):
        self.run_js(r"""
          const primaryBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x11, 0x22, 0x33]);
          const altBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x44, 0x55, 0x66, 0x77]);
          const ctx = openScanSheet(draw());
          const requests = [];
          const realApi = api;
          globalThis.fetch = async (url, options) => {
            requests.push({url, options});
            return {ok: true, status: 200, headers: {get: () => null}, json: async () => ELVES};
          };
          api = realApi;
          let encodeIndex = 0;
          const realCreate = document.createElement;
          const attachBlob = node => {
            node.toBlob = (cb, type) => cb(new Blob([++encodeIndex === 1 ? primaryBytes : altBytes], {type}));
            return node;
          };
          // Patch existing live canvases once started so encodePresentation produces real Blobs.
          const session = {
            still: attachBlob(document.createElement('canvas')),
            alternateStill: attachBlob(document.createElement('canvas')),
            best: {score: 54},
            second: {score: 51},
          };
          const {best, alternate} = encodePresentation(session, true, COL_LIVE_QUALITY);
          const [primaryBlob, altBlob] = await Promise.all([best, alternate]);
          assert(primaryBlob instanceof Blob && altBlob instanceof Blob);
          assert.equal(readerCalls, 0, 'Binary encode path must not run FileReader/base64');

          const answer = await colScanReadRequest(
            {space: 'home', photo: primaryBlob, alternate_photo: altBlob, diagnostics: true, recording: {id: 'abc', capture: 1}},
            {retryBusy: true, signal: new AbortController().signal, current: () => true});
          assert.equal(answer.ok, true);
          assert.equal(requests.length, 1);
          const req = requests[0];
          assert.equal(req.url, '/api/collection/scan');
          assert.equal(req.options.method, 'POST');
          assert.equal(req.options.headers['X-Deck-Lab'], '1');
          assert.equal(req.options.headers['Accept'], 'application/json');
          assert.equal(req.options.headers['X-Deck-Lab-Viewer'], 'matt');
          assert.equal(req.options.headers['Content-Type'], undefined, 'fetch must set multipart boundary');
          assert(req.options.body instanceof FormData);
          const names = req.options.body.entriesList.map(e => e.name);
          same(names, ['meta', 'photo', 'alternate_photo']);
          const meta = JSON.parse(req.options.body.getAll('meta')[0]);
          same(meta, {profile: 'matt', space: 'home', diagnostics: true, recording: {id: 'abc', capture: 1}});
          assert(!('photo' in meta) && !('alternate_photo' in meta));
          assert.equal(req.options.body.getAll('photo')[0], primaryBlob);
          assert.equal(req.options.body.getAll('alternate_photo')[0], altBlob);
          assert.equal(readerCalls, 0, 'Multipart upload must never base64-encode Blobs');
          ctx.sheet.close();
        """)

    def test_footer_omits_alternate_and_429_retry_rebuilds_fresh_multipart(self):
        self.run_js(r"""
          const primaryBytes = new Uint8Array([0xff, 0xd8, 0x01, 0x02]);
          const altBytes = new Uint8Array([0xff, 0xd8, 0x03, 0x04]);
          const primaryBlob = new Blob([primaryBytes], {type: 'image/jpeg'});
          const altBlob = new Blob([altBytes], {type: 'image/jpeg'});
          as('matt', MAY.admin);
          const seen = [];
          const prevTimeout = globalThis.setTimeout;
          globalThis.setTimeout = (fn, ms) => ms === 350 ? (Promise.resolve().then(fn), -1) : prevTimeout(fn, ms);
          globalThis.fetch = async (url, options) => {
            seen.push({url, body: options.body});
            if (seen.length === 1) {
              return {ok: false, status: 429, headers: {get: () => null}, json: async () => ({error: 'Busy'})};
            }
            return {ok: true, status: 200, headers: {get: () => null}, json: async () => ELVES};
          };
          const answer = await colScanReadRequest(
            {space: 'home', photo: primaryBlob, alternate_photo: altBlob, footer: true, audit: true},
            {retryBusy: true, signal: new AbortController().signal, current: () => true});
          assert.equal(answer.ok, true);
          assert.equal(seen.length, 2, '429 retries cleanly with multipart FormData');
          assert.notEqual(seen[0].body, seen[1].body, 'Each retry constructs a fresh FormData');
          for (const attempt of seen) {
            same(attempt.body.entriesList.map(e => e.name), ['meta', 'photo'],
              'footer:true must never send alternate_photo part');
            const meta = JSON.parse(attempt.body.getAll('meta')[0]);
            same(meta, {profile: 'matt', space: 'home', footer: true, audit: true});
          }
          globalThis.setTimeout = prevTimeout;
        """)

    def test_retained_blob_preview_lazy_printings_and_set_lookup_convert_only_on_demand(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const jpeg = new Uint8Array([0xff, 0xd8, 0xaa, 0xbb, 0xcc]);
          const expectedB64 = bytesToBase64(jpeg);
          const blob = new Blob([jpeg], {type: 'image/jpeg'});
          const name = 'Sol Ring';
          const printing = {set: 'c17', set_name: 'Commander 2017', collector_number: '5',
            finishes: ['nonfoil', 'foil'], img_small: '/img/c17/5'};
          const readName = {ok: true, space: 'home', read: {name, name_exact: true},
            proposals: [proposal(name, 'c17', '5', 'name', {...printing, finish: ''}),
                        proposal(name, 'c17', '1', 'name', {...printing, collector_number: '1', finish: ''})]};
          const ctx = openAuditScan({mode: 'section', scan: {available: true, printing_review: true},
            space: 'home', title: 'Audit section', rows: [], current: () => true, finish() {}});

          // Hold a binary Blob photo directly on an unsure entry.
          colScanShrink = async () => blob;
          const apiCalls = [];
          globalThis.fetch = async (url, options) => {
            apiCalls.push({url, options});
            if (url === '/api/collection/scan') {
              return {ok: true, status: 200, headers: {get: () => null}, json: async () => readName};
            }
            if (url === '/api/collection/scan/printings') {
              const payload = JSON.parse(options.body);
              assert.equal(payload.photo, expectedB64);
              return {ok: true, status: 200, headers: {get: () => null},
                json: async () => ({ok: true, space: 'home', name, proposals: [printing], compared: 1, message: 'Matched.'})};
            }
            if (url === '/api/collection/scan/sets') {
              const payload = JSON.parse(options.body);
              assert.equal(payload.photo, expectedB64);
              return {ok: true, status: 200, headers: {get: () => null},
                json: async () => ({ok: true, space: 'home', catalogue: [], suggestions: []})};
            }
            throw Error('Unexpected fetch ' + url);
          };
          await shoot(ctx);
          const entry = ctx.unsure[0];
          assert(entry && ctx.reviewPhotos.get(entry).photo instanceof Blob, 'Retained review photo stays a binary Blob');
          assert(colScanCanHoldPhoto(ctx), 'Photo budget accounting supports binary Blobs');
          assert(colScanCanReplacePhoto(ctx, entry, blob));
          assert.equal(colScanPhotoBlob(blob), blob, 'colScanPhotoBlob returns Blob directly without re-decoding');
          // Non-live shoot eagerly called /api/collection/scan/printings with lazily base64-encoded photo.
          same(apiCalls.map(c => c.url), ['/api/collection/scan', '/api/collection/scan/printings']);
          assert(apiCalls[0].options.body instanceof FormData, '/api/collection/scan used multipart');
          assert.equal(typeof apiCalls[1].options.body, 'string', '/api/collection/scan/printings used JSON');
          const preview = ctx.sheet.body.querySelector('.col-scan-source-photo');
          const img = preview && preview.querySelector('img');
          assert(img && img.getAttribute('src').startsWith('blob:'), 'Blob preview renders via object URL');

          // Secondary "Identify the set in this photo" lazily converts Blob to base64 JSON.
          const setLookup = ctx.sheet.body.querySelector('.scan-set-lookup');
          assert(setLookup);
          setLookup.open = true; setLookup.fire('toggle'); await flush();
          assert.equal(apiCalls.at(-1).url, '/api/collection/scan/sets');

          ctx.sheet.close();
          assert(revokedUrls.length >= 1, 'Closing sheet revokes Blob preview object URL');
        """)

    def test_default_shrink_keeps_base64_for_other_callers_and_falls_back_without_formdata(self):
        self.run_js(r"""
          const raw = new Uint8Array([0xff, 0xd8, 0x09, 0x08]);
          const expectedB64 = bytesToBase64(raw);
          globalThis.createImageBitmap = async () => ({width: 200, height: 280, close() {}});
          const realCreate = document.createElement;
          document.createElement = tag => {
            const node = realCreate(tag);
            if (tag === 'canvas') node.toBlob = (cb, type) => cb(new Blob([raw], {type}));
            return node;
          };
          // Default colScanShrink (used by tokens-scan.js & scan-set-lookup.js) still returns base64 string.
          const b64 = await shrinkCameraPhoto({name: 'token.jpg'});
          assert.equal(b64, expectedB64);
          // Binary mode returns Blob directly when FormData is present.
          const binary = await shrinkCameraPhoto({name: 'card.jpg'}, {binary: true});
          assert(binary instanceof Blob);

          // Without FormData, binary mode and colScanReadRequest fall back cleanly to JSON base64.
          globalThis.FormData = window.FormData = undefined;
          const fallback = await shrinkCameraPhoto({name: 'card.jpg'}, {binary: true});
          assert.equal(fallback, expectedB64);
          const jsonCalls = [];
          apiWrite = async (path, body) => { jsonCalls.push({path, body}); return ELVES; };
          const answer = await colScanReadRequest({space: 'home', photo: binary},
            {signal: new AbortController().signal, current: () => true});
          assert.equal(answer.ok, true);
          assert.equal(jsonCalls.length, 1);
          assert.equal(jsonCalls[0].path, '/api/collection/scan');
          assert.equal(jsonCalls[0].body.photo, expectedB64);
        """)


if __name__ == "__main__":
    unittest.main()
