"""Deck Lab test package initialization.

Isolates Forge process slots and run journals into temporary directories for the
lifetime of the test process so tests never touch local app data.
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

from decklab.lib import venv

venv.activate()

_TMP = tempfile.mkdtemp(prefix="decklab-test-runtime-")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["DECKLAB_RUN_JOURNAL"] = str(Path(_TMP) / "run-journal")
os.environ["DECKLAB_FORGE_SLOTS"] = str(Path(_TMP) / "forge-slots")
