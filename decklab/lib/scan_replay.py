"""Inspect or replay a private Deck Lab scan recording on the PC."""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from decklab.lib import cards, scan, scan_diagnostics, scan_trace, venv
from decklab.lib.api import collection_scan

MAX_RECORDING = 64 * 1024 * 1024


def load_recording(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECORDING + 1)
    if len(raw) > MAX_RECORDING:
        raise ValueError("This recording exceeds the 64 MiB limit.")
    data = json.loads(raw)
    if (not isinstance(data, dict) or data.get("format") != "decklab-scan-debug"
            or type(data.get("version")) is not int or data["version"] not in (1, 2)):
        raise ValueError("Expected a Deck Lab scan debug recording, version 1 or 2.")
    for key in ("events", "captures", "samples"):
        entries = data.get(key, [])
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise ValueError(f"Invalid {key} in the recording.")
    return data


def _sample_index(samples):
    # Manual mode has no calibrated background. A retained outline can be the
    # last evidence of the card after the collector has removed it.
    def priority(index):
        frame = samples[index - 1]
        occupied = frame.get("background") is not True
        outline = frame.get("outline_input")
        corners = outline.get("corners") if isinstance(outline, dict) else frame.get("outline")
        return occupied, occupied and bool(corners), index

    return max((i for i, frame in enumerate(samples, 1) if frame.get("photo")), key=priority, default=None)


def _recognize(item):
    primary = collection_scan._photo(item.get("photo"))
    alternate = collection_scan._photo(item["alternate_photo"]) if "alternate_photo" in item else None
    footer = collection_scan._footer_context(item["footer"]) if "footer" in item else None
    if alternate and footer:
        raise ValueError("A collector close-up can contain only one photo.")
    try:
        cards.info()  # The same local card index the web route requires before OCR.
    except cards.INDEX_ERRORS as error:
        raise ValueError("Could not load the card index. Run python -m decklab.lib.cards update.") from error
    engine = scan.engine_status()
    started = time.monotonic()
    with scan_trace.capture() as diagnostics:
        answer = collection_scan.describe_capture(collection_scan.recognize_capture(primary, alternate, footer))
    answer["diagnostics"] = diagnostics
    return {"engine": engine, "replay": answer, "replay_ms": round((time.monotonic() - started) * 1000)}


def _recorded(item):
    return {k: item[k] for k in ("source", "outcome", "error", "recognition", "images_omitted",
                                "images_omitted_reason", "primary_omitted_reason", "alternate_omitted_reason",
                                "photo_source", "review", "shown_choices") if k in item}


def _capture_report(item):
    recorded = _recorded(item)
    if not item.get("photo"):
        if item.get("images_omitted_reason") == "compact":
            message = "The compact recording left out the photos for this capture."
        elif item.get("images_omitted"):
            message = "The recording reached its image limit before saving this capture."
        else:
            message = "No image was recorded for recognition."
        return {"recorded": recorded, "input": None, "replay": None, "message": message}
    submitted = {"kind": "submitted capture", "source": item.get("source", "")}
    if item.get("photo_source") == "alternate":
        submitted.update(retained_frame="alternate",
                         message="The compact recording left out the primary photo. Replaying the alternate only.")
    elif item.get("alternate_omitted_reason") == "compact":
        submitted.update(retained_frame="primary",
                         message="The compact recording left out the alternate photo. Replaying the primary only.")
    return {"recorded": recorded, "input": submitted, **_recognize(item)}


def _numbered(items, number, kind):
    if not 1 <= number <= len(items):
        raise ValueError(f"{kind} {number} is outside the recorded range ({len(items)} {kind.lower()}s).")
    return items[number - 1]


