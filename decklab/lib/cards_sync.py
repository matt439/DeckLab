"""HTTP client and Scryfall bulk/index update pipeline for decklab.lib.cards.

All patchable paths, locks, and update hooks remain owned by cards.py and are
accessed through runtime so existing callers and test patches use one binding.
"""
import gzip
import json
import os
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from decklab.lib import card_index, cards as runtime, config
from decklab.lib.card_index import INDEX_VERSION

_MAX_JSON_BYTES = 16 * 1024 * 1024
_DEFAULT_BULK_MAX_BYTES = 512 * 1024 * 1024


def _validate_url(url):
    parsed = urllib.parse.urlsplit(str(url or ""))
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme == "https" and parsed.netloc:
        return str(url)
    if parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return str(url)
    raise ValueError(f"Unsupported URL scheme (expected https): {url!r}")


class _ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every HTTP redirect target before connecting."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


# --- HTTP -----------------------------------------------------------------



def _open_url(url, accept="application/json", timeout=60, headers=None):
    """Open url with the Deck Lab User-Agent, spacing requests runtime.MIN_REQUEST_GAP apart.
    headers adds more request headers (a conditional request's If-None-Match)."""
    _validate_url(url)
    with runtime._request_lock:
        wait = runtime._last_request + runtime.MIN_REQUEST_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        runtime._last_request = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": runtime.USER_AGENT, "Accept": accept,
                                                   **(headers or {})})
    opener = urllib.request.build_opener(_ValidatingRedirectHandler())
    return opener.open(request, timeout=timeout)


def _get_json(url, timeout=60, max_bytes=_MAX_JSON_BYTES):
    with runtime._open_url(url, timeout=timeout) as response:
        raw = response.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise DownloadTooLarge("JSON response is too large")
        return json.loads(raw.decode("utf-8"))


class DownloadTooLarge(OSError):
    """A bounded download exceeded the caller's byte limit."""


def _download(url, dest, accept="*/*", timeout=60, headers=None, response_headers=None, max_bytes=None):
    """Stream url to dest through a temp file, so a failed download never leaves
    half a file behind. Returns the number of bytes written. headers adds request
    headers; response_headers, a dict, gets the response's headers. A 304 (Not
    Modified) answer to a conditional request raises urllib.error.HTTPError,
    leaving dest as it was."""
    effective_max = _DEFAULT_BULK_MAX_BYTES if max_bytes is None else max_bytes
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as out:
            deadline = time.monotonic() + timeout if timeout is not None else None
            with runtime._open_url(url, accept, timeout=timeout, headers=headers) as response:
                if response_headers is not None:
                    response_headers.update(response.headers.items())
                expected = response.headers.get("Content-Length")
                expected_int = int(expected) if expected and expected.isascii() and expected.isdecimal() else None
                if expected_int is not None and expected_int > effective_max:
                    raise DownloadTooLarge("Download exceeds maximum allowed size")
                size = 0
                read = response.read if deadline is None else getattr(response, "read1", response.read)
                while chunk := read(1 << 20):
                    size += len(chunk)
                    if size > effective_max:
                        raise DownloadTooLarge("Download exceeds maximum allowed size")
                    if deadline is not None and time.monotonic() >= deadline:
                        raise TimeoutError("Download timed out")
                    out.write(chunk)
        if expected_int is not None and expected_int != size:
            raise OSError(f"{url}: got {size} bytes, expected {expected_int}")
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return size


def _read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


# --- Bulk download ----------------------------------------------------------

def bulk_path(kind):
    return runtime._data_path(runtime.SCRYFALL_DIR, runtime._INIT_PATHS[0], "scryfall") / f"{kind}.jsonl.gz"


def _is_stale(kind, meta):
    info = meta.get(kind)
    if not info or not runtime.bulk_path(kind).exists():
        return True
    return card_index._now() - datetime.fromisoformat(info["downloaded_at"]) > runtime.MAX_BULK_AGE


def _no_data_error(url, error):
    return RuntimeError(f"Couldn't download Scryfall's card data ({url}): {error}. There's no "
                        f"local copy yet, so connect to the internet and run: "
                        f"python -m decklab.lib.cards update")


