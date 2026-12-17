"""python -m decklab.lib.forge: the command line (cli.py)."""
import sys

from decklab.lib.forge.cli import main

if __name__ == "__main__":
    from decklab.lib import venv
    venv.activate()
    sys.exit(main())
