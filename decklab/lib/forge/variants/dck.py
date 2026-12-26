"""Aligned .dck generation, paired keys, and summary/view formatting for variant tests.

variants.py keeps the test runner, saved-file helpers, and shared constants;
this module reads shared bindings through runtime so patches on variants.<name>
reach every caller.
"""
import hashlib

from .. import deck_identity, engine, field, lists, seqstats
from . import evidence as variant_evidence
from .. import variants as runtime
from . import gauntlet as gauntlet_tests
from ..common import ForgeError, forge_name


# ============================================================ the aligned .dck (section 11.2)

def _ordered_sections(cards, kind, *, keep_order=False):
    """{"Commander": [(qty, forge name)], "Main": [...]}, merged in canonical or file order
    (a Constructed list plays its Commander section in Main)."""
    commander = [(int(q), forge_name(n)) for q, n in (cards or {}).get("Commander", [])]
    main = [(int(q), forge_name(n)) for q, n in (cards or {}).get("Main", [])]
    if kind != "commander":
        main, commander = commander + main, []
    return {"Commander": lists._merge_lines(commander, keep_order),
            "Main": lists._merge_lines(main, keep_order)}


def _canonical_sections(cards, kind):
    """{"Commander": [(qty, forge name)], "Main": [...]}, merged and sorted by name as lists._list_text
    writes them (a Constructed list plays its Commander section in Main)."""
    return _ordered_sections(cards, kind, keep_order=False)


def _counts(lines):
    out = {}
    for qty, name in lines:
        out[name] = out.get(name, 0) + qty
    return out


def aligned_dck(base_entry, variant_cards, *, placebo=False):
    """The variant's .dck aligned to the base's lines (section 11.2): (text, changes). The base's
    canonical lines (merged, sorted by name, the Commander section first for a Commander deck) are
    written in order, each with the copies the variant keeps, and right after a line the cards that
    take its removed copies' places (added copies sorted by name, removed copies taken from each
    line's last), so DeckOrder puts every unchanged card where it is in the base's library. Name=
    is the variant's canonical card_sha[:12]. changes is {"remove": [[qty, name]], "add": [[qty,
    name]]} in Forge's names. ValueError (a plain sentence) when the change doesn't keep the size
    of the deck or of its Commander section (SIZE_CHANGED), or changes nothing (NO_CHANGE)."""
    kind = base_entry["kind"]
    base_canon = _canonical_sections(base_entry["cards"], kind)
    variant_canon = _canonical_sections(variant_cards, kind)
    _, card_sha, _ = lists._list_text(variant_cards, kind)
    same_cards = base_canon == variant_canon
    if placebo and not same_cards:
        raise ValueError("A placebo must play the unchanged list")
    if same_cards and not placebo:
        raise ValueError(runtime.NO_CHANGE)
    _, sorted_sha, _ = lists._list_text(base_entry["cards"], kind, keep_order=False)
    preserve_order = base_entry.get("card_sha") != sorted_sha
    base = _ordered_sections(base_entry["cards"], kind, keep_order=preserve_order)
    variant = variant_canon
    total_out = total_in = 0
    sections, removed, added = {}, {}, {}
    for section in ("Commander", "Main"):
        b, v = _counts(base[section]), _counts(variant[section])
        total_out += sum(max(0, q - v.get(n, 0)) for n, q in b.items())
        total_in += sum(max(0, q - b.get(n, 0)) for n, q in v.items())
    if total_out != total_in:
        raise ValueError(runtime.SIZE_CHANGED.format(out=total_out, into=total_in))
    for section in ("Commander", "Main"):
        lines, gone, new = _section_lines(base[section], variant[section])
        sections[section] = lines
        for n, q in gone.items():
            removed[n] = removed.get(n, 0) + q
        for n, q in new.items():
            added[n] = added.get(n, 0) + q
    text_lines = []
    if sections["Commander"]:
        text_lines += ["[Commander]"] + [f"{q} {n}" for q, n in sections["Commander"]]
    text_lines += ["[Main]"] + [f"{q} {n}" for q, n in sections["Main"]]
    text = f"[metadata]\nName={card_sha[:12]}\n" + "\n".join(text_lines) + "\n"
    order = lambda item: (item[1].casefold(), item[1])      # noqa: E731
    changes = {"remove": sorted(([q, n] for n, q in removed.items()), key=order),
               "add": sorted(([q, n] for n, q in added.items()), key=order)}
    return text, changes


