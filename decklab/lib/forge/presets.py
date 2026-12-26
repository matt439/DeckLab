"""Gauntlet presets, local Forge/Java detection, and 1-click Forge/JRE installers.

Designed for Deck Lab Simulator:
- GAUNTLET_PRESETS and recommended_preset() pick a fast laptop check or full benchmark.
- detect_local_forge() discovers existing Forge and Java 21+ installs (including a local
  managed JRE and prebuilt decklab-sim.jar).
- install_forge_release() and install_adoptium_jre() download and safely extract Forge and
  Eclipse Temurin Java 21 JRE with zip-slip protection and optional progress callbacks.
"""
import hashlib
import json
import os
import posixpath
import shutil
import stat
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from decklab.lib import config

from . import common, install, simjar
from .common import ForgeError

GAUNTLET_PRESETS = {
    "quick": {
        "id": "quick",
        "label": "Quick check",
        "opponents": 6,
        "games_per_opponent": 30,
        "description": "Fast check for laptops (1-2 workers, ~3-8 min)",
    },
    "standard": {
        "id": "standard",
        "label": "Standard gauntlet",
        "opponents": 20,
        "games_per_opponent": 100,
        "description": "Full statistical benchmark (2,000 games)",
    },
}

FORGE_RELEASES_API = "https://api.github.com/repos/matt439/forge/releases"
ADOPTIUM_JRE_URL = "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jre/hotspot/normal/eclipse"
HTTP_TIMEOUT = 60
CHUNK_SIZE = 65536
MAX_ZIP_ENTRIES = 60_000
MAX_FORGE_BYTES = 2 * 1024 * 1024 * 1024    # 2 GiB safety cap
MAX_JRE_BYTES = 1024 * 1024 * 1024          # 1 GiB safety cap
MAX_JSON_BYTES = 4 * 1024 * 1024            # 4 MiB metadata cap


def _report(progress, pct, msg):
    if progress is not None:
        progress(int(max(0, min(100, pct))), str(msg))


def _data_dir():
    fn = getattr(config, "data_dir", None)
    if callable(fn):
        return Path(fn())
    env = os.environ.get("DECKLAB_DATA_DIR")
    if env:
        return Path(env)
    return Path(config.DATA)


def _forge_data_dir():
    if Path(common.DATA_DIR) != Path(config.DATA) / "forge":
        return Path(common.DATA_DIR)
    return _data_dir() / "forge"


def _safe_settings():
    try:
        return common._settings()
    except Exception:
        return dict(config.DEFAULTS)


def _worker_count(settings=None):
    settings = _safe_settings() if settings is None else settings
    try:
        value = int(settings.get("forge_workers") or 0)
    except (TypeError, ValueError):
        value = 0
    return value if value >= 1 else config._forge_workers()


def recommended_preset(workers=None):
    """Return 'quick' when workers <= 2, else 'standard'."""
    if workers is None:
        count = _worker_count()
    else:
        try:
            count = int(workers)
        except (TypeError, ValueError):
            count = 1
    return "quick" if count <= 2 else "standard"


def _find_jre_in(root):
    """Find a Java 21+ binary inside a managed JRE directory (<root>/bin/java[.exe] or one level deep)."""
    root = Path(root)
    if not root.is_dir():
        return None
    exes = ("java.exe", "java") if os.name == "nt" else ("java", "java.exe")
    homes = [root]
    try:
        homes.extend(sorted(p for p in root.iterdir() if p.is_dir()))
    except OSError:
        pass
    for home in homes:
        version = install.java_release(home)
        if version is not None and version < install.JAVA_MIN:
            continue
        for exe in exes:
            candidate = home / "bin" / exe
            if candidate.is_file():
                return candidate
    return None


def _is_windows():
    return os.name == "nt"


