"""Official SVG fallback admission, provenance and cached reconstruction."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

from scripts.set_models import set_symbol_icon_assets as icons


class SetSymbolIconAssetsTests(unittest.TestCase):
    uri = "https://svgs.scryfall.io/sets/test.svg?123"

    def test_only_accepts_static_set_paths(self):
        self.assertEqual(icons.icon_key(self.uri), "test")
        for uri in ("http://svgs.scryfall.io/sets/test.svg", self.uri.replace("/sets/", "/cards/"),
                    self.uri.replace("scryfall.io/", "scryfall.io.example.com/"),
                    self.uri.replace("test", "../test"), self.uri.replace("?123", "?a=123")):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                icons.icon_key(uri)

    def test_preparation_coalesces_urls_repairs_masks_and_reuses_verified_svg(self):
        mask = Image.new("L", (192, 180), 128)
        with TemporaryDirectory() as tmp, patch.object(icons, "render_icon", return_value=mask) as render:
            directory = Path(tmp)
            with patch.object(icons, "_download", return_value=(b"test SVG", '"abc"')) as fetch:
                first = icons.prepare_icons([self.uri, self.uri.replace("123", "99")], directory)
            label = first["test"]["label"]
            fetch.assert_called_once_with(self.uri, None)
            self.assertEqual(icons.load_icon_mask(label, directory).size, mask.size)
            with patch.object(icons, "_download", side_effect=AssertionError("cache made a request")):
                self.assertEqual(icons.prepare_icons([self.uri], directory), first)
                (directory / "masks" / f"{label}.png").write_bytes(b"broken")
                self.assertEqual(icons.prepare_icons([self.uri], directory), first)
            self.assertEqual(render.call_count, 2)
            self.assertEqual(json.loads((directory / "sources/icon-test.json").read_bytes()), first["test"])
            self.assertTrue((directory / "raw" / (first["test"]["source_sha256"] + ".svg")).is_file())
            with patch.object(icons, "_download", return_value=(None, '"abc"')) as fetch:
                self.assertEqual(icons.prepare_icons([self.uri], directory, refresh=True), first)
                fetch.assert_called_once_with(self.uri, '"abc"')

    def test_new_catalogue_revision_fetches_its_own_bytes_and_provenance(self):
        newer = self.uri.replace("123", "124")
        def render(svg):
            return Image.new("L", (192, 180), svg[0])
        with TemporaryDirectory() as tmp, patch.object(icons, "render_icon", side_effect=render):
            with patch.object(icons, "_download", return_value=(b"old", '"v1"')):
                previous = icons.prepare_icons([self.uri], tmp)["test"]
            with patch.object(icons, "_download", return_value=(b"new", '"v2"')) as download:
                current = icons.prepare_icons([newer], tmp)["test"]
            download.assert_called_once_with(newer, None)
            self.assertEqual(current["uri"], newer)
            self.assertNotEqual(previous["source_sha256"], current["source_sha256"])
            self.assertNotEqual(previous["label"], current["label"])

    def test_missing_catalogue_icon_does_not_block_other_icons_or_retry_in_same_snapshot(self):
        missing_uri = self.uri.replace("test", "absent")
        def download(uri, etag):
            if uri == missing_uri:
                raise HTTPError(uri, 404, "Missing", {}, BytesIO())
            return b"a valid icon", None

        with TemporaryDirectory() as tmp, patch.object(icons, "_download", side_effect=download) as fetch:
            with patch.object(icons, "render_icon", return_value=Image.new("L", (192, 100), 255)):
                self.assertEqual(set(icons.prepare_icons([missing_uri, self.uri], tmp)), {"test"})
            self.assertEqual(icons.prepare_icons([missing_uri], tmp), {})
            self.assertEqual(fetch.call_count, 2)
            reason = json.loads((Path(tmp) / "sources/missing-absent.json").read_text())
            self.assertEqual(reason, {"uri": missing_uri, "http_status": 404})

    def test_renderer_keeps_white_and_transparent_holes(self):
        try:
            import resvg_py
        except ImportError:
            self.skipTest("Optional SVG preparation requires resvg-py")
        if resvg_py.__version__ != "0.5.0":
            self.skipTest("Optional SVG preparation requires resvg-py==0.5.0")
        svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">
        <path fill-rule="evenodd" d="M0 0h20v20H0z M12 5h4v10h-4z"/>
        <rect fill="white" x="4" y="5" width="4" height="10"/></svg>"""
        mask = icons.render_icon(svg)
        self.assertEqual(mask.size, (192, 192))
        self.assertEqual([mask.getpixel((x, 96)) for x in (20, 58, 96, 134)], [255, 0, 255, 0])
