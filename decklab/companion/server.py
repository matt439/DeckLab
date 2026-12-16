"""Local HTTP(S) server for the Deck Lab companion app.

Binds ``127.0.0.1`` by default (port 8644 or an auto-selected free port if busy).
When opt-in ``lan_enabled`` is active, binds ``0.0.0.0`` (with optional TLS via
``tls.build_ssl_context`` when ``tls_enabled`` is active and a cert exists).
"""
from __future__ import annotations

import json
import mimetypes
import re
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import DEFAULT_PORT, companion_web_dir, shared_web_dir
from .addons import MAX_SET_ZIP_BYTES, AddonsManager
from .api import CompanionApi
from .forge_runner import ForgeRunner
from .scan_service import ScanService
from .storage import CompanionStorage
from .tls import build_ssl_context, discover_lan_ip

_SYM_RE = re.compile(r"^/sym/([A-Z0-9]{1,12}\.svg)$")
_SYM_CODE_RE = re.compile(r"^[A-Z0-9]{1,12}$")
_SYMBOLOGY_URL = "https://api.scryfall.com/symbology"
_SVG_PREFIX = "https://svgs.scryfall.io/card-symbols/"
_MAX_SVG_BYTES = 64 * 1024
_SYM_FETCH_TIMEOUT = 15
_SYM_NETWORK_PAUSE = 300
_SYM_RELIST_AFTER = 7 * 24 * 60 * 60
_DEFAULT_MAX_BODY = 16 * 1024 * 1024
_SET_MODEL_MAX_BODY = MAX_SET_ZIP_BYTES + 2 * 1024 * 1024


class _BodyError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class _SymbolCache:
    """Thread-safe per-data-dir Scryfall SVG symbol cache (zero decklab.lib.api coupling)."""

    def __init__(self, sym_dir: Path):
        self.sym_dir = sym_dir
        self._lock = threading.Lock()
        self._codes: dict[str, str] | None = None
        self._asked_at: float | None = None
        self._failed_at: float | None = None

    @staticmethod
    def _code_of(svg_uri: Any) -> str | None:
        if not isinstance(svg_uri, str) or not svg_uri.startswith(_SVG_PREFIX):
            return None
        name = svg_uri[len(_SVG_PREFIX):].split("?")[0]
        if not name.endswith(".svg") or not _SYM_CODE_RE.fullmatch(name[:-4]):
            return None
        return name[:-4]

    @staticmethod
    def _looks_like_svg(data: bytes) -> bool:
        head = data[:512].lstrip().lower()
        return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:2048].lower())

    def _read_list(self) -> dict[str, str] | None:
        try:
            saved = json.loads((self.sym_dir / "symbology.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        out: dict[str, str] = {}
        for item in saved.get("data", []) if isinstance(saved, dict) else []:
            code = self._code_of(item.get("svg_uri") if isinstance(item, dict) else None)
            if code:
                out[code] = item["svg_uri"].split("?")[0]
        return out

    def _fetch_list(self) -> dict[str, str]:
        from decklab.lib import cards

        self._asked_at = time.monotonic()
        answer = cards._get_json(_SYMBOLOGY_URL, timeout=_SYM_FETCH_TIMEOUT)
        if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
            raise ValueError("Unexpected Scryfall symbology payload")
        kept = [
            {"symbol": s.get("symbol"), "english": s.get("english"), "svg_uri": s.get("svg_uri")}
            for s in answer["data"] if isinstance(s, dict) and self._code_of(s.get("svg_uri"))
        ]
        self.sym_dir.mkdir(parents=True, exist_ok=True)
        path = self.sym_dir / "symbology.json"
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps({"data": kept}), encoding="utf-8")
        tmp.replace(path)
        return self._read_list() or {}

    def get(self, name: str) -> bytes | None:
        if not name.endswith(".svg") or not _SYM_CODE_RE.fullmatch(name[:-4]):
            return None
        code = name[:-4]
        path = self.sym_dir / f"{code}.svg"
        if path.is_file():
            return path.read_bytes()
        with self._lock:
            if path.is_file():
                return path.read_bytes()
            if self._failed_at is not None and time.monotonic() - self._failed_at < _SYM_NETWORK_PAUSE:
                return None
            try:
                from decklab.lib import cards

                if self._codes is None:
                    self._codes = self._read_list()
                if self._codes is None:
                    self._codes = self._fetch_list()
                elif code not in self._codes and (
                    self._asked_at is None or time.monotonic() - self._asked_at > _SYM_RELIST_AFTER
                ):
                    self._codes = self._fetch_list()
                url = self._codes.get(code)
                if not url:
                    return None
                self.sym_dir.mkdir(parents=True, exist_ok=True)
                cards._download(url, path, accept="image/svg+xml", timeout=_SYM_FETCH_TIMEOUT, max_bytes=_MAX_SVG_BYTES)
                data = path.read_bytes()
                if len(data) > _MAX_SVG_BYTES or not self._looks_like_svg(data):
                    path.unlink(missing_ok=True)
                    return None
                return data
            except Exception:  # noqa: BLE001 - UI falls back to CSS mana pips offline
                self._failed_at = time.monotonic()
                return None

_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
}

