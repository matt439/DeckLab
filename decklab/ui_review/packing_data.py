"""Two competing decks, a loose copy and unassigned kit in each disposable collection."""
import csv


def seed(fixture):
    from decklab.lib import accessories

    magic = fixture.root / "magic"
    with (magic / "accessories.csv").open("a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=accessories.FIELDS)
        for owner in ("matt", "user2"):
            writer.writerow(dict(id=f"{owner}-packing-box", kind="deck_box", owner=owner, name="Packing box",
                                 quantity="1", capacity="100"))

    for root, player in ((magic, "matt"), (magic / "people/user2", "user2")):
        with (root / "collection.csv").open("a", encoding="utf-8", newline="") as file:
            file.write("Synthetic spare Elf,sft,11,nonfoil,1,,,\n")
        for slug in ("a", "b"):
            name = f"Packing deck {slug.upper()}"
            body = f"# {name}\n\n- **Format:** Casual 60-card, 1v1\n- **Status:** building\n"
            if player == "matt":
                body += "- **Played by:** user\n"
            body += "\n## Decklist\n\n```\nDeck\n1 Synthetic spare Elf (SFT) 11\n```\n"
            if slug == "a":
                body += "\n## Substitutes\n\n### Owned-only version\n\n```\nDeck\n1 Synthetic spare Elf (SFT) 11\n```\n"
            path = root / "decks/casual" / f"packing-{slug}.md"
            path.write_text(body, encoding="utf-8")
            deck_id = ("" if player == "matt" else f"{player}/") + f"casual/packing-{slug}"
            fixture.inventory._remember(deck_id, body, player, "Seed disposable packing deck", "A")
