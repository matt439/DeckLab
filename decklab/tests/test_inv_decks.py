"""Tests for the decks' and accessories' commands (decklab/db/inv_decks.py, inv_accessories.py; the
phase 4 design's R7): deck list, show, pull, push, new, delete, history and revision, and
accessories list, show, check and their writes, through python -m decklab.db's main on the files
backend (test_pool's tree), and the revision numbers, history and kit lines on the database
backend (a throwaway database: those skip without one, db_support.py).

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_inv_decks
The fixture runner disables configured PostgreSQL and real Forge; named native
runtime cases also need separate qualification (see AGENTS.md, Tests).
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.db import __main__ as cli
from decklab.db import inv_accessories, inv_decks
from decklab.lib import config, decks, inventory
from decklab.lib.inventory import Summary, ops_accessories, ops_decks, register
from decklab.tests import db_support
from decklab.tests import test_pool as support

setUpModule = support.setUpModule
tearDownModule = support.tearDownModule

TABLE = ("| Llanowar Elves | 2 | 0 | **2** | ~$1.00 | ~$2.00 | keep this hand note |\n"
         "| **Total** | | | **2** | | **~$2.00** | |\n")
TEXT = support.deck_md("Test", "idea", "Deck\n2 Llanowar Elves (FDN) 227\n58 Forest\n", table=TABLE) \
    + "\n## Notes\n\nKeep this game plan.\n"
OTHER = support.deck_md("Other", "building", "Deck\n1 Pick Your Poison (MKM) 170\n",
                        table="| Pick Your Poison | 1 | 1 | 0 | | | |\n| **Total** | | | **0** | | | |\n")
ACCESSORIES = ("id,kind,owner,brand,name,colour,quantity,capacity,image,crop,link,image_source,notes\n"
               "a-sleeves,sleeves,home,DS,Matte,red,100,,,,,,\n"
               "b-box,deck_box,home,UG,Boulder,black,2,100,,,,,\n")


def run(*argv):
    """(exit code, stdout, stderr) of python -m decklab.db ARGV."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class _Tree(support.PoolTestCase):

    def setUp(self):
        super().setUp()
        self.write("decks/casual/test.md", TEXT)
        self.write("decks/commander/other.md", OTHER)
        self.cards_csv("collection.csv", ("Llanowar Elves", "fdn", "227", "nonfoil", 2),
                       ("Pick Your Poison", "mkm", "170", "nonfoil", 1))
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.temp, True))

    def text(self, rel="decks/casual/test.md"):
        return (self.magic / rel).read_bytes()

    def file(self, name, data):
        path = self.temp / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def sha(self, deck_id="casual/test"):
        return inventory.current().deck(deck_id).sha256


