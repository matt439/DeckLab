"""OCR engine runners (Windows OCR & Tesseract), host readiness probe, and CLI for eval/ocr.

ocr.py owns the parsing/proposal logic and shared constants; this module reads
shared bindings through runtime so patches on ocr.<name> reach every caller.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import ocr as runtime
from . import windows

# Tesseract (the tesseract-ocr package): English, sparse text (a card's lines are scattered over
# its art), TSV output so the words' positions rebuild the lines. Tesseract 4 and 5 already try
# each line inverted (white on black, as a card's bottom line is). One thread, so a scan doesn't
# fight Forge's workers for every core.
TESSERACT_ARGS = ("stdout", "-l", "eng", "--psm", "11", "tsv")
# The second pass when the first finds no collector number or set line: uniform blocks of text,
# which reads a card's lines that sparse mode misses (Tesseract 5.5).
TESSERACT_FALLBACK = ("stdout", "-l", "eng", "--psm", "6", "tsv")
MIN_CONF = 30               # Tesseract's word confidence (0-100) below which a word is art, not text
LINE_GAP = 2                # word heights apart that two pieces of one line may be
_MARKS = "•·★☆*"            # marks kept though they're no letter or digit: a set line's dot or foil star
_TSV_KEYS = ("level", "page_num", "block_num", "par_num", "line_num", "left", "top", "width", "height", "conf", "text")


def _powershell():
    if sys.platform != "win32":
        return None
    return shutil.which("powershell") or shutil.which("powershell.exe")


def _run(command, env=None, explain=None, *, memory_limit=None, timeout=None):
    """The engine's stdout as text. explain(stderr) gives the plain reason a failed run names
    (None for none); without it, the last plain stderr line is the reason."""
    if timeout is None:
        timeout = runtime.OCR_TIMEOUT
    if memory_limit is not None and sys.platform.startswith("linux"):
        limiter = shutil.which("prlimit")
        if limiter is None:
            raise runtime.OcrUnavailable("Reading photos safely isn't set up on this server.",
                                         detail=runtime.TESSERACT_LIMITER_HELP)
        command = [limiter, f"--as={memory_limit}", "--", *command]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise runtime.OcrUnavailable("Reading the photo took too long.") from None
    except OSError as e:
        raise runtime.OcrUnavailable(f"The OCR engine couldn't start ({e.strerror or e}).") from None
    if done.returncode != 0:
        stderr = done.stderr.decode("utf-8", "replace")
        if explain is not None:
            reason = explain(stderr)
        else:
            # Only plain lines: PowerShell's CLIXML records (a "#< CLIXML" line, then
            # one "<Objs ...>" line) are never shown.
            error = [line.strip() for line in stderr.splitlines()
                     if line.strip() and not line.lstrip().startswith(("#< CLIXML", "<Objs", "<"))]
            reason = error[-1] if error else None
        reason = (reason or "").rstrip(". ")
        raise runtime.OcrUnavailable("The OCR engine couldn't read the photo" + (f": {reason}." if reason else "."))
    return done.stdout.decode("utf-8-sig", "replace")


def windows_ocr(path, *, timeout=None):
    """The lines Windows' OCR engine reads in the photo at path."""
    if timeout is None:
        timeout = runtime.OCR_TIMEOUT
    shell = runtime._powershell()
    if shell is None:
        raise runtime.OcrMissing("Windows' OCR engine is only on Windows.")
    try:
        return windows.worker.read(shell, path, timeout)
    except windows.WorkerError as error:
        raise runtime.OcrUnavailable(str(error)) from None


def _tesseract():
    return shutil.which("tesseract")


def _tesseract_env():
    return dict(os.environ, OMP_THREAD_LIMIT="1")


def _tesseract_error(stderr):
    """The plain reason a failed Tesseract run names, or None: never its own (Leptonica's) words."""
    if "Failed loading language" in stderr or "Error opening data file" in stderr:
        return "Tesseract has no English language data (install tesseract-ocr-eng)"
    if any(word in stderr for word in ("pixRead", "Unknown format", "Unsupported image type", "image file not found")):
        return "it isn't a picture Tesseract can open (JPEG or PNG)"
    return None


