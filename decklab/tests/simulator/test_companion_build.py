"""Packaging and build-contract tests for DeckLab.exe (lean zero-DB desktop app).

Runs cleanly in CI on Windows and Linux without PyInstaller, uv, Java, or Forge installed.
"""
import ast
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
SPEC_PATH = REPO / "scripts" / "decklab_companion.spec"
LAUNCHER_PATH = REPO / "scripts" / "companion_launcher.py"
BUILD_SCRIPT_PATH = REPO / "scripts" / "build_companion_exe.py"
REQUIREMENTS_PATH = REPO / "decklab" / "companion" / "requirements-companion.txt"
README_PATH = REPO / "decklab" / "companion" / "README.md"
GITIGNORE_PATH = REPO / ".gitignore"


def _load_build_script():
    spec = importlib.util.spec_from_file_location("build_companion_exe", BUILD_SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_exe = _load_build_script()


def _git_available():
    if not shutil.which("git"):
        return False
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True).returncode == 0
    except OSError:
        return False


def _make_stub_repo(root, *, include_companion=True, include_prebuilt=False, include_icon=False):
    """Create a minimal synthetic repo tree with all companion packaging inputs."""
    files = {
        "scripts/companion_launcher.py": "from decklab.companion.__main__ import main\n",
        "scripts/decklab_companion.spec": "# spec\n",
        "decklab/companion/requirements-companion.txt": (
            "tzdata==2026.5\n"
            "# build-requires: pyinstaller==6.22.3, pillow==13.0.0\n"
        ),
        "decklab/companion/web/base.css": "body {}\n",
        "decklab/companion/web/symbols.js": "window.SYMBOLS = {};\n",
        "decklab/assets/fonts/figtree.woff2": "font",
        "decklab/assets/fonts/figtree-italic.woff2": "italic-font",
        "decklab/assets/fonts/jetbrains-mono.woff2": "mono-font",
        "decklab/assets/icons/apple-touch-icon.png": "apple-png",
        "decklab/assets/icons/icon-32.png": "png32",
        "decklab/assets/icons/icon-192.png": "png192",
        "decklab/assets/icons/icon-512.png": "png512",
        "decklab/simulation.json": '{"version": 1}\n',
        "decklab/lib/forge/ai-profiles/DLAggro.ai": "profile\n",
        "decklab/lib/forge/overrides/sets.json": '{"version": 1, "sets": {}}\n',
        "decklab/lib/forge/overrides/etb/sample.txt": "Name:Sample\n",
        "decklab/lib/forge/java/decklab/DeckLabSim.java": "class DeckLabSim {}\n",
        "decklab/assets/fonts-licences/figtree-OFL.txt": "OFL\n",
    }
    if include_companion:
        files["decklab/companion/__main__.py"] = "def main(): return 0\n"
        files["decklab/companion/web/index.html"] = "<!doctype html><title>Deck Lab</title>\n"
        files["decklab/companion/web/companion.js"] = "'use strict';\n"
    if include_prebuilt:
        files["decklab/lib/forge/prebuilt/decklab-sim.jar"] = "jar-bytes"
        files["decklab/lib/forge/prebuilt/decklab-sim.json"] = "{}"
    if include_icon:
        files["build/decklab.ico"] = "ico-bytes"
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _eval_spec(repo_root, *, env_overrides=None):
    """Execute scripts/decklab_companion.spec with mocked PyInstaller symbols."""
    recorded = {"collect_data_files": []}

    class _Analysis:
        def __init__(self, scripts, **kwargs):
            self.scripts = list(scripts)
            self.pure = ["pure"]
            self.binaries = list(kwargs.get("binaries") or [])
            self.datas = list(kwargs.get("datas") or [])
            self.kwargs = kwargs
            recorded["analysis"] = self

    class _PYZ:
        def __init__(self, pure):
            self.pure = pure
            recorded["pyz"] = self

    class _EXE:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs
            recorded["exe"] = self

    class _COLLECT:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs
            recorded["collect"] = self

    def _collect_data_files(pkg, *args, **kwargs):
        recorded["collect_data_files"].append(pkg)
        return [(f"/fake/{pkg}/zoneinfo", f"{pkg}/zoneinfo")]

    pyi_pkg = types.ModuleType("PyInstaller")
    pyi_utils = types.ModuleType("PyInstaller.utils")
    pyi_hooks = types.ModuleType("PyInstaller.utils.hooks")
    pyi_hooks.collect_data_files = _collect_data_files
    pyi_utils.hooks = pyi_hooks
    pyi_pkg.utils = pyi_utils

    env = {"DECKLAB_BUILD_ROOT": str(repo_root)}
    if env_overrides:
        env.update(env_overrides)

    namespace = {
        "__file__": str(SPEC_PATH),
        "SPECPATH": str(repo_root / "scripts"),
        "Analysis": _Analysis,
        "PYZ": _PYZ,
        "EXE": _EXE,
        "COLLECT": _COLLECT,
    }
    source = SPEC_PATH.read_text(encoding="utf-8")
    with (
        mock.patch.dict(
            sys.modules,
            {"PyInstaller": pyi_pkg, "PyInstaller.utils": pyi_utils, "PyInstaller.utils.hooks": pyi_hooks},
        ),
        mock.patch.dict(os.environ, env, clear=False),
    ):
        if not env_overrides or "DECKLAB_BUILD_CONSOLE" not in env_overrides:
            os.environ.pop("DECKLAB_BUILD_CONSOLE", None)
        if not env_overrides or "DECKLAB_BUILD_ICON" not in env_overrides:
            os.environ.pop("DECKLAB_BUILD_ICON", None)
        exec(compile(source, str(SPEC_PATH), "exec"), namespace)
    return recorded, namespace


