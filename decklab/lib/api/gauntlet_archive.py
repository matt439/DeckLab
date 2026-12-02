"""Saved outside tests attached to the deck that actually played them.

Run notes identify the collection, deck, frozen list and matchup keys. The current
catalogue and engine can both change without changing what this archive shows.
"""
import re
from datetime import datetime

from decklab.lib import inventory

from . import gauntlet_before, gauntlet_page
from .common import ApiError

SHA = re.compile(r"[0-9a-f]{64}")
MISSING = "No saved outside test for that list and sample."


def _recreated_at(deck_id):
    """Keep a restored deck's runs; a different deck later given its ID begins a new history."""
    revisions = inventory.deck_revisions(deck_id)
    for i, rev in enumerate(revisions):
        if rev.op != "D" or i == 0:
            continue
        after = revisions[i - 1]
        if after.op == "A" and i + 1 < len(revisions):
            added = inventory.deck_revision(deck_id, after.revision)
            before = inventory.deck_revision(deck_id, revisions[i + 1].revision)
            if added and before and added.text is not None and added.text == before.text:
                continue
        return after.at.timestamp()
    return None


def _sample_ids(g, archive, fmt):
    """The recorded sample membership, independent of any current catalogue."""
    if archive == "unlabelled":
        return None
    try:
        sample = g.sample(archive)
    except ValueError:
        return None
    if sample.get("format") == fmt:
        return frozenset(deck_id for deck_id in sample["decks"] if isinstance(deck_id, str))
    return None


def view(g, entry, fmt, archive, list_sha):
    index = archive == "samples" and list_sha is None
    if not index and not (SHA.fullmatch(list_sha or "") and
                          (archive == "unlabelled" or gauntlet_page.SAMPLE_RE.fullmatch(archive))):
        raise ApiError(400, "Choose a saved sample and its tested list.")
    space = gauntlet_before._space(entry)
    aliases = set(inventory.deck_lineage(entry["id"]))
    recreated = _recreated_at(entry["id"])
    lists = g.noted(fmt, space) if index else [list_sha]
    groups = {}
    for sha in lists:
        tested = dict(entry, card_sha=sha)
        for note in g.run_notes(tested, space):
            deck = note.get("deck")
            if not isinstance(deck, dict) or deck.get("id") not in aliases:
                continue
            if deck.get("version") not in ("target", "owned"):
                continue
            if recreated is not None:
                try:
                    if datetime.fromisoformat(note["when"]).timestamp() < recreated:
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
            sample = note.get("sample") or "unlabelled"
            if sample != "unlabelled" and not (isinstance(sample, str) and gauntlet_page.SAMPLE_RE.fullmatch(sample)):
                continue
            if not index and sample != archive:
                continue
            key = (sha, sample)
            if key not in groups:
                groups[key] = {"list_sha": sha, "sample": sample, "versions": set(), "when": "",
                               "games_added": 0, "runs": 0, "keys": set(), "standard": None}
            group = groups[key]
            if isinstance(note.get("standard"), bool):
                group["standard"] = note["standard"]
            group["runs"] += 1
            group["games_added"] += max(0, int(note.get("played") or 0))
            group["when"] = max(group["when"], note.get("when") or "")
            group["versions"].add(deck["version"])
            group["keys"].update(k for k in note.get("per_opponent") or {} if isinstance(k, str) and SHA.fullmatch(k))
    if index:
        samples = []
        for group in sorted(groups.values(), key=lambda item: item["when"], reverse=True):
            group["matchups"] = len(group.pop("keys"))
            group["versions"] = sorted(group["versions"])
            group["current"] = group["list_sha"] == entry["card_sha"]
            samples.append(group)
        return {"samples": samples}
    group = groups.get((list_sha, archive))
    if group is None:
        raise ApiError(404, MISSING)
    tested = dict(entry, card_sha=list_sha)
    keep = gauntlet_page._keep(tested)
    sample_ids = _sample_ids(g, archive, fmt)
    rows, cards = [], {}
    for key in sorted(group["keys"]):
        row = g.saved_opponent(tested, key, keep, sample_ids)
        if row:
            captured = row.pop("tested_cards")
            if not cards:
                cards = captured
            rows.append(row)
    return {"list_sha": list_sha, "sample": archive, "cards": cards, "opponents": sorted(rows, key=lambda r: r["title"]),
            "unavailable": len(group["keys"]) - len(rows)}
