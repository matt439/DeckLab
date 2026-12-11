"""Bounded recognition evidence for an explicitly recorded scan or local replay."""

from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic


_trace = ContextVar("scan_trace", default=None)
_frame = ContextVar("scan_trace_frame", default=None)
MAX_STAGES = 64
MAX_CHOICES = 8


@contextmanager
def capture():
    events = []
    token = _trace.set((events, monotonic()))
    try:
        yield events
    finally:
        _trace.reset(token)


@contextmanager
def frame(name):
    token = _frame.set(name)
    try:
        yield
    finally:
        _frame.reset(token)


def current_start():
    trace = _trace.get()
    return trace[1] if trace is not None else None


@contextmanager
def capture_branch(started):
    if started is None:
        yield []
        return
    events = []
    token = _trace.set((events, started))
    try:
        yield events
    finally:
        _trace.reset(token)


def extend(branch_events):
    trace = _trace.get()
    if trace is None or not branch_events:
        return
    events, _ = trace
    room = MAX_STAGES - len(events)
    if room > 0:
        events.extend(branch_events[:room])


def enabled():
    trace = _trace.get()
    return trace is not None and len(trace[0]) < MAX_STAGES


def event(stage, **details):
    trace = _trace.get()
    if trace is None:
        return
    events, started = trace
    if len(events) >= MAX_STAGES:
        return
    entry = {"stage": stage, "ms": round((monotonic() - started) * 1000), **details}
    if (name := _frame.get()) is not None:
        entry["frame"] = name
    events.append(entry)


def read(stage, lines, answer, **details):
    """Copy parsed OCR and proposal evidence before the next stage can replace it."""
    if not enabled():
        return
    observations = answer["read"]
    shown = [line[:160] for line in (lines if len(lines) <= 12 else [*lines[:6], *lines[-6:]])]
    proposals = answer["proposals"]
    labels = {"name", "canonical_name", "set", "collector_number", "how", "similar_art", "finish"}
    fields = {"name", "name_exact", "language", "foil", "nonfoil", "foil_conflict"}
    event(stage, **details, lines=shown, line_count=len(lines),
          read={**{k: v for k, v in observations.items() if k in fields},
                **{k: list(observations[k][:8]) for k in ("sets", "numbers")}},
          proposals=[{k: v for k, v in p.items() if k in labels} for p in proposals[:MAX_CHOICES]],
          proposal_count=len(proposals))
