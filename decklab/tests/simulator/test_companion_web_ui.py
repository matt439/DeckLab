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
                input=path.read_bytes(),
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(res.returncode, 0, f"Syntax check failed for {path.name}: {res.stderr.decode('utf-8', 'replace')}")

    def test_no_inline_event_handlers_in_index_html(self):
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", html, re.IGNORECASE))
        # Ensure zero inline <script> blocks (every script tag must carry src=).
        for match in re.finditer(r"<script\b([^>]*)>", html, re.IGNORECASE):
            self.assertIn("src=", match.group(1), f"Inline script tag found: {match.group(0)}")

    def test_panels_css_parity_and_asset_load_order(self):
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        base_css = (WEB_DIR / "base.css").read_text(encoding="utf-8")
        comp_css = (WEB_DIR / "companion.css").read_text(encoding="utf-8")
        panels_css = (WEB_DIR / "panels.css").read_text(encoding="utf-8")
        all_css = f"{base_css}\n{comp_css}\n{panels_css}"

        # Stylesheet and script ordering in index.html.
        self.assertLess(html.index('href="/companion.css"'), html.index('href="/panels.css"'))
        self.assertLess(html.index('src="/decks-analysis-panels.js"'), html.index('src="/decks-analysis.js"'))
        self.assertLess(html.index('src="/decks-forge-detail.js"'), html.index('src="/decks-forge.js"'))

        # All new classes emitted by panels/detail/forge modules must exist in CSS.
        defined = set(re.findall(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)", all_css))
        cls_re = re.compile(r'\bclass(?:Name)?\s*[:=]\s*(?:"([^"]*)"|\'([^\']*)\'|`([^`]*)`)')
        for fname in ("decks-analysis-panels.js", "decks-forge-detail.js", "decks-forge.js"):
            js = (WEB_DIR / fname).read_text(encoding="utf-8")
            used: set[str] = set()
            for m in cls_re.finditer(js):
                raw = next(g for g in m.groups() if g is not None)
                chunks = [re.sub(r"\$\{[^}]*\}", " ", raw)]
                for expr in re.findall(r"\$\{([^}]*)\}", raw):
                    chunks.extend(re.findall(r'["\']([^"\']+)["\']', expr))
                for chunk in chunks:
                    for tok in chunk.split():
                        if re.fullmatch(r"[a-zA-Z_-][a-zA-Z0-9_-]*", tok) and not tok.endswith("-"):
                            used.add(tok)
            for m in re.finditer(r'\b(?:cls|bar)\s*:\s*"([^"]+)"', js):
                used.update(m.group(1).split())
            missing = sorted(c for c in used if c not in defined)
            self.assertEqual(missing, [], f"Missing CSS classes for {fname}: {missing}")

        for cls in (
            "dl-analysis-extras", "dl-analysis-grid", "dl-guidance-list", "dl-guidance-tip",
            "dl-pill-row", "dl-source-table", "dl-target-list", "dl-target-bar",
            "dl-target-fill", "dl-breakdown-group", "dl-card-toolbar", "dl-qty-input",
        ):
            self.assertIn(f".{cls}", panels_css, f"Expected .{cls} in panels.css")


if __name__ == "__main__":
    unittest.main()
