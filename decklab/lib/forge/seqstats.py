"""Sequential statistics for Deck Lab's simulations (simulation wave 3, the report's R12, R13
and R15): when an adaptive run stops, paired differences between a deck and a changed version
of it, the field average, a Bradley-Terry rating with a starter term, residual flags, and how a
field run spends its games. forge-trial/sim-wave3-contract.md section 7 is the specification:
every formula and constant here is that section's.

Every function is pure: it works on game dicts as results store them ({"g", "w": the winning
side or None, "first": the starting side or None, "r", "rounds", "turns", "ms", ...}), and side
p is the deck the question is about. The strata are p on the play (first == p) and p on the
draw; a game whose starter isn't known is in neither. A non-win (draw, timeout, error) counts as
a loss for p, as the headline win rate does. Standard library only. The page, the command
line, the coordinators (adaptive.py, field.py, variants.py, experiment.py) and the combined
run's harness share this one implementation. The numbers aren't rounded here (the ranges that
come from views are, as the page shows them); callers round what they show.

    assess_estimate(games, p)       the page's planned games before the pilot (section 7.2)
    assess_next(games, p, h, cap, topups_done, *, plan_done)
                                    (more games, reason) of an "assess" run (section 7.2)
    decided_share(games, p)         the decided-share statistic: estimate, SE, z (section 7.3)
    look(games, p, n_total, *, max_games, stopped)
                                    one look of a "who's ahead" run (section 7.3)
    ahead_next(games, p, *, max_games)
                                    (more games, the next look) of a "who's ahead" run
    last_look(max_games, looks)     the last look a run can reach (HP_FINAL's)
    anytime_range(games, p)         the anytime-valid range (section 7.6)
    anytime_counts(wins, games)    the same range from live win/game counts
    paired_games(base_games, paired_games_, base_side, variant_side)
                                    the games of both arms, matched by g (section 7.4)
    paired_diff(base_games, paired_games_, base_side, variant_side)
                                    the paired difference of one opponent (section 7.4)
    paired_field(diffs)             the field's paired difference over opponents (section 7.4)
    paired_verdict(low, high, margin)
                                    better / worse / little_difference / ... (section 7.4)
    paired_look(diff, games_per_opponent, *, looks, max_games, margin, stopped, interim)
                                    one look of an adaptive variant test (section 7.4)
    field_row(games, p)             one opponent's numbers for the field view (section 7.5)
    field_average(rows, of=None)    the equal-weight field average with its MOVER range
    bt_fit(data, *, prior_sd)       the Bradley-Terry fit with a starter term (section 7.5)
    bt_component(data, player)      the players connected to player by games
    bt_predict(fit, i, j)           i's predicted win chance against j, starter-balanced
    bt_rating(fit, player, field_players)
                                    the rating against an average field deck, and its rank
    residual_flags(data, fit, player, observed)
                                    leave-one-pairing-out residual flags, BH at RESIDUAL_FDR
    apt_pick(rows, k)               the k opponents a field run plays next (APT)
    spearman(xs, ys)                Spearman's rank correlation, average ranks for ties
"""
import math
import random

from . import views
from .cardstats import _discoveries, wilson

# ============================================================ constants (frozen names; section 7.1)

Z95 = 1.959964
AV_RHO = 50.4       # normal-mixture confidence sequence parameter, tuned for 1,600 games
AV_ALPHA = 0.05
HP_LOOKS = (400, 800, 1600, 3200)       # the looks of a "who's ahead" run, in games
HP_INTERIM = 3.0                        # the Haybittle-Peto bound at an interim look (and a stopped one)
HP_FINAL = 2.008                        # ... and at the last look the run can reach
ASSESS_PILOT = 400                      # an "assess" run's first stage
ASSESS_HALF_WIDTH = 0.03                # the half-width it plays to
ASSESS_MARGIN = 1.03                    # the plan's allowance for MOVER-Wilson's longer side
CAP = 3200                              # the most games an adaptive run plays
ASSESS_TOPUPS = 1                       # top-ups after the planned stage
EQUIV = 0.05                            # "about even": views.ABOUT_EVEN (checked by S's tests)
VARIANT_EQUIV_FIELD = 0.02              # config forge_variant_margin's default: against the field
VARIANT_EQUIV_ONE = 0.03                # config forge_variant_margin_one's default: against one deck
PAIRED_LOOKS = HP_LOOKS                 # a variant test's looks against one opponent
FIELD_PAIRED_LOOKS = (200, 400, 800, 1600)      # ... and against the field, per opponent
FIELD_FLOOR = 200                       # a field run's games per opponent before APT
FIELD_STEP = 100                        # games an APT pick plays
FIELD_CAP = 1600                        # no opponent gets more than this from APT
APT_EPS = 0.05                          # APT's epsilon (section 7.1)
RESIDUAL_FDR = 0.10                     # Benjamini-Hochberg's rate for the residual flags
RESIDUAL_POINTS = 0.05                  # ... and the smallest residual flagged
BT_PRIOR_SD = 4.0                       # the Bradley-Terry ratings' prior SD (logits)
BT_DRAWS = 4000                         # draws for the rank range

