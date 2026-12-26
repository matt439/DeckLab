"""Prebuilt decklab-sim.jar verification/building and Forge jar manifest inspection.

All patchable paths, caches, and build hooks remain owned by simjar.py and are read
through runtime so existing callers and test patches use one binding.
"""
import hashlib
import json
import os
import sys
import zipfile
import zlib
from pathlib import Path

from . import common, simjar as runtime

def _tool(java, name):
    """The JDK tool beside java.exe (javac.exe, jar.exe), or None when it isn't there (a JRE).
    Off Windows java's links are followed first (config's forge_java is often /usr/bin/java, a
    link through the alternatives system), so the tool is the same JDK's, never another one's
    link beside it."""
    java = Path(java)
    if os.name != "nt":
        try:
            java = java.resolve()
        except (OSError, RuntimeError):
            pass
    path = java.parent / (f"{name}.exe" if os.name == "nt" else name)
    return path if path.is_file() else None


def unchecked_problem(version):
    """The problem for a Forge version the card log hasn't been checked with."""
    return (f"The card log hasn't been checked with Forge {version} yet "
            f"(python -m decklab.lib.forge cardlog-check does that).")


def failed_problem(version):
    """The problem for a Forge version whose latest check failed: its games differed from
    plain Forge's, or its card logs failed their checks."""
    return (f"The card log failed its last check with Forge {version} "
            f"(python -m decklab.lib.forge cardlog-check checks it again).")


def other_build_problem(version, build, checked):
    """The problem for a Forge jar of a checked version that's another build of it."""
    return (f"This Forge {version} is build {build}, not the {checked} the card log was checked with "
            f"(python -m decklab.lib.forge cardlog-check checks it).")


def unknown_build_problem(version, checked):
    """The problem for a Forge jar of a checked version whose build can't be read."""
    return (f"This Forge {version}'s build can't be read from its jar, so Deck Lab can't tell it's the "
            f"{checked} the card log was checked with (python -m decklab.lib.forge cardlog-check checks it).")


def changed_problem(version):
    """The problem for a Forge version checked with another card-log source."""
    return (f"The card log has changed since it was checked with Forge {version} "
            f"(python -m decklab.lib.forge cardlog-check checks it again).")


def source_sha256(data=None):
    """The SHA-256 (hex) of the card log's source, data (its bytes) or _source_bytes() read
    now, with its line endings made LF first: a Windows checkout or git worktree can have
    CRLF, which javac reads the same. OSError when a source file can't be read."""
    if data is None:
        data = _source_bytes()
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def deck_lab_sources():
    """Deck Lab's own Java sources: runtime.SOURCE (DeckLabSim's) first, then every other .java file
    beside it, by name."""
    others = sorted((path for path in runtime.SOURCE.parent.glob("*.java") if path.name != runtime.SOURCE.name),
                    key=lambda path: path.name)
    return [runtime.SOURCE, *others]


def _source_bytes():
    """The card log's source as one run of bytes: DeckLabSim's (runtime.SOURCE); then for each other
    source of deck_lab_sources() a NUL, "decklab/<its file name>", a NUL and its source. With no
    other source, DeckLabSim's alone. OSError when a file can't be read."""
    sources = deck_lab_sources()
    data = sources[0].read_bytes()
    for other in sources[1:]:
        data += b"\0" + f"decklab/{other.name}\0".encode() + other.read_bytes()
    return data


def _parse_patch_list(text):
    """{class file: game-patch id, or None for a neutral one} from runtime.FORGE_PATCH_LIST's text,
    sorted by class file; lines that aren't "<class file> <id>" are passed over ("#" starts a
    comment)."""
    patches = {}
    for line in text.splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) != 2 or not runtime.CLASS_FILE.fullmatch(parts[0]):
            continue
        if parts[1] == runtime.NEUTRAL:
            patches[parts[0]] = None
        elif runtime.GAME_PATCH_ID.fullmatch(parts[1]):
            patches[parts[0]] = parts[1]
    return dict(sorted(patches.items()))


def forge_patches(forge_jar):
    """Deck Lab's changes in this Forge jar, from its FORGE_PATCH_LIST: {class file: game-patch
    id, or None for a neutral one}, sorted by class file; {} for a jar without the list (not the
    fork's build), or for one that can't be read, which isn't kept, so the next call reads it
    again. Kept while the jar's size and time stay the same. Never raises."""
    try:
        stat = Path(forge_jar).stat()
    except OSError:
        return {}
    path = str(forge_jar)
    known = runtime._forge_patches.get(path)
    if known is not None and known[:2] == (stat.st_size, stat.st_mtime_ns):
        return dict(known[2])
    try:
        with zipfile.ZipFile(forge_jar) as z:
            try:
                text = z.read(runtime.FORGE_PATCH_LIST).decode("utf-8")
            except KeyError:
                text = ""
    except (OSError, EOFError, zlib.error, zipfile.BadZipFile, UnicodeDecodeError) as e:
        common._log(f"Deck Lab's changes can't be read from Forge's jar ({forge_jar}): {e!r}")
        return {}
    found = _parse_patch_list(text)
    runtime._forge_patches[path] = (stat.st_size, stat.st_mtime_ns, found)
    return dict(found)


