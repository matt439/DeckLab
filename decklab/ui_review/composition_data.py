"""Invented populated deck/library records for rendered composition comparisons."""
import copy
import csv
import json
import shutil

COMMANDER = "commander/woodland-council"
LONG = "casual/river-research"
EMPTY = "casual/unfinished-idea"
MANA_REVIEW = "casual/mana-source-review"
LAND_REVIEW = "casual/land-count-review"
COMMANDER_REVIEW = "commander/table-rules-review"
ARCHIVE_REVIEW = "casual/saved-list-recovery"


def seed_role_tags(root):
    groups = {"ramp": ["safari-card-1", "safari-card-2", "review-card-5", "review-card-6", "review-card-11"],
              "draw": ["review-card-6", "review-card-7", "review-card-9"],
              "removal": ["review-card-8"]}
    rows = [{"id": slug, "slug": slug, "taggings": [{"oracle_id": card} for card in cards]}
            for slug, cards in groups.items()]
    (root / "decklab/data/scryfall/tags.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def seed_evaluation(fixture):
    """Record the home Commander's real fixture printings and empty the personal pool."""
    from decklab.lib import decks
    from decklab.lib.decks import assembled, printings
    from decklab.safari.fixture_data import HEADER

    magic = fixture.root / "magic"
    path = magic / f"decks/{COMMANDER}.md"
    legacy = """## Substitutes

Use Opt while looking for a spare Harmonize.

### Owned-only version

```
Commander
1 Marwyn, the Nurturer (SFT) 5
Deck
1 Opt (SFT) 3
98 Forest
```

The spare is under the green divider.

## Owned vs needed

Market estimates on 2000-01-15.

| Card | Need | Owned | Missing | ~AUD each | ~AUD missing | Notes |
|---|---|---|---|---|---|---|
| Harmonize | 1 | 0 | 1 | 1.25 | 1.25 | Check the green divider. |
| **Total to buy** | | | **1** | | **1.25** | |

"""
    archived = (path.read_text(encoding="utf-8").replace("## Notes\n", legacy + "## Notes\n", 1)
                .replace("1 Llanowar Elves (SFT) 1\n", "1 Llanowar Elves (SFT) 1 #Ramp\n", 1))
    deck = decks.parse_deck(archived.encode("utf-8"), "woodland-council", "commander")
    decks.set_field(deck, "Target bracket", "2")
    assembled.install(deck, "target", deck.target)
    recorded = [printings.PrintingLine(row.quantity, row.name, row.set, row.number)
                for rows in deck.target.values() for row in rows if not decks.is_basic_land(row.name)]
    printings.set_printings(deck, recorded)
    body = decks.render_deck_file(deck)
    path.write_bytes(body.encode("utf-8"))
    fixture.inventory._remember(COMMANDER, body, "matt", "Record the fixture box", "M")
    with (magic / "collection.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADER.strip().split(","))
        for row in recorded:
            writer.writerow([row.name, row.set, row.number, row.finish, row.quantity, "", "", ""])
        writer.writerow(["Synthetic spare Elf", "sft", "11", "nonfoil", "1", "", "", ""])
        writer.writerow(["Synthetic woodland shore", "sft", "13", "nonfoil", "1", "", "", ""])
    (magic / "people/user2/collection.csv").write_text(HEADER, encoding="utf-8")
    for source in (fixture.root / "decklab/data/images").glob("*/sft/11.jpg"):
        for number in range(12, 18):
            shutil.copyfile(source, source.with_name(f"{number}.jpg"))

    mana_list = """# Mana source review

- **Format:** Casual 60-card, 1v1
- **Status:** idea

## Decklist

```
Deck
4 Opt (SFT) 3
2 Llanowar Elves (SFT) 1
53 Forest
1 Island
```
"""
    (magic / f"decks/{MANA_REVIEW}.md").write_text(mana_list, encoding="utf-8")
    fixture.inventory._remember(MANA_REVIEW, mana_list, "matt", "Seed mana source fixture", "A")

    land_list = """# Land count review

- **Format:** Casual 60-card, 1v1
- **Status:** idea

## Decklist

```
Deck
4 Llanowar Elves (SFT) 1
4 Elvish Mystic (SFT) 2
4 Opt (SFT) 3
4 Llanowar Visionary (SFT) 6
4 Beast Whisperer (SFT) 7
4 Reclamation Sage (SFT) 8
4 Harmonize (SFT) 9
4 Overrun (SFT) 10
4 Synthetic spare Elf (SFT) 11
4 Synthetic venue commander (SFT) 14
16 Forest
2 Island
2 Plains
```
"""
    (magic / f"decks/{LAND_REVIEW}.md").write_text(land_list, encoding="utf-8")
    fixture.inventory._remember(LAND_REVIEW, land_list, "matt", "Seed healthy land count fixture", "A")

    commander_list = """# Commander table review

- **Format:** Commander, multiplayer
- **Status:** idea
- **Target bracket:** 2

## Decklist

```
Commander
1 Synthetic venue commander (SFT) 14
Deck
1 Farewell (SFT) 15
1 Black Lotus (SFT) 16
97 Plains
```
"""
    (magic / f"decks/{COMMANDER_REVIEW}.md").write_text(commander_list, encoding="utf-8")
    fixture.inventory._remember(COMMANDER_REVIEW, commander_list, "matt", "Seed Commander table fixture", "A")

    earlier = """# Saved list recovery

- **Format:** Casual 60-card, 1v1
- **Status:** idea

## Decklist

```
Deck
4 Llanowar Elves (SFT) 1
56 Forest
```
"""
    current = earlier.replace("## Decklist", "## Earlier plan", 1)
    (magic / f"decks/{ARCHIVE_REVIEW}.md").write_text(current, encoding="utf-8")
    fixture.inventory._remember(ARCHIVE_REVIEW, earlier, "matt", "Seed readable earlier fixture list", "A")
    fixture.inventory._remember(ARCHIVE_REVIEW, current, "matt", "Seed fixture with no current list", "M")


def card_rows(original, *, evaluation=False):
    rows = list(original())
    additions = [
        ("Marwyn, the Nurturer", "{2}{G}", 3, "Legendary Creature — Elf Druid", "Whenever another Elf enters, put a +1/+1 counter on Marwyn. {T}: Add green mana equal to Marwyn's power."),
        ("Llanowar Visionary", "{2}{G}", 3, "Creature — Elf Druid", "When this creature enters, draw a card. {T}: Add {G}."),
        ("Beast Whisperer", "{2}{G}{G}", 4, "Creature — Elf Druid", "Whenever you cast a creature spell, draw a card."),
        ("Reclamation Sage", "{2}{G}", 3, "Creature — Elf Shaman", "When this creature enters, you may destroy target artifact or enchantment."),
        ("Harmonize", "{2}{G}{G}", 4, "Sorcery", "Draw three cards."),
        ("Overrun", "{2}{G}{G}{G}", 5, "Sorcery", "Creatures you control get +3/+3 and gain trample until end of turn."),
        ("Synthetic spare Elf", "{G}", 1, "Creature — Elf Druid", "{T}: Add {G}."),
    ]
    for number, (name, cost, cmc, kind, text) in enumerate(additions, 5):
        row = copy.deepcopy(rows[0])
        row.update(id=f"review-printing-{number}", oracle_id=f"review-card-{number}", name=name,
                   collector_number=str(number), mana_cost=cost, cmc=cmc, type_line=kind, oracle_text=text,
                   power="1" if "Creature" in kind else None, toughness="1" if "Creature" in kind else None)
        rows.append(row)
    if evaluation:
        for row in rows:
            if "{T}: Add" in row["oracle_text"]:
                row["produced_mana"] = ["G"]
        forest = next(row for row in rows if row["name"] == "Forest")
        for number, name, kind, colours, text in (
            (12, "Island", "Basic Land — Island", ["U"], "{T}: Add {U}."),
            (13, "Synthetic woodland shore", "Land", ["U", "G"], "{T}: Add {G} or {U}."),
        ):
            row = copy.deepcopy(forest)
            row.update(id=f"review-printing-{number}", oracle_id=f"review-card-{number}", name=name,
                       collector_number=str(number), type_line=kind, color_identity=colours,
                       produced_mana=colours, oracle_text=text)
            rows.append(row)
        for number, name, kind, cost, mv, colours, text in (
            (14, "Synthetic venue commander", "Legendary Creature — Human", "{2}{W}", 3, ["W"], ""),
            (15, "Farewell", "Sorcery", "{4}{W}{W}", 6, ["W"], "Exile cards of the chosen types."),
            (16, "Black Lotus", "Artifact", "{0}", 0, [], "Synthetic card used to exercise the ban check."),
            (17, "Plains", "Basic Land — Plains", "", 0, ["W"], "{T}: Add {W}."),
        ):
            row = copy.deepcopy(forest)
            row.update(id=f"review-printing-{number}", oracle_id=f"review-card-{number}", name=name,
                       collector_number=str(number), type_line=kind, mana_cost=cost, cmc=mv,
                       color_identity=colours, colors=[] if not cost else colours, oracle_text=text,
                       produced_mana=colours if name == "Plains" else [],
                       power="2" if number == 14 else None, toughness="2" if number == 14 else None,
                       game_changer=name == "Farewell", legalities={"commander": "banned" if name == "Black Lotus" else "legal"})
            rows.append(row)
    return rows


def seed(fixture, casual_text):
    from decklab.lib import cards
    from decklab.lib.state import Actor, rules

    commander = """# Woodland council — mana, cards and a carefully timed finish

- **Format:** Commander, 1v1
- **Archetype:** Elf mana and creatures
- **Status:** built

## Decklist

```
Commander
1 Marwyn, the Nurturer (SFT) 5
Deck
1 Llanowar Elves (SFT) 1
1 Elvish Mystic (SFT) 2
1 Llanowar Visionary (SFT) 6
1 Beast Whisperer (SFT) 7
1 Reclamation Sage (SFT) 8
1 Harmonize (SFT) 9
1 Overrun (SFT) 10
92 Forest
```

## Notes

### Game plan

Develop mana with [Llanowar Elves] and Marwyn, then turn that mana into more cards. Keep enough creatures to make the eventual Overrun count.

### Opening hand

Look for lands, an early mana creature and a way to keep drawing. *A hand with only expensive spells needs another look.*

### Playing the middle turns

Beast Whisperer keeps the creatures coming. Reclamation Sage answers an awkward artifact or enchantment; do not spend it without a reason.

### Finishing a game

Cast Overrun when the board can make good use of it. Keep the table's interaction in mind before committing every creature.
"""
    long_text = casual_text.replace("# Synthetic home woodland deck", "# River research — patient setup, small advantages and a longer title", 1)
    long_text = long_text.replace("- **Status:** building", "- **Status:** idea", 1)
    empty = """# An unfinished idea

- **Format:** Casual 60-card, 1v1
- **Status:** idea

## Decklist

```
Deck
```

## Notes

An empty local idea for rendered-state qualification.
"""
    for deck_id, body in ((COMMANDER, commander), (LONG, long_text), (EMPTY, empty)):
        path = fixture.root / f"magic/decks/{deck_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        fixture.inventory._remember(deck_id, body, "matt", "Seed synthetic composition deck", "A")
    image = fixture.root / "decklab/data/images/normal/sft/1.jpg"
    for size in ("small", "normal", "large", "art_crop"):
        for number in range(5, 12):
            target = cards.IMAGES_DIR / size / "sft" / f"{number}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(image, target)
    # Historic lists are frozen independently of the current fixture decks.
    sides = []
    for deck_id, title, card, player in (
        (COMMANDER, "Fixture home deck", "Forest", "Matt"),
        ("user2/casual/member-fixture", "Fixture member deck", "Island", "User2"),
    ):
        snapshot = {"id": deck_id, "version": "target",
                    "sections": {"Deck": [{"name": card, "qty": 60, "finish": "nonfoil"}]}}
        sides.append(dict(snapshot, sha256=rules.record_sha(snapshot), title=title, player=player, mulligans=0))
    played_on = "2000-01-02T01:00:00+00:00"
    fixture.state.play_put("games", {"version": 1, "kind": "games", "id": "0" * 31 + "1", "revision": 1,
        "created_on": played_on, "updated_on": played_on, "updated_by": "Matt", "date": "2000-01-02",
        "result": "a", "notes": "Fixture game notes", "space": "home", "sides": sides},
        None, Actor("matt", "Matt"), "Seed synthetic game archive")
