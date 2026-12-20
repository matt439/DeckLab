"""Tests for decklab.lib.forge.simjar, the card log's jar: reading Forge's manifest, when
the jar is built again (under a name of its own) and old ones deleted, the lock around
building it, the Forge versions, builds and DeckLabSim sources it may be used with (and a
failed check turning it off), that CHECKED_SOURCE is the source in the repo, that
readiness() gives the problem the last build met while nothing it's built from changed
and no process has built the jar since, and that card_log() and readiness() never raise.

No Java is needed: a made-up JDK folder (empty java, javac and jar files) passes readiness(),
a made-up Forge jar holds a list of Deck Lab's changes as the fork's build does (PATCH_LIST),
a made-up DeckLabSim source stands in for the real one (CHECKED_SOURCE patched to match it),
and simjar._build is replaced by one that writes a jar holding the right class names. With
DECKLAB_FORGE_TESTS=1, the real JDK (config.json's forge_java, or the newest one found)
builds the real jar against the installed Forge.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.forge.test_forge_simjar
The fixture runner disables real Forge; named native
runtime cases also need separate qualification (see AGENTS.md, Tests).
"""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from decklab.lib import forge

simjar = forge.simjar
REAL_BUILD = simjar._build          # SimjarCase puts a fake in its place
REAL = os.environ.get("DECKLAB_FORGE_TESTS") == "1"
EXE = ".exe" if os.name == "nt" else ""
JAR_NAME = "forge-gui-desktop-2.0.15-jar-with-dependencies.jar"

# A manifest like Forge's: Add-Opens is longer than 72 bytes, so it goes on in
# continuation lines (each starting with one space), which can split a name anywhere.
MANIFEST = ("Manifest-Version: 1.0\r\n"
            "Main-Class: forge.view.Main\r\n"
            "Add-Opens: java.desktop/java.beans java.desktop/javax.swing.border java.\r\n"
            " base/java.util java.base/java.lang\r\n"
            "Created-By: Maven\r\n"
            "\r\n"
            "Name: forge/\r\n"
            "Add-Opens: java.base/java.nowhere\r\n")
FLAGS = ["--add-opens", "java.desktop/java.beans=ALL-UNNAMED", "--add-opens", "java.desktop/javax.swing.border=ALL-UNNAMED",
         "--add-opens", "java.base/java.util=ALL-UNNAMED", "--add-opens", "java.base/java.lang=ALL-UNNAMED"]
# The installed Forge's: a snapshot build under the release's jar name.
SNAPSHOT_MANIFEST = "Manifest-Version: 1.0\r\nImplementation-Version: 2.0.15-SNAPSHOT-09.28\r\n\r\n"
# SimjarCase's Forge jar: MANIFEST, as the build CHECKED_BUILDS names.
FORGE_MANIFEST = MANIFEST.replace("Created-By", "Implementation-Version: 2.0.15-SNAPSHOT-09.28\r\nCreated-By")