def replay(recording, sample=None, capture=None):
    """Replay submitted cards in order. A recording without a capture can still have a guide image."""
    captures = recording.get("captures", [])
    samples = recording.get("samples", [])
    timing = {k: recording[k] for k in ("duration_ms", "end_reason", "capture_end_ms", "capture_end_reason",
                                        "dropped_events", "dropped_motion")
              if k in recording}
    report = {"session": timing}
    if capture is not None:
        if sample is not None:
            raise ValueError("Select either a capture or a sample.")
        return {**report, **_capture_report(_numbered(captures, capture, "Capture"))}
    if sample is not None:
        if not _numbered(samples, sample, "Sample").get("photo"):
            raise ValueError(f"Sample {sample} has no guide photo for recognition.")
    elif len(captures) > 1:
        results = []
        for item in captures:
            try:
                results.append(_capture_report(item))
            except collection_scan.ApiError as error:
                # A rejected upload is still a useful observation beside the other cards.
                submitted = {"kind": "submitted capture", "source": item.get("source", "")}
                results.append({"recorded": _recorded(item), "input": submitted, "replay": None, "message": str(error)})
        return {**report, "captures": results}
    elif captures:
        item = captures[0]
        if item.get("photo") or item.get("images_omitted"):
            return {**report, **_capture_report(item)}
        if recording.get("version") == 2:
            return {**report, **_capture_report(item), "events": recording.get("events", [])}

    # Version 1 stopped sampling at its sole capture. Version 2 keeps sampling
    # the guide until stopped, even after a card has been removed or replaced.
    observation = captures[0] if recording.get("version") == 1 and len(captures) == 1 else {}
    report["recorded"] = _recorded(observation)
    report["events"] = recording.get("events", [])
    index = sample or _sample_index(samples)
    if index is None:
        return {**report, "input": None, "replay": None, "message": "No image was recorded for recognition."}
    item = samples[index - 1]
    return {**report, "input": {"kind": "lower-resolution camera guide sample", "sample": index, "ms": item.get("ms")},
            **_recognize(item)}


def _fields(value):
    return value if isinstance(value, dict) else {}


def _text(value, limit=140):
    if not isinstance(value, (str, int, float)):
        return ""
    literal = str(value)
    words = " ".join(literal[:limit * 2].split())
    words = "".join(char for char in words if char.isprintable())
    return words if len(words) <= limit and len(literal) <= limit * 2 else words[:limit - 3] + "..."


def _values(value, limit=5, separator=", "):
    if not isinstance(value, list):
        return ""
    joined = separator.join(filter(None, (_text(item) for item in value[:limit])))
    return joined + (f"{separator}..." if joined and len(value) > limit else "")


def _printing(row):
    row = _fields(row)
    edition = "/".join(filter(None, (_text(row.get("set")).upper(), _text(row.get("collector_number")))))
    how = _text(row.get("how"))
    return " ".join(filter(None, (_text(row.get("name")), edition, _text(row.get("finish")), f"[{how}]" if how else "")))


def _choices(value, limit):
    if not isinstance(value, list):
        return ""
    shown = " | ".join(filter(None, map(_printing, value[:limit])))
    return shown + (f" | {len(value) - limit} more" if shown and len(value) > limit else "")


def _ocr_evidence(read):
    title = _text(read.get("name")) or "unread"
    if read.get("name_exact"):
        title += " (exact)"
    return f"title {title}, sets {_values(read.get('sets')) or 'unread'}, numbers {_values(read.get('numbers')) or 'unread'}"


def _stage_summary(entries):
    if not isinstance(entries, list):
        return
    for row in map(_fields, entries[:scan_trace.MAX_STAGES]):
        stage = _text(row.get("stage"))
        if not stage:
            continue
        phase = [_text(row.get(key)) for key in ("frame", "stage", "engine", "source", "outcome", "selected_frame")]
        if ms := _text(row.get("ms")):
            phase.append(f"{ms} ms")
        if stage == "title-resolution" and (name := _text(row.get("name"))):
            phase.append(name)
            if similarity := _text(row.get("similarity")):
                phase.append(f"similarity {similarity}")
        if stage == "artwork-detect" and (orientation := _text(row.get("orientation"))):
            phase.append(f"orientation {orientation}")
        yield "   - " + " | ".join(filter(None, phase))
        if read := _fields(row.get("read")):
            yield f"     OCR {_ocr_evidence(read)}"
        if lines := _values(row.get("lines"), 8, " | "):
            yield f"     Text: {lines}"
        if choices := _choices(row.get("proposals"), 5):
            total = row.get("proposal_count")
            count = f" ({total})" if type(total) is int and total >= 0 else ""
            yield f"     Proposals{count}: {choices}"
        if names := _values(row.get("names")):
            yield f"     Artwork {_text(row.get('confidence')) or 'match'}: {names}"
        if footer := _fields(row.get("evidence")):
            evidence = [f"{label} {value}" for label in ("set", "number", "language")
                        if (value := _text(footer.get(label)))]
            evidence.extend(label for key, label in (("foil", "foil mark"), ("nonfoil", "nonfoil mark"),
                                                     ("foil_conflict", "finish disagreement"),
                                                     ("finish_confirmed", "finish confirmed")) if footer.get(key) is True)
            if evidence:
                yield "     Footer " + ", ".join(evidence)
        candidates = row.get("candidates")
        if isinstance(candidates, list) and candidates:
            evidence = []
            for p in map(_fields, candidates[:5]):
                eligibility = " eligible" if p.get("eligible") is True else " filtered" if p.get("eligible") is False else ""
                evidence.append(f"{_printing(p)} score {_text(p.get('score'))}{eligibility}")
            if cutoff := _text(row.get("cutoff")):
                evidence.append(f"cutoff {cutoff}")
            if margin := _text(row.get("top_margin")):
                evidence.append(f"top margin {margin}")
            yield "     Artwork search: " + " | ".join(evidence)


