"""Guard-order regressions use only fake projects and files in disposable subprocesses."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).absolute().parents[3]


class FixtureRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="decklab-fixture-runner-")
        self.addCleanup(self.temp.cleanup)
        # TEMP may use an 8.3 spelling on Windows. Match the copied runner's
        # resolved project root before deriving any fake config or environment.
        self.root = Path(self.temp.name).resolve()
        for name in ("fixture_runtime.py", "test_fixtures.py", "test_shard.py", "test_report.py"):
            self.write("scripts/" + name, (ROOT / "scripts" / name).read_text(encoding="utf-8"))
        for name in ("decklab/__init__.py", "decklab/lib/__init__.py"):
            self.write(name, "")
        self.write("decklab/config.json", "FAKE PRIVATE CANARY")
        self.write("decklab/simulation.local.json", "FAKE LOCAL SIMULATION CANARY")
        self.write("decklab/lib/config.py", "from pathlib import Path\nCONFIG_FILE = Path(__file__).parent.parent / 'config.json'\n")
        self.write("decklab/lib/venv.py", "import os, site, sys\ndef activate():\n"
                   "    path = os.environ['FAKE_PACKAGES']\n"
                   "    if path not in sys.path: site.addsitedir(path)\n")
        self.write("packages/canary.pth", "import os; open(os.environ['PTH_MARKER'], 'w').write('executed')\n")
        self.write("decklab/tests/__init__.py", r"""
            import os
            from pathlib import Path
            from decklab.lib import config, venv
            assert not config.CONFIG_FILE.exists(), 'private config was visible before test package import'
            assert not config.CONFIG_FILE.with_name('simulation.local.json').exists(), 'local simulation settings were visible'
            assert 'DECKLAB_FORGE_TESTS' not in os.environ, 'real Forge opt-in survived'
            assert 'DECKLAB_CONFIG_EXTRA' not in os.environ, 'external config override survived'
            assert 'DECKLAB_DATA_DIR' not in os.environ, 'external data dir survived'
            venv.activate()
            Path(os.environ['IMPORT_MARKER']).write_text('protected package imported')
        """)
        self.write("decklab/tests/test_probe.py", r"""
            import builtins, io, os, unittest
            from pathlib import Path
            from scripts import fixture_runtime as guard
            from decklab.lib import config

            @unittest.skipUnless(os.environ.get('DECKLAB_FORGE_TESTS'), 'opt-in real Forge tests disabled')
            class ForgeOptInTests(unittest.TestCase):
                def test_never_runs(self):
                    raise AssertionError('opt-in Forge test was not skipped')

            class UnitTests(unittest.TestCase):
                def test_ordering_and_idempotent_install(self):
                    before = (builtins.open, io.open, os.open, Path.open, Path.exists)
                    guard.install()
                    self.assertEqual(before, (builtins.open, io.open, os.open, Path.open, Path.exists))
                    self.assertNotIn('DECKLAB_FORGE_TESTS', os.environ)

                def test_paths_and_ordinary_temp_config(self):
                    private = config.CONFIG_FILE
                    variants = [private, str(private), os.fsencode(private), private.parent / 'unused' / '..' / private.name,
                                Path('decklab') / 'config.json']
                    if os.name == 'nt':
                        variants.extend([str(private).upper(), '\\\\?\\' + str(private)])
                        self.assertEqual(guard._lexical('\\\\?\\UNC\\fixture.invalid\\share\\config.json'),
                                         guard._lexical('\\\\fixture.invalid\\share\\config.json'))
                    for variant in variants:
                        for opener in [lambda p: builtins.open(file=p), io.open, Path.open,
                                       io.FileIO, lambda p: io.FileIO(p, 'w'),
                                       lambda p: os.open(p, os.O_RDONLY), lambda p: Path(os.fsdecode(p)).read_text(),
                                       lambda p: Path(os.fsdecode(p)).write_text('DO NOT WRITE')]:
                            with self.assertRaises(FileNotFoundError):
                                opener(variant)
                    for operation in [lambda: private.unlink(), lambda: os.replace(private, private.with_name('moved')),
                                      lambda: os.rename(private.with_name('other'), private),
                                      lambda: os.rename('config.json', 'other', src_dir_fd=0),
                                      lambda: os.replace('other', 'config.json', dst_dir_fd=0),
                                      lambda: os.link('other', 'config.json', dst_dir_fd=0)]:
                        with self.assertRaises(FileNotFoundError):
                            operation()
                    self.assertFalse(private.exists())
                    self.assertFalse(private.is_file())
                    self.assertFalse(os.path.exists(private))
                    self.assertFalse(os.path.isfile(private))
                    with self.assertRaises(FileNotFoundError):
                        private.with_name('simulation.local.json').read_text()
                    fixture = private.parent / 'fixture' / 'config.json'
                    fixture.parent.mkdir()
                    fixture.write_text('temporary configuration')
                    local_simulation = fixture.with_name('simulation.local.json')
                    local_simulation.write_text('temporary local simulation')
                    self.assertEqual(local_simulation.read_text(), 'temporary local simulation')
                    self.assertEqual(fixture.read_text(), 'temporary configuration')
                    with builtins.open(file=fixture, mode='r') as stream:
                        self.assertEqual(stream.read(), 'temporary configuration')
                    import shutil, tempfile
                    shutil.rmtree(fixture.parent)
                    self.assertFalse(fixture.parent.exists())
                    folder = tempfile.TemporaryDirectory()
                    (Path(folder.name) / 'nested').mkdir()
                    for leaf in ('config.json', 'nested/config.json', 'nested/simulation.local.json'):
                        (Path(folder.name) / leaf).write_text('temporary')
                    folder.cleanup()
                    self.assertFalse(os.path.exists(folder.name))
                    with self.assertRaises(FileNotFoundError):
                        private.unlink()

                def test_saved_script_spawn(self):
                    import multiprocessing
                    from fake_worker import worker
                    output = Path(os.environ['WORKER_RESULT'])
                    child = multiprocessing.get_context('spawn').Process(target=worker, args=(str(output),))
                    child.start()
                    child.join(20)
                    if child.is_alive():
                        child.terminate()
                        child.join(5)
                        self.fail('disposable fake worker did not finish')
                    self.assertFalse(child.is_alive(), 'fake worker did not finish')
                    self.assertEqual(child.exitcode, 0)
                    self.assertEqual(output.read_text(), '__mp_main__:guarded')

                def test_protect_suite_applies_registered_runtime_skips(self):
                    class Sample(unittest.TestCase):
                        def test_skipped(self):
                            raise AssertionError('should be skipped')
                        def test_runs(self):
                            self.assertTrue(True)
                    skipped_case = Sample('test_skipped')
                    suite = unittest.TestSuite([skipped_case, Sample('test_runs')])
                    key = skipped_case.id()
                    old = dict(guard.RUNTIME_SKIPS)
                    guard.RUNTIME_SKIPS[key] = 'explicit runtime skip'
                    try:
                        guard.protect_suite(suite)
                        result = unittest.TestResult()
                        suite.run(result)
                    finally:
                        guard.RUNTIME_SKIPS.clear()
                        guard.RUNTIME_SKIPS.update(old)
                    self.assertEqual(len(result.skipped), 1)
                    self.assertEqual(result.skipped[0][1], 'explicit runtime skip')
                    self.assertEqual(result.testsRun, 2)
                    self.assertTrue(result.wasSuccessful())
        """)
        self.write("fake_worker.py", r"""
            import os, sys
            from pathlib import Path
            from scripts import fixture_runtime as guard
            from decklab.lib import config
            assert guard._installed and not config.CONFIG_FILE.exists()
            assert 'DECKLAB_FORGE_TESTS' not in os.environ
            def worker(output):
                main = sys.modules['__main__']
                assert Path(main.__file__).name in {'test_fixtures.py', 'test_shard.py'}
                Path(output).write_text(main.__name__ + ':guarded')
        """)
        self.write("bootstrap.py", r"""
            import builtins, io, json, os, runpy, sys
            from pathlib import Path
            root = Path(__file__).parent
            sys.path.insert(0, str(root))
            # Sentinels point ONLY at fake TEMP files. Even broken production guard order
            # cannot open a real local config here.
            private = {os.path.normcase(os.path.abspath(root / 'decklab/config.json')),
                       os.path.normcase(os.path.abspath(root / 'decklab/simulation.local.json'))}
            def sentry(original):
                def open_file(path=None, *args, **kwargs):
                    if path is None and 'file' in kwargs:
                        path = kwargs.pop('file')
                    if not isinstance(path, int) and os.path.normcase(os.path.abspath(os.fsdecode(path))) in private:
                        (root / 'underlying-open').write_text('FAKE private file open attempted')
                        raise AssertionError('FAKE private open sentry; never delegates')
                    return original(path, *args, **kwargs)
                return open_file
            builtins.open, io.open, os.open = sentry(builtins.open), sentry(io.open), sentry(os.open)
            mode, *args = sys.argv[1:]
            if mode == 'canonical_paths':
                canonical = root.resolve()
                assert root == canonical, 'fake bootstrap root is not canonical'
                assert Path(os.environ['FAKE_PACKAGES']) == canonical / 'packages', 'fake launch root is not canonical'
                print('canonical launch paths')
                mode = 'fixtures'
            if mode == 'broken_order':
                from scripts import fixture_runtime
                fixture_runtime.install = lambda *args: None
                mode = 'fixtures'
            elif mode == 'blocked_audit':
                def refuse_hook(event, args):
                    if event == 'sys.addaudithook':
                        raise RuntimeError('fake refusal')
                sys.addaudithook(refuse_hook)
                mode = 'fixtures'
            if mode in {'fixtures', 'shard'}:
                entry = root / 'scripts' / ('test_fixtures.py' if mode == 'fixtures' else 'test_shard.py')
                sys.argv = [str(entry), *args]
                runpy.run_path(str(entry), run_name='__main__')
            elif mode == 'mp_metadata':
                for name in ['test_fixtures.py', 'test_shard.py']:
                    metadata = runpy.run_path(str(root / 'scripts' / name), run_name='__mp_main__')
                    assert metadata['__name__'] == '__mp_main__' and metadata['fixture_runtime']._installed
                print('mp metadata guarded')
            elif mode == 'partition':
                from scripts import test_fixtures, test_shard
                full = {case.id() for case in test_shard.tests_of(test_fixtures.load())}
                portions = [[case.id() for case in test_shard.tests_of(test_shard.shard(i, 4)[1])] for i in range(4)]
                joined = [case for part in portions for case in part]
                assert len(joined) == len(set(joined)) and set(joined) == full
                print(json.dumps({'cases': len(full), 'parts': list(map(len, portions))}))
        """)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")

    def run_fake(self, mode, *args):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env.pop("GITHUB_STEP_SUMMARY", None)        # the fake shard's report stays out of CI's summary
        env.update({"FAKE_PACKAGES": str(self.root / "packages"),
                    "DECKLAB_FORGE_TESTS": "1",
                    "DECKLAB_CONFIG_EXTRA": str(self.root / "leak.json"),
                    "DECKLAB_DATA_DIR": str(self.root / "leak-data"),
                    "PTH_MARKER": str(self.root / "pth-executed"),
                    "IMPORT_MARKER": str(self.root / "package-imported"),
                    "WORKER_RESULT": str(self.root / "worker-result")})
        return subprocess.run([sys.executable, str(self.root / "bootstrap.py"), mode, *args], cwd=self.root,
                              env=env, capture_output=True, text=True, encoding="utf-8", timeout=40)

    def assert_safe_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for marker in ("underlying-open", "pth-executed"):
            self.assertFalse((self.root / marker).exists(), marker)
        self.assertEqual((self.root / "decklab/config.json").read_text(), "FAKE PRIVATE CANARY")
        self.assertEqual((self.root / "decklab/simulation.local.json").read_text(), "FAKE LOCAL SIMULATION CANARY")

    def test_targeted_names_install_before_package_import(self):
        result = self.run_fake("fixtures", "decklab.tests.test_probe.UnitTests.test_ordering_and_idempotent_install")
        self.assert_safe_success(result)
        self.assertIn("Ran 1 test", result.stderr)

    def test_aliased_temp_root_uses_one_canonical_launch_and_guard_root(self):
        # A lexical alias exercises the launch contract on every platform; the
        # hosted Windows failure used the TEMP ancestor's RUNNER~1 spelling.
        with tempfile.TemporaryDirectory(prefix="decklab-fixture-alias-") as directory:
            owned = Path(directory)
            (owned / "launch").mkdir()
            aliased = SimpleNamespace(name=str(owned / "launch" / ".."), cleanup=lambda: None)
            case = type(self)("test_targeted_names_install_before_package_import")
            try:
                with mock.patch.object(tempfile, "TemporaryDirectory", return_value=aliased):
                    case.setUp()
                result = case.run_fake("canonical_paths")
                case.assert_safe_success(result)
                self.assertIn("canonical launch paths", result.stdout)
            finally:
                case.doCleanups()

    def test_default_discovery_preserves_fixture_io_and_skips_opt_in_forge_cases(self):
        result = self.run_fake("fixtures")
        self.assert_safe_success(result)
        self.assertIn("skipped=1", result.stderr)

    def test_shard_cli_has_the_same_preimport_guards(self):
        result = self.run_fake("shard", "0", "1")
        self.assert_safe_success(result)
        self.assertIn("Shard 1 of 1", result.stdout)
        self.assertIn("skipped=1", result.stderr)

    def test_programmatic_shards_preserve_exact_discovery_without_duplicates(self):
        result = self.run_fake("partition")
        self.assert_safe_success(result)
        counts = json.loads(result.stdout)
        self.assertEqual(sum(counts["parts"]), counts["cases"])
        self.assertEqual(counts["cases"], 5)

    def test_saved_script_mp_metadata_installs_without_running_main(self):
        result = self.run_fake("mp_metadata")
        self.assert_safe_success(result)
        self.assertIn("mp metadata guarded", result.stdout)

    def test_rejected_raw_io_guard_fails_closed_before_test_package_import(self):
        result = self.run_fake("blocked_audit")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Fixture raw-file guard could not be installed", result.stderr)
        self.assertFalse((self.root / "package-imported").exists())
        self.assertFalse((self.root / "underlying-open").exists())

    def test_guard_order_regression_fails_using_only_fake_resources(self):
        result = self.run_fake("broken_order", "decklab.tests.test_probe.UnitTests.test_ordering_and_idempotent_install")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("private config was visible", result.stderr)