class DeckReadTests(_Tree):

    def test_list_shows_status_and_the_marker(self):
        self.write("decks/commander/other.md", OTHER.replace(
            "\n## Decklist", "\n*Decklist changed in Deck Lab on 2026-10-05; prose sections may be out of date.*\n\n"
                             "## Decklist", 1))
        code, out, _ = run("deck", "list")
        self.assertEqual(code, 0, out)
        self.assertIn("2 decks.", out)
        test_line = next(line for line in out.splitlines() if "casual/test" in line)
        self.assertIn("idea", test_line)
        self.assertNotIn("table", test_line)
        other_line = next(line for line in out.splitlines() if "commander/other" in line)
        self.assertIn("decklist changed 2026-10-05", other_line)
        rows = inv_decks.deck_rows("home")
        self.assertEqual([(r["id"], r["status"], r["revision"]) for r in rows],
                         [("casual/test", "idea", None), ("commander/other", "building", None)])

    def test_show_prints_the_list(self):
        code, out, _ = run("deck", "show", "casual/test")
        self.assertEqual(code, 0)
        self.assertIn("2 Llanowar Elves (FDN) 227", out)
        code, _, err = run("deck", "show", "casual/test", "--version", "owned")
        self.assertEqual(code, 1)
        self.assertIn("no substitute list", err)
        self.assertEqual(run("deck", "show", "casual/nothing")[0], 1)

    def test_retired_table_command_cannot_reprice_saved_notes(self):
        before = self.text()
        with self.assertRaises(SystemExit) as refused:
            run("deck", "tables", "--reprice", "--apply")
        self.assertEqual(refused.exception.code, 2)
        self.assertEqual(self.text(), before)

    def test_pull_writes_the_bytes_and_prints_the_tokens(self):
        target = self.temp / "out" / "test.md"
        code, out, _ = run("deck", "pull", "casual/test", "-o", target)
        self.assertEqual(code, 0)
        self.assertEqual(target.read_bytes(), self.text())
        self.assertIn("revision unknown", out)
        self.assertIn(f"sha {self.sha()}", out)

    def test_pull_all_writes_every_deck(self):
        code, out, _ = run("deck", "pull", "--all", "-o", self.temp / "all")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.temp / "all/casual/test.md").read_bytes(), self.text())
        self.assertTrue((self.temp / "all/commander/other.md").is_file())
        self.assertEqual(run("deck", "pull", "--all")[0], 1)                  # needs -o

    def test_pull_refuses_the_repos_deck_folders(self):
        for rel in ("magic/decks/casual/x.md", "magic/people/user2/decks/casual/x.md"):
            with self.subTest(rel=rel):
                code, _, err = run("deck", "pull", "casual/test", "-o", Path(config.REPO) / rel)
                self.assertEqual(code, 1)
                self.assertIn("deck folders", err)
                self.assertFalse((Path(config.REPO) / rel).exists())
        for rel in ("Magic/Decks", "MAGIC/decks/casual/x.md", "magic/People/user2/DECKS"):  # any case
            with self.subTest(rel=rel):
                self.assertIn("deck folders", inv_decks.refused_output(Path(config.REPO) / rel))
        self.assertIsNone(inv_decks.refused_output(Path(config.REPO) / "magic" / "buylists" / "x.md"))

    def test_history_on_the_files_backend(self):
        code, out, _ = run("deck", "history", "casual/test")
        self.assertEqual(code, 0)
        self.assertIn("files backend keeps no history", out)
        self.assertEqual(run("deck", "history", "casual/never")[0], 1)
        self.assertEqual(run("deck", "revision", "casual/test", 1)[0], 1)


