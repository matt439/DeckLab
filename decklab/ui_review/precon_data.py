"""A cached published precon and a saved trial from before retirement."""
import json
import time
from types import SimpleNamespace


def seed(fixture):
    from decklab.lib import precon_coverage, sealed

    # Home has one copy tied to the built fixture deck and one loose. The member has their own loose copy.
    for relative, quantity in (("magic/collection.csv", 2), ("magic/people/user2/collection.csv", 1)):
        with (fixture.root / relative).open("a", encoding="utf-8") as stream:
            stream.write(f'"Marwyn, the Nurturer",sft,5,nonfoil,{quantity},,,\n')

    cache = fixture.root / "decklab/data/mtgjson"
    name, code, file = "Woodland Study", "SFT", "WoodlandStudy_SFT"
    kind, product = "Theme Deck", "fixture-woodland-box"
    cards = [("Llanowar Elves", "1", 4), ("Elvish Mystic", "2", 4), ("Forest", "4", 52)]
    entry = dict(name=name, code=code, type=kind, fileName=file, releaseDate="2000-01-01")
    board = [dict(name=card, setCode=code, number=number, count=count) for card, number, count in cards]
    deck = dict(name=name, code=code, type=kind, mainBoard=board, sealedProductUuids=[product])
    box = dict(name=name, fixed=[], random=[], other=[])
    now = time.time()
    coverage = {"version": precon_coverage.VERSION, "archive_at": now,
                "decks": {file: precon_coverage._entry(deck, now)}}
    for path, contents in [
        ("SetList.json", {"data": [{"name": "Fixture Set", "code": code}]}),
        ("DeckList.json", {"meta": {"date": "2000-01-01"}, "data": [entry]}),
        (f"decks/{file}.json", {"data": deck}),
        (precon_coverage.INDEX, coverage),
        (f"sealed/{code}.json", {"version": sealed.VERSION, "products": {product: box}, "decks": []}),
    ]:
        target = cache / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(contents), encoding="utf-8")

    trial_id = "casual/old-woodland-trial"
    text = ("# Old woodland trial\n\n- **Format:** Casual 60-card, 1v1\n- **Status:** idea\n"
            f"- **Trial:** precon {file}\n\n## Decklist\n\n```\nDeck\n"
            "4 Llanowar Elves (SFT) 1\n4 Elvish Mystic (SFT) 2\n52 Forest\n```\n")
    (fixture.root / f"magic/decks/{trial_id}.md").write_text(text, encoding="utf-8")
    fixture.inventory._remember(trial_id, text, "matt", "Seed a previously saved precon trial", "A")
    _seed_result(fixture, trial_id)


def _seed_result(fixture, trial_id):
    """Let the history endpoint read a recorded pair from the disposable archive."""
    from decklab.lib import decks
    from decklab.lib.api import gauntlet_history
    from decklab.lib.forge import common, field, gauntlet, lists, pilots, runner

    folder = fixture.root / "decklab/data/forge/gauntlet/results"
    fixture._patch(gauntlet, "RESULTS_DIR", folder)
    fixture._patch(gauntlet, "_load_catalogue", lambda fmt: None)
    fixture._patch(pilots, "load", lambda: {"default": pilots.DEFAULT_PILOT, "lists": {}})
    # Only history receives the archive reader. The normal fixture still blocks starting games.
    reader = SimpleNamespace(entry=lists.entry, gauntlet=gauntlet, ForgeError=common.ForgeError)
    fixture._patch(gauntlet_history, "forge_runs", SimpleNamespace(_forge_module=lambda: reader))

    mine = lists.entry(trial_id, "target", "Old woodland trial", "constructed", decks.load_deck(trial_id))
    other = lists.entry_from_cards("gauntlet:precon/Riverbank_SFT", "Riverbank Patrol", "constructed",
                                   {"Main": [[4, "Opt"], [56, "Island"]]})
    when, key = "2000-02-01T04:00:00+00:00", "9" * 64
    sides = []
    for entry in (mine, other):
        side = runner._side(entry)
        runner._seen(side, entry, when)
        sides.append(side)
    games = [dict(first=i % 2, w=i // 2 % 2, r="win", rounds=8, ms=10) for i in range(8)]
    batch = dict(n=0, seed=3, games=games, casts=[{}, {}], lands=[{}, {}])
    result = dict(key=key, format="Constructed", sides=sides, engine={"forge": "fixture-archive"},
                  runs=[{"played": len(games)}], batches=[batch], updated=when)
    note = dict(deck={"id": trial_id, "version": "target"}, sample="sample:123456abcdef", standard=True,
                when=when, played=len(games), per_opponent={key: len(games)})
    notes = field._notes_path(mine, folder)
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text(json.dumps({"runs": [note]}), encoding="utf-8")
    (folder / f"{key}.json").write_text(json.dumps(result), encoding="utf-8")
