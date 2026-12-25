"""Regression tests for shared domain, interop, set-model OOV, image, and public-repo audit edges."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib import card_index, cards, decks
from decklab.lib.decks import decklist
from decklab.lib.interop import deck_export, deck_link_import, manabox
from decklab.lib.scan import image as scan_image
from decklab.lib.stats import commander, formats
from scripts import audit_public_repo
from scripts.set_models.lib import set_dataset_negatives


class InteropAndDeckRulesTests(unittest.TestCase):
    def test_deck_link_import_preserves_ssrf_api_error_400(self):
        with mock.patch.object(deck_link_import, "_download", side_effect=deck_link_import.ApiError(400, "Blocked host")):
            with self.assertRaises(deck_link_import.ApiError) as ctx:
                deck_link_import.fetch("https://moxfield.com/decks/abc123")
            self.assertEqual(ctx.exception.status, 400)

    def test_deck_export_sanitizes_control_chars_and_archidekt_brackets(self):
        sections = {
            "Deck": [
                decks.DeckLine(1, "Sol\nRing\r\n// injected", "lea", "270\n", "nonfoil", "Ramp [Fast]{v1}"),
            ]
        }
        mox = deck_export.export_deck(sections, "moxfield")["content"]
        self.assertNotIn("\n// injected", mox)
        arch = deck_export.export_deck(sections, "archidekt")["content"]
        self.assertNotIn("[Fast]", arch)
        self.assertNotIn("{v1}", arch)

    def test_card_index_printing_entry_propagates_rarity(self):
        entry = card_index._printing_entry(
            {
                "name": "Sol Ring",
                "set": "fdn",
                "collector_number": "107",
                "rarity": "rare",
                "finishes": ["nonfoil", "foil"],
                "prices": {"usd": "1.23"},
                "games": ["paper"],
            }
        )
        self.assertEqual(entry["rarity"], "rare")

    def test_commander_and_brawl_reject_duplicate_single_commander(self):
        cid = {
            "name": "Cid, Timeless Artificer",
            "oracle_id": "oid-cid",
            "type_line": "Legendary Creature — Human Artificer",
            "oracle_text": "A deck can have any number of cards named Cid, Timeless Artificer.",
            "color_identity": ["W", "U"],
            "legalities": {"commander": "legal", "brawl": "legal", "standardbrawl": "legal"},
        }
        island = {
            "name": "Island",
            "oracle_id": "oid-island",
            "type_line": "Basic Land — Island",
            "oracle_text": "",
            "color_identity": [],
            "legalities": {"commander": "legal", "brawl": "legal", "standardbrawl": "legal"},
        }
        lookup = {"Cid, Timeless Artificer": cid, "Island": island}
        sections = {
            "Commander": [decks.DeckLine(2, "Cid, Timeless Artificer")],
            "Deck": [decks.DeckLine(98, "Island")],
            "Sideboard": [],
            "Companion": [],
            "Considering": [],
        }
        with mock.patch.object(cards, "resolve", side_effect=lambda n: n if n in lookup else None), \
                mock.patch.object(cards, "card", side_effect=lambda n: lookup[n]):
            cmd = formats.format_rules(sections, "commander")
            self.assertFalse(cmd["legal"])
            self.assertTrue(any("Cid" in p for p in cmd["problems"]))

            brawl_sections = {**sections, "Deck": [decks.DeckLine(58, "Island")]}
            brawl = formats.format_rules(brawl_sections, "brawl")
            self.assertFalse(brawl["legal"])
            self.assertTrue(any("Cid" in p for p in brawl["problems"]))

    def test_standard_brawl_checks_standardbrawl_legality_for_60_cards(self):
        cmd_card = {
            "name": "Test Legend",
            "oracle_id": "oid-legend",
            "type_line": "Legendary Creature — Wizard",
            "oracle_text": "",
            "color_identity": ["U"],
            "legalities": {"brawl": "legal", "standardbrawl": "legal"},
        }
        old_card = {
            "name": "Old Staple",
            "oracle_id": "oid-old",
            "type_line": "Instant",
            "oracle_text": "Draw a card.",
            "color_identity": ["U"],
            "legalities": {"brawl": "legal", "standardbrawl": "not_legal"},
        }
        island = {
            "name": "Island",
            "oracle_id": "oid-island",
            "type_line": "Basic Land — Island",
            "oracle_text": "",
            "color_identity": [],
            "legalities": {"brawl": "legal", "standardbrawl": "legal"},
        }
        lookup = {"Test Legend": cmd_card, "Old Staple": old_card, "Island": island}
        sections = {
            "Commander": [decks.DeckLine(1, "Test Legend")],
            "Deck": [decks.DeckLine(1, "Old Staple"), decks.DeckLine(58, "Island")],
            "Sideboard": [],
            "Companion": [],
            "Considering": [],
        }
        with mock.patch.object(cards, "resolve", side_effect=lambda n: n if n in lookup else None), \
                mock.patch.object(cards, "card", side_effect=lambda n: lookup[n]):
            res = formats.format_rules(sections, "brawl")
        self.assertFalse(res["legal"])
        self.assertTrue(any("Standard Brawl" in p for p in res["problems"]))

    def test_decklist_inline_comment_preserves_commander_section(self):
        text = "Commander\n// foil copy\n1 Sol Ring\n\n// CREATURES\n1 Llanowar Elves\n"
        parsed = decklist.parse_decklist(text)
        self.assertEqual([l.name for l in parsed["Commander"]], ["Sol Ring"])
        self.assertEqual([l.name for l in parsed["Deck"]], ["Llanowar Elves"])

    def test_manabox_ignores_generic_id_column_for_scryfall_id(self):
        csv_text = "Name,Quantity,ID\nSol Ring,1,00000000-0000-0000-0000-000000000001\n"
        parsed = manabox.parse_manabox_csv(csv_text)
        self.assertEqual(parsed["total_copies"], 1)
        self.assertEqual(parsed["items"][0]["scryfall_id"], "")


class ScanAndAuditEdgeTests(unittest.TestCase):
    def test_set_dataset_negatives_uses_unsupported_unfamiliar_ink_label(self):
        src = Path(set_dataset_negatives.__file__).read_text(encoding="utf-8")
        self.assertIn('"unsupported-unfamiliar-ink"', src)
        self.assertNotIn('"unfamiliar-ink"', src)

    def test_webp_size_rejects_truncated_vp8x_header(self):
        truncated_vp8x = b"RIFF\x18\x00\x00\x00WEBPVP8X" + b"\x00" * 10
        self.assertIsNone(scan_image._webp_size(truncated_vp8x))

    def test_audit_public_repo_catches_utf16_latin1_lowercase_age_and_yaml_config(self):
        with tempfile.TemporaryDirectory(prefix="decklab-audit-") as tmp:
            root = Path(tmp)
            # Lowercase age private key in UTF-16 BOM file (built dynamically so repo audit stays clean)
            fake_age = "age-" + "secret-key-1" + "q" * 55
            (root / "secret.txt").write_bytes(fake_age.encode("utf-16"))
            # Latin-1 encoded email
            (root / "notes.txt").write_bytes("café user@personal-domain.example".encode("latin-1"))
            # YAML config with sensitive key
            (root / "config.yaml").write_text("cf_account_id: 0123456789abcdef0123456789abcdef\n", encoding="utf-8")
            # .env file
            (root / ".env.local").write_text("MY_TOKEN=abc\n", encoding="utf-8")
            self.assertTrue(audit_public_repo.is_config_file(".env.local"))
            self.assertTrue(audit_public_repo.is_config_file("config.yaml"))

            findings, _ = audit_public_repo.audit(
                root=root,
                config_file=root / "nonexistent.json",
                names=["secret.txt", "notes.txt", "config.yaml", ".env.local"],
            )
            self.assertTrue(any(f[0] == "secret.txt" for f in findings), findings)
            self.assertTrue(any(f[0] == "config.yaml" for f in findings), findings)


if __name__ == "__main__":
    unittest.main()
