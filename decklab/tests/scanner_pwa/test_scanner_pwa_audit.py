"""Unit tests for Deck Lab Scanner's offline ManaBox Audit Engine (audit-engine.js)."""
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from decklab.lib.interop import manabox
from scripts import build_scanner_pwa_assets as builder


ROOT = Path(__file__).resolve().parents[3]
ENGINE_PATH = ROOT / "decklab" / "scanner_pwa" / "audit-engine.js"
ENGINE_URL = ENGINE_PATH.resolve().as_uri()
NODE = shutil.which("node")

EXPECTED_EXPORTS = (
    "VALID_MANABOX_CONDITIONS",
    "PLAIN_BASICS",
    "isPlainBasic",
    "foldCardName",
    "normalizeManaboxCondition",
    "parseManaboxCollectionCsv",
    "createAuditState",
    "getContainerExpectedTotal",
    "recordAuditScan",
    "undoAuditScan",
    "updateAuditScanEntry",
    "markMissingAsFound",
    "resetContainerAudit",
    "toggleFixChecked",
    "setAuditSkipBasics",
    "reconcileContainer",
    "reconcileAll",
    "exportReconciledBinderCsv",
    "exportExtrasCsv",
    "exportReconciledDeckTxt",
    "buildFixChecklist",
    "formatFixChecklistText",
    "serializeAuditState",
    "deserializeAuditState",
)


