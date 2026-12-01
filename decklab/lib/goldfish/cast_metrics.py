"""Integer commander-timing and spell colour-wait counters."""


def counts(model, turns):
    n = len(model["cards"])
    commanders = list(dict.fromkeys(model["commanders"]))
    return {"commander_first": [[0] * (turns + 1) for _ in commanders], "commander_never": [0] * len(commanders),
            "spell_seen": [0] * n, "spell_held": [0] * n, "spell_enough": [0] * n,
            "spell_blocked": [0] * n, "spell_wait_games": [0] * n}


class Game:
    def __init__(self, engine, tallies):
        self.engine, self.tallies = engine, tallies
        self.commanders = list(dict.fromkeys(engine.commanders))
        self.first = {}
        self.seen, self.waited = set(), set()

    def observe_hand(self, hand, available, affordable, casts=()):
        cast_names = {card for card, _option in casts}
        for cid in {card for card in hand if self.engine.SPELL[card]}:
            self.seen.add(cid)
            self.tallies["spell_held"][cid] += 1
            if self.engine.MINPAID[cid] <= available:
                self.tallies["spell_enough"][cid] += 1
                if cid not in cast_names and not affordable(cid):
                    self.tallies["spell_blocked"][cid] += 1
                    self.waited.add(cid)

    def finish(self):
        for index, cid in enumerate(self.commanders):
            if cid in self.first:
                self.tallies["commander_first"][index][self.first[cid]] += 1
            else:
                self.tallies["commander_never"][index] += 1
        for cid in self.seen:
            self.tallies["spell_seen"][cid] += 1
        for cid in self.waited:
            self.tallies["spell_wait_games"][cid] += 1


def summary(tallies, model, turns, games, share):
    commanders = []
    for index, cid in enumerate(dict.fromkeys(model["commanders"])):
        first = tallies["commander_first"][index]
        cast = games - tallies["commander_never"][index]
        commanders.append({"name": model["cards"][cid]["name"], "by_turn": [
            {"turn": turn, "chance": share(sum(first[1:turn + 1]), games)} for turn in range(1, turns + 1)],
            "average_turn": round(sum(turn * count for turn, count in enumerate(first)) / cast, 2) if cast else None,
            "never": share(tallies["commander_never"][index], games)})
    castability = []
    for cid, card in enumerate(model["cards"]):
        if card["kind"] not in ("spell", "mdfc") or not card["options"]:
            continue
        seen, waited = tallies["spell_seen"][cid], tallies["spell_wait_games"][cid]
        blocked, enough = tallies["spell_blocked"][cid], tallies["spell_enough"][cid]
        castability.append({"name": card["name"], "games_seen": seen, "held_turns": tallies["spell_held"][cid],
                            "enough_mana_turns": enough, "blocked_turns": blocked, "games_waited": waited,
                            "blocked_share": share(blocked, enough), "average_wait": round(blocked / waited, 2) if waited else None})
    castability.sort(key=lambda row: (-(row["blocked_share"] or 0), -row["blocked_turns"], row["name"]))
    return {"commanders": commanders, "castability": castability}