def _section_lines(base_lines, variant_lines):
    """One section's aligned lines (section 11.2 steps 3-4), with what it removes and adds."""
    before, after = _counts(base_lines), _counts(variant_lines)
    removed = {n: q - after.get(n, 0) for n, q in before.items() if q > after.get(n, 0)}
    added = {n: q - before.get(n, 0) for n, q in after.items() if q > before.get(n, 0)}
    if sum(removed.values()) != sum(added.values()):
        raise ValueError(runtime.SIZE_CHANGED.format(out=sum(removed.values()), into=sum(added.values())))
    incoming = [n for n in sorted(added, key=lambda n: (n.casefold(), n)) for _ in range(added[n])]
    lines, at = [], 0
    for qty, name in base_lines:
        gone = removed.get(name, 0)
        if qty - gone > 0:
            lines.append([qty - gone, name])
        run = []                    # this line's added lines: [qty, name], one per name, in order
        for n in incoming[at:at + gone]:
            if run and run[-1][1] == n:
                run[-1][0] += 1
            else:
                run.append([1, n])
        at += gone
        lines.extend(run)
    return [(q, n) for q, n in lines], removed, added


def variant_entry(base_entry, variant_cards, *, placebo=False):
    """The variant's entry (section 11.2): the base's id with "variant:" before it, its version
    and kind, its title with " (your change)", the variant's canonical card_sha, card count and
    cards, the aligned .dck text ("dck") under its own file name ("dck_file", its SHA-256, so it
    never overwrites the list's sorted .dck), the base's pilot, and "aligned_to" (the base's
    card_sha). Also "changes" (aligned_dck's). ValueError as aligned_dck."""
    text, changes = aligned_dck(base_entry, variant_cards, placebo=placebo)
    cards = {"Commander": [[int(q), n] for q, n in (variant_cards or {}).get("Commander", [])],
             "Main": [[int(q), n] for q, n in (variant_cards or {}).get("Main", [])]}
    _, card_sha, count = lists._list_text(cards, base_entry["kind"])
    if placebo:
        text = base_entry["dck"]     # preserve even a file's deliberate line order
        card_sha = base_entry["card_sha"]
    dck_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {"id": "variant:" + str(base_entry["id"]), "version": base_entry["version"],
            "title": f"{base_entry['title']} (your change)", "kind": base_entry["kind"], "card_sha": card_sha,
            "card_count": count, "cards": cards, "dck": text, "dck_file": f"{dck_sha}.dck",
            "dck_sha": dck_sha, "pilot": base_entry.get("pilot"), "aligned_to": base_entry["card_sha"],
            "source": None, "changes": changes}


def paired_flip(base_flip, base_side, variant_side):
    """The paired result's flip, so the variant takes the base's seat in every game (section 11.3):
    f_P = (f_B + β + ν) mod 2, β the base's side index in the base result and ν the variant's in
    the paired result."""
    return (int(base_flip) + int(base_side) + int(variant_side)) % 2


def paired_key(base_key, base_side, card_sha, dck_sha):
    """A paired result's key (section 14.2): sha256 of the canonical {"paired_version": 1,
    "base_key", "base_side", "variant": [card_sha, dck_sha]}."""
    return engine._sha({"paired_version": runtime.PAIRED_VERSION, "base_key": base_key, "base_side": int(base_side),
                        "variant": [card_sha, dck_sha]})


def _against_value(against, fmt, space=None):
    """A summary's "against": "field:<format>", "gauntlet:<sample id>" (E3-S30), or {"id", "version",
    "card_sha"} of one list."""
    if gauntlet_tests.is_gauntlet(against):
        return against
    if against == "field":
        return f"field:{space}:{fmt}" if space is not None else f"field:{fmt}"
    return {"id": against["id"], "version": against["version"], "card_sha": against["card_sha"]}


