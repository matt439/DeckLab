"""Replay collector evidence belongs to the original photographed exposure."""
import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from decklab.lib.scan.eval import field_reader as fields


def _has_cv_numpy():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


class CollectorLiteralTests(unittest.TestCase):
    def test_literal_numerator_retains_its_position(self):
        for line, expected in (("0165/302 C", "165"), ("R 0042", "42"), ("R 0166.", "166"), ("000/300", "0"),
                               ("/302", ""), ("R /302", ""), ("402A", ""), ("12345", ""),
                               ("C19 EN", ""), ("M21 • DE", ""), ("C19  EN Artist", "")):
            with self.subTest(line=line):
                self.assertEqual(fields.literal_value("number", line), expected)
        self.assertEqual(fields.literal_value("code", "C19 • EN"), "c19")
        self.assertEqual(fields.literal_value("code", "C19EN"), "c19")

    def test_rejects_a_substituted_model_before_loading_a_runtime(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "unrelated.onnx"
            path.write_bytes(b"other model")
            with self.assertRaisesRegex(ValueError, "pinned"):
                fields.PaddleReader(path)


@unittest.skipUnless(_has_cv_numpy(), "optional OpenCV collector-line geometry")
class FieldGeometryTests(unittest.TestCase):
    @staticmethod
    def photo(size=(800, 1117)):
        with Image.new("RGB", size, (30, 30, 30)) as image:
            output = BytesIO()
            image.save(output, "PNG")
            return output.getvalue()

    def test_same_photo_reread_preserves_source_hash_and_located_raw_outputs(self):
        photo = self.photo()
        reader = Mock()
        reader.read.side_effect = [("0165/302 R", .97), ("C19 EN", .86)] * 2
        crop = fields.read_fields(photo, None, reader, geometry="crop")
        corners = [[0, 0], [799/800, 0], [799/800, 1116/1117], [0, 1116/1117]]
        detected = fields.read_fields(photo, corners, reader, geometry="artwork")
        self.assertEqual(crop["corners"], corners)
        self.assertEqual(detected["corners"], corners)
        self.assertEqual(crop["fields"], detected["fields"])
        self.assertEqual(crop["frame_sha256"], hashlib.sha256(photo).hexdigest())
        self.assertEqual(crop["frame_sha256"], detected["frame_sha256"])
        number, code = (crop["fields"][key] for key in ("number", "code"))
        self.assertEqual((number["value"], number["text"], number["confidence"]), ("165", "0165/302 R", .97))
        self.assertEqual(code["value"], "c19")
        for item in (number, code):
            for x, y in item["source_quad"]:
                self.assertTrue(35 < x < 168 and 1025 <= y < 1100)
        self.assertLess(number["source_quad"][0][1], code["source_quad"][0][1])

    def test_oriented_corner_order_locates_a_sideways_footer_in_the_original_pixels(self):
        photo = self.photo((1117, 800))
        reader = Mock()
        reader.read.return_value = ("", 0.)
        side = [[0, 799/800], [0, 0], [1116/1117, 0], [1116/1117, 799/800]]
        result = fields.read_fields(photo, side, reader, geometry="labelled")
        self.assertEqual(result["corners"], side)
        self.assertEqual(set(result["fields"]), {"number", "code"})
        for x, y in result["fields"]["code"]["source_quad"]:
            self.assertTrue(1025 < x < 1100 and 646 < y < 766)

    def test_two_rows_follow_printed_ink_at_different_footer_heights(self):
        import numpy as np

        for top in (1042, 1061):
            with self.subTest(top=top), Image.new("RGB", (800, 1117), "black") as image:
                draw = ImageDraw.Draw(image)
                for x in range(55, 96, 8):
                    draw.rectangle((x, top-4, x+3, top+4), fill="red")
                    draw.rectangle((x, top+16, x+3, top+24), fill="blue")
                output = BytesIO()
                image.save(output, "PNG")
                reader = Mock()
                reader.read.return_value = ("", 0.)
                fields.read_fields(output.getvalue(), None, reader, geometry="crop")
                number, code = (call.args[0] for call in reader.read.call_args_list)
                self.assertGreater(np.count_nonzero(number[:, :, 2] > 200), 100)
                self.assertFalse((number[:, :, 0] > 200).any())
                self.assertGreater(np.count_nonzero(code[:, :, 0] > 200), 100)
                self.assertFalse((code[:, :, 2] > 200).any())

    def test_large_original_keeps_more_row_pixels_than_the_historical_benchmark(self):
        reader = Mock()
        reader.read.return_value = ("", 0.)
        fields.read_fields(self.photo((1600, 2234)), None, reader, geometry="crop")
        self.assertEqual(reader.read.call_args_list[0].args[0].shape[:2], (42, 256))

    def test_missing_folded_or_clipped_original_never_reads_padding(self):
        reader = Mock()
        photo = self.photo()
        for corners in (None, [(0, 0), (0, 0)], [(0, 0), (1, 1), (1, 0), (0, 1)],
                        [(0, .1), (1, .1), (1, 1.1), (0, 1.1)]):
            self.assertEqual(fields.read_fields(photo, corners, reader, geometry="artwork")["fields"], {})
        invalid = fields.read_fields(b"broken", None, reader, geometry="crop")
        self.assertIsNone(invalid["corners"])
        self.assertEqual(invalid["fields"], {})
        reader.read.assert_not_called()
        reader.read.return_value = ("100", .9)
        clipped = [(0, .055), (1, .055), (1, 1.055), (0, 1.055)]
        partial = fields.read_fields(photo, clipped, reader, geometry="artwork")
        self.assertEqual(set(partial["fields"]), {"number"})
        self.assertEqual(partial["corners"], [list(xy) for xy in clipped])

    def test_dark_stock_filter_ignores_bright_rules_box_above_collector_rows(self):
        import numpy as np

        with Image.new("RGB", (800, 1117), "black") as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((45, 1020, 220, 1046), fill="white")  # bright rules box edge above footer
            for x in range(55, 96, 8):
                draw.rectangle((x, 1052, x + 3, 1060), fill="red")
                draw.rectangle((x, 1072, x + 3, 1080), fill="blue")
            output = BytesIO()
            image.save(output, "PNG")
            reader = Mock()
            reader.read.return_value = ("", 0.)
            fields.read_fields(output.getvalue(), None, reader, geometry="crop")
            number, code = (call.args[0] for call in reader.read.call_args_list)
            self.assertGreater(np.count_nonzero(number[:, :, 2] > 200), 100)
            self.assertGreater(np.count_nonzero(code[:, :, 0] > 200), 100)

    def test_opencv_decode_matches_pillow_fallback_and_rejects_tiny_images(self):
        from unittest import mock

        import cv2
        import numpy as np

        with Image.new("RGB", (800, 1117), (15, 90, 210)) as img:
            png_buf, jpg_buf = BytesIO(), BytesIO()
            img.save(png_buf, "PNG")
            img.save(jpg_buf, "JPEG", quality=95)
        png, jpg = png_buf.getvalue(), jpg_buf.getvalue()

        fast_png = fields._decode_bgr(png, cv2, np)
        with mock.patch.object(cv2, "imdecode", return_value=None):
            pil_png = fields._decode_bgr(png, cv2, np)
        np.testing.assert_array_equal(fast_png, pil_png)
        self.assertEqual(fast_png[0, 0].tolist(), [210, 90, 15])

        fast_jpg = fields._decode_bgr(jpg, cv2, np)
        with mock.patch.object(cv2, "imdecode", side_effect=cv2.error("bad")):
            pil_jpg = fields._decode_bgr(jpg, cv2, np)
        self.assertEqual(fast_jpg.shape, pil_jpg.shape)
        self.assertLessEqual(int(np.max(np.abs(fast_jpg.astype(int) - pil_jpg.astype(int)))), 2)

        reader = Mock()
        reader.read.side_effect = [("0165/302 R", .97), ("C19 EN", .86)] * 2
        fast_out = fields.read_fields(png, None, reader, geometry="crop")
        with mock.patch.object(cv2, "imdecode", return_value=None):
            pil_out = fields.read_fields(png, None, reader, geometry="crop")
        self.assertEqual(fast_out["fields"], pil_out["fields"])

        tiny = self.photo((32, 32))
        tiny_reader = Mock()
        self.assertEqual(fields.read_fields(tiny, None, tiny_reader, geometry="crop")["fields"], {})
        tiny_reader.read.assert_not_called()
