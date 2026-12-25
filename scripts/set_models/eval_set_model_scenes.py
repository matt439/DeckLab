"""Run the scanner's set classifiers on invented full-card scenes with known corners.

    python -m scripts.set_models.eval_set_model_scenes --models decklab/data/set-models --cases 48

Draws complete fronts from geometric shapes, modern or serif type and Keyrune glyphs.
Verified catalogue icon masks can also supply the printed geometry. The
expanded suite includes black/white old frames, lower type lines, fully and
partly clipped cues, erroneous detector corners and a detector miss. In the
exact, mild and severe corner comparisons the JPEG bytes are identical.
`--cases 0` exercises all raw classes; an invented literal with no verified
physical mapping has a null set in the report. Nothing is sampled from the
training archives, card reference images, inventory or photographs.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import random
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from decklab.lib import venv

venv.activate()
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from decklab.lib.scan import set_crops, set_model
from decklab.lib.scan.eval import set_resolve as scan_sets
from scripts.set_models.lib.set_eval_geometry import corner_error, estimated_corners
from scripts.set_models.lib import set_eval_geometry
from scripts.set_models.set_symbol_icon_assets import load_icon_mask


CARD = (1000, 1395)
DATA = ROOT / "decklab/data"
CONDITIONS = ("clear", "code_glare", "symbol_glare", "motion", "low_resolution", "obscured", "absent")
UNKNOWN = "_unreadable"
GEOMETRY = ("corners_mild", "corners_severe", "clip_half_symbol", "clip_half_code", "clip_symbol", "clip_footer", "clip_both",
            "miss_scene", "miss_guide", "miss_clipped", "miss_background")
CORE_UNMARKED = {"lea", "leb", "2ed", "3ed", "4ed", "5ed", "ced", "cei", "sum"}
EARLY_EXPANSIONS = {"arn", "atq", "leg", "drk", "fem", "hml", "ice", "all", "mir", "vis", "wth", "tmp", "sth"}


@dataclass(frozen=True)
class Scene:
    physical: str
    code: str | None
    glyph: str | None
    group: str
    layout: str = "modern"
    border: str = "black"


@lru_cache(maxsize=32)
def typeface(size):
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=12)
def classic_typeface(size):
    for name in ("times.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return typeface(size)


def select_marks(metadata, seed, limit):
    """Cover shared set codes plus classes that have only one of the two cues."""
    codes = {label for label in metadata["code"]["labels"] if not label.startswith("_")}
    if metadata["code"].get("catalogue_sha256"):
        by_code = {}
        for literal, aliases in sorted(metadata["code"]["aliases"].items()):
            if literal not in codes:
                continue
            for product in aliases:
                if product not in by_code or product == literal:
                    by_code[product] = literal
    else:
        by_code = {code: code for code in codes}
    by_set = {code: glyph for glyph, aliases in metadata["symbol"]["aliases"].items()
              if not glyph.startswith("_") for code in aliases}
    groups = {"both": [], "code_only": [], "symbol_only": []}
    for code in sorted(set(by_code) | set(by_set)):
        group = "both" if code in by_code and code in by_set else ("code_only" if code in by_code else "symbol_only")
        groups[group].append((code, by_code.get(code), by_set.get(code), group))
    rng = random.Random(seed)
    for entries in groups.values():
        rng.shuffle(entries)
    marks = []
    while len(marks) < limit and any(groups.values()):
        for group in ("both", "both", "both", "both", "code_only", "symbol_only"):
            if groups[group] and len(marks) < limit:
                marks.append(groups[group].pop())
    return marks


def scene_list(meta, seed, limit, suite):
    sampled = [Scene(*mark) for mark in select_marks(meta, seed, limit)]
    if suite == "modern-v3":
        return sampled
    # These controls are additional to the randomly selected mark classes.
    # Identical front geometry is intentional for the Alpha/Beta ambiguity.
    extra = [Scene(s, None, None, "core_unmarked", frame, border)
             for s, frame, border in (("lea", "1993", "black"), ("leb", "1993", "black"),
                                      ("2ed", "1993", "white"), ("3ed", "1993", "white"),
                                      ("4ed", "1993", "white"), ("5ed", "1997", "white"))]
    by_set = {code: g for g, aliases in meta["symbol"]["aliases"].items() if not g.startswith("_") for code in aliases}
    for s in ("arn", "atq", "leg", "tmp"):
        if s in by_set:
            extra.append(Scene(s, None, by_set[s], "classic_mark", "1997" if s == "tmp" else "1993"))
    if "arn" in by_set:
        extra.append(Scene("chr", None, by_set["arn"], "reproduced_mark", "1993", "white"))
    both = [s for s in sampled if s.code and s.glyph]
    extra.extend(Scene(s.physical, s.code, s.glyph, "lower_type_line", "bottom") for s in both[:3])
    if limit == sys.maxsize:
        for task in ("symbol", "code"):
            rendered = {s.glyph if task == "symbol" else s.code for s in sampled + extra}
            for label in meta[task]["labels"]:
                if label in rendered or label.startswith("_"):
                    continue
                aliases = meta[task].get("aliases", {}).get(label, ())
                if aliases:
                    extra.append(Scene(aliases[0], label if task == "code" else None,
                                       label if task == "symbol" else None, "alternate_printed_family"))
                else:
                    # An invented literal or catalog-only icon exercises the
                    # raw classifier without asserting it was printed by a set.
                    extra.append(Scene("", label if task == "code" else None,
                                       label if task == "symbol" else None, "unmapped_mark_control"))
    # Symbol-only examples that represent early expansions also use their old
    # type strip and artist credit instead of a modern collector block.
    drawn = []
    for s in sampled:
        if s.physical == "5ed" and s.glyph:
            drawn.append(Scene("5ed", None, s.glyph, "fifth_mark_exception", "1997", "white"))
        elif s.physical in EARLY_EXPANSIONS and not s.code:
            drawn.append(Scene(s.physical, s.code, s.glyph, s.group, "1993"))
        else:
            drawn.append(s)
    return drawn + extra


def glyph_ink(glyph, glyph_font):
    if glyph.startswith("svg-"):
        return load_icon_mask(glyph)
    char = chr(int(glyph, 16))
    box = glyph_font.getbbox(char)
    ink = Image.new("L", (box[2] - box[0], box[3] - box[1]))
    ImageDraw.Draw(ink).text((-box[0], -box[1]), char, font=glyph_font, fill=255)
    return ink


def make_front(code, glyph, glyph_font, seed, *, absent=False, printed_dot=True):
    rng = random.Random(seed)
    edge = tuple(rng.randint(10, 30) for _ in range(3))
    frame = rng.choice(((77, 85, 133), (108, 79, 54), (66, 108, 91), (115, 86, 120)))
    paper = tuple(rng.randint(197, 232) for _ in range(3))
    im = Image.new("RGB", CARD, edge)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((28, 27, 972, 1289), radius=32, fill=frame)
    draw.rounded_rectangle((47, 56, 951, 146), radius=25, fill=paper, outline=edge, width=5)
    draw.text((73, 76), f"Prism Study {rng.randrange(10, 100)}", font=typeface(44), fill=edge)
    draw.rectangle((61, 157, 939, 768), fill=(84, 102, 120), outline=edge, width=5)
    for _ in range(28):
        points = [(rng.randint(67, 932), rng.randint(167, 759)) for _ in range(3)]
        draw.polygon(points, fill=tuple(rng.randrange(50, 212) for _ in range(3)))
    top = rng.randint(774, 788)
    bottom = top + rng.randint(65, 78)
    draw.rounded_rectangle((46, top, 952, bottom), radius=16, fill=paper, outline=edge, width=5)
    draw.text((70, top + 12), "Artifact Creature", font=typeface(33), fill=edge)
    draw.rectangle((60, bottom + 10, 940, 1237), fill=paper, outline=edge, width=6)
    draw.text((84, bottom + 48), "Rotate the painted rings.", font=typeface(38), fill=edge)

    boxes = {}
    if glyph:
        ink = glyph_ink(glyph, glyph_font)
        ink = ImageOps.contain(ink, (rng.randint(55, 68), rng.randint(39, 46)), Image.Resampling.LANCZOS)
        left = rng.randint(907, 918) - ink.width
        y = (top + bottom - ink.height) // 2
        skin = rng.choice(((33, 30, 37), (122, 116, 127), (152, 113, 46), (160, 78, 38)))
        if not absent:
            im.paste(edge, (left + 1, y + 1), ink)
            im.paste(skin, (left, y), ink)
            boxes["symbol"] = (left, y, left + ink.width + 1, y + ink.height + 1)
    foot_x = rng.randint(58, 68)
    colour = tuple(rng.randint(213, 245) for _ in range(3))
    foot = typeface(rng.randint(20, 23))
    draw.text((foot_x, 1302), f"U {rng.randrange(1000):04}", anchor="lt", font=foot, fill=colour)
    if code and not absent:
        y = rng.randint(1330, 1336)
        word = code.upper()
        box = draw.textbbox((foot_x, y), word, anchor="lt", font=foot)
        draw.text((foot_x, y), word, anchor="lt", font=foot, fill=colour)
        if printed_dot:
            # Aileron's bundled Latin subset can render U+2022 as a missing
            # character box. Draw the actual small separator at its baseline.
            dot_x, dot_y = box[2]+6, y+(box[3]-box[1])//2
            draw.ellipse((dot_x-2, dot_y-2, dot_x+2, dot_y+2), fill=colour)
            draw.text((dot_x+8, y), "EN", anchor="lt", font=foot, fill=colour)
        else:
            draw.text((box[2] + 5, y), "• EN", anchor="lt", font=foot, fill=colour)
        boxes["code"] = box
    return np.asarray(im), boxes


def scene_front(scene, glyph_font, seed, absent=False, *, printed_dot=True):
    if scene.layout == "modern":
        return make_front(scene.code, scene.glyph, glyph_font, seed, absent=absent, printed_dot=printed_dot)
    if scene.layout == "bottom":
        front, marks = make_front(scene.code, scene.glyph, glyph_font, seed, absent=absent, printed_dot=printed_dot)
        image = Image.fromarray(front)
        # Invented full-bleed illustration with a lower type bar and footer.
        offset = 400
        image.paste(image.crop((46, 149, 953, 774)).resize((907, 625+offset)), (46, 149))
        image.paste(Image.fromarray(front[773:875, 46:953]), (46, 773+offset))
        if "symbol" in marks:
            l, t, r, b = marks["symbol"]
            marks["symbol"] = (l, t+offset, r, b+offset)
        return np.asarray(image), marks

    rng = random.Random(seed)
    edge = (229, 225, 219) if scene.border == "white" else (21, 20, 23)
    stock = rng.choice(((139, 164, 184), (142, 158, 127), (179, 148, 129), (166, 159, 146)))
    paper = rng.choice(((218, 209, 178), (215, 216, 204), (220, 204, 185)))
    im = Image.new("RGB", CARD, edge)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((39, 38, 960, 1354), radius=24, fill=stock)
    # Some earlier frames have visibly mottled cardstock in the footer and
    # unboxed type line. Other cases keep the smoother paper and sparse fibres.
    if seed % 3:
        ny, nx = 1317, 922
        texture_rng = np.random.default_rng(seed)
        coarse = texture_rng.normal(0, 7, (96, 66)).astype(np.float32)
        fine = texture_rng.normal(0, 2.1, (ny, nx)).astype(np.float32)
        field = cv.resize(coarse, (nx, ny), interpolation=cv.INTER_CUBIC) + fine
        tinted = np.clip(np.float32(stock) + field[..., None], 0, 255).astype(np.uint8)
        mask = Image.new("L", (nx, ny))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, nx-1, ny-1), radius=24, fill=255)
        im.paste(Image.fromarray(tinted), (39, 38), mask)
    for _ in range(2800):
        x, y = rng.randrange(50, 952), rng.randrange(51, 1340)
        delta = rng.randrange(-15, 16)
        draw.line((x, y, x+rng.randrange(2, 13), y+1), fill=tuple(c+delta for c in stock))
    draw.text((74, 68), "Prism Familiar", font=classic_typeface(48), fill=(25, 24, 21))
    draw.rectangle((69, 152, 933, 774), fill=(72, 95, 107), outline=(38, 36, 32), width=6)
    for _ in range(28):
        points = [(rng.randint(77, 926), rng.randint(160, 767)) for _ in range(3)]
        draw.polygon(points, fill=tuple(rng.randrange(54, 195) for _ in range(3)))
    draw.text((78, 787), "Summon Familiar", font=classic_typeface(40), fill=(24, 22, 18))
    draw.rectangle((69, 850, 933, 1247), fill=paper, outline=(42, 40, 36), width=5)
    draw.text((95, 884), "Rotate the painted rings.", font=classic_typeface(39), fill=(46, 39, 29))
    draw.text((500, 1299), "Illus. Prism Studio", anchor="mm", font=classic_typeface(25), fill=(38, 31, 25))
    if scene.layout == "1997" or scene.physical == "4ed":
        year = "1997" if scene.layout == "1997" else "1995"
        draw.text((500, 1330), f"© {year}  Prism Studio", anchor="mm", font=classic_typeface(17), fill=(38, 31, 25))
    marks = {}
    if scene.glyph and not absent:
        ink = ImageOps.contain(glyph_ink(scene.glyph, glyph_font), (60, 42), Image.Resampling.LANCZOS)
        left, top = 918-ink.width, 809-ink.height//2
        im.paste((31, 28, 27), (left, top), ink)
        marks["symbol"] = (left, top, left+ink.width, top+ink.height)
    return np.asarray(im), marks


def cue_slots(scene, boxes):
    """Prospective printable areas even when a real mark is deliberately absent."""
    y = {"bottom": 1202, "1993": 809, "1997": 809}.get(scene.layout, 815)
    return {"code": boxes.get("code", (56, 1328, 131, 1355)),
            "symbol": boxes.get("symbol", (846, y-23, 924, y+23))}


def slot_geometry(quad, reported, boxes):
    """Visible fraction and overlap of the true versus supplied ROI on the sensor."""
    w, h = CARD
    source = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
    transform = cv.getPerspectiveTransform(source, np.float32(quad))
    estimate = cv.getPerspectiveTransform(source, np.float32(reported)) if reported is not None else None
    sensor = np.float32(((0, 0), (1, 0), (1, 1), (0, 1)))
    result = {}
    for cue, (x, y, right, bottom) in boxes.items():
        roi = np.float32([[(x, y), (right, y), (right, bottom), (x, bottom)]])
        true = cv.perspectiveTransform(roi, transform)[0]
        area = cv.contourArea(true)
        common, _ = cv.intersectConvexConvex(true, sensor)
        overlap = None
        if estimate is not None:
            predicted = cv.perspectiveTransform(roi, estimate)[0]
            shared, _ = cv.intersectConvexConvex(true, predicted)
            overlap = round(shared / max(area + cv.contourArea(predicted) - shared, 1e-10), 5)
        result[cue] = {"in_frame": round(min(1., common / max(1e-10, area)), 5), "supplied_roi_iou": overlap}
    return result


def render_camera(front, boxes, condition, seed, *, slots=None):
    rng = random.Random(seed)
    src = front.copy()
    if condition in ("code_glare", "symbol_glare"):
        cue = condition.split("_")[0]
        if cue in boxes:
            left, top, right, bottom = boxes[cue]
            halfband = max(1., (right - left) * .12)
            patch = src[top-3:bottom+4, left-4:right+5]
            yy, xx = np.ogrid[:patch.shape[0], :patch.shape[1]]
            distance = xx - 4 - (right - left) * .48 - (yy - patch.shape[0] / 2) * .19
            alpha = (.985 * np.exp(-.5 * (distance / halfband)**2))[..., None]
            patch[:] = np.rint(patch * (1 - alpha) + 253 * alpha).astype(np.uint8)
    if condition == "obscured":
        for left, top, right, bottom in (boxes if slots is None else slots).values():
            src[top-3:bottom+4, left-3:right+4] = (245, 246, 249)

    width, height = 880, 1160
    corners = np.float32(((70, 62), (807, 70), (802, 1093), (73, 1090)))
    corners += np.float32([(rng.uniform(-19, 19), rng.uniform(-18, 18)) for _ in corners])
    if condition in ("clip_symbol", "clip_both", "miss_clipped"):
        corners[:, 0] += .26 * width
    if condition in ("clip_footer", "clip_both", "miss_clipped"):
        corners[:, 1] += .16 * height
    if condition == "miss_guide" or (condition == "miss_background" and seed % 2 == 0):
        corners = np.float32(((0, 0), (830, 0), (830, 1158), (0, 1158)))
        width, height = 830, 1158
    w, h = CARD
    source = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
    if condition in ("clip_half_symbol", "clip_half_code"):
        task = condition.removeprefix("clip_half_")
        x, y, right, bottom = slots[task]
        center = np.float32([[[(x+right)/2, (y+bottom)/2]]])
        point = cv.perspectiveTransform(center, cv.getPerspectiveTransform(source, corners))[0, 0]
        boundary = width if task == "symbol" else 0
        corners[:, 0] += boundary - point[0]
    transform = cv.getPerspectiveTransform(source, corners)
    rgb = cv.warpPerspective(src, transform, (width, height), borderValue=(59, 32, 48))
    if condition == "miss_background":
        # Empty table, ruled paper, envelope or empty sleeve. Include card-
        # shaped guide crops to exercise the fallback even without a detector.
        rgb[:] = tuple(rng.randrange(85, 172) for _ in range(3))
        style = seed % 4
        if style == 1:
            for y in range(14, height, 23):
                cv.line(rgb, (0, y), (width-1, y+3), (127, 137, 152), 1)
        if style == 2:
            cv.rectangle(rgb, (43, 90), (width-55, height-124), (202, 191, 166), -1)
            cv.polylines(rgb, [np.int32(((43, 90), (width//2, height//2), (width-55, 90)))],
                         False, (142, 130, 112), 4)
        if style == 3:
            cv.rectangle(rgb, (66, 54), (width-85, height-68), (88, 89, 111), -1)
            cv.rectangle(rgb, (72, 61), (width-92, height-75), (120, 122, 144), 3)
    quality = 92
    if condition == "low_resolution":
        rgb = cv.resize(rgb, (350, 461), interpolation=cv.INTER_AREA)
        rgb = cv.GaussianBlur(rgb, (3, 3), .65)
        noise = np.random.default_rng(seed).normal(0, 2.8, (*rgb.shape[:2], 1))
        rgb = np.clip(rgb.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        quality = 62
    elif condition == "motion":
        rgb = cv.filter2D(rgb, -1, np.eye(5, dtype=np.float32) / 5)
        quality = 77
    ok, encoded = cv.imencode(".jpg", cv.cvtColor(rgb, cv.COLOR_RGB2BGR), [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Could not encode mock card scene")
    quad = (corners / np.float32((width, height))).tolist()
    shape = rgb.shape[1], rgb.shape[0]
    mode = "missing" if condition.startswith("miss_") else condition.removeprefix("corners_")
    estimated = estimated_corners(quad, mode if mode in {"missing", "mild", "severe"} else "exact", seed, shape)
    if condition.startswith("clip_"):
        estimated = np.clip(quad, 0, 1).tolist()  # detector could only report the visible polygon
    geometry = {"quad": quad if condition != "miss_background" else None, "reported": estimated,
                "error": corner_error(quad, estimated, shape), "image_size": shape,
                "slots": slot_geometry(quad, estimated, slots or boxes)}
    if condition == "miss_background":
        geometry["slots"] = {k: {"in_frame": 0, "supplied_roi_iou": None} for k in (slots or boxes)}
    return encoded.tobytes(), estimated, geometry


def known_candidates(scene, registry, meta):
    """Invent same-title, same-art sibling records. No private or real deck reads."""
    sets = {"lea", "leb", "2ed", "3ed", "4ed", "5ed", "6ed", "arn", "chr", "m15"}
    if scene.physical:
        sets.add(scene.physical)
    if scene.glyph:
        sets.update(meta["symbol"].get("aliases", {}).get(scene.glyph, ()))
        sets.update(meta["symbol"].get("catalogue_matches", {}).get(scene.glyph, ()))
    if scene.code:
        sets.update(meta["code"].get("aliases", {}).get(scene.code, ()))
        sets.update(meta["code"].get("catalogue_matches", {}).get(scene.code, ()))
    rows = {}
    for code in sorted(sets):
        color = "white" if code in {"2ed", "3ed", "4ed", "5ed", "chr"} else "black"
        rows[code, "1"] = {"set": code, "collector_number": "1", "name": "Prism Familiar",
                           "illustration_id": "mock-art", "lang": "en", "games": ["paper"],
                           "border_color": color, "frame": "1993" if code in CORE_UNMARKED else "2015"}
    rows["5ed", "2"] = {**rows["5ed", "1"], "collector_number": "2", "lang": "zhs"}
    # The same resolver backs the standalone set picker, including an
    # unrestricted manual catalogue when no usable identification is available.
    entries = {code: registry[code] for code in sets if code in registry}
    return rows, entries


def physical_candidates(candidates, entries, evidence, states, args, observed=None):
    supported = set_model.promote([], candidates, evidence, {"illustration_id": "mock-art"},
                                  observed=observed, registry=entries)
    unmarked = []
    if states.get("symbol") == "absent":
        unmarked = set_model.unmarked_printings(candidates, {"illustration_id": "mock-art"}, directory=args.models)
    standalone = scan_sets.result(entries, evidence, states, observed)
    return {"mark_printings": [list(k) for k in supported], "unmarked_printings": [list(k) for k in unmarked],
            "set_suggestions": [r["code"] for r in standalone["suggestions"]],
            "unverified_catalogue_matches": [r["code"] for r in standalone.get("catalogue_matches", ())],
            "catalogue_choices": len(standalone["catalogue"])}


def cue_truth(mark, condition, slot):
    if condition == "miss_background":
        return "no_card"
    if .01 < slot["in_frame"] < .99 and mark and condition != "absent":
        return "partial_mark"
    if slot["in_frame"] < .99:
        return "clipped"
    if condition == "obscured":
        return "obscured"
    return "mark" if mark and condition != "absent" else "empty"


def geometry_summary(rows, conditions):
    coverage = {}
    for condition in conditions:
        group = [row for row in rows if row["condition"] == condition]
        errors = [r["geometry"]["error"] for r in group if r["geometry"]["error"] is not None]
        data = {"cases": len(group), "reported_quad": len(errors),
                "mean_corner_error": float(np.mean(errors)) if errors else None,
                "p95_corner_error": float(np.percentile(errors, 95)) if errors else None}
        for task in ("code", "symbol"):
            clipped = [r for r in group if r[task]["truth"] == "clipped"]
            data[task + "_clipped"] = len(clipped)
            data[task + "_partially_visible_marks"] = sum(r[task]["truth"] == "partial_mark" for r in group)
            data[task + "_claimed_blank_on_clipped"] = sum(r[task]["state"] == "absent" for r in clipped)
        coverage[condition] = data
    return coverage


def physical_choice_counts(rows, conditions):
    """Report inclusion, ambiguity and abstention for the simulated known-name roster."""
    totals = {condition: Counter() for condition in conditions}
    for row in rows:
        if not row["set"] or (row["condition"] == "absent" and row["group"] != "core_unmarked"):
            continue  # invented literals and artificially erased marks have no physical set target
        choices = row["candidates"]["set_suggestions"]
        kept = row["set"] in choices
        totals[row["condition"]].update({"cases": 1, "contains_true_set": int(kept),
                                         "single_correct": int(kept and len(choices) == 1),
                                         "multiple_including_true": int(kept and len(choices) > 1),
                                         "wrong_only": int(bool(choices) and not kept), "no_suggestions": int(not choices)})
    return totals


def paired_changes(clear, view, counts):
    """Follow baseline-recognized cues through the same front's capture variants."""
    for task in ("code", "symbol"):
        first, current = clear[task], view[task]
        out = counts[task]
        if first["truth"] == "mark" and first["state"] == "present" and first["top"] == first["target"]:
            out["clear_correct"] += 1
            if current["truth"] in {"mark", "partial_mark"}:
                out["still_visible"] += 1
                out["still_visible_correct"] += current["state"] == "present" and current["top"] == current["target"]
            else:
                out["now_missing_or_obscured"] += 1
                out["false_blank_after_mark_hidden"] += current["state"] == "absent" and current["truth"] != "empty"
        if first["truth"] == "empty" and first["state"] == "absent":
            out["clear_absence_recognized"] += 1
            if current["truth"] == "empty":
                out["empty_still_visible"] += 1
                out["absence_retained"] += current["state"] == "absent"
            else:
                out["empty_slot_now_hidden"] += 1
                out["false_blank_after_empty_slot_hidden"] += current["state"] == "absent"


