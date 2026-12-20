"""Tests for MTG ecosystem import/export interop (zero-DB companion & core).

Covers Moxfield/Archidekt URL import upgrades, broadened decklist text parsing,
lossless ManaBox CSV round-tripping, multi-format deck exports, multi-deck
missing-card deduplication, vendor buy carts, and zero-psycopg isolation.
"""
import csv
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import unquote

from decklab.lib import cards, decks
from decklab.lib.decks import DeckLine
from decklab.lib.forge import lists as forge_lists
from decklab.lib.interop import deck_link_import as links
from decklab.lib.interop.deck_link_import import ApiError
from decklab.lib.interop import (
    BUY_CART_VENDORS,
    EXPORT_FORMATS,
    MANABOX_COLUMNS,
    compute_missing,
    export_buy_cart,
    export_deck,
    export_manabox_csv,
    parse_manabox_csv,
)


MOXFIELD_URL = "https://moxfield.com/decks/CompanionDemo_1"
ARCHIDEKT_URL = "https://www.archidekt.com/decks/98765/companion-demo"


def _moxfield_payload(visibility="public"):
    def row(name, set_code, cn, qty=1, **extra):
        return {"quantity": qty, "card": {"name": name, "set": set_code, "cn": cn}, **extra}

    return {
        "name": "Elves Unlisted Demo",
        "format": "commanderPrecons",
        "visibility": visibility,
        "boards": {
            "commanders": {"cards": {"cmd": row("Lathril, Blade of the Elves", "khm", "221", finish="foil")}},
            "mainboard": {"cards": {"ring": row("Sol Ring", "cmm", "410")}},
            "sideboard": {"cards": {"neg": row("Negate", "fdn", "47")}},
            "maybeboard": {"cards": {"mb1": row("Elvish Mystic", "cmm", "648", finish="etched")}},
        },
        "authorTags": {"ring": ["Ramp"], "mb1": ["Mana"]},
    }


def _archidekt_payload(private=False, unlisted=False):
    def row(name, set_code, cn, cats, modifier="Normal"):
        return {
            "quantity": 1,
            "categories": cats,
            "modifier": modifier,
            "companion": False,
            "card": {
                "oracleCard": {"name": name},
                "edition": {"editioncode": set_code},
                "collectorNumber": cn,
            },
        }

    return {
        "name": "Archidekt Elves",
        "deckFormat": 3,
        "private": private,
        "unlisted": unlisted,
        "categories": [
            {"name": "Commander", "isPremier": True, "includedInDeck": True},
            {"name": "Ramp", "isPremier": False, "includedInDeck": True},
            {"name": "Sideboard", "isPremier": False, "includedInDeck": False},
            {"name": "Maybeboard", "isPremier": False, "includedInDeck": False},
        ],
        "cards": [
            row("Lathril, Blade of the Elves", "khm", "221", ["Commander"]),
            row("Sol Ring", "cmm", "410", ["Ramp"]),
            row("Negate", "fdn", "47", ["Sideboard"]),
            row("Llanowar Elves", "fdn", "227", ["Maybeboard", "Ramp"], "Foil"),
        ],
    }


class ZeroDbIsolationTests(unittest.TestCase):
    def test_interop_and_decklist_import_without_psycopg(self):
        code = (
            "import sys; sys.modules['psycopg'] = None; sys.modules['psycopg_binary'] = None; "
            "import decklab.lib.interop, decklab.lib.interop.manabox, decklab.lib.interop.deck_export, "
            "decklab.lib.interop.buy_carts, decklab.lib.decks.decklist, decklab.lib.interop.deck_link_import; "
            "print('zero-db-ok')"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "zero-db-ok")


