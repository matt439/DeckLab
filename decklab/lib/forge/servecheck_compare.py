"""Warm-equivalence request builders and game-output comparison helpers.

Split out of decklab.lib.forge.servecheck (which re-exports every symbol here).
"""
from pathlib import Path

from . import cardlog, lists, seeds, simjar
from .lists import entry_from_dck
from .logreader import LogReader
from .servecheck import ATTACK_ORDER, CHUNK_SIZES, WARM_DECKS, _cli

# ============================================================ the check's requests

def warm_decks(setup, card_log):
    """WARM_DECKS when their games repeat, else {}: they need Deck Lab's change to Forge's
    AiAttackController (ATTACK_ORDER) in Forge's jar (its id in card_log["game_patches"]) and
    playing (setup's "game_patches" not False). Without it Forge checks attack requirements
    on two threads, and some of these lists' games differ even between two fresh processes
    (the module docstring), which the check can't tell from the worker's fault."""
    if ATTACK_ORDER in card_log.get("game_patches", ()) and setup.get("game_patches") is not False:
        return WARM_DECKS
    return {}


def write_decks(folder, decks):
    """Write {name: ([Commander lines], [Main lines])} as folder/<name>.dck, as cardlog-check
    writes its lists."""
    for name, (commander, cards) in decks.items():
        sections = ([("Commander", commander)] if commander else []) + [("Main", cards)]
        text = f"[metadata]\nName={name}\n" + "".join(f"[{section}]\n" + "\n".join(lines) + "\n"
                                                     for section, lines in sections)
        (Path(folder) / f"{name}.dck").write_text(text, encoding="utf-8", newline="\n")


def _cuts(first, games):
    """[(first game, games)]: games numbered from first, cut into chunks of CHUNK_SIZES in
    turn and at every seat-block boundary (a chunk never spans two, as the pool's don't)."""
    out, g, k = [], first, 0
    while g < first + games:
        n = min(CHUNK_SIZES[k % len(CHUNK_SIZES)], first + games - g, seeds.block_end(g) - g)
        out.append((g, n))
        g, k = g + n, k + 1
    return out


