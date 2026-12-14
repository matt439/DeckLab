"""In-memory CSS and JS bundling for Deck Lab's static web shell (zero build step).

decklab/web/index.html on disk remains the single source of truth for asset load
order so static audits, JS global checks, and unit-test harnesses keep reading
the individual files untouched. When the HTTP server serves /, it rewrites the
ordered stylesheet and deferred-script blocks to /app.css and /app.js and serves
the concatenated bytes in memory, refreshed automatically whenever index.html or
any constituent file changes on disk.
"""
import os
import re
import threading
from pathlib import Path

BUNDLE_ROUTES = {"/app.css": "css", "/app.js": "js"}
BUNDLE_CACHE_LIMIT = 64

_HTML_TOKEN_RE = re.compile(
    r"<!--.*?-->"
    r"|(?P<link>[ \t]*<link\b[^>]*>[ \t]*(?:\r?\n)?)"
    r"|(?P<script>[ \t]*<script\b[^>]*></script>[ \t]*(?:\r?\n)?)",
    re.S | re.I,
)
_ATTR_RE = re.compile(r'([A-Za-z_:][\w:.-]*)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')
_ASSET_NAME_RE = {
    "css": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.css\Z"),
    "js": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.js\Z"),
}

_lock = threading.Lock()
_MANIFEST_CACHE = {}    # {str(index_path): (stat_key, css_names, js_names)}
_BUNDLE_CACHE = {}      # {(str(web_dir), kind): (bundle_key, stats_by_name, StaticBody)}


def _stat_key(path):
    info = os.stat(path)
    return info.st_mtime_ns, info.st_size


def _parse_attrs(open_tag):
    """Attributes of a single opening HTML tag as {lowercase_name: value_or_True}."""
    attrs = {}
    body = open_tag[open_tag.find(" ") + 1:] if " " in open_tag else ""
    body = body.rstrip(">/ \t\r\n")
    for match in _ATTR_RE.finditer(body):
        name = match.group(1).lower()
        val = match.group(2) if match.group(2) is not None else (
            match.group(3) if match.group(3) is not None else match.group(4))
        attrs[name] = True if val is None else val
    return attrs


def _eol(chunk):
    if chunk.endswith("\r\n"):
        return "\r\n"
    return "\n" if chunk.endswith("\n") else ""


def parse_index_tags(html_text):
    """Ordered top-level stylesheet <link> and deferred <script> matches in html_text.

    Returns (css_matches, js_matches), each a list of (start, end, filename, eol).
    HTML comments and non-deferred scripts (such as /theme-boot.js) are left out.
    """
    css_matches, js_matches = [], []
    for match in _HTML_TOKEN_RE.finditer(html_text):
        chunk = match.group("link")
        if chunk is not None:
            open_tag = chunk.strip()
            attrs = _parse_attrs(open_tag)
            href = attrs.get("href")
            rel = attrs.get("rel")
            if isinstance(rel, str) and rel.strip().lower() == "stylesheet" and isinstance(href, str) and href.startswith("/"):
                name = href[1:]
                if _ASSET_NAME_RE["css"].fullmatch(name):
                    css_matches.append((match.start(), match.end(), name, _eol(chunk)))
            continue
        chunk = match.group("script")
        if chunk is not None:
            open_end = chunk.find(">")
            attrs = _parse_attrs(chunk[:open_end + 1].strip())
            src = attrs.get("src")
            if "defer" in attrs and isinstance(src, str) and src.startswith("/"):
                name = src[1:]
                if _ASSET_NAME_RE["js"].fullmatch(name):
                    js_matches.append((match.start(), match.end(), name, _eol(chunk)))
    return css_matches, js_matches


