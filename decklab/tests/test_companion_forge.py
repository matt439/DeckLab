"""Tests for Zero-JDK prebuilt simjar, zero-DB Forge decoupling, presets/installers,
and the zero-EDHREC starter gauntlet builder.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_companion_forge
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from decklab.lib import cards, forge, gauntlet
from decklab.lib.forge import field, field_policy_overlay, install, presets, simjar
from decklab.lib.gauntlet import catalogue, pod_lineups, sample, starter
from decklab.tests import test_forge_simjar as simjar_fixtures
from decklab.tests.gauntlet_sources_support import GAUNTLET, GauntletCase, fake_limits
from scripts import build_simjar as build_simjar_cli

EXE = ".exe" if os.name == "nt" else ""
QUEST = GAUNTLET / "quest"


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers or {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


def _make_zip_bytes(entries, symlinks=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
        for name, target in symlinks:
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, target)
    return buf.getvalue()


class PrebuiltSimjarTests(simjar_fixtures.SimjarCase):
    """Prebuilt decklab-sim.jar verification, JRE-only readiness/loading, and build_prebuilt."""

    def setUp(self):
        super().setUp()
        simjar._prebuilt.clear()
        self.addCleanup(simjar._prebuilt.clear)
        self.bundled_dir = self.tmp / "bundled-prebuilt"
        p = mock.patch.object(simjar, "PREBUILT_DIR", self.bundled_dir)
        p.start()
        self.addCleanup(p.stop)
        self.jre = self.tmp / "jre" / "bin"
        self.jre.mkdir(parents=True)
        (self.jre / f"java{EXE}").write_bytes(b"")
        self.jre_java = str(self.jre / f"java{EXE}")

    def _build_prebuilt_into(self, out_dir):
        return simjar.build_prebuilt(self.forge_dir, out_dir, java=self.java)

    def test_build_prebuilt_writes_jar_and_manifest_schema(self):
        out_dir = self.tmp / "out"
        result = self._build_prebuilt_into(out_dir)
        jar_path = out_dir / simjar.PREBUILT_JAR
        manifest_path = out_dir / simjar.PREBUILT_MANIFEST
        self.assertTrue(jar_path.is_file())
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["format"], 1)
        self.assertEqual(manifest["source_sha256"], self.sha())
        self.assertEqual(manifest["forge_version"], "2.0.15")
        self.assertEqual(manifest["forge_build"], "2.0.15-SNAPSHOT-09.28")
        self.assertEqual(manifest["forge_patches"], simjar_fixtures.PATCHES)
        self.assertEqual(manifest["classes"], list(simjar.CLASSES))
        self.assertEqual(manifest["jar_sha256"], hashlib.sha256(jar_path.read_bytes()).hexdigest())
        self.assertEqual(result["jar"], str(jar_path.resolve()))
        self.assertEqual(result["manifest"], str(manifest_path.resolve()))
        self.assertEqual(result["source_sha256"], manifest["source_sha256"])

    def test_jre_only_readiness_and_card_log_with_prebuilt_beside_forge(self):
        # Without prebuilt JAR, JRE-only fails with NO_JDK.
        forge_jar = self.forge_dir / simjar_fixtures.JAR_NAME
        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                         {"ready": False, "problem": simjar.NO_JDK})
        self.assertEqual(simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15"),
                         {"ready": False, "problem": simjar.NO_JDK})

        # Build prebuilt JAR right beside the Forge install (<forge_dir>/decklab-sim.jar).
        self._build_prebuilt_into(self.forge_dir)
        self.builds.clear()

        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                         {"ready": True, "problem": None})
        found = simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15")
        self.assertEqual(found, {
            "ready": True,
            "jar": str((self.forge_dir / simjar.PREBUILT_JAR).resolve()),
            "main": simjar.MAIN,
            "add_opens": simjar_fixtures.FLAGS,
            "game_patches": ["attack-requirements-in-order-1", "deck-order-1"],
            "pilot_switches": ["aisim-hybrid-1", "team-pump-1"],
        })
        self.assertEqual(self.builds, [])

    def test_prebuilt_candidate_locations_data_and_bundled_and_meipass(self):
        forge_jar = self.forge_dir / simjar_fixtures.JAR_NAME
        # Candidate 2: DATA/forge/prebuilt/decklab-sim.jar (self.data / "prebuilt")
        data_prebuilt = self.data / "prebuilt"
        self._build_prebuilt_into(data_prebuilt)
        found = simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15")
        self.assertTrue(found["ready"])
        self.assertEqual(found["jar"], str((data_prebuilt / simjar.PREBUILT_JAR).resolve()))
        shutil.rmtree(data_prebuilt)

        # Candidate 3a: Bundled PREBUILT_DIR
        self._build_prebuilt_into(self.bundled_dir)
        found = simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15")
        self.assertTrue(found["ready"])
        self.assertEqual(found["jar"], str((self.bundled_dir / simjar.PREBUILT_JAR).resolve()))
        shutil.rmtree(self.bundled_dir)

        # Candidate 3b: Frozen PyInstaller sys._MEIPASS
        meipass = self.tmp / "meipass"
        frozen_dir = meipass / "decklab" / "lib" / "forge" / "prebuilt"
        self._build_prebuilt_into(frozen_dir)
        with mock.patch.object(sys, "_MEIPASS", str(meipass), create=True):
            self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                             {"ready": True, "problem": None})
            found = simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15")
            self.assertTrue(found["ready"])
            self.assertEqual(found["jar"], str((frozen_dir / simjar.PREBUILT_JAR).resolve()))

    def test_prebuilt_rejected_when_source_or_patches_or_jar_sha_mismatch(self):
        forge_jar = self.forge_dir / simjar_fixtures.JAR_NAME
        self._build_prebuilt_into(self.forge_dir)
        self.assertTrue(simjar.readiness(self.jre_java, "2.0.15", forge_jar)["ready"])

        # 1. Source change invalidates prebuilt JAR.
        self.source.write_text("class DeckLabSim { int edited; }\n", encoding="utf-8")
        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                         {"ready": False, "problem": simjar.NO_JDK})
        self.assertEqual(simjar.card_log(self.jre_java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15"),
                         {"ready": False, "problem": simjar.NO_JDK})
        # Restore original source
        self.source.write_text("class DeckLabSim {}\n", encoding="utf-8")
        self.assertTrue(simjar.readiness(self.jre_java, "2.0.15", forge_jar)["ready"])

        # 2. Tampered JAR bytes (SHA-256 mismatch) invalidates prebuilt JAR.
        prebuilt_jar = self.forge_dir / simjar.PREBUILT_JAR
        orig_bytes = prebuilt_jar.read_bytes()
        simjar_fixtures.write_jar(prebuilt_jar, names=[*simjar.CLASSES, "decklab/Extra.class"])
        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                         {"ready": False, "problem": simjar.NO_JDK})
        prebuilt_jar.write_bytes(orig_bytes)
        simjar._prebuilt.clear()
        self.assertTrue(simjar.readiness(self.jre_java, "2.0.15", forge_jar)["ready"])

        # 3. Changed Forge jar patches invalidates prebuilt JAR, while JDK still falls back cleanly.
        simjar_fixtures.write_jar(
            forge_jar,
            manifest=simjar_fixtures.FORGE_MANIFEST,
            patch_list=simjar_fixtures.PATCH_LIST.replace("deck-order-1", "deck-order-2"),
        )
        stat = forge_jar.stat()
        os.utime(forge_jar, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15", forge_jar),
                         {"ready": False, "problem": simjar.NO_JDK})
        # With full JDK, falls back to local javac compilation.
        self.builds.clear()
        fallback = simjar.card_log(self.java, self.forge_dir, simjar_fixtures.JAR_NAME, "2.0.15")
        self.assertTrue(fallback["ready"])
        self.assertEqual(self.builds, ["2.0.15"])
        self.assertNotEqual(fallback["jar"], str(prebuilt_jar.resolve()))

    def test_build_simjar_cli_script(self):
        out_dir = self.tmp / "cli-out"
        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            code = build_simjar_cli.main([
                "--forge-dir", str(self.forge_dir),
                "--out", str(out_dir),
                "--java", self.java,
                "--json",
            ])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["forge_version"], "2.0.15")
        self.assertTrue(Path(payload["jar"]).is_file())
        self.assertTrue(Path(payload["manifest"]).is_file())

    def test_build_prebuilt_errors_and_unchecked_version_guard(self):
        with self.assertRaises(forge.ForgeError):
            simjar.build_prebuilt(self.tmp / "missing-forge", self.tmp / "o", java=self.java)
        with self.assertRaises(forge.ForgeError):
            simjar.build_prebuilt(self.forge_dir, self.tmp / "o", java=self.jre_java)
        # Prebuilt JAR in DATA/forge/prebuilt still satisfies readiness(jre, version) without forge_jar,
        # and refuses an unchecked Forge version.
        self._build_prebuilt_into(self.data / "prebuilt")
        self.assertEqual(simjar.readiness(self.jre_java, "2.0.15"), {"ready": True, "problem": None})
        self.assertFalse(simjar.readiness(self.jre_java, "2.0.99")["ready"])


class PresetsAndInstallerTests(unittest.TestCase):
    """presets.GAUNTLET_PRESETS, recommended_preset, detect_local_forge, and 1-click installers."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="companion-presets-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        simjar._prebuilt.clear()
        simjar._forge_patches.clear()
        self.addCleanup(simjar._prebuilt.clear)
        self.addCleanup(simjar._forge_patches.clear)

    def test_presets_schema_and_recommended_preset(self):
        self.assertEqual(set(presets.GAUNTLET_PRESETS), {"quick", "standard"})
        self.assertEqual(presets.GAUNTLET_PRESETS["quick"]["opponents"], 6)
        self.assertEqual(presets.GAUNTLET_PRESETS["quick"]["games_per_opponent"], 30)
        self.assertEqual(presets.GAUNTLET_PRESETS["standard"]["opponents"], 20)
        self.assertEqual(presets.GAUNTLET_PRESETS["standard"]["games_per_opponent"], 100)
        self.assertEqual(presets.recommended_preset(1), "quick")
        self.assertEqual(presets.recommended_preset(2), "quick")
        self.assertEqual(presets.recommended_preset(3), "standard")
        self.assertEqual(presets.recommended_preset(16), "standard")

    def test_detect_local_forge_finds_extra_dir_managed_jre_and_prebuilt(self):
        data_dir = self.tmp / "data" / "forge"
        forge_dir = self.tmp / "my-forge"
        (forge_dir / "res" / "cardsfolder").mkdir(parents=True)
        jar_name = simjar_fixtures.JAR_NAME
        simjar_fixtures.write_jar(forge_dir / jar_name, manifest=simjar_fixtures.FORGE_MANIFEST)
        with zipfile.ZipFile(forge_dir / install.SCRIPTS_ZIP, "w") as zf:
            zf.writestr("l/lightning_bolt.txt", "Name:Lightning Bolt\n")

        jre_bin = data_dir / "jre" / "jdk-21.0.5+11-jre" / "bin"
        jre_bin.mkdir(parents=True)
        (jre_bin / f"java{EXE}").write_bytes(b"")
        (jre_bin.parent / "release").write_text('JAVA_VERSION="21.0.5"\n', encoding="utf-8")

        # Write a matching prebuilt decklab-sim.jar beside Forge
        prebuilt_jar = forge_dir / simjar.PREBUILT_JAR
        simjar_fixtures.write_jar(prebuilt_jar, names=simjar.CLASSES)
        source = simjar.source_sha256()
        manifest = {
            "format": 1,
            "source_sha256": source,
            "jar_sha256": hashlib.sha256(prebuilt_jar.read_bytes()).hexdigest(),
            "forge_version": "2.0.15",
            "forge_patches": simjar_fixtures.PATCHES,
            "pilot_switches": simjar.pilot_switch_ids(),
            "classes": list(simjar.CLASSES),
        }
        (forge_dir / simjar.PREBUILT_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")

        settings = {"forge_dir": str(self.tmp / "absent"), "forge_java": None, "forge_workers": 2}
        with mock.patch.object(forge.common, "DATA_DIR", data_dir), \
                mock.patch.object(forge.common, "_settings", return_value=settings), \
                mock.patch.object(install, "find_java", return_value=None), \
                mock.patch.object(simjar, "PREBUILT_DIR", self.tmp / "no-bundled"):
            info = presets.detect_local_forge(extra_dirs=[forge_dir])

        self.assertEqual(info["forge_dir"], str(forge_dir))
        self.assertEqual(info["java"], str(jre_bin / f"java{EXE}"))
        self.assertFalse(info["has_jdk"])
        self.assertTrue(info["has_prebuilt_simjar"])
        self.assertTrue(info["ready"])
        self.assertIsNone(info["problem"])
        self.assertEqual(info["workers"], 2)
        self.assertEqual(info["recommended_preset"], "quick")

    def test_detect_local_forge_reports_missing_install(self):
        data_dir = self.tmp / "empty-data" / "forge"
        settings = {"forge_dir": str(self.tmp / "none"), "forge_java": None, "forge_workers": 8}
        with mock.patch.object(forge.common, "DATA_DIR", data_dir), \
                mock.patch.object(forge.common, "_settings", return_value=settings), \
                mock.patch.object(install, "find_java", return_value=None), \
                mock.patch.object(presets, "_candidate_forge_dirs", return_value=[self.tmp / "none"]), \
                mock.patch.object(simjar, "PREBUILT_DIR", self.tmp / "no-bundled"):
            info = presets.detect_local_forge()

        self.assertIsNone(info["forge_dir"])
        self.assertIsNone(info["java"])
        self.assertFalse(info["ready"])
        self.assertIsNotNone(info["problem"])
        self.assertEqual(info["recommended_preset"], "standard")

    def test_install_forge_release_queries_github_and_extracts_cleanly(self):
        jar_buf = io.BytesIO()
        with zipfile.ZipFile(jar_buf, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", f"Manifest-Version: 1.0\r\nImplementation-Version: {simjar.RELEASE}\r\n\r\n")
            zf.writestr(simjar.FORGE_PATCH_LIST, simjar_fixtures.PATCH_LIST)
        archive_bytes = _make_zip_bytes({
            "forge-decklab-2.0.16/forge-gui-desktop-2.0.16-jar-with-dependencies.jar": jar_buf.getvalue(),
            "forge-decklab-2.0.16/res/cardsfolder/cardsfolder.zip": b"PK\x05\x06" + b"\x00" * 18,
        })
        archive_sha = hashlib.sha256(archive_bytes).hexdigest()
        release_payload = json.dumps({
            "tag_name": simjar.RELEASE,
            "assets": [
                {"name": "forge-decklab.zip", "browser_download_url": "https://example.com/forge-decklab.zip"},
                {"name": "forge-decklab.zip.sha256", "browser_download_url": "https://example.com/forge-decklab.zip.sha256"},
            ],
        }).encode("utf-8")

        def fake_urlopen(req, timeout=None):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "api.github.com" in url:
                return _FakeHttpResponse(release_payload)
            if url.endswith(".sha256"):
                return _FakeHttpResponse(f"{archive_sha}  forge-decklab.zip\n".encode("utf-8"))
            return _FakeHttpResponse(archive_bytes)

        events = []
        dest = self.tmp / "installed-forge"
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = presets.install_forge_release(dest, progress=lambda p, m: events.append((p, m)))

        self.assertEqual(res["version"], simjar.RELEASE)
        self.assertTrue((dest / "forge-gui-desktop-2.0.16-jar-with-dependencies.jar").is_file())
        self.assertTrue((dest / "res" / "cardsfolder" / "cardsfolder.zip").is_file())
        self.assertEqual(events[-1][0], 100)

    def test_install_adoptium_jre_extracts_wrapper_and_returns_java_exe(self):
        jre_zip = _make_zip_bytes({
            "jdk-21.0.6+7-jre/bin/java.exe": b"MZ-fake-java",
            "jdk-21.0.6+7-jre/bin/java": b"fake-java",
            "jdk-21.0.6+7-jre/release": b'JAVA_VERSION="21.0.6"\n',
        })
        seen_urls = []

        def fake_urlopen(req, timeout=None):
            seen_urls.append(req.full_url)
            return _FakeHttpResponse(jre_zip)

        dest = self.tmp / "managed-jre"
        events = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            java_path = presets.install_adoptium_jre(dest, progress=lambda p, m: events.append((p, m)))

        self.assertEqual(seen_urls, [presets.ADOPTIUM_JRE_URL])
        self.assertTrue(Path(java_path).is_file())
        self.assertEqual(Path(java_path).parent.name, "bin")
        self.assertEqual(events[-1][0], 100)

    def test_safe_extract_rejects_zip_slip_and_symlinks(self):
        for bad_name in ("../escape.txt", "a/../../escape.txt", "/etc/passwd", "C:/Windows/evil.dll"):
            bad_zip = self.tmp / "bad.zip"
            bad_zip.write_bytes(_make_zip_bytes({bad_name: b"boom"}))
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ValueError):
                    presets._safe_extract_zip(bad_zip, self.tmp / "extract-target")
        sym_zip = self.tmp / "sym.zip"
        sym_zip.write_bytes(_make_zip_bytes({"ok.txt": b"hi"}, symlinks=[("link.txt", "/etc/passwd")]))
        with self.assertRaises(ValueError):
            presets._safe_extract_zip(sym_zip, self.tmp / "extract-sym")

    def test_install_forge_release_direct_url_replaces_existing_and_checks_sha(self):
        jar_buf = io.BytesIO()
        with zipfile.ZipFile(jar_buf, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", f"Manifest-Version: 1.0\r\nImplementation-Version: {simjar.RELEASE}\r\n\r\n")
            zf.writestr(simjar.FORGE_PATCH_LIST, simjar_fixtures.PATCH_LIST)
        archive_bytes = _make_zip_bytes({
            "forge-gui-desktop-2.0.16-jar-with-dependencies.jar": jar_buf.getvalue(),
            "res/cardsfolder/cardsfolder.zip": b"PK\x05\x06" + b"\x00" * 18,
        })
        dest = self.tmp / "existing-forge"
        dest.mkdir()
        (dest / "stale.txt").write_text("old", encoding="utf-8")
        with mock.patch("urllib.request.urlopen", return_value=_FakeHttpResponse(archive_bytes)):
            res = presets.install_forge_release(dest, release_url="https://example.com/direct.zip")
        self.assertEqual(res["version"], simjar.RELEASE)
        self.assertFalse((dest / "stale.txt").exists())
        self.assertTrue((dest / "forge-gui-desktop-2.0.16-jar-with-dependencies.jar").is_file())

        # Bad SHA-256 checksum fails cleanly without clobbering destination.
        with mock.patch("urllib.request.urlopen", return_value=_FakeHttpResponse(b"0" * 64 + b"  forge.zip\n")):
            with self.assertRaises(forge.ForgeError):
                presets._verify_optional_sha("https://example.com/forge.zip.sha256", "1" * 64)

    def test_fetch_json_github_auth_scope_and_tag_verifies_sha256(self):
        seen_headers = []

        def fake_json_open(req, timeout=None):
            seen_headers.append((req.full_url, dict(req.header_items())))
            return _FakeHttpResponse(b'{"ok": true}')

        with mock.patch.dict(os.environ, {"GH_TOKEN": "ghs_testtoken123", "GITHUB_TOKEN": ""}, clear=False), \
                mock.patch("urllib.request.urlopen", side_effect=fake_json_open):
            presets._fetch_json("https://api.github.com/repos/matt439/forge/releases/tags/v1")
            presets._fetch_json("https://example.com/not-github.json")
            presets._fetch_json("http://api.github.com/insecure")

        self.assertEqual(seen_headers[0][1].get("Authorization"), "Bearer ghs_testtoken123")
        self.assertNotIn("Authorization", seen_headers[1][1])
        self.assertNotIn("Authorization", seen_headers[2][1])

        # Explicit tag= looks up /tags/<tag> and still enforces .zip.sha256 verification.
        jar_buf = io.BytesIO()
        with zipfile.ZipFile(jar_buf, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\nImplementation-Version: 2.0.17\r\n\r\n")
            zf.writestr(simjar.FORGE_PATCH_LIST, simjar_fixtures.PATCH_LIST)
        archive_bytes = _make_zip_bytes({
            "forge-gui-desktop-2.0.17-jar-with-dependencies.jar": jar_buf.getvalue(),
            "res/cardsfolder/cardsfolder.zip": b"PK\x05\x06" + b"\x00" * 18,
        })
        bad_sha_payload = json.dumps({
            "tag_name": "custom-tag",
            "assets": [
                {"name": "forge-custom.zip", "browser_download_url": "https://example.com/forge-custom.zip"},
                {"name": "forge-custom.zip.sha256", "browser_download_url": "https://example.com/forge-custom.zip.sha256"},
            ],
        }).encode("utf-8")
        queried = []

        def fake_tag_open(req, timeout=None):
            url = req.full_url
            queried.append(url)
            if "api.github.com" in url:
                return _FakeHttpResponse(bad_sha_payload)
            if url.endswith(".sha256"):
                return _FakeHttpResponse(b"f" * 64 + b"  forge-custom.zip\n")
            return _FakeHttpResponse(archive_bytes)

        with mock.patch("urllib.request.urlopen", side_effect=fake_tag_open):
            with self.assertRaises(forge.ForgeError):
                presets.install_forge_release(self.tmp / "tag-bad-sha", tag="custom-tag")
        self.assertTrue(any(u.endswith("/tags/custom-tag") for u in queried))
        self.assertTrue(any(u.endswith(".sha256") for u in queried))


class StarterGauntletTests(GauntletCase):
    """Zero-EDHREC starter gauntlet builds valid commander & constructed catalogues."""

    def test_constructed_starter_from_fixture_folder_matches_schema(self):
        out = self.tmp / "gauntlet" / "catalogue-constructed.json"
        events = []
        result = starter.build_starter_gauntlet(
            "constructed", forge_dir=QUEST, out_path=out,
            progress=lambda p, m: events.append((p, m)), limits=fake_limits(),
        )
        self.assertEqual(result["kind"], "constructed")
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["path"], str(out.resolve()))
        self.assertEqual(result["sources"], ["forge"])
        self.assertEqual(events[-1][0], 100)

        loaded = catalogue.load("constructed")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["format"], gauntlet.CATALOGUE_FORMAT)
        self.assertEqual(loaded["kind"], "constructed")
        self.assertEqual(loaded["sha"], catalogue.catalogue_sha(loaded["decks"]))
        by_id = {d["id"]: d for d in loaded["decks"]}
        self.assertIn("gauntlet:forge/duels/agent-k-2", by_id)
        agent = by_id["gauntlet:forge/duels/agent-k-2"]
        self.assertTrue(agent["playable"])
        self.assertEqual(agent["identity"], "B")
        self.assertEqual(agent["duel_title"], "Agent K")
        # Sampler works cleanly on the generated starter catalogue.
        picked = sample.choose(loaded["decks"], 6)
        self.assertGreaterEqual(len(picked), 1)
        self.assertEqual(picked[0]["id"], "gauntlet:forge/duels/agent-k-2")

    def test_commander_starter_from_fixture_folder_and_pod_lineups_and_zero_edhrec(self):
        out = self.tmp / "gauntlet" / "catalogue-commander.json"
        with mock.patch.dict(sys.modules, {"decklab.lib.edhrec": None, "decklab.lib.gauntlet.edhrec_source": None}):
            result = starter.build_starter_gauntlet("commander", forge_dir=QUEST, out_path=out, limits=fake_limits())
        self.assertEqual(result["kind"], "commander")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["sources"], ["forge"])

        loaded = catalogue.load("commander")
        self.assertIsNotNone(loaded)
        (ahoy,) = loaded["decks"]
        self.assertEqual(ahoy["id"], "gauntlet:precon/AhoyMateys_LCC")
        self.assertEqual(ahoy["tier"], "precon")
        self.assertEqual(ahoy["identity"], "UBR")
        self.assertTrue(ahoy["playable"])
        self.assertEqual(sum(q for q, _ in ahoy["cards"]["Commander"] + ahoy["cards"]["Main"]), 100)
        # Entry passes pod_lineups._candidate schema checks!
        self.assertIsNotNone(pod_lineups._candidate(ahoy))
        # Sampler picks it cleanly.
        self.assertEqual([d["id"] for d in sample.choose(loaded["decks"], 6)], ["gauntlet:precon/AhoyMateys_LCC"])

    def test_starter_reads_dcks_from_zip_archive_inside_forge_dir(self):
        zip_forge = self.tmp / "zip-forge"
        (zip_forge / "res").mkdir(parents=True)
        duel_text = (QUEST / "duels" / "Agent K 2.dck").read_text(encoding="utf-8")
        (zip_forge / "res" / "quest.zip").write_bytes(_make_zip_bytes({
            "res/quest/duels/Agent K 2.dck": duel_text.encode("utf-8"),
        }))
        out = self.tmp / "out-zip.json"
        res = starter.build_starter_gauntlet("constructed", forge_dir=zip_forge, out_path=out, limits=fake_limits())
        self.assertEqual(res["count"], 1)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["decks"][0]["id"], "gauntlet:forge/duels/agent-k-2")
        self.assertTrue(data["decks"][0]["playable"])

    def test_starter_works_even_without_loaded_card_index(self):
        out = self.tmp / "no-index.json"
        with mock.patch.object(cards, "_index", None), \
                mock.patch.object(cards, "info", side_effect=FileNotFoundError("no index")):
            res = starter.build_starter_gauntlet("constructed", forge_dir=QUEST, out_path=out)
        self.assertEqual(res["count"], 3)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["format"], 1)
        self.assertIsNone(data["card_data"])
        self.assertTrue(all(d["playable"] for d in data["decks"]))

    def test_starter_errors_and_cardsfolder_screening(self):
        with self.assertRaises(ValueError):
            starter.build_starter_gauntlet("modern", forge_dir=QUEST)
        with self.assertRaises(catalogue.GauntletError):
            starter.build_starter_gauntlet("constructed", forge_dir=self.tmp / "empty")
        # With a Forge cardsfolder.zip inside forge_dir, _starter_limits screens unknown cards.
        mini_forge = self.tmp / "screened-forge"
        shutil.copytree(QUEST, mini_forge / "res" / "quest")
        (mini_forge / "res" / "cardsfolder").mkdir(parents=True)
        with zipfile.ZipFile(mini_forge / install.SCRIPTS_ZIP, "w") as zf:
            zf.writestr("s/swamp.txt", "Name:Swamp\n")
        out = self.tmp / "screened.json"
        res = starter.build_starter_gauntlet("constructed", forge_dir=mini_forge, out_path=out)
        self.assertEqual(res["count"], 3)
        data = json.loads(out.read_text(encoding="utf-8"))
        # Cards beyond Swamp aren't in the tiny synthetic cardsfolder.zip, so screening excludes Agent K.
        by_id = {d["id"]: d for d in data["decks"]}
        self.assertFalse(by_id["gauntlet:forge/duels/agent-k-2"]["playable"])
        self.assertTrue(by_id["gauntlet:forge/duels/agent-k-2"]["ai_excluded"])


