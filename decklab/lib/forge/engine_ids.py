"""Engine identity keys, result recording fields, and current-engine checks.

Split out of decklab.lib.forge.engine (which owns patchable hooks and re-exports these symbols).
"""
from pathlib import Path

from . import ai, common, engine as runtime, lists, overrides, pilots, seeds, simjar
from .common import AI_PROFILES, forge_name
from .engine import (
    DECK_ORDER, EARLIER_WORDS, ENGINE_FIELDS, KIND_DECKLAB, KIND_PLAIN, KIND_V1, PLAIN_WORDS,
    UNREADABLE_OVERRIDES, V1_WORDS, _sha,
)
from .lists import fmt_for

# ============================================================ ids

def _pilot(entry_):
    """The pilot a list plays with ({"profile", "switches"}): its own ("pilot", lists.entry's
    from pilots.pilot_for, or a stored side's), else its "ai" profile (wave 2's sides and
    tests), else the default pilot (pilots.py)."""
    found = entry_.get("pilot")
    if isinstance(found, dict) and found.get("profile"):
        return {"profile": found["profile"], "switches": sorted(found.get("switches") or [])}
    if entry_.get("ai"):
        return {"profile": entry_["ai"], "switches": []}
    return pilots.default_pilot()


def _profile(entry_):
    """The AI profile a list plays with: its pilot's (_pilot)."""
    return _pilot(entry_)["profile"]


def _profile_sha(name, eng):
    """The SHA-256 of the profile file the engine loads for name: Forge's (eng["ai_sha"]), else
    Deck Lab's own (pilots.profile_sha: the repo file, always known), else None."""
    if name in eng["ai_sha"]:
        return eng["ai_sha"][name]
    return pilots.profile_sha(name) if eng["kind"] == KIND_DECKLAB else None


def side_list(entry_, eng):
    """An entry's (or a stored side's) side of the description (section 4.1): [card_sha,
    profile, the profile's SHA-256], with a fourth element, its pilot's sorted switches, only
    when there are any. The plain kind plays what plain Forge can: the pilot's profile when
    it's one of Forge's, else Default, and never switches."""
    pilot = _pilot(entry_)
    name, switches = pilot["profile"], pilot["switches"]
    if eng["kind"] != KIND_DECKLAB:
        if name in pilots.deck_lab_profiles() and name not in eng["ai_sha"]:
            name = AI_PROFILES[0]
        switches = []
    side = [entry_["card_sha"], name, _profile_sha(name, eng)]
    return side + [sorted(switches)] if switches else side


def played_pilot(entry_, eng):
    """The pilot ({"profile", "switches"}) a list really plays with under eng: side_list's, so a
    plain-kind run plays Default in place of a Deck Lab profile and never a switch. Build a
    request's -a and -dlpilot (runner.request_args' pilots) and check_echo's seat_pilots from
    this, not from the entry's own "pilot"."""
    played = side_list(entry_, eng)
    return {"profile": played[1], "switches": played[3] if len(played) > 3 else []}


def _side_order(side):
    """sorted()'s order on side lists, with an ai_sha None (not known) before any SHA-256
    instead of a comparison of None with a string; when the first three are equal, the
    shorter list comes first."""
    sha = side[2]
    return (side[0], side[1], (0, "") if sha is None else (1, sha), len(side), side[3:])


def side_order(sides):
    """The sides sorted as the description sorts them (section 4.1)."""
    return sorted(sides, key=_side_order)


def _fields(eng):
    return {field: eng[field] for field in ENGINE_FIELDS}


def _names(entry_):
    """The Forge names (front faces) of a list's Main and Commander cards: from its "cards"
    (entries and stored sides), else its .dck text."""
    listed = entry_.get("cards")
    if isinstance(listed, dict):
        return {forge_name(name) for section in ("Commander", "Main") for _, name in listed.get(section) or []}
    names, section = set(), None
    for raw in (entry_.get("dck") or "").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line.lower() in ("[main]", "[commander]")
            continue
        qty, _, name = line.partition(" ")
        if section and qty.isdigit() and name:
            names.add(forge_name(name.split("|", 1)[0].strip()))
    return names


def _matchup_overrides(eng, entries):
    """The description's "overrides" for these lists (section 4.2): the deployed files
    (eng["deployed"]) whose card is in one of them, overrides.relevant_hash; UNREADABLE when the
    folder couldn't be read. An engine without "deployed" (wave 2's, or a test's) has its own."""
    deployed = eng.get("deployed")
    if not isinstance(deployed, dict):
        return eng["overrides"]
    if deployed.get("hash") == UNREADABLE_OVERRIDES:
        return UNREADABLE_OVERRIDES
    return overrides.relevant_hash(deployed, set().union(*(_names(e) for e in entries)))