def _parse_switch_list(text):
    """The switch ids in runtime.FORK_SWITCH_LIST's text, sorted and distinct: each line's first word, when
    it's runtime.PILOT_SWITCH_ID ("#" starts a comment)."""
    ids = set()
    for line in text.splitlines():
        parts = line.split("#", 1)[0].split()
        if parts and runtime.PILOT_SWITCH_ID.fullmatch(parts[0]):
            ids.add(parts[0])
    return sorted(ids)


def fork_switches(forge_jar):
    """The fork's AI switches in this Forge jar (runtime.FORK_SWITCH_LIST), sorted: [] for a jar without
    the list (a build from before AI round 1, or stock Forge) or one that can't be read, which
    isn't kept, so the next call reads it again. Kept while the jar's size and time stay the
    same. Never raises."""
    try:
        stat = Path(forge_jar).stat()
    except OSError:
        return []
    path = str(forge_jar)
    known = runtime._fork_switches.get(path)
    if known is not None and known[:2] == (stat.st_size, stat.st_mtime_ns):
        return list(known[2])
    try:
        with zipfile.ZipFile(forge_jar) as z:
            try:
                text = z.read(runtime.FORK_SWITCH_LIST).decode("utf-8")
            except KeyError:
                text = ""
    except (OSError, EOFError, zlib.error, zipfile.BadZipFile, UnicodeDecodeError) as e:
        common._log(f"The AI switches can't be read from Forge's jar ({forge_jar}): {e!r}")
        return []
    found = _parse_switch_list(text)
    runtime._fork_switches[path] = (stat.st_size, stat.st_mtime_ns, found)
    return list(found)


def game_patch_ids(patches):
    """{class file: id} of the game-changing ones among patches (forge_patches()'s)."""
    return {name: pid for name, pid in sorted(patches.items()) if pid is not None}


def _classes():
    """What a good card-log jar holds: DeckLabSim's classes and Deck Lab's own (runtime.CLASSES)."""
    return runtime.CLASSES


def pilot_switch_ids():
    """The pilot switches a card-log jar holds, sorted: every one of runtime.PILOT_SWITCHES, as each
    plays from one of Deck Lab's own classes (a build without one fails)."""
    return sorted(runtime.PILOT_SWITCHES)


def _tools_problem(java):
    """Why the card log can't be built with this java (none, or a JRE), or None."""
    if not java:
        return runtime.NO_JAVA
    if _tool(java, "javac") is None or _tool(java, "jar") is None:
        return runtime.NO_JDK
    return None


def _checked_problem(version, forge_jar=None, source=None):
    """Why the card log isn't used with this Forge version, or None: it was never checked,
    it was checked with another card-log source (source: the current one's
    source_sha256(); None: read it now), its latest check failed, or (given the Forge
    jar's path) the jar is another build than the one checked, or one whose build can't be
    read when the check names a build."""
    if source is None:
        try:
            source = source_sha256()
        except OSError as e:
            common._log(f"The card log's source can't be read: {e}")
            return runtime.NO_SOURCE
    check = runtime._checks(source).get(version)
    if check is None:
        return unchecked_problem(version)
    if check["source"] != source:
        return changed_problem(version)
    if not check["ok"]:
        return failed_problem(version)
    if check["build"] is not None and forge_jar is not None:
        build = forge_build(forge_jar)
        if build is None:
            return unknown_build_problem(version, check["build"])
        if build != check["build"]:
            return other_build_problem(version, build, check["build"])
    return None