class DeckLinkImportTests(unittest.TestCase):
    def test_http_403_cloudflare_vs_404_private(self):
        endpoint = "https://api2.moxfield.com/v3/decks/all/CompanionDemo_1"
        with mock.patch.object(links, "build_opener") as make_opener:
            opener = make_opener.return_value
            opener.open.side_effect = HTTPError(
                endpoint, 403, "Forbidden", {"Server": "cloudflare", "CF-Ray": "abc123"}, io.BytesIO(b"<html>cf</html>")
            )
            with self.assertRaises(ApiError) as caught:
                links._download(endpoint)
            self.assertEqual(caught.exception.status, 502)
            self.assertIn("Moxfield blocked the automated request (HTTP 403)", caught.exception.message)
            self.assertIn("Export the deck as text", caught.exception.message)

            # Plain 403 without Cloudflare headers still guides the user to text export.
            opener.open.side_effect = HTTPError(endpoint, 403, "Forbidden", {}, io.BytesIO())
            with self.assertRaises(ApiError) as plain_403:
                links._download(endpoint)
            self.assertEqual(plain_403.exception.status, 502)
            self.assertIn("HTTP 403", plain_403.exception.message)

            # JSON private-deck 403 maps cleanly to 404 private.
            opener.open.side_effect = HTTPError(
                endpoint,
                403,
                "Forbidden",
                {"Content-Type": "application/json"},
                io.BytesIO(b'{"error": "deck is private"}'),
            )
            with self.assertRaises(ApiError) as priv_403:
                links._download(endpoint)
            self.assertEqual(priv_403.exception.status, 404)

            # 404 stays private/missing.
            opener.open.side_effect = HTTPError(endpoint, 404, "Not Found", {}, io.BytesIO())
            with self.assertRaises(ApiError) as not_found:
                links._download(endpoint)
            self.assertEqual(not_found.exception.status, 404)

    def test_moxfield_allows_unlisted_rejects_private_and_extracts_metadata(self):
        with mock.patch.object(links, "_download", return_value=_moxfield_payload("unlisted")):
            result = links.fetch(MOXFIELD_URL)
            text, notes = result
            details = links.fetch_details(MOXFIELD_URL)
        self.assertEqual(result["title"], "Elves Unlisted Demo")
        self.assertEqual(result["format"], "commander")
        self.assertEqual(result["considering"], ["1 Elvish Mystic (CMM) 648 *E* #Mana"])
        self.assertEqual(details["text"], text)
        self.assertEqual(details["notes"], notes)
        self.assertEqual(details["title"], "Elves Unlisted Demo")
        self.assertEqual(details["format"], "commander")
        self.assertEqual(details["considering"], ["1 Elvish Mystic (CMM) 648 *E* #Mana"])
        self.assertTrue(any("Extra boards" in note for note in notes))
        sections = decks.parse_decklist(text)
        self.assertEqual(list(sections), ["Commander", "Deck", "Sideboard"])

        with mock.patch.object(links, "_download", return_value=_moxfield_payload("private")), \
                self.assertRaises(ApiError) as caught:
            links.fetch(MOXFIELD_URL)
        self.assertEqual(caught.exception.status, 404)

    def test_archidekt_extracts_title_format_and_maybeboard_into_considering(self):
        with mock.patch.object(links, "_download", return_value=_archidekt_payload()):
            details = links.fetch_details(ARCHIDEKT_URL)
        self.assertEqual(details["title"], "Archidekt Elves")
        self.assertEqual(details["format"], "commander")
        self.assertEqual(details["considering"], ["1 Llanowar Elves (FDN) 227 *F* #Ramp"])
        self.assertIn("Commander\n1 Lathril, Blade of the Elves (KHM) 221", details["text"])
        self.assertNotIn("Llanowar Elves", details["text"])