def _manifest(web_dir):
    """(index_stat, css_names, js_names) for web_dir/index.html, cached by mtime/size."""
    index_path = Path(web_dir) / "index.html"
    try:
        stat_key = _stat_key(index_path)
    except OSError:
        return None
    key = str(index_path)
    with _lock:
        cached = _MANIFEST_CACHE.get(key)
        if cached is not None and cached[0] == stat_key:
            return cached
    try:
        text = index_path.read_text(encoding="utf-8")
        after = _stat_key(index_path)
    except (OSError, UnicodeDecodeError):
        return None
    css_matches, js_matches = parse_index_tags(text)
    entry = (stat_key, tuple(m[2] for m in css_matches), tuple(m[2] for m in js_matches))
    if after == stat_key:
        with _lock:
            if len(_MANIFEST_CACHE) >= BUNDLE_CACHE_LIMIT:
                _MANIFEST_CACHE.clear()
            _MANIFEST_CACHE[key] = entry
    return entry


def rewrite_index(body, web_dir):
    """Collapse ordered stylesheet links and deferred scripts in index.html to /app.css and /app.js.

    Leaves non-deferred scripts (e.g. /theme-boot.js) intact. Only collapses a group when
    index.html lists at least two matching top-level files and all of them exist in web_dir,
    so minimal single-file test fixtures keep their original tags unchanged.
    """
    web_dir = Path(web_dir)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return body
    css_matches, js_matches = parse_index_tags(text)
    bundle_css = len(css_matches) >= 2 and all((web_dir / name).is_file() for _, _, name, _ in css_matches)
    bundle_js = len(js_matches) >= 2 and all((web_dir / name).is_file() for _, _, name, _ in js_matches)
    if not bundle_css and not bundle_js:
        return body
    edits = []
    if bundle_css:
        first_start, first_end, _, first_eol = css_matches[0]
        edits.append((first_start, first_end, f'<link rel="stylesheet" href="/app.css">{first_eol}'))
        for start, end, _, _ in css_matches[1:]:
            edits.append((start, end, ""))
    if bundle_js:
        first_start, first_end, _, first_eol = js_matches[0]
        edits.append((first_start, first_end, f'<script src="/app.js" defer></script>{first_eol}'))
        for start, end, _, _ in js_matches[1:]:
            edits.append((start, end, ""))
    for start, end, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        text = text[:start] + replacement + text[end:]
    return text.encode("utf-8")


def bundle_body(web_dir, kind, make_body):
    """(stats_by_name, StaticBody) for /app.css (kind='css') or /app.js (kind='js'), or None.

    Returns None when index.html has fewer than two files of that kind (letting standalone
    files such as single-file test app.js fall through to normal static serving).
    """
    web_dir = Path(web_dir)
    manifest = _manifest(web_dir)
    if manifest is None:
        return None
    index_stat, css_names, js_names = manifest
    names = css_names if kind == "css" else js_names
    if len(names) < 2:
        return None
    try:
        file_stats = {name: _stat_key(web_dir / name) for name in names}
    except OSError:
        return None
    bundle_key = (index_stat, tuple((name, file_stats[name]) for name in names))
    cache_key = (str(web_dir), kind)
    with _lock:
        cached = _BUNDLE_CACHE.get(cache_key)
        if cached is not None and cached[0] == bundle_key:
            return cached[1], cached[2]
    parts = []
    try:
        for name in names:
            raw = (web_dir / name).read_bytes().removeprefix(b"\xef\xbb\xbf")
            if raw and not raw.endswith(b"\n"):
                raw += b"\n"
            parts.append(f"/* {name} */\n".encode("ascii") + raw)
        stable = (_stat_key(web_dir / "index.html") == index_stat
                  and all(_stat_key(web_dir / name) == file_stats[name] for name in names))
    except OSError:
        return None
    stats_by_name = {"index.html": index_stat, **file_stats}
    built = make_body(b"".join(parts))
    if stable:
        with _lock:
            if len(_BUNDLE_CACHE) >= BUNDLE_CACHE_LIMIT:
                _BUNDLE_CACHE.clear()
            _BUNDLE_CACHE[cache_key] = (bundle_key, stats_by_name, built)
    return stats_by_name, built
