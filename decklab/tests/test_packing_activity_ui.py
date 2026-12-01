"""A collector resumes saved checks without polling other players' activity."""
import unittest

from decklab.tests import test_assembly_progress_ui as progress
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class PackingActivityUiTests(unittest.TestCase):
    run_js = progress.AssemblyProgressUiTests.run_js

    def test_open_checklist_does_not_poll_or_display_another_collector(self):
        self.run_js("""
          const root = open(plan()); await settle();
          tiles(root)[0].click(); await settle();
          assert.equal(posts.length,1);
          for (let i=0;i<3;i++) await poll();
          document.hidden=true; document.fire('visibilitychange');
          document.hidden=false; document.fire('visibilitychange'); await settle();
          assert.equal(posts.length,1); same(checked(root),['true']);
          assert(!root.querySelector('.pack-last-activity'));
          assert(!root.textContent.includes('both of you'));
        """)
