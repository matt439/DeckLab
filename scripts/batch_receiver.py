"""Lightweight, zero-dependency HTTPS-friendly upload receiver for Deck Lab Scanner Audit Batches.

Receives Audit Batch `.zip` files directly from the Deck Lab Scanner mobile PWA
over CORS `fetch()` (designed to sit behind Cloudflare Tunnel, Tailscale Serve,
or a reverse proxy terminating HTTPS). Verifies ZIP CRC integrity before saving
and never overwrites an existing archive.

Usage:
    python scripts/batch_receiver.py --generate-token
    python scripts/batch_receiver.py --out-dir ./audit-batches --host 127.0.0.1 --port 8787 \
        --token-file ./upload-token.txt --allow-origin https://scanner.example.com
"""
import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import http.server
import io
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
import zlib


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_MAX_BYTES = 104_857_600  # 100 MiB
READ_CHUNK_BYTES = 65_536
REQUEST_TIMEOUT_SECONDS = 60
HEADER_TIMEOUT_SECONDS = 15
UPLOAD_TOTAL_DEADLINE_SECONDS = 180
MAX_ACTIVE_CONNECTIONS = 32
MAX_CONCURRENT_UPLOADS = 4
MAX_ZIP_ENTRIES = 10_000
MAX_BATCH_JSON_BYTES = 16 * 1024 * 1024
ALLOWED_METHODS = "GET, POST, PUT, OPTIONS"
ALLOWED_HEADERS = "Authorization, Content-Type, X-DeckLab-Filename, X-DeckLab-Label"
_MAX_STEM_LEN = 96
_MAX_COLLISION_INDEX = 9999
_DEFAULT_SAVE_LOCK = threading.Lock()
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_SAFELISTED_UPLOAD_TYPES = frozenset({
    "text/plain",
    "application/x-www-form-urlencoded",
    "multipart/form-data",
})
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _token_matches(presented, expected):
    """Constant-time token comparison safe for arbitrary Unicode input."""
    if not presented or not expected:
        return False
    a = hashlib.sha256(str(presented).encode("utf-8", errors="surrogateescape")).digest()
    b = hashlib.sha256(str(expected).encode("utf-8", errors="surrogateescape")).digest()
    return hmac.compare_digest(a, b)


def is_loopback_host(host):
    """Return True when host refers strictly to a local loopback interface."""
    normalized = str(host or "").strip().lower().strip("[]")
    return normalized in {"127.0.0.1", "::1", "localhost"}


def sanitize_zip_filename(raw, now=None):
    """Sanitize a client-supplied filename into a safe single-segment .zip name."""
    text = str(raw or "").strip()
    leaf = re.split(r"[/\\]", text)[-1].strip() if text else ""
    if leaf.lower().endswith(".zip"):
        leaf = leaf[:-4]
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", leaf)
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    cleaned = cleaned.strip(".-")
    if len(cleaned) > _MAX_STEM_LEN:
        cleaned = cleaned[:_MAX_STEM_LEN].rstrip(".-")
    if not cleaned:
        dt = now if isinstance(now, datetime) else datetime.now(timezone.utc)
        cleaned = f"decklab-batch-{dt.strftime('%Y-%m-%d-%H%M%S')}"
    if cleaned.split(".", 1)[0].upper() in _WIN_RESERVED_NAMES:
        cleaned = f"batch-{cleaned}"[:_MAX_STEM_LEN].rstrip(".-")
    return f"{cleaned}.zip"


