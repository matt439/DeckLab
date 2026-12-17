"""CI change selection against disposable Git history, without network or live data."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import ci_changes


SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "ci_changes.py"
REPOSITORY = {"default_branch": "main"}


def pull_request_event(base, head, ref="main"):
    return {"pull_request": {"base": {"sha": base, "ref": ref}, "head": {"sha": head}},
            "repository": REPOSITORY}


class DocumentationPathsTests(unittest.TestCase):
    def test_only_known_documentation_paths_are_allowed(self):
        for name in (
            "README.md", "TODO.md", "AGENTS.md", "CLAUDE.md", "SECURITY.md",
            "docs/set-model-training.md", "docs/notes.rst",
            "decklab/companion/README.md", "decklab/scanner_pwa/README.md",
            "decklab/assets/fonts-licences/README.md", "decklab/lib/forge/overrides/README.md",
        ):
            with self.subTest(name=name):
                self.assertTrue(ci_changes.is_documentation(name))
        for name in (
            "decklab/tests/fixtures/sample.md",
            "decklab/tests/fixtures/forge/cardlog-failed-cast-s5.log",
            "docs/fixtures/sample.md", "docs/tests/README.md", "docs/diagram.png",
            "decklab/requirements-scan.txt", "decklab/companion/requirements-companion.txt",
            "decklab/lib/forge/overrides/etb/sample.txt",
            "decklab/assets/fonts-licences/figtree-OFL.txt", "LICENSE",
            "decklab/companion/web/index.html", "decklab/companion/web/companion.css",
            "decklab/assets/icons/icon-192.png",
            "decklab/scanner_pwa/index.html", "decklab/scanner_pwa/app.js",
            "decklab/simulation.example.json", "scripts/set_models/data/printed-promo-codes.jsonl",
            ".github/workflows/tests.yml", "scripts/ci_changes.py", "unknown/data.bin",
        ):
            with self.subTest(name=name):
                self.assertFalse(ci_changes.is_documentation(name))


class GitHistoryCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "CI Test")
        self.git("config", "user.email", "ci@example.com")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", "Initial documentation\n")
        self.first = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.PIPE).decode().strip()

    def write(self, name, text="Changed\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "Test changes")
        return self.git("rev-parse", "HEAD")


@unittest.skipUnless(shutil.which("git"), "Git is required for isolated history tests")
class ChangeHistoryTests(GitHistoryCase):
    def push(self, before, after):
        return {"before": before, "after": after}

    def run_selection(self, event_name, event=None, raw=None, missing=False):
        # Event/output files stay outside the test repository and its changed-file set.
        event_path = Path(self.temp.name) / "event.json"
        output_path = Path(self.temp.name) / "output.txt"
        if not missing:
            event_path.write_text(json.dumps(event) if raw is None else raw, encoding="utf-8")
        elif event_path.exists():
            event_path.unlink()
        output_path.write_text("existing=value\n", encoding="utf-8")
        env = dict(os.environ, GITHUB_EVENT_NAME=event_name,
                   GITHUB_EVENT_PATH=str(event_path), GITHUB_OUTPUT=str(output_path))
        for name in ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_API_URL"):
            env.pop(name, None)  # no GitHub API from a test, even on a CI runner
        result = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.root, env=env,
                                text=True, capture_output=True, check=True)
        output = output_path.read_text(encoding="utf-8")
        self.assertIn(output, ("existing=value\nrun_tests=true\n", "existing=value\nrun_tests=false\n"))
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.strip())
        return output.endswith("run_tests=true\n")

    def test_documentation_only_push_skips_suite_and_appends_cli_output(self):
        self.write("docs/set-model-training.md")
        self.write("decklab/companion/README.md")
        self.write("decklab/scanner_pwa/README.md")
        self.write("README.md", "Updated documentation\n")
        self.assertFalse(self.run_selection("push", self.push(self.first, self.commit())))

    def test_pull_request_uses_merge_base_instead_of_target_branch_tip(self):
        self.git("checkout", "-q", "-b", "feature")
        self.write("TODO.md")
        feature = self.commit()
        self.git("checkout", "-q", "--detach", self.first)
        self.write("decklab/companion/server.py", "VERSION = 2\n")
        target = self.commit()
        self.assertFalse(self.run_selection("pull_request", pull_request_event(target, feature)))
        self.assertTrue(self.run_selection("push", self.push(target, feature)))

    def test_pull_request_into_another_branch_never_skips(self):
        # Its pass would count on the same head once the pull request is retargeted to main.
        self.git("checkout", "-q", "-b", "feature")
        self.write("TODO.md")
        feature = self.commit()
        for event in (
            pull_request_event(self.first, feature, ref="work/base"),
            {"pull_request": {"base": {"sha": self.first}, "head": {"sha": feature}}, "repository": REPOSITORY},
            {"pull_request": {"base": {"sha": self.first, "ref": "main"}, "head": {"sha": feature}}},
            dict(pull_request_event(self.first, feature), repository={"default_branch": ""}),
        ):
            with self.subTest(event=event):
                self.assertTrue(self.run_selection("pull_request", event))

    def test_push_checks_all_commits_in_the_pushed_range(self):
        self.write("decklab/companion/server.py", "VERSION = 2\n")
        code_commit = self.commit()
        self.write("TODO.md")
        latest = self.commit()
        self.assertFalse(self.run_selection("push", self.push(code_commit, latest)))
        self.assertTrue(self.run_selection("push", self.push(self.first, latest)))

    def test_deletions_and_rename_keep_the_original_functional_path(self):
        fixture = "decklab/tests/fixtures/sample.md"
        self.write(fixture, "A functional Markdown fixture\n")
        base = self.commit()
        (self.root / "README.md").unlink()
        docs_deleted = self.commit()
        self.assertFalse(self.run_selection("push", self.push(base, docs_deleted)))
        self.git("mv", fixture, "moved.md")
        renamed = self.commit()
        self.assertTrue(self.run_selection("push", self.push(docs_deleted, renamed)))
        self.git("mv", "moved.md", fixture)
        moved_back = self.commit()
        self.assertTrue(self.run_selection("push", self.push(renamed, moved_back)))
        (self.root / fixture).unlink()
        self.assertTrue(self.run_selection("push", self.push(moved_back, self.commit())))

    def test_functional_text_assets_workflow_and_unknown_paths_run_suite(self):
        before = self.first
        for name in (
            "decklab/requirements-scan.txt", "decklab/lib/forge/overrides/etb/sample.txt",
            "decklab/tests/fixtures/sample.md", "decklab/scanner_pwa/app.js",
            "decklab/companion/web/companion.css", ".github/workflows/tests.yml", "new-folder/unknown.md",
        ):
            with self.subTest(name=name):
                self.write(name)
                after = self.commit()
                self.assertTrue(self.run_selection("push", self.push(before, after)))
                before = after

    def test_missing_zero_invalid_and_unavailable_history_run_suite(self):
        for event in (
            {}, None, [], {"before": self.first},
            self.push("0" * 40, self.first), self.push(self.first, "0" * 40),
            self.push("not-a-revision", self.first), self.push(self.first, 123),
            self.push("f" * 40, self.first), self.push(self.first, "f" * 40),
        ):
            with self.subTest(event=event):
                self.assertTrue(self.run_selection("push", event))
        self.assertTrue(self.run_selection("pull_request", {"pull_request": {"base": {"sha": self.first, "ref": "main"}},
                                                            "repository": REPOSITORY}))

    def test_empty_comparison_runs_suite_even_with_a_new_commit(self):
        self.assertTrue(self.run_selection("push", self.push(self.first, self.first)))
        self.assertTrue(self.run_selection("push", self.push(self.first, self.commit())))

    def test_more_than_300_changed_paths_do_not_hide_code(self):
        for number in range(305):
            self.write(f"note-{number:03}.md")
        docs = self.commit()
        self.assertFalse(self.run_selection("push", self.push(self.first, docs)))
        self.write("decklab/companion/server.py", "VERSION = 2\n")
        self.assertTrue(self.run_selection("push", self.push(self.first, self.commit())))

    def test_schedule_manual_and_unknown_events_always_run_suite(self):
        for event_name in ("schedule", "workflow_dispatch", "unknown", ""):
            with self.subTest(event_name=event_name):
                self.assertTrue(self.run_selection(event_name, missing=True))

    def test_unreadable_or_malformed_event_payload_runs_suite(self):
        self.assertTrue(self.run_selection("push", missing=True))
        for raw in ("{broken", "null", "[]", '"unexpected"'):
            with self.subTest(raw=raw):
                self.assertTrue(self.run_selection("push", raw=raw))


@unittest.skipUnless(shutil.which("git"), "Git is required for isolated history tests")
class PullRequestAlreadyTestedTests(GitHistoryCase):
    """A push merging a pull request whose own run passed on the same files skips the suite."""

    def setUp(self):
        super().setUp()
        cwd = os.getcwd()
        os.chdir(self.root)  # the selection runs Git in the current directory, as on the runner
        self.addCleanup(os.chdir, cwd)

    def merge_pull_request(self, main=None):
        self.git("checkout", "-q", "-b", "feature", self.first)
        self.write("decklab/companion/server.py", "VERSION = 2\n")
        self.head = self.commit()
        before = main or self.first
        self.git("checkout", "-q", "--detach", before)
        self.git("merge", "-q", "--no-ff", "--no-edit", self.head)
        return {"before": before, "after": self.git("rev-parse", "HEAD"), "repository": REPOSITORY}

    SUITE_JOBS = [{"name": "changes", "conclusion": "success"},
                  {"name": "Windows shard 1 of 2", "conclusion": "success"},
                  {"name": "Windows shard 2 of 2", "conclusion": "success"},
                  {"name": "Linux shard 1 of 2", "conclusion": "success"},
                  {"name": "Linux shard 2 of 2", "conclusion": "success"},
                  {"name": "tests", "conclusion": "success"}]

    def passing_run(self, **changes):
        return dict({"id": 41, "path": ci_changes.TESTS_WORKFLOW, "head_sha": self.head, "conclusion": "success",
                     "pull_requests": [{"number": 7, "base": {"ref": "main"}}]}, **changes)

    def fake_api(self, event, runs=None, pulls=None, jobs=None):
        calls = []
        if runs is None:
            runs = [self.passing_run()]
        if pulls is None:
            pulls = [{"number": 7, "merged_at": "2026-10-30T00:00:00Z", "base": {"ref": "main"},
                      "merge_commit_sha": event["after"], "head": {"sha": self.head}}]
        if jobs is None:
            jobs = self.SUITE_JOBS

        def api(path):
            calls.append(path)
            if path.startswith(f"/commits/{event['after']}/pulls"):
                return pulls
            if path.startswith("/actions/runs?"):
                self.assertIn(f"head_sha={self.head}", path)
                self.assertIn("event=pull_request", path)
                return {"workflow_runs": runs}
            if path.startswith("/actions/runs/41/jobs"):
                return {"jobs": jobs}
            raise AssertionError(path)
        return api, calls

    def test_merge_of_a_passing_up_to_date_pull_request_skips_suite(self):
        event = self.merge_pull_request()
        api, _ = self.fake_api(event)
        run, reason = ci_changes.should_run_tests("push", event, api)
        self.assertFalse(run)
        self.assertIn("#7", reason)

    def test_no_passing_tests_run_for_the_head_runs_suite(self):
        event = self.merge_pull_request()
        for runs in (
            [],
            [{"path": ".github/workflows/lint.yml", "head_sha": self.head, "conclusion": "success"}],
            [{"path": ci_changes.TESTS_WORKFLOW, "head_sha": self.first, "conclusion": "success"}],
            [{"path": ci_changes.TESTS_WORKFLOW, "head_sha": self.head, "conclusion": "failure"}],
            [self.passing_run(pull_requests=[])],
            [self.passing_run(pull_requests=[{"number": 8, "base": {"ref": "main"}}])],
            [self.passing_run(pull_requests=[{"number": 7, "base": {"ref": "work/base"}}])],
        ):
            with self.subTest(runs=runs):
                api, _ = self.fake_api(event, runs=runs)
                self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])

    def test_a_run_that_skipped_the_suite_is_not_trusted(self):
        # A documentation-only decision made against another base passes without testing anything.
        event = self.merge_pull_request()
        skipped = [job if job["name"] in ("changes", "tests") else dict(job, conclusion="skipped")
                   for job in self.SUITE_JOBS]
        for jobs in ([], skipped, [job for job in self.SUITE_JOBS if "shard" not in job["name"]]):
            with self.subTest(jobs=jobs):
                api, _ = self.fake_api(event, jobs=jobs)
                self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])

    def test_merge_into_another_branch_or_unknown_repository_runs_suite(self):
        event = self.merge_pull_request()
        pull = {"number": 7, "merged_at": "2026-10-30T00:00:00Z", "base": {"ref": "work/base"},
                "merge_commit_sha": event["after"], "head": {"sha": self.head}}
        api, _ = self.fake_api(event, pulls=[pull])
        self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])
        api, _ = self.fake_api(event)
        self.assertTrue(ci_changes.should_run_tests("push", dict(event, repository={}), api)[0])

    def test_push_that_is_not_one_merged_pull_request_runs_suite(self):
        event = self.merge_pull_request()
        merged = {"number": 7, "merged_at": "2026-10-30T00:00:00Z", "base": {"ref": "main"},
                  "merge_commit_sha": event["after"], "head": {"sha": self.head}}
        for pulls in (
            [], [dict(merged, merged_at=None)], [dict(merged, merge_commit_sha=self.first)],
            [merged, dict(merged, number=8)], [dict(merged, head={"sha": "not-a-sha"})],
        ):
            with self.subTest(pulls=pulls):
                api, calls = self.fake_api(event, pulls=pulls)
                self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])
                self.assertEqual(len(calls), 1)

    def test_main_moved_past_the_branch_runs_suite(self):
        self.git("checkout", "-q", "--detach", self.first)
        self.write("decklab/other.py", "OTHER = 1\n")
        main = self.commit()
        event = self.merge_pull_request(main)
        api, calls = self.fake_api(event)
        self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])
        self.assertEqual(len(calls), 1)

    def test_merge_result_differing_from_the_branch_runs_suite(self):
        event = self.merge_pull_request()
        self.write("decklab/companion/server.py", "VERSION = 3\n")
        self.git("commit", "-q", "--amend", "-a", "--no-edit")
        event["after"] = self.git("rev-parse", "HEAD")
        api, calls = self.fake_api(event)
        self.assertTrue(ci_changes.should_run_tests("push", event, api)[0])
        self.assertEqual(len(calls), 1)

    def test_api_failure_and_pull_request_events_never_skip_by_merge(self):
        event = self.merge_pull_request()

        def broken(path):
            raise OSError("no network")
        self.assertTrue(ci_changes.should_run_tests("push", event, broken)[0])
        pull_event = pull_request_event(self.first, self.head)
        self.assertTrue(ci_changes.should_run_tests("pull_request", pull_event, broken)[0])

    def test_documentation_only_push_needs_no_api(self):
        self.write("TODO.md")
        event = {"before": self.first, "after": self.commit(), "repository": REPOSITORY}

        def unused(path):
            raise AssertionError(path)
        self.assertFalse(ci_changes.should_run_tests("push", event, unused)[0])


if __name__ == "__main__":
    unittest.main()
