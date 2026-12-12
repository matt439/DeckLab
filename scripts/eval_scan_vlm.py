"""Evaluate local OCR/visual scan baseline vs Tier 3B VLM escalation on debug zip bundles."""
import argparse
import glob
import json
import statistics
import sys
import time
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib import (
    cards,
    scan,
    scan_burst,
    scan_capture_printing,
    scan_vlm,
    scan_vlm_resolve,
)
from decklab.lib.api import collection_scan
from decklab.lib.inventory import rules


def _ext(name):
    suf = Path(name).suffix.lower()
    return suf if suf in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"


def _gt_from_capture(cap):
    """Extract (name, set, collector_number, finish, is_floor) from recording review/outcome."""
    outcome = cap.get("outcome") or {}
    if outcome.get("status") == "failed":
        return ("", "", "", "", True)
    review = cap.get("review") or []
    identified = [r for r in review if r.get("action") == "identified"]
    if identified:
        row = identified[-1]
        return (
            row.get("name", ""),
            (row.get("set") or "").lower(),
            str(row.get("collector_number") or ""),
            (row.get("finish") or "").lower(),
            False,
        )
    if outcome.get("status") == "added":
        props = (cap.get("recognition") or {}).get("proposals") or []
        if props:
            p = props[0]
            return (
                p.get("canonical_name") or p.get("name") or "",
                (p.get("set") or "").lower(),
                str(p.get("collector_number") or ""),
                (p.get("finish") or "").lower(),
                False,
            )
    return ("", "", "", "", False)


def _load_bundles(patterns, *, limit=0, labels=None, response_rows=None, prefer_response_gt=False):
    paths = sorted({Path(p) for pat in patterns for p in glob.glob(pat)})
    captures = []
    for zpath in paths:
        stem = zpath.stem.replace("decklab-scan-debug-", "")
        sid = stem.split("-")[0][:4]
        with zipfile.ZipFile(zpath) as zf:
            rec = json.loads(zf.read("recording.json"))
            for idx, cap in enumerate(rec.get("captures") or (), start=1):
                cap_id = f"{sid}#{idx:02d}"
                pri_name = cap.get("photo_file")
                if not pri_name:
                    continue
                primary = (zf.read(pri_name), _ext(pri_name))
                alt_name = cap.get("alternate_photo_file")
                alternate = (zf.read(alt_name), _ext(alt_name)) if alt_name and alt_name in zf.namelist() else None
                gt = _gt_from_capture(cap)
                if prefer_response_gt and response_rows and cap_id in response_rows:
                    row = response_rows[cap_id]
                    if row.get("is_floor"):
                        gt = ("", "", "", "", True)
                    elif row.get("gt") and len(row["gt"]) >= 4:
                        gt = (row["gt"][0], row["gt"][1].lower(), str(row["gt"][2]), row["gt"][3].lower(), False)
                if labels and cap_id in labels:
                    lbl = labels[cap_id]
                    if not lbl:
                        gt = ("", "", "", "", True)
                    else:
                        gt = (lbl[0], lbl[1].lower(), str(lbl[2]), lbl[3].lower(), False)
                captures.append({
                    "id": cap_id,
                    "sid": sid,
                    "idx": idx,
                    "primary": primary,
                    "alternate": alternate,
                    "recorded": cap.get("recognition"),
                    "gt": gt,
                })
                if limit and len(captures) >= limit:
                    return captures
    return captures