_SHARED_ALLOWED = {
    "tokens.css",
    "base.css",
    "components.css",
    "symbols.js",
}


def _safe_child(root: Path, rel: str) -> Path | None:
    try:
        resolved_root = root.resolve()
        candidate = (resolved_root / rel.lstrip("/")).resolve()
        if not candidate.is_relative_to(resolved_root) or not candidate.is_file():
            return None
        return candidate
    except (OSError, ValueError):
        return None


def _pick_port(host: str, preferred: int, *, strict: bool = False) -> int:
    if preferred == 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((host, 0))
            return int(s.getsockname()[1])
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, preferred))
            return preferred
        except OSError:
            if strict:
                raise
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


class _ReuseThreadingServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class CompanionServer:
    """Manages the Deck Lab companion ThreadingHTTPServer and asset/API routing."""

    def __init__(
        self,
        *,
        data_dir: str | Path | None = None,
        host: str | None = None,
        port: int = DEFAULT_PORT,
        strict_port: bool = False,
        lan_override: bool | None = None,
    ):
        self.storage = CompanionStorage(data_dir)
        self.addons = AddonsManager(self.storage)
        self.forge = ForgeRunner(self.storage, self.addons)
        self.scanner = ScanService(self.storage, self.addons)
        self._explicit_host = host
        self._preferred_port = int(port)
        self._strict_port = strict_port
        self._lan_override = lan_override
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._bind_lock = threading.Lock()
        self.host = "127.0.0.1"
        self.port = int(port)
        self.scheme = "http"
        self.api = CompanionApi(
            self.storage,
            self.addons,
            self.forge,
            self.scanner,
            server_info=self.server_info,
            on_network_change=self._schedule_rebind,
        )

    def server_info(self) -> dict[str, Any]:
        return {"host": self.host, "port": self.port, "scheme": self.scheme}

    @property
    def local_url(self) -> str:
        return f"{self.scheme}://127.0.0.1:{self.port}"

    @property
    def lan_url(self) -> str:
        return f"{self.scheme}://{discover_lan_ip()}:{self.port}"

    def _desired_bind(self) -> tuple[str, bool]:
        settings = self.storage.get_settings()
        lan = self._lan_override if self._lan_override is not None else bool(settings.get("lan_enabled"))
        host = self._explicit_host if self._explicit_host is not None else ("0.0.0.0" if lan else "127.0.0.1")
        tls_on = bool(settings.get("tls_enabled"))
        return host, tls_on

    def _make_handler(self):
        comp_root = companion_web_dir()
        shared_root = shared_web_dir()
        api = self.api
        sym_cache = _SymbolCache(self.storage.data_dir / "symbols")

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, status: int, headers: dict[str, str], payload: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)

            def _serve_file(self, path: Path | None) -> bool:
                if path is None:
                    return False
                mime = _MIME_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
                cache = "public, max-age=86400" if path.suffix.lower() in (".woff2", ".png", ".ico") else "no-cache"
                self._send(200, {"Content-Type": mime, "Cache-Control": cache}, path.read_bytes())
                return True

            def _serve_symbol(self, name: str) -> None:
                data = sym_cache.get(name)
                if data is not None:
                    self._send(200, {"Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=604800"}, data)
                else:
                    self._send(404, {"Content-Type": "text/plain; charset=utf-8"}, b"Symbol unavailable offline")

            def _read_body(self, route: str) -> bytes:
                raw_len = self.headers.get("Content-Length")
                if raw_len is None or not raw_len.strip():
                    return b""
                try:
                    length = int(raw_len.strip())
                except ValueError:
                    raise _BodyError(400, "Invalid Content-Length header.") from None
                if length < 0:
                    raise _BodyError(400, "Invalid Content-Length header.")
                limit = _SET_MODEL_MAX_BODY if route == "/api/addons/set-model" else _DEFAULT_MAX_BODY
                if length > limit:
                    self.close_connection = True
                    raise _BodyError(413, "Request payload exceeds the maximum allowed size.")
                if length == 0:
                    return b""
                return self.rfile.read(length)

            def _handle_all(self, method: str) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                route = parsed.path or "/"
                query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

                if route.startswith("/api/"):
                    try:
                        raw = self._read_body(route) if method in ("POST", "PATCH", "PUT") else b""
                    except _BodyError as exc:
                        self._send(
                            exc.status,
                            {"Content-Type": "application/json; charset=utf-8"},
                            json.dumps({"ok": False, "error": exc.message}).encode("utf-8"),
                        )
                        return
                    client_ip = str(self.client_address[0]) if self.client_address else ""
                    status, headers, payload = api.handle(
                        method,
                        route,
                        query,
                        body=raw,
                        content_type=self.headers.get("Content-Type") or "",
                        client_ip=client_ip,
                    )
                    self._send(status, headers, payload)
                    return

                if method not in ("GET", "HEAD"):
                    self._send(405, {"Content-Type": "application/json"}, json.dumps({"ok": False, "error": "Method not allowed"}).encode())
                    return

                if m := _SYM_RE.match(route):
                    self._serve_symbol(m.group(1))
                    return

                if route in ("/", "/index.html"):
                    if self._serve_file(_safe_child(comp_root, "index.html")):
                        return

                if route.startswith("/shared/fonts/"):
                    if self._serve_file(_safe_child(shared_root / "fonts", route.removeprefix("/shared/fonts/"))):
                        return
                elif route.startswith("/fonts/"):
                    if self._serve_file(_safe_child(shared_root / "fonts", route.removeprefix("/fonts/"))):
                        return
                elif route.startswith("/shared/icons/"):
                    if self._serve_file(_safe_child(shared_root / "icons", route.removeprefix("/shared/icons/"))):
                        return
                elif route.startswith("/icons/"):
                    if self._serve_file(_safe_child(shared_root / "icons", route.removeprefix("/icons/"))):
                        return
                elif route.startswith("/shared/"):
                    rel = route.removeprefix("/shared/")
                    if rel in _SHARED_ALLOWED and self._serve_file(_safe_child(shared_root, rel)):
                        return
                else:
                    if self._serve_file(_safe_child(comp_root, route)):
                        return

                self._send(404, {"Content-Type": "text/plain; charset=utf-8"}, b"Not found")

            def do_GET(self) -> None:  # noqa: N802
                self._handle_all("GET")

            def do_HEAD(self) -> None:  # noqa: N802
                self._handle_all("HEAD")

            def do_POST(self) -> None:  # noqa: N802
                self._handle_all("POST")

            def do_PATCH(self) -> None:  # noqa: N802
                self._handle_all("PATCH")

            def do_DELETE(self) -> None:  # noqa: N802
                self._handle_all("DELETE")

        return Handler

    def _start_listener(self, host: str, port: int, tls_on: bool, *, strict: bool) -> None:
        chosen_port = _pick_port(host, port, strict=strict)
        httpd = _ReuseThreadingServer((host, chosen_port), self._make_handler())
        scheme = "http"
        if tls_on:
            ctx = build_ssl_context(self.storage.data_dir)
            if ctx is not None:
                httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
                scheme = "https"
        self._httpd = httpd
        self.host = host
        self.port = int(httpd.server_address[1])
        self.scheme = scheme
        self._thread = threading.Thread(target=httpd.serve_forever, name="decklab-companion-http", daemon=True)
        self._thread.start()

    def start(self) -> "CompanionServer":
        with self._bind_lock:
            if self._httpd is not None:
                return self
            host, tls_on = self._desired_bind()
            self._start_listener(host, self._preferred_port, tls_on, strict=self._strict_port)
            return self

    def stop(self) -> None:
        with self._bind_lock:
            httpd = self._httpd
            thread = self._thread
            self._httpd = None
            self._thread = None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)

    def _schedule_rebind(self, _settings: dict[str, Any]) -> None:
        def do_rebind() -> None:
            with self._bind_lock:
                old = self._httpd
                if old is None:
                    return
                host, tls_on = self._desired_bind()
                target_port = self.port
                self._httpd = None
            try:
                old.shutdown()
                old.server_close()
            except Exception:  # noqa: BLE001
                pass
            with self._bind_lock:
                self._start_listener(host, target_port, tls_on, strict=False)

        threading.Timer(0.15, do_rebind).start()
