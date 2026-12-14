"""Web matchups tests; shared fixtures remain in test_web."""
import unittest
import json
import random
import re
from decklab.tests.test_web import (
    MATCHUP_SCRIPTS, NODE, _function, _run_page, _scripts,
    _text,
)


class AdaptivePlayTests(unittest.TestCase):
    """Wave 3's run modes on the matchup page (matchups.js; sim-wave3-contract.md section 9.4): the
    "What do you want to know?" radios with the server's rough times, Play sending the mode, the live
    box's plan, dashed live range and the link to a field run or a test that plays the matchup, and
    the adaptive run's sentence in "How these games were played"."""


    @unittest.skipUnless(NODE, "needs Node.js")
    def test_the_plain_verdict(self):
        # The result page leads with a verdict anyone can read (MU-04), from the lead and the win rate.
        def call(value, verdict=None, side=None, muted=False):
            result = {"winrate": {"value": value}, "not_meaningful": muted,
                      "lead": {"verdict": verdict, "side": side} if verdict else None}
            return f"JSON.stringify(plainVerdict({json.dumps(result)}, ['Angels', 'Rabbits']))"
        found = [json.loads(x) for x in _run_page([
            call(0.918, "ahead", 0), call(0.13, "ahead", 1), call(0.66, "ahead", 0), call(0.53, "slightly_ahead", 0),
            call(0.5, "about_even"), call(0.6, "not_settled"), call(0.9, "ahead", 0, muted=True), call(0.97),
            call(0.48)])]
        self.assertEqual([f["text"] for f in found], [
            "Angels is a big favourite: wins about 9 in 10",
            "Rabbits is a big favourite: wins about 9 in 10",
            "Angels is the favourite: wins about 7 in 10",
            "Angels has a slight edge: wins a little over half the games",
            "These two are about even: each wins about half the games",
            "Too close to call so far: Angels has won 60% of the games",
            "These games don't say anything about the real decks",
            "Angels is a big favourite: wins nearly every game",
            "These two are about even: each wins about half the games"])
        self.assertEqual([f["kind"] for f in found], ["win", "loss", "win", "win", "even", "open", "none", "win", "even"])


    @unittest.skipUnless(NODE, "needs Node.js")
    def test_saved_duel_links_to_each_decks_analysis(self):
        side = {"id": "casual/a", "title": "A", "version": "target"}
        data = {"sides": [side, dict(side, id="casual/b", title="B")], "result": {}}
        links, = _run_page([f"actionsPart({json.dumps(data)}).children.map(link => link.getAttribute('href')).join('|')"])
        self.assertIn("#/deck?id=casual%2Fa&v=target&tab=analysis&part=matchups", links)
        self.assertIn("#/deck?id=casual%2Fb&v=target&tab=analysis&part=matchups", links)


    @unittest.skipUnless(NODE, "needs Node.js")
    def test_why_an_adaptive_run_stopped(self):
        titles = '["Gruul Ramp", "Izzet Prowess"]'
        base = {"games_after": 1600, "half_width": 0.028, "looks": []}
        cases = [
            (dict(base, outcome="ahead", decision="ahead"), {"verdict": "ahead", "side": 1},
             "This run stopped at a planned check after 1,600 games: Izzet Prowess is clearly ahead."),
            (dict(base, outcome="precise"), None,
             "This run stopped at a planned check after 1,600 games: the win rate is known to within ±2.8 points "
             "of win rate."),
            (dict(base, outcome="about_even", decision="about_even"), {"verdict": "about_even", "side": None},
             "This run stopped at a planned check after 1,600 games: the decks are about even (within 5 points of "
             "win rate)."),
            (dict(base, games_after=3200, outcome="not_settled"), {"verdict": "not_settled", "side": None},
             "This run stopped at a planned check after 3,200 games: it reached 3,200 games without a clear leader."),
            (dict(base, games_after=650, outcome="stopped", decision="not_settled_stopped",
                  range={"value": 0.55, "low": 0.49, "high": 0.62}), {"verdict": "not_settled", "side": None},
             "Stopped early after 650 games, between checks. A range that allows for stopping at any time: 49-62 %. "
             "Not settled."),
            (dict(base, games_after=650, outcome="stopped", decision="ahead", range=None), {"verdict": "ahead", "side": 0},
             "Stopped early after 650 games, between checks. Gruul Ramp is clearly ahead even so."),
        ]
        calls = [f"adaptiveWords({json.dumps(s)}, {json.dumps(lead)}, {titles})" for s, lead, _ in cases]
        calls.append('adaptiveDetails({"looks": [{"z": -3.41, "bound": 3.0}]})')
        self.assertEqual(_run_page(calls), [words for *_, words in cases] + ["z = 3.41; needed 3.00"])

    def test_the_live_box_follows_the_plan(self):
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertIn("adaptiveWords(r.adaptive_last, r.lead, sideTitles(data.sides))", _function(script, "howPart"))
        # Coordinator jobs (no sides) are handled inline by runningRow, linking to their page when visible.
        row = _function(script, "runningRow")
        self.assertIn("if (!run.sides)", row)
        self.assertIn("run.link", row)
        self.assertIn("progressBar(", row)
        # Live range bar dashed outline style stays in sim-ui.css for live range displays.
        self.assertIn(".range-bar.is-live .range-band {", _text("sim-ui.css"))
        # runProgress computes whole-result progress for the run-activity pill.
        prog = _function(script, "runProgress")
        self.assertIn("before + done", prog)
        self.assertIn("plan.max || 3200", prog)


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckMatchupTests(unittest.TestCase):
    """The deck page's results (DK-13): one row per opponent, best first, the rest folded under "Earlier results",
    and "Not played yet against" (never "No games yet" for an opponent with older results)."""

    def test_one_row_per_opponent(self):
        me = {"id": "casual/a", "version": "target", "title": "A", "current": True}
        def item(key, opp, title, value, current=True, engine=False):
            return {"key": key * 64, "format": "Constructed", "games": 400, "updated": "2026-10-04T10:00:00",
                    "winrate": {"value": value}, "engine": {"kind": "decklab", "current": engine},
                    "sides": [me, {"id": opp, "version": "target", "title": title, "current": current}]}
        m = {"results": [item("1", "casual/b", "B", 0.3, current=False), item("2", "casual/c", "C", 0.7),
                         item("3", "casual/b", "B", 0.6)]}
        text, = _run_page(["globalThis.fitWidth = () => {}; globalThis.mayStartRuns = () => true; "
                           f"deckResultParts({json.dumps(m)}, 'list')"])
        self.assertIn("vs C70%95% range unavailableFavourite · 400 games", text)
        self.assertIn("vs B60%95% range unavailableFavourite · 400 games", text)
        self.assertLess(text.index("vs C"), text.index("vs B60%"))       # best first
        self.assertIn("Earlier results (1)The opponent's list has changed since. vs B30%", text)
        # Each row's figure says whose win rate it is (its role="img" words), as "A won" did before slice 6.
        labels, = _run_page(["globalThis.fitWidth = () => {}; globalThis.mayStartRuns = () => true; "
                             "globalThis.walk = (n) => [n, ...(n.children || []).flatMap(walk)]; "
                             f"[deckResultParts({json.dumps(m)}, 'list')].flat(Infinity)"
                             ".filter(Boolean).flatMap(walk).filter((n) => (n.getAttribute && n.getAttribute('class')) === "
                             "'wr wr-inline wr-labelled-range').map((n) => n.getAttribute('aria-label')).join('|')"])
        self.assertIn("A's win rate 70 percent", labels)
        self.assertNotIn("Not played yet against", text)
        self.assertNotIn("No games yet", text)


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ReviewFixTests(unittest.TestCase):
    """The stage-2 review's fixes on the Matchups pages, run (_run_page): unusual results, which result
    stands for a pair, sorting, short names, the deck page's links and lines, and the play sheet's gate."""

    STUB = ("globalThis.mayStartRuns = () => true; globalThis.fitWidth = () => {}; "
            "globalThis.walk = (n) => [n, ...(n.children || []).flatMap(walk)]; ")

    @staticmethod
    def side(i, t, v="target", cur=True):
        return {"id": i, "version": v, "title": t, "current": cur}

    def result(self, key, a, b, value, *, engine=True, updated="2026-10-05T10:00:00", **more):
        return dict({"key": key * 64, "format": "Constructed", "sides": [a, b], "winrate": {"value": value},
                     "games": 400, "engine": {"kind": "decklab", "current": engine}, "updated": updated}, **more)


    def test_meaningless_results_sort_last_and_say_why(self):
        a, b, c = (self.side("commander/a", "A"), self.side("commander/b", "B"), self.side("commander/c", "C"))
        results = [dict(self.result("1", a, b, 0.89, not_meaningful=True), format="Commander"),
                   dict(self.result("2", a, c, 0.6), format="Commander")]
        listed, = _run_page([f"{self.STUB} deckResultParts({{results:{json.dumps(results)}}}, 'list')"])
        self.assertLess(listed.index("vs C"), listed.index("vs B"))
        self.assertIn("Not meaningful", listed)

    def test_the_deck_page_says_once_what_an_earlier_engine_played(self):
        ai = {"cannot_play": [], "commander_unplayable": False, "team_pump": None, "pilot": None, "unknown": [],
              "problem": None, "games": 0, "other_engine_games": 34800, "other_engine_commander_unplayable": True}
        m = {"ai": ai, "cards": {"games": 0, "of": 0, "old": 0, "bad": 0, "other_engine_games": 34800}, "results": []}
        line, parts, stats = _run_page([
            f"earlierEngineLine({json.dumps(m)})",
            f"aiLimitsParts({json.dumps(ai)}, 'Gisa', {{ deckPage: true, otherSaid: true, "
            f"earlier: earlierFlags({json.dumps(m)}) }}).map((n) => n.textContent).join('|')",
            f"String(deckCardStats({json.dumps(m)}, 'list', {{ otherSaid: true }}))"])
        self.assertEqual(line, "This list's 34,800 games were all played with an earlier version of Forge's engine, "
                               "so the checks below wait for games with today's.")
        self.assertIn("Earlier games: commander never cast", parts)
        self.assertNotIn("Nothing held back", parts)                         # never an all-clear under that
        self.assertNotIn("34,800", parts)                                    # said once, in the line above
        self.assertEqual(stats, "null")