def _capture_summary(number, item, detailed):
    outcome = _fields(item.get("outcome"))
    error = _fields(item.get("error"))
    answer = _fields(item.get("recognition"))
    read = _fields(answer.get("read"))
    visual = _fields(answer.get("visual"))
    status = (_text(outcome.get("status")) or _text(error.get("stage")) or
              ("recognition returned" if answer else "no result recorded"))
    photos = "no photos"
    if item.get("alternate_photo"):
        photos = "both photos"
    elif item.get("photo"):
        photos = "alternate photo" if item.get("photo_source") == "alternate" else "primary photo"
    ms = _text(item.get("ms"))
    source = _text(item.get("source")) or "Capture"
    description = [source + (f" at {ms} ms" if ms else ""), _text(item.get("method")), status, photos]
    if frame := _text(answer.get("selected_frame")):
        description.append(f"{frame} frame selected")
    if answer.get("frame_conflict"):
        description.append("frames disagree")
    trace_omitted = answer.get("diagnostics_omitted_reason") == "compact"
    if trace_omitted and not detailed:
        description.append("recognition trace omitted")
    yield f"{number}. " + " | ".join(filter(None, description))
    if error.get("message"):
        yield f"   Error: {_text(error['message'])}"
    elif outcome.get("label"):
        yield f"   Result: {_text(outcome['label'])}"
    if read:
        yield f"   OCR {_ocr_evidence(read)}"
    if visual:
        yield f"   Artwork {_text(visual.get('confidence')) or 'match'}: {_values(visual.get('names')) or 'no names'}"
    choices = _choices(answer.get("proposals"), 12 if detailed else 3)
    if choices:
        total = answer.get("proposal_count")
        count = f" ({total})" if type(total) is int and total >= 0 else ""
        yield f"   Recognizer proposals{count}: {choices}"
    if shown := _choices(item.get("shown_choices"), 12 if detailed else 3):
        yield f"   Choices shown: {shown}"
    reviews = item.get("review")
    if isinstance(reviews, list):
        for row in map(_fields, reviews[:8] if detailed else reviews[-1:]):
            if action := _text(row.get("action")):
                yield "   Review: " + " ".join(filter(None, (action, _printing(row))))
    if detailed:
        height, width = _text(item.get("imageHeight")), _text(item.get("imageWidth"))
        if width and height:
            yield f"   Submitted image {width} x {height}."
        if lines := _values(answer.get("lines"), 14, " | "):
            yield f"   OCR text: {lines}"
        if message := _text(answer.get("message")):
            yield f"   Recognizer message: {message}"
        if item.get("images_omitted_reason") == "compact":
            yield "   The compact recording left out these photos."
        elif item.get("images_omitted"):
            yield "   The recording reached its image limit before saving these photos."
        for frame in ("primary", "alternate"):
            if item.get(f"{frame}_omitted_reason") == "compact":
                yield f"   The compact recording left out the {frame} photo."
        if trace_omitted:
            yield "   The compact recording left out this capture's detailed recognition trace."
        elif answer.get("diagnostics_abbreviated") is True:
            yield "   The recording shortened this capture's recognition trace."
        if answer.get("detail_abbreviated") is True:
            yield "   The compact recording shortened this capture's OCR details."
        yield from _stage_summary(answer.get("diagnostics"))


