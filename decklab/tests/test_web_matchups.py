"""Web matchups tests; shared fixtures remain in test_web."""
import unittest
import json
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
        m = {"ai": ai, "results": []}
        line, parts = _run_page([
            f"earlierEngineLine({json.dumps(m)})",
            f"aiLimitsParts({json.dumps(ai)}, 'Gisa', {{ deckPage: true, otherSaid: true, "
            f"earlier: earlierFlags({json.dumps(m)}) }}).map((n) => n.textContent).join('|')"])
        self.assertEqual(line, "This list's 34,800 games were all played with an earlier version of Forge's engine, "
                               "so the checks below wait for games with today's.")
        self.assertIn("Earlier games: commander never cast", parts)
        self.assertNotIn("Nothing held back", parts)                         # never an all-clear under that
        self.assertNotIn("34,800", parts)                                    # said once, in the line above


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


if __name__ == "__main__":
    unittest.main()