class BroadenedDecklistParserTests(unittest.TestCase):
    def test_sb_prefix_and_section_aliases(self):
        text = (
            "About\nName Modern Burn\n\n"
            "Mainboard\n"
            "4 Lightning Bolt (2X2) 117\n"
            "20 Mountain\n"
            "SB: 2 Smash to Smithereens (ORI) 163\n"
            "SB:1 Rest in Peace\n"
        )
        sections = decks.parse_decklist(text)
        self.assertEqual(list(sections), ["Deck", "Sideboard"])
        self.assertEqual(len(sections["Deck"]), 2)
        self.assertEqual(
            [(l.quantity, l.name, l.set, l.number) for l in sections["Sideboard"]],
            [(2, "Smash to Smithereens", "ori", "163"), (1, "Rest in Peace", None, None)],
        )

        for header in ("Mainboard", "Main Deck:", "Main", "// MAINBOARD (60)", "// COMMANDER"):
            self.assertIsNotNone(decks.section_header(header), header)

        # ManaBox // comment group headers with blank lines parse cleanly.
        manabox_text = (
            "// COMMANDER\n1 Lathril, Blade of the Elves (KHM) 221\n\n"
            "// CREATURES\n4 Llanowar Elves (FDN) 227\n\n"
            "// LANDS\n20 Forest\n\n"
            "// SIDEBOARD\n1 Negate (FDN) 47\n"
        )
        mb_sections = decks.parse_decklist(manabox_text)
        self.assertEqual(list(mb_sections), ["Commander", "Deck", "Sideboard"])
        self.assertEqual(len(mb_sections["Deck"]), 2)

    def test_maybeboard_and_considering_opt_in(self):
        text = "Main Deck\n4 Opt\n\nMaybeboard\n1 Sol Ring\n\nConsidering:\n2 Forest\n"
        sections = decks.parse_decklist(text, include_considering=True)
        self.assertEqual(list(sections), ["Deck", "Considering"])
        self.assertEqual([l.name for l in sections["Considering"]], ["Sol Ring", "Forest"])
        # Strict default still rejects bare Maybeboard when include_considering is False.
        with self.assertRaises(decks.DecklistError):
            decks.parse_decklist("Deck\n4 Opt\nMaybeboard\n")

    def test_archidekt_brackets_modifiers_and_caret_tags(self):
        lines = [
            ("1x Sol Ring (cmm) 410 [Ramp]", ("Sol Ring", "cmm", "410", "nonfoil", "Ramp")),
            ("1x Sol Ring (cmm) 410 [Ramp]{top}", ("Sol Ring", "cmm", "410", "nonfoil", "Ramp")),
            ("1x Sol Ring (cmm) 410 [Ramp] *F* ^Have,#37d67a^", ("Sol Ring", "cmm", "410", "foil", "Ramp")),
            ("1x Sol Ring (cmm) 410 *E* [Ramp,Artifact] ^Favorite^", ("Sol Ring", "cmm", "410", "etched", "Ramp")),
            ("1x Sol Ring (cmm) 410 [Too:Long:Invalid:" + "x" * 30 + "]", ("Sol Ring", "cmm", "410", "nonfoil", None)),
        ]
        for raw, expected in lines:
            parsed = decks.parse_line(raw)
            self.assertEqual((parsed.name, parsed.set, parsed.number, parsed.finish, parsed.category), expected, raw)

        block = (
            "1x Lathril, Blade of the Elves (khm) 221 [Commander{top}] *F* ^Have,#37d67a^\n"
            "1x Sol Ring (cmm) 410 [Ramp] *F*\n"
            "1x Negate (fdn) 47 [Sideboard]\n"
            "1x Elvish Mystic (cmm) 648 [Maybeboard,Mana]\n"
        )
        parsed = decks.parse_decklist(block, include_considering=True)
        self.assertEqual(list(parsed), ["Commander", "Deck", "Sideboard", "Considering"])
        self.assertEqual(parsed["Commander"][0].finish, "foil")
        self.assertIsNone(parsed["Commander"][0].category)
        self.assertEqual(parsed["Deck"][0].category, "Ramp")
        self.assertEqual(parsed["Sideboard"][0].name, "Negate")
        self.assertEqual((parsed["Considering"][0].name, parsed["Considering"][0].category), ("Elvish Mystic", "Mana"))

    def test_blank_line_mtgo_sideboard_inference_and_safety(self):
        # 60 main + blank line + 5 sideboard -> inferred as Sideboard.
        mtgo = "4 Lightning Bolt\n56 Mountain\n\n3 Smash to Smithereens\n2 Searing Blood\n"
        sections = decks.parse_decklist(mtgo)
        self.assertEqual(decks.card_count(sections), 60)
        self.assertEqual([(l.quantity, l.name) for l in sections["Sideboard"]],
                         [(3, "Smash to Smithereens"), (2, "Searing Blood")])

        # Too few maindeck cards (<40) still fails cleanly.
        with self.assertRaises(decks.DecklistError):
            decks.parse_decklist("4 Opt\n\n2 Negate\n")

        # Trailing block >15 cards still fails cleanly.
        with self.assertRaises(decks.DecklistError):
            decks.parse_decklist("60 Mountain\n\n16 Forest\n")

        # Two blank-separated blocks after maindeck still fails cleanly.
        with self.assertRaises(decks.DecklistError):
            decks.parse_decklist("60 Mountain\n\n2 Opt\n\n2 Negate\n")