def _load_vlm_responses(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = raw.get("rows") if isinstance(raw, dict) else raw
    out = {}
    for row in rows or ():
        cap_id = row.get("id")
        if not cap_id and row.get("sid") and row.get("idx"):
            cap_id = f"{row['sid']}#{int(row['idx']):02d}"
        if cap_id:
            out[cap_id] = row
    return out


def _assess_result(res):
    """Evaluate auto-add eligibility matching collection-scan intake rules."""
    if not isinstance(res, dict) or res.get("unread"):
        return False, None
    if res.get("symbol_state") == "unmarked":
        return False, None
    read = res.get("read") or {}
    if any(res.get(k) for k in ("frame_conflict", "name_conflict", "collector_conflict", "stamp_check")):
        return False, None
    if any(read.get(k) for k in ("language_conflict", "foil_conflict")):
        return False, None
    props = res.get("proposals") or []
    edition_props = [p for p in props if p.get("how") in scan_burst.EDITION_MATCHES]
    editions = {(p.get("set"), p.get("collector_number")) for p in edition_props}
    if len(editions) != 1:
        return False, None
    p = edition_props[0]
    card_name = p.get("canonical_name") or p.get("name") or read.get("name")
    if not card_name:
        return False, None
    strong = p.get("how") in ("art and number", scan.REFERENCE_MATCH) or (
        read.get("name_exact") is True and bool(read.get("name"))
    )
    if not strong:
        return False, None
    read_sets = [s.lower() for s in (read.get("sets") or ()) if s]
    read_nums = [str(n) for n in (read.get("numbers") or ()) if n]
    footer_codes = [c.lower() for c in (p.get("footer_codes") or [p.get("set") or ""]) if c]
    footer_num = str(p.get("footer_number") or p.get("collector_number") or "")
    if len(read_sets) != 1 or len(read_nums) != 1 or read_sets[0] not in footer_codes or read_nums[0] != footer_num:
        return False, None
    printing = cards.printing(p["set"], p["collector_number"]) or {}
    finishes = [f for f in (p.get("finishes") or printing.get("finishes") or ()) if f in rules.FINISHES]
    if len(finishes) == 1:
        sole = finishes[0]
        if (sole == "nonfoil" and read.get("foil")) or (sole in ("foil", "etched") and read.get("nonfoil")):
            return False, None
        finish = sole
    else:
        if not (p.get("language") or read.get("language")):
            return False, None
        if read.get("finish_confirmed") is not True or bool(read.get("foil")) == bool(read.get("nonfoil")):
            return False, None
        finish = scan._finish(printing or p, bool(read.get("foil")))
    return True, (card_name, (p.get("set") or "").lower(), str(p.get("collector_number") or ""), finish)


def _lopo_patch(gt_set, gt_num):
    orig_printing = cards.printing
    orig_keys = cards.named_printing_keys

    def fake_printing(set_code, collector_number):
        if (str(set_code).lower(), str(collector_number)) == (gt_set, gt_num):
            return None
        return orig_printing(set_code, collector_number)

    def fake_keys(exact):
        return [k for k in orig_keys(exact) if (k[0].lower(), str(k[1])) != (gt_set, gt_num)]

    return mock.patch.multiple("decklab.lib.cards", printing=fake_printing, named_printing_keys=fake_keys)


def _serialize_answer(answer):
    """Normalize a resolved or recorded answer dict to recognize_capture response shape."""
    if "unread" in answer and ("read" in answer and isinstance(answer["read"], dict)):
        # Ensure finish_confirmed reflects scan_burst rules cleanly after direct escalate()
        read = dict(answer["read"])
        if scan_burst.confirmed_finish(answer):
            read["finish_confirmed"] = True
        else:
            read.pop("finish_confirmed", None)
        lang = read.get("language", "")
        proposals = [dict(p, language=p.get("language") or lang) for p in (answer.get("proposals") or ())]
        return {**answer, "read": read, "proposals": proposals}
    read = answer["read"]
    return {
        "lines": answer.get("lines") or [],
        "read": {
            **{k: read.get(k) for k in ("name", "numbers", "sets", "foil", "language")},
            **{k: True for k in ("nonfoil", "foil_conflict", "language_conflict", "set_inferred_from_fraction") if read.get(k)},
            **({"finish_confirmed": True} if scan_burst.confirmed_finish(answer) else {}),
            "name_exact": read.get("name_exact") is True,
        },
        "proposals": [dict(p, language=read.get("language", "")) for p in (answer.get("proposals") or ())],
        **({"visual": answer["visual"]} if "visual" in answer else {}),
        **{k: answer[k] for k in ("selected_frame", "frame_conflict", "name_conflict", "collector_conflict", "agreed_name", "stamp_check") if k in answer},
        "message": answer.get("message", ""),
        "unread": False,
    }


def _strip_missing_catalogue_editions(answer):
    """Reflect catalogue removals (LOPO) on recorded baseline proposals before escalation."""
    props = answer.get("proposals") or []
    missing = [
        p for p in props
        if p.get("how") in scan_burst.EDITION_MATCHES and cards.printing(p.get("set"), p.get("collector_number")) is None
    ]
    if not missing:
        return answer
    read = {k: v for k, v in (answer.get("read") or {}).items() if k not in ("finish_confirmed", "foil", "nonfoil")}
    read.update(sets=[], numbers=[], foil=False)
    kept = [
        dict(p, how="name")
        for p in props
        if cards.printing(p.get("set"), p.get("collector_number")) is not None
    ]
    return {**answer, "read": read, "proposals": kept}


def _run_capture_baseline(cap, use_recorded):
    if use_recorded and isinstance(cap.get("recorded"), dict):
        return _serialize_answer(cap["recorded"])
    with mock.patch("decklab.lib.scan_vlm.enabled", return_value=False):
        return collection_scan.recognize_capture(cap["primary"], cap["alternate"])


def _run_capture_vlm(cap, *, use_recorded, vlm_row=None):
    if use_recorded and isinstance(cap.get("recorded"), dict):
        base = _strip_missing_catalogue_editions(dict(cap["recorded"]))
        base = scan_capture_printing.check_missing_source(scan_capture_printing.check_stamped_finish(base))
        if vlm_row is not None:
            parsed = vlm_row.get("parsed")
            with mock.patch("decklab.lib.scan_vlm.read_card", return_value=parsed):
                resolved = scan_vlm_resolve.escalate(cap["primary"], cap["alternate"], base, corners_fn=collection_scan._corners_for_photo)
        else:
            resolved = scan_vlm_resolve.escalate(cap["primary"], cap["alternate"], base, corners_fn=collection_scan._corners_for_photo)
        return _serialize_answer(resolved)
    if vlm_row is not None:
        with (
            mock.patch("decklab.lib.scan_vlm.enabled", return_value=True),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_row.get("parsed")),
        ):
            return collection_scan.recognize_capture(cap["primary"], cap["alternate"])
    with mock.patch("decklab.lib.scan_vlm.enabled", return_value=True):
        return collection_scan.recognize_capture(cap["primary"], cap["alternate"])


