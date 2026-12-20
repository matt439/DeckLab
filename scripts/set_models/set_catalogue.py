"""Build a dated catalogue of paper sets and the expansion marks their cards may show.

python -m scripts.set_models.set_catalogue --refresh --fetch-icons

The API supplies the set namespace, parentage and icon locations. Card-level bulk
records establish paper printings and frame evidence. Neither a catalog icon nor
a training hypothesis alone establishes a visible mark on an individual card.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib.card_index import _iter_jsonl
from scripts.set_models.lib.set_catalogue_codes import footer_info
from scripts.set_models.lib.set_catalogue_observations import DEFAULT_EVIDENCE, add_observations, load_observations, verified_word
from scripts.set_models.lib.set_symbol_exceptions import footer_exception, symbol_exception


DATA = ROOT / "decklab/data"
ASSETS = DATA / "set-dataset-assets"
DEFAULT_REGISTRY = ASSETS / "paper-set-catalogue.json"
API = "https://api.scryfall.com/sets"
ANATOMY = "https://magic.wizards.com/en/news/feature/anatomy-magic-card-2006-10-21"
ORDINARY = {"archenemy", "arsenal", "commander", "core", "draft_innovation", "duel_deck", "eternal",
            "expansion", "from_the_vault", "masters", "masterpiece", "planechase", "premium_deck",
            "spellbook", "starter"}
GENERIC = {"default", "star", "planeswalker"}


def _rule(status, families, note, *sources, absent=False):
    return {"status": status, "families": list(families), "can_be_absent": absent,
            "note": note, "sources": list(sources)}


def _observe(cards, evidence, cutoff):
    fallback, observations = {}, {}
    originals, stamped = set(), defaultdict(list)
    printed_words = defaultdict(list)
    for card in cards:
        code = card.get("set")
        released = card.get("released_at")
        if (not code or card.get("digital") or "paper" not in card.get("games", ())
                or (cutoff and released and released > cutoff)):
            continue
        if evidence:
            word = verified_word(card, evidence)
            if word:
                printed_words[code].append((card["collector_number"], word))
        fallback.setdefault(code, {"code": code, "name": card.get("set_name", code),
                                   "set_type": card.get("set_type", "unknown"), "released_at": None})
        if released and (not fallback[code]["released_at"] or released < fallback[code]["released_at"]):
            fallback[code]["released_at"] = released
        item = observations.setdefault(code, {"paper_printings": 0, "layouts": Counter(), "frames": Counter(),
                                               "modern_normal": 0, "modern_token": 0, "matching_parent_promos": 0,
                                               "example": card.get("scryfall_uri") or f"https://scryfall.com/sets/{code}"})
        frame, layout = card.get("frame"), card.get("layout")
        item["paper_printings"] += 1
        item["layouts"][layout] += 1
        item["frames"][frame] += 1
        modern = (frame == "2015" and card.get("lang") == "en" and (released or "") >= "2014-07-01"
                  and not card.get("oversized") and not card.get("digital"))
        if modern and layout == "normal" and not card.get("promo") and not card.get("textless"):
            item["modern_normal"] += 1
        if modern and layout in {"token", "double_faced_token", "emblem"}:
            item["modern_token"] += 1
        art, oracle = card.get("illustration_id"), card.get("oracle_id")
        if not art or not oracle or card.get("lang") != "en":
            continue
        number = card.get("collector_number", "")
        if card.get("promo") and set(card.get("promo_types", ())) & {"prerelease", "promopack"}:
            stamped[code].append((oracle, art, number.rstrip("ps")))
        else:
            originals.add((code, oracle, art, number))
    return fallback, observations, originals, stamped, printed_words


def _icon(row):
    return ((row or {}).get("icon_svg_uri") or "").split("?", 1)[0]


def _symbol_info(row, obs, parent):
    code, kind = row["code"], row.get("set_type")
    special = symbol_exception(code)
    if special:
        return special
    source = obs.get("example") or f"https://scryfall.com/sets/{code}"
    key = _icon(row).rsplit("/", 1)[-1].removesuffix(".svg")
    same_icon = parent and _icon(parent) and _icon(row) == _icon(parent)
    # A token-of-a-product can share the product's *catalogue* logo even
    # when that product reproduces other editions (Guild Kits, for example).
    ordinary_parent = parent and parent.get("set_type") in ORDINARY
    parent_rule = symbol_exception(parent["code"]) if parent else None
    parent_uses_mark = ordinary_parent and (not parent_rule or parent["code"] in parent_rule["families"])
    if same_icon and parent_uses_mark and key not in GENERIC and obs.get("matching_parent_promos"):
        return _rule("conditional", [parent["code"]], "Stamped promo and parent share the catalog icon, "
                     "card identity, illustration and base collector number.", source,
                     "https://scryfall.com/card/pfdn/30s/archmage-of-runes")
    if (same_icon and parent_uses_mark and key not in GENERIC and kind == "token"
            and set(obs.get("layouts", {})) & {"token", "double_faced_token", "emblem"}):
        return _rule("conditional", [parent["code"]], "Token card layout and identical parent icon "
                     "support this possible family. Token designs can omit the symbol.", source,
                     "https://scryfall.com/card/tfdn/31/phyrexian-goblin")
    if kind in ORDINARY and key not in GENERIC and (key or obs.get("paper_printings")):
        if kind == "masterpiece" or (parent and key and same_icon):
            return _rule("conditional", [parent["code"] if same_icon else code],
                         "The special treatment can carry this catalog family; check the individual face.",
                         source, ANATOMY)
        return _rule("own", [code], "The conventional release uses its expansion symbol. "
                     "Alternate treatments may omit it.", source, ANATOMY)
    if kind == "funny" and code in {"ugl", "unh", "ust", "und", "unf"}:
        return _rule("own", [code], "The regular Un-set printing uses its expansion symbol.", source)
    if obs.get("layouts") and set(obs["layouts"]) <= {"art_series"}:
        return _rule("unmarked", [], "Art Series cards have no ordinary front type-line symbol.", source)
    return _rule("uncertain", [], "A catalog icon or parent alone does not identify the printed mark.", source)


def build_registry(set_rows, cards, *, as_of, include_future=False, footer_evidence=None):
    """Union the official non-digital set namespace with printings explicitly marked paper."""
    cutoff = date.fromisoformat(str(as_of)).isoformat()
    api = {row["code"]: row for row in set_rows}
    bulk, observations, originals, stamped, printed_words = _observe(
        cards, footer_evidence, None if include_future else cutoff)
    sets = {}
    for code in sorted(api.keys() | bulk.keys()):
        row = api.get(code) or bulk[code]
        if row.get("digital") and code not in observations:
            continue
        released = row.get("released_at") or bulk.get(code, {}).get("released_at")
        state = ("announced" if released > cutoff else "released") if released else "undated"
        if state == "announced" and not include_future:
            continue
        parent_code = row.get("parent_set_code")
        parent = api.get(parent_code)
        obs = observations.get(code, {})
        if parent and stamped.get(code):
            obs["matching_parent_promos"] = sum((parent_code, *fields) in originals for fields in stamped[code])
        symbol = _symbol_info(row, obs, parent)
        footer = footer_exception(code) or footer_info(row, obs, parent)
        footer = add_observations(footer, code, printed_words.get(code))
        sets[code] = {"code": code, "name": row["name"], "set_type": row.get("set_type", "unknown"),
                      "parent": parent_code, "released_at": released, "release_status": state,
                      "paper_printings": obs.get("paper_printings", 0), "icon_svg_uri": row.get("icon_svg_uri"),
                      "catalogue_id": row.get("id"), "catalogue_sources": [s for s, present in
                      (("sets", code in api), ("bulk", code in bulk)) if present],
                      "symbol": {**symbol, "families": list(symbol["families"]), "sources": list(symbol["sources"])},
                      "footer": {**footer, "families": list(footer["families"]), "sources": list(footer["sources"])}}
    return {"schema": 1, "as_of": cutoff, "includes_announced": include_future, "sets": sets}


def load_registry(path=DEFAULT_REGISTRY):
    with Path(path).open(encoding="utf-8") as source:
        data = json.load(source)
    if data.get("schema") != 1 or not data.get("sets"):
        raise ValueError("Expected a schema 1 paper set catalogue")
    return data


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(data)
        except BaseException:
            handle.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _sets(data):
    parsed = json.loads(data)
    if parsed.get("object") != "list" or parsed.get("has_more") or not parsed.get("data"):
        raise ValueError("Incomplete Scryfall /sets listing")
    return parsed["data"]


def main():
    from decklab.lib import venv
    venv.activate()
    from scripts.set_models.set_symbol_icon_assets import ICON_DIR
    from scripts.set_models.lib.set_dataset_symbols import attach_symbol_assets
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sets", type=Path, default=ASSETS / "scryfall-sets.json")
    p.add_argument("--bulk", type=Path, default=DATA / "scryfall/default_cards.jsonl.gz")
    p.add_argument("--as-of", default=date.today().isoformat())
    p.add_argument("--released-only", action="store_true", help="Exclude officially announced future sets")
    p.add_argument("--refresh", action="store_true", help="Refresh the cached Scryfall /sets response")
    p.add_argument("--fetch-icons", action="store_true", help="Fetch missing standalone symbol assets")
    p.add_argument("--icon-dir", type=Path, default=ICON_DIR)
    p.add_argument("--keyrune", type=Path, default=ASSETS / "keyrune-v3.19.0")
    evidence = p.add_mutually_exclusive_group()
    evidence.add_argument("--footer-evidence", type=Path, default=DEFAULT_EVIDENCE,
                          help="Transcribed development references, matched by exact paper printing ID")
    evidence.add_argument("--no-footer-evidence", action="store_true",
                          help="Reproduce the historical catalogue without printing-specific observations")
    p.add_argument("--output", type=Path, default=DEFAULT_REGISTRY)
    args = p.parse_args()
    if args.refresh:
        req = Request(API, headers={"Accept": "application/json", "User-Agent": "DeckLab-set-catalogue/1.0"})
        with urlopen(req, timeout=30) as response:
            data = response.read(6_000_001)
        if len(data) > 6_000_000:
            raise ValueError("Unexpectedly large Scryfall /sets listing")
        _sets(data)
        _write(args.sets, data)
    if not args.sets.is_file():
        p.error("No cached Scryfall /sets listing. Use --refresh on the first run.")
    raw = args.sets.read_bytes()
    words = {} if args.no_footer_evidence else load_observations(args.footer_evidence)
    registry = build_registry(_sets(raw), _iter_jsonl(args.bulk), as_of=args.as_of,
                              include_future=not args.released_only, footer_evidence=words)
    attach_symbol_assets(registry, args.keyrune / "keyrune.css", args.keyrune / "keyrune.ttf",
                         args.icon_dir, fetch=args.fetch_icons)
    with args.bulk.open("rb") as handle:
        registry["sources"] = {"sets": API, "sets_sha256": hashlib.sha256(raw).hexdigest(),
                               "bulk_sha256": hashlib.file_digest(handle, "sha256").hexdigest()}
    if words:
        registry["sources"]["printed_footer_development"] = {
            "sha256": hashlib.sha256(args.footer_evidence.read_bytes()).hexdigest(),
            "observations": len(words), "matched_printings": sum(
                len(row["footer"].get("printing_families", {})) for row in registry["sets"].values())}
        matched = registry["sources"]["printed_footer_development"]["matched_printings"]
        print(f"Matched {matched}/{len(words)} transcribed footer observations to exact paper printings.")
    _write(args.output, (json.dumps(registry, sort_keys=True, indent=2) + "\n").encode())
    print(f"{len(registry['sets'])} paper sets in {args.output}")


if __name__ == "__main__":
    main()
