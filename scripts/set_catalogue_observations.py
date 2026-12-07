"""Attach manually transcribed printed words only to matching public paper printings."""
from collections import defaultdict
import json
from pathlib import Path
import re
from uuid import UUID


DEFAULT_EVIDENCE = Path(__file__).resolve().parents[1] / "decklab/design/evidence/printed-promo-codes.jsonl"
_WORD = re.compile(r"[A-Z0-9]{2,6}")


def load_observations(path):
    rows = {}
    with Path(path).open(encoding="utf-8-sig") as source:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            printing = str(UUID(row["printing_id"]))
            if (printing in rows or not _WORD.fullmatch(row["visible_code"].upper())
                    or not row["set"] or not row["number"] or not row["oracle_id"]):
                raise ValueError(f"Invalid or duplicated printed-word observation for {printing}")
            rows[printing] = row
    return rows


def verified_word(card, evidence):
    """An observation follows the exact printing, not other cards sharing a set, name or illustration."""
    row = evidence.get(card.get("id"))
    if (row and row["set"] == card.get("set") and str(row["number"]) == card.get("collector_number")
            and row["oracle_id"] == card.get("oracle_id")):
        return row["visible_code"].lower()
    return None


def add_observations(footer, code, verified):
    if not verified:
        return footer
    by_number = defaultdict(set)
    for number, word in verified:
        by_number[number].add(word)
    exact = {number: sorted(words) for number, words in sorted(by_number.items())}
    general = sorted(set(footer["families"]))
    families = sorted({w for words in exact.values() for w in words} | set(general))
    # A lookup without a collector number may return the union. For a known
    # printing, only its measured word or a pre-existing general rule is eligible.
    return {**footer, "status": "conditional", "families": families, "general_families": general,
            "printing_families": exact,
            "note": footer["note"] + " Individual collector numbers have transcribed footer words.",
            "sources": list(dict.fromkeys([*footer["sources"],
                        *(f"https://scryfall.com/card/{code}/{n}" for n in exact)]))}