def evaluate(args):
    if not set_model.available(args.models):
        raise ValueError(f"Could not load the trained code and symbol models in {args.models}")
    meta = {task: json.loads((args.models / f"{task}.json").read_text(encoding="utf8")) for task in ("code", "symbol")}
    glyph_font = ImageFont.truetype(str(args.font), 110)
    scenes = scene_list(meta, args.seed, args.cases or sys.maxsize, args.suite)
    if not scenes:
        raise ValueError("The two metadata files contain no visible labels")
    catalogue = args.models / "paper-set-catalogue.json"
    cat_doc = json.loads(catalogue.read_text(encoding="utf8")) if catalogue.is_file() else None
    registry = cat_doc["sets"] if cat_doc else {}
    if cat_doc is not None:
        meta = {task: set_model._bind_catalogue(dict(m), args.models, task) for task, m in meta.items()}
    bundle_files = [args.models / f"{task}.{ext}" for task in ("code", "symbol") for ext in ("onnx", "json")]
    if catalogue.is_file():
        bundle_files.append(catalogue)
    dependencies = sorted({Path(scan_sets.__file__), Path(set_eval_geometry.__file__),
                           *Path(set_crops.__file__).parent.glob("set_*.py")})
    paths = [*bundle_files, *dependencies, Path(__file__), args.font]
    legacy_font = classic_typeface(25)
    legacy_path = Path(legacy_font.path) if isinstance(legacy_font.path, (str, Path)) else None
    if legacy_path:
        paths.append(legacy_path)
    start_hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    conditions = CONDITIONS + (GEOMETRY if args.suite == "expanded" else ())
    totals = {condition: {task: Counter() for task in ("code", "symbol")} for condition in conditions}
    mapped = {condition: {task: Counter() for task in ("code", "symbol")} for condition in conditions}
    paired = {condition: {task: Counter() for task in ("code", "symbol")} for condition in conditions}
    ambiguity = {condition: Counter() for condition in conditions}
    rows = []
    quiet = Counter({"obscured": 0, "absent": 0})
    for index, scene in enumerate(scenes):
        seed = args.seed + index
        # The two early black-core controls show literally identical pixels;
        # their targets differ only in which physical edition the test declares.
        if scene.group == "core_unmarked" and scene.physical in {"lea", "leb"}:
            seed = args.seed + 104729
        front, boxes = scene_front(scene, glyph_font, seed, printed_dot=args.suite == "expanded")
        candidates, entries = known_candidates(scene, registry, meta)
        for condition in conditions:
            if condition == "absent":
                pixels, positions = scene_front(scene, glyph_font, seed, absent=True, printed_dot=args.suite == "expanded")
            else:
                pixels, positions = front, boxes
            slots = cue_slots(scene, positions) if args.suite == "expanded" else positions
            photo, corners, geometry = render_camera(pixels, positions, condition, seed, slots=slots)
            predictions, models, empty_slots = set_model._predict(photo, corners, args.models)
            evidence, states, observed = set_model.classify_scores(predictions, models, empty_slots)
            routed = physical_candidates(candidates, entries, evidence, states, args, observed)
            row = {"set": scene.physical or None, "group": scene.group, "layout": scene.layout, "border": scene.border,
                   "condition": condition, "geometry": geometry, "candidates": routed}
            if condition in ("obscured", "absent") and not evidence:
                quiet[condition] += 1
            if scene.group == "core_unmarked":
                counts = ambiguity[condition]
                suggestions = set(routed["set_suggestions"])
                counts["cases"] += 1
                counts["suggested_ground_truth"] += scene.physical in suggestions
                counts["both_alpha_beta_suggested"] += {"lea", "leb"} <= suggestions
                counts["incorrectly_single"] += len(suggestions) == 1
                counts["no_supported_suggestion"] += not suggestions
                counts["simplified_chinese_fifth_in_blank_printings"] += ["5ed", "2"] in routed["unmarked_printings"]
            for task, mark in (("code", scene.code), ("symbol", scene.glyph)):
                slot = geometry["slots"].get(task, {"in_frame": 1., "supplied_roi_iou": None})
                truth = cue_truth(mark, condition, slot)
                target = mark if truth in {"mark", "partial_mark"} else None
                ranked = predictions.get(task, ())
                vote = evidence.get(task, ())
                state = states.get(task, "unreadable")
                top = ranked[0][0] if ranked else None
                raw_truth = target or ("_absent" if truth == "empty" else UNKNOWN)
                raw_rank = next((i for i, (label, _) in enumerate(ranked, 1) if label == raw_truth), None)
                correct_vote = bool(target and vote and top == target)
                observation = {"images": 1, "visible": int(bool(target)), "localized": int(bool(ranked)),
                                "localized_visible": int(bool(ranked and target)),
                                "raw_top1_correct_visible": int(bool(target and top == target)),
                                "raw_top3_correct_visible": int(bool(target and raw_rank is not None and raw_rank <= 3)),
                                "recognized_visible_label": int(bool(target and state == "present" and top == target)),
                                "accepted_correct": int(correct_vote), "accepted_wrong": int(bool(vote and not correct_vote)),
                                "accepted_on_hidden": int(bool(vote and not target)), "no_vote": int(not vote),
                                "genuine_empty": int(truth == "empty"),
                                "correct_absent": int(truth == "empty" and state == "absent"),
                                "false_absent": int(truth != "empty" and state == "absent"),
                                "false_absent_obscured": int(truth in {"obscured", "clipped", "no_card"} and state == "absent"),
                                "unreadable": int(state == "unreadable")}
                totals[condition][task].update(observation)
                if scene.physical:
                    mapped[condition][task].update(observation)
                row[task] = {"target": target, "truth": truth, "state": state,
                             "crop": ("empty_context" if task in empty_slots else
                                      "mark_candidate" if task in predictions else "unavailable"),
                             "raw_expected_rank": raw_rank,
                             "top": top, "probability": round(ranked[0][1], 5) if ranked else None,
                             "suggested_sets": vote}
            rows.append(row)
            if condition == "clear":
                clear = row
            paired_changes(clear, row, paired[condition])
        if len(scenes) > 100 and (index + 1) % 100 == 0:
            print(f"Evaluated {index + 1}/{len(scenes)} procedural fronts.", flush=True)
    changed = [p.name for p in paths if hashlib.sha256(p.read_bytes()).hexdigest() != start_hashes[p]]
    if args.require_frozen and changed:
        raise RuntimeError(f"Evaluation inputs changed during the run: {', '.join(changed)}")
    return {"seed": args.seed, "cases": len(scenes), "groups": Counter(s.group for s in scenes),
            "layouts": Counter(s.layout for s in scenes), "physical_sets": len({s.physical for s in scenes if s.physical}),
            "kind": "procedural mock fronts", "suite": args.suite, "ambiguity": ambiguity,
            "geometry": geometry_summary(rows, conditions), "bundle_has_paper_catalogue": bool(registry),
            "mapped_product_conditions": mapped, "paired_with_clear": paired,
            "physical_choice_counts": physical_choice_counts(rows, conditions),
            "cue_classes_rendered": {"symbol": len({s.glyph for s in scenes if s.glyph}),
                                     "code": len({s.code for s in scenes if s.code})},
            "models_sha256": {p.name: start_hashes[p] for p in bundle_files},
            "runtime_sha256": {p.stem: start_hashes[p] for p in dependencies},
            "evaluator_sha256": start_hashes[Path(__file__)], "changed_during_run": changed,
            "keyrune_font_sha256": start_hashes[args.font],
            "classic_font": legacy_font.getname(), "classic_font_sha256": start_hashes.get(legacy_path),
            "text_font": typeface(18).getname(), "conditions": totals, "both_no_vote": quiet, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--font", type=Path, default=DATA / "set-dataset-assets/keyrune-v3.19.0/keyrune.ttf")
    parser.add_argument("--cases", type=int, default=48, help="sample this many mapped physical products (0 = all)")
    parser.add_argument("--suite", choices=("expanded", "modern-v3"), default="expanded",
                        help="expanded adds historical and lower type lines, clipping and inaccurate/missing corners")
    parser.add_argument("--require-frozen", action="store_true", help="refuse a report if model or runtime files changed")
    parser.add_argument("--seed", type=int, default=894329)
    parser.add_argument("--out", type=Path, default=DATA / "set-model-evaluation/procedural-scenes.json")
    args = parser.parse_args()
    if args.cases < 0 or args.seed < 0 or not args.font.is_file():
        parser.error("Supply a nonnegative case count and seed and the local Keyrune font")
    report = evaluate(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    draft = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=args.out.parent,
                                         prefix=f"{args.out.name}.", suffix=".part", delete=False) as out:
            draft = Path(out.name)
            json.dump(report, out, indent=2)
            out.write("\n")
        draft.replace(args.out)
    finally:
        if draft is not None:
            draft.unlink(missing_ok=True)
    print(f"{report['cases']} procedural fronts, {len(report['rows'])} whole-card views: {args.out}")
    for name, counters in report["conditions"].items():
        summary = ", ".join(f"{task} {scores['accepted_correct']} correct, {scores['accepted_wrong']} wrong, "
                            f"{scores['no_vote']} no vote" for task, scores in counters.items())
        print(f"{name}: {summary}")


if __name__ == "__main__":
    main()