def summarize(recording, capture=None):
    """Describe the recorded behavior without re-running OCR or printing image data."""
    captures = recording.get("captures", [])
    selected = enumerate(captures, 1) if capture is None else ((capture, _numbered(captures, capture, "Capture")),)
    samples = recording.get("samples", [])
    events = recording.get("events", [])
    motion = recording.get("motion")
    if not isinstance(motion, list):
        motion = []
    states = Counter(_text(row.get("state")) or "unknown" for row in map(_fields, motion)
                     if row.get("action") == "frame")
    mode = " (compact)" if recording.get("transfer") == "compact" else ""
    report = [f"Scan diagnostics{mode}",
              f"{len(captures)} captures, {len(samples)} guide samples, {states.total()} detector frames, {len(events)} events."]
    if elapsed := _text(recording.get("duration_ms")):
        reason = _text(recording.get("end_reason"))
        report.append(f"Duration {elapsed} ms" + (f" ({reason})." if reason else "."))
    if states:
        report.append("Detector frames: " + ", ".join(f"{state} {count}" for state, count in states.most_common(8)))
    for field, label in (("dropped_events", "events"), ("dropped_motion", "detector readings")):
        dropped = recording.get(field)
        if type(dropped) is int and dropped > 0:
            report.append(f"Recording limit left out {dropped} {label}.")
    session = next((row for row in events if row.get("type") == "session"), {})
    camera = next((row for row in reversed(events) if row.get("type") in ("camera", "camera-geometry")), {})
    instruction = next((row for row in reversed(events) if row.get("type") == "instruction"), {})
    details = (("Scanner mode", session.get("mode")), ("Page revision", session.get("pageRevision")),
               ("Server revision", session.get("serverRevision")), ("Running commit", session.get("runningCommit")),
               ("Focus mode", camera.get("focusMode")),
               ("Last camera instruction", instruction.get("words") or camera.get("instruction")))
    report.extend(f"{label}: {value}" for label, raw in details if (value := _text(raw)))
    width, height = _text(camera.get("videoWidth")), _text(camera.get("videoHeight"))
    if width and height:
        report.append(f"Camera video {width} x {height}.")
    if not captures:
        for number, row in enumerate(samples[:3], 1):
            state = _text(row.get("state"))
            ms = _text(row.get("ms"))
            outline = _fields(row.get("outline_input")).get("corners") or row.get("outline")
            observations = (state, "outline found" if outline else "no outline",
                            "guide photo" if row.get("photo") else "no guide photo")
            sample = f"Guide sample {number}" + (f" at {ms} ms" if ms else "")
            report.append(sample + " | " + " | ".join(filter(None, observations)))
    for number, item in selected:
        report.extend(_capture_summary(number, item, capture is not None))
    return "\n".join(report)


def export_photo(recording, destination, *, capture=None, sample=None):
    """Write the selected captured frame or guide JPEG to a new local file."""
    if capture is not None:
        item = _numbered(recording.get("captures", []), capture, "Capture")
        photo_source = "alternate" if item.get("photo_source") == "alternate" else "primary"
        selected = _fields(item.get("recognition")).get("selected_frame") or photo_source
        if selected not in ("primary", "alternate"):
            raise ValueError("The recorded capture did not specify a valid frame.")
        encoded = item.get("photo" if selected == photo_source else f"{selected}_photo")
        label = f"Recorded {selected} frame"
    elif sample is not None:
        item = _numbered(recording.get("samples", []), sample, "Sample")
        encoded, label = item.get("photo"), "Recorded guide photo"
    else:
        raise ValueError("Select a capture or guide sample to export.")
    if not encoded:
        raise ValueError(f"{label} is missing from this recording.")
    photo, extension = collection_scan._photo(encoded)
    suffixes = (".jpg", ".jpeg") if extension == "jpg" else (".png",)
    if destination.suffix.lower() not in suffixes:
        raise ValueError(f"{label} needs a .{extension} destination.")
    with destination.open("xb") as file:
        file.write(photo)
    return f"{label} saved to {destination}."


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "To replay the camera's motion detector and auto-capture decisions, run "
        "node scripts/replay_scan_detector.cjs RECORDING.json."))
    parser.add_argument("recording", type=Path, nargs="?", help="recording JSON (default: latest sent to this PC)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--summary", action="store_true", help="show recorded evidence without re-running recognition")
    mode.add_argument("--export-photo", type=Path, metavar="PATH",
                      help="save the recorded selected camera frame or guide photo to a new JPEG or PNG")
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--sample", type=int, help="read a lower-resolution camera guide sample (numbered from 1)")
    select.add_argument("--capture", type=int, help="read one submitted capture (numbered from 1, default: all)")
    args = parser.parse_args(argv)
    if args.summary and args.sample is not None:
        parser.error("--sample selects a guide photo for replay. Use --capture with --summary to inspect a scan.")
    if args.export_photo and args.capture is None and args.sample is None:
        parser.error("--export-photo requires --capture N or --sample N.")
    try:
        if args.recording is None:
            args.recording = scan_diagnostics.latest_recording()
        recording = load_recording(args.recording)
        if args.summary:
            result = f"{args.recording.name}\n" + summarize(recording, args.capture)
        elif args.export_photo:
            result = export_photo(recording, args.export_photo, capture=args.capture, sample=args.sample)
        else:
            venv.activate()
            result = json.dumps(replay(recording, args.sample, args.capture), indent=2)
    except (OSError, ValueError, RuntimeError, collection_scan.ApiError) as error:
        action = "summarize" if args.summary else "export a photo from" if args.export_photo else "replay"
        print(f"Could not {action} this recording: {error}", file=sys.stderr)
        return 1
    if args.summary and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
