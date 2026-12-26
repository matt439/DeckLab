"""Price, exchange-rate, image-cache, and bulk-update tests for decklab.lib.cards.

Split out of decklab.tests.shared.test_cards (which owns FixtureIndex and core lookup tests).
"""
import gzip
import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from decklab.lib import card_index, cards, cards_sync
from decklab.lib.config import USER_AGENT
from decklab.tests.shared.test_cards import (
    BULK_DATES, CARDS_FILE, FIXTURES, LLANOWAR, TAGS_FILE, TOKENS_FILE, FixtureIndex,
)

class TestPrices(FixtureIndex):
    def test_cheapest_skips_digital_memorabilia_and_foil_only(self):
        # pdmu 1★ is foil only at US$0.03: a non-foil price always wins.
        self.assertEqual(cards.cheapest_usd("Llanowar Elves"), (0.20, "m19", "314", "nonfoil"))

    def test_foil_or_etched_price_when_there_is_no_non_foil_one(self):
        self.assertEqual(cards.cheapest_usd("Abaddon the Despoiler"), (0.42, "40k", "319", "etched"))
        with mock.patch.object(cards, "usd_to_aud", return_value=(2.0, "2026-09-28")):
            price = cards.price_aud("Abaddon the Despoiler")
        self.assertEqual((price.aud, price.finish), (0.84, "etched"))
        self.assertEqual(price.label(), "~A$0.84 est. (US$0.42 etched, 40K 319, Scryfall 2026-09-28; "
                                        "1 USD = 2.0 AUD, ECB 2026-09-28)")

    def test_no_usd_price(self):
        self.assertIsNone(cards.cheapest_usd("Black Lotus"))    # only the CED printing has one
        self.assertIsNone(cards.cheapest_usd("Oracle of the Alpha"))
        with mock.patch.object(cards, "usd_to_aud") as rate:
            self.assertIsNone(cards.price_aud("Black Lotus"))
            rate.assert_not_called()

    def test_a_price_reads_the_currency_once(self):
        # E11-S53: the rate and the Price's label come from one read of the setting.
        reads = iter(["AUD"])
        rates = {"AUD": (2.0, "2026-09-28"), "EUR": (0.5, "2026-09-28")}
        with mock.patch.object(cards.currency, "code", side_effect=lambda *a: next(reads, "EUR")), \
                mock.patch.object(cards, "usd_to_aud", side_effect=lambda code=None: rates[code or "EUR"]):
            price = cards.price_aud("Llanowar Elves")
        self.assertEqual((price.currency, price.rate, price.aud), ("AUD", 2.0, 0.4))
        given = cards.price_aud_printing("m19", "314", rate=(0.5, "2026-09-28"), code="EUR")
        self.assertEqual((given.currency, given.rate), ("EUR", 0.5))

    def test_price_aud(self):
        with mock.patch.object(cards, "usd_to_aud", return_value=(1.4237, "2026-09-28")):
            price = cards.price_aud("llanowar elves")
        self.assertEqual(price.name, "Llanowar Elves")
        self.assertEqual(price.aud, 0.28)
        self.assertEqual((price.usd, price.rate, price.rate_date), (0.20, 1.4237, "2026-09-28"))
        self.assertEqual((price.set, price.collector_number, price.price_date, price.finish),
                         ("m19", "314", "2026-09-28", "nonfoil"))
        # AGENTS.md: every AUD figure shows it's an estimate, the rate and its date, and the price date.
        self.assertEqual(price.label(), "~A$0.28 est. (US$0.20, M19 314, Scryfall 2026-09-28; "
                                        "1 USD = 1.4237 AUD, ECB 2026-09-28)")

    def test_unknown_card(self):
        with self.assertRaises(KeyError):
            cards.cheapest_usd("Not A Card")


