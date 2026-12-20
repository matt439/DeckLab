"""Field view assembly and Bradley-Terry rating summary for decklab.lib.forge.field.

Split out of field.py (which re-exports every symbol here).
"""
import traceback

from . import ai, common, engine, field as runtime, gauntlet, lists, reliability, saved, seqstats, views
from .common import ForgeError, _now
from .field import _field, _opponents, _pair_state, last_note

class _given:
    """A pool the caller gave run_field, as a context manager that leaves it open."""

    def __init__(self, pool):
        self.pool = pool

    def __enter__(self):
        return self.pool

    def __exit__(self, *exc):
        return False



# ============================================================ the view

def _side_id(entry, eng):
    """entry's side id with eng (E3's engine.entry_side_id when built, else wave 2's
    engine.side_id of its triple)."""
    found = getattr(engine, "entry_side_id", None)
    if found is not None:
        try:
            return found(entry, lists.fmt_for(entry["kind"]), eng)
        except NotImplementedError:
            pass
    return engine.side_id(eng, lists.fmt_for(entry["kind"]), engine._triple(entry, eng))


def _bt_data(fmt, results_dir, *, current_engine=None, keep=None):
    """{(i, j, i_started): [i's wins, decided games]} over every saved result of fmt that today's
    engine would add to (engine.is_current True; None counts as not current), of the decklab kind,
    never a paired or experiment one, and not "not meaningful" (section 10.4). The players are
    the stored sides' side ids ("engine_id"); a mirror of one side id says nothing and is left out.
    current_engine supplies an already inspected identity for strictly read-only consumers,
    avoiding is_current()/today() and their setup/deployment/cache side effects. keep(result),
    when given, is False for a saved result to leave out (the rankings' viewer filter, E10-S30)."""
    if current_engine is not None and (not current_engine.get("complete") or
                                       current_engine.get("kind") != engine.KIND_DECKLAB):
        return {}
    data = {}
    with engine.held():
        for result in saved._stored(results_dir):
            if result.get("format") != fmt or result.get("kind") or engine.kind_of(result) != engine.KIND_DECKLAB:
                continue
            if keep is not None and not keep(result):
                continue
            ids = [side.get("engine_id") for side in result["sides"]]
            if not all(isinstance(i, str) for i in ids) or ids[0] == ids[1] or views._not_meaningful(result):
                continue
            try:
                current = (engine.is_current(result) if current_engine is None else
                           engine.stored_key(result, current_engine) == result["key"])
                if current is not True:
                    continue
            except Exception:
                continue
            for g in runtime._games(result):
                if g.get("w") is None or g.get("first") not in (0, 1):
                    continue
                cell = data.setdefault((ids[0], ids[1], g["first"] == 0), [0, 0])
                cell[0] += g["w"] == 0
                cell[1] += 1
    return data


