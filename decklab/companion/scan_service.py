"""Precision card scanning and lossless ManaBox CSV export for Deck Lab companion.

Runs Deck Lab's OCR + visual artwork + collector-line + set-model pipeline
directly on uploaded JPEG/PNG photos (up to 6 MiB) with zero DB/psycopg coupling.
"""
from __future__ import annotations

import base64
import binascii
import csv
import io
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from .addons import AddonsManager
from .storage import CompanionStorage

MAX_PHOTO_BYTES = 6 * 1024 * 1024
MAX_BASE64_LEN = (MAX_PHOTO_BYTES * 4) // 3 + 64
_BOUNDARY_RE = re.compile(r"^[0-9A-Za-z'()+_,\-./:=?]{1,70}$")

MANABOX_COLUMNS = (
    "Name",
    "Set code",
    "Set name",
    "Collector number",
    "Foil",
    "Rarity",
    "Quantity",
    "ManaBox ID",
    "Scryfall ID",
    "Purchase price",
    "Misprint",
    "Altered",
    "Condition",
    "Language",
    "Purchase price currency",
)

_FINISH_TO_MANABOX = {
    "nonfoil": "normal",
    "normal": "normal",
    "": "normal",
    "foil": "foil",
    "etched": "etched",
}

_CONDITION_TO_MANABOX = {
    "m": "mint",
    "mint": "mint",
    "nm": "near_mint",
    "near_mint": "near_mint",
    "near mint": "near_mint",
    "lp": "lightly_played",
    "lightly_played": "lightly_played",
    "lightly played": "lightly_played",
    "mp": "moderately_played",
    "moderately_played": "moderately_played",
    "moderately played": "moderately_played",
    "hp": "heavily_played",
    "heavily_played": "heavily_played",
    "heavily played": "heavily_played",
    "dmg": "damaged",
    "damaged": "damaged",
}


def _try_import(name: str):
    try:
        return __import__(name, fromlist=["*"])
    except Exception:  # noqa: BLE001
        return None


def sniff_image(data: bytes) -> str | None:
    """Identify JPEG or PNG bytes from magic headers."""
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def validate_photo_bytes(raw: bytes) -> tuple[bytes, str]:
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ValueError("Photo data is empty.")
    data = bytes(raw)
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Photo exceeds the 6 MiB limit.")
    ext = sniff_image(data)
    if ext is None:
        raise ValueError("Photo must be a valid JPEG or PNG image.")
    return data, ext