class TestExchangeRate(unittest.TestCase):
    RESPONSE = {"amount": 1.0, "base": "USD", "date": "2026-09-28", "rates": {"AUD": 1.4237}}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.fx_file = self.tmp / "fx.json"
        for patcher in (mock.patch.object(cards, "FX_FILE", self.fx_file),
                        mock.patch.object(cards, "_fx", None),
                        mock.patch.object(cards, "_fx_tried_on", None),
                        mock.patch.object(cards, "_fx_tried_at", None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write_cache(self, rate, fetched_on):
        cards._write_json(self.fx_file, {"rate": rate, "date": "2026-09-20", "fetched_on": fetched_on})

    def test_fetches_at_most_once_a_day(self):
        with mock.patch.object(cards, "_get_json", return_value=self.RESPONSE) as get:
            self.assertEqual(cards.usd_to_aud(), (1.4237, "2026-09-28"))
            self.assertEqual(cards.usd_to_aud(), (1.4237, "2026-09-28"))
        self.assertEqual(get.call_count, 1)
        self.assertEqual(cards._read_json(self.fx_file, {})["fetched_on"], date.today().isoformat())

    def test_old_cache_is_refreshed(self):
        self.write_cache(1.40, (date.today() - timedelta(days=1)).isoformat())
        with mock.patch.object(cards, "_get_json", return_value=self.RESPONSE):
            self.assertEqual(cards.usd_to_aud(), (1.4237, "2026-09-28"))

    def test_offline_uses_cached_rate(self):
        self.write_cache(1.40, (date.today() - timedelta(days=3)).isoformat())
        with mock.patch.object(cards, "_get_json", side_effect=OSError("offline")) as get:
            self.assertEqual(cards.usd_to_aud(), (1.40, "2026-09-20"))
            self.assertEqual(cards.usd_to_aud(), (1.40, "2026-09-20"))
        self.assertEqual(get.call_count, 1)      # doesn't retry every call while offline

    def test_offline_without_cache_raises(self):
        with mock.patch.object(cards, "_get_json", side_effect=OSError("offline")):
            with self.assertRaises(RuntimeError):
                cards.usd_to_aud()

    def test_without_a_cache_it_tries_again_after_a_short_gap(self):
        # The server can start before the network is up: that mustn't leave it
        # without prices for the rest of the day.
        get = mock.Mock(side_effect=[OSError("offline"), http.client.IncompleteRead(b"{"), self.RESPONSE])
        with mock.patch.object(cards, "_get_json", get):
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    cards.usd_to_aud()
            self.assertEqual(get.call_count, 1)              # not again straight away
            cards._fx_tried_at -= cards.FX_RETRY_GAP + 1
            with self.assertRaises(RuntimeError):            # a cut-off response is just another failure
                cards.usd_to_aud()
            cards._fx_tried_at -= cards.FX_RETRY_GAP + 1
            self.assertEqual(cards.usd_to_aud(), (1.4237, "2026-09-28"))
        self.assertEqual(get.call_count, 3)


class TestSearch(FixtureIndex):
    def test_prefix_matches_come_first(self):
        # a prefix, then a later word starting with it, then any other match
        self.assertEqual(cards.search_names("elv"),
                         ["Elvish Mystic", "Llanowar Elves", "Delver of Secrets // Insectile Aberration"])
        found = cards.search_names("l")
        self.assertEqual(found[:2], ["Lim-Dûl's Vault", "Llanowar Elves"])
        self.assertIn("Black Lotus", found[2:])

    def test_matches_later_faces(self):
        self.assertEqual(cards.search_names("ice"), ["Fire // Ice"])

    def test_typed_words_start_the_names_words_in_order(self):
        self.assertEqual(cards.search_names("llan elv"), ["Llanowar Elves"])
        self.assertEqual(cards.search_names("delver secr"), ["Delver of Secrets // Insectile Aberration"])
        self.assertEqual(cards.search_names("fire/ice"), ["Fire // Ice"])          # one slash for the two faces
        self.assertEqual(cards.search_names("lim duls"), ["Lim-Dûl's Vault"])      # apostrophes dropped
        self.assertEqual(cards.search_names("elv llan"), [])                       # in order only
        self.assertEqual(cards.search_names("lan elv"), [])                        # word starts, not middles
        self.assertEqual(cards.search_names("oracle alph"), [])                    # digital only
        self.assertEqual(cards.search_names("oracle alph", paper_only=False), ["Oracle of the Alpha"])
        # After names containing the text at a word start, before names containing it mid-word.
        self.assertEqual(cards.search_names("elv"),
                         ["Elvish Mystic", "Llanowar Elves", "Delver of Secrets // Insectile Aberration"])

    def test_limit(self):
        self.assertEqual(len(cards.search_names("l", 2)), 2)

    def test_loose_matching(self):
        self.assertEqual(cards.search_names("LIM-DUL"), ["Lim-Dûl's Vault"])

    def test_digital_only_cards_are_skipped_by_default(self):
        self.assertEqual(cards.search_names("oracle of"), [])
        self.assertEqual(cards.search_names("oracle of", paper_only=False), ["Oracle of the Alpha"])

    def test_empty_text(self):
        self.assertEqual(cards.search_names("   "), [])

    def test_close_names_for_a_misspelling(self):
        self.assertEqual(cards.close_names("Llanowar Elfs")[0], "Llanowar Elves")
        self.assertEqual(cards.close_names("delver of secret"), ["Delver of Secrets // Insectile Aberration"])
        self.assertEqual(cards.close_names("black lotsu"), ["Black Lotus"])        # front faces and full names
        self.assertEqual(cards.close_names("zzzzqqq"), [])
        self.assertEqual(cards.close_names("oracle of the alpah"), [])             # digital only
        self.assertEqual(len(cards.close_names("l", 2)), 2)


class TestImages(FixtureIndex):
    def setUp(self):
        self.images = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.images, True)
        self.urls = []

        def fake_download(url, dest, accept="*/*"):
            self.urls.append(url)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"jpeg")
            return 4

        for patcher in (mock.patch.object(cards, "IMAGES_DIR", self.images),
                        mock.patch.object(cards, "_download", side_effect=fake_download)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_downloads_once(self):
        path = cards.image_path("FDN", "227", "small")
        self.assertEqual(path, self.images / "small" / "fdn" / "227.jpg")
        self.assertTrue(path.exists())
        self.assertEqual(cards.image_path("fdn", "227", "small"), path)
        self.assertEqual(len(self.urls), 1)
        self.assertIn("/small/", self.urls[0])

    def test_double_faced_card_uses_front_face(self):
        cards.image_path("isd", "51")
        self.assertIn("/normal/front/", self.urls[0])

    def test_two_requests_for_a_new_image_download_it_once(self):
        # Two phones opening the same deck: the second waits for the first
        # download instead of replacing a file that's being sent (WinError 5).
        def slow_download(url, dest, accept="*/*"):
            self.urls.append(url)
            time.sleep(0.2)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"jpeg")

        results = []
        with mock.patch.object(cards, "_download", side_effect=slow_download):
            threads = [threading.Thread(target=lambda: results.append(cards.image_path("m19", "314")))
                       for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(self.urls), 1)
        self.assertEqual(results, [self.images / "normal" / "m19" / "314.jpg"] * 2)

    def test_awkward_path_parts_are_made_safe(self):
        star = cards.image_path("pdmu", "1★")
        self.assertEqual(star.name, "1_2605.jpg")
        conflux = cards.image_path("con", "1")      # CON is a reserved device name on Windows
        self.assertEqual(conflux.parent.name, "con_")
        for path in (star, conflux):
            path.resolve().relative_to(self.images.resolve())

    def test_the_cache_is_capped(self):
        # Requests for every printing can't fill the disk: past the cap, the images used
        # least recently go, never the one just asked for.
        def download(url, dest, accept="*/*"):
            self.urls.append(url)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"x" * 400)
        with mock.patch.object(cards, "_download", side_effect=download), \
                mock.patch.object(cards, "IMAGE_CACHE_MAX", 1000), \
                mock.patch.dict(cards._image_bytes, clear=True):
            first = cards.image_path("fdn", "227", "small")
            os.utime(first, (time.time() - 100, time.time() - 100))     # used longest ago
            second = cards.image_path("m19", "314", "small")
            self.assertTrue(first.exists() and second.exists())         # 800 bytes: under the cap
            third = cards.image_path("isd", "51", "small")              # 1,200: over it
            self.assertFalse(first.exists())
            self.assertTrue(second.exists() and third.exists())
            self.assertEqual(cards._image_bytes[self.images], 800)
            # A deleted image is downloaded again when it's next asked for.
            self.assertEqual(cards.image_path("fdn", "227", "small"), first)
            self.assertTrue(first.exists())
        self.assertEqual(len(self.urls), 4)

    def test_an_image_used_again_is_marked_as_used(self):
        path = cards.image_path("fdn", "227", "small")
        old = time.time() - 3 * 24 * 60 * 60
        os.utime(path, (old, old))
        cards.image_path("fdn", "227", "small")
        self.assertGreater(path.stat().st_mtime, old + 60)
        self.assertEqual(len(self.urls), 1)

    def test_large_and_art_crop_come_from_the_normal_url(self):
        # Sizes the index doesn't store: the normal URL with its folder swapped, each cached in its own
        # folder, downloaded once like the others.
        large = cards.image_path("fdn", "227", "large")
        art = cards.image_path("fdn", "227", "art_crop")
        self.assertEqual(large, self.images / "large" / "fdn" / "227.jpg")
        self.assertEqual(art, self.images / "art_crop" / "fdn" / "227.jpg")
        normal = cards.printing("fdn", "227")["image_normal"]
        self.assertEqual(self.urls, [normal.replace("/normal/", "/large/"), normal.replace("/normal/", "/art_crop/")])
        cards.image_path("fdn", "227", "art_crop")
        self.assertEqual(len(self.urls), 2)
        # A double-faced card's back: from the stored normal back.
        cards.image_path("isd", "51", "large-back")
        self.assertIn("/large/back/", self.urls[-1])
        # A printing with no normal picture has none of these either.
        self.assertIsNone(cards.image_source({"image_normal": None}, "art_crop"))
        self.assertIsNone(cards.image_source({"image_normal": "https://example.com/x.jpg"}, "large"))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            cards.image_path("fdn", "227", "huge")
        with self.assertRaises(KeyError):
            cards.image_path("..", "227")
        with self.assertRaises(KeyError):
            cards.image_path("fdn", "../../227")
        self.assertEqual(self.urls, [])

    def test_safe_part(self):
        self.assertEqual(cards._safe_part("ELD-97"), "ELD-97")
        self.assertEqual(cards._safe_part("../x"), "_2e_2e_2fx")
        self.assertEqual(cards._safe_part("a\\b"), "a_5cb")
        self.assertEqual(cards._safe_part("a_b"), "a_5fb")
        self.assertEqual(cards._safe_part("COM1"), "COM1_")