def describe(eng, fmt, sides, entries=None):
    """The canonical description: eng's fields, the format and the sides (side_list's each),
    sorted (side_order); with entries (the two lists), "overrides" is theirs (section 4.2)."""
    desc = {**_fields(eng), "format": fmt, "sides": side_order(sides)}
    if entries is not None:
        desc["overrides"] = _matchup_overrides(eng, entries)
    return desc


def key(entry_a, entry_b, eng):
    """The matchup key of entry_a and entry_b (entries, or stored sides: "card_sha", "kind",
    "cards" and the "pilot" or "ai" if they have one) played with eng (64 hex digits): the same
    for (a, b) and (b, a)."""
    return _sha(describe(eng, fmt_for(entry_a["kind"]), [side_list(entry_a, eng), side_list(entry_b, eng)],
                         [entry_a, entry_b]))


def side_id(eng, fmt, side, entry_=None):
    """A side's own id: the description with its one side ("side", side_list's) in place of the
    sides, and, with its entry, the overrides of its own list only."""
    desc = {**_fields(eng), "format": fmt, "side": side}
    if entry_ is not None:
        desc["overrides"] = _matchup_overrides(eng, [entry_])
    return _sha(desc)


def entry_side_id(entry_, fmt=None, eng=None):
    """A list's own side id (section 4.3): its side_list with eng (default runtime.today()), in fmt
    (default its kind's format), with its own list's overrides. For per-card consumers and the
    Bradley-Terry players."""
    eng = runtime.today() if eng is None else eng
    return side_id(eng, fmt or fmt_for(entry_["kind"]), side_list(entry_, eng), entry_)


def matchup_key(entry_a, entry_b):
    """The key a run of entry_a against entry_b would save under now (runtime.today(): no Java needed,
    nor Forge's folder once it has been read). The caller has checked the kinds match."""
    return key(entry_a, entry_b, runtime.today())


def _dck_text(card_sha):
    """A list's .dck text from the decks folder (runner writes <card_sha>.dck for every list it
    plays), or None."""
    try:
        return (common._decks_dir() / f"{card_sha}.dck").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def side_ids(card_sha, list_kind, pilot=None, cards=None):
    """{KIND_DECKLAB: id, KIND_PLAIN: id}: a list's side ids with today's engine of each kind
    (list_kind "commander" or "constructed"), for consumers that pool a list's sides across
    results: per-card numbers only ever pool the decklab kind's (the card log's), whatever the
    card log's state now. pilot is the list's (None: the default pilot), and cards the list's
    {"Commander", "Main"} for its overrides (None: read from its .dck file in the decks
    folder; a list never played has none, and no result to find either)."""
    side = {"card_sha": card_sha, "kind": list_kind, "pilot": pilot or pilots.default_pilot()}
    if cards is not None:
        side["cards"] = cards
    else:
        side["dck"] = _dck_text(card_sha) or ""
    out = {}
    for kind in (KIND_DECKLAB, KIND_PLAIN):
        out[kind] = entry_side_id(side, fmt_for(list_kind), runtime.today(kind))
    return out


# ============================================================ what results record

def result_fields(eng, entries=None):
    """What a new result records of its engine: {"engine": its fields (ENGINE_FIELDS)}. The
    result's "format" and its sides (side_fields) hold the rest of the description. With
    entries (the two lists), "overrides" is the matchup's (section 4.2), as the key has it."""
    found = _fields(eng)
    if entries is not None:
        found["overrides"] = _matchup_overrides(eng, entries)
    return {"engine": found}


def _auto_profile(echo):
    """{"flag": bool, "avg_cmc": int} from a side's DLENGINE fields, or None without them."""
    flag, cmc = echo.get("autoprofile"), echo.get("avgcmc")
    if flag not in ("0", "1"):
        return None
    try:
        avg = int(cmc)
    except (TypeError, ValueError):
        avg = None
    return {"flag": flag == "1", "avg_cmc": avg}


def auto_profile_flag(side):
    """A stored side's auto-profile flag for the page (views._page_side, the api's matchup
    answer): whether Forge's AI played it as a slower, non-aggro deck in every game (its
    "auto_profile" as side_fields recorded it), None when that isn't known (plain Forge doesn't
    say, nor did runs before wave 2)."""
    found = side.get("auto_profile")
    flag = found.get("flag") if isinstance(found, dict) else None
    return flag if isinstance(flag, bool) else None


