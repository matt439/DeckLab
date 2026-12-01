"""Saved and staged accessory picture access through the disposable HTTP server."""
import json
import shutil
from unittest import mock

from decklab.lib import access, config
from decklab.tests.test_server import SCRIPT, ServerTestCase


class AccessoryImageTests(ServerTestCase):
    """/accessory-img/: a picture accessories.csv names, or a staged one."""

    def setUp(self):
        from decklab.lib import accessories, accessory_fetch
        from decklab.tests.test_accessory_fetch import jpeg, png
        self.images = self.box.magic / "accessories" / "images"
        self.images.mkdir(parents=True, exist_ok=True)
        staged = self.box.data / "accessories" / "staged"
        for target, name, value in ((accessories, "PATH", self.box.magic / "accessories.csv"),
                                    (accessories, "IMAGES", self.images),
                                    (accessory_fetch, "STAGED", staged)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.png = png()
        (self.images / "dragon-shield-matte-black.png").write_bytes(self.png)
        (self.images / "orphan.png").write_bytes(self.png)
        (self.images / "fake.png").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
        (self.box.magic / "accessories.csv").write_text(
            ",".join(accessories.FIELDS) + "\n"
            "dragon-shield-matte-black,sleeves,home,Dragon Shield,Matte,black,100,,dragon-shield-matte-black.png,,,,\n"
            "fake,sleeves,home,,Fake,,1,,fake.png,,,,\n", encoding="utf-8")
        self.jpeg = jpeg()
        self.token = accessory_fetch.stage(self.jpeg, "jpg")
        self.addCleanup(shutil.rmtree, self.box.magic / "accessories", True)
        self.addCleanup(shutil.rmtree, staged, True)
        self.addCleanup((self.box.magic / "accessories.csv").unlink, missing_ok=True)

    def url(self, name="dragon-shield-matte-black.png", data=None):
        """The current picture-address epoch, distinct from the old cacheable URL."""
        from decklab.lib import accessories
        from decklab.lib.inventory.model import ImageMeta
        return f"/accessory-img/{name}?v={accessories.image_version(ImageMeta.of(name, self.png if data is None else data))}"

    def test_a_listed_picture(self):
        status, headers, body = self.request("GET", self.url())
        self.assertEqual((status, body), (200, self.png))
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        # Private: whether a picture may be seen depends on who asks, so no shared cache may keep it.
        self.assertEqual(headers["Cache-Control"], "private, no-cache")
        self.assertIn("ETag", headers)
        self.assertEqual(self.request("HEAD", self.url())[:3:2], (200, b""))

    def test_public_picture_revalidation_checks_permission_before_returning_304(self):
        from decklab.lib.api import guard
        headers = {"X-Deck-Lab-Viewer": "user1"}
        switches = {("home", "accessories"): {}}
        with mock.patch.object(guard, "visibility", return_value=switches):
            status, reply, body = self.request("GET", self.url(), headers=headers)
            self.assertEqual((status, body), (200, self.png))
            headers["If-None-Match"] = reply["ETag"]
            for method in ("GET", "HEAD"):
                with self.subTest(method=method, public=True):
                    status, reply, body = self.request(method, self.url(), headers=headers)
                    self.assertEqual((status, body, reply["Cache-Control"]), (304, b"", "private, no-cache"))
            switches.clear()
            switches[("user1", "accessories")] = {}  # A legacy switch cannot publish the collection.
            for method in ("GET", "HEAD"):
                with self.subTest(method=method, public=False):
                    status, reply, body = self.request(method, self.url(), headers=headers)
                    self.assertEqual(status, 403)
                    self.assertNotIn("ETag", reply)
                    self.assertNotEqual(body, self.png)

    def test_v_is_required_and_must_be_the_pictures(self):
        # Without v, or with another picture's, an address names no picture (the edge-cache rule).
        for path in ("/accessory-img/dragon-shield-matte-black.png",
                     "/accessory-img/dragon-shield-matte-black.png?v=0123abcd"):
            with self.subTest(path=path):
                self.assertError(path, 404)
        self.assertError("/accessory-img/dragon-shield-matte-black.png?v=0123abc", 400)

    def test_private_home_picture_as_collector_script_secondary_and_visitor(self):
        url = self.url()
        for viewer, script, expected in ((None, True, 200), ("matt", False, 200),
                                         ("user1", False, 403), (None, False, 403)):
            for method in ("GET", "HEAD"):
                with self.subTest(viewer=viewer, script=script, method=method):
                    headers = {"X-Deck-Lab-Viewer": viewer} if viewer else {}
                    status, reply, body = self.request(method, url, headers=headers, script=script)
                    self.assertEqual(status, expected)
                    if expected == 200:
                        self.assertEqual(body, self.png if method == "GET" else b"")
                        self.assertEqual(int(reply["Content-Length"]), len(self.png))
                    else:
                        self.assertNotIn("ETag", reply)
                        self.assertNotEqual(body, self.png)
        listed = self.get_json("/api/accessories", headers={"X-Deck-Lab-Viewer": "matt"})
        self.assertEqual({row["id"] for row in listed["items"]}, {"fake", "dragon-shield-matte-black"})
        self.assertError("/api/accessories", 403, headers={"X-Deck-Lab-Viewer": "user1"})

    def test_tunnel_login_cannot_revalidate_another_collectors_picture(self):
        from decklab.tests.test_access import AUD, TEAM, Fetcher, claims, token
        from decklab.tests.test_server_access import HOSTS, PROFILES
        verifier = access.Verifier(TEAM, AUD, fetch=Fetcher(), clock=lambda: 1_800_000_000, profiles=lambda: PROFILES)
        etag = self.request("GET", self.url(), headers={"X-Deck-Lab-Viewer": "matt"})[1]["ETag"]
        headers = {"Host": HOSTS[0], "If-None-Match": etag, "X-Deck-Lab-Viewer": "matt", **SCRIPT}
        with mock.patch.multiple(self.httpd, access=verifier, remote=True, tunnel_hosts=frozenset(HOSTS)):
            for signed_in in (False, True):
                if signed_in:
                    headers["Cf-Access-Jwt-Assertion"] = token(claims(email="user1@example.com"))
                for method in ("GET", "HEAD"):
                    with self.subTest(method=method, signed_in=signed_in):
                        status, reply, body = self.request(method, self.url() + "&viewer=matt", headers=headers)
                        self.assertEqual(status, 403)
                        self.assertNotIn("ETag", reply)
                        self.assertNotEqual(body, self.png)

    def test_an_img_names_its_viewer_in_the_address(self):
        # A browser image names the viewer in its URL. A personal account must use the tunnel.
        original = config.CONFIG_FILE.read_text(encoding="utf-8")
        self.addCleanup(config.CONFIG_FILE.write_text, original, encoding="utf-8")
        settings = json.loads(original)
        settings["profiles"].append({"id": "user2", "name": "User2", "space": "user2"})
        config.CONFIG_FILE.write_text(json.dumps(settings), encoding="utf-8")
        picture, staged = self.url(), f"/accessory-img/staged/{self.token}.jpg"
        for path, viewer, status in ((picture, None, 403), (picture, "user1", 403), (picture, "matt", 200),
                                     (picture, "user2", 403), (staged, None, 403), (staged, "user1", 403),
                                     (staged, "matt", 200), (staged, "user2", 403)):
            with self.subTest(path=path, viewer=viewer):
                url = path if viewer is None else f"{path}{'&' if '?' in path else '?'}viewer={viewer}"
                got, _, body = self.request("GET", url, script=False)
                self.assertEqual(got, status, body[:200])
        status, _, body = self.request("GET", "/accessory-img/missing.png?v=0123abcd&viewer=user2")
        # Before the name is looked at; outside /api/ the refusal is a short page (Refused).
        self.assertEqual(status, 403)
        self.assertIn(access.SIGN_IN_OUTSIDE.encode(), body)
        self.assertEqual(self.request("GET", picture + "&viewer=matt", headers={"X-Deck-Lab-Viewer": "user1"})[0], 403)
        self.assertEqual(self.request("GET", picture + "&viewer=user1", headers={"X-Deck-Lab-Viewer": "matt"})[0], 200)
        self.assertEqual(self.request("GET", staged + "?viewer=user1",
                                      headers={"X-Deck-Lab-Viewer": "user2"})[0], 403)
        self.assertError(picture + "&viewer=user1&viewer=matt", 400)
        self.assertError(staged + "?viewer=user1&v=1", 400)

    def test_a_staged_picture(self):
        status, headers, body = self.request("GET", f"/accessory-img/staged/{self.token}.jpg")
        self.assertEqual((status, body), (200, self.jpeg))
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_refusals(self):
        for path in ("/accessory-img/orphan.png", "/accessory-img/fake.png", "/accessory-img/missing.png",
                     self.url("orphan.png"), self.url("fake.png", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
                     "/accessory-img/dragon-shield-matte-black.gif", "/accessory-img/dragon-shield-matte-black.svg",
                     "/accessory-img/..", "/accessory-img/..%2faccessories.csv",
                     "/accessory-img/%2e%2e%2f%2e%2e%2fconfig.json", "/accessory-img/x%2fdragon-shield-matte-black.png",
                     "/accessory-img/Dragon-Shield-Matte-Black.png", "/accessory-img/", "/accessory-img",
                     f"/accessory-img/staged/{self.token}.png", f"/accessory-img/staged/{'0' * 32}.jpg",
                     f"/accessory-img/staged/..%2f{self.token}.jpg", "/accessory-img/other/x.png",
                     "/accessory-img/staged/x/y.png"):
            with self.subTest(path=path):
                self.assertError(path, 404)
        for path in ("/accessory-img/dragon-shield-matte-black.png?size=big",
                     "/accessory-img/dragon-shield-matte-black.png?v=1&v=2",
                     "/accessory-img/dragon-shield-matte-black.png?v=<script>",
                     f"/accessory-img/staged/{self.token}.jpg?v=1"):
            with self.subTest(path=path):
                self.assertError(path, 400)
        for method in ("PUT", "POST", "DELETE"):
            with self.subTest(method=method):
                self.assertError("/accessory-img/dragon-shield-matte-black.png", 405, method, b"x")