def download_bulk(force=False, log=print):
    """Download each bulk file that is missing or over a week old (all of them
    with force). Returns the kinds that were downloaded.

    When Scryfall can't be reached or a download is cut off, the local file is
    kept (a failed download never replaces it) and the next update tries
    again. Raises RuntimeError only when a file has no local copy to fall back on."""
    meta_file = runtime._data_path(runtime.BULK_META_FILE, runtime._INIT_PATHS[2], "scryfall", "bulk.json")
    meta = _read_json(meta_file, {})
    if not isinstance(meta, dict):
        meta = {}
    wanted = [kind for kind in runtime.BULK_TYPES if force or _is_stale(kind, meta)]
    for kind in runtime.BULK_TYPES:
        if kind not in wanted:
            log(f"{kind}: fresh (Scryfall {meta[kind]['updated_at'][:10]}, "
                f"downloaded {meta[kind]['downloaded_at'][:10]})")
    if not wanted:
        return []

    try:
        listing = {entry["type"]: entry for entry in runtime._get_json(runtime.BULK_LIST_URL)["data"]}
    except runtime.NETWORK_ERRORS + (KeyError, TypeError) as e:
        if not all(runtime.bulk_path(kind).exists() for kind in runtime.BULK_TYPES):
            raise _no_data_error(runtime.BULK_LIST_URL, e) from e
        log(f"Couldn't reach Scryfall ({e}); keeping the local bulk files.")
        return []

    downloaded = []
    for kind in wanted:
        entry = listing.get(kind) or {}
        old = meta.get(kind, {})
        if (not force and entry.get("updated_at") and old.get("updated_at") == entry["updated_at"]
                and runtime.bulk_path(kind).exists()):
            # Scryfall hasn't published anything newer; just restart the clock.
            old["downloaded_at"] = card_index._now().isoformat(timespec="seconds")
            log(f"{kind}: unchanged on Scryfall since {entry['updated_at'][:10]}")
            continue
        uri = entry.get("jsonl_download_uri")
        try:
            if not uri:
                raise ValueError(f"{runtime.BULK_LIST_URL} doesn't list a {kind} file")
            log(f"{kind}: downloading {uri}")
            started = time.monotonic()
            size = runtime._download(uri, runtime.bulk_path(kind))
        except runtime.NETWORK_ERRORS as e:
            if not runtime.bulk_path(kind).exists():
                raise _no_data_error(uri or runtime.BULK_LIST_URL, e) from e
            log(f"{kind}: download failed ({e}); keeping the local file.")
            continue
        meta[kind] = {"updated_at": entry["updated_at"], "uri": uri,
                      "downloaded_at": card_index._now().isoformat(timespec="seconds")}
        _write_json(meta_file, meta)     # saved per file, in case the next one fails
        log(f"  {size / 1e6:.1f} MB in {time.monotonic() - started:.0f} s")
        downloaded.append(kind)
    _write_json(meta_file, meta)
    return downloaded


def _update_combos(force, log):
    """Commander Spellbook's combo list (decklab.lib.combos), a step of its own:
    it isn't one of runtime.BULK_TYPES, and nothing it raises fails the update or keeps
    the card index from being built. Tests patch this out."""
    try:
        from decklab.lib import combos
        combos.update(force=force, log=log)
    except Exception as e:      # noqa: BLE001 (the card index matters more)
        log(f"Combo list: not updated ({type(e).__name__}: {e}); keeping what's on the PC.")


def _update_official_lists(force, log):
    """The newest Commander announcement in Wizards' sitemap
    (decklab.lib.official_lists), a step of its own like _update_combos: nothing
    it raises fails the update. Tests patch this out."""
    try:
        from decklab.lib import official_lists
        official_lists.update(force=force, log=log)
    except Exception as e:      # noqa: BLE001 (the card index matters more)
        log(f"Official lists: not checked ({type(e).__name__}: {e}); keeping the last result.")


