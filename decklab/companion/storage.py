"""Zero-DB local SQLite storage for the Deck Lab companion app.

Uses Python's standard-library ``sqlite3`` database at
``<data_dir>/companion.sqlite3`` with zero PostgreSQL or ``psycopg`` coupling.
"""
from __future__ import annotations

import json
import os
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
SCAN_STATUSES = ("pending", "confirmed", "review")
SCAN_FINISHES = ("nonfoil", "foil", "etched")
SCAN_CONDITIONS = (
    "mint",
    "near_mint",
    "lightly_played",
    "moderately_played",
    "heavily_played",
    "damaged",
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "currency": "USD",
    "forge_dir": "",
    "forge_java": "",
    "lan_enabled": False,
    "tls_enabled": False,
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

CREATE TABLE IF NOT EXISTS scan_batches (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_items (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES scan_batches(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending',
    name TEXT NOT NULL DEFAULT '',
    set_code TEXT NOT NULL DEFAULT '',
    set_name TEXT NOT NULL DEFAULT '',
    collector_number TEXT NOT NULL DEFAULT '',
    finish TEXT NOT NULL DEFAULT 'nonfoil',
    quantity INTEGER NOT NULL DEFAULT 1,
    condition TEXT NOT NULL DEFAULT 'near_mint',
    language TEXT NOT NULL DEFAULT 'en',
    scryfall_id TEXT NOT NULL DEFAULT '',
    confidence TEXT NOT NULL DEFAULT 'low',
    candidates_json TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scan_items_batch ON scan_items(batch_id, created_at);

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
    """Thread-safe local SQLite store for companion decks, scans, runs, and settings."""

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
                conn.execute("PRAGMA journal_mode = WAL")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )

    # --- Settings -------------------------------------------------------------

    def get_settings(self) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
        for row in rows:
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
            elif key in ("lan_enabled", "tls_enabled"):
                cleaned[key] = bool(value)
            elif key in ("forge_dir", "forge_java"):
                cleaned[key] = str(value or "").strip()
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
        existing = self.get_deck(deck_id)
        if existing is None:
            return None
        title = existing["title"]
        fmt = existing["format"]
        source_url = existing["source_url"]
        deck_text = existing["deck_text"]
        if "title" in fields and fields["title"] is not None:
            title = " ".join(str(fields["title"]).split())[:120] or existing["title"]
        if "format" in fields and fields["format"] is not None:
            fmt = str(fields["format"]).strip().lower()
        if "source_url" in fields and fields["source_url"] is not None:
            source_url = str(fields["source_url"]).strip()
        if "deck_text" in fields and fields["deck_text"] is not None:
            deck_text = str(fields["deck_text"])
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE decks SET title = ?, format = ?, source_url = ?, deck_text = ?, updated_at = ? "
                "WHERE id = ?",
                (title, fmt, source_url, deck_text, now, deck_id),
            )
        return self.get_deck(deck_id)

    def delete_deck(self, deck_id: str) -> bool:
        with self._connect() as conn:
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
                "SELECT filename, imported_at, total_copies, unique_cards, items_json, by_name_json "
                "FROM collection_overlay WHERE id = 1"
            ).fetchone()
        if not row:
            return None
        return {
            "filename": row["filename"],
            "imported_at": row["imported_at"],
            "total_copies": row["total_copies"],
            "unique_cards": row["unique_cards"],
            "items": json.loads(row["items_json"] or "[]"),
            "by_name": json.loads(row["by_name_json"] or "{}"),
        }

    def set_overlay(
        self,
        filename: str,
        items: list[dict[str, Any]],
        by_name: dict[str, int],
        total_copies: int,
        unique_cards: int,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO collection_overlay "
                "(id, filename, imported_at, total_copies, unique_cards, items_json, by_name_json) "
                "VALUES (1, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "filename = excluded.filename, imported_at = excluded.imported_at, "
                "total_copies = excluded.total_copies, unique_cards = excluded.unique_cards, "
                "items_json = excluded.items_json, by_name_json = excluded.by_name_json",
                (
                    str(filename or "collection.csv"),
                    now,
                    int(total_copies),
                    int(unique_cards),
                    json.dumps(items, ensure_ascii=False),
                    json.dumps(by_name, ensure_ascii=False),
                ),
            )
        return self.get_overlay()  # type: ignore[return-value]

    def clear_overlay(self) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM collection_overlay WHERE id = 1")
        return cur.rowcount > 0

    # --- Scan batches & items -------------------------------------------------

    def list_scan_batches(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT b.id, b.title, b.created_at, b.updated_at, "
                "COUNT(i.id) AS item_count, "
                "COALESCE(SUM(i.quantity), 0) AS total_cards, "
                "SUM(CASE WHEN i.status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_count, "
                "SUM(CASE WHEN i.status = 'review' THEN 1 ELSE 0 END) AS review_count "
                "FROM scan_batches b LEFT JOIN scan_items i ON i.batch_id = b.id "
                "GROUP BY b.id ORDER BY b.updated_at DESC, b.created_at DESC"
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["confirmed_count"] = d["confirmed_count"] or 0
            d["review_count"] = d["review_count"] or 0
            out.append(d)
        return out

    def get_scan_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, created_at, updated_at FROM scan_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()
            if not row:
                return None
            items = conn.execute(
                "SELECT * FROM scan_items WHERE batch_id = ? ORDER BY created_at DESC",
                (batch_id,),
            ).fetchall()
        batch = dict(row)
        batch["items"] = [self._inflate_scan_item(item) for item in items]
        return batch

    def ensure_default_batch(self) -> dict[str, Any]:
        batches = self.list_scan_batches()
        if batches:
            return self.get_scan_batch(batches[0]["id"])  # type: ignore[return-value]
        today = datetime.now().strftime("%Y-%m-%d")
        return self.create_scan_batch(f"Scan Session {today}")

    def create_scan_batch(self, title: str = "") -> dict[str, Any]:
        clean = " ".join(str(title or "").split())[:100]
        if not clean:
            clean = f"Scan Session {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        bid = _new_id("batch")
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO scan_batches (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (bid, clean, now, now),
            )
        return self.get_scan_batch(bid)  # type: ignore[return-value]

    def delete_scan_batch(self, batch_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM scan_batches WHERE id = ?", (batch_id,))
        return cur.rowcount > 0

    def _inflate_scan_item(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        try:
            item["candidates"] = json.loads(item.pop("candidates_json", "[]") or "[]")
        except ValueError:
            item["candidates"] = []
        return item

    def add_scan_item(self, batch_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        iid = _new_id("scan")
        now = _utc_now()
        status = str(payload.get("status") or "review").lower()
        if status not in SCAN_STATUSES:
            status = "review"
        finish = str(payload.get("finish") or "nonfoil").lower()
        if finish not in SCAN_FINISHES:
            finish = "nonfoil"
        condition = str(payload.get("condition") or "near_mint").lower()
        if condition not in SCAN_CONDITIONS:
            condition = "near_mint"
        qty = max(1, int(payload.get("quantity") or 1))
        candidates = payload.get("candidates") or []
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM scan_batches WHERE id = ?", (batch_id,)).fetchone()
            if not exists:
                raise KeyError(f"Unknown scan batch: {batch_id}")
            conn.execute(
                "INSERT INTO scan_items "
                "(id, batch_id, status, name, set_code, set_name, collector_number, finish, quantity, "
                "condition, language, scryfall_id, confidence, candidates_json, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    iid,
                    batch_id,
                    status,
                    str(payload.get("name") or "").strip(),
                    str(payload.get("set_code") or "").strip().lower(),
                    str(payload.get("set_name") or "").strip(),
                    str(payload.get("collector_number") or "").strip(),
                    finish,
                    qty,
                    condition,
                    str(payload.get("language") or "en").strip().lower() or "en",
                    str(payload.get("scryfall_id") or "").strip(),
                    str(payload.get("confidence") or "low").strip().lower(),
                    json.dumps(candidates, ensure_ascii=False),
                    str(payload.get("note") or "").strip()[:300],
                    now,
                ),
            )
            conn.execute("UPDATE scan_batches SET updated_at = ? WHERE id = ?", (now, batch_id))
        return self.get_scan_item(iid)  # type: ignore[return-value]

    def get_scan_item(self, item_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scan_items WHERE id = ?", (item_id,)).fetchone()
        return self._inflate_scan_item(row) if row else None

    def update_scan_item(self, item_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        current = self.get_scan_item(item_id)
        if current is None:
            return None
        allowed = (
            "status", "name", "set_code", "set_name", "collector_number",
            "finish", "quantity", "condition", "language", "scryfall_id",
            "confidence", "note",
        )
        updates: dict[str, Any] = {}
        for key in allowed:
            if key not in patch:
                continue
            val = patch[key]
            if key == "status":
                val = str(val).lower()
                if val not in SCAN_STATUSES:
                    raise ValueError(f"Invalid status: {val}")
            elif key == "finish":
                val = str(val).lower()
                if val not in SCAN_FINISHES:
                    raise ValueError(f"Invalid finish: {val}")
            elif key == "condition":
                val = str(val).lower()
                if val not in SCAN_CONDITIONS:
                    raise ValueError(f"Invalid condition: {val}")
            elif key == "quantity":
                val = max(1, min(999, int(val)))
            elif key == "set_code":
                val = str(val or "").strip().lower()
            elif key == "language":
                val = str(val or "en").strip().lower() or "en"
            else:
                val = str(val or "").strip()
            updates[key] = val
        if "candidates" in patch and isinstance(patch["candidates"], list):
            updates["candidates_json"] = json.dumps(patch["candidates"], ensure_ascii=False)
        if updates:
            cols = ", ".join(f"{k} = ?" for k in updates)
            now = _utc_now()
            with self._connect() as conn:
                conn.execute(f"UPDATE scan_items SET {cols} WHERE id = ?", (*updates.values(), item_id))
                conn.execute("UPDATE scan_batches SET updated_at = ? WHERE id = ?", (now, current["batch_id"]))
        return self.get_scan_item(item_id)

    def delete_scan_item(self, item_id: str) -> bool:
        current = self.get_scan_item(item_id)
        if current is None:
            return False
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM scan_items WHERE id = ?", (item_id,))
            conn.execute("UPDATE scan_batches SET updated_at = ? WHERE id = ?", (now, current["batch_id"]))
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
        try:
            d["summary"] = json.loads(d.pop("summary_json", "{}") or "{}")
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
    ) -> dict[str, Any] | None:
        current = self.get_forge_run(run_id)
        if current is None:
            return None
        new_status = status if status is not None else current["status"]
        new_summary = summary if summary is not None else current["summary"]
        new_path = result_path if result_path is not None else current["result_path"]
        finished_at = _utc_now() if finished else current["finished_at"]
        with self._connect() as conn:
            conn.execute(
                "UPDATE forge_runs SET status = ?, summary_json = ?, result_path = ?, finished_at = ? "
                "WHERE id = ?",
                (new_status, json.dumps(new_summary, ensure_ascii=False), new_path, finished_at, run_id),
            )
        return self.get_forge_run(run_id)

    def counts(self) -> dict[str, int]:
        with self._connect() as conn:
            decks_n = conn.execute("SELECT COUNT(*) FROM decks").fetchone()[0]
            batches_n = conn.execute("SELECT COUNT(*) FROM scan_batches").fetchone()[0]
            scans_n = conn.execute("SELECT COUNT(*) FROM scan_items").fetchone()[0]
            runs_n = conn.execute("SELECT COUNT(*) FROM forge_runs").fetchone()[0]
            overlay = conn.execute("SELECT total_copies FROM collection_overlay WHERE id = 1").fetchone()
        return {
            "decks": int(decks_n),
            "scan_batches": int(batches_n),
            "scan_items": int(scans_n),
            "forge_runs": int(runs_n),
            "overlay_copies": int(overlay[0]) if overlay else 0,
        }
