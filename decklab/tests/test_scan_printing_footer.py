"""The optional collector-panel read only supplies choices for the photographed card."""
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from decklab.lib import scan, scan_frame, scan_printing_footer as footer


CORNERS = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))


class FooterEvidenceTests(unittest.TestCase):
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

    def test_second_contrast_pass_requires_observed_catalogue_letters_and_compatible_number(self):
        codes = [{"set": "dsc"}, {"set": "c20"}]
        with patch.object(footer, "_write_panel", return_value=True), \
                patch.object(footer, "_isolated_panel", return_value=True), patch.object(footer, "_lines") as reader:
            for first, second, expected in (
                    (["R 0253", "OSC • EN"], ["DSC • EN"], {"set": "dsc", "number": "253", "language": "en"}),
                    (["DSC • EN"], ["R 0253", "OSC • EN"], {"set": "dsc", "number": "253", "language": "en"}),
                    (["DSC ★ EN"], ["R 0253"], {"set": "dsc", "number": "253", "language": "en", "foil": True}),
                    (["R 0253", "OSC ★ EN"], ["DSC ★ EN"], {"set": "dsc", "number": "253", "language": "en"}),
                    (["R 0253", "OSC • EN"], ["R 0254", "DSC • EN"], {}),
                    (["C20 • EN"], ["R 0253", "DSC • EN"], {}),
                    (["R 0253", "ABC • EN"], ["R 0253", "DSC • EN"], {})):
                with self.subTest(first=first, second=second):
                    reader.side_effect = [first, second]
                    self.assertEqual(footer.evidence(b"photo", codes, CORNERS, registry={}, include_marks=True),
                                     expected)

    def test_unknown_tesseract_word_is_reread_on_its_own_line_at_native_type_size(self):
        from PIL import Image, ImageDraw

        def panel(photo, corners, path):
            with Image.new("L", (925, 246), "white") as image:
                ImageDraw.Draw(image).rectangle((100, 145, 180, 175), fill="black")
                image.save(path)
            return True

        def recognize(path, *, positions=None, single_line=False):
            if positions is not None:
                positions.append(("OSC", 100, 145, 81, 31))
                return ["R 0253", "OSC • EN"]
            self.assertTrue(single_line)
            with Image.open(path) as image:
                self.assertLess(image.width, 250)
                self.assertLess(image.height, 115)
                self.assertEqual(image.getextrema(), (0, 255))
            return ["DsC-EN"]

        with patch.object(footer, "_write_panel", side_effect=panel), patch.object(footer, "_lines", side_effect=recognize):
            self.assertEqual(footer.evidence(b"photo", [{"set": "dsc"}], CORNERS, registry={}),
                             {"set": "dsc", "number": "253"})

    def test_dark_rim_locates_card_inside_tall_photo_and_ignores_an_unframed_surface(self):
        from PIL import Image, ImageDraw
        with Image.new("RGB", (500, 900), "white") as scene:
            draw = ImageDraw.Draw(scene)
            draw.rectangle((16, 70, 486, 725), fill=(205, 190, 165))
            draw.rectangle((16, 380, 486, 725), fill=(167, 132, 109))
            self.assertIsNone(scan_frame.printed_corners(scene))
            outer = ((64, 185), (422, 178), (419, 678), (72, 682))
            draw.polygon(outer, fill=(30, 30, 29))
            draw.polygon(((78, 198), (409, 192), (405, 645), (86, 649)), fill=(203, 213, 198))
            draw.polygon(((83, 241), (402, 235), (401, 436), (88, 442)), fill=(181, 142, 87))
            actual = scan_frame.printed_corners(scene)
            self.assertIsNotNone(actual)
            for point, expected in zip(actual, outer):
                self.assertAlmostEqual(point[0], expected[0] / scene.width, delta=.025)
                self.assertAlmostEqual(point[1], expected[1] / scene.height, delta=.025)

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