class RequirementsTests(unittest.TestCase):
    def test_runtime_dependencies_contain_only_pinned_tzdata(self):
        self.assertTrue(REQUIREMENTS_PATH.is_file())
        parsed = build_exe.check_requirements_hygiene(REQUIREMENTS_PATH)
        names = {name for name, _ in parsed}
        self.assertEqual(names, {"tzdata"})

    def test_build_only_pins_include_pyinstaller_and_pillow(self):
        reqs = build_exe.build_requirements(REQUIREMENTS_PATH)
        self.assertTrue(any(r.startswith("pyinstaller==") for r in reqs), reqs)
        self.assertTrue(any(r.startswith("pillow==") for r in reqs), reqs)
        pin = build_exe.build_pyinstaller_requirement(REQUIREMENTS_PATH)
        self.assertTrue(pin.startswith("pyinstaller=="), f"Expected pinned pyinstaller, got {pin!r}")

    def test_requirements_hygiene_rejects_db_ml_cv_gui_or_unpinned_entries(self):
        with tempfile.TemporaryDirectory(prefix="decklab-req-test-") as folder:
            for bad in (
                "psycopg[binary]==3.3.6\n",
                "torch==2.5.0\n",
                "opencv-python-headless==5.1.0.95\n",
                "onnxruntime==1.30.0\n",
                "numpy==2.5.5\n",
                "pillow==13.0.0\n",
                "pystray==0.19.5\n",
                "tzdata>=2026.5\n",
                "# empty only\n",
            ):
                with self.subTest(bad=bad):
                    path = Path(folder) / "req.txt"
                    path.write_text(bad, encoding="utf-8")
                    with self.assertRaises(build_exe.BuildError):
                        build_exe.check_requirements_hygiene(path)


