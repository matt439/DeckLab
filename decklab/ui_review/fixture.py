"""Disposable rendered-review data and HTTP worker; never production startup.

Imports are standard library only. The CLI installs fixture guards before importing
application code. Tests may use review_fixture inside their already guarded process.
Result JSON is invented renderer input, not simulation or authentication acceptance.
"""
import argparse
import contextlib
import copy
import ipaddress
import json
import os
import re
import sys
import time
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

REPO = Path(__file__).resolve().parents[2]
FIXTURE_TYPE = "decklab-ui-review-v1"
HOME = "casual/safari-fixture"
MEMBER = "user2/casual/member-fixture"
HOME_TEST = "a" * 64
MEMBER_TEST = "b" * 64
PAIR_KEY = "d" * 64
PROFILES = ("matt", "user1", "user2")
CASES = ("complete", "stale", "failed", "running", "unknown-counts", "library-failed",
         "scan-missing-set", "scan-set-only", "scan-artwork", "scan-burst-conflict", "scan-mystic",
         "scan-name-only", "scan-missing-finish", "scan-mystic-star", "scan-shared-footer")
FORGE = {"ok": True, "installed": True, "version": "synthetic-review", "error": None, "workers": 1}


def _write_json(path, value):
    """Publish a complete control record, so a polling parent never sees half JSON."""
    pending = path.with_name(path.name + ".pending")
    pending.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def validate_runtime(runtime, run_id, *, _fresh=True):
    """Accept only the parent's new, explicitly marked runtime directory."""
    if not isinstance(run_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{16,128}", run_id) is None:
        raise ValueError("Review run id must contain 16 to 128 safe characters")
    supplied = Path(runtime)
    if not supplied.is_absolute() or supplied.is_symlink():
        raise ValueError("Review runtime must be an absolute, unlinked directory")
    runtime = supplied.resolve(strict=True)
    if not runtime.is_dir() or runtime == Path(runtime.anchor) or runtime.is_relative_to(REPO):
        raise ValueError("Review runtime must be a new temporary directory outside the checkout")
    expected = {"fixture_type": FIXTURE_TYPE, "run_id": run_id}
    marker = runtime / "owner.json"
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 1024:
        raise ValueError("Review runtime lacks its parent's ownership marker")
    try:
        owner = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError("Review runtime ownership marker is invalid") from error
    initial = {p.name for p in runtime.iterdir()}
    log = runtime / "fixture.log"
    if owner != expected or (_fresh and not {"owner.json"} <= initial <= {"owner.json", "fixture.log"}) \
            or ("fixture.log" in initial and (log.is_symlink() or not log.is_file())):
        raise ValueError("Review runtime is not a fresh directory owned by this run")
    return runtime


def worker_audit(event, args):
    """Dedicated-worker accident guard; installed only by main, never at import."""
    if event in {"socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg"}:
        address = args[1]
        if not isinstance(address, tuple) or not address:
            raise RuntimeError("Review fixture permits loopback sockets only")
        try:
            local = ipaddress.ip_address(address[0]).is_loopback
        except ValueError:
            local = address[0] == "localhost"
        if not local:
            raise RuntimeError("Review fixture denies non-loopback access")
    if event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex", "socket.gethostbyaddr"} \
            and args[0] not in {None, "127.0.0.1", "::1", "localhost"}:
        raise RuntimeError("Review fixture denies external DNS")
    if event == "socket.getnameinfo":
        try:
            local = ipaddress.ip_address(args[0][0]).is_loopback
        except (ValueError, TypeError, IndexError):
            local = False
        if not local:
            raise RuntimeError("Review fixture denies external reverse DNS")
    if event in {"subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn", "os.exec", "pty.spawn"}:
        raise RuntimeError("Review fixture denies child processes")


def install_worker_audit():
    """Fail closed if an earlier audit hook silently refuses this registration."""
    marker, installed = object(), False

    def audit(event, args):
        nonlocal installed
        if event == "decklab.ui_review.audit.ready" and args == (marker,):
            installed = True
        worker_audit(event, args)

    sys.addaudithook(audit)
    sys.audit("decklab.ui_review.audit.ready", marker)
    if not installed:
        raise RuntimeError("Review worker accident guards could not be installed")


def _template(name):
    return json.loads(Path(__file__).with_name("data").joinpath(name + ".json").read_text(encoding="utf-8"))


def variant_payload(member=False, case="complete"):
    answer = _template("variant")
    test = answer["test"]
    test["test"] = MEMBER_TEST if member else HOME_TEST
    test["base"].update(id=MEMBER if member else HOME,
                        title="Synthetic member woodland deck" if member else "Synthetic home woodland deck")
    test["by"] = "User2" if member else "Matt"
    if case == "failed":
        answer.update(status="error", verdict="error", words="This synthetic test failed",
                      error="Synthetic fixture: no games could be read.")
        test.update(outcome="error", looks=[])
    elif case == "running":
        answer.update(status="running", verdict=None, words=None,
                      job={"status": "running", "done": 200, "total": 1600, "next_look": 400,
                           "seconds": 90, "ahead": 0, "pairs": {}, "may_stop": False,
                           "range": {"delta": .02, "low": -.03, "high": .07}})
    return answer


def pair_payload(case="complete"):
    answer = _template("pair")
    if case == "stale":
        answer["sides"][0]["current"] = False
    elif case == "failed":
        answer.update(status="error", result=None, error="Synthetic fixture: the saved run failed.")
    return answer


def _control(path, permitted, default):
    if not path.exists():
        return default
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64:
        raise RuntimeError("Review control is not a bounded regular file")
    value = path.read_text(encoding="utf-8").strip()
    if value not in permitted:
        raise RuntimeError("Review control contains an unsupported value")
    return value


def _seed_kept_draft(fixture):
    """Keep a real MemoryStore draft from the fresh synthetic edit response."""
    with urlopen(fixture.base_url + "/api/deck/edit?id=" + HOME, timeout=10) as response:
        current = json.load(response)
    fields = {key: value for key, value in current["fields"].items() if key != "format"}
    base_lists = {section: [{key: value for key, value in row.items()
                             if key in {"qty", "name", "set", "number"}} for row in rows]
                  for section, rows in current["lists"]["target"].items() if section != "considering"}
    draft_lists = copy.deepcopy(base_lists)
    forest = next(row for row in draft_lists["Deck"] if row["name"] == "Forest")
    if forest["qty"] != 52:
        raise RuntimeError("Fresh review fixture must begin with 52 Forest")
    forest["qty"] = 53
    prose = {key: value or "" for key, value in current["prose"].items()}
    content = {"v": 1, "saved": 946684800000, "sha256": current["sha256"], "starting": False,
               "base": {"lists": base_lists, "fields": fields, "prose": prose, "considering": []},
               "lists": draft_lists, "fields": copy.deepcopy(fields), "addSection": "Deck",
               "considering": [], "consideringMoves": [], "promotionReview": False,
               "promotionAccepted": None, "promotionAcknowledged": None, "promotionUnavailable": False,
               "prose": copy.deepcopy(prose), "markCurrent": False}
    fixture.state.deck_draft_put("matt", HOME, "target", content, 0, device="Synthetic review device")
    legacy = copy.deepcopy(content)
    legacy["prose"]["notes"] = "Private former player draft"
    legacy["fields"]["player"] = "wife"
    fixture.state.deck_draft_put("user1", HOME, "target", legacy, 0, device="Synthetic former player device")
    fixture.state.new_deck_draft_put("user1", "home", "", legacy, 0, device="Synthetic former player device")
    fixture.state._original_kit_notes = {
        "user1": [{"id": "fixture-box", "name": "Box", "notes": "Former owner's accessory note"}],
        "matt": [{"id": "fixture-sleeves", "name": "Sleeves", "notes": "Collector's original note"}],
    }


def _seed_game_history(fixture):
    """A household-only record alongside the composition fixture's shared game."""
    from decklab.lib.state import Actor, rules

    def side(deck_id, title, forests, player):
        sections = {"Deck": [{"qty": forests, "name": "Forest", "set": None,
                              "number": None, "finish": "nonfoil"}]}
        frozen = {"id": deck_id, "version": "target", "sections": sections}
        return {**frozen, "sha256": rules.record_sha(frozen), "title": title, "player": player, "mulligans": 0}

    home = side(HOME, "Earlier woodland list", 58, "Matt")
    other = side("casual/retired-review-list", "Retired household list", 60, "User1")
    stamp = "2000-01-03T12:00:00+00:00"
    fixture.state.play_put("games", {
        "kind": "games", "id": "2" * 32, "version": 1, "revision": 1, "created_on": stamp,
        "updated_on": stamp, "updated_by": "Matt", "date": "2000-01-03", "space": "home", "result": "a",
        "sides": [home, other], "notes": "Fixture notes for the household only.",
    }, None, Actor("matt", "Matt"), "Seed fixture game history")


def _install_handler(fixture, runtime, run_id, *, packing=False, evaluation=False, buying=False, precon_ideas=False,
                     first_use=False, counter_kit=False, wishlist_checks=False, sharing_review=False):
    base_handler = fixture.httpd.RequestHandlerClass
    profile_path, case_path = runtime / "profile.txt", runtime / "case.txt"

    class ReviewHandler(base_handler):
        def _identify(self, host):
            who = _control(profile_path, PROFILES, "matt")
            return {"profile": who, "email": f"{who}@example.com", "remote": True}

        def _route(self):
            from decklab.lib.api import ApiError

            split = urlsplit(self.path)
            path, query = split.path, parse_qs(split.query)
            if self.command not in {"GET", "HEAD"}:
                if sharing_review and self.command == "PUT" and path == "/api/visibility":
                    return super()._route()
                if wishlist_checks and self.command == "POST" and path in {
                    "/api/profiles/matt/wishlist", "/api/profiles/user1/wishlist",
                }:
                    return super()._route()
                if counter_kit and self.command == "POST" and path == "/api/dice/save":
                    return super()._route()
                if first_use and self.command == "POST" and path in {
                    "/api/collection/scan", "/api/collection/scan/printings", "/api/collection/scan/sets",
                    "/api/collection/import/preview", "/api/collection/import/apply",
                }:
                    return super()._route()
                if precon_ideas and self.command == "POST" and path in {
                    "/api/decks", "/api/precons/add", "/api/precons/start", "/api/precons/trial/keep",
                }:
                    return super()._route()
                if buying and self.command == "POST" and path in {
                    "/api/shopping/queue/combined", "/api/shopping/queue", "/api/shopping/order/preview",
                    "/api/shopping/order/apply", "/api/receipt/preview", "/api/receipt/apply",
                    "/api/assembly/preview", "/api/assembly/checklist", "/api/profiles/matt/deck-checklist",
                }:
                    return super()._route()
                if evaluation and self.command == "POST" and path in {
                    "/api/decklist/parse", "/api/decks", "/api/deck/draft", "/api/deck/save", "/api/collection/save",
                }:
                    return super()._route()
                if packing and self.command == "POST" and path in {
                    "/api/assembly/preview", "/api/assembly/checklist", "/api/assembly/built",
                    "/api/accessories/assign", "/api/deck/save", "/api/deck/box-check", "/api/deck/box-repair",
                    "/api/collection/storage-map",
                }:
                    return super()._route()
                if self.command != "POST" or path not in {"/api/deck/check", "/api/deck/cuts", "/api/deck/bracket-replacements"}:
                    raise ApiError(403, "This synthetic review fixture permits only reads and dry-run deck checks.")
                return super()._route()
            if path == "/_ui_review/ready":
                if self.headers.get("X-DeckLab-Review-Run") != run_id:
                    raise ApiError(403, "Review identity challenge did not match this disposable run.")
                return self._send_json(200, {"fixture_type": FIXTURE_TYPE, "run_id": run_id, "isolated": True})
            case = _control(case_path, CASES, "complete")
            if path == "/api/activity":
                from .family_data import activity

                return self._send_json(200, activity())
            if path in {"/api/settings/maintenance", "/api/visits", "/api/settings/members"}:
                from .family_data import settings

                return self._send_json(200, settings(path))
            if path == "/api/decks" and case == "library-failed":
                return self._send_json(503, {"error": "Synthetic fixture: the deck library could not be read.",
                                             "reason": "database"})
            if path == "/api/variant":
                from decklab.lib.api import variant_page

                answer = variant_payload(query.get("test", [HOME_TEST])[0] == MEMBER_TEST, case)
                answer["may_edit"] = variant_page._may_edit(answer["test"]["base"]["id"])
                return self._send_json(200, answer)
            wishlist = re.fullmatch(r"/api/profiles/(matt|user2)/wishlist", path)
            if wishlist:
                from decklab.lib.api import wishlists

                answer = wishlists.get_wishlist(wishlist[1])
                if case == "unknown-counts":
                    for entry in answer["entries"]:
                        entry["have"] = {"owned": None, "on_the_way": None}
                    answer["warnings"].append("Synthetic fixture: collection counts unavailable.")
                return self._send_json(200, answer)
            if path == "/api/matchup":
                return self._send_json(200, pair_payload(case))
            if path == "/api/forge/unfinished":
                return self._send_json(200, {"available": False, "unfinished": []})
            if path == "/api/matchups":
                running = ([{"key": "synthetic-shell-run", "status": "running", "kind": "gauntlet",
                             "title": "Synthetic shell run", "done": 200, "total": 1600, "may_stop": False}]
                           if case == "running" else [])
                return self._send_json(200, {"running": running, "results": [], "choices": [200, 400, 800, 1600, 3200],
                                             "default_games": 800, "forge": FORGE, "workers": 1, "batch_size": 25})
            if path == "/api/variants":
                return self._send_json(200, {"results": [], "tests": [], "rows": [], "forge": FORGE})
            if path == "/api/gauntlet/summary":
                return self._send_json(200, {"overall": None, "played": 0, "of": 20, "games": 0})
            if path == "/api/gauntlet":
                return self._send_json(200, {"catalogue": False, "format": "constructed", "build_command": None})
            if path == "/api/gauntlet/catalogue":
                return self._send_json(200, {"built": None, "format": query.get("format", ["commander"])[0],
                                             "build_command": None, "standard": None})
            return super()._route()

    fixture.httpd.RequestHandlerClass = ReviewHandler
    fixture.httpd.remote = True  # Synthetic identity adapter only, never authentication acceptance.


@contextlib.contextmanager
def review_fixture(runtime, run_id, *, lifecycle=None, _validated=False, packing=False, evaluation=False,
                   buying=False, precon_ideas=False, first_use=False, card_viewer=False, counter_kit=False,
                   wishlist_checks=False, sharing_review=False, game_history=False):
    """Real web assets over disposable inventory; restore all patches on exit.

    Call only inside a dedicated worker or the guarded fixture test runner. This
    context changes the same process-global app backends as FixtureServer.
    """
    # The CLI validates freshness before install(), whose guarded test support may
    # create its own temporary log/slot directories under the parent's TMPDIR.
    # Still verify marker, nonce and path after install; only that internal call
    # skips the second empty-directory check. Direct factory calls stay strict.
    runtime = validate_runtime(runtime, run_id, _fresh=not _validated)
    from decklab.safari import fixture_data
    from decklab.safari.fixture import FixtureServer

    config = copy.deepcopy(fixture_data.CONFIG)
    config["profiles"].append({"id": "user1", "name": "User1", "role": "member", "space": "home",
                               "plays_as": "wife", "emails": ["user1@example.com"]})
    config["profiles"].append({"id": "user2", "name": "User2", "role": "member", "space": "user2",
                               "emails": ["user2@example.com"]})
    from . import composition_data
    original_rows = fixture_data.card_rows
    original_seed = fixture_data.seed

    def seed_cards(root):
        original_seed(root)
        if evaluation:
            composition_data.seed_role_tags(root)
        if first_use:
            folder = root / "decklab/data/images/small/tst"
            folder.mkdir(parents=True, exist_ok=True)
            thumbnail = Path(fixture_data.__file__).with_name("card.jpg").read_bytes()
            for number in range(101, 113):
                (folder / f"{number}.jpg").write_bytes(thumbnail)

    def card_rows():
        rows = composition_data.card_rows(original_rows, evaluation=evaluation)
        if first_use:
            # The scanner fixture presents two physically distinct finishes of this printing.
            next(row for row in rows if row["name"] == "Elvish Mystic")["finishes"] = ["nonfoil", "foil"]
            for code, number, finishes in (("tst", "151", ["nonfoil", "foil"]), ("ptst", "151s", ["foil"])):
                rows.append({"name": "Finish Witness", "id": f"review-finish-{code}", "oracle_id": "review-finish",
                             "set": code, "set_name": code.upper(), "set_type": "expansion" if code == "tst" else "promo",
                             "collector_number": number, "layout": "normal", "games": ["paper"],
                             "type_line": "Creature", "finishes": finishes})
            for number in range(101, 113):
                rows.append({"name": "Printing Witness", "id": f"review-witness-{number}", "oracle_id": "review-witness",
                             "set": "tst", "set_name": "Scanner Fixture", "set_type": "expansion", "collector_number": str(number),
                             "layout": "normal", "games": ["paper"], "finishes": ["nonfoil", "foil"], "type_line": "Creature",
                             "image_uris": {"small": "https://invalid.example/small/fixture.jpg"}})
            for code, name, number in (("lea", "Limited Edition Alpha", "232"),
                                       ("leb", "Limited Edition Beta", "233"), ("2ed", "Unlimited Edition", "233")):
                rows.append({"name": "Black Lotus", "id": f"review-lotus-{code}", "oracle_id": "review-lotus",
                             "set": code, "set_name": name, "set_type": "core", "collector_number": number,
                             "layout": "normal", "games": ["paper"], "finishes": ["nonfoil"], "type_line": "Artifact"})
        if first_use or card_viewer:
            elf = next(row for row in rows if row["name"] == "Llanowar Elves")
            rows.append(dict(elf, id="review-foundations-227", set="fdn", collector_number="227",
                             finishes=["nonfoil", "foil"] if card_viewer else elf["finishes"],
                             set_name="Foundations", image_uris={}))
        if buying:
            original = next(row for row in rows if row["name"] == "Synthetic spare Elf")
            original["prices"] = {"usd": "3.00"}
            rows.append(dict(original, id="review-printing-12", collector_number="12", prices={"usd": "1.00"}))
        return rows

    with mock.patch.object(fixture_data, "CONFIG", config), \
            mock.patch.object(fixture_data, "seed", seed_cards), \
            mock.patch.object(fixture_data, "card_rows", card_rows), \
            mock.patch("tempfile.tempdir", str(runtime)), FixtureServer(allow_precons=precon_ideas) as fixture, \
            contextlib.ExitStack() as adapters:
        if first_use:
            from decklab.lib import scan, scan_collector_line, scan_printing_footer, scan_printing_match, scan_printing_review, scan_visual
            from decklab.lib.api import collection_scan

            first_burst_folder = None
            first_burst_case = None

            def scan_lines(path):
                nonlocal first_burst_folder, first_burst_case
                case = _control(runtime / "case.txt", CASES, "complete")
                if case in ("scan-burst-conflict", "scan-mystic-star"):
                    # One temporary directory per image, even when OCR retries a title/footer strip.
                    if case != first_burst_case:
                        first_burst_case, first_burst_folder = case, path.parent
                    if case == "scan-mystic-star":
                        footer = "SFT * EN" if path.parent == first_burst_folder else "SFT EN"
                        return ["Elvish Mystic", "R 0002", footer]
                    return ["Llanowar Elves"] if path.parent == first_burst_folder else ["Elvish Mystic"]
                first_burst_case = first_burst_folder = None
                if case == "scan-missing-set":
                    return ["Llanowar Elves", "R 0227"]
                if case == "scan-set-only":
                    return ["FDN • EN"]
                if case == "scan-artwork":
                    return []
                if case == "scan-mystic":
                    return ["Elvish Mystic", "R 0002", "SFT • EN"]
                if case == "scan-name-only":
                    return ["Printing Witness"]
                if case == "scan-missing-finish":
                    return ["Printing Witness", "R 0101", "TST EN"]
                if case == "scan-shared-footer":
                    return ["Finish Witness", "R 0151", "TST EN"]
                return ["Llanowar Elves", "R 0227", "FDN • EN"]

            def artwork(_photo, **_kw):
                if _control(runtime / "case.txt", CASES, "complete") == "scan-artwork":
                    return {"confidence": "strong", "corners": [[0, 0], [1, 0], [1, 1], [0, 1]],
                            "candidates": [{"name": "Llanowar Elves", "set": "fdn", "collector_number": "227",
                                            "layout": "normal", "illustration_id": "fixture-elf", "face": 0}]}
                return None

            def references(printings, art, footer=()):
                available = [("fdn", "227", "fixture-reference") for p in printings
                             if (p["set"], p["collector_number"]) == ("fdn", "227")]
                return available, False, False

            adapters.enter_context(mock.patch.object(scan, "engine_status", return_value={"available": True}))
            adapters.enter_context(mock.patch.object(collection_scan, "OCR", side_effect=scan_lines))
            adapters.enter_context(mock.patch.object(scan_visual, "identify", side_effect=artwork))
            adapters.enter_context(mock.patch.object(scan_printing_review, "available", return_value=True))
            adapters.enter_context(mock.patch.object(scan_printing_footer, "evidence", return_value={}))
            # These UI scenarios supply all literal fields through scan_lines.
            adapters.enter_context(mock.patch.object(scan_printing_footer, "_lines", return_value=[]))
            adapters.enter_context(mock.patch.object(scan_collector_line, "_optional_lines", return_value=[]))
            adapters.enter_context(mock.patch.object(scan_printing_review, "_references", side_effect=references))
            adapters.enter_context(mock.patch.object(scan_printing_match, "confirm_marks", return_value=None))
            adapters.enter_context(mock.patch.object(scan_printing_match, "rank", return_value=([("fdn", "227")], 1)))
        if lifecycle is not None:
            lifecycle["root"] = fixture.root
            lifecycle["fixture"] = fixture
        home_path = fixture.root / f"magic/decks/{HOME}.md"
        text = fixture_data.DECK.replace("# Safari Fixture", "# Synthetic home woodland deck", 1)
        text = text.replace("## Notes\n", "## Notes\n\n### Game plan\n\n"
                            "Develop mana with the Elves, then use the extra mana for your threats.\n", 1)
        home_path.write_text(text, encoding="utf-8")
        fixture.inventory._remember(HOME, text, "matt", "Create synthetic UI fixture", "A")
        member_root = fixture.root / "magic/people/user2"
        member_root.mkdir(parents=True, exist_ok=True)
        if not evaluation:
            member_path = member_root / "decks/casual/member-fixture.md"
            member_path.parent.mkdir(parents=True, exist_ok=True)
            member_text = text.replace("# Synthetic home woodland deck", "# Synthetic member woodland deck")
            member_path.write_text(member_text, encoding="utf-8")
            fixture.inventory._remember(MEMBER, member_text, "matt", "Create synthetic UI fixture", "A")
        (member_root / "collection.csv").write_text(fixture_data.COLLECTION, encoding="utf-8")
        from decklab.lib import purchases
        from decklab.lib.state import Actor

        (fixture.root / "magic/watchlist.csv").write_text(",".join(purchases.QUEUE_FIELDS) + "\n", encoding="utf-8")
        fixture.state._seeded_mode["mode"] = "everyone"  # UI branches only; every simulation mutation is refused.
        fixture.state.visibility_set("home", "decks", True, Actor("matt", "Matt"),
                                     "Synthetic fixture public-deck control")
        fixture.state.commander_night_put(
            {"name": "Fixture Commander night", "venue": "Fixture hall", "target_bracket": 2,
             "published_min": 1, "published_max": 3, "house_rules": "Discuss optional rules before play.",
             "checked_on": "2000-01-01"}, 0, Actor("matt", "Matt"), "Seed fixture venue notes")
        for name in ("Llanowar Elves", "Forest"):
            fixture.state.wishlist_add("matt", {"name": name, "set": "", "number": "",
                "notes": "Synthetic saved note: keep me after Zoom.",
                "source": "magic/buylists/2000-01-01-synthetic-suggestions.md"},
                Actor("matt", "Matt"), "Seed disposable review wishlist")
        composition_data.seed(fixture, text)
        # Public reduced EDHREC cache inside this disposable runtime; Cuts never fetches it.
        from decklab.lib import config as app_config, edhrec
        cached = {"format": edhrec.FORMAT, "slug": "marwyn-the-nurturer", "commander": "Marwyn, the Nurturer",
                  "url": "https://edhrec.com/commanders/marwyn-the-nurturer", "decks": 1000,
                  "fetched": "2000-01-01T00:00:00+00:00", "themes": [], "lists": [{"header": "Synthetic cached cards", "cards": [
                      {"name": "Llanowar Elves", "decks": 800, "of": 1000},
                      {"name": "Elvish Mystic", "decks": 600, "of": 1000},
                      {"name": "Beast Whisperer", "decks": 200, "of": 1000}]}]}
        cache_path = app_config.DATA / "edhrec" / "marwyn-the-nurturer.json"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cached), encoding="utf-8")
        from . import family_data
        family_data.seed(fixture)
        if counter_kit:
            body = ("# Fixture token kit deck\n\n- **Format:** Casual 60-card, 1v1\n"
                    "- **Status:** built\n- **Built version:** target\n- **Token cards:** 1 Dog // Beast\n"
                    "- **Sleeves:** review-sleeves\n- **Deck box:** review-box\n"
                    "\n## Decklist\n\n```\nDeck\n1 Marwyn, the Nurturer (SFT) 5\n59 Forest\n```\n")
            (fixture.root / "magic/decks/casual/token-kit.md").write_text(body, encoding="utf-8")
            fixture.inventory._remember("casual/token-kit", body, "matt", "Seed fixture token kit deck", "A")
            with (fixture.root / "magic/collection.csv").open("a", encoding="utf-8") as stream:
                stream.write('"Marwyn, the Nurturer",sft,5,nonfoil,1,,,\n')
        from . import receipt_data
        receipt_data.seed(fixture)
        if packing or buying:
            from .packing_data import seed
            seed(fixture)
        if buying:
            from shutil import copyfile
            from decklab.lib import cards
            cards.load(cards.INDEX_FILE)["bulk"]["default_cards"] = "2000-01-01"
            cards.FX_FILE.write_text(json.dumps({"to": "AUD", "rate": 1.0, "date": "2000-01-01"}), encoding="utf-8")
            for source in (fixture.root / "decklab/data/images").glob("*/sft/11.jpg"):
                copyfile(source, source.with_name("12.jpg"))
        (runtime / "profile.txt").write_text("matt\n", encoding="utf-8")
        (runtime / "case.txt").write_text("complete\n", encoding="utf-8")
        if evaluation:
            composition_data.seed_evaluation(fixture)
        if precon_ideas:
            from .precon_data import seed
            seed(fixture)
        _install_handler(fixture, runtime, run_id, packing=packing, evaluation=evaluation,
                         buying=buying, precon_ideas=precon_ideas, first_use=first_use, counter_kit=counter_kit,
                         wishlist_checks=wishlist_checks, sharing_review=sharing_review)
        _seed_kept_draft(fixture)
        if game_history:
            _seed_game_history(fixture)
        fixture.runtime = runtime
        fixture.ready = {"fixture_type": FIXTURE_TYPE, "run_id": run_id, "pid": os.getpid(),
                         "base_url": fixture.base_url, "root": str(fixture.root),
                         "profile_control": str(runtime / "profile.txt"), "profile_values": list(PROFILES),
                         "case_control": str(runtime / "case.txt"), "case_values": list(CASES),
                         "stop_file": str(runtime / "stop"),
                         "routes": {"home_variant": f"/#/variant?test={HOME_TEST}",
                                    "member_variant": f"/#/variant?test={MEMBER_TEST}",
                                    "pair": f"/#/matchup?key={PAIR_KEY}",
                                    "editor": "/#/edit?id=casual%2Fsafari-fixture&v=target",
                                    "wishlist": "/#/wishlist", "library": f"/#/library?deck={HOME}",
                                    "populated_library": f"/#/library?deck={composition_data.COMMANDER}",
                                    "commander": f"/#/deck?id={composition_data.COMMANDER}",
                                    "casual": f"/#/deck?id={HOME}",
                                    "empty_deck": f"/#/deck?id={composition_data.EMPTY}",
                                    "commander_guide": f"/#/deck?id={composition_data.COMMANDER}&part=guide",
                                    "guide": "/#/deck?id=casual%2Fsafari-fixture&part=guide",
                                    "large_receipt": f"/#/receipt?order={receipt_data.LARGE}",
                                    "split_receipt": f"/#/receipt?order={receipt_data.SPLIT}",
                                    "receipt": f"/#/receipt?order={fixture.order_id}"}}
        yield fixture


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--packing", action="store_true", help="Seed writable disposable packing checklists")
    parser.add_argument("--evaluation", action="store_true", help="Seed a full box and an empty personal collection")
    parser.add_argument("--buying", action="store_true", help="Seed competing decks and allow disposable shopping changes")
    parser.add_argument("--precon-ideas", action="store_true", help="Seed a published list and an existing trial deck")
    parser.add_argument("--first-use", action="store_true", help="Allow disposable collection imports and simulated OCR")
    parser.add_argument("--card-viewer", action="store_true", help="Seed a second printing for read-only lookup")
    parser.add_argument("--counter-kit", action="store_true", help="Seed a packed fixture deck and allow disposable dice edits")
    parser.add_argument("--wishlist-checks", action="store_true", help="Allow writes to two synthetic profiles' wishlists")
    parser.add_argument("--sharing-review", action="store_true", help="Allow sharing changes in the disposable fixture")
    parser.add_argument("--game-history", action="store_true", help="Seed saved games in the disposable state store")
    args = parser.parse_args(argv)
    runtime = validate_runtime(args.runtime, args.run_id)
    from scripts.fixture_runtime import install

    install(REPO)  # BEFORE any application imports.
    install_worker_audit()
    started, lifecycle = time.monotonic(), {}
    cleanup = {"fixture_type": FIXTURE_TYPE, "run_id": args.run_id, "stopped": False,
               "temporary_root_removed": False}
    try:
        with review_fixture(runtime, args.run_id, lifecycle=lifecycle, _validated=True,
                            packing=args.packing, evaluation=args.evaluation, buying=args.buying,
                            precon_ideas=args.precon_ideas, first_use=args.first_use, card_viewer=args.card_viewer,
                            counter_kit=args.counter_kit, wishlist_checks=args.wishlist_checks,
                            sharing_review=args.sharing_review, game_history=args.game_history) as fixture:
            _write_json(runtime / "ready.json", fixture.ready)
            while not (runtime / "stop").exists():
                if time.monotonic() - started > 1800:
                    raise TimeoutError("Review fixture exceeded its 30 minute lifetime")
                time.sleep(.1)
        cleanup["stopped"] = True
    finally:
        root = lifecycle.get("root")
        fixture = lifecycle.get("fixture")
        cleanup["stopped"] = fixture is not None and not fixture.thread.is_alive()
        cleanup.update(pid=os.getpid(), root=str(root) if root else None,
                       temporary_root_removed=root is not None and not root.exists(),
                       elapsed_seconds=round(time.monotonic() - started, 2))
        _write_json(runtime / "cleanup.json", cleanup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
