"""Field ratings, Bradley-Terry fit with starter term, residual flags, and APT scheduling.

Split out of decklab.lib.forge.seqstats (which re-exports every symbol here).
"""
import math
import random

from . import seqstats as runtime, views
from .cardstats import _discoveries
from .seqstats import (
    APT_EPS,
    BT_DRAWS,
    BT_ITERATIONS,
    BT_PRIOR_SD,
    BT_TOLERANCE,
    FIELD_CAP,
    RESIDUAL_FDR,
    RESIDUAL_POINTS,
    Z95,
    _EPS,
    _decided,
    _pearson,
    _strata,
)

# ============================================================ the field (section 7.5)

def field_row(games, p):
    """One opponent's numbers for the field view (section 7.5): {"n": games, "value", "low",
    "high" (views.balanced's headline rate and range, None without both strata), "pi", "se"
    (decided_share's π̂ and SE, None without decided games in both strata), "d": the decided
    games (an int)}."""
    (n1, w1, o1), (n2, w2, o2) = _strata(games, p)
    both = views.balanced(w1, n1, w2, n2)
    pi, se, _ = _decided((w1, w2), (o1, o2))
    value, low, high = both if both else (None, None, None)
    return {"n": len(games), "value": value, "low": low, "high": high, "pi": pi, "se": se,
            "d": w1 + o1 + w2 + o2}


def field_average(rows, of=None):
    """The equal-weight field average over rows (field_row() answers; those without a value are
    left out): {"value", "low", "high" (MOVER over the equal-weight sum), "counted": m, "of": of
    or len(rows), "partial": m < of, "se_wald": sqrt(Σ se_j²)/m (the harness's; None when a
    counted row has no se)}; None when no row counts."""
    counted = [r for r in rows if r.get("value") is not None]
    if not counted:
        return None
    m = len(counted)
    of = len(rows) if of is None else of
    value = sum(r["value"] for r in counted) / m
    low = value - math.sqrt(sum((r["value"] - r["low"]) ** 2 for r in counted)) / m
    high = value + math.sqrt(sum((r["high"] - r["value"]) ** 2 for r in counted)) / m
    ses = [r.get("se") for r in counted]
    se_wald = None if any(s is None for s in ses) else math.sqrt(sum(s * s for s in ses)) / m
    return {"value": value, "low": low, "high": high, "counted": m, "of": of, "partial": m < of,
            "se_wald": se_wald}


# ------------------------------------------------------------ Bradley-Terry

def _sorted_ids(ids):
    try:
        return sorted(ids)
    except TypeError:
        return sorted(ids, key=repr)


def _cells(data):
    """data's cells with decided games, in a fixed order: [(i, j, i_started, wins, decided)]."""
    cells = [(i, j, bool(st), w, n) for (i, j, st), (w, n) in data.items() if n]
    cells.sort(key=lambda c: (repr(c[0]), repr(c[1]), c[2]))
    return cells


def _component(cells, player):
    """The players connected to player through cells."""
    links = {}
    for i, j, _, _, _ in cells:
        links.setdefault(i, set()).add(j)
        links.setdefault(j, set()).add(i)
    seen, todo = {player}, [player]
    while todo:
        for other in links.get(todo.pop(), ()):
            if other not in seen:
                seen.add(other)
                todo.append(other)
    return seen


def bt_component(data, player):
    """The players connected to player through data's pairings (a set; {player} alone when it
    has no games). data is bt_fit()'s; a pairing with no decided game links nobody."""
    return _component(_cells(data), player)


def _sigmoid(x):
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


def _log1pexp(x):
    return x + math.log1p(math.exp(-x)) if x > 0 else math.log1p(math.exp(x))


def _objective(cells, idx, theta, prior_sd):
    """The penalised log-likelihood LL(β, h) − (Σ β² + h²)/(2·prior_sd²)."""
    k = len(idx)
    total = 0.0
    for i, j, st, w, n in cells:
        eta = theta[idx[i]] - theta[idx[j]] + (theta[k] if st else -theta[k])
        total += w * eta - n * _log1pexp(eta)
    return total - sum(b * b for b in theta) / (2 * prior_sd ** 2)