# The decisions of look() and paired_look(), and their outcomes as summaries store them
# (section 14.1).
DECISIONS = ("continue", "ahead", "slightly_ahead", "about_even", "not_settled", "not_settled_stopped")
PAIRED_VERDICTS = ("better", "worse", "slightly_better", "slightly_worse", "little_difference", "not_settled")

TOPUP_SLACK = 0.002                     # an assess top-up plays only when the half-width is this much over h
STARTER_MISMATCH_WARN = 0.01            # a variant test warns when more of its common games than this differ in starter
BT_ITERATIONS = 60                      # the Bradley-Terry fit's Newton-Raphson steps at most
BT_TOLERANCE = 1e-10                    # ... stopping once the largest step is under this
_EPS = 1e-9                             # slack for "within the margin" (as views._lead's)


# ============================================================ counting

def _strata(games, p):
    """[(games, p's wins, the other side's wins)] for p on the play, then p on the draw."""
    counts = [[0, 0, 0], [0, 0, 0]]
    for g in games:
        first = g.get("first")
        if first is None:
            continue
        s = 0 if first == p else 1
        counts[s][0] += 1
        if g.get("w") == p:
            counts[s][1] += 1
        elif g.get("w") is not None:
            counts[s][2] += 1
    return [tuple(c) for c in counts]


def _ceil25(x):
    """x rounded up to a multiple of 25 (an int)."""
    return int(math.ceil(x / 25 - 1e-9)) * 25


def _half_width(play_games, play_wins, draw_games, draw_wins, games=None, wins=None):
    """The larger side of views.balanced's range (the headline's), or of the raw share's Wilson
    range when p never went first or never went second (as the page falls back to it); None
    without games."""
    both = views.balanced(play_wins, play_games, draw_wins, draw_games)
    if both:
        value, low, high = both
    else:
        games = play_games + draw_games if games is None else games
        wins = play_wins + draw_wins if wins is None else wins
        if not games:
            return None
        value = wins / games
        low, high = wilson(wins, games)
    return max(value - low, high - value)


# ============================================================ assess (section 7.2)

def assess_estimate(games, p):
    """The page's estimate of an "assess" run's total games before its pilot is played:
    ceil25(Z95² · v / h²) with section 7.2's shrunk rates, h = ASSESS_HALF_WIDTH, and f the share
    of p's games on the play kept within 0.2-0.8 (0.5 with no games); kept within ASSESS_PILOT
    and CAP, because a run always plays its pilot and never more than CAP. For the time shown
    only, never for stopping. An int: 1,075 for a result with no games."""
    (n1, w1, _), (n2, w2, _) = _strata(games, p)
    n = n1 + n2
    f = min(0.8, max(0.2, n1 / n)) if n else 0.5
    p1, p2 = (w1 + 1) / (n1 + 2), (w2 + 1) / (n2 + 2)
    v = (p1 * (1 - p1) / f + p2 * (1 - p2) / (1 - f)) / 4
    return max(ASSESS_PILOT, min(CAP, _ceil25(Z95 ** 2 * v / ASSESS_HALF_WIDTH ** 2)))


def _assess(n, hw, h=ASSESS_HALF_WIDTH, cap=CAP, topups_done=0, plan_done=None):
    """assess_next's rule on n games whose range has half-width hw."""
    pilot = min(ASSESS_PILOT, cap)
    if n < pilot:
        return pilot - n, "pilot"
    if hw is not None and hw <= h:
        return 0, "precise"
    if n >= cap or hw is None:
        return 0, "capped"
    total = min(cap, _ceil25(max(n + 100, n * (hw / h) ** 2 * ASSESS_MARGIN)))
    if plan_done is None:
        plan_done = n > ASSESS_PILOT or topups_done > 0
    if not plan_done:
        return total - n, "plan"
    if hw > h + TOPUP_SLACK and topups_done < ASSESS_TOPUPS:
        return total - n, "top-up"
    return 0, "capped at plan"


