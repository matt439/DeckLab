"""Zero-EDHREC starter gauntlet catalogue builder.

Builds valid catalogue-commander.json and catalogue-constructed.json files matching
decklab/lib/gauntlet/catalogue.py's exact schema purely from GPL-3.0 Forge bundled decks
(res/quest/commanderprecons, res/quest/duels, res/quest/precons — folders or zip archives)
and optionally MIT-licensed MTGJSON Commander precons. Makes zero EDHREC requests.
"""
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from decklab.lib import cards, config, gauntlet

from . import CATALOGUE_FORMAT, FORMATS, catalogue, forge_source, precon_source, slug

STARTER_TIERS = {
    "commander": ("precon", "core", "upgraded"),
    "constructed": ("medium", "hard", "precon", "easy", "very hard"),
}
_ZIP_ENTRY_RE = re.compile(r"(?:^|.*/)(?:res/quest/)?(commanderprecons|duels|precons)/([^/]+\.dck)\Z", re.IGNORECASE)


def _report(progress, pct, msg):
    if progress is not None:
        progress(int(max(0, min(100, pct))), str(msg))


def _resolve_forge_dir(forge_dir=None):
    if forge_dir is not None:
        return Path(forge_dir)
    from decklab.lib.forge import presets
    detected = presets.detect_local_forge().get("forge_dir")
    if detected:
        return Path(detected)
    from decklab.lib.forge import common
    try:
        return Path(common._settings()["forge_dir"])
    except Exception:
        return Path(config.DEFAULTS["forge_dir"])


def _target_path(kind, out_path=None):
    if out_path is not None:
        return Path(out_path)
    if Path(gauntlet.DATA) != Path(config.DATA) / "gauntlet":
        return gauntlet.catalogue_path(kind)
    env_data = os.environ.get("DECKLAB_DATA_DIR")
    if env_data:
        return Path(env_data) / "gauntlet" / f"catalogue-{kind}.json"
    return gauntlet.catalogue_path(kind)


def _save_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _iter_zip_dcks(zip_path, wanted_folders):
    """Yield (folder_key, stem, rel_file, text_or_error) from .dck entries inside zip_path."""
    wanted = {f.lower() for f in wanted_folders}
    entries = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            match = _ZIP_ENTRY_RE.match(name)
            if not match:
                continue
            folder = match.group(1).lower()
            if folder not in wanted:
                continue
            filename = match.group(2)
            stem = Path(filename).stem
            rel = f"res/quest/{folder}/{filename}"
            if info.file_size > forge_source.MAX_FILE_BYTES:
                entries.append((folder, stem, rel, OSError(f"{filename} is too big to be a deck")))
                continue
            try:
                text = zf.read(info).decode("utf-8", errors="replace")
            except (OSError, zipfile.BadZipFile) as err:
                entries.append((folder, stem, rel, err))
                continue
            entries.append((folder, stem, rel, text))
    return entries


def _collect_dcks(forge_dir, subfolders):
    """Collect [(folder, stem, rel_path, text_or_exception)] for subfolders under forge_dir.
    Supports <forge_dir>/res/quest/<sub>/, <forge_dir>/<sub>/, quest zip archives, or a zip file
    passed directly as forge_dir."""
    source = Path(forge_dir)
    if source.is_file() and zipfile.is_zipfile(source):
        return _iter_zip_dcks(source, subfolders)
    if not source.is_dir():
        return []
    quest_root = source / "res" / "quest"
    if not quest_root.is_dir():
        quest_root = source
    found = []
    missing_folders = []
    for sub in subfolders:
        folder = quest_root / sub
        files = sorted(p for p in folder.glob("*.dck") if p.is_file()) if folder.is_dir() else []
        if files:
            for path in files:
                rel = f"res/quest/{sub}/{path.name}"
                try:
                    if path.stat().st_size > forge_source.MAX_FILE_BYTES:
                        raise OSError(f"{path.name} is too big to be a deck")
                    text = path.read_text(encoding="utf-8", errors="replace")
                except (OSError, UnicodeError) as err:
                    found.append((sub, path.stem, rel, err))
                else:
                    found.append((sub, path.stem, rel, text))
        else:
            sub_zip = quest_root / f"{sub}.zip"
            if sub_zip.is_file() and zipfile.is_zipfile(sub_zip):
                found.extend(_iter_zip_dcks(sub_zip, (sub,)))
            else:
                missing_folders.append(sub)
    if missing_folders:
        for candidate_zip in (quest_root / "quest.zip", source / "res" / "quest.zip", source / "quest.zip"):
            if candidate_zip.is_file() and zipfile.is_zipfile(candidate_zip):
                found.extend(_iter_zip_dcks(candidate_zip, missing_folders))
                break
    return found


