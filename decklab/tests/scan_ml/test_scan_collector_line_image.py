"""Source pixels and OCR failures in the automatic collector-line reader."""
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from decklab.lib.scan.eval import collector_line as line, ocr as scan


PAPER = {("tst", "42"): {"set": "tst", "collector_number": "42"}}
GUIDE = [[0, 0], [1, 0], [1, 1], [0, 1]]


def _photo(sideways=False):
    from PIL import Image, ImageDraw

    photo = Image.new("L", (360, 504))
    # The broad footer retains original gray levels. The right-hand patch
    # checks the card orientation independently of our tightly sampled rows.
    draw = ImageDraw.Draw(photo)
    draw.rectangle((25, 470, 55, 478), fill=160)
    draw.rectangle((240, 470, 270, 478), fill=220)
    if sideways:
        photo = photo.transpose(Image.Transpose.ROTATE_270)
    encoded = BytesIO()
    photo.save(encoded, "PNG")
    return encoded.getvalue()


class CollectorLineImageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(line.models, "COLLECTOR_MODEL", None))
        old_key, old_reader = getattr(line, "_loaded_key", None), getattr(line, "_reader", None)

        def _restore():
            line._loaded_key = old_key
            line._reader = old_reader

        self.addCleanup(_restore)

    def test_reads_the_same_bottom_strip_when_the_camera_turns(self):
        from PIL import Image, ImageChops, ImageStat

        broad = []

        def recognize(path):
            with Image.open(path) as panel:
                if panel.width > 1000:
                    broad.append(panel.copy())
                    return ["C 0042", "TST EN"]
            return []

        with patch.object(line.printing_footer, "_lines", side_effect=recognize) as reader:
            for sideways, corners in ((False, GUIDE), (True, GUIDE[1:] + GUIDE[:1])):
                result = line.read(_photo(sideways), corners, PAPER, {})
                self.assertEqual(result, {"set": "tst", "number": "42", "language": "en"})
            self.assertEqual(reader.call_count, 4)
        self.assertEqual(len(broad), 2)
        self.assertGreater(broad[0].getextrema()[1], 200)
        # Bicubic pixel centres can vary by one input pixel after a quarter turn.
        self.assertLess(ImageStat.Stat(ImageChops.difference(*broad)).mean[0], 1)

    def test_absent_or_clipped_number_rows_do_not_supply_ocr(self):
        # The visible upper card and title can still form a strong art match.
        # Here the actual lower collector rows fall beyond the camera image.
        clipped = [[0, .10], [1, .10], [1, 1.1], [0, 1.1]]
        with patch.object(line.printing_footer, "_lines") as reader:
            for corners in (None, clipped, GUIDE[::-1], [[0, 0]]):
                self.assertEqual(line.read(_photo(), corners, PAPER, {}), {})
            self.assertEqual(line.read(b"invalid", GUIDE, PAPER, {}), {})
            reader.assert_not_called()

    def test_failed_second_read_keeps_this_exposure_unresolved(self):
        with patch.object(line.printing_footer, "_lines",
                          side_effect=[["C 0042", "TST EN"], scan.OcrUnavailable("unavailable")]):
            self.assertEqual(line.read(_photo(), GUIDE, PAPER, {}), {})

    def test_readable_geometry_with_blank_crops_keeps_the_validated_native_pair(self):
        native = {"set": "tst", "number": "42", "language": "en"}
        with patch.object(line.printing_footer, "_lines", return_value=[]):
            self.assertEqual(line.read(_photo(), GUIDE, PAPER, {}, native=native), native)
            self.assertEqual(line.read(_photo(), None, PAPER, {}, native=native), {})

    def test_optional_model_reads_one_exposure_and_can_dispute_a_native_pair(self):
        with patch.object(line, "_optional_lines", return_value=["C0042", "TSTEN"]) as learned, \
                patch.object(line.printing_footer, "_lines", side_effect=[[], [], [], ["C 0043"]]):
            image = _photo()
            self.assertEqual(line.read(image, GUIDE, PAPER, {}),
                             {"set": "tst", "number": "42", "language": "en"})
            self.assertEqual(line.read(image, GUIDE, PAPER, {}), {"conflict": True})
            self.assertEqual(learned.call_args.args, (image, GUIDE))

    def test_model_is_loaded_once_and_a_failed_inference_keeps_native_ocr(self):
        with TemporaryDirectory() as temp:
            model = Path(temp) / "collector.onnx"
            model.write_bytes(b"stub")
            self.enterContext(patch.object(line.models, "COLLECTOR_MODEL", model))
            self.enterContext(patch.object(line.models, "COLLECTOR_SIZE", 4))
            initialize = self.enterContext(patch.object(line.field_reader, "PaddleReader"))
            decode = self.enterContext(patch.object(line.field_reader, "read_fields", side_effect=RuntimeError))
            self.enterContext(patch.object(line.printing_footer, "_lines", return_value=["C 0042", "TST EN"]))
            for _ in range(2):
                self.assertEqual(line.read(_photo(), GUIDE, PAPER, {}), {"set": "tst", "number": "42", "language": "en"})
            initialize.assert_called_once_with(model)
            self.assertEqual(decode.call_count, 2)
            model.write_bytes(b"partial")
            self.assertEqual(line._optional_lines(_photo(), GUIDE), [])
            self.assertEqual(decode.call_count, 2)

    def test_only_unresolved_readings_reach_the_fraction_fallback(self):
        resolve = Mock(return_value={})
        with patch.object(line.printing_footer, "_lines",
                          side_effect=[["C 0042"], ["C 0043", "TST EN"], ["042/301 R"], []]):
            self.assertEqual(line.read(_photo(), GUIDE, PAPER, {}, on_unresolved=resolve), {"conflict": True})
            resolve.assert_not_called()
            self.assertEqual(line.read(_photo(), GUIDE, PAPER, {}, on_unresolved=resolve), {})
            resolve.assert_called_once_with([["042/301 R"], []], PAPER, {})


if __name__ == "__main__":
    unittest.main()