def decode_base64_photo(encoded: str) -> tuple[bytes, str]:
    if not isinstance(encoded, str) or not encoded.strip():
        raise ValueError("Photo must be a base64-encoded JPEG or PNG.")
    text = encoded.strip()
    if "," in text and text[:40].lower().startswith("data:image/"):
        text = text.split(",", 1)[1]
    if len(text) > MAX_BASE64_LEN:
        raise ValueError("Photo exceeds the 6 MiB limit.")
    try:
        raw = base64.b64decode(text, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid base64 image payload.") from exc
    return validate_photo_bytes(raw)


def _fallback_export_manabox_csv(items: list[dict[str, Any]]) -> str:
    cards_mod = _try_import("decklab.lib.cards")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(MANABOX_COLUMNS)
    for item in items:
        set_code = str(item.get("set_code") or item.get("set") or "").strip().upper()
        number = str(item.get("collector_number") or item.get("number") or "").strip()
        name = str(item.get("name") or "").strip()
        set_name = str(item.get("set_name") or "").strip()
        scryfall_id = str(item.get("scryfall_id") or "").strip()
        rarity = str(item.get("rarity") or "").strip().lower()
        if cards_mod is not None and set_code and number:
            try:
                p = cards_mod.printing(set_code.lower(), number)
                if p:
                    name = name or str(p.get("name") or "")
                    set_name = set_name or str(p.get("set_name") or "")
                    scryfall_id = scryfall_id or str(p.get("id") or "")
                    rarity = rarity or str(p.get("rarity") or "")
            except Exception:  # noqa: BLE001
                pass
        finish_raw = str(item.get("finish") or "nonfoil").strip().lower()
        foil_col = _FINISH_TO_MANABOX.get(finish_raw, "normal")
        cond_raw = str(item.get("condition") or "near_mint").strip().lower()
        cond_col = _CONDITION_TO_MANABOX.get(cond_raw, "near_mint")
        qty = max(1, int(item.get("quantity") or 1))
        lang = str(item.get("language") or "en").strip().lower() or "en"
        misprint = "true" if item.get("misprint") else "false"
        altered = "true" if item.get("altered") else "false"
        writer.writerow([
            name,
            set_code,
            set_name,
            number,
            foil_col,
            rarity,
            str(qty),
            "",
            scryfall_id,
            "",
            misprint,
            altered,
            cond_col,
            lang,
            "",
        ])
    return buf.getvalue()


def export_batch_manabox_csv(items: list[dict[str, Any]]) -> str:
    """Serialize scan batch items into lossless 15-column ManaBox CSV."""
    manabox_mod = _try_import("decklab.lib.interop.manabox")
    if manabox_mod is not None and hasattr(manabox_mod, "export_manabox_csv"):
        try:
            return manabox_mod.export_manabox_csv(items)
        except Exception:  # noqa: BLE001
            pass
    return _fallback_export_manabox_csv(items)


class ScanService:
    """Zero-DB precision card scanner backed by Deck Lab's OCR and ML models."""

    def __init__(self, storage: CompanionStorage, addons: AddonsManager):
        self.storage = storage
        self.addons = addons
        self._scan_lock = threading.Lock()

    def _enrich_proposal(self, prop: dict[str, Any], default_finish: str, language: str) -> dict[str, Any]:
        cards_mod = _try_import("decklab.lib.cards")
        set_code = str(prop.get("set") or "").strip().lower()
        number = str(prop.get("collector_number") or "").strip()
        name = str(prop.get("canonical_name") or prop.get("name") or "").strip()
        set_name = str(prop.get("set_name") or "").strip()
        scryfall_id = str(prop.get("scryfall_id") or "").strip()
        finishes = list(prop.get("finishes") or ("nonfoil", "foil"))
        usd = None
        eur = None
        if cards_mod is not None and set_code and number:
            try:
                p = cards_mod.printing(set_code, number)
                if p:
                    set_name = set_name or str(p.get("set_name") or "")
                    scryfall_id = scryfall_id or str(p.get("id") or "")
                    paper_fin = [f for f in (p.get("finishes") or ()) if f in ("nonfoil", "foil", "etched")]
                    if paper_fin:
                        finishes = paper_fin
                    usd = p.get("usd")
                    eur = p.get("eur")
            except Exception:  # noqa: BLE001
                pass
        finish = str(prop.get("finish") or default_finish or "nonfoil").strip().lower()
        if finish not in ("nonfoil", "foil", "etched"):
            finish = "nonfoil"
        if finishes and finish not in finishes:
            finish = finishes[0]
        return {
            "name": name,
            "set_code": set_code,
            "set_name": set_name,
            "collector_number": number,
            "finish": finish,
            "finishes": finishes,
            "language": str(prop.get("language") or language or "en").strip().lower() or "en",
            "scryfall_id": scryfall_id,
            "how": str(prop.get("how") or ""),
            "usd": usd,
            "eur": eur,
        }

    def _summarize_answer(self, answer: dict[str, Any], lines: list[str]) -> dict[str, Any]:
        read = answer.get("read") or {}
        language = str(read.get("language") or "en").strip().lower() or "en"
        default_finish = "foil" if read.get("foil") else "nonfoil"
        raw_proposals = list(answer.get("proposals") or [])
        candidates = [self._enrich_proposal(p, default_finish, language) for p in raw_proposals[:16]]

        if not candidates:
            visual_names = (answer.get("visual") or {}).get("names") or []
            fallback_name = str(read.get("name") or (visual_names[0] if visual_names else "") or "").strip()
            return {
                "status": "review",
                "name": fallback_name,
                "set_code": "",
                "set_name": "",
                "collector_number": "",
                "finish": default_finish,
                "quantity": 1,
                "condition": "near_mint",
                "language": language,
                "scryfall_id": "",
                "confidence": "low",
                "candidates": [],
                "note": str(answer.get("message") or "Could not confirm printing; search or select manually."),
                "lines": lines[:30],
            }

        top = candidates[0]
        exact_hows = {"name and number", "art and number", "collector detail and reference"}
        top_exact = top["how"] in exact_hows
        second_exact = len(candidates) > 1 and candidates[1]["how"] in exact_hows
        if top_exact and not second_exact and not answer.get("name_conflict") and not answer.get("stamp_check"):
            confidence = "high"
            status = "confirmed"
        elif top["name"]:
            confidence = "medium"
            status = "review"
        else:
            confidence = "low"
            status = "review"

        return {
            "status": status,
            "name": top["name"],
            "set_code": top["set_code"],
            "set_name": top["set_name"],
            "collector_number": top["collector_number"],
            "finish": top["finish"],
            "quantity": 1,
            "condition": "near_mint",
            "language": top["language"],
            "scryfall_id": top["scryfall_id"],
            "confidence": confidence,
            "candidates": candidates,
            "note": str(answer.get("message") or ""),
            "lines": lines[:30],
        }

    def recognize_lines(self, lines: list[str]) -> dict[str, Any]:
        """Match pre-read OCR text lines against the local Scryfall card index."""
        from decklab.lib import scan

        if not self.addons.ensure_cards_loaded():
            raise RuntimeError("Scryfall card data is not downloaded yet. Download it from Setup & Add-ons first.")
        clean_lines = [str(line)[:200] for line in lines][:60]
        answer = scan.propose(clean_lines)
        return self._summarize_answer(answer, clean_lines)

    def recognize_photo(self, photo_bytes: bytes, ext: str) -> dict[str, Any]:
        """Run OCR + optional artwork/collector/set models on one validated photo."""
        from decklab.lib import scan

        if not self.addons.ensure_cards_loaded():
            raise RuntimeError("Scryfall card data is not downloaded yet. Download it from Setup & Add-ons first.")

        if not self._scan_lock.acquire(blocking=False):
            raise BlockingIOError("Another card photo is being processed right now. Try again in a moment.")
        try:
            scan_focus = _try_import("decklab.lib.scan_focus")
            scan_visual = _try_import("decklab.lib.scan_visual")
            scan_art = _try_import("decklab.lib.scan_art")
            scan_capture = _try_import("decklab.lib.scan_capture_printing")

            visual = None
            if scan_visual is not None and hasattr(scan_visual, "identify"):
                try:
                    if scan_visual.available():
                        res = scan_visual.identify(photo_bytes)
                        if res and res.get("candidates"):
                            names = []
                            for hit in res["candidates"]:
                                n = scan_visual.card_name(hit)
                                if n and n not in names:
                                    names.append(n)
                                if len(names) == 3:
                                    break
                            if names:
                                visual = {
                                    "names": names,
                                    "confidence": res.get("confidence"),
                                    "corners": res.get("corners"),
                                }
                except Exception:  # noqa: BLE001 - visual model is optional boost
                    visual = None

            with tempfile.TemporaryDirectory(prefix="decklab-cscan-") as folder:
                img_path = Path(folder) / f"card.{ext}"
                img_path.write_bytes(photo_bytes)

                def cut(raw_lines: list[str]) -> list[str]:
                    vals = [str(line)[:200] for line in list(raw_lines)]
                    return vals if len(vals) <= 60 else vals[:20] + vals[-40:]

                def review(ans: dict[str, Any]) -> list[dict[str, Any]]:
                    if scan_art is not None and hasattr(scan_art, "review_choices"):
                        try:
                            return scan_art.review_choices(photo_bytes, ans)
                        except Exception:  # noqa: BLE001
                            pass
                    return ans.get("proposals") or []

                try:
                    if scan_focus is not None and hasattr(scan_focus, "read_card"):
                        lines, answer = scan_focus.read_card(
                            img_path,
                            scan.ocr,
                            cut,
                            review,
                            corners=(visual or {}).get("corners"),
                        )
                    else:
                        lines = cut(scan.ocr(img_path))
                        answer = scan.propose(lines)
                except scan.OcrUnavailable as exc:
                    if visual and visual.get("names"):
                        lines = [visual["names"][0]]
                        answer = scan.propose(lines)
                        answer["visual"] = visual
                    else:
                        return {
                            "status": "review",
                            "name": "",
                            "set_code": "",
                            "set_name": "",
                            "collector_number": "",
                            "finish": "nonfoil",
                            "quantity": 1,
                            "condition": "near_mint",
                            "language": "en",
                            "scryfall_id": "",
                            "confidence": "low",
                            "candidates": [],
                            "note": str(exc),
                            "lines": [],
                            "unread": True,
                        }

            if visual and not answer.get("proposals") and visual.get("names"):
                answer = scan.propose([visual["names"][0]])
                answer["visual"] = visual
            if scan_capture is not None and hasattr(scan_capture, "check_stamped_finish"):
                try:
                    answer = scan_capture.check_stamped_finish(answer)
                except Exception:  # noqa: BLE001
                    pass
            return self._summarize_answer(answer, lines)
        finally:
            self._scan_lock.release()

    def scan_into_batch(
        self,
        batch_id: str,
        *,
        photo_bytes: bytes | None = None,
        ext: str | None = None,
        lines: list[str] | None = None,
    ) -> dict[str, Any]:
        if photo_bytes is not None:
            result = self.recognize_photo(photo_bytes, ext or "jpg")
        elif lines is not None:
            result = self.recognize_lines(lines)
        else:
            raise ValueError("Provide either a card photo or OCR text lines.")
        item = self.storage.add_scan_item(batch_id, result)
        return {"item": item, "lines": result.get("lines", []), "unread": bool(result.get("unread"))}


def parse_manabox_csv(raw: bytes | str) -> dict[str, Any]:
    """Parse a ManaBox (or generic MTG) CSV into items and folded name totals."""
    mb_mod = _try_import("decklab.lib.interop.manabox")
    if mb_mod is not None and hasattr(mb_mod, "parse_manabox_csv"):
        return mb_mod.parse_manabox_csv(raw)

    from decklab.lib.card_index import fold

    if isinstance(raw, bytes):
        text = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        text = text if text is not None else raw.decode("utf-8", errors="replace")
    else:
        text = raw.lstrip("\ufeff")

    lines = text.splitlines()
    delim = ","
    if lines and lines[0].lower().startswith("sep="):
        delim = lines[0][4:5] or ","
        lines = lines[1:]
    sample = "\n".join(lines[:5])
    if delim == "," and "\t" in sample and "," not in sample:
        delim = "\t"
    elif delim == "," and ";" in sample and "," not in sample:
        delim = ";"

    items: list[dict[str, Any]] = []
    by_name: dict[str, int] = {}
    warnings: list[str] = []
    total_copies = 0
    for idx, row in enumerate(csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim), 2):
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        name = norm.get("name") or norm.get("card name") or norm.get("card") or ""
        if not name:
            continue
        qty_str = norm.get("quantity") or norm.get("count") or norm.get("qty") or "1"
        try:
            qty = max(1, int(float(qty_str)))
        except ValueError:
            warnings.append(f"Row {idx}: invalid quantity {qty_str!r}, defaulted to 1.")
            qty = 1
        foil_raw = (norm.get("foil") or norm.get("finish") or norm.get("printing") or "normal").lower()
        finish = "etched" if "etch" in foil_raw else "foil" if foil_raw in ("foil", "true", "yes", "1") else "nonfoil"
        items.append({
            "name": name,
            "set_code": (norm.get("set code") or norm.get("edition code") or norm.get("set") or "").lower(),
            "collector_number": norm.get("collector number") or norm.get("card number") or norm.get("number") or "",
            "finish": finish,
            "quantity": qty,
            "scryfall_id": norm.get("scryfall id") or norm.get("scryfall_id") or "",
            "condition": norm.get("condition") or "near_mint",
            "language": (norm.get("language") or "en").lower(),
        })
        key = fold(name)
        by_name[key] = by_name.get(key, 0) + qty
        total_copies += qty
    return {
        "items": items,
        "by_name": by_name,
        "warnings": warnings,
        "total_copies": total_copies,
        "unique_cards": len(by_name),
    }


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