def _file_sha256(path):
    """SHA-256 hex digest of a file's raw bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def prebuilt_candidates(forge_dir=None):
    """Candidate paths for a prebuilt decklab-sim.jar, in priority order:
    1. In Deck Lab's data folder (<DATA>/forge/prebuilt/decklab-sim.jar)
    2. Bundled app path (lib/forge/prebuilt/ and sys._MEIPASS when frozen)
    3. Beside the Forge install (<forge_dir>/decklab-sim.jar)."""
    candidates = []
    env_data = os.environ.get("DECKLAB_DATA_DIR")
    if env_data and Path(common.DATA_DIR) == common.config.DATA / "forge":
        candidates.append(Path(env_data) / "forge" / "prebuilt" / runtime.PREBUILT_JAR)
    candidates.append(Path(common.DATA_DIR) / "prebuilt" / runtime.PREBUILT_JAR)
    candidates.append(runtime.PREBUILT_DIR / runtime.PREBUILT_JAR)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "decklab" / "lib" / "forge" / "prebuilt" / runtime.PREBUILT_JAR)
    if forge_dir is not None:
        candidates.append(Path(forge_dir) / runtime.PREBUILT_JAR)
    seen, out = set(), []
    for path in candidates:
        key = str(path)
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def _prebuilt_jar_info(jar_path):
    """(jar_sha256, has_classes) for jar_path, cached by (size, mtime_ns); None if unreadable."""
    try:
        stat = jar_path.stat()
    except OSError:
        return None
    key = str(jar_path)
    stamp = (stat.st_size, stat.st_mtime_ns)
    known = runtime._prebuilt.get(key)
    if known is not None and known[:2] == stamp:
        return known[2], known[3]
    try:
        sha = _file_sha256(jar_path)
    except OSError:
        return None
    ok = runtime._good_jar(jar_path, _classes())
    runtime._prebuilt[key] = (stat.st_size, stat.st_mtime_ns, sha, ok)
    return sha, ok


def _verify_prebuilt(jar_path, source, version=None, forge_jar=None, patches=None):
    """True when jar_path and its adjacent decklab-sim.json manifest match source, the jar's
    own SHA-256 and required classes, and the current Forge version / patches."""
    manifest_path = jar_path.with_name(runtime.PREBUILT_MANIFEST)
    if not jar_path.is_file() or not manifest_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(manifest, dict):
        return False
    if manifest.get("source_sha256") != source:
        return False
    expected_sha = manifest.get("jar_sha256")
    if not isinstance(expected_sha, str) or not runtime.SHA_RE.fullmatch(expected_sha):
        return False
    listed_classes = manifest.get("classes")
    if (not isinstance(listed_classes, list)
            or not all(isinstance(name, str) for name in listed_classes)
            or not set(_classes()) <= set(listed_classes)):
        return False
    switches = manifest.get("pilot_switches")
    if switches != pilot_switch_ids():
        return False
    manifest_version = manifest.get("forge_version")
    if manifest_version is None or (version is not None and manifest_version != version):
        return False
    manifest_patches = manifest.get("forge_patches")
    if not isinstance(manifest_patches, dict) or not manifest_patches:
        return False
    if forge_jar is not None:
        current_patches = forge_patches(forge_jar) if patches is None else patches
        if not current_patches or manifest_patches != current_patches:
            return False
        if manifest.get("forge_build") is not None and manifest.get("forge_build") != forge_build(forge_jar):
            return False
        if manifest.get("fork_switches") is not None and manifest.get("fork_switches") != fork_switches(forge_jar):
            return False
    elif version is None:
        return False
    info = _prebuilt_jar_info(jar_path)
    return info is not None and info[0] == expected_sha and info[1]


def find_prebuilt(source, version=None, forge_jar=None, forge_dir=None, patches=None):
    """Return the first verified prebuilt decklab-sim.jar Path, or None."""
    if forge_dir is None and forge_jar is not None:
        forge_dir = Path(forge_jar).parent
    for candidate in prebuilt_candidates(forge_dir):
        if _verify_prebuilt(candidate, source, version=version, forge_jar=forge_jar, patches=patches):
            return candidate
    return None


def _manifest_main(text):
    """A jar manifest's main section: {attribute name in lower case: value}. A manifest
    line is at most 72 bytes, so a long value goes on in continuation lines that start
    with one space."""
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith(" ") and lines:
            lines[-1] += line[1:]
        elif not line:
            break                   # the end of the main section
        else:
            lines.append(line)
    attributes = {}
    for line in lines:
        name, sep, value = line.partition(":")
        if sep:
            attributes.setdefault(name.strip().lower(), value.strip())
    return attributes


def _manifest_add_opens(text):
    """The --add-opens flags for a jar manifest's Add-Opens attribute (main section):
    ["--add-opens", "java.desktop/java.beans=ALL-UNNAMED", ...]."""
    value = _manifest_main(text).get("add-opens", "")
    return [flag for module in value.split() for flag in ("--add-opens", f"{module}=ALL-UNNAMED")]


def _manifest(forge_jar):
    """The text of a jar's manifest: OSError, zipfile.BadZipFile, KeyError (none) or
    UnicodeDecodeError when it can't be read."""
    with zipfile.ZipFile(forge_jar) as z:
        return z.read("META-INF/MANIFEST.MF").decode("utf-8")


def _add_opens(forge_jar):
    """The --add-opens flags Forge's jar asks for. java applies a manifest's Add-Opens only
    to the jar it starts with -jar; the card log starts with -cp, so they go on the
    command line instead."""
    return _manifest_add_opens(runtime._manifest(forge_jar))


def release_url(build=None):
    """The GitHub release of a fork build (runtime.RELEASE's by default)."""
    return f"{runtime.RELEASES}/tag/{build or runtime.RELEASE}"