def assess_next(games, p, h=ASSESS_HALF_WIDTH, cap=CAP, topups_done=0, *, plan_done=None):
    """(more games, reason) for an "assess" run with these games so far (section 7.2); more is 0
    when the run stops. In order:
    - fewer than ASSESS_PILOT games (or cap, when that's less): the rest of the pilot, "pilot";
    - the headline range's half-width hw (views.balanced's longer side) at most h: 0, "precise";
    - cap games or more: 0, "capped";
    - the plan not played yet: N_total − n, "plan", with N_total = ceil25(max(n + 100,
      n · (hw/h)² · ASSESS_MARGIN)) kept to cap;
    - after the plan, while hw > h + TOPUP_SLACK and topups_done < ASSESS_TOPUPS: N_total − n
      again, "top-up";
    - otherwise 0, "capped at plan".
    plan_done says whether the run has played the stage a "plan" answer asked for. A run that
    starts from a result already holding more than ASSESS_PILOT games should pass
    plan_done=False for its first call after the pilot, and True after its plan stage. Left as
    None it's worked out as (n > ASSESS_PILOT or topups_done > 0), which is right for a run that
    started with ASSESS_PILOT games or fewer."""
    (n1, w1, _), (n2, w2, _) = _strata(games, p)
    n = len(games)
    wins = sum(1 for g in games if g.get("w") == p)
    return _assess(n, _half_width(n1, w1, n2, w2, n, wins), h, cap, topups_done, plan_done)


# ============================================================ who's ahead (section 7.3)

def _decided(a, b):
    """(π̂, SE, z) of the decided-share statistic from p's wins a = [play, draw] and the other
    side's b; (None, None, None) when a stratum has no decided game."""
    d = (a[0] + b[0], a[1] + b[1])
    if not d[0] or not d[1]:
        return None, None, None
    pi = (a[0] / d[0] + a[1] / d[1]) / 2
    t = [(a[s] + 0.5) / (d[s] + 1) for s in (0, 1)]
    se = math.sqrt(t[0] * (1 - t[0]) / d[0] + t[1] * (1 - t[1]) / d[1]) / 2
    return pi, se, (pi - 0.5) / se


def decided_share(games, p):
    """The decided-share statistic of section 7.3: {"pi": π̂ (or None), "se": SE (or None),
    "z": z (or None: a stratum with no decided games), "a": [a_play, a_draw], "b": [b_play,
    b_draw], "d": [d_play, d_draw]}. a is p's wins, b the other side's; draws, timeouts and
    errors are in neither. The SE gives each stratum half a win and a decided game
    (cardstats._difference's rule), so 200-0 in both strata still has a finite z."""
    (_, a1, b1), (_, a2, b2) = _strata(games, p)
    pi, se, z = _decided((a1, a2), (b1, b2))
    return {"pi": pi, "se": se, "z": z, "a": [a1, a2], "b": [b1, b2], "d": [a1 + b1, a2 + b2]}


def last_look(max_games=CAP, looks=HP_LOOKS):
    """The last look a run of at most max_games can reach: the last entry of looks that is
    ≤ max_games (None when there's none; max_games None: looks' last)."""
    if max_games is None:
        return looks[-1] if looks else None
    reachable = [n for n in looks if n <= max_games]
    return reachable[-1] if reachable else None


def _is_final(n, max_games, looks):
    """Whether a look at n games is the last one the run can reach (every look is, when no
    entry of looks is reachable)."""
    last = last_look(max_games, looks)
    return last is None or n >= last


def _decide(z, bound, lead_side, even, final, stopped):
    """(decision, side) of a "who's ahead" look: section 7.3's rules on z, the bound, the side
    the page's lead puts ahead (0: p, or None) and whether the range judged lies within ±EQUIV.
    Without a z (a stratum with no decided game) the look can only go on."""
    if z is None:
        ahead, even, z_side = False, False, None
    else:
        z_side = 0 if z > 0 else 1
        ahead = abs(z) >= bound and lead_side == z_side
    if ahead:
        return ("slightly_ahead" if even else "ahead"), z_side
    if even:
        return "about_even", None
    return ("not_settled_stopped" if stopped else "not_settled" if final else "continue"), None


