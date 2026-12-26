"""Offline unit tests for decklab.lib.card_media and decklab.lib.cards_sync."""
import gzip
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

# cards must be imported before card_media / cards_sync due to circular module-level imports.
from decklab.lib import card_index, cards
from decklab.lib import card_media, cards_sync


def _make_loaded(cards_map=None, printings_map=None, tokens_map=None, bulk=None, roles=None):
    """Build a minimal cards._Loaded index for isolated unit tests."""
    return cards._prepare({
        "version": cards.INDEX_VERSION,
        "built_at": "2026-10-01T00:00:00+00:00",
        "bulk": bulk or {"default_cards": "2026-10-01T12:00:00+00:00"},
        "roles": roles or {},
        "cards": cards_map or {},
        "printings": printings_map or {},
        "tokens": tokens_map or {},
    })


class _ChunkResponse(io.BytesIO):
    """Fake HTTP response supporting headers and optional read1()."""

    def __init__(self, data, headers=None, use_read1=False, chunk_size=None):
        super().__init__(data)
        self.headers = dict(headers or {})
        self._use_read1 = use_read1
        self._chunk_size = chunk_size
        self.read_calls = 0
        self.read1_calls = 0

    def _next(self, size):
        self.read_calls += 1
        return super().read(size if self._chunk_size is None else min(size, self._chunk_size))

    def read(self, size=-1):
        return self._next(size)

    def __getattribute__(self, name):
        if name == "read1":
            if not object.__getattribute__(self, "_use_read1"):
                raise AttributeError("read1")

            def _read1(size=-1):
                self.read1_calls += 1
                return self._next(size)

            return _read1
        return super().__getattribute__(name)


class TestCheapestUsdAndPricing(unittest.TestCase):
    def setUp(self):
        self.printings = {
            "dig": {"1": {"digital": True, "games": ["arena"], "oversized": False, "set_type": "core",
                          "usd": 0.01, "usd_foil": None, "usd_etched": None}},
            "mtgo": {"1": {"digital": False, "games": ["mtgo"], "oversized": False, "set_type": "masters",
                           "usd": 0.02, "usd_foil": None, "usd_etched": None}},
            "big": {"1": {"digital": False, "games": ["paper"], "oversized": True, "set_type": "box",
                          "usd": 0.03, "usd_foil": None, "usd_etched": None}},
            "mem": {"1": {"digital": False, "games": ["paper"], "oversized": False, "set_type": "memorabilia",
                          "usd": 0.04, "usd_foil": None, "usd_etched": None}},
            "foil": {"1": {"digital": False, "games": ["paper"], "oversized": False, "set_type": "promo",
                           "usd": None, "usd_foil": 0.05, "usd_etched": 0.15}},
            "nf": {"2": {"digital": False, "games": ["paper"], "oversized": False, "set_type": "expansion",
                         "usd": 1.25, "usd_foil": 2.00, "usd_etched": None}},
            "etc": {"3": {"digital": False, "games": ["paper"], "oversized": False, "set_type": "commander",
                          "usd": None, "usd_foil": 0.80, "usd_etched": 0.40}},
            "none": {"4": {"digital": False, "games": ["paper"], "oversized": False, "set_type": "expansion",
                           "usd": None, "usd_foil": None, "usd_etched": None}},
        }
        self.cards_map = {
            "Test Card": {"name": "Test Card", "paper": True,
                          "printings": [["dig", "1"], ["mtgo", "1"], ["big", "1"], ["mem", "1"],
                                        ["foil", "1"], ["nf", "2"], ["etc", "3"]]},
            "Foil Or Etched": {"name": "Foil Or Etched", "paper": True, "printings": [["etc", "3"]]},
            "Unpriced Card": {"name": "Unpriced Card", "paper": True, "printings": [["dig", "1"], ["none", "4"]]},
        }
        patcher = mock.patch.object(cards, "_index", _make_loaded(self.cards_map, self.printings))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_cheapest_usd_filtering_and_finish_priority(self):
        self.assertEqual(card_media.cheapest_usd("Test Card"), (1.25, "nf", "2", "nonfoil"))
        self.assertEqual(card_media.cheapest_usd("Foil Or Etched"), (0.40, "etc", "3", "etched"))
        self.assertIsNone(card_media.cheapest_usd("Unpriced Card"))

    def test_printing_usd_edge_cases(self):
        self.assertEqual(card_media.printing_usd("NF", "2"), 1.25)
        self.assertEqual(card_media.printing_usd("nf", "2", ""), 1.25)
        self.assertEqual(card_media.printing_usd("nf", "2", None), 1.25)
        self.assertEqual(card_media.printing_usd("nf", "2", "foil"), 2.00)
        for args in (("nf", "2", "glossy"), ("", "2", "nonfoil"), ("nf", "", "nonfoil"), ("zzz", "99", "nonfoil")):
            self.assertIsNone(card_media.printing_usd(*args))

    def test_price_aud_and_price_aud_printing_labels(self):
        with mock.patch.object(cards, "usd_to_aud", side_effect=AssertionError("should not fetch")):
            price = card_media.price_aud("Test Card", rate=(1.505, "2026-10-01"), code="EUR")
            self.assertIsNone(card_media.price_aud_printing("none", "4"))
            with mock.patch.object(cards, "printing_card", return_value=None):
                etched = card_media.price_aud_printing("ETC", 3, finish="", rate=(10.0, "2026-10-01"), code="SEK")
                self.assertIsNone(etched)
                etched = card_media.price_aud_printing("ETC", 3, finish="etched", rate=(10.0, "2026-10-01"), code="SEK")
        self.assertEqual((price.name, price.usd, price.aud, price.currency), ("Test Card", 1.25, 1.88, "EUR"))
        self.assertEqual(
            price.label(),
            "~€1.88 est. (US$1.25, NF 2, Scryfall 2026-10-01; 1 USD = 1.505 EUR, ECB 2026-10-01)",
        )
        self.assertEqual((etched.name, etched.set, etched.collector_number, etched.aud), ("", "etc", "3", 4.0))
        self.assertEqual(
            etched.label(),
            "~SEK 4.00 est. (US$0.40 etched, ETC 3, Scryfall 2026-10-01; 1 USD = 10.0 SEK, ECB 2026-10-01)",
        )


