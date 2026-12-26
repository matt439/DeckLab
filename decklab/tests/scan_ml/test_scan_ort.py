"""Tests for ONNX Runtime GPU/CPU provider selection and safe CPU fallback."""
import hashlib
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decklab.lib.scan import (
    models as scan_model,
    ort as scan_ort,
    set_model as scan_set_model,
)
from decklab.lib.scan.eval import (
    field_reader as scan_field_reader,
    visual as scan_visual,
)


class _FakeSessionOptions:
    def __init__(self):
        self.intra_op_num_threads = None
        self.inter_op_num_threads = None
        self.log_severity_level = None
        self.entries = {}

    def add_session_config_entry(self, key, value):
        self.entries[key] = value


class ScanOrtTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(scan_ort, "_cuda_fallback_warned", False))
        self.config_load = self.enterContext(mock.patch.object(scan_ort.config, "load", return_value={}))

    def _fake_ort(self, available, side_effect=None, session_factory=None):
        calls = []

        def inference_session(model, sess_options=None, providers=None):
            calls.append((model, sess_options, providers))
            if side_effect is not None:
                action = side_effect(model, sess_options, providers)
                if isinstance(action, Exception):
                    raise action
                return action
            if session_factory is not None:
                return session_factory(model, sess_options, providers)
            return SimpleNamespace(model=model, options=sess_options, providers=providers)

        ort = SimpleNamespace(
            SessionOptions=_FakeSessionOptions,
            InferenceSession=inference_session,
            get_available_providers=lambda: list(available),
        )
        return ort, calls

    def test_cpu_mode_forces_cpu_even_when_cuda_is_available(self):
        for raw_mode in ("cpu", "CPU", " cpu "):
            with self.subTest(raw_mode=raw_mode):
                self.config_load.return_value = {"scan_gpu": raw_mode}
                ort, calls = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
                options = _FakeSessionOptions()
                session = scan_ort.create_session("model.onnx", options, ort_module=ort)
                self.assertEqual(session.providers, ["CPUExecutionProvider"])
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][2], ["CPUExecutionProvider"])

    def test_auto_and_cuda_modes_configure_cuda_memory_and_arena_options(self):
        expected = [
            ("CUDAExecutionProvider", {
                "gpu_mem_limit": 512 * 1024 * 1024,
                "arena_extend_strategy": "kSameAsRequested",
            }),
            "CPUExecutionProvider",
        ]
        for settings in ({}, {"scan_gpu": None}, {"scan_gpu": "auto"}, {"scan_gpu": "cuda"}, {"scan_gpu": " CUDA "}):
            with self.subTest(settings=settings):
                self.config_load.return_value = settings
                ort, calls = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
                session = scan_ort.create_session("model.onnx", _FakeSessionOptions(), ort_module=ort)
                self.assertEqual(session.providers, expected)
                self.assertEqual(len(calls), 1)

    def test_cuda_init_exception_logs_once_and_falls_back_to_cpu_keeping_options(self):
        self.config_load.return_value = {"scan_gpu": "cuda"}
        options = _FakeSessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")

        def fail_cuda(model, sess_options, providers):
            if any(isinstance(p, tuple) and p[0] == "CUDAExecutionProvider" for p in providers):
                raise RuntimeError("cuda driver unavailable")
            return SimpleNamespace(model=model, options=sess_options, providers=providers)

        ort, calls = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"], side_effect=fail_cuda)
        with self.assertLogs(scan_ort.__name__, "WARNING") as captured:
            first = scan_ort.create_session("first.onnx", options, ort_module=ort)
            second = scan_ort.create_session("second.onnx", options, ort_module=ort)
        self.assertEqual(captured.output, [
            f"WARNING:{scan_ort.__name__}:CUDAExecutionProvider unavailable; falling back to CPUExecutionProvider"
        ])
        self.assertEqual(first.providers, ["CPUExecutionProvider"])
        self.assertEqual(second.providers, ["CPUExecutionProvider"])
        self.assertEqual(first.options.entries.get("session.intra_op.allow_spinning"), "0")
        self.assertEqual(first.options.intra_op_num_threads, 4)
        self.assertEqual(len(calls), 4)

    def test_cpu_mode_failure_does_not_log_cuda_warning_or_retry(self):
        self.config_load.return_value = {"scan_gpu": "cpu"}
        ort, calls = self._fake_ort(
            ["CUDAExecutionProvider", "CPUExecutionProvider"],
            side_effect=lambda *_: RuntimeError("bad graph"),
        )
        with self.assertNoLogs(scan_ort.__name__, "WARNING"), self.assertRaises(RuntimeError):
            scan_ort.create_session("broken.onnx", _FakeSessionOptions(), ort_module=ort)
        self.assertEqual(len(calls), 1)

    def test_missing_cuda_provider_falls_back_cleanly_to_cpu(self):
        for mode in ("auto", "cuda"):
            for available in (["CPUExecutionProvider"], [], None):
                with self.subTest(mode=mode, available=available):
                    self.config_load.return_value = {"scan_gpu": mode}
                    ort, calls = self._fake_ort(available or [])
                    if available is None:
                        delattr(ort, "get_available_providers")
                    with self.assertNoLogs(scan_ort.__name__, "WARNING"):
                        session = scan_ort.create_session("model.onnx", _FakeSessionOptions(), ort_module=ort)
                    self.assertEqual(session.providers, ["CPUExecutionProvider"])
                    self.assertEqual(len(calls), 1)

    def test_invalid_scan_gpu_config_values_behave_safely(self):
        bad_values = (123, True, False, [], {}, "", "   ", "vulkan", "rocm")
        for value in bad_values:
            with self.subTest(value=value):
                self.config_load.return_value = {"scan_gpu": value}
                ort, calls = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
                session = scan_ort.create_session("model.onnx", _FakeSessionOptions(), ort_module=ort)
                self.assertEqual(session.providers, ["CPUExecutionProvider"])
                self.assertEqual(len(calls), 1)
        for broken in (OSError("cannot read"), ValueError("invalid config"), "not-a-dict"):
            with self.subTest(broken=broken):
                self.config_load.side_effect = broken if isinstance(broken, Exception) else None
                self.config_load.return_value = None if not isinstance(broken, Exception) else {}
                ort, _ = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
                status = scan_ort.provider_status(ort_module=ort)
                self.assertEqual(status["mode"], "cpu")
                self.assertEqual(status["active_default"], "CPUExecutionProvider")
                self.config_load.side_effect = None

    def test_create_session_accepts_path_str_and_bytes(self):
        self.config_load.return_value = {"scan_gpu": "cpu"}
        ort, calls = self._fake_ort(["CPUExecutionProvider"])
        scan_ort.create_session(Path("dir/model.onnx"), _FakeSessionOptions(), ort_module=ort)
        scan_ort.create_session("dir/other.onnx", _FakeSessionOptions(), ort_module=ort)
        scan_ort.create_session(b"onnx-bytes", _FakeSessionOptions(), ort_module=ort)
        self.assertIsInstance(calls[0][0], str)
        self.assertEqual(calls[0][0], str(Path("dir/model.onnx")))
        self.assertEqual(calls[1][0], "dir/other.onnx")
        self.assertEqual(calls[2][0], b"onnx-bytes")

    def test_preload_dlls_called_once_in_cuda_modes_and_skipped_in_cpu_mode(self):
        def make_module(available):
            module = types.ModuleType("fake_ort")
            events = []
            module.SessionOptions = _FakeSessionOptions
            module.preload_dlls = mock.Mock(side_effect=lambda **kw: events.append(("preload", kw)))
            module.get_available_providers = lambda: (events.append(("providers",)), list(available))[1]
            module.InferenceSession = lambda model, sess_options=None, providers=None: (
                events.append(("session", model)),
                SimpleNamespace(model=model, options=sess_options, providers=providers),
            )[1]
            return module, events

        self.config_load.return_value = {"scan_gpu": "cpu"}
        cpu_mod, _ = make_module(["CUDAExecutionProvider", "CPUExecutionProvider"])
        scan_ort.create_session("a.onnx", _FakeSessionOptions(), ort_module=cpu_mod)
        cpu_mod.preload_dlls.assert_not_called()

        self.config_load.return_value = {"scan_gpu": "auto"}
        cuda_mod, events = make_module(["CUDAExecutionProvider", "CPUExecutionProvider"])
        scan_ort.create_session("a.onnx", _FakeSessionOptions(), ort_module=cuda_mod)
        scan_ort.create_session("b.onnx", _FakeSessionOptions(), ort_module=cuda_mod)
        cuda_mod.preload_dlls.assert_called_once_with(cuda=True, cudnn=True)
        self.assertEqual(events[0], ("preload", {"cuda": True, "cudnn": True}))
        self.assertEqual(events[1], ("providers",))

        failing_mod, _ = make_module(["CPUExecutionProvider"])
        failing_mod.preload_dlls.side_effect = OSError("missing optional dll")
        session = scan_ort.create_session("c.onnx", _FakeSessionOptions(), ort_module=failing_mod)
        self.assertEqual(session.providers, ["CPUExecutionProvider"])

    def test_concurrent_preload_dlls_blocks_until_preload_finishes(self):
        self.config_load.return_value = {"scan_gpu": "auto"}
        module = types.ModuleType("concurrent_fake_ort")
        module.SessionOptions = _FakeSessionOptions
        entered = threading.Event()
        release = threading.Event()
        state = {"preload_calls": 0, "preload_finished": False, "seen_finished": []}

        def preload(cuda=True, cudnn=True):
            del cuda, cudnn
            state["preload_calls"] += 1
            entered.set()
            self.assertTrue(release.wait(timeout=2))
            state["preload_finished"] = True

        def create_sess(model, sess_options=None, providers=None):
            state["seen_finished"].append(state["preload_finished"])
            return SimpleNamespace(model=model, options=sess_options, providers=providers)

        module.preload_dlls = preload
        module.get_available_providers = lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"]
        module.InferenceSession = create_sess

        results = []
        errors = []

        def worker(name):
            try:
                results.append(scan_ort.create_session(name, _FakeSessionOptions(), ort_module=module))
            except Exception as err:  # noqa: BLE001
                errors.append(err)

        t1 = threading.Thread(target=worker, args=("first.onnx",))
        t1.start()
        self.assertTrue(entered.wait(timeout=2))
        t2 = threading.Thread(target=worker, args=("second.onnx",))
        t2.start()
        time.sleep(0.05)
        self.assertEqual(state["seen_finished"], [])
        release.set()
        t1.join(timeout=2)
        t2.join(timeout=2)
        self.assertEqual(errors, [])
        self.assertEqual(state["preload_calls"], 1)
        self.assertEqual(state["seen_finished"], [True, True])
        self.assertEqual(len(results), 2)

    def test_silent_cpu_fallback_logs_warning_once(self):
        self.config_load.return_value = {"scan_gpu": "auto"}
        ort_cpu, calls = self._fake_ort(
            ["CUDAExecutionProvider", "CPUExecutionProvider"],
            session_factory=lambda model, opts, prov: SimpleNamespace(
                model=model,
                options=opts,
                providers=prov,
                get_providers=lambda: ["CPUExecutionProvider"],
            ),
        )
        with self.assertLogs(scan_ort.__name__, "WARNING") as captured:
            first = scan_ort.create_session("a.onnx", _FakeSessionOptions(), ort_module=ort_cpu)
            second = scan_ort.create_session("b.onnx", _FakeSessionOptions(), ort_module=ort_cpu)
        self.assertEqual(captured.output, [
            f"WARNING:{scan_ort.__name__}:CUDAExecutionProvider unavailable; falling back to CPUExecutionProvider"
        ])
        self.assertEqual(first.get_providers(), ["CPUExecutionProvider"])
        self.assertEqual(second.get_providers(), ["CPUExecutionProvider"])
        self.assertEqual(len(calls), 2)

        ort_gpu, _ = self._fake_ort(
            ["CUDAExecutionProvider", "CPUExecutionProvider"],
            session_factory=lambda model, opts, prov: SimpleNamespace(
                model=model,
                options=opts,
                providers=prov,
                get_providers=lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"],
            ),
        )
        with self.assertNoLogs(scan_ort.__name__, "WARNING"):
            scan_ort.create_session("c.onnx", _FakeSessionOptions(), ort_module=ort_gpu)

    def test_provider_status_with_and_without_onnxruntime(self):
        ort_cuda, _ = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
        self.config_load.return_value = {"scan_gpu": "auto"}
        self.assertEqual(scan_ort.provider_status(ort_module=ort_cuda), {
            "mode": "auto",
            "available": ["CUDAExecutionProvider", "CPUExecutionProvider"],
            "active_default": "CUDAExecutionProvider",
        })
        self.config_load.return_value = {"scan_gpu": "cpu"}
        self.assertEqual(scan_ort.provider_status(ort_module=ort_cuda), {
            "mode": "cpu",
            "available": ["CUDAExecutionProvider", "CPUExecutionProvider"],
            "active_default": "CPUExecutionProvider",
        })
        ort_cpu, _ = self._fake_ort(["CPUExecutionProvider"])
        self.config_load.return_value = {"scan_gpu": "cuda"}
        self.assertEqual(scan_ort.provider_status(ort_module=ort_cpu), {
            "mode": "cuda",
            "available": ["CPUExecutionProvider"],
            "active_default": "CPUExecutionProvider",
        })
        with mock.patch.dict(sys.modules, {"onnxruntime": None}):
            self.config_load.return_value = {"scan_gpu": "auto"}
            self.assertEqual(scan_ort.provider_status(), {
                "mode": "auto",
                "available": [],
                "active_default": None,
            })

    def test_wired_callers_use_scan_ort_and_preserve_options(self):
        self.config_load.return_value = {"scan_gpu": "auto"}
        payload = b"collector-model-payload"
        digest = hashlib.sha256(payload).hexdigest()

        def build_session(model, sess_options, providers):
            if any(isinstance(p, tuple) and p[0] == "CUDAExecutionProvider" for p in providers):
                raise RuntimeError("cuda unavailable")
            if isinstance(model, str) and model.endswith("code.onnx"):
                height, width = 48, 128
            else:
                height, width = 96, 160
            return SimpleNamespace(
                model=model,
                options=sess_options,
                providers=providers,
                get_modelmeta=lambda: SimpleNamespace(custom_metadata_map={"character": "A\nB"}),
                get_inputs=lambda: [SimpleNamespace(name="image", type="tensor(float)", shape=[1, 3, height, width])],
                get_outputs=lambda: [SimpleNamespace(name="logits", shape=[1, 2])],
            )

        try:
            import numpy
        except ImportError:
            numpy = None

        ort, calls = self._fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"], side_effect=build_session)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"onnxruntime": ort}):
            directory = Path(tmp)
            # 1. PaddleReader (bytes payload + allow_spinning=0)
            model_path = directory / "collector.onnx"
            model_path.write_bytes(payload)
            with mock.patch.object(scan_model, "COLLECTOR_SIZE", len(payload)), \
                    mock.patch.object(scan_field_reader, "MODEL_SHA", digest), \
                    self.assertLogs(scan_ort.__name__, "WARNING"):
                reader = scan_field_reader.PaddleReader(model_path)
            self.assertEqual(reader.session.model, payload)
            self.assertEqual(reader.session.providers, ["CPUExecutionProvider"])
            self.assertEqual(reader.session.options.intra_op_num_threads, 2)
            self.assertEqual(reader.session.options.inter_op_num_threads, 1)
            self.assertEqual(reader.session.options.entries.get("session.intra_op.allow_spinning"), "0")

            # 2. scan_set_model._load (Path + thread options)
            scan_set_model._load.cache_clear()
            self.addCleanup(scan_set_model._load.cache_clear)
            for task, (width, height) in scan_set_model.SIZES.items():
                graph = directory / f"{task}.onnx"
                graph_bytes = f"graph-{task}".encode()
                graph.write_bytes(graph_bytes)
                meta = {
                    "version": 1,
                    "task": task,
                    "labels": ["fdn", scan_set_model.UNREADABLE],
                    "size": [width, height],
                    "temperature": 1.0,
                    "min_confidence": 0.9,
                    "aliases": {"fdn": ["fdn"]},
                    "sha256": hashlib.sha256(graph_bytes).hexdigest(),
                }
                (directory / f"{task}.json").write_text(json.dumps(meta), encoding="utf-8")
            models = scan_set_model._load(directory, ("stamp",))
            for task in ("code", "symbol"):
                session = models[task][0]
                self.assertEqual(session.providers, ["CPUExecutionProvider"])
                self.assertEqual(session.options.intra_op_num_threads, 2)
                self.assertEqual(session.options.inter_op_num_threads, 1)
                self.assertEqual(session.options.log_severity_level, 3)

            self.assertEqual(len(calls), 6)  # 3 models (Paddle + code + symbol) * (CUDA fail + CPU retry)

            # 3. scan_visual._Runtime (3 models + allow_spinning=0 + thread options)
            if numpy is None:
                return
            (directory / "arts.json").write_text("[]", encoding="utf-8")
            runtime = scan_visual._Runtime(directory)
            for session in (runtime.detector, runtime.embedder, runtime.search):
                self.assertEqual(session.providers, ["CPUExecutionProvider"])
                self.assertEqual(session.options.inter_op_num_threads, 1)
                self.assertEqual(session.options.log_severity_level, 3)
                self.assertEqual(session.options.entries.get("session.intra_op.allow_spinning"), "0")
            self.assertEqual(len(calls), 12)  # 6 models * (1 CUDA failure + 1 CPU retry)


if __name__ == "__main__":
    unittest.main()