def _constructed_records(forge_dir):
    records, excluded = [], []
    for folder, stem, rel, payload in _collect_dcks(forge_dir, ("duels", "precons")):
        deck_id = f"gauntlet:forge/{folder}/{slug(stem)}"
        if isinstance(payload, Exception):
            excluded.append((deck_id, f"its file couldn't be read ({payload})"))
            continue
        parsed = forge_source.parse_dck(payload)
        meta = parsed["meta"]
        if folder == "duels":
            tier = meta.get("Difficulty", "").strip().lower()
            if tier not in forge_source.DIFFICULTIES:
                excluded.append((deck_id, f"its Difficulty {tier or '(none)'!r} isn't one Deck Lab knows"))
                continue
        else:
            tier = "precon"
        title = meta.get("Title") or meta.get("Name") or stem
        cards_list = parsed["cards"]["Commander"] + parsed["cards"]["Main"]
        count = sum(qty for qty, _ in cards_list)
        problems = []
        if count < forge_source.MIN_MAIN:
            problems.append(
                f"Its main deck has {count} cards; a 60-card gauntlet deck needs at least {forge_source.MIN_MAIN}."
            )
        records.append({
            "id": deck_id,
            "title": meta.get("Name") or stem,
            "kind": "constructed",
            "tier": tier,
            "duel_title": title,
            "source": {"kind": "forge", "file": rel, "fetched": None, "rank": None, "decks": None},
            "set": meta.get("Set", ""),
            "commanders": [],
            "cards": cards_list,
            "themes": [],
            "problems": problems,
        })
    records.sort(key=lambda r: r["id"])
    return records, excluded


def _commander_forge_records(forge_dir, limit=precon_source.NEWEST):
    parsed_items, excluded = [], []
    for _, stem, rel, payload in _collect_dcks(forge_dir, ("commanderprecons",)):
        if isinstance(payload, Exception):
            excluded.append((f"gauntlet:precon/{slug(stem)}", f"its file couldn't be read ({payload})"))
            continue
        parsed = forge_source.parse_dck(payload)
        if not parsed["cards"]["Commander"]:
            excluded.append((f"gauntlet:precon/{slug(stem)}", "its file has no [Commander] section"))
            continue
        name = parsed["meta"].get("Name") or stem
        match = forge_source.NAME_RE.match(name)
        title = match[1] if match else name
        code = (match[2] if match else parsed["meta"].get("Set", "")).upper()
        year = int(match[3]) if match else 0
        parsed_items.append({
            "stem": stem,
            "title": title,
            "set": code,
            "year": year,
            "file": rel,
            "cards": parsed["cards"],
        })
    parsed_items.sort(key=lambda d: (d["year"], d["set"], d["title"]), reverse=True)
    if limit is not None:
        parsed_items = parsed_items[:limit]
    records = []
    for rank, item in enumerate(parsed_items, 1):
        stem = precon_source.mtgjson_stem(item["title"], item["set"]) if item["set"] else slug(item["stem"])
        records.append(precon_source._record(
            stem, item["title"], str(item["year"] or ""), item["file"], None, rank,
            [name for _, name in item["cards"]["Commander"]], item["cards"]["Main"], [], kind="forge",
        ))
    return records, excluded


def _card_index_info():
    """Return (has_index, card_data_date_or_None)."""
    try:
        bulk = cards.info().get("bulk") or {}
    except cards.INDEX_ERRORS:
        return False, None
    when = bulk.get("default_cards")
    return True, (when[:10] if isinstance(when, str) else None)


def _starter_limits(forge_dir):
    """Build an AI screening callable for forge_dir: uses cardsfolder.zip when present, else a
    permissive pass-through so .dck-only starter directories still produce playable entries."""
    from decklab.lib.forge import common, install

    scripts_zip = Path(forge_dir) / install.SCRIPTS_ZIP if Path(forge_dir).is_dir() else None
    index = None
    if scripts_zip is not None and scripts_zip.is_file():
        try:
            index = install._build_index(scripts_zip)
            index["remove_all_set"] = frozenset(index["remove_all"])
        except (OSError, zipfile.BadZipFile):
            index = None

    def limits(sections, kind):
        if index is None:
            return {"cannot_play": [], "unknown": [], "commander_unplayable": False,
                    "pilot": {"poor": False, "why": None}, "team_pump": None,
                    "problem": None, "games": 0, "screened": True}
        cannot, unknown = [], []
        commander_unplayable = False
        for sec, lines in (sections or {}).items():
            for line in lines:
                dck_name = common.forge_name(line.name)
                card = index["names"].get(common.norm(dck_name))
                if card is None:
                    unknown.append({"name": line.name, "qty": line.quantity})
                    if kind == "commander" and sec == "Commander":
                        commander_unplayable = True
                elif card in index["remove_all_set"]:
                    cannot.append({"name": line.name, "qty": line.quantity, "why": "script"})
                    if kind == "commander" and sec == "Commander":
                        commander_unplayable = True
        return {"cannot_play": cannot, "unknown": unknown, "commander_unplayable": commander_unplayable,
                "pilot": {"poor": False, "why": None}, "team_pump": None,
                "problem": None, "games": 0, "screened": True}

    return limits


