"""Replay a private Deck Lab scan recording on the PC with the current recognition pipeline."""

import argparse
import json
import sys
import time
from pathlib import Path

from decklab.lib import cards, scan, venv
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
    answer = collection_scan.describe_capture(collection_scan.recognize_capture(primary, alternate, footer))
    return {"engine": engine, "replay": answer, "replay_ms": round((time.monotonic() - started) * 1000)}


def _recorded(item):
    return {k: item[k] for k in ("source", "outcome", "error", "recognition", "images_omitted") if k in item}


def _capture_report(item):
    recorded = _recorded(item)
    if not item.get("photo"):
        message = ("The recording reached its image limit before saving this capture."
                   if item.get("images_omitted") else "No image was recorded for recognition.")
        return {"recorded": recorded, "input": None, "replay": None, "message": message}
    return {"recorded": recorded, "input": {"kind": "submitted capture", "source": item.get("source", "")},
            **_recognize(item)}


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
        if not 1 <= capture <= len(captures):
            raise ValueError(f"Capture {capture} is outside the recorded range ({len(captures)} captures).")
        return {**report, **_capture_report(captures[capture - 1])}
    if sample is not None:
        if not 1 <= sample <= len(samples):
            raise ValueError(f"Sample {sample} is outside the recorded range ({len(samples)} samples).")
        if not samples[sample - 1].get("photo"):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "To replay the camera's motion detector and auto-capture decisions, run "
        "node scripts/replay_scan_detector.cjs RECORDING.json."))
    parser.add_argument("recording", type=Path, help="JSON downloaded from the scanner")
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--sample", type=int, help="read a lower-resolution camera guide sample (numbered from 1)")
    select.add_argument("--capture", type=int, help="read one submitted capture (numbered from 1, default: all)")
    args = parser.parse_args(argv)
    venv.activate()
    try:
        result = replay(load_recording(args.recording), args.sample, args.capture)
    except (OSError, ValueError, RuntimeError, collection_scan.ApiError) as error:
        print(f"Could not replay this recording: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
