"""Geometry labels, severity and projected corners describe the generated input pixels."""
import random
import unittest

from PIL import Image, ImageDraw

from scripts.set_models.set_dataset_geometry import rectification


class SetDatasetGeometryTests(unittest.TestCase):
    def setUp(self):
        self.size = (128, 48)
        self.patch = Image.new("RGB", self.size, (10, 18, 24))
        draw = ImageDraw.Draw(self.patch)
        draw.rectangle((10, 9, 117, 38), fill=(54, 140, 40))
        draw.rectangle((61, 21, 66, 26), fill=(240, 15, 22))

    def warp(self, index, label="con", split="train"):
        return rectification(self.patch, "code", split, label, index, random.Random(index))

    def test_sampling_is_reproducible_and_stratified_by_camera_condition(self):
        for condition in range(8):
            seen = set()
            signed = {"roll": set(), "shift": set(), "scale": set(), "shear": set(), "keystone": set()}
            for block in range(18):
                index = 8*block + condition
                image, row = self.warp(index)
                kind, params = row["geometry"], row["geometry_params"]
                self.assertEqual((image.mode, image.size), ("RGB", self.size))
                seen.add(kind)
                if kind in signed:
                    value = {"roll": params["roll_deg"], "shift": params["shift_px"][0],
                             "scale": params["scale"]-1, "shear": params["shear"][0],
                             "keystone": params["keystone"][0]}[kind]
                    signed[kind].add(value > 0)
            self.assertEqual(seen, {"centered", "roll", "shift", "scale", "shear", "keystone",
                                    "compound", "clip-x", "clip-y"})
            self.assertTrue(all(values == {True, False} for values in signed.values()))
        first, row = self.warp(3)
        repeat, other_row = self.warp(3)
        self.assertEqual(first.tobytes(), repeat.tobytes())
        self.assertEqual(row, other_row)
        self.assertTrue(any(self.warp(i)[1] != self.warp(i, split="validation")[1] for i in range(18)))

    def test_diagnostic_projection_agrees_with_pixels_after_warp(self):
        for i in range(36):
            image, metadata = self.warp(8*i)
            params = metadata["geometry_params"]
            self.assertEqual(params["source_corners"], [[0, 0], [128, 0], [128, 48], [0, 48]])
            a, b, c, d = params["projected_corners"]
            # A homography maps the source center to the intersection of the two diagonals.
            u, v = (c[0]-a[0], c[1]-a[1]), (d[0]-b[0], d[1]-b[1])
            fraction = ((b[0]-a[0])*v[1] - (b[1]-a[1])*v[0]) / (u[0]*v[1]-u[1]*v[0])
            x, y = a[0]+fraction*u[0], a[1]+fraction*u[1]
            red = image.getchannel("R").point(lambda value: 255 if value > 165 else 0).getbbox()
            self.assertIsNotNone(red)
            self.assertAlmostEqual((red[0]+red[2])/2, x, delta=1.2)
            self.assertAlmostEqual((red[1]+red[3])/2, y, delta=1.2)
            if metadata["geometry"] == "centered":
                self.assertEqual(image.tobytes(), self.patch.tobytes())
                self.assertEqual(params["projected_corners"], params["source_corners"])

    def test_edge_clips_keep_positive_evidence_and_only_unknown_can_lose_target(self):
        clipped = set()
        for index in range(80):
            image, metadata = self.warp(index)
            geometry = metadata["geometry"]
            if geometry in ("clip-x", "clip-y"):
                green = image.getchannel("G").point(lambda value: 255 if value >= 75 else 0)
                self.assertGreater(green.histogram()[255], 108*30*.64)
                x1, y1, x2, y2 = green.getbbox()
                if ((geometry == "clip-x" and (x1 == 0 or x2 == 128))
                        or (geometry == "clip-y" and (y1 == 0 or y2 == 48))):
                    clipped.add(geometry)
            _, absent = self.warp(index, "_absent")
            self.assertIn(absent["geometry_severity"], {"none", "mild"})
        self.assertEqual(clipped, {"clip-x", "clip-y"})
        missed = set()
        for i in range(11):
            image, metadata = self.warp(i*8, "_unreadable")
            if metadata["geometry_severity"] == "unrecoverable":
                self.assertLess(image.getchannel("R").getextrema()[1], 165)
                missed.add(metadata["geometry"])
        self.assertEqual(missed, {"missed", "wrong-corner"})
