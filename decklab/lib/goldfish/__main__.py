"""python -m decklab.lib.goldfish: the command line (cli.py)."""
import sys

from .cli import main

if __name__ == "__main__":
    from decklab.lib import venv
    venv.activate()
    sys.exit(main())
