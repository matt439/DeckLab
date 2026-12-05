"""The optional collector-panel read only supplies choices for the photographed card."""
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from decklab.lib import cards, scan, scan_printing_footer as footer, scan_printing_match


CORNERS = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))


class FooterEvidenceTests(unittest.TestCase):
    def test_a_single_read_can_support_the_original_and_list_printing(self):
        original = {"name": "Test Card", "set": "fdn", "collector_number": "227", "finishes": ["nonfoil", "foil"]}
        reprint = dict(original, set="plst", collector_number="FDN-227")
        paths = []

        def write(photo, corners, path):
            path.write_bytes(b"fixture crop")
            paths.append(path)
            return True

        with patch.object(footer, "_write_panel", side_effect=write), \
                patch.object(footer, "_lines", return_value=["R 0227", "FDN * EN"]) as reader, \
                patch.object(cards, "printings", return_value=[original, reprint]), \
                patch.object(cards, "printing", return_value=reprint), \
                patch.object(cards, "resolve", return_value="Test Card"):
            self.assertEqual(footer.evidence(b"photo", "Test Card", CORNERS), [("fdn", "227"), ("plst", "FDN-227")])
            reader.assert_called_once_with(paths[0])
            self.assertFalse(paths[0].parent.exists())
            for incomplete in (["R 0227"], ["FDN EN"], ["R 0227", "R 0228", "FDN EN"]):
                reader.return_value = incomplete
                self.assertEqual(footer.evidence(b"photo", "Test Card", CORNERS), [])

    def test_only_usable_input_gets_one_native_read_and_timeouts_drop_the_evidence(self):
        with patch.object(footer, "_lines", side_effect=scan.OcrUnavailable("timeout")) as reader:
            for photo, corners in ((b"", CORNERS), (b"photo", None)):
                self.assertEqual(footer.evidence(photo, "Test Card", corners), [])
            reader.assert_not_called()
            with patch.object(footer, "_write_panel", return_value=False):
                self.assertEqual(footer.evidence(b"invalid", "Test Card", CORNERS), [])
            reader.assert_not_called()
            with patch.object(footer, "_write_panel", return_value=True):
                self.assertEqual(footer.evidence(b"photo", "Test Card", CORNERS), [])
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

    def test_camera_image_warps_only_the_collector_region(self):
        if not scan_printing_match.available():
            self.skipTest("printing comparison libraries unavailable")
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