class TestFxFileAndUsdToAud(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.tmp = Path(self.tmp_dir.name)
        self.fx_path = self.tmp / "fx.json"
        for patcher in (
            mock.patch.object(cards, "FX_FILE", self.fx_path),
            mock.patch.object(cards, "_fx", None),
            mock.patch.object(cards, "_fx_tried_on", None),
            mock.patch.object(cards, "_fx_tried_at", None),
            mock.patch.object(cards, "_fx_code", "AUD"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_fx_file_and_usd_short_circuit(self):
        self.assertEqual(card_media.fx_file("AUD"), self.fx_path)
        self.assertEqual(card_media.fx_file("EUR"), self.tmp / "fx-eur.json")
        with mock.patch.object(card_media.currency, "code", return_value="GBP"):
            self.assertEqual(card_media.fx_file(), self.tmp / "fx-gbp.json")
        with mock.patch.object(cards, "_get_json", side_effect=AssertionError("no network")):
            self.assertEqual(card_media.usd_to_aud("USD"), (1.0, date.today().isoformat()))
        self.assertFalse(self.fx_path.exists())

    def test_currency_switch_and_mismatched_cache(self):
        aud_resp = {"date": "2026-10-01", "rates": {"AUD": 1.50}}
        eur_resp = {"date": "2026-10-02", "rates": {"EUR": 0.90}}
        with mock.patch.object(cards, "_get_json", side_effect=[aud_resp, eur_resp]) as get:
            self.assertEqual(card_media.usd_to_aud("AUD"), (1.50, "2026-10-01"))
            self.assertEqual(card_media.usd_to_aud("EUR"), (0.90, "2026-10-02"))
        self.assertEqual(get.call_count, 2)
        self.assertIn("to=EUR", get.call_args_list[1].args[0])
        self.assertEqual(json.loads((self.tmp / "fx-eur.json").read_text(encoding="utf-8"))["to"], "EUR")
        self.assertNotIn("to", json.loads(self.fx_path.read_text(encoding="utf-8")))

        # Cached file omitting "to" (defaults to AUD) is ignored when asking for EUR.
        cards._fx = None
        cards._fx_code = "AUD"
        (self.tmp / "fx-eur.json").write_text(
            json.dumps({"rate": 1.5, "date": "2026-10-01", "fetched_on": date.today().isoformat()}),
            encoding="utf-8",
        )
        with mock.patch.object(cards, "_get_json", return_value={"date": "2026-10-03", "rates": {"EUR": 0.88}}):
            self.assertEqual(card_media.usd_to_aud("EUR"), (0.88, "2026-10-03"))

    def test_corrupted_cache_and_bad_payloads(self):
        self.fx_path.write_text("{corrupt", encoding="utf-8")
        with mock.patch.object(cards, "_get_json", return_value={"date": "2026-10-02", "rates": {"AUD": 1.44}}):
            self.assertEqual(card_media.usd_to_aud("AUD"), (1.44, "2026-10-02"))

        # Non-dict JSON in fx.json is treated as unusable and refetched.
        cards._fx = None
        cards._fx_tried_on = None
        cards._fx_tried_at = None
        self.fx_path.write_text("[1, 2, 3]", encoding="utf-8")
        with mock.patch.object(cards, "_get_json", return_value={"date": "2026-10-03", "rates": {"AUD": 1.48}}):
            self.assertEqual(card_media.usd_to_aud("AUD"), (1.48, "2026-10-03"))

        self.fx_path.unlink()
        for payload in ({"date": "2026-10-01"}, {"date": "2026-10-01", "rates": None},
                        {"date": "2026-10-01", "rates": {"AUD": "bad"}}, []):
            with self.subTest(payload=payload):
                cards._fx = None
                cards._fx_tried_on = None
                cards._fx_tried_at = None
                with mock.patch.object(cards, "_get_json", return_value=payload):
                    with self.assertRaises(RuntimeError):
                        card_media.usd_to_aud("AUD")

    def test_retry_gap_boundary(self):
        resp = {"date": "2026-10-02", "rates": {"AUD": 1.55}}
        ticks = [100.0, 100.0 + cards.FX_RETRY_GAP - 1, 100.0 + cards.FX_RETRY_GAP, 100.0 + cards.FX_RETRY_GAP]
        with mock.patch.object(card_media.time, "monotonic", side_effect=ticks), \
                mock.patch.object(cards, "_get_json", side_effect=[OSError("down"), resp]) as get:
            with self.assertRaisesRegex(RuntimeError, "nothing cached"):
                card_media.usd_to_aud("AUD")
            with self.assertRaisesRegex(RuntimeError, "last try failed"):
                card_media.usd_to_aud("AUD")
            self.assertEqual(get.call_count, 1)
            self.assertEqual(card_media.usd_to_aud("AUD"), (1.55, "2026-10-02"))
            self.assertEqual(get.call_count, 2)


class TestImagesAndCache(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.images = Path(self.tmp_dir.name) / "images"
        self.printings = {
            "fdn": {"227": {"image_small": "https://example.com/small/front/a/fdn.jpg",
                            "image_normal": "https://example.com/normal/front/a/fdn.jpg"}},
            "noimg": {"1": {"image_small": None, "image_normal": None}},
        }
        for patcher in (
            mock.patch.object(cards, "IMAGES_DIR", self.images),
            mock.patch.object(cards, "_index", _make_loaded({}, self.printings)),
            mock.patch.dict(cards._image_bytes, clear=True),
            mock.patch.dict(card_media._image_locks, clear=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_safe_part_and_image_cache_path(self):
        self.assertEqual(card_media._safe_part(""), "")
        self.assertEqual(card_media._safe_part("ELD-97"), "ELD-97")
        self.assertEqual(card_media._safe_part("../x"), "_2e_2e_2fx")
        self.assertEqual(card_media._safe_part("a\\b_c"), "a_5cb_5fc")
        self.assertEqual(card_media._safe_part("1★é"), "1_2605_e9")
        for reserved in ("con", "PRN", "aux", "NUL", "com0", "COM9", "lpt0", "LPT9"):
            self.assertEqual(card_media._safe_part(reserved), f"{reserved}_")
        self.assertEqual(card_media._safe_part("cone"), "cone")

        path = card_media.image_cache_path("../CON", "../../1", "small")
        self.assertEqual(path.resolve().relative_to(self.images.resolve()), path.relative_to(self.images))
        with self.assertRaises(ValueError):
            card_media.image_cache_path("fdn", "227", "poster")
        self.assertEqual(
            card_media.image_cache_path("fdn", 227, "small"),
            card_media.image_cache_path("fdn", "227", "small"),
        )

    def test_image_source_direct_and_derived(self):
        entry = {"image_normal": "https://example.com/normal/normal/abc.jpg",
                 "image_normal-back": "https://example.com/normal/back/abc.jpg"}
        self.assertEqual(card_media.image_source(entry, "normal"), entry["image_normal"])
        self.assertIsNone(card_media.image_source(entry, "small"))
        self.assertEqual(card_media.image_source(entry, "large"), "https://example.com/large/normal/abc.jpg")
        self.assertEqual(card_media.image_source(entry, "art_crop-back"), "https://example.com/art_crop/back/abc.jpg")
        self.assertIsNone(card_media.image_source({"image_normal": "https://example.com/other/x.jpg"}, "large"))
        self.assertIsNone(card_media.image_source({}, "art_crop"))

    def test_image_files_and_eviction_edges(self):
        good = self.images / "small" / "fdn" / "227.jpg"
        good.parent.mkdir(parents=True)
        good.write_bytes(b"1234")
        (good.parent / "skip.png").write_bytes(b"5678")
        (self.images / "top.jpg").write_bytes(b"9")
        vanished = self.images / "small" / "fdn" / "999.jpg"
        vanished.write_bytes(b"0")
        orig_stat = Path.stat

        def flaky_stat(self_path, *args, **kwargs):
            if self_path == vanished:
                raise OSError("gone")
            return orig_stat(self_path, *args, **kwargs)

        with mock.patch.object(Path, "stat", flaky_stat):
            self.assertEqual([(p, sz) for _, sz, p in card_media._image_files()], [(good, 4)])

        p1, p2, p3 = [self.images / "small" / "a" / f"{i}.jpg" for i in (1, 2, 3)]
        for idx, p in enumerate((p1, p2, p3), start=1):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * 500)
            os.utime(p, (1000 + idx, 1000 + idx))
        orig_unlink = Path.unlink

        def locked_unlink(self_path, *args, **kwargs):
            if self_path == p2:
                raise OSError("busy")
            return orig_unlink(self_path, *args, **kwargs)

        with mock.patch.object(cards, "IMAGE_CACHE_MAX", 1000), \
                mock.patch.object(cards, "IMAGE_CACHE_KEEP", 0.5), \
                mock.patch.object(Path, "unlink", locked_unlink):
            card_media._count_image(p1)
        # p1 is target, p2 fails unlink, p3 is evicted.
        self.assertTrue(p1.exists() and p2.exists())
        self.assertFalse(p3.exists())
        self.assertEqual(cards._image_bytes[self.images], 1000)
        card_media._count_image(self.images / "small" / "a" / "missing.jpg")
        self.assertEqual(cards._image_bytes[self.images], 1000)

    def test_image_path_options_errors_lock_timeout_and_utime(self):
        calls = []

        def fake_dl(url, dest, accept="image/*", **kwargs):
            calls.append((url, accept, kwargs))
            if len(calls) == 1:
                raise OSError("boom")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"img")

        with mock.patch.object(cards, "_download", side_effect=fake_dl), \
                mock.patch.object(card_media, "_count_image") as counter:
            with self.assertRaises(OSError):
                card_media.image_path("fdn", "227", "small", timeout=3, max_bytes=2048)
            counter.assert_not_called()
            path = card_media.image_path("fdn", "227", "small")
            counter.assert_called_once_with(path)
        self.assertEqual((calls[0][2], calls[1][2]), ({"timeout": 3, "max_bytes": 2048}, {}))
        self.assertIsNone(card_media.image_path("noimg", "1", "small"))
        with self.assertRaises(ValueError):
            card_media.image_path("fdn", "227", "invalid")
        with self.assertRaises(KeyError):
            card_media.image_path("zzz", "999", "small")

        held = threading.Lock()
        held.acquire()
        card_media._image_locks[path] = held
        try:
            with self.assertRaisesRegex(TimeoutError, "Another request"):
                card_media.image_path("fdn", "227", "small", timeout=0.01)
        finally:
            held.release()

        old = time.time() - cards.IMAGE_TOUCH_AGE - 10
        os.utime(path, (old, old))
        with mock.patch.object(os, "utime", side_effect=OSError("readonly")) as utime:
            self.assertEqual(card_media.image_path("fdn", "227", "small"), path)
            utime.assert_called_once()


class TestCardMediaCli(unittest.TestCase):
    def setUp(self):
        self.tokens_map = {
            "t1": {"name": "Rabbit", "kind": "token", "type_line": "Token Creature — Rabbit",
                   "power": "1", "toughness": "1", "colors": ["W"], "face_names": ["Rabbit"]},
            "t2": {"name": "The Monarch", "kind": "reminder", "type_line": "Card",
                   "power": None, "toughness": None, "colors": [], "face_names": ["The Monarch"]},
            "t3": {"name": "Treasure", "kind": "token", "type_line": "Token Artifact — Treasure",
                   "power": None, "toughness": None, "colors": [], "face_names": ["Treasure"]},
        }
        self.printings = {"set": {"1": {"digital": False, "games": ["paper"], "oversized": False,
                                        "set_type": "expansion", "usd": 2.0, "usd_foil": None, "usd_etched": None}}}
        self.cards_map = {
            "Hero Card": {"name": "Hero Card", "mana_cost": "{1}{W}", "cmc": 2.0,
                          "type_line": "Creature — Human", "oracle_text": "Make a token.",
                          "power": "2", "toughness": "2", "colors": ["W"], "color_identity": ["W"],
                          "layout": "normal", "keywords": ["Vigilance"], "produced_mana": ["W"],
                          "roles": ["ramp"], "commander_legality": "legal", "game_changer": True,
                          "paper": True, "printings": [["set", "1"]], "tokens": ["t1"], "token_names": ["Spirit"]},
            "Blank Card": {"name": "Blank Card", "mana_cost": "", "cmc": 0.0,
                           "type_line": "Artifact", "oracle_text": "",
                           "power": None, "toughness": None, "colors": [], "color_identity": [],
                           "layout": "normal", "keywords": [], "produced_mana": [],
                           "roles": [], "commander_legality": "not_legal", "game_changer": False,
                           "paper": False, "printings": []},
        }
        patcher = mock.patch.object(cards, "_index", _make_loaded(self.cards_map, self.printings, self.tokens_map))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_token_words_and_show_variants(self):
        self.assertEqual(card_media._token_words(self.tokens_map["t1"]), "Rabbit (Token Creature — Rabbit 1/1 W)")
        self.assertEqual(card_media._token_words(self.tokens_map["t2"]), "The Monarch (reminder)")
        self.assertEqual(card_media._token_words(self.tokens_map["t3"]), "Treasure (Token Artifact — Treasure)")

        for query, expected_sub, unexpected in (("Hero", "Did you mean: Hero Card", None),
                                                ("zzzzqqqq", "No card named 'zzzzqqqq'", "Did you mean")):
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                self.assertEqual(card_media._show(query), 1)
            self.assertIn(expected_sub, out.getvalue())
            if unexpected:
                self.assertNotIn(unexpected, out.getvalue())

        out = io.StringIO()
        with mock.patch.object(cards, "usd_to_aud", return_value=(1.5, "2026-10-01")), mock.patch("sys.stdout", out):
            self.assertEqual(card_media._show("Hero Card"), 0)
        for token in ("2/2", "Keywords: Vigilance", "Produces: W", "Spirit (several tokens have this name)", "~A$3.00"):
            self.assertIn(token, out.getvalue())

        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(card_media._show("Blank Card"), 0)
        self.assertIn("no (digital only)", out.getvalue())
        self.assertIn("Price: no USD price for a paper printing", out.getvalue())

        out = io.StringIO()
        with mock.patch.object(cards, "usd_to_aud", side_effect=RuntimeError("offline")), mock.patch("sys.stdout", out):
            self.assertEqual(card_media._show("Hero Card"), 0)
        self.assertIn("Price: US$2.00 nonfoil (SET 1); no AUD rate: offline", out.getvalue())

    def test_main_commands_and_error_handling(self):
        stdout, stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch.object(cards, "update") as up, \
                mock.patch.object(cards, "usd_to_aud", return_value=(1.5, "2026-10-01")), \
                mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            self.assertEqual(card_media.main(["update", "--force"]), 0)
            stdout.flush()
        up.assert_called_once_with(force=True)
        self.assertIn("Exchange rate: 1 USD = 1.5 AUD", stdout.buffer.getvalue().decode("utf-8"))

        stdout, stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch.object(cards, "update"), \
                mock.patch.object(cards, "usd_to_aud", side_effect=RuntimeError("no fx")), \
                mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            self.assertEqual(card_media.main(["update"]), 0)
        self.assertIn("No exchange rate yet: no fx", stderr.getvalue())

        stdout, stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            self.assertEqual(card_media.main(["search", "hero", "--limit", "5"]), 0)
            stdout.flush()
        self.assertEqual(stdout.buffer.getvalue().decode("utf-8").strip(), "Hero Card")

        stdout, stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch.object(cards, "update", side_effect=FileNotFoundError("missing")), \
                mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            self.assertEqual(card_media.main(["update"]), 1)
        self.assertIn("missing", stderr.getvalue())


class TestValidateAndOpenUrl(unittest.TestCase):
    def test_validate_url_and_open_url(self):
        for ok in ("https://example.com/path", "http://127.0.0.1:8080/a", "http://localhost/b",
                   "http://LOCALHOST:9000/c", "http://[::1]:8000/d"):
            self.assertEqual(cards_sync._validate_url(ok), ok)
        for bad in ("http://example.com/a", "ftp://example.com/a", "file:///etc/passwd",
                    "javascript:alert(1)", "https://", "", None):
            with self.assertRaises(ValueError):
                cards_sync._validate_url(bad)

        with mock.patch("urllib.request.build_opener") as build_opener, mock.patch("time.sleep") as sleep:
            with self.assertRaises(ValueError):
                cards_sync._open_url("http://example.com/nope")
        build_opener.assert_not_called()
        sleep.assert_not_called()

        opener = mock.Mock()
        with mock.patch.object(cards, "_last_request", time.monotonic() - 10.0), \
                mock.patch("urllib.request.build_opener", return_value=opener) as build_opener, \
                mock.patch("time.sleep") as sleep:
            cards_sync._open_url("https://example.com/data.json", accept="text/plain", timeout=12,
                                 headers={"If-None-Match": '"abc"'})
        sleep.assert_not_called()
        self.assertIsInstance(build_opener.call_args.args[0], cards_sync._ValidatingRedirectHandler)
        req = opener.open.call_args.args[0]
        self.assertEqual((req.get_header("Accept"), req.get_header("If-none-match")), ("text/plain", '"abc"'))
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 12)


class TestGetJsonAndDownload(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.dest = Path(self.tmp_dir.name) / "sub" / "item.bin"

    def test_get_json_exact_boundary_and_errors(self):
        exact = b'{"a":1}'
        with mock.patch.object(cards, "_open_url", return_value=_ChunkResponse(exact)):
            self.assertEqual(cards_sync._get_json("https://example.com/x", max_bytes=len(exact)), {"a": 1})
        with mock.patch.object(cards, "_open_url", return_value=_ChunkResponse(exact + b" ")):
            with self.assertRaises(cards_sync.DownloadTooLarge):
                cards_sync._get_json("https://example.com/x", max_bytes=len(exact))
        for raw in (b"\xff\xfe", b"{bad"):
            with mock.patch.object(cards, "_open_url", return_value=_ChunkResponse(raw)):
                with self.assertRaises(ValueError):
                    cards_sync._get_json("https://example.com/x")

    def test_download_headers_304_cl_mismatch_and_replace_error(self):
        resp = _ChunkResponse(b"hello!", headers={"Content-Length": "abc", "ETag": '"v1"'})
        seen = {}
        with mock.patch.object(cards, "_open_url", return_value=resp) as opener:
            size = cards_sync._download("https://example.com/file", self.dest, accept="image/*",
                                        headers={"If-None-Match": '"v0"'}, response_headers=seen)
        self.assertEqual((size, self.dest.read_bytes(), seen["ETag"]), (6, b"hello!", '"v1"'))
        self.assertEqual(opener.call_args.kwargs["headers"], {"If-None-Match": '"v0"'})

        not_mod = urllib.error.HTTPError("https://example.com/x", 304, "Not Modified", {}, None)
        with mock.patch.object(cards, "_open_url", side_effect=not_mod):
            with self.assertRaises(urllib.error.HTTPError):
                cards_sync._download("https://example.com/x", self.dest)
        with mock.patch.object(cards, "_open_url", return_value=_ChunkResponse(b"123456", {"Content-Length": "5"})):
            with self.assertRaisesRegex(OSError, "got 6 bytes, expected 5"):
                cards_sync._download("https://example.com/x", self.dest)
        with mock.patch.object(cards, "_open_url", return_value=_ChunkResponse(b"new")), \
                mock.patch.object(cards_sync.os, "replace", side_effect=OSError("locked")):
            with self.assertRaisesRegex(OSError, "locked"):
                cards_sync._download("https://example.com/x", self.dest)
        self.assertEqual(self.dest.read_bytes(), b"hello!")
        self.assertEqual(list(self.dest.parent.glob("*.part")), [])

    def test_download_max_bytes_read1_and_deadline(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(b"orig")
        hdr_resp = _ChunkResponse(b"12345", {"Content-Length": "100"})
        with mock.patch.object(cards, "_open_url", return_value=hdr_resp):
            with self.assertRaises(cards_sync.DownloadTooLarge):
                cards_sync._download("https://example.com/x", self.dest, max_bytes=10)
        self.assertEqual(hdr_resp.read_calls, 0)

        stream_resp = _ChunkResponse(b"1234567890", use_read1=True, chunk_size=4)
        with mock.patch.object(cards, "_open_url", return_value=stream_resp):
            with self.assertRaises(cards_sync.DownloadTooLarge):
                cards_sync._download("https://example.com/x", self.dest, max_bytes=6)
        self.assertGreaterEqual(stream_resp.read1_calls, 2)

        slow_resp = _ChunkResponse(b"12345678", chunk_size=4)
        with mock.patch.object(cards, "_open_url", return_value=slow_resp), \
                mock.patch.object(cards_sync.time, "monotonic", side_effect=[10.0, 20.0]):
            with self.assertRaisesRegex(TimeoutError, "timed out"):
                cards_sync._download("https://example.com/x", self.dest, timeout=5, max_bytes=100)
        self.assertEqual(self.dest.read_bytes(), b"orig")
        self.assertEqual(list(self.dest.parent.glob("*.part")), [])


class TestJsonAndIndexPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.tmp = Path(self.tmp_dir.name)

    def test_read_and_write_json_atomic(self):
        self.assertEqual(cards_sync._read_json(self.tmp / "missing.json", {"d": 1}), {"d": 1})
        bad = self.tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        bad_utf8 = self.tmp / "utf8.json"
        bad_utf8.write_bytes(b"\xff\xfe")
        self.assertIsNone(cards_sync._read_json(bad, None))
        self.assertEqual(cards_sync._read_json(bad_utf8, []), [])
        self.assertEqual(cards_sync._read_json(self.tmp, "fallback"), "fallback")

        path = self.tmp / "nested" / "data.json"
        cards_sync._write_json(path, {"k": "v"})
        with self.assertRaises(TypeError):
            cards_sync._write_json(path, {"bad": {1, 2}})
        with mock.patch.object(cards_sync.os, "replace", side_effect=OSError("denied")):
            with self.assertRaisesRegex(OSError, "denied"):
                cards_sync._write_json(path, {"k": "new"})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"k": "v"})
        self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_write_index_default_path_utf8_and_atomic(self):
        default_path = self.tmp / "scryfall" / "index.json.gz"
        with mock.patch.object(cards, "INDEX_FILE", default_path):
            cards_sync.write_index({"name": "Lim-Dûl"})
        self.assertEqual(gzip.decompress(default_path.read_bytes()).decode("utf-8"), '{"name":"Lim-Dûl"}')
        with self.assertRaises(TypeError):
            cards_sync.write_index({"bad": object()}, default_path)
        with mock.patch.object(cards_sync.os, "replace", side_effect=OSError("disk")):
            with self.assertRaisesRegex(OSError, "disk"):
                cards_sync.write_index({"name": "Other"}, default_path)
        self.assertEqual(gzip.decompress(default_path.read_bytes()).decode("utf-8"), '{"name":"Lim-Dûl"}')
        self.assertEqual(list(default_path.parent.glob("*.tmp")), [])


class TestBulkSyncAndHooks(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.tmp = Path(self.tmp_dir.name)
        self.meta_file = self.tmp / "bulk.json"
        self.index_file = self.tmp / "index.json.gz"
        for patcher in (
            mock.patch.object(cards, "SCRYFALL_DIR", self.tmp),
            mock.patch.object(cards, "BULK_META_FILE", self.meta_file),
            mock.patch.object(cards, "INDEX_FILE", self.index_file),
            mock.patch.object(cards, "_index", None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_bulk_path_is_stale_and_no_data_error(self):
        self.assertEqual(cards_sync.bulk_path("default_cards"), self.tmp / "default_cards.jsonl.gz")
        now = datetime(2026, 10, 10, 12, 0, 0)
        (self.tmp / "default_cards.jsonl.gz").write_bytes(b"gz")
        with mock.patch.object(card_index, "_now", return_value=now):
            self.assertTrue(cards_sync._is_stale("default_cards", {}))
            exact = {"default_cards": {"downloaded_at": (now - cards.MAX_BULK_AGE).isoformat()}}
            self.assertFalse(cards_sync._is_stale("default_cards", exact))
            over = {"default_cards": {"downloaded_at": (now - cards.MAX_BULK_AGE - timedelta(seconds=1)).isoformat()}}
            self.assertTrue(cards_sync._is_stale("default_cards", over))
        err = cards_sync._no_data_error("https://example.com/b", http.client.HTTPException("bad"))
        self.assertIn("https://example.com/b", str(err))
        self.assertIn("python -m decklab.lib.cards update", str(err))

    def test_download_bulk_edges_and_corrupt_meta_bug(self):
        now_iso = card_index._now().isoformat(timespec="seconds")
        for kind in cards.BULK_TYPES:
            (self.tmp / f"{kind}.jsonl.gz").write_bytes(b"old")
        cards_sync._write_json(self.meta_file, {
            kind: {"updated_at": "2026-10-01T00:00:00+00:00", "uri": "x", "downloaded_at": now_iso}
            for kind in cards.BULK_TYPES
        })
        with mock.patch.object(cards, "_get_json", side_effect=AssertionError("no network")):
            self.assertEqual(cards_sync.download_bulk(force=False, log=lambda *_: None), [])

        listing = {"data": [{"type": "default_cards", "updated_at": "2026-10-02T00:00:00+00:00"}]}
        logs = []
        with mock.patch.object(cards, "_get_json", return_value=listing):
            self.assertEqual(cards_sync.download_bulk(force=True, log=logs.append), [])
        self.assertTrue(any("doesn't list a default_cards file" in line for line in logs))

        (self.tmp / "oracle_tags.jsonl.gz").unlink()
        with mock.patch.object(cards, "_get_json", return_value=listing):
            with self.assertRaisesRegex(RuntimeError, "doesn't list a oracle_tags file"):
                cards_sync.download_bulk(force=True, log=lambda *_: None)

        # Non-dict JSON in bulk.json is treated as empty metadata (no AttributeError).
        self.meta_file.write_text("[]", encoding="utf-8")
        with mock.patch.object(cards, "_get_json", return_value=listing):
            with self.assertRaisesRegex(RuntimeError, "doesn't list a oracle_tags file"):
                cards_sync.download_bulk(force=False, log=lambda *_: None)

    def test_optional_hooks_and_update_index_with_non_dict_meta(self):
        fake_combos = types.ModuleType("decklab.lib.combos")
        fake_combos.update = mock.Mock(side_effect=RuntimeError("combos down"))
        fake_official = types.ModuleType("decklab.lib.official_lists")
        fake_official.update = mock.Mock(side_effect=RuntimeError("official down"))
        fake_official.read_snapshot = mock.Mock(side_effect=ValueError("corrupt"))
        fake_official.record_changes = mock.Mock(side_effect=OSError("cant write"))

        import decklab.lib as decklab_lib

        logs = []
        with mock.patch.dict(sys.modules, {"decklab.lib.combos": fake_combos,
                                           "decklab.lib.official_lists": fake_official}), \
                mock.patch.object(decklab_lib, "combos", fake_combos, create=True), \
                mock.patch.object(decklab_lib, "official_lists", fake_official, create=True):
            cards_sync._update_combos(True, logs.append)
            cards_sync._update_official_lists(False, logs.append)
            self.assertIsNone(cards_sync._official_before(logs.append))
            self.index_file.write_bytes(b"present")
            self.assertIsNone(cards_sync._official_before(logs.append))
            cards_sync._record_official_changes(None, {}, logs.append)
            fake_official.record_changes.assert_not_called()
            cards_sync._record_official_changes({"gc": set()}, {"cards": {}}, logs.append)
        fake_combos.update.assert_called_once_with(force=True, log=logs.append)
        fake_official.update.assert_called_once_with(force=False, log=logs.append)
        fake_official.read_snapshot.assert_called_once_with(self.index_file)
        fake_official.record_changes.assert_called_once()
        joined = "\n".join(logs)
        for text in ("Combo list: not updated", "Official lists: not checked",
                     "old index can't be read", "change wasn't kept"):
            self.assertIn(text, joined)

        self.meta_file.write_text("[]", encoding="utf-8")
        built = {"version": cards.INDEX_VERSION, "roles": {"ramp": {"tag": "ramp", "oracle_cards": 1}},
                 "cards": {"Sol Ring": {"roles": ["ramp"], "game_changer": True, "tokens": ["t1"]}},
                 "printings": {"c21": {"263": {}}}, "tokens": {"t1": {"name": "Treasure"}}}
        idx_logs = []
        with mock.patch.object(cards, "build_index", return_value=built), \
                mock.patch.object(cards, "_index", object()):
            self.assertTrue(cards_sync._update_index(False, [], idx_logs.append))
            self.assertIsNone(cards._index)
        self.assertEqual(json.loads(self.meta_file.read_text(encoding="utf-8"))["index"]["version"],
                         cards.INDEX_VERSION)
        self.assertIn("tokens, emblems and reminders: 1 (1 cards make some)", "\n".join(idx_logs))


if __name__ == "__main__":
    unittest.main()
