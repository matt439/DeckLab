"""Pre-arrival Split shipment UI was cut because Receive delivery handles partial arrivals cleanly."""
import unittest

from decklab.tests import test_shopping_order_edit_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingOrderSplitInteractionTests(unittest.TestCase):
    run_js = test_shopping_order_edit_ui.ShoppingOrderEditInteractionTests.run_js
    edit_js = test_shopping_order_edit_ui.ShoppingOrderEditInteractionTests.edit_js

    def test_split_shipment_button_is_not_offered_in_edit_order(self):
        self.edit_js("""
          pending.components = [component({edit_rows: [{name: "Llanowar Elves", set: "fdn", collector_number: "227",
            finish: "nonfoil", quantity: "3", condition: "", language: "", notes: ""}], checks: ["Confirm art"]})];
          const sheet = openEdit();
          assert(!sheet.body.textContent.includes("Split shipment…"));
          assert(sheet.body.textContent.includes("Add check…"));
          assert(sheet.body.textContent.includes("Cancel part…"));
        """)


if __name__ == "__main__":
    unittest.main()