def _fallback_entry(record, limits):
    """Build a schema-complete catalogue entry when the Scryfall card index is not yet loaded."""
    kind = record["kind"]
    if kind == "commander":
        listed = {
            "Commander": [[1, name] for name in record["commanders"]],
            "Main": [list(x) for x in record["cards"]],
        }
    else:
        listed = {"Commander": [], "Main": [list(x) for x in record["cards"]]}
    problems = list(record.get("problems") or [])
    if kind == "commander" and not record.get("commanders"):
        problems.append("A Commander deck must name at least one commander.")
    total = sum(qty for part in listed.values() for qty, _ in part)
    if kind == "commander" and total != 100:
        problems.append(f"Its list has {total} cards; a Commander deck needs 100.")
    playable = not problems
    ai_excluded = False
    if playable:
        playable = catalogue._screen(listed, kind, limits, problems)
        ai_excluded = not playable
    tagged = {
        "identity": "",
        "colours": "",
        "style": {"primary": "midrange", "tags": [], "themes": []},
        "metrics": {"cards": total, "unknown": total},
    }
    return catalogue._entry(record, listed, tagged, [], problems, playable, record["tier"], None, ai_excluded)


def build_starter_gauntlet(kind, forge_dir=None, out_path=None, progress=None, *,
                           include_mtgjson=False, limits=None):
    """Build a starter gauntlet catalogue ('commander' or 'constructed') purely from GPL-3.0
    Forge bundled decks and optionally MIT-licensed MTGJSON Commander precons (zero EDHREC).

    Writes catalogue-<kind>.json matching decklab/lib/gauntlet/catalogue.py's exact schema and
    returns {'kind': kind, 'count': int, 'path': str, 'sources': list[str]}."""
    if kind not in FORMATS:
        raise ValueError(f"kind must be one of {', '.join(FORMATS)}, not {kind!r}")
    resolved_dir = _resolve_forge_dir(forge_dir)
    _report(progress, 5, f"Scanning Forge {kind} decks...")

    records, excluded, sources = [], [], []
    if kind == "constructed":
        forge_recs, forge_excl = _constructed_records(resolved_dir)
        records.extend(forge_recs)
        excluded.extend(forge_excl)
        if forge_recs:
            sources.append("forge")
    else:
        forge_recs, forge_excl = _commander_forge_records(resolved_dir)
        records.extend(forge_recs)
        excluded.extend(forge_excl)
        if forge_recs:
            sources.append("forge")
        if include_mtgjson:
            from . import precons
            try:
                listed = precons.deck_list()
                mtg_recs, mtg_excl = precon_source._from_mtgjson(listed, precon_source.NEWEST, log=lambda *a: None)
            except (precons.PreconError, OSError):
                mtg_recs, mtg_excl = [], []
            existing_ids = {r["id"] for r in records}
            added = [r for r in mtg_recs if r["id"] not in existing_ids]
            if added:
                records.extend(added)
                sources.append("mtgjson")
            excluded.extend(mtg_excl)

    if not records:
        raise catalogue.GauntletError(f"No starter {kind} decks found in {resolved_dir}.")

    has_index, card_data = _card_index_info()
    effective_limits = limits if limits is not None else (
        catalogue.LIMITS if catalogue.LIMITS is not None else _starter_limits(resolved_dir)
    )

    decks, seen = [], set()
    total = max(1, len(records))
    for idx, record in enumerate(records, 1):
        if record["id"] in seen:
            excluded.append((record["id"], "another deck has the same id"))
            continue
        seen.add(record["id"])
        built_entry = catalogue.entry(record, effective_limits) if has_index else _fallback_entry(record, effective_limits)
        decks.append(built_entry)
        if progress is not None and (idx == total or idx % 5 == 0):
            pct = 15 + int(75 * (idx / total))
            _report(progress, pct, f"Preparing {kind} starter gauntlet ({idx}/{total})...")

    decks.sort(key=lambda d: d["id"])
    cat = {
        "format": CATALOGUE_FORMAT,
        "kind": kind,
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "card_data": card_data,
        "sha": catalogue.catalogue_sha(decks),
        "decks": decks,
        "excluded": [{"id": deck_id, "reason": reason} for deck_id, reason in excluded],
    }

    target = _target_path(kind, out_path)
    _report(progress, 95, f"Saving {target.name}...")
    _save_atomic(target, cat)
    _report(progress, 100, f"Starter {kind} gauntlet ready ({len(decks)} decks).")
    return {
        "kind": kind,
        "count": len(decks),
        "path": str(target.resolve()),
        "sources": sources,
    }
