"""HOME's saved field choices (E3-S23) laid over the legacy field selector.

field._field reads simulation.json's directives, then asks prepare() for a plan
before its add/remove passes, so the exclusion observer and
the notes see only the effective directives; plan.apply() runs after those passes.

- Only HOME's field (space "home") reads the policy. Member fields, and therefore
  home lists seen through a public space, keep legacy selection in this slice.
- A current house deck whose proved incarnation has no entry keeps its legacy
  selection exactly. An entry masks every legacy directive naming that deck (any
  version, through its aliases): include pins its Planned or Play-now list, exclude
  takes it out (a manual exclusion, counted and explained as the file's are), and
  "rules" keeps the automatic choice. A recreated deck never inherits an entry.
- No store installed (a fixture without field policies), a store without the
  method, or migration 0017 not applied: no policy, so today's field exactly.
- A failed policy read fails closed: the saved choices may hold an exclusion, so it
  never reads as an empty policy. The plan's refused (REFUSED) stops field runs
  from starting (field.opponents(fail_closed=True), field.run_field), and views
  keep legacy selection with the UNREADABLE note and an unavailable exclusion count. That's any failed read except the proved missing 0017
  table, and the missing table too once this store has read the format's policy.
- A deck whose incarnation can't be proved while rules exist keeps legacy
  selection, with a note naming no deck and the counts unavailable (not refused).

Incarnations come from one read-only database transaction per call
(inventory/pg_deck_epoch.read_many), cached by inventory revision for ready
results only, and each receipt must match the pinned snapshot's deck revision
and text. Nothing here writes, starts games or checks request permissions.
"""
import hashlib
import os
import threading
import weakref

from . import deck_identity, field_exclusions

UNREADABLE = ("Home's saved field choices can't be read now, so this field follows its rules without them "
              "and field runs wait until they can be read.")
REFUSED = ("Home's saved field choices can't be read now, so the field can't be played: a list they leave out "
           "could come back. Try again later.")
UNPROVED = "Some decks' saved field choices can't be checked now, so those decks follow the field's rules."
MISSING_VERSION = ("{title} has a saved choice of its {label} list, which it no longer has, "
                   "so the field uses the list its rules choose.")
LABELS = {"target": "Planned", "owned": "Play-now"}
_KINDS = {"Constructed": "casual", "Commander": "commander"}
_CACHE_SIZE = 8
_cache = {}                     # (inventory revision, decks revision) -> {deck id: Resolution}
_cache_lock = threading.Lock()
_read_ok = weakref.WeakKeyDictionary()     # store -> formats whose policy it has read: the table exists


class _Unknown(Exception):
    pass


class Plan:
    """rules: {current canonical deck id: saved rule} for the incarnations prepare() proved;
    refused: REFUSED when the saved choices couldn't be read (no field run may start), else None."""

    def __init__(self, rules=None, refused=None):
        self.rules = dict(rules or {})
        self.refused = refused

    def directives(self, add, remove, exclusions=None):
        """(add, remove) without the legacy names of decks that have an entry.

        The observer's parsed removals become the effective ones, policy exclusions
        included, so Rankings explains a policy exclusion as it does the file's.
        """
        if not self.rules:
            return add, remove
        add = [name for name in add if not self._masked(name)]
        remove = [name for name in remove if not self._masked(name)]
        excluded = [deck_id for deck_id, rule in sorted(self.rules.items()) if rule["mode"] == "exclude"]
        field_exclusions.notify(exclusions, "configuration", [*remove, *excluded], True)
        return add, remove

    def _masked(self, name):
        return deck_identity.canonical(name.partition("@")[0].strip()) in self.rules

    def apply(self, chosen, notes, *, exclusions=None, visible=None):
        """chosen ([(summary, version)]) after the legacy passes, with each entry applied."""
        if not self.rules:
            return chosen
        out = []
        for summary, selected in chosen:
            rule = self.rules.get(summary["id"])
            if rule is None or rule["mode"] == "rules":
                out.append((summary, selected))
            elif rule["mode"] == "exclude":
                field_exclusions.notify(exclusions, "removed", summary, selected, summary["id"], visible)
            elif rule["version"] not in summary.get("versions", []):
                notes.append(MISSING_VERSION.format(title=summary.get("title") or summary["id"],
                                                    label=LABELS[rule["version"]]))
                out.append((summary, selected))
            else:
                out.append((summary, rule["version"]))
        return out


LEGACY = Plan()
CLOSED = Plan(refused=REFUSED)  # legacy selection for views; field runs refused


def prepare(fmt, space, chosen, notes, *, exclusions=None):
    """Standalone builds have no household database field-policy overlay."""
    return LEGACY


def _key(epoch):
    return epoch["kind"], epoch["deck_id"], epoch["revision"]


def _unknown(note, notes, exclusions):
    notes.append(note)
    field_exclusions.notify(exclusions, "unavailable")


def _policy(fmt):
    """Standalone builds have no household database field-policy overlay."""
    return None


def _epochs(deck_ids):
    """Standalone builds have no household database deck epochs."""
    return {}


def clear_cache():
    """Forget cached incarnations and which stores have read a policy (tests)."""
    with _cache_lock:
        _cache.clear()
        _read_ok.clear()
