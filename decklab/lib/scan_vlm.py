"""Local loopback VLM runtime, VRAM guard, lifecycle manager, and rectified composite builder."""
import atexit
import base64
import http.client
import json
import logging
import math
import os
import re
import shutil
import subprocess
import threading
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from decklab.lib import config, scan, scan_printing_match, scan_trace
from decklab.lib.scan_printing_match import MAX_IMAGE

_LOG = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8645"
DEFAULT_IDLE_UNLOAD_S = 90
DEFAULT_MIN_FREE_VRAM_MIB = 4500
DEFAULT_TIMEOUT_S = 8.0
DEFAULT_COLD_START_TIMEOUT_S = 25.0
DEFAULT_CTX_SIZE = 2048
DEFAULT_GPU_LAYERS = 99
DEFAULT_PARALLEL = 1
DEFAULT_FLASH_ATTN = "on"
DEFAULT_REASONING_BUDGET = 0
DEFAULT_MAX_TOKENS = 180
DEFAULT_TEMPERATURE = 0.0

ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
NVIDIA_SMI_TIMEOUT_S = 2.0
HEALTH_POLL_INTERVAL_S = 0.05
STOP_WAIT_S = 3.0
MIN_SIDE = 16
MAX_SIDE = 4000
FOOTER_MIN_SHARPNESS = 12.0
FOOTER_RELATIVE_SHARPNESS = 0.45

# Exact 960x544 JPEG Q95 composite geometry verified on Qwen3-VL-2B/4B by gpu-ops.
COMPOSITE_SIZE = (960, 544)
COMPOSITE_JPEG_QUALITY = 95
HEADER_HEIGHT = 16
BG_COLOR = (18, 18, 22)
HEADER_COLOR = (28, 32, 42)
HEADER_TEXT_COLOR = (220, 224, 232)

# Normalized card coordinates (u0, v0, u1, v1) -> canvas rect (x0, y0, x1, y1) and header (hx, hy, hw).
NORM_FULL = (0.000, 0.000, 1.000, 1.000)
NORM_ART = (0.050, 0.120, 0.950, 0.620)
NORM_TITLE = (0.040, 0.038, 0.940, 0.116)
NORM_TYPE = (0.040, 0.544, 0.940, 0.624)
NORM_FOOTER = (0.018, 0.916, 0.255, 0.988)
NORM_FOOTER_NUM = (0.018, 0.924, 0.255, 0.958)
NORM_FOOTER_SET = (0.018, 0.952, 0.255, 0.988)
NORM_SYM_STAMP = (0.680, 0.440, 0.960, 0.628)

PANEL_RECTS = {
    "card_1": ((0, 16, 200, 296), (0, 0, 200), "CARD_1"),
    "card_2_art": ((0, 316, 200, 544), (0, 300, 200), "CARD_2_ART"),
    "title_1": ((204, 16, 580, 72), (204, 0, 376), "TITLE_1"),
    "title_2": ((584, 16, 960, 72), (584, 0, 376), "TITLE_2"),
    "type": ((204, 92, 696, 144), (204, 76, 492), "TYPE"),
    "footer_1_num": ((204, 164, 696, 244), (204, 148, 492), "COLLECTOR_NUM"),
    "footer_1_set": ((204, 264, 696, 344), (204, 248, 492), "SET_AND_FINISH"),
    "footer_2_num": ((204, 364, 696, 444), (204, 348, 492), "COLLECTOR_NUM_2"),
    "footer_2_set": ((204, 464, 696, 544), (204, 448, 492), "SET_AND_FINISH_2"),
    "sym_stamp": ((700, 92, 960, 312), (700, 76, 260), "SYM_STAMP (2.5x)"),
    "card_2": ((754, 332, 906, 544), (700, 316, 260), "CARD_2"),
}

FINISH_MARKS = frozenset({"dot", "star", "none", "unclear"})
FOIL_VISUALS = frozenset({"foil", "nonfoil", "unclear"})
LEGIBILITIES = frozenset({"clear", "partial", "unreadable"})
COLLECTOR_NUMBER_PATTERN = r"^(|[A-Za-z0-9/-]{1,12})$"
# Reject Line-1 rarity+number leaks ([CURM]0[0-9] and [UR][0-9]{2}) while preserving all 18 real C13-C21 / M10-M21 sets.
SET_CODE_PATTERN = (
    r"^(|[A-Z]{2,5}|[A-Z]{2,4}[0-9]"
    r"|(?:[ABDEFGHIJKLNOPQSTVWXYZ][0-9]{2}|[CM][1-9][0-9])"
    r"|[A-Z]{2}[0-9]{2}|[0-9][A-Z0-9]{2,3})$"
)
LANGUAGE_PATTERN = r"^(|[A-Z]{2,3})$"