@unittest.skipUnless(NODE, "Node.js isn't installed")
class RunsPillTests(unittest.TestCase):
    """The top bar's run activity (runs-pill.js; E11-S30 slice 6): one icon button while anything plays or waits,
    named for what it shows, nothing while nothing does; its details' words; and that it asks only the cheap
    ?running=1 answer, never while the page is hidden."""

    NAMES = ("core.js", *MATCHUP_SCRIPTS, "runs-pill.js")
    SETUP = ("Object.defineProperty(Node.prototype, 'style', { get() { return this._s || (this._s = {}); }, "
             "configurable: true }); "
             "Node.prototype.querySelector = function(sel) { const cls = sel.startsWith('.') ? sel.slice(1) : null; "
             "const walk = (n) => { for (const c of (n.children || [])) { if (!c || typeof c !== 'object') continue; "
             "if (cls && (c.getAttribute?.('class') || '').split(' ').includes(cls)) return c; const hit = walk(c); if (hit) return hit; } return null; }; "
             "return walk(this); }; "
             "globalThis.host = el('div'); document.getElementById = (id) => id === 'shell-status' ? host : null; "
             "state.profile = {id: 'matt', name: 'Matt'}; ''")

    RUN = {"key": "k", "status": "running", "link": "#/matchup?key=k", "done": 240, "total": 700, "mode": "assess",
           "eta_s": 370, "may_stop": True,
           "sides": [{"id": "casual/a", "version": "target", "title": "Gruul Ramp"},
                     {"id": "casual/b", "version": "owned", "title": "Izzet Otters"}],
           "plan": {"mode": "assess", "stage": 2, "planned": 1100, "games_before": 400, "max": 3200}}
    BENCHMARK = {"key": "f", "status": "queued", "title": "Benchmark of Gruul Ramp", "done": 0, "total": 2000,
             "link": "#/deck", "sides": None, "ahead": 0, "may_stop": False}

    def test_the_activity_icon(self):
        # One compact pill button in the top bar while anything plays or waits, nothing while idle.
        label = ("(() => { const b = host.children[0]; return b ? [b.tag, b.getAttribute('class'), b.getAttribute('aria-label'), "
                 "b.getAttribute('aria-expanded'), b.textContent].join(' | ') : 'none'; })()")
        one, two, waiting, idle, hidden = _run_page([
            self.SETUP,
            f"(noteRuns({json.dumps([self.RUN])}), {label})",
            f"(noteRuns({json.dumps([self.RUN, self.BENCHMARK])}), {label})",
            f"(noteRuns({json.dumps([self.BENCHMARK])}), {label})",
            f"(noteRuns([]), {label} + ' ' + host.hidden)",
            "(() => { const asked = []; globalThis.api = (url) => { asked.push(url); return new Promise(() => {}); }; "
            "document.visibilityState = 'hidden'; askRunsPill(); document.visibilityState = 'visible'; askRunsPill(); "
            "return asked.join(','); })()"], self.NAMES)[1:]
        self.assertEqual(one, "button | run-activity | Forge is playing: show progress | false | 1 run")
        self.assertEqual(two, "button | run-activity | Forge is playing: show progress | false | 2 runs")
        self.assertEqual(waiting, "button | run-activity is-waiting | A Forge run is waiting: show progress | false | 1 run")
        self.assertEqual(idle, "none true")
        self.assertEqual(hidden, "/api/matchups?running=1")

    def test_the_details(self):
        # Each run playing (its status line, "game N of M" and about how long is left, a progress ring, its page and
        # Stop when the server lets this viewer stop it) and a link for each visible queued run.
        walk = "globalThis.walk = (n) => [n, ...(n.children || []).flatMap(walk)]; "
        parts = f"runDetailsParts({json.dumps([self.RUN, self.BENCHMARK])})"
        text, ring, stops, links = _run_page([
            self.SETUP, parts,
            f"(() => {{ {walk} const r = [{parts}].flat(Infinity).filter(Boolean).flatMap(walk).find((n) => n.getAttribute && "
            "n.getAttribute('role') === 'progressbar'); return [r.getAttribute('aria-valuenow'), r.getAttribute('aria-label')].join(' | '); })()",
            f"(() => {{ {walk} return [{parts}].flat(Infinity).filter(Boolean).flatMap(walk).filter((n) => n.tag === 'button')"
            ".map((n) => n.getAttribute('aria-label')).join(' | '); })()",
            f"(() => {{ {walk} return [{parts}].flat(Infinity).filter(Boolean).flatMap(walk).filter((n) => n.tag === 'a')"
            ".map((n) => n.getAttribute('href')).join(' '); })()"], self.NAMES)[1:]
        self.assertIn("Forge playing: Gruul Ramp vs Izzet Otters (alternative list)game 640 of ~1,100 · about 6 min left", text)
        self.assertIn("WaitingBenchmark of Gruul Rampnext", text)
        self.assertEqual(ring, "58 | Games played: 640 of ~1,100")
        self.assertEqual(stops, "Stop the Forge run: Gruul Ramp vs Izzet Otters (alternative list)")
        self.assertEqual(links, "#/matchup?key=k #/deck")
        # Alone, its Stop is just "Stop the Forge run"; before a tenth of it has played there's no time left yet.
        alone, early = _run_page([
            self.SETUP,
            f"(() => {{ {walk} return [runDetailsParts({json.dumps([self.RUN])})].flat(Infinity).filter(Boolean).flatMap(walk)"
            ".filter((n) => n.tag === 'button').map((n) => n.getAttribute('aria-label')).join(); })()",
            f"runDetailsParts({json.dumps([dict(self.RUN, done=10, plan=None, total=700)])})"], self.NAMES)[1:]
        self.assertEqual(alone, "Stop the Forge run")
        self.assertIn("game 10 of 700Open it", early)
        self.assertEqual([runLeft for runLeft in _run_page(
            ["runLeftWords(20)", "runLeftWords(370)", "runLeftWords(4800)", "runLeftWords(7200)"], self.NAMES)],
            ["under a minute", "6 min", "1 h 20 min", "2 h"])


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PageScriptTests(unittest.TestCase):
    """The page's per-card words, run (_run_page): what a reader sees, not only what the source says."""

    SENTENCE = re.compile(r"Won (\d+\.\d)% when drawn, (\d+\.\d)% when not: ([+−]?)(\d+\.\d) points "
                          r"\((.+) to (.+)\)\. (Won more when drawn|Won less when drawn|No clear difference)\.")

    @staticmethod
    def split_call(yes, no, diff, verdict="unclear", land=False, judged=True, games=400, drawn=200):
        """winSplitWords for a card drawn in drawn of games, with these win rates, difference and range."""
        row = {"land": land, "judged": judged, "verdict": verdict, "diff": diff}
        stats = {"games": games, "min_split": 30}
        yes_rate = None if yes is None else {"value": yes, "games": drawn}
        no_rate = None if no is None else {"value": no, "games": games - drawn}
        return f"winSplitWords({json.dumps(row)}, {json.dumps(stats)}, 'drawn', {json.dumps(yes_rate)}, " \
               f"{json.dumps(no_rate)}, {drawn})"

    def test_the_difference_is_the_difference_of_the_rates_shown(self):
        # Rates shown to whole percents beside an unrounded difference contradicted each other ("Won 44%
        # when drawn, 44% when not: −1 point"). Both rates now have one decimal and the difference is theirs;
        # the range is still the server's.
        diff = {"value": -0.0063, "low": -0.08, "high": 0.06}
        self.assertEqual(_run_page([self.split_call(0.4449, 0.4512, diff)]),
                         ["Won 44.5% when drawn, 45.1% when not: −0.6 points (−8 to +6). No clear difference."])
        rng = random.Random(8)
        cases = [(0.4449, 0.4512), (0.5444, 0.5716), (0.4445, 0.4515), (0.45, 0.45), (1.0, 0.0), (0.0, 0.9996)]
        cases += [(round(rng.random(), 4), round(rng.random(), 4)) for _ in range(300)]
        calls = [self.split_call(yes, no, {"value": round(yes - no, 4), "low": -0.2, "high": 0.2})
                 for yes, no in cases]
        for (yes, no), words in zip(cases, _run_page(calls), strict=True):
            with self.subTest(yes=yes, no=no):
                found = self.SENTENCE.fullmatch(words)
                self.assertIsNotNone(found, words)
                shown_yes, shown_no, sign, size = found.group(1), found.group(2), found.group(3), found.group(4)
                tenths = round(float(shown_yes) * 10) - round(float(shown_no) * 10)
                self.assertEqual((-1 if sign == "−" else 1) * round(float(size) * 10), tenths, words)
                self.assertEqual(sign, "+" if tenths > 0 else "−" if tenths < 0 else "", words)
                # Each rate is the server's to within half a tenth of a point.
                self.assertLessEqual(abs(float(shown_yes) - 100 * yes), 0.05 + 1e-9, words)
                self.assertLessEqual(abs(float(shown_no) - 100 * no), 0.05 + 1e-9, words)
                self.assertEqual(found.group(5, 6), ("−20", "+20"))
        # A verdict still comes in words, from the server's verdict.
        more = self.split_call(0.6109, 0.1778, {"value": 0.4331, "low": 0.3, "high": 0.52}, verdict="more")
        self.assertTrue(_run_page([more])[0].endswith("+43.3 points (+30 to +52). Won more when drawn."))

    def test_a_land_gets_its_win_rates_and_no_verdict(self):
        # Games without a copy of a land were mostly short of lands, or of its colour: a land's row gives its
        # two win rates and says it gets no verdict, not "Not enough games to tell" or a difference in points
        # (even from a server that judged it).
        diff = {"value": 0.4331, "low": 0.3, "high": 0.52}
        plains = self.split_call(0.6109, 0.1778, diff, verdict=None, land=True, judged=False, games=1600, drawn=1555)
        judged = self.split_call(0.6109, 0.1778, diff, verdict="more", land=True, games=1600, drawn=1555)
        every = self.split_call(0.6, None, None, verdict=None, land=True, judged=False, games=100, drawn=100)
        few = self.split_call(0.6, 0.5, diff, verdict=None, land=True, judged=False, games=40, drawn=30)
        one = self.split_call(0.6, 0.0, diff, verdict=None, land=True, judged=False, games=101, drawn=100)
        self.assertEqual(_run_page([plains, judged, every, few, one]), [
            "Won 61.1% of the 1,555 games it was drawn in, 17.8% of the 45 games without a copy. No verdict for "
            "a land.",
            "Won 61.1% of the 1,555 games it was drawn in, 17.8% of the 45 games without a copy. No verdict for "
            "a land.",
            "Drawn in every one of the 100 games, which the deck won 60.0% of. No verdict for a land.",
            "Won 60.0% of the 30 games it was drawn in, 50.0% of the 10 games without a copy. No verdict for a land.",
            "Won 60.0% of the 100 games it was drawn in, 0.0% of the 1 game without a copy. No verdict for a land."])
        # The key says once why, folded inside a collapsed disclosure; a spell's row is as before.
        key, tag, summary = _run_page([
            "cardStatsKey(false)",
            "cardStatsKey(false).tag",
            "cardStatsKey(false).children[0].textContent",
        ])
        self.assertEqual(tag, "details")
        self.assertEqual(summary, "What these columns mean")
        self.assertEqual(key.count("No win-rate verdict"), 1)
        self.assertIn("games short of lands, or of its colour", key)
        spell = self.split_call(0.6, 0.5, None, verdict=None, judged=False, games=40, drawn=30)
        self.assertTrue(_run_page([spell])[0].startswith("Not enough games to tell a win-rate difference yet"))

    def test_games_an_earlier_card_log_kept_are_said_to_be_so(self):
        # Batches whose card record is an earlier version's (cardstats' "old": version 1 counted a cast Forge's
        # AI couldn't finish as a cast) were played with the card log (their runs say "Card log on."), so the
        # page never says they were played without it: it says an earlier card log kept them, apart from the
        # games really played without one.
        def stats(games=0, bad=0, old=0, of=0, matchups=0, **more):
            return json.dumps(dict({"games": games, "bad": bad, "old": old, "of": of, "matchups": matchups,
                                    "enough": games >= 100, "min_games": 100, "min_split": 30, "rows": [],
                                    "commander": []}, **more))

        earlier = "logged by an earlier version of the card log, which counted casts differently"
        only, deck, one, also_bad, mixed, single, before = _run_page([
            f"cardStatsCoverage({stats(old=400, of=400)})",
            f"cardStatsCoverage({stats(old=400, of=400)}, true)",
            f"cardStatsCoverage({stats(old=1, of=1)})",
            f"cardStatsCoverage({stats(bad=2, old=400, of=502)})",
            f"cardStatsCoverage({stats(games=200, bad=2, old=400, of=802, matchups=2)}, true)",
            f"cardStatsCoverage({stats(games=200, old=1, of=201)})",
            # An older server's stats have no "old": as before.
            "cardStatsCoverage({games: 100, bad: 0, of: 300, enough: true})",
        ])
        self.assertEqual(only, f"No per-card numbers yet.The 400 games were {earlier}.")
        self.assertEqual(deck, f"No per-card numbers yet.This list's 400 games were {earlier}.")
        self.assertEqual(one, f"No per-card numbers yet.The 1 game was {earlier}.")
        self.assertEqual(also_bad, f"No per-card numbers yet.400 of the 502 games were {earlier}, and the card log was "
                                   "kept for 2 more games, but each game's log failed its checks (which make sure "
                                   "every card move adds up).")
        self.assertEqual(mixed, "From 200 of this list's 802 games, across 2 matchups: 200 were played without "
                                f"the card log (before Deck Lab kept one, or while it was off); 400 were {earlier}, "
                                "so they're left out; 2 games' card logs failed their checks (which make sure "
                                "every card move adds up), so they're left out.")
        self.assertEqual(single, f"From 200 of the 201 games: 1 was {earlier}, so it's left out.")
        self.assertEqual(before, "From 100 of the 300 games: 200 were played without the card log (before Deck Lab "
                                 "kept one, or while it was off).")
        for words in (only, deck, one, also_bad, single):
            self.assertNotIn("without the card log", words)
        # The deck page: stats with only older games explain them (not "None of this list's saved games was
        # played with the card log", which is for no card record at all); the matchup page's casts table does
        # too. A matchup with no casts shows the per-card part with the same line.
        result = {"games": 400, "cards": [json.loads(stats(old=400, of=400))] * 2,
                  "casts": [[{"name": "Shock", "qty": 4, "casts": 300, "games": 250}], []]}
        sides = [{"title": "Red"}, {"title": "Green"}]
        no_casts = dict(result, casts=[[], []])
        current = {"results": [{"sides": [{"current": True}]}]}
        # deck.js's cardLink (the card names open the viewer), which these Node runs don't load.
        stub = "globalThis.cardLink = (entry) => el('span', {}, entry.name); "
        page, none, casts, alone = _run_page([
            f"deckCardStats({json.dumps(dict(current, cards=json.loads(stats(old=400, of=400))))}, 'list')",
            f"deckCardStats({json.dumps(dict(current, cards=None))}, 'list')",
            f"{stub}castsPart({json.dumps(result)}, {json.dumps(sides)})",
            f"castsPart({json.dumps(no_casts)}, {json.dumps(sides)})",
        ])
        self.assertEqual(page, f"How its cards playedNo per-card numbers yet.This list's 400 games were {earlier}.")
        self.assertIn("None of this list's saved games was played with the card log", none)
        self.assertIn("What each deck cast", casts)
        self.assertIn(f"The 400 games were {earlier}", casts)
        self.assertIn("Shock", casts)
        self.assertEqual(alone, f"How each deck's cards playedNo per-card numbers yet.The 400 games were {earlier}.")

    def test_the_deck_pages_lead_never_lists_a_land(self):
        # "Clear win-rate differences" lists judged rows, and a land never is: Plains "+43 points" read as
        # "add more Plains". Even a land a server judged is left out.
        def row(name, land, verdict, value):
            return {"name": name, "qty": 4, "land": land, "drawn_games": 300, "copies_drawn": 400, "cast": 300,
                    "other_casts": 0, "stuck": 10, "stuck_share": 0.025, "judged": verdict is not None,
                    "verdict": verdict, "wr_drawn": {"value": 0.5 + value / 2}, "wr_not": {"value": 0.5 - value / 2},
                    "diff": {"value": value, "low": value - 0.1, "high": value + 0.1}}
        both = {"games": 400, "min_split": 30, "commander": [],
                "rows": [row("Shock", False, "more", 0.15), row("Plains", True, "more", 0.43),
                         row("Forest", True, None, 0.26)]}
        lands_only = dict(both, rows=both["rows"][1:])
        stub = "globalThis.cardLink = (entry) => el('span', {}, entry.name); "
        lead, alone = _run_page([f"{stub}standOutParts({json.dumps(both)})",
                                 f"standOutParts({json.dumps(lands_only)})"])
        self.assertIn("Clear win-rate differences", lead)
        self.assertIn("Shock+15.0 points (+5 to +25)", lead)       # as its row in the table says it
        self.assertNotIn("Plains+", lead)
        self.assertNotIn("Forest+", lead)
        self.assertNotIn("Clear win-rate differences", alone)
        self.assertIn("Win-rate differences: too few games to tell yet", alone)


if __name__ == "__main__":
    unittest.main()