def stamp_hash(stamp):
    """A jar name's hash: the first 12 hex digits of the SHA-256 of the stamp as JSON."""
    return hashlib.sha256(json.dumps(stamp, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


# The list of Deck Lab's changes a Forge jar of its fork holds (simjar.FORGE_PATCH_LIST), like the
# fork's: two that change games, two that don't, a comment and a line that isn't one.
PATCH_LIST = ("# Deck Lab's changes in this Forge build\r\n"
              "forge/ai/AiAttackController.class attack-requirements-in-order-1\r\n"
              "forge/ai/AiController.class -\r\n"
              "forge/game/Match.class deck-order-1\r\n"
              "forge/game/mulligan/AbstractMulligan.class -\r\n"
              "not a line\r\n")
PATCHES = {"forge/ai/AiAttackController.class": "attack-requirements-in-order-1", "forge/ai/AiController.class": None,
           "forge/game/Match.class": "deck-order-1", "forge/game/mulligan/AbstractMulligan.class": None}


def write_jar(path, manifest=MANIFEST, names=(), patch_list=PATCH_LIST):
    """A zip with META-INF/MANIFEST.MF (None: without one), Deck Lab's list of changes
    (patch_list; None: without one, as in a stock Forge jar) and empty entries names."""
    with zipfile.ZipFile(path, "w") as z:
        if manifest is not None:
            z.writestr("META-INF/MANIFEST.MF", manifest)
        if patch_list is not None:
            z.writestr(simjar.FORGE_PATCH_LIST, patch_list)
        for name in names:
            z.writestr(name, b"")


class SimjarCase(unittest.TestCase):
    """A data folder, a made-up JDK and Forge folder, and a fake build per test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        p = mock.patch.object(forge.common, "DATA_DIR", self.data)
        p.start()
        self.addCleanup(p.stop)
        for state in (simjar._built, simjar._failed, simjar._forge_patches, simjar._fork_switches):
            state.clear()
            self.addCleanup(state.clear)
        self.jdk = self.tmp / "jdk" / "bin"
        self.jdk.mkdir(parents=True)
        for tool in ("java", "javac", "jar"):
            (self.jdk / f"{tool}{EXE}").write_bytes(b"")
        self.java = str(self.jdk / f"java{EXE}")
        self.forge_dir = self.tmp / "forge"
        self.forge_dir.mkdir()
        write_jar(self.forge_dir / JAR_NAME, manifest=FORGE_MANIFEST)
        self.source = self.tmp / "DeckLabSim.java"
        self.source.write_text("class DeckLabSim {}\n", encoding="utf-8")
        # The card log's source is DeckLabSim's alone.
        for name, value in (("SOURCE", self.source), ("CHECKED", frozenset({"2.0.15"})),
                            ("CHECKED_BUILDS", {"2.0.15": "2.0.15-SNAPSHOT-09.28"}),
                            ("CHECKED_SOURCE", {"2.0.15": self.sha()})):
            p = mock.patch.object(simjar, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.builds = []
        p = mock.patch.object(simjar, "_build", self.fake_build)
        p.start()
        self.addCleanup(p.stop)
        self.logged = []
        p = mock.patch.object(forge.common, "_log", self.logged.append)
        p.start()
        self.addCleanup(p.stop)

    def fake_build(self, folder, jar, javac, jar_tool, forge_jar, version):
        """simjar._build without a JDK: a jar holding the class names a good one has."""
        self.builds.append(version)
        made = folder / "made.jar"
        write_jar(made, names=simjar.CLASSES)
        os.replace(made, jar)
        return None

    def card_log(self, version="2.0.15", **kwargs):
        return simjar.card_log(self.java, self.forge_dir, JAR_NAME, version, **kwargs)

    def sha(self):
        """The made-up source's SHA-256, as source_sha256() gives it (write_text gives it CRLF
        on Windows)."""
        return hashlib.sha256(self.source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    def jar(self, version="2.0.15"):
        """The card-log jar card_log() gives for the Forge jar and source as they are now."""
        forge_jar = self.forge_dir / JAR_NAME
        stamp = {"source_sha256": self.sha(), "javac": str(self.jdk / f"javac{EXE}"),
                 "forge_jar": {"name": JAR_NAME, "size": forge_jar.stat().st_size,
                               "mtime_ns": forge_jar.stat().st_mtime_ns},
                 "patches": sorted(simjar.forge_patches(forge_jar)),
                 "game_patches": simjar.game_patch_ids(simjar.forge_patches(forge_jar)),
                 "pilot_switches": sorted(simjar.PILOT_SWITCHES),
                 "fork_switches": simjar.fork_switches(forge_jar)}
        return self.data / "cardlog" / f"decklab-sim-{version}-{stamp_hash(stamp)}.jar"

    def readiness(self, version="2.0.15"):
        """readiness() as status() asks it: with the Forge jar's path."""
        return simjar.readiness(self.java, version, self.forge_dir / JAR_NAME)


# ============================================================ the manifest

class ManifestTests(unittest.TestCase):

    def test_add_opens_with_continuation_lines(self):
        self.assertEqual(simjar._manifest_add_opens(MANIFEST), FLAGS)
        self.assertEqual(simjar._manifest_add_opens(MANIFEST.replace("\r\n", "\n")), FLAGS)

    def test_only_the_main_section_counts(self):
        self.assertEqual(simjar._manifest_add_opens("Manifest-Version: 1.0\n\nName: x/\nAdd-Opens: a/b\n"), [])

    def test_no_add_opens(self):
        self.assertEqual(simjar._manifest_add_opens("Manifest-Version: 1.0\r\nMain-Class: x\r\n"), [])
        self.assertEqual(simjar._manifest_add_opens(""), [])

    def test_read_from_the_jar(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        write_jar(tmp / "forge.jar")
        self.assertEqual(simjar._add_opens(tmp / "forge.jar"), FLAGS)

    def test_the_main_section(self):
        found = simjar._manifest_main(MANIFEST.replace("Created-By", "Implementation-Version: 2.0.15-SNAPSHOT-09.28\r\n"
                                                                    "Created-By"))
        self.assertEqual(found["implementation-version"], "2.0.15-SNAPSHOT-09.28")
        self.assertEqual(found["manifest-version"], "1.0")
        self.assertEqual(found["add-opens"].split()[2], "java.base/java.util")      # joined across lines
        self.assertNotIn("name", found)                                             # not the main section


class ForgeBuildTests(unittest.TestCase):
    """forge_build(): which Forge build a jar is, from its manifest."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.jar = self.tmp / JAR_NAME
        p = mock.patch.object(forge.common, "_log", lambda *a: None)
        p.start()
        self.addCleanup(p.stop)

    def test_read_from_the_manifest_and_kept(self):
        write_jar(self.jar, manifest=SNAPSHOT_MANIFEST)
        self.assertEqual(simjar.forge_build(self.jar), "2.0.15-SNAPSHOT-09.28")
        with mock.patch.object(simjar, "_manifest", side_effect=AssertionError("read again")):
            self.assertEqual(simjar.forge_build(self.jar), "2.0.15-SNAPSHOT-09.28")     # the same jar: not read again
        mtime = self.jar.stat().st_mtime_ns
        write_jar(self.jar, manifest=SNAPSHOT_MANIFEST.replace("09.28", "10.02"))       # replaced (same size)
        os.utime(self.jar, ns=(mtime + 5_000_000_000, mtime + 5_000_000_000))
        self.assertEqual(simjar.forge_build(self.jar), "2.0.15-SNAPSHOT-10.02")         # read again

    def test_none_when_it_cant_be_read(self):
        self.assertIsNone(simjar.forge_build(self.tmp / "missing.jar"))
        write_jar(self.jar)                                         # no Implementation-Version
        self.assertIsNone(simjar.forge_build(self.jar))
        write_jar(self.jar, manifest=None)                          # no manifest
        self.assertIsNone(simjar.forge_build(self.jar))
        self.jar.write_bytes(b"")                                   # not a zip (the tests' made-up Forge)
        self.assertIsNone(simjar.forge_build(self.jar))
        write_jar(self.jar, manifest="Implementation-Version: ../../x\r\n")
        self.assertIsNone(simjar.forge_build(self.jar))


class ReleaseCheckTests(unittest.TestCase):
    """release_check(): whether the installed Forge is the release this Deck Lab expects."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.jar = self.tmp / JAR_NAME
        p = mock.patch.object(forge.common, "_log", lambda *a: None)
        p.start()
        self.addCleanup(p.stop)

    def test_the_release_is_a_checked_build(self):
        self.assertIn(simjar.RELEASE, simjar.CHECKED_BUILDS.values())
        self.assertEqual(simjar.release_url(), f"https://github.com/matt439/forge/releases/tag/{simjar.RELEASE}")

    def test_the_expected_build(self):
        write_jar(self.jar, manifest=f"Implementation-Version: {simjar.RELEASE}\r\n")
        found = simjar.release_check(self.jar)
        self.assertEqual((found["build"], found["matches"]), (simjar.RELEASE, True))
        self.assertNotIn("download", found["advice"])

    def test_another_build_says_how_to_fix_it(self):
        write_jar(self.jar, manifest=SNAPSHOT_MANIFEST)
        found = simjar.release_check(self.jar)
        self.assertEqual((found["build"], found["expected"], found["matches"]),
                         ("2.0.15-SNAPSHOT-09.28", simjar.RELEASE, False))
        self.assertIn(simjar.release_url(), found["advice"])
        self.assertIn("cardlog-check", found["advice"])

    def test_no_forge_or_an_unreadable_build(self):
        for jar in (None, self.tmp / "missing.jar"):
            found = simjar.release_check(jar)
            self.assertEqual((found["build"], found["matches"]), (None, False))
            self.assertIn(simjar.release_url(), found["advice"])


# ============================================================ building the jar

class BuildTests(SimjarCase):

    def test_built_once_then_reused(self):
        found = self.card_log()
        self.assertEqual(found, {"ready": True, "jar": str(self.jar().resolve()), "main": "decklab.DeckLabSim",
                                 "add_opens": FLAGS, "game_patches": ["attack-requirements-in-order-1", "deck-order-1"],
                                 "pilot_switches": ["aisim-hybrid-1", "team-pump-1"]})
        self.assertEqual(self.builds, ["2.0.15"])
        stamp = json.loads(self.jar().with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(set(stamp), {"source_sha256", "forge_jar", "patches", "game_patches", "pilot_switches",
                                      "fork_switches", "javac"})
        self.assertEqual(stamp["forge_jar"]["name"], JAR_NAME)
        self.assertEqual(stamp["patches"], sorted(PATCHES))          # Deck Lab's changes in Forge's jar
        self.assertEqual(stamp["game_patches"], {"forge/ai/AiAttackController.class": "attack-requirements-in-order-1",
                                                 "forge/game/Match.class": "deck-order-1"})
        self.assertEqual(Path(found["jar"]).name, f"decklab-sim-2.0.15-{stamp_hash(stamp)}.jar")     # named by it
        self.assertEqual(self.card_log(), found)        # remembered in this process
        simjar._built.clear()
        self.assertEqual(self.card_log(), found)        # the stamp beside the jar says it's up to date
        self.assertEqual(self.builds, ["2.0.15"])

    def test_a_changed_source_gets_its_own_jar_once_checked(self):
        first = self.card_log()
        self.source.write_text("class DeckLabSim { int x; }\n", encoding="utf-8")
        self.assertEqual(self.card_log(), {"ready": False, "problem": simjar.changed_problem("2.0.15")})
        self.assertEqual(len(self.builds), 1)               # not built before it's checked
        second = self.card_log(checking=True)               # cardlog-check builds it
        self.assertEqual(len(self.builds), 2)
        self.assertNotEqual(second["jar"], first["jar"])
        self.assertTrue(Path(first["jar"]).is_file())       # a run still using the old one keeps it
        self.assertEqual(Path(second["jar"]), self.jar().resolve())

    def test_a_changed_forge_jar_builds_again(self):
        self.card_log()
        forge_jar = self.forge_dir / JAR_NAME
        stat = forge_jar.stat()
        os.utime(forge_jar, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))       # same size, newer
        self.card_log()
        write_jar(forge_jar, manifest=FORGE_MANIFEST + "X-Other: y\r\n")                    # another size
        self.card_log()
        self.assertEqual(len(self.builds), 3)
        self.assertEqual(len(list((self.data / "cardlog").glob("*.jar"))), 3)                 # each its own jar

    def test_another_jdk_builds_again(self):
        self.card_log()
        other = self.tmp / "jdk-27" / "bin"
        shutil.copytree(self.jdk, other)
        self.assertTrue(simjar.card_log(str(other / f"java{EXE}"), self.forge_dir, JAR_NAME, "2.0.15")["ready"])
        self.assertEqual(len(self.builds), 2)

    def test_a_missing_or_broken_jar_builds_again(self):
        self.card_log()
        self.jar().unlink()
        self.assertTrue(self.card_log()["ready"])
        simjar._built.clear()
        write_jar(self.jar(), names=["decklab/Other.class"])      # not DeckLabSim's
        self.assertTrue(self.card_log()["ready"])
        simjar._built.clear()
        self.jar().with_suffix(".json").write_text("not json", encoding="utf-8")
        self.assertTrue(self.card_log()["ready"])
        self.assertEqual(len(self.builds), 4)

    def test_each_forge_version_has_its_own_jar(self):
        simjar.record_checked("2.0.16")
        self.card_log("2.0.15")
        self.card_log("2.0.16")
        self.assertEqual(sorted(p.name for p in (self.data / "cardlog").glob("*.jar")),
                         [self.jar("2.0.15").name, self.jar("2.0.16").name])
        self.assertRegex(self.jar("2.0.16").name, r"^decklab-sim-2\.0\.16-[0-9a-f]{12}\.jar$")

    def test_old_jars_are_deleted_unless_used_lately_or_open(self):
        folder = self.data / "cardlog"
        folder.mkdir(parents=True)
        day_ago = time.time() - simjar.KEEP_UNUSED - 60
        names = ["decklab-sim-2.0.15.jar", "decklab-sim-2.0.15-3a947807.jar",      # earlier builds' names
                 "decklab-sim-2.0.15-0123456789ab.jar", "decklab-sim-2.0.15-ba9876543210.jar",
                 "decklab-sim-2.0.16-0123456789ab.jar",                            # another Forge version
                 "decklab-sim-2.0.15-1-0123456789ab.jar"]                          # Forge 2.0.15-1's
        for name in names:
            write_jar(folder / name, names=simjar.CLASSES)
            (folder / name).with_suffix(".json").write_text("{}", encoding="utf-8")
            os.utime(folder / name, (day_ago, day_ago))
        lately = folder / "decklab-sim-2.0.15-ba9876543210.jar"
        os.utime(lately, (time.time() - 60, time.time() - 60))           # a run started with it a minute ago
        locked = folder / "decklab-sim-2.0.15-0123456789ab.jar"
        real_unlink = Path.unlink

        def unlink(path, *args, **kwargs):          # as Windows does for a jar a Forge process has open
            if path.name == locked.name:
                raise PermissionError(13, "The process cannot access the file", str(path))
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", unlink):
            found = self.card_log()
        self.assertTrue(found["ready"])
        left = sorted(p.name for p in folder.iterdir() if p.suffix in (".jar", ".json") and p.name != "checked.json")
        kept = [lately.name, locked.name, "decklab-sim-2.0.16-0123456789ab.jar", "decklab-sim-2.0.15-1-0123456789ab.jar",
                self.jar().name]
        self.assertEqual(left, sorted(kept + [Path(name).with_suffix(".json").name for name in kept]))
        self.assertTrue(any(locked.name in line for line in self.logged))
        # The jar given is marked as used, and an old jar is only tidied when a process first uses one.
        self.assertGreater(self.jar().stat().st_mtime, time.time() - 60)
        os.utime(lately, (day_ago, day_ago))
        self.assertEqual(self.card_log(), found)
        self.assertTrue(lately.is_file())
        simjar._built.clear()                       # another process, say
        self.assertEqual(self.card_log(), found)
        self.assertFalse(lately.exists())
        self.assertEqual(self.builds, ["2.0.15"])

    def test_two_runs_at_once_build_once(self):
        def slow_build(*args):
            time.sleep(0.3)
            return self.fake_build(*args)

        found = []
        with mock.patch.object(simjar, "_build", slow_build):
            threads = [threading.Thread(target=lambda: found.append(self.card_log())) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(len(self.builds), 1)
        self.assertEqual([f["ready"] for f in found], [True, True, True])

    def test_a_build_another_process_holds_the_lock_for(self):
        folder = self.data / "cardlog"
        folder.mkdir(parents=True)
        fd = os.open(folder / simjar.LOCK_FILE, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)
        self.addCleanup(os.close, fd)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with mock.patch.object(simjar, "LOCK_WAIT", 0.3):
            self.assertEqual(self.card_log(), {"ready": False, "problem": simjar.BUSY})
        self.assertEqual(self.builds, [])

    def test_the_lock_is_given_up_before_its_file_is_closed(self):
        # Windows frees a lock left on a closed file only after a while.
        done = []
        real_close = os.close
        with mock.patch.object(simjar.os, "close", lambda fd: (done.append("close"), real_close(fd))):
            if sys.platform == "win32":
                import msvcrt
                real = msvcrt.locking
                with mock.patch.object(msvcrt, "locking", lambda fd, mode, n: (done.append(mode), real(fd, mode, n))):
                    self.assertTrue(self.card_log()["ready"])
                self.assertEqual(done, [msvcrt.LK_NBLCK, msvcrt.LK_UNLCK, "close"])
            else:
                import fcntl
                real = fcntl.flock
                with mock.patch.object(fcntl, "flock", lambda fd, op: (done.append(op), real(fd, op))):
                    self.assertTrue(self.card_log()["ready"])
                self.assertEqual(done, [fcntl.LOCK_EX | fcntl.LOCK_NB, fcntl.LOCK_UN, "close"])
        self.assertEqual(self.builds, ["2.0.15"])
        # Free at once: another opener gets it without waiting.
        fd = os.open(self.data / "cardlog" / simjar.LOCK_FILE, os.O_RDWR | getattr(os, "O_BINARY", 0))
        self.addCleanup(os.close, fd)
        if sys.platform == "win32":
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_leftover_build_folders_are_removed(self):
        folder = self.data / "cardlog"
        (folder / ".build-old" / "classes").mkdir(parents=True)
        with mock.patch.object(simjar, "_build", REAL_BUILD), \
                mock.patch.object(simjar.subprocess, "run", side_effect=OSError("no javac here")):
            self.assertEqual(self.card_log(), {"ready": False, "problem": "The card log couldn't be built for Forge 2.0.15."})
        self.assertEqual(list(folder.glob(".build-*")), [])


# ============================================================ problems, never raised

class ProblemTests(SimjarCase):

    def test_a_failed_build(self):
        with mock.patch.object(simjar, "_build", return_value="The card log couldn't be built for Forge 2.0.15."):
            self.assertEqual(self.card_log(), {"ready": False, "problem": "The card log couldn't be built for Forge 2.0.15."})
        self.assertFalse(self.jar().with_suffix(".json").exists())

    def test_javac_failing_is_logged_not_shown(self):
        failed = mock.Mock(returncode=1, stdout="", stderr=f"{self.source}:1: error: cannot find symbol\n")
        with mock.patch.object(simjar, "_build", REAL_BUILD), \
                mock.patch.object(simjar.subprocess, "run", return_value=failed):
            found = self.card_log()
        self.assertEqual(found, {"ready": False, "problem": "The card log couldn't be built for Forge 2.0.15."})
        self.assertTrue(any("cannot find symbol" in line for line in self.logged))
        self.assertNotIn(str(self.tmp), found["problem"])

    def test_a_jar_a_forge_process_has_open_isnt_replaced(self):
        # Only a jar of the same stamp is ever replaced: one whose stamp file was lost, say.
        self.card_log()
        simjar._built.clear()
        self.jar().with_suffix(".json").unlink()

        def run(argv, **kwargs):                    # javac and jar, as if they'd run
            if "--create" in argv:
                write_jar(Path(argv[argv.index("--file") + 1]), names=simjar.CLASSES)
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(simjar, "_build", REAL_BUILD), mock.patch.object(simjar.subprocess, "run", run), \
                mock.patch.object(simjar, "_replace", side_effect=PermissionError(13, "Access is denied")):
            found = self.card_log()
        self.assertEqual(found, {"ready": False, "problem": "Another run had the card log's jar open, so it couldn't "
                                                            "be built again (the next run tries again)."})
        self.assertEqual(self.readiness(), found)
        self.assertTrue(any("Access is denied" in line for line in self.logged))
        self.assertTrue(self.card_log()["ready"])          # once it's closed

    def test_no_forge_jar(self):
        found = simjar.card_log(self.java, self.forge_dir, "forge-gui-desktop-9-jar-with-dependencies.jar", "2.0.15")
        self.assertEqual(found, {"ready": False, "problem": "The card log couldn't be built for Forge 2.0.15."})

    def test_a_forge_jar_without_a_manifest(self):
        write_jar(self.forge_dir / JAR_NAME, manifest=None)
        self.assertEqual(self.card_log(), {"ready": False, "problem": simjar.unknown_build_problem(
            "2.0.15", "2.0.15-SNAPSHOT-09.28")})        # its build can't be read either
        self.assertEqual(self.card_log(checking=True), {"ready": False, "problem": simjar.NO_MANIFEST})

    def test_a_data_folder_that_cant_be_written(self):
        self.data.parent.mkdir(parents=True, exist_ok=True)
        self.data.write_text("a file, not a folder", encoding="utf-8")
        self.assertEqual(self.card_log(), {"ready": False, "problem": simjar.CANT_WRITE})

    def test_never_raises(self):
        with mock.patch.object(simjar, "_build", side_effect=RuntimeError("a bug")):
            self.assertEqual(self.card_log(), {"ready": False,
                                               "problem": "The card log couldn't be set up (RuntimeError)."})
        bad_java = object()             # not a path: Path() raises TypeError
        self.assertEqual(simjar.readiness(bad_java, "2.0.15"),
                         {"ready": False, "problem": "The card log couldn't be set up (TypeError)."})
        self.assertEqual(simjar.card_log(bad_java, self.forge_dir, JAR_NAME, "2.0.15"),
                         {"ready": False, "problem": "The card log couldn't be set up (TypeError)."})
        self.assertEqual(simjar.card_log(self.java, None, JAR_NAME, "2.0.15"),
                         {"ready": False, "problem": "The card log couldn't be set up (TypeError)."})

    def test_a_version_not_checked(self):
        found = self.card_log("2.0.16")
        self.assertEqual(found, {"ready": False, "problem": simjar.unchecked_problem("2.0.16")})
        self.assertEqual(self.builds, [])
        self.assertTrue(self.card_log("2.0.16", checking=True)["ready"])       # cardlog-check builds it anyway
        self.assertEqual(self.builds, ["2.0.16"])
        self.assertFalse(self.card_log("2.0.16")["ready"])                     # and nothing else uses it yet


# ============================================================ readiness and checked versions

class ReadinessTests(SimjarCase):

    def test_ready(self):
        self.assertEqual(simjar.readiness(self.java, "2.0.15"), {"ready": True, "problem": None})
        self.assertEqual(self.builds, [])           # nothing is built

    def test_a_jre_has_no_javac_or_jar(self):
        for tool in ("javac", "jar"):
            (self.jdk / f"{tool}{EXE}").unlink()
            self.assertEqual(simjar.readiness(self.java, "2.0.15"), {"ready": False, "problem": simjar.NO_JDK})
            self.assertEqual(self.card_log(), {"ready": False, "problem": simjar.NO_JDK})
            (self.jdk / f"{tool}{EXE}").write_bytes(b"")
        self.assertEqual(self.builds, [])

    def test_no_java(self):
        self.assertEqual(simjar.readiness(None, "2.0.15"), {"ready": False, "problem": simjar.NO_JAVA})

    def test_an_unchecked_version_says_how_to_check_it(self):
        found = simjar.readiness(self.java, "2.0.16")
        self.assertFalse(found["ready"])
        self.assertEqual(found["problem"], "The card log hasn't been checked with Forge 2.0.16 yet "
                                           "(python -m decklab.lib.forge cardlog-check does that).")

    def test_checked_versions(self):
        self.assertEqual(simjar.checked_versions(), {"2.0.15"})
        simjar.record_checked("2.0.16", 20)
        simjar.record_checked("2.0.17")
        self.assertEqual(simjar.checked_versions(), {"2.0.15", "2.0.16", "2.0.17"})
        saved = json.loads((self.data / "cardlog" / "checked.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["versions"]["2.0.16"]["games"], saved["versions"]["2.0.17"]["games"]), (20, None))
        self.assertEqual(simjar.readiness(self.java, "2.0.16"), {"ready": True, "problem": None})

    def test_a_checked_file_that_cant_be_read(self):
        path = self.data / "cardlog" / "checked.json"
        path.parent.mkdir(parents=True)
        for text in ("not json", "[1, 2]", '{"versions": ["2.0.16"]}', '{"versions": {"../x": {}, "2.0.18": {}}}'):
            path.write_text(text, encoding="utf-8")
            self.assertEqual(simjar.checked_versions() - {"2.0.18"}, {"2.0.15"}, text)
        path.write_text("not json", encoding="utf-8")
        simjar.record_checked("2.0.16")             # starts again
        self.assertEqual(simjar.checked_versions(), {"2.0.15", "2.0.16"})

    def test_record_checked_takes_only_a_version(self):
        with self.assertRaises(ValueError):
            simjar.record_checked("../../x")
        with self.assertRaises(ValueError):
            simjar.record_failed("../../x")

    def test_record_checked_that_cant_be_saved(self):
        self.data.parent.mkdir(parents=True, exist_ok=True)
        self.data.write_text("a file, not a folder", encoding="utf-8")
        with self.assertRaises(forge.ForgeError) as caught:
            simjar.record_checked("2.0.16")
        self.assertNotIn(str(self.tmp), str(caught.exception))
        with self.assertRaises(forge.ForgeError) as caught:
            simjar.record_failed("2.0.16")
        self.assertEqual(str(caught.exception), "Deck Lab couldn't note that the card log failed its checks "
                                                "(its data folder can't be written).")

    def test_a_failed_check_turns_a_checked_version_off(self):
        simjar.record_failed("2.0.15", 20, "2.0.15-SNAPSHOT-09.28")         # even one in CHECKED
        problem = ("The card log failed its last check with Forge 2.0.15 "
                   "(python -m decklab.lib.forge cardlog-check checks it again).")
        self.assertEqual(simjar.readiness(self.java, "2.0.15"), {"ready": False, "problem": problem})
        self.assertEqual(simjar.checked_versions(), set())
        self.assertEqual(self.card_log(), {"ready": False, "problem": problem})
        self.assertEqual(self.builds, [])
        self.assertTrue(self.card_log(checking=True)["ready"])     # cardlog-check builds it to check again
        self.assertFalse(self.card_log()["ready"])                 # which a run still doesn't use
        simjar.record_checked("2.0.15", 20, "2.0.15-SNAPSHOT-09.28")      # a check that passed
        self.assertEqual(simjar.readiness(self.java, "2.0.15"), {"ready": True, "problem": None})
        self.assertTrue(self.card_log()["ready"])
        saved = json.loads((self.data / "cardlog" / "checked.json").read_text(encoding="utf-8"))
        self.assertNotIn("failed", saved["versions"]["2.0.15"])

    def test_a_failed_check_of_a_recorded_version(self):
        simjar.record_checked("2.0.16", 20)
        simjar.record_failed("2.0.16", 20)
        self.assertEqual(simjar.checked_versions(), {"2.0.15"})
        self.assertIn("failed its last check", simjar.readiness(self.java, "2.0.16")["problem"])
        saved = json.loads((self.data / "cardlog" / "checked.json").read_text(encoding="utf-8"))
        self.assertEqual(set(saved["versions"]["2.0.16"]), {"when", "games", "build", "source_sha256", "failed"})
        self.assertEqual(saved["versions"]["2.0.16"]["source_sha256"], self.sha())


if __name__ == "__main__":
    unittest.main()