def _official_before(log):
    """The Game Changer flags and Commander bans of the index about to be replaced (official_lists.snapshot),
    or None when there's none or it can't be read: then no change is claimed (E9-S36)."""
    index_file = runtime._data_path(runtime.INDEX_FILE, runtime._INIT_PATHS[1], "scryfall", "index.json.gz")
    if not index_file.exists():
        return None
    try:
        from decklab.lib import official_lists
        return official_lists.read_snapshot(index_file)
    except Exception as e:      # noqa: BLE001 (the new index matters more)
        log(f"Game Changers and Commander bans: the old index can't be read ({type(e).__name__}), "
            f"so no change is claimed.")
        return None


def _record_official_changes(old_flags, index, log):
    """Keep what changed in the Game Changer flags and Commander bans (official_lists.record_changes). A
    failure is logged and never fails the update."""
    if old_flags is None:
        return
    try:
        from decklab.lib import official_lists
        official_lists.record_changes(old_flags, index, log)
    except Exception as e:      # noqa: BLE001 (the update itself has succeeded)
        log(f"Game Changers and Commander bans: the change wasn't kept ({type(e).__name__}: {e}); "
            f"the card data update still succeeded.")


def write_index(index, path=None):
    path = runtime._data_path(runtime.INDEX_FILE, runtime._INIT_PATHS[1], "scryfall", "index.json.gz") if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6) as gz:
                gz.write(json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def update(force=False, log=print):
    """Download stale bulk files, then rebuild the index if it's missing or
    older than them. Returns True when the index was rebuilt. The combo list
    and the official lists' check come after the index (they don't need it),
    so their downloads never hold it up."""
    downloaded = download_bulk(force, log)
    try:
        return _update_index(force, downloaded, log)
    finally:
        runtime._update_combos(force, log)
        runtime._update_official_lists(force, log)


def _update_index(force, downloaded, log):
    """runtime.update()'s index step: rebuild the index if it's missing or older than
    the bulk files. Returns True when it was rebuilt."""
    index_file = runtime._data_path(runtime.INDEX_FILE, runtime._INIT_PATHS[1], "scryfall", "index.json.gz")
    meta_file = runtime._data_path(runtime.BULK_META_FILE, runtime._INIT_PATHS[2], "scryfall", "bulk.json")
    meta = _read_json(meta_file, {})
    if not isinstance(meta, dict):
        meta = {}
    bulk_dates = {kind: meta.get(kind, {}).get("updated_at", "unknown") for kind in runtime.BULK_TYPES}
    # Older indexes remain readable. Refresh cached printing details once so the
    # scanner has face illustrations, printing languages and verified promo treatments.
    stamp = {"version": INDEX_VERSION, "illustration_ids": True, "printing_languages": True,
             "datestamped_prereleases": True, "rarity": True, **bulk_dates}
    if not force and not downloaded and index_file.exists() and meta.get("index") == stamp:
        try:
            runtime._get()          # an index that's damaged on disk is rebuilt, not kept
        except runtime.INDEX_ERRORS as e:
            log(f"The index can't be read ({e}); rebuilding it.")
        else:
            log(f"Index is up to date ({index_file}).")
            return False

    log("Building the index...")
    started = time.monotonic()
    old_flags = runtime._official_before(log)
    index = runtime.build_index(runtime.bulk_path("default_cards"), runtime.bulk_path("oracle_tags"), bulk_dates, log)
    write_index(index, index_file)
    meta["index"] = stamp
    _write_json(meta_file, meta)
    with runtime._index_lock:
        runtime._index = None     # the next lookup loads the new index
    runtime._record_official_changes(old_flags, index, log)

    n_printings = sum(len(numbers) for numbers in index["printings"].values())
    log(f"Index: {len(index['cards']):,} cards, {n_printings:,} printings, "
        f"{index_file.stat().st_size / 1e6:.1f} MB, built in {time.monotonic() - started:.0f} s")
    for role, info in index["roles"].items():
        in_index = sum(1 for c in index["cards"].values() if role in c["roles"])
        log(f"  {role:<13} tag {info['tag']:<13} {info['oracle_cards']:>6,} oracle cards "
            f"({in_index:,} names in the index)")
    changers = sum(1 for c in index["cards"].values() if c["game_changer"])
    log(f"  game changers: {changers}")
    makers = sum(1 for c in index["cards"].values() if "tokens" in c or "token_names" in c)
    log(f"  tokens, emblems and reminders: {len(index['tokens']):,} ({makers:,} cards make some)")
    return True