class GitignoreTests(unittest.TestCase):
    def test_gitignore_lists_companion_build_outputs(self):
        lines = {line.strip() for line in GITIGNORE_PATH.read_text(encoding="utf-8").splitlines()}
        for entry in (
            ".build-venv/",
            "dist/",
            "build/",
            "decklab/data/forge/prebuilt/",
            "decklab/lib/forge/prebuilt/",
        ):
            self.assertIn(entry, lines, f"Missing .gitignore entry: {entry}")

    @unittest.skipUnless(_git_available(), "requires git checkout")
    def test_git_check_ignore_matches_companion_build_artifacts(self):
        sample_paths = (
            ".build-venv/Scripts/python.exe",
            "dist/DeckLab/DeckLab.exe",
            "build/decklab.ico",
            "decklab/data/forge/prebuilt/decklab-sim.jar",
            "decklab/lib/forge/prebuilt/decklab-sim.jar",
        )
        for rel in sample_paths:
            with self.subTest(rel=rel):
                done = subprocess.run(
                    ["git", "check-ignore", "--no-index", "--", rel],
                    cwd=REPO,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(done.returncode, 0, f"git did not ignore {rel}: {done.stderr}")
                self.assertEqual(done.stdout.strip(), rel)


class SpecAndLauncherTests(unittest.TestCase):
    def test_spec_and_launcher_parse_cleanly(self):
        ast.parse(SPEC_PATH.read_text(encoding="utf-8"), filename=str(SPEC_PATH))
        launcher_text = LAUNCHER_PATH.read_text(encoding="utf-8")
        ast.parse(launcher_text, filename=str(LAUNCHER_PATH))
        self.assertIn("freeze_support()", launcher_text)
        self.assertIn("decklab.companion.__main__", launcher_text)

    def test_spec_bundles_required_assets_excludes_bloat_and_defaults_windowed(self):
        with tempfile.TemporaryDirectory(prefix="decklab-spec-test-") as folder:
            root = Path(folder)
            _make_stub_repo(root, include_companion=True, include_prebuilt=False, include_icon=True)
            recorded, _ = _eval_spec(root)

            analysis = recorded["analysis"]
            self.assertEqual(Path(analysis.scripts[0]).name, "companion_launcher.py")
            self.assertIn(str(root.resolve()), analysis.kwargs["pathex"])

            excludes = set(analysis.kwargs["excludes"])
            for pkg in (
                "cv2",
                "onnxruntime",
                "numpy",
                "PIL",
                "pystray",
                "psycopg",
                "psycopg_binary",
                "psycopg_c",
                "psycopg_pool",
                "torch",
                "pytest",
                "tkinter",
                "decklab.tests",
                "decklab.lib.scan",
            ):
                self.assertIn(pkg, excludes)
            for retired_pkg in (
                "decklab.db",
                "decklab.ui_review",
                "decklab.lib.goldfish",
                "decklab.lib.scan_art",
                "decklab.lib.scan_ctc",
                "decklab.lib.scan_focus",
                "decklab.lib.scan_image",
                "decklab.lib.scan_model",
                "decklab.lib.scan_ort",
                "decklab.lib.scan_partial_title",
                "decklab.lib.scan_scene_text",
                "decklab.lib.scan_set_model",
                "decklab.lib.scan_tesseract_card",
                "decklab.lib.scan_trace",
                "decklab.lib.set_model_bundle",
            ):
                self.assertNotIn(retired_pkg, excludes)

            self.assertTrue((REPO / "decklab" / "lib" / "scan" / "__init__.py").is_file())
            stale_scan_files = list((REPO / "decklab" / "lib").glob("scan*.py"))
            if (REPO / "decklab" / "lib" / "set_model_bundle.py").exists():
                stale_scan_files.append(REPO / "decklab" / "lib" / "set_model_bundle.py")
            self.assertEqual(stale_scan_files, [], f"Stale flat scan modules remain: {stale_scan_files}")
            for mod in sorted(m for m in excludes if m.startswith("decklab.")):
                rel = REPO.joinpath(*mod.split("."))
                self.assertTrue(
                    rel.with_suffix(".py").is_file() or (rel / "__init__.py").is_file(),
                    f"EXCLUDES references nonexistent internal module: {mod}",
                )

            hidden = set(analysis.kwargs["hiddenimports"])
            for mod in ("tzdata", "ctypes", "decklab.companion.__main__", "decklab.companion.tray"):
                self.assertIn(mod, hidden)
            for mod in sorted(m for m in hidden if m.startswith("decklab.")):
                rel = REPO.joinpath(*mod.split("."))
                self.assertTrue(
                    rel.with_suffix(".py").is_file() or (rel / "__init__.py").is_file(),
                    f"HIDDEN_IMPORTS references nonexistent internal module: {mod}",
                )
            for removed in (
                "cv2",
                "onnxruntime",
                "numpy",
                "PIL.Image",
                "pystray._win32",
                "decklab.companion.tls",
                "decklab.companion.scan_service",
                "decklab.lib.goldfish",
            ):
                self.assertNotIn(removed, hidden)

            self.assertIn("tzdata", recorded["collect_data_files"])
            self.assertEqual(analysis.binaries, [])

            bundled_paths = [f"{dst}/{Path(src).name}" for src, dst in analysis.datas]
            self.assertEqual(
                len(bundled_paths),
                len(set(bundled_paths)),
                f"Duplicate datas target paths found: {bundled_paths}",
            )

            targets = {dst for _, dst in analysis.datas}
            for expected_dst in (
                "decklab/companion/web",
                "decklab/companion/assets",
                "decklab/assets/fonts",
                "decklab/assets/icons",
                "decklab/assets/fonts-licences",
                "decklab",
                "decklab/lib/forge/ai-profiles",
                "decklab/lib/forge/overrides",
                "decklab/lib/forge/overrides/etb",
                "decklab/lib/forge/java/decklab",
            ):
                self.assertIn(expected_dst, targets)
            self.assertNotIn("decklab/lib/forge/prebuilt", targets)
            self.assertNotIn("decklab/companion/web/shared", targets)

            bundled_set = set(bundled_paths)
            for required_asset in (
                "decklab/companion/web/base.css",
                "decklab/companion/web/symbols.js",
                "decklab/assets/icons/icon-32.png",
                "decklab/assets/fonts/figtree.woff2",
                "decklab/assets/fonts/jetbrains-mono.woff2",
                "decklab/companion/assets/decklab.ico",
            ):
                self.assertIn(required_asset, bundled_set)
            for unused_asset in (
                "decklab/assets/icons/apple-touch-icon.png",
                "decklab/assets/icons/icon-192.png",
                "decklab/assets/icons/icon-512.png",
                "decklab/assets/fonts/figtree-italic.woff2",
            ):
                self.assertNotIn(unused_asset, bundled_set)

            self.assertEqual(recorded["exe"].kwargs["name"], "DeckLab")
            self.assertIs(recorded["exe"].kwargs["console"], False)
            self.assertIs(recorded["exe"].kwargs["exclude_binaries"], True)
            self.assertTrue(recorded["exe"].kwargs["icon"].endswith("decklab.ico"))
            self.assertEqual(recorded["collect"].kwargs["name"], "DeckLab")

    def test_spec_includes_prebuilt_simjar_and_console_override_when_enabled(self):
        with tempfile.TemporaryDirectory(prefix="decklab-spec-opt-") as folder:
            root = Path(folder)
            _make_stub_repo(root, include_companion=True, include_prebuilt=True, include_icon=False)
            recorded, _ = _eval_spec(root, env_overrides={"DECKLAB_BUILD_CONSOLE": "1"})
            targets = {dst for _, dst in recorded["analysis"].datas}
            self.assertIn("decklab/lib/forge/prebuilt", targets)
            self.assertNotIn("decklab/companion/assets", targets)
            self.assertIs(recorded["exe"].kwargs["console"], True)
            self.assertTrue(recorded["exe"].kwargs["icon"].endswith("icon-512.png"))


class BuildScriptTests(unittest.TestCase):
    def test_cli_parser_accepts_all_expected_flags_including_version(self):
        parser = build_exe.build_parser()
        defaults = parser.parse_args([])
        self.assertFalse(defaults.clean)
        self.assertFalse(defaults.console)
        self.assertFalse(defaults.skip_simjar)
        self.assertFalse(defaults.smoke_test)
        self.assertFalse(defaults.zip)
        self.assertIsNone(defaults.forge_dir)
        self.assertIsNone(defaults.version)

        parsed = parser.parse_args([
            "--clean",
            "--console",
            "--skip-simjar",
            "--forge-dir",
            "/opt/forge",
            "--smoke-test",
            "--zip",
            "--version",
            "0.2.0",
            "--smoke-timeout",
            "15",
        ])
        self.assertTrue(parsed.clean)
        self.assertTrue(parsed.console)
        self.assertTrue(parsed.skip_simjar)
        self.assertEqual(parsed.forge_dir, "/opt/forge")
        self.assertTrue(parsed.smoke_test)
        self.assertTrue(parsed.zip)
        self.assertEqual(parsed.version, "0.2.0")
        self.assertEqual(parsed.smoke_timeout, 15.0)

    def test_release_zip_name_validation(self):
        self.assertEqual(build_exe.release_zip_name(None), "DeckLab-windows-x64.zip")
        self.assertEqual(build_exe.release_zip_name(""), "DeckLab-windows-x64.zip")
        self.assertEqual(build_exe.release_zip_name("0.1.0"), "DeckLab-0.1.0-windows-x64.zip")
        for bad in ("../evil", "1.0/2.0", "1.0 beta", "-leading"):
            with self.subTest(bad=bad):
                with self.assertRaises(build_exe.BuildError):
                    build_exe.release_zip_name(bad)

    def test_refuses_to_touch_repo_dot_venv(self):
        with self.assertRaises(build_exe.BuildError):
            build_exe.ensure_build_venv(REPO / ".venv", REQUIREMENTS_PATH, repo=REPO)

    def test_ensure_build_venv_falls_back_to_stdlib_venv_without_uv(self):
        with tempfile.TemporaryDirectory(prefix="decklab-venv-fallback-") as folder:
            root = Path(folder)
            req = root / "requirements-companion.txt"
            req.write_text("tzdata==2026.5\n# build-requires: pyinstaller==6.22.3, pillow==13.0.0\n", encoding="utf-8")
            venv_dir = root / ".build-venv"
            expected_py = build_exe.venv_python_path(venv_dir)
            calls = []

            def fake_run(cmd, *, cwd=None, env=None, label=None):
                calls.append(list(cmd))
                if "-m" in cmd and "venv" in cmd:
                    expected_py.parent.mkdir(parents=True, exist_ok=True)
                    expected_py.write_bytes(b"py")

            with (
                mock.patch.object(build_exe.shutil, "which", return_value=None),
                mock.patch.object(build_exe, "_run", side_effect=fake_run),
            ):
                py = build_exe.ensure_build_venv(venv_dir, req, repo=root)

            self.assertEqual(py, expected_py)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][1:], ["-m", "venv", str(venv_dir)])
            self.assertEqual(
                calls[1],
                [str(expected_py), "-m", "pip", "install", "-r", str(req), "pyinstaller==6.22.3", "pillow==13.0.0"],
            )

    def test_asset_manifest_passes_for_shared_repo_assets_and_detects_missing(self):
        shared = build_exe.asset_manifest(REPO, require_companion=False)
        self.assertTrue(shared["ok"], f"Missing shared build assets: {shared['missing']}")
        with tempfile.TemporaryDirectory(prefix="decklab-manifest-") as folder:
            root = Path(folder)
            _make_stub_repo(root, include_companion=True, include_prebuilt=True)
            full = build_exe.asset_manifest(root, require_companion=True)
            self.assertTrue(full["ok"], full["missing"])
            self.assertIn("decklab/lib/forge/prebuilt", full["optional_present"])
            self.assertIn("decklab/assets/fonts-licences", full["optional_present"])
            (root / "decklab" / "companion" / "web" / "symbols.js").unlink()
            broken = build_exe.asset_manifest(root, require_companion=True)
            self.assertFalse(broken["ok"])
            self.assertIn("decklab/companion/web/symbols.js", broken["missing"])

    def test_bundle_hygiene_rejects_db_ml_cv_pillow_and_pystray(self):
        with tempfile.TemporaryDirectory(prefix="decklab-hygiene-") as folder:
            bundle = Path(folder) / "DeckLab"
            internal = bundle / "_internal"
            internal.mkdir(parents=True)
            (bundle / "DeckLab.exe").write_bytes(b"exe")
            (internal / "tzdata").mkdir()
            (internal / "decklab").mkdir()
            build_exe.verify_bundle_hygiene(bundle)

            for offending, is_dir in (
                ("psycopg_binary", True),
                ("torch.dll", False),
                ("cv2", True),
                ("opencv_videoio_ffmpeg510_64.dll", False),
                ("onnxruntime", True),
                ("numpy.libs", True),
                ("PIL", True),
                ("pystray", True),
            ):
                with self.subTest(offending=offending):
                    target = internal / offending
                    if is_dir:
                        target.mkdir()
                    else:
                        target.write_bytes(b"dll")
                    try:
                        with self.assertRaises(build_exe.BuildError) as ctx:
                            build_exe.verify_bundle_hygiene(bundle)
                        self.assertIn(offending, str(ctx.exception))
                    finally:
                        if is_dir:
                            shutil.rmtree(target)
                        else:
                            target.unlink()

    def test_create_release_zip_writes_default_and_versioned_archives(self):
        with tempfile.TemporaryDirectory(prefix="decklab-zip-") as folder:
            root = Path(folder)
            bundle = root / "DeckLab"
            (bundle / "_internal").mkdir(parents=True)
            (bundle / "DeckLab.exe").write_bytes(b"fake-exe")
            (bundle / "_internal" / "data.txt").write_text("hello\n", encoding="utf-8")

            zip_path, sha_path, digest = build_exe.create_release_zip(bundle, out_dir=root)
            self.assertEqual(zip_path.name, "DeckLab-windows-x64.zip")
            self.assertEqual(sha_path.name, "DeckLab-windows-x64.zip.sha256")
            self.assertEqual(digest, hashlib.sha256(zip_path.read_bytes()).hexdigest())
            self.assertEqual(sha_path.read_text(encoding="utf-8"), f"{digest}  DeckLab-windows-x64.zip\n")
            with zipfile.ZipFile(zip_path) as zf:
                self.assertEqual(zf.namelist(), ["DeckLab/DeckLab.exe", "DeckLab/_internal/data.txt"])

            vzip, vsha, vdigest = build_exe.create_release_zip(
                bundle, out_dir=root, zip_name=build_exe.release_zip_name("0.1.0")
            )
            self.assertEqual(vzip.name, "DeckLab-0.1.0-windows-x64.zip")
            self.assertEqual(vsha.name, "DeckLab-0.1.0-windows-x64.zip.sha256")
            self.assertEqual(vsha.read_text(encoding="utf-8"), f"{vdigest}  DeckLab-0.1.0-windows-x64.zip\n")

    def test_precompile_simjar_handles_skip_missing_and_mocked_build(self):
        with tempfile.TemporaryDirectory(prefix="decklab-simjar-") as folder:
            root = Path(folder)
            skipped = build_exe.precompile_simjar(Path(sys.executable), repo=root, skip=True)
            self.assertEqual(skipped["status"], "skipped")

            no_script = build_exe.precompile_simjar(Path(sys.executable), repo=root, skip=False)
            self.assertEqual(no_script["status"], "skipped")

            with self.assertRaises(build_exe.BuildError):
                build_exe.precompile_simjar(Path(sys.executable), repo=root, forge_dir="/tmp/forge")

            # Fake build_simjar.py + Forge dir + JDK tools.
            scripts_dir = root / "scripts"
            scripts_dir.mkdir(parents=True)
            (scripts_dir / "build_simjar.py").write_text(
                textwrap.dedent(
                    """\
                    import argparse
                    from pathlib import Path
                    p = argparse.ArgumentParser()
                    p.add_argument("--forge-dir", required=True)
                    p.add_argument("--out", required=True)
                    p.add_argument("--java")
                    a = p.parse_args()
                    out = Path(a.out)
                    out.mkdir(parents=True, exist_ok=True)
                    (out / "decklab-sim.jar").write_bytes(b"PK\\x05\\x06" + b"\\x00" * 18)
                    (out / "decklab-sim.json").write_text("{}", encoding="utf-8")
                    """
                ),
                encoding="utf-8",
            )
            forge_dir = root / "forge"
            forge_dir.mkdir()
            (forge_dir / "forge-gui-desktop-2.0.16-jar-with-dependencies.jar").write_bytes(b"jar")
            jdk_bin = root / "jdk" / "bin"
            jdk_bin.mkdir(parents=True)
            ext = ".exe" if os.name == "nt" else ""
            for tool in ("java", "javac", "jar"):
                (jdk_bin / f"{tool}{ext}").write_bytes(b"bin")

            built = build_exe.precompile_simjar(
                Path(sys.executable),
                repo=root,
                forge_dir=str(forge_dir),
                java_path=str(jdk_bin / f"java{ext}"),
            )
            self.assertEqual(built["status"], "built")
            self.assertTrue((root / "decklab" / "lib" / "forge" / "prebuilt" / "decklab-sim.jar").is_file())

    def test_smoke_test_polls_status_with_isolated_data_dir_and_terminates(self):
        with tempfile.TemporaryDirectory(prefix="decklab-smoke-unit-") as folder:
            stub = Path(folder) / "fake_companion.py"
            stub.write_text(
                textwrap.dedent(
                    """\
                    import argparse, json, os
                    from http.server import BaseHTTPRequestHandler, HTTPServer

                    p = argparse.ArgumentParser()
                    p.add_argument("--no-browser", action="store_true")
                    p.add_argument("--no-tray", action="store_true")
                    p.add_argument("--port", type=int, required=True)
                    args = p.parse_args()
                    assert args.no_browser and args.no_tray
                    assert os.environ.get("DECKLAB_DATA_DIR")

                    class Handler(BaseHTTPRequestHandler):
                        def log_message(self, *a):
                            pass
                        def do_GET(self):
                            if self.path == "/api/status":
                                body = json.dumps({"ok": True, "app": "Deck Lab"}).encode("utf-8")
                                self.send_response(200)
                                self.send_header("Content-Type", "application/json")
                                self.end_headers()
                                self.wfile.write(body)
                            else:
                                self.send_response(200)
                                self.end_headers()
                                self.wfile.write(b"<!doctype html><title>Deck Lab</title>")

                    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
                    """
                ),
                encoding="utf-8",
            )
            result = build_exe.run_smoke_test(
                stub,
                timeout_s=10.0,
                poll_interval_s=0.05,
                launch_cmd=[sys.executable, str(stub)],
            )
            self.assertEqual(result["status"], {"ok": True, "app": "Deck Lab"})

            # Early crash must fail fast with a BuildError.
            crasher = Path(folder) / "crash.py"
            crasher.write_text("import sys; sys.exit(2)\n", encoding="utf-8")
            with self.assertRaises(build_exe.BuildError) as ctx:
                build_exe.run_smoke_test(
                    crasher,
                    timeout_s=5.0,
                    poll_interval_s=0.05,
                    launch_cmd=[sys.executable, str(crasher)],
                )
            self.assertIn("exited early", str(ctx.exception))


class ReadmeTests(unittest.TestCase):
    def test_companion_readme_covers_simulator_naming_usage_and_build(self):
        self.assertTrue(README_PATH.is_file())
        text = README_PATH.read_text(encoding="utf-8")
        for expected in (
            "DeckLab.exe",
            "Deck Lab Simulator",
            "Deck Lab Scanner",
            "full-app-final",
            "127.0.0.1",
            "ManaBox",
            "Moxfield",
            "python -m decklab.companion",
            "scripts/build_companion_exe.py",
            "Forge Pack",
            "--version",
        ):
            self.assertIn(expected, text)
        for removed in (
            "Deck Lab Home",
            "Three-Product",
            "household",
            "Scanner Model Pack",
            "LAN Phone QR",
            "LAN Phone Mode",
        ):
            self.assertNotIn(removed, text)


if __name__ == "__main__":
    unittest.main()