def _candidate_forge_dirs(settings, extra_dirs=None):
    raw = []
    if extra_dirs is not None:
        if isinstance(extra_dirs, (str, os.PathLike)):
            raw.append(extra_dirs)
        else:
            raw.extend(extra_dirs)
    if settings.get("forge_dir"):
        raw.append(settings["forge_dir"])
    raw.append(_forge_data_dir() / "install")
    if _is_windows():
        raw.append(Path(r"C:\Tools\forge-decklab"))
    raw.append(Path.home() / "tools" / "forge-decklab")
    seen, out = set(), []
    for item in raw:
        if not item:
            continue
        path = Path(item).expanduser()
        key = str(path).lower() if _is_windows() else str(path)
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def _detect_forge_install(candidates):
    """Return (forge_dir, jar_name, version) preferring a folder with both Forge jar and card scripts."""
    fallback = (None, None, None)
    for folder in candidates:
        jar_name, version = install._find_jar(folder)
        if jar_name is None:
            continue
        if (folder / install.SCRIPTS_ZIP).is_file():
            return folder, jar_name, version
        if fallback[0] is None:
            fallback = (folder, jar_name, version)
    return fallback


def detect_local_forge(extra_dirs=None):
    """Inspect local Forge installs, Java 21+ (system or managed JRE), JDK tools, prebuilt
    decklab-sim.jar readiness, worker count, and recommended gauntlet preset."""
    settings = _safe_settings()
    workers = _worker_count(settings)
    candidates = _candidate_forge_dirs(settings, extra_dirs=extra_dirs)
    forge_dir, jar_name, version = _detect_forge_install(candidates)
    forge_jar = (forge_dir / jar_name) if (forge_dir is not None and jar_name is not None) else None

    java = install.find_java(settings.get("forge_java"))
    if java is None:
        java = _find_jre_in(_forge_data_dir() / "jre")
    has_jdk = bool(java is not None and simjar._tool(java, "javac") is not None)

    has_prebuilt = False
    try:
        source = simjar.source_sha256()
    except OSError:
        source = None
    if source is not None:
        if forge_jar is not None:
            has_prebuilt = simjar.find_prebuilt(source, version=version, forge_jar=forge_jar,
                                                forge_dir=forge_dir) is not None
        else:
            has_prebuilt = simjar.find_prebuilt(source, version=simjar.RELEASE) is not None

    if forge_dir is None:
        ready, problem = False, "Forge isn't installed yet."
    elif not (forge_dir / install.SCRIPTS_ZIP).is_file():
        ready, problem = False, "Forge's card scripts are missing from its folder."
    elif java is None:
        ready, problem = False, f"Java {install.JAVA_MIN} or later wasn't found."
    else:
        ready, problem = True, None

    return {
        "forge_dir": str(forge_dir) if forge_dir is not None else None,
        "java": str(java) if java is not None else None,
        "has_jdk": has_jdk,
        "has_prebuilt_simjar": has_prebuilt,
        "ready": ready,
        "problem": problem,
        "workers": workers,
        "recommended_preset": recommended_preset(workers),
    }


def _validate_http_url(url, *, allow_loopback_http=True):
    parsed = urllib.parse.urlparse(str(url or ""))
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme == "https" and parsed.netloc:
        return str(url)
    if allow_loopback_http and parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return str(url)
    raise ValueError(f"Download URL must use https (or loopback http): {url!r}")


def _github_auth_headers(url):
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme != "https" or parsed.netloc.lower() != "api.github.com":
        return {}
    token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


class _ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every HTTP redirect target before opening the next connection."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_http_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _urlopen_validated(req, *, timeout=HTTP_TIMEOUT):
    opener = urllib.request.build_opener(_ValidatingRedirectHandler())
    return opener.open(req, timeout=timeout)


def _fetch_json(url):
    headers = {"User-Agent": config.USER_AGENT, "Accept": "application/vnd.github+json"}
    headers.update(_github_auth_headers(url))
    req = urllib.request.Request(_validate_http_url(url), headers=headers)
    with _urlopen_validated(req, timeout=HTTP_TIMEOUT) as resp:
        raw = resp.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise ForgeError("Remote JSON metadata exceeds maximum allowed size.")
        return json.loads(raw.decode("utf-8"))


