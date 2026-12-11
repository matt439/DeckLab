import unittest

from decklab.lib import scan_collector_line_match as collector


PAPER = {("fdn", "227"): {"set": "fdn", "collector_number": "227"},
         ("c17", "42a"): {"set": "c17", "collector_number": "42a"}}


class CollectorLineText(unittest.TestCase):
    def parse(self, *lines):
        return collector.parse(lines, PAPER, {})

    def test_number_order_and_language_mark(self):
        for lines in (("C 0227", "FDN%EN Artist"), ("0227 C FDN • EN",),
                      ("227/300 C", "FDNEN"), ("FDN • EN", "0227")):
            with self.subTest(lines=lines):
                self.assertEqual(self.parse(*lines), {"set": "fdn", "number": "227", "language": "en"})
        self.assertEqual(self.parse("042a/300", "C 17 ★ JP"), {"set": "c17", "number": "42a", "language": "ja"})
        self.assertEqual(self.parse("019/99 R", "FDN • EN")["number"], "19")
        for suffix in ("d", "o", "i", "q"):
            self.assertEqual(self.parse(f"0012{suffix}/300 R", "FDN EN")["number"], f"12{suffix}")

    def test_ambiguous_text_goes_to_review(self):
        for lines in (("C 0227", "FDN • EN", "C17 • EN"), ("042/300", "FDN • JP", "FDN EN"),
                      ("042/300 C", "R 0227", "FDN • EN"), ("/300 C", "300 C", "FDN • EN")):
            with self.subTest(lines=lines):
                self.assertEqual(self.parse(*lines), {"conflict": True})
        self.assertEqual(self.parse("300/300 C", "FDN • EN")["number"], "300")

    def test_requires_both_fields_in_footer_context(self):
        for lines in (("/300 C", "FDN • EN"), ("FDN • EN", "2025"), ("3/4", "FDN • EN"),
                      ("10/10", "FDN • EN"), ("Gets +10/10 for each card.", "FDN • EN"),
                      ("gets +10/100 for each", "FDN • EN"),
                      ("C 0227", "WALDEN"), ("R 0227", "225 damage", "first line", "FDN • EN"),
                      ("C17 • EN",), ("© 2025 Wizards 0227", "FDN • EN")):
            with self.subTest(lines=lines):
                self.assertEqual(self.parse(*lines), {})

    def test_a_clipped_fraction_disputes_its_denominator_even_when_ocr_joins_the_set(self):
        for damaged in ("/227 C FDN EN", "S/227 C FDN EN", "O227/227 C FDN EN"):
            with self.subTest(damaged=damaged):
                self.assertEqual(collector.parse_views([["C 0227", "FDN EN"], [damaged]], PAPER, {}),
                                 {"conflict": True})
        self.assertEqual(self.parse("227/227 C FDN EN")["number"], "227")

    def test_strips_do_not_fill_in_each_others_fields_or_hide_conflicts(self):
        complete = ["C 0227", "FDN EN"]
        self.assertEqual(collector.parse_views([complete[:1], complete[1:]], PAPER, {}), {})
        for rival in (["R 0228"], ["/227 C"], ["FDN JP"], ["C17 • EN"]):
            with self.subTest(rival=rival):
                self.assertEqual(collector.parse_views([complete, rival], PAPER, {}), {"conflict": True})
                original = self.parse(*complete)
                self.assertEqual(collector.parse_views([rival], PAPER, {}, native=original), {"conflict": True})
        self.assertEqual(collector.parse_views([complete, ["1988"]], PAPER, {})["number"], "227")