class ManaBoxCsvTests(unittest.TestCase):
    def test_lossless_round_trip_finishes_conditions_and_ids(self):
        items = [
            {
                "name": "Lathril, Blade of the Elves",
                "set_code": "khm",
                "set_name": "Kaldheim",
                "collector_number": "221",
                "finish": "foil",
                "rarity": "mythic",
                "quantity": 1,
                "manabox_id": "65432",
                "scryfall_id": "547888c3-a9a6-4413-b29a-6bcd8a9279bf",
                "purchase_price": "",
                "misprint": False,
                "altered": True,
                "condition": "LP",
                "language": "English",
                "purchase_price_currency": "",
            },
            {
                "name": "Sol Ring",
                "set_code": "cmm",
                "set_name": "Commander Masters",
                "collector_number": "410",
                "finish": "nonfoil",
                "rarity": "uncommon",
                "quantity": 3,
                "scryfall_id": "4624c005-8a5c-4f2b-87a7-000000000001",
                "condition": "NM",
                "language": "en",
            },
            {
                "name": "Elvish Mystic",
                "set_code": "cmm",
                "set_name": "Commander Masters",
                "collector_number": "648",
                "finish": "etched",
                "rarity": "common",
                "quantity": 2,
                "misprint": True,
                "condition": "HP",
                "language": "Japanese",
            },
        ]
        csv_text = export_manabox_csv(items, lookup={})
        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual(tuple(rows[0]), MANABOX_COLUMNS)
        self.assertEqual(rows[1][0], "Lathril, Blade of the Elves")
        self.assertEqual(rows[1][1], "KHM")
        self.assertEqual(rows[1][4], "foil")
        self.assertEqual(rows[1][11], "true")
        self.assertEqual(rows[1][12], "light_played")
        self.assertEqual(rows[1][13], "en")
        self.assertEqual(rows[2][4], "normal")
        self.assertEqual(rows[2][12], "near_mint")
        self.assertEqual(rows[3][4], "etched")
        self.assertEqual(rows[3][10], "true")
        self.assertEqual(rows[3][12], "played")
        self.assertEqual(rows[3][13], "ja")

        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError("no index")):
            parsed = parse_manabox_csv(csv_text, lookup={})
        self.assertEqual(parsed["total_copies"], 6)
        self.assertEqual(parsed["unique_cards"], 3)
        self.assertEqual(parsed["by_name"]["sol ring"], 3)
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual(export_manabox_csv(parsed["items"], lookup={}), csv_text)

    def test_enrichment_from_printing_lookup_and_v4_tolerance(self):
        v5_lookup = {
            ("fdn", "227"): {"name": "Llanowar Elves", "set_name": "Foundations", "id": "uuid-fdn-227", "rarity": "common"},
            ("cmm", "410"): {"name": "Sol Ring", "set_name": "Commander Masters"},  # v4: no id/rarity
        }
        csv_text = export_manabox_csv(
            [
                {"set_code": "fdn", "collector_number": "227", "quantity": 4, "condition": "M"},
                {"set_code": "cmm", "collector_number": "410", "quantity": 1, "condition": "DMG"},
            ],
            lookup=v5_lookup,
        )
        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual((rows[1][0], rows[1][2], rows[1][8], rows[1][12]), ("Llanowar Elves", "Foundations", "uuid-fdn-227", "mint"))
        self.assertEqual((rows[2][0], rows[2][2], rows[2][8], rows[2][12]), ("Sol Ring", "Commander Masters", "", "poor"))
        extra = export_manabox_csv(
            [
                {"name": "Opt", "set_code": "fdn", "collector_number": "512", "condition": "excellent"},
                {"name": "Opt", "set_code": "fdn", "collector_number": "512", "condition": "good"},
            ],
            lookup={},
        )
        extra_rows = list(csv.reader(io.StringIO(extra)))
        self.assertEqual((extra_rows[1][12], extra_rows[2][12]), ("excellent", "good"))

    def test_cp1252_bom_sep_directives_binders_and_other_vendor_csvs(self):
        # UTF-8 BOM + sep=; + ManaBox Binder columns + duplicate rows.
        manabox_binder = (
            "\ufeffsep=;\r\n"
            "Binder Name;Binder Type;Name;Set code;Set name;Collector number;Foil;Rarity;Quantity;"
            "ManaBox ID;Scryfall ID;Purchase price;Misprint;Altered;Condition;Language;Purchase price currency\r\n"
            "Trade Binder;binder;Sol Ring;CMM;Commander Masters;410;normal;uncommon;2;;uuid-1;;false;false;near_mint;en;\r\n"
            "Deck Box;deck;Sol Ring;FDN;Foundations;286;foil;uncommon;1;;uuid-2;;false;false;near_mint;en;\r\n"
        ).encode("utf-8")
        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError):
            parsed = parse_manabox_csv(manabox_binder, lookup={})
        self.assertEqual(parsed["total_copies"], 3)
        self.assertEqual(parsed["unique_cards"], 1)
        self.assertEqual(parsed["by_name"]["sol ring"], 3)
        self.assertEqual(parsed["items"][0]["binder_name"], "Trade Binder")
        self.assertEqual(parsed["items"][1]["binder_type"], "deck")

        # Excel cp1252 bytes with accented character & curly apostrophe.
        cp1252_csv = (
            "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity\r\n"
            "Lim-D\u00fbl\u2019s Vault,ALL,Alliances,114,normal,uncommon,1\r\n"
        ).encode("cp1252")
        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError):
            cp_parsed = parse_manabox_csv(cp1252_csv, lookup={})
        self.assertEqual(cp_parsed["items"][0]["name"], "Lim-Dûl’s Vault")
        self.assertEqual(cp_parsed["by_name"]["lim-dul's vault"], 1)

        # Moxfield, Archidekt, and Dragon Shield CSV fallback layouts.
        moxfield_csv = "Count,Name,Edition,Condition,Language,Foil,Collector Number\n2,Lightning Bolt,2x2,Near Mint,English,foil,117\n"
        archidekt_csv = "Quantity,Name,Finish,Condition,Edition Code,Collector Number\n3,Opt,Etched,LP,FDN,512\n"
        dragonshield_csv = "Folder Name,Quantity,Card Name,Set Code,Card Number,Printing,Condition\nMain,4,Forest,FDN,291,Normal,NearMint\n"
        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError):
            mox = parse_manabox_csv(moxfield_csv, lookup={})
            arc = parse_manabox_csv(archidekt_csv, lookup={})
            ds = parse_manabox_csv(dragonshield_csv, lookup={})
        self.assertEqual((mox["items"][0]["name"], mox["items"][0]["finish"], mox["total_copies"]), ("Lightning Bolt", "foil", 2))
        self.assertEqual((arc["items"][0]["name"], arc["items"][0]["finish"], arc["items"][0]["condition"]), ("Opt", "etched", "light_played"))
        self.assertEqual((ds["items"][0]["name"], ds["items"][0]["folder_name"], ds["total_copies"]), ("Forest", "Main", 4))

    def test_resolution_precedence_scryfall_id_then_printing_then_name(self):
        csv_text = (
            "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,Scryfall ID\n"
            "Wrong Typo,ZZZ,,999,normal,rare,1,uuid-exact\n"
            "Other Typo,FDN,,227,normal,common,2,\n"
            "fire,XXX,,0,normal,uncommon,1,\n"
        )
        by_id = mock.Mock(return_value=("cmm", "410", {"name": "Sol Ring", "set_name": "Commander Masters"}))
        printing = mock.Mock(side_effect=lambda s, n: (
            {"name": "Llanowar Elves", "set_name": "Foundations", "id": "uuid-fdn-227"}
            if (s, n) == ("fdn", "227") else None
        ))
        resolve = mock.Mock(side_effect=lambda n: "Fire // Ice" if n.lower() == "fire" else "Forest")
        with mock.patch.object(cards, "by_scryfall_id", by_id, create=True), \
                mock.patch.object(cards, "printing", printing), \
                mock.patch.object(cards, "resolve", resolve):
            parsed = parse_manabox_csv(csv_text)
        self.assertEqual([i["name"] for i in parsed["items"]], ["Sol Ring", "Llanowar Elves", "Fire // Ice"])
        self.assertEqual((parsed["items"][0]["set_code"], parsed["items"][0]["collector_number"]), ("cmm", "410"))
        self.assertEqual(parsed["items"][1]["scryfall_id"], "uuid-fdn-227")


    def test_invalid_rows_and_empty_csv(self):
        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError):
            empty = parse_manabox_csv("", lookup={})
            bad = parse_manabox_csv(
                "Name,Set code,Collector number,Quantity\n"
                "Sol Ring,CMM,410,0\n"
                ",FDN,227,2\n"
                "Opt,FDN,512,3\n",
                lookup={},
            )
        self.assertEqual((empty["items"], empty["total_copies"], empty["unique_cards"]), ([], 0, 0))
        self.assertEqual(len(bad["items"]), 1)
        self.assertEqual(bad["total_copies"], 3)
        self.assertEqual(len(bad["warnings"]), 2)
        with self.assertRaises(ValueError):
            export_manabox_csv([{"name": "Opt", "quantity": 0}], lookup={})
        # Also accepts DeckLine dataclass items directly.
        from_lines = export_manabox_csv([DeckLine(2, "Opt", "fdn", "512", "foil")], lookup={})
        self.assertIn("Opt,FDN,,512,foil,,2,", from_lines)