def _download_file(url, dest_file, progress=None, start_pct=5, end_pct=75, label="Downloading",
                   *, max_bytes=MAX_FORGE_BYTES):
    req = urllib.request.Request(_validate_http_url(url), headers={"User-Agent": config.USER_AGENT})
    digest = hashlib.sha256()
    downloaded = 0
    with _urlopen_validated(req, timeout=HTTP_TIMEOUT) as resp:
        final_url = resp.geturl() if hasattr(resp, "geturl") else url
        if final_url:
            _validate_http_url(final_url)
        raw_len = resp.headers.get("Content-Length") if resp.headers else None
        total = int(raw_len) if raw_len and raw_len.isdigit() else 0
        if max_bytes and total > max_bytes:
            raise ForgeError(f"{label} exceeds maximum allowed size ({total} > {max_bytes} bytes).")
        with open(dest_file, "wb") as out:
            while chunk := resp.read(CHUNK_SIZE):
                downloaded += len(chunk)
                if max_bytes and downloaded > max_bytes:
                    raise ForgeError(f"{label} exceeded maximum allowed download size ({max_bytes} bytes).")
                out.write(chunk)
                digest.update(chunk)
                if progress is not None and total > 0:
                    span = end_pct - start_pct
                    pct = start_pct + int(span * min(1.0, downloaded / total))
                    mb = downloaded / (1024 * 1024)
                    total_mb = total / (1024 * 1024)
                    _report(progress, pct, f"{label} ({mb:.1f} / {total_mb:.1f} MB)...")
    return digest.hexdigest()