def _mode_value(mode):
    if mode in runtime.MODES:
        return mode
    if isinstance(mode, bool) or not isinstance(mode, int) or mode < 1:
        raise ValueError("A test's mode is \"ahead\", \"quick\" or a whole number of games a deck (1 or more)")
    return mode


def test_id(base_entry, variant, against, mode, limited=None, *, field_space=None):
    """A test's id (section 14.3): sha256 of the canonical {"test_version": 2, "base": [id, version,
    card_sha], "variant": [card_sha, dck_sha], "against", "mode"}, with "limited" (the field's
    opponents a test was limited to, sorted) only when it was. variant is variant_entry()'s;
    against is "field" or an entry. API field_space scopes the field identity; the command
    line keeps its existing field selection when this argument is omitted."""
    fmt = lists.fmt_for(base_entry["kind"])
    payload = {"test_version": runtime.TEST_VERSION, "base": [base_entry["id"], base_entry["version"], base_entry["card_sha"]],
               "variant": [variant["card_sha"], variant["dck_sha"]],
               "against": _against_value(against, fmt, field_space),
               "mode": _mode_value(mode)}
    if limited:
        payload["limited"] = sorted(limited)
    return engine._sha(payload)


test_id.__test__ = False        # not a unittest name


# ============================================================ what the page and the command line show

def _pts(x, sign=True):
    """A difference in points of win rate: "+2.4", "−0.6"."""
    value = round(100 * x, 1)
    if value == 0:
        return "0.0"
    text = f"{abs(value):.1f}"
    return (("+" if value > 0 else "−") + text) if sign else text


def verdict_words(summary, titles=None):
    """The verdict sentence of a test (section 11.6), from its last look: "Better against the field:
    +2.4 points of win rate (+0.6 to +4.2)", "Makes little difference: within 2 points of win rate",
    "Worse ...", "Not settled yet after 400 games a deck" or "Stopped early: the result shows the
    games played so far"; None before any look. titles: {"against": the one opponent's title}."""
    outcome = summary.get("outcome")
    looks = summary.get("looks") or []
    if summary.get("needs_recheck"):
        return "Some entries in this older test share games. Run the test again to check its verdict."
    if outcome == "stopped":
        return "Stopped early: the result shows the games played so far"
    if outcome == "error" and not looks:
        return None
    if not looks:
        return None
    last = looks[-1]
    decision = outcome if outcome in seqstats.PAIRED_VERDICTS else last.get("decision")
    against = gauntlet_tests.TITLE if gauntlet_tests.is_gauntlet(summary.get("against")) else \
        "the field" if isinstance(summary.get("against"), str) else \
        ((titles or {}).get("against") or (summary.get("against") or {}).get("title") or "that deck")
    margin = round(100 * (summary.get("margin") or 0))
    games = last.get("games_per_opponent") or 0
    numbers = ""
    if last.get("delta") is not None and last.get("low") is not None:
        numbers = f": {_pts(last['delta'])} points of win rate ({_pts(last['low'])} to {_pts(last['high'])})"
    if decision == "better":
        return f"Better against {against}{numbers}"
    if decision == "worse":
        return f"Worse against {against}{numbers}"
    if decision == "slightly_better":
        return f"A little better against {against}{numbers}, within {margin} points"
    if decision == "slightly_worse":
        return f"A little worse against {against}{numbers}, within {margin} points"
    if decision == "little_difference":
        return f"Makes little difference: within {margin} points of win rate"
    if decision == "continue" and outcome is None:
        return f"Not settled yet after {games:,} games a deck"
    return f"Not settled yet after {games:,} games a deck"


def _paired_json(diff):
    if not diff:
        return None
    keys = ("delta", "low", "high", "n", "rho", "same", "starter_mismatch", "unpaired", "saved_share", "z")
    return {k: diff.get(k) for k in keys}


