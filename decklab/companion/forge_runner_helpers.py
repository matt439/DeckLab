"""Pure validation and atomic-write helpers for Deck Lab Simulator's Forge runner."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def parse_swap_rows(raw: Any, label: str) -> list[list[Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{label} must be a list of [quantity, card_name] rows.")
    out: list[list[Any]] = []
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            raise ValueError(f"Each {label} entry must be [quantity, card_name].")
        try:
            qty = int(row[0])
        except (TypeError, ValueError):
            raise ValueError(f"Invalid quantity in {label}: {row[0]!r}") from None
        name = str(row[1] or "").strip()
        if qty < 1 or not name:
            raise ValueError(f"Each {label} card must have a positive quantity and name.")
        out.append([qty, name])
    return out


def parse_pos_int(raw: Any, default: int, field: str) -> int:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"{field} must be a positive integer.")
    try:
        val = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a positive integer.") from None
    if val < 1:
        raise ValueError(f"{field} must be a positive integer.")
    return val


def try_import(name: str):
    try:
        return __import__(name, fromlist=["*"])
    except Exception:  # noqa: BLE001
        return None


def engine_kind(fmt: str) -> str:
    return "commander" if str(fmt or "").strip().lower() in ("commander", "brawl") else "constructed"
