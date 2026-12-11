"""Shadow verification of exact editions on original exposures in a local replay."""
import json
import subprocess

from . import scan_field_reader, scan_planeswalker_stamp, scan_printing_review
from . import scan_printing_verifier, scan_set_model, scan_visual, venv


def observe(photo, corners, reader, *, geometry, native=None, strong_illustrations=()):
    """Read the two lines once. Retain the source only in memory for sibling comparisons."""
    evidence = scan_field_reader.read_fields(photo, corners, reader, geometry=geometry)
    if native is not None:
        evidence["native"] = native
    if strong_illustrations:
        evidence["strong_illustrations"] = sorted(set(strong_illustrations))
    return {"photo": photo, "corners": evidence["corners"], "evidence": evidence}


def observed_card(photo, name, reader, *, geometry, native=None):
    """A shortlisted known name can locate the card; only a unique strong hit identifies its art."""
    hit = scan_visual.identify(photo) if name else None
    hit = hit or {}
    candidates = hit.get("candidates", ())
    names = [scan_visual.card_name(candidate) for candidate in candidates]
    confidence = hit.get("confidence")
    strong = confidence == "strong" and len(candidates) == 1
    art = [candidates[0]["illustration_id"]] if strong and name and names[0] == name else []
    corners = hit.get("corners")
    frame = observe(photo, None if geometry == "crop" else corners, reader, geometry=geometry,
                    native=native, strong_illustrations=art)
    visible = bool(corners and name and name in names and (strong or confidence == "review"))
    frame["evidence"]["visible_card"] = visible
    if visible:
        frame["evidence"]["artwork_confidence"] = confidence
    elif strong and names[0] and names[0] != name:
        frame["evidence"]["artwork_name_conflict"] = True
    return frame


def decide(name, frames, registry, *, paper=None, baseline=None, references=None, missing_references=()):
    """Run the reader and the checked decision on the same evidence, without downloading images."""
    if paper is None:
        paper = scan_printing_review.paper_for(name) if name else {}
    observations = [dict(frame["evidence"]) for frame in frames]
    result = scan_printing_verifier.verify(name, observations, registry, paper=paper, baseline=baseline)
    keys = {tuple(edition.split("/", 1)) for edition in result["reader_candidates"]}
    if baseline and (base_key := tuple(baseline.split("/", 1))) in paper:
        keys.add(base_key)
    if len(keys) == 1 or any(key[0] == "plst" for key in keys):
        references = (scan_planeswalker_stamp.cached_references(keys) if references is None else
                      {key: references.get(key) for key in keys})
        for key in missing_references:
            if key in references:
                references[key] = None
        for frame, obs in zip(frames, observations, strict=True):
            obs["stamp"] = scan_planeswalker_stamp.read_stamp(frame["photo"], frame["corners"], references=references)
        result = scan_printing_verifier.verify(name, observations, registry, paper=paper, baseline=baseline)
    return {**result, "observations": observations}


def _browser_baseline(answer):
    """Apply the same deck-name and storage-printing decisions used to score the public panels."""
    helper = venv.REPO / "scripts" / "eval_scan_decisions.cjs"
    try:
        proc = subprocess.run(["node", str(helper)], input=json.dumps([answer]), capture_output=True,
                              text=True, encoding="utf-8")
    except FileNotFoundError as error:
        raise RuntimeError("Install Node.js to run the browser's printing decision with --verify-printing.") from error
    if proc.returncode:
        raise RuntimeError(f"The browser's printing decision failed: {proc.stderr.strip()}")
    decision, = json.loads(proc.stdout)
    return decision["accepted"].get("name"), decision["storage_edition"]


def withheld(reason):
    return {"edition": None, "reader_edition": None, "reasons": [reason], "observations": []}


def located_native(diagnostics, frame_name):
    """Collect only original OCR attributed to a located printing panel on this frame."""
    panels = [e for e in diagnostics if e.get("stage") == "printing-panel" and e.get("frame") == frame_name]
    result = {"sets": [], "numbers": [], "conflict": any(e.get("outcome") == "conflict" for e in panels)}
    for event in panels:
        for field, key in (("set", "sets"), ("number", "numbers")):
            value = event.get("evidence", {}).get(field)
            if value and value not in result[key]:
                result[key].append(value)
    return result


def verify_capture(primary, alternate, answer, reader):
    """Bind geometry, native OCR and artwork to each genuine submitted frame in this replay."""
    name, baseline = _browser_baseline(answer)
    result = _verify_originals(primary, alternate, answer, reader, name, baseline)
    return {**result, "accepted_name": name, "baseline_storage_edition": baseline}


def _verify_originals(primary, alternate, answer, reader, name, baseline):
    if any(answer.get(key) for key in ("name_conflict", "frame_conflict", "collector_conflict")):
        return withheld("disputed-capture")
    if not name:
        return withheld("no-accepted-name")
    registry = scan_set_model.catalogue()
    if not registry:
        return withheld("no-set-catalogue")
    native = {event["frame"]: event["read"] for event in answer["diagnostics"]
              if event["stage"] == "frame-result" and "frame" in event}
    inputs = [("primary", primary)]
    if alternate and alternate != primary:
        inputs.append(("alternate", alternate))
    frames = []
    for frame_name, photo in inputs:
        read = native.get(frame_name)
        if read is None:
            # A bounded trace may end before the alternate view. Never reuse
            # the selected frame's OCR, geometry or stamp for the missing one.
            return withheld("missing-original-read")
        if read.get("name_exact") and read["name"] != name:
            return withheld("disputed-capture")
        frame = observed_card(photo, name, reader, geometry="artwork",
                              native=located_native(answer["diagnostics"], frame_name))
        frame["evidence"]["frame"] = frame_name
        frames.append(frame)
    return decide(name, frames, registry, baseline=baseline)