def _is_unsafe_zip_member(info):
    """Return True if a ZIP entry uses traversal, absolute/backslash paths, drive letters, or symlinks."""
    name = info.filename or ""
    if not name or name.startswith(("/", "\\")) or "\\" in name or _WIN_DRIVE_RE.match(name):
        return True
    if ".." in name.split("/"):
        return True
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _validate_zip_stream(zf, *, max_uncompressed_bytes):
    """Verify ZIP member count, path safety, decompressed byte caps, CRCs, and optional batch.json metadata."""
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ValueError(f"ZIP archive has too many entries (limit {MAX_ZIP_ENTRIES}).")
    total_bytes = 0
    captures = None
    label = ""
    batch_info = None
    for info in infos:
        if _is_unsafe_zip_member(info):
            raise ValueError(f"ZIP archive contains unsafe member path: {info.filename!r}.")
        entry_bytes = 0
        with zf.open(info, "r") as member:
            while True:
                chunk = member.read(READ_CHUNK_BYTES)
                if not chunk:
                    break
                entry_bytes += len(chunk)
                total_bytes += len(chunk)
                if total_bytes > max_uncompressed_bytes:
                    raise ValueError("ZIP archive exceeds maximum uncompressed size limit.")
                if info.filename == "batch.json" and entry_bytes > MAX_BATCH_JSON_BYTES:
                    raise ValueError("batch.json exceeds maximum allowed size.")
        if info.filename == "batch.json" and batch_info is None:
            batch_info = info
    if batch_info is not None:
        try:
            with zf.open(batch_info, "r") as member:
                raw = member.read(MAX_BATCH_JSON_BYTES + 1)
            if len(raw) <= MAX_BATCH_JSON_BYTES:
                manifest = json.loads(raw.decode("utf-8"))
            else:
                manifest = None
        except (UnicodeDecodeError, ValueError, OSError):
            manifest = None
        if isinstance(manifest, dict):
            summary = manifest.get("summary")
            if isinstance(summary, dict) and type(summary.get("totalCaptures")) is int:
                captures = summary["totalCaptures"]
            if isinstance(manifest.get("batchLabel"), str):
                label = manifest["batchLabel"].strip()
    return {"captures": captures, "label": label}


def validate_zip_file(path, *, max_uncompressed_bytes=None):
    """Verify ZIP structure and CRCs from a file path with strict decompression caps."""
    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        raise ValueError("Empty upload body.")
    cap = (
        int(max_uncompressed_bytes)
        if max_uncompressed_bytes is not None
        else max(DEFAULT_MAX_BYTES * 2, 200 * 1024 * 1024)
    )
    try:
        with zipfile.ZipFile(target, "r") as zf:
            return _validate_zip_stream(zf, max_uncompressed_bytes=cap)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid ZIP archive: {exc}") from exc


def validate_zip_bytes(data, *, max_uncompressed_bytes=None):
    """Verify ZIP structure and CRCs, returning optional batch.json summary metadata."""
    if not data:
        raise ValueError("Empty upload body.")
    cap = (
        int(max_uncompressed_bytes)
        if max_uncompressed_bytes is not None
        else max(len(data) * 4, DEFAULT_MAX_BYTES * 2)
    )
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            return _validate_zip_stream(zf, max_uncompressed_bytes=cap)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid ZIP archive: {exc}") from exc


def _unlink_quietly(path):
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _copy_exclusive(tmp_path, candidate):
    """Atomically create candidate with O_EXCL and copy tmp_path into it (for mounts without hard links)."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(candidate, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as dst, Path(tmp_path).open("rb") as src:
            while chunk := src.read(READ_CHUNK_BYTES):
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
    except BaseException:
        _unlink_quietly(candidate)
        raise
    _unlink_quietly(tmp_path)


def _place_temp_zip_unique(out_dir, filename, tmp_path, lock=None):
    """Atomically move an already-written temp file into out_dir without overwriting."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_zip_filename(filename)
    stem = safe_name[:-4]
    guard = lock if lock is not None else _DEFAULT_SAVE_LOCK
    with guard:
        for index in range(1, _MAX_COLLISION_INDEX + 1):
            candidate_name = f"{stem}.zip" if index == 1 else f"{stem}-{index}.zip"
            candidate = target_dir / candidate_name
            try:
                os.link(tmp_path, candidate)
            except FileExistsError:
                continue
            except OSError:
                # Some NAS mounts (e.g. SMB/FUSE) do not support hard links.
                try:
                    _copy_exclusive(tmp_path, candidate)
                except FileExistsError:
                    continue
                return candidate_name, candidate
            _unlink_quietly(tmp_path)
            return candidate_name, candidate
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        while True:
            fallback_name = f"{stem}-{stamp}-{secrets.token_hex(4)}.zip"
            fallback_path = target_dir / fallback_name
            try:
                _copy_exclusive(tmp_path, fallback_path)
                return fallback_name, fallback_path
            except FileExistsError:
                continue


