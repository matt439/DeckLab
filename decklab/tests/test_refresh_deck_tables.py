"""Inventory previews and writes leave archived availability evidence intact."""
from decklab.lib import inventory, pool
from decklab.lib.inventory import orders  # noqa: F401 - registers order.add
from decklab.lib.state import Actor
from decklab.tests import test_pool as support

setUpModule = support.setUpModule
tearDownModule = support.tearDownModule
TESTER = Actor("test", "Tester", None, "test")


class ArchivedAvailabilityTests(support.PoolTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.magic / "decks/casual/test.md"
        self.text = support.deck_md("Test", "idea", "Deck\n2 Llanowar Elves (FDN) 227\n58 Forest\n",
                                    table="| Llanowar Elves | 2 | 0 | **2** | ~$1.20 | ~$2.40 | keep this hand note |\n"
                                          "| **Total** | | | **2** | | | |\n")
        self.write("decks/casual/test.md", self.text)

    def order(self):
        row = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "nonfoil",
               "quantity": "2", "condition": "", "language": "", "notes": ""}
        record = {"id": "2026-10-12-shop", "seller": "Shop", "ordered_on": "2026-10-12", "sources": [], "notes": ""}
        return inventory.Op("order.add", {"record": record, "cards": {"rows": [row]}, "repo": str(self.magic.parent),
                                          "check_cards": False})

    def test_order_updates_live_supply_and_keeps_the_archived_table_exact(self):
        self.write("decks/casual/older.md", support.deck_md("No table", "idea", "Deck\n1 Opt\n"))
        before = inventory.current()
        preview, _ = inventory.preview(self.order())
        self.assertEqual(preview.decks, before.decks)
        self.assertNotIn("Llanowar Elves", pool.load_pool().on_the_way)
        saved, _ = inventory.apply(self.order(), TESTER, "Order from Shop")
        self.assertEqual(saved.decks, before.decks)
        self.assertEqual(saved.decks_revision, before.decks_revision)
        self.assertEqual(self.path.read_text(encoding="utf-8"), self.text)
        self.assertEqual(sum(quantity for _, quantity in pool.load_pool().on_the_way["Llanowar Elves"]), 2)