def check_requests(folder, legs, base, v1=False):
    """The check's requests for legs [(Forge's format, {name: ([Commander lines], [Main lines])}
    of two lists, games)], the .dck files written to folder: each matchup's games cut into
    chunks (_cuts) numbered so they straddle the seat-block boundary, half before it and half
    after, so both deck orders play: [(fmt, deck1, deck2, games, seed, v2)], runner.request_args'
    arguments. v2 requests are the result's games of base and the pair's stream
    (seeds.stream_of their card_shas), deck 1 the first list in even blocks; with v1, each chunk
    is a v1 batch of its own seed (base, base + 1, ...) with the same decks and size."""
    requests = []
    for fmt, decks, games in legs:
        write_decks(folder, decks)
        names = [f"{name}.dck" for name in decks]
        stream = seeds.stream_hex(seeds.stream_of(*(entry_from_dck(Path(folder) / name)["card_sha"]
                                                    for name in names)))
        for k, (first, n) in enumerate(_cuts(max(0, seeds.SEAT_BLOCK - games // 2), games)):
            d1, d2 = names if seeds.deck1_side(first) == 0 else names[::-1]
            if v1:
                requests.append((fmt, d1, d2, n, base + k, None))
            else:
                requests.append((fmt, d1, d2, n, base, {"stream": stream, "first": first}))
    return requests


def _order(requests):
    """The order the worker plays requests in (indexes): the matchups (format and lists) in
    turn, each one's requests last first, so another matchup's request comes between two of
    the same one wherever there's another to put there; then the first played again."""
    groups = {}
    for i, (fmt, d1, d2, *_) in enumerate(requests):
        groups.setdefault((fmt, *sorted((d1, d2))), []).append(i)
    turns = [list(reversed(group)) for group in groups.values()]
    order = []
    while any(turns):
        order += [turn.pop(0) for turn in turns if turn]
    return order + order[:1]


def _label(request):
    """A request in words: "a v b, Constructed games 19-21" (v2) or "..., seed 3 (4 games)"."""
    fmt, d1, d2, games, seed, v2 = request
    decks = f"{Path(d1).stem} v {Path(d2).stem}, {fmt}"
    if v2:
        first = int(v2["first"])
        return f"{decks} game {first}" if games == 1 else f"{decks} games {first}-{first + games - 1}"
    return f"{decks} seed {seed} ({games} game{'' if games == 1 else 's'})"


def _game_name(request, i):
    """Game i of a request in words: the result's game number (v2), or its place in the batch."""
    v2 = request[5]
    return f"game {int(v2['first']) + i}" if v2 else f"game {i + 1}"



# ============================================================ comparing

def _card_log_findings(request, copy, which):
    """A copy's card-log problems (cli._card_log_problems: a game without its DL|log line, a
    Commander game without both commanders, card data that fails its checks), as findings."""
    reader, text = copy.read()
    lines = _cli()._card_log_problems(request[0], len(copy.games), text, reader)
    return [("failed", f"{_label(request)}, played {which}: {line}") for line in lines]


_LIMIT_WORDS = ("it or a game before it in the same process hit one of Forge's time limits (\"Stopping slow "
                "match as draw\" or \"AI eval thread at timeout\"), which a busy computer can cause in one copy "
                "of a game and not the other, and a stopped game's thread can play on into the next game")


def _first_difference(fresh, warm):
    """Where two masked games first differ, in words."""
    for k, (a, b) in enumerate(zip(fresh, warm), 1):
        if a != b:
            return f"line {k} is {a!r} fresh and {b!r} warm"
    return f"the fresh copy has {len(fresh)} lines and the warm one {len(warm)}"


def _outcomes(copy):
    """Each game's (result, winner's seat - 1, starter's seat - 1, turns), read game by game (so
    a game whose lines can't be read is None, and the rest stay in place)."""
    found = []
    for game in copy.games:
        reader = LogReader(0)
        for line in [copy.header or ""] + game:
            reader.feed(line)
        g = reader.games[-1] if reader.games else None
        found.append(g and (g["r"], g["w"], g["first"], g["turns"]))
    return found


def _outcome(found):
    """A game's outcome (_outcomes) in words, as cardlog-check says it."""
    return "a game whose result can't be read" if found is None else _cli()._outcome(found)


def _compare(request, fresh, warm, n, of, replay):
    """Findings [(kind, line)] for one request played warm (the n-th of the worker's of
    requests) against its fresh copy. replay(i) plays game i warm again (Check.replay)."""
    cli = _cli()
    fmt = request[0]
    label = _label(request)
    where = f"{label} (the worker's request {n} of {of})"
    found = []
    if fresh.engine != warm.engine:
        found.append(("failed", f"{where}: the DLENGINE line is {fresh.engine!r} fresh and {warm.engine!r} warm."))
    by_line = fmt in cli.LINE_FOR_LINE
    outcome_f, outcome_w = _outcomes(fresh), _outcomes(warm)
    for i in range(min(len(fresh.games), len(warm.games))):
        a, b = fresh.masked(i), warm.masked(i)
        if a == b:
            continue
        name = f"{where}, {_game_name(request, i)}"
        limit = any(fresh.limits[:i + 1]) or warm.limits[i]
        same_outcome = outcome_f[i] == outcome_w[i]
        if not by_line:
            if not same_outcome:
                why = (_LIMIT_WORDS if limit else
                       f"plain Forge itself doesn't play a {fmt} game the same way every time")
                found.append(("unsure", f"{name} was {_outcome(outcome_f[i])} fresh and "
                                        f"{_outcome(outcome_w[i])} warm; {why}."))
            continue
        diff = _first_difference(a, b)
        if limit:
            found.append(("unsure", f"{name}: {diff}; {_LIMIT_WORDS}."))
        elif not same_outcome:
            found.append(("failed", f"{name} was {_outcome(outcome_f[i])} fresh and "
                                    f"{_outcome(outcome_w[i])} warm ({diff})."))
        elif [x for x in a if not x.startswith(cardlog.PREFIX)] == [x for x in b if not x.startswith(cardlog.PREFIX)]:
            found.append(("failed", f"{name}: only the card log's lines differ: {diff}."))
        else:
            again = replay(i)
            if again is None:
                found.append(("unsure", f"{name}: {diff}; played warm again, it hit one of Forge's time limits, "
                                        "so the check can't tell whether the difference comes back."))
            elif again == a:
                found.append(("unsure", f"{name}: {diff}; played warm again, it was the fresh game, so the "
                                        "difference didn't come back (Forge doesn't always repeat a game: the "
                                        "order of its sets of cards, which a warm worker can't put back, or its "
                                        "attack checks on two threads, can change one)."))
            else:
                found.append(("failed", f"{name}: {diff}; played warm again, it differed again "
                                        f"({_first_difference(a, again)})."))
    if warm.cut and len(warm.games) < len(fresh.games):
        found.append(("unsure", f"{where}: the worker was replaced after {len(warm.games)} of its "
                                f"{len(fresh.games)} games (one hit one of Forge's time limits or crashed), "
                                "and a v1 batch can't go on from the middle, so its later games weren't compared."))
    elif len(warm.games) != len(fresh.games):
        found.append(("failed", f"{where}: the worker played {len(warm.games)} games, the fresh process "
                                f"{len(fresh.games)}."))
    return found


def _verdict(findings, version):
    """warm_leg's answer from its findings."""
    if not findings:
        return None
    kind = "failed" if any(k == "failed" for k, _ in findings) else "unsure"
    head = ("A warm worker didn't play the same games as fresh processes"
            + (f" with Forge {version}" if version else "") + ":")
    lines = [head] + [f"  {line}" for _, line in findings]
    if kind == "unsure":
        lines.append("So the check can't tell whether a warm worker plays the same games as a fresh process. "
                     "Run it again" + (" when the computer is less busy." if any(
                         "time limit" in line for _, line in findings) else "."))
    return kind, lines
