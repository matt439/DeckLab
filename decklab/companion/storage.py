"""Local SQLite storage for Deck Lab Simulator.

Persists decks, read-only collection overlay, Forge run history, and
preferences in ``<data_dir>/companion.sqlite3`` via Python's stdlib ``sqlite3``.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import configure_data_dir

SUPPORTED_CURRENCIES = ("USD", "EUR", "GBP", "AUD", "CAD")
SUPPORTED_THEMES = ("system", "light", "dark")

DEFAULT_SETTINGS: dict[str, Any] = {
    "currency": "USD",
    "forge_dir": "",
    "forge_java": "",
    "theme": "system",
}

# Built-in 100-card mono-green Commander starter list (all real Scryfall cards).
SAMPLE_COMMANDER_TITLE = "Ghalta, Primal Hunger (Sample)"
SAMPLE_COMMANDER_FORMAT = "commander"
SAMPLE_COMMANDER_TEXT = """Commander
1 Ghalta, Primal Hunger

Deck
1 Llanowar Elves
1 Elvish Mystic
1 Fyndhorn Elves
1 Arbor Elf
1 Birds of Paradise
1 Boreal Druid
1 Delighted Halfling
1 Llanowar Visionary
1 Reclamation Sage
1 Eternal Witness
1 Rhonas the Indomitable
1 Yorvo, Lord of Garenbrig
1 Steel Leaf Champion
1 Surrak, the Hunt Caller
1 Goreclaw, Terror of Qal Sisma
1 Beast Whisperer
1 Toski, Bearer of Secrets
1 Questing Beast
1 Nylea, Keen-Eyed
1 Elder Gargaroth
1 Gigantosaurus
1 Surrak and Goreclaw
1 Garruk's Packleader
1 Soul of the Harvest
1 Kogla, the Titan Ape
1 Avenger of Zendikar
1 Regal Force
1 Craterhoof Behemoth
1 End-Raze Forerunners
1 Terastodon
1 Woodfall Primus
1 Apex Altisaur
1 Sol Ring
1 Arcane Signet
1 Emerald Medallion
1 Rhonas's Monument
1 Lifecrafter's Bestiary
1 Lightning Greaves
1 Swiftfoot Boots
1 The Great Henge
1 Shadowspear
1 Skullclamp
1 Rampant Growth
1 Nature's Lore
1 Three Visits
1 Cultivate
1 Kodama's Reach
1 Farseek
1 Harmonize
1 Shamanic Revelation
1 Return of the Wildspeaker
1 Rishkar's Expertise
1 Hunter's Insight
1 Soul's Majesty
1 Traverse the Outlands
1 Overwhelming Stampede
1 Triumph of the Hordes
1 Finale of Devastation
1 Green Sun's Zenith
1 Heroic Intervention
1 Beast Within
1 Krosan Grip
1 Wrap in Vigor
1 Snakeskin Veil
1 Tamiyo's Safekeeping
1 Garruk's Uprising
1 Elemental Bond
1 Guardian Project
1 Tribute to the World Tree
1 Sylvan Library
1 Kenrith's Transformation
1 Song of the Dryads
1 Castle Garenbrig
1 Rogue's Passage
1 Mosswort Bridge
1 Reliquary Tower
1 Nykthos, Shrine to Nyx
1 Boseiju, Who Endures
1 Yavimaya, Cradle of Growth
1 War Room
19 Forest
"""


_ALLOWED_JAVA_NAMES = frozenset({"java", "java.exe", "javaw.exe"})


def _validate_local_path_setting(key: str, raw: Any) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{key} contains invalid control characters.")
    if value.startswith(("\\\\", "//")):
        raise ValueError(f"{key} must be a local path, not a network/UNC path.")
    parts = [p for p in value.replace("\\", "/").split("/") if p]
    if ".." in parts:
        raise ValueError(f"{key} must not contain '..' path traversal segments.")
    if key == "forge_java":
        leaf = parts[-1].lower() if parts else ""
        if leaf not in _ALLOWED_JAVA_NAMES:
            raise ValueError("forge_java must point to java, java.exe, or javaw.exe.")
    return value


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT 'commander',
    source_url TEXT NOT NULL DEFAULT '',
    deck_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_overlay (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    filename TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL DEFAULT '',
    total_copies INTEGER NOT NULL DEFAULT 0,
    unique_cards INTEGER NOT NULL DEFAULT 0,
    items_json TEXT NOT NULL DEFAULT '[]',
    by_name_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS forge_runs (
    id TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    preset TEXT NOT NULL DEFAULT '',
    summary_json TEXT NOT NULL DEFAULT '{}',
    result_path TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_forge_runs_deck ON forge_runs(deck_id, started_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
"""