# Compact keys keep output ~40 tokens; num precedes set to match Line 1 -> Line 2 top-to-bottom footer reading.
JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mtg", "n", "num", "set", "mk", "lg", "pre", "leg"],
    "properties": {
        "mtg": {"type": "boolean"},
        "n": {"type": "string"},
        "num": {"type": "string", "pattern": COLLECTOR_NUMBER_PATTERN},
        "set": {"type": "string", "pattern": SET_CODE_PATTERN},
        "mk": {"type": "string", "enum": ["dot", "star", "none", "unclear"]},
        "lg": {"type": "string", "pattern": LANGUAGE_PATTERN},
        "pre": {"type": "boolean"},
        "leg": {"type": "string", "enum": ["clear", "partial", "unreadable"]},
    },
}

SYSTEM_PROMPT = (
    "You inspect a composite image of a Magic: The Gathering card capture and output "
    "strict compact JSON only. If the image is an UNRECTIFIED SCENE without a Magic card (e.g. a "
    "table, floor, room, or box) or does not clearly show a Magic card, set "
    "mtg=false and leave card fields empty. Never invent illegible characters."
)

USER_PROMPT = (
    "Read this Magic: The Gathering card inspection sheet and return compact JSON only.\n"
    "Panels:\n"
    "- Top-left / bottom-right: full card 1 and full card 2 (plus mid-left art crop).\n"
    "- Top-middle: TITLE_1 and TITLE_2, with TYPE line below.\n"
    "- Bottom-middle (5x magnified collector footer, split by line):\n"
    "  COLLECTOR_NUM (and COLLECTOR_NUM_2): Line 1 ONLY - optional 1-letter rarity (C, U, R, or M) + collector number.\n"
    "  SET_AND_FINISH (and SET_AND_FINISH_2): Line 2 ONLY - 3-to-5 letter SET_CODE + tiny separator mark + 2-letter LANGUAGE.\n"
    "- Right: 2.5x SYM_STAMP (expansion symbol + lower-right art corner).\n"
    "Keys & Rules:\n"
    "1. mtg: true if an MTG card appears (even if blurry); false ONLY for non-card scenes (floor, table, blank). When false, set n='', num='', set='', mk='none', lg='', pre=false, leg='unreadable'.\n"
    "2. n: exact card name from the sharper title strip.\n"
    "3. num: ONLY collector number digits/suffix from COLLECTOR_NUM (drop the single C/U/R/M rarity letter and leading zeros; for fraction 'n/total' keep only numerator before '/'). NEVER guess: return '' if smeared/illegible.\n"
    "4. set: ONLY the 3-5 uppercase letters on the left of SET_AND_FINISH BEFORE the mark (NEVER read a rarity+number token from COLLECTOR_NUM!). Return '' if smeared/illegible.\n"
    "5. mk: check ONLY the tiny mark in SET_AND_FINISH strictly between set and language (IGNORE the right-side set expansion symbol in TYPE/SYM_STAMP!). 'dot' = small round dot/dash; 'star' = clear 5-point star; 'none' = pre-2015 without separator; 'unclear' = blurred.\n"
    "6. lg: 2-3 uppercase letters in SET_AND_FINISH AFTER the mark; '' if illegible.\n"
    "7. pre: true ONLY if a metallic gold stamped date/year appears on the lower-right artwork corner in SYM_STAMP.\n"
    "8. leg: 'clear' if set, num, and mk are legible; 'partial' if blurry/incomplete; 'unreadable' if illegible or non-card."
)