def save_zip_unique(out_dir, filename, data, lock=None):
    """Write data atomically into out_dir without overwriting any existing file."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = target_dir / f".upload-{secrets.token_hex(8)}.tmp"
    try:
        with tmp_path.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return _place_temp_zip_unique(target_dir, filename, tmp_path, lock=lock)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def parse_allow_origins(values):
    """Normalize repeatable or comma-separated CORS allow-origin settings."""
    if values is None:
        return ("*",)
    items = [values] if isinstance(values, str) else list(values)
    origins = []
    for raw in items:
        for part in str(raw or "").split(","):
            cleaned = part.strip()
            if not cleaned:
                continue
            if cleaned != "*":
                cleaned = cleaned.rstrip("/")
            if cleaned not in origins:
                origins.append(cleaned)
    return tuple(origins)


def resolve_cors_origin(request_origin, allow_origins):
    """Return (header_value_or_None, allowed_bool) for a request Origin header."""
    if "*" in allow_origins:
        return "*", True
    if not request_origin:
        return None, True
    cleaned = str(request_origin).strip().rstrip("/")
    if cleaned in allow_origins:
        return str(request_origin).strip(), True
    return None, False


def extract_bearer_token(header_value):
    """Extract the token from an HTTP Authorization Bearer header."""
    if not header_value:
        return ""
    parts = str(header_value).strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return ""
    return parts[1].strip()


class BatchReceiverServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address, handler_class, *, out_dir, token="", allow_origins=("*",),
                 max_bytes=DEFAULT_MAX_BYTES, log=None):
        host = str(server_address[0] or "").strip("[]")
        if ":" in host:
            self.address_family = socket.AF_INET6
            server_address = (host, int(server_address[1]))
        self.out_dir = Path(out_dir)
        self.token = str(token or "")
        self.allow_origins = parse_allow_origins(allow_origins)
        self.max_bytes = int(max_bytes)
        self.log_fn = log
        self.write_lock = threading.Lock()
        self.upload_slots = threading.BoundedSemaphore(MAX_CONCURRENT_UPLOADS)
        self.conn_slots = threading.BoundedSemaphore(MAX_ACTIVE_CONNECTIONS)
        super().__init__(server_address, handler_class)

    def process_request(self, request, client_address):
        if not self.conn_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.conn_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.conn_slots.release()


def _host_header_hostname(raw_host):
    text = str(raw_host or "").strip()
    if not text:
        return ""
    if text.startswith("["):
        end = text.find("]")
        return text[1:end] if end != -1 else text
    return text.split(":", 1)[0]


class _BatchRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(REQUEST_TIMEOUT_SECONDS)

    def parse_request(self):
        self.connection.settimeout(HEADER_TIMEOUT_SECONDS)
        try:
            return super().parse_request()
        finally:
            try:
                self.connection.settimeout(REQUEST_TIMEOUT_SECONDS)
            except OSError:
                pass

    def log_message(self, format, *args):  # noqa: A002 - BaseHTTPRequestHandler signature
        # Suppress default stderr access logs; upload summaries are logged explicitly.
        return

    def _emit_log(self, message):
        if self.server.log_fn is not None:
            self.server.log_fn(message)

    def _cors_context(self):
        req_origin = self.headers.get("Origin")
        cors_origin, allowed = resolve_cors_origin(req_origin, self.server.allow_origins)
        vary_origin = bool(req_origin) and cors_origin not in (None, "*")
        return cors_origin, vary_origin, allowed

    def _apply_common_headers(self, *, cors_origin=None, vary_origin=False):
        if cors_origin:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
        if vary_origin:
            self.send_header("Vary", "Origin")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _send_json(self, status, payload, *, cors_origin=None, vary_origin=False):
        body = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._apply_common_headers(cors_origin=cors_origin, vary_origin=vary_origin)
        if status >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(self, status, *, cors_origin=None, vary_origin=False, preflight=False):
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Length", "0")
        self._apply_common_headers(cors_origin=cors_origin, vary_origin=vary_origin)
        if preflight:
            self.send_header("Access-Control-Allow-Methods", ALLOWED_METHODS)
            self.send_header("Access-Control-Allow-Headers", ALLOWED_HEADERS)
            self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def _clean_path(self):
        return urllib.parse.urlsplit(self.path).path

    def do_OPTIONS(self):  # noqa: N802
        cors_origin, vary_origin, allowed = self._cors_context()
        if not allowed:
            self._send_json(403, {"ok": False, "error": "Origin not allowed."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        self._send_empty(204, cors_origin=cors_origin, vary_origin=vary_origin, preflight=True)

    def do_GET(self):  # noqa: N802
        cors_origin, vary_origin, allowed = self._cors_context()
        if not allowed:
            self._send_json(403, {"ok": False, "error": "Origin not allowed."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        path = self._clean_path()
        if path not in ("/", "/health"):
            self._send_json(404, {"ok": False, "error": "Not found."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        expected_token = self.server.token
        auth_header = self.headers.get("Authorization")
        if expected_token and auth_header is not None:
            presented = extract_bearer_token(auth_header)
            if not _token_matches(presented, expected_token):
                self._send_json(401, {"ok": False, "error": "Invalid upload token."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            authenticated = True
        else:
            authenticated = not bool(expected_token)
        self._send_json(
            200,
            {
                "ok": True,
                "app": "decklab-batch-receiver",
                "auth_required": bool(expected_token),
                "authenticated": authenticated,
                "max_bytes": self.server.max_bytes,
            },
            cors_origin=cors_origin,
            vary_origin=vary_origin,
        )

    def _check_unauthenticated_guard(self, *, is_upload=False, cors_origin=None, vary_origin=False):
        if self.server.token:
            return True
        if is_loopback_host(self.server.server_address[0]):
            raw_host = self.headers.get("Host")
            if raw_host and not is_loopback_host(_host_header_hostname(raw_host)):
                self._send_json(403, {"ok": False, "error": "Forbidden Host header."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return False
        if is_upload:
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site and fetch_site not in ("same-origin", "none"):
                if "*" not in self.server.allow_origins or fetch_site == "cross-site":
                    req_origin = str(self.headers.get("Origin") or "").strip().rstrip("/")
                    explicit_ok = bool(req_origin) and req_origin in self.server.allow_origins and "*" not in self.server.allow_origins
                    if not explicit_ok:
                        self._send_json(403, {"ok": False, "error": "Cross-site upload rejected without authentication."},
                                        cors_origin=cors_origin, vary_origin=vary_origin)
                        return False
        return True

    def _handle_upload(self, *, allow_path_name=False, path_name=""):
        cors_origin, vary_origin, allowed = self._cors_context()
        if not allowed:
            self._send_json(403, {"ok": False, "error": "Origin not allowed."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if not self._check_unauthenticated_guard(is_upload=True, cors_origin=cors_origin, vary_origin=vary_origin):
            return
        expected_token = self.server.token
        if expected_token:
            presented = extract_bearer_token(self.headers.get("Authorization"))
            if not _token_matches(presented, expected_token):
                self._send_json(401, {"ok": False, "error": "Invalid or missing upload token."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype in _SAFELISTED_UPLOAD_TYPES:
            self._send_json(415, {"ok": False, "error": "Unsupported Content-Type; use application/zip."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._send_json(411, {"ok": False, "error": "Content-Length header is required."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if (self.headers.get("Transfer-Encoding") or "").strip():
            self._send_json(400, {"ok": False, "error": "Transfer-Encoding cannot be combined with Content-Length."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        try:
            content_length = int(raw_length.strip())
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Invalid Content-Length header."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if content_length <= 0:
            self._send_json(400, {"ok": False, "error": "Upload body must not be empty."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if content_length > self.server.max_bytes:
            self._send_json(413, {"ok": False, "error": "Upload exceeds maximum allowed size."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if not self.server.upload_slots.acquire(blocking=False):
            self._send_json(503, {"ok": False, "error": "Server busy with concurrent uploads; retry shortly."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        tmp_path = None
        try:
            self.server.out_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(dir=self.server.out_dir, prefix=".upload-", suffix=".tmp")
            tmp_path = Path(tmp_name)
            hasher = hashlib.sha256()
            remaining = content_length
            total_read = 0
            deadline = time.monotonic() + UPLOAD_TOTAL_DEADLINE_SECONDS
            try:
                with os.fdopen(fd, "wb") as stream:
                    while remaining > 0:
                        left = deadline - time.monotonic()
                        if left <= 0:
                            self._send_json(408, {"ok": False, "error": "Upload exceeded time limit."},
                                            cors_origin=cors_origin, vary_origin=vary_origin)
                            return
                        self.connection.settimeout(min(REQUEST_TIMEOUT_SECONDS, max(0.1, left)))
                        chunk = self.rfile.read1(min(READ_CHUNK_BYTES, remaining))
                        if not chunk:
                            break
                        stream.write(chunk)
                        hasher.update(chunk)
                        total_read += len(chunk)
                        remaining -= len(chunk)
                    stream.flush()
                    os.fsync(stream.fileno())
            except TimeoutError:
                self._send_json(408, {"ok": False, "error": "Upload exceeded time limit."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            except OSError:
                self._send_json(400, {"ok": False, "error": "Connection interrupted while reading upload."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            if remaining != 0:
                self._send_json(400, {"ok": False, "error": "Truncated upload body."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            try:
                max_uncompressed = max(self.server.max_bytes * 2, 200 * 1024 * 1024)
                meta = validate_zip_file(tmp_path, max_uncompressed_bytes=max_uncompressed)
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            raw_filename = self.headers.get("X-DeckLab-Filename") or (path_name if allow_path_name else "")
            requested_clean = sanitize_zip_filename(raw_filename)
            try:
                saved_name, _ = _place_temp_zip_unique(
                    self.server.out_dir, requested_clean, tmp_path, lock=self.server.write_lock
                )
            except OSError as exc:
                self._emit_log(f"Upload save error: {exc}")
                self._send_json(500, {"ok": False, "error": "Failed to save upload."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
            digest = hasher.hexdigest()
            captures = meta.get("captures")
            capture_note = f", {captures} captures" if captures is not None else ""
            self._emit_log(f"Saved {saved_name} ({total_read:,} bytes{capture_note})")
            self._send_json(
                201,
                {
                    "ok": True,
                    "filename": requested_clean,
                    "saved_as": saved_name,
                    "bytes": total_read,
                    "sha256": digest,
                    "captures": captures,
                },
                cors_origin=cors_origin,
                vary_origin=vary_origin,
            )
        finally:
            try:
                self.connection.settimeout(REQUEST_TIMEOUT_SECONDS)
            except OSError:
                pass
            if tmp_path is not None and tmp_path.exists():
                _unlink_quietly(tmp_path)
            self.server.upload_slots.release()

    def do_POST(self):  # noqa: N802
        path = self._clean_path()
        if path in ("/", "/upload"):
            self._handle_upload(allow_path_name=False)
            return
        cors_origin, vary_origin, _ = self._cors_context()
        self._send_json(404, {"ok": False, "error": "Not found."},
                        cors_origin=cors_origin, vary_origin=vary_origin)

    def do_PUT(self):  # noqa: N802
        path = self._clean_path()
        if path.startswith("/upload/") and len(path) > len("/upload/"):
            leaf = urllib.parse.unquote(path[len("/upload/"):])
            if "/" not in leaf:
                self._handle_upload(allow_path_name=True, path_name=leaf)
                return
        elif path.startswith("/") and len(path) > 1 and "/" not in path[1:]:
            leaf = urllib.parse.unquote(path[1:])
            self._handle_upload(allow_path_name=True, path_name=leaf)
            return
        cors_origin, vary_origin, _ = self._cors_context()
        self._send_json(404, {"ok": False, "error": "Not found."},
                        cors_origin=cors_origin, vary_origin=vary_origin)


def create_server(out_dir, *, host=DEFAULT_HOST, port=DEFAULT_PORT, token="",
                  allow_origins=("*",), max_bytes=DEFAULT_MAX_BYTES, log=None):
    """Create a configured BatchReceiverServer ready for serve_forever()."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    return BatchReceiverServer(
        (host, int(port)),
        _BatchRequestHandler,
        out_dir=out_dir,
        token=token,
        allow_origins=allow_origins,
        max_bytes=max_bytes,
        log=log,
    )


