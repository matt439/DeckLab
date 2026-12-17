"""Deck Lab Simulator (Windows) desktop release notes and GitHub Actions release workflow checks.

Pure checks over scripts/release_notes_companion.py and .github/workflows/companion-release.yml.
Nothing is built, tagged, downloaded, or published.
"""
import ast
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "release_notes_companion.py"
WORKFLOW = REPO / ".github" / "workflows" / "companion-release.yml"

_spec = importlib.util.spec_from_file_location("release_notes_companion", SCRIPT)
release_notes_companion = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes_companion)


class ReleaseNotesCompanionTests(unittest.TestCase):
    def test_renders_version_repo_verification_smartscreen_and_simulator_naming(self):
        text = release_notes_companion.render_notes("0.1.0", repo="owner/decklab")
        self.assertIn("# Deck Lab Simulator 0.1.0 (Windows)", text)
        self.assertIn("127.0.0.1", text)
        self.assertIn("Deck Analysis", text)
        self.assertIn("Karsten", text)
        self.assertIn("Commander bracket", text)
        self.assertIn("Game Changers", text)
        self.assertIn("complete two-card Commander combos", text)
        self.assertIn("Forge AI Gauntlet", text)
        self.assertIn("Paired A/B Swaps", text)
        self.assertIn("4-Player Pods", text)
        for tool in ("Moxfield", "Archidekt", "ManaBox"):
            self.assertIn(tool, text)
        self.assertIn("decklab-sim.jar", text)
        self.assertIn("decklab-sim.json", text)
        self.assertIn("DeckLab.exe", text)
        self.assertIn("Setup & Add-ons", text)
        self.assertIn("Add-ons", text)
        self.assertIn("Adoptium", text)
        self.assertIn("SmartScreen", text)
        self.assertIn("unsigned", text.lower())
        self.assertIn("Get-FileHash", text)
        self.assertIn("DeckLab-0.1.0-windows-x64.zip.sha256", text)
        self.assertIn("gh attestation verify DeckLab-0.1.0-windows-x64.zip --repo owner/decklab", text)
        self.assertIn("**Deck Lab Simulator**", text)
        self.assertIn("**Deck Lab Scanner**", text)
        self.assertIn("full-app-final", text)
        self.assertIn("desktop-v0.1.0", text)
        for retired in ("Deck Lab Home", "SELF-HOSTING.md", "goldfish", "near-miss", "role breakdown"):
            self.assertNotIn(retired, text)

    def test_normalizes_prefixes_and_prerelease_versions(self):
        self.assertEqual(release_notes_companion.normalize_version("0.1.0"), "0.1.0")
        self.assertEqual(release_notes_companion.normalize_version("v0.2.0"), "0.2.0")
        self.assertEqual(release_notes_companion.normalize_version("desktop-v0.3.0-rc.1"), "0.3.0-rc.1")

    def test_rejects_bad_versions_and_repos(self):
        for bad_version in ("", "one", "1.2", "0.1.0 beta", "desktop-v", "../0.1.0"):
            with self.subTest(bad_version=bad_version):
                with self.assertRaises(ValueError):
                    release_notes_companion.render_notes(bad_version)
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(release_notes_companion.main([bad_version]), 1)
        for bad_repo in ("not-a-repo", "owner/repo/extra", "https://github.com/owner/repo"):
            with self.subTest(bad_repo=bad_repo):
                with self.assertRaises(ValueError):
                    release_notes_companion.render_notes("0.1.0", repo=bad_repo)
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(release_notes_companion.main(["0.1.0", "--repo", bad_repo]), 1)

    def test_cli_writes_lf_markdown_file_and_prints_stdout(self):
        with tempfile.TemporaryDirectory(prefix="decklab-companion-notes-") as tmp:
            out = Path(tmp) / "nested" / "companion-release-notes.md"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = release_notes_companion.main(["desktop-v0.4.0", "--repo", "example/decklab", "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertTrue(out.is_file())
            raw = out.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            content = raw.decode("utf-8")
            self.assertIn("# Deck Lab Simulator 0.4.0 (Windows)", content)
            self.assertIn("gh attestation verify DeckLab-0.4.0-windows-x64.zip --repo example/decklab", content)

        buf = io.StringIO()
        buf.reconfigure = lambda **_: None
        with contextlib.redirect_stdout(buf):
            code = release_notes_companion.main(["0.4.0", "--repo", "example/decklab"])
        self.assertEqual(code, 0)
        self.assertIn("DeckLab-0.4.0-windows-x64.zip", buf.getvalue())

    def test_script_is_stdlib_only_and_compact(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertLess(len(source.splitlines()), 200)
        tree = ast.parse(source, filename=str(SCRIPT))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        self.assertTrue(imported.issubset(sys.stdlib_module_names),
                        f"non-stdlib imports found: {imported - sys.stdlib_module_names}")


@unittest.skipUnless((REPO / ".github").is_dir(), "no .github here (a release zip leaves it out)")
class CompanionReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_concurrency_and_job_shape(self):
        self.assertRegex(self.text, r"(?m)^name: companion-release$")
        self.assertIn('tags: ["desktop-v[0-9]+.[0-9]+.[0-9]+*"]', self.text)
        self.assertNotIn('tags: ["v[0-9]+', self.text)
        self.assertIn("workflow_dispatch:", self.text)
        self.assertRegex(self.text, r"(?ms)inputs:.*?version:.*?required: true")
        self.assertRegex(self.text, r"(?ms)inputs:.*?forge_tag:.*?required: false")
        self.assertRegex(self.text, r"(?m)^concurrency:\n  group: companion-release\n  cancel-in-progress: false$")
        self.assertRegex(self.text, r"(?ms)^  build-windows:\n    runs-on: windows-latest\n    timeout-minutes: 25$")

    def test_validates_main_first_parent_and_ci_checks(self):
        self.assertIn('version="${GITHUB_REF_NAME#desktop-v}"', self.text)
        self.assertIn("git rev-list --first-parent origin/main", self.text)
        self.assertIn("for check in tests ruff; do", self.text)
        self.assertIn(".app.id == 15368", self.text)

    def test_fetches_forge_via_presets_and_locates_jdk21(self):
        self.assertIn("JAVA_HOME_21_X64", self.text)
        self.assertIn("FORGE_TAG: ${{ inputs.forge_tag }}", self.text)
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.text)
        self.assertIn("from decklab.lib.forge import presets", self.text)
        self.assertIn("presets.install_forge_release(dest, tag=tag)", self.text)
        self.assertIn("forge-decklab", self.text)

    def test_builds_smoke_tests_stages_assets_and_creates_draft_release(self):
        self.assertIn(
            'python scripts/build_companion_exe.py --clean --forge-dir "$env:RUNNER_TEMP\\forge-decklab" '
            '--java "$javaExe" --smoke-test --zip',
            self.text,
        )
        self.assertIn("DeckLab-$version-windows-x64.zip", self.text)
        self.assertIn("$zipName.sha256", self.text)
        self.assertIn("decklab-sim.jar", self.text)
        self.assertIn("decklab-sim.json", self.text)
        self.assertIn('python scripts/release_notes_companion.py "$VERSION" --repo "$GITHUB_REPOSITORY" '
                      '--out "$RUNNER_TEMP/companion-release-notes.md"', self.text)
        self.assertNotIn("--out release-assets/", self.text)
        self.assertIn(
            'gh release create "desktop-v$VERSION" release-assets/* --draft --target "$(git rev-parse HEAD | tr -d \'\\r\')"',
            self.text,
        )
        self.assertIn('--title "Deck Lab Simulator $VERSION (Windows)"', self.text)
        self.assertIn('--notes-file "$RUNNER_TEMP/companion-release-notes.md"', self.text)
        self.assertNotIn("E11-S67", self.text)


if __name__ == "__main__":
    unittest.main()