class ZeroDbDecouplingTests(unittest.TestCase):
    """Importing and calling Forge modules cleanly with psycopg completely blocked."""

    def test_import_forge_and_overlay_clean_with_psycopg_blocked(self):
        code = (
            "import sys\n"
            "class BlockPsycopg:\n"
            "    def find_spec(self, fullname, path=None, target=None):\n"
            "        if fullname == 'psycopg' or fullname.startswith('psycopg.'):\n"
            "            raise ImportError(f'blocked {fullname}')\n"
            "        return None\n"
            "sys.meta_path.insert(0, BlockPsycopg())\n"
            "import decklab.lib.forge as forge\n"
            "from decklab.lib.forge import field, field_policy_overlay, presets\n"
            "from decklab.lib.gauntlet import starter\n"
            "assert 'decklab.lib.state.field_policy' not in sys.modules\n"
            "assert 'decklab.lib.inventory.deck_epoch' not in sys.modules\n"
            "plan = field_policy_overlay.prepare('Constructed', 'home', [], [])\n"
            "assert plan.rules == {} and plan.refused is None\n"
            "p = field._notes_path({'card_sha': 'a' * 64, 'kind': 'constructed'}, None, space='home')\n"
            "assert p.name.endswith('-Constructed-home.json')\n"
            "assert presets.recommended_preset(2) == 'quick'\n"
            "print('ZERO_DB_OK')\n"
        )
        env = dict(os.environ)
        env.pop("DECKLAB_DB_NAME", None)
        env.pop("DECKLAB_STATE_EXPLICIT", None)
        done = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(Path(__file__).resolve().parents[2]),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(done.returncode, 0, f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}")
        self.assertIn("ZERO_DB_OK", done.stdout)

    def test_field_notes_path_validates_space_without_inventory(self):
        entry = {"card_sha": "b" * 64, "kind": "commander"}
        path = field._notes_path(entry, Path(tempfile.gettempdir()), space="user2")
        self.assertEqual(path.name, f"{'b' * 64}-Commander-user2.json")
        with self.assertRaises(ValueError):
            field._notes_path(entry, Path(tempfile.gettempdir()), space="../evil")

    def test_field_policy_overlay_returns_legacy_when_state_module_missing(self):
        with mock.patch.dict(sys.modules, {"decklab.lib.state": None}):
            plan = field_policy_overlay.prepare("Constructed", "home", [], [])
        self.assertEqual(plan.rules, {})
        self.assertIsNone(plan.refused)


if __name__ == "__main__":
    unittest.main()
