"""REST JSON API router for the zero-DB Deck Lab desktop app.

All routes operate solely against local SQLite storage and Deck Lab's shared
``decklab/lib/`` engines (cards, stats, decks, forge, interop).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from decklab.lib.interop import buy_carts as _buy_carts
from decklab.lib.interop import deck_export as _deck_export
from decklab.lib.interop.manabox import parse_manabox_csv
from decklab.lib.stats.formats import SUPPORTED_FORMATS, format_rules as _format_rules

from . import APP_NAME, VERSION
from .addons import AddonsManager
from .forge_runner import ForgeRunner
from .storage import SUPPORTED_CURRENCIES, CompanionStorage

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "AUD": "A$", "CAD": "C$"}
MAX_JSON_BODY = 10 * 1024 * 1024
_BOUNDARY_RE = re.compile(r"^[0-9A-Za-z'()+_,\-./:=?]{1,70}$")


def parse_multipart_upload(body: bytes, content_type: str) -> dict[str, bytes]:
    """Extract named form fields from a multipart/form-data upload."""
    if not content_type or "multipart/form-data" not in content_type.lower():
        raise ValueError("Expected multipart/form-data upload.")
    boundary = None
    for part in content_type.split(";")[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip().lower() == "boundary":
                boundary = v.strip().strip('"')
                break
    if not boundary or not _BOUNDARY_RE.fullmatch(boundary):
        raise ValueError("Invalid multipart boundary.")
    out: dict[str, bytes] = {}
    for chunk in body.split(b"--" + boundary.encode("ascii"))[1:]:
        if chunk.startswith(b"--"):
            break
        chunk = chunk.removeprefix(b"\r\n").removesuffix(b"\r\n")
        sep = chunk.find(b"\r\n\r\n")
        if sep < 0:
            continue
        m = re.search(r'name="([^"]+)"', chunk[:sep].decode("latin-1", errors="replace"))
        if m:
            out[m.group(1)] = chunk[sep + 4:]
    return out


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _json_response(payload: Any, status: int = 200) -> tuple[int, dict[str, str], bytes]:
    return status, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _parse_json(raw: bytes, limit: int = MAX_JSON_BODY) -> dict[str, Any]:
    if not raw:
        return {}
    if len(raw) > limit:
        raise ApiError(413, "Request payload is too large.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError(400, f"Invalid JSON body: {exc}") from None
    if not isinstance(data, dict):
        raise ApiError(400, "JSON body must be an object.")
    return data


def _normalize_deck_text(raw: str) -> str:
    """Normalize Moxfield, Archidekt, ManaBox, and MTGO deck text headers/markers."""
    headers = {
        "commander": "Commander", "// commander": "Commander", "companion": "Companion",
        "deck": "Deck", "main": "Deck", "mainboard": "Deck", "main deck": "Deck",
        "// mainboard": "Deck", "// deck": "Deck", "sideboard": "Sideboard", "// sideboard": "Sideboard",
    }
    sections: dict[str, list[str]] = {"Commander": [], "Companion": [], "Deck": [], "Sideboard": []}
    current, skip = "Deck", False
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if not s:
            continue
        low = s.rstrip(":").lower()
        if low in headers:
            current, skip = headers[low], False
            continue
        if low in ("maybeboard", "considering", "// maybeboard", "// considering", "tokens", "// tokens"):
            skip = True
            continue
        if skip or s.startswith("//"):
            continue
        target = "Sideboard" if s.upper().startswith("SB:") else current
        if target == "Sideboard" and s.upper().startswith("SB:"):
            s = s[3:].strip()
        s = re.sub(r"\s+\[[^\]]+\](?:\{[^}]*\})?", "", s)
        s = re.sub(r"\s+\^[^^]+\^", "", s)
        if s:
            sections[target].append(s)
    blocks = ["\n".join([sec, *sections[sec]]) for sec in ("Commander", "Companion", "Deck", "Sideboard") if sections[sec]]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _parse_deck_sections(deck_text: str):
    from decklab.lib.decks import decklist

    try:
        return decklist.parse_decklist(deck_text)
    except decklist.DecklistError:
        return decklist.parse_decklist(_normalize_deck_text(deck_text))


def _format_rules_compat(sections: dict[str, Any], fmt: str, check_legality: bool = True) -> dict[str, Any]:
    return _format_rules(sections, fmt, check_legality=check_legality)


def _export_deck_compat(sections: dict[str, Any], fmt: str, title: str = "Deck") -> dict[str, Any]:
    return _deck_export.export_deck(sections, fmt, title=title)


def _compute_missing_compat(
    decks_sections: list[tuple[str, dict[str, Any]]],
    collection_by_name: dict[str, int] | None = None,
    ignore_basics: bool = False,
) -> dict[str, Any]:
    return _buy_carts.compute_missing(
        decks_sections,
        collection_by_name=collection_by_name,
        ignore_basics=ignore_basics,
    )


def _export_buy_cart_compat(missing_items: list[dict[str, Any]], vendor: str) -> dict[str, Any]:
    res = dict(_buy_carts.export_buy_cart(missing_items, vendor))
    res.setdefault("text", res.get("content", ""))
    res.setdefault("count", res.get("item_count", 0))
    return res


class CompanionApi:
    """Routes Deck Lab desktop REST endpoints with zero PostgreSQL dependencies."""

    def __init__(
        self,
        storage: CompanionStorage,
        addons: AddonsManager,
        forge_runner: ForgeRunner,
    ):
        self.storage = storage
        self.addons = addons
        self.forge = forge_runner

    def handle(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]],
        body: bytes = b"",
        content_type: str = "",
    ) -> tuple[int, dict[str, str], bytes]:
        try:
            return self._dispatch(method.upper(), path, query, body, content_type)
        except ApiError as exc:
            return _json_response({"ok": False, "error": exc.message}, status=exc.status)
        except KeyError as exc:
            return _json_response({"ok": False, "error": str(exc).strip("'")}, status=404)
        except FileNotFoundError:
            return _json_response({"ok": False, "error": "Requested file was not found."}, status=404)
        except ValueError as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=400)
        except BlockingIOError as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=429)
        except RuntimeError as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=503)
        except OSError:
            return _json_response({"ok": False, "error": "Local file I/O error while handling request."}, status=500)
        except Exception:  # noqa: BLE001 - never drop HTTP connections on unexpected errors
            return _json_response({"ok": False, "error": "Internal server error."}, status=500)

    @staticmethod
    def _q(query: dict[str, list[str]], key: str, default: str = "") -> str:
        vals = query.get(key)
        return vals[0] if vals else default

    def _dispatch(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]],
        body: bytes,
        content_type: str,
    ) -> tuple[int, dict[str, str], bytes]:
        if method == "GET" and path == "/api/status":
            settings = self.storage.get_settings()
            return _json_response({
                "ok": True, "app": APP_NAME, "version": VERSION, "data_dir": str(self.storage.data_dir),
                "settings": settings, "supported_currencies": list(SUPPORTED_CURRENCIES),
                "supported_formats": list(SUPPORTED_FORMATS),
                "addons": self.addons.summary(settings), "counts": self.storage.counts(),
            })
        if method == "GET" and path == "/api/settings":
            return _json_response({"ok": True, "settings": self.storage.get_settings()})
        if method == "PATCH" and path == "/api/settings":
            updated = self.storage.update_settings(_parse_json(body))
            return _json_response({"ok": True, "settings": updated})

        if method == "GET" and path == "/api/cards/search":
            return self._cards_search(self._q(query, "q"), int(self._q(query, "limit", "20") or 20))
        if method == "GET" and path == "/api/cards/printings":
            return self._card_printings(self._q(query, "name"))
        if method == "GET" and path == "/api/card-image":
            return self._card_image(self._q(query, "set"), self._q(query, "number"), self._q(query, "size", "small"))

        if path.startswith("/api/decks"):
            return self._dispatch_decks(method, path, query, body)
        if path in ("/api/overlay", "/api/buylist", "/api/buylist/export"):
            return self._dispatch_buy(method, path, body, content_type)
        if path.startswith("/api/forge"):
            return self._dispatch_forge(method, path, query, body)
        if path.startswith("/api/addons"):
            return self._dispatch_addons(method, path, body)
        raise ApiError(404, f"Unknown API route: {method} {path}")

    def _dispatch_decks(self, method: str, path: str, query: dict[str, list[str]], body: bytes):
        if method == "GET" and path == "/api/decks":
            return _json_response({"ok": True, "decks": [self._deck_summary(d) for d in self.storage.list_decks()]})
        if method == "POST" and path == "/api/decks":
            return self._create_deck(_parse_json(body))
        if m := re.fullmatch(r"/api/decks/([A-Za-z0-9_-]+)", path):
            did = m.group(1)
            if method == "GET":
                deck = self.storage.get_deck(did)
                if deck is None:
                    raise KeyError(f"Unknown deck: {did}")
                return _json_response({"ok": True, "deck": self._deck_detail(deck)})
            if method == "PATCH":
                data = _parse_json(body)
                if "deck_text" in data:
                    _parse_deck_sections(str(data["deck_text"]))
                updated = self.storage.update_deck(did, **data)
                if updated is None:
                    raise KeyError(f"Unknown deck: {did}")
                return _json_response({"ok": True, "deck": self._deck_detail(updated)})
            if method == "DELETE":
                if not self.storage.delete_deck(did):
                    raise KeyError(f"Unknown deck: {did}")
                return _json_response({"ok": True, "deleted": did})
        if m := re.fullmatch(r"/api/decks/([A-Za-z0-9_-]+)/analysis", path):
            if method == "GET":
                return self._deck_analysis(
                    m.group(1),
                    currency_code=self._q(query, "currency") or self.storage.get_setting("currency", "USD"),
                    check_legality=self._q(query, "check_legality", "1") not in ("0", "false", "no"),
                )
        if m := re.fullmatch(r"/api/decks/([A-Za-z0-9_-]+)/export", path):
            if method == "GET":
                deck = self.storage.get_deck(m.group(1))
                if deck is None:
                    raise KeyError(f"Unknown deck: {m.group(1)}")
                exported = _export_deck_compat(_parse_deck_sections(deck["deck_text"]), self._q(query, "format", "moxfield"), title=deck["title"])
                if self._q(query, "json") in ("1", "true"):
                    return _json_response({"ok": True, **exported})
                return 200, {"Content-Type": exported["mime"], "Content-Disposition": f'attachment; filename="{exported["filename"]}"'}, exported["content"].encode("utf-8")
        raise ApiError(404, f"Unknown API route: {method} {path}")

    def _dispatch_buy(self, method: str, path: str, body: bytes, content_type: str):
        if path == "/api/overlay":
            if method == "GET":
                ov = self.storage.get_overlay()
                meta = None if ov is None else {k: ov[k] for k in ("filename", "imported_at", "total_copies", "unique_cards")}
                return _json_response({"ok": True, "overlay": meta})
            if method == "POST":
                return self._upload_overlay(body, content_type)
            if method == "DELETE":
                self.storage.clear_overlay()
                return _json_response({"ok": True, "overlay": None})
        if method == "POST" and path == "/api/buylist":
            return self._buylist(_parse_json(body))
        if method == "POST" and path == "/api/buylist/export":
            return self._buylist_export(_parse_json(body))
        raise ApiError(404, f"Unknown API route: {method} {path}")

    def _dispatch_forge(self, method: str, path: str, query: dict[str, list[str]], body: bytes):
        if method == "GET" and path == "/api/forge/info":
            return _json_response({"ok": True, **self.forge.info()})
        if method == "GET" and path == "/api/forge/runs":
            return _json_response({"ok": True, "runs": self.forge.list_runs(deck_id=self._q(query, "deck_id") or None)})
        if method == "POST" and path == "/api/forge/runs":
            return _json_response({"ok": True, "run": self.forge.start_run(_parse_json(body))}, status=202)
        if m := re.fullmatch(r"/api/forge/runs/([A-Za-z0-9_-]+)", path):
            if method == "GET":
                run = self.forge.get_run(m.group(1))
                if run is None:
                    raise KeyError(f"Unknown Forge run: {m.group(1)}")
                return _json_response({"ok": True, "run": run})
        if m := re.fullmatch(r"/api/forge/runs/([A-Za-z0-9_-]+)/stop", path):
            if method == "POST":
                return _json_response(self.forge.stop_run(m.group(1)))
        raise ApiError(404, f"Unknown API route: {method} {path}")

    def _dispatch_addons(self, method: str, path: str, body: bytes):
        if method == "GET" and path == "/api/addons":
            return _json_response({"ok": True, "addons": self.addons.summary()})
        if method == "POST" and path == "/api/addons/scryfall":
            return _json_response({"ok": True, "task": self.addons.start_scryfall_update(force=bool(_parse_json(body).get("force")))}, status=202)
        if method == "POST" and path == "/api/addons/forge":
            data = _parse_json(body)
            if data.get("release_url"):
                raise ApiError(400, "Custom Forge release URLs are not accepted over HTTP.")
            return _json_response({"ok": True, "task": self.addons.start_forge_install()}, status=202)
        raise ApiError(404, f"Unknown API route: {method} {path}")

    def _deck_summary(self, deck: dict[str, Any]) -> dict[str, Any]:
        count, commanders = 0, []
        try:
            sections = _parse_deck_sections(deck["deck_text"])
            count = sum(l.quantity for sec in ("Commander", "Deck") for l in sections.get(sec, []))
            commanders = [l.name for l in sections.get("Commander", [])]
        except Exception:  # noqa: BLE001
            pass
        return {
            "id": deck["id"], "title": deck["title"], "format": deck["format"], "source_url": deck["source_url"],
            "card_count": count, "commanders": commanders, "created_at": deck["created_at"], "updated_at": deck["updated_at"],
        }

    def _deck_detail(self, deck: dict[str, Any]) -> dict[str, Any]:
        sections_json: dict[str, list[dict[str, Any]]] = {}
        try:
            for sec, lines in _parse_deck_sections(deck["deck_text"]).items():
                sections_json[sec] = [
                    {"quantity": l.quantity, "name": l.name, "set": l.set, "number": l.number, "finish": l.finish, "category": l.category}
                    for l in lines
                ]
        except Exception:  # noqa: BLE001
            pass
        return {**self._deck_summary(deck), "deck_text": deck["deck_text"], "sections": sections_json}

    def _create_deck(self, data: dict[str, Any]):
        if data.get("sample"):
            return _json_response({"ok": True, "deck": self._deck_detail(self.storage.create_sample_deck())}, status=201)
        title = str(data.get("title") or "").strip()
        fmt = str(data.get("format") or "commander").strip().lower()
        source_url, notes = str(data.get("source_url") or "").strip(), []

        if source_url and not data.get("deck_text"):
            from decklab.lib import deck_link_import

            try:
                fetched = deck_link_import.fetch(source_url)
            except Exception as exc:  # noqa: BLE001
                raise ApiError(getattr(exc, "status", 400), str(exc)) from None
            if isinstance(fetched, dict) or hasattr(fetched, "get"):
                deck_text = str(fetched.get("text") or "")
                notes = list(fetched.get("notes") or [])
                title = title or str(fetched.get("title") or "").strip()
                if fetched.get("format") and str(fetched["format"]).lower() in SUPPORTED_FORMATS:
                    fmt = str(fetched["format"]).lower()
            else:
                deck_text, notes = fetched[0], list(fetched[1])
            title = title or "Imported Deck"
        elif data.get("manabox_csv"):
            parsed = parse_manabox_csv(str(data["manabox_csv"]))
            rows = []
            for it in parsed["items"]:
                row = f"{it['quantity']} {it['name']}"
                if it.get("set_code"):
                    row += f" ({it['set_code'].upper()})" + (f" {it['collector_number']}" if it.get("collector_number") else "")
                if it.get("finish") == "foil":
                    row += " *F*"
                elif it.get("finish") == "etched":
                    row += " *E*"
                rows.append(row)
            if not rows:
                raise ApiError(400, "No readable card rows were found in that CSV.")
            deck_text, notes, title = "Deck\n" + "\n".join(rows) + "\n", list(parsed.get("warnings") or []), title or "ManaBox Import"
        else:
            from decklab.lib.decks import decklist

            deck_text = str(data.get("deck_text") or "")
            if not deck_text.strip():
                raise ApiError(400, "Provide a decklist, deck URL, ManaBox CSV, or sample=true.")
            sections = _parse_deck_sections(deck_text)
            if not sections:
                raise ApiError(400, "Decklist contains no cards.")
            title = title or (sections["Commander"][0].name if sections.get("Commander") else "Untitled Deck")
            deck_text = decklist.format_decklist(sections)

        sections = _parse_deck_sections(deck_text)
        if fmt not in SUPPORTED_FORMATS:
            fmt = "commander" if sections.get("Commander") else "casual"
        deck = self.storage.create_deck(title=title, deck_text=deck_text, fmt=fmt, source_url=source_url)
        return _json_response({"ok": True, "deck": self._deck_detail(deck), "notes": notes}, status=201)

    def _deck_analysis(self, deck_id: str, *, currency_code: str, check_legality: bool):
        deck = self.storage.get_deck(deck_id)
        if deck is None:
            raise KeyError(f"Unknown deck: {deck_id}")
        sections = _parse_deck_sections(deck["deck_text"])
        fmt = deck["format"] if deck["format"] in SUPPORTED_FORMATS else "commander"
        cur = currency_code.upper() if currency_code.upper() in SUPPORTED_CURRENCIES else "USD"
        overlay = self.storage.get_overlay()
        owned_by_name = (overlay or {}).get("by_name") or {}

        from decklab.lib.card_index import fold

        ownership: dict[str, dict[str, int]] = {}
        for lines in sections.values():
            for line in lines:
                entry = ownership.setdefault(line.name, {"needed": 0, "owned": int(owned_by_name.get(fold(line.name), 0))})
                entry["needed"] += line.quantity

        if not self.addons.ensure_cards_loaded():
            return _json_response({
                "ok": True, "cards_ready": False, "deck": self._deck_detail(deck), "format": fmt,
                "ownership": ownership, "has_overlay": overlay is not None,
                "message": "Download Scryfall card data from Setup & Add-ons to view mana curve, legality, and prices.",
            })

        from decklab.lib import cards, stats

        engine_kind = "commander" if fmt in ("commander", "brawl") else "constructed"
        stats_result = stats.deck_stats(sections, engine_kind)
        rules_result = _format_rules_compat(sections, fmt, check_legality=check_legality)

        rate, rate_date = 1.0, None
        if cur != "USD":
            try:
                rate, rate_date = cards.usd_to_aud(cur)
            except Exception:  # noqa: BLE001
                cur, rate = "USD", 1.0

        card_meta: dict[str, dict[str, Any]] = {}
        total_value, priced, unpriced = 0.0, 0, 0
        for sec in ("Commander", "Companion", "Deck", "Sideboard"):
            for line in sections.get(sec, []):
                exact = cards.resolve(line.name)
                if not exact:
                    unpriced += line.quantity
                    continue
                if line.name not in card_meta:
                    c = cards.card(exact) or {}
                    unit = None
                    if line.set and line.number:
                        p = cards.printing(line.set, line.number)
                        if p and cur == "EUR" and p.get("eur") is not None:
                            unit = float(p["eur"])
                        elif p:
                            u = cards.printing_usd(line.set, line.number, line.finish)
                            unit = round(float(u) * rate, 2) if u is not None else None
                    if unit is None:
                        ch = cards.cheapest_usd(exact)
                        unit = round(float(ch[0]) * rate, 2) if ch is not None else None
                    card_meta[line.name] = {
                        "mana_cost": c.get("mana_cost") or "", "type_line": c.get("type_line") or "",
                        "cmc": c.get("cmc"), "unit_price": unit,
                    }
                uval = card_meta[line.name]["unit_price"]
                if uval is not None:
                    total_value += uval * line.quantity
                    priced += line.quantity
                else:
                    unpriced += line.quantity

        return _json_response({
            "ok": True, "cards_ready": True, "deck": self._deck_detail(deck), "format": fmt,
            "stats": stats_result, "rules": rules_result, "ownership": ownership, "has_overlay": overlay is not None,
            "card_meta": card_meta,
            "market_value": {
                "currency": cur, "symbol": CURRENCY_SYMBOLS.get(cur, f"{cur} "), "total": round(total_value, 2),
                "priced_cards": priced, "unpriced_cards": unpriced, "rate": rate, "rate_date": rate_date,
                "price_date": cards.price_date(),
            },
        })

    def _upload_overlay(self, body: bytes, content_type: str):
        filename, raw_csv = "collection.csv", body
        if "application/json" in content_type.lower():
            data = _parse_json(body)
            filename, raw_csv = str(data.get("filename") or filename), str(data.get("csv") or "")
        elif "multipart/form-data" in content_type.lower():
            parts = parse_multipart_upload(body, content_type)
            raw_csv = parts.get("file") or parts.get("csv") or b""
            if "filename" in parts:
                filename = parts["filename"].decode("utf-8", errors="replace").strip() or filename
        if not raw_csv:
            raise ApiError(400, "Collection CSV payload is empty.")
        parsed = parse_manabox_csv(raw_csv)
        saved = self.storage.set_overlay(filename, parsed["items"], parsed["by_name"], parsed["total_copies"], parsed["unique_cards"])
        return _json_response({
            "ok": True,
            "overlay": {k: saved[k] for k in ("filename", "imported_at", "total_copies", "unique_cards")},
            "warnings": parsed.get("warnings") or [],
        })

    def _buylist_sections(self, deck_ids: list[str]) -> list[tuple[str, dict[str, Any]]]:
        pairs = []
        for did in deck_ids:
            deck = self.storage.get_deck(str(did))
            if deck is None:
                raise KeyError(f"Unknown deck: {did}")
            pairs.append((deck["id"], _parse_deck_sections(deck["deck_text"])))
        if not pairs:
            raise ApiError(400, "Select at least one deck.")
        return pairs

    def _buylist(self, data: dict[str, Any]):
        pairs = self._buylist_sections(list(data.get("deck_ids") or []))
        overlay = self.storage.get_overlay()
        res = _compute_missing_compat(pairs, collection_by_name=(overlay or {}).get("by_name") or {}, ignore_basics=bool(data.get("ignore_basics")))
        return _json_response({"ok": True, "has_overlay": overlay is not None, **res})

    def _buylist_export(self, data: dict[str, Any]):
        pairs = self._buylist_sections(list(data.get("deck_ids") or []))
        overlay = self.storage.get_overlay()
        computed = _compute_missing_compat(pairs, collection_by_name=(overlay or {}).get("by_name") or {}, ignore_basics=bool(data.get("ignore_basics")))
        return _json_response({"ok": True, **_export_buy_cart_compat(computed["missing"], str(data.get("vendor") or "text"))})

    def _cards_search(self, q: str, limit: int):
        if not self.addons.ensure_cards_loaded():
            return _json_response({"ok": True, "cards_ready": False, "results": []})
        from decklab.lib import cards

        out = []
        for name in cards.search_names(q, limit=max(1, min(50, limit))):
            c, ch = cards.card(name) or {}, cards.cheapest_usd(name)
            out.append({
                "name": name, "mana_cost": c.get("mana_cost") or "", "type_line": c.get("type_line") or "",
                "cmc": c.get("cmc"), "usd": ch[0] if ch else None, "set": ch[1] if ch else None, "collector_number": ch[2] if ch else None,
            })
        return _json_response({"ok": True, "cards_ready": True, "results": out})

    def _card_printings(self, name: str):
        if not name.strip():
            raise ApiError(400, "Provide a card name.")
        if not self.addons.ensure_cards_loaded():
            return _json_response({"ok": True, "cards_ready": False, "printings": []})
        from decklab.lib import cards

        exact = cards.resolve(name)
        if not exact:
            raise KeyError(f"Unknown card: {name}")
        rows = [
            {
                "name": p.get("name") or exact, "set": p.get("set"), "set_name": p.get("set_name") or "",
                "collector_number": p.get("collector_number"), "released_at": p.get("released_at") or "",
                "rarity": p.get("rarity") or "", "scryfall_id": p.get("id") or "",
                "finishes": [f for f in (p.get("finishes") or ()) if f in ("nonfoil", "foil", "etched")],
                "usd": p.get("usd"), "usd_foil": p.get("usd_foil"), "eur": p.get("eur"), "eur_foil": p.get("eur_foil"),
                "image_small": p.get("image_small") or "",
            }
            for p in cards.printings(exact) if cards.is_paper_printing(p)
        ]
        return _json_response({"ok": True, "cards_ready": True, "name": exact, "printings": rows})

    def _card_image(self, set_code: str, number: str, size: str):
        if not set_code or not number:
            raise ApiError(400, "set and number are required.")
        if not self.addons.ensure_cards_loaded():
            raise ApiError(503, "Card index is not loaded yet.")
        from decklab.lib import cards

        path = cards.image_path(set_code, number, size="normal" if size == "normal" else "small")
        if path is None or not Path(path).is_file():
            raise ApiError(404, "No card image available.")
        return 200, {"Content-Type": "image/jpeg", "Cache-Control": "public, max-age=86400"}, Path(path).read_bytes()