class CompanionStorage:
    """Thread-safe local SQLite store for Deck Lab decks, collection overlay, Forge runs, and settings."""

    def __init__(self, data_dir: str | Path | None = None):
        self.data_dir = configure_data_dir(data_dir)
        self.db_path = self.data_dir / "companion.sqlite3"
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connect(self):
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=15.0)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA foreign_keys = ON")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._init_db_once()
        except sqlite3.DatabaseError:
            with self._lock:
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                for suffix in ("", "-wal", "-shm"):
                    candidate = Path(f"{self.db_path}{suffix}")
                    if candidate.exists():
                        backup = Path(f"{self.db_path}.corrupt-{stamp}{suffix}")
                        try:
                            candidate.replace(backup)
                        except OSError:
                            candidate.unlink(missing_ok=True)
            self._init_db_once()

    def _init_db_once(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            check = conn.execute("PRAGMA quick_check").fetchone()
            if check is None or str(check[0]).lower() != "ok":
                raise sqlite3.DatabaseError(f"SQLite quick_check failed: {check!r}")
            conn.executescript(_SCHEMA_SQL)
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )
            # Reconcile any runs left 'running' from a previous crash or abrupt exit.
            conn.execute(
                "UPDATE forge_runs SET status = 'stopped', finished_at = ? "
                "WHERE status = 'running'",
                (_utc_now(),),
            )

    # --- Settings -------------------------------------------------------------

    def get_settings(self) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
        for row in rows:
            if row["key"] not in DEFAULT_SETTINGS:
                continue
            try:
                out[row["key"]] = json.loads(row["value_json"])
            except ValueError:
                pass
        return out

    def get_setting(self, key: str, default: Any = None) -> Any:
        settings = self.get_settings()
        return settings.get(key, default)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for key, value in patch.items():
            if key not in DEFAULT_SETTINGS:
                raise ValueError(f"Unknown setting: {key}")
            if key == "currency":
                code = str(value or "USD").strip().upper()
                if code not in SUPPORTED_CURRENCIES:
                    raise ValueError(f"Currency must be one of {', '.join(SUPPORTED_CURRENCIES)}")
                cleaned[key] = code
            elif key == "theme":
                theme = str(value or "system").strip().lower()
                if theme not in SUPPORTED_THEMES:
                    raise ValueError(f"Theme must be one of {', '.join(SUPPORTED_THEMES)}")
                cleaned[key] = theme
            elif key in ("forge_dir", "forge_java"):
                cleaned[key] = _validate_local_path_setting(key, value)
        if cleaned:
            with self._connect() as conn:
                for key, value in cleaned.items():
                    conn.execute(
                        "INSERT INTO settings (key, value_json) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                        (key, json.dumps(value)),
                    )
        return self.get_settings()

    # --- Decks ----------------------------------------------------------------

    def list_decks(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, format, source_url, deck_text, created_at, updated_at "
                "FROM decks ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_deck(self, deck_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, format, source_url, deck_text, created_at, updated_at "
                "FROM decks WHERE id = ?",
                (deck_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_deck(
        self,
        title: str,
        deck_text: str,
        fmt: str = "commander",
        source_url: str = "",
        deck_id: str | None = None,
    ) -> dict[str, Any]:
        clean_title = " ".join(str(title or "").split())[:120] or "Untitled Deck"
        clean_fmt = str(fmt or "commander").strip().lower()
        now = _utc_now()
        did = deck_id or _new_id("deck")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO decks (id, title, format, source_url, deck_text, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (did, clean_title, clean_fmt, str(source_url or "").strip(), str(deck_text or ""), now, now),
            )
        return self.get_deck(did)  # type: ignore[return-value]

    def update_deck(self, deck_id: str, **fields: Any) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, format, source_url, deck_text, created_at, updated_at "
                "FROM decks WHERE id = ?",
                (deck_id,),
            ).fetchone()
            if row is None:
                return None
            title = row["title"]
            fmt = row["format"]
            source_url = row["source_url"]
            deck_text = row["deck_text"]
            if "title" in fields and fields["title"] is not None:
                title = " ".join(str(fields["title"]).split())[:120] or row["title"]
            if "format" in fields and fields["format"] is not None:
                fmt = str(fields["format"]).strip().lower()
            if "source_url" in fields and fields["source_url"] is not None:
                source_url = str(fields["source_url"]).strip()
            if "deck_text" in fields and fields["deck_text"] is not None:
                deck_text = str(fields["deck_text"])
            now = _utc_now()
            conn.execute(
                "UPDATE decks SET title = ?, format = ?, source_url = ?, deck_text = ?, updated_at = ? "
                "WHERE id = ?",
                (title, fmt, source_url, deck_text, now, deck_id),
            )
            updated = conn.execute(
                "SELECT id, title, format, source_url, deck_text, created_at, updated_at "
                "FROM decks WHERE id = ?",
                (deck_id,),
            ).fetchone()
            return dict(updated) if updated else None

    def delete_deck(self, deck_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM forge_runs WHERE deck_id = ?", (deck_id,))
            cur = conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
        return cur.rowcount > 0

    def create_sample_deck(self) -> dict[str, Any]:
        return self.create_deck(
            title=SAMPLE_COMMANDER_TITLE,
            deck_text=SAMPLE_COMMANDER_TEXT,
            fmt=SAMPLE_COMMANDER_FORMAT,
        )

    # --- Collection overlay (read-only ManaBox drop-in) -----------------------

    def get_overlay(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT filename, imported_at, total_copies, unique_cards, by_name_json "
                "FROM collection_overlay WHERE id = 1"
            ).fetchone()
        if not row:
            return None
        try:
            by_name = json.loads(row["by_name_json"] or "{}")
            if not isinstance(by_name, dict):
                by_name = {}
        except ValueError:
            by_name = {}
        return {
            "filename": row["filename"],
            "imported_at": row["imported_at"],
            "total_copies": row["total_copies"],
            "unique_cards": row["unique_cards"],
            "by_name": by_name,
        }

    def set_overlay(
        self,
        filename: str,
        items: list[dict[str, Any]],
        by_name: dict[str, int],
        total_copies: int,
        unique_cards: int,
    ) -> dict[str, Any]:
        del items  # items_json is write-only legacy schema column; avoid serializing 50k items.
        now = _utc_now()
        clean_filename = str(filename or "collection.csv")
        clean_total = int(total_copies)
        clean_unique = int(unique_cards)
        clean_by_name = dict(by_name) if isinstance(by_name, dict) else {}
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO collection_overlay "
                "(id, filename, imported_at, total_copies, unique_cards, items_json, by_name_json) "
                "VALUES (1, ?, ?, ?, ?, '[]', ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "filename = excluded.filename, imported_at = excluded.imported_at, "
                "total_copies = excluded.total_copies, unique_cards = excluded.unique_cards, "
                "items_json = excluded.items_json, by_name_json = excluded.by_name_json",
                (
                    clean_filename,
                    now,
                    clean_total,
                    clean_unique,
                    json.dumps(clean_by_name, ensure_ascii=False),
                ),
            )
        return {
            "filename": clean_filename,
            "imported_at": now,
            "total_copies": clean_total,
            "unique_cards": clean_unique,
            "by_name": clean_by_name,
        }

    def clear_overlay(self) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM collection_overlay WHERE id = 1")
        return cur.rowcount > 0

    # --- Forge runs -----------------------------------------------------------

    def create_forge_run(
        self,
        deck_id: str,
        kind: str,
        preset: str = "",
        summary: dict[str, Any] | None = None,
        result_path: str = "",
        run_id: str | None = None,
    ) -> dict[str, Any]:
        rid = run_id or _new_id("run")
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO forge_runs "
                "(id, deck_id, kind, status, preset, summary_json, result_path, started_at, finished_at) "
                "VALUES (?, ?, ?, 'running', ?, ?, ?, ?, '')",
                (
                    rid,
                    deck_id,
                    kind,
                    str(preset or ""),
                    json.dumps(summary or {}, ensure_ascii=False),
                    str(result_path or ""),
                    now,
                ),
            )
        return self.get_forge_run(rid)  # type: ignore[return-value]

    def _inflate_run(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        raw_summary = d.pop("summary_json", "{}") or "{}"
        try:
            parsed = json.loads(raw_summary)
            d["summary"] = parsed if isinstance(parsed, dict) else {}
        except ValueError:
            d["summary"] = {}
        return d

    def get_forge_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM forge_runs WHERE id = ?", (run_id,)).fetchone()
        return self._inflate_run(row) if row else None

    def list_forge_runs(self, deck_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if deck_id:
                rows = conn.execute(
                    "SELECT * FROM forge_runs WHERE deck_id = ? ORDER BY started_at DESC LIMIT ?",
                    (deck_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM forge_runs ORDER BY started_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [self._inflate_run(row) for row in rows]

    def update_forge_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        summary: dict[str, Any] | None = None,
        result_path: str | None = None,
        finished: bool = False,
        expected_status: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM forge_runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                return None
            current = self._inflate_run(row)
            if expected_status is not None and current["status"] != expected_status:
                return current
            new_status = status if status is not None else current["status"]
            new_summary = summary if summary is not None else current["summary"]
            new_path = result_path if result_path is not None else current["result_path"]
            finished_at = _utc_now() if finished else current["finished_at"]
            if expected_status is not None:
                cur = conn.execute(
                    "UPDATE forge_runs SET status = ?, summary_json = ?, result_path = ?, finished_at = ? "
                    "WHERE id = ? AND status = ?",
                    (
                        new_status,
                        json.dumps(new_summary, ensure_ascii=False),
                        new_path,
                        finished_at,
                        run_id,
                        expected_status,
                    ),
                )
                if cur.rowcount == 0:
                    fresh = conn.execute("SELECT * FROM forge_runs WHERE id = ?", (run_id,)).fetchone()
                    return self._inflate_run(fresh) if fresh else None
            else:
                conn.execute(
                    "UPDATE forge_runs SET status = ?, summary_json = ?, result_path = ?, finished_at = ? "
                    "WHERE id = ?",
                    (new_status, json.dumps(new_summary, ensure_ascii=False), new_path, finished_at, run_id),
                )
            updated = conn.execute("SELECT * FROM forge_runs WHERE id = ?", (run_id,)).fetchone()
            return self._inflate_run(updated) if updated else None

    def counts(self) -> dict[str, int]:
        with self._connect() as conn:
            decks_n = conn.execute("SELECT COUNT(*) FROM decks").fetchone()[0]
            runs_n = conn.execute("SELECT COUNT(*) FROM forge_runs").fetchone()[0]
            overlay = conn.execute("SELECT total_copies FROM collection_overlay WHERE id = 1").fetchone()
        return {
            "decks": int(decks_n),
            "forge_runs": int(runs_n),
            "overlay_copies": int(overlay[0]) if overlay else 0,
        }