def look(games, p, n_total, *, max_games=CAP, stopped=False):
    """One look at games (n_total of them) for side p (section 7.3): {"look": n_total, "z",
    "bound", "low", "high", "decision", "side"}.
    - bound: HP_FINAL at the last look max_games reaches (n_total ≥ last_look(max_games)),
      HP_INTERIM at other looks and at a stopped one (stopped: the run was stopped between
      planned looks).
    - decision, one of DECISIONS: "ahead" when |z| ≥ bound and the page's lead (views._lead)
      puts the same side ahead; "about_even" when the range judged lies within ±EQUIV
      (planned look: the page's lead says about_even or slightly_ahead; stopped look: π̂ ±
      HP_INTERIM·SE lies within 0.5 ± EQUIV); "slightly_ahead" when both hold; otherwise
      "continue", "not_settled" at the last look, or "not_settled_stopped" for a stopped look.
      Without a z (a stratum with no decided game) the look continues or isn't settled.
    - side: the side ahead (0: p) for ahead and slightly_ahead, else None.
    - low and high: the range the decision was judged on: the headline range of p's win rate
      (rounded, as the page shows it) at a planned look; π̂ ± HP_INTERIM·SE, kept within 0-1, at
      a stopped one (None without a z).
    - basis: what the decision's range was: "decided" or "comparison" at a planned look (the
      page's lead's basis; with draws, timeouts or errors it's "comparison", judged on
      views._comparison's range, so low and high, which stay the headline rate, can sit below
      50% beside "ahead"), "decided_share" at a stopped look, None without a lead."""
    (n1, w1, o1), (n2, w2, o2) = _strata(games, p)
    pi, se, z = _decided((w1, w2), (o1, o2))
    final = _is_final(n_total, max_games, HP_LOOKS)
    bound = HP_INTERIM if stopped or not final else HP_FINAL
    rates = views._winrate(games, p)
    lead = views._lead(games, p, rates["winrate"], views._comparison(games, p))
    lead_side = lead["side"] if lead else None
    if stopped:
        low, high = (None, None) if pi is None else (pi - HP_INTERIM * se, pi + HP_INTERIM * se)
        even = low is not None and low >= 0.5 - EQUIV - _EPS and high <= 0.5 + EQUIV + _EPS
        basis = "decided_share"
        if low is not None:
            low, high = max(0.0, low), min(1.0, high)
    else:
        low, high = rates["winrate"].get("low"), rates["winrate"].get("high")
        even = bool(lead) and lead["verdict"] in ("about_even", "slightly_ahead")
        basis = lead.get("basis") if lead else None
    decision, side = _decide(z, bound, lead_side, even, final, stopped)
    return {"look": n_total, "z": z, "bound": bound, "low": low, "high": high, "decision": decision,
            "side": side, "basis": basis}


def ahead_next(games, p, *, max_games=CAP):
    """(more games, the next look) of a "who's ahead" run whose result has these games: the
    games up to the first entry of HP_LOOKS that is > the games played and ≤ max_games, or
    (0, None) when there's no look left (a result with 3,200 games or more). So a result that
    already has 1,000 games looks at 1,600 and 3,200. Strictly greater, so a run calling it after
    each look moves on; a run starting from a result that has exactly an HP_LOOKS count (400,
    800, ...) and wants that look calls look() first."""
    n = len(games)
    for nxt in HP_LOOKS:
        if nxt > n and (max_games is None or nxt <= max_games):
            return nxt - n, nxt
    return 0, None


# ============================================================ anytime-valid range (section 7.6)

def _anytime(wins, n, *, rho=AV_RHO, alpha=AV_ALPHA):
    """(value, low, high) of section 7.6's confidence sequence for wins of n; None without games."""
    if not n:
        return None
    v = n / 4
    half = math.sqrt((v + rho) * math.log((v + rho) / (rho * alpha ** 2))) / n
    value = wins / n
    return value, max(0.0, value - half), min(1.0, value + half)


def anytime_range(games, p):
    """(value, low, high): p's raw share of wins with the normal-mixture confidence sequence of
    section 7.6 (AV_RHO, AV_ALPHA), valid at every n at once; None without games. Each game's
    starter is a fair coin flip, so the raw share estimates the balanced rate. Half-widths are
    about 8.2, 5.5, 3.8 and 2.7 points at 400, 800, 1,600 and 3,200 games."""
    return anytime_counts(sum(1 for g in games if g.get("w") == p), len(games))


