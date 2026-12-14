"""E5-S33 under Node: a shop line that was cut short or wrongly matched says so on Shopping.

Run: python scripts/test_fixtures.py decklab.tests.test_shopping_snapshot_accuracy_ui
"""
import unittest

from decklab.tests import test_shopping_snapshot_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class SnapshotLineAccuracyTests(unittest.TestCase):
    run_js = test_shopping_snapshot_ui.ShoppingSnapshotTests.run_js
    run_snapshot_js = test_shopping_snapshot_ui.ShoppingSnapshotTests.run_snapshot_js

    def test_structured_shop_words_preserve_unknowns_zero_and_printing_mismatch_evidence(self):
        self.run_snapshot_js("""
          for(const shop of ['MTGMate','Games Portal']) for(const status of
              ['in_stock','out_of_stock','not_listed','not_matched','not_eligible','token','unknown','not_checked']) {
            for(const amount of ['0.00','4.50',null]) {
              const evidence=snap({shop,status,price_aud:amount,shop_sets:['fdn','new']}), before=JSON.stringify(evidence);
              const words=shopSnapshotWords(evidence)[0], summary=shopSnapshotSummary(evidence,words);
              assert.equal(summary.textContent,words,'layout must retain the exact evidence wording');
              assert.equal(JSON.stringify(evidence),before);
              if(!['in_stock','out_of_stock'].includes(status)) assert.equal(summary.querySelector('.shop-snapshot-price'),null);
              if(amount==='0.00'&&['in_stock','out_of_stock'].includes(status))
                assert.equal(summary.querySelector('.shop-snapshot-price').textContent,'A$0.00');
            }
          }
        """)

    def test_a_first_page_only_line_says_more_results_were_not_read(self):
        self.run_snapshot_js("""
          const portal = extra => snap({shop: "Games Portal", url: null, ...extra});
          draw([row("Sol Ring", {queue_row: 1, shop_snapshots: [snap(), portal({partial: true})]}),
            row("Rare Thing", {queue_row: 2, shop_snapshots: [portal({status: "not_listed", price_aud: null, set: null, partial: true})]})]);
          const lines = queueRow("Sol Ring").querySelectorAll(".shop-snapshot");
          assert(!lines[0].textContent.includes("first page only"), "MTGMate's whole page has no flag");
          assert(lines[1].textContent.includes("first page only, more results not read"), lines[1].textContent);
          assert(lines[1].querySelector("[data-shop-snapshot-partial]"));
          const unlisted = queueRow("Rare Thing").querySelector(".shop-snapshot");
          assert(unlisted.textContent.includes("Games Portal: not listed"));
          assert(unlisted.textContent.includes("first page only, more results not read"), unlisted.textContent);
          const marker = shopSnapshotMarker({shop_snapshots: [portal({partial: true})]});
          assert(marker.getAttribute("aria-label").includes("first page only, more results not read"));
        """)

    def test_an_exact_row_the_shop_lists_elsewhere_names_the_shops_sets(self):
        self.run_snapshot_js("""
          draw([row("Sol Ring", {queue_row: 1, printing: "exact", set: "ltc", collector_number: "284",
            shop_snapshot: snap({status: "not_matched", price_aud: null, stock: null, set: null, url: null,
              shop_sets: ["c16", "cmm", "<b>", 7]})})]);
          const line = queueRow("Sol Ring").querySelector(".shop-snapshot");
          assert(line.textContent.includes("MTGMate: listed, but not matched to your printing (the shop's sets: C16, CMM)"),
            line.textContent);
          assert(!line.textContent.includes("A$"));
          assert(!line.textContent.includes("not listed"));
          assert.equal(line.getAttribute("data-shop-snapshot"), "not_matched");
        """)

    def test_a_token_row_says_token_cards_arent_checked(self):
        self.run_snapshot_js("""
          draw([row("Treasure", {queue_row: 1, is_token: true,
            shop_snapshot: snap({status: "token", price_aud: null, stock: null, set: null, url: null, fetched_at: null})})]);
          const line = queueRow("Treasure").querySelector(".shop-snapshot");
          assert(line.textContent.includes("MTGMate: token cards aren't checked at this shop"), line.textContent);
          assert(!line.textContent.includes("A$"));
          assert.equal(line.querySelector("time"), null);
          assert.equal(queueRow("Treasure").querySelector(".shop-history-open"), null, "no history is kept for a token");
        """)

@unittest.skipUnless(NODE, "Node.js isn't installed")
class MissingCardFirstPageTests(unittest.TestCase):
    run_js = test_shopping_snapshot_ui.ShoppingSnapshotTests.run_js

    def test_a_missing_cards_first_page_only_evidence_says_so_and_an_unknown_never_does(self):
        self.run_js("""
          const snap = (extra = {}) => ({shop: "Games Portal", scope: "nonfoil", status: "in_stock",
            fetched_at: "2026-11-02T03:05:00+11:00", price_aud: "0.25", stock: 1, set: "fdn", collector_number: "100",
            finish: "nonfoil", url: null, in_stock_printings: 1, error: null, back_in_stock: false, newly_in_stock: false,
            carried: false, ...extra});
          const said = extra => shopMissingSnapshotLine({shop_snapshots: [snap(extra)]}).textContent;
          assert(said({partial: true}).includes("first page only, more results not read"), said({partial: true}));
          assert(said({status: "not_listed", price_aud: null, stock: null, set: null, collector_number: null, finish: null,
            partial: true}).includes("Games Portal: no nonfoil printing listed in the saved check."));
          assert(said({status: "not_listed", price_aud: null, stock: null, set: null, collector_number: null, finish: null,
            partial: true}).includes("first page only, more results not read"));
          for (const extra of [{}, {partial: false}, {partial: "true"}, {status: "unknown", partial: true}])
            assert(!said(extra).includes("first page only"), JSON.stringify(extra));
        """)


if __name__ == "__main__":
    unittest.main()
