"""Fewest named-card cuts for the existing counted bracket floor, with bounded exact search.

This changes no list and judges no intent, timing, power, commander eligibility or deck size.
Deleting a named card means deleting all its copies. Game Changer choices remain choices.
"""
from collections import Counter

from .constants import (
    CLASH_MAX_GAME_CHANGERS, HIGH_POWER_MAX_FAST_MANA, HIGH_POWER_MAX_GAME_CHANGERS,
    LOW_BRACKET_MAX_EXTRA_TURNS)

NODE_BUDGET = 25_000
PLAN_LIMIT = 12


def _names(rows):
    if not isinstance(rows, list):
        raise ValueError
    names = set()
    for row in rows:
        name = row.get("name") if isinstance(row, dict) else row
        if not isinstance(name, str) or not name:
            raise ValueError
        names.add(name)
    return frozenset(names)


def fixes(bracket, target, *, node_budget=NODE_BUDGET, plan_limit=PLAN_LIMIT):
    from .commander import min_bracket

    unavailable = {"checked": False, "target": target, "reason": "The fewest cuts can't be worked out from the available card, tag and two-card combo data."}
    if type(target) is not int or not 1 <= target <= 5 or not isinstance(bracket, dict):
        return unavailable
    try:
        gc = _names(bracket["game_changers"])
        fast_mana = _names(bracket.get("fast_mana_game_changers", []))
        if not fast_mana <= gc:
            return unavailable
        mld = _names(bracket["mass_land_denial"])
        turns = _names(bracket["extra_turns"])
        combos = bracket["combos"]
        if bracket.get("unknown_cards") != [] or not isinstance(combos, dict) or combos.get("checked") is not True or not isinstance(combos.get("matches"), list):
            return unavailable
        matches = []
        for match in combos["matches"]:
            if not isinstance(match, dict) or type(match.get("floor")) is not int or match["floor"] not in (1, 4, 5):
                return unavailable
            names = _names(match["names"])
            if not 1 <= len(names) <= 2:
                return unavailable
            matches.append((names, match["floor"]))
    except (KeyError, ValueError, TypeError):
        return unavailable

    def minimum(cuts):
        standing = [floor for names, floor in matches if not names.intersection(cuts)]
        return min_bracket(len(gc - cuts), len(mld - cuts) + standing.count(5),
                           len(turns - cuts), standing.count(4), len(fast_mana - cuts))

    current = minimum(frozenset())
    mandatory = (
        (mld if target < 5 else frozenset())
        | (gc if target < 3 else frozenset())
        | (fast_mana if target < 4 else frozenset())
    )
    edges = frozenset(names for names, floor in matches if floor > target and not names.intersection(mandatory))
    mandatory |= frozenset(next(iter(edge)) for edge in edges if len(edge) == 1)
    edges = frozenset(edge for edge in edges if not edge.intersection(mandatory))
    gc_left = gc - mandatory
    fm_left = fast_mana - mandatory
    turns_left = turns - mandatory
    gc_needed = (max(0, len(gc_left) - CLASH_MAX_GAME_CHANGERS) if target == 3
                 else max(0, len(gc_left) - HIGH_POWER_MAX_GAME_CHANGERS) if target == 4 else 0)
    fm_needed = max(0, len(fm_left) - HIGH_POWER_MAX_FAST_MANA) if target == 4 else 0
    turns_needed = max(0, len(turns_left) - LOW_BRACKET_MAX_EXTRA_TURNS) if target <= 3 else 0
    overlap_all = turns_left & gc_left
    best, plans, seen, nodes = float("inf"), [], {}, 0
    limited = False

    def search(selected, remaining, overlap_from=""):
        nonlocal best, plans, nodes, limited
        nodes += 1
        if nodes > node_budget:
            limited = True
            return
        if limited:
            return
        need_gc = max(0, gc_needed - len(selected & gc_left))
        need_fm = max(0, fm_needed - len(selected & fm_left))
        need_turns = max(0, turns_needed - len(selected & turns_left))
        overlap = overlap_all - selected
        gc_or_fm = max(need_gc, need_fm)
        cap_lb = max(gc_or_fm, need_turns, gc_or_fm + need_turns - len(overlap))
        # A disjoint edge matching is a lower bound on further cards needed.
        used, matching = set(), 0
        for edge in sorted(remaining, key=lambda edge: tuple(sorted(edge))):
            if not used.intersection(edge):
                used.update(edge)
                matching += 1
        degree = Counter(name for edge in remaining for name in edge)
        clique = []
        for name in sorted(degree, key=lambda name: (-degree[name], name)):
            if all(frozenset({name, other}) in remaining for other in clique):
                clique.append(name)
        lower = len(selected) + max(cap_lb, matching, len(clique) - 1)
        if lower > best or lower == best and len(plans) >= plan_limit:
            return
        state = (remaining, len(selected & gc_left), len(selected & fm_left),
                 len(selected & turns_left), selected & overlap_all)
        if seen.get(state, float("inf")) < len(selected):
            return
        if len(seen) < 5000:
            seen[state] = len(selected)
        if not remaining:
            if need_turns > 0 and gc_or_fm > 0 and overlap:
                for name in sorted(overlap):
                    if name > overlap_from:
                        search(selected | frozenset({name}), remaining, name)
                return
            choices = []
            extra_gc = max(0, need_gc - need_fm)
            if need_fm:
                choices.append({
                    "kind": "fast_mana",
                    "label": "Permanent Fast Mana Game Changers",
                    "count": need_fm,
                    "names": sorted(fm_left - selected),
                })
            if extra_gc:
                pool = (gc_left - fm_left - selected) if need_fm else (gc_left - selected)
                choices.append({
                    "kind": "game_changer",
                    "label": "other Game Changers" if need_fm else "Game Changers",
                    "count": extra_gc,
                    "names": sorted(pool),
                })
            if need_turns:
                choices.append({
                    "kind": "extra_turn",
                    "label": "extra-turn cards",
                    "count": need_turns,
                    "names": sorted(turns_left - selected),
                })
            cost = len(selected) + sum(c["count"] for c in choices)
            if cost > best:
                return
            if cost < best:
                best, plans = cost, []
            fixed = mandatory | selected
            example = fixed | frozenset(name for c in choices for name in c["names"][:c["count"]])
            plan = {"fixed": sorted(fixed), "choices": choices,
                    "choose": choices[0] if len(choices) == 1 else None,
                    "example": sorted(example), "after_minimum": minimum(example)}
            if plan not in plans and len(plans) < plan_limit:
                plans.append(plan)
            return
        edge = max(remaining, key=lambda edge: (sum(degree[name] for name in edge), tuple(sorted(edge))))
        for name in sorted(edge, key=lambda name: (-degree[name], name)):
            search(selected | frozenset({name}), frozenset(edge for edge in remaining if name not in edge))

    search(frozenset(), edges)
    if limited:
        return {"checked": False, "target": target, "reason": "Too many overlapping combo choices to prove the fewest cuts in this preview. Review the named cards and combos below."}
    return {"checked": True, "target": target, "current_minimum": current, "cuts": len(mandatory) + int(best),
            "plans": plans, "examples_only": True,
            "note": "These are cuts from the counts used by the minimum, not a claim about the deck's bracket. Replace the cut cards, then check the whole list again. Changing a commander also needs colour-identity and eligibility checks."}
