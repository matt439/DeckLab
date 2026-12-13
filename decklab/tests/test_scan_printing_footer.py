"""The optional collector-panel read only supplies choices for the photographed card."""
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from decklab.lib import scan, scan_collector_rows, scan_focus, scan_frame, scan_printing_footer as footer


CORNERS = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))


class FooterEvidenceTests(unittest.TestCase):
    def test_number_anchored_code_line_contributes_only_edition_and_language(self):
        from PIL import Image
        source = BytesIO()
        Image.new("L", (800, 1117), 80).save(source, "PNG")
        def ocr(path, *, positions=None, single_line=False):
            if positions is not None:
                positions.extend([("R", 60, 55, 11, 13), ("0253", 82, 55, 46, 13)])
                return ["R 0253"]
            self.assertTrue(single_line)
            return ["DSC*EN"]
        with patch.object(scan, "_powershell", return_value=None), patch.object(footer, "_lines", side_effect=ocr):
            self.assertEqual(scan_collector_rows.rectified_code(source.getvalue(), CORNERS, "253"),
                             {"set": "dsc", "language": "en"})
            self.assertEqual(scan_collector_rows.rectified_code(source.getvalue(), CORNERS, "258"), {})

    def test_a_single_read_keeps_only_unambiguous_fields(self):
        original = {"name": "Test Card", "set": "fdn", "collector_number": "227", "finishes": ["nonfoil", "foil"]}
        reprint = dict(original, set="plst", collector_number="FDN-227")
        paths = []

        def write(photo, corners, path):
            path.write_bytes(b"fixture crop")
            paths.append(path)
            return True

        with patch.object(footer, "_write_panel", side_effect=write), \
                patch.object(footer, "_lines", return_value=["R 0227", "FDN * EN"]) as reader:
            self.assertEqual(footer.evidence(b"photo", [original, reprint], CORNERS), {"set": "fdn", "number": "227"})
            reader.assert_called_once_with(paths[0], positions=[])
            self.assertFalse(paths[0].parent.exists())
            for lines, expected in ((["R 0227"], {"number": "227"}), (["FDN EN"], {"set": "fdn"}),
                                    (["FDN"], {"set": "fdn"}), (["2024"], {}), (["Artist"], {}),
                                    (["R 0227", "R 0228", "FDN EN"], {}), (["FDN EN", "BLC EN"], {})):
                with self.subTest(lines=lines):
                    reader.return_value = lines
                    self.assertEqual(footer.evidence(b"photo", [original, reprint], CORNERS), expected)

    def test_only_usable_input_gets_one_native_read_and_timeouts_drop_the_evidence(self):
        with patch.object(footer, "_lines", side_effect=scan.OcrUnavailable("timeout")) as reader:
            for photo, corners in ((b"", CORNERS), (b"photo", None)):
                self.assertEqual(footer.evidence(photo, [], corners), {})
            reader.assert_not_called()
            with patch.object(footer, "_write_panel", return_value=False):
                self.assertEqual(footer.evidence(b"invalid", [], CORNERS), {})
            reader.assert_not_called()
            with patch.object(footer, "_write_panel", return_value=True):
                self.assertEqual(footer.evidence(b"photo", [], CORNERS), {})
            reader.assert_called_once()

    def test_windows_and_linux_apply_the_short_printing_review_timeout(self):
        path = Path("panel.png")
        with patch.object(scan, "_powershell", return_value="powershell"), \
                patch.object(scan.scan_windows.worker, "read", return_value=["FDN EN"]) as run:
            self.assertEqual(footer._lines(path), ["FDN EN"])
            run.assert_called_once_with("powershell", path, footer.OCR_SECONDS)
        with patch.object(scan, "_powershell", return_value=None), \
                patch.object(scan, "_tesseract", return_value="tesseract"), \
                patch.object(scan, "_run", return_value="") as run:
            self.assertEqual(footer._lines(path), [])
            run.assert_called_once()
            command, = run.call_args.args
            self.assertEqual(command, ["tesseract", str(path), *scan.TESSERACT_FALLBACK])
            self.assertEqual(run.call_args.kwargs["timeout"], footer.OCR_SECONDS)
            self.assertEqual(run.call_args.kwargs["memory_limit"], scan.TESSERACT_MEMORY)
            self.assertEqual(run.call_args.kwargs["env"]["OMP_THREAD_LIMIT"], "1")

    def test_optional_reader_merge_requires_observed_catalogue_letters_and_compatible_number(self):
        codes = [{"set": "dsc"}, {"set": "c20"}]
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines") as reader, \
                patch.object(footer, "_optional_collector_lines") as opt_reader, \
                patch.object(scan.cards, "has_set", return_value=False):
            for first, second, expected in (
                    (["R 0253", "OSC • EN"], ["DSC • EN"], {"set": "dsc", "number": "253", "language": "en"}),
                    (["DSC • EN"], ["R 0253", "OSC • EN"], {"set": "dsc", "number": "253", "language": "en", "nonfoil": True}),
                    (["DSC ★ EN"], ["R 0253"], {"set": "dsc", "number": "253", "language": "en", "foil": True}),
                    (["R 0253", "OSC ★ EN"], ["DSC ★ EN"], {"set": "dsc", "number": "253", "language": "en"}),
                    (["R 0253", "OSC • EN"], ["R 0254", "DSC • EN"], {"conflict": True}),
                    (["C20 • EN"], ["R 0253", "DSC • EN"], {"conflict": True}),
                    (["R 0253", "ABC • EN"], ["R 0253", "DSC • EN"], {"conflict": True})):
                with self.subTest(first=first, second=second):
                    reader.return_value = first
                    opt_reader.return_value = second
                    self.assertEqual(footer.evidence(b"photo", codes, CORNERS, registry={}, include_marks=True),
                                     expected)

    def test_a_real_set_code_outside_the_named_candidates_still_disputes_a_similar_code(self):
        candidates = [{"set": "dom"}]
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines") as reader, \
                patch.object(footer, "_optional_collector_lines") as opt_reader, \
                patch.object(scan.cards, "has_set", side_effect=lambda code: code in {"ddm", "dom"}):
            for first, second in (("DOM", "DDM"), ("DDM", "DOM")):
                with self.subTest(first=first):
                    reader.return_value = [first + " • EN"]
                    opt_reader.return_value = ["R 0253", second + " • EN"]
                    self.assertEqual(footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True),
                                     {"conflict": True})

    def test_finish_only_recovery_takes_just_one_greyscale_read_even_if_the_number_is_unread(self):
        with patch.object(footer, "_write_panel", return_value=True), patch.object(footer, "_lines", return_value=["DSC · EN"]) as ocr:
            fields = footer.evidence(b"photo", [{"set": "dsc"}], CORNERS, registry={}, include_marks=True, first_pass_only=True)
        self.assertEqual(fields, {"set": "dsc", "language": "en", "nonfoil": True})
        ocr.assert_called_once()

    def test_confirmed_mark_requires_original_complete_footer_in_the_candidate_set(self):
        with patch.object(footer, "_write_panel", return_value=True), patch.object(footer, "_lines") as ocr:
            for text, confirmed in (("DSC ★ EN", True), ("DSC • EN", True), ("DSC * EN", False),
                                    ("DSC-EN", False), ("OSC ★ EN", False)):
                with self.subTest(text=text):
                    ocr.return_value = ["R 0253", text]
                    result = footer.evidence(b"photo", [{"set": "dsc"}], CORNERS, registry={},
                                             include_marks=True, first_pass_only=True)
                    self.assertEqual(bool(result.get("finish_confirmed")), confirmed)

    def test_linux_footer_shape_can_recover_a_dot_between_known_letters(self):
        import math
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.png"
            # Tesseract can read the set and language separately or as one word.
            positions = [("TST", 40, 70, 76, 28), ("+EN", 126, 70, 66, 28)]
            joined = [("TST-EN", 40, 70, 152, 28)]
            for mark in ("dot", "faint dot", "low dot", "minus", "plus", "ring", "missing", "star", "blurred star"):
                image = Image.new("L", (300, 170), "white")
                draw = ImageDraw.Draw(image)
                font = ImageFont.load_default(size=39)
                for x, ch in zip((40, 68, 96, 140, 168), "TSTEN"):
                    draw.text((x, 70), ch, font=font, fill=25, anchor="lt")
                if mark in ("dot", "faint dot", "low dot", "ring"):
                    y = 84 if mark != "low dot" else 95
                    draw.ellipse((124, y - 5, 134, y + 5), outline=25, fill=None if mark == "ring" else 25)
                if mark in ("minus", "plus"):
                    draw.rectangle((124, 83, 134, 85), fill=25)
                    if mark == "plus":
                        draw.rectangle((128, 79, 130, 89), fill=25)
                if "star" in mark:
                    points = [(129 + r * math.sin(i * math.pi / 5), 84 - r * math.cos(i * math.pi / 5))
                              for i, r in enumerate([13, 5] * 5)]
                    draw.polygon(points, fill=25)
                    if mark == "blurred star":
                        image = image.filter(ImageFilter.GaussianBlur(2))
                if mark == "faint dot":
                    image = image.point(lambda value: 115 + value * .5)
                image.save(path)
                for boxes in (positions, joined):
                    with self.subTest(mark=mark, boxes=boxes):
                        self.assertEqual(footer._centered_dot(path, boxes, "TST", "en"), mark in ("dot", "faint dot"))
                        self.assertFalse(footer._centered_dot(path, boxes, "TST", "de"))

    def test_shape_on_one_view_is_only_an_observation_and_can_dispute_an_ocr_star(self):
        positions = [("TST", 40, 70, 76, 28), ("EN", 140, 70, 53, 28)]
        dot = {"nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True}
        for separator, expected in (("+", dot), ("*", dot), ("★", {"foil_conflict": True}), ("detached", {})):
            def ocr(path, **kwargs):
                kwargs["positions"].extend(positions)
                if separator == "detached":
                    return ["R 0227", "no collector text", "still no footer", "TST + EN"]
                return ["R 0227", "TST " + separator + " EN"]

            with self.subTest(separator=separator), patch.object(footer, "_lines", side_effect=ocr), \
                    patch.object(footer, "_write_panel", return_value=True), patch.object(footer, "_centered_dot", return_value=True):
                result = footer.evidence(b"photo", [{"set": "tst"}], CORNERS, registry={}, include_marks=True)
                self.assertEqual(result, {"set": "tst", "number": "227", "language": "en", **expected})

    def test_joined_ocr_rows_can_bind_a_pixel_dot_to_an_aligned_fraction_and_rarity(self):
        language = ("TST:EN", 78, 120, 190, 31)
        fraction = ("227/300", 77, 70, 181, 35)
        rarity = ("C", 280, 73, 22, 29)
        for row, matches in (([fraction, rarity], True), ([fraction], False),
                             ([fraction, ("C", 280, 25, 22, 29)], False),
                             ([("227/300", 117, 70, 140, 35), rarity], False),
                             ([fraction, fraction, rarity], False)):
            def ocr(_, positions):
                positions.extend([*row, language])
                return ["artwork 227/300 noise C", "TST:EN Artist"]

            with self.subTest(row=row), patch.object(footer, "_lines", side_effect=ocr), \
                    patch.object(footer, "_write_panel", return_value=True), patch.object(footer, "_centered_dot", return_value=True):
                fields = footer.evidence(b"photo", [{"set": "tst"}], CORNERS, registry={}, include_marks=True,
                                         first_pass_only=True)
                self.assertEqual(fields.get("number"), "227" if matches else None)
                self.assertEqual(bool(fields.get("finish_mark_near_number")), matches)
                self.assertFalse(fields.get("finish_confirmed"))

    def test_literal_fraction_retains_letter_suffixes_next_to_a_pixel_dot(self):
        words = [("007D/300", 77, 70, 181, 35), ("C", 280, 73, 22, 29), ("TST:EN", 78, 120, 190, 31)]
        self.assertEqual(footer._fraction_above_language(words, "TST", "en"), "7d")

    def test_observed_dot_backfills_finish_mark_near_number_when_optional_reader_supplies_number(self):
        positions = [("CMM", 40, 70, 76, 28), ("EN", 140, 70, 53, 28)]

        def ocr(path, **kwargs):
            kwargs["positions"].extend(positions)
            return ["CMM + EN"]

        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=ocr), \
                patch.object(footer, "_centered_dot", return_value=True), \
                patch.object(footer, "_optional_collector_lines", return_value=["R 0385", "CMM EN"]):
            result = footer.evidence(
                b"photo", [{"set": "cmm", "collector_number": "385", "finishes": ["nonfoil", "foil"]}],
                CORNERS, registry={}, include_marks=True,
            )
        self.assertEqual(result["set"], "cmm")
        self.assertEqual(result["number"], "385")
        self.assertTrue(result.get("nonfoil"))
        self.assertTrue(result.get("pixel_dot"))
        self.assertTrue(result.get("finish_mark_near_number"))

    def test_disputed_language_and_finish_keep_agreed_printing_fields(self):
        candidates = [{"set": "dsc"}]
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines") as reader, \
                patch.object(footer, "_optional_collector_lines") as opt_reader:
            for first_pass, opt_pass, expected in (
                    (["DSC ★ EN", "DSC • FR", "R 0253"], [], {"foil_conflict": True, "language_conflict": True}),
                    (["DSC ★ EN", "DSC EN", "R 0253"], [], {"language": "en", "foil": True}),
                    (["DSC EN"], ["DSC • EN", "R 0253"], {"language": "en"}),
                    (["DSC • FR"], ["DSC • EN", "R 0253"], {"language_conflict": True, "nonfoil": True}),
                    (["DSC • FR", "DSC • EN"], ["DSC • EN", "R 0253"], {"language_conflict": True, "nonfoil": True})):
                with self.subTest(first_pass=first_pass, opt_pass=opt_pass):
                    reader.return_value = first_pass
                    opt_reader.return_value = opt_pass
                    self.assertEqual(footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True),
                                     {"set": "dsc", "number": "253", **expected})

    def test_manual_close_up_preserves_the_printing_when_language_or_finish_disagrees(self):
        original = {"name": "Test Card", "set": "dsc", "collector_number": "253", "finishes": ["nonfoil", "foil"]}
        previous = {"number": "253", "language": "en", "foil": True}
        with patch.object(scan.cards, "named_printing_keys", return_value=[("dsc", "253")]), \
                patch.object(scan.cards, "printing", side_effect=lambda code, number: original if code == "dsc" else None), \
                patch.object(footer.scan_set_model, "catalogue", return_value={}):
            for lines, foil in ((["DSC ★ FR"], True), (["DSC ★ EN", "DSC • FR"], False)):
                with self.subTest(lines=lines):
                    result = scan.propose_footer(lines, "Test Card", previous)
                    self.assertEqual((result["read"]["language"], result["read"]["foil"]), ("", foil))
                    self.assertTrue(result["read"]["language_conflict"])
                    self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_dark_rim_locates_card_inside_tall_photo_and_ignores_an_unframed_surface(self):
        from PIL import Image, ImageDraw
        with Image.new("RGB", (500, 900), "white") as scene:
            draw = ImageDraw.Draw(scene)
            draw.rectangle((16, 70, 486, 725), fill=(205, 190, 165))
            draw.rectangle((16, 380, 486, 725), fill=(167, 132, 109))
            self.assertIsNone(scan_frame.printed_corners(scene))
            self.assertIsNone(scan_frame.printed_corners(scene, allow_clipped=True))
            outer = ((64, 185), (422, 178), (419, 678), (72, 682))
            draw.polygon(outer, fill=(30, 30, 29))
            draw.polygon(((78, 198), (409, 192), (405, 645), (86, 649)), fill=(203, 213, 198))
            draw.polygon(((83, 241), (402, 235), (401, 436), (88, 442)), fill=(181, 142, 87))
            actual = scan_frame.printed_corners(scene)
            self.assertIsNotNone(actual)
            for point, expected in zip(actual, outer):
                self.assertAlmostEqual(point[0], expected[0] / scene.width, delta=.025)
                self.assertAlmostEqual(point[1], expected[1] / scene.height, delta=.025)
            with scene.crop((72, 180, 422, 684)) as cropped:
                self.assertIsNone(scan_frame.printed_corners(cropped))
                projected = scan_frame.printed_corners(cropped, allow_clipped=True)
                self.assertIsNotNone(projected)
                self.assertLess(projected[0][0], 0)

    def test_camera_image_warps_only_the_collector_region(self):
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as folder, Image.new("L", (600, 840), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((12, 24, 100, 50), fill="black")      # title outside the region
            draw.rectangle((48, 790, 155, 798), fill="black")   # collector line
            source = BytesIO()
            image.save(source, "PNG")
            path = Path(folder) / "panel.png"
            self.assertTrue(footer._write_panel(source.getvalue(), CORNERS, path))
            with Image.open(path) as crop:
                self.assertLess(crop.height, crop.width / 3)
                self.assertEqual(crop.getextrema(), (0, 255))
                self.assertEqual(crop.getpixel((170, 110)), 0)
            self.assertFalse(footer._write_panel(source.getvalue(), CORNERS[::-1], path))

    def test_tilted_dim_card_supplies_corners_for_title_and_footer(self):
        from PIL import Image, ImageDraw, ImageFilter

        # All rail/interior differences are below the normal bright-frame threshold.
        # The short and long sides are tilted 17 degrees, beyond the upright search.
        with Image.new("L", (640, 820), 55) as image:
            draw = ImageDraw.Draw(image)
            def point(u, v):
                return 265 + 283*u - 125*v, 110 + 88*u + 397*v

            def panel(x0, y0, x1, y1, brightness):
                draw.polygon([point(x0, y0), point(x1, y0), point(x1, y1), point(x0, y1)], fill=brightness)

            panel(0, 0, 1, 1, 38)
            panel(.038, .029, .962, .937, 64)
            panel(.07, .14, .93, .54, 48)
            panel(.31, 0, .37, 1, 81)    # a narrow reflection through both horizontal rails
            with image.filter(ImageFilter.GaussianBlur(.8)) as photo:
                corners = scan_frame.printed_corners(photo)
            self.assertIsNotNone(corners)
            for (x, y), uv in zip(corners, ((0, 0), (1, 0), (1, 1), (0, 1))):
                px, py = point(*uv)
                self.assertAlmostEqual(x, px / image.width, delta=.022)
                self.assertAlmostEqual(y, py / image.height, delta=.022)

    def test_dim_rules_box_edge_leaves_the_collector_line_inside_the_card(self):
        from PIL import Image, ImageDraw

        with Image.new("L", (300, 390), 45) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((43, 44, 237, 332), fill=15)   # Printed card rim.
            draw.rectangle((50, 52, 230, 315), fill=120)
            draw.rectangle((50, 301, 230, 305), fill=69)  # False horizontal edge.
            draw.rectangle((68, 307, 110, 315), fill=39)  # Partly obscured true edge.
            corners = scan_frame.printed_corners(image)
            self.assertIsNotNone(corners)
            for _, y in corners[2:]:
                self.assertAlmostEqual(y * image.height, 332, delta=5)

    def test_tesseract_rereads_only_the_located_title_as_a_single_line(self):
        from PIL import Image

        def resolve(name):
            return "Shivan Reef" if name == "Shivan Reef" else None

        def single_line(path, *, single_line):
            self.assertTrue(single_line)
            with Image.open(path) as crop:
                self.assertLess(crop.height, 110)
            return ["Shivan Reef"]

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "photo.png"
            Image.new("L", (640, 894), 40).save(path)
            with patch.object(scan, "platform_engines", return_value=("tesseract",)), \
                    patch.dict(scan.ENGINES, tesseract=lambda _: ["[Shivan Reef"]), \
                    patch.object(footer, "_lines", side_effect=single_line), \
                    patch.object(scan.cards, "resolve", resolve), \
                    patch.object(scan, "propose", side_effect=AssertionError("propose must not run")):
                self.assertEqual(scan_focus.rectified_title(path, scan.ocr, CORNERS), ["Shivan Reef"])

    def test_localized_whole_words_must_match_one_complete_longer_face(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "photo.png"
            Image.new("L", (640, 894), 40).save(path)
            with patch.object(scan, "platform_engines", return_value=("tesseract",)), \
                    patch.object(footer, "_lines") as engine:
                engine.return_value = ["Snow-Covered Island"]
                self.assertEqual(scan_focus.verified_longer_title(path, scan.ocr, CORNERS, "Island", "Snow-Covered Island"),
                                 "Snow-Covered Island")
                engine.assert_called_once_with(path.with_name("full-name-bar.png"), single_line=True)
                for result in (["Island"], ["Snow-Covered Islana"], ["Snow-Covered", "Island"], ["Island", "Snow-Covered Island"]):
                    engine.return_value = result
                    self.assertIsNone(scan_focus.verified_longer_title(path, scan.ocr, CORNERS, "Island", "Snow-Covered Island"))
                for short in ("Isl", "Desert", "Snow-Covered Island"):
                    engine.reset_mock()
                    self.assertIsNone(scan_focus.verified_longer_title(path, scan.ocr, CORNERS, short, "Snow-Covered Island"))
                    engine.assert_not_called()

    def test_fuzzy_code_dot_check_accepts_one_char_code_typo_and_rejects_missing_target(self):
        boxes = [("6PM", 20, 100, 36, 24), ("EN", 76, 100, 24, 24)]
        self.assertIsNone(footer._language_box(boxes, "SPM", "en"))
        self.assertEqual(footer._language_box(boxes, "SPM", "en", fuzzy_code=True), (20, 100, 100, 124))
        self.assertIsNone(footer._language_box(boxes, "DSC", "en", fuzzy_code=True))

    def test_optional_collector_reader_fills_missing_edition_and_preserves_conflicts(self):
        candidates = [{"set": "dsc"}, {"set": "c20"}]
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", return_value=[]), \
                patch.object(footer, "_optional_collector_lines", return_value=["R 0253", "DSC • EN"]):
            self.assertEqual(footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True),
                             {"set": "dsc", "number": "253", "language": "en"})
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", return_value=["R 0254"]), \
                patch.object(footer, "_optional_collector_lines", return_value=["R 0253", "DSC • EN"]):
            self.assertEqual(footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True),
                             {"conflict": True})

    def test_tilted_split_stroke_centered_dot_and_dropped_separator_anchor(self):
        import math
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.png"
            font = ImageFont.load_default(size=39)
            for scenario in ("tilt+3", "tilt-3", "split-stroke"):
                for mark in ("dot", "faint dot", "star", "blurred star", "ring", "minus"):
                    image = Image.new("L", (320, 180), "white")
                    draw = ImageDraw.Draw(image)
                    for x, ch in zip((40, 68, 96, 142, 170), "TSTEN"):
                        draw.text((x, 70), ch, font=font, fill=25, anchor="lt")
                    if scenario == "split-stroke":
                        # Faint bridge inside 'E'/'N' breaks into extra x-runs at strict dark threshold.
                        draw.rectangle((146, 70, 148, 102), fill=165)
                    if mark in ("dot", "faint dot", "ring"):
                        draw.ellipse((124, 79, 134, 89), outline=25, fill=None if mark == "ring" else 25)
                    elif mark == "minus":
                        draw.rectangle((124, 83, 134, 85), fill=25)
                    elif "star" in mark:
                        points = [(129 + r * math.sin(i * math.pi / 5), 84 - r * math.cos(i * math.pi / 5))
                                  for i, r in enumerate([13, 5] * 5)]
                        draw.polygon(points, fill=25)
                        if mark == "blurred star":
                            image = image.filter(ImageFilter.GaussianBlur(2))
                    if mark == "faint dot":
                        image = image.point(lambda value: 115 + value * .5)
                    if scenario.startswith("tilt"):
                        angle = 3 if scenario == "tilt+3" else -3
                        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
                        positions = [("TST", 38, 63, 80, 38), ("EN", 140, 68, 58, 38)]
                    else:
                        positions = [("TST", 40, 70, 76, 28), ("EN", 142, 70, 56, 28)]
                    image.save(path)
                    with self.subTest(scenario=scenario, mark=mark):
                        self.assertEqual(footer._centered_dot(path, positions, "TST", "en"),
                                         mark in ("dot", "faint dot"))

    def test_language_box_anchors_garbled_and_dropped_separators(self):
        for word, target in (("CMMEEN", "CMM"), ("SPM*EN", "SPM"), ("GPMEN", "SPM")):
            with self.subTest(word=word, target=target):
                positions = [(word, 40, 70, 150, 28)]
                self.assertEqual(footer._language_box(positions, target, "en", fuzzy_code=True),
                                 (40, 70, 190, 98))
        self.assertEqual(footer._language_box([("SPM", 40, 70, 76, 28), ("*EN", 126, 70, 66, 28)],
                                               "SPM", "en", fuzzy_code=True),
                         (40, 70, 192, 98))

    def test_unattested_or_conflicting_panel_uses_optional_reader_for_full_printings(self):
        full = [{"set": "fdn", "collector_number": "723", "finishes": ["foil"]},
                {"set": "fdn", "collector_number": "250", "finishes": ["nonfoil", "foil"]},
                {"set": "scd", "collector_number": "260", "finishes": ["nonfoil"]}]
        for lines, opt, expected in (
                (["R 0721", "PON ★ EN"], ["R 0723", "FONAEN"],
                 {"set": "fdn", "number": "723", "language": "en"}),
                (["U 0260", "FDN EN", "U 0250"], ["U 0250", "FDN • EN"],
                 {"set": "fdn", "number": "250", "language": "en"})):
            with self.subTest(lines=lines), \
                    patch.object(footer, "_write_panel", return_value=True), \
                    patch.object(footer, "_lines", return_value=lines), \
                    patch.object(footer, "_optional_collector_lines", return_value=opt), \
                    patch.object(scan.cards, "has_set", return_value=False):
                self.assertEqual(footer.evidence(b"photo", full, CORNERS, registry={}, include_marks=True), expected)
        # Real candidate number conflicting with optional reader must still dispute.
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", return_value=["U 0260"]), \
                patch.object(footer, "_optional_collector_lines", return_value=["U 0250", "FDN • EN"]):
            self.assertEqual(footer.evidence(b"photo", full, CORNERS, registry={}, include_marks=True),
                             {"conflict": True})

    def test_blurred_tilted_small_foil_star_never_passes_centered_dot(self):
        import math
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.png"
            font = ImageFont.load_default(size=39)
            for tilt in (-4, -3, 3, 4):
                for mark, blur in (("star", 1.2), ("star", 1.6), ("dot", 1.2)):
                    image = Image.new("L", (320, 180), 245)
                    draw = ImageDraw.Draw(image)
                    for x, ch in zip((40, 68, 96, 145, 173), "FDNEN"):
                        draw.text((x, 70), ch, font=font, fill=25, anchor="lt")
                    if mark == "star":
                        r_out, r_in = 4.5, 4.5 * 0.382
                        points = [(131 + (r_out if i % 2 == 0 else r_in) * math.sin(i * math.pi / 5),
                                   85 - (r_out if i % 2 == 0 else r_in) * math.cos(i * math.pi / 5))
                                  for i in range(10)]
                        draw.polygon(points, fill=25)
                    else:
                        draw.ellipse((126.5, 80.5, 135.5, 89.5), fill=25)
                    image = image.filter(ImageFilter.GaussianBlur(blur))
                    image = image.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=245)
                    image.save(path)
                    positions = [("FDN", 38, 65, 80, 36), ("EN", 142, 65, 58, 36)]
                    with self.subTest(tilt=tilt, mark=mark, blur=blur):
                        self.assertEqual(footer._centered_dot(path, positions, "FDN", "en"), mark == "dot")

    def test_centered_dot_filters_line1_top_bleed_without_accepting_stars(self):
        import math
        from PIL import Image, ImageDraw, ImageFont

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.png"
            font = ImageFont.load_default(size=39)
            for mark in ("dot", "star"):
                image = Image.new("L", (320, 180), 240)
                draw = ImageDraw.Draw(image)
                # Line-1 bleed grazing the top of the taller Paddle language box (y=58..64).
                draw.rectangle((38, 58, 200, 64), fill=25)
                for x, ch in zip((36, 62, 88, 152, 180), "SPMEN"):
                    draw.text((x, 76), ch, font=font, fill=25, anchor="lt")
                if mark == "dot":
                    draw.ellipse((128, 85, 138, 95), fill=25)
                else:
                    pts = [(133 + (8 if i % 2 == 0 else 3.2) * math.sin(i * math.pi / 5),
                            90 - (8 if i % 2 == 0 else 3.2) * math.cos(i * math.pi / 5)) for i in range(10)]
                    draw.polygon(pts, fill=25)
                image.save(path)
                with self.subTest(mark=mark):
                    self.assertEqual(
                        footer._centered_dot(path, [], "SPM", "en", box=(34, 61, 212, 114)),
                        mark == "dot",
                    )

    def test_optional_collector_reader_is_invoked_at_most_once_per_evidence_call(self):
        candidates = [{"set": "fdn", "collector_number": "723", "finishes": ["nonfoil", "foil"]}]
        opt = {"lines": ["R 0723", "FDN EN"], "fields": {"code": {"text": "FDN EN", "source_quad": None}}}

        def ocr(path, *, positions=None, single_line=False):
            if positions is not None:
                positions.append(("R", 40, 20, 18, 28))
            return ["R 0723"]

        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=ocr), \
                patch.object(footer, "_centered_dot", return_value=False), \
                patch.object(footer, "_optional_collector_fields", return_value=opt) as opt_fields:
            result = footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True)
        self.assertEqual(result, {"set": "fdn", "number": "723", "language": "en"})
        opt_fields.assert_called_once_with(b"photo", CORNERS)

        # first_pass_only with expected_code also invokes _optional_collector_fields at most once.
        opt_fields.reset_mock()
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=ocr), \
                patch.object(footer, "_paddle_language_box", return_value=(40, 70, 190, 98)), \
                patch.object(footer, "_centered_dot", side_effect=[False, True]), \
                patch.object(footer, "_optional_collector_fields", return_value=opt) as opt_first:
            result = footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True,
                                     first_pass_only=True, expected_code="fdn")
        self.assertEqual(result["set"], "fdn")
        self.assertTrue(result["nonfoil"])
        opt_first.assert_called_once_with(b"photo", CORNERS)

    def test_printed_corners_cache_shares_bytes_across_file_and_memory_and_isolates_mutations(self):
        from PIL import Image, ImageDraw

        scan_frame.clear_cache()
        with tempfile.TemporaryDirectory() as folder, Image.new("RGB", (500, 900), "white") as scene:
            draw = ImageDraw.Draw(scene)
            draw.polygon(((64, 185), (422, 178), (419, 678), (72, 682)), fill=(30, 30, 29))
            draw.polygon(((78, 198), (409, 192), (405, 645), (86, 649)), fill=(203, 213, 198))
            path = Path(folder) / "card.jpg"
            scene.save(path, "JPEG", quality=90)
            raw = path.read_bytes()

            with patch.object(scan_frame, "_locate_printed_corners", wraps=scan_frame._locate_printed_corners) as locate:
                with Image.open(path) as from_file:
                    c1 = scan_frame.printed_corners(from_file, allow_clipped=True)
                with Image.open(BytesIO(raw)) as from_mem:
                    c2 = scan_frame.printed_corners(from_mem, allow_clipped=False)
                self.assertEqual(locate.call_count, 1)
                self.assertIsNotNone(c1)
                self.assertEqual(c1, c2)
                c1[0][0] = -99.0
                with Image.open(BytesIO(raw)) as again:
                    c3 = scan_frame.printed_corners(again, allow_clipped=True)
                self.assertEqual(locate.call_count, 1)
                self.assertEqual(c3, c2)

                # Overwriting the same file path with different bytes must miss the cache.
                with Image.new("RGB", (500, 900), "white") as blank:
                    blank.save(path, "JPEG", quality=90)
                with Image.open(path) as changed:
                    self.assertIsNone(scan_frame.printed_corners(changed, allow_clipped=True))
                self.assertEqual(locate.call_count, 2)

            # Bounded LRU cap prevents unbounded memory growth.
            with patch.object(scan_frame, "_CACHE_SIZE", 2):
                scan_frame.clear_cache()
                for fill in (10, 20, 30):
                    buf = BytesIO()
                    with Image.new("RGB", (120, 160), (fill, fill, fill)) as img:
                        img.save(buf, "PNG")
                    with Image.open(BytesIO(buf.getvalue())) as img:
                        scan_frame.printed_corners(img)
                self.assertLessEqual(len(scan_frame._CORNER_CACHE), 2)

    def test_centered_dot_survives_dark_threshold_circ_dip_and_mild_bloom_while_rejecting_stars(self):
        from PIL import Image, ImageDraw, ImageFont

        # Direct unit check of the dark-threshold abort guard:
        # a compact dot with a Manhattan circ dip does NOT abort; low iou/solidity/star5/hollow DO abort.
        self.assertFalse(footer._reject_dark_shape({"iou": .888, "solidity": .948, "circ": .686, "star5": .024, "center": 1.0}))
        for star_like in (
                None,
                {"iou": .829, "solidity": .95, "circ": .85, "star5": .02, "center": 1.0},
                {"iou": .90, "solidity": .91, "circ": .85, "star5": .02, "center": 1.0},
                {"iou": .90, "solidity": .95, "circ": .85, "star5": .048, "center": 1.0},
                {"iou": .90, "solidity": .95, "circ": .85, "star5": .02, "center": .5}):
            with self.subTest(star_like=star_like):
                self.assertTrue(footer._reject_dark_shape(star_like))

        # Synthetic panel matching Cap 10 alternate: dark-level edge speckle (circ < 0.72 at frac <= 0.35)
        # and mild bloom (sep_size/letter_h ~ 0.52 at frac >= 0.55) on a genuinely round dot.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.png"
            font = ImageFont.load_default(size=39)
            image = Image.new("L", (320, 180), 230)
            draw = ImageDraw.Draw(image)
            for x, ch in zip((36, 62, 88, 152, 180), "SPMEN"):
                draw.text((x, 70), ch, font=font, fill=40, anchor="lt")
            draw.ellipse((127, 78, 140, 91), fill=135)
            draw.ellipse((128, 79, 139, 90), fill=45)
            for px in ((129, 82), (129, 86), (138, 82), (138, 86), (132, 80), (135, 80), (132, 89), (135, 89)):
                image.putpixel(px, 118)
            image.save(path)
            positions = [("SPM", 36, 70, 84, 28), ("EN", 152, 70, 56, 28)]
            self.assertTrue(footer._centered_dot(path, positions, "SPM", "en"))

            # A genuine 5-pointed star must still be rejected.
            star_img = Image.new("L", (320, 180), 230)
            sdraw = ImageDraw.Draw(star_img)
            for x, ch in zip((36, 62, 88, 152, 180), "SPMEN"):
                sdraw.text((x, 70), ch, font=font, fill=40, anchor="lt")
            import math
            pts = [(134 + (8 if i % 2 == 0 else 3.2) * math.sin(i * math.pi / 5),
                    84 - (8 if i % 2 == 0 else 3.2) * math.cos(i * math.pi / 5)) for i in range(10)]
            sdraw.polygon(pts, fill=40)
            star_img.save(path)
            self.assertFalse(footer._centered_dot(path, positions, "SPM", "en"))

    def test_first_pass_only_centered_dot_recovers_missing_number_from_optional_reader(self):
        candidates = [{"set": "spm", "collector_number": "166", "finishes": ["nonfoil", "foil"]}]
        boxes = [("SPM", 36, 70, 84, 28), ("EN", 152, 70, 56, 28)]

        def fake_lines(result):
            def _read(_path, *, positions=None, **_kw):
                if positions is not None:
                    positions.extend(boxes)
                return list(result)
            return _read

        # 1. Missing number in pass 1 with matching expected_code + dot -> recovers number from optional reader.
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=fake_lines(["SPM EN"])), \
                patch.object(footer, "_centered_dot", return_value=True), \
                patch.object(footer, "_optional_collector_lines", return_value=["R 0166", "SPM • EN"]) as opt:
            ev = footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True,
                                 first_pass_only=True, expected_code="spm")
        opt.assert_called_once()
        self.assertEqual(ev.get("set"), "spm")
        self.assertEqual(ev.get("number"), "166")
        self.assertEqual(ev.get("language"), "en")
        self.assertTrue(ev.get("nonfoil"))
        self.assertTrue(ev.get("pixel_dot"))
        self.assertTrue(ev.get("finish_mark_near_number"))

        # 2. Number already present in pass 1 -> fast path skips optional reader.
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=fake_lines(["R 0166", "SPM EN"])), \
                patch.object(footer, "_centered_dot", return_value=True), \
                patch.object(footer, "_optional_collector_lines") as opt_fast:
            ev_fast = footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True,
                                      first_pass_only=True, expected_code="spm")
        opt_fast.assert_not_called()
        self.assertEqual(ev_fast.get("number"), "166")
        self.assertTrue(ev_fast.get("finish_mark_near_number"))

        # 3. Conflicting set in optional reader must never fill number or finish_mark_near_number.
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_lines", side_effect=fake_lines(["SPM EN"])), \
                patch.object(footer, "_centered_dot", return_value=True), \
                patch.object(footer, "_optional_collector_lines", return_value=["R 0166", "DOM • EN"]):
            ev_bad = footer.evidence(b"photo", candidates, CORNERS, registry={}, include_marks=True,
                                     first_pass_only=True, expected_code="spm")
        self.assertNotIn("number", ev_bad)
        self.assertFalse(ev_bad.get("finish_mark_near_number"))
