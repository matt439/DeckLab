"""The home queue review preserves the quantities selected on the buying list."""
import unittest

from decklab.tests import test_shopping_ui as shopping


@unittest.skipUnless(shopping.NODE, "Node.js isn't installed")
class BuyingQueueReviewTests(unittest.TestCase):
    def run_js(self, scenario):
        shopping.ShoppingInteractionTests.run_js(self, """
          state.profile = {id: "matt", space: "home"};
          state.may = {admin: true, orders: true, see_home_records: true, see_inventory: ["home"]};
          const decks = [{id:"casual/a",title:"Deck A"}];
          const review = {ready:true, revision:"one", decks, for:"Deck A", totals:{cards:2,copies:7},
            rows:[{name:"Bolt",copies:3,queued:1,missing:4,joins:"long_term"},
                  {name:"Elf",copies:4,queued:0,missing:4,joins:null}]};
          const calls = [], saved = [];
          let conflict = false;
          apiWrite = async (path, body) => {
            calls.push([path,body]);
            if (path.endsWith("/combined")) return JSON.parse(JSON.stringify(review));
            if (conflict) throw new ApiError(409,"The collection changed.");
            const selected = Object.values(body.selected);
            return {saved:true, cards:selected.length, copies:selected.reduce((sum, count) => sum + count, 0), for:review.for};
          };
          toast = () => {};
          const root = el("div"); main.append(root);
          const view = {root, token:routeToken, profile:state.profile.id};
          const open = (quantities) => openQueueCombinedSheet(decks, result => saved.push(result), view, quantities);
          const action = (ctx, label) => ctx.sheet.dialog.querySelectorAll("button").find(b => b.textContent === label);
          const settle = async () => { for (let i=0; i<8; i++) await Promise.resolve(); };
        """ + scenario)

    def test_subtracts_queued_copies_from_chosen_quantity_and_saves_only_selected_rows(self):
        self.run_js("""
          const ctx = open({Bolt:3}); await settle();
          assert(ctx.area.textContent.includes("2 copies to add"));
          assert(ctx.area.textContent.includes("joins existing row (Long-term)"));
          assert(!ctx.area.textContent.includes("Elf"));
          action(ctx,"Long-term").click();
          action(ctx,"Queue 2 copies (Long-term)").click(); await settle();
          same(calls, [
            ["/api/shopping/queue/combined",{decks:["casual/a"]}],
            ["/api/shopping/queue",{action:"add_combined",expect:"one",decks:["casual/a"],state:"long_term",
              cards:[{name:"Bolt",copies:3,joins:"long_term"},{name:"Elf",copies:4,joins:null}],selected:{Bolt:2}}]]);
          assert.equal(saved.length,1); assert(ctx.sheet.closed);
        """)

    def test_conflict_rechecks_chosen_quantities_and_never_adds_a_new_card_without_review(self):
        self.run_js("""
          const ctx = open({Bolt:3}); await settle(); conflict = true;
          action(ctx,"Queue 2 copies (Ready to buy)").click(); await settle();
          assert(ctx.message.textContent.includes("collection changed"));
          review.revision = "two"; review.rows[0].queued = 2; review.rows[0].copies = 2;
          review.rows.push({name:"Opt",copies:1,missing:1,queued:0,joins:null});
          action(ctx,"Review again").click(); await settle(); conflict = false;
          assert(!ctx.area.textContent.includes("Opt"));
          action(ctx,"Queue 1 copy (Ready to buy)").click(); await settle();
          same(calls.at(-1)[1].selected,{Bolt:1}); assert.equal(calls.at(-1)[1].expect,"two");
        """)

    def test_fully_queued_selection_offers_no_write_and_stale_page_controls_cannot_submit(self):
        self.run_js("""
          const covered = open({Bolt:1}); await settle();
          assert(covered.area.textContent.includes("no additional queue entries"));
          assert(!action(covered,"Queue 0 copies (Ready to buy)")); covered.sheet.close();
          const ctx = open({Elf:1}); await settle();
          const button = action(ctx,"Queue 1 copy (Ready to buy)");
          state.profile = {id:"user2",space:"user2"}; button.click(); await settle();
          assert(calls.every(([path]) => path.endsWith("/combined")));
        """)

    def test_changing_queue_state_keeps_focus_and_updates_the_save_label(self):
        self.run_js("""
          const ctx = open({Bolt:3}); await settle();
          const longTerm = action(ctx,"Long-term");
          longTerm.focus(); longTerm.click();
          assert(longTerm.isConnected, "Changing state should keep the focused control");
          assert.equal(document.activeElement,longTerm);
          assert.equal(longTerm.getAttribute("aria-pressed"),"true");
          assert.equal(action(ctx,"Ready to buy").getAttribute("aria-pressed"),"false");
          assert(action(ctx,"Queue 2 copies (Long-term)"));
        """)

    def test_pending_queue_save_keeps_the_sheet_open_for_its_result(self):
        self.run_js("""
          const read = apiWrite; let confirm;
          apiWrite = (path, body) => path.endsWith("/combined") ? read(path, body) :
            new Promise(resolve => {calls.push([path,body]); confirm = resolve;});
          const ctx = open({Bolt:3}); await settle();
          const submit = action(ctx,"Queue 2 copies (Ready to buy)");
          submit.click();
          ctx.sheet.dismiss();
          assert(!ctx.sheet.closed,"Escape should keep the pending queue review open");
          ctx.sheet.dialog.querySelector(".sheet-close").click();
          action(ctx,"Cancel").click();
          submit.click();
          assert(!ctx.sheet.closed);
          assert.equal(calls.length,2);
          confirm({saved:true,cards:1,copies:2,for:review.for}); await settle();
          assert.equal(saved.length,1); assert(ctx.sheet.closed);
        """)

    def test_uncertain_write_requires_a_fresh_review_before_another_save(self):
        self.run_js("""
          const read = apiWrite;
          for (const failure of [new ApiError(0,"Connection lost"), new ApiError(502,"Gateway"),
              new ApiError(200,"The reply was not JSON"), null]) {
            review.revision = "one"; review.rows[0].queued = 1; review.rows[0].copies = 3;
            apiWrite = async (path, body) => {
              if (path.endsWith("/combined")) return read(path,body);
              calls.push([path,body]);
              if (failure) throw failure;
              return {saved:true,cards:1,copies:7,for:review.for};
            };
            const ctx = open({Bolt:3}); await settle();
            const submit = action(ctx,"Queue 2 copies (Ready to buy)");
            submit.click(); await settle();
            assert(!ctx.sheet.closed); assert.equal(saved.length,0);
            assert(ctx.message.textContent.includes("could not be confirmed"));
            assert.equal(action(ctx,"Queue 2 copies (Ready to buy)"),undefined);
            const count = calls.length;
            submit.click(); assert.equal(calls.length,count);
            review.revision = "two"; review.rows[0].queued = 3; review.rows[0].copies = 1;
            action(ctx,"Review again").click(); await settle();
            assert(ctx.area.textContent.includes("no additional queue entries"));
            assert.equal(calls.length,count+1);
            ctx.sheet.close();
          }
        """)
