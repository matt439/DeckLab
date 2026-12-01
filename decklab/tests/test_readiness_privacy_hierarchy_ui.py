"""Self-contained publication decisions over the real page scripts."""
import unittest

from decklab.tests import test_visibility_ui as visibility


@unittest.skipUnless(visibility.NODE, "Node.js is not installed")
class PublicationHierarchyTests(unittest.TestCase):
    run_js = visibility.VisibilityUiTests.run_js

    def test_confirmation_names_full_audience_and_failed_preview_at_action(self):
        self.run_js(r"""
          await openVisibility(); failPreview=true;
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          const audience = sheet().textContent;
          assert(audience.includes('read-only access to everyone signed in to Deck Lab'));
          assert(audience.includes('visitors on the home network, even without a chosen profile'));
          assert(audience.includes('Away from home, sign-in is required'));
          const warning = sheet().querySelector('[role=alert]');
          assert(warning.getAttribute('class').includes('note-warn'));
          assert(warning.textContent.includes('Preview unavailable'));
          assert.equal(sheet().querySelector('[data-action=confirm]').textContent, 'Make public without preview');
          assert.equal(sent.length,0);
          await answer('cancel');
          assert.equal(sent.length,0);
          failPreview=false;
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert(!sheet().querySelector('[role=alert]'));
          assert.equal(sheet().querySelector('[data-action=confirm]').textContent, 'Make public');
          await answer('confirm'); assert.equal(sent.length,1);
        """)