def anytime_counts(wins, games, *, rho=AV_RHO, alpha=AV_ALPHA):
    """anytime_range from counts: non-wins stay in games, including draws and errors.

    Progress reports already have these counts, so no game list needs to be kept
    or reconstructed merely to show the live range. None before the first game.
    """
    return _anytime(wins, games, rho=rho, alpha=alpha)


# ============================================================ paired differences (section 7.4)

def _role(w, side):
    """Who won, from side's point of view: True (side), False (the other) or None (no winner)."""
    return None if w is None else w == side


def paired_games(base_games, paired_games_, base_side, variant_side):
    """The games of a base result and a paired result matched by g (section 7.4):
    {"pairs": [{"g", "y_base": 1 or 0, "y_variant": 1 or 0, "variant_first": bool, "same": bool}],
    "common": games in both arms, "starter_mismatch": common games with different starters (left
    out of pairs)}. base_side is the base deck's side in the base result, variant_side the
    variant's in the paired result; "same" is whether winner, starter, rounds, turns and result
    are equal in both arms. A common game whose starter isn't known in either arm counts as a
    mismatch. Pairs are in g order."""
    base = {g["g"]: g for g in base_games if g.get("g") is not None}
    variant = {g["g"]: g for g in paired_games_ if g.get("g") is not None}
    common = sorted(set(base) & set(variant))
    pairs, mismatch = [], 0
    for num in common:
        b, v = base[num], variant[num]
        if b.get("first") is None or v.get("first") is None \
                or (b["first"] == base_side) != (v["first"] == variant_side):
            mismatch += 1
            continue
        same = (_role(b.get("w"), base_side) == _role(v.get("w"), variant_side)
                and b.get("rounds") == v.get("rounds") and b.get("turns") == v.get("turns")
                and b.get("r") == v.get("r"))
        pairs.append({"g": num, "y_base": 1 if b.get("w") == base_side else 0,
                      "y_variant": 1 if v.get("w") == variant_side else 0,
                      "variant_first": v["first"] == variant_side, "same": same})
    return {"pairs": pairs, "common": len(common), "starter_mismatch": mismatch}


def _agresti_min(play, draw):
    """(center, var): Agresti-Min's adjusted difference of section 7.4 combined over the two
    strata, play and draw each (b, c, n); var is the stratum-combined variance (Var'_play +
    Var'_draw)/4. None unless both strata have pairs."""
    if not play[2] or not draw[2]:
        return None
    parts = []
    for b, c, n in (play, draw):
        b1, c1, n1 = b + 0.5, c + 0.5, n + 2
        parts.append(((b1 - c1) / n1, ((b1 + c1) - (b1 - c1) ** 2 / n1) / n1 ** 2))
    return (parts[0][0] + parts[1][0]) / 2, (parts[0][1] + parts[1][1]) / 4