def release_check(forge_jar):
    """{"build": the installed jar's build or None, "expected": runtime.RELEASE, "matches": bool,
    "advice": one plain sentence}: whether the Forge at forge_jar (None: none found) is the
    build this Deck Lab expects, and what to do when it isn't. Never raises."""
    build = forge_build(forge_jar) if forge_jar is not None else None
    expected, url = runtime.RELEASE, release_url()
    if build == expected:
        advice = f"Forge is build {build}, the one this Deck Lab expects."
    elif forge_jar is None:
        advice = (f"No Forge was found: download Deck Lab's Forge {expected} ({url}), verify its SHA-256, "
                  f"unzip it, and configure forge_dir (or place it in the default forge-decklab folder).")
    elif build is None:
        advice = (f"This Forge's build can't be read from its jar. This Deck Lab expects {expected}: "
                  f"download it from {url} and set forge_dir to its folder.")
    else:
        advice = (f"This Forge is build {build}, not the {expected} this Deck Lab expects. Matchups still play, "
                  f"but per-card stats need a build the card log was checked with: download {expected} "
                  f"from {url} and set forge_dir to its folder, or run cardlog-check with this one.")
    return {"build": build, "expected": expected, "matches": build == expected, "advice": advice}


def forge_build(forge_jar):
    """Which Forge build a jar is: its manifest's Implementation-Version, like
    "2.0.15-SNAPSHOT-09.28", or None when that can't be read. Kept while the jar's size
    and time stay the same (reading it takes about 60 ms, and status() asks on every
    page load). Never raises for a jar that can't be read."""
    try:
        stat = Path(forge_jar).stat()
    except OSError:
        return None
    path = str(forge_jar)
    known = runtime._builds.get(path)
    if known is not None and known[:2] == (stat.st_size, stat.st_mtime_ns):
        return known[2]
    try:
        build = _manifest_main(runtime._manifest(forge_jar)).get("implementation-version")
    except (OSError, EOFError, zlib.error, zipfile.BadZipFile, KeyError, UnicodeDecodeError) as e:
        common._log(f"Forge's build can't be read from its jar's manifest ({forge_jar}): {e!r}")
        build = None
    if build is not None and not runtime.VERSION_RE.fullmatch(build):
        build = None
    runtime._builds[path] = (stat.st_size, stat.st_mtime_ns, build)
    return build


def build_prebuilt(forge_dir, out_dir, java=None):
    """Compile decklab/lib/forge/java/decklab/*.java against the Forge jar in forge_dir and
    write decklab-sim.jar + decklab-sim.json manifest into out_dir.

    Raises ForgeError when Forge, a JDK (javac + jar), or Deck Lab's sources are unavailable
    or compilation fails. Returns a dict with the manifest fields plus 'jar' and 'manifest' paths."""
    from . import install

    forge_dir = Path(forge_dir)
    out_dir = Path(out_dir)
    jar_name, version = install._find_jar(forge_dir)
    if jar_name is None:
        raise common.ForgeError(f"No Forge jar found in {forge_dir}.")
    forge_jar = forge_dir / jar_name
    patches = forge_patches(forge_jar)
    if not patches:
        raise common.ForgeError(runtime.NOT_FORK)
    if java is None:
        try:
            configured = common._settings().get("forge_java")
        except Exception:
            configured = None
        java = install.find_java(configured)
    if not java:
        raise common.ForgeError(runtime.NO_JAVA)
    javac, jar_tool = _tool(java, "javac"), _tool(java, "jar")
    if javac is None or jar_tool is None:
        raise common.ForgeError(runtime.NO_JDK)
    try:
        source = source_sha256()
    except OSError:
        raise common.ForgeError(runtime.NO_SOURCE) from None
    out_dir.mkdir(parents=True, exist_ok=True)
    jar_path = out_dir / runtime.PREBUILT_JAR
    manifest_path = out_dir / runtime.PREBUILT_MANIFEST
    with runtime._build_lock(out_dir):
        problem = runtime._build(out_dir, jar_path, javac, jar_tool, forge_jar, version)
        if problem:
            raise common.ForgeError(problem)
        jar_sha = _file_sha256(jar_path)
        manifest = {
            "format": 1,
            "source_sha256": source,
            "jar_sha256": jar_sha,
            "forge_version": version,
            "forge_build": forge_build(forge_jar),
            "forge_patches": patches,
            "game_patches": game_patch_ids(patches),
            "pilot_switches": pilot_switch_ids(),
            "fork_switches": fork_switches(forge_jar),
            "classes": list(_classes()),
        }
        common._write_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    runtime._prebuilt.pop(str(jar_path), None)
    return {**manifest, "jar": str(jar_path.resolve()), "manifest": str(manifest_path.resolve())}
