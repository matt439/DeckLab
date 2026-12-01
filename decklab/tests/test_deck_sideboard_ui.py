"""The deck page retains its sideboard cards and written advice after game recording retires."""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, WEB, RUNNER


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckSideboardUiTests(unittest.TestCase):
    def test_home_and_personal_decks_keep_sideboard_cards_and_notes(self):
        scenario = r"""
          const reads = [];
          const originalApi = api;
          api = async path => { reads.push(path); return originalApi(path); };
          for (const [viewer, space, id] of [
            ['matt', 'home', 'casual/test'], ['user2', 'user2', 'user2/casual/test']
          ]) {
            state.profile = {id: viewer, space};
            const page = makePage();
            Object.assign(page.summary, {space, id, sideboard_count: 2});
            page.sections.Sideboard = [{qty: 2, name: 'Shield', card: card('Shield', 'Instant', 1)}];
            page.guide = {changed_on: '2026-10-14', sections: [
              {title: 'Sideboard notes', markdown: 'Keep **Shield** ready.'}
            ]};
            clear(main);
            location.hash = '#/deck?id=' + encodeURIComponent(id);
            drawDeck(page, deckViewOf(parseHash().params));
            const guide = panel('overview').querySelector('#sec-guide');
            assert(guide.textContent.includes('Sideboard notes'));
            assert(guide.textContent.includes('Keep Shield ready.'));
            assert(guide.textContent.includes('2026-10-14'));
            assert(!panel('overview').querySelector('#sec-sideboard'));
            tab('cards').click();
            const sideboard = panel('cards').querySelectorAll('.type-group')
              .find(group => group.querySelector('h3').textContent.startsWith('Sideboard'));
            assert(sideboard && sideboard.textContent.includes('Shield'));
            assert.equal(sideboard.querySelector('.count').textContent, '(2)');
          }
          assert(!reads.some(path => /^\/api\/play(?:[/?]|$)/.test(path)));
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), PAGE + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