class TestUpdateOffline(unittest.TestCase):
    """update() with fresh local bulk files: builds the index once, never touches the network."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for kind, source in (("default_cards", CARDS_FILE), ("oracle_tags", TAGS_FILE)):
            with gzip.open(self.tmp / f"{kind}.jsonl.gz", "wb") as out:
                out.write(source.read_bytes())
        now = card_index._now().isoformat(timespec="seconds")
        cards._write_json(self.tmp / "bulk.json", {
            kind: {"updated_at": BULK_DATES[kind], "uri": "fixture", "downloaded_at": now}
            for kind in cards.BULK_TYPES})
        for patcher in (mock.patch.object(cards, "SCRYFALL_DIR", self.tmp),
                        mock.patch.object(cards, "INDEX_FILE", self.tmp / "index.json.gz"),
                        mock.patch.object(cards, "BULK_META_FILE", self.tmp / "bulk.json"),
                        mock.patch.object(cards, "_get_json", side_effect=AssertionError("no network")),
                        mock.patch.object(cards, "_download", side_effect=AssertionError("no network")),
                        # The combo list is decklab.lib.combos' (test_combos); never the PC's here.
                        mock.patch.object(cards, "_update_combos"),
                        mock.patch.object(cards, "_update_official_lists"),
                        mock.patch.object(cards, "_index", None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_builds_then_skips(self):
        log = []
        self.assertTrue(cards.update(log=log.append))
        self.assertTrue((self.tmp / "index.json.gz").exists())
        self.assertEqual(cards.card("Llanowar Elves")["oracle_id"], LLANOWAR)
        self.assertFalse(cards.update(log=log.append))
        self.assertIn("up to date", log[-1])

    def test_the_combo_list_is_a_step_of_every_update(self):
        cards.update(log=lambda *a: None)
        cards.update(force=False, log=lambda *a: None)      # the index is fresh: still a step
        self.assertEqual(cards._update_combos.call_count, 2)

    def test_an_existing_index_gains_scanner_printing_fields_on_the_next_update(self):
        cards.update(log=lambda *_: None)
        path = self.tmp / "bulk.json"
        for field in ("illustration_ids", "printing_languages", "datestamped_prereleases"):
            with self.subTest(field=field):
                meta = cards._read_json(path, {})
                del meta["index"][field]
                cards._write_json(path, meta)
                self.assertTrue(cards.update(log=lambda *_: None))
                self.assertFalse(cards.update(log=lambda *_: None))
        self.assertEqual(card_index._printing_entry({"name": "Forest", "lang": "zhs"})["lang"], "zhs")
        for tags, stamped in ((["prerelease", "datestamped"], True), (["promopack"], False), (["prerelease"], False)):
            promo = card_index._printing_entry({"name": "Forest", "promo": True, "promo_types": tags})
            self.assertEqual(bool(promo.get("datestamped_prerelease")), stamped)
        p = card_index._printing_entry({"name": "Front // Back", "card_faces": [
            {"illustration_id": "front-art", "image_uris": {"normal": "front.jpg"}},
            {"illustration_id": "back-art", "image_uris": {"normal": "back.jpg"}}]})
        self.assertEqual((p["illustration_id"], p["illustration_id_back"]), ("front-art", "back-art"))
        split = card_index._printing_entry({"name": "Left // Right", "card_faces": [
            {"illustration_id": "left-art"}, {"illustration_id": "right-art"}]})
        self.assertEqual((split["illustration_id"], split["illustration_id_front_alt"]), ("left-art", "right-art"))
        self.assertIsNone(split["illustration_id_back"])

    def test_the_combo_and_official_steps_come_after_the_index(self):
        # Their downloads never hold up the index; the index is written before either starts.
        seen = []
        cards._update_combos.side_effect = lambda *a: seen.append(("combos", (self.tmp / "index.json.gz").exists()))
        cards._update_official_lists.side_effect = lambda *a: seen.append(("official", bool(seen)))
        self.assertTrue(cards.update(log=lambda *a: None))
        self.assertEqual(seen, [("combos", True), ("official", True)])
        seen.clear()
        self.assertFalse(cards.update(log=lambda *a: None))     # up to date: both steps still run
        self.assertEqual([step for step, _ in seen], ["combos", "official"])

    def test_the_combo_steps_still_run_when_the_index_fails(self):
        with mock.patch.object(cards, "build_index", side_effect=ValueError("bad bulk file")):
            with self.assertRaises(ValueError):
                cards.update(force=False, log=lambda *a: None)
        self.assertEqual((cards._update_combos.call_count, cards._update_official_lists.call_count), (1, 1))

    def test_the_official_lists_check_is_a_step_of_every_update(self):
        cards.update(log=lambda *a: None)
        cards.update(log=lambda *a: None)       # the index is fresh: still a step (it's once a day)
        self.assertEqual([c.args for c in cards._update_official_lists.call_args_list],
                         [(False, mock.ANY), (False, mock.ANY)])

    def test_week_old_file_is_stale(self):
        meta = cards._read_json(self.tmp / "bulk.json", {})
        self.assertFalse(cards._is_stale("default_cards", meta))
        meta["default_cards"]["downloaded_at"] = (card_index._now() - timedelta(days=8)).isoformat()
        self.assertTrue(cards._is_stale("default_cards", meta))
        (self.tmp / "oracle_tags.jsonl.gz").unlink()
        self.assertTrue(cards._is_stale("oracle_tags", meta))

    def test_a_damaged_index_is_rebuilt_even_when_its_stamp_matches(self):
        # A damaged gzip stream raises zlib.error; the daily update must repair it rather
        # than say "up to date" for ever.
        self.assertTrue(cards.update(log=lambda *a: None))
        index = self.tmp / "index.json.gz"
        damaged = bytearray(index.read_bytes())
        for i in range(20, 84):
            damaged[i] ^= 0xFF
        index.write_bytes(bytes(damaged))
        cards._index = None
        with self.assertRaises(cards.INDEX_ERRORS):
            cards.info()
        log = []
        self.assertTrue(cards.update(log=log.append))
        self.assertTrue(any("can't be read" in line for line in log), log)
        self.assertEqual(cards.card("Llanowar Elves")["oracle_id"], LLANOWAR)

    def test_a_new_index_format_is_rebuilt_from_the_local_files(self):
        self.assertTrue(cards.update(log=lambda *a: None))
        meta = cards._read_json(self.tmp / "bulk.json", {})
        meta["index"]["version"] = cards.INDEX_VERSION - 1       # built by older code
        cards._write_json(self.tmp / "bulk.json", meta)
        self.assertTrue(cards.update(log=lambda *a: None))
        self.assertEqual(cards._read_json(self.tmp / "bulk.json", {})["index"]["version"], cards.INDEX_VERSION)
        self.assertEqual(cards.info()["tokens"], 1)         # format 4: the token table (ttsr 12)

    def test_an_index_in_an_older_format_is_refused(self):
        index = cards.build_index(CARDS_FILE, TAGS_FILE, BULK_DATES, log=lambda *a: None)
        index["version"] = cards.MIN_INDEX_VERSION - 1
        cards.write_index(index, self.tmp / "old.json.gz")
        with self.assertRaisesRegex(RuntimeError, "older index format"):
            cards.load(self.tmp / "old.json.gz")


class TestUpdateNetwork(unittest.TestCase):
    """update() when the week-old bulk files are due a refresh and Scryfall
    can't be reached, sends a cut-off response, or the download fails."""

    NEWER = "2026-10-05T21:00:00.000+00:00"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for kind, source in (("default_cards", CARDS_FILE), ("oracle_tags", TAGS_FILE)):
            with gzip.open(self.tmp / f"{kind}.jsonl.gz", "wb") as out:
                out.write(source.read_bytes())
        week_ago = (card_index._now() - timedelta(days=8)).isoformat(timespec="seconds")
        self.meta = {kind: {"updated_at": BULK_DATES[kind], "uri": "fixture", "downloaded_at": week_ago}
                     for kind in cards.BULK_TYPES}
        cards._write_json(self.tmp / "bulk.json", self.meta)
        self.log = []
        for patcher in (mock.patch.object(cards, "SCRYFALL_DIR", self.tmp),
                        mock.patch.object(cards, "INDEX_FILE", self.tmp / "index.json.gz"),
                        mock.patch.object(cards, "BULK_META_FILE", self.tmp / "bulk.json"),
                        mock.patch.object(cards, "_update_combos"),
                        mock.patch.object(cards, "_update_official_lists"),
                        mock.patch.object(cards, "_index", None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def listing(self, updated_at):
        return {"data": [{"type": kind, "updated_at": updated_at,
                          "jsonl_download_uri": f"https://example.invalid/{kind}.jsonl.gz"}
                         for kind in cards.BULK_TYPES]}

    def update(self, get_json, download=None):
        download = download or mock.Mock(side_effect=AssertionError("no download expected"))
        with mock.patch.object(cards, "_get_json", get_json), mock.patch.object(cards, "_download", download):
            return cards.update(log=self.log.append)

    def assert_local_files_kept(self):
        for kind, source in (("default_cards", CARDS_FILE), ("oracle_tags", TAGS_FILE)):
            with gzip.open(self.tmp / f"{kind}.jsonl.gz", "rb") as f:
                self.assertEqual(f.read(), source.read_bytes())
        self.assertEqual([p.name for p in self.tmp.glob("*.part")], [])

    def test_offline_keeps_the_local_files_and_builds_the_index(self):
        failures = [urllib.error.URLError("offline"), http.client.IncompleteRead(b'{"data": [', 5000),
                    ValueError("not JSON")]
        for error in failures:
            with self.subTest(error=type(error).__name__):
                (self.tmp / "index.json.gz").unlink(missing_ok=True)
                self.assertTrue(self.update(mock.Mock(side_effect=error)))
                self.assertIn("keeping the local bulk files", "\n".join(self.log))
                self.assert_local_files_kept()
                self.assertEqual(cards.card("Llanowar Elves")["oracle_id"], LLANOWAR)

    def test_a_failed_download_keeps_the_old_file(self):
        download = mock.Mock(side_effect=OSError("got 1959 bytes, expected 3919"))
        self.assertTrue(self.update(mock.Mock(return_value=self.listing(self.NEWER)), download))
        self.assertEqual(download.call_count, 2)
        self.assertEqual(sum("download failed" in line for line in self.log), 2)
        self.assert_local_files_kept()
        meta = cards._read_json(self.tmp / "bulk.json", {})
        self.assertEqual(meta["default_cards"]["updated_at"], BULK_DATES["default_cards"])  # tried again next time
        self.assertEqual(cards.card("Llanowar Elves")["oracle_id"], LLANOWAR)
        # With the index in place, a second failed refresh is harmless.
        self.assertFalse(self.update(mock.Mock(return_value=self.listing(self.NEWER)), download))

    def test_one_file_downloads_and_the_other_fails(self):
        def download(url, dest, accept="*/*"):
            if "oracle_tags" in url:
                raise http.client.IncompleteRead(b"", 100)
            shutil.copy(self.tmp / "default_cards.jsonl.gz", self.tmp / "copy.gz")
            (self.tmp / "copy.gz").replace(dest)
            return 1
        self.assertTrue(self.update(mock.Mock(return_value=self.listing(self.NEWER)), download))
        meta = cards._read_json(self.tmp / "bulk.json", {})
        self.assertEqual((meta["default_cards"]["updated_at"], meta["oracle_tags"]["updated_at"]),
                         (self.NEWER, BULK_DATES["oracle_tags"]))

    def test_unchanged_on_scryfall_restarts_the_clock(self):
        listing = {"data": [{"type": kind, "updated_at": BULK_DATES[kind], "jsonl_download_uri": "x"}
                            for kind in cards.BULK_TYPES]}
        self.update(mock.Mock(return_value=listing))
        meta = cards._read_json(self.tmp / "bulk.json", {})
        self.assertFalse(cards._is_stale("default_cards", meta))

    def test_no_local_data_and_offline_is_a_clear_error(self):
        for kind in cards.BULK_TYPES:
            (self.tmp / f"{kind}.jsonl.gz").unlink()
        offline = mock.Mock(side_effect=urllib.error.URLError("[WinError 10061] refused"))
        with self.assertRaisesRegex(RuntimeError, "no local copy yet.*python -m decklab.lib.cards update"):
            self.update(offline)
        stdout, stderr = io.TextIOWrapper(io.BytesIO()), io.StringIO()
        with mock.patch.object(cards, "_get_json", offline), \
                mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            self.assertEqual(cards.main(["update"]), 1)
            self.assertEqual(cards.main(["show", "Llanowar Elves"]), 1)
        self.assertIn("Couldn't download Scryfall's card data (https://api.scryfall.com/bulk-data)",
                      stderr.getvalue())
        self.assertIn("No card index at", stderr.getvalue())

    def test_a_download_with_no_local_file_to_fall_back_on_is_an_error(self):
        (self.tmp / "oracle_tags.jsonl.gz").unlink()

        def download(url, dest, accept="*/*"):
            if "oracle_tags" in url:
                raise OSError("cut off")
            return 1
        with self.assertRaisesRegex(RuntimeError, "oracle_tags.jsonl.gz.*no local copy yet"):
            self.update(mock.Mock(return_value=self.listing(self.NEWER)), download)


class FakeResponse(io.BytesIO):
    def __init__(self, data, length):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)}


