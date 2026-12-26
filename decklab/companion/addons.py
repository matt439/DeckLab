"""Non-blocking Setup & Add-ons manager for Deck Lab Simulator.

Tracks readiness and runs background installers for:
- Scryfall bulk card data + index (never blocks UI startup)
- Forge Simulation Pack (Java 21 JRE + Forge release + starter gauntlet + prebuilt simjar)
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from decklab.lib.forge import install as _forge_install
from decklab.lib.forge import presets as _forge_presets
from decklab.lib.forge import simjar as _forge_simjar
from decklab.lib.gauntlet import starter as _gauntlet_starter

from .storage import CompanionStorage

FALLBACK_PRESETS: dict[str, dict[str, Any]] = _forge_presets.GAUNTLET_PRESETS


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _try_import(name: str):
    try:
        return __import__(name, fromlist=["*"])
    except Exception:  # noqa: BLE001 - optional/pre-merge dependency
        return None


class _InstallCancelled(RuntimeError):
    """Raised when an add-on installer task is cancelled."""


class AddonsManager:
    """Inspects local tool readiness and manages async add-on installers."""

    def __init__(self, storage: CompanionStorage):
        self.storage = storage
        self.data_dir = storage.data_dir
        self._lock = threading.Lock()
        self._cards_load_lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {
            "scryfall": threading.Event(),
            "forge": threading.Event(),
        }
        self._threads: dict[str, threading.Thread | None] = {
            "scryfall": None,
            "forge": None,
        }
        self._last_scryfall_error: str | None = None
        self._tasks: dict[str, dict[str, Any]] = {
            "scryfall": self._idle_task(),
            "forge": self._idle_task(),
        }

    def cancel(self, name: str | None = None) -> None:
        """Signal cancellation for one or all active background installer tasks."""
        with self._lock:
            targets = [name] if name is not None else list(self._cancel_events.keys())
            for key in targets:
                ev = self._cancel_events.get(key)
                if ev is not None:
                    ev.set()

    def stop_all(self, timeout: float = 3.0) -> None:
        """Cancel and briefly join all active background installer tasks."""
        self.cancel()
        with self._lock:
            threads = [th for th in self._threads.values() if th is not None]
        for th in threads:
            if th is not threading.current_thread():
                th.join(timeout=max(0.0, float(timeout)))

    @staticmethod
    def _java_home_of(java_path: Path) -> Path:
        try:
            return java_path.resolve().parent.parent
        except (OSError, RuntimeError):
            return java_path.parent.parent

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
            self._last_scryfall_error = None
            return True
        path = self.find_card_index()
        if path is None:
            return False
        with self._cards_load_lock:
            if getattr(cards_mod, "_index", None) is not None:
                self._last_scryfall_error = None
                return True
            try:
                cards_mod.load(path)
                self._last_scryfall_error = None
                return True
            except Exception as exc:  # noqa: BLE001
                self._last_scryfall_error = f"Scryfall index could not be loaded: {exc}"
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
            "error": None,
            "task": task,
        }
        if path is not None:
            cards_mod = _try_import("decklab.lib.cards")
            if cards_mod is not None:
                with self._cards_load_lock:
                    try:
                        if getattr(cards_mod, "_index", None) is None:
                            cards_mod.load(path)
                        meta = cards_mod.info()
                        self._last_scryfall_error = None
                        info.update(
                            ready=True,
                            cards=int(meta.get("cards") or 0),
                            built_at=meta.get("built_at"),
                            price_date=(meta.get("bulk") or {}).get("default_cards", "")[:10] or None,
                        )
                    except Exception as exc:  # noqa: BLE001
                        msg = f"Scryfall index could not be loaded: {exc}"
                        self._last_scryfall_error = msg
                        info["ready"] = False
                        info["error"] = msg
        return info

    def start_scryfall_update(self, *, force: bool = False) -> dict[str, Any]:
        cancel_ev = threading.Event()
        with self._lock:
            if self._tasks["scryfall"]["state"] == "running":
                return dict(self._tasks["scryfall"])
            self._cancel_events["scryfall"] = cancel_ev
            self._tasks["scryfall"] = {
                "state": "running", "pct": 5, "message": "Connecting to Scryfall...",
                "error": None, "updated_at": _utc_now(),
            }

        def worker() -> None:
            try:
                from decklab.lib import cards

                def on_log(line: str) -> None:
                    if cancel_ev.is_set():
                        raise _InstallCancelled("Card data update cancelled.")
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
                    elif "combos" in lower:
                        pct = 92
                    self._set_task("scryfall", pct=pct, message=text[:180])

                if cancel_ev.is_set():
                    raise _InstallCancelled("Card data update cancelled.")
                cards.update(force=force, log=on_log)
                if cancel_ev.is_set():
                    raise _InstallCancelled("Card data update cancelled.")
                idx_path = self.find_card_index()
                if idx_path is not None:
                    with self._cards_load_lock:
                        cards.load(idx_path)
                        self._last_scryfall_error = None
                try:
                    cur = self.storage.get_setting("currency", "USD")
                    if cur != "USD":
                        cards.usd_to_aud(cur)
                except Exception:  # noqa: BLE001 - FX is best-effort
                    pass
                self._set_task("scryfall", state="done", pct=100, message="Scryfall card data is up to date.")
            except _InstallCancelled:
                self._set_task("scryfall", state="error", message="Card data update cancelled.", error="Cancelled.")
            except Exception as exc:  # noqa: BLE001
                self._set_task(
                    "scryfall",
                    state="error",
                    message="Card data update failed.",
                    error=str(exc),
                )
            finally:
                with self._lock:
                    self._threads["scryfall"] = None

        th = threading.Thread(target=worker, name="decklab-companion-scryfall", daemon=True)
        try:
            with self._lock:
                self._threads["scryfall"] = th
            th.start()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._threads["scryfall"] = None
            self._set_task("scryfall", state="error", message="Card data update failed to start.", error=str(exc))
        return self.task_status("scryfall")

    # --- Forge pack detection & installation ---------------------------------

    def forge_status(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = settings if settings is not None else self.storage.get_settings()
        extra_dirs = [d for d in (cfg.get("forge_dir"), str(self.data_dir / "forge" / "install")) if d]
        detected = dict(_forge_presets.detect_local_forge(extra_dirs=extra_dirs))

        custom_java = (cfg.get("forge_java") or "").strip()
        if custom_java:
            java_p = Path(custom_java)
            if java_p.is_file():
                rel = _forge_install.java_release(self._java_home_of(java_p))
                if rel is not None and rel >= _forge_install.JAVA_MIN:
                    detected["java"] = str(java_p)
                    detected["has_jdk"] = _forge_simjar._tool(java_p, "javac") is not None
                    fdir = Path(detected["forge_dir"]) if detected.get("forge_dir") else None
                    if fdir is not None and (fdir / _forge_install.SCRIPTS_ZIP).is_file():
                        jar_name, version = _forge_install._find_jar(fdir)
                        if jar_name is not None:
                            detected["ready"] = True
                            detected["problem"] = None
                            sr = _forge_simjar.readiness(java_p, version, fdir / jar_name)
                            detected["card_log"] = sr
                            detected["has_prebuilt_simjar"] = bool(sr.get("ready") and not detected["has_jdk"])
                        else:
                            detected["ready"] = False
                            detected["problem"] = "Forge desktop jar is missing from its folder."
                    elif fdir is not None:
                        detected["ready"] = False
                        detected["problem"] = "Forge's card scripts are missing from its folder."
                    else:
                        detected["ready"] = False
                        detected["problem"] = "Forge isn't installed yet."
                else:
                    detected["java"] = None
                    detected["ready"] = False
                    detected["problem"] = f"Configured Java path ({custom_java}) must be Java {_forge_install.JAVA_MIN}+."
            else:
                detected["java"] = None
                detected["ready"] = False
                detected["problem"] = f"Configured Java path does not exist: {custom_java}"

        cat_cmd = (self.data_dir / "gauntlet" / "catalogue-commander.json").is_file()
        cat_con = (self.data_dir / "gauntlet" / "catalogue-constructed.json").is_file()
        detected["gauntlet_commander"] = cat_cmd
        detected["gauntlet_constructed"] = cat_con
        detected["presets"] = _forge_presets.GAUNTLET_PRESETS
        detected["task"] = self.task_status("forge")
        return detected

    def start_forge_install(self, *, release_url: str | None = None) -> dict[str, Any]:
        cancel_ev = threading.Event()
        with self._lock:
            if self._tasks["forge"]["state"] == "running":
                return dict(self._tasks["forge"])
            self._cancel_events["forge"] = cancel_ev
            self._tasks["forge"] = {
                "state": "running", "pct": 5, "message": "Checking local Forge and Java...",
                "error": None, "updated_at": _utc_now(),
            }

        def check_cancel() -> None:
            if cancel_ev.is_set():
                raise _InstallCancelled("Forge Pack installation cancelled.")

        def worker() -> None:
            warnings: list[str] = []
            try:
                status = self.forge_status()
                java_path = status.get("java")
                forge_dir = status.get("forge_dir")

                valid_java = False
                if java_path:
                    jp = Path(java_path)
                    if jp.is_file():
                        rel = _forge_install.java_release(self._java_home_of(jp))
                        valid_java = rel is not None and rel >= _forge_install.JAVA_MIN

                if not valid_java:
                    check_cancel()
                    self._set_task("forge", pct=15, message="Downloading Eclipse Temurin Java 21 JRE...")
                    jre_dir = self.data_dir / "forge" / "jre"
                    installed_java = _forge_presets.install_adoptium_jre(
                        jre_dir,
                        progress=lambda pct, msg: (check_cancel(), self._set_task("forge", pct=15 + int(pct * 0.30), message=msg)),
                    )
                    java_path = str(installed_java)
                    self.storage.update_settings({"forge_java": java_path})

                forge_complete = False
                if forge_dir:
                    fdir = Path(forge_dir)
                    jar_name, _ = _forge_install._find_jar(fdir)
                    forge_complete = jar_name is not None and (fdir / _forge_install.SCRIPTS_ZIP).is_file()

                if release_url or not forge_complete:
                    check_cancel()
                    self._set_task("forge", pct=48, message="Downloading Deck Lab Forge release...")
                    dest = self.data_dir / "forge" / "install"
                    _forge_presets.install_forge_release(
                        dest,
                        release_url=release_url,
                        progress=lambda pct, msg: (check_cancel(), self._set_task("forge", pct=48 + int(pct * 0.32), message=msg)),
                    )
                    forge_dir = str(dest)
                    self.storage.update_settings({"forge_dir": forge_dir})

                check_cancel()
                has_jdk = bool(java_path and _forge_simjar._tool(Path(java_path), "javac") is not None)
                prebuilt_dir = self.data_dir / "forge" / "prebuilt"
                fdir = Path(forge_dir)
                jar_name, version = _forge_install._find_jar(fdir)
                source_sha = None
                try:
                    source_sha = _forge_simjar.source_sha256()
                except OSError:
                    pass
                prebuilt_fresh = bool(
                    source_sha
                    and jar_name
                    and _forge_simjar.find_prebuilt(
                        source_sha, version=version, forge_jar=fdir / jar_name, forge_dir=fdir
                    )
                )
                if has_jdk and not prebuilt_fresh:
                    self._set_task("forge", pct=82, message="Building decklab-sim.jar...")
                    try:
                        _forge_simjar.build_prebuilt(fdir, prebuilt_dir, java=java_path)
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"simjar build failed ({exc})")

                for idx, kind in enumerate(("commander", "constructed")):
                    check_cancel()
                    self._set_task("forge", pct=88 + idx * 5, message=f"Building {kind} starter gauntlet...")
                    try:
                        out_path = self.data_dir / "gauntlet" / f"catalogue-{kind}.json"
                        _gauntlet_starter.build_starter_gauntlet(kind, forge_dir=fdir, out_path=out_path)
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"{kind} starter gauntlet failed ({exc})")

                final_status = self.forge_status()
                if not final_status.get("ready"):
                    self._set_task(
                        "forge",
                        state="error",
                        message="Forge Pack installation finished but Forge is not ready.",
                        error=final_status.get("problem") or "; ".join(warnings) or "Incomplete Forge installation.",
                    )
                elif warnings:
                    self._set_task(
                        "forge",
                        state="error",
                        pct=100,
                        message="Forge installed with warnings.",
                        error="; ".join(warnings),
                    )
                else:
                    self._set_task("forge", state="done", pct=100, message="Forge Simulation Pack is ready.")
            except _InstallCancelled:
                self._set_task("forge", state="error", message="Forge Pack installation cancelled.", error="Cancelled.")
            except Exception as exc:  # noqa: BLE001
                self._set_task("forge", state="error", message="Forge Pack installation failed.", error=str(exc))
            finally:
                with self._lock:
                    self._threads["forge"] = None

        th = threading.Thread(target=worker, name="decklab-companion-forge-install", daemon=True)
        try:
            with self._lock:
                self._threads["forge"] = th
            th.start()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._threads["forge"] = None
            self._set_task("forge", state="error", message="Forge Pack installation failed to start.", error=str(exc))
        return self.task_status("forge")

    # --- Unified summary ------------------------------------------------------

    def summary(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "scryfall": self.scryfall_status(),
            "forge": self.forge_status(settings),
        }
