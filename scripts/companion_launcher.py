"""PyInstaller entrypoint for Deck Lab Simulator (Windows)."""
import multiprocessing
import os
import sys


def _ensure_streams():
    """Guard stdout/stderr in PyInstaller windowed (console=False) builds."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115  # keep devnull open for windowed process lifetime
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115  # keep devnull open for windowed process lifetime


def _run():
    multiprocessing.freeze_support()
    if getattr(sys, "frozen", False):
        _ensure_streams()
    from decklab.companion.__main__ import main

    return main()


if __name__ == "__main__":
    raise SystemExit(_run())