def _same_line(a, b):
    """Whether two pieces of text sit on one line: their middles within half a word's height,
    and at most LINE_GAP word heights apart side by side."""
    height = max(a["bottom"] - a["top"], b["bottom"] - b["top"], 1)
    middles = abs((a["top"] + a["bottom"]) - (b["top"] + b["bottom"])) / 2
    gap = max(a["left"], b["left"]) - min(a["right"], b["right"])
    return middles <= height / 2 and gap <= LINE_GAP * height


def _printing_text(words):
    """Whether words ([(left, word)]) read left to right are a set line or collector number."""
    read = runtime.read_lines([" ".join(word for _, word in sorted(words, key=lambda w: w[0]))])
    return bool(read["sets"] or read["numbers"])


def _tsv_lines(text, *, min_conf=MIN_CONF, positions=None):
    """The lines in Tesseract's TSV output, in reading order, as Windows' engine gives them.

    Its words (level 5) of confidence MIN_CONF or more, with a letter, digit or one of _MARKS
    (or every such word of a line that reads as a set line or number only with its fainter ones),
    are put in Tesseract's own lines (block, paragraph and line numbers); lines side by side
    are joined again (sparse mode splits "R" from "0227" and "FDN" from "EN"), each line's
    words left to right, and the lines sorted top to bottom, then left to right, so the card's
    name comes first and its bottom line last. Raises OcrUnavailable for output that isn't TSV."""
    rows = text.splitlines()
    header = next((i for i, row in enumerate(rows) if row.split("\t")[:1] == ["level"]), None)
    if header is None:
        if any(row.strip() for row in rows):
            raise runtime.OcrUnavailable("The OCR engine couldn't read the photo.")
        return []
    at = {name: i for i, name in enumerate(rows[header].split("\t"))}
    if any(key not in at for key in _TSV_KEYS):
        raise runtime.OcrUnavailable("The OCR engine couldn't read the photo.")
    groups = {}
    for row in rows[header + 1:]:
        cells = row.split("\t")
        try:
            if cells[at["level"]] != "5":
                continue
            word = runtime._clean(cells[at["text"]] if at["text"] < len(cells) else "")
            conf = float(cells[at["conf"]])
            left, top, width, height = (int(cells[at[key]]) for key in ("left", "top", "width", "height"))
            key = tuple(int(cells[at[name]]) for name in ("page_num", "block_num", "par_num", "line_num"))
        except (IndexError, ValueError):
            continue
        if not word or not any(ch.isalnum() or ch in _MARKS for ch in word):
            continue
        if positions is not None:
            positions.append((word, left, top, width, height))
        line = groups.setdefault(key, {"page": key[0], "left": left, "top": top, "right": left + width, "bottom": top + height,
                                       "conf_box": None, "words": [], "faint": []})
        line.update(left=min(line["left"], left), top=min(line["top"], top),
                    right=max(line["right"], left + width), bottom=max(line["bottom"], top + height))
        line["faint"].append((left, word))
        if conf >= min_conf:
            line["words"].append((left, word))
            box = line["conf_box"]
            line["conf_box"] = (left, top, left + width, top + height) if box is None else (
                min(box[0], left), min(box[1], top), max(box[2], left + width), max(box[3], top + height)
            )
    merged_groups = []
    for piece in sorted(groups.values(), key=lambda g: (g["left"], g["top"])):
        if piece["conf_box"] is not None:
            l, t, r, b = piece["conf_box"]
            piece = {**piece, "left": l, "top": t, "right": r, "bottom": b}
        line = next((line for line in merged_groups if line["page"] == piece["page"] and _same_line(line, piece)), None)
        if line is None:
            merged_groups.append({**piece, "words": list(piece["words"]), "faint": list(piece["faint"])})
            continue
        line.update(left=min(line["left"], piece["left"]), top=min(line["top"], piece["top"]),
                    right=max(line["right"], piece["right"]), bottom=max(line["bottom"], piece["bottom"]))
        line["words"] += piece["words"]
        line["faint"] += piece["faint"]
    lines = []
    for line in merged_groups:
        # Tesseract 5 may give a card's printed set line ("FDN-EN") confidence 0: a line of words
        # under MIN_CONF is kept whole when it reads as a set line or collector number, never as a name.
        if _printing_text(line["faint"]) and not _printing_text(line["words"]):
            line["words"] = line["faint"]
        if line["words"]:
            lines.append(line)
    lines.sort(key=lambda line: (line["page"], line["top"], line["left"]))
    return [" ".join(word for _, word in sorted(line["words"], key=lambda w: w[0])) for line in lines]


