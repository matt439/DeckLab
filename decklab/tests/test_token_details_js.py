"""The page's details reader (tokReadDetails) and formatter (tokFormatDetails) in decklab/web/tokens.js
read and format token details in parity with the server (parse_details in lib/tokens/details.py).
Runs the real script in Node; no DOM is needed."""
import json
import subprocess
import unittest
from unittest import mock

from decklab.lib.tokens import details
from decklab.tests.test_workspace_ui import NODE, WEB

SAMPLES = [
    "", "4/4; white; flying", "4/4; White; Flying", "4/4 white flying", "white 4/4, flying", "4/4; whte; flyng",
    "1/1; green; flying, deathtouch", "1/1; flying; no deathtouch", "2/2; green and blue; ward {2}",
    "*/*; colourless", "x/1; colorless", "red, white", "toxic 1; menace", "colour unconfirmed",
    "P/T unknown; abilities unspecified", "printing unconfirmed", "single-sided verified",
    "Token Creature — Phyrexian Beast", "1/1; printed pink (not a Magic colour)",
    "When this creature dies, draw a card", "0/1; defender; ;", ", ", "first strike, double strike",
    "frist strike", "no flyng, haste", "4/4 whte flyng", "white, flying", "Token Creature — White Angel 4/4 flying",
    "Card back is blank", "1/1 green-blue trample", "deathtuch", "Clue",
    "blank", "while", "write", "waste", "each", "warm", "no deathtuch", "1/1; no flyng", "no frist strike",
    "flying trample", "4/4.", "frist", "４/４", "Flying ４/４ wite", "white; red flying",
    "4/4; 2/2 green", "2/2; ward {2}; whte", "flying; no flyng", "4/4; 4/4 whte", "Token Creature — Angel; 4/4 wite fying",
    "Changeling", "4/4 changeling",
]
LIVE_KEYWORDS = sorted(details.KEYWORDS | {"changeling", "islandwalk", "flanking"})

SCRIPT = """
const fs = require("fs"), vm = require("vm");
const [web, samples, keywords] = JSON.parse(fs.readFileSync(0, "utf8"));
const context = {};
vm.createContext(context);
vm.runInContext(fs.readFileSync(web + "/tokens.js", "utf8"), context);
const read = vm.runInContext("tokReadDetails", context), advise = vm.runInContext("tokDetailsAdvice", context);
const format = vm.runInContext("tokFormatDetails", context);
const words = keywords || undefined;
const formatted = [
  format({ pt: "4/4", colours: ["white"], abilities: "flying", extra: "" }),
  format({ pt: "2/2", colours: ["blue", "green"], abilities: "ward {2}, no flying", extra: "" }),
  format({ pt: "*/*", colours: [], abilities: "", extra: "colour unconfirmed" }),
  format({ pt: "", colours: null, abilities: "", extra: "Token Creature — Beast" }),
];
process.stdout.write(JSON.stringify({
  samples: samples.map((text) => ({ facts: read(text, words), advice: advise(text, words) })),
  formatted,
}));
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class TokenDetailsParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = cls.run_page(None)
        live = cls.run_page(LIVE_KEYWORDS)
        cls.js = dict(zip(SAMPLES, base["samples"]))
        cls.live = dict(zip(SAMPLES, live["samples"]))
        cls.formatted = base["formatted"]

    @staticmethod
    def run_page(keywords):
        result = subprocess.run([NODE, "-e", SCRIPT], input=json.dumps([str(WEB), SAMPLES, keywords]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        if result.returncode:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)

    def test_the_page_reads_details_as_the_server_does(self):
        for keywords, page in ((details.KEYWORDS, self.js), (frozenset(LIVE_KEYWORDS), self.live)):
            with mock.patch.object(details, "_keywords", return_value=keywords):
                self.compare_facts(page)

    def compare_facts(self, page):
        for text in SAMPLES:
            with self.subTest(text=text):
                py, js = details.parse_details(text), page[text]["facts"]
                self.assertEqual(js["pt"], py.pt)
                self.assertEqual(None if js["colours"] is None else set(js["colours"]), py.colors)
                self.assertEqual(set(js["has"]), py.has)
                self.assertEqual(set(js["lacks"]), py.lacks)
                self.assertEqual(set(js["unknown"]), py.unknown)
                self.assertEqual(js["extra"], py.extra)

    def test_the_index_keywords_the_page_is_sent_are_read(self):
        self.assertEqual(self.js["Changeling"]["facts"]["extra"], ["Changeling"])
        self.assertEqual(self.live["Changeling"]["facts"]["has"], ["changeling"])

    def test_structured_formatter_round_trips_through_the_server_parser(self):
        self.assertEqual(self.formatted, [
            "4/4; white; flying",
            "2/2; blue and green; ward {2}, no flying",
            "*/*; colourless; colour unconfirmed",
            "Token Creature — Beast",
        ])
        parsed0 = details.parse_details(self.formatted[0])
        self.assertEqual((parsed0.pt, parsed0.colors, parsed0.has, parsed0.extra), ("4/4", {"white"}, {"flying"}, []))
        parsed1 = details.parse_details(self.formatted[1])
        self.assertEqual((parsed1.pt, parsed1.colors, parsed1.has, parsed1.lacks, parsed1.extra),
                         ("2/2", {"blue", "green"}, {"ward"}, {"flying"}, []))
        parsed2 = details.parse_details(self.formatted[2])
        self.assertEqual((parsed2.pt, parsed2.colors, parsed2.unknown), ("*/*", set(), {"colors"}))

    def test_extra_notes_stay_marked_kept_not_compared(self):
        advice = self.js["1/1; printed pink (not a Magic colour)"]["advice"]
        self.assertEqual(advice["read"], ["1/1"])
        self.assertEqual(advice["notes"], [
            {"part": "printed pink (not a Magic colour)", "mistake": False,
             "message": "'printed pink (not a Magic colour)' is kept but not compared."}
        ])


if __name__ == "__main__":
    unittest.main()