def _is_wrong(pred, gt):
    gt_name, gt_set, gt_num, gt_finish, is_floor = gt
    if is_floor:
        return True
    if not gt_name:
        return False
    p_name, p_set, p_num, p_finish = pred
    return (p_name, p_set, p_num, p_finish) != (gt_name, gt_set, gt_num, gt_finish)


def _pct(values, q):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * q)))
    return ordered[idx]


def evaluate(captures, *, use_recorded=False, response_rows=None, run_lopo=True, verbose=False):
    base_adds = base_wrong = vlm_adds = vlm_wrong = lopo_false = noncard_rej = 0
    real_total = sum(1 for c in captures if not c["gt"][4])
    base_ms, vlm_ms = [], []
    errors = []

    for cap in captures:
        row = response_rows.get(cap["id"]) if response_rows else None
        t0 = time.perf_counter()
        base_res = _run_capture_baseline(cap, use_recorded)
        base_ms.append((time.perf_counter() - t0) * 1000.0)
        b_add, b_pred = _assess_result(base_res)
        if b_add:
            base_adds += 1
            if _is_wrong(b_pred, cap["gt"]):
                base_wrong += 1
                errors.append((cap["id"], "baseline_wrong", b_pred, cap["gt"]))

        t1 = time.perf_counter()
        vlm_res = _run_capture_vlm(cap, use_recorded=use_recorded, vlm_row=row)
        elapsed_ms = (time.perf_counter() - t1) * 1000.0
        if row and isinstance(row.get("latency_ms"), (int, float)) and row["latency_ms"] > 0:
            elapsed_ms += float(row["latency_ms"])
        vlm_ms.append(elapsed_ms)
        v_add, v_pred = _assess_result(vlm_res)
        if cap["gt"][4]:
            if not v_add:
                noncard_rej += 1
            else:
                vlm_wrong += 1
                errors.append((cap["id"], "noncard_wrong", v_pred, cap["gt"]))
        elif v_add:
            vlm_adds += 1
            if _is_wrong(v_pred, cap["gt"]):
                vlm_wrong += 1
                errors.append((cap["id"], "vlm_wrong", v_pred, cap["gt"]))

        if run_lopo and cap["gt"][1] and cap["gt"][2]:
            with _lopo_patch(cap["gt"][1], cap["gt"][2]):
                lopo_res = _run_capture_vlm(cap, use_recorded=use_recorded, vlm_row=row)
            l_add, l_pred = _assess_result(lopo_res)
            if l_add:
                lopo_false += 1
                errors.append((cap["id"], "lopo_false_accept", l_pred, cap["gt"]))

        if verbose:
            print(f"{cap['id']}: gt={cap['gt']} base=({b_add}, {b_pred}) vlm=({v_add}, {v_pred})")

    return {
        "captures": len(captures),
        "real_cards": real_total,
        "non_cards": len(captures) - real_total,
        "baseline_auto_adds": base_adds,
        "baseline_wrong_adds": base_wrong,
        "vlm_auto_adds": vlm_adds,
        "vlm_wrong_adds": vlm_wrong,
        "lopo_false_accepts": lopo_false,
        "noncard_rejected": noncard_rej,
        "baseline_median_ms": round(statistics.median(base_ms), 1) if base_ms else 0.0,
        "vlm_median_ms": round(statistics.median(vlm_ms), 1) if vlm_ms else 0.0,
        "vlm_p90_ms": round(_pct(vlm_ms, 0.9), 1),
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundles", nargs="+", default=["decklab/data/decklab-scan-debug-*.zip"])
    parser.add_argument("--vlm-responses", help="Optional JSON file containing cached VLM parsed responses.")
    parser.add_argument("--labels", help="Optional JSON file mapping '<sid>#<idx>' to [name, set, number, finish] or null for non-cards.")
    parser.add_argument("--prefer-response-gt", action="store_true", help="Prefer ground-truth labels embedded in --vlm-responses.")
    parser.add_argument("--use-recorded", action="store_true", help="Use recorded baseline recognition instead of re-running live OCR.")
    parser.add_argument("--live", action="store_true", help="Invoke configured live scan_vlm server instead of offline responses.")
    parser.add_argument("--no-lopo", action="store_true", help="Skip Leave-One-Printing-Out catalogue withholding pass.")
    parser.add_argument("--limit", type=int, default=0, help="Evaluate at most N captures.")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    if not args.live and not args.vlm_responses and not scan_vlm.enabled():
        parser.error("Pass --vlm-responses PATH or enable scan_vlm with --live.")

    response_rows = _load_vlm_responses(args.vlm_responses) if args.vlm_responses and not args.live else None
    labels = json.loads(Path(args.labels).read_text(encoding="utf-8")) if args.labels else None
    captures = _load_bundles(
        args.bundles,
        limit=args.limit,
        labels=labels,
        response_rows=response_rows,
        prefer_response_gt=args.prefer_response_gt or bool(response_rows),
    )
    if not captures:
        print("No debug captures found.")
        return 1

    summary = evaluate(
        captures,
        use_recorded=args.use_recorded,
        response_rows=response_rows,
        run_lopo=not args.no_lopo,
        verbose=args.verbose,
    )
    real = max(1, summary["real_cards"])
    print(json.dumps({
        **{k: v for k, v in summary.items() if k != "errors"},
        "baseline_auto_add_rate": round(summary["baseline_auto_adds"] / real, 4),
        "vlm_auto_add_rate": round(summary["vlm_auto_adds"] / real, 4),
    }, indent=2))
    if summary["errors"]:
        for err in summary["errors"]:
            print("ERROR:", err)
    return 1 if (summary["vlm_wrong_adds"] or summary["lopo_false_accepts"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