def side_fields(eng, side, echo):
    """What a side of a result records of its engine on every run: "engine_id" (its side id),
    "ai" and "ai_sha" (its AI profile and that file's SHA-256), "pilot" ({"profile",
    "switches"} as played: side_list's, so a plain-kind side never claims a pilot it didn't
    use), "deckorder" (whether Forge built its library in the .dck's order, as the DLENGINE
    line said; not recorded without one), and "auto_profile" ({"flag": Forge's AI plays it as a
    slower, non-aggro deck in every game, "avg_cmc": its average mana value, truncated}) when
    the run's DLENGINE line said (echo: {"autoprofile": "0" or "1", "avgcmc": "3",
    "deckorder": "1"}; {} without one, as with plain Forge, which leaves what the side had)."""
    played = side_list(side, eng)
    out = {"engine_id": side_id(eng, fmt_for(side["kind"]), played, side), "ai": played[1], "ai_sha": played[2],
           "pilot": runtime.played_pilot(side, eng)}
    found = _auto_profile(echo or {})
    if found is not None:
        out["auto_profile"] = found
    if (echo or {}).get("deckorder") in ("0", "1"):
        out["deckorder"] = echo["deckorder"] == "1"
    return out


def _seat_words(seat_pilots):
    """(the -a profiles, the -dlpilot switches) of seat_pilots as the DLENGINE line says them:
    "Default,Reckless" and "-,team-pump-1"."""
    profiles = ",".join(p.get("profile") or AI_PROFILES[0] for p in seat_pilots)
    switches = ",".join("+".join(sorted(p.get("switches") or [])) or "-" for p in seat_pilots)
    return profiles, switches


def check_echo(eng, echo, seat_pilots=None):
    """None when a chunk's DLENGINE fields (LogReader.engine) say it was played with eng: Forge's
    PERFORMANCE_MODE as eng's, a seed for each game, Deck Lab's game patches on and exactly
    eng's loaded (or off when eng has none: the forge_game_patches knob), the card log on, the
    .dck order and the load seed exactly when eng has deck-order-1, and Forge's user folder's
    overrides as eng["deployed"]'s; else why not, in a plain sentence (the chunk fails). The
    plain engine prints no DLENGINE line: nothing to check.
    seat_pilots (wave 3, sim-wave3-contract.md sections 4.3-4.4): [deck 1's pilot, deck 2's
    pilot] in the chunk's seat order, each {"profile", "switches"}: the echo's "ai" and "pilots"
    must be theirs, seat by seat. None (wave 2's callers) skips those two checks."""
    if eng["kind"] != KIND_DECKLAB:
        return None
    if not echo:
        return "Forge didn't say how it played the games (no DLENGINE line), so they can't be counted."
    perf = "true" if eng["performance_mode"] else "false"
    if echo.get("perf") != perf:
        return (f"Forge's PERFORMANCE_MODE was {'off' if perf == 'true' else 'on'} in these games, so they aren't "
                "the engine's and can't be counted.")
    if echo.get("seeds") != "game":
        return "These games weren't played with a seed each, so they aren't the engine's and can't be counted."
    off = echo.get("gamepatches") == "off" and eng["game_patches"] == []
    if echo.get("gamepatches") != "on" and not off:
        return "Deck Lab's game patches were off in these games, so they aren't the engine's and can't be counted."
    loaded = echo.get("gamepatchids", "")
    # With the knob off, Java still lists the copies its jar holds (GameLoop.gamePatchIds): they
    # play Forge's own code then, so the ids don't count.
    if not off and loaded != ",".join(eng["game_patches"]):
        return (f"Forge loaded other game patches ({loaded or 'none'}) than the engine's "
                f"({', '.join(eng['game_patches']) or 'none'}), so these games can't be counted.")
    if echo.get("cardlog") != "on":
        return "The card log was off in these games, so they can't be counted."
    ordered = DECK_ORDER in eng["game_patches"]
    if echo.get("deckorder") != ("1,1" if ordered else "0,0"):
        return ("Forge didn't build the libraries in the deck files' order in these games, so they can't be counted."
                if ordered else
                "Forge built the libraries in an order the engine doesn't play, so these games can't be counted.")
    if echo.get("loadseed") != ("1" if ordered else "0"):
        return "Forge loaded the decks with another seed than the engine's, so these games can't be counted."
    if seat_pilots is not None:
        profiles, switches = _seat_words(seat_pilots)
        if echo.get("ai") != profiles:
            return (f"Forge's AI played these games with other profiles ({echo.get('ai') or 'none said'}) than the "
                    f"decks' pilots ({profiles}), so they can't be counted.")
        if echo.get("pilots") != switches:
            return (f"Forge's AI played these games with other switches ({echo.get('pilots') or 'none said'}) than "
                    f"the decks' pilots ({switches}), so they can't be counted.")
    deployed = eng.get("deployed")
    want = deployed.get("hash") if isinstance(deployed, dict) else eng["overrides"]
    if echo.get("overrides") != want:
        return "The card-script overrides changed while this run was playing: play it again."
    return None