def _rating(entry, field, rows, results_dir, notes, *, keep=None):
    """(rating or None, {opponent key: (pred, residual)}) of section 10.4's Bradley-Terry fit."""
    fmt = lists.fmt_for(entry["kind"])
    try:
        eng = engine.today(engine.KIND_DECKLAB)
        player = _side_id(entry, eng)
        ids = {e["card_sha"] + "|" + e["id"] + "|" + e["version"]: _side_id(e, eng) for e in field}
        data = _bt_data(fmt, results_dir, **({"keep": keep} if keep is not None else {}))
        if keep is not None:
            allowed = {player, *ids.values()}
            data = {key: value for key, value in data.items() if key[0] in allowed and key[1] in allowed}
        component = seqstats.bt_component(data, player)
        if len(component) < 2:
            notes.append("Not rated: no games link this list to the field yet.")
            return None, {}
        fitted = {k: v for k, v in data.items() if k[0] in component and k[1] in component}
        fit = seqstats.bt_fit(fitted)
        field_ids = sorted({i for i in ids.values() if i in component})
        rating = seqstats.bt_rating(fit, player, field_ids) if field_ids else None
        per = {}
        observed = {}
        for row in rows:
            opp = ids.get(row["opponent"]["card_sha"] + "|" + row["opponent"]["id"] + "|" + row["opponent"]["version"])
            row["side_id"] = opp
            if opp in component and opp != player:
                per[row["key"]] = [seqstats.bt_predict(fit, player, opp), None]
                if row["numbers"] and row["numbers"].get("pi") is not None and row["numbers"].get("se") is not None:
                    observed[opp] = (row["numbers"]["pi"], row["numbers"]["se"])
        if observed:
            flags = {f["opponent"]: f for f in seqstats.residual_flags(fitted, fit, player, observed)}
            for row in rows:
                if row.get("side_id") in flags and row["key"] in per:
                    found = flags[row["side_id"]]
                    per[row["key"]][1] = {k: found.get(k) for k in ("r", "z", "p", "flag")}
        # A not-meaningful opponent is left out of the fit on purpose: its row says why.
        unlinked = [row["opponent"]["title"] for row in rows
                    if row.get("side_id") not in component and not row["not_meaningful"]]
        if unlinked:
            notes.append("Not rated against " + ", ".join(unlinked) + ": no games link them.")
        if rating is None:
            return None, per
        out = {k: rating.get(k) for k in ("value", "low", "high", "rank", "rank_low", "rank_high", "of", "h_points")}
        out.update(connected=len(component), dispersion=fit.get("phi"))
        return out, per
    except NotImplementedError:
        notes.append("The rating isn't worked out yet (the statistics part isn't built).")
        return None, {}
    except Exception as e:
        common._log(f"The field rating of {entry['title']} can't be worked out:\n{traceback.format_exc()}")
        notes.append(f"The rating can't be worked out ({type(e).__name__}).")
        return None, {}


def _r(x):
    return None if x is None else round(x, 4)


def _rows(entry, opps, results_dir, keep):
    """view()'s row of each opponent: {"opponent", "key", "n", "numbers" (seqstats.field_row's) or None, "lead",
    "not_meaningful", "problem", "updated" (when its saved games were last added to, or None)}."""
    rows = []
    for o in opps:
        problem = None
        try:
            pair = _pair_state(entry, o, results_dir, keep=keep)
        except ForgeError as e:
            pair, problem = {"key": None, "n": 0, "pi": None, "meaningful": True, "result": None}, str(e)
        rows.append(_row(entry, o, pair, problem))
    return rows


def _row(entry, o, pair, problem=None):
    """_rows' row of opponent o from its pair (_numbers'), also for a saved result found another way."""
    result, games = pair["result"], runtime._games(pair["result"])
    numbers = lead = None
    p = views._perspective(result, entry["card_sha"]) if result is not None else 0
    if games:
        rates = views._winrate(games, p)
        lead = views._lead(games, p, rates["winrate"], views._comparison(games, p))
        try:
            numbers = seqstats.field_row(games, p)
        except NotImplementedError:
            w = rates["winrate"]
            numbers = {"n": len(games), "value": w["value"] if w.get("balanced") else None,
                       "low": w["low"] if w.get("balanced") else None,
                       "high": w["high"] if w.get("balanced") else None, "pi": None, "se": None, "d": None}
    return {"opponent": o, "key": pair["key"], "n": pair["n"], "numbers": numbers, "lead": lead,
            "stalled_all": views.reliability.stalled(games, p),
            # E3-S51: the round counts of games won and lost, which the gauntlet's groups pool.
            "turns": views.turns(games, p),
            "not_meaningful": not pair["meaningful"], "problem": problem,
            "updated": result.get("updated") if games else None}


def _average(rows):
    """The equal-weight field average over rows (_rows) with games that mean something: {"value", "low", "high",
    "counted", "of", "partial"}, or None."""
    counted = [r["numbers"] for r in rows if r["numbers"] and not r["not_meaningful"]]
    try:
        average = seqstats.field_average(counted, of=sum(1 for r in rows if not r["not_meaningful"]))
    except NotImplementedError:
        average = None
    return None if average is None else {k: average.get(k) for k in ("value", "low", "high", "counted", "of", "partial")}