class MultiFormatDeckExportTests(unittest.TestCase):
    def setUp(self):
        self.sections = {
            "Commander": [DeckLine(1, "Lathril, Blade of the Elves", "khm", "221", "foil")],
            "Deck": [
                DeckLine(1, "Sol Ring", "cmm", "410", "foil", "Ramp"),
                DeckLine(1, "Elvish Mystic", "cmm", "648", "etched", "Ramp"),
                DeckLine(2, "Murderous Rider // Swift End", "eld", "97", "nonfoil", "Removal"),
                DeckLine(2, "Llanowar Elves", "fdn", "227", "nonfoil"),
                DeckLine(1, "Llanowar Elves", "cmm", "294", "foil"),
            ],
            "Sideboard": [DeckLine(1, "Negate", "fdn", "47", "nonfoil", "Answers")],
            "Considering": [DeckLine(1, "Forest", "fdn", "291", "nonfoil")],
        }

    def test_all_five_export_formats_and_round_trips(self):
        self.assertEqual(EXPORT_FORMATS, ("manabox", "moxfield", "archidekt", "arena", "forge"))

        # ManaBox
        mb = export_deck(self.sections, "manabox", title="Lathril Elves")
        self.assertEqual((mb["filename"], mb["mime"]), ("lathril-elves-manabox.txt", "text/plain; charset=utf-8"))
        self.assertIn("// COMMANDER\n1 Lathril, Blade of the Elves (KHM) 221 *F*", mb["content"])
        self.assertIn("// SIDEBOARD\n1 Negate (FDN) 47", mb["content"])
        mb_back = decks.parse_decklist(mb["content"], include_considering=True)
        self.assertEqual(len(mb_back["Commander"]), 1)
        self.assertEqual(len(mb_back["Deck"]), 5)
        self.assertEqual(len(mb_back["Sideboard"]), 1)

        # Moxfield
        mox = export_deck(self.sections, "moxfield", title="Lathril Elves")
        self.assertIn("COMMANDER:\n1 Lathril, Blade of the Elves (KHM) 221 *F*", mox["content"])
        self.assertIn("1 Sol Ring (CMM) 410 *F* #Ramp", mox["content"])
        self.assertIn("SIDEBOARD:\n1 Negate (FDN) 47 #Answers", mox["content"])
        mox_back = decks.parse_decklist(mox["content"], include_considering=True)
        self.assertEqual(mox_back["Deck"][0].category, "Ramp")
        self.assertEqual(mox_back["Sideboard"][0].name, "Negate")

        # Archidekt
        arc = export_deck(self.sections, "archidekt", title="Lathril Elves")
        self.assertIn("1x Lathril, Blade of the Elves (khm) 221 [Commander{top}] *F*", arc["content"])
        self.assertIn("1x Sol Ring (cmm) 410 [Ramp] *F*", arc["content"])
        self.assertIn("1x Elvish Mystic (cmm) 648 [Ramp] *E*", arc["content"])
        self.assertIn("1x Negate (fdn) 47 [Sideboard,Answers]", arc["content"])
        arc_back = decks.parse_decklist(arc["content"], include_considering=True)
        self.assertEqual(arc_back["Commander"][0].name, "Lathril, Blade of the Elves")
        self.assertEqual((arc_back["Deck"][0].finish, arc_back["Deck"][0].category), ("foil", "Ramp"))
        self.assertEqual(arc_back["Sideboard"][0].name, "Negate")

        # Arena: strictly NO *F*, NO *E*, NO #Category, NO Considering!
        arena = export_deck(self.sections, "arena", title="Lathril Elves")
        self.assertIn("Commander\n1 Lathril, Blade of the Elves (KHM) 221\n", arena["content"])
        self.assertIn("Deck\n1 Sol Ring (CMM) 410\n", arena["content"])
        self.assertIn("Sideboard\n1 Negate (FDN) 47\n", arena["content"])
        for forbidden in ("*F*", "*E*", "#Ramp", "#Answers", "Considering", "Maybeboard"):
            self.assertNotIn(forbidden, arena["content"])

        # Forge .dck: valid metadata + sections + front-face split + merged duplicates.
        dck = export_deck(self.sections, "forge", title="Lathril Elves")
        self.assertEqual(dck["filename"], "lathril-elves.dck")
        self.assertIn("[metadata]\nName=Lathril Elves\n", dck["content"])
        self.assertIn("[Commander]\n1 Lathril, Blade of the Elves\n", dck["content"])
        self.assertIn("2 Murderous Rider\n", dck["content"])
        self.assertIn("3 Llanowar Elves\n", dck["content"])
        self.assertIn("[Sideboard]\n1 Negate\n", dck["content"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / dck["filename"]
            path.write_text(dck["content"], encoding="utf-8")
            entry = forge_lists.entry_from_dck(path)
        self.assertEqual(entry["kind"], "commander")
        self.assertEqual(entry["title"], "Lathril Elves")
        self.assertEqual(entry["card_count"], 8)

    def test_unknown_export_format_raises_and_dict_rows_supported(self):
        dict_sections = {
            "Deck": [{"qty": 4, "name": "Lightning Bolt", "set_code": "2x2", "collector_number": "117", "finish": "foil"}],
        }
        arena = export_deck(dict_sections, "arena", title="Burn")
        self.assertEqual(arena["content"], "Deck\n4 Lightning Bolt (2X2) 117\n")
        self.assertNotIn("*F*", arena["content"])
        with self.assertRaises(ValueError):
            export_deck(self.sections, "cockatrice")


class BuyCartsAndDeduplicationTests(unittest.TestCase):
    def test_multi_deck_deduplication_basics_and_prices(self):
        deck_a = {
            "Commander": [DeckLine(1, "Lathril, Blade of the Elves", "khm", "221")],
            "Deck": [
                DeckLine(1, "Sol Ring", "cmm", "410"),
                DeckLine(4, "Llanowar Elves", "fdn", "227"),
                DeckLine(10, "Forest"),
            ],
        }
        deck_b = {
            "Deck": [
                DeckLine(1, "Sol Ring"),
                DeckLine(2, "Llanowar Elves"),
                DeckLine(1, "Lightning Bolt", "2x2", "117"),
            ],
        }
        collection = {"sol ring": 1, "Llanowar Elves": 4, "forest": 5}

        price_usd = {
            "Lathril, Blade of the Elves": (2.50, "khm", "221", "nonfoil"),
            "Sol Ring": (1.25, "cmm", "410", "nonfoil"),
            "Llanowar Elves": (0.20, "fdn", "227", "nonfoil"),
            "Lightning Bolt": (0.50, "2x2", "117", "nonfoil"),
            "Forest": (0.10, "fdn", "291", "nonfoil"),
        }
        printings_eur = {
            "Lathril, Blade of the Elves": [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "expansion", "eur": 2.00}],
            "Sol Ring": [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "masters", "eur": 1.00}],
            "Llanowar Elves": [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "core", "eur": 0.15}],
            "Lightning Bolt": [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "masters", "eur": 0.40}],
            "Forest": [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "core", "eur": 0.05}],
        }

        with mock.patch.object(cards, "resolve", side_effect=lambda n: n), \
                mock.patch.object(cards, "cheapest_usd", side_effect=lambda n: price_usd.get(n)), \
                mock.patch.object(cards, "printings", side_effect=lambda n: printings_eur.get(n, [])):
            res = compute_missing([("deck-a", deck_a), ("deck-b", deck_b)], collection)
            no_basics = compute_missing([("deck-a", deck_a), ("deck-b", deck_b)], collection, ignore_basics=True)

        by_name = {row["name"]: row for row in res["missing"]}
        self.assertEqual(set(by_name), {"Forest", "Lathril, Blade of the Elves", "Lightning Bolt", "Llanowar Elves", "Sol Ring"})
        # Sol Ring needed in both decks (2), 1 owned -> 1 short.
        self.assertEqual((by_name["Sol Ring"]["needed"], by_name["Sol Ring"]["owned"], by_name["Sol Ring"]["short"]), (2, 1, 1))
        self.assertEqual(by_name["Sol Ring"]["decks"], ["deck-a", "deck-b"])
        # Llanowar Elves needed 6, owned 4 -> 2 short.
        self.assertEqual((by_name["Llanowar Elves"]["needed"], by_name["Llanowar Elves"]["short"]), (6, 2))
        self.assertEqual(res["total_missing_copies"], 1 + 1 + 1 + 2 + 5)
        self.assertEqual(res["est_total_usd"], round(2.50 + 0.50 + 1.25 + 2 * 0.20 + 5 * 0.10, 2))
        self.assertEqual(res["est_total_eur"], round(2.00 + 0.40 + 1.00 + 2 * 0.15 + 5 * 0.05, 2))

        self.assertNotIn("Forest", {row["name"] for row in no_basics["missing"]})
        self.assertEqual(no_basics["total_missing_copies"], 5)

    def test_buy_cart_vendors_and_tcgplayer_url_cap(self):
        self.assertEqual(BUY_CART_VENDORS, ("tcgplayer", "cardmarket", "cardkingdom", "text"))
        items = [
            {"name": "Sol Ring", "short": 1, "set": "cmm", "collector_number": "410"},
            {"name": "Lightning Bolt", "short": 2, "set": "2x2", "collector_number": None},
            {"name": "Opt", "short": 4, "set": None, "collector_number": None},
        ]

        tcg = export_buy_cart(items, "tcgplayer")
        self.assertEqual(tcg["content"], "1 Sol Ring [CMM] 410\n2 Lightning Bolt [2X2]\n4 Opt\n")
        self.assertTrue(tcg["url"].startswith("https://www.tcgplayer.com/massentry?c="))
        self.assertIn("||", tcg["url"])
        self.assertIn("1 Sol Ring [CMM] 410||2 Lightning Bolt [2X2]||4 Opt", unquote(tcg["url"]))
        self.assertFalse(tcg["url_truncated"])

        mkm = export_buy_cart(items, "cardmarket")
        self.assertEqual(mkm["content"], "1 Sol Ring (CMM)\n2 Lightning Bolt (2X2)\n4 Opt\n")
        self.assertEqual(mkm["url"], "https://www.cardmarket.com/en/Magic/Wants")

        ck = export_buy_cart(items, "cardkingdom")
        self.assertEqual(ck["content"], "1 Sol Ring\n2 Lightning Bolt\n4 Opt\n")
        self.assertEqual(ck["url"], "https://www.cardkingdom.com/builder")

        txt = export_buy_cart(items, "text")
        self.assertEqual(txt["content"], "1 Sol Ring\n2 Lightning Bolt\n4 Opt\n")
        self.assertIsNone(txt["url"])

        # Huge buy list caps TCGplayer URL length safely on whole-entry boundaries.
        huge = [{"name": f"Very Long Example Card Name Number {i:03d}", "short": 1, "set": "fdn", "collector_number": str(i)}
                for i in range(1, 150)]
        tcg_huge = export_buy_cart(huge, "tcgplayer")
        self.assertTrue(tcg_huge["url_truncated"])
        self.assertLessEqual(len(tcg_huge["url"]), 2000)
        self.assertEqual(len(tcg_huge["content"].splitlines()), 149)

        with self.assertRaises(ValueError):
            export_buy_cart(items, "unknown-shop")

    def test_single_deck_unloaded_index_and_v4_fallback(self):
        single = {"Deck": [DeckLine(2, "Sol Ring", "cmm", "410")]}
        with mock.patch.object(cards, "resolve", side_effect=FileNotFoundError):
            unloaded = compute_missing(single, {"sol ring": 1})
        self.assertEqual(unloaded["total_missing_copies"], 1)
        self.assertIsNone(unloaded["missing"][0]["est_usd"])
        self.assertIsNone(unloaded["missing"][0]["est_eur"])
        self.assertEqual((unloaded["est_total_usd"], unloaded["est_total_eur"]), (0.0, 0.0))

        # v4 index: USD available, EUR absent -> est_eur is None without erroring.
        v4_printings = [{"digital": False, "games": ["paper"], "oversized": False, "set_type": "masters", "usd": 1.50}]
        with mock.patch.object(cards, "resolve", return_value="Sol Ring"), \
                mock.patch.object(cards, "cheapest_usd", return_value=(1.50, "cmm", "410", "nonfoil")), \
                mock.patch.object(cards, "printings", return_value=v4_printings):
            v4 = compute_missing(single)
        self.assertEqual(v4["missing"][0]["est_usd"], 1.50)
        self.assertIsNone(v4["missing"][0]["est_eur"])
        self.assertEqual(v4["est_total_usd"], 3.0)
        self.assertEqual(v4["est_total_eur"], 0.0)
        # export_buy_cart also accepts the full compute_missing() dict directly.
        cart = export_buy_cart(v4, "cardmarket")
        self.assertEqual(cart["content"], "2 Sol Ring (CMM)\n")


if __name__ == "__main__":
    unittest.main()