def _read_token_file(path_str):
    return Path(path_str).read_text(encoding="utf-8").strip()


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out-dir",
        default=os.environ.get("DECKLAB_BATCH_DIR", "./audit-batches"),
        help="Directory where uploaded .zip bundles are saved (env: DECKLAB_BATCH_DIR)",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("DECKLAB_RECEIVER_HOST", DEFAULT_HOST),
        help=f"Bind address (default: {DEFAULT_HOST}; env: DECKLAB_RECEIVER_HOST)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("DECKLAB_RECEIVER_PORT", str(DEFAULT_PORT))),
        help=f"Bind port (default: {DEFAULT_PORT}; env: DECKLAB_RECEIVER_PORT)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("DECKLAB_UPLOAD_TOKEN", ""),
        help="Bearer upload token (env: DECKLAB_UPLOAD_TOKEN)",
    )
    parser.add_argument(
        "--token-file",
        default=os.environ.get("DECKLAB_UPLOAD_TOKEN_FILE", ""),
        help="Read Bearer upload token from file (env: DECKLAB_UPLOAD_TOKEN_FILE)",
    )
    parser.add_argument(
        "--allow-origin",
        action="append",
        default=None,
        help="Allowed CORS origin (repeatable or comma-separated; env: DECKLAB_ALLOW_ORIGIN; default: *)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=int(os.environ.get("DECKLAB_MAX_BYTES", str(DEFAULT_MAX_BYTES))),
        help=f"Maximum upload size in bytes (default: {DEFAULT_MAX_BYTES}; env: DECKLAB_MAX_BYTES)",
    )
    parser.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help="Allow binding a non-loopback address without a Bearer token (unsafe on untrusted networks)",
    )
    parser.add_argument(
        "--generate-token",
        action="store_true",
        help="Print a random URL-safe Bearer token and exit",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    if args.generate_token:
        print(secrets.token_urlsafe(32))
        return 0
    token = args.token.strip()
    if not token and args.token_file:
        try:
            token = _read_token_file(args.token_file)
        except OSError as exc:
            print(f"Could not read --token-file: {exc}", file=sys.stderr)
            return 2
        if not token:
            print("--token-file is empty or whitespace; provide a non-empty upload token.", file=sys.stderr)
            return 2
    if not is_loopback_host(args.host) and not token and not args.allow_unauthenticated:
        print(
            "Refusing to bind non-loopback host without an upload token. "
            "Pass --token / --token-file (or set DECKLAB_UPLOAD_TOKEN), "
            "or explicitly pass --allow-unauthenticated on a trusted private network.",
            file=sys.stderr,
        )
        return 2
    if args.allow_origin is not None:
        allow_raw = args.allow_origin
    elif "DECKLAB_ALLOW_ORIGIN" in os.environ:
        allow_raw = os.environ["DECKLAB_ALLOW_ORIGIN"]
    else:
        allow_raw = None
    allow_origins = parse_allow_origins(allow_raw)
    server = create_server(
        args.out_dir,
        host=args.host,
        port=args.port,
        token=token,
        allow_origins=allow_origins,
        max_bytes=args.max_bytes,
        log=lambda msg: print(msg, flush=True),
    )
    auth_label = "Bearer token required" if token else "no auth"
    if not token and "*" in allow_origins:
        print(
            "WARNING: Running without a Bearer token and with wildcard CORS (*). "
            "Pass --token/--token-file and --allow-origin before exposing via a tunnel or proxy.",
            file=sys.stderr,
            flush=True,
        )
    print(
        f"Deck Lab batch receiver listening on http://{args.host}:{server.server_address[1]} "
        f"(saving to {server.out_dir}, {auth_label}, cors={','.join(allow_origins)})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
