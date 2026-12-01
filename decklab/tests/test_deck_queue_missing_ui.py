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
            return {saved:true, cards:1, copies:2, for:review.for};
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