class TestDownload(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dest = self.tmp / "file.gz"
        self.dest.write_bytes(b"old")

    def test_a_short_download_leaves_the_old_file(self):
        with mock.patch.object(cards, "_open_url", return_value=FakeResponse(b"12345", 10)):
            with self.assertRaisesRegex(OSError, "got 5 bytes, expected 10"):
                cards._download("https://example.invalid/x", self.dest)
        self.assertEqual(self.dest.read_bytes(), b"old")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["file.gz"])

    def test_a_full_download_replaces_it(self):
        with mock.patch.object(cards, "_open_url", return_value=FakeResponse(b"12345", 5)):
            self.assertEqual(cards._download("https://example.invalid/x", self.dest), 5)
        self.assertEqual(self.dest.read_bytes(), b"12345")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["file.gz"])

    def test_requests_are_spaced_out_and_identify_themselves(self):
        # Scryfall asks for a User-Agent and at most about 10 requests a second.
        opener = mock.Mock()
        with mock.patch.object(cards, "_last_request", time.monotonic()), \
                mock.patch("urllib.request.build_opener", return_value=opener) as build_opener, \
                mock.patch("time.sleep") as sleep:
            cards._open_url("https://example.invalid/x")
        sleep.assert_called_once()
        self.assertTrue(0 < sleep.call_args[0][0] <= cards.MIN_REQUEST_GAP)
        self.assertIsInstance(build_opener.call_args.args[0], cards_sync._ValidatingRedirectHandler)
        request = opener.open.call_args[0][0]
        self.assertEqual(request.get_header("User-agent"), USER_AGENT)


if __name__ == "__main__":
    unittest.main()