_state_lock = threading.RLock()
_infer_lock = threading.Lock()
_proc = None
_proc_key = None
_prefix_warmed_target = None
_last_used = 0.0
_in_flight = 0
_idle_timer = None
_atexit_registered = False
_warned_once = set()
_SET_CODE_RE = re.compile(SET_CODE_PATTERN)
_FENCED_JSON = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?\s*```$", re.DOTALL | re.IGNORECASE)
_LEADING_RARITY = re.compile(r"^[CURMSLPTB]\s+", re.IGNORECASE)
_TRAILING_RARITY = re.compile(r"\s+[CURMSLPTB]$", re.IGNORECASE)
_NUMERATOR = re.compile(r"^([0-9]+[A-Za-z]*)\s*/\s*[0-9]+(?:\s*[CURMSLPTB])?$", re.IGNORECASE)


def _warn_once(key, message, *args):
    with _state_lock:
        if key in _warned_once:
            return
        _warned_once.add(key)
    _LOG.warning(message, *args)


def _clean_path(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    return os.path.expanduser(text) if text else None


def _clean_int(value, default, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    parsed = int(value)
    return parsed if parsed >= minimum else default


def _clean_float(value, default, minimum=0.0, *, strictly_positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    parsed = float(value)
    if not math.isfinite(parsed):
        return default
    if strictly_positive and parsed <= minimum:
        return default
    if not strictly_positive and parsed < minimum:
        return default
    return parsed


def _clean_flash_attn(value):
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, str) and value.strip().lower() in ("on", "off", "auto"):
        return value.strip().lower()
    return DEFAULT_FLASH_ATTN


def settings():
    """Return normalized scan_vlm settings from config.load()."""
    try:
        loaded = config.load()
    except (OSError, ValueError):
        loaded = {}
    raw = loaded.get("scan_vlm") if isinstance(loaded, dict) else None
    if not isinstance(raw, dict):
        raw = {}
    url_raw = raw.get("url")
    url = url_raw.strip() if isinstance(url_raw, str) and url_raw.strip() else DEFAULT_URL
    return {
        "enabled": raw.get("enabled") is True,
        "url": url,
        "binary": _clean_path(raw.get("binary")),
        "model": _clean_path(raw.get("model")),
        "mmproj": _clean_path(raw.get("mmproj")),
        "lib_dir": _clean_path(raw.get("lib_dir")),
        "idle_unload_s": _clean_float(raw.get("idle_unload_s"), DEFAULT_IDLE_UNLOAD_S, 0.0),
        "min_free_vram_mib": _clean_int(raw.get("min_free_vram_mib"), DEFAULT_MIN_FREE_VRAM_MIB, 0),
        "timeout_s": _clean_float(raw.get("timeout_s"), DEFAULT_TIMEOUT_S, 0.0, strictly_positive=True),
        "cold_start_timeout_s": _clean_float(
            raw.get("cold_start_timeout_s"), DEFAULT_COLD_START_TIMEOUT_S, 0.0, strictly_positive=True
        ),
        "ctx_size": _clean_int(raw.get("ctx_size"), DEFAULT_CTX_SIZE, 256),
        "gpu_layers": _clean_int(raw.get("gpu_layers"), DEFAULT_GPU_LAYERS, 0),
        "parallel": _clean_int(raw.get("parallel"), DEFAULT_PARALLEL, 1),
        "flash_attn": _clean_flash_attn(raw.get("flash_attn")),
        "reasoning_budget": _clean_int(raw.get("reasoning_budget"), DEFAULT_REASONING_BUDGET, 0),
    }


def _parse_loopback_url(url):
    """Parse url, returning (host, port, canonical_base_url) only for strict loopback HTTP."""
    if not isinstance(url, str):
        return None
    text = url.strip()
    if not text or any(ch.isspace() for ch in text) or "\\" in text:
        return None
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    if parsed.scheme.lower() != "http":
        return None
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return None
    netloc = parsed.netloc
    if not netloc:
        return None
    if netloc.startswith("["):
        closing = netloc.find("]")
        if closing < 0:
            return None
        rest = netloc[closing + 1 :]
        if rest and (not rest.startswith(":") or len(rest) == 1):
            return None
    elif netloc.count(":") > 1 or netloc.endswith(":"):
        return None
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOOPBACK_HOSTS:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 80
    elif not 1 <= port <= 65535:
        return None
    formatted_host = f"[{host}]" if ":" in host else host
    return host, port, f"http://{formatted_host}:{port}"


def validate_url(url):
    """Return canonical loopback URL or raise ValueError for any non-loopback or unsafe URL."""
    parsed = _parse_loopback_url(url)
    if parsed is None:
        raise ValueError("VLM URL must use http on loopback (127.0.0.1, localhost, or [::1]).")
    return parsed[2]


def enabled():
    """Whether scan_vlm is explicitly enabled in config."""
    return settings()["enabled"]


def _binary_exists(binary):
    if not binary:
        return False
    path = Path(binary)
    if path.is_file():
        return True
    if os.sep not in binary and (os.altsep is None or os.altsep not in binary):
        return shutil.which(binary) is not None
    return False


def _managed_assets_ready(cfg):
    if not _binary_exists(cfg["binary"]) or not cfg["model"]:
        return False
    if not Path(cfg["model"]).is_file():
        return False
    return not (cfg["mmproj"] and not Path(cfg["mmproj"]).is_file())


def _health_ok(host, port, timeout_s=1.0):
    conn = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
        conn.request("GET", "/health")
        resp = conn.getresponse()
        resp.read()
        return 200 <= resp.status < 300
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        if conn is not None:
            conn.close()


def _free_vram_mib():
    """Return free GPU memory in MiB via nvidia-smi, or None if unavailable."""
    kwargs = {"capture_output": True, "text": True, "timeout": NVIDIA_SMI_TIMEOUT_S}
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            check=False,
            **kwargs,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    for line in (proc.stdout or "").splitlines():
        token = line.strip()
        if not token:
            continue
        try:
            return int(float(token))
        except ValueError:
            continue
    return None


def _child_alive_locked():
    return _proc is not None and _proc.poll() is None


def _cancel_timer_locked():
    global _idle_timer
    if _idle_timer is not None:
        _idle_timer.cancel()
        _idle_timer = None


def _idle_watchdog_fire():
    with _state_lock:
        if not _child_alive_locked():
            _cancel_timer_locked()
            return
        if _in_flight > 0:
            return
        idle_s = settings()["idle_unload_s"]
        if idle_s <= 0:
            return
        elapsed = time.monotonic() - _last_used
        if elapsed < idle_s:
            _schedule_idle_unload_locked(idle_s - elapsed)
            return
    unload()


def _schedule_idle_unload_locked(delay_s):
    global _idle_timer
    _cancel_timer_locked()
    if delay_s > 0 and _child_alive_locked() and _in_flight == 0:
        timer = threading.Timer(delay_s, _idle_watchdog_fire)
        timer.daemon = True
        timer.start()
        _idle_timer = timer


def _register_atexit_locked():
    global _atexit_registered
    if not _atexit_registered:
        atexit.register(unload)
        _atexit_registered = True


def unload():
    """Stop any managed llama-server child process cleanly."""
    global _proc, _proc_key, _prefix_warmed_target
    with _state_lock:
        _cancel_timer_locked()
        proc = _proc
        _proc = None
        _proc_key = None
        _prefix_warmed_target = None
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=STOP_WAIT_S)
    except OSError:
        pass
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass


def _build_env(cfg):
    env = os.environ.copy()
    dirs = []
    if cfg["lib_dir"]:
        dirs.append(cfg["lib_dir"])
    if cfg["binary"]:
        parent = Path(cfg["binary"]).parent
        if str(parent) not in ("", "."):
            dirs.append(str(parent))
    if not dirs:
        return env
    var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
    existing = env.get(var, "")
    prefix = os.pathsep.join(dirs)
    env[var] = f"{prefix}{os.pathsep}{existing}" if existing else prefix
    return env


def _build_command(cfg, host, port):
    cmd = [
        cfg["binary"],
        "--host",
        host,
        "--port",
        str(port),
        "-m",
        cfg["model"],
    ]
    if cfg["mmproj"]:
        cmd.extend(["--mmproj", cfg["mmproj"]])
    cmd.extend([
        "-ngl",
        str(cfg["gpu_layers"]),
        "-c",
        str(cfg["ctx_size"]),
        "-np",
        str(cfg["parallel"]),
        "-fa",
        cfg["flash_attn"],
        "--reasoning",
        "off",
        "--reasoning-budget",
        str(cfg["reasoning_budget"]),
        "--no-webui",
    ])
    return cmd


def _config_key(cfg, host, port):
    return (
        cfg["binary"],
        cfg["model"],
        cfg["mmproj"],
        cfg["lib_dir"],
        host,
        port,
        cfg["ctx_size"],
        cfg["gpu_layers"],
        cfg["parallel"],
        cfg["flash_attn"],
        cfg["reasoning_budget"],
    )


def _ensure_server(cfg, host, port):
    """Ensure local loopback server is healthy, spawning managed llama-server if configured."""
    global _proc, _proc_key, _last_used
    managed = bool(cfg["binary"] and cfg["model"])
    key = _config_key(cfg, host, port)

    with _state_lock:
        if _proc is not None:
            if _proc.poll() is not None or _proc_key != key:
                unload()
            elif _health_ok(host, port, timeout_s=1.0):
                _last_used = time.monotonic()
                return True, False
            else:
                unload()

    if not managed:
        if _health_ok(host, port, timeout_s=1.0):
            return True, False
        scan_trace.event("vlm-escalation", outcome="server-unavailable")
        return False, False

    if not _managed_assets_ready(cfg):
        _warn_once("vlm-missing-assets", "scan_vlm binary, model, or mmproj path does not exist.")
        scan_trace.event("vlm-escalation", outcome="missing-assets")
        return False, False

    free_mib = _free_vram_mib()
    if free_mib is not None and free_mib < cfg["min_free_vram_mib"]:
        scan_trace.event("vlm-escalation", outcome="yielded-to-vram", free_mib=free_mib)
        return False, False

    with _state_lock:
        if _child_alive_locked() and _proc_key == key and _health_ok(host, port, timeout_s=1.0):
            _last_used = time.monotonic()
            return True, False
        _register_atexit_locked()
        cmd = _build_command(cfg, host, port)
        env = _build_env(cfg)
        try:
            proc = subprocess.Popen(
                cmd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            _warn_once(("spawn", type(error).__name__), "Could not start llama-server (%s).", type(error).__name__)
            scan_trace.event("vlm-escalation", outcome="spawn-failed")
            return False, False
        _proc = proc
        _proc_key = key
        _last_used = time.monotonic()

    deadline = time.monotonic() + cfg["cold_start_timeout_s"]
    while time.monotonic() < deadline:
        with _state_lock:
            if _proc is not proc or proc.poll() is not None:
                unload()
                scan_trace.event("vlm-escalation", outcome="server-exited")
                return False, True
        remaining = max(0.05, deadline - time.monotonic())
        if _health_ok(host, port, timeout_s=min(1.0, remaining)):
            with _state_lock:
                _last_used = time.monotonic()
                _schedule_idle_unload_locked(cfg["idle_unload_s"])
            return True, True
        time.sleep(min(HEALTH_POLL_INTERVAL_S, max(0.0, deadline - time.monotonic())))

    unload()
    scan_trace.event("vlm-escalation", outcome="cold-start-timeout")
    return False, True


def _prefill_prompt_prefix(host, port, timeout_s):
    """Send a 1-token text-only completion so llama-server caches the static USER_PROMPT KV prefix."""
    body = {
        "model": "local",
        "temperature": DEFAULT_TEMPERATURE,
        "max_tokens": 1,
        "messages": [{"role": "user", "content": [{"type": "text", "text": USER_PROMPT}]}],
    }
    encoded = json.dumps(body).encode("utf-8")
    conn = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
        conn.request("POST", "/v1/chat/completions", body=encoded, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        return resp.status == 200
    except (OSError, http.client.HTTPException, TimeoutError):
        return False
    finally:
        if conn is not None:
            conn.close()


def warm():
    """Idempotently start/warm local llama-server and prefill its LCP prompt prefix; never raises."""
    global _in_flight, _last_used, _prefix_warmed_target
    try:
        cfg = settings()
        if not cfg["enabled"]:
            return False
        parsed = _parse_loopback_url(cfg["url"])
        if parsed is None:
            return False
        host, port, _ = parsed
        with _infer_lock:
            with _state_lock:
                _in_flight += 1
                _cancel_timer_locked()
            try:
                ready, _cold_started = _ensure_server(cfg, host, port)
                if ready:
                    with _state_lock:
                        target = (host, port, id(_proc) if _child_alive_locked() else None, USER_PROMPT)
                        already_warmed = _prefix_warmed_target == target
                    if not already_warmed and _prefill_prompt_prefix(host, port, min(cfg["timeout_s"], 5.0)):
                        with _state_lock:
                            _prefix_warmed_target = target
                    with _state_lock:
                        _last_used = time.monotonic()
                return bool(ready)
            finally:
                with _state_lock:
                    _in_flight -= 1
                    if _in_flight == 0 and _child_alive_locked():
                        _schedule_idle_unload_locked(cfg["idle_unload_s"])
    except Exception:  # noqa: BLE001
        return False


def available():
    """Whether scan_vlm is enabled with a valid loopback URL and reachable server or runnable assets."""
    cfg = settings()
    if not cfg["enabled"]:
        return False
    parsed = _parse_loopback_url(cfg["url"])
    if parsed is None:
        return False
    host, port, _ = parsed
    if _health_ok(host, port, timeout_s=0.5):
        return True
    return _managed_assets_ready(cfg)


def status():
    """Return safe runtime and configuration status without raising."""
    cfg = settings()
    parsed = _parse_loopback_url(cfg["url"])
    managed = bool(cfg["binary"] and cfg["model"])
    with _state_lock:
        pid = _proc.pid if _child_alive_locked() else None
    running = pid is not None or (parsed is not None and _health_ok(parsed[0], parsed[1], timeout_s=0.5))
    error = None
    if cfg["enabled"] and parsed is None:
        error = "non-loopback or invalid URL rejected"
    return {
        "enabled": cfg["enabled"],
        "available": bool(cfg["enabled"] and parsed is not None and (running or _managed_assets_ready(cfg))),
        "url_valid": parsed is not None,
        "url": parsed[2] if parsed is not None else None,
        "running": running,
        "managed": managed,
        "pid": pid,
        "idle_unload_s": cfg["idle_unload_s"],
        "min_free_vram_mib": cfg["min_free_vram_mib"],
        "free_vram_mib": _free_vram_mib() if cfg["enabled"] else None,
        "error": error,
    }


def _decode_bgr(photo):
    """Decode JPEG/PNG bytes into a BGR array if size is within supported bounds."""
    if not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return None
    ext = scan_printing_match.sniff_image(photo)
    if ext not in ("jpg", "png"):
        return None
    header_size = scan_printing_match.image_dimensions(photo, ext)
    if header_size is not None:
        hdr_w, hdr_h = header_size
        if min(hdr_w, hdr_h) < MIN_SIDE or max(hdr_w, hdr_h) > MAX_SIDE:
            return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    if header_size is not None:
        try:
            flags = cv2.IMREAD_COLOR | getattr(cv2, "IMREAD_IGNORE_ORIENTATION", 0)
            bgr = cv2.imdecode(np.frombuffer(photo, np.uint8), flags)
            if bgr is not None and bgr.ndim == 3:
                height, width = bgr.shape[:2]
                if min(width, height) < MIN_SIDE or max(width, height) > MAX_SIDE:
                    return None
                return cv2, np, bgr
        except (ValueError, TypeError, cv2.error):
            pass
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as img:
            width, height = img.size
            if min(width, height) < MIN_SIDE or max(width, height) > MAX_SIDE:
                return None
            with img.convert("RGB") as rgb:
                return cv2, np, cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv2.error):
        return None


def _norm_transform(cv2, np, corners, size):
    """Return perspective transform from pixel space to normalized [0,1]x[0,1] upright card space."""
    if corners is None:
        return None
    quad = scan_printing_match.source_quad(cv2, np, corners, size)
    if quad is None:
        return None
    norm_rect = np.float32([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    return cv2.getPerspectiveTransform(quad, norm_rect)


def _warp_panel(cv2, np, bgr, photo_to_norm, norm_box, output_size):
    u0, v0, u1, v1 = norm_box
    out_w, out_h = output_size
    sx = out_w / (u1 - u0)
    sy = out_h / (v1 - v0)
    offset = np.float64([[sx, 0.0, -u0 * sx], [0.0, sy, -v0 * sy], [0.0, 0.0, 1.0]])
    return cv2.warpPerspective(
        bgr,
        offset @ photo_to_norm,
        (out_w, out_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _sharpness(cv2, panel, *, glyph_band=False):
    if glyph_band:
        height = panel.shape[0]
        y0, y1 = int(height * 0.30), int(height * 0.95)
        if y1 > y0:
            panel = panel[y0:y1, :]
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_32F).var())


def _draw_header(cv2, canvas, hx, hy, hw, label):
    cv2.rectangle(canvas, (hx, hy), (hx + hw - 1, hy + HEADER_HEIGHT - 1), HEADER_COLOR, -1)
    cv2.putText(
        canvas,
        label,
        (hx + 4, hy + 12),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.38,
        HEADER_TEXT_COLOR,
        1,
        cv2.LINE_AA,
    )


def _place_panel(cv2, canvas, key, patch=None, *, label=None):
    (x0, y0, x1, y1), (hx, hy, hw), default_label = PANEL_RECTS[key]
    _draw_header(cv2, canvas, hx, hy, hw, label or default_label)
    if patch is not None:
        canvas[y0:y1, x0:x1] = patch


def _center_fit(cv2, canvas, bgr, rect):
    x0, y0, x1, y1 = rect
    box_w, box_h = x1 - x0, y1 - y0
    src_h, src_w = bgr.shape[:2]
    scale = min(box_w / src_w, box_h / src_h)
    dst_w = max(1, min(box_w, round(src_w * scale)))
    dst_h = max(1, min(box_h, round(src_h * scale)))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(bgr, (dst_w, dst_h), interpolation=interp)
    ox = x0 + (box_w - dst_w) // 2
    oy = y0 + (box_h - dst_h) // 2
    canvas[oy : oy + dst_h, ox : ox + dst_w] = resized


def _unrectified_composite(cv2, np, primary_bgr, alternate_bgr):
    width, height = COMPOSITE_SIZE
    canvas = np.full((height, width, 3), BG_COLOR, dtype=np.uint8)
    _draw_header(cv2, canvas, 0, 0, width, "UNRECTIFIED SCENE (no card outline)")
    if alternate_bgr is not None:
        _center_fit(cv2, canvas, primary_bgr, (0, HEADER_HEIGHT, width // 2 - 2, height))
        _center_fit(cv2, canvas, alternate_bgr, (width // 2 + 2, HEADER_HEIGHT, width, height))
    else:
        _center_fit(cv2, canvas, primary_bgr, (0, HEADER_HEIGHT, width, height))
    return canvas


def build_composite(
    primary_photo,
    primary_corners=None,
    alternate_photo=None,
    alternate_corners=None,
    *,
    decoded=None,
):
    """Build a 960x544 JPEG Q95 multi-panel composite (or unrectified scene fallback when corners are absent)."""
    decoded_pri = decoded[0] if decoded is not None and decoded[0] is not None else _decode_bgr(primary_photo)
    if decoded_pri is None:
        return None
    cv2, np, pri_bgr = decoded_pri
    pri_m = _norm_transform(cv2, np, primary_corners, (pri_bgr.shape[1], pri_bgr.shape[0]))

    alt_bgr = None
    alt_m = None
    if alternate_photo is not None and alternate_photo != primary_photo:
        decoded_alt = decoded[1] if decoded is not None and decoded[1] is not None else _decode_bgr(alternate_photo)
        if decoded_alt is not None:
            _, _, alt_bgr = decoded_alt
            alt_m = _norm_transform(cv2, np, alternate_corners, (alt_bgr.shape[1], alt_bgr.shape[0]))

    # Promote a valid alternate frame if primary lost corners while alternate was rectified.
    if pri_m is None and alt_m is not None:
        pri_bgr, alt_bgr = alt_bgr, pri_bgr
        pri_m, alt_m = alt_m, None

    if pri_m is None:
        canvas = _unrectified_composite(cv2, np, pri_bgr, alt_bgr)
        ok, encoded = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, COMPOSITE_JPEG_QUALITY])
        return bytes(encoded) if ok else None

    width, height = COMPOSITE_SIZE
    canvas = np.full((height, width, 3), BG_COLOR, dtype=np.uint8)

    def warp(src_bgr, matrix, norm_box, rect):
        x0, y0, x1, y1 = rect
        return _warp_panel(cv2, np, src_bgr, matrix, norm_box, (x1 - x0, y1 - y0))

    _place_panel(cv2, canvas, "card_1", warp(pri_bgr, pri_m, NORM_FULL, PANEL_RECTS["card_1"][0]))
    _place_panel(cv2, canvas, "title_1", warp(pri_bgr, pri_m, NORM_TITLE, PANEL_RECTS["title_1"][0]))

    type_panel = warp(pri_bgr, pri_m, NORM_TYPE, PANEL_RECTS["type"][0])
    sym_panel = warp(pri_bgr, pri_m, NORM_SYM_STAMP, PANEL_RECTS["sym_stamp"][0])

    if alt_m is not None and alt_bgr is not None:
        _place_panel(cv2, canvas, "card_2_art", warp(alt_bgr, alt_m, NORM_ART, PANEL_RECTS["card_2_art"][0]))
        _place_panel(cv2, canvas, "title_2", warp(alt_bgr, alt_m, NORM_TITLE, PANEL_RECTS["title_2"][0]))
        pri_footer = _warp_panel(cv2, np, pri_bgr, pri_m, NORM_FOOTER, (492, 176))
        alt_footer = _warp_panel(cv2, np, alt_bgr, alt_m, NORM_FOOTER, (492, 176))
        pri_footer_sharp = _sharpness(cv2, pri_footer, glyph_band=True)
        alt_footer_sharp = _sharpness(cv2, alt_footer, glyph_band=True)
        if alt_footer_sharp > pri_footer_sharp:
            f1_src, f1_sharp = (alt_bgr, alt_m), alt_footer_sharp
            f2_src, f2_sharp = (pri_bgr, pri_m), pri_footer_sharp
        else:
            f1_src, f1_sharp = (pri_bgr, pri_m), pri_footer_sharp
            f2_src, f2_sharp = (alt_bgr, alt_m), alt_footer_sharp
        _place_panel(cv2, canvas, "footer_1_num", warp(*f1_src, NORM_FOOTER_NUM, PANEL_RECTS["footer_1_num"][0]))
        _place_panel(cv2, canvas, "footer_1_set", warp(*f1_src, NORM_FOOTER_SET, PANEL_RECTS["footer_1_set"][0]))
        if f2_sharp < FOOTER_RELATIVE_SHARPNESS * f1_sharp or f2_sharp < FOOTER_MIN_SHARPNESS:
            for key in ("footer_2_num", "footer_2_set"):
                _place_panel(cv2, canvas, key, None, label=f"{PANEL_RECTS[key][2]} (omitted: blurry)")
        else:
            _place_panel(cv2, canvas, "footer_2_num", warp(*f2_src, NORM_FOOTER_NUM, PANEL_RECTS["footer_2_num"][0]))
            _place_panel(cv2, canvas, "footer_2_set", warp(*f2_src, NORM_FOOTER_SET, PANEL_RECTS["footer_2_set"][0]))
        _place_panel(cv2, canvas, "card_2", warp(alt_bgr, alt_m, NORM_FULL, PANEL_RECTS["card_2"][0]))
        alt_type = warp(alt_bgr, alt_m, NORM_TYPE, PANEL_RECTS["type"][0])
        if _sharpness(cv2, alt_type) > _sharpness(cv2, type_panel):
            type_panel = alt_type
        alt_sym = warp(alt_bgr, alt_m, NORM_SYM_STAMP, PANEL_RECTS["sym_stamp"][0])
        if _sharpness(cv2, alt_sym) > _sharpness(cv2, sym_panel):
            sym_panel = alt_sym
    else:
        _place_panel(cv2, canvas, "footer_1_num", warp(pri_bgr, pri_m, NORM_FOOTER_NUM, PANEL_RECTS["footer_1_num"][0]))
        _place_panel(cv2, canvas, "footer_1_set", warp(pri_bgr, pri_m, NORM_FOOTER_SET, PANEL_RECTS["footer_1_set"][0]))
        for key in ("card_2_art", "title_2", "footer_2_num", "footer_2_set", "card_2"):
            _place_panel(cv2, canvas, key, None, label=f"{PANEL_RECTS[key][2]} (none)")

    _place_panel(cv2, canvas, "type", type_panel)
    _place_panel(cv2, canvas, "sym_stamp", sym_panel)

    ok, encoded = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, COMPOSITE_JPEG_QUALITY])
    return bytes(encoded) if ok else None


def _normalize_text(value):
    if value is None or not isinstance(value, str):
        return None
    text = " ".join(value.split()).strip()
    return text or None


def _normalize_set_code(value):
    text = _normalize_text(value)
    if not text:
        return None
    cleaned = re.sub(r"[^a-z0-9]", "", text.lower())
    if not (2 <= len(cleaned) <= 6) or not _SET_CODE_RE.fullmatch(cleaned.upper()):
        return None
    return cleaned


def _normalize_collector_number(value):
    text = _normalize_text(value)
    if not text:
        return None
    text = _LEADING_RARITY.sub("", text)
    text = _TRAILING_RARITY.sub("", text)
    match = _NUMERATOR.match(text)
    if match:
        text = match.group(1)
    text = re.sub(r"^0+(?=\d)", "", text)
    if text and text[0].isdigit():
        text = text.lower()
    return text or None


def _normalize_language(value):
    text = _normalize_text(value)
    if not text:
        return None
    upper = text.upper()
    if upper in scan.LANGUAGES:
        return scan.LANGUAGES[upper]
    lower = text.lower()
    if lower in scan.LANGUAGES.values():
        return lower
    return None


def _pick(payload, compact_key, legacy_key, default=None):
    return payload[compact_key] if compact_key in payload else payload.get(legacy_key, default)


def _parse_model_json(content):
    if not isinstance(content, str):
        return None
    text = content.strip()
    fenced = _FENCED_JSON.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        payload = json.loads(text)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    is_mtg = _pick(payload, "mtg", "is_mtg_card")
    if not isinstance(is_mtg, bool):
        return None
    if not is_mtg:
        return {
            "is_mtg_card": False,
            "name": None,
            "set_code": None,
            "collector_number": None,
            "language": None,
            "finish_mark": "none",
            "foil_visual": "unclear",
            "prerelease_date_stamp": False,
            "copyright_year": None,
            "legibility": "unreadable",
        }
    finish_mark = _pick(payload, "mk", "finish_mark")
    foil_visual = payload["foil_visual"] if "foil_visual" in payload else "unclear"
    prerelease = _pick(payload, "pre", "prerelease_date_stamp")
    legibility = _pick(payload, "leg", "legibility")
    if (
        finish_mark not in FINISH_MARKS
        or foil_visual not in FOIL_VISUALS
        or not isinstance(prerelease, bool)
        or legibility not in LEGIBILITIES
    ):
        return None
    return {
        "is_mtg_card": True,
        "name": _normalize_text(_pick(payload, "n", "name")),
        "set_code": _normalize_set_code(_pick(payload, "set", "set_code")),
        "collector_number": _normalize_collector_number(_pick(payload, "num", "collector_number")),
        "language": _normalize_language(_pick(payload, "lg", "language")),
        "finish_mark": finish_mark,
        "foil_visual": foil_visual,
        "prerelease_date_stamp": prerelease,
        "copyright_year": _normalize_text(payload.get("copyright_year")),
        "legibility": legibility,
    }


def _image_mime(image_bytes):
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "image/jpeg"


def _post_chat_completion(host, port, timeout_s, image_bytes):
    b64 = base64.b64encode(image_bytes).decode("ascii")
    mime = _image_mime(image_bytes)
    body = {
        "model": "local",
        "temperature": DEFAULT_TEMPERATURE,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "mtg_card_read", "strict": True, "schema": JSON_SCHEMA},
        },
        "messages": [
            {
                "role": "user",
                # Keep static prompt text before image_url so llama-server LCP prefix caching applies.
                "content": [
                    {"type": "text", "text": USER_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            },
        ],
    }
    encoded = json.dumps(body).encode("utf-8")
    conn = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
        conn.request("POST", "/v1/chat/completions", body=encoded, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, raw
    finally:
        if conn is not None:
            conn.close()


def read_card(
    primary_photo,
    primary_corners=None,
    alternate_photo=None,
    alternate_corners=None,
    *,
    composite=None,
    decoded=None,
):
    """Run local VLM structured card reading on a rectified composite, returning parsed dict or None."""
    cfg = settings()
    if not cfg["enabled"]:
        return None
    parsed = _parse_loopback_url(cfg["url"])
    if parsed is None:
        _warn_once("vlm-invalid-url", "Refusing non-loopback or invalid scan_vlm URL.")
        scan_trace.event("vlm-escalation", outcome="invalid-url")
        return None
    host, port, _ = parsed

    if isinstance(composite, bytes) and composite:
        image_bytes = composite
    elif decoded is not None:
        image_bytes = build_composite(primary_photo, primary_corners, alternate_photo, alternate_corners, decoded=decoded)
    else:
        image_bytes = build_composite(primary_photo, primary_corners, alternate_photo, alternate_corners)
    if not image_bytes:
        scan_trace.event("vlm-escalation", outcome="composite-failed")
        return None

    started = time.monotonic()
    with _infer_lock:
        with _state_lock:
            global _in_flight
            _in_flight += 1
            _cancel_timer_locked()
        try:
            ready, cold_started = _ensure_server(cfg, host, port)
            if not ready:
                return None
            try:
                http_status, raw = _post_chat_completion(host, port, cfg["timeout_s"], image_bytes)
            except (OSError, http.client.HTTPException, TimeoutError) as error:
                scan_trace.event(
                    "vlm-escalation",
                    outcome="request-error",
                    error=type(error).__name__,
                    cold_started=cold_started,
                )
                return None
            with _state_lock:
                global _last_used
                _last_used = time.monotonic()
        finally:
            with _state_lock:
                _in_flight -= 1
                if _in_flight == 0 and _child_alive_locked():
                    _schedule_idle_unload_locked(cfg["idle_unload_s"])

    if http_status != 200:
        scan_trace.event("vlm-escalation", outcome="http-error", status=http_status)
        return None
    try:
        envelope = json.loads(raw.decode("utf-8"))
        content = envelope["choices"][0]["message"]["content"]
    except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
        scan_trace.event("vlm-escalation", outcome="invalid-envelope")
        return None

    result = _parse_model_json(content)
    if result is None:
        scan_trace.event("vlm-escalation", outcome="invalid-schema")
        return None

    latency_ms = round((time.monotonic() - started) * 1000)
    if not result["is_mtg_card"]:
        scan_trace.event("vlm-escalation", outcome="not-mtg-card", latency_ms=latency_ms)
        return result

    scan_trace.event(
        "vlm-escalation",
        outcome="parsed",
        latency_ms=latency_ms,
        cold_started=cold_started,
        legibility=result["legibility"],
        finish_mark=result["finish_mark"],
        prerelease_date_stamp=result["prerelease_date_stamp"],
    )
    return result