class DeckWriteTests(_Tree):

    def test_raw_push_keeps_its_archive_and_new_writes_only_one_list(self):
        legacy = ("\n## Substitutes\n\nTemporary elf swap.\n\n### Owned-only version\n\n"
                  "```\nDeck\n1 Llanowar Elves (FDN) 227\n```\n")
        initial = TEXT + legacy
        self.write("decks/casual/test.md", initial)
        changed = initial.replace("Keep this game plan.", "Keep this later plan.")
        self.assertEqual(run("deck", "push", "casual/test", self.file("edited.md", changed),
                             "--expect", self.sha(), "-m", "Change game plan")[0], 0)
        for damaged in (changed.removesuffix(legacy), changed.replace("Temporary elf swap.", "Other note."),
                        changed.replace("1 Llanowar Elves", "4 Llanowar Elves")):
            code, _, error = run("deck", "push", "casual/test", self.file("edited.md", damaged),
                                 "--expect", self.sha(), "-m", "Change archive")
            self.assertEqual(code, 1)
            self.assertIn("read-only", error)
            self.assertEqual(self.text(), changed.encode("utf-8"))
        code, _, error = run("deck", "new", "casual", "second", "--from", self.file("copy.md", initial),
                             "-m", "Copy the two lists")
        self.assertEqual(code, 1)
        self.assertIn("read-only", error)
        self.assertIsNone(inventory.current().deck("casual/second"))

    def test_push_and_preview_preserve_the_original_table_notes_and_price_snapshot(self):
        raw = TEXT.replace("## Owned vs needed", "## Owned vs needed\n\nPrices pulled 2026-09-21.")
        raw = raw.replace(TABLE, TABLE + "\n### Older estimate\nHandwritten shelf note.\n")
        prefix, archive = raw.split("## Owned vs needed")
        archive, notes = ("## Owned vs needed" + archive).split("## Notes")
        original = prefix + archive.replace("\n", "\r\n") + "## Notes" + notes
        self.write("decks/casual/test.md", original)
        saved = self.text()
        changed = raw.replace("Keep this game plan.", "Updated game plan.")
        for altered in (changed.replace("2026-09-21", "2026-10-30"), changed.replace("~$2.00", "~$3.00"),
                        changed.replace("Handwritten shelf note.", ""), changed.replace(archive, "")):
            for mode in ([], ["--dry-run"]):
                with self.subTest(mode=mode, altered=altered):
                    code, _, err = run("deck", "push", "casual/test", self.file("edit.md", altered),
                                       "--expect", self.sha(), "-m", "Edit game plan", *mode)
                    self.assertEqual(code, 1)
                    self.assertIn("archived availability table is read-only", err)
                    self.assertEqual(self.text(), saved)
        edit = self.file("edit.md", changed.replace("## Notes", "\n## Notes"))
        args = ("deck", "push", "casual/test", edit, "--expect", self.sha(), "-m", "Edit game plan")
        self.assertEqual(run(*args, "--dry-run")[0], 0)
        self.assertEqual(self.text(), saved)
        self.assertEqual(run(*args)[0], 0)
        self.assertIn(archive.rstrip().replace("\n", "\r\n").encode(), self.text())
        self.assertIn(b"Updated game plan.", self.text())

    def test_push_normalises_and_saves(self):
        new = TEXT.replace("Keep this game plan.", "A better plan.")
        path = self.file("push.md", b"\xef\xbb\xbf" + new.replace("\n", "\r\n").encode("utf-8"))
        code, out, err = run("deck", "push", "casual/test", path, "--expect", self.sha()[:12], "-m", "Rewrite the plan")
        self.assertEqual(code, 0, err)
        self.assertIn("Saved Test", out)
        self.assertEqual(self.text(), new.encode("utf-8"))                   # LF, no BOM
        self.assertNotIn("table", out)

    def test_push_of_the_same_text_writes_nothing(self):
        code, out, _ = run("deck", "push", "casual/test", self.file("same.md", TEXT), "--expect", self.sha(), "-m", "x")
        self.assertEqual(code, 0)
        self.assertIn("nothing to save", out)

    def test_push_refuses(self):
        sha = self.sha()
        cases = {
            "stale": ("--expect", "0" * 12, TEXT + "x\n", "saved since that pull"),
            "revision": ("--expect", "3", TEXT + "x\n", "keeps no revision numbers"),
            "no decklist": ("--expect", sha, "# Test\n\nNo list.\n", "Decklist"),
            "not utf-8": ("--expect", sha, b"# T\xff\n", "isn't UTF-8"),
            "too big": ("--expect", sha, "x" * (inv_decks.MAX_TEXT + 1), "KiB"),
        }
        for name, (flag, expect, text, words) in cases.items():
            with self.subTest(name):
                code, _, err = run("deck", "push", "casual/test", self.file(f"{name}.md", text), flag, expect, "-m", "x")
                self.assertEqual(code, 1)
                self.assertIn(words, err)
                self.assertEqual(self.text(), TEXT.encode("utf-8"))

    def test_push_of_a_persons_deck_refuses_home_only_lines(self):
        (self.magic / "people/user2/decks/casual").mkdir(parents=True)
        self.write("people/user2/decks/casual/elves.md", OTHER)
        sha = self.sha("user2/casual/elves")
        legacy = OTHER.replace("- **Status:**", "- **Played by:** either\n- **Status:**")
        code, _, err = run("deck", "push", "user2/casual/elves", self.file("e.md", legacy), "--expect", sha, "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("Played by", err)

    def test_push_routes_a_kit_change_through_kit_set(self):
        seen = {}

        def fake_kit(inv, *, holders, changes, owners=frozenset()):
            seen.update(holders=holders, changes=changes, owners=owners)
            deck = inv.deck(holders[0]["id"])
            return inv.with_deck(deck.replace(text=deck.text.replace("- **Status:** idea\n",
                                                                      "- **Status:** idea\n- **Sleeves:** a-sleeves\n"))), \
                Summary("kit")
        inventory.unregister("kit.set")
        self.addCleanup(lambda: (inventory.unregister("kit.set"), register("kit.set")(ops_accessories.set_kit)))
        with mock.patch.object(ops_accessories, "set_kit", fake_kit):
            register("kit.set")(fake_kit)
            new = TEXT.replace("- **Status:** idea\n", "- **Status:** idea\n- **Sleeves:** a-sleeves\n") + "More.\n"
            code, _, err = run("deck", "push", "casual/test", self.file("kit.md", new), "--expect", self.sha(), "-m", "x")
        self.assertEqual(code, 0, err)
        self.assertEqual(seen["changes"], [{"holder": "casual/test", "field": "sleeves", "value": "a-sleeves"}])
        self.assertIsNone(seen["owners"])
        self.assertEqual(self.text(), new.encode("utf-8"))

    def test_a_push_changing_only_the_kit_lines_says_it_saved(self):
        def fake_kit(inv, *, holders, changes, owners=frozenset()):     # writes the text as kit.set does
            deck = inv.deck(holders[0]["id"])
            return inv.with_deck(deck.replace(text=deck.text.replace("- **Status:** idea\n",
                                                                      "- **Status:** idea\n- **Sleeves:** a-sleeves\n"))), \
                Summary("kit")
        inventory.unregister("kit.set")
        self.addCleanup(lambda: (inventory.unregister("kit.set"), register("kit.set")(ops_accessories.set_kit)))
        with mock.patch.object(ops_accessories, "set_kit", fake_kit):
            register("kit.set")(fake_kit)
            new = TEXT.replace("- **Status:** idea\n", "- **Status:** idea\n- **Sleeves:** a-sleeves\n")
            code, out, err = run("deck", "push", "casual/test", self.file("kit.md", new), "--expect", self.sha(),
                                 "-m", "x")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.text(), new.encode("utf-8"))
        self.assertIn("Saved ", out)
        self.assertNotIn("Nothing to change", out)

    def test_a_push_that_builds_the_deck_saves_it_built_before_kit_set(self):
        seen = []

        def fake_kit(inv, *, holders, changes, owners=frozenset()):
            deck = inv.deck(holders[0]["id"])
            self.assertEqual(holders[0]["expected"], deck.sha256)
            seen.append(decks.parse_deck(deck.text.encode("utf-8"), "test", "casual").status)
            return inv.with_deck(deck.replace(text=deck.text.replace("- **Status:** built\n",
                                                                      "- **Status:** built\n- **Sleeves:** a-sleeves\n"))), \
                Summary("kit")
        inventory.unregister("kit.set")
        self.addCleanup(lambda: (inventory.unregister("kit.set"), register("kit.set")(ops_accessories.set_kit)))
        with mock.patch.object(ops_accessories, "set_kit", fake_kit):
            register("kit.set")(fake_kit)
            new = TEXT.replace("- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** a-sleeves\n") + "More.\n"
            code, _, err = run("deck", "push", "casual/test", self.file("kit.md", new), "--expect", self.sha(), "-m", "x")
        self.assertEqual(code, 0, err)
        self.assertEqual(seen, ["built"])            # kit.set saw the deck already built
        self.assertEqual(self.text(), new.encode("utf-8"))

    def test_push_with_a_kit_id_not_in_the_accessories_list_is_refused(self):
        new = TEXT.replace("- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** a-sleeves\n")
        code, _, err = run("deck", "push", "casual/test", self.file("kit.md", new), "--expect", self.sha(), "-m", "x")
        self.assertEqual(code, 1)
        self.assertEqual(self.text(), TEXT.encode("utf-8"))
        self.assertTrue(err.strip())

    def test_new_and_its_refusals(self):
        path = self.file("new.md", support.deck_md("Fresh", "idea", "Deck\n1 Pick Your Poison (MKM) 170\n"))
        code, out, err = run("deck", "new", "commander", "fresh", "--from", path, "-m", "A new deck")
        self.assertEqual(code, 0, err)
        self.assertIn("commander/fresh", out)
        self.assertTrue((self.magic / "decks/commander/fresh.md").is_file())
        self.assertEqual(run("deck", "new", "casual", "Fresh", "--from", path, "-m", "x")[0], 1)    # bad slug
        code, _, err = run("deck", "new", "casual", "fresh", "--from", path, "-m", "x")             # taken
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertEqual(run("deck", "new", "casual", "x", "--from", path, "--space", "nobody", "-m", "x")[0], 1)

    def test_delete(self):
        code, _, err = run("deck", "delete", "commander/other", "--expect", "f" * 12, "-m", "x", "--reason", "gone")
        self.assertEqual(code, 1)
        self.assertIn("saved since", err)
        code, out, err = run("deck", "delete", "commander/other", "--expect", self.sha("commander/other"), "-m",
                             "Delete Other", "--reason", "never played")
        self.assertEqual(code, 0, err)
        self.assertFalse((self.magic / "decks/commander/other.md").exists())


    def test_accessories_problems_name_the_deck_as_a_whole_title(self):
        titles = {"Elves", "Elves II"}
        self.assertTrue(inv_decks.names_holder("Elves: its sleeves are User1's", "Elves", titles))
        self.assertFalse(inv_decks.names_holder("Elves II needs 61 sleeves", "Elves", titles))
        self.assertTrue(inv_decks.names_holder("Elves II and Elves have red sleeves", "Elves", titles))
        self.assertFalse(inv_decks.names_holder("Elvesong needs 61 sleeves", "Elves", titles))
        self.assertFalse(inv_decks.names_holder("anything", "", titles))


