"""Non-blocking Setup & Add-ons manager for the Deck Lab companion app.

Tracks readiness and runs background installers for:
- Scryfall bulk card data + index (never blocks UI startup)
- Forge Simulation Pack (Java 21 JRE + Forge release + starter gauntlet + prebuilt simjar)
- Precision Scanner Model Pack (artwork + collector ONNX models + optional set-models ZIP)
"""
from __future__ import annotations

import importlib.util
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from decklab.lib.forge import install as _forge_install
from decklab.lib.forge import presets as _forge_presets
from decklab.lib.forge import simjar as _forge_simjar
from decklab.lib.gauntlet import starter as _gauntlet_starter

from .storage import CompanionStorage

MAX_SET_ZIP_BYTES = 300 * 1024 * 1024
FALLBACK_PRESETS: dict[str, dict[str, Any]] = _forge_presets.GAUNTLET_PRESETS


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _try_import(name: str):
    try:
        return __import__(name, fromlist=["*"])
    except Exception:  # noqa: BLE001 - optional/pre-merge dependency
        return None


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001
        return False


class AddonsManager:
    """Inspects local tool/model readiness and manages async add-on installers."""

    def __init__(self, storage: CompanionStorage):
        self.storage = storage
        self.data_dir = storage.data_dir
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {
            "scryfall": self._idle_task(),
            "forge": self._idle_task(),
            "scanner": self._idle_task(),
        }

    @staticmethod
    def _idle_task() -> dict[str, Any]:
        return {
            "state": "idle",
            "pct": 0,
            "message": "",
            "error": None,
            "updated_at": "",
        }

    def _set_task(
        self,
        name: str,
        *,
        state: str | None = None,
        pct: int | None = None,
        message: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = dict(self._tasks[name])
            if state is not None:
                cur["state"] = state
            if pct is not None:
                cur["pct"] = max(0, min(100, int(pct)))
            if message is not None:
                cur["message"] = str(message)
            if error is not None or state == "running":
                cur["error"] = error
            cur["updated_at"] = _utc_now()
            self._tasks[name] = cur
            return dict(cur)

    def task_status(self, name: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._tasks[name])

    # --- Scryfall card data ---------------------------------------------------

    def _index_candidates(self) -> list[Path]:
        cands = [self.data_dir / "scryfall" / "index.json.gz"]
        cards_mod = _try_import("decklab.lib.cards")
        if cards_mod is not None:
            patched = Path(cards_mod.INDEX_FILE)
            initial = Path(cards_mod._INIT_PATHS[1])
            if patched != initial and patched not in cands:
                cands.append(patched)
        return cands

    def find_card_index(self) -> Path | None:
        for path in self._index_candidates():
            if path.is_file():
                return path
        return None

    def ensure_cards_loaded(self) -> bool:
        """Load the Scryfall index if available on disk; returns True if ready."""
        cards_mod = _try_import("decklab.lib.cards")
        if cards_mod is None:
            return False
        if getattr(cards_mod, "_index", None) is not None:
            return True
        path = self.find_card_index()
        if path is None:
            return False
        try:
            cards_mod.load(path)
            return True
        except Exception:  # noqa: BLE001
            return False

    def scryfall_status(self) -> dict[str, Any]:
        task = self.task_status("scryfall")
        path = self.find_card_index()
        info: dict[str, Any] = {
            "ready": False,
            "path": str(path) if path else None,
            "cards": 0,
            "built_at": None,
            "price_date": None,
            "task": task,
        }
        if path is not None:
            cards_mod = _try_import("decklab.lib.cards")
            if cards_mod is not None:
                try:
                    if getattr(cards_mod, "_index", None) is None:
                        cards_mod.load(path)
                    meta = cards_mod.info()
                    info.update(
                        ready=True,
                        cards=int(meta.get("cards") or 0),
                        built_at=meta.get("built_at"),
                        price_date=(meta.get("bulk") or {}).get("default_cards", "")[:10] or None,
                    )
                except Exception:  # noqa: BLE001
                    info["ready"] = False
        return info

    def start_scryfall_update(self, *, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._tasks["scryfall"]["state"] == "running":
                return dict(self._tasks["scryfall"])
        self._set_task("scryfall", state="running", pct=5, message="Connecting to Scryfall...", error=None)

        def worker() -> None:
            try:
                from decklab.lib import cards

                def on_log(line: str) -> None:
                    text = str(line).strip()
                    lower = text.lower()
                    pct = self.task_status("scryfall")["pct"]
                    if "default_cards" in lower and "downloading" in lower:
                        pct = 15
                    elif "oracle_tags" in lower and "downloading" in lower:
                        pct = 45
                    elif "building the index" in lower:
                        pct = 65
                    elif "index:" in lower or "up to date" in lower:
                        pct = 85
                    elif "combos" in lower or "rulings" in lower:
                        pct = 92
                    self._set_task("scryfall", pct=pct, message=text[:180])

                cards.update(force=force, log=on_log)
                try:
                    cur = self.storage.get_setting("currency", "USD")
                    if cur != "USD":
                        cards.usd_to_aud(cur)
                except Exception:  # noqa: BLE001 - FX is best-effort
                    pass
                self._set_task("scryfall", state="done", pct=100, message="Scryfall card data is up to date.")
            except Exception as exc:  # noqa: BLE001
                self._set_task(
                    "scryfall",
                    state="error",
                    message="Card data update failed.",
                    error=str(exc),
                )

        threading.Thread(target=worker, name="decklab-companion-scryfall", daemon=True).start()
        return self.task_status("scryfall")

    # --- Forge pack detection & installation ---------------------------------

    def forge_status(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = settings if settings is not None else self.storage.get_settings()
        extra_dirs = [d for d in (cfg.get("forge_dir"), str(self.data_dir / "forge" / "install")) if d]
        detected = dict(_forge_presets.detect_local_forge(extra_dirs=extra_dirs))

        custom_java = cfg.get("forge_java")
        if custom_java and Path(custom_java).is_file() and not detected.get("java"):
            java_p = Path(custom_java)
            detected["java"] = str(java_p)
            detected["has_jdk"] = _forge_simjar._tool(java_p, "javac") is not None
            fdir = Path(detected["forge_dir"]) if detected.get("forge_dir") else None
            if fdir is not None and (fdir / _forge_install.SCRIPTS_ZIP).is_file():
                detected["ready"] = True
                detected["problem"] = None

        cat_cmd = (self.data_dir / "gauntlet" / "catalogue-commander.json").is_file()
        cat_con = (self.data_dir / "gauntlet" / "catalogue-constructed.json").is_file()
        detected["gauntlet_commander"] = cat_cmd
        detected["gauntlet_constructed"] = cat_con
        detected["presets"] = _forge_presets.GAUNTLET_PRESETS
        detected["task"] = self.task_status("forge")
        return detected

    def start_forge_install(self, *, release_url: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._tasks["forge"]["state"] == "running":
                return dict(self._tasks["forge"])
        self._set_task("forge", state="running", pct=5, message="Checking local Forge and Java...", error=None)

        def worker() -> None:
            try:
                status = self.forge_status()
                java_path = status.get("java")
                forge_dir = status.get("forge_dir")

                if not java_path:
                    self._set_task("forge", pct=15, message="Downloading Eclipse Temurin Java 21 JRE...")
                    jre_dir = self.data_dir / "forge" / "jre"
                    installed_java = _forge_presets.install_adoptium_jre(
                        jre_dir,
                        progress=lambda pct, msg: self._set_task("forge", pct=15 + int(pct * 0.30), message=msg),
                    )
                    java_path = str(installed_java)
                    self.storage.update_settings({"forge_java": java_path})

                if not forge_dir:
                    self._set_task("forge", pct=48, message="Downloading Deck Lab Forge release...")
                    dest = self.data_dir / "forge" / "install"
                    _forge_presets.install_forge_release(
                        dest,
                        release_url=release_url,
                        progress=lambda pct, msg: self._set_task("forge", pct=48 + int(pct * 0.32), message=msg),
                    )
                    forge_dir = str(dest)
                    self.storage.update_settings({"forge_dir": forge_dir})

                has_jdk = bool(java_path and _forge_simjar._tool(Path(java_path), "javac") is not None)
                prebuilt_dir = self.data_dir / "forge" / "prebuilt"
                if has_jdk and not (prebuilt_dir / "decklab-sim.jar").is_file():
                    self._set_task("forge", pct=82, message="Building decklab-sim.jar...")
                    try:
                        _forge_simjar.build_prebuilt(Path(forge_dir), prebuilt_dir, java=java_path)
                    except Exception:  # noqa: BLE001 - optional if bundled prebuilt exists
                        pass

                for idx, kind in enumerate(("commander", "constructed")):
                    self._set_task("forge", pct=88 + idx * 5, message=f"Building {kind} starter gauntlet...")
                    try:
                        out_path = self.data_dir / "gauntlet" / f"catalogue-{kind}.json"
                        _gauntlet_starter.build_starter_gauntlet(kind, forge_dir=Path(forge_dir), out_path=out_path)
                    except Exception:  # noqa: BLE001 - keep going for the other format
                        pass

                self._set_task("forge", state="done", pct=100, message="Forge Simulation Pack is ready.")
            except Exception as exc:  # noqa: BLE001
                self._set_task("forge", state="error", message="Forge Pack installation failed.", error=str(exc))

        threading.Thread(target=worker, name="decklab-companion-forge-install", daemon=True).start()
        return self.task_status("forge")

    # --- Precision scanner models & set bundle --------------------------------

    def _scan_model_paths(self) -> tuple[Path, Path, Path]:
        sm = _try_import("decklab.lib.scan_model")
        version = getattr(sm, "VERSION", "retrain-20261202T164227090042Z")
        return (
            self.data_dir / "scan-model" / version,
            self.data_dir / "scan-model" / "collector" / "en_PP-OCRv5_rec_mobile.onnx",
            self.data_dir / "set-model",
        )

    def scanner_status(self) -> dict[str, Any]:
        task = self.task_status("scanner")
        scan_mod = _try_import("decklab.lib.scan")
        sm = _try_import("decklab.lib.scan_model")
        smb = _try_import("decklab.lib.set_model_bundle")

        ocr_info = {"available": False, "engine": None, "reason": "missing"}
        if scan_mod is not None:
            try:
                raw = scan_mod.engine_status()
                ocr_info = {
                    "available": bool(raw.get("available")),
                    "engine": raw.get("engine"),
                    "reason": raw.get("reason"),
                }
            except Exception:  # noqa: BLE001
                pass

        art_dir, collector_path, set_root = self._scan_model_paths()

        artwork_installed = False
        collector_installed = False
        if sm is not None:
            artwork_installed = bool(sm.installed(art_dir))
            collector_installed = collector_path.is_file()

        set_bundle_dir = None
        if smb is not None:
            found = smb.installed_directory(set_root)
            if found is not None:
                set_bundle_dir = str(found)

        has_runtime = _has_module("onnxruntime") and _has_module("cv2")
        ready = bool(ocr_info["available"] or (artwork_installed and has_runtime))
        return {
            "ready": ready,
            "ocr": ocr_info,
            "runtime_available": has_runtime,
            "artwork_model": artwork_installed,
            "collector_model": collector_installed,
            "set_model_installed": set_bundle_dir is not None,
            "set_model_dir": set_bundle_dir,
            "task": task,
        }

    def start_scanner_install(self) -> dict[str, Any]:
        with self._lock:
            if self._tasks["scanner"]["state"] == "running":
                return dict(self._tasks["scanner"])
        self._set_task("scanner", state="running", pct=5, message="Preparing scanner model install...", error=None)

        def worker() -> None:
            try:
                from decklab.lib import scan_model

                art_dir, collector_path, _ = self._scan_model_paths()
                self._set_task("scanner", pct=20, message="Downloading visual artwork recognition model...")
                scan_model.install(directory=art_dir)
                self._set_task("scanner", pct=70, message="Downloading collector-line OCR model...")
                scan_model.install_collector(path=collector_path)
                self._set_task("scanner", state="done", pct=100, message="Precision Scanner models are ready.")
            except Exception as exc:  # noqa: BLE001
                self._set_task("scanner", state="error", message="Scanner model install failed.", error=str(exc))

        threading.Thread(target=worker, name="decklab-companion-scanner-install", daemon=True).start()
        return self.task_status("scanner")

    def install_set_model_zip(
        self,
        *,
        zip_path: str | Path | None = None,
        zip_bytes: bytes | None = None,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Install a user-supplied set-models-expanded.zip into ``<data_dir>/set-model``."""
        from decklab.lib import set_model_bundle

        _, _, set_root = self._scan_model_paths()
        if zip_bytes is not None:
            if not zip_bytes:
                raise ValueError("Uploaded ZIP file is empty.")
            if len(zip_bytes) > MAX_SET_ZIP_BYTES:
                raise ValueError("Set model ZIP exceeds the 300 MiB size limit.")
            with tempfile.TemporaryDirectory(prefix="decklab-setzip-") as tmp:
                staged = Path(tmp) / "set-models.zip"
                staged.write_bytes(zip_bytes)
                installed = set_model_bundle.install(staged, expected=expected_sha256, root=set_root)
                return {"ok": True, "directory": str(installed)}

        if not zip_path:
            raise ValueError("Provide a local ZIP path or upload a set-models ZIP file.")
        source = Path(str(zip_path)).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"Set model ZIP not found: {source}")
        if source.stat().st_size > MAX_SET_ZIP_BYTES:
            raise ValueError("Set model ZIP exceeds the 300 MiB size limit.")
        installed = set_model_bundle.install(source, expected=expected_sha256, root=set_root)
        return {"ok": True, "directory": str(installed)}

    # --- Unified summary ------------------------------------------------------

    def summary(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "scryfall": self.scryfall_status(),
            "forge": self.forge_status(settings),
            "scanner": self.scanner_status(),
        }