def _is_symlink_info(info):
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _safe_rel_parts(name):
    """Validate one zip entry name against zip-slip and return its normalized path parts."""
    if not name or "\x00" in name:
        raise ValueError(f"Unsafe archive entry: {name!r}")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or PurePosixPath(normalized).is_absolute() or PureWindowsPath(name).is_absolute():
        raise ValueError(f"Unsafe archive entry (absolute path): {name!r}")
    if ":" in normalized.split("/", 1)[0]:
        raise ValueError(f"Unsafe archive entry (drive letter): {name!r}")
    parts = [part for part in normalized.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        raise ValueError(f"Unsafe archive entry (path traversal): {name!r}")
    clean = posixpath.normpath("/".join(parts)) if parts else ""
    if clean.startswith("..") or "/../" in clean:
        raise ValueError(f"Unsafe archive entry (path traversal): {name!r}")
    return parts


def _safe_extract_zip(zip_path, dest_dir, *, max_bytes=MAX_FORGE_BYTES, strip_wrapper=True,
                      progress=None, start_pct=75, end_pct=96, label="Extracting"):
    """Validate every zip entry (no zip-slip, no symlinks, bounded size) and extract into dest_dir."""
    dest_root = Path(dest_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"Archive has too many entries ({len(infos)}).")
        total_uncompressed = 0
        parsed = []
        top_dirs = set()
        has_root_file = False
        for info in infos:
            if _is_symlink_info(info):
                raise ValueError(f"Unsafe archive entry (symlink): {info.filename!r}")
            parts = _safe_rel_parts(info.filename)
            if not parts:
                continue
            total_uncompressed += max(0, info.file_size)
            if total_uncompressed > max_bytes:
                raise ValueError("Archive exceeds maximum safe uncompressed size.")
            is_dir = info.is_dir() or info.filename.endswith(("/", "\\"))
            if len(parts) == 1 and not is_dir:
                has_root_file = True
            else:
                top_dirs.add(parts[0])
            parsed.append((info, parts, is_dir))

        drop_prefix = strip_wrapper and not has_root_file and len(top_dirs) == 1
        total_entries = max(1, len(parsed))
        written_total = 0
        for idx, (info, parts, is_dir) in enumerate(parsed, 1):
            rel_parts = parts[1:] if drop_prefix else parts
            if not rel_parts:
                continue
            target = (dest_root / Path(*rel_parts)).resolve()
            if not target.is_relative_to(dest_root):
                raise ValueError(f"Unsafe archive entry escapes destination: {info.filename!r}")
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                while chunk := src.read(CHUNK_SIZE):
                    written_total += len(chunk)
                    if written_total > max_bytes:
                        raise ValueError("Archive exceeds maximum safe uncompressed size.")
                    dst.write(chunk)
            if os.name != "nt":
                mode = (info.external_attr >> 16) & 0o777
                if mode & 0o111:
                    try:
                        os.chmod(target, mode)
                    except OSError:
                        pass
            if progress is not None and (idx == total_entries or idx % 50 == 0):
                pct = start_pct + int((end_pct - start_pct) * (idx / total_entries))
                _report(progress, pct, f"{label} ({idx}/{total_entries})...")


def _replace_directory(staging, dest_dir):
    """Replace dest_dir with staging directory cleanly on Windows and POSIX."""
    dest_dir = Path(dest_dir)
    backup = None
    if dest_dir.exists():
        backup = Path(tempfile.mkdtemp(dir=dest_dir.parent, prefix=f".{dest_dir.name}-old-"))
        shutil.rmtree(backup)
        os.replace(dest_dir, backup)
    try:
        os.replace(staging, dest_dir)
    except BaseException:
        if backup is not None and backup.exists() and not dest_dir.exists():
            os.replace(backup, dest_dir)
        raise
    if backup is not None and backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def _select_forge_asset(release_data):
    """Return (zip_url, sha256_url_or_None) from a GitHub release payload."""
    assets = release_data.get("assets") if isinstance(release_data, dict) else None
    if not isinstance(assets, list):
        raise ForgeError("GitHub release metadata had no downloadable assets.")
    zips = [a for a in assets if isinstance(a, dict)
            and isinstance(a.get("name"), str) and a["name"].lower().endswith(".zip")
            and isinstance(a.get("browser_download_url"), str)]
    if not zips:
        raise ForgeError("No Forge zip archive was found on the GitHub release.")
    preferred = next((a for a in zips if "forge" in a["name"].lower()), zips[0])
    sha_name = preferred["name"] + ".sha256"
    sha_asset = next((a for a in assets if isinstance(a, dict) and a.get("name") == sha_name), None)
    sha_url = sha_asset.get("browser_download_url") if isinstance(sha_asset, dict) else None
    return preferred["browser_download_url"], sha_url


def _resolve_forge_release_url(release_url=None, *, tag=None):
    if release_url is not None:
        return _validate_http_url(release_url), None
    if tag is not None and str(tag).strip():
        clean_tag = str(tag).strip()
        tag_url = f"{FORGE_RELEASES_API}/tags/{urllib.parse.quote(clean_tag, '')}"
        try:
            data = _fetch_json(tag_url)
        except urllib.error.HTTPError as err:
            raise ForgeError(
                f"GitHub Releases returned HTTP {err.code} while looking up Forge tag {clean_tag!r}."
            ) from None
        except (urllib.error.URLError, OSError, ValueError) as err:
            raise ForgeError(f"Couldn't query GitHub Releases for Forge ({type(err).__name__}).") from None
        return _select_forge_asset(data)
    tag_url = f"{FORGE_RELEASES_API}/tags/{simjar.RELEASE}"
    try:
        data = _fetch_json(tag_url)
    except urllib.error.HTTPError as err:
        if err.code != 404:
            raise ForgeError(f"GitHub Releases returned HTTP {err.code} while looking up Forge.") from None
        data = _fetch_json(f"{FORGE_RELEASES_API}/latest")
    except (urllib.error.URLError, OSError, ValueError) as err:
        raise ForgeError(f"Couldn't query GitHub Releases for Forge ({type(err).__name__}).") from None
    return _select_forge_asset(data)


def _parse_sha256_text(text):
    import re as _re
    m = _re.search(r"\b([0-9a-fA-F]{64})\b", text or "")
    return m.group(1).lower() if m else None


def _safe_extract_tar(tar_path, dest_dir, *, max_bytes=MAX_JRE_BYTES, strip_wrapper=True,
                      progress=None, start_pct=75, end_pct=96, label="Extracting"):
    """Validate every tar entry (no traversal, no symlinks/devices, bounded size) and extract."""
    dest_root = Path(dest_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "r:*") as tf:
        members = tf.getmembers()
        if len(members) > MAX_ZIP_ENTRIES:
            raise ValueError(f"Archive has too many entries ({len(members)}).")
        total_uncompressed = 0
        parsed = []
        top_dirs = set()
        has_root_file = False
        for m in members:
            if m.issym() or m.islnk() or not (m.isfile() or m.isdir()):
                raise ValueError(f"Unsafe archive entry (link/special): {m.name!r}")
            parts = _safe_rel_parts(m.name)
            if not parts:
                continue
            total_uncompressed += max(0, m.size)
            if total_uncompressed > max_bytes:
                raise ValueError("Archive exceeds maximum safe uncompressed size.")
            if len(parts) == 1 and m.isfile():
                has_root_file = True
            else:
                top_dirs.add(parts[0])
            parsed.append((m, parts))
        drop_prefix = strip_wrapper and not has_root_file and len(top_dirs) == 1
        total_entries = max(1, len(parsed))
        written_total = 0
        for idx, (m, parts) in enumerate(parsed, 1):
            rel_parts = parts[1:] if drop_prefix else parts
            if not rel_parts:
                continue
            target = (dest_root / Path(*rel_parts)).resolve()
            if not target.is_relative_to(dest_root):
                raise ValueError(f"Unsafe archive entry escapes destination: {m.name!r}")
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            if src is None:
                continue
            with src, open(target, "wb") as dst:
                while chunk := src.read(CHUNK_SIZE):
                    written_total += len(chunk)
                    if written_total > max_bytes:
                        raise ValueError("Archive exceeds maximum safe uncompressed size.")
                    dst.write(chunk)
            if os.name != "nt" and (m.mode & 0o111):
                try:
                    os.chmod(target, m.mode & 0o777)
                except OSError:
                    pass
            if progress is not None and (idx == total_entries or idx % 50 == 0):
                pct = start_pct + int((end_pct - start_pct) * (idx / total_entries))
                _report(progress, pct, f"{label} ({idx}/{total_entries})...")


def _verify_optional_sha(sha_url, actual_sha):
    if not sha_url:
        return
    req = urllib.request.Request(_validate_http_url(sha_url), headers={"User-Agent": config.USER_AGENT})
    with _urlopen_validated(req, timeout=HTTP_TIMEOUT) as resp:
        text = resp.read(4096).decode("utf-8", errors="replace").strip()
    token = _parse_sha256_text(text)
    if not token:
        raise ForgeError("Checksum file did not contain a valid 64-character SHA-256 digest.")
    if token != actual_sha.lower():
        raise ForgeError("Downloaded archive failed its SHA-256 checksum check.")


def _adoptium_asset_info():
    import platform
    import sys as _sys
    os_map = {"win32": "windows", "linux": "linux", "darwin": "mac"}
    sys_os = os_map.get(_sys.platform)
    machine = platform.machine().lower()
    arch_map = {"amd64": "x64", "x86_64": "x64", "arm64": "aarch64", "aarch64": "aarch64"}
    sys_arch = arch_map.get(machine)
    if not sys_os or not sys_arch:
        raise ForgeError(f"Unsupported platform for automatic Java 21 JRE install ({_sys.platform}/{machine}). Install Java 21 manually.")
    meta_url = f"https://api.adoptium.net/v3/assets/latest/21/hotspot?os={sys_os}&architecture={sys_arch}&image_type=jre"
    data = _fetch_json(meta_url)
    if isinstance(data, list) and data:
        pkg = (data[0].get("binary") or {}).get("package") or {}
        link = pkg.get("link")
        checksum = pkg.get("checksum")
        if link:
            return link, (checksum.lower() if isinstance(checksum, str) and len(checksum) == 64 else None)
    raise ForgeError("Adoptium metadata did not return a Java 21 JRE download link.")


def install_forge_release(dest_dir, release_url=None, progress=None, *, tag=None, sha_url=None):
    """Download Deck Lab's Forge release ZIP (from GitHub Releases for matt439/forge or release_url),
    verify archive safety, and extract cleanly into dest_dir."""
    dest_dir = Path(dest_dir)
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    _report(progress, 2, "Looking up Deck Lab's Forge release...")
    asset_url, resolved_sha_url = _resolve_forge_release_url(release_url, tag=tag)
    effective_sha_url = sha_url if sha_url is not None else resolved_sha_url
    work = Path(tempfile.mkdtemp(dir=dest_dir.parent, prefix=".forge-install-"))
    try:
        archive = work / "forge.zip"
        _report(progress, 5, "Downloading Forge release...")
        actual_sha = _download_file(asset_url, archive, progress=progress, start_pct=5, end_pct=72,
                                    label="Downloading Forge")
        _verify_optional_sha(effective_sha_url, actual_sha)
        staging = work / "extracted"
        _report(progress, 75, "Extracting Forge release...")
        _safe_extract_zip(archive, staging, max_bytes=MAX_FORGE_BYTES, strip_wrapper=True,
                          progress=progress, start_pct=75, end_pct=96, label="Extracting Forge")
        jar_name, version = install._find_jar(staging)
        if jar_name is None:
            raise ForgeError("Downloaded archive does not contain a Forge desktop jar.")
        _replace_directory(staging, dest_dir)
        _report(progress, 100, f"Forge {version} installed.")
        return {
            "forge_dir": str(dest_dir.resolve()),
            "jar": jar_name,
            "version": version,
            "url": asset_url,
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def install_adoptium_jre(dest_dir, progress=None, *, url=None, expected_sha256=None):
    """Download Eclipse Temurin Java 21 JRE ZIP from the official Adoptium v3 API,
    verify its SHA-256 checksum when fetched via Adoptium metadata, safely extract into
    dest_dir, and return the path to bin/java(.exe)."""
    dest_dir = Path(dest_dir)
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    if url is not None:
        download_url = _validate_http_url(url)
        sha_pin = expected_sha256.lower() if isinstance(expected_sha256, str) and expected_sha256 else None
    else:
        download_url, sha_pin = _adoptium_asset_info()
        download_url = _validate_http_url(download_url)
    work = Path(tempfile.mkdtemp(dir=dest_dir.parent, prefix=".jre-install-"))
    try:
        url_path = urllib.parse.urlparse(download_url).path.lower()
        is_tar = url_path.endswith((".tar.gz", ".tgz"))
        archive = work / ("jre.tar.gz" if is_tar else "jre.zip")
        _report(progress, 5, "Downloading Eclipse Temurin Java 21 JRE...")
        actual_sha = _download_file(download_url, archive, progress=progress, start_pct=5, end_pct=72,
                                    label="Downloading Java 21 JRE", max_bytes=MAX_JRE_BYTES)
        if sha_pin and actual_sha.lower() != sha_pin:
            raise ForgeError("Downloaded Java 21 JRE failed its SHA-256 checksum check.")
        staging = work / "extracted"
        _report(progress, 75, "Extracting Java 21 JRE...")
        if is_tar:
            _safe_extract_tar(archive, staging, max_bytes=MAX_JRE_BYTES, strip_wrapper=True,
                              progress=progress, start_pct=75, end_pct=96, label="Extracting Java 21 JRE")
        else:
            _safe_extract_zip(archive, staging, max_bytes=MAX_JRE_BYTES, strip_wrapper=True,
                              progress=progress, start_pct=75, end_pct=96, label="Extracting Java 21 JRE")
        if _find_jre_in(staging) is None:
            raise ForgeError("Downloaded JRE archive does not contain bin/java.")
        _replace_directory(staging, dest_dir)
        java_path = _find_jre_in(dest_dir)
        if java_path is None:
            raise ForgeError("Extracted JRE folder does not contain bin/java.")
        _report(progress, 100, "Java 21 JRE ready.")
        return str(java_path.resolve())
    finally:
        shutil.rmtree(work, ignore_errors=True)