def tesseract_ocr(path):
    """The lines Tesseract reads in the photo at path, when it's installed: sparse text first,
    then, when that finds no collector number or no set line, uniform blocks, keeping the pass
    that read more of the printing. Prefer the first pass's text on a tie and keep it if the
    second pass fails."""
    exe = runtime._tesseract()
    if exe is None:
        raise runtime.OcrMissing("Tesseract isn't installed.")
    lines = runtime._tsv_lines(runtime._run([exe, str(path), *TESSERACT_ARGS], env=runtime._tesseract_env(),
                                            explain=runtime._tesseract_error, memory_limit=runtime.TESSERACT_MEMORY))
    printing_found = _printing_found(lines)
    if printing_found == 2:
        return lines
    try:
        again = runtime._tsv_lines(runtime._run([exe, str(path), *TESSERACT_FALLBACK], env=runtime._tesseract_env(),
                                                explain=runtime._tesseract_error, memory_limit=runtime.TESSERACT_MEMORY))
    except runtime.OcrUnavailable:
        if not lines:
            raise
        return lines
    return again if not lines or _printing_found(again) > printing_found else lines


def _printing_found(lines):
    """How much of a printing lines read: 1 for a collector number, 1 for a set line."""
    read = runtime.read_lines(lines)
    return bool(read["numbers"]) + bool(read["sets"])


ENGINES = {"windows": windows_ocr, "tesseract": tesseract_ocr}


def platform_engines(platform=None):
    """The engines "auto" tries on this platform, in order: Windows' own, then Tesseract on
    Windows; only Tesseract elsewhere."""
    return ("windows", "tesseract") if (platform or sys.platform) == "win32" else ("tesseract",)


def ocr(path, engine="auto"):
    """The lines read in the photo at path, by the engine named or the first one
    that reads text. Return an empty list if an engine ran but read nothing. Raise
    OcrUnavailable if an installed engine failed, or OcrMissing if none was installed."""
    if not Path(path).is_file():
        raise runtime.OcrUnavailable(f"No photo at {path}.")
    names = platform_engines() if engine == "auto" else [engine]
    problems = []
    failed = read_empty = False
    for name in names:
        try:
            runner = runtime.windows_ocr if name == "windows" else runtime.tesseract_ocr if name == "tesseract" else ENGINES[name]
            lines = runner(path)
            if lines:
                return lines
            read_empty = True
        except runtime.OcrMissing as e:
            problems.append(str(e))
        except runtime.OcrUnavailable as e:
            problems.append(str(e))
            failed = True
    if read_empty:
        return []
    if not failed:
        raise runtime.OcrMissing(runtime.NOT_SET_UP, detail=" ".join(problems))
    raise runtime.OcrUnavailable(" ".join(problems) + " Type the card's name instead.")


# --- Host OCR availability -------------------------------------------------

STATUS_TTL = 60             # seconds engine_status() is kept, so installing Tesseract shows without a restart
LIST_TIMEOUT = 5            # seconds `tesseract --list-langs` may take
_status = {"at": None, "value": None}
_status_lock = threading.Lock()