class AccessoriesCliTests(_Tree):

    def setUp(self):
        super().setUp()
        self.write("accessories.csv", ACCESSORIES)

    def test_list_show_and_check(self):
        code, out, _ = run("accessories", "list")
        self.assertEqual(code, 0)
        self.assertIn("2 accessories.", out)
        self.assertIn("a-sleeves  DS Matte (red)", out)
        sha = inv_accessories.listed().sha256
        self.assertIn(f"sha {sha}", out)
        code, out, _ = run("accessories", "show", "b-box")
        self.assertEqual(code, 0)
        self.assertIn("held by nothing", out)
        self.assertEqual(run("accessories", "show", "nothing")[0], 1)
        self.assertIn(run("accessories", "check")[0], (0, 1))

    def test_push_dry_run_warns_and_an_unchanged_line_does_not(self):
        self.write("accessories.csv", ACCESSORIES + "s-sleeves,sleeves,home,DS,Matte,blue,100,,,,,,\n")
        sleeved = lambda text: text.replace("- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** s-sleeves\n") \
            .replace("- **Status:** building\n", "- **Status:** built\n- **Sleeves:** s-sleeves\n")
        code, _, err = run("deck", "push", "casual/test", self.file("a.md", sleeved(TEXT)), "--expect",
                           self.sha("casual/test"), "-m", "Sleeve it")
        self.assertEqual(code, 0, err)
        before = self.sha("commander/other")
        code, out, err = run("deck", "push", "commander/other", self.file("b.md", sleeved(OTHER)), "--expect", before,
                             "-m", "Sleeve it", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("Warning: Test uses DS Matte (blue) already.", out)
        self.assertEqual(self.sha("commander/other"), before)
        # Re-pushing the first deck with its Sleeves line unchanged says nothing about sharing.
        code, out, err = run("deck", "push", "casual/test", self.file("c.md", sleeved(TEXT) + "Note.\n"), "--expect",
                             self.sha("casual/test"), "-m", "A note")
        self.assertEqual(code, 0, err)
        self.assertNotIn("Warning:", out)

    def test_push_accepts_sleeves_another_deck_has(self):
        # E8-S20: one design may sleeve several built decks; both keep it, and check says nothing of it.
        self.write("accessories.csv", ACCESSORIES + "s-sleeves,sleeves,home,DS,Matte,blue,100,,,,,,\n")
        # Matt, 2026-10-19: the push giving a second deck those sleeves warns, naming the first.
        warning = "Warning: Test uses DS Matte (blue) already."
        for deck_id, text, warned in (("casual/test", TEXT, False), ("commander/other", OTHER, True)):
            with self.subTest(deck=deck_id):
                new = text.replace("- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** s-sleeves\n") \
                    .replace("- **Status:** building\n", "- **Status:** built\n- **Sleeves:** s-sleeves\n")
                code, out, err = run("deck", "push", deck_id, self.file("kit.md", new), "--expect",
                                     self.sha(deck_id), "-m", "Sleeve it")
                self.assertEqual(code, 0, err)
                self.assertEqual(warning in out, warned, out)
        for deck_id in ("casual/test", "commander/other"):
            self.assertIn("- **Sleeves:** s-sleeves\n", inventory.current().deck(deck_id).text)
        code, out, _ = run("accessories", "show", "s-sleeves")
        self.assertEqual(code, 0)
        self.assertIn("held by Test", out)
        self.assertIn("held by Other", out)
        from decklab.lib import accessories
        with inventory.pinned():
            self.assertFalse([p for p in accessories.check() if "s-sleeves" in p or "Matte (blue)" in p])

    def test_push_gives_a_building_deck_kit_and_refuses_an_idea_kit(self):
        # The real kit.set: a deck being built (commander/other) may hold kit, an idea (casual/test) may not.
        building = OTHER.replace("- **Status:** building\n", "- **Status:** building\n- **Deck box:** b-box\n")
        code, out, err = run("deck", "push", "commander/other", self.file("b.md", building), "--expect",
                             self.sha("commander/other"), "-m", "Box it")
        self.assertEqual(code, 0, err)
        self.assertIn("- **Status:** building\n- **Deck box:** b-box\n", inventory.current().deck("commander/other").text)
        idea = TEXT.replace("- **Status:** idea\n", "- **Status:** idea\n- **Deck box:** b-box\n")
        code, _, err = run("deck", "push", "casual/test", self.file("i.md", idea), "--expect", self.sha(), "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("Only a deck being built or built", err)
        self.assertEqual(self.text(), TEXT.encode("utf-8"))
        # An idea made building with kit in one push: saved building first, then the kit chosen.
        code, _, err = run("deck", "push", "casual/test", self.file("w.md", idea.replace("Status:** idea",
                                                                                          "Status:** building")),
                           "--expect", self.sha(), "-m", "Start building")
        self.assertEqual(code, 0, err)
        self.assertIn("- **Status:** building\n- **Deck box:** b-box\n", inventory.current().deck("casual/test").text)
        # Made an idea keeping the line: refused; with the line removed, it saves.
        text = inventory.current().deck("casual/test").text
        code, _, err = run("deck", "push", "casual/test", self.file("x.md", text.replace("Status:** building",
                                                                                          "Status:** idea")),
                           "--expect", self.sha(), "-m", "Back to an idea")
        self.assertEqual(code, 1)
        code, _, err = run("deck", "push", "casual/test", self.file("y.md", text.replace(
            "Status:** building", "Status:** idea").replace("- **Deck box:** b-box\n", "")),
            "--expect", self.sha(), "-m", "Back to an idea")
        self.assertEqual(code, 0, err)
        self.assertNotIn("Deck box", inventory.current().deck("casual/test").text)

    def test_push_shared_sleeves_warning_names_a_building_holder(self):
        self.write("accessories.csv", ACCESSORIES + "s-sleeves,sleeves,home,DS,Matte,blue,100,,,,,,\n")
        building = OTHER.replace("- **Status:** building\n", "- **Status:** building\n- **Sleeves:** s-sleeves\n")
        code, _, err = run("deck", "push", "commander/other", self.file("b.md", building), "--expect",
                           self.sha("commander/other"), "-m", "Sleeve it")
        self.assertEqual(code, 0, err)
        built = TEXT.replace("- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** s-sleeves\n")
        code, out, err = run("deck", "push", "casual/test", self.file("t.md", built), "--expect", self.sha(),
                             "-m", "Sleeve it")
        self.assertEqual(code, 0, err)
        self.assertIn("Warning: Other uses DS Matte (blue) already.", out)

    def test_new_refuses_kit_on_an_idea(self):
        idea = TEXT.replace("# Test", "# Fresh").replace("- **Status:** idea\n",
                                                         "- **Status:** idea\n- **Deck box:** b-box\n")
        code, _, err = run("deck", "new", "casual", "fresh", "--from", self.file("n.md", idea), "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("not a deck idea", err)
        code, _, err = run("deck", "new", "casual", "fresh", "--from",
                           self.file("m.md", idea.replace("Status:** idea", "Status:** building")), "-m", "x")
        self.assertEqual(code, 0, err)

    def test_add_and_edit_run_the_real_operations(self):
        code, out, err = run("accessories", "add", "--kind", "playmat", "--name", "Mat", "--brand", "UP",
                             "--expect", inv_accessories.listed().sha256[:12], "-m", "Add a mat")
        self.assertEqual(code, 0, err)
        self.assertIn("Added the playmat", out)
        self.assertIn("id: up-mat", out)                       # image put names its picture by it
        row = inv_accessories.listed().rows_by_id["up-mat"]
        self.assertEqual((row["kind"], row["owner"], row["brand"], row["name"], row["quantity"]),
                         ("playmat", "home", "UP", "Mat", 1))
        code, out, err = run("accessories", "edit", "b-box", "--quantity", "3", "--notes", "by the door",
                             "--expect", inv_accessories.listed().sha256, "-m", "More boxes")
        self.assertEqual(code, 0, err)
        row = inv_accessories.listed().rows_by_id["b-box"]
        self.assertEqual((row["quantity"], row["notes"], row["capacity"], row["colour"]), (3, "by the door", 100,
                                                                                          "black"))

    def test_accessories_add_selects_a_personal_collection(self):
        from decklab.lib import profiles
        member = {"id": "user2", "space": "user2"}
        with mock.patch.object(profiles, "read", return_value=[member]):
            sha = inv_accessories.listed().sha256
            code, _, err = run("accessories", "add", "--space", "missing", "--kind", "playmat", "--name", "Mat",
                               "--expect", sha, "-m", "Add a mat")
            self.assertEqual(code, 1)
            self.assertIn("existing collection", err)
            self.assertEqual(inv_accessories.listed().sha256, sha)
            code, _, err = run("accessories", "add", "--space", "user2", "--kind", "playmat", "--name", "Mat",
                               "--expect", sha, "-m", "Add a mat")
            self.assertEqual(code, 0, err)
            self.assertEqual(inv_accessories.listed().rows_by_id["user2-mat"]["owner"], "user2")

    def test_writes_go_to_the_operations(self):
        calls = []

        def fake(kind):
            def op(inv, **params):
                calls.append((kind, params))
                return inv, Summary(f"did {kind}")
            return op
        sha = inv_accessories.listed().sha256
        kinds = ("accessory.add", "accessory.edit", "accessory.remove", "image.put", "image.remove")
        for kind in kinds:
            inventory.unregister(kind)
            register(kind)(fake(kind))
        self.addCleanup(lambda: [(inventory.unregister(k), register(k)(getattr(ops_accessories, f))) for k, f in
                                 zip(kinds, ("add_accessory", "edit_accessory", "remove_accessory", "put_image",
                                             "remove_image"))])
        self.assertEqual(run("accessories", "add", "--kind", "playmat", "--name", "Mat", "--brand", "UP",
                             "--expect", sha[:12], "-m", "Add a mat")[0], 0)
        # Only the columns the operation takes: it makes the id itself.
        self.assertEqual(calls[-1][1]["row"], {"owner": "home", "quantity": 1, "kind": "playmat", "name": "Mat",
                                               "brand": "UP"})
        self.assertIsNone(calls[-1][1]["owners"])
        self.assertEqual(run("accessories", "edit", "b-box", "--quantity", "3", "--expect", sha, "-m", "x")[0], 0)
        self.assertEqual((calls[-1][1]["id"], calls[-1][1]["row"]), ("b-box", {"quantity": 3}))
        self.assertEqual(run("accessories", "remove", "b-box", "--expect", sha, "-m", "x", "--reason", "lost")[0], 0)
        self.assertEqual(calls[-1][0], "accessory.remove")
        png = b"\x89PNG\r\n\x1a\n" + bytes(16)
        picture = self.file("p.png", png)
        self.assertEqual(run("image", "put", "b-box.png", picture, "-m", "x")[0], 0)
        self.assertEqual(calls[-1][1], {"name": "b-box.png", "content": png})
        self.assertEqual(run("image", "remove", "b-box.png", "-m", "x")[0], 1)      # no such picture
        # Refusals before any operation: a stale list, a bad row, a bad picture name.
        count = len(calls)
        self.assertEqual(run("accessories", "edit", "b-box", "--expect", "0" * 12, "-m", "x")[0], 1)
        self.assertEqual(run("accessories", "edit", "b-box", "--quantity", "x", "--expect", sha, "-m", "x")[0], 1)
        self.assertEqual(run("image", "put", "Bad Name.png", picture, "-m", "x")[0], 1)
        # A picture the page wouldn't serve: bytes that aren't its extension's, or over its size limit.
        code, _, err = run("image", "put", "b-box.jpg", picture, "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("isn't a .jpg picture (its bytes are a .png)", err)
        big = self.file("big.png", png + bytes(4 * 1024 * 1024))
        self.assertEqual(run("image", "put", "b-box.png", big, "-m", "x")[0], 1)
        self.assertEqual(len(calls), count)


# Run in a fresh interpreter, which imports only what python -m decklab.db imports: the deck, kit,
# accessory and picture operations must be registered by the commands themselves (this module
# imports ops_decks at the top, so the tests above can't see a command that forgets to).
FRESH = r"""
import sys, tempfile, unittest
from pathlib import Path
from decklab.db import __main__ as cli
from decklab.lib import inventory
from decklab.tests import test_pool as support

class Fresh(support.PoolTestCase):
    def test_writes(self):
        self.assertNotIn("deck.create", inventory.kinds())     # nothing imported ops_decks yet
        self.cards_csv("collection.csv", ("Llanowar Elves", "fdn", "227", "nonfoil", 2))
        temp = Path(tempfile.mkdtemp())
        new = temp / "new.md"
        new.write_text(support.deck_md("Fresh", "idea", "Deck\n2 Llanowar Elves (FDN) 227\n58 Forest\n",
                                       table="| **Total** | | | **0** | | | |\n"), encoding="utf-8")
        self.assertEqual(cli.main(["deck", "new", "casual", "fresh", "--from", str(new), "-m", "x"]), 0)
        self.assertEqual(cli.main(["accessories", "add", "--kind", "playmat", "--name", "Mat", "--expect", "none",
                                   "-m", "x"]), 0)                                  # no list yet
        picture = temp / "mat.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(32))
        self.assertEqual(cli.main(["image", "put", "mat.png", str(picture), "-m", "x"]), 0)
        sha = inventory.current().deck("casual/fresh").sha256
        self.assertEqual(cli.main(["deck", "delete", "casual/fresh", "--expect", sha[:12], "-m", "x",
                                   "--reason", "y"]), 0)

support.setUpModule()
try:
    result = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Fresh))
finally:
    support.tearDownModule()
sys.exit(0 if result.wasSuccessful() else 1)
"""


class FreshInterpreterTests(unittest.TestCase):

    def test_the_write_commands_register_their_operations(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[2]
        done = subprocess.run([sys.executable, "-c", FRESH], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", timeout=300)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


@unittest.skipIf(db_support.unavailable(), db_support.unavailable() or "")
class DeckDatabaseTests(db_support.DbTestCase):
    """The commands on the database backend: revision numbers for --expect, the history and one
    revision's text."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from decklab.db import profiles_sync
        from decklab.tests.test_inventory_contract import FIXTURE_PROFILES
        profiles_sync.sync(listed=FIXTURE_PROFILES, dbname=cls.dbname)

    def setUp(self):
        from decklab.lib.inventory import pg
        from decklab.lib.state import pg as state_pg
        from decklab.tests.test_inventory_contract import CLAUDE, adapt, import_contents
        from decklab.tests.test_inventory_pg_decks import _Db
        db_support.reset(self.dbname, db_support.INVENTORY_TABLES)
        tree = _Db.tree(self)
        inv = adapt(tree.inventory.load())
        pg.write_model(inv, CLAUDE, "Import", contents=import_contents(tree.inventory.root), dbname=self.dbname,
                       decks=True, images={"a-sleeves.jpg": (tree.magic / "accessories/images/a-sleeves.jpg").read_bytes()})
        self.addCleanup(inventory.use(pg.PgInventory(dbname=self.dbname, breaker=state_pg.Breaker())))
        self.temp = Path(tempfile.mkdtemp())

    def test_pull_push_history_and_revision(self):
        out_file = self.temp / "test.md"
        code, out, _ = run("deck", "pull", "casual/test", "-o", out_file)
        self.assertEqual(code, 0)
        self.assertIn("revision 1", out)
        text = out_file.read_text(encoding="utf-8") + "\nA note.\n"
        out_file.write_text(text, encoding="utf-8")         # Windows text mode: CRLF on disk
        code, out, err = run("deck", "push", "casual/test", out_file, "--expect", "1", "-m", "Add a note\n\nBody line.")
        self.assertEqual(code, 0, err)
        self.assertIn("(revision 2)", out)
        self.assertEqual(run("deck", "push", "casual/test", out_file, "--expect", "1", "-m", "again")[0], 1)
        code, out, _ = run("deck", "history", "casual/test")
        self.assertEqual(code, 0)
        self.assertIn("2 revisions", out)
        self.assertIn("saved by claude", out)
        self.assertIn("Body line.", out)
        code, out, _ = run("deck", "revision", "casual/test", 2, "-o", self.temp / "r2.md")
        self.assertEqual(code, 0)
        self.assertEqual((self.temp / "r2.md").read_bytes(), text.replace("\r\n", "\n").encode("utf-8"))
        code, _, _ = run("deck", "delete", "casual/test", "--expect", "2", "-m", "Delete", "--reason", "done")
        self.assertEqual(code, 0)
        code, out, _ = run("deck", "history", "casual/test")
        self.assertIn("deleted by claude", out)
        self.assertEqual(run("deck", "revision", "casual/test", 3)[0], 1)    # a 'D' has no text


if __name__ == "__main__":
    unittest.main()