def visible_summary(summary, visible=None):
    """A response copy with visible opponents only; never retain hidden-field verdicts."""
    if visible is None:
        return summary
    rows = [row for row in summary.get("opponents") or [] if visible(row.get("id"))]
    if len(rows) == len(summary.get("opponents") or []):
        return summary
    limited = summary.get("limited")
    if limited is not None:
        limited = [name for name in limited if visible(field._split_name(name)[0])]
    result = dict(summary, opponents=rows, limited=limited, looks=[], outcome=None, decision=None,
                  games_per_opponent=0, starter_mismatch={"games": 0, "of": 0})
    result.pop("needs_recheck", None)
    return result


def view(test, results_dir=None, *, visible=None):
    """A test's view (sections 14.3 and 15), or None when there's no such test: {"test": the summary,
    "opponents": [{id, version, title, card_sha, base_key, paired_key, dropped, games, paired:
    paired_diff()'s numbers through the saved look, or None}], "field": {delta, low, high}
    over the field's opponents (None against one deck or without numbers), "margin", "verdict" (the
    outcome, or None), "words" (verdict_words)}."""
    summary = runtime.load_summary(test, results_dir)
    if summary is None:
        return None
    # Another test can extend these same paired files. Use this test's own look for its breakdown.
    target = runtime._games_per_opponent(summary) or None
    summary = visible_summary(summary, visible)
    rows, by_group, diffs = [], [], []
    distinct_matchups = 0
    observations, active_pairs = {}, set()
    for record in summary["opponents"]:
        pair = variant_evidence.key(record)
        if pair is not None and pair not in observations:
            observations[pair] = runtime._observation(pair, results_dir, target)
        games, diff = observations.get(pair, (0, None))
        shared = False
        if record.get("dropped") is None:
            by_group.append((record, diff))
            if pair is not None:
                shared = pair in active_pairs
                active_pairs.add(pair)
            if not shared:
                distinct_matchups += 1
                if diff is not None:
                    diffs.append(diff)
        rows.append({**{k: record.get(k) for k in ("id", "version", "title", "card_sha", "base_key", "paired_key",
                                                    "dropped")},
                     "games": games, "paired": _paired_json(diff), "shared_evidence": shared})
    field_numbers = None
    if isinstance(summary.get("against"), str) and diffs:
        try:
            found = seqstats.paired_field(diffs)
        except NotImplementedError:
            found = None
        if found:
            field_numbers = {"delta": found.get("delta"), "low": found.get("low"), "high": found.get("high")}
    outcome = summary.get("outcome")
    out = {"test": summary, "opponents": rows, "field": field_numbers, "margin": summary.get("margin"),
           "verdict": outcome if outcome in runtime.OUTCOMES else None, "words": verdict_words(summary),
           "distinct_matchups": distinct_matchups}
    if gauntlet_tests.is_gauntlet(summary.get("against")):
        # E3-S30: the difference by group, and the caveat that it covers these opponents only.
        out["sample"] = gauntlet_tests.sample_of(summary["against"])
        out["groups"] = gauntlet_tests.groups(by_group)
        out["note"] = gauntlet_tests.note(distinct_matchups)
    return out


def tests_for(deck_id, version, results_dir=None):
    """The summaries of a deck's list's tests (its id and optional version), newest first."""
    folder = runtime._tests_dir(results_dir)
    try:
        paths = list(folder.glob("*.json"))
    except OSError:
        return []
    out = []
    for path in paths:
        summary = runtime.load_summary(path.stem, results_dir)
        if summary and deck_identity.same(summary["base"].get("id"), deck_id) and \
                (version is None or summary["base"].get("version") == version):
            out.append(summary)
    return sorted(out, key=lambda s: s.get("created") or "", reverse=True)


# ============================================================ entries for the api and the command line

def base_entry(deck_id, version="target"):
    """A deck file's list as it is today (lists.entry). ForgeError for an unknown deck or version."""
    with lists.one_snapshot():
        return _base_entry(deck_id, version)


def _base_entry(deck_id, version):
    raise ForgeError(f"There's no deck called {deck_id}.")


def config_margin(field_test):
    """The margin a new test judges with (config forge_variant_margin / _one)."""
    return runtime._margin(field_test)
