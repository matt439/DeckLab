"""Home deck shortages for single-deck queue review and shop snapshot card names.

The purchase list for several decks uses shopping_combined's simultaneous allocation.
"""
from collections import Counter
from dataclasses import dataclass, field

from decklab.lib import inventory, pool


@dataclass
class CountedNeeds:
    """Proven rows and any reasons the callers could not establish a complete count."""
    phase: str
    rows: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    message: str | None = None

    @property
    def status(self):
        if self.phase == "unavailable":
            return "unavailable"
        return "partial" if self.errors else "ready"


def problem(summary, message):
    return {"id": summary["id"], "title": summary["title"], "message": message}


def incomplete(result, public):
    unresolved = result.get("unresolved") or ()
    warnings = result.get("warnings") or ()
    parts = [public(value) for value in warnings]
    if unresolved:
        names = sorted({item[0] for item in unresolved})
        parts.append("Unknown cards: " + ", ".join(names))
    return "; ".join(parts)


def count(summaries, *, canonical, public, log, errors=()):
    """Count the supplied saved-target summaries without changing or re-pinning them.

    An unavailable inventory still propagates to the caller. An incomplete pool
    proves no needs; an unreadable individual deck preserves other proven rows.
    """
    errors = list(errors)
    wanted = []
    for summary in summaries:
        if "target" not in summary.get("versions", []):
            errors.append(problem(summary, "This deck has no planned list to count."))
        else:
            wanted.append(summary)
    if not wanted:
        return CountedNeeds("no_targets", errors=errors)
    try:
        supply = pool.load_pool()
    except inventory.Unavailable:
        raise
    except Exception as error:  # noqa: BLE001 - an optional pool read keeps its existing error boundary
        log(f"Shopping missing cards: the pool could not be read: {error}")
        return CountedNeeds("unavailable", errors=errors,
                            message="The home card pool could not be read: " + public(error))
    warnings = [public(value) for value in supply.warnings]
    if supply.unresolved:
        warnings.append("Unknown cards in the home pool: " + ", ".join(sorted(supply.unresolved)))
    if warnings:
        return CountedNeeds("unavailable", errors=errors, warnings=warnings,
                            message="Missing cards cannot be counted until the home card pool is complete.")
    gathered = Counter()
    provisional = False
    for summary in wanted:
        try:
            result = pool.owned_vs_needed(summary["id"], "target", pool=supply, prices=False)
            why = incomplete(result, public)
            if why:
                errors.append(problem(summary, "This deck could not be fully counted: " + why))
                continue
            if result.get("provisional_box"):
                provisional = True
            amounts = Counter()
            for row in result["rows"]:
                if row["missing"] > 0:
                    amounts[canonical(row["name"])] += row["missing"]
            gathered.update(amounts)
        except inventory.Unavailable:
            raise
        except Exception as error:  # noqa: BLE001 - one unreadable deck must leave other proven needs available
            log(f"Shopping missing cards: {summary['id']} could not be counted: {error}")
            errors.append(problem(summary, "This deck could not be counted: " + public(error)))
    if provisional:
        warnings.append("Some quantities depend on a deck box that still needs a physical count. Check those copies before buying.")
    rows = [{"name": name, "missing": quantity} for name, quantity in gathered.items()]
    return CountedNeeds("counted", rows=rows, errors=errors, warnings=warnings)
