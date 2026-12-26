"""Async Forge runner for the Deck Lab companion app.

Runs Gauntlet (Quick check / Standard), Paired A/B Swap tests, and 4-Player
Commander Pods in background threads using ``decklab/lib/forge/`` directly on
companion deck text, streaming live progress and persisting results to SQLite.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .addons import AddonsManager, FALLBACK_PRESETS
from .forge_runner_helpers import (
    engine_kind as _engine_kind,
    parse_pos_int as _parse_pos_int,
    parse_swap_rows as _parse_swap_rows,
    try_import as _try_import,
    write_text_atomic as _write_text_atomic,
)
from .storage import CompanionStorage

_SHUTDOWN_JOIN_TIMEOUT = 18.0


class ForgeRunner:
    """Coordinates background Forge runs with live progress and stop support."""

    def __init__(self, storage: CompanionStorage, addons: AddonsManager):
        self.storage = storage
        self.addons = addons
        self.runs_dir = storage.data_dir / "forge" / "runs"
        self._lock = threading.Lock()
        self._config_lock = threading.Lock()
        self._stopping = False
        self._active: dict[str, dict[str, Any]] = {}

    def _sync_forge_config(self) -> Path:
        """Atomically write companion forge_dir / forge_java overrides and isolate Forge data paths."""
        from decklab.lib import gauntlet as gauntlet_pkg
        from decklab.lib.forge import common as forge_common
        from decklab.lib.forge import gauntlet as forge_gauntlet

        with self._config_lock:
            settings = self.storage.get_settings()
            status = self.addons.forge_status(settings)
            extra: dict[str, Any] = {}
            if status.get("forge_dir"):
                extra["forge_dir"] = status["forge_dir"]
            if status.get("java"):
                extra["forge_java"] = status["java"]
            cfg_path = self.storage.data_dir / "forge" / "companion-config.json"
            _write_text_atomic(cfg_path, json.dumps(extra, indent=2))
            if extra:
                os.environ["DECKLAB_CONFIG_EXTRA"] = str(cfg_path)
            else:
                os.environ.pop("DECKLAB_CONFIG_EXTRA", None)
            forge_common.DATA_DIR = self.storage.data_dir / "forge"
            forge_gauntlet.RESULTS_DIR = forge_common.DATA_DIR / "gauntlet" / "results"
            gauntlet_pkg.DATA = self.storage.data_dir / "gauntlet"
            return cfg_path

    def _parse_deck(self, deck: dict[str, Any]):
        from decklab.lib.decks import decklist

        sections = decklist.parse_decklist(deck["deck_text"])
        if not sections:
            raise ValueError("Deck list is empty.")
        return sections

    def _deck_entry(self, deck: dict[str, Any], sections: dict[str, Any]) -> dict[str, Any]:
        from decklab.lib.forge import lists

        kind = _engine_kind(deck.get("format", "commander"))
        return lists.entry_from_cards(
            deck["id"],
            deck["title"],
            kind,
            lists._section_cards(sections),
            source={"companion_deck": deck["id"]},
        )

    def _write_run_dck(self, run_id: str, entry: dict[str, Any], label: str = "deck") -> Path:
        folder = self.runs_dir / run_id
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{label}.dck"
        path.write_text(entry["dck"], encoding="utf-8")
        return path

    def _ensure_catalogue(self, kind: str, forge_dir: str | None) -> dict[str, Any]:
        from decklab.lib import gauntlet as gauntlet_pkg
        from decklab.lib.forge import gauntlet as forge_gauntlet
        from decklab.lib.gauntlet import starter as gauntlet_starter

        gauntlet_pkg.DATA = self.storage.data_dir / "gauntlet"
        out_path = self.storage.data_dir / "gauntlet" / f"catalogue-{kind}.json"
        try:
            return forge_gauntlet.catalogue(kind)
        except FileNotFoundError:
            gauntlet_starter.build_starter_gauntlet(
                kind,
                forge_dir=Path(forge_dir) if forge_dir else None,
                out_path=out_path,
            )
            return forge_gauntlet.catalogue(kind)
        except Exception as exc:  # noqa: BLE001
            if not out_path.is_file():
                gauntlet_starter.build_starter_gauntlet(
                    kind,
                    forge_dir=Path(forge_dir) if forge_dir else None,
                    out_path=out_path,
                )
                return forge_gauntlet.catalogue(kind)
            raise RuntimeError(f"Saved {kind} gauntlet catalogue could not be read: {exc}") from None

    def info(self) -> dict[str, Any]:
        status = self.addons.forge_status()
        presets = status.get("presets") or FALLBACK_PRESETS
        saved_commanders = [
            {"id": d["id"], "title": d["title"], "source": "saved"}
            for d in self.storage.list_decks()
            if _engine_kind(d.get("format", "")) == "commander"
        ]
        gauntlet_commanders: list[dict[str, str]] = []
        cat_path = self.storage.data_dir / "gauntlet" / "catalogue-commander.json"
        if cat_path.is_file():
            try:
                from decklab.lib.gauntlet import CATALOGUE_FORMAT

                cat = json.loads(cat_path.read_text(encoding="utf-8"))
                if (
                    isinstance(cat, dict)
                    and cat.get("format") == CATALOGUE_FORMAT
                    and cat.get("kind") == "commander"
                ):
                    for entry in (cat.get("decks") or [])[:40]:
                        if isinstance(entry, dict) and entry.get("playable"):
                            gauntlet_commanders.append({
                                "id": entry["id"],
                                "title": entry["title"],
                                "source": "gauntlet",
                            })
            except Exception:  # noqa: BLE001
                pass
        return {
            "ready": bool(status.get("ready")),
            "problem": status.get("problem"),
            "workers": status.get("workers", 2),
            "recommended_preset": status.get("recommended_preset", "quick"),
            "presets": presets,
            "pod_opponents": saved_commanders + gauntlet_commanders,
        }

    def list_runs(self, deck_id: str | None = None) -> list[dict[str, Any]]:
        rows = self.storage.list_forge_runs(deck_id=deck_id)
        with self._lock:
            active_snap = {k: dict(v) for k, v in self._active.items()}
        for row in rows:
            live = active_snap.get(row["id"])
            if live:
                row["progress"] = {
                    "done": live["done"],
                    "total": live["total"],
                    "phase": live["phase"],
                }
        return rows

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.storage.get_forge_run(run_id)
        if row is None:
            return None
        with self._lock:
            live = self._active.get(run_id)
            if live:
                row["progress"] = {
                    "done": live["done"],
                    "total": live["total"],
                    "phase": live["phase"],
                }
        if row.get("result_path") and Path(row["result_path"]).is_file():
            try:
                row["detail"] = json.loads(Path(row["result_path"]).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                row["detail_error"] = f"Result file could not be read: {exc}"
        return row

    def stop_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            live = self._active.get(run_id)
            if live is not None:
                live["stop"].set()
                live["phase"] = "Stopping..."
                return {"ok": True, "run_id": run_id, "stopping": True}
        existing = self.storage.get_forge_run(run_id)
        if existing is None:
            raise KeyError(f"Unknown Forge run: {run_id}")
        if existing["status"] == "running":
            self.storage.update_forge_run(
                run_id, status="stopped",
                summary={**(existing.get("summary") or {}), "phase": "Stopped (stale run cleared)."},
                finished=True,
                expected_status="running",
            )
            return {"ok": True, "run_id": run_id, "stopping": False, "status": "stopped"}
        return {"ok": True, "run_id": run_id, "stopping": False, "status": existing["status"]}

    def apply_variant_run(self, run_id: str) -> dict[str, Any]:
        """Apply a completed paired A/B variant run's swaps to its deck."""
        from decklab.lib.decks import decklist

        run = self.storage.get_forge_run(run_id)
        if run is None:
            raise KeyError(f"Unknown Forge run: {run_id}")
        if run.get("kind") != "variant" or run.get("status") != "done":
            raise ValueError("Only completed paired A/B swap runs can be applied to a deck.")
        deck = self.storage.get_deck(run["deck_id"])
        if deck is None:
            raise KeyError(f"Unknown deck: {run['deck_id']}")
        summary = run.get("summary") or {}
        remove = summary.get("remove") or []
        add = summary.get("add") or []
        if not remove or not add:
            raise ValueError("This variant run does not contain any card swaps to apply.")

        sections = self._parse_deck(deck)
        base_cards = {
            "Commander": [[line.quantity, line.name] for line in sections.get("Commander", [])],
            "Main": [[line.quantity, line.name] for line in sections.get("Deck", [])],
        }
        self._apply_swaps(base_cards, remove, add)

        new_deck_lines = [
            decklist.DeckLine(line.quantity, line.name, line.set, line.number, line.finish, line.category)
            for line in sections.get("Deck", [])
        ]
        normalized_remove: list[list[Any]] = []
        for row in remove:
            qty, name = int(row[0]), str(row[1]).strip()
            remaining = qty
            for line in new_deck_lines:
                if remaining <= 0:
                    break
                if line.name == name and line.quantity > 0:
                    take = min(line.quantity, remaining)
                    line.quantity -= take
                    remaining -= take
            normalized_remove.append([qty, name])
        new_deck_lines = [line for line in new_deck_lines if line.quantity > 0]

        normalized_add: list[list[Any]] = []
        for row in add:
            qty, name = int(row[0]), str(row[1]).strip()
            merged = False
            for line in new_deck_lines:
                if (
                    line.name == name
                    and line.set is None
                    and line.number is None
                    and line.finish == "nonfoil"
                    and line.category is None
                ):
                    line.quantity += qty
                    merged = True
                    break
            if not merged:
                new_deck_lines.append(decklist.DeckLine(qty, name))
            normalized_add.append([qty, name])

        updated_sections: dict[str, list[Any]] = {}
        for sec in decklist.SECTIONS:
            if sec == "Deck":
                if new_deck_lines:
                    updated_sections[sec] = new_deck_lines
            elif sections.get(sec):
                updated_sections[sec] = list(sections[sec])

        new_text = decklist.format_decklist(updated_sections)
        if self.storage.update_deck(deck["id"], deck_text=new_text) is None:
            raise KeyError(f"Unknown deck: {deck['id']}")
        return {
            "ok": True,
            "deck_id": deck["id"],
            "run_id": run_id,
            "removed": normalized_remove,
            "added": normalized_add,
        }

    def stop_runs_for_deck(self, deck_id: str) -> None:
        with self._lock:
            targets = [live for live in self._active.values() if live.get("deck_id") == deck_id]
            for live in targets:
                live["stop"].set()
                live["phase"] = "Stopping..."
        try:
            for row in self.storage.list_forge_runs(deck_id=deck_id, limit=200):
                rpath = row.get("result_path")
                if rpath:
                    run_dir = Path(rpath).parent
                    try:
                        if run_dir.resolve().is_relative_to(self.runs_dir.resolve()) and run_dir.is_dir():
                            shutil.rmtree(run_dir, ignore_errors=True)
                    except OSError:
                        pass
        except Exception:  # noqa: BLE001
            pass

    def stop_all(self, timeout: float = _SHUTDOWN_JOIN_TIMEOUT) -> None:
        with self._lock:
            self._stopping = True
            lives = list(self._active.values())
            for live in lives:
                live["stop"].set()
                live["phase"] = "Stopping..."
        end = time.monotonic() + max(0.0, float(timeout))
        joined: set[int] = set()
        while True:
            with self._lock:
                threads = [
                    th for live in self._active.values()
                    if (th := live.get("thread")) is not None
                    and id(th) not in joined
                    and th is not threading.current_thread()
                ]
            if not threads:
                break
            remaining = max(0.0, end - time.monotonic())
            if remaining <= 0:
                break
            for th in threads:
                rem = max(0.0, end - time.monotonic())
                if rem <= 0:
                    break
                th.join(timeout=rem)
                joined.add(id(th))
        with self._lock:
            active_ids = list(self._active.keys())
        for rid in active_ids:
            try:
                cur = self.storage.get_forge_run(rid)
                if cur and cur["status"] == "running":
                    self.storage.update_forge_run(
                        rid, status="stopped",
                        summary={**(cur.get("summary") or {}), "phase": "Stopped on shutdown."},
                        finished=True,
                        expected_status="running",
                    )
            except Exception:  # noqa: BLE001
                pass

    def _update_progress(self, run_id: str, done: int, total: int, phase: str) -> None:
        with self._lock:
            live = self._active.get(run_id)
            if live is not None:
                live["done"] = int(done)
                live["total"] = int(total)
                live["phase"] = str(phase)

    def start_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._stopping:
                raise RuntimeError("Deck Lab is shutting down; cannot start a new Forge run.")
        deck_id = str(payload.get("deck_id") or "").strip()
        kind = str(payload.get("kind") or "gauntlet").strip().lower()
        if kind not in ("gauntlet", "variant", "pod"):
            raise ValueError("kind must be 'gauntlet', 'variant', or 'pod'")
        deck = self.storage.get_deck(deck_id)
        if deck is None:
            raise KeyError(f"Unknown deck: {deck_id}")

        with self._lock:
            if self._stopping:
                raise RuntimeError("Deck Lab is shutting down; cannot start a new Forge run.")
            if any(live.get("deck_id") == deck_id for live in self._active.values()):
                raise ValueError("A Forge run is already active for this deck. Wait for it to finish or stop it first.")

        sections = self._parse_deck(deck)
        forge_state = self.addons.forge_status()
        if not forge_state.get("ready"):
            raise RuntimeError(forge_state.get("problem") or "Forge is not installed yet.")
        self._sync_forge_config()

        presets = forge_state.get("presets") or FALLBACK_PRESETS
        preset_id = str(payload.get("preset") or forge_state.get("recommended_preset") or "quick").strip().lower()
        if kind == "gauntlet" and preset_id not in presets:
            preset_id = "quick"
        if kind == "pod" and _engine_kind(deck.get("format", "")) != "commander":
            raise ValueError("4-Player Pods require a Commander deck.")
        norm_payload = dict(payload)
        if kind == "variant":
            norm_remove = _parse_swap_rows(payload.get("remove"), "remove")
            norm_add = _parse_swap_rows(payload.get("add"), "add")
            norm_payload["remove"] = norm_remove
            norm_payload["add"] = norm_add
            base_preview = self._deck_entry(deck, sections)
            self._apply_swaps(base_preview["cards"], norm_remove, norm_add)
            if payload.get("games") is not None and payload.get("games") != "":
                norm_payload["games"] = _parse_pos_int(payload.get("games"), 30, "games")
        elif kind == "gauntlet":
            if payload.get("opponents") is not None and payload.get("opponents") != "":
                norm_payload["opponents"] = _parse_pos_int(payload.get("opponents"), 6, "opponents")
            if payload.get("games") is not None and payload.get("games") != "":
                norm_payload["games"] = _parse_pos_int(payload.get("games"), 30, "games")
        elif kind == "pod":
            from decklab.lib.forge import pods

            games = _parse_pos_int(payload.get("games"), pods.DEFAULT_GAMES, "games")
            if games not in pods.GAMES:
                games = pods.DEFAULT_GAMES
            norm_payload["games"] = games
            raw_opps = payload.get("pod_opponents")
            if raw_opps is not None and not isinstance(raw_opps, list):
                raise ValueError("pod_opponents must be a list of deck IDs.")

        run_id = f"run_{uuid.uuid4().hex[:12]}"
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        result_path = run_dir / "result.json"

        initial_summary: dict[str, Any] = {
            "deck_title": deck["title"],
            "format": deck["format"],
            "phase": "Starting Forge...",
        }
        if kind == "variant":
            initial_summary["remove"] = norm_payload["remove"]
            initial_summary["add"] = norm_payload["add"]
        elif kind == "pod":
            initial_summary["games"] = norm_payload["games"]

        stop_event = threading.Event()
        record = self.storage.create_forge_run(
            deck_id=deck_id,
            kind=kind,
            preset=preset_id if kind == "gauntlet" else str(norm_payload.get("games") or ""),
            summary=initial_summary,
            result_path=str(result_path),
            run_id=run_id,
        )

        def worker() -> None:
            try:
                if stop_event.is_set():
                    raise RuntimeError("Stopped before start.")
                if kind == "gauntlet":
                    summary, detail = self._exec_gauntlet(
                        run_id, deck, sections, presets[preset_id], norm_payload, forge_state, stop_event
                    )
                elif kind == "variant":
                    summary, detail = self._exec_variant(
                        run_id, deck, sections, norm_payload, presets, forge_state, stop_event
                    )
                else:
                    summary, detail = self._exec_pod(run_id, deck, sections, norm_payload, forge_state, stop_event)

                if self.storage.get_deck(deck_id) is not None and self.storage.get_forge_run(run_id) is not None:
                    _write_text_atomic(result_path, json.dumps(detail, indent=2, ensure_ascii=False))
                self.storage.update_forge_run(
                    run_id,
                    status="done",
                    summary=summary,
                    result_path=str(result_path),
                    finished=True,
                    expected_status="running",
                )
            except Exception as exc:  # noqa: BLE001
                common_mod = _try_import("decklab.lib.forge.common")
                stops = getattr(common_mod, "STOPS", ()) if common_mod else ()
                is_stopped = stop_event.is_set() or (stops and isinstance(exc, stops))
                self.storage.update_forge_run(
                    run_id,
                    status="stopped" if is_stopped else "error",
                    summary={
                        **initial_summary,
                        "phase": "Stopped by user." if is_stopped else "Run failed.",
                        "error": None if is_stopped else str(exc),
                    },
                    finished=True,
                    expected_status="running",
                )
            finally:
                with self._lock:
                    self._active.pop(run_id, None)

        worker_thread = threading.Thread(target=worker, name=f"decklab-companion-{run_id}", daemon=True)
        with self._lock:
            if self._stopping:
                self.storage.update_forge_run(
                    run_id,
                    status="stopped",
                    summary={**initial_summary, "phase": "Stopped on shutdown."},
                    finished=True,
                    expected_status="running",
                )
                raise RuntimeError("Deck Lab is shutting down; cannot start a new Forge run.")
            if any(live.get("deck_id") == deck_id for live in self._active.values()):
                self.storage.update_forge_run(
                    run_id,
                    status="stopped",
                    summary={**initial_summary, "phase": "Duplicate run rejected."},
                    finished=True,
                    expected_status="running",
                )
                raise ValueError("A Forge run is already active for this deck. Wait for it to finish or stop it first.")
            self._active[run_id] = {
                "stop": stop_event, "done": 0, "total": 1,
                "phase": "Starting Forge...", "deck_id": deck_id, "thread": worker_thread,
            }
        try:
            worker_thread.start()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._active.pop(run_id, None)
            self.storage.update_forge_run(
                run_id,
                status="error",
                summary={**initial_summary, "phase": "Run failed to start.", "error": str(exc)},
                finished=True,
                expected_status="running",
            )
            raise RuntimeError(f"Could not start Forge worker thread: {exc}") from None
        return self.get_run(run_id) or record

    def _exec_gauntlet(
        self,
        run_id: str,
        deck: dict[str, Any],
        sections: dict[str, Any],
        preset: dict[str, Any],
        payload: dict[str, Any],
        forge_state: dict[str, Any],
        stop_event: threading.Event,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        from decklab.lib.forge import gauntlet as forge_gauntlet

        deck_entry = self._deck_entry(deck, sections)
        self._write_run_dck(run_id, deck_entry, "subject")
        fmt = forge_gauntlet.format_of(deck_entry)
        self._update_progress(run_id, 0, 1, f"Loading {fmt} gauntlet catalogue...")
        cat = self._ensure_catalogue(fmt, forge_state.get("forge_dir"))

        playable = [d for d in (cat.get("decks") or []) if d.get("playable")]
        requested_size = int(payload.get("opponents") or preset.get("opponents", 6))
        size = max(1, min(requested_size, len(playable) or 1))
        games_each = max(1, int(payload.get("games") or preset.get("games_per_opponent", 30)))
        tiers = sorted({d.get("tier") for d in playable if d.get("tier")})
        chosen = forge_gauntlet.draw(fmt, size=size, tiers=tiers or None, seed="companion", save=True, cat=cat)
        total_games = max(1, len(chosen.get("decks") or []) * games_each)

        def on_progress(done: int, total: int, detail: Any) -> None:
            self._update_progress(run_id, done, total or total_games, f"Playing gauntlet ({done}/{total or total_games})")

        forge_gauntlet.run(
            deck_entry,
            chosen,
            budget=f"fixed:{games_each}",
            progress=on_progress,
            stop=stop_event,
            by="Deck Lab",
        )
        view = forge_gauntlet.view(deck_entry, chosen, cat=cat)
        overall = view.get("overall") or {}
        summary = {
            "deck_title": deck["title"],
            "preset": preset.get("id", "quick"),
            "games": view.get("games", 0),
            "played_opponents": view.get("played", 0),
            "total_opponents": view.get("of", 0),
            "win_rate": overall.get("rate"),
            "ci_low": overall.get("low"),
            "ci_high": overall.get("high"),
            "tally": view.get("tally") or {},
            "phase": "Completed",
        }
        return summary, view

    def _apply_swaps(
        self,
        base_cards: dict[str, list[list[Any]]],
        remove: list[list[Any]],
        add: list[list[Any]],
    ) -> dict[str, list[list[Any]]]:
        counts: dict[str, int] = {}
        for qty, name in base_cards.get("Main", []):
            counts[name] = counts.get(name, 0) + int(qty)
        out_total = 0
        in_total = 0
        for row in _parse_swap_rows(remove, "remove"):
            qty, name = row[0], row[1]
            if counts.get(name, 0) < qty:
                raise ValueError(f"Cannot remove {qty}x {name}: deck only has {counts.get(name, 0)} in Main.")
            counts[name] -= qty
            if counts[name] == 0:
                del counts[name]
            out_total += qty
        for row in _parse_swap_rows(add, "add"):
            qty, name = row[0], row[1]
            counts[name] = counts.get(name, 0) + qty
            in_total += qty
        if out_total == 0 or out_total != in_total:
            raise ValueError(f"Swaps must keep deck size equal ({out_total} out vs {in_total} in).")
        return {
            "Commander": [list(pair) for pair in base_cards.get("Commander", [])],
            "Main": [[qty, name] for name, qty in sorted(counts.items())],
        }

    def _exec_variant(
        self,
        run_id: str,
        deck: dict[str, Any],
        sections: dict[str, Any],
        payload: dict[str, Any],
        presets: dict[str, dict[str, Any]],
        forge_state: dict[str, Any],
        stop_event: threading.Event,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        from decklab.lib.forge import common as forge_common
        from decklab.lib.forge import gauntlet as forge_gauntlet
        from decklab.lib.forge import variants

        base_entry = self._deck_entry(deck, sections)
        variant_cards = self._apply_swaps(base_entry["cards"], payload.get("remove") or [], payload.get("add") or [])
        var_entry = variants.variant_entry(base_entry, variant_cards)
        self._write_run_dck(run_id, base_entry, "base")
        self._write_run_dck(run_id, var_entry, "variant")

        opp_deck_id = str(payload.get("opponent_deck_id") or "").strip()
        if opp_deck_id:
            opp_deck = self.storage.get_deck(opp_deck_id)
            if opp_deck is None:
                raise KeyError(f"Unknown opponent deck: {opp_deck_id}")
            opp_entry = self._deck_entry(opp_deck, self._parse_deck(opp_deck))
            against: Any = opp_entry
            mode: Any = int(payload.get("games") or 40)
        else:
            fmt = forge_gauntlet.format_of(base_entry)
            cat = self._ensure_catalogue(fmt, forge_state.get("forge_dir"))
            preset_key = str(payload.get("preset") or "quick").strip().lower()
            preset = presets.get(preset_key, presets["quick"])
            tiers = sorted({d.get("tier") for d in (cat.get("decks") or []) if d.get("playable") and d.get("tier")})
            chosen = forge_gauntlet.draw(
                fmt,
                size=int(preset.get("opponents", 6)),
                tiers=tiers or None,
                seed="companion",
                save=True,
                cat=cat,
            )
            against = f"gauntlet:{chosen['id']}"
            mode = int(payload.get("games") or preset.get("games_per_opponent", 30))

        def on_progress(done: int, total: int, detail: Any = None) -> None:
            if stop_event.is_set():
                raise forge_common.Stopped("Stopped")
            self._update_progress(run_id, done, total or 1, f"Playing paired swap test ({done}/{total or 1})")

        test_summary = variants.run_test(
            base_entry,
            variant_cards,
            against,
            mode=mode,
            by="Deck Lab",
            progress=on_progress,
        )
        verdict_text = variants.verdict_words(test_summary)
        latest_look = (test_summary.get("looks") or [{}])[-1]
        summary = {
            "deck_title": deck["title"],
            "verdict": test_summary.get("outcome"),
            "verdict_text": verdict_text,
            "delta": latest_look.get("delta"),
            "ci_low": latest_look.get("low"),
            "ci_high": latest_look.get("high"),
            "remove": payload.get("remove") or [],
            "add": payload.get("add") or [],
            "phase": "Completed",
        }
        return summary, test_summary

    def _exec_pod(
        self,
        run_id: str,
        deck: dict[str, Any],
        sections: dict[str, Any],
        payload: dict[str, Any],
        forge_state: dict[str, Any],
        stop_event: threading.Event,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        from decklab.lib.forge import common as forge_common
        from decklab.lib.forge import gauntlet as forge_gauntlet
        from decklab.lib.forge import pods

        subject = self._deck_entry(deck, sections)
        self._write_run_dck(run_id, subject, "seat0")
        requested_opps = [str(x).strip() for x in (payload.get("pod_opponents") or []) if str(x).strip()]
        entries = [subject]
        used_ids = {subject["id"]}

        for opp_id in requested_opps:
            if len(entries) >= 4 or opp_id in used_ids:
                continue
            saved = self.storage.get_deck(opp_id)
            if saved is not None and _engine_kind(saved.get("format", "")) == "commander":
                e = self._deck_entry(saved, self._parse_deck(saved))
                entries.append(e)
                used_ids.add(e["id"])
                continue
            found = forge_gauntlet.find(opp_id)
            if found and found[0] == "commander":
                e = forge_gauntlet._to_entry(found[1])
                entries.append(e)
                used_ids.add(e["id"])

        if len(entries) < 4:
            cat = self._ensure_catalogue("commander", forge_state.get("forge_dir"))
            for item in cat.get("decks") or []:
                if len(entries) >= 4:
                    break
                if item.get("playable") and item.get("id") not in used_ids:
                    e = forge_gauntlet._to_entry(item)
                    entries.append(e)
                    used_ids.add(e["id"])

        if len(entries) != 4:
            raise RuntimeError("Need 3 other Commander decks (saved or from the starter gauntlet) to launch a 4-player pod.")

        games = int(payload.get("games") or pods.DEFAULT_GAMES)
        if games not in pods.GAMES:
            games = pods.DEFAULT_GAMES

        def on_progress(done: int, total: int, detail: Any = None) -> None:
            if stop_event.is_set():
                raise forge_common.Stopped("Stopped")
            self._update_progress(run_id, done, total or games, f"Playing 4-player pod ({done}/{total or games})")

        pod_result = pods.run(entries, games=games, by="Deck Lab", progress=on_progress)
        by_deck = (pod_result.get("summary") or {}).get("by_deck") or {}
        seat0 = by_deck.get(subject["id"]) or {}
        ci = seat0.get("range") or [None, None]
        sides = [
            {**side, **(by_deck.get(side.get("id")) or {})}
            for side in (pod_result.get("sides") or [])
        ]
        summary = {
            "deck_title": deck["title"],
            "games": pod_result.get("completed", 0),
            "win_share": seat0.get("rate"),
            "ci_low": ci[0] if len(ci) >= 2 else None,
            "ci_high": ci[1] if len(ci) >= 2 else None,
            "sides": sides,
            "phase": "Completed",
        }
        return summary, pod_result
