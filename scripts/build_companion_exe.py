"""Build and smoke-test the Deck Lab Simulator Windows desktop app (DeckLab.exe).

    python scripts/build_companion_exe.py [--clean] [--console] [--skip-simjar]
                                          [--forge-dir DIR] [--java PATH]
                                          [--smoke-test] [--zip] [--version VER]

Uses an isolated virtual environment (.build-venv/) via ``uv`` when available or
Python's standard-library ``venv`` + ``pip`` fallback so the repository's .venv is
never modified. Standard library only in this driver script; runtime dependencies
and build-only tools (PyInstaller, Pillow for icon generation) are installed inside
.build-venv/, while Pillow and all CV/ML/DB packages are excluded from the bundle.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC_FILE = REPO / "scripts" / "decklab_companion.spec"
REQUIREMENTS_FILE = REPO / "decklab" / "companion" / "requirements-companion.txt"
BUILD_REQUIREMENTS_FILE = REPO / "decklab" / "companion" / "requirements-build.txt"
DEFAULT_BUILD_VENV = REPO / ".build-venv"
DEFAULT_BUILD_DIR = REPO / "build"
DEFAULT_DIST_DIR = REPO / "dist"

APP_NAME = "DeckLab"
ZIP_NAME = "DeckLab-windows-x64.zip"
DEFAULT_PYINSTALLER_REQ = "pyinstaller==6.22.3"
DEFAULT_BUILD_REQS = (DEFAULT_PYINSTALLER_REQ, "pillow==13.0.0")
FORGE_JAR_GLOB = "forge-gui-desktop-*-jar-with-dependencies.jar"
FORBIDDEN_PACKAGES = (
    "psycopg",
    "psycopg_binary",
    "psycopg_c",
    "psycopg_pool",
    "torch",
    "torchvision",
    "torchaudio",
    "cv2",
    "opencv",
    "opencv_python",
    "opencv_python_headless",
    "onnxruntime",
    "numpy",
    "pil",
    "pillow",
    "pystray",
)
ICON_SIZES = ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256))
_REQ_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
_BUILD_REQ = re.compile(r"^#\s*build-requires:\s*(.+?)\s*$", re.IGNORECASE)
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$")

SHARED_REQUIRED_FILES = (
    "scripts/companion_launcher.py",
    "scripts/decklab_companion.spec",
    "decklab/companion/requirements-companion.txt",
    "decklab/companion/web/base.css",
    "decklab/companion/web/symbols.js",
    "decklab/assets/icons/icon-32.png",
    "decklab/assets/icons/icon-512.png",
    "decklab/assets/fonts/figtree.woff2",
    "decklab/assets/fonts/jetbrains-mono.woff2",
    "decklab/simulation.json",
)
SHARED_REQUIRED_DIRS = (
    "decklab/lib/forge/ai-profiles",
    "decklab/lib/forge/overrides",
    "decklab/lib/forge/java",
)
COMPANION_REQUIRED_FILES = ("decklab/companion/__main__.py",)
COMPANION_REQUIRED_DIRS = ("decklab/companion/web",)
OPTIONAL_DIRS = ("decklab/lib/forge/prebuilt", "decklab/assets/fonts-licences")


class BuildError(RuntimeError):
    """Expected build or verification failure with a user-facing message."""


def parse_requirements(path=REQUIREMENTS_FILE):
    """Return [(normalized_name, raw_line)] for active dependency lines."""
    items = []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = _REQ_NAME.match(line)
        if not match:
            raise BuildError(f"Unrecognized requirement line in {path}: {raw!r}")
        items.append((match.group(1).lower().replace("_", "-"), line))
    return items


def build_requirements(path=REQUIREMENTS_FILE):
    """Read pinned build-only requirements from sibling requirements-build.txt, '# build-requires:', or defaults."""
    sibling = Path(path).with_name("requirements-build.txt")
    if sibling.is_file():
        reqs = [raw_line for _name, raw_line in parse_requirements(sibling)]
        if reqs:
            return reqs
    reqs = []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        match = _BUILD_REQ.match(raw.strip())
        if not match:
            continue
        for item in match.group(1).split(","):
            entry = item.strip()
            if entry:
                reqs.append(entry)
    return reqs or list(DEFAULT_BUILD_REQS)


def build_pyinstaller_requirement(path=REQUIREMENTS_FILE):
    """Read the pinned pyinstaller requirement from '# build-requires:', or return the default."""
    for entry in build_requirements(path):
        if entry.lower().startswith("pyinstaller"):
            return entry
    return DEFAULT_PYINSTALLER_REQ


def check_requirements_hygiene(path=REQUIREMENTS_FILE):
    """Verify requirements-companion.txt pins versions and excludes DB/ML/CV/GUI bloat."""
    items = parse_requirements(path)
    if not items:
        raise BuildError(f"No runtime dependencies found in {path}.")
    forbidden = {name.replace("_", "-") for name in FORBIDDEN_PACKAGES}
    prefixes = ("psycopg", "torch", "cv2", "opencv", "onnxruntime", "numpy", "pil", "pillow", "pystray")
    for name, line in items:
        if name in forbidden or any(name == p or name.startswith(p + "-") for p in prefixes):
            raise BuildError(f"Forbidden runtime dependency in {path}: {line}")
        if "==" not in line:
            raise BuildError(f"Unpinned dependency in {path}: {line}")
    return items


def release_zip_name(version=None):
    """Return DeckLab-windows-x64.zip, or DeckLab-<version>-windows-x64.zip when version is set."""
    if version is None or not str(version).strip():
        return ZIP_NAME
    clean = str(version).strip()
    if not _VERSION_RE.fullmatch(clean):
        raise BuildError(f"Invalid --version value: {version!r}")
    return f"{APP_NAME}-{clean}-windows-x64.zip"


def asset_manifest(repo=REPO, *, require_companion=True):
    """Inspect expected build assets under repo without modifying anything."""
    repo = Path(repo)
    req_files = list(SHARED_REQUIRED_FILES)
    req_dirs = list(SHARED_REQUIRED_DIRS)
    if require_companion:
        req_files.extend(COMPANION_REQUIRED_FILES)
        req_dirs.extend(COMPANION_REQUIRED_DIRS)
    missing = []
    for rel in req_files:
        if not (repo / rel).is_file():
            missing.append(rel)
    for rel in req_dirs:
        folder = repo / rel
        if not folder.is_dir() or not any(p.is_file() for p in folder.rglob("*")):
            missing.append(rel)
    optional_present = [
        rel for rel in OPTIONAL_DIRS
        if (repo / rel).is_dir() and any(p.is_file() for p in (repo / rel).rglob("*"))
    ]
    return {
        "ok": not missing,
        "missing": missing,
        "optional_present": optional_present,
        "required_files": req_files,
        "required_dirs": req_dirs,
    }


def venv_python_path(venv_dir):
    """Return the Python executable path inside a virtual environment."""
    venv_dir = Path(venv_dir)
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _assert_not_dev_venv(venv_dir, repo=REPO):
    if Path(venv_dir).resolve() == (Path(repo) / ".venv").resolve():
        raise BuildError("Refusing to use the repository's .venv; use an isolated build venv such as .build-venv.")


def _run(cmd, *, cwd=REPO, env=None, label=None):
    shown = label or " ".join(str(part) for part in cmd)
    print(f"==> {shown}", flush=True)
    result = subprocess.run([str(part) for part in cmd], cwd=str(cwd), env=env)
    if result.returncode != 0:
        raise BuildError(f"Command failed (exit {result.returncode}): {shown}")


def ensure_build_venv(
    venv_dir,
    requirements_path=REQUIREMENTS_FILE,
    *,
    python_spec=None,
    clean=False,
    skip_install=False,
    repo=REPO,
):
    """Create/refresh an isolated build venv (uv or stdlib venv fallback) without touching .venv."""
    venv_dir = Path(venv_dir)
    _assert_not_dev_venv(venv_dir, repo=repo)
    check_requirements_hygiene(requirements_path)
    if clean and venv_dir.exists():
        shutil.rmtree(venv_dir)
    py = venv_python_path(venv_dir)
    if skip_install:
        if not py.is_file():
            raise BuildError(f"--skip-venv requested, but {py} does not exist.")
        return py
    build_reqs = build_requirements(requirements_path)
    uv = shutil.which("uv")
    if uv:
        if not py.is_file():
            _run(
                [uv, "venv", "--python", python_spec or sys.executable, str(venv_dir)],
                cwd=repo,
                label=f"Creating isolated build venv at {venv_dir} (uv)",
            )
        _run(
            [uv, "pip", "install", "--python", str(py), "-r", str(requirements_path), *build_reqs],
            cwd=repo,
            label=f"Installing Deck Lab runtime + build deps ({', '.join(build_reqs)}) into {venv_dir}",
        )
    else:
        base_py = python_spec or sys.executable
        if not py.is_file():
            _run(
                [base_py, "-m", "venv", str(venv_dir)],
                cwd=repo,
                label=f"Creating isolated build venv at {venv_dir} (stdlib venv)",
            )
        _run(
            [str(py), "-m", "pip", "install", "-r", str(requirements_path), *build_reqs],
            cwd=repo,
            label=f"Installing Deck Lab runtime + build deps ({', '.join(build_reqs)}) into {venv_dir}",
        )
    if not py.is_file():
        raise BuildError(f"Expected venv Python was not created: {py}")
    return py


def ensure_icon(venv_python, build_dir, *, repo=REPO):
    """Return an existing Windows .ico icon, or generate build/decklab.ico via Pillow."""
    repo = Path(repo)
    for candidate in (
        repo / "decklab" / "assets" / "icons" / "decklab.ico",
        repo / "decklab" / "companion" / "assets" / "decklab.ico",
    ):
        if candidate.is_file():
            return candidate
    source_png = repo / "decklab" / "assets" / "icons" / "icon-512.png"
    if not source_png.is_file():
        return None
    out_ico = Path(build_dir) / "decklab.ico"
    out_ico.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "import sys; from PIL import Image; "
        f"sizes = {list(ICON_SIZES)!r}; "
        "img = Image.open(sys.argv[1]).convert('RGBA'); "
        "img.save(sys.argv[2], format='ICO', sizes=sizes)"
    )
    _run(
        [str(venv_python), "-c", script, str(source_png), str(out_ico)],
        cwd=repo,
        label=f"Generating multi-resolution icon {out_ico}",
    )
    return out_ico if out_ico.is_file() else None


def _has_forge_jar(folder):
    path = Path(folder)
    return path.is_dir() and any(path.glob(FORGE_JAR_GLOB))


def _has_jdk_tools(java_path):
    java = Path(java_path)
    if not java.is_file():
        return False
    if os.name != "nt":
        try:
            java = java.resolve()
        except OSError:
            pass
    ext = ".exe" if os.name == "nt" else ""
    return (java.parent / f"javac{ext}").is_file() and (java.parent / f"jar{ext}").is_file()


def detect_forge_dir(explicit=None, *, repo=REPO):
    """Locate a local Forge installation directory, or None when not found."""
    if explicit:
        path = Path(explicit).expanduser()
        if not _has_forge_jar(path):
            raise BuildError(f"No Forge jar ({FORGE_JAR_GLOB}) found in --forge-dir: {path}")
        return path
    repo = Path(repo)
    candidates = [
        Path(r"C:\Tools\forge-decklab") if os.name == "nt" else Path.home() / "tools" / "forge-decklab",
        repo / "decklab" / "data" / "forge" / "install",
    ]
    cfg = repo / "decklab" / "config.json"
    if cfg.is_file():
        try:
            configured = json.loads(cfg.read_text(encoding="utf-8-sig")).get("forge_dir")
            if isinstance(configured, str) and configured.strip():
                candidates.insert(0, Path(configured).expanduser())
        except (OSError, ValueError):
            pass
    for candidate in candidates:
        if _has_forge_jar(candidate):
            return candidate
    return None


def detect_jdk_java(explicit=None):
    """Locate a Java executable that has javac and jar beside it (a full JDK), or None."""
    if explicit:
        path = Path(explicit).expanduser()
        if not _has_jdk_tools(path):
            raise BuildError(f"--java does not point to a full JDK (javac/jar missing): {path}")
        return path
    candidates = []
    try:
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        from decklab.lib.forge import install as forge_install

        found = forge_install.find_java()
        if found:
            candidates.append(Path(found))
    except Exception:
        pass
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / f"java{ext}")
    javac_on_path = shutil.which("javac")
    if javac_on_path:
        candidates.append(Path(javac_on_path).resolve().parent / f"java{ext}")
    for candidate in candidates:
        if _has_jdk_tools(candidate):
            return candidate
    return None


def precompile_simjar(
    venv_python,
    *,
    repo=REPO,
    forge_dir=None,
    java_path=None,
    out_dir=None,
    skip=False,
):
    """Precompile decklab-sim.jar into decklab/lib/forge/prebuilt/ when possible."""
    if skip:
        print("==> Skipping precompiled decklab-sim.jar (--skip-simjar).", flush=True)
        return {"status": "skipped", "reason": "--skip-simjar"}
    repo = Path(repo)
    script = repo / "scripts" / "build_simjar.py"
    if not script.is_file():
        if forge_dir:
            raise BuildError(f"--forge-dir was given, but {script} does not exist.")
        print("==> Skipping precompiled decklab-sim.jar (scripts/build_simjar.py not present).", flush=True)
        return {"status": "skipped", "reason": "scripts/build_simjar.py not present"}
    found_forge = detect_forge_dir(forge_dir, repo=repo)
    if found_forge is None:
        print("==> Skipping precompiled decklab-sim.jar (no local Forge install detected).", flush=True)
        return {"status": "skipped", "reason": "no local Forge install detected"}
    found_java = detect_jdk_java(java_path)
    if found_java is None:
        if forge_dir or java_path:
            raise BuildError("Local Forge found, but no Java JDK (with javac and jar) was detected.")
        print("==> Skipping precompiled decklab-sim.jar (no Java JDK with javac/jar detected).", flush=True)
        return {"status": "skipped", "reason": "no Java JDK detected"}
    target_dir = Path(out_dir or (repo / "decklab" / "lib" / "forge" / "prebuilt"))
    target_dir.mkdir(parents=True, exist_ok=True)
    _run(
        [
            str(venv_python),
            str(script),
            "--forge-dir",
            str(found_forge),
            "--out",
            str(target_dir),
            "--java",
            str(found_java),
        ],
        cwd=repo,
        label=f"Precompiling decklab-sim.jar into {target_dir}",
    )
    jar_path = target_dir / "decklab-sim.jar"
    if not jar_path.is_file():
        raise BuildError(f"build_simjar.py succeeded, but {jar_path} was not produced.")
    return {"status": "built", "jar": str(jar_path), "forge_dir": str(found_forge)}


def _check_pyz_hygiene(exe_path):
    """Best-effort inspection of PyInstaller PYZ TOC for forbidden pure-Python packages."""
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except Exception:
        return []
    offending = []
    try:
        archive = CArchiveReader(str(exe_path))
        pyz_name = next((name for name in archive.toc if name.lower().endswith(".pyz")), None)
        if pyz_name is None:
            return []
        pyz = archive.open_embedded_archive(pyz_name)
        for mod_name in pyz.toc:
            low = mod_name.lower()
            top = low.split(".", 1)[0]
            if top in FORBIDDEN_PACKAGES or low.startswith(("decklab.lib.scan", "decklab.tests")):
                offending.append(f"PYZ:{mod_name}")
    except Exception:
        return []
    return offending


def verify_bundle_hygiene(bundle_dir):
    """Ensure DB, ML/CV, Pillow, and pystray packages did not enter the built bundle."""
    bundle_dir = Path(bundle_dir)
    if not bundle_dir.is_dir():
        raise BuildError(f"Built bundle folder not found: {bundle_dir}")
    offending = []
    for entry in sorted(bundle_dir.rglob("*")):
        rel = entry.relative_to(bundle_dir)
        parts_low = [part.lower() for part in rel.parts]
        # Skip Tcl/Tk runtime trees and Deck Lab's own top-level (or _internal/decklab) assets.
        if parts_low and parts_low[0] in ("tcl", "tk"):
            continue
        if parts_low and parts_low[0] == "decklab":
            continue
        if len(parts_low) >= 2 and parts_low[0] == "_internal" and parts_low[1] in ("tcl", "tk"):
            continue
        name = entry.name.lower()
        stem = entry.stem.lower()
        # Allow Deck Lab's own namespace under _internal/decklab unless a forbidden subpackage sneaks in.
        if len(parts_low) >= 2 and parts_low[0] == "_internal" and parts_low[1] == "decklab":
            if (len(parts_low) >= 4 and parts_low[2] == "lib" and parts_low[3] == "scan") or (
                len(parts_low) >= 3 and parts_low[2] == "tests"
            ):
                offending.append(str(rel))
            continue
        for prefix in FORBIDDEN_PACKAGES:
            if (
                name == prefix
                or stem == prefix
                or name.startswith((prefix + ".", prefix + "-", prefix + "_"))
            ):
                offending.append(str(rel))
                break
    exe_name = f"{APP_NAME}.exe" if os.name == "nt" else APP_NAME
    exe_path = bundle_dir / exe_name
    if exe_path.is_file():
        offending.extend(_check_pyz_hygiene(exe_path))
    if offending:
        raise BuildError(f"Forbidden packages found inside {bundle_dir}: {', '.join(offending[:20])}")


def run_pyinstaller(
    venv_python,
    *,
    repo=REPO,
    dist_dir=DEFAULT_DIST_DIR,
    build_dir=DEFAULT_BUILD_DIR,
    console=False,
    clean=False,
    icon_path=None,
):
    """Run PyInstaller using scripts/decklab_companion.spec and return the built exe path."""
    repo = Path(repo)
    dist_dir = Path(dist_dir)
    build_dir = Path(build_dir)
    env = os.environ.copy()
    env["DECKLAB_BUILD_CONSOLE"] = "1" if console else "0"
    env["DECKLAB_BUILD_ROOT"] = str(repo)
    env["PYINSTALLER_CONFIG_DIR"] = str(build_dir / "pyinstaller-cache")
    if icon_path is not None:
        env["DECKLAB_BUILD_ICON"] = str(icon_path)
    cmd = [
        str(venv_python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir / "pyinstaller"),
    ]
    if clean:
        cmd.append("--clean")
    cmd.append(str(repo / "scripts" / "decklab_companion.spec"))
    _run(cmd, cwd=repo, env=env, label=f"Building {APP_NAME} ({'console' if console else 'windowed'}) with PyInstaller")
    bundle_dir = dist_dir / APP_NAME
    exe_name = f"{APP_NAME}.exe" if os.name == "nt" else APP_NAME
    exe_path = bundle_dir / exe_name
    if not exe_path.is_file():
        raise BuildError(f"PyInstaller finished, but executable was not found: {exe_path}")
    verify_bundle_hygiene(bundle_dir)
    return exe_path


def pick_free_port():
    """Return an available TCP port bound on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _http_get(url, timeout=2.0):
    req = urllib.request.Request(url, headers={"User-Agent": "DeckLabBuildSmoke/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def _terminate_process(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def run_smoke_test(exe_path, *, timeout_s=45.0, poll_interval_s=0.25, launch_cmd=None):
    """Launch DeckLab.exe in an isolated temp DECKLAB_DATA_DIR and verify /api/status."""
    exe_path = Path(exe_path)
    if launch_cmd is None and not exe_path.is_file():
        raise BuildError(f"Smoke test target does not exist: {exe_path}")
    port = pick_free_port()
    base_url = f"http://127.0.0.1:{port}"
    status_url = f"{base_url}/api/status"
    temp_dir = Path(tempfile.mkdtemp(prefix="decklab-exe-smoke-"))
    log_path = temp_dir / "smoke.log"
    env = os.environ.copy()
    env["DECKLAB_DATA_DIR"] = str(temp_dir)
    env["PYTHONUTF8"] = "1"
    cmd = list(launch_cmd) if launch_cmd is not None else [str(exe_path)]
    cmd.extend(["--no-browser", "--no-tray", "--port", str(port)])
    print(f"==> Smoke-testing {exe_path.name} on {base_url} (DECKLAB_DATA_DIR={temp_dir})", flush=True)
    started = time.monotonic()
    last_error = "no response yet"
    try:
        with open(log_path, "w+", encoding="utf-8", errors="replace") as log_handle:
            proc = subprocess.Popen(
                cmd,
                env=env,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
            )
            try:
                deadline = started + timeout_s
                payload = None
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        log_handle.flush()
                        log_handle.seek(0)
                        output = log_handle.read().strip()
                        raise BuildError(f"{exe_path.name} exited early (code {proc.returncode}).\noutput: {output}")
                    try:
                        code, raw = _http_get(status_url, timeout=2.0)
                        if code == 200:
                            payload = json.loads(raw.decode("utf-8"))
                            break
                        last_error = f"HTTP {code}"
                    except (OSError, urllib.error.URLError, ValueError) as exc:
                        last_error = str(exc)
                    time.sleep(poll_interval_s)
                if payload is None:
                    log_handle.flush()
                    log_handle.seek(0)
                    tail = log_handle.read().strip()[-1000:]
                    extra = f"\noutput:\n{tail}" if tail else ""
                    raise BuildError(f"Timed out waiting for {status_url} after {timeout_s:.1f}s ({last_error}).{extra}")
                if not isinstance(payload, dict) or payload.get("ok") is not True or payload.get("app") != "Deck Lab":
                    raise BuildError(f"Unexpected /api/status response: {payload!r}")
                def _check_get(path, label):
                    try:
                        code, body = _http_get(f"{base_url}{path}", timeout=5.0)
                    except (OSError, urllib.error.URLError, ValueError) as exc:
                        log_handle.flush()
                        log_handle.seek(0)
                        tail = log_handle.read().strip()[-1000:]
                        extra = f"\noutput:\n{tail}" if tail else ""
                        raise BuildError(f"{label} failed ({exc}).{extra}") from None
                    if code != 200:
                        raise BuildError(f"{label} returned HTTP {code} instead of 200.")
                    return body

                _check_get("/", "GET /")
                smoke_assets = (
                    "/companion.js", "/companion.css", "/base.css", "/panels.css", "/symbols.js",
                    "/addons-drawer.js", "/decks-tab.js", "/decks-import.js", "/decks-export.js",
                    "/decks-analysis.js", "/decks-analysis-panels.js", "/decks-forge.js",
                    "/decks-forge-detail.js", "/icons/icon-32.png",
                    "/fonts/figtree.woff2", "/fonts/jetbrains-mono.woff2",
                    "/api/forge/info",
                )
                for asset in smoke_assets:
                    _check_get(asset, f"GET {asset}")
                elapsed = round(time.monotonic() - started, 2)
                print(f"==> Smoke test passed in {elapsed:.2f}s (app={payload['app']!r}, ok=True).", flush=True)
                return {"port": port, "status": payload, "elapsed_s": elapsed}
            finally:
                _terminate_process(proc)
    finally:
        for _ in range(5):
            try:
                shutil.rmtree(temp_dir)
                break
            except OSError:
                time.sleep(0.2)
        else:
            shutil.rmtree(temp_dir, ignore_errors=True)


def create_release_zip(bundle_dir, *, out_dir=None, zip_name=ZIP_NAME):
    """Package dist/DeckLab/ into a distributable zip + sha256sum checksum file."""
    bundle_dir = Path(bundle_dir)
    if not bundle_dir.is_dir():
        raise BuildError(f"Cannot zip missing bundle directory: {bundle_dir}")
    out_dir = Path(out_dir or bundle_dir.parent)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / zip_name
    files = sorted(
        (p for p in bundle_dir.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(bundle_dir).as_posix(),
    )
    if not files:
        raise BuildError(f"Bundle directory contains no files: {bundle_dir}")
    prefix = bundle_dir.name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            arcname = f"{prefix}/{path.relative_to(bundle_dir).as_posix()}"
            archive.write(path, arcname)
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_path = out_dir / f"{zip_name}.sha256"
    sha_path.write_text(f"{digest}  {zip_name}\n", encoding="utf-8", newline="\n")
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"==> Wrote {zip_path} ({size_mb:.1f} MiB) and {sha_path.name} ({digest[:12]}...).", flush=True)
    return zip_path, sha_path, digest


def build_parser():
    """Return the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Build and smoke-test Deck Lab Simulator (DeckLab.exe).")
    parser.add_argument("--clean", action="store_true", help="wipe .build-venv/, build/, and dist/DeckLab before building")
    parser.add_argument("--console", action="store_true", help="build with an attached console window for debugging")
    parser.add_argument("--skip-simjar", action="store_true", help="skip precompiling decklab-sim.jar")
    parser.add_argument("--forge-dir", help="path to a local Forge install for precompiling decklab-sim.jar")
    parser.add_argument("--java", help="path to a JDK java executable for precompiling decklab-sim.jar")
    parser.add_argument("--smoke-test", action="store_true", help="launch the built exe and verify /api/status")
    parser.add_argument("--smoke-timeout", type=float, default=45.0, help="seconds to wait for /api/status (default: 45)")
    parser.add_argument("--zip", action="store_true", help=f"create dist/{ZIP_NAME} (or versioned zip) and its .sha256 checksum")
    parser.add_argument("--version", default=None, help="optional version label for the release zip (e.g. 0.1.0 -> DeckLab-0.1.0-windows-x64.zip)")
    parser.add_argument("--venv", default=str(DEFAULT_BUILD_VENV), help="isolated build venv path (default: .build-venv)")
    parser.add_argument("--out-dir", default=str(DEFAULT_DIST_DIR), help="output dist directory (default: dist)")
    parser.add_argument("--python", dest="python_spec", help="Python version/path passed to uv venv or stdlib venv")
    parser.add_argument("--skip-venv", action="store_true", help="reuse existing build venv without installing deps")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    dist_dir = Path(args.out_dir)
    build_dir = DEFAULT_BUILD_DIR
    try:
        zip_name = release_zip_name(args.version)
        manifest = asset_manifest(REPO, require_companion=True)
        if not manifest["ok"]:
            raise BuildError("Missing required build assets: " + ", ".join(manifest["missing"]))
        if args.clean:
            targets = [build_dir, dist_dir / APP_NAME]
            if not args.skip_simjar:
                targets.append(REPO / "decklab" / "lib" / "forge" / "prebuilt")
            for target in targets:
                if target.exists():
                    shutil.rmtree(target)
        venv_python = ensure_build_venv(
            args.venv,
            REQUIREMENTS_FILE,
            python_spec=args.python_spec,
            clean=args.clean,
            skip_install=args.skip_venv,
            repo=REPO,
        )
        icon_path = ensure_icon(venv_python, build_dir, repo=REPO)
        precompile_simjar(
            venv_python,
            repo=REPO,
            forge_dir=args.forge_dir,
            java_path=args.java,
            skip=args.skip_simjar,
        )
        exe_path = run_pyinstaller(
            venv_python,
            repo=REPO,
            dist_dir=dist_dir,
            build_dir=build_dir,
            console=args.console,
            clean=args.clean,
            icon_path=icon_path,
        )
        if args.smoke_test:
            run_smoke_test(exe_path, timeout_s=args.smoke_timeout)
        if args.zip:
            create_release_zip(exe_path.parent, out_dir=dist_dir, zip_name=zip_name)
        print(f"==> Build complete: {exe_path}", flush=True)
        return 0
    except BuildError as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
