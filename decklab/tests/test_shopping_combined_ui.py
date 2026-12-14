"""Shopping selection, privacy, reviewed quantities and stale responses in the fixture DOM."""
import unittest

from decklab.tests import test_shopping_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingCombinedTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js

    def scenario(self, code):
        self.run_js("""
          state.may = {admin:true, orders:true, see_home_records:true, spaces:["home"]};
          const decks = [{id:"casual/a",title:"A",kind:"casual"},{id:"casual/b",title:"B",kind:"casual"}];
          const data = {...empty, queue_revision:"q1", shopping_decks:decks};
          const rowFor = (name, missing, extra={}) => ({name, need:missing + 1, missing, on_the_way:[],
            decks:decks.map(deck=>({...deck,need:1})), ...extra});
          const result = {ready:true,decks,errors:[],warnings:[],totals:{copies:3,cards:2},
            rows:[rowFor("Opt",2,{estimate:{aud:0.20,price_date:"2026-11-29",rate_date:"2026-11-28",
              rate:1.45,set:"dom",collector_number:"40",finish:"nonfoil"}}),rowFor("Shock",1)]};
          const button = text => main.querySelectorAll("button").find(node => node.textContent === text);
          const tick = (sheet,id) => {
            const box = sheet.querySelectorAll("input").find(n=>n.value===id);
            box.checked=!box.checked; box.fire("change");
          };
          const qty = name => main.querySelectorAll("input").find(n=>n.getAttribute("aria-label")==="Copies to buy of "+name);
          const setQty = (name,n) => { const input=qty(name); input.value=n; input.fire("input"); };
          const flush = async () => { await null; await null; await null; };
        """ + code)

    def test_home_selection_uses_one_or_more_decks_and_restores_them_in_the_address(self):
        self.scenario("""
          const reads = [];
          api = async path => { reads.push(path); return result; };
          history.replaceState = (s, unused, url) => { location.hash = url; };
          drawShopping(data);
          const tasks = main.querySelector(".shop-tasks");
          assert(button("Choose decks…").matches(".btn-primary"));
          assert(!main.querySelector(".shop-combined-check"));
          assert.equal(button("Check copies at home…").getAttribute("role"),"menuitem");
          button("Choose decks…").click();
          let sheet = document.body.querySelector(".sheet");
          let apply = sheet.querySelector(".btn-primary");
          assert(apply.disabled);
          tick(sheet,"casual/a"); assert(!apply.disabled); apply.click();
          await flush();
          assert.equal(location.hash,"#/shopping?deck=casual%2Fa");
          assert.equal(tasks.querySelector('[data-shop-task="orders"]').getAttribute("href"),
            "#/shopping?view=orders&deck=casual%2Fa");
          button("Change decks…").click();
          sheet = document.body.querySelector(".sheet");
          assert(sheet.querySelectorAll("input")[0].checked);
          tick(sheet,"casual/b"); sheet.querySelector(".btn-primary").click();
          await flush();
          same(reads,["/api/shopping/combined?decks=casual%2Fa","/api/shopping/combined?decks=casual%2Fa%2Ccasual%2Fb"]);
          assert.equal(location.hash,"#/shopping?decks=casual%2Fa%2Ccasual%2Fb");
          assert.equal(tasks.querySelector('[data-shop-task="orders"]').getAttribute("href"),
            "#/shopping?view=orders&decks=casual%2Fa%2Ccasual%2Fb");
          assert(main.textContent.includes("3 copies to buy"));
          assert(main.textContent.includes("A$0.40 for 2 priced copies"));
          assert(main.textContent.includes("ECB rate of 2026-11-28"));
          assert(main.textContent.includes("DOM 40 nonfoil"));
          assert(!main.querySelector("#shop-missing-cards"));
        """)

    def test_same_review_quantities_go_to_copy_queue_order_and_private_checklist(self):
        self.scenario("""
          const view = drawShopping(data), calls=[];
          api = async () => result;
          await shopCombinedLoad(view, decks.map(deck=>deck.id));
          navigator.clipboard = {writeText: async text => calls.push(text)};
          shopOrderSheet = (owner, rows) => {assert.equal(owner,view); calls.push(rows);};
          openQueueCombinedSheet = (selection, saved, owner, quantities) => {
            assert.equal(owner,view); same(selection,decks); calls.push(quantities);
          };
          openUpgradeChecklist = (current, deck, seed) => {assert(current()); assert.equal(deck,null); calls.push(seed);};
          assert(!main.querySelector(".shop-combined-check"));
          const more = main.querySelector(".shop-buying-actions");
          assert(!more.open && more.contains(button("Check selected copies…")) && !more.contains(button("Copy list")));
          assert(!more.contains(button("Record ordered cards…")), "Record ordered cards is surfaced in the primary action bar");
          assert(button("Record ordered cards…"));
          setQty("Opt","1"); setQty("Shock","0");
          button("Review queue…").click(); button("Copy list").click(); button("Record ordered cards…").click();
          button("Check selected copies…").click(); await flush();
          same(calls,[{Opt:1}, "1 Opt", [{name:"Opt",quantity:1}], ["Opt"]]);
          setQty("Opt","3");
          assert(button("Copy list").disabled && button("Review queue…").disabled);
          assert(main.textContent.includes("Enter a whole number"));
          setQty("Opt","0.5"); assert(button("Copy list").disabled);
          setQty("Opt",""); assert(button("Copy list").disabled);
          setQty("Opt","0"); assert(button("Copy list").disabled);
          shopQueueBusy(view, true); shopQueueBusy(view, false);
          assert(button("Review queue…").disabled && button("Record ordered cards…").disabled);
        """)

    def test_confirming_the_same_decks_keeps_reviewed_quantities_and_canonical_choices(self):
        self.scenario("""
          const reads=[];
          api = async path => { reads.push(path); return {...result,decks:[decks[0]]}; };
          location.hash = "#/shopping?deck=casual%2Fformer-a";
          drawShopping(data); await flush();
          setQty("Opt","0");
          button("Change decks…").click();
          const sheet = document.body.querySelector(".sheet");
          assert(sheet.querySelectorAll("input").find(box=>box.value===decks[0].id).checked);
          sheet.querySelector(".btn-primary").click(); await flush();
          assert.equal(location.hash,"#/shopping?deck=casual%2Fformer-a");
          same(reads,["/api/shopping/combined?decks=casual%2Fformer-a"]);
          assert.equal(qty("Opt").value,"0");
          let check;
          openUpgradeChecklist = (current, deck) => { assert(current()); check=deck; };
          button("Check selected copies…").click();
          assert.equal(check.summary.id,decks[0].id);
        """)

    def test_combined_reply_leaves_queue_focus_and_quantity_focus_survives_a_queue_redraw(self):
        self.scenario("""
          const view=drawShopping(data);
          let respond;
          api=()=>new Promise(resolve=>{respond=resolve;});
          const loading=shopCombinedLoad(view,[decks[0].id]);
          const queueSummary = main.querySelector(".shop-queue-panel").querySelector("summary");
          queueSummary.focus();
          respond({...result,decks:[decks[0]]}); await loading;
          assert.equal(main.querySelector(".shop-queue-panel").querySelector("summary"), queueSummary);
          assert.equal(document.activeElement, queueSummary);
          qty("Opt").focus(); setQty("Opt","1");
          view.redraw();
          assert.equal(document.activeElement, qty("Opt"));
          assert.equal(qty("Opt").value,"1");
        """)

    def test_copy_waits_for_the_prior_write_even_after_a_redraw(self):
        self.scenario("""
          const view=drawShopping(data);
          api=async()=>result;
          await shopCombinedLoad(view,decks.map(deck=>deck.id));
          const copies=[], completed=[];
          navigator.clipboard={writeText:text=>new Promise(resolve=>{
            copies.push(text); completed.push(resolve);
          })};
          button("Copy list").click();
          setQty("Opt","1"); setQty("Shock","0");
          view.redraw();
          assert(button("Copy list").disabled);
          button("Copy list").click();
          same(copies,["2 Opt\\n1 Shock"]);
          completed.shift()(); await flush();
          assert(!button("Copy list").disabled);
          button("Copy list").click();
          same(copies,["2 Opt\\n1 Shock", "1 Opt"]);
          completed.shift()(); await flush();
        """)

    def test_copy_fallback_is_closed_when_its_selection_changes(self):
        self.scenario("""
          const view=drawShopping(data);
          api=async()=>result;
          await shopCombinedLoad(view,decks.map(deck=>deck.id));
          navigator.clipboard = {writeText:async()=>{ throw new Error("Unavailable"); }};
          button("Copy list").focus(); button("Copy list").click(); await flush();
          const area = document.body.querySelector("textarea");
          assert.equal(area.value,"2 Opt\\n1 Shock");
          view.redraw();
          assert(area.isConnected, "a queue-only redraw leaves this current copy intact");
          await shopCombinedLoad(view,[decks[1].id]);
          assert(!area.isConnected, "an obsolete copy sheet closed when the plan changed");
        """)

    def test_uncertain_counts_keep_reference_rows_and_offer_manual_checks(self):
        self.scenario("""
          const view=drawShopping(data);
          api=async()=>({...result,counts_confirmed:false,warnings:["A box needs a physical count."]});
          await shopCombinedLoad(view,decks.map(deck=>deck.id));
          assert(main.textContent.includes("These counts are estimates."));
          assert(main.textContent.includes("2 may still be needed"));
          assert(main.textContent.includes("A box needs a physical count."));
          assert(button("Check copies at home…") || main.querySelector(".shop-combined-check"));
          assert(main.querySelector(".shop-combined-check").matches(".btn-primary"));
          assert(!button("Copy list") && !button("Review queue…") && !button("Record ordered cards…"));
          assert(!qty("Opt") && main.querySelector(".shop-queue-panel"));
        """)

    def test_personal_deep_link_reads_no_home_records_and_uses_own_checklist(self):
        self.scenario("""
          const mine = {id:"user2/casual/idea",title:"My deck",kind:"casual",space:"user2"};
          const planned = [{name:"Opt",qty:3},{name:"Shock",qty:2},{name:"Forest",qty:5}];
          state.profile = {id:"user2",space:"user2",role:"member"};
          state.may = {orders:false,see_home_records:false,spaces:["user2"]};
          location.hash = "#/shopping?deck=" + encodeURIComponent(mine.id);
          const reads=[];
          api = async path => {
            reads.push(path);
            return path.endsWith("/combined") ? {choices:[mine]} : {...result,decks:[{...mine,checklist_cards:planned}],
              warnings:["Check those boxes before buying."]};
          };
          await showShopping(routeToken); await flush();
          same(reads,["/api/shopping/combined","/api/shopping/combined?decks=user2%2Fcasual%2Fidea"]);
          assert(!main.querySelector(".shop-tasks")); assert(!button("Review queue…"));
          assert(!button("Record ordered cards…") && !main.querySelector(".shop-queue-add"));
          assert(main.textContent.includes("Check those boxes before buying."));
          assert(main.textContent.indexOf("Check those boxes before buying.") < main.textContent.indexOf("Copy list"));
          let checked;
          openUpgradeChecklist = (current, deck, seed) => { assert(current()); checked={deck, seed}; };
          button("Check copies at home…").click();
          same(checked.deck.summary,mine);
          same(checked.deck.sections.cards,planned);
          same(checked.seed,[]);
          button("Check selected copies…").click(); same(checked.seed,["Opt","Opt","Shock"]);
          button("Copy list").click(); await flush();
          const area = document.body.querySelector("textarea");
          assert.equal(area.value,"2 Opt\\n1 Shock"); assert(area.selected);
        """)

    def test_unavailable_counts_open_the_canonical_linked_checklist_from_its_saved_list(self):
        self.scenario("""
          const view=drawShopping(data);
          const canonical = {id:"casual/renamed-a",title:"Renamed deck",kind:"casual"};
          const planned = [{name:"Opt",qty:3},{name:"Forest",qty:5}];
          api=async (path, options) => {
            assert.equal(options?.wakeHop,false);
            return {...result,ready:false,rows:[],decks:[{...canonical,checklist_cards:planned}]};
          };
          await shopCombinedLoad(view,[decks[0].id]);
          let checked;
          openUpgradeChecklist=(current,deck,seed)=>{assert(current());checked={deck,seed};};
          main.querySelector(".shop-combined-check").click();
          same(checked.deck.summary,canonical);
          same(checked.deck.sections.cards,planned);
          same(checked.seed,[]);
        """)

    def test_limit_only_applies_to_checklist_and_stale_copy_fallback_is_discarded(self):
        self.scenario("""
          const view=drawShopping(data);
          api=async()=>({...result,rows:[rowFor("Opt",201)],totals:{copies:201,cards:1}});
          await shopCombinedLoad(view,["casual/a"]);
          assert(button("Check selected copies…").disabled && !button("Copy list").disabled);
          assert(main.textContent.includes("200 copies"));
          let reject;
          navigator.clipboard={writeText:()=>new Promise((resolve,fail)=>{reject=fail;})};
          button("Copy list").click();
          setQty("Opt","200"); assert(!button("Check selected copies…").disabled);
          reject(new Error("Unavailable")); await flush();
          assert(!document.body.querySelector("textarea"));
          openUpgradeChecklist=(current,deck,seed)=>{assert(current());assert.equal(seed.length,200);};
          button("Check selected copies…").click();
        """)

    def test_incoming_covers_buying_but_packing_waits_and_queue_is_optional(self):
        self.scenario("""
          const view=drawShopping(data);
          api = async () => ({...result, totals:{copies:0,cards:0,on_the_way:1},
            rows:[rowFor("Opt",0,{need:2,on_the_way:[{source:"Waiting order",copies:1}]})]});
          await shopCombinedLoad(view,decks.map(deck=>deck.id));
          assert(main.textContent.includes("Nothing to buy."));
          assert(main.textContent.includes("1 copy is on the way. Wait for delivery"));
          assert(main.textContent.includes("1 available now · 1 incoming"));
          assert(main.textContent.includes("Waiting order"));
          assert(!button("Copy list") && !button("Review queue…"));
          const pack = () => main.querySelectorAll("a").find(n=>n.textContent === "Pack these decks");
          assert(main.querySelector(".shop-buying-actions").contains(pack()));
          api = async () => ({...result, totals:{copies:0,cards:0,on_the_way:0}, rows:[]});
          await shopCombinedLoad(view,decks.map(deck=>deck.id));
          assert(pack().matches(".btn-primary"));
          assert(!main.querySelector(".shop-buying-actions"),main.querySelector(".shop-buying-actions")?.textContent);
        """)

    def test_error_and_late_reply_preserve_the_current_view(self):
        self.scenario("""
          const view=drawShopping(data);
          let finish;
          api=()=>new Promise(resolve=>{finish=resolve;});
          const old=shopCombinedLoad(view,["casual/a"]);
          api=async()=>{throw new ApiError(503,"Card data unavailable")};
          await shopCombinedLoad(view,["casual/b"]);
          assert(main.textContent.includes("Card data unavailable"));
          assert(main.querySelector(".shop-combined-check")); assert(!button("Copy list"));
          finish(result); await old;
          assert(main.textContent.includes("Card data unavailable"));
          api=()=>new Promise(resolve=>{finish=resolve;});
          const other=shopCombinedLoad(view,["casual/b"]);
          state.profile={id:"user2",space:"user2"}; clear(main).append(el("p",{text:"Other profile"}));
          finish(result); await other;
          assert.equal(main.textContent,"Other profile");
        """)

    def test_landing_deliveries_banner_deck_metadata_already_on_way_and_queued_wording(self):
        self.scenario("""
          const richDecks = [
            {id:"casual/a", title:"Izzet Otters", kind:"casual", status:"building"},
            {id:"commander/b", title:"Alela Fairies", kind:"commander", status:"idea"},
          ];
          const pending = order({id:"2026-10-01-shop", status:"pending"});
          const view = drawShopping({...data, shopping_decks: richDecks, orders: [pending],
            to_buy: [row("Opt", {quantity: 1, state: "ready"})]});
          const banner = main.querySelector(".shop-pending-banner");
          assert(banner, "Pending deliveries banner appears on landing when no decks are chosen");
          assert(banner.textContent.includes("1 delivery on the way"));
          assert.equal(banner.querySelector("a").getAttribute("href"), "#/shopping?view=orders");

          // Choose decks shows status & kind metadata for each deck.
          button("Choose decks…").click();
          const sheet = document.body.querySelector(".sheet");
          const metas = sheet.querySelectorAll(".shop-combined-choice-meta").map(n => n.textContent);
          same(metas, ["Building · 60-card", "Idea · Commander"]);
          sheet.querySelector(".sheet-close").click();

          // Once decks are loaded: banner disappears, queued wording clarifies still-to-buy,
          // and already-covered incoming rows sit under their own subheading.
          api = async () => ({...result, decks: richDecks, totals: {copies: 2, cards: 1, on_the_way: 1}, rows: [
            rowFor("Opt", 2, {queue: [{name:"Opt", quantity: 1, state: "ready"}]}),
            rowFor("Brainstorm", 0, {need: 1, on_the_way: [{source: "Waiting order", copies: 1}]}),
          ]});
          await shopCombinedLoad(view, richDecks.map(d => d.id));
          assert.equal(main.querySelector(".shop-pending-banner"), null);
          assert(main.textContent.includes("1 on purchase queue (still to buy)"));
          const subheads = main.querySelectorAll("#shop-combined ~ * h3, .shop-combined h3");
          assert(main.querySelectorAll("h3").some(h => h.textContent === "Already on the way"));
          assert(main.textContent.indexOf("Opt") < main.textContent.indexOf("Already on the way"));
          assert(main.textContent.indexOf("Already on the way") < main.textContent.indexOf("Brainstorm"));
        """)
