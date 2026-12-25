"""Static and Node parity tests for Deck Lab Simulator's web UI."""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[2] / "companion" / "web"


class CompanionWebUiParityTests(unittest.TestCase):
    def test_sidebar_css_classes_and_skip_link_parity(self):
        css = (WEB_DIR / "companion.css").read_text(encoding="utf-8") + "\n" + (
            WEB_DIR / "base.css"
        ).read_text(encoding="utf-8")
        decks_js = (WEB_DIR / "decks-tab.js").read_text(encoding="utf-8")
        index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")

        for cls in ("dl-deck-item", "is-selected", "dl-deck-item-title", "dl-deck-item-meta"):
            self.assertIn(f".{cls}", css, f"Missing CSS selector .{cls}")
            self.assertIn(cls, decks_js, f"decks-tab.js no longer emits {cls}")

        self.assertIn('aria-current": d.id === ui.selectedId ? "true" : null', decks_js)
        self.assertIn('href="#app-main"', index_html)
        self.assertIn('id="app-main"', index_html)

    def test_request_sequence_tokens_and_non_destructive_polling(self):
        decks_js = (WEB_DIR / "decks-tab.js").read_text(encoding="utf-8")
        forge_js = (WEB_DIR / "decks-forge.js").read_text(encoding="utf-8")
        addons_js = (WEB_DIR / "addons-drawer.js").read_text(encoding="utf-8")
        companion_js = (WEB_DIR / "companion.js").read_text(encoding="utf-8")

        self.assertIn("X-DeckLab-Requested", companion_js)
        for token in ("analysisSeq", "forgeSeq", "buylistSeq"):
            self.assertIn(token, decks_js, f"Missing monotonic request token {token}")
        self.assertIn("ui.analysis = null", decks_js)
        self.assertIn("buyDeckIds", decks_js)
        self.assertIn("draftDeckText", decks_js)
        self.assertIn("updateForgeRunsTable", forge_js)
        self.assertIn("drawerDirty", addons_js)
        self.assertIn('role="dialog"', (WEB_DIR / "index.html").read_text(encoding="utf-8"))

    def test_all_companion_js_modules_parse_cleanly_in_node(self):
        js_files = sorted(WEB_DIR.glob("*.js"))
        self.assertTrue(js_files)
        for path in js_files:
            res = subprocess.run(
                ["node", "--input-type=module", "--check"],
                input=path.read_text(encoding="utf-8"),
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(res.returncode, 0, f"Syntax check failed for {path.name}: {res.stderr}")

    def test_no_inline_event_handlers_in_index_html(self):
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", html, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
