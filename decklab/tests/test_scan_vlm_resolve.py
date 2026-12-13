import unittest
from unittest import mock

from decklab.lib import config, scan_burst, scan_vlm, scan_vlm_resolve
from decklab.lib.api import collection_scan


def _make_catalogue():
    """Minimal paper-only catalogue fixtures mirroring real multi-finish, promo, and twin edge cases."""
    printings = {
        ("dom", "234"): {
            "set": "dom",
            "collector_number": "234",
            "name": "Traxos, Scourge of Kroog",
            "finishes": ["nonfoil", "foil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2018-04-27",
            "illustration_id": "art-traxos",
            "layout": "normal",
            "games": ["paper", "mtgo"],
            "digital": False,
        },
        ("pdom", "234s"): {
            "set": "pdom",
            "collector_number": "234s",
            "name": "Traxos, Scourge of Kroog",
            "finishes": ["foil"],
            "frame_effects": [],
            "promo_types": ["datestamped", "prerelease"],
            "datestamped_prerelease": True,
            "released_at": "2018-04-27",
            "illustration_id": "art-traxos",
            "layout": "normal",
            "games": ["paper"],
            "digital": False,
        },
        ("m12", "201"): {
            "set": "m12",
            "collector_number": "201",
            "name": "Adaptive Automaton",
            "finishes": ["nonfoil", "foil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2011-07-15",
            "illustration_id": "art-adaptive",
            "layout": "normal",
            "games": ["paper", "mtgo"],
            "digital": False,
        },
        ("c14", "270"): {
            "set": "c14",
            "collector_number": "270",
            "name": "Steel Hellkite",
            "finishes": ["nonfoil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2014-11-07",
            "illustration_id": "art-hellkite",
            "layout": "normal",
            "games": ["paper"],
            "digital": False,
        },
        ("fdn", "251"): {
            "set": "fdn",
            "collector_number": "251",
            "name": "Burnished Hart",
            "finishes": ["nonfoil", "foil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2024-11-15",
            "illustration_id": "art-hart",
            "layout": "normal",
            "games": ["paper", "arena", "mtgo"],
            "digital": False,
        },
        ("c20", "238"): {
            "set": "c20",
            "collector_number": "238",
            "name": "Burnished Hart",
            "finishes": ["nonfoil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2020-04-17",
            "illustration_id": "art-hart",
            "layout": "normal",
            "games": ["paper", "mtgo"],
            "digital": False,
        },
        ("m21", "239"): {
            "set": "m21",
            "collector_number": "239",
            "name": "Solemn Simulacrum",
            "finishes": ["nonfoil", "foil", "etched"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2020-07-03",
            "illustration_id": "art-solemn",
            "layout": "normal",
            "games": ["paper", "arena", "mtgo"],
            "digital": False,
        },
    }
    by_name = {}
    for key, p in printings.items():
        by_name.setdefault(p["name"], []).append(key)
    return printings, by_name


def _patch_catalogue(printings, by_name):
    fold_map = {}
    for name in by_name:
        fold_map[name.lower()] = name
        stripped = "".join(ch for ch in name.lower() if ch.isalnum() or ch.isspace())
        fold_map[" ".join(stripped.split())] = name

    def fake_resolve(raw):
        if not isinstance(raw, str):
            return None
        if raw in by_name:
            return raw
        low = " ".join(raw.lower().split())
        if low in fold_map:
            return fold_map[low]
        stripped = " ".join("".join(ch for ch in low if ch.isalnum() or ch.isspace()).split())
        return fold_map.get(stripped)

    known_sets = {s for s, _ in printings}
    return mock.patch.multiple(
        "decklab.lib.cards",
        printing=lambda s, n: printings.get((str(s).lower(), str(n))),
        named_printing_keys=lambda exact: list(by_name.get(exact, [])),
        card=lambda exact: {"name": exact, "paper": True} if exact in by_name else None,
        resolve=fake_resolve,
        has_set=lambda code: str(code).lower() in known_sets,
    )


def _vlm(**overrides):
    base = {
        "is_mtg_card": True,
        "name": "Adaptive Automaton",
        "set_code": "M12",
        "collector_number": "201",
        "language": "en",
        "finish_mark": "dot",
        "foil_visual": "nonfoil",
        "prerelease_date_stamp": False,
        "copyright_year": "2011",
        "legibility": "clear",
    }
    base.update(overrides)
    return base


def _proposal(printing, how="art and number", language="en", finish="nonfoil"):
    return {
        "set": printing["set"],
        "collector_number": printing["collector_number"],
        "name": printing["name"],
        "canonical_name": printing["name"],
        "finishes": list(printing["finishes"]),
        "finish": finish,
        "language": language,
        "how": how,
        "released_at": printing["released_at"],
    }


def _answer(**overrides):
    base = {
        "read": {
            "name": "Adaptive Automaton",
            "name_exact": True,
            "sets": ["M12"],
            "numbers": ["201"],
            "foil": False,
            "nonfoil": True,
            "language": "en",
        },
        "proposals": [_proposal(_make_catalogue()[0][("m12", "201")], how="art and number")],
        "message": "Matched Adaptive Automaton, M12 201.",
        "visual": {"confidence": "strong", "names": ["Adaptive Automaton"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
    }
    base.update(overrides)
    return base


class ScanVlmResolveTests(unittest.TestCase):
    def setUp(self):
        self.printings, self.by_name = _make_catalogue()

    def test_config_defaults_disable_vlm_and_enable_auto_gpu(self):
        self.assertEqual(config.DEFAULTS["scan_gpu"], "auto")
        self.assertIn("scan_vlm", config.DEFAULTS)
        self.assertIsNone(config.DEFAULTS["scan_vlm"])
        with mock.patch("decklab.lib.scan_vlm.config.load", return_value={}):
            self.assertFalse(scan_vlm.enabled())

    def test_needs_escalation_gates_settled_vs_unsettled_captures(self):
        with _patch_catalogue(self.printings, self.by_name), mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}):
            # Settled single-finish capture
            hellkite = _answer(
                read={"name": "Steel Hellkite", "name_exact": True, "sets": ["C14"], "numbers": ["270"], "foil": False, "language": "en"},
                proposals=[_proposal(self.printings[("c14", "270")], how="art and number")],
            )
            self.assertFalse(scan_vlm_resolve.needs_escalation(hellkite))
            self.assertFalse(scan_vlm_resolve.needs_escalation(_answer(frame_conflict=True), footer={"set": "m12", "number": "201"}))

            # Settled multi-finish with finish_confirmed=True
            settled_multi = _answer(read={**_answer()["read"], "finish_confirmed": True})
            self.assertFalse(scan_vlm_resolve.needs_escalation(settled_multi))

            # Unsettled multi-finish lacking finish_confirmed
            unsettled_multi = _answer()
            self.assertTrue(scan_vlm_resolve.needs_escalation(unsettled_multi))
            self.assertTrue(scan_vlm_resolve.needs_escalation(_answer(stamp_check="Check stamp")))
            self.assertTrue(scan_vlm_resolve.needs_escalation(_answer(frame_conflict=True)))

    def test_blurred_footer_recovered_with_corner_reuse(self):
        blurred = _answer(
            read={"name": "Adaptive Automaton", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name"), _proposal(self.printings[("c14", "270")], how="name")],
            message="Choose the printing.",
        )
        corners_mock = mock.Mock(return_value=[(10, 10), (20, 10), (20, 20), (10, 20)])
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
        ):
            out = scan_vlm_resolve.escalate(b"primary", b"alternate", blurred, corners_fn=corners_mock)

            # Primary selected by default: reused visual corners for primary, only computed alternate
            read_mock.assert_called_once_with(b"primary", [(0, 0), (1, 0), (1, 1), (0, 1)], b"alternate", [(10, 10), (20, 10), (20, 20), (10, 20)])
            corners_mock.assert_called_once_with(b"alternate")
            self.assertEqual(len(out["proposals"]), 1)
            self.assertEqual(out["proposals"][0]["how"], "art and number")
            self.assertEqual((out["proposals"][0]["set"], out["proposals"][0]["collector_number"]), ("m12", "201"))
            self.assertTrue(out["read"]["finish_confirmed"])
            self.assertTrue(out["read"]["nonfoil"])
            self.assertTrue(scan_burst.confirmed_finish(out))

    def test_shared_footer_list_reprints_accepts_visual_corroboration(self):
        # PLST List reprints share footer set/number with base set and route through _shared_footer_choices
        printings = {
            **self.printings,
            ("plst", "M12-201"): {
                **self.printings[("m12", "201")],
                "set": "plst",
                "collector_number": "M12-201",
                "promo_types": ["thelist"],
                "finishes": ["nonfoil"],
            },
        }
        by_name = {**self.by_name, "Adaptive Automaton": [("m12", "201"), ("plst", "M12-201")]}
        blurred = _answer(
            read={"name": "Adaptive Automaton", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name")],
        )
        with (
            _patch_catalogue(printings, by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, blurred)
        self.assertTrue(any(p["how"] == "art and number" for p in out["proposals"]))

    def test_traxos_twin_nonfoil_confirmed_clears_stamp_check(self):
        traxos = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": False, "language": "en"},
            proposals=[
                _proposal(self.printings[("dom", "234")], how="art and number"),
                _proposal(self.printings[("pdom", "234s")], how="art and number", finish="foil"),
            ],
            stamp_check="Check the artwork for a prerelease date stamp.",
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm = _vlm(name="Traxos, Scourge of Kroog", set_code="DOM", collector_number="234", finish_mark="dot", prerelease_date_stamp=False)
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, traxos)

            self.assertNotIn("stamp_check", out)
            self.assertEqual(len(out["proposals"]), 1)
            self.assertEqual((out["proposals"][0]["set"], out["proposals"][0]["collector_number"]), ("dom", "234"))
            self.assertTrue(out["read"]["nonfoil"])
            self.assertTrue(out["read"]["finish_confirmed"])
            self.assertTrue(scan_burst.confirmed_finish(out))

    def test_traxos_prerelease_date_stamp_protects_and_routes_twin(self):
        traxos = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": False, "language": "en"},
            proposals=[
                _proposal(self.printings[("dom", "234")], how="art and number"),
                _proposal(self.printings[("pdom", "234s")], how="art and number", finish="foil"),
            ],
            stamp_check="Check the artwork for a prerelease date stamp.",
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        # Case A: clear foil star + prerelease date stamp -> settles to pdom/234s foil
        vlm_clear = _vlm(
            name="Traxos, Scourge of Kroog",
            set_code="DOM",
            collector_number="234",
            finish_mark="star",
            foil_visual="foil",
            prerelease_date_stamp=True,
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_clear),
        ):
            settled = scan_vlm_resolve.escalate(b"primary", None, traxos)
            self.assertNotIn("stamp_check", settled)
            self.assertEqual((settled["proposals"][0]["set"], settled["proposals"][0]["collector_number"]), ("pdom", "234s"))
            self.assertEqual(settled["proposals"][0]["footer_codes"], ["dom"])
            self.assertTrue(settled["read"]["foil"])
            self.assertTrue(settled["read"]["finish_confirmed"])
            self.assertTrue(scan_burst.confirmed_finish(settled))

        # Case B: stamp detected but finish mark unclear -> NEVER mis-adds as plain dom/234 nonfoil
        vlm_unclear = _vlm(
            name="Traxos, Scourge of Kroog",
            set_code="DOM",
            collector_number="234",
            finish_mark="unclear",
            foil_visual="unclear",
            prerelease_date_stamp=True,
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_unclear),
        ):
            held = scan_vlm_resolve.escalate(b"primary", None, traxos)
            self.assertIn("stamp_check", held)
            self.assertFalse(held["read"].get("finish_confirmed"))
            self.assertFalse(scan_burst.confirmed_finish(held))

    def test_adaptive_automaton_frame_conflict_and_alternate_corner_routing(self):
        frame_conflict = _answer(
            selected_frame="alternate",
            frame_conflict=True,
            agreed_name="Adaptive Automaton",
            read={"name": "Adaptive Automaton", "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name")],
        )
        corners_mock = mock.Mock(return_value=[(1, 2), (3, 2), (3, 4), (1, 4)])
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
        ):
            out = scan_vlm_resolve.escalate(b"primary", b"alternate", frame_conflict, corners_fn=corners_mock)

        read_mock.assert_called_once_with(b"primary", [(1, 2), (3, 2), (3, 4), (1, 4)], b"alternate", [(0, 0), (1, 0), (1, 1), (0, 1)])
        corners_mock.assert_called_once_with(b"primary")
        self.assertNotIn("frame_conflict", out)
        self.assertTrue(out["read"]["name_exact"])
        self.assertEqual(out["read"]["sets"], ["M12"])
        self.assertEqual(out["read"]["numbers"], ["201"])
        self.assertTrue(out["read"]["finish_confirmed"])

    def test_steel_hellkite_collector_conflict_resolved_to_single_finish(self):
        hellkite_conflict = _answer(
            collector_conflict=True,
            read={"name": "Steel Hellkite", "name_exact": True, "sets": ["C14"], "numbers": ["270"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("c14", "270")], how="name")],
            visual={"confidence": "strong", "names": ["Steel Hellkite"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm = _vlm(name="Steel Hellkite", set_code="C14", collector_number="270", finish_mark="unclear", legibility="partial")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, hellkite_conflict)

            self.assertNotIn("collector_conflict", out)
            self.assertEqual(len(out["proposals"]), 1)
            self.assertEqual(out["proposals"][0]["how"], "art and number")
            self.assertEqual(out["proposals"][0]["finish"], "nonfoil")
            self.assertFalse(scan_vlm_resolve.needs_escalation(out))

    def test_burnished_hart_star_with_nonfoil_visual_stays_unconfirmed(self):
        hart = _answer(
            read={"name": "Burnished Hart", "name_exact": True, "sets": ["FDN"], "numbers": ["251"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("fdn", "251")], how="art and number")],
            visual={"confidence": "strong", "names": ["Burnished Hart"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        # Reproduces Qwen3-VL-4B FDN set-star trap: finish_mark="star" yet foil_visual="nonfoil"
        vlm = _vlm(name="Burnished Hart", set_code="FDN", collector_number="251", finish_mark="star", foil_visual="nonfoil")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, hart)

            self.assertFalse(out["read"].get("foil"))
            self.assertFalse(out["read"].get("finish_confirmed"))
            self.assertFalse(scan_burst.confirmed_finish(out))

    def test_solemn_simulacrum_name_conflict_and_etched_finish_protection(self):
        solemn = _answer(
            name_conflict=True,
            read={"name": "SOLEMN SIMULACRUM", "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[],
            visual={"confidence": "review", "names": [], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        # Star mark on nonfoil/foil/etched printing must NOT auto-confirm plain foil
        vlm = _vlm(name="Solemn Simulacrum", set_code="M21", collector_number="239", finish_mark="star", foil_visual="foil")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, solemn)

        self.assertNotIn("name_conflict", out)
        self.assertEqual(out["read"]["name"], "Solemn Simulacrum")
        self.assertTrue(out["read"]["name_exact"])
        self.assertEqual(out["proposals"][0]["how"], "name and number")
        self.assertFalse(out["read"].get("finish_confirmed"))

    def test_non_card_rejection_leaves_answer_unchanged(self):
        floor = _answer(
            name_conflict=True,
            read={"name": "", "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": ""},
            proposals=[],
            message="Couldn't read a card name.",
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value={"is_mtg_card": False, "name": None}),
        ):
            out = scan_vlm_resolve.escalate(b"floor", None, floor)
        self.assertEqual(out, floor)

        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=None),
        ):
            self.assertEqual(scan_vlm_resolve.escalate(b"floor", None, floor), floor)

    def test_lopo_missing_printing_never_falls_back_to_sibling_edition(self):
        # Remove FDN 251 (leaving C20 238 in catalogue for Burnished Hart)
        printings = {k: v for k, v in self.printings.items() if k != ("fdn", "251")}
        by_name = {**self.by_name, "Burnished Hart": [("c20", "238")]}
        frame_conflict = _answer(
            frame_conflict=True,
            read={"name": "Burnished Hart", "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("c20", "238")], how="name")],
            visual={"confidence": "strong", "names": ["Burnished Hart"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm = _vlm(name="Burnished Hart", set_code="FDN", collector_number="251")
        with (
            _patch_catalogue(printings, by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, frame_conflict)

        self.assertEqual(out["read"]["name"], "Burnished Hart")
        self.assertTrue(out["read"]["name_exact"])
        self.assertEqual(out["read"]["sets"], [])
        self.assertEqual(out["read"]["numbers"], [])
        self.assertTrue(all(p["how"] == "name" for p in out["proposals"]))
        self.assertNotIn("frame_conflict", out)

        # Even if prior state had name_exact=True and stale FDN 251 proposal, missing catalogue entry demotes to review
        stale = _answer(
            read={"name": "Burnished Hart", "name_exact": True, "sets": ["FDN"], "numbers": ["251"], "foil": False, "nonfoil": True, "finish_confirmed": True, "language": "en"},
            proposals=[_proposal(self.printings[("fdn", "251")], how="name and number")],
            visual={"confidence": "strong", "names": ["Burnished Hart"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        with (
            _patch_catalogue(printings, by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            demoted = scan_vlm_resolve.escalate(b"primary", None, stale)
        self.assertEqual(demoted["read"]["sets"], [])
        self.assertEqual(demoted["read"]["numbers"], [])
        self.assertFalse(demoted["read"].get("finish_confirmed"))
        self.assertTrue(all(p["how"] == "name" for p in demoted["proposals"]))

    def test_lopo_missing_prerelease_twin_blocks_plain_nonfoil_misadd(self):
        # Remove pdom/234s while keeping dom/234
        printings = {k: v for k, v in self.printings.items() if k != ("pdom", "234s")}
        by_name = {**self.by_name, "Traxos, Scourge of Kroog": [("dom", "234")]}
        traxos = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("dom", "234")], how="art and number")],
            stamp_check="Check the artwork for a prerelease date stamp.",
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm = _vlm(name="Traxos, Scourge of Kroog", set_code="DOM", collector_number="234", finish_mark="star", foil_visual="foil", prerelease_date_stamp=True)
        with (
            _patch_catalogue(printings, by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, traxos)

        self.assertTrue(out.get("collector_conflict"))
        self.assertIn("stamp_check", out)
        self.assertTrue(all(p["how"] == "name" for p in out["proposals"]))
        self.assertFalse(out["read"].get("finish_confirmed"))

    def test_strong_visual_conflict_refuses_unprinted_vlm_guess(self):
        hart = _answer(
            frame_conflict=True,
            read={"name": "", "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[],
            visual={"confidence": "strong", "names": ["Burnished Hart"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm = _vlm(name="Adaptive Automaton", set_code="M12", collector_number="999")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, hart)
        self.assertEqual(out, hart)

    def test_one_char_typo_finish_conflict_and_language_guards(self):
        # 1-char typo corroborated by DOM 234 + invalid language under language_conflict must NOT assume "en"
        traxos = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": True, "language": "", "language_conflict": True},
            proposals=[_proposal(self.printings[("dom", "234")], how="art and number")],
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm_dot = _vlm(name="Traxos, Scurge of Kroog", set_code="DOM", collector_number="234", language="xx", finish_mark="dot", foil_visual="nonfoil")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_dot),
        ):
            out = scan_vlm_resolve.escalate(b"primary", None, traxos)

        self.assertEqual(out["read"]["name"], "Traxos, Scourge of Kroog")
        self.assertEqual(out["read"]["language"], "")
        self.assertTrue(out["read"].get("language_conflict"))
        # finish_mark="dot" contradicts OCR read["foil"]=True -> flags foil_conflict
        self.assertTrue(out["read"].get("foil_conflict"))
        self.assertFalse(out["read"].get("finish_confirmed"))

        # Valid language normalization ("JP" -> "ja") without conflict confirms finish cleanly
        traxos_jp = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": False, "language": "", "language_conflict": True},
            proposals=[_proposal(self.printings[("dom", "234")], how="art and number")],
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm_jp = _vlm(name="Traxos, Scurge of Kroog", set_code="DOM", collector_number="234", language="JP", finish_mark="dot", foil_visual="nonfoil")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_jp),
        ):
            out_jp = scan_vlm_resolve.escalate(b"primary", None, traxos_jp)
            self.assertEqual(out_jp["read"]["language"], "ja")
            self.assertNotIn("language_conflict", out_jp["read"])
            self.assertTrue(out_jp["read"]["finish_confirmed"])
            self.assertTrue(scan_burst.confirmed_finish(out_jp))

    def test_rarity_prefixed_and_fraction_collector_numbers_normalize_like_scan_vlm(self):
        # Cached or mocked VLM dicts with rarity markers must normalize identically to scan_vlm._normalize_collector_number
        traxos_blank = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("dom", "234")], how="name")],
            visual={"confidence": "strong", "names": ["Traxos, Scourge of Kroog"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        for raw_num, expected_set, expected_num in (
            ("234/269 R", "DOM", "234"),
            ("R 0234", "DOM", "234"),
            ("C 0270", "C14", "270"),
        ):
            name = "Traxos, Scourge of Kroog" if expected_set == "DOM" else "Steel Hellkite"
            base = traxos_blank if expected_set == "DOM" else _answer(
                collector_conflict=True,
                read={"name": "Steel Hellkite", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
                proposals=[_proposal(self.printings[("c14", "270")], how="name")],
                visual={"confidence": "strong", "names": ["Steel Hellkite"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
            )
            vlm = _vlm(name=name, set_code=expected_set, collector_number=raw_num)
            with (
                _patch_catalogue(self.printings, self.by_name),
                mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
                mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm),
            ):
                resolved = scan_vlm_resolve.escalate(b"primary", None, base)
            self.assertEqual(resolved["read"]["sets"], [expected_set])
            self.assertEqual(resolved["read"]["numbers"], [expected_num])
            self.assertEqual((resolved["proposals"][0]["set"], resolved["proposals"][0]["collector_number"]), (expected_set.lower(), expected_num))

    def test_vlm_footer_misread_preserves_settled_art_and_number_with_inexact_ocr_name(self):
        # Settled single-finish art-and-number + strong visual (C01) short-circuits VLM altogether.
        settled = _answer(
            read={"name": None, "name_exact": False, "sets": ["C14"], "numbers": ["270"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("c14", "270")], how="art and number")],
            visual={"confidence": "strong", "names": ["Steel Hellkite"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm_bad_set = _vlm(name="Steel Hellkite", set_code="RDN", collector_number="270")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_bad_set) as read_mock,
        ):
            self.assertFalse(scan_vlm_resolve.needs_escalation(settled))
            out = scan_vlm_resolve.escalate(b"primary", None, settled)
        read_mock.assert_not_called()
        self.assertIs(out, settled)
        self.assertEqual(out["read"]["sets"], ["C14"])
        self.assertEqual(out["proposals"][0]["how"], "art and number")

        # Unsettled multi-finish art-and-number with inexact OCR name still escalates and preserves edition on VLM misread.
        unsettled = _answer(
            read={"name": None, "name_exact": False, "sets": ["M12"], "numbers": ["201"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="art and number")],
            visual={"confidence": "strong", "names": ["Adaptive Automaton"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        vlm_bad_m12 = _vlm(name="Adaptive Automaton", set_code="RDN", collector_number="201")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_bad_m12) as read_mock,
        ):
            out2 = scan_vlm_resolve.escalate(b"primary", None, unsettled)
        read_mock.assert_called_once()
        self.assertEqual(out2["read"]["name"], "Adaptive Automaton")
        self.assertTrue(out2["read"]["name_exact"])
        self.assertEqual(out2["read"]["sets"], ["M12"])
        self.assertEqual(out2["proposals"][0]["how"], "art and number")

    def test_recognize_capture_api_disabled_footer_and_enabled_integration(self):
        unsettled = _answer(
            read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="art and number")],
        )
        # Disabled by default -> zero escalation calls
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.enabled", return_value=False),
            mock.patch("decklab.lib.api.collection_scan._read_frame", return_value=([], unsettled)),
            mock.patch("decklab.lib.scan_collector_line_art.check_unmapped_promos", side_effect=lambda a, *_: a),
            mock.patch("decklab.lib.api.collection_scan._unmarked_review", return_value={}),
            mock.patch("decklab.lib.scan_vlm_resolve.escalate") as escalate_mock,
        ):
            res = collection_scan.recognize_capture((b"img", ".jpg"))
        escalate_mock.assert_not_called()
        self.assertNotIn("finish_confirmed", res["read"])

        # Footer close-up -> NEVER escalated even when enabled
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.enabled", return_value=True),
            mock.patch("decklab.lib.api.collection_scan._recognize", return_value=([], unsettled)),
            mock.patch("decklab.lib.scan_vlm_resolve.escalate") as escalate_mock,
        ):
            collection_scan.recognize_capture((b"img", ".jpg"), footer={"set": "m12", "number": "201"})
        escalate_mock.assert_not_called()

        # Enabled whole-card capture -> escalates and exposes finish_confirmed in API payload
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.enabled", return_value=True),
            mock.patch("decklab.lib.api.collection_scan._read_frame", return_value=([], unsettled)),
            mock.patch("decklab.lib.scan_collector_line_art.check_unmapped_promos", side_effect=lambda a, *_: a),
            mock.patch("decklab.lib.api.collection_scan._unmarked_review", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()),
        ):
            res_on = collection_scan.recognize_capture((b"img", ".jpg"))
        self.assertTrue(res_on["read"]["finish_confirmed"])
        self.assertTrue(res_on["read"]["nonfoil"])
        self.assertEqual(res_on["proposals"][0]["language"], "en")
        self.assertEqual(res_on["proposals"][0]["how"], "art and number")

    def test_policy_b_corroborated_partial_nonfoil_confirms_and_clears_stamped_twin(self):
        vlm_m12 = _vlm(
            name="Adaptive Automaton", set_code="M12", collector_number="201",
            finish_mark="dot", legibility="partial", prerelease_date_stamp=False,
        )
        # Case 1: matching nonfoil_panel on plain multi-finish card (mirrors C01).
        ans_panel = _answer(
            read={"name": "Adaptive Automaton", "name_exact": False, "sets": ["M12"], "numbers": ["201"],
                  "foil": False, "nonfoil": True, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
            nonfoil_panel=("Adaptive Automaton", "m12", "201", "en"),
        )
        # Case 2: pixel_dot on read without nonfoil_panel, exact printing and language match.
        ans_pixel = _answer(
            read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                  "foil": False, "nonfoil": True, "pixel_dot": True, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_m12),
        ):
            out_panel = scan_vlm_resolve.escalate(b"p1", b"p2", ans_panel)
            out_pixel = scan_vlm_resolve.escalate(b"p1", b"p2", ans_pixel)
            for out in (out_panel, out_pixel):
                self.assertTrue(out["read"]["finish_confirmed"])
                self.assertTrue(out["read"]["nonfoil"])
                self.assertFalse(out["read"]["foil"])
                self.assertFalse(scan_vlm_resolve.needs_escalation(out))

        # Case 3: prerelease twin (dom/234 vs foil-only pdom/234s, mirrors C10) clears stamp_check.
        ans_twin = _answer(
            read={"name": "Traxos, Scourge of Kroog", "name_exact": True, "sets": ["DOM"], "numbers": ["234"],
                  "foil": False, "nonfoil": True, "pixel_dot": True, "language": "en"},
            proposals=[
                _proposal(self.printings[("dom", "234")], how="name and number"),
                _proposal(self.printings[("pdom", "234s")], how="name and number", finish="foil"),
            ],
            nonfoil_panel=("Traxos, Scourge of Kroog", "dom", "234", "en"),
            stamp_check="Check the artwork for a prerelease date stamp.",
            stamp_source=("dom", "234"),
        )
        vlm_traxos = _vlm(
            name="Traxos, Scourge of Kroog", set_code="DOM", collector_number="234",
            finish_mark="dot", legibility="partial", prerelease_date_stamp=False,
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_traxos),
        ):
            out_twin = scan_vlm_resolve.escalate(b"p1", b"p2", ans_twin)
        self.assertTrue(out_twin["read"]["finish_confirmed"])
        self.assertTrue(out_twin["read"]["nonfoil"])
        self.assertNotIn("stamp_check", out_twin)
        self.assertEqual([(p["set"], p["collector_number"]) for p in out_twin["proposals"]], [("dom", "234")])

    def test_policy_b_blocks_uncorroborated_mismatched_or_conflicted_partial_nonfoil(self):
        vlm_partial_dot = _vlm(
            name="Adaptive Automaton", set_code="M12", collector_number="201",
            finish_mark="dot", legibility="partial", prerelease_date_stamp=False,
        )
        vlm_partial_star = _vlm(
            name="Adaptive Automaton", set_code="M12", collector_number="201",
            finish_mark="star", foil_visual="foil", legibility="partial", prerelease_date_stamp=False,
        )
        blocked_cases = (
            # Uncorroborated partial dot (foil hallucination guard: 5858#04 / a439#03)
            ("uncorroborated", vlm_partial_dot, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": False, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
            )),
            # pixel_dot on wrong printing
            ("wrong_printing", vlm_partial_dot, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["FDN"], "numbers": ["723"],
                      "foil": False, "nonfoil": True, "pixel_dot": True, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name")],
                nonfoil_panel=("Adaptive Automaton", "fdn", "723", "en"),
            )),
            # collector_conflict without matching nonfoil_panel
            ("collector_conflict", vlm_partial_dot, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": False, "nonfoil": True, "pixel_dot": True, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                collector_conflict=True,
            )),
            # frame_conflict without matching nonfoil_panel
            ("frame_conflict", vlm_partial_dot, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": False, "nonfoil": True, "pixel_dot": True, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                frame_conflict=True,
            )),
            # OCR foil or foil_conflict blocks partial dot
            ("ocr_foil", vlm_partial_dot, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": True, "pixel_dot": True, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                nonfoil_panel=("Adaptive Automaton", "m12", "201", "en"),
            )),
            # Partial star never confirms foil even if OCR saw foil
            ("partial_star", vlm_partial_star, _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": True, "language": "en"},
                proposals=[_proposal(self.printings[("m12", "201")], how="name and number", finish="foil")],
            )),
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
        ):
            for label, vlm_out, ans in blocked_cases:
                with self.subTest(case=label), mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_out):
                    out = scan_vlm_resolve.escalate(b"p1", b"p2", ans)
                    self.assertFalse(out["read"].get("finish_confirmed"), label)

    def test_burst_corners_reused_without_calling_corners_fn_and_stripped(self):
        c1 = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
        c2 = [[0.12, 0.12], [0.88, 0.12], [0.88, 0.88], [0.12, 0.88]]
        c_fallback = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
        base = _answer(
            read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                  "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
            _burst_corners=(c1, c2),
        )
        corners_calls = []
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
        ):
            resolved = scan_vlm_resolve.escalate(
                (b"pri", "jpg"), (b"alt", "jpg"), base,
                corners_fn=lambda b: corners_calls.append(b) or c_fallback,
            )
        self.assertEqual(corners_calls, [])
        self.assertEqual(read_mock.call_args.args, (b"pri", c1, b"alt", c2))
        self.assertNotIn("_burst_corners", resolved)

        # Partial _burst_corners=(c1, None) only calls corners_fn for the missing alternate slot.
        partial_base = dict(base, _burst_corners=(c1, None))
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
        ):
            scan_vlm_resolve.escalate(
                (b"pri", "jpg"), (b"alt", "jpg"), partial_base,
                corners_fn=lambda b: corners_calls.append(b) or c_fallback,
            )
        self.assertEqual(corners_calls, [b"alt"])
        self.assertEqual(read_mock.call_args.args, (b"pri", c1, b"alt", c_fallback))

    @unittest.skipUnless(scan_vlm.scan_printing_match.available(), "optional scanner image libraries")
    def test_defocused_burst_short_circuits_vlm_and_traces_skip(self):
        from io import BytesIO

        from PIL import Image, ImageDraw

        from decklab.lib import scan_trace

        def make_card(*, crisp_title=False, shade=100):
            buf = BytesIO()
            with Image.new("RGB", (480, 672), (shade, shade, shade)) as img:
                if crisp_title:
                    draw = ImageDraw.Draw(img)
                    for x in range(30, 440, 4):
                        for y in range(28, 76, 4):
                            c = (245, 245, 245) if ((x + y) // 4) % 2 == 0 else (10, 10, 10)
                            draw.rectangle((x, y, x + 2, y + 2), fill=c)
                img.save(buf, format="PNG")
            return buf.getvalue()

        corners = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
        blur_a = make_card(crisp_title=False, shade=95)
        blur_b = make_card(crisp_title=False, shade=105)
        crisp = make_card(crisp_title=True, shade=100)
        empty_ocr = _answer(
            read={"name": None, "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": ""},
            proposals=[_proposal(self.printings[("c14", "270")], how="name")],
            visual={"confidence": "review", "names": ["Steel Hellkite"], "corners": corners},
            _burst_corners=(corners, corners),
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
            scan_trace.capture() as trace,
        ):
            skipped = scan_vlm_resolve.escalate(blur_a, blur_b, empty_ocr)
        read_mock.assert_not_called()
        self.assertIs(skipped, empty_ocr)
        vlm_events = [e for e in trace if e.get("stage") == "vlm"]
        self.assertEqual(len(vlm_events), 1)
        self.assertEqual(vlm_events[0]["skipped"], "defocused")
        self.assertLess(vlm_events[0]["max_title_lap"], 60.0)
        self.assertLess(vlm_events[0]["max_footer_lap"], 70.0)

        # Single-frame defocused capture (alt_bytes=None) also short-circuits VLM cleanly.
        single_empty = dict(empty_ocr, _burst_corners=(corners, None))
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm()) as read_mock,
            scan_trace.capture() as single_trace,
        ):
            skipped_single = scan_vlm_resolve.escalate(blur_a, None, single_empty)
        read_mock.assert_not_called()
        self.assertIs(skipped_single, single_empty)
        self.assertEqual([e["skipped"] for e in single_trace if e.get("stage") == "vlm"], ["defocused"])

        # Alternate frame present WITHOUT corners, crisp title, or valid OCR token must NOT short-circuit VLM.
        missing_alt_corners = dict(empty_ocr, _burst_corners=(corners, None))
        with_ocr = dict(empty_ocr, read={**empty_ocr["read"], "sets": ["C14"]})
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=None) as read_mock,
        ):
            scan_vlm_resolve.escalate(blur_a, blur_b, missing_alt_corners, corners_fn=lambda _: None)
            scan_vlm_resolve.escalate(crisp, blur_b, empty_ocr)
            scan_vlm_resolve.escalate(blur_a, blur_b, with_ocr)
        self.assertEqual(read_mock.call_count, 3)

    def test_strong_art_settled_accepts_name_and_number_with_strict_guards(self):
        corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
        strong = {"confidence": "strong", "names": ["Adaptive Automaton"], "corners": corners}
        base_read = {
            "name": "Adaptive Automaton",
            "name_exact": False,
            "sets": ["M12"],
            "numbers": ["201"],
            "foil": False,
            "nonfoil": True,
            "finish_confirmed": True,
            "finish_mark_near_number": True,
            "language": "en",
        }
        settled = _answer(
            read=dict(base_read),
            proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
            visual=strong,
        )
        settled_collector_visual = _answer(
            read=dict(base_read),
            proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
            visual=None,
            collector_visual=strong,
        )
        must_escalate = (
            ("no_visual", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")], visual=None)),
            ("review_visual", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                      visual={"confidence": "review", "names": ["Adaptive Automaton"], "corners": corners})),
            ("wrong_visual_name", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                          visual={"confidence": "strong", "names": ["Steel Hellkite"], "corners": corners})),
            ("multi_visual_names", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                           visual={"confidence": "strong", "names": ["Adaptive Automaton", "Steel Hellkite"], "corners": corners})),
            ("disagreeing_read_name", _answer(read={**base_read, "name": "Steel Hellkite"},
                                              proposals=[_proposal(self.printings[("m12", "201")], how="name and number")], visual=strong)),
            ("unconfirmed_finish", _answer(read={**base_read, "nonfoil": False, "finish_confirmed": False, "finish_mark_near_number": False},
                                           proposals=[_proposal(self.printings[("m12", "201")], how="name and number")], visual=strong)),
            ("stamp_check", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                    visual=strong, stamp_check=True)),
            ("collector_conflict", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                           visual=strong, collector_conflict=True)),
            ("frame_conflict", _answer(read=dict(base_read), proposals=[_proposal(self.printings[("m12", "201")], how="name and number")],
                                       visual=strong, frame_conflict=True)),
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
        ):
            self.assertFalse(scan_vlm_resolve.needs_escalation(settled))
            self.assertFalse(scan_vlm_resolve.needs_escalation(settled_collector_visual))
            for label, candidate in must_escalate:
                with self.subTest(case=label):
                    self.assertTrue(scan_vlm_resolve.needs_escalation(candidate), label)


if __name__ == "__main__":
    unittest.main()
