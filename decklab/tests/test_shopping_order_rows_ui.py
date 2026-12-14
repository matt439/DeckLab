"""Additional-copies confirmations stay reviewed in Edit order; card/token row editing moved to Receive delivery."""
import unittest

from decklab.tests import test_shopping_order_edit_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingOrderRowsInteractionTests(unittest.TestCase):
    run_js = test_shopping_order_edit_ui.ShoppingOrderEditInteractionTests.run_js
    edit_js = test_shopping_order_edit_ui.ShoppingOrderEditInteractionTests.edit_js

    def rows_js(self, scenario):
        self.edit_js("""
          const originalCard = {name: "Llanowar Elves", set: "fdn", collector_number: "227", finish: "nonfoil",
            quantity: "2", condition: "", language: "", notes: "Original note"};
          const originalToken = {front: "Rabbit", back: "Dog", set: "", front_collector_number: "",
            back_collector_number: "", finish: "", quantity: "2", front_details: "1/1; green",
            back_details: "", notes: "pairing reported"};
          pending.components = [component({edit_rows: [originalCard], extra_copies: false, checks: ["Inspect the foil"]}),
            component({id: "tokens", kind: "tokens", edit_rows: [originalToken], quantity: 2, checks: []}),
            component({id: "precon", kind: "product", name: "Precon", extra_copies: true, checks: []})];
          const correctionAnswer = (body) => ({...previewAnswer, summary: "Confirm additional physical copies",
            checks: pending.components.map(part => ({component: part.id, checks: part.checks})),
            component: {id: body.component, kind: body.component === "precon" ? "product" : "cards",
              extra_copies: body.action === "extra_copies" ? !body.undo : false}});
        """ + scenario)

    def test_pre_arrival_card_and_token_row_editors_are_not_shown_in_edit_order(self):
        self.rows_js("""
          const sheet = openEdit();
          assert(!sheet.body.textContent.includes("Correct card details…"));
          assert(!sheet.body.textContent.includes("Correct token details…"));
          assert(sheet.body.textContent.includes("Confirm additional copies…"));
          assert(sheet.body.textContent.includes("Unmark additional copies…"));
        """)

    def test_additional_copy_mark_and_unmark_are_distinct_reviewed_actions(self):
        self.rows_js("""
          const writes = []; apiWrite = async (path, body) => {writes.push([path, body]); return correctionAnswer(body);};
          const sheet = openEdit(); button(sheet.body, "Confirm additional copies…").click(); const mark = latest();
          assert(mark.body.textContent.includes("rather than the same cards already added to the collection"));
          action(mark, "Preview change").click(); await settle();
          same(writes[0][1], {expect: "revision-1", order: pending.id, action: "extra_copies", component: "cards", undo: false});
          assert(mark.body.querySelector(".shop-order-preview").textContent.includes("Confirmed as additional physical copies"));
          mark.close(); button(sheet.body, "Unmark additional copies…").click(); const undo = latest();
          action(undo, "Preview change").click(); await settle();
          same(writes[1][1], {expect: "revision-1", order: pending.id, action: "extra_copies", component: "precon", undo: true});
          assert(undo.body.querySelector(".shop-order-preview").textContent.includes("Not confirmed as additional copies"));
          assert.equal(sheet.body.querySelectorAll("button").filter(item => item.textContent === "Confirm additional copies…").length, 1);
        """)

    def test_every_component_action_protects_dirty_record_and_pending_only_permissions(self):
        self.rows_js("""
          const sheet = openEdit(); type(sheet, "seller", "Unsaved details");
          for (const label of ["Confirm additional copies…", "Unmark additional copies…"]) {
            button(sheet.body, label).click(); assert.equal(sheets.length, 1);
            assert.equal(field(sheet, "seller").value, "Unsaved details");
            assert(sheet.body.textContent.includes("Save or undo the order details before changing a component"));
          }
          sheet.close(); pending.components.forEach(part => {part.status = "received";});
          const received = openEdit(); assert.equal(received.body.querySelector("[data-order-check-component]"), null); received.close();
          pending.components.forEach(part => {part.status = "pending";});
          const forbidden = openEdit(); state.may.admin = false; state.may.orders = false;
          button(forbidden.body, "Confirm additional copies…").click(); assert.equal(latest(), forbidden);
        """)

    def test_failed_extra_apply_disables_controls_on_stale_conflict(self):
        self.rows_js("""
          for (const code of [400, 409]) {
            clear(main); apiWrite = async (path, body) => {if (path.endsWith("/preview")) return correctionAnswer(body);
              throw new ApiError(code, "Database changed or unavailable");};
            const parent = openEdit(); button(parent.body, "Confirm additional copies…").click(); const sheet = latest();
            action(sheet, "Preview change").click(); await settle(); action(sheet, "Save change").click(); await settle();
            assert(!sheet.closed);
            assert.equal(action(sheet, "Preview change").disabled, code === 409);
            assert.equal(button(parent.body, "Confirm additional copies…").disabled, code === 409);
            if (code === 409) assert(button(sheet.body, "Refresh Shopping"));
            shopCloseQueueSheets();
          }
        """)


if __name__ == "__main__":
    unittest.main()
