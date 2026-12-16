"""Non-blocking Setup & Add-ons manager for the Deck Lab companion app.

Tracks readiness and runs background installers for:
- Scryfall bulk card data + index (never blocks UI startup)
- Forge Simulation Pack (Java 21 JRE + Forge release + starter gauntlet + prebuilt simjar)
- Precision Scanner Model Pack (artwork + collector ONNX models + optional set-models ZIP)
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import resource_root
from .storage import CompanionStorage

MAX_SET_ZIP_BYTES = 300 * 1024 * 1024

FALLBACK_PRESETS: dict[str, dict[str, Any]] = {
    "quick": {
        "id": "quick",
        "label": "Quick check",
        "opponents": 6,
        "games_per_opponent": 30,
        "description": "Fast check for laptops (1-2 workers, ~3-8 min)",
    },
    "standard": {
        "id": "standard",
        "label": "Standard gauntlet",
        "opponents": 20,
        "games_per_opponent": 100,
        "description": "Full statistical benchmark (2,000 games)",
    },
}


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


def _repo_data_dir() -> Path:
    return resource_root() / "decklab" / "data"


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
            p = Path(cards_mod.INDEX_FILE)
            if p not in cands:
                cands.append(p)
        repo_idx = _repo_data_dir() / "scryfall" / "index.json.gz"
        if repo_idx not in cands:
            cands.append(repo_idx)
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

    def _detect_forge_fallback(self, extra_dirs: list[str], java_setting: str) -> dict[str, Any]:
        install_mod = _try_import("decklab.lib.forge.install")
        simjar_mod = _try_import("decklab.lib.forge.simjar")
        config_mod = _try_import("decklab.lib.config")
        candidates: list[Path] = []
        for raw in extra_dirs:
            if raw:
                candidates.append(Path(raw))
        candidates.extend([
            self.data_dir / "forge" / "install",
            Path(r"C:\Tools\forge-decklab") if os.name == "nt" else Path.home() / "tools" / "forge-decklab",
        ])
        forge_dir: str | None = None
        if install_mod is not None:
            for cand in candidates:
                if cand.is_dir():
                    jar, _ = install_mod._find_jar(cand)
                    if jar:
                        forge_dir = str(cand)
                        break

        java_path: Path | None = None
        if java_setting and Path(java_setting).is_file():
            java_path = Path(java_setting)
        if java_path is None:
            exe = "java.exe" if os.name == "nt" else "java"
            local_jre = self.data_dir / "forge" / "jre"
            if local_jre.is_dir():
                for found in sorted(local_jre.rglob(exe)):
                    if found.parent.name == "bin":
                        java_path = found
                        break
        if java_path is None and install_mod is not None:
            java_path = install_mod.find_java(None)

        javac_name = "javac.exe" if os.name == "nt" else "javac"
        has_jdk = bool(java_path and (java_path.parent / javac_name).is_file())
        has_prebuilt = False
        if forge_dir:
            for cand_jar in (
                Path(forge_dir) / "decklab-sim.jar",
                self.data_dir / "forge" / "prebuilt" / "decklab-sim.jar",
                resource_root() / "decklab" / "lib" / "forge" / "prebuilt" / "decklab-sim.jar",
            ):
                if cand_jar.is_file():
                    has_prebuilt = True
                    break

        workers = int(getattr(config_mod, "DEFAULTS", {}).get("forge_workers", 2) or 2)
        recommended = "quick" if workers <= 2 else "standard"
        ready = bool(forge_dir and java_path)
        problem = None
        if not forge_dir:
            problem = "Forge is not installed yet. Click Install Forge Pack or set a local Forge folder."
        elif not java_path:
            problem = "Java 21+ was not found. Click Install Forge Pack to install a local JRE."
        elif simjar_mod is not None and not (has_jdk or has_prebuilt):
            problem = "Java JRE found without prebuilt decklab-sim.jar or javac."
        return {
            "forge_dir": forge_dir,
            "java": str(java_path) if java_path else None,
            "has_jdk": has_jdk,
            "has_prebuilt_simjar": has_prebuilt,
            "ready": ready,
            "problem": problem,
            "workers": workers,
            "recommended_preset": recommended,
        }

    def forge_status(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = settings if settings is not None else self.storage.get_settings()
        extra_dirs = [d for d in (cfg.get("forge_dir"), str(self.data_dir / "forge" / "install")) if d]
        presets_mod = _try_import("decklab.lib.forge.presets")
        if presets_mod is not None and hasattr(presets_mod, "detect_local_forge"):
            try:
                detected = dict(presets_mod.detect_local_forge(extra_dirs=extra_dirs))
            except Exception:  # noqa: BLE001
                detected = self._detect_forge_fallback(extra_dirs, cfg.get("forge_java") or "")
        else:
            detected = self._detect_forge_fallback(extra_dirs, cfg.get("forge_java") or "")

        if cfg.get("forge_java") and Path(cfg["forge_java"]).is_file() and not detected.get("java"):
            detected["java"] = cfg["forge_java"]
        cat_cmd = (self.data_dir / "gauntlet" / "catalogue-commander.json").is_file() or (
            _repo_data_dir() / "gauntlet" / "catalogue-commander.json"
        ).is_file()
        cat_con = (self.data_dir / "gauntlet" / "catalogue-constructed.json").is_file() or (
            _repo_data_dir() / "gauntlet" / "catalogue-constructed.json"
        ).is_file()
        presets_map = getattr(presets_mod, "GAUNTLET_PRESETS", FALLBACK_PRESETS) if presets_mod else FALLBACK_PRESETS
        detected["gauntlet_commander"] = cat_cmd
        detected["gauntlet_constructed"] = cat_con
        detected["presets"] = presets_map
        detected["task"] = self.task_status("forge")
        return detected

    def start_forge_install(self, *, release_url: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._tasks["forge"]["state"] == "running":
                return dict(self._tasks["forge"])
        self._set_task("forge", state="running", pct=5, message="Checking local Forge and Java...", error=None)

        def worker() -> None:
            try:
                presets_mod = _try_import("decklab.lib.forge.presets")
                starter_mod = _try_import("decklab.lib.gauntlet.starter")
                simjar_mod = _try_import("decklab.lib.forge.simjar")
                if presets_mod is None:
                    raise RuntimeError("Forge pack installer module is not available in this build.")

                status = self.forge_status()
                java_path = status.get("java")
                forge_dir = status.get("forge_dir")

                if not java_path:
                    self._set_task("forge", pct=15, message="Downloading Eclipse Temurin Java 21 JRE...")
                    jre_dir = self.data_dir / "forge" / "jre"
                    installed_java = presets_mod.install_adoptium_jre(
                        jre_dir,
                        progress=lambda pct, msg: self._set_task("forge", pct=15 + int(pct * 0.30), message=msg),
                    )
                    java_path = str(installed_java)
                    self.storage.update_settings({"forge_java": java_path})

                if not forge_dir:
                    self._set_task("forge", pct=48, message="Downloading Deck Lab Forge release...")
                    dest = self.data_dir / "forge" / "install"
                    presets_mod.install_forge_release(
                        dest,
                        release_url=release_url,
                        progress=lambda pct, msg: self._set_task("forge", pct=48 + int(pct * 0.32), message=msg),
                    )
                    forge_dir = str(dest)
                    self.storage.update_settings({"forge_dir": forge_dir})

                if simjar_mod is not None and hasattr(simjar_mod, "build_prebuilt"):
                    javac_name = "javac.exe" if os.name == "nt" else "javac"
                    has_jdk = bool(java_path and (Path(java_path).parent / javac_name).is_file())
                    prebuilt_dir = self.data_dir / "forge" / "prebuilt"
                    if has_jdk and not (prebuilt_dir / "decklab-sim.jar").is_file():
                        self._set_task("forge", pct=82, message="Building decklab-sim.jar...")
                        try:
                            simjar_mod.build_prebuilt(Path(forge_dir), prebuilt_dir, java=java_path)
                        except Exception:  # noqa: BLE001 - optional if bundled prebuilt exists
                            pass

                if starter_mod is not None and hasattr(starter_mod, "build_starter_gauntlet"):
                    for idx, kind in enumerate(("commander", "constructed")):
                        self._set_task("forge", pct=88 + idx * 5, message=f"Building {kind} starter gauntlet...")
                        try:
                            starter_mod.build_starter_gauntlet(kind, forge_dir=Path(forge_dir))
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
        repo_data = _repo_data_dir()
        repo_art_dir = repo_data / "scan-model" / art_dir.name
        repo_collector = repo_data / "scan-model" / "collector" / collector_path.name
        repo_set_root = repo_data / "set-model"

        artwork_installed = False
        collector_installed = False
        if sm is not None:
            artwork_installed = bool(sm.installed(art_dir) or sm.installed(repo_art_dir))
            collector_installed = collector_path.is_file() or repo_collector.is_file()

        set_bundle_dir = None
        if smb is not None:
            found = smb.installed_directory(set_root) or smb.installed_directory(repo_set_root)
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