def _pearson(xs, ys):
    """Pearson's correlation; None when either is constant or there are fewer than 2."""
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def paired_diff(base_games, paired_games_, base_side, variant_side):
    """One opponent's paired difference (variant minus base), section 7.4's Agresti-Min per
    stratum: {"delta", "low", "high", "z", "var", "n", "rho", "same", "unpaired": {"delta",
    "low", "high"}, "saved_share", "starter_mismatch": {"games", "of", "warn"}, "strata":
    {"play": {"b", "c", "n"}, "draw": {...}}, "center", "se"}.
    - delta is the plain estimate; low and high are the adjusted center ± Z95·se; z is
      center/se; var = se² is the stratum-combined variance paired_field sums. None without
      paired games in both strata.
    - The strata are whether the variant's side started (the same as the base's side, for the
      paired games). b counts the games the variant won and the base didn't, c the reverse.
    - rho: Pearson's correlation of the two arms' wins; None when either arm is constant.
    - same: the share of paired games equal in both arms (paired_games' "same"); None without.
    - unpaired: MOVER on views.balanced of each arm's paired games (section 7.4); None without
      both strata.
    - saved_share: 1 − (paired width / unpaired width)², about rho; None when rho is.
    - starter_mismatch: games in both arms with different starters (left out), of the common
      games; "warn" when more than STARTER_MISMATCH_WARN of them."""
    matched = paired_games(base_games, paired_games_, base_side, variant_side)
    pairs = matched["pairs"]
    strata, arms = {}, {}
    for name, first in (("play", True), ("draw", False)):
        part = [q for q in pairs if q["variant_first"] == first]
        strata[name] = {"b": sum(1 for q in part if q["y_variant"] and not q["y_base"]),
                        "c": sum(1 for q in part if q["y_base"] and not q["y_variant"]), "n": len(part)}
        arms[name] = (sum(q["y_variant"] for q in part), sum(q["y_base"] for q in part))
    mismatch = matched["starter_mismatch"]
    out = {"delta": None, "low": None, "high": None, "z": None, "var": None, "center": None, "se": None,
           "n": len(pairs), "rho": _pearson([q["y_variant"] for q in pairs], [q["y_base"] for q in pairs]),
           "same": sum(q["same"] for q in pairs) / len(pairs) if pairs else None,
           "unpaired": None, "saved_share": None,
           "starter_mismatch": {"games": mismatch, "of": matched["common"],
                                "warn": mismatch > STARTER_MISMATCH_WARN * matched["common"]},
           "strata": strata}
    play, draw = strata["play"], strata["draw"]
    combined = _agresti_min((play["b"], play["c"], play["n"]), (draw["b"], draw["c"], draw["n"]))
    if combined is None:
        return out
    center, var = combined
    se = math.sqrt(var)
    out.update(delta=((play["b"] - play["c"]) / play["n"] + (draw["b"] - draw["c"]) / draw["n"]) / 2,
               low=center - Z95 * se, high=center + Z95 * se, z=center / se, var=var, center=center, se=se)
    v_rate = views.balanced(arms["play"][0], play["n"], arms["draw"][0], draw["n"])
    b_rate = views.balanced(arms["play"][1], play["n"], arms["draw"][1], draw["n"])
    (v_v, l_v, u_v), (v_b, l_b, u_b) = v_rate, b_rate
    d = v_v - v_b
    unpaired = {"delta": d, "low": d - math.hypot(v_v - l_v, u_b - v_b),
                "high": d + math.hypot(u_v - v_v, v_b - l_b)}
    out["unpaired"] = unpaired
    width = unpaired["high"] - unpaired["low"]
    if out["rho"] is not None and width > 0:
        out["saved_share"] = 1 - ((out["high"] - out["low"]) / width) ** 2
    return out


def unpaired_diff(base_games, variant_games, base_side, variant_side):
    """Independent balanced win-rate difference, variant minus base (MOVER 95% range).

    Game numbers and seeds are never matched. Each arm needs both known starter
    strata. Unknown starters remain disclosed and are not guessed.
    """
    arms = []
    for games, side in ((base_games, base_side), (variant_games, variant_side)):
        strata = []
        for first in (True, False):
            selected = [game for game in games if type(game.get("first")) is int and game["first"] in (0, 1)
                        and (game["first"] == side) == first]
            strata.append((sum(game.get("w") == side for game in selected), len(selected)))
        rate = views.balanced(strata[0][0], strata[0][1], strata[1][0], strata[1][1])
        arms.append({"games": len(games), "unknown_starter": len(games) - sum(n for _, n in strata),
                     "strata": strata, "rate": rate if all(n for _, n in strata) else None})
    out = {"paired": False, "delta": None, "low": None, "high": None, "base": arms[0], "variant": arms[1]}
    if all(arm["rate"] is not None for arm in arms):
        b, lb, ub = arms[0]["rate"]
        v, lv, uv = arms[1]["rate"]
        delta = v - b
        out.update(delta=delta, low=max(-1, delta - math.hypot(v - lv, ub - b)),
                   high=min(1, delta + math.hypot(uv - v, b - lb)))
    return out


def _center_var(diff):
    """(center, var) of a paired_diff() or paired_field() answer: its own when it has them, else
    worked out from its strata, else from z and var; None when it has no difference."""
    if not diff:
        return None
    if diff.get("center") is not None and diff.get("var") is not None:
        return diff["center"], diff["var"]
    strata = diff.get("strata")
    if strata and "play" in strata and "draw" in strata:
        play, draw = strata["play"], strata["draw"]
        combined = _agresti_min((play["b"], play["c"], play["n"]), (draw["b"], draw["c"], draw["n"]))
        if combined is not None:
            return combined
    if diff.get("z") is not None and diff.get("var"):
        return diff["z"] * math.sqrt(diff["var"]), diff["var"]
    if diff.get("delta") is not None and diff.get("se"):
        return diff["delta"], diff["se"] ** 2
    return None


