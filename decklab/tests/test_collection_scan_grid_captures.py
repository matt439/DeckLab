"""Grid and scanner file attempts keep the identity assigned when their input is accepted."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_collection_scan_grid_ui import GRID_IMAGE


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class GridCaptureTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, GRID_IMAGE + scenario)

    def test_failed_file_retries_the_same_capture_and_expires_each_attempt(self):
        self.run_js(r"""
          const accepted = [], attempts = [], abandoned = [];
          let failDecode = true;
          globalThis.createImageBitmap = async (file) => {
            if (file.name === '02.jpg' && failDecode) throw Error('unreadable');
            return bitmap;
          };
          const grid = colScanGrid({isCurrent: () => true, canScan: () => true, onStart() {},
            accept(source, filename) {
              const capture = {id: accepted.length + 1, source, filename};
              accepted.push(capture);
              return capture;
            },
            abandon: capture => abandoned.push(capture),
            submit: async (_photo, current, label, _alternate, _finish, capture) => {
              assert(current());
              for (const attempt of attempts) assert(!attempt.current(), 'older read became current again');
              assert.equal(label, capture.source);
              attempts.push({current, capture});
              return attempts.length === 2 ? 'failed' : 'review';
            }});
          main.append(grid.element);
          await loadGridImage(grid, [{...file, name:'02.jpg'}, {...file, name:'01.jpg'}]);
          assert.equal(accepted.length, 0);
          gridAction(grid, 'Scan selected files'); await flush(100);
          same(accepted, [{id:1, source:'Batch 1, file 1', filename:'01.jpg'},
                          {id:2, source:'Batch 1, file 2', filename:'02.jpg'}]);
          assert.equal(attempts.length, 1);
          failDecode = false;
          gridAction(grid, 'Scan selected files'); await flush(100);
          gridAction(grid, 'Scan selected files'); await flush(100);
          assert.equal(accepted.length, 2);
          assert(attempts[0].capture === accepted[0]);
          assert(attempts[1].capture === accepted[1] && attempts[2].capture === accepted[1]);
          assert(attempts.every(attempt => !attempt.current()));
          gridAction(grid, 'Finish batch');
          assert.equal(abandoned.length, 0);
        """)

    def test_replacing_layout_or_discarding_page_retires_only_unfinished_slots(self):
        self.run_js(r"""
          const accepted = [], abandoned = [], results = ['failed', 'added', 'failed'];
          const grid = colScanGrid({isCurrent: () => true, canScan: () => true, onStart() {},
            accept(source) {
              const capture = {id: accepted.length + 1, source};
              accepted.push(capture);
              return capture;
            },
            abandon: capture => abandoned.push(capture.id),
            submit: async () => results.shift()});
          main.append(grid.element);
          await loadGridImage(grid);
          gridAction(grid, 'Scan selected slots'); await flush(100);
          const layout = grid.element.querySelector('[aria-label="Grid layout"]');
          layout.value = '3x3'; layout.fire('change');
          same(abandoned, [1]);
          gridAction(grid, 'Scan selected slots'); await flush(100);
          same(accepted.map(c => c.source), ['Page 1, row 1, column 1',
            'Page 1, row 1, column 1', 'Page 1, row 1, column 2']);
          gridAction(grid, 'Discard image');
          same(abandoned, [1, 3]);
        """)
