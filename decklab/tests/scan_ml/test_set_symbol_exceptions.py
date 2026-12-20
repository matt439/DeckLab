"""Document where visible marks and catalogue identities diverge."""
import unittest

from scripts.set_models.lib.set_symbol_exceptions import footer_exception, symbol_exception


class SetSymbolExceptionsTests(unittest.TestCase):
    def test_catalogue_icons_omitted_or_language_specific(self):
        self.assertTrue(symbol_exception("LEA")["can_be_absent"])
        self.assertEqual(symbol_exception("lea")["families"], ())
        self.assertEqual(symbol_exception("5ed")["families"], ("5ed",))
        self.assertTrue(symbol_exception("5ed")["can_be_absent"])
        self.assertEqual(symbol_exception("eos")["families"], ())
        self.assertEqual(footer_exception("eos")["families"], ("eos",))

    def test_old_marks_and_later_footer_are_independent(self):
        self.assertEqual(symbol_exception("dbl")["families"], ("mid", "vow"))
        self.assertEqual(footer_exception("dbl")["families"], ("dbl",))
        self.assertEqual(symbol_exception("h2r")["families"], ("mh1", "mh2"))
        self.assertEqual(footer_exception("h2r")["families"], ())
        self.assertEqual(symbol_exception("tsb")["families"], ("tsp",))
        self.assertEqual(symbol_exception("plst")["status"], "reproduced")
        self.assertEqual(footer_exception("mbc")["families"], ("mbc",))

    def test_observed_subsets_retain_parent_or_shared_cue(self):
        self.assertEqual(symbol_exception("slx")["families"], ("sld",))
        self.assertEqual(footer_exception("slx")["families"], ("slx",))
        for code, parent in (("tfdn", "fdn"), ("pfdn", "fdn"), ("pmh2", "mh2")):
            for exception in (footer_exception, symbol_exception):
                row = exception(code)
                self.assertEqual(row["families"], (parent,))
                self.assertTrue(any(f"/card/{code}/" in url for url in row["sources"]))
        self.assertIsNone(symbol_exception("unexamined"))
        self.assertIsNone(footer_exception("unexamined"))
