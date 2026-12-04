# Deck Lab

Deck Lab is a self-hosted web app for a household's Magic: The Gathering cards. It keeps the collection, decks, orders and deliveries, sleeves and deck boxes, token cards and wishlists in PostgreSQL, and it plays decks against each other thousands of times with [Forge](https://github.com/Card-Forge/forge)'s computer players to show how a deck does against the rest of its format.

It runs on a Windows or Linux server PC and is used from phones, tablets and browsers on the home network. Outside access is optional. Members sign in from outside through a Cloudflare Tunnel behind Cloudflare Access, and each space controls who can see its collection, decks and historical games. All three start private.

## What's in it

- **Decks.** Open **Cards** to edit the saved list, check current availability or review its physical box. Open **Analysis** to see how the deck works, even with an empty collection. Compare a proposed edit with the saved list, keep it as a separate idea, or revisit an earlier revision.
- **Collection and buying.** Choose one or more decks and copy the cards your collection is missing. Each physical copy counts once across the decks. Home can also queue purchases, record orders and check in the printings as they arrive.
- **Deck tests.** Choose **Forge gauntlet** above the deck’s **Cards** and **Analysis** tabs to test a saved deck against standard outside opponents. In **Deck tests**, compare a proposed edit in paired games or choose a four-player Commander pod. With XMage installed, cross-check a 1v1 matchup on the same saved lists and read each engine’s result separately.
- **Privacy and roles:** spaces, admin and member roles, and an audit trail of every change, checked on the server for every request.

## Where to read more

- [SELF-HOSTING.md](SELF-HOSTING.md): setting up your own Deck Lab.
- [decklab/README.md](decklab/README.md): how to run it, set it up and use every part.
- [Feature inventory](decklab/design/feature-inventory.md) ranks the app’s workflows by importance and shows where to find each task.
- [decklab/PLAN.md](decklab/PLAN.md) and [TODO.md](TODO.md): what's still to do.
- [decklab/HISTORY.md](decklab/HISTORY.md): what was built, and why.
- [decklab/design/](decklab/design/): personas, journeys, user stories and the gap analysis.
- [AGENTS.md](AGENTS.md): the working rules for AI coding assistants on this repo.

## Setup in short

**[SELF-HOSTING.md](SELF-HOSTING.md) sets up your own Deck Lab, step by step.** In short: Deck Lab needs Python 3.14 and PostgreSQL, and, for simulations, a JDK 21 or later and a build of its Forge fork. Make a `.venv` with psycopg, copy `decklab/config.example.json` to `decklab/config.json` and put your own profile in it (that file is gitignored, so real names and email addresses never enter the repo), run `python -m decklab.db setup`, then `python decklab/server.py`, and open http://localhost:8642. Windows and Linux both have Deck Lab background-service and nightly-task commands (Task Scheduler or systemd); only macOS needs its own foreground/service scheduling. Git is required until a release is published; outside access is optional.

A household's own buylists and reports (`magic/buylists/`, `magic/reports/`, which orders' and the watchlist's `source` fields name) can live in a private repo of its own: set `records_repo` to that checkout's folder (see `decklab/config.full.example.json`). The people and decks named in the docs and tests are made up.

## Licence and credits

Deck Lab is licensed under the [GNU General Public License v3.0](LICENSE). Parts of it (the Java in `decklab/lib/forge/java` and the card-script overrides in `decklab/lib/forge/overrides`) are built into Forge, which is GPL-3.0 too.

- Card data and images come from the [Scryfall API](https://scryfall.com/docs/api). Deck Lab is not produced by or endorsed by Scryfall.
- Simulations use [Forge](https://github.com/Card-Forge/forge), a free Magic rules engine.
- Fonts: Figtree and JetBrains Mono, under the SIL Open Font License (`decklab/fonts-licences/`).

Deck Lab is unofficial Fan Content permitted under the Fan Content Policy. Not approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the Coast. ©Wizards of the Coast LLC.
