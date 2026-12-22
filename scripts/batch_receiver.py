"""Lightweight, zero-dependency HTTPS-friendly upload receiver for Deck Lab Scanner Audit Batches.

Receives Audit Batch `.zip` files directly from the Deck Lab Scanner mobile PWA
over CORS `fetch()` (designed to sit behind Cloudflare Tunnel, Tailscale Serve,
or a reverse proxy terminating HTTPS). Verifies ZIP CRC integrity before saving
and never overwrites an existing archive.

Usage:
    python scripts/batch_receiver.py --generate-token
    python scripts/batch_receiver.py --out-dir ./audit-batches --host 127.0.0.1 --port 8787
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
import socketserver
import sys
import threading
import urllib.parse
import zipfile
import zlib


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_MAX_BYTES = 104_857_600  # 100 MiB
READ_CHUNK_BYTES = 65_536
REQUEST_TIMEOUT_SECONDS = 60
ALLOWED_METHODS = "GET, POST, PUT, OPTIONS"
ALLOWED_HEADERS = "Authorization, Content-Type, X-DeckLab-Filename, X-DeckLab-Label"
_MAX_STEM_LEN = 96
_MAX_COLLISION_INDEX = 9999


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
    return f"{cleaned}.zip"


def validate_zip_bytes(data):
    """Verify ZIP structure and CRCs, returning optional batch.json summary metadata."""
    if not data:
        raise ValueError("Empty upload body.")
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise ValueError(f"Corrupt ZIP entry: {bad_member}")
            captures = None
            label = ""
            if "batch.json" in zf.namelist():
                try:
                    manifest = json.loads(zf.read("batch.json").decode("utf-8"))
                except (UnicodeDecodeError, ValueError, OSError):
                    manifest = None
                if isinstance(manifest, dict):
                    summary = manifest.get("summary")
                    if isinstance(summary, dict) and type(summary.get("totalCaptures")) is int:
                        captures = summary["totalCaptures"]
                    if isinstance(manifest.get("batchLabel"), str):
                        label = manifest["batchLabel"].strip()
            return {"captures": captures, "label": label}
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, OSError) as exc:
        raise ValueError(f"Invalid ZIP archive: {exc}") from exc


def save_zip_unique(out_dir, filename, data, lock=None):
    """Write data atomically into out_dir without overwriting any existing file."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_zip_filename(filename)
    stem = safe_name[:-4]
    tmp_path = target_dir / f".upload-{secrets.token_hex(8)}.tmp"
    guard = lock if lock is not None else threading.Lock()
    try:
        with tmp_path.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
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
                    if candidate.exists():
                        continue
                    os.replace(tmp_path, candidate)
                    return candidate_name, candidate
                tmp_path.unlink(missing_ok=True)
                return candidate_name, candidate
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            fallback_name = f"{stem}-{stamp}-{secrets.token_hex(3)}.zip"
            fallback_path = target_dir / fallback_name
            os.replace(tmp_path, fallback_path)
            return fallback_name, fallback_path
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
    return tuple(origins) if origins else ("*",)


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
    allow_reuse_address = True

    def __init__(self, server_address, handler_class, *, out_dir, token="", allow_origins=("*",),
                 max_bytes=DEFAULT_MAX_BYTES, log=None):
        self.out_dir = Path(out_dir)
        self.token = str(token or "")
        self.allow_origins = parse_allow_origins(allow_origins)
        self.max_bytes = int(max_bytes)
        self.log_fn = log
        self.write_lock = threading.Lock()
        super().__init__(server_address, handler_class)


class _BatchRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(REQUEST_TIMEOUT_SECONDS)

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
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(self, status, *, cors_origin=None, vary_origin=False, preflight=False):
        self.send_response(status)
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
            if not presented or not hmac.compare_digest(presented, expected_token):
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

    def _handle_upload(self, *, allow_path_name=False, path_name=""):
        cors_origin, vary_origin, allowed = self._cors_context()
        if not allowed:
            self._send_json(403, {"ok": False, "error": "Origin not allowed."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        expected_token = self.server.token
        if expected_token:
            presented = extract_bearer_token(self.headers.get("Authorization"))
            if not presented or not hmac.compare_digest(presented, expected_token):
                self._send_json(401, {"ok": False, "error": "Invalid or missing upload token."},
                                cors_origin=cors_origin, vary_origin=vary_origin)
                return
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._send_json(411, {"ok": False, "error": "Content-Length header is required."},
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
        chunks = []
        remaining = content_length
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(READ_CHUNK_BYTES, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
        except OSError:
            self._send_json(400, {"ok": False, "error": "Connection interrupted while reading upload."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        if remaining != 0:
            self._send_json(400, {"ok": False, "error": "Truncated upload body."},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        data = b"".join(chunks)
        try:
            meta = validate_zip_bytes(data)
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        raw_filename = self.headers.get("X-DeckLab-Filename") or (path_name if allow_path_name else "")
        requested_clean = sanitize_zip_filename(raw_filename)
        try:
            saved_name, _ = save_zip_unique(self.server.out_dir, requested_clean, data, lock=self.server.write_lock)
        except OSError as exc:
            self._send_json(500, {"ok": False, "error": f"Failed to save upload: {exc}"},
                            cors_origin=cors_origin, vary_origin=vary_origin)
            return
        digest = hashlib.sha256(data).hexdigest()
        captures = meta.get("captures")
        capture_note = f", {captures} captures" if captures is not None else ""
        self._emit_log(f"Saved {saved_name} ({len(data):,} bytes{capture_note})")
        self._send_json(
            201,
            {
                "ok": True,
                "filename": requested_clean,
                "saved_as": saved_name,
                "bytes": len(data),
                "sha256": digest,
                "captures": captures,
            },
            cors_origin=cors_origin,
            vary_origin=vary_origin,
        )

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
    if not is_loopback_host(args.host) and not token and not args.allow_unauthenticated:
        print(
            "Refusing to bind non-loopback host without an upload token. "
            "Pass --token / --token-file (or set DECKLAB_UPLOAD_TOKEN), "
            "or explicitly pass --allow-unauthenticated on a trusted private network.",
            file=sys.stderr,
        )
        return 2
    allow_raw = args.allow_origin if args.allow_origin is not None else os.environ.get("DECKLAB_ALLOW_ORIGIN", "*")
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
