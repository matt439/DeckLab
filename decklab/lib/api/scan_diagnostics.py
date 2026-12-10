"""Receive scan recordings explicitly sent from the home scanner."""

import os
import zipfile

from decklab.lib import permissions, scan_diagnostics

from . import guard
from .common import ApiError, Download, _keys, _parse_body

MAX_BODY = scan_diagnostics.MAX_BATCH_MANIFEST
LIMITS = {"events": 160, "motion": 1200, "samples": 3, "captures": 100}
HOME_ONLY = "Only a signed-in household scanner can send scan diagnostics to the PC."
IMAGE_FIELDS = {"photo", "alternate_photo", "photo_file", "alternate_photo_file", "photo_source", "images_omitted",
                "images_omitted_reason", "primary_omitted_reason", "alternate_omitted_reason"}


def _session(value):
    if not isinstance(value, str) or not scan_diagnostics.SESSION.fullmatch(value):
        raise ApiError(400, "The scan recording needs a valid session ID.")
    return value


def capture_key(value, profile, space):
    viewer = guard.viewer()
    if viewer is None or viewer["id"] != profile["id"] or space != permissions.HOME:
        raise ApiError(403, HOME_ONLY)
    if not isinstance(value, dict):
        raise ApiError(400, "The recorded capture needs a session ID and capture number.")
    _keys(value, ("id", "capture"))
    number = value["capture"]
    if type(number) is not int or not 1 <= number <= scan_diagnostics.MAX_BATCH_CAPTURES:
        raise ApiError(400, "The recorded capture number is outside this batch.")
    return _session(value["id"]), number


def stage(profile, session, capture, primary, alternate):
    try:
        scan_diagnostics.stash(profile, session, capture, primary, alternate)
    except OSError:
        return False  # Recognition can continue if the diagnostic file could not be written.
    return True


def receive(body):
    data = _parse_body(body, MAX_BODY)
    profile = guard.viewer()
    if profile is None or data.get("profile") != profile["id"] or data.get("space") != permissions.HOME:
        raise ApiError(403, HOME_ONLY)
    guard.require_space_write(profile, "cards.audit", permissions.HOME)
    _keys(data, ("profile", "space", "recording"), ("session",))
    recording = data["recording"]
    if (not isinstance(recording, dict) or recording.get("format") != "decklab-scan-debug"
            or type(recording.get("version")) is not int or recording["version"] != 2
            or recording.get("transfer") not in ("compact", "server")):
        raise ApiError(400, "This send needs a Deck Lab scan recording.")
    batch = recording["transfer"] == "server"
    session = _session(data.get("session")) if batch else None
    for key, limit in LIMITS.items():
        if batch and key == "captures":
            limit = scan_diagnostics.MAX_BATCH_CAPTURES
        entries = recording.get(key)
        if (not isinstance(entries, list) or len(entries) > limit
                or any(not isinstance(entry, dict) for entry in entries)):
            raise ApiError(400, "The scan recording has invalid entries.")
    try:
        if batch:
            captures = [{key: value for key, value in entry.items() if key not in IMAGE_FIELDS}
                        for entry in recording["captures"]]
            identifier, with_photos = scan_diagnostics.finalize(profile["id"], session, dict(recording, captures=captures))
            return {"ok": True, "id": identifier, "captures": len(captures), "with_photos": with_photos}
        identifier = scan_diagnostics.save(recording)
    except ValueError:
        raise ApiError(400, "The scan recording has invalid data.") from None
    except (OSError, zipfile.BadZipFile):
        raise ApiError(503, "Deck Lab couldn't save the scan diagnostics on the PC. Try sending again.") from None
    return {"ok": True, "id": identifier}


def download():
    profile = guard.viewer()
    if not (profile and permissions.is_admin(profile) and permissions._space_of(profile) == permissions.HOME):
        raise ApiError(403, "Scan diagnostics are private to a home admin.")
    try:
        path, stream = scan_diagnostics.open_latest()
        try:
            content_type = "application/zip" if path.suffix == ".zip" else "application/json"
            return Download(stream, path.name, os.fstat(stream.fileno()).st_size, content_type)
        except OSError:
            stream.close()
            raise
    except FileNotFoundError:
        raise ApiError(404, "No scan diagnostics have been sent yet.") from None
    except OSError:
        raise ApiError(503, "Deck Lab couldn't read the recording on the PC. Try again shortly.") from None
