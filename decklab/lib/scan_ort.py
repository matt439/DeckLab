"""ONNX Runtime execution provider selection with optional CUDA and safe CPU fallback."""
import logging
import os
import threading
import weakref

from decklab.lib import config

CUDA_PROVIDER = "CUDAExecutionProvider"
CPU_PROVIDER = "CPUExecutionProvider"
CUDA_MEM_LIMIT = 512 * 1024 * 1024
CUDA_ARENA_EXTEND_STRATEGY = "kSameAsRequested"
SUPPORTED_MODES = frozenset({"auto", "cpu", "cuda"})
CUDA_FALLBACK_WARNING = "CUDAExecutionProvider unavailable; falling back to CPUExecutionProvider"

_warn_lock = threading.Lock()
_cuda_fallback_warned = False
_preload_lock = threading.Lock()
_preloaded_modules = weakref.WeakSet()


def gpu_mode():
    """Return the configured ONNX Runtime mode: 'auto', 'cpu', or 'cuda'."""
    try:
        settings = config.load()
    except (OSError, ValueError):
        return "cpu"
    if not isinstance(settings, dict):
        return "cpu"
    raw = settings.get("scan_gpu", "auto")
    if raw is None:
        return "auto"
    if isinstance(raw, str):
        normalized = raw.strip().lower()
        if normalized in SUPPORTED_MODES:
            return normalized
    return "cpu"


def _try_import_ort():
    try:
        import onnxruntime as ort
    except (ImportError, OSError):
        return None
    return ort


def _available_providers(ort):
    getter = getattr(ort, "get_available_providers", None)
    if not callable(getter):
        return []
    try:
        providers = getter()
    except Exception:  # noqa: BLE001 - backend provider probing varies across ORT builds
        return []
    if not providers:
        return []
    return [str(item) for item in providers]


def _providers_for(mode, available):
    if mode in ("auto", "cuda") and CUDA_PROVIDER in available:
        return [
            (CUDA_PROVIDER, {
                "gpu_mem_limit": CUDA_MEM_LIMIT,
                "arena_extend_strategy": CUDA_ARENA_EXTEND_STRATEGY,
            }),
            CPU_PROVIDER,
        ]
    return [CPU_PROVIDER]


def _preload_cuda_dlls(ort):
    preload = getattr(ort, "preload_dlls", None)
    if not callable(preload):
        return
    with _preload_lock:
        try:
            if ort in _preloaded_modules:
                return
            _preloaded_modules.add(ort)
        except TypeError:
            pass
        try:
            preload(cuda=True, cudnn=True)
        except Exception:  # noqa: BLE001 - optional CUDA/cuDNN preloading must never break CPU fallback
            logging.getLogger(__name__).debug("ONNX Runtime preload_dlls failed; continuing.")


def execution_providers(ort_module=None):
    """Return the ordered ONNX Runtime provider list for the configured scan_gpu mode."""
    ort = _try_import_ort() if ort_module is None else ort_module
    if ort is None:
        return [CPU_PROVIDER]
    mode = gpu_mode()
    if mode in ("auto", "cuda"):
        _preload_cuda_dlls(ort)
    return _providers_for(mode, _available_providers(ort))


def _warn_cuda_fallback_once():
    global _cuda_fallback_warned
    with _warn_lock:
        if _cuda_fallback_warned:
            return
        _cuda_fallback_warned = True
        logging.getLogger(__name__).warning(CUDA_FALLBACK_WARNING)


def create_session(model, options=None, *, ort_module=None):
    """Create an InferenceSession with CUDA if configured and available, else CPU."""
    if ort_module is None:
        import onnxruntime as ort
    else:
        ort = ort_module
    target = os.fspath(model) if isinstance(model, os.PathLike) else model
    mode = gpu_mode()
    if mode in ("auto", "cuda"):
        _preload_cuda_dlls(ort)
    providers = _providers_for(mode, _available_providers(ort))
    uses_cuda = any((item[0] if isinstance(item, tuple) else item) == CUDA_PROVIDER for item in providers)
    if not uses_cuda:
        return ort.InferenceSession(target, sess_options=options, providers=providers)
    try:
        session = ort.InferenceSession(target, sess_options=options, providers=providers)
    except Exception:  # noqa: BLE001 - native CUDA loader errors vary across ORT/driver setups
        _warn_cuda_fallback_once()
        return ort.InferenceSession(target, sess_options=options, providers=[CPU_PROVIDER])
    get_providers = getattr(session, "get_providers", None)
    if callable(get_providers):
        try:
            active = get_providers()
        except Exception:  # noqa: BLE001 - session provider query is best-effort
            active = None
        if active is not None and CUDA_PROVIDER not in active:
            _warn_cuda_fallback_once()
    return session


def provider_status(ort_module=None):
    """Return configured mode, available providers, and active default safely."""
    mode = gpu_mode()
    ort = _try_import_ort() if ort_module is None else ort_module
    if ort is None:
        return {"mode": mode, "available": [], "active_default": None}
    if mode in ("auto", "cuda"):
        _preload_cuda_dlls(ort)
    available = _available_providers(ort)
    providers = _providers_for(mode, available)
    first = providers[0]
    active_default = first[0] if isinstance(first, tuple) else first
    return {"mode": mode, "available": available, "active_default": active_default}
