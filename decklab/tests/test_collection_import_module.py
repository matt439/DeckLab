"""The extracted upload reader retains the Collection API's patch owners."""
import csv
import io
import subprocess
import sys
import unittest
from unittest import mock

from decklab.lib.api import collection_edit as edits, collection_import as imports
from decklab.lib.api.common import ApiError


HEADER = "name,set,collector_number,finish,quantity,condition,language,notes\n"
ROW = "Llanowar Elves,fdn,227,nonfoil,2,NM,en,\n"


class CollectionImportModuleTests(unittest.TestCase):
    def test_either_module_can_be_imported_first(self):
        for module in ("collection_edit", "collection_import"):
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-c", f"from decklab.lib.api import {module}; "
                     "from decklab.lib.api import collection_edit as e, collection_import as i; "
                     "assert e.read_upload is i.read_upload"],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_existing_parser_entry_points_are_the_extracted_functions(self):
        for name in ("_norm", "detect", "_condition", "_language", "_finish", "_too_many_rows",
                     "_source_rows", "read_upload"):
            with self.subTest(name=name):
                self.assertIs(getattr(edits, name), getattr(imports, name))

    def test_both_upload_entry_points_use_the_current_matching_owner(self):
        for reader in (edits.read_upload, imports.read_upload):
            with self.subTest(reader=reader), mock.patch.object(edits, "match") as match:
                match.side_effect = lambda row, set_name: ({**row, "name": "Matched card"}, None)
                fmt, rows, problems, dropped = reader(HEADER + ROW)
                self.assertEqual((fmt, problems, dropped), ("collection", [], 0))
                self.assertEqual((rows[0]["name"], rows[0]["line"]), ("Matched card", 2))
                match.assert_called_once()

    def test_both_upload_entry_points_observe_changed_row_limit(self):
        for reader in (edits.read_upload, imports.read_upload):
            with self.subTest(reader=reader), mock.patch.object(edits, "MAX_IMPORT_ROWS", 1):
                with self.assertRaises(ApiError) as caught:
                    reader(HEADER + ROW + ROW)
                self.assertEqual(caught.exception.status, 400)
                self.assertEqual(caught.exception.message,
                                 "That file has more than 1 rows of cards, and an import is limited to "
                                 "1: split it into smaller files and import each one.")

    def test_upload_conversion_uses_the_current_shared_validation_limits(self):
        with mock.patch.object(edits, "MAX_QUANTITY", 1):
            _, rows, problems, _ = imports.read_upload(HEADER + ROW)
        self.assertEqual(rows[0]["line"], 2)
        self.assertEqual(problems, [{"line": 2, "message": "quantity '2' isn't a whole number from 1 to 1"}])

    def test_quoted_tab_and_semicolon_exports_detect_their_delimiters(self):
        for separator in ("\t", ";"):
            text = io.StringIO(newline="")
            csv.writer(text, delimiter=separator, quoting=csv.QUOTE_ALL).writerows(
                [line.split(",") for line in (HEADER + ROW).splitlines()])
            with self.subTest(separator=separator), mock.patch.object(edits, "match", side_effect=lambda row, _: (row, None)):
                fmt, rows, problems, _ = imports.read_upload(text.getvalue())
                self.assertEqual((fmt, problems, rows[0]["quantity"]), ("collection", [], "2"))

    def test_duplicate_native_columns_are_refused_before_matching(self):
        text = HEADER.rstrip() + ",Quantity\n" + ROW.rstrip() + ",80\n"
        with mock.patch.object(edits, "match", side_effect=AssertionError("ambiguous columns were matched")):
            with self.assertRaises(ApiError) as caught:
                imports.read_upload(text)
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("unique column names", caught.exception.message)

    def test_surplus_cells_are_a_problem_on_their_source_line(self):
        text = HEADER + ROW.rstrip() + ",misaligned,extra data\n" + ROW.rstrip() + ",\n"
        with mock.patch.object(edits, "match", side_effect=lambda row, _: (row, None)) as match:
            _, rows, problems, _ = imports.read_upload(text)
        self.assertEqual([(row["line"], row["quantity"]) for row in rows], [(2, "2"), (3, "2")])
        self.assertEqual(problems, [{"line": 2, "message": "This row has more values than the CSV has columns."}])
        match.assert_called_once()

    def test_bad_first_text_card_can_be_reviewed_with_the_remaining_lines(self):
        text = "Llanowar Elves (FDN) 227\n2 Llanowar Elves (FDN) 227\n"
        with mock.patch.object(edits, "match", side_effect=lambda row, _: (row, None)) as match:
            fmt, rows, problems, _ = imports.read_upload(text)
        self.assertEqual(fmt, "text")
        self.assertEqual([row["line"] for row in rows], [1, 2])
        self.assertEqual([problem["line"] for problem in problems], [1])
        match.assert_called_once()

    def test_import_refuses_counted_notes_that_exceed_the_row_quantity(self):
        text = HEADER + ROW.rstrip() + "Copies: 4 signed\n" + ROW.rstrip() + "Copies: 2 signed\n"
        with mock.patch.object(edits, "match", side_effect=lambda row, _: (row, None)) as match:
            _, rows, problems, _ = imports.read_upload(text)
        self.assertEqual(problems, [{"line": 2, "message": "The notes count more copies than this row contains."}])
        self.assertEqual(rows[1]["notes"], "Copies: 2 signed")
        match.assert_called_once()