def _gradient_information(cells, idx, theta, prior_sd):
    """(gradient, penalised information) of the objective at theta (β in idx's order, then h)."""
    k = len(idx)
    grad = [0.0] * (k + 1)
    info = [[0.0] * (k + 1) for _ in range(k + 1)]
    for i, j, st, w, n in cells:
        a, b, s = idx[i], idx[j], 1.0 if st else -1.0
        pr = _sigmoid(theta[a] - theta[b] + s * theta[k])
        resid, weight = w - n * pr, n * pr * (1 - pr)
        x = {}
        for u, xu in ((a, 1.0), (b, -1.0), (k, s)):
            x[u] = x.get(u, 0.0) + xu
        for u, xu in x.items():
            if not xu:
                continue
            grad[u] += xu * resid
            for v, xv in x.items():
                if xv:
                    info[u][v] += xu * xv * weight
    for u in range(k):
        grad[u] -= theta[u] / prior_sd ** 2
        info[u][u] += 1 / prior_sd ** 2
    # Finite ridge prior on starter advantage h prevents separation divergence.
    grad[k] -= theta[k] / prior_sd ** 2
    info[k][k] += 1 / prior_sd ** 2
    return grad, info


def _inverse(a):
    """The inverse of the square matrix a (Gauss-Jordan with partial pivoting); None when it's
    singular."""
    n = len(a)
    m = [list(row) + [1.0 if c == r else 0.0 for c in range(n)] for r, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-300:
            return None
        m[c], m[piv] = m[piv], m[c]
        f = m[c][c]
        m[c] = [x / f for x in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c]
                row_c = m[c]
                m[r] = [x - f * y for x, y in zip(m[r], row_c)]
    inv = [row[n:] for row in m]
    return [[(inv[r][c] + inv[c][r]) / 2 for c in range(n)] for r in range(n)]


def _newton(cells, players, prior_sd, start=None, max_iter=BT_ITERATIONS):
    """(theta, information, iterations, converged): penalised Newton-Raphson from start (zeros by
    default), halving a step that would lower the objective, stopping once the largest full
    Newton step is under BT_TOLERANCE. When halving can't find a step that keeps the objective
    (below t = 1e-8), the fit stays where it is and stops, converged only if that full step was
    already under BT_TOLERANCE."""
    idx = {q: k for k, q in enumerate(players)}
    theta = list(start) if start else [0.0] * (len(players) + 1)
    obj = runtime._objective(cells, idx, theta, prior_sd)
    converged, iterations = False, 0
    for iterations in range(1, max_iter + 1):  # noqa: B007  # returned after loop
        grad, info = _gradient_information(cells, idx, theta, prior_sd)
        inv = _inverse(info)
        if inv is None:
            break
        step = [sum(r * g for r, g in zip(row, grad)) for row in inv]
        size = max(abs(d) for d in step)
        t, accepted = 1.0, False
        while t >= 1e-8:
            new = [x + t * d for x, d in zip(theta, step)]
            new_obj = runtime._objective(cells, idx, new, prior_sd)
            if new_obj >= obj - 1e-9 * (1 + abs(obj)):
                accepted = True
                break
            t /= 2
        if not accepted:
            converged = size < BT_TOLERANCE
            break
        theta, obj = new, new_obj
        if size < BT_TOLERANCE:
            converged = True
            break
    _, info = _gradient_information(cells, idx, theta, prior_sd)
    return theta, info, iterations, converged


def bt_fit(data, *, prior_sd=BT_PRIOR_SD):
    """The Bradley-Terry fit with a starter term (section 7.5) of data: {(i, j, i_started):
    [i's wins, decided games]} over one connected component. logit P(i beats j | i starts) =
    β_i − β_j + h, fitted by penalised Newton-Raphson (prior N(0, prior_sd²) on each β and on
    h to prevent separation divergence; no β fixed, so Σβ = 0 at the maximum in each component,
    whatever the players' order). {"players": [ids, sorted], "beta": {id: β}, "h", "cov": the inverse penalised
    information as a list of rows in "players" order then h, "phi": max(1, X²/df), "x2":
    Pearson's X² over the cells with decided games, "df": cells − (players − 1) − 1 (at least 1),
    "iterations", "converged", "prior_sd"}; None when no cell has a decided game."""
    cells = _cells(data)
    if not cells:
        return None
    players = _sorted_ids({c[0] for c in cells} | {c[1] for c in cells})
    theta, info, iterations, converged = _newton(cells, players, prior_sd)
    cov = _inverse(info)
    k = len(players)
    idx = {q: n for n, q in enumerate(players)}
    x2 = 0.0
    for i, j, st, w, n in cells:
        pr = _sigmoid(theta[idx[i]] - theta[idx[j]] + (theta[k] if st else -theta[k]))
        var = n * pr * (1 - pr)
        if var > 0:
            x2 += (w - n * pr) ** 2 / var
    df = max(1, len(cells) - (k - 1) - 1)
    return {"players": players, "beta": {q: theta[n] for n, q in enumerate(players)}, "h": theta[k],
            "cov": cov, "phi": max(1.0, x2 / df), "x2": x2, "df": df, "iterations": iterations,
            "converged": converged, "prior_sd": prior_sd}


def _predict(beta_i, beta_j, h):
    return (_sigmoid(beta_i - beta_j + h) + _sigmoid(beta_i - beta_j - h)) / 2


def bt_predict(fit, i, j):
    """i's predicted win chance against j, balanced for the starter: ½[σ(β_i − β_j + h) +
    σ(β_i − β_j − h)]."""
    return _predict(fit["beta"][i], fit["beta"][j], fit["h"])


def _cholesky(a):
    """The lower Cholesky factor of a symmetric positive (semi-)definite matrix; a pivot that
    rounding makes ≤ 0 is taken as 0."""
    n = len(a)
    low = [[0.0] * n for _ in range(n)]
    for r in range(n):
        for c in range(r + 1):
            s = a[r][c] - sum(low[r][k] * low[c][k] for k in range(c))
            if r == c:
                low[r][c] = math.sqrt(s) if s > 0 else 0.0
            else:
                low[r][c] = s / low[c][c] if low[c][c] else 0.0
    return low


def _rank(values, me):
    """1 + how many of values are greater than values[me]."""
    mine = values[me]
    return 1 + sum(1 for r, x in enumerate(values) if r != me and x > mine)


def bt_rating(fit, player, field_players):
    """player's rating against an average deck of field_players (those in the fit), section
    7.5: {"value": R, "low", "high" (c ± Z95·sqrt(φ)·SE through the same map), "c", "se",
    "rank", "rank_low", "rank_high" (the 2.5 % and 97.5 % points of player's rank over BT_DRAWS
    draws of β from N(β̂, φΣ), random.Random(1)), "of": the lists ranked (the field lists, and
    player when it isn't one), "h_points": 100·(σ(h) − ½)}. c = β_player − the field lists'
    mean β, R = ½[σ(c + h) + σ(c − h)]. None when player isn't in the fit or no field list is."""
    if not fit or player not in fit["beta"] or fit.get("cov") is None or not fit.get("converged", True):
        return None
    players = fit["players"]
    idx = {q: n for n, q in enumerate(players)}
    wanted = set(field_players)
    field = [q for q in players if q in wanted]
    if not field:
        return None
    beta, h, cov, phi = fit["beta"], fit["h"], fit["cov"], fit["phi"]
    m = len(field)
    c = beta[player] - sum(beta[q] for q in field) / m
    a = [0.0] * (len(players) + 1)
    a[idx[player]] += 1.0
    for q in field:
        a[idx[q]] -= 1.0 / m
    nz = [u for u, x in enumerate(a) if x]
    se = math.sqrt(max(0.0, sum(a[u] * cov[u][v] * a[v] for u in nz for v in nz)))
    half = Z95 * math.sqrt(phi) * se
    ranked = field if player in wanted else [q for q in players if q in wanted or q == player]
    me = ranked.index(player)
    sub = [[phi * cov[idx[u]][idx[v]] for v in ranked] for u in ranked]
    chol = _cholesky(sub)
    mean = [beta[u] for u in ranked]
    rng = random.Random(1)
    n = len(ranked)
    ranks = []
    for _ in range(BT_DRAWS):
        zs = [rng.gauss(0.0, 1.0) for _ in range(n)]
        draw = [mean[r] + sum(chol[r][k] * zs[k] for k in range(r + 1)) for r in range(n)]
        ranks.append(_rank(draw, me))
    ranks.sort()
    return {"value": _predict(c, 0.0, h), "low": _predict(c - half, 0.0, h), "high": _predict(c + half, 0.0, h),
            "c": c, "se": se, "rank": _rank(mean, me),
            "rank_low": ranks[math.ceil(0.025 * BT_DRAWS) - 1], "rank_high": ranks[math.ceil(0.975 * BT_DRAWS) - 1],
            "of": n, "h_points": 100 * (_sigmoid(h) - 0.5)}


def residual_flags(data, fit, player, observed):
    """Leave-one-pairing-out residual flags of player's pairings (section 7.5). observed is
    {opponent: (π̂_j, SE_obs_j)} (decided_share's, from player's side). For each opponent j
    that player has decided games with and observed has numbers for: refit without the pairing
    (warm-started from fit), r_j = π̂_j − the refit's bt_predict(player, j), Var_j = SE_obs_j² +
    gᵀ Σ_(−ij) g (g the prediction's gradient in β_player, β_j and h; no φ), z_j and a
    two-sided p_j. The flags are the Benjamini-Hochberg discoveries at RESIDUAL_FDR among these
    p-values that also have |r_j| ≥ RESIDUAL_POINTS: "strong" (r_j > 0: player does better
    against j than its rating says) or "weak". [{"opponent", "r", "z", "p", "flag": "strong" |
    "weak" | None}] in opponent order, with no entry for a pairing that is a bridge (removing it
    splits player's component)."""
    if not fit or player not in fit["beta"]:
        return []
    if not fit.get("converged", True):
        return []
    if not fit.get("converged", True):
        return []
    cells = _cells(data)
    players = fit["players"]
    idx = {q: n for n, q in enumerate(players)}
    k = len(players)
    start = [fit["beta"][q] for q in players] + [fit["h"]]
    prior_sd = fit.get("prior_sd", BT_PRIOR_SD)
    whole = _component(cells, player)
    opponents = _sorted_ids({c[1] if c[0] == player else c[0] for c in cells
                             if player in (c[0], c[1]) and c[0] != c[1]})
    out = []
    for j in opponents:
        seen = observed.get(j)
        if j not in idx or not seen or seen[0] is None or seen[1] is None:
            continue
        rest = [c for c in cells if {c[0], c[1]} != {player, j}]
        if _component(rest, player) != whole:
            continue
        theta, info, _, converged = _newton(rest, players, prior_sd, start=start)
        if not converged:
            theta, info, _, converged = _newton(rest, players, prior_sd)
        if not converged:
            continue
        cov = _inverse(info)
        if cov is None:
            continue
        a, b = idx[player], idx[j]
        diff, h = theta[a] - theta[b], theta[k]
        s1, s2 = _sigmoid(diff + h), _sigmoid(diff - h)
        q1, q2 = s1 * (1 - s1), s2 * (1 - s2)
        grad = {a: (q1 + q2) / 2, b: -(q1 + q2) / 2, k: (q1 - q2) / 2}
        var = seen[1] ** 2 + sum(gu * cov[u][v] * gv for u, gu in grad.items() for v, gv in grad.items())
        r = seen[0] - (s1 + s2) / 2
        z = r / math.sqrt(var) if var > 0 else 0.0
        out.append({"opponent": j, "r": r, "z": z, "p": math.erfc(abs(z) / math.sqrt(2)), "flag": None})
    found = _discoveries([row["p"] for row in out], RESIDUAL_FDR) if out else set()
    for n, row in enumerate(out):
        if n in found and abs(row["r"]) >= RESIDUAL_POINTS:
            row["flag"] = "strong" if row["r"] > 0 else "weak"
    return out


def apt_pick(rows, k):
    """The k opponents to play next (section 7.5): rows are {"id", "n", "pi" (π̂ or None),
    "inflight": bool, "meaningful": bool}; among the eligible ones (n < FIELD_CAP, not in
    flight, meaningful), the k smallest sqrt(n)·(|π̂ − 0.5| + APT_EPS), ties to fewer games then
    the id. A row with no π̂ yet counts as even (|π̂ − 0.5| = 0). A list of ids."""
    eligible = [r for r in rows if r["n"] < FIELD_CAP and not r.get("inflight") and r.get("meaningful", True)]

    def score(r):           # rounded, so scores equal but for float noise tie
        gap = 0.0 if r.get("pi") is None else abs(r["pi"] - 0.5)
        return round(math.sqrt(r["n"]) * (gap + APT_EPS), 12), r["n"], repr(r["id"])
    return [r["id"] for r in sorted(eligible, key=score)[:max(0, k)]]


def _average_ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and xs[order[end + 1]] == xs[order[start]]:
            end += 1
        for pos in range(start, end + 1):
            ranks[order[pos]] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def spearman(xs, ys):
    """Spearman's rank correlation of two equal-length sequences, average ranks for ties; None
    when either is constant or shorter than 2 (or their lengths differ)."""
    xs, ys = list(xs), list(ys)
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    return _pearson(_average_ranks(xs), _average_ranks(ys))