def launch_fields(setup, eng):
    """What a warm worker's launch depends on beyond its command line (wave 3,
    sim-wave3-contract.md section 4.3): {"overrides": the user folder's deployed hash
    (eng["deployed"]), "user_dir", "aiprofiles": the AI profile folder's hash (its name, the
    first 12 hex digits of it; pilots.profile_folder) or None, "performance_mode",
    "game_patches": False with the forge_game_patches knob off, "decision_log": the card names
    config's forge_decision_log gives (sorted; None for none: AI round 1's decision log, which
    Forge reads once a JVM)}, for the pool's launch and compatibility identities (R)."""
    deployed = eng.get("deployed") if isinstance(eng.get("deployed"), dict) else {}
    folder = setup.get("aiprofiles")
    return {"overrides": deployed.get("hash", eng.get("overrides")), "user_dir": str(setup.get("user_dir")),
            "aiprofiles": Path(folder).name if folder else None, "performance_mode": eng.get("performance_mode"),
            "game_patches": setup.get("game_patches") is not False,
            "decision_log": sorted(setup.get("decision_log") or []) or None}


# ============================================================ results and today's engine

def kind_of(result):
    """A stored result's engine kind: KIND_V1 for one saved before wave 2 (run_version 1, or no
    engine), else its engine's."""
    found = result.get("engine")
    if (result.get("run_version") or 1) < 2 or not isinstance(found, dict):
        return KIND_V1
    return found.get("kind") if found.get("kind") in (KIND_DECKLAB, KIND_PLAIN) else KIND_V1


def stored_key(result, eng):
    """The key a stored result's two sides would have with eng."""
    a, b = result["sides"]
    return key(a, b, eng)


def is_current(result):
    """Would a run of a stored result's two lists now add to it (its key is today's for its
    sides: their lists as stored, "cards", with the pilots the stored sides played)? False for
    a result of before wave 2, None when that can't be told (Forge never found, or nothing known
    of its folder), which the field view and variant tests treat as not current."""
    if kind_of(result) == KIND_V1:
        return False
    eng = runtime.today()
    if not eng["complete"]:
        return None
    return stored_key(result, eng) == result["key"]


def _differences(result, now):
    """What differs between a stored result's engine and now (an engine of runtime.today()), in words."""
    then = result.get("engine") or {}
    out = []
    if then.get("kind") != now["kind"]:
        out.append("plain Forge, while the card log was off" if then.get("kind") == KIND_PLAIN
                   else "Deck Lab's card log, which can't be used on this PC now")
    if then.get("forge") != now["forge"]:
        out.append(f"Forge {then.get('forge')}, not {now['forge']}")
    if then.get("clock_s") != now["clock_s"]:
        out.append(f"a {then.get('clock_s')}-second time limit, not {now['clock_s']}")
    if then.get("kind") == now["kind"] and then.get("game_patches") != now["game_patches"]:
        out.append("other Deck Lab changes to how Forge plays")
    sides = result.get("sides") or []
    overrides_now = _matchup_overrides(now, sides) if len(sides) == 2 else now["overrides"]
    if then.get("overrides") not in (overrides_now, now["overrides"]):    # a result saved before R's runner records the matchup's
        out.append("other card overrides")
    if any(then.get(field) != now[field] for field in ("id_version", "run_version", "seeds", "performance_mode")) \
            and then.get("kind") == now["kind"]:
        out.append("an older version of Deck Lab's engine")
    shas = {side.get("ai"): side.get("ai_sha") for side in result.get("sides", [])}
    if any(name in now["ai_sha"] and sha != now["ai_sha"][name] for name, sha in shas.items()):
        out.append("another version of Forge's AI profile")
    return out


def words(result, current=None):
    """Why a stored result isn't today's engine, in a sentence for the page, or None when it is
    (current: runtime.is_current(result), when the caller has it). A plain-kind result of today's
    engine says the card log is off."""
    kind = kind_of(result)
    if kind == KIND_V1:
        return V1_WORDS
    if current is None:
        current = runtime.is_current(result)
    if current is None:
        return None
    if current:
        return PLAIN_WORDS if kind == KIND_PLAIN else None
    what = _differences(result, runtime.today())
    return EARLIER_WORDS.format(what="; ".join(what) if what else "settings that have changed since")
