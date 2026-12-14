"""Source checks of the matchup screens and their per-card numbers (Milestones 5 and 8).

These read the matchup scripts' and stylesheets' source only: no network, no server,
no Node. The shared helpers (_scripts, _styles, _function, ...) stay in test_web.
"""
import re
import unittest

from decklab.tests.test_web import MATCHUP_SCRIPTS, SCRIPTS, _enclosing_function, _function, _lib_text, _scripts, _styles, _text


class MatchupFileTests(unittest.TestCase):

    def test_matchup_screens_read_the_contract(self):
        # Milestone 5: the page reads exactly the JSON the shared contract gives (GET /api/matchups and
        # /api/matchup, POST run and stop, the deck view's "matchups", the "matchup_games" setting). The deck
        # page's Matchups tab is deck-tools.js's.
        script = _scripts([*MATCHUP_SCRIPTS, "runs-pill.js", "deck-tools.js"])
        for text in ('"/api/matchups"', "/api/matchup?", '"/api/matchup/stop"',
                     "not_meaningful", "commander_unplayable",
                     "team_pump", "cannot_play", "never_cast", "games_per_min", "eta_s", "current",
                     "data.notice", "data.error", "data.matchups", "winrate", "on_play", "on_draw",
                     "r.starter", "ai_timeouts"):
            with self.subTest(text=text):
                self.assertIn(text, script)

    def test_matchup_polling_stops_when_the_page_is_left(self):
        # All views use the same lifecycle-aware watcher; runtime tests cover cancellation.
        script = _scripts(MATCHUP_SCRIPTS)
        for name in ("follow",):
            body = _function(script, name)
            with self.subTest(function=name):
                self.assertIn("watchMatchupUpdates(", body)
        watcher = _function(script, "watchMatchupUpdates")
        self.assertIn("token === routeToken", watcher)
        self.assertIn('removeEventListener("visibilitychange"', watcher)

    def test_stopping_a_matchup_asks_first(self):
        script = _scripts([*MATCHUP_SCRIPTS, "runs-pill.js"])
        calls = [m.start() for m in re.finditer(r'apiWrite\("/api/matchup/stop"', script)]
        self.assertEqual(len(calls), 1)     # anonymous admin row / top-bar run activity pill
        for at in calls:
            body = _enclosing_function(script, at)
            self.assertTrue(body.startswith("async function stopListedRun("), body[:40])
            self.assertLess(body.index("await ask("), body.index('apiWrite("/api/matchup/stop"'))
            self.assertIn('value: "stop"', body)

    def test_matchup_routes_and_deck_page_part(self):
        # The rest of the page only gets small hooks: the routes (app.js), the nav's place (core.js's ROUTES), and
        # the deck page's part (deck.js) between Practice hands and Owned vs needed (in the section nav as
        # "Matchups").
        app = _scripts()
        route = _function(app, "route")
        self.assertIn('["matchups", "testing", "simulate"].includes(path)', _function(app, "parseHash"))
        self.assertIn('path === "matchup"', route)
        self.assertNotIn('{ path: "matchups", label: "Simulate"', app)
        self.assertNotIn('href: "#/matchups"', _function(app, "drawLibrary"))     # the shell has it, not the page
        # The full tests open inside Analysis. Inspecting Cards or quality alone skips their requests.
        tabs = re.search(r"const DECK_TABS = \[(.*?)\];", app, re.S).group(1)
        self.assertEqual(tabs, '["cards", "Cards"], ["analysis", "Analysis"]')
        parts = _function(app, "deckTabParts")
        self.assertIn("opening: practiceSection(data), tests: deckTestsDisclosure(data, screen)", parts)
        disclosure = _function(app, "deckTestsDisclosure")
        for name in ["gauntletSection", "variantTestsSection", "deckPodLink", "deckMatchupsPart"]:
            self.assertIn(f"{name}(data)", disclosure)
        self.assertNotIn("crosscheckSection", app)
        self.assertIn("ownedSection(data)", _function(app, "cardsParts"))
        self.assertIn('if (!("owned" in data)) return null;', _function(app, "ownedSection"))
        self.assertIn('id: "sec-matchups"', _function(_scripts(["deck-tools.js"]), "deckMatchupsPart"))
        # The tab strip sticks under the top bar, its tabs a little tighter on a phone.
        css = _styles()
        self.assertRegex(css, r"\.deck-tabs \{[^}]*position: sticky; top: var\(--shell-top\)")
        self.assertIn(".deck-tabs > button { padding: 0 var(--s-2); }", css)

    def test_win_rate_figures_and_range_bars(self):
        # E11-S30 slice 6 (design/visual-design.md 4.9), in place of MU-06's diverging green and red bars: a win rate
        # is sim-ui.js's mono figure in ink with its range bar on the fixed 20-80% scale, on the rows, the pair
        # page's verdict, a live run and the field part, and the old bar is gone. Beside a figure the bar is
        # decorative, the figure saying it once. The opponent views do not colour figures by win rate.
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertNotRegex(script, r"\bwinBar\(|drawWinBar|winBarKey|wb-bar")
        self.assertNotIn(".wb-", _styles())
        row = _function(script, "resultRow")
        self.assertIn("rangeBar(side.rate, { compact: true, muted, decorative: true })", row)
        self.assertIn('winRateFigure(side.rate, { what, barred: true, rangeLabel: "95% range" })', row)
        verdict = _function(script, "resultPart")
        self.assertIn('winRateFigure(wr, { size: "hero", what, games: r.games, barred: true })', verdict)
        self.assertIn("rangeBar(wr, { axis: true, muted, decorative: true })", verdict)
        self.assertIn("rangeKey()", verdict)
        # Not a role="img" bar repeating the figure's words in a row link's name.
        self.assertNotRegex(row, r"rangeBar\([^)]*\bwhat\b")
        matchups = re.sub(r"/\*.*?\*/", "", _text("matchups.css"), flags=re.S)
        shaded = [line for line in matchups.splitlines() if re.search(r"var\(--(win|loss)\)", line)]
        self.assertEqual(shaded, [])
        sim = _text("sim-ui.css")
        self.assertIn(".range-point {", sim)
        self.assertIn(".wr-value { font-family: var(--font-mono);", sim)


    # Milestone 5 review, round 2 (the matchup screens).

    def test_stop_says_every_finished_game_is_kept(self):
        # PAGE-1, QUALITY-1: a stopped run keeps every game that finished (a batch cut short counts the
        # games it finished), so no page text says "whole batches" any more.
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertNotRegex(script, r"whole batches|batch(es)? (that )?finished|batches it")
        # "Never cast" is only flagged from forge's MIN_GAMES_NEVER_CAST counted games.
        forge = _lib_text("forge")
        flagged = re.search(r"^MIN_GAMES_NEVER_CAST = (\d+)", forge, re.M).group(1)
        self.assertIn(f"const NEVER_CAST_GAMES = {flagged};", script)
        self.assertIn("before any game finished", script[script.index("function noticeBox(") - 400:
                                                         script.index("function noticeBox(")])

    def test_deck_page_rows_say_which_list_is_older(self):
        # E2E-4: a deck page's results can hold rows played with this deck's earlier list (sides[0]) as
        # well as ones whose opponent has changed since (sides[1]); its rows say which (their title and
        # screen-reader words), faded with a dashed edge and one key line above the list rather than a pill
        # on almost every row (UI review round 2). The list page, where neither deck is "this" one, keeps the
        # freshness badge's "retest: changed since".
        body = _function(_scripts(MATCHUP_SCRIPTS), "resultRow")
        self.assertIn('side.me.current === false ? "this list has changed since"', body)
        self.assertIn('side.them.current === false ? "the opponent\'s list has changed since"', body)
        self.assertIn('freshnessBadge(item.updated, { size: "row", compact: true, changed: !against && !!olderWords })', body)
        self.assertNotIn("Older list", body)
        self.assertIn("is-older", body)
        # "Earlier engine" only when the caller asks (MU-02: today's engine has results elsewhere and the pair has no
        # newer one), as a neutral tag; while every result is an earlier engine's, one line says so above the list.
        self.assertIn('if (engineTag && earlierEngine(item)) tags.push(status("plain", "Earlier engine"));', body)
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertIn("anyTodaysEngine(results)", _function(script, "allEarlierLine"))
        self.assertIn("engineTag: engines && !e.all.some((item) => !earlierEngine(item))", _function(script, "deckResultParts"))


    def test_matchup_links_are_big_enough_to_tap(self):
        # PAGE-4: the deck titles in the matchup page's deck boxes were 20 px tall.
        css = _styles()
        title = re.search(r"\.mu-side-title \{([^}]*)\}", css).group(1)
        self.assertIn("min-height: 44px", title)
        self.assertIn("align-self: stretch", title)
        self.assertRegex(css, r"\.mu-links a \{[^}]*min-height: 44px")

    def test_focus_goes_to_the_news_after_a_redraw(self):
        # PAGE-5: Stop's answer (or the poll that sees the run end) draws the page afresh, which took the
        # focused Stop button away and left the focus on the body.
        script = _scripts(MATCHUP_SCRIPTS)
        show = _function(script, "show")
        self.assertLess(show.index("drawMatchup(page, data)"), show.index("focusNews()"))
        self.assertIn('$("#main").contains(focused)', show)
        news = _function(script, "focusNews")
        self.assertIn('setAttribute("tabindex", "-1")', news)
        self.assertIn("preventScroll: true", news)
        ids = re.search(r"const NEWS_IDS = \[(.*)\];", script).group(1)
        for name in re.findall(r'"([\w-]+)"', ids):
            with self.subTest(id=name):
                self.assertRegex(script, rf'id: "{name}"')

    def test_matchup_boxes_carry_their_status_icon(self):
        # PAGE-6: status carries an icon and a word, so every crit, warn or info box on the matchup pages
        # is a markedBox (its heading gets the icon).
        script = _scripts(MATCHUP_SCRIPTS)
        boxes = re.findall(r'class: [`"]box box-[^`"]*[`"]', script)
        self.assertEqual(sorted(boxes), ['class: `box box-${kind}`'])
        self.assertIn('class: "box-head"', _function(script, "markedBox"))
        css = _styles()
        for kind in ("warn", "crit"):
            with self.subTest(kind=kind):
                self.assertRegex(css, rf"\.status-{kind}::before, \.box-{kind} > \.box-head::before[^{{]*\{{")
        # An info box's icon is the stroke info circle in --info-ink.
        self.assertRegex(css, r'\.box-info > \.box-head::before[^{]*\{[^}]*background: var\(--info-ink\);[^}]*mask: url')

    def test_team_pump_box_names_its_example_as_one(self):
        # PAGE-7: the box read as if it were about the deck it's on ("...too low: Selesnya Rabbits by 12 to
        # 15 points"), on a Commander deck's page too.
        parts = _function(_scripts(MATCHUP_SCRIPTS), "aiLimitsParts")
        self.assertNotIn("too low: a go-wide", parts)
        self.assertIn("Forge rated a go-wide pump deck 12 to 15 points too low for this reason", parts)

    def test_team_pump_box_only_without_forge_scripts(self):
        # R19: the pilot box (pilotFlag) counts team pumps from Forge's card scripts, so the oracle tags'
        # box and chip are only a fallback for when those scripts can't be read (ai.pilot is null).
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertIn("const pump = ai.pilot ? null : ai.team_pump;", _function(script, "aiLimitsParts"))
        self.assertIn('ai.pilot ? ai.pilot.poor && ai.pilot.why === "team_pumps"', _function(script, "aiChips"))

    def test_score_table_says_why_its_share_differs(self):
        # PAGE-9: the headline is balanced for play and draw, the score table's Share is plain wins/games.
        script = _scripts(MATCHUP_SCRIPTS)
        score = _function(script, "scorePanel")
        self.assertIn("wr.balanced !== false", score)
        self.assertIn("balanced for going first and second", score)
        self.assertIn("scorePanel(r, ta, tb, wr)", _function(script, "resultPart"))

    def test_pairing_links_name_both_halves(self):
        # PAGE-11: "+ Vampires" looked like an "add" button and read as "plus Vampires"; the Matchups part
        # also marks the pairings that have saved results.
        app = _scripts()
        links = _function(app, "pairingLinks")
        self.assertIn('text: `${own ? own.title : "This half"} + ${h.title}`', links)
        self.assertNotIn("`+ ${", links)
        self.assertIn("marks.catch(", links)       # a mark that can't be had isn't a page error
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertIn('api("/api/matchups").then(resultCounts)', _function(_scripts(["deck-tools.js"]), "deckMatchupsPart"))
        self.assertIn('plural(n, "result")', _function(script, "resultCounts"))

    def test_shared_page_parts_are_written_once(self):
        # QUALITY-9: the progress bar, a row's names, pairing ids and sleep() were written out in several places
        # in app.js (since split into core.js and five more files) and matchups.js. (The editor's scripts aren't
        # counted: editor.js has its own copy of a deck id's "+" fix.)
        both = _scripts([name for name in SCRIPTS if not name.startswith("editor")])
        self.assertEqual(both.count('"progress-fill"'), 1)
        self.assertIn('"progress-fill"', _function(both, "progressBar"))
        self.assertEqual(both.count('class: "mu-names'), 1)
        self.assertIn('class: "mu-names', _function(both, "rowNames"))
        self.assertEqual(both.count("replace(/ /g, \"+\")"), 1)
        self.assertEqual(len(re.findall(r"`pairing/\$\{", both)), 2)
        self.assertIn("`pairing/${", _function(both, "pairingId"))
        self.assertIn("`pairing/${", _function(both, "sameDeckId"))
        self.assertEqual(both.count("new Promise((resolve) => setTimeout(resolve"), 1)
        self.assertIn("setTimeout(resolve", _function(both, "sleep"))
        # Progress bars go through progressBar().
        self.assertIn("progressBar(", _function(both, "practiceProgress"))
        self.assertIn("progressBar(", _function(both, "runningRow"))


    def test_matchup_page_reads_what_the_server_sends(self):
        # QUALITY-10: fallbacks for keys view() never sends (r.clock_s, adding up runs' batches), a string
        # form of AiLimits' unknown that forge never sends, and a roundabout filter.
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertNotIn("r.clock_s", script)
        self.assertNotIn("run.batches", _function(script, "howPart"))
        self.assertNotIn('typeof u === "string"', script)
        self.assertIn("cannot.filter((c) => c.why === why)", _function(script, "aiLimitsParts"))

    def test_ai_limits_say_what_was_checked(self):
        # The deck page said "Forge's AI can play every card" with no games played (only the card scripts
        # had been checked), and never showed the cards its saved games never cast (forge.list_ai).
        script = _scripts(MATCHUP_SCRIPTS)
        parts = _function(script, "aiLimitsParts")
        self.assertIn("const judged = games >= NEVER_CAST_GAMES;", parts)
        # An all-clear is a plain sentence, not a green chip (UI kit: chips only for exceptions).
        self.assertRegex(parts, r'judged\s*\? el\("p", \{\}, el\("b", \{ text: "Forge\'s AI can play every card\." \}\),\s*'
                                r'` None is held back by its card scripts, and every spell was cast in \$\{whose\}\.`\)')
        self.assertNotIn('status("good"', parts)
        self.assertIn("Forge's card scripts don't stop its AI from playing any of these cards.", parts)
        # A list whose earlier engine's games never cast its commander says so instead of an all-clear.
        self.assertLess(parts.index('status("warn", "Earlier games: commander never cast")'),
                        parts.index('el("b", { text: "Nothing held back." })'))
        # A list Forge pilots poorly (pilotFlag's box) never gets the green "can play every card" line.
        self.assertIn("const poor = Boolean(ai.pilot && ai.pilot.poor);", parts)
        self.assertIn("if (!parts.length && !ai.problem && poor) {", parts)
        self.assertIn('status("info", judged ? "Every card cast" : "Nothing held back")', parts)
        self.assertIn("} else if (!parts.length && !ai.problem) {", parts)
        self.assertIn('"Cards it never casts show up here once "', parts)
        self.assertIn('deckPage ? "this list has played" : "this matchup has"', parts)
        # Never cast on the deck page is across all this list's games, not one matchup's.
        self.assertIn('deckPage ? "this list\'s" : "this matchup\'s"', parts)
        self.assertIn(", across all its matchups", parts)
        self.assertNotIn("WHY_WORDS", script)
        tab = _function(_scripts(["deck-tools.js"]), "drawDeckMatchups")
        self.assertIn("const earlier = earlierFlags(m);", tab)
        self.assertIn("aiLimitsParts(m.ai, s.title, {deckPage: true, otherSaid: !!otherLine, earlier})", tab)
        self.assertIn("aiLimitsParts(s.ai, s.title, { brief: muted })", _function(script, "resultPart"))
        api_text = _lib_text("api")
        self.assertIn('"ai": forge.list_ai(sections, kind, keep=lambda result: seen.result(forge, result))', api_text)

    def test_matchup_numbers_are_named(self):
        # QUALITY-11.
        script = _scripts(MATCHUP_SCRIPTS)
        self.assertIn("Math.min(MAX_BACKOFF, failures + 1)", _function(script, "watchMatchupUpdates"))
        self.assertIn("a practice run or a matchup", _scripts())

    def test_retired_per_card_and_development_views_stay_out_of_browser_matchups(self):
        # Decision 3 & 4a: per-card stats, Simulated development and XMage cross-check remain CLI-only,
        # while #/matchup stays a read-only historical 1v1 duel archive with verdict, range, games and caveats.
        script = _scripts([*MATCHUP_SCRIPTS, "deck-tools.js", "runs-pill.js"])
        for retired in ("cardStatsPart", "deckCardStats", "deckDevelopmentPart", "castsPart", "crosscheckSection"):
            with self.subTest(retired=retired):
                self.assertNotIn(retired, script)
        css = _text("matchups.css")
        for dead_css in (".card-table", ".stand-out", ".casts-table", "#sec-crosscheck", ".cc-table"):
            with self.subTest(dead_css=dead_css):
                self.assertNotIn(dead_css, css)
        parts = _function(script, "aiLimitsParts")
        self.assertIn('why === "never_cast" && cards.some((c) => c.drawn_games != null)', parts)
        self.assertIn("`drawn in ${gamesWords(c.drawn_games)}, never cast`", _function(script, "neverCastNames"))


if __name__ == "__main__":
    unittest.main()
