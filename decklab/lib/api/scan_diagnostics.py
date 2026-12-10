"""Receive an explicitly sent, compact scan recording from the home scanner."""

from io import BytesIO

from decklab.lib import permissions, scan_diagnostics

from . import guard
from .common import ApiError, Download, _keys, _parse_body

MAX_BODY = 8 * 1024 * 1024
LIMITS = {"events": 160, "motion": 1200, "samples": 3, "captures": 100}


def receive(body):
    data = _parse_body(body, MAX_BODY)
    profile = guard.viewer()
    if (profile is None or data.get("profile") != profile["id"] or data.get("space") != "home"):
        raise ApiError(403, "Only a signed-in household scanner can send scan diagnostics to the PC.")
    guard.require_space_write(profile, "cards.audit", "home")
    _keys(data, ("profile", "space", "recording"))
    recording = data["recording"]
    if (not isinstance(recording, dict) or recording.get("format") != "decklab-scan-debug"
            or type(recording.get("version")) is not int or recording["version"] != 2
            or recording.get("transfer") != "compact"):
        raise ApiError(400, "This send needs a compact Deck Lab scan recording.")
    for key, limit in LIMITS.items():
        entries = recording.get(key)
        if (not isinstance(entries, list) or len(entries) > limit
                or any(not isinstance(entry, dict) for entry in entries)):
            raise ApiError(400, "The scan recording has invalid entries.")
    try:
        identifier = scan_diagnostics.save(recording)
    except ValueError:
        raise ApiError(400, "The scan recording has invalid data.") from None
    except OSError:
        raise ApiError(503, "Deck Lab couldn't save the scan diagnostics on the PC. Try sending again.") from None
    return {"ok": True, "id": identifier}


def download():
    profile = guard.viewer()
    if not (profile and permissions.is_admin(profile) and permissions._space_of(profile) == permissions.HOME):
        raise ApiError(403, "Scan diagnostics are private to a home admin.")
    try:
        name, data = scan_diagnostics.read_latest()
    except FileNotFoundError:
        raise ApiError(404, "No scan diagnostics have been sent yet.") from None
    except OSError:
        raise ApiError(503, "Deck Lab couldn't read the recording on the PC. Try again shortly.") from None
    return Download(BytesIO(data), name, len(data), "application/json")