def view(entry, results_dir=None, *, space="home", public=None, visible=None, keep=None, product_notes=True):
    """entry against the field of its format (sections 10.4 and 15): {"deck": {"id", "version",
    "title", "card_sha"}, "format", "opponents": [{"id", "version", "title", "kind", "card_sha",
    "key", "games", "rate" {value, low, high} or None, "lead" (views._lead from entry's side) or
    None, "pred" (the rating's prediction) or None, "residual" {r, z, p, flag} or None,
    "not_meaningful", "problem"}] sorted by win rate (those without games last), "average"
    {value, low, high, counted, of, partial} or None (the equal-weight field average over the
    meaningful opponents with games on the play and on the draw), "rating" {value, low, high,
    rank, rank_low, rank_high, of, h_points, connected, dispersion, manual_excluded} or None, "coverage"
    {"with_floor", "of"}, "last_run" (last_note), "notes" (sentences: lists left out of the
    field, opponents the rating can't reach, ...), "run_refused" (why no field run may start now,
    naming nobody, or None)}. It never plays a game."""
    fmt = lists.fmt_for(entry["kind"])
    refused = []
    field, notes = _field(fmt, space=space, public=public, visible=visible,
                          product_notes=product_notes, refused=refused)
    rows = _rows(entry, _opponents(entry, None, field), results_dir, keep)
    average = _average(rows)
    rating, per = _rating(entry, field, rows, results_dir, notes, keep=keep) if rows else (None, {})
    if isinstance(rating, dict):
        rating = {**rating, "manual_excluded": None}
    opponents_out = []
    for row in rows:
        o, numbers = row["opponent"], row["numbers"]
        pred, residual = per.get(row["key"], (None, None))
        rate = None
        if numbers and numbers.get("value") is not None:
            rate = {"value": _r(numbers["value"]), "low": _r(numbers.get("low")), "high": _r(numbers.get("high"))}
        opponents_out.append({"id": o["id"], "version": o["version"], "title": o["title"],
                              "kind": views.page_kind(o["id"]), "card_sha": o["card_sha"], "key": row["key"],
                              "games": row["n"], "rate": rate, "lead": row["lead"], "pred": _r(pred),
                              "residual": residual, "not_meaningful": row["not_meaningful"],
                              **({"stalled": row["stalled_all"]} if row.get("stalled_all", {}).get("caution") else {}),
                              "problem": row["problem"]})
    opponents_out.sort(key=lambda o: (o["rate"] is None, -(o["rate"] or {}).get("value", 0) if o["rate"] else 0,
                                      o["title"].casefold()))
    return {"deck": {"id": entry["id"], "version": entry["version"], "title": entry["title"],
                     "card_sha": entry["card_sha"]},
            "format": fmt, "opponents": opponents_out, "average": average, "rating": rating,
            "coverage": {"with_floor": sum(1 for r in rows if r["n"] >= seqstats.FIELD_FLOOR), "of": len(rows)},
            "last_run": last_note(entry, results_dir, space=space, visible=visible, keep=keep), "notes": notes,
            "run_refused": refused[0] if refused else None}


def averages(fmt, results_dir=None, *, space="home", public=None, visible=None, keep=None, product_notes=True):
    """Every list of fmt's field against the rest of it, for the library's Forge line (E11-S30 slice 8):
    {deck id: {"version", "card_sha", "average" (as view's) or None, "games", "tested" (the newest saved game's
    "updated", or None)}}, worked out from one field as view() works out each list's, without the rating, the
    opponents' rows or the notes. The options are view()'s. It never plays a game."""
    field, _notes = _field(fmt, space=space, public=public, visible=visible, product_notes=product_notes)
    out = {}
    for entry in field:
        rows = _rows(entry, _opponents(entry, None, field), results_dir, keep)
        dates = [r["updated"] for r in rows if r["updated"]]
        out[entry["id"]] = {"version": entry["version"], "card_sha": entry["card_sha"], "average": _average(rows),
                            "games": sum(r["n"] for r in rows), "tested": max(dates) if dates else None}
    return out