def paired_field(diffs):
    """The field's paired difference over opponents (section 7.4): diffs are paired_diff()
    answers, one per opponent still in the test. {"delta": the mean of the opponents' adjusted
    centers Δ'_j, "low", "high" (delta ± Z95·se), "z", "se": sqrt(Σ var_j)/k, "k", "center",
    "var"}; None when no opponent has a delta. Opponents without one (no paired games in both
    strata yet) are left out of k."""
    parts = [cv for cv in (_center_var(d) for d in diffs) if cv is not None]
    if not parts:
        return None
    k = len(parts)
    delta = math.fsum(c for c, _ in parts) / k
    se = math.sqrt(math.fsum(v for _, v in parts)) / k
    return {"delta": delta, "low": delta - Z95 * se, "high": delta + Z95 * se, "z": delta / se, "se": se,
            "k": k, "center": delta, "var": se * se}


def paired_verdict(low, high, margin):
    """The verdict of a range of the difference (section 7.4): one of PAIRED_VERDICTS.
    "better" when low > 0, "worse" when high < 0, "little_difference" when the range lies within
    ±margin, "slightly_better" or "slightly_worse" when both hold, "not_settled" otherwise (and
    without a range)."""
    if low is None or high is None:
        return "not_settled"
    within = low >= -margin - _EPS and high <= margin + _EPS
    if low > 0:
        return "slightly_better" if within else "better"
    if high < 0:
        return "slightly_worse" if within else "worse"
    return "little_difference" if within else "not_settled"


def paired_look(diff, games_per_opponent, *, looks=PAIRED_LOOKS, max_games=None, margin=VARIANT_EQUIV_ONE,
                stopped=False, interim=False):
    """One look of an adaptive variant test (section 7.4): diff is paired_diff()'s or
    paired_field()'s answer at games_per_opponent. {"games_per_opponent", "delta", "low",
    "high", "z", "bound", "interim", "stopped", "decision"}:
    - bound: HP_FINAL at the last look of looks that max_games reaches (max_games None: looks'
      last), HP_INTERIM otherwise, and HP_INTERIM when stopped or interim is set (a look made
      before "Play more" extended the test); "interim" says whether the bound was HP_INTERIM;
    - decision: "better" or "worse" (the "slightly_" form when the range also lies within
      ±margin) when |z| ≥ bound; else "little_difference" when the range lies within ±margin;
      else "continue", or "not_settled" at the last look and for a stopped look. Without a z
      the look continues or isn't settled;
    - low and high: the range judged: the diff's 95 % range at a planned look, center ±
      HP_INTERIM·se at a stopped look (as section 7.3's stopped look)."""
    final = not stopped and not interim and _is_final(
        games_per_opponent, looks[-1] if max_games is None else max_games, looks)
    bound = HP_FINAL if final else HP_INTERIM
    cv = _center_var(diff)
    delta = diff.get("delta") if diff else None
    low = diff.get("low") if diff else None
    high = diff.get("high") if diff else None
    z = None
    if cv is not None and cv[1] > 0:
        center, se = cv[0], math.sqrt(cv[1])
        z = center / se
        if stopped:
            low, high = center - HP_INTERIM * se, center + HP_INTERIM * se
    elif diff and diff.get("z") is not None:
        z = diff["z"]
    if z is None:
        decision = "not_settled" if final or stopped else "continue"
    else:
        within = low is not None and high is not None and low >= -margin - _EPS and high <= margin + _EPS
        if abs(z) >= bound:
            decision = ("slightly_" if within else "") + ("better" if z > 0 else "worse")
        elif within:
            decision = "little_difference"
        else:
            decision = "not_settled" if final or stopped else "continue"
    return {"games_per_opponent": games_per_opponent, "delta": delta, "low": low, "high": high, "z": z,
            "bound": bound, "interim": bound == HP_INTERIM, "stopped": stopped, "decision": decision}



from .seqstats_bt import (  # noqa: E402
    field_row, field_average, _sorted_ids, _cells, _component, bt_component,
    _sigmoid, _log1pexp, _objective, _gradient_information, _inverse, _newton,
    bt_fit, _predict, bt_predict, _cholesky, _rank, bt_rating,
    residual_flags, apt_pick, _average_ranks, spearman,
)
