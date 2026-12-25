"""Supply-chain pins: the workflows' actions and Dependabot's file.

Read as text, without a YAML library.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GITHUB = REPO / ".github"
WORKFLOWS = GITHUB / "workflows"

USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+# v\d+\.\d+\.\d+$")


def uses_lines(path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        found = USES.match(line)
        if found:
            yield number, found.group(1), found.group(2)


@unittest.skipUnless(WORKFLOWS.is_dir(), "no .github/workflows here")
class WorkflowPinTests(unittest.TestCase):
    def test_all_workflows_are_checked(self):
        self.assertEqual({"companion-release.yml", "lint.yml", "tests.yml"},
                         {p.name for p in WORKFLOWS.glob("*.y*ml")})

    def test_every_action_is_pinned_to_a_commit_with_its_version_in_a_comment(self):
        seen = 0
        for path in sorted(WORKFLOWS.glob("*.y*ml")):
            for number, target, rest in uses_lines(path):
                where = f"{path.name}:{number}"
                if target.startswith("./"):
                    continue
                seen += 1
                self.assertRegex(target, PINNED, f"{where} isn't pinned to a full commit SHA")
                self.assertRegex(rest, VERSION_COMMENT, f"{where} needs its version as a trailing comment")
        self.assertGreater(seen, 0)

    def test_one_action_has_one_pin_everywhere(self):
        pins = {}
        for path in WORKFLOWS.glob("*.y*ml"):
            for _number, target, rest in uses_lines(path):
                name, _, ref = target.partition("@")
                pins.setdefault(name, set()).add((ref, rest.strip()))
        self.assertEqual({}, {name: refs for name, refs in pins.items() if len(refs) > 1})

    def test_every_workflow_has_explicit_permissions(self):
        for path in sorted(WORKFLOWS.glob("*.y*ml")):
            text = path.read_text(encoding="utf-8")
            self.assertRegex(text, r"(?m)^permissions:", f"{path.name} must declare explicit least-privilege permissions")

    def test_companion_release_attests_the_zip_before_attaching_it(self):
        text = (WORKFLOWS / "companion-release.yml").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^  contents: write")
        self.assertRegex(text, r"(?m)^  checks: read")
        self.assertRegex(text, r"(?m)^  id-token: write")
        self.assertRegex(text, r"(?m)^  attestations: write")
        self.assertIn("--smoke-test", text)
        self.assertIn("--draft", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("git checkout --quiet origin/main", text)
        build = text.index("scripts/build_companion_exe.py")
        attest = text.index("uses: actions/attest-build-provenance@")
        create = text.index("gh release create")
        self.assertLess(build, attest)
        self.assertLess(attest, create)
        self.assertIn("release-assets/DeckLab-${{ steps.version.outputs.version }}-windows-x64.zip", text)
        self.assertIn("release-assets/decklab-sim.jar", text)


@unittest.skipUnless(GITHUB.is_dir(), "no .github here")
class DependabotTests(unittest.TestCase):
    def setUp(self):
        self.text = (GITHUB / "dependabot.yml").read_text(encoding="utf-8")
        self.blocks = self.text.split("  - package-ecosystem: ")[1:]

    def entries(self):
        for block in self.blocks:
            ecosystem = block.splitlines()[0].strip().strip('"')
            directory = re.search(r'^\s+directory:\s*"([^"]+)"', block, re.M).group(1)
            yield ecosystem, directory, block

    def test_it_covers_each_pinned_ecosystem_where_its_manifest_is(self):
        manifests = {
            ("github-actions", "/"): ".github/workflows",
            ("pip", "/decklab/companion"): "requirements-companion.txt",
            ("pip", "/decklab"): "requirements-scan.txt",
        }
        found = set()
        for ecosystem, directory, _block in self.entries():
            key = (ecosystem, directory)
            self.assertIn(key, manifests)
            self.assertTrue((REPO / directory.strip("/") / manifests[key]).exists(),
                            f"{ecosystem} in {directory} has no {manifests[key]}")
            found.add(key)
        self.assertEqual(set(manifests), found)

    def test_everything_is_one_monthly_group(self):
        self.assertEqual(1, self.text.count("interval:"))
        self.assertRegex(self.text, r'(?m)^multi-ecosystem-groups:\n  upkeep:\n    schedule:\n      interval: "monthly"$')
        for ecosystem, directory, block in self.entries():
            self.assertIn('multi-ecosystem-group: "upkeep"', block, f"{ecosystem} {directory}")
            self.assertIn('patterns: ["*"]', block, f"{ecosystem} {directory}")


if __name__ == "__main__":
    unittest.main()