def _tesseract_languages(exe):
    """The language data Tesseract has (a set of codes), or None when it didn't answer."""
    try:
        done = subprocess.run([exe, "--list-langs"], capture_output=True, timeout=LIST_TIMEOUT,
                              env=runtime._tesseract_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    # Its list ("List of available languages ..." then a code a line) is on stdout, or stderr before 4.1.
    text = (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace")
    return {line.strip() for line in text.splitlines() if line.strip() and " " not in line.strip()}


def status_detail(reason, platform=None):
    """Fix-it text for engine_status's reason, for the PC's command line and doctor only."""
    is_windows = (platform or sys.platform) == "win32"
    return {
        "ready": None,
        "missing": ("Windows' OCR engine needs Windows PowerShell, and Tesseract isn't installed." if is_windows
                    else "Tesseract isn't installed: install the tesseract-ocr package (sudo apt install tesseract-ocr)."),
        "no_language": "Tesseract has no English language data: install the tesseract-ocr-eng package.",
        "no_limiter": runtime.TESSERACT_LIMITER_HELP,
        "unusable": "Tesseract is installed but didn't answer: check that tesseract --list-langs runs.",
    }.get(reason, "The OCR engine couldn't be checked.")


def _probe():
    problem = None
    for name in platform_engines():
        if name == "windows":
            if runtime._powershell():
                return {"engine": "windows", "available": True, "reason": "ready"}
            continue
        exe = runtime._tesseract()
        if exe is None:
            continue
        languages = _tesseract_languages(exe)
        if languages is None:
            problem = problem or "unusable"
        elif "eng" not in languages:
            problem = problem or "no_language"
        elif sys.platform.startswith("linux") and shutil.which("prlimit") is None:
            problem = problem or "no_limiter"
        else:
            return {"engine": "tesseract", "available": True, "reason": "ready"}
    return {"engine": None, "available": False, "reason": problem or "missing"}


def engine_status(refresh=False):
    """{engine ("windows", "tesseract" or None), available, reason ("ready", "missing",
    "no_language", "no_limiter" or "unusable"), detail (status_detail's, None when ready)}: whether "auto"
    has an engine to read photos with on this host. Cheap checks only (the PATH, and
    Tesseract's language list once), kept STATUS_TTL seconds; nothing is read or written.
    Only available is ever sent to a page: the rest names the PC's software."""
    now = time.monotonic()
    with _status_lock:
        if not refresh and _status["value"] is not None and now - _status["at"] < STATUS_TTL:
            return dict(_status["value"])
    try:
        value = _probe()
    except Exception:           # noqa: BLE001 - a broken check is "can't scan", never a failed page
        value = {"engine": None, "available": False, "reason": "unusable"}
    value["detail"] = status_detail(value["reason"])
    with _status_lock:
        _status.update(at=now, value=dict(value))
    return value


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m decklab.lib.scan.eval.ocr",
                                     description="Propose printings from photos of cards.")
    parser.add_argument("photos", nargs="*", help="photos of single cards (JPEG or PNG)")
    parser.add_argument("--text", help="a file of lines already read off one card, instead of a photo")
    parser.add_argument("--engine", choices=("auto", *ENGINES), default="auto")
    parser.add_argument("--json", action="store_true", help="print the answers as JSON")
    parser.add_argument("--tokens", action="store_true", help="the photos are of token cards: propose token faces")
    parser.add_argument("--status", action="store_true", help="say whether this PC has an OCR engine (exit 1 if not)")
    args = parser.parse_args(argv)
    if args.status:
        found = engine_status(refresh=True)
        if args.json:
            print(json.dumps(found, indent=1))
        else:
            engine = {"windows": "Windows' own", "tesseract": "Tesseract's"}.get(found["engine"], found["engine"])
            print(f"Photo scanning is set up: {engine} OCR engine reads the photos." if found["available"] else
                  f"Photo scanning isn't set up. {found['detail']}")
        return 0 if found["available"] else 1
    if not args.photos and not args.text:
        parser.error("give a photo or --text FILE")
    jobs = [(args.text, None)] if args.text else [(photo, args.engine) for photo in args.photos]
    answers, status = [], 0
    for source, engine in jobs:
        try:
            lines = (Path(source).read_text(encoding="utf-8-sig").splitlines() if engine is None
                     else ocr(source, engine))
        except (runtime.OcrUnavailable, OSError) as e:
            answers.append({"source": source, "error": str(e),
                            **({"detail": e.detail} if getattr(e, "detail", None) else {})})
            status = 1
            continue
        try:
            answers.append(dict((runtime.propose_tokens if args.tokens else runtime.propose)(lines), source=source, lines=lines))
        except (FileNotFoundError, RuntimeError) as e:      # no card index yet
            print(e, file=sys.stderr)
            return 1
    if args.json:
        print(json.dumps(answers, indent=1, ensure_ascii=False))
        return status
    for answer in answers:
        print(f"{answer['source']}:")
        if "error" in answer:
            print(f"  {answer['error']}")
            if answer.get("detail"):
                print(f"  {answer['detail']}")
            continue
        print(f"  read: {' | '.join(answer['lines']) or '(nothing)'}")
        print(f"  {answer['message']}")
        for p in answer["proposals"]:
            if args.tokens:
                printing = f" ({p['set'].upper()}) {p['collector_number']}" if p["set"] else ""
                print(f"  - {p['front']}{printing}  [{p['how']}]")
                continue
            print(f"  - {p['name']} ({p['set'].upper()}) {p['collector_number']} {p['finish']}"
                  f"{' ' + p['language'] if p['language'] else ''}  [{p['how']}]")
    return status
