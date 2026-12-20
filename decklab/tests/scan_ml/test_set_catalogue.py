"""The paper set catalogue accounts for both sources and records visible evidence."""
import unittest

from scripts.set_models.set_catalogue import build_registry
from scripts.set_models.lib.set_catalogue_codes import footer_info


AS_OF = "2026-12-08"


def set_row(code, kind="expansion", **fields):
    return {"object": "set", "code": code, "name": f"Set {code}", "set_type": kind,
            "released_at": "2020-01-01", "digital": False, "card_count": 1,
            "icon_svg_uri": f"https://svgs.scryfall.io/sets/{code}.svg", **fields}


def card_row(code, number="1", **fields):
    return {"object": "card", "set": code, "set_name": f"Set {code}", "set_type": "expansion",
            "name": f"Fixture {number}", "collector_number": number, "lang": "en",
            "released_at": "2020-01-01", "games": ["paper"], "digital": False,
            "layout": "normal", "frame": "2015", **fields}


class SetCatalogueTests(unittest.TestCase):
    def test_observed_footer_belongs_to_the_exact_paper_printing_in_its_printed_language(self):
        printings = [card_row("pjj", str(i), set_type="promo", promo=True, id=f"id-{i}", oracle_id=f"oracle-{i}")
                     for i in range(6)]
        def observed(i, word, **fields):
            return {"set": "pjj", "number": str(i), "oracle_id": f"oracle-{i}", "visible_code": word, **fields}
        printings[3]["lang"] = "fr"
        printings[5]["games"] = ["arena"]
        observations = {"id-0": observed(0, "PRM"), "id-1": observed(1, "J21"),
                        "id-2": observed(2, "FDN", oracle_id="different"), "id-3": observed(3, "DTK"),
                        "id-4": observed(4, "M15", number="32"), "id-5": observed(5, "SIR")}
        data = build_registry([set_row("pjj", "promo")], printings, as_of=AS_OF, footer_evidence=observations)
        footer = data["sets"]["pjj"]["footer"]
        self.assertEqual(footer["printing_families"], {"0": ["prm"], "1": ["j21"], "3": ["dtk"]})
        self.assertEqual(footer["general_families"], [])
        self.assertEqual(footer["families"], ["dtk", "j21", "prm"])
        self.assertEqual(footer["status"], "conditional")
        self.assertFalse(footer["can_be_absent"])

    def test_union_of_released_paper_sets_includes_empty_and_bulk_only_entries(self):
        api = [set_row("fdn", "core"), set_row("emp", card_count=0),
               set_row("dig", digital=True), set_row("mix", digital=True)]
        cards = [card_row("fdn", "12", set_type="core"), card_row("fdn", "13", set_type="core"),
                 card_row("dig", games=["mtgo"], digital=True), card_row("mix"),
                 card_row("blk"), card_row("net", games=["arena"], digital=True)]
        registry = build_registry(iter(api), iter(cards), as_of=AS_OF)
        entries = registry["sets"]
        self.assertEqual(set(entries), {"fdn", "emp", "blk", "mix"})
        self.assertEqual(entries["emp"]["paper_printings"], 0)
        self.assertEqual(entries["fdn"]["paper_printings"], 2)
        self.assertEqual(entries["blk"]["name"], "Set blk")
        for code, row in entries.items():
            with self.subTest(code=code):
                self.assertEqual(row["code"], code)
                self.assertTrue(row["symbol"]["status"])
                self.assertIsInstance(row["symbol"]["families"], list)

    def test_release_cutoff_applies_to_both_sources_and_includes_the_cutoff_day(self):
        api = [set_row("now", released_at=AS_OF), set_row("nxt", released_at="2026-12-09")]
        cards = [card_row("fut", released_at="2027-01-01"),
                 card_row("now", "1", released_at=AS_OF, frame="1997"),
                 card_row("now", "2", released_at="2027-01-01"),
                 card_row("now", "3", released_at=AS_OF, digital=True)]
        released = build_registry(api, cards, as_of=AS_OF)["sets"]
        with_future = build_registry(api, cards, as_of=AS_OF, include_future=True)["sets"]
        self.assertEqual(set(released), {"now"})
        self.assertEqual(set(with_future), {"now", "nxt", "fut"})
        self.assertEqual(released["now"]["paper_printings"], 1)
        self.assertEqual(released["now"]["footer"]["families"], [])
        self.assertEqual(with_future["now"]["paper_printings"], 2)
        self.assertEqual(with_future["now"]["footer"]["families"], ["now"])

    def test_distinguishes_visible_symbol_from_catalogue_icon_and_parent(self):
        api = [set_row("lea", "core"), set_row("5ed", "core"), set_row("fdn", "core"),
               set_row("pxx", "promo", parent_set_code="fdn")]
        cards = [card_row("lea", set_type="core", frame="1993"),
                 card_row("5ed", set_type="core", frame="1993"),
                 card_row("5ed", "2", set_type="core", frame="1993", lang="zhs"),
                 card_row("fdn", set_type="core"), card_row("pxx", set_type="promo", promo=True)]
        entries = build_registry(api, cards, as_of=AS_OF)["sets"]
        self.assertEqual(entries["lea"]["symbol"]["families"], [])
        self.assertEqual(entries["5ed"]["symbol"]["families"], ["5ed"])
        self.assertIn("fdn", entries["fdn"]["symbol"]["families"])
        self.assertEqual(entries["pxx"]["parent"], "fdn")
        self.assertNotIn("fdn", entries["pxx"]["symbol"]["families"])
        self.assertNotEqual(entries["5ed"]["symbol"]["status"], entries["fdn"]["symbol"]["status"])


class FooterDispositionTests(unittest.TestCase):
    def test_visible_own_code_requires_layout_or_verified_example(self):
        modern = {"paper_printings": 2, "modern_normal": 1, "frames": {"2015": 2}}
        fdn = footer_info(set_row("fdn", "core"), modern, None)
        self.assertEqual(fdn["families"], ["fdn"])
        self.assertFalse(fdn["can_be_absent"])
        unknown = footer_info(set_row("abc", "promo"), modern, None)
        self.assertEqual(unknown["families"], [])
        self.assertFalse(unknown["can_be_absent"])
        self.assertEqual(footer_info(set_row("spg", "masterpiece"), {}, None)["families"], ["spg"])
        self.assertEqual(footer_info(set_row("mp2", "masterpiece"), {}, None)["families"], ["mps"])

    def test_parent_requires_a_matching_promo_or_conventional_token(self):
        parent = set_row("mid")
        promo = set_row("pmid", "promo", parent_set_code="mid")
        token = set_row("tmid", "token", parent_set_code="mid")
        self.assertEqual(footer_info(promo, {}, parent)["families"], [])
        self.assertEqual(footer_info(promo, {"matching_parent_promos": 1}, parent)["families"], ["mid"])
        self.assertEqual(footer_info(token, {"modern_token": 1}, parent)["families"], ["mid"])
        self.assertEqual(footer_info(set_row("special", "token"), {"modern_token": 1}, parent)["families"], [])

    def test_old_conventional_edition_with_numbers_does_not_gain_a_set_word(self):
        old = set_row("ons", released_at="2002-10-07")
        cue = footer_info(old, {"paper_printings": 2, "frames": {"1997": 2}}, None)
        self.assertEqual(cue["status"], "unmarked")
        self.assertEqual(cue["families"], [])
