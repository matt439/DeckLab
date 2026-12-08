"""Replay a private Deck Lab scan recording on the PC with the current recognition pipeline."""

import argparse
import json
import sys
import time
from pathlib import Path

from decklab.lib import cards, scan, venv
from decklab.lib.api import collection_scan

MAX_RECORDING = 32 * 1024 * 1024


def load_recording(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECORDING + 1)
    if len(raw) > MAX_RECORDING:
        raise ValueError("This recording exceeds the 32 MiB limit.")
    data = json.loads(raw)
    if (not isinstance(data, dict) or data.get("format") != "decklab-scan-debug"
            or type(data.get("version")) is not int or data["version"] != 1):
        raise ValueError("Expected a Deck Lab scan debug recording, version 1.")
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


def replay(recording, sample=None):
    """Default to the submitted capture or a guide sample showing the card when possible."""
    captures = recording.get("captures", [])
    capture = next((c for c in captures if c.get("photo")), None)
    observation = capture or (captures[0] if captures else {})
    recorded = {k: observation[k] for k in ("source", "outcome", "error", "recognition") if k in observation}
    timing = {k: recording[k] for k in ("duration_ms", "end_reason", "dropped_events", "dropped_motion")
              if k in recording}
    report = {"session": timing, "recorded": recorded}
    samples = recording.get("samples", [])
    if sample is not None and not 1 <= sample <= len(samples):
        raise ValueError(f"Sample {sample} is outside the recorded range ({len(samples)} samples).")
    if sample is not None and not samples[sample - 1].get("photo"):
        raise ValueError(f"Sample {sample} has no guide photo for recognition.")
    if capture is not None and sample is None:
        item = capture
        report["input"] = {"kind": "submitted capture", "source": item.get("source", "")}
    elif (index := sample or _sample_index(samples)) is not None:
        item = samples[index - 1]
        report["input"] = {"kind": "lower-resolution camera guide sample", "sample": index, "ms": item.get("ms")}
        report["events"] = recording.get("events", [])
    else:
        report.update(input=None, replay=None, message="No image was recorded for recognition.",
                      events=recording.get("events", []))
        return report

    primary = collection_scan._photo(item.get("photo"))
    alternate = collection_scan._photo(item["alternate_photo"]) if "alternate_photo" in item else None
    footer = collection_scan._footer_context(item["footer"]) if "footer" in item else None
    if alternate and footer:
        raise ValueError("A collector close-up can contain only one photo.")
    try:
        cards.info()  # The same local card index the web route requires before OCR.
    except cards.INDEX_ERRORS as error:
        raise ValueError("Could not load the card index. Run python -m decklab.lib.cards update.") from error
    report["engine"] = scan.engine_status()
    started = time.monotonic()
    report["replay"] = collection_scan.describe_capture(collection_scan.recognize_capture(primary, alternate, footer))
    report["replay_ms"] = round((time.monotonic() - started) * 1000)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "To replay the camera's motion detector and auto-capture decisions, run "
        "node scripts/replay_scan_detector.cjs RECORDING.json."))
    parser.add_argument("recording", type=Path, help="JSON downloaded from the scanner")
    parser.add_argument("--sample", type=int, help="read a lower-resolution camera guide sample (numbered from 1)")
    args = parser.parse_args(argv)
    venv.activate()
    try:
        result = replay(load_recording(args.recording), args.sample)
    except (OSError, ValueError, RuntimeError, collection_scan.ApiError) as error:
        print(f"Could not replay this recording: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
