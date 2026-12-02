"""Placed-order interactions under Node's DOM double; no device or live-data writes."""
import unittest

from decklab.tests import test_shopping_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingOrderInteractionTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_orders_js

    def order_js(self, scenario):
        self.run_js("""
          state.profile = {id: "matt", name: "Matt", role: "admin", space: "home"};
          state.may = {admin: true, orders: true, see_inventory: ["home"]};
          const data = {...empty, queue_revision: "revision-1", to_buy: [row("Alpha", {quantity: 3, queue_row: 1})]};
          const sheets = [], realSheet = openSheet;
          openSheet = (...args) => {const sheet = realSheet(...args); sheets.push(sheet); return sheet;};
          const latest = () => sheets.at(-1);
          const field = (sheet, key) => {
            const input = sheet.body.querySelector(`[data-order-field=${key}]`);
            assert(input, `Order field ${key}`); return input;
          };
          const type = (sheet, key, value) => {const input = field(sheet, key); input.value = value; input.fire("input");};
          const button = (node, text) => {const found = node.querySelectorAll("button").find(item => item.textContent === text);
            assert(found, `Button ${text}`); return found;};
          const action = (sheet, text) => button(sheet.foot, text);
          const settle = async () => {await null; await null; await null; await null;};
          const openOrder = () => {drawShopping(data); const button = main.querySelector(".shop-order-add");
            assert(button, "Record order button"); button.click(); return latest();};
          const paste = (sheet, text = "2 Alpha (FDN) 2 foil") => {type(sheet, "cards_text", text); button(sheet.body, "Add pasted cards").click();};
          const previewAnswer = {preview: "signed-preview", order: "2026-10-15-shop", revision: "revision-1",
            summary: "Order: 2 cards, 2 token cards, a product", counts: {cards: 2},
            checks: [{component: "cards", checks: ["Check the art"]}],
            watchlist_reduced: [{name: "Alpha", for: "Otters", quantity: 2, left: 1}],
            changes: ["Record pending cards"], warnings: []};
          const savedAnswer = {saved: true, order: previewAnswer.order};
          toast = () => {};
        """ + scenario)

    def test_order_form_needs_admin_home_permission_and_revision(self):
        self.order_js("""
          apiWrite = async () => {throw new Error("Must not write");};
          for (const profile of [{id: "user1", role: "member", space: "home"}, {id: "user2", role: "member", space: "user2"}]) {
            clear(main); state.profile = profile;
            state.may = {admin: false, orders: true, see_inventory: ["home"]}; drawShopping(data);
            assert.equal(main.querySelector(".shop-order-add"), null);
          }
          state.profile = {id: "matt", role: "admin", space: "home"};
          state.may = {admin: true, orders: true, see_inventory: ["home"]};
          clear(main); drawShopping({...data, queue_revision: null});
          assert.equal(main.querySelector(".shop-order-add"), null);
          clear(main); const sheet = openOrder();
          assert.equal(field(sheet, "ordered_on").value, "", "Don't guess the date of an existing order");
          assert(field(sheet, "notes").closest("details"));
          assert(field(sheet, "cards_checks").closest("details").hidden, "Card options only apply after adding a card");
          assert.equal(sheet.body.querySelector("[data-order-fulfils=1]").closest("details").getAttribute("open"), null);
          assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
        """)

    def test_search_printing_is_added_with_blank_condition_language(self):
        self.order_js("""
          const requests = [], writes = [];
          api = async path => {requests.push(path); return {cards: [{name: "Alpha"}]};};
          pickPrinting = async name => ({set: "fdn", number: "2", finish: "etched"});
          apiWrite = async (path, body) => {writes.push([path, body]); return previewAnswer;};
          const sheet = openOrder();
          type(sheet, "seller", "Card Shop"); type(sheet, "ordered_on", "2026-10-12");
          type(sheet, "card_name", "Alpha"); type(sheet, "card_quantity", "2"); flushTimers(); await settle();
          assert(requests.some(path => path.includes("/api/cards/search?q=Alpha")));
          button(sheet.body, "Choose printing and add…").click(); await settle();
          assert(sheet.body.textContent.includes("FDN 2 · etched"));
          type(sheet, "cards_checks", "Check the art");
          action(sheet, "Preview order").click(); await settle();
          assert.equal(writes[0][0], "/api/shopping/order/preview");
          const body = writes[0][1];
          same(body.cards.rows, [{name: "Alpha", set: "fdn", collector_number: "2", finish: "etched", quantity: 2,
            condition: "", language: "", notes: ""}]);
          assert.equal(body.expect, "revision-1");
          assert.equal(body.record.id, "2026-10-12-card-shop");
          assert(sheet.body.textContent.includes("Ordered 12 Oct"));
          const printing = sheet.body.querySelector(".shop-order-contents-list").querySelector("li");
          assert.equal(printing.querySelector("strong").textContent, "2 × Alpha");
          assert.equal(printing.querySelector(".sub").textContent, "FDN #2 · etched");
          assert(sheet.body.textContent.includes("Check the art"));
          assert(sheet.body.textContent.includes("2 ordered, 1 left queued"));
          assert(sheet.body.textContent.includes("Otters"));
          assert(action(sheet, "Save order"));
        """)

    def test_reviewed_shopping_list_records_only_the_copies_and_printings_actually_ordered(self):
        self.order_js("""
          const requested = [{name: "Alpha", quantity: 2}, {name: "Beta", quantity: 1}];
          const view = drawShopping(data), writes = [];
          apiWrite = async (path, body) => {writes.push([path, body]); return previewAnswer;};
          const sheet = shopOrderSheet(view, requested);
          assert(sheet.body.textContent.includes("Choose the printing you ordered"));
          assert.equal(field(sheet, "seller").value, "");
          button(sheet.body.querySelectorAll(".shop-order-card")[1], "Remove").click();
          action(sheet, "Preview order").click(); await settle();
          assert.equal(writes.length, 0);
          assert(sheet.body.textContent.includes("Choose the ordered printing of Alpha"));
          assert.equal(document.activeElement, button(sheet.body, "Printing…"));
          pickPrinting = async () => ({set: "tst", number: "3", finish: "foil"});
          button(sheet.body, "Printing…").click(); await settle();
          const copies = sheet.body.querySelector("[data-order-card-quantity=0]");
          copies.value = "1"; copies.fire("input");
          action(sheet, "Preview order").click(); await settle();
          assert.equal(writes.length, 1);
          same(writes[0][1].cards.rows, [{name: "Alpha", quantity: 1, set: "tst", collector_number: "3",
            finish: "foil", condition: "", language: "", notes: ""}]);
          same(writes[0][1].fulfils, []);
          same(requested, [{name: "Alpha", quantity: 2}, {name: "Beta", quantity: 1}]);
        """)

    def test_paste_without_printing_needs_choice_and_invalid_quantities_keep_input(self):
        self.order_js("""
          const writes = []; apiWrite = async (path, body) => {writes.push(body); return previewAnswer;};
          const sheet = openOrder();
          type(sheet, "notes", "Keep this delivery note");
          paste(sheet, "2 Alpha");
          action(sheet, "Preview order").click(); await settle();
          assert.equal(writes.length, 0); assert(sheet.body.textContent.includes("Choose the ordered printing of Alpha"));
          pickPrinting = async () => ({set: "fdn", number: "2", finish: "nonfoil"});
          button(sheet.body, "Printing…").click(); await settle();
          const quantity = sheet.body.querySelector("[data-order-card-quantity=0]");
          quantity.value = "0"; quantity.fire("input"); action(sheet, "Preview order").click(); await settle();
          assert.equal(writes.length, 0); assert.equal(field(sheet, "notes").value, "Keep this delivery note");
          quantity.value = "2"; quantity.fire("input"); action(sheet, "Preview order").click(); await settle();
          assert.equal(writes.length, 1); assert.equal(writes[0].cards.rows[0].quantity, 2);
        """)

    def test_product_tokens_and_queue_confirm_together_then_save_only_preview(self):
        self.order_js("""
          const writes = [], messages = []; let refreshes = 0;
          route = () => {refreshes++;}; toast = words => messages.push(words);
          apiWrite = async (path, body) => {writes.push([path, body]); return path.endsWith("/preview") ? previewAnswer : savedAnswer;};
          const sheet = openOrder(); paste(sheet);
          type(sheet, "seller", "Shop"); type(sheet, "id", "2026-10-15-shop");
          const tokenCSV = "front,back,set,front_collector_number,back_collector_number,finish,quantity,front_details,back_details,notes\\nDog,Beast,,,,,2,,3/3,";
          const productCSV = "name,set,collector_number,finish,quantity,section,deck\\nAlpha,fdn,2,nonfoil,1,deck,First";
          previewAnswer.component_rows = {tokens: shopOrderCSV(tokenCSV), product: shopOrderCSV(productCSV)};
          type(sheet, "tokens_csv", tokenCSV); type(sheet, "tokens_checks", "Check the reverse");
          type(sheet, "product_stem", "fdc-product"); type(sheet, "product_name", "The Product");
          type(sheet, "product_csv", productCSV); field(sheet, "product_status").value = "preordered";
          field(sheet, "cards_extra").checked = true; field(sheet, "product_extra").checked = true;
          const chosen = sheet.body.querySelector("[data-order-fulfils=1]"); chosen.checked = true; chosen.fire("change");
          const quantity = sheet.body.querySelector("[data-order-fulfils-quantity=1]"); quantity.value = "2"; quantity.fire("input");
          action(sheet, "Preview order").click(); await settle();
          const body = writes[0][1];
          same(body.fulfils, [{row: 1, quantity: 2}]); same(body.extra_copies, ["cards", "fdc-product"]);
          same(body.tokens, {csv: tokenCSV, checks: ["Check the reverse"]});
          same(body.product, {stem: "fdc-product", name: "The Product", status: "preordered", csv: productCSV, checks: []});
          assert(sheet.body.textContent.includes("Dog,Beast")); assert(sheet.body.textContent.includes("The Product · preordered"));
          assert(sheet.body.textContent.includes("deck,First")); assert(!sheet.body.textContent.includes("null"));
          const [, tokenPreview, productPreview] = sheet.body.querySelectorAll(".shop-order-content-preview");
          assert(tokenPreview.querySelector("li").textContent.includes("2 × Dog // Beast"));
          assert(tokenPreview.querySelector("li").textContent.includes("Printing not recorded · Back: 3/3"));
          assert(productPreview.querySelector("li").textContent.includes("FDN #2 · nonfoil · First · deck"));
          for (const section of [tokenPreview, productPreview]) {
            assert.equal(section.querySelector("details").getAttribute("open"), null);
            assert.equal(section.querySelector("summary").textContent, "Original CSV");
          }
          action(sheet, "Save order").click(); action(sheet, "Saving…").click(); await settle();
          same(writes[1], ["/api/shopping/order/apply", {preview: "signed-preview"}]);
          assert.equal(writes.length, 2); assert(sheet.closed); assert.equal(refreshes, 1);
          assert(messages[0].includes("On the way"));
        """)

    def test_editing_invalidates_preview_and_stale_preview_cannot_save(self):
        self.order_js("""
          const writes = []; apiWrite = async (path, body) => {writes.push([path, body]); return previewAnswer;};
          const sheet = openOrder(); paste(sheet); action(sheet, "Preview order").click(); await settle();
          action(sheet, "Edit order").click();
          assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
          type(sheet, "notes", "Changed after preview"); action(sheet, "Preview order").click(); await settle();
          field(sheet, "notes").value = "Changed without an event";
          action(sheet, "Save order").click(); await settle();
          assert.equal(writes.length, 2); assert(sheet.body.textContent.includes("Preview it again"));
          assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
        """)

    def test_order_items_keep_keyboard_focus_when_rows_are_redrawn(self):
        self.order_js("""
          const sheet = openOrder();
          const printingButton = index => sheet.body.querySelector(`[data-order-card-printing=${index}]`);
          let pickedOptions;
          pickPrinting = async (name, options) => {
            pickedOptions = options; return {set: "fdn", number: "2", finish: "foil"};
          };
          paste(sheet, "2 Alpha\\n1 Alpha (FDN) 2 nonfoil");
          assert.equal(document.activeElement, printingButton(0));
          printingButton(0).click(); await settle();
          assert.equal(pickedOptions.exact, true);
          assert.equal(document.activeElement, printingButton(0));
          const presses = sheet.body.querySelectorAll("button").filter(item => item.textContent === "Remove");
          assert.notEqual(presses[0].getAttribute("aria-label"), presses[1].getAttribute("aria-label"));
          presses[0].focus(); presses[0].click();
          const lastRemove = button(sheet.body, "Remove");
          assert.equal(document.activeElement, lastRemove);
          lastRemove.click();
          assert.equal(document.activeElement, field(sheet, "card_name"));
        """)

    def test_late_preview_and_profile_changes_cannot_save(self):
        self.order_js("""
          let resolve, writes = 0;
          apiWrite = () => {writes++; return new Promise(done => {resolve = done;});};
          const sheet = openOrder(); paste(sheet); action(sheet, "Preview order").click();
          type(sheet, "notes", "While waiting"); resolve(previewAnswer); await settle();
          assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
          assert.equal(field(sheet, "notes").value, "While waiting");
          action(sheet, "Preview order").click(); state.profile = {id: "user1", role: "member", space: "home"};
          resolve(previewAnswer); await settle();
          assert.equal(writes, 2);
          assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
        """)

    def test_failed_apply_keeps_fields_and_requires_new_preview_conflict_blocks_writes(self):
        self.order_js("""
          for (const code of [400, 409]) {
            clear(main); const writes = [];
            apiWrite = async (path, body) => {writes.push([path, body]);
              if (path.endsWith("/preview")) return previewAnswer;
              throw new ApiError(code, code === 409 ? "Inventory changed" : "Order could not be recorded");};
            const sheet = openOrder(); paste(sheet); type(sheet, "notes", "Don't discard this");
            action(sheet, "Preview order").click(); await settle(); action(sheet, "Save order").click(); await settle();
            assert(!sheet.closed); assert.equal(field(sheet, "notes").value, "Don't discard this");
            assert(sheet.body.textContent.includes("couldn't be saved"));
            assert.equal(sheet.foot.querySelectorAll("button").some(button => button.textContent === "Save order"), false);
            assert(!action(sheet, code === 409 ? "Refresh Shopping" : "Preview order").disabled);
            if (code === 409) assert(!sheet.foot.textContent.includes("Preview order"));
            assert.equal(writes.length, 2); sheet.close();
          }
        """)

    def test_closing_pending_preview_releases_shopping_controls(self):
        self.order_js("""
          let resolve; apiWrite = () => new Promise(done => {resolve = done;});
          const sheet = openOrder(); paste(sheet); action(sheet, "Preview order").click();
          assert(main.querySelector(".shop-order-add").disabled);
          sheet.close(); resolve(previewAnswer); await settle();
          assert.equal(main.querySelector(".shop-order-add").disabled, false);
          assert.equal(document.body.querySelector(".shop-order-preview"), null);
          main.querySelector(".shop-order-add").click(); assert(!latest().closed);
        """)

    def test_order_with_unconfirmed_apply_checks_fresh_records_before_retrying(self):
        self.order_js("""
          for (const [failure, found] of [[null, true], [200, false], [0, true], [503, false]]) {
            clear(main); const writes = [], reads = [], messages = [];
            toast = words => messages.push(words);
            apiWrite = async (path, body) => {
              writes.push([path, body]);
              if (path.endsWith("/preview")) return previewAnswer;
              if (failure !== null) throw new ApiError(failure, "The save reply could not be read");
              return {saved: true, order: "another-order"};
            };
            api = async (path, options) => {
              reads.push(path); assert.equal(options.wakeHop, false);
              const answer = {...empty, orders: found ? [{id: previewAnswer.order, components: []}] : [],
                queue_revision: "revision-2", to_buy: [row("Alpha", {quantity: 3, queue_row: 2})]};
              return reads.length === 1 ? {...answer, inventory_stale: "Temporarily unavailable"} : answer;
            };
            const sheet = openOrder(); paste(sheet); type(sheet, "notes", "Keep these delivery notes");
            action(sheet, "Preview order").click(); await settle();
            assert.equal(document.activeElement.textContent, "Confirm this order");
            action(sheet, "Save order").click(); await settle();
            assert(!sheet.closed);
            assert(sheet.body.textContent.includes("save could not be confirmed"));
            assert(!sheet.foot.textContent.includes("Preview order"));
            assert.deepEqual(messages, []);
            action(sheet, "Check saved order").click(); await settle();
            assert(!sheet.foot.textContent.includes("Preview order")); assert.equal(writes.length, 2);
            action(sheet, "Check saved order").click(); await settle();
            assert.equal(field(sheet, "notes").value, "Keep these delivery notes");
            if (found) {
              assert(sheet.body.textContent.includes(previewAnswer.order));
              assert(!sheet.foot.textContent.includes("Preview order"));
              action(sheet, "Review recorded order").click();
              assert.equal(location.hash, "#/receipt?order=" + previewAnswer.order);
            } else {
              action(sheet, "Preview order").click(); await settle();
              assert.equal(writes.length, 3); assert.equal(writes[2][1].expect, "revision-2");
              sheet.close();
            }
            location.hash = "#/shopping?view=orders";
          }
        """)

    def test_dismiss_during_confirmed_save_waits_for_the_delivery_and_queue_reload(self):
        self.order_js("""
          let finish; const writes = [];
          apiWrite = async (path, body) => {writes.push([path, body]); return path.endsWith("/preview")
            ? previewAnswer : new Promise(resolve => {finish = resolve;});};
          location.hash = "#/shopping?deck=casual/elves";
          history.pushState = state => {history.state = state;};
          let replaced;
          location.replace = hash => {replaced = hash; location.hash = hash;};
          const sheet = shopOrderSheet(drawShopping(data), [{name: "Alpha", quantity: 2}]);
          pickPrinting = async () => ({set: "fdn", number: "2", finish: "nonfoil"});
          button(sheet.body, "Printing…").click(); await settle();
          sheet.body.querySelector("[data-order-fulfils=1]").checked = true;
          sheet.body.querySelector("[data-order-fulfils-quantity=1]").value = "2";
          action(sheet, "Preview order").click(); await settle();
          same(writes[0][1].fulfils, [{row: 1, quantity: 2}]);
          action(sheet, "Save order").click();
          assert(sheet.dialog.querySelector(".sheet-close").disabled);
          sheet.dismiss(); assert(!sheet.closed);
          finish(savedAnswer); await settle();
          assert(sheet.closed);
          assert.equal(replaced, "#/shopping?view=orders");
          assert.equal(writes.length, 2);
        """)

    def test_pasted_order_refresh_keeps_fields_and_only_rebinds_unchanged_allocations(self):
        self.order_js("""
          data.to_buy.push(row("Beta", {queue_row: 2}), row("Gamma", {queue_row: 3}));
          const writes = [], reads = [];
          apiWrite = async (path, body) => {
            writes.push([path, body]);
            if (writes.length === 1) throw new ApiError(409, "Inventory changed");
            return previewAnswer;
          };
          api = async path => {
            reads.push(path);
            if (reads.length === 1) throw new ApiError(503, "Try again");
            return {...empty, queue_revision: "revision-2", to_buy: [row("Delta", {queue_row: 1}),
              row("Alpha", {quantity: 3, queue_row: 2}), row("Beta", {quantity: 4, queue_row: 3})]};
          };
          const sheet = openOrder();
          type(sheet, "seller", "Example Shop"); type(sheet, "ordered_on", "2026-11-15");
          type(sheet, "id", "my-order"); type(sheet, "notes", "Hold for pickup");
          paste(sheet, "2 Alpha (FDN) 2 foil\\n1 Beta (M11) 149");
          for (const box of sheet.body.querySelectorAll("[data-order-fulfils]")) box.checked = true;
          sheet.body.querySelector("[data-order-fulfils-quantity=1]").value = "2";
          action(sheet, "Preview order").click(); await settle();
          action(sheet, "Refresh Shopping").click(); await settle();
          assert(!sheet.foot.textContent.includes("Preview order"));
          action(sheet, "Refresh Shopping").click(); await settle();
          same(reads, ["/api/shopping", "/api/shopping"]); assert(!sheet.closed);
          const notice = sheet.body.querySelector("[role=status]");
          assert(notice.textContent.includes("Beta") && notice.textContent.includes("4 queued"));
          assert(notice.textContent.includes("Gamma") && notice.textContent.includes("no longer"));
          assert(!sheet.body.querySelector("[data-order-fulfils=1]").checked);
          assert(sheet.body.querySelector("[data-order-fulfils=2]").checked);
          assert(!sheet.body.querySelector("[data-order-fulfils=3]").checked);
          assert.equal(sheet.foot.querySelectorAll("button").some(b => b.textContent === "Save order"), false);
          action(sheet, "Preview order").click(); await settle();
          const [path, body] = writes[1];
          assert.equal(path, "/api/shopping/order/preview"); assert.equal(body.expect, "revision-2");
          same(body.record, {id: "my-order", seller: "Example Shop", ordered_on: "2026-11-15", notes: "Hold for pickup"});
          same(body.cards, writes[0][1].cards); assert.equal(body.cards.rows.length, 2);
          same(body.fulfils, [{row: 2, quantity: 2}]); assert(action(sheet, "Save order"));
        """)

    def test_refresh_reply_after_close_or_profile_change_does_not_redraw_or_reopen(self):
        self.order_js("""
          for (const close of [true, false]) {
            clear(main); state.profile = {id: "matt", role: "admin", space: "home"};
            apiWrite = async () => {throw new ApiError(409, "Inventory changed");};
            let resolve; api = () => new Promise(done => {resolve = done;});
            const sheet = openOrder(), root = main.querySelector(".shop-page"); paste(sheet);
            action(sheet, "Preview order").click(); await settle(); action(sheet, "Refresh Shopping").click();
            if (close) sheet.close(); else state.profile = {id: "user1", role: "member", space: "home"};
            resolve({...empty, queue_revision: "revision-2"}); await settle();
            assert(root.isConnected); assert.equal(main.querySelectorAll(".shop-page").length, 1);
            assert(sheet.body.querySelector("[role=status]").hidden);
            sheet.close();
          }
        """)

    def test_published_order_search_discards_results_after_the_query_changes(self):
        self.order_js("""
          const sheet = openOrder(), requests = [];
          const results = sheet.body.querySelector(".shop-order-published");
          api = path => new Promise(resolve => requests.push({path, resolve}));
          const product = {file: "Example_TST", name: "Example product", code: "tst"};
          type(sheet, "product_find", "Example"); button(sheet.body, "Find").click();
          type(sheet, "product_find", "Another");
          requests[0].resolve({decks: [product]}); await settle();
          assert(results.hidden); assert(!results.querySelector("[data-order-published]"));
          button(sheet.body, "Find").click();
          requests[1].resolve({decks: [product]}); await settle();
          assert.equal(requests[1].path, "/api/precons?q=Another&products=1");
          assert(!results.hidden); assert(results.querySelector("[data-order-published]"));
          type(sheet, "product_find", "");
          assert(results.hidden); assert(!results.querySelector("[data-order-published]"));
        """)

    def test_late_published_order_fill_preserves_edited_csv_and_restores_keyboard_focus(self):
        self.order_js("""
          const sheet = openOrder(), loads = [];
          const product = {file: "Example_TST", name: "Example product", code: "tst"};
          const manual = "name,set,collector_number,finish,quantity\\nCustom,tst,8,foil,1";
          const csv = "name,set,collector_number,finish,quantity\\nAlpha,tst,2,nonfoil,1";
          const answer = {deck: product, stem: "example-tst", name: product.name, format: "Commander", csv,
            checks: ["Check the bonus"], bonus: [{card: {count: 1}, words: "Beta"}]};
          api = path => path.startsWith("/api/precons?") ? Promise.resolve({decks: [product]})
            : new Promise(resolve => loads.push(resolve));
          type(sheet, "product_find", "Example"); button(sheet.body, "Find").click(); await settle();
          const choice = sheet.body.querySelector("[data-order-published]");
          choice.focus(); choice.click(); type(sheet, "product_csv", manual);
          loads[0](answer); await settle();
          const productCSV = field(sheet, "product_csv");
          assert.equal(productCSV.value, manual);
          assert.equal(field(sheet, "product_stem").value, "");
          assert(sheet.body.textContent.includes("The product list changed"));
          choice.focus(); choice.click(); loads[1](answer); await settle();
          assert.equal(productCSV.value, csv);
          assert.equal(document.activeElement, productCSV);
          const bonus = sheet.body.querySelector("[data-order-bonus]");
          bonus.focus(); bonus.checked = false; bonus.fire("change");
          loads[2]({...answer, csv: csv + "\\nForest,tst,4,nonfoil,1", checks: []}); await settle();
          const replacement = sheet.body.querySelector("[data-order-bonus]");
          assert.equal(document.activeElement, replacement);
          type(sheet, "product_csv", manual); replacement.checked = true; replacement.fire("change");
          assert.equal(loads.length, 3);
          assert(!replacement.checked);
          assert.equal(productCSV.value, manual);
        """)

    def test_csv_quoted_names_details_and_unclosed_quotes(self):
        self.order_js('''
          same(shopOrderCards('quantity,name,set,collector_number,finish,condition,language,notes\\n2,"Alpha, the Great",fdn,2,foil,,,"Check ""art"""'),
            [{name: "Alpha, the Great", set: "fdn", collector_number: "2", finish: "foil", quantity: "2", condition: "", language: "", notes: 'Check "art"'}]);
          assert.throws(() => shopOrderCSV('name,quantity\\n"Alpha,2'), /isn't closed/);
          assert.throws(() => shopOrderCSV('name,quantity\\nAlpha,2,extra'), /fields/);
        ''')


if __name__ == "__main__":
    unittest.main()