@unittest.skipUnless(NODE, "Node.js is required for scanner PWA audit engine tests")
class TestScannerPwaAuditEngine(unittest.TestCase):
    def _run_node(self, body):
        script = f'import assert from "node:assert/strict";\nimport * as eng from {json.dumps(ENGINE_URL)};\n{body}\n'
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.returncode != 0:
            self.fail(f"Node test failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc.stdout

    def test_syntax_size_zero_dom_and_export_contract(self):
        proc = subprocess.run([NODE, "--check", str(ENGINE_PATH)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, f"node --check failed: {proc.stderr}")

        source = ENGINE_PATH.read_text(encoding="utf-8-sig")
        self.assertLessEqual(len(source.splitlines()), 720, "audit-engine.js must stay <= 720 lines")
        for forbidden in ("document.", "window.", "localStorage."):
            self.assertNotIn(forbidden, source, f"audit-engine.js must remain zero-DOM (found {forbidden!r})")

        out = json.loads(self._run_node("console.log(JSON.stringify(Object.keys(eng).sort()));"))
        for symbol in EXPECTED_EXPORTS:
            self.assertIn(symbol, out, f"Missing required export: {symbol}")

    def test_conditions_basics_and_fold_parity_with_python(self):
        samples = [
            "Lim-Dûl's Vault",
            "Urza\u2019s Saga",
            "\u201cAch! Hans, Run!\u201d",
            "Fire//Ice",
            "Fire  //  Ice",
            "  S\u00e9ance  ",
            "Teysa, Orzhov Scion",
        ]
        py_folded = {s: builder.fold_name(s) for s in samples}
        script = f"""
        const expectedConds = ["mint", "near_mint", "excellent", "good", "light_played", "played", "poor"];
        assert.deepEqual([...eng.VALID_MANABOX_CONDITIONS], expectedConds);
        const validSet = new Set(eng.VALID_MANABOX_CONDITIONS);
        const forbidden = new Set(["lightly_played", "moderately_played", "heavily_played", "damaged"]);

        const cases = [
          ["", "near_mint"], [null, "near_mint"], [undefined, "near_mint"], ["unknown", "near_mint"],
          ["m", "mint"], ["Mint", "mint"], ["MINT", "mint"],
          ["nm", "near_mint"], ["Near Mint", "near_mint"], ["near_mint", "near_mint"], ["near-mint", "near_mint"],
          ["ex", "excellent"], ["Excellent", "excellent"],
          ["gd", "good"], ["Good", "good"],
          ["lp", "light_played"], ["LP", "light_played"], ["lightly played", "light_played"],
          ["lightly_played", "light_played"], ["Lightly Played", "light_played"], ["sp", "light_played"],
          ["slightly played", "light_played"], ["good (lightly played)", "light_played"],
          ["mp", "played"], ["moderately played", "played"], ["moderately_played", "played"],
          ["pl", "played"], ["played", "played"], ["hp", "played"],
          ["heavily played", "played"], ["heavily_played", "played"],
          ["dmg", "poor"], ["damaged", "poor"], ["Damaged", "poor"], ["po", "poor"], ["poor", "poor"],
          ["constructor", "near_mint"], ["__proto__", "near_mint"], ["toString", "near_mint"],
        ];
        for (const [raw, want] of cases) {{
          const got = eng.normalizeManaboxCondition(raw);
          assert.equal(got, want, `condition(${{JSON.stringify(raw)}})`);
          assert.ok(validSet.has(got), `invalid token: ${{got}}`);
          assert.ok(!forbidden.has(got), `forbidden token emitted: ${{got}}`);
        }}

        for (const b of ["Plains", "  ISLAND ", "swamp", "Mountain", "Forest"]) {{
          assert.equal(eng.isPlainBasic(b), true, b);
          assert.ok(eng.PLAIN_BASICS.has(b.trim().toLowerCase()));
        }}
        for (const nb of ["Snow-Covered Plains", "Wastes", "Dryad Arbor", "Plains // Island", "", null]) {{
          assert.equal(eng.isPlainBasic(nb), false, String(nb));
        }}

        const folded = {{}};
        for (const s of {json.dumps(samples)}) folded[s] = eng.foldCardName(s);
        console.log(JSON.stringify(folded));
        """
        js_folded = json.loads(self._run_node(script))
        self.assertEqual(js_folded, py_folded)

    def test_csv_parsing_full_collection_single_binder_semicolon_bom_and_merging(self):
        full_csv = (
            "\ufeff"
            "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,"
            "ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Signed,Condition,Language,Proxy,"
            "Purchase price currency,Added\r\n"
            'Trade Binder,binder,"Teysa, Orzhov Scion",GPT,"Guildpact, ""Classic""",134,normal,rare,1,'
            "1001,9eb856e6-8f63-4048-9818-cc3e65748855,2.50,false,false,false,LP,en,false,USD,2026-01-01\r\n"
            # Duplicate of Teysa same (set, num, finish, condition, lang) -> merges to qty 3
            'Trade Binder,binder,"Teysa, Orzhov Scion",GPT,"Guildpact, ""Classic""",134,normal,rare,2,'
            "1001,9eb856e6-8f63-4048-9818-cc3e65748855,2.50,true,false,false,lightly_played,en,false,USD,2026-01-02\r\n"
            # Same printing but DIFFERENT condition -> must stay separate
            'Trade Binder,binder,"Teysa, Orzhov Scion",GPT,"Guildpact, ""Classic""",134,normal,rare,1,'
            "1002,9eb856e6-8f63-4048-9818-cc3e65748855,1.25,false,false,false,MP,en,false,USD,2026-01-03\r\n"
            "Alpha Binder,binder,Arcane Signet,CMR,Commander Legends,697,etched,common,1,"
            "1003,55555555-5555-5555-5555-555555550697,0.80,false,true,true,DMG,de,false,EUR,2026-01-04\r\n"
            "Zeta Deck,deck,Sol Ring,CMM,Commander Masters,97,foil,uncommon,1,"
            "1004,33333333-3333-3333-3333-333333330097,4.00,false,false,false,NM,en,false,USD,2026-01-05\r\n"
            "Artifact Deck,deck,Plains,FDN,Foundations,272,normal,common,3,"
            "1005,77777777-7777-7777-7777-777777770272,0.05,false,false,false,M,en,false,USD,2026-01-06\r\n"
            # Invalid qty row -> warning, skipped
            "Artifact Deck,deck,Bad Qty Card,FDN,Foundations,1,normal,common,0,,id-bad,0,false,false,false,NM,en,false,USD,\r\n"
        )
        single_csv = (
            "sep=;\n"
            "Name;Set code;Set name;Collector number;Foil;Rarity;Quantity;ManaBox ID;Scryfall ID;"
            "Purchase price;Misprint;Altered;Condition;Language;Purchase price currency\n"
            "Lightning Bolt;2X2;Double Masters 2022;117;normal;common;4;2001;id-bolt;1.10;false;false;heavily_played;en;USD\n"
        )
        auto_semi_csv = (
            "Name;Set code;Collector number;Quantity;Foil;Condition\n"
            "Opt;M21;59;2;foil;SP\n"
        )
        script = f"""
        const full = eng.parseManaboxCollectionCsv({json.dumps(full_csv)});
        assert.equal(full.sourceFormat, "full-collection");
        assert.equal(full.hasPlainBasics, true);
        assert.equal(full.totalCopies, 9);
        assert.equal(full.warnings.length, 1);
        // Decks sorted alphabetically first, then binders alphabetically.
        assert.deepEqual(
          full.containers.map((c) => c.id),
          ["deck::Artifact Deck", "deck::Zeta Deck", "binder::Alpha Binder", "binder::Trade Binder"],
        );
        const trade = full.containers.find((c) => c.id === "binder::Trade Binder");
        assert.equal(trade.totalExpected, 4);
        // Lossless binder sync preserves rows with distinct misprint/altered/price/manabox_id lots separately.
        assert.equal(trade.expected.length, 3);
        assert.equal(trade.expected[0].name, "Teysa, Orzhov Scion");
        assert.equal(trade.expected[0].set_name, 'Guildpact, "Classic"');
        assert.equal(trade.expected[0].set, "gpt");
        assert.equal(trade.expected[0].quantity, 1);
        assert.equal(trade.expected[0].condition, "light_played");
        assert.equal(trade.expected[0].misprint, false);
        assert.equal(trade.expected[0].key, "gpt:134:nonfoil:en");
        assert.equal(trade.expected[1].quantity, 2);
        assert.equal(trade.expected[1].misprint, true);
        assert.notEqual(trade.expected[1].key, trade.expected[0].key);
        assert.equal(trade.expected[2].quantity, 1);
        assert.equal(trade.expected[2].condition, "played");

        const alpha = full.containers.find((c) => c.id === "binder::Alpha Binder");
        assert.equal(alpha.expected[0].finish, "etched");
        assert.equal(alpha.expected[0].condition, "poor");
        assert.equal(alpha.expected[0].altered, true);
        assert.equal(alpha.expected[0].signed, true);
        assert.equal(alpha.expected[0].lang, "de");

        const single = eng.parseManaboxCollectionCsv({json.dumps(single_csv)});
        assert.equal(single.sourceFormat, "single-binder");
        assert.equal(single.hasPlainBasics, false);
        assert.equal(single.totalCopies, 4);
        assert.equal(single.containers.length, 1);
        assert.equal(single.containers[0].id, "binder::Main Binder");
        assert.equal(single.containers[0].expected[0].condition, "played");

        const autoSemi = eng.parseManaboxCollectionCsv({json.dumps(auto_semi_csv)});
        assert.equal(autoSemi.totalCopies, 2);
        assert.equal(autoSemi.containers[0].expected[0].finish, "foil");
        assert.equal(autoSemi.containers[0].expected[0].condition, "light_played");

        const emptyRes = eng.parseManaboxCollectionCsv("");
        assert.equal(emptyRes.containers.length, 0);
        assert.ok(emptyRes.warnings.length > 0);
        console.log("CSV_OK");
        """
        self.assertIn("CSV_OK", self._run_node(script))

    def test_live_classifications_immutability_skip_basics_undo_edit_and_mark_found(self):
        csv_text = (
            "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,"
            "ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Signed,Condition,Language,Proxy,"
            "Purchase price currency,Added\n"
            "Commander Deck,deck,Sol Ring,CMM,Commander Masters,97,normal,uncommon,1,m1,sid-sr-cmm,1.50,false,false,false,NM,en,false,USD,\n"
            "Commander Deck,deck,Lightning Bolt,2X2,Double Masters 2022,117,normal,common,2,m2,sid-lb,0.90,false,false,false,NM,en,false,USD,\n"
            "Commander Deck,deck,Plains,FDN,Foundations,272,normal,common,2,m3,sid-pl,0.05,false,false,false,NM,en,false,USD,\n"
            "Trade Binder,binder,Arcane Signet,CMR,Commander Legends,697,etched,common,1,m4,sid-as,0.75,false,false,false,NM,en,false,USD,\n"
        )
        script = f"""
        function deepFreeze(obj) {{
          if (obj && typeof obj === "object" && !Object.isFrozen(obj)) {{
            Object.freeze(obj);
            for (const v of Object.values(obj)) deepFreeze(v);
          }}
          return obj;
        }}

        const parsed = eng.parseManaboxCollectionCsv({json.dumps(csv_text)});
        // CSV has plain basics -> default skipBasics is false.
        let st = eng.createAuditState(parsed, {{ fileName: "ManaBox_Collection.csv" }});
        assert.equal(st.skipBasics, false);
        assert.equal(eng.getContainerExpectedTotal(st, "deck::Commander Deck"), 5);

        // Turn skipBasics ON -> Plains excluded from expected total, non-manual Plains scan skipped.
        st = eng.setAuditSkipBasics(deepFreeze(st), true);
        assert.equal(st.skipBasics, true);
        assert.equal(eng.getContainerExpectedTotal(st, "deck::Commander Deck"), 3);

        const skipRes = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Plains", set: "fdn", collector_number: "272", finish: "nonfoil",
        }});
        assert.equal(skipRes.skippedBasic, true);
        assert.equal(skipRes.entry, null);
        assert.equal(skipRes.state, st);
        assert.equal(skipRes.counted, 0);
        assert.equal(skipRes.expectedTotal, 3);

        // Snow-Covered Plains is NOT a plain basic -> never skipped!
        const snowRes = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Snow-Covered Plains", set: "mh1", collector_number: "250", finish: "nonfoil",
        }});
        assert.equal(snowRes.skippedBasic, false);
        assert.equal(snowRes.entry.status, "unlisted");
        assert.equal(snowRes.entry.detail, "Not in ManaBox export");
        st = eng.undoAuditScan(deepFreeze(snowRes.state), "deck::Commander Deck");
        assert.equal(st.containers["deck::Commander Deck"].scanned.length, 0);
        assert.equal(st.containers["deck::Commander Deck"].startedAt, null);

        // 1. matched (with 10 candidates -> capped at 8)
        const tenCands = Array.from({{ length: 10 }}, (_, i) => ({{
          name: "Sol Ring", set: "cmm", collector_number: String(90 + i), set_name: "CMM", scryfall_id: `id-${{i}}`, rarity: "uncommon",
        }}));
        let r1 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Sol Ring", set: "CMM", set_name: "Commander Masters", collector_number: "97",
          finish: "nonfoil", scryfall_id: "sid-sr-cmm", candidates: tenCands,
        }}, {{ label: "Live card 1" }});
        st = r1.state;
        assert.equal(r1.entry.status, "matched");
        assert.equal(r1.entry.detail, "");
        assert.equal(r1.entry.candidates.length, 8);
        assert.ok(st.containers["deck::Commander Deck"].startedAt);

        // 2. printing_mismatch (Lightning Bolt in wrong finish/set)
        let r2 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Lightning Bolt", set: "sta", set_name: "Mystical Archive", collector_number: "42", finish: "foil",
        }}, {{ label: "Live card 2" }});
        st = r2.state;
        assert.equal(r2.entry.status, "printing_mismatch");
        assert.equal(r2.entry.detail, "Expected 2X2 #117 normal");

        // 3. Second Lightning Bolt exact matched, then third copy -> over (+1 over expected)
        let r3 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Lightning Bolt", set: "2x2", collector_number: "117", finish: "nonfoil",
        }});
        st = r3.state;
        assert.equal(r3.entry.status, "matched");
        let r4 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Lightning Bolt", set: "2x2", collector_number: "117", finish: "nonfoil",
        }});
        st = r4.state;
        // Exact-first 2-pass: the two exact 2X2 copies both match, so r2 (STA foil) becomes "over" (+1)!
        assert.equal(r4.entry.status, "matched");
        const updatedR2 = st.containers["deck::Commander Deck"].scanned.find((e) => e.id === r2.entry.id);
        assert.equal(updatedR2.status, "over");
        assert.equal(updatedR2.detail, "Extra copy (+1 over expected)");

        // Undo exact r4 -> r2 immediately reclassifies back to printing_mismatch!
        st = eng.undoAuditScan(deepFreeze(st), "deck::Commander Deck", r4.entry.id);
        const revertedR2 = st.containers["deck::Commander Deck"].scanned.find((e) => e.id === r2.entry.id);
        assert.equal(revertedR2.status, "printing_mismatch");

        // updateAuditScanEntry fixes r2's set/num/finish -> becomes matched!
        st = eng.updateAuditScanEntry(deepFreeze(st), "deck::Commander Deck", r2.entry.id, {{
          set: "2x2", set_name: "Double Masters 2022", collector_number: "117", finish: "nonfoil",
        }});
        const fixedR2 = st.containers["deck::Commander Deck"].scanned.find((e) => e.id === r2.entry.id);
        assert.equal(fixedR2.status, "matched");
        assert.equal(fixedR2.detail, "");

        // 4. moved (Arcane Signet is expected in Trade Binder)
        let r5 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Arcane Signet", set: "cmr", collector_number: "697", finish: "etched",
        }});
        st = r5.state;
        assert.equal(r5.entry.status, "moved");
        assert.deepEqual(r5.entry.otherContainers, ["Trade Binder"]);
        assert.equal(r5.entry.detail, "Listed in Trade Binder");

        // 5. unlisted (not in any container)
        let r6 = eng.recordAuditScan(deepFreeze(st), "deck::Commander Deck", {{
          name: "Black Lotus", set: "lea", collector_number: "232", finish: "nonfoil",
        }});
        st = r6.state;
        assert.equal(r6.entry.status, "unlisted");
        assert.equal(r6.entry.detail, "Not in ManaBox export");

        // Reset + markMissingAsFound test on Trade Binder
        st = eng.markMissingAsFound(deepFreeze(st), "binder::Trade Binder", "cmr:697:etched:en");
        const tbRec = eng.reconcileContainer(st, "binder::Trade Binder");
        assert.equal(tbRec.clean, true);
        assert.equal(tbRec.countedTotal, 1);
        assert.equal(st.containers["binder::Trade Binder"].scanned[0].manual, true);
        assert.equal(st.containers["binder::Trade Binder"].scanned[0].status, "matched");

        st = eng.resetContainerAudit(deepFreeze(st), "binder::Trade Binder");
        assert.equal(st.containers["binder::Trade Binder"].scanned.length, 0);
        assert.equal(st.containers["binder::Trade Binder"].startedAt, null);
        console.log("CLASSIFY_OK");
        """
        self.assertIn("CLASSIFY_OK", self._run_node(script))

    def test_cross_container_reconciliation_exports_checklist_and_roundtrip_with_python_manabox(self):
        csv_text = (
            "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,"
            "ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Signed,Condition,Language,Proxy,"
            "Purchase price currency,Added\n"
            # Deck A expects: Sol Ring (CMM #97 normal), Arcane Signet (CMR #297 normal, LP, price 0.75, altered), Swords (missing -> moved to Binder B)
            "Deck A,deck,Sol Ring,CMM,Commander Masters,97,normal,uncommon,1,mb-1,sid-sr,1.50,false,false,false,EX,en,false,USD,2026-01-01\n"
            "Deck A,deck,Arcane Signet,CMR,Commander Legends,297,normal,common,1,mb-2,sid-as-old,0.75,true,true,false,lightly_played,de,false,EUR,2026-01-02\n"
            "Deck A,deck,Swords to Plowshares,CMR,Commander Legends,387,normal,uncommon,1,mb-3,sid-stp,1.10,false,false,false,NM,en,false,USD,2026-01-03\n"
            # Binder B expects: Rhystic Study (WOT #25 foil, GD, price 35.00), Mystic Remora (DMR #59 normal, missing)
            "Binder B,binder,Rhystic Study,WOT,Wilds of Eldraine: Enchanting Tales,25,foil,mythic,1,mb-4,sid-rs,35.00,false,false,false,GD,en,false,USD,2026-01-04\n"
            "Binder B,binder,Mystic Remora,DMR,Dominaria Remastered,59,normal,uncommon,1,mb-5,sid-mr,6.00,false,false,false,NM,en,false,USD,2026-01-05\n"
            # Unaudited Binder C (should NOT inflate reconcileAll.totalFixes)
            "Binder C,binder,Counterspell,MH2,Modern Horizons 2,267,normal,uncommon,2,mb-6,sid-cs,1.00,false,false,false,NM,en,false,USD,2026-01-06\n"
        )
        script = f"""
        const parsed = eng.parseManaboxCollectionCsv({json.dumps(csv_text)});
        let st = eng.createAuditState(parsed, {{ fileName: "collection.csv" }});
        // No plain basics in CSV -> skipBasics defaults to true.
        assert.equal(st.skipBasics, true);

        // Audit Deck A:
        // - Sol Ring exact match
        st = eng.recordAuditScan(st, "deck::Deck A", {{
          name: "Sol Ring", set: "cmm", set_name: "Commander Masters", collector_number: "97",
          finish: "nonfoil", rarity: "uncommon", scryfall_id: "sid-sr", lang: "en",
        }}).state;
        // - Arcane Signet scanned as CMM #367 etched (printing mismatch -> must preserve expected metadata!)
        st = eng.recordAuditScan(st, "deck::Deck A", {{
          name: "Arcane Signet", set: "cmm", set_name: "Commander Masters", collector_number: "367",
          finish: "etched", rarity: "common", scryfall_id: "sid-as-new", lang: "en",
        }}).state;
        // - Unlisted extra: Dark Ritual
        st = eng.recordAuditScan(st, "deck::Deck A", {{
          name: "Dark Ritual", set: "a25", set_name: "Masters 25", collector_number: "82",
          finish: "foil", rarity: "common", scryfall_id: "sid-dr", lang: "en",
        }}).state;
        // (Swords to Plowshares NOT scanned in Deck A -> missing)

        // Audit Binder B:
        // - Rhystic Study exact match
        st = eng.recordAuditScan(st, "binder::Binder B", {{
          name: "Rhystic Study", set: "wot", set_name: "Wilds of Eldraine: Enchanting Tales", collector_number: "25",
          finish: "foil", rarity: "mythic", scryfall_id: "sid-rs", lang: "en",
        }}).state;
        // - Swords to Plowshares scanned in Binder B (moved from Deck A!)
        st = eng.recordAuditScan(st, "binder::Binder B", {{
          name: "Swords to Plowshares", set: "cmr", set_name: "Commander Legends", collector_number: "387",
          finish: "nonfoil", rarity: "uncommon", scryfall_id: "sid-stp", lang: "en",
        }}).state;
        // (Mystic Remora missing in Binder B)

        const recA = eng.reconcileContainer(st, "deck::Deck A");
        const recB = eng.reconcileContainer(st, "binder::Binder B");
        assert.equal(recA.expectedTotal, 3);
        assert.equal(recA.countedTotal, 3);
        assert.equal(recA.matched.length, 1);
        assert.equal(recA.mismatches.length, 1);
        assert.equal(recA.missing.length, 1);
        assert.equal(recA.extras.length, 1);
        assert.equal(recA.clean, false);
        assert.equal(recA.fixCount, 3);
        assert.deepEqual(recA.missing[0].foundIn, ["Binder B"]);
        assert.deepEqual(recB.extras[0].alsoIn, ["Deck A"]);
        assert.deepEqual(recB.missing[0].foundIn, []);

        const all = eng.reconcileAll(st);
        assert.ok(Array.isArray(all.containers));
        assert.equal(all.totalContainers, 3);
        assert.equal(all.auditedContainers, 2);
        assert.equal(all.totalExpected, 7);
        assert.equal(all.totalCounted, 5);
        assert.equal(all.totalFixes, recA.fixCount + recB.fixCount);
        assert.equal(all.movedBetweenContainers.length, 1);
        assert.deepEqual(all.movedBetweenContainers[0], {{
          name: "Swords to Plowshares",
          fromContainer: "Deck A",
          toContainer: "Binder B",
          count: 1,
          set: "cmr",
          collector_number: "387",
          finish: "nonfoil",
        }});

        // Fix checklist + toggleFixChecked persistence
        let listA = eng.buildFixChecklist(st, "deck::Deck A");
        assert.equal(listA.length, 3);
        assert.deepEqual(listA.map((x) => x.kind).sort(), ["extra", "mismatch", "moved"]);
        assert.equal(listA.every((x) => x.checked === false), true);
        st = eng.toggleFixChecked(st, "deck::Deck A", listA[0].id);
        listA = eng.buildFixChecklist(st, "deck::Deck A");
        assert.equal(listA[0].checked, true);
        assert.equal(eng.reconcileContainer(st, "deck::Deck A").mismatches[0].checked, true);

        const checklistText = eng.formatFixChecklistText(st, "deck::Deck A");
        assert.ok(checklistText.includes("Deck A (Deck)"));
        assert.ok(checklistText.includes("[x]"));
        assert.ok(checklistText.includes("[ ]"));

        // Serialize -> Deserialize compact round-trip
        const packed = eng.serializeAuditState(st);
        assert.ok(packed.length > 20);
        const restored = eng.deserializeAuditState(packed);
        assert.ok(restored);
        assert.equal(restored.fileName, "collection.csv");
        assert.equal(restored.skipBasics, true);
        assert.deepEqual(restored.containerOrder, st.containerOrder);
        assert.equal(eng.reconcileContainer(restored, "deck::Deck A").mismatches[0].checked, true);
        assert.equal(eng.reconcileAll(restored).movedBetweenContainers.length, 1);

        // Corrupt / incompatible deserialization returns null safely
        for (const bad of ["", "not-json", "{{}}", '{{"version":2}}', '{{"version":1,"containerOrder":["x"],"containers":{{}}}}', null, 42]) {{
          assert.equal(eng.deserializeAuditState(bad), null);
        }}

        console.log(JSON.stringify({{
          deckACsv: eng.exportReconciledBinderCsv(st, "deck::Deck A"),
          deckAExtrasCsv: eng.exportExtrasCsv(st, "deck::Deck A"),
          deckATxt: eng.exportReconciledDeckTxt(st, "deck::Deck A"),
          binderBCsv: eng.exportReconciledBinderCsv(st, "binder::Binder B"),
          emptyExtrasCsv: eng.exportExtrasCsv(st, "binder::Binder C"),
        }}));
        """
        out = json.loads(self._run_node(script))

        # Validate reconciled binder CSV for Deck A against Deck Lab's Python ManaBox parser!
        header_line = out["deckACsv"].splitlines()[0].split(",")
        self.assertEqual(tuple(header_line), manabox.MANABOX_COLUMNS)
        parsed_a = manabox.parse_manabox_csv(out["deckACsv"], lookup={})
        self.assertEqual(parsed_a["warnings"], [])
        self.assertEqual(parsed_a["total_copies"], 3)
        by_name = {it["name"]: it for it in parsed_a["items"]}
        self.assertEqual(set(by_name.keys()), {"Sol Ring", "Arcane Signet", "Dark Ritual"})

        # Matched Sol Ring preserved its ManaBox metadata.
        self.assertEqual(by_name["Sol Ring"]["manabox_id"], "mb-1")
        self.assertEqual(by_name["Sol Ring"]["purchase_price"], "1.50")
        self.assertEqual(by_name["Sol Ring"]["condition"], "excellent")

        # Printing-corrected Arcane Signet used scanned printing (CMM #367 etched), cleared stale ManaBox ID,
        # and preserved purchase price, condition, misprint, altered, and language!
        as_row = by_name["Arcane Signet"]
        self.assertEqual(as_row["set_code"], "cmm")
        self.assertEqual(as_row["collector_number"], "367")
        self.assertEqual(as_row["finish"], "etched")
        self.assertEqual(as_row["scryfall_id"], "sid-as-new")
        self.assertEqual(as_row["manabox_id"], "")
        self.assertEqual(as_row["purchase_price"], "0.75")
        self.assertEqual(as_row["purchase_price_currency"], "EUR")
        self.assertEqual(as_row["condition"], "light_played")
        self.assertEqual(as_row["misprint"], True)
        self.assertEqual(as_row["altered"], True)
        self.assertEqual(as_row["language"], "de")

        # Extras-only CSV contains ONLY Dark Ritual (foil).
        parsed_extras = manabox.parse_manabox_csv(out["deckAExtrasCsv"], lookup={})
        self.assertEqual(parsed_extras["warnings"], [])
        self.assertEqual(parsed_extras["total_copies"], 1)
        self.assertEqual(parsed_extras["items"][0]["name"], "Dark Ritual")
        self.assertEqual(parsed_extras["items"][0]["finish"], "foil")
        self.assertEqual(parsed_extras["items"][0]["condition"], "near_mint")

        # Empty extras CSV still parses cleanly with 0 rows.
        parsed_empty = manabox.parse_manabox_csv(out["emptyExtrasCsv"], lookup={})
        self.assertEqual(parsed_empty["warnings"], [])
        self.assertEqual(parsed_empty["total_copies"], 0)

        # Every emitted Condition cell in raw CSV is strictly one of the 7 valid ManaBox tokens.
        valid_conds = {"mint", "near_mint", "excellent", "good", "light_played", "played", "poor"}
        for csv_blob in (out["deckACsv"], out["deckAExtrasCsv"], out["binderBCsv"]):
            rows = list(csv.reader(io.StringIO(csv_blob)))
            self.assertEqual(tuple(rows[0]), manabox.MANABOX_COLUMNS)
            for row in rows[1:]:
                self.assertEqual(len(row), 15)
                self.assertIn(row[12], valid_conds, f"Invalid ManaBox Condition token emitted: {row[12]!r}")

        # Deck .txt contains physically verified cards with *F* / *E* markers and excludes missing Swords.
        txt_lines = out["deckATxt"].splitlines()
        self.assertEqual(
            txt_lines,
            [
                "1 Arcane Signet (CMM) 367 *E*",
                "1 Dark Ritual (A25) 82 *F*",
                "1 Sol Ring (CMM) 97",
            ],
        )

    def test_prototype_keys_and_clean_checklist_text(self):
        csv_text = (
            "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,Condition,Language\n"
            "__proto__,binder,constructor,FDN,Foundations,1,normal,common,1,NM,en\n"
            "toString,deck,valueOf,FDN,Foundations,2,foil,rare,1,LP,en\n"
        )
        script = f"""
        const parsed = eng.parseManaboxCollectionCsv({json.dumps(csv_text)});
        let st = eng.createAuditState(parsed, {{ fileName: "proto.csv" }});
        assert.equal(Object.prototype.hasOwnProperty.call(Object.prototype, "binder::__proto__"), false);
        st = eng.recordAuditScan(st, "deck::toString", {{
          name: "valueOf", set: "fdn", collector_number: "2", finish: "foil",
        }}).state;
        const rec = eng.reconcileContainer(st, "deck::toString");
        assert.equal(rec.clean, true);
        assert.equal(rec.fixCount, 0);
        const cleanTxt = eng.formatFixChecklistText(st, "deck::toString");
        assert.ok(cleanTxt.includes("100% Match"));
        const round = eng.deserializeAuditState(eng.serializeAuditState(st));
        assert.ok(round);
        assert.equal(eng.reconcileContainer(round, "deck::toString").clean, true);

        // Unknown containerId is handled safely across all read/write/export helpers.
        assert.equal(eng.getContainerExpectedTotal(st, "missing::id"), 0);
        assert.equal(eng.recordAuditScan(st, "missing::id", {{ name: "Opt" }}).entry, null);
        assert.equal(eng.undoAuditScan(st, "missing::id"), st);
        assert.equal(eng.updateAuditScanEntry(st, "missing::id", "x", {{ finish: "foil" }}), st);
        assert.equal(eng.markMissingAsFound(st, "missing::id", "k"), st);
        assert.equal(eng.resetContainerAudit(st, "missing::id"), st);
        assert.equal(eng.toggleFixChecked(st, "missing::id", "f"), st);
        assert.equal(eng.reconcileContainer(st, "missing::id").clean, true);
        assert.equal(eng.exportReconciledDeckTxt(st, "missing::id"), "");
        assert.equal(eng.formatFixChecklistText(st, "missing::id"), "");
        assert.deepEqual(eng.buildFixChecklist(st, "missing::id"), []);

        // skipBasics toggled true AFTER scanning a plain basic keeps clean reconciliation, then restores on false.
        const basicCsv = "Name,Set code,Collector number,Quantity,Condition\\nSol Ring,CMM,97,1,NM\\nPlains,FDN,272,1,NM\\n";
        let bst = eng.createAuditState(eng.parseManaboxCollectionCsv(basicCsv));
        assert.equal(bst.skipBasics, false);
        bst = eng.recordAuditScan(bst, "binder::Main Binder", {{ name: "Sol Ring", set: "cmm", collector_number: "97" }}).state;
        bst = eng.recordAuditScan(bst, "binder::Main Binder", {{ name: "Plains", set: "fdn", collector_number: "272" }}).state;
        assert.equal(eng.reconcileContainer(bst, "binder::Main Binder").clean, true);
        bst = eng.setAuditSkipBasics(bst, true);
        const recSkip = eng.reconcileContainer(bst, "binder::Main Binder");
        assert.equal(recSkip.expectedTotal, 1);
        assert.equal(recSkip.countedTotal, 1);
        assert.equal(recSkip.clean, true);
        bst = eng.setAuditSkipBasics(bst, false);
        assert.equal(eng.reconcileContainer(bst, "binder::Main Binder").countedTotal, 2);
        assert.equal(eng.reconcileContainer(bst, "binder::Main Binder").clean, true);
        console.log("PROTO_OK");
        """
        self.assertIn("PROTO_OK", self._run_node(script))

    def test_qa_regressions_skip_basics_export_manabox_id_quota_dfc_and_empty_printing(self):
        csv_text = (
            "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,"
            "ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Signed,Condition,Language,Proxy,"
            "Purchase price currency,Added\n"
            # Binder with expected basics (normal + foil) + finish-only mismatch target + printing-changed target
            "Storage Box,binder,Sol Ring,CMM,Commander Masters,97,normal,uncommon,1,mb-sr,sid-sr,2.00,false,false,false,LP,en,false,USD,\n"
            "Storage Box,binder,Arcane Signet,CMR,Commander Legends,297,normal,common,1,mb-as,sid-as,0.80,false,true,false,EX,en,false,USD,\n"
            "Storage Box,binder,Plains,FDN,Foundations,272,normal,common,2,mb-pl-n,sid-pl,0.05,false,false,false,NM,en,false,USD,\n"
            "Storage Box,binder,Island,FDN,Foundations,274,foil,common,1,mb-is-f,sid-is,0.40,false,false,false,GD,en,false,USD,\n"
            # DFC in Deck A (missing -> scanned front-face-only in Storage Box) + DFC in Deck B (printing mismatch via front face)
            "Deck A,deck,Delver of Secrets // Insectile Aberration,ISD,Innistrad,51,normal,common,1,mb-delver,sid-delv,1.20,false,false,false,NM,en,false,USD,\n"
            "Deck B,deck,Fable of the Mirror-Breaker // Reflection of Kiki-Jiki,NEO,Kamigawa,141,normal,rare,1,mb-fable,sid-fab,20.00,false,false,false,NM,en,false,USD,\n"
            "Deck B,deck,Fable of the Mirror-Breaker // Other Back,NEO,Kamigawa,999,normal,rare,1,mb-other,sid-oth,1.00,false,false,false,NM,en,false,USD,\n"
            # Empty-printing rows to verify no printingKey("", "", finish) false collision
            "Deck C,deck,Card Alpha,,,,normal,common,1,,sid-a,,false,false,false,NM,en,false,USD,\n"
            "Deck C,deck,Card Beta,,,,normal,common,1,,sid-b,,false,false,false,NM,en,false,USD,\n"
        )
        script = f"""
        const parsed = eng.parseManaboxCollectionCsv({json.dumps(csv_text)});
        let st = eng.createAuditState(parsed, {{ fileName: "ManaBox_Collection.csv" }});
        assert.equal(st.skipBasics, false);

        // Fix 1b: markMissingAsFound on a plain basic, then toggle skipBasics=true -> stays clean, no phantom extra.
        st = eng.markMissingAsFound(st, "binder::Storage Box", "fdn:272:nonfoil:en");
        // Finish-only mismatch on Sol Ring (same CMM #97, foil instead of normal) -> keeps ManaBox ID mb-sr!
        st = eng.recordAuditScan(st, "binder::Storage Box", {{
          name: "Sol Ring", set: "cmm", set_name: "Commander Masters", collector_number: "97",
          finish: "foil", rarity: "uncommon", scryfall_id: "sid-sr",
        }}).state;
        // Printing-changed mismatch on Arcane Signet (CMM #367 instead of CMR #297) -> clears ManaBox ID!
        st = eng.recordAuditScan(st, "binder::Storage Box", {{
          name: "Arcane Signet", set: "cmm", set_name: "Commander Masters", collector_number: "367",
          finish: "normal", rarity: "common", scryfall_id: "sid-as-cmm",
        }}).state;

        // Toggle skipBasics=true -> Plains manual scan + Island expected both skipped consistently (0 extras).
        st = eng.setAuditSkipBasics(st, true);
        const recBox = eng.reconcileContainer(st, "binder::Storage Box");
        assert.equal(recBox.expectedTotal, 2);
        assert.equal(recBox.countedTotal, 2);
        assert.equal(recBox.extras.length, 0);
        assert.equal(recBox.missing.length, 0);
        assert.equal(recBox.mismatches.length, 2);

        // Fix 1a + Fix 6: Replacement CSV preserves expected Plains (x2) & foil Island (x1) untouched,
        // keeps mb-sr on finish-only Sol Ring mismatch, clears mb-as on printing-changed Arcane Signet!
        const boxCsv = eng.exportReconciledBinderCsv(st, "binder::Storage Box");
        const boxExtrasCsv = eng.exportExtrasCsv(st, "binder::Storage Box");

        // Fix 9a: DFC front-face-only scan in Storage Box classifies as moved from Deck A and pairs in reconcileAll!
        const dfcMoved = eng.recordAuditScan(st, "binder::Storage Box", {{
          name: "Delver of Secrets", set: "mid", collector_number: "47", finish: "foil",
        }});
        st = dfcMoved.state;
        assert.equal(dfcMoved.entry.status, "moved");
        assert.deepEqual(dfcMoved.entry.otherContainers, ["Deck A"]);
        const allRec = eng.reconcileAll(st);
        assert.ok(allRec.movedBetweenContainers.some((m) => m.fromContainer === "Deck A" && m.toContainer === "Storage Box"));
        const recA = eng.reconcileContainer(st, "deck::Deck A");
        assert.deepEqual(recA.missing[0].foundIn, ["Storage Box"]);

        // Fix 9a: DFC front-face-only scan in Deck B classifies as printing_mismatch, while "A // C" does NOT match "A // B".
        const dfcMis = eng.recordAuditScan(st, "deck::Deck B", {{
          name: "Fable of the Mirror-Breaker", set: "neo", collector_number: "141", finish: "foil",
        }});
        st = dfcMis.state;
        assert.equal(dfcMis.entry.status, "printing_mismatch");
        const dfcDiffBack = eng.recordAuditScan(st, "deck::Deck B", {{
          name: "Fable of the Mirror-Breaker // Completely Unrelated Back", set: "neo", collector_number: "500", finish: "normal",
        }});
        st = dfcDiffBack.state;
        assert.equal(dfcDiffBack.entry.status, "unlisted");

        // Fix 9b: Empty-printing scan for Card Beta must match Card Beta (NOT Card Alpha) and unknown card is unlisted!
        const emptyBeta = eng.recordAuditScan(st, "deck::Deck C", {{ name: "Card Beta", set: "", collector_number: "", finish: "nonfoil" }});
        st = emptyBeta.state;
        assert.equal(emptyBeta.entry.status, "matched");
        const recC = eng.reconcileContainer(st, "deck::Deck C");
        assert.equal(recC.missing.length, 1);
        assert.equal(recC.missing[0].expected.name, "Card Alpha");
        const emptyUnknown = eng.recordAuditScan(st, "deck::Deck C", {{ name: "Totally Different", set: "", collector_number: "", finish: "nonfoil" }});
        assert.equal(emptyUnknown.entry.status, "unlisted");

        // Fix 2: compactScan strips candidates so 1,430 scans stay far under iOS Safari's 5 MiB UTF-16 quota!
        const bigCands = Array.from({{ length: 8 }}, (_, i) => ({{
          name: "Sol Ring", set: "cmm", set_name: "Commander Masters", collector_number: String(90 + i),
          scryfall_id: `11111111-1111-1111-1111-11111111000${{i}}`, rarity: "uncommon",
        }}));
        const bigScans = Array.from({{ length: 1430 }}, (_, i) => ({{
          id: `sc-${{i}}`, label: `Live card ${{i + 1}}`, name: "Sol Ring", foldedName: "sol ring",
          set: "cmm", set_name: "Commander Masters", collector_number: "97", finish: "nonfoil",
          rarity: "uncommon", scryfall_id: "11111111-1111-1111-1111-111111110097", lang: "en",
          candidates: bigCands, status: "matched", detail: "", otherContainers: [], expectedKey: null, manual: false,
        }}));
        const bigState = {{
          ...st,
          containers: {{ ...st.containers, "binder::Storage Box": {{ ...st.containers["binder::Storage Box"], scanned: bigScans }} }},
        }};
        const packed = eng.serializeAuditState(bigState);
        assert.equal(packed.includes("11111111-1111-1111-1111-111111110000"), false, "compactScan must omit candidate list");
        const utf16Bytes = packed.length * 2;
        assert.ok(utf16Bytes < 2 * 1024 * 1024, `Serialized 1,430-scan state too large: ${{utf16Bytes}} UTF-16 bytes`);
        const restored = eng.deserializeAuditState(packed);
        assert.equal(restored.containers["binder::Storage Box"].scanned.length, 1430);

        console.log(JSON.stringify({{ boxCsv, boxExtrasCsv, utf16Bytes }}));
        """
        out = json.loads(self._run_node(script))
        parsed_box = manabox.parse_manabox_csv(out["boxCsv"], lookup={})
        self.assertEqual(parsed_box["warnings"], [])
        self.assertEqual(parsed_box["total_copies"], 5)  # Sol Ring (1) + Arcane Signet (1) + Plains (2) + foil Island (1)
        by_name = {it["name"]: it for it in parsed_box["items"]}
        self.assertEqual(by_name["Sol Ring"]["manabox_id"], "mb-sr")
        self.assertEqual(by_name["Sol Ring"]["finish"], "foil")
        self.assertEqual(by_name["Sol Ring"]["purchase_price"], "2.00")
        self.assertEqual(by_name["Arcane Signet"]["manabox_id"], "")
        self.assertEqual(by_name["Arcane Signet"]["set_code"], "cmm")
        self.assertEqual(by_name["Arcane Signet"]["purchase_price"], "0.80")
        self.assertEqual(by_name["Arcane Signet"]["altered"], True)
        self.assertEqual(by_name["Plains"]["quantity"], 2)
        self.assertEqual(by_name["Plains"]["manabox_id"], "mb-pl-n")
        self.assertEqual(by_name["Island"]["quantity"], 1)
        self.assertEqual(by_name["Island"]["finish"], "foil")
        self.assertEqual(by_name["Island"]["manabox_id"], "mb-is-f")
        self.assertEqual(by_name["Island"]["purchase_price"], "0.40")
        # Skipped expected basics must NEVER leak into Extras-Only CSV.
        parsed_extras = manabox.parse_manabox_csv(out["boxExtrasCsv"], lookup={})
        self.assertEqual(parsed_extras["total_copies"], 0)


if __name__ == "__main__":
    unittest.main()
